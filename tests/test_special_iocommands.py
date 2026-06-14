import os
import tempfile

import pytest

import litecli.packages.special
from litecli.packages.special.main import Verbosity, parse_special_command


def test_once_command():
    with pytest.raises(TypeError):
        litecli.packages.special.execute(None, ".once")

    with pytest.raises(OSError):
        litecli.packages.special.execute(None, ".once /proc/access-denied")

    litecli.packages.special.write_once("hello world")  # write without file set
    # keep Windows from locking the file with delete=False
    with tempfile.NamedTemporaryFile(delete=False) as f:
        litecli.packages.special.execute(None, ".once " + f.name)
        litecli.packages.special.write_once("hello world")
        if os.name == "nt":
            assert f.read() == b"hello world\r\n"
        else:
            assert f.read() == b"hello world\n"

        litecli.packages.special.execute(None, ".once -o " + f.name)
        litecli.packages.special.write_once("hello world line 1")
        litecli.packages.special.write_once("hello world line 2")
        f.seek(0)
        if os.name == "nt":
            assert f.read() == b"hello world line 1\r\nhello world line 2\r\n"
        else:
            assert f.read() == b"hello world line 1\nhello world line 2\n"
    # delete=False means we should try to clean up
    try:
        if os.path.exists(f.name):
            os.remove(f.name)
    except Exception as e:
        print(f"An error occurred while attempting to delete the file: {e}")


def test_once_reset_without_output():
    """``.once`` must reset after a statement that produces no result rows
    (e.g. UPDATE), so that the *next* statement is not accidentally redirected.

    Regression test: previously ``unset_once_if_written`` only closed the file
    when ``written_to_once_file`` was True, leaving the file armed after
    status-only statements.
    """
    with tempfile.NamedTemporaryFile(delete=False, suffix=".txt") as f:
        fname = f.name

    try:
        # 1. Arm .once
        litecli.packages.special.execute(None, ".once -o " + fname)

        # 2. Simulate an UPDATE-like statement: no write_once() is called
        #    (the output() method only writes result rows, not status text).
        #    unset_once() should still close the file.
        litecli.packages.special.unset_once()

        # 3. Simulate the *next* statement producing result rows — these
        #    must NOT end up in the .once file.
        litecli.packages.special.write_once("should not appear in file")

        with open(fname, "rb") as f:
            assert f.read() == b"", "File should be empty after .once was reset"
    finally:
        if os.path.exists(fname):
            os.remove(fname)


def test_once_normal_write_and_reset():
    """Full lifecycle: .once → write → unset_once → write again.

    Verifies the normal path still works: the first write goes to the file,
    and after unset_once the second write does not.
    """
    with tempfile.NamedTemporaryFile(delete=False, suffix=".txt") as f:
        fname = f.name

    try:
        litecli.packages.special.execute(None, ".once -o " + fname)
        litecli.packages.special.write_once("first query result")
        litecli.packages.special.unset_once()

        litecli.packages.special.write_once("second query result")

        with open(fname, "rb") as f:
            if os.name == "nt":
                assert f.read() == b"first query result\r\n"
            else:
                assert f.read() == b"first query result\n"
    finally:
        if os.path.exists(fname):
            os.remove(fname)


def test_unset_once_is_idempotent():
    """Calling unset_once() when no .once file is set must be a safe no-op."""
    litecli.packages.special.unset_once()  # should not raise


def test_pipe_once_reset_without_output():
    """``\\pipe_once`` must reset even when no data was piped.

    Simulates an UPDATE-like statement where write_pipe_once is never called.
    """
    import sys

    if os.name == "nt":
        pytest.skip("pipe_once test not reliable on Windows")

    litecli.packages.special.execute(None, "\\pipe_once cat")
    # Simulate status-only output: no write_pipe_once call.
    litecli.packages.special.unset_pipe_once()

    # After reset, writing should be a no-op (no subprocess to write to).
    litecli.packages.special.write_pipe_once("should not be sent anywhere")


def test_unset_pipe_once_is_idempotent():
    """Calling unset_pipe_once() when no pipe_once is set must be a safe no-op."""
    litecli.packages.special.unset_pipe_once()  # should not raise


def test_pipe_once_command():
    with pytest.raises(IOError):
        litecli.packages.special.execute(None, "\\pipe_once")

    with pytest.raises(OSError):
        litecli.packages.special.execute(None, "\\pipe_once /proc/access-denied")

    if os.name == "nt":
        litecli.packages.special.execute(None, '\\pipe_once python -c "import sys; print(len(sys.stdin.read().strip()))"')
        litecli.packages.special.write_pipe_once("hello world")
        litecli.packages.special.unset_pipe_once_if_written()
    else:
        with tempfile.NamedTemporaryFile() as f:
            litecli.packages.special.execute(None, "\\pipe_once tee " + f.name)
            litecli.packages.special.write_pipe_once("hello world")
            litecli.packages.special.unset_pipe_once_if_written()
            f.seek(0)
            assert f.read() == b"hello world\n"


@pytest.mark.parametrize(
    "sql,expected",
    [
        (r"\d table_name", ("\\d", Verbosity.NORMAL, "table_name")),
        (r"\d+ table_name", ("\\d", Verbosity.VERBOSE, "table_name")),
        (r"\?", ("\\?", Verbosity.NORMAL, "")),
        (r"\llm Question", ("\\llm", Verbosity.NORMAL, "Question")),
        (r"\llm-", ("\\llm", Verbosity.SUCCINCT, "")),
        (r"\llm+", ("\\llm", Verbosity.VERBOSE, "")),
    ],
)
def test_parse_special_command(sql, expected):
    """
    Ensure parse_special_command correctly splits the command and mode.
    """
    result = parse_special_command(sql)
    assert result == expected


def test_parse_special_command_edge_cases():
    # mycli-compatible behavior: no ValueError on special characters; it parses leniently.
    sql = r"\llm* Question"
    assert parse_special_command(sql) == ("\\llm*", Verbosity.NORMAL, "Question")

    sql = r"\llm+- Question"
    # '+' in command sets verbosity; strip('+-') removes both suffixes
    assert parse_special_command(sql) == ("\\llm", Verbosity.VERBOSE, "Question")
