import json
import logging
import uuid
from contextvars import ContextVar

from fastapi import FastAPI, Request

correlation_id: ContextVar[str] = ContextVar("correlation_id", default="")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": self.formatTime(record),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "correlation_id": correlation_id.get(),
        }
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry)


def install_logging(app: FastAPI) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("app")
    logger.handlers = [handler]
    logger.setLevel(logging.INFO)

    @app.middleware("http")
    async def _correlate(request: Request, call_next):
        supplied = request.headers.get("X-Correlation-ID", "")
        # Accept only short plain identifiers from callers.
        valid = 0 < len(supplied) <= 64 and supplied.replace("-", "").isalnum()
        cid = supplied if valid else str(uuid.uuid4())
        correlation_id.set(cid)
        response = await call_next(request)
        response.headers["X-Correlation-ID"] = cid
        logger.info("%s %s %s", request.method, request.url.path, response.status_code)
        return response
