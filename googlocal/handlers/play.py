"""Google Play Store installs."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

import orjson

from ..model import ParseContext, Res


def _epoch(s: str | None) -> int | None:
    if not s:
        return None
    try:
        return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None


def parse_installs(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    try:
        doc = orjson.loads(path.read_bytes())
    except Exception as e:
        yield e
        return

    for i, entry in enumerate(doc):
        try:
            inst = entry.get("install") or {}
            d = inst.get("doc") or {}
            dev = inst.get("deviceAttribute") or {}
            first = _epoch(inst.get("firstInstallationTime"))
            package = d.get("title")
            if not package or first is None:
                raise ValueError("install lacks a package title or install time")
            yield {
                "package": package,
                "first_install_epoch": first,
                "doc_type": d.get("documentType"),
                "last_update_epoch": _epoch(inst.get("lastUpdateTime")),
                # Google writes "" rather than null for unknown device fields.
                "device_model": dev.get("model") or None,
                "device_manufacturer": dev.get("manufacturer") or None,
                "device_carrier": dev.get("carrier") or None,
                "device_name": dev.get("deviceDisplayName") or None,
                "_row": i,
            }
        except Exception as e:
            yield e
