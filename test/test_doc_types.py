import sys
import types
import typing
from typing import Annotated
from typing import ForwardRef
from typing import Literal

import pytest

from pdoc import doc_ast
from pdoc.doc_types import _eval_type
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


class TestEvalAnnotated:
    """Tests for _eval_type with typing.Annotated."""

    def test_basic(self):
        """Annotated with a simple base type is preserved."""
        t = Annotated[int, "metadata"]
        result = _eval_type(t, {}, {})
        assert typing.get_origin(result) is Annotated
        assert result.__args__ == (int,)
        assert result.__metadata__ == ("metadata",)

    def test_multiple_metadata(self):
        """Annotated with multiple metadata entries."""
        t = Annotated[int, "first", 42, ("tuple", "meta")]
        result = _eval_type(t, {}, {})
        assert result.__args__ == (int,)
        assert result.__metadata__ == ("first", 42, ("tuple", "meta"))

    def test_forward_ref_base(self):
        """ForwardRef in Annotated's base type is resolved."""
        t = Annotated[ForwardRef("int"), "meta"]
        result = _eval_type(t, {}, {})
        assert typing.get_origin(result) is Annotated
        assert result.__args__ == (int,)
        assert result.__metadata__ == ("meta",)

    def test_string_annotation(self):
        """String annotation of Annotated is evaluated."""
        t = "Annotated[int, 'meta']"
        result = _eval_type(t, {"Annotated": Annotated}, {})
        assert typing.get_origin(result) is Annotated
        assert result.__args__ == (int,)
        assert result.__metadata__ == ("meta",)

    def test_literal_inside(self):
        """Literal inside Annotated is preserved (not eval'd)."""
        t = Annotated[Literal["r", "w"], "file mode"]
        result = _eval_type(t, {}, {})
        assert typing.get_origin(result) is Annotated
        assert result.__args__ == (Literal["r", "w"],)
        assert result.__metadata__ == ("file mode",)

    def test_nested_in_generic(self):
        """Annotated nested inside a generic container."""
        t = list[Annotated[ForwardRef("int"), "positive"]]
        result = _eval_type(t, {}, {})
        assert result == list[Annotated[int, "positive"]]

    def test_metadata_not_evaluated(self):
        """Metadata in Annotated is NOT evaluated even if it looks like code."""
        t = Annotated[int, "SomeClass"]
        result = _eval_type(t, {}, {})
        assert result.__metadata__ == ("SomeClass",)

    def test_annotated_with_union(self):
        """Annotated wrapping a union type."""
        t = Annotated[int | str, "either"]
        result = _eval_type(t, {}, {})
        assert typing.get_origin(result) is Annotated
        assert result.__metadata__ == ("either",)

    def test_no_change_returns_same_object(self):
        """If no args change, the same object is returned."""
        t = Annotated[int, "meta"]
        result = _eval_type(t, {}, {})
        assert result is t


class TestRemoveTypingPrefix:
    """Tests for pdoc.doc._remove_typing_prefix."""

    def test_strips_typing_annotated(self):
        from pdoc.doc import _remove_typing_prefix

        assert (
            _remove_typing_prefix("list[typing.Annotated[int, 'meta']]")
            == "list[Annotated[int, 'meta']]"
        )

    def test_strips_typing_literal(self):
        from pdoc.doc import _remove_typing_prefix

        assert (
            _remove_typing_prefix("dict[str, typing.Literal['r']]")
            == "dict[str, Literal['r']]"
        )

    def test_multiple_occurrences(self):
        from pdoc.doc import _remove_typing_prefix

        assert (
            _remove_typing_prefix(
                "tuple[typing.Literal['a'], typing.Annotated[int, 'm']]"
            )
            == "tuple[Literal['a'], Annotated[int, 'm']]"
        )

    def test_no_prefix_unchanged(self):
        from pdoc.doc import _remove_typing_prefix

        assert (
            _remove_typing_prefix("Annotated[int, 'meta']")
            == "Annotated[int, 'meta']"
        )

    def test_top_level_typing_annotated(self):
        from pdoc.doc import _remove_typing_prefix

        assert (
            _remove_typing_prefix("typing.Annotated[int, 'meta']")
            == "Annotated[int, 'meta']"
        )

    def test_does_not_strip_unrelated(self):
        from pdoc.doc import _remove_typing_prefix

        assert (
            _remove_typing_prefix("my.typing.Annotated[int, 'm']")
            == "my.typing.Annotated[int, 'm']"
        )

