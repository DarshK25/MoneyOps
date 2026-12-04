"""
Consolidated Performance Benchmarks

Consolidates existing performance benchmarks from:
- GAP-008: Semantic cache latency benchmarks
- GAP-010: RAG chunking performance benchmarks  
- GAP-011: Intelligence service benchmarks
- GAP-012: System-wide performance metrics

Provides unified interface for running all performance tests.
"""

import asyncio
import sys
import os
import json
import time
from pathlib import Path
from typing import Dict, Any, List
import statistics

# Add parent directories to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "ai-gateway"))

try:
    from app.cache.benchmark import cache_benchmark
    from app.rag.benchmark import run_benchmark as rag_benchmark
    from app.intelligence.benchmarks import benchmark_service
    BENCHMARKS_AVAILABLE = True
except ImportError as e:
    print(f"Warning: Could not import benchmark modules: {e}")
    BENCHMARKS_AVAILABLE = False


class ConsolidatedBenchmarks:
    """Runs all performance benchmarks and generates unified report"""
    
    def __init__(self, output_dir: str = "./benchmark_results"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.results: Dict[str, Any] = {}
    
    async def run_cache_benchmarks(self) -> Dict[str, Any]:
        """
        GAP-008: Semantic Cache Performance Benchmarks
        
        Measures:
        - Cache hit rate
        - Cold vs hot latency
        - Latency reduction percentage
        - Tokens saved
        - Cost savings
        """
        print("\n" + "="*70)
        print("GAP-008: Semantic Cache Benchmarks")
        print("="*70)
        
        if not BENCHMARKS_AVAILABLE:
            return {"error": "Benchmark modules not available", "status": "skipped"}
        
        try:
            report = await cache_benchmark.run_all(clear_first=True)
            
            summary = report.get("summary", {})
            
            result = {
                "benchmark_id": "GAP-008",
                "name": "Semantic Cache Performance",
                "status": "completed",
                "metrics": {
                    "cache_hit_rate_pct": summary.get("overall_hit_rate_pct", 0),
                    "avg_cold_latency_ms": summary.get("overall_avg_cold_latency_ms", 0),
                    "avg_hot_latency_ms": summary.get("overall_avg_hot_latency_ms", 0),
                    "latency_reduction_pct": summary.get("overall_latency_reduction_pct", 0),
                    "tokens_saved": summary.get("total_tokens_saved", 0),
                    "cost_saved_usd": summary.get("estimated_cost_saved_usd", 0)
                },
                "per_category": report.get("per_category", []),
                "passed": summary.get("overall_hit_rate_pct", 0) > 70  # 70% hit rate threshold
            }
            
            # Save detailed report
            with open(self.output_dir / "cache_benchmark_report.json", 'w') as f:
                json.dump(report, f, indent=2)
            
            print(f"Cache Hit Rate: {result['metrics']['cache_hit_rate_pct']}%")
            print(f"Latency Reduction: {result['metrics']['latency_reduction_pct']}%")
            print(f"Tokens Saved: {result['metrics']['tokens_saved']}")
            print(f"Status: {'PASSED ✓' if result['passed'] else 'FAILED ✗'}")
            
            return result
            
        except Exception as e:
            print(f"Cache benchmark failed: {e}")
            return {
                "benchmark_id": "GAP-008",
                "name": "Semantic Cache Performance",
                "status": "failed",
                "error": str(e),
                "passed": False
            }
    
    def run_rag_benchmarks(self) -> Dict[str, Any]:
        """
        GAP-010: RAG Chunking Performance Benchmarks
        
        Measures:
        - Documents per second
        - Chunks per second
        - Characters per second
        - Chunk size distribution
        - Fragmentation ratio
        """
        print("\n" + "="*70)
        print("GAP-010: RAG Chunking Benchmarks")
        print("="*70)
        
        if not BENCHMARKS_AVAILABLE:
            return {"error": "Benchmark modules not available", "status": "skipped"}
        
        try:
            report = rag_benchmark(num_docs=50)
            
            # Calculate aggregate metrics
            results = report.get("results", [])
            if results:
                avg_docs_per_s = statistics.mean([r["docs_per_s"] for r in results])
                avg_chunks_per_s = statistics.mean([r["chunks_per_s"] for r in results])
                avg_chars_per_s = statistics.mean([r["chars_per_s"] for r in results])
            else:
                avg_docs_per_s = avg_chunks_per_s = avg_chars_per_s = 0
            
            result = {
                "benchmark_id": "GAP-010",
                "name": "RAG Chunking Performance",
                "status": "completed",
                "metrics": {
                    "avg_docs_per_s": round(avg_docs_per_s, 1),
                    "avg_chunks_per_s": round(avg_chunks_per_s, 0),
                    "avg_chars_per_s": round(avg_chars_per_s, 0),
                    "total_docs": report.get("corpus", {}).get("docs", 0),
                    "total_chars": report.get("corpus", {}).get("total_chars", 0)
                },
                "per_strategy": results,
                "passed": avg_docs_per_s > 10  # 10+ docs/sec threshold
            }
            
            # Save detailed report
            with open(self.output_dir / "rag_benchmark_report.json", 'w') as f:
                json.dump(report, f, indent=2)
            
            print(f"Avg Docs/sec: {result['metrics']['avg_docs_per_s']}")
            print(f"Avg Chunks/sec: {result['metrics']['avg_chunks_per_s']}")
            print(f"Status: {'PASSED ✓' if result['passed'] else 'FAILED ✗'}")
            
            return result
            
        except Exception as e:
            print(f"RAG benchmark failed: {e}")
            return {
                "benchmark_id": "GAP-010",
                "name": "RAG Chunking Performance",
                "status": "failed",
                "error": str(e),
                "passed": False
            }
    
    def run_intelligence_benchmarks(self) -> Dict[str, Any]:
        """
        GAP-011: Intelligence Service Benchmarks
        
        Measures:
        - Benchmark comparison accuracy
        - Industry coverage
        - Response time
        """
        print("\n" + "="*70)
        print("GAP-011: Intelligence Service Benchmarks")
        print("="*70)
        
        if not BENCHMARKS_AVAILABLE:
            return {"error": "Benchmark modules not available", "status": "skipped"}
        
        try:
            start_time = time.time()
            
            # Test benchmark service with sample metrics
            test_metrics = {
                "cac": 1500,
                "ltv": 6000,
                "gross_margin": 0.60,
                "churn_rate": 0.08,
                "revenue_growth_rate": 0.20
            }
            
            # Test multiple industries
            industries = ["IT & Software", "SaaS", "E-commerce", "Manufacturing"]
            results_by_industry = []
            
            for industry in industries:
                position = benchmark_service.generate_competitive_position(test_metrics, industry)
                results_by_industry.append({
                    "industry": industry,
                    "position": position["position"],
                    "score": position["score"],
                    "above_benchmark": position["above_benchmark"],
                    "below_benchmark": position["below_benchmark"]
                })
            
            elapsed_ms = (time.time() - start_time) * 1000
            
            result = {
                "benchmark_id": "GAP-011",
                "name": "Intelligence Service Performance",
                "status": "completed",
                "metrics": {
                    "industries_tested": len(industries),
                    "avg_response_time_ms": round(elapsed_ms / len(industries), 2),
                    "total_response_time_ms": round(elapsed_ms, 2)
                },
                "results_by_industry": results_by_industry,
                "passed": elapsed_ms < 1000  # < 1 second for all industries
            }
            
            # Save detailed report
            with open(self.output_dir / "intelligence_benchmark_report.json", 'w') as f:
                json.dump(result, f, indent=2)
            
            print(f"Industries Tested: {result['metrics']['industries_tested']}")
            print(f"Avg Response Time: {result['metrics']['avg_response_time_ms']}ms")
            print(f"Status: {'PASSED ✓' if result['passed'] else 'FAILED ✗'}")
            
            return result
            
        except Exception as e:
            print(f"Intelligence benchmark failed: {e}")
            return {
                "benchmark_id": "GAP-011",
                "name": "Intelligence Service Performance",
                "status": "failed",
                "error": str(e),
                "passed": False
            }
    
    def run_system_resource_benchmarks(self) -> Dict[str, Any]:
        """
        GAP-012: System Resource Utilization Benchmarks
        
        Measures:
        - CPU usage
        - Memory usage
        - Disk I/O
        - Network I/O
        """
        print("\n" + "="*70)
        print("GAP-012: System Resource Benchmarks")
        print("="*70)
        
        try:
            import psutil
            
            # Collect system metrics
            cpu_percent = psutil.cpu_percent(interval=1)
            memory = psutil.virtual_memory()
            disk = psutil.disk_usage('/')
            net_io = psutil.net_io_counters()
            
            result = {
                "benchmark_id": "GAP-012",
                "name": "System Resource Utilization",
                "status": "completed",
                "metrics": {
                    "cpu_percent": cpu_percent,
                    "memory_percent": memory.percent,
                    "memory_available_mb": memory.available / (1024 * 1024),
                    "disk_percent": disk.percent,
                    "disk_free_gb": disk.free / (1024 ** 3),
                    "network_bytes_sent": net_io.bytes_sent,
                    "network_bytes_recv": net_io.bytes_recv
                },
                "passed": cpu_percent < 80 and memory.percent < 80  # Resource thresholds
            }
            
            # Save detailed report
            with open(self.output_dir / "system_benchmark_report.json", 'w') as f:
                json.dump(result, f, indent=2)
            
            print(f"CPU Usage: {result['metrics']['cpu_percent']}%")
            print(f"Memory Usage: {result['metrics']['memory_percent']}%")
            print(f"Status: {'PASSED ✓' if result['passed'] else 'FAILED ✗'}")
            
            return result
            
        except Exception as e:
            print(f"System benchmark failed: {e}")
            return {
                "benchmark_id": "GAP-012",
                "name": "System Resource Utilization",
                "status": "failed",
                "error": str(e),
                "passed": False
            }
    
    async def run_all_benchmarks(self) -> Dict[str, Any]:
        """Run all consolidated benchmarks"""
        print("\n" + "="*70)
        print("MoneyOps Consolidated Performance Benchmarks")
        print("="*70)
        
        benchmarks = []
        
        # GAP-008: Cache benchmarks
        cache_result = await self.run_cache_benchmarks()
        benchmarks.append(cache_result)
        
        # GAP-010: RAG benchmarks
        rag_result = self.run_rag_benchmarks()
        benchmarks.append(rag_result)
        
        # GAP-011: Intelligence benchmarks
        intel_result = self.run_intelligence_benchmarks()
        benchmarks.append(intel_result)
        
        # GAP-012: System benchmarks
        system_result = self.run_system_resource_benchmarks()
        benchmarks.append(system_result)
        
        # Overall report
        all_passed = all(b.get("passed", False) for b in benchmarks if b.get("status") != "skipped")
        
        report = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "benchmarks": benchmarks,
            "summary": {
                "total_benchmarks": len(benchmarks),
                "passed": sum(1 for b in benchmarks if b.get("passed", False)),
                "failed": sum(1 for b in benchmarks if not b.get("passed", False) and b.get("status") != "skipped"),
                "skipped": sum(1 for b in benchmarks if b.get("status") == "skipped"),
                "all_passed": all_passed
            }
        }
        
        # Save consolidated report
        with open(self.output_dir / "CONSOLIDATED_BENCHMARK_REPORT.json", 'w') as f:
            json.dump(report, f, indent=2)
        
        return report


async def main():
    """Main entry point"""
    import argparse
    
    parser = argparse.ArgumentParser(description="Run consolidated performance benchmarks")
    parser.add_argument("--output-dir", default="./benchmark_results",
                       help="Output directory for benchmark results")
    args = parser.parse_args()
    
    runner = ConsolidatedBenchmarks(output_dir=args.output_dir)
    report = await runner.run_all_benchmarks()
    
    # Print summary
    print("\n" + "="*70)
    print("CONSOLIDATED BENCHMARK SUMMARY")
    print("="*70)
    for benchmark in report["benchmarks"]:
        name = benchmark.get("name", "Unknown")
        status = benchmark.get("status", "unknown")
        passed = "PASSED ✓" if benchmark.get("passed", False) else "FAILED ✗"
        
        if status == "skipped":
            print(f"{name}: SKIPPED")
        else:
            print(f"{name}: {passed}")
    
    summary = report["summary"]
    print(f"\nTotal: {summary['total_benchmarks']}")
    print(f"Passed: {summary['passed']}")
    print(f"Failed: {summary['failed']}")
    print(f"Skipped: {summary['skipped']}")
    print(f"\nOverall: {'ALL PASSED ✓' if summary['all_passed'] else 'SOME FAILED ✗'}")
    print("="*70)
    
    return 0 if summary['all_passed'] else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
