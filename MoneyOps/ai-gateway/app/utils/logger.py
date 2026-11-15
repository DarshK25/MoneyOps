"""
Structured logging setup using structlog
"""
import structlog
import logging
import os
import sys
from app.config import settings


def setup_logging():
    """
    Configure structured logging
    """

    # Configure stdlib logging
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=getattr(logging, settings.LOG_LEVEL.upper()),
    )

    # Mirror logs to a file so failures survive console-loss (uvicorn reload etc).
    try:
        _log_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "logs")
        os.makedirs(_log_dir, exist_ok=True)
        _file_handler = logging.FileHandler(
            os.path.join(_log_dir, "ai-gateway-runtime.log"), encoding="utf-8", delay=True
        )
        _file_handler.setFormatter(logging.Formatter("%(message)s"))
        logging.getLogger().addHandler(_file_handler)
    except Exception:
        pass  # file logging is best-effort; stdout arrives unharmed
    
    # Configure structlog
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.StackInfoRenderer(),
            structlog.dev.set_exc_info,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.JSONRenderer() if settings.LOG_FORMAT == "json"
            else structlog.dev.ConsoleRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(logging, settings.LOG_LEVEL.upper())
        ),
        context_class=dict,
        # Route through stdlib so all handlers (stdout + file mirror) receive events.
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str = __name__):
    """
    Get a logger instance
    """
    return structlog.get_logger(name)


# Initialize logging on import
setup_logging()
logger = get_logger(__name__)