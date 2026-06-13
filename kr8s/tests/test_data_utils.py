# SPDX-FileCopyrightText: Copyright (c) 2023-2026, Kr8s Developers (See LICENSE for list)
# SPDX-License-Identifier: BSD 3-Clause License
import random

import pytest

from kr8s._data_utils import (
    dict_list_pack,
    dict_to_selector,
    dot_to_nested_dict,
    escape_rfc6901,
    filter_resources,
    list_dict_unpack,
    sort_versions,
    xdict,
)


def test_list_dict_unpack():
    data = [{"key": "hello", "value": "world"}]
    assert list_dict_unpack(data) == {"hello": "world"}


def test_dict_list_pack():
    data = {"hello": "world"}
    assert dict_list_pack(data) == [{"key": "hello", "value": "world"}]


def test_pack_unpack():
    data = [{"key": "hello", "value": "world"}]
    assert dict_list_pack(list_dict_unpack(data)) == data

    data = {"hello": "world"}
    assert list_dict_unpack(dict_list_pack(data)) == data


def test_unpack_pack_deduplicate():
    data = [
        {"key": "hello", "value": "world"},
        {"key": "hello", "value": "there"},
    ]
    unpacked = list_dict_unpack(data)
    assert unpacked["hello"] == "there"
    repacked = dict_list_pack(unpacked)
    assert len(repacked) == 1
    assert repacked == [{"key": "hello", "value": "there"}]


def test_dot_to_nested_dict():
    assert dot_to_nested_dict("hello", "world") == {"hello": "world"}
    assert dot_to_nested_dict("hello.world", "value") == {"hello": {"world": "value"}}
    assert dot_to_nested_dict("foo.bar.baz", "value") == {
        "foo": {
            "bar": {"baz": "value"},
        }
    }


def test_dict_to_selector():
    assert dict_to_selector({"foo": "bar"}) == "foo=bar"
    assert dict_to_selector({"foo": "bar", "baz": "qux"}) == "foo=bar,baz=qux"


def test_xdict():
    assert xdict(foo="bar") == {"foo": "bar"}
    assert xdict(foo="bar", baz=None) == {"foo": "bar"}
    assert xdict(foo="bar", baz="qux") == {"foo": "bar", "baz": "qux"}
    assert xdict(foo="bar", baz="qux", quux=None) == {"foo": "bar", "baz": "qux"}
    assert xdict({"foo": "bar", "baz": "qux"}) == {"foo": "bar", "baz": "qux"}
    assert xdict({"foo": "bar", "baz": None}) == {"foo": "bar"}
    with pytest.raises(ValueError):
        xdict({}, {})
    with pytest.raises(ValueError):
        assert xdict({}, quux=None) == {
            "foo": "bar",
            "baz": "qux",
        }


def test_sort_version_priorities():
    # Sample list based on list from Kubernetes documentation
    # https://kubernetes.io/docs/tasks/extend-kubernetes/custom-resources/custom-resource-definition-versioning/#version-priority
    versions = [
        "v200",
        "v10",
        "v2",
        "v1",
        "v11beta2",
        "v10beta3",
        "v3beta1",
        "v12alpha1",
        "v11alpha2",
        "v11alpha1",
        "v3alpha1",
        "12345",
        "foo1",
        "foo10",
        "helloworld",
        "vfoobaralpha1",
    ]

    # Select some random permutations of the above list and ensure they get correctly sorted
    sample = versions.copy()  # Create a copy that we can shuffle
    random.seed(42)  # Ensure the same random order each time for deterministic tests
    for _ in range(30):
        random.shuffle(sample)
        assert sort_versions(list(sample)) == versions


def test_sort_version_priorities_key():
    versions = [
        {"version": "v2"},
        {"version": "v1"},
        {"version": "v1beta2"},
        {"version": "v1beta1"},
        {"version": "v1alpha1"},
    ]

    # Select some random permutations of the above list and ensure they get correctly sorted
    sample = versions.copy()  # Create a copy that we can shuffle
    random.seed(42)  # Ensure the same random order each time for deterministic tests
    for _ in range(30):
        random.shuffle(sample)
        assert sort_versions(list(sample), key=lambda x: x["version"]) == versions


def test_escape_rfc6901():
    assert escape_rfc6901("foo") == "foo"
    assert escape_rfc6901("foo~bar") == "foo~0bar"
    assert escape_rfc6901("foo/bar") == "foo~1bar"
    assert escape_rfc6901("foo/bar/baz") == "foo~1bar~1baz"


SAMPLE_RESOURCES = [
    {
        "name": "pods",
        "singularName": "pod",
        "namespaced": True,
        "kind": "Pod",
        "version": "v1",
        "verbs": ["get", "list", "watch", "create", "delete"],
        "shortNames": ["po"],
        "categories": ["all"],
    },
    {
        "name": "services",
        "singularName": "service",
        "namespaced": True,
        "kind": "Service",
        "version": "v1",
        "verbs": ["get", "list", "watch", "create", "delete"],
        "shortNames": ["svc"],
        "categories": ["all"],
    },
    {
        "name": "nodes",
        "singularName": "node",
        "namespaced": False,
        "kind": "Node",
        "version": "v1",
        "verbs": ["get", "list", "watch"],
        "shortNames": ["no"],
    },
    {
        "name": "deployments",
        "singularName": "deployment",
        "namespaced": True,
        "kind": "Deployment",
        "version": "apps/v1",
        "verbs": ["get", "list", "watch", "create", "delete"],
        "shortNames": ["deploy"],
        "categories": ["all"],
    },
    {
        "name": "roles",
        "singularName": "role",
        "namespaced": True,
        "kind": "Role",
        "version": "rbac.authorization.k8s.io/v1",
        "verbs": ["get", "list", "watch", "create", "delete"],
    },
]


def _names(resources):
    return [r["name"] for r in resources]


def test_filter_resources_no_filters_returns_all_unmutated():
    original = [dict(r) for r in SAMPLE_RESOURCES]
    result = filter_resources(SAMPLE_RESOURCES)
    assert _names(result) == _names(SAMPLE_RESOURCES)
    # A new list is returned and the input is left untouched
    assert result is not SAMPLE_RESOURCES
    assert SAMPLE_RESOURCES == original


def test_filter_resources_api_group():
    assert _names(
        filter_resources(SAMPLE_RESOURCES, api_group="rbac.authorization.k8s.io")
    ) == ["roles"]
    assert _names(filter_resources(SAMPLE_RESOURCES, api_group="apps")) == [
        "deployments"
    ]
    # The core ("v1") group matches only core resources
    assert set(_names(filter_resources(SAMPLE_RESOURCES, api_group="v1"))) == {
        "pods",
        "services",
        "nodes",
    }


def test_filter_resources_namespaced():
    assert set(_names(filter_resources(SAMPLE_RESOURCES, namespaced=True))) == {
        "pods",
        "services",
        "deployments",
        "roles",
    }
    assert _names(filter_resources(SAMPLE_RESOURCES, namespaced=False)) == ["nodes"]


def test_filter_resources_verbs():
    # Every resource supports "get"
    assert len(filter_resources(SAMPLE_RESOURCES, verbs=["get"])) == len(
        SAMPLE_RESOURCES
    )
    # "nodes" does not support "create"
    assert "nodes" not in _names(filter_resources(SAMPLE_RESOURCES, verbs=["create"]))
    # Multiple verbs use subset semantics
    assert set(
        _names(filter_resources(SAMPLE_RESOURCES, verbs=["create", "delete"]))
    ) == {"pods", "services", "deployments", "roles"}


def test_filter_resources_categories():
    assert set(_names(filter_resources(SAMPLE_RESOURCES, categories=["all"]))) == {
        "pods",
        "services",
        "deployments",
    }
    # An unknown category matches nothing
    assert filter_resources(SAMPLE_RESOURCES, categories=["nope"]) == []


def test_filter_resources_sort_by():
    by_name = filter_resources(SAMPLE_RESOURCES, sort_by="name")
    assert _names(by_name) == sorted(_names(SAMPLE_RESOURCES))

    by_kind = filter_resources(SAMPLE_RESOURCES, sort_by="kind")
    assert [r["kind"] for r in by_kind] == sorted(r["kind"] for r in SAMPLE_RESOURCES)


def test_filter_resources_combined():
    result = filter_resources(
        SAMPLE_RESOURCES, namespaced=True, api_group="v1", sort_by="name"
    )
    assert _names(result) == ["pods", "services"]


def test_filter_resources_invalid_sort_by():
    with pytest.raises(ValueError, match="sort_by"):
        filter_resources(SAMPLE_RESOURCES, sort_by="version")
