"""Search the full-text index that `googlocal index` builds."""

from __future__ import annotations

import json
from datetime import date, timedelta

# The hits are found and ordered first: cutting a snippet reads the whole text again,
# so it is done only for the rows that are shown.
_QUERY = """
with hit as (
  select s.type, s.key, a.email as account, s.at, s.title, s.body,
         ts_rank(s.fts, q.query) as rank, q.query
  from search_index s
  join account a on a.id = s.account_id
  cross join websearch_to_tsquery('english', %(words)s) as q(query)
  where s.fts @@ q.query
    and (%(kind)s::text is null or s.type = %(kind)s)
    and (%(account)s::text is null or lower(a.email) = lower(%(account)s))
    and (%(since)s::date is null or s.at >= %(since)s)
    and (%(before)s::date is null or s.at < %(before)s)
  order by {order}, s.type, s.key
  limit %(limit)s
)
select type, key, account, at, title,
       ts_headline('english', coalesce(body, ''), query,
                   'StartSel="", StopSel="", MaxWords=30, MinWords=12, MaxFragments=1')
from hit order by {order}, type, key
"""


def find(conn, words: str, *, kind: str | None = None, account: str | None = None,
         since: str | None = None, until: str | None = None, limit: int = 20,
         newest: bool = False) -> list[dict]:
    """The best matches first, or the newest. Dates are days, `until` included.

    Raises ValueError for a date that is not YYYY-MM-DD."""
    order = "at desc nulls last" if newest else "rank desc, at desc nulls last"
    with conn.cursor() as cur:
        cur.execute(_QUERY.format(order=order), {
            "words": words, "kind": kind, "account": account, "limit": limit,
            "since": date.fromisoformat(since) if since else None,
            "before": date.fromisoformat(until) + timedelta(days=1) if until else None})
        return [{"type": t, "key": k, "account": acc, "at": at.isoformat() if at else None,
                 "title": title, "snippet": " ".join(snippet.split())}
                for t, k, acc, at, title, snippet in cur.fetchall()]


def show(hits: list[dict], as_json: bool = False) -> None:
    if as_json:
        for h in hits:
            print(json.dumps(h, ensure_ascii=False))
        return
    if not hits:
        print("nothing found")
    for h in hits:
        print(f"{(h['at'] or '')[:10]:10}  {h['type']:11}  {h['title'] or '(no title)'}")
        if h["snippet"]:
            print(f"{'':25}{h['snippet']}")
