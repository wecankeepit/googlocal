"""Harvest Google Photos metadata from sidecars already recorded by `scan`.

The file census lives in `ingest_file`, so pairing needs no second walk of the
disk -- only the sidecars themselves are read, never the media.

A directory is an album if it contains `metadata.json`; otherwise it is a year
folder ("Photos from 2011") or one of Google's special folders ("Archive").
That is Google's own rule and there is no other marker.
"""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import orjson

from . import db
from .handlers.photos import pair_directory, parse_album, parse_sidecar
from .load import upsert_sql
from .paths import on_disk
from .targets import PHOTO

# Chunk by FILE count, not directory count. Photo directories are wildly uneven:
# one can hold most of the library.
CHUNK_FILES = 20_000

#: Below this share of media with a sidecar, Google has probably changed how it names
#: them, and handlers/photos.py needs a new rule.
MIN_PAIRING = 0.90

#: JSON files in a Photos directory that are NOT per-photo sidecars. Treating them
#: as sidecars produces a spurious "lacks title or photoTakenTime" error for each.
#: `metadata.json` is the album record, read separately by the album loader.
NON_SIDECAR = frozenset({
    "metadata.json",
    # A top-level Photos settings document, landed raw.
    "oem-synced-folders.json",
    "print-subscriptions.json",
    "shared_album_comments.json",
    "user-generated-memory-titles.json",
})


def _dirname(relpath: str) -> str:
    return relpath.rpartition("/")[0]


def harvest(label: str, *, progress: bool = True,
            sidecar_root: Path | None = None) -> dict[str, int]:
    """Harvest photo metadata for one export.

    `sidecar_root` reads the sidecars from somewhere other than the export root --
    a copy on a faster disk, for one. A photo library has a great many small files.
    """
    stats = defaultdict(int)

    with db.connect() as conn, conn.cursor() as cur:
        cur.execute(
            "select id, account_id, extract(epoch from export_ts)::bigint,"
            " export_ts, root_path from export where label = %s", (label,))
        row = cur.fetchone()
        if not row:
            raise SystemExit(f"no export labelled {label!r}")
        export_id, account_id, _ts, export_ts, root_path = row

        cur.execute(
            "select relpath, size_bytes from ingest_file"
            " where export_id = %s and product_id = 'photos'", (export_id,))
        files = cur.fetchall()

    root = Path(sidecar_root) if sidecar_root else Path(root_path)
    by_dir: dict[str, list[tuple[str, int]]] = defaultdict(list)
    for relpath, size in files:
        by_dir[_dirname(relpath)].append((relpath.rpartition("/")[2], size))

    stats["directories"] = len(by_dir)
    dirs = sorted(by_dir)

    with db.connect() as conn:
        albums = _load_albums(conn, dirs, by_dir, root, export_id, account_id,
                              export_ts, stats)
        conn.commit()

        done = 0
        for batch in _chunk_dirs(dirs, by_dir):
            _process_dirs(conn, batch, by_dir, root, export_id, account_id,
                          export_ts, albums, stats)
            conn.commit()
            _mark_dispositions(conn, export_id, batch)
            conn.commit()
            done += len(batch)
            if progress:
                print(f"    {done:>3}/{len(dirs)} dirs  "
                      f"sidecars={stats['sidecars']:,} "
                      f"err={stats['errors']:,}", file=sys.stderr, flush=True)
    return dict(stats)


def _chunk_dirs(dirs: list[str], by_dir: dict[str, list]) -> list[list[str]]:
    """Group directories into batches of roughly CHUNK_FILES files each.

    A single directory larger than the target becomes its own batch rather than
    being split, so that a directory's pairing always happens in one pass.
    """
    out, cur, n = [], [], 0
    for d in dirs:
        cur.append(d)
        n += len(by_dir[d])
        if n >= CHUNK_FILES:
            out.append(cur)
            cur, n = [], 0
    if cur:
        out.append(cur)
    return out


def _load_albums(conn, dirs, by_dir, root, export_id, account_id, export_ts,
                 stats) -> dict[str, int]:
    """Insert every directory carrying a metadata.json. Returns folder -> album_id."""
    out: dict[str, int] = {}
    with conn.cursor() as cur:
        for d in dirs:
            names = {n for n, _ in by_dir[d]}
            if "metadata.json" not in names:
                continue
            try:
                meta = parse_album(on_disk(root, f"{d}/metadata.json"))
            except Exception as e:
                _err(conn, export_id, f"{d}/metadata.json", e, stats)
                continue
            cur.execute(
                """insert into album (account_id, folder, title, description, access,
                       album_date_epoch, location, lat, lng,
                       first_export_id, last_export_id, export_ts)
                   values (%(account_id)s, %(folder)s, %(title)s, %(description)s,
                       %(access)s, %(album_date_epoch)s, %(location)s, %(lat)s, %(lng)s,
                       %(eid)s, %(eid)s, %(export_ts)s)
                   on conflict (account_id, folder) do update set
                       title = coalesce(excluded.title, album.title),
                       last_export_id = excluded.last_export_id
                   returning id""",
                {**meta, "account_id": account_id, "folder": d,
                 "eid": export_id, "export_ts": export_ts})
            out[d] = cur.fetchone()[0]
            stats["albums"] += 1
    return out


def _process_dirs(conn, dirs, by_dir, root, export_id, account_id, export_ts,
                  albums, stats) -> None:
    parsed: list[dict[str, Any]] = []

    for d in dirs:
        entries = by_dir[d]
        names = [n for n, _ in entries]
        sizes = dict(entries)
        paired, unpaired = pair_directory(names)
        stats["paired_media"] += len(paired)
        stats["unpaired_media"] += len(unpaired)

        # Reverse the pairing: a sidecar may serve several media files (an original
        # and its -edited derivative both point at the same one).
        media_for: dict[str, list[str]] = defaultdict(list)
        for media, sidecar in paired.items():
            media_for[sidecar].append(media)

        for name in names:
            if not name.casefold().endswith(".json") or name in NON_SIDECAR:
                continue
            rel = f"{d}/{name}"
            try:
                rec = parse_sidecar(on_disk(root, rel))
            except Exception as e:
                _err(conn, export_id, rel, e, stats)
                continue
            if not rec.get("title") or rec.get("photo_taken_epoch") is None:
                _err(conn, export_id, rel,
                     ValueError("sidecar lacks title or photoTakenTime"), stats)
                continue
            media = sorted(media_for.get(name, []))
            if rec.get("people") is not None:
                rec["people"] = orjson.dumps(rec["people"]).decode()
            rec.update(
                sidecar_relpath=rel,
                root=d.split("/", 1)[0],
                folder=d,
                album_id=albums.get(d),
                media_relpath=f"{d}/{media[0]}" if media else None,
                media_size=sizes.get(media[0]) if media else None,
            )
            parsed.append(rec)

    if not parsed:
        return

    with conn.cursor() as cur:
        # Photos first: the copy rows need their ids. The merge rule comes from
        # load.upsert_sql rather than being written out again here -- there should
        # be exactly one implementation of "a null never erases, and an older
        # export never overwrites a newer one".
        cur.executemany(
            upsert_sql(PHOTO.table, PHOTO.key, PHOTO.attrition, PHOTO.revisable),
            [{**r, "account_id": account_id, "first_export_id": export_id,
              "last_export_id": export_id, "export_ts": export_ts} for r in parsed])

        keys = {(r["title"], r["photo_taken_epoch"]) for r in parsed}
        cur.execute(
            "select title, photo_taken_epoch, id from photo"
            " where account_id = %s and (title, photo_taken_epoch) in"
            " (select unnest(%s::text[]), unnest(%s::bigint[]))",
            (account_id, [k[0] for k in keys], [k[1] for k in keys]))
        ids = {(t, e): i for t, e, i in cur.fetchall()}

        cur.executemany(
            """insert into photo_copy (photo_id, album_id, root, folder, url,
                   creation_epoch, image_views, sidecar_relpath, media_relpath,
                   media_size, export_id)
               values (%(photo_id)s, %(album_id)s, %(root)s, %(folder)s, %(url)s,
                   %(creation_epoch)s, %(image_views)s, %(sidecar_relpath)s,
                   %(media_relpath)s, %(media_size)s, %(eid)s)
               on conflict (export_id, sidecar_relpath) do nothing""",
            [{**r, "photo_id": ids[(r["title"], r["photo_taken_epoch"])],
              "eid": export_id} for r in parsed
             if (r["title"], r["photo_taken_epoch"]) in ids])

    stats["sidecars"] = stats.get("sidecars", 0) + len(parsed)


def _mark_dispositions(conn, export_id: int, dirs: list[str]) -> None:
    """Record what happened to each photo file.

    Without this the coverage report shows every photo file as `unhandled`, which is
    the report's drift alarm -- and an alarm that is always ringing is one nobody
    reads. Sidecars that produced a row are `parsed`; media bytes are
    `skipped`, which is the honest description of a deliberate exclusion.
    """
    with conn.cursor() as cur:
        cur.execute(
            """update ingest_file f set disposition = 'parsed', handler = 'photos',
                   ingested_at = now(), rows_ok = 1
               from photo_copy c
               where c.export_id = f.export_id and c.sidecar_relpath = f.relpath
                 and f.export_id = %s
                 and regexp_replace(f.relpath, '/[^/]*$', '') = any(%s)""",
            (export_id, dirs))
        cur.execute(
            """update ingest_file set disposition = 'skipped'
               where export_id = %s and product_id = 'photos'
                 and disposition = 'unhandled'
                 and relpath !~* '[.]json$'
                 and regexp_replace(relpath, '/[^/]*$', '') = any(%s)""",
            (export_id, dirs))


def _err(conn, export_id: int, relpath: str, exc: Exception, stats) -> None:
    stats["errors"] += 1
    with db.connect(autocommit=True) as c, c.cursor() as cur:
        # Tied to the file's census row, as ingest.py ties its own: a rescan
        # replaces the census and the error goes with it.
        cur.execute(
            """insert into ingest_error (export_id, ingest_file_id, relpath, error_class, message)
               values (%s, (select id from ingest_file where export_id = %s and relpath = %s),
                       %s, %s, %s)""",
            (export_id, export_id, relpath, relpath, type(exc).__name__, str(exc)[:2000]))
