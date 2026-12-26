"""A ceiling on requests a minute for each session, or each address before sign-in.

Held in this process's memory: with several API processes each counts on its own, so a
deployment's proxy should limit too. Sign-in attempts have their own limit in the database.
"""

import time
from hashlib import sha256

from fastapi import FastAPI, Request

from app.config import settings
from app.errors import error_response

_UNCOUNTED = ("/api/v1/health", "/api/v1/ready")
_counts: dict[str, int] = {}
_minute = 0


def reset() -> None:
    _counts.clear()


def _address(request: Request) -> str:
    # Only a header the deployment's own proxy writes is believed, and only when configured.
    if settings.client_ip_header:
        if given := request.headers.get(settings.client_ip_header):
            return given[:64]
    return request.client.host if request.client else "unknown"


def _buckets(request: Request, limit: int) -> list[tuple[str, int]]:
    """A signed-in session has its own allowance. A cookie is only a claim, so the address
    has a ceiling too, high enough for an office sharing one."""
    address = _address(request)
    cookie = request.cookies.get("session")
    if not cookie:
        return [(f"anonymous {address}", limit), (f"address {address}", limit * 5)]
    return [
        (f"session {sha256(cookie.encode()).hexdigest()}", limit),
        (f"address {address}", limit * 5),
    ]


def _over(key: str, limit: int) -> bool:
    global _minute
    minute = int(time.time() // 60)
    if minute != _minute:
        _minute = minute
        _counts.clear()
    _counts[key] = _counts.get(key, 0) + 1
    return _counts[key] > limit


def install_rate_limit(app: FastAPI) -> None:
    @app.middleware("http")
    async def _limit(request: Request, call_next):
        limit = settings.requests_per_minute
        over = False
        if limit and request.url.path not in _UNCOUNTED:
            # Every bucket is counted, so none can be skipped by filling another first.
            over = any([_over(key, most) for key, most in _buckets(request, limit)])
        if over:
            response = error_response(429, "rate_limited", "Too many requests. Wait a minute")
            response.headers["Retry-After"] = str(60 - int(time.time() % 60))
            return response
        return await call_next(request)
