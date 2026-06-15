#!/usr/bin/env python3
# -*- coding:utf-8 -*-
# Copyright (c) Megvii, Inc. and its affiliates.

import os
import tempfile
import unittest

import torch

from yolox.exp import get_exp


class TestTorchScriptExport(unittest.TestCase):
    """Lightweight validation for tools/export_torchscript.py.

    These tests mirror what the export script does: build a model via
    ``get_exp``, switch to eval mode, trace with ``torch.jit.trace``,
    then verify the saved artifact can be reloaded and produces
    consistent outputs.
    """

    def setUp(self):
        self.exp = get_exp(exp_name="yolox-s")
        self.model = self.exp.get_model()
        self.model.eval()
        # Use a small dummy so tests are fast; test_size is (640, 640)
        # but trace works with any spatial dims.
        self.dummy_input = torch.randn(
            1, 3, self.exp.test_size[0], self.exp.test_size[1]
        )

    def test_torchscript_trace_and_load(self):
        """Trace -> save -> load -> compare outputs."""
        self.model.head.decode_in_inference = True

        traced = torch.jit.trace(self.model, self.dummy_input)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "yolox.torchscript.pt")
            traced.save(path)

            # Verify file was created and is non-empty
            self.assertTrue(os.path.isfile(path))
            self.assertGreater(os.path.getsize(path), 0)

            # Reload and compare
            loaded = torch.jit.load(path)
            loaded.eval()

        with torch.no_grad():
            expected = traced(self.dummy_input)
            actual = loaded(self.dummy_input)

        self.assertTrue(
            torch.allclose(expected, actual, atol=1e-5),
            "Loaded TorchScript model output differs from traced model.",
        )

    def test_decode_in_inference_flag(self):
        """Verify decode_in_inference=True vs False produce different outputs.

        Both modes output shape [batch, n_anchors, 5 + num_classes], but:
        - True:  coordinates are decoded to pixel space (grid + offset) * stride
        - False: coordinates are raw network predictions (not decoded)
        """
        num_classes = self.exp.num_classes
        expected_channels = 5 + num_classes  # 4 bbox + 1 obj + num_classes

        with torch.no_grad():
            # --- decode_in_inference = True ---
            self.model.head.decode_in_inference = True
            traced_decoded = torch.jit.trace(self.model, self.dummy_input)
            out_decoded = traced_decoded(self.dummy_input)

            # --- decode_in_inference = False ---
            self.model.head.decode_in_inference = False
            traced_raw = torch.jit.trace(self.model, self.dummy_input)
            out_raw = traced_raw(self.dummy_input)

        # Both should be 3-D: [batch, n_anchors, channels]
        self.assertEqual(out_decoded.dim(), 3)
        self.assertEqual(out_raw.dim(), 3)
        self.assertEqual(out_decoded.shape[0], 1)
        self.assertEqual(out_raw.shape[0], 1)
        self.assertEqual(out_decoded.shape[2], expected_channels)
        self.assertEqual(out_raw.shape[2], expected_channels)

        # Anchor counts should match across modes
        self.assertEqual(out_decoded.shape[1], out_raw.shape[1])

        # Values must differ: decoded applies (grid + offset)*stride and
        # exp(raw)*stride, so coordinates will not match raw predictions.
        self.assertFalse(
            torch.allclose(out_decoded, out_raw, atol=1e-3),
            "decode_in_inference=True and False produced identical outputs; "
            "the decode step should transform coordinates.",
        )


if __name__ == "__main__":
    unittest.main()
