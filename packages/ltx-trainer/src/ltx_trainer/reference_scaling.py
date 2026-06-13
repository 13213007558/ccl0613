"""Shared validation and hints for reference-video downscaling in IC-LoRA training.

The reference downscale factor controls how much smaller the reference (conditioning)
video is encoded relative to the target video. It is configured in two independent places
that must agree:

- ``scripts/process_dataset.py`` / ``scripts/process_videos.py`` apply it to the
  *preprocessing resolution buckets* (the ``--reference-downscale-factor`` option).
- ``ValidationConfig.reference_downscale_factor`` applies it to the validation
  ``video_dims`` used during training.

A factor ``n`` is only legal for a given ``width`` x ``height`` when it divides both
dimensions exactly *and* the resulting (downscaled) dimensions remain divisible by the VAE
spatial factor (32). Because the preprocessing buckets and the validation ``video_dims`` are
frequently different, a factor that is legal for one can be illegal for the other - which is
the most common way this option is misconfigured.

This module is the single source of truth for the rule and for the error wording, so the
dataset-preprocessing path and the training-config path report problems identically and tell
the user which factors are legal up front.
"""

# VAE spatial compression factor: height and width are compressed 32x. Downscaled reference
# dimensions must stay divisible by this so they remain encodable by the VAE.
VAE_SPATIAL_FACTOR = 32


def valid_downscale_factors(
    width: int,
    height: int,
    *,
    spatial_factor: int = VAE_SPATIAL_FACTOR,
    max_factor: int | None = None,
) -> list[int]:
    """Return every downscale factor that is legal for ``width`` x ``height``.

    A factor ``n`` is legal when it divides both ``width`` and ``height`` exactly and the
    downscaled dimensions (``width // n``, ``height // n``) are both divisible by
    ``spatial_factor``. The returned list is sorted ascending and contains ``1`` whenever the
    dimensions are themselves valid (i.e. already divisible by ``spatial_factor``).

    Args:
        width: Target width in pixels.
        height: Target height in pixels.
        spatial_factor: VAE spatial compression factor the downscaled dims must respect.
        max_factor: Largest factor to consider. Defaults to ``min(width, height)``.

    Returns:
        Sorted list of legal integer downscale factors (each >= 1).
    """
    if max_factor is None:
        max_factor = min(width, height)
    return [
        n
        for n in range(1, max_factor + 1)
        if width % n == 0
        and height % n == 0
        and (width // n) % spatial_factor == 0
        and (height // n) % spatial_factor == 0
    ]


def format_valid_factors_hint(
    width: int,
    height: int,
    *,
    spatial_factor: int = VAE_SPATIAL_FACTOR,
    factor_name: str,
) -> str:
    """Build a human-readable hint listing the legal downscale factors for a resolution.

    Appended to validation errors (and emitted proactively) so users know which factors are
    acceptable instead of guessing.

    Args:
        width: Target width in pixels.
        height: Target height in pixels.
        spatial_factor: VAE spatial compression factor the downscaled dims must respect.
        factor_name: Name of the configuration knob, referenced in the remediation text.

    Returns:
        A sentence describing the legal factors and how to apply them.
    """
    factors = valid_downscale_factors(width, height, spatial_factor=spatial_factor)
    usable = [f for f in factors if f > 1]
    if usable:
        return (
            f"Valid downscale factors for {width}x{height} are: "
            f"{', '.join(str(f) for f in factors)}. Set {factor_name} to one of these."
        )
    return (
        f"No downscale factor greater than 1 is valid for {width}x{height} "
        f"(the downscaled width/height must stay divisible by {spatial_factor}); "
        f"set {factor_name} to 1 to disable reference downscaling."
    )


def validate_downscale_factor(
    width: int,
    height: int,
    factor: int,
    *,
    spatial_factor: int = VAE_SPATIAL_FACTOR,
    source: str,
    factor_name: str,
) -> None:
    """Validate a reference downscale ``factor`` against a single ``width`` x ``height`` pair.

    Raises ``ValueError`` with a consistent, actionable message (including the set of legal
    factors) when the factor is illegal. A factor of ``1`` always passes.

    Both the dataset-preprocessing path and the training-config path call this so their error
    wording stays identical; only ``source`` (where the dimensions come from, e.g.
    ``"video_dims"`` or ``"resolution bucket 768x768x49"``) and ``factor_name`` (the knob to
    adjust, e.g. ``"reference_downscale_factor"`` or ``"--reference-downscale-factor"``) differ
    between callers.

    Args:
        width: Target width in pixels.
        height: Target height in pixels.
        factor: The downscale factor to validate.
        spatial_factor: VAE spatial compression factor the downscaled dims must respect.
        source: Short description of where ``width``/``height`` come from (used in messages).
        factor_name: Name of the configuration knob, referenced in the remediation hint.
    """
    if factor < 1:
        raise ValueError(f"{factor_name} must be >= 1, got {factor}.")
    if factor == 1:
        return

    hint = format_valid_factors_hint(width, height, spatial_factor=spatial_factor, factor_name=factor_name)

    if width % factor != 0 or height % factor != 0:
        raise ValueError(
            f"{factor_name}={factor} does not evenly divide {source} ({width}x{height}): "
            f"a downscale factor must divide both width and height exactly. {hint}"
        )

    scaled_width = width // factor
    scaled_height = height // factor
    if scaled_width % spatial_factor != 0 or scaled_height % spatial_factor != 0:
        raise ValueError(
            f"{factor_name}={factor} downscales {source} ({width}x{height}) to "
            f"{scaled_width}x{scaled_height}, which is not divisible by {spatial_factor} "
            f"(required by the VAE). {hint}"
        )


def validate_reference_buckets(
    resolution_buckets: list[tuple[int, int, int]],
    factor: int,
    *,
    spatial_factor: int = VAE_SPATIAL_FACTOR,
    factor_name: str,
) -> None:
    """Validate a downscale ``factor`` against preprocessing resolution buckets.

    Enforces two rules when ``factor`` > 1:

    1. Only a single resolution bucket is supported, because scaled references combined with
       multiple buckets make reference-to-bucket matching ambiguous.
    2. The factor must be legal for the bucket's resolution (see ``validate_downscale_factor``).

    Raises ``ValueError`` with the same wording used everywhere else. A factor of ``1`` passes.

    Args:
        resolution_buckets: List of ``(frames, height, width)`` tuples.
        factor: The downscale factor to validate.
        spatial_factor: VAE spatial compression factor the downscaled dims must respect.
        factor_name: Name of the configuration knob, referenced in error messages.
    """
    if factor == 1:
        return

    if len(resolution_buckets) > 1:
        raise ValueError(
            f"{factor_name} > 1 supports only a single resolution bucket (got "
            f"{len(resolution_buckets)}). Multiple buckets with scaled references cause "
            f"ambiguous bucket matching (e.g. a 512x256 reference could match either a "
            f"scaled-down 1024x512 bucket or a 512x256 bucket). Use one resolution bucket or "
            f"set {factor_name} to 1."
        )

    for frames, height, width in resolution_buckets:
        validate_downscale_factor(
            width,
            height,
            factor,
            spatial_factor=spatial_factor,
            source=f"resolution bucket {width}x{height}x{frames}",
            factor_name=factor_name,
        )
