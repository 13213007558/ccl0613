"""Lightweight checks that each image conditioning's own CRF reaches preprocessing.

These tests deliberately require no model weights: the VAE video encoder is replaced
by an identity stub, and only the real (but tiny) H.264 single-frame preprocessing in
``media_io`` is exercised. They guard against a regression where a per-image ``--image``
CRF would be silently ignored in favour of ``DEFAULT_IMAGE_CRF``.
"""

import argparse
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
import torch
from PIL import Image

from ltx_pipelines.utils import media_io
from ltx_pipelines.utils.args import ImageAction, ImageConditioningInput
from ltx_pipelines.utils.constants import DEFAULT_IMAGE_CRF
from ltx_pipelines.utils.helpers import (
    combined_image_conditionings,
    image_conditionings_by_adding_guiding_latent,
    image_conditionings_by_replacing_latent,
)

# All public helpers that turn ``ImageConditioningInput`` items into conditionings.
# They share the same signature, so the CRF-threading guarantee is parametrized over them.
CONDITIONING_BUILDERS: list[Callable[..., object]] = [
    combined_image_conditionings,
    image_conditionings_by_replacing_latent,
    image_conditionings_by_adding_guiding_latent,
]


def _write_image(path: Path, fill: int) -> None:
    Image.fromarray(np.full((64, 64, 3), fill, dtype=np.uint8)).save(path)


def _identity_encoder(image: torch.Tensor) -> torch.Tensor:
    # Stands in for the VAE video encoder; the conditioning constructors only store the
    # tensor (shape validation happens later in ``apply_to``, which these tests never call).
    return image


def _parser_with_image_action() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", dest="images", action=ImageAction, nargs="+", default=[])
    return parser


@pytest.mark.parametrize("builder", CONDITIONING_BUILDERS)
def test_per_image_crf_reaches_preprocessing(
    builder: Callable[..., object],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each image's own CRF -- not the default -- must reach the H.264 encoder."""
    recorded: list[int] = []
    original_encode = media_io.encode_single_frame

    def spy(output_file: object, image_array: np.ndarray, crf: int) -> None:
        recorded.append(crf)
        original_encode(output_file, image_array, crf)

    monkeypatch.setattr(media_io, "encode_single_frame", spy)

    first = tmp_path / "first.png"
    second = tmp_path / "second.png"
    _write_image(first, fill=30)
    _write_image(second, fill=200)

    images = [
        ImageConditioningInput(path=str(first), frame_idx=0, strength=0.8, crf=5),
        ImageConditioningInput(path=str(second), frame_idx=8, strength=0.9, crf=17),
    ]

    builder(
        images=images,
        height=64,
        width=64,
        video_encoder=_identity_encoder,
        dtype=torch.float32,
        device=torch.device("cpu"),
    )

    assert recorded == [5, 17], f"expected per-image CRF [5, 17], encoder received {recorded}"
    assert DEFAULT_IMAGE_CRF not in recorded, "default CRF must not override per-image CRF"


def test_three_field_construction_defaults_crf() -> None:
    """The legacy 3-field ``ImageConditioningInput`` keeps working and defaults the CRF."""
    item = ImageConditioningInput(path="image.png", frame_idx=0, strength=0.5)
    assert item.crf == DEFAULT_IMAGE_CRF


def test_image_action_three_args_still_supported(tmp_path: Path) -> None:
    """The old ``--image PATH FRAME_IDX STRENGTH`` form parses with the default CRF."""
    image = tmp_path / "image.png"
    _write_image(image, fill=10)

    namespace = _parser_with_image_action().parse_args(["--image", str(image), "0", "0.8"])

    (item,) = namespace.images
    assert item.frame_idx == 0
    assert item.strength == pytest.approx(0.8)
    assert item.crf == DEFAULT_IMAGE_CRF


def test_image_action_four_args_sets_crf(tmp_path: Path) -> None:
    """The new ``--image PATH FRAME_IDX STRENGTH CRF`` form captures the explicit CRF."""
    image = tmp_path / "image.png"
    _write_image(image, fill=10)

    namespace = _parser_with_image_action().parse_args(["--image", str(image), "8", "0.9", "7"])

    (item,) = namespace.images
    assert item.frame_idx == 8
    assert item.strength == pytest.approx(0.9)
    assert item.crf == 7


@pytest.mark.parametrize("extra_args", [["0"], ["0", "0.8", "7", "extra"]])
def test_image_action_rejects_wrong_arity(tmp_path: Path, extra_args: list[str]) -> None:
    """Passing fewer than 3 or more than 4 values is a usage error (2 and 5 here)."""
    image = tmp_path / "image.png"
    _write_image(image, fill=10)

    with pytest.raises(SystemExit):
        _parser_with_image_action().parse_args(["--image", str(image), *extra_args])
