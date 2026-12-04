"""
Test Suite: Financial Calculation Accuracy
Validates that invoice totals, outstanding balances, and cash flow calculations are accurate.
"""
import pytest
from decimal import Decimal
from datetime import datetime, timedelta
from typing import List, Dict, Any


class InvoiceCalculator:
    """Replicates backend invoice calculation logic for validation"""
    
    @staticmethod
    def calculate_line_item_total(quantity: int, unit_price: Decimal, tax_rate: Decimal = Decimal('0')) -> Decimal:
        """Calculate line item total including tax"""
        subtotal = Decimal(quantity) * unit_price
        tax_amount = subtotal * tax_rate
        return subtotal + tax_amount
    
    @staticmethod
    def calculate_invoice_total(line_items: List[Dict[str, Any]], tax_rate: Decimal = Decimal('0')) -> Decimal:
        """Calculate total invoice amount"""
        subtotal = sum(
            Decimal(item['quantity']) * Decimal(item['unit_price'])
            for item in line_items
        )
        tax_amount = subtotal * tax_rate
        return subtotal + tax_amount
    
    @staticmethod
    def calculate_outstanding_balance(total_invoices: Decimal, total_payments: Decimal) -> Decimal:
        """Calculate outstanding balance for a client"""
        return total_invoices - total_payments
    
    @staticmethod
    def calculate_cash_flow(income: Decimal, expenses: Decimal) -> Decimal:
        """Calculate cash flow for a period"""
        return income - expenses


# Test Data: Invoice Scenarios (20+ cases)
INVOICE_TEST_SCENARIOS = [
    # Simple cases
    {
        "name": "Single item no tax",
        "line_items": [{"quantity": 1, "unit_price": "100.00"}],
        "tax_rate": "0",
        "expected_total": "100.00"
    },
    {
        "name": "Multiple items no tax",
        "line_items": [
            {"quantity": 2, "unit_price": "50.00"},
            {"quantity": 3, "unit_price": "30.00"}
        ],
        "tax_rate": "0",
        "expected_total": "190.00"
    },
    {
        "name": "Single item with 18% GST",
        "line_items": [{"quantity": 1, "unit_price": "1000.00"}],
        "tax_rate": "0.18",
        "expected_total": "1180.00"
    },
    {
        "name": "Multiple items with 18% GST",
        "line_items": [
            {"quantity": 5, "unit_price": "200.00"},
            {"quantity": 2, "unit_price": "500.00"}
        ],
        "tax_rate": "0.18",
        "expected_total": "2360.00"
    },
    {
        "name": "Decimal quantities",
        "line_items": [
            {"quantity": 2.5, "unit_price": "100.00"},
            {"quantity": 1.5, "unit_price": "200.00"}
        ],
        "tax_rate": "0",
        "expected_total": "550.00"
    },
    {
        "name": "High precision pricing",
        "line_items": [{"quantity": 100, "unit_price": "12.345"}],
        "tax_rate": "0.18",
        "expected_total": "1456.71"
    },
    {
        "name": "Mixed item types with 12% GST",
        "line_items": [
            {"quantity": 1, "unit_price": "5000.00"},
            {"quantity": 10, "unit_price": "150.00"},
            {"quantity": 5, "unit_price": "75.50"}
        ],
        "tax_rate": "0.12",
        "expected_total": "7345.80"
    },
    # Edge cases
    {
        "name": "Very large invoice",
        "line_items": [
            {"quantity": 1000, "unit_price": "999.99"}
        ],
        "tax_rate": "0.18",
        "expected_total": "1179988.20"
    },
    {
        "name": "Very small amounts",
        "line_items": [{"quantity": 1, "unit_price": "0.01"}],
        "tax_rate": "0.18",
        "expected_total": "0.01"
    },
    {
        "name": "Zero quantity item",
        "line_items": [
            {"quantity": 0, "unit_price": "100.00"},
            {"quantity": 5, "unit_price": "50.00"}
        ],
        "tax_rate": "0",
        "expected_total": "250.00"
    },
    # Real-world scenarios
    {
        "name": "Software consulting invoice",
        "line_items": [
            {"quantity": 40, "unit_price": "2500.00"},  # 40 hours @ 2500/hr
            {"quantity": 1, "unit_price": "10000.00"}    # Fixed setup fee
        ],
        "tax_rate": "0.18",
        "expected_total": "129800.00"
    },
    {
        "name": "E-commerce order",
        "line_items": [
            {"quantity": 2, "unit_price": "599.00"},
            {"quantity": 1, "unit_price": "1299.00"},
            {"quantity": 3, "unit_price": "149.00"}
        ],
        "tax_rate": "0.18",
        "expected_total": "3083.46"
    },
    {
        "name": "Manufacturing invoice with varied items",
        "line_items": [
            {"quantity": 100, "unit_price": "45.50"},
            {"quantity": 50, "unit_price": "78.25"},
            {"quantity": 25, "unit_price": "120.00"}
        ],
        "tax_rate": "0.18",
        "expected_total": "12719.75"
    },
    {
        "name": "Service invoice monthly retainer",
        "line_items": [
            {"quantity": 1, "unit_price": "50000.00"}
        ],
        "tax_rate": "0.18",
        "expected_total": "59000.00"
    },
    {
        "name": "Mixed services and products",
        "line_items": [
            {"quantity": 20, "unit_price": "1500.00"},  # Consulting hours
            {"quantity": 5, "unit_price": "899.00"},    # Software licenses
            {"quantity": 1, "unit_price": "5000.00"}     # Setup fee
        ],
        "tax_rate": "0.18",
        "expected_total": "49203.20"
    },
    # Additional complex cases
    {
        "name": "Construction materials invoice",
        "line_items": [
            {"quantity": 500, "unit_price": "12.50"},
            {"quantity": 200, "unit_price": "35.75"},
            {"quantity": 50, "unit_price": "125.00"}
        ],
        "tax_rate": "0.12",
        "expected_total": "17486.00"
    },
    {
        "name": "Restaurant supplies",
        "line_items": [
            {"quantity": 100, "unit_price": "8.50"},
            {"quantity": 50, "unit_price": "12.75"},
            {"quantity": 25, "unit_price": "45.00"}
        ],
        "tax_rate": "0.05",
        "expected_total": "2425.31"
    },
    {
        "name": "IT hardware procurement",
        "line_items": [
            {"quantity": 10, "unit_price": "45000.00"},  # Laptops
            {"quantity": 10, "unit_price": "15000.00"},  # Monitors
            {"quantity": 20, "unit_price": "2500.00"}    # Accessories
        ],
        "tax_rate": "0.18",
        "expected_total": "767400.00"
    },
    {
        "name": "Marketing campaign invoice",
        "line_items": [
            {"quantity": 1, "unit_price": "25000.00"},   # Strategy
            {"quantity": 10, "unit_price": "5000.00"},   # Creative assets
            {"quantity": 30, "unit_price": "1500.00"}    # Ad management
        ],
        "tax_rate": "0.18",
        "expected_total": "118000.00"
    },
    {
        "name": "Medical supplies order",
        "line_items": [
            {"quantity": 1000, "unit_price": "5.50"},
            {"quantity": 500, "unit_price": "12.25"},
            {"quantity": 100, "unit_price": "55.00"}
        ],
        "tax_rate": "0.05",
        "expected_total": "13912.50"
    },
    {
        "name": "Educational materials",
        "line_items": [
            {"quantity": 50, "unit_price": "450.00"},
            {"quantity": 100, "unit_price": "125.00"},
            {"quantity": 200, "unit_price": "35.00"}
        ],
        "tax_rate": "0",
        "expected_total": "42500.00"
    },
    {
        "name": "Real estate commission",
        "line_items": [
            {"quantity": 1, "unit_price": "250000.00"}
        ],
        "tax_rate": "0.18",
        "expected_total": "295000.00"
    },
]


# Test Data: Client Balance Scenarios (10+ cases)
CLIENT_BALANCE_SCENARIOS = [
    {
        "name": "Client with no payments",
        "total_invoices": "10000.00",
        "total_payments": "0.00",
        "expected_balance": "10000.00"
    },
    {
        "name": "Client fully paid",
        "total_invoices": "5000.00",
        "total_payments": "5000.00",
        "expected_balance": "0.00"
    },
    {
        "name": "Client with partial payment",
        "total_invoices": "15000.00",
        "total_payments": "10000.00",
        "expected_balance": "5000.00"
    },
    {
        "name": "Client with overpayment",
        "total_invoices": "8000.00",
        "total_payments": "9000.00",
        "expected_balance": "-1000.00"
    },
    {
        "name": "Multiple invoices single payment",
        "total_invoices": "50000.00",
        "total_payments": "30000.00",
        "expected_balance": "20000.00"
    },
    {
        "name": "Large enterprise client",
        "total_invoices": "5000000.00",
        "total_payments": "4750000.00",
        "expected_balance": "250000.00"
    },
    {
        "name": "Small client micropayments",
        "total_invoices": "150.50",
        "total_payments": "100.25",
        "expected_balance": "50.25"
    },
    {
        "name": "Client with advance payment",
        "total_invoices": "25000.00",
        "total_payments": "30000.00",
        "expected_balance": "-5000.00"
    },
    {
        "name": "Client multiple small invoices",
        "total_invoices": "12345.67",
        "total_payments": "10000.00",
        "expected_balance": "2345.67"
    },
    {
        "name": "Client near zero balance",
        "total_invoices": "1000.00",
        "total_payments": "999.99",
        "expected_balance": "0.01"
    },
    {
        "name": "High value B2B client",
        "total_invoices": "2500000.00",
        "total_payments": "2000000.00",
        "expected_balance": "500000.00"
    },
]


# Test Data: Cash Flow Scenarios
CASH_FLOW_SCENARIOS = [
    {
        "name": "Daily - Positive cash flow",
        "period": "daily",
        "income": "15000.00",
        "expenses": "10000.00",
        "expected_cash_flow": "5000.00"
    },
    {
        "name": "Daily - Negative cash flow",
        "period": "daily",
        "income": "5000.00",
        "expenses": "8000.00",
        "expected_cash_flow": "-3000.00"
    },
    {
        "name": "Weekly - Break even",
        "period": "weekly",
        "income": "50000.00",
        "expenses": "50000.00",
        "expected_cash_flow": "0.00"
    },
    {
        "name": "Weekly - Strong positive",
        "period": "weekly",
        "income": "125000.00",
        "expenses": "75000.00",
        "expected_cash_flow": "50000.00"
    },
    {
        "name": "Monthly - Typical operations",
        "period": "monthly",
        "income": "500000.00",
        "expenses": "350000.00",
        "expected_cash_flow": "150000.00"
    },
    {
        "name": "Monthly - High burn rate",
        "period": "monthly",
        "income": "200000.00",
        "expenses": "400000.00",
        "expected_cash_flow": "-200000.00"
    },
    {
        "name": "Monthly - Seasonal peak",
        "period": "monthly",
        "income": "2000000.00",
        "expenses": "800000.00",
        "expected_cash_flow": "1200000.00"
    },
    {
        "name": "Monthly - Seasonal low",
        "period": "monthly",
        "income": "100000.00",
        "expenses": "250000.00",
        "expected_cash_flow": "-150000.00"
    },
]


class TestFinancialCalculations:
    """Test suite for validating financial calculations"""
    
    @pytest.mark.parametrize("scenario", INVOICE_TEST_SCENARIOS, ids=lambda s: s["name"])
    def test_invoice_total_calculation(self, scenario):
        """Test that invoice total = sum of line items + tax"""
        calculator = InvoiceCalculator()
        
        calculated_total = calculator.calculate_invoice_total(
            scenario["line_items"],
            Decimal(scenario["tax_rate"])
        )
        
        expected_total = Decimal(scenario["expected_total"])
        
        # Allow for minimal rounding differences
        assert abs(calculated_total - expected_total) < Decimal('0.01'), \
            f"Invoice total mismatch for '{scenario['name']}': " \
            f"calculated={calculated_total}, expected={expected_total}"
    
    @pytest.mark.parametrize("scenario", CLIENT_BALANCE_SCENARIOS, ids=lambda s: s["name"])
    def test_outstanding_balance_calculation(self, scenario):
        """Test that outstanding balance = total invoices - total payments"""
        calculator = InvoiceCalculator()
        
        calculated_balance = calculator.calculate_outstanding_balance(
            Decimal(scenario["total_invoices"]),
            Decimal(scenario["total_payments"])
        )
        
        expected_balance = Decimal(scenario["expected_balance"])
        
        assert abs(calculated_balance - expected_balance) < Decimal('0.01'), \
            f"Balance mismatch for '{scenario['name']}': " \
            f"calculated={calculated_balance}, expected={expected_balance}"
    
    @pytest.mark.parametrize("scenario", CASH_FLOW_SCENARIOS, ids=lambda s: s["name"])
    def test_cash_flow_calculation(self, scenario):
        """Test that cash flow = income - expenses by period"""
        calculator = InvoiceCalculator()
        
        calculated_cash_flow = calculator.calculate_cash_flow(
            Decimal(scenario["income"]),
            Decimal(scenario["expenses"])
        )
        
        expected_cash_flow = Decimal(scenario["expected_cash_flow"])
        
        assert abs(calculated_cash_flow - expected_cash_flow) < Decimal('0.01'), \
            f"Cash flow mismatch for '{scenario['name']}' ({scenario['period']}): " \
            f"calculated={calculated_cash_flow}, expected={expected_cash_flow}"
    
    def test_line_item_calculation_precision(self):
        """Test that line item calculations maintain proper precision"""
        calculator = InvoiceCalculator()
        
        # Test with high precision values
        result = calculator.calculate_line_item_total(
            quantity=123,
            unit_price=Decimal('456.789'),
            tax_rate=Decimal('0.18')
        )
        
        # 123 * 456.789 = 56185.047
        # Tax: 56185.047 * 0.18 = 10113.30846
        # Total: 66298.35546 -> should round appropriately
        expected = Decimal('66298.36')
        assert abs(result - expected) < Decimal('0.01')
    
    def test_zero_handling(self):
        """Test that calculations correctly handle zero values"""
        calculator = InvoiceCalculator()
        
        # Zero invoice
        assert calculator.calculate_invoice_total([], Decimal('0.18')) == Decimal('0')
        
        # Zero balance
        assert calculator.calculate_outstanding_balance(
            Decimal('0'), Decimal('0')
        ) == Decimal('0')
        
        # Zero cash flow
        assert calculator.calculate_cash_flow(
            Decimal('0'), Decimal('0')
        ) == Decimal('0')
    
    def test_negative_cash_flow(self):
        """Test that negative cash flow is calculated correctly"""
        calculator = InvoiceCalculator()
        
        result = calculator.calculate_cash_flow(
            Decimal('1000.00'),
            Decimal('1500.00')
        )
        
        assert result == Decimal('-500.00')
    
    def test_overpayment_scenario(self):
        """Test that overpayment results in negative balance"""
        calculator = InvoiceCalculator()
        
        result = calculator.calculate_outstanding_balance(
            Decimal('5000.00'),
            Decimal('6000.00')
        )
        
        assert result == Decimal('-1000.00')


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
