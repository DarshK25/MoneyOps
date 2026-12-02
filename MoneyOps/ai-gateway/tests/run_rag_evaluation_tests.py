"""
Simple test runner for RAG evaluation tests (no pytest dependency).
"""

import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.rag.evaluate_standalone import (
    _evaluate_single_query,
    _compute_dcg,
    _compute_ndcg,
    test_document_loaders,
)
from app.rag.loaders import (
    PlainTextLoader,
    MarkdownLoader,
    HTMLLoader,
    JSONLoader,
    resolve_loader,
)


def test_perfect_precision_recall():
    """Test perfect retrieval (all relevant docs in top-K)."""
    retrieved = ["doc1", "doc2", "doc3", "doc4"]
    relevant = {"doc1": 3, "doc2": 2, "doc3": 2, "doc4": 1}
    k = 4
    
    metrics = _evaluate_single_query(retrieved, relevant, k)
    
    assert metrics["precision_at_k"] == 1.0, f"Expected 1.0, got {metrics['precision_at_k']}"
    assert metrics["recall_at_k"] == 1.0, f"Expected 1.0, got {metrics['recall_at_k']}"
    assert metrics["mrr"] == 1.0, f"Expected 1.0, got {metrics['mrr']}"
    print("✓ test_perfect_precision_recall PASSED")


def test_zero_precision_recall():
    """Test zero retrieval (no relevant docs in top-K)."""
    retrieved = ["noise1", "noise2", "noise3", "noise4"]
    relevant = {"doc1": 3, "doc2": 2, "doc3": 1}
    k = 4
    
    metrics = _evaluate_single_query(retrieved, relevant, k)
    
    assert metrics["precision_at_k"] == 0.0, f"Expected 0.0, got {metrics['precision_at_k']}"
    assert metrics["recall_at_k"] == 0.0, f"Expected 0.0, got {metrics['recall_at_k']}"
    assert metrics["mrr"] == 0.0, f"Expected 0.0, got {metrics['mrr']}"
    assert metrics["ndcg_at_k"] == 0.0, f"Expected 0.0, got {metrics['ndcg_at_k']}"
    print("✓ test_zero_precision_recall PASSED")


def test_partial_precision_recall():
    """Test partial retrieval (some relevant, some noise)."""
    retrieved = ["doc1", "noise1", "doc2", "noise2"]
    relevant = {"doc1": 3, "doc2": 2, "doc3": 1}
    k = 4
    
    metrics = _evaluate_single_query(retrieved, relevant, k)
    
    assert metrics["precision_at_k"] == 0.5, f"Expected 0.5, got {metrics['precision_at_k']}"  # 2 relevant out of 4
    assert abs(metrics["recall_at_k"] - 2/3) < 0.01, f"Expected ~0.667, got {metrics['recall_at_k']}"  # 2 out of 3 relevant docs
    assert metrics["mrr"] == 1.0, f"Expected 1.0, got {metrics['mrr']}"  # First result is relevant
    print("✓ test_partial_precision_recall PASSED")


def test_mrr_calculation():
    """Test MRR with relevant doc at different ranks."""
    # Relevant at rank 1
    retrieved = ["doc1", "noise1", "noise2"]
    relevant = {"doc1": 2}
    metrics = _evaluate_single_query(retrieved, relevant, 3)
    assert metrics["mrr"] == 1.0, f"Rank 1: Expected MRR=1.0, got {metrics['mrr']}"
    
    # Relevant at rank 2
    retrieved = ["noise1", "doc1", "noise2"]
    relevant = {"doc1": 2}
    metrics = _evaluate_single_query(retrieved, relevant, 3)
    assert metrics["mrr"] == 0.5, f"Rank 2: Expected MRR=0.5, got {metrics['mrr']}"
    
    # Relevant at rank 3
    retrieved = ["noise1", "noise2", "doc1"]
    relevant = {"doc1": 2}
    metrics = _evaluate_single_query(retrieved, relevant, 3)
    assert abs(metrics["mrr"] - 1/3) < 0.01, f"Rank 3: Expected MRR~0.333, got {metrics['mrr']}"
    
    print("✓ test_mrr_calculation PASSED")


def test_ndcg_calculation():
    """Test NDCG with graded relevance."""
    # Ideal ordering
    retrieved = ["doc1", "doc2", "doc3"]
    relevant = {"doc1": 3, "doc2": 2, "doc3": 1}
    ndcg = _compute_ndcg(retrieved, relevant, 3)
    assert ndcg == 1.0, f"Perfect ordering: Expected NDCG=1.0, got {ndcg}"
    
    # Reversed ordering
    retrieved = ["doc3", "doc2", "doc1"]
    relevant = {"doc1": 3, "doc2": 2, "doc3": 1}
    ndcg = _compute_ndcg(retrieved, relevant, 3)
    assert ndcg < 1.0, f"Reversed ordering: Expected NDCG<1.0, got {ndcg}"
    
    print("✓ test_ndcg_calculation PASSED")


def test_plaintext_loader():
    """Test PlainTextLoader."""
    loader = PlainTextLoader()
    content = b"This is plain text content."
    docs = loader.load(content, "test.txt")
    
    assert len(docs) == 1, f"Expected 1 doc, got {len(docs)}"
    assert docs[0].text == "This is plain text content.", f"Text mismatch: {docs[0].text}"
    assert docs[0].kind == "text", f"Expected kind='text', got {docs[0].kind}"
    assert docs[0].title == "test", f"Expected title='test', got {docs[0].title}"
    print("✓ test_plaintext_loader PASSED")


def test_markdown_loader():
    """Test MarkdownLoader."""
    loader = MarkdownLoader()
    content = b"# Heading\n\nThis is **markdown** content."
    docs = loader.load(content, "test.md")
    
    assert len(docs) == 1, f"Expected 1 doc, got {len(docs)}"
    assert "Heading" in docs[0].text, f"Expected 'Heading' in text: {docs[0].text}"
    assert "markdown" in docs[0].text, f"Expected 'markdown' in text: {docs[0].text}"
    assert docs[0].kind == "markdown", f"Expected kind='markdown', got {docs[0].kind}"
    print("✓ test_markdown_loader PASSED")


def test_html_loader():
    """Test HTMLLoader."""
    loader = HTMLLoader()
    content = b"<html><body><h1>Title</h1><p>Content here</p></body></html>"
    docs = loader.load(content, "test.html")
    
    assert len(docs) == 1, f"Expected 1 doc, got {len(docs)}"
    assert "Title" in docs[0].text, f"Expected 'Title' in text: {docs[0].text}"
    assert "Content here" in docs[0].text, f"Expected 'Content here' in text: {docs[0].text}"
    assert "<html>" not in docs[0].text, f"HTML tags should be stripped: {docs[0].text}"
    assert docs[0].kind == "text", f"Expected kind='text', got {docs[0].kind}"
    print("✓ test_html_loader PASSED")


def test_html_loader_strips_script_style():
    """Test HTMLLoader removes script and style tags."""
    loader = HTMLLoader()
    content = b"<html><head><style>body{color:red;}</style></head><body><script>alert('hi');</script><p>Visible</p></body></html>"
    docs = loader.load(content, "test.html")
    
    assert len(docs) == 1, f"Expected 1 doc, got {len(docs)}"
    assert "Visible" in docs[0].text, f"Expected 'Visible' in text: {docs[0].text}"
    assert "alert" not in docs[0].text, f"Script should be removed: {docs[0].text}"
    assert "color:red" not in docs[0].text, f"Style should be removed: {docs[0].text}"
    print("✓ test_html_loader_strips_script_style PASSED")


def test_json_loader():
    """Test JSONLoader."""
    loader = JSONLoader()
    content = b'{"question": "What is GST?", "answer": "Goods and Services Tax"}'
    docs = loader.load(content, "test.json")
    
    assert len(docs) > 0, f"Expected at least 1 doc, got {len(docs)}"
    combined_text = " ".join(doc.text for doc in docs)
    assert "GST" in combined_text or "Goods and Services Tax" in combined_text, \
        f"Expected GST content in text: {combined_text}"
    print("✓ test_json_loader PASSED")


def test_resolve_loader():
    """Test loader resolution."""
    loader = resolve_loader("document.txt")
    assert isinstance(loader, PlainTextLoader), f"Expected PlainTextLoader, got {type(loader)}"
    
    loader = resolve_loader("readme.md")
    assert isinstance(loader, MarkdownLoader), f"Expected MarkdownLoader, got {type(loader)}"
    
    loader = resolve_loader("page.html")
    assert isinstance(loader, HTMLLoader), f"Expected HTMLLoader, got {type(loader)}"
    
    loader = resolve_loader("data.json")
    assert isinstance(loader, JSONLoader), f"Expected JSONLoader, got {type(loader)}"
    
    print("✓ test_resolve_loader PASSED")


def run_all_tests():
    """Run all tests."""
    print("=" * 80)
    print("RAG EVALUATION TESTS")
    print("=" * 80)
    
    tests = [
        ("Metrics Calculation - Perfect", test_perfect_precision_recall),
        ("Metrics Calculation - Zero", test_zero_precision_recall),
        ("Metrics Calculation - Partial", test_partial_precision_recall),
        ("MRR Calculation", test_mrr_calculation),
        ("NDCG Calculation", test_ndcg_calculation),
        ("PlainTextLoader", test_plaintext_loader),
        ("MarkdownLoader", test_markdown_loader),
        ("HTMLLoader", test_html_loader),
        ("HTMLLoader - Script/Style Removal", test_html_loader_strips_script_style),
        ("JSONLoader", test_json_loader),
        ("Loader Resolution", test_resolve_loader),
    ]
    
    passed = 0
    failed = 0
    
    for name, test_func in tests:
        try:
            print(f"\nRunning: {name}")
            test_func()
            passed += 1
        except AssertionError as e:
            print(f"✗ {name} FAILED: {e}")
            failed += 1
        except Exception as e:
            print(f"✗ {name} ERROR: {e}")
            failed += 1
    
    print("\n" + "=" * 80)
    print(f"TESTS COMPLETE: {passed} passed, {failed} failed")
    print("=" * 80)
    
    return failed == 0


if __name__ == "__main__":
    success = run_all_tests()
    sys.exit(0 if success else 1)
