import pytest
from deprecation import fail_if_not_removed
from yarl import URL

from postgrest.utils import SyncClient, is_http_url, sanitize_param, validate_base_url


@fail_if_not_removed
def test_sync_client():
    client = SyncClient()
    # Verify that aclose method exists and calls close
    assert hasattr(client, "aclose")
    assert callable(client.aclose)
    client.aclose()  # Should not raise any exception


@pytest.mark.parametrize(
    "value, expected",
    [
        ("param,name", '"param,name"'),
        ("param:name", '"param:name"'),
        ("param(name", '"param(name"'),
        ("param)name", '"param)name"'),
        ("param,name", '"param,name"'),
        ("table.column", "table.column"),
        ("table_column", "table_column"),
    ],
)
def test_sanitize_params(value, expected):
    assert sanitize_param(value) == expected


# ---------------------------------------------------------------------------
# is_http_url
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "url",
    [
        "http://example.com",
        "https://example.com",
        "http://localhost:8080/path",
    ],
)
def test_is_http_url_valid(url):
    assert is_http_url(URL(url)) is True


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com",
        "file:///etc/passwd",
        "ws://example.com",
    ],
)
def test_is_http_url_invalid_scheme(url):
    assert is_http_url(URL(url)) is False


# ---------------------------------------------------------------------------
# validate_base_url
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "url",
    [
        "http://example.com",
        "https://example.com",
        "http://localhost:8080",
        "https://example.com/api/v1",
        "http://127.0.0.1:3000",
    ],
)
def test_validate_base_url_valid(url):
    # Should not raise
    validate_base_url(url)


@pytest.mark.parametrize(
    "url, match",
    [
        ("ftp://example.com", r"must start with 'http://' or 'https://'"),
        ("not-a-url", r"must start with 'http://' or 'https://'"),
        ("file:///etc/passwd", r"must start with 'http://' or 'https://'"),
        ("http://", r"must include a hostname"),
        ("", r"must be a non-empty string"),
        (None, r"must be a non-empty string"),
        (123, r"must be a non-empty string"),
    ],
)
def test_validate_base_url_invalid(url, match):
    with pytest.raises(ValueError, match=match):
        validate_base_url(url)
