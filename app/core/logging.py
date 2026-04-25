"""structlog configuration for the Equity Research Agent.

Responsibilities:
  1. Configure structlog once at application startup via setup_logging().
  2. Route to ConsoleRenderer (colored, human-readable) in debug mode.
  3. Route to JSONRenderer (one JSON line per event) in production mode.
  4. Export a module-level logger for use within this module.
"""

import logging
import sys

import structlog

log = structlog.stdlib.get_logger()


def setup_logging(debug: bool = False) -> None:
    """Configure structlog and stdlib logging.

    Must be called exactly once, early in create_app(), before any log
    statements are emitted.

    Args:
        debug: When True, use a human-readable colored renderer suitable
               for local development. When False, emit JSON lines for
               log aggregation (CloudWatch, Loki, etc.).
    """
    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
    ]

    if debug:
        renderer: structlog.types.Processor = structlog.dev.ConsoleRenderer()
    else:
        renderer = structlog.processors.JSONRenderer()

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            renderer,
        ],
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.handlers = [handler]
    root_logger.setLevel(logging.DEBUG if debug else logging.INFO)
