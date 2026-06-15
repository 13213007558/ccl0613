from pathlib import Path
import sys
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


def test_extract_overload_signatures(tmp_path):
    """Test that @overload signatures are correctly extracted from a .pyi AST."""
    pyi_content = '''\
from typing import overload

@overload
def func(x: int) -> int: ...
@overload
def func(x: str) -> str: ...

class Cls:
    @overload
    def method(self, a: int, b: str = "hello") -> bool: ...
    @overload
    def method(self, a: str) -> bool: ...
'''
    pyi_file = tmp_path / "test_stub.pyi"
    pyi_file.write_text(pyi_content)

    # Create a minimal stub module with the needed types
    stub_mod = types.ModuleType("test_stub")
    stub_mod.__dict__["overload"] = __import__("typing").overload

    overloads = doc_pyi._extract_overload_signatures(pyi_file, stub_mod)

    # Module-level function
    assert "func" in overloads
    assert len(overloads["func"]) == 2
    sig1, sig2 = overloads["func"]
    assert str(sig1) == "(x: int) -> int"
    assert str(sig2) == "(x: str) -> str"

    # Class method
    assert "Cls.method" in overloads
    assert len(overloads["Cls.method"]) == 2
    sig1, sig2 = overloads["Cls.method"]
    # Default values from stubs are not evaluated, so they don't appear in the signature
    assert str(sig1) == "(self, a: int, b: str) -> bool"
    assert str(sig2) == "(self, a: str) -> bool"


def test_extract_overload_typing_qualified(tmp_path):
    """Test that @typing.overload (qualified) is also recognized."""
    pyi_content = '''\
import typing

@typing.overload
def func(x: int) -> int: ...
@typing.overload
def func(x: str) -> str: ...
'''
    pyi_file = tmp_path / "test_stub.pyi"
    pyi_file.write_text(pyi_content)

    stub_mod = types.ModuleType("test_stub")
    stub_mod.__dict__["typing"] = __import__("typing")

    overloads = doc_pyi._extract_overload_signatures(pyi_file, stub_mod)
    assert "func" in overloads
    assert len(overloads["func"]) == 2


def test_extract_overload_no_overloads(tmp_path):
    """Test that non-overloaded functions are not included."""
    pyi_content = '''\
def func(x: int) -> int: ...
'''
    pyi_file = tmp_path / "test_stub.pyi"
    pyi_file.write_text(pyi_content)

    stub_mod = types.ModuleType("test_stub")
    overloads = doc_pyi._extract_overload_signatures(pyi_file, stub_mod)
    assert overloads == {}


def test_overloaded_function_repr(monkeypatch):
    """Test that overloaded functions show all signatures in repr."""
    testdata = str(here / "testdata")
    monkeypatch.syspath_prepend(testdata)
    mod = doc.Module.from_name("type_stubs")
    overloaded_func = mod.members.get("overloaded_func")
    assert overloaded_func is not None
    assert isinstance(overloaded_func, doc.Function)
    assert len(overloaded_func.overloads) == 2
    r = repr(overloaded_func)
    assert "(x: int) -> int" in r
    assert "(x: str) -> str" in r


def test_overloaded_method_repr(monkeypatch):
    """Test that overloaded methods show all signatures in repr."""
    testdata = str(here / "testdata")
    monkeypatch.syspath_prepend(testdata)
    mod = doc.Module.from_name("type_stubs")
    cls = mod.members.get("Class")
    assert isinstance(cls, doc.Class)
    overloaded = cls.members.get("overloaded")
    assert overloaded is not None
    assert isinstance(overloaded, doc.Function)
    assert len(overloaded.overloads) == 2
    r = repr(overloaded)
    assert "(self, x: int) -> int" in r
    assert "(self, x: str) -> str" in r


def test_multi_overload(monkeypatch):
    """Test that methods with 3+ overloads are handled correctly."""
    testdata = str(here / "testdata")
    monkeypatch.syspath_prepend(testdata)
    mod = doc.Module.from_name("type_stubs")
    cls = mod.members.get("Class")
    assert isinstance(cls, doc.Class)
    multi = cls.members.get("multi_overload")
    assert multi is not None
    assert isinstance(multi, doc.Function)
    assert len(multi.overloads) == 3
    r = repr(multi)
    assert "(self, x: int) -> int" in r
    assert "(self, x: str) -> str" in r
    assert "(self, x: bytes, flag: bool" in r
