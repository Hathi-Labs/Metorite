"""The setup page and its API (brief section 6.7), in its address-mode form.

| Step | Route | What the bridge does |
|---|---|---|
| 1. Find Tally | ``GET /setup/api/state`` | Asks Tally if it is up, and which companies are open |
| 2. Choose companies | ``POST /setup/api/companies`` | Writes the allow-list (section 6.5 rule 4) |
| 3. Connect to Metorite | ``POST /setup/api/token`` | Makes a new read token, stores its hash, shows the token once |
| 4. Done | ``GET /setup/api/state`` | Tally up or down, the companies, the address, the last call |

Link mode (rung 2, TLY-2b) adds a step beside step 3, when LINK_URL is set:

| Step | Route | What the bridge does |
|---|---|---|
| Pair | ``POST /setup/api/link/pair`` | Starts the pairing with the typed domain, shows the user code |
| Confirm | ``POST /setup/api/link/confirm`` | Rule j: the exact company name that the approval returned |
| Unlink | ``POST /setup/api/link/unlink`` | Revokes the credential at Metorite and deletes it here, or cancels a pairing |
| Wait | ``GET /setup/api/link/state`` | Only the link block, which the page polls while it waits |

BC-OP-4b adds the kind step and the Business Central steps (§3.8.15.6):

| Step | Route | What the bridge does |
|---|---|---|
| The kind | ``POST /setup/api/kind`` | Saves TallyPrime or Business Central (on-premises). A change of kind unlinks first |
| BC | ``/setup/api/bc/*`` | ``setup/bc_routes.py``: the server, Test connection, the pin and the companies |

``state`` holds ``kind``: the saved kind, the running kind and the kinds that
this computer offers (``bc_routes.offered_kinds``). With ``bc_enabled`` on, it
also holds ``bc``, which names the BC user and never its key. A new kind
needs a restart, so the pair route refuses until the running kind is the
saved one (BC-D2: the pairing start sends the running kind).

``state`` holds ``link``: the mode, the user code while it waits, and the
company name. It never holds the credential or the device code. The link
controller (``transport.link.controller``) comes in as a plain object, so
this module imports nothing of the transport.

The page never shows a stored secret again. ``state`` says only whether a
read token exists. A new token replaces the old one, so the Metorite admin
must enter the new value.

Every route passes ``SetupGuard`` first (``setup/guard.py``).
"""

from __future__ import annotations

import asyncio
import dataclasses
import html
import inspect
import logging
import os
from collections.abc import Callable
from importlib import resources
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from tally_bridge import __version__, calllog, diagnostics
from tally_bridge.brand import product_name
from tally_bridge.plugins import catalog
from tally_bridge.reader import (
    TallyAnswerError,
    TallyDown,
    TallyReader,
    TallyRefused,
    TallyTimeout,
    envelope,
    records,
)
from tally_bridge.secret_store import ReadOnlySecretStore, SecretStore, new_token, token_sha256
from tally_bridge.settings import LiveSettings, Settings, SettingsError, SettingsStore
from tally_bridge.setup.bc_routes import (
    PAIRED,
    UNLINK_FIRST,
    BcSetupApi,
    kind_labels,
    offered_kinds,
)
from tally_bridge.setup.guard import KEY_HEADER, SECURITY_HEADERS, SetupGuard, refused
from tally_bridge.tally_finder import find_installed

log = logging.getLogger("tally_bridge.setup")

MAX_COMPANIES = 50
MAX_NAME = 200
#: TLY-2d: the page never sets the path of TallyPrime (see ``machine``).
ADMIN_PATH = "This computer did not find TallyPrime. Ask your administrator for help."
#: LCJ-2c: the finder saw TallyPrime, but no administrator set the path.
FOUND_ADMIN_PATH = (
    "TallyPrime was found on this computer. An administrator must set its path "
    "before it starts at sign-in. Ask your administrator for help."
)
#: The kind whose reader answers the Tally steps of this page.
TALLY = "tally"
RESTART = "Restart the connector to use the new kind. Then connect it."
CHOOSE_KIND = "Choose what this computer connects first."


#: The product word in ``setup.html``. :meth:`page` puts the brand in its place.
_PAGE_PRODUCT = "Metorite"


def _asset(name: str) -> str:
    return (
        resources.files("tally_bridge.setup").joinpath("static", name).read_text(encoding="utf-8")
    )


def _json(payload: dict[str, Any], status: int = 200) -> JSONResponse:
    return JSONResponse(payload, status_code=status, headers=SECURITY_HEADERS)


def build_setup_routes(
    live: LiveSettings,
    store: SettingsStore,
    secrets: SecretStore,
    reader: TallyReader,
    on_saved: Callable[[Settings], object] | None = None,
    link: Any = None,
    on_machine_saved: Callable[[Settings], str | None] | None = None,
    machine_check: Callable[[Settings], str | None] | None = None,
    credentials: Any = None,
    bc_client: Any = None,
    extra_setup_key: Callable[[str], bool] | None = None,
) -> list[Route]:
    """``on_saved`` runs after a new allow-list is saved. Address mode passes
    the delete of the local copy of each company that left the list (TLY-4).
    ``link`` is the link controller of TLY-2b, or None. ``on_machine_saved``
    (TLY-2d) applies the two machine switches and returns an error text, or
    None. Only the entry point makes it, because ``setup`` must not import the
    Windows side.

    BC-OP-4b: *credentials* is the store of the BC credential (``linkcli.bc_store``),
    or None. *bc_client* builds the BC reader of the Test, for a test only.

    CONN-7h: *extra_setup_key* is the extra key check of ``SetupGuard``: the
    live key of the setup pipe of the Windows service, or None."""
    api = _SetupApi(
        live,
        store,
        secrets,
        reader,
        on_saved,
        link,
        on_machine_saved,
        machine_check,
        extra_setup_key=extra_setup_key,
    )
    bc = BcSetupApi(
        live, store, credentials, api._refused_api, api.link_mode, bc_client, on_saved=on_saved
    )
    api.bc = bc
    return [
        Route("/setup", api.page, methods=["GET"]),
        Route("/setup/app.js", api.asset("setup.js", "text/javascript; charset=utf-8")),
        Route("/setup/app.css", api.asset("setup.css", "text/css; charset=utf-8")),
        Route("/setup/api/state", api.state, methods=["GET"]),
        # LCJ-7a (task 5878): the block for a support call, plain text.
        Route("/setup/api/diagnostics", api.diagnostics, methods=["GET"]),
        Route("/setup/api/companies", api.companies, methods=["POST"]),
        Route("/setup/api/token", api.token, methods=["POST"]),
        Route("/setup/api/link/state", api.link_state, methods=["GET"]),
        Route("/setup/api/link/pair", api.link_pair, methods=["POST"]),
        Route("/setup/api/link/confirm", api.link_confirm, methods=["POST"]),
        Route("/setup/api/link/unlink", api.link_unlink, methods=["POST"]),
        Route("/setup/api/machine", api.machine, methods=["POST"]),
        # BC-OP-4b (§3.8.15.6): the kind step, and the BC steps of bc_routes.py.
        Route("/setup/api/kind", api.kind, methods=["POST"]),
        *bc.routes(),
    ]


def _chosen(payload: Any) -> list[str] | None:
    """The company names of a companies request, or None when it is malformed."""
    chosen = payload.get("companies") if isinstance(payload, dict) else None
    if not isinstance(chosen, list) or len(chosen) > MAX_COMPANIES:
        return None
    if not all(isinstance(c, str) and 0 < len(c) <= MAX_NAME for c in chosen):
        return None
    return list(dict.fromkeys(chosen))


class _SetupApi:
    def __init__(
        self,
        live: LiveSettings,
        store: SettingsStore,
        secrets: SecretStore,
        reader: TallyReader,
        on_saved: Callable[[Settings], object] | None = None,
        link: Any = None,
        on_machine_saved: Callable[[Settings], str | None] | None = None,
        machine_check: Callable[[Settings], str | None] | None = None,
        extra_setup_key: Callable[[str], bool] | None = None,
    ) -> None:
        #: Task 3974: why the sign-in task is off, or None. The page shows it
        #: whenever the start switch is on, so a refusal at install shows too.
        self._machine_check = machine_check
        self._on_machine_saved = on_machine_saved
        self._on_saved = on_saved
        self._link = link
        self._live = live
        self._store = store
        self._secrets = secrets
        self._reader = reader
        self._guard = SetupGuard(live.current.bind_port, secrets, extra_setup_key)
        #: BC-OP-4b: the kind that this process serves. A new kind needs a restart.
        self._running_kind = live.current.kind
        self.bc: BcSetupApi | None = None

    def _refused_api(self, request: Request, *, post: bool) -> Response | None:
        key = request.headers.get(KEY_HEADER, "")
        if (no := self._guard.check(request, key=key, write=post)) is not None:
            return no
        if post and not request.headers.get("content-type", "").startswith("application/json"):
            return refused(415)
        return None

    def link_mode(self) -> str:
        return str(self._link.state().get("mode", "off")) if self._link is not None else "off"

    def _kind_block(self) -> dict[str, Any]:
        """The kind step (§3.8.15.6 step 1). The page shows it while
        ``bc_enabled`` is on, or while the saved kind is one that this
        computer does not offer, such as "not chosen yet" on a Mac."""
        s = self._live.current
        kinds = offered_kinds(s)
        return {
            "saved": s.kind,
            "running": self._running_kind,
            "offered": kind_labels(kinds),
            "show": s.bc_enabled or s.kind not in kinds,
            "restart": s.kind != self._running_kind,
        }

    async def _source_up(self, opened: list[str] | None) -> bool:
        """The state of the local source of the running kind. For Tally, it
        is the read of the open companies. Another kind asks its source, with
        the 5 s limit of the link poll."""
        if self._running_kind == TALLY:
            return opened is not None
        try:
            return bool(await asyncio.wait_for(self._reader.is_up(), 5.0))
        except Exception:
            return False

    async def _open_companies(self) -> list[str] | None:
        """The companies open in TallyPrime now, or None when Tally does not
        answer, or when this process serves another kind."""
        s = self._live.current
        if self._running_kind != TALLY:
            return None
        try:
            if not await asyncio.wait_for(self._reader.is_up(), s.tally_timeout_s):
                return None
            root = await asyncio.wait_for(
                self._reader.post(envelope.collection("BridgeCompanies", company=None)),
                s.call_deadline_s,
            )
        except (TallyDown, TallyTimeout, TallyRefused, TallyAnswerError, TimeoutError):
            return None
        return records.company_names(root)

    async def page(self, request: Request) -> Response:
        key = request.query_params.get("k", "")
        if (no := self._guard.check(request, key=key, write=False)) is not None:
            return no
        # The key goes into the asset links, so that each request carries it.
        # html.escape keeps it inside its attribute.
        body = _asset("setup.html").replace("__KEY__", html.escape(key, quote=True))
        # AROH-3d (task 4272): the page is our own text. Its product word
        # follows the brand, and the default leaves it as it is.
        name = product_name()
        if name != _PAGE_PRODUCT:
            body = body.replace(_PAGE_PRODUCT, html.escape(name))
        return Response(body, media_type="text/html; charset=utf-8", headers=SECURITY_HEADERS)

    def asset(self, name: str, media: str):
        async def serve(request: Request) -> Response:
            key = request.query_params.get("k", "")
            if (no := self._guard.check(request, key=key, write=False)) is not None:
                return no
            return Response(_asset(name), media_type=media, headers=SECURITY_HEADERS)

        return serve

    def _problem(self, s: Settings) -> str | None:
        if self._machine_check is None or not s.start_tally_at_signin:
            return None
        try:
            return self._machine_check(s)
        except Exception:
            return "The rights of the TallyPrime folder cannot be checked now."

    async def _shown_exe(self, s: Settings, link: dict | None = None) -> str:
        """LCJ-2c: what the page shows. The value of the administrator wins. Else
        the path that the finder reads, else "". Nothing here is ever saved."""
        if s.tally_exe:
            return s.tally_exe
        if link is None:
            link = self._link.state() if self._link is not None else {"mode": "off"}
        if link.get("mode") == "off":
            return ""
        return await asyncio.to_thread(find_installed)

    async def state(self, request: Request) -> Response:
        if (no := self._refused_api(request, post=False)) is not None:
            return no
        s = self._live.current
        opened = await self._open_companies()
        last = calllog.last_call_at()
        link = self._link.state() if self._link is not None else {"mode": "off"}
        shown_exe = await self._shown_exe(s, link)
        machine = (
            {
                "start_tally_at_signin": s.start_tally_at_signin,
                "tally_exe": shown_exe,
                "keep_awake": s.keep_awake,
                # An older file may hold an ON value with no flag. That is a saved choice.
                "saved": s.machine_chosen or s.start_tally_at_signin or s.keep_awake,
                # The DACL reads run off the event loop, as the save does.
                "problem": await asyncio.to_thread(self._problem, s),
            }
            if link.get("mode") != "off"
            else None
        )
        return _json(
            {
                "bridge_version": __version__,
                "tally": {"up": opened is not None, "companies": opened},
                # BC-OP-4b: the state of the local source of the running kind.
                "source_up": await self._source_up(opened),
                "allowed": list(s.allowed_companies),
                "address": f"https://{s.public_host}/mcp" if s.public_host else None,
                "token_set": self._secrets.read_token_sha256() is not None,
                "last_call": last.isoformat(timespec="seconds") if last else None,
                "link": link,
                **({"machine": machine} if machine is not None else {}),
                "kind": self._kind_block(),
                **({"bc": self.bc.block()} if self.bc is not None and s.bc_enabled else {}),
            }
        )

    async def diagnostics(self, request: Request) -> Response:
        """LCJ-7a: the diagnostics block, as plain text. It passes only plain
        values to ``build_diagnostics``. The link credential never leaves
        the link controller."""
        if (no := self._refused_api(request, post=False)) is not None:
            return no
        s = self._live.current
        link = self._link.state() if self._link is not None else {"mode": "off"}
        release = None
        if self._running_kind == TALLY:
            try:
                up = await asyncio.wait_for(self._reader.is_up(), s.tally_timeout_s)
            except Exception:
                up = False
            if not up:
                release = diagnostics.NOT_REACHED
        names = [*s.allowed_companies, link.get("company") or ""]
        block = diagnostics.build_diagnostics(
            version=__version__,
            tally_release=release,
            link_mode=str(link.get("mode", "off")),
            last_call=calllog.last_call_at(),
            proxy_set=diagnostics.proxy_in_use(os.environ),
            log_lines=diagnostics.ring_lines(),
            company_names=names,
            link_url=s.link_url,
        )
        return Response(block, media_type="text/plain; charset=utf-8", headers=SECURITY_HEADERS)

    async def companies(self, request: Request) -> Response:
        if (no := self._refused_api(request, post=True)) is not None:
            return no
        try:
            chosen = _chosen(await request.json())
        except ValueError:
            chosen = None
        if chosen is None:
            return _json({"error": "Send a list of company names."}, 400)
        opened = await self._open_companies()
        if opened is None:
            return _json({"error": "TallyPrime is not running. Open it, then choose."}, 409)
        if any(c not in opened for c in chosen):
            return _json({"error": "Choose only companies that are open in TallyPrime."}, 400)
        new = dataclasses.replace(self._live.current, allowed_companies=tuple(chosen))
        try:
            self._store.save(new)
        except SettingsError as exc:
            return _json({"error": str(exc)}, 500)
        self._live.replace(new)
        if self._on_saved is not None:
            try:
                self._on_saved(new)
            except OSError:  # the settings are saved, so the page still says so
                log.warning("setup: the local copy could not drop the old companies")
        return _json({"allowed": list(new.allowed_companies)})

    async def token(self, request: Request) -> Response:
        if (no := self._refused_api(request, post=True)) is not None:
            return no
        fresh = new_token()
        try:
            self._secrets.set_read_token_sha256(token_sha256(fresh))
        except ReadOnlySecretStore:
            return _json({"error": "This bridge cannot store a token. Use the product store."}, 500)
        # The one time that the token leaves the bridge. It is never logged.
        return _json({"token": fresh, "shown_once": True})

    # --- Link mode (TLY-2b) ----------------------------------------------------------

    async def _link_body(self, request: Request) -> tuple[dict[str, Any] | None, Response | None]:
        if (no := self._refused_api(request, post=True)) is not None:
            return None, no
        if self._link is None or self._link.state().get("mode") == "off":
            return None, _json(
                {"error": "Connecting is off on this computer. Ask your administrator for help."},
                409,
            )
        try:
            body = await request.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return None, _json({"error": "Send a JSON object."}, 400)
        return body, None

    async def link_state(self, request: Request) -> Response:
        """Only the link block. The page polls it while it waits for the
        approval, so it does not rebuild the page or ask TallyPrime."""
        if (no := self._refused_api(request, post=False)) is not None:
            return no
        return _json({"link": self._link.state() if self._link is not None else {"mode": "off"}})

    async def link_pair(self, request: Request) -> Response:
        body, no = await self._link_body(request)
        if no is not None:
            return no
        domain = body.get("domain") if body else None
        if not isinstance(domain, str) or not 0 < len(domain) <= 253:
            return _json({"error": "Type the company domain, such as example.com."}, 400)
        # BC-D2: the pairing start sends the running kind. So a saved kind that
        # this process does not serve yet, or no kind, cannot pair.
        kind = self._live.current.kind
        if kind == catalog.UNSET:
            return _json({"error": CHOOSE_KIND, "link": self._link.state()}, 409)
        if kind != self._running_kind:
            return _json({"error": RESTART, "link": self._link.state()}, 409)
        state, error = await self._link.pair(domain)
        return _json({"error": error, "link": state}, 409) if error else _json({"link": state})

    async def link_confirm(self, request: Request) -> Response:
        body, no = await self._link_body(request)
        if no is not None:
            return no
        company = body.get("company") if body else None
        if not isinstance(company, str) or not 0 < len(company) <= MAX_NAME:
            return _json({"error": "Type the company name that this page showed."}, 400)
        state, error = self._link.confirm(company)
        return _json({"error": error, "link": state}, 409) if error else _json({"link": state})

    async def link_unlink(self, request: Request) -> Response:
        _, no = await self._link_body(request)
        if no is not None:
            return no
        state, error = await self._link.unlink()
        # The local delete happened in any case; ``note`` says whether
        # Metorite took the revoke.
        return _json({"link": state, "note": error})

    # --- The kind (BC-OP-4b, §3.8.15.6 step 1) -----------------------------------------

    async def kind(self, request: Request) -> Response:
        """Save the kind. Only a kind that this computer offers. A change of
        kind unlinks first (BC-D4), and clears the allow-list, because the
        names of one kind are not the companies of another. Business Central
        also needs its server, so the page saves it through
        ``/setup/api/bc/server`` when no server is saved yet."""
        if (no := self._refused_api(request, post=True)) is not None:
            return no
        try:
            body = await request.json()
        except ValueError:
            body = None
        chosen = body.get("kind") if isinstance(body, dict) else None
        s = self._live.current
        if not isinstance(chosen, str) or chosen not in offered_kinds(s):
            return _json({"error": "Choose a kind that this computer offers."}, 400)
        if chosen != s.kind:
            if self.link_mode() in PAIRED:
                return _json({"error": UNLINK_FIRST}, 409)
            new = dataclasses.replace(s, kind=chosen, allowed_companies=())
            try:
                new.validate()
                self._store.save(new)
            except SettingsError as exc:
                return _json({"error": str(exc)}, 400)
            self._live.replace(new)
            if self._on_saved is not None and s.allowed_companies:
                # TLY-4: the companies that left the list lose their local copy.
                try:
                    self._on_saved(new)
                except OSError:  # the settings are saved already
                    log.warning("setup: the local copy could not drop the old companies")
        return _json({"kind": self._kind_block()})

    # --- The machine switches (TLY-2d) -----------------------------------------------

    async def machine(self, request: Request) -> Response:
        """Save the two switches of the setup guide, step 6: start TallyPrime at
        sign-in, and keep the computer awake. Dark with link mode.

        The path of TallyPrime is NOT set here. The sign-in task runs it for
        each person who signs in, and the person at this page may not be an
        administrator. So only an administrator sets TALLY_EXE, in the settings
        file (which users cannot write). The page shows it, read-only."""
        body, no = await self._link_body(request)
        if no is not None:
            return no
        start = body.get("start_tally_at_signin") if body else None
        awake = body.get("keep_awake") if body else None
        if not isinstance(start, bool) or not isinstance(awake, bool):
            return _json({"error": "Send the two switches."}, 400)
        saved = self._live.current
        if "tally_exe" in body and body["tally_exe"] != saved.tally_exe:
            return _json({"error": ADMIN_PATH}, 403)
        if start and not saved.tally_exe:
            found = await self._shown_exe(saved)
            return _json({"error": FOUND_ADMIN_PATH if found else ADMIN_PATH}, 409)
        new = dataclasses.replace(
            saved,
            start_tally_at_signin=start,
            keep_awake=awake,
            machine_chosen=True,
        )
        try:
            new.validate()
            self._store.save(new)
        except SettingsError as exc:
            return _json({"error": str(exc)}, 400)
        self._live.replace(new)
        note = None
        if self._on_machine_saved is not None:
            note = self._on_machine_saved(new)
            if inspect.isawaitable(note):
                note = await note
        return _json(
            {
                "machine": {
                    "start_tally_at_signin": new.start_tally_at_signin,
                    "tally_exe": await self._shown_exe(new),
                    "keep_awake": new.keep_awake,
                    "saved": True,
                },
                "note": note,
            }
        )
