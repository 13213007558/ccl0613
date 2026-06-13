"""
conftest.py – pytest fixtures and harisekhon mock for unit-testing
Nagios plugins that depend on the HariSekhon pylib (not vendored).

The mock is installed into sys.modules *before* any check_*.py plugin
is imported, so the plugin's `from harisekhon import …` succeeds.
"""

from __future__ import absolute_import
from __future__ import division
from __future__ import print_function
from __future__ import unicode_literals

import logging
import sys
import types
from unittest.mock import MagicMock

import pytest

# ---------------------------------------------------------------------------
# Minimal harisekhon stub
# ---------------------------------------------------------------------------

# A version_regex that matches semver-like strings (same intent as the real one)
_VERSION_REGEX = r'\d+(?:\.\d+)+'


class _StubOptParser:
    """Minimal argparse wrapper that mimics the harisekhon option API."""

    def __init__(self):
        import argparse
        self._parser = argparse.ArgumentParser()
        self._opts = None

    def add_opt(self, *args, **kwargs):
        self._parser.add_argument(*args, **kwargs)

    def get_opt(self, name):
        if self._opts is None:
            self._opts, _ = self._parser.parse_known_args([])
        return getattr(self._opts, name, None)

    def parse_args(self, args=None):
        self._opts, _ = self._parser.parse_known_args(args or [])
        return self._opts


# Nagios exit codes
_OK = 0
_WARNING = 1
_CRITICAL = 2
_UNKNOWN = 3


class RestVersionNagiosPlugin(_StubOptParser):
    """Stub base class that provides the minimum surface used by subclasses."""

    def __init__(self):
        super().__init__()
        self.name = ['Stub']
        self.default_port = None
        self.path = '/'
        self.auth = False
        self.json = False
        self.msg = ''
        self._status = _UNKNOWN
        self.expected = None

    # -- status helpers ------------------------------------------------------
    def ok(self):
        self._status = _OK

    def warning(self):
        self._status = _WARNING

    def critical(self):
        self._status = _CRITICAL

    def unknown(self):
        self._status = _UNKNOWN

    # -- lifecycle stubs (overridable by subclasses) -------------------------
    def add_options(self):
        self.add_opt('-e', '--expected', help='Expected version regex')

    def process_options(self):
        self.expected = self.get_opt('expected')

    # -- convenience ---------------------------------------------------------
    def main(self):
        """Not called in unit tests, but keeps parity with real plugins."""
        self.add_options()
        self.process_options()


class RestNagiosPlugin(RestVersionNagiosPlugin):
    pass


# -- Install into sys.modules ------------------------------------------------

_harisekhon = types.ModuleType('harisekhon')
_harisekhon.RestVersionNagiosPlugin = RestVersionNagiosPlugin
_harisekhon.RestNagiosPlugin = RestNagiosPlugin
_harisekhon.__path__ = []

_harisekhon_utils = types.ModuleType('harisekhon.utils')
_harisekhon_utils.log = logging.getLogger('harisekhon')
_harisekhon_utils.version_regex = _VERSION_REGEX
_harisekhon_utils.UnknownError = type('UnknownError', (Exception,), {})
_harisekhon_utils.support_msg = lambda: ''

sys.modules.setdefault('harisekhon', _harisekhon)
sys.modules.setdefault('harisekhon.utils', _harisekhon_utils)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

class FakeResponse:
    """Mimics the `req` object passed to parse() – only .content is used."""

    def __init__(self, content):
        self.content = content


# Sample node_exporter /metrics output covering several collectors
SAMPLE_NODE_EXPORTER_METRICS = """\
# HELP node_cpu_seconds_total Seconds the cpus spent in each mode.
# TYPE node_cpu_seconds_total counter
node_cpu_seconds_total{cpu="0",mode="idle"} 12345.67
node_cpu_seconds_total{cpu="0",mode="system"} 234.56
# HELP node_exporter_build_info A metric with a constant '1' value labeled by version.
# TYPE node_exporter_build_info gauge
node_exporter_build_info{branch="HEAD",goversion="go1.12.5",revision="abc123",version="0.18.1"} 1
# HELP node_filesystem_avail_bytes Filesystem space available to non-root users in bytes.
# TYPE node_filesystem_avail_bytes gauge
node_filesystem_avail_bytes{device="/dev/sda1",fstype="ext4",mountpoint="/"} 50000000000
node_filesystem_size_bytes{device="/dev/sda1",fstype="ext4",mountpoint="/"} 100000000000
# HELP node_textfile_scrape_error 1 if there was an error opening or reading a file, 0 otherwise
# TYPE node_textfile_scrape_error gauge
node_textfile_scrape_error 0
# HELP node_network_receive_bytes_total Network device statistic receive_bytes.
# TYPE node_network_receive_bytes_total counter
node_network_receive_bytes_total{device="eth0"} 987654321
"""

SAMPLE_METRICS_NO_TEXTFILE = """\
# HELP node_exporter_build_info A metric with a constant '1' value labeled by version.
# TYPE node_exporter_build_info gauge
node_exporter_build_info{branch="HEAD",goversion="go1.12.5",revision="abc123",version="0.18.1"} 1
# HELP node_filesystem_avail_bytes Filesystem space available to non-root users in bytes.
# TYPE node_filesystem_avail_bytes gauge
node_filesystem_avail_bytes{device="/dev/sda1",fstype="ext4",mountpoint="/"} 50000000000
# HELP node_network_receive_bytes_total Network device statistic receive_bytes.
# TYPE node_network_receive_bytes_total counter
node_network_receive_bytes_total{device="eth0"} 987654321
"""

SAMPLE_METRICS_NO_BUILD_INFO = """\
# HELP node_filesystem_avail_bytes Filesystem space available to non-root users in bytes.
# TYPE node_filesystem_avail_bytes gauge
node_filesystem_avail_bytes{device="/dev/sda1",fstype="ext4",mountpoint="/"} 50000000000
node_filesystem_size_bytes{device="/dev/sda1",fstype="ext4",mountpoint="/"} 100000000000
# HELP node_textfile_scrape_error 1 if there was an error opening or reading a file, 0 otherwise
# TYPE node_textfile_scrape_error gauge
node_textfile_scrape_error 0
"""


@pytest.fixture
def plugin():
    """Return a fresh plugin instance (no CLI parsing)."""
    # Import here so that the sys.modules patch above has taken effect
    import importlib
    # Remove cached module if present so each test gets a fresh import
    mod_name = 'check_prometheus_node_exporter_version'
    if mod_name in sys.modules:
        del sys.modules[mod_name]

    import os
    srcdir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    # Use importlib to load the file directly (bypasses package requirements)
    spec = importlib.util.spec_from_file_location(
        mod_name,
        os.path.join(srcdir, 'check_prometheus_node_exporter_version.py'),
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)

    instance = mod.CheckPrometheusNodeExporterVersion()
    return instance


@pytest.fixture
def full_metrics_response():
    """FakeResponse with all collectors present (filesystem, textfile, network)."""
    return FakeResponse(SAMPLE_NODE_EXPORTER_METRICS)


@pytest.fixture
def no_textfile_response():
    """FakeResponse with filesystem but without textfile metrics."""
    return FakeResponse(SAMPLE_METRICS_NO_TEXTFILE)


@pytest.fixture
def no_build_info_response():
    """FakeResponse with collectors but without node_exporter_build_info."""
    return FakeResponse(SAMPLE_METRICS_NO_BUILD_INFO)


@pytest.fixture
def empty_response():
    """FakeResponse with completely empty metrics."""
    return FakeResponse('')
