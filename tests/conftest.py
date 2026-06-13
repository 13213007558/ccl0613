#  vim:ts=4:sts=4:sw=4:et
#
#  pytest conftest – provides a lightweight harisekhon stub so that
#  check_grafana_health.py (and similar plugins) can be imported in
#  unit-test environments where the pylib git-submodule is not checked out.

import sys
import types


def _install_harisekhon_stub():
    """Register a minimal harisekhon package in sys.modules.

    Only installs the stub when no real harisekhon package is already
    available, so it never masks a genuine installation.
    """
    if 'harisekhon' in sys.modules:
        return

    pkg = types.ModuleType('harisekhon')

    class RestNagiosPlugin:
        """Minimal stand-in for harisekhon.RestNagiosPlugin."""

        def __init__(self, *args, **kwargs):
            self._critical = False
            self._warning = False
            self.msg = ''
            self._options = {}
            self.name = ''
            self.default_port = None
            self.path = ''
            self.auth = ''
            self.json = False

        # -- option handling -------------------------------------------------
        def add_opt(self, name, help='', default=None):  # noqa: A002
            key = name.lstrip('-').replace('-', '_')
            self._options.setdefault(key, default)

        def get_opt(self, name):
            key = name.lstrip('-').replace('-', '_')
            return self._options.get(key)

        # -- Nagios state helpers -------------------------------------------
        def critical(self):
            self._critical = True

        def warning(self):
            self._warning = True

        # -- stubs for base-class lifecycle hooks ----------------------------
        def add_options(self):
            pass

        def process_options(self):
            pass

        def main(self):
            pass

    pkg.RestNagiosPlugin = RestNagiosPlugin

    # Also stub RestVersionNagiosPlugin (used by check_grafana_version.py)
    # so that importing sibling plugins does not break.
    pkg.RestVersionNagiosPlugin = type(
        'RestVersionNagiosPlugin', (RestNagiosPlugin,), {}
    )

    sys.modules['harisekhon'] = pkg


_install_harisekhon_stub()
