#!/usr/bin/env python3
"""Write web/records.json, everything the example site shows, from a loaded sample.

    python web/make_records.py

Load the sample first (see the README). A web page has no secrets: whoever opens it can
read every record in it. So this stops unless every account in the database is an
example.com address, and it is meant for the invented sample only.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from googlocal import db
from googlocal.config import ZONE
from googlocal.timeline import STREAMS, _wall

OUT = Path(__file__).with_name("records.json")
#: The sample's other links lead to made-up pages, or to the mailbox of whoever clicks.
LINKS = "https://www.google.com/"


def main() -> int:
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute("select email from account")
        accounts = [email for (email,) in cur.fetchall()]
        if not accounts or not all(a.endswith("@example.com") for a in accounts):
            print("this database does not hold the invented sample alone; nothing was written", file=sys.stderr)
            return 1
        streams, rows = [], []
        for s in STREAMS:
            cur.execute(f"select {_wall(s.when)} as t, {s.title}, {s.text}, {s.link} from {s.table}"
                        f" where {s.where} and ({s.when}) is not null order by t, 2, 3")
            found = cur.fetchall()
            if not found:
                continue
            streams.append({"id": s.id, "kind": s.kind, "one": s.one, "allDay": s.all_day, "heavy": s.heavy})
            for t, title, text, link in found:
                row = [len(streams) - 1, t, (title or "").strip() or s.one, (text or "").strip()]
                rows.append([*row, link] if link and link.startswith(LINKS) else row)
    lines = ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows)
    OUT.write_text(f'{{"zone":{json.dumps(ZONE)},\n"streams":{json.dumps(streams)},\n'
                   f'"records":[\n{lines}\n]}}\n', encoding="utf-8")
    print(f"{len(rows)} records in {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
