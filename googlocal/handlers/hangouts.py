"""Hangouts conversations.

Hangouts is gone, so this data exists only in archives already taken: a new export
does not contain it.

Message text lives in `chat_message.message_content.segment[]`, a list of typed
runs (TEXT, LINE_BREAK, LINK) which are joined back into a single string.
Timestamps are MICROSECONDS.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

import orjson

from ..model import ParseContext, Res


def _segments_to_text(chat_message: dict | None) -> str | None:
    if not chat_message:
        return None
    content = chat_message.get("message_content") or {}
    parts: list[str] = []
    for seg in content.get("segment") or []:
        kind = seg.get("type")
        if kind == "LINE_BREAK":
            parts.append("\n")
        elif kind == "LINK":
            parts.append(seg.get("text") or (seg.get("link_data") or {}).get("link_target") or "")
        else:
            parts.append(seg.get("text") or "")
    text = "".join(parts).strip()
    return text or None


def _attachments(chat_message: dict | None) -> list[Any] | None:
    if not chat_message:
        return None
    content = chat_message.get("message_content") or {}
    att = content.get("attachment")
    return att or None


def parse_hangouts(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    try:
        doc = orjson.loads(path.read_bytes())
    except Exception as e:
        yield e
        return

    for i, entry in enumerate(doc.get("conversations") or []):
        conv = (entry.get("conversation") or {}).get("conversation") or {}
        conv_id = ((entry.get("conversation") or {}).get("conversation_id") or {}).get("id") \
            or (conv.get("id") or {}).get("id")
        try:
            if not conv_id:
                raise ValueError("conversation has no id")
            participants = conv.get("participant_data") or []
            yield {
                "_table": "hangouts_conversation",
                "conversation_id": conv_id,
                "conv_type": conv.get("type"),
                "name": conv.get("name"),
                "participants": orjson.dumps(participants).decode() if participants else None,
                "_row": i,
            }
        except Exception as e:
            yield e
            continue

        for j, ev in enumerate(entry.get("events") or []):
            try:
                event_id = ev.get("event_id")
                if not event_id:
                    raise ValueError("event has no event_id")
                ts = ev.get("timestamp")
                chat_message = ev.get("chat_message")
                att = _attachments(chat_message)
                yield {
                    "_table": "hangouts_event",
                    "event_id": event_id,
                    "conversation_id": (ev.get("conversation_id") or {}).get("id") or conv_id,
                    # Microseconds, not milliseconds and not seconds.
                    "ts_epoch": int(ts) // 1_000_000 if ts else None,
                    "sender_gaia_id": (ev.get("sender_id") or {}).get("gaia_id"),
                    "event_type": ev.get("event_type"),
                    "text": _segments_to_text(chat_message),
                    "attachments": orjson.dumps(att).decode() if att else None,
                    "_row": j,
                }
            except Exception as e:
                yield e
