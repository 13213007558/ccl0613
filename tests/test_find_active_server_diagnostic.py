#!/usr/bin/env python3
#  vim:ts=4:sts=4:sw=4:et

"""

Locally reproducible tests for find_active_server.py --diagnostic mode.

These tests do NOT touch the network: they start a local TCP listener and a local HTTP server
bound to 127.0.0.1 on ephemeral ports, and use freshly-closed ports as guaranteed-dead hosts.
They invoke the real find_active_server.py as a subprocess and assert on stdout, stderr and exit
code separately, since the contract is:

    stdout = machine-readable result (selected host, or NO_AVAILABLE_SERVER, or blank with --quiet)
    stderr = human diagnostics (only when --diagnostic is given)

Run directly:   python3 tests/test_find_active_server_diagnostic.py
Or via unittest: python3 -m unittest tests.test_find_active_server_diagnostic

(find_active_server.py needs its pylib submodule available on the import path, exactly as for
normal use.)

"""

from __future__ import absolute_import
from __future__ import print_function

import os
import socket
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SRCDIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(SRCDIR, 'find_active_server.py')


def free_port():
    """Bind to an ephemeral port, then release it, returning a port number that is currently free
    (used as a guaranteed connection-refused 'dead' host for the duration of a test)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]
    finally:
        sock.close()


class TcpListener(object):
    """Accept-and-close TCP listener on 127.0.0.1, used as a live 'socket OK' host."""

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(('127.0.0.1', 0))
        self.sock.listen(16)
        self.port = self.sock.getsockname()[1]
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve)
        self._thread.daemon = True

    def start(self):
        self._thread.start()

    def _serve(self):
        self.sock.settimeout(0.25)
        while not self._stop.is_set():
            try:
                conn, _ = self.sock.accept()
                conn.close()
            except socket.timeout:
                continue
            except OSError:
                break

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=5)
        self.sock.close()


class _Handler(BaseHTTPRequestHandler):

    def do_GET(self):  # noqa: N802 (http.server API)
        if self.path.startswith('/down'):
            self.send_response(503)
            self.end_headers()
            self.wfile.write(b'unavailable')
            return
        body = b'this is the active master node'
        self.send_response(200)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # silence per-request logging
        pass


class HttpListener(object):
    """Local HTTP server: '/' -> 200 with body, '/down' -> 503."""

    def __init__(self):
        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), _Handler)
        self.port = self.httpd.server_address[1]
        self._thread = threading.Thread(target=self.httpd.serve_forever)
        self._thread.daemon = True

    def start(self):
        self._thread.start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self._thread.join(timeout=5)


class FindActiveServerDiagnosticTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tcp = TcpListener()
        cls.tcp.start()
        cls.http = HttpListener()
        cls.http.start()
        cls.live_port = cls.tcp.port
        cls.http_port = cls.http.port
        # capture two distinct dead ports up front
        cls.dead_port = free_port()
        cls.dead_port2 = free_port()
        while cls.dead_port2 == cls.dead_port:
            cls.dead_port2 = free_port()

    @classmethod
    def tearDownClass(cls):
        cls.tcp.stop()
        cls.http.stop()

    # -- helpers ---------------------------------------------------------------

    def run_tool(self, *args):
        env = os.environ.copy()
        # $HOST would otherwise take precedence over the hosts we pass explicitly
        env.pop('HOST', None)
        proc = subprocess.run([sys.executable, SCRIPT] + list(args),
                              cwd=SRCDIR, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, timeout=30)
        return proc.returncode, proc.stdout.strip(), proc.stderr

    @staticmethod
    def line_for(stderr, needle):
        for line in stderr.splitlines():
            if needle in line:
                return line
        return ''

    def host(self, port):
        return '127.0.0.1:{0}'.format(port)

    # -- diagnostic: socket ----------------------------------------------------

    def test_socket_diagnostic_reports_each_host_and_still_selects(self):
        code, out, err = self.run_tool('--diagnostic', '-n1',
                                       self.host(self.dead_port), self.host(self.live_port))
        # default fast-select behaviour preserved: the live host is still chosen on stdout
        self.assertEqual(code, 0)
        self.assertEqual(out, self.host(self.live_port))
        # per-host diagnostics on stderr, with a failure reason for the dead host
        self.assertIn('diagnostics', err)
        dead_line = self.line_for(err, self.host(self.dead_port))
        live_line = self.line_for(err, self.host(self.live_port))
        self.assertIn('FAILED', dead_line)
        self.assertNotEqual(dead_line.split('FAILED')[-1].strip(), '', 'dead host should have a reason')
        self.assertIn('OK', live_line)

    def test_socket_diagnostic_all_dead_reports_all(self):
        code, out, err = self.run_tool('--diagnostic',
                                       self.host(self.dead_port), self.host(self.dead_port2))
        self.assertEqual(code, 1)
        self.assertEqual(out, 'NO_AVAILABLE_SERVER')
        self.assertIn('FAILED', self.line_for(err, self.host(self.dead_port)))
        self.assertIn('FAILED', self.line_for(err, self.host(self.dead_port2)))

    def test_quiet_diagnostic_keeps_stdout_contract_but_prints_diagnostics(self):
        code, out, err = self.run_tool('--diagnostic', '-q', self.host(self.dead_port))
        # --quiet only affects stdout (blank instead of NO_AVAILABLE_SERVER) - unchanged
        self.assertEqual(code, 1)
        self.assertEqual(out, '')
        # diagnostics are the whole point of --diagnostic, so they remain on stderr
        self.assertIn('diagnostics', err)
        self.assertIn('FAILED', self.line_for(err, self.host(self.dead_port)))

    # -- regression: default mode must be unchanged ----------------------------

    def test_default_mode_selects_without_any_diagnostics(self):
        code, out, err = self.run_tool('-n1', self.host(self.dead_port), self.host(self.live_port))
        self.assertEqual(code, 0)
        self.assertEqual(out, self.host(self.live_port))
        self.assertNotIn('diagnostics', err)

    def test_default_mode_no_server_unchanged(self):
        code, out, err = self.run_tool(self.host(self.dead_port))
        self.assertEqual(code, 1)
        self.assertEqual(out, 'NO_AVAILABLE_SERVER')
        self.assertNotIn('diagnostics', err)

    def test_default_mode_quiet_no_server_unchanged(self):
        code, out, err = self.run_tool('-q', self.host(self.dead_port))
        self.assertEqual(code, 1)
        self.assertEqual(out, '')
        self.assertNotIn('diagnostics', err)

    # -- diagnostic: http ------------------------------------------------------

    def test_http_diagnostic_status_codes_and_selection(self):
        code, out, err = self.run_tool('--diagnostic', '--http', '-n1',
                                       self.host(self.dead_port), self.host(self.http_port))
        self.assertEqual(code, 0)
        self.assertEqual(out, self.host(self.http_port))
        self.assertIn('OK', self.line_for(err, self.host(self.http_port)))
        self.assertIn('FAILED', self.line_for(err, self.host(self.dead_port)))

    def test_http_diagnostic_reports_non_200(self):
        code, out, err = self.run_tool('--diagnostic', '--http', '--url', '/down',
                                       self.host(self.http_port))
        self.assertEqual(code, 1)
        self.assertEqual(out, 'NO_AVAILABLE_SERVER')
        line = self.line_for(err, self.host(self.http_port))
        self.assertIn('FAILED', line)
        self.assertIn('503', line)

    # -- diagnostic must never crash, even on an erroring check -----------------

    def test_diagnostic_never_tracebacks(self):
        # --regex against http content currently raises on Python 3 (pre-existing str/bytes issue);
        # diagnostic mode must degrade to a reported per-host failure, not a Python traceback.
        code, out, err = self.run_tool('--diagnostic', '--http', '--regex', 'master',
                                       self.host(self.http_port))
        self.assertNotIn('Traceback', err)
        self.assertIn('FAILED', self.line_for(err, self.host(self.http_port)))
        self.assertEqual(code, 1)
        self.assertEqual(out, 'NO_AVAILABLE_SERVER')


if __name__ == '__main__':
    unittest.main(verbosity=2)
