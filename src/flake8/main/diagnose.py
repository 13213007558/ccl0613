"""Diagnostic utilities for per-file-ignores configuration."""
from __future__ import annotations

import logging
import os
from typing import NamedTuple

from flake8 import utils


LOG = logging.getLogger(__name__)


class _MatchedRule(NamedTuple):
    pattern: str
    codes: list[str]


class FileDiagnosis(NamedTuple):
    """Diagnosis result for a single file."""

    filename: str
    matched_rules: list[_MatchedRule]
    effective_extend_ignore: list[str]


def diagnose_per_file_ignores(
    per_file_ignores_value: str,
    filenames: list[str],
    base_extend_ignore: list[str] | None = None,
) -> list[FileDiagnosis]:
    """Diagnose which per-file-ignore rules apply to the given files.

    Reuses the same parsing (:func:`utils.parse_files_to_codes_mapping`)
    and glob matching (:func:`utils.matches_filename`) that the normal
    lint pipeline uses, so the results are consistent with what flake8
    would actually apply during a check run.

    :param per_file_ignores_value:
        The raw ``per-file-ignores`` configuration string (the same
        value stored in ``options.per_file_ignores``).
    :param filenames:
        File paths to diagnose.
    :param base_extend_ignore:
        Codes already present via ``--extend-ignore`` (or the config
        equivalent).  These are merged with the per-file codes to
        produce the *effective* extended ignore list.
    :returns:
        A list of :class:`FileDiagnosis`, one per *filename*, in the
        same order.
    """
    base_extends = list(base_extend_ignore or [])
    parsed_rules = utils.parse_files_to_codes_mapping(per_file_ignores_value)

    results: list[FileDiagnosis] = []
    for filename in filenames:
        matched_rules: list[_MatchedRule] = []
        all_per_file_codes: list[str] = []

        for pattern, codes in parsed_rules:
            normalized_pattern = utils.normalize_path(pattern)
            if utils.matches_filename(
                filename,
                patterns=[normalized_pattern],
                log_message=(
                    "[diagnose] pattern=%(whether)s%(path)s"
                ),
                logger=LOG,
            ):
                matched_rules.append(
                    _MatchedRule(pattern=pattern, codes=list(codes)),
                )
                all_per_file_codes.extend(codes)

        # "扩展的 ignore code" = per-file codes ∪ --extend-ignore codes
        effective_codes = sorted(set(all_per_file_codes + base_extends))

        results.append(
            FileDiagnosis(
                filename=filename,
                matched_rules=matched_rules,
                effective_extend_ignore=effective_codes,
            ),
        )

    return results


def print_diagnosis(results: list[FileDiagnosis]) -> None:
    """Pretty-print the output of :func:`diagnose_per_file_ignores`.

    The output is designed for human consumption on the terminal and
    is intentionally *not* the normal lint format so the two can
    never be confused.
    """
    for i, result in enumerate(results):
        if i > 0:
            print()

        print(f"File: {os.path.normpath(result.filename)}")

        if not result.matched_rules:
            print("  No per-file-ignores rules matched.")
        else:
            print("  Matched per-file-ignores rules:")
            for rule in result.matched_rules:
                print(f"    {rule.pattern}: {', '.join(rule.codes)}")
            if result.effective_extend_ignore:
                print(
                    "  Effective extended ignore codes: "
                    f"{', '.join(result.effective_extend_ignore)}",
                )
