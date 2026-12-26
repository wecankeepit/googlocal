"""Generic JSON lander for products without a bespoke table.

Most Takeout products are small and structurally unique. Modelling each before there
is a question to ask of it would be a great deal of schema for no queries -- but
leaving them `unhandled` makes them invisible, which is the failure this program is
built to avoid.

Landing the document whole is the middle path: everything is queryable now, and
any product can be promoted to a typed table later without re-ingesting, because
the JSON is already in the database.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

import orjson

from ..model import ParseContext, Res

#: Documents above this size are skipped rather than landed. A jsonb column can
#: hold far more, but a single enormous document is a sign the product deserves a
#: real handler (Location History's Records.json, for instance).
MAX_BYTES = 32 * 1024 * 1024


def _csv_quoted_json(line: bytes) -> Any:
    """A JSON object written as a CSV FIELD: wrapped in quotes, inner quotes doubled.

        "{""log_time"":""2016-01-02T03:04:05"",""entity_resource_id"":...}"

    Nest writes .jsonl files this way. Only a line that is exactly one quoted field is
    accepted, so an ordinary malformed line still counts as unparseable.
    """
    import csv

    text = line.decode("utf-8").strip()
    if not (text.startswith('"') and text.endswith('"')):
        raise ValueError("not a quoted field")
    fields = next(csv.reader([text]))
    if len(fields) != 1:
        raise ValueError("more than one field")
    try:
        return orjson.loads(fields[0])
    except orjson.JSONDecodeError:
        # A THIRD layer, in some of them: values that are themselves JSON strings
        # were escaped once too often, so an inner quote reads \\" -- an escaped
        # backslash, then a quote that ends the string -- where JSON needs \".
        # Collapsed only after the direct parse has failed.
        return orjson.loads(fields[0].replace('\\\\"', '\\"'))


#: Google's anti-JSON-hijacking prefix, as its own first line.
_XSSI = b")]}'"


def _strip_xssi(raw: bytes) -> bytes:
    """Drop the prefix only where Google puts it: alone on the first line."""
    first, nl, rest = raw.lstrip(b"\xef\xbb\xbf").partition(b"\n")
    return rest if nl and first.strip() == _XSSI else raw


def parse_json_document(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    try:
        size = path.stat().st_size
        if size > MAX_BYTES:
            raise ValueError(
                f"document is {size / 1048576:.1f} MB, above the {MAX_BYTES // 1048576} MB "
                "raw-landing limit; this product warrants a dedicated handler")
        raw = path.read_bytes()
        if not raw.strip():
            # An empty document is Google saying "nothing here", not a parse
            # failure. Landed like a header-only CSV -- a record that we looked.
            yield {"relpath": ctx.relpath, "doc": "null", "doc_kind": "empty",
                   "element_count": 0, "_row": 0}
            return
        if path.suffix.lower() == ".jsonl":
            # JSON Lines: one document per line, not a JSON document overall.
            # Nest ships notifications and home/away history this way -- and its
            # notifications.jsonl BEGINS MID-RECORD, so the first line is a
            # fragment. Unparseable lines are skipped rather than failing the file.
            doc, skipped = [], 0
            for line in raw.splitlines():
                if not line.strip():
                    continue
                try:
                    doc.append(orjson.loads(line))
                except Exception:
                    try:
                        doc.append(_csv_quoted_json(line))
                    except Exception:
                        skipped += 1
            if not doc:
                raise ValueError(f"no parseable JSON lines ({skipped} unparseable)")
        else:
            doc = orjson.loads(_strip_xssi(raw))
    except Exception as e:
        yield e
        return

    yield {
        "relpath": ctx.relpath,
        # Re-serialized rather than passed through: orjson normalizes the encoding
        # and this guarantees what we store is what we parsed.
        "doc": orjson.dumps(doc).decode(),
        "doc_kind": "array" if isinstance(doc, list) else "object",
        "element_count": len(doc) if isinstance(doc, list) else None,
        "_row": 0,
    }


#: CSVs are landed whole like JSON documents, for the same reason and with the
#: same limit.
#:
#: Delimiter is SNIFFED, not assumed. Discover's exports are tab-separated while
#: Saved's are comma-separated, and both are named .csv -- assuming a comma would
#: land three-column files as one column containing tabs, which parses cleanly
#: and is wrong, the worst combination.
def parse_csv_document(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    import csv
    import io

    try:
        size = path.stat().st_size
        if size > MAX_BYTES:
            raise ValueError(
                f"document is {size / 1048576:.1f} MB, above the {MAX_BYTES // 1048576} MB "
                "raw-landing limit; this product warrants a dedicated handler")
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except Exception as e:
        yield e
        return

    if not text.strip():
        # Landing an empty array records that we looked, as a header-only file does.
        yield {"relpath": ctx.relpath, "doc": "[]", "doc_kind": "csv",
               "element_count": 0, "_row": 0}
        return

    try:
        sample = text[:8192]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
        except csv.Error:
            dialect = csv.excel
        rows = list(csv.DictReader(io.StringIO(text), dialect=dialect))
    except Exception as e:
        yield e
        return

    yield {
        "relpath": ctx.relpath,
        # Serialized here for the same reason the JSON lander re-serializes:
        # what is stored is exactly what was parsed.
        "doc": orjson.dumps(
            [{k: v for k, v in r.items() if k is not None} for r in rows]
        ).decode(),
        "doc_kind": "csv",
        "element_count": len(rows),
        "_row": 0,
    }


#: Plain text, landed as its lines: for files too small and too odd to model.
def parse_text_document(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    try:
        size = path.stat().st_size
        if size > MAX_BYTES:
            raise ValueError(
                f"document is {size / 1048576:.1f} MB, above the {MAX_BYTES // 1048576} MB "
                "raw-landing limit; this product warrants a dedicated handler")
        lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except Exception as e:
        yield e
        return
    yield {"relpath": ctx.relpath, "doc": orjson.dumps({"lines": lines}).decode(),
           "doc_kind": "text", "element_count": len(lines), "_row": 0}


#: HTML landed as its title and visible text. NotebookLM ships its chat sessions and
#: source documents this way, Play Games its playtime and player pages. The markup is
#: presentation; the text is the record. Tables are flattened to text in reading
#: order -- enough to search and to promote from, which is what landing whole is for.
def parse_html_document(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    from html.parser import HTMLParser

    class _Text(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.title, self.parts, self._skip, self._in_title = "", [], 0, False

        def handle_starttag(self, tag, attrs):
            if tag in ("script", "style"):
                self._skip += 1
            elif tag == "title":
                self._in_title = True
            elif tag in ("br", "p", "div", "tr", "li", "h1", "h2", "h3", "h4", "table"):
                self.parts.append("\n")

        def handle_endtag(self, tag):
            if tag in ("script", "style") and self._skip:
                self._skip -= 1
            elif tag == "title":
                self._in_title = False
            elif tag in ("td", "th"):
                self.parts.append("\t")

        def handle_data(self, data):
            if self._skip:
                return
            if self._in_title:
                self.title += data
            else:
                self.parts.append(data)

    try:
        size = path.stat().st_size
        if size > MAX_BYTES:
            raise ValueError(
                f"document is {size / 1048576:.1f} MB, above the {MAX_BYTES // 1048576} MB "
                "raw-landing limit; this product warrants a dedicated handler")
        p = _Text()
        p.feed(path.read_text(encoding="utf-8", errors="replace"))
        lines = [" ".join(l.split()) for l in "".join(p.parts).splitlines()]
        text = "\n".join(l for l in lines if l)
    except Exception as e:
        yield e
        return
    yield {"relpath": ctx.relpath,
           "doc": orjson.dumps({"title": p.title.strip(), "text": text}).decode(),
           "doc_kind": "html", "element_count": None, "_row": 0}


#: My Maps ships each map as a .kmz: a zip holding doc.kml. The styles are
#: presentation; the placemarks -- name, description, geometry, and the layer
#: (Folder) they sit in -- are what the person made. Coordinates are kept as the
#: KML text ("lng,lat,alt" tuples), not re-projected. Google Earth sends the same
#: document unzipped, as a bare .kml.
def parse_kmz_document(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    import xml.etree.ElementTree as ET
    import zipfile

    ns = {"k": "http://www.opengis.net/kml/2.2"}

    def txt(el, tag):
        f = el.find(f"k:{tag}", ns)
        return (f.text or "").strip() if f is not None and f.text else None

    try:
        if path.suffix.lower() == ".kml":
            root = ET.fromstring(path.read_bytes())
        else:
            with zipfile.ZipFile(path) as z:
                kml = [n for n in z.namelist() if n.lower().endswith(".kml")]
                if len(kml) != 1:
                    raise ValueError(f"expected one .kml in the kmz, found {kml}")
                root = ET.fromstring(z.read(kml[0]))
        doc = root.find("k:Document", ns)
        if doc is None:
            raise ValueError("no <Document> in the kml")
        placemarks = []
        for folder in [doc, *doc.iter(f"{{{ns['k']}}}Folder")]:
            layer = txt(folder, "name") if folder is not doc else None
            for pm in folder.findall("k:Placemark", ns):
                geom = next((g for g in pm if g.tag.split("}")[1] in
                             ("Point", "LineString", "Polygon", "MultiGeometry")), None)
                coords = [" ".join(c.text.split()) for c in pm.iter(f"{{{ns['k']}}}coordinates")
                          if c.text]
                placemarks.append({"layer": layer, "name": txt(pm, "name"),
                                   "description": txt(pm, "description"),
                                   "geometry": geom.tag.split("}")[1] if geom is not None else None,
                                   "coordinates": coords})
        out = {"name": txt(doc, "name"), "description": txt(doc, "description"),
               "placemarks": placemarks}
    except Exception as e:
        yield e
        return
    yield {"relpath": ctx.relpath, "doc": orjson.dumps(out).decode(), "doc_kind": "kml",
           "element_count": len(placemarks), "_row": 0}


#: A file whose name lost its extension -- NotebookLM truncates long artifact names --
#: landed by what it CONTAINS: HTML to the HTML lander, UTF-8 text to the text lander.
#: Anything else is an error, recorded, rather than a guess: a PNG slide reaching here
#: means the rule above it did not match, which is worth hearing about.
def parse_sniffed_document(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    try:
        head = path.open("rb").read(2048)
    except Exception as e:
        yield e
        return
    low = head.lstrip().lower()
    if low.startswith((b"<!doctype html", b"<html")) or b"<html" in low[:512]:
        yield from parse_html_document(path, ctx)
        return
    if b"\x00" not in head:
        try:
            head.decode("utf-8")
        except UnicodeDecodeError as e:
            if e.start < len(head) - 4:          # not merely a character cut at 2048
                yield ValueError(f"no extension and not UTF-8 text: {head[:8]!r}")
                return
        yield from parse_text_document(path, ctx)
        return
    yield ValueError(f"no extension and binary content: {head[:8]!r}")
