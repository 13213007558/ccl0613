#!/usr/bin/env python
# SPDX-FileCopyrightText: Copyright (c) 2023-2026, Kr8s Developers (See LICENSE for list)
# SPDX-License-Identifier: BSD 3-Clause License
#
# Test helper that emits a configurable client.authentication.k8s.io/v1beta1
# ExecCredential and records each invocation. Used to exercise exec credential
# caching without talking to a real cluster.
#
# Environment variables:
#   KUBE_EXEC_COUNTER_FILE  If set, one byte is appended on every invocation so
#                           tests can count how many times the plugin ran.
#   KUBE_EXEC_TOKEN_FILE    If set, the token is read from this file (lets a test
#                           change the emitted token without changing the env,
#                           and therefore without changing the cache key).
#   KUBE_EXEC_TOKEN         Token to emit when KUBE_EXEC_TOKEN_FILE is unset.
#   KUBE_EXEC_EXPIRATION    If set and non-empty, included as expirationTimestamp.
#   KUBE_EXEC_STATUS_KEY    Status key the token is placed under (default "token").
#                           Set to something else to simulate missing credentials.

import json
import os

counter_file = os.environ.get("KUBE_EXEC_COUNTER_FILE")
if counter_file:
    with open(counter_file, "a") as f:
        f.write("x")

token_file = os.environ.get("KUBE_EXEC_TOKEN_FILE")
if token_file:
    with open(token_file) as f:
        token = f.read().strip()
else:
    token = os.environ["KUBE_EXEC_TOKEN"]

status = {os.environ.get("KUBE_EXEC_STATUS_KEY", "token"): token}

expiration = os.environ.get("KUBE_EXEC_EXPIRATION")
if expiration:
    status["expirationTimestamp"] = expiration

print(
    json.dumps(
        {
            "apiVersion": "client.authentication.k8s.io/v1beta1",
            "kind": "ExecCredential",
            "status": status,
        }
    )
)
