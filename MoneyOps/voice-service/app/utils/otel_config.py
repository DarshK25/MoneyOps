"""
OpenTelemetry Configuration for Voice Service
"""
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.semconv.resource import ResourceAttributes
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.aiohttp_client import AioHttpClientInstrumentor
from opentelemetry.propagate import set_global_textmap
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from opentelemetry.sdk.trace.sampling import TraceIdRatioBased

import os
from app.config import settings
from app.utils.logger import get_logger

logger = get_logger(__name__)


def setup_opentelemetry():
    """
    Initialize OpenTelemetry tracing for the Voice Service
    """
    # Get configuration from environment
    service_name = os.getenv("OTEL_SERVICE_NAME", "moneyops-voice-service")
    otlp_endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318/v1/traces")
    sampling_rate = float(os.getenv("OTEL_SAMPLING_PROBABILITY", "1.0"))
    
    # Create resource with service metadata
    resource = Resource(attributes={
        ResourceAttributes.SERVICE_NAME: service_name,
        ResourceAttributes.SERVICE_VERSION: "0.1.0",
        ResourceAttributes.DEPLOYMENT_ENVIRONMENT: settings.ENVIRONMENT,
    })
    
    # Configure tracer provider with sampling
    sampler = TraceIdRatioBased(sampling_rate)
    tracer_provider = TracerProvider(resource=resource, sampler=sampler)
    
    # Configure OTLP exporter
    otlp_exporter = OTLPSpanExporter(endpoint=otlp_endpoint)
    span_processor = BatchSpanProcessor(otlp_exporter)
    tracer_provider.add_span_processor(span_processor)
    
    # Set as global tracer provider
    trace.set_tracer_provider(tracer_provider)
    
    # Configure W3C Trace Context propagation
    set_global_textmap(TraceContextTextMapPropagator())
    
    # Instrument HTTP client
    try:
        HTTPXClientInstrumentor().instrument()
    except Exception as e:
        logger.warning("httpx_instrumentation_failed", error=str(e))
    
    # Instrument aiohttp client
    try:
        AioHttpClientInstrumentor().instrument()
    except Exception as e:
        logger.warning("aiohttp_instrumentation_failed", error=str(e))
    
    logger.info(
        "opentelemetry_initialized",
        service_name=service_name,
        otlp_endpoint=otlp_endpoint,
        sampling_rate=sampling_rate
    )
    
    return tracer_provider


def get_current_trace_id() -> str:
    """
    Get the current trace ID from active span
    """
    span = trace.get_current_span()
    if span and span.get_span_context().is_valid:
        return format(span.get_span_context().trace_id, '032x')
    return None


def get_current_span_id() -> str:
    """
    Get the current span ID from active span
    """
    span = trace.get_current_span()
    if span and span.get_span_context().is_valid:
        return format(span.get_span_context().span_id, '016x')
    return None


def create_span(name: str, attributes: dict = None):
    """
    Create a custom span for manual instrumentation
    """
    tracer = trace.get_tracer(__name__)
    return tracer.start_as_current_span(name, attributes=attributes)
