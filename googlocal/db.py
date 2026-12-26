"""The PostgreSQL connection. `config` says which database.

Every session is in config.ZONE, so that a date without a zone (an all-day event)
means midnight there, whatever the server's own zone is.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import psycopg

from . import config


def dsn() -> str:
    return config.DATABASE


@contextmanager
def connect(autocommit: bool = False) -> Iterator[psycopg.Connection]:
    conn = psycopg.connect(dsn(), autocommit=autocommit, options=f"-c TimeZone={config.ZONE}")
    try:
        yield conn
        if not autocommit:
            conn.commit()
    except Exception:
        if not autocommit:
            conn.rollback()
        raise
    finally:
        conn.close()
