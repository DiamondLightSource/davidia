"""Tests for dead-client removal"""

from unittest.mock import AsyncMock

import pytest

from davidia.server.plot_server import PlotServer


@pytest.mark.asyncio
async def test_failed_send_marks_client_dead():
    ws = AsyncMock()
    ws.send_bytes.side_effect = RuntimeError("socket closed")
    ps = PlotServer()
    pc = await ps.add_client("plot_0", ws, "dead0001")
    await pc.add_message(b"x")

    assert not await pc.send_next_message()  # must not raise
    assert pc.dead
    assert pc.queue.empty()


@pytest.mark.asyncio
async def test_dead_baton_holder_is_removed_and_baton_passed_on():
    ps = PlotServer()
    ws_dead = AsyncMock()
    pc_dead = await ps.add_client("plot_0", ws_dead, "dead0001")
    pc_live = await ps.add_client("plot_0", AsyncMock(), "live0001")
    assert ps.baton == "dead0001"

    ws_dead.send_bytes.side_effect = RuntimeError("socket closed")
    await pc_dead.add_message(b"x")
    await ps.send_next_message()  # e.g. from the live client's handler: must not raise

    assert ps._clients["plot_0"] == [pc_live]
    assert ps.uuids == ["live0001"]
    assert ps.baton == "live0001"

    # its own handler later sees the disconnect and removes it again: no-op
    assert not await ps.remove_client("plot_0", pc_dead)
    assert ps.baton == "live0001"
