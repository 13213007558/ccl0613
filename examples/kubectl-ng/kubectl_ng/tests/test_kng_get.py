# SPDX-FileCopyrightText: Copyright (c) 2024-2026, Kr8s Developers (See LICENSE for list)
# SPDX-License-Identifier: BSD 3-Clause License
import json

import yaml
from kubectl_ng.cli import app
from typer.testing import CliRunner

runner = CliRunner()


def test_get_pods():
    result = runner.invoke(app, ["get", "pods", "-A"])
    assert result.exit_code == 0


def test_get_pods_name():
    result = runner.invoke(app, ["get", "pods", "-A", "-o", "name"])
    assert result.exit_code == 0
    lines = [line for line in result.stdout.strip().split("\n") if line]
    for line in lines:
        assert "/" in line, f"Expected 'kind/name' format, got: {line}"


def test_get_pods_json():
    result = runner.invoke(app, ["get", "pods", "-A", "-o", "json"])
    assert result.exit_code == 0
    data = json.loads(result.stdout)
    assert data["kind"] == "List"
    assert "items" in data


def test_get_pods_yaml():
    result = runner.invoke(app, ["get", "pods", "-A", "-o", "yaml"])
    assert result.exit_code == 0
    data = yaml.safe_load(result.stdout)
    assert data["kind"] == "List"
    assert "items" in data


def test_get_invalid_output():
    result = runner.invoke(app, ["get", "pods", "-o", "foo"])
    assert result.exit_code == 1
    assert "error" in result.stdout.lower()


def test_get_pods_with_selector():
    """Ensure -l selector still works with default table output."""
    result = runner.invoke(app, ["get", "pods", "-A", "-l", "app=nonexistent"])
    assert result.exit_code == 0


def test_get_pods_name_with_selector():
    """Ensure -o name works together with -l selector."""
    result = runner.invoke(
        app, ["get", "pods", "-A", "-l", "app=nonexistent", "-o", "name"]
    )
    assert result.exit_code == 0


def test_get_pods_json_with_namespace():
    """Ensure -n namespace works with -o json."""
    result = runner.invoke(app, ["get", "pods", "-n", "kube-system", "-o", "json"])
    assert result.exit_code == 0
    data = json.loads(result.stdout)
    assert data["kind"] == "List"
    assert "items" in data
