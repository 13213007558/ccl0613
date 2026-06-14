"""Reference video conditioning for IC-LoRA inference."""

import torch

from ltx_core.components.patchifiers import get_pixel_coords
from ltx_core.conditioning.exceptions import ConditioningError
from ltx_core.conditioning.item import ConditioningItem
from ltx_core.conditioning.mask_utils import update_attention_mask
from ltx_core.tools import VideoLatentTools
from ltx_core.types import LatentState, VideoLatentShape


class VideoConditionByReferenceLatent(ConditioningItem):
    """
    Conditions video generation on a reference video latent for IC-LoRA inference.
    IC-LoRAs are trained by concatenating reference (control signal) and target tokens,
    learning to attend across both. This class replicates that setup at inference by
    appending reference tokens to the latent sequence.
    IC-LoRAs can be trained with lower-resolution references than the target (e.g., 384px
    reference for 768px output) for efficiency and better generalization. The
    `downscale_factor` scales reference positions to match target coordinates, preserving
    the learned positional relationships. This must match the factor used during training
    (stored in LoRA metadata).
    To add attention masking, wrap with :class:`ConditioningItemAttentionStrengthWrapper`.
    Args:
        latent: Reference video latents [B, C, F, H, W]
        downscale_factor: Target/reference resolution ratio (e.g., 2 = half-resolution
            reference). Spatial positions are scaled by this factor.
        strength: Conditioning strength. 1.0 = full (reference kept clean),
            0.0 = none (reference denoised). Default 1.0.
        source: Optional human-readable identifier for the reference (e.g. its
            file path), used only to make validation errors point at the
            offending reference. Default None.
    """

    def __init__(
        self,
        latent: torch.Tensor,
        downscale_factor: int = 1,
        strength: float = 1.0,
        source: str | None = None,
    ):
        self.latent = latent
        self.downscale_factor = downscale_factor
        self.strength = strength
        self.source = source

    def apply_to(
        self,
        latent_state: LatentState,
        latent_tools: VideoLatentTools,
    ) -> LatentState:
        """Append reference video tokens with scaled positions."""
        self._validate_reference_latent(latent_state, latent_tools)

        tokens = latent_tools.patchifier.patchify(self.latent)

        # Compute positions for the reference video's actual dimensions
        latent_coords = latent_tools.patchifier.get_patch_grid_bounds(
            output_shape=VideoLatentShape.from_torch_shape(self.latent.shape),
            device=self.latent.device,
        )
        positions = get_pixel_coords(
            latent_coords=latent_coords,
            scale_factors=latent_tools.scale_factors,
            causal_fix=latent_tools.causal_fix,
        )
        positions = positions.to(dtype=torch.float32)
        positions[:, 0, ...] /= latent_tools.fps

        # Scale spatial positions to match target coordinate space
        if self.downscale_factor != 1:
            positions[:, 1, ...] *= self.downscale_factor  # height axis
            positions[:, 2, ...] *= self.downscale_factor  # width axis

        denoise_mask = torch.full(
            size=(*tokens.shape[:2], 1),
            fill_value=1.0 - self.strength,
            device=self.latent.device,
            dtype=self.latent.dtype,
        )

        new_attention_mask = update_attention_mask(
            latent_state=latent_state,
            attention_mask=None,
            num_noisy_tokens=latent_tools.target_shape.token_count(),
            num_new_tokens=tokens.shape[1],
            batch_size=tokens.shape[0],
            device=self.latent.device,
            dtype=self.latent.dtype,
        )

        return LatentState(
            latent=torch.cat([latent_state.latent, tokens], dim=1),
            denoise_mask=torch.cat([latent_state.denoise_mask, denoise_mask], dim=1),
            positions=torch.cat([latent_state.positions, positions], dim=2),
            clean_latent=torch.cat([latent_state.clean_latent, tokens], dim=1),
            attention_mask=new_attention_mask,
        )

    def _validate_reference_latent(
        self,
        latent_state: LatentState,
        latent_tools: VideoLatentTools,
    ) -> None:
        """Fail early with a clear, source-attributed error for unusable references.

        Reference tokens are appended to the latent sequence by concatenation. A
        broken or empty reference video decodes to a degenerate latent (e.g. zero
        frames), and a reference encoded differently from the target has a
        mismatched shape. Both otherwise surface only as an opaque failure at the
        concatenation/positional step (or as a ``frames must be positive``
        assertion inside the patchifier). Validating up front turns those into an
        actionable message that names the offending reference.
        """
        label = f"reference video '{self.source}'" if self.source else "the reference video"
        latent = self.latent

        if latent.ndim != 5:
            raise ConditioningError(
                f"Can't apply IC-LoRA conditioning from {label}: expected a 5-D reference latent "
                f"(batch, channels, frames, height, width), got {latent.ndim}-D shape {tuple(latent.shape)}."
            )

        _, channels, frames, height, width = latent.shape

        if frames < 1 or height < 1 or width < 1:
            raise ConditioningError(
                f"Can't apply IC-LoRA conditioning from {label}: it has no usable frames "
                f"(decoded reference latent shape {tuple(latent.shape)}: frames={frames}, height={height}, "
                f"width={width}). The source is likely empty, corrupt, or too short to produce any "
                f"conditioning frames."
            )

        target_channels = latent_tools.target_shape.channels
        if channels != target_channels:
            raise ConditioningError(
                f"Can't apply IC-LoRA conditioning from {label}: reference latent has {channels} channels "
                f"but the target expects {target_channels}. Make sure the reference video is encoded with "
                f"the same VAE as the target."
            )

        target_batch = latent_state.latent.shape[0]
        if latent.shape[0] != target_batch:
            raise ConditioningError(
                f"Can't apply IC-LoRA conditioning from {label}: reference latent has batch size "
                f"{latent.shape[0]} but the target latent has batch size {target_batch}; they must match."
            )
