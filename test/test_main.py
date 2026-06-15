from pathlib import Path
from unittest.mock import call
from unittest.mock import patch
import warnings

import pytest

from pdoc import pdoc
from pdoc.__main__ import _nicer_showwarning
from pdoc.__main__ import cli

here = Path(__file__).parent


def test_cli(capsys, tmp_path):
    cli([str(here / "testdata" / "demo_long.py"), "-o", str(tmp_path)])
    assert (tmp_path / "demo_long.html").read_text().startswith("<!doctype html>")
    assert (tmp_path / "index.html").read_text().startswith("<!doctype html>")

    with pytest.raises(SystemExit, match="1"):
        cli([])
    assert capsys.readouterr().out.startswith("usage:")


def test_cli_version(capsys):
    cli(["--version"])
    assert "pdoc:" in capsys.readouterr().out


def test_cli_web(capsys):
    with patch("pdoc.web.open_browser") as open_browser:
        with patch(
            "pdoc.web.DocServer.serve_forever", side_effect=KeyboardInterrupt
        ) as serve_forever:
            cli([str(here / "testdata" / "demopackage" / "_child_d.py")])
    assert open_browser.call_args[0][0].startswith("http://localhost")
    assert serve_forever.call_args == call()
    assert capsys.readouterr().out.startswith("pdoc server ready")


def test_cli_web_port_used(capsys):
    with patch("pdoc.web.DocServer", side_effect=OSError):
        with pytest.raises(SystemExit, match="1"):
            cli(["dataclasses"])
    assert "Cannot start web server" in capsys.readouterr().out


def test_api(tmp_path):
    assert pdoc(here / "testdata" / "demo_long.py").startswith("<!doctype html>")

    with pytest.raises(ValueError, match="No modules found matching spec"):
        with pytest.warns(UserWarning, match="Cannot find spec"):
            pdoc(here / "notfound.py")

    with pytest.raises(RuntimeError, match="Error importing"):
        pdoc(here / "testdata" / "import_err_simple.py")

    # temporarily insert syntax error - we don't leave it permanently to not confuse mypy, flake8 and black.
    f = here / "syntax_err" / "syntax_err.py"
    f.write_bytes(b"class")
    try:
        with pytest.raises(RuntimeError, match="Error importing"):
            pdoc(here / "syntax_err", output_directory=tmp_path)
    finally:
        f.write_bytes(b"# syntax error will be inserted by test here\n")


def test_patch_showwarnings(capsys, monkeypatch):
    monkeypatch.setattr(warnings, "showwarning", _nicer_showwarning)

    warnings.warn("test")
    assert capsys.readouterr().err.startswith("Warn: test (")

    warnings.warn("test", RuntimeWarning)
    assert capsys.readouterr().err == "Warn: test\n"

    warnings.warn("test", SyntaxWarning)
    assert capsys.readouterr().err.startswith("SyntaxWarning: test (")


def test_summary_file_cli(tmp_path):
    """--summary-file produces a valid JSON summary alongside the static docs."""
    import json

    summary_path = tmp_path / "summary.json"
    cli([
        str(here / "testdata" / "demo_long.py"),
        "-o",
        str(tmp_path),
        "--summary-file",
        str(summary_path),
    ])

    assert summary_path.exists()
    data = json.loads(summary_path.read_text(encoding="utf-8"))

    # Required top-level keys
    assert "pdoc_version" in data
    assert "root_module" in data
    assert "search_enabled" in data
    assert "modules" in data
    assert "index_page" in data
    assert "search_index" in data

    # modules is a non-empty list of {name, html_path} entries
    assert isinstance(data["modules"], list)
    assert len(data["modules"]) >= 1
    for entry in data["modules"]:
        assert "name" in entry
        assert "html_path" in entry
        # Every referenced HTML file must actually exist.
        assert (tmp_path / entry["html_path"]).exists()

    # index.html and search.js should have been written for this single-module build.
    assert data["index_page"] == "index.html"
    assert (tmp_path / "index.html").exists()
    # search_enabled defaults to True
    assert data["search_enabled"] is True


def test_summary_file_api(tmp_path):
    """pdoc() Python API also writes the summary when summary_file is given."""
    import json

    summary_path = tmp_path / "s.json"
    pdoc(
        here / "testdata" / "demo_long.py",
        output_directory=tmp_path,
        summary_file=summary_path,
    )

    assert summary_path.exists()
    data = json.loads(summary_path.read_text(encoding="utf-8"))
    assert data["modules"]
    assert all(
        (tmp_path / entry["html_path"]).exists() for entry in data["modules"]
    )


def test_summary_file_without_output_directory_warns(capsys):
    """Using --summary-file without --output-directory emits a warning, not an error."""
    with patch("pdoc.web.open_browser"):
        with patch(
            "pdoc.web.DocServer.serve_forever", side_effect=KeyboardInterrupt
        ):
            cli([
                str(here / "testdata" / "demo_long.py"),
                "--summary-file",
                "/tmp/ignored.json",
            ])
    captured = capsys.readouterr()
    assert "--summary-file requires --output-directory" in captured.err
