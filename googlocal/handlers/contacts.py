"""Contacts, from vCard files.

A real vCard parser rather than line splitting: the format folds long lines onto
continuations beginning with a space, and escapes commas, colons and newlines
inside values.

These cards carry no UID. `vcard_md5` identifies the exact text of a card; who it is
about is decided by the `contact_identity` trigger in db/schema.sql.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Iterator

import orjson
import vobject

from ..model import ParseContext, Res


def _values(card, name: str) -> list[dict[str, Any]]:
    """Collect a repeated property with its type parameters (HOME, WORK, ...)."""
    out = []
    for item in card.contents.get(name, []):
        value = item.value
        if not isinstance(value, str):
            # ADR and N are structured; serialize their components in order.
            value = ";".join(str(p) for p in getattr(value, "__dict__", {}).values()) \
                if hasattr(value, "__dict__") else str(value)
        entry: dict[str, Any] = {"value": value}
        types = item.params.get("TYPE")
        if types:
            entry["type"] = types
        if item.group:
            entry["group"] = item.group
        out.append(entry)
    return out


def _js(v: Any) -> str | None:
    return orjson.dumps(v).decode() if v else None


def parse_vcf(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        yield e
        return

    # The containing folder is the contact group ("All Contacts", "Friends").
    group = ctx.relpath.split("/")[1] if "/" in ctx.relpath else "All Contacts"

    for i, raw in enumerate(_split_cards(text)):
        try:
            card = vobject.readOne(raw)
            fn = card.contents.get("fn")
            n = card.contents.get("n")
            note = card.contents.get("note")
            bday = card.contents.get("bday")
            yield {
                "group_name": group,
                "vcard_md5": hashlib.md5(raw.encode("utf-8")).digest(),
                "full_name": fn[0].value if fn else None,
                "structured_name": str(n[0].value) if n else None,
                "emails": _js(_values(card, "email")),
                "phones": _js(_values(card, "tel")),
                "addresses": _js(_values(card, "adr")),
                "organizations": _js(_values(card, "org")),
                "titles": _js(_values(card, "title")),
                "categories": _js(_values(card, "categories")),
                "note": note[0].value if note else None,
                "birthday": str(bday[0].value) if bday else None,
                "raw": raw,
                "_row": i,
            }
        except Exception as e:
            yield e


def _split_cards(text: str) -> Iterator[str]:
    """Split a multi-card .vcf into individual BEGIN/END blocks.

    Done by hand rather than with readComponents so that one malformed card does
    not abort the whole file -- each block is parsed independently and a failure is
    recorded against that card alone.
    """
    buf: list[str] = []
    for line in text.splitlines():
        if line.startswith("BEGIN:VCARD"):
            buf = [line]
        elif line.startswith("END:VCARD"):
            if buf:
                buf.append(line)
                yield "\r\n".join(buf)
                buf = []
        elif buf:
            buf.append(line)
