"""Extract an export's downloaded parts into one tree, losing nothing.

Takeout truncates long file names, so distinct files can arrive under ONE name,
inside a single part or across parts. `tar -x`, `unzip` and `extractall` keep one
and drop the rest silently.

So here a member whose path is already taken is compared by sha256: the same
bytes are dropped as a true repeat; different bytes are written beside it as
`dup_name(relpath, sha256)`, which keeps the extension so the same rule matches.
Which version holds the plain name is whichever arrived first. Run over a tree
that another tool extracted, this repairs it, adding only what is missing.

A part that is not an archive -- a mailbox can be delivered as a bare "All mail
Including Spam and Trash.mbox" -- is the data itself and is copied to the tree's
root. The downloaded parts are only ever read.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

_INDEX_ARCHIVE = re.compile(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})"
                            r"\s+Archive for\b")
_INDEX_PRODUCTS = re.compile(r"Products in Archive \((\d+)\)")
_INDEX_PRODUCT = re.compile(r"\s*(.+?) (\d[\d,]*) files, [\d.,]+ ?[KMGT]?B\b")


def index_says(html_text: str) -> tuple[str, int] | None:
    """(archive id, files) from an export's archive_browser.html, or None.

    Its text reads "<id> Archive for ... Products in Archive (1) Voice 12 files, 3 MB".
    """
    import html as _html
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html_text, flags=re.DOTALL)
    t = re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", t)))
    a, k = _INDEX_ARCHIVE.search(t), _INDEX_PRODUCTS.search(t)
    if not a or not k:
        return None
    total, pos = 0, k.end()
    for _ in range(int(k.group(1))):
        m = _INDEX_PRODUCT.match(t, pos)
        if not m:
            return None
        total += int(m.group(2).replace(",", ""))
        pos = m.end()
    return a.group(1), total


def storable(relpath: str) -> str:
    """The name a member is stored under. Pure.

    Some file systems refuse a name containing an UNASSIGNED code point. Every
    unassigned, surrogate or private-use one is written as a literal "[U+XXXX]",
    and every rename is in the extract report.
    """
    import unicodedata
    return "".join(f"[U+{ord(c):04X}]" if unicodedata.category(c) in ("Cn", "Cs", "Co") else c
                   for c in relpath)


def dup_name(relpath: str, sha256: str) -> str:
    """'a/b.json' + sha -> 'a/b__dup<sha[:8]>.json'. Pure, deterministic."""
    p = PurePosixPath(relpath)
    return str(p.with_name(f"{p.stem}__dup{sha256[:8]}{p.suffix}"))


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for c in iter(lambda: fh.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def _rel(name: str) -> str | None:
    """A member's path below Takeout/, or None if it would escape the tree."""
    rel = name.removeprefix("Takeout/")
    p = PurePosixPath(rel)
    if p.is_absolute() or ".." in p.parts or not rel:
        return None
    return rel


class _Tree:
    def __init__(self, dest: Path):
        self.dest = dest
        self.shas: dict[str, str] = {}
        self.report = {"members": 0, "index_members": 0, "dirs": 0, "written": 0, "repeats": 0,
                       "already_there": 0, "collisions": [], "refused": [], "renamed": []}

    def _sha_of(self, rel: str) -> str:
        if rel not in self.shas:
            self.shas[rel] = _sha256(self.dest / rel)
        return self.shas[rel]

    def directory(self, name: str) -> None:
        """A directory ENTRY in the archive. Google's index counts an empty folder
        as a file. Created, so it survives extraction, and counted."""
        rel = _rel(name.rstrip("/"))
        if rel is None or rel == "Takeout":
            return
        (self.dest / storable(rel)).mkdir(parents=True, exist_ok=True)
        self.report["dirs"] += 1

    def place(self, rel: str, fileobj, mtime: float, *, new_in_run: set[str]) -> None:
        """Write one member, never over different bytes."""
        self.report["members"] += 1
        if rel == "archive_browser.html":
            self.report["index_members"] += 1
        stored = storable(rel)
        if stored != rel:
            self.report["renamed"].append((rel, stored))
            rel = stored
        target = self.dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.parent / f".extract-{os.getpid()}-{target.name[:80]}"
        h = hashlib.sha256()
        with tmp.open("wb") as out:
            for c in iter(lambda: fileobj.read(1 << 20), b""):
                h.update(c)
                out.write(c)
        sha = h.hexdigest()
        if not target.exists():
            os.replace(tmp, target)
            os.utime(target, (mtime, mtime))
            self.shas[rel] = sha
            new_in_run.add(rel)
            self.report["written"] += 1
            return
        if self._sha_of(rel) == sha:
            tmp.unlink()
            self.report["repeats" if rel in new_in_run else "already_there"] += 1
            return
        dup = dup_name(rel, sha)
        if (self.dest / dup).exists():
            tmp.unlink()
            self.report["already_there"] += 1
            return
        os.replace(tmp, self.dest / dup)
        os.utime(self.dest / dup, (mtime, mtime))
        self.shas[dup] = sha
        self.report["collisions"].append((rel, dup))
        self.report["written"] += 1


def extract(parts: list[Path], dest: Path) -> dict:
    """Extract `parts` (in part order) into `dest`, the export's Takeout/ dir."""
    dest.mkdir(parents=True, exist_ok=True)
    tree = _Tree(dest)
    new_in_run: set[str] = set()
    bare = []
    for part in parts:
        if tarfile.is_tarfile(part):
            with tarfile.open(part, "r|*") as tar:
                for m in tar:
                    if m.isdir():
                        tree.directory(m.name)
                        continue
                    if not m.isfile():
                        continue
                    rel = _rel(m.name)
                    if rel is None:
                        tree.report["refused"].append(m.name)
                        continue
                    tree.place(rel, tar.extractfile(m), m.mtime, new_in_run=new_in_run)
        elif zipfile.is_zipfile(part):
            import datetime as _dt
            with zipfile.ZipFile(part) as z:
                for i in z.infolist():
                    if i.is_dir():
                        tree.directory(i.filename)
                        continue
                    rel = _rel(i.filename)
                    if rel is None:
                        tree.report["refused"].append(i.filename)
                        continue
                    with z.open(i) as f:
                        tree.place(rel, f, _dt.datetime(*i.date_time).timestamp(),
                                   new_in_run=new_in_run)
        else:
            # Bare: the data itself, to the tree's root.
            target = dest / part.name
            if target.exists():
                if target.stat().st_size != part.stat().st_size:
                    tree.report["refused"].append(f"{part.name}: a different file is at {target}")
                    continue
            else:
                tmp = dest / f".extract-{os.getpid()}-{part.name[:80]}"
                shutil.copy2(part, tmp)
                os.replace(tmp, target)
            bare.append(part.name)
    tree.report["bare"] = bare
    # The index's own count against what the parts held (archive_browser.html
    # itself not counted; a bare part is one file). A shortfall is a part that
    # was never fetched: refused, so nothing downstream treats the tree as whole.
    rep = tree.report
    got = rep["members"] - rep["index_members"] + len(bare) + rep["dirs"]
    rep["files"] = got
    idx = dest / "archive_browser.html"
    said = index_says(idx.read_text("utf-8", "replace")) if idx.is_file() else None
    rep["index_files"] = said[1] if said else None
    if said and said[1] != got:
        rep["refused"].append(f"the parts held {got:,} files; the export's index says "
                              f"{said[1]:,} -- a part is missing or extra")
    return rep
