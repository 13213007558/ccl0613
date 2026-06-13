#!/usr/bin/env python3
#  vim:ts=4:sts=4:sw=4:et
#
#  Test for aws_users_unused_access_keys.py --grace-period feature
#
#  Self-contained unit tests that mock the harisekhon CLI framework
#  and validate grace-period behavior using dynamically generated
#  credential report fixture data.
#
#  Run:  python3 tests/test_aws_users_unused_access_keys.py -v

from __future__ import absolute_import
from __future__ import division
from __future__ import print_function
from __future__ import unicode_literals

import csv
import logging
import os
import sys
import types
import unittest
from datetime import datetime, timedelta
from io import StringIO
from math import floor

# ---------------------------------------------------------------------------
# Mock harisekhon + boto3 into sys.modules BEFORE importing the script
# ---------------------------------------------------------------------------

_log = logging.getLogger('test')

_harisekhon = types.ModuleType('harisekhon')
_harisekhon_utils = types.ModuleType('harisekhon.utils')


class _FakeCLI:
    """Minimal stand-in for harisekhon.CLI (optparse-based)."""

    def __init__(self):
        self._opts = {}
        self._opt_defs = {}

    def add_opt(self, *args, **kwargs):
        # Extract the long option name (e.g. '--grace-period' -> 'grace_period')
        for arg in args:
            if isinstance(arg, str) and arg.startswith('--'):
                key = arg.lstrip('-').replace('-', '_')
                self._opt_defs[key] = kwargs
                if 'default' in kwargs:
                    self._opts[key] = kwargs['default']
                elif kwargs.get('action') == 'store_true':
                    self._opts[key] = False
                else:
                    self._opts[key] = None
                return

    def get_opt(self, name):
        return self._opts.get(name)

    def set_opt(self, name, value):
        self._opts[name] = value

    def no_args(self):
        pass


def _validate_int(value, name=''):
    if not isinstance(value, (int, float)):
        raise ValueError('{} must be a number, got: {}'.format(name, value))


def _validate_float(value, name=''):
    _validate_int(value, name)


_harisekhon_utils.log = _log
_harisekhon_utils.validate_int = _validate_int
_harisekhon_utils.validate_float = _validate_float
_harisekhon.CLI = _FakeCLI
_harisekhon.utils = _harisekhon_utils

# Mock boto3 and botocore
_boto3 = types.ModuleType('boto3')
_boto3.client = lambda *a, **kw: None

_botocore = types.ModuleType('botocore')
_botocore_exceptions = types.ModuleType('botocore.exceptions')


class _ClientError(Exception):
    pass


_botocore_exceptions.ClientError = _ClientError
_botocore.exceptions = _botocore_exceptions

sys.modules['harisekhon'] = _harisekhon
sys.modules['harisekhon.utils'] = _harisekhon_utils
sys.modules['boto3'] = _boto3
sys.modules['botocore'] = _botocore
sys.modules['botocore.exceptions'] = _botocore_exceptions

# Now safe to import the script
_srcdir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, _srcdir)
import aws_users_unused_access_keys as _mod  # noqa: E402

# CSV header matching real AWS credential report format
_HEADERS = [
    'user', 'arn', 'user_creation_time',
    'password_enabled', 'password_last_used', 'password_last_changed',
    'password_next_rotation', 'mfa_active',
    'access_key_1_active', 'access_key_1_last_rotated',
    'access_key_1_last_used_date', 'access_key_1_last_used_region',
    'access_key_1_last_used_service',
    'access_key_2_active', 'access_key_2_last_rotated',
    'access_key_2_last_used_date',
    'access_key_2_last_used_region', 'access_key_2_last_used_service',
    'cert_1_active', 'cert_1_last_rotated',
    'cert_2_active', 'cert_2_last_rotated',
]

NA = 'N/A'


def _ts(dt):
    """Format a datetime as AWS credential report timestamp."""
    return dt.strftime('%Y-%m-%dT%H:%M:%S+00:00')


def _make_row(user,
              key1_active='true', key1_rotated=None, key1_last_used=NA,
              key2_active='false', key2_rotated=NA, key2_last_used=NA):
    """Build a credential report CSV row (list of 22 fields)."""
    row = [NA] * len(_HEADERS)
    row[0] = user
    row[8] = key1_active
    row[9] = key1_rotated if key1_rotated else NA
    row[10] = key1_last_used if key1_last_used else NA
    row[13] = key2_active
    row[14] = key2_rotated if key2_rotated else NA
    row[15] = key2_last_used if key2_last_used else NA
    return row


class TestGracePeriod(unittest.TestCase):
    """Tests for the --grace-period option on never-used keys."""

    def setUp(self):
        self.instance = _mod.AWSUnusedAccessKeys()
        self.instance.now = datetime.utcnow()
        self.instance.age = 30
        self.instance.only_active = False
        self.instance.grace_period = 7
        self.printed = []

        def _capture_print(user, key, active, age_days, last_used, created):
            self.printed.append({
                'user': user,
                'key': key,
                'active': active,
                'age_days': age_days,
                'last_used': last_used,
                'created': created,
            })

        self.instance.print_key = _capture_print

    def _days_ago(self, n):
        return _ts(self.instance.now - timedelta(days=n))

    # ------------------------------------------------------------------
    # Grace period tests (never-used keys)
    # ------------------------------------------------------------------

    def test_old_never_used_key_reported(self):
        """Key rotated 100 days ago, never used => should be reported."""
        row = _make_row('old_never_used',
                        key1_active='true',
                        key1_rotated=self._days_ago(100))
        self.instance.process_user(row)
        self.assertEqual(len(self.printed), 1)
        self.assertEqual(self.printed[0]['user'], 'old_never_used')
        self.assertEqual(self.printed[0]['age_days'], 'N/A')

    def test_new_never_used_key_suppressed(self):
        """Key rotated 3 days ago, never used => suppressed by grace period."""
        row = _make_row('new_never_used',
                        key1_active='true',
                        key1_rotated=self._days_ago(3))
        self.instance.process_user(row)
        self.assertEqual(len(self.printed), 0)

    def test_grace_boundary_exact(self):
        """Key rotated exactly 7 days ago (== grace) => suppressed (<=)."""
        row = _make_row('grace_boundary',
                        key1_active='true',
                        key1_rotated=self._days_ago(7))
        self.instance.process_user(row)
        self.assertEqual(len(self.printed), 0)

    def test_grace_exceeded(self):
        """Key rotated 8 days ago (> grace) => should be reported."""
        row = _make_row('grace_exceeded',
                        key1_active='true',
                        key1_rotated=self._days_ago(8))
        self.instance.process_user(row)
        self.assertEqual(len(self.printed), 1)
        self.assertEqual(self.printed[0]['user'], 'grace_exceeded')

    # ------------------------------------------------------------------
    # --age semantics unchanged (used keys)
    # ------------------------------------------------------------------

    def test_used_key_governed_by_age(self):
        """Key last used 50 days ago => reported (50 > --age 30)."""
        row = _make_row('old_used',
                        key1_active='true',
                        key1_rotated=self._days_ago(100),
                        key1_last_used=self._days_ago(50))
        self.instance.process_user(row)
        self.assertEqual(len(self.printed), 1)
        self.assertEqual(self.printed[0]['age_days'], 50)

    def test_recently_used_key_suppressed(self):
        """Key last used 10 days ago => suppressed (10 < --age 30)."""
        row = _make_row('recently_used',
                        key1_active='true',
                        key1_rotated=self._days_ago(100),
                        key1_last_used=self._days_ago(10))
        self.instance.process_user(row)
        self.assertEqual(len(self.printed), 0)

    # ------------------------------------------------------------------
    # Mixed keys
    # ------------------------------------------------------------------

    def test_mixed_keys(self):
        """Key1: old never-used (reported), Key2: new never-used (suppressed)."""
        row = _make_row('mixed_keys',
                        key1_active='true',
                        key1_rotated=self._days_ago(100),
                        key1_last_used=NA,
                        key2_active='true',
                        key2_rotated=self._days_ago(3),
                        key2_last_used=NA)
        self.instance.process_user(row)
        self.assertEqual(len(self.printed), 1)
        self.assertEqual(self.printed[0]['key'], 1)
        self.assertEqual(self.printed[0]['user'], 'mixed_keys')

    # ------------------------------------------------------------------
    # --only-active semantics unchanged
    # ------------------------------------------------------------------

    def test_only_active_suppresses_inactive(self):
        """Inactive key with --only-active => suppressed."""
        self.instance.only_active = True
        row = _make_row('inactive_user',
                        key1_active='false',
                        key1_rotated=self._days_ago(100))
        self.instance.process_user(row)
        self.assertEqual(len(self.printed), 0)

    def test_inactive_reported_without_only_active(self):
        """Inactive key without --only-active => reported (default behavior)."""
        self.instance.only_active = False
        row = _make_row('inactive_user',
                        key1_active='false',
                        key1_rotated=self._days_ago(100))
        self.instance.process_user(row)
        self.assertEqual(len(self.printed), 1)

    # ------------------------------------------------------------------
    # Grace period = 0 (backward compatibility)
    # ------------------------------------------------------------------

    def test_grace_period_zero(self):
        """--grace-period 0, key 1 day old never-used => reported (backward compat)."""
        self.instance.grace_period = 0
        row = _make_row('grace_zero',
                        key1_active='true',
                        key1_rotated=self._days_ago(1))
        self.instance.process_user(row)
        self.assertEqual(len(self.printed), 1)

    # ------------------------------------------------------------------
    # Edge: no key present
    # ------------------------------------------------------------------

    def test_no_key_present(self):
        """Both keys N/A => nothing reported."""
        row = _make_row('no_keys',
                        key1_active='false', key1_rotated=NA, key1_last_used=NA,
                        key2_active='false', key2_rotated=NA, key2_last_used=NA)
        self.instance.process_user(row)
        self.assertEqual(len(self.printed), 0)

    # ------------------------------------------------------------------
    # Grace period does NOT affect used keys
    # ------------------------------------------------------------------

    def test_grace_period_ignored_for_used_keys(self):
        """Used key last used 50 days ago is governed by --age, not grace."""
        self.instance.grace_period = 100  # very large grace period
        row = _make_row('used_ignores_grace',
                        key1_active='true',
                        key1_rotated=self._days_ago(200),
                        key1_last_used=self._days_ago(50))
        self.instance.process_user(row)
        self.assertEqual(len(self.printed), 1)
        self.assertEqual(self.printed[0]['age_days'], 50)

    # ------------------------------------------------------------------
    # Fixture file validation (reads static CSV)
    # ------------------------------------------------------------------

    def test_fixture_csv_parseable(self):
        """Verify the static fixture CSV can be parsed with correct headers."""
        fixture_path = os.path.join(os.path.dirname(__file__),
                                    'data', 'aws_credential_report.csv')
        with open(fixture_path, 'r') as f:
            reader = csv.reader(f)
            headers = next(reader)
            self.assertEqual(headers[0], 'user')
            self.assertEqual(headers[8], 'access_key_1_active')
            self.assertEqual(headers[9], 'access_key_1_last_rotated')
            self.assertEqual(headers[10], 'access_key_1_last_used_date')
            self.assertEqual(headers[13], 'access_key_2_active')
            self.assertEqual(headers[14], 'access_key_2_last_rotated')
            self.assertEqual(headers[15], 'access_key_2_last_used_date')
            rows = list(reader)
            self.assertGreaterEqual(len(rows), 9)


if __name__ == '__main__':
    unittest.main()
