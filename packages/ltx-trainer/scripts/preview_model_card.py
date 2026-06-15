#!/usr/bin/env python

"""
Preview the Hugging Face model card locally without pushing to the Hub.

Reads the training YAML config, validates it, and renders the model-card
template with sanitized paths (local absolute paths are reduced to filenames
so private directory structure is not leaked).

Basic usage:
    python scripts/preview_model_card.py CONFIG_PATH

Write rendered card to a file:
    python scripts/preview_model_card.py CONFIG_PATH --output card_preview.md
"""

from pathlib import Path

import typer
import yaml

from ltx_trainer.config import LtxTrainerConfig
from ltx_trainer.hf_hub_utils import generate_model_card_dry_run

app = typer.Typer(
    pretty_exceptions_enable=False,
    no_args_is_help=True,
    help="Preview the Hugging Face model card locally (dry-run, no push).",
)


@app.command()
def main(
    config_path: str = typer.Argument(..., help="Path to YAML configuration file"),
    output: Path | None = typer.Option(
        None,
        "--output",
        "-o",
        help="Write the rendered card to this file (in addition to stdout)",
    ),
) -> None:
    """Render a model card from a training config without pushing to the Hub."""
    config_path = Path(config_path)
    if not config_path.exists():
        typer.echo(f"Error: Configuration file {config_path} does not exist.")
        raise typer.Exit(code=1)

    with open(config_path, "r") as file:
        config_data = yaml.safe_load(file)

    try:
        trainer_config = LtxTrainerConfig(**config_data)
    except Exception as e:
        typer.echo(f"Error: Invalid configuration data: {e}")
        raise typer.Exit(code=1) from e

    content = generate_model_card_dry_run(trainer_config, output_path=output)
    typer.echo(content)


if __name__ == "__main__":
    app()
