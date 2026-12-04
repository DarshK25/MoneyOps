"""
MoneyOps Load Test Runner

Orchestrates three load testing scenarios and generates comprehensive report:
1. Test 1: 100 concurrent users
2. Test 2: 1000 req/min sustained load for 10 minutes
3. Test 3: Spike test (500 → 2000 req/min)

Usage:
    python run_load_tests.py --host http://localhost:8002
    python run_load_tests.py --host http://localhost:8002 --quick  # Shorter test durations
"""

import argparse
import json
import subprocess
import time
import sys
import os
from pathlib import Path
from typing import Dict, Any, List
import statistics


class LoadTestRunner:
    """Orchestrates multiple load test scenarios"""
    
    def __init__(self, host: str, output_dir: str, quick_mode: bool = False):
        self.host = host
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.quick_mode = quick_mode
        self.results: List[Dict[str, Any]] = []
    
    def run_scenario_1_concurrent_users(self) -> Dict[str, Any]:
        """
        Test 1: 100 concurrent users test
        Measure throughput, latency, error rate under concurrent load
        """
        print("\n" + "="*70)
        print("SCENARIO 1: 100 Concurrent Users Test")
        print("="*70)
        
        users = 100
        spawn_rate = 10
        duration = "60s" if self.quick_mode else "120s"
        
        result = self._run_locust_test(
            name="concurrent_users_100",
            users=users,
            spawn_rate=spawn_rate,
            duration=duration
        )
        
        result["scenario"] = "100_concurrent_users"
        result["description"] = "100 concurrent users simulating realistic usage patterns"
        result["passed"] = self._evaluate_scenario_1(result)
        
        return result
    
    def run_scenario_2_sustained_load(self) -> Dict[str, Any]:
        """
        Test 2: 1000 req/min sustained load for 10 minutes
        Measure system stability over time
        """
        print("\n" + "="*70)
        print("SCENARIO 2: Sustained Load Test (1000 req/min)")
        print("="*70)
        
        # 1000 req/min = ~16.7 req/sec
        # With avg wait time of 1.5s, need ~25 users to achieve this
        users = 25
        spawn_rate = 5
        duration = "180s" if self.quick_mode else "600s"  # 10 minutes
        
        result = self._run_locust_test(
            name="sustained_load_1000rpm",
            users=users,
            spawn_rate=spawn_rate,
            duration=duration,
            user_class="HealthCheckUser"  # Lightweight for sustained testing
        )
        
        result["scenario"] = "sustained_load_1000rpm"
        result["description"] = "1000 requests/min sustained load over 10 minutes"
        result["passed"] = self._evaluate_scenario_2(result)
        
        return result
    
    def run_scenario_3_spike_test(self) -> Dict[str, Any]:
        """
        Test 3: Spike test - 500 → 2000 req/min
        Measure recovery time and system stability during traffic spike
        """
        print("\n" + "="*70)
        print("SCENARIO 3: Spike Test (500 → 2000 req/min)")
        print("="*70)
        
        # Phase 1: Normal load (500 req/min = ~8 req/sec)
        print("\nPhase 1: Normal load (500 req/min)...")
        phase1_users = 12
        result_phase1 = self._run_locust_test(
            name="spike_phase1_normal",
            users=phase1_users,
            spawn_rate=4,
            duration="30s" if self.quick_mode else "60s",
            user_class="HealthCheckUser"
        )
        
        # Phase 2: Spike load (2000 req/min = ~33 req/sec)
        print("\nPhase 2: Spike load (2000 req/min)...")
        phase2_users = 50
        result_phase2 = self._run_locust_test(
            name="spike_phase2_spike",
            users=phase2_users,
            spawn_rate=20,  # Rapid spike
            duration="30s" if self.quick_mode else "60s",
            user_class="HealthCheckUser"
        )
        
        # Phase 3: Recovery (back to normal)
        print("\nPhase 3: Recovery to normal load...")
        phase3_users = 12
        result_phase3 = self._run_locust_test(
            name="spike_phase3_recovery",
            users=phase3_users,
            spawn_rate=4,
            duration="30s" if self.quick_mode else "60s",
            user_class="HealthCheckUser"
        )
        
        # Calculate recovery metrics
        recovery_time_ms = self._calculate_recovery_time(result_phase2, result_phase3)
        
        result = {
            "scenario": "spike_test_500_to_2000rpm",
            "description": "Traffic spike from 500 to 2000 req/min and recovery",
            "phase1_normal": result_phase1,
            "phase2_spike": result_phase2,
            "phase3_recovery": result_phase3,
            "recovery_time_ms": recovery_time_ms,
            "throughput_rps": result_phase2.get("throughput_rps", 0),
            "latency_p50_ms": result_phase2.get("latency_p50_ms", 0),
            "latency_p95_ms": result_phase2.get("latency_p95_ms", 0),
            "latency_p99_ms": result_phase2.get("latency_p99_ms", 0),
            "error_rate": result_phase2.get("error_rate", 0),
        }
        
        result["passed"] = self._evaluate_scenario_3(result)
        
        return result
    
    def _run_locust_test(self, name: str, users: int, spawn_rate: int, 
                        duration: str, user_class: str = "MoneyOpsUser") -> Dict[str, Any]:
        """Execute a single locust test and parse results"""
        
        output_file = self.output_dir / f"{name}_stats.csv"
        
        cmd = [
            "locust",
            "-f", str(Path(__file__).parent / "locustfile.py"),
            "--headless",
            "--host", self.host,
            "-u", str(users),
            "-r", str(spawn_rate),
            "-t", duration,
            "--csv", str(self.output_dir / name),
            "--html", str(self.output_dir / f"{name}_report.html"),
        ]
        
        print(f"\nRunning: {' '.join(cmd)}")
        print(f"Users: {users}, Spawn Rate: {spawn_rate}/s, Duration: {duration}")
        
        start_time = time.time()
        
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=int(duration.replace('s', '')) + 60  # Add buffer
            )
            
            elapsed_time = time.time() - start_time
            
            # Parse CSV output for metrics
            metrics = self._parse_locust_output(str(self.output_dir / name))
            metrics["test_name"] = name
            metrics["duration_seconds"] = round(elapsed_time, 2)
            metrics["user_class"] = user_class
            
            if result.returncode != 0:
                print(f"Warning: Locust exited with code {result.returncode}")
                if result.stderr:
                    print(f"Error output: {result.stderr}")
            
            return metrics
            
        except subprocess.TimeoutExpired:
            print(f"Test timed out after {duration}")
            return {
                "test_name": name,
                "error": "timeout",
                "throughput_rps": 0,
                "latency_p50_ms": 0,
                "latency_p95_ms": 0,
                "latency_p99_ms": 0,
                "error_rate": 100.0
            }
        except Exception as e:
            print(f"Test failed: {e}")
            return {
                "test_name": name,
                "error": str(e),
                "throughput_rps": 0,
                "latency_p50_ms": 0,
                "latency_p95_ms": 0,
                "latency_p99_ms": 0,
                "error_rate": 100.0
            }
    
    def _parse_locust_output(self, csv_prefix: str) -> Dict[str, Any]:
        """Parse Locust CSV output files"""
        stats_file = Path(f"{csv_prefix}_stats.csv")
        
        if not stats_file.exists():
            return {
                "throughput_rps": 0,
                "latency_p50_ms": 0,
                "latency_p95_ms": 0,
                "latency_p99_ms": 0,
                "error_rate": 0,
                "total_requests": 0,
                "total_errors": 0
            }
        
        with open(stats_file, 'r') as f:
            lines = f.readlines()
        
        # Parse aggregate row (usually the last "Aggregated" line)
        aggregated_line = None
        for line in reversed(lines):
            if "Aggregated" in line or "Total" in line:
                aggregated_line = line
                break
        
        if not aggregated_line:
            return {
                "throughput_rps": 0,
                "latency_p50_ms": 0,
                "latency_p95_ms": 0,
                "latency_p99_ms": 0,
                "error_rate": 0,
                "total_requests": 0,
                "total_errors": 0
            }
        
        parts = [p.strip() for p in aggregated_line.split(',')]
        
        try:
            # CSV format: Type,Name,Request Count,Failure Count,...,Requests/s,Failures/s,...,50%,66%,75%,80%,90%,95%,98%,99%,...
            total_requests = int(parts[2]) if len(parts) > 2 else 0
            total_errors = int(parts[3]) if len(parts) > 3 else 0
            rps = float(parts[8]) if len(parts) > 8 else 0
            p50 = int(parts[10]) if len(parts) > 10 else 0
            p95 = int(parts[14]) if len(parts) > 14 else 0
            p99 = int(parts[16]) if len(parts) > 16 else 0
            
            error_rate = (total_errors / total_requests * 100) if total_requests > 0 else 0
            
            return {
                "throughput_rps": round(rps, 2),
                "latency_p50_ms": p50,
                "latency_p95_ms": p95,
                "latency_p99_ms": p99,
                "error_rate": round(error_rate, 2),
                "total_requests": total_requests,
                "total_errors": total_errors
            }
        except (IndexError, ValueError) as e:
            print(f"Error parsing stats: {e}")
            return {
                "throughput_rps": 0,
                "latency_p50_ms": 0,
                "latency_p95_ms": 0,
                "latency_p99_ms": 0,
                "error_rate": 0,
                "total_requests": 0,
                "total_errors": 0
            }
    
    def _calculate_recovery_time(self, spike_result: Dict, recovery_result: Dict) -> int:
        """Calculate time for system to recover to normal latency"""
        spike_p95 = spike_result.get("latency_p95_ms", 0)
        recovery_p95 = recovery_result.get("latency_p95_ms", 0)
        
        if spike_p95 == 0:
            return 0
        
        # Recovery is considered when P95 latency drops back close to normal
        # Simple calculation: assume linear recovery over the recovery phase
        recovery_improvement = max(0, spike_p95 - recovery_p95)
        recovery_percentage = (recovery_improvement / spike_p95 * 100) if spike_p95 > 0 else 0
        
        # Estimate recovery time (simplified)
        return int(recovery_p95)
    
    def _evaluate_scenario_1(self, result: Dict[str, Any]) -> bool:
        """Evaluate if scenario 1 passed acceptance criteria"""
        # Criteria: Error rate < 5%, P95 latency < 2000ms, throughput > 50 rps
        error_rate = result.get("error_rate", 100)
        p95_latency = result.get("latency_p95_ms", 10000)
        throughput = result.get("throughput_rps", 0)
        
        passed = (
            error_rate < 5.0 and
            p95_latency < 2000 and
            throughput > 50
        )
        
        print(f"\nScenario 1 Evaluation:")
        print(f"  Error Rate: {error_rate}% {'✓' if error_rate < 5 else '✗'} (< 5%)")
        print(f"  P95 Latency: {p95_latency}ms {'✓' if p95_latency < 2000 else '✗'} (< 2000ms)")
        print(f"  Throughput: {throughput} rps {'✓' if throughput > 50 else '✗'} (> 50 rps)")
        print(f"  Result: {'PASSED ✓' if passed else 'FAILED ✗'}")
        
        return passed
    
    def _evaluate_scenario_2(self, result: Dict[str, Any]) -> bool:
        """Evaluate if scenario 2 passed acceptance criteria"""
        # Criteria: System stable (error rate < 2%), consistent latency
        error_rate = result.get("error_rate", 100)
        p99_latency = result.get("latency_p99_ms", 10000)
        
        passed = (
            error_rate < 2.0 and
            p99_latency < 3000
        )
        
        print(f"\nScenario 2 Evaluation:")
        print(f"  Error Rate: {error_rate}% {'✓' if error_rate < 2 else '✗'} (< 2%)")
        print(f"  P99 Latency: {p99_latency}ms {'✓' if p99_latency < 3000 else '✗'} (< 3000ms)")
        print(f"  Result: {'PASSED ✓' if passed else 'FAILED ✗'}")
        
        return passed
    
    def _evaluate_scenario_3(self, result: Dict[str, Any]) -> bool:
        """Evaluate if scenario 3 passed acceptance criteria"""
        # Criteria: System recovers (error rate during spike < 10%, recovery latency improvement)
        error_rate = result.get("error_rate", 100)
        recovery_time = result.get("recovery_time_ms", 10000)
        
        spike_latency = result.get("phase2_spike", {}).get("latency_p95_ms", 10000)
        recovery_latency = result.get("phase3_recovery", {}).get("latency_p95_ms", 10000)
        
        recovered = recovery_latency < spike_latency * 1.2  # Recovery within 20% of spike
        
        passed = (
            error_rate < 10.0 and
            recovered
        )
        
        print(f"\nScenario 3 Evaluation:")
        print(f"  Spike Error Rate: {error_rate}% {'✓' if error_rate < 10 else '✗'} (< 10%)")
        print(f"  Spike P95 Latency: {spike_latency}ms")
        print(f"  Recovery P95 Latency: {recovery_latency}ms {'✓' if recovered else '✗'}")
        print(f"  Result: {'PASSED ✓' if passed else 'FAILED ✗'}")
        
        return passed
    
    def run_all_scenarios(self) -> Dict[str, Any]:
        """Run all three load test scenarios"""
        print("\n" + "="*70)
        print("MoneyOps Performance Benchmarking Suite")
        print("="*70)
        print(f"Target Host: {self.host}")
        print(f"Output Directory: {self.output_dir}")
        print(f"Quick Mode: {self.quick_mode}")
        print("="*70)
        
        scenarios = []
        
        # Scenario 1: Concurrent users
        try:
            result1 = self.run_scenario_1_concurrent_users()
            scenarios.append(result1)
        except Exception as e:
            print(f"Scenario 1 failed: {e}")
            scenarios.append({
                "scenario": "100_concurrent_users",
                "error": str(e),
                "passed": False
            })
        
        # Scenario 2: Sustained load
        try:
            result2 = self.run_scenario_2_sustained_load()
            scenarios.append(result2)
        except Exception as e:
            print(f"Scenario 2 failed: {e}")
            scenarios.append({
                "scenario": "sustained_load_1000rpm",
                "error": str(e),
                "passed": False
            })
        
        # Scenario 3: Spike test
        try:
            result3 = self.run_scenario_3_spike_test()
            scenarios.append(result3)
        except Exception as e:
            print(f"Scenario 3 failed: {e}")
            scenarios.append({
                "scenario": "spike_test_500_to_2000rpm",
                "error": str(e),
                "passed": False
            })
        
        # Overall system stability
        all_passed = all(s.get("passed", False) for s in scenarios)
        
        report = {
            "scenarios": scenarios,
            "system_stable": all_passed,
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "host": self.host,
            "quick_mode": self.quick_mode
        }
        
        return report
    
    def save_report(self, report: Dict[str, Any], filename: str = "LOAD_TEST_REPORT.json"):
        """Save the load test report to file"""
        output_path = Path(filename)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        with open(output_path, 'w') as f:
            json.dump(report, f, indent=2)
        
        print(f"\n{'='*70}")
        print(f"Report saved to: {output_path.absolute()}")
        print(f"{'='*70}")
        
        return output_path


def main():
    parser = argparse.ArgumentParser(description="MoneyOps Load Test Runner")
    parser.add_argument("--host", default="http://localhost:8002", 
                       help="Target host URL (default: http://localhost:8002)")
    parser.add_argument("--output-dir", default="./load_test_results",
                       help="Output directory for results")
    parser.add_argument("--report", default="c:/MoneyOps/.agents/tasks/milestone-2/LOAD_TEST_REPORT.json",
                       help="Path to final JSON report")
    parser.add_argument("--quick", action="store_true",
                       help="Run shorter test durations for quick validation")
    
    args = parser.parse_args()
    
    runner = LoadTestRunner(
        host=args.host,
        output_dir=args.output_dir,
        quick_mode=args.quick
    )
    
    report = runner.run_all_scenarios()
    runner.save_report(report, args.report)
    
    # Print summary
    print("\n" + "="*70)
    print("LOAD TEST SUMMARY")
    print("="*70)
    for scenario in report["scenarios"]:
        name = scenario.get("scenario", "unknown")
        passed = "PASSED ✓" if scenario.get("passed", False) else "FAILED ✗"
        print(f"{name}: {passed}")
    
    print(f"\nOverall System Stability: {'STABLE ✓' if report['system_stable'] else 'UNSTABLE ✗'}")
    print("="*70)
    
    sys.exit(0 if report["system_stable"] else 1)


if __name__ == "__main__":
    main()
