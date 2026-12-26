"""Every Target must agree with the table it writes to: a column that is missing, or
GENERATED and so not writable, fails on the first row."""
import pytest

from googlocal import targets as T

ALL = {name: t for name, t in vars(T).items() if isinstance(t, T.Target)}
PROVENANCE = {"account_id", "first_export_id", "last_export_id", "export_ts"}


@pytest.fixture
def columns(conn):
    out = {}
    for table, column, generated in conn.execute("""select table_name, column_name, is_generated
                                from information_schema.columns where table_schema = 'public'"""):
        out.setdefault(table, {})[column] = generated != "NEVER"
    return out


@pytest.mark.parametrize("name", ALL)
def test_target_columns_exist_and_are_writable(name, columns):
    target, table = ALL[name], columns.get(ALL[name].table)
    assert table is not None, f"{target.table} does not exist"
    written = {*target.key, *target.attrition, *target.revisable, *PROVENANCE}
    assert not written - set(table), "declared but not in the table"
    assert not {c for c in written if table[c]}, "generated: name it in conflict= instead"
    assert set(target.conflict or ()) <= set(table)


@pytest.mark.parametrize("name", ALL)
def test_no_column_is_both_attrition_and_revisable(name):
    assert not set(ALL[name].attrition) & set(ALL[name].revisable)
