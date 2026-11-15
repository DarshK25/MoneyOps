"""
Tests for the client-side gRPC org-context interceptor.

The interceptor must inject x-org-id metadata on every outgoing call so the
backend's OrgContextServerInterceptor can populate its tenant ThreadLocal.
"""
import asyncio

import grpc
import pytest
from unittest.mock import AsyncMock, MagicMock

from app.adapters.grpc_client import _org_context_interceptor
from app.utils.tracing import set_org_id


class _Details:
    def __init__(self, metadata=None):
        self.metadata = metadata

    def _replace(self, **kwargs):
        copy = MagicMock()
        copy.metadata = kwargs.get("metadata")
        return copy


def test_unary_call_injects_org_from_request():
    interceptor = _org_context_interceptor()
    request = MagicMock()
    request.org_id = "org-abc"
    details = _Details()

    continuation = AsyncMock()

    asyncio.run(interceptor.intercept_unary_unary(continuation, details, request))

    called_details = continuation.await_args.args[0]
    assert ("x-org-id", "org-abc") in called_details.metadata


def test_unary_call_falls_back_to_org_contextvar():
    interceptor = _org_context_interceptor()
    request = MagicMock(spec=[])  # no org_id attribute at all
    details = _Details()

    continuation = AsyncMock()

    set_org_id("org-ctx")
    try:
        asyncio.run(interceptor.intercept_unary_unary(continuation, details, request))
    finally:
        set_org_id(None)

    called_details = continuation.await_args.args[0]
    assert ("x-org-id", "org-ctx") in called_details.metadata


def test_unary_call_request_org_wins_over_contextvar():
    interceptor = _org_context_interceptor()
    request = MagicMock()
    request.org_id = "org-request"
    details = _Details()
    continuation = AsyncMock()

    set_org_id("org-ctx")
    try:
        asyncio.run(interceptor.intercept_unary_unary(continuation, details, request))
    finally:
        set_org_id(None)

    called_details = continuation.await_args.args[0]
    assert ("x-org-id", "org-request") in called_details.metadata


def test_unary_call_without_any_org_sends_empty():
    interceptor = _org_context_interceptor()
    request = MagicMock(spec=[])
    details = _Details()
    continuation = AsyncMock()

    asyncio.run(interceptor.intercept_unary_unary(continuation, details, request))

    called_details = continuation.await_args.args[0]
    assert ("x-org-id", "") in called_details.metadata


def test_interceptor_implements_all_aio_interfaces():
    interceptor = _org_context_interceptor()
    assert isinstance(interceptor, grpc.aio.UnaryUnaryClientInterceptor)
    assert isinstance(interceptor, grpc.aio.UnaryStreamClientInterceptor)
    assert isinstance(interceptor, grpc.aio.StreamUnaryClientInterceptor)
    assert isinstance(interceptor, grpc.aio.StreamStreamClientInterceptor)
