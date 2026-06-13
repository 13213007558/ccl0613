# SPDX-FileCopyrightText: Copyright (c) 2023-2026, Kr8s Developers (See LICENSE for list)
# SPDX-License-Identifier: BSD 3-Clause License
from __future__ import annotations

import asyncio
import contextlib
import functools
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
RemotePortType = Union[int, list[int]]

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
            The port on the Pod to forward to. Pass a single ``int`` to forward one port,
            or a list of ``int`` to forward several ports at once.
        local_port:
            The local port to listen on. Defaults to ``"match"``, which will match the ``remote_port``.
            Set to ``"auto"`` or ``None`` to find an available high port.
            Set to an ``int`` to specify a specific port.
            When forwarding multiple ports a single value applies to every port, or pass a
            list of values (one per remote port) for per-port control. A bare ``int`` is not
            allowed when forwarding multiple ports.
        address:
            List of addresses or address to listen on. Defaults to ["127.0.0.1"], will listen only on 127.0.0.1.

    Example:
        This class can be used as a an async context manager or with explicit start/stop methods.

        Context manager:

        >>> async with PortForward(pod, 8888) as port:
        ...     print(f"Forwarding to port {port}")
        ...     # Do something with port 8888 on the Pod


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

        Multiple remote ports:

        >>> async with PortForward(pod, [8888, 9999]) as ports:
        ...     # ports is a {remote_port: local_port} mapping
        ...     print(f"8888 -> {ports[8888]}, 9999 -> {ports[9999]}")
        ...     # The same mapping is available as pf.local_ports

    """

    def __init__(
        self,
        resource: APIObject,
        remote_port: RemotePortType,
        local_port: LocalPortType | list[LocalPortType] = "match",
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

        self._single = isinstance(remote_port, int)
        if self._single:
            remote_ports: list[int] = [remote_port]  # type: ignore[list-item]
        else:
            remote_ports = list(remote_port)  # type: ignore[arg-type]
            if not remote_ports:
                raise ValueError("remote_port list must not be empty")
            if not all(isinstance(port, int) for port in remote_ports):
                raise TypeError("remote_port must be an int or a list of ints")
            if len(set(remote_ports)) != len(remote_ports):
                raise ValueError("remote_port list must not contain duplicate ports")
        self.remote_ports: list[int] = remote_ports

        # Mapping of {remote_port: local_port}. A local port of 0 is a sentinel meaning
        # "find an available high port when the forward starts".
        self.local_ports: dict[int, int] = self._resolve_local_ports(local_port)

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

    def _resolve_local_ports(
        self, local_port: LocalPortType | list[LocalPortType]
    ) -> dict[int, int]:
        """Resolve the ``local_port`` argument into a ``{remote_port: local_port}`` mapping.

        A resolved local port of ``0`` is a sentinel meaning "find an available port when
        the forward starts".
        """
        if isinstance(local_port, list):
            if self._single:
                raise TypeError(
                    "local_port must be 'match', 'auto', an int or None "
                    "when forwarding a single port"
                )
            if len(local_port) != len(self.remote_ports):
                raise ValueError(
                    "local_port list must have the same length as remote_port"
                )
            specs: list[LocalPortType] = list(local_port)
        elif not self._single and isinstance(local_port, int):
            raise ValueError(
                "an int local_port is ambiguous when forwarding multiple ports; "
                "use 'match', 'auto', None or a list of local ports"
            )
        else:
            specs = [local_port] * len(self.remote_ports)

        mapping: dict[int, int] = {
            remote: self._resolve_single_local_port(remote, spec)
            for remote, spec in zip(self.remote_ports, specs, strict=True)
        }

        explicit = [port for port in mapping.values() if port != 0]
        if len(set(explicit)) != len(explicit):
            raise ValueError("local ports must be unique")
        return mapping

    @staticmethod
    def _resolve_single_local_port(remote: int, spec: LocalPortType) -> int:
        if spec == "match":
            return remote
        if spec == "auto" or spec is None:
            return 0
        if isinstance(spec, int):
            return spec
        raise TypeError("local_port must be 'match', 'auto', an int or None")

    @property
    def remote_port(self) -> int:
        """The remote port being forwarded (single-port forwards only)."""
        if not self._single:
            raise AttributeError(
                "remote_port is ambiguous for multi-port forwards, use remote_ports"
            )
        return self.remote_ports[0]

    @property
    def local_port(self) -> int:
        """The local port being listened on (single-port forwards only)."""
        if not self._single:
            raise AttributeError(
                "local_port is ambiguous for multi-port forwards, use local_ports"
            )
        return self.local_ports[self.remote_ports[0]]

    @local_port.setter
    def local_port(self, value: int) -> None:
        if not self._single:
            raise AttributeError(
                "local_port is ambiguous for multi-port forwards, use local_ports"
            )
        self.local_ports[self.remote_ports[0]] = value

    def _return_value(self) -> int | dict[int, int]:
        """The value yielded by the forward: an int for one port, a mapping for many."""
        if self._single:
            return self.local_ports[self.remote_ports[0]]
        return dict(self.local_ports)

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
            return self._return_value()

        started: asyncio.Future = self._loop.create_future()

        async def f():
            self._bg_future = self._loop.create_future()
            try:
                async with self as ports:
                    if not started.done():
                        started.set_result(ports)
                    await self._bg_future
            except Exception as e:
                # Surface start-up failures (e.g. a port that cannot be bound) to the
                # caller waiting on ``started`` instead of hanging forever.
                if not started.done():
                    started.set_exception(e)
                    return
                raise

        self._bg_task = self._loop.create_task(f())
        return await started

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
        """Start the port forward(s) and yield the local port or {remote: local} mapping."""
        # Resolve any "auto" (sentinel 0) local ports to concrete free ports, making sure
        # two auto ports don't collide with each other before they are bound.
        chosen: set[int] = {port for port in self.local_ports.values() if port != 0}
        for remote in self.remote_ports:
            if self.local_ports[remote] == 0:
                port = self._find_available_port(exclude=chosen)
                self.local_ports[remote] = port
                chosen.add(port)

        # Start one TCP server per (remote_port, bind address) pair.
        for remote in self.remote_ports:
            local = self.local_ports[remote]
            for address in self.address:
                server = await asyncio.start_server(
                    functools.partial(self._sync_sockets, remote_port=remote),
                    port=local,
                    host=address,
                )
                self.servers.append(server)

        try:
            for server in self.servers:
                await server.start_serving()
            yield self._return_value()

        finally:
            await self._close_servers()

    async def _close_servers(self) -> None:
        """Close all running TCP servers and wait for them to shut down."""
        # Detach the list first so a single sweep closes every server even if this runs
        # concurrently or is retried, and so we never mutate the list while iterating it.
        servers, self.servers = self.servers, []
        for server in servers:
            server.close()
        for server in servers:
            await server.wait_closed()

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
        """Connect to the Kubernetes portforward websocket for a single remote port."""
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

    async def _sync_sockets(self, reader, writer, remote_port: int) -> None:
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
                # Each websocket forwards a single remote port, so all data is sent on
                # channel 0 (the data channel) of that websocket.
                try:
                    await ws.send_bytes(b"\x00" + data)
                except ConnectionResetError as e:
                    raise ConnectionClosedError("Websocket closed") from e

    async def _ws_to_tcp(self, ws, writer) -> None:
        # Each websocket forwards a single remote port over channel 0 (data) and channel 1
        # (errors). The first frame seen on each channel is a port-number preamble.
        channels = []
        while True:
            message = await ws.receive_bytes()
            # Kubernetes portforward protocol prefixes all frames with a byte to represent
            # the channel. Channel 0 is rw for data and channel 1 is ro for errors.
            if message[0] not in channels:
                # First frame on a channel is the port-number preamble; record and skip it.
                channels.append(message[0])
            else:
                if message[0] % 2 == 1:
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

    def _find_available_port(self, exclude: set[int] | None = None):
        """Find a random port that is not in use on any of the given addresses.

        Args:
            exclude: Ports to treat as unavailable, e.g. ports already chosen for other
                forwards in this session but not yet bound.

        Returns:
            An available port number.
        """
        exclude = exclude or set()
        while True:
            port = random.randint(10000, 60000)
            if port in exclude:
                continue
            if not any(self._is_port_in_use(port, address) for address in self.address):
                return port
