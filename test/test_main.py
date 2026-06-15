import json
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


def test_cli_summary_file(tmp_path):
    out = tmp_path / "site"
    summary_path = tmp_path / "build" / "summary.json"  # parent must be created
    cli(
        [
            str(here / "testdata" / "demopackage"),
            "!demopackage.child_excluded",
            "-o",
            str(out),
            "--summary-file",
            str(summary_path),
        ]
    )

    summary = json.loads(summary_path.read_text())
    assert summary["root_module"] == "demopackage"
    assert summary["search"] == (out / "search.js").exists()

    # The recorded pages match exactly the module pages written to disk.
    listed = {m["path"] for m in summary["modules"]}
    written = {
        p.relative_to(out).as_posix()
        for p in out.rglob("*.html")
        if p.name != "index.html"
    }
    assert listed == written
    for module in summary["modules"]:
        assert (out / module["path"]).is_file()

    # Excluded module is neither generated nor listed.
    names = {m["name"] for m in summary["modules"]}
    assert "demopackage.child_excluded" not in names
    assert not (out / "demopackage" / "child_excluded.html").exists()


def test_cli_summary_no_search(tmp_path):
    out = tmp_path / "site"
    summary_path = tmp_path / "summary.json"
    cli(
        [
            str(here / "testdata" / "demopackage"),
            "!demopackage.child_excluded",
            "-o",
            str(out),
            "--summary-file",
            str(summary_path),
            "--no-search",
        ]
    )

    summary = json.loads(summary_path.read_text())
    assert summary["search"] is False
    assert not (out / "search.js").exists()
    assert summary["modules"]


def test_cli_summary_requires_output(capsys, tmp_path):
    with pytest.raises(SystemExit):
        cli(
            [
                str(here / "testdata" / "demo_long.py"),
                "--summary-file",
                str(tmp_path / "summary.json"),
            ]
        )
    assert "--summary-file" in capsys.readouterr().err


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
