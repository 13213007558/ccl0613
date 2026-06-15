from __future__ import annotations

import os
import platform
import sys
import urllib.parse
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from mkdocstrings._internal.plugin import MkdocstringsPlugin


@dataclass
class _Variable:
    """Dataclass describing an environment variable."""

    name: str
    """Variable name."""
    value: str
    """Variable value."""


@dataclass
class _Package:
    """Dataclass describing a Python package."""

    name: str
    """Package name."""
    version: str
    """Package version."""


@dataclass
class _Environment:
    """Dataclass to store environment information."""

    interpreter_name: str
    """Python interpreter name."""
    interpreter_version: str
    """Python interpreter version."""
    interpreter_path: str
    """Path to Python executable."""
    platform: str
    """Operating System."""
    packages: list[_Package]
    """Installed packages."""
    variables: list[_Variable]
    """Environment variables."""


@dataclass
class _HandlerSummary:
    """Summary of an initialized handler."""

    name: str
    """Handler name."""
    theme: str
    """Selected theme."""
    fallback_theme: str
    """Fallback theme, if any."""
    inventory_enabled: bool
    """Whether this handler contributes to the object inventory."""
    template_paths: list[str]
    """Sanitized template search paths (relative fragments only)."""


@dataclass
class DebugSnapshot:
    """A point-in-time diagnostic snapshot of mkdocstrings state.

    Designed to be pasted into bug reports. Sensitive values such as
    authentication credentials embedded in URLs, environment variable
    contents, and absolute local file-system paths are redacted.
    """

    mkdocstrings_version: str
    """Installed mkdocstrings version."""
    platform: str
    """Operating system identifier."""
    python_implementation: str
    """Python interpreter name (e.g. ``cpython``)."""
    python_version: str
    """Python interpreter version string."""
    plugin_enabled: bool
    """Whether the mkdocstrings plugin is enabled."""
    default_handler: str
    """Name of the default handler."""
    inventory_enabled: bool | None
    """Whether inventory creation is enabled (``None`` means auto-detect)."""
    locale: str | None
    """Configured locale, if any."""
    theme: str
    """MkDocs theme name."""
    markdown_extensions: list[str]
    """Names of configured Markdown extensions."""
    handlers: list[_HandlerSummary]
    """Summaries of the handlers that have been initialized so far."""
    inventory_count: int
    """Number of entries currently in the objects inventory."""
    env_variable_names: list[str]
    """Names (only) of relevant environment variables — values are not captured."""

    def format(self) -> str:
        """Format this snapshot as a Markdown string suitable for issue reports.

        Returns:
            A Markdown-formatted string.
        """
        return _format_snapshot(self)


def _interpreter_name_version() -> tuple[str, str]:
    if hasattr(sys, "implementation"):
        impl = sys.implementation.version
        version = f"{impl.major}.{impl.minor}.{impl.micro}"
        kind = impl.releaselevel
        if kind != "final":
            version += kind[0] + str(impl.serial)
        return sys.implementation.name, version
    return "", "0.0.0"


def _get_version(dist: str = "mkdocstrings") -> str:
    """Get version of the given distribution.

    Parameters:
        dist: A distribution name.

    Returns:
        A version number.
    """
    try:
        return metadata.version(dist)
    except metadata.PackageNotFoundError:
        return "0.0.0"


def _get_debug_info() -> _Environment:
    """Get debug/environment information.

    Returns:
        Environment information.
    """
    py_name, py_version = _interpreter_name_version()
    packages = ["mkdocstrings"]
    variables = ["PYTHONPATH", *[var for var in os.environ if var.startswith("MKDOCSTRINGS")]]
    return _Environment(
        interpreter_name=py_name,
        interpreter_version=py_version,
        interpreter_path=sys.executable,
        platform=platform.platform(),
        variables=[_Variable(var, val) for var in variables if (val := os.getenv(var))],
        packages=[_Package(pkg, _get_version(pkg)) for pkg in packages],
    )


def _print_debug_info() -> None:
    """Print debug/environment information."""
    info = _get_debug_info()
    print(f"- __System__: {info.platform}")
    print(f"- __Python__: {info.interpreter_name} {info.interpreter_version} ({info.interpreter_path})")
    print("- __Environment variables__:")
    for var in info.variables:
        print(f"  - `{var.name}`: `{var.value}`")
    print("- __Installed packages__:")
    for pkg in info.packages:
        print(f"  - `{pkg.name}` v{pkg.version}")


# ---------------------------------------------------------------------------
# Snapshot helpers
# ---------------------------------------------------------------------------

def _redact_url(url: str) -> str:
    """Strip credentials from a URL, replacing userinfo with ``<redacted>``.

    Parameters:
        url: The URL to sanitize.

    Returns:
        The URL with any embedded credentials replaced.
    """
    try:
        parsed = urllib.parse.urlparse(url)
    except Exception:  # noqa: BLE001
        return "<redacted>"
    if parsed.username or parsed.password:
        netloc = f"<redacted>@{parsed.hostname}"
        if parsed.port:
            netloc += f":{parsed.port}"
        parsed = parsed._replace(netloc=netloc)
    return parsed.geturl()


def _sanitize_path(path: str | Path) -> str:
    """Return only the trailing, handler-relative portion of a template path.

    Absolute paths such as ``/home/user/.local/lib/.../python/templates/material``
    are reduced to their last two components (e.g. ``python/templates/material``
    or simply ``templates/material``) to avoid leaking local directory layouts.

    Parameters:
        path: The filesystem path to sanitize.

    Returns:
        A short, relative-looking path string.
    """
    parts = Path(path).parts
    # Keep at most the last 3 components to give useful context without
    # exposing the full absolute path.
    return str(Path(*parts[-3:])) if len(parts) > 3 else str(Path(*parts))


def _extension_name(ext: Any) -> str:
    """Return a human-readable name for a Markdown extension.

    Parameters:
        ext: A Markdown extension instance or its string identifier.

    Returns:
        A string identifying the extension.
    """
    if isinstance(ext, str):
        return ext
    cls = type(ext)
    return f"{cls.__module__}.{cls.__qualname__}"


def _handler_summary(handler: Any) -> _HandlerSummary:
    """Build a safe summary for an initialized handler.

    Parameters:
        handler: A [BaseHandler][mkdocstrings.BaseHandler] instance.

    Returns:
        A [_HandlerSummary][] with sanitized template paths.
    """
    template_paths: list[str] = []
    loader = getattr(handler.env, "loader", None)
    search_paths = getattr(loader, "searchpath", [])
    for sp in search_paths:
        template_paths.append(_sanitize_path(sp))

    return _HandlerSummary(
        name=getattr(handler, "name", type(handler).__name__),
        theme=getattr(handler, "theme", ""),
        fallback_theme=getattr(handler, "fallback_theme", ""),
        inventory_enabled=getattr(handler, "enable_inventory", False),
        template_paths=template_paths,
    )


def get_debug_snapshot(plugin: MkdocstringsPlugin) -> DebugSnapshot:
    """Capture a diagnostic snapshot of the plugin's current state.

    This is intended to be called after ``on_config`` has run (so that
    handlers and inventory are initialized). It is safe to call at any
    point; missing information will be represented as defaults.

    Parameters:
        plugin: The [MkdocstringsPlugin][mkdocstrings.MkdocstringsPlugin] instance.

    Returns:
        A [DebugSnapshot][] ready to be formatted or inspected.
    """
    py_name, py_version = _interpreter_name_version()

    # Plugin config — safe defaults if the plugin hasn't been loaded yet.
    config = getattr(plugin, "config", None)
    plugin_enabled = bool(getattr(config, "enabled", True)) if config else False
    default_handler = str(getattr(config, "default_handler", "python")) if config else "python"
    inventory_enabled_cfg = getattr(config, "enable_inventory", None) if config else None
    locale = getattr(config, "locale", None) if config else None

    # Theme name — dig through to the handlers layer or fall back to config.
    theme = ""
    handlers_obj = getattr(plugin, "_handlers", None)
    if handlers_obj is not None:
        theme = getattr(handlers_obj, "_theme", "")
    if not theme and config is not None:
        # Try reaching through to the MkDocs config stored on the plugin.
        tool_config = getattr(handlers_obj, "_tool_config", None) if handlers_obj else None
        if tool_config is not None:
            theme_obj = getattr(tool_config, "theme", None)
            theme = getattr(theme_obj, "name", "") if theme_obj else ""

    # Markdown extensions.
    mdx_names: list[str] = []
    if handlers_obj is not None:
        mdx_names = [_extension_name(e) for e in getattr(handlers_obj, "_mdx", [])]

    # Initialized handlers.
    handler_summaries: list[_HandlerSummary] = []
    if handlers_obj is not None:
        for handler in getattr(handlers_obj, "_handlers", {}).values():
            handler_summaries.append(_handler_summary(handler))

    # Inventory count.
    inventory_count = 0
    if handlers_obj is not None:
        inv = getattr(handlers_obj, "inventory", None)
        if inv is not None:
            inventory_count = len(inv)

    # Env variable names only (no values!).
    env_names = ["PYTHONPATH", *[var for var in sorted(os.environ) if var.startswith("MKDOCSTRINGS")]]

    return DebugSnapshot(
        mkdocstrings_version=_get_version(),
        platform=platform.platform(),
        python_implementation=py_name,
        python_version=py_version,
        plugin_enabled=plugin_enabled,
        default_handler=default_handler,
        inventory_enabled=inventory_enabled_cfg,
        locale=locale,
        theme=theme,
        markdown_extensions=mdx_names,
        handlers=handler_summaries,
        inventory_count=inventory_count,
        env_variable_names=env_names,
    )


def _format_snapshot(snapshot: DebugSnapshot) -> str:
    """Format a debug snapshot as Markdown.

    Parameters:
        snapshot: The snapshot to format.

    Returns:
        A Markdown-formatted string.
    """
    lines: list[str] = []
    lines.append("## mkdocstrings debug snapshot")
    lines.append("")
    lines.append(f"- **mkdocstrings**: v{snapshot.mkdocstrings_version}")
    lines.append(f"- **Platform**: {snapshot.platform}")
    lines.append(f"- **Python**: {snapshot.python_implementation} {snapshot.python_version}")
    lines.append(f"- **Plugin enabled**: {snapshot.plugin_enabled}")
    lines.append(f"- **Default handler**: `{snapshot.default_handler}`")
    lines.append(f"- **Inventory enabled**: {snapshot.inventory_enabled}")
    lines.append(f"- **Locale**: {snapshot.locale or '—'}")
    lines.append(f"- **Theme**: `{snapshot.theme or '—'}`")

    # Markdown extensions.
    if snapshot.markdown_extensions:
        lines.append("- **Markdown extensions**:")
        for ext in snapshot.markdown_extensions:
            lines.append(f"  - `{ext}`")
    else:
        lines.append("- **Markdown extensions**: _none_")

    # Handlers.
    if snapshot.handlers:
        lines.append("- **Initialized handlers**:")
        for h in snapshot.handlers:
            inv_tag = "inventory: on" if h.inventory_enabled else "inventory: off"
            fallback = f", fallback: `{h.fallback_theme}`" if h.fallback_theme else ""
            lines.append(f"  - `{h.name}` (theme: `{h.theme}`{fallback}, {inv_tag})")
            if h.template_paths:
                lines.append("    - template paths:")
                for tp in h.template_paths:
                    lines.append(f"      - `{tp}`")
    else:
        lines.append("- **Initialized handlers**: _none_")

    lines.append(f"- **Inventory entries**: {snapshot.inventory_count}")

    # Env vars — names only.
    if snapshot.env_variable_names:
        lines.append("- **Environment variables** (names only):")
        for name in snapshot.env_variable_names:
            status = "set" if os.getenv(name) else "unset"
            lines.append(f"  - `{name}` ({status})")
    else:
        lines.append("- **Environment variables** (names only): _none detected_")

    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    _print_debug_info()
