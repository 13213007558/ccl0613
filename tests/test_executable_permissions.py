"""Tests for executable-bit preservation across the generation pipeline."""

from __future__ import annotations

import json
import os
import stat
import tempfile
from pathlib import Path
from unittest.mock import patch

from cli.core.module.base_commands import apply_output_name, write_rendered_files
from cli.core.module.generation_destination import _write_staging_files, write_rendered_files_remote
from cli.core.template import Template


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_template(tmp_path: Path, files: dict[str, tuple[str, bool]]) -> Path:
    """Create a minimal template directory.

    *files* maps ``relative_path`` → ``(content, is_executable)``.
    """
    template_dir = tmp_path / "tmpl"
    template_dir.mkdir()
    manifest = {
        "slug": "test",
        "kind": "bash",
        "metadata": {
            "name": "Test",
            "description": "Test template",
            "tags": ["test"],
            "version": {"name": "v1.0.0"},
        },
        "variables": [],
    }
    (template_dir / "template.json").write_text(json.dumps(manifest), encoding="utf-8")

    files_dir = template_dir / "files"
    for rel_path, (content, executable) in files.items():
        target = files_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        if executable:
            target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    return template_dir


def _is_executable(path: Path) -> bool:
    return bool(path.stat().st_mode & stat.S_IXUSR)


# ---------------------------------------------------------------------------
# _collect_template_files detection
# ---------------------------------------------------------------------------

class TestCollectTemplateFilesDetectsExecutable:
    def test_sh_with_executable_bit_is_flagged(self, tmp_path: Path) -> None:
        template_dir = _make_template(tmp_path, {
            "entrypoint.sh": ("#!/bin/bash\necho hi\n", True),
            "config.yaml": ("key: value\n", False),
        })
        template = Template(template_dir, library_name="default")

        exec_flags = {str(tf.relative_path): tf.is_executable for tf in template.template_files}

        assert exec_flags["entrypoint.sh"] is True
        assert exec_flags["config.yaml"] is False

    def test_nested_executable_script_is_flagged(self, tmp_path: Path) -> None:
        template_dir = _make_template(tmp_path, {
            "scripts/start.sh": ("#!/bin/bash\n", True),
            "scripts/stop.sh": ("#!/bin/bash\n", False),
            "README.md": ("# docs\n", False),
        })
        template = Template(template_dir, library_name="default")

        exec_flags = {str(tf.relative_path): tf.is_executable for tf in template.template_files}

        assert exec_flags["scripts/start.sh"] is True
        assert exec_flags["scripts/stop.sh"] is False
        assert exec_flags["README.md"] is False

    def test_python_script_with_executable_bit(self, tmp_path: Path) -> None:
        template_dir = _make_template(tmp_path, {
            "main.py": ("#!/usr/bin/env python3\nprint('hi')\n", True),
        })
        template = Template(template_dir, library_name="default")

        assert template.template_files[0].is_executable is True


# ---------------------------------------------------------------------------
# executable_files property
# ---------------------------------------------------------------------------

class TestExecutableFilesProperty:
    def test_returns_only_executable_paths(self, tmp_path: Path) -> None:
        template_dir = _make_template(tmp_path, {
            "run.sh": ("#!/bin/bash\n", True),
            "config.yaml": ("key: value\n", False),
            "helper.sh": ("#!/bin/bash\n", True),
        })
        template = Template(template_dir, library_name="default")

        assert template.executable_files == {"run.sh", "helper.sh"}

    def test_empty_when_no_executables(self, tmp_path: Path) -> None:
        template_dir = _make_template(tmp_path, {
            "config.yaml": ("key: value\n", False),
        })
        template = Template(template_dir, library_name="default")

        assert template.executable_files == set()


# ---------------------------------------------------------------------------
# apply_output_name with executables
# ---------------------------------------------------------------------------

class TestApplyOutputNameExecutables:
    def test_executable_paths_are_renamed_in_sync(self) -> None:
        rendered = {"main.sh": "code", "config.yaml": "cfg"}
        executables = {"main.sh"}

        renamed, renamed_exec = apply_output_name(rendered, "myapp", executables)

        assert "myapp.sh" in renamed
        assert "myapp.sh" in renamed_exec
        assert "myapp_config.yaml" in renamed
        assert "myapp_config.yaml" not in renamed_exec

    def test_no_name_returns_original_executables(self) -> None:
        rendered = {"run.sh": "code"}
        executables = {"run.sh"}

        result_rendered, result_exec = apply_output_name(rendered, None, executables)

        assert result_rendered == rendered
        assert result_exec == executables

    def test_nested_executable_path_renamed(self) -> None:
        rendered = {"scripts/run.sh": "code"}
        executables = {"scripts/run.sh"}

        renamed, renamed_exec = apply_output_name(rendered, "myapp", executables)

        assert "myapp_scripts/run.sh" in renamed_exec

    def test_default_executables_is_empty_set(self) -> None:
        rendered = {"main.tf": "content"}

        result_rendered, result_exec = apply_output_name(rendered, "myapp")

        assert result_exec == set()


# ---------------------------------------------------------------------------
# write_rendered_files (local)
# ---------------------------------------------------------------------------

class TestWriteRenderedFilesPreservesExecutable:
    def test_executable_file_gets_execute_bit(self, tmp_path: Path) -> None:
        output_dir = tmp_path / "out"
        rendered = {"run.sh": "#!/bin/bash\necho hi\n", "config.yaml": "key: value\n"}
        executables = {"run.sh"}

        write_rendered_files(output_dir, rendered, executables)

        assert _is_executable(output_dir / "run.sh") is True
        assert _is_executable(output_dir / "config.yaml") is False

    def test_no_executables_means_no_execute_bits(self, tmp_path: Path) -> None:
        output_dir = tmp_path / "out"
        rendered = {"run.sh": "#!/bin/bash\n", "config.yaml": "key: value\n"}

        write_rendered_files(output_dir, rendered)

        assert _is_executable(output_dir / "run.sh") is False
        assert _is_executable(output_dir / "config.yaml") is False

    def test_nested_executable_file_gets_execute_bit(self, tmp_path: Path) -> None:
        output_dir = tmp_path / "out"
        rendered = {"scripts/start.sh": "#!/bin/bash\n"}
        executables = {"scripts/start.sh"}

        write_rendered_files(output_dir, rendered, executables)

        assert _is_executable(output_dir / "scripts" / "start.sh") is True

    def test_non_executable_config_stays_non_executable(self, tmp_path: Path) -> None:
        output_dir = tmp_path / "out"
        rendered = {
            "docker-compose.yaml": "services:\n  app:\n    image: nginx\n",
            ".env": "FOO=bar\n",
            "nginx.conf": "server { }\n",
        }

        write_rendered_files(output_dir, rendered, set())

        for name in rendered:
            assert _is_executable(output_dir / name) is False, f"{name} should NOT be executable"


# ---------------------------------------------------------------------------
# _write_staging_files (remote upload staging)
# ---------------------------------------------------------------------------

class TestWriteStagingFilesPreservesExecutable:
    def test_executable_file_gets_execute_bit_in_staging(self, tmp_path: Path) -> None:
        staging_dir = tmp_path / "staging"
        rendered = {"deploy.sh": "#!/bin/bash\n", "values.yaml": "key: val\n"}
        executables = {"deploy.sh"}

        _write_staging_files(staging_dir, rendered, executables)

        assert _is_executable(staging_dir / "deploy.sh") is True
        assert _is_executable(staging_dir / "values.yaml") is False

    def test_no_executables_means_no_execute_bits_in_staging(self, tmp_path: Path) -> None:
        staging_dir = tmp_path / "staging"
        rendered = {"deploy.sh": "#!/bin/bash\n"}

        _write_staging_files(staging_dir, rendered)

        assert _is_executable(staging_dir / "deploy.sh") is False

    def test_staging_content_matches(self, tmp_path: Path) -> None:
        staging_dir = tmp_path / "staging"
        rendered = {"run.sh": "#!/bin/bash\necho hello\n"}
        executables = {"run.sh"}

        _write_staging_files(staging_dir, rendered, executables)

        assert (staging_dir / "run.sh").read_text(encoding="utf-8") == "#!/bin/bash\necho hello\n"


# ---------------------------------------------------------------------------
# write_rendered_files_remote (end-to-end with mocked subprocess)
# ---------------------------------------------------------------------------

class TestRemoteUploadPreservesExecutable:
    def test_staging_files_have_executable_bit_before_scp(self, tmp_path: Path) -> None:
        """Verify that the staging directory files have +x before scp is invoked."""
        captured_staging: dict[str, Path] = {}

        def fake_subprocess_run(cmd, **kwargs):
            # Capture staging state at the time of the scp call
            if cmd[0] == "scp":
                staging_dir = Path(cmd[2].rstrip("/."))
                captured_staging["dir"] = staging_dir
                captured_staging["sh_mode"] = (staging_dir / "deploy.sh").stat().st_mode
                captured_staging["yaml_mode"] = (staging_dir / "values.yaml").stat().st_mode
            return type("Result", (), {"returncode": 0, "stderr": "", "stdout": ""})()

        with patch("cli.core.module.generation_destination.subprocess.run", side_effect=fake_subprocess_run):
            with patch(
                "cli.core.module.generation_destination.resolve_remote_upload_target",
                return_value="user@host:/tmp/dest/",
            ):
                with patch(
                    "cli.core.module.generation_destination.build_remote_shell_path",
                    return_value="/tmp/dest",
                ):
                    write_rendered_files_remote(
                        "user@host",
                        "/tmp/dest",
                        {"deploy.sh": "#!/bin/bash\n", "values.yaml": "k: v\n"},
                        {"deploy.sh"},
                    )

        assert captured_staging["sh_mode"] & stat.S_IXUSR, "deploy.sh should be executable in staging"
        assert not (captured_staging["yaml_mode"] & stat.S_IXUSR), "values.yaml should NOT be executable in staging"


# ---------------------------------------------------------------------------
# Integration: render → executable_files → write
# ---------------------------------------------------------------------------

class TestEndToEndExecutableablePreservation:
    def test_render_then_write_preserves_executable(self, tmp_path: Path) -> None:
        template_dir = _make_template(tmp_path, {
            "entrypoint.sh": ("#!/bin/bash\necho hello\n", True),
            "config.yaml": ("key: value\n", False),
        })
        template = Template(template_dir, library_name="default")
        rendered_files, _ = template.render(template.variables)

        # Filter to rendered (non-empty) files
        executable_files = template.executable_files & set(rendered_files.keys())

        output_dir = tmp_path / "generated"
        write_rendered_files(output_dir, rendered_files, executable_files)

        assert _is_executable(output_dir / "entrypoint.sh") is True
        assert _is_executable(output_dir / "config.yaml") is False

    def test_render_filters_out_empty_executable_files(self, tmp_path: Path) -> None:
        """An executable source file that renders to empty/--- should not appear in output."""
        template_dir = _make_template(tmp_path, {
            "maybe_empty.sh": ("", True),  # empty content, renders to empty → filtered out
            "always.sh": ("#!/bin/bash\n", True),
        })
        template = Template(template_dir, library_name="default")
        rendered_files, _ = template.render(template.variables)

        # maybe_empty.sh is filtered out by render() because it's empty
        executable_files = template.executable_files & set(rendered_files.keys())

        output_dir = tmp_path / "generated"
        write_rendered_files(output_dir, rendered_files, executable_files)

        assert not (output_dir / "maybe_empty.sh").exists()
        if (output_dir / "always.sh").exists():
            assert _is_executable(output_dir / "always.sh") is True
