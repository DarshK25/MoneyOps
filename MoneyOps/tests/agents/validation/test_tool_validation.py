"""
Test suite for validating all AI agent tools
Tests individual tool functionality, parameter validation, and error handling
"""
import pytest
from unittest.mock import AsyncMock, patch, MagicMock


class TestToolRegistry:
    """Test tool registry initialization and management"""
    
    def test_registry_initialization(self, tool_registry_instance):
        """Test that tool registry initializes correctly"""
        assert tool_registry_instance is not None
        tools = tool_registry_instance.list_tools()
        assert len(tools) > 0
        
    def test_financial_tools_registered(self, tool_registry_instance):
        """Test that all financial tools are registered"""
        expected_tools = [
            "analyze_cash_flow",
            "calculate_profit_margin",
            "benchmark_against_industry",
            "detect_anomalies",
            "set_alert_threshold",
            "forecast_revenue",
            "analyze_customer_lifetime_value"
        ]
        
        registered_tools = tool_registry_instance.list_tools(enabled_only=False)
        for tool_name in expected_tools:
            assert tool_name in registered_tools, f"Tool {tool_name} not registered"
    
    def test_get_tool_info(self, tool_registry_instance):
        """Test getting tool information"""
        tool_info = tool_registry_instance.get_tool_info("analyze_cash_flow")
        assert tool_info is not None
        assert tool_info["name"] == "analyze_cash_flow"
        assert "description" in tool_info
        assert "parameters" in tool_info
        assert "category" in tool_info
    
    def test_mvp_tools_filtering(self, tool_registry_instance):
        """Test MVP-ready tool filtering"""
        mvp_tools = tool_registry_instance.get_mvp_tools()
        assert len(mvp_tools) > 0
        for tool in mvp_tools:
            assert tool.mvp_ready is True
            assert tool.enabled is True
    
    def test_tools_by_category(self, tool_registry_instance):
        """Test filtering tools by category"""
        financial_tools = tool_registry_instance.get_tools_by_category("financial_analysis")
        assert len(financial_tools) > 0
        for tool in financial_tools:
            assert tool.category == "financial_analysis"


class TestToolParameterValidation:
    """Test parameter validation for all tools"""
    
    def test_validate_required_parameters(self, tool_registry_instance):
        """Test required parameter validation"""
        # set_alert_threshold requires metric and threshold
        is_valid, error = tool_registry_instance.validate_parameters(
            "set_alert_threshold",
            {"metric": "cash_balance", "threshold": 1000}
        )
        assert is_valid is True
        assert error is None
        
        # Missing required parameter
        is_valid, error = tool_registry_instance.validate_parameters(
            "set_alert_threshold",
            {"metric": "cash_balance"}  # Missing threshold
        )
        assert is_valid is False
        assert "threshold" in error
    
    def test_validate_optional_parameters(self, tool_registry_instance):
        """Test optional parameter handling"""
        # analyze_cash_flow has optional period parameter
        is_valid, error = tool_registry_instance.validate_parameters(
            "analyze_cash_flow",
            {}  # No parameters provided
        )
        assert is_valid is True
        assert error is None
    
    def test_validate_unknown_tool(self, tool_registry_instance):
        """Test validation with unknown tool"""
        is_valid, error = tool_registry_instance.validate_parameters(
            "unknown_tool",
            {}
        )
        assert is_valid is False
        assert "not found" in error.lower()


@pytest.mark.asyncio
class TestToolExecution:
    """Test actual tool execution with mocked backends"""
    
    async def test_analyze_cash_flow_execution(self, tool_registry_instance, mock_backend_adapter, mock_context):
        """Test cash flow analysis tool execution"""
        with patch('app.adapters.backend_adapter.get_backend_adapter', return_value=mock_backend_adapter):
            result = await tool_registry_instance.execute_tool(
                "analyze_cash_flow",
                {"period": "90d"},
                mock_context
            )
            
            assert result.success is True
            assert result.tool_name == "analyze_cash_flow"
            assert result.result is not None
            assert "cash_in" in result.result
            assert "cash_out" in result.result
            assert "net_cash_flow" in result.result
            assert result.execution_time_ms is not None
    
    async def test_calculate_profit_margin_execution(self, tool_registry_instance, mock_backend_adapter, mock_context):
        """Test profit margin calculation tool execution"""
        with patch('app.adapters.backend_adapter.get_backend_adapter', return_value=mock_backend_adapter):
            result = await tool_registry_instance.execute_tool(
                "calculate_profit_margin",
                {"period": "MONTH"},
                mock_context
            )
            
            assert result.success is True
            assert result.result is not None
            assert "revenue" in result.result
            assert "expenses" in result.result
            assert "net_profit" in result.result
            assert "net_margin_percent" in result.result
    
    async def test_forecast_revenue_execution(self, tool_registry_instance, mock_backend_adapter, mock_context):
        """Test revenue forecast tool execution"""
        with patch('app.adapters.backend_adapter.get_backend_adapter', return_value=mock_backend_adapter):
            result = await tool_registry_instance.execute_tool(
                "forecast_revenue",
                {"months_ahead": 3},
                mock_context
            )
            
            assert result.success is True
            assert result.result is not None
            assert "baseline_monthly_forecast" in result.result
            assert "confidence" in result.result
    
    async def test_detect_anomalies_execution(self, tool_registry_instance, mock_backend_adapter, mock_context):
        """Test anomaly detection tool execution"""
        with patch('app.adapters.backend_adapter.get_backend_adapter', return_value=mock_backend_adapter):
            result = await tool_registry_instance.execute_tool(
                "detect_anomalies",
                {},
                mock_context
            )
            
            assert result.success is True
            assert result.result is not None
            assert "anomalies" in result.result
            assert "count" in result.result
    
    async def test_set_alert_threshold_execution(self, tool_registry_instance, mock_backend_adapter, mock_context):
        """Test alert threshold configuration"""
        with patch('app.adapters.backend_adapter.get_backend_adapter', return_value=mock_backend_adapter):
            result = await tool_registry_instance.execute_tool(
                "set_alert_threshold",
                {"metric": "cash_balance", "threshold": 5000, "operator": "lt"},
                mock_context
            )
            
            assert result.success is True
            assert result.result is not None
            assert result.result["status"] == "configured"
            assert result.result["metric"] == "cash_balance"
    
    async def test_tool_execution_with_invalid_params(self, tool_registry_instance, mock_context):
        """Test tool execution fails with invalid parameters"""
        result = await tool_registry_instance.execute_tool(
            "set_alert_threshold",
            {"metric": "cash_balance"},  # Missing required threshold
            mock_context
        )
        
        assert result.success is False
        assert result.error is not None
        assert "threshold" in result.error.lower()
    
    async def test_tool_execution_disabled_tool(self, tool_registry_instance, mock_context):
        """Test execution of disabled tool"""
        # Disable a tool
        tool = tool_registry_instance.get_tool("analyze_cash_flow")
        tool.enabled = False
        
        result = await tool_registry_instance.execute_tool(
            "analyze_cash_flow",
            {},
            mock_context
        )
        
        assert result.success is False
        assert "disabled" in result.error.lower()
        
        # Re-enable for other tests
        tool.enabled = True
    
    async def test_tool_execution_unknown_tool(self, tool_registry_instance, mock_context):
        """Test execution of unknown tool"""
        result = await tool_registry_instance.execute_tool(
            "nonexistent_tool",
            {},
            mock_context
        )
        
        assert result.success is False
        assert "not found" in result.error.lower()
    
    async def test_analyze_customer_lifetime_value(self, tool_registry_instance, mock_backend_adapter, mock_context):
        """Test customer lifetime value analysis"""
        with patch('app.adapters.backend_adapter.get_backend_adapter', return_value=mock_backend_adapter):
            result = await tool_registry_instance.execute_tool(
                "analyze_customer_lifetime_value",
                {},
                mock_context
            )
            
            assert result.success is True
            assert result.result is not None
            assert "average_lifetime_value" in result.result
            assert "top_clients" in result.result
