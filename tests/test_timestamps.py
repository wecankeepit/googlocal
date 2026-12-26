"""Google writes time in many ways, and a wrong offset looks like a right one once it is
stored. So what is not understood is refused."""
import pytest
from conftest import epoch

from googlocal.handlers.chat import created_epoch, parse_created
from googlocal.handlers.location import _epoch_seconds
from googlocal.handlers.voice import _duration_seconds
from googlocal.handlers.youtube import _ts
from googlocal.util.timeparse import TimestampError, parse_html_timestamp


@pytest.mark.parametrize("text, at", [
    ("Jan 5, 2015, 3:00:00 PM", (2015, 1, 5, 15)),                 # before 2018: no zone, UTC
    ("Dec 31, 2019, 11:59:59 PM UTC", (2019, 12, 31, 23, 59, 59)),
    ("Jul 4, 2019, 12:00:00 PM EDT", (2019, 7, 4, 16)),             # the zone the export was made in
    ("Jan 1, 2020, 12:00:00 AM UTC", (2020, 1, 1, 0)),
    ("Jan 1, 2020, 12:00:00 PM UTC", (2020, 1, 1, 12)),
])
def test_my_activity(text, at):
    assert parse_html_timestamp(text) == epoch(*at)


def test_an_unknown_zone_is_refused():
    with pytest.raises(TimestampError):
        parse_html_timestamp("Jul 4, 2019, 12:00:00 PM XYZ")


def test_location_before_and_after_the_format_changed():
    at = epoch(2012, 1, 1)
    assert _epoch_seconds({"timestampMs": f"{at}404"}, "timestamp") == at
    assert _epoch_seconds({"timestamp": "2012-01-01T00:00:00.404Z"}, "timestamp") == at


def test_chat():
    assert parse_created("Friday, January 1, 2016 at 1:02:03 PM UTC") == epoch(2016, 1, 1, 13, 2, 3)
    assert parse_created("Monday, July 6, 2020 at 12:00:00 AM EDT") == epoch(2020, 7, 6, 4)
    with pytest.raises(ValueError):
        parse_created("Freitag, Januar 1, 2016 at 1:02:03 PM UTC")


# An edited message has no created_date of its own; each of its versions has one.
EDITED = {"updated_date": "Friday, January 1, 2016 at 3:00:00 PM UTC",
          "previous_message_versions": [{"created_date": "Friday, January 1, 2016 at 2:00:00 PM UTC"},
                                        {"created_date": "Friday, January 1, 2016 at 1:00:00 PM UTC"}]}


def test_an_edited_chat_message_dates_from_its_earliest_version():
    assert created_epoch(EDITED) == epoch(2016, 1, 1, 13)
    with pytest.raises(KeyError, match="created_date"):
        created_epoch({"updated_date": EDITED["updated_date"]})


def test_youtube():
    assert _ts("2016-01-02T03:04:05.000Z") is not None and _ts("2016-01-02 03:04:05 UTC") is not None
    assert _ts("") is None and _ts("not a date") is None


def test_a_call_s_length():
    assert [_duration_seconds(x) for x in ("PT12S", "PT1M30S", "PT2H5M3S", None, "garbage")] == \
        [12, 90, 7503, None, None]
