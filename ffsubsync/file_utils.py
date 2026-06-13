# -*- coding: utf-8 -*-
import logging
import sys
import time
from io import BytesIO

from ffsubsync.constants import is_remote_url

logger = logging.getLogger(__name__)

# --------------- remote fetch tuning ---------------
_REMOTE_TIMEOUT_SECONDS = 30
_REMOTE_MAX_RETRIES = 3
_REMOTE_RETRY_BASE_DELAY_SECONDS = 1.0

# Process-wide URL content cache: url -> bytes.
# Avoids repeated downloads of the same remote subtitle within one run.
_url_content_cache = {}


def clear_url_cache():
    """Clear the in-process remote URL content cache."""
    _url_content_cache.clear()


def _fetch_remote(url, timeout=_REMOTE_TIMEOUT_SECONDS):
    """Download *url* with retry + timeout; return cached bytes on repeat calls."""
    if url in _url_content_cache:
        return _url_content_cache[url]

    import urllib.request
    from urllib.error import URLError
    import http.client

    req = urllib.request.Request(url, headers={"User-Agent": "ffsubsync"})

    last_exc = None
    for attempt in range(1, _REMOTE_MAX_RETRIES + 1):
        try:
            resp = urllib.request.urlopen(req, timeout=timeout)
            data = resp.read()
            _url_content_cache[url] = data
            return data
        except (URLError, http.client.HTTPException, OSError) as exc:
            last_exc = exc
            if attempt < _REMOTE_MAX_RETRIES:
                delay = _REMOTE_RETRY_BASE_DELAY_SECONDS * (2 ** (attempt - 1))
                logger.warning(
                    "Remote fetch %s failed (attempt %d/%d): %s; retrying in %.1fs",
                    url, attempt, _REMOTE_MAX_RETRIES, exc, delay,
                )
                time.sleep(delay)

    raise RuntimeError(
        "Failed to fetch remote subtitle {} after {} attempt(s): {}".format(
            url, _REMOTE_MAX_RETRIES, last_exc
        )
    )


class open_file:
    """
    Context manager that opens a filename and closes it on exit, but does
    nothing for file-like objects.  Remote URLs are fetched with a timeout,
    limited retries, and cached for the lifetime of the process.
    """

    def __init__(self, filename, *args, **kwargs) -> None:
        self.closing = kwargs.pop("closing", False)
        if filename is None:
            stream = sys.stdout if "w" in args else sys.stdin
            self.fh = open(stream.fileno(), *args, **kwargs)
        elif isinstance(filename, str) and is_remote_url(filename):
            data = _fetch_remote(filename)
            self.fh = BytesIO(data)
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
