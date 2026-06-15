"""Tests for the release/version consistency checker."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from types import ModuleType


def _load_checker() -> ModuleType:
    path = Path(__file__).resolve().parent.parent / "scripts" / "check_release_consistency.py"
    spec = importlib.util.spec_from_file_location("check_release_consistency", path)
    if spec is None or spec.loader is None:  # pragma: no cover
        raise RuntimeError("Could not load the checker module.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


crc = _load_checker()
ROOT = Path(__file__).resolve().parent.parent


def test_repository_has_no_errors() -> None:
    """The project as checked out should pass the consistency checks."""
    findings = crc.run_checks(crc.load_context(ROOT))
    errors = [finding for finding in findings if finding.severity is crc.Severity.ERROR]
    assert errors == []


def test_detects_repository_owner_mismatch() -> None:
    """Disagreeing repository owners across project files raise an error."""
    ctx = crc.Context(
        root=ROOT,
        pyproject={"project": {"urls": {"Repository": "https://github.com/acme/widget"}}},
        zensical={"project": {"repo_name": "other/widget"}},
    )
    findings = crc.run_checks(ctx)
    link_errors = [
        finding for finding in findings if finding.check == "release-links" and finding.severity is crc.Severity.ERROR
    ]
    assert link_errors


def test_detects_untested_classifier() -> None:
    """A Python classifier with no matching CI job is reported as a warning."""
    ctx = crc.Context(
        root=ROOT,
        pyproject={
            "project": {
                "requires-python": ">=3.10",
                "classifiers": [
                    "Programming Language :: Python :: 3.10",
                    "Programming Language :: Python :: 3.99",
                ],
            },
        },
        ci={"jobs": {"tests": {"strategy": {"matrix": {"python-version": ["3.10"]}}}}},
    )
    findings = crc.run_checks(ctx)
    classifier_warnings = [
        finding for finding in findings if finding.check == "classifiers" and finding.severity is crc.Severity.WARN
    ]
    assert any("3.99" in finding.message for finding in classifier_warnings)
