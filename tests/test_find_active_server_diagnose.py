#!/usr/bin/env python3
"""
Locally reproducible unit tests for find_active_server.py --diagnose mode.

No network access required — all I/O is mocked.

Usage:
    python3 tests/test_find_active_server_diagnose.py

Note: the upstream harisekhon pylib has compatibility issues with Python 3.12+
(ast.Str removal) and pytest's import runner.  Direct execution is the
supported path; the ast.Str shim below handles the Python 3.12+ gap.
"""

from __future__ import print_function

import ast
import io
import os
import re
import socket
import sys
import unittest
from unittest.mock import patch, MagicMock

# Python 3.12+ removed ast.Str; the harisekhon pylib still references it.
# Patch before any harisekhon import.
if not hasattr(ast, 'Str'):
    ast.Str = ast.Constant  # type: ignore[attr-defined]

# Make sure pylib is on sys.path (mirrors what find_active_server.py does)
_srcdir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
_libdir = os.path.join(_srcdir, 'pylib')
for _p in (_srcdir, _libdir):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# harisekhon's get_topfile() fails when the top frame is a pytest runner
# (<frozen runpy> etc.).  Pre-import the utils module and patch isFilename
# so the import chain doesn't crash under pytest / unusual runners.
try:
    import harisekhon.utils as _hu  # type: ignore
    _orig_isFilename = _hu.isFilename
    def _patched_isFilename(val):
        if isinstance(val, str) and val.startswith('<') and val.endswith('>'):
            return True
        return _orig_isFilename(val)
    _hu.isFilename = _patched_isFilename
except Exception:
    pass

# Now safe to import the module under test
from find_active_server import FindActiveServer  # noqa: E402


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_instance(diagnose=False, protocol=None, hosts=None, port=80,
                   num_threads=1, request_timeout=2, regex=None):
    """Create a FindActiveServer instance with sane test defaults.

    Bypasses the CLI option-parsing pipeline entirely so tests stay fast
    and deterministic.
    """
    inst = FindActiveServer.__new__(FindActiveServer)
    # Minimal __init__ equivalent — skip CLI.__init__ (argparse, etc.)
    inst.host_list = hosts or []
    inst.default_port = 80
    inst.port = port
    inst.protocol = protocol
    inst.url_path = None
    inst.regex = re.compile(regex) if regex else None
    inst.request_timeout = request_timeout
    inst.num_threads = num_threads
    inst._diagnose = diagnose
    inst._diag_results = []
    # queue is needed by collect_results but we don't use it in unit tests
    # that call check methods directly
    import queue as _queue
    inst.queue = _queue.Queue()
    # Mock get_opt so run() works without full CLI option parsing
    _quiet = False
    def fake_get_opt(key):
        if key == 'quiet':
            return _quiet
        if key == 'diagnose':
            return diagnose
        return None
    inst.get_opt = fake_get_opt
    return inst


def _capture_stderr(func):
    """Run *func* and return (return_value, stderr_text)."""
    old_stderr = sys.stderr
    sys.stderr = buf = io.StringIO()
    try:
        ret = func()
    finally:
        sys.stderr = old_stderr
    return ret, buf.getvalue()


# ---------------------------------------------------------------------------
# Tests: _record_diag
# ---------------------------------------------------------------------------

class TestRecordDiag(unittest.TestCase):
    """Tests for the internal _record_diag helper."""

    def test_noop_when_diagnose_off(self):
        inst = _make_instance(diagnose=False)
        inst._record_diag('host1', 80, True, 'ok')
        self.assertEqual(inst._diag_results, [])

    def test_records_with_port(self):
        inst = _make_instance(diagnose=True)
        inst._record_diag('host1', 8080, False, 'connection refused')
        self.assertEqual(len(inst._diag_results), 1)
        display, ok, reason = inst._diag_results[0]
        self.assertEqual(display, 'host1:8080')
        self.assertFalse(ok)
        self.assertEqual(reason, 'connection refused')

    def test_records_without_port(self):
        inst = _make_instance(diagnose=True)
        inst._record_diag('host1', None, True, 'ping ok')
        display, ok, reason = inst._diag_results[0]
        self.assertEqual(display, 'host1')
        self.assertTrue(ok)

    def test_multiple_records_preserve_order(self):
        inst = _make_instance(diagnose=True)
        inst._record_diag('a', 80, False, 'fail-a')
        inst._record_diag('b', 80, True, 'ok-b')
        inst._record_diag('c', 80, False, 'fail-c')
        self.assertEqual(len(inst._diag_results), 3)
        self.assertEqual(inst._diag_results[1][0], 'b:80')
        self.assertTrue(inst._diag_results[1][1])


# ---------------------------------------------------------------------------
# Tests: _print_diagnostics
# ---------------------------------------------------------------------------

class TestPrintDiagnostics(unittest.TestCase):
    """Tests for the diagnostic table printed to stderr."""

    def test_output_header_and_rows(self):
        inst = _make_instance(diagnose=True)
        inst._diag_results = [
            ('server1:80', True, 'socket ok'),
            ('server2:80', False, 'socket failed: Connection refused'),
        ]
        _, stderr = _capture_stderr(inst._print_diagnostics)
        self.assertIn('=== Diagnostic Results ===', stderr)
        self.assertIn('server1:80', stderr)
        self.assertIn('server2:80', stderr)
        self.assertIn('OK', stderr)
        self.assertIn('FAIL', stderr)
        self.assertIn('socket ok', stderr)
        self.assertIn('Connection refused', stderr)
        self.assertIn('Total: 2 (1 ok, 1 failed)', stderr)

    def test_all_fail_summary(self):
        inst = _make_instance(diagnose=True)
        inst._diag_results = [
            ('h1:80', False, 'timeout'),
            ('h2:80', False, 'refused'),
            ('h3:80', False, 'dns'),
        ]
        _, stderr = _capture_stderr(inst._print_diagnostics)
        self.assertIn('Total: 3 (0 ok, 3 failed)', stderr)

    def test_all_ok_summary(self):
        inst = _make_instance(diagnose=True)
        inst._diag_results = [
            ('h1:80', True, 'socket ok'),
            ('h2:80', True, 'socket ok'),
        ]
        _, stderr = _capture_stderr(inst._print_diagnostics)
        self.assertIn('Total: 2 (2 ok, 0 failed)', stderr)

    def test_empty_results(self):
        inst = _make_instance(diagnose=True)
        _, stderr = _capture_stderr(inst._print_diagnostics)
        self.assertIn('No hosts were checked', stderr)

    def test_column_alignment(self):
        """Hosts with different name lengths should still align status."""
        inst = _make_instance(diagnose=True)
        inst._diag_results = [
            ('short:80', True, 'ok'),
            ('very-long-hostname:80', False, 'nope'),
        ]
        _, stderr = _capture_stderr(inst._print_diagnostics)
        lines = [l for l in stderr.splitlines() if 'short' in l or 'very-long' in l]
        self.assertEqual(len(lines), 2)
        # The 'OK' / 'FAIL' token should start at the same column
        ok_pos = lines[0].index('OK')
        fail_pos = lines[1].index('FAIL')
        self.assertEqual(ok_pos, fail_pos)


# ---------------------------------------------------------------------------
# Tests: check_socket diagnostics
# ---------------------------------------------------------------------------

class TestCheckSocketDiagnose(unittest.TestCase):

    @patch('find_active_server.socket.create_connection')
    def test_success(self, mock_conn):
        mock_conn.return_value = MagicMock()
        inst = _make_instance(diagnose=True, port=8080)
        result = inst.check_socket('myhost', 8080)
        self.assertEqual(result, ('myhost', 8080))
        self.assertEqual(len(inst._diag_results), 1)
        self.assertTrue(inst._diag_results[0][1])
        self.assertEqual(inst._diag_results[0][2], 'socket ok')

    @patch('find_active_server.socket.create_connection')
    def test_failure_connection_refused(self, mock_conn):
        mock_conn.side_effect = socket.error('Connection refused')
        inst = _make_instance(diagnose=True, port=8080)
        result = inst.check_socket('myhost', 8080)
        self.assertIsNone(result)
        self.assertEqual(len(inst._diag_results), 1)
        self.assertFalse(inst._diag_results[0][1])
        self.assertIn('Connection refused', inst._diag_results[0][2])

    @patch('find_active_server.socket.create_connection')
    def test_failure_timeout(self, mock_conn):
        mock_conn.side_effect = socket.timeout('timed out')
        inst = _make_instance(diagnose=True, port=443)
        result = inst.check_socket('slowhost', 443)
        self.assertIsNone(result)
        self.assertIn('timed out', inst._diag_results[0][2])

    @patch('find_active_server.socket.create_connection')
    def test_no_recording_when_diagnose_off(self, mock_conn):
        mock_conn.side_effect = socket.error('Connection refused')
        inst = _make_instance(diagnose=False, port=80)
        inst.check_socket('myhost', 80)
        self.assertEqual(inst._diag_results, [])


# ---------------------------------------------------------------------------
# Tests: check_http diagnostics
# ---------------------------------------------------------------------------

class TestCheckHttpDiagnose(unittest.TestCase):

    @patch('find_active_server.requests.get')
    def test_success_200(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.content = b'hello world'
        mock_resp.reason = 'OK'
        mock_get.return_value = mock_resp

        inst = _make_instance(diagnose=True, protocol='http')
        result = inst.check_http('webhost', 80, '')
        self.assertEqual(result, ('webhost', 80))
        self.assertTrue(inst._diag_results[0][1])
        self.assertEqual(inst._diag_results[0][2], 'HTTP 200 OK')

    @patch('find_active_server.requests.get')
    def test_http_500(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        mock_resp.reason = 'Internal Server Error'
        mock_resp.content = b'error'
        mock_get.return_value = mock_resp

        inst = _make_instance(diagnose=True, protocol='http')
        result = inst.check_http('webhost', 80, '')
        self.assertIsNone(result)
        self.assertFalse(inst._diag_results[0][1])
        self.assertIn('HTTP 500', inst._diag_results[0][2])

    @patch('find_active_server.requests.get')
    def test_http_404(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 404
        mock_resp.reason = 'Not Found'
        mock_resp.content = b'not found'
        mock_get.return_value = mock_resp

        inst = _make_instance(diagnose=True, protocol='http')
        result = inst.check_http('webhost', 80, '/missing')
        self.assertIsNone(result)
        self.assertIn('HTTP 404', inst._diag_results[0][2])

    @patch('find_active_server.requests.get')
    def test_connection_error(self, mock_get):
        import requests as _req
        mock_get.side_effect = _req.exceptions.ConnectionError('Connection refused')

        inst = _make_instance(diagnose=True, protocol='http')
        result = inst.check_http('webhost', 80, '')
        self.assertFalse(result)
        self.assertFalse(inst._diag_results[0][1])
        self.assertIn('Connection refused', inst._diag_results[0][2])

    @patch('find_active_server.requests.get')
    def test_timeout_error(self, mock_get):
        import requests as _req
        mock_get.side_effect = _req.exceptions.Timeout('Read timed out')

        inst = _make_instance(diagnose=True, protocol='http')
        result = inst.check_http('slowhost', 80, '')
        self.assertFalse(result)
        self.assertIn('Read timed out', inst._diag_results[0][2])

    @patch('find_active_server.requests.get')
    def test_regex_match_success(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        # use str content so compiled str regex can match (Python 3 compat)
        mock_resp.content = '{"haState": "ACTIVE"}'
        mock_resp.reason = 'OK'
        mock_get.return_value = mock_resp

        inst = _make_instance(diagnose=True, protocol='http',
                              regex=r'"haState"\s*:\s*"ACTIVE"')
        result = inst.check_http('rm1', 8088, '/ws/v1/cluster')
        self.assertEqual(result, ('rm1', 8088))
        self.assertTrue(inst._diag_results[0][1])

    @patch('find_active_server.requests.get')
    def test_regex_no_match(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.content = '{"haState": "STANDBY"}'
        mock_resp.reason = 'OK'
        mock_get.return_value = mock_resp

        inst = _make_instance(diagnose=True, protocol='http',
                              regex=r'"haState"\s*:\s*"ACTIVE"')
        result = inst.check_http('rm1', 8088, '/ws/v1/cluster')
        self.assertIsNone(result)
        self.assertFalse(inst._diag_results[0][1])
        self.assertIn('regex no match', inst._diag_results[0][2])


# ---------------------------------------------------------------------------
# Tests: check_ping diagnostics
# ---------------------------------------------------------------------------

class TestCheckPingDiagnose(unittest.TestCase):

    @patch('find_active_server.subprocess.Popen')
    def test_ping_success(self, mock_popen):
        proc = MagicMock()
        proc.communicate.return_value = (b'1 packets received', b'')
        proc.returncode = 0
        mock_popen.return_value = proc

        inst = _make_instance(diagnose=True)
        result = inst.check_ping('myhost', 1, 3)
        self.assertEqual(result, 'myhost')
        self.assertTrue(inst._diag_results[0][1])
        self.assertEqual(inst._diag_results[0][2], 'ping ok')
        # ping diagnostics should NOT include a port
        self.assertEqual(inst._diag_results[0][0], 'myhost')

    @patch('find_active_server.subprocess.Popen')
    def test_ping_failure(self, mock_popen):
        proc = MagicMock()
        proc.communicate.return_value = (b'', b'no route to host')
        proc.returncode = 1
        mock_popen.return_value = proc

        inst = _make_instance(diagnose=True)
        result = inst.check_ping('deadhost', 1, 3)
        self.assertIsNone(result)
        self.assertFalse(inst._diag_results[0][1])
        self.assertIn('ping failed', inst._diag_results[0][2])
        self.assertIn('exit 1', inst._diag_results[0][2])

    @patch('find_active_server.subprocess.Popen')
    def test_ping_oserror(self, mock_popen):
        mock_popen.side_effect = OSError('ping not found')

        inst = _make_instance(diagnose=True)
        # die() raises SystemExit, so we catch it
        with self.assertRaises(SystemExit):
            inst.check_ping('anyhost', 1, 3)
        self.assertFalse(inst._diag_results[0][1])
        self.assertIn('ping not found', inst._diag_results[0][2])


# ---------------------------------------------------------------------------
# Tests: end-to-end run() in diagnose mode
# ---------------------------------------------------------------------------

class TestRunDiagnose(unittest.TestCase):
    """Integration tests: exercise run() with mocked check methods."""

    @patch('find_active_server.socket.create_connection')
    def test_all_fail_socket_diagnose(self, mock_conn):
        """All hosts fail socket check → exit 1, diagnostics on stderr."""
        mock_conn.side_effect = socket.error('Connection refused')

        inst = _make_instance(
            diagnose=True, protocol=None,  # socket mode
            hosts=['h1', 'h2', 'h3'], port=80, num_threads=1,
        )
        from multiprocessing.pool import ThreadPool
        inst.pool = ThreadPool(processes=1)

        old_stdout, old_stderr = sys.stdout, sys.stderr
        sys.stdout = io.StringIO()
        sys.stderr = err_buf = io.StringIO()
        try:
            with self.assertRaises(SystemExit) as ctx:
                inst.run()
        finally:
            sys.stdout, sys.stderr = old_stdout, old_stderr
        self.assertEqual(ctx.exception.code, 1)
        stderr = err_buf.getvalue()
        self.assertIn('=== Diagnostic Results ===', stderr)
        self.assertIn('Total: 3 (0 ok, 3 failed)', stderr)

    @patch('find_active_server.socket.create_connection')
    def test_one_success_socket_diagnose(self, mock_conn):
        """One host succeeds → exit 0, stdout has host, stderr has table."""
        def side_effect(addr, timeout):
            if addr[0] == 'good':
                return MagicMock()
            raise socket.error('Connection refused')

        mock_conn.side_effect = side_effect

        inst = _make_instance(
            diagnose=True, protocol=None,
            hosts=['bad1', 'good', 'bad2'], port=80, num_threads=1,
        )
        from multiprocessing.pool import ThreadPool
        inst.pool = ThreadPool(processes=1)

        # finish() calls sys.exit(0), capture both stdout and stderr
        old_stdout, old_stderr = sys.stdout, sys.stderr
        sys.stdout = out_buf = io.StringIO()
        sys.stderr = err_buf = io.StringIO()
        try:
            with self.assertRaises(SystemExit) as ctx:
                inst.run()
        finally:
            sys.stdout, sys.stderr = old_stdout, old_stderr

        self.assertEqual(ctx.exception.code, 0)
        self.assertIn('good', out_buf.getvalue())
        stderr = err_buf.getvalue()
        self.assertIn('=== Diagnostic Results ===', stderr)
        self.assertIn('Total: 3 (1 ok, 2 failed)', stderr)

    @patch('find_active_server.requests.get')
    def test_all_fail_http_diagnose(self, mock_get):
        """All HTTP checks fail → diagnostics show distinct failure reasons."""
        import requests as _req

        call_count = [0]
        def side_effect(*args, **kwargs):
            call_count[0] += 1
            if call_count[0] == 1:
                raise _req.exceptions.ConnectionError('refused')
            if call_count[0] == 2:
                resp = MagicMock()
                resp.status_code = 503
                resp.reason = 'Service Unavailable'
                resp.content = b''
                return resp
            raise _req.exceptions.Timeout('timed out')

        mock_get.side_effect = side_effect

        inst = _make_instance(
            diagnose=True, protocol='http',
            hosts=['web1', 'web2', 'web3'], port=80, num_threads=1,
        )
        from multiprocessing.pool import ThreadPool
        inst.pool = ThreadPool(processes=1)

        old_stdout, old_stderr = sys.stdout, sys.stderr
        sys.stdout = io.StringIO()
        sys.stderr = err_buf = io.StringIO()
        try:
            with self.assertRaises(SystemExit) as ctx:
                inst.run()
        finally:
            sys.stdout, sys.stderr = old_stdout, old_stderr
        self.assertEqual(ctx.exception.code, 1)
        self.assertEqual(len(inst._diag_results), 3)
        reasons = [r[2] for r in inst._diag_results]
        # Verify we get three *different* failure reasons
        self.assertTrue(any('refused' in r for r in reasons))
        self.assertTrue(any('503' in r for r in reasons))
        self.assertTrue(any('timed out' in r for r in reasons))


# ---------------------------------------------------------------------------
# Tests: quiet mode interaction with diagnose
# ---------------------------------------------------------------------------

class TestQuietDiagnoseInteraction(unittest.TestCase):

    @patch('find_active_server.socket.create_connection')
    def test_quiet_suppressed_but_diag_shown(self, mock_conn):
        """--quiet --diagnose: no NO_AVAILABLE_SERVER on stdout,
        but diagnostics still on stderr."""
        mock_conn.side_effect = socket.error('refused')

        inst = _make_instance(
            diagnose=True, protocol=None,
            hosts=['h1'], port=80, num_threads=1,
        )
        # Simulate --quiet
        inst._quiet = True
        # Monkey-patch get_opt for the 'quiet' key
        _orig_get_opt = getattr(inst, 'get_opt', None)
        def fake_get_opt(key):
            if key == 'quiet':
                return True
            if _orig_get_opt:
                return _orig_get_opt(key)
            return None
        inst.get_opt = fake_get_opt

        from multiprocessing.pool import ThreadPool
        inst.pool = ThreadPool(processes=1)

        old_stdout, old_stderr = sys.stdout, sys.stderr
        sys.stdout = out_buf = io.StringIO()
        sys.stderr = err_buf = io.StringIO()
        try:
            with self.assertRaises(SystemExit):
                inst.run()
        finally:
            sys.stdout, sys.stderr = old_stdout, old_stderr

        stdout_text = out_buf.getvalue()
        stderr_text = err_buf.getvalue()
        # stdout should NOT have NO_AVAILABLE_SERVER (quiet suppresses it)
        self.assertNotIn('NO_AVAILABLE_SERVER', stdout_text)
        # stderr should still have diagnostic table
        self.assertIn('=== Diagnostic Results ===', stderr_text)


# ---------------------------------------------------------------------------
# Tests: default behavior unchanged (no --diagnose)
# ---------------------------------------------------------------------------

class TestDefaultBehaviorUnchanged(unittest.TestCase):

    @patch('find_active_server.socket.create_connection')
    def test_no_diag_no_stderr_output(self, mock_conn):
        """Without --diagnose, nothing extra goes to stderr."""
        mock_conn.side_effect = socket.error('refused')
        inst = _make_instance(
            diagnose=False, protocol=None,
            hosts=['h1'], port=80, num_threads=1,
        )
        from multiprocessing.pool import ThreadPool
        inst.pool = ThreadPool(processes=1)

        old_stdout, old_stderr = sys.stdout, sys.stderr
        sys.stdout = io.StringIO()
        sys.stderr = err_buf = io.StringIO()
        try:
            with self.assertRaises(SystemExit):
                inst.run()
        finally:
            sys.stdout, sys.stderr = old_stdout, old_stderr

        self.assertNotIn('Diagnostic', err_buf.getvalue())

    @patch('find_active_server.socket.create_connection')
    def test_first_success_wins_no_diag(self, mock_conn):
        """Without --diagnose, first successful host is returned immediately."""
        def side_effect(addr, timeout):
            if addr[0] == 'good':
                return MagicMock()
            raise socket.error('refused')
        mock_conn.side_effect = side_effect

        inst = _make_instance(
            diagnose=False, protocol=None,
            hosts=['good', 'bad'], port=80, num_threads=1,
        )
        from multiprocessing.pool import ThreadPool
        inst.pool = ThreadPool(processes=1)

        old_stdout = sys.stdout
        sys.stdout = out_buf = io.StringIO()
        try:
            with self.assertRaises(SystemExit) as ctx:
                inst.run()
        finally:
            sys.stdout = old_stdout

        self.assertEqual(ctx.exception.code, 0)
        self.assertIn('good', out_buf.getvalue())


if __name__ == '__main__':
    unittest.main(verbosity=2)
