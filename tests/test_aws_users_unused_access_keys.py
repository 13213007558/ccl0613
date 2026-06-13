#!/usr/bin/env python3
#  vim:ts=4:sts=4:sw=4:et
#
#  Tests for aws_users_unused_access_keys.py
#
#  Exercises the credential-report parsing / filtering logic against a local
#  IAM credential report fixture, with a fixed "now" so the day maths are
#  deterministic. Covers the existing --age and --only-active behaviour as well
#  as the new --new-key-grace option (grace period for keys that have NEVER
#  been used yet, eg. freshly rotated keys not picked up by applications).

import io
import os
import sys
import types
from contextlib import redirect_stdout
from datetime import datetime

# The script depends on HariSekhon's "harisekhon" library, which lives in the
# "pylib" git submodule. That submodule is not vendored here, and the script
# does sys.exit(4) if the import fails, so we cannot import it directly. We also
# don't want the real CLI base class parsing pytest's argv. Stub the framework
# in sys.modules *before* importing the script so the test is hermetic.


class _StubLog(object):
    def __getattr__(self, name):
        return lambda *args, **kwargs: None


class _StubCLI(object):
    def __init__(self, *args, **kwargs):
        pass


_harisekhon = types.ModuleType('harisekhon')
_harisekhon.CLI = _StubCLI
_harisekhon_utils = types.ModuleType('harisekhon.utils')
_harisekhon_utils.log = _StubLog()
_harisekhon_utils.validate_int = lambda *args, **kwargs: None
_harisekhon.utils = _harisekhon_utils
sys.modules['harisekhon'] = _harisekhon
sys.modules['harisekhon.utils'] = _harisekhon_utils

SRCDIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SRCDIR)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import importlib  # noqa: E402  (must come after sys.modules stubbing above)
aws = importlib.import_module('aws_users_unused_access_keys')

FIXTURE = os.path.join(SRCDIR, 'data', 'credential_report_grace.csv')

# Fixed reference time the fixture dates are relative to:
#   freshkey_unused / inactive_unused / twokeys key2 : rotated 3 days before NOW, never used
#   oldkey_unused                                    : rotated 60 days before NOW, never used
#   stale_used                                       : last used 60 days before NOW
#   recent_used                                      : last used 1 day before NOW
#   twokeys key1                                     : last used 2 days before NOW
#   nokeys                                           : no access keys at all
NOW = datetime(2024, 1, 31)


def run_scenario(age=30, only_active=False, new_key_grace=0):
    """Run the report parser over the fixture and return the set of usernames printed."""
    with open(FIXTURE) as filehandle:
        csv_content = filehandle.read()
    checker = aws.AWSUnusedAccessKeys()
    checker.age = age
    checker.only_active = only_active
    checker.new_key_grace = new_key_grace
    checker.now = NOW
    buf = io.StringIO()
    with redirect_stdout(buf):
        checker.process_report(csv_content)
    users = set()
    for line in buf.getvalue().splitlines():
        if not line.strip():
            continue
        users.add(line.split('\t')[0].strip())
    return users


def test_default_grace_disabled_preserves_existing_behaviour():
    # grace defaults to 0 (disabled): never-used keys are reported no matter how new
    users = run_scenario(age=30, only_active=False, new_key_grace=0)
    assert 'freshkey_unused' in users   # never used, rotated 3d ago -> still shown
    assert 'oldkey_unused' in users     # never used, rotated 60d ago -> shown
    assert 'stale_used' in users        # used 60d ago > age 30 -> shown
    assert 'recent_used' not in users   # used 1d ago -> not shown
    assert 'nokeys' not in users        # no keys -> skipped
    assert 'twokeys' in users           # key2 never used -> shown


def test_grace_suppresses_only_brand_new_unused_keys():
    users = run_scenario(age=30, only_active=False, new_key_grace=7)
    assert 'freshkey_unused' not in users  # rotated 3d ago < 7d grace -> suppressed
    assert 'twokeys' not in users          # key2 rotated 3d ago < 7d grace -> suppressed
    assert 'oldkey_unused' in users        # rotated 60d ago >= grace -> still shown
    assert 'stale_used' in users           # used key, age path unaffected by grace
    assert 'recent_used' not in users


def test_grace_boundary_is_strict_less_than():
    # freshkey_unused was rotated exactly 3 days before NOW
    # grace == 3 -> 3 < 3 is False -> NOT suppressed
    assert 'freshkey_unused' in run_scenario(new_key_grace=3)
    # grace == 4 -> 3 < 4 is True  -> suppressed
    assert 'freshkey_unused' not in run_scenario(new_key_grace=4)


def test_grace_does_not_affect_age_threshold_for_used_keys():
    # even a huge grace must not hide a previously-used stale key
    users = run_scenario(age=30, only_active=False, new_key_grace=365)
    assert 'stale_used' in users
    assert 'recent_used' not in users


def test_only_active_filters_inactive_keys():
    # --only-active was previously a no-op (never wired up); confirm it now filters
    assert 'inactive_unused' in run_scenario(only_active=False)      # shown without filter
    assert 'inactive_unused' not in run_scenario(only_active=True)   # filtered out


def test_age_threshold_unchanged():
    # lowering --age to 0 surfaces both used keys via the age path (grace untouched)
    users = run_scenario(age=0, only_active=False, new_key_grace=0)
    assert 'stale_used' in users
    assert 'recent_used' in users   # used 1 day ago, 1 > 0
