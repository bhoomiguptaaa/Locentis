from __future__ import annotations

import math
import os
import threading
import time
from collections import deque
from typing import Deque, Dict, Optional, Tuple

from fastapi import HTTPException, Request, Response, status

DEFAULT_AI_RATE_LIMIT_MAX_REQUESTS = 12
DEFAULT_AI_RATE_LIMIT_WINDOW_SECONDS = 60


def _read_positive_int_env(var_name: str, default: int) -> int:
    raw = os.getenv(var_name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
        return value if value > 0 else default
    except ValueError:
        return default


def extract_client_ip(request: Request) -> str:
    """Resolve client IP from X-Forwarded-For first hop, else client host, else 'unknown'."""
    forwarded = request.headers.get("X-Forwarded-For", "").strip()
    if forwarded:
        first_hop = forwarded.split(",", 1)[0].strip()
        if first_hop:
            return first_hop

    if request.client and request.client.host:
        host = request.client.host.strip()
        if host:
            return host

    return "unknown"


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter keyed by client identifier."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: Dict[str, Deque[float]] = {}

    def reset(self) -> None:
        """Clear all recorded request timestamps across all keys."""
        with self._lock:
            self._buckets.clear()

    def consume(
        self,
        key: str,
        *,
        max_requests: int,
        window_seconds: int,
        now: Optional[float] = None,
    ) -> Tuple[bool, int, int, int]:
        """Attempt to record a request and return (allowed, remaining, reset_after_s, retry_after_s)."""
        current = time.monotonic() if now is None else now
        cutoff = current - float(window_seconds)

        with self._lock:
            dq = self._buckets.setdefault(key, deque())
            while dq and dq[0] <= cutoff:
                dq.popleft()

            if len(dq) >= max_requests:
                wait_s = max(1, math.ceil(float(window_seconds) - (current - dq[0])))
                return False, 0, wait_s, wait_s

            dq.append(current)
            remaining = max(0, max_requests - len(dq))
            reset_after_s = max(1, math.ceil(float(window_seconds) - (current - dq[0])))
            return True, remaining, reset_after_s, 0


_ai_rate_limiter = SlidingWindowRateLimiter()


def reset_ai_rate_limiter() -> None:
    """Reset the shared AI sliding-window rate limiter (primarily for unit tests)."""
    _ai_rate_limiter.reset()


def require_ai_rate_limit(request: Request, response: Response) -> None:
    """FastAPI dependency enforcing sliding-window limits on AI synthesis endpoints."""
    max_requests = _read_positive_int_env(
        "AI_RATE_LIMIT_MAX_REQUESTS",
        DEFAULT_AI_RATE_LIMIT_MAX_REQUESTS,
    )
    window_seconds = _read_positive_int_env(
        "AI_RATE_LIMIT_WINDOW_SECONDS",
        DEFAULT_AI_RATE_LIMIT_WINDOW_SECONDS,
    )
    client_ip = extract_client_ip(request)

    allowed, remaining, reset_after_s, retry_after_s = _ai_rate_limiter.consume(
        client_ip,
        max_requests=max_requests,
        window_seconds=window_seconds,
    )
    reset_epoch = int(time.time()) + reset_after_s

    headers = {
        "X-RateLimit-Limit": str(max_requests),
        "X-RateLimit-Remaining": str(remaining),
        "X-RateLimit-Reset": str(reset_epoch),
    }

    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                f"AI rate limit exceeded. Please wait {retry_after_s} seconds "
                "before retrying."
            ),
            headers={
                **headers,
                "Retry-After": str(retry_after_s),
            },
        )

    for header_name, header_val in headers.items():
        response.headers[header_name] = header_val
