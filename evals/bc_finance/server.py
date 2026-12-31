"""The real Business Central MCP server over the fake BC server (task 7229)."""

from __future__ import annotations

import contextlib
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "apps" / "connectors" / "tally_bridge"))

from tally_bridge.bc.credentials import BcCredential  # noqa: E402
from tally_bridge.bc.reader import client as bc_client  # noqa: E402
from tally_bridge.bc.tools import build_bc_server  # noqa: E402
from tally_bridge.settings import Settings  # noqa: E402

from evals.bc_finance import day as d  # noqa: E402
from tests.unit.bc_fake_server import INSTANCE, KEY, USER, FakeBc  # noqa: E402


async def _no_wait(seconds: float) -> None:
    return None


@contextlib.contextmanager
def bc_server(day: d.Day) -> Iterator[Any]:
    """A fake BC that holds *day*, and the real tool server over it."""
    fake = FakeBc()
    fake.services.add("VendorLedgerEntries")
    d.install(fake, day)
    fake.start()
    try:
        settings = Settings(
            bc_url=fake.url, bc_instance=INSTANCE, bc_tls="plain", bc_auth="basic",
            allowed_companies=(d.COMPANY,), calls_per_minute=600,
        ).validate()
        client = bc_client.BcClient(
            settings, BcCredential(USER, KEY), sleep=_no_wait, jitter=lambda lo, hi: 1.0
        )
        yield build_bc_server(client, settings)
    finally:
        fake.stop()


@contextlib.contextmanager
def serve_http(server: Any) -> Iterator[str]:
    """Serve *server* on 127.0.0.1 as the program serves it: stateless JSON."""
    import socket
    import threading
    import time

    import uvicorn

    server.settings.stateless_http = True
    server.settings.json_response = True
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    uv = uvicorn.Server(uvicorn.Config(server.streamable_http_app(), log_level="warning"))
    thread = threading.Thread(target=uv.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 20
        while not uv.started:
            if time.monotonic() > deadline or not thread.is_alive():
                raise RuntimeError("the BC server did not start")
            time.sleep(0.02)
        yield f"http://127.0.0.1:{port}"
    finally:
        uv.should_exit = True
        thread.join(timeout=10)
