# SPDX-FileCopyrightText: Copyright (c) 2024-2026, Kr8s Developers (See LICENSE for list)
# SPDX-License-Identifier: BSD 3-Clause License
from pathlib import Path
from tempfile import NamedTemporaryFile

import pytest
import yaml
from jsonpath import JSONPointerKeyError

from kr8s._config import KubeConfig, KubeConfigSet


@pytest.fixture
def temp_kubeconfig(k8s_cluster):
    """Create a temporary kubeconfig by copying the one from k8s_cluster."""
    with open(k8s_cluster.kubeconfig_path, "rb") as f:
        kubeconfig = f.read()
    with NamedTemporaryFile() as f:
        f.write(kubeconfig)
        f.flush()
        yield f.name


@pytest.fixture
def kubeconfig_file(tmp_path):
    """Create a minimal self-contained kubeconfig file (no cluster needed)."""
    data = {
        "apiVersion": "v1",
        "kind": "Config",
        "current-context": "test-ctx",
        "clusters": [
            {
                "name": "test-cluster",
                "cluster": {"server": "https://127.0.0.1:6443"},
            }
        ],
        "users": [
            {
                "name": "test-user",
                "user": {"token": "abc123"},
            }
        ],
        "contexts": [
            {
                "name": "test-ctx",
                "context": {
                    "cluster": "test-cluster",
                    "user": "test-user",
                    "namespace": "default",
                },
            }
        ],
    }
    path = tmp_path / "kubeconfig"
    path.write_text(yaml.safe_dump(data))
    return str(path)


# ---------------------------------------------------------------------------
# Existing tests
# ---------------------------------------------------------------------------


async def test_load_kubeconfig(temp_kubeconfig):
    config = await KubeConfig(temp_kubeconfig)
    assert str(config.path) == temp_kubeconfig
    assert config._raw
    assert "current-context" in config._raw
    assert config.current_context
    assert len(config.clusters) > 0
    assert "name" in config.clusters[0]
    assert len(config.users) > 0
    assert len(config.contexts) > 0


async def test_load_kubeconfig_set(temp_kubeconfig):
    configs = await KubeConfigSet(temp_kubeconfig)
    assert len(configs._configs) == 1
    assert str(configs._configs[0].path) == temp_kubeconfig
    assert configs._configs[0]._raw
    assert "current-context" in configs._configs[0]._raw
    assert configs.current_context
    assert len(configs.clusters) > 0
    assert "name" in configs.clusters[0]
    assert len(configs.users) > 0
    assert len(configs.contexts) > 0


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_kubeconfig_from_dict(temp_kubeconfig, cls):
    with open(temp_kubeconfig) as fh:
        config = yaml.safe_load(fh)
    kubeconfig = await cls(config)
    assert kubeconfig.raw["clusters"] == config["clusters"]
    assert kubeconfig.raw["users"] == config["users"]
    assert kubeconfig.raw["contexts"] == config["contexts"]
    # Preferences and extensions are optional
    assert kubeconfig.raw.get("preferences", {}) == config.get("preferences", {})
    assert kubeconfig.raw.get("extensions", []) == config.get("extensions", [])


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_rename_context(temp_kubeconfig, cls):
    config = await cls(temp_kubeconfig)
    context = config.current_context
    new_context = f"{context}-new"
    assert context in [c["name"] for c in config.contexts]
    await config.rename_context(context, new_context)
    # Load again from disk to ensure the change was saved
    config = await cls(temp_kubeconfig)
    assert new_context in [c["name"] for c in config.contexts]
    assert context not in [c["name"] for c in config.contexts]
    assert config.current_context == new_context
    await config.rename_context(new_context, context)
    assert new_context not in [c["name"] for c in config.contexts]
    assert context in [c["name"] for c in config.contexts]
    assert config.current_context == context
    with pytest.raises(ValueError):
        await config.rename_context("foobar", new_context)


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_get_context(temp_kubeconfig, cls):
    config = await cls(temp_kubeconfig)
    context = config.current_context
    assert "cluster" in config.get_context(context)
    with pytest.raises(ValueError):
        config.get_context("foobar")
    with pytest.raises(ValueError):
        config.get_context("")


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_get_cluster(temp_kubeconfig, cls):
    config = await cls(temp_kubeconfig)
    context = config.get_context(config.current_context)
    assert "server" in config.get_cluster(context["cluster"])
    with pytest.raises(ValueError):
        config.get_cluster("foobar")
    with pytest.raises(ValueError):
        config.get_cluster("")


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_get_user(temp_kubeconfig, cls):
    config = await cls(temp_kubeconfig)
    context = config.get_context(config.current_context)
    assert config.get_user(context["user"])
    with pytest.raises(ValueError):
        config.get_user("foobar")
    with pytest.raises(ValueError):
        config.get_user("")


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_use_namespace(temp_kubeconfig, cls):
    config = await cls(temp_kubeconfig)
    current_namespace = config.current_namespace
    await config.use_namespace("default")
    assert config.current_namespace == "default"
    await config.use_namespace("kube-system")
    assert config.current_namespace == "kube-system"
    await config.use_namespace(current_namespace)


async def test_kubeconfigset_multi_paths(temp_kubeconfig, tmp_path):
    kubeconfig1 = Path(temp_kubeconfig)
    kubeconfig2 = Path(tmp_path / "kubeconfig")
    kubeconfig2.write_bytes(kubeconfig1.read_bytes())
    config = await KubeConfigSet(kubeconfig1, kubeconfig2)
    context = config.get_context(config.current_context)
    assert config.get_user(context["user"])


async def test_kubeconfigset_multi_paths_one_empty(temp_kubeconfig):
    config = await KubeConfigSet(temp_kubeconfig, "")
    context = config.get_context(config.current_context)
    assert config.get_user(context["user"])


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_kubeconfig_path_empty_fail(cls):
    with pytest.raises(ValueError):
        await cls("")


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_kubeconfig_path_isdir_fail(cls, tmp_path):
    with pytest.raises(IsADirectoryError):
        await cls(tmp_path)


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_get(temp_kubeconfig, cls):
    config = await cls(temp_kubeconfig)
    assert isinstance(config.get(path="contexts"), list)
    assert isinstance(config.get(pointer="/contexts/0/name"), str)
    assert isinstance(config.get(path="contexts[*].name"), list)


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_set(temp_kubeconfig, cls):
    config = await cls(temp_kubeconfig)
    first_context = config.get(pointer="/contexts/0/name")

    await config.set(pointer="/contexts/0/name", value="foo")
    assert config.get(pointer="/contexts/0/name") == "foo"
    assert config.get(path="contexts[0].name")[0] == "foo"

    await config.set(pointer="/contexts/0/name", value=first_context)
    assert config.get(pointer="/contexts/0/name") == first_context


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_unset(temp_kubeconfig, cls):
    config = await cls(temp_kubeconfig)
    with pytest.raises(JSONPointerKeyError):
        config.get(pointer="/contexts/0/context/foo")
    await config.set(pointer="/contexts/0/context/foo", value="bar")
    assert config.get(pointer="/contexts/0/context/foo") == "bar"
    await config.unset(pointer="/contexts/0/context/foo")
    with pytest.raises(JSONPointerKeyError):
        config.get(pointer="/contexts/0/context/foo")


# ---------------------------------------------------------------------------
# Tests for set_cluster / delete_cluster
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_set_cluster_add_new(kubeconfig_file, cls):
    config = await cls(kubeconfig_file)
    await config.set_cluster("new-cluster", {"server": "https://10.0.0.1:6443"})
    assert config.get_cluster("new-cluster") == {"server": "https://10.0.0.1:6443"}
    # persisted?
    config = await cls(kubeconfig_file)
    assert config.get_cluster("new-cluster") == {"server": "https://10.0.0.1:6443"}


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_set_cluster_update_existing(kubeconfig_file, cls):
    config = await cls(kubeconfig_file)
    await config.set_cluster(
        "test-cluster",
        {"server": "https://10.0.0.1:6443", "certificate-authority-data": "ca"},
    )
    cluster = config.get_cluster("test-cluster")
    assert cluster["server"] == "https://10.0.0.1:6443"
    assert cluster["certificate-authority-data"] == "ca"
    # total count unchanged
    assert len(config.clusters) == 1


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_delete_cluster(kubeconfig_file, cls):
    config = await cls(kubeconfig_file)
    await config.set_cluster("extra-cluster", {"server": "https://10.0.0.2:6443"})
    assert "extra-cluster" in [c["name"] for c in config.clusters]

    await config.delete_cluster("extra-cluster")
    assert "extra-cluster" not in [c["name"] for c in config.clusters]

    config = await cls(kubeconfig_file)
    assert "extra-cluster" not in [c["name"] for c in config.clusters]


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_delete_cluster_not_found(kubeconfig_file, cls):
    config = await cls(kubeconfig_file)
    with pytest.raises(ValueError, match="not found"):
        await config.delete_cluster("nonexistent")


# ---------------------------------------------------------------------------
# Tests for set_user / delete_user
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_set_user_add_new(kubeconfig_file, cls):
    config = await cls(kubeconfig_file)
    await config.set_user("new-user", {"token": "new-token"})
    assert config.get_user("new-user") == {"token": "new-token"}

    config = await cls(kubeconfig_file)
    assert config.get_user("new-user") == {"token": "new-token"}


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_set_user_update_existing(kubeconfig_file, cls):
    config = await cls(kubeconfig_file)
    await config.set_user("test-user", {"client-certificate-data": "cert"})
    user = config.get_user("test-user")
    assert user == {"client-certificate-data": "cert"}
    assert "token" not in user
    assert len(config.users) == 1


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_delete_user(kubeconfig_file, cls):
    config = await cls(kubeconfig_file)
    await config.set_user("extra-user", {"token": "x"})
    assert "extra-user" in [u["name"] for u in config.users]

    await config.delete_user("extra-user")
    assert "extra-user" not in [u["name"] for u in config.users]

    config = await cls(kubeconfig_file)
    assert "extra-user" not in [u["name"] for u in config.users]


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_delete_user_not_found(kubeconfig_file, cls):
    config = await cls(kubeconfig_file)
    with pytest.raises(ValueError, match="not found"):
        await config.delete_user("nonexistent")


# ---------------------------------------------------------------------------
# Tests for set_context / delete_context
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_set_context_add_new(kubeconfig_file, cls):
    config = await cls(kubeconfig_file)
    await config.set_context(
        "new-ctx",
        {"cluster": "test-cluster", "user": "test-user", "namespace": "kube-system"},
    )
    assert config.get_context("new-ctx") == {
        "cluster": "test-cluster",
        "user": "test-user",
        "namespace": "kube-system",
    }

    config = await cls(kubeconfig_file)
    assert "new-ctx" in [c["name"] for c in config.contexts]


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_set_context_update_existing(kubeconfig_file, cls):
    config = await cls(kubeconfig_file)
    await config.set_context(
        "test-ctx",
        {"cluster": "test-cluster", "user": "test-user", "namespace": "kube-public"},
    )
    ctx = config.get_context("test-ctx")
    assert ctx["namespace"] == "kube-public"
    assert len(config.contexts) == 1


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_delete_context(kubeconfig_file, cls):
    config = await cls(kubeconfig_file)
    await config.set_context(
        "extra-ctx",
        {"cluster": "test-cluster", "user": "test-user"},
    )
    assert "extra-ctx" in [c["name"] for c in config.contexts]

    await config.delete_context("extra-ctx")
    assert "extra-ctx" not in [c["name"] for c in config.contexts]

    config = await cls(kubeconfig_file)
    assert "extra-ctx" not in [c["name"] for c in config.contexts]


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_delete_current_context_forbidden(kubeconfig_file, cls):
    config = await cls(kubeconfig_file)
    with pytest.raises(ValueError, match="Cannot delete the current context"):
        await config.delete_context(config.current_context)


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_delete_context_not_found(kubeconfig_file, cls):
    config = await cls(kubeconfig_file)
    with pytest.raises(ValueError, match="not found"):
        await config.delete_context("nonexistent")


# ---------------------------------------------------------------------------
# Tests for validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_set_cluster_invalid_data(kubeconfig_file, cls):
    config = await cls(kubeconfig_file)
    with pytest.raises(TypeError):
        await config.set_cluster("bad", "not-a-dict")


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_set_user_invalid_data(kubeconfig_file, cls):
    config = await cls(kubeconfig_file)
    with pytest.raises(TypeError):
        await config.set_user("bad", "not-a-dict")


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_set_context_invalid_data(kubeconfig_file, cls):
    config = await cls(kubeconfig_file)
    with pytest.raises(TypeError):
        await config.set_context("bad", "not-a-dict")


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_set_cluster_empty_name(kubeconfig_file, cls):
    config = await cls(kubeconfig_file)
    with pytest.raises(ValueError, match="non-empty"):
        await config.set_cluster("", {"server": "https://example.com"})


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_delete_cluster_empty_name(kubeconfig_file, cls):
    config = await cls(kubeconfig_file)
    with pytest.raises(ValueError, match="non-empty"):
        await config.delete_cluster("")


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_set_user_empty_name(kubeconfig_file, cls):
    config = await cls(kubeconfig_file)
    with pytest.raises(ValueError, match="non-empty"):
        await config.set_user("", {"token": "x"})


@pytest.mark.parametrize("cls", [KubeConfig, KubeConfigSet])
async def test_set_context_empty_name(kubeconfig_file, cls):
    config = await cls(kubeconfig_file)
    with pytest.raises(ValueError, match="non-empty"):
        await config.set_context("", {"cluster": "c", "user": "u"})


# ---------------------------------------------------------------------------
# KubeConfigSet multi-file tests
# ---------------------------------------------------------------------------


async def test_kubeconfigset_set_cluster_delegates_to_first(kubeconfig_file, tmp_path):
    kubeconfig2 = tmp_path / "kubeconfig2"
    kubeconfig2.write_text(Path(kubeconfig_file).read_text())

    config = await KubeConfigSet(kubeconfig_file, str(kubeconfig2))
    await config.set_cluster("shared-cluster", {"server": "https://10.0.0.5:6443"})

    # Only the first file should contain the new cluster
    kc1 = await KubeConfig(kubeconfig_file)
    kc2 = await KubeConfig(str(kubeconfig2))
    assert "shared-cluster" in [c["name"] for c in kc1.clusters]
    assert "shared-cluster" not in [c["name"] for c in kc2.clusters]


async def test_kubeconfigset_delete_cluster_from_second_file(
    kubeconfig_file, tmp_path
):
    kubeconfig2 = tmp_path / "kubeconfig2"
    data = {
        "apiVersion": "v1",
        "kind": "Config",
        "current-context": "ctx2",
        "clusters": [
            {
                "name": "only-in-second",
                "cluster": {"server": "https://10.0.0.99:6443"},
            }
        ],
        "users": [{"name": "u2", "user": {"token": "t2"}}],
        "contexts": [
            {"name": "ctx2", "context": {"cluster": "only-in-second", "user": "u2"}}
        ],
    }
    kubeconfig2.write_text(yaml.safe_dump(data))

    config = await KubeConfigSet(kubeconfig_file, str(kubeconfig2))
    assert "only-in-second" in [c["name"] for c in config.clusters]

    await config.delete_cluster("only-in-second")
    assert "only-in-second" not in [c["name"] for c in config.clusters]


async def test_kubeconfigset_delete_cluster_not_found_in_any(
    kubeconfig_file, tmp_path
):
    kubeconfig2 = tmp_path / "kubeconfig2"
    kubeconfig2.write_text(Path(kubeconfig_file).read_text())

    config = await KubeConfigSet(kubeconfig_file, str(kubeconfig2))
    with pytest.raises(ValueError, match="not found"):
        await config.delete_cluster("ghost")


async def test_kubeconfigset_set_user_delegates_to_first(kubeconfig_file, tmp_path):
    kubeconfig2 = tmp_path / "kubeconfig2"
    kubeconfig2.write_text(Path(kubeconfig_file).read_text())

    config = await KubeConfigSet(kubeconfig_file, str(kubeconfig2))
    await config.set_user("new-shared-user", {"token": "shared-token"})

    kc1 = await KubeConfig(kubeconfig_file)
    kc2 = await KubeConfig(str(kubeconfig2))
    assert "new-shared-user" in [u["name"] for u in kc1.users]
    assert "new-shared-user" not in [u["name"] for u in kc2.users]


async def test_kubeconfigset_delete_user_from_second_file(
    kubeconfig_file, tmp_path
):
    kubeconfig2 = tmp_path / "kubeconfig2"
    data = {
        "apiVersion": "v1",
        "kind": "Config",
        "current-context": "ctx2",
        "clusters": [
            {"name": "c2", "cluster": {"server": "https://10.0.0.99:6443"}}
        ],
        "users": [{"name": "only-in-second", "user": {"token": "t2"}}],
        "contexts": [
            {"name": "ctx2", "context": {"cluster": "c2", "user": "only-in-second"}}
        ],
    }
    kubeconfig2.write_text(yaml.safe_dump(data))

    config = await KubeConfigSet(kubeconfig_file, str(kubeconfig2))
    assert "only-in-second" in [u["name"] for u in config.users]

    await config.delete_user("only-in-second")
    assert "only-in-second" not in [u["name"] for u in config.users]


async def test_kubeconfigset_delete_context_from_second_file(
    kubeconfig_file, tmp_path
):
    kubeconfig2 = tmp_path / "kubeconfig2"
    data = {
        "apiVersion": "v1",
        "kind": "Config",
        "current-context": "ctx2",
        "clusters": [
            {"name": "c2", "cluster": {"server": "https://10.0.0.99:6443"}}
        ],
        "users": [{"name": "u2", "user": {"token": "t2"}}],
        "contexts": [
            {
                "name": "extra-ctx-in-second",
                "context": {"cluster": "c2", "user": "u2"},
            },
            {"name": "ctx2", "context": {"cluster": "c2", "user": "u2"}},
        ],
    }
    kubeconfig2.write_text(yaml.safe_dump(data))

    config = await KubeConfigSet(kubeconfig_file, str(kubeconfig2))
    assert "extra-ctx-in-second" in [c["name"] for c in config.contexts]

    await config.delete_context("extra-ctx-in-second")
    assert "extra-ctx-in-second" not in [c["name"] for c in config.contexts]
