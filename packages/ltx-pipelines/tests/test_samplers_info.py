"""Tests for the sampler-info display feature.

Covers:
* :class:`SamplerPreset` dataclass
* :func:`format_sampler_presets` formatting
* ``TI2VidTwoStagesHQPipeline.sampler_info()`` sigma computation
* ``--show-sampler-info`` CLI flag parsing
* ``main()`` integration (mocked pipeline, no model loading)
"""

from __future__ import annotations

import logging
from unittest.mock import MagicMock, patch

import pytest
import torch

from ltx_core.components.schedulers import LTX2Scheduler
from ltx_core.types import VideoLatentShape, VideoPixelShape
from ltx_pipelines.utils.constants import STAGE_2_DISTILLED_SIGMA_VALUES
from ltx_pipelines.utils.samplers_info import SamplerPreset, format_sampler_presets


# ---------------------------------------------------------------------------
# SamplerPreset dataclass
# ---------------------------------------------------------------------------


class TestSamplerPreset:
    def test_fields_accessible(self):
        preset = SamplerPreset(
            name="res_2s",
            stepper="Res2sDiffusionStep",
            loop="res2s_audio_video_denoising_loop",
            num_steps=3,
            sigmas=[0.9094, 0.725, 0.4219, 0.0],
        )
        assert preset.name == "res_2s"
        assert preset.stepper == "Res2sDiffusionStep"
        assert preset.num_steps == 3
        assert len(preset.sigmas) == 4
        assert preset.extra == {}

    def test_extra_params(self):
        preset = SamplerPreset(
            name="euler",
            stepper="EulerDiffusionStep",
            loop="euler_denoising_loop",
            num_steps=10,
            sigmas=[],
            extra={"eta": 0.5, "scheduler": "LTX2Scheduler"},
        )
        assert preset.extra["eta"] == 0.5
        assert preset.extra["scheduler"] == "LTX2Scheduler"

    def test_frozen(self):
        preset = SamplerPreset(
            name="x", stepper="y", loop="z", num_steps=1, sigmas=[1.0, 0.0]
        )
        with pytest.raises(AttributeError):
            preset.name = "other"  # type: ignore[misc]


# ---------------------------------------------------------------------------
# format_sampler_presets
# ---------------------------------------------------------------------------


class TestFormatSamplerPresets:
    def test_contains_stage_labels_and_sampler_names(self):
        presets = {
            "Stage 1": SamplerPreset(
                name="res_2s",
                stepper="Res2sDiffusionStep",
                loop="res2s_audio_video_denoising_loop",
                num_steps=3,
                sigmas=[0.9094, 0.725, 0.4219, 0.0],
                extra={"eta": 0.5},
            ),
            "Stage 2": SamplerPreset(
                name="res_2s",
                stepper="Res2sDiffusionStep",
                loop="res2s_audio_video_denoising_loop",
                num_steps=3,
                sigmas=[0.9094, 0.725, 0.4219, 0.0],
                extra={"eta": 0.5},
            ),
        }
        output = format_sampler_presets(presets)

        assert "Stage 1" in output
        assert "Stage 2" in output
        assert "res_2s" in output
        assert "Res2sDiffusionStep" in output
        assert "res2s_audio_video_denoising_loop" in output
        assert "Steps" in output
        assert "Sigmas" in output
        assert "eta" in output

    def test_short_sigmas_all_shown(self):
        sigmas = [1.0, 0.8, 0.5, 0.2, 0.0]
        presets = {
            "S1": SamplerPreset(
                name="euler",
                stepper="E",
                loop="L",
                num_steps=4,
                sigmas=sigmas,
            )
        }
        output = format_sampler_presets(presets)
        # All 5 values should appear (no ellipsis)
        assert "..." not in output
        assert "1.0000" in output
        assert "0.0000" in output

    def test_long_sigmas_truncated_with_ellipsis(self):
        # > 8 values should trigger truncation
        sigmas = [float(i) / 10 for i in range(11)]  # 0.0, 0.1, ..., 1.0
        presets = {
            "S1": SamplerPreset(
                name="euler",
                stepper="E",
                loop="L",
                num_steps=10,
                sigmas=sigmas,
            )
        }
        output = format_sampler_presets(presets)
        assert "..." in output

    def test_empty_presets(self):
        output = format_sampler_presets({})
        assert "Sampler Configuration" in output


# ---------------------------------------------------------------------------
# sampler_info() sigma computation
# ---------------------------------------------------------------------------


class TestSamplerInfoSigmaComputation:
    """Verify that sampler_info computes the same sigmas as __call__ would."""

    def test_stage_1_sigmas_match_scheduler(self):
        """Stage 1 sigmas from sampler_info should match a direct scheduler call."""
        scheduler = LTX2Scheduler()
        height, width, num_frames = 1088, 1920, 121
        num_inference_steps = 15

        # Replicate what sampler_info does
        stage_1_output_shape = VideoPixelShape(
            batch=1, frames=num_frames, width=width // 2, height=height // 2, fps=1.0
        )
        empty_latent = torch.empty(
            VideoLatentShape.from_pixel_shape(stage_1_output_shape).to_torch_shape()
        )
        expected_sigmas = scheduler.execute(latent=empty_latent, steps=num_inference_steps)

        # Now call sampler_info via a lightweight mock
        mock_pipeline = MagicMock()
        mock_pipeline._scheduler = scheduler
        # Bind the real method
        from ltx_pipelines.ti2vid_two_stages_hq import TI2VidTwoStagesHQPipeline

        result = TI2VidTwoStagesHQPipeline.sampler_info(
            mock_pipeline,
            height=height,
            width=width,
            num_frames=num_frames,
            num_inference_steps=num_inference_steps,
        )

        s1_preset = result["Stage 1"]
        assert s1_preset.name == "res_2s"
        assert s1_preset.num_steps == num_inference_steps
        assert len(s1_preset.sigmas) == num_inference_steps + 1
        # Values should match the scheduler output
        assert s1_preset.sigmas == pytest.approx(expected_sigmas.tolist(), abs=1e-4)

    def test_stage_2_sigmas_are_fixed_distilled(self):
        """Stage 2 sigmas should always be the fixed distilled values."""
        scheduler = LTX2Scheduler()
        mock_pipeline = MagicMock()
        mock_pipeline._scheduler = scheduler

        from ltx_pipelines.ti2vid_two_stages_hq import TI2VidTwoStagesHQPipeline

        result = TI2VidTwoStagesHQPipeline.sampler_info(
            mock_pipeline,
            height=1088,
            width=1920,
            num_frames=121,
            num_inference_steps=15,
        )

        s2_preset = result["Stage 2"]
        assert s2_preset.name == "res_2s"
        assert s2_preset.num_steps == len(STAGE_2_DISTILLED_SIGMA_VALUES) - 1
        assert s2_preset.sigmas == pytest.approx(STAGE_2_DISTILLED_SIGMA_VALUES, abs=1e-6)

    def test_stage_2_custom_sigmas_override(self):
        """Custom stage_2_sigmas should be reflected in the preset."""
        scheduler = LTX2Scheduler()
        mock_pipeline = MagicMock()
        mock_pipeline._scheduler = scheduler

        custom_sigmas = torch.tensor([0.5, 0.25, 0.0])

        from ltx_pipelines.ti2vid_two_stages_hq import TI2VidTwoStagesHQPipeline

        result = TI2VidTwoStagesHQPipeline.sampler_info(
            mock_pipeline,
            height=1088,
            width=1920,
            num_frames=121,
            num_inference_steps=15,
            stage_2_sigmas=custom_sigmas,
        )

        s2_preset = result["Stage 2"]
        assert s2_preset.num_steps == 2
        assert s2_preset.sigmas == pytest.approx([0.5, 0.25, 0.0], abs=1e-6)

    def test_stage_1_custom_sigmas_override(self):
        """Providing stage_1_sigmas skips the scheduler call."""
        mock_pipeline = MagicMock()  # scheduler should NOT be called
        custom = torch.tensor([1.0, 0.5, 0.0])

        from ltx_pipelines.ti2vid_two_stages_hq import TI2VidTwoStagesHQPipeline

        result = TI2VidTwoStagesHQPipeline.sampler_info(
            mock_pipeline,
            height=1088,
            width=1920,
            num_frames=121,
            num_inference_steps=15,
            stage_1_sigmas=custom,
        )

        s1_preset = result["Stage 1"]
        assert s1_preset.num_steps == 2
        assert s1_preset.sigmas == pytest.approx([1.0, 0.5, 0.0], abs=1e-6)
        # Scheduler should NOT have been touched
        mock_pipeline._scheduler.execute.assert_not_called()

    def test_stepper_and_loop_names(self):
        """Stepper and loop names should be the actual class/function names."""
        scheduler = LTX2Scheduler()
        mock_pipeline = MagicMock()
        mock_pipeline._scheduler = scheduler

        from ltx_pipelines.ti2vid_two_stages_hq import TI2VidTwoStagesHQPipeline

        result = TI2VidTwoStagesHQPipeline.sampler_info(
            mock_pipeline,
            height=1088,
            width=1920,
            num_frames=121,
            num_inference_steps=15,
        )

        for preset in result.values():
            assert preset.stepper == "Res2sDiffusionStep"
            assert preset.loop == "res2s_audio_video_denoising_loop"
            assert preset.extra["eta"] == 0.5

    def test_sigma_schedule_depends_on_resolution(self):
        """Different resolutions should produce different sigma schedules."""
        scheduler = LTX2Scheduler()
        mock_pipeline = MagicMock()
        mock_pipeline._scheduler = scheduler

        from ltx_pipelines.ti2vid_two_stages_hq import TI2VidTwoStagesHQPipeline

        result_small = TI2VidTwoStagesHQPipeline.sampler_info(
            mock_pipeline, height=512, width=768, num_frames=49, num_inference_steps=15
        )
        result_large = TI2VidTwoStagesHQPipeline.sampler_info(
            mock_pipeline, height=1088, width=1920, num_frames=121, num_inference_steps=15
        )

        # Both should have 15 steps but different sigma values
        assert result_small["Stage 1"].num_steps == result_large["Stage 1"].num_steps == 15
        assert result_small["Stage 1"].sigmas != pytest.approx(result_large["Stage 1"].sigmas, abs=1e-4)


# ---------------------------------------------------------------------------
# --show-sampler-info CLI flag
# ---------------------------------------------------------------------------


class TestShowSamplerInfoCLI:
    def test_flag_defaults_to_false(self):
        from ltx_pipelines.utils.args import hq_2_stage_arg_parser
        from ltx_pipelines.utils.constants import LTX_2_3_HQ_PARAMS

        parser = hq_2_stage_arg_parser(params=LTX_2_3_HQ_PARAMS)
        # Check the default value directly from the parser action
        for action in parser._actions:
            if "--show-sampler-info" in action.option_strings:
                assert action.default is False
                return
        pytest.fail("--show-sampler-info action not found in parser")

    def test_flag_is_boolean_store_true(self):
        from ltx_pipelines.utils.args import hq_2_stage_arg_parser
        from ltx_pipelines.utils.constants import LTX_2_3_HQ_PARAMS

        parser = hq_2_stage_arg_parser(params=LTX_2_3_HQ_PARAMS)
        for action in parser._actions:
            if "--show-sampler-info" in action.option_strings:
                # store_true action should produce True when present, False when absent
                assert action.const is True
                assert action.default is False
                assert action.nargs == 0
                return
        pytest.fail("--show-sampler-info action not found in parser")

    def test_flag_parse_with_mocked_path_resolution(self, tmp_path):
        """Parse args with real temp paths so resolve_existing_path succeeds."""
        from ltx_pipelines.utils.args import hq_2_stage_arg_parser
        from ltx_pipelines.utils.constants import LTX_2_3_HQ_PARAMS

        parser = hq_2_stage_arg_parser(params=LTX_2_3_HQ_PARAMS)

        # Create temp files for required path arguments
        ckpt = tmp_path / "ckpt.safetensors"
        ckpt.touch()
        lora = tmp_path / "lora.safetensors"
        lora.touch()
        upsample = tmp_path / "upsample.safetensors"
        upsample.touch()
        gemma = tmp_path / "gemma"
        gemma.mkdir()
        output = tmp_path / "output.mp4"

        args = parser.parse_args(
            [
                "--checkpoint-path",
                str(ckpt),
                "--distilled-lora",
                str(lora),
                "--spatial-upsampler-path",
                str(upsample),
                "--gemma-root",
                str(gemma),
                "--prompt",
                "test",
                "--output-path",
                str(output),
                "--show-sampler-info",
            ]
        )
        assert args.show_sampler_info is True

    def test_flag_absent_defaults_to_false(self, tmp_path):
        """Without --show-sampler-info, the flag should default to False."""
        from ltx_pipelines.utils.args import hq_2_stage_arg_parser
        from ltx_pipelines.utils.constants import LTX_2_3_HQ_PARAMS

        parser = hq_2_stage_arg_parser(params=LTX_2_3_HQ_PARAMS)

        ckpt = tmp_path / "ckpt.safetensors"
        ckpt.touch()
        lora = tmp_path / "lora.safetensors"
        lora.touch()
        upsample = tmp_path / "upsample.safetensors"
        upsample.touch()
        gemma = tmp_path / "gemma"
        gemma.mkdir()
        output = tmp_path / "output.mp4"

        args = parser.parse_args(
            [
                "--checkpoint-path",
                str(ckpt),
                "--distilled-lora",
                str(lora),
                "--spatial-upsampler-path",
                str(upsample),
                "--gemma-root",
                str(gemma),
                "--prompt",
                "test",
                "--output-path",
                str(output),
            ]
        )
        assert args.show_sampler_info is False


# ---------------------------------------------------------------------------
# main() integration (mocked pipeline)
# ---------------------------------------------------------------------------


class TestMainIntegration:
    def test_main_calls_sampler_info_when_flag_set(self, caplog):
        """When --show-sampler-info is passed, main() should log the sampler config."""
        mock_presets = {
            "Stage 1": SamplerPreset(
                name="res_2s",
                stepper="Res2sDiffusionStep",
                loop="res2s_audio_video_denoising_loop",
                num_steps=15,
                sigmas=[1.0, 0.0],
                extra={"eta": 0.5},
            ),
            "Stage 2": SamplerPreset(
                name="res_2s",
                stepper="Res2sDiffusionStep",
                loop="res2s_audio_video_denoising_loop",
                num_steps=3,
                sigmas=[0.9, 0.0],
                extra={"eta": 0.5},
            ),
        }

        mock_pipeline_instance = MagicMock()
        mock_pipeline_instance.sampler_info.return_value = mock_presets
        mock_pipeline_instance.return_value = (iter([torch.zeros(1)]), MagicMock())

        mock_args = MagicMock()
        mock_args.show_sampler_info = True
        mock_args.height = 1088
        mock_args.width = 1920
        mock_args.num_frames = 121
        mock_args.num_inference_steps = 15
        mock_args.frame_rate = 24.0
        mock_args.prompt = "test"
        mock_args.negative_prompt = ""
        mock_args.seed = 42
        mock_args.lora = None
        mock_args.images = []
        mock_args.max_batch_size = 1
        mock_args.checkpoint_path = "/dev/null"
        mock_args.distilled_lora = [MagicMock()]
        mock_args.distilled_lora_strength_stage_1 = 0.25
        mock_args.distilled_lora_strength_stage_2 = 0.5
        mock_args.spatial_upsampler_path = "/dev/null"
        mock_args.gemma_root = "/dev/null"
        mock_args.quantization = None
        mock_args.compile = None
        mock_args.offload_mode = MagicMock()
        mock_args.output_path = "/dev/null"
        mock_args.video_cfg_guidance_scale = 3.0
        mock_args.video_stg_guidance_scale = 0.0
        mock_args.video_rescale_scale = 0.45
        mock_args.a2v_guidance_scale = 3.0
        mock_args.video_skip_step = 0
        mock_args.video_stg_blocks = []
        mock_args.audio_cfg_guidance_scale = 7.0
        mock_args.audio_stg_guidance_scale = 0.0
        mock_args.audio_rescale_scale = 1.0
        mock_args.v2a_guidance_scale = 3.0
        mock_args.audio_skip_step = 0
        mock_args.audio_stg_blocks = []

        with (
            patch(
                "ltx_pipelines.ti2vid_two_stages_hq.hq_2_stage_arg_parser"
            ) as mock_parser,
            patch(
                "ltx_pipelines.ti2vid_two_stages_hq.TI2VidTwoStagesHQPipeline",
                return_value=mock_pipeline_instance,
            ),
            patch("ltx_pipelines.ti2vid_two_stages_hq.encode_video"),
            patch(
                "ltx_pipelines.ti2vid_two_stages_hq.get_video_chunks_number",
                return_value=1,
            ),
        ):
            mock_parser.return_value.parse_args.return_value = mock_args

            with caplog.at_level(logging.INFO, logger="ltx_pipelines.ti2vid_two_stages_hq"):
                from ltx_pipelines.ti2vid_two_stages_hq import main

                main()

        # Verify sampler_info was called with the right args
        mock_pipeline_instance.sampler_info.assert_called_once_with(
            height=1088,
            width=1920,
            num_frames=121,
            num_inference_steps=15,
        )
        # Verify the formatted output was logged
        assert any("res_2s" in record.message for record in caplog.records)
        assert any("Stage 1" in record.message for record in caplog.records)

    def test_main_skips_sampler_info_when_flag_not_set(self):
        """Without --show-sampler-info, sampler_info() should NOT be called."""
        mock_pipeline_instance = MagicMock()
        mock_pipeline_instance.return_value = (iter([torch.zeros(1)]), MagicMock())

        mock_args = MagicMock()
        mock_args.show_sampler_info = False
        mock_args.height = 1088
        mock_args.width = 1920
        mock_args.num_frames = 121
        mock_args.num_inference_steps = 15
        mock_args.frame_rate = 24.0
        mock_args.prompt = "test"
        mock_args.negative_prompt = ""
        mock_args.seed = 42
        mock_args.lora = None
        mock_args.images = []
        mock_args.max_batch_size = 1
        mock_args.checkpoint_path = "/dev/null"
        mock_args.distilled_lora = [MagicMock()]
        mock_args.distilled_lora_strength_stage_1 = 0.25
        mock_args.distilled_lora_strength_stage_2 = 0.5
        mock_args.spatial_upsampler_path = "/dev/null"
        mock_args.gemma_root = "/dev/null"
        mock_args.quantization = None
        mock_args.compile = None
        mock_args.offload_mode = MagicMock()
        mock_args.output_path = "/dev/null"
        mock_args.video_cfg_guidance_scale = 3.0
        mock_args.video_stg_guidance_scale = 0.0
        mock_args.video_rescale_scale = 0.45
        mock_args.a2v_guidance_scale = 3.0
        mock_args.video_skip_step = 0
        mock_args.video_stg_blocks = []
        mock_args.audio_cfg_guidance_scale = 7.0
        mock_args.audio_stg_guidance_scale = 0.0
        mock_args.audio_rescale_scale = 1.0
        mock_args.v2a_guidance_scale = 3.0
        mock_args.audio_skip_step = 0
        mock_args.audio_stg_blocks = []

        with (
            patch(
                "ltx_pipelines.ti2vid_two_stages_hq.hq_2_stage_arg_parser"
            ) as mock_parser,
            patch(
                "ltx_pipelines.ti2vid_two_stages_hq.TI2VidTwoStagesHQPipeline",
                return_value=mock_pipeline_instance,
            ),
            patch("ltx_pipelines.ti2vid_two_stages_hq.encode_video"),
            patch(
                "ltx_pipelines.ti2vid_two_stages_hq.get_video_chunks_number",
                return_value=1,
            ),
        ):
            mock_parser.return_value.parse_args.return_value = mock_args

            from ltx_pipelines.ti2vid_two_stages_hq import main

            main()

        # sampler_info should NOT be called
        mock_pipeline_instance.sampler_info.assert_not_called()
