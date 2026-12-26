"""The `search` command."""
import json

import pytest

from googlocal import cli
from googlocal.search import find


def test_words_are_found_in_every_kind_of_record(conn):
    hits = find(conn, "teapot", limit=500)
    assert {"mail", "event"} <= {h["type"] for h in hits} and len(hits) == len({(h["type"], h["key"]) for h in hits})
    assert all("teapot" in (h["title"] + h["snippet"]).lower() for h in hits if h["type"] == "mail")


def test_a_phrase_and_an_exclusion(conn):
    phrase = find(conn, '"purple pancakes"', limit=500)
    without = find(conn, '"purple pancakes" -order', limit=500)
    assert 0 < len(without) < len(phrase) and not find(conn, '"pancakes purple"')


def test_the_filters(conn):
    hits = find(conn, "invented", kind="mail", since="2015-01-01", until="2016-12-31", newest=True, limit=500)
    days = [h["at"][:10] for h in hits]
    assert days and days == sorted(days, reverse=True) and "2015-01-01" <= days[-1] and days[0] <= "2016-12-31"
    assert find(conn, "invented", since=days[0], until=days[0], kind="mail")          # `until` is included
    assert len(find(conn, "invented", limit=3)) == 3
    assert find(conn, "invented", account="SAM@example.com") and not find(conn, "invented", account="x@example.com")
    with pytest.raises(ValueError):
        find(conn, "invented", since="yesterday")


def test_the_command(sample, capsys):
    assert cli.main(["search", "teapot", "--type", "mail", "--limit", "2", "--json"]) == 0
    hits = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert len(hits) == 2 and set(hits[0]) == {"type", "key", "account", "at", "title", "snippet"}
    assert cli.main(["search", "zebra"]) == 1 and "nothing found" in capsys.readouterr().out
    assert cli.main(["search", "x", "--since", "yesterday"]) == 2
