"""Tests for the var-file parsing path (flat and section-grouped layouts)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from cli.core.module.helpers import (
    apply_cli_overrides,
    apply_var_file,
    flatten_var_file,
    load_var_file,
)
from cli.core.template import VariableCollection

# ---------------------------------------------------------------------------
# flatten_var_file: pure parsing logic
# ---------------------------------------------------------------------------


def test_flatten_keeps_flat_mapping_unchanged() -> None:
    content = {"database_name": "netbox", "ports_http": 8000}
    assert flatten_var_file(content) == {"database_name": "netbox", "ports_http": 8000}


def test_flatten_hoists_section_groups() -> None:
    content = {
        "database": {"database_name": "netbox", "database_user": "admin"},
        "ports": {"ports_http": 8000},
    }
    assert flatten_var_file(content) == {
        "database_name": "netbox",
        "database_user": "admin",
        "ports_http": 8000,
    }


def test_flatten_supports_mixed_flat_and_grouped() -> None:
    content = {
        "service_name": "my-netbox",
        "database": {"database_name": "netbox"},
    }
    assert flatten_var_file(content) == {
        "service_name": "my-netbox",
        "database_name": "netbox",
    }


def test_flatten_empty_mapping_returns_empty() -> None:
    assert flatten_var_file({}) == {}


def test_flatten_empty_section_group_contributes_nothing() -> None:
    content = {"database": {}, "service_name": "my-netbox"}
    assert flatten_var_file(content) == {"service_name": "my-netbox"}


def test_flatten_preserves_value_types() -> None:
    content = {
        "netbox": {
            "ports_http": 8000,
            "netbox_metrics_enabled": True,
            "traefik_host": "netbox",
            "optional_value": None,
        }
    }
    assert flatten_var_file(content) == {
        "ports_http": 8000,
        "netbox_metrics_enabled": True,
        "traefik_host": "netbox",
        "optional_value": None,
    }


def test_flatten_later_definition_wins_on_collision() -> None:
    # A flat key followed by a grouped key with the same name: the grouped
    # (later in file order) value wins.
    content = {
        "database_name": "flat-value",
        "database": {"database_name": "grouped-value"},
    }
    assert flatten_var_file(content) == {"database_name": "grouped-value"}


# ---------------------------------------------------------------------------
# load_var_file: I/O + parsing, both layouts produce identical flat output
# ---------------------------------------------------------------------------


def test_load_var_file_flat(tmp_path) -> None:
    var_file = tmp_path / "env.yml"
    var_file.write_text(
        "database_name: netbox\nports_http: 8000\n",
        encoding="utf-8",
    )
    assert load_var_file(str(var_file)) == {"database_name": "netbox", "ports_http": 8000}


def test_load_var_file_grouped(tmp_path) -> None:
    var_file = tmp_path / "env.yml"
    var_file.write_text(
        "database:\n  database_name: netbox\nports:\n  ports_http: 8000\n",
        encoding="utf-8",
    )
    assert load_var_file(str(var_file)) == {"database_name": "netbox", "ports_http": 8000}


def test_load_var_file_flat_and_grouped_are_equivalent(tmp_path) -> None:
    flat = tmp_path / "flat.yml"
    flat.write_text("database_name: netbox\nports_http: 8000\n", encoding="utf-8")

    grouped = tmp_path / "grouped.yml"
    grouped.write_text(
        "database:\n  database_name: netbox\nports:\n  ports_http: 8000\n",
        encoding="utf-8",
    )

    assert load_var_file(str(flat)) == load_var_file(str(grouped))


def test_load_var_file_missing_file_raises(tmp_path) -> None:
    with pytest.raises(FileNotFoundError):
        load_var_file(str(tmp_path / "does-not-exist.yml"))


def test_load_var_file_non_mapping_raises(tmp_path) -> None:
    var_file = tmp_path / "list.yml"
    var_file.write_text("- one\n- two\n", encoding="utf-8")
    with pytest.raises(ValueError, match="YAML dictionary"):
        load_var_file(str(var_file))


def test_load_var_file_invalid_yaml_raises(tmp_path) -> None:
    var_file = tmp_path / "broken.yml"
    var_file.write_text("database: [1, 2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid YAML"):
        load_var_file(str(var_file))


# ---------------------------------------------------------------------------
# Precedence is unchanged: config < var-file < cli, with a grouped var-file
# ---------------------------------------------------------------------------


class _Display:
    """Minimal display stub; errors should not occur on the happy path."""

    def error(self, *args, **kwargs) -> None:  # pragma: no cover - defensive
        raise AssertionError(f"display.error unexpectedly called: {args} {kwargs}")


def _build_collection() -> VariableCollection:
    spec = {
        "database": {
            "title": "Database",
            "vars": {"database_name": {"default": "netbox"}},
        },
        "ports": {
            "title": "Ports",
            "vars": {"ports_http": {"type": "int", "default": 8000}},
        },
    }
    return VariableCollection(spec)


def test_grouped_var_file_preserves_precedence(tmp_path) -> None:
    expected_http_port = 9000
    collection = _build_collection()
    template = SimpleNamespace(variables=collection, id="netbox.test")

    # 1. config defaults (lowest precedence)
    collection.apply_defaults({"database_name": "from-config"}, "config")

    # 2. grouped var-file overrides both variables (middle precedence)
    var_file = tmp_path / "env.yml"
    var_file.write_text(
        f"database:\n  database_name: from-varfile\nports:\n  ports_http: {expected_http_port}\n",
        encoding="utf-8",
    )
    apply_var_file(template, str(var_file), _Display())

    # 3. CLI override wins for database_name only (highest precedence)
    apply_cli_overrides(template, ["database_name=from-cli"])

    values = collection.get_all_values()
    assert values["database_name"] == "from-cli"
    assert values["ports_http"] == expected_http_port

    # Origins reflect the winning source for each variable.
    assert collection._variable_map["database_name"].origin == "cli"
    assert collection._variable_map["ports_http"].origin == "var-file"
