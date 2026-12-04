from __future__ import annotations

import asyncio
import logging
import numpy as np
from abc import ABC, abstractmethod
from asyncio import AbstractEventLoop
from collections.abc import Callable, Sequence
from concurrent.futures import Future
from dataclasses import dataclass
from threading import Lock, Thread
from typing import TYPE_CHECKING, ClassVar, cast

from ..models.events import DavidiaEvent, SelectionEvent, TaskResult
from ..models.messages import _BasePlotMessage
from ..models.selections import SelectionBase

if TYPE_CHECKING:
    from .plot_server import PlotServer, PlotState

from .tasks_mgr import SimpleTaskManager

DAVIDIA_PLUGINS = "davidia.plugins"

logger = logging.getLogger("main")


class DavidiaPlugin(ABC):
    """Plugin specification for Davidia

    setup.py has:
    setup(
        name="dvd-myplugin",
        install_requires=["davidia"],
        entry_points={"davidia.plugins": ["myplugin = dvd_evtplugins:dvd_myplugin_a"]},
        py_modules=["dvd_evtplugins"],
    )

    pyproject.toml has:
    [project.entry-points."davidia.plugins"]
    myplugin = "dvd_evtplugins:dvd_myplugin_a"

    # name = "module:class"
    """

    name: ClassVar[str]
    """Name of plugin"""

    @abstractmethod
    def description(self) -> str:
        """Return description of plugin"""


@dataclass(frozen=True)
class SourceDataset:
    """Multidimensional source data and coordinates in storage order."""

    values: np.ndarray
    axes: Sequence[np.ndarray | None]
    axis_labels: Sequence[str]


class SourcePlugin(DavidiaPlugin):
    """
    Hooks an external source and pushes data to plot server for a named plot
    """

    server: PlotServer
    plot_id: str
    """name of plot"""

    def _bind(self, server: PlotServer, plot_id: str) -> None:
        """
        Bind plugin
        """
        self.server = server
        self.plot_id = plot_id
        self.loop: AbstractEventLoop | None = None

    @abstractmethod
    def next_data(self) -> _BasePlotMessage | None:
        """
        Return next data
        """

    @abstractmethod
    async def has_next(self) -> bool:
        """
        Return true if has more data
        """

    async def start(self) -> None:
        self.loop = loop = asyncio.new_event_loop()

        def start_loop() -> None:
            asyncio.set_event_loop(loop)
            logger.debug("Looping forever %s", self.name)
            try:
                loop.run_forever()
            finally:
                logger.debug("Closing loop %s", self.name)
                loop.close()

        thd = Thread(target=start_loop, args=())
        thd.start()

        async def loop_task() -> None:
            logger.debug("Starting loop task %s", self.name)
            while True:
                data = self.next_data()
                if data:
                    await self.push_data(data)
                if not await self.has_next():
                    break
            logger.debug("Stopped loop task %s", self.name)

        asyncio.run_coroutine_threadsafe(loop_task(), loop)

    def stop(self) -> None:
        loop = getattr(self, "loop", None)
        if loop is None:
            return
        self.loop = None
        # stop() is called from the server's thread; loop.stop() alone is not
        # thread-safe and would not wake an idle loop, leaving its thread running
        try:
            loop.call_soon_threadsafe(loop.stop)
        except RuntimeError:
            logger.debug("Loop of %s already closed", self.name)

    async def push_data(self, data: _BasePlotMessage) -> None:
        """
        Push data to plot server and send to clients
        """
        await self.server._update_and_add_message(self.plot_id, data, None)
        await self.server.send_next_message()

    def get_dataset(self) -> SourceDataset | None:
        """
        Return the original multidimensional source dataset.

        Source plugins supporting multidimensional event processing
        should override this method.
        """
        return None


class EventPlugin[E: DavidiaEvent](DavidiaPlugin):
    """
    Responds to an event from client
    and can compute data for another plot.
    Should also recompute for new data
    """

    plot_id: str
    state: PlotState

    def _bind(
        self,
        plot_id: str,
        state: PlotState,
        source_getter: Callable[[], SourcePlugin | None],
    ) -> None:
        self.plot_id = plot_id
        self.state = state
        self.source_getter = source_getter

    def _process(self, event: DavidiaEvent) -> TaskResult:
        """Process any event"""
        return self.process(cast(E, event))

    @abstractmethod
    def process(self, event: E) -> TaskResult:
        """Process event"""

    @property
    def source(self) -> SourcePlugin | None:
        return self.source_getter()


class SelectionEventPlugin(EventPlugin):
    """
    Responds to a selection event from client
    and can compute data for another plot.
    Should also recompute for new data
    """

    selection_type: ClassVar[type[SelectionBase]]

    def _process(self, event: DavidiaEvent) -> TaskResult:
        """Process event as create data for a profile"""
        # check if event is a selection
        if not isinstance(event, SelectionEvent):
            raise TypeError(f"Event type must be a selection: {type(event)}")
        return super()._process(event)

    def accepts_selection(
        self,
        selection: SelectionBase,
    ) -> bool:
        return isinstance(
            selection,
            self.selection_type,
        )

    @abstractmethod
    def process(self, event: SelectionEvent) -> TaskResult:
        """Process event"""


class PluginTaskManager(SimpleTaskManager):
    def __init__(self, callback: Callable[[Future[TaskResult]], None], max_workers=None):
        super().__init__(callback, max_workers=max_workers)

        self._task_lock = Lock()
        self._running: set[tuple[SelectionEventPlugin, str]] = set()
        self._pending: dict[
            tuple[SelectionEventPlugin, str],
            SelectionEvent,
        ] = {}

    def _submit_task(
        self,
        key: tuple[SelectionEventPlugin, str],
        hook: SelectionEventPlugin,
        event: SelectionEvent,
    ) -> None:
        future = self.pool.submit(hook._process, event)

        future.add_done_callback(
            lambda completed_future: self._task_finished(
                key,
                hook,
                completed_future,
            )
        )

    def _task_finished(
        self,
        key: tuple[SelectionEventPlugin, str],
        hook: SelectionEventPlugin,
        future: Future[TaskResult],
    ) -> None:
        self.callback(future)

        with self._task_lock:
            next_event = self._pending.pop(key, None)

            if next_event is None:
                self._running.remove(key)
                return

        # There was another selection event during calculation.
        # Only run the latest one.
        self._submit_task(
            key,
            hook,
            next_event,
        )

    def add_task(self, hook: EventPlugin, event: DavidiaEvent) -> None:
        if not isinstance(hook, SelectionEventPlugin):
            super().add_task(hook, event)
            return

        if not isinstance(event, SelectionEvent):
            raise TypeError(f"Event type must be a selection: {type(event)}")

        key = (hook, event.selection.id)

        with self._task_lock:
            if key in self._running:
                # A calculation is already running. Replace the queued
                # event with the latest event for this hook and selection.
                self._pending[key] = event
                return

            self._running.add(key)

        self._submit_task(
            key,
            hook,
            event,
        )
