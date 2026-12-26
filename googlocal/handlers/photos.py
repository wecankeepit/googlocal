"""Google Photos: pairing media files to their JSON sidecars, and parsing them.

Every rule below exists because Takeout does something surprising with filenames.
They are applied in order, first existing candidate wins.

1. Identity           IMG_0003.JPG          -> IMG_0003.JPG.json
2. 51-char truncation Google truncates the sidecar name so that the whole thing,
   ".json" included, is at most 51 characters. A long filename therefore has a
   sidecar whose name is a PREFIX of it. This one rule accounts for most
   "missing" metadata in naive importers.
3. Bracket swap       image(11).jpg         -> image.jpg(11).json
   The duplicate counter moves to AFTER the extension in the sidecar's name.
4. Edited suffix      IMG_0003-edited.JPG   -> IMG_0003.JPG.json
   Edited derivatives have no sidecar of their own and must fall back to the
   original's. The suffix is localized.
5. No extension       20160101              -> 20160101.json, while the media file
   gained an extension it was uploaded without.
6. Newer naming       IMG_0003.JPG          -> IMG_0003.JPG.supplemental-metadata.json
   image(11).jpg      -> image.jpg.supplemental-metadata(11).json
   Takeout inserts ".supplemental-metadata" and keeps the counter just before
   ".json". The limit is no longer 51 characters, and a long name is cut INSIDE
   that suffix -- "...jpeg.s.json" -- or, longer still, inside the media name
   itself. So the suffix is matched as any prefix of "supplemental-metadata",
   and a name cut short is accepted only when exactly one media file in the
   directory begins with what is left. Motion-photo videos (MVIMG_*.MP4,
   PXL_*.MP) have no sidecar of their own.

Filenames are NFC-normalized before any comparison: macOS hands back NFD, so
"-modifié" with a combining accent will not match an NFC literal otherwise.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import orjson

from ..paths import nfc

#: Sidecar names are truncated so that name + ".json" fits in 51 characters.
SIDECAR_NAME_LIMIT = 51

#: Localized "edited" suffixes. An edited derivative carries no sidecar of its own.
EDITED_SUFFIXES = (
    "-edited", "-effects", "-smile", "-mix",       # en
    "-edytowane",                                   # pl
    "-bearbeitet",                                  # de
    "-bewerkt",                                     # nl
    "-編集済み",                                     # ja
    "-modificato",                                  # it
    "-modifié",                                     # fr
    "-ha editado",                                  # es
    "-editat",                                      # ca
)

_BRACKET = re.compile(r"^(?P<stem>.*)(?P<counter>\(\d+\))(?P<ext>\.[^.]*)$")

MEDIA_SUFFIXES = frozenset({
    ".jpg", ".jpeg", ".png", ".gif", ".heic", ".webp", ".tif", ".tiff", ".bmp",
    ".mov", ".mp4", ".m4v", ".avi", ".mpg", ".mpeg", ".mts", ".3gp", ".mp",
})


def _truncate(name: str) -> str:
    """Apply Google's 51-character sidecar-name limit."""
    candidate = f"{name}.json"
    if len(candidate) <= SIDECAR_NAME_LIMIT:
        return candidate
    return name[: SIDECAR_NAME_LIMIT - len(".json")] + ".json"


def _strip_edited(name: str) -> str | None:
    """Remove a localized '-edited' marker from before the extension."""
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    low = stem.casefold()
    for suffix in EDITED_SUFFIXES:
        if low.endswith(suffix.casefold()):
            base = stem[: -len(suffix)]
            return f"{base}.{ext}" if ext else base
    return None


def sidecar_candidates(media_name: str) -> list[str]:
    """Candidate sidecar filenames for a media file, in priority order."""
    name = nfc(media_name)
    out: list[str] = []

    def add(c: str) -> None:
        if c not in out:
            out.append(c)

    add(f"{name}.json")
    add(_truncate(name))

    # Bracket swap: image(11).jpg -> image.jpg(11).json
    m = _BRACKET.match(name)
    if m:
        swapped = f"{m['stem']}{m['ext']}{m['counter']}"
        add(f"{swapped}.json")
        add(_truncate(swapped))

    # Edited derivative: fall back to the original's sidecar, then re-apply the
    # rules above to that name.
    original = _strip_edited(name)
    if original:
        add(f"{original}.json")
        add(_truncate(original))
        m2 = _BRACKET.match(original)
        if m2:
            swapped = f"{m2['stem']}{m2['ext']}{m2['counter']}"
            add(f"{swapped}.json")

    # Uploaded without an extension; Takeout gave the media one but not the sidecar.
    stem = name.rsplit(".", 1)[0]
    if stem != name:
        add(f"{stem}.json")
        add(_truncate(stem))

    return out


#: Any non-empty prefix of ".supplemental-metadata", at the end of a name --
#: longest first, so "...jpg.supplemental-metadata" is not read as "...jpg.s".
_SUPPLEMENTAL_WORD = "supplemental-metadata"
_SUPPLEMENTAL = re.compile(r"\.(?:" + "|".join(
    re.escape(_SUPPLEMENTAL_WORD[:i]) for i in range(len(_SUPPLEMENTAL_WORD), 0, -1)) + r")$")
_COUNTER = re.compile(r"^(?P<rest>.*?)(?P<n>\(\d+\))$")
#: A name cut into the media name must keep at least this much of it to be trusted.
_MIN_CUT = 30


def supplemental_key(sidecar: str) -> tuple[str, str | None, bool] | None:
    """(media name, counter, cut short) from a newer sidecar name, or None. Pure."""
    if not sidecar.casefold().endswith(".json"):
        return None
    core = sidecar[:-5]
    n = None
    m = _COUNTER.match(core)
    if m:
        core, n = m["rest"], m["n"]
    s = _SUPPLEMENTAL.search(core)
    if s:
        return core[: s.start()], n, False
    return core, n, True


def _media_keys(name: str) -> list[tuple[str, str | None]]:
    """What a media file's newer sidecar would be keyed on: itself, or its
    original if it is an edited copy; a "(n)" counter moved out of the stem."""
    keys = []
    for nm in (name, _strip_edited(name)):
        if not nm:
            continue
        b = _BRACKET.match(nm)
        keys.append((b["stem"] + b["ext"], b["counter"]) if b else (nm, None))
    return keys


def pair_directory(filenames: list[str]) -> tuple[dict[str, str], list[str]]:
    """Pair media files to sidecars within one directory.

    Returns (media -> sidecar, unpaired media). Operating per directory is correct
    and fast: Takeout never places a sidecar outside its media file's folder.
    """
    present = {nfc(f) for f in filenames}
    sidecars = {f for f in present if f.casefold().endswith(".json")}
    media = [f for f in present if f not in sidecars]

    paired: dict[str, str] = {}
    unpaired: list[str] = []
    for m in media:
        for cand in sidecar_candidates(m):
            if cand in sidecars:
                paired[m] = cand
                break
        else:
            unpaired.append(m)
    if not unpaired:
        return paired, unpaired

    # Rule 6, the newer names.
    exact: dict[tuple[str, str | None], str] = {}
    cut: list[tuple[str, str | None, str]] = []
    for sc in sorted(sidecars):
        k = supplemental_key(sc)
        if k is None:
            continue
        if k[2]:
            if len(k[0]) >= _MIN_CUT:
                cut.append((k[0], k[1], sc))
        else:
            exact.setdefault((k[0], k[1]), sc)
    still: list[str] = []
    for m in unpaired:
        keys = _media_keys(m)
        hit = next((exact[k] for k in keys if k in exact), None)
        if hit is None:
            cands = [sc for base, n, sc in cut
                     if any(k[0].startswith(base) and k[1] == n for k in keys)]
            if len(cands) == 1:
                base = supplemental_key(cands[0])[0]
                # ...and no OTHER media file in the directory begins the same way.
                if sum(1 for x in media if any(k[0].startswith(base) for k in _media_keys(x))) == 1:
                    hit = cands[0]
        if hit:
            paired[m] = hit
        else:
            still.append(m)
    return paired, still


def _coord(v: Any) -> float | None:
    """Google writes 0.0 for 'no location'.

    That is a real coordinate in the Gulf of Guinea, and treating it as one puts a
    false cluster of photos off the coast of Africa -- so zero becomes NULL.
    """
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f == 0.0 else f


def _ts(d: dict[str, Any] | None) -> int | None:
    if not isinstance(d, dict):
        return None
    try:
        return int(d["timestamp"])
    except (KeyError, TypeError, ValueError):
        return None


def parse_sidecar(path: Path) -> dict[str, Any]:
    """Parse one photo sidecar. Raises on malformed input; the caller records it."""
    doc = orjson.loads(path.read_bytes())
    geo = doc.get("geoData") or {}
    exif = doc.get("geoDataExif") or {}
    origin = doc.get("googlePhotosOrigin") or {}
    origin_kind = next(iter(origin), None) if isinstance(origin, dict) else None
    device_type = None
    if origin_kind and isinstance(origin.get(origin_kind), dict):
        device_type = origin[origin_kind].get("deviceType")

    return {
        "title": doc.get("title"),
        "photo_taken_epoch": _ts(doc.get("photoTakenTime")),
        "creation_epoch": _ts(doc.get("creationTime")),
        "description": (doc.get("description") or None),
        "lat": _coord(geo.get("latitude")),
        "lng": _coord(geo.get("longitude")),
        "altitude": _coord(geo.get("altitude")),
        "exif_lat": _coord(exif.get("latitude")),
        "exif_lng": _coord(exif.get("longitude")),
        "url": doc.get("url"),
        "image_views": _int(doc.get("imageViews")),
        "origin": origin_kind,
        "device_type": device_type,
        "archived": doc.get("archived"),
        # Face tags. Human-curated, absent from every other part of the export,
        # and not reconstructible from the image -- so it is kept verbatim.
        "people": doc.get("people"),
    }


def parse_album(path: Path) -> dict[str, Any]:
    """Parse an album's metadata.json."""
    doc = orjson.loads(path.read_bytes())
    data = doc.get("albumData") or doc
    geo = data.get("geoData") or {}
    return {
        "title": data.get("title"),
        "description": (data.get("description") or None),
        "access": data.get("access"),
        "album_date_epoch": _ts(data.get("date")),
        "location": (data.get("location") or None),
        "lat": _coord(geo.get("latitude")),
        "lng": _coord(geo.get("longitude")),
    }


def _int(v: Any) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None
