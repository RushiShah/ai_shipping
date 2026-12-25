"""Request counts and time spent, in the Prometheus text format, behind a token."""

import time
from collections import Counter, defaultdict
from hmac import compare_digest

from fastapi import APIRouter, FastAPI, Request, Response

from app.config import settings
from app.errors import AppError

_requests: Counter[tuple[str, str]] = Counter()
_seconds: defaultdict[str, float] = defaultdict(float)

router = APIRouter(tags=["operations"])


@router.get("/metrics", include_in_schema=False)
def metrics(request: Request) -> Response:
    token = settings.metrics_token
    given = request.headers.get("Authorization", "")
    if not token or not compare_digest(given.encode(), f"Bearer {token}".encode()):
        raise AppError(404, "not_found", "Not found")  # says nothing about what is here
    lines = ["# TYPE http_requests_total counter"]
    lines += [
        f'http_requests_total{{method="{method}",status="{status}"}} {count}'
        for (method, status), count in sorted(_requests.items())
    ]
    lines.append("# TYPE http_request_seconds_total counter")
    lines += [
        f'http_request_seconds_total{{method="{method}"}} {seconds:.3f}'
        for method, seconds in sorted(_seconds.items())
    ]
    return Response("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")


def install_metrics(app: FastAPI) -> None:
    @app.middleware("http")
    async def _measure(request: Request, call_next):
        started = time.monotonic()
        response = await call_next(request)
        _requests[request.method, f"{response.status_code // 100}xx"] += 1
        _seconds[request.method] += time.monotonic() - started
        return response
