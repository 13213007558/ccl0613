"""Bash templates module."""

from ...core.module import Module
from ...core.registry import registry
from ...core.validation.kind_validators import BashValidator


class BashModule(Module):
    """Bash templates module."""

    name = "bash"
    description = "Manage Bash script and automation templates"
    kind_validator_class = BashValidator


registry.register(BashModule)
