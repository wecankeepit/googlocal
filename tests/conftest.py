"""The tests that need PostgreSQL make a database of their own and drop it afterwards.

They use the server GOOGLOCAL_DB names, and never the database it names. Without a
server, or without leave to create a database, they are skipped.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

os.environ["GOOGLOCAL_ZONE"] = "UTC"
os.environ["GOOGLOCAL_DATA"] = tempfile.mkdtemp(prefix="googlocal-test-")

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from googlocal import cli, config, db, ingest
from googlocal.model import ParseContext

ACCOUNT = "sam@example.com"
SAMPLE = Path(__file__).resolve().parents[1] / "sample" / "make_sample.py"


def epoch(*when: int) -> int:
    """epoch(2016, 1, 2, 3, 4, 5): that moment in UTC, in seconds."""
    return int(datetime(*when, tzinfo=UTC).timestamp())


def context(relpath: str = "x") -> ParseContext:
    return ParseContext(export_id=1, account_id=1, export_ts=0, relpath=relpath)


@pytest.fixture(scope="session")
def database():
    """An empty database with the tables made and one account in it."""
    name = f"googlocal_test_{os.getpid()}"
    server = make_conninfo(config.DATABASE, dbname="postgres")
    try:
        with psycopg.connect(server, autocommit=True) as c:
            c.execute(f"create database {name}")
    except psycopg.Error as exc:
        pytest.skip(f"no database: {exc}")
    config.DATABASE = make_conninfo(config.DATABASE, dbname=name)
    try:
        assert cli.main(["init"]) == 0
        assert cli.main(["accounts", "add", ACCOUNT]) == 0
        yield name
    finally:
        if ingest._ERR_CONN is not None:
            ingest._ERR_CONN.close()
        with psycopg.connect(server, autocommit=True) as c:
            c.execute(f"drop database {name}")


def load(folder: Path, label: str, *more: str) -> None:
    """The commands a person runs, in their order."""
    for command in (["scan", str(folder), "--account", ACCOUNT, "--label", label, *more],
                    ["ingest", "--label", label], ["photos", "--label", label],
                    ["semantic", "--label", label], ["index"]):
        assert cli.main(command) == 0, command


@pytest.fixture(scope="session")
def sample(database, tmp_path_factory):
    """The invented archive, loaded as export "sample". Returns its folder."""
    folder = tmp_path_factory.mktemp("sample")
    subprocess.run([sys.executable, str(SAMPLE), str(folder)], check=True, capture_output=True)
    load(folder, "sample")
    return folder


@pytest.fixture
def conn(sample):
    """A connection to the loaded sample; whatever the test does is rolled back."""
    with db.connect() as c:
        yield c
        c.rollback()
