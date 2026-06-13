"""Tests for the Bash kind-specific syntax validator."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from cli.core.validation import BashSyntaxValidator

bash_required = pytest.mark.skipif(shutil.which("bash") is None, reason="bash is not installed")


def test_find_shell_scripts_detects_sh_extension(tmp_path: Path) -> None:
    """Files ending in .sh are collected regardless of their shebang."""
    script = tmp_path / "deploy.sh"
    script.write_text("echo deploy\n", encoding="utf-8")

    assert BashSyntaxValidator._find_shell_scripts(tmp_path) == [script]


def test_find_shell_scripts_detects_bash_shebang(tmp_path: Path) -> None:
    """Extension-less files are collected when their shebang invokes bash."""
    direct = tmp_path / "run"
    direct.write_text("#!/bin/bash\necho hi\n", encoding="utf-8")
    env_based = tmp_path / "deploy-tool"
    env_based.write_text("#!/usr/bin/env bash\necho hi\n", encoding="utf-8")

    assert BashSyntaxValidator._find_shell_scripts(tmp_path) == sorted([direct, env_based])


def test_find_shell_scripts_ignores_non_bash_files(tmp_path: Path) -> None:
    """Plain files and non-bash shebangs without a .sh extension are skipped."""
    (tmp_path / "notes.txt").write_text("just text\n", encoding="utf-8")
    (tmp_path / "posix").write_text("#!/bin/sh\necho hi\n", encoding="utf-8")
    (tmp_path / "tool.py").write_text("#!/usr/bin/env python3\nprint('hi')\n", encoding="utf-8")

    assert BashSyntaxValidator._find_shell_scripts(tmp_path) == []


def test_find_shell_scripts_lists_each_file_once(tmp_path: Path) -> None:
    """A .sh file that also has a bash shebang is reported exactly once."""
    script = tmp_path / "both.sh"
    script.write_text("#!/bin/bash\necho hi\n", encoding="utf-8")

    assert BashSyntaxValidator._find_shell_scripts(tmp_path) == [script]


def test_validate_directory_skips_when_no_scripts(tmp_path: Path) -> None:
    """Validation is skipped (not failed) when no Bash scripts are present."""
    (tmp_path / "README.md").write_text("# docs\n", encoding="utf-8")

    result = BashSyntaxValidator().validate_directory(tmp_path)

    assert result.ok
    assert result.skipped
    assert result.failures == []


def test_unavailable_bash_marks_result_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    """When bash is missing the validator reports unavailable instead of failing."""
    validator = BashSyntaxValidator()
    monkeypatch.setattr(validator, "is_available", lambda: False)

    result = validator.validate_rendered_files({"deploy.sh": "echo hi\n"}, "defaults")

    assert not result.available
    assert validator.unavailable_message in result.details


@bash_required
def test_valid_script_passes() -> None:
    """A syntactically valid script passes the bash -n check."""
    rendered = {"deploy.sh": "#!/bin/bash\nset -euo pipefail\necho 'hello world'\n"}

    result = BashSyntaxValidator().validate_rendered_files(rendered, "defaults")

    assert result.ok
    assert result.failures == []


@bash_required
def test_syntax_error_is_reported() -> None:
    """A script with a syntax error produces a failure naming the offending file."""
    rendered = {"broken.sh": "#!/bin/bash\nif [ -z \"$x\" ]; then\n  echo missing-fi\n"}

    result = BashSyntaxValidator().validate_rendered_files(rendered, "defaults")

    assert not result.ok
    assert len(result.failures) == 1
    failure = result.failures[0]
    assert failure.file_path == "broken.sh"
    assert failure.validator == "bash -n"


@bash_required
def test_validator_does_not_execute_script(tmp_path: Path) -> None:
    """bash -n must only parse the script; its commands must never run."""
    marker = tmp_path / "should-not-exist.marker"
    rendered = {"deploy.sh": f"#!/bin/bash\ntouch '{marker}'\n"}

    result = BashSyntaxValidator().validate_rendered_files(rendered, "defaults")

    assert result.ok
    assert not marker.exists()
