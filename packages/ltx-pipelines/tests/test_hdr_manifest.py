"""Tests for HDR IC-LoRA manifest feature.

All heavy dependencies (model loading, CUDA, video I/O) are mocked —
these tests verify manifest data integrity, error resilience, and
file output without requiring GPU or real model checkpoints.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from ltx_pipelines.hdr_manifest import (
    SCHEMA_VERSION,
    AlignmentInfo,
    BatchManifest,
    HdrConfig,
    VideoResult,
    make_manifest,
)


# ---------------------------------------------------------------------------
# Manifest dataclass unit tests
# ---------------------------------------------------------------------------


class TestAlignmentInfo:
    def test_fields(self):
        info = AlignmentInfo(
            original_width=1920,
            original_height=1080,
            gen_width=1920,
            gen_height=1088,
            crop_width=1920,
            crop_height=1080,
        )
        assert info.original_width == 1920
        assert info.gen_height == 1088
        assert info.crop_height == 1080

    def test_frozen(self):
        info = AlignmentInfo(1920, 1080, 1920, 1088, 1920, 1080)
        with pytest.raises(AttributeError):
            info.original_width = 100  # type: ignore[misc]


class TestHdrConfig:
    def test_fields(self):
        cfg = HdrConfig(hdr_transform="logc3", reference_downscale_factor=2)
        assert cfg.hdr_transform == "logc3"
        assert cfg.reference_downscale_factor == 2


class TestVideoResult:
    def test_success_result(self):
        result = VideoResult(
            input_path="/data/video1.mp4",
            status="success",
            alignment=AlignmentInfo(1920, 1080, 1920, 1088, 1920, 1080),
            hdr_config=HdrConfig("logc3", 1),
            num_frames=161,
            frame_rate=24.0,
            seed=42,
            exr_dir="/out/video1_exr",
            mp4_path="/out/video1.mp4",
            error=None,
            elapsed_seconds=120.5,
        )
        assert result.status == "success"
        assert result.alignment.original_width == 1920
        assert result.error is None

    def test_failed_result(self):
        result = VideoResult(
            input_path="/data/broken.mp4",
            status="failed",
            alignment=None,
            hdr_config=HdrConfig("logc3", 1),
            error="RuntimeError: OOM",
        )
        assert result.status == "failed"
        assert result.alignment is None
        assert "OOM" in result.error
        assert result.exr_dir is None
        assert result.mp4_path is None

    def test_failed_with_partial_alignment(self):
        """A video can fail after alignment is computed (pipeline error)."""
        result = VideoResult(
            input_path="/data/video2.mp4",
            status="failed",
            alignment=AlignmentInfo(1280, 720, 1280, 768, 1280, 720),
            hdr_config=HdrConfig("logc3", 1),
            error="RuntimeError: CUDA OOM",
        )
        assert result.alignment is not None
        assert result.alignment.gen_height == 768


class TestBatchManifest:
    @pytest.fixture()
    def sample_manifest(self) -> BatchManifest:
        return make_manifest(
            cli_args={"input": "/data", "output_dir": "/out", "num_frames": 161},
            pipeline_config={"hdr_transform": "logc3", "reference_downscale_factor": 1},
            results=[
                VideoResult(
                    input_path="/data/v1.mp4",
                    status="success",
                    alignment=AlignmentInfo(1920, 1080, 1920, 1088, 1920, 1080),
                    hdr_config=HdrConfig("logc3", 1),
                    num_frames=161,
                    frame_rate=24.0,
                    seed=10,
                    exr_dir="/out/v1_exr",
                    mp4_path="/out/v1.mp4",
                    elapsed_seconds=100.0,
                ),
                VideoResult(
                    input_path="/data/v2.mp4",
                    status="failed",
                    alignment=AlignmentInfo(1280, 720, 1280, 768, 1280, 720),
                    hdr_config=HdrConfig("logc3", 1),
                    error="RuntimeError: boom",
                ),
            ],
        )

    def test_counts(self, sample_manifest: BatchManifest):
        assert sample_manifest.total_videos == 2
        assert sample_manifest.successes == 1
        assert sample_manifest.failures == 1

    def test_schema_version(self, sample_manifest: BatchManifest):
        assert sample_manifest.schema_version == SCHEMA_VERSION

    def test_created_at_is_iso(self, sample_manifest: BatchManifest):
        # Should be parseable ISO format
        from datetime import datetime

        datetime.fromisoformat(sample_manifest.created_at)

    def test_to_json_valid(self, sample_manifest: BatchManifest):
        text = sample_manifest.to_json()
        parsed = json.loads(text)
        assert parsed["schema_version"] == SCHEMA_VERSION
        assert len(parsed["results"]) == 2
        assert parsed["results"][0]["status"] == "success"
        assert parsed["results"][1]["status"] == "failed"

    def test_to_dict_roundtrip(self, sample_manifest: BatchManifest):
        d = sample_manifest.to_dict()
        restored = BatchManifest.from_dict(d)
        assert restored.schema_version == sample_manifest.schema_version
        assert restored.total_videos == sample_manifest.total_videos
        assert restored.results[0].input_path == "/data/v1.mp4"
        assert restored.results[1].error == "RuntimeError: boom"
        assert restored.results[0].alignment.gen_height == 1088

    def test_from_json_roundtrip(self, sample_manifest: BatchManifest):
        text = sample_manifest.to_json()
        restored = BatchManifest.from_json(text)
        assert restored.successes == 1
        assert restored.failures == 1
        assert restored.results[0].hdr_config.hdr_transform == "logc3"

    def test_write_creates_file(self, sample_manifest: BatchManifest, tmp_path: Path):
        manifest_path = tmp_path / "manifest.json"
        sample_manifest.write(manifest_path)
        assert manifest_path.exists()
        text = manifest_path.read_text(encoding="utf-8")
        parsed = json.loads(text)
        assert parsed["results"][0]["alignment"]["original_width"] == 1920

    def test_write_creates_parent_dirs(self, sample_manifest: BatchManifest, tmp_path: Path):
        manifest_path = tmp_path / "sub" / "dir" / "manifest.json"
        sample_manifest.write(manifest_path)
        assert manifest_path.exists()

    def test_empty_manifest(self):
        m = make_manifest(cli_args={}, pipeline_config={}, results=[])
        assert m.total_videos == 0
        assert m.successes == 0
        assert m.failures == 0

    def test_all_failed(self):
        m = make_manifest(
            cli_args={},
            pipeline_config={},
            results=[
                VideoResult(input_path="/a.mp4", status="failed", error="err1"),
                VideoResult(input_path="/b.mp4", status="failed", error="err2"),
            ],
        )
        assert m.successes == 0
        assert m.failures == 2

    def test_alignment_none_serialization(self):
        """alignment=None should serialize as null and round-trip correctly."""
        m = make_manifest(
            cli_args={},
            pipeline_config={},
            results=[VideoResult(input_path="/x.mp4", status="failed", error="e")],
        )
        text = m.to_json()
        parsed = json.loads(text)
        assert parsed["results"][0]["alignment"] is None
        restored = BatchManifest.from_json(text)
        assert restored.results[0].alignment is None


# ---------------------------------------------------------------------------
# _process_single_video tests (mocked pipeline)
# ---------------------------------------------------------------------------


def _make_fake_hdr_tensor(num_frames: int = 5, h: int = 64, w: int = 64, c: int = 3):
    """Create a fake HDR video tensor [f, h, w, c] without CUDA."""
    import torch

    return torch.zeros(num_frames, h, w, c)


class TestProcessSingleVideo:
    """Tests for _process_single_video with mocked pipeline and I/O."""

    @pytest.fixture()
    def mock_pipeline(self):
        pipe = MagicMock()
        pipe.return_value = _make_fake_hdr_tensor()
        pipe.hdr_transform = "logc3"
        pipe.reference_downscale_factor = 1
        return pipe

    @pytest.fixture()
    def alignment(self):
        return AlignmentInfo(64, 64, 64, 64, 64, 64)

    @pytest.fixture()
    def hdr_config(self):
        return HdrConfig("logc3", 1)

    @patch("ltx_pipelines.hdr_ic_lora.torch.cuda")
    @patch("gc.collect")
    def test_success_returns_video_result(
        self, mock_gc, mock_cuda, mock_pipeline, alignment, hdr_config, tmp_path
    ):
        from ltx_pipelines.hdr_ic_lora import _process_single_video

        video_path = tmp_path / "input.mp4"
        video_path.touch()
        output_dir = tmp_path / "output"
        output_dir.mkdir()

        executor = ThreadPoolExecutor(max_workers=1)
        futures: list = []

        # Mock save_exr_tensor and encode_exr_sequence_to_mp4 at source
        with (
            patch("ltx_pipelines.utils.media_io.save_exr_tensor") as mock_save_exr,
            patch("ltx_pipelines.utils.media_io.encode_exr_sequence_to_mp4") as mock_encode_mp4,
        ):
            result = _process_single_video(
                pipeline=mock_pipeline,
                video_path=video_path,
                vid_w=64,
                vid_h=64,
                alignment=alignment,
                hdr_config=hdr_config,
                num_frames=5,
                frame_rate=24.0,
                output_dir=output_dir,
                tiling_config=None,
                seed=42,
                skip_mp4=False,
                exr_half=False,
                exr_executor=executor,
                exr_futures=futures,
                high_quality_hdr=False,
            )

        executor.shutdown(wait=True)

        assert result.status == "success"
        assert result.alignment is alignment
        assert result.hdr_config is hdr_config
        assert result.num_frames == 5
        assert result.frame_rate == 24.0
        assert result.seed == 42
        assert result.exr_dir is not None
        assert result.mp4_path is not None
        assert result.error is None
        assert result.elapsed_seconds > 0

    @patch("ltx_pipelines.hdr_ic_lora.torch.cuda")
    @patch("gc.collect")
    def test_skip_mp4(self, mock_gc, mock_cuda, mock_pipeline, alignment, hdr_config, tmp_path):
        from ltx_pipelines.hdr_ic_lora import _process_single_video

        video_path = tmp_path / "input.mp4"
        video_path.touch()
        output_dir = tmp_path / "output"
        output_dir.mkdir()

        executor = ThreadPoolExecutor(max_workers=1)
        futures: list = []

        with patch("ltx_pipelines.utils.media_io.save_exr_tensor"):
            result = _process_single_video(
                pipeline=mock_pipeline,
                video_path=video_path,
                vid_w=64,
                vid_h=64,
                alignment=alignment,
                hdr_config=hdr_config,
                num_frames=5,
                frame_rate=24.0,
                output_dir=output_dir,
                tiling_config=None,
                seed=10,
                skip_mp4=True,
                exr_half=False,
                exr_executor=executor,
                exr_futures=futures,
            )

        executor.shutdown(wait=True)

        assert result.status == "success"
        assert result.mp4_path is None
        assert result.exr_dir is not None

    def test_pipeline_error_propagates(self, mock_pipeline, alignment, hdr_config, tmp_path):
        """_process_single_video does NOT catch errors — the caller does."""
        from ltx_pipelines.hdr_ic_lora import _process_single_video

        mock_pipeline.side_effect = RuntimeError("CUDA OOM")

        video_path = tmp_path / "input.mp4"
        video_path.touch()
        output_dir = tmp_path / "output"
        output_dir.mkdir()

        executor = ThreadPoolExecutor(max_workers=1)
        futures: list = []

        with pytest.raises(RuntimeError, match="CUDA OOM"):
            _process_single_video(
                pipeline=mock_pipeline,
                video_path=video_path,
                vid_w=64,
                vid_h=64,
                alignment=alignment,
                hdr_config=hdr_config,
                num_frames=5,
                frame_rate=24.0,
                output_dir=output_dir,
                tiling_config=None,
                seed=10,
                skip_mp4=True,
                exr_half=False,
                exr_executor=executor,
                exr_futures=futures,
            )

        executor.shutdown(wait=True)


# ---------------------------------------------------------------------------
# main() loop resilience tests (fully mocked)
# ---------------------------------------------------------------------------


def _make_cli_args(tmp_path: Path, input_dir: Path) -> dict:
    """Build a minimal args namespace matching _build_arg_parser output."""
    return {
        "input": str(input_dir),
        "output_dir": str(tmp_path / "output"),
        "hdr_lora": "/fake/hdr_lora.safetensors",
        "text_embeddings": "/fake/emb.safetensors",
        "distilled_checkpoint_path": "/fake/model.safetensors",
        "spatial_upsampler_path": "/fake/upsampler.safetensors",
        "num_frames": 5,
        "spatial_tile": 1280,
        "skip_mp4": True,
        "exr_half": False,
        "seed": 42,
        "offload_mode": "none",
        "high_quality": False,
    }


class TestMainLoopResilience:
    """Test that main() handles per-video failures gracefully."""

    @patch("ltx_pipelines.hdr_ic_lora.HDRICLoraPipeline")
    @patch("ltx_pipelines.utils.media_io.get_videostream_metadata")
    @patch("ltx_pipelines.hdr_ic_lora._process_single_video")
    @patch("ltx_pipelines.hdr_ic_lora._collect_videos")
    @patch("sys.argv", ["hdr_ic_lora"])
    def test_one_failure_does_not_stop_batch(
        self,
        mock_collect,
        mock_process,
        mock_meta,
        mock_pipeline_cls,
        tmp_path,
    ):
        from types import SimpleNamespace

        from ltx_pipelines.hdr_ic_lora import main

        input_dir = tmp_path / "input"
        input_dir.mkdir()
        v1 = input_dir / "good.mp4"
        v2 = input_dir / "bad.mp4"
        v1.touch()
        v2.touch()

        mock_collect.return_value = [v1, v2]
        mock_meta.return_value = SimpleNamespace(width=1920, height=1080, fps=24.0, frames=161)

        # Mock pipeline instance
        pipe = MagicMock()
        pipe.hdr_transform = "logc3"
        pipe.reference_downscale_factor = 1
        mock_pipeline_cls.return_value = pipe

        alignment = AlignmentInfo(1920, 1080, 1920, 1088, 1920, 1080)
        hdr_cfg = HdrConfig("logc3", 1)

        success_result = VideoResult(
            input_path=str(v1.resolve()),
            status="success",
            alignment=alignment,
            hdr_config=hdr_cfg,
            num_frames=5,
            frame_rate=24.0,
            seed=42,
            exr_dir=str(tmp_path / "output" / "good_exr"),
            mp4_path=None,
            elapsed_seconds=50.0,
        )

        call_count = [0]

        def side_effect(**kwargs):
            call_count[0] += 1
            if call_count[0] == 1:
                return success_result
            raise RuntimeError("CUDA OOM on video 2")

        mock_process.side_effect = side_effect

        # Patch argparse to return our args
        cli_args = _make_cli_args(tmp_path, input_dir)
        with patch("ltx_pipelines.hdr_ic_lora._build_arg_parser") as mock_parser:
            mock_parser.return_value.parse_args.return_value = SimpleNamespace(**cli_args)
            main()

        # Verify manifest was written
        manifest_path = Path(cli_args["output_dir"]) / "manifest.json"
        assert manifest_path.exists()

        manifest = BatchManifest.from_json(manifest_path.read_text())
        assert manifest.total_videos == 2
        assert manifest.successes == 1
        assert manifest.failures == 1

        failed = [r for r in manifest.results if r.status == "failed"]
        assert len(failed) == 1
        assert "CUDA OOM" in failed[0].error
        assert failed[0].alignment is not None  # alignment captured before failure

    @patch("ltx_pipelines.hdr_ic_lora.HDRICLoraPipeline")
    @patch("ltx_pipelines.utils.media_io.get_videostream_metadata")
    @patch("ltx_pipelines.hdr_ic_lora._process_single_video")
    @patch("ltx_pipelines.hdr_ic_lora._collect_videos")
    @patch("sys.argv", ["hdr_ic_lora"])
    def test_metadata_failure_recorded(
        self,
        mock_collect,
        mock_process,
        mock_meta,
        mock_pipeline_cls,
        tmp_path,
    ):
        from types import SimpleNamespace

        from ltx_pipelines.hdr_ic_lora import main

        input_dir = tmp_path / "input"
        input_dir.mkdir()
        v1 = input_dir / "corrupt.mp4"
        v1.touch()

        mock_collect.return_value = [v1]
        mock_meta.side_effect = RuntimeError("Cannot read video metadata")

        pipe = MagicMock()
        pipe.hdr_transform = "logc3"
        pipe.reference_downscale_factor = 1
        mock_pipeline_cls.return_value = pipe

        cli_args = _make_cli_args(tmp_path, input_dir)
        with patch("ltx_pipelines.hdr_ic_lora._build_arg_parser") as mock_parser:
            mock_parser.return_value.parse_args.return_value = SimpleNamespace(**cli_args)
            main()

        manifest_path = Path(cli_args["output_dir"]) / "manifest.json"
        assert manifest_path.exists()

        manifest = BatchManifest.from_json(manifest_path.read_text())
        assert manifest.total_videos == 1
        assert manifest.failures == 1
        assert manifest.successes == 0

        failed = manifest.results[0]
        assert failed.status == "failed"
        assert failed.alignment is None  # metadata failed, no alignment
        assert "Cannot read video metadata" in failed.error

        # _process_single_video should NOT have been called
        mock_process.assert_not_called()

    @patch("ltx_pipelines.hdr_ic_lora.HDRICLoraPipeline")
    @patch("ltx_pipelines.utils.media_io.get_videostream_metadata")
    @patch("ltx_pipelines.hdr_ic_lora._process_single_video")
    @patch("ltx_pipelines.hdr_ic_lora._collect_videos")
    @patch("sys.argv", ["hdr_ic_lora"])
    def test_all_success(
        self,
        mock_collect,
        mock_process,
        mock_meta,
        mock_pipeline_cls,
        tmp_path,
    ):
        from types import SimpleNamespace

        from ltx_pipelines.hdr_ic_lora import main

        input_dir = tmp_path / "input"
        input_dir.mkdir()
        v1 = input_dir / "a.mp4"
        v2 = input_dir / "b.mp4"
        v1.touch()
        v2.touch()

        mock_collect.return_value = [v1, v2]
        mock_meta.return_value = SimpleNamespace(width=1280, height=720, fps=30.0, frames=161)

        pipe = MagicMock()
        pipe.hdr_transform = "logc3"
        pipe.reference_downscale_factor = 1
        mock_pipeline_cls.return_value = pipe

        alignment = AlignmentInfo(1280, 720, 1280, 768, 1280, 720)
        hdr_cfg = HdrConfig("logc3", 1)

        mock_process.side_effect = [
            VideoResult(
                input_path=str(v1.resolve()),
                status="success",
                alignment=alignment,
                hdr_config=hdr_cfg,
                num_frames=5,
                frame_rate=30.0,
                seed=42,
                exr_dir=str(tmp_path / "output" / "a_exr"),
                mp4_path=None,
                elapsed_seconds=50.0,
            ),
            VideoResult(
                input_path=str(v2.resolve()),
                status="success",
                alignment=alignment,
                hdr_config=hdr_cfg,
                num_frames=5,
                frame_rate=30.0,
                seed=42,
                exr_dir=str(tmp_path / "output" / "b_exr"),
                mp4_path=None,
                elapsed_seconds=45.0,
            ),
        ]

        cli_args = _make_cli_args(tmp_path, input_dir)
        with patch("ltx_pipelines.hdr_ic_lora._build_arg_parser") as mock_parser:
            mock_parser.return_value.parse_args.return_value = SimpleNamespace(**cli_args)
            main()

        manifest_path = Path(cli_args["output_dir"]) / "manifest.json"
        manifest = BatchManifest.from_json(manifest_path.read_text())
        assert manifest.total_videos == 2
        assert manifest.successes == 2
        assert manifest.failures == 0

    @patch("ltx_pipelines.hdr_ic_lora.HDRICLoraPipeline")
    @patch("ltx_pipelines.utils.media_io.get_videostream_metadata")
    @patch("ltx_pipelines.hdr_ic_lora._process_single_video")
    @patch("ltx_pipelines.hdr_ic_lora._collect_videos")
    @patch("sys.argv", ["hdr_ic_lora"])
    def test_manifest_contains_pipeline_config(
        self,
        mock_collect,
        mock_process,
        mock_meta,
        mock_pipeline_cls,
        tmp_path,
    ):
        from types import SimpleNamespace

        from ltx_pipelines.hdr_ic_lora import main

        input_dir = tmp_path / "input"
        input_dir.mkdir()
        v1 = input_dir / "v.mp4"
        v1.touch()

        mock_collect.return_value = [v1]
        mock_meta.return_value = SimpleNamespace(width=640, height=480, fps=24.0, frames=33)

        pipe = MagicMock()
        pipe.hdr_transform = "logc3"
        pipe.reference_downscale_factor = 2
        mock_pipeline_cls.return_value = pipe

        mock_process.return_value = VideoResult(
            input_path=str(v1.resolve()),
            status="success",
            alignment=AlignmentInfo(640, 480, 640, 512, 640, 480),
            hdr_config=HdrConfig("logc3", 2),
            num_frames=5,
            frame_rate=24.0,
            seed=42,
            exr_dir=str(tmp_path / "output" / "v_exr"),
            mp4_path=None,
            elapsed_seconds=30.0,
        )

        cli_args = _make_cli_args(tmp_path, input_dir)
        with patch("ltx_pipelines.hdr_ic_lora._build_arg_parser") as mock_parser:
            mock_parser.return_value.parse_args.return_value = SimpleNamespace(**cli_args)
            main()

        manifest_path = Path(cli_args["output_dir"]) / "manifest.json"
        manifest = BatchManifest.from_json(manifest_path.read_text())

        assert manifest.pipeline_config["hdr_lora"] == "/fake/hdr_lora.safetensors"
        assert manifest.pipeline_config["high_quality"] is False

    @patch("ltx_pipelines.hdr_ic_lora.HDRICLoraPipeline")
    @patch("ltx_pipelines.hdr_ic_lora._collect_videos")
    @patch("sys.argv", ["hdr_ic_lora"])
    def test_empty_input_no_manifest(
        self,
        mock_collect,
        mock_pipeline_cls,
        tmp_path,
    ):
        """When no videos are found, main() returns early without writing a manifest."""
        from types import SimpleNamespace

        from ltx_pipelines.hdr_ic_lora import main

        input_dir = tmp_path / "input"
        input_dir.mkdir()

        mock_collect.return_value = []

        cli_args = _make_cli_args(tmp_path, input_dir)
        with patch("ltx_pipelines.hdr_ic_lora._build_arg_parser") as mock_parser:
            mock_parser.return_value.parse_args.return_value = SimpleNamespace(**cli_args)
            main()

        manifest_path = Path(cli_args["output_dir"]) / "manifest.json"
        assert not manifest_path.exists()
