"""Lightweight diagnostic for FP8 quantization support of a checkpoint.

Users often can't tell whether a checkpoint can run with
``--quantization fp8-cast`` or ``--quantization fp8-scaled-mm``, whether
``--offload`` will disable their quantization choice, and how the CLI actually
resolves the flag. This module answers all three **without loading the full
model** -- it only reads the safetensors header (and the small ``*_scale``
scalars that ``fp8-cast`` folds), never the multi-GB weight tensors.

The usability verdict is driven by the *real* resolution path the CLI uses
(:meth:`QuantizationKind.to_policy`), so it cannot drift from runtime behavior.

Run it as::

    python -m ltx_pipelines.utils.quantization_diagnostics \\
        --checkpoint-path model.safetensors [--offload cpu] [--json]
"""

from __future__ import annotations

import argparse
import json
import struct
import sys
from collections.abc import Sequence
from dataclasses import dataclass

from ltx_core.quantization import fp8_cast_fuse_rule
from ltx_pipelines.utils.args import resolve_existing_path
from ltx_pipelines.utils.quantization_factory import QUANTIZATION_POLICIES, QuantizationKind
from ltx_pipelines.utils.types import OffloadMode


@dataclass(frozen=True)
class PolicyDiagnosis:
    """Per-policy result.

    ``offload_compatible`` reflects whether the policy survives block streaming
    (``--offload cpu|disk``); it is meaningless when ``usable`` is False.
    """

    kind: QuantizationKind
    usable: bool
    reason: str | None
    offload_compatible: bool


@dataclass(frozen=True)
class CheckpointDiagnosis:
    checkpoint_path: str
    prequant_fp8: bool
    fp8_layer_count: int
    requested_offload: OffloadMode
    policies: tuple[PolicyDiagnosis, ...]


def _read_header_dtypes(checkpoint_path: str) -> dict[str, str]:
    """Return ``{tensor_name: dtype_string}`` from the safetensors header only.

    Mirrors ``ltx_core.quantization.fp8_scaled_mm._read_safetensors_dtypes`` --
    re-read here (instead of importing that private helper) to keep this
    diagnostic self-contained. Reads only the JSON header, never the weights.
    """
    with open(checkpoint_path, "rb") as f:
        header_size = struct.unpack("<Q", f.read(8))[0]
        header = json.loads(f.read(header_size).decode("utf-8"))
    return {k: v["dtype"] for k, v in header.items() if k != "__metadata__"}


def _count_fp8_scaled_layers(dtypes: dict[str, str]) -> int:
    """Count layers eligible for ``fp8-scaled-mm``: a ``.weight_scale`` whose
    sibling ``.weight`` is ``F8_E4M3``.

    Mirrors the predicate in
    ``ltx_core.quantization.fp8_scaled_mm.get_fp8_swap_module_ops``. This is
    informational context only -- the authoritative verdict comes from
    :meth:`QuantizationKind.to_policy`.
    """
    return sum(
        1
        for key in dtypes
        if key.endswith(".weight_scale")
        and dtypes.get(key.removesuffix(".weight_scale") + ".weight") == "F8_E4M3"
    )


def _diagnose_policy(kind: QuantizationKind, checkpoint_path: str) -> PolicyDiagnosis:
    """Build the policy via the real CLI path and report whether it succeeded."""
    # A diagnostic must report failures, not raise them: to_policy raises ValueError
    # for incompatible checkpoints (e.g. fp8-scaled-mm on a BF16 file).
    try:
        policy = kind.to_policy(checkpoint_path=checkpoint_path)
    except Exception as e:
        return PolicyDiagnosis(
            kind=kind,
            usable=False,
            reason=f"{type(e).__name__}: {e}",
            offload_compatible=False,
        )
    # Block streaming (--offload cpu|disk) only accepts fp8_cast_fuse_rule; see the
    # guard in ltx_pipelines.utils.blocks.DiffusionStage.__init__.
    offload_compatible = policy.fuse_rule is fp8_cast_fuse_rule
    return PolicyDiagnosis(kind=kind, usable=True, reason=None, offload_compatible=offload_compatible)


def diagnose(checkpoint_path: str, offload_mode: OffloadMode = OffloadMode.NONE) -> CheckpointDiagnosis:
    """Diagnose FP8 quantization support for *checkpoint_path*.

    Reads only the safetensors header and the per-policy ``to_policy`` builders
    (header / scale scalars). Never instantiates the model.
    """
    dtypes = _read_header_dtypes(checkpoint_path)
    fp8_layer_count = _count_fp8_scaled_layers(dtypes)
    policies = tuple(_diagnose_policy(kind, checkpoint_path) for kind in QuantizationKind)
    return CheckpointDiagnosis(
        checkpoint_path=checkpoint_path,
        prequant_fp8=fp8_layer_count > 0,
        fp8_layer_count=fp8_layer_count,
        requested_offload=offload_mode,
        policies=policies,
    )


def _offload_cell(policy: PolicyDiagnosis) -> str:
    if not policy.usable:
        return "N/A (policy unusable)"
    return "OK" if policy.offload_compatible else "REJECTED (block streaming requires fp8-cast)"


def _cli_help_lines() -> list[str]:
    choices = ", ".join(QUANTIZATION_POLICIES)
    return [
        "CLI parsing:",
        f"  --quantization {{{choices}}} (default: none)",
        "  Resolved AFTER parse_args (utils/args.py _resolve_quantization): the string",
        "  is turned into a policy via QuantizationKind.to_policy(checkpoint_path).",
        "  Requires --checkpoint-path (or --distilled-checkpoint-path); if missing the",
        "  CLI exits with an error. to_policy() reads only the safetensors header /",
        "  *_scale scalars -- it does NOT load the full model.",
    ]


def render_text(diag: CheckpointDiagnosis) -> str:
    """Human-readable report covering usability, offload, and CLI parsing."""
    width = max(len(p.kind.value) for p in diag.policies)
    prequant = f"yes ({diag.fp8_layer_count} fp8 layers)" if diag.prequant_fp8 else "no"

    lines = [
        f"checkpoint: {diag.checkpoint_path}",
        f"  prequant FP8: {prequant}",
        f"  requested offload: {diag.requested_offload.value}",
        "",
        "policies:",
    ]
    for p in diag.policies:
        usable = "YES" if p.usable else "NO "
        lines.append(f"  {p.kind.value.ljust(width)}  usable={usable}  offload(cpu/disk)={_offload_cell(p)}")
        if p.reason is not None:
            lines.append(f"      reason: {p.reason}")

    if diag.requested_offload is not OffloadMode.NONE:
        lines.append("")
        lines.append(f"verdict (with --offload {diag.requested_offload.value}):")
        for p in diag.policies:
            name = p.kind.value.ljust(width)
            if p.usable and p.offload_compatible:
                lines.append(f"  {name}  -> USABLE")
            elif p.usable:
                lines.append(f"  {name}  -> NOT USABLE (offload requires fp8-cast; block-streaming guard in blocks.py)")
            else:
                lines.append(f"  {name}  -> NOT USABLE (policy not applicable to this checkpoint)")

    lines.append("")
    lines.extend(_cli_help_lines())
    return "\n".join(lines) + "\n"


def render_json(diag: CheckpointDiagnosis) -> str:
    """Machine-readable report (policy keys are their CLI string values)."""
    payload = {
        "checkpoint": diag.checkpoint_path,
        "prequant_fp8": diag.prequant_fp8,
        "fp8_layer_count": diag.fp8_layer_count,
        "requested_offload": diag.requested_offload.value,
        "policies": {
            p.kind.value: {
                "usable": p.usable,
                "reason": p.reason,
                "offload_compatible": p.offload_compatible,
                "usable_with_requested_offload": p.usable
                and (p.offload_compatible or diag.requested_offload is OffloadMode.NONE),
            }
            for p in diag.policies
        },
    }
    return json.dumps(payload, indent=2) + "\n"


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m ltx_pipelines.utils.quantization_diagnostics",
        description=(
            "Diagnose whether a checkpoint supports --quantization fp8-cast / fp8-scaled-mm, "
            "how --offload interacts, and how the CLI resolves the flag. "
            "Reads only the safetensors header -- never loads the full model."
        ),
    )
    parser.add_argument(
        "--checkpoint-path",
        required=True,
        type=resolve_existing_path,
        help="Path to the LTX-2 checkpoint (.safetensors file).",
    )
    parser.add_argument(
        "--offload",
        dest="offload_mode",
        type=OffloadMode,
        default=OffloadMode.NONE,
        choices=list(OffloadMode),
        help="Offload mode to evaluate the verdict against (default: none).",
    )
    parser.add_argument(
        "--json",
        dest="emit_json",
        action="store_true",
        help="Emit a machine-readable JSON report instead of the text report.",
    )
    args = parser.parse_args(argv)

    diag = diagnose(args.checkpoint_path, args.offload_mode)
    out = render_json(diag) if args.emit_json else render_text(diag)
    sys.stdout.write(out)


if __name__ == "__main__":
    main()
