"""HTTP client for tools-demo."""

from dataclasses import dataclass

import httpx


@dataclass
class ToolResponse:
    ok: bool
    status_code: int | None
    body: dict | None
    error: str | None
    chaos: str | None


class ToolsClient:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")

    async def call(self, tool: str, payload: dict, timeout: float) -> ToolResponse:
        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
                response = await client.post(f"{self.base_url}/tools/{tool}", json=payload)
        except httpx.TimeoutException:
            return ToolResponse(False, None, None, "timeout", None)
        except httpx.HTTPError as exc:
            return ToolResponse(False, None, None, str(exc), None)
        chaos = response.headers.get("X-Chaos-Applied")
        if response.status_code == 429:
            return ToolResponse(False, 429, None, "http_429", chaos or "http_429")
        if response.status_code >= 500:
            return ToolResponse(False, response.status_code, None, "http_5xx", chaos or "http_5xx")
        if response.status_code >= 400:
            return ToolResponse(False, response.status_code, None, "http_status", chaos)
        try:
            body = response.json()
        except ValueError:
            return ToolResponse(False, response.status_code, None, "invalid_json", chaos or "invalid_json")
        if not isinstance(body, dict):
            return ToolResponse(False, response.status_code, None, "invalid_json", chaos)
        return ToolResponse(True, response.status_code, body, None, chaos)
