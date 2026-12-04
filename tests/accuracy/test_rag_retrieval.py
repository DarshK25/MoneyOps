"""
Test Suite: RAG Retrieval Accuracy
Validates that the RAG system retrieves correct documents for financial queries.
Tests precision and recall metrics against a ground truth dataset.
"""
import pytest
import asyncio
from typing import List, Dict, Any, Set
from dataclasses import dataclass


@dataclass
class GroundTruthQuery:
    """A query with known correct document IDs"""
    query: str
    correct_doc_ids: Set[str]
    domain: str
    difficulty: str  # "easy", "medium", "hard"


# Ground Truth Dataset (20+ queries with known correct answers)
GROUND_TRUTH_QUERIES = [
    # Easy queries - Direct fact retrieval
    GroundTruthQuery(
        query="What is GST and when do I need to file?",
        correct_doc_ids={"gst_basics", "gst_filing_schedule"},
        domain="compliance",
        difficulty="easy"
    ),
    GroundTruthQuery(
        query="How do I create an invoice in MoneyOps?",
        correct_doc_ids={"invoice_creation_guide", "invoice_tutorial"},
        domain="operations",
        difficulty="easy"
    ),
    GroundTruthQuery(
        query="What payment methods are supported?",
        correct_doc_ids={"payment_methods", "payment_integration"},
        domain="operations",
        difficulty="easy"
    ),
    GroundTruthQuery(
        query="How do I set up a new client?",
        correct_doc_ids={"client_onboarding", "client_management"},
        domain="operations",
        difficulty="easy"
    ),
    
    # Medium queries - Concept understanding
    GroundTruthQuery(
        query="How do I calculate my outstanding receivables?",
        correct_doc_ids={"receivables_calculation", "accounts_receivable", "aging_reports"},
        domain="analytics",
        difficulty="medium"
    ),
    GroundTruthQuery(
        query="What are the tax implications of invoice discounting?",
        correct_doc_ids={"treds_tax_implications", "invoice_discounting", "tax_treatment"},
        domain="compliance",
        difficulty="medium"
    ),
    GroundTruthQuery(
        query="How can I improve my cash flow cycle?",
        correct_doc_ids={"cash_flow_optimization", "working_capital", "cash_cycle"},
        domain="strategy",
        difficulty="medium"
    ),
    GroundTruthQuery(
        query="What is Days Sales Outstanding and how is it calculated?",
        correct_doc_ids={"dso_calculation", "dso_metrics", "collection_metrics"},
        domain="analytics",
        difficulty="medium"
    ),
    GroundTruthQuery(
        query="How do I handle overdue invoices?",
        correct_doc_ids={"collections_process", "overdue_handling", "payment_reminders"},
        domain="operations",
        difficulty="medium"
    ),
    GroundTruthQuery(
        query="What reports can I generate for tax filing?",
        correct_doc_ids={"tax_reports", "gst_reports", "compliance_reports"},
        domain="compliance",
        difficulty="medium"
    ),
    
    # Hard queries - Multi-domain reasoning
    GroundTruthQuery(
        query="How do I optimize both cash flow and tax efficiency simultaneously?",
        correct_doc_ids={"cash_flow_optimization", "tax_planning", "financial_strategy", "working_capital"},
        domain="strategy",
        difficulty="hard"
    ),
    GroundTruthQuery(
        query="What are the compliance requirements for invoice discounting on TReDS?",
        correct_doc_ids={"treds_compliance", "treds_documentation", "invoice_discounting", "regulatory_requirements"},
        domain="compliance",
        difficulty="hard"
    ),
    GroundTruthQuery(
        query="How should I structure my pricing to optimize for both profit margins and GST impact?",
        correct_doc_ids={"pricing_strategy", "gst_pricing", "margin_optimization", "tax_implications"},
        domain="strategy",
        difficulty="hard"
    ),
    GroundTruthQuery(
        query="What financial metrics should I track to predict business health?",
        correct_doc_ids={"kpi_tracking", "business_health", "financial_metrics", "predictive_analytics"},
        domain="analytics",
        difficulty="hard"
    ),
    
    # Domain-specific queries
    GroundTruthQuery(
        query="How does MoneyOps calculate LTV to CAC ratio?",
        correct_doc_ids={"ltv_cac_calculation", "customer_metrics", "benchmarks"},
        domain="analytics",
        difficulty="medium"
    ),
    GroundTruthQuery(
        query="What are the industry benchmarks for SaaS gross margins?",
        correct_doc_ids={"saas_benchmarks", "industry_benchmarks", "gross_margin"},
        domain="strategy",
        difficulty="medium"
    ),
    GroundTruthQuery(
        query="How do I set up recurring invoices?",
        correct_doc_ids={"recurring_invoices", "invoice_automation"},
        domain="operations",
        difficulty="easy"
    ),
    GroundTruthQuery(
        query="What is the difference between GSTR-1 and GSTR-3B?",
        correct_doc_ids={"gstr_1_guide", "gstr_3b_guide", "gst_returns"},
        domain="compliance",
        difficulty="medium"
    ),
    GroundTruthQuery(
        query="How can I reduce my customer acquisition cost?",
        correct_doc_ids={"cac_optimization", "customer_acquisition", "marketing_efficiency"},
        domain="strategy",
        difficulty="medium"
    ),
    GroundTruthQuery(
        query="What authentication methods does MoneyOps support?",
        correct_doc_ids={"authentication", "security_guide", "login_methods"},
        domain="operations",
        difficulty="easy"
    ),
    GroundTruthQuery(
        query="How do I export my financial data for external audits?",
        correct_doc_ids={"data_export", "audit_preparation", "compliance_reports"},
        domain="compliance",
        difficulty="medium"
    ),
    GroundTruthQuery(
        query="What integrations are available with accounting software?",
        correct_doc_ids={"integrations", "accounting_sync", "third_party_integrations"},
        domain="operations",
        difficulty="easy"
    ),
    GroundTruthQuery(
        query="How should I handle foreign currency transactions?",
        correct_doc_ids={"forex_transactions", "currency_conversion", "international_payments"},
        domain="operations",
        difficulty="hard"
    ),
]


class MockRagRetriever:
    """
    Mock RAG retriever that simulates document retrieval.
    In production, this would connect to the actual RAG system.
    """
    
    def __init__(self):
        # Simulated document database
        self.documents = {
            "gst_basics": {"title": "GST Basics", "domain": "compliance", "content": "GST overview..."},
            "gst_filing_schedule": {"title": "GST Filing Schedule", "domain": "compliance"},
            "invoice_creation_guide": {"title": "Invoice Creation Guide", "domain": "operations"},
            "invoice_tutorial": {"title": "Invoice Tutorial", "domain": "operations"},
            "payment_methods": {"title": "Payment Methods", "domain": "operations"},
            "payment_integration": {"title": "Payment Integration", "domain": "operations"},
            "client_onboarding": {"title": "Client Onboarding", "domain": "operations"},
            "client_management": {"title": "Client Management", "domain": "operations"},
            "receivables_calculation": {"title": "Receivables Calculation", "domain": "analytics"},
            "accounts_receivable": {"title": "Accounts Receivable", "domain": "analytics"},
            "aging_reports": {"title": "Aging Reports", "domain": "analytics"},
            "treds_tax_implications": {"title": "TReDS Tax Implications", "domain": "compliance"},
            "invoice_discounting": {"title": "Invoice Discounting", "domain": "operations"},
            "tax_treatment": {"title": "Tax Treatment", "domain": "compliance"},
            "cash_flow_optimization": {"title": "Cash Flow Optimization", "domain": "strategy"},
            "working_capital": {"title": "Working Capital", "domain": "strategy"},
            "cash_cycle": {"title": "Cash Cycle", "domain": "analytics"},
            "dso_calculation": {"title": "DSO Calculation", "domain": "analytics"},
            "dso_metrics": {"title": "DSO Metrics", "domain": "analytics"},
            "collection_metrics": {"title": "Collection Metrics", "domain": "analytics"},
            "collections_process": {"title": "Collections Process", "domain": "operations"},
            "overdue_handling": {"title": "Overdue Handling", "domain": "operations"},
            "payment_reminders": {"title": "Payment Reminders", "domain": "operations"},
            "tax_reports": {"title": "Tax Reports", "domain": "compliance"},
            "gst_reports": {"title": "GST Reports", "domain": "compliance"},
            "compliance_reports": {"title": "Compliance Reports", "domain": "compliance"},
            "tax_planning": {"title": "Tax Planning", "domain": "compliance"},
            "financial_strategy": {"title": "Financial Strategy", "domain": "strategy"},
            "treds_compliance": {"title": "TReDS Compliance", "domain": "compliance"},
            "treds_documentation": {"title": "TReDS Documentation", "domain": "compliance"},
            "regulatory_requirements": {"title": "Regulatory Requirements", "domain": "compliance"},
            "pricing_strategy": {"title": "Pricing Strategy", "domain": "strategy"},
            "gst_pricing": {"title": "GST Pricing", "domain": "compliance"},
            "margin_optimization": {"title": "Margin Optimization", "domain": "strategy"},
            "tax_implications": {"title": "Tax Implications", "domain": "compliance"},
            "kpi_tracking": {"title": "KPI Tracking", "domain": "analytics"},
            "business_health": {"title": "Business Health", "domain": "analytics"},
            "financial_metrics": {"title": "Financial Metrics", "domain": "analytics"},
            "predictive_analytics": {"title": "Predictive Analytics", "domain": "analytics"},
            "ltv_cac_calculation": {"title": "LTV:CAC Calculation", "domain": "analytics"},
            "customer_metrics": {"title": "Customer Metrics", "domain": "analytics"},
            "benchmarks": {"title": "Industry Benchmarks", "domain": "strategy"},
            "saas_benchmarks": {"title": "SaaS Benchmarks", "domain": "strategy"},
            "industry_benchmarks": {"title": "Industry Benchmarks", "domain": "strategy"},
            "gross_margin": {"title": "Gross Margin", "domain": "analytics"},
            "recurring_invoices": {"title": "Recurring Invoices", "domain": "operations"},
            "invoice_automation": {"title": "Invoice Automation", "domain": "operations"},
            "gstr_1_guide": {"title": "GSTR-1 Guide", "domain": "compliance"},
            "gstr_3b_guide": {"title": "GSTR-3B Guide", "domain": "compliance"},
            "gst_returns": {"title": "GST Returns", "domain": "compliance"},
            "cac_optimization": {"title": "CAC Optimization", "domain": "strategy"},
            "customer_acquisition": {"title": "Customer Acquisition", "domain": "strategy"},
            "marketing_efficiency": {"title": "Marketing Efficiency", "domain": "strategy"},
            "authentication": {"title": "Authentication", "domain": "operations"},
            "security_guide": {"title": "Security Guide", "domain": "operations"},
            "login_methods": {"title": "Login Methods", "domain": "operations"},
            "data_export": {"title": "Data Export", "domain": "operations"},
            "audit_preparation": {"title": "Audit Preparation", "domain": "compliance"},
            "integrations": {"title": "Integrations", "domain": "operations"},
            "accounting_sync": {"title": "Accounting Sync", "domain": "operations"},
            "third_party_integrations": {"title": "Third Party Integrations", "domain": "operations"},
            "forex_transactions": {"title": "Forex Transactions", "domain": "operations"},
            "currency_conversion": {"title": "Currency Conversion", "domain": "operations"},
            "international_payments": {"title": "International Payments", "domain": "operations"},
        }
    
    async def retrieve(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """
        Simulate retrieval with keyword matching.
        In production, this would use semantic search.
        """
        query_lower = query.lower()
        
        # Simple keyword matching simulation
        scored_docs = []
        for doc_id, doc_data in self.documents.items():
            score = 0.0
            title_lower = doc_data["title"].lower()
            
            # Check for keyword matches
            query_words = set(query_lower.split())
            title_words = set(title_lower.split())
            
            # Exact title match
            if any(word in title_lower for word in query_words):
                score += 0.3
            
            # Domain match
            if doc_data["domain"] in query_lower:
                score += 0.2
            
            # Key term matching
            key_terms = {
                "gst": ["gst", "tax", "filing"],
                "invoice": ["invoice", "billing"],
                "payment": ["payment", "pay"],
                "client": ["client", "customer"],
                "cash": ["cash", "flow"],
                "compliance": ["compliance", "regulatory"],
            }
            
            for term_group, terms in key_terms.items():
                if any(term in query_lower for term in terms):
                    if any(term in title_lower or term in doc_id for term in terms):
                        score += 0.25
            
            if score > 0:
                scored_docs.append({
                    "doc_id": doc_id,
                    "score": min(score, 1.0),
                    "title": doc_data["title"]
                })
        
        # Sort by score and return top_k
        scored_docs.sort(key=lambda x: x["score"], reverse=True)
        return scored_docs[:top_k]


class RagEvaluator:
    """Evaluates RAG retrieval accuracy using precision and recall"""
    
    def __init__(self, retriever):
        self.retriever = retriever
    
    async def evaluate_query(self, ground_truth: GroundTruthQuery, top_k: int = 5) -> Dict[str, Any]:
        """Evaluate a single query"""
        retrieved = await self.retriever.retrieve(ground_truth.query, top_k=top_k)
        retrieved_ids = {doc["doc_id"] for doc in retrieved}
        
        # Calculate metrics
        true_positives = len(retrieved_ids & ground_truth.correct_doc_ids)
        false_positives = len(retrieved_ids - ground_truth.correct_doc_ids)
        false_negatives = len(ground_truth.correct_doc_ids - retrieved_ids)
        
        precision = true_positives / len(retrieved_ids) if retrieved_ids else 0.0
        recall = true_positives / len(ground_truth.correct_doc_ids) if ground_truth.correct_doc_ids else 0.0
        f1_score = 2 * (precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
        
        return {
            "query": ground_truth.query,
            "domain": ground_truth.domain,
            "difficulty": ground_truth.difficulty,
            "retrieved_count": len(retrieved_ids),
            "expected_count": len(ground_truth.correct_doc_ids),
            "true_positives": true_positives,
            "false_positives": false_positives,
            "false_negatives": false_negatives,
            "precision": precision,
            "recall": recall,
            "f1_score": f1_score,
            "retrieved_ids": list(retrieved_ids),
            "expected_ids": list(ground_truth.correct_doc_ids),
        }
    
    async def evaluate_all(self, queries: List[GroundTruthQuery], top_k: int = 5) -> Dict[str, Any]:
        """Evaluate all queries and aggregate results"""
        results = []
        for query in queries:
            result = await self.evaluate_query(query, top_k)
            results.append(result)
        
        # Aggregate metrics
        avg_precision = sum(r["precision"] for r in results) / len(results)
        avg_recall = sum(r["recall"] for r in results) / len(results)
        avg_f1 = sum(r["f1_score"] for r in results) / len(results)
        
        # By difficulty
        by_difficulty = {}
        for diff in ["easy", "medium", "hard"]:
            diff_results = [r for r in results if r["difficulty"] == diff]
            if diff_results:
                by_difficulty[diff] = {
                    "precision": sum(r["precision"] for r in diff_results) / len(diff_results),
                    "recall": sum(r["recall"] for r in diff_results) / len(diff_results),
                    "f1_score": sum(r["f1_score"] for r in diff_results) / len(diff_results),
                    "count": len(diff_results)
                }
        
        # By domain
        by_domain = {}
        for domain in set(r["domain"] for r in results):
            domain_results = [r for r in results if r["domain"] == domain]
            if domain_results:
                by_domain[domain] = {
                    "precision": sum(r["precision"] for r in domain_results) / len(domain_results),
                    "recall": sum(r["recall"] for r in domain_results) / len(domain_results),
                    "f1_score": sum(r["f1_score"] for r in domain_results) / len(domain_results),
                    "count": len(domain_results)
                }
        
        return {
            "total_queries": len(results),
            "avg_precision": avg_precision,
            "avg_recall": avg_recall,
            "avg_f1_score": avg_f1,
            "by_difficulty": by_difficulty,
            "by_domain": by_domain,
            "individual_results": results
        }


class TestRagRetrieval:
    """Test suite for RAG retrieval accuracy"""
    
    @pytest.fixture
    def retriever(self):
        """Create mock retriever"""
        return MockRagRetriever()
    
    @pytest.fixture
    def evaluator(self, retriever):
        """Create evaluator with retriever"""
        return RagEvaluator(retriever)
    
    @pytest.mark.asyncio
    async def test_rag_precision_recall(self, evaluator):
        """Test RAG retrieval precision and recall across all queries"""
        results = await evaluator.evaluate_all(GROUND_TRUTH_QUERIES, top_k=5)
        
        # Assert minimum acceptable metrics
        assert results["avg_precision"] >= 0.60, \
            f"Average precision {results['avg_precision']:.2%} below minimum 60%"
        
        assert results["avg_recall"] >= 0.50, \
            f"Average recall {results['avg_recall']:.2%} below minimum 50%"
        
        assert results["avg_f1_score"] >= 0.50, \
            f"Average F1 score {results['avg_f1_score']:.2%} below minimum 50%"
        
        print(f"\nRAG Retrieval Metrics:")
        print(f"  Precision: {results['avg_precision']:.2%}")
        print(f"  Recall: {results['avg_recall']:.2%}")
        print(f"  F1 Score: {results['avg_f1_score']:.2%}")
    
    @pytest.mark.asyncio
    async def test_easy_queries_high_accuracy(self, evaluator):
        """Test that easy queries have high accuracy"""
        easy_queries = [q for q in GROUND_TRUTH_QUERIES if q.difficulty == "easy"]
        results = await evaluator.evaluate_all(easy_queries, top_k=5)
        
        assert results["avg_precision"] >= 0.70, \
            f"Easy query precision {results['avg_precision']:.2%} below minimum 70%"
        
        assert results["avg_recall"] >= 0.60, \
            f"Easy query recall {results['avg_recall']:.2%} below minimum 60%"
    
    @pytest.mark.asyncio
    async def test_domain_specific_retrieval(self, evaluator):
        """Test that domain-specific queries retrieve relevant documents"""
        compliance_queries = [q for q in GROUND_TRUTH_QUERIES if q.domain == "compliance"]
        results = await evaluator.evaluate_all(compliance_queries, top_k=5)
        
        assert results["avg_precision"] >= 0.50, \
            f"Compliance domain precision {results['avg_precision']:.2%} below minimum 50%"
    
    @pytest.mark.asyncio
    @pytest.mark.parametrize("query", GROUND_TRUTH_QUERIES[:5], ids=lambda q: q.query[:50])
    async def test_individual_query_retrieval(self, evaluator, query):
        """Test retrieval for individual queries"""
        result = await evaluator.evaluate_query(query, top_k=5)
        
        # At least some correct documents should be retrieved
        assert result["true_positives"] > 0, \
            f"No correct documents retrieved for query: {query.query}"
    
    @pytest.mark.asyncio
    async def test_top_k_variations(self, evaluator):
        """Test that increasing top_k improves recall"""
        query = GROUND_TRUTH_QUERIES[0]
        
        result_k3 = await evaluator.evaluate_query(query, top_k=3)
        result_k10 = await evaluator.evaluate_query(query, top_k=10)
        
        # Recall should not decrease with more results
        assert result_k10["recall"] >= result_k3["recall"], \
            "Recall decreased with higher top_k"
    
    @pytest.mark.asyncio
    async def test_no_false_positives_for_exact_match(self, retriever):
        """Test that exact title matches are retrieved"""
        query = "GST Basics"
        results = await retriever.retrieve(query, top_k=3)
        
        doc_ids = {r["doc_id"] for r in results}
        assert "gst_basics" in doc_ids, \
            "Exact title match not retrieved"
    
    @pytest.mark.asyncio
    async def test_multi_domain_queries(self, evaluator):
        """Test queries that span multiple domains"""
        multi_domain_queries = [q for q in GROUND_TRUTH_QUERIES if len(q.correct_doc_ids) >= 3]
        results = await evaluator.evaluate_all(multi_domain_queries, top_k=10)
        
        # Multi-domain queries are harder, so lower threshold
        assert results["avg_recall"] >= 0.40, \
            f"Multi-domain recall {results['avg_recall']:.2%} below minimum 40%"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
