# no from __future__ import annotations!
"""A module exercising typing.Annotated in various positions."""
from typing import Annotated
from typing import Literal


class Foo:
    """A simple class used as a base type in Annotated."""

    pass


def greet(name: Annotated[str, "The user name"]) -> Annotated[str, "A greeting"]:
    """Return a greeting for *name*."""
    return f"Hello, {name}"


def multi(
    a: Annotated[int, "first", 42],
    b: Literal["r", "w"],
    c: int | str,
) -> Annotated[bool, "success flag"]:
    """A function mixing Annotated, Literal and union types."""
    raise NotImplementedError


def nested_generics(
    items: list[Annotated[int, "positive"]],
) -> dict[str, Annotated[int, "count"]]:
    """Annotated nested inside generic containers."""
    raise NotImplementedError


def annotated_literal(
    mode: Annotated[Literal["r", "w"], "file mode"],
) -> None:
    """Annotated wrapping a Literal."""
    raise NotImplementedError


def annotated_union(
    value: Annotated[int | str, "either type"],
) -> None:
    """Annotated wrapping a union."""
    raise NotImplementedError


x: Annotated[int, "positive integer"] = 5
"""A module-level variable with Annotated metadata."""

y: list[Annotated[str, "tag"]] = []
"""A module-level variable with Annotated nested in a generic."""
