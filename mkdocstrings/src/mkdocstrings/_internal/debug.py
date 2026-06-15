from __future__ import annotations

import os
import platform
import sys
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from mkdocstrings._internal.loggers import TEMPLATES_DIRS

if TYPE_CHECKING:
    from markdown import Extension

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


def _redact_url(url: str) -> str:
    """Reduce a URL to its scheme and host, dropping anything that could carry secrets.

    User info (`user:password@`), path, query string and fragment are removed,
    so authentication tokens embedded in inventory URLs never leak.

    Parameters:
        url: The URL to redact.

    Returns:
        A `scheme://host[:port]` string, or `<redacted-url>` if no host could be parsed.
    """
    try:
        parts = urlsplit(url)
    except ValueError:
        return "<redacted-url>"
    if not parts.scheme or not parts.hostname:
        return "<redacted-url>"
    host = parts.hostname
    if parts.port:
        host = f"{host}:{parts.port}"
    return f"{parts.scheme}://{host}"


def _redact_path(path: str | os.PathLike[str] | None) -> str | None:
    """Strip machine-specific prefixes from a filesystem path.

    The path is made relative to (in order) a handler templates root, the current
    working directory, the user home (collapsed to `~`) or the Python prefix
    (collapsed to `<env>`). As a last resort only the final two components are kept.
    This keeps the useful, portable part of the path without exposing usernames,
    virtualenv locations or other private layout.

    Parameters:
        path: The path to redact, or `None`.

    Returns:
        A redacted, relative-looking path string, or `None` if `path` was `None`.
    """
    if path is None:
        return None
    resolved = Path(path)
    for root in (*TEMPLATES_DIRS, Path.cwd()):
        if resolved.is_relative_to(root):
            return str(resolved.relative_to(root))
    try:
        home: Path | None = Path.home()
    except RuntimeError:
        home = None
    if home is not None and resolved.is_relative_to(home):
        return str(Path("~", resolved.relative_to(home)))
    prefix = Path(sys.prefix)
    if resolved.is_relative_to(prefix):
        return str(Path("<env>", resolved.relative_to(prefix)))
    tail = resolved.parts[-2:]
    if len(resolved.parts) > len(tail):
        return str(Path("...", *tail))
    return str(resolved)


def _extension_name(extension: str | Extension) -> str:
    """Return a readable, value-free name for a Markdown extension.

    Parameters:
        extension: An extension name or an extension instance.

    Returns:
        The extension name (for strings) or its dotted class name (for instances).
    """
    if isinstance(extension, str):
        return extension
    cls = type(extension)
    module = getattr(cls, "__module__", "") or ""
    qualname = getattr(cls, "__qualname__", cls.__name__)
    if module and module != "builtins":
        return f"{module}.{qualname}"
    return qualname


def _set_environment_variable_names() -> list[str]:
    """Return the names of mkdocstrings-relevant environment variables that are set.

    Only names are returned, never values, so secrets stored in environment
    variables are not exposed.

    Returns:
        A sorted list of environment variable names.
    """
    names = {"PYTHONPATH", "SOURCE_DATE_EPOCH"}
    names.update(name for name in os.environ if name.startswith("MKDOCSTRINGS"))
    return sorted(name for name in names if name in os.environ)


@dataclass
class _HandlerSnapshot:
    """Dataclass describing a single initialized handler."""

    name: str
    """The handler name."""
    domain: str
    """The handler inventory domain."""
    theme: str
    """The selected theme."""
    fallback_theme: str
    """The fallback theme."""
    enable_inventory: bool
    """Whether inventory creation is enabled for this handler."""
    extra_css_bytes: int
    """Size of the handler's extra CSS, in bytes."""
    template_paths: list[str]
    """Redacted template search paths for this handler."""
    inventory_url_hosts: list[str]
    """Redacted hosts of the inventory files this handler imports."""
    config_keys: list[str]
    """Top-level keys of this handler's global configuration (no values)."""


@dataclass
class _BuildSnapshot:
    """Dataclass to store a redacted snapshot of the mkdocstrings build state."""

    enabled: bool
    """Whether the plugin is enabled."""
    default_handler: str
    """The default handler name."""
    inventory_enabled: bool | None
    """Whether the object inventory is enabled."""
    locale: str | None
    """The configured locale."""
    custom_templates: str | None
    """Redacted path to custom templates, if any."""
    configured_handlers: list[str]
    """Names of handlers configured in `mkdocs.yml`."""
    initialized_handlers: list[_HandlerSnapshot]
    """Handlers that were actually instantiated so far."""
    inventory_project: str
    """The inventory project name."""
    inventory_version: str
    """The inventory project version."""
    inventory_count: int
    """Number of entries in the aggregated object inventory."""
    markdown_extensions: list[str]
    """Names of the Markdown extensions in use."""
    markdown_extension_configs: list[str]
    """Names of the Markdown extensions that have configuration (no values)."""
    template_search_paths: list[str]
    """Redacted union of all template search paths."""
    set_environment_variables: list[str]
    """Names (not values) of relevant environment variables that are set."""


def _get_build_snapshot(plugin: MkdocstringsPlugin) -> _BuildSnapshot:
    """Collect a redacted snapshot of the current mkdocstrings build state.

    Parameters:
        plugin: The mkdocstrings plugin instance (after its `on_config` hook ran).

    Returns:
        A snapshot dataclass with no authentication URLs, environment variable
        values or absolute local paths.
    """
    config = plugin.config
    handlers = plugin._handlers

    initialized: list[_HandlerSnapshot] = []
    configured_handlers: list[str] = []
    markdown_extensions: list[str] = []
    markdown_extension_configs: list[str] = []
    template_search_paths: set[str] = set()
    inventory_project = "project"
    inventory_version = "0.0.0"
    inventory_count = 0
    inventory_enabled = config.enable_inventory

    if handlers is not None:
        inventory_project = handlers.inventory.project
        inventory_version = handlers.inventory.version
        inventory_count = len(handlers.inventory)
        configured_handlers = sorted(handlers._handlers_config)
        markdown_extensions = [_extension_name(ext) for ext in handlers._mdx]
        markdown_extension_configs = sorted(handlers._mdx_config)

        try:
            inventory_enabled = plugin.inventory_enabled
        except Exception:  # noqa: BLE001
            inventory_enabled = config.enable_inventory

        for handler in handlers.seen_handlers:
            paths = [
                redacted
                for raw in getattr(handler.env.loader, "searchpath", [])
                if (redacted := _redact_path(raw)) is not None
            ]
            template_search_paths.update(paths)

            try:
                inventory_urls = [url for url, _ in handler.get_inventory_urls()]
            except Exception:  # noqa: BLE001
                inventory_urls = []

            initialized.append(
                _HandlerSnapshot(
                    name=getattr(handler, "name", type(handler).__name__),
                    domain=getattr(handler, "domain", ""),
                    theme=getattr(handler, "theme", ""),
                    fallback_theme=getattr(handler, "fallback_theme", ""),
                    enable_inventory=bool(getattr(handler, "enable_inventory", False)),
                    extra_css_bytes=len((getattr(handler, "extra_css", "") or "").encode("utf-8")),
                    template_paths=paths,
                    inventory_url_hosts=sorted({_redact_url(url) for url in inventory_urls}),
                    config_keys=sorted(handlers.get_handler_config(handler.name)),
                ),
            )

    for root in TEMPLATES_DIRS:
        if (redacted := _redact_path(root)) is not None:
            template_search_paths.add(redacted)

    return _BuildSnapshot(
        enabled=bool(config.enabled),
        default_handler=config.default_handler,
        inventory_enabled=inventory_enabled,
        locale=config.locale,
        custom_templates=_redact_path(config.custom_templates),
        configured_handlers=configured_handlers,
        initialized_handlers=initialized,
        inventory_project=inventory_project,
        inventory_version=inventory_version,
        inventory_count=inventory_count,
        markdown_extensions=markdown_extensions,
        markdown_extension_configs=markdown_extension_configs,
        template_search_paths=sorted(template_search_paths),
        set_environment_variables=_set_environment_variable_names(),
    )


def _format_list(values: list[str]) -> str:
    """Format a list of strings as an inline, comma-separated code span list.

    Parameters:
        values: The values to format.

    Returns:
        A Markdown string, or `<none>` if the list is empty.
    """
    if not values:
        return "<none>"
    return ", ".join(f"`{value}`" for value in values)


def _format_build_snapshot(snapshot: _BuildSnapshot) -> str:
    """Render a build snapshot as a Markdown report suitable for bug reports.

    Parameters:
        snapshot: The snapshot to render.

    Returns:
        A Markdown string, wrapped in a collapsible `<details>` block.
    """
    lines: list[str] = [
        "<details><summary>mkdocstrings build snapshot</summary>",
        "",
        "#### Plugin configuration",
        f"- enabled: `{snapshot.enabled}`",
        f"- default handler: `{snapshot.default_handler}`",
        f"- inventory enabled: `{snapshot.inventory_enabled}`",
        f"- locale: `{snapshot.locale}`",
        f"- custom templates: {f'`{snapshot.custom_templates}`' if snapshot.custom_templates else '<none>'}",
        f"- configured handlers: {_format_list(snapshot.configured_handlers)}",
        "",
        f"#### Initialized handlers ({len(snapshot.initialized_handlers)})",
    ]
    if snapshot.initialized_handlers:
        for handler in snapshot.initialized_handlers:
            lines.append(f"- **{handler.name}** (domain `{handler.domain}`)")
            lines.append(f"  - theme: `{handler.theme}` (fallback `{handler.fallback_theme}`)")
            lines.append(f"  - inventory enabled: `{handler.enable_inventory}`")
            lines.append(f"  - extra CSS: `{handler.extra_css_bytes}` bytes")
            lines.append(f"  - config keys: {_format_list(handler.config_keys)}")
            lines.append(f"  - inventory sources: {_format_list(handler.inventory_url_hosts)}")
            lines.append(f"  - template paths: {_format_list(handler.template_paths)}")
    else:
        lines.append("- <none initialized yet>")
    lines.extend(
        [
            "",
            "#### Object inventory",
            f"- project: `{snapshot.inventory_project}`",
            f"- version: `{snapshot.inventory_version}`",
            f"- entries: `{snapshot.inventory_count}`",
            "",
            f"#### Markdown extensions ({len(snapshot.markdown_extensions)})",
            f"- extensions: {_format_list(snapshot.markdown_extensions)}",
            f"- with configuration: {_format_list(snapshot.markdown_extension_configs)}",
            "",
            "#### Template search paths",
            f"- paths: {_format_list(snapshot.template_search_paths)}",
            "",
            "#### Environment",
            f"- set variables: {_format_list(snapshot.set_environment_variables)}",
            "- note: environment variable values are omitted on purpose.",
            "",
            "</details>",
        ],
    )
    return "\n".join(lines)


def _print_build_snapshot(plugin: MkdocstringsPlugin) -> None:
    """Print a redacted build snapshot for the given plugin.

    Parameters:
        plugin: The mkdocstrings plugin instance.
    """
    print(_format_build_snapshot(_get_build_snapshot(plugin)))


if __name__ == "__main__":
    _print_debug_info()
