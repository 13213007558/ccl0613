import asyncio
import datetime
import logging
import urllib.parse

import aiohttp.web

from kopf._cogs.configs import configuration
from kopf._cogs.structs import ephemera, ids
from kopf._core.actions import execution, lifecycles
from kopf._core.engines import activities
from kopf._core.intents import causes, registries

logger = logging.getLogger(__name__)

LOCALHOST: str = 'localhost'
HTTP_PORT: int = 80


async def health_reporter(
        endpoint: str,
        *,
        memo: ephemera.AnyMemo,
        indices: ephemera.Indices,
        registry: registries.OperatorRegistry,
        settings: configuration.OperatorSettings,
        ready_flag: asyncio.Event | None = None,  # used for testing
        cache_timeout: float | None = None,
) -> None:
    """
    Simple HTTP(S)/TCP server to report the operator's health to K8s probes.

    Runs forever until cancelled (which happens if any other root task
    is cancelled or fails). Once it stops responding for any reason,
    Kubernetes will assume the pod is not alive anymore, and will restart it.

    If *cache_timeout* is ``None`` (the default), probe results are cached
    for 10 seconds. If it is ``0``, caching is disabled and every probe
    request re-runs all handlers. Any positive value sets the cache
    duration in seconds.
    """
    probing_container: dict[ids.HandlerId, execution.Result] = {}
    probing_timestamp: datetime.datetime | None = None
    probing_max_age = datetime.timedelta(seconds=cache_timeout if cache_timeout is not None else 10.0)
    probing_lock = asyncio.Lock()

    async def get_health(
            request: aiohttp.web.Request,
    ) -> aiohttp.web.Response:
        nonlocal probing_container, probing_timestamp, probing_max_age, probing_lock

        # Recollect the data on-demand, and only if it is older than a reasonable caching period.
        # Protect against multiple parallel requests performing the same heavy activity.
        # If caching is disabled (max_age == 0), always re-run the handlers.
        now = datetime.datetime.now(datetime.timezone.utc)
        if probing_max_age == datetime.timedelta(0) or probing_timestamp is None or now - probing_timestamp >= probing_max_age:
            async with probing_lock:
                now = datetime.datetime.now(datetime.timezone.utc)
                if probing_max_age == datetime.timedelta(0) or probing_timestamp is None or now - probing_timestamp >= probing_max_age:

                    activity_results = await activities.run_activity(
                        lifecycle=lifecycles.all_at_once,
                        registry=registry,
                        settings=settings,
                        activity=causes.Activity.PROBE,
                        indices=indices,
                        memo=memo,
                    )
                    probing_container.clear()
                    probing_container |= activity_results
                    probing_timestamp = datetime.datetime.now(datetime.timezone.utc)

        return aiohttp.web.json_response(probing_container)

    parts = urllib.parse.urlsplit(endpoint)
    if parts.scheme == 'http':
        host = parts.hostname or LOCALHOST
        port = parts.port or HTTP_PORT
        path = parts.path
    else:
        raise Exception(f"Unsupported scheme: {endpoint}")

    app = aiohttp.web.Application()
    app.add_routes([aiohttp.web.get(path, get_health)])

    runner = aiohttp.web.AppRunner(app, handle_signals=False, shutdown_timeout=1.0)
    await runner.setup()

    site = aiohttp.web.TCPSite(runner, host, port)
    await site.start()

    # Log with the actual URL: normalised, with hostname/port set.
    url = urllib.parse.urlunsplit([parts.scheme, f'{host}:{port}', path, '', ''])
    logger.debug(f"Serving health status at {url}")
    if ready_flag is not None:
        ready_flag.set()

    try:
        # Sleep forever. No activity is needed.
        await asyncio.Event().wait()
    finally:
        # On any reason of exit, stop reporting the health.
        await asyncio.shield(runner.cleanup())
