"""
Integration tests for performance benchmarking suite

Tests that all performance testing components are properly configured
and can execute successfully.
"""

import pytest
import sys
from pathlib import Path


def test_locustfile_imports():
    """Test that locustfile can be imported"""
    sys.path.insert(0, str(Path(__file__).parent))
    try:
        import locustfile
        assert hasattr(locustfile, 'MoneyOpsUser')
        assert hasattr(locustfile, 'HealthCheckUser')
    except ImportError as e:
        pytest.skip(f"Locust not installed: {e}")


def test_run_load_tests_imports():
    """Test that run_load_tests module imports correctly"""
    sys.path.insert(0, str(Path(__file__).parent))
    try:
        import run_load_tests
        assert hasattr(run_load_tests, 'LoadTestRunner')
    except ImportError as e:
        pytest.fail(f"Failed to import run_load_tests: {e}")


def test_consolidated_benchmarks_imports():
    """Test that consolidated_benchmarks imports correctly"""
    sys.path.insert(0, str(Path(__file__).parent))
    try:
        import consolidated_benchmarks
        assert hasattr(consolidated_benchmarks, 'ConsolidatedBenchmarks')
    except ImportError as e:
        pytest.fail(f"Failed to import consolidated_benchmarks: {e}")


def test_load_test_runner_initialization():
    """Test LoadTestRunner can be initialized"""
    sys.path.insert(0, str(Path(__file__).parent))
    try:
        from run_load_tests import LoadTestRunner
        runner = LoadTestRunner(
            host="http://localhost:8002",
            output_dir="./test_output",
            quick_mode=True
        )
        assert runner.host == "http://localhost:8002"
        assert runner.quick_mode is True
    except ImportError as e:
        pytest.skip(f"Dependencies not available: {e}")


def test_consolidated_benchmarks_initialization():
    """Test ConsolidatedBenchmarks can be initialized"""
    sys.path.insert(0, str(Path(__file__).parent))
    try:
        from consolidated_benchmarks import ConsolidatedBenchmarks
        runner = ConsolidatedBenchmarks(output_dir="./test_output")
        assert runner.output_dir.name == "test_output"
    except ImportError as e:
        pytest.skip(f"Dependencies not available: {e}")


@pytest.mark.integration
def test_metrics_parsing():
    """Test that metrics can be parsed correctly"""
    sys.path.insert(0, str(Path(__file__).parent))
    try:
        from run_load_tests import LoadTestRunner
        
        runner = LoadTestRunner(
            host="http://localhost:8002",
            output_dir="./test_output",
            quick_mode=True
        )
        
        # Test CSV parsing with mock data
        test_csv = "Type,Name,Request Count,Failure Count,Median,Average,Min,Max,Requests/s,Failures/s,50%,66%,75%,80%,90%,95%,98%,99%,99.9%,99.99%,100%\n"
        test_csv += "GET,/health,1000,10,100,120,50,500,50.5,0.5,100,120,150,180,250,350,450,500,500,500,500\n"
        test_csv += "Aggregated,N/A,1000,10,100,120,50,500,50.5,0.5,100,120,150,180,250,350,450,500,500,500,500\n"
        
        # Write test CSV
        test_file = Path("./test_output/test_stats.csv")
        test_file.parent.mkdir(parents=True, exist_ok=True)
        with open(test_file, 'w') as f:
            f.write(test_csv)
        
        metrics = runner._parse_locust_output("./test_output/test")
        
        assert metrics["throughput_rps"] > 0
        assert metrics["latency_p50_ms"] > 0
        assert "error_rate" in metrics
        
        # Cleanup
        test_file.unlink()
        
    except ImportError as e:
        pytest.skip(f"Dependencies not available: {e}")


def test_scenario_evaluation():
    """Test scenario pass/fail evaluation logic"""
    sys.path.insert(0, str(Path(__file__).parent))
    try:
        from run_load_tests import LoadTestRunner
        
        runner = LoadTestRunner(
            host="http://localhost:8002",
            output_dir="./test_output",
            quick_mode=True
        )
        
        # Test scenario 1 evaluation
        good_result = {
            "error_rate": 2.0,
            "latency_p95_ms": 1500,
            "throughput_rps": 75.0
        }
        assert runner._evaluate_scenario_1(good_result) is True
        
        bad_result = {
            "error_rate": 10.0,
            "latency_p95_ms": 5000,
            "throughput_rps": 10.0
        }
        assert runner._evaluate_scenario_1(bad_result) is False
        
    except ImportError as e:
        pytest.skip(f"Dependencies not available: {e}")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
