# ruff: noqa: T201
"""Lightweight checkpoint quantization-compatibility diagnostic.

Usage::

    python -m ltx_pipelines.diagnose_checkpoint <checkpoint.safetensors>
    python -m ltx_pipelines.diagnose_checkpoint <ckpt> --offload cpu

Only the safetensors file header is read — no model weights are loaded.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ltx_core.quantization.diagnostics import (
    CheckpointDiagnostic,
    PolicyCompat,
    inspect_checkpoint,
    simulate_cli_parse,
)
from ltx_pipelines.utils.types import OffloadMode

_VALID_OFFLOAD = [m.value for m in OffloadMode]


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="diagnose-checkpoint",
        description=(
            "Diagnose FP8 quantization compatibility of a safetensors checkpoint. "
            "Reads only the file header — no model weights are loaded."
        ),
    )
    parser.add_argument(
        "checkpoint",
        type=str,
        help="Path to a .safetensors checkpoint file.",
    )
    parser.add_argument(
        "--offload",
        dest="offload_mode",
        type=str,
        default=None,
        choices=_VALID_OFFLOAD,
        help=(
            "Offload mode to evaluate. "
            "Omit to show all modes. "
            "Choices: none, cpu, disk."
        ),
    )
    return parser


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------


def _ok(msg: str) -> str:
    return f"\033[32m{msg}\033[0m"


def _warn(msg: str) -> str:
    return f"\033[33m{msg}\033[0m"


def _fail(msg: str) -> str:
    return f"\033[31m{msg}\033[0m"


def _bold(msg: str) -> str:
    return f"\033[1m{msg}\033[0m"


def _tag(policy: PolicyCompat) -> str:
    return _ok("COMPATIBLE") if policy.compatible else _fail("NOT COMPATIBLE")


def _print_policy(policy: PolicyCompat) -> None:
    print(f"  Status:   {_tag(policy)}")
    print(f"  Reason:   {policy.reason}")
    for n in policy.notes:
        print(f"    - {n}")
    for w in policy.warnings:
        print(f"  {_warn('WARNING:')} {w}")


def _print_offload(
    diag: CheckpointDiagnostic,
    offload_mode: str | None,
) -> None:
    modes = [offload_mode] if offload_mode is not None else ["cpu", "disk"]

    for mode in modes:
        print(f"\n  --offload {_bold(mode)}:")
        relevant = [r for r in diag.offload_results if r.offload_mode == mode]
        for r in relevant:
            status = _ok("works") if r.works else _fail("BLOCKED")
            print(f"    {r.policy_name:18s} {status}")
            if not r.works:
                print(f"      reason: {r.reason}")


def _print_cli_sim(diag: CheckpointDiagnostic) -> None:
    cli = simulate_cli_parse(diag)
    for policy_name, info in cli.items():
        print(f"\n  {_bold('--quantization ' + policy_name)}:")
        if info["usable"]:
            print(f"    fuse_rule:   {info['fuse_rule']}")
            print(f"    sd_ops:      {info['sd_ops'] or '(none)'}")
            print(f"    module_ops:  {info['module_ops']}")
        else:
            print(f"    {_fail('Would fail at parse time:')}")
            print(f"    {info['error']}")


def _print_summary(diag: CheckpointDiagnostic) -> None:
    cli = simulate_cli_parse(diag)
    recommended = []
    for name, info in cli.items():
        if info["usable"]:
            recommended.append(name)

    if recommended:
        print(f"  Recommended: {_ok(', '.join(recommended))}")
    else:
        print("  No FP8 policy is compatible with this checkpoint.")

    # Show the first compatible example.
    for name in ("fp8-scaled-mm", "fp8-cast"):
        if name in cli and cli[name]["usable"]:
            ckpt = Path(diag.checkpoint_path).name
            print("\n  Example:")
            print("    python -m ltx_pipelines.ti2vid_two_stages \\")
            print(f"      --checkpoint-path {ckpt} \\")
            print(f"      --quantization {name} \\")
            print("      ...")
            break


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> None:
    parser = _build_parser()
    args = parser.parse_args(argv)

    ckpt_path = str(Path(args.checkpoint).expanduser().resolve())

    try:
        diag = inspect_checkpoint(ckpt_path)
    except FileNotFoundError as exc:
        print(f"\033[31mERROR: {exc}\033[0m", file=sys.stderr)
        sys.exit(1)

    # ---- header ----
    print(f"\n{_bold('Checkpoint Diagnostics')}")
    print(f"  Path:       {diag.checkpoint_path}")
    print(f"  Tensors:    {diag.total_tensors} (header keys)")

    dt_summary = ", ".join(f"{dt}: {cnt}" for dt, cnt in sorted(diag.weight_dtypes.items()))
    print(f"  Dtypes:     {dt_summary or '(none)'}")

    n_ps = diag.num_prequant_weight_scales
    n_bs = diag.num_prequant_bias_scales
    print(f"  Prequant:   {n_ps} weight_scale(s), {n_bs} bias_scale(s)")

    # ---- policies ----
    print(f"\n{_bold('fp8-cast')} (BF16 or prequant FP8 → cast to FP8 at load, upcast in forward)")
    _print_policy(diag.fp8_cast)

    print(
        f"\n{_bold('fp8-scaled-mm')} "
        f"(pre-quantized FP8 → torch._scaled_mm / TRT-LLM cublas_scaled_mm)"
    )
    _print_policy(diag.fp8_scaled_mm)

    # ---- offload ----
    print(f"\n{_bold('Offload (block streaming) compatibility')}")
    _print_offload(diag, args.offload_mode)

    # ---- CLI parse simulation ----
    print(f"\n{_bold('CLI parse simulation')}")
    _print_cli_sim(diag)

    # ---- recommendation ----
    print(f"\n{_bold('Summary')}")
    _print_summary(diag)
    print()


if __name__ == "__main__":
    main()
