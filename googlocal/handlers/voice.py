"""Google Voice: calls, texts and voicemails.

One XHTML file per record, using hCard/hCalendar microformats. The useful parts:

* the FILENAME encodes contact, record type and timestamp
  ("+12065550123 - Text - 2016-01-02T03_04_05Z.html"), though both the contact and
  the type can be absent (" - Missed - 2016-01-02T03_04_05Z.html", and some files
  carry a contact name with no type at all);
* `<abbr class="published|dt" title="...">` holds a real ISO-8601 instant WITH
  OFFSET -- always prefer it over the human text beside it, which would otherwise
  need the same ambiguous zone-abbreviation guessing My Activity needs;
* `<abbr class="duration" title="PT12S">` is an ISO-8601 duration;
* voicemails carry a transcript in `<span class="full-text">`.
"""

from __future__ import annotations

import re
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Iterator

import orjson

from ..model import ParseContext, Res
from ..paths import nfc

RECORD_TYPES = ("Text", "Placed", "Received", "Missed", "Voicemail", "Recorded")

_FNAME = re.compile(
    r"^(?P<contact>.*?)\s*-\s*(?P<type>" + "|".join(RECORD_TYPES) + r")\s*-\s*"
    r"(?P<ts>[0-9T_Z:-]+)$")
_FNAME_NOTYPE = re.compile(r"^(?P<contact>.*?)\s*-\s*(?P<ts>[0-9T_Z:-]+)$")
_DURATION = re.compile(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?$")


def _duration_seconds(s: str | None) -> int | None:
    if not s:
        return None
    m = _DURATION.match(s.strip())
    if not m:
        return None
    h, mi, sec = m.groups()
    return int(h or 0) * 3600 + int(mi or 0) * 60 + int(float(sec or 0))


def _iso(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


class _VoiceParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.published: str | None = None
        self.duration: str | None = None
        self.labels: list[str] = []
        self.transcript: list[str] = []
        self.tels: list[str] = []
        self.messages: list[dict[str, Any]] = []
        self.deleted: bool | None = None
        self._in_q = False
        self._in_fulltext = False
        self._in_tag = False
        self._in_deleted = False
        self._cur_dt: str | None = None
        self._cur_tel: str | None = None
        self._in_fn = False
        self._cur_fn: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class", "")
        if tag == "abbr":
            title = a.get("title")
            if "duration" in cls:
                self.duration = title
            elif "published" in cls:
                self.published = title
            elif "dt" in cls.split():
                # A per-message timestamp inside a text thread.
                self._cur_dt = title
                if self.published is None:
                    self.published = title
        elif tag == "a":
            href = a.get("href", "")
            if href.startswith("tel:"):
                num = href[4:] or None
                self._cur_tel = num
                if num and num not in self.tels:
                    self.tels.append(num)
            if a.get("rel") == "tag" or "tag" in (a.get("rel") or ""):
                self._in_tag = True
        elif tag == "q":
            self._in_q = True
        elif tag == "span":
            if "full-text" in cls:
                self._in_fulltext = True
            elif "fn" in cls.split():
                self._in_fn = True
                self._cur_fn = []
            elif "deletedStatusContainer" in cls:
                self._in_deleted = True
        elif tag == "div" and "deletedStatusContainer" in cls:
            self._in_deleted = True

    def handle_endtag(self, tag):
        if tag == "q":
            self._in_q = False
        elif tag == "a":
            self._in_tag = False
        elif tag == "span":
            self._in_fulltext = False
            self._in_fn = False
        elif tag == "div":
            self._in_deleted = False

    def handle_data(self, data):
        text = data.strip()
        if not text:
            return
        if self._in_q:
            self.messages.append({
                "sent_at": self._cur_dt,
                "sender_number": self._cur_tel,
                "sender_name": " ".join(self._cur_fn).strip() or None,
                "text": text,
            })
        elif self._in_fulltext:
            self.transcript.append(text)
        elif self._in_tag:
            self.labels.append(text)
        elif self._in_fn:
            self._cur_fn.append(text)
        elif self._in_deleted and "User Deleted" in data:
            self.deleted = "True" in data


def parse_record(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    stem = nfc(path.stem)
    m = _FNAME.match(stem) or _FNAME_NOTYPE.match(stem)
    contact_from_name = (m.group("contact").strip() or None) if m else None
    rec_type = m.groupdict().get("type") if m else None

    try:
        p = _VoiceParser()
        p.feed(path.read_text(encoding="utf-8", errors="replace"))
        p.close()
    except Exception as e:
        yield e
        return

    # A file without a type in its name still declares one in its labels.
    if not rec_type and p.labels:
        for label in p.labels:
            if label in RECORD_TYPES:
                rec_type = label
                break

    # A contact that looks like a phone number belongs in the number column; a
    # contact that looks like a name belongs in the name column.
    number = name = None
    if contact_from_name:
        if re.fullmatch(r"\+?\d[\d ()-]*", contact_from_name):
            number = contact_from_name
        else:
            name = contact_from_name
    if not number and p.tels:
        number = p.tels[0]

    yield {
        "_table": "voice_record",
        "source_file": nfc(path.name),
        "record_type": rec_type,
        "contact_number": number,
        "contact_name": name,
        "started_at": _iso(p.published),
        "duration_s": _duration_seconds(p.duration),
        "transcript": " ".join(p.transcript) or None,
        "labels": orjson.dumps(p.labels).decode() if p.labels else None,
        "user_deleted": p.deleted,
        "message_count": len(p.messages) or None,
        "_row": 0,
    }

    for i, msg in enumerate(p.messages):
        yield {
            "_table": "voice_message",
            "source_file": nfc(path.name),
            "seq": i,
            "sent_at": _iso(msg["sent_at"]),
            "sender_number": msg["sender_number"],
            "sender_name": msg["sender_name"],
            "text": msg["text"],
            "_row": i,
        }
