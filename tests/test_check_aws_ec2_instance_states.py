#!/usr/bin/env python3
#  vim:ts=4:sts=4:sw=4:et
#
#  Unit tests for the EC2 instance state Nagios plugin's tag filtering.
#
#  These tests deliberately do NOT require an AWS account, real credentials,
#  the boto3 library, or the harisekhon pylib submodule. boto3 and the
#  harisekhon framework are stubbed in sys.modules before the plugin module is
#  imported, and the filtering / counting / perfdata logic is exercised directly
#  against fabricated describe_instances responses.

from __future__ import absolute_import

import importlib.util
import os
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
MODULE_PATH = os.path.abspath(os.path.join(HERE, '..', 'check_aws_ec2_instance_states.py'))
MODULE_NAME = 'check_aws_ec2_instance_states_under_test'


def _install_stubs():
    """Put lightweight fakes for boto3 and the harisekhon framework into
    sys.modules so the plugin module imports cleanly without AWS or pylib."""
    # boto3 is never actually called in these tests; an empty module is enough.
    sys.modules['boto3'] = types.ModuleType('boto3')

    harisekhon = types.ModuleType('harisekhon')
    harisekhon_utils = types.ModuleType('harisekhon.utils')

    class _Log(object):
        # isEnabledFor(DEBUG) returns False so jsonpp() is never invoked.
        def isEnabledFor(self, _level):
            return False

        def info(self, *args, **kwargs):
            pass

        def debug(self, *args, **kwargs):
            pass

    harisekhon_utils.log = _Log()
    harisekhon_utils.jsonpp = lambda obj: str(obj)

    class NagiosPlugin(object):
        def __init__(self, *args, **kwargs):
            pass

        def ok(self):
            pass

        def warning(self):
            pass

        def add_opt(self, *args, **kwargs):
            pass

        def get_opt(self, _name):
            return None

        def no_args(self):
            pass

        def usage(self, msg=''):
            raise SystemExit(msg)

        def main(self):
            pass

    harisekhon.NagiosPlugin = NagiosPlugin
    harisekhon.utils = harisekhon_utils
    sys.modules['harisekhon'] = harisekhon
    sys.modules['harisekhon.utils'] = harisekhon_utils


def _load_module():
    _install_stubs()
    spec = importlib.util.spec_from_file_location(MODULE_NAME, MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[MODULE_NAME] = module
    spec.loader.exec_module(module)
    return module


mod = _load_module()


# ---------------------------------------------------------------------------
# fabricated describe_instances data helpers
# ---------------------------------------------------------------------------

def make_instance(state, tags=None):
    instance = {'State': {'Name': state}}
    if tags is not None:
        instance['Tags'] = [{'Key': key, 'Value': value} for key, value in tags.items()]
    return instance


def make_page(*reservations):
    """Each positional arg is a list of instances forming one Reservation."""
    return {'Reservations': [{'Instances': list(instances)} for instances in reservations]}


# ---------------------------------------------------------------------------
# parse_tag_filters
# ---------------------------------------------------------------------------

def test_parse_tag_filters_none_and_empty_return_empty():
    assert mod.parse_tag_filters(None) == {}
    assert mod.parse_tag_filters('') == {}
    assert mod.parse_tag_filters('   ') == {}


def test_parse_tag_filters_single_pair():
    assert mod.parse_tag_filters('Environment=prod') == {'Environment': 'prod'}


def test_parse_tag_filters_multiple_pairs_with_whitespace():
    result = mod.parse_tag_filters(' Environment = prod , Service=api ')
    assert result == {'Environment': 'prod', 'Service': 'api'}


def test_parse_tag_filters_allows_empty_value():
    assert mod.parse_tag_filters('Environment=') == {'Environment': ''}


def test_parse_tag_filters_rejects_missing_equals():
    with pytest.raises(ValueError):
        mod.parse_tag_filters('Environmentprod')


def test_parse_tag_filters_rejects_empty_key():
    with pytest.raises(ValueError):
        mod.parse_tag_filters('=prod')


# ---------------------------------------------------------------------------
# instance_matches_tags
# ---------------------------------------------------------------------------

def test_instance_matches_no_filters_matches_everything():
    assert mod.instance_matches_tags(make_instance('running'), {}) is True
    assert mod.instance_matches_tags(make_instance('running', {'Environment': 'dev'}), {}) is True


def test_instance_matches_single_tag():
    instance = make_instance('running', {'Environment': 'prod'})
    assert mod.instance_matches_tags(instance, {'Environment': 'prod'}) is True
    assert mod.instance_matches_tags(instance, {'Environment': 'dev'}) is False


def test_instance_without_required_tag_does_not_match():
    instance = make_instance('running', {'Service': 'api'})
    assert mod.instance_matches_tags(instance, {'Environment': 'prod'}) is False
    # also an instance with no tags at all
    assert mod.instance_matches_tags(make_instance('running'), {'Environment': 'prod'}) is False


def test_instance_matches_requires_all_tags_and_semantics():
    both = make_instance('running', {'Environment': 'prod', 'Service': 'api'})
    only_env = make_instance('running', {'Environment': 'prod'})
    filters = {'Environment': 'prod', 'Service': 'api'}
    assert mod.instance_matches_tags(both, filters) is True
    assert mod.instance_matches_tags(only_env, filters) is False


# ---------------------------------------------------------------------------
# count_instance_statuses (the core "don't count other instances" guarantee)
# ---------------------------------------------------------------------------

def test_count_without_filter_counts_all_instances():
    pages = [
        make_page([
            make_instance('running', {'Environment': 'prod'}),
            make_instance('stopped', {'Environment': 'dev'}),
            make_instance('running'),
        ]),
    ]
    count, statuses = mod.count_instance_statuses(pages, {})
    assert count == 3
    assert statuses['running'] == 2
    assert statuses['stopped'] == 1
    assert statuses['terminated'] == 0


def test_count_with_filter_excludes_non_matching_instances():
    pages = [
        make_page([
            make_instance('running', {'Environment': 'prod'}),     # counted
            make_instance('stopped', {'Environment': 'prod'}),     # counted
            make_instance('running', {'Environment': 'dev'}),      # excluded
            make_instance('terminated', {'Service': 'api'}),       # excluded (no Environment)
            make_instance('running'),                              # excluded (no tags)
        ]),
    ]
    count, statuses = mod.count_instance_statuses(pages, {'Environment': 'prod'})
    # only the two prod instances are counted; the others are not
    assert count == 2
    assert statuses['running'] == 1
    assert statuses['stopped'] == 1
    assert statuses['terminated'] == 0
    assert statuses['stopping'] == 0
    assert statuses['shutting-down'] == 0


def test_count_with_two_tag_and_filter():
    pages = [
        make_page([
            make_instance('running', {'Environment': 'prod', 'Service': 'api'}),  # counted
            make_instance('running', {'Environment': 'prod', 'Service': 'web'}),  # excluded
            make_instance('stopped', {'Environment': 'prod'}),                    # excluded
        ]),
    ]
    count, statuses = mod.count_instance_statuses(pages, {'Environment': 'prod', 'Service': 'api'})
    assert count == 1
    assert statuses['running'] == 1
    assert statuses['stopped'] == 0


def test_count_across_multiple_pages_and_reservations():
    pages = [
        make_page(
            [make_instance('running', {'Environment': 'prod'})],
            [make_instance('running', {'Environment': 'dev'})],
        ),
        make_page(
            [
                make_instance('stopped', {'Environment': 'prod'}),
                make_instance('pending', {'Environment': 'prod'}),
            ],
        ),
    ]
    count, statuses = mod.count_instance_statuses(pages, {'Environment': 'prod'})
    assert count == 3
    assert statuses['running'] == 1
    assert statuses['stopped'] == 1
    # a state not pre-seeded in the OrderedDict (pending) is still tracked
    assert statuses['pending'] == 1


# ---------------------------------------------------------------------------
# check_statuses: Nagios message + perfdata format preserved and threshold-aware
# ---------------------------------------------------------------------------

def make_plugin(thresholds, instance_count):
    plugin = mod.CheckAwsEC2InstanceStates.__new__(mod.CheckAwsEC2InstanceStates)
    plugin.instance_count = instance_count
    plugin.thresholds = thresholds
    plugin.tag_filters = {}
    plugin.msg = 'AWS EC2 instance total = {}'.format(instance_count)
    plugin.warnings = 0

    def _warning():
        plugin.warnings += 1

    plugin.warning = _warning
    return plugin


DEFAULT_THRESHOLDS = {'running': None, 'pending': 0, 'stopped': 0, 'terminated': 0}


def test_check_statuses_perfdata_format_within_thresholds():
    count, statuses = mod.count_instance_statuses(
        [make_page([
            make_instance('running', {'Environment': 'prod'}),
            make_instance('running', {'Environment': 'prod'}),
        ])],
        {'Environment': 'prod'},
    )
    plugin = make_plugin(DEFAULT_THRESHOLDS, count)
    plugin.check_statuses(statuses)

    assert plugin.warnings == 0
    # perfdata section reflects only the filtered instances
    assert ' | total=2' in plugin.msg
    assert 'running=2' in plugin.msg
    # running threshold is None -> no ';threshold' appended for running
    assert 'running=2;' not in plugin.msg
    # other states carry their threshold in the perfdata
    assert 'terminated=0;0' in plugin.msg
    assert 'stopped=0;0' in plugin.msg
    assert 'stopping=0;0' in plugin.msg
    assert 'shutting-down=0;0' in plugin.msg


def test_check_statuses_warns_when_stopped_threshold_exceeded():
    count, statuses = mod.count_instance_statuses(
        [make_page([
            make_instance('running', {'Environment': 'prod'}),
            make_instance('running', {'Environment': 'prod'}),
            make_instance('stopped', {'Environment': 'prod'}),
            make_instance('running', {'Environment': 'dev'}),  # excluded, must not affect counts
        ])],
        {'Environment': 'prod'},
    )
    plugin = make_plugin(DEFAULT_THRESHOLDS, count)
    plugin.check_statuses(statuses)

    # one stopped prod instance exceeds the default max-stopped of 0
    assert plugin.warnings >= 1
    assert '(!)' in plugin.msg
    assert ' | total=3' in plugin.msg
    assert 'stopped=1;0' in plugin.msg
    assert 'running=2' in plugin.msg


def test_check_statuses_warns_when_terminated_threshold_exceeded():
    statuses = mod.count_instance_statuses(
        [make_page([make_instance('terminated', {'Environment': 'prod'})])],
        {'Environment': 'prod'},
    )[1]
    plugin = make_plugin(DEFAULT_THRESHOLDS, 1)
    plugin.check_statuses(statuses)

    assert plugin.warnings >= 1
    assert 'terminated=1;0' in plugin.msg


if __name__ == '__main__':
    sys.exit(pytest.main([__file__, '-v']))
