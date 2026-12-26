"""googlocal command line."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import db
from .ingest import ingest_export
from .photos_ingest import MIN_PAIRING, harvest
from .scan import _ADDRESS, add_account, scan
from .semantic_ingest import ingest_semantic
from .structure import find_roots
from .verify import verify

#: The SQL files: beside the package in a checkout, inside it once installed.
SQL = next(p for p in (Path(__file__).resolve().parents[1] / "db", Path(__file__).resolve().parent / "sql")
           if (p / "schema.sql").is_file())


def _run_sql(name: str) -> None:
    # A script of several statements goes as one, so it must hold no parameters.
    with db.connect(autocommit=True) as conn:
        conn.execute((SQL / name).read_text(encoding="utf-8"))


def _cmd_init(_args) -> int:
    with db.connect() as conn:
        if conn.execute("select to_regclass('public.account')").fetchone()[0]:
            print("already set up: nothing was changed")
            return 0
    _run_sql("schema.sql")
    print("tables created")
    return 0


def _cmd_index(_args) -> int:
    _run_sql("search_index.sql")
    with db.connect() as conn:
        n = conn.execute("select count(*) from search_index").fetchone()[0]
    print(f"{n:,} records in the search index")
    return 0


def _cmd_roots(args) -> int:
    roots = find_roots(Path(args.path))
    if not roots:
        print("no Takeout root found", file=sys.stderr)
        return 1
    for r in roots:
        print(f"{r.n_products:4d} products  {r.path}")
    return 0


def _cmd_accounts(args) -> int:
    with db.connect() as conn:
        if args.action == "add":
            try:
                account_id, created = add_account(conn, args.email)
            except ValueError as exc:
                print(exc, file=sys.stderr)
                return 2
            print(f"{'added' if created else 'already present'}: account {account_id} "
                  f"{args.email}")
            return 0
        with conn.cursor() as cur:
            cur.execute("select id, email, created_at from account order by id")
            for r in cur.fetchall():
                print(f"{r[0]:4d}  {r[1]}  (since {r[2]:%Y-%m-%d})")
    return 0


def _cmd_scan(args) -> int:
    # First, before the tree is walked or the database opened.
    if not _ADDRESS.match(args.account or ""):
        print(f"refused: --account must be the account's email address, not "
              f"{args.account!r}. See `googlocal accounts`.", file=sys.stderr)
        return 2
    start = Path(args.path)
    if args.source == "device":
        # A device export is not a Takeout tree: a directory holding the file
        # the phone wrote. Nothing to search for; the product is stated.
        if not (args.product and args.device) or not start.is_dir():
            print("refused: --source device needs a directory, --product and "
                  "--device", file=sys.stderr)
            return 2
        root = start
        print(f"root:   {root}  (device export: {args.device}, product {args.product})")
    else:
        roots = find_roots(start)
        if not roots:
            print(f"no Takeout root found under {start}", file=sys.stderr)
            return 1
        root = roots[0].path
        print(f"root:   {root}")
        print(f"export: {args.label}  ({roots[0].n_products} products detected)")
    skip = frozenset(args.skip or ())
    if skip:
        print(f"skip:   {', '.join(sorted(skip))}")
    try:
        export_id, n = scan(
            root, account_email=args.account, label=args.label, source=args.source,
            export_ts=args.export_ts, skip=skip,
            force_product=args.product if args.source == "device" else None,
            device_name=args.device,
        )
    except ValueError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    print(f"\nexport_id={export_id}  files={n:,}")
    return 0


def _cmd_extract(args) -> int:
    from .extract import extract
    parts = [Path(p) for p in args.parts]
    missing = [p for p in parts if not p.is_file()]
    if missing:
        print("not a file: " + ", ".join(map(str, missing)), file=sys.stderr)
        return 3
    dest = Path(args.to) / "Takeout"
    rep = extract(parts, dest)
    print(f"into {dest}")
    for k in ("members", "files", "index_files", "written", "repeats", "already_there", "bare"):
        print(f"  {k:14s} {rep[k]}")
    print(f"  collisions     {len(rep['collisions'])}")
    print(f"  renamed        {len(rep['renamed'])}  (code points some file systems refuse)")
    for rel, stored in rep["renamed"][:20]:
        print(f"    {rel!r}\n      -> {stored}")
    for rel, dup in rep["collisions"]:
        print(f"    {rel}\n      -> {dup}")
    if rep["refused"]:
        print(f"  REFUSED        {rep['refused']}", file=sys.stderr)
        return 3
    return 0


def _cmd_ingest(args) -> int:
    stats = ingest_export(args.label, limit_product=args.product,
                          reprocess=args.reprocess)
    print(f"\nfiles={stats['files']}  rows_ok={stats['rows_ok']:,}  "
          f"rows_err={stats['rows_err']:,}  ignored={stats['ignored']}  "
          f"unhandled={stats['unhandled']}")
    return 0


def _cmd_photos(args) -> int:
    stats = harvest(args.label,
                    sidecar_root=Path(args.sidecar_root) if args.sidecar_root else None)
    print("\n" + "  ".join(f"{k}={v:,}" for k, v in sorted(stats.items())))
    paired = stats.get("paired_media", 0)
    media = paired + stats.get("unpaired_media", 0)
    if media and paired / media < MIN_PAIRING:
        print(f"warning: only {paired / media:.0%} of photo files have a sidecar. Google may "
              "name them in a way handlers/photos.py does not know.", file=sys.stderr)
    return 0


def _cmd_semantic(args) -> int:
    stats = ingest_semantic(args.label)
    print("\n" + "  ".join(f"{k}={v:,}" for k, v in stats.items()))
    return 0


def _cmd_verify(args) -> int:
    return verify(args.label)


def _cmd_coverage(args) -> int:
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """select p.display_name, c.product_id, c.disposition, c.files, c.bytes
               from coverage c
               left join product p on p.data_id = c.product_id
               where c.export_label = %s
               order by c.bytes desc nulls last""",
            (args.label,),
        )
        rows = cur.fetchall()
    if not rows:
        print(f"no coverage rows for export {args.label!r}", file=sys.stderr)
        return 1

    print(f"{'product':38} {'disposition':12} {'files':>9} {'size':>10}")
    print("-" * 72)
    tot_f = tot_b = 0
    for name, pid, disp, files, nbytes in rows:
        label = name or (pid if pid != "(unmapped)" else "(UNMAPPED)")
        print(f"{label[:38]:38} {disp:12} {files:>9,} {_human(nbytes):>10}")
        tot_f += files
        tot_b += nbytes or 0
    print("-" * 72)
    print(f"{'TOTAL':38} {'':12} {tot_f:>9,} {_human(tot_b):>10}")
    return 0


def _cmd_search(args) -> int:
    from .search import find, show
    try:
        with db.connect() as conn:
            hits = find(conn, " ".join(args.words), kind=args.type, account=args.account,
                        since=args.since, until=args.until, limit=args.limit,
                        newest=args.newest)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    show(hits, args.json)
    return 0 if hits else 1


def _cmd_timeline(args) -> int:
    from .timeline_server import serve
    return serve(args.port)


def _human(n: int | None) -> str:
    if not n:
        return "0"
    for unit in ("B", "K", "M", "G", "T"):
        if n < 1024 or unit == "T":
            return f"{n:.0f}{unit}" if unit == "B" else f"{n:.1f}{unit}"
        n /= 1024
    return str(n)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="googlocal")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="create the tables in an empty database")
    p.set_defaults(func=_cmd_init)

    p = sub.add_parser("roots", help="locate Takeout roots under a path")
    p.add_argument("path")
    p.set_defaults(func=_cmd_roots)

    p = sub.add_parser("accounts", help="list accounts, or add one -- the only way to")
    p.add_argument("action", choices=["list", "add"], nargs="?", default="list")
    p.add_argument("email", nargs="?")
    p.set_defaults(func=_cmd_accounts)

    p = sub.add_parser("extract",
                       help="extract an export's downloaded parts into <to>/Takeout, keeping "
                            "every version of a name Takeout truncated; re-run over an "
                            "existing tree, it adds only what is missing")
    p.add_argument("parts", nargs="+", metavar="PART", help="a .zip, .tgz or .mbox")
    p.add_argument("--to", required=True, help="the export's own folder")
    p.set_defaults(func=_cmd_extract)

    p = sub.add_parser("scan", help="record every file's disposition into ingest_file")
    p.add_argument("path")
    p.add_argument("--account", required=True,
                   help="the account's EMAIL ADDRESS (not its id). Must already exist: "
                        "see `googlocal accounts`.")
    p.add_argument("--label", required=True, help="a name for this export")
    p.add_argument("--source", default="historical",
                   choices=["historical", "scheduled", "manual", "device"])
    p.add_argument("--product", help="with --source device: the product the file is "
                                     "(e.g. location_history)")
    p.add_argument("--device", help="with --source device: the phone it came from")
    p.add_argument("--export-ts",
                   help="the export's 'as of' instant, which drives merge "
                        "precedence. Defaults to the newest file mtime in the tree.")
    p.add_argument("--skip", nargs="*", help="product data_ids to count but not descend")
    p.set_defaults(func=_cmd_scan)

    p = sub.add_parser("ingest", help="run handlers over a scanned export")
    p.add_argument("--label", required=True)
    p.add_argument("--product", help="limit to one product data_id")
    p.add_argument("--reprocess", action="store_true",
                   help="also re-ingest files already marked parsed (safe -- "
                        "ingestion is idempotent -- but re-reads everything). "
                        "DOES NOT un-ignore a file: after changing a rule you "
                        "must re-scan, because `ignored` is decided by scan and "
                        "never revisited here.")
    p.set_defaults(func=_cmd_ingest)

    p = sub.add_parser("photos", help="load Google Photos metadata from sidecars")
    p.add_argument("--label", required=True)
    p.add_argument("--sidecar-root",
                   help="read sidecars from here instead of the export root "
                        "(e.g. a copy on a faster disk)")
    p.set_defaults(func=_cmd_photos)

    p = sub.add_parser("semantic", help="load Semantic Location History")
    p.add_argument("--label", required=True)
    p.set_defaults(func=_cmd_semantic)

    p = sub.add_parser("index", help="rebuild the search index")
    p.set_defaults(func=_cmd_index)

    p = sub.add_parser("verify", help="post-ingest health check: drift, errors, counts")
    p.add_argument("--label", required=True)
    p.set_defaults(func=_cmd_verify)

    p = sub.add_parser("coverage", help="per-product coverage report")
    p.add_argument("--label", required=True)
    p.set_defaults(func=_cmd_coverage)

    p = sub.add_parser("search", help="search everything in the index")
    p.add_argument("words", nargs="+",
                   help='words to find; "a phrase", or, and -word work as on the web')
    p.add_argument("--type", help="one kind of record, such as mail, note or photo")
    p.add_argument("--account", help="one account's email address")
    p.add_argument("--since", metavar="YYYY-MM-DD")
    p.add_argument("--until", metavar="YYYY-MM-DD", help="up to and including this day")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--newest", action="store_true", help="newest first, not best first")
    p.add_argument("--json", action="store_true", help="one JSON object per line")
    p.set_defaults(func=_cmd_search)

    p = sub.add_parser("timeline", help="show the archive as a timeline in the browser, "
                                        "on this computer only")
    p.add_argument("--port", type=int, default=8620)
    p.set_defaults(func=_cmd_timeline)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
