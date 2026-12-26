"""Walk a Takeout root and record every file's disposition.

The point of this pass is coverage, not parsing. An importer that logs a warning
and drops any file it cannot match lets a renamed Google path silently remove a
whole product from the database. Here every file lands in `ingest_file` with an
explicit disposition, and `unhandled` is a queryable row rather than a lost one.
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from . import db
from .paths import fold, relpath
from .products import ROOT_NOISE, product_for_dir, product_for_root_file

PARSER_VERSION = "0.1.0"


@dataclass
class FileRow:
    relpath: str
    product_id: str | None
    size_bytes: int
    mtime_ns: int
    disposition: str


def walk_root(root: Path, skip: frozenset[str] = frozenset(),
              force_product: str | None = None) -> Iterator[FileRow]:
    """Yield a FileRow for every file under `root`.

    `skip` holds product data_ids whose *contents* should be counted but not
    descended into file-by-file -- used to keep a very large photo tree from
    dominating a run. Skipped products still produce one row for the product
    directory itself so the coverage report shows they were seen.
    """
    with os.scandir(root) as it:
        entries = sorted(it, key=lambda e: e.name)

    for entry in entries:
        path = Path(entry.path)
        if entry.name.startswith("."):
            # Counted, never parsed, never drift. A file the scanner declines must
            # still be in the census, or "everything accounted for" is not true.
            if entry.is_file(follow_symlinks=False):
                st = entry.stat(follow_symlinks=False)
                yield FileRow(relpath=relpath(path, root), product_id=None,
                              size_bytes=st.st_size, mtime_ns=st.st_mtime_ns,
                              disposition="dotfile")
            elif entry.is_dir(follow_symlinks=False):
                yield from _walk_product(path, root, None, dotted=True)
            continue

        if entry.is_file(follow_symlinks=False):
            # Loose files at the export root: archive_browser.html and strays.
            st = entry.stat(follow_symlinks=False)
            is_noise = fold(entry.name) in ROOT_NOISE
            yield FileRow(
                relpath=relpath(path, root),
                # A device export is a directory of loose files with no
                # product folder above them; the product is said on the command
                # line rather than inferred from a name.
                product_id=None if is_noise else (force_product
                                                  or product_for_root_file(entry.name)),
                size_bytes=st.st_size,
                mtime_ns=st.st_mtime_ns,
                disposition="ignored" if is_noise else "unhandled",
            )
            continue

        if not entry.is_dir(follow_symlinks=False):
            continue

        product_id = product_for_dir(entry.name)

        if product_id and product_id in skip:
            st = entry.stat(follow_symlinks=False)
            yield FileRow(
                relpath=relpath(path, root),
                product_id=product_id,
                size_bytes=0,
                mtime_ns=st.st_mtime_ns,
                disposition="skipped",
            )
            continue

        yield from _walk_product(path, root, product_id)


def _walk_product(top: Path, root: Path, product_id: str | None, *,
                  dotted: bool = False) -> Iterator[FileRow]:
    """Recurse one product directory.

    `os.walk` rather than `Path.rglob`: a full Takeout has hundreds of thousands of
    files and materializing a Path per entry is measurably slower.
    """
    for dirpath, dirnames, filenames in os.walk(top, followlinks=False):
        dirnames.sort()
        in_dot_dir = dotted or any(part.startswith(".")
                                   for part in Path(dirpath).relative_to(top).parts)
        for name in sorted(filenames):
            p = Path(dirpath) / name
            try:
                st = p.lstat()
            except OSError:
                continue
            yield FileRow(
                relpath=relpath(p, root),
                product_id=product_id,
                size_bytes=st.st_size,
                mtime_ns=st.st_mtime_ns,
                # No handlers yet: everything mapped is "unhandled" until a parser
                # claims it. That is honest -- it is exactly what the DB should say.
                # A dot-file, or anything under a dot-directory, is counted as
                # 'dotfile': in the census, never parsed, never drift.
                disposition="dotfile" if (in_dot_dir or name.startswith(".")) else "unhandled",
            )


#: What `--account` must look like. Deliberately loose -- it is not validating
#: addresses, only refusing an account's ID typed in place of its address.
_ADDRESS = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def ensure_export(conn, *, account_email: str, label: str, source: str,
                  root_path: Path, export_ts: str | None, locale: str = "en") -> int:
    if not _ADDRESS.match(account_email or ""):
        raise ValueError(
            f"--account must be the account's email address, not {account_email!r}. "
            "See `googlocal accounts`.")
    with conn.cursor() as cur:
        # Looked up, never created: a typo must not become a new account as a side
        # effect, with a whole export filed under it as somebody else's data.
        # Adding an account is its own deliberate step: `googlocal accounts add`.
        cur.execute("select id from account where email = %s", (account_email,))
        row = cur.fetchone()
        if row is None:
            raise ValueError(
                f"no account {account_email!r}. Scanning does not create accounts; "
                f"if this is a new one, run `googlocal accounts add {account_email}` "
                "first.")
        account_id = row[0]

        cur.execute(
            """insert into export (account_id, label, source, export_ts, locale, root_path)
               values (%s, %s, %s, %s, %s, %s)
               on conflict (account_id, label) do update set root_path = excluded.root_path
               returning id""",
            # A placeholder when unknown; the scan replaces it with the newest
            # mtime it saw once the walk is done.
            (account_id, label, source, export_ts or "epoch", locale, str(root_path)),
        )
        return cur.fetchone()[0]


def add_account(conn, email: str) -> tuple[int, bool]:
    """The one place an account is created. Returns (id, created)."""
    if not _ADDRESS.match(email or ""):
        raise ValueError(f"not an email address: {email!r}")
    with conn.cursor() as cur:
        cur.execute("insert into account (email) values (%s) on conflict (email) do nothing"
                    " returning id", (email,))
        row = cur.fetchone()
        if row is not None:
            return row[0], True
        cur.execute("select id from account where email = %s", (email,))
        return cur.fetchone()[0], False


def scan(root: Path, *, account_email: str, label: str, source: str,
         export_ts: str | None = None, skip: frozenset[str] = frozenset(),
         force_product: str | None = None, device_name: str | None = None,
         progress: bool = True) -> tuple[int, int]:
    """Scan `root` into ingest_file. Returns (export_id, rows written).

    `export_ts` drives merge precedence, so getting it wrong makes a new export
    lose to an old one. When it is not supplied it is derived from the newest
    file mtime in the tree, which is when Google generated the archive -- a far
    safer default than a hand-typed date.
    """
    with db.connect() as conn:
        export_id = ensure_export(
            conn, account_email=account_email, label=label, source=source,
            root_path=root, export_ts=export_ts,
        )
        # A rescan replaces the file census wholesale; it is a fresh observation of
        # the tree, not an increment.
        with conn.cursor() as cur:
            cur.execute("delete from ingest_file where export_id = %s", (export_id,))

        n = 0
        newest_mtime = 0
        with conn.cursor().copy(
            "copy ingest_file (export_id, relpath, product_id, size_bytes, mtime_ns,"
            " disposition, parser_version) from stdin"
        ) as cp:
            for row in walk_root(root, skip=skip, force_product=force_product):
                cp.write_row((export_id, row.relpath, row.product_id, row.size_bytes,
                              row.mtime_ns, row.disposition, PARSER_VERSION))
                newest_mtime = max(newest_mtime, row.mtime_ns)
                n += 1
                if progress and n % 25_000 == 0:
                    print(f"    ... {n:,} files", file=sys.stderr, flush=True)

        with conn.cursor() as cur:
            cur.execute(
                "update export set bytes_total = (select sum(size_bytes) from ingest_file"
                " where export_id = %s) where id = %s", (export_id, export_id))
            if export_ts is None and newest_mtime:
                cur.execute(
                    "update export set export_ts = to_timestamp(%s) where id = %s",
                    (newest_mtime / 1_000_000_000, export_id))
            if source == "device":
                _record_device(cur, export_id, root, device_name, export_ts)
    return export_id, n


def _record_device(cur, export_id: int, root: Path, device_name: str | None,
                   export_ts: str | None) -> None:
    """What a device export says about itself, on the export row.

    export_ts is the NEWEST INSTANT IN THE DATA, not the file's mtime: the file
    is copied around (phone, cloud, disk) and its mtime is the copy's.
    Merge precedence must follow what the data knows, or a re-copied old export
    would outrank a newer one.
    """
    from .handlers import resolve
    from .handlers.device_timeline import coverage, parse_device_timeline

    files = [p for p in sorted(root.iterdir())
             if p.is_file() and resolve("location_history", p.name) is parse_device_timeline]
    if len(files) != 1:
        raise ValueError(f"a device export directory holds one Timeline file; "
                         f"found {[p.name for p in files]}")
    start, end = coverage(files[0])
    cur.execute("update export set device_name = %s, covers_from = %s, covers_to = %s"
                " where id = %s", (device_name, start, end, export_id))
    if export_ts is None:
        cur.execute("update export set export_ts = %s where id = %s", (end, export_id))
