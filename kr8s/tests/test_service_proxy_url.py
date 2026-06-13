# SPDX-FileCopyrightText: Copyright (c) 2023-2026, Kr8s Developers (See LICENSE for list)
# SPDX-License-Identifier: BSD 3-Clause License
"""Unit tests for Service proxy URL assembly.

These tests do not require a Kubernetes cluster — they exercise the pure
``_proxy_url`` / ``_resolve_port`` helpers on Service objects built from
synthetic specs.
"""
from unittest.mock import MagicMock

import pytest

from kr8s.asyncio.objects import Service
from kr8s.objects import Service as SyncService


def _make_service(name="mysvc", namespace="default", ports=None):
    """Build a Service instance with a fake spec for unit testing."""
    if ports is None:
        ports = [{"port": 80, "targetPort": 80}]
    return Service(
        {
            "apiVersion": "v1",
            "kind": "Service",
            "metadata": {"name": name, "namespace": namespace},
            "spec": {"ports": ports, "selector": {"app": "test"}},
        }
    )


# ---------------------------------------------------------------------------
# _proxy_url — path handling
# ---------------------------------------------------------------------------


def test_proxy_url_no_leading_slash():
    svc = _make_service()
    assert svc._proxy_url("api/v1") == "services/mysvc:80/proxy/api/v1"


def test_proxy_url_with_leading_slash():
    svc = _make_service()
    assert svc._proxy_url("/api/v1") == "services/mysvc:80/proxy/api/v1"


def test_proxy_url_multiple_leading_slashes():
    svc = _make_service()
    assert svc._proxy_url("///api/v1") == "services/mysvc:80/proxy/api/v1"


def test_proxy_url_empty_path():
    svc = _make_service()
    assert svc._proxy_url("") == "services/mysvc:80/proxy/"


def test_proxy_url_nested_path():
    svc = _make_service()
    assert svc._proxy_url("/api/v1/namespaces") == "services/mysvc:80/proxy/api/v1/namespaces"


# ---------------------------------------------------------------------------
# _proxy_url — port handling
# ---------------------------------------------------------------------------


def test_proxy_url_default_port_is_first_in_spec():
    svc = _make_service(ports=[{"port": 3000}, {"port": 80}])
    assert svc._proxy_url("dashboard") == "services/mysvc:3000/proxy/dashboard"


def test_proxy_url_explicit_port_number():
    svc = _make_service(ports=[{"port": 80}, {"port": 8080}])
    assert svc._proxy_url("path", port=8080) == "services/mysvc:8080/proxy/path"


def test_proxy_url_port_name():
    svc = _make_service(
        ports=[
            {"name": "http", "port": 80},
            {"name": "metrics", "port": 9090},
        ]
    )
    assert (
        svc._proxy_url("metrics", port="metrics")
        == "services/mysvc:9090/proxy/metrics"
    )


def test_proxy_url_port_name_resolves_to_number():
    """Port name is resolved to the numeric port in the URL."""
    svc = _make_service(ports=[{"name": "web", "port": 8080}])
    assert svc._proxy_url("healthz", port="web") == "services/mysvc:8080/proxy/healthz"


def test_proxy_url_port_name_not_found():
    svc = _make_service(ports=[{"name": "http", "port": 80}])
    with pytest.raises(ValueError, match="Port name 'grpc' not found"):
        svc._proxy_url("path", port="grpc")


def test_resolve_port_none():
    svc = _make_service(ports=[{"port": 443}])
    assert svc._resolve_port(None) == 443


def test_resolve_port_int():
    svc = _make_service()
    assert svc._resolve_port(9090) == 9090


def test_resolve_port_name():
    svc = _make_service(ports=[{"name": "api", "port": 8443}])
    assert svc._resolve_port("api") == 8443


def test_resolve_port_name_missing():
    svc = _make_service(ports=[{"name": "http", "port": 80}])
    with pytest.raises(ValueError, match="Port name 'unknown' not found"):
        svc._resolve_port("unknown")


# ---------------------------------------------------------------------------
# Sync wrapper parity
# ---------------------------------------------------------------------------


def test_proxy_url_sync_wrapper():
    """Sync Service exposes the same _proxy_url helper."""
    svc = SyncService(
        {
            "apiVersion": "v1",
            "kind": "Service",
            "metadata": {"name": "mysvc", "namespace": "default"},
            "spec": {"ports": [{"name": "http", "port": 80}], "selector": {"app": "t"}},
        },
        api=MagicMock(),
    )
    assert (
        svc._proxy_url("/healthz", port="http")
        == "services/mysvc:80/proxy/healthz"
    )
