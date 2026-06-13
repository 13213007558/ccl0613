# Copyright 2013-2014 MongoDB, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
# http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Tests for the System V service installer.

These exercise install()/uninstall() against a temporary root directory so
that the real /etc and /var trees are never modified.
"""

import importlib
import pathlib
import shutil
import sys
import tempfile
from unittest import mock

sys.path[0:0] = [""]  # noqa

from tests import unittest

# The module file name contains a hyphen, so it cannot be imported with a
# normal ``import`` statement; load it through importlib instead.
sysv = importlib.import_module("mongo_connector.service.system-v")

PACKAGE_DIR = pathlib.Path(sysv.__file__).resolve().parent


class TestSystemVService(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(self.root), ignore_errors=True)

        # Mirror the directories that already exist on a real Linux system.
        # /etc/init.d is intentionally left out so install() has to create it.
        (self.root / "var" / "log").mkdir(parents=True)
        (self.root / "etc").mkdir(parents=True)

        self.log_path = self.root / "var" / "log" / "mongo-connector"
        self.init_script = self.root / "etc" / "init.d" / "mongo-connector"
        self.config_file = self.root / "etc" / "mongo-connector.json"

        for name, value in (
            ("log_path", self.log_path),
            ("init_script", self.init_script),
            ("config_file", self.config_file),
        ):
            patcher = mock.patch.object(sysv, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_install_creates_paths_and_copies_resources(self):
        init_dir = self.init_script.parent
        # The original bug crashed on this directory creation because
        # pathlib.Path has no .dirname()/.makedirs_p(); confirm it is absent
        # beforehand so we know install() is what creates it.
        self.assertFalse(init_dir.exists())

        sysv.install()

        # Path creation.
        self.assertTrue(self.log_path.is_dir())
        self.assertTrue(init_dir.is_dir())

        # Resource copying: copied files match the packaged sources exactly.
        self.assertTrue(self.config_file.is_file())
        self.assertEqual(
            self.config_file.read_bytes(),
            (PACKAGE_DIR / "config.json").read_bytes(),
        )
        self.assertTrue(self.init_script.is_file())
        self.assertEqual(
            self.init_script.read_bytes(),
            (PACKAGE_DIR / "System V init").read_bytes(),
        )

    def test_install_is_idempotent_when_init_dir_exists(self):
        # Pre-create the init.d directory to exercise the exist_ok path.
        self.init_script.parent.mkdir(parents=True)
        sysv.install()  # must not raise
        self.assertTrue(self.init_script.is_file())

    def test_uninstall_removes_installed_resources(self):
        sysv.install()
        sysv.uninstall()
        self.assertFalse(self.log_path.exists())
        self.assertFalse(self.config_file.exists())
        self.assertFalse(self.init_script.exists())


if __name__ == "__main__":
    unittest.main()
