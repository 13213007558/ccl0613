#!/usr/bin/env python3
#  coding=utf-8
#  vim:ts=4:sts=4:sw=4:et

"""
Unit tests for check_presto_worker_nodes_recent_failure_ratio.py

Tests the --exclude regex functionality that allows excluding worker nodes
from the failure ratio threshold calculation.
"""

import sys
import re
import pytest

# Mock harisekhon library before importing the check script
class MockLog:
    @staticmethod
    def info(msg, *args):
        pass

    @staticmethod
    def warning(msg, *args):
        pass

    @staticmethod
    def debug(msg, *args):
        pass

class MockUnknownError(Exception):
    pass

def mock_support_msg_api():
    return 'See API docs'

def mock_isList(obj):
    return isinstance(obj, list)

def mock_validate_float(value, name, min_val, max_val):
    try:
        val = float(value)
        if val < min_val or val > max_val:
            raise ValueError(f'{name} must be between {min_val} and {max_val}')
    except (ValueError, TypeError) as e:
        raise ValueError(f'invalid {name}: {value}') from e

def mock_validate_regex(pattern, name):
    try:
        re.compile(pattern)
    except re.error as e:
        raise ValueError(f'invalid {name} regex: {pattern}') from e

def mock_isFloat(value):
    try:
        float(value)
        return True
    except (ValueError, TypeError):
        return False

class MockRestNagiosPlugin:
    def __init__(self):
        self.name = None
        self.default_port = None
        self.auth = None
        self.json = None
        self.path = None
        self.msg = ''
        self.verbose = False
        self._warning = False
        self._critical = False
        self._thresholds = {'warning': 0, 'critical': 1}
        self._opts = {}

    def add_options(self):
        pass

    def add_opt(self, *args, **kwargs):
        pass

    def add_thresholds(self, default_warning=0, default_critical=1):
        self._thresholds = {'warning': default_warning, 'critical': default_critical}

    def get_opt(self, name):
        return self._opts.get(name)

    def validate_thresholds(self):
        pass

    def process_options(self):
        pass

    def check_thresholds(self, value):
        if value >= self._thresholds.get('critical', 1):
            self._critical = True
        elif value > self._thresholds.get('warning', 0):
            self._warning = True

    def get_perf_thresholds(self):
        return ';{0};{1}'.format(self._thresholds.get('warning', 0),
                                 self._thresholds.get('critical', 1))

    def warning(self):
        self._warning = True

    def critical(self):
        self._critical = True

    def main(self):
        pass

# Create mock module
import types
harisekhon = types.ModuleType('harisekhon')
harisekhon.RestNagiosPlugin = MockRestNagiosPlugin

harisekhon_utils = types.ModuleType('harisekhon.utils')
harisekhon_utils.log = MockLog
harisekhon_utils.UnknownError = MockUnknownError
harisekhon_utils.support_msg_api = mock_support_msg_api
harisekhon_utils.isList = mock_isList
harisekhon_utils.validate_float = mock_validate_float
harisekhon_utils.validate_regex = mock_validate_regex
harisekhon_utils.isFloat = mock_isFloat

sys.modules['harisekhon'] = harisekhon
sys.modules['harisekhon.utils'] = harisekhon_utils

# Now import the check script
sys.path.insert(0, '/Users/guo/cc_pro/L1/workspace/zy11517/runs/qwen/repo')
from check_presto_worker_nodes_recent_failure_ratio import CheckPrestoWorkersFailureRatio


class TestExcludeFunctionality:
    """Test the --exclude regex functionality."""

    def setup_method(self):
        """Set up a fresh plugin instance for each test."""
        self.plugin = CheckPrestoWorkersFailureRatio()
        self.plugin.max_ratio = 0.1
        self.plugin.exclude = None
        self.plugin.verbose = False
        self.plugin._thresholds = {'warning': 0, 'critical': 1}

    def test_no_exclude_all_nodes_counted(self):
        """Test that all nodes are counted when no exclude regex is set."""
        json_data = [
            {'uri': 'http://worker1:8080', 'recentFailureRatio': 0.0},
            {'uri': 'http://worker2:8080', 'recentFailureRatio': 0.0},
            {'uri': 'http://worker3:8080', 'recentFailureRatio': 0.0},
        ]
        self.plugin.parse_json(json_data)
        assert 'out of 3 nodes' in self.plugin.msg
        # No human-readable excluded summary when count is 0
        assert 'node excluded)' not in self.plugin.msg
        assert 'num_nodes_excluded=0' in self.plugin.msg

    def test_exclude_single_node(self):
        """Test excluding a single node by regex."""
        json_data = [
            {'uri': 'http://worker1:8080', 'recentFailureRatio': 0.0},
            {'uri': 'http://worker2:8080', 'recentFailureRatio': 0.0},
            {'uri': 'http://maintenance-node:8080', 'recentFailureRatio': 0.5},
        ]
        self.plugin.exclude = re.compile('maintenance')
        self.plugin.parse_json(json_data)
        # Should only count 2 nodes, excluding the maintenance one
        assert 'out of 2 nodes' in self.plugin.msg
        assert '(1 node excluded)' in self.plugin.msg
        assert 'num_nodes_excluded=1' in self.plugin.msg
        # The excluded node had high failure ratio but shouldn't trigger threshold
        assert not self.plugin._critical
        assert not self.plugin._warning

    def test_exclude_multiple_nodes(self):
        """Test excluding multiple nodes by regex."""
        json_data = [
            {'uri': 'http://worker1:8080', 'recentFailureRatio': 0.0},
            {'uri': 'http://maintenance1:8080', 'recentFailureRatio': 0.9},
            {'uri': 'http://maintenance2:8080', 'recentFailureRatio': 0.8},
            {'uri': 'http://worker2:8080', 'recentFailureRatio': 0.0},
        ]
        self.plugin.exclude = re.compile(r'maintenance\d+')
        self.plugin.parse_json(json_data)
        assert 'out of 2 nodes' in self.plugin.msg
        assert '(2 nodes excluded)' in self.plugin.msg
        assert 'num_nodes_excluded=2' in self.plugin.msg

    def test_exclude_by_port(self):
        """Test excluding nodes by port number in URI."""
        json_data = [
            {'uri': 'http://worker1:8080', 'recentFailureRatio': 0.0},
            {'uri': 'http://worker2:8081', 'recentFailureRatio': 0.5},
            {'uri': 'http://worker3:8080', 'recentFailureRatio': 0.0},
        ]
        self.plugin.exclude = re.compile(':8081')
        self.plugin.parse_json(json_data)
        assert 'out of 2 nodes' in self.plugin.msg
        assert '(1 node excluded)' in self.plugin.msg

    def test_exclude_all_nodes_triggers_warning(self):
        """Test that excluding all nodes triggers the '< 1 worker found' warning."""
        json_data = [
            {'uri': 'http://maintenance1:8080', 'recentFailureRatio': 0.5},
            {'uri': 'http://maintenance2:8080', 'recentFailureRatio': 0.5},
        ]
        self.plugin.exclude = re.compile('maintenance')
        self.plugin.parse_json(json_data)
        assert 'out of 0 nodes' in self.plugin.msg
        assert '(2 nodes excluded)' in self.plugin.msg
        assert '< 1 worker found' in self.plugin.msg
        assert self.plugin._warning

    def test_exclude_does_not_affect_max_ratio(self):
        """Test that excluded nodes don't affect the max_ratio calculation."""
        json_data = [
            {'uri': 'http://worker1:8080', 'recentFailureRatio': 0.05},
            {'uri': 'http://maintenance:8080', 'recentFailureRatio': 0.99},
        ]
        self.plugin.exclude = re.compile('maintenance')
        self.plugin.parse_json(json_data)
        # Max ratio should be 0.05 from worker1, not 0.99 from excluded node
        assert 'max recent failure ratio = 0.05' in self.plugin.msg
        assert 'max_ratio=0.05' in self.plugin.msg

    def test_exclude_with_failing_nodes(self):
        """Test that exclude works correctly when there are both excluded and failing nodes."""
        json_data = [
            {'uri': 'http://worker1:8080', 'recentFailureRatio': 0.0},
            {'uri': 'http://worker2:8080', 'recentFailureRatio': 0.5},  # failing
            {'uri': 'http://maintenance:8080', 'recentFailureRatio': 0.9},  # excluded
        ]
        self.plugin.exclude = re.compile('maintenance')
        self.plugin.parse_json(json_data)
        # 1 failing out of 2 non-excluded nodes
        assert 'worker nodes with recent failure ratio > 0.10 = 1' in self.plugin.msg
        assert 'out of 2 nodes' in self.plugin.msg
        assert '(1 node excluded)' in self.plugin.msg
        assert 'num_nodes_failing=1' in self.plugin.msg
        # Should trigger critical (1 failing >= critical threshold of 1)
        assert self.plugin._critical

    def test_exclude_complex_regex(self):
        """Test exclude with a complex regex pattern."""
        json_data = [
            {'uri': 'http://worker-prod-1:8080', 'recentFailureRatio': 0.0},
            {'uri': 'http://worker-staging-1:8080', 'recentFailureRatio': 0.5},
            {'uri': 'http://worker-prod-2:8080', 'recentFailureRatio': 0.0},
            {'uri': 'http://worker-staging-2:8080', 'recentFailureRatio': 0.5},
        ]
        self.plugin.exclude = re.compile(r'staging-\d+')
        self.plugin.parse_json(json_data)
        assert 'out of 2 nodes' in self.plugin.msg
        assert '(2 nodes excluded)' in self.plugin.msg

    def test_exclude_case_sensitive(self):
        """Test that exclude regex is case-sensitive by default."""
        json_data = [
            {'uri': 'http://Worker1:8080', 'recentFailureRatio': 0.0},
            {'uri': 'http://WORKER2:8080', 'recentFailureRatio': 0.0},
        ]
        # This should NOT match because it's lowercase
        self.plugin.exclude = re.compile('worker')
        self.plugin.parse_json(json_data)
        # Both nodes should be counted (not excluded)
        assert 'out of 2 nodes' in self.plugin.msg
        # No human-readable excluded summary when count is 0
        assert 'node excluded)' not in self.plugin.msg

    def test_perfdata_includes_excluded_count(self):
        """Test that perfdata includes the num_nodes_excluded metric."""
        json_data = [
            {'uri': 'http://worker1:8080', 'recentFailureRatio': 0.0},
            {'uri': 'http://maintenance:8080', 'recentFailureRatio': 0.5},
        ]
        self.plugin.exclude = re.compile('maintenance')
        self.plugin.parse_json(json_data)
        # Check perfdata section (after the |)
        perfdata = self.plugin.msg.split('|')[1]
        assert 'num_nodes_excluded=1' in perfdata
        assert 'num_nodes_failing=0' in perfdata
        assert 'max_ratio=0.00' in perfdata


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
