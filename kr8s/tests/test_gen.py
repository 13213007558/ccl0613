# SPDX-FileCopyrightText: Copyright (c) 2023-2026, Kr8s Developers (See LICENSE for list)
# SPDX-License-Identifier: BSD 3-Clause License
import time

from kr8s.objects import Pod


def test_gen_pod(ns):
    pod = Pod.gen(
        name="foo",
        namespace=ns,
        image="nginx",
        labels={"app": "foo"},
        annotations={"bar": "baz"},
    )
    assert isinstance(pod, Pod)
    assert pod.name == "foo"
    assert pod.namespace == ns
    assert pod.spec.containers[0].image == "nginx"
    assert "app" in pod.labels
    assert "bar" in pod.annotations
    pod.create()
    while not pod.exists():
        time.sleep(1)
    pod.delete()


def test_gen_simple_pod(ns):
    pod = Pod.gen(name="foo", image="nginx")  # Minimum arguments you can pass
    pod.namespace = ns  # We need to set the namespace to avoid collisions in tests
    pod.create()
    while not pod.exists():
        time.sleep(1)
    pod.delete()


# ---------------------------------------------------------------------------
# Spec-structure tests (no cluster required)
# ---------------------------------------------------------------------------


def test_gen_pod_init_containers():
    init = [
        {
            "name": "init-setup",
            "image": "busybox",
            "command": ["sh", "-c", "echo hello"],
        }
    ]
    pod = Pod.gen(name="pod-init", image="nginx", init_containers=init)
    assert pod.spec.initContainers == init
    assert pod.spec.initContainers[0]["name"] == "init-setup"
    # Main container must be unaffected
    assert "volumeMounts" not in pod.spec.containers[0] or not pod.spec.containers[
        0
    ].get("volumeMounts")


def test_gen_pod_volumes():
    vols = [{"name": "data", "emptyDir": {}}]
    pod = Pod.gen(name="pod-vol", image="nginx", volumes=vols)
    assert pod.spec.volumes == vols
    assert pod.spec.volumes[0]["name"] == "data"


def test_gen_pod_volume_mounts():
    mounts = [{"name": "data", "mountPath": "/data"}]
    pod = Pod.gen(name="pod-vm", image="nginx", volume_mounts=mounts)
    assert pod.spec.containers[0].volumeMounts == mounts
    assert pod.spec.containers[0].volumeMounts[0]["mountPath"] == "/data"


def test_gen_pod_service_account_name():
    pod = Pod.gen(name="pod-sa", image="nginx", service_account_name="my-sa")
    assert pod.spec.serviceAccountName == "my-sa"


def test_gen_pod_node_selector():
    selector = {"disktype": "ssd", "region": "us-east-1"}
    pod = Pod.gen(name="pod-ns", image="nginx", node_selector=selector)
    assert pod.spec.nodeSelector == selector
    assert pod.spec.nodeSelector["disktype"] == "ssd"


def test_gen_pod_all_new_fields():
    """Combine every new parameter and verify the full spec is coherent."""
    init = [
        {
            "name": "init",
            "image": "busybox",
            "command": ["sh", "-c", "echo ready > /data/ready"],
            "volumeMounts": [{"name": "shared", "mountPath": "/data"}],
        }
    ]
    vols = [{"name": "shared", "emptyDir": {}}]
    mounts = [{"name": "shared", "mountPath": "/data"}]
    sa = "builder"
    ns_labels = {"kubernetes.io/os": "linux"}

    pod = Pod.gen(
        name="full",
        image="nginx",
        init_containers=init,
        volumes=vols,
        volume_mounts=mounts,
        service_account_name=sa,
        node_selector=ns_labels,
    )

    # spec-level
    assert pod.spec.initContainers == init
    assert pod.spec.volumes == vols
    assert pod.spec.serviceAccountName == sa
    assert pod.spec.nodeSelector == ns_labels

    # main container
    container = pod.spec.containers[0]
    assert container.image == "nginx"
    assert container.volumeMounts == mounts

    # init container volume mount is user-supplied inside the dict
    assert pod.spec.initContainers[0]["volumeMounts"][0]["name"] == "shared"


def test_gen_pod_omits_none_new_fields():
    """When new params are not given the spec must not contain them."""
    pod = Pod.gen(name="clean", image="nginx")
    # Use the raw dict to avoid Box-specific behaviour
    spec = pod.raw["spec"]
    assert "initContainers" not in spec
    assert "volumes" not in spec
    assert "serviceAccountName" not in spec
    assert "nodeSelector" not in spec
    assert "volumeMounts" not in spec["containers"][0]


# ---------------------------------------------------------------------------
# Integration test (requires cluster)
# ---------------------------------------------------------------------------


def test_gen_pod_with_new_fields_on_cluster(ns):
    pod = Pod.gen(
        name="gen-full",
        namespace=ns,
        image="nginx",
        init_containers=[
            {
                "name": "init",
                "image": "busybox",
                "command": ["sh", "-c", "echo hello > /data/hello.txt"],
                "volumeMounts": [{"name": "data", "mountPath": "/data"}],
            }
        ],
        volumes=[{"name": "data", "emptyDir": {}}],
        volume_mounts=[{"name": "data", "mountPath": "/data"}],
    )
    pod.create()
    while not pod.exists():
        time.sleep(1)
    # Verify the API server accepted the spec as-is
    assert pod.spec.initContainers[0]["name"] == "init"
    assert pod.spec.volumes[0]["name"] == "data"
    assert pod.spec.containers[0].volumeMounts[0]["mountPath"] == "/data"
    pod.delete()
