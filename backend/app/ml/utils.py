"""Small serialization helpers shared by reports, the CLI, and the API."""

from __future__ import annotations

import math
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp with a ``Z`` suffix."""

    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def json_safe(value: Any) -> Any:
    """Convert NumPy, Path, and datetime values into JSON-friendly Python types."""

    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, list | tuple | set):
        return [json_safe(item) for item in value]
    if isinstance(value, np.ndarray):
        return json_safe(value.tolist())
    if isinstance(value, np.generic):
        return json_safe(value.item())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def safe_slug(value: str, *, max_length: int = 80) -> str:
    """Make a filesystem-safe name without allowing path traversal."""

    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip())
    cleaned = cleaned.strip("._-")
    if not cleaned:
        raise ValueError("Name must contain at least one safe character.")
    return cleaned[:max_length]
