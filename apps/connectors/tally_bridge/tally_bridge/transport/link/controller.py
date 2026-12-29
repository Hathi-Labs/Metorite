"""The link of the running bridge: the setup page pairs it, and ``serve``
runs it (TLY-2b, ``integrations_console.md`` §3.8.13).

One controller lives in the bridge process. It owns three things:

- **The pairing.** ``pair`` starts the device grant in the background and
  returns as soon as the user code is known. The page shows the code, and
  then the company name that the approval returned.
- **The confirmation (rule j).** ``confirm`` needs the exact company name.
  Only then does the long poll start. ``unlink`` revokes the credential at
  Metorite, deletes it here and stops the poll at once.
- **The long poll.** ``run`` waits until a confirmed link exists, runs
  ``runner.run_link``, and waits again when the link ends.

``state`` is what the page may show. It never holds the credential or the
device code. Of LINK_URL it holds the host only, and ``other_host`` when that
host is not the host of the brand.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from tally_bridge.brand import product_name
from tally_bridge.settings import is_other_link_host, link_host
from tally_bridge.transport.link import protocol as p
from tally_bridge.transport.link.api import LinkApi
from tally_bridge.transport.link.pairing import pair
from tally_bridge.transport.link.runner import REVOKED, run_link
from tally_bridge.transport.link.store import LinkState, LinkStore

log = logging.getLogger("tally_bridge.link")

OFF = "off"  # LINK_URL is empty
NOT_LINKED = "not_linked"
WAITING_APPROVAL = "waiting_approval"
WAITING_CONFIRM = "waiting_confirm"
LINKED = "linked"
DISCONNECTED = "disconnected"  # the admin revoked it

#: The pairing start answers within this time, or the page says so.
CODE_WAIT_S = 15.0
#: While no confirmed link exists, the controller looks at the store this
#: often, so a ``confirm-link`` from the command line starts the poll too.
RECHECK_S = 30.0
UNREADABLE = "The state of this computer cannot be read now. Try again in a minute."


Result = tuple[dict[str, Any], str | None]


class LinkController:
    def __init__(
        self,
        store: LinkStore,
        link_url: Callable[[], str],
        tally_up: Callable[[], Awaitable[bool]],
        version: str,
        machine: str,
        api_factory: Callable[[str], LinkApi] = LinkApi,
        copy_at: Callable[[], str | None] | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        on_disconnect: Callable[[], object] | None = None,
    ) -> None:
        self._store = store
        self._link_url = link_url
        self._tally_up = tally_up
        self._version = version
        self._machine = machine
        self._api_factory = api_factory
        self._copy_at = copy_at
        self._sleep = sleep
        #: TLY-4 (§3.8.13 point 6): the local copy goes at a Disconnect, by the
        #: admin (a revoke) or on this machine (an unlink).
        self._on_disconnect = on_disconnect
        #: Set after the app is built: ``dispatch.McpDispatcher`` over its MCP app.
        self.dispatch: Callable[[p.LinkRequest], Awaitable[p.LinkReply]] | None = None
        self._pair_task: asyncio.Task[None] | None = None
        #: The LINK_URL that the last pairing used, so its code names that host.
        self._pair_url = ""
        self._code: str | None = None
        self._error: str | None = None
        self._disconnected = False
        self._wake = asyncio.Event()
        self._loop_stop: asyncio.Event | None = None
        #: True from the first check of ``pair`` until its task exists, so a
        #: second request cannot start a second pairing in that gap.
        self._starting = False

    # --- What the page may show -------------------------------------------------

    def _load(self) -> LinkState | None:
        try:
            return self._store.load()
        except Exception:
            log.exception("could not read the link state")
            return None

    def state(self) -> dict[str, Any]:
        """The link state for the setup page. No credential, no device code."""
        url = self._link_url()
        if not url:
            return {"mode": OFF}
        error = self._error
        try:
            stored = self._store.load()
        except Exception:
            stored, error = None, UNREADABLE
        out: dict[str, Any] = {
            "mode": NOT_LINKED,
            "code": None,
            "company": None,
            "error": error,
        }
        if self._pair_task is not None and not self._pair_task.done():
            out.update(mode=WAITING_APPROVAL, code=self._code)
            url = self._pair_url or url
        elif stored is not None and not stored.confirmed:
            out.update(mode=WAITING_CONFIRM, company=stored.company_name)
        elif stored is not None:
            out.update(mode=LINKED, company=stored.company_name)
        elif self._disconnected:
            out.update(mode=DISCONNECTED)
        out.update(host=link_host(url), other_host=is_other_link_host(url))
        return out

    # --- The pairing, the confirmation and the unlink ---------------------------

    async def pair(self, domain: str) -> Result:
        """Start the pairing. Returns the state, and an error text or None."""
        url = self._link_url()
        if not url:
            return self.state(), "Connecting is off on this computer. Ask your administrator for help."
        if self._starting or (self._pair_task is not None and not self._pair_task.done()):
            return self.state(), "A connection is starting already. Wait for it, or cancel it."
        try:
            old = self._store.load()
        except Exception:  # an unreadable link may be a live one
            return self.state(), UNREADABLE
        if old is not None and old.confirmed:
            return self.state(), f"This computer is connected to {old.company_name}. Disconnect it first."
        # Busy from here until the task exists: the revoke below awaits.
        self._starting = True
        try:
            return await self._start_pairing(url, domain, old)
        finally:
            self._starting = False

    async def _start_pairing(self, url: str, domain: str, old: LinkState | None) -> Result:
        api = self._api_factory(url)
        self._pair_url = url
        if old is not None:  # an unconfirmed pairing: revoke it (§3.8.4 step 11)
            await self._revoke_quietly(api, old.credential)
            self._store.delete()
        self._code, self._error, self._disconnected = None, None, False
        shown = asyncio.Event()

        def show(code: str) -> None:
            self._code = code
            shown.set()

        async def work() -> None:
            try:
                paired = await pair(api, domain, self._machine, self._version, show, self._sleep)
                self._store.save(
                    LinkState(paired.credential, paired.connector_id, paired.company_name)
                )
            except p.LinkError as exc:
                self._error = str(exc)
            except Exception as exc:
                log.warning("the pairing failed (%s)", type(exc).__name__)
                self._error = f"The connection failed. Check the address of {product_name()}, then try again."
            finally:
                self._code = None
                shown.set()

        self._pair_task = asyncio.create_task(work())
        try:
            await asyncio.wait_for(shown.wait(), CODE_WAIT_S)
        except TimeoutError:
            self._error = f"{product_name()} did not answer. Try again later."
            self._pair_task.cancel()
            await asyncio.gather(self._pair_task, return_exceptions=True)
        return self.state(), self._error

    def confirm(self, company: str) -> Result:
        """Rule j: the exact company name that the approval returned."""
        try:
            stored = self._store.load()
        except Exception:
            return self.state(), UNREADABLE
        if stored is None:
            return self.state(), "This computer is not connected. Connect it first."
        if company.strip() != stored.company_name:
            return self.state(), (
                f"Type the company name that this page showed: {stored.company_name}"
            )
        if not stored.confirmed:
            self._store.save(stored.confirm())
        self._wake.set()
        return self.state(), None

    async def unlink(self) -> Result:
        """Revoke at Metorite, then delete here and stop the poll. The error
        text says when Metorite did not take the revoke."""
        if self._starting:
            # A pairing is between its checks and its task: a cancel now
            # would not reach it. Say so; the next click reaches the task.
            return self.state(), "A connection is starting. Click Cancel again in a moment."
        if self._pair_task is not None and not self._pair_task.done():
            self._pair_task.cancel()
            # Wait for the cancel, so the state below is final (no code box).
            await asyncio.gather(self._pair_task, return_exceptions=True)
        # A store that cannot be read may hold a live link. Then nothing more
        # changes, and the page says so: an unlink that did nothing must not
        # look done, and the poll must not start again by itself.
        try:
            stored = self._store.load()
        except Exception:
            return self.state(), UNREADABLE
        revoked = True
        if stored is not None:
            url = self._link_url()
            if url:
                revoked = await self._revoke_quietly(self._api_factory(url), stored.credential)
            self._store.delete()
            self._disconnected_here()
        if self._loop_stop is not None:
            self._loop_stop.set()
        self._code, self._error, self._disconnected = None, None, False
        note = (
            None
            if revoked
            else (f"{product_name()} did not take the revoke. An admin can disconnect the connector there.")
        )
        return self.state(), note

    async def _revoke_quietly(self, api: LinkApi, credential: str) -> bool:
        try:
            await api.revoke(credential)
            return True
        except Exception as exc:
            log.warning("the revoke did not reach Metorite (%s)", type(exc).__name__)
            return False

    # --- The long poll -------------------------------------------------------------

    def _ready(self) -> bool:
        stored = self._load()
        return (
            bool(self._link_url())
            and self.dispatch is not None
            and (stored is not None and stored.confirmed)
        )

    async def run(self, stop: asyncio.Event) -> None:
        """Run the long poll while a confirmed link exists, until ``stop``."""
        while not stop.is_set():
            if not self._ready():
                self._wake.clear()
                waiters = {
                    asyncio.ensure_future(self._wake.wait()),
                    asyncio.ensure_future(stop.wait()),
                }
                _, pending = await asyncio.wait(
                    waiters, return_when=asyncio.FIRST_COMPLETED, timeout=RECHECK_S
                )
                for task in pending:
                    task.cancel()
                continue
            self._loop_stop = asyncio.Event()
            relay = asyncio.ensure_future(self._relay(stop, self._loop_stop))
            try:
                result = await run_link(
                    self._api_factory(self._link_url()),
                    self._store,
                    self.dispatch,  # type: ignore[arg-type]
                    self._tally_up,
                    self._version,
                    self._loop_stop,
                    self._sleep,
                    copy_at=self._copy_at,
                )
            except Exception:
                log.exception("the link loop failed")
                result = None
                await self._sleep(5)
            finally:
                relay.cancel()
                self._loop_stop = None
            if result == REVOKED:
                self._disconnected = True
                self._disconnected_here()
                log.warning("Disconnected by your admin. Pair this machine again to reconnect.")

    def copy_allowed(self) -> bool:
        """TLY-4: may the local copy run now? Always with link mode off
        (address mode). In link mode, only while a confirmed link exists: after
        a Disconnect the copy stays deleted. An unreadable store says no."""
        if not self._link_url():
            return True
        try:
            stored = self._store.load()
        except Exception:
            return False
        return stored is not None and stored.confirmed

    def _disconnected_here(self) -> None:
        """Delete the local copy of the books. An error is logged: the link is
        gone in any case, and the uninstall deletes the copy too."""
        if self._on_disconnect is None:
            return
        try:
            self._on_disconnect()
        except Exception:
            log.exception("could not delete the local copy after the disconnect")

    @staticmethod
    async def _relay(outer: asyncio.Event, inner: asyncio.Event) -> None:
        await outer.wait()
        inner.set()
