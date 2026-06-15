from pathlib import Path
import types

import pytest

from pdoc import doc
from pdoc import doc_pyi

here = Path(__file__).parent.absolute()


def test_type_stub_mismatch():
    def foo_func():
        """I'm a func"""

    class foo_cls:
        """I'm a cls"""

    target = types.ModuleType("test")
    target.__dict__["foo"] = foo_func
    target.__dict__["__all__"] = ["foo"]

    stub = types.ModuleType("test")
    stub.__dict__["foo"] = foo_cls
    stub.__dict__["__all__"] = ["foo"]

    with pytest.warns(UserWarning, match="Error processing type stub"):
        doc_pyi._patch_doc(doc.Module(target), doc.Module(stub))


def test_invalid_stub_file(monkeypatch):
    monkeypatch.setattr(
        doc_pyi, "find_stub_file", lambda m: here / "import_err/err/__init__.py"
    )
    with pytest.warns(
        UserWarning, match=r"Error parsing type stubs[\s\S]+RuntimeError"
    ):
        _ = doc.Module(doc).members


def test_type_stub_overloads(monkeypatch):
    """A `.pyi` function with multiple `@overload`s exposes all of its signatures."""
    monkeypatch.syspath_prepend(str(here / "testdata"))
    doc_pyi.find_stub_file.cache_clear()

    mod = doc.Module.from_name("type_stubs")
    overloaded = mod.members["Class"].members["overloaded"]

    # All `@overload` variants from the stub are surfaced, in definition order.
    assert [str(sig) for sig in overloaded.overloads] == [
        "(self, x: int) -> int",
        "(self, x: str) -> str",
    ]
    # The canonical signature falls back to the first overload (used by search/repr).
    assert str(overloaded.signature) == "(self, x: int) -> int"
    # The `.py` docstring is preserved; the `@overload` helper docstring is dropped.
    assert overloaded.docstring == "An overloaded method."

    # Regular stub members keep their single signature and have no overloads.
    func = mod.members["func"]
    assert func.overloads == []
    assert str(func.signature) == "(x: str, y: Any, z: Iterable[str]) -> int"
    meth = mod.members["Class"].members["meth"]
    assert meth.overloads == []
    assert str(meth.signature) == "(self, y: bool) -> bool"

    # Variable annotations and stub docstring overrides remain intact.
    var = mod.members["var"]
    assert str(var.annotation) == "list[str]"
    assert var.docstring == "Docstring override from the .pyi file."
