"""Structured sampler configuration descriptors and formatting utilities.

Provides :class:`SamplerPreset` – a lightweight, serialisable snapshot of
everything a user needs to know about *which* sampler a pipeline stage will
actually run, and :func:`format_sampler_presets` for human-readable display.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class SamplerPreset:
    """Immutable description of a single stage's sampler configuration.

    Attributes
    ----------
    name:
        Human-friendly sampler identifier (e.g. ``"res_2s"``, ``"euler"``).
    stepper:
        Name of the :class:`DiffusionStepProtocol` implementation class
        (e.g. ``"Res2sDiffusionStep"``).
    loop:
        Name of the denoising-loop callable
        (e.g. ``"res2s_audio_video_denoising_loop"``).
    num_steps:
        Number of full denoising steps that will be executed.
    sigmas:
        The resolved sigma schedule (noise levels) as a plain Python list.
        Length is ``num_steps + 1`` (includes the terminal sigma).
    extra:
        Sampler-specific knobs that affect behaviour, e.g. ``{"eta": 0.5}``.
    """

    name: str
    stepper: str
    loop: str
    num_steps: int
    sigmas: list[float]
    extra: dict[str, object] = field(default_factory=dict)


def _format_sigmas_compact(sigmas: list[float]) -> str:
    """Return a one-line representation of a sigma schedule.

    Short schedules (<=8 values) are printed in full; longer ones show the
    first 3, last 3, and an ellipsis so the output stays readable.
    """
    if len(sigmas) <= 8:
        return "[" + ", ".join(f"{s:.4f}" for s in sigmas) + "]"
    head = ", ".join(f"{s:.4f}" for s in sigmas[:3])
    tail = ", ".join(f"{s:.4f}" for s in sigmas[-3:])
    return f"[{head}, ..., {tail}]"


def format_sampler_presets(presets: dict[str, SamplerPreset]) -> str:
    """Format sampler presets for multiple stages as a readable report.

    Parameters
    ----------
    presets:
        Mapping of stage label (e.g. ``"Stage 1"``) to its
        :class:`SamplerPreset`.  Insertion order is preserved in the output.

    Returns
    -------
    str
        Multi-line string suitable for logging or printing to stdout.
    """
    lines: list[str] = []
    sep = "=" * 60
    lines.append(sep)
    lines.append("Sampler Configuration")
    lines.append(sep)

    for stage_label, preset in presets.items():
        lines.append("")
        lines.append(f"[{stage_label}]")
        lines.append(f"  Sampler     : {preset.name}")
        lines.append(f"  Stepper     : {preset.stepper}")
        lines.append(f"  Loop        : {preset.loop}")
        lines.append(f"  Steps       : {preset.num_steps}")
        lines.append(f"  Sigmas      : {_format_sigmas_compact(preset.sigmas)}")
        for key, value in preset.extra.items():
            lines.append(f"  {key:<12}: {value}")

    lines.append("")
    lines.append(sep)
    return "\n".join(lines)
