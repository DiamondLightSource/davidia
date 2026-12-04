"""Tests for dead-client removal and plot cleanup"""

import asyncio
from concurrent.futures import Future
from unittest.mock import AsyncMock, MagicMock

import numpy as np
import pytest

from davidia.models.events import TaskResult
from davidia.models.messages import ClientConfigMessage, TableData, TableMessage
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


def _fill_plot_state(ps: PlotServer, plot_id: str):
    source = MagicMock()
    ps.plot_source_hooks[plot_id] = source
    ps.selection_hooks[plot_id].add(MagicMock())
    ps.plot_configs[plot_id] = ClientConfigMessage()
    ps.plot_states[plot_id].new_data_message = b"data"
    ps.last_colour_maps["HM:" + plot_id] = "viridis"  # pyrefly: ignore [bad-assignment]
    ps.dependents[plot_id].add("other")
    ps.dependents["other"].add(plot_id)
    return source


@pytest.mark.asyncio
async def test_cleanup_drops_plot_when_last_client_leaves():
    ps = PlotServer(cleanup=True)
    pc_0 = await ps.add_client("s1-plot_0", AsyncMock(), "s1")
    pc_1 = await ps.add_client("s1-plot_0", AsyncMock(), "s1")
    keep = await ps.add_client("s2-plot_0", AsyncMock(), "s2")
    source = _fill_plot_state(ps, "s1-plot_0")
    other_source = _fill_plot_state(ps, "s2-plot_0")

    await ps.remove_client("s1-plot_0", pc_0)
    assert "s1-plot_0" in ps.plot_states  # one client still there
    source.stop.assert_not_called()

    await ps.remove_client("s1-plot_0", pc_1)
    assert "s1-plot_0" not in ps._clients
    assert "s1-plot_0" not in ps.plot_states
    assert "s1-plot_0" not in ps.plot_source_hooks
    assert "s1-plot_0" not in ps.selection_hooks
    assert "s1-plot_0" not in ps.plot_configs
    assert "HM:s1-plot_0" not in ps.last_colour_maps
    assert "s1-plot_0" not in ps.dependents
    assert "s1-plot_0" not in ps.dependents["other"]
    source.stop.assert_called_once()

    # the other session is untouched
    assert ps._clients["s2-plot_0"] == [keep]
    assert "s2-plot_0" in ps.plot_states
    assert ps.plot_source_hooks["s2-plot_0"] is other_source
    other_source.stop.assert_not_called()


@pytest.mark.asyncio
async def test_no_cleanup_by_default():
    ps = PlotServer()
    pc = await ps.add_client("plot_0", AsyncMock(), "s1")
    source = _fill_plot_state(ps, "plot_0")

    await ps.remove_client("plot_0", pc)
    assert ps.plot_source_hooks["plot_0"] is source
    assert ps.plot_states["plot_0"].new_data_message == b"data"
    source.stop.assert_not_called()


@pytest.mark.parametrize("cleanup", [True, False])
@pytest.mark.asyncio
async def test_late_task_result_for_closed_plot(cleanup):
    ps = PlotServer(cleanup=cleanup)
    pc = await ps.add_client("s1-plot_4", AsyncMock(), "s1")
    await ps.remove_client("s1-plot_4", pc)

    # a selection task finishing after the tab closed
    msg = TableMessage(
        plot_id="s1-plot_4",
        ta_data=TableData(cell_values=np.asarray([[1.0]]), cell_width=160),
    )
    future: Future = Future()
    future.set_result(TaskResult("s1-plot_1", MagicMock(), {"target_plot_id": "s1-plot_4", "plot_msg": msg}))
    ps.task_mgr.callback(future)
    for _ in range(5):
        await asyncio.sleep(0)

    if cleanup:  # must not bring the plot's state back
        assert "s1-plot_4" not in ps.plot_states
    else:  # unchanged behaviour: result kept for the next client
        assert ps.plot_states["s1-plot_4"].current_data is not None
