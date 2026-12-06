"""Bulkhead isolation for outbound LLM calls."""
import asyncio

import pytest

from app.llm.multi_provider import MultiProviderClient


def _bare_client(limit: int) -> MultiProviderClient:
    client = object.__new__(MultiProviderClient)
    client._llm_bulkhead = asyncio.Semaphore(limit)
    client._llm_active = 0
    client._llm_waiting = 0
    return client


@pytest.mark.asyncio
async def test_bulkhead_caps_concurrent_calls():
    client = _bare_client(limit=2)
    running = 0
    peak = 0

    async def work():
        nonlocal running, peak
        async with client._bulkhead_slot("groq"):
            running += 1
            peak = max(peak, running)
            await asyncio.sleep(0.02)
            running -= 1

    await asyncio.gather(*[work() for _ in range(8)])

    assert peak <= 2
    assert client._llm_active == 0
    assert client._llm_waiting == 0


@pytest.mark.asyncio
async def test_bulkhead_releases_slot_on_error():
    client = _bare_client(limit=1)

    with pytest.raises(RuntimeError):
        async with client._bulkhead_slot("groq"):
            raise RuntimeError("provider boom")

    assert client._llm_active == 0
    assert client._llm_waiting == 0

    async with client._bulkhead_slot("groq"):
        assert client._llm_active == 1
    assert client._llm_active == 0


@pytest.mark.asyncio
async def test_waiter_counter_includes_queued_calls():
    client = _bare_client(limit=1)
    holder = asyncio.Event()
    entered = asyncio.Event()

    async def hold():
        async with client._bulkhead_slot("groq"):
            entered.set()
            await holder.wait()

    async def waiter():
        await entered.wait()
        async with client._bulkhead_slot("groq"):
            pass

    tasks = [asyncio.create_task(hold()), asyncio.create_task(waiter())]
    await entered.wait()
    await asyncio.sleep(0)
    assert client._llm_waiting == 1
    holder.set()
    await asyncio.gather(*tasks)
    assert client._llm_waiting == 0
