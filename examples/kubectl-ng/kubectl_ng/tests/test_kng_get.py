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


def test_get_pods_output_name():
    result = runner.invoke(app, ["get", "pods", "-A", "-o", "name"])
    assert result.exit_code == 0
    lines = [line for line in result.output.splitlines() if line]
    assert lines
    assert all(line.startswith("pod/") for line in lines)


def test_get_pods_output_json():
    result = runner.invoke(app, ["get", "pods", "-A", "-o", "json"])
    assert result.exit_code == 0
    document = json.loads(result.output)
    assert document["apiVersion"] == "v1"
    assert document["kind"] == "List"
    assert isinstance(document["items"], list)
    assert document["items"]
    assert all(item["kind"] == "Pod" for item in document["items"])


def test_get_pods_output_yaml():
    result = runner.invoke(app, ["get", "pods", "-A", "-o", "yaml"])
    assert result.exit_code == 0
    document = yaml.safe_load(result.output)
    assert document["kind"] == "List"
    assert isinstance(document["items"], list)
    assert document["items"]


def test_get_single_resource_json():
    # The "kubernetes" service always exists in the default namespace. A single
    # resource requested by name is emitted on its own, not wrapped in a List.
    result = runner.invoke(
        app, ["get", "service", "kubernetes", "-n", "default", "-o", "json"]
    )
    assert result.exit_code == 0
    document = json.loads(result.output)
    assert document["kind"] == "Service"
    assert document["metadata"]["name"] == "kubernetes"


def test_get_single_resource_name():
    result = runner.invoke(
        app, ["get", "service", "kubernetes", "-n", "default", "-o", "name"]
    )
    assert result.exit_code == 0
    assert result.output.strip() == "service/kubernetes"


def test_get_invalid_output():
    result = runner.invoke(app, ["get", "pods", "-o", "not-a-format"])
    assert result.exit_code != 0
