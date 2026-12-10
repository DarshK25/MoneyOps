"""Lightweight request tracing context."""

from contextvars import ContextVar
from typing import Optional

_trace_id: ContextVar[Optional[str]] = ContextVar("trace_id", default=None)
_org_id: ContextVar[Optional[str]] = ContextVar("org_id", default=None)
_user_id: ContextVar[Optional[str]] = ContextVar("user_id", default=None)


def set_trace_id(trace_id: Optional[str]) -> Optional[str]:
    """Set the current trace id (returns the value set)."""
    _trace_id.set(trace_id)
    return trace_id


def get_trace_id() -> Optional[str]:
    """Get the current trace id, if any."""
    return _trace_id.get()


def set_org_id(org_id: Optional[str]) -> Optional[str]:
    """Set the current tenant/org scope (returns the value set)."""
    normalized = (org_id or "").strip() or None
    _org_id.set(normalized)
    return normalized


def get_org_id() -> Optional[str]:
    """Get the current tenant/org scope, if any."""
    return _org_id.get()


def set_user_id(user_id: Optional[str]) -> Optional[str]:
    """Set the current authenticated user scope (returns the value set)."""
    normalized = (user_id or "").strip() or None
    _user_id.set(normalized)
    return normalized


def get_user_id() -> Optional[str]:
    """Get the current authenticated user scope, if any."""
    return _user_id.get()
