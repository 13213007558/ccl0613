# -*- coding: utf-8 -*-
"""Lightweight installation self-check for ffsubsync.

This implements the ``--check-install`` command. It verifies that the things a
fresh install needs are actually present:

* the ``ffmpeg`` / ``ffprobe`` binaries (resolved exactly the way the rest of
  ffsubsync resolves them, via :func:`ffsubsync.ffmpeg_utils.ffmpeg_bin_path`),
* the required Python dependencies (including at least one encoding detector,
  which the subtitle parser needs for ``--encoding infer``),
* the voice-activity-detection backends (webrtc / auditok are required; the
  silero / fused backends need the optional ``torch`` dependency),
* the GUI framework and bundled resource paths.

It is deliberately cheap and side-effect free so it is safe to run in CI and on
a user's machine: it never decodes media, never opens a network connection, and
never imports or downloads a VAD model. Optional-dependency availability is
probed with :func:`importlib.util.find_spec` (so e.g. ``torch`` is *not*
imported), and the only subprocess it may run is a best-effort ``ffmpeg
-version`` to enrich the report -- a binary that resolves is considered present
even if that probe fails.

Only missing *required* components make the command exit non-zero; missing
optional pieces (torch, gooey, un-bundled GUI resources) are reported but do not
fail the check.
"""
import importlib.util
import os
import shutil
import subprocess
import sys
from typing import List, NamedTuple, Optional, Sequence, TextIO

from ffsubsync.constants import DEFAULT_VAD, SUBSYNC_RESOURCES_ENV_MAGIC
from ffsubsync.ffmpeg_utils import ffmpeg_bin_path

try:
    from importlib import metadata as _importlib_metadata
except ImportError:  # pragma: no cover - Python < 3.8 without the backport
    try:
        import importlib_metadata as _importlib_metadata  # type: ignore
    except ImportError:  # pragma: no cover
        _importlib_metadata = None  # type: ignore


# Section headers, in the order they are reported.
SECTION_BINARIES = "Core binaries"
SECTION_REQUIRED = "Required Python dependencies"
SECTION_VAD = "Voice activity detection (VAD) backends"
SECTION_GUI = "GUI resources (optional)"

_SECTION_ORDER = (
    SECTION_BINARIES,
    SECTION_REQUIRED,
    SECTION_VAD,
    SECTION_GUI,
)

# Encoding detectors the subtitle parser tries (in this order) for `--encoding
# infer`; at least one must be importable or inference fails.
_ENCODING_DETECTORS = (
    ("cchardet", "faust-cchardet"),
    ("charset_normalizer", "charset-normalizer"),
    ("chardet", "chardet"),
)


class CheckResult(NamedTuple):
    """Outcome of a single self-check item.

    ``ok`` is whether the item is available/healthy and ``required`` is whether
    its absence should make the whole check fail (see :func:`exit_code`).
    ``detail`` is a short human-readable status (e.g. a version or path) and
    ``hint`` is a fix suggestion shown only when the item is not ``ok``.
    ``info`` flags purely-informational items (rendered ``[INFO]``).
    """

    section: str
    name: str
    ok: bool
    required: bool
    detail: str = ""
    hint: str = ""
    info: bool = False


def _is_importable(import_name: str) -> bool:
    """Return whether *import_name* can be imported, without importing it.

    Uses :func:`importlib.util.find_spec` so heavy/optional modules (e.g.
    ``torch``) are never actually imported.
    """
    try:
        return importlib.util.find_spec(import_name) is not None
    except Exception:
        # find_spec raises (e.g. ModuleNotFoundError) when a parent package is
        # missing; treat any failure as "not importable".
        return False


def _dist_version(*dist_names: str) -> str:
    """Best-effort distribution version for the first name that resolves."""
    if _importlib_metadata is None:
        return ""
    for name in dist_names:
        try:
            return _importlib_metadata.version(name)
        except Exception:
            continue
    return ""


def _resolve_binary(name: str, ffmpeg_path: Optional[str] = None) -> Optional[str]:
    """Resolve *name* to a usable executable path, mirroring ffsubsync's lookup.

    Delegates to :func:`ffmpeg_bin_path` (so ``--ffmpeg-path`` and the bundled
    resources env var are honored). If that yields a concrete path, it must
    exist and be executable; otherwise the name is searched on ``PATH``.
    Returns the resolved path, or ``None`` if it cannot be found.
    """
    candidate = ffmpeg_bin_path(name, False, ffmpeg_resources_path=ffmpeg_path)
    if os.path.dirname(candidate):
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
        return None
    return shutil.which(candidate)


def _binary_version(path: str) -> str:
    """Best-effort first line of ``<path> -version`` (never raises).

    Running ``-version`` does not touch any media; failures (missing/corrupt
    binary, timeout) just yield an empty string so the report can omit it.
    """
    try:
        proc = subprocess.run(
            [path, "-version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=15,
        )
    except Exception:
        return ""
    out = proc.stdout.decode("utf-8", "replace") if proc.stdout else ""
    lines = out.splitlines()
    return lines[0].strip() if lines else ""


def _binary_result(name: str, ffmpeg_path: Optional[str], hint: str) -> CheckResult:
    path = _resolve_binary(name, ffmpeg_path)
    if path is None:
        return CheckResult(
            SECTION_BINARIES, name, ok=False, required=True, detail="not found", hint=hint
        )
    version = _binary_version(path)
    detail = "{} ({})".format(version, path) if version else "found at {}".format(path)
    return CheckResult(SECTION_BINARIES, name, ok=True, required=True, detail=detail)


def _import_result(
    section: str,
    name: str,
    import_name: str,
    dist_names: Sequence[str],
    required: bool,
    hint: str,
    present_detail: Optional[str] = None,
) -> CheckResult:
    if _is_importable(import_name):
        version = _dist_version(*dist_names)
        detail = version or "installed"
        if present_detail:
            detail = "{} -- {}".format(detail, present_detail) if version else present_detail
        return CheckResult(section, name, ok=True, required=required, detail=detail)
    detail = "not installed" if required else "not installed (optional)"
    return CheckResult(section, name, ok=False, required=required, detail=detail, hint=hint)


def _binary_results(ffmpeg_path: Optional[str]) -> List[CheckResult]:
    return [
        _binary_result(
            "ffmpeg",
            ffmpeg_path,
            "Install ffmpeg (https://ffmpeg.org/download.html or your package "
            "manager), make sure it is on PATH, or pass --ffmpeg-path <dir>.",
        ),
        _binary_result(
            "ffprobe",
            ffmpeg_path,
            "ffprobe ships with ffmpeg; install ffmpeg, ensure ffprobe is on "
            "PATH, or pass --ffmpeg-path <dir>.",
        ),
    ]


def _required_dependency_results() -> List[CheckResult]:
    # (display name, import name, distribution name(s) for version lookup)
    libs = [
        ("numpy", "numpy", ("numpy",)),
        ("ffmpeg-python", "ffmpeg", ("ffmpeg-python",)),
        ("srt", "srt", ("srt",)),
        ("pysubs2", "pysubs2", ("pysubs2",)),
        ("tqdm", "tqdm", ("tqdm",)),
        ("rich", "rich", ("rich",)),
        ("typing_extensions", "typing_extensions", ("typing_extensions", "typing-extensions")),
    ]
    results = [
        _import_result(
            SECTION_REQUIRED,
            display,
            import_name,
            dist_names,
            required=True,
            hint="pip install {}".format(display),
        )
        for display, import_name, dist_names in libs
    ]
    results.append(_encoding_detector_result())
    return results


def _encoding_detector_result() -> CheckResult:
    """At least one of cchardet / charset_normalizer / chardet must be present."""
    available = []
    for import_name, dist_name in _ENCODING_DETECTORS:
        if _is_importable(import_name):
            version = _dist_version(dist_name, import_name)
            available.append("{} {}".format(import_name, version) if version else import_name)
    if available:
        return CheckResult(
            SECTION_REQUIRED,
            "encoding detector",
            ok=True,
            required=True,
            detail=", ".join(available),
        )
    return CheckResult(
        SECTION_REQUIRED,
        "encoding detector",
        ok=False,
        required=True,
        detail="none of cchardet / charset_normalizer / chardet importable",
        hint="install at least one: pip install charset_normalizer "
        "(or chardet, or faust-cchardet); needed for --encoding infer.",
    )


def _vad_results() -> List[CheckResult]:
    results = [
        _import_result(
            SECTION_VAD,
            "webrtc (webrtcvad)",
            "webrtcvad",
            ("webrtcvad-wheels", "webrtcvad"),
            required=True,
            hint="pip install webrtcvad-wheels; this is the default VAD ({}).".format(
                DEFAULT_VAD
            ),
        ),
        _import_result(
            SECTION_VAD,
            "auditok",
            "auditok",
            ("auditok",),
            required=True,
            hint="pip install auditok (enables --vad auditok / subs_then_auditok).",
        ),
        _import_result(
            SECTION_VAD,
            "silero / fused (torch)",
            "torch",
            ("torch",),
            required=False,
            hint="pip install torch to enable --vad silero / fused "
            "(see https://pytorch.org for platform-specific instructions).",
            present_detail="enables --vad silero / fused",
        ),
    ]
    return results


def _gui_results() -> List[CheckResult]:
    return [
        _import_result(
            SECTION_GUI,
            "gooey (GUI framework)",
            "gooey",
            ("Gooey", "gooey"),
            required=False,
            hint="pip install gooey; only needed to run the desktop GUI.",
        ),
        _import_result(
            SECTION_GUI,
            "requests",
            "requests",
            ("requests",),
            required=False,
            hint="pip install requests; only used for the GUI update-available check.",
        ),
        _gui_resource_path_result(),
    ]


def _gui_resource_path_result() -> CheckResult:
    """Report the bundled-resources path used by the packaged desktop GUI.

    The path comes from the ``SUBSYNC_RESOURCES_ENV_MAGIC`` env var, which is
    only set in the frozen GUI build; for a normal pip/CLI install it is unset,
    which is reported as informational (not a failure).
    """
    resource_path = os.environ.get(SUBSYNC_RESOURCES_ENV_MAGIC, "")
    if not resource_path:
        return CheckResult(
            SECTION_GUI,
            "resource path",
            ok=True,
            required=False,
            info=True,
            detail="{} not set -- normal for pip/CLI installs; GUI resources "
            "(img/, ffmpeg-bin/) are bundled only in the packaged desktop "
            "build.".format(SUBSYNC_RESOURCES_ENV_MAGIC),
        )
    img_dir = os.path.join(resource_path, "img")
    if os.path.isdir(img_dir):
        return CheckResult(
            SECTION_GUI,
            "resource path",
            ok=True,
            required=False,
            detail="resources at {} (img/ present)".format(resource_path),
        )
    return CheckResult(
        SECTION_GUI,
        "resource path",
        ok=False,
        required=False,
        detail="set to {} but img/ is missing".format(resource_path),
        hint="ensure the packaged resources (img/, ffmpeg-bin/) exist under {}.".format(
            resource_path
        ),
    )


def run_self_check(ffmpeg_path: Optional[str] = None) -> List[CheckResult]:
    """Run every self-check item and return the results in report order.

    ``ffmpeg_path`` mirrors the CLI ``--ffmpeg-path`` option and is forwarded to
    binary resolution. No media is read and no network call is made.
    """
    results: List[CheckResult] = []
    results.extend(_binary_results(ffmpeg_path))
    results.extend(_required_dependency_results())
    results.extend(_vad_results())
    results.extend(_gui_results())
    return results


def exit_code(results: Sequence[CheckResult]) -> int:
    """Return 0 if every *required* item is ``ok``, else 1."""
    return 1 if any(r.required and not r.ok for r in results) else 0


def _marker(result: CheckResult) -> str:
    if result.info:
        return "[INFO]"
    if not result.ok:
        return "[FAIL]" if result.required else "[ -- ]"
    return "[ OK ]"


def format_report(results: Sequence[CheckResult]) -> str:
    """Render *results* as a human-readable, plain-ASCII report."""
    name_width = max((len(r.name) for r in results), default=0)
    lines: List[str] = ["ffsubsync installation self-check", ""]
    for section in _SECTION_ORDER:
        section_results = [r for r in results if r.section == section]
        if not section_results:
            continue
        lines.append("{}:".format(section))
        for result in section_results:
            lines.append(
                "  {marker} {name}  {detail}".format(
                    marker=_marker(result),
                    name=result.name.ljust(name_width),
                    detail=result.detail,
                )
            )
            if result.hint and not result.ok:
                lines.append("         -> {}".format(result.hint))
        lines.append("")
    problems = sum(1 for r in results if r.required and not r.ok)
    if problems:
        lines.append(
            "Summary: {} required component(s) missing or broken; see the fixes "
            "above.".format(problems)
        )
    else:
        lines.append("Summary: all required components are available.")
    return "\n".join(lines)


def check_installation(
    ffmpeg_path: Optional[str] = None, file: Optional[TextIO] = None
) -> int:
    """Run the self-check, print the report, and return the process exit code."""
    results = run_self_check(ffmpeg_path=ffmpeg_path)
    print(format_report(results), file=file if file is not None else sys.stdout)
    return exit_code(results)
