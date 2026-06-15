"""Tests for the preprocessing reuse/recompute/skip summary feature.

Uses monkeypatch to avoid loading real models or processing real data.
"""

from __future__ import annotations

import contextlib
from typing import Any

import pytest

from process_dataset import PreprocessStats, PreprocessSummary, preprocess_dataset


# ---------------------------------------------------------------------------
# PreprocessStats dataclass
# ---------------------------------------------------------------------------


class TestPreprocessStats:
    def test_defaults(self) -> None:
        stats = PreprocessStats()
        assert stats.total == 0
        assert stats.recomputed == 0
        assert stats.reused == 0
        assert stats.skipped == 0

    def test_custom_values(self) -> None:
        stats = PreprocessStats(total=10, recomputed=3, reused=5, skipped=2)
        assert stats.total == 10
        assert stats.recomputed == 3
        assert stats.reused == 5
        assert stats.skipped == 2


# ---------------------------------------------------------------------------
# PreprocessSummary
# ---------------------------------------------------------------------------


class TestPreprocessSummary:
    def test_add_and_stages(self) -> None:
        summary = PreprocessSummary()
        stats = PreprocessStats(total=5, recomputed=5)
        summary.add("Caption Embeddings", stats)
        assert "Caption Embeddings" in summary.stages
        assert summary.stages["Caption Embeddings"] is stats

    def test_display_empty(self, capsys: pytest.CaptureFixture[str]) -> None:
        summary = PreprocessSummary()
        summary.display()
        captured = capsys.readouterr()
        assert captured.out == ""

    def test_display_with_data(self, capsys: pytest.CaptureFixture[str]) -> None:
        summary = PreprocessSummary()
        summary.add("Caption Embeddings", PreprocessStats(total=10, recomputed=3, reused=7))
        summary.add("Video Latents", PreprocessStats(total=10, recomputed=10))
        summary.display()
        captured = capsys.readouterr()
        assert "Preprocessing Summary" in captured.out
        assert "Caption Embeddings" in captured.out
        assert "Video Latents" in captured.out
        assert "10" in captured.out
        assert "3" in captured.out
        assert "7" in captured.out

    def test_display_with_skipped(self, capsys: pytest.CaptureFixture[str]) -> None:
        summary = PreprocessSummary()
        summary.add("Video Latents", PreprocessStats(total=10, recomputed=8, reused=0, skipped=2))
        summary.display()
        captured = capsys.readouterr()
        assert "Skipped" in captured.out
        assert "2" in captured.out


# ---------------------------------------------------------------------------
# Helpers for monkeypatching preprocess_dataset
# ---------------------------------------------------------------------------

_DEFAULT_ARGS: dict[str, Any] = {
    "dataset_file": "/fake/dataset.json",
    "caption_column": "caption",
    "video_column": "media_path",
    "resolution_buckets": [(25, 768, 768)],
    "batch_size": 1,
    "output_dir": "/fake/output",
    "lora_trigger": None,
    "vae_tiling": False,
    "decode": False,
    "model_path": "/fake/model.safetensors",
    "text_encoder_path": "/fake/gemma",
    "device": "cuda",
}


def _noop_context(*args: Any, **kwargs: Any) -> contextlib.AbstractContextManager:  # noqa: ARG001
    """Replacement for free_gpu_memory_context that does nothing."""
    return contextlib.nullcontext()


def _noop_validate(path: str) -> None:  # noqa: ARG001
    """Replacement for _validate_dataset_file that does nothing."""


def _patch_common(monkeypatch: pytest.MonkeyPatch) -> None:
    """Patch free_gpu_memory_context and _validate_dataset_file for all tests."""
    monkeypatch.setattr("process_dataset.free_gpu_memory_context", _noop_context)
    monkeypatch.setattr("process_dataset._validate_dataset_file", _noop_validate)


# ---------------------------------------------------------------------------
# preprocess_dataset — first run (all recomputed)
# ---------------------------------------------------------------------------


class TestFirstRun:
    def test_all_recomputed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _patch_common(monkeypatch)

        caption_stats = PreprocessStats(total=10, recomputed=10, reused=0)
        video_stats = PreprocessStats(total=10, recomputed=10, reused=0)

        monkeypatch.setattr("process_dataset.compute_captions_embeddings", lambda **kw: caption_stats)
        monkeypatch.setattr("process_dataset.compute_latents", lambda **kw: video_stats)

        summary = preprocess_dataset(**_DEFAULT_ARGS)

        assert summary.stages["Caption Embeddings"] == caption_stats
        assert summary.stages["Video Latents"] == video_stats
        assert "Reference Latents" not in summary.stages

    def test_all_recomputed_with_audio(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _patch_common(monkeypatch)

        caption_stats = PreprocessStats(total=10, recomputed=10, reused=0)
        video_stats = PreprocessStats(total=10, recomputed=10, reused=0, skipped=2)

        monkeypatch.setattr("process_dataset.compute_captions_embeddings", lambda **kw: caption_stats)
        monkeypatch.setattr("process_dataset.compute_latents", lambda **kw: video_stats)

        summary = preprocess_dataset(**{**_DEFAULT_ARGS, "with_audio": True})

        assert summary.stages["Video Latents"].skipped == 2


# ---------------------------------------------------------------------------
# preprocess_dataset — second run (all reused)
# ---------------------------------------------------------------------------


class TestSecondRun:
    def test_all_reused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _patch_common(monkeypatch)

        caption_stats = PreprocessStats(total=10, recomputed=0, reused=10)
        video_stats = PreprocessStats(total=10, recomputed=0, reused=10)

        monkeypatch.setattr("process_dataset.compute_captions_embeddings", lambda **kw: caption_stats)
        monkeypatch.setattr("process_dataset.compute_latents", lambda **kw: video_stats)

        summary = preprocess_dataset(**_DEFAULT_ARGS)

        assert summary.stages["Caption Embeddings"].reused == 10
        assert summary.stages["Caption Embeddings"].recomputed == 0
        assert summary.stages["Video Latents"].reused == 10
        assert summary.stages["Video Latents"].recomputed == 0


# ---------------------------------------------------------------------------
# preprocess_dataset — partial reuse
# ---------------------------------------------------------------------------


class TestPartialReuse:
    def test_mixed_recompute_and_reuse(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _patch_common(monkeypatch)

        caption_stats = PreprocessStats(total=10, recomputed=3, reused=7)
        video_stats = PreprocessStats(total=10, recomputed=5, reused=5)

        monkeypatch.setattr("process_dataset.compute_captions_embeddings", lambda **kw: caption_stats)
        monkeypatch.setattr("process_dataset.compute_latents", lambda **kw: video_stats)

        summary = preprocess_dataset(**_DEFAULT_ARGS)

        assert summary.stages["Caption Embeddings"].recomputed == 3
        assert summary.stages["Caption Embeddings"].reused == 7
        assert summary.stages["Video Latents"].recomputed == 5
        assert summary.stages["Video Latents"].reused == 5


# ---------------------------------------------------------------------------
# preprocess_dataset — --overwrite forces all recomputed
# ---------------------------------------------------------------------------


class TestOverwrite:
    def test_overwrite_all_recomputed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _patch_common(monkeypatch)

        caption_stats = PreprocessStats(total=10, recomputed=10, reused=0)
        video_stats = PreprocessStats(total=10, recomputed=10, reused=0)

        received_kwargs: dict[str, dict] = {}

        def fake_captions(**kw: Any) -> PreprocessStats:
            received_kwargs["captions"] = kw
            return caption_stats

        def fake_latents(**kw: Any) -> PreprocessStats:
            received_kwargs["latents"] = kw
            return video_stats

        monkeypatch.setattr("process_dataset.compute_captions_embeddings", fake_captions)
        monkeypatch.setattr("process_dataset.compute_latents", fake_latents)

        summary = preprocess_dataset(**{**_DEFAULT_ARGS, "overwrite": True})

        assert received_kwargs["captions"]["overwrite"] is True
        assert received_kwargs["latents"]["overwrite"] is True
        assert summary.stages["Caption Embeddings"].recomputed == 10
        assert summary.stages["Video Latents"].recomputed == 10

    def test_overwrite_semantics_unchanged(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Verify that overwrite=True is passed through to both sub-functions."""
        _patch_common(monkeypatch)

        received: list[bool] = []

        def fake_captions(**kw: Any) -> PreprocessStats:
            received.append(kw["overwrite"])
            return PreprocessStats(total=1, recomputed=1)

        def fake_latents(**kw: Any) -> PreprocessStats:
            received.append(kw["overwrite"])
            return PreprocessStats(total=1, recomputed=1)

        monkeypatch.setattr("process_dataset.compute_captions_embeddings", fake_captions)
        monkeypatch.setattr("process_dataset.compute_latents", fake_latents)

        preprocess_dataset(**{**_DEFAULT_ARGS, "overwrite": False})
        assert all(v is False for v in received)

        received.clear()
        preprocess_dataset(**{**_DEFAULT_ARGS, "overwrite": True})
        assert all(v is True for v in received)


# ---------------------------------------------------------------------------
# preprocess_dataset — reference column
# ---------------------------------------------------------------------------


class TestReferenceColumn:
    def test_reference_latents_tracked(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _patch_common(monkeypatch)

        caption_stats = PreprocessStats(total=10, recomputed=10)
        video_stats = PreprocessStats(total=10, recomputed=10)
        ref_stats = PreprocessStats(total=10, recomputed=4, reused=6)

        call_count = {"latents": 0}

        def fake_captions(**kw: Any) -> PreprocessStats:
            return caption_stats

        def fake_latents(**kw: Any) -> PreprocessStats:
            call_count["latents"] += 1
            if call_count["latents"] == 1:
                return video_stats
            return ref_stats

        monkeypatch.setattr("process_dataset.compute_captions_embeddings", fake_captions)
        monkeypatch.setattr("process_dataset.compute_latents", fake_latents)

        summary = preprocess_dataset(
            **{**_DEFAULT_ARGS, "reference_column": "ref_path"}
        )

        assert "Reference Latents" in summary.stages
        assert summary.stages["Reference Latents"].recomputed == 4
        assert summary.stages["Reference Latents"].reused == 6
        assert call_count["latents"] == 2

    def test_reference_downscale_validation(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Multiple buckets + downscale > 1 should raise."""
        _patch_common(monkeypatch)

        monkeypatch.setattr(
            "process_dataset.compute_captions_embeddings",
            lambda **kw: PreprocessStats(total=1, recomputed=1),
        )
        monkeypatch.setattr(
            "process_dataset.compute_latents",
            lambda **kw: PreprocessStats(total=1, recomputed=1),
        )

        with pytest.raises(ValueError, match="single resolution bucket"):
            preprocess_dataset(
                **{
                    **_DEFAULT_ARGS,
                    "resolution_buckets": [(25, 768, 768), (49, 512, 512)],
                    "reference_column": "ref_path",
                    "reference_downscale_factor": 2,
                }
            )


# ---------------------------------------------------------------------------
# preprocess_dataset — audio
# ---------------------------------------------------------------------------


class TestAudio:
    def test_audio_skip_count_propagated(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _patch_common(monkeypatch)

        caption_stats = PreprocessStats(total=10, recomputed=10)
        # 3 videos had no audio track
        video_stats = PreprocessStats(total=10, recomputed=10, reused=0, skipped=3)

        monkeypatch.setattr("process_dataset.compute_captions_embeddings", lambda **kw: caption_stats)
        monkeypatch.setattr("process_dataset.compute_latents", lambda **kw: video_stats)

        summary = preprocess_dataset(**{**_DEFAULT_ARGS, "with_audio": True})

        assert summary.stages["Video Latents"].skipped == 3


# ---------------------------------------------------------------------------
# preprocess_dataset — full pipeline with all stages
# ---------------------------------------------------------------------------


class TestFullPipeline:
    def test_all_stages_present(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _patch_common(monkeypatch)

        caption_stats = PreprocessStats(total=20, recomputed=5, reused=15)
        video_stats = PreprocessStats(total=20, recomputed=8, reused=10, skipped=2)
        ref_stats = PreprocessStats(total=20, recomputed=20, reused=0)

        call_count = {"latents": 0}

        def fake_captions(**kw: Any) -> PreprocessStats:
            return caption_stats

        def fake_latents(**kw: Any) -> PreprocessStats:
            call_count["latents"] += 1
            return video_stats if call_count["latents"] == 1 else ref_stats

        monkeypatch.setattr("process_dataset.compute_captions_embeddings", fake_captions)
        monkeypatch.setattr("process_dataset.compute_latents", fake_latents)

        summary = preprocess_dataset(
            **{
                **_DEFAULT_ARGS,
                "reference_column": "ref_path",
                "with_audio": True,
            }
        )

        assert len(summary.stages) == 3
        assert list(summary.stages.keys()) == [
            "Caption Embeddings",
            "Video Latents",
            "Reference Latents",
        ]

    def test_return_value_is_summary(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _patch_common(monkeypatch)

        monkeypatch.setattr(
            "process_dataset.compute_captions_embeddings",
            lambda **kw: PreprocessStats(total=1, recomputed=1),
        )
        monkeypatch.setattr(
            "process_dataset.compute_latents",
            lambda **kw: PreprocessStats(total=1, recomputed=1),
        )

        result = preprocess_dataset(**_DEFAULT_ARGS)
        assert isinstance(result, PreprocessSummary)
