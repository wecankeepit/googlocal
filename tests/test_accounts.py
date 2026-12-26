"""`scan --account` names an account that exists, by its address, and creates nothing:
a slip of the hand must not file an export under a new person."""
import pytest
from conftest import ACCOUNT

from googlocal import cli, db
from googlocal.scan import add_account, ensure_export


@pytest.mark.parametrize("bad", ["1", "", "sam", "sam.example", "@example.com", "a@b", "a b@example.com"])
def test_what_is_not_an_address_is_refused_before_the_database(bad):
    with pytest.raises(ValueError, match="must be the account's email address"):
        ensure_export(None, account_email=bad, label="x", source="manual", root_path=None, export_ts=None)


def test_the_command_refuses_an_id_and_touches_nothing(tmp_path, monkeypatch, capsys):
    (tmp_path / "Takeout" / "Keep").mkdir(parents=True)
    monkeypatch.setattr(db, "connect", lambda *a, **k: pytest.fail("touched the database"))
    assert cli.main(["scan", str(tmp_path), "--account", "1", "--label", "t"]) == 2
    assert "must be the account's email address" in capsys.readouterr().err


def test_an_unknown_address_is_refused_and_no_account_appears(conn):
    with pytest.raises(ValueError, match="accounts add"):
        ensure_export(conn, account_email="nobody@example.com", label="x", source="manual",
                      root_path="/nowhere", export_ts=None)
    assert conn.execute("select email from account").fetchall() == [(ACCOUNT,)]


def test_adding_an_account_twice_gives_the_same_one(conn):
    new, created = add_account(conn, "added@example.com")
    assert created and add_account(conn, "added@example.com") == (new, False)
    with pytest.raises(ValueError):
        add_account(conn, "1")
