# -*- coding: utf-8 -*-
"""Tests for the lightweight installation self-check (``--check-install``).

Everything that depends on the host environment (which binaries / Python
packages happen to be installed) is monkeypatched, so these tests are
deterministic and run anywhere -- including CI machines without ffmpeg. They
also pin the "cheap and side-effect free" contract: no real subprocess other
than a best-effort ``ffmpeg -version``, and never ``subprocess.Popen``.
"""
import io
import os

import pytest

from ffsubsync import self_check
from ffsubsync.constants import SUBSYNC_RESOURCES_ENV_MAGIC
from ffsubsync.ffmpeg_utils import ffmpeg_bin_path
from ffsubsync.ffsubsync import make_parser
from ffsubsync.self_check import (
    CheckResult,
    SECTION_BINARIES,
    SECTION_GUI,
    SECTION_REQUIRED,
    SECTION_VAD,
    check_installation,
    exit_code,
    format_report,
    run_self_check,
)


class _FakeProc:
    def __init__(self, stdout=b"ffmpeg version 9.9.9-test\n  config\n"):
        self.stdout = stdout


def _result(results, name):
    """Return the single CheckResult with *name* (raises if absent)."""
    return next(r for r in results if r.name == name)


def _patch_run(monkeypatch, stdout=b"ffmpeg version 9.9.9-test\n"):
    """Stub ``subprocess.run`` so no real ffmpeg is executed; record argv."""
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return _FakeProc(stdout)

    monkeypatch.setattr("ffsubsync.self_check.subprocess.run", fake_run)
    return calls


def _patch_importable(monkeypatch, present=True, missing=()):
    missing = set(missing)

    def fake_importable(name):
        if name in missing:
            return False
        return present

    monkeypatch.setattr("ffsubsync.self_check._is_importable", fake_importable)


def _patch_resolve(monkeypatch, resolver):
    monkeypatch.setattr("ffsubsync.self_check._resolve_binary", resolver)


def _all_present(monkeypatch, missing=()):
    """Make every dependency and binary look available (minus *missing* imports)."""
    _patch_importable(monkeypatch, present=True, missing=missing)
    _patch_resolve(monkeypatch, lambda name, ffmpeg_path=None: "/fake/bin/" + name)
    return _patch_run(monkeypatch)


# --------------------------------------------------------------------------- #
# _resolve_binary
# --------------------------------------------------------------------------- #
def test_resolve_binary_searches_path(monkeypatch):
    monkeypatch.setattr(
        "ffsubsync.self_check.shutil.which", lambda name: "/usr/bin/" + name
    )
    # no ffmpeg_path -> ffmpeg_bin_path returns a bare name -> PATH search
    assert self_check._resolve_binary("ffmpeg") == "/usr/bin/ffmpeg"

    monkeypatch.setattr("ffsubsync.self_check.shutil.which", lambda name: None)
    assert self_check._resolve_binary("ffmpeg") is None


def test_resolve_binary_uses_absolute_path_when_present(tmp_path):
    # ffmpeg_bin_path joins the resources dir with the (platform) binary name
    expected = ffmpeg_bin_path("ffmpeg", False, ffmpeg_resources_path=str(tmp_path))
    binary = tmp_path / os.path.basename(expected)  # e.g. ffmpeg or ffmpeg.exe
    binary.write_text("#!/bin/sh\n")
    binary.chmod(0o755)
    assert self_check._resolve_binary("ffmpeg", str(tmp_path)) == str(binary)


def test_resolve_binary_absolute_path_missing_returns_none(tmp_path):
    # resources dir exists but contains no ffmpeg binary
    assert self_check._resolve_binary("ffmpeg", str(tmp_path)) is None


# --------------------------------------------------------------------------- #
# run_self_check / exit_code -- healthy environment
# --------------------------------------------------------------------------- #
def test_all_present_passes_and_reports_binary_version(monkeypatch):
    _all_present(monkeypatch)
    results = run_self_check()
    assert exit_code(results) == 0
    assert all(r.ok for r in results if r.required)
    ffmpeg = _result(results, "ffmpeg")
    assert ffmpeg.ok and ffmpeg.required
    assert "9.9.9-test" in ffmpeg.detail and "/fake/bin/ffmpeg" in ffmpeg.detail
    assert "all required components are available" in format_report(results)


def test_check_installation_returns_zero_and_prints(monkeypatch):
    _all_present(monkeypatch)
    buf = io.StringIO()
    rc = check_installation(file=buf)
    assert rc == 0
    out = buf.getvalue()
    assert "ffsubsync installation self-check" in out
    assert "all required components are available" in out


def test_ffmpeg_path_is_forwarded_to_resolution(monkeypatch):
    seen = {}

    def resolver(name, ffmpeg_path=None):
        seen[name] = ffmpeg_path
        return "/fake/bin/" + name

    _patch_importable(monkeypatch, present=True)
    _patch_resolve(monkeypatch, resolver)
    _patch_run(monkeypatch)
    run_self_check(ffmpeg_path="/opt/ffmpeg")
    assert seen["ffmpeg"] == "/opt/ffmpeg"
    assert seen["ffprobe"] == "/opt/ffmpeg"


# --------------------------------------------------------------------------- #
# Missing required components -> failure
# --------------------------------------------------------------------------- #
def test_missing_binaries_fail_with_hint(monkeypatch):
    _patch_importable(monkeypatch, present=True)
    _patch_resolve(monkeypatch, lambda name, ffmpeg_path=None: None)
    # if a binary is unresolved we must not even try to run it
    monkeypatch.setattr(
        "ffsubsync.self_check.subprocess.run",
        lambda *a, **k: pytest.fail("should not probe an unresolved binary"),
    )
    results = run_self_check()
    assert exit_code(results) == 1
    for name in ("ffmpeg", "ffprobe"):
        res = _result(results, name)
        assert res.ok is False and res.required is True
        assert res.detail == "not found"
        assert "ffmpeg" in res.hint.lower()


def test_missing_required_dependency_fails(monkeypatch):
    _patch_resolve(monkeypatch, lambda name, ffmpeg_path=None: "/fake/bin/" + name)
    _patch_run(monkeypatch)
    _patch_importable(monkeypatch, present=True, missing={"numpy"})
    results = run_self_check()
    numpy_res = _result(results, "numpy")
    assert numpy_res.ok is False and numpy_res.required is True
    assert numpy_res.section == SECTION_REQUIRED
    assert "pip install numpy" in numpy_res.hint
    assert exit_code(results) == 1


# --------------------------------------------------------------------------- #
# Optional components are reported but never fail the check
# --------------------------------------------------------------------------- #
def test_optional_torch_and_gooey_missing_is_not_a_failure(monkeypatch):
    _patch_resolve(monkeypatch, lambda name, ffmpeg_path=None: "/fake/bin/" + name)
    _patch_run(monkeypatch)
    _patch_importable(monkeypatch, present=True, missing={"torch", "gooey", "requests"})
    results = run_self_check()

    torch_res = _result(results, "silero / fused (torch)")
    assert torch_res.ok is False and torch_res.required is False
    assert torch_res.section == SECTION_VAD
    assert "torch" in torch_res.hint

    gooey_res = _result(results, "gooey (GUI framework)")
    assert gooey_res.ok is False and gooey_res.required is False
    assert gooey_res.section == SECTION_GUI

    # optional pieces missing must NOT make the command fail (CI-friendly)
    assert exit_code(results) == 0


def test_present_optional_torch_notes_enabled_backends(monkeypatch):
    _all_present(monkeypatch)
    results = run_self_check()
    torch_res = _result(results, "silero / fused (torch)")
    assert torch_res.ok is True
    assert "silero" in torch_res.detail and "fused" in torch_res.detail


# --------------------------------------------------------------------------- #
# Encoding-detector group: at least one of cchardet/charset_normalizer/chardet
# --------------------------------------------------------------------------- #
def test_encoding_detector_group_fails_when_none_present(monkeypatch):
    _patch_resolve(monkeypatch, lambda name, ffmpeg_path=None: "/fake/bin/" + name)
    _patch_run(monkeypatch)
    _patch_importable(
        monkeypatch,
        present=True,
        missing={"cchardet", "charset_normalizer", "chardet"},
    )
    results = run_self_check()
    enc = _result(results, "encoding detector")
    assert enc.ok is False and enc.required is True
    assert "charset_normalizer" in enc.hint
    assert exit_code(results) == 1


def test_encoding_detector_group_ok_with_one_present(monkeypatch):
    _patch_resolve(monkeypatch, lambda name, ffmpeg_path=None: "/fake/bin/" + name)
    _patch_run(monkeypatch)
    # only charset_normalizer importable among the three detectors
    _patch_importable(monkeypatch, present=True, missing={"cchardet", "chardet"})
    results = run_self_check()
    enc = _result(results, "encoding detector")
    assert enc.ok is True and enc.required is True
    assert "charset_normalizer" in enc.detail


# --------------------------------------------------------------------------- #
# GUI resource path
# --------------------------------------------------------------------------- #
def test_gui_resource_path_unset_is_informational(monkeypatch):
    monkeypatch.delenv(SUBSYNC_RESOURCES_ENV_MAGIC, raising=False)
    res = self_check._gui_resource_path_result()
    assert res.ok is True and res.required is False and res.info is True
    assert "not set" in res.detail
    assert self_check._marker(res) == "[INFO]"


def test_gui_resource_path_present(monkeypatch, tmp_path):
    (tmp_path / "img").mkdir()
    monkeypatch.setenv(SUBSYNC_RESOURCES_ENV_MAGIC, str(tmp_path))
    res = self_check._gui_resource_path_result()
    assert res.ok is True and res.required is False and res.info is False
    assert "img/ present" in res.detail


def test_gui_resource_path_set_but_missing_img_is_not_required_failure(
    monkeypatch, tmp_path
):
    monkeypatch.setenv(SUBSYNC_RESOURCES_ENV_MAGIC, str(tmp_path))
    res = self_check._gui_resource_path_result()
    assert res.ok is False and res.required is False  # surfaced, but never fatal
    assert "img/ is missing" in res.detail
    assert exit_code([res]) == 0
    assert self_check._marker(res) == "[ -- ]"


# --------------------------------------------------------------------------- #
# Report formatting
# --------------------------------------------------------------------------- #
def test_format_report_has_all_sections_and_markers(monkeypatch):
    _all_present(monkeypatch)
    report = format_report(run_self_check())
    for section in (SECTION_BINARIES, SECTION_REQUIRED, SECTION_VAD, SECTION_GUI):
        assert section + ":" in report
    assert "[ OK ]" in report


def test_format_report_shows_failures_and_hints(monkeypatch):
    _patch_importable(monkeypatch, present=True)
    _patch_resolve(monkeypatch, lambda name, ffmpeg_path=None: None)
    monkeypatch.setattr("ffsubsync.self_check.subprocess.run", lambda *a, **k: None)
    report = format_report(run_self_check())
    assert "[FAIL]" in report
    assert "->" in report  # a fix suggestion is printed for the failure
    assert "Summary:" in report


def test_marker_levels():
    ok = CheckResult(SECTION_BINARIES, "x", ok=True, required=True)
    fail = CheckResult(SECTION_BINARIES, "x", ok=False, required=True)
    optional_absent = CheckResult(SECTION_VAD, "x", ok=False, required=False)
    info = CheckResult(SECTION_GUI, "x", ok=True, required=False, info=True)
    assert self_check._marker(ok) == "[ OK ]"
    assert self_check._marker(fail) == "[FAIL]"
    assert self_check._marker(optional_absent) == "[ -- ]"
    assert self_check._marker(info) == "[INFO]"


# --------------------------------------------------------------------------- #
# CLI wiring
# --------------------------------------------------------------------------- #
def test_cli_flag_parses():
    assert make_parser().parse_args(["--check-install"]).check_install is True
    assert make_parser().parse_args(["--self-check"]).check_install is True
    assert make_parser().parse_args([]).check_install is False


# --------------------------------------------------------------------------- #
# Contract: cheap & side-effect free (no media, no Popen, only `-version`)
# --------------------------------------------------------------------------- #
def test_self_check_only_runs_version_and_never_popen(monkeypatch):
    _patch_importable(monkeypatch, present=True)
    _patch_resolve(monkeypatch, lambda name, ffmpeg_path=None: "/fake/bin/" + name)

    runs = []

    def recording_run(args, **kwargs):
        runs.append(args)
        # every subprocess invocation must be a bare `<binary> -version` probe
        assert args[1:] == ["-version"], args
        return _FakeProc()

    monkeypatch.setattr("ffsubsync.self_check.subprocess.run", recording_run)
    monkeypatch.setattr(
        "ffsubsync.self_check.subprocess.Popen",
        lambda *a, **k: pytest.fail("self-check must not spawn long-running processes"),
    )

    run_self_check()
    # ffmpeg + ffprobe each probed exactly once for their version
    assert len(runs) == 2
    assert all(call[1:] == ["-version"] for call in runs)
