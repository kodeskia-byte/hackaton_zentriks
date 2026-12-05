"""Span helper. A failed ingest is reported and never raised to the caller."""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone

import httpx

SENSITIVE = {"authorization", "api_key", "apikey", "token", "secret", "password", "cookie"}


def _redact(value, depth: int = 0):
    if depth > 6:
        return "[depth-limit]"
    if isinstance(value, dict):
        return {key: "[redacted]" if str(key).lower() in SENSITIVE else _redact(item, depth + 1) for key, item in value.items()}
    if isinstance(value, list):
        return [_redact(item, depth + 1) for item in value[:50]]
    return value


class ZentriksClient:
    def __init__(self, ingest_url: str, secret: str, trace_id: str, run_id: str | None = None) -> None:
        self.ingest_url = ingest_url
        self.secret = secret
        self.trace_id = trace_id
        self.run_id = run_id
        self.pending: list[dict] = []
        self.incomplete = False

    def span(self, name: str, span_type: str = "tool", parent_span_id: str | None = None, **attributes):
        return _Span(self, name, span_type, parent_span_id, attributes)

    def flush(self) -> bool:
        if not self.pending:
            return True
        payload = {"trace_id": self.trace_id, "run_id": self.run_id, "spans": list(self.pending)}
        try:
            response = httpx.post(
                self.ingest_url,
                json=payload,
                headers={"X-Ingest-Secret": self.secret},
                timeout=1.0,
                follow_redirects=False,
            )
            response.raise_for_status()
            self.pending.clear()
            return True
        except (httpx.HTTPError, ValueError):
            self.incomplete = True
            return False


class _Span:
    def __init__(self, client: ZentriksClient, name: str, span_type: str, parent_span_id: str | None, attributes: dict) -> None:
        self.client = client
        self.name = name
        self.span_type = span_type
        self.parent_span_id = parent_span_id
        self.attributes = attributes
        self.span_id = str(uuid.uuid4())
        self.status = "ok"
        self.error_type = None
        self._started = 0.0

    def __enter__(self):
        self._started = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc, _tb):
        if exc is not None:
            self.status = "error"
            self.error_type = exc_type.__name__ if exc_type else "error"
        self.client.pending.append(
            {
                "span_id": self.span_id,
                "trace_id": self.client.trace_id,
                "run_id": self.client.run_id,
                "parent_span_id": self.parent_span_id,
                "type": self.span_type,
                "name": self.name,
                "status": self.status,
                "error_type": self.error_type,
                "attempt": int(self.attributes.pop("attempt", 0) or 0),
                "start_time": datetime.now(timezone.utc).isoformat(),
                "end_time": datetime.now(timezone.utc).isoformat(),
                "duration_ms": (time.perf_counter() - self._started) * 1000,
                "attributes": _redact(self.attributes),
            }
        )
        return False


def span(client: ZentriksClient, name: str, span_type: str = "tool", **attributes):
    return client.span(name, span_type, **attributes)
