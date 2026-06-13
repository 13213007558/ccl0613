# SPDX-FileCopyrightText: Copyright (c) 2024-2026, Kr8s Developers (See LICENSE for list)
# SPDX-License-Identifier: BSD 3-Clause License
"""Objects for managing a port forward connection.

This module provides a class for managing a port forward connection to a Kubernetes Pod or Service.
"""

# Disable missing docstrings, these are inherited from the async version of the objects
# ruff: noqa: D102, D105
from __future__ import annotations

import threading
import time

from ._async_utils import as_sync_func
from ._portforward import LocalPortType, MultiLocalPortType
from ._portforward import PortForward as _PortForward

__all__ = ["PortForward", "LocalPortType", "MultiLocalPortType"]


class PortForward(_PortForward):
    _bg_thread = None

    def __enter__(self, *args, **kwargs):
        return as_sync_func(self.__aenter__)(*args, **kwargs)

    def __exit__(self, *args, **kwargs):
        return as_sync_func(self.__aexit__)(*args, **kwargs)

    def run_forever(self):
        return as_sync_func(self.async_run_forever)()  # type: ignore

    def start(self):
        """Start a background thread with the port forward running."""
        self._bg_thread = threading.Thread(target=self.run_forever, daemon=True)
        self._bg_thread.start()
        # Wait for all ports to be resolved
        while self._ports_unresolved():
            time.sleep(0.1)
        return self.local_port

    def stop(self):
        """Stop the background thread."""
        # Resolve the future to trigger clean async shutdown
        if self._bg_future is not None and self._loop is not None:
            self._loop.call_soon_threadsafe(self._bg_future.set_result, None)
        # Take a snapshot to avoid mutating during iteration
        servers_snapshot = list(self.servers)
        for server in servers_snapshot:
            if server is not None:
                server.close()
