"""Summary fixture module.

This module tests the pdoc.doc summary API.
"""

from __future__ import annotations

from typing import ClassVar

__all__ = [
    "Base",
    "Child",
    "greet",
    "async_greet",
    "VERSION",
    "ANNOTATED_NO_VALUE",
    "_PrivateInAll",
    "_hidden_by_tag",
]


class Base:
    """Base class."""

    base_attr: int = 0
    """An attribute on Base."""

    unannotated_attr = "no type"
    """An attribute without type annotation."""

    def base_method(self) -> str:
        """A method on Base."""
        return "base"


class Child(Base):
    """Child class inheriting from Base.

    This is the second paragraph of Child's docstring.
    """

    child_attr: str = "hello"
    """An attribute on Child."""

    class_var: ClassVar[int] = 10
    """A class variable."""

    _private_but_public: str = "visible"
    """@public
    This starts with underscore but is marked @public."""

    def __init__(self, value: int = 0):
        """Initialize Child with a value."""
        self.value = value

    def child_method(self) -> int:
        """A method on Child."""
        return 42


class _PrivateInAll:
    """A private-looking class that is in __all__."""

    pass


class _hidden_by_tag:
    """@private
    This class is hidden despite being in __all__."""

    pass


def greet(name: str) -> str:
    """Greet someone by name.

    Returns a greeting string.
    """
    return f"Hello, {name}!"


async def async_greet(name: str) -> str:
    """Asynchronously greet someone."""
    return f"Hello, {name}!"


VERSION: str = "1.0"
"""The current version."""

ANNOTATED_NO_VALUE: int
"""An annotated variable without a default value."""

_internal: int = 42
"""Not in __all__, should not appear in members at all."""
