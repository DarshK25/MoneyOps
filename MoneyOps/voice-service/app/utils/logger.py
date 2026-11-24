"""
STRUCTURE LOGGING FOR VOICE SERVICE 
"""
import logging
import os
import sys
import structlog


def trace_id_processor(logger, method_name, event_dict):
    """
    Add trace_id and span_id to log events from OpenTelemetry context
    """
    try:
        from app.utils.otel_config import get_current_trace_id, get_current_span_id
        trace_id = get_current_trace_id()
        span_id = get_current_span_id()
        
        if trace_id:
            event_dict["trace_id"] = trace_id
        if span_id:
            event_dict["span_id"] = span_id
    except Exception:
        pass  # Don't fail logging if tracing unavailable
    
    return event_dict


def setup_logging(log_level: str = "INFO") -> None:
    """
    Set up structured logging for the voice service.
    """
    handlers: list = [logging.StreamHandler(sys.stdout)]

    # Mirror to file so livekit worker crashes and console loss keep evidence.
    try:
        _log_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "logs")
        os.makedirs(_log_dir, exist_ok=True)
        handlers.append(logging.FileHandler(
            os.path.join(_log_dir, "voice-service-runtime.log"),
            encoding="utf-8", delay=True
        ))
    except Exception:
        pass  # file mirror is best-effort

    logging.basicConfig(
        format="%(message)s",
        level=getattr(logging, log_level.upper()),
        handlers=handlers,
    )

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            trace_id_processor,  # Add trace/span IDs
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class = structlog.make_filtering_bound_logger(
            getattr(logging, log_level.upper())
    ),
        context_class=dict,
        # Route through stdlib so all handlers (stdout + file mirror) receive events.
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str = __name__):
    """
    Get a structured logger instance.
    """
    return structlog.get_logger(name)