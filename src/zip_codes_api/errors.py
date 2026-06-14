"""Exception types for the ZIP Codes API client.

Every error carries the API's machine-readable ``code`` (e.g. ``CREDIT_INSUFFICIENT``),
the HTTP ``status``, the ``request_id`` (quote it in support requests), and ``retryable``.
"""
from __future__ import annotations

from typing import Any, Optional


class ZipCodesError(Exception):
    """Base class for all client errors."""

    def __init__(
        self,
        message: str,
        *,
        code: Optional[str] = None,
        status: Optional[int] = None,
        request_id: Optional[str] = None,
        retryable: bool = False,
        response: Optional[dict] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status
        self.request_id = request_id
        self.retryable = retryable
        self.response = response

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        bits = [self.message]
        if self.code:
            bits.append(f"code={self.code}")
        if self.status is not None:
            bits.append(f"status={self.status}")
        if self.request_id:
            bits.append(f"request_id={self.request_id}")
        return " | ".join(bits)


class AuthenticationError(ZipCodesError):
    """401/403 — missing, invalid, or restricted API key."""


class InsufficientCreditsError(ZipCodesError):
    """402 — out of credits or daily limit reached."""


class ValidationError(ZipCodesError):
    """400 — malformed request (bad/missing parameter)."""


class NotFoundError(ZipCodesError):
    """404 — no match found for the requested code/address."""


class RateLimitError(ZipCodesError):
    """429 — per-minute rate limit exceeded. ``retry_after`` is seconds to wait."""

    def __init__(self, message: str, *, retry_after: Optional[int] = None, **kwargs: Any) -> None:
        super().__init__(message, **kwargs)
        self.retry_after = retry_after


class APIError(ZipCodesError):
    """5xx or any other unexpected response."""


def error_from_response(status: int, body: dict, headers: Any) -> ZipCodesError:
    """Map an HTTP status + parsed error envelope to a typed exception."""
    err = (body or {}).get("error") or {}
    code = err.get("code")
    message = err.get("message") or f"HTTP {status}"
    request_id = ((body or {}).get("meta") or {}).get("request_id")
    retryable = bool(err.get("retryable", status == 429 or status >= 500))
    common = dict(code=code, status=status, request_id=request_id,
                  retryable=retryable, response=body)

    if status in (401, 403):
        return AuthenticationError(message, **common)
    if status == 402:
        return InsufficientCreditsError(message, **common)
    if status == 400:
        return ValidationError(message, **common)
    if status == 404:
        return NotFoundError(message, **common)
    if status == 429:
        retry_after = None
        try:
            ra = headers.get("Retry-After") if headers else None
            if ra is not None:
                retry_after = int(float(ra))
        except (TypeError, ValueError):
            retry_after = None
        return RateLimitError(message, retry_after=retry_after, **common)
    return APIError(message, **common)
