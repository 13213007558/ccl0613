# SPDX-FileCopyrightText: Copyright (c) 2023-2026, Kr8s Developers (See LICENSE for list)
# SPDX-License-Identifier: BSD 3-Clause License
"""Regression tests for watch bookmark, timeoutSeconds, and 410 Gone recovery.

These tests exercise the ``async_watch`` / ``watch`` logic without a real
Kubernetes cluster by replacing the HTTP streaming layer with deterministic
mock generators.
"""
import contextlib
import json
import sys
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from kr8s._api import Api as _AsyncApi
from kr8s._objects import APIObject


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_event(event_type: str, name: str, resource_version: str) -> str:
    """Build a JSON-encoded watch event line."""
    return json.dumps(
        {
            "type": event_type,
            "object": {
                "apiVersion": "v1",
                "kind": "Pod",
                "metadata": {
                    "name": name,
                    "namespace": "default",
                    "resourceVersion": resource_version,
                    "uid": "test-uid",
                },
            },
        }
    )


def _make_bookmark(resource_version: str) -> str:
    """Build a JSON-encoded BOOKMARK event line."""
    return json.dumps(
        {
            "type": "BOOKMARK",
            "object": {
                "apiVersion": "v1",
                "kind": "Pod",
                "metadata": {
                    "resourceVersion": resource_version,
                },
            },
        }
    )


def _make_410(code=410) -> str:
    """Build a JSON-encoded 410 Gone Status event line."""
    return json.dumps(
        {
            "type": "ERROR",
            "object": {
                "kind": "Status",
                "apiVersion": "v1",
                "metadata": {},
                "status": "Failure",
                "reason": "Gone",
                "message": "too old resource version",
                "code": code,
            },
        }
    )


class _FakeResponse:
    """Mimics an ``httpx.Response`` with ``aiter_lines``."""

    def __init__(self, lines: list[str]):
        self._lines = lines

    async def aiter_lines(self) -> AsyncGenerator[str]:
        for line in self._lines:
            yield line


class _FakeCtx:
    """Mimics the async-context-manager returned by ``async_get_kind``.

    Each time it is entered it returns ``(obj_cls, response)``.  The
    *responses* list is consumed one per entry so we can simulate multiple
    watch restarts.
    """

    def __init__(self, responses: list[_FakeResponse]):
        self._responses = list(responses)
        # Use a generic APIObject subclass so we don't need to register "Pod".
        from kr8s.asyncio.objects import Pod
        self.obj_cls = Pod

    async def __aenter__(self):
        resp = self._responses.pop(0)
        return (self.obj_cls, resp)

    async def __aexit__(self, *exc):
        return False


def _patch_get_kind(api, responses: list[_FakeResponse]):
    """Patch ``async_get_kind`` on *api* to return scripted responses.

    Returns a ``MagicMock`` whose ``call_args_list`` records every invocation
    so tests can assert on the query parameters passed to the API.
    """
    ctx = _FakeCtx(responses)
    mock = MagicMock(side_effect=lambda *a, **kw: _passthrough_cm(ctx, kw))
    api.async_get_kind = mock
    return mock


@contextlib.asynccontextmanager
async def _passthrough_cm(ctx, captured_kwargs):
    """Bridge: call the real ``_FakeCtx`` but also capture kwargs."""
    captured_kwargs["_captured"] = captured_kwargs  # keep ref alive
    async with ctx as result:
        yield result


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
async def api():
    """Create an async ``Api`` instance without a real cluster connection."""
    a = await _AsyncApi(
        kubeconfig="/dev/null",
        _asyncio=True,
    )
    # Prevent real HTTP calls if something slips through.
    a._session = None
    return a


# ---------------------------------------------------------------------------
# Tests – async_watch core behaviour
# ---------------------------------------------------------------------------

class TestAsyncWatchBackwardCompat:
    """Calling ``async_watch`` without the new params still works."""

    @pytest.mark.asyncio
    async def test_basic_events_yielded(self, api):
        lines = [
            _make_event("ADDED", "pod-a", "100"),
            _make_event("MODIFIED", "pod-a", "101"),
        ]
        _patch_get_kind(api, [_FakeResponse(lines)])

        events = []
        async for event_type, obj in api.async_watch("pods", namespace="default"):
            events.append((event_type, obj))

        assert len(events) == 2
        assert events[0][0] == "ADDED"
        assert events[1][0] == "MODIFIED"
        assert events[1][1].metadata.resourceVersion == "101"


class TestAsyncWatchBookmarks:
    """``allow_bookmarks=True`` sends the right param and filters bookmarks."""

    @pytest.mark.asyncio
    async def test_bookmark_param_sent(self, api):
        lines = [_make_event("ADDED", "pod-a", "100")]
        mock = _patch_get_kind(api, [_FakeResponse(lines)])

        async for _ in api.async_watch("pods", allow_bookmarks=True):
            pass

        # async_get_kind was called; check params included allowWatchBookmarks
        call_kwargs = mock.call_args_list[0].kwargs if mock.call_args_list else mock.call_args.kwargs
        params = call_kwargs.get("params") or {}
        assert params.get("allowWatchBookmarks") == "true"

    @pytest.mark.asyncio
    async def test_bookmark_events_filtered(self, api):
        """BOOKMARK events are consumed internally, never yielded."""
        lines = [
            _make_event("ADDED", "pod-a", "100"),
            _make_bookmark("200"),
            _make_event("MODIFIED", "pod-a", "101"),
        ]
        _patch_get_kind(api, [_FakeResponse(lines)])

        events = []
        async for event_type, obj in api.async_watch("pods", allow_bookmarks=True):
            events.append(event_type)

        assert events == ["ADDED", "MODIFIED"]
        # No BOOKMARK leaked to caller
        assert "BOOKMARK" not in events

    @pytest.mark.asyncio
    async def test_no_bookmark_param_by_default(self, api):
        lines = [_make_event("ADDED", "pod-a", "100")]
        mock = _patch_get_kind(api, [_FakeResponse(lines)])

        async for _ in api.async_watch("pods"):
            pass

        call_kwargs = mock.call_args_list[0].kwargs if mock.call_args_list else mock.call_args.kwargs
        params = call_kwargs.get("params") or {}
        assert "allowWatchBookmarks" not in params


class TestAsyncWatchTimeoutSeconds:
    """``timeout_seconds`` is forwarded as ``timeoutSeconds``."""

    @pytest.mark.asyncio
    async def test_timeout_param_sent(self, api):
        lines = [_make_event("ADDED", "pod-a", "100")]
        mock = _patch_get_kind(api, [_FakeResponse(lines)])

        async for _ in api.async_watch("pods", timeout_seconds=60):
            pass

        call_kwargs = mock.call_args_list[0].kwargs if mock.call_args_list else mock.call_args.kwargs
        params = call_kwargs.get("params") or {}
        assert params.get("timeoutSeconds") == "60"

    @pytest.mark.asyncio
    async def test_timeout_omitted_by_default(self, api):
        lines = [_make_event("ADDED", "pod-a", "100")]
        mock = _patch_get_kind(api, [_FakeResponse(lines)])

        async for _ in api.async_watch("pods"):
            pass

        call_kwargs = mock.call_args_list[0].kwargs if mock.call_args_list else mock.call_args.kwargs
        params = call_kwargs.get("params") or {}
        assert "timeoutSeconds" not in params

    @pytest.mark.asyncio
    async def test_stream_ends_cleanly_on_timeout(self, api):
        """When the server closes the stream (empty response), generator returns."""
        _patch_get_kind(api, [_FakeResponse([])])

        events = []
        async for event_type, obj in api.async_watch("pods", timeout_seconds=5):
            events.append(event_type)

        assert events == []


class TestAsyncWatch410Gone:
    """410 Gone triggers a restart with ``since`` reset to *None*."""

    @pytest.mark.asyncio
    async def test_410_int_code_restarts_without_since(self, api):
        """After a 410 (int code), the second request has no resourceVersion."""
        first_response = _FakeResponse([_make_410(410)])
        second_response = _FakeResponse([_make_event("ADDED", "pod-b", "500")])
        mock = _patch_get_kind(api, [first_response, second_response])

        events = []
        async for event_type, obj in api.async_watch("pods", since="999"):
            events.append((event_type, obj.name))

        assert events == [("ADDED", "pod-b")]
        # First call had resourceVersion=999
        first_params = mock.call_args_list[0].kwargs.get("params") or {}
        assert first_params.get("resourceVersion") == "999"
        # Second call must NOT have resourceVersion (reset to None)
        second_params = mock.call_args_list[1].kwargs.get("params") or {}
        assert "resourceVersion" not in second_params

    @pytest.mark.asyncio
    async def test_410_string_code_restarts(self, api):
        """The API server sometimes sends the code as a string ``"410"``."""
        first_response = _FakeResponse([_make_410("410")])
        second_response = _FakeResponse([_make_event("ADDED", "pod-c", "600")])
        _patch_get_kind(api, [first_response, second_response])

        events = []
        async for event_type, obj in api.async_watch("pods", since="1"):
            events.append((event_type, obj.name))

        assert events == [("ADDED", "pod-c")]

    @pytest.mark.asyncio
    async def test_410_preserves_events_before_error(self, api):
        """Events received before the 410 are still yielded."""
        first_response = _FakeResponse([
            _make_event("ADDED", "pod-a", "100"),
            _make_410(410),
        ])
        second_response = _FakeResponse([_make_event("MODIFIED", "pod-a", "700")])
        _patch_get_kind(api, [first_response, second_response])

        events = []
        async for event_type, obj in api.async_watch("pods", since="50"):
            events.append((event_type, obj.name))

        assert events == [("ADDED", "pod-a"), ("MODIFIED", "pod-a")]


class TestAsyncWatchBookmarksAnd410Combined:
    """Bookmarks update ``since`` but 410 still resets it."""

    @pytest.mark.asyncio
    async def test_bookmark_updates_since_then_410_resets(self, api):
        lines_1 = [
            _make_event("ADDED", "pod-a", "100"),
            _make_bookmark("300"),
            _make_410(410),
        ]
        lines_2 = [
            _make_event("ADDED", "pod-a", "1000"),
        ]
        mock = _patch_get_kind(api, [_FakeResponse(lines_1), _FakeResponse(lines_2)])

        events = []
        async for event_type, obj in api.async_watch(
            "pods", since="50", allow_bookmarks=True
        ):
            events.append((event_type, obj.name))

        assert events == [("ADDED", "pod-a"), ("ADDED", "pod-a")]
        # After 410 the second call must NOT carry the bookmark's RV
        second_params = mock.call_args_list[1].kwargs.get("params") or {}
        assert "resourceVersion" not in second_params


# ---------------------------------------------------------------------------
# Tests – sync wrapper
# ---------------------------------------------------------------------------

class TestSyncWatchWrapper:
    """The sync ``Api.watch`` forwards the new parameters correctly."""

    def test_sync_watch_accepts_new_params(self):
        """Import the sync Api and confirm the signature accepts the params."""
        from kr8s import Api as SyncApi
        import inspect

        sig = inspect.signature(SyncApi.watch)
        assert "timeout_seconds" in sig.parameters
        assert "allow_bookmarks" in sig.parameters
        # Defaults keep backward compat
        assert sig.parameters["timeout_seconds"].default is None
        assert sig.parameters["allow_bookmarks"].default is False


class TestTopLevelWatchSignature:
    """Top-level ``kr8s.asyncio.watch`` also accepts the new params."""

    def test_async_helper_signature(self):
        import inspect
        from kr8s.asyncio._helpers import watch

        sig = inspect.signature(watch)
        assert "timeout_seconds" in sig.parameters
        assert "allow_bookmarks" in sig.parameters

    def test_sync_helper_signature(self):
        import inspect
        import kr8s

        sig = inspect.signature(kr8s.watch)
        assert "timeout_seconds" in sig.parameters
        assert "allow_bookmarks" in sig.parameters


# ---------------------------------------------------------------------------
# Tests – per-object watch
# ---------------------------------------------------------------------------

class TestObjectWatchSignature:
    """``APIObject.watch`` / ``async_watch`` accept the new params."""

    def test_async_object_watch_signature(self):
        import inspect
        from kr8s._objects import APIObject

        sig = inspect.signature(APIObject.async_watch)
        assert "timeout_seconds" in sig.parameters
        assert "allow_bookmarks" in sig.parameters

    def test_sync_object_watch_signature(self):
        import inspect
        from kr8s._objects import APIObjectSyncMixin

        sig = inspect.signature(APIObjectSyncMixin.watch)
        assert "timeout_seconds" in sig.parameters
        assert "allow_bookmarks" in sig.parameters


# ---------------------------------------------------------------------------
# Tests – Api.watch passthrough
# ---------------------------------------------------------------------------

class TestApiWatchPassthrough:
    """``Api.watch()`` forwards new params to ``async_watch``."""

    @pytest.mark.asyncio
    async def test_watch_forwards_params(self, api):
        lines = [_make_event("ADDED", "pod-a", "100")]
        mock = _patch_get_kind(api, [_FakeResponse(lines)])

        events = []
        async for _ in api.watch(
            "pods",
            timeout_seconds=30,
            allow_bookmarks=True,
        ):
            events.append(_)

        call_kwargs = mock.call_args_list[0].kwargs if mock.call_args_list else mock.call_args.kwargs
        params = call_kwargs.get("params") or {}
        assert params.get("allowWatchBookmarks") == "true"
        assert params.get("timeoutSeconds") == "30"
