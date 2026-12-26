"""Location History: raw records and the device dimension.

* Raw points are keyed on (ts, lat, lng) and nothing else. Google strips accuracy,
  altitude, velocity and heading from old records over time, so with one of those in
  the key a stripped re-export of the same point would fail to match and duplicate.
* `Settings.json` says which device each opaque `deviceTag` is.

The raw file can be more than a gigabyte, so it is streamed rather than loaded.
Place visits and travel are in semantic_ingest.py.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

import ijson

from ..model import ParseContext, Res

# Only these are safe to key on. Everything else is either revisable by Google or
# subject to silent attrition from old records.
DURABLE = ("ts_epoch", "lat_e7", "lng_e7")

# Columns Google strips from old records. Merged with COALESCE so that an older,
# richer export is never downgraded by a newer, stripped one.
ATTRITION = (
    "accuracy", "altitude", "vertical_accuracy", "velocity", "heading",
    "source", "device_tag", "platform_type", "form_factor", "os_level",
    "battery_charging", "place_id", "activity",
)


def _epoch_seconds(rec: dict[str, Any], key: str) -> int | None:
    """Resolve a timestamp across Takeout's 2022 format break.

    Before ~Jan 2022 the field is `<key>Ms`, a *string* of unix milliseconds.
    After, it is `<key>`, an ISO-8601 instant. A merged database contains both.
    Truncating to whole seconds is deliberate -- it is the key's resolution, and it
    makes the two eras compare equal for the same point.
    """
    ms = rec.get(f"{key}Ms")
    if ms is not None:
        try:
            return int(ms) // 1000
        except (TypeError, ValueError):
            return None
    iso = rec.get(key)
    if iso is None:
        return None
    if isinstance(iso, (int, float)):
        return int(iso)
    try:
        from datetime import datetime
        return int(datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None


def parse_records(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    """Stream `Location History.json` / `Records.json` into location rows."""
    with path.open("rb") as fh:
        # use_float: ijson yields decimal.Decimal otherwise, which orjson cannot
        # serialize when the `activity` array is written to jsonb.
        for i, rec in enumerate(ijson.items(fh, "locations.item", use_float=True)):
            try:
                ts = _epoch_seconds(rec, "timestamp")
                lat, lng = rec.get("latitudeE7"), rec.get("longitudeE7")
                if ts is None or lat is None or lng is None:
                    # Missing a durable field means there is no identity to key on
                    # and nothing we can do with the row.
                    raise ValueError(
                        f"missing durable field(s): "
                        f"ts={ts is not None} lat={lat is not None} lng={lng is not None}"
                    )
                yield {
                    "ts_epoch": ts,
                    "lat_e7": int(lat),
                    "lng_e7": int(lng),
                    "accuracy": rec.get("accuracy"),
                    "altitude": rec.get("altitude"),
                    "vertical_accuracy": rec.get("verticalAccuracy"),
                    "velocity": rec.get("velocity"),
                    "heading": rec.get("heading"),
                    # Both cases occur in real exports ('gps' and 'GPS'); normalize
                    # so a case flip between exports is not a data change.
                    "source": (rec.get("source") or None) and str(rec["source"]).upper(),
                    "device_tag": rec.get("deviceTag"),
                    "platform_type": rec.get("platformType"),
                    # The device build string. Strictly finer-grained than
                    # platformType.
                    "platform": rec.get("platform"),
                    "form_factor": rec.get("formFactor"),
                    "os_level": rec.get("osLevel"),
                    "battery_charging": rec.get("batteryCharging"),
                    "place_id": rec.get("placeId"),
                    "activity": rec.get("activity"),
                    "_row": i,
                }
            except Exception as e:  # one bad row must never stop a large file
                yield e


def parse_settings(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    """Parse `Location History/Settings.json` into the device dimension."""
    import orjson

    try:
        doc = orjson.loads(path.read_bytes())
    except Exception as e:
        yield e
        return

    for i, d in enumerate(doc.get("deviceSettings") or []):
        try:
            spec = d.get("deviceSpec") or {}
            yield {
                "device_tag": d["deviceTag"],
                "pretty_name": d.get("devicePrettyName"),
                "platform_type": d.get("platformType"),
                "manufacturer": spec.get("manufacturer"),
                "brand": spec.get("brand"),
                "model": spec.get("model"),
                "device": spec.get("device"),
                "product": spec.get("product"),
                "is_low_ram": spec.get("isLowRam"),
                "android_os_level": d.get("androidOsLevel"),
                "created_time": d.get("deviceCreationTime"),
                "_row": i,
            }
        except Exception as e:
            yield e
