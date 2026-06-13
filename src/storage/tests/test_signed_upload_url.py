"""Regression tests for ``create_signed_upload_url`` URL construction.

These tests verify that signed upload URLs are correctly assembled when the
object path contains characters that are easily mishandled (leading slashes,
spaces, non-ASCII, URL-special characters).

Both the synchronous and asynchronous implementations are exercised.
"""

from __future__ import annotations

import urllib.parse
from unittest.mock import AsyncMock, Mock

import pytest
from httpx import AsyncClient as HttpxAsyncClient
from httpx import Client as HttpxClient
from httpx import Headers
from yarl import URL

from storage3._async.file_api import AsyncBucketProxy
from storage3._sync.file_api import SyncBucketProxy


BASE_URL = "https://project.supabase.co/storage/v1/"
BUCKET_ID = "test-bucket"
MOCK_TOKEN = "abc123token"


def _encode_url_path(path: str) -> str:
    """Percent-encode each segment of *path* as a real HTTP server would."""
    return "/".join(urllib.parse.quote(seg, safe="") for seg in path.split("/"))


def _mock_response(url_path: str) -> Mock:
    """Create a mock HTTP response that returns a signed-upload URL payload.

    The path portion is percent-encoded to mirror what the Supabase Storage
    API actually returns.
    """
    encoded_path = _encode_url_path(url_path)
    response = Mock()
    response.json.return_value = {
        "url": f"/object/upload/sign/{BUCKET_ID}/{encoded_path}?token={MOCK_TOKEN}",
    }
    response.raise_for_status = Mock()
    return response


def _make_sync_proxy() -> SyncBucketProxy:
    return SyncBucketProxy(
        id=BUCKET_ID,
        _base_url=URL(BASE_URL),
        _headers=Headers({"Authorization": "Bearer test"}),
        _client=HttpxClient(),
    )


def _make_async_proxy() -> AsyncBucketProxy:
    return AsyncBucketProxy(
        id=BUCKET_ID,
        _base_url=URL(BASE_URL),
        _headers=Headers({"Authorization": "Bearer test"}),
        _client=HttpxAsyncClient(),
    )


# ---------------------------------------------------------------------------
# Sync tests
# ---------------------------------------------------------------------------

class TestSyncCreateSignedUploadUrl:
    """Verify the sync ``create_signed_upload_url`` produces correct URLs."""

    @pytest.mark.parametrize(
        "path, expected_path_segment",
        [
            ("foobar.txt", "foobar.txt"),
            ("folder/nested.jpg", "folder/nested.jpg"),
            ("/leading/slash.png", "leading/slash.png"),
            ("///multi/leading.png", "multi/leading.png"),
            ("folder//double.png", "folder/double.png"),
            ("my file.txt", "my file.txt"),
            ("my folder/my file.txt", "my folder/my file.txt"),
            ("日本語ファイル.txt", "日本語ファイル.txt"),
            ("文件夹/文件.txt", "文件夹/文件.txt"),
            ("file#hash.txt", "file#hash.txt"),
            ("file?query.txt", "file?query.txt"),
            ("file@2x.txt", "file@2x.txt"),
        ],
    )
    def test_url_and_fields(self, path: str, expected_path_segment: str) -> None:
        proxy = _make_sync_proxy()
        mock_resp = _mock_response(expected_path_segment)

        with pytest.MonkeyPatch().context() as m:
            m.setattr(proxy._client, "request", Mock(return_value=mock_resp))
            result = proxy.create_signed_upload_url(path)

        # Response fields
        assert result["path"] == path
        assert result["token"] == MOCK_TOKEN

        # URL should be properly rooted at the base URL
        assert result["signed_url"].startswith(BASE_URL)
        assert "object/upload/sign" in result["signed_url"]
        assert f"token={MOCK_TOKEN}" in result["signed_url"]

        # Both camelCase and snake_case keys should match
        assert result["signed_url"] == result["signedUrl"]

        # No double slashes in path (other than the https:// scheme)
        url_path = result["signed_url"].replace(BASE_URL, "")
        assert "//" not in url_path.split("?")[0]


# ---------------------------------------------------------------------------
# Async tests
# ---------------------------------------------------------------------------

class TestAsyncCreateSignedUploadUrl:
    """Verify the async ``create_signed_upload_url`` produces correct URLs."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "path, expected_path_segment",
        [
            ("foobar.txt", "foobar.txt"),
            ("folder/nested.jpg", "folder/nested.jpg"),
            ("/leading/slash.png", "leading/slash.png"),
            ("///multi/leading.png", "multi/leading.png"),
            ("folder//double.png", "folder/double.png"),
            ("my file.txt", "my file.txt"),
            ("my folder/my file.txt", "my folder/my file.txt"),
            ("日本語ファイル.txt", "日本語ファイル.txt"),
            ("文件夹/文件.txt", "文件夹/文件.txt"),
            ("file#hash.txt", "file#hash.txt"),
            ("file?query.txt", "file?query.txt"),
            ("file@2x.txt", "file@2x.txt"),
        ],
    )
    async def test_url_and_fields(self, path: str, expected_path_segment: str) -> None:
        proxy = _make_async_proxy()
        mock_resp = _mock_response(expected_path_segment)

        with pytest.MonkeyPatch().context() as m:
            m.setattr(proxy._client, "request", AsyncMock(return_value=mock_resp))
            result = await proxy.create_signed_upload_url(path)

        assert result["path"] == path
        assert result["token"] == MOCK_TOKEN
        assert result["signed_url"].startswith(BASE_URL)
        assert "object/upload/sign" in result["signed_url"]
        assert f"token={MOCK_TOKEN}" in result["signed_url"]
        assert result["signed_url"] == result["signedUrl"]

        url_path = result["signed_url"].replace(BASE_URL, "")
        assert "//" not in url_path.split("?")[0]
