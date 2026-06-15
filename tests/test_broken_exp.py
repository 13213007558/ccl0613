#!/usr/bin/env python3
"""Deliberately broken dataset for testing error detection."""

import numpy as np
from torch.utils.data import Dataset as TorchDataset


class Exp:
    """Broken Exp — missing most required attributes and methods."""

    def __init__(self):
        self.num_classes = 10


class BadDataset(TorchDataset):
    """Broken dataset — wrong parent, missing methods."""

    def __init__(self):
        self.data = [1, 2, 3]

    def __len__(self):
        return len(self.data)

    def __getitem__(self, index):
        # Wrong return format: only 2 items instead of 4
        return self.data[index], None
