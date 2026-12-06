"""El cliente HTTP compartido evita crear un httpx.AsyncClient por request (~0.4 s en Windows)."""

import pytest

from app.services.http_client import close_shared_client, shared_client


@pytest.mark.asyncio
async def test_shared_client_is_reused_and_recreated_after_close():
    first = shared_client()
    assert shared_client() is first
    await close_shared_client()
    assert first.is_closed
    second = shared_client()
    assert second is not first and not second.is_closed
    await close_shared_client()
