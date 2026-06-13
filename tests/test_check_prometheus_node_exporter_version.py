"""
Unit tests for check_prometheus_node_exporter_version.py

Covers:
  - Original version extraction (regression)
  - --require-collector option (repeatable)
  - Missing collector → CRITICAL with descriptive message
  - Combined version + collector failures
"""

from __future__ import absolute_import
from __future__ import division
from __future__ import print_function
from __future__ import unicode_literals

import pytest


# ---------------------------------------------------------------------------
# 1. Version-only extraction (no collector checks)
# ---------------------------------------------------------------------------

class TestVersionExtraction:

    def test_version_found(self, plugin, full_metrics_response):
        """Version is correctly extracted when node_exporter_build_info is present."""
        version = plugin.parse(full_metrics_response)
        assert version == '0.18.1'

    def test_version_missing(self, plugin, no_build_info_response):
        """Returns None when node_exporter_build_info is absent."""
        version = plugin.parse(no_build_info_response)
        assert version is None

    def test_version_missing_empty_response(self, plugin, empty_response):
        """Returns None on an empty metrics response."""
        version = plugin.parse(empty_response)
        assert version is None


# ---------------------------------------------------------------------------
# 2. --require-collector: collector present → no critical
# ---------------------------------------------------------------------------

class TestCollectorPresent:

    def test_single_collector_present(self, plugin, full_metrics_response):
        """filesystem collector present → no critical status set."""
        plugin.require_collectors = ['filesystem']
        version = plugin.parse(full_metrics_response)
        assert version == '0.18.1'
        assert plugin._status == 3  # UNKNOWN (not changed by collector check)

    def test_multiple_collectors_all_present(self, plugin, full_metrics_response):
        """All required collectors present → no critical."""
        plugin.require_collectors = ['filesystem', 'textfile']
        version = plugin.parse(full_metrics_response)
        assert version == '0.18.1'
        assert plugin._status == 3  # UNKNOWN (untouched)

    def test_network_collector_present(self, plugin, full_metrics_response):
        """network collector found via node_network_* prefix."""
        plugin.require_collectors = ['network']
        plugin.parse(full_metrics_response)
        assert plugin._status == 3


# ---------------------------------------------------------------------------
# 3. --require-collector: collector missing → CRITICAL
# ---------------------------------------------------------------------------

class TestCollectorMissing:

    def test_single_collector_missing(self, plugin, no_textfile_response):
        """textfile required but absent → CRITICAL, message mentions 'textfile'."""
        plugin.require_collectors = ['textfile']
        version = plugin.parse(no_textfile_response)
        assert version == '0.18.1'
        assert plugin._status == 2  # CRITICAL
        assert 'textfile' in plugin.msg

    def test_nonexistent_collector(self, plugin, full_metrics_response):
        """Completely unknown collector → CRITICAL."""
        plugin.require_collectors = ['nonexistent_collector']
        plugin.parse(full_metrics_response)
        assert plugin._status == 2
        assert 'nonexistent_collector' in plugin.msg

    def test_missing_collector_message_prefix(self, plugin, no_textfile_response):
        """Message includes the standard 'missing required collector(s):' prefix."""
        plugin.require_collectors = ['textfile']
        plugin.parse(no_textfile_response)
        assert 'missing required collector(s):' in plugin.msg


# ---------------------------------------------------------------------------
# 4. Multiple collectors, some missing
# ---------------------------------------------------------------------------

class TestMultipleCollectorsMixed:

    def test_one_missing_one_present(self, plugin, no_textfile_response):
        """filesystem present + textfile absent → CRITICAL, only textfile in msg."""
        plugin.require_collectors = ['filesystem', 'textfile']
        plugin.parse(no_textfile_response)
        assert plugin._status == 2
        assert 'textfile' in plugin.msg
        # filesystem should NOT appear in the "missing" part
        missing_part = plugin.msg.split('missing required collector(s):')[1]
        assert 'filesystem' not in missing_part

    def test_two_missing(self, plugin, empty_response):
        """Both collectors absent → CRITICAL, both named."""
        plugin.require_collectors = ['filesystem', 'textfile']
        plugin.parse(empty_response)
        assert plugin._status == 2
        assert 'filesystem' in plugin.msg
        assert 'textfile' in plugin.msg


# ---------------------------------------------------------------------------
# 5. Combined version + collector failures
# ---------------------------------------------------------------------------

class TestCombinedFailures:

    def test_version_missing_collector_missing(self, plugin, no_build_info_response):
        """Both version and a required collector missing → CRITICAL."""
        plugin.require_collectors = ['nonexistent_collector']
        version = plugin.parse(no_build_info_response)
        assert version is None
        assert plugin._status == 2
        assert 'nonexistent_collector' in plugin.msg

    def test_version_present_collector_missing(self, plugin, no_textfile_response):
        """Version found but required collector absent → version returned AND CRITICAL."""
        plugin.require_collectors = ['textfile']
        version = plugin.parse(no_textfile_response)
        assert version == '0.18.1'
        assert plugin._status == 2
        assert 'textfile' in plugin.msg


# ---------------------------------------------------------------------------
# 6. No required collectors → original behaviour preserved
# ---------------------------------------------------------------------------

class TestNoCollectorRequirement:

    def test_no_collectors_required(self, plugin, full_metrics_response):
        """With no --require-collector, parse returns version only."""
        plugin.require_collectors = []
        version = plugin.parse(full_metrics_response)
        assert version == '0.18.1'
        assert plugin._status == 3  # UNKNOWN – untouched

    def test_no_collectors_empty_response(self, plugin, empty_response):
        """Empty response + no required collectors → None, no CRITICAL."""
        plugin.require_collectors = []
        version = plugin.parse(empty_response)
        assert version is None
        assert plugin._status == 3  # UNKNOWN – untouched


# ---------------------------------------------------------------------------
# 7. add_options / process_options CLI plumbing
# ---------------------------------------------------------------------------

class TestCLIOptions:

    def test_add_options_registers_require_collector(self, plugin):
        """add_options() registers the --require-collector flag."""
        plugin.add_options()
        # parse_args should now accept --require-collector
        opts = plugin.parse_args(['--require-collector', 'filesystem',
                                  '--require-collector', 'textfile'])
        assert opts.require_collectors == ['filesystem', 'textfile']

    def test_process_options_populates_require_collectors(self, plugin):
        """process_options() copies CLI values into plugin.require_collectors."""
        plugin.add_options()
        plugin.parse_args(['--require-collector', 'cpu'])
        plugin.process_options()
        assert plugin.require_collectors == ['cpu']

    def test_process_options_empty_when_not_given(self, plugin):
        """Without --require-collector, require_collectors defaults to []."""
        plugin.add_options()
        plugin.parse_args([])
        plugin.process_options()
        assert plugin.require_collectors == []

    def test_short_flag_C(self, plugin):
        """Short form -C works the same as --require-collector."""
        plugin.add_options()
        opts = plugin.parse_args(['-C', 'meminfo', '-C', 'diskstats'])
        assert opts.require_collectors == ['meminfo', 'diskstats']


# ---------------------------------------------------------------------------
# 8. Edge cases
# ---------------------------------------------------------------------------

class TestEdgeCases:

    def test_comment_line_not_counted_as_collector(self, plugin):
        """A # HELP or # TYPE line for a collector must NOT count as found."""
        from conftest import FakeResponse
        response = FakeResponse(
            '# HELP node_filesystem_avail_bytes help text\n'
            '# TYPE node_filesystem_avail_bytes gauge\n'
            'node_exporter_build_info{version="0.18.1"} 1\n'
        )
        plugin.require_collectors = ['filesystem']
        plugin.parse(response)
        # filesystem has only comment lines → should be CRITICAL
        assert plugin._status == 2
        assert 'filesystem' in plugin.msg

    def test_metric_line_with_labels(self, plugin):
        """node_filesystem_avail_bytes{...} 12345 should be matched."""
        from conftest import FakeResponse
        response = FakeResponse(
            'node_exporter_build_info{version="0.18.1"} 1\n'
            'node_filesystem_avail_bytes{device="/dev/sda1"} 50000\n'
        )
        plugin.require_collectors = ['filesystem']
        plugin.parse(response)
        assert plugin._status == 3  # not critical → found

    def test_partial_collector_name_not_matched(self, plugin):
        """node_textfile_extra should NOT satisfy --require-collector textfile_extra
        unless the prefix is exactly node_textfile_extra_."""
        from conftest import FakeResponse
        # 'node_text' starts with 'node_text' but not 'node_textfile_'
        response = FakeResponse(
            'node_exporter_build_info{version="0.18.1"} 1\n'
            'node_text_other_metric 1\n'
        )
        plugin.require_collectors = ['textfile']
        plugin.parse(response)
        assert plugin._status == 2  # CRITICAL – 'textfile' not found
