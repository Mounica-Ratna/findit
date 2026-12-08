"""Serverless-friendly sliding-window rate limiter."""

from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

from app.config import get_settings


class RateLimiter:
    """Per-instance sliding window limiter that tolerates serverless cold starts."""

    def __init__(self, max_requests: int = 60, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        """Record a request for `key` and raise 429 if limit is exceeded."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        bucket = self._hits[key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests. Please wait a moment and try again.",
            )
        bucket.append(now)


_limiter = RateLimiter(max_requests=get_settings().rate_limit_per_minute, window_seconds=60)


def rate_limit(request: Request) -> None:
    """FastAPI dependency enforcing rate limits per client IP + path prefix."""
    if getattr(request.app.state, "disable_rate_limit", False):
        return
    client_host = request.client.host if request.client else "unknown"
    _limiter.check(f"{client_host}:{request.url.path}")
