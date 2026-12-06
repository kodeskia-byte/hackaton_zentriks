"""Varios runs a la vez: el motor acepta hasta el límite y libera el cupo al terminar."""

import asyncio

import pytest

from app.services.runner import ActiveRunError, RunEngine


@pytest.mark.asyncio
async def test_engine_allows_runs_up_to_limit(monkeypatch):
    engine = RunEngine(max_active=2)
    release = asyncio.Event()

    async def fake_execute(run_id: str) -> None:
        await release.wait()
        async with engine.lock:
            engine.active_runs.remove(run_id)
            engine._cancel.pop(run_id, None)

    monkeypatch.setattr(engine, "execute", fake_execute)
    await engine.launch("a")
    await engine.launch("b")
    assert engine.active_runs == ["a", "b"]
    assert engine.active_run_id == "b"
    with pytest.raises(ActiveRunError) as err:
        await engine.launch("c")
    assert "2" in str(err.value)
    await engine.launch("a")  # relanzar el mismo id no ocupa otro cupo
    assert engine.request_cancel("a") is True
    release.set()
    for _ in range(20):
        if not engine.active_runs:
            break
        await asyncio.sleep(0.01)
    assert engine.active_runs == []
    await engine.launch("c")
    assert engine.active_runs == ["c"]
    release.set()
