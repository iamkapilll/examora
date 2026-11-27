"""Local audio-level analysis.

The browser computes RMS and peak amplitude with the Web Audio API and sends
only derived numbers. No audio is recorded, stored, or transcribed. A sustained
sound is a neutral observation; it does not imply speaking, collaboration, or
misconduct.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from app.proctoring.config import ProctoringSettings, get_proctoring_settings


class AudioAnalysisError(ValueError):
    """Raised when browser-supplied audio metrics are invalid."""


@dataclass(frozen=True)
class AudioAnalysis:
    level: str
    rms: float
    peak: float
    duration_seconds: float
    threshold_exceeded: bool
    sustained: bool
    reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "level": self.level,
            "rms": round(self.rms, 5),
            "peak": round(self.peak, 5),
            "duration_seconds": round(self.duration_seconds, 3),
            "threshold_exceeded": self.threshold_exceeded,
            "sustained": self.sustained,
            "reasons": list(self.reasons),
        }


def analyze_audio_level(
    rms: float,
    peak: float,
    duration_seconds: float,
    *,
    settings: ProctoringSettings | None = None,
) -> AudioAnalysis:
    """Validate normalized RMS/peak values and classify the window."""

    resolved = settings or get_proctoring_settings()
    for name, value in (("rms", rms), ("peak", peak)):
        if not isinstance(value, int | float) or not math.isfinite(float(value)):
            raise AudioAnalysisError(f"{name} must be a finite number.")
        if value < 0.0 or value > 1.0:
            raise AudioAnalysisError(f"{name} must be between 0 and 1.")
    if not isinstance(duration_seconds, int | float) or not math.isfinite(float(duration_seconds)):
        raise AudioAnalysisError("duration_seconds must be a finite number.")
    if duration_seconds < 0.0 or duration_seconds > resolved.audio_max_window_seconds:
        raise AudioAnalysisError(
            f"duration_seconds must be between 0 and {resolved.audio_max_window_seconds}."
        )

    rms_value = float(rms)
    peak_value = float(peak)
    threshold_exceeded = (
        rms_value >= resolved.audio_rms_threshold or peak_value >= resolved.audio_peak_threshold
    )
    sustained = threshold_exceeded and duration_seconds >= resolved.audio_sustain_seconds
    if rms_value < resolved.audio_rms_threshold * 0.5:
        level = "quiet"
    elif rms_value < resolved.audio_rms_threshold:
        level = "moderate"
    else:
        level = "loud"

    reasons: list[str] = []
    if threshold_exceeded:
        reasons.append("The level exceeded the configured noise threshold.")
    if sustained:
        reasons.append("The level stayed above the threshold for the sustained window.")
    if not reasons:
        reasons.append("The level stayed below the configured threshold.")

    return AudioAnalysis(
        level=level,
        rms=rms_value,
        peak=peak_value,
        duration_seconds=float(duration_seconds),
        threshold_exceeded=threshold_exceeded,
        sustained=sustained,
        reasons=tuple(reasons),
    )
