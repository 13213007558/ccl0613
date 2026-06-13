"""Tests for the System V service install/uninstall script.

These tests use a temporary directory to avoid writing to /etc or /var.
"""

import os
import pathlib
import shutil
import unittest
from unittest import mock

from mongo_connector.service import system_v


class TestSystemVInstall(unittest.TestCase):
    """Test install() and uninstall() against a temporary filesystem."""

    def setUp(self):
        # Create a temp root that stands in for /
        self.tmp = pathlib.Path(os.environ.get("TMPDIR", "/tmp")) / "svc_test"
        if self.tmp.exists():
            shutil.rmtree(self.tmp)
        self.tmp.mkdir()

        self.log_path = self.tmp / "var" / "log" / "mongo-connector"
        self.init_script = self.tmp / "etc" / "init.d" / "mongo-connector"
        self.config_file = self.tmp / "etc" / "mongo-connector.json"

        # Patch the module-level paths
        self.patches = [
            mock.patch.object(system_v, "log_path", self.log_path),
            mock.patch.object(system_v, "init_script", self.init_script),
            mock.patch.object(system_v, "config_file", self.config_file),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_install_creates_paths_and_copies_resources(self):
        system_v.install()

        # Log directory should exist
        self.assertTrue(self.log_path.is_dir())

        # Init script parent dir (/etc/init.d) should be created
        self.assertTrue(self.init_script.parent.is_dir())

        # Both files should be copied
        self.assertTrue(self.init_script.is_file())
        self.assertTrue(self.config_file.is_file())

        # Copied files should have non-trivial content
        self.assertGreater(self.config_file.stat().st_size, 0)
        self.assertGreater(self.init_script.stat().st_size, 0)

    def test_uninstall_removes_paths(self):
        # Install first, then uninstall
        system_v.install()
        system_v.uninstall()

        self.assertFalse(self.log_path.exists())
        self.assertFalse(self.config_file.exists())
        self.assertFalse(self.init_script.exists())

    def test_install_idempotent(self):
        # Running install twice should not raise
        system_v.install()
        system_v.install()

        self.assertTrue(self.log_path.is_dir())
        self.assertTrue(self.init_script.is_file())
        self.assertTrue(self.config_file.is_file())


class TestCheckEnv(unittest.TestCase):
    """check_env should reject non-Linux and non-root."""

    def test_rejects_non_linux(self):
        with mock.patch.object(system_v.platform, "system", return_value="Darwin"):
            with self.assertRaises(SystemExit) as ctx:
                system_v.check_env()
            self.assertEqual(ctx.exception.code, 1)

    def test_rejects_non_root(self):
        with mock.patch.object(system_v.platform, "system", return_value="Linux"):
            with mock.patch.object(system_v.os, "geteuid", return_value=1000):
                with self.assertRaises(SystemExit) as ctx:
                    system_v.check_env()
                self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
