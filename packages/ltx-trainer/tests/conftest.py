"""Make scripts/ importable for tests and mock heavy dependencies.

process_dataset.py transitively imports ltx_trainer, ltx_core, accelerate,
torchaudio, etc.  None of these are needed for the summary-logic tests, so we
stub them out here *before* any test module triggers the import chain.
"""

import contextlib
import logging
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

# ---------------------------------------------------------------------------
# 1.  Add scripts/ to sys.path so ``import process_dataset`` works.
# ---------------------------------------------------------------------------
scripts_dir = str(Path(__file__).resolve().parent.parent / "scripts")
if scripts_dir not in sys.path:
    sys.path.insert(0, scripts_dir)

# ---------------------------------------------------------------------------
# 2.  Stub out heavy third-party / first-party packages that the scripts
#     import at module level.  We only need the import to *succeed* — the
#     actual functions are monkeypatched in each test.
# ---------------------------------------------------------------------------

_stub_modules = [
    # ltx_trainer package
    "ltx_trainer",
    "ltx_trainer.gpu_utils",
    "ltx_trainer.model_loader",
    "ltx_trainer.utils",
    "ltx_trainer.video_utils",
    # ltx_core package
    "ltx_core",
    "ltx_core.model",
    "ltx_core.model.audio_vae",
    "ltx_core.types",
    # scripts that process_dataset imports from
    "decode_latents",
    "process_captions",
    "process_videos",
    # third-party
    "accelerate",
    "pillow_heif",
    "torchaudio",
    "torchvision",
    "torchvision.transforms",
    "torchvision.transforms.functional",
    "transformers",
    "transformers.utils",
    "transformers.utils.logging",
]

for mod_name in _stub_modules:
    if mod_name not in sys.modules:
        sys.modules[mod_name] = types.ModuleType(mod_name)

# --- ltx_trainer.logger: a real Logger so logger.info() etc. just work ----
_ltx_mod = sys.modules["ltx_trainer"]
_ltx_mod.logger = logging.getLogger("ltx_trainer.test")

# --- ltx_trainer.gpu_utils: free_gpu_memory_context as no-op context mgr ---
_gpu_mod = sys.modules["ltx_trainer.gpu_utils"]
_gpu_mod.free_gpu_memory_context = lambda *a, **kw: contextlib.nullcontext()

# --- decode_latents: stub LatentsDecoder ------------------------------------
sys.modules["decode_latents"].LatentsDecoder = MagicMock

# --- process_captions: stub compute_captions_embeddings ---------------------
sys.modules["process_captions"].compute_captions_embeddings = MagicMock(return_value=None)

# --- process_videos: stub exported names ------------------------------------
_pv = sys.modules["process_videos"]
_pv.compute_latents = MagicMock(return_value=None)
_pv.compute_scaled_resolution_buckets = MagicMock(side_effect=lambda buckets, _f: buckets)
_pv.parse_resolution_buckets = MagicMock(return_value=[(25, 768, 768)])

# --- ltx_core.model.audio_vae: stub AudioProcessor --------------------------
sys.modules["ltx_core.model.audio_vae"].AudioProcessor = MagicMock

# --- ltx_core.types: stub Audio --------------------------------------------
sys.modules["ltx_core.types"].Audio = MagicMock

# --- accelerate: stub PartialState -----------------------------------------
_accel = sys.modules["accelerate"]


class _FakePartialState:
    process_index = 0
    num_processes = 1


_accel.PartialState = _FakePartialState

# --- pillow_heif: stub register_heif_opener --------------------------------
sys.modules["pillow_heif"].register_heif_opener = lambda: None

# --- transformers.utils.logging: stub disable_progress_bar -----------------
sys.modules["transformers.utils.logging"].disable_progress_bar = lambda: None

# --- torchvision stubs ------------------------------------------------------
_tv = sys.modules["torchvision"]
_tv.transforms = sys.modules["torchvision.transforms"]

from unittest.mock import MagicMock as _MM  # noqa: E402

_tv.transforms.Compose = _MM
_tv.transforms.Lambda = _MM
_tv.transforms.Normalize = _MM
_tv.transforms.InterpolationMode = types.SimpleNamespace(BICUBIC=3)

_tv_tf = sys.modules["torchvision.transforms.functional"]
_tv_tf.crop = _MM
_tv_tf.resize = _MM
_tv_tf.to_tensor = _MM
