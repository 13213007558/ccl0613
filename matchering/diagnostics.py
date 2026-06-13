# -*- coding: utf-8 -*-

"""
Matchering - Audio Matching and Mastering Python Library
Copyright (C) 2016-2022 Sergree

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class Severity(Enum):
    """Maps to existing log severity levels (INFO / WARNING / ERROR)."""

    OK = "ok"
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


# ---------------------------------------------------------------------------
# Individual findings -- one per validation dimension
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LengthFinding:
    severity: Severity
    length_samples: int
    min_samples: int
    max_samples: int
    length_seconds: float
    code: Optional[int] = None


@dataclass(frozen=True)
class ChannelFinding:
    severity: Severity
    channels: int
    is_mono: bool
    code: Optional[int] = None


@dataclass(frozen=True)
class SampleRateFinding:
    severity: Severity
    sample_rate: int
    internal_sample_rate: int
    needs_resample: bool
    code: Optional[int] = None


@dataclass(frozen=True)
class ClippingFinding:
    severity: Severity
    status: str  # "clean" | "clipping" | "limited" | "not_target"
    max_value: Optional[float] = None
    max_count: Optional[int] = None
    clipping_threshold: Optional[int] = None
    limiting_threshold: Optional[int] = None
    code: Optional[int] = None


@dataclass(frozen=True)
class EqualityFinding:
    severity: Severity
    are_equal: bool
    code: Optional[int] = None


@dataclass(frozen=True)
class CompoundFinding:
    """Post-analysis compound validation (mirrors core.py final sanity check)."""

    severity: Severity
    sample_rates_match: bool
    channels_match: bool
    lengths_sufficient: bool
    code: Optional[int] = None


# ---------------------------------------------------------------------------
# Aggregate results
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DiagnosticResult:
    """Single-file diagnostic report."""

    length: LengthFinding
    channels: ChannelFinding
    sample_rate: SampleRateFinding
    clipping: ClippingFinding

    @property
    def has_errors(self) -> bool:
        return any(
            f.severity == Severity.ERROR
            for f in (self.length, self.channels, self.sample_rate, self.clipping)
        )

    @property
    def has_warnings(self) -> bool:
        return any(
            f.severity == Severity.WARNING
            for f in (self.length, self.channels, self.sample_rate, self.clipping)
        )

    @property
    def would_process(self) -> bool:
        """True if check() would NOT raise -- no ERROR-level findings."""
        return not self.has_errors


@dataclass(frozen=True)
class PairDiagnosticResult:
    """Combined target+reference diagnostic report."""

    target: DiagnosticResult
    reference: DiagnosticResult
    equality: EqualityFinding
    compound: CompoundFinding

    @property
    def has_errors(self) -> bool:
        return (
            self.target.has_errors
            or self.reference.has_errors
            or self.equality.severity == Severity.ERROR
            or self.compound.severity == Severity.ERROR
        )

    @property
    def would_process(self) -> bool:
        return not self.has_errors
