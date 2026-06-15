import sys
import types
import typing

import pytest

from pdoc import doc_ast
from pdoc.doc_types import safe_eval_type


@pytest.mark.parametrize(
    "typestr", ["totally_unknown_module", "!!!!", "html.unknown_attr"]
)
def test_eval_fail(typestr):
    a = types.ModuleType("a")
    with pytest.warns(UserWarning, match="Error parsing type annotation"):
        assert safe_eval_type(typestr, a.__dict__, None, a, "a") == typestr


def test_eval_fail2(monkeypatch):
    monkeypatch.setattr(
        doc_ast,
        "get_source",
        lambda _: "import typing\nif typing.TYPE_CHECKING:\n\traise RuntimeError()",
    )
    a = types.ModuleType("a")
    with pytest.warns(UserWarning, match="Failed to run TYPE_CHECKING code"):
        assert safe_eval_type("xyz", a.__dict__, None, a, "a") == "xyz"


def test_eval_fail3(monkeypatch):
    monkeypatch.setattr(
        doc_ast,
        "get_source",
        lambda _: "import typing\nif typing.TYPE_CHECKING:\n\tFooFn = typing.Callable[[],int]",
    )
    a = types.ModuleType("a")
    a.__dict__["typing"] = typing
    with pytest.warns(
        UserWarning,
        match="Error parsing type annotation .+ after evaluating TYPE_CHECKING blocks",
    ):
        assert safe_eval_type("FooFn[int]", a.__dict__, None, a, "a") == "FooFn[int]"


def test_eval_fail_import_nonexistent(monkeypatch):
    monkeypatch.setattr(
        doc_ast,
        "get_source",
        lambda _: "import typing\nif typing.TYPE_CHECKING:\n\timport nonexistent_module",
    )
    a = types.ModuleType("a")
    with pytest.warns(
        UserWarning, match="No module named 'nonexistent_module'|Import of xyz failed"
    ):
        assert safe_eval_type("xyz", a.__dict__, None, a, "a") == "xyz"


def test_recurse(monkeypatch):
    def get_source(mod):
        if mod == a:
            return "import typing\nif typing.TYPE_CHECKING:\n\tfrom b import Foo"
        else:
            return "import typing\nif typing.TYPE_CHECKING:\n\tfrom a import Foo"

    a = types.ModuleType("a")
    b = types.ModuleType("b")

    monkeypatch.setattr(doc_ast, "get_source", get_source)
    monkeypatch.setitem(sys.modules, "a", a)
    monkeypatch.setitem(sys.modules, "b", b)

    with pytest.warns(
        UserWarning, match="Recursion error when importing a|Import of xyz failed"
    ):
        assert safe_eval_type("xyz", a.__dict__, None, a, "a") == "xyz"


def test_eval_annotated_preserves_metadata():
    """typing.Annotated metadata must survive type resolution."""
    a = types.ModuleType("a")
    t = typing.Annotated[int, "a positive int"]
    r = safe_eval_type(t, a.__dict__, None, a, "a")
    assert typing.get_origin(r) is typing.Annotated
    assert typing.get_args(r)[0] is int
    assert r.__metadata__ == ("a positive int",)


def test_eval_annotated_forward_ref_resolves_inner():
    """The underlying type of Annotated is resolved (incl. forward refs) while
    the metadata is passed through untouched."""

    class Foo:
        pass

    a = types.ModuleType("a")
    a.__dict__.update({"typing": typing, "Foo": Foo})
    r = safe_eval_type("typing.Annotated[Foo, 'meta']", a.__dict__, None, a, "a.x")
    assert typing.get_origin(r) is typing.Annotated
    assert typing.get_args(r)[0] is Foo
    assert r.__metadata__ == ("meta",)


def test_eval_annotated_metadata_is_not_evaluated():
    """Metadata is opaque: a string that happens to look like a type must remain a
    plain string and must never be evaluated as a type annotation."""
    a = types.ModuleType("a")
    t = typing.Annotated[int, "list[int]"]
    r = safe_eval_type(t, a.__dict__, None, a, "a")
    assert r.__metadata__ == ("list[int]",)


def test_eval_annotated_nested_in_union():
    """Annotated nested inside a union keeps its metadata."""
    a = types.ModuleType("a")
    t = typing.Optional[typing.Annotated[int, "maybe"]]
    r = safe_eval_type(t, a.__dict__, None, a, "a")
    annotated = next(
        x for x in typing.get_args(r) if typing.get_origin(x) is typing.Annotated
    )
    assert annotated.__metadata__ == ("maybe",)


def test_eval_preserves_literal_union_and_forward_ref():
    """Regression guard: Literal, union, and bare forward-ref resolution are unchanged."""
    a = types.ModuleType("a")
    lit = typing.Literal["a", "b", 1]
    assert safe_eval_type(lit, a.__dict__, None, a, "a") == lit
    uni = typing.Union[int, str]
    assert safe_eval_type(uni, a.__dict__, None, a, "a") == uni
    a.__dict__["int"] = int
    assert safe_eval_type("int", a.__dict__, None, a, "a") is int
