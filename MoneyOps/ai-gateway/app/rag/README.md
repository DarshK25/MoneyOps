# RAG Evaluation Scripts

This directory contains two evaluation scripts with different purposes.

## evaluate.py (Production Evaluation)

**Purpose:** Evaluate actual RAG retrieval quality against real Pinecone vector store

**Usage:**
```bash
python -m app.rag.evaluate --org-id test_org --top-k 4
```

**Requirements:**
- Pinecone credentials (PINECONE_API_KEY, PINECONE_INDEX_NAME, PINECONE_HOST)
- Ingested corpus in Pinecone
- Full app dependencies

**Retrieval:** Queries real Pinecone via `RagRetriever` with actual embeddings

**Tenant Isolation:** Tests real cross-tenant isolation with actual document ingestion and retrieval

**Use this script for:**
- Production/CI metrics reporting
- Resume claims validation
- Actual retrieval quality assessment
- Real tenant isolation verification

## evaluate_standalone.py (Metrics Validation)

**Purpose:** Validate metrics calculation correctness with simulated data

**Usage:**
```bash
python app/rag/evaluate_standalone.py --k 4 --json results.json
```

**Requirements:**
- None (no external dependencies or credentials needed)
- Works offline

**Retrieval:** Simulates retrieval by shuffling relevant documents and adding noise - **does not query Pinecone**

**Note:** Metrics from this script demonstrate calculation correctness only, **not actual retrieval quality**

**Use this script for:**
- Metrics formula validation (DCG, NDCG, MRR calculations)
- Offline testing without Pinecone access
- Quick verification that evaluation logic works
- Unit testing metrics computation

## Which Script to Use?

| Scenario | Script to Use |
|----------|---------------|
| Production metrics for resume claims | `evaluate.py` |
| CI/CD pipeline with real data | `evaluate.py` |
| Validate tenant isolation with real Pinecone | `evaluate.py` |
| Verify metrics formulas are correct | `evaluate_standalone.py` |
| Test evaluation logic without credentials | `evaluate_standalone.py` |
| Quick smoke test of evaluation harness | `evaluate_standalone.py` |

## Important Note on Metrics Reporting

**Resume claims and completion summaries MUST be backed by `evaluate.py` results, not `evaluate_standalone.py`.**

The standalone script's metrics (e.g., P@4=0.75, R@4=1.0) are from simulated retrieval, not actual RAG system performance.

## Implementation Details

### evaluate.py
- Imports: `from .retriever import rag_retriever`
- Retrieval: `await self.retriever.retrieve(query=query_text, org_id=org_id, top_k=self.top_k)`
- Random Seeds: Initialized (`random.seed(42)`, `np.random.seed(42)`)
- DCG Formula: Uses `math.log2(rank + 1)` per standard IR formula

### evaluate_standalone.py
- Imports: No app dependencies
- Retrieval: Simulates with `random.shuffle(retrieved_doc_ids)` + noise docs
- Random Seeds: Initialized (`random.seed(42)`) for reproducibility
- DCG Formula: Uses `math.log2(i + 1)` per standard IR formula

## Reproducibility

Both scripts initialize random seeds (`random.seed(42)`) to ensure reproducible results across runs. This allows:
- Regression detection
- Consistent baseline measurements
- Reliable metric comparisons

## See Also

- `README_EVALUATION.md` - Comprehensive evaluation infrastructure documentation
- `QUICKSTART_EVALUATION.md` - Quick start guide for running evaluations
- `evaluation_dataset.json` - Labeled query-document dataset
