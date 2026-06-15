"""Lightweight checkpoint diagnostics for FP8 quantization compatibility.

Reads only the safetensors header (no tensor data is loaded) to determine:

* Whether ``fp8-cast`` and ``fp8-scaled-mm`` policies are usable.
* Whether block-streaming offload is compatible with each policy.
* What the CLI would resolve when ``--quantization <policy>`` is passed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ltx_core.quantization.fp8_cast import (
    _FP8_CAST_KEY_PREFIX,
    _FP8_CAST_LINEAR_SUFFIXES,
)
from ltx_core.quantization.fp8_scaled_mm import (
    _read_safetensors_dtypes,
)

# ---------------------------------------------------------------------------
# Result data classes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PolicyCompat:
    """Compatibility result for a single quantization policy."""

    name: str
    compatible: bool
    reason: str
    notes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class OffloadCompat:
    """Whether a quantization policy works under a given offload mode."""

    offload_mode: str
    policy_name: str
    works: bool
    reason: str


@dataclass(frozen=True)
class CheckpointDiagnostic:
    """Full diagnostic result for a checkpoint file."""

    checkpoint_path: str
    total_tensors: int
    weight_dtypes: dict[str, int]
    has_fp8_weights: bool
    has_bf16_weights: bool
    num_prequant_weight_scales: int
    num_prequant_bias_scales: int
    fp8_cast: PolicyCompat
    fp8_scaled_mm: PolicyCompat
    offload_results: list[OffloadCompat]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def inspect_checkpoint(path: str | Path) -> CheckpointDiagnostic:
    """Inspect a safetensors checkpoint for FP8 quantization compatibility.

    Only the file header is read — no tensor data is loaded into memory.

    Args:
        path: Path to a ``.safetensors`` checkpoint file.

    Returns:
        A :class:`CheckpointDiagnostic` summarising dtype distribution,
        policy compatibility, and offload interaction.
    """
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Checkpoint not found: {path}")

    dtypes = _read_safetensors_dtypes(str(path))
    all_keys = set(dtypes)

    # ---- dtype census (weight / bias only, skip scales) ----
    weight_dtypes: dict[str, int] = {}
    for k, dt in dtypes.items():
        if k.endswith("_scale"):
            continue
        if k.endswith((".weight", ".bias")):
            weight_dtypes[dt] = weight_dtypes.get(dt, 0) + 1

    has_fp8 = "F8_E4M3" in weight_dtypes
    has_bf16 = "BF16" in weight_dtypes

    # ---- prequant scale census ----
    prequant_w_scales = [
        k
        for k in all_keys
        if k.endswith(".weight_scale") and dtypes.get(k.removesuffix("_scale")) == "F8_E4M3"
    ]
    prequant_b_scales = [
        k
        for k in all_keys
        if k.endswith(".bias_scale") and dtypes.get(k.removesuffix("_scale")) in ("F8_E4M3", "BF16", None)
    ]

    # ---- fp8-cast ----
    fp8_cast = _check_fp8_cast(all_keys, prequant_w_scales)

    # ---- fp8-scaled-mm ----
    fp8_smm = _check_fp8_scaled_mm(dtypes, all_keys)

    # ---- offload interaction ----
    offload_results = _check_offload(fp8_cast)

    return CheckpointDiagnostic(
        checkpoint_path=str(path),
        total_tensors=len(dtypes),
        weight_dtypes=weight_dtypes,
        has_fp8_weights=has_fp8,
        has_bf16_weights=has_bf16,
        num_prequant_weight_scales=len(prequant_w_scales),
        num_prequant_bias_scales=len(prequant_b_scales),
        fp8_cast=fp8_cast,
        fp8_scaled_mm=fp8_smm,
        offload_results=offload_results,
    )


# ---------------------------------------------------------------------------
# Per-policy checks
# ---------------------------------------------------------------------------


def _check_fp8_cast(
    all_keys: set[str],
    prequant_w_scales: list[str],
) -> PolicyCompat:
    """Analyse ``fp8-cast`` compatibility from header metadata."""
    notes: list[str] = []
    warnings: list[str] = []

    # Count checkpoint keys matching the fp8-cast Linear suffixes.
    matched: list[str] = []
    for k in sorted(all_keys):
        if k.endswith("_scale"):
            continue
        if not k.endswith(".weight"):
            continue
        if _FP8_CAST_KEY_PREFIX not in k:
            continue
        stem = k.removesuffix(".weight")
        if any(stem.endswith(s) for s in _FP8_CAST_LINEAR_SUFFIXES):
            matched.append(k)

    if not matched:
        warnings.append(
            "No checkpoint keys match the fp8-cast transformer-linear "
            "suffixes (transformer_blocks.* → to_q/k/v/to_out/ff). "
            "The policy would be a no-op."
        )

    has_scales = len(prequant_w_scales) > 0
    if has_scales:
        notes.append(f"Pre-quantized: {len(prequant_w_scales)} weight_scale sibling(s) will be folded at load")
    else:
        notes.append("No prequant scales found — weights will be downcast from source dtype to FP8 at load")

    notes.append(
        f"{len(matched)} checkpoint key(s) match the fp8-cast linear suffix set"
    )

    compatible = len(matched) > 0
    reason = (
        f"{len(matched)} transformer linear(s) found"
        if compatible
        else "No matching transformer linear keys in checkpoint"
    )

    return PolicyCompat(
        name="fp8-cast",
        compatible=compatible,
        reason=reason,
        notes=notes,
        warnings=warnings,
    )


def _check_fp8_scaled_mm(
    dtypes: dict[str, str],
    all_keys: set[str],
) -> PolicyCompat:
    """Analyse ``fp8-scaled-mm`` compatibility from header metadata."""
    notes: list[str] = []
    warnings: list[str] = []

    # Mirrors the logic in get_fp8_swap_module_ops().
    fp8_layers = frozenset(
        k.removesuffix(".weight_scale")
        for k in all_keys
        if k.endswith(".weight_scale")
        and dtypes.get(k.removesuffix(".weight_scale") + ".weight") == "F8_E4M3"
    )

    # FP8 weights that lack a companion .weight_scale.
    fp8_weights_no_scale = [
        k
        for k in all_keys
        if k.endswith(".weight")
        and dtypes[k] == "F8_E4M3"
        and (k.removesuffix(".weight") + ".weight_scale") not in all_keys
    ]

    if fp8_weights_no_scale:
        warnings.append(
            f"{len(fp8_weights_no_scale)} F8_E4M3 weight(s) have no .weight_scale "
            "companion — these layers will stay as plain nn.Linear (not swapped)."
        )

    notes.append(f"{len(fp8_layers)} layer(s) have F8_E4M3 weight + .weight_scale")
    notes.append("Scaled matmul will use torch._scaled_mm fallback")
    notes.append(
        "TRT-LLM cublas_scaled_mm requires Linux, Hopper GPU (sm 9.0+), "
        "and tensorrt_llm package — checked at runtime"
    )

    if not fp8_layers:
        return PolicyCompat(
            name="fp8-scaled-mm",
            compatible=False,
            reason=(
                "No F8_E4M3 .weight + .weight_scale pairs found. "
                "fp8-scaled-mm requires a pre-quantized checkpoint."
            ),
            notes=notes,
            warnings=warnings,
        )

    return PolicyCompat(
        name="fp8-scaled-mm",
        compatible=True,
        reason=f"{len(fp8_layers)} pre-quantized FP8 layer(s) discovered",
        notes=notes,
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# Offload interaction
# ---------------------------------------------------------------------------


def _check_offload(
    fp8_cast: PolicyCompat,
) -> list[OffloadCompat]:
    """Check block-streaming (offload) compatibility for each policy.

    ``DiffusionStage.__init__`` raises when
    ``quantization.fuse_rule is not fp8_cast_fuse_rule`` and offload is
    enabled.  Only fp8-cast uses that fuse rule, so fp8-scaled-mm is
    blocked.
    """
    results: list[OffloadCompat] = []
    for mode in ("cpu", "disk"):
        # fp8-cast — fuse_rule is fp8_cast_fuse_rule → allowed.
        results.append(
            OffloadCompat(
                offload_mode=mode,
                policy_name="fp8-cast",
                works=fp8_cast.compatible,
                reason=(
                    "fp8_cast_fuse_rule is compatible with block streaming"
                    if fp8_cast.compatible
                    else fp8_cast.reason
                ),
            )
        )
        # fp8-scaled-mm — fuse_rule emits companion keys → blocked.
        results.append(
            OffloadCompat(
                offload_mode=mode,
                policy_name="fp8-scaled-mm",
                works=False,
                reason=(
                    "fp8_scaled_mm_fuse_rule emits companion .weight_scale "
                    "keys that the streaming WeightsProvider cannot handle"
                ),
            )
        )
    return results


# ---------------------------------------------------------------------------
# CLI parse simulation
# ---------------------------------------------------------------------------


def simulate_cli_parse(diag: CheckpointDiagnostic) -> dict[str, dict[str, object]]:
    """Return what ``--quantization <policy>`` would resolve to for each policy.

    Returns a dict keyed by policy name with keys:
    ``usable`` (bool), ``fuse_rule`` (str), ``sd_ops`` (str),
    ``module_ops`` (str), ``error`` (str | None).
    """
    result: dict[str, dict[str, object]] = {}

    # fp8-cast
    if diag.fp8_cast.compatible:
        prequant = diag.num_prequant_weight_scales > 0
        result["fp8-cast"] = {
            "usable": True,
            "fuse_rule": "fp8_cast_fuse_rule",
            "sd_ops": "FP8_CAST_PREQUANT_AWARE (folds scales)" if prequant else "TRANSFORMER_LINEAR_DOWNCAST_MAP",
            "module_ops": "UPCAST_DURING_INFERENCE",
            "error": None,
        }
    else:
        result["fp8-cast"] = {
            "usable": False,
            "fuse_rule": None,
            "sd_ops": None,
            "module_ops": None,
            "error": diag.fp8_cast.reason,
        }

    # fp8-scaled-mm
    if diag.fp8_scaled_mm.compatible:
        result["fp8-scaled-mm"] = {
            "usable": True,
            "fuse_rule": "fp8_scaled_mm_fuse_rule",
            "sd_ops": None,
            "module_ops": "fp8_swap_linears (auto-discovered layer set)",
            "error": None,
        }
    else:
        result["fp8-scaled-mm"] = {
            "usable": False,
            "fuse_rule": None,
            "sd_ops": None,
            "module_ops": None,
            "error": (
                "ValueError: fp8_scaled_mm requires a pre-quantized checkpoint "
                "with F8_E4M3 .weight + .weight_scale tensors"
            ),
        }

    return result
