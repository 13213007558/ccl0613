# SPDX-FileCopyrightText: Copyright (c) 2023-2026, Kr8s Developers (See LICENSE for list)
# SPDX-License-Identifier: BSD 3-Clause License
from __future__ import annotations

import asyncio
import contextlib
import random
import socket
import sys
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from typing import TYPE_CHECKING, Literal, Union

import anyio
import httpx_ws

from ._exceptions import ConnectionClosedError
from ._types import APIObjectWithPods

LocalPortType = Union[Literal["match", "auto"], int, None]
MultiLocalPortType = Union[LocalPortType, list[LocalPortType]]

if TYPE_CHECKING:
    from ._objects import APIObject

if sys.version_info < (3, 12, 1):
    # contextlib.supress() in Python 3.12.1 supprts ExceptionGroups
    # For older versions, we use the exceptiongroup backport
    from exceptiongroup import suppress  # type: ignore # noqa: F811


class PortForward:
    """Start a tcp server and forward all connections to a Pod port.

    You can either pass a :class:`kr8s.objects.Pod` or any resource with a ``ready_pods`` method
    such as a :class:`kr8s.objects.Service`.

    .. note::
        The ``ready_pods`` method should return a list of Pods that are ready to accept connections.

    .. warning:
        Currently Port Forwards only work when using ``asyncio`` and not ``trio``.

    Args:
        resource:
            The Pod or Resource to forward to.
        remote_port:
            The port(s) on the Pod to forward to. Pass an ``int`` for a single port,
            or a ``list[int]`` for multiple ports.
        local_port:
            The local port to listen on. Defaults to ``"match"``, which will match the ``remote_port``.
            Set to ``"auto"`` or ``None`` to find an available high port.
            Set to an ``int`` to specify a specific port.
            When ``remote_port`` is a list, ``local_port`` can also be a list of the same length.
        address:
            List of addresses or address to listen on. Defaults to ["127.0.0.1"], will listen only on 127.0.0.1.

    Example:
        This class can be used as a an async context manager or with explicit start/stop methods.

        Single port context manager:

        >>> async with PortForward(pod, 8888) as port:
        ...     print(f"Forwarding to port {port}")
        ...     # Do something with port 8888 on the Pod


        Multi-port context manager:

        >>> async with PortForward(pod, [80, 443]) as ports:
        ...     print(f"Port 80 -> local {ports[80]}")
        ...     print(f"Port 443 -> local {ports[443]}")


        Explict start/stop:

        >>> pf = PortForward(pod, 8888)
        >>> await pf.start()
        >>> print(f"Forwarding to port {pf.local_port}")
        >>> # Do something with port 8888 on the Pod
        >>> await pf.stop()

        Explict bind address:

        >>> async with PortForward(pod, 8888, address=["127.0.0.1", "10.20.0.1"]) as port:
        ...     print(f"Forwarding to port {port}")
        ...     # Do something with port 8888 on the Pod, port will be bind to 127.0.0.1 and 10.20.0.1

    """

    def __init__(
        self,
        resource: APIObject,
        remote_port: int | list[int],
        local_port: MultiLocalPortType = "match",
        address: list[str] | str = "127.0.0.1",
    ) -> None:
        with suppress(ImportError):
            import sniffio

            with suppress(sniffio.AsyncLibraryNotFoundError):
                if sniffio.current_async_library() != "asyncio":
                    raise RuntimeError(
                        "PortForward only works with asyncio, "
                        "see https://github.com/kr8s-org/kr8s/issues/104"
                    )
        self.server = None
        self.servers: list[asyncio.Server] = []

        # Determine single vs multi-port mode
        self._multi = isinstance(remote_port, list)

        # Normalize remote_port to list
        if self._multi:
            if not remote_port:
                raise ValueError("remote_port list must not be empty")
            if len(remote_port) != len(set(remote_port)):
                raise ValueError("remote_port must not contain duplicates")
            remote_ports = list(remote_port)
        else:
            remote_ports = [remote_port]

        # Normalize local_port to list of same length
        if isinstance(local_port, list):
            if len(local_port) != len(remote_ports):
                raise ValueError(
                    f"local_port list length ({len(local_port)}) does not match "
                    f"remote_port list length ({len(remote_ports)})"
                )
            local_ports = list(local_port)
        else:
            local_ports = [local_port] * len(remote_ports)

        # Build internal port entries
        self._ports: list[dict] = []
        for rp, lp in zip(remote_ports, local_ports):
            if lp == "match":
                resolved = rp
            elif lp == "auto" or lp is None:
                resolved = 0
            elif isinstance(lp, int):
                resolved = lp
            else:
                raise TypeError("local_port must be 'match', 'auto', an int or None")
            self._ports.append({"remote": rp, "local": resolved, "servers": []})

        if isinstance(address, str):
            address = [address]
        self.address = address
        from ._objects import Pod

        if not isinstance(resource, Pod) and not hasattr(resource, "ready_pods"):
            raise ValueError(
                "resource must be a Pod or a resource with a ready_pods method"
            )
        self._resource = resource
        self.pod = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._tasks: list[asyncio.Task] = []
        self._run_task = None
        self._bg_future: asyncio.Future | None = None
        self._bg_task: asyncio.Task | None = None

    @property
    def remote_port(self) -> int | list[int]:
        """The remote port(s) being forwarded."""
        remotes = [p["remote"] for p in self._ports]
        if self._multi:
            return remotes
        return remotes[0]

    @property
    def local_port(self) -> int | dict[int, int]:
        """The local port(s) being listened on.

        Returns an ``int`` in single-port mode, or a ``dict[int, int]`` mapping
        remote port to local port in multi-port mode.
        """
        if self._multi:
            return {p["remote"]: p["local"] for p in self._ports}
        return self._ports[0]["local"]

    @local_port.setter
    def local_port(self, value: int | dict[int, int]) -> None:
        if isinstance(value, dict):
            for entry in self._ports:
                if entry["remote"] in value:
                    entry["local"] = value[entry["remote"]]
        elif isinstance(value, int):
            # In single-port mode, set the one entry directly
            if not self._multi:
                self._ports[0]["local"] = value
            else:
                # In multi-port mode with an int, set all to same value
                for entry in self._ports:
                    entry["local"] = value
        else:
            raise TypeError("local_port must be an int or dict[int, int]")

    async def __aenter__(self, *args, **kwargs):
        self._run_task = self._run()
        return await self._run_task.__aenter__(*args, **kwargs)

    async def __aexit__(self, *args, **kwargs):
        assert self._run_task
        return await self._run_task.__aexit__(*args, **kwargs)

    async def start(self) -> int | dict[int, int]:
        """Start a background task with the port forward running."""
        return await self.async_start()

    async def async_start(self) -> int | dict[int, int]:
        if self._loop is None:
            self._loop = asyncio.get_event_loop()
        if self._bg_task is not None:
            return self.local_port

        async def f():
            self._bg_future = self._loop.create_future()
            async with self as port:
                self.local_port = port
                await self._bg_future

        self._bg_task = self._loop.create_task(f())
        while self._ports_unresolved():
            await anyio.sleep(0.1)
        return self.local_port

    def _ports_unresolved(self) -> bool:
        """Check if any port entries still have unresolved local ports."""
        return any(p["local"] == 0 for p in self._ports)

    async def stop(self) -> None:
        """Stop the background task."""
        return await self.async_stop()

    async def async_stop(self) -> None:
        if self._bg_future:
            self._bg_future.set_result(None)
        self._bg_task = None

    async def run_forever(self) -> None:
        """Run the port forward forever.

        Example:
            >>> pf = pod.portforward(remote_port=8888, local_port=8889)
            >>> # or
            >>> pf = PortForward(pod, remote_port=8888, local_port=8889)
            >>> await pf.run_forever()
        """
        return await self.async_run_forever()

    async def async_run_forever(self) -> None:
        async with self:
            with contextlib.suppress(asyncio.CancelledError):
                for server in self.servers:
                    await server.serve_forever()

    @asynccontextmanager
    async def _run(self) -> AsyncGenerator[int | dict[int, int]]:
        """Start the port forward for all port entries and yield the local port(s)."""
        # Resolve auto ports
        allocated: set[int] = set()
        for entry in self._ports:
            if entry["local"] == 0:
                entry["local"] = self._find_available_port(exclude=allocated)
            allocated.add(entry["local"])

        # Create TCP servers for each port entry and bind address
        for entry in self._ports:
            handler = self._make_sync_sockets(entry["remote"])
            for address in self.address:
                server = await asyncio.start_server(
                    handler, port=entry["local"], host=address
                )
                entry["servers"].append(server)
                self.servers.append(server)

        # Keep self.server pointing to the first server for backward compat
        if self.servers:
            self.server = self.servers[0]

        try:
            for server in self.servers:
                await server.start_serving()

            if self._multi:
                yield {p["remote"]: p["local"] for p in self._ports}
            else:
                yield self._ports[0]["local"]

        finally:
            # Close all servers cleanly (fix: no remove during iteration)
            for server in self.servers:
                server.close()
            for server in self.servers:
                await server.wait_closed()
            self.servers.clear()
            self.server = None
            for entry in self._ports:
                entry["servers"].clear()

    def _make_sync_sockets(self, remote_port: int):
        """Create a connection handler closure bound to a specific remote port."""

        async def handler(reader, writer):
            await self._sync_sockets(remote_port, reader, writer)

        return handler

    async def _select_pod(self) -> APIObject:
        """Select a Pod to forward to."""
        from ._objects import Pod

        if isinstance(self._resource, Pod):
            return self._resource

        if isinstance(self._resource, APIObjectWithPods):
            try:
                return random.choice(await self._resource.async_ready_pods())
            except IndexError:
                pass
        raise RuntimeError("No ready pods found")

    @asynccontextmanager
    async def _connect_websocket(self, remote_port: int):
        """Connect to the Kubernetes portforward websocket."""
        connection_attempts = 0
        while True:
            if not self.pod:
                self.pod = await self._select_pod()
            try:
                assert self.pod.api
                async with self.pod.api.open_websocket(
                    version=self.pod.version,
                    url=f"{self.pod.endpoint}/{self.pod.name}/portforward",
                    namespace=self.pod.namespace,
                    params={
                        "name": self.pod.name,
                        "namespace": self.pod.namespace,
                        "ports": f"{remote_port}",
                        "_preload_content": "false",
                    },
                ) as websocket:
                    yield websocket
                    break
            except httpx_ws.HTTPXWSException as e:
                self.pod = None
                if connection_attempts > 5:
                    raise ConnectionClosedError("Unable to connect to Pod") from e
                await anyio.sleep(0.1 * connection_attempts)

    async def _sync_sockets(self, remote_port: int, reader, writer) -> None:
        """Start two tasks to copy bytes from tcp=>websocket and websocket=>tcp."""
        try:
            async with self._connect_websocket(remote_port) as ws:
                with suppress(ConnectionClosedError, httpx_ws.WebSocketDisconnect):
                    async with anyio.create_task_group() as tg:
                        tg.start_soon(self._tcp_to_ws, ws, reader)
                        tg.start_soon(self._ws_to_tcp, ws, writer)
        finally:
            writer.close()

    async def _tcp_to_ws(self, ws, reader) -> None:
        while True:
            try:
                data = await reader.read(1024 * 1024)
            except ConnectionResetError:
                data = None
            if not data:
                raise ConnectionClosedError("TCP socket closed")
            else:
                # Send data to channel 0 of the websocket.
                # TODO Support multiple channels for multiple ports.
                try:
                    await ws.send_bytes(b"\x00" + data)
                except ConnectionResetError as e:
                    raise ConnectionClosedError("Websocket closed") from e

    async def _ws_to_tcp(self, ws, writer) -> None:
        channels = []
        while True:
            message = await ws.receive_bytes()
            # Kubernetes portforward protocol prefixes all frames with a byte to represent
            # the channel. Channel 0 is rw for data and channel 1 is ro for errors.
            if message[0] not in channels:
                # Keep track of our channels. Could be useful later for listening to multiple ports.
                channels.append(message[0])
            else:
                if message[0] % 2 == 1:  # pragma: no cover
                    # Odd channels are for errors.
                    raise ConnectionClosedError(message[1:].decode())
                writer.write(message[1:])
                await writer.drain()

    def _is_port_in_use(self, port: int, host: str = "127.0.0.1") -> bool:
        """Check if a given port is in use on a specified host.

        Args:
            port: Port number to check.
            host: Host address to check the port on. Default is localhost.

        Returns:
            bool: True if the port is in use, False otherwise.
        """
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            return s.connect_ex((host, port)) == 0

    def _find_available_port(self, exclude: set[int] | None = None) -> int:
        """Find a random port that is not in use on any of the given addresses.

        Args:
            exclude: Set of port numbers to exclude from consideration.

        Returns:
            An available port number.
        """
        if exclude is None:
            exclude = set()
        while True:
            port = random.randint(10000, 60000)
            if port in exclude:
                continue
            if not any(
                self._is_port_in_use(port, address) for address in self.address
            ):
                return port
