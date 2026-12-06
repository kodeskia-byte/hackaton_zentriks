"""Cliente HTTP compartido para llamadas salientes frecuentes.

Crear un httpx.AsyncClient por request cuesta ~0.4 s en Windows (arma el contexto SSL),
lo que volvía lento /health (dos sondeos) y sumaba latencia artificial a cada llamada que
pasa por el chaos proxy. Un cliente por event loop: los tests abren un loop por función y
un cliente atado a un loop cerrado fallaría.
"""

from __future__ import annotations

import asyncio

import httpx

_clients: dict[int, tuple[asyncio.AbstractEventLoop, httpx.AsyncClient]] = {}


def shared_client() -> httpx.AsyncClient:
    loop = asyncio.get_running_loop()
    entry = _clients.get(id(loop))
    if entry is None or entry[0] is not loop or entry[1].is_closed:
        # Limpia clientes de loops que ya terminaron.
        for key, (old_loop, _client) in list(_clients.items()):
            if old_loop.is_closed():
                _clients.pop(key, None)
        client = httpx.AsyncClient(follow_redirects=False, limits=httpx.Limits(max_connections=100, max_keepalive_connections=20))
        _clients[id(loop)] = (loop, client)
        return client
    return entry[1]


async def close_shared_client() -> None:
    loop = asyncio.get_running_loop()
    entry = _clients.pop(id(loop), None)
    if entry is not None:
        await entry[1].aclose()
