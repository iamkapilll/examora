"""Shared event taxonomy for vision, audio, browser, and identity signals.

The taxonomy is data, not policy. It describes what can be recorded and which
observations warrant a human look. It never contains an automatic consequence.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.models.proctoring import EventSeverity


@dataclass(frozen=True)
class EventSpec:
    key: str
    category: str
    severity: EventSeverity
    label: str
    description: str
    min_duration_seconds: float = 0.0
    cooldown_seconds: float | None = None
    requires_review: bool = False


EVENT_SPECS: dict[str, EventSpec] = {
    # Vision
    "face_absent": EventSpec(
        "face_absent",
        "vision",
        EventSeverity.LOW,
        "Face not visible",
        "No face was detected in a sampled frame.",
        min_duration_seconds=1.0,
    ),
    "multiple_faces": EventSpec(
        "multiple_faces",
        "vision",
        EventSeverity.MEDIUM,
        "Multiple faces",
        "More than one face was detected in a sampled frame.",
        cooldown_seconds=10.0,
        requires_review=True,
    ),
    "poor_frame_quality": EventSpec(
        "poor_frame_quality",
        "vision",
        EventSeverity.INFO,
        "Poor frame quality",
        "The sampled frame was blurry, dark, bright, or the face was too small.",
        cooldown_seconds=30.0,
    ),
    "face_detector_unavailable": EventSpec(
        "face_detector_unavailable",
        "vision",
        EventSeverity.INFO,
        "Face detector unavailable",
        "The server-side YuNet detector is not installed.",
        cooldown_seconds=60.0,
    ),
    "landmarker_unavailable": EventSpec(
        "landmarker_unavailable",
        "vision",
        EventSeverity.INFO,
        "Landmark model unavailable",
        "The MediaPipe landmark model is not installed on the server.",
        cooldown_seconds=60.0,
    ),
    "head_pose_unusual": EventSpec(
        "head_pose_unusual",
        "vision",
        EventSeverity.LOW,
        "Unusual head orientation",
        "Yaw, pitch, or roll stayed outside the configured range.",
        min_duration_seconds=3.0,
    ),
    "gaze_away": EventSpec(
        "gaze_away",
        "vision",
        EventSeverity.LOW,
        "Gaze away from forward",
        "Approximate iris position suggested a non-forward gaze.",
        min_duration_seconds=3.0,
    ),
    # Identity
    "identity_rejected": EventSpec(
        "identity_rejected",
        "identity",
        EventSeverity.MEDIUM,
        "Identity did not match",
        "A probe did not match the authenticated student's enrolled template.",
        cooldown_seconds=20.0,
        requires_review=True,
    ),
    "identity_inconclusive": EventSpec(
        "identity_inconclusive",
        "identity",
        EventSeverity.LOW,
        "Identity inconclusive",
        "The identity score was too close to the threshold or too close to another template.",
        cooldown_seconds=20.0,
        requires_review=True,
    ),
    "identity_unavailable": EventSpec(
        "identity_unavailable",
        "identity",
        EventSeverity.INFO,
        "Identity check unavailable",
        "Operational verification is disabled or no enrollment is available.",
        cooldown_seconds=60.0,
    ),
    # Audio
    "audio_sustained_sound": EventSpec(
        "audio_sustained_sound",
        "audio",
        EventSeverity.LOW,
        "Sustained sound",
        "The browser reported a sustained sound above the configured level.",
        min_duration_seconds=2.0,
    ),
    "microphone_unavailable": EventSpec(
        "microphone_unavailable",
        "audio",
        EventSeverity.LOW,
        "Microphone unavailable",
        "The browser could not access a microphone.",
        cooldown_seconds=30.0,
    ),
    "microphone_disconnected": EventSpec(
        "microphone_disconnected",
        "audio",
        EventSeverity.MEDIUM,
        "Microphone disconnected",
        "A previously active microphone track ended.",
        cooldown_seconds=30.0,
    ),
    # Browser / device
    "camera_unavailable": EventSpec(
        "camera_unavailable",
        "device",
        EventSeverity.LOW,
        "Camera unavailable",
        "The browser could not access a camera.",
        cooldown_seconds=30.0,
    ),
    "camera_disconnected": EventSpec(
        "camera_disconnected",
        "device",
        EventSeverity.MEDIUM,
        "Camera disconnected",
        "A previously active camera track ended.",
        cooldown_seconds=30.0,
    ),
    "tab_hidden": EventSpec(
        "tab_hidden",
        "browser",
        EventSeverity.LOW,
        "Tab hidden",
        "The document visibility state changed to hidden.",
        cooldown_seconds=5.0,
    ),
    "window_blur": EventSpec(
        "window_blur",
        "browser",
        EventSeverity.INFO,
        "Window lost focus",
        "The browser window lost focus.",
        cooldown_seconds=5.0,
    ),
    "fullscreen_exit": EventSpec(
        "fullscreen_exit",
        "browser",
        EventSeverity.LOW,
        "Fullscreen exited",
        "The page left fullscreen mode.",
        cooldown_seconds=5.0,
    ),
    "session_interrupted": EventSpec(
        "session_interrupted",
        "browser",
        EventSeverity.MEDIUM,
        "Session interrupted",
        "The browser reported an interruption such as a page reload or network loss.",
        cooldown_seconds=15.0,
        requires_review=True,
    ),
    # System
    "consent_withdrawn": EventSpec(
        "consent_withdrawn",
        "system",
        EventSeverity.INFO,
        "Biometric consent withdrawn",
        "The student withdrew biometric consent and the local template was deleted.",
        cooldown_seconds=0.0,
    ),
}

BROWSER_EVENT_TYPES = frozenset(
    key for key, spec in EVENT_SPECS.items() if spec.category in {"browser", "device"}
)
AUDIO_EVENT_TYPES = frozenset(key for key, spec in EVENT_SPECS.items() if spec.category == "audio")


def get_event_spec(event_type: str) -> EventSpec | None:
    return EVENT_SPECS.get(event_type)


def severity_rank(severity: EventSeverity) -> int:
    order = [
        EventSeverity.INFO,
        EventSeverity.LOW,
        EventSeverity.MEDIUM,
        EventSeverity.HIGH,
    ]
    return order.index(severity)


def escalate_severity(severity: EventSeverity) -> EventSeverity:
    order = [
        EventSeverity.INFO,
        EventSeverity.LOW,
        EventSeverity.MEDIUM,
        EventSeverity.HIGH,
    ]
    return order[min(order.index(severity) + 1, len(order) - 1)]
