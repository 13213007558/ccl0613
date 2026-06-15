#!/usr/bin/env python3
# Copyright (c) Megvii, Inc. and its affiliates.

import os
import sys
import random
import time
import warnings
from loguru import logger

import torch
import torch.backends.cudnn as cudnn

from yolox.exp import Exp, get_exp
from yolox.core import Trainer
from yolox.utils import configure_module, configure_omp
from yolox.tools.train import make_parser


class AssignVisualizer(Trainer):

    def __init__(self, exp: Exp, args):
        super().__init__(exp, args)
        self.batch_cnt = 0
        self.vis_dir = os.path.join(self.file_name, "vis")
        os.makedirs(self.vis_dir, exist_ok=True)

    def train_one_iter(self):
        iter_start_time = time.time()

        inps, targets = self.prefetcher.next()
        inps = inps.to(self.data_type)
        targets = targets.to(self.data_type)
        targets.requires_grad = False
        inps, targets = self.exp.preprocess(inps, targets, self.input_size)
        data_end_time = time.time()

        with torch.cuda.amp.autocast(enabled=self.amp_training):
            path_prefix = os.path.join(self.vis_dir, f"assign_vis_{self.batch_cnt}_")
            self.model.visualize(inps, targets, path_prefix)

        if self.use_model_ema:
            self.ema_model.update(self.model)

        iter_end_time = time.time()
        self.meter.update(
            iter_time=iter_end_time - iter_start_time,
            data_time=data_end_time - iter_start_time,
        )
        self.batch_cnt += 1
        if self.batch_cnt >= self.args.max_batch:
            sys.exit(0)

    def after_train(self):
        logger.info("Finish visualize assignment, exit...")


def assign_vis_parser():
    parser = make_parser()
    parser.add_argument("--max-batch", type=int, default=1, help="max batch of images to visualize")
    parser.add_argument(
        "--dry-run",
        dest="dry_run",
        action="store_true",
        help="only print the visualization plan (exp, max-batch, results dir) and exit without running",
    )
    return parser


def log_vis_plan(exp: Exp, args, save_dir):
    if args.exp_file is not None:
        exp_source = f"exp file '{args.exp_file}'"
    elif args.name is not None:
        exp_source = f"model name '{args.name}'"
    else:
        exp_source = "default (no -f/-n given)"

    plan = (
        "\n-------------------- assignment visualization plan --------------------\n"
        f"  exp:          {exp_source} (resolved exp name: {exp.exp_name})\n"
        f"  devices:      {args.devices}\n"
        f"  batch size:   {args.batch_size}\n"
        f"  max batches:  {args.max_batch} "
        f"(only the first {args.max_batch} batch(es) will be visualized)\n"
        f"  results dir:  {save_dir}\n"
        "-----------------------------------------------------------------------"
    )
    logger.info(plan)


@logger.catch
def main(exp: Exp, args):
    save_dir = os.path.join(exp.output_dir, args.experiment_name, "vis")
    log_vis_plan(exp, args, save_dir)
    if args.dry_run:
        logger.info("Dry run only: no images will be visualized. Exiting.")
        return

    if exp.seed is not None:
        random.seed(exp.seed)
        torch.manual_seed(exp.seed)
        cudnn.deterministic = True
        warnings.warn(
            "You have chosen to seed training. This will turn on the CUDNN deterministic setting, "
            "which can slow down your training considerably! You may see unexpected behavior "
            "when restarting from checkpoints."
        )

    # set environment variables for distributed training
    configure_omp()
    cudnn.benchmark = True

    visualizer = AssignVisualizer(exp, args)
    visualizer.train()


if __name__ == "__main__":
    configure_module()
    args = assign_vis_parser().parse_args()
    exp = get_exp(args.exp_file, args.name)
    exp.merge(args.opts)

    if not args.experiment_name:
        args.experiment_name = exp.exp_name

    main(exp, args)
