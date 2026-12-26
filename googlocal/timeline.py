"""Every dated record as a star in one night sky, from the Big Bang to the heat death.

Two halves. The page gets every timestamp at once (4 bytes a record, no content),
so zooming never waits for the database. Content is read only when a person points
at a star or opens it, for that moment and those kinds.

Times are WALL CLOCK milliseconds in ZONE: what a clock on the wall said there. Every
day then has 24 hours. The price, where clocks change, is one hour a year that holds
two hours' records and one that holds none.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import struct
import threading
import time
from array import array
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

from .config import DATA_ROOT, ZONE

PAGE = Path(__file__).with_name("timeline.html")
CACHE = DATA_ROOT / "timeline.bin.gz"
REBUILD_AT_MOST_EVERY = 1800
MAX_RECORDS = 200
DAY_MS = 86_400_000
GAP = 0xFFFFFFFF


@dataclass(frozen=True)
class Stream:
    """One table's worth of stars. `when` is its timestamptz; `key` is the indexed
    column under it and how many of its units make a second (0: a timestamptz)."""
    id: str
    kind: str
    one: str                                     # what one record is
    table: str
    when: str
    key: tuple[str, int]
    title: str
    text: str = "null"
    link: str = "null"
    where: str = "true"
    all_day: bool = False
    heavy: bool = False                          # left out of the home position


_MAP = "'https://www.google.com/maps?q=' || {0} || ',' || {1}"

STREAMS = (
    Stream("mail", "Email", "Email", "mail_message", "sent_at", ("date_epoch", 1),
           "subject", "concat_ws(E'\\n', 'From ' || concat_ws(' ', from_name, from_addr), left(body_text, 4000))",
           "'gmail:' || message_id"),
    Stream("photo", "Photos and videos", "Photo or video", "photo", "taken_at", ("photo_taken_epoch", 1),
           "title", "description",
           "(select c.url from photo_copy c where c.photo_id = photo.id and starts_with(c.url, 'http') limit 1)"),
    Stream("drive", "Files", "File last changed", "drive_file", "modified_at", ("modified_at", 0),
           "filename", "concat_ws(' · ', folder, pg_size_pretty(size_bytes))",
           where="export_id = (select max(export_id) from drive_file)"),
    Stream("activity", "Searches and activity", "Activity", "activity", "at", ("ts_epoch", 1),
           "concat_ws(' ', action, title)", "activity_product", "title_url"),
    Stream("chrome", "Web browsing", "Page visit", "chrome_history", "ts", ("ts_epoch", 1),
           "title", "url", "url"),
    Stream("visit", "Places and travel", "Visit", "place_visit", "to_timestamp(start_epoch)", ("start_epoch", 1),
           "coalesce(name, 'Unnamed place')",
           "concat_ws(E'\\n', address, 'Until ' || to_char(to_timestamp(end_epoch) at time zone '" + ZONE
           + "', 'FMDD Mon YYYY HH24:MI'))", _MAP.format("lat_e7 / 1e7", "lng_e7 / 1e7")),
    Stream("saved", "Places and travel", "Saved place", "saved_place", "published_at", ("published_at", 0),
           "name", "address", "maps_url"),
    Stream("review", "Places and travel", "Review", "place_review", "published_at", ("published_at", 0),
           "business_name", "concat_ws(E'\\n', star_rating || ' of 5 stars', comment)", "maps_url"),
    Stream("location", "Location points", "Location point", "location", "ts", ("ts_epoch", 1),
           "concat(round(lat_e7 / 1e7, 5), ', ', round(lng_e7 / 1e7, 5))",
           "'Accurate to ' || accuracy || ' m'", _MAP.format("lat_e7 / 1e7", "lng_e7 / 1e7"), heavy=True),
    Stream("sms", "Texts, calls and chats", "Text", "voice_message", "sent_at", ("sent_at", 0),
           "coalesce(sender_name, sender_number)", "text"),
    Stream("call", "Texts, calls and chats", "Call or voicemail", "voice_record", "started_at", ("started_at", 0),
           "concat_ws(' · ', record_type, coalesce(contact_name, contact_number))",
           "concat_ws(E'\\n', duration_s || ' seconds', transcript)"),
    Stream("chat", "Texts, calls and chats", "Chat message", "chat_message", "sent_at", ("ts_epoch", 1),
           "coalesce(creator_name, creator_email)", "text"),
    Stream("hangouts", "Texts, calls and chats", "Hangouts message", "hangouts_event", "sent_at", ("ts_epoch", 1),
           "event_type", "text"),
    Stream("event", "Calendar, contacts and notes", "Calendar event", "calendar_event", "starts_at",
           ("starts_at", 0), "summary", "concat_ws(E'\\n', location, left(description, 4000))",
           where="not coalesce(all_day, false)"),
    Stream("allday", "Calendar, contacts and notes", "All-day event", "calendar_event", "starts_at",
           ("starts_at", 0), "summary", "concat_ws(E'\\n', location, left(description, 4000))",
           where="all_day", all_day=True),
    Stream("note", "Calendar, contacts and notes", "Note last changed", "keep_note", "edited_at", ("edited_at", 0),
           "coalesce(nullif(title, ''), 'Untitled note')", "left(text_content, 4000)"),
    Stream("task", "Calendar, contacts and notes", "Task last changed", "task", "updated_at", ("updated_at", 0),
           "title", "notes"),
    Stream("playlist", "YouTube", "Added to a playlist", "youtube_playlist_item", "added_at", ("added_at", 0),
           "'Video ' || video_id", "null", "'https://www.youtube.com/watch?v=' || video_id"),
    Stream("subscription", "YouTube", "Subscribed", "youtube_subscription", "subscribed_at", ("subscribed_at", 0),
           "title", "left(description, 1000)", "'https://www.youtube.com/channel/' || channel_id"),
    Stream("home", "Home", "Device event", "home_event", "at", ("at", 0),
           "coalesce(raw->>'room_name', trait_label, event_data_type, event_type)",
           "concat_ws(' · ', structure_name, event_type, event_data_type, resource_type)"),
    Stream("nest", "Home", "Alert", "nest_notification", "notified_at", ("notified_at", 0), "notification_type"),
    Stream("fit", "Health and fitness", "Measurement", "fit_data_point", "starts_at", ("start_nanos", 10**9),
           "replace(replace(data_type, 'com.google.', ''), '_', ' ')", "left(value::text, 300)", heavy=True),
    Stream("play", "Apps and purchases", "App installed", "play_install", "installed_at", ("installed_at", 0),
           "package", "concat_ws(' · ', device_name, device_model)"),
)


def _wall(expr: str) -> str:
    return f"floor(extract(epoch from (({expr}) at time zone '{ZONE}')) * 1000)::bigint"


# -- every timestamp ----------------------------------------------------------

def encode(times) -> tuple[int, int, array]:
    """(count, first, gaps) of sorted milliseconds. A gap past 32 bits is written
    as GAP words, each meaning "this much further, and no record here"."""
    out, prev, first, n = array("I"), 0, 0, 0
    for t in times:
        if n == 0:
            first = prev = t
        d = t - prev
        while d >= GAP:
            out.append(GAP)
            d -= GAP
        out.append(d)
        prev, n = t, n + 1
    return n, first, out


def _signature(conn) -> str:
    with conn.cursor() as cur:
        # Photos and visits are loaded after the rest, by commands of their own.
        cur.execute("""select max(ingested_at), count(ingested_at), (select count(*) from photo),
                              (select count(*) from place_visit) from ingest_file""")
        seen = cur.fetchone()
    return hashlib.sha256(repr((seen, ZONE, STREAMS)).encode()).hexdigest()[:16]


def build(connect, path: Path = CACHE) -> None:
    head, bodies = [], []
    with connect() as conn:
        sig = _signature(conn)
        for s in STREAMS:
            with conn.cursor(name=f"timeline_{s.id}", binary=True) as cur:
                cur.itersize = 50_000
                cur.execute(f"select {_wall(s.when)} from {s.table}"
                            f" where {s.where} and ({s.when}) is not null order by 1")
                n, first, body = encode(r[0] for r in cur)
            head.append({"id": s.id, "kind": s.kind, "one": s.one, "count": n, "first": first,
                         "words": len(body), "allDay": s.all_day, "heavy": s.heavy})
            bodies.append(body.tobytes())
    meta = json.dumps({"built": datetime.now(UTC).isoformat(), "signature": sig, "zone": ZONE,
                       "streams": head}).encode()
    meta += b" " * (-len(meta) % 4)                        # the words after it must be aligned
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh, gzip.GzipFile(fileobj=fh, mode="wb", compresslevel=1) as z:
        z.write(struct.pack("<I", len(meta)) + meta)
        for b in bodies:
            z.write(b)
    tmp.replace(path)


def _built_signature(path: Path) -> str | None:
    try:
        with gzip.open(path, "rb") as z:
            return json.loads(z.read(struct.unpack("<I", z.read(4))[0]))["signature"]
    except (OSError, ValueError, KeyError, struct.error, EOFError):
        return None


_building = threading.Lock()


def data(connect) -> bytes | None:
    """The newest file there is, and a rebuild behind it when the database has
    moved on. None: the first one is still being built."""
    have = _built_signature(CACHE)
    if have is None or time.time() - CACHE.stat().st_mtime > REBUILD_AT_MOST_EVERY:
        with connect() as conn:
            stale = have != _signature(conn)

        def run():
            with _building:
                build(connect)
        if stale and not _building.locked():
            threading.Thread(target=run, daemon=True).start()
    return CACHE.read_bytes() if have else None


# -- the records behind a star -------------------------------------------------

_EPOCH = datetime(1970, 1, 1)
_LO = int((datetime(1, 1, 3) - _EPOCH).total_seconds() * 1000)
_HI = int((datetime(9999, 12, 29) - _EPOCH).total_seconds() * 1000)


def _safe_link(link: str | None) -> str | None:
    if link and link.startswith("gmail:"):
        return "https://mail.google.com/mail/u/0/#search/rfc822msgid%3A" + quote(link[6:].strip("<> "), safe="")
    return link if link and link.startswith(("https://", "http://")) else None


def records(conn, lo_ms: float, hi_ms: float, ids: set[str]) -> list[dict]:
    """The first MAX_RECORDS records of these streams in [lo, hi) wall time."""
    lo, hi = (int(max(_LO, min(_HI, x))) for x in (lo_ms, hi_ms))
    out = []
    for s in STREAMS:
        if s.id not in ids or lo >= hi:
            continue
        # The wall clock is what counts, and it cannot use an index. The zone is
        # never 14 hours from UTC, so this wider range on the indexed column can.
        a = _EPOCH + timedelta(milliseconds=lo, hours=-14 - 24 * s.all_day)
        b = _EPOCH + timedelta(milliseconds=hi, hours=14)
        col, per_s = s.key
        if per_s:
            bounds = tuple(int((x - _EPOCH).total_seconds()) * per_s for x in (a, b))
            if per_s > 1:                                  # nanoseconds only fit 1678 to 2262
                bounds = tuple(max(-2**63, min(2**63 - 1, x)) for x in bounds)
        else:
            bounds = (a.replace(tzinfo=UTC), b.replace(tzinfo=UTC))
        # An all-day event belongs to every hour of its day, not to midnight.
        since = lo - DAY_MS + 1 if s.all_day else lo
        with conn.cursor() as cur:
            cur.execute(f"select {_wall(s.when)} as t, {s.title}, {s.text}, {s.link} from {s.table}"
                        f" where {s.where} and {col} between %s and %s"
                        f" and {_wall(s.when)} >= %s and {_wall(s.when)} < %s"
                        f" order by t limit {MAX_RECORDS}", (*bounds, since, hi))
            out += [{"t": t, "one": s.one, "allDay": s.all_day, "title": (title or "").strip() or s.one,
                     "text": (text or "").strip(), "link": _safe_link(link)}
                    for t, title, text, link in cur.fetchall()]
    out.sort(key=lambda r: r["t"])
    return out[:MAX_RECORDS]
