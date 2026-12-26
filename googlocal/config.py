"""Where the data is and how to reach the database: three environment variables.

    GOOGLOCAL_DATA   folder for extracted exports and the timeline's cache
                     (default: ~/googlocal-data)
    GOOGLOCAL_DB     PostgreSQL connection, as "host=... port=... dbname=..." or a
                     postgresql:// address (default: dbname=googlocal). What it
                     leaves out comes from PostgreSQL's own PGHOST, PGPORT, PGUSER...
    GOOGLOCAL_ZONE   your time zone, by its IANA name such as Europe/Paris (default:
                     UTC): for dates that come without one, such as all-day events,
                     and for the clock of the timeline and of search. Set it before
                     loading, and keep it.

`psql "$GOOGLOCAL_DB"` reaches the same database as the program does.
"""

from __future__ import annotations

import os
from pathlib import Path
from zoneinfo import ZoneInfo

DATA_ROOT = Path(os.environ.get("GOOGLOCAL_DATA") or "~/googlocal-data").expanduser()
DATABASE = os.environ.get("GOOGLOCAL_DB") or "dbname=googlocal"
#: Checked here because the name becomes part of SQL.
ZONE = ZoneInfo(os.environ.get("GOOGLOCAL_ZONE") or "UTC").key
