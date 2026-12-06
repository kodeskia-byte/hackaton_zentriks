"""Un solo httpx.AsyncClient por proceso.

Crear un cliente por llamada cuesta ~0,2 s en Windows (contexto SSL, pool nuevo) y
se notaba en el p95 de la demo. El timeout se pasa en cada request.
"""

import httpx

_client: httpx.AsyncClient | None = None


def shared_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(follow_redirects=False, limits=httpx.Limits(max_connections=64, max_keepalive_connections=32))
    return _client


async def close_client() -> None:
    global _client
    if _client is not None and not _client.is_closed:
        await _client.aclose()
    _client = None
