#!/usr/bin/env python3
# -*- coding:utf-8 -*-
"""
Synthetic custom dataset & exp for testing check_custom_dataset.py.
This file demonstrates the MINIMUM viable implementation for both
a custom Dataset and Exp that pass all YOLOX validation checks.
"""

import copy
import os

import cv2
import numpy as np

from yolox.data.datasets.datasets_wrapper import CacheDataset, cache_read_img
from yolox.data import TrainTransform, ValTransform


class SyntheticDataset(CacheDataset):
    """A tiny synthetic dataset: 20 random images with random bboxes."""

    NUM_CLASSES = 5
    NUM_IMGS = 20

    def __init__(
        self,
        input_dimension=(416, 416),
        img_size=(416, 416),
        preproc=None,
        cache=False,
        cache_type="ram",
        name="train",
        **kwargs,
    ):
        self.img_size = img_size
        self.preproc = preproc
        self.name = name
        self.num_imgs = self.NUM_IMGS
        self.class_ids = list(range(self.NUM_CLASSES))

        # Pre-generate random annotations: each image has 1-5 boxes
        self.annotations = []
        rng = np.random.RandomState(42)
        for i in range(self.num_imgs):
            n_boxes = rng.randint(1, 6)
            h, w = img_size
            boxes = np.zeros((n_boxes, 5), dtype=np.float32)
            for j in range(n_boxes):
                x1 = rng.uniform(0, w * 0.5)
                y1 = rng.uniform(0, h * 0.5)
                x2 = x1 + rng.uniform(w * 0.1, w * 0.5)
                y2 = y1 + rng.uniform(h * 0.1, h * 0.5)
                boxes[j, :4] = [x1, y1, x2, y2]
                boxes[j, 4] = rng.randint(0, self.NUM_CLASSES)
            img_info = (h, w)
            resized_info = (h, w)
            self.annotations.append((boxes, img_info, resized_info))

        # Generate synthetic "images" in RAM (small 64x64 to save memory)
        self._synth_imgs = []
        for i in range(self.num_imgs):
            img = rng.randint(0, 256, (64, 64, 3), dtype=np.uint8)
            self._synth_imgs.append(img)

        super().__init__(
            input_dimension=input_dimension,
            num_imgs=self.num_imgs,
            data_dir="/tmp",
            cache_dir_name=f"synth_cache_{name}",
            path_filename=[f"img_{i}.jpg" for i in range(self.num_imgs)],
            cache=cache,
            cache_type=cache_type,
        )

    def __len__(self):
        return self.num_imgs

    def load_anno(self, index):
        return self.annotations[index][0]

    def load_anno_from_ids(self, index):
        return self.annotations[index]

    @cache_read_img(use_cache=True)
    def read_img(self, index):
        # Return a resized version of the synthetic image
        img = self._synth_imgs[index]
        r = min(self.img_size[0] / img.shape[0], self.img_size[1] / img.shape[1])
        resized = cv2.resize(
            img,
            (int(img.shape[1] * r), int(img.shape[0] * r)),
            interpolation=cv2.INTER_LINEAR,
        ).astype(np.uint8)
        return resized

    def pull_item(self, index):
        target, img_info, _ = self.annotations[index]
        img = self.read_img(index)
        return img, copy.deepcopy(target), img_info, index

    @CacheDataset.mosaic_getitem
    def __getitem__(self, index):
        img, target, img_info, img_id = self.pull_item(index)
        if self.preproc is not None:
            img, target = self.preproc(img, target, self.input_dim)
        return img, target, img_info, img_id


# ─── Experiment config ──────────────────────────────────────────────

from yolox.exp import Exp as MyExp


class Exp(MyExp):
    def __init__(self):
        super().__init__()
        self.num_classes = SyntheticDataset.NUM_CLASSES
        self.depth = 0.33
        self.width = 0.50
        self.input_size = (416, 416)
        self.test_size = (416, 416)
        self.max_epoch = 10
        self.warmup_epochs = 2
        self.exp_name = "synthetic_test"

    def get_dataset(self, cache=False, cache_type="ram"):
        return SyntheticDataset(
            input_dimension=self.input_size,
            img_size=self.input_size,
            preproc=TrainTransform(
                max_labels=50,
                flip_prob=self.flip_prob,
                hsv_prob=self.hsv_prob,
            ),
            cache=cache,
            cache_type=cache_type,
        )

    def get_eval_dataset(self, **kwargs):
        return SyntheticDataset(
            input_dimension=self.test_size,
            img_size=self.test_size,
            preproc=ValTransform(),
            name="val",
        )

    def get_evaluator(self, batch_size, is_distributed, testdev=False, legacy=False):
        # Return a minimal evaluator stub
        from yolox.evaluators import COCOEvaluator

        return COCOEvaluator(
            dataloader=self.get_eval_loader(batch_size, is_distributed),
            img_size=self.test_size,
            confthre=self.test_conf,
            nmsthre=self.nmsthre,
            num_classes=self.num_classes,
            testdev=testdev,
        )
