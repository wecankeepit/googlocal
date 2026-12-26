"""Google Home / Nest device history.

`HomeHistory.json` can be gigabytes, which the raw-landing guard refuses and should:
landing it whole would read the entire document into memory to store it as one
jsonb value. It streams instead, one event at a time, even where one home holds
most of the file; tests/test_mail_calendar_home.py measures that.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

import ijson
from ijson.common import ObjectBuilder

from ..model import ParseContext, Res


def _dig(d: Any, *path: str) -> Any:
    """Walk nested dicts, returning None rather than raising at any missing step.

    The event header is deeply nested and its shape varies by event type: a
    DeviceGeofenceState carries fields an UpdateData does not. Every lookup here is
    optional by construction.
    """
    for key in path:
        if not isinstance(d, dict):
            return None
        d = d.get(key)
    return d


_CLOSED = object()      # not None: a null event is a bad row, and must be counted as one
_HOME = "structure_history.item"
_NAME = _HOME + ".structure_name"
_EVENT = _HOME + ".events.item"


def _events(path: Path) -> Iterator[tuple[int, str | None, Any]]:
    """(home number, its name if read by now, event), holding one event at a time.

    A home is announced once, with _CLOSED for an event.
    """
    home, name = -1, None
    with path.open("rb") as fh:
        tokens = ijson.parse(fh, use_float=True)
        for prefix, kind, value in tokens:
            if prefix == _EVENT:
                if kind in ("start_map", "start_array"):
                    end = "end" + kind[5:]
                    build = ObjectBuilder()
                    build.event(kind, value)
                    # `prefix` is longer for everything inside, so the first
                    # close AT this prefix is this event's own.
                    for inner, kind, value in tokens:
                        build.event(kind, value)
                        if kind == end and inner == _EVENT:
                            break
                    value = build.value
                yield home, name, value
            elif prefix == _HOME:
                if kind == "start_map":
                    home, name = home + 1, None
                elif kind == "end_map":
                    yield home, name, _CLOSED
            elif prefix == _NAME:
                name = value


def _home_names(path: Path) -> list[str | None]:
    """Every home's name, in file order. A second read, for a file that puts the
    events first: keeping them until the name arrives is the thing not to do."""
    names: list[str | None] = []
    with path.open("rb") as fh:
        for prefix, kind, value in ijson.parse(fh):
            if prefix == _HOME and kind == "start_map":
                names.append(None)
            elif prefix == _NAME:
                names[-1] = value
    return names


def parse_home_history(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    n = 0
    names: list[str | None] | None = None
    for home, name, rec in _events(path):
        if not name:
            if names is None:
                names = _home_names(path)
            name = names[home]
        if rec is _CLOSED:
            if not name:
                yield ValueError("a structure has no structure_name; it is part "
                                 "of the key and guessing it would merge two homes")
            continue
        if not name:
            continue                      # said once, when the home closes
        n += 1
        try:
            ev = rec.get("event") or {}
            hdr = ev.get("event_header") or {}
            subj = hdr.get("subject") or {}
            yield {
                "structure_name": name,
                "at": rec.get("timestamp"),
                "observed_at": hdr.get("observed_timestamp"),
                "event_type": (ev.get("@type") or "").rsplit(".", 1)[-1] or None,
                "event_data_type": (_dig(ev, "event_data", "@type") or "")
                                   .rsplit(".", 1)[-1] or None,
                "importance": hdr.get("event_importance"),
                "resource_id": _dig(subj, "resource_id", "resource_id"),
                "resource_type": subj.get("resource_type"),
                "trait_label": subj.get("trait_instance_label"),
                "device_product_id": _dig(subj, "device", "product_id"),
                "device_vendor_code": _dig(subj, "device", "vendor_code"),
                "raw": ev,
                "_row": n - 1,
            }
        except Exception as e:
            yield e
