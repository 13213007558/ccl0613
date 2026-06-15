# -*- coding: utf-8 -*-
"""CI test: validate Model Zoo table consistency between README.md and docs/model_zoo.md."""

import unittest

from tools.check_model_zoo import check


class TestModelZooConsistency(unittest.TestCase):
    """Ensure Model Zoo tables in README.md and docs/model_zoo.md stay in sync."""

    def test_model_zoo_consistency(self):
        errors = check()
        if errors:
            msg = "\n".join(f"  - {e}" for e in errors)
            self.fail(
                f"Model Zoo consistency check found {len(errors)} issue(s):\n{msg}"
            )


if __name__ == "__main__":
    unittest.main()
