#!/usr/bin/env python3
# Copyright (c) Megvii Inc. All rights reserved.
"""
Environment variable checklist and validation for YOLOX MLflow integration.

This module provides **offline** validation and checklist generation for all
environment variables consumed by ``MlflowLogger``.  It intentionally avoids
importing ``mlflow`` so that it can run in environments where the MLflow
tracking server is unavailable.

Public API
----------
- :data:`MLFLOW_ENV_SPEC` – declarative spec of every recognised variable.
- :func:`generate_env_checklist` – structured checklist with masked values.
- :func:`validate_env_config` – offline type / format validation.
- :func:`generate_env_template` – safe ``.env`` template with placeholders.
- :func:`print_env_report` – human-readable console report.
"""

import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_TRUE_VALUES = frozenset({"1", "ON", "YES", "TRUE"})
_FALSE_VALUES = frozenset({"0", "OFF", "NO", "FALSE"})
_VALID_BOOL_VALUES = _TRUE_VALUES | _FALSE_VALUES

_SENSITIVE_MASK = "***"

# Loose URI regex – accepts scheme://host, host:port, file paths, "databricks"
_URI_RE = re.compile(
    r"^(?:"
    r"[a-zA-Z][a-zA-Z0-9+\-.]*://[^\s]+"  # scheme://...
    r"|"
    r"[a-zA-Z0-9._-]+:\d+"                # host:port
    r"|"
    r"databricks"                          # special keyword
    r"|"
    r"[a-zA-Z]:\\"                         # Windows absolute path
    r"|"
    r"/[^\s]+"                             # Unix absolute path
    r")$"
)


# ---------------------------------------------------------------------------
# EnvVarSpec – lightweight record
# ---------------------------------------------------------------------------

class EnvVarSpec:
    """Declarative specification for one environment variable.

    Attributes
    ----------
    name : str
        Exact environment variable name (e.g. ``"MLFLOW_TRACKING_URI"``).
    var_type : str
        One of ``"str"``, ``"bool"``, ``"int"``, ``"json"``.
    required : bool
        If *True*, validation fails when the variable is unset.
    default : str or None
        Default value (as a string) when the variable is absent.
    sensitive : bool
        If *True*, the value is masked in reports and templates.
    description : str
        Short human-readable description.
    category : str
        Grouping label for report sections.
    """

    __slots__ = (
        "name", "var_type", "required", "default",
        "sensitive", "description", "category",
    )

    def __init__(
        self,
        name,          # type: str
        var_type,      # type: str
        required,      # type: bool
        default=None,  # type: Optional[str]
        sensitive=False,  # type: bool
        description="",   # type: str
        category="",      # type: str
    ):
        self.name = name
        self.var_type = var_type
        self.required = required
        self.default = default
        self.sensitive = sensitive
        self.description = description
        self.category = category

    def __repr__(self):
        return (
            "EnvVarSpec(name={!r}, type={!r}, required={}, default={!r})"
            .format(self.name, self.var_type, self.required, self.default)
        )


# ---------------------------------------------------------------------------
# EnvVarSpec catalogue
# ---------------------------------------------------------------------------

MLFLOW_ENV_SPEC = [
    # ---- Core MLflow connection ----
    EnvVarSpec(
        name="MLFLOW_TRACKING_URI",
        var_type="str",
        required=False,
        default=None,
        sensitive=False,
        description="URI of the MLflow tracking server.",
        category="MLflow Connection",
    ),
    EnvVarSpec(
        name="MLFLOW_EXPERIMENT_NAME",
        var_type="str",
        required=False,
        default=None,
        sensitive=False,
        description="Experiment name under which runs are grouped.",
        category="MLflow Connection",
    ),

    # ---- Databricks integration ----
    EnvVarSpec(
        name="DATABRICKS_HOST",
        var_type="str",
        required=False,
        default=None,
        sensitive=False,
        description="Databricks workspace URL (only when using Databricks).",
        category="Databricks",
    ),
    EnvVarSpec(
        name="DATABRICKS_TOKEN",
        var_type="str",
        required=False,
        default=None,
        sensitive=True,
        description="Databricks personal access token (SENSITIVE).",
        category="Databricks",
    ),

    # ---- Run configuration ----
    EnvVarSpec(
        name="MLFLOW_RUN_ID",
        var_type="str",
        required=False,
        default=None,
        sensitive=False,
        description="Resume / reattach to an existing run by ID.",
        category="Run Configuration",
    ),
    EnvVarSpec(
        name="MLFLOW_NESTED_RUN",
        var_type="bool",
        required=False,
        default="FALSE",
        sensitive=False,
        description="Enable nested runs inside the current run.",
        category="Run Configuration",
    ),
    EnvVarSpec(
        name="MLFLOW_TAGS",
        var_type="json",
        required=False,
        default=None,
        sensitive=False,
        description='JSON dict of tags, e.g. \'{"version": "1.0"}\'.',
        category="Run Configuration",
    ),
    EnvVarSpec(
        name="MLFLOW_ENABLE_SYSTEM_METRICS_LOGGING",
        var_type="bool",
        required=False,
        default="FALSE",
        sensitive=False,
        description="Log GPU / system metrics via MLflow system metrics.",
        category="Run Configuration",
    ),

    # ---- YOLOX-specific MLflow knobs ----
    EnvVarSpec(
        name="YOLOX_MLFLOW_RUN_NAME",
        var_type="str",
        required=False,
        default=None,
        sensitive=False,
        description="Custom run name (empty → MLflow assigns a random name).",
        category="YOLOX MLflow Options",
    ),
    EnvVarSpec(
        name="YOLOX_MLFLOW_LOG_MODEL_ARTIFACTS",
        var_type="bool",
        required=False,
        default="FALSE",
        sensitive=False,
        description="Upload model checkpoints as MLflow artifacts.",
        category="YOLOX MLflow Options",
    ),
    EnvVarSpec(
        name="YOLOX_MLFLOW_LOG_MODEL_PER_n_EPOCHS",
        var_type="int",
        required=False,
        default="30",
        sensitive=False,
        description="Upload checkpoint every N epochs (requires artifact logging).",
        category="YOLOX MLflow Options",
    ),
    EnvVarSpec(
        name="YOLOX_MLFLOW_LOG_NTH_EPOCH_MODELS",
        var_type="bool",
        required=False,
        default="FALSE",
        sensitive=False,
        description="Also upload per-epoch checkpoints alongside best_ckpt.",
        category="YOLOX MLflow Options",
    ),
    EnvVarSpec(
        name="YOLOX_MLFLOW_FLATTEN_PARAMS",
        var_type="bool",
        required=False,
        default="FALSE",
        sensitive=False,
        description="Flatten nested param dicts before logging.",
        category="YOLOX MLflow Options",
    ),
]

# Quick lookup by name
_SPEC_BY_NAME = {spec.name: spec for spec in MLFLOW_ENV_SPEC}  # type: Dict[str, EnvVarSpec]


# ---------------------------------------------------------------------------
# Value masking
# ---------------------------------------------------------------------------

def _mask_value(value, sensitive):
    # type: (Optional[str], bool) -> str
    """Return a display-safe representation of *value*.

    Sensitive values are replaced with ``***``.
    ``None`` is rendered as ``"(unset)"``.
    """
    if value is None:
        return "(unset)"
    if sensitive:
        return _SENSITIVE_MASK
    return value


# ---------------------------------------------------------------------------
# Single-variable validator (offline, no mlflow import)
# ---------------------------------------------------------------------------

def _validate_one(spec, raw_value):
    # type: (EnvVarSpec, Optional[str]) -> Dict[str, Any]
    """Validate one environment variable and return a result dict.

    Returns
    -------
    dict with keys: ``name``, ``status`` (``"valid"`` | ``"invalid"`` |
    ``"unset"``), ``value`` (masked), ``type``, ``default``, ``message``.
    """
    result = {
        "name": spec.name,
        "status": "unset",
        "value": _mask_value(raw_value, spec.sensitive),
        "type": spec.var_type,
        "required": spec.required,
        "default": spec.default,
        "message": "",
    }

    if raw_value is None or raw_value == "":
        result["status"] = "unset"
        if spec.required:
            result["status"] = "invalid"
            result["message"] = "Required variable is not set."
        else:
            result["message"] = "Not set; will use default ({!r}).".format(
                spec.default if spec.default is not None else "N/A"
            )
        return result

    # -- type-specific checks --
    if spec.var_type == "bool":
        upper = raw_value.strip().upper()
        if upper not in _VALID_BOOL_VALUES:
            result["status"] = "invalid"
            result["message"] = (
                "Invalid boolean value {!r}. "
                "Accepted: {}."
                .format(raw_value, ", ".join(sorted(_VALID_BOOL_VALUES)))
            )
        else:
            result["status"] = "valid"
            result["message"] = "OK (bool → {}).".format(
                "True" if upper in _TRUE_VALUES else "False"
            )

    elif spec.var_type == "int":
        try:
            int_val = int(raw_value)
            if int_val <= 0:
                result["status"] = "invalid"
                result["message"] = (
                    "Must be a positive integer, got {}.".format(int_val)
                )
            else:
                result["status"] = "valid"
                result["message"] = "OK (int → {}).".format(int_val)
        except ValueError:
            result["status"] = "invalid"
            result["message"] = (
                "Invalid integer value {!r}.".format(raw_value)
            )

    elif spec.var_type == "json":
        try:
            parsed = json.loads(raw_value)
            if not isinstance(parsed, dict):
                result["status"] = "invalid"
                result["message"] = (
                    "JSON must decode to a dict (object), got {}."
                    .format(type(parsed).__name__)
                )
            else:
                result["status"] = "valid"
                result["message"] = "OK ({} keys).".format(len(parsed))
        except (json.JSONDecodeError, ValueError) as exc:
            result["status"] = "invalid"
            result["message"] = "Invalid JSON: {}.".format(exc)

    elif spec.var_type == "str":
        # String is always structurally valid if non-empty, but we can
        # give a hint for URI-shaped variables.
        if "URI" in spec.name or "HOST" in spec.name:
            if _URI_RE.match(raw_value.strip()):
                result["status"] = "valid"
                result["message"] = "OK (URI format)."
            else:
                # Not a hard failure – some URI formats are exotic.
                result["status"] = "valid"
                result["message"] = (
                    "OK (value does not look like a standard URI; "
                    "MLflow may still accept it)."
                )
        else:
            result["status"] = "valid"
            result["message"] = "OK."

    return result


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_env_checklist(env=None):
    # type: (Optional[Dict[str, str]]) -> List[Dict[str, Any]]
    """Build a structured checklist for every variable in :data:`MLFLOW_ENV_SPEC`.

    Parameters
    ----------
    env : dict, optional
        Mapping to read values from.  Defaults to ``os.environ``.

    Returns
    -------
    list[dict]
        One result dict per spec entry (see :func:`_validate_one` for schema).
    """
    if env is None:
        env = os.environ

    results = []
    for spec in MLFLOW_ENV_SPEC:
        raw = env.get(spec.name)
        results.append(_validate_one(spec, raw))
    return results


def validate_env_config(env=None):
    # type: (Optional[Dict[str, str]]) -> Tuple[bool, List[Dict[str, Any]]]
    """Validate all MLflow-related environment variables **offline**.

    This never opens a network connection or imports ``mlflow``.

    Parameters
    ----------
    env : dict, optional
        Mapping to read values from.  Defaults to ``os.environ``.

    Returns
    -------
    (ok, results) : tuple[bool, list[dict]]
        *ok* is ``True`` when every variable is either unset (and optional)
        or valid.  *results* is the full checklist.
    """
    checklist = generate_env_checklist(env=env)
    ok = all(item["status"] != "invalid" for item in checklist)
    return ok, checklist


def generate_env_template(include_databricks=True):
    # type: (bool) -> str
    """Generate a ``.env`` file template with safe placeholder values.

    Sensitive variables receive placeholder strings (never real tokens).

    Parameters
    ----------
    include_databricks : bool
        If *False*, omit the Databricks section.

    Returns
    -------
    str
        Ready-to-paste ``.env`` content.
    """
    lines = [
        "# =============================================================",
        "# YOLOX MLflow Integration – Environment Variable Template",
        "# =============================================================",
        "# Copy this file to .env and fill in the values.",
        "# Sensitive values are shown as placeholders – NEVER commit real tokens.",
        "",
    ]

    prev_category = None
    for spec in MLFLOW_ENV_SPEC:
        if not include_databricks and spec.category == "Databricks":
            continue

        if spec.category != prev_category:
            lines.append("")
            lines.append("# --- {} ---".format(spec.category))
            prev_category = spec.category

        # Comment line with description
        lines.append("# {}".format(spec.description))

        if spec.sensitive:
            lines.append('# {}="<your_{}>"'.format(
                spec.name,
                spec.name.lower().replace("_", "-"),
            ))
        elif spec.default is not None:
            lines.append('{}="{}"'.format(spec.name, spec.default))
        else:
            lines.append('# {}=""'.format(spec.name))

    lines.append("")  # trailing newline
    return "\n".join(lines)


def print_env_report(env=None, show_all=True):
    # type: (Optional[Dict[str, str]], bool) -> str
    """Return a human-readable report string.

    Parameters
    ----------
    env : dict, optional
        Defaults to ``os.environ``.
    show_all : bool
        If *False*, omit variables that are unset and not required.

    Returns
    -------
    str
    """
    ok, checklist = validate_env_config(env=env)

    # Status symbols
    _ICON = {"valid": "[OK]", "invalid": "[!!]", "unset": "[--]"}

    if not show_all:
        checklist = [c for c in checklist
                     if c["status"] != "unset" or c["required"]]

    lines = [
        "=" * 68,
        "  YOLOX MLflow Environment Checklist",
        "=" * 68,
    ]

    prev_category = None
    for item in checklist:
        # Try to recover category from spec
        spec = _SPEC_BY_NAME.get(item["name"])
        cat = spec.category if spec else "Other"
        if cat != prev_category:
            lines.append("")
            lines.append("  {}:".format(cat))
            lines.append("  " + "-" * (len(cat) + 1))
            prev_category = cat

        icon = _ICON.get(item["status"], "[??]")
        req = "(required)" if item["required"] else "(optional)"
        val = item["value"]
        msg = item["message"]

        line = "    {} {:<42s} {:>10s}  = {}".format(
            icon, item["name"], req, val,
        )
        lines.append(line)
        if item["status"] == "invalid":
            lines.append("        ^^^ {}".format(msg))

    lines.append("")
    lines.append("-" * 68)
    if ok:
        lines.append("  Result: ALL CHECKS PASSED")
    else:
        n_invalid = sum(1 for c in checklist if c["status"] == "invalid")
        lines.append(
            "  Result: {} variable(s) FAILED validation".format(n_invalid)
        )
    lines.append("=" * 68)
    return "\n".join(lines)
