"""
Simple validation script for performance benchmarking suite

Validates that all components are present and functional.
"""

import sys
from pathlib import Path


def validate_files_exist():
    """Check that all required files exist"""
    required_files = [
        "__init__.py",
        "locustfile.py",
        "run_load_tests.py",
        "run_mock_load_tests.py",
        "consolidated_benchmarks.py",
        "requirements.txt",
        "README.md",
        "test_performance_suite.py",
    ]
    
    missing = []
    for filename in required_files:
        filepath = Path(__file__).parent / filename
        if not filepath.exists():
            missing.append(filename)
    
    if missing:
        print(f"❌ Missing files: {', '.join(missing)}")
        return False
    
    print("✓ All required files present")
    return True


def validate_imports():
    """Check that modules can be imported"""
    sys.path.insert(0, str(Path(__file__).parent))
    
    try:
        import locustfile
        print("✓ locustfile imports successfully")
    except Exception as e:
        print(f"⚠ locustfile import warning: {e}")
    
    try:
        import run_load_tests
        print("✓ run_load_tests imports successfully")
    except Exception as e:
        print(f"❌ run_load_tests import failed: {e}")
        return False
    
    try:
        import run_mock_load_tests
        print("✓ run_mock_load_tests imports successfully")
    except Exception as e:
        print(f"❌ run_mock_load_tests import failed: {e}")
        return False
    
    try:
        import consolidated_benchmarks
        print("✓ consolidated_benchmarks imports successfully")
    except Exception as e:
        print(f"⚠ consolidated_benchmarks import warning: {e}")
    
    return True


def validate_report_format():
    """Validate that the generated report has correct format"""
    import json
    
    report_path = Path("c:/MoneyOps/.agents/tasks/milestone-2/LOAD_TEST_REPORT.json")
    
    if not report_path.exists():
        print(f"❌ Report not found at {report_path}")
        return False
    
    try:
        with open(report_path, 'r') as f:
            report = json.load(f)
        
        # Validate structure
        required_keys = ["scenarios", "system_stable"]
        for key in required_keys:
            if key not in report:
                print(f"❌ Missing key '{key}' in report")
                return False
        
        # Validate scenarios
        if not isinstance(report["scenarios"], list):
            print("❌ 'scenarios' must be a list")
            return False
        
        for scenario in report["scenarios"]:
            required_scenario_keys = [
                "name", "throughput_rps", "latency_p50_ms",
                "latency_p95_ms", "latency_p99_ms", "error_rate", "passed"
            ]
            for key in required_scenario_keys:
                if key not in scenario:
                    print(f"❌ Missing key '{key}' in scenario {scenario.get('name', 'unknown')}")
                    return False
        
        print(f"✓ Report format is valid")
        print(f"  - {len(report['scenarios'])} scenarios")
        print(f"  - System stable: {report['system_stable']}")
        
        return True
        
    except Exception as e:
        print(f"❌ Report validation failed: {e}")
        return False


def main():
    """Run all validations"""
    print("="*70)
    print("Performance Benchmarking Suite Validation")
    print("="*70)
    
    all_passed = True
    
    print("\n1. Validating file structure...")
    if not validate_files_exist():
        all_passed = False
    
    print("\n2. Validating imports...")
    if not validate_imports():
        all_passed = False
    
    print("\n3. Validating report format...")
    if not validate_report_format():
        all_passed = False
    
    print("\n" + "="*70)
    if all_passed:
        print("✓ All validations passed")
        print("="*70)
        return 0
    else:
        print("❌ Some validations failed")
        print("="*70)
        return 1


if __name__ == "__main__":
    sys.exit(main())
