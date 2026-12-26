"""Timeline exported from the phone (Android Settings -> Location -> Timeline).

One JSON object, three keys:

  semanticSegments   each has startTime/endTime (+ optional UTC offset minutes) and
                     exactly ONE of visit / activity / timelinePath / timelineMemory
  rawSignals         each is ONE of position / activityRecord / wifiScan -- the last
                     30 days only
  userLocationProfile  frequentPlaces (incl. a HOME and a WORK) and
                     persona.travelModeAffinities

Coordinates are strings, "48.8583701°, 2.2944813°", with at most 7 decimal places,
so Decimal * 10**7 is exact: E7 integers with no float rounding in a key.
Timestamps are ISO with an offset, in whole seconds; keys use epoch seconds.

What is NOT a key, anywhere: probability, confidence, accuracy. They are kept --
in `raw`, `samples`, `accuracy` -- and never decide identity.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterator

import orjson

from ..model import ParseContext, Res


def e7(latlng: str) -> tuple[int, int]:
    """'48.8583701°, 2.2944813°' -> (488583701, 22944813). Exact."""
    lat, lng = (p.strip().rstrip("°").strip() for p in latlng.split(","))
    return int(Decimal(lat).scaleb(7)), int(Decimal(lng).scaleb(7))


def epoch(ts: str | None) -> int | None:
    return int(datetime.fromisoformat(ts).timestamp()) if ts else None


def coverage(path: Path) -> tuple[datetime, datetime]:
    """(earliest start, latest end) of the file's segments and signals."""
    d = orjson.loads(path.read_bytes())
    times = [s["startTime"] for s in d.get("semanticSegments") or []] + \
            [s["endTime"] for s in d.get("semanticSegments") or []] + \
            [r[k].get("timestamp") or r[k].get("deliveryTime")
             for r in d.get("rawSignals") or [] for k in r]
    parsed = [datetime.fromisoformat(t) for t in times if t]
    return min(parsed), max(parsed)


def _location(ts: int, lat: int, lng: int, **kw) -> dict[str, Any]:
    """A `location` row with every LOCATION column present, as the loader needs."""
    row = {"_table": "location", "ts_epoch": ts, "lat_e7": lat, "lng_e7": lng,
           "accuracy": None, "altitude": None, "vertical_accuracy": None,
           "velocity": None, "heading": None, "source": None, "device_tag": None,
           "platform_type": None, "platform": None, "form_factor": None,
           "os_level": None, "battery_charging": None, "place_id": None,
           "activity": None}
    row.update(kw)
    return row


def _segment(seg: dict, i: int) -> Iterator[Res[dict[str, Any]]]:
    start, end = epoch(seg["startTime"]), epoch(seg.get("endTime"))
    offsets = {k: seg[k] for k in ("startTimeTimezoneUtcOffsetMinutes",
                                   "endTimeTimezoneUtcOffsetMinutes") if k in seg}
    if "visit" in seg:
        v = seg["visit"]
        top = v.get("topCandidate") or {}
        lat, lng = e7(top["placeLocation"]["latLng"])
        yield {"_table": "place_visit", "start_epoch": start, "end_epoch": end,
               "lat_e7": lat, "lng_e7": lng, "parent_visit_id": None,
               "place_id": top.get("placeId"), "semantic_type": top.get("semanticType"),
               "place_visit_level": v.get("hierarchyLevel") or 0,
               "raw": {**v, **offsets}, "_row": i}
    elif "activity" in seg:
        a = seg["activity"]
        slat, slng = e7(a["start"]["latLng"])
        elat, elng = e7(a["end"]["latLng"]) if (a.get("end") or {}).get("latLng") else (None, None)
        dist = a.get("distanceMeters")
        yield {"_table": "activity_segment", "start_epoch": start, "end_epoch": end,
               "start_lat_e7": slat, "start_lng_e7": slng,
               "end_lat_e7": elat, "end_lng_e7": elng,
               "activity_type": (a.get("topCandidate") or {}).get("type"),
               "distance_m": round(dist) if dist is not None else None,
               "raw": {**a, **offsets}, "_row": i}
    elif "timelinePath" in seg:
        for j, p in enumerate(seg["timelinePath"]):
            lat, lng = e7(p["point"])
            yield _location(epoch(p["time"]), lat, lng, source="TIMELINE_PATH",
                            _row=i * 10_000 + j)
    elif "timelineMemory" in seg:
        m = seg["timelineMemory"]
        for kind, detail in m.items():
            yield {"_table": "timeline_memory", "start_epoch": start, "kind": kind,
                   "end_epoch": end, "detail": detail, "_row": i}
    else:
        raise ValueError(f"segment with none of visit/activity/timelinePath/"
                         f"timelineMemory: keys {sorted(seg)}")


def _signal(sig: dict, i: int) -> Iterator[Res[dict[str, Any]]]:
    if "position" in sig:
        p = sig["position"]
        lat, lng = e7(p["LatLng"])
        alt, spd = p.get("altitudeMeters"), p.get("speedMetersPerSecond")
        yield _location(epoch(p["timestamp"]), lat, lng,
                        accuracy=p.get("accuracyMeters"),
                        altitude=round(alt) if alt is not None else None,
                        velocity=round(spd) if spd is not None else None,
                        source=(p.get("source") or None) and str(p["source"]).upper(),
                        _row=i)
    elif "activityRecord" in sig:
        return   # grouped per second in parse_device_timeline
    elif "wifiScan" in sig:
        return   # deliberately not stored; see known_fields.toml [location_history_device]
    else:
        raise ValueError(f"raw signal with none of position/activityRecord/wifiScan: "
                         f"keys {sorted(sig)}")


def _activity_records(signals: list[dict]) -> Iterator[Res[dict[str, Any]]]:
    """One row per second, with every sample from it.

    A second can hold several activityRecords with different contents. A row per
    record would need the record in the key, which puts confidence into identity; so
    the row is the second, and the samples are its value -- identical ones once, in
    file order.
    """
    per: dict[int, list] = {}
    for i, sig in enumerate(signals):
        if "activityRecord" not in sig:
            continue
        try:
            r = sig["activityRecord"]
            sample = r.get("probableActivities") or []
            bucket = per.setdefault(epoch(r["timestamp"]), [])
            if sample not in bucket:
                bucket.append(sample)
        except Exception as e:
            yield e
    for n, (ts, samples) in enumerate(sorted(per.items())):
        every = [a for s in samples for a in s]
        top = max(every, key=lambda x: x.get("confidence") or 0, default={})
        yield {"_table": "device_activity_record", "ts_epoch": ts,
               "samples": samples or None, "top_type": top.get("type"), "_row": n}


def parse_device_timeline(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    try:
        d = orjson.loads(path.read_bytes())
    except Exception as e:
        yield e
        return
    # A nested visit identical to its parent in everything but hierarchyLevel is
    # the same visit. Same key, so they would merge anyway; skipping the deeper one
    # makes the stored level the top one rather than whichever row came last.
    top_level: set[tuple] = set()
    visits = [s for s in d.get("semanticSegments") or [] if "visit" in s]
    for s in sorted(visits, key=lambda s: s["visit"].get("hierarchyLevel") or 0):
        v = s["visit"]
        sig = (s["startTime"], s.get("endTime"),
               (v.get("topCandidate") or {}).get("placeLocation", {}).get("latLng"))
        if (v.get("hierarchyLevel") or 0) > 0 and sig in top_level:
            s["_duplicate_of_parent"] = True
        top_level.add(sig)
    for i, seg in enumerate(d.get("semanticSegments") or []):
        if seg.get("_duplicate_of_parent"):
            continue
        try:
            yield from _segment(seg, i)
        except Exception as e:
            yield e
    # Raw signals AFTER the path. A timelinePath point can be the same fix as a
    # rawSignals.position (same second, exact E7), so they share a row.
    # load.upsert_sql lets the LATER row's non-null values win within one export
    # (export_ts ties count as newer), so writing the raw signal second makes the row
    # say what the phone measured -- "WIFI", with its accuracy -- rather than
    # "TIMELINE_PATH", which is derived from it.
    for i, sig in enumerate(d.get("rawSignals") or []):
        try:
            yield from _signal(sig, i)
        except Exception as e:
            yield e
    yield from _activity_records(d.get("rawSignals") or [])
    prof = d.get("userLocationProfile") or {}
    for i, fp in enumerate(prof.get("frequentPlaces") or []):
        try:
            lat, lng = e7(fp["placeLocation"]) if fp.get("placeLocation") else (None, None)
            yield {"_table": "location_profile_place", "place_id": fp["placeId"],
                   "lat_e7": lat, "lng_e7": lng, "label": fp.get("label"), "_row": i}
        except Exception as e:
            yield e
    for i, m in enumerate((prof.get("persona") or {}).get("travelModeAffinities") or []):
        yield {"_table": "location_travel_mode", "mode": m["mode"],
               "affinity": m.get("affinity"), "_row": i}
