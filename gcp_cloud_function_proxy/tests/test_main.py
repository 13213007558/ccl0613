#!/usr/bin/env python
#  coding=utf-8

"""
Local unit tests for gcp_cloud_function_proxy.

Run with:
    cd gcp_cloud_function_proxy
    python -m pytest tests/ -v
"""

import json
import os
import sys
from unittest.mock import MagicMock, patch

import pytest

# Ensure the function module is importable
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from main import get_allowed_hosts, main  # noqa: E402


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_request(body):
    """Create a minimal mock Flask request with the given JSON body."""
    req = MagicMock()
    if isinstance(body, (dict, list)):
        req.data = json.dumps(body).encode()
    elif isinstance(body, bytes):
        req.data = body
    elif isinstance(body, str):
        req.data = body.encode()
    else:
        req.data = b''
    return req


def mock_response(status_code=200, reason='OK', text='ok'):
    """Create a fake requests.Response."""
    resp = MagicMock()
    resp.status_code = status_code
    resp.reason = reason
    resp.text = text
    return resp


# ---------------------------------------------------------------------------
# get_allowed_hosts
# ---------------------------------------------------------------------------

class TestGetAllowedHosts:

    def test_empty_when_unset(self, monkeypatch):
        monkeypatch.delenv('ALLOWED_HOSTS', raising=False)
        assert get_allowed_hosts() == set()

    def test_empty_when_blank(self, monkeypatch):
        monkeypatch.setenv('ALLOWED_HOSTS', '   ')
        assert get_allowed_hosts() == set()

    def test_single_host(self, monkeypatch):
        monkeypatch.setenv('ALLOWED_HOSTS', 'ifconfig.co')
        assert get_allowed_hosts() == {'ifconfig.co'}

    def test_multiple_hosts(self, monkeypatch):
        monkeypatch.setenv('ALLOWED_HOSTS', 'ifconfig.co, api.example.com , 10.0.0.1')
        assert get_allowed_hosts() == {'ifconfig.co', 'api.example.com', '10.0.0.1'}

    def test_case_insensitive(self, monkeypatch):
        monkeypatch.setenv('ALLOWED_HOSTS', 'Ifconfig.CO,API.Example.COM')
        assert get_allowed_hosts() == {'ifconfig.co', 'api.example.com'}

    def test_trailing_comma_ignored(self, monkeypatch):
        monkeypatch.setenv('ALLOWED_HOSTS', 'ifconfig.co,')
        assert get_allowed_hosts() == {'ifconfig.co'}


# ---------------------------------------------------------------------------
# main – whitelist rejection
# ---------------------------------------------------------------------------

class TestWhitelistRejection:

    def test_reject_when_allowed_hosts_unset(self, monkeypatch):
        monkeypatch.delenv('ALLOWED_HOSTS', raising=False)
        req = make_request({'url': 'http://ifconfig.co/json'})
        result = main(req)
        assert result[1] == 403
        assert 'ALLOWED_HOSTS' in result[0]

    def test_reject_when_allowed_hosts_empty(self, monkeypatch):
        monkeypatch.setenv('ALLOWED_HOSTS', '')
        req = make_request({'url': 'http://ifconfig.co/json'})
        result = main(req)
        assert result[1] == 403

    def test_reject_host_not_in_whitelist(self, monkeypatch):
        monkeypatch.setenv('ALLOWED_HOSTS', 'api.example.com')
        req = make_request({'url': 'http://evil.com/steal'})
        result = main(req)
        assert result[1] == 403
        assert 'evil.com' in result[0]

    def test_allow_host_in_whitelist(self, monkeypatch):
        monkeypatch.setenv('ALLOWED_HOSTS', 'ifconfig.co')
        req = make_request({'url': 'http://ifconfig.co/json'})
        with patch('main.requests.get', return_value=mock_response()):
            result = main(req)
        # Should NOT be a 403 tuple – it's the plain proxy string
        assert isinstance(result, str)
        assert result.startswith('200 OK')

    def test_case_insensitive_match(self, monkeypatch):
        monkeypatch.setenv('ALLOWED_HOSTS', 'ifconfig.co')
        req = make_request({'url': 'http://IFCONFIG.CO/json'})
        with patch('main.requests.get', return_value=mock_response()):
            result = main(req)
        assert isinstance(result, str)
        assert result.startswith('200 OK')

    def test_scheme_default_http(self, monkeypatch):
        monkeypatch.setenv('ALLOWED_HOSTS', 'ifconfig.co')
        req = make_request({'url': 'ifconfig.co/json'})
        with patch('main.requests.get', return_value=mock_response()) as mock_get:
            result = main(req)
        mock_get.assert_called_once_with('http://ifconfig.co/json', timeout=30)
        assert isinstance(result, str)


# ---------------------------------------------------------------------------
# main – input validation
# ---------------------------------------------------------------------------

class TestInputValidation:

    def test_invalid_json(self, monkeypatch):
        monkeypatch.setenv('ALLOWED_HOSTS', 'ifconfig.co')
        req = make_request(b'not json at all')
        result = main(req)
        assert result[1] == 400
        assert 'Invalid JSON' in result[0]

    def test_missing_url_field(self, monkeypatch):
        monkeypatch.setenv('ALLOWED_HOSTS', 'ifconfig.co')
        req = make_request({'not_url': 'http://ifconfig.co'})
        result = main(req)
        assert result[1] == 400
        assert 'Missing "url"' in result[0]

    def test_empty_url_field(self, monkeypatch):
        monkeypatch.setenv('ALLOWED_HOSTS', 'ifconfig.co')
        req = make_request({'url': ''})
        result = main(req)
        assert result[1] == 400

    def test_unparseable_host(self, monkeypatch):
        monkeypatch.setenv('ALLOWED_HOSTS', 'ifconfig.co')
        req = make_request({'url': 'http://'})
        result = main(req)
        assert result[1] == 400
        assert 'Could not parse host' in result[0]


# ---------------------------------------------------------------------------
# main – proxy behaviour
# ---------------------------------------------------------------------------

class TestProxyBehaviour:

    def test_successful_proxy_response(self, monkeypatch):
        monkeypatch.setenv('ALLOWED_HOSTS', 'ifconfig.co')
        req = make_request({'url': 'http://ifconfig.co/json'})
        fake_resp = mock_response(200, 'OK', '{"ip":"1.2.3.4"}')
        with patch('main.requests.get', return_value=fake_resp):
            result = main(req)
        assert isinstance(result, str)
        assert result == '200 OK\n\n{"ip":"1.2.3.4"}'

    def test_upstream_error_status(self, monkeypatch):
        monkeypatch.setenv('ALLOWED_HOSTS', 'ifconfig.co')
        req = make_request({'url': 'http://ifconfig.co/missing'})
        fake_resp = mock_response(404, 'Not Found', 'page not found')
        with patch('main.requests.get', return_value=fake_resp):
            result = main(req)
        assert isinstance(result, str)
        assert result == '404 Not Found\n\npage not found'

    def test_network_error_returns_502(self, monkeypatch):
        import requests as req_lib
        monkeypatch.setenv('ALLOWED_HOSTS', 'ifconfig.co')
        req = make_request({'url': 'http://ifconfig.co/json'})
        with patch('main.requests.get', side_effect=req_lib.ConnectionError('refused')):
            result = main(req)
        assert result[1] == 502
        assert 'refused' in result[0]

    def test_timeout_set(self, monkeypatch):
        """Ensure we pass a timeout to avoid hanging forever."""
        monkeypatch.setenv('ALLOWED_HOSTS', 'ifconfig.co')
        req = make_request({'url': 'http://ifconfig.co/json'})
        with patch('main.requests.get', return_value=mock_response()) as mock_get:
            main(req)
        _, kwargs = mock_get.call_args
        assert kwargs.get('timeout') == 30
