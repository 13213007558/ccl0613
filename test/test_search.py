import json
from pathlib import Path
import shutil
import subprocess
import types

import pdoc.doc
from pdoc import search

here = Path(__file__).parent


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


def test_make_index_sections():
    """make_index should split a sectioned docstring into the object's intro plus
    one searchable entry per section, each linking to its own heading anchor."""
    mod = types.ModuleType("sectionmod")

    def foo():
        pass

    foo.__doc__ = (
        "Intro paragraph.\n\n"
        "###### Parameters\n\n"
        "- x: the value.\n\n"
        "###### Returns\n\n"
        "the answer.\n"
    )
    foo.__module__ = "sectionmod"
    foo.__qualname__ = "foo"
    mod.__dict__["foo"] = foo
    mod.__dict__["__all__"] = ["foo"]

    module = pdoc.doc.Module(mod)
    docs = search.make_index({"sectionmod": module}, lambda _: True, "markdown")

    # all elasticlunr refs must be unique
    refs = [d["fullname"] for d in docs]
    assert len(refs) == len(set(refs))
    by_ref = {d["fullname"]: d for d in docs}

    # the object entry keeps only the intro text before the first section
    obj = by_ref["sectionmod.foo"]
    assert obj["kind"] == "function"
    assert "Intro paragraph" in obj["doc"]
    assert "the answer" not in obj["doc"]
    assert "Parameters" not in obj["doc"]

    # each section becomes its own entry linking to its heading anchor
    sections = [d for d in docs if d["kind"] == "section"]
    assert [(s["anchor"], s["heading"]) for s in sections] == [
        ("foo/parameters", "Parameters"),
        ("foo/returns", "Returns"),
    ]
    returns = by_ref["sectionmod/foo/returns"]
    assert "the answer" in returns["doc"]
    assert returns["qualname"] == "foo"
    # the "/" in the ref guarantees it never collides with the object's dotted fullname
    assert "/" in returns["fullname"]
