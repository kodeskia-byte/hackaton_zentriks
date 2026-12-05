"""Allowlist, redaction and CSV neutralization."""

import ipaddress
import socket
from urllib.parse import urlparse

from app.config import Settings

SENSITIVE_KEYS = {
    "authorization",
    "api_key",
    "apikey",
    "api-key",
    "token",
    "secret",
    "password",
    "cookie",
    "set-cookie",
    "x-api-key",
    "access_token",
    "refresh_token",
    "private_key",
}

HOP_HEADERS = {
    "host",
    "content-length",
    "transfer-encoding",
    "connection",
    "authorization",
    "cookie",
    "proxy-authorization",
    "x-api-key",
}

ALWAYS_BLOCKED_HOSTS = {
    "metadata.google.internal",
    "metadata.internal",
}


class TargetRejected(ValueError):
    pass


def redact(value, depth: int = 0):
    if depth > 10:
        return "[depth-limit]"
    if isinstance(value, dict):
        cleaned = {}
        for key, item in value.items():
            if str(key).lower() in SENSITIVE_KEYS:
                cleaned[key] = "[redacted]"
            else:
                cleaned[key] = redact(item, depth + 1)
        return cleaned
    if isinstance(value, list):
        return [redact(item, depth + 1) for item in value[:200]]
    if isinstance(value, str) and len(value) > 4000:
        return value[:4000] + "…[truncated]"
    return value


def safe_headers(headers: dict | None) -> dict[str, str]:
    cleaned: dict[str, str] = {}
    for key, value in (headers or {}).items():
        if str(key).lower() in HOP_HEADERS or str(key).lower() in SENSITIVE_KEYS:
            continue
        cleaned[str(key)] = str(value)[:300]
    return cleaned


def _parse_allowlist(raw: str) -> list[tuple[str, int | None]]:
    entries: list[tuple[str, int | None]] = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        if item.startswith("["):
            host, _, port = item.rpartition(":")
            entries.append((host.lower(), int(port) if port.isdigit() else None))
            continue
        if ":" in item and item.count(":") == 1:
            host, port = item.split(":")
            entries.append((host.lower(), int(port)))
        else:
            entries.append((item.lower(), None))
    return entries


def _blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if ip.is_loopback:
        return False
    return bool(ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved)


def assert_target_allowed(url: str, settings: Settings) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise TargetRejected("Solo se permiten URLs http(s) con host")
    host = parsed.hostname.lower()
    if host in ALWAYS_BLOCKED_HOSTS:
        raise TargetRejected("Destino de metadata bloqueado")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and _blocked_ip(ip):
        raise TargetRejected("Rango de red bloqueado")
    port = parsed.port
    allowed = _parse_allowlist(settings.allowed_targets)
    match = any(host == entry_host and (entry_port is None or entry_port == port) for entry_host, entry_port in allowed)
    if not match:
        raise TargetRejected("El destino no está en la allowlist del servidor")
    if ip is None:
        try:
            infos = socket.getaddrinfo(host, port or 80, proto=socket.IPPROTO_TCP)
        except socket.gaierror:
            infos = []
        for info in infos:
            resolved = ipaddress.ip_address(info[4][0])
            if _blocked_ip(resolved):
                raise TargetRejected("El destino resuelve a una red bloqueada")
    return url


def csv_cell(value) -> str:
    if value is None:
        return ""
    text = str(value)
    if text.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + text
    return text
