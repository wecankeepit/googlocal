"""YouTube: subscriptions, playlists, and history.

Watch and search history use the very same "outer-cell" HTML as My Activity, so
they are parsed by that module and land in `activity`. Only the tagging differs:
the subfolder is "history", which is not a useful product label, so it is derived
from the filename instead.

Playlist CSVs have an unusual TWO-SECTION shape: playlist metadata, a blank line,
then a second header row and the video list. `csv.reader` handles neither section
boundary nor the re-heading, so the split is explicit.
"""

from __future__ import annotations

import csv
import re
from datetime import UTC, datetime
from io import StringIO
from pathlib import Path
from typing import Any, Iterator

import orjson

from ..model import ParseContext, Res
from ..paths import nfc
from . import activity as activity_mod

#: filename stem -> the activity_product tag used in the `activity` table.
HISTORY_PRODUCTS = {
    "watch-history": "YouTube Watch",
    "search-history": "YouTube Search",
}


def parse_history(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    """YouTube history HTML -> activity rows, tagged by filename."""
    product = HISTORY_PRODUCTS.get(nfc(path.stem), f"YouTube {nfc(path.stem)}")
    for item in activity_mod.parse_my_activity(path, ctx):
        if isinstance(item, Exception):
            yield item
            continue
        item["activity_product"] = product
        yield item


def _ts(s: str | None) -> datetime | None:
    """Parse either ISO-8601 or YouTube's CSV "YYYY-MM-DD HH:MM:SS UTC"."""
    if not s:
        return None
    s = s.strip()
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        pass
    try:
        return datetime.strptime(s, "%Y-%m-%d %H:%M:%S %Z").replace(
            tzinfo=UTC)
    except ValueError:
        return None


def parse_subscriptions(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    try:
        doc = orjson.loads(path.read_bytes())
    except Exception as e:
        yield e
        return

    for i, sub in enumerate(doc):
        try:
            snip = sub.get("snippet") or {}
            details = sub.get("contentDetails") or {}
            # resourceId.channelId is the channel subscribed TO; snippet.channelId
            # is our own channel. Mixing them up makes every row self-referential.
            channel_id = (snip.get("resourceId") or {}).get("channelId")
            if not channel_id:
                raise ValueError("subscription has no resourceId.channelId")
            yield {
                "channel_id": channel_id,
                "title": snip.get("title"),
                "description": snip.get("description") or None,
                "subscribed_at": _ts(snip.get("publishedAt")),
                "owner_channel_id": snip.get("channelId"),
                "total_item_count": details.get("totalItemCount"),
                "_row": i,
            }
        except Exception as e:
            yield e


def parse_playlist(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    """One playlist CSV -> a playlist row plus its items."""
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except Exception as e:
        yield e
        return

    meta_block, _, items_block = text.partition("\n\n")
    playlist_id = None

    try:
        rows = list(csv.DictReader(StringIO(meta_block.strip())))
        if not rows:
            raise ValueError("playlist CSV has no metadata row")
        m = rows[0]
        playlist_id = m.get("Playlist Id")
        if not playlist_id:
            raise ValueError("playlist CSV has no Playlist Id")
        yield {
            "_table": "youtube_playlist",
            "playlist_id": playlist_id,
            "channel_id": m.get("Channel Id"),
            "title": m.get("Title"),
            "description": m.get("Description") or None,
            "visibility": m.get("Visibility"),
            "created_at": _ts(m.get("Time Created")),
            "updated_at": _ts(m.get("Time Updated")),
            "_row": 0,
        }
    except Exception as e:
        yield e
        return

    if not items_block.strip():
        return

    for i, row in enumerate(csv.DictReader(StringIO(items_block.strip()))):
        try:
            video_id = (row.get("Video Id") or "").strip()
            if not video_id:
                continue          # trailing blank lines are normal here
            yield {
                "_table": "youtube_playlist_item",
                "playlist_id": playlist_id,
                "video_id": video_id,
                "added_at": _ts(row.get("Time Added")),
                "_row": i,
            }
        except Exception as e:
            yield e


# ------------------------------------------------------------- newer file shapes

#: The verbs a YouTube history title can begin with when it links an object.
#: The HTML parser stores these as `action` with the link text as `title`, and the
#: JSON joins them with a PLAIN space ("Watched Some video"), never the NBSP the
#: HTML carries. A title with any other start ("Used Shorts creation tools") is stored
#: whole as `action`, as the HTML parser stores it.
JSON_HISTORY_VERBS = ("Searched for", "Watched")


def history_row_from_json(rec: dict) -> dict[str, Any]:
    """One My Activity-style JSON record -> the row parse_cell makes from HTML,
    so the same event from either format is one row."""
    full = rec.get("title") or ""
    url = rec.get("titleUrl") or None
    action, title = full or None, None
    if url:
        for verb in JSON_HISTORY_VERBS:
            if full.startswith(verb + " "):
                action, title = verb, full[len(verb) + 1:]
                break
    ts = datetime.fromisoformat(rec["time"].replace("Z", "+00:00"))
    extra = {k: rec[k] for k in ("subtitles", "details", "activityControls", "description",
                                 "safeHtmlItem") if rec.get(k)}
    return {
        "header": rec.get("header") or None,
        "action": action,
        "title": title,
        "title_url": url,
        "ts_epoch": int(ts.timestamp()),          # whole seconds, as the HTML has them
        "products": orjson.dumps(rec["products"]).decode() if rec.get("products") else None,
        "details": orjson.dumps(extra).decode() if extra else None,
        "source_format": "json",
    }


def parse_history_json(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    """watch-history.json / search-history.json -> activity, tagged as the HTML is."""
    product = HISTORY_PRODUCTS.get(nfc(path.stem), f"YouTube {nfc(path.stem)}")
    try:
        doc = orjson.loads(path.read_bytes())
    except Exception as e:
        yield e
        return
    for i, rec in enumerate(doc):
        try:
            row = history_row_from_json(rec)
            row["activity_product"] = product
            row["_row"] = i
            yield row
        except Exception as e:
            yield e


def parse_subscriptions_csv(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    """subscriptions.csv (Channel Id, Channel Url, Channel Title). It carries no
    description, subscription date or item count, and target YOUTUBE_SUBSCRIPTION_CSV
    does not write the count, so an older export's values stand."""
    try:
        with path.open(newline="", encoding="utf-8-sig") as fh:
            rows = list(csv.DictReader(fh))
    except Exception as e:
        yield e
        return
    for i, r in enumerate(rows):
        cid = (r.get("Channel Id") or "").strip()
        if not cid:
            yield ValueError("subscriptions.csv row has no Channel Id")
            continue
        yield {"channel_id": cid, "title": r.get("Channel Title") or None,
               "description": None, "subscribed_at": None, "owner_channel_id": None,
               "_row": i}


_SANITISE = re.compile(r"[/\\:*?\"<>|']")


def _playlists_index(directory: Path) -> list[dict]:
    rows = []
    for f in sorted(directory.glob("playlists*.csv")):
        if not re.fullmatch(r"playlists(\(\d+\))?\.csv", f.name):
            continue
        with f.open(newline="", encoding="utf-8-sig") as fh:
            rows += list(csv.DictReader(fh))
    return rows


def parse_playlists_index(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    """playlists.csv / playlists(1).csv: one row per playlist."""
    try:
        with path.open(newline="", encoding="utf-8-sig") as fh:
            rows = list(csv.DictReader(fh))
    except Exception as e:
        yield e
        return
    for i, m in enumerate(rows):
        pid = (m.get("Playlist ID") or "").strip()
        if not pid:
            yield ValueError("playlists.csv row has no Playlist ID")
            continue
        yield {"_table": "youtube_playlist", "playlist_id": pid, "channel_id": None,
               "title": m.get("Playlist Title (Original)") or None,
               "description": m.get("Playlist Description (Original)") or None,
               "visibility": m.get("Playlist Visibility") or None,
               "created_at": _ts(m.get("Playlist Create Timestamp")),
               "updated_at": _ts(m.get("Playlist Update Timestamp")), "_row": i}


def playlist_for_file(name: str, index: list[dict], first_item: str | None) -> str:
    """The playlist id a "<title>-videos[(n)].csv" belongs to. Pure.

    The file names the playlist only by its title, with ' / : etc. turned into
    '_'. Where two playlists share a title, the file belongs to the one created at
    exactly the instant of its earliest item. Anything else refuses.
    """
    stem = re.sub(r"-videos(\(\d+\))?\.csv$", "", name)
    hits = [m for m in index if stem in ((m.get("Playlist Title (Original)") or ""),
                                         _SANITISE.sub("_", m.get("Playlist Title (Original)") or ""))]
    if len(hits) == 1:
        return hits[0]["Playlist ID"]
    if not hits:
        raise ValueError(f"no playlist in playlists*.csv is titled {stem!r}")
    created = [m for m in hits if first_item and _ts(m.get("Playlist Create Timestamp")) == _ts(first_item)]
    if len(created) == 1:
        return created[0]["Playlist ID"]
    raise ValueError(f"{len(hits)} playlists are titled {stem!r} and the earliest item "
                     f"({first_item}) matches the creation of {len(created)} -- not guessing")


def parse_playlist_videos(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    """<title>-videos.csv: Video ID, Playlist Video Creation Timestamp."""
    try:
        with path.open(newline="", encoding="utf-8-sig") as fh:
            rows = [r for r in csv.DictReader(fh) if (r.get("Video ID") or "").strip()]
        first = min((r.get("Playlist Video Creation Timestamp") or "" for r in rows), default=None)
        pid = playlist_for_file(nfc(path.name), _playlists_index(path.parent), first or None)
    except Exception as e:
        yield e
        return
    for i, r in enumerate(rows):
        yield {"_table": "youtube_playlist_item", "playlist_id": pid,
               "video_id": r["Video ID"].strip(),
               "added_at": _ts(r.get("Playlist Video Creation Timestamp")), "_row": i}
