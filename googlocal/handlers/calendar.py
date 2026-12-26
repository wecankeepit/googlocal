"""Calendar, from iCalendar (.ics) files.

Each file is one calendar holding many VEVENTs. Events carry stable UIDs; a
recurring series shares one UID across its exceptions, which RECURRENCE-ID
distinguishes -- so both are part of the key.

All-day events use a DATE value rather than DATE-TIME, which arrives as a
`datetime.date`. Those are flagged rather than silently coerced to midnight in
some arbitrary zone.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterator

import orjson
from icalendar import Calendar

from ..model import ParseContext, Res
from ..paths import nfc

#: Google writes `CREATED:00010101T000000Z` when it has no creation time for an
#: event. That is a sentinel, not a date, and it is worse than a NULL in three
#: ways: it parses cleanly, so nothing raises; it sorts before every real row;
#: and psycopg cannot load it back at all -- `DataError: timestamp too small
#: (before year 1)` -- so a single one of these breaks every Python read of the
#: whole column. No real calendar record predates antiquity, so any year below
#: this is Google saying "unset" in the most damaging available spelling.
MIN_PLAUSIBLE_YEAR = 100


def _dt(component, key: str) -> tuple[Any, bool]:
    """Return (value, is_all_day) for a date-ish property.

    A malformed date must not cost us the whole event. Some events carry an
    unparseable CREATED ("Wrong date format"); icalendar raises on access rather
    than at parse time. The event itself -- summary, times, location -- is
    perfectly good, so a broken optional timestamp degrades to NULL.

    A date that parses but means nothing degrades the same way: the year-1
    sentinel raises nothing, so it is checked for by its year.
    """
    prop = component.get(key)
    if prop is None:
        return None, False
    try:
        v = getattr(prop, "dt", None)
    except Exception:
        return None, False
    if v is None:
        return None, False
    if isinstance(v, datetime):
        return (None, False) if v.year < MIN_PLAUSIBLE_YEAR else (v, False)
    if isinstance(v, date):
        # DATE, not DATE-TIME: an all-day event.
        return (None, False) if v.year < MIN_PLAUSIBLE_YEAR else (v, True)
    return None, False


def _s(component, key: str) -> str | None:
    v = component.get(key)
    return str(v) if v is not None else None


def parse_ics(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    try:
        cal = Calendar.from_ical(path.read_bytes())
    except Exception as e:
        yield e
        return

    source_file = nfc(path.name)
    yield {
        "_table": "calendar",
        "source_file": source_file,
        "name": _s(cal, "X-WR-CALNAME"),
        "description": _s(cal, "X-WR-CALDESC"),
        "timezone": _s(cal, "X-WR-TIMEZONE"),
        "_row": 0,
    }

    for i, ev in enumerate(c for c in cal.walk() if c.name == "VEVENT"):
        try:
            uid = _s(ev, "UID")
            if not uid:
                raise ValueError("VEVENT has no UID")
            start, all_day = _dt(ev, "DTSTART")
            end, _ = _dt(ev, "DTEND")
            created, _ = _dt(ev, "CREATED")
            modified, _ = _dt(ev, "LAST-MODIFIED")
            attendees = ev.get("ATTENDEE")
            if attendees is not None and not isinstance(attendees, list):
                attendees = [attendees]
            seq = ev.get("SEQUENCE")
            yield {
                "_table": "calendar_event",
                "source_file": source_file,
                "uid": uid,
                # '' rather than NULL so the primary key stays simple: a NULL
                # component would make every non-exception row distinct.
                "recurrence_id": _s(ev, "RECURRENCE-ID") or "",
                "summary": _s(ev, "SUMMARY"),
                "description": _s(ev, "DESCRIPTION"),
                "location": _s(ev, "LOCATION"),
                "status": _s(ev, "STATUS"),
                "transparency": _s(ev, "TRANSP"),
                "sequence_no": int(seq) if seq is not None else None,
                "starts_at": start,
                "ends_at": end,
                "all_day": all_day,
                "rrule": _s(ev, "RRULE"),
                "organizer": _s(ev, "ORGANIZER"),
                "attendees": orjson.dumps([str(a) for a in attendees]).decode()
                             if attendees else None,
                "created_at": created,
                "modified_at": modified,
                "_row": i,
            }
        except Exception as e:
            yield e
