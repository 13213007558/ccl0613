"""Shared pytest fixtures and import shims for the tag-query tool tests.

The real ``harisekhon`` pylib is an optional git submodule and the production
scripts normally hit live Docker registries over HTTP.  For unit tests we want
neither dependency: this conftest pre-populates ``sys.modules`` with minimal
fakes for ``harisekhon``, ``harisekhon.utils``, and ``requests`` so the
production modules can be imported and exercised without network access.
"""

from __future__ import print_function

import argparse
import json
import os
import sys
import types

# ---------------------------------------------------------------------------
# Make the repository root importable so `import dockerhub_show_tags` works.
# ---------------------------------------------------------------------------
_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)


# ---------------------------------------------------------------------------
# Mock `requests`
# ---------------------------------------------------------------------------
class _DummyRequestException(Exception):
    pass


_mock_requests = types.ModuleType('requests')
_mock_requests.get = lambda *args, **kwargs: None
_mock_requests.exceptions = types.SimpleNamespace(
    RequestException=_DummyRequestException,
)
sys.modules.setdefault('requests', _mock_requests)


# ---------------------------------------------------------------------------
# Mock `harisekhon` + `harisekhon.utils`
# ---------------------------------------------------------------------------
class _MockLogger(object):
    """Stand-in for the harisekhon logger used by the production code."""

    def __init__(self):
        self.level = 20  # INFO

    # pylint: disable=unused-argument
    def debug(self, *args, **kwargs):
        return None

    def info(self, *args, **kwargs):
        return None

    def warn(self, *args, **kwargs):
        return None

    def warning(self, *args, **kwargs):
        return None

    def error(self, *args, **kwargs):
        return None

    def isEnabledFor(self, level):  # pylint: disable=invalid-name
        return False

    def setLevel(self, level):  # pylint: disable=invalid-name
        self.level = level


def _die(msg=''):
    # The production code uses die() only on fatal errors.  Tests should never
    # trip those paths, so keep this a quiet no-op rather than aborting pytest.
    return str(msg)


def _jsonpp(data):
    if isinstance(data, (bytes, bytearray)):
        data = data.decode('utf-8', errors='replace')
    return json.dumps(json.loads(data), indent=4, sort_keys=True)


def _is_json(data):
    if isinstance(data, (bytes, bytearray)):
        data = data.decode('utf-8', errors='replace')
    try:
        json.loads(data)
        return True
    except (ValueError, TypeError):
        return False


def _log_option(name, value):
    return None


def _validate_passthrough(value):
    return value


class _MockCLI(object):
    """Minimal stand-in for harisekhon.CLI.

    Production code calls ``self.add_opt(...)`` / ``self.get_opt(...)`` and
    reads ``self.args`` / ``self._CLI__parser``.  The test helpers set
    ``self.opts`` and ``self.args`` directly and then invoke ``run()``.
    """

    def __init__(self):
        self._CLI__parser = argparse.ArgumentParser(add_help=False)
        self.opts = argparse.Namespace()
        self.args = []
        self.timeout_default = 30
        self.verbose = 0

    # ---- option plumbing ---------------------------------------------------
    def add_opt(self, *args, **kwargs):
        return None

    def get_opt(self, name):
        return getattr(self.opts, name, None)

    def add_hostoption(self, *args, **kwargs):
        return None

    def add_useroption(self, *args, **kwargs):
        return None

    def add_ssl_option(self, *args, **kwargs):
        return None

    def add_verbose_option(self, *args, **kwargs):
        return None

    def add_timeout_option(self, *args, **kwargs):
        return None

    def add_quiet_option(self, *args, **kwargs):
        return None

    def add_json_option(self, *args, **kwargs):
        return None

    # ---- lifecycle hooks ---------------------------------------------------
    def process_options(self):
        return None

    def usage(self, msg=''):
        raise SystemExit(str(msg))

    def main(self):
        self.process_options()
        self.run()

    def run(self):  # pragma: no cover - overridden by subclasses
        raise NotImplementedError


_mock_harisekhon = types.ModuleType('harisekhon')
_mock_harisekhon.CLI = _MockCLI

_mock_utils = types.ModuleType('harisekhon.utils')
_mock_utils.log = _MockLogger()
_mock_utils.die = _die
_mock_utils.prog = 'test'
_mock_utils.isJson = _is_json
_mock_utils.isStr = lambda v: isinstance(v, str)
_mock_utils.jsonpp = _jsonpp
_mock_utils.support_msg_api = lambda: 'support message'
_mock_utils.UnknownError = type('UnknownError', (RuntimeError,), {})
_mock_utils.log_option = _log_option
_mock_utils.validate_host = _validate_passthrough
_mock_utils.validate_port = _validate_passthrough
_mock_utils.validate_user = _validate_passthrough
_mock_utils.validate_password = _validate_passthrough

_mock_harisekhon.utils = _mock_utils

sys.modules.setdefault('harisekhon', _mock_harisekhon)
sys.modules.setdefault('harisekhon.utils', _mock_utils)
