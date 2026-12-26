"""Path handling for Takeout trees.

Two hazards live here, both of which silently produce zero rows rather than an
error:

1. A file name may arrive in NFD (decomposed) form, as macOS writes it. A Takeout
   directory named "Meine Aktivitäten" with a combining umlaut does not match an
   NFC-composed regex, so the product would vanish from the ingest with no
   diagnostic. Every path is normalized to NFC the moment it enters this module.

2. Takeout has written "&" as "_" in directory names: "Google Play Movies _ TV"
   for a product Google calls "Google Play Movies & TV". Matching on the literal
   name fails one way or the other, so names are compared on a folded key.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path, PurePosixPath

_WS = re.compile(r"\s+")
# "&" and "_" are interchangeable because of Takeout's filesystem sanitization.
_FOLD = re.compile(r"[&_]")


def nfc(s: str) -> str:
    """Normalize to NFC. Safe to call repeatedly."""
    return unicodedata.normalize("NFC", s)


def relpath(path: Path, root: Path) -> str:
    """NFC-normalized, '/'-separated path of `path` relative to `root`.

    Always POSIX-separated so the stored value and the dispatch regexes agree
    regardless of the platform that produced or reads the tree.
    """
    rel = path.relative_to(root)
    return nfc(PurePosixPath(*rel.parts).as_posix())


def on_disk(root: Path, rel: str) -> Path:
    """The file under `root` whose `relpath` is `rel`.

    `rel` is NFC; the name on disk is whatever Google wrote. macOS opens either
    spelling, Linux only the exact one, so a file with decomposed accents could be
    counted by scan and then "not found" by ingest. A path that exists as spelled
    costs one stat; otherwise each component is matched by its NFC form. When nothing
    matches, the plain path is returned, so the caller's own error names the file.
    """
    plain = root / rel
    if rel.isascii() or plain.exists():
        return plain
    at = root
    for part in PurePosixPath(rel).parts:
        nxt = at / part
        if not nxt.exists():
            try:
                nxt = next((e for e in sorted(at.iterdir()) if nfc(e.name) == nfc(part)), None)
            except OSError:
                nxt = None
            if nxt is None:
                return plain
        at = nxt
    return at


def fold(name: str) -> str:
    """Fold a directory name to a comparison key.

    Case-insensitive, and treats "&" and "_" as equivalent, so that
    "Google Play Movies & TV" and "Google Play Movies _ TV" collapse together.

        >>> fold("Google Play Movies & TV") == fold("Google Play Movies _ TV")
        True
    """
    s = _FOLD.sub(" ", nfc(name)).casefold()
    return _WS.sub(" ", s).strip()
