# conftest.py — ensure harisekhon can initialize under pytest
#
# The harisekhon library uses inspect.stack() at import time (utils.py line 2293)
# to determine the "top file". Under pytest, the topmost frame is <frozen runpy>
# which fails harisekhon's filename validation.
# We patch inspect.getfile before any test module imports harisekhon.
#
# Also patches ast.Str (removed in Python 3.12+) so harisekhon.utils.get_file_version
# can parse __version__ from the script source.

import ast
import inspect
import os

# ---- ast.Str shim (removed in Python 3.12+) ----
# harisekhon uses: isinstance(node, ast.Str) → node.s
# In Python 3.12+, string literals are ast.Constant with .value instead of ast.Str with .s
if not hasattr(ast, 'Str'):
    class _StrShim(ast.Constant):
        """Backwards-compatible ast.Str: isinstance check + .s property."""
        @property
        def s(self):
            return self.value
    ast.Str = _StrShim  # pylint: disable=invalid-name

# ---- inspect.getfile shim for pytest runner ----
_original_getfile = inspect.getfile
_conftest_dir = os.path.dirname(os.path.abspath(__file__))
_fallback_script = os.path.join(_conftest_dir, '..', 'ambari_trigger_service_checks.py')


def _patched_getfile(obj):
    result = _original_getfile(obj)
    # <frozen runpy> is not a real file — substitute a plausible script path
    if result and ('<frozen' in result or not os.path.isfile(result)):
        return os.path.abspath(_fallback_script)
    return result


inspect.getfile = _patched_getfile
