from dataclasses import dataclass, field
from typing import Optional


class Foo:
    def __init__(self):
        self.no_docstring = 42
        self.with_docstring = 43
        """This is an attribute docstring."""


@dataclass
class DataclassWithPostInit:
    """A dataclass that sets extra attributes in __post_init__."""

    name: str
    """The name field."""

    def __post_init__(self):
        self.computed: str = self.name.upper()
        """Uppercased name, computed in __post_init__."""
        self.length: int = len(self.name)
        # plain assignment without docstring – still captured because annotated
        self._internal_flag: bool = True


class InitHelperExample:
    """Demonstrates init-helper methods whose attributes are documented."""

    def __init__(self):
        self.base_attr: int = 1
        """Set in __init__."""
        self._init_extra()
        self._setup_more()

    def _init_extra(self):
        self.extra: str = "hello"
        """Set by _init_extra helper."""
        # unannotated assignment in a helper – should NOT be documented
        self._temp = "skip me"

    def _setup_more(self):
        self.setup_value: float = 3.14
        """Set by _setup_more helper."""

    def business_method(self):
        """A regular business method – assignments here must not leak."""
        self.should_not_appear = "this is temporary"
        self.also_hidden: int = 999
