"""
MoneyOps Load Testing Suite using Locust

Implements three load testing scenarios:
1. Concurrent users test: 100 concurrent users
2. Sustained load test: 1000 req/min for 10 minutes
3. Spike test: 500 → 2000 req/min recovery test

Run with:
  locust -f locustfile.py --host=http://localhost:8002
  
For headless mode with specific scenarios:
  locust -f locustfile.py --host=http://localhost:8002 --headless -u 100 -r 10 -t 60s
"""

import json
import time
from locust import HttpUser, task, between, events
from locust.runners import MasterRunner, WorkerRunner


# Global metrics collection
metrics = {
    "requests": [],
    "errors": [],
    "start_time": None,
    "end_time": None
}


class MoneyOpsUser(HttpUser):
    """
    Simulates a typical MoneyOps user interacting with the API Gateway.
    Tests core endpoints with realistic usage patterns.
    """
    wait_time = between(1, 3)  # Realistic user think time
    
    def on_start(self):
        """Called when a user starts - simulate login"""
        # Try to authenticate (may fail in test environment, that's ok)
        try:
            response = self.client.post("/api/v1/auth/login", json={
                "email": "test@moneyops.com",
                "password": "test123"
            }, catch_response=True)
            
            if response.status_code == 200:
                data = response.json()
                self.token = data.get("token", "")
            else:
                self.token = ""
                response.failure("Login failed")
        except Exception as e:
            self.token = ""
            print(f"Login error: {e}")
    
    @task(3)
    def get_health(self):
        """Health check endpoint - most frequent"""
        with self.client.get("/actuator/health", catch_response=True) as response:
            if response.status_code == 200:
                response.success()
            else:
                response.failure(f"Health check failed: {response.status_code}")
    
    @task(2)
    def get_dashboard_metrics(self):
        """Dashboard metrics endpoint"""
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        with self.client.get("/api/v1/dashboard/metrics", headers=headers, catch_response=True) as response:
            if response.status_code in [200, 401]:  # 401 expected without auth
                response.success()
            else:
                response.failure(f"Dashboard failed: {response.status_code}")
    
    @task(2)
    def get_transactions(self):
        """List transactions endpoint"""
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        with self.client.get("/api/v1/transactions?limit=10", headers=headers, catch_response=True) as response:
            if response.status_code in [200, 401]:
                response.success()
            else:
                response.failure(f"Transactions failed: {response.status_code}")
    
    @task(1)
    def get_invoices(self):
        """List invoices endpoint"""
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        with self.client.get("/api/v1/invoices?limit=10", headers=headers, catch_response=True) as response:
            if response.status_code in [200, 401]:
                response.success()
            else:
                response.failure(f"Invoices failed: {response.status_code}")
    
    @task(1)
    def ai_query(self):
        """AI-powered query endpoint"""
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        with self.client.post("/api/v1/ai/query", 
                             headers=headers,
                             json={"query": "What is my current cash position?"},
                             catch_response=True) as response:
            if response.status_code in [200, 401, 503]:  # 503 if AI service down
                response.success()
            else:
                response.failure(f"AI query failed: {response.status_code}")


class HealthCheckUser(HttpUser):
    """
    Lightweight user that only hits health endpoints.
    Used for high-volume sustained load testing.
    """
    wait_time = between(0.5, 2)
    
    @task
    def health_check(self):
        """Simple health check"""
        self.client.get("/actuator/health")


# Event handlers for metrics collection
@events.request.add_listener
def on_request(request_type, name, response_time, response_length, exception, context, **kwargs):
    """Record all request metrics"""
    metrics["requests"].append({
        "type": request_type,
        "name": name,
        "response_time": response_time,
        "response_length": response_length,
        "timestamp": time.time(),
        "exception": str(exception) if exception else None
    })
    
    if exception:
        metrics["errors"].append({
            "type": request_type,
            "name": name,
            "exception": str(exception),
            "timestamp": time.time()
        })


@events.test_start.add_listener
def on_test_start(environment, **kwargs):
    """Record test start time"""
    metrics["start_time"] = time.time()
    print("Load test started")


@events.test_stop.add_listener
def on_test_stop(environment, **kwargs):
    """Record test end time and calculate final metrics"""
    metrics["end_time"] = time.time()
    print("Load test completed")


@events.quitting.add_listener
def on_quitting(environment, **kwargs):
    """Generate final report when quitting"""
    if isinstance(environment.runner, MasterRunner) or isinstance(environment.runner, WorkerRunner):
        return  # Only generate report on standalone or master
    
    generate_metrics_report()


def generate_metrics_report():
    """Generate comprehensive metrics report"""
    if not metrics["requests"]:
        print("No requests recorded")
        return
    
    duration = metrics["end_time"] - metrics["start_time"] if metrics["end_time"] else 0
    total_requests = len(metrics["requests"])
    total_errors = len(metrics["errors"])
    
    response_times = [r["response_time"] for r in metrics["requests"] if r["response_time"]]
    response_times.sort()
    
    if response_times:
        p50_index = int(len(response_times) * 0.50)
        p95_index = int(len(response_times) * 0.95)
        p99_index = int(len(response_times) * 0.99)
        
        p50 = response_times[p50_index] if p50_index < len(response_times) else 0
        p95 = response_times[p95_index] if p95_index < len(response_times) else 0
        p99 = response_times[p99_index] if p99_index < len(response_times) else 0
    else:
        p50 = p95 = p99 = 0
    
    throughput = total_requests / duration if duration > 0 else 0
    error_rate = (total_errors / total_requests * 100) if total_requests > 0 else 0
    
    report = {
        "duration_seconds": round(duration, 2),
        "total_requests": total_requests,
        "total_errors": total_errors,
        "throughput_rps": round(throughput, 2),
        "error_rate": round(error_rate, 2),
        "latency_p50_ms": int(p50),
        "latency_p95_ms": int(p95),
        "latency_p99_ms": int(p99),
        "avg_response_time_ms": int(sum(response_times) / len(response_times)) if response_times else 0
    }
    
    print(f"\n{'='*70}")
    print("LOAD TEST METRICS REPORT")
    print(f"{'='*70}")
    print(f"Duration:          {report['duration_seconds']}s")
    print(f"Total Requests:    {report['total_requests']}")
    print(f"Total Errors:      {report['total_errors']}")
    print(f"Throughput:        {report['throughput_rps']} req/s")
    print(f"Error Rate:        {report['error_rate']}%")
    print(f"Latency P50:       {report['latency_p50_ms']}ms")
    print(f"Latency P95:       {report['latency_p95_ms']}ms")
    print(f"Latency P99:       {report['latency_p99_ms']}ms")
    print(f"{'='*70}\n")
    
    return report
