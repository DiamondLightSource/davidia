import atexit
import logging
from asyncio import AbstractEventLoop, Lock, Queue, QueueEmpty, get_running_loop, sleep, to_thread
from collections import defaultdict
from concurrent.futures import CancelledError, Future
from time import time_ns

import numpy as np
from fastapi import WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from ..models.events import SelectionEvent, TaskResult
from ..models.messages import (
    BatonDonateMessage,
    BatonMessage,
    BatonRequestMessage,
    ClearPlotMessage,
    ClearSelectionsMessage,
    ClientConfigMessage,
    ClientLineParametersMessage,
    ClientMessage,
    ClientScatterParametersMessage,
    ClientSelectionMessage,
    ClientStatusMessage,
    ColourMap,
    HeatmapData,
    ImageMessage,
    LineData,
    MultiLineMessage,
    ScatterData,
    ScatterMessage,
    SelectionsMessage,
    StatusType,
    SurfaceData,
    SurfaceMessage,
    _BasePlotMessage,
    _BaseSelectionsMessage,
    _PlotDataMessage,
)
from ..models.parameters import DvDNDArray
from ..models.selections import SelectionBase
from . import benchmarks as _benchmark
from .fastapi_utils import as_model, ws_pack, ws_unpack
from .plugins import PluginTaskManager, SelectionEventPlugin, SourcePlugin
from .plugins_mgr import PluginManager

logger = logging.getLogger("main")

COLOURLIST = [
    "#009e73",  # teal
    "#e69d00",  # orange
    "#56b3e9",  # light blue
    "#f0e442",  # yellow
    "#0072b2",  # blue
    "#d55e00",  # dark orange
    "#cc79a7",  # pink
]


def add_colour_to_lines(line_data: list[LineData]):
    for i, line in enumerate(line_data):
        if not line.line_params.colour:
            line_data[i].line_params.colour = COLOURLIST[i % len(COLOURLIST)]


class PlotClient:
    """A class to represent a Web UI client that plots

    This manages a queue of messages to send to the client
    """

    def __init__(self, websocket: WebSocket, uuid: str, depends_on: str = ""):
        self.depends_on = depends_on
        self.websocket = websocket
        self.uuid = uuid
        self.queue = Queue()
        self.name = ""
        self.dead = False
        """Set when sending fails, so the server can remove this client"""

    async def add_message(self, message: bytes):
        """Add message for client"""
        if self.dead:
            return  # never sent, so don't let the queue grow
        logger.debug("New message being added to client %s with name %s", self.uuid, self.name)
        await self.queue.put(message)

    def clear_queue(self):
        """Clear messages in client queue"""
        q = self.queue
        while not q.empty():
            q.get_nowait()
            q.task_done()

    async def send_next_message(self) -> bool:
        """Send next message in queue to client

        Returns False if the client could not be sent to (it is then marked
        dead). A failure here must not escape: this is often called from
        another client's handler, which would then wrongly treat its own
        (live) client as disconnected.
        """
        if self.dead:
            return False
        try:
            msg = self.queue.get_nowait()
            self.queue.task_done()
            await self.websocket.send_bytes(msg)
        except QueueEmpty:
            logger.debug("Queue for client %s is empty", self.uuid)
        except Exception:
            logger.info("Could not send to client %s (%s): marking it dead", self.name, self.uuid, exc_info=True)
            self.dead = True
            self.clear_queue()
            return False
        return True


def combine_line_messages(
    ml_data_msg: MultiLineMessage, new_points_msg: MultiLineMessage
) -> tuple[MultiLineMessage, MultiLineMessage]:
    """
    Adds indices to data message and appends points to current multi-line
    data message

    Parameters
    ----------
    ml_data_msg : MultiLineMessage
        current data lines
    new_points_msg : MultiLineMessage
        new points to append to current data lines.
    """
    if not new_points_msg.append:
        raise ValueError(f"New data is not marked as append: {new_points_msg}")

    current_lines = ml_data_msg.ml_data
    add_colour_to_lines(new_points_msg.ml_data)
    new_points = new_points_msg.ml_data
    default_indices = current_lines[0].default_indices
    current_lines_len = len(current_lines)
    new_points_len = len(new_points)

    def _append(a: DvDNDArray | None, b: DvDNDArray | None):
        if a is None:
            return b
        if b is None:
            return a
        return np.append(a, b)

    if not default_indices:
        combined_lines = [
            LineData(
                line_params=c.line_params,
                x=_append(c.x, p.x),
                y=np.append(c.y, p.y),
                default_indices=False,
            )
            for c, p in zip(current_lines, new_points)
        ]

        if current_lines_len > new_points_len:
            combined_lines += current_lines[new_points_len:]

        elif new_points_len > current_lines_len:
            combined_lines += new_points[current_lines_len:]

    else:
        indexed_lines = []
        combined_lines = []
        for c, p in zip(current_lines, new_points):
            c_y_size = c.y.size
            total_y_size = c_y_size + p.y.size
            indexed_lines.append(
                LineData(
                    line_params=p.line_params,
                    x=np.arange(
                        c_y_size,
                        total_y_size,
                        dtype=np.min_scalar_type(total_y_size),
                    ),
                    y=p.y,
                    default_indices=True,
                )
            )
            combined_lines.append(
                LineData(
                    line_params=c.line_params,
                    x=_append(
                        c.x,
                        np.arange(
                            c_y_size,
                            total_y_size,
                            dtype=np.min_scalar_type(total_y_size),
                        ),
                    ),
                    y=np.append(c.y, p.y),
                    default_indices=True,
                )
            )
        if current_lines_len > new_points_len:
            combined_lines += current_lines[new_points_len:]

        elif new_points_len > current_lines_len:
            extra_indexed_lines = [
                LineData(
                    line_params=p.line_params,
                    x=np.arange(p.y.size, dtype=np.min_scalar_type(p.y.size)),
                    y=p.y,
                    default_indices=True,
                )
                for p in new_points[current_lines_len:]
            ]
            combined_lines += extra_indexed_lines
            indexed_lines += extra_indexed_lines

        new_points_msg.ml_data = indexed_lines

    return (
        MultiLineMessage(ml_data=combined_lines, plot_config=ml_data_msg.plot_config),
        new_points_msg,
    )


def combine_and_keep_line_messages(ml_data_msg: MultiLineMessage, new_lines: list[LineData]):
    """
    Parameters
    ----------
    ml_data_msg : MultiLineMessage
        current data lines
    new_lines_msg : MultiLineMessage
        new lines to combine with current data lines.
    """
    combined_lines = list(ml_data_msg.ml_data)
    add_colour_to_lines(new_lines)

    current_names = [c.line_params.name for c in combined_lines]
    for n in new_lines:
        name = n.line_params.name
        if name and name in current_names:
            idx = current_names.index(name)
            combined_lines[idx] = n
        else:
            combined_lines.append(n)

    return combined_lines


class PlotState:
    """Class for representing the state of a plot."""

    def __init__(
        self,
        new_data_message=None,
        new_selections_message=None,
        current_data=None,
        current_selections=None,
        new_baton_message=None,
        current_baton=None,
    ):
        self.new_data_message: bytes | None = new_data_message
        self.new_selections_message: bytes | None = new_selections_message
        self.new_baton_message: bytes | None = new_baton_message
        self.current_data: _PlotDataMessage | None = current_data
        self.current_selections: list[SelectionBase] | None = current_selections
        self.current_baton: str | None = current_baton
        self.lock = Lock()

    def clear(self):
        """Clear all current and new data and selections."""
        self.new_data_message = None
        self.new_selections_message = None
        self.current_data = None
        self.current_selections = None


class PlotServer:
    """
    A class used to create a plot server that manages plot clients and messaging

    Attributes
    ----------
    processor : Processor
        The data processor.
    _clients : dict[str, list[PlotClient]]
        A dictionary containing all plot clients per plot ID.
    client_status : StatusType
        The status of the client.
    baton: str | None
        Current baton uuid
    plot_states : dict[str, PlotState] = defaultdict(PlotState)
        A dictionary containing plot states per plot_id
    plot_configs : dict[str, ClientConfigMessage]
        A dictionary containing plot configs per plot_id
    plot_source_hooks: dict[str, SourcePlugin]
        A dictionary containing plot source hooks per plot_id
    client_total : int
        Number of clients added to server
    baton_free_prefix : str | None
        Plot IDs starting with this prefix have no baton: each of their
        clients is told it holds its own baton and may change selections
        and configuration of those plots. Use with per-client plot IDs, so
        clients do not edit each other's plots. Other plot IDs share the
        one baton as usual. None: every plot uses the baton; "": no plot does
    cleanup : bool
        If True, all state of a plot ID (data, selections, configuration,
        source and event plugins) is dropped when its last client leaves
    """

    def __init__(self, baton_enabled: bool = True, cleanup: bool = False, baton_free_prefix: str | None = None):
        """
        Parameters
        ----------
        baton_enabled : bool
            If False, no plot uses the baton (same as baton_free_prefix="")
        cleanup : bool
            Drop a plot's state when its last client leaves
        baton_free_prefix : str | None
            Plot IDs starting with this prefix do not use the baton
        """
        self.baton_free_prefix = "" if not baton_enabled else baton_free_prefix
        self.cleanup = cleanup
        self.loop: AbstractEventLoop | None = None
        self._clients: dict[str, list[PlotClient]] = defaultdict(list)
        self.client_status: StatusType = StatusType.busy
        self.uuids: list[str] = []
        self.baton: str | None = None
        self.plot_states: dict[str, PlotState] = defaultdict(PlotState)
        self.plot_configs: dict[str, ClientConfigMessage] = {}
        self.plot_source_hooks: dict[str, SourcePlugin] = {}
        self.selection_hooks: dict[str, set[SelectionEventPlugin]] = defaultdict(set)

        self.client_total = 0
        self.last_colour_maps: dict[str, ColourMap] = defaultdict(lambda: ColourMap.Greys)
        self.plugins_mgr = PluginManager()
        self.dependents: dict[str, set[str]] = defaultdict(set)  # map per plot ID its dependent plot IDs

        def task_callback(
            future: Future[TaskResult],
        ) -> None:
            """Handle results from the plugin task manager."""
            loop = self.get_loop()

            if loop is None:
                return

            try:
                result = future.result()
            except CancelledError:
                logger.info(
                    "Task was cancelled",
                    exc_info=True,
                )
                return
            except Exception:
                logger.exception("Task raised an exception")
                return

            msg = result.result.get("plot_msg")

            if msg is None:
                return

            assert isinstance(msg, _BasePlotMessage)

            async def apply_result() -> None:
                target_plot_id = result.result.get("target_plot_id")

                if target_plot_id is not None:
                    target_ids = [target_plot_id]
                else:
                    target_ids = list(self.dependents.get(result.plot_id, ()))

                for target_id in target_ids:
                    if self.cleanup and not self._clients.get(target_id):
                        # plot was cleaned up while the task ran: don't recreate its state
                        continue
                    await self._update_and_add_message(
                        target_id,
                        msg,
                        None,
                    )

                await self.send_next_message()

            loop.call_soon_threadsafe(lambda: loop.create_task(apply_result()))

        self.task_mgr = PluginTaskManager(task_callback)

    def get_loop(self) -> AbstractEventLoop | None:
        return self.loop

    def set_loop(self):
        self.loop = get_running_loop()

    async def add_client(self, plot_id: str, websocket: WebSocket, uuid: str, depends_on: str = "") -> PlotClient:
        """Add a client given by a plot ID, uuid and websocket
        Parameters
        ----------
        plot_id : str
        websocket: WebSocket
        uuid: str
        depends_on: str

        Returns the added client
        """
        self.set_loop()

        client = PlotClient(websocket, uuid, depends_on)
        client.name = f"{plot_id}:{self.client_total}"
        self.client_total += 1
        self._clients[plot_id].append(client)
        if depends_on:
            if depends_on == plot_id:
                logger.warning("Ignoring depends_on set to itself: %s", depends_on)
            else:
                deps = self.dependents[depends_on]
                if plot_id in deps:
                    logger.warning(
                        "Ignoring depends_on as %s has been added to %s",
                        plot_id,
                        depends_on,
                    )
                else:
                    deps.add(plot_id)

        if plot_id in self.plot_states:
            plot_state = self.plot_states[plot_id]
            async with plot_state.lock:
                if plot_state.new_data_message:
                    await client.add_message(plot_state.new_data_message)
                if plot_state.new_selections_message:
                    await client.add_message(plot_state.new_selections_message)

        if self.baton_free(plot_id):
            # every client of this plot holds its own baton
            msg = ws_pack(BatonMessage(baton=uuid, uuids=[uuid]))
            if msg is not None:
                await client.add_message(msg)
            await self.send_next_message()
            return client

        # uuids lists only clients of plots that share the baton
        if new_baton := uuid not in self.uuids:
            self.uuids.append(uuid)

        if not self.baton:
            self.baton = uuid
            logger.info("Baton updated to %s", self.baton)

        if new_baton:
            await self.update_baton()
            await self.send_next_message()
        return client

    @property
    def baton_enabled(self) -> bool:
        """False if no plot uses the baton"""
        return self.baton_free_prefix != ""

    def baton_free(self, plot_id: str) -> bool:
        """True if the plot does not use the baton: each client holds its own"""
        return self.baton_free_prefix is not None and plot_id.startswith(self.baton_free_prefix)

    def has_baton(self, uuid: str, plot_id: str | None = None) -> bool:
        """True if client with given uuid may change selections and configuration
        of the given plot (or of every plot, if no plot ID is given)"""
        if plot_id is None:
            return not self.baton_enabled or uuid == self.baton
        return self.baton_free(plot_id) or uuid == self.baton

    def _uses_baton(self, uuid: str) -> bool:
        """True if the uuid has a client on any plot that shares the baton"""
        return any(c.uuid == uuid for p, cl in self._clients.items() if not self.baton_free(p) for c in cl)

    async def update_baton(self):
        """Updates plot state and sends messages for new baton"""
        if not self.baton_enabled:
            return
        processed_msg = BatonMessage(baton=self.baton, uuids=self.uuids)
        logger.debug("Baton updated: %s", processed_msg)
        for p, cl in self._clients.items():
            if self.baton_free(p):
                continue
            msg = await self.update_plot_states_with_message(p, processed_msg)
            if msg is None:
                continue
            for c in cl:
                await c.add_message(msg)

    async def remove_client(self, plot_id: str, client: PlotClient) -> bool:
        """Remove a client given by a plot ID and client
        Parameters
        ----------
        plot_id : str
        client : PlotClient

        Returns
        -------
        True if messages updated
        """
        clients = self._clients.get(plot_id)
        if clients is None or client not in clients:
            # already removed, e.g. marked dead when a send failed and then
            # removed again when its handler saw the disconnect
            logger.debug("Client %s already removed from %s", client.name, plot_id)
            return False
        clients.remove(client)
        client.dead = True

        if self.cleanup and not clients:
            await self.cleanup_plot(plot_id)

        if self.baton_free(plot_id):
            return False

        uuid = client.uuid
        if self._uses_baton(uuid):
            return False

        if uuid in self.uuids:
            self.uuids.remove(uuid)
        else:
            logger.error("Uuid %s not in uuids %s", client.uuid, self.uuids)

        if self.uuids:
            if self.baton == client.uuid:
                self.baton = self.uuids[0]
            await self.update_baton()
            return True

        self.baton = None
        return False

    async def send_baton_approval_request(self, message: BatonRequestMessage) -> None:
        """Sends message to current baton holder to request baton
        Parameters
        ----------
        message : BatonRequestMessage
        """
        requester = message.requester
        if self.baton is None:
            logger.warning("Ignoring baton request as client does not have baton")
        elif requester in self.uuids:
            processed_msg = BatonRequestMessage(requester=requester)
            logger.debug("Baton requested for %s", requester)
            msg = ws_pack(processed_msg)
            if msg is not None:
                for c in self.clients_with_uuid(self.baton):
                    await c.add_message(msg)
            await self.send_next_message()
        else:
            logger.warning("Ignoring baton request by unknown %s", requester)

    async def take_baton(self, message: BatonDonateMessage) -> bool:
        """Updates baton and sends new baton messages
        Parameters
        ----------
        message : BatonDonateMessage

        Returns
        -------
        True if messages updated
        """
        if not self.baton_enabled:
            logger.debug("Ignoring baton donation as baton is disabled")
            return False
        uuid = message.receiver
        if uuid in self.uuids:
            self.baton = uuid
            logger.debug("Baton approved for %s", uuid)
            await self.update_baton()
            return True

        logger.warning("Ignoring baton request by unknown %s", uuid)
        return False

    def clients_available(self) -> bool:
        """Return True if any clients are available"""
        for cl in self._clients.values():
            if any(cl):
                return True
        return False

    def get_plot_ids(self) -> list[str]:
        """Get plot IDs
        Returns sorted list of plot IDs in all plot clients
        """
        return sorted(self._clients.keys())

    async def clear_plot_states(self, plot_id: str):
        """
        Clears plot_states for a given plot ID

        Parameters
        ----------
        plot_id : str
            ID of plot to clear
        """
        if plot_id in self.plot_states:
            plot_state = self.plot_states[plot_id]
            async with plot_state.lock:
                plot_state.clear()

    async def cleanup_plot(self, plot_id: str):
        """
        Drops all state held for a plot ID: stops and releases its source
        plugin (and so its loaded data), its event plugins, data, selections,
        configuration and dependency links

        Parameters
        ----------
        plot_id : str
            ID of plot to clean up
        """
        logger.info("Cleaning up plot %s: no clients left", plot_id)
        self._clients.pop(plot_id, None)

        source_hook = self.plot_source_hooks.pop(plot_id, None)
        if source_hook is not None:
            source_hook.stop()
            try:
                atexit.unregister(source_hook.stop)
            except Exception:
                logger.debug("Source stop callback was not registered", exc_info=True)

        self.selection_hooks.pop(plot_id, None)
        self.plot_configs.pop(plot_id, None)
        self.plot_states.pop(plot_id, None)
        for prefix in ("HM:", "SC:", "SU:"):
            self.last_colour_maps.pop(prefix + plot_id, None)

        self.dependents.pop(plot_id, None)
        for deps in self.dependents.values():
            deps.discard(plot_id)

    async def remove_dead_clients(self) -> bool:
        """Removes clients whose sockets failed. Returns True if baton messages were updated"""
        updated = False
        for plot_id, cl in list(self._clients.items()):
            for c in [c for c in cl if c.dead]:
                logger.info("Removing dead client %s (%s)", c.name, c.uuid)
                updated |= await self.remove_client(plot_id, c)
        return updated

    async def get_regions(self, plot_id: str) -> list[SelectionBase]:
        """
        Get regions for a given plot ID

        Parameters
        ----------
        plot_id : str

        Returns list of regions from given plot ID
        """
        plot_state = self.plot_states[plot_id]
        async with plot_state.lock:
            cs = plot_state.current_selections
            return [] if cs is None else list(cs)

    async def clear_queues(self, plot_id: str):
        """
        Clears current data, selections and queues for a given plot ID

        Parameters
        ----------
        plot_id : str
            ID of plot to clear
        """
        await self.clear_plot_states(plot_id)
        for c in self._clients[plot_id]:
            c.clear_queue()

    async def clear_plots(self, plot_id: str):
        """
        Sends message to clear plot to clients for a given plot_id

        Parameters
        ----------
        plot_id : str
            ID of plot to which to send data message.
        """
        msg = ws_pack(ClearPlotMessage(plot_id=plot_id))
        if msg is not None:
            for c in self._clients[plot_id]:
                await c.add_message(msg)
        await self.send_next_message()

    async def clear_plots_and_queues(self, plot_id: str):
        """
        Clears queues and sends message to clear plots to clients
        for a given plot_id

        Parameters
        ----------
        plot_id : str
            ID of plot to which to send data message.
        """
        await self.clear_queues(plot_id)
        await self.clear_plots(plot_id)

    async def benchmark(self, plot_id: str, params: _benchmark.BenchmarkParams) -> str:
        b = getattr(_benchmark, params.plot_type, None)
        if b is None:
            return f"Benchmark type not supported: {params.plot_type}"

        start = -1
        pause = params.pause
        for _ in range(params.iterations):
            for msg in b(params.params):
                msg = ws_pack(msg)
                if msg is None:
                    continue
                for c in self._clients[plot_id]:
                    await c.add_message(msg)
                await self.send_next_message()
                if start == -1:
                    await sleep(1)  # allow more time to setup plot
                    start = time_ns()
                else:
                    await sleep(pause)

        return f"Finished in {int((time_ns() - start) / 1000000)}ms"

    async def send_next_message(self):
        """Sends the next response on the response list and updates the client status"""
        if self.clients_available():
            self.client_status = StatusType.busy
            any_dead = False
            for cl in list(self._clients.values()):
                for c in list(cl):
                    if not await c.send_next_message():
                        any_dead = True
            if any_dead and await self.remove_dead_clients():
                # baton passed on: send the new baton messages
                for cl in list(self._clients.values()):
                    for c in list(cl):
                        await c.send_next_message()

    def convert_line_params_to_data_message(self, plot_id: str, line_params: ClientLineParametersMessage) -> MultiLineMessage:
        """
        Creates new MultiLineMessage from existing line data and new parameters

        Parameters
        ----------
        plot_id: str
            id of plot for which to update data
        line_param_msg : ClientLineParametersMessage
            line with updates parameters.
        """

        ml_data_msg = self.plot_states[plot_id].current_data
        if not isinstance(ml_data_msg, MultiLineMessage):
            raise TypeError(f"Wrong type of message given: MultiLineMessage expected: {type(ml_data_msg)}")

        current_lines = ml_data_msg.ml_data
        modified_line_params = line_params.line_params
        updated_lines = []
        key_found = False

        for line in current_lines:
            if not key_found and line.key == line_params.key:
                updated_line = LineData(
                    key=line.key,
                    line_params=modified_line_params,
                    x=line.x,
                    y=line.y,
                    default_indices=line.default_indices,
                )
                updated_lines.append(updated_line)
                key_found = True
            else:
                updated_lines.append(line)

        if not key_found:
            raise ValueError(f"No line with key {line_params.key} found in current line data {current_lines}")

        add_colour_to_lines(updated_lines)

        return MultiLineMessage(ml_data=updated_lines, plot_config=ml_data_msg.plot_config)

    def convert_scatter_params_to_data_message(
        self, plot_id: str, scatter_params: ClientScatterParametersMessage
    ) -> ScatterMessage:
        """
        Creates new ScatterMessage from existing scatter data and new parameters

        Parameters
        ----------
        plot_id: str
            id of plot for which to update data
        scatter_param_msg : ClientScatterParametersMessage
            scatter data parameters.
        """

        sc_data_msg = self.plot_states[plot_id].current_data
        if not isinstance(sc_data_msg, ScatterMessage):
            raise TypeError(f"Wrong type of message given: ScatterMessage expected: {type(sc_data_msg)}")

        sc_data = sc_data_msg.sc_data

        updated_data = ScatterData(
            x=sc_data.x,
            y=sc_data.y,
            point_values=sc_data.point_values,
            domain=sc_data.domain,
            colour_map=sc_data.colour_map,
            point_size=scatter_params.point_size,
        )

        return ScatterMessage(sc_data=updated_data, plot_config=sc_data_msg.plot_config)

    async def update_plot_states_with_message(
        self,
        plot_id: str,
        msg: _BaseSelectionsMessage
        | _PlotDataMessage
        | BatonMessage
        | ClientSelectionMessage
        | ClientLineParametersMessage
        | ClientScatterParametersMessage,
    ) -> bytes | None:
        """Indexes and combines line messages if needed and updates plot states

        Parameters
        ----------
        plot_id: str
            id of plot to update
        msg : _BaseSelectionsMessage | _PlotDataMessage | BatonMessage | ClientSelectionMessage |
         ClientLineParametersMessage | ClientScatterParametersMessage
            A message for plot states.
        """
        plot_state = self.plot_states[plot_id]
        new_msg = None
        logger.debug("Updating plot state with %s", type(msg))
        add_new_task = False
        async with plot_state.lock:
            match msg:
                case BatonMessage():
                    plot_state.current_baton = msg.baton
                    new_msg = plot_state.new_baton_message = ws_pack(msg)

                case SelectionsMessage():
                    if msg.update:
                        current = plot_state.current_selections
                        if current is None:
                            current = plot_state.current_selections = []
                        extra = []
                        for u in msg.set_selections:
                            uid = u.id
                            for i, c in enumerate(current):
                                if uid == c.id:
                                    current[i] = u
                                    break
                            else:
                                extra.append(u)
                        current.extend(extra)
                        plot_state.new_selections_message = ws_pack(SelectionsMessage(set_selections=current))
                        logger.debug("Updated selections for %s: %s", plot_id, current)
                        new_msg = ws_pack(msg)
                        add_new_task = True
                    else:
                        plot_state.current_selections = msg.set_selections
                        new_msg = plot_state.new_selections_message = ws_pack(msg)

                case ClientLineParametersMessage():
                    msg = plot_state.current_data = self.convert_line_params_to_data_message(plot_id, msg)
                    new_msg = plot_state.new_data_message = ws_pack(msg)

                case ClientScatterParametersMessage():
                    msg = plot_state.current_data = self.convert_scatter_params_to_data_message(plot_id, msg)
                    new_msg = plot_state.new_data_message = ws_pack(msg)

                case ClearSelectionsMessage():
                    ids = msg.selection_ids
                    current = plot_state.current_selections
                    if current is None:
                        return
                    if len(ids) == 0:
                        current.clear()
                    else:
                        for s in current:
                            if s.id in ids:
                                current.remove(s)
                    plot_state.new_selections_message = ws_pack(SelectionsMessage(set_selections=current))
                    new_msg = ws_pack(msg)

                case MultiLineMessage():
                    if any(not isinstance(d, LineData) for d in msg.ml_data):
                        logger.warning("Not all line data!")

                    data = [LineData.model_validate(d) if not isinstance(d, LineData) else d for d in msg.ml_data]
                    msg.ml_data = check_line_names(data)
                    if msg.keep and isinstance(plot_state.current_data, MultiLineMessage):
                        msg.ml_data = combine_and_keep_line_messages(plot_state.current_data, msg.ml_data)

                    if msg.append:
                        if isinstance(plot_state.current_data, MultiLineMessage):
                            combined_msgs, indexed_append_msgs = combine_line_messages(plot_state.current_data, msg)
                            plot_state.current_data = combined_msgs
                            plot_state.new_data_message = ws_pack(combined_msgs)
                            msg = indexed_append_msgs
                        else:
                            add_default_indices(msg)
                            add_colour_to_lines(msg.ml_data)
                    else:
                        add_indices(msg)
                        add_colour_to_lines(msg.ml_data)

                    plot_state.current_data = msg
                    new_msg = plot_state.new_data_message = ws_pack(msg)
                    add_new_task = True

                # pyrefly: ignore [unreachable-match-case]
                case _PlotDataMessage():

                    def check_cm(
                        cm_id: str,
                        data: HeatmapData | ScatterData | SurfaceData,
                    ):
                        if data.colour_map:
                            self.last_colour_maps[cm_id] = data.colour_map
                        else:
                            data.colour_map = self.last_colour_maps[cm_id]

                    if isinstance(msg, ImageMessage) and isinstance(
                        msg.im_data,
                        HeatmapData,
                    ):
                        check_cm(
                            "HM:" + plot_id,
                            msg.im_data,
                        )
                    elif isinstance(msg, ScatterMessage):
                        check_cm(
                            "SC:" + plot_id,
                            msg.sc_data,
                        )
                    elif isinstance(msg, SurfaceMessage):
                        check_cm(
                            "SU:" + plot_id,
                            msg.su_data,
                        )

                    plot_state.current_data = msg
                    new_msg = plot_state.new_data_message = ws_pack(msg)

                    self._add_data_change_selection_tasks(plot_id)

                    add_new_task = False

                case _:
                    logger.warning("Did not handle update of %s", msg)
                    new_msg = None

            if add_new_task:
                self._add_selection_tasks(plot_id)

        return new_msg

    def _add_selection_tasks(
        self,
        plot_id: str,
    ) -> None:
        plot_state = self.plot_states[plot_id]

        if not plot_state.current_selections:
            return

        for hook in self.selection_hooks[plot_id]:
            for selection in plot_state.current_selections:
                if hook.accepts_selection(selection):
                    self.task_mgr.add_task(
                        hook,
                        SelectionEvent(
                            selection=selection,
                        ),
                    )

    def _add_data_change_selection_tasks(
        self,
        plot_id: str,
    ) -> None:
        plot_state = self.plot_states[plot_id]

        if not plot_state.current_selections:
            return

        for hook in self.selection_hooks[plot_id]:
            if not getattr(
                hook,
                "rerun_on_data_change",
                False,
            ):
                continue

            for selection in plot_state.current_selections:
                if hook.accepts_selection(selection):
                    self.task_mgr.add_task(
                        hook,
                        SelectionEvent(
                            selection=selection,
                        ),
                    )

    async def update(self, msg: _BasePlotMessage):
        """Processes any plot message into a client message and adds that to any client

        Parameters
        ----------
        msg : _BasePlotMessage
            A client message for processing.
        """
        await self._update_and_add_message(msg.plot_id, msg, None)

    async def _update_and_add_message(self, plot_id: str, processed_msg, omit_client: PlotClient | None):
        new_msg = await self.update_plot_states_with_message(plot_id, processed_msg)
        if new_msg is not None:
            for c in self._clients.get(plot_id, ()):
                if c is not omit_client:
                    await c.add_message(new_msg)

    async def process_client_message(self, plot_id: str, msg: ClientMessage, omit_client: PlotClient | None = None):
        """Processes ClientMessage into a client message and adds that to any client

        Parameters
        ----------
        plot_id: str
            id of plot to prepare client for
        msg : ClientMessage
            A client message for processing.
        """
        logger.debug("prepare_client %s: %s", type(msg), msg)
        match msg:
            case ClientSelectionMessage():
                processed_msg = SelectionsMessage(update=True, set_selections=[msg.selection])
            case ClientLineParametersMessage() | ClientScatterParametersMessage() | ClearSelectionsMessage():
                processed_msg = msg
            case _:
                raise ValueError(f"Client message unknown type: {type(msg)}")

        await self._update_and_add_message(plot_id, processed_msg, omit_client)

    def clients_with_uuid(self, uuid: str):
        return (c for cl in self._clients.values() for c in cl if c.uuid == uuid)

    async def set_client_config(
        self,
        plot_id: str,
        config: ClientConfigMessage,
    ):
        old_config = self.plot_configs.get(plot_id)

        if old_config is not None and old_config == config:
            return

        self.plot_configs[plot_id] = config

        old_src = old_config.source if old_config is not None else None
        src = config.source
        old_hook = self.plot_source_hooks.get(plot_id)

        # A newly configured source is started only after event
        # hooks have been registered.
        source_to_start: SourcePlugin | None = None

        if old_hook and old_src and src and old_src.model_dump(exclude={"activate"}) == src.model_dump(exclude={"activate"}):
            logger.debug(
                "Hook activate toggled for '%s': %s",
                src.plugin,
                src,
            )

            if src.activate:
                atexit.register(old_hook.stop)
                await old_hook.start()
            else:
                old_hook.stop()

                try:
                    atexit.unregister(old_hook.stop)
                except Exception:
                    logger.debug(
                        "Source stop callback was not registered",
                        exc_info=True,
                    )

            return

        if src:
            if old_hook is not None:
                old_hook.stop()

                try:
                    atexit.unregister(old_hook.stop)
                except Exception:
                    logger.debug(
                        "Source stop callback was not registered",
                        exc_info=True,
                    )

            plugin = self.plugins_mgr.get_source_plugin(src.plugin)

            if plugin is None:
                logger.warning(
                    "Source plugin '%s' unknown",
                    src.plugin,
                )
            else:
                src_args = src.model_dump(exclude={"plugin", "activate"})

                logger.debug(
                    "Source args for %s: %s",
                    plugin,
                    src_args,
                )

                # Creating a source may read a large file: do it in a worker
                # thread so other clients' websockets are not stalled meanwhile
                source_hook = await to_thread(plugin, **src_args)

                if self.cleanup and not self._clients.get(plot_id):
                    logger.info("Plot %s was cleaned up while its source loaded: discarding it", plot_id)
                    return
                if self.plot_configs.get(plot_id) is not config:
                    logger.info("Plot %s was reconfigured while its source loaded: discarding it", plot_id)
                    return

                self.plot_source_hooks[plot_id] = source_hook

                source_hook._bind(
                    self,
                    plot_id,
                )

                atexit.register(source_hook.stop)

                if src.activate:
                    source_to_start = source_hook

        old_events = old_config.events if old_config and old_config.events is not None else []
        events = config.events if config.events is not None else []

        for evt in events:
            if evt in old_events:
                continue

            plugin = self.plugins_mgr.get_event_plugin(evt.plugin)

            if plugin is None:
                logger.warning(
                    "Event plugin '%s' unknown",
                    evt.plugin,
                )
                continue

            event_hook = plugin(**evt.model_dump(exclude={"plugin"}))

            source_plot_id = getattr(
                event_hook,
                "source_plot_id",
                plot_id,
            )

            event_hook._bind(
                plot_id,
                self.plot_states[plot_id],
                lambda source_plot_id=source_plot_id: self.plot_source_hooks.get(source_plot_id),
            )

            if isinstance(
                event_hook,
                SelectionEventPlugin,
            ):
                self.selection_hooks[plot_id].add(event_hook)
                self._add_selection_tasks(plot_id)
            else:
                logger.warning(
                    "Event plugin '%s' not currently used",
                    evt.plugin,
                )

        # Start the source after all event hooks for the plot
        # have been registered.
        if source_to_start is not None:
            await source_to_start.start()


async def handle_client(server: PlotServer, plot_id: str, socket: WebSocket, uuid: str, depends_on: str = ""):
    client = await server.add_client(plot_id, socket, uuid, depends_on)
    initialize = True
    try:
        while True:
            update_all = False
            raw_message = await socket.receive()
            if raw_message["type"] == "websocket.disconnect":
                logger.debug("Websocket disconnected: %s:%s", client.name, client.uuid)
                update_all = await server.remove_client(plot_id, client)
                break

            message = ws_unpack(raw_message["bytes"])
            try:
                received_message = as_model(message)
            except ValidationError:
                logger.warning(
                    "Ignoring message which may be corrupted: %s",
                    message,
                    exc_info=True,
                )
                continue

            match received_message:
                case ClientConfigMessage():
                    if server.has_baton(uuid, plot_id):
                        await server.set_client_config(plot_id, received_message)
                    else:
                        logger.warning(
                            "Ignoring configuration received from non-baton holder: %s",
                            uuid,
                        )

                case ClientStatusMessage():
                    status = received_message.status
                    if status == StatusType.ready:
                        if initialize:
                            await client.send_next_message()
                            await client.send_next_message()  # in case there are selections

                            initialize = False
                        else:
                            server.client_status = StatusType.ready
                        update_all = True
                    elif status == StatusType.closing:
                        logger.info("Websocket closing for %s:%s", client.name, client.uuid)
                        update_all = await server.remove_client(plot_id, client)
                case BatonRequestMessage():
                    await server.send_baton_approval_request(received_message)
                case BatonDonateMessage():
                    if uuid == server.baton:
                        update_all = await server.take_baton(received_message)
                    else:
                        logger.warning("Baton approval received from non-baton holder")
                case None:
                    logger.warning(
                        "Unparseable message from %s for %s: msg=%s\nraw=%s",
                        uuid,
                        plot_id,
                        message,
                        raw_message,
                    )
                    update_all = False
                case _:
                    omit = None

                    logger.debug(
                        "Got from %s from client %s: %s",
                        plot_id,
                        client.uuid,
                        received_message,
                    )
                    is_valid = received_message is not None and server.has_baton(client.uuid, plot_id)
                    if is_valid:
                        omit = client  # omit originating client
                    else:
                        logger.error(
                            "Selection change requested from client %s without baton",
                            client.uuid,
                        )

                    if is_valid:
                        try:
                            assert isinstance(
                                received_message,
                                ClientMessage | ClientConfigMessage,
                            )
                            await server.process_client_message(plot_id, received_message, omit_client=omit)

                        except Exception:
                            logger.warning(
                                "Failed with message type: %s",
                                received_message,
                                exc_info=True,
                            )

                        update_all = True

            if update_all:
                await server.send_next_message()

    except WebSocketDisconnect:
        logger.exception("Websocket disconnected: %s:%s", client.name, client.uuid)
        update_all = await server.remove_client(plot_id, client)

    if update_all:
        await server.send_next_message()


def check_line_names(lines: list[LineData]) -> list[LineData]:
    """Autonames lines that do not have names"""
    used_names = {line.line_params.name for line in lines if line.line_params.name}
    index = 0
    for line in lines:
        if not line.line_params.name:
            new_name = f"Line {index}"
            index += 1
            while new_name in used_names:
                new_name = f"Line {index}"
                index += 1
            line.line_params.name = new_name
            used_names.add(new_name)
    return lines


def add_indices(msg: MultiLineMessage) -> None:
    """Adds default indices to a multiline message if default indices flag
    is True

    Parameters
    ----------
    msg : MultiLineMessage
        A multi-line data message to which to add indices.
    """
    if msg.ml_data[0].default_indices:
        for m in msg.ml_data:
            m.x = np.arange(m.y.size, dtype=np.min_scalar_type(m.y.size))


def add_default_indices(
    msg: MultiLineMessage,
) -> None:
    """Adds default indices if any default indices flag is True

    Parameters
    ----------
    msg : MultiLineMessage
        A multiline message to add default indices
    """
    default_indices = any(a.default_indices for a in msg.ml_data)
    if default_indices:
        for m in msg.ml_data:
            m.x = np.arange(m.y.size, dtype=np.min_scalar_type(m.y.size))
            m.default_indices = True
