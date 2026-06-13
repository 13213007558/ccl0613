# -*- coding: utf-8 -*-
import logging
import os
import platform
import subprocess
import threading
from typing import Any, Dict, List, Optional, Tuple

from ffsubsync.constants import SUBSYNC_RESOURCES_ENV_MAGIC

logging.basicConfig(level=logging.INFO)
logger: logging.Logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Dry-run (preview) mode
# ---------------------------------------------------------------------------
# When active, every ffmpeg / ffprobe invocation is logged instead of executed.
# A thread-local flag keeps concurrent callers (e.g. multi-segment thread
# pools) from interfering with each other.

_dry_run_state = threading.local()


def set_dry_run(active: bool) -> None:
    """Activate or deactivate dry-run mode for the current thread."""
    _dry_run_state.active = active


def is_dry_run() -> bool:
    """Return True when dry-run mode is active for the current thread."""
    return getattr(_dry_run_state, "active", False)


def log_planned(label: str, args: List[str]) -> None:
    """Log a command that *would* be executed in dry-run mode."""
    logger.info("[dry-run] would run %s: %s", label, " ".join(args))


# ref: https://github.com/pyinstaller/pyinstaller/wiki/Recipe-subprocess
# Create a set of arguments which make a ``subprocess.Popen`` (and
# variants) call work with or without Pyinstaller, ``--noconsole`` or
# not, on Windows and Linux. Typical use::
#
#   subprocess.call(['program_to_run', 'arg_1'], **subprocess_args())
#
# When calling ``check_output``::
#
#   subprocess.check_output(['program_to_run', 'arg_1'],
#                           **subprocess_args(False))
def subprocess_args(include_stdout=True):
    # The following is true only on Windows.
    if hasattr(subprocess, "STARTUPINFO"):
        # On Windows, subprocess calls will pop up a command window by default
        # when run from Pyinstaller with the ``--noconsole`` option. Avoid this
        # distraction.
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        # Windows doesn't search the path by default. Pass it an environment so
        # it will.
        env = os.environ
    else:
        si = None
        env = None

    # ``subprocess.check_output`` doesn't allow specifying ``stdout``::
    #
    #   Traceback (most recent call last):
    #     File "test_subprocess.py", line 58, in <module>
    #       **subprocess_args(stdout=None))
    #     File "C:\Python27\lib\subprocess.py", line 567, in check_output
    #       raise ValueError('stdout argument not allowed, it will be overridden.')
    #   ValueError: stdout argument not allowed, it will be overridden.
    #
    # So, add it only if it's needed.
    if include_stdout:
        ret = {"stdout": subprocess.PIPE}
    else:
        ret = {}

    # On Windows, running this from the binary produced by Pyinstaller
    # with the ``--noconsole`` option requires redirecting everything
    # (stdin, stdout, stderr) to avoid an OSError exception
    # "[Error 6] the handle is invalid."
    ret.update(
        {
            "stdin": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "startupinfo": si,
            "env": env,
        }
    )
    return ret


def ffmpeg_bin_path(bin_name, gui_mode, ffmpeg_resources_path=None):
    if platform.system() == "Windows":
        bin_name = "{}.exe".format(bin_name)
    if ffmpeg_resources_path is not None:
        if not os.path.isdir(ffmpeg_resources_path):
            if bin_name.lower().startswith("ffmpeg"):
                return ffmpeg_resources_path
            ffmpeg_resources_path = os.path.dirname(ffmpeg_resources_path)
        return os.path.join(ffmpeg_resources_path, bin_name)
    try:
        resource_path = os.environ[SUBSYNC_RESOURCES_ENV_MAGIC]
        if len(resource_path) > 0:
            return os.path.join(resource_path, "ffmpeg-bin", bin_name)
    except KeyError:
        if gui_mode:
            logger.info(
                "Couldn't find resource path; falling back to searching system path"
            )
    return bin_name


# ---------------------------------------------------------------------------
# Dry-run–aware subprocess / probe helpers
# ---------------------------------------------------------------------------
# In dry-run mode each helper logs the planned command and returns a safe
# sentinel (empty stdout / None probe result).  In normal mode the helpers are
# thin pass-throughs to the real subprocess / ffmpeg-python calls, so existing
# behaviour is preserved exactly.

def run_subprocess_call(
    args: List[str],
    **kwargs: Any,
) -> int:
    """``subprocess.call`` wrapper that respects dry-run mode."""
    if is_dry_run():
        log_planned("ffmpeg", args)
        return 0
    return subprocess.call(args, **kwargs)


class _DryRunStdout:
    """Minimal file-like that immediately reports EOF."""

    def read(self, _n: int = -1) -> bytes:
        return b""


class _DryRunProcess:
    """Minimal ``subprocess.Popen`` stand-in for dry-run mode."""

    def __init__(self) -> None:
        self.stdout = _DryRunStdout()
        self.stderr = _DryRunStdout()
        self.returncode: int = 1

    def communicate(self, input: Optional[bytes] = None) -> Tuple[bytes, bytes]:
        return b"", b""

    def wait(self) -> int:
        return self.returncode


def run_subprocess_popen(
    args: List[str],
    **kwargs: Any,
) -> subprocess.Popen:
    """``subprocess.Popen`` wrapper that respects dry-run mode."""
    if is_dry_run():
        log_planned("ffmpeg", args)
        return _DryRunProcess()  # type: ignore[return-value]
    return subprocess.Popen(args, **kwargs)


def probe_file(
    fname: str,
    cmd: str = "ffprobe",
    **kwargs: Any,
) -> Optional[Dict[str, Any]]:
    """``ffmpeg.probe`` wrapper that respects dry-run mode.

    Returns the probe dict in normal mode, or ``None`` in dry-run mode (after
    logging the equivalent ``ffprobe`` command line).
    """
    import ffmpeg as _ffmpeg

    if is_dry_run():
        probe_args = _build_ffprobe_args(fname, cmd, **kwargs)
        log_planned("ffprobe", probe_args)
        return None
    return _ffmpeg.probe(fname, cmd=cmd, **kwargs)


def _build_ffprobe_args(
    fname: str,
    cmd: str,
    **kwargs: Any,
) -> List[str]:
    """Reconstruct a human-readable ``ffprobe`` command line from kwargs."""
    args: List[str] = [cmd]
    if kwargs.get("show_packets") is not None or "show_packets" in kwargs:
        args.append("-show_packets")
    select_streams = kwargs.get("select_streams")
    if select_streams is not None:
        args.extend(["-select_streams", str(select_streams)])
    show_entries = kwargs.get("show_entries")
    if show_entries is not None:
        args.extend(["-show_entries", str(show_entries)])
    args.append(fname)
    return args
