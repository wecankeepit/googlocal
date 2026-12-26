"""Gmail, from the mbox export.

A mailbox of many gigabytes cannot be handed to `mailbox.mbox`, which builds an
in-memory index of every message before yielding any. Messages are instead split on
the mbox "From " separator while streaming, so memory stays flat.

Splitting mbox is notoriously error-prone because a line beginning "From " can
occur inside a body. Gmail's export uses a strict, machine-generated separator --
`From <thread-id>@xxx <asctime>` -- which is matched precisely rather than by the
naive `line.startswith("From ")` that corrupts real archives.

Bodies are parsed only for messages below a size threshold; above it the headers
are kept and the body skipped, since a multi-megabyte message is an attachment
rather than text worth indexing.
"""

from __future__ import annotations

import hashlib
import mmap
import re
from collections import defaultdict
from collections.abc import Set as AbstractSet
from datetime import datetime
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime
from pathlib import Path
from typing import Any, Iterable, Iterator

import orjson

from ..model import ParseContext, Res

#: Gmail's separator: "From 1000000000000000001@xxx Fri Jan 01 12:00:00 +0000 2016"
#: The trailing date is captured because archived chat logs, labelled "Chat", carry
#: no Date header at all, and this is the only timestamp they have.
_SEPARATOR = re.compile(
    rb"^From \S+@xxx (?P<date>\w{3} \w{3} ?\d{1,2} \d{2}:\d{2}:\d{2} "
    rb"[+-]\d{4} \d{4})\s*$")

#: Above this, keep the headers and skip the body: it is an attachment, not prose.
MAX_BODY_PARSE = 1 << 20
#: Stored body text is capped; full bodies would dwarf everything else in the DB.
MAX_BODY_CHARS = 32_000

READ_CHUNK = 8 << 20


def iter_messages(path: Path) -> Iterator[tuple[bytes, str | None]]:
    """Yield (raw message bytes, separator date) for each message, streaming."""
    buf = b""
    current: list[bytes] = []
    sep_date: str | None = None

    def _date(m) -> str | None:
        try:
            return m.group("date").decode("ascii", "replace")
        except Exception:
            return None

    with path.open("rb") as fh:
        while True:
            chunk = fh.read(READ_CHUNK)
            if not chunk:
                break
            buf += chunk
            lines = buf.split(b"\n")
            # The final element may be a partial line; hold it for the next chunk.
            buf = lines.pop()
            for line in lines:
                m = _SEPARATOR.match(line)
                if m:
                    if current:
                        yield b"\n".join(current), sep_date
                    current = []
                    sep_date = _date(m)
                else:
                    current.append(line)
    if buf:
        m = _SEPARATOR.match(buf)
        if m:
            if current:
                yield b"\n".join(current), sep_date
            current = []
            sep_date = _date(m)
        else:
            current.append(buf)
    if current:
        yield b"\n".join(current), sep_date


def _addrs(msg, header: str) -> list[dict[str, str]] | None:
    """Parse an address header, tolerating RFC-822 group syntax.

    "To: undisclosed-recipients:;" is a legal *group* address. Under
    policy.default the header object is a Group rather than an Address and
    stringifying it raises, so the whole message is lost over a header nobody
    queries. Falling back to the raw header value keeps the message.
    """
    try:
        raw = msg.get_all(header)
    except Exception:
        # Even get_all can raise under policy.default when the header is a
        # malformed group. One unusable header must not cost the message.
        return None
    if not raw:
        return None
    parts = []
    for r in raw:
        try:
            parts.append(str(r))
        except Exception:
            # Fall back to the undecoded source value for this header. If even
            # that fails the header is unusable; the message is still kept, just
            # without this address list, which is better than losing the message.
            try:
                parts.append(str(msg.get(header, failobj="")))
            except Exception:  # noqa: S112 - deliberate: skip one bad header
                continue
    try:
        pairs = getaddresses(parts)
    except Exception:
        return None
    out = [{"name": n, "email": e} for n, e in pairs if e]
    return out or None


def _body_text(msg) -> tuple[str | None, bool]:
    """Best plain-text body, and whether it was truncated."""
    try:
        part = msg.get_body(preferencelist=("plain",))
        if part is None:
            return None, False
        text = part.get_content()
    except Exception:
        return None, False
    if not isinstance(text, str):
        return None, False
    if len(text) > MAX_BODY_CHARS:
        return text[:MAX_BODY_CHARS], True
    return text or None, False


_ID_HEADER = re.compile(rb"(?im)^Message-ID:((?:.*\n[ \t]+)*.*)")
_HEADER_END = re.compile(rb"\r?\n\r?\n")
_LINE = re.compile(rb"[^\n]*")


def reused_ids(path: Path) -> frozenset[str]:
    """The Message-IDs this file has on messages that differ in date or subject.

    Some senders stamp one Message-ID on different messages. Most repeated IDs are
    not that: they are one message held twice, sent and received. Reads headers only.
    """
    if not path.stat().st_size:
        return frozenset()
    at = defaultdict(list)
    with path.open("rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as mm:
        def header(pos: int) -> tuple[bytes, str | None] | None:
            line = _LINE.match(mm, pos)
            sep = _SEPARATOR.match(line[0])
            if not sep:
                return None
            end = _HEADER_END.search(mm, line.end())
            return mm[line.end() + 1:end.start() if end else len(mm)], sep["date"].decode("ascii", "replace")

        pos = 0
        while pos >= 0:
            if (got := header(pos)) and (m := _ID_HEADER.search(got[0].replace(b"\r\n", b"\n"))):
                at[b" ".join(m[1].split())].append(pos)
            pos = mm.find(b"\nFrom ", pos) + 1 or -1
        seen = defaultdict(set)
        for places in at.values():
            if len(places) > 1:
                for r in parse_messages(header(pos) for pos in places):
                    if not isinstance(r, Exception) and r["message_id"]:
                        seen[r["message_id"]].add((r["date_epoch"], r["subject"]))
    return frozenset(i for i, versions in seen.items() if len(versions) > 1)


def parse_mbox(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    yield from parse_messages(iter_messages(path), reused_ids(path))


def parse_messages(messages: Iterable[tuple[bytes, str | None]],
                   reused: AbstractSet[str] = frozenset()) -> Iterator[Res[dict[str, Any]]]:
    parser = BytesParser(policy=policy.default)

    for i, (raw, sep_date) in enumerate(messages):
        try:
            msg = parser.parsebytes(raw)
            message_id = (msg.get("Message-ID") or "").strip() or None
            # A handful of messages genuinely lack Message-ID. Falling back to a
            # digest of the raw bytes keeps them addressable and deduplicating.
            key_source = message_id or f"__raw__{hashlib.md5(raw).hexdigest()}"

            date_epoch = None
            if msg.get("Date"):
                try:
                    date_epoch = int(parsedate_to_datetime(msg["Date"]).timestamp())
                except (TypeError, ValueError, OverflowError):
                    date_epoch = None
            if date_epoch is None and sep_date:
                # Archived chat logs have no Date header; the mbox separator's own
                # timestamp is the only one they carry.
                try:
                    date_epoch = int(
                        datetime.strptime(sep_date, "%a %b %d %H:%M:%S %z %Y").timestamp())
                except (TypeError, ValueError, OverflowError):
                    date_epoch = None

            subject = str(msg.get("Subject")) if msg.get("Subject") else None
            if message_id in reused:
                key_source = f"{message_id}\n{date_epoch}\n{subject}"

            from_list = _addrs(msg, "From") or []
            labels = (msg.get("X-Gmail-Labels") or "").strip()
            refs = (msg.get("References") or "").split()

            body, truncated = (None, False)
            if len(raw) <= MAX_BODY_PARSE:
                body, truncated = _body_text(msg)

            has_attach = any(
                p.get_filename() for p in msg.walk()) if msg.is_multipart() else False

            yield {
                "message_id_md5": hashlib.md5(key_source.encode("utf-8")).digest(),
                "message_id": message_id,
                "thread_id": (msg.get("X-GM-THRID") or "").strip() or None,
                "subject": subject,
                "from_name": from_list[0]["name"] if from_list else None,
                "from_addr": from_list[0]["email"] if from_list else None,
                "to_addrs": orjson.dumps(_addrs(msg, "To")).decode()
                            if _addrs(msg, "To") else None,
                "cc_addrs": orjson.dumps(_addrs(msg, "Cc")).decode()
                            if _addrs(msg, "Cc") else None,
                "date_epoch": date_epoch,
                "labels": orjson.dumps([l.strip() for l in labels.split(",") if l.strip()]).decode()
                          if labels else None,
                "in_reply_to": (msg.get("In-Reply-To") or "").strip() or None,
                "refs": orjson.dumps(refs).decode() if refs else None,
                "body_text": body,
                "body_truncated": truncated,
                "size_bytes": len(raw),
                "has_attachments": has_attach,
                "_row": i,
            }
        except Exception as e:
            yield e
