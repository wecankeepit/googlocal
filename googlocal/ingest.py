"""Run handlers over a scanned export and load the results.

Order of operations matters: `scan` records a census of every file first, then
`ingest` walks that census. This means the set of files is settled and queryable
before any parsing happens, so a crash mid-ingest leaves a coherent picture of what
was seen versus what was processed.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Iterator

import orjson
import psycopg

from . import db, derived
from .handlers import (
    IGNORE,
    activity,
    blogger,
    calendar,
    chat,
    chrome,
    contacts,
    device_timeline,
    fi,
    fit,
    hangouts,
    home,
    keep,
    location,
    mail,
    play,
    rawjson,
    resolve,
    tasks,
    voice,
    youtube,
)
from .handlers import groups as groups_h
from .load import chunked, upsert_sql
from .model import ParseContext
from .paths import on_disk
from .targets import (
    ACTIVITY,
    ACTIVITY_SEGMENT_DEVICE,
    BLOG_POST,
    CALENDAR,
    CALENDAR_EVENT,
    CHAT_GROUP,
    CHAT_MESSAGE,
    CHROME_AUTOFILL_ENTRY,
    CHROME_AUTOFILL_PROFILE,
    CHROME_HISTORY,
    CHROME_SESSION_NAVIGATION,
    CONTACT,
    DEVICE_ACTIVITY_RECORD,
    FI_VOICEMAIL,
    FIT_DAILY,
    FIT_DATA_POINT,
    GROUP_MEMBER,
    GROUP_MESSAGE,
    HANGOUTS_CONVERSATION,
    HANGOUTS_EVENT,
    HOME_EVENT,
    KEEP_NOTE,
    LOCATION,
    LOCATION_DEVICE,
    LOCATION_PROFILE_PLACE,
    LOCATION_TRAVEL_MODE,
    MAIL_MESSAGE,
    PLACE_VISIT_DEVICE,
    PLAY_INSTALL,
    RAW_DOCUMENT,
    TASK,
    TASK_LIST,
    TIMELINE_MEMORY,
    VOICE_MESSAGE,
    VOICE_RECORD,
    YOUTUBE_PLAYLIST,
    YOUTUBE_PLAYLIST_ITEM,
    YOUTUBE_SUBSCRIPTION,
    YOUTUBE_SUBSCRIPTION_CSV,
    Target,
)

BATCH = 5_000

# Handler function -> where its rows go.
#
# A handler whose file feeds several tables maps to a dict keyed by the `_table`
# tag its rows carry. Tasks is the case: one Tasks.json holds both task lists and
# the tasks inside them.
TARGETS: dict[Any, Target | dict[str, Target]] = {
    location.parse_records: LOCATION,
    location.parse_settings: LOCATION_DEVICE,
    chrome.parse_history: {"chrome_history": CHROME_HISTORY,
                          "chrome_session_navigation": CHROME_SESSION_NAVIGATION},
    keep.parse_note: KEEP_NOTE,
    tasks.parse_tasks: {"task_list": TASK_LIST, "task": TASK},
    chrome.parse_autofill: {"chrome_autofill_entry": CHROME_AUTOFILL_ENTRY,
                            "chrome_autofill_profile": CHROME_AUTOFILL_PROFILE},
    contacts.parse_vcf: CONTACT,
    calendar.parse_ics: {"calendar": CALENDAR, "calendar_event": CALENDAR_EVENT},
    chat.parse_group: {"chat_group": CHAT_GROUP},
    chat.parse_messages: {"chat_message": CHAT_MESSAGE},
    play.parse_installs: PLAY_INSTALL,
    activity.parse_my_activity: ACTIVITY,
    activity.parse_gemini_json: ACTIVITY,
    youtube.parse_history: ACTIVITY,
    youtube.parse_subscriptions: YOUTUBE_SUBSCRIPTION,
    youtube.parse_subscriptions_csv: YOUTUBE_SUBSCRIPTION_CSV,
    youtube.parse_history_json: ACTIVITY,
    youtube.parse_playlists_index: {"youtube_playlist": YOUTUBE_PLAYLIST},
    youtube.parse_playlist_videos: {"youtube_playlist_item": YOUTUBE_PLAYLIST_ITEM},
    youtube.parse_playlist: {"youtube_playlist": YOUTUBE_PLAYLIST,
                             "youtube_playlist_item": YOUTUBE_PLAYLIST_ITEM},
    voice.parse_record: {"voice_record": VOICE_RECORD,
                         "voice_message": VOICE_MESSAGE},
    fit.parse_daily: FIT_DAILY,
    fit.parse_all_data: FIT_DATA_POINT,
    fi.parse_voicemail: FI_VOICEMAIL,
    rawjson.parse_json_document: RAW_DOCUMENT,
    rawjson.parse_csv_document: RAW_DOCUMENT,
    rawjson.parse_text_document: RAW_DOCUMENT,
    rawjson.parse_html_document: RAW_DOCUMENT,
    rawjson.parse_kmz_document: RAW_DOCUMENT,
    rawjson.parse_sniffed_document: RAW_DOCUMENT,
    blogger.parse_atom: BLOG_POST,
    groups_h.parse_group_mbox: GROUP_MESSAGE,
    groups_h.parse_members: GROUP_MEMBER,
    home.parse_home_history: HOME_EVENT,
    mail.parse_mbox: MAIL_MESSAGE,
    hangouts.parse_hangouts: {"hangouts_conversation": HANGOUTS_CONVERSATION,
                              "hangouts_event": HANGOUTS_EVENT},
    device_timeline.parse_device_timeline: {
        "place_visit": PLACE_VISIT_DEVICE, "activity_segment": ACTIVITY_SEGMENT_DEVICE,
        "location": LOCATION, "device_activity_record": DEVICE_ACTIVITY_RECORD,
        "timeline_memory": TIMELINE_MEMORY, "location_profile_place": LOCATION_PROFILE_PLACE,
        "location_travel_mode": LOCATION_TRAVEL_MODE},
}


def subpath(relpath: str) -> str:
    """Path below the product directory. Rules match this, not the full path.

    A file at the export root has no product directory above it -- Takeout writes
    the mbox beside the product folders rather than inside Mail/ -- so its
    own name is the subpath.
    """
    head, sep, rest = relpath.partition("/")
    return rest if sep else head


def ingest_export(label: str, *, limit_product: str | None = None,
                  progress: bool = True, reprocess: bool = False) -> dict[str, int]:
    stats = {"files": 0, "rows_ok": 0, "rows_err": 0, "ignored": 0, "unhandled": 0}

    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """select e.id, e.account_id, extract(epoch from e.export_ts)::bigint,
                          e.root_path, e.locale
                   from export e where e.label = %s""", (label,))
            row = cur.fetchone()
            if not row:
                raise SystemExit(f"no export labelled {label!r}")
            export_id, account_id, export_ts, root_path, locale = row

            # Only files nothing has claimed yet, unless asked to redo everything.
            # Re-running a finished product is safe (ingestion is idempotent) but
            # needlessly re-reads gigabytes.
            #
            # `--reprocess` DOES NOT UN-IGNORE A FILE, and this is the trap: the
            # flag you reach for after changing a rule is the one that cannot
            # show you the change. `ignored` is not in the list below, so a file
            # a rule dismissed stays dismissed no matter how many times this runs
            # -- the rule that dismissed it is never consulted again.
            #
            # After editing handlers/__init__.py, RE-SCAN. `scan` recomputes
            # every disposition from the rules; this only revisits what scan left
            # open.
            states = ("unhandled", "parsed") if reprocess else ("unhandled",)
            q = ("select id, relpath, product_id from ingest_file"
                 " where export_id = %s and disposition = any(%s)")
            params: list[Any] = [export_id, list(states)]
            if limit_product:
                q += " and product_id = %s"
                params.append(limit_product)
            cur.execute(q + " order by relpath", params)
            files = cur.fetchall()

        root = Path(root_path)
        for file_id, relpath, product_id in files:
            handler = resolve(product_id, subpath(relpath))

            if handler is None:
                _set_disposition(conn, file_id, "unhandled")
                stats["unhandled"] += 1
                continue
            if handler is IGNORE:
                _set_disposition(conn, file_id, "ignored")
                stats["ignored"] += 1
                continue

            target = TARGETS.get(handler)
            if target is None:
                _set_disposition(conn, file_id, "unhandled")
                stats["unhandled"] += 1
                continue

            ctx = ParseContext(export_id=export_id, account_id=account_id,
                               export_ts=export_ts, relpath=relpath, locale=locale)
            ok, err = _run(conn, on_disk(root, relpath), ctx, handler, target,
                           export_id=export_id, account_id=account_id,
                           file_id=file_id, product_id=product_id)
            stats["files"] += 1
            stats["rows_ok"] += ok
            stats["rows_err"] += err
            if progress:
                print(f"  {relpath:<58} {ok:>9,} rows  {err:>4} err",
                      file=sys.stderr, flush=True)
        derived.refresh(conn)
    return stats


def _set_disposition(conn, file_id: int, disposition: str) -> None:
    with conn.cursor() as cur:
        cur.execute("update ingest_file set disposition = %s where id = %s",
                    (disposition, file_id))


def _run(conn, path: Path, ctx: ParseContext, handler, target, *,
         export_id: int, account_id: int, file_id: int,
         product_id: str | None = None) -> tuple[int, int]:
    # Normalize single- and multi-table handlers to one shape: `None` is the tag
    # for rows that carry no `_table`.
    routes: dict[str | None, Target] = (
        target if isinstance(target, dict) else {None: target})
    sql = {
        tag: upsert_sql(t.table, t.key, t.attrition, t.revisable, conflict=t.conflict)
        for tag, t in routes.items()
    }
    ok = err = 0

    def rows() -> Iterator[tuple[str | None, dict[str, Any]]]:
        nonlocal err
        for item in handler(path, ctx):
            if isinstance(item, Exception):
                err += 1
                _record_error(conn, export_id, file_id, ctx.relpath, item)
                continue
            tag = item.pop("_table", None)
            item.pop("_row", None)
            if tag not in routes:
                err += 1
                _record_error(conn, export_id, file_id, ctx.relpath,
                              ValueError(f"handler emitted unknown table tag {tag!r}"))
                continue
            _scrub(item)
            item["account_id"] = account_id
            if "product_id" in routes[tag].attrition and "product_id" not in item:
                item["product_id"] = product_id
            item["first_export_id"] = export_id
            item["last_export_id"] = export_id
            item["export_ts"] = ctx.export_ts_iso
            for c in routes[tag].json_cols:
                if item.get(c) is not None:
                    item[c] = orjson.dumps(item[c]).decode()
            yield tag, item

    for batch in chunked(rows(), BATCH):
        # Rows must be applied in emission order when tables reference each other
        # (a task list before its tasks), so group into runs rather than reordering.
        for tag, run in _runs(batch):
            try:
                with conn.cursor() as cur:
                    cur.executemany(sql[tag], run)
                conn.commit()
                ok += len(run)
            except psycopg.Error as e:
                conn.rollback()
                if _is_code_defect(e):
                    # A missing parameter or unknown column is a bug in the handler
                    # or target, not a bad row -- every row will fail identically.
                    # Replaying them one at a time to learn that helps nobody.
                    # Record once and stop.
                    _record_error(conn, export_id, file_id, ctx.relpath, e)
                    err += len(run)
                    raise SystemExit(
                        f"handler/target mismatch on {ctx.relpath}: {e}") from e
                # One poison row must not cost its neighbours. Replay row by row so
                # only the genuinely bad rows are lost.
                good, bad = _replay(conn, sql[tag], run, export_id, file_id,
                                    ctx.relpath)
                ok += good
                err += bad

    with conn.cursor() as cur:
        cur.execute(
            "update ingest_file set disposition='parsed', rows_ok=%s, rows_err=%s,"
            " handler=%s, ingested_at=now() where id=%s",
            (ok, err, getattr(handler, "__name__", str(handler)), file_id))
    conn.commit()
    return ok, err


def _scrub(row: dict[str, Any]) -> None:
    """Strip NUL bytes from every string value, in place.

    PostgreSQL `text` cannot store U+0000 at all -- not in a text column and not
    inside jsonb, which rejects the escape sequence too. Real exports contain
    them, in mail subjects for one.

    Applied centrally rather than per handler because any product can carry one,
    and a single NUL otherwise fails the whole batch it lands in.
    """
    for key, value in row.items():
        if not isinstance(value, str):
            continue
        if "\x00" in value:
            value = value.replace("\x00", "")
        # JSON already serialized by the handler carries NUL as an escape
        # sequence, which jsonb rejects just as firmly as the raw byte.
        if "\\u0000" in value:
            value = value.replace("\\u0000", "")
        row[key] = value


def _is_code_defect(exc: psycopg.Error) -> bool:
    """True when the failure is ours, not the data's.

    ProgrammingError covers missing query parameters, unknown columns and syntax
    errors -- conditions under which every row in the batch fails identically.
    IntegrityError and DataError, by contrast, are genuinely row-specific.
    """
    return isinstance(exc, (psycopg.ProgrammingError, psycopg.OperationalError))


def _runs(batch: list[tuple[str | None, dict]]):
    """Split a mixed batch into consecutive same-table runs, preserving order."""
    if not batch:
        return
    tag, run = batch[0][0], [batch[0][1]]
    for t, row in batch[1:]:
        if t == tag:
            run.append(row)
        else:
            yield tag, run
            tag, run = t, [row]
    yield tag, run


def _replay(conn, sql: str, batch: list[dict], export_id: int, file_id: int,
            relpath: str) -> tuple[int, int]:
    """Insert a failed batch one row at a time to isolate the bad ones.

    Committing per row rather than using savepoints is deliberate. Savepoints open
    a subtransaction each, and a long-running file exhausts
    `max_locks_per_transaction`. Since re-ingesting is idempotent, a partially applied
    file is safe to simply re-run.
    """
    good = bad = 0
    for row in batch:
        try:
            with conn.cursor() as cur:
                cur.execute(sql, row)
            conn.commit()
            good += 1
        except psycopg.Error as e:
            conn.rollback()
            bad += 1
            _record_error(conn, export_id, file_id, relpath, e, raw=row)
    return good, bad


_ERR_CONN = None


def _error_connection():
    """One long-lived connection for error recording.

    Errors are written on a SEPARATE connection so that recording a failure cannot
    itself be rolled back by the transaction that failed -- but it must be the same
    connection every time: opening a fresh one per error makes a file with many
    failures take minutes.
    """
    global _ERR_CONN
    if _ERR_CONN is None or _ERR_CONN.closed:
        _ERR_CONN = psycopg.connect(db.dsn(), autocommit=True)
    return _ERR_CONN


def _record_error(conn, export_id: int, file_id: int, relpath: str, exc: Exception,
                  row_index: int | None = None, raw: dict | None = None) -> None:
    """Record a failure as a queryable row."""
    payload = None
    if raw is not None:
        payload = orjson.dumps(
            {k: v for k, v in raw.items() if k != "activity"}, default=str
        ).decode()
    with _error_connection().cursor() as cur:
        cur.execute(
            """insert into ingest_error
                 (export_id, ingest_file_id, relpath, row_index, error_class, message, raw)
               values (%s, %s, %s, %s, %s, %s, %s)""",
            (export_id, file_id, relpath, row_index,
             type(exc).__name__, str(exc)[:2000], payload))
