"""HTTP JSON adapter. Redirects are never followed."""

from dataclasses import dataclass

import httpx

from app.services.evaluators import dig
from app.services.safety import safe_headers


@dataclass
class InvokeResult:
    transport_ok: bool
    status_code: int | None
    body: dict | None
    error_type: str | None
    error_message: str | None
    raw_text: str


def normalize_body(adapter_mode: str, response_paths: dict, result: InvokeResult) -> dict | None:
    if not result.transport_ok or not isinstance(result.body, dict):
        return None
    if adapter_mode == "generic":
        output_path = (response_paths or {}).get("output", "$")
        output = result.body if output_path in {"$", ""} else dig(result.body, output_path)[0]
        status_path = (response_paths or {}).get("task_status")
        status = dig(result.body, status_path)[0] if status_path else "completed"
        return {
            "output": output,
            "task_status": status or "completed",
            "actions": [],
            "usage": {"input_tokens": None, "output_tokens": None, "cost_usd": None},
            "error": None,
            "spans": [],
        }
    if "task_status" not in result.body and "output" not in result.body:
        return None
    usage = result.body.get("usage") if isinstance(result.body.get("usage"), dict) else {}
    return {
        "output": result.body.get("output"),
        "task_status": result.body.get("task_status"),
        "actions": result.body.get("actions") or [],
        "usage": {
            "input_tokens": usage.get("input_tokens"),
            "output_tokens": usage.get("output_tokens"),
            "cost_usd": usage.get("cost_usd"),
        },
        "error": result.body.get("error"),
        "spans": result.body.get("spans") or [],
        "retries": result.body.get("retries"),
    }


async def invoke_agent(
    client: httpx.AsyncClient,
    url: str,
    payload: dict,
    headers: dict,
    timeout: float,
    secret_header: dict | None = None,
) -> InvokeResult:
    request_headers = safe_headers(headers)
    if secret_header:
        request_headers.update(secret_header)
    try:
        response = await client.post(url, json=payload, headers=request_headers, timeout=timeout)
    except httpx.TimeoutException:
        return InvokeResult(False, None, None, "timeout", "Tiempo de espera agotado", "")
    except httpx.RequestError as exc:
        return InvokeResult(False, None, None, "connection_error", str(exc)[:300], "")
    text = response.text[:32000]
    if 300 <= response.status_code < 400:
        return InvokeResult(False, response.status_code, None, "redirect_blocked", "Redirección bloqueada", text)
    if response.status_code == 429:
        return InvokeResult(False, 429, None, "http_429", "HTTP 429", text)
    if response.status_code >= 500:
        return InvokeResult(False, response.status_code, None, "http_5xx", f"HTTP {response.status_code}", text)
    if response.status_code >= 400:
        return InvokeResult(False, response.status_code, None, "http_status", f"HTTP {response.status_code}", text)
    try:
        body = response.json()
    except ValueError:
        return InvokeResult(False, response.status_code, None, "invalid_response", "JSON inválido", text)
    if not isinstance(body, dict):
        return InvokeResult(False, response.status_code, None, "invalid_response", "La respuesta no es un objeto", text)
    return InvokeResult(True, response.status_code, body, None, None, text)
