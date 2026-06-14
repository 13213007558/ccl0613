from litecli.packages.completion_engine import suggest_type
from litecli.packages.special.utils import check_if_sqlitedotcommand, format_uptime

from .test_completion_engine import sorted_dicts
from .utils import assert_result_equal, dbtest, run


def test_import_first_argument():
    test_cases: list[tuple[str, int]] = [
        # text, expecting_arg_idx
        (".import ", 1),
        (".import ./da", 1),
        (".import ./data.csv ", 2),
        (".import ./data.csv t", 2),
        (".import ./data.csv `t", 2),
        ('.import ./data.csv "t', 2),
    ]
    for text, expecting_arg_idx in test_cases:
        suggestions = suggest_type(text, text)
        if expecting_arg_idx == 1:
            assert suggestions == [{"type": "file_name"}]
        else:
            assert suggestions == [{"type": "table", "schema": []}]


def test_u_suggests_databases():
    suggestions = suggest_type("\\u ", "\\u ")
    assert sorted_dicts(suggestions) == sorted_dicts([{"type": "database"}])


def test_describe_table():
    suggestions = suggest_type("\\dt", "\\dt ")
    assert sorted_dicts(suggestions) == sorted_dicts(
        [
            {"type": "table", "schema": []},
            {"type": "view", "schema": []},
            {"type": "schema"},
        ]
    )


def test_list_or_show_create_tables():
    suggestions = suggest_type("\\dt+", "\\dt+ ")
    assert sorted_dicts(suggestions) == sorted_dicts(
        [
            {"type": "table", "schema": []},
            {"type": "view", "schema": []},
            {"type": "schema"},
        ]
    )


def test_format_uptime():
    for seconds, human_readable_text in [
        ("59", "59 sec"),
        ("120", "2 min 0 sec"),
        ("54890", "15 hours 14 min 50 sec"),
        ("598244", "6 days 22 hours 10 min 44 sec"),
        ("522600", "6 days 1 hour 10 min 0 sec"),
    ]:
        assert human_readable_text == format_uptime(seconds)


def test_indexes():
    suggestions = suggest_type(".indexes", ".indexes ")
    assert sorted_dicts(suggestions) == sorted_dicts(
        [
            {"type": "table", "schema": []},
            {"type": "view", "schema": []},
            {"type": "schema"},
        ]
    )


def test_check_if_sqlitedotcommand():
    test_cases = [
        [".tables", True],
        [".BiNarY", True],
        ["binary", False],
        [234, False],
        [".changes   test! test", True],
        ["NotDotcommand", False],
    ]
    for command, expected_result in test_cases:
        assert check_if_sqlitedotcommand(command) == expected_result


def test_check_if_sqlitedotcommand_case_insensitive():
    """Dot command detection must be case-insensitive for all known commands."""
    for cmd in [".backup", ".BACKUP", ".Backup", ".BaCkUp"]:
        assert check_if_sqlitedotcommand(cmd) is True
    for cmd in [".help", ".HELP", ".Help"]:
        assert check_if_sqlitedotcommand(cmd) is True
    for cmd in [".dump", ".DUMP", ".Dump"]:
        assert check_if_sqlitedotcommand(cmd) is True


def test_check_if_sqlitedotcommand_with_args():
    """Dot commands with arguments must still be detected."""
    assert check_if_sqlitedotcommand(".backup mydb.db") is True
    assert check_if_sqlitedotcommand(".BACKUP /tmp/test.db") is True
    assert check_if_sqlitedotcommand(".help tables") is True
    assert check_if_sqlitedotcommand(".dump --data-only") is True
    assert check_if_sqlitedotcommand(".separator , mytable") is True
    # Not a dot command even with args
    assert check_if_sqlitedotcommand("backup mydb.db") is False
    assert check_if_sqlitedotcommand(".unknowncmd arg") is False


def test_check_if_sqlitedotcommand_non_string():
    """Non-string inputs must return False."""
    assert check_if_sqlitedotcommand(None) is False
    assert check_if_sqlitedotcommand(42) is False
    assert check_if_sqlitedotcommand([]) is False
    assert check_if_sqlitedotcommand({}) is False


@dbtest
def test_unimplemented_dot_command_yields_not_implemented(executor):
    """Unimplemented SQLite dot commands should yield a 'not implemented' title."""
    results = run(executor, ".backup")
    assert len(results) == 1
    assert results[0]["title"].startswith("dot command not implemented")
    assert ".backup" in results[0]["title"]


@dbtest
def test_unimplemented_dot_command_uppercase(executor):
    """Uppercase unimplemented dot commands should also yield 'not implemented'."""
    results = run(executor, ".BACKUP")
    assert len(results) == 1
    assert results[0]["title"].startswith("dot command not implemented")
    assert ".BACKUP" in results[0]["title"]


@dbtest
def test_unimplemented_dot_command_with_args(executor):
    """Unimplemented dot commands with arguments should yield 'not implemented'."""
    results = run(executor, ".backup /tmp/test.db")
    assert len(results) == 1
    assert results[0]["title"].startswith("dot command not implemented")
    assert ".backup" in results[0]["title"]


@dbtest
def test_unimplemented_dot_command_mixed_case_with_args(executor):
    """Mixed case dot commands with args should yield 'not implemented'."""
    results = run(executor, ".Backup /tmp/test.db")
    assert len(results) == 1
    assert results[0]["title"].startswith("dot command not implemented")
    assert ".Backup" in results[0]["title"]


@dbtest
def test_implemented_dot_command_tables_uppercase(executor):
    """Implemented dot commands should work regardless of case."""
    run(executor, "create table test_tbl(a text)")
    # .TABLES should work the same as .tables
    results = run(executor, ".TABLES")
    assert_result_equal(results, headers=["name"], rows=[("test_tbl",)], status="")


@dbtest
def test_implemented_dot_command_schema_uppercase(executor):
    """Implemented .schema should work with uppercase."""
    run(executor, "create table test_tbl(a text)")
    results = run(executor, ".SCHEMA")
    # Should return schema results, not 'not implemented'
    for r in results:
        assert not (isinstance(r["title"], str) and r["title"].startswith("dot command not implemented"))


@dbtest
def test_implemented_dot_command_indexes_mixed_case(executor):
    """Implemented .indexes should work with mixed case."""
    run(executor, "create table test_tbl(a text)")
    run(executor, "create index idx_test on test_tbl(a)")
    results = run(executor, ".Indexes")
    for r in results:
        assert not (isinstance(r["title"], str) and r["title"].startswith("dot command not implemented"))


@dbtest
def test_special_d(executor):
    run(executor, """create table tst_tbl1(a text)""")
    results = run(executor, """\\d""")

    assert_result_equal(results, headers=["name"], rows=[("tst_tbl1",)], status="")


@dbtest
def test_special_d_w_arg(executor):
    run(executor, """create table tst_tbl1(a text)""")
    results = run(executor, """\\d tst_tbl1""")

    assert_result_equal(
        results, headers=["cid", "name", "type", "notnull", "dflt_value", "pk"], rows=[(0, "a", "TEXT", 0, None, 0)], status=""
    )
