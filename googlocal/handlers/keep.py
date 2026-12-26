"""Google Keep notes.

One JSON file per note. The export also emits an HTML rendering of every note
alongside the JSON; the HTML is redundant and is ignored.

A Keep export carries no note id. Where there is a creation time it is the note's
identity, and the file name is otherwise: the `keep_note_identity` trigger in
db/schema.sql decides. `userEditedTimestampUsec` changes on every edit.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

import orjson

from ..model import ParseContext, Res
from ..paths import nfc


def parse_note(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    try:
        d = orjson.loads(path.read_bytes())
    except Exception as e:
        yield e
        return

    def js(key: str) -> str | None:
        v = d.get(key)
        return orjson.dumps(v).decode() if v else None

    try:
        yield {
            "source_file": nfc(path.name),
            "title": d.get("title") or None,
            "text_content": d.get("textContent") or None,
            "list_content": js("listContent"),
            "annotations": js("annotations"),
            "attachments": js("attachments"),
            "sharees": js("sharees"),
            "color": d.get("color"),
            "is_trashed": d.get("isTrashed"),
            "is_pinned": d.get("isPinned"),
            "is_archived": d.get("isArchived"),
            "edited_usec": d.get("userEditedTimestampUsec"),
            # Absent from older exports.
            "created_usec": d.get("createdTimestampUsec"),
            "_row": 0,
        }
    except Exception as e:
        yield e
