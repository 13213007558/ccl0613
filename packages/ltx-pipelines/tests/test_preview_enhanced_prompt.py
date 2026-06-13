"""Tests for the ``--preview-enhanced-prompt`` capability of the main TI2Vid two-stage CLI.

These tests use mocks to prove that the preview path produces the enhanced prompt and exits
*without* entering diffusion or decoding.
"""

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from ltx_pipelines import ti2vid_two_stages
from ltx_pipelines.utils import blocks
from ltx_pipelines.utils.blocks import PromptEncoder
from ltx_pipelines.utils.constants import LTX_2_3_PARAMS
from ltx_pipelines.utils.types import OffloadMode


def test_preview_enhanced_prompt_only_builds_text_encoder(monkeypatch: pytest.MonkeyPatch) -> None:
    """``PromptEncoder.preview_enhanced_prompt`` must only build the text encoder.

    It must never build the embeddings processor, which is the gateway to the diffusion stages.
    """
    encoder = object.__new__(PromptEncoder)
    encoder._offload_mode = OffloadMode.NONE
    encoder._gemma_root = "/fake/gemma"
    encoder._checkpoint_path = "/fake/checkpoint.safetensors"
    embeddings_processor_builder = MagicMock()
    encoder._embeddings_processor_builder = embeddings_processor_builder

    sentinel_text_encoder = object()

    @contextmanager
    def fake_text_encoder_ctx() -> Iterator[object]:
        yield sentinel_text_encoder

    monkeypatch.setattr(encoder, "_text_encoder_ctx", fake_text_encoder_ctx)

    captured: dict[str, object] = {}

    def fake_generate(text_encoder: object, prompt: str, image_path: str | None, seed: int) -> str:
        captured["text_encoder"] = text_encoder
        captured["prompt"] = prompt
        captured["image_path"] = image_path
        captured["seed"] = seed
        return f"ENH::{prompt}::{image_path}::{seed}"

    monkeypatch.setattr(blocks, "generate_enhanced_prompt", fake_generate)

    result = encoder.preview_enhanced_prompt("a cat playing piano", image_path=None, seed=7)

    assert result == "ENH::a cat playing piano::None::7"
    assert captured["text_encoder"] is sentinel_text_encoder
    assert captured["prompt"] == "a cat playing piano"
    assert captured["image_path"] is None
    assert captured["seed"] == 7
    # The embeddings processor (and therefore everything downstream) must never be built.
    embeddings_processor_builder.build.assert_not_called()


@pytest.fixture
def cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """Build temp model assets + a mocked pipeline, return base argv and the mocks for assertions."""
    checkpoint = tmp_path / "model.safetensors"
    checkpoint.write_bytes(b"\x00")
    gemma_root = tmp_path / "gemma"
    gemma_root.mkdir()
    upsampler = tmp_path / "upsampler.safetensors"
    upsampler.write_bytes(b"\x00")
    distilled_lora = tmp_path / "distilled_lora.safetensors"
    distilled_lora.write_bytes(b"\x00")
    output_path = tmp_path / "out.mp4"

    # detect_params reads the checkpoint metadata; pin it so the (fake) checkpoint is never parsed.
    monkeypatch.setattr(ti2vid_two_stages, "detect_params", lambda _checkpoint: LTX_2_3_PARAMS)

    fake_pipeline = MagicMock(name="pipeline_instance")
    pipeline_class = MagicMock(name="TI2VidTwoStagesPipeline", return_value=fake_pipeline)
    monkeypatch.setattr(ti2vid_two_stages, "TI2VidTwoStagesPipeline", pipeline_class)

    encode_video = MagicMock(name="encode_video")
    monkeypatch.setattr(ti2vid_two_stages, "encode_video", encode_video)

    argv = [
        "ti2vid_two_stages",
        "--checkpoint-path",
        str(checkpoint),
        "--gemma-root",
        str(gemma_root),
        "--spatial-upsampler-path",
        str(upsampler),
        "--distilled-lora",
        str(distilled_lora),
        "--prompt",
        "a cat playing piano",
        "--output-path",
        str(output_path),
    ]
    return SimpleNamespace(
        argv=argv,
        output_path=output_path,
        pipeline=fake_pipeline,
        encode_video=encode_video,
    )


def test_main_preview_short_circuits_before_diffusion(
    cli: SimpleNamespace,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Preview mode prints the enhanced prompt and never runs generation or decoding."""
    cli.pipeline.prompt_encoder.preview_enhanced_prompt.return_value = "ENHANCED_OUTPUT_XYZ"
    monkeypatch.setattr(sys, "argv", [*cli.argv, "--enhance-prompt", "--preview-enhanced-prompt"])

    ti2vid_two_stages.main()

    cli.pipeline.prompt_encoder.preview_enhanced_prompt.assert_called_once_with(
        "a cat playing piano",
        image_path=None,
        seed=LTX_2_3_PARAMS.seed,
    )
    # The pipeline itself (its __call__, i.e. diffusion + decoding) must never run.
    cli.pipeline.assert_not_called()
    cli.encode_video.assert_not_called()
    assert not cli.output_path.exists()
    assert "ENHANCED_OUTPUT_XYZ" in capsys.readouterr().out


def test_main_preview_requires_enhance_prompt(
    cli: SimpleNamespace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``--preview-enhanced-prompt`` without ``--enhance-prompt`` errors before doing any work."""
    monkeypatch.setattr(sys, "argv", [*cli.argv, "--preview-enhanced-prompt"])

    with pytest.raises(SystemExit):
        ti2vid_two_stages.main()

    cli.pipeline.prompt_encoder.preview_enhanced_prompt.assert_not_called()
    cli.pipeline.assert_not_called()
    cli.encode_video.assert_not_called()
