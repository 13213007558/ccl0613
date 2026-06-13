from __future__ import annotations

from typing import Any, Type, TypeVar, cast, get_origin
from urllib.parse import urlparse

from deprecation import deprecated
from httpx import AsyncClient  # noqa: F401
from httpx import Client as BaseClient  # noqa: F401
from pydantic import BaseModel
from yarl import URL

from .version import __version__


class SyncClient(BaseClient):
    @deprecated(
        "1.0.2", "3.0.0", __version__, "Use `Client` from the httpx package instead"
    )
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)

    @deprecated(
        "1.0.2",
        "3.0.0",
        __version__,
        "Use `close` method from `Client` in the httpx package instead",
    )
    def aclose(self) -> None:
        self.close()


def sanitize_param(param: Any) -> str:
    param_str = str(param)
    reserved_chars = ",:()"
    if any(char in param_str for char in reserved_chars):
        return f'"{param_str}"'
    return param_str


def sanitize_pattern_param(pattern: str) -> str:
    return sanitize_param(pattern.replace("%", "*"))


def is_http_url(url: URL) -> bool:
    return url.scheme in {"https", "http"}


def validate_base_url(base_url: str) -> None:
    """Validate *base_url* while it is still a string.

    Raises ``ValueError`` with a descriptive message when the value is not a
    valid HTTP(S) URL.  This is called **before** converting to ``yarl.URL``
    so that users get a clear error at client-construction time instead of a
    cryptic failure later.
    """
    if not isinstance(base_url, str) or not base_url:
        raise ValueError(
            "base_url must be a non-empty string containing a valid HTTP or HTTPS URL"
        )
    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(
            f"base_url must start with 'http://' or 'https://', got {base_url!r}"
        )
    if not parsed.hostname:
        raise ValueError(
            f"base_url must include a hostname, got {base_url!r}"
        )


TBaseModel = TypeVar("TBaseModel", bound=BaseModel)


def model_validate_json(model: Type[TBaseModel], contents) -> TBaseModel:
    """Compatibility layer between pydantic 1 and 2 for parsing an instance
    of a BaseModel from varied"""
    try:
        # pydantic > 2
        return model.model_validate_json(contents)
    except AttributeError:
        # pydantic < 2
        return model.parse_raw(contents)
