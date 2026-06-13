#!/usr/bin/env python3
#  vim:ts=4:sts=4:sw=4:et
#
#  https://github.com/HariSekhon/DevOps-Python-tools
#
#  License: see accompanying Hari Sekhon LICENSE file
#

"""

Tests for the --json report format of find_duplicate_files.py

Verifies that:

- duplicates are reported in JSON grouped under the method that detected them
  (name / size / checksum / regex)
- the JSON exit code on finding duplicates is still 4, and 0 when none are found
- the default text report and --quiet output are unchanged (--json takes precedence)

Notes:

- The whole module is skipped if the harisekhon pylib submodule has not been built
  (run 'make' to fetch submodules), since the script cannot import without it.
- The 'checksum' grouping is asserted via the pure build_json_report() builder rather
  than an end-to-end --checksum run, and --quiet is only checked for the --json
  precedence case: the upstream --checksum (md5 over a text-mode read) and --quiet
  (dict.itervalues) code paths are Python 2 only and are intentionally left unchanged
  by this feature, so they are not exercised end to end under Python 3.

"""

from __future__ import absolute_import
from __future__ import print_function

import importlib.util
import json
import os
import subprocess
import sys

import pytest

srcdir = os.path.abspath(os.path.dirname(__file__))
script = os.path.join(srcdir, '..', 'find_duplicate_files.py')


def _load_module():
    spec = importlib.util.spec_from_file_location('find_duplicate_files', script)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except (ImportError, SystemExit):
        # script does sys.exit(4) if harisekhon (pylib submodule) is not importable
        return None
    return module


fdf = _load_module()

pytestmark = pytest.mark.skipif(
    fdf is None,
    reason="harisekhon pylib not built - run 'make' to fetch submodules")


def _new():
    return fdf.FindDuplicateFiles()


def _run(args):
    proc = subprocess.run(
        [sys.executable, script] + args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    return proc


# ---------------------------------------------------------------------------
# Pure JSON builder: covers all four detection methods including checksum
# ---------------------------------------------------------------------------

def test_build_json_report_groups_by_method():
    obj = _new()
    obj.dups_by_name = {'a.txt': {'/x/a.txt', '/y/a.txt'}}
    obj.dups_by_size = {12: {'/x/big', '/y/big'}}
    obj.dups_by_hash = {'deadbeef': {'/y/q', '/x/p'}}
    obj.dups_by_regex = {'est': {'/y/test2', '/x/test1'}}

    report = obj.build_json_report()
    assert set(report) == {'duplicates'}

    dups = report['duplicates']
    assert set(dups) == {'name', 'size', 'checksum', 'regex'}
    assert dups['name']['a.txt'] == ['/x/a.txt', '/y/a.txt']
    assert dups['checksum']['deadbeef'] == ['/x/p', '/y/q']
    assert dups['regex']['est'] == ['/x/test1', '/y/test2']

    # must be JSON serializable; integer size keys become string keys in JSON
    roundtrip = json.loads(json.dumps(report, sort_keys=True))
    assert roundtrip['duplicates']['size']['12'] == ['/x/big', '/y/big']


def test_build_json_report_empty():
    assert _new().build_json_report() == {'duplicates': {}}


# ---------------------------------------------------------------------------
# End-to-end runs against temporary directories
# ---------------------------------------------------------------------------

def test_json_name_duplicate(tmp_path):
    (tmp_path / 'sub1').mkdir()
    (tmp_path / 'sub2').mkdir()
    # same basename, different content -> detected by name only
    (tmp_path / 'sub1' / 'dup.txt').write_text('one\n')
    (tmp_path / 'sub2' / 'dup.txt').write_text('different content here\n')

    proc = _run(['--json', str(tmp_path)])
    assert proc.returncode == 4, proc.stderr
    dups = json.loads(proc.stdout)['duplicates']
    assert 'name' in dups
    assert set(dups) == {'name'}
    files = dups['name']['dup.txt']
    assert sorted(files) == files  # sorted output
    assert len(files) == 2


def test_json_size_duplicate(tmp_path):
    # two different names, identical byte count -> detected by size
    (tmp_path / 'a.bin').write_text('abcd\n')
    (tmp_path / 'b.bin').write_text('wxyz\n')

    proc = _run(['--size', '--json', str(tmp_path)])
    assert proc.returncode == 4, proc.stderr
    assert 'size' in json.loads(proc.stdout)['duplicates']


def test_json_regex_duplicate(tmp_path):
    # both basenames contain 'est' -> detected by regex capture
    (tmp_path / 'test1.txt').write_text('aaa\n')
    (tmp_path / 'test2.txt').write_text('bbbbbbb\n')

    proc = _run(['--regex', 'est', '--json', str(tmp_path)])
    assert proc.returncode == 4, proc.stderr
    dups = json.loads(proc.stdout)['duplicates']
    assert 'regex' in dups
    assert 'est' in dups['regex']


def test_json_no_duplicates_exit_zero(tmp_path):
    # different names and different sizes -> no duplicates
    (tmp_path / 'a.txt').write_text('x\n')
    (tmp_path / 'b.txt').write_text('xxxxxxxx\n')

    proc = _run(['--json', str(tmp_path)])
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == {'duplicates': {}}


def test_default_text_mode_unchanged(tmp_path):
    (tmp_path / 'sub1').mkdir()
    (tmp_path / 'sub2').mkdir()
    (tmp_path / 'sub1' / 'dup.txt').write_text('one\n')
    (tmp_path / 'sub2' / 'dup.txt').write_text('two two\n')

    proc = _run([str(tmp_path)])
    assert proc.returncode == 4, proc.stderr
    assert proc.stdout.startswith('# Duplicates detected!')
    # text output is not JSON
    with pytest.raises(ValueError):
        json.loads(proc.stdout)


def test_json_takes_precedence_over_quiet(tmp_path):
    (tmp_path / 'sub1').mkdir()
    (tmp_path / 'sub2').mkdir()
    (tmp_path / 'sub1' / 'dup.txt').write_text('one\n')
    (tmp_path / 'sub2' / 'dup.txt').write_text('two two\n')

    proc = _run(['--json', '--quiet', str(tmp_path)])
    assert proc.returncode == 4, proc.stderr
    # valid JSON (not bare quiet paths) and reports the duplicate
    assert json.loads(proc.stdout)['duplicates']
