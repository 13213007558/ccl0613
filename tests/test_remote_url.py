# -*- coding: utf-8 -*-
import os
import sys
import urllib.error
from io import BytesIO

import pytest

from ffsubsync.constants import (
    DEFAULT_REMOTE_READ_RETRIES,
    DEFAULT_REMOTE_READ_TIMEOUT_SECONDS,
    is_remote_url,
)
from ffsubsync.file_utils import (
    _fetch_remote_content,
    clear_remote_content_cache,
    open_file,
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


@pytest.fixture(autouse=True)
def _isolate_remote_cache():
    # The remote-content cache lives for the whole process, so clear it around
    # every test to keep network stubs from leaking across tests.
    clear_remote_content_cache()
    yield
    clear_remote_content_cache()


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
    captured = {}

    def fake_urlopen(req, *args, **kwargs):
        captured["url"] = req.full_url
        captured["headers"] = req.headers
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


def _patch_urlopen_sequence(monkeypatch, behaviors):
    """Patch urlopen to walk through *behaviors*, one per call.

    Each behavior is either an Exception instance (raised) or bytes (returned
    wrapped in BytesIO). Once the list is exhausted the final behavior repeats,
    which is convenient for "always fails" cases (a single-element list).
    """
    state = {"count": 0, "timeouts": []}
    seq = list(behaviors)

    def fake_urlopen(req, *args, **kwargs):
        state["count"] += 1
        state["timeouts"].append(kwargs.get("timeout"))
        behavior = seq[min(state["count"] - 1, len(seq) - 1)]
        if isinstance(behavior, Exception):
            raise behavior
        return BytesIO(behavior)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    return state


def _no_sleep(monkeypatch):
    # Keep retry/backoff tests instant.
    monkeypatch.setattr("time.sleep", lambda *_, **__: None)


def test_open_file_passes_timeout_to_urlopen(monkeypatch):
    state = _patch_urlopen_sequence(monkeypatch, [SAMPLE_SRT])
    with open_file("https://example.com/subs.srt", "rb") as f:
        assert f.read() == SAMPLE_SRT
    # every attempt must be bounded by a timeout so a stalled socket can't hang
    assert state["timeouts"] == [DEFAULT_REMOTE_READ_TIMEOUT_SECONDS]


def test_remote_read_retries_transient_error_then_succeeds(monkeypatch):
    _no_sleep(monkeypatch)
    state = _patch_urlopen_sequence(
        monkeypatch,
        [urllib.error.URLError("reset"), urllib.error.URLError("reset"), SAMPLE_SRT],
    )
    data = _fetch_remote_content("https://example.com/subs.srt")
    assert data == SAMPLE_SRT
    assert state["count"] == 3  # two transient failures, then success


def test_remote_read_gives_up_after_exhausting_retries(monkeypatch):
    _no_sleep(monkeypatch)
    state = _patch_urlopen_sequence(monkeypatch, [urllib.error.URLError("down")])
    with pytest.raises(urllib.error.URLError):
        _fetch_remote_content("https://example.com/subs.srt")
    assert state["count"] == DEFAULT_REMOTE_READ_RETRIES + 1


def test_remote_read_does_not_retry_http_client_error(monkeypatch):
    _no_sleep(monkeypatch)
    err = urllib.error.HTTPError(
        "https://example.com/subs.srt", 404, "Not Found", None, None
    )
    state = _patch_urlopen_sequence(monkeypatch, [err])
    with pytest.raises(urllib.error.HTTPError):
        _fetch_remote_content("https://example.com/subs.srt")
    assert state["count"] == 1  # a 404 won't fix itself, so fail fast


def test_remote_read_retries_http_server_error_then_succeeds(monkeypatch):
    _no_sleep(monkeypatch)
    err = urllib.error.HTTPError(
        "https://example.com/subs.srt", 503, "Service Unavailable", None, None
    )
    state = _patch_urlopen_sequence(monkeypatch, [err, SAMPLE_SRT])
    data = _fetch_remote_content("https://example.com/subs.srt")
    assert data == SAMPLE_SRT
    assert state["count"] == 2  # 5xx is transient, so it is retried


def test_remote_content_cached_within_single_run(monkeypatch):
    url = "https://example.com/subs.srt"
    state = _patch_urlopen_sequence(monkeypatch, [SAMPLE_SRT])
    with open_file(url, "rb") as f:
        first = f.read()
    with open_file(url, "rb") as f:
        second = f.read()
    assert first == second == SAMPLE_SRT
    assert state["count"] == 1  # second read served from cache, no re-request


def test_remote_cache_shared_between_parser_and_open_file(monkeypatch):
    url = "https://example.com/subs.srt"
    state = _patch_urlopen_sequence(monkeypatch, [SAMPLE_SRT])
    GenericSubtitleParser().fit(url)
    with open_file(url, "rb") as f:
        f.read()
    assert state["count"] == 1  # parsing then re-reading the URL fetches once


def test_remote_cache_is_keyed_by_url(monkeypatch):
    state = _patch_urlopen_sequence(monkeypatch, [SAMPLE_SRT])
    with open_file("https://example.com/a.srt", "rb") as f:
        f.read()
    with open_file("https://example.com/b.srt", "rb") as f:
        f.read()
    assert state["count"] == 2  # distinct URLs are fetched independently


def test_clear_remote_content_cache_forces_refetch(monkeypatch):
    url = "https://example.com/subs.srt"
    state = _patch_urlopen_sequence(monkeypatch, [SAMPLE_SRT])
    with open_file(url, "rb") as f:
        f.read()
    clear_remote_content_cache()
    with open_file(url, "rb") as f:
        f.read()
    assert state["count"] == 2  # cache cleared, so it downloads again


def test_open_file_reads_stdin_without_touching_network(monkeypatch):
    # Passing None must keep reading from stdin and never be mistaken for a URL.
    r, w = os.pipe()
    os.write(w, SAMPLE_SRT)
    os.close(w)

    class _FakeStdin:
        def fileno(self):
            return r

    monkeypatch.setattr(sys, "stdin", _FakeStdin())
    state = _patch_urlopen_sequence(monkeypatch, [b"should-not-be-used"])
    with open_file(None, "rb") as f:
        assert f.read() == SAMPLE_SRT
    assert state["count"] == 0  # stdin path must not hit the network or cache
