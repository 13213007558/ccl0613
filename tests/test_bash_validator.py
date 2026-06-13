"""Tests for the Bash kind validator."""

from __future__ import annotations

import json
from pathlib import Path

from cli.core.template import Template
from cli.core.validation import (
    BashValidator,
    DependencyMatrixBuilder,
    MatrixOptions,
    ValidationRunner,
)


# ---------------------------------------------------------------------------
# _find_bash_scripts
# ---------------------------------------------------------------------------


def test_find_bash_scripts_detects_sh_extension(tmp_path: Path) -> None:
    """Files with a .sh extension should always be picked up."""
    script = tmp_path / "deploy.sh"
    script.write_text("#!/bin/bash\necho ok\n", encoding="utf-8")

    found = BashValidator._find_bash_scripts(tmp_path)

    assert found == [script]


def test_find_bash_scripts_detects_sh_extension_case_insensitive(tmp_path: Path) -> None:
    """.SH and .Sh should also be detected."""
    upper = tmp_path / "deploy.SH"
    upper.write_text("#!/bin/bash\necho ok\n", encoding="utf-8")
    mixed = tmp_path / "run.Sh"
    mixed.write_text("#!/bin/bash\necho ok\n", encoding="utf-8")

    found = BashValidator._find_bash_scripts(tmp_path)

    assert set(found) == {upper, mixed}


def test_find_bash_scripts_detects_bash_shebang_without_sh_extension(tmp_path: Path) -> None:
    """A file without .sh but with a bash shebang should be included."""
    script = tmp_path / "entrypoint"
    script.write_text("#!/usr/bin/env bash\nset -e\n", encoding="utf-8")

    found = BashValidator._find_bash_scripts(tmp_path)

    assert found == [script]


def test_find_bash_scripts_ignores_non_bash_files(tmp_path: Path) -> None:
    """Python scripts, plain text, and other non-bash files should be excluded."""
    (tmp_path / "main.py").write_text("#!/usr/bin/env python3\nprint('hi')\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# readme\n", encoding="utf-8")
    (tmp_path / "Makefile").write_text("all:\n\techo done\n", encoding="utf-8")

    found = BashValidator._find_bash_scripts(tmp_path)

    assert found == []


def test_find_bash_scripts_recurses_into_subdirectories(tmp_path: Path) -> None:
    """Scripts in nested directories should be discovered."""
    nested = tmp_path / "scripts" / "lib"
    nested.mkdir(parents=True)
    script = nested / "helpers.sh"
    script.write_text("#!/bin/bash\nhelpers=true\n", encoding="utf-8")

    found = BashValidator._find_bash_scripts(tmp_path)

    assert found == [script]


def test_find_bash_scripts_returns_sorted_results(tmp_path: Path) -> None:
    """Results should be deterministic (sorted)."""
    (tmp_path / "b.sh").write_text("#!/bin/bash\n", encoding="utf-8")
    (tmp_path / "a.sh").write_text("#!/bin/bash\n", encoding="utf-8")

    found = BashValidator._find_bash_scripts(tmp_path)

    assert [p.name for p in found] == ["a.sh", "b.sh"]


# ---------------------------------------------------------------------------
# _has_bash_shebang
# ---------------------------------------------------------------------------


def test_has_bash_shebang_detects_direct_bash_path(tmp_path: Path) -> None:
    script = tmp_path / "direct"
    script.write_text("#!/bin/bash\necho hi\n", encoding="utf-8")
    assert BashValidator._has_bash_shebang(script) is True


def test_has_bash_shebang_detects_env_bash(tmp_path: Path) -> None:
    script = tmp_path / "env"
    script.write_text("#!/usr/bin/env bash\nset -euo pipefail\n", encoding="utf-8")
    assert BashValidator._has_bash_shebang(script) is True


def test_has_bash_shebang_detects_env_bash_with_flags(tmp_path: Path) -> None:
    script = tmp_path / "env_flags"
    script.write_text("#!/usr/bin/env bash -e\nset -euo pipefail\n", encoding="utf-8")
    assert BashValidator._has_bash_shebang(script) is True


def test_has_bash_shebang_detects_local_bash(tmp_path: Path) -> None:
    script = tmp_path / "local"
    script.write_text("#!/usr/local/bin/bash\nset -e\n", encoding="utf-8")
    assert BashValidator._has_bash_shebang(script) is True


def test_has_bash_shebang_rejects_sh_shebang(tmp_path: Path) -> None:
    """Plain sh shebang (without 'bash') should not match."""
    script = tmp_path / "posix"
    script.write_text("#!/bin/sh\necho hi\n", encoding="utf-8")
    assert BashValidator._has_bash_shebang(script) is False


def test_has_bash_shebang_rejects_python_shebang(tmp_path: Path) -> None:
    script = tmp_path / "py"
    script.write_text("#!/usr/bin/env python3\nprint('hi')\n", encoding="utf-8")
    assert BashValidator._has_bash_shebang(script) is False


def test_has_bash_shebang_rejects_empty_file(tmp_path: Path) -> None:
    script = tmp_path / "empty"
    script.write_text("", encoding="utf-8")
    assert BashValidator._has_bash_shebang(script) is False


def test_has_bash_shebang_rejects_no_shebang(tmp_path: Path) -> None:
    script = tmp_path / "no_shebang"
    script.write_text("echo 'just commands'\n", encoding="utf-8")
    assert BashValidator._has_bash_shebang(script) is False


def test_has_bash_shebang_handles_non_utf8(tmp_path: Path) -> None:
    """Binary or non-UTF-8 files should be safely rejected."""
    script = tmp_path / "binary"
    script.write_bytes(b"\xff\xfe\x80\x81\n")
    assert BashValidator._has_bash_shebang(script) is False


# ---------------------------------------------------------------------------
# validate_directory
# ---------------------------------------------------------------------------


def test_validate_directory_passes_for_valid_script(tmp_path: Path) -> None:
    script = tmp_path / "good.sh"
    script.write_text("#!/bin/bash\nset -euo pipefail\nif true; then echo ok; fi\n", encoding="utf-8")

    validator = BashValidator()
    result = validator.validate_directory(tmp_path)

    assert result.ok
    assert result.failures == []


def test_validate_directory_reports_syntax_error(tmp_path: Path) -> None:
    script = tmp_path / "broken.sh"
    script.write_text("#!/bin/bash\nif true; then\necho missing_fi\n", encoding="utf-8")

    validator = BashValidator()
    result = validator.validate_directory(tmp_path)

    assert not result.ok
    assert len(result.failures) == 1
    assert result.failures[0].file_path == "broken.sh"
    assert result.failures[0].validator == "bash -n"
    assert result.failures[0].message  # bash emits a real error message


def test_validate_directory_reports_multiple_syntax_errors(tmp_path: Path) -> None:
    (tmp_path / "a.sh").write_text("#!/bin/bash\nif true; then\necho no_fi\n", encoding="utf-8")
    (tmp_path / "b.sh").write_text("#!/bin/bash\nfor i in 1 2; do\necho no_done\n", encoding="utf-8")

    validator = BashValidator()
    result = validator.validate_directory(tmp_path)

    assert not result.ok
    assert len(result.failures) == 2
    assert {f.file_path for f in result.failures} == {"a.sh", "b.sh"}


def test_validate_directory_skips_when_no_bash_files(tmp_path: Path) -> None:
    (tmp_path / "readme.md").write_text("# not a script\n", encoding="utf-8")

    validator = BashValidator()
    result = validator.validate_directory(tmp_path)

    assert result.skipped
    assert result.ok  # skipped is not a failure
    assert any("No Bash scripts found" in w for w in result.warnings)


def test_validate_directory_ignores_valid_script_alongside_broken_one(tmp_path: Path) -> None:
    """Only the broken script should produce a failure."""
    (tmp_path / "good.sh").write_text("#!/bin/bash\necho ok\n", encoding="utf-8")
    (tmp_path / "bad.sh").write_text("#!/bin/bash\nif true; then\n", encoding="utf-8")

    validator = BashValidator()
    result = validator.validate_directory(tmp_path)

    assert not result.ok
    assert len(result.failures) == 1
    assert result.failures[0].file_path == "bad.sh"


def test_validate_directory_validates_shebang_only_files(tmp_path: Path) -> None:
    """Files detected only by shebang (no .sh extension) should also be checked."""
    script = tmp_path / "entrypoint"
    script.write_text("#!/usr/bin/env bash\nif true; then\necho broken\n", encoding="utf-8")

    validator = BashValidator()
    result = validator.validate_directory(tmp_path)

    assert not result.ok
    assert len(result.failures) == 1
    assert result.failures[0].file_path == "entrypoint"


# ---------------------------------------------------------------------------
# is_available
# ---------------------------------------------------------------------------


def test_is_available_returns_true_when_bash_exists() -> None:
    validator = BashValidator()
    # On any reasonable dev/CI system, bash is present.
    assert validator.is_available() is True


def test_is_available_returns_false_when_bash_missing(monkeypatch) -> None:
    validator = BashValidator()
    monkeypatch.setattr(validator, "command_available", lambda _cmd: False)
    validator._available = None  # reset cache
    assert validator.is_available() is False


# ---------------------------------------------------------------------------
# Integration with ValidationRunner
# ---------------------------------------------------------------------------


def _write_template(tmp_path: Path, manifest: dict, files: dict[str, str]) -> Template:
    template_dir = tmp_path / "sample-bash"
    files_dir = template_dir / "files"
    files_dir.mkdir(parents=True)

    (template_dir / "template.json").write_text(json.dumps(manifest), encoding="utf-8")
    for relative_path, content in files.items():
        output_path = files_dir / relative_path
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(content, encoding="utf-8")

    return Template(template_dir, library_name="test", library_type="static")


def test_bash_validator_integration_with_validation_runner(tmp_path: Path) -> None:
    """Broken bash syntax should surface as a kind-stage failure in the matrix runner."""
    template = _write_template(
        tmp_path,
        {
            "kind": "bash",
            "slug": "broken-bash",
            "metadata": {
                "name": "Broken Bash",
                "description": "Broken",
                "author": "test",
                "date": "2026-01-01",
            },
            "variables": [
                {
                    "name": "general",
                    "title": "General",
                    "items": [
                        {"name": "app_name", "type": "str", "default": "myapp"},
                    ],
                }
            ],
        },
        {
            "deploy.sh": "#!/bin/bash\nAPP=<< app_name >>\nif true; then\necho $APP\n",
        },
    )

    cases = DependencyMatrixBuilder(template, MatrixOptions(max_combinations=10)).build()
    validator = BashValidator()
    summary = ValidationRunner(
        template,
        cases,
        semantic=False,
        kind_validator=validator.validate_rendered_files,
    ).run()

    assert not summary.ok
    assert any(f.stage == "kind" and f.file_path == "deploy.sh" for f in summary.failures)


def test_bash_validator_integration_passes_for_valid_script(tmp_path: Path) -> None:
    """A syntactically correct script should pass kind validation cleanly."""
    template = _write_template(
        tmp_path,
        {
            "kind": "bash",
            "slug": "good-bash",
            "metadata": {
                "name": "Good Bash",
                "description": "Good",
                "author": "test",
                "date": "2026-01-01",
            },
            "variables": [
                {
                    "name": "general",
                    "title": "General",
                    "items": [
                        {"name": "app_name", "type": "str", "default": "myapp"},
                    ],
                }
            ],
        },
        {
            "deploy.sh": '#!/bin/bash\nset -euo pipefail\nAPP="<< app_name >>"\necho "$APP"\n',
        },
    )

    cases = DependencyMatrixBuilder(template, MatrixOptions(max_combinations=10)).build()
    validator = BashValidator()
    summary = ValidationRunner(
        template,
        cases,
        semantic=False,
        kind_validator=validator.validate_rendered_files,
    ).run()

    assert summary.ok
    assert summary.failures == []
