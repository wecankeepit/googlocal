"""The merge rule, as the SQL that carries it out."""
from googlocal.load import upsert_sql


def test_key_columns_are_not_duplicated():
    sql = upsert_sql("location", ["account_id", "ts_epoch"], ["accuracy"])
    cols = sql.split("(", 1)[1].split(")", 1)[0]
    assert cols.split(", ").count("account_id") == 1


def test_attrition_columns_use_coalesce_in_both_directions():
    sql = upsert_sql("location", ["account_id"], ["altitude"])
    # Newer export: prefer the incoming value, but fall back rather than erase.
    assert "coalesce(excluded.altitude, location.altitude)" in sql
    # Older export: prefer the incumbent.
    assert "coalesce(location.altitude, excluded.altitude)" in sql


def test_revisable_columns_do_not_coalesce():
    sql = upsert_sql("place_visit", ["account_id"], (), ["visit_confidence"])
    assert "excluded.visit_confidence else place_visit.visit_confidence" in sql
    assert "coalesce(excluded.visit_confidence" not in sql


def test_export_ts_is_monotonic():
    sql = upsert_sql("location", ["account_id"], ["accuracy"])
    assert "export_ts = greatest(excluded.export_ts, location.export_ts)" in sql
