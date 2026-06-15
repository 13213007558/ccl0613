import io
import os
from pathlib import Path
import socket
import sys
import threading

import pytest

from pdoc import extract
from pdoc import render
from pdoc import search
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


def test_search_index_caching(monkeypatch):
    """The search index is cached and only rebuilt when a module's mtime changes."""
    server = DocServer(("", 8080), specs=["dataclasses"], bind_and_activate=False)

    mtimes = {"dataclasses": 1.0}
    monkeypatch.setattr(extract, "module_mtime", lambda name: mtimes.get(name))

    builds = []
    monkeypatch.setattr(
        render, "search_index", lambda all_modules: builds.append(1) or "INDEX"
    )

    # The first request builds and caches the index.
    assert server.render_search_index() == "INDEX"
    assert len(builds) == 1

    # A second request with unchanged mtimes reuses the cache instead of rebuilding.
    assert server.render_search_index() == "INDEX"
    assert len(builds) == 1

    # When a module's mtime changes, the index is rebuilt exactly once.
    mtimes["dataclasses"] = 2.0
    assert server.render_search_index() == "INDEX"
    assert len(builds) == 2


def test_search_index_invalidated_on_change(monkeypatch, tmp_path):
    """Editing a module's source is reflected in a subsequently fetched search index."""
    # Force the uncompiled (raw JSON) index so identifiers appear verbatim, regardless of
    # whether Node.js is installed in the test environment.
    monkeypatch.setattr(search, "node_executable", lambda: None)

    monkeypatch.syspath_prepend(str(tmp_path))
    mod = tmp_path / "livemod.py"
    mod.write_text("def alpha_function():\n    pass\n")

    server = DocServer(("", 8080), specs=["livemod"], bind_and_activate=False)
    try:
        index = server.render_search_index()
        assert "alpha_function" in index
        assert "beta_function" not in index

        # Add a member and bump the mtime into the future so the change is detected even on
        # filesystems with coarse mtime resolution.
        mod.write_text(
            "def alpha_function():\n    pass\n\n\ndef beta_function():\n    pass\n"
        )
        future = mod.stat().st_mtime + 10
        os.utime(mod, (future, future))

        assert "beta_function" in server.render_search_index()
    finally:
        sys.modules.pop("livemod", None)
