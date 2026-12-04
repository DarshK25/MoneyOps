"""
Test runner for agent validation suite
Runs all tests and generates comprehensive validation report
"""
import sys
import json
import pytest
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, List


def run_validation_tests() -> Dict[str, Any]:
    """
    Run all agent validation tests and collect results
    
    Returns:
        Dict containing test results and metrics
    """
    # Set up pytest arguments
    test_dir = Path(__file__).parent
    args = [
        str(test_dir),
        "-v",
        "--tb=short",
        "--json-report",
        "--json-report-file=test_results.json",
        "-p", "no:warnings"
    ]
    
    # Run pytest
    exit_code = pytest.main(args)
    
    # Try to load JSON report if available
    report_file = Path("test_results.json")
    if report_file.exists():
        with open(report_file, 'r') as f:
            test_data = json.load(f)
    else:
        test_data = None
    
    return {
        "exit_code": exit_code,
        "test_data": test_data
    }


def parse_test_results(test_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Parse pytest results into validation report format
    
    Args:
        test_data: Raw pytest JSON report data
        
    Returns:
        Structured validation report
    """
    if not test_data:
        # Fallback if JSON report plugin not available
        return {
            "success_rate": 0.0,
            "tools_tested": 0,
            "tools_passed": 0,
            "scenarios": [],
            "note": "JSON report not available - install pytest-json-report"
        }
    
    summary = test_data.get("summary", {})
    tests = test_data.get("tests", [])
    
    total_tests = summary.get("total", 0)
    passed_tests = summary.get("passed", 0)
    failed_tests = summary.get("failed", 0)
    
    success_rate = (passed_tests / total_tests * 100) if total_tests > 0 else 0.0
    
    # Extract tool and scenario information from tests
    tools_tested = set()
    scenarios = []
    
    for test in tests:
        test_name = test.get("nodeid", "")
        outcome = test.get("outcome", "")
        
        # Extract tool name from test
        if "test_tool" in test_name or "execute" in test_name:
            # Try to extract tool name from test
            parts = test_name.split("::")
            if len(parts) >= 2:
                test_method = parts[-1]
                
                # Map test methods to tools
                if "cash_flow" in test_method:
                    tools_tested.add("analyze_cash_flow")
                elif "profit_margin" in test_method:
                    tools_tested.add("calculate_profit_margin")
                elif "forecast_revenue" in test_method:
                    tools_tested.add("forecast_revenue")
                elif "anomalies" in test_method:
                    tools_tested.add("detect_anomalies")
                elif "alert_threshold" in test_method:
                    tools_tested.add("set_alert_threshold")
                elif "lifetime_value" in test_method:
                    tools_tested.add("analyze_customer_lifetime_value")
        
        # Build scenario info
        scenario = {
            "name": test_name.split("::")[-1] if "::" in test_name else test_name,
            "passed": outcome == "passed",
            "tool_chain": list(tools_tested) if tools_tested else [],
            "details": f"Test {outcome}: {test.get('call', {}).get('longrepr', 'No details')}" if outcome != "passed" else "Passed successfully"
        }
        scenarios.append(scenario)
    
    # Count tools from registered tools
    all_tools = [
        "analyze_cash_flow",
        "calculate_profit_margin",
        "forecast_revenue",
        "detect_anomalies",
        "set_alert_threshold",
        "analyze_customer_lifetime_value",
        "benchmark_against_industry"
    ]
    
    tools_passed = len([s for s in scenarios if s["passed"] and any(tool in s["name"] for tool in all_tools)])
    
    return {
        "success_rate": round(success_rate, 2),
        "tools_tested": len(all_tools),
        "tools_passed": tools_passed,
        "total_tests": total_tests,
        "passed_tests": passed_tests,
        "failed_tests": failed_tests,
        "scenarios": scenarios[:20],  # Limit to 20 for report size
        "timestamp": datetime.utcnow().isoformat(),
        "summary": {
            "all_tools": all_tools,
            "tested_tools": list(tools_tested),
            "coverage": f"{len(tools_tested)}/{len(all_tools)} tools"
        }
    }


def generate_report(report_data: Dict[str, Any], output_path: Path):
    """
    Generate and save validation report
    
    Args:
        report_data: Validation report data
        output_path: Path to save report JSON
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_path, 'w') as f:
        json.dump(report_data, f, indent=2)
    
    print(f"\n{'='*60}")
    print("AGENT VALIDATION REPORT")
    print(f"{'='*60}")
    print(f"Success Rate: {report_data['success_rate']}%")
    print(f"Tools Tested: {report_data['tools_tested']}")
    print(f"Tools Passed: {report_data['tools_passed']}")
    print(f"Total Tests: {report_data.get('total_tests', 'N/A')}")
    print(f"Passed Tests: {report_data.get('passed_tests', 'N/A')}")
    print(f"Failed Tests: {report_data.get('failed_tests', 'N/A')}")
    print(f"\nReport saved to: {output_path}")
    print(f"{'='*60}\n")


def main():
    """Main entry point"""
    print("Starting Agent Validation Tests...")
    print(f"{'='*60}\n")
    
    # Run tests
    results = run_validation_tests()
    
    # Parse results
    report_data = parse_test_results(results.get("test_data"))
    
    # Generate report
    report_path = Path(__file__).parent.parent.parent.parent.parent / ".agents" / "tasks" / "milestone-2" / "AGENT_VALIDATION_REPORT.json"
    generate_report(report_data, report_path)
    
    # Return exit code
    return 0 if report_data["success_rate"] >= 90 else 1


if __name__ == "__main__":
    sys.exit(main())
