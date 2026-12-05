"""Redaction helpers for anything that is persisted into traces or evaluation logs."""
from __future__ import annotations

from typing import Any, Dict, Iterable

SENSITIVE_KEYS: Iterable[str] = (
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "authorization",
    "auth",
    "cookie",
    "session",
    "card",
    "cvv",
    "pan",
    "aadhaar",
    "ssn",
    "team_code",
    "teamactioncode",
    "x-team-code",
    "private_key",
)

MAX_STRING_LEN = 500
MAX_DEPTH = 6


def _is_sensitive(key: str) -> bool:
    lowered = key.lower().replace("-", "_")
    return any(marker in lowered for marker in SENSITIVE_KEYS)


def redact(value: Any, depth: int = 0) -> Any:
    """Return a copy of ``value`` safe to store in traces.

    - Sensitive keys are replaced with ``"[REDACTED]"``.
    - Long strings are truncated.
    - Recursion is depth-limited to avoid pathological payloads.
    """
    if depth > MAX_DEPTH:
        return "[TRUNCATED]"

    if isinstance(value, dict):
        redacted: Dict[str, Any] = {}
        for key, item in value.items():
            if _is_sensitive(str(key)):
                redacted[str(key)] = "[REDACTED]"
            else:
                redacted[str(key)] = redact(item, depth + 1)
        return redacted

    if isinstance(value, (list, tuple, set)):
        return [redact(item, depth + 1) for item in value]

    if isinstance(value, str):
        if len(value) > MAX_STRING_LEN:
            return value[:MAX_STRING_LEN] + "...[truncated]"
        return value

    if isinstance(value, (int, float, bool)) or value is None:
        return value

    return str(value)[:MAX_STRING_LEN]
