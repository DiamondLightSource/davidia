"""Tests for dead-client removal, baton-off mode and plot cleanup"""

import asyncio
from concurrent.futures import Future
from unittest.mock import AsyncMock, MagicMock

import numpy as np
import pytest

from davidia.models.events import TaskResult
from davidia.models.messages import ClientConfigMessage, TableData, TableMessage
from davidia.server.fastapi_utils import ws_unpack
from davidia.server.plot_server import PlotServer


def _baton_messages(client):
    """Unpack queued messages that are baton messages"""
    msgs = []
    while not client.queue.empty():
        m = ws_unpack(client.queue.get_nowait())
        if isinstance(m, dict) and "baton" in m:
            msgs.append(m)
    return msgs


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


@pytest.mark.asyncio
async def test_baton_off_every_client_holds_its_own_baton():
    ps = PlotServer(baton_enabled=False)
    pc_a = await ps.add_client("a-plot_0", AsyncMock(), "aaaa0001")
    pc_b = await ps.add_client("b-plot_0", AsyncMock(), "bbbb0001")

    assert ps.has_baton("aaaa0001")
    assert ps.has_baton("bbbb0001")
    assert ps.baton is None

    # add_client sends the first queued message straight away, so check what was sent
    sent_a = [ws_unpack(c.args[0]) for c in pc_a.websocket.send_bytes.await_args_list]
    sent_b = [ws_unpack(c.args[0]) for c in pc_b.websocket.send_bytes.await_args_list]
    batons_a = [m for m in sent_a if "baton" in m] + _baton_messages(pc_a)
    batons_b = [m for m in sent_b if "baton" in m] + _baton_messages(pc_b)
    assert [m["baton"] for m in batons_a] == ["aaaa0001"]
    assert [m["baton"] for m in batons_b] == ["bbbb0001"]

    # a client leaving must not send anyone a baton message (it would take their baton away)
    assert not await ps.remove_client("a-plot_0", pc_a)
    assert _baton_messages(pc_b) == []
    assert ps.has_baton("bbbb0001")


@pytest.mark.asyncio
async def test_baton_on_only_holder_may_edit():
    ps = PlotServer()
    await ps.add_client("plot_0", AsyncMock(), "aaaa0001")
    await ps.add_client("plot_0", AsyncMock(), "bbbb0001")
    assert ps.has_baton("aaaa0001")
    assert not ps.has_baton("bbbb0001")


def _sent_batons(client):
    """Baton holders in baton messages sent or still queued for a client"""
    sent = [ws_unpack(c.args[0]) for c in client.websocket.send_bytes.await_args_list]
    return [m["baton"] for m in sent if isinstance(m, dict) and "baton" in m] + [
        m["baton"] for m in _baton_messages(client)
    ]


@pytest.mark.asyncio
async def test_mixed_modes_shared_plots_keep_baton_explore_plots_do_not():
    ps = PlotServer(cleanup=True, baton_free_prefix="explore-")
    sh_a = await ps.add_client("plot_0", AsyncMock(), "aaaa0001")
    sh_b = await ps.add_client("plot_0", AsyncMock(), "bbbb0001")
    ex_c = await ps.add_client("explore-cccc0001-plot_0", AsyncMock(), "cccc0001")
    ex_d = await ps.add_client("explore-dddd0001-plot_0", AsyncMock(), "dddd0001")

    # shared plots: one baton, held by the first shared client; explore clients aren't in it
    assert ps.baton == "aaaa0001"
    assert ps.uuids == ["aaaa0001", "bbbb0001"]
    assert ps.has_baton("aaaa0001", "plot_0")
    assert not ps.has_baton("bbbb0001", "plot_0")
    assert not ps.has_baton("cccc0001", "plot_0")

    # explore plots: each client is told it holds its own baton and may edit its plot
    assert ps.has_baton("cccc0001", "explore-cccc0001-plot_0")
    assert ps.has_baton("bbbb0001", "explore-bbbb0001-plot_0")
    assert _sent_batons(ex_c) == ["cccc0001"]
    assert _sent_batons(ex_d) == ["dddd0001"]
    assert set(_sent_batons(sh_b)) == {"aaaa0001"}
    _sent_batons(sh_a)  # drain

    # an explore client leaving sends nothing to anyone and doesn't touch the shared baton
    assert not await ps.remove_client("explore-cccc0001-plot_0", ex_c)
    assert ps.baton == "aaaa0001"
    assert _baton_messages(sh_a) == [] and _baton_messages(sh_b) == [] and _baton_messages(ex_d) == []

    # the shared baton holder leaving passes the baton to a shared client, never an explore one
    assert await ps.remove_client("plot_0", sh_a)
    assert ps.baton == "bbbb0001"
    assert ps.uuids == ["bbbb0001"]
    assert _baton_messages(ex_d) == []  # explore clients don't get shared baton messages
    assert [m["baton"] for m in _baton_messages(sh_b)] == ["bbbb0001"]


@pytest.mark.asyncio
async def test_mixed_modes_same_uuid_on_shared_and_explore_plots():
    ps = PlotServer(baton_free_prefix="explore-")
    sh = await ps.add_client("plot_0", AsyncMock(), "aaaa0001")
    ex = await ps.add_client("explore-aaaa0001-plot_0", AsyncMock(), "aaaa0001")
    assert ps.uuids == ["aaaa0001"]

    # leaving the explore plot keeps the shared baton
    assert not await ps.remove_client("explore-aaaa0001-plot_0", ex)
    assert ps.baton == "aaaa0001" and ps.uuids == ["aaaa0001"]

    # leaving the shared plot as well frees it
    await ps.remove_client("plot_0", sh)
    assert ps.baton is None and ps.uuids == []


@pytest.mark.asyncio
async def test_no_prefix_means_every_plot_uses_the_baton():
    ps = PlotServer()
    await ps.add_client("explore-aaaa0001-plot_0", AsyncMock(), "aaaa0001")
    await ps.add_client("explore-bbbb0001-plot_0", AsyncMock(), "bbbb0001")
    assert ps.baton == "aaaa0001"
    assert not ps.has_baton("bbbb0001", "explore-bbbb0001-plot_0")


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
    ps = PlotServer(baton_enabled=False, cleanup=True)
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
