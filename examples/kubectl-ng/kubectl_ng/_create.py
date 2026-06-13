# SPDX-FileCopyrightText: Copyright (c) 2023-2026, Kr8s Developers (See LICENSE for list)
# SPDX-License-Identifier: BSD 3-Clause License

import typer
from rich.console import Console

import kr8s.asyncio
from kr8s.asyncio.objects import objects_from_files

console = Console()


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
    dry_run: str = typer.Option(
        "none",
        "--dry-run",
        help="Must be 'none' or 'server'. If 'server', print the version of the object that would be sent to the server without actually sending it.",
    ),
):
    api = await kr8s.asyncio.api()
    try:
        objs = await objects_from_files(filename, api)
    except Exception as e:
        console.print(f"[red]Error loading objects from {filename}[/red]: {e}")
        raise typer.Exit(1)
    if dry_run not in ("none", "server"):
        console.print(
            f"[red]error:[/red] Invalid dry-run value: {dry_run}. Must be 'none' or 'server'."
        )
        raise typer.Exit(1)
    dry_run_param = "All" if dry_run == "server" else None
    for obj in objs:
        try:
            await obj.create(dry_run=dry_run_param)
        except Exception as e:
            console.print(f"[red]Error creating {obj}[/red]: {e}")
            raise typer.Exit(1)
        suffix = " (server dry run)" if dry_run == "server" else ""
        console.print(f'[green]{obj.singular} "{obj}" created{suffix} [/green]')
