"""The status file that the service writes and the tray icon reads (TLY-3).

``status.json`` holds the time of the write, ``tally_up`` and the link mode
(``off``, ``not_linked``, ``waiting_approval``, ``waiting_confirm``,
``linked`` or ``disconnected``). CONN-2 adds the connector ``kind``, such as
``tally``, so the tray names the right local system. It holds no secret, no
token, no company name and no address, so any signed-in user may read it.

``state_of`` is the one rule that turns the file into the state of the icon.
It is a pure function, so a test on Linux covers it.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tally_bridge.plugins import catalog

log = logging.getLogger("tally_bridge.tray")

STATUS_FILE = "status.json"
#: The service writes this often. With the icon's poll of 2 s, a stale file
#: shows as Not connected within 7 + 2 = 9 s (the 10 s line of TLY-3).
#: A probe of Tally that takes longer than PROBE_S counts as closed.
WRITE_EVERY_S = 3.0
#: A file older than this means that the service is not running.
FRESH_S = 7.0
PROBE_S = 2.0

CONNECTED = "connected"
TALLY_CLOSED = "tally_closed"
NOT_CONNECTED = "not_connected"
STATES = (CONNECTED, TALLY_CLOSED, NOT_CONNECTED)

#: Link modes (``transport/link/controller.py``). ``off`` is address mode: the
#: program is reached through the customer's tunnel, with no link to pair.
LINK_OK = frozenset({"off", "linked"})


def snapshot(
    tally_up: bool, link_mode: str, now: datetime | None = None, kind: str | None = None
) -> dict[str, Any]:
    """The content of the file. Only these facts, never a secret. ``tally_up``
    is the state of the local system of the kind, under its old name."""
    at = (now or datetime.now(UTC)).astimezone(UTC)
    out: dict[str, Any] = {
        "v": 1,
        "at": at.isoformat(timespec="seconds"),
        "tally_up": tally_up,
        "link": link_mode,
    }
    if kind is not None:
        out["kind"] = kind
    return out


def closed_words(status: dict[str, Any] | None) -> str:
    """CONN-2: the words of ``TALLY_CLOSED`` for the kind of *status*. A file
    with no kind gives "TallyPrime is closed"."""
    return catalog.closed_words(status.get("kind") if isinstance(status, dict) else None)


def state_of(status: dict[str, Any] | None, now: datetime | None = None) -> str:
    """One of ``STATES``. A missing, unreadable or old file is Not connected.

    The order matters: a program that is not linked is Not connected, even
    when TallyPrime is closed, because the first thing to fix is the link."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    if not isinstance(status, dict) or status.get("v") != 1:
        return NOT_CONNECTED
    try:
        at = datetime.fromisoformat(str(status["at"]))
    except (KeyError, ValueError):
        return NOT_CONNECTED
    if at.tzinfo is None:
        return NOT_CONNECTED
    age = (now - at).total_seconds()
    if age > FRESH_S or age < -FRESH_S:
        return NOT_CONNECTED
    if status.get("link") not in LINK_OK:
        return NOT_CONNECTED
    return CONNECTED if status.get("tally_up") is True else TALLY_CLOSED


def read_status(path: Path) -> dict[str, Any] | None:
    """The file as a dict, or None when it is missing or unreadable."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def write_status(path: Path, payload: dict[str, Any]) -> None:
    """Write the file in one step, so the icon never reads half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, path)


async def status_loop(
    path: Path,
    tally_up: Callable[[], Awaitable[bool]],
    link_mode: Callable[[], str],
    stop: asyncio.Event,
    every_s: float = WRITE_EVERY_S,
    kind: str | None = None,
) -> None:
    """Write the file until *stop*, then delete it, so the icon shows Not
    connected at once when the service stops. A failed write is logged and the
    loop goes on: the status is never worth a crash of the service."""
    try:
        while not stop.is_set():
            try:
                up = bool(await asyncio.wait_for(tally_up(), PROBE_S))
            except Exception:
                up = False
            try:
                write_status(path, snapshot(up, link_mode(), kind=kind))
            except Exception:
                log.exception("could not write the status file")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), every_s)
    finally:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            log.warning("could not delete the status file")
