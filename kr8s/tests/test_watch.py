# SPDX-FileCopyrightText: Copyright (c) 2023-2026, Kr8s Developers (See LICENSE for list)
# SPDX-License-Identifier: BSD 3-Clause License
"""Regression tests for ``watch`` that simulate a watch stream.

These tests mock :meth:`kr8s.Api.call_api` so they can feed a deterministic,
synthetic watch stream (including ``BOOKMARK`` events, server-side timeouts and
``410 Gone`` responses) without needing a real Kubernetes cluster.
"""
import contextlib
import json

import pytest

import kr8s
from kr8s._api import Api
from kr8s.objects import Pod


# The repo-wide autouse fixtures spin up a Kind cluster. These tests mock the API
# layer entirely, so override those fixtures to keep the tests self-contained.
@pytest.fixture(scope="session", autouse=True)
def k8s_cluster():
    yield None


@pytest.fixture(autouse=True)
def ns():
    yield "default"


class FakeResponse:
    """Stand-in for an ``httpx`` streaming/JSON response."""

    def __init__(self, *, lines=None, json_data=None):
        self._lines = list(lines or [])
        self._json = json_data

    def json(self):
        return self._json

    async def aiter_lines(self):
        for line in self._lines:
            yield line


def _make_call_api(responses, calls):
    """Build a replacement for ``Api.call_api`` that replays scripted responses.

    Every call is recorded in ``calls`` so tests can assert on the query params
    kr8s built (``watch``, ``timeoutSeconds``, ``allowWatchBookmarks``, ...).
    """
    responses = list(responses)

    @contextlib.asynccontextmanager
    async def call_api(*args, **kwargs):
        calls.append(kwargs)
        assert responses, "call_api invoked more times than scripted"
        yield responses.pop(0)

    return call_api


@pytest.fixture
def watch_api(monkeypatch):
    def _build(responses, *, sync=False):
        api_cls = kr8s.Api if sync else Api
        api = api_cls(bypass_factory=True)
        calls: list[dict] = []
        monkeypatch.setattr(api, "call_api", _make_call_api(responses, calls))
        return api, calls

    return _build


def _event(event_type, name, resource_version, kind="Pod"):
    return json.dumps(
        {
            "type": event_type,
            "object": {
                "apiVersion": "v1",
                "kind": kind,
                "metadata": {
                    "name": name,
                    "namespace": "default",
                    "resourceVersion": str(resource_version),
                },
            },
        }
    )


def _bookmark(resource_version):
    return json.dumps(
        {
            "type": "BOOKMARK",
            "object": {
                "apiVersion": "v1",
                "kind": "Pod",
                "metadata": {"resourceVersion": str(resource_version)},
            },
        }
    )


def _gone():
    return json.dumps(
        {
            "type": "ERROR",
            "object": {
                "kind": "Status",
                "apiVersion": "v1",
                "metadata": {},
                "status": "Failure",
                "message": "too old resource version",
                "reason": "Gone",
                "code": 410,
            },
        }
    )


def _stream(*lines):
    return FakeResponse(lines=list(lines))


def _list(resource_version):
    return FakeResponse(
        json_data={
            "apiVersion": "v1",
            "kind": "PodList",
            "metadata": {"resourceVersion": str(resource_version)},
            "items": [],
        }
    )


async def test_watch_default_is_backwards_compatible(watch_api):
    api, calls = watch_api(
        [_stream(_event("ADDED", "p", 1), _event("MODIFIED", "p", 2))]
    )
    events = [ev async for ev in api.async_watch(Pod, namespace="default")]
    assert [(t, o.name) for t, o in events] == [("ADDED", "p"), ("MODIFIED", "p")]
    # A plain watch makes a single request and sends none of the new params.
    assert len(calls) == 1
    params = calls[0]["params"]
    assert params["watch"] == "true"
    assert "timeoutSeconds" not in params
    assert "allowWatchBookmarks" not in params
    assert "resourceVersion" not in params


async def test_watch_timeout_seconds_sets_param_and_restarts(watch_api):
    api, calls = watch_api(
        [
            _stream(_event("ADDED", "p", 1)),
            _stream(_event("MODIFIED", "p", 2)),
        ]
    )
    events = []
    async for ev in api.async_watch(Pod, namespace="default", timeout_seconds=5):
        events.append(ev)
        if len(events) == 2:
            break
    assert [(t, o.name) for t, o in events] == [("ADDED", "p"), ("MODIFIED", "p")]
    # timeoutSeconds is sent to the server...
    assert calls[0]["params"]["timeoutSeconds"] == "5"
    assert calls[0]["params"]["watch"] == "true"
    # ...and when the server closes the watch we transparently restart it,
    # resuming from the last seen resourceVersion.
    assert calls[1]["params"]["resourceVersion"] == "1"
    assert calls[1]["params"]["timeoutSeconds"] == "5"


async def test_watch_allow_watch_bookmarks(watch_api):
    api, calls = watch_api(
        [_stream(_event("ADDED", "p1", 1), _bookmark(50), _event("MODIFIED", "p2", 60))]
    )
    events = [
        ev
        async for ev in api.async_watch(
            Pod, namespace="default", allow_watch_bookmarks=True
        )
    ]
    # BOOKMARK events are used internally for resumption, never surfaced.
    assert [(t, o.name) for t, o in events] == [("ADDED", "p1"), ("MODIFIED", "p2")]
    assert calls[0]["params"]["allowWatchBookmarks"] == "true"


async def test_watch_bookmark_advances_resume_version(watch_api):
    api, calls = watch_api(
        [
            _stream(_event("ADDED", "p", 1), _bookmark(500)),
            _stream(_event("MODIFIED", "p", 600)),
        ]
    )
    events = []
    async for ev in api.async_watch(
        Pod, namespace="default", timeout_seconds=5, allow_watch_bookmarks=True
    ):
        events.append(ev)
        if len(events) == 2:
            break
    assert [(t, o.name) for t, o in events] == [("ADDED", "p"), ("MODIFIED", "p")]
    # The restart resumes from the bookmark's resourceVersion (500), not the
    # last data event's (1).
    assert calls[1]["params"]["resourceVersion"] == "500"


async def test_watch_resumes_from_latest_resource_version_after_410(watch_api):
    api, calls = watch_api(
        [
            _stream(_event("ADDED", "p", 1), _gone()),
            _list(9999),
            _stream(_event("MODIFIED", "p", 2)),
        ]
    )
    events = [ev async for ev in api.async_watch(Pod, namespace="default")]
    # The 410 Status is not surfaced; the watch transparently resumes.
    assert [(t, o.name) for t, o in events] == [("ADDED", "p"), ("MODIFIED", "p")]
    assert len(calls) == 3
    # First call is the initial watch.
    assert calls[0]["params"]["watch"] == "true"
    assert "resourceVersion" not in calls[0]["params"]
    # Second call relists to discover the latest resourceVersion.
    assert calls[1]["params"]["limit"] == 1
    assert "watch" not in calls[1]["params"]
    # Third call resumes from the *fresh* resourceVersion, not the stale one.
    assert calls[2]["params"]["resourceVersion"] == "9999"
    assert calls[2]["params"]["watch"] == "true"


def test_watch_sync_public_api_passes_new_params(watch_api):
    api, calls = watch_api(
        [
            _stream(_event("ADDED", "p", 1)),
            _stream(_event("MODIFIED", "p", 2)),
        ]
    )
    events = []
    for ev in kr8s.watch(
        Pod,
        namespace="default",
        api=api,
        timeout_seconds=5,
        allow_watch_bookmarks=True,
    ):
        events.append(ev)
        if len(events) == 2:
            break
    assert [(t, o.name) for t, o in events] == [("ADDED", "p"), ("MODIFIED", "p")]
    assert calls[0]["params"]["timeoutSeconds"] == "5"
    assert calls[0]["params"]["allowWatchBookmarks"] == "true"
    assert calls[1]["params"]["resourceVersion"] == "1"


def test_watch_sync_api_method_passes_new_params(watch_api):
    api, calls = watch_api(
        [
            _stream(_event("ADDED", "p", 1)),
            _stream(_event("MODIFIED", "p", 2)),
        ],
        sync=True,
    )
    events = []
    for ev in api.watch(Pod, namespace="default", timeout_seconds=5):
        events.append(ev)
        if len(events) == 2:
            break
    assert [(t, o.name) for t, o in events] == [("ADDED", "p"), ("MODIFIED", "p")]
    assert calls[0]["params"]["timeoutSeconds"] == "5"
    assert calls[1]["params"]["resourceVersion"] == "1"
