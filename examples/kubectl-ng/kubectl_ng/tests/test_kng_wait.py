# SPDX-FileCopyrightText: Copyright (c) 2024-2026, Kr8s Developers (See LICENSE for list)
# SPDX-License-Identifier: BSD 3-Clause License
import pathlib

import pytest
from kubectl_ng.cli import app
from typer.testing import CliRunner

from kr8s.objects import objects_from_files

runner = CliRunner()

HERE = pathlib.Path(__file__).parent.absolute()
POD = str(HERE / "resources" / "simple" / "wait_pod.yaml")
POD_SERVICE = str(HERE / "resources" / "simple" / "nginx_pod_service.yaml")


@pytest.fixture
def created_pod():
    objs = objects_from_files(POD)
    for obj in objs:
        obj.create()
    yield objs
    for obj in objs:
        if obj.exists():
            obj.delete()


def test_wait_for_condition_from_file(created_pod):
    result = runner.invoke(
        app, ["wait", "--for=condition=Ready", "-f", POD, "--timeout=120s"]
    )
    assert result.exit_code == 0, result.stdout
    assert "condition met" in result.stdout
    for obj in created_pod:
        assert obj.name in result.stdout


def test_wait_for_condition_from_file_with_namespace(created_pod):
    # --namespace should be accepted alongside --filename and applied to
    # manifests that don't declare their own namespace.
    result = runner.invoke(
        app,
        [
            "wait",
            "--for=condition=Ready",
            "-f",
            POD,
            "-n",
            "default",
            "--timeout=120s",
        ],
    )
    assert result.exit_code == 0, result.stdout
    assert "condition met" in result.stdout


def test_wait_for_delete_from_file():
    objs = objects_from_files(POD_SERVICE)
    for obj in objs:
        obj.create()
    for obj in objs:
        obj.delete()
    result = runner.invoke(
        app, ["wait", "--for=delete", "-f", POD_SERVICE, "--timeout=120s"]
    )
    assert result.exit_code == 0, result.stdout
    for obj in objs:
        assert obj.name in result.stdout
    assert result.stdout.count("condition met") == len(objs)


def test_wait_filename_not_found():
    result = runner.invoke(
        app,
        ["wait", "--for=condition=Ready", "-f", str(HERE / "does-not-exist.yaml")],
    )
    assert result.exit_code == 1
    assert "Error loading objects from" in result.stdout


def test_wait_filename_and_resource_conflict():
    result = runner.invoke(
        app, ["wait", "--for=condition=Ready", "pod/wait-nginx", "-f", POD]
    )
    assert result.exit_code == 1
    assert "may not be used together" in result.stdout


def test_wait_requires_resource_or_filename():
    result = runner.invoke(app, ["wait", "--for=condition=Ready"])
    assert result.exit_code == 1
    assert "must specify resources" in result.stdout
