# -*- coding: utf-8 -*-
import io
import socket
import sys
import time
import urllib.error
import urllib.request
from typing import Dict

from ffsubsync.constants import (
    DEFAULT_REMOTE_READ_BACKOFF_SECONDS,
    DEFAULT_REMOTE_READ_RETRIES,
    DEFAULT_REMOTE_READ_TIMEOUT_SECONDS,
    is_remote_url,
)

# Network errors that represent transient jitter rather than a permanent
# failure, so retrying the request has a chance of succeeding.
_TRANSIENT_NETWORK_ERRORS = (
    urllib.error.URLError,
    socket.timeout,
    TimeoutError,
    ConnectionError,
)

# Process-wide cache mapping a remote URL to its raw bytes. Reading the same
# reference URL more than once in a single run (e.g. the reference is parsed in
# more than one place) reuses the first download instead of hitting the network
# again.
_REMOTE_CONTENT_CACHE: Dict[str, bytes] = {}


def clear_remote_content_cache() -> None:
    """Forget all cached remote content. Primarily useful for tests."""
    _REMOTE_CONTENT_CACHE.clear()


def _is_retryable_url_error(exc: Exception) -> bool:
    """Whether *exc* raised by urlopen is worth retrying.

    Connection-level failures and timeouts are treated as transient. HTTP
    errors are only retried for 5xx (server) and 429 (rate limit); 4xx client
    errors such as 404/403 will not fix themselves, so they fail fast.
    """
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code >= 500 or exc.code == 429
    return True


def _fetch_remote_content(
    url: str,
    timeout: float = DEFAULT_REMOTE_READ_TIMEOUT_SECONDS,
    retries: int = DEFAULT_REMOTE_READ_RETRIES,
    backoff: float = DEFAULT_REMOTE_READ_BACKOFF_SECONDS,
) -> bytes:
    """Read *url* into bytes with a timeout, limited retries, and caching.

    The first successful read is cached for the lifetime of the process so the
    same URL is never downloaded twice in a single run.
    """
    cached = _REMOTE_CONTENT_CACHE.get(url)
    if cached is not None:
        return cached
    req = urllib.request.Request(url, headers={"User-Agent": "ffsubsync"})
    last_exc = None
    for attempt in range(retries + 1):
        try:
            resp = urllib.request.urlopen(req, timeout=timeout)
            try:
                data = resp.read()
            finally:
                resp.close()
        except _TRANSIENT_NETWORK_ERRORS as exc:
            last_exc = exc
            if attempt >= retries or not _is_retryable_url_error(exc):
                raise
            time.sleep(backoff * (2 ** attempt))
        else:
            _REMOTE_CONTENT_CACHE[url] = data
            return data
    # The loop body always returns on success or raises on the final attempt,
    # so this is unreachable; it exists only to satisfy type checkers.
    assert last_exc is not None
    raise last_exc


class open_file:
    """
    Context manager that opens a filename and closes it on exit, but does
    nothing for file-like objects.
    """

    def __init__(self, filename, *args, **kwargs) -> None:
        self.closing = kwargs.pop("closing", False)
        if filename is None:
            stream = sys.stdout if "w" in args else sys.stdin
            self.fh = open(stream.fileno(), *args, **kwargs)
        elif isinstance(filename, str) and is_remote_url(filename):
            self.fh = io.BytesIO(_fetch_remote_content(filename))
            self.closing = True
        elif isinstance(filename, str):
            self.fh = open(filename, *args, **kwargs)
            self.closing = True
        else:
            self.fh = filename

    def __enter__(self):
        return self.fh

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.closing:
            self.fh.close()

        return False
