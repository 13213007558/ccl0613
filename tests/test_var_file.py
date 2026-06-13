"""Unit tests for var-file loading and section-grouped format support.

Covers ``load_var_file``, ``_flatten_sectioned_vars``, and the
``apply_var_file`` integration path in ``cli.core.module.helpers``.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import yaml
from typer import Exit as TyperExit

from cli.core.module.helpers import (
    _flatten_sectioned_vars,
    apply_var_file,
    load_var_file,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _write_yaml(path, data: dict | list | str) -> str:
    """Write *data* as YAML to *path* and return the path string."""
    path.write_text(yaml.dump(data, default_flow_style=False, sort_keys=False), encoding="utf-8")
    return str(path)


def _make_template(variables=None):
    """Build a lightweight template stub with an optional VariableCollection mock."""
    template = SimpleNamespace(id="test-template", variables=variables)
    return template


def _make_display():
    """Build a display stub that captures error calls."""
    display = MagicMock()
    return display


def _make_variable_collection(var_names_by_section: dict[str, list[str]]):
    """Build a mock VariableCollection whose ``get_sections`` returns sections
    with the requested variable names and whose ``apply_defaults`` records calls.
    """
    sections = {}
    for section_key, var_names in var_names_by_section.items():
        section = SimpleNamespace(variables={name: MagicMock() for name in var_names})
        sections[section_key] = section

    collection = MagicMock()
    collection.get_sections.return_value = sections
    collection.apply_defaults.return_value = list(
        name for names in var_names_by_section.values() for name in names
    )
    return collection


# ===========================================================================
# _flatten_sectioned_vars
# ===========================================================================


class TestFlattenSectionedVars:
    """Direct tests for the internal flattening helper."""

    def test_flattens_multiple_sections(self):
        result = _flatten_sectioned_vars(
            {
                "general": {"service_name": "svc", "environment": "prod"},
                "traefik": {"traefik_host": "proxy.example.com"},
            }
        )
        assert result == {
            "service_name": "svc",
            "environment": "prod",
            "traefik_host": "proxy.example.com",
        }

    def test_empty_input_returns_empty_dict(self):
        assert _flatten_sectioned_vars({}) == {}

    def test_empty_section_produces_no_keys(self):
        result = _flatten_sectioned_vars({"general": {}, "traefik": {"host": "h"}})
        assert result == {"host": "h"}

    def test_duplicate_var_across_sections_warns_and_uses_last(self, caplog):
        with caplog.at_level(logging.WARNING):
            result = _flatten_sectioned_vars(
                {
                    "general": {"environment": "dev"},
                    "deploy": {"environment": "prod"},
                }
            )
        assert result == {"environment": "prod"}
        assert any("multiple sections" in r.message for r in caplog.records)

    def test_non_dict_section_values_are_skipped(self):
        result = _flatten_sectioned_vars(
            {
                "general": {"a": 1},
                "bad": "not-a-dict",  # type: ignore[dict-item]
            }
        )
        assert result == {"a": 1}

    def test_preserves_value_types(self):
        result = _flatten_sectioned_vars(
            {
                "section": {
                    "str_var": "hello",
                    "int_var": 42,
                    "bool_var": True,
                    "list_var": ["a", "b"],
                    "none_var": None,
                }
            }
        )
        assert result == {
            "str_var": "hello",
            "int_var": 42,
            "bool_var": True,
            "list_var": ["a", "b"],
            "none_var": None,
        }


# ===========================================================================
# load_var_file – flat format
# ===========================================================================


class TestLoadVarFileFlat:
    """Tests for the legacy flat YAML format."""

    def test_loads_flat_yaml(self, tmp_path):
        path = tmp_path / "env.yml"
        _write_yaml(path, {"service_name": "my-svc", "port": 8080, "tls": True})

        result = load_var_file(str(path))

        assert result == {"service_name": "my-svc", "port": 8080, "tls": True}

    def test_empty_flat_yaml_returns_empty_dict(self, tmp_path):
        path = tmp_path / "empty.yml"
        path.write_text("{}", encoding="utf-8")

        result = load_var_file(str(path))

        assert result == {}

    def test_flat_yaml_with_list_value(self, tmp_path):
        path = tmp_path / "env.yml"
        _write_yaml(path, {"tags": ["web", "prod"], "name": "svc"})

        result = load_var_file(str(path))

        assert result == {"tags": ["web", "prod"], "name": "svc"}


# ===========================================================================
# load_var_file – section-grouped format
# ===========================================================================


class TestLoadVarFileSectioned:
    """Tests for the new section-grouped YAML format."""

    def test_loads_section_grouped_yaml(self, tmp_path):
        path = tmp_path / "env.yml"
        _write_yaml(
            path,
            {
                "general": {"service_name": "my-svc", "environment": "prod"},
                "traefik": {"traefik_host": "proxy.example.com", "traefik_enabled": True},
            },
        )

        result = load_var_file(str(path))

        assert result == {
            "service_name": "my-svc",
            "environment": "prod",
            "traefik_host": "proxy.example.com",
            "traefik_enabled": True,
        }

    def test_single_section(self, tmp_path):
        path = tmp_path / "env.yml"
        _write_yaml(path, {"general": {"service_name": "svc"}})

        result = load_var_file(str(path))

        assert result == {"service_name": "svc"}

    def test_section_with_empty_mapping(self, tmp_path):
        path = tmp_path / "env.yml"
        path.write_text("general:\ntraefik:\n  host: h\n", encoding="utf-8")

        result = load_var_file(str(path))

        # ``general`` maps to None via safe_load, which is *not* a dict,
        # so the file is detected as flat format (not all values are dicts).
        # Actually, let's check what safe_load gives us for this YAML.
        # "general:\ntraefik:\n  host: h\n" → {"general": None, "traefik": {"host": "h"}}
        # Not all values are dicts (general is None), so it stays flat.
        assert result == {"general": None, "traefik": {"host": "h"}}

    def test_duplicate_var_across_sections_last_wins(self, tmp_path):
        path = tmp_path / "env.yml"
        _write_yaml(
            path,
            {
                "general": {"environment": "dev"},
                "deploy": {"environment": "prod", "replicas": 3},
            },
        )

        result = load_var_file(str(path))

        assert result["environment"] == "prod"
        assert result["replicas"] == 3

    def test_logs_section_count(self, tmp_path, caplog):
        path = tmp_path / "env.yml"
        _write_yaml(
            path,
            {
                "general": {"a": 1},
                "extra": {"b": 2},
            },
        )

        with caplog.at_level(logging.INFO):
            load_var_file(str(path))

        assert any("2 sections" in r.message for r in caplog.records)


# ===========================================================================
# load_var_file – mixed / ambiguous format
# ===========================================================================


class TestLoadVarFileMixed:
    """Mixed top-level values (some dicts, some scalars) are treated as flat."""

    def test_mixed_dict_and_scalar_values_treated_as_flat(self, tmp_path):
        path = tmp_path / "env.yml"
        _write_yaml(
            path,
            {
                "general": {"service_name": "svc"},  # dict value
                "port": 8080,  # scalar value
            },
        )

        result = load_var_file(str(path))

        # Not all values are dicts → treated as flat, no flattening
        assert result == {"general": {"service_name": "svc"}, "port": 8080}

    def test_all_dict_values_treated_as_sectioned(self, tmp_path):
        path = tmp_path / "env.yml"
        _write_yaml(
            path,
            {
                "section_a": {"x": 1},
                "section_b": {"y": 2},
            },
        )

        result = load_var_file(str(path))

        # All values are dicts → section-grouped → flattened
        assert result == {"x": 1, "y": 2}


# ===========================================================================
# load_var_file – error cases
# ===========================================================================


class TestLoadVarFileErrors:
    """Error handling for load_var_file."""

    def test_nonexistent_file_raises(self):
        with pytest.raises(FileNotFoundError, match="Variable file not found"):
            load_var_file("/no/such/file.yml")

    def test_directory_raises(self, tmp_path):
        with pytest.raises(ValueError, match="not a file"):
            load_var_file(str(tmp_path))

    def test_non_dict_content_raises(self, tmp_path):
        path = tmp_path / "bad.yml"
        path.write_text("- item1\n- item2\n", encoding="utf-8")

        with pytest.raises(ValueError, match="must contain a YAML dictionary"):
            load_var_file(str(path))

    def test_scalar_content_raises(self, tmp_path):
        path = tmp_path / "bad.yml"
        path.write_text("just a string\n", encoding="utf-8")

        with pytest.raises(ValueError, match="must contain a YAML dictionary"):
            load_var_file(str(path))

    def test_invalid_yaml_raises(self, tmp_path):
        path = tmp_path / "bad.yml"
        path.write_text(":\n  - {\ninvalid yaml [[[", encoding="utf-8")

        with pytest.raises(ValueError, match="Invalid YAML"):
            load_var_file(str(path))

    def test_tilde_expansion(self, tmp_path, monkeypatch):
        """Path with ~ should be expanded."""
        monkeypatch.setenv("HOME", str(tmp_path))
        path = tmp_path / "env.yml"
        _write_yaml(path, {"key": "value"})

        result = load_var_file("~/env.yml")

        assert result == {"key": "value"}


# ===========================================================================
# apply_var_file – integration
# ===========================================================================


class TestApplyVarFile:
    """Integration tests for apply_var_file with both YAML formats."""

    def test_noop_when_no_path(self):
        template = _make_template(variables=MagicMock())
        display = _make_display()

        apply_var_file(template, None, display)

        template.variables.apply_defaults.assert_not_called()

    def test_noop_when_no_variables(self):
        template = _make_template(variables=None)
        display = _make_display()

        apply_var_file(template, "/some/path.yml", display)
        # No error, no call
        display.error.assert_not_called()

    def test_applies_flat_format(self, tmp_path):
        path = tmp_path / "env.yml"
        _write_yaml(path, {"service_name": "svc", "port": 8080})

        collection = _make_variable_collection({"general": ["service_name", "port"]})
        template = _make_template(variables=collection)
        display = _make_display()

        apply_var_file(template, str(path), display)

        collection.apply_defaults.assert_called_once_with(
            {"service_name": "svc", "port": 8080},
            "var-file",
        )

    def test_applies_section_grouped_format(self, tmp_path):
        path = tmp_path / "env.yml"
        _write_yaml(
            path,
            {
                "general": {"service_name": "svc"},
                "network": {"port": 8080, "host": "0.0.0.0"},
            },
        )

        collection = _make_variable_collection(
            {"general": ["service_name"], "network": ["port", "host"]}
        )
        template = _make_template(variables=collection)
        display = _make_display()

        apply_var_file(template, str(path), display)

        collection.apply_defaults.assert_called_once_with(
            {"service_name": "svc", "port": 8080, "host": "0.0.0.0"},
            "var-file",
        )

    def test_warns_about_unknown_variables(self, tmp_path, caplog):
        path = tmp_path / "env.yml"
        _write_yaml(path, {"service_name": "svc", "bogus_var": "x"})

        collection = _make_variable_collection({"general": ["service_name"]})
        template = _make_template(variables=collection)
        display = _make_display()

        with caplog.at_level(logging.WARNING):
            apply_var_file(template, str(path), display)

        assert any("bogus_var" in r.message for r in caplog.records)

    def test_error_on_bad_file_exits(self, tmp_path):
        template = _make_template(variables=MagicMock())
        display = _make_display()

        with pytest.raises(TyperExit):
            apply_var_file(template, "/no/such/file.yml", display)

        display.error.assert_called_once()


# ===========================================================================
# Priority chain sanity check
# ===========================================================================


class TestVarFilePriority:
    """Verify that var-file sits between config defaults and CLI overrides."""

    def test_var_file_origin_is_var_file(self, tmp_path):
        """apply_defaults must be called with origin='var-file'."""
        path = tmp_path / "env.yml"
        _write_yaml(path, {"service_name": "svc"})

        collection = _make_variable_collection({"general": ["service_name"]})
        template = _make_template(variables=collection)
        display = _make_display()

        apply_var_file(template, str(path), display)

        _args, kwargs = collection.apply_defaults.call_args
        assert kwargs.get("origin", _args[1] if len(_args) > 1 else None) == "var-file" or (
            _args and _args[-1] == "var-file"
        )
