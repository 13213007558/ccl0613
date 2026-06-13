# SPDX-FileCopyrightText: Copyright (c) 2025-2026, Kr8s Developers (See LICENSE for list)
# SPDX-License-Identifier: BSD 3-Clause License
from packaging.version import parse as parse_version

KUBERNETES_MINIMUM_SUPPORTED_VERSION = parse_version("1.29")
KUBERNETES_MAXIMUM_SUPPORTED_VERSION = parse_version("1.35")

# Annotation used by kubectl (and mirrored here) to preselect the default container
# for commands like ``exec`` and ``logs`` on multi-container Pods.
# See https://kubernetes.io/docs/reference/labels-annotations-taints/#kubectl-k8s-io-default-container
DEFAULT_CONTAINER_ANNOTATION = "kubectl.kubernetes.io/default-container"
