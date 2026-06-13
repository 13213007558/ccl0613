# SPDX-FileCopyrightText: Copyright (c) 2024-2026, Kr8s Developers (See LICENSE for list)
# SPDX-License-Identifier: BSD 3-Clause License
import pathlib

from kubectl_ng.cli import app
from typer.testing import CliRunner

from kr8s.objects import objects_from_files

runner = CliRunner()

HERE = pathlib.Path(__file__).parent.absolute()
SIMPLE_SPEC = str(HERE / "resources" / "simple" / "nginx_pod_service.yaml")


# ---------------------------------------------------------------------------
# Argument validation tests (no cluster required)
# ---------------------------------------------------------------------------


def test_wait_help_shows_filename_flag():
    """Verify the help text references --filename / -f."""
    result = runner.invoke(app, ["wait", "--help"])
    assert result.exit_code == 0
    # The docstring example should reference -f
    assert "-f" in result.stdout
    assert "--for" in result.stdout


def test_wait_no_resources_no_filename():
    """Error when neither resources nor --filename is given."""
    result = runner.invoke(app, ["wait", "--for=condition=Ready"])
    assert result.exit_code == 1
    assert "you must specify resources or --filename" in result.stdout


def test_wait_all_and_filename_mutually_exclusive():
    """--all and --filename cannot be used together."""
    result = runner.invoke(
        app, ["wait", "--all", "-f", SIMPLE_SPEC, "--for=condition=Ready"]
    )
    assert result.exit_code == 1
    assert "--all and --filename are mutually exclusive" in result.stdout


def test_wait_invalid_timeout():
    """Timeout without 's' suffix is rejected."""
    result = runner.invoke(
        app, ["wait", "--for=condition=Ready", "--timeout=60", "pod/nginx"]
    )
    assert result.exit_code == 1
    assert "--timeout must be a duration in seconds" in result.stdout


def test_wait_filename_file_not_found():
    """Non-existent file produces an error."""
    result = runner.invoke(
        app,
        ["wait", "-f", "/nonexistent/path.yaml", "--for=condition=Ready"],
    )
    assert result.exit_code == 1


# ---------------------------------------------------------------------------
# Integration tests (require a running Kubernetes cluster)
# ---------------------------------------------------------------------------


def test_wait_with_filename():
    """Create resources from a file, wait on them via -f, then clean up."""
    objs = objects_from_files(SIMPLE_SPEC)

    # Ensure clean slate
    for obj in objs:
        if obj.exists():
            obj.delete()

    # Create resources
    result = runner.invoke(app, ["create", "-f", SIMPLE_SPEC])
    assert result.exit_code == 0

    try:
        # Wait for the pod using the file
        result = runner.invoke(
            app,
            [
                "wait",
                "-f",
                SIMPLE_SPEC,
                "--for=condition=Ready",
                "--timeout=120s",
            ],
        )
        assert result.exit_code == 0
        # At least the pod should appear in output (Service may also match)
        assert "condition met" in result.stdout
    finally:
        # Clean up
        runner.invoke(app, ["delete", "-f", SIMPLE_SPEC])


def test_wait_with_filename_directory():
    """Load resources from a directory via -f and wait."""
    spec_dir = str(HERE / "resources" / "simple")
    objs = objects_from_files(spec_dir)

    # Ensure clean slate
    for obj in objs:
        if obj.exists():
            obj.delete()

    # Create resources from the directory
    result = runner.invoke(app, ["create", "-f", spec_dir])
    assert result.exit_code == 0

    try:
        result = runner.invoke(
            app,
            [
                "wait",
                "-f",
                spec_dir,
                "--for=condition=Ready",
                "--timeout=120s",
            ],
        )
        assert result.exit_code == 0
        assert "condition met" in result.stdout
    finally:
        runner.invoke(app, ["delete", "-f", spec_dir])


def test_wait_with_filename_and_namespace():
    """Namespace flag should be accepted alongside -f."""
    objs = objects_from_files(SIMPLE_SPEC)

    for obj in objs:
        if obj.exists():
            obj.delete()

    result = runner.invoke(app, ["create", "-f", SIMPLE_SPEC])
    assert result.exit_code == 0

    try:
        # Use -n with the namespace from the loaded objects (default ns)
        ns = objs[0].namespace or "default"
        result = runner.invoke(
            app,
            [
                "wait",
                "-f",
                SIMPLE_SPEC,
                "-n",
                ns,
                "--for=condition=Ready",
                "--timeout=120s",
            ],
        )
        assert result.exit_code == 0
        assert "condition met" in result.stdout
    finally:
        runner.invoke(app, ["delete", "-f", SIMPLE_SPEC])
