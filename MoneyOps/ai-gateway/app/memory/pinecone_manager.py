"""
Pinecone Vector Store Integration for MoneyOps.
Provides persistent agent memory and RAG capabilities.
"""
from typing import List, Dict, Any, Optional
from datetime import datetime

from pinecone import Pinecone, ServerlessSpec
from app.utils.logger import get_logger

logger = get_logger(__name__)

# Pinecone config — loaded from app.config.settings (which reads root .env)
from app.config import settings as _cfg

PINECONE_API_KEY = _cfg.PINECONE_API_KEY
PINECONE_INDEX_NAME = _cfg.PINECONE_INDEX_NAME
PINECONE_HOST = _cfg.PINECONE_HOST

# Namespaces for different data types
NAMESPACE_COMPLIANCE = "compliance-rules"    # GST rules, tax regulations
NAMESPACE_CLIENTS = "client-patterns"        # Payment behaviors
NAMESPACE_INVOICES = "invoice-history"       # Past invoices for context
NAMESPACE_CONVERSATIONS = "conversation-memory"  # Long-term agent memory


class PineconeManager:
    """
    Manages Pinecone vector database for agent memory and RAG.
    Uses llama-text-embed-v2 (hosted by Pinecone) for embeddings.
    """

    def __init__(self, api_key: Optional[str] = None,
                 index_name: Optional[str] = None,
                 host: Optional[str] = None):
        self.pc = None
        self.index = None
        self.enabled = False
        self.index_name = index_name or PINECONE_INDEX_NAME
        self.host = host or PINECONE_HOST

        resolved_key = api_key or PINECONE_API_KEY
        if not resolved_key:
            logger.warning("pinecone_disabled", reason="missing_api_key")
            return

        try:
            self.pc = Pinecone(api_key=resolved_key)
            self._ensure_index_exists()
            self.index = self.pc.Index(self.index_name, host=self.host)
            self.enabled = True
            logger.info("pinecone_initialized", index=self.index_name)
        except Exception as e:
            logger.warning("pinecone_disabled", reason=str(e))

    def _ensure_index_exists(self):
        """Create index if it doesn't exist"""
        if self.pc is None:
            return
        try:
            existing_indexes = [idx.name for idx in self.pc.list_indexes()]
            
            if self.index_name not in existing_indexes:
                self.pc.create_index(
                    name=self.index_name,
                    dimension=1024,  # llama-text-embed-v2 dimension
                    metric="cosine",
                    spec=ServerlessSpec(
                        cloud="aws",
                        region="us-east-1"
                    )
                )
                logger.info("pinecone_index_created", index=self.index_name)
        except Exception as e:
            logger.error("pinecone_index_error", error=str(e))

    async def store_memory(
        self,
        namespace: str,
        record_id: str,
        text: str,
        metadata: Optional[Dict[str, Any]] = None
    ) -> bool:
        """
        Store a memory record in Pinecone.
        Pinecone auto-generates embeddings using llama-text-embed-v2.
        Metadata values must be strings, numbers, booleans, or lists of strings.
        """
        if not self.enabled or self.index is None:
            return False
        try:
            record: Dict[str, Any] = {
                "id": record_id,
                "text": text,
            }
            # Flatten metadata into top-level record (Pinecone v9+ does not support nested metadata)
            if metadata:
                for k, v in metadata.items():
                    if isinstance(v, (str, int, float, bool)):
                        record[k] = v
                    elif isinstance(v, list):
                        record[k] = [str(x) for x in v]
                    else:
                        record[k] = str(v)
            
            self.index.upsert_records(
                namespace=namespace,
                records=[record]
            )
            
            logger.info(
                "memory_stored",
                namespace=namespace,
                record_id=record_id,
            )
            return True
        except Exception as e:
            logger.error("memory_store_error", error=str(e), namespace=namespace)
            return False

    async def store_memory_batch(self, namespace: str, records: List[Dict[str, Any]]) -> bool:
        """Upsert many records in one Pinecone call (used by the RAG ingestor).

        Each record must be a flat dict with keys: id, text, plus optional
        scalar/list-of-scalar metadata fields (already pre-flattened).
        """
        if not records:
            return True
        if not self.enabled or self.index is None:
            return False
        try:
            self.index.upsert_records(namespace=namespace, records=records)
            logger.info("memory_batch_stored", namespace=namespace, count=len(records))
            return True
        except Exception as e:
            logger.error("memory_batch_store_error", error=str(e), namespace=namespace)
            return False

    async def search_memory(
        self,
        namespace: str,
        query: str,
        top_k: int = 5,
        filter: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        """
        Search memory using semantic similarity.
        Pinecone auto-converts query to vector using llama-text-embed-v2.
        """
        if not self.enabled or self.index is None:
            return []
        try:
            search_kwargs = {
                "namespace": namespace,
                "inputs": {"text": query},
                "top_k": top_k,
            }
            if filter:
                search_kwargs["filter"] = filter
            
            results = self.index.search(**search_kwargs)
            
            # Parse results — Pinecone v9+ returns SearchRecordsResponse
            matches = []
            if hasattr(results, 'result') and hasattr(results.result, 'hits'):
                for hit in results.result.hits:
                    fields = hit.fields if hasattr(hit, 'fields') else {}
                    text = fields.pop("text", "") if isinstance(fields, dict) else ""
                    matches.append({
                        "id": hit.id,
                        "score": hit.score,
                        "text": text,
                        "metadata": fields,  # remaining fields are metadata
                    })
            
            logger.info(
                "memory_searched",
                namespace=namespace,
                query=query[:50],
                results=len(matches),
            )
            return matches
        except Exception as e:
            logger.error("memory_search_error", error=str(e), namespace=namespace)
            return []

    async def store_compliance_rule(
        self,
        rule_id: str,
        rule_text: str,
        rule_type: str,  # "gst", "tds", "filing"
        applicable_states: List[str] = None
    ) -> bool:
        """Store a compliance rule for RAG-powered queries"""
        metadata = {
            "type": "compliance_rule",
            "rule_type": rule_type,
            "applicable_states": applicable_states or [],
            "timestamp": datetime.utcnow().isoformat(),
        }
        return await self.store_memory(
            namespace=NAMESPACE_COMPLIANCE,
            record_id=f"rule_{rule_id}",
            text=rule_text,
            metadata=metadata
        )

    async def store_client_pattern(
        self,
        client_id: str,
        client_name: str,
        payment_history: List[Dict[str, Any]]
    ) -> bool:
        """Store client payment behavior for predictive collections"""
        # Summarize payment behavior
        avg_days = 0
        on_time_count = 0
        for payment in payment_history:
            if payment.get("status") == "PAID":
                avg_days += payment.get("days_to_pay", 0)
                on_time_count += 1
        
        if on_time_count > 0:
            avg_days = avg_days / on_time_count
        
        text = f"Client: {client_name}. Average payment time: {avg_days:.0f} days. "
        text += f"Total invoices: {len(payment_history)}. "
        text += f"On-time payments: {on_time_count}."
        
        metadata = {
            "type": "client_pattern",
            "client_id": client_id,
            "client_name": client_name,
            "avg_days_to_pay": avg_days,
            "total_invoices": len(payment_history),
            "on_time_count": on_time_count,
            "risk_level": "high" if avg_days > 30 else "medium" if avg_days > 15 else "low",
        }
        
        return await self.store_memory(
            namespace=NAMESPACE_CLIENTS,
            record_id=f"client_{client_id}",
            text=text,
            metadata=metadata
        )

    async def search_similar_clients(
        self,
        query: str,
        top_k: int = 3
    ) -> List[Dict[str, Any]]:
        """Find clients with similar payment patterns"""
        return await self.search_memory(
            namespace=NAMESPACE_CLIENTS,
            query=query,
            top_k=top_k
        )

    async def search_compliance_info(
        self,
        query: str,
        rule_type: Optional[str] = None,
        top_k: int = 5
    ) -> List[Dict[str, Any]]:
        """Search compliance rules using RAG"""
        filter_dict = {}
        if rule_type:
            filter_dict["rule_type"] = rule_type
        
        return await self.search_memory(
            namespace=NAMESPACE_COMPLIANCE,
            query=query,
            top_k=top_k,
            filter=filter_dict if filter_dict else None
        )

    async def store_conversation_context(
        self,
        org_id: str,
        session_id: str,
        messages: List[Dict[str, str]]
    ) -> bool:
        """Store long-term conversation context"""
        text = " ".join([m.get("content", "") for m in messages])
        record_id = f"{org_id}_{session_id}_{datetime.utcnow().timestamp():.0f}"
        
        metadata = {
            "type": "conversation",
            "org_id": org_id,
            "session_id": session_id,
            "message_count": len(messages),
            "timestamp": datetime.utcnow().isoformat(),
        }
        
        return await self.store_memory(
            namespace=NAMESPACE_CONVERSATIONS,
            record_id=record_id,
            text=text,
            metadata=metadata
        )


# Singleton instance
pinecone_manager = PineconeManager()
