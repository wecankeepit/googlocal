"""Mail, calendar and Home: files read record by record."""
import hashlib
import json
import tracemalloc

from conftest import context

from googlocal.handlers.calendar import parse_ics
from googlocal.handlers.home import parse_home_history
from googlocal.handlers.mail import _SEPARATOR, iter_messages, parse_mbox, reused_ids


def _mail(i, subject, minute, body="x"):
    return (f"From {1000 + minute}@xxx Sat Jan 02 03:{minute:02}:15 +0000 2016\r\n"
            f"Message-ID: <{i}@mail.example.com>\r\nDate: Sat, 02 Jan 2016 03:{minute:02}:15 +0000\r\n"
            f"Subject: {subject}\r\n\r\n{body}\r\n").encode()


def test_only_google_s_separator_starts_a_message(tmp_path):
    m = _SEPARATOR.match(b"From 1000@xxx Sat Jan 02 03:04:05 +0000 2016")
    assert m.group("date") == b"Sat Jan 02 03:04:05 +0000 2016"
    assert not _SEPARATOR.match(b"From the desk of the CEO")
    assert not _SEPARATOR.match(b"From: someone@example.com")
    p = tmp_path / "m.mbox"
    p.write_bytes(_mail("a", "one", 1, "From the desk of someone") + _mail("b", "two", 2))
    first, second = [raw for raw, _date in iter_messages(p)]
    assert b"From the desk of someone" in first and b"Subject: two" in second


def test_a_reused_message_id_does_not_hide_a_message(tmp_path):
    p = tmp_path / "all.mbox"
    p.write_bytes(_mail("a", "one", 1) + _mail("b", "receipt", 2) + _mail("c", "sent", 3)
                  + _mail("b", "refund", 9) + _mail("c", "sent", 3, "the copy received"))
    assert reused_ids(p) == {"<b@mail.example.com>"}
    keys = [r["message_id_md5"] for r in parse_mbox(p, None)]
    assert len(set(keys)) == 4 and keys[2] == keys[4]                    # c is one message held twice
    assert keys[0] == hashlib.md5(b"<a@mail.example.com>").digest()      # used once: the plain key
    q = tmp_path / "another order.mbox"
    q.write_bytes(_mail("b", "refund", 9) + _mail("b", "receipt", 2))
    assert {r["message_id_md5"] for r in parse_mbox(q, None)} == {keys[1], keys[3]}


def test_an_empty_mailbox(tmp_path):
    (tmp_path / "e.mbox").touch()
    assert reused_ids(tmp_path / "e.mbox") == frozenset()


def test_google_s_zero_date_is_no_date(tmp_path):
    """CREATED:00010101T000000Z means "no creation time". It costs the date, not the event."""
    p = tmp_path / "c.ics"
    p.write_text("BEGIN:VCALENDAR\nVERSION:2.0\n" + "".join(
        f"BEGIN:VEVENT\nUID:{uid}\nSUMMARY:{uid}\nDTSTART:20160102T140000Z\nDTEND:20160102T150000Z\n"
        f"CREATED:{created}\nEND:VEVENT\n" for uid, created in
        (("zero", "00010101T000000Z"), ("real", "20160101T030405Z"))) + "END:VCALENDAR\n")
    rows = {r["uid"]: r for r in parse_ics(p, context("Calendar/c.ics")) if "uid" in r}
    assert rows["zero"]["created_at"] is None and rows["zero"]["starts_at"] is not None
    assert rows["real"]["created_at"].year == 2016


# -- HomeHistory.json can be gigabytes, so it is read one event at a time

def _event(i):
    return {"timestamp": f"2016-01-01T00:00:{i % 60:02d}Z", "event": {
        "@type": "type.example/a.b.UpdateData", "n": i,
        "event_header": {"event_importance": "LOW", "subject": {
            "resource_id": {"resource_id": f"R{i}"}, "device": {"product_id": 7}}}}}


def _home(tmp_path, homes):
    p = tmp_path / "HomeHistory.json"
    p.write_text(json.dumps({"structure_history": homes}))
    return list(parse_home_history(p, None))


def test_each_event_keeps_its_home_and_its_whole_document(tmp_path):
    events = [_event(i) for i in range(3)]
    rows = _home(tmp_path, [{"structure_name": "A", "events": events[:2]},
                            {"events": events[2:], "structure_name": "B"}])       # the name may come last
    assert [r["structure_name"] for r in rows] == ["A", "A", "B"]
    assert [r["raw"] for r in rows] == [e["event"] for e in events]
    assert rows[0]["event_type"] == "UpdateData" and rows[0]["device_product_id"] == 7


def test_a_bad_home_or_event_costs_only_itself(tmp_path):
    rows = _home(tmp_path, [{"events": [_event(0), _event(1)]}, {"structure_name": None, "events": []},
                            {"structure_name": "B", "events": ["x", None, _event(2)]}, {"structure_name": "C"}])
    assert [isinstance(r, Exception) for r in rows] == [True, True, True, True, False]


def test_memory_does_not_grow_with_the_file(tmp_path):
    def peak(n):
        p = tmp_path / f"{n}.json"
        p.write_text(json.dumps({"structure_history": [
            {"structure_name": "A", "events": [_event(i) for i in range(n)]}]}))
        tracemalloc.start()
        try:
            assert sum(1 for _ in parse_home_history(p, None)) == n
            return tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
    assert peak(8000) < 2 * peak(500)
