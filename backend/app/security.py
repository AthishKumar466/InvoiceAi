"""Access control, rate limits and log hygiene.

Deliberately simple: one optional shared password for public demos, plus a signed
cookie that records which named person is reviewing. Not an identity platform.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, Response

from .config import get_settings

COOKIE_NAME = "invoiceai_session"
_process_secret = secrets.token_hex(32)


def _secret() -> bytes:
    configured = get_settings().session_secret
    return (configured.get_secret_value() if configured else _process_secret).encode()


def _sign(payload: bytes) -> str:
    return hmac.new(_secret(), payload, hashlib.sha256).hexdigest()


def create_session_cookie(response: Response, name: str) -> None:
    settings = get_settings()
    lifetime = settings.session_hours * 3600
    payload = base64.urlsafe_b64encode(
        json.dumps({"name": name, "exp": int(time.time()) + lifetime}).encode()
    )
    response.set_cookie(
        COOKIE_NAME, f"{payload.decode()}.{_sign(payload)}", max_age=lifetime, httponly=True,
        samesite="lax", secure=settings.app_mode == "hosted", path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/")


def read_session(request: Request) -> str | None:
    """The reviewer's name from a valid, unexpired cookie, otherwise None."""
    token = request.cookies.get(COOKIE_NAME)
    if not token or "." not in token:
        return None
    payload, _, signature = token.rpartition(".")
    if not hmac.compare_digest(_sign(payload.encode()), signature):
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(payload.encode()))
    except ValueError:
        return None
    if data.get("exp", 0) < time.time():
        return None
    return data.get("name")


def password_matches(candidate: str | None) -> bool:
    configured = get_settings().app_access_password
    if configured is None:
        return True
    return hmac.compare_digest((candidate or "").encode(), configured.get_secret_value().encode())


def require_access(request: Request) -> None:
    """Applied to every API route except health and sign-in."""
    if get_settings().access_control_enabled and read_session(request) is None:
        raise HTTPException(401, "Please sign in.")


def require_reviewer(request: Request) -> str:
    """Actions that change data must be attributable to a named person."""
    name = read_session(request)
    if name is None:
        raise HTTPException(401, "Please enter your name before making changes.")
    return name


class RateLimiter:
    """A sliding window held in memory, which suits one process."""

    def __init__(self):
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window_seconds: int) -> bool:
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > window_seconds:
                hits.popleft()
            if len(hits) >= limit:
                return False
            hits.append(now)
            return True

    def retry_after(self, key: str, limit: int, window_seconds: int) -> float:
        """Seconds until allow() would next succeed: when the oldest hit leaves the window."""
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > window_seconds:
                hits.popleft()
            if len(hits) < limit:
                return 0.0
            return max(0.0, hits[0] + window_seconds - now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def check_upload_rate(request: Request) -> None:
    settings = get_settings()
    if not limiter.allow(f"upload:{client_ip(request)}", settings.uploads_per_minute, 60):
        raise HTTPException(429, "Too many uploads. Please wait a minute and try again.")
    if not limiter.allow("upload:all", settings.uploads_per_day, 86_400):
        raise HTTPException(429, "The daily upload limit for this demo has been reached.")


def check_sign_in_rate(request: Request) -> None:
    if not limiter.allow(f"signin:{client_ip(request)}", 10, 60):
        raise HTTPException(429, "Too many attempts. Please wait a minute and try again.")


_SECRET_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"(?i)(api[_-]?key|password|secret|token|authorization)[\"'=: ]+[^\s\"',]+"),
]


def redact(text: str) -> str:
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[redacted]", text)
    return text


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "message": redact(record.getMessage()),
        }
        if record.exc_info:
            entry["exception"] = redact(self.formatException(record.exc_info))
        return json.dumps(entry)


def configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger("invoiceai")
    root.handlers = [handler]
    root.setLevel(logging.INFO)
    root.propagate = False
