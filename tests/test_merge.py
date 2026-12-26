"""Loading export after export must neither duplicate a record nor erase a value."""
import json

import pytest
from conftest import ACCOUNT, epoch, load

from googlocal import db
from googlocal.load import upsert_sql
from googlocal.targets import LOCATION

SQL = upsert_sql(LOCATION.table, LOCATION.key, LOCATION.attrition, LOCATION.revisable,
                 conflict=LOCATION.conflict)
OLD, NEW = "2015-01-01T00:00:00+00:00", "2020-01-01T00:00:00+00:00"
AT = epoch(2012, 1, 1)


def _add(conn, export_ts, altitude):
    (eid,) = conn.execute("select min(id) from export").fetchone()
    conn.execute(SQL, {**dict.fromkeys(LOCATION.attrition), "account_id": 1, "ts_epoch": AT,
                       "lat_e7": 488583701, "lng_e7": 22944813, "first_export_id": eid,
                       "last_export_id": eid, "export_ts": export_ts, "altitude": altitude})


@pytest.mark.parametrize("first, second, kept", [
    ((OLD, 100), (NEW, None), 100),       # a value Google dropped is not erased
    ((OLD, 100), (NEW, 250), 250),        # the newer value wins
    ((NEW, 250), (OLD, 100), 250),        # also when the older export is loaded last
    ((NEW, None), (OLD, 100), 100),       # an older export fills a gap
])
def test_the_newest_value_there_is_wins(conn, first, second, kept):
    _add(conn, *first)
    _add(conn, *second)
    rows = conn.execute("select altitude from location where ts_epoch = %s and lat_e7 = 488583701",
                        (AT,)).fetchall()
    assert rows == [(kept,)]


def test_a_later_export_in_another_format_merges(database, tmp_path):
    """Google changed the timestamp's format and the case of `source`, and drops the
    altitude of old points. All three at once, through the real commands."""
    points = [(epoch(2013, 5, 1, hour), 407484 * 10**3 + hour, -739856 * 10**3 - hour) for hour in range(20)]

    def export(name, locations):
        folder = tmp_path / name / "Takeout"
        for rel, doc in (("Location History/Records.json", {"locations": locations}),
                         ("Chrome/History.json", {"Browser History": []}), ("Tasks/Tasks.json", {"items": []})):
            (folder / rel).parent.mkdir(parents=True, exist_ok=True)
            (folder / rel).write_text(json.dumps(doc))
        return tmp_path / name

    before = export("before", [{"timestampMs": str(t * 1000 + 404), "latitudeE7": a, "longitudeE7": b,
                                "accuracy": 10, "altitude": 100, "source": "GPS"} for t, a, b in points])
    after = export("after", [{"timestamp": f"2013-05-01T{i:02}:00:00.404Z", "latitudeE7": a, "longitudeE7": b,
                              "accuracy": 10, "source": "gps"} for i, (_, a, b) in enumerate(points)]
                   + [{"timestamp": "2013-05-02T00:00:00Z", "latitudeE7": 1, "longitudeE7": 1,
                       "altitude": 7, "source": "GPS"}])
    try:
        load(before, "merge-1", "--export-ts", "2014-01-01T00:00:00Z")
        load(after, "merge-2", "--export-ts", "2030-01-01T00:00:00Z")
        with db.connect() as c:
            assert c.execute("""select count(*), count(altitude), count(distinct source) from location
                                 where ts_epoch between %s and %s""",
                             (points[0][0], points[0][0] + 86400)).fetchone() == (21, 21, 1)
    finally:
        with db.connect() as c:
            ids = "(select id from export where label like 'merge-%' and account_id ="\
                  f" (select id from account where email = '{ACCOUNT}'))"
            c.execute(f"delete from location where first_export_id in {ids}")
            c.execute(f"delete from ingest_file where export_id in {ids}")
            c.execute(f"delete from export where id in {ids}")
