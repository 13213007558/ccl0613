"""Tests for the internal mkdocstrings _download module."""

from __future__ import annotations

import gzip
import logging
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest

from mkdocstrings._internal import download

if TYPE_CHECKING:
    from collections.abc import Mapping


# ---------------------------------------------------------------------------
# _sanitize_url
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("url", "expected"),
    [
        # No credentials — returned as-is.
        ("http://host/path", "http://host/path"),
        ("https://host:443/path?q=1", "https://host:443/path?q=1"),
        # Bearer token.
        ("http://token@host/path", "http://***@host/path"),
        ("https://my-secret-token@private.example.com/objects.inv", "https://***@private.example.com/objects.inv"),
        # Basic auth (user:password).
        ("http://user:pass@host/path", "http://***@host/path"),
        ("https://admin:s3cret@private.example.com/inv", "https://***@private.example.com/inv"),
        # Environment variable placeholders (unexpanded).
        ("http://${TOKEN}@host/path", "http://***@host/path"),
        ("http://${USER}:${PASSWORD}@host/path", "http://***@host/path"),
        ("http://user:${PASSWORD}@host/path", "http://***@host/path"),
        # Port preserved.
        ("http://token@host:8080/path", "http://***@host:8080/path"),
        ("http://user:pass@host:9000/path", "http://***@host:9000/path"),
        # Path, query and fragment preserved.
        ("http://token@host/a/b?q=1#frag", "http://***@host/a/b?q=1#frag"),
        # Complex credentials with env-var prefixes/suffixes.
        ("http://prefix_${USER}_suffix:prefix_${PASSWORD}_suffix@host/path", "http://***@host/path"),
        # Edge: @ in query string but no credentials.
        ("http://host/path?email=user@domain.com", "http://host/path?email=user@domain.com"),
        # Edge: empty string.
        ("", ""),
    ],
)
def test_sanitize_url(url: str, expected: str) -> None:
    """Test that _sanitize_url masks credentials while preserving host/path."""
    assert download._sanitize_url(url) == expected


def test_sanitize_url_does_not_leak_expanded_env_value() -> None:
    """Ensure that even after env vars are expanded, the sanitised URL contains no secret."""
    url = "http://real_user:real_secret_password@private.example.com/objects.inv"
    sanitised = download._sanitize_url(url)
    assert "real_user" not in sanitised
    assert "real_secret_password" not in sanitised
    assert "private.example.com" in sanitised
    assert "objects.inv" in sanitised


# ---------------------------------------------------------------------------
# _expand_env_vars
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("credential", "expected", "env"),
    [
        ("USER", "USER", {"USER": "testuser"}),
        ("$USER", "$USER", {"USER": "testuser"}),
        ("${USER", "${USER", {"USER": "testuser"}),
        ("$USER}", "$USER}", {"USER": "testuser"}),
        ("${TOKEN}", "testtoken", {"TOKEN": "testtoken"}),
        ("${USER}:${PASSWORD}", "${USER}:testpass", {"PASSWORD": "testpass"}),
        ("${USER}:${PASSWORD}", "testuser:testpass", {"USER": "testuser", "PASSWORD": "testpass"}),
        (
            "user_prefix_${USER}_user_$uffix:pwd_prefix_${PASSWORD}_pwd_${uffix",
            "user_prefix_testuser_user_$uffix:pwd_prefix_testpass_pwd_${uffix",
            {"USER": "testuser", "PASSWORD": "testpass"},
        ),
    ],
)
def test_expand_env_vars(credential: str, expected: str, env: Mapping[str, str]) -> None:
    """Test expanding environment variables."""
    assert download._expand_env_vars(credential, url="https://test.example.com", env=env) == expected


def test_expand_env_vars_with_missing_env_var(caplog: pytest.LogCaptureFixture) -> None:
    """Test expanding environment variables with a missing environment variable."""
    caplog.set_level(logging.WARNING, logger="mkdocs.plugins.mkdocstrings")

    credential = "${USER}"
    env: dict[str, str] = {}
    assert download._expand_env_vars(credential, url="https://test.example.com", env=env) == "${USER}"

    output = caplog.records[0].getMessage()
    assert "'USER' is not set" in output


def test_expand_env_vars_warning_does_not_leak_credentials(caplog: pytest.LogCaptureFixture) -> None:
    """Ensure the warning for a missing env var does not contain the raw credential URL."""
    caplog.set_level(logging.WARNING, logger="mkdocs.plugins.mkdocstrings")

    credential = "${MISSING_VAR}"
    # The URL itself contains a real secret that must not appear in the log.
    raw_url = "https://secret_token@private.example.com/objects.inv"
    download._expand_env_vars(credential, url=raw_url, env={})

    assert len(caplog.records) == 1
    message = caplog.records[0].getMessage()
    assert "secret_token" not in message
    assert "private.example.com" in message
    assert "***@" in message


# ---------------------------------------------------------------------------
# _extract_auth_from_url
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("url", "expected_url"),
    [
        ("http://host/path", "http://host/path"),
        ("http://token@host/path", "http://host/path"),
        ("http://${token}@host/path", "http://host/path"),
        ("http://username:password@host/path", "http://host/path"),
        ("http://username:${PASSWORD}@host/path", "http://host/path"),
        ("http://${USERNAME}:${PASSWORD}@host/path", "http://host/path"),
        ("http://prefix${USERNAME}suffix:prefix${PASSWORD}suffix@host/path", "http://host/path"),
    ],
)
def test_extract_auth_from_url(monkeypatch: pytest.MonkeyPatch, url: str, expected_url: str) -> None:
    """Test extracting the auth part from the URL."""
    monkeypatch.setattr(download, "_create_auth_header", lambda *args, **kwargs: {})
    result_url, _result_auth_header = download._extract_auth_from_url(url)
    assert result_url == expected_url


def test_extract_auth_from_url_integration_bearer() -> None:
    """Integration: bearer token URL is cleaned and produces correct auth header."""
    result_url, auth_header = download._extract_auth_from_url("https://my-token@private.example.com/objects.inv")
    assert result_url == "https://private.example.com/objects.inv"
    assert auth_header == {"Authorization": "Bearer my-token"}


def test_extract_auth_from_url_integration_basic() -> None:
    """Integration: basic-auth URL is cleaned and produces correct auth header."""
    result_url, auth_header = download._extract_auth_from_url("https://admin:s3cret@private.example.com/inv")
    assert result_url == "https://private.example.com/inv"
    assert auth_header == {"Authorization": "Basic YWRtaW46czNjcmV0"}


def test_extract_auth_from_url_integration_env_vars() -> None:
    """Integration: env vars are expanded and the URL is cleaned."""
    env = {"USER": "alice", "PASS": "wonderland"}
    with patch.dict("os.environ", env, clear=False):
        result_url, auth_header = download._extract_auth_from_url(
            "https://${USER}:${PASS}@private.example.com/objects.inv",
        )
    assert result_url == "https://private.example.com/objects.inv"
    # base64("alice:wonderland") = YWxpY2U6d29uZGVybGFuZA==
    assert auth_header == {"Authorization": "Basic YWxpY2U6d29uZGVybGFuZA=="}


def test_extract_auth_from_url_no_credentials() -> None:
    """URL without credentials is returned unchanged with an empty auth header."""
    result_url, auth_header = download._extract_auth_from_url("https://docs.example.com/objects.inv")
    assert result_url == "https://docs.example.com/objects.inv"
    assert auth_header == {}


def test_extract_auth_from_url_passes_sanitized_url_to_create_auth_header(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify that _create_auth_header receives a sanitised URL (no raw secrets in debug logs)."""
    caplog.set_level(logging.DEBUG, logger="mkdocs.plugins.mkdocstrings")

    download._extract_auth_from_url("https://super-secret-token@private.example.com/objects.inv")

    messages = [rec.getMessage() for rec in caplog.records]
    for msg in messages:
        assert "super-secret-token" not in msg
    # The sanitised URL should appear instead.
    assert any("private.example.com" in msg for msg in messages)


# ---------------------------------------------------------------------------
# _create_auth_header
# ---------------------------------------------------------------------------
def test_create_auth_header_basic_auth() -> None:
    """Test creating the Authorization header for basic authentication."""
    auth_header = download._create_auth_header(credential="testuser:testpass", url="https://test.example.com")
    assert auth_header == {"Authorization": "Basic dGVzdHVzZXI6dGVzdHBhc3M="}


def test_create_auth_header_bearer_auth() -> None:
    """Test creating the Authorization header for bearer token authentication."""
    auth_header = download._create_auth_header(credential="token123", url="https://test.example.com")
    assert auth_header == {"Authorization": "Bearer token123"}


# ---------------------------------------------------------------------------
# _ENV_VAR_PATTERN
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("var", "match"),
    [
        ("${var}", "var"),
        ("${VAR}", "VAR"),
        ("${_}", "_"),
        ("${_VAR}", "_VAR"),
        ("${VAR123}", "VAR123"),
        ("${VAR123_}", "VAR123_"),
        ("VAR", None),
        ("$1VAR", None),
        ("${1VAR}", None),
        ("${}", None),
        ("${ }", None),
    ],
)
def test_env_var_pattern(var: str, match: str | None) -> None:
    """Test the environment variable regex pattern."""
    _match = download._ENV_VAR_PATTERN.match(var)
    if _match is None:
        assert match is _match
    else:
        assert _match.group(1) == match


# ---------------------------------------------------------------------------
# _download_url_with_gz  (end-to-end with a local HTTP server)
# ---------------------------------------------------------------------------
class _InventoryHandler(BaseHTTPRequestHandler):
    """Minimal HTTP handler that serves plain and gzip responses."""

    payload = b"inventory-payload-bytes"

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/plain":
            body = self.payload
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/gzipped":
            body = gzip.compress(self.payload)
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/auth-check":
            # Echo back the Authorization header so tests can verify it was sent.
            auth = self.headers.get("Authorization", "")
            body = auth.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, *_args: object) -> None:  # noqa: ARG002
        """Suppress request logging during tests."""


@pytest.fixture()
def http_server():
    """Start a local HTTP server on a random port and yield its base URL."""
    server = HTTPServer(("127.0.0.1", 0), _InventoryHandler)
    port = server.server_address[1]
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}"
    server.shutdown()


def test_download_url_with_gz_plain(http_server: str) -> None:
    """Plain (non-gzipped) download returns the raw payload."""
    result = download._download_url_with_gz(f"{http_server}/plain")
    assert result == _InventoryHandler.payload


def test_download_url_with_gz_gzip(http_server: str) -> None:
    """Gzip-encoded download transparently decompresses the payload."""
    result = download._download_url_with_gz(f"{http_server}/gzipped")
    assert result == _InventoryHandler.payload


def test_download_url_with_gz_sends_bearer_token(http_server: str) -> None:
    """A token-bearing URL sends the correct Bearer Authorization header."""
    result = download._download_url_with_gz(f"{http_server.replace('http://', 'http://my-token@')}/auth-check")
    # The handler echoes the Authorization header value.
    assert result == b"Bearer my-token"


def test_download_url_with_gz_sends_basic_auth(http_server: str) -> None:
    """A user:password URL sends the correct Basic Authorization header."""
    result = download._download_url_with_gz(f"{http_server.replace('http://', 'http://testuser:testpass@')}/auth-check")
    assert result == b"Basic dGVzdHVzZXI6dGVzdHBhc3M="
