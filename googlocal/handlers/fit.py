"""Google Fit: daily activity buckets and raw data points."""

from __future__ import annotations

import csv
import re
from datetime import date, datetime, time
from io import StringIO
from pathlib import Path
from typing import Any, Iterator

import ijson
import orjson

from ..model import ParseContext, Res

_DATE_FILE = re.compile(r"(\d{4}-\d{2}-\d{2})")

#: CSV header -> column. Anything not listed is collected into `extra` rather than
#: dropped, so a new metric shows up in the database instead of vanishing.
COLUMNS = {
    "Calories (kcal)": ("calories_kcal", float),
    "Distance (m)": ("distance_m", float),
    "Average heart rate (bpm)": ("heart_rate_avg", float),
    "Max heart rate (bpm)": ("heart_rate_max", float),
    "Min heart rate (bpm)": ("heart_rate_min", float),
    "Average speed (m/s)": ("speed_avg", float),
    "Max speed (m/s)": ("speed_max", float),
    "Min speed (m/s)": ("speed_min", float),
    "Step count": ("step_count", int),
    "Average weight (kg)": ("weight_avg_kg", float),
    "Low latitude (deg)": ("low_lat", float),
    "Low longitude (deg)": ("low_lng", float),
    "High latitude (deg)": ("high_lat", float),
    "High longitude (deg)": ("high_lng", float),
    "Inactive duration (ms)": ("inactive_ms", int),
    "Walking duration (ms)": ("walking_ms", int),
}
_IGNORED_HEADERS = {"Start time", "End time"}


def _num(v: str | None, cast) -> Any:
    if v is None or v == "":
        return None
    try:
        return cast(float(v)) if cast is int else cast(v)
    except (TypeError, ValueError):
        return None


def _combine(day: date, clock: str) -> datetime | None:
    """Join the date from the filename with the time-of-day from the column.

    The CSV's own time columns carry no date at all -- only a time and a UTC
    offset -- so using them alone collapses every bucket onto one day.
    """
    if not clock:
        return None
    try:
        t = time.fromisoformat(clock)
    except ValueError:
        return None
    return datetime.combine(day, t)


def parse_daily(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    m = _DATE_FILE.search(path.stem)
    if not m:
        yield ValueError(f"Fit daily file has no date in its name: {path.name}")
        return
    day = date.fromisoformat(m.group(1))

    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except Exception as e:
        yield e
        return

    for i, row in enumerate(csv.DictReader(StringIO(text))):
        try:
            start = _combine(day, (row.get("Start time") or "").strip())
            if start is None:
                continue
            # Every modelled column must be present in the emitted row even when
            # the CSV omits it: Fit's daily files do not all carry the same
            # headers (heart-rate columns appear only once a watch is paired),
            # and a missing key is a missing query parameter, not a NULL.
            out: dict[str, Any] = {col: None for col, _ in COLUMNS.values()}
            out["bucket_start"] = start
            out["bucket_end"] = _combine(day, (row.get("End time") or "").strip())
            extra: dict[str, Any] = {}
            empty = True
            for header, value in row.items():
                if header in _IGNORED_HEADERS or header is None:
                    continue
                spec = COLUMNS.get(header)
                if spec:
                    col, cast = spec
                    out[col] = _num(value, cast)
                    if out[col] is not None:
                        empty = False
                elif value:
                    extra[header] = value
                    empty = False
            if empty:
                # Fit emits a row for every 15-minute bucket of every day, almost
                # all of them entirely blank.
                continue
            out["extra"] = orjson.dumps(extra).decode() if extra else None
            out["_row"] = i
            yield out
        except Exception as e:
            yield e


def parse_all_data(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    """Stream one derived_*.json of raw Fit data points."""
    try:
        with path.open("rb") as fh:
            source = None
            for prefix, event, value in ijson.parse(fh):
                if prefix == "Data Source" and event == "string":
                    source = value
                    break
        with path.open("rb") as fh:
            # use_float: ijson defaults to decimal.Decimal for non-integer
            # numbers, which orjson cannot serialize.
            for i, pt in enumerate(ijson.items(fh, "Data Points.item",
                                               use_float=True)):
                try:
                    start = pt.get("startTimeNanos")
                    dtype = pt.get("dataTypeName")
                    if start is None or not dtype:
                        raise ValueError("data point lacks startTimeNanos/dataTypeName")
                    yield {
                        "data_type": dtype,
                        "start_nanos": int(start),
                        "end_nanos": int(pt["endTimeNanos"]) if pt.get("endTimeNanos") else None,
                        "data_source": source,
                        "origin_source": pt.get("originDataSourceId"),
                        "value": orjson.dumps(pt.get("fitValue"), default=str).decode()
                                 if pt.get("fitValue") else None,
                        "_row": i,
                    }
                except Exception as e:
                    yield e
    except Exception as e:
        yield e
