"""My Activity, from Google's HTML export.

My Activity is the per-product firehose -- Search, Maps, Assistant, Ads, YouTube,
Android. Its format toggle defaults to HTML, so a default export has no JSON at
all. Hence this parser.

Two constraints shape the implementation:

* SIZE. One service's file can be very large, and a parser that loads it whole can
  run out of memory. This reads the file in fixed chunks and yields one activity
  cell at a time, so memory is constant regardless of file size.

* FIDELITY. The HTML format cannot distinguish a description from a subtitle --
  a known, unfixable limitation of the format rather than of this parser. What is
  recoverable (header, action, title, link, timestamp, products) is recovered; the
  rest is preserved verbatim in `details`.
"""

from __future__ import annotations

import re
from datetime import datetime
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Iterator

import orjson

from ..model import ParseContext, Res
from ..util.timeparse import TimestampError, parse_html_timestamp

CELL_MARKER = '<div class="outer-cell'
CHUNK = 1 << 20  # 1 MiB


def iter_cells(path: Path) -> Iterator[str]:
    """Yield each activity cell's HTML, reading the file in fixed-size chunks.

    Memory stays flat: only the current chunk and one partial cell are held, however
    large the file is.
    """
    buf = ""
    started = False
    with path.open("r", encoding="utf-8", errors="replace") as fh:
        while True:
            chunk = fh.read(CHUNK)
            if not chunk:
                break
            buf += chunk
            while True:
                start = buf.find(CELL_MARKER)
                if start < 0:
                    # Keep a tail long enough that a marker split across a chunk
                    # boundary is still found next time round.
                    if len(buf) > len(CELL_MARKER):
                        buf = buf[-len(CELL_MARKER):]
                    break
                nxt = buf.find(CELL_MARKER, start + len(CELL_MARKER))
                if nxt < 0:
                    buf = buf[start:]
                    started = True
                    break
                yield buf[start:nxt]
                buf = buf[nxt:]
                started = True
    if started and buf.strip():
        tail = buf.find("</body>")
        yield buf[:tail] if tail > 0 else buf


class _CellParser(HTMLParser):
    """Collect the text and links of one activity cell, by containing div class."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.section: str | None = None
        self.header: list[str] = []
        self.body: list[tuple[str, str, str]] = []   # (kind, text, href)
        self.caption: list[tuple[str, str, str]] = []
        self._depth = 0
        self._href: str | None = None
        self._bold = False

    def handle_starttag(self, tag: str, attrs) -> None:
        a = dict(attrs)
        if tag == "div":
            self._depth += 1
            cls = a.get("class", "")
            if "header-cell" in cls:
                self.section = "header"
            elif "caption" in cls:
                self.section = "caption"
            elif "content-cell" in cls and "body-1" in cls:
                # Only the first body cell carries the activity; the second is an
                # empty right-aligned spacer.
                self.section = "body" if not self.body else None
        elif tag == "a":
            self._href = a.get("href")
        elif tag == "b":
            self._bold = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "div":
            self._depth -= 1
        elif tag == "a":
            self._href = None
        elif tag == "b":
            self._bold = False

    def handle_data(self, data: str) -> None:
        text = data.strip()
        if not text:
            return
        if self.section == "header":
            self.header.append(text)
        elif self.section == "body":
            kind = "link" if self._href else "text"
            self.body.append((kind, text, self._href or ""))
        elif self.section == "caption":
            self.caption.append(("label" if self._bold else "value", text, ""))


PROMPT = "Your prompt"
#: AI Mode and Ask Maps put the conversation after the timestamp, each turn under one
#: of these. A question is one <p>, label included; an answer runs to the next label.
_TURN = re.compile(r"<p><strong>(Your prompt|Search(?:'|&#39;|\u2019)s response|"
                   r"Response from [^<:]+):</strong>")


def _plain(fragment: str) -> str:
    s = re.sub(r"(?i)<br\s*/?>|</(p|li|div|h\d|tr)>", "\n", fragment)
    s = unescape(re.sub(r"<[^>]+>", "", s))
    return re.sub(r"\s*\n\s*", "\n", s).strip()


def conversation(cell_html: str) -> list[dict[str, str]]:
    """The turns of one entry, in order: [{"from": "Your prompt", "text": ...}, ...].
    An answer's text is kept without its links and formatting."""
    turns = list(_TURN.finditer(cell_html))
    out = []
    for m, nxt in zip(turns, [*turns[1:], None]):
        end = nxt.start() if nxt else cell_html.find('<div class="content-cell', m.end())
        stop = cell_html.find("</p>", m.end()) if m.group(1) == PROMPT else end
        body = cell_html[m.end():stop if stop >= 0 else len(cell_html)]
        out.append({"from": unescape(m.group(1)), "text": _plain(body)})
    return out


def parse_cell(cell_html: str, *, default_zone: str = "UTC") -> dict[str, Any]:
    """Turn one cell's HTML into an activity row. Raises on unusable input."""
    p = _CellParser()
    p.feed(cell_html)
    p.close()

    if not p.body:
        raise ValueError("activity cell has no body content")

    # The trailing text chunk is the timestamp; everything before it describes
    # the action.
    ts_epoch = None
    body = list(p.body)
    for i in range(len(body) - 1, -1, -1):
        kind, text, _ = body[i]
        if kind != "text":
            continue
        try:
            ts_epoch = parse_html_timestamp(text, default_zone=default_zone)
            body = body[:i]
            break
        except TimestampError:
            continue
    if ts_epoch is None:
        raise TimestampError(
            f"no parseable timestamp in cell: {[b[1] for b in p.body][-3:]!r}")

    link = next(((t, h) for k, t, h in body if k == "link"), None)
    action = " ".join(t for k, t, _ in body if k == "text").strip() or None

    # Caption is a sequence of "Label:" followed by its values.
    sections: dict[str, list[str]] = {}
    current = None
    for kind, text, _ in p.caption:
        if kind == "label":
            current = text.rstrip(":").strip()
            sections.setdefault(current, [])
        elif current:
            sections[current].append(text)

    products = sections.get("Products") or []
    details: dict[str, Any] = {k: v for k, v in sections.items() if k != "Products"}
    if turns := conversation(cell_html):
        details["conversation"] = turns

    return {
        "header": " ".join(p.header).strip() or None,
        "action": action,
        "title": link[0] if link else None,
        "title_url": link[1] if link else None,
        "ts_epoch": ts_epoch,
        "products": orjson.dumps(products).decode() if products else None,
        "details": orjson.dumps(details).decode() if details else None,
    }


#: Services Google has renamed -> the name their rows already carry. The name is in
#: the primary key and in identity_md5 (as the cell's header), so without this a
#: rename re-inserts a service's whole history beside itself. Both the directory and
#: the header are covered.
RENAMED_SERVICES = {"Images": "Image Search"}


def parse_my_activity(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    """Stream one MyActivity.html into activity rows."""
    # "My Activity/Search/MyActivity.html" -> "Search"
    parts = ctx.relpath.split("/")
    # '&' folded to '_': exports have spelled it "Google Play Movies _ TV" and
    # "Google Play Movies & TV", and activity_product is in the primary key.
    product = parts[1].replace("&", "_") if len(parts) > 2 else None
    product = RENAMED_SERVICES.get(product, product)

    for i, cell in enumerate(iter_cells(path)):
        try:
            row = parse_cell(cell)
            row["activity_product"] = product
            # Only a header naming the file's own service: in other services the
            # header can be a site or an app that happens to be called "Images".
            if RENAMED_SERVICES.get(row["header"]) == product:
                row["header"] = product
            # Recorded so a later JSON-format export of the same activity is
            # distinguishable from this HTML-derived one.
            row["source_format"] = "html"
            row["_row"] = i
            yield row
        except Exception as e:
            yield e


#: What of a JSON record has a column of its own. Everything else goes to `details`
#: under Google's own name, so a field it adds is kept without anyone noticing it.
_JSON_COLUMNS = frozenset({"header", "title", "titleUrl", "time", "products"})


def gemini_row(rec: dict) -> dict[str, Any]:
    """One Gemini Apps JSON record -> an activity row.

    `action` is the title whole -- "Prompted <the prompt>" -- because with no link there
    is nothing to split it from; the answer (safeHtmlItem), the conversation's link and
    the attachment names are in `details`.
    """
    if rec.get("titleUrl"):
        # Not a known shape. Other services' JSON joins a verb and a link's text in
        # one title; guessing the split would give this row a second identity later.
        raise ValueError("a Gemini Apps record with a titleUrl: its split is not known")
    if not rec.get("title"):
        raise ValueError("a Gemini Apps record with no title")
    ts = datetime.fromisoformat(rec["time"].replace("Z", "+00:00"))
    extra = {k: v for k, v in rec.items() if k not in _JSON_COLUMNS and v}
    return {
        "header": rec.get("header") or None,
        "action": rec["title"],
        "title": None,
        "title_url": None,
        "ts_epoch": int(ts.timestamp()),
        "products": orjson.dumps(rec["products"]).decode() if rec.get("products") else None,
        "details": orjson.dumps(extra).decode() if extra else None,
        "activity_product": "Gemini Apps",
        "source_format": "json",
    }


def parse_gemini_json(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    """My Activity/Gemini Apps/MyActivity.json -> activity rows."""
    try:
        doc = orjson.loads(path.read_bytes())
    except Exception as e:
        yield e
        return
    for i, rec in enumerate(doc):
        try:
            yield {**gemini_row(rec), "_row": i}
        except Exception as e:
            yield e
