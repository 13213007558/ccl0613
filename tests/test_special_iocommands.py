import os
import tempfile

import pytest

import litecli.packages.special
from litecli.packages.special.iocommands import execute_system_command
from litecli.packages.special.main import Verbosity, parse_special_command
from litecli.packages.special.utils import handle_cd_command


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


def _status(results):
    """Extract the status string from execute_system_command results."""
    return results[0][3]


def test_system_command_quoted_double():
    """Double-quoted argument with spaces is preserved as a single arg."""
    results = execute_system_command('echo "hello world"')
    assert _status(results) == "hello world\n"


def test_system_command_quoted_single():
    """Single-quoted argument with spaces is preserved as a single arg."""
    results = execute_system_command("echo 'hello world'")
    assert _status(results) == "hello world\n"


def test_system_command_multiple_spaces():
    """Multiple consecutive spaces between args do not produce empty args."""
    results = execute_system_command("echo   hello")
    assert _status(results) == "hello\n"


def test_system_command_path_with_spaces():
    """A path containing spaces works when quoted."""
    with tempfile.TemporaryDirectory(prefix="litecli test dir ") as tmpdir:
        test_file = os.path.join(tmpdir, "out.txt")
        with open(test_file, "w") as f:
            f.write("content")
        results = execute_system_command('cat "%s"' % test_file)
        assert _status(results) == "content"


def test_system_command_unmatched_quote():
    """Unmatched quotes produce a parse error rather than a crash."""
    results = execute_system_command('echo "unmatched')
    assert "Error parsing command" in _status(results)


def test_system_command_empty():
    """Empty arg returns usage message."""
    results = execute_system_command("")
    assert "Syntax" in _status(results)


def test_system_command_not_found():
    """Non-existent command returns OSError."""
    results = execute_system_command("xyz_nonexistent_cmd")
    assert "OSError" in _status(results)


def test_handle_cd_command_basic():
    """cd to a valid directory succeeds."""
    original = os.getcwd()
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            ok, err = handle_cd_command("cd " + tmpdir)
            assert ok is True
            assert err is None
            assert os.path.realpath(os.getcwd()) == os.path.realpath(tmpdir)
    finally:
        os.chdir(original)


def test_handle_cd_command_no_arg():
    """cd without a folder name returns an error message."""
    ok, err = handle_cd_command("cd")
    assert ok is False
    assert "No folder name" in err


def test_handle_cd_command_quoted_path():
    """cd with a quoted path containing spaces succeeds."""
    original = os.getcwd()
    try:
        with tempfile.TemporaryDirectory(prefix="litecli test ") as tmpdir:
            ok, err = handle_cd_command('cd "%s"' % tmpdir)
            assert ok is True
            assert err is None
            assert os.path.realpath(os.getcwd()) == os.path.realpath(tmpdir)
    finally:
        os.chdir(original)


def test_handle_cd_command_nonexistent():
    """cd to a nonexistent directory returns an OSError message."""
    ok, err = handle_cd_command("cd /nonexistent_dir_xyz_12345")
    assert ok is False
    assert err is not None
