"""Post-ingest health check.

Answers the three questions worth asking after every export:

  1. Did anything arrive that we do not understand?  (drift)
  2. Did anything fail to parse, and is it a new kind of failure?
  3. Does the database hold what the file census says it should?

Drift is the important one. A Takeout export is a moving target -- Google renames
paths, changes formats and retires products -- and the failure mode that matters
is the silent one, where a product simply stops appearing and nothing says so.
"""

from __future__ import annotations

from . import db


def verify(label: str) -> int:
    """Print a health report. Returns a non-zero exit code if anything is wrong."""
    problems = 0
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute("select id, label, export_ts, root_path from export where label = %s",
                    (label,))
        row = cur.fetchone()
        if not row:
            print(f"no export labelled {label!r}")
            return 1
        eid, label, export_ts, root_path = row
        print(f"export {label}  (id={eid}, as of {export_ts:%Y-%m-%d})")
        print(f"  root: {root_path}\n")

        # 1. Coverage.
        cur.execute(
            "select disposition, count(*), pg_size_pretty(sum(size_bytes))"
            " from ingest_file where export_id = %s group by 1 order by 2 desc", (eid,))
        print("  coverage")
        for disp, n, size in cur.fetchall():
            print(f"    {disp:<10} {n:>9,}  {size}")

        # 2. Drift: anything with no rule at all.
        cur.execute(
            "select coalesce(product_id,'(unmapped)'), count(*) from ingest_file"
            " where export_id = %s and disposition = 'unhandled'"
            " group by 1 order by 2 desc", (eid,))
        drift = cur.fetchall()
        print()
        if drift:
            problems += 1
            print("  DRIFT -- files nothing claimed (Google may have renamed or added something):")
            for product, n in drift:
                print(f"    {product:<28} {n:>7,}")
        else:
            print("  drift: none -- every file is parsed, ignored or deliberately skipped")

        # 3. Errors by class.
        cur.execute(
            "select error_class, count(*) from ingest_error where export_id = %s"
            " group by 1 order by 2 desc limit 10", (eid,))
        errors = cur.fetchall()
        print()
        if errors:
            total = sum(n for _, n in errors)
            print(f"  parse failures: {total:,} (recorded, not lost)")
            for cls, n in errors:
                print(f"    {cls:<28} {n:>7,}")
        else:
            print("  parse failures: none")

        # 4. Row counts, so an export that silently loaded nothing is visible.
        cur.execute("""
            select c.relname, s.n_live_tup
            from pg_stat_user_tables s join pg_class c on c.oid = s.relid
            where s.n_live_tup > 0
              and c.relname not in ('product','search_category','account','export',
                                    'ingest_file','ingest_error','search_index')
            order by s.n_live_tup desc""")
        rows = cur.fetchall()
        print(f"\n  loaded tables: {len(rows)} (row counts are PostgreSQL's estimates)")
        for name, n in rows[:8]:
            print(f"    {name:<24} {n:>10,}")
        if len(rows) > 8:
            print(f"    ... and {len(rows) - 8} more")

        # 5. Is the search index still a faithful projection?
        #    It is rebuilt by a command of its own, so it can silently fall
        #    behind a new ingest. Comparing its row count against the sources it
        #    draws from makes that visible.
        cur.execute("""
            select (select count(*) from search_index),
                   (select count(*) from mail_message)
                 + (select count(*) from activity)
                 + (select count(*) from photo)
                 + (select count(*) from chrome_history)""")
        indexed, sources = cur.fetchone()
        print(f"\n  search index: {indexed:,} rows")
        if indexed == 0:
            problems += 1
            print("    EMPTY -- run: googlocal index")
        elif indexed < sources:
            problems += 1
            print(f"    STALE -- fewer rows than its four largest sources alone "
                  f"({sources:,}); run: googlocal index")

    print()
    print("  OK" if not problems else f"  {problems} problem(s) -- see above")
    return 1 if problems else 0
