"""Timestamp parsing shared across handlers.

Google's HTML exports are the worst offender in the whole format. The same field
has had three distinct meanings over time:

* pre-2018   no timezone at all             -> documented as UTC
* 2018-2020  explicitly "UTC"
* post-2020  THE LOCAL OFFSET AT EXPORT TIME -- so a January date can be stamped
             "BST", which is nonsense as a property of the event and only makes
             sense relative to when the export was taken.

Zone abbreviations are ambiguous worldwide (CST is both North American and Chinese),
so rather than guess we map only a fixed list and raise on anything else: a loud
failure recorded in ingest_error beats a silently wrong hour.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

#: Offsets in hours for the zone abbreviations Google emits in en-US exports.
ZONE_OFFSETS: dict[str, int] = {
    "UTC": 0, "GMT": 0, "Z": 0,
    "EST": -5, "EDT": -4,
    "CST": -6, "CDT": -5,
    "MST": -7, "MDT": -6,
    "PST": -8, "PDT": -7,
    "AKST": -9, "AKDT": -8,
    "HST": -10,
    "BST": 1, "CET": 1, "CEST": 2,
}

_MONTHS = {m: i for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
     "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], start=1)}

# "Jul 1, 2021, 10:30:00 AM EDT" -- and the same without the trailing zone.
_HTML_TS = re.compile(
    r"^(?P<mon>[A-Z][a-z]{2})\s+(?P<day>\d{1,2}),\s+(?P<year>\d{4}),\s+"
    r"(?P<h>\d{1,2}):(?P<m>\d{2}):(?P<s>\d{2})\s*(?P<ampm>AM|PM)?"
    r"(?:\s+(?P<tz>[A-Z]{1,5}))?$"
)


class TimestampError(ValueError):
    """Raised when a timestamp cannot be parsed without guessing."""


def parse_html_timestamp(s: str, *, default_zone: str = "UTC") -> int:
    """Parse a My Activity HTML timestamp to epoch seconds.

    A missing zone falls back to `default_zone` (UTC per Google's own
    documentation for the older formats). An unrecognized zone raises rather than
    silently defaulting, because a wrong offset is indistinguishable from a right
    one once stored.
    """
    m = _HTML_TS.match(s.strip())
    if not m:
        raise TimestampError(f"unparseable timestamp: {s!r}")
    month = _MONTHS.get(m["mon"])
    if month is None:
        raise TimestampError(f"unknown month {m['mon']!r} (non-English export?)")

    hour = int(m["h"])
    if m["ampm"] == "PM" and hour != 12:
        hour += 12
    elif m["ampm"] == "AM" and hour == 12:
        hour = 0

    name = (m["tz"] or default_zone).upper()
    if name not in ZONE_OFFSETS:
        raise TimestampError(f"unknown timezone abbreviation {name!r}")

    dt = datetime(int(m["year"]), month, int(m["day"]), hour, int(m["m"]),
                  int(m["s"]),
                  tzinfo=timezone(timedelta(hours=ZONE_OFFSETS[name])))
    return int(dt.timestamp())
