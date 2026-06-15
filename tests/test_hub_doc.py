#!/usr/bin/env python3
# -*- coding:utf-8 -*-
# Copyright (c) Megvii, Inc. and its affiliates.

import os
import sys
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

# Imported after the path bootstrap. The generator is pure-stdlib and never
# imports torch or calls an entrypoint, so this test cannot download weights.
from tools.gen_hub_doc import (  # noqa: E402
    build_region,
    collect_signatures,
    current_region,
    parse_hubconf,
    render_block,
)


class TestHubDoc(unittest.TestCase):

    def setUp(self):
        self.hubconf = os.path.join(REPO_ROOT, "hubconf.py")
        self.models_dir = os.path.join(REPO_ROOT, "yolox", "models")
        self.doc = os.path.join(REPO_ROOT, "docs", "hub.md")
        self.dependencies, self.module, self.entrypoints = parse_hubconf(self.hubconf)
        self.signatures = collect_signatures(self.models_dir, self.entrypoints)

    def test_hubconf_is_parsed(self):
        self.assertTrue(self.entrypoints, "hubconf.py exposes no entrypoints")
        self.assertTrue(self.dependencies, "hubconf.py declares no dependencies")
        self.assertIsNotNone(self.module, "hubconf.py has no entrypoint import")

    def test_every_entrypoint_has_an_implementation(self):
        missing = [name for name in self.entrypoints if name not in self.signatures]
        self.assertEqual(
            missing, [],
            "hubconf.py exposes entrypoints without an implementation in "
            "yolox/models: {}".format(missing),
        )

    def test_block_lists_entrypoints_and_custom_example(self):
        block = render_block(
            self.dependencies, self.module, self.entrypoints, self.signatures
        )
        for name in self.entrypoints:
            self.assertIn(name, block)
        if "yolox_custom" in self.entrypoints:
            self.assertIn("yolox_custom", block)
            self.assertIn("exp_path", block)
            self.assertIn("ckpt_path", block)

    def test_doc_is_in_sync(self):
        self.assertTrue(
            os.path.exists(self.doc),
            "docs/hub.md is missing; run `python tools/gen_hub_doc.py`",
        )
        block = render_block(
            self.dependencies, self.module, self.entrypoints, self.signatures
        )
        with open(self.doc, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertEqual(
            current_region(content), build_region(block),
            "docs/hub.md is out of date; run `python tools/gen_hub_doc.py`",
        )


if __name__ == "__main__":
    unittest.main()
