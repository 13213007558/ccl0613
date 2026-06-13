# -*- coding: utf-8 -*-
import os
from io import BytesIO

import pytest

from ffsubsync.constants import is_remote_url
from ffsubsync.file_utils import (
    open_file,
    clear_url_cache,
    _REMOTE_MAX_RETRIES,
    _REMOTE_TIMEOUT_SECONDS,
)
from ffsubsync.ffsubsync import make_parser, validate_args, validate_file_permissions
from ffsubsync.subtitle_parser import GenericSubtitleParser

SAMPLE_SRT = b"""1
00:00:01,000 --> 00:00:02,000
Hello, world!

2
00:00:03,000 --> 00:00:04,000
Goodbye, world!
"""


@pytest.mark.parametrize(
    "path",
    [
        "http://example.com/video.mp4",
        "https://example.com/video.mp4",
        "rtmp://example.com/live/stream",
        "rtsp://example.com/live/stream",
        "ftp://example.com/video.mp4",
    ],
)
def test_is_remote_url_recognizes_supported_protocols(path):
    assert is_remote_url(path) is True


@pytest.mark.parametrize(
    "path",
    [
        None,
        "movie.mkv",
        "/abs/path/movie.mkv",
        "relative/movie.mkv",
        "C:\\videos\\movie.mkv",
        "ftps://example.com/video.mp4",  # not in the supported set
        "http.mkv",  # local file that merely starts with "http"
    ],
)
def test_is_remote_url_rejects_non_urls(path):
    assert is_remote_url(path) is False


def _args(reference, **overrides):
    args = make_parser().parse_args([reference])
    for key, value in overrides.items():
        setattr(args, key, value)
    return args


def test_validate_file_permissions_allows_remote_url():
    # A remote URL has no local file to stat; ffmpeg reads it directly, so
    # permission validation must not reject it.
    args = _args("https://example.com/video.mp4")
    validate_file_permissions(args)  # should not raise


def test_validate_file_permissions_still_rejects_unreadable_local_reference(tmp_path):
    missing = str(tmp_path / "does_not_exist.mkv")
    args = _args(missing)
    with pytest.raises(ValueError, match="read reference"):
        validate_file_permissions(args)


def test_validate_file_permissions_allows_existing_local_reference(tmp_path):
    existing = tmp_path / "movie.mkv"
    existing.write_bytes(b"")
    args = _args(str(existing))
    validate_file_permissions(args)  # should not raise


# guard against the helper accidentally being shadowed by os.path semantics
def test_remote_url_reference_is_not_treated_as_existing_path():
    assert not os.path.exists("https://example.com/video.mp4")


def _patch_urlopen(monkeypatch, payload):
    """Make urllib.request.urlopen return *payload* bytes, recording the request."""
    clear_url_cache()
    captured = {}

    def fake_urlopen(req, *args, **kwargs):
        captured["url"] = req.full_url
        captured["headers"] = req.headers
        captured["timeout"] = kwargs.get("timeout")
        return BytesIO(payload)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    return captured


def test_open_file_routes_remote_url_through_urlopen(monkeypatch):
    url = "https://example.com/subs.srt"
    captured = _patch_urlopen(monkeypatch, SAMPLE_SRT)
    with open_file(url, "rb") as f:
        data = f.read()
    assert data == SAMPLE_SRT
    assert captured["url"] == url
    # a User-Agent is set so picky servers don't reject the request
    assert any(k.lower() == "user-agent" for k in captured["headers"])


def test_open_file_still_reads_local_path(tmp_path):
    p = tmp_path / "subs.srt"
    p.write_bytes(SAMPLE_SRT)
    with open_file(str(p), "rb") as f:
        assert f.read() == SAMPLE_SRT


def test_parser_reads_remote_srt_reference(monkeypatch):
    _patch_urlopen(monkeypatch, SAMPLE_SRT)
    parser = GenericSubtitleParser()
    parser.fit("https://example.com/subs.srt")
    texts = [sub.content for sub in parser.subs_]
    assert texts == ["Hello, world!", "Goodbye, world!"]


def test_validate_args_skips_autodetect_for_remote_url(monkeypatch):
    # No -i given on a tty: local references trigger sibling-srt detection via
    # os.listdir; a remote URL has no listable directory, so detection is skipped
    # rather than crashing.
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    args = _args("https://example.com/video.mp4")
    validate_args(args)  # must not raise
    assert not args.srtin


# ---------------------------------------------------------------------------
# Timeout, retry, and caching tests
# ---------------------------------------------------------------------------


def test_remote_fetch_passes_timeout(monkeypatch):
    """urlopen should be called with the configured timeout."""
    captured = _patch_urlopen(monkeypatch, SAMPLE_SRT)
    with open_file("https://example.com/subs.srt", "rb") as f:
        f.read()
    assert captured["timeout"] == _REMOTE_TIMEOUT_SECONDS


def test_remote_fetch_retries_then_succeeds(monkeypatch):
    """Transient failures should be retried; a later success is returned."""
    clear_url_cache()
    call_count = {"n": 0}

    def flaky_urlopen(req, *args, **kwargs):
        call_count["n"] += 1
        if call_count["n"] < _REMOTE_MAX_RETRIES:
            from urllib.error import URLError
            raise URLError("transient network error")
        return BytesIO(SAMPLE_SRT)

    monkeypatch.setattr("urllib.request.urlopen", flaky_urlopen)
    monkeypatch.setattr("ffsubsync.file_utils.time.sleep", lambda *_: None)

    with open_file("https://example.com/subs.srt", "rb") as f:
        data = f.read()

    assert data == SAMPLE_SRT
    assert call_count["n"] == _REMOTE_MAX_RETRIES


def test_remote_fetch_raises_after_all_retries_exhausted(monkeypatch):
    """When every attempt fails, a RuntimeError with a clear message is raised."""
    clear_url_cache()

    def always_fail(req, *args, **kwargs):
        from urllib.error import URLError
        raise URLError("no route to host")

    monkeypatch.setattr("urllib.request.urlopen", always_fail)
    monkeypatch.setattr("ffsubsync.file_utils.time.sleep", lambda *_: None)

    with pytest.raises(RuntimeError, match="Failed to fetch remote subtitle"):
        with open_file("https://example.com/subs.srt", "rb") as f:
            f.read()


def test_remote_fetch_caches_same_url(monkeypatch):
    """A second read of the same URL must not hit the network again."""
    call_count = {"n": 0}

    def counting_urlopen(req, *args, **kwargs):
        call_count["n"] += 1
        return BytesIO(SAMPLE_SRT)

    _patch_urlopen(monkeypatch, SAMPLE_SRT)
    monkeypatch.setattr("urllib.request.urlopen", counting_urlopen)

    url = "https://example.com/cached.srt"
    with open_file(url, "rb") as f1:
        d1 = f1.read()
    with open_file(url, "rb") as f2:
        d2 = f2.read()

    assert d1 == d2 == SAMPLE_SRT
    assert call_count["n"] == 1, "second open_file must be served from cache"


def test_remote_cache_is_per_url(monkeypatch):
    """Different URLs are cached independently."""
    _patch_urlopen(monkeypatch, SAMPLE_SRT)
    fetched_urls = []

    def tracking_urlopen(req, *args, **kwargs):
        fetched_urls.append(req.full_url)
        return BytesIO(SAMPLE_SRT)

    monkeypatch.setattr("urllib.request.urlopen", tracking_urlopen)

    url_a = "https://example.com/a.srt"
    url_b = "https://example.com/b.srt"

    with open_file(url_a, "rb") as f:
        f.read()
    with open_file(url_b, "rb") as f:
        f.read()
    with open_file(url_a, "rb") as f:
        f.read()  # cached

    assert fetched_urls == [url_a, url_b]


def test_clear_url_cache_forces_refetch(monkeypatch):
    """clear_url_cache() should invalidate the cache so the next open re-fetches."""
    call_count = {"n": 0}

    def counting_urlopen(req, *args, **kwargs):
        call_count["n"] += 1
        return BytesIO(SAMPLE_SRT)

    _patch_urlopen(monkeypatch, SAMPLE_SRT)
    monkeypatch.setattr("urllib.request.urlopen", counting_urlopen)

    url = "https://example.com/evict.srt"
    with open_file(url, "rb") as f:
        f.read()
    assert call_count["n"] == 1

    clear_url_cache()

    with open_file(url, "rb") as f:
        f.read()
    assert call_count["n"] == 2


def test_remote_fetch_retry_uses_exponential_backoff(monkeypatch):
    """time.sleep should be called with increasing delays between retries."""
    clear_url_cache()
    sleep_delays = []

    def always_fail(req, *args, **kwargs):
        from urllib.error import URLError
        raise URLError("fail")

    monkeypatch.setattr("urllib.request.urlopen", always_fail)
    monkeypatch.setattr("ffsubsync.file_utils.time.sleep", lambda d: sleep_delays.append(d))

    with pytest.raises(RuntimeError):
        with open_file("https://example.com/subs.srt", "rb") as f:
            f.read()

    # _REMOTE_MAX_RETRIES - 1 sleeps (no sleep after the last failure)
    assert len(sleep_delays) == _REMOTE_MAX_RETRIES - 1
    # Each delay should be 2x the previous (exponential backoff from base 1.0s)
    for i in range(1, len(sleep_delays)):
        assert sleep_delays[i] == pytest.approx(sleep_delays[i - 1] * 2)


def test_local_file_unaffected_by_remote_cache(tmp_path):
    """Local file reads must never touch the URL cache or the network."""
    clear_url_cache()
    from ffsubsync.file_utils import _url_content_cache
    p = tmp_path / "local.srt"
    p.write_bytes(SAMPLE_SRT)

    with open_file(str(p), "rb") as f1:
        d1 = f1.read()
    with open_file(str(p), "rb") as f2:
        d2 = f2.read()

    assert d1 == d2 == SAMPLE_SRT
    # Local reads must not populate the URL cache
    assert len(_url_content_cache) == 0
