# SPDX-FileCopyrightText: Copyright (c) 2024-2026, Kr8s Developers (See LICENSE for list)
# SPDX-License-Identifier: BSD 3-Clause License
import pathlib

from kubectl_ng.cli import app
from typer.testing import CliRunner

from kr8s.objects import objects_from_files

runner = CliRunner()

HERE = pathlib.Path(__file__).parent.absolute()


def test_create_and_delete():
    spec = str(HERE / "resources" / "simple" / "nginx_pod_service.yaml")

    objs = objects_from_files(spec)
    for obj in objs:
        assert not obj.exists()

    result = runner.invoke(app, ["create", "-f", spec])
    assert result.exit_code == 0
    for obj in objs:
        assert obj.name in result.stdout

    for obj in objs:
        assert obj.exists()

    result = runner.invoke(app, ["delete", "-f", spec])
    assert result.exit_code == 0
    for obj in objs:
        assert obj.name in result.stdout

    for obj in objs:
        assert not obj.exists()


def test_create_server_dry_run():
    spec = str(HERE / "resources" / "simple" / "nginx_pod_service.yaml")

    objs = objects_from_files(spec)
    for obj in objs:
        assert not obj.exists()

    result = runner.invoke(app, ["create", "-f", spec, "--dry-run", "server"])
    assert result.exit_code == 0
    assert "(server dry run)" in result.stdout
    for obj in objs:
        assert obj.name in result.stdout

    # A server-side dry-run is validated by the API server but never persisted.
    for obj in objs:
        assert not obj.exists()


def test_create_client_dry_run():
    spec = str(HERE / "resources" / "simple" / "nginx_pod_service.yaml")

    result = runner.invoke(app, ["create", "-f", spec, "--dry-run", "client"])
    assert result.exit_code == 0
    assert "(dry run)" in result.stdout
    for obj in objects_from_files(spec):
        assert obj.name in result.stdout
        assert not obj.exists()
