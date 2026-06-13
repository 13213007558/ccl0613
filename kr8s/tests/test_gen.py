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


def test_gen_simple_pod_unchanged():
    # The new optional fields must not leak into a minimal spec.
    pod = Pod.gen(name="foo", image="nginx")
    spec = pod.spec
    assert "initContainers" not in spec
    assert "volumes" not in spec
    assert "nodeSelector" not in spec
    assert "serviceAccountName" not in spec
    assert "volumeMounts" not in spec.containers[0]


def test_gen_pod_full_spec(ns, pause_image):
    pod = Pod.gen(
        name="foo",
        namespace=ns,
        image=pause_image,
        init_containers=[{"name": "init", "image": pause_image}],
        volumes=[{"name": "data", "emptyDir": {}}],
        volume_mounts=[{"name": "data", "mountPath": "/data"}],
        service_account_name="default",
        node_selector={"kubernetes.io/os": "linux"},
    )
    # Fields land in the right place in the spec.
    assert pod.spec.serviceAccountName == "default"
    assert pod.spec.nodeSelector["kubernetes.io/os"] == "linux"
    assert pod.spec.volumes[0].name == "data"
    assert "emptyDir" in pod.spec.volumes[0]
    assert pod.spec.initContainers[0].name == "init"
    assert pod.spec.initContainers[0].image == pause_image
    assert pod.spec.containers[0].volumeMounts[0].name == "data"
    assert pod.spec.containers[0].volumeMounts[0].mountPath == "/data"

    # The API server accepts the spec, proving it is valid.
    pod.create()
    while not pod.exists():
        time.sleep(1)
    pod.delete()
