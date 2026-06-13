# SPDX-FileCopyrightText: Copyright (c) 2023-2026, Kr8s Developers (See LICENSE for list)
# SPDX-License-Identifier: BSD 3-Clause License
from kubectl_ng.cli import app
from typer.testing import CliRunner

runner = CliRunner()


def test_api_resources():
    result = runner.invoke(app, ["api-resources"])
    assert result.exit_code == 0
    assert "pod" in result.stdout


def test_api_resources_wide():
    result = runner.invoke(app, ["api-resources", "-o", "wide"])
    assert result.exit_code == 0
    assert "Verbs" in result.stdout
    assert "Categories" in result.stdout


def test_api_resources_name():
    result = runner.invoke(app, ["api-resources", "-o", "name"])
    assert result.exit_code == 0
    assert "pods" in result.stdout


def test_api_resources_filter_api_group():
    result = runner.invoke(app, ["api-resources", "--api-group=apps"])
    assert result.exit_code == 0
    assert "deployments" in result.stdout
    assert "pods " not in result.stdout  # pods is core/v1, not apps


def test_api_resources_filter_namespaced_true():
    result = runner.invoke(app, ["api-resources", "--namespaced=true"])
    assert result.exit_code == 0
    assert "pods" in result.stdout
    assert "namespaces" not in result.stdout


def test_api_resources_filter_namespaced_false():
    result = runner.invoke(app, ["api-resources", "--namespaced=false"])
    assert result.exit_code == 0
    assert "namespaces" in result.stdout


def test_api_resources_filter_verbs():
    result = runner.invoke(app, ["api-resources", "--verbs=get,list"])
    assert result.exit_code == 0
    assert "pods" in result.stdout


def test_api_resources_sort_by_name():
    result = runner.invoke(app, ["api-resources", "--sort-by=name"])
    assert result.exit_code == 0
    assert "pods" in result.stdout


def test_api_resources_name_output_with_filter():
    """Test that -o name respects filters (regression test for early-return bug)."""
    result = runner.invoke(
        app, ["api-resources", "-o", "name", "--api-group=apps"]
    )
    assert result.exit_code == 0
    lines = [line for line in result.stdout.strip().split("\n") if line]
    for line in lines:
        assert "apps" in line or line.endswith(".apps") or ".apps" in line
