"""The Timeline a phone saves: one of each kind of record it holds, all invented."""
import json

import pytest
from conftest import context, epoch

from googlocal import targets as T
from googlocal.handlers.device_timeline import coverage, e7, parse_device_timeline
from googlocal.handlers.device_timeline import epoch as seconds

LIBERTY, NEARBY = "40.6892494°, -74.0445004°", "40.69°, -74.05°"


def _at(time, day="02"):
    return f"2020-01-{day}T{time}.000-05:00"


VISIT = {"startTime": _at("10:00:00"), "endTime": _at("12:00:00"), "visit": {
    "hierarchyLevel": 0, "probability": 0.7, "topCandidate": {
        "placeId": "sample-1", "semanticType": "HOME", "probability": 0.9, "placeLocation": {"latLng": LIBERTY}}}}
POSITION = {"position": {"LatLng": LIBERTY, "accuracyMeters": 17, "altitudeMeters": 21.7, "source": "WIFI",
                         "timestamp": _at("10:15:59", "03"), "speedMetersPerSecond": 0.0}}
DOC = {
    "semanticSegments": [
        VISIT,
        {"startTime": _at("09:30:00"), "endTime": _at("10:00:00"), "activity": {
            "start": {"latLng": NEARBY}, "end": {"latLng": LIBERTY}, "distanceMeters": 1234.6, "probability": 0.8,
            "topCandidate": {"type": "IN_FERRY", "probability": 0.4},
            "parking": {"location": {"latLng": NEARBY}, "startTime": _at("09:30:00")}}},
        {"startTime": _at("09:00:00"), "endTime": _at("11:00:00"), "timelinePath": [
            {"point": LIBERTY, "time": _at("09:40:00")}, {"point": NEARBY, "time": _at("09:40:00")}]},
        {"startTime": _at("09:00:00", "05"), "endTime": _at("20:00:00", "05"),
         "timelineMemory": {"trip": {"distanceFromOriginKms": 50}}}],
    "rawSignals": [
        POSITION,
        {"activityRecord": {"probableActivities": [{"type": "UNKNOWN", "confidence": 0.4},
                                                   {"type": "STILL", "confidence": 0.5}],
                            "timestamp": _at("10:15:57", "03")}},
        {"wifiScan": {"deliveryTime": _at("10:15:59", "03"), "devicesRecords": [{"mac": 1, "rawRssi": -73}]}}],
    "userLocationProfile": {
        "frequentPlaces": [{"placeId": "sample-2", "placeLocation": NEARBY, "label": "WORK"},
                           {"placeId": "sample-3", "placeLocation": NEARBY}],
        "persona": {"travelModeAffinities": [{"mode": "WALKING", "affinity": 0.2}]}},
}
TARGETS = [T.PLACE_VISIT_DEVICE, T.ACTIVITY_SEGMENT_DEVICE, T.LOCATION, T.DEVICE_ACTIVITY_RECORD,
           T.TIMELINE_MEMORY, T.LOCATION_PROFILE_PLACE, T.LOCATION_TRAVEL_MODE]


@pytest.fixture
def parse(tmp_path):
    def run(doc, table=None):
        (tmp_path / "Timeline.json").write_text(json.dumps(doc))
        rows = list(parse_device_timeline(tmp_path / "Timeline.json", context("Timeline.json")))
        assert not [r for r in rows if isinstance(r, Exception)], rows
        return [r for r in rows if table in (None, r["_table"])]
    return run


def test_coordinates_and_times_are_exact():
    assert e7(LIBERTY) == (406892494, -740445004) and e7(" 9.9°,  -0.0000001° ") == (99000000, -1)
    assert seconds(_at("10:00:00")) == epoch(2020, 1, 2, 15)


def test_every_kind_reaches_its_table_and_wifi_scans_none(parse):
    rows = parse(DOC)
    assert {r["_table"] for r in rows} == {t.table for t in TARGETS}
    assert '"mac"' not in json.dumps(rows)


@pytest.mark.parametrize("target", TARGETS, ids=lambda t: t.table)
def test_every_declared_column_is_emitted_and_no_estimate_is_a_key(parse, target):
    want = {*target.key, *target.attrition, *target.revisable} - {"account_id"}
    assert all(want <= set(r) for r in parse(DOC, target.table))
    assert not [k for k in target.key for w in ("prob", "confidence", "accuracy", "affinity") if w in k]


def test_points_of_a_path_that_share_a_minute_are_two(parse):
    points = [r for r in parse(DOC, "location") if r["source"] == "TIMELINE_PATH"]
    assert len({(r["lat_e7"], r["lng_e7"]) for r in points}) == 2


def test_the_labels_arrive_as_given(parse):
    assert parse(DOC, "place_visit")[0]["semantic_type"] == "HOME"
    assert {r["label"] for r in parse(DOC, "location_profile_place")} == {"WORK", None}


def test_a_measured_position_outranks_the_path_point_of_the_same_fix(parse):
    """Within one export the later row wins, so the measured one is emitted last."""
    path = {"startTime": _at("10:00:00", "03"), "endTime": _at("11:00:00", "03"),
            "timelinePath": [{"point": LIBERTY, "time": _at("10:15:59", "03")}]}
    rows = parse({"semanticSegments": [path], "rawSignals": [POSITION]}, "location")
    assert [r["source"] for r in rows] == ["TIMELINE_PATH", "WIFI"]
    assert (rows[1]["accuracy"], rows[1]["altitude"], rows[1]["velocity"]) == (17, 22, 0)


def test_a_nested_visit_identical_to_its_parent_is_kept_once(parse):
    nested = {**VISIT, "visit": {**VISIT["visit"], "hierarchyLevel": 1}}
    assert [r["place_visit_level"] for r in parse({"semanticSegments": [nested, VISIT]}, "place_visit")] == [0]


def test_every_sample_in_a_second_is_kept_in_one_row(parse):
    def sample(c):
        return {"activityRecord": {"probableActivities": [{"type": "STILL", "confidence": c}],
                                   "timestamp": _at("10:15:57")}}
    [row] = parse({"rawSignals": [sample(0.5), sample(0.9), sample(0.5)]}, "device_activity_record")
    assert row["samples"] == [[{"type": "STILL", "confidence": 0.5}], [{"type": "STILL", "confidence": 0.9}]]


def test_coverage_spans_segments_and_signals(tmp_path):
    (tmp_path / "t.json").write_text(json.dumps(DOC))
    start, end = coverage(tmp_path / "t.json")
    assert (start.isoformat(), end.isoformat()) == ("2020-01-02T09:00:00-05:00", "2020-01-05T20:00:00-05:00")
