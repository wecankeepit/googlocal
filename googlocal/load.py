"""Upsert generation: the merge rule that makes repeat exports safe.

Loading a new export of the same account is only safe if re-ingestion is
idempotent AND non-destructive. Two distinct hazards, needing two distinct rules:

*Revisable* columns are values Google recomputes between exports -- confidences,
scores, labels. For these the newest export wins outright.

*Attrition-prone* columns are values Google SILENTLY DROPS from old records as
they age. For location, only timestamp, latitude and longitude are durable;
altitude, velocity, heading and accuracy may be gone from the next export.
For these, a bare `SET col = EXCLUDED.col` is actively destructive: a new export
of an old point carries NULL where an earlier export carried a real altitude, and
the naive upsert overwrites good data with nothing.

The rule is therefore "newest non-null wins, and a NULL never erases":

    col = case when excluded.export_ts >= t.export_ts
               then coalesce(excluded.col, t.col)
               else coalesce(t.col, excluded.col) end

Direction matters. Re-ingesting an OLD export must not overwrite newer values
either, which is why the else-branch prefers the incumbent.
"""

from __future__ import annotations

from typing import Iterable, Sequence


def upsert_sql(
    table: str,
    key: Sequence[str],
    attrition: Sequence[str] = (),
    revisable: Sequence[str] = (),
    *,
    conflict: Sequence[str] | None = None,
    returning: str | None = None,
) -> str:
    """Build an INSERT .. ON CONFLICT that merges rather than clobbers.

    `key` must contain only fields Google cannot revise. Every table carries
    `first_export_id`, `last_export_id` and `export_ts` for provenance; those are
    maintained here and must not be listed in `attrition` or `revisable`.

    `conflict` names the ON CONFLICT target when it differs from the inserted key
    columns -- needed where the unique index is over a GENERATED column, which can
    be conflicted on but never written to (chrome_history keys on a digest of the
    URL, because long URLs overflow btree's index-row limit).
    """
    # dict.fromkeys de-duplicates while preserving order: account_id is usually
    # part of the key as well as a provenance column, and naming it twice in the
    # INSERT column list is a syntax error.
    cols = list(dict.fromkeys(
        list(key) + list(attrition) + list(revisable)
        + ["account_id", "first_export_id", "last_export_id", "export_ts"]
    ))
    placeholders = ", ".join(f"%({c})s" for c in cols)
    newer = f"excluded.export_ts >= {table}.export_ts"

    sets = [
        # A NULL from a newer export must never erase a value an older one carried.
        f"{c} = case when {newer} then coalesce(excluded.{c}, {table}.{c})"
        f" else coalesce({table}.{c}, excluded.{c}) end"
        for c in attrition
    ] + [
        # Google recomputes these; take the newest unconditionally.
        f"{c} = case when {newer} then excluded.{c} else {table}.{c} end"
        for c in revisable
    ] + [
        (f"first_export_id = case when excluded.export_ts < {table}.export_ts"
         f" then excluded.first_export_id else {table}.first_export_id end"),
        (f"last_export_id = case when {newer}"
         f" then excluded.last_export_id else {table}.last_export_id end"),
        f"export_ts = greatest(excluded.export_ts, {table}.export_ts)",
    ]

    sql = (
        f"insert into {table} ({', '.join(cols)}) values ({placeholders})\n"
        f"on conflict ({', '.join(conflict or key)}) do update set\n  "
        + ",\n  ".join(sets)
    )
    if returning:
        sql += f"\nreturning {returning}"
    return sql


def chunked(it: Iterable, size: int):
    """Yield lists of at most `size` items."""
    buf = []
    for x in it:
        buf.append(x)
        if len(buf) >= size:
            yield buf
            buf = []
    if buf:
        yield buf
