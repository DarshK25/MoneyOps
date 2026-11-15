"""Tests for the durable agent audit trail (task: audit store must survive restarts)."""

import pytest

from app.agentos import observation as observation_module
from app.agentos.audit_store import AuditTrailStore
from app.agentos.observation import ObservationRegistry


class FakeCursor:
    def __init__(self, docs):
        self.docs = docs

    def sort(self, key, direction):
        self.docs = sorted(self.docs, key=lambda d: d.get(key, 0), reverse=(direction == -1))
        return self

    def limit(self, n):
        self.docs = self.docs[:max(0, n)]
        return self

    def __iter__(self):
        return iter(self.docs)


class FakeCollection:
    def __init__(self):
        self.docs = []
        self.upserts = []

    def create_index(self, *args, **kwargs):
        pass

    def update_one(self, filt, update, upsert=False):
        self.upserts.append((filt, update, upsert))
        rid = filt["_id"]
        existing = next((d for d in self.docs if d["_id"] == rid), None)
        if upsert and existing is None:
            self.docs.append(dict(update["$setOnInsert"]))
        elif existing is not None and "$set" in update:
            existing.update(update["$set"])

    def find(self, query, projection=None):
        docs = [d for d in self.docs if all(d.get(k) == v for k, v in query.items())]
        if projection:
            excluded = {k for k, v in projection.items() if v == 0}
            docs = [{k: v for k, v in d.items() if k not in excluded} for d in docs]
        return FakeCursor(docs)

    def estimated_document_count(self):
        return len(self.docs)


@pytest.fixture
def store_with_fake_coll():
    store = AuditTrailStore(db=None)
    coll = FakeCollection()
    store._coll = coll
    store._available = True
    return store, coll


def _record(rec_id, ts, org="org-1", agent="invoice_agent"):
    return {
        "record_id": rec_id,
        "agent_name": agent,
        "action": "execute",
        "decision_id": "",
        "reasoning": "r",
        "data_used": {},
        "expected_outcome": "e",
        "actual_outcome": "a",
        "execution_duration_ms": 10.0,
        "success": True,
        "error": None,
        "retries": 0,
        "agent_interactions": [],
        "org_id": org,
        "timestamp": ts,
        "message_ids": [],
    }


# ── AuditTrailStore.append ──────────────────────────────────────────────────

def test_append_uses_set_on_insert_never_mutates(store_with_fake_coll):
    store, coll = store_with_fake_coll
    rec = _record("r1", 100.0)

    assert store.append(rec) is True
    assert len(coll.upserts) == 1
    filt, update, upsert = coll.upserts[0]
    assert filt == {"_id": "r1"}
    assert "$setOnInsert" in update
    assert "$set" not in update
    assert upsert is True

    # appending the same record_id again must NOT mutate the stored doc
    rec2 = _record("r1", 100.0)
    rec2["actual_outcome"] = "TAMPERED"
    store.append(rec2)
    stored = coll.docs[0]
    assert stored["actual_outcome"] == "a"


def test_append_without_record_id_rejected(store_with_fake_coll):
    store, coll = store_with_fake_coll
    rec = _record("", 100.0)
    assert store.append(rec) is False
    assert coll.upserts == []


def test_append_failure_returns_false_not_raise(store_with_fake_coll):
    store, coll = store_with_fake_coll

    def boom(filt, update, upsert=False):
        raise RuntimeError("mongo down")

    coll.update_one = boom
    assert store.append(_record("r2", 1.0)) is False


# ── AuditTrailStore.recent / count ──────────────────────────────────────────

def test_recent_returns_newest_first_strips_id(store_with_fake_coll):
    store, coll = store_with_fake_coll
    for i in range(5):
        store.append(_record(f"r{i}", float(i)))

    docs = store.recent(limit=3)
    assert [d["record_id"] for d in docs] == ["r4", "r3", "r2"]
    assert all("_id" not in d for d in docs)


def test_recent_filters_by_org_and_agent(store_with_fake_coll):
    store, coll = store_with_fake_coll
    store.append(_record("a1", 1.0, org="org-1"))
    store.append(_record("a2", 2.0, org="org-2"))
    store.append(_record("a3", 3.0, org="org-1", agent="other"))

    docs = store.recent(org_id="org-1", agent_name="invoice_agent")
    assert [d["record_id"] for d in docs] == ["a1"]


def test_store_unavailable_is_safe():
    store = AuditTrailStore(db=None)
    store._available = False
    assert store.append(_record("r", 1.0)) is False
    assert store.recent() == []
    assert store.count() == 0


# ── ObservationRegistry integration ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_record_writes_to_durable_trail(monkeypatch):
    appended = []

    class StubStore:
        def append(self, record):
            appended.append(record)
            return True

    monkeypatch.setattr(observation_module, "audit_trail_store", StubStore())
    registry = ObservationRegistry()

    record_id = await registry.record("invoice_agent", "execute", org_id="org-9")

    assert len(appended) == 1
    assert appended[0]["record_id"] == record_id
    assert appended[0]["org_id"] == "org-9"


@pytest.mark.asyncio
async def test_record_survives_audit_trail_failure(monkeypatch):
    class BrokenStore:
        def append(self, record):
            raise RuntimeError("disk full")

    monkeypatch.setattr(observation_module, "audit_trail_store", BrokenStore())
    registry = ObservationRegistry()

    record_id = await registry.record("invoice_agent", "execute")
    assert record_id  # agent flow is not broken by audit failures
    assert len(registry._records) == 1


@pytest.mark.asyncio
async def test_load_recent_hydrates_registry(monkeypatch):
    docs = [_record(f"h{i}", float(i)) for i in range(3)]

    class StubStore:
        def recent(self, limit=1000, org_id=None, agent_name=None):
            return docs

    monkeypatch.setattr(observation_module, "audit_trail_store", StubStore())
    registry = ObservationRegistry()

    loaded = await registry.load_recent()
    assert loaded == 3
    assert [r.record_id for r in registry._records] == ["h0", "h1", "h2"]

    # hydrating again must not duplicate
    loaded2 = await registry.load_recent()
    assert loaded2 == 0
    assert len(registry._records) == 3


@pytest.mark.asyncio
async def test_load_recent_survives_store_failure(monkeypatch):
    class StubStore:
        def recent(self, limit=1000, org_id=None, agent_name=None):
            raise RuntimeError("mongo down")

    monkeypatch.setattr(observation_module, "audit_trail_store", StubStore())
    registry = ObservationRegistry()

    assert await registry.load_recent() == 0


def test_system_summary_includes_durable_backend(monkeypatch):
    class StubStore:
        def stats(self):
            return {"backend": "mongodb", "records": 42}

    monkeypatch.setattr(observation_module, "audit_trail_store", StubStore())
    summary = ObservationRegistry().get_system_summary()
    assert summary["durable_audit_trail"] == {"backend": "mongodb", "records": 42}
