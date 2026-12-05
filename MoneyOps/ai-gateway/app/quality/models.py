"""
Structured models for the MoneyOps task-quality layer.

These models are deliberately dependency-free (stdlib only) so that the
vocabulary of *what the user asked for* and *what was actually verified* can be
unit-tested without booting the FastAPI app, Redis, Pinecone or the backend.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class RequirementKind(str, Enum):
    RETRIEVE = "retrieve"
    ANALYZE = "analyze"
    COMPARE = "compare"
    IDENTIFY = "identify"
    RECOMMEND = "recommend"
    EXECUTE = "execute"
    CLARIFY = "clarify"
    RESPOND = "respond"


class RequirementStatus(str, Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class VerificationStatus(str, Enum):
    NOT_VERIFIED = "not_verified"
    VERIFIED = "verified"
    PARTIAL = "partial"
    FAILED = "failed"


class ExecutionStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"


class ToolStatus(str, Enum):
    STARTED = "started"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


class Severity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    BLOCKING = "blocking"


@dataclass
class Requirement:
    """One independently verifiable promise made to the user."""

    id: str
    description: str
    kind: RequirementKind
    required: bool = True
    status: RequirementStatus = RequirementStatus.PENDING
    evidence: List[str] = field(default_factory=list)
    error: Optional[str] = None

    def complete(self, evidence: Optional[List[str]] = None) -> None:
        self.status = RequirementStatus.COMPLETED
        if evidence:
            self.evidence.extend(evidence)

    def fail(self, reason: str) -> None:
        self.status = RequirementStatus.FAILED
        self.error = reason

    def skip(self, reason: str) -> None:
        self.status = RequirementStatus.SKIPPED
        self.error = reason

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "description": self.description,
            "kind": self.kind.value,
            "required": self.required,
            "status": self.status.value,
            "evidence": list(self.evidence),
            "error": self.error,
        }


@dataclass
class TaskContract:
    """The explicit, checkable statement of what was promised."""

    raw_request: str
    org_id: str = ""
    user_id: Optional[str] = None
    intent: Optional[str] = None
    task_id: str = field(default_factory=lambda: f"task_{uuid.uuid4().hex[:12]}")
    requirements: List[Requirement] = field(default_factory=list)
    execution_status: ExecutionStatus = ExecutionStatus.PENDING
    verification_status: VerificationStatus = VerificationStatus.NOT_VERIFIED
    created_at: float = field(default_factory=time.time)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def add_requirement(
        self,
        description: str,
        kind: RequirementKind,
        required: bool = True,
        req_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Requirement:
        req = Requirement(
            id=req_id or f"r{len(self.requirements) + 1}",
            description=description,
            kind=kind,
            required=required,
        )
        self.requirements.append(req)
        if metadata:
            self.metadata.setdefault("requirement_metadata", {})[req.id] = metadata
        return req

    def get(self, req_id: str) -> Optional[Requirement]:
        for req in self.requirements:
            if req.id == req_id:
                return req
        return None

    @property
    def required_requirements(self) -> List[Requirement]:
        return [r for r in self.requirements if r.required]

    @property
    def unmet_required(self) -> List[Requirement]:
        return [
            r
            for r in self.required_requirements
            if r.status not in (RequirementStatus.COMPLETED, RequirementStatus.SKIPPED)
        ]

    @property
    def completion_ratio(self) -> float:
        required = self.required_requirements
        if not required:
            return 1.0
        done = sum(1 for r in required if r.status == RequirementStatus.COMPLETED)
        return done / len(required)

    @property
    def all_required_complete(self) -> bool:
        return not self.unmet_required

    def refresh_status(self) -> None:
        ratio = self.completion_ratio
        if self.all_required_complete:
            self.execution_status = ExecutionStatus.COMPLETED
        elif ratio > 0:
            self.execution_status = ExecutionStatus.PARTIAL
        elif any(r.status == RequirementStatus.FAILED for r in self.requirements):
            self.execution_status = ExecutionStatus.FAILED
        else:
            self.execution_status = ExecutionStatus.IN_PROGRESS

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "intent": self.intent,
            "org_id": self.org_id,
            "user_id": self.user_id,
            "raw_request": self.raw_request,
            "requirements": [r.to_dict() for r in self.requirements],
            "execution_status": self.execution_status.value,
            "verification_status": self.verification_status.value,
            "completion_ratio": round(self.completion_ratio, 4),
            "all_required_complete": self.all_required_complete,
            "created_at": self.created_at,
            "metadata": self.metadata,
        }


@dataclass
class ToolExecutionRecord:
    """Independent record of a tool/executor invocation.

    ``parameters`` must already be redacted by the caller (see
    :mod:`app.quality.redaction`); this record never stores raw credentials.
    """

    tool: str
    action: str
    status: ToolStatus
    read_only: bool = True
    parameters: Dict[str, Any] = field(default_factory=dict)
    result_summary: str = ""
    error: Optional[str] = None
    record_ids: List[str] = field(default_factory=list)
    started_at: float = field(default_factory=time.time)
    finished_at: float = field(default_factory=time.time)
    duration_ms: int = 0
    idempotency_key: Optional[str] = None
    verified: bool = False
    verification_detail: str = ""

    @property
    def succeeded(self) -> bool:
        return self.status == ToolStatus.SUCCEEDED

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tool": self.tool,
            "action": self.action,
            "status": self.status.value,
            "read_only": self.read_only,
            "parameters": self.parameters,
            "result_summary": self.result_summary[:500],
            "error": self.error,
            "record_ids": list(self.record_ids),
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_ms": self.duration_ms,
            "idempotency_key": self.idempotency_key,
            "verified": self.verified,
            "verification_detail": self.verification_detail,
        }


@dataclass
class VerificationCheck:
    name: str
    passed: bool
    detail: str
    severity: Severity = Severity.INFO

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "passed": self.passed,
            "detail": self.detail,
            "severity": self.severity.value,
        }


@dataclass
class VerificationResult:
    status: VerificationStatus
    checks: List[VerificationCheck] = field(default_factory=list)
    failures: List[str] = field(default_factory=list)
    verified_tool_count: int = 0
    total_tool_count: int = 0

    @property
    def blocked(self) -> bool:
        return any(
            (not c.passed) and c.severity == Severity.BLOCKING for c in self.checks
        )

    @property
    def passed(self) -> bool:
        return not self.blocked and self.status != VerificationStatus.FAILED

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status.value,
            "checks": [c.to_dict() for c in self.checks],
            "failures": list(self.failures),
            "blocked": self.blocked,
            "passed": self.passed,
            "verified_tool_count": self.verified_tool_count,
            "total_tool_count": self.total_tool_count,
        }


@dataclass
class EvaluationFinding:
    dimension: str
    passed: bool
    score: float
    detail: str
    severity: Severity = Severity.INFO

    def to_dict(self) -> Dict[str, Any]:
        return {
            "dimension": self.dimension,
            "passed": self.passed,
            "score": round(self.score, 4),
            "detail": self.detail,
            "severity": self.severity.value,
        }


@dataclass
class EvaluationResult:
    passed: bool
    score: float
    findings: List[EvaluationFinding] = field(default_factory=list)
    blocking_issues: List[str] = field(default_factory=list)
    suggestions: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "passed": self.passed,
            "score": round(self.score, 4),
            "findings": [f.to_dict() for f in self.findings],
            "blocking_issues": list(self.blocking_issues),
            "suggestions": list(self.suggestions),
        }


@dataclass
class TraceEvent:
    stage: str
    name: str
    status: str = "ok"
    duration_ms: int = 0
    data: Dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "stage": self.stage,
            "name": self.name,
            "status": self.status,
            "duration_ms": self.duration_ms,
            "data": self.data,
            "timestamp": self.timestamp,
        }


@dataclass
class ExecutionTrace:
    task_id: str
    org_id: str
    events: List[TraceEvent] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)

    def add(
        self,
        stage: str,
        name: str,
        status: str = "ok",
        duration_ms: int = 0,
        data: Optional[Dict[str, Any]] = None,
    ) -> TraceEvent:
        event = TraceEvent(
            stage=stage,
            name=name,
            status=status,
            duration_ms=duration_ms,
            data=data or {},
        )
        self.events.append(event)
        return event

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "org_id": self.org_id,
            "created_at": self.created_at,
            "events": [e.to_dict() for e in self.events],
        }
