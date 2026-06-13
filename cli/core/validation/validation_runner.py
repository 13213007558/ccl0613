"""Run template validation across dependency matrix cases."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from ..exceptions import TemplateRenderError, TemplateSyntaxError, TemplateValidationError
from ..validators import get_validator_registry

if TYPE_CHECKING:
    from cli.core.template import Template

    from .dependency_matrix import ValidationCase


@dataclass(frozen=True)
class ValidationFailure:
    """A failure from template, semantic, or kind-specific validation."""

    case_name: str
    stage: str
    message: str
    file_path: str = ""
    validator: str = ""


@dataclass(frozen=True)
class KindValidationFailure:
    """A kind-specific validation failure."""

    file_path: str
    message: str
    validator: str


@dataclass
class KindValidationResult:
    """Kind-specific validation result."""

    validator: str
    available: bool = True
    skipped: bool = False
    failures: list[KindValidationFailure] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    details: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.available and not self.failures


KindValidator = Callable[[dict[str, str], str], KindValidationResult]


@dataclass
class MatrixValidationSummary:
    """Aggregated validation results for a matrix run."""

    total_cases: int = 0
    failures: list[ValidationFailure] = field(default_factory=list)
    kind_available: bool = True
    kind_skipped_cases: set[str] = field(default_factory=set)

    @property
    def ok(self) -> bool:
        return not self.failures


class ValidationRunner:
    """Render validation cases and run semantic and optional kind validation."""

    def __init__(
        self,
        template: Template,
        cases: list[ValidationCase],
        *,
        semantic: bool = True,
        kind_validator: KindValidator | None = None,
    ) -> None:
        self.template = template
        self.cases = cases
        self.semantic = semantic
        self.kind_validator = kind_validator

    def run(self) -> MatrixValidationSummary:
        summary = MatrixValidationSummary(total_cases=len(self.cases))

        for case in self.cases:
            try:
                rendered_files, _ = self.template.render(case.variables)
            except (TemplateRenderError, TemplateSyntaxError, TemplateValidationError, ValueError) as exc:
                summary.failures.append(ValidationFailure(case_name=case.name, stage="tpl", message=str(exc)))
                continue

            if self.semantic:
                self._run_semantic(case.name, rendered_files, summary)

            if self.kind_validator is not None:
                self._run_kind(case.name, rendered_files, summary)

        return summary

    def _run_semantic(
        self,
        case_name: str,
        rendered_files: dict[str, str],
        summary: MatrixValidationSummary,
    ) -> None:
        registry = get_validator_registry()

        for file_path, content in rendered_files.items():
            result = registry.validate_file(content, file_path)
            for error in result.errors:
                validator = registry.get_validator(file_path)
                summary.failures.append(
                    ValidationFailure(
                        case_name=case_name,
                        stage="sem",
                        file_path=file_path,
                        validator=validator.__class__.__name__ if validator else "semantic",
                        message=error,
                    )
                )

    def _run_kind(
        self,
        case_name: str,
        rendered_files: dict[str, str],
        summary: MatrixValidationSummary,
    ) -> None:
        result = self.kind_validator(rendered_files, case_name)
        summary.kind_available = summary.kind_available and result.available

        if not result.available:
            summary.kind_skipped_cases.add(case_name)
            return

        if result.skipped:
            summary.kind_skipped_cases.add(case_name)
            return

        for failure in result.failures:
            summary.failures.append(
                ValidationFailure(
                    case_name=case_name,
                    stage="kind",
                    file_path=failure.file_path,
                    validator=failure.validator,
                    message=failure.message,
                )
            )


# ---------------------------------------------------------------------------
# JSON report helpers
# ---------------------------------------------------------------------------


def build_matrix_report(
    *,
    template_id: str,
    cases: list[ValidationCase],
    summary: MatrixValidationSummary,
    kind_requested: bool,
) -> dict:
    """Build a structured JSON-serializable report from matrix validation results.

    The report captures which dependency case, which file, and which validation
    stage failed — suitable for persisting as a CI artifact.
    """
    failures_by_case: dict[str, dict[str, list[ValidationFailure]]] = {}
    for failure in summary.failures:
        case_failures = failures_by_case.setdefault(failure.case_name, {})
        case_failures.setdefault(failure.stage, []).append(failure)

    case_results = []
    for case in cases:
        failed_stages = failures_by_case.get(case.name, {})
        case_entry: dict = {
            "name": case.name,
            "stages": {
                "tpl": "fail" if "tpl" in failed_stages else "pass",
                "sem": "fail" if "sem" in failed_stages else "pass",
                "kind": _report_kind_status(
                    failed_stages,
                    requested=kind_requested,
                    available=summary.kind_available,
                    skipped=case.name in summary.kind_skipped_cases,
                ),
            },
        }
        case_failures = (
            failed_stages.get("tpl", [])
            + failed_stages.get("sem", [])
            + failed_stages.get("kind", [])
        )
        if case_failures:
            case_entry["failures"] = [
                {
                    "stage": f.stage,
                    "file": f.file_path or None,
                    "validator": f.validator or None,
                    "message": f.message,
                }
                for f in case_failures
            ]
        case_results.append(case_entry)

    return {
        "version": 1,
        "template": template_id,
        "total_cases": summary.total_cases,
        "passed": sum(1 for c in case_results if "failures" not in c),
        "failed": sum(1 for c in case_results if "failures" in c),
        "cases": case_results,
    }


def _report_kind_status(
    failed_stages: dict[str, list[ValidationFailure]],
    *,
    requested: bool,
    available: bool,
    skipped: bool,
) -> str:
    if not requested:
        return "skip"
    if not available:
        return "missing"
    if any(
        "not available" in f.message or "unavailable" in f.message
        for f in failed_stages.get("kind", [])
    ):
        return "missing"
    if "kind" in failed_stages:
        return "fail"
    if skipped:
        return "skip"
    return "pass"


def write_matrix_report(
    report_path: str | Path,
    *,
    template_id: str,
    cases: list[ValidationCase],
    summary: MatrixValidationSummary,
    kind_requested: bool,
) -> None:
    """Build the matrix report and write it as JSON to *report_path*."""
    report = build_matrix_report(
        template_id=template_id,
        cases=cases,
        summary=summary,
        kind_requested=kind_requested,
    )
    Path(report_path).write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
