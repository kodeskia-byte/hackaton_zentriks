"""Optional LLM adapter. Without a key it refuses instead of imitating a model."""

import os

import httpx


class LLMNotConfigured(RuntimeError):
    pass


async def run_llm(payload: dict, tools) -> dict:
    api_key = os.environ.get("LLM_API_KEY", "").strip()
    provider = os.environ.get("LLM_PROVIDER", "").strip()
    base_env = os.environ.get("LLM_BASE_URL", "").strip()
    local = provider.lower() == "openai_compatible" and bool(base_env)  # p. ej. Ollama: clave opcional
    if not provider or (not api_key and not local):
        raise LLMNotConfigured("LLM no configurado")
    model = os.environ.get("LLM_MODEL", "gpt-4o-mini")
    base = (base_env or "https://api.openai.com/v1").rstrip("/")
    max_calls = int(os.environ.get("LLM_MAX_CALLS", "3"))
    calls = 0
    messages = [
        {
            "role": "system",
            "content": "Eres un agente de soporte de una tienda ficticia. Usa las herramientas y no inventes pedidos.",
        },
        {"role": "user", "content": str((payload.get("input") or {}).get("message") or "")},
    ]
    tools_spec = [
        {"type": "function", "function": {"name": "get_order", "parameters": {"type": "object", "properties": {"order_id": {"type": "string"}}}}},
        {"type": "function", "function": {"name": "get_inventory", "parameters": {"type": "object", "properties": {"sku": {"type": "string"}}}}},
    ]
    usage = {"input_tokens": 0, "output_tokens": 0, "cost_usd": None}
    async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
        while calls < max_calls:
            calls += 1
            response = await client.post(
                f"{base}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"} if api_key else {},
                json={"model": model, "messages": messages, "tools": tools_spec, "temperature": 0},
            )
            response.raise_for_status()
            data = response.json()
            token_usage = data.get("usage") or {}
            usage["input_tokens"] += int(token_usage.get("prompt_tokens") or 0)
            usage["output_tokens"] += int(token_usage.get("completion_tokens") or 0)
            message = data["choices"][0]["message"]
            tool_calls = message.get("tool_calls") or []
            if not tool_calls:
                return {
                    "trace_id": payload.get("trace_id"),
                    "output": {"answer": message.get("content")},
                    "task_status": "completed",
                    "usage": usage,
                    "actions": [],
                    "error": None,
                    "retries": 0,
                    "spans": [],
                    "mode": "llm",
                }
            messages.append(message)
            for call in tool_calls[:2]:
                name = call["function"]["name"]
                import json

                args = json.loads(call["function"].get("arguments") or "{}")
                tool_payload = {**payload, **args, "tool": name, "attempt": 0}
                result = await tools.call(name, tool_payload, 5)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.get("id"),
                        "content": str(result.body if result.ok else result.error),
                    }
                )
    return {
        "trace_id": payload.get("trace_id"),
        "output": None,
        "task_status": "failed",
        "usage": usage,
        "actions": [],
        "error": {"type": "llm_call_limit"},
        "retries": 0,
        "spans": [],
        "mode": "llm",
    }
