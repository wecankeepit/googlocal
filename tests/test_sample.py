"""The invented archive, through the real commands."""
import subprocess
import sys

from conftest import SAMPLE, load

from googlocal import cli, db

ROWS = {"mail_message": 90, "activity": 160, "chrome_history": 80, "chrome_session_navigation": 3,
        "calendar_event": 40, "keep_note": 20, "task": 18, "contact": 6, "chat_message": 40,
        "saved_place": 12, "place_review": 4, "location": 60, "place_visit": 12, "activity_segment": 12,
        "photo": 40, "photo_copy": 45, "album": 1, "fit_daily_metric": 30, "fit_data_point": 30,
        "youtube_subscription": 6, "youtube_playlist": 2, "youtube_playlist_item": 10}


def _everything():
    """table -> (rows, digest of their whole content), except the census of files."""
    with db.connect() as c:
        tables = [t for (t,) in c.execute("""select tablename from pg_tables where schemaname = 'public'
                      and tablename not in ('export', 'ingest_file', 'account') order by 1""").fetchall()]
        return {t: c.execute(f"select count(*), md5(coalesce(string_agg(x, '' order by x), '')) from"
                             f" (select t::text as x from {t} t) q").fetchone() for t in tables}


def test_every_record_is_loaded_and_nothing_fails(conn):
    assert {t: conn.execute(f"select count(*) from {t}").fetchone()[0] for t in ROWS} == ROWS
    assert conn.execute("select count(*) from ingest_error").fetchone()[0] == 0
    assert conn.execute("select distinct disposition from ingest_file order by 1").fetchall() == [
        ("ignored",), ("parsed",)]


def test_loading_it_again_changes_nothing(sample):
    before = _everything()
    load(sample, "sample")
    assert _everything() == before


def test_the_reports(sample, capsys):
    with db.connect(autocommit=True) as c:
        c.execute("analyze")
    assert cli.main(["verify", "--label", "sample"]) == 0
    assert "drift: none" in capsys.readouterr().out
    assert cli.main(["coverage", "--label", "sample"]) == 0
    assert "Google Photos" in capsys.readouterr().out
    assert cli.main(["init"]) == 0
    assert "nothing was changed" in capsys.readouterr().out


def test_the_script_always_writes_the_same_bytes_and_overwrites_nothing(tmp_path):
    def make(folder):
        return subprocess.run([sys.executable, str(SAMPLE), str(tmp_path / folder)],
                              capture_output=True, check=False).returncode

    def files(folder):
        return {p.relative_to(tmp_path / folder): p.read_bytes() for p in (tmp_path / folder).rglob("*") if p.is_file()}
    assert (make("a"), make("b")) == (0, 0)
    assert files("a") == files("b") and len(files("a")) == 117
    assert make("a") == 1
