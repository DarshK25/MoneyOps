"""
Test suite for AI agent decision-making capabilities
Tests complex scenarios including ambiguous intent, multi-step workflows, 
error recovery, and context preservation
"""
import pytest
from unittest.mock import AsyncMock, patch, MagicMock, call
from app.agents.moneyops_agent import AgentSession, _merge_invoice_draft_from_text, _merge_client_draft_from_text


class TestAmbiguousIntentHandling:
    """Test agent behavior when user intent is ambiguous"""
    
    def test_gstin_skip_handling(self):
        """Test agent handles 'no GSTIN' responses correctly"""
        draft = {"_pending_field": "gstin"}
        
        # Test various ways user might skip GSTIN
        for text in ["not registered", "none", "skip", "no gstin", "NO GSTIN"]:
            result = _merge_client_draft_from_text(text, draft)
            assert result.get("_gstin_skipped") is True
    
    def test_company_name_pending_field(self):
        """Test agent captures company name when pending"""
        draft = {"_pending_field": "company_name"}
        result = _merge_client_draft_from_text("Acme Corporation", draft)
        assert result.get("company_name") == "Acme Corporation"
    
    def test_invoice_same_client_shortcut(self):
        """Test agent understands 'same client' reference"""
        draft = {"_last_client_name": "Previous Client"}
        result = _merge_invoice_draft_from_text("same client", draft)
        assert result.get("client_name") == "Previous Client"
    
    def test_invoice_item_description_capture(self):
        """Test agent captures service descriptions correctly"""
        draft = {}
        result = _merge_invoice_draft_from_text("Website development services", draft)
        assert result.get("_pending_line_item_description") is not None
        assert "website" in result["_pending_line_item_description"].lower()


class TestMultiStepWorkflow:
    """Test agent's ability to chain tools correctly in multi-step workflows"""
    
    @pytest.mark.asyncio
    async def test_client_creation_workflow(self, mock_backend_adapter):
        """Test complete client creation workflow"""
        from app.agents.moneyops_agent import execute_tool, AgentSession
        
        session = AgentSession(
            session_id="test_session",
            user_id="test_user",
            org_uuid="test_org",
            client_draft={"name": "Test Client", "email": "test@example.com"}
        )
        
        org_context = {"org_id": "test_org"}
        
        # First attempt without GSTIN should ask for it
        result = await execute_tool(
            "create_client",
            '{"name": "Test Client", "email": "test@example.com"}',
            session,
            org_context,
            mock_backend_adapter
        )
        
        assert result["status"] == "validation_error"
        assert "gstin" in result.get("missing_field", "").lower() or "team" in result.get("missing_field", "").lower()
    
    @pytest.mark.asyncio
    async def test_invoice_creation_workflow(self, mock_backend_adapter):
        """Test complete invoice creation workflow with validation steps"""
        from app.agents.moneyops_agent import execute_tool, AgentSession
        
        session = AgentSession(
            session_id="test_session",
            user_id="test_user",
            org_uuid="test_org",
            current_user_text="create an invoice"
        )
        
        org_context = {"org_id": "test_org"}
        
        # Invoice creation should request team code
        result = await execute_tool(
            "create_invoice",
            '{"clientId": "client_1", "items": []}',
            session,
            org_context,
            mock_backend_adapter
        )
        
        assert result["status"] == "validation_error"
        assert "team" in result.get("missing_field", "").lower() or "code" in result.get("message", "").lower()
    
    @pytest.mark.asyncio
    async def test_invoice_send_workflow(self, mock_backend_adapter):
        """Test invoice send workflow requires finding invoice first"""
        from app.agents.moneyops_agent import execute_tool, AgentSession
        
        session = AgentSession(
            session_id="test_session",
            user_id="test_user",
            org_uuid="test_org",
            verified_team_code="1234",
            last_invoice_mentioned="INV-999"  # Non-existent invoice
        )
        
        org_context = {"org_id": "test_org"}
        
        # Mock backend to return invoices list
        mock_backend_adapter.get = AsyncMock(return_value=[
            {"id": "inv_1", "invoiceNumber": "INV-001", "clientName": "Client 1"},
            {"id": "inv_2", "invoiceNumber": "INV-002", "clientName": "Client 2"}
        ])
        
        result = await execute_tool(
            "send_invoice_email",
            '{"invoice_number": "INV-999"}',
            session,
            org_context,
            mock_backend_adapter
        )
        
        assert result["status"] == "not_found"


class TestErrorRecovery:
    """Test agent's ability to recover from errors with fallback strategies"""
    
    @pytest.mark.asyncio
    async def test_tool_execution_error_handling(self, tool_registry_instance, mock_context):
        """Test tool execution handles errors gracefully"""
        # Test with invalid context (missing org_id)
        invalid_context = {"user_id": "test_user"}
        
        result = await tool_registry_instance.execute_tool(
            "analyze_cash_flow",
            {},
            invalid_context
        )
        
        assert result.success is False
        assert result.error is not None
    
    @pytest.mark.asyncio
    async def test_backend_failure_handling(self, tool_registry_instance, mock_context):
        """Test tool handles backend failures"""
        failing_backend = AsyncMock()
        failing_backend.get_invoices.side_effect = Exception("Backend connection failed")
        failing_backend._request.side_effect = Exception("Backend connection failed")
        failing_backend.get_financial_summary.side_effect = Exception("Backend connection failed")
        
        with patch('app.adapters.backend_adapter.get_backend_adapter', return_value=failing_backend):
            result = await tool_registry_instance.execute_tool(
                "analyze_cash_flow",
                {},
                mock_context
            )
            
            assert result.success is False
            assert "backend" in result.error.lower() or "connection" in result.error.lower()
    
    @pytest.mark.asyncio
    async def test_missing_data_handling(self, tool_registry_instance, mock_backend_adapter, mock_context):
        """Test tool handles missing data gracefully"""
        # Mock backend to return empty data
        mock_backend_adapter.get_invoices.return_value = AsyncMock(success=True, data=[])
        mock_backend_adapter._request.return_value = AsyncMock(success=True, data={"content": []})
        mock_backend_adapter.get_financial_summary.return_value = AsyncMock(success=True, data={})
        
        with patch('app.adapters.backend_adapter.get_backend_adapter', return_value=mock_backend_adapter):
            result = await tool_registry_instance.execute_tool(
                "analyze_cash_flow",
                {},
                mock_context
            )
            
            # Should succeed but with zero/null values
            assert result.success is True
            assert result.result is not None


class TestContextPreservation:
    """Test agent's ability to maintain state across multi-turn conversations"""
    
    def test_session_state_preservation(self):
        """Test AgentSession preserves state correctly"""
        session = AgentSession(
            session_id="test_session",
            user_id="test_user",
            org_uuid="test_org"
        )
        
        # Simulate multi-turn conversation
        session.last_client_results = [{"id": "client_1", "name": "Client A"}]
        session.last_invoice_mentioned = "INV-001"
        session.verified_team_code = "1234"
        
        # Verify state is preserved
        assert len(session.last_client_results) == 1
        assert session.last_invoice_mentioned == "INV-001"
        assert session.verified_team_code == "1234"
    
    def test_invoice_draft_persistence(self):
        """Test invoice draft data persists across interactions"""
        session = AgentSession(
            session_id="test_session",
            user_id="test_user",
            org_uuid="test_org"
        )
        
        # First interaction: set client
        session.invoice_draft_data = {"client_name": "Test Client"}
        
        # Second interaction: add items
        session.invoice_draft_data["items"] = [
            {"description": "Service 1", "amount": 1000}
        ]
        
        # Verify draft accumulated correctly
        assert session.invoice_draft_data["client_name"] == "Test Client"
        assert len(session.invoice_draft_data["items"]) == 1
    
    def test_client_draft_persistence(self):
        """Test client draft data persists and accumulates"""
        draft = {}
        
        # Interaction 1: Company name
        draft = _merge_client_draft_from_text("Acme Corp", {"_pending_field": "company_name"})
        assert draft["company_name"] == "Acme Corp"
        
        # Interaction 2: Skip GSTIN
        draft["_pending_field"] = "gstin"
        draft = _merge_client_draft_from_text("not registered", draft)
        assert draft.get("_gstin_skipped") is True
        assert draft["company_name"] == "Acme Corp"  # Still preserved


class TestComplexScenarios:
    """Test agent behavior in complex, realistic scenarios"""
    
    @pytest.mark.asyncio
    async def test_invoice_creation_full_scenario(self, tool_registry_instance, mock_backend_adapter, mock_context):
        """Test complete invoice creation scenario with multiple steps"""
        with patch('app.adapters.backend_adapter.get_backend_adapter', return_value=mock_backend_adapter):
            # Step 1: Analyze current financial state
            cash_flow = await tool_registry_instance.execute_tool(
                "analyze_cash_flow",
                {"period": "30d"},
                mock_context
            )
            assert cash_flow.success is True
            
            # Step 2: Check profit margins
            margins = await tool_registry_instance.execute_tool(
                "calculate_profit_margin",
                {},
                mock_context
            )
            assert margins.success is True
            
            # Step 3: Forecast future revenue
            forecast = await tool_registry_instance.execute_tool(
                "forecast_revenue",
                {"months_ahead": 3},
                mock_context
            )
            assert forecast.success is True
            
            # Verify all steps succeeded
            assert cash_flow.execution_time_ms is not None
            assert margins.execution_time_ms is not None
            assert forecast.execution_time_ms is not None
    
    @pytest.mark.asyncio
    async def test_financial_monitoring_scenario(self, tool_registry_instance, mock_backend_adapter, mock_context):
        """Test financial monitoring with anomaly detection and alerts"""
        with patch('app.adapters.backend_adapter.get_backend_adapter', return_value=mock_backend_adapter):
            # Step 1: Detect anomalies
            anomalies = await tool_registry_instance.execute_tool(
                "detect_anomalies",
                {},
                mock_context
            )
            assert anomalies.success is True
            
            # Step 2: Set alert thresholds based on findings
            alert = await tool_registry_instance.execute_tool(
                "set_alert_threshold",
                {"metric": "cash_balance", "threshold": 10000, "operator": "lt"},
                mock_context
            )
            assert alert.success is True
            assert alert.result["status"] == "configured"
    
    @pytest.mark.asyncio
    async def test_customer_analysis_scenario(self, tool_registry_instance, mock_backend_adapter, mock_context):
        """Test customer analysis and lifetime value computation"""
        with patch('app.adapters.backend_adapter.get_backend_adapter', return_value=mock_backend_adapter):
            # Analyze customer lifetime value
            ltv = await tool_registry_instance.execute_tool(
                "analyze_customer_lifetime_value",
                {},
                mock_context
            )
            assert ltv.success is True
            assert "average_lifetime_value" in ltv.result
            assert "top_clients" in ltv.result
            assert isinstance(ltv.result["top_clients"], list)


class TestToolChaining:
    """Test agent's ability to chain multiple tools correctly"""
    
    @pytest.mark.asyncio
    async def test_sequential_tool_execution(self, tool_registry_instance, mock_backend_adapter, mock_context):
        """Test executing tools in sequence"""
        with patch('app.adapters.backend_adapter.get_backend_adapter', return_value=mock_backend_adapter):
            results = []
            
            # Execute multiple tools in sequence
            for tool_name, params in [
                ("analyze_cash_flow", {}),
                ("calculate_profit_margin", {}),
                ("detect_anomalies", {}),
            ]:
                result = await tool_registry_instance.execute_tool(
                    tool_name,
                    params,
                    mock_context
                )
                results.append(result)
            
            # All should succeed
            assert all(r.success for r in results)
            assert len(results) == 3
    
    @pytest.mark.asyncio
    async def test_conditional_tool_chaining(self, tool_registry_instance, mock_backend_adapter, mock_context):
        """Test conditional tool execution based on results"""
        with patch('app.adapters.backend_adapter.get_backend_adapter', return_value=mock_backend_adapter):
            # First, check cash flow
            cash_flow = await tool_registry_instance.execute_tool(
                "analyze_cash_flow",
                {},
                mock_context
            )
            
            # If cash flow is negative, set alert
            if cash_flow.success and cash_flow.result.get("net_cash_flow", 0) < 0:
                alert = await tool_registry_instance.execute_tool(
                    "set_alert_threshold",
                    {"metric": "cash_flow", "threshold": 0, "operator": "lt"},
                    mock_context
                )
                assert alert.success is True
