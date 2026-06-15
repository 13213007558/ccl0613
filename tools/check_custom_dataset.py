#!/usr/bin/env python3
# -*- coding:utf-8 -*-
# Copyright (c) Megvii, Inc. and its affiliates.
"""
Validate that a custom Dataset + Exp satisfy the interfaces YOLOX needs for
training, evaluation and caching -- WITHOUT running a full training job.

The checks mirror exactly what the real pipelines touch:
  * training  : MosaicDetection -> pull_item / load_anno / input_dim, then the
                TrainTransform + DataLoader collate path (one sample / one batch).
  * evaluation: __getitem__ + ValTransform, the evaluator construction and the
                eval DataLoader collate path, plus the attributes the chosen
                evaluator reads back from the dataset (e.g. class_ids / coco).
  * caching   : CacheDataset subclassing and the read_img(index, use_cache=...)
                contract. A real RAM/disk cache is only built when you pass
                --cache, since that walks the whole dataset.

Usage:
    python tools/check_custom_dataset.py -f exps/example/custom/yolox_s.py
    python tools/check_custom_dataset.py -n yolox-s
    python tools/check_custom_dataset.py -f <exp.py> --cache ram
    python tools/check_custom_dataset.py -f <exp.py> data_dir datasets/mydata
"""

import argparse
import traceback

import numpy as np

import torch

from yolox.exp import get_exp


# --------------------------------------------------------------------------- #
# Tiny reporting helpers
# --------------------------------------------------------------------------- #
PASS, FAIL, WARN, SKIP, INFO = "PASS", "FAIL", "WARN", "SKIP", "INFO"
_MARK = {PASS: "[PASS]", FAIL: "[FAIL]", WARN: "[WARN]", SKIP: "[SKIP]", INFO: "[INFO]"}


class SkipCheck(Exception):
    """Raise inside a check body to mark it SKIPPED rather than FAILED."""


class Reporter:
    def __init__(self):
        self.records = []          # list of (section, name, status, msg)
        self._section = None

    def section(self, title):
        self._section = title
        print(f"\n==== {title} ====")

    def add(self, name, status, msg=""):
        self.records.append((self._section, name, status, msg))
        line = f"  {_MARK[status]} {name}"
        if msg:
            line += f": {msg}"
        print(line)

    def run(self, name, fn):
        """Run a check fn. It may return a str (-> PASS msg) or (status, msg)."""
        try:
            res = fn()
            if isinstance(res, tuple):
                status, msg = res
            else:
                status, msg = PASS, (res or "")
        except SkipCheck as e:
            status, msg = SKIP, str(e)
        except AssertionError as e:
            status, msg = FAIL, str(e) or "assertion failed"
        except Exception as e:  # noqa: BLE001 - diagnostic tool, surface everything
            status, msg = FAIL, f"{type(e).__name__}: {e}"
        self.add(name, status, msg)
        return status

    def try_build(self, name, fn):
        """Like run() but returns (status, value). value is None on failure."""
        try:
            value = fn()
            self.add(name, PASS, type(value).__name__)
            return PASS, value
        except SkipCheck as e:
            self.add(name, SKIP, str(e))
            return SKIP, None
        except Exception as e:  # noqa: BLE001
            self.add(name, FAIL, f"{type(e).__name__}: {e}")
            return FAIL, None

    @property
    def n_fail(self):
        return sum(1 for *_, s, _ in self.records if s == FAIL)

    @property
    def n_warn(self):
        return sum(1 for *_, s, _ in self.records if s == WARN)

    def summary(self):
        counts = {k: 0 for k in (PASS, FAIL, WARN, SKIP, INFO)}
        for _, _, status, _ in self.records:
            counts[status] += 1
        print("\n==== Summary ====")
        print(
            "  "
            + "  ".join(f"{_MARK[k]} {counts[k]}" for k in (PASS, FAIL, WARN, SKIP))
        )
        if self.n_fail:
            print("\n  FAILED checks:")
            for sec, name, status, msg in self.records:
                if status == FAIL:
                    print(f"    - [{sec}] {name}: {msg}")
        if self.n_fail:
            verdict = "FAILED"
        elif self.n_warn:
            verdict = "PASSED with warnings"
        else:
            verdict = "PASSED"
        print(f"\n  Overall: {verdict}")


# --------------------------------------------------------------------------- #
# Shared validators on a (img, labels, img_info, img_id) sample
# --------------------------------------------------------------------------- #
def _assert_sample(sample, where, expect_uint8_img=True):
    assert isinstance(sample, (tuple, list)) and len(sample) == 4, (
        f"{where} must return a 4-tuple (img, labels/target, img_info, img_id), "
        f"got {type(sample).__name__} of len "
        f"{len(sample) if hasattr(sample, '__len__') else '?'}"
    )
    img, labels, img_info, img_id = sample
    assert isinstance(img, np.ndarray), (
        f"{where}: img must be np.ndarray, got {type(img).__name__}"
    )
    assert img.ndim == 3, f"{where}: img must be HxWxC / CxHxW (ndim==3), got ndim={img.ndim}"
    if expect_uint8_img:
        assert img.dtype == np.uint8, (
            f"{where}: raw img should be uint8 (cv2 BGR), got {img.dtype}. "
            f"read_img/load_image is expected to return an unnormalized uint8 image."
        )
    assert isinstance(labels, np.ndarray), (
        f"{where}: labels must be np.ndarray, got {type(labels).__name__}"
    )
    assert labels.ndim == 2 and labels.shape[1] == 5, (
        f"{where}: labels must have shape (N, 5), got {labels.shape}"
    )
    assert hasattr(img_info, "__len__") and len(img_info) == 2, (
        f"{where}: img_info must be (height, width), got {img_info!r}"
    )
    assert img_id is not None, f"{where}: img_id must not be None (used during evaluation)"
    return img, labels, img_info, img_id


def _probe_indices(n, k):
    if n <= 0:
        return []
    pts = {0, n // 2, n - 1}
    pts.update(range(min(k, n)))
    return sorted(i for i in pts if 0 <= i < n)


# --------------------------------------------------------------------------- #
# Exp-level checks
# --------------------------------------------------------------------------- #
def check_exp(rep, exp):
    rep.section("Exp configuration")

    def _num_classes():
        nc = getattr(exp, "num_classes", None)
        assert isinstance(nc, int) and nc > 0, (
            f"exp.num_classes must be a positive int, got {nc!r}"
        )
        return f"num_classes={nc}"

    rep.run("exp.num_classes is set", _num_classes)

    def _input_size():
        h, w = exp.input_size
        assert h % 32 == 0 and w % 32 == 0, (
            f"input_size must be multiples of 32, got {exp.input_size}"
        )
        return f"input_size={tuple(exp.input_size)}"

    rep.run("input_size multiple of 32", _input_size)

    def _test_size():
        h, w = exp.test_size
        assert h % 32 == 0 and w % 32 == 0, (
            f"test_size must be multiples of 32, got {exp.test_size}"
        )
        return f"test_size={tuple(exp.test_size)}"

    rep.run("test_size multiple of 32", _test_size)

    def _model():
        model = exp.get_model()
        head_nc = getattr(getattr(model, "head", None), "num_classes", None)
        if head_nc is not None and head_nc != exp.num_classes:
            return (WARN, f"head.num_classes={head_nc} != exp.num_classes={exp.num_classes}")
        return f"model builds, head.num_classes={head_nc}"

    rep.run("get_model() builds with num_classes", _model)


# --------------------------------------------------------------------------- #
# Training-path checks
# --------------------------------------------------------------------------- #
def check_training(rep, exp, n_samples):
    from yolox.data import MosaicDetection, TrainTransform

    rep.section("Training dataset interface")

    status, ds = rep.try_build(
        "get_dataset(cache=False) constructs", lambda: exp.get_dataset(cache=False)
    )
    if ds is None:
        rep.add("remaining training checks", SKIP, "training dataset unavailable")
        return

    def _len():
        n = len(ds)
        assert n > 0, "len(dataset) must be > 0"
        return f"{n} images"

    rep.run("__len__ > 0", _len)

    def _input_dim():
        dim = ds.input_dim
        assert hasattr(dim, "__len__") and len(dim) == 2, (
            f"dataset.input_dim must be a length-2 (w,h); got {dim!r}. "
            f"Did you call super().__init__(input_dimension=...)?"
        )
        return f"input_dim={tuple(dim)}"

    rep.run("input_dim property (super().__init__ called)", _input_dim)

    n = len(ds)
    idxs = _probe_indices(n, n_samples)

    def _pull_item():
        for i in idxs:
            _assert_sample(ds.pull_item(i), f"pull_item({i})", expect_uint8_img=True)
        return f"pull_item ok on idx {idxs}"

    rep.run("pull_item() returns (img, labels, img_info, img_id)", _pull_item)

    def _load_anno():
        assert hasattr(ds, "load_anno"), "dataset.load_anno(index) is required by MixUp"
        for i in idxs:
            anno = ds.load_anno(i)
            assert isinstance(anno, np.ndarray) and anno.ndim == 2 and anno.shape[1] == 5, (
                f"load_anno({i}) must return ndarray (N,5), got "
                f"{getattr(anno, 'shape', type(anno).__name__)}"
            )
        return "load_anno ok"

    rep.run("load_anno() returns (N,5) labels", _load_anno)

    def _class_range():
        nc = exp.num_classes
        mx = -1
        for i in idxs:
            lab = ds.pull_item(i)[1]
            if lab.size:
                mx = max(mx, int(lab[:, 4].max()))
        if mx >= nc:
            return (
                WARN,
                f"found class index {mx} >= num_classes ({nc}); "
                f"class ids must be 0..num_classes-1",
            )
        return f"max class id seen = {mx} (< {nc})"

    rep.run("label class ids within [0, num_classes)", _class_range)

    # ---- the real training input path on a single sample ----
    def _mosaic():
        mosaic_ds = MosaicDetection(
            dataset=ds,
            mosaic=True,
            img_size=exp.input_size,
            preproc=TrainTransform(
                max_labels=120, flip_prob=exp.flip_prob, hsv_prob=exp.hsv_prob
            ),
            degrees=exp.degrees,
            translate=exp.translate,
            mosaic_scale=exp.mosaic_scale,
            mixup_scale=exp.mixup_scale,
            shear=exp.shear,
            enable_mixup=exp.enable_mixup,
            mosaic_prob=exp.mosaic_prob,
            mixup_prob=exp.mixup_prob,
        )
        # tuple index (enable_mosaic, idx) is what YoloBatchSampler feeds in.
        for flag in (True, False):
            img, target, _, _ = mosaic_ds[(flag, 0)]
            assert isinstance(img, np.ndarray) and img.ndim == 3 and img.shape[0] == 3, (
                f"MosaicDetection(mosaic={flag}) img must be CHW float; got shape "
                f"{getattr(img, 'shape', None)}"
            )
            assert (
                img.shape[1] == exp.input_size[0] and img.shape[2] == exp.input_size[1]
            ), (
                f"MosaicDetection(mosaic={flag}) img size {img.shape[1:]} "
                f"!= input_size {tuple(exp.input_size)}"
            )
            assert isinstance(target, np.ndarray) and target.ndim == 2 and target.shape[1] == 5, (
                f"MosaicDetection(mosaic={flag}) target must be (max_labels,5); got "
                f"{getattr(target, 'shape', None)}"
            )
        return "mosaic=True and mosaic=False paths both return (img, target, info, id)"

    rep.run("MosaicDetection getitem (mosaic + close-mosaic)", _mosaic)

    # ---- one real batch through the actual training DataLoader ----
    def _one_batch():
        exp.dataset = None  # force get_data_loader to (re)build from get_dataset
        saved_workers = exp.data_num_workers
        exp.data_num_workers = 0  # avoid spawning workers for a 1-batch probe
        try:
            bs = max(1, min(2, len(ds)))
            loader = exp.get_data_loader(batch_size=bs, is_distributed=False, no_aug=False)
            imgs, targets, _, _ = next(iter(loader))
        finally:
            exp.data_num_workers = saved_workers
            exp.dataset = None
        assert torch.is_tensor(imgs) and imgs.ndim == 4 and imgs.shape[1] == 3, (
            f"collated imgs must be tensor (B,3,H,W); got {tuple(imgs.shape)}"
        )
        assert torch.is_tensor(targets) and targets.ndim == 3 and targets.shape[-1] == 5, (
            f"collated targets must be tensor (B,max_labels,5); got {tuple(targets.shape)}"
        )
        return f"one batch collated: imgs={tuple(imgs.shape)}, targets={tuple(targets.shape)}"

    rep.run("get_data_loader yields one collated batch", _one_batch)


# --------------------------------------------------------------------------- #
# Evaluation-path checks
# --------------------------------------------------------------------------- #
def check_evaluation(rep, exp, n_samples):
    rep.section("Evaluation dataset & evaluator interface")

    status, eds = rep.try_build(
        "get_eval_dataset() constructs", lambda: exp.get_eval_dataset()
    )
    if eds is None:
        rep.add("remaining evaluation checks", SKIP, "eval dataset unavailable")
        return

    def _len():
        n = len(eds)
        assert n > 0, "len(eval dataset) must be > 0"
        return f"{n} images"

    rep.run("__len__ > 0", _len)

    def _getitem():
        for i in _probe_indices(len(eds), n_samples):
            sample = eds[i]
            # after ValTransform the image is CHW float32, so don't require uint8
            _assert_sample(sample, f"eval __getitem__[{i}]", expect_uint8_img=False)
        return "__getitem__ returns (img, target, img_info, img_id)"

    rep.run("__getitem__ returns 4-tuple (ValTransform)", _getitem)

    def _class_ids():
        assert hasattr(eds, "class_ids"), (
            "eval dataset must expose .class_ids "
            "(model class index -> category id) for the evaluator"
        )
        if len(eds.class_ids) != exp.num_classes:
            return (WARN, f"len(class_ids)={len(eds.class_ids)} != num_classes={exp.num_classes}")
        return f"class_ids length = {len(eds.class_ids)}"

    rep.run("dataset.class_ids present and sized", _class_ids)

    # Build the evaluator and check the attributes it will read back.
    status, evaluator = rep.try_build(
        "get_evaluator() constructs",
        lambda: exp.get_evaluator(batch_size=max(1, min(2, len(eds))), is_distributed=False),
    )

    if evaluator is not None:
        ev_name = type(evaluator).__name__

        def _evaluate_attr():
            assert hasattr(evaluator, "evaluate") and callable(evaluator.evaluate), (
                f"{ev_name} must implement evaluate(model, ...)"
            )
            return f"{ev_name}.evaluate present"

        rep.run("evaluator.evaluate() exists", _evaluate_attr)

        def _evaluator_backref():
            if "COCO" in ev_name:
                assert hasattr(eds, "coco"), (
                    "COCOEvaluator reads dataset.coco (a pycocotools COCO object) in "
                    "evaluate_prediction(); your eval dataset must expose it."
                )
                return "COCO evaluator: dataset.coco present"
            if "VOC" in ev_name:
                assert hasattr(eds, "evaluate_detections") and callable(
                    eds.evaluate_detections
                ), "VOCEvaluator calls dataset.evaluate_detections(all_boxes, output_dir)."
                return "VOC evaluator: dataset.evaluate_detections present"
            return (
                INFO,
                f"custom evaluator '{ev_name}': ensure it only reads "
                f"attributes your dataset exposes",
            )

        rep.run("evaluator <-> dataset back-references", _evaluator_backref)

        def _eval_batch():
            saved_workers = exp.data_num_workers
            exp.data_num_workers = 0
            try:
                imgs, _, info_imgs, ids = next(iter(evaluator.dataloader))
            finally:
                exp.data_num_workers = saved_workers
            assert torch.is_tensor(imgs) and imgs.ndim == 4, (
                f"eval imgs must be (B,3,H,W); got {tuple(imgs.shape)}"
            )
            assert hasattr(info_imgs, "__len__") and len(info_imgs) >= 2, (
                "collated info_imgs must yield height (info_imgs[0]) and width (info_imgs[1])"
            )
            assert ids is not None, "collated ids must not be None"
            return f"one eval batch collated: imgs={tuple(imgs.shape)}"

        rep.run("eval DataLoader yields one collated batch", _eval_batch)


# --------------------------------------------------------------------------- #
# Caching-path checks
# --------------------------------------------------------------------------- #
def check_caching(rep, exp, n_samples, cache_mode):
    from yolox.data.datasets import CacheDataset

    rep.section("Caching interface")

    status, ds = rep.try_build(
        "get_dataset(cache=False) constructs", lambda: exp.get_dataset(cache=False)
    )
    if ds is None:
        rep.add("remaining caching checks", SKIP, "dataset unavailable")
        return

    is_cache_ds = isinstance(ds, CacheDataset)

    def _subclass():
        if not is_cache_ds:
            return (
                WARN,
                "dataset is NOT a CacheDataset subclass -> --cache will be ignored. "
                "Training/eval still work; inherit CacheDataset to enable RAM/disk caching.",
            )
        return "dataset subclasses CacheDataset"

    rep.run("dataset inherits CacheDataset", _subclass)

    def _read_img():
        assert hasattr(ds, "read_img"), (
            "CacheDataset subclasses must implement read_img(self, index)"
        )
        for i in _probe_indices(len(ds), n_samples):
            # cache_images()/cal_cache_occupy() call read_img(index, use_cache=False);
            # this only works if read_img is wrapped with @cache_read_img.
            img = ds.read_img(i, use_cache=False)
            assert isinstance(img, np.ndarray), (
                f"read_img({i}) must return np.ndarray, got {type(img).__name__}"
            )
            assert img.nbytes > 0, f"read_img({i}) returned an empty image"
        return "read_img(index, use_cache=False) returns sized ndarray"

    if is_cache_ds:
        rep.run("read_img honors use_cache kwarg (@cache_read_img)", _read_img)
    else:
        rep.add("read_img honors use_cache kwarg (@cache_read_img)", SKIP, "not a CacheDataset")

    if cache_mode is None:
        rep.add(
            "build real ram|disk cache",
            SKIP,
            "pass --cache ram|disk to walk the whole dataset and validate the round-trip",
        )
        return

    if not is_cache_ds:
        rep.add(f"build real {cache_mode} cache", SKIP, "not a CacheDataset")
        return

    def _build_cache():
        cds = exp.get_dataset(cache=True, cache_type=cache_mode)
        if getattr(cds, "cache", False) is False:
            return (
                WARN,
                "caching was disabled at runtime (e.g. insufficient RAM); interface is fine",
            )
        # read back through the cache (use_cache defaults to True)
        img0 = cds.read_img(0)
        assert isinstance(img0, np.ndarray) and img0.nbytes > 0, (
            "cached read_img(0) did not return an image"
        )
        if cache_mode == "ram":
            assert getattr(cds, "imgs", None) is not None, (
                "RAM cache: dataset.imgs should be populated"
            )
        return f"{cache_mode} cache built and read back (img0 shape={img0.shape})"

    rep.run(f"build + read real {cache_mode} cache (full dataset)", _build_cache)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def make_parser():
    parser = argparse.ArgumentParser(
        "YOLOX custom dataset / Exp interface checker",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=__doc__,
    )
    parser.add_argument(
        "-f", "--exp_file", default=None, type=str, help="your Exp description file"
    )
    parser.add_argument(
        "-n", "--name", default=None, type=str, help="built-in exp name, e.g. yolox-s"
    )
    parser.add_argument(
        "--cache",
        default=None,
        choices=["ram", "disk"],
        help="also build a REAL cache of the whole dataset to validate the round-trip",
    )
    parser.add_argument(
        "--samples", default=4, type=int, help="number of dataset indices to probe per check"
    )
    parser.add_argument(
        "--skip", default="", type=str,
        help="comma-separated sections to skip: exp,train,eval,cache",
    )
    parser.add_argument(
        "opts",
        help="override exp values, e.g. data_dir datasets/mydata num_classes 3",
        default=None,
        nargs=argparse.REMAINDER,
    )
    return parser


def main():
    args = make_parser().parse_args()
    if args.exp_file is None and args.name is None:
        raise SystemExit("Please provide an Exp with -f <exp_file> or -n <exp_name>.")

    exp = get_exp(args.exp_file, args.name)
    if args.opts:
        exp.merge(args.opts)

    skip = {s.strip() for s in args.skip.split(",") if s.strip()}
    print(f"Checking Exp: {type(exp).__name__} (num_classes={getattr(exp, 'num_classes', '?')})")
    if skip:
        print(f"Skipping sections: {sorted(skip)}")

    rep = Reporter()
    try:
        if "exp" not in skip:
            check_exp(rep, exp)
        if "train" not in skip:
            check_training(rep, exp, args.samples)
        if "eval" not in skip:
            check_evaluation(rep, exp, args.samples)
        if "cache" not in skip:
            check_caching(rep, exp, args.samples, args.cache)
    except Exception:  # noqa: BLE001 - never let the harness crash without a report
        print("\nUnexpected error while running checks:\n" + traceback.format_exc())
        rep.add("checker harness", FAIL, "unexpected error (see traceback above)")

    rep.summary()
    raise SystemExit(1 if rep.n_fail else 0)


if __name__ == "__main__":
    main()
