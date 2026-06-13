# SPDX-FileCopyrightText: Copyright (c) 2023-2026, Kr8s Developers (See LICENSE for list)
# SPDX-License-Identifier: BSD 3-Clause License
from kubectl_ng.cli import app
from typer.testing import CliRunner

runner = CliRunner()


def test_api_resources():
    result = runner.invoke(app, ["api-resources"])
    assert result.exit_code == 0
    assert "pod" in result.stdout


def test_api_resources_api_group():
    result = runner.invoke(
        app, ["api-resources", "--api-group=rbac.authorization.k8s.io", "-o", "name"]
    )
    assert result.exit_code == 0
    names = result.stdout.split()
    assert any(n.startswith("roles.") for n in names)
    assert "pods" not in names


def test_api_resources_namespaced_false():
    result = runner.invoke(app, ["api-resources", "--namespaced=false", "-o", "name"])
    assert result.exit_code == 0
    names = result.stdout.split()
    assert "nodes" in names
    assert "pods" not in names


def test_api_resources_verbs():
    result = runner.invoke(app, ["api-resources", "--verbs=get", "-o", "name"])
    assert result.exit_code == 0
    assert "pods" in result.stdout.split()


def test_api_resources_sort_by_name():
    result = runner.invoke(app, ["api-resources", "--sort-by=name"])
    assert result.exit_code == 0
    assert "pod" in result.stdout


def test_api_resources_wide():
    result = runner.invoke(app, ["api-resources", "-o", "wide"])
    assert result.exit_code == 0
    assert "pod" in result.stdout
