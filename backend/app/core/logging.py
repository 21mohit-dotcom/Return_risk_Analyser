"""Structured (JSON) logging with a request id on every line.

Plain-text logs are fine on a laptop, but in production logs are shipped to a
search tool (Render's log viewer, Datadog, etc.). JSON lines can be filtered by
field (`level=ERROR`, `path=/api/v1/score/return`), which plain text cannot.

The request id: every HTTP request gets a short random id (or keeps the one the
caller sent in `X-Request-ID`). It is stored in a *context variable*, which is
like a global variable that is private to the current request, and every log
line written while handling that request carries it. When a customer says "my
return failed", one id finds every log line of that request.
"""

import json
import logging
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

# Attributes every LogRecord has; anything else was passed with `extra={...}`.
_STANDARD_ATTRS = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        request_id = request_id_var.get()
        if request_id:
            payload["request_id"] = request_id
        # Fields passed as logger.info("...", extra={"path": "/x"}) become JSON keys.
        for key, value in vars(record).items():
            if key not in _STANDARD_ATTRS and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
