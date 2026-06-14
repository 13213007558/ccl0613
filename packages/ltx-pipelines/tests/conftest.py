"""conftest.py – mock heavy transitive dependencies so tests stay lightweight.

The ``ltx_pipelines`` package eagerly imports all pipeline modules in its
``__init__.py``, which in turn depend on torchaudio, transformers, model
weights, etc.  For unit tests of the CRF plumbing we don't need any of that.

Strategy:
1. Register ``ltx_pipelines`` and ``ltx_pipelines.utils`` as empty stub
   packages so their heavy ``__init__.py`` files never execute.
2. Pre-mock ``ltx_core`` submodules (and third-party heavy deps) that the
   lightweight utility modules import transitively.
3. Import the *real* ``ltx_core.components.guiders`` (a lightweight
   dataclass) because ``constants.py`` calls ``dataclasses.replace()`` on it
   at module level, which fails on MagicMock objects.
"""

import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

_REPO_ROOT = Path(__file__).resolve().parents[3]
_PIPELINES_SRC = _REPO_ROOT / "packages" / "ltx-pipelines" / "src"
_CORE_SRC = _REPO_ROOT / "packages" / "ltx-core" / "src"

# ---------------------------------------------------------------------------
# Ensure source trees are on sys.path
# ---------------------------------------------------------------------------
for _src in (str(_PIPELINES_SRC), str(_CORE_SRC)):
    if _src not in sys.path:
        sys.path.insert(0, _src)


# ---------------------------------------------------------------------------
# 1. Pre-mock heavy transitive dependencies
# ---------------------------------------------------------------------------
_MOCK_MODULES = [
    # ltx_core heavy subpackages
    "ltx_core.loader",
    "ltx_core.hdr",
    "ltx_core.model.transformer",
    "ltx_core.model.transformer.compiling",
    "ltx_core.quantization",
    "ltx_core.quantization.fp8_cast",
    "ltx_core.quantization.fp8_scaled_mm",
    "ltx_core.components.noisers",
    "ltx_core.conditioning",
    "ltx_core.tools",
    "ltx_core.types",
    "ltx_core.model.audio_vae",
    "ltx_core.model.video_vae",
    "ltx_core.text_encoders",
    "ltx_core.text_encoders.gemma",
    # Third-party heavy deps
    "torchaudio",
    "transformers",
    "OpenImageIO",
    "safetensors",
]
for _mod_name in _MOCK_MODULES:
    if _mod_name not in sys.modules:
        sys.modules[_mod_name] = MagicMock()


# ---------------------------------------------------------------------------
# 2. Import real lightweight ltx_core modules needed by constants.py
#    (MultiModalGuiderParams is a dataclass used with dataclasses.replace())
# ---------------------------------------------------------------------------
import ltx_core.components.guiders  # noqa: E402, F401


# ---------------------------------------------------------------------------
# 3. Register stub packages to prevent heavy __init__.py execution
# ---------------------------------------------------------------------------
def _ensure_stub_package(name: str, directory: str) -> None:
    if name not in sys.modules:
        mod = types.ModuleType(name)
        mod.__path__ = [directory]
        mod.__package__ = name
        sys.modules[name] = mod


_ensure_stub_package("ltx_pipelines", str(_PIPELINES_SRC / "ltx_pipelines"))
_ensure_stub_package("ltx_pipelines.utils", str(_PIPELINES_SRC / "ltx_pipelines" / "utils"))
