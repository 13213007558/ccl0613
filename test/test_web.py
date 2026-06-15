import io
from pathlib import Path
import socket
import threading

import pytest

from pdoc import extract
from pdoc.web import DocHandler
from pdoc.web import DocServer

here = Path(__file__).parent


class ReadResponse(threading.Thread):
    def __init__(self, sock):
        super().__init__()
        self.sock = sock
        self.data = io.BytesIO()

    def run(self) -> None:
        while True:
            data = self.sock.recv(65536)
            if data:
                self.data.write(data)
            else:
                return


def handle_request(data: bytes) -> bytes:
    server = DocServer(
        ("", 8080),
        specs=[
            "dataclasses",
            str(here / "testdata" / "import_err_simple.py"),
            "jinja2",
            "!jinja2.",
        ],
        bind_and_activate=False,
    )
    a, b = socket.socketpair()
    b.send(data)
    t = ReadResponse(b)
    t.start()
    # noinspection PyTypeChecker
    DocHandler(a, ("127.0.0.1", 54321), server)  # type: ignore
    a.close()
    t.join()
    return t.data.getvalue()


def handle_request_with_server(server: DocServer, data: bytes) -> bytes:
    """Like handle_request but uses a pre-existing DocServer instance."""
    a, b = socket.socketpair()
    b.send(data)
    t = ReadResponse(b)
    t.start()
    # noinspection PyTypeChecker
    DocHandler(a, ("127.0.0.1", 54321), server)  # type: ignore
    a.close()
    t.join()
    return t.data.getvalue()


def test_head_index():
    assert b"200 OK" in handle_request(b"HEAD / HTTP/1.1\r\n\r\n")


def test_get_index():
    assert b'<a href="dataclasses.html">' in handle_request(b"GET / HTTP/1.1\r\n\r\n")


def test_get_search_json():
    with pytest.warns(UserWarning, match="Error importing 'import_err_simple'"):
        assert b'"dataclasses.is_dataclass"' in handle_request(
            b"GET /search.js HTTP/1.1\r\n\r\n"
        )


def test_get_module():
    assert b"make_dataclass" in handle_request(
        b"GET /dataclasses.html HTTP/1.1\r\n\r\n"
    )


def test_get_module_url_escape_sequences():
    assert b"make_dataclass" in handle_request(
        b"GET /%64atac%6Ca%73se%73.html HTTP/1.1\r\n\r\n"
    )


def test_get_dependency():
    assert b"a template engine written in pure Python" in handle_request(
        b"GET /jinja2.html HTTP/1.1\r\n\r\n"
    )


def test_get_module_err():
    assert b"I fail on import" in handle_request(
        b"GET /import_err_simple.html HTTP/1.1\r\n\r\n"
    )


def test_get_module_mtime():
    assert float(
        handle_request(b"GET /dataclasses.html?mtime=1 HTTP/1.1\r\n\r\n")
        .splitlines()[-1]
        .decode()
    )


def test_get_unknown():
    assert b"404 Not Found" in handle_request(b"GET /unknown HTTP/1.1\r\n\r\n")


def test_get_not_normalized():
    assert b"Not Found: Please normalize all module separators" in handle_request(
        b"GET /module.submodule HTTP/1.1\r\n\r\n"
    )


def test_search_index_cached_when_mtime_unchanged():
    """render_search_index() returns the same cached object on repeated calls
    as long as no module source file has changed."""
    server = DocServer(
        ("", 8080),
        specs=["dataclasses"],
        bind_and_activate=False,
    )
    result1 = server.render_search_index()
    result2 = server.render_search_index()
    assert result1 is result2


def test_search_index_rebuilds_on_mtime_change(monkeypatch):
    """render_search_index() rebuilds the index when module mtimes change."""
    server = DocServer(
        ("", 8080),
        specs=["dataclasses"],
        bind_and_activate=False,
    )

    original_mtime = extract.module_mtime

    def mock_mtime(name, _real=original_mtime):
        t = _real(name)
        if t is not None:
            return t + 100.0
        return t

    result1 = server.render_search_index()

    monkeypatch.setattr(extract, "module_mtime", mock_mtime)
    result2 = server.render_search_index()
    assert result1 is not result2

    # Calling again with the same (mocked) mtime should hit the cache.
    result3 = server.render_search_index()
    assert result2 is result3


def test_search_js_cache_buster_in_module_page():
    """Module pages embed a ?v=<mtime> cache-buster on the search.js URL."""
    response = handle_request(b"GET /dataclasses.html HTTP/1.1\r\n\r\n")
    assert b"search.js?v=" in response


def test_search_js_cache_buster_in_index_page():
    """Index page embeds a ?v=<mtime> cache-buster on the search.js URL."""
    response = handle_request(b"GET / HTTP/1.1\r\n\r\n")
    assert b"search.js?v=" in response


def test_search_js_endpoint_ignores_query_string():
    """/search.js returns 200 even with a ?v= cache-buster query parameter."""
    response = handle_request(b"GET /search.js?v=1234.5 HTTP/1.1\r\n\r\n")
    assert b"200 OK" in response
    assert b"application/javascript" in response


def test_search_js_rebuilds_across_requests(monkeypatch):
    """/search.js rebuilds the index when module mtimes change between requests."""
    server = DocServer(
        ("", 8080),
        specs=["dataclasses"],
        bind_and_activate=False,
    )

    resp1 = handle_request_with_server(server, b"GET /search.js HTTP/1.1\r\n\r\n")
    assert b"200 OK" in resp1
    cached_after_first = server._cached_search_index
    mtime_after_first = server._cached_mtime

    # Bump all mtimes so the server sees a change.
    original_mtime = extract.module_mtime

    def mock_mtime(name, _real=original_mtime):
        t = _real(name)
        if t is not None:
            return t + 200.0
        return t

    monkeypatch.setattr(extract, "module_mtime", mock_mtime)
    resp2 = handle_request_with_server(server, b"GET /search.js HTTP/1.1\r\n\r\n")
    assert b"200 OK" in resp2

    # The server rebuilt the index (new string object) and updated its
    # cached mtime.
    assert server._cached_search_index is not cached_after_first
    assert server._cached_mtime != mtime_after_first
