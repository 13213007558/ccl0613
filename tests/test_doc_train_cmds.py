#!/usr/bin/env python3
# -*- coding:utf-8 -*-
# Copyright (c) Megvii, Inc. and its affiliates.

import unittest

from yolox.tools.check_doc_train_cmds import check_docs


class TestDocTrainCmds(unittest.TestCase):

    def test_doc_training_examples_match_real_entrypoints(self):
        problems = check_docs()
        self.assertEqual(
            problems,
            [],
            msg="Docs reference training configs that do not match exps/default "
                "or tools/train.py:\n" + "\n".join(problems),
        )


if __name__ == "__main__":
    unittest.main()
