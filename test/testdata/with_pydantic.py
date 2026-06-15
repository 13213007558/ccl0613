"""
A small example with Pydantic entities.
"""

import pydantic


class Foo(pydantic.BaseModel):
    """Foo class documentation."""

    model_config = pydantic.ConfigDict(
        use_attribute_docstrings=True,
    )

    a: int = pydantic.Field(default=1, description="Docstring for a")

    b: int = 2
    """Docstring for b."""

    old_field: str = pydantic.Field(
        default="legacy",
        description="This field is deprecated.",
        deprecated="Use 'a' instead.",
    )

    score: int = pydantic.Field(default=50, gt=0, le=100, description="A score between 1 and 100.")

    tagged: str = pydantic.Field(
        default="tag",
        description="A tagged field.",
        json_schema_extra={"note": "This is important", "example": "my-tag"},
    )

    @pydantic.computed_field(description="A deprecated computed field.", deprecated="No longer needed.")  # type: ignore[misc]
    @property
    def legacy_value(self) -> str:
        return "legacy"
