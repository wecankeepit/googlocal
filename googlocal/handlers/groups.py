"""Google Groups: the posts in `topics.mbox`.

The mbox uses the same separator Gmail does, so `mail.iter_messages` streams it and
nothing here re-implements that.

These rows go to `group_message` and NOT to `mail_message`: they are posts to a
group, mostly other people's, and not the account's own mail.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from email import policy
from email.parser import BytesParser
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Iterator

from ..model import ParseContext, Res
from .mail import _addrs, _body_text, iter_messages

#: Mail skips the body of any message over 1 MB. Group posts often carry large
#: attachments beside a few kilobytes of text, so the limit is higher here, and only
#: here.
MAX_BODY_PARSE = 64 * 1024 * 1024

#: `Groups/googlegroups.com/owned groups/<group address>/<file>`
#:
#: Matches the ADDRESS DIRECTORY, not a particular filename: the group's identity is
#: the directory, and every file under it belongs to that group.
_GROUP_FROM_PATH = re.compile(r"/([^/]+@[^/]+)/[^/]+$")


def _group_email(relpath: str) -> str | None:
    m = _GROUP_FROM_PATH.search("/" + relpath.replace("\\", "/"))
    return m.group(1) if m else None


def parse_group_mbox(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    group = _group_email(ctx.relpath)
    if not group:
        yield ValueError(
            f"cannot tell which group {ctx.relpath!r} belongs to; the address is "
            "part of the key and guessing it would merge two groups' threads")
        return

    parser = BytesParser(policy=policy.default)

    for i, (raw, sep_date) in enumerate(iter_messages(path)):
        try:
            msg = parser.parsebytes(raw)
            message_id = (msg.get("Message-ID") or "").strip() or None
            key_source = message_id or f"__raw__{hashlib.md5(raw).hexdigest()}"

            date_epoch = None
            if msg.get("Date"):
                try:
                    date_epoch = int(parsedate_to_datetime(msg["Date"]).timestamp())
                except (TypeError, ValueError, OverflowError):
                    date_epoch = None
            if date_epoch is None and sep_date:
                try:
                    date_epoch = int(
                        datetime.strptime(sep_date, "%a %b %d %H:%M:%S %z %Y").timestamp())
                except (TypeError, ValueError, OverflowError):
                    date_epoch = None

            from_list = _addrs(msg, "From") or []
            body, truncated = (None, False)
            if len(raw) <= MAX_BODY_PARSE:
                body, truncated = _body_text(msg)

            names = [p.get_filename() for p in msg.walk()
                     if p.get_filename()] if msg.is_multipart() else []

            yield {
                "group_email": group,
                "message_id_md5": hashlib.md5(key_source.encode("utf-8")).digest(),
                "message_id": message_id,
                "subject": (str(msg.get("Subject")) if msg.get("Subject") else None),
                "from_name": from_list[0]["name"] if from_list else None,
                "from_addr": from_list[0]["email"] if from_list else None,
                "to_addrs": _addrs(msg, "To"),
                "date_epoch": date_epoch,
                "in_reply_to": (msg.get("In-Reply-To") or "").strip() or None,
                "refs": (msg.get("References") or "").split() or None,
                "body_text": body,
                "body_truncated": truncated,
                "size_bytes": len(raw),
                "has_attachments": bool(names),
                # Names only. The bytes stay in the archive; this is so a post
                # with a file attached is distinguishable from one without by more
                # than a boolean.
                "attachment_names": names or None,
                "_row": i,
            }
        except Exception as e:
            yield e


def parse_members(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    """`members.csv`: the people in a group the account owns.

    A separate handler from the generic CSV lander, and a separate table, because
    `groups` is not one thing: this file and `topics.mbox` are other people, while
    the `user data/` CSVs are the account's own searches and favorites.
    """
    import csv

    group = _group_email(ctx.relpath)
    if not group:
        yield ValueError(
            f"cannot tell which group {ctx.relpath!r} belongs to; the address is "
            "part of the key and guessing it would merge two groups' rosters")
        return

    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except Exception as e:
        yield e
        return

    for i, row in enumerate(csv.DictReader(text.splitlines())):
        try:
            email = (row.get("email") or "").strip()
            if not email:
                # A member with no address cannot be keyed and cannot be merged
                # across exports; recorded as an error rather than dropped.
                raise ValueError(f"member row {i} has no email")
            yield {
                "group_email": group,
                "member_email": email.lower(),
                "display_name": (row.get("displayName") or "").strip() or None,
                "role": (row.get("role") or "").strip() or None,
                "delivery_setting": (row.get("emailDeliverySetting") or "").strip() or None,
                "updated_at": (row.get("updatedTimestamp") or "").strip() or None,
                "_row": i,
            }
        except Exception as e:
            yield e
