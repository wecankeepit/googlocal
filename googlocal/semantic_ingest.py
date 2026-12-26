"""Semantic Location History: place visits and activity segments.

Two parts of it are easy to miss, and both are loaded here:

* `activitySegment` -- travel between places, often about half of the data.
* `childVisits` -- Google's schema makes placeVisit recursive (a visit to a mall
  contains visits to shops inside it). They get a parent link and a depth.

Timestamps come from `duration.startTimestampMs` / `endTimestampMs` in exports made
before about January 2022, and from `startTimestamp` / `endTimestamp` since; both are
handled.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import orjson

from . import db
from .paths import on_disk

VISIT_SQL = """
insert into place_visit (account_id, start_epoch, end_epoch, lat_e7, lng_e7,
    center_lat_e7, center_lng_e7, place_id, name, address, semantic_type,
    place_confidence, visit_confidence, location_confidence, place_visit_type,
    place_visit_importance, edit_confirmation_status, device_tag,
    parent_visit_id, place_visit_level, other_candidates,
    first_export_id, last_export_id, export_ts)
values (%(account_id)s, %(start_epoch)s, %(end_epoch)s, %(lat_e7)s, %(lng_e7)s,
    %(center_lat_e7)s, %(center_lng_e7)s, %(place_id)s, %(name)s, %(address)s,
    %(semantic_type)s, %(place_confidence)s, %(visit_confidence)s,
    %(location_confidence)s, %(place_visit_type)s, %(place_visit_importance)s,
    %(edit_confirmation_status)s, %(device_tag)s, %(parent_visit_id)s,
    %(place_visit_level)s, %(other_candidates)s, %(eid)s, %(eid)s, %(export_ts)s)
on conflict (account_id, start_epoch, lat_e7, lng_e7, parent_visit_id) do update set
    -- Attrition-prone: never let a null erase what we hold.
    end_epoch     = coalesce(excluded.end_epoch, place_visit.end_epoch),
    place_id      = coalesce(excluded.place_id, place_visit.place_id),
    name          = coalesce(excluded.name, place_visit.name),
    address       = coalesce(excluded.address, place_visit.address),
    semantic_type = coalesce(excluded.semantic_type, place_visit.semantic_type),
    device_tag    = coalesce(excluded.device_tag, place_visit.device_tag),
    -- Revisable: Google recomputes these between exports, newest wins.
    place_confidence        = excluded.place_confidence,
    visit_confidence        = excluded.visit_confidence,
    location_confidence     = excluded.location_confidence,
    edit_confirmation_status = excluded.edit_confirmation_status,
    other_candidates        = coalesce(excluded.other_candidates, place_visit.other_candidates),
    last_export_id = excluded.last_export_id,
    export_ts      = greatest(excluded.export_ts, place_visit.export_ts)
returning id
"""

SEGMENT_SQL = """
insert into activity_segment (account_id, start_epoch, end_epoch, start_lat_e7,
    start_lng_e7, end_lat_e7, end_lng_e7, activity_type, distance_m, confidence,
    start_device_tag, end_device_tag, activities,
    first_export_id, last_export_id, export_ts)
values (%(account_id)s, %(start_epoch)s, %(end_epoch)s, %(start_lat_e7)s,
    %(start_lng_e7)s, %(end_lat_e7)s, %(end_lng_e7)s, %(activity_type)s,
    %(distance_m)s, %(confidence)s, %(start_device_tag)s, %(end_device_tag)s,
    %(activities)s, %(eid)s, %(eid)s, %(export_ts)s)
on conflict (account_id, start_epoch, start_lat_e7, start_lng_e7, activity_type)
do update set
    end_epoch   = coalesce(excluded.end_epoch, activity_segment.end_epoch),
    end_lat_e7  = coalesce(excluded.end_lat_e7, activity_segment.end_lat_e7),
    end_lng_e7  = coalesce(excluded.end_lng_e7, activity_segment.end_lng_e7),
    distance_m  = coalesce(excluded.distance_m, activity_segment.distance_m),
    confidence  = excluded.confidence,
    activities  = coalesce(excluded.activities, activity_segment.activities),
    last_export_id = excluded.last_export_id,
    export_ts   = greatest(excluded.export_ts, activity_segment.export_ts)
"""


def _epoch(d: dict[str, Any] | None, key: str) -> int | None:
    """Resolve duration timestamps across the ~Jan 2022 format break."""
    if not isinstance(d, dict):
        return None
    ms = d.get(f"{key}Ms")
    if ms is not None:
        try:
            return int(ms) // 1000
        except (TypeError, ValueError):
            return None
    iso = d.get(key)
    if not iso:
        return None
    from datetime import datetime
    try:
        return int(datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None


def _visit_row(pv: dict, account_id: int, eid: int, export_ts, parent, level) -> dict:
    loc = pv.get("location") or {}
    src = loc.get("sourceInfo") or {}
    dur = pv.get("duration") or {}
    cands = pv.get("otherCandidateLocations")
    return {
        "account_id": account_id,
        "start_epoch": _epoch(dur, "startTimestamp"),
        "end_epoch": _epoch(dur, "endTimestamp"),
        "lat_e7": loc.get("latitudeE7"),
        "lng_e7": loc.get("longitudeE7"),
        "center_lat_e7": pv.get("centerLatE7"),
        "center_lng_e7": pv.get("centerLngE7"),
        "place_id": loc.get("placeId"),
        "name": loc.get("name"),
        "address": loc.get("address"),
        "semantic_type": loc.get("semanticType"),
        "place_confidence": pv.get("placeConfidence"),
        "visit_confidence": pv.get("visitConfidence"),
        "location_confidence": loc.get("locationConfidence"),
        "place_visit_type": pv.get("placeVisitType"),
        "place_visit_importance": pv.get("placeVisitImportance"),
        "edit_confirmation_status": pv.get("editConfirmationStatus"),
        "device_tag": src.get("deviceTag"),
        "parent_visit_id": parent,
        "place_visit_level": level,
        "other_candidates": orjson.dumps(cands).decode() if cands else None,
        "eid": eid, "export_ts": export_ts,
    }


def _segment_row(seg: dict, account_id: int, eid: int, export_ts) -> dict:
    start, end = seg.get("startLocation") or {}, seg.get("endLocation") or {}
    dur = seg.get("duration") or {}
    acts = seg.get("activities")
    return {
        "account_id": account_id,
        "start_epoch": _epoch(dur, "startTimestamp"),
        "end_epoch": _epoch(dur, "endTimestamp"),
        "start_lat_e7": start.get("latitudeE7"),
        "start_lng_e7": start.get("longitudeE7"),
        "end_lat_e7": end.get("latitudeE7"),
        "end_lng_e7": end.get("longitudeE7"),
        "activity_type": seg.get("activityType"),
        "distance_m": seg.get("distance"),
        "confidence": seg.get("confidence"),
        "start_device_tag": (start.get("sourceInfo") or {}).get("deviceTag"),
        "end_device_tag": (end.get("sourceInfo") or {}).get("deviceTag"),
        "activities": orjson.dumps(acts).decode() if acts else None,
        "eid": eid, "export_ts": export_ts,
    }


def ingest_semantic(label: str, *, progress: bool = True) -> dict[str, int]:
    stats = {"files": 0, "visits": 0, "child_visits": 0, "segments": 0, "errors": 0}

    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("select id, account_id, export_ts, root_path from export"
                        " where label = %s", (label,))
            row = cur.fetchone()
            if not row:
                raise SystemExit(f"no export labelled {label!r}")
            eid, account_id, export_ts, root_path = row
            cur.execute(
                "select id, relpath from ingest_file where export_id = %s"
                " and product_id = 'location_history'"
                " and relpath like '%%Semantic Location History%%'"
                " and relpath like '%%.json' order by relpath", (eid,))
            files = cur.fetchall()

        root = Path(root_path)
        for file_id, relpath in files:
            try:
                doc = orjson.loads(on_disk(root, relpath).read_bytes())
            except Exception as e:
                stats["errors"] += 1
                _err(eid, relpath, e)
                continue

            before = stats["visits"] + stats["segments"]
            with conn.cursor() as cur:
                for obj in doc.get("timelineObjects") or []:
                    try:
                        if "placeVisit" in obj:
                            _insert_visit(cur, obj["placeVisit"], account_id, eid,
                                          export_ts, None, 0, stats)
                        elif "activitySegment" in obj:
                            r = _segment_row(obj["activitySegment"], account_id, eid,
                                             export_ts)
                            if r["start_epoch"] is None:
                                raise ValueError("activitySegment lacks a start time")
                            cur.execute(SEGMENT_SQL, r)
                            stats["segments"] += 1
                    except Exception as e:
                        stats["errors"] += 1
                        _err(eid, relpath, e)
                cur.execute(
                    "update ingest_file set disposition='parsed', rows_ok=%s,"
                    " handler='semantic', ingested_at=now() where id=%s",
                    (stats["visits"] + stats["segments"] - before, file_id))
            conn.commit()
            stats["files"] += 1
            if progress and stats["files"] % 20 == 0:
                print(f"    {stats['files']}/{len(files)} files  "
                      f"visits={stats['visits']:,} children={stats['child_visits']:,} "
                      f"segments={stats['segments']:,}", file=sys.stderr, flush=True)
    return stats


def _insert_visit(cur, pv: dict, account_id: int, eid: int, export_ts,
                  parent: int | None, level: int, stats) -> None:
    row = _visit_row(pv, account_id, eid, export_ts, parent, level)
    if row["start_epoch"] is None or row["lat_e7"] is None:
        raise ValueError("placeVisit lacks a durable start time or location")
    cur.execute(VISIT_SQL, row)
    visit_id = cur.fetchone()[0]
    stats["visits"] += 1
    if level:
        stats["child_visits"] += 1
    # Recursive: a mall visit contains shop visits, arbitrarily deep.
    for child in pv.get("childVisits") or []:
        _insert_visit(cur, child, account_id, eid, export_ts, visit_id, level + 1, stats)


def _err(eid: int, relpath: str, exc: Exception) -> None:
    with db.connect(autocommit=True) as c, c.cursor() as cur:
        # Tied to the file's census row, so that a rescan drops it with the census.
        cur.execute("insert into ingest_error (export_id, ingest_file_id, relpath, error_class, message)"
                    " values (%s, (select id from ingest_file where export_id = %s and relpath = %s), %s, %s, %s)",
                    (eid, eid, relpath, relpath, type(exc).__name__, str(exc)[:2000]))
