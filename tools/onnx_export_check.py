#!/usr/bin/env python3
# -*- coding:utf-8 -*-
# Copyright (c) Megvii, Inc. and its affiliates.

"""
ONNX Export Configuration Self-Check Tool for YOLOX.

Can be used as:
  1. Standalone script:  python tools/onnx_export_check.py -n yolox-s --dynamic
  2. Importable module:  from onnx_export_check import print_onnx_export_report

Prints a configuration summary, diagnostic warnings, and the matching
ONNXRuntime inference command *before* doing the real export.
"""

import argparse
import sys
import textwrap
from typing import List, Optional, Tuple


# ────────────────────────────────────────────────────────────────────
# Report formatting helpers
# ────────────────────────────────────────────────────────────────────

_WIDTH = 62


def _sep(char: str = "─") -> str:
    return char * _WIDTH


def _row(key: str, value: str) -> str:
    return f"  {key:<26s} {value}"


def _header(title: str) -> str:
    pad = (_WIDTH - len(title) - 2) // 2
    return f"{'─' * pad} {title} {'─' * pad}"


# ────────────────────────────────────────────────────────────────────
# Core report function
# ────────────────────────────────────────────────────────────────────

def print_onnx_export_report(
    *,
    output_name: str = "yolox.onnx",
    input_name: str = "images",
    output_node_name: str = "output",
    opset: int = 11,
    batch_size: int = 1,
    dynamic: bool = False,
    no_onnxsim: bool = False,
    decode_in_inference: bool = False,
    test_size: Tuple[int, int] = (640, 640),
    num_classes: int = 80,
    use_p6: bool = False,
) -> int:
    """Print an ONNX export configuration report and return the number of warnings.

    Returns:
        Number of warnings issued (0 means clean config).
    """
    warnings: List[str] = []
    hints: List[str] = []

    # ── Derived info ──────────────────────────────────────────────
    h, w = test_size
    strides = [8, 16, 32] if not use_p6 else [8, 16, 32, 64]
    n_anchors = sum((h // s) * (w // s) for s in strides)
    out_channels = 5 + num_classes  # 4 bbox + 1 obj + classes
    input_shape_str = f"({batch_size}, 3, {h}, {w})"
    if dynamic:
        input_shape_str = f"('batch', 3, {h}, {w})"

    if decode_in_inference:
        output_shape_str = f"('batch', {n_anchors}, {out_channels})  [decoded: xywh + obj + cls]"
    else:
        output_shape_str = f"('batch', {n_anchors}, {out_channels})  [raw, needs demo_postprocess()]"

    # ── Diagnostic checks ─────────────────────────────────────────

    # 1) dynamic + decode_in_inference
    if dynamic and decode_in_inference:
        warnings.append(
            "DYNAMIC + DECODE_IN_INFERENCE: Anchor grids are computed with "
            "fixed spatial dimensions inside the ONNX graph. Dynamic batch "
            "does NOT change spatial dims (only axis 0), so this is usually "
            "safe for batch-only dynamic. However, if you also need dynamic "
            "H/W, this will produce incorrect results."
        )

    # 2) opset version
    if opset < 10:
        warnings.append(
            f"OPSET {opset} is very old and may lack support for modern "
            "operators. Consider using opset >= 11."
        )
    elif opset > 17:
        warnings.append(
            f"OPSET {opset} is very new; not all ONNXRuntime versions "
            "support it. Check your ORT version compatibility."
        )

    # 3) decode mode reminders
    if not decode_in_inference:
        hints.append(
            "decode_in_inference=False (default): The ONNX output is raw "
            "predictions. The ONNXRuntime demo MUST call demo_postprocess() "
            "to apply anchor decode. The default onnx_inference.py already "
            "does this."
        )
    else:
        hints.append(
            "decode_in_inference=True: Decode is baked into the ONNX graph. "
            "The ONNXRuntime demo must NOT call demo_postprocess() again "
            "(double-decode will produce garbage). Use --decode_in_inference "
            "flag in onnx_inference.py."
        )

    # 4) onnxsim
    if no_onnxsim:
        hints.append(
            "onnxsim disabled: The exported model may contain redundant "
            "nodes. Consider enabling onnxsim for a smaller, cleaner graph."
        )

    # 5) batch size + dynamic
    if batch_size > 1 and not dynamic:
        warnings.append(
            f"BATCH_SIZE={batch_size} without --dynamic: The model is fixed "
            f"to batch={batch_size}. You cannot run inference with a "
            "different batch size."
        )

    if dynamic:
        hints.append(
            "Dynamic batch enabled: axis 0 of input and output will be "
            "variable. You can pass any batch size at inference time."
        )

    # 6) OpenVINO hint
    if opset == 10:
        hints.append(
            "Opset 10 is recommended for OpenVINO conversion."
        )

    # ── Build matching ORT command ────────────────────────────────
    ort_cmd_parts = [
        "python3 demo/ONNXRuntime/onnx_inference.py",
        f"-m {output_name}",
        "-i <IMAGE_PATH>",
        "-s 0.3",
        f"--input_shape {h},{w}",
    ]
    if decode_in_inference:
        ort_cmd_parts.append("--decode_in_inference")
    ort_command = " \\\n    ".join(ort_cmd_parts)

    # ── Print report ──────────────────────────────────────────────
    lines = []
    lines.append("")
    lines.append(_sep("═"))
    lines.append(_header("YOLOX ONNX Export Configuration Report"))
    lines.append(_sep("═"))

    lines.append(_header("Export Parameters"))
    lines.append(_row("Output file:", output_name))
    lines.append(_row("Input node name:", input_name))
    lines.append(_row("Output node name:", output_node_name))
    lines.append(_row("Opset version:", str(opset)))
    lines.append(_row("Batch size:", str(batch_size)))
    lines.append(_row("Dynamic batch:", "ON" if dynamic else "OFF"))
    lines.append(_row("onnxsim:", "OFF (skipped)" if no_onnxsim else "ON"))
    lines.append(_row("decode_in_inference:", "ON (baked in graph)" if decode_in_inference else "OFF (post-process)"))

    lines.append("")
    lines.append(_header("Derived Info"))
    lines.append(_row("Input shape:", input_shape_str))
    lines.append(_row("Output shape:", output_shape_str))
    lines.append(_row("Strides:", str(strides)))
    lines.append(_row("Total anchors:", str(n_anchors)))
    lines.append(_row("Output channels:", f"{out_channels} (4+1+{num_classes})"))

    if hints:
        lines.append("")
        lines.append(_header("Info / Hints"))
        for i, h in enumerate(hints, 1):
            lines.append(f"  [{i}] {h}")

    if warnings:
        lines.append("")
        lines.append(_header("Warnings"))
        for i, w in enumerate(warnings, 1):
            lines.append(f"  [!] {w}")

    lines.append("")
    lines.append(_header("Matching ONNXRuntime Command"))
    lines.append(textwrap.indent(ort_command, "    "))
    lines.append("")
    lines.append(_sep("═"))

    if not warnings:
        lines.append("  Status: OK - No warnings detected.")
    else:
        lines.append(f"  Status: {len(warnings)} WARNING(S) - Please review above.")
    lines.append(_sep("═"))
    lines.append("")

    print("\n".join(lines))
    return len(warnings)


# ────────────────────────────────────────────────────────────────────
# Standalone CLI
# ────────────────────────────────────────────────────────────────────

def make_parser():
    parser = argparse.ArgumentParser(
        "YOLOX ONNX Export Configuration Self-Check",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""\
            Examples:
              python tools/onnx_export_check.py -n yolox-s
              python tools/onnx_export_check.py -n yolox-s --dynamic --opset 13
              python tools/onnx_export_check.py -f exps/default/yolox_s.py --decode_in_inference
        """),
    )
    parser.add_argument("--output-name", type=str, default="yolox.onnx")
    parser.add_argument("--input", default="images", type=str)
    parser.add_argument("--output", default="output", type=str)
    parser.add_argument("-o", "--opset", default=11, type=int)
    parser.add_argument("--batch-size", type=int, default=1)
    parser.add_argument("--dynamic", action="store_true")
    parser.add_argument("--no-onnxsim", action="store_true")
    parser.add_argument("--decode_in_inference", action="store_true")
    parser.add_argument("-f", "--exp_file", default=None, type=str)
    parser.add_argument("-expn", "--experiment-name", type=str, default=None)
    parser.add_argument("-n", "--name", type=str, default=None)
    parser.add_argument(
        "opts", default=None, nargs=argparse.REMAINDER,
        help="Modify config options using the command-line",
    )
    return parser


def main():
    args = make_parser().parse_args()

    from yolox.exp import get_exp
    exp = get_exp(args.exp_file, args.name)
    exp.merge(args.opts)

    n_warnings = print_onnx_export_report(
        output_name=args.output_name,
        input_name=args.input,
        output_node_name=args.output,
        opset=args.opset,
        batch_size=args.batch_size,
        dynamic=args.dynamic,
        no_onnxsim=args.no_onnxsim,
        decode_in_inference=args.decode_in_inference,
        test_size=exp.test_size,
        num_classes=exp.num_classes,
    )
    sys.exit(1 if n_warnings > 0 else 0)


if __name__ == "__main__":
    main()
