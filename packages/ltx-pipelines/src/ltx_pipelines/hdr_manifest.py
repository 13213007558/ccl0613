"""Manifest data model for HDR IC-LoRA batch inference.

Records per-input processing status, alignment/crop info, HDR configuration,
and output file paths. Designed to be importable without GPU or heavy
dependencies (only ``dataclasses`` and ``json`` from the stdlib).
"""

from __future__ import annotations

import dataclasses
import json
from datetime import datetime, timezone
from pathlib import Path


SCHEMA_VERSION = 1


@dataclasses.dataclass(frozen=True)
class AlignmentInfo:
    """Spatial alignment applied to a conditioning video.

    ``gen_*`` are the padded/rounded dimensions used during generation
    (multiples of the alignment divisor). ``crop_*`` are the original
    dimensions the output is trimmed back to after decoding.
    """

    original_width: int
    original_height: int
    gen_width: int
    gen_height: int
    crop_width: int
    crop_height: int


@dataclasses.dataclass(frozen=True)
class HdrConfig:
    """HDR LoRA configuration active during inference."""

    hdr_transform: str
    reference_downscale_factor: int


@dataclasses.dataclass(frozen=True)
class VideoResult:
    """Processing result for a single input video."""

    input_path: str
    status: str  # "success" or "failed"
    alignment: AlignmentInfo | None = None
    hdr_config: HdrConfig | None = None
    num_frames: int | None = None
    frame_rate: float | None = None
    seed: int | None = None
    exr_dir: str | None = None
    mp4_path: str | None = None
    error: str | None = None
    elapsed_seconds: float | None = None


@dataclasses.dataclass(frozen=True)
class BatchManifest:
    """Complete manifest for a batch inference run."""

    schema_version: int
    created_at: str
    cli_args: dict
    pipeline_config: dict
    results: list[VideoResult]

    # ------------------------------------------------------------------
    # Serialization
    # ------------------------------------------------------------------

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)

    def write(self, path: Path) -> None:
        """Write the manifest as JSON to *path*."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_json(), encoding="utf-8")

    # ------------------------------------------------------------------
    # Deserialization helpers
    # ------------------------------------------------------------------

    @classmethod
    def from_dict(cls, d: dict) -> BatchManifest:
        results = [
            VideoResult(
                **{
                    **r,
                    "alignment": AlignmentInfo(**r["alignment"]) if r.get("alignment") is not None else None,
                    "hdr_config": HdrConfig(**r["hdr_config"]) if r.get("hdr_config") is not None else None,
                }
            )
            for r in d["results"]
        ]
        return cls(
            schema_version=d["schema_version"],
            created_at=d["created_at"],
            cli_args=d["cli_args"],
            pipeline_config=d["pipeline_config"],
            results=results,
        )

    @classmethod
    def from_json(cls, text: str) -> BatchManifest:
        return cls.from_dict(json.loads(text))

    # ------------------------------------------------------------------
    # Convenience
    # ------------------------------------------------------------------

    @property
    def total_videos(self) -> int:
        return len(self.results)

    @property
    def successes(self) -> int:
        return sum(1 for r in self.results if r.status == "success")

    @property
    def failures(self) -> int:
        return sum(1 for r in self.results if r.status == "failed")


def make_manifest(
    cli_args: dict,
    pipeline_config: dict,
    results: list[VideoResult],
) -> BatchManifest:
    """Build a :class:`BatchManifest` with auto-populated metadata."""
    return BatchManifest(
        schema_version=SCHEMA_VERSION,
        created_at=datetime.now(timezone.utc).isoformat(),
        cli_args=cli_args,
        pipeline_config=pipeline_config,
        results=results,
    )
