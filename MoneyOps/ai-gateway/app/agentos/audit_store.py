"""Durable, append-only audit trail for agent actions.

ObservationRegistry keeps a small in-memory ring for fast summaries; this
store is the durable source of truth. Records are written to MongoDB
(collection: ``agent_audit_trail``) and are never auto-deleted and never
modified after insert (``$setOnInsert`` upsert on ``record_id``).

Unlike the agent_memory ``outcomes:{agent}`` namespace (which carries a
30-day TTL and is a KV cache), this collection is a real audit trail.
"""

import os
from typing import Any, Dict, List, Optional

from app.utils.logger import get_logger

logger = get_logger(__name__)


class AuditTrailStore:
    """Append-only MongoDB-backed audit trail. Falls back to disabled."""

    COLLECTION = "agent_audit_trail"

    def __init__(self, db=None):
        self._coll = None
        self._available = False
        try:
            if db is not None:
                self._coll = db[self.COLLECTION]
            else:
                from pymongo import MongoClient
                uri = os.getenv("MONGODB_URI", "mongodb://127.0.0.1:27017")
                client = MongoClient(uri, serverSelectionTimeoutMS=2000)
                client.server_info()
                self._coll = client["moneyops"][self.COLLECTION]
            self._coll.create_index("record_id", unique=True)
            self._coll.create_index("timestamp")
            self._coll.create_index("org_id")
            self._available = True
            logger.info("audit_trail_store_available", collection=self.COLLECTION)
        except Exception as e:
            self._available = False
            logger.warning("audit_trail_store_unavailable", error=str(e))

    def append(self, record: Dict[str, Any]) -> bool:
        """Append one audit record. Never mutates an existing record."""
        if not self._available:
            return False
        try:
            record_id = record.get("record_id") or ""
            if not record_id:
                logger.warning("audit_trail_append_missing_record_id")
                return False
            doc = dict(record)
            doc["_id"] = record_id
            self._coll.update_one(
                {"_id": record_id},
                {"$setOnInsert": doc},
                upsert=True,
            )
            return True
        except Exception as e:
            logger.warning("audit_trail_append_failed", error=str(e))
            return False

    def recent(self, limit: int = 1000,
               org_id: Optional[str] = None,
               agent_name: Optional[str] = None) -> List[Dict[str, Any]]:
        """Most recent records, newest first. Used to hydrate the in-memory
        ring on startup and for durable queries."""
        if not self._available:
            return []
        try:
            query: Dict[str, Any] = {}
            if org_id:
                query["org_id"] = org_id
            if agent_name:
                query["agent_name"] = agent_name
            cursor = (self._coll.find(query, {"_id": 0})
                      .sort("timestamp", -1)
                      .limit(max(1, int(limit))))
            return list(cursor)
        except Exception as e:
            logger.warning("audit_trail_query_failed", error=str(e))
            return []

    def count(self) -> int:
        if not self._available:
            return 0
        try:
            return int(self._coll.estimated_document_count())
        except Exception:
            return 0

    def stats(self) -> Dict[str, Any]:
        return {
            "backend": "mongodb" if self._available else "unavailable",
            "collection": self.COLLECTION if self._available else None,
            "records": self.count(),
        }


audit_trail_store = AuditTrailStore()
