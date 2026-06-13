#!/usr/bin/env python3
#  vim:ts=4:sts=4:sw=4:et
#
#  Tests for aws_users_access_key_age.py output formats (text / json / csv).
#
#  These tests deliberately do NOT contact AWS. The script's run() method is the
#  only place that creates a boto3 IAM client, and it is never called here.
#  Instead we feed synthetic boto3-shaped access key metadata straight into
#  process_key()/output(), so the real filtering + rendering code paths are
#  exercised without any AWS account, credentials or network access.
#
#  The harisekhon CLI framework lives in the (uninitialised) pylib git submodule,
#  so we install lightweight stand-ins into sys.modules before importing the
#  module under test. That lets the tests run from a bare checkout without
#  building the project.

from __future__ import absolute_import
from __future__ import print_function

import csv
import datetime
import io
import json
import os
import sys
import types

import pytest

# --- install minimal stand-ins for the harisekhon framework (pylib submodule) ---

_fake_harisekhon = types.ModuleType('harisekhon')


class _FakeCLI(object):  # noqa: pylint - minimal stand-in for harisekhon.CLI
    def __init__(self, *args, **kwargs):
        pass


_fake_harisekhon.CLI = _FakeCLI

_fake_utils = types.ModuleType('harisekhon.utils')


def _validate_float(*_args, **_kwargs):  # the real one raises on bad input; unused here
    return True


_fake_log = types.SimpleNamespace(
    info=lambda *a, **k: None,
    debug=lambda *a, **k: None,
    warning=lambda *a, **k: None,
    error=lambda *a, **k: None,
)
_fake_utils.log = _fake_log
_fake_utils.validate_float = _validate_float

_fake_harisekhon.utils = _fake_utils

sys.modules.setdefault('harisekhon', _fake_harisekhon)
sys.modules.setdefault('harisekhon.utils', _fake_utils)

# --- import the module under test from the repo root ---

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import aws_users_access_key_age as mod  # noqa: E402  pylint: disable=wrong-import-position


# An independent copy of the original human-readable format string. If the
# script's text format ever drifts, the text-output test below will fail.
TEXT_FORMAT = '{user:20}\t{status:8}\t{date}\t({days:>3} days)'

# tz-aware create date, exactly like boto3 returns for AccessKeyMetadata[].CreateDate
CREATE_DATE = datetime.datetime(2020, 1, 1, 0, 0, 0, tzinfo=datetime.timezone.utc)
# naive "now", matching run()'s datetime.datetime.utcnow(); 10 whole days later
NOW = datetime.datetime(2020, 1, 11, 0, 0, 0)
EXPECTED_AGE_DAYS = 10


def make_instance(only_active=False, age=None, output_format='text'):
    inst = mod.AWSUsersAccessKeysAge()
    inst.now = NOW
    inst.only_active_keys = only_active
    inst.age = age
    inst.output_format = output_format
    inst.results = []
    return inst


def keys_response(username, items):
    # items: list of (status, create_date) tuples -> boto3 list_access_keys shape
    return {
        'AccessKeyMetadata': [
            {
                'UserName': username,
                'AccessKeyId': 'AKIAFAKEKEY{}'.format(index),
                'Status': status,
                'CreateDate': create_date,
            }
            for index, (status, create_date) in enumerate(items)
        ]
    }


def test_text_output_unchanged(capsys):
    inst = make_instance(output_format='text')
    inst.process_key(keys_response('alice', [('Active', CREATE_DATE)]), 'alice')
    inst.output()
    out = capsys.readouterr().out
    expected = TEXT_FORMAT.format(
        user='alice', status='Active', date=CREATE_DATE, days=EXPECTED_AGE_DAYS) + '\n'
    assert out == expected


def test_only_active_filter_unchanged():
    items = [('Active', CREATE_DATE), ('Inactive', CREATE_DATE)]

    inst_all = make_instance(only_active=False)
    inst_all.process_key(keys_response('alice', items), 'alice')
    assert [r['status'] for r in inst_all.results] == ['Active', 'Inactive']

    inst_active = make_instance(only_active=True)
    inst_active.process_key(keys_response('alice', items), 'alice')
    assert [r['status'] for r in inst_active.results] == ['Active']


def test_age_filter_unchanged():
    item = [('Active', CREATE_DATE)]  # 10 days old relative to NOW

    inst_included = make_instance(age=5.0)
    inst_included.process_key(keys_response('alice', item), 'alice')
    assert len(inst_included.results) == 1
    assert inst_included.results[0]['age_days'] == EXPECTED_AGE_DAYS

    inst_excluded = make_instance(age=30.0)
    inst_excluded.process_key(keys_response('alice', item), 'alice')
    assert inst_excluded.results == []


def test_json_output(capsys):
    items = [('Active', CREATE_DATE), ('Inactive', CREATE_DATE)]
    inst = make_instance(only_active=False, output_format='json')
    inst.process_key(keys_response('alice', items), 'alice')
    inst.output()
    out = capsys.readouterr().out

    data = json.loads(out)  # must be valid JSON
    assert isinstance(data, list)
    assert len(data) == 2
    for record in data:
        assert set(record.keys()) == {'user', 'status', 'create_date', 'age_days'}
        assert record['user'] == 'alice'
        # create_date serialised as ISO 8601 string, not a python datetime
        assert record['create_date'] == '2020-01-01T00:00:00+00:00'
        assert isinstance(record['create_date'], str)
    assert data[0]['status'] == 'Active'
    assert data[0]['age_days'] == EXPECTED_AGE_DAYS
    assert isinstance(data[0]['age_days'], int)


def test_json_output_respects_only_active(capsys):
    items = [('Active', CREATE_DATE), ('Inactive', CREATE_DATE)]
    inst = make_instance(only_active=True, output_format='json')
    inst.process_key(keys_response('alice', items), 'alice')
    inst.output()
    data = json.loads(capsys.readouterr().out)
    assert [r['status'] for r in data] == ['Active']


def test_csv_output(capsys):
    items = [('Active', CREATE_DATE), ('Inactive', CREATE_DATE)]
    inst = make_instance(only_active=False, output_format='csv')
    inst.process_key(keys_response('alice', items), 'alice')
    inst.output()
    out = capsys.readouterr().out

    rows = list(csv.reader(io.StringIO(out)))
    assert rows[0] == ['user', 'status', 'create_date', 'age_days']
    assert len(rows) == 3  # header + 2 data rows
    assert rows[1] == ['alice', 'Active', '2020-01-01T00:00:00+00:00', str(EXPECTED_AGE_DAYS)]
    assert rows[2][1] == 'Inactive'


def test_csv_output_respects_age_filter(capsys):
    item = [('Active', CREATE_DATE)]  # 10 days old
    inst = make_instance(age=30.0, output_format='csv')
    inst.process_key(keys_response('alice', item), 'alice')
    inst.output()
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    assert rows == [['user', 'status', 'create_date', 'age_days']]  # header only, key filtered out


def test_output_does_not_touch_aws(capsys, monkeypatch):
    # Guard: the rendering path must never create a boto3 client / hit AWS.
    def _boom(*_args, **_kwargs):
        raise AssertionError('boto3.client must not be called during output')

    monkeypatch.setattr(mod.boto3, 'client', _boom)

    items = [('Active', CREATE_DATE)]
    for fmt in ('text', 'json', 'csv'):
        inst = make_instance(output_format=fmt)
        inst.process_key(keys_response('alice', items), 'alice')
        inst.output()  # would raise via _boom if it tried to reach AWS
    capsys.readouterr()  # drain captured output


if __name__ == '__main__':
    sys.exit(pytest.main([__file__, '-v']))
