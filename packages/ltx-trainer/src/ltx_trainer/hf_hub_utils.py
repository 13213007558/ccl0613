import shutil
import tempfile
from pathlib import Path
from typing import List, Optional, Union

import imageio
from huggingface_hub import HfApi, create_repo
from huggingface_hub.utils import are_progress_bars_disabled, disable_progress_bars, enable_progress_bars
from rich.progress import Progress, SpinnerColumn, TextColumn

from ltx_trainer import logger
from ltx_trainer.config import LtxTrainerConfig


def push_to_hub(
    weights_path: Path,
    sampled_videos_paths: Optional[List[Path]],
    config: LtxTrainerConfig,
) -> None:
    """Push the trained LoRA weights to HuggingFace Hub."""
    if not config.hub.hub_model_id:
        logger.warning("⚠️ HuggingFace hub_model_id not specified, skipping push to hub")
        return

    api = HfApi()

    # Save original progress bar state
    original_progress_state = are_progress_bars_disabled()
    disable_progress_bars()  # Disable during our custom progress tracking

    try:
        # Try to create repo if it doesn't exist
        try:
            repo = create_repo(
                repo_id=config.hub.hub_model_id,
                repo_type="model",
                exist_ok=True,  # Don't raise error if repo exists
            )
            repo_id = repo.repo_id
            logger.info(f"🤗 Successfully created HuggingFace model repository at: {repo.url}")
        except Exception as e:
            logger.error(f"❌ Failed to create HuggingFace model repository: {e}")
            return

        # Create a single temporary directory for all files
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)

            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                transient=True,
            ) as progress:
                try:
                    # Copy weights
                    task_copy = progress.add_task("Copying weights...", total=None)
                    weights_dest = temp_path / weights_path.name
                    shutil.copy2(weights_path, weights_dest)
                    progress.update(task_copy, description="✓ Weights copied")

                    # Create model card and save samples
                    task_card = progress.add_task("Creating model card and samples...", total=None)
                    _create_model_card(
                        output_dir=temp_path,
                        videos=sampled_videos_paths,
                        config=config,
                    )
                    progress.update(task_card, description="✓ Model card and samples created")

                    # Upload everything at once
                    task_upload = progress.add_task("Pushing files to HuggingFace Hub...", total=None)
                    api.upload_folder(
                        folder_path=str(temp_path),
                        repo_id=repo_id,
                        repo_type="model",
                    )
                    progress.update(task_upload, description="✓ Files pushed to HuggingFace Hub")
                    logger.info("✅ Successfully pushed files to HuggingFace Hub")

                except Exception as e:
                    logger.error(f"❌ Failed to process and push files to HuggingFace Hub: {e}")
                    raise  # Re-raise to handle in outer try block

    finally:
        # Restore original progress bar state
        if not original_progress_state:
            enable_progress_bars()


def convert_video_to_gif(video_path: Path, output_path: Path) -> None:
    """Convert a video file to GIF format."""
    try:
        # Read the video file
        reader = imageio.get_reader(str(video_path))
        fps = reader.get_meta_data()["fps"]

        # Write GIF file with infinite loop
        writer = imageio.get_writer(
            str(output_path),
            fps=min(fps, 15),  # Cap FPS at 15 for reasonable file size
            loop=0,  # 0 means infinite loop
        )

        for frame in reader:
            writer.append_data(frame)

        writer.close()
        reader.close()
    except Exception as e:
        logger.error(f"Failed to convert video to GIF: {e}")


_HUB_MODEL_ID_PLACEHOLDER = "your-username/your-model-name"
_NO_SAMPLES_PLACEHOLDER = "> _Sample outputs will appear here after training with validation sampling._"


def _sanitize_model_path(model_path: str) -> tuple[str, str]:
    """Return (display_name, link) safe for a public model card.

    Local absolute paths are reduced to their filename so the card does not
    leak private directory structure.  URLs and HuggingFace Hub IDs are
    kept as-is.
    """
    is_url = model_path.startswith(("http://", "https://"))
    if is_url:
        name = model_path.split("/")[-1]
        return name, model_path

    # Local path — only expose the filename
    name = Path(model_path).name
    return name, name


def _render_model_card(
    config: LtxTrainerConfig,
    videos: Optional[List[Path]] = None,
    *,
    sanitize_paths: bool = True,
) -> str:
    """Render the model-card Markdown string from the template + config.

    When *sanitize_paths* is True (the default), local filesystem paths are
    reduced to their filename component so the card does not leak private
    directory structure.
    """
    template_path = Path(__file__).parent.parent.parent / "templates" / "model_card.md"
    template = template_path.read_text()

    # Model name — fall back to a placeholder when hub_model_id is unset
    repo_id = config.hub.hub_model_id or _HUB_MODEL_ID_PLACEHOLDER
    model_name = repo_id.split("/")[-1]

    # Base model
    model_path_str = str(config.model.model_path)
    if sanitize_paths:
        base_model_name, base_model_link = _sanitize_model_path(model_path_str)
    else:
        is_url = model_path_str.startswith(("http://", "https://"))
        base_model_name = model_path_str.split("/")[-1] if is_url else Path(model_path_str).name
        base_model_link = model_path_str

    # Validation prompts text
    validation_prompts = config.validation.prompts
    prompts_text = ""

    # Sample grid (from validation videos)
    grid_text = ""

    if videos and validation_prompts:
        # push_to_hub path: only list prompts whose videos actually exist
        prompts_text = "Example prompts used during validation:\n\n"
        sample_grid: list[str] = []
        cells: list[str] = []

        for i, (prompt, video) in enumerate(zip(validation_prompts, videos, strict=False)):
            if video.exists():
                prompts_text += f"- `{prompt}`\n"
                cell = (
                    f"![example{i + 1}](./samples/sample_{i}.gif)"
                    "<br>"
                    '<details style="max-width: 300px; margin: auto;">'
                    f"<summary>Prompt</summary>"
                    f"{prompt}"
                    "</details>"
                )
                cells.append(cell)

        if cells:
            num_cols = min(4, len(cells))
            num_rows = (len(cells) + num_cols - 1) // num_cols
            for row in range(num_rows):
                start_idx = row * num_cols
                end_idx = min(start_idx + num_cols, len(cells))
                formatted_row = "| " + " | ".join(cells[start_idx:end_idx]) + " |"
                sample_grid.append(formatted_row)
            grid_text = "\n".join(sample_grid)

    elif validation_prompts:
        # dry-run path: list all configured prompts (no videos yet)
        prompts_text = "Example prompts used during validation:\n\n"
        for prompt in validation_prompts:
            prompts_text += f"- `{prompt}`\n"

    if not grid_text:
        grid_text = _NO_SAMPLES_PLACEHOLDER

    training_type = "LoRA fine-tuning" if config.model.training_mode == "lora" else "Full model fine-tuning"

    return template.format(
        base_model=base_model_name,
        base_model_link=base_model_link,
        model_name=model_name,
        training_type=training_type,
        training_steps=config.optimization.steps,
        learning_rate=config.optimization.learning_rate,
        batch_size=config.optimization.batch_size,
        validation_prompts=prompts_text,
        sample_grid=grid_text,
    )


def generate_model_card_dry_run(
    config: LtxTrainerConfig,
    output_path: Optional[Path] = None,
) -> str:
    """Generate a model card locally without pushing to the Hub.

    Reads the same template used by ``push_to_hub``, fills in placeholders
    from *config*, and **sanitizes** local paths so that private directory
    structure is not leaked into the card.

    Returns the rendered Markdown string.  If *output_path* is given the
    content is also written there.
    """
    content = _render_model_card(config, videos=None, sanitize_paths=True)

    if output_path is not None:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(content)
        logger.info(f"📝 Model card preview written to {output_path}")

    return content


def _create_model_card(
    output_dir: Union[str, Path],
    videos: Optional[List[Path]],
    config: LtxTrainerConfig,
) -> Path:
    """Generate and save a model card for the trained model (used by push_to_hub)."""
    output_dir = Path(output_dir)

    # When pushing to hub, do NOT sanitize paths — the caller may want the
    # full URL if model_path happens to be a public URL.  Local paths are
    # still reduced to filenames for cleaner display.
    model_path_str = str(config.model.model_path)
    is_url = model_path_str.startswith(("http://", "https://"))
    sanitize = not is_url

    content = _render_model_card(config, videos=videos, sanitize_paths=sanitize)

    # For push_to_hub we also need to convert videos to GIFs (side-effect)
    if videos and config.validation.prompts:
        samples_dir = output_dir / "samples"
        samples_dir.mkdir(exist_ok=True, parents=True)
        for i, video in enumerate(videos):
            if video.exists():
                gif_path = samples_dir / f"sample_{i}.gif"
                try:
                    convert_video_to_gif(video, gif_path)
                except Exception as e:
                    logger.error(f"Failed to process video {video}: {e}")

    model_card_path = output_dir / "README.md"
    model_card_path.write_text(content)
    return model_card_path
