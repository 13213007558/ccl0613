#!/usr/bin/env python3
# -*- coding:utf-8 -*-
"""
Minimal standalone Dataset example for testing check_custom_dataset.py
in --mode dataset.
"""

import copy
import numpy as np
from yolox.data.datasets.datasets_wrapper import Dataset


class MyCustomDataset(Dataset):
    """Simple Dataset subclass without caching."""

    def __init__(self, input_dimension=(416, 416), img_size=(416, 416), preproc=None, **kwargs):
        super().__init__(input_dimension)
        self.img_size = img_size
        self.preproc = preproc
        self.num_imgs = 10

        rng = np.random.RandomState(0)
        self._imgs = [rng.randint(0, 256, (64, 64, 3), dtype=np.uint8) for _ in range(self.num_imgs)]
        self._annos = []
        for _ in range(self.num_imgs):
            n = rng.randint(1, 4)
            boxes = np.zeros((n, 5), dtype=np.float32)
            boxes[:, :4] = rng.uniform(0, 64, (n, 4))
            boxes[:, 4] = rng.randint(0, 3, n)
            self._annos.append(boxes)

    def __len__(self):
        return self.num_imgs

    def load_anno(self, index):
        return self._annos[index]

    def pull_item(self, index):
        img = self._imgs[index]
        target = copy.deepcopy(self._annos[index])
        img_info = (64, 64)
        return img, target, img_info, index

    @Dataset.mosaic_getitem
    def __getitem__(self, index):
        img, target, img_info, img_id = self.pull_item(index)
        if self.preproc is not None:
            img, target = self.preproc(img, target, self.input_dim)
        return img, target, img_info, img_id
