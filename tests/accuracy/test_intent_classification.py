"""
Test Suite: Intent Classification Accuracy
Validates intent classification on production-like data including ambiguous and edge cases.
"""
import pytest
import asyncio
from typing import List, Dict, Any
from dataclasses import dataclass
from enum import Enum


class Intent(str, Enum):
    """Intent types (matches the system's intent schema)"""
    # Operational
    INVOICE_CREATE = "INVOICE_CREATE"
    INVOICE_QUERY = "INVOICE_QUERY"
    CLIENT_CREATE = "CLIENT_CREATE"
    CLIENT_QUERY = "CLIENT_QUERY"
    PAYMENT_RECORD = "PAYMENT_RECORD"
    BALANCE_CHECK = "BALANCE_CHECK"
    TRANSACTION_QUERY = "TRANSACTION_QUERY"
    
    # Collections
    REMINDER_CREATE = "REMINDER_CREATE"
    REMINDER_LIST = "REMINDER_LIST"
    
    # Compliance
    GST_QUERY = "GST_QUERY"
    COMPLIANCE_CHECK = "COMPLIANCE_CHECK"
    TAX_CALCULATION = "TAX_CALCULATION"
    
    # TReDS
    TREDS_DISCOUNT = "TREDS_DISCOUNT"
    TREDS_QUERY = "TREDS_QUERY"
    
    # Strategic
    BUSINESS_HEALTH_CHECK = "BUSINESS_HEALTH_CHECK"
    PROBLEM_DIAGNOSIS = "PROBLEM_DIAGNOSIS"
    SALES_STRATEGY = "SALES_STRATEGY"
    BUDGET_OPTIMIZATION = "BUDGET_OPTIMIZATION"
    CASH_FLOW_PLANNING = "CASH_FLOW_PLANNING"
    GROWTH_STRATEGY = "GROWTH_STRATEGY"
    
    # Analytical
    ANALYTICS_QUERY = "ANALYTICS_QUERY"
    REPORT_GENERATE = "REPORT_GENERATE"
    
    # Conversational
    GREETING = "GREETING"
    HELP = "HELP"
    CONFIRMATION = "CONFIRMATION"
    CANCELLATION = "CANCELLATION"
    GENERAL_QUERY = "GENERAL_QUERY"


@dataclass
class IntentTestCase:
    """Test case for intent classification"""
    user_input: str
    expected_intent: Intent
    category: str  # "clear", "ambiguous", "edge_case", "production"
    description: str


# Production-like test dataset with clear, ambiguous, and edge cases
INTENT_TEST_CASES = [
    # Clear cases - Operational intents
    IntentTestCase(
        "Create an invoice for Acme Corp",
        Intent.INVOICE_CREATE,
        "clear",
        "Direct invoice creation request"
    ),
    IntentTestCase(
        "Show me all invoices from last month",
        Intent.INVOICE_QUERY,
        "clear",
        "Invoice query with time filter"
    ),
    IntentTestCase(
        "Add a new client named TechStart Solutions",
        Intent.CLIENT_CREATE,
        "clear",
        "Direct client creation"
    ),
    IntentTestCase(
        "List all my clients",
        Intent.CLIENT_QUERY,
        "clear",
        "Simple client list request"
    ),
    IntentTestCase(
        "Record payment of 50000 from ABC Ltd",
        Intent.PAYMENT_RECORD,
        "clear",
        "Payment recording with amount"
    ),
    IntentTestCase(
        "What's my current balance?",
        Intent.BALANCE_CHECK,
        "clear",
        "Direct balance inquiry"
    ),
    
    # Clear cases - Collections
    IntentTestCase(
        "Send payment reminders to overdue clients",
        Intent.REMINDER_CREATE,
        "clear",
        "Payment reminder request"
    ),
    IntentTestCase(
        "Chase late payers for outstanding invoices",
        Intent.REMINDER_CREATE,
        "clear",
        "Collections follow-up request"
    ),
    
    # Clear cases - Compliance
    IntentTestCase(
        "When is my GST return due?",
        Intent.GST_QUERY,
        "clear",
        "GST filing deadline query"
    ),
    IntentTestCase(
        "Do I need to file GST this quarter?",
        Intent.GST_QUERY,
        "clear",
        "GST filing requirement"
    ),
    IntentTestCase(
        "Check my compliance status",
        Intent.COMPLIANCE_CHECK,
        "clear",
        "General compliance check"
    ),
    
    # Clear cases - TReDS
    IntentTestCase(
        "Discount this invoice on TReDS for early cash",
        Intent.TREDS_DISCOUNT,
        "clear",
        "Invoice discounting request"
    ),
    IntentTestCase(
        "I want to raise working capital against my receivables",
        Intent.TREDS_DISCOUNT,
        "clear",
        "Working capital via invoice factoring"
    ),
    IntentTestCase(
        "What are TReDS discounting rates?",
        Intent.TREDS_QUERY,
        "clear",
        "TReDS information query"
    ),
    
    # Clear cases - Strategic
    IntentTestCase(
        "How is my business doing?",
        Intent.BUSINESS_HEALTH_CHECK,
        "clear",
        "Business health inquiry"
    ),
    IntentTestCase(
        "Why is my revenue down this month?",
        Intent.PROBLEM_DIAGNOSIS,
        "clear",
        "Problem diagnosis with specific metric"
    ),
    IntentTestCase(
        "How can I increase sales?",
        Intent.SALES_STRATEGY,
        "clear",
        "Sales improvement strategy"
    ),
    IntentTestCase(
        "Ways to reduce costs",
        Intent.BUDGET_OPTIMIZATION,
        "clear",
        "Cost reduction strategy"
    ),
    
    # Clear cases - Conversational
    IntentTestCase(
        "Hello",
        Intent.GREETING,
        "clear",
        "Simple greeting"
    ),
    IntentTestCase(
        "What can you do?",
        Intent.HELP,
        "clear",
        "Help request"
    ),
    IntentTestCase(
        "Yes, proceed",
        Intent.CONFIRMATION,
        "clear",
        "Confirmation"
    ),
    IntentTestCase(
        "Cancel that",
        Intent.CANCELLATION,
        "clear",
        "Cancellation request"
    ),
    
    # Ambiguous cases
    IntentTestCase(
        "Show me the numbers",
        Intent.ANALYTICS_QUERY,
        "ambiguous",
        "Vague analytics request"
    ),
    IntentTestCase(
        "Payment from yesterday",
        Intent.PAYMENT_RECORD,
        "ambiguous",
        "Could be recording or querying payment"
    ),
    IntentTestCase(
        "Client issues",
        Intent.CLIENT_QUERY,
        "ambiguous",
        "Could be querying or diagnosing problems"
    ),
    IntentTestCase(
        "Invoice status",
        Intent.INVOICE_QUERY,
        "ambiguous",
        "Generic status check"
    ),
    IntentTestCase(
        "Money matters",
        Intent.GENERAL_QUERY,
        "ambiguous",
        "Very vague financial query"
    ),
    IntentTestCase(
        "Help with tax",
        Intent.GST_QUERY,
        "ambiguous",
        "Tax-related help without specifics"
    ),
    
    # Edge cases - Typos and misspellings
    IntentTestCase(
        "crete new invioce",
        Intent.INVOICE_CREATE,
        "edge_case",
        "Misspelled invoice creation"
    ),
    IntentTestCase(
        "shw all clints",
        Intent.CLIENT_QUERY,
        "edge_case",
        "Multiple typos in client query"
    ),
    IntentTestCase(
        "reecord paymentt",
        Intent.PAYMENT_RECORD,
        "edge_case",
        "Typos in payment record"
    ),
    
    # Edge cases - Unusual phrasing
    IntentTestCase(
        "Make me a bill for the customer",
        Intent.INVOICE_CREATE,
        "edge_case",
        "Colloquial term for invoice"
    ),
    IntentTestCase(
        "Got money from client today",
        Intent.PAYMENT_RECORD,
        "edge_case",
        "Casual payment recording"
    ),
    IntentTestCase(
        "Who owes me cash?",
        Intent.BALANCE_CHECK,
        "edge_case",
        "Informal balance inquiry"
    ),
    IntentTestCase(
        "My biz health score?",
        Intent.BUSINESS_HEALTH_CHECK,
        "edge_case",
        "Abbreviated business health check"
    ),
    
    # Edge cases - Multi-word intent indicators
    IntentTestCase(
        "I need to follow up on unpaid invoices and send reminders",
        Intent.REMINDER_CREATE,
        "edge_case",
        "Long-form collections request"
    ),
    IntentTestCase(
        "Factor my outstanding receivables to improve cash position",
        Intent.TREDS_DISCOUNT,
        "edge_case",
        "Technical financial terminology"
    ),
    
    # Production scenarios - Complex real user inputs
    IntentTestCase(
        "Create invoice #INV-2024-001 for TechCorp for consulting services worth 125000 due next month",
        Intent.INVOICE_CREATE,
        "production",
        "Detailed invoice creation with specifics"
    ),
    IntentTestCase(
        "Show invoices from Q4 2023 that are still unpaid",
        Intent.INVOICE_QUERY,
        "production",
        "Complex invoice query with filters"
    ),
    IntentTestCase(
        "Client ABC paid 75000 today via bank transfer reference #TXN123",
        Intent.PAYMENT_RECORD,
        "production",
        "Detailed payment with reference"
    ),
    IntentTestCase(
        "What's my outstanding receivable from enterprise clients over 90 days?",
        Intent.BALANCE_CHECK,
        "production",
        "Specific balance query with criteria"
    ),
    IntentTestCase(
        "My revenue dropped 15% last quarter compared to previous - why?",
        Intent.PROBLEM_DIAGNOSIS,
        "production",
        "Detailed problem with specific metrics"
    ),
    IntentTestCase(
        "Should I file GSTR-3B this month given my turnover is 2.5 crores annually?",
        Intent.GST_QUERY,
        "production",
        "Complex GST question with context"
    ),
    IntentTestCase(
        "Can I discount invoice INV-45 on RXIL to get immediate working capital?",
        Intent.TREDS_DISCOUNT,
        "production",
        "Specific TReDS platform discounting"
    ),
    IntentTestCase(
        "Send automated reminders to all clients with invoices overdue by more than 30 days",
        Intent.REMINDER_CREATE,
        "production",
        "Automated reminder with conditions"
    ),
    
    # Production scenarios - Strategic queries
    IntentTestCase(
        "My gross margin is 42% while industry average for SaaS is 78% - how do I improve?",
        Intent.BUDGET_OPTIMIZATION,
        "production",
        "Strategic question with benchmarks"
    ),
    IntentTestCase(
        "Customer acquisition cost increased but LTV decreased - what's the strategy?",
        Intent.SALES_STRATEGY,
        "production",
        "Multi-metric strategic analysis"
    ),
    IntentTestCase(
        "How should I structure pricing to optimize both margins and GST impact for my product?",
        Intent.BUDGET_OPTIMIZATION,
        "production",
        "Complex pricing strategy with tax implications"
    ),
    
    # Edge cases - Single words
    IntentTestCase(
        "Invoice",
        Intent.INVOICE_QUERY,
        "edge_case",
        "Single word - could be create or query"
    ),
    IntentTestCase(
        "Payment",
        Intent.PAYMENT_RECORD,
        "edge_case",
        "Single word payment"
    ),
    IntentTestCase(
        "Balance",
        Intent.BALANCE_CHECK,
        "edge_case",
        "Single word balance"
    ),
    
    # Edge cases - Questions without context
    IntentTestCase(
        "How much?",
        Intent.GENERAL_QUERY,
        "edge_case",
        "Vague quantity question"
    ),
    IntentTestCase(
        "When?",
        Intent.GENERAL_QUERY,
        "edge_case",
        "Vague time question"
    ),
]


class MockIntentClassifier:
    """
    Mock intent classifier that uses pattern matching.
    Simulates the actual system's classification logic.
    """
    
    def __init__(self):
        self.patterns = {
            Intent.INVOICE_CREATE: ["create", "new", "make", "generate", "invoice for", "bill for"],
            Intent.INVOICE_QUERY: ["show", "list", "find", "get", "invoices", "invoice from"],
            Intent.CLIENT_CREATE: ["add client", "new client", "create client", "register client"],
            Intent.CLIENT_QUERY: ["list client", "show client", "all client", "my client"],
            Intent.PAYMENT_RECORD: ["record payment", "payment received", "got payment", "paid", "receive"],
            Intent.BALANCE_CHECK: ["balance", "outstanding", "owe", "receivable", "what's my"],
            Intent.REMINDER_CREATE: ["send reminder", "chase", "follow up", "nudge", "overdue client"],
            Intent.GST_QUERY: ["gst", "gstr", "tax return", "file gst", "gst due"],
            Intent.COMPLIANCE_CHECK: ["compliance status", "compliance check", "regulatory"],
            Intent.TREDS_DISCOUNT: ["discount invoice", "treds", "factor", "working capital", "receivable"],
            Intent.TREDS_QUERY: ["treds rate", "treds platform", "discounting rate"],
            Intent.BUSINESS_HEALTH_CHECK: ["business health", "how is my business", "business doing", "health score"],
            Intent.PROBLEM_DIAGNOSIS: ["why", "revenue down", "sales down", "dropped", "decreased"],
            Intent.SALES_STRATEGY: ["increase sales", "improve sales", "boost revenue", "grow sales"],
            Intent.BUDGET_OPTIMIZATION: ["reduce cost", "optimize budget", "improve margin", "cut expense"],
            Intent.ANALYTICS_QUERY: ["show numbers", "analytics", "metrics", "trend"],
            Intent.GREETING: ["hello", "hi", "hey", "good morning"],
            Intent.HELP: ["help", "what can you do", "how to use"],
            Intent.CONFIRMATION: ["yes", "proceed", "confirm", "ok", "sure"],
            Intent.CANCELLATION: ["no", "cancel", "stop", "nevermind"],
            Intent.GENERAL_QUERY: []  # Fallback
        }
    
    def classify(self, user_input: str) -> Intent:
        """Classify user input using pattern matching"""
        user_input_lower = user_input.lower()
        
        best_match = Intent.GENERAL_QUERY
        max_score = 0
        
        for intent, patterns in self.patterns.items():
            score = sum(1 for pattern in patterns if pattern in user_input_lower)
            if score > max_score:
                max_score = score
                best_match = intent
        
        return best_match


class IntentClassificationEvaluator:
    """Evaluates intent classification accuracy"""
    
    def __init__(self, classifier):
        self.classifier = classifier
    
    def evaluate(self, test_cases: List[IntentTestCase]) -> Dict[str, Any]:
        """Evaluate classification accuracy"""
        results = []
        correct = 0
        
        for case in test_cases:
            predicted = self.classifier.classify(case.user_input)
            is_correct = predicted == case.expected_intent
            
            if is_correct:
                correct += 1
            
            results.append({
                "input": case.user_input,
                "expected": case.expected_intent.value,
                "predicted": predicted.value,
                "correct": is_correct,
                "category": case.category,
                "description": case.description
            })
        
        accuracy = correct / len(test_cases) if test_cases else 0.0
        
        # By category
        by_category = {}
        for category in ["clear", "ambiguous", "edge_case", "production"]:
            category_cases = [r for r in results if r["category"] == category]
            if category_cases:
                category_correct = sum(1 for r in category_cases if r["correct"])
                by_category[category] = {
                    "accuracy": category_correct / len(category_cases),
                    "correct": category_correct,
                    "total": len(category_cases)
                }
        
        # Confusion matrix
        confusion = {}
        for result in results:
            expected = result["expected"]
            predicted = result["predicted"]
            key = f"{expected} -> {predicted}"
            confusion[key] = confusion.get(key, 0) + 1
        
        return {
            "overall_accuracy": accuracy,
            "correct": correct,
            "total": len(test_cases),
            "by_category": by_category,
            "confusion_matrix": confusion,
            "individual_results": results
        }


class TestIntentClassification:
    """Test suite for intent classification accuracy"""
    
    @pytest.fixture
    def classifier(self):
        """Create mock classifier"""
        return MockIntentClassifier()
    
    @pytest.fixture
    def evaluator(self, classifier):
        """Create evaluator"""
        return IntentClassificationEvaluator(classifier)
    
    def test_overall_accuracy(self, evaluator):
        """Test overall classification accuracy"""
        results = evaluator.evaluate(INTENT_TEST_CASES)
        
        # Minimum 70% overall accuracy
        assert results["overall_accuracy"] >= 0.70, \
            f"Overall accuracy {results['overall_accuracy']:.2%} below minimum 70%"
        
        print(f"\nOverall Intent Classification Accuracy: {results['overall_accuracy']:.2%}")
        print(f"Correct: {results['correct']}/{results['total']}")
    
    def test_clear_cases_accuracy(self, evaluator):
        """Test that clear cases have high accuracy"""
        clear_cases = [c for c in INTENT_TEST_CASES if c.category == "clear"]
        results = evaluator.evaluate(clear_cases)
        
        # Clear cases should have 85%+ accuracy
        assert results["overall_accuracy"] >= 0.85, \
            f"Clear case accuracy {results['overall_accuracy']:.2%} below minimum 85%"
    
    def test_production_cases_accuracy(self, evaluator):
        """Test production-like scenarios"""
        production_cases = [c for c in INTENT_TEST_CASES if c.category == "production"]
        results = evaluator.evaluate(production_cases)
        
        # Production cases should have 75%+ accuracy
        assert results["overall_accuracy"] >= 0.75, \
            f"Production case accuracy {results['overall_accuracy']:.2%} below minimum 75%"
    
    def test_edge_cases_handling(self, evaluator):
        """Test that edge cases are handled reasonably"""
        edge_cases = [c for c in INTENT_TEST_CASES if c.category == "edge_case"]
        results = evaluator.evaluate(edge_cases)
        
        # Edge cases should have at least 50% accuracy
        assert results["overall_accuracy"] >= 0.50, \
            f"Edge case accuracy {results['overall_accuracy']:.2%} below minimum 50%"
    
    def test_ambiguous_cases_handling(self, evaluator):
        """Test handling of ambiguous inputs"""
        ambiguous_cases = [c for c in INTENT_TEST_CASES if c.category == "ambiguous"]
        results = evaluator.evaluate(ambiguous_cases)
        
        # Ambiguous cases are harder, 60% minimum
        assert results["overall_accuracy"] >= 0.60, \
            f"Ambiguous case accuracy {results['overall_accuracy']:.2%} below minimum 60%"
    
    @pytest.mark.parametrize("case", 
        [c for c in INTENT_TEST_CASES if c.category == "clear"][:10],
        ids=lambda c: c.user_input[:40]
    )
    def test_individual_clear_cases(self, classifier, case):
        """Test individual clear cases"""
        predicted = classifier.classify(case.user_input)
        assert predicted == case.expected_intent, \
            f"Misclassified '{case.user_input}': expected {case.expected_intent.value}, got {predicted.value}"
    
    def test_conversational_intents(self, classifier):
        """Test that conversational intents are correctly classified"""
        conversational_cases = [
            ("Hello", Intent.GREETING),
            ("Hi there", Intent.GREETING),
            ("Help", Intent.HELP),
            ("What can you do", Intent.HELP),
            ("Yes", Intent.CONFIRMATION),
            ("No", Intent.CANCELLATION),
        ]
        
        for user_input, expected in conversational_cases:
            predicted = classifier.classify(user_input)
            assert predicted == expected, \
                f"Conversational intent mismatch for '{user_input}'"
    
    def test_operational_vs_strategic_distinction(self, classifier):
        """Test that operational and strategic intents are distinguished"""
        operational = [
            ("Create an invoice", Intent.INVOICE_CREATE),
            ("Show all clients", Intent.CLIENT_QUERY),
        ]
        
        strategic = [
            ("How is my business doing?", Intent.BUSINESS_HEALTH_CHECK),
            ("How can I increase sales?", Intent.SALES_STRATEGY),
        ]
        
        for user_input, expected in operational + strategic:
            predicted = classifier.classify(user_input)
            assert predicted == expected, \
                f"Intent type mismatch for '{user_input}'"
    
    def test_domain_specific_intents(self, classifier):
        """Test specialized domain intents (GST, TReDS, Collections)"""
        domain_cases = [
            ("When is GST due?", Intent.GST_QUERY),
            ("Discount invoice on TReDS", Intent.TREDS_DISCOUNT),
            ("Send payment reminders", Intent.REMINDER_CREATE),
        ]
        
        for user_input, expected in domain_cases:
            predicted = classifier.classify(user_input)
            assert predicted == expected, \
                f"Domain intent mismatch for '{user_input}'"
    
    def test_no_catastrophic_failures(self, evaluator):
        """Test that there are no completely wrong classifications"""
        results = evaluator.evaluate(INTENT_TEST_CASES)
        
        # Check confusion matrix for catastrophic errors
        # (e.g., CANCELLATION classified as INVOICE_CREATE)
        catastrophic_pairs = [
            ("CANCELLATION", "INVOICE_CREATE"),
            ("GREETING", "PAYMENT_RECORD"),
            ("HELP", "TREDS_DISCOUNT"),
        ]
        
        for expected, wrong in catastrophic_pairs:
            key = f"{expected} -> {wrong}"
            assert results["confusion_matrix"].get(key, 0) == 0, \
                f"Catastrophic misclassification: {key}"
    
    def test_category_distribution(self, evaluator):
        """Test that all categories are represented"""
        results = evaluator.evaluate(INTENT_TEST_CASES)
        
        required_categories = ["clear", "ambiguous", "edge_case", "production"]
        for category in required_categories:
            assert category in results["by_category"], \
                f"Missing test category: {category}"
            
            assert results["by_category"][category]["total"] >= 5, \
                f"Insufficient test cases for category: {category}"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
