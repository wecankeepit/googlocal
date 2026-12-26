"""Blogger: the posts, which live in Atom feeds.

The CSVs beside them (settings, profile, followers) land whole through
`rawjson.parse_csv_document`.

The writing is in `feed.atom`, one per blog.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Iterator

from ..model import ParseContext, Res
from ..paths import nfc

_ATOM = "{http://www.w3.org/2005/Atom}"
#: Blogger's own namespace. The post kind, status and trashed flag live HERE,
#: not in Atom's <category term="...kind#post">, which is the older GData
#: spelling. In the 2018 schema <category> is present and EMPTY.
_B = "{http://schemas.google.com/blogger/2018}"


def _text(el, tag: str, ns: str = _ATOM) -> str | None:
    found = el.find(f"{ns}{tag}")
    return (found.text or None) if found is not None else None


def parse_atom(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    try:
        root = ET.parse(path).getroot()
    except Exception as e:
        yield e
        return

    blog = _text(root, "title") or nfc(path.parent.name)

    for i, entry in enumerate(root.findall(f"{_ATOM}entry")):
        try:
            entry_id = _text(entry, "id")
            if not entry_id:
                raise ValueError(f"atom entry {i} has no id")
            link = None
            for l in entry.findall(f"{_ATOM}link"):
                if l.get("rel") == "alternate":
                    link = l.get("href")
                    break
            author = entry.find(f"{_ATOM}author")
            # A feed carries posts, comments, pages and settings; `type` is what
            # separates them and dropping it would make a comment
            # indistinguishable from a post.
            kind = _text(entry, "type", ns=_B)
            yield {
                "blog": blog,
                "entry_id": entry_id,
                "kind": kind,
                "title": _text(entry, "title"),
                "content": _text(entry, "content") or _text(entry, "summary"),
                "author_name": _text(author, "name") if author is not None else None,
                "url": link,
                "published_at": _text(entry, "published"),
                "updated_at": _text(entry, "updated"),
                "created_at": _text(entry, "created", ns=_B),
                "status": _text(entry, "status", ns=_B),
                "is_trashed": (_text(entry, "trashed", ns=_B) or "").lower() == "true",
                "filename": _text(entry, "filename", ns=_B),
                "_row": i,
            }
        except Exception as e:
            yield e
