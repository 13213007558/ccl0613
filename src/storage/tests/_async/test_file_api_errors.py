import json
from unittest.mock import AsyncMock, Mock

import pytest
from httpx import AsyncClient, Headers, HTTPStatusError, Response
from storage3._async.file_api import AsyncBucketProxy
from storage3.exceptions import StorageApiError
from yarl import URL


@pytest.fixture
def mock_client() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def file_api(mock_client: AsyncClient) -> AsyncBucketProxy:
    return AsyncBucketProxy(
        id="test-bucket",
        _base_url=URL("http://localhost:54321/storage/v1/"),
        _headers=Headers(),
        _client=mock_client,
    )


async def test_file_api_json_error_response(file_api, mock_client) -> None:
    """Normal JSON error responses are parsed as before."""
    error_response = Mock(spec=Response)
    error_response.json.return_value = {
        "message": "Object not found",
        "error": "Not Found",
        "statusCode": 404,
    }

    exc = HTTPStatusError("HTTP Error", request=Mock(), response=error_response)
    mock_client.request.side_effect = exc

    with pytest.raises(StorageApiError) as exc_info:
        await file_api._request("GET", ["object", "test-bucket", "file.txt"])

    assert exc_info.value.message == "Object not found"
    assert exc_info.value.code == "Not Found"
    assert exc_info.value.status == 404


async def test_file_api_html_error_response(file_api, mock_client) -> None:
    """When a proxy returns HTML, StorageApiError wraps it clearly."""
    error_response = Mock(spec=Response)
    error_response.json.side_effect = json.JSONDecodeError("msg", "doc", 0)
    error_response.text = "<html><body>502 Bad Gateway</body></html>"
    error_response.status_code = 502

    exc = HTTPStatusError("HTTP Error", request=Mock(), response=error_response)
    mock_client.request.side_effect = exc

    with pytest.raises(StorageApiError) as exc_info:
        await file_api._request("GET", ["object", "test-bucket", "file.txt"])

    assert "Unable to parse error message" in exc_info.value.message
    assert "502 Bad Gateway" in exc_info.value.message
    assert exc_info.value.code == "InternalError"
    assert exc_info.value.status == 502


async def test_file_api_plain_text_error_response(file_api, mock_client) -> None:
    """When a proxy returns plain text, StorageApiError wraps it clearly."""
    error_response = Mock(spec=Response)
    error_response.json.side_effect = json.JSONDecodeError("msg", "doc", 0)
    error_response.text = "Service Unavailable"
    error_response.status_code = 503

    exc = HTTPStatusError("HTTP Error", request=Mock(), response=error_response)
    mock_client.request.side_effect = exc

    with pytest.raises(StorageApiError) as exc_info:
        await file_api._request("GET", ["object", "test-bucket", "file.txt"])

    assert "Unable to parse error message" in exc_info.value.message
    assert "Service Unavailable" in exc_info.value.message
    assert exc_info.value.code == "InternalError"
    assert exc_info.value.status == 503


async def test_file_api_empty_response_body(file_api, mock_client) -> None:
    """Empty response bodies are handled gracefully."""
    error_response = Mock(spec=Response)
    error_response.json.side_effect = json.JSONDecodeError("msg", "doc", 0)
    error_response.text = ""
    error_response.status_code = 500

    exc = HTTPStatusError("HTTP Error", request=Mock(), response=error_response)
    mock_client.request.side_effect = exc

    with pytest.raises(StorageApiError) as exc_info:
        await file_api._request("GET", ["object", "test-bucket", "file.txt"])

    assert "Unable to parse error message" in exc_info.value.message
    assert exc_info.value.code == "InternalError"
    assert exc_info.value.status == 500


async def test_file_api_json_missing_keys(file_api, mock_client) -> None:
    """Valid JSON with missing expected keys is handled gracefully."""
    error_response = Mock(spec=Response)
    error_response.json.return_value = {"detail": "some proxy error"}
    error_response.text = '{"detail": "some proxy error"}'
    error_response.status_code = 400

    exc = HTTPStatusError("HTTP Error", request=Mock(), response=error_response)
    mock_client.request.side_effect = exc

    with pytest.raises(StorageApiError) as exc_info:
        await file_api._request("GET", ["object", "test-bucket", "file.txt"])

    assert "Unable to parse error message" in exc_info.value.message
    assert exc_info.value.code == "InternalError"
    assert exc_info.value.status == 400
