"""API keys: generación, hash con pepper, scopes y rate limit en memoria."""

from __future__ import annotations

import hashlib
import secrets
import time
from collections import defaultdict, deque

from app.config import Settings

PREFIX = "zk_"
SCOPES = ("read", "write", "admin")
_hits: dict[str, deque] = defaultdict(deque)


def generate_key() -> str:
    return PREFIX + secrets.token_urlsafe(32)


def hash_key(key: str, settings: Settings) -> str:
    """SHA-256 con pepper (INGEST_SECRET). La clave en claro nunca se guarda."""
    return hashlib.sha256((settings.ingest_secret + ":" + key).encode()).hexdigest()


def display_prefix(key: str) -> str:
    return key[:10]


def grants(scopes: list[str], needed: str) -> bool:
    """admin ⊇ write ⊇ read."""
    rank = {"read": 1, "write": 2, "admin": 3}
    return max((rank.get(s, 0) for s in scopes), default=0) >= rank[needed]


def rate_limited(key_id: str, per_minute: int) -> bool:
    now = time.monotonic()
    window = _hits[key_id]
    while window and now - window[0] > 60:
        window.popleft()
    if len(window) >= per_minute:
        return True
    window.append(now)
    return False


def reset_rate_limits() -> None:
    _hits.clear()
