from functools import cached_property

import pydantic

from pdoc import _pydantic
import pdoc.doc


def test_no_pydantic(monkeypatch):
    monkeypatch.setattr(_pydantic, "pydantic", None)

    assert not _pydantic.is_pydantic_model(pdoc.doc.Module)
    assert _pydantic.get_field_docstring(pdoc.doc.Module, "kind") is None
    assert _pydantic.default_value(pdoc.doc.Module, "kind", "module") == "module"
    assert _pydantic.get_field_info(pdoc.doc.Module, "kind") == {}


class ExampleModel(pydantic.BaseModel):
    id: int
    name: str = pydantic.Field(description="desc", default="Jane Doe")

    old_name: str = pydantic.Field(
        default="",
        description="Old field name",
        deprecated="Use name instead",
    )

    score: int = pydantic.Field(default=0, gt=0, le=100)

    tagged: str = pydantic.Field(
        default="tag",
        description="A tagged field",
        json_schema_extra={"note": "important", "example": "value"},
    )

    @pydantic.computed_field(description="computed")  # type: ignore[misc]
    @property
    def computed(self) -> str:
        return "computed_value"

    @pydantic.computed_field(description="cached")  # type: ignore[misc]
    @cached_property
    def cached(self) -> str:
        return "computed_value"

    @pydantic.computed_field(description="deprecated computed", deprecated="no longer needed")  # type: ignore[misc]
    @property
    def deprecated_computed(self) -> str:
        return "deprecated_value"


def test_with_pydantic(monkeypatch):
    assert _pydantic.is_pydantic_model(ExampleModel)
    assert _pydantic.get_field_docstring(ExampleModel, "name") == "desc"
    assert _pydantic.get_field_docstring(ExampleModel, "computed") == "computed"
    assert _pydantic.get_field_docstring(ExampleModel, "cached") == "cached"
    assert _pydantic.default_value(ExampleModel, "name", None) == "Jane Doe"

    assert not _pydantic.is_pydantic_model(pdoc.doc.Module)
    assert _pydantic.get_field_docstring(pdoc.doc.Module, "kind") is None
    assert _pydantic.default_value(pdoc.doc.Module, "kind", "module") == "module"


def test_get_field_info_deprecated():
    info = _pydantic.get_field_info(ExampleModel, "old_name")
    assert info["deprecated"] == "Use name instead"


def test_get_field_info_constraints():
    info = _pydantic.get_field_info(ExampleModel, "score")
    assert "constraints" in info
    assert any("Gt" in c for c in info["constraints"])
    assert any("Le" in c for c in info["constraints"])


def test_get_field_info_json_schema_extra():
    info = _pydantic.get_field_info(ExampleModel, "tagged")
    assert info["extra"] == {"note": "important", "example": "value"}


def test_get_field_info_computed_deprecated():
    info = _pydantic.get_field_info(ExampleModel, "deprecated_computed")
    assert info["deprecated"] == "no longer needed"


def test_get_field_info_non_pydantic():
    info = _pydantic.get_field_info(pdoc.doc.Module, "kind")
    assert info == {}


def test_get_field_info_plain_field():
    info = _pydantic.get_field_info(ExampleModel, "id")
    assert info == {}


def test_get_field_info_bool_deprecated():
    class M(pydantic.BaseModel):
        x: int = pydantic.Field(default=1, deprecated=True)

    info = _pydantic.get_field_info(M, "x")
    assert info["deprecated"] == "deprecated"
