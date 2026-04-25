"""ASGI middleware that adds per-request correlation IDs and structured access logs.

Responsibilities:
  1. Generate a unique 8-character hex request_id for every inbound request.
  2. Bind request_id to structlog contextvars so all downstream log calls
     include it automatically.
  3. Attach the request_id to the response as the X-Request-ID header.
  4. Emit a single request_handled log line at INFO level after the response
     is sent, capturing method, path, status_code, and duration_ms.
"""

import secrets
import time
from collections.abc import Awaitable, Callable

import structlog
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

log = structlog.stdlib.get_logger()


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Middleware that injects request correlation IDs and emits structured access logs."""

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        """Process the request, bind correlation data, and log the outcome."""
        request_id = secrets.token_hex(4)  # 8 hex chars
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)

        start_time = time.perf_counter()

        response = await call_next(request)

        duration_ms = round((time.perf_counter() - start_time) * 1000, 2)

        response.headers["X-Request-ID"] = request_id

        log.info(
            "request_handled",
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            duration_ms=duration_ms,
        )

        return response
