import json
from pathlib import Path
import shutil
import subprocess

from pdoc import search
from pdoc.render_helpers import extract_sections
from pdoc.render_helpers import prefix_header_ids

here = Path(__file__).parent


def test_prefix_header_ids():
    html = '<h6 id="parameters">Parameters:</h6>'
    assert (
        prefix_header_ids(html, "MyClass.method")
        == '<h6 id="MyClass.method::parameters">Parameters:</h6>'
    )


def test_prefix_header_ids_empty_qualname():
    html = '<h6 id="parameters">Parameters:</h6>'
    assert prefix_header_ids(html, "") == html


def test_prefix_header_ids_multiple():
    html = (
        '<h6 id="arguments">Arguments:</h6><ul>...</ul>'
        '<h6 id="returns">Returns:</h6><blockquote>...</blockquote>'
    )
    result = prefix_header_ids(html, "foo")
    assert '<h6 id="foo::arguments">' in result
    assert '<h6 id="foo::returns">' in result


def test_prefix_header_ids_no_headers():
    html = "<p>No sections here.</p>"
    assert prefix_header_ids(html, "foo") == html


def test_extract_sections():
    html = (
        "<p>Preamble</p>"
        '<h6 id="parameters">Parameters:</h6><ul><li>x</li></ul>'
        '<h6 id="returns">Returns:</h6><blockquote>stuff</blockquote>'
    )
    sections = extract_sections(html)
    assert len(sections) == 2
    assert sections[0][0] == "parameters"
    assert sections[0][1] == "Parameters:"
    assert "<ul>" in sections[0][2]
    assert sections[1][0] == "returns"
    assert sections[1][1] == "Returns:"
    assert "<blockquote>" in sections[1][2]


def test_extract_sections_no_headers():
    assert extract_sections("<p>Just a paragraph.</p>") == []


def test_extract_sections_empty_content_skipped():
    html = '<h6 id="empty">Empty:</h6>'
    # No content after the header
    sections = extract_sections(html)
    assert sections == []


def test_node_executable(monkeypatch):
    monkeypatch.setattr(
        shutil, "which", lambda x: "/usr/bin/nodejs" if x == "nodejs" else None
    )
    search.node_executable.cache_clear()
    assert search.node_executable() == "nodejs"

    monkeypatch.setattr(
        shutil, "which", lambda x: "/usr/bin/node" if x == "node" else None
    )
    search.node_executable.cache_clear()
    assert search.node_executable() == "node"

    monkeypatch.setattr(shutil, "which", lambda _: None)
    search.node_executable.cache_clear()
    assert search.node_executable() is None


def test_precompile_index(monkeypatch, capsys):
    docs = [
        {
            "fullname": "test.Test",
            "modulename": "test",
            "qualname": "Test",
            "type": "class",
            "doc": "a" * 3 * 1024 * 1024,  # we only warn if index size is meaningful.
        }
    ]
    raw = json.dumps(docs)
    compile_js = here / ".." / "pdoc" / "templates" / "build-search-index.js"

    monkeypatch.setattr(subprocess, "check_output", lambda *_, **__: '{"foo": 42}')
    monkeypatch.setattr(search, "node_executable", lambda: "nodejs")
    assert (
        search.precompile_index(docs, compile_js)
        == '{"foo": 42, "_isPrebuiltIndex": true}'
    )

    monkeypatch.setattr(search, "node_executable", lambda: None)
    assert search.precompile_index(docs, compile_js) == raw

    def _raise(*_, **__):
        raise subprocess.CalledProcessError(-1, ["cmd"], b"nodejs error")

    monkeypatch.setattr(search, "node_executable", lambda: "node")
    monkeypatch.setattr(subprocess, "check_output", _raise)
    assert search.precompile_index(docs, compile_js) == raw
    out = capsys.readouterr().out
    assert "pdoc failed to precompile the search index" in out
    assert "Node.js Output" in out
