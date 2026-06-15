# -*- coding: utf-8 -*-

"""Tests for the error-code mapping, ModuleError behaviour, and recovery suggestions."""

import pytest

from matchering.log.codes import Code
from matchering.log.exceptions import ModuleError
from matchering.log.explanations import get_explanation_handler, get_recovery
from matchering.log import get_recovery as get_recovery_from_log


# ---------------------------------------------------------------------------
# Code enum stability
# ---------------------------------------------------------------------------

class TestCodeEnumStability:
    """Ensure existing error code numeric values never change."""

    EXPECTED_ERROR_CODES = {
        "ERROR_TARGET_LOADING": 4001,
        "ERROR_TARGET_LENGTH_IS_EXCEEDED": 4002,
        "ERROR_TARGET_LENGTH_IS_TOO_SMALL": 4003,
        "ERROR_TARGET_NUM_OF_CHANNELS_IS_EXCEEDED": 4004,
        "ERROR_TARGET_EQUALS_REFERENCE": 4005,
        "ERROR_REFERENCE_LOADING": 4101,
        "ERROR_REFERENCE_LENGTH_LENGTH_IS_EXCEEDED": 4102,
        "ERROR_REFERENCE_LENGTH_LENGTH_TOO_SMALL": 4103,
        "ERROR_REFERENCE_NUM_OF_CHANNELS_IS_EXCEEDED": 4104,
        "ERROR_UNKNOWN": 4201,
        "ERROR_VALIDATION": 4202,
    }

    @pytest.mark.parametrize("name,value", EXPECTED_ERROR_CODES.items())
    def test_error_code_value_unchanged(self, name, value):
        assert Code[name] == value, (
            f"Code.{name} was expected to be {value} but got {Code[name]}. "
            "Changing error code values breaks downstream integrators."
        )

    @pytest.mark.parametrize("name,value", EXPECTED_ERROR_CODES.items())
    def test_error_code_int_conversion(self, name, value):
        assert int(Code[name]) == value


# ---------------------------------------------------------------------------
# ModuleError behaviour
# ---------------------------------------------------------------------------

class TestModuleError:
    """Verify ModuleError keeps backward-compatible string format
    while exposing the Code attribute."""

    ERROR_CODES = [
        Code.ERROR_TARGET_LOADING,
        Code.ERROR_TARGET_LENGTH_IS_EXCEEDED,
        Code.ERROR_TARGET_LENGTH_IS_TOO_SMALL,
        Code.ERROR_TARGET_NUM_OF_CHANNELS_IS_EXCEEDED,
        Code.ERROR_TARGET_EQUALS_REFERENCE,
        Code.ERROR_REFERENCE_LOADING,
        Code.ERROR_REFERENCE_LENGTH_LENGTH_IS_EXCEEDED,
        Code.ERROR_REFERENCE_LENGTH_LENGTH_TOO_SMALL,
        Code.ERROR_REFERENCE_NUM_OF_CHANNELS_IS_EXCEEDED,
        Code.ERROR_UNKNOWN,
        Code.ERROR_VALIDATION,
    ]

    @pytest.mark.parametrize("code", ERROR_CODES)
    def test_code_attribute_stored(self, code):
        err = ModuleError(code)
        assert err.code is code
        assert err.code == code
        assert int(err.code) == int(code)

    @pytest.mark.parametrize("code", ERROR_CODES)
    def test_string_format_contains_code_and_message(self, code):
        err = ModuleError(code)
        msg = str(err)
        # Must contain the numeric code prefix (show_codes=True behaviour)
        assert msg.startswith(f"{int(code)}:")
        # Must contain a non-empty description after the colon
        description = msg.split(": ", 1)[1]
        assert len(description) > 0

    @pytest.mark.parametrize("code", ERROR_CODES)
    def test_string_format_unchanged_from_verbose_handler(self, code):
        """ModuleError always uses show_codes=True regardless of user setting."""
        err = ModuleError(code)
        handler = get_explanation_handler(show_codes=True)
        assert str(err) == handler(code)

    def test_is_exception(self):
        assert issubclass(ModuleError, Exception)

    def test_can_be_caught_and_inspected(self):
        with pytest.raises(ModuleError) as exc_info:
            raise ModuleError(Code.ERROR_TARGET_LOADING)
        assert exc_info.value.code == Code.ERROR_TARGET_LOADING
        assert "4001" in str(exc_info.value)


# ---------------------------------------------------------------------------
# show_codes behaviour (backward compatibility)
# ---------------------------------------------------------------------------

class TestShowCodes:
    """Ensure the existing show_codes mechanism is untouched."""

    def test_handler_without_codes(self):
        handler = get_explanation_handler(show_codes=False)
        msg = handler(Code.ERROR_TARGET_LOADING)
        # Should NOT start with the numeric code
        assert not msg.startswith("4001")
        assert "TARGET" in msg

    def test_handler_with_codes(self):
        handler = get_explanation_handler(show_codes=True)
        msg = handler(Code.ERROR_TARGET_LOADING)
        assert msg.startswith("4001:")

    def test_info_codes_also_work(self):
        handler_plain = get_explanation_handler(show_codes=False)
        handler_verbose = get_explanation_handler(show_codes=True)
        assert handler_plain(Code.INFO_LOADING) == "Loading and analysis"
        assert handler_verbose(Code.INFO_LOADING) == "2003: Loading and analysis"

    def test_warning_codes_also_work(self):
        handler_plain = get_explanation_handler(show_codes=False)
        handler_verbose = get_explanation_handler(show_codes=True)
        msg_plain = handler_plain(Code.WARNING_TARGET_IS_CLIPPING)
        msg_verbose = handler_verbose(Code.WARNING_TARGET_IS_CLIPPING)
        assert not msg_plain.startswith("3001")
        assert msg_verbose.startswith("3001:")


# ---------------------------------------------------------------------------
# Recovery suggestions mapping
# ---------------------------------------------------------------------------

ALL_ERROR_CODES = [
    Code.ERROR_TARGET_LOADING,
    Code.ERROR_TARGET_LENGTH_IS_EXCEEDED,
    Code.ERROR_TARGET_LENGTH_IS_TOO_SMALL,
    Code.ERROR_TARGET_NUM_OF_CHANNELS_IS_EXCEEDED,
    Code.ERROR_TARGET_EQUALS_REFERENCE,
    Code.ERROR_REFERENCE_LOADING,
    Code.ERROR_REFERENCE_LENGTH_LENGTH_IS_EXCEEDED,
    Code.ERROR_REFERENCE_LENGTH_LENGTH_TOO_SMALL,
    Code.ERROR_REFERENCE_NUM_OF_CHANNELS_IS_EXCEEDED,
    Code.ERROR_UNKNOWN,
    Code.ERROR_VALIDATION,
]

NON_ERROR_CODES = [
    Code.INFO_UPLOADING,
    Code.INFO_WAITING,
    Code.INFO_LOADING,
    Code.INFO_MATCHING_LEVELS,
    Code.INFO_MATCHING_FREQS,
    Code.INFO_CORRECTING_LEVELS,
    Code.INFO_FINALIZING,
    Code.INFO_EXPORTING,
    Code.INFO_MAKING_PREVIEWS,
    Code.INFO_COMPLETED,
    Code.INFO_TARGET_IS_MONO,
    Code.INFO_REFERENCE_IS_MONO,
    Code.INFO_REFERENCE_IS_RESAMPLED,
    Code.INFO_REFERENCE_IS_LOSSY,
    Code.WARNING_TARGET_IS_CLIPPING,
    Code.WARNING_TARGET_LIMITER_IS_APPLIED,
    Code.WARNING_TARGET_IS_RESAMPLED,
    Code.WARNING_TARGET_IS_LOSSY,
]


class TestGetRecovery:
    """Verify the get_recovery() public API."""

    @pytest.mark.parametrize("code", ALL_ERROR_CODES)
    def test_every_error_code_has_recovery(self, code):
        suggestion = get_recovery(code)
        assert suggestion is not None, (
            f"Missing recovery suggestion for {code.name} ({int(code)})"
        )
        assert isinstance(suggestion, str)
        assert len(suggestion) > 10, (
            f"Recovery suggestion for {code.name} is suspiciously short"
        )

    @pytest.mark.parametrize("code", NON_ERROR_CODES)
    def test_non_error_codes_return_none(self, code):
        assert get_recovery(code) is None, (
            f"Info/warning code {code.name} should not have a recovery suggestion"
        )

    def test_recovery_is_exported_from_log_package(self):
        """Integrators should be able to import from matchering.log."""
        assert get_recovery_from_log is get_recovery

    @pytest.mark.parametrize("code", ALL_ERROR_CODES)
    def test_recovery_via_caught_exception(self, code):
        """End-to-end: catch ModuleError, then look up recovery via e.code."""
        try:
            raise ModuleError(code)
        except ModuleError as e:
            suggestion = get_recovery(e.code)
            assert suggestion is not None
            assert isinstance(suggestion, str)


class TestRecoveryContent:
    """Spot-check that recovery messages contain useful keywords."""

    def test_loading_error_mentions_file(self):
        msg = get_recovery(Code.ERROR_TARGET_LOADING)
        assert "file" in msg.lower()

    def test_length_exceeded_mentions_trim(self):
        msg = get_recovery(Code.ERROR_TARGET_LENGTH_IS_EXCEEDED)
        assert "trim" in msg.lower() or "short" in msg.lower()

    def test_length_too_small_mentions_longer(self):
        msg = get_recovery(Code.ERROR_TARGET_LENGTH_IS_TOO_SMALL)
        assert "longer" in msg.lower() or "long" in msg.lower()

    def test_channels_mentions_mono_or_stereo(self):
        msg = get_recovery(Code.ERROR_TARGET_NUM_OF_CHANNELS_IS_EXCEEDED)
        assert "stereo" in msg.lower() or "mono" in msg.lower()

    def test_equals_reference_mentions_different(self):
        msg = get_recovery(Code.ERROR_TARGET_EQUALS_REFERENCE)
        assert "different" in msg.lower() or "identical" in msg.lower()

    def test_reference_loading_mentions_file(self):
        msg = get_recovery(Code.ERROR_REFERENCE_LOADING)
        assert "file" in msg.lower()

    def test_reference_length_exceeded_mentions_trim(self):
        msg = get_recovery(Code.ERROR_REFERENCE_LENGTH_LENGTH_IS_EXCEEDED)
        assert "trim" in msg.lower() or "short" in msg.lower()

    def test_reference_length_too_small_mentions_longer(self):
        msg = get_recovery(Code.ERROR_REFERENCE_LENGTH_LENGTH_TOO_SMALL)
        assert "longer" in msg.lower() or "long" in msg.lower()

    def test_reference_channels_mentions_mono_or_stereo(self):
        msg = get_recovery(Code.ERROR_REFERENCE_NUM_OF_CHANNELS_IS_EXCEEDED)
        assert "stereo" in msg.lower() or "mono" in msg.lower()

    def test_validation_mentions_report(self):
        msg = get_recovery(Code.ERROR_VALIDATION)
        assert "report" in msg.lower() or "develop" in msg.lower() or "support" in msg.lower()
