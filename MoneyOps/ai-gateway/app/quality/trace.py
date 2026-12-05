"""In-process execution trace store.

A bounded ring buffer keeps the most recent traces available for inspection via
the API. Traces contain redacted data only. For durable retention, events are
also emitted to the structured logger.
"""
from __future__ import annotations

import threading
from collections import OrderedDict
from typing import Any, Dict, List, Optional

from app.quality.models import ExecutionTrace
from app.quality.redaction import redact
from app.utils.logger import get_logger

logger = get_logger(__name__)

_MAX_TRACES = 500


class TraceStore:
    def __init__(self, max_traces: int = _MAX_TRACES):
        self._traces: "OrderedDict[str, ExecutionTrace]" = OrderedDict()
        self._lock = threading.Lock()
        self._max = max_traces

    def create(self, task_id: str, org_id: str) -> ExecutionTrace:
        trace = ExecutionTrace(task_id=task_id, org_id=org_id)
        with self._lock:
            self._traces[task_id] = trace
            while len(self._traces) > self._max:
                self._traces.popitem(last=False)
        return trace

    def get(self, task_id: str) -> Optional[ExecutionTrace]:
        with self._lock:
            return self._traces.get(task_id)

    def recent(self, org_id: Optional[str] = None, limit: int = 20) -> List[Dict[str, Any]]:
        with self._lock:
            traces = list(self._traces.values())
        if org_id:
            traces = [t for t in traces if t.org_id == org_id]
        return [t.to_dict() for t in traces[-limit:]]

    def record_event(
        self,
        trace: ExecutionTrace,
        stage: str,
        name: str,
        status: str = "ok",
        duration_ms: int = 0,
        data: Optional[Dict[str, Any]] = None,
    ) -> None:
        safe = redact(data or {})
        trace.add(stage=stage, name=name, status=status, duration_ms=duration_ms, data=safe)
        try:
            logger.info(
                "quality_trace_event",
                task_id=trace.task_id,
                org_id=trace.org_id,
                stage=stage,
                name=name,
                status=status,
                duration_ms=duration_ms,
            )
        except Exception:
            pass


trace_store = TraceStore()
