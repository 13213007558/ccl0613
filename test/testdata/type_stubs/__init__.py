"""
This module has an accompanying .pyi file with type stubs.
"""

from ._utils import ImportedClass


def func(x, y):
    """A simple function."""


var = []
"""A simple variable."""


def overloaded_func(x):
    """An overloaded module-level function."""


class Class:
    attr = 42
    """An attribute"""

    def meth(self, y):
        """A simple method."""

    class Subclass:
        attr = "42"
        """An attribute"""

        def meth(self, y):
            """A simple method."""

    def no_type_annotation(self, z):
        """A method not present in the .pyi file."""

    def overloaded(self, x):
        """An overloaded method."""

    def multi_overload(self, x, flag=True):
        """A method with three overloads."""


__all__ = [
    "func",
    "var",
    "overloaded_func",
    "Class",
    "ImportedClass",
]
