"""Cliente de la API de datos de Zentriks (solo stdlib).

    from zentriks_sdk.api import ZentriksAPI, verify_signature
    api = ZentriksAPI("http://127.0.0.1:8000", api_key="zk_...")
    runs = api.list_runs(limit=20, status="completed")
"""

from __future__ import annotations

import hashlib
import hmac
import json
import urllib.error
import urllib.parse
import urllib.request


class ZentriksAPIError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(f"HTTP {status}: {detail}")
        self.status = status
        self.detail = detail


def verify_signature(body: bytes, header: str | None, secret: str) -> bool:
    """Valida X-Zentriks-Signature (sha256=<hex>) de un webhook."""
    if not header:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header)


class ZentriksAPI:
    def __init__(self, base_url: str = "http://127.0.0.1:8000", api_key: str | None = None, timeout: float = 30):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    def _request(self, method: str, path: str, body: dict | None = None, params: dict | None = None, raw: bool = False):
        query = {k: v for k, v in (params or {}).items() if v is not None}
        url = f"{self.base_url}{path}" + (f"?{urllib.parse.urlencode(query)}" if query else "")
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = response.read().decode()
        except urllib.error.HTTPError as exc:
            raise ZentriksAPIError(exc.code, exc.read().decode(errors="replace")[:300]) from exc
        return payload if raw else json.loads(payload or "{}")

    def list_runs(self, limit: int = 50, offset: int = 0, agent_id: str | None = None, status: str | None = None,
                  mode: str | None = None, since: str | None = None, until: str | None = None) -> dict:
        return self._request("GET", "/api/v1/runs", params={"limit": limit, "offset": offset, "agent_id": agent_id, "status": status, "mode": mode, "since": since, "until": until})

    def get_run(self, run_id: str) -> dict:
        return self._request("GET", f"/api/v1/runs/{run_id}")

    def run_results(self, run_id: str, limit: int = 100, offset: int = 0) -> dict:
        return self._request("GET", f"/api/v1/runs/{run_id}/results", params={"limit": limit, "offset": offset})

    def gate_verdicts(self, limit: int = 50, offset: int = 0, agent_id: str | None = None, result: str | None = None) -> dict:
        return self._request("GET", "/api/v1/gate/verdicts", params={"limit": limit, "offset": offset, "agent_id": agent_id, "result": result})

    def metrics_summary(self, window: str = "7d") -> dict:
        return self._request("GET", "/api/v1/metrics/summary", params={"window": window})

    def export_csv(self, run_id: str | None = None, since: str | None = None, until: str | None = None) -> str:
        if run_id:
            return self._request("GET", f"/api/v1/runs/{run_id}/export", params={"format": "csv"}, raw=True)
        return self._request("GET", "/api/v1/export/runs", params={"format": "csv", "from": since, "to": until}, raw=True)

    def create_webhook(self, url: str, events: list[str]) -> dict:
        """Devuelve el webhook con su `secret`, que solo se muestra esta vez."""
        return self._request("POST", "/api/v1/webhooks", body={"url": url, "events": events})

    def create_key(self, name: str, scopes: list[str] | None = None) -> dict:
        """Devuelve la clave completa (`key`) una sola vez. Requiere scope admin si API_AUTH no es off."""
        return self._request("POST", "/api/v1/api-keys", body={"name": name, "scopes": scopes or ["read"]})
