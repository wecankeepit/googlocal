"""Google Fi voicemails, kept as audio.

An export holds one MP3 for each, named for the instant it was left --
"Content/Voicemails V1/Voicemail.2020.01.02 03.04.05 Z.mp3" -- and no other
record of it: no caller, no transcript, no duration. So the bytes are the
record, and the name is the key.
"""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterator

from ..model import ParseContext, Res

_NAME = re.compile(r"Voicemail\.(\d{4})\.(\d{2})\.(\d{2}) (\d{2})\.(\d{2})\.(\d{2}) Z\.mp3$")

#: Above this, the file is not a voicemail.
MAX_BYTES = 16 * 1024 * 1024


def recorded_at(relpath: str) -> datetime | None:
    """The UTC instant in the file name, or None if the name is not that shape."""
    m = _NAME.search(relpath)
    return datetime(*map(int, m.groups()), tzinfo=UTC) if m else None


def is_mp3(head: bytes) -> bool:
    """ID3-tagged, or a bare MPEG audio frame sync."""
    return head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0)


def parse_voicemail(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    at = recorded_at(ctx.relpath)
    if at is None:
        yield ValueError(f"not a Fi voicemail name: {ctx.relpath!r}")
        return
    try:
        if path.stat().st_size > MAX_BYTES:
            raise ValueError(f"{path.stat().st_size:,} bytes is too large for a voicemail")
        data = path.read_bytes()
    except Exception as e:
        yield e
        return
    if not is_mp3(data[:4]):
        yield ValueError(f"named .mp3 but begins {data[:8]!r}")
        return
    yield {"recorded_at": at.isoformat(), "relpath": ctx.relpath, "size_bytes": len(data),
           "sha256": hashlib.sha256(data).hexdigest(), "audio": data, "_row": 0}
