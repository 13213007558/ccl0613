# SPDX-FileCopyrightText: Copyright (c) 2023-2026, Kr8s Developers (See LICENSE for list)
# SPDX-License-Identifier: BSD 3-Clause License

import enum

import typer
from rich.console import Console

import kr8s.asyncio
from kr8s.asyncio.objects import objects_from_files

console = Console()


class DryRunStrategy(str, enum.Enum):
    none = "none"
    client = "client"
    server = "server"


# Missing Options
# TODO --allow-missing-template-keys='true'
# TODO --edit='false'
# TODO --field-manager=''
# TODO -k, --kustomize=''
# TODO -o, --output=''
# TODO --raw='false'
# TODO -R, --recursive='false'
# TODO --save-config='false'
# TODO -l, --selector=''
# TODO --show-managed-fields='false'
# TODO --template=''
# TODO --validate='true'
# TODO --windows-line-endings='false'


async def create(
    filename: str = typer.Option(
        "",
        "--filename",
        "-f",
        help="Filename, directory, or URL to files identifying the resources to create",
    ),
    dry_run: DryRunStrategy = typer.Option(
        DryRunStrategy.none,
        "--dry-run",
        help=(
            "Must be 'none', 'server', or 'client'. If client strategy, only print "
            "the object that would be sent, without sending it. If server strategy, "
            "submit server-side request without persisting the resource."
        ),
    ),
):
    api = await kr8s.asyncio.api()
    try:
        objs = await objects_from_files(filename, api)
    except Exception as e:
        console.print(f"[red]Error loading objects from {filename}[/red]: {e}")
        raise typer.Exit(1)
    for obj in objs:
        suffix = ""
        try:
            if dry_run == DryRunStrategy.client:
                suffix = " (dry run)"
            elif dry_run == DryRunStrategy.server:
                await obj.create(dry_run=True)
                suffix = " (server dry run)"
            else:
                await obj.create()
        except Exception as e:
            console.print(f"[red]Error creating {obj}[/red]: {e}")
            raise typer.Exit(1)
        console.print(f'[green]{obj.singular} "{obj}" created{suffix}[/green]')
