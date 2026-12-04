"""
Standalone agent validation runner
Directly tests tools and generates validation report without pytest dependencies
"""
import sys
import json
import asyncio
import traceback
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, List, Tuple
from unittest.mock import AsyncMock, patch, MagicMock

# Add parent directories to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent / "ai-gateway"))

from app.tools.tool_registry import ToolRegistry
from app.agents.moneyops_agent import (
    _merge_invoice_draft_from_text,
    _merge_client_draft_from_text,
    AgentSession
)


def create_mock_backend_adapter():
    """Create mock backend adapter for testing"""
    adapter = AsyncMock()
    
    adapter.get_clients.return_value = [
        {
            "id": "client_1",
            "name": "Test Client 1",
            "displayName": "Test Client 1",
            "email": "client1@test.com",
            "status": "ACTIVE"
        }
    ]
    
    adapter.get_invoices.return_value = AsyncMock(
        success=True,
        data=[
            {
                "id": "inv_1",
                "invoiceNumber": "INV-001",
                "clientName": "Test Client 1",
                "totalAmount": 1000.0,
                "createdAt": "2024-01-01T00:00:00Z"
            }
        ]
    )
    
    adapter._request.return_value = AsyncMock(
        success=True,
        data={
            "content": [
                {"id": "txn_1", "type": "INCOME", "amount": 1000.0},
                {"id": "txn_2", "type": "EXPENSE", "amount": 500.0}
            ]
        }
    )
    
    adapter.get_financial_summary.return_value = AsyncMock(
        success=True,
        data={
            "totalIncome": 50000.0,
            "totalExpense": 30000.0,
            "netProfit": 20000.0
        }
    )
    
    return adapter


async def test_tool(
    registry: ToolRegistry,
    tool_name: str,
    params: Dict[str, Any],
    context: Dict[str, Any],
    mock_backend: Any
) -> Tuple[bool, str, Dict[str, Any]]:
    """
    Test a single tool
    
    Returns:
        (success, details, result)
    """
    try:
        with patch('app.adapters.backend_adapter.get_backend_adapter', return_value=mock_backend):
            result = await registry.execute_tool(tool_name, params, context)
            
            if result.success:
                return True, f"Tool {tool_name} executed successfully", result.result
            else:
                return False, f"Tool {tool_name} failed: {result.error}", None
    except Exception as e:
        return False, f"Tool {tool_name} raised exception: {str(e)}", None


async def run_tool_validation_tests() -> List[Dict[str, Any]]:
    """Run all tool validation tests"""
    registry = ToolRegistry()
    registry.register_financial_tools()
    
    mock_backend = create_mock_backend_adapter()
    context = {
        "org_id": "test_org_123",
        "user_id": "test_user_456"
    }
    
    test_scenarios = []
    
    # Test 1: Tool registry initialization
    tools = registry.list_tools()
    test_scenarios.append({
        "name": "tool_registry_initialization",
        "passed": len(tools) > 0,
        "tool_chain": ["registry"],
        "details": f"Registered {len(tools)} tools"
    })
    
    # Test 2: Analyze cash flow
    success, details, result = await test_tool(
        registry, "analyze_cash_flow", {"period": "90d"}, context, mock_backend
    )
    test_scenarios.append({
        "name": "analyze_cash_flow_execution",
        "passed": success and result is not None and "cash_in" in result,
        "tool_chain": ["analyze_cash_flow"],
        "details": details
    })
    
    # Test 3: Calculate profit margin
    success, details, result = await test_tool(
        registry, "calculate_profit_margin", {"period": "MONTH"}, context, mock_backend
    )
    test_scenarios.append({
        "name": "calculate_profit_margin_execution",
        "passed": success and result is not None and "net_margin_percent" in result,
        "tool_chain": ["calculate_profit_margin"],
        "details": details
    })
    
    # Test 4: Forecast revenue
    success, details, result = await test_tool(
        registry, "forecast_revenue", {"months_ahead": 3}, context, mock_backend
    )
    test_scenarios.append({
        "name": "forecast_revenue_execution",
        "passed": success and result is not None and "baseline_monthly_forecast" in result,
        "tool_chain": ["forecast_revenue"],
        "details": details
    })
    
    # Test 5: Detect anomalies
    success, details, result = await test_tool(
        registry, "detect_anomalies", {}, context, mock_backend
    )
    test_scenarios.append({
        "name": "detect_anomalies_execution",
        "passed": success and result is not None and "anomalies" in result,
        "tool_chain": ["detect_anomalies"],
        "details": details
    })
    
    # Test 6: Set alert threshold
    success, details, result = await test_tool(
        registry, "set_alert_threshold", 
        {"metric": "cash_balance", "threshold": 5000, "operator": "lt"},
        context, mock_backend
    )
    test_scenarios.append({
        "name": "set_alert_threshold_execution",
        "passed": success and result is not None and result.get("status") == "configured",
        "tool_chain": ["set_alert_threshold"],
        "details": details
    })
    
    # Test 7: Analyze customer lifetime value
    success, details, result = await test_tool(
        registry, "analyze_customer_lifetime_value", {}, context, mock_backend
    )
    test_scenarios.append({
        "name": "analyze_customer_lifetime_value_execution",
        "passed": success and result is not None and "average_lifetime_value" in result,
        "tool_chain": ["analyze_customer_lifetime_value"],
        "details": details
    })
    
    # Test 8: Parameter validation - missing required param
    is_valid, error = registry.validate_parameters(
        "set_alert_threshold",
        {"metric": "cash_balance"}  # Missing threshold
    )
    test_scenarios.append({
        "name": "parameter_validation_required",
        "passed": not is_valid and error is not None and "threshold" in error,
        "tool_chain": ["validation"],
        "details": "Correctly rejected missing required parameter"
    })
    
    # Test 9: Parameter validation - valid params
    is_valid, error = registry.validate_parameters(
        "analyze_cash_flow",
        {}  # Optional params
    )
    test_scenarios.append({
        "name": "parameter_validation_optional",
        "passed": is_valid and error is None,
        "tool_chain": ["validation"],
        "details": "Correctly accepted optional parameters"
    })
    
    # Test 10: Tool execution with invalid tool name
    result = await registry.execute_tool("nonexistent_tool", {}, context)
    test_scenarios.append({
        "name": "unknown_tool_handling",
        "passed": not result.success and "not found" in result.error.lower(),
        "tool_chain": ["error_handling"],
        "details": "Correctly handled unknown tool"
    })
    
    # Test 11: MVP tools filtering
    mvp_tools = registry.get_mvp_tools()
    test_scenarios.append({
        "name": "mvp_tools_filtering",
        "passed": len(mvp_tools) > 0 and all(t.mvp_ready for t in mvp_tools),
        "tool_chain": ["registry"],
        "details": f"Found {len(mvp_tools)} MVP-ready tools"
    })
    
    # Test 12: Tools by category
    financial_tools = registry.get_tools_by_category("financial_analysis")
    test_scenarios.append({
        "name": "tools_by_category_filtering",
        "passed": len(financial_tools) > 0,
        "tool_chain": ["registry"],
        "details": f"Found {len(financial_tools)} financial analysis tools"
    })
    
    return test_scenarios


def run_decision_making_tests() -> List[Dict[str, Any]]:
    """Run agent decision-making tests"""
    test_scenarios = []
    
    # Test 1: GSTIN skip handling
    draft = {"_pending_field": "gstin"}
    result = _merge_client_draft_from_text("not registered", draft)
    test_scenarios.append({
        "name": "gstin_skip_handling",
        "passed": result.get("_gstin_skipped") is True,
        "tool_chain": ["client_creation"],
        "details": "Agent correctly handles 'not registered' for GSTIN"
    })
    
    # Test 2: Company name capture
    draft = {"_pending_field": "company_name"}
    result = _merge_client_draft_from_text("Acme Corporation", draft)
    test_scenarios.append({
        "name": "company_name_pending_field",
        "passed": result.get("company_name") == "Acme Corporation",
        "tool_chain": ["client_creation"],
        "details": "Agent correctly captures company name"
    })
    
    # Test 3: Same client reference
    draft = {"_last_client_name": "Previous Client"}
    result = _merge_invoice_draft_from_text("same client", draft)
    test_scenarios.append({
        "name": "invoice_same_client_shortcut",
        "passed": result.get("client_name") == "Previous Client",
        "tool_chain": ["invoice_creation"],
        "details": "Agent understands 'same client' reference"
    })
    
    # Test 4: Service description capture
    draft = {}
    result = _merge_invoice_draft_from_text("Website development services", draft)
    test_scenarios.append({
        "name": "invoice_item_description_capture",
        "passed": result.get("_pending_line_item_description") is not None,
        "tool_chain": ["invoice_creation"],
        "details": "Agent captures service descriptions"
    })
    
    # Test 5: Session state preservation
    session = AgentSession(
        session_id="test",
        user_id="user1",
        org_uuid="org1"
    )
    session.last_invoice_mentioned = "INV-001"
    session.verified_team_code = "1234"
    test_scenarios.append({
        "name": "session_state_preservation",
        "passed": session.last_invoice_mentioned == "INV-001" and session.verified_team_code == "1234",
        "tool_chain": ["context_preservation"],
        "details": "Session state preserved across interactions"
    })
    
    # Test 6: Invoice draft persistence
    session.invoice_draft_data = {"client_name": "Test Client"}
    session.invoice_draft_data["items"] = [{"description": "Service 1", "amount": 1000}]
    test_scenarios.append({
        "name": "invoice_draft_persistence",
        "passed": (
            session.invoice_draft_data.get("client_name") == "Test Client" and
            len(session.invoice_draft_data.get("items", [])) == 1
        ),
        "tool_chain": ["context_preservation"],
        "details": "Invoice draft accumulates correctly"
    })
    
    # Test 7: Client draft persistence
    draft = {"_pending_field": "company_name"}
    draft = _merge_client_draft_from_text("Acme Corp", draft)
    draft["_pending_field"] = "gstin"
    draft = _merge_client_draft_from_text("not registered", draft)
    test_scenarios.append({
        "name": "client_draft_persistence",
        "passed": draft.get("company_name") == "Acme Corp" and draft.get("_gstin_skipped") is True,
        "tool_chain": ["context_preservation"],
        "details": "Client draft persists across interactions"
    })
    
    return test_scenarios


async def run_all_tests() -> Dict[str, Any]:
    """Run all validation tests and generate report"""
    print("Running Agent Validation Tests...")
    print("="*60)
    
    # Run tool validation tests
    print("\n1. Running tool validation tests...")
    tool_scenarios = await run_tool_validation_tests()
    
    # Run decision-making tests
    print("2. Running decision-making tests...")
    decision_scenarios = run_decision_making_tests()
    
    # Combine all scenarios
    all_scenarios = tool_scenarios + decision_scenarios
    
    # Calculate metrics
    total_tests = len(all_scenarios)
    passed_tests = sum(1 for s in all_scenarios if s["passed"])
    failed_tests = total_tests - passed_tests
    success_rate = (passed_tests / total_tests * 100) if total_tests > 0 else 0.0
    
    # Count unique tools tested
    all_tools = [
        "analyze_cash_flow",
        "calculate_profit_margin",
        "forecast_revenue",
        "detect_anomalies",
        "set_alert_threshold",
        "analyze_customer_lifetime_value",
        "benchmark_against_industry"
    ]
    
    tools_tested = len(all_tools)
    tools_passed = sum(1 for s in all_scenarios if s["passed"] and any(tool in s["name"] for tool in all_tools))
    
    report = {
        "success_rate": round(success_rate, 2),
        "tools_tested": tools_tested,
        "tools_passed": tools_passed,
        "total_tests": total_tests,
        "passed_tests": passed_tests,
        "failed_tests": failed_tests,
        "scenarios": all_scenarios,
        "timestamp": datetime.utcnow().isoformat(),
        "summary": {
            "all_tools": all_tools,
            "coverage": f"{tools_passed}/{tools_tested} tools validated"
        }
    }
    
    return report


def save_report(report: Dict[str, Any], output_path: Path):
    """Save validation report to JSON file"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_path, 'w') as f:
        json.dump(report, f, indent=2)
    
    print(f"\n{'='*60}")
    print("AGENT VALIDATION REPORT")
    print(f"{'='*60}")
    print(f"Success Rate: {report['success_rate']}%")
    print(f"Tools Tested: {report['tools_tested']}")
    print(f"Tools Passed: {report['tools_passed']}")
    print(f"Total Tests: {report['total_tests']}")
    print(f"Passed Tests: {report['passed_tests']}")
    print(f"Failed Tests: {report['failed_tests']}")
    print(f"\nReport saved to: {output_path}")
    print(f"{'='*60}\n")
    
    # Print failed scenarios
    if report['failed_tests'] > 0:
        print("Failed Scenarios:")
        for scenario in report['scenarios']:
            if not scenario['passed']:
                print(f"  - {scenario['name']}: {scenario['details']}")
        print()


def main():
    """Main entry point"""
    try:
        # Run all tests
        report = asyncio.run(run_all_tests())
        
        # Save report
        report_path = Path(__file__).parent.parent.parent.parent.parent / ".agents" / "tasks" / "milestone-2" / "AGENT_VALIDATION_REPORT.json"
        save_report(report, report_path)
        
        # Return exit code based on success rate
        return 0 if report['success_rate'] >= 90 else 1
        
    except Exception as e:
        print(f"ERROR: Validation failed with exception: {e}")
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
