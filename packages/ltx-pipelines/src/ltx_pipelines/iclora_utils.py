"""Shared IC-LoRA helpers: LoRA metadata, mask downsampling, reference-video conditioning.
Used by ``ic_lora`` and ``lipdub`` (video reference path only). LipDub audio helpers live in ``lipdub.py``.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import torch
from einops import rearrange
from safetensors import safe_open

from ltx_core.conditioning import (
    ConditioningItem,
    ConditioningItemAttentionStrengthWrapper,
    VideoConditionByReferenceLatent,
)
from ltx_core.model.video_vae import TilingConfig, VideoEncoder
from ltx_core.types import VideoLatentShape
from ltx_pipelines.utils.media_io import decode_video_by_frame, video_preprocess


def read_lora_reference_downscale_factor(lora_path: str) -> int:
    """Read ``reference_downscale_factor`` from LoRA safetensors metadata (default 1)."""
    try:
        with safe_open(lora_path, framework="pt") as f:
            metadata = f.metadata() or {}
            return int(metadata.get("reference_downscale_factor", 1))
    except Exception as e:
        logging.warning("Failed to read metadata from LoRA file '%s': %s", lora_path, e)
        return 1


def downsample_mask_video_to_latent(
    mask: torch.Tensor,
    target_latent_shape: VideoLatentShape,
) -> torch.Tensor:
    """Downsample a pixel-space mask video to flattened latent token weights."""
    b = mask.shape[0]
    f_lat = target_latent_shape.frames
    h_lat = target_latent_shape.height
    w_lat = target_latent_shape.width

    f_pix = mask.shape[2]
    spatial_down = torch.nn.functional.interpolate(
        rearrange(mask, "b 1 f h w -> (b f) 1 h w"),
        size=(h_lat, w_lat),
        mode="area",
    )
    spatial_down = rearrange(spatial_down, "(b f) 1 h w -> b 1 f h w", b=b)

    first_frame = spatial_down[:, :, :1, :, :]

    if f_pix > 1 and f_lat > 1:
        t = (f_pix - 1) // (f_lat - 1)
        assert (f_pix - 1) % (f_lat - 1) == 0, (
            f"Pixel frames ({f_pix}) not compatible with latent frames ({f_lat}): "
            f"(f_pix - 1) must be divisible by (f_lat - 1)"
        )
        rest = rearrange(spatial_down[:, :, 1:, :, :], "b 1 (f t) h w -> b 1 f t h w", t=t)
        rest = rest.mean(dim=3)
        latent_mask = torch.cat([first_frame, rest], dim=2)
    else:
        latent_mask = first_frame

    return rearrange(latent_mask, "b 1 f h w -> b (f h w)")


def export_mask_debug(
    mask: torch.Tensor,
    target_latent_shape: VideoLatentShape,
    output_dir: str | Path,
    attention_strength: float | None = None,
) -> Path:
    """Export downsampled mask as per-frame heatmaps and a stats JSON file.

    Reuses :func:`downsample_mask_video_to_latent` to compute the exact same
    per-token weights that the generation pipeline would see, then saves
    human-readable artifacts for inspection.

    Args:
        mask: Pixel-space mask of shape ``(B, 1, F, H, W)`` with values in [0, 1].
        target_latent_shape: Target latent shape determining downsampling resolution.
        output_dir: Directory to save debug outputs (created if needed).
        attention_strength: Optional scalar to multiply the downsampled mask by,
            mirroring what the pipeline does. When *None* the raw downsampled
            weights are exported.

    Returns:
        The *output_dir* path.
    """
    import matplotlib.pyplot as plt  # lazy import — only needed for debug

    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    # --- downsample (same code path as generation) -------------------------
    latent_weights = downsample_mask_video_to_latent(mask, target_latent_shape)
    if attention_strength is not None:
        latent_weights = latent_weights * attention_strength

    f_lat = target_latent_shape.frames
    h_lat = target_latent_shape.height
    w_lat = target_latent_shape.width
    grid = latent_weights.reshape(-1, f_lat, h_lat, w_lat)  # (B, F, H, W)

    # --- per-frame heatmaps ------------------------------------------------
    frames_dir = output_path / "frames"
    frames_dir.mkdir(exist_ok=True)
    for b in range(grid.shape[0]):
        for f in range(f_lat):
            fig, ax = plt.subplots(figsize=(6, 5))
            im = ax.imshow(
                grid[b, f].float().cpu().numpy(),
                cmap="viridis",
                vmin=0,
                vmax=1,
            )
            ax.set_title(f"batch={b}  frame={f}/{f_lat - 1}")
            ax.set_xlabel(f"w ({w_lat})")
            ax.set_ylabel(f"h ({h_lat})")
            fig.colorbar(im, ax=ax, label="token weight")
            fig.tight_layout()
            prefix = f"b{b}_" if grid.shape[0] > 1 else ""
            fig.savefig(frames_dir / f"{prefix}frame_{f:03d}.png", dpi=100)
            plt.close(fig)

    # --- statistics --------------------------------------------------------
    g = grid.float()
    per_frame_mean = g.mean(dim=(2, 3)).tolist()  # (B, F)
    stats = {
        "latent_shape": {"frames": f_lat, "height": h_lat, "width": w_lat},
        "total_tokens": int(f_lat * h_lat * w_lat),
        "attention_strength": attention_strength,
        "min": round(g.min().item(), 6),
        "max": round(g.max().item(), 6),
        "mean": round(g.mean().item(), 6),
        "nonzero_fraction": round((g > 0).float().mean().item(), 6),
        "per_frame_mean": [
            [round(v, 6) for v in frame_means] for frame_means in per_frame_mean
        ],
    }
    (output_path / "stats.json").write_text(json.dumps(stats, indent=2))

    logging.info(
        "[IC-LoRA mask debug] Exported %d frame heatmap(s) + stats.json to %s",
        grid.shape[0] * f_lat,
        output_path,
    )
    return output_path


def append_ic_lora_reference_video_conditionings(  # noqa: PLR0913
    conditionings: list[ConditioningItem],
    video_conditioning: list[tuple[str, float]],
    *,
    height: int,
    width: int,
    num_frames: int,
    video_encoder: VideoEncoder,
    dtype: torch.dtype,
    device: torch.device,
    reference_downscale_factor: int,
    conditioning_attention_strength: float,
    conditioning_attention_mask: torch.Tensor | None,
    tiling_config: TilingConfig | None = None,
) -> None:
    """Append :class:`VideoConditionByReferenceLatent` items for each reference path."""
    scale = reference_downscale_factor
    if scale != 1 and (height % scale != 0 or width % scale != 0):
        raise ValueError(
            f"Output dimensions ({height}x{width}) must be divisible by reference_downscale_factor ({scale})"
        )
    ref_height = height // scale
    ref_width = width // scale

    for video_path, strength in video_conditioning:
        frame_gen = decode_video_by_frame(path=video_path, frame_cap=num_frames, device=device)
        video = video_preprocess(frame_gen, ref_height, ref_width, dtype, device)
        if tiling_config is not None:
            encoded_video = video_encoder.tiled_encode(video, tiling_config)
        else:
            encoded_video = video_encoder(video)
        reference_video_shape = VideoLatentShape.from_torch_shape(encoded_video.shape)

        if conditioning_attention_mask is not None:
            latent_mask = downsample_mask_video_to_latent(
                mask=conditioning_attention_mask,
                target_latent_shape=reference_video_shape,
            )
            attn_mask = latent_mask * conditioning_attention_strength
        elif conditioning_attention_strength < 1.0:
            attn_mask = conditioning_attention_strength
        else:
            attn_mask = None

        cond = VideoConditionByReferenceLatent(
            latent=encoded_video,
            downscale_factor=scale,
            strength=strength,
        )
        if attn_mask is not None:
            cond = ConditioningItemAttentionStrengthWrapper(cond, attention_mask=attn_mask)
        conditionings.append(cond)
