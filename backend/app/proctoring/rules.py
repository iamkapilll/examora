"""Configurable observational rule engine.

Rules decide whether a signal should become a persisted event. They implement
duration thresholds, cooldowns, duplicate suppression, severity, confidence, and
a human-review flag. They never decide that a student cheated and never trigger
automatic termination or penalties.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.models.proctoring import EventSeverity
from app.proctoring.config import ProctoringSettings, get_proctoring_settings
from app.proctoring.taxonomy import (
    EVENT_SPECS,
    EventSpec,
    escalate_severity,
    get_event_spec,
    severity_rank,
)


@dataclass(frozen=True)
class RuleDecision:
    event_type: str
    emitted: bool
    severity: EventSeverity | None = None
    category: str | None = None
    duration_seconds: float = 0.0
    confidence: float | None = None
    requires_review: bool = False
    dedupe_key: str | None = None
    reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "event_type": self.event_type,
            "emitted": self.emitted,
            "severity": self.severity.value if self.severity else None,
            "category": self.category,
            "duration_seconds": round(self.duration_seconds, 3),
            "confidence": round(self.confidence, 4) if self.confidence is not None else None,
            "requires_review": self.requires_review,
            "dedupe_key": self.dedupe_key,
            "reasons": list(self.reasons),
        }


def rule_min_duration(spec: EventSpec, settings: ProctoringSettings) -> float:
    """Resolve the effective minimum duration for a rule."""

    if spec.key == "head_pose_unusual":
        return max(spec.min_duration_seconds, settings.pose_sustain_seconds)
    if spec.key == "gaze_away":
        return max(spec.min_duration_seconds, settings.gaze_sustain_seconds)
    if spec.key == "audio_sustained_sound":
        return max(spec.min_duration_seconds, settings.audio_sustain_seconds)
    if spec.key == "poor_frame_quality":
        return max(spec.min_duration_seconds, settings.quality_sustain_seconds)
    return spec.min_duration_seconds


def evaluate_event(
    event_type: str,
    *,
    occurred_at: datetime,
    duration_seconds: float | None = None,
    previous_occurred_at: datetime | None = None,
    occurrence_count: int = 0,
    confidence: float | None = None,
    settings: ProctoringSettings | None = None,
) -> RuleDecision:
    """Apply duration, cooldown, escalation, and review rules.

    ``previous_occurred_at`` is the most recent persisted event for the same
    session and rule. ``occurrence_count`` is the number already persisted for
    the session; it drives a bounded severity escalation for repeated signals.
    """

    resolved = settings or get_proctoring_settings()
    spec = get_event_spec(event_type)
    if spec is None:
        return RuleDecision(
            event_type=event_type,
            emitted=False,
            reasons=(f"Unknown event type: {event_type}.",),
        )

    duration = max(0.0, float(duration_seconds or 0.0))
    minimum = rule_min_duration(spec, resolved)
    if duration < minimum:
        return RuleDecision(
            event_type=event_type,
            emitted=False,
            category=spec.category,
            duration_seconds=duration,
            reasons=(f"Duration {duration:.2f}s is below the {minimum:.2f}s threshold.",),
        )

    cooldown = spec.cooldown_seconds
    if cooldown is None:
        cooldown = resolved.event_cooldown_seconds
    if previous_occurred_at is not None:
        elapsed = (occurred_at - previous_occurred_at).total_seconds()
        if elapsed < cooldown:
            return RuleDecision(
                event_type=event_type,
                emitted=False,
                category=spec.category,
                duration_seconds=duration,
                reasons=(
                    f"Suppressed by the {cooldown:.1f}s cooldown "
                    f"({elapsed:.1f}s since the last event).",
                ),
            )

    severity = spec.severity
    reasons = [f"Rule {event_type} emitted at {severity.value} severity."]
    if occurrence_count + 1 >= resolved.escalation_count and severity_rank(
        severity
    ) < severity_rank(EventSeverity.HIGH):
        severity = escalate_severity(severity)
        reasons.append(
            f"Severity escalated after {occurrence_count + 1} observations in this session."
        )

    review_required = spec.requires_review or severity_rank(severity) >= severity_rank(
        EventSeverity.MEDIUM
    )
    normalized_confidence = None if confidence is None else max(0.0, min(1.0, float(confidence)))
    return RuleDecision(
        event_type=event_type,
        emitted=True,
        severity=severity,
        category=spec.category,
        duration_seconds=duration,
        confidence=normalized_confidence,
        requires_review=review_required,
        dedupe_key=event_type,
        reasons=tuple(reasons),
    )


def catalog() -> list[dict[str, object]]:
    """Serializable catalog used by the admin UI and API documentation."""

    return [
        {
            "event_type": spec.key,
            "category": spec.category,
            "label": spec.label,
            "description": spec.description,
            "severity": spec.severity.value,
            "min_duration_seconds": spec.min_duration_seconds,
            "cooldown_seconds": spec.cooldown_seconds,
            "requires_review": spec.requires_review,
        }
        for spec in EVENT_SPECS.values()
    ]
