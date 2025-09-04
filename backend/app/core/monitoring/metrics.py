from typing import Dict, Any, Optional, List
from datetime import datetime, timedelta, timezone
import asyncio
import time
from dataclasses import dataclass, field
from enum import Enum
import json
from collections import defaultdict, deque
import psutil
import threading

from app.core.logging import logger
from app.core.config import settings


class MetricType(str, Enum):
    """Types of metrics"""
    COUNTER = "counter"
    GAUGE = "gauge"
    HISTOGRAM = "histogram"
    SUMMARY = "summary"


@dataclass
class Metric:
    """Individual metric data point"""
    name: str
    type: MetricType
    value: float
    timestamp: datetime
    labels: Dict[str, str] = field(default_factory=dict)
    description: str = ""


@dataclass
class HistogramBucket:
    """Histogram bucket"""
    upper_bound: float
    count: int


@dataclass
class HistogramMetric:
    """Histogram metric with buckets"""
    name: str
    count: int
    sum: float
    buckets: List[HistogramBucket]
    timestamp: datetime
    labels: Dict[str, str] = field(default_factory=dict)


class MetricsCollector:
    """Advanced metrics collection system"""
    
    def __init__(self, max_history: int = 1000):
        self.max_history = max_history
        self.metrics: Dict[str, deque] = defaultdict(lambda: deque(maxlen=max_history))
        self.counters: Dict[str, float] = defaultdict(float)
        self.gauges: Dict[str, float] = defaultdict(float)
        self.histograms: Dict[str, Dict[str, Any]] = defaultdict(lambda: {
            "count": 0,
            "sum": 0.0,
            "buckets": [0.001, 0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.25, 0.5, 0.75, 1.0, 2.5, 5.0, 7.5, 10.0, float('inf')]
        })
        
        # System metrics
        self.system_metrics_enabled = True
        self.system_metrics_interval = 30  # seconds
        self.system_metrics_task: Optional[asyncio.Task] = None
        
        # Performance tracking
        self.request_metrics = {
            "total_requests": 0,
            "active_requests": 0,
            "response_times": deque(maxlen=1000),
            "error_count": 0,
            "status_codes": defaultdict(int)
        }
        
        # AI/LLM specific metrics
        self.ai_metrics = {
            "llm_requests": defaultdict(int),
            "embedding_requests": 0,
            "rag_queries": 0,
            "search_queries": 0,
            "token_usage": defaultdict(int),
            "provider_errors": defaultdict(int)
        }
        
        # Database metrics
        self.db_metrics = {
            "connection_pool_size": 0,
            "active_connections": 0,
            "query_count": 0,
            "query_times": deque(maxlen=1000),
            "slow_queries": 0
        }
        
        # Lock for thread safety
        self._lock = threading.Lock()
        
        # Start system metrics collection
        if self.system_metrics_enabled:
            self._start_system_metrics_collection()
    
    def increment_counter(self, name: str, value: float = 1.0, labels: Dict[str, str] = None):
        """Increment a counter metric"""
        with self._lock:
            key = self._create_key(name, labels or {})
            self.counters[key] += value
            
            metric = Metric(
                name=name,
                type=MetricType.COUNTER,
                value=self.counters[key],
                timestamp=datetime.now(timezone.utc),
                labels=labels or {},
                description=f"Counter metric: {name}"
            )
            
            self.metrics[key].append(metric)
    
    def set_gauge(self, name: str, value: float, labels: Dict[str, str] = None):
        """Set a gauge metric value"""
        with self._lock:
            key = self._create_key(name, labels or {})
            self.gauges[key] = value
            
            metric = Metric(
                name=name,
                type=MetricType.GAUGE,
                value=value,
                timestamp=datetime.now(timezone.utc),
                labels=labels or {},
                description=f"Gauge metric: {name}"
            )
            
            self.metrics[key].append(metric)
    
    def observe_histogram(self, name: str, value: float, labels: Dict[str, str] = None):
        """Add observation to histogram metric"""
        with self._lock:
            key = self._create_key(name, labels or {})
            hist = self.histograms[key]
            
            hist["count"] += 1
            hist["sum"] += value
            
            # Update buckets
            if "bucket_counts" not in hist:
                hist["bucket_counts"] = [0] * len(hist["buckets"])
            
            for i, bucket_bound in enumerate(hist["buckets"]):
                if value <= bucket_bound:
                    hist["bucket_counts"][i] += 1
            
            # Create histogram metric
            buckets = [
                HistogramBucket(upper_bound=bound, count=count)
                for bound, count in zip(hist["buckets"], hist["bucket_counts"])
            ]
            
            histogram_metric = HistogramMetric(
                name=name,
                count=hist["count"],
                sum=hist["sum"],
                buckets=buckets,
                timestamp=datetime.now(timezone.utc),
                labels=labels or {}
            )
            
            self.metrics[key].append(histogram_metric)
    
    def record_request(self, method: str, path: str, status_code: int, response_time: float):
        """Record HTTP request metrics"""
        labels = {"method": method, "path": path, "status_code": str(status_code)}
        
        # Increment request counter
        self.increment_counter("http_requests_total", 1.0, labels)
        
        # Record response time
        self.observe_histogram("http_request_duration_seconds", response_time, labels)
        
        # Update request metrics
        with self._lock:
            self.request_metrics["total_requests"] += 1
            self.request_metrics["response_times"].append(response_time)
            self.request_metrics["status_codes"][status_code] += 1
            
            if status_code >= 400:
                self.request_metrics["error_count"] += 1
    
    def record_ai_request(self, provider: str, model: str, tokens_used: int, success: bool = True):
        """Record AI/LLM request metrics"""
        labels = {"provider": provider, "model": model}
        
        # Increment AI request counter
        self.increment_counter("ai_requests_total", 1.0, labels)
        
        # Record token usage
        self.increment_counter("ai_tokens_used_total", tokens_used, labels)
        
        # Update AI metrics
        with self._lock:
            key = f"{provider}:{model}"
            self.ai_metrics["llm_requests"][key] += 1
            self.ai_metrics["token_usage"][key] += tokens_used
            
            if not success:
                self.ai_metrics["provider_errors"][provider] += 1
                self.increment_counter("ai_errors_total", 1.0, {"provider": provider})
    
    def record_search_query(self, query_type: str, response_time: float, results_count: int):
        """Record search query metrics"""
        labels = {"query_type": query_type}
        
        # Increment search counter
        self.increment_counter("search_queries_total", 1.0, labels)
        
        # Record response time
        self.observe_histogram("search_query_duration_seconds", response_time, labels)
        
        # Record results count
        self.observe_histogram("search_results_count", results_count, labels)
        
        # Update search metrics
        with self._lock:
            self.ai_metrics["search_queries"] += 1
    
    def record_database_query(self, operation: str, duration: float, success: bool = True):
        """Record database query metrics"""
        labels = {"operation": operation, "status": "success" if success else "error"}
        
        # Increment database query counter
        self.increment_counter("database_queries_total", 1.0, labels)
        
        # Record query duration
        self.observe_histogram("database_query_duration_seconds", duration, labels)
        
        # Update database metrics
        with self._lock:
            self.db_metrics["query_count"] += 1
            self.db_metrics["query_times"].append(duration)
            
            # Track slow queries (>1 second)
            if duration > 1.0:
                self.db_metrics["slow_queries"] += 1
    
    def get_metrics_summary(self) -> Dict[str, Any]:
        """Get comprehensive metrics summary"""
        with self._lock:
            current_time = datetime.now(timezone.utc)
            
            # Calculate request statistics
            response_times = list(self.request_metrics["response_times"])
            avg_response_time = sum(response_times) / len(response_times) if response_times else 0
            
            # Calculate database statistics  
            db_times = list(self.db_metrics["query_times"])
            avg_db_time = sum(db_times) / len(db_times) if db_times else 0
            
            # Get system metrics
            system_info = self._get_system_metrics()
            
            return {
                "timestamp": current_time.isoformat(),
                "uptime_seconds": (current_time - datetime.now(timezone.utc)).total_seconds(),
                "http": {
                    "total_requests": self.request_metrics["total_requests"],
                    "active_requests": self.request_metrics["active_requests"],
                    "error_count": self.request_metrics["error_count"],
                    "error_rate": self.request_metrics["error_count"] / max(1, self.request_metrics["total_requests"]),
                    "avg_response_time": avg_response_time,
                    "status_codes": dict(self.request_metrics["status_codes"])
                },
                "ai": {
                    "llm_requests": dict(self.ai_metrics["llm_requests"]),
                    "embedding_requests": self.ai_metrics["embedding_requests"],
                    "rag_queries": self.ai_metrics["rag_queries"],
                    "search_queries": self.ai_metrics["search_queries"],
                    "token_usage": dict(self.ai_metrics["token_usage"]),
                    "provider_errors": dict(self.ai_metrics["provider_errors"])
                },
                "database": {
                    "connection_pool_size": self.db_metrics["connection_pool_size"],
                    "active_connections": self.db_metrics["active_connections"],
                    "total_queries": self.db_metrics["query_count"],
                    "slow_queries": self.db_metrics["slow_queries"],
                    "avg_query_time": avg_db_time
                },
                "system": system_info,
                "counters": dict(self.counters),
                "gauges": dict(self.gauges)
            }
    
    def get_prometheus_metrics(self) -> str:
        """Export metrics in Prometheus format"""
        lines = []
        
        # Export counters
        for key, value in self.counters.items():
            name, labels = self._parse_key(key)
            labels_str = self._format_prometheus_labels(labels)
            lines.append(f'# TYPE {name} counter')
            lines.append(f'{name}{labels_str} {value}')
        
        # Export gauges
        for key, value in self.gauges.items():
            name, labels = self._parse_key(key)
            labels_str = self._format_prometheus_labels(labels)
            lines.append(f'# TYPE {name} gauge')
            lines.append(f'{name}{labels_str} {value}')
        
        # Export histograms
        for key, hist_data in self.histograms.items():
            name, labels = self._parse_key(key)
            labels_str = self._format_prometheus_labels(labels)
            
            lines.append(f'# TYPE {name} histogram')
            lines.append(f'{name}_count{labels_str} {hist_data["count"]}')
            lines.append(f'{name}_sum{labels_str} {hist_data["sum"]}')
            
            if "bucket_counts" in hist_data:
                for bound, count in zip(hist_data["buckets"], hist_data["bucket_counts"]):
                    bucket_labels = labels.copy()
                    bucket_labels["le"] = str(bound)
                    bucket_labels_str = self._format_prometheus_labels(bucket_labels)
                    lines.append(f'{name}_bucket{bucket_labels_str} {count}')
        
        return '\n'.join(lines)
    
    def _create_key(self, name: str, labels: Dict[str, str]) -> str:
        """Create unique key for metric with labels"""
        if not labels:
            return name
        
        label_items = sorted(labels.items())
        label_str = ",".join(f"{k}={v}" for k, v in label_items)
        return f"{name}#{label_str}"
    
    def _parse_key(self, key: str) -> tuple:
        """Parse key back to name and labels"""
        if "#" not in key:
            return key, {}
        
        name, label_str = key.split("#", 1)
        labels = {}
        
        if label_str:
            for item in label_str.split(","):
                if "=" in item:
                    k, v = item.split("=", 1)
                    labels[k] = v
        
        return name, labels
    
    def _format_prometheus_labels(self, labels: Dict[str, str]) -> str:
        """Format labels for Prometheus export"""
        if not labels:
            return ""
        
        label_items = [f'{k}="{v}"' for k, v in sorted(labels.items())]
        return "{" + ",".join(label_items) + "}"
    
    def _get_system_metrics(self) -> Dict[str, Any]:
        """Get current system metrics"""
        try:
            return {
                "cpu_percent": psutil.cpu_percent(),
                "memory_percent": psutil.virtual_memory().percent,
                "memory_used_mb": psutil.virtual_memory().used / (1024 * 1024),
                "disk_percent": psutil.disk_usage('/').percent,
                "load_average": psutil.getloadavg() if hasattr(psutil, 'getloadavg') else [0, 0, 0]
            }
        except Exception as e:
            logger.error(f"Failed to get system metrics: {e}")
            return {
                "cpu_percent": 0,
                "memory_percent": 0,
                "memory_used_mb": 0,
                "disk_percent": 0,
                "load_average": [0, 0, 0]
            }
    
    def _start_system_metrics_collection(self):
        """Start background system metrics collection"""
        async def collect_system_metrics():
            while True:
                try:
                    system_info = self._get_system_metrics()
                    
                    # Set gauge metrics
                    self.set_gauge("system_cpu_percent", system_info["cpu_percent"])
                    self.set_gauge("system_memory_percent", system_info["memory_percent"])
                    self.set_gauge("system_memory_used_mb", system_info["memory_used_mb"])
                    self.set_gauge("system_disk_percent", system_info["disk_percent"])
                    
                    if system_info["load_average"]:
                        self.set_gauge("system_load_1m", system_info["load_average"][0])
                        self.set_gauge("system_load_5m", system_info["load_average"][1])
                        self.set_gauge("system_load_15m", system_info["load_average"][2])
                    
                    await asyncio.sleep(self.system_metrics_interval)
                    
                except Exception as e:
                    logger.error(f"System metrics collection error: {e}")
                    await asyncio.sleep(60)  # Wait longer on error
        
        # Schedule the coroutine
        def schedule_collection():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            loop.run_until_complete(collect_system_metrics())
        
        import threading
        thread = threading.Thread(target=schedule_collection, daemon=True)
        thread.start()
    
    def cleanup(self):
        """Cleanup resources"""
        if self.system_metrics_task and not self.system_metrics_task.done():
            self.system_metrics_task.cancel()


# Global metrics collector instance
metrics_collector = MetricsCollector()


class MetricsMiddleware:
    """FastAPI middleware for automatic metrics collection"""
    
    def __init__(self, app, collector: MetricsCollector = None):
        self.app = app
        self.collector = collector or metrics_collector
    
    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        
        # Extract request info
        method = scope["method"]
        path = scope["path"]
        start_time = time.time()
        
        # Increment active requests
        self.collector.request_metrics["active_requests"] += 1
        
        status_code = 500  # Default to error
        
        async def send_wrapper(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            await send(message)
        
        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            # Record metrics
            response_time = time.time() - start_time
            self.collector.record_request(method, path, status_code, response_time)
            self.collector.request_metrics["active_requests"] -= 1