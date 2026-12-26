"""Google Chat: conversations and messages.

`created_date` is a HUMAN-READABLE STRING -- "Friday, January 1, 2016 at
8:03:31 PM UTC" -- not an epoch or an ISO instant. It is also locale-dependent,
which is another reason to force the account language to English before exporting.

The day-of-month is not zero-padded, and the trailing zone is a name rather than
an offset, so strptime needs help on both counts.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

import orjson

from ..model import ParseContext, Res

# "Friday, January 1, 2016 at 8:03:31 PM UTC"
_DATE = re.compile(
    r"^\w+,\s+(?P<month>\w+)\s+(?P<day>\d{1,2}),\s+(?P<year>\d{4})\s+at\s+"
    r"(?P<h>\d{1,2}):(?P<m>\d{2}):(?P<s>\d{2})\s*(?P<ampm>AM|PM)?\s*(?P<tz>\S+)?$"
)
_MONTHS = {m: i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July", "August",
     "September", "October", "November", "December"], start=1)}

# Google emits a zone NAME, not an offset. Only these are mapped; anything else is
# an error rather than a silent guess.
_ZONES = {
    "UTC": 0, "GMT": 0,
    "EST": -5, "EDT": -4, "CST": -6, "CDT": -5,
    "MST": -7, "MDT": -6, "PST": -8, "PDT": -7,
}


def parse_created(s: str) -> int:
    """Parse Chat's human-readable timestamp to epoch seconds."""
    m = _DATE.match(s.strip())
    if not m:
        raise ValueError(f"unparseable chat timestamp: {s!r}")
    month = _MONTHS.get(m["month"])
    if month is None:
        raise ValueError(f"unknown month {m['month']!r} (non-English export?)")
    hour = int(m["h"])
    ampm = m["ampm"]
    if ampm == "PM" and hour != 12:
        hour += 12
    elif ampm == "AM" and hour == 12:
        hour = 0
    offset = _ZONES.get((m["tz"] or "UTC").upper())
    if offset is None:
        raise ValueError(f"unknown timezone {m['tz']!r}")
    dt = datetime(int(m["year"]), month, int(m["day"]), hour, int(m["m"]),
                  int(m["s"]), tzinfo=timezone(timedelta(hours=offset)))
    return int(dt.timestamp())


def parse_group(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    """group_info.json -> one chat_group row."""
    try:
        d = orjson.loads(path.read_bytes())
        members = d.get("members") or []
        yield {
            "_table": "chat_group",
            "group_dir": _group_dir(ctx.relpath),
            "members": orjson.dumps(members).decode() if members else None,
            "member_count": len(members) or None,
            "_row": 0,
        }
    except Exception as e:
        yield e


def parse_messages(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    """messages.json -> chat_message rows."""
    try:
        d = orjson.loads(path.read_bytes())
    except Exception as e:
        yield e
        return

    group_dir = _group_dir(ctx.relpath)
    for i, msg in enumerate(d.get("messages") or []):
        try:
            creator = msg.get("creator") or {}
            text = msg.get("text")
            ann = msg.get("annotations")
            yield {
                "_table": "chat_message",
                "group_dir": group_dir,
                "ts_epoch": created_epoch(msg),
                # '' not NULL: a NULL key column would make every such row distinct.
                "creator_email": creator.get("email") or "",
                "text_md5": hashlib.md5((text or "").encode("utf-8")).digest(),
                "creator_name": creator.get("name"),
                "creator_type": creator.get("user_type"),
                "text": text,
                "annotations": orjson.dumps(ann).decode() if ann else None,
                "_row": i,
            }
        except Exception as e:
            yield e


def created_epoch(msg: dict) -> int:
    """When the message was sent -- including when Google no longer says so.

    An EDITED message has no top-level `created_date`. It carries `updated_date`
    and `previous_message_versions`, each with its own `created_date`; the earliest
    is the only creation time Google gives for it, and it is used.

    Not optional: ts_epoch is part of chat_message's KEY, and a NULL there would
    make each such message a new row on every re-ingest -- the reason
    creator_email is '' and not NULL.
    """
    if msg.get("created_date"):
        return parse_created(msg["created_date"])
    versions = [parse_created(v["created_date"])
                for v in (msg.get("previous_message_versions") or [])
                if v.get("created_date")]
    if not versions:
        raise KeyError("created_date: absent, and no previous_message_versions carry one")
    return min(versions)


def _group_dir(relpath: str) -> str:
    """Google Chat/Groups/DM abc123/messages.json -> DM abc123"""
    parts = relpath.split("/")
    return parts[-2] if len(parts) >= 2 else relpath
