"""Python templates module."""

from ...core.module import Module
from ...core.registry import registry
from ...core.validation import PythonValidator


class PythonModule(Module):
    """Python templates module."""

    name = "python"
    description = "Manage Python project and automation templates"
    kind_validator_class = PythonValidator


registry.register(PythonModule)
