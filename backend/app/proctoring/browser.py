"""Validation and normalization for browser activity events.

Browser signals are best-effort. A motivated user can hide tabs, run a second
device, or disable JavaScript. These events are observations for human review,
not proof that monitoring is complete or that anything improper happened.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from app.models.proctoring import EventSeverity
from app.proctoring.taxonomy import (
    BROWSER_EVENT_TYPES,
    get_event_spec,
)


class BrowserEventError(ValueError):
    """Raised when a browser event payload is invalid."""


@dataclass(frozen=True)
class NormalizedObservation:
    event_type: str
    category: str
    severity: EventSeverity
    occurred_at: datetime
    duration_seconds: float = 0.0
    confidence: float | None = None
    requires_review: bool = False
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_type": self.event_type,
            "category": self.category,
            "severity": self.severity.value,
            "occurred_at": self.occurred_at.isoformat(),
            "duration_seconds": round(self.duration_seconds, 3),
            "confidence": round(self.confidence, 4) if self.confidence is not None else None,
            "requires_review": self.requires_review,
            "details": dict(self.details),
        }


def _utc_now() -> datetime:
    return datetime.now(UTC)


def parse_timestamp(value: str | None) -> datetime:
    if not value:
        return _utc_now()
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise BrowserEventError("occurred_at must be an ISO-8601 timestamp.") from error
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    parsed = parsed.astimezone(UTC)
    if parsed > _utc_now() + timedelta(minutes=5):
        raise BrowserEventError("occurred_at cannot be in the future.")
    return parsed


def sanitize_details(details: dict[str, Any] | None, *, max_keys: int = 20) -> dict[str, Any]:
    """Keep small, scalar metadata only; drop nested or oversized values."""

    if not details:
        return {}
    if not isinstance(details, dict):
        raise BrowserEventError("details must be an object.")
    cleaned: dict[str, Any] = {}
    for index, (key, value) in enumerate(details.items()):
        if index >= max_keys:
            break
        safe_key = str(key)[:64]
        if isinstance(value, bool) or value is None:
            cleaned[safe_key] = value
        elif isinstance(value, int | float):
            if isinstance(value, float) and not math.isfinite(value):
                continue
            cleaned[safe_key] = value
        elif isinstance(value, str):
            cleaned[safe_key] = value[:500]
        # Nested arrays/objects are intentionally not persisted.
    return cleaned


def normalize_browser_event(
    event_type: str,
    *,
    occurred_at: str | None = None,
    duration_seconds: float | None = None,
    confidence: float | None = None,
    details: dict[str, Any] | None = None,
) -> NormalizedObservation:
    if event_type not in BROWSER_EVENT_TYPES:
        raise BrowserEventError(f"Unsupported browser event type: {event_type}.")
    spec = get_event_spec(event_type)
    assert spec is not None
    duration = float(duration_seconds or 0.0)
    if not math.isfinite(duration) or duration < 0.0 or duration > 86_400.0:
        raise BrowserEventError("duration_seconds must be between 0 and 86400.")
    if confidence is not None and (
        not math.isfinite(confidence) or confidence < 0.0 or confidence > 1.0
    ):
        raise BrowserEventError("confidence must be between 0 and 1.")

    return NormalizedObservation(
        event_type=event_type,
        category=spec.category,
        severity=spec.severity,
        occurred_at=parse_timestamp(occurred_at),
        duration_seconds=duration,
        confidence=confidence,
        requires_review=spec.requires_review,
        details=sanitize_details(details),
    )


def normalize_audio_event(
    *,
    event_type: str = "audio_sustained_sound",
    occurred_at: str | None = None,
    duration_seconds: float = 0.0,
    confidence: float | None = None,
    details: dict[str, Any] | None = None,
) -> NormalizedObservation:
    if event_type not in {
        "audio_sustained_sound",
        "microphone_unavailable",
        "microphone_disconnected",
    }:
        raise BrowserEventError(f"Unsupported audio event type: {event_type}.")
    if not math.isfinite(duration_seconds) or duration_seconds < 0.0 or duration_seconds > 86_400.0:
        raise BrowserEventError("duration_seconds must be between 0 and 86400.")
    if confidence is not None and not math.isfinite(confidence):
        raise BrowserEventError("confidence must be finite.")
    spec = get_event_spec(event_type)
    assert spec is not None
    return NormalizedObservation(
        event_type=event_type,
        category=spec.category,
        severity=spec.severity,
        occurred_at=parse_timestamp(occurred_at),
        duration_seconds=max(0.0, float(duration_seconds)),
        confidence=confidence if confidence is None else max(0.0, min(1.0, confidence)),
        requires_review=spec.requires_review,
        details=sanitize_details(details),
    )
