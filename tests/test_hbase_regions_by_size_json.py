#!/usr/bin/env python3
#  vim:ts=4:sts=4:sw=4:et
#
#  Verification for the --json output mode of hbase_regions_by_size.py
#
#  This test is self-contained: it does NOT need the pylib submodule to be
#  initialised, nor a live HBase cluster. It stubs out the harisekhon base
#  classes and feeds a *mocked JMX Regions response* into the tool's parsing
#  logic, then asserts the JSON output is correct and that the existing text
#  output path is preserved.
#
#  Run with:  python3 tests/test_hbase_regions_by_size_json.py
#

from __future__ import absolute_import
from __future__ import print_function

import io
import json
import logging
import os
import re
import sys
import types
from contextlib import redirect_stdout

srcdir = os.path.abspath(os.path.dirname(__file__))
script_path = os.path.join(srcdir, '..', 'hbase_regions_by_size.py')

# table char-class / regex mirror what process_args() builds when no -T is given
TABLE_CHARS = 'A-Za-z0-9:._-'
REGION_REGEX = re.compile(
    '^Namespace_default_table_([{chars}]+)_region_(.+)_metric_storeFileSize'.format(chars=TABLE_CHARS)
)


def install_harisekhon_stubs():
    """Inject lightweight stand-ins for the harisekhon base modules so the
    tool can be imported without the (uninitialised) pylib submodule."""
    harisekhon = types.ModuleType('harisekhon')

    class _CLI(object):
        def __init__(self):
            self._opts = {}

        def add_opt(self, *_args, **_kwargs):
            pass

        def get_opt(self, name):
            return self._opts.get(name)

        def main(self):  # never called by this test
            pass

        def usage(self, msg=''):
            raise SystemExit(msg)

    class _RequestHandler(object):
        def get(self, *_args, **_kwargs):
            raise RuntimeError('network access is disabled in this unit test')

    harisekhon.CLI = _CLI
    harisekhon.RequestHandler = _RequestHandler

    utils = types.ModuleType('harisekhon.utils')

    def _noop(*_args, **_kwargs):
        pass

    class UnknownError(Exception):
        pass

    class CriticalError(Exception):
        pass

    utils.validate_host = _noop
    utils.validate_port = _noop
    utils.validate_chars = _noop
    utils.validate_int = _noop
    utils.UnknownError = UnknownError
    utils.CriticalError = CriticalError
    utils.printerr = lambda *a, **k: None
    utils.log = logging.getLogger('test_hbase_regions_by_size_json')

    harisekhon.utils = utils
    sys.modules['harisekhon'] = harisekhon
    sys.modules['harisekhon.utils'] = utils


def load_tool_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location('hbase_regions_by_size', script_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# A realistic mocked JMX Regions response. The real /jmx endpoint returns a list
# of beans; the relevant one carries one "...region_<name>_metric_<metric>" key
# per (region, metric). We include several metrics and unrelated keys to prove
# the tool only picks up storeFileSize and ignores everything else.
MOCK_JMX_RESPONSE = {
    'beans': [
        {
            'name': 'Hadoop:service=HBase,name=RegionServer,sub=Regions',
            'modelerType': 'RegionServer,sub=Regions',
            # table t1, region A -> 300
            'Namespace_default_table_t1_region_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa_metric_storeFileSize': 300,
            'Namespace_default_table_t1_region_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa_metric_memStoreSize': 11,
            # table t1, region B -> 100
            'Namespace_default_table_t1_region_bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb_metric_storeFileSize': 100,
            # table t2, region C -> 200
            'Namespace_default_table_t2_region_cccccccccccccccccccccccccccccccc_metric_storeFileSize': 200,
            'Namespace_default_table_t2_region_cccccccccccccccccccccccccccccccc_metric_storeCount': 7,
        }
    ],
}


def build_tool(module, opts=None, top_n=None):
    tool = module.HBaseRegionsBySize()
    tool.region_regex = REGION_REGEX
    tool.top_n = top_n
    tool._opts = {'json': False, 'human': False, 'smallest': False}
    if opts:
        tool._opts.update(opts)
    return tool


def feed_mock(tool):
    """Drive the same parsing code path run_host() uses, from the mocked JMX body."""
    beans = MOCK_JMX_RESPONSE['beans']
    for bean in beans:
        if bean['name'] == 'Hadoop:service=HBase,name=RegionServer,sub=Regions':
            tool.process_bean('rs1.example.com', bean)


def capture(tool):
    buf = io.StringIO()
    with redirect_stdout(buf):
        tool.print_stats()
    return buf.getvalue()


def test_json_default_largest_first(module):
    tool = build_tool(module, opts={'json': True})
    feed_mock(tool)
    out = capture(tool)
    regions = json.loads(out)

    # required fields present on every record
    for r in regions:
        assert set(['host', 'table', 'region', 'size']).issubset(r.keys()), \
            'missing required keys in {}'.format(r)
        assert r['host'] == 'rs1.example.com', 'unexpected host {}'.format(r['host'])
        # size must be the RAW numeric value, not a humanized string
        assert isinstance(r['size'], int), 'size should be a raw int, got {!r}'.format(r['size'])

    sizes = [r['size'] for r in regions]
    assert sizes == [300, 200, 100], 'expected largest-first ordering, got {}'.format(sizes)

    # spot check the (table, region) pairing survived parsing
    top = regions[0]
    assert top['table'] == 't1', top
    assert top['region'] == 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', top
    print('PASS test_json_default_largest_first ->', sizes)


def test_json_smallest(module):
    tool = build_tool(module, opts={'json': True, 'smallest': True})
    feed_mock(tool)
    regions = json.loads(capture(tool))
    sizes = [r['size'] for r in regions]
    assert sizes == [100, 200, 300], 'expected smallest-first ordering, got {}'.format(sizes)
    print('PASS test_json_smallest ->', sizes)


def test_json_top_n_matches_text_semantics(module):
    # --top semantics intentionally mirror the text output, which may return
    # one extra region (count > top_n is checked before incrementing).
    tool = build_tool(module, opts={'json': True}, top_n=1)
    feed_mock(tool)
    regions = json.loads(capture(tool))
    sizes = [r['size'] for r in regions]
    assert sizes == [300, 200], 'expected top-N parity with text path, got {}'.format(sizes)
    print('PASS test_json_top_n_matches_text_semantics ->', sizes)


def test_json_empty_is_valid_array(module):
    tool = build_tool(module, opts={'json': True})
    # no feed_mock -> no regions
    out = capture(tool)
    assert json.loads(out) == [], 'empty JSON output should be [], got {!r}'.format(out)
    print('PASS test_json_empty_is_valid_array -> []')


def test_text_path_unchanged(module):
    tool = build_tool(module, opts={'json': False}, top_n=100)
    feed_mock(tool)
    out = capture(tool)
    # text path is NOT json
    try:
        json.loads(out)
        raise AssertionError('text output unexpectedly parsed as JSON')
    except ValueError:
        pass
    # default ordering largest-first, raw sizes shown, tab separated
    assert 'rs1.example.com' in out
    assert '\t' in out
    first_line = out.strip().splitlines()[0]
    assert first_line.split()[-1] == '300', 'expected largest (300) first, got: {}'.format(first_line)
    assert 't1' in out and 't2' in out
    print('PASS test_text_path_unchanged')


def main():
    install_harisekhon_stubs()
    module = load_tool_module()
    test_json_default_largest_first(module)
    test_json_smallest(module)
    test_json_top_n_matches_text_semantics(module)
    test_json_empty_is_valid_array(module)
    test_text_path_unchanged(module)
    print('ALL TESTS PASSED')


if __name__ == '__main__':
    main()
