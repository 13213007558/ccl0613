"""Tests for the HDR IC-LoRA batch run manifest.

These exercise the manifest data model and the batch orchestration
(:func:`ltx_pipelines.hdr_ic_lora._run_batch`) using a fake pipeline and
faked media-IO helpers, so no real model checkpoint or media file is needed.
"""

import json
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

import pytest
import torch

from ltx_pipelines import hdr_ic_lora as hil
from ltx_pipelines.utils import media_io

# ---------------------------------------------------------------------------
# Test doubles
# ---------------------------------------------------------------------------


class _FakeMeta(NamedTuple):
    """Stand-in for ``VideoPixelShape`` (only the fields the CLI reads)."""

    width: int
    height: int
    fps: float


class _FakePipeline:
    """Minimal stand-in for ``HDRICLoraPipeline``.

    Returns a tiny ``[f, h, w, c]`` tensor (content is irrelevant because EXR
    saving is faked) and can be told to raise for specific input stems.
    """

    def __init__(
        self,
        *,
        hdr_transform: str = "logc3",
        reference_downscale_factor: int = 1,
        fail_stems: set[str] | None = None,
    ) -> None:
        self._hdr_transform = hdr_transform
        self._rdf = reference_downscale_factor
        self._fail = fail_stems or set()
        self.calls: list[str] = []

    @property
    def hdr_transform(self) -> str:
        return self._hdr_transform

    @property
    def reference_downscale_factor(self) -> int:
        return self._rdf

    def __call__(self, **kwargs: object) -> torch.Tensor:
        conditioning = kwargs["video_conditioning"]
        path = conditioning[0][0]  # first path/strength pair
        stem = Path(str(path)).stem
        self.calls.append(stem)
        if stem in self._fail:
            raise RuntimeError(f"generation failed for {stem}")
        num_frames = int(kwargs["num_frames"])
        return torch.zeros(num_frames, 2, 2, 3, dtype=torch.float32)


def _make_metadata_fn(
    sizes: dict[str, tuple[int, int, float]],
    fail: set[str] | None = None,
) -> Callable[[str], _FakeMeta]:
    """Build a ``metadata_fn`` mapping input stem -> (width, height, fps)."""
    fail = fail or set()

    def _fn(path: str) -> _FakeMeta:
        stem = Path(path).stem
        if stem in fail:
            raise OSError(f"cannot read metadata for {stem}")
        width, height, fps = sizes[stem]
        return _FakeMeta(width, height, fps)

    return _fn


def _fake_save_exr(tensor: torch.Tensor, file_path: str, half: bool = False) -> None:  # noqa: ARG001
    Path(file_path).touch()


def _fake_encode_mp4(exr_dir: Path, output_mp4: Path, frame_rate: float) -> None:  # noqa: ARG001
    Path(output_mp4).touch()


@pytest.fixture
def executor() -> Iterator[ThreadPoolExecutor]:
    pool = ThreadPoolExecutor(max_workers=2)
    yield pool
    pool.shutdown(wait=True)


@pytest.fixture
def patched_media(monkeypatch: pytest.MonkeyPatch) -> None:
    """Replace EXR/MP4 writers with no-op file touchers."""
    monkeypatch.setattr(media_io, "save_exr_tensor", _fake_save_exr)
    monkeypatch.setattr(media_io, "encode_exr_sequence_to_mp4", _fake_encode_mp4)


def _run(
    *,
    pipeline: _FakePipeline,
    videos: list[Path],
    metadata_fn: Callable[[str], _FakeMeta],
    output_dir: Path,
    executor: ThreadPoolExecutor,
    num_frames: int = 3,
    seed: int = 7,
    skip_mp4: bool = False,
    config: dict[str, object] | None = None,
) -> hil.Manifest:
    return hil._run_batch(
        pipeline=pipeline,
        videos=videos,
        metadata_fn=metadata_fn,
        num_frames=num_frames,
        output_dir=output_dir,
        tiling_config=None,
        seed=seed,
        skip_mp4=skip_mp4,
        exr_half=False,
        high_quality_hdr=False,
        exr_executor=executor,
        config=config or {"run": "test"},
    )


# ---------------------------------------------------------------------------
# Alignment helper
# ---------------------------------------------------------------------------


def test_compute_alignment_pads_and_marks_crop() -> None:
    info = hil.compute_alignment(1920, 1080)
    assert info.aligned_width == 1920
    assert info.aligned_height == 1088  # 1080 rounded up to multiple of 64
    assert info.crop_width == 1920
    assert info.crop_height == 1080
    assert info.cropped is True
    assert info.alignment_divisor == hil.ALIGNMENT_DIVISOR


def test_compute_alignment_already_aligned() -> None:
    info = hil.compute_alignment(1280, 768)
    assert (info.aligned_width, info.aligned_height) == (1280, 768)
    assert (info.crop_width, info.crop_height) == (1280, 768)
    assert info.cropped is False


# ---------------------------------------------------------------------------
# Batch run -- success cases
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("patched_media")
def test_run_batch_success(tmp_path: Path, executor: ThreadPoolExecutor) -> None:
    out = tmp_path / "out"
    videos = [tmp_path / "vid_a.mp4", tmp_path / "vid_b.mp4"]
    meta_fn = _make_metadata_fn({"vid_a": (1920, 1080, 24.0), "vid_b": (1280, 768, 30.0)})
    pipeline = _FakePipeline()

    manifest = _run(pipeline=pipeline, videos=videos, metadata_fn=meta_fn, output_dir=out, executor=executor)

    assert manifest.summary == {"total": 2, "succeeded": 2, "failed": 0}
    assert [e.status for e in manifest.entries] == ["success", "success"]

    first = manifest.entries[0]
    assert first.name == "vid_a"
    assert first.input == str(videos[0])
    assert first.frame_rate == 24.0
    assert first.seed == 7
    assert first.num_frames == 3
    assert first.error is None
    assert first.error_type is None
    assert first.elapsed_seconds >= 0.0

    assert first.alignment is not None
    assert first.alignment.aligned_height == 1088
    assert first.alignment.cropped is True

    assert first.hdr is not None
    assert first.hdr.transform == "logc3"
    assert first.hdr.reference_downscale_factor == 1
    assert first.hdr.high_quality is False

    assert first.outputs is not None
    assert first.outputs.exr_dir == str(out / "vid_a_exr")
    assert len(first.outputs.exr_frames) == 3
    assert all(Path(p).exists() for p in first.outputs.exr_frames)
    assert first.outputs.mp4 == str(out / "vid_a.mp4")
    assert Path(first.outputs.mp4).exists()

    # Second input is already aligned -> no crop.
    assert manifest.entries[1].alignment is not None
    assert manifest.entries[1].alignment.cropped is False


@pytest.mark.usefixtures("patched_media")
def test_run_batch_skip_mp4(tmp_path: Path, executor: ThreadPoolExecutor) -> None:
    out = tmp_path / "out"
    videos = [tmp_path / "vid_a.mp4"]
    meta_fn = _make_metadata_fn({"vid_a": (640, 480, 24.0)})

    manifest = _run(
        pipeline=_FakePipeline(),
        videos=videos,
        metadata_fn=meta_fn,
        output_dir=out,
        executor=executor,
        skip_mp4=True,
    )

    entry = manifest.entries[0]
    assert entry.status == "success"
    assert entry.outputs is not None
    assert entry.outputs.mp4 is None
    assert len(entry.outputs.exr_frames) == 3
    assert all(Path(p).exists() for p in entry.outputs.exr_frames)
    assert not (out / "vid_a.mp4").exists()


# ---------------------------------------------------------------------------
# Batch run -- failures are recorded and the batch continues
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("patched_media")
def test_run_batch_records_generation_failure(tmp_path: Path, executor: ThreadPoolExecutor) -> None:
    out = tmp_path / "out"
    videos = [tmp_path / "vid_ok.mp4", tmp_path / "vid_bad.mp4"]
    meta_fn = _make_metadata_fn({"vid_ok": (1920, 1080, 24.0), "vid_bad": (1920, 1080, 24.0)})
    pipeline = _FakePipeline(fail_stems={"vid_bad"})

    manifest = _run(pipeline=pipeline, videos=videos, metadata_fn=meta_fn, output_dir=out, executor=executor)

    assert manifest.summary == {"total": 2, "succeeded": 1, "failed": 1}
    ok_entry, bad_entry = manifest.entries

    assert ok_entry.status == "success"
    assert bad_entry.status == "failed"
    assert bad_entry.error_type == "RuntimeError"
    assert bad_entry.error is not None
    assert "vid_bad" in bad_entry.error
    # Metadata succeeded, so alignment/HDR were still recorded for the failure.
    assert bad_entry.alignment is not None
    assert bad_entry.hdr is not None
    # No files were produced for the failed input.
    assert bad_entry.outputs == hil.OutputFiles()

    # The batch continued past the failure and attempted both inputs.
    assert pipeline.calls == ["vid_ok", "vid_bad"]


@pytest.mark.usefixtures("patched_media")
def test_run_batch_records_metadata_failure(tmp_path: Path, executor: ThreadPoolExecutor) -> None:
    out = tmp_path / "out"
    videos = [tmp_path / "vid_ok.mp4", tmp_path / "vid_meta_bad.mp4"]
    meta_fn = _make_metadata_fn({"vid_ok": (1920, 1080, 24.0)}, fail={"vid_meta_bad"})
    pipeline = _FakePipeline()

    manifest = _run(pipeline=pipeline, videos=videos, metadata_fn=meta_fn, output_dir=out, executor=executor)

    assert manifest.summary == {"total": 2, "succeeded": 1, "failed": 1}
    bad_entry = manifest.entries[1]
    assert bad_entry.status == "failed"
    assert bad_entry.error_type == "OSError"
    # Metadata reading failed before alignment/frame rate could be resolved.
    assert bad_entry.alignment is None
    assert bad_entry.frame_rate is None
    assert bad_entry.outputs == hil.OutputFiles()

    # The failed-metadata input never reached generation.
    assert pipeline.calls == ["vid_ok"]


# ---------------------------------------------------------------------------
# Serialization round-trip
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("patched_media")
def test_write_manifest_json_round_trip(tmp_path: Path, executor: ThreadPoolExecutor) -> None:
    out = tmp_path / "out"
    videos = [tmp_path / "vid_a.mp4"]
    meta_fn = _make_metadata_fn({"vid_a": (1920, 1080, 24.0)})
    config: dict[str, object] = {"seed": 7, "num_frames": 3, "hdr_transform": "logc3"}

    manifest = _run(
        pipeline=_FakePipeline(),
        videos=videos,
        metadata_fn=meta_fn,
        output_dir=out,
        executor=executor,
        config=config,
    )

    path = out / hil.MANIFEST_FILENAME
    hil.write_manifest(manifest, path)
    assert path.exists()

    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["schema_version"] == hil.MANIFEST_SCHEMA_VERSION
    assert data["summary"] == {"total": 1, "succeeded": 1, "failed": 0}
    assert data["config"] == config
    assert data["output_dir"] == str(out)
    assert "created_at" in data

    entry = data["entries"][0]
    assert entry["status"] == "success"
    assert entry["name"] == "vid_a"
    assert entry["alignment"]["aligned_height"] == 1088
    assert entry["alignment"]["cropped"] is True
    assert entry["hdr"]["transform"] == "logc3"
    assert isinstance(entry["outputs"]["exr_frames"], list)
    assert len(entry["outputs"]["exr_frames"]) == 3
    assert entry["outputs"]["mp4"].endswith("vid_a.mp4")
