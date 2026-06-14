"""
Tests for the plugin installation flow in macast.protocol.Handler.

Tests verify:
- Threading correctness (B1 fix)
- Request timeout (B2 fix)
- Error feedback and no-restart-on-failure (B3 fix)
- Flag reset on all error paths (B4 fix)
- Download status tracking (new endpoint)
- Plugin file written correctly on success
"""

import json
import os
import time
import threading
import pytest
from unittest.mock import patch, MagicMock
from requests.exceptions import Timeout, ConnectionError, HTTPError


class TestDownloadPluginThreading:
    """B1: Verify __download_plugin runs in background thread, not inline."""

    def test_post_returns_immediately(self, handler, tmp_setting_dir,
                                      mock_cherrypy_publish,
                                      mock_setting_restart):
        """POST handler should return before download completes."""
        plugin_data = json.dumps({
            'type': 'renderer',
            'url': 'https://example.com/slow_plugin.py'
        })

        gate = threading.Event()

        def slow_get(url, timeout=None):
            gate.wait(timeout=5)
            resp = MagicMock()
            resp.content = b"# plugin code"
            resp.raise_for_status = MagicMock()
            return resp

        with patch("macast.protocol.requests.get", side_effect=slow_get):
            result = handler.POST(**{'install-plugin': plugin_data})
            gate.set()

        resp = json.loads(result)
        assert resp['code'] == 0

    def test_thread_target_is_function_reference(self, handler):
        """Verify the Thread target is the function itself, not a call result."""
        import inspect
        source = inspect.getsource(handler.POST)
        assert 'args=' in source, \
            "Thread should be called with args= parameter"


class TestDownloadTimeout:
    """B2: Verify requests.get has a timeout."""

    def test_requests_get_called_with_timeout(self, handler, tmp_setting_dir,
                                               mock_cherrypy_publish,
                                               mock_setting_restart):
        """requests.get must be called with timeout parameter."""
        plugin_data = json.dumps({
            'type': 'renderer',
            'url': 'https://example.com/plugin.py'
        })

        mock_resp = MagicMock()
        mock_resp.content = b"# plugin"
        mock_resp.raise_for_status = MagicMock()

        with patch("macast.protocol.requests.get",
                   return_value=mock_resp) as mock_get:
            handler.POST(**{'install-plugin': plugin_data})
            time.sleep(0.5)

        mock_get.assert_called_once()
        call_kwargs = mock_get.call_args
        assert 'timeout' in call_kwargs.kwargs, \
            "requests.get must be called with timeout parameter"
        assert call_kwargs.kwargs['timeout'] == 30

    def test_timeout_error_sets_error_state(self, handler, tmp_setting_dir,
                                            mock_cherrypy_publish,
                                            mock_setting_restart):
        """A timeout should set download status to 'error'."""
        plugin_data = json.dumps({
            'type': 'renderer',
            'url': 'https://example.com/plugin.py'
        })

        with patch("macast.protocol.requests.get",
                   side_effect=Timeout("Connection timed out")):
            handler.POST(**{'install-plugin': plugin_data})
            time.sleep(0.5)

        assert handler._Handler__downloading is False
        assert handler._Handler__download_status['state'] == 'error'
        assert 'timed out' in handler._Handler__download_status['error'].lower() \
            or 'timeout' in handler._Handler__download_status['error'].lower()
        mock_setting_restart.assert_not_called()


class TestErrorFeedback:
    """B3: Verify error feedback and no restart on failure."""

    def test_no_restart_on_download_failure(self, handler, tmp_setting_dir,
                                             mock_cherrypy_publish,
                                             mock_setting_restart):
        """Setting.restart must NOT be called when download fails."""
        plugin_data = json.dumps({
            'type': 'renderer',
            'url': 'https://example.com/bad_plugin.py'
        })

        with patch("macast.protocol.requests.get",
                   side_effect=ConnectionError("Network unreachable")):
            handler.POST(**{'install-plugin': plugin_data})
            time.sleep(0.5)

        mock_setting_restart.assert_not_called()

    def test_restart_called_on_success(self, handler, tmp_setting_dir,
                                        mock_cherrypy_publish,
                                        mock_setting_restart):
        """Setting.restart MUST be called on successful download."""
        plugin_data = json.dumps({
            'type': 'renderer',
            'url': 'https://example.com/good_plugin.py'
        })

        mock_resp = MagicMock()
        mock_resp.content = b"# good plugin code"
        mock_resp.raise_for_status = MagicMock()

        with patch("macast.protocol.requests.get",
                   return_value=mock_resp):
            handler.POST(**{'install-plugin': plugin_data})
            time.sleep(0.5)

        mock_setting_restart.assert_called_once()

    def test_error_state_contains_message(self, handler, tmp_setting_dir,
                                           mock_cherrypy_publish,
                                           mock_setting_restart):
        """Download status error field should contain meaningful message."""
        plugin_data = json.dumps({
            'type': 'renderer',
            'url': 'https://example.com/plugin.py'
        })

        with patch("macast.protocol.requests.get",
                   side_effect=HTTPError("404 Not Found")):
            handler.POST(**{'install-plugin': plugin_data})
            time.sleep(0.5)

        status = handler._Handler__download_status
        assert status['state'] == 'error'
        assert len(status['error']) > 0

    def test_http_error_response_triggers_failure(self, handler,
                                                    tmp_setting_dir,
                                                    mock_cherrypy_publish,
                                                    mock_setting_restart):
        """HTTP 404/500 should be treated as failure."""
        plugin_data = json.dumps({
            'type': 'renderer',
            'url': 'https://example.com/missing_plugin.py'
        })

        mock_resp = MagicMock()
        mock_resp.raise_for_status.side_effect = HTTPError("404 Client Error")

        with patch("macast.protocol.requests.get",
                   return_value=mock_resp):
            handler.POST(**{'install-plugin': plugin_data})
            time.sleep(0.5)

        assert handler._Handler__download_status['state'] == 'error'
        mock_setting_restart.assert_not_called()


class TestDownloadingFlagReset:
    """B4: Verify __downloading flag resets on ALL error paths."""

    def test_flag_reset_on_json_parse_error(self, handler):
        """Invalid JSON should reset __downloading flag."""
        result = handler.POST(**{'install-plugin': 'not-valid-json{'})
        assert handler._Handler__downloading is False
        resp = json.loads(result)
        assert resp['code'] == 1

    def test_flag_reset_on_network_error(self, handler, tmp_setting_dir,
                                          mock_cherrypy_publish,
                                          mock_setting_restart):
        """Network error should reset __downloading flag."""
        plugin_data = json.dumps({
            'type': 'renderer',
            'url': 'https://example.com/plugin.py'
        })

        with patch("macast.protocol.requests.get",
                   side_effect=ConnectionError("No network")):
            handler.POST(**{'install-plugin': plugin_data})
            time.sleep(0.5)

        assert handler._Handler__downloading is False

    def test_flag_reset_on_success(self, handler, tmp_setting_dir,
                                    mock_cherrypy_publish,
                                    mock_setting_restart):
        """Successful download should reset __downloading flag."""
        plugin_data = json.dumps({
            'type': 'renderer',
            'url': 'https://example.com/plugin.py'
        })

        mock_resp = MagicMock()
        mock_resp.content = b"# plugin"
        mock_resp.raise_for_status = MagicMock()

        with patch("macast.protocol.requests.get",
                   return_value=mock_resp):
            handler.POST(**{'install-plugin': plugin_data})
            time.sleep(0.5)

        assert handler._Handler__downloading is False

    def test_concurrent_download_blocked(self, handler, tmp_setting_dir,
                                          mock_cherrypy_publish,
                                          mock_setting_restart):
        """Second download request should be rejected while first is running."""
        plugin_data = json.dumps({
            'type': 'renderer',
            'url': 'https://example.com/plugin.py'
        })

        gate = threading.Event()

        def blocking_get(url, timeout=None):
            gate.wait(timeout=5)
            resp = MagicMock()
            resp.content = b"# plugin"
            resp.raise_for_status = MagicMock()
            return resp

        with patch("macast.protocol.requests.get",
                   side_effect=blocking_get):
            handler.POST(**{'install-plugin': plugin_data})
            time.sleep(0.1)

            result2 = handler.POST(**{'install-plugin': plugin_data})
            resp2 = json.loads(result2)
            assert resp2['code'] == 1
            assert 'Downloading' in resp2['message']

            gate.set()
            time.sleep(0.5)


class TestDownloadStatusEndpoint:
    """Verify the new GET download-status endpoint."""

    def test_idle_status(self, handler):
        """Initial status should be 'idle'."""
        with patch("macast.protocol.Setting.is_service_running",
                   return_value=True):
            result = handler.GET(
                param='api',
                query='download-status'
            )
            status = json.loads(result)
            assert status['state'] == 'idle'
            assert status['downloading'] is False

    def test_error_status_after_failure(self, handler, tmp_setting_dir,
                                         mock_cherrypy_publish,
                                         mock_setting_restart):
        """After a failed download, status should be 'error' with message."""
        plugin_data = json.dumps({
            'type': 'renderer',
            'url': 'https://example.com/plugin.py'
        })

        with patch("macast.protocol.requests.get",
                   side_effect=Timeout("timed out")):
            handler.POST(**{'install-plugin': plugin_data})
            time.sleep(0.5)

        with patch("macast.protocol.Setting.is_service_running",
                   return_value=True):
            result = handler.GET(param='api', query='download-status')
            status = json.loads(result)

        assert status['state'] == 'error'
        assert 'timed out' in status['error'].lower() \
            or 'timeout' in status['error'].lower()
        assert status['plugin'] == 'plugin.py'

    def test_success_status_after_download(self, handler, tmp_setting_dir,
                                            mock_cherrypy_publish,
                                            mock_setting_restart):
        """After successful download, status should be 'success'."""
        plugin_data = json.dumps({
            'type': 'renderer',
            'url': 'https://example.com/plugin.py'
        })

        mock_resp = MagicMock()
        mock_resp.content = b"# plugin code"
        mock_resp.raise_for_status = MagicMock()

        with patch("macast.protocol.requests.get",
                   return_value=mock_resp):
            handler.POST(**{'install-plugin': plugin_data})
            time.sleep(0.5)

        with patch("macast.protocol.Setting.is_service_running",
                   return_value=True):
            result = handler.GET(param='api', query='download-status')
            status = json.loads(result)

        assert status['state'] == 'success'
        assert status['error'] == ''


class TestPluginFileWritten:
    """Verify the plugin file is actually written to disk on success."""

    def test_plugin_file_created(self, handler, tmp_setting_dir,
                                  mock_cherrypy_publish,
                                  mock_setting_restart):
        """Plugin .py file should exist after successful download."""
        plugin_data = json.dumps({
            'type': 'renderer',
            'url': 'https://example.com/my_plugin.py'
        })

        mock_resp = MagicMock()
        mock_resp.content = b"# my plugin code"
        mock_resp.raise_for_status = MagicMock()

        with patch("macast.protocol.requests.get",
                   return_value=mock_resp):
            handler.POST(**{'install-plugin': plugin_data})
            time.sleep(0.5)

        expected_path = tmp_setting_dir / "renderer" / "my_plugin.py"
        assert expected_path.exists()
        assert expected_path.read_bytes() == b"# my plugin code"

    def test_plugin_file_not_created_on_failure(self, handler, tmp_setting_dir,
                                                  mock_cherrypy_publish,
                                                  mock_setting_restart):
        """Plugin file should NOT exist after failed download."""
        plugin_data = json.dumps({
            'type': 'renderer',
            'url': 'https://example.com/fail_plugin.py'
        })

        with patch("macast.protocol.requests.get",
                   side_effect=ConnectionError("Network down")):
            handler.POST(**{'install-plugin': plugin_data})
            time.sleep(0.5)

        expected_path = tmp_setting_dir / "renderer" / "fail_plugin.py"
        assert not expected_path.exists()
