#!/usr/bin/env python3
# -*- coding:utf-8 -*-
# Copyright (c) Megvii, Inc. and its affiliates.

import argparse
import os
import sys

from loguru import logger

import torch
from torch import nn

from yolox.exp import get_exp
from yolox.models.network_blocks import SiLU
from yolox.utils import replace_module


def make_parser():
    parser = argparse.ArgumentParser("YOLOX onnx deploy")
    parser.add_argument(
        "--output-name", type=str, default="yolox.onnx", help="output name of models"
    )
    parser.add_argument(
        "--input", default="images", type=str, help="input node name of onnx model"
    )
    parser.add_argument(
        "--output", default="output", type=str, help="output node name of onnx model"
    )
    parser.add_argument(
        "-o", "--opset", default=11, type=int, help="onnx opset version"
    )
    parser.add_argument("--batch-size", type=int, default=1, help="batch size")
    parser.add_argument(
        "--dynamic", action="store_true", help="whether the input shape should be dynamic or not"
    )
    parser.add_argument("--no-onnxsim", action="store_true", help="use onnxsim or not")
    parser.add_argument(
        "-f",
        "--exp_file",
        default=None,
        type=str,
        help="experiment description file",
    )
    parser.add_argument("-expn", "--experiment-name", type=str, default=None)
    parser.add_argument("-n", "--name", type=str, default=None, help="model name")
    parser.add_argument("-c", "--ckpt", default=None, type=str, help="ckpt path")
    parser.add_argument(
        "opts",
        help="Modify config options using the command-line",
        default=None,
        nargs=argparse.REMAINDER,
    )
    parser.add_argument(
        "--decode_in_inference",
        action="store_true",
        help="decode in inference or not"
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="print export configuration report and exit without exporting",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="export with random weights (no checkpoint needed) to verify the pipeline",
    )

    return parser


@logger.catch
def main():
    args = make_parser().parse_args()
    logger.info("args value: {}".format(args))
    exp = get_exp(args.exp_file, args.name)
    exp.merge(args.opts)

    if not args.experiment_name:
        args.experiment_name = exp.exp_name

    # ── Configuration self-check report ───────────────────────────
    # Import the shared report helper (same directory)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from onnx_export_check import print_onnx_export_report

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

    if args.check:
        logger.info("--check mode: exiting without export.")
        sys.exit(1 if n_warnings > 0 else 0)

    model = exp.get_model()

    # ── Dry-run mode: skip checkpoint loading ─────────────────────
    if args.dry_run:
        logger.info("--dry-run: using random weights (no checkpoint loaded).")
    else:
        if args.ckpt is None:
            file_name = os.path.join(exp.output_dir, args.experiment_name)
            ckpt_file = os.path.join(file_name, "best_ckpt.pth")
        else:
            ckpt_file = args.ckpt

        # load the model state dict
        ckpt = torch.load(ckpt_file, map_location="cpu")

        if "model" in ckpt:
            ckpt = ckpt["model"]
        model.load_state_dict(ckpt)
        logger.info("loading checkpoint done.")

    model.eval()
    model = replace_module(model, nn.SiLU, SiLU)
    model.head.decode_in_inference = args.decode_in_inference

    dummy_input = torch.randn(args.batch_size, 3, exp.test_size[0], exp.test_size[1])

    _onnx_export_fn = getattr(torch.onnx, '_export', None) or torch.onnx.export
    _onnx_export_fn(
        model,
        dummy_input,
        args.output_name,
        input_names=[args.input],
        output_names=[args.output],
        dynamic_axes={args.input: {0: 'batch'},
                      args.output: {0: 'batch'}} if args.dynamic else None,
        opset_version=args.opset,
    )
    logger.info("generated onnx model named {}".format(args.output_name))

    if not args.no_onnxsim:
        import onnx
        from onnxsim import simplify

        # use onnx-simplifier to reduce reduent model.
        onnx_model = onnx.load(args.output_name)
        model_simp, check = simplify(onnx_model)
        assert check, "Simplified ONNX model could not be validated"
        onnx.save(model_simp, args.output_name)
        logger.info("generated simplified onnx model named {}".format(args.output_name))

    # ── Dry-run: validate ONNX graph + ORT dummy inference ────────
    if args.dry_run:
        _dry_run_validate(args)


def _dry_run_validate(args):
    """Validate the exported ONNX model: graph check + ONNXRuntime dummy inference."""
    import numpy as np

    try:
        import onnx
        onnx_model = onnx.load(args.output_name)
        onnx.checker.check_model(onnx_model)
        logger.info("[dry-run] ONNX graph check passed.")
    except ImportError:
        logger.warning("[dry-run] 'onnx' package not installed; skipping graph check.")

    try:
        import onnxruntime as ort
        session = ort.InferenceSession(args.output_name)

        # Build dummy input matching the model's expected shape
        input_info = session.get_inputs()[0]
        input_name = input_info.name
        shape = [d if isinstance(d, int) else 1 for d in input_info.shape]
        dummy = np.random.randn(*shape).astype(np.float32)

        outputs = session.run(None, {input_name: dummy})
        out_shape = outputs[0].shape
        logger.info(
            "[dry-run] ONNXRuntime inference OK. "
            "Output shape: {}".format(out_shape)
        )

        if args.decode_in_inference:
            logger.info(
                "[dry-run] Output is decoded (decode_in_inference=True). "
                "Skip demo_postprocess() in ONNXRuntime."
            )
        else:
            logger.info(
                "[dry-run] Output is raw (decode_in_inference=False). "
                "Call demo_postprocess() in ONNXRuntime."
            )
    except ImportError:
        logger.warning(
            "[dry-run] 'onnxruntime' package not installed; "
            "skipping ORT inference check."
        )


if __name__ == "__main__":
    main()
