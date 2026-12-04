"""
Pytest fixtures for agent validation tests
"""
import pytest
import asyncio
from typing import Dict, Any, Optional
from unittest.mock import AsyncMock, MagicMock, patch


@pytest.fixture
def mock_backend_adapter():
    """Mock backend adapter for testing"""
    adapter = AsyncMock()
    
    # Mock get_clients
    adapter.get_clients.return_value = [
        {
            "id": "client_1",
            "name": "Test Client 1",
            "displayName": "Test Client 1",
            "email": "client1@test.com",
            "status": "ACTIVE",
            "gstin": "29ABCDE1234F1Z5"
        },
        {
            "id": "client_2",
            "name": "Test Client 2",
            "displayName": "Test Client 2",
            "email": "client2@test.com",
            "status": "ACTIVE",
            "gstin": None
        }
    ]
    
    # Mock get_invoices
    adapter.get_invoices.return_value = AsyncMock(
        success=True,
        data=[
            {
                "id": "inv_1",
                "invoiceNumber": "INV-001",
                "clientName": "Test Client 1",
                "totalAmount": 1000.0,
                "status": "DRAFT",
                "createdAt": "2024-01-01T00:00:00Z"
            },
            {
                "id": "inv_2",
                "invoiceNumber": "INV-002",
                "clientName": "Test Client 2",
                "totalAmount": 2500.0,
                "status": "SENT",
                "createdAt": "2024-01-15T00:00:00Z"
            }
        ]
    )
    
    # Mock create_invoice_direct
    adapter.create_invoice_direct.return_value = AsyncMock(
        success=True,
        data={"id": "inv_new", "invoiceNumber": "INV-003", "status": "DRAFT"}
    )
    
    # Mock get_financial_summary
    adapter.get_financial_summary.return_value = AsyncMock(
        success=True,
        data={
            "totalIncome": 50000.0,
            "totalExpense": 30000.0,
            "netProfit": 20000.0,
            "revenue": 50000.0,
            "expenses": 30000.0
        }
    )
    
    # Mock _request for transactions
    adapter._request.return_value = AsyncMock(
        success=True,
        data={
            "content": [
                {
                    "id": "txn_1",
                    "type": "INCOME",
                    "amount": 1000.0,
                    "description": "Payment received",
                    "date": "2024-01-10"
                },
                {
                    "id": "txn_2",
                    "type": "EXPENSE",
                    "amount": 500.0,
                    "description": "Office supplies",
                    "date": "2024-01-11"
                }
            ]
        }
    )
    
    # Mock create_client
    adapter.create_client.return_value = AsyncMock(
        success=True,
        data={"id": "client_new", "name": "New Client", "status": "ACTIVE"}
    )
    
    # Mock validate_team_action_code
    adapter.validate_team_action_code.return_value = AsyncMock(
        success=True,
        data={"valid": True}
    )
    
    # Mock send_collection_email
    adapter.send_collection_email.return_value = AsyncMock(
        success=True,
        data={"sent": True, "message": "Email sent successfully"}
    )
    
    return adapter


@pytest.fixture
def mock_context():
    """Mock execution context"""
    return {
        "org_id": "test_org_123",
        "user_id": "test_user_456",
        "session_id": "test_session_789"
    }


@pytest.fixture
def tool_registry_instance():
    """Get tool registry instance"""
    from app.tools.tool_registry import ToolRegistry
    registry = ToolRegistry()
    registry.register_financial_tools()
    return registry


@pytest.fixture
def event_loop():
    """Create event loop for async tests"""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()
