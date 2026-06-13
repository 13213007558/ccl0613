"""Shared validation for ``reference_downscale_factor``.

This module is the single source of truth for checking whether a given
downscale factor is compatible with a set of spatial dimensions (height, width).

It is consumed by:

* ``config.py`` — training-config validation (``video_dims`` + factor)
* ``process_videos.py`` — preprocessing bucket validation (bucket dims + factor)
* ``validation_sampler.py`` — runtime generation-config validation

All three call-sites share the same error messages and the same hint about
which factors *are* valid, so users get consistent, actionable feedback
regardless of where the check fires.
"""

from __future__ import annotations

from dataclasses import dataclass

VAE_SPATIAL_FACTOR = 32
"""The VAE compresses spatial dimensions by this factor.

Scaled (downsampled) reference dimensions must remain divisible by this value
so that the VAE can encode them without remainder.
"""


@dataclass(frozen=True, slots=True)
class DownscaleCheckResult:
    """Structured outcome of checking a single ``(height, width, factor)`` triple."""

    factor: int
    height: int
    width: int

    # Divisibility of the *original* dimensions by the factor
    height_divisible: bool
    width_divisible: bool

    # Scaled dimensions (populated only when the corresponding divisibility check passes)
    scaled_height: int | None
    scaled_width: int | None

    # VAE compatibility of the scaled dimensions
    scaled_height_vae_ok: bool
    scaled_width_vae_ok: bool

    @property
    def is_valid(self) -> bool:
        """True when the factor is fully compatible with the given dimensions."""
        return (
            self.height_divisible
            and self.width_divisible
            and self.scaled_height_vae_ok
            and self.scaled_width_vae_ok
        )

    @property
    def error_messages(self) -> list[str]:
        """Human-readable descriptions of every failed check (empty when valid)."""
        errors: list[str] = []

        if not self.height_divisible:
            errors.append(
                f"Height {self.height} is not evenly divisible by factor {self.factor} "
                f"(remainder: {self.height % self.factor})"
            )
        if not self.width_divisible:
            errors.append(
                f"Width {self.width} is not evenly divisible by factor {self.factor} "
                f"(remainder: {self.width % self.factor})"
            )

        if self.height_divisible and not self.scaled_height_vae_ok:
            errors.append(
                f"Scaled height {self.scaled_height} (= {self.height} / {self.factor}) "
                f"is not divisible by {VAE_SPATIAL_FACTOR}"
            )
        if self.width_divisible and not self.scaled_width_vae_ok:
            errors.append(
                f"Scaled width {self.scaled_width} (= {self.width} / {self.factor}) "
                f"is not divisible by {VAE_SPATIAL_FACTOR}"
            )

        return errors


# ---------------------------------------------------------------------------
# Core helpers
# ---------------------------------------------------------------------------


def check_downscale_factor(height: int, width: int, factor: int) -> DownscaleCheckResult:
    """Check whether *factor* is compatible with *height* × *width*.

    This is a pure function — it never raises.  Use :func:`validate_downscale_factor`
    if you want an exception on failure.
    """
    height_div = height % factor == 0
    width_div = width % factor == 0

    scaled_h = height // factor if height_div else None
    scaled_w = width // factor if width_div else None

    return DownscaleCheckResult(
        factor=factor,
        height=height,
        width=width,
        height_divisible=height_div,
        width_divisible=width_div,
        scaled_height=scaled_h,
        scaled_width=scaled_w,
        scaled_height_vae_ok=(scaled_h % VAE_SPATIAL_FACTOR == 0) if scaled_h is not None else False,
        scaled_width_vae_ok=(scaled_w % VAE_SPATIAL_FACTOR == 0) if scaled_w is not None else False,
    )


def suggest_valid_downscale_factors(
    height: int,
    width: int,
    max_factor: int = 16,
) -> list[DownscaleCheckResult]:
    """Return check results for every factor in ``[1, max_factor]``.

    Each result carries :attr:`~DownscaleCheckResult.is_valid`, so callers can
    filter the valid ones with a simple comprehension::

        valid = [r for r in suggest_valid_downscale_factors(h, w) if r.is_valid]
    """
    return [check_downscale_factor(height, width, f) for f in range(1, max_factor + 1)]


def format_downscale_report(height: int, width: int, max_factor: int = 16) -> str:
    """Build a human-readable table showing which factors are valid and why.

    Example output for ``format_downscale_report(512, 512)``::

        Downscale factor report for 512x512:
          factor=1  -> 512x512  [valid]
          factor=2  -> 256x256  [valid]
          factor=3  -> 170x170  [invalid: scaled dims not divisible by 32]
          factor=4  -> 128x128  [valid]
          ...

        Valid factors: 1, 2, 4, 8, 16
    """
    results = suggest_valid_downscale_factors(height, width, max_factor)

    lines = [f"Downscale factor report for {width}x{height}:"]

    for r in results:
        if r.is_valid:
            status = "[valid]"
        else:
            # Summarise the *kind* of failure rather than every detail
            reasons: list[str] = []
            if not r.height_divisible or not r.width_divisible:
                reasons.append("not evenly divisible")
            if not r.scaled_height_vae_ok or not r.scaled_width_vae_ok:
                reasons.append(f"scaled dims not divisible by {VAE_SPATIAL_FACTOR}")
            status = f"[invalid: {'; '.join(reasons)}]"

        sh = r.scaled_height if r.scaled_height is not None else "—"
        sw = r.scaled_width if r.scaled_width is not None else "—"
        lines.append(f"  factor={r.factor:<3} -> {sh}x{sw:<4} {status}")

    valid_factors = [str(r.factor) for r in results if r.is_valid]
    lines.append("")
    lines.append(f"Valid factors: {', '.join(valid_factors) if valid_factors else '(none)'}")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Validating entry-point (raises on failure)
# ---------------------------------------------------------------------------


def validate_downscale_factor(
    height: int,
    width: int,
    factor: int,
    *,
    context: str = "",
    max_hint_factor: int = 16,
) -> None:
    """Validate that *factor* is compatible with *height* × *width*.

    Parameters
    ----------
    height, width:
        Spatial dimensions to validate against.
    factor:
        The proposed ``reference_downscale_factor``.
    context:
        Short label included in the error message so the user knows *which*
        set of dimensions failed (e.g. ``"video_dims (960x544)"`` or
        ``"resolution bucket (768x768x25)"``).
    max_hint_factor:
        Upper bound when computing the "valid factors" hint line.

    Raises
    ------
    ValueError
        With a detailed, multi-line message listing every failed check **and**
        a hint showing which factors *would* be valid.
    """
    if factor < 1:
        raise ValueError(f"reference_downscale_factor must be >= 1, got {factor}")

    result = check_downscale_factor(height, width, factor)
    if result.is_valid:
        return

    # Build the error message
    ctx = f" for {context}" if context else ""
    header = f"Invalid reference_downscale_factor={factor}{ctx} ({width}x{height}):"

    detail_lines = [f"  - {msg}" for msg in result.error_messages]

    # Hint: which factors *are* valid
    all_results = suggest_valid_downscale_factors(height, width, max_hint_factor)
    valid_factors = [str(r.factor) for r in all_results if r.is_valid]
    hint = f"Valid downscale factors for {width}x{height}: {', '.join(valid_factors) if valid_factors else '(none)'}"

    raise ValueError("\n".join([header, *detail_lines, "", hint]))
