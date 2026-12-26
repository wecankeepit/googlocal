"""Chrome: browser history, the open tabs, and saved form data.

`BrowserHistory.json` was renamed to `History.json`; both spellings are registered.

ONE FILE, TWO TABLES. `History.json` carries `Browser History` and `Session`
(what was open when the archive was made, not a second history). `parse_history`
yields both, tagged with `_table`. It cannot be two rules: the registry takes the
FIRST match, so a second Rule on the same pattern would never run.

FOUR TIME ENCODINGS, AND NOTHING IN ANY FILE SAYS WHICH. This is the trap in this
product, and every one of them parses cleanly at the wrong scale:

    Browser History  time_usec                            microseconds since 1970
    Autofill         usage_timestamp                      microseconds since 1601
    Autofill Profile use_date                             SECONDS since 1970
    Session          timestamp_msec, last_active_...      MILLISECONDS since 1970

Read the autofill stamps as Unix microseconds and they land centuries ahead:
plausible-looking output from a parse that did not fail.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterator

import ijson
import orjson

from ..model import ParseContext, Res


def parse_history(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    with path.open("rb") as fh:
        for i, rec in enumerate(ijson.items(fh, "Browser History.item",
                                            use_float=True)):
            try:
                usec = rec.get("time_usec")
                url = rec.get("url")
                if usec is None or not url:
                    raise ValueError(f"missing time_usec/url (row {i})")
                yield {
                    "_table": "chrome_history",
                    "ts_epoch": int(usec) // 1_000_000,
                    "url": url,
                    "title": rec.get("title"),
                    "page_transition": rec.get("page_transition"),
                    "client_id": rec.get("client_id"),
                    "favicon_url": rec.get("favicon_url"),
                    "_row": i,
                }
            except Exception as e:
                yield e

    # The same file also carries `Session` -- the tabs that were open. Yielded
    # from here rather than from a rule of its own: the registry takes the FIRST
    # matching rule, so a second Rule on History.json would be dead code.
    yield from _session_rows(path, ctx)


#: Seconds between 1601-01-01 and the Unix epoch. Chrome's autofill timestamps
#: are microseconds since 1601 -- the Windows/WebKit epoch -- NOT since 1970.
WEBKIT_EPOCH_OFFSET_S = 11_644_473_600


def _webkit_usec(v: Any) -> datetime | None:
    """Microseconds since 1601 -> an aware datetime. None for anything unusable.

    Returns a datetime rather than an epoch number because the column is
    `timestamptz`: psycopg adapts a datetime natively, and handing the loader a
    float means the database sees a bigint and refuses it.
    """
    try:
        secs = (float(v) / 1_000_000.0) - WEBKIT_EPOCH_OFFSET_S
    except (TypeError, ValueError):
        return None
    try:
        return datetime.fromtimestamp(secs, tz=UTC)
    except (OverflowError, OSError, ValueError):
        return None


def _one(v: Any) -> Any:
    """Chrome writes some profile fields as a one-element list and others bare.

    `name_first` is a list, `address_home_city` is a string, and which is which
    is not documented and has changed between Chrome versions. Taking element
    zero of a list and the value otherwise survives both spellings; the whole
    record is kept in `raw` regardless, so nothing rests on this being right.
    """
    if isinstance(v, list):
        return v[0] if v else None
    return v or None


def parse_autofill(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    """`Addresses and more.json`: saved form values, and the address profile.

    Two tables from one file, routed by `_table`. Three sections exist in the
    document; `Contact Info` is often empty and is read anyway.
    """
    try:
        doc = orjson.loads(path.read_bytes())
    except Exception as e:
        yield e
        return

    for i, rec in enumerate(doc.get("Autofill") or []):
        try:
            name, value = rec.get("name"), rec.get("value")
            if not name or value in (None, ""):
                continue
            stamps = [s for s in (rec.get("usage_timestamp") or []) if s]
            yield {
                "_table": "chrome_autofill_entry",
                "field_name": name,
                "value": value,
                "first_used_at": _webkit_usec(min(stamps)) if stamps else None,
                "last_used_at": _webkit_usec(max(stamps)) if stamps else None,
                "use_count": len(stamps) or None,
                "_row": i,
            }
        except Exception as e:
            yield e

    # `Contact Info` carries the same shape as `Autofill Profile` when populated.
    profiles = (doc.get("Autofill Profile") or []) + (doc.get("Contact Info") or [])
    for i, rec in enumerate(profiles):
        try:
            guid = rec.get("guid")
            if not guid:
                raise ValueError(f"autofill profile {i} has no guid")
            yield {
                "_table": "chrome_autofill_profile",
                "guid": guid,
                "name_full": _one(rec.get("name_full")),
                "name_first": _one(rec.get("name_first")),
                "name_middle": _one(rec.get("name_middle")),
                "name_last": _one(rec.get("name_last")),
                "email_address": _one(rec.get("email_address")),
                "phone_number": _one(rec.get("phone_home_whole_number")),
                "company_name": _one(rec.get("company_name")),
                "street_address": _one(rec.get("address_home_street_address")),
                "address_line1": _one(rec.get("address_home_line1")),
                "address_line2": _one(rec.get("address_home_line2")),
                "apartment": _one(rec.get("address_home_apt")),
                "floor": _one(rec.get("address_home_floor")),
                "city": _one(rec.get("address_home_city")),
                "state": _one(rec.get("address_home_state")),
                "zip": _one(rec.get("address_home_zip")),
                "country": _one(rec.get("address_home_country")),
                "language_code": _one(rec.get("address_home_language_code")),
                "use_count": rec.get("use_count"),
                "use_date": rec.get("use_date"),
                "raw": rec,
                "_row": i,
            }
        except Exception as e:
            yield e


def _ms(v) -> datetime | None:
    """Unix MILLISECONDS here: see the module's list of encodings."""
    try:
        return datetime.fromtimestamp(float(v) / 1000.0, tz=UTC)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _session_rows(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    """`History.json`'s Session block: the tabs that were open.

    Rows are tagged with `_table`, the way tasks.parse_tasks feeds two tables from
    one file.
    """
    try:
        doc = orjson.loads(path.read_bytes())
    except Exception as e:
        yield e
        return

    n = 0
    for entry in doc.get("Session") or []:
        tab = entry.get("tab")
        if not tab:
            # A window header, not a tab. Skipped deliberately: it carries the
            # window layout and no browsing.
            continue
        current = tab.get("current_navigation_index")
        for i, nav in enumerate(tab.get("navigation") or []):
            n += 1
            try:
                uid = nav.get("unique_id")
                tab_id = tab.get("tab_id")
                if uid is None or tab_id is None:
                    raise ValueError(
                        f"navigation {n} has no unique_id/tab_id; both are the key "
                        "and `global_id` is zero on some rows so it cannot stand in")
                yield {
                    "tab_id": tab_id,
                    "unique_id": uid,
                    "session_tag": entry.get("session_tag"),
                    "window_id": tab.get("window_id"),
                    "tab_visual_index": tab.get("tab_visual_index"),
                    "pinned": tab.get("pinned"),
                    "browser_type": tab.get("browser_type"),
                    "is_current": (i == current) if current is not None else None,
                    "tab_last_active": _ms(tab.get("last_active_time_unix_epoch_millis")),
                    "virtual_url": nav.get("virtual_url"),
                    "title": nav.get("title"),
                    "referrer": nav.get("referrer") or None,
                    "favicon_url": nav.get("favicon_url") or None,
                    "page_transition": nav.get("page_transition"),
                    # Records THAT the page had a password field. Never a
                    # password, never whether one was typed.
                    "password_state": nav.get("password_state"),
                    "http_status_code": nav.get("http_status_code"),
                    "from_address_bar": nav.get("navigation_from_address_bar"),
                    "forward_back": nav.get("navigation_forward_back"),
                    "home_page": nav.get("navigation_home_page"),
                    "navigated_at": _ms(nav.get("timestamp_msec")),
                    "_table": "chrome_session_navigation",
                    "_row": n - 1,
                }
            except Exception as e:
                yield e
