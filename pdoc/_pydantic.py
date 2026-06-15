"""Work with Pydantic models."""

from __future__ import annotations

import types
from typing import Any
from typing import TypeAlias
from typing import TypeGuard

try:
    import pydantic
except ImportError:  # pragma: no cover
    pydantic = None  # type: ignore

ClassOrModule: TypeAlias = type | types.ModuleType
"""Type alias for the type of `Namespace.obj`."""

IGNORED_FIELDS: frozenset[str] = frozenset(
    (["__fields__"] + list(pydantic.BaseModel.__dict__.keys()))
    if pydantic is not None
    else []
)
"""Fields to ignore when generating docs, e.g. those that emit deprecation
warnings or that are not relevant to users of BaseModel-derived classes."""


def is_pydantic_model(obj: ClassOrModule) -> TypeGuard[pydantic.BaseModel]:
    """Returns whether an object is a Pydantic model."""
    if pydantic is None:  # pragma: no cover
        # classes that subclass pydantic.BaseModel can only be instantiated if pydantic is importable
        # => if we cannot import pydantic, the passed object cannot be a subclass of BaseModel.
        return False

    return isinstance(obj, type) and issubclass(obj, pydantic.BaseModel)


def default_value(parent: ClassOrModule, name: str, obj: Any) -> Any:
    """Determine the default value of obj.

    For pydantic BaseModels, extract the default value from field metadata.
    For all other objects, return `obj` as-is.
    """
    if is_pydantic_model(parent):
        pydantic_fields = parent.__pydantic_fields__
        return pydantic_fields[name].default if name in pydantic_fields else obj

    return obj


def get_field_docstring(parent: ClassOrModule, field_name: str) -> str | None:
    if is_pydantic_model(parent):
        if field := parent.__pydantic_fields__.get(field_name, None):
            return field.description
        if computed := parent.__pydantic_computed_fields__.get(field_name, None):
            return computed.description
    return None


def get_field_info(parent: ClassOrModule, field_name: str) -> dict[str, Any]:
    """Extract displayable pydantic v2 field metadata.

    Returns a dict with optional keys:
    - "deprecated": str | None (deprecation message)
    - "extra": dict | None (json_schema_extra if it's a dict)
    - "constraints": list[str] (human-readable constraint representations)

    Returns {} for non-pydantic classes or fields with no extra metadata.
    """
    if not is_pydantic_model(parent):
        return {}

    # Look up in regular fields first, then computed fields.
    field_info: Any = None
    if field_name in parent.__pydantic_fields__:
        field_info = parent.__pydantic_fields__[field_name]
    elif field_name in parent.__pydantic_computed_fields__:
        field_info = parent.__pydantic_computed_fields__[field_name]

    if field_info is None:
        return {}

    result: dict[str, Any] = {}

    # Deprecation: use deprecation_message which normalizes bool/str/None → str | None.
    deprecation_message = getattr(field_info, "deprecation_message", None)
    if deprecation_message:
        result["deprecated"] = deprecation_message

    # json_schema_extra: only display if it's a dict (not a callable).
    extra = getattr(field_info, "json_schema_extra", None)
    if extra is not None and isinstance(extra, dict):
        result["extra"] = extra

    # Validation constraints from metadata (e.g. Gt, Le, MinLen, MaxLen, Pattern).
    metadata = getattr(field_info, "metadata", None)
    if metadata:
        constraints = [repr(m) for m in metadata]
        if constraints:
            result["constraints"] = constraints

    return result
