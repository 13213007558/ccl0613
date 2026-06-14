"""Tests for IC-LoRA reference-video conditioning guards.

These exercise ``VideoConditionByReferenceLatent`` purely with tensors and the
(weight-free) ``VideoLatentPatchifier`` / ``VideoLatentTools``. No model weights,
VAE, or transformer are loaded.
"""

import pytest
import torch

from ltx_core.components.patchifiers import VideoLatentPatchifier
from ltx_core.conditioning import (
    ConditioningError,
    ConditioningItemAttentionStrengthWrapper,
    VideoConditionByReferenceLatent,
)
from ltx_core.tools import VideoLatentTools
from ltx_core.types import LatentState, VideoLatentShape

DEVICE = torch.device("cpu")
DTYPE = torch.float32
CHANNELS = 4


def _make_tools(frames: int = 2, height: int = 3, width: int = 4) -> VideoLatentTools:
    """Build weight-free video latent tools for a tiny target shape."""
    return VideoLatentTools(
        patchifier=VideoLatentPatchifier(patch_size=1),
        target_shape=VideoLatentShape(batch=1, channels=CHANNELS, frames=frames, height=height, width=width),
        fps=24.0,
    )


def _initial_state(tools: VideoLatentTools) -> LatentState:
    return tools.create_initial_state(device=DEVICE, dtype=DTYPE)


@pytest.mark.parametrize(
    ("frames", "height", "width"),
    [(0, 3, 4), (2, 0, 4), (2, 3, 0)],
)
def test_reference_with_no_usable_frames_raises(frames: int, height: int, width: int) -> None:
    tools = _make_tools()
    state = _initial_state(tools)
    cond = VideoConditionByReferenceLatent(
        latent=torch.zeros(1, CHANNELS, frames, height, width, device=DEVICE, dtype=DTYPE),
        source="broken_ref.mp4",
    )

    with pytest.raises(ConditioningError) as excinfo:
        cond.apply_to(state, tools)

    message = str(excinfo.value)
    assert "no usable frames" in message
    assert "broken_ref.mp4" in message


def test_error_message_without_source_uses_generic_label() -> None:
    tools = _make_tools()
    state = _initial_state(tools)
    cond = VideoConditionByReferenceLatent(
        latent=torch.zeros(1, CHANNELS, 0, 3, 4, device=DEVICE, dtype=DTYPE),
    )

    with pytest.raises(ConditioningError, match="the reference video"):
        cond.apply_to(state, tools)


def test_channel_mismatch_raises_and_names_source() -> None:
    tools = _make_tools()
    state = _initial_state(tools)
    cond = VideoConditionByReferenceLatent(
        latent=torch.zeros(1, CHANNELS + 4, 2, 3, 4, device=DEVICE, dtype=DTYPE),
        source="wrong_vae.mp4",
    )

    with pytest.raises(ConditioningError) as excinfo:
        cond.apply_to(state, tools)

    message = str(excinfo.value)
    assert f"{CHANNELS + 4} channels" in message
    assert f"expects {CHANNELS}" in message
    assert "wrong_vae.mp4" in message


def test_wrong_ndim_raises() -> None:
    tools = _make_tools()
    state = _initial_state(tools)
    cond = VideoConditionByReferenceLatent(
        latent=torch.zeros(CHANNELS, 2, 3, 4, device=DEVICE, dtype=DTYPE),  # 4-D, missing batch
        source="not_5d.mp4",
    )

    with pytest.raises(ConditioningError, match="5-D reference latent"):
        cond.apply_to(state, tools)


def test_valid_reference_appends_tokens() -> None:
    tools = _make_tools(frames=2, height=3, width=4)
    state = _initial_state(tools)
    base_tokens = state.latent.shape[1]

    # Reference may have a different frame count than the target (variable-length
    # references are the whole point of IC-LoRA); spatial dims and channels match.
    ref_frames = 5
    cond = VideoConditionByReferenceLatent(
        latent=torch.randn(1, CHANNELS, ref_frames, 3, 4, device=DEVICE, dtype=DTYPE),
    )
    new_state = cond.apply_to(state, tools)

    appended = ref_frames * 3 * 4
    expected = base_tokens + appended
    assert new_state.latent.shape[1] == expected
    assert new_state.clean_latent.shape[1] == expected
    assert new_state.denoise_mask.shape[1] == expected
    assert new_state.positions.shape[2] == expected
    # No mask requested and none existed -> attention stays unmasked.
    assert new_state.attention_mask is None


def test_attention_mask_wrapper_still_builds_mask() -> None:
    tools = _make_tools(frames=2, height=3, width=4)
    state = _initial_state(tools)
    base_tokens = state.latent.shape[1]

    ref = torch.randn(1, CHANNELS, 2, 3, 4, device=DEVICE, dtype=DTYPE)
    wrapped = ConditioningItemAttentionStrengthWrapper(
        VideoConditionByReferenceLatent(latent=ref, source="ref.mp4"),
        attention_mask=0.5,
    )

    new_state = wrapped.apply_to(state, tools)

    appended = 2 * 3 * 4
    total = base_tokens + appended
    assert new_state.attention_mask is not None
    assert new_state.attention_mask.shape == (1, total, total)
    # Noisy<->new-reference cross block carries the requested 0.5 weight.
    cross_block = new_state.attention_mask[:, :base_tokens, base_tokens:]
    assert torch.allclose(cross_block, torch.full_like(cross_block, 0.5))
    # New reference tokens fully attend to themselves.
    self_block = new_state.attention_mask[:, base_tokens:, base_tokens:]
    assert torch.allclose(self_block, torch.ones_like(self_block))


def test_multiple_references_append_sequentially() -> None:
    tools = _make_tools(frames=2, height=3, width=4)
    state = _initial_state(tools)
    base_tokens = state.latent.shape[1]

    state = VideoConditionByReferenceLatent(
        latent=torch.randn(1, CHANNELS, 2, 3, 4, device=DEVICE, dtype=DTYPE),
        source="ref_1.mp4",
    ).apply_to(state, tools)
    state = VideoConditionByReferenceLatent(
        latent=torch.randn(1, CHANNELS, 1, 3, 4, device=DEVICE, dtype=DTYPE),
        source="ref_2.mp4",
    ).apply_to(state, tools)

    assert state.latent.shape[1] == base_tokens + (2 * 3 * 4) + (1 * 3 * 4)
