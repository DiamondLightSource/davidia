from __future__ import annotations

import logging
import os
import pathlib
from argparse import SUPPRESS, ArgumentDefaultsHelpFormatter, ArgumentParser

import uvicorn
from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware  # comment this on deployment
from fastapi.openapi.utils import get_openapi
from fastapi.staticfiles import StaticFiles
from pydantic import TypeAdapter

from davidia import __version__
from davidia.models.messages import EndPointMessage
from davidia.models.selections import AnySelection
from davidia.server.benchmarks import BenchmarkParams
from davidia.server.fastapi_utils import message_unpack
from davidia.server.plot_server import PlotServer, handle_client

logger = logging.getLogger("main")


_epta = TypeAdapter(EndPointMessage)

_EP_SCHEMA = _epta.json_schema(
    ref_template="#/components/schemas/{model}", by_alias=True
)
_EP_NESTED_MODELS = _EP_SCHEMA.pop("$defs")


def _add_ws_endpoints(app: FastAPI, prefix=""):
    """
    Create a plot server and add websocket endpoints as
      {prefix}/{uuid}/{plot_id}
      {prefix}/{uuid}/{plot_id}/{depends_on}
    """
    # DVD_BATON=off: no baton on any plot, every client may edit (use with per-client plot IDs)
    # DVD_BATON_FREE_PREFIX=explore-: only plot IDs starting with this have no baton; others share it
    # DVD_CLEANUP=on: drop a plot's state and loaded data when its last client leaves
    baton_enabled = os.getenv("DVD_BATON", "on").lower() != "off"
    baton_free_prefix = os.getenv("DVD_BATON_FREE_PREFIX") or None
    cleanup = os.getenv("DVD_CLEANUP", "off").lower() == "on"
    logger.info(
        "Plot server: baton %s, baton-free plot prefix %s, cleanup %s",
        "on" if baton_enabled else "off",
        repr(baton_free_prefix),
        "on" if cleanup else "off",
    )
    ps = PlotServer(baton_enabled=baton_enabled, cleanup=cleanup, baton_free_prefix=baton_free_prefix)
    setattr(app, "_plot_server", ps)  # noqa: B010

    async def _websocket(
        websocket: WebSocket, uuid: str, plot_id: str, depends_on: str = ""
    ):
        """End point for plot server to web UI communication.

        PlotMessages are passed between client/server
        """
        logger.debug("Client %s for '%s' depends on '%s'", uuid, plot_id, depends_on)
        await websocket.accept()
        await handle_client(ps, plot_id, websocket, uuid, depends_on)

    @app.websocket(prefix + "/{uuid}/{plot_id}")
    async def websocket(websocket: WebSocket, uuid: str, plot_id: str):
        await _websocket(websocket, uuid, plot_id)

    @app.websocket(prefix + "/{uuid}/{plot_id}/{depends_on}")
    async def dependent_websocket(
        websocket: WebSocket, uuid: str, plot_id: str, depends_on: str
    ):
        await _websocket(websocket, uuid, plot_id, depends_on)

    return ps


def _create_ws_app():
    app = FastAPI()
    _add_ws_endpoints(app, "/plot")
    return app


def _create_bare_app(add_benchmark=False, add_cors=True):
    app = _create_ws_app()
    ps = app._plot_server

    if add_cors:
        app.add_middleware(CORSMiddleware, allow_origins=["*"])

    def customize_openapi():
        if app.openapi_schema:
            return app.openapi_schema

        o_schema = get_openapi(
            title="Davidia API", version=__version__, routes=app.routes
        )
        o_schema["components"]["schemas"].update(_EP_NESTED_MODELS)
        app.openapi_schema = o_schema
        return o_schema

    app.openapi = customize_openapi

    @app.post(
        "/push_data",
        openapi_extra={
            "requestBody": {
                "content": {
                    "application/x-yaml": {"schema": _EP_SCHEMA},
                },
                "required": True,
            }
        },
    )
    @message_unpack
    async def push_data(data: EndPointMessage) -> str:
        """
        Push data to plot

        Parameters
        ----------
        data - plot data
        """
        if data is None:
            logger.error("No data posted!")
            return "None"
        await ps.update(data)
        await ps.send_next_message()
        return "data sent"

    @app.put("/clear_data/{plot_id}")
    async def clear_data(plot_id: str) -> str:
        """
        Clear plot with ID

        Parameters
        ----------
        plot_id - ID of plot
        """
        await ps.clear_plots_and_queues(plot_id)
        return "data cleared"

    @app.get("/get_plot_ids")
    def get_plot_ids() -> list[str]:
        """
        Get plot IDs

        Returns
        -------
        List of plot IDs
        """
        return ps.get_plot_ids()

    @app.get("/get_regions/{plot_id}")
    async def get_regions(plot_id: str) -> list[AnySelection]:
        """
        Get regions

        Returns
        -------
        List of regions
        """
        return await ps.get_regions(plot_id)

    if add_benchmark:

        @app.post("/benchmark/{plot_id}")
        async def benchmark(plot_id: str, params: BenchmarkParams) -> str:
            """
            Benchmark davidia
            """
            return await ps.benchmark(plot_id, params)

    return app


def _setup_logger(level=logging.DEBUG):
    ch = logging.StreamHandler()
    ch.setFormatter(
        logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    )
    logger.addHandler(ch)
    logger.setLevel(level)


def add_client_endpoint(app, client_path):
    index_path = client_path / "index.html"
    if index_path.is_file() and os.access(index_path, os.R_OK):
        logger.debug("Adding /client endpoint which uses %s", client_path)
        app.mount("/", StaticFiles(directory=client_path, html=True), name="webui")
    else:
        logger.warning(
            "%s not readable so '/' endpoint will not be available", index_path
        )


def find_client_build():
    dvd_pkg_dir = pathlib.Path(__file__).parent
    # example client packaged
    client_dir = dvd_pkg_dir / "client"
    if client_dir.is_dir():
        return client_dir
    # or developing in source tree
    client_dir = dvd_pkg_dir.parent / "example-client/sdist"
    if client_dir.is_dir():
        return client_dir
    logger.warning(
        "Client directory not found in %s (if developing, then build example app)",
        dvd_pkg_dir,
    )


def create_parser():
    parser = ArgumentParser(
        description="Davidia plot server", formatter_class=ArgumentDefaultsHelpFormatter
    )
    parser.add_argument(
        "-H", "--host", help="Set the host address for server", default="127.0.0.1"
    )
    parser.add_argument(
        "-P", "--port", help="Set the port number for server", type=int, default=80
    )
    return parser


CLIENT_BUILD_PATH = find_client_build()


def add_client_args(parser: ArgumentParser):
    parser.add_argument(
        "-b", "--benchmark", help="Add /benchmark endpoint", action="store_true"
    )
    CLIENT_BUILD_DIR = str(CLIENT_BUILD_PATH)
    parser.add_argument(
        "-c",
        "--client",
        help=f"Add /client endpoint using given build directory (or '{CLIENT_BUILD_DIR}')",
        nargs="?",
        const=CLIENT_BUILD_DIR,
        default=SUPPRESS,
    )
    return parser


def create_app(client_path=CLIENT_BUILD_PATH, benchmark=False):
    _setup_logger()
    app = _create_bare_app(
        benchmark or os.getenv("DVD_BENCHMARK", "off").lower() == "on"
    )
    if client_path and client_path.is_dir():
        add_client_endpoint(app, client_path)
    return app


def run_app(client_path=CLIENT_BUILD_PATH, benchmark=False, host="127.0.0.1", port=80):
    app = create_app(client_path=client_path, benchmark=benchmark)
    uvicorn.run(app, host=host, port=port, log_level="info", access_log=False)


def main():
    parser = create_parser()
    args = add_client_args(parser).parse_args()
    client_path = getattr(args, "client", None)
    run_app(
        client_path=pathlib.Path(client_path) if client_path else None,
        benchmark=args.benchmark,
        host=args.host,
        port=args.port,
    )


def run_ws_app(host="127.0.0.1", port=80):
    _setup_logger(level=logging.INFO)
    app = _create_ws_app()
    uvicorn.run(app, host=host, port=port, log_level="warning", access_log=False)


def ws_main():
    args = create_parser().parse_args()
    run_ws_app(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
