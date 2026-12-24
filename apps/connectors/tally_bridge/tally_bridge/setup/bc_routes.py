"""The Business Central routes of the setup page (BC-OP-4b, §3.8.15.6).

| Step | Route | What the program does |
|---|---|---|
| 1. The kind | ``POST /setup/api/kind`` (``routes.py``) | Saves the kind. :func:`offered_kinds` names the kinds that the page shows |
| 2, 3. The server and the sign-in | ``POST /setup/api/bc/server`` | Saves the server, the port, the instance, the TLS choice and the sign-in mode. The user and the key go to the BC credential store |
| 4. Test connection | ``POST /setup/api/bc/test`` | Reads the companies. Shows the mode, the version, the companies and each missing OData page. For a certificate that the machine does not trust, it shows the fingerprint and offers ``pin`` |
| 4. Pin | ``POST /setup/api/bc/pin`` | Stores the fingerprint that the admin confirmed, after it reads the server certificate again |
| 5. The companies | ``POST /setup/api/bc/companies`` | Writes the allow-list. Each name must be a company of the server |

Steps 6 and 7, the pairing and the confirmation, are the link routes of
``routes.py``. They send the kind of the settings (BC-D2).

**The key never leaves the program.** It goes to the store of
``bc/credentials.py``. No answer of these routes holds it. An answer names
only the user. ``bc_enabled`` off closes each route (§3.8.15.7).

Every route passes the guard of the setup page (``_SetupApi._refused_api``),
the one guard of ``setup/guard.py``.
"""

from __future__ import annotations

import dataclasses
import hmac
import logging
import re
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from tally_bridge.bc.reader import BcClient, BcError, BcPageMissing, BcTls, Detected
from tally_bridge.bc.reader.tls import server_fingerprint
from tally_bridge.bc.tools.guard import PAGES, UNREADABLE, bc_errors
from tally_bridge.bc.tools.server import CUSTOMER_LEDGER, VENDOR_LEDGER
from tally_bridge.plugins import catalog
from tally_bridge.settings import LiveSettings, Settings, SettingsError, SettingsStore, normal_pin
from tally_bridge.setup.guard import SECURITY_HEADERS

if TYPE_CHECKING:
    # ``bc.credentials`` imports the link store of the transport, and the
    # transport imports this page. So the import runs where it is used.
    from tally_bridge.bc.credentials import BcCredential, BcStore

log = logging.getLogger("tally_bridge.setup")

BC = "business-central"
#: §3.8.15.2: the default port of the BC API and OData services.
DEFAULT_PORT = 7048
#: The link modes that hold a pairing. A change of kind unlinks first (BC-D4).
PAIRED = ("waiting_approval", "waiting_confirm", "linked")
#: The two OData V4 pages that the ledger tools read (§3.8.15.5).
LEDGER_SERVICES = (CUSTOMER_LEDGER, VENDOR_LEDGER)
MODE_LABELS = {"api": "API v2.0", "odata": "OData V4"}

MAX_USER = 256
MAX_SECRET = 1024
_HOST = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")

BC_OFF = "Business Central is off in this release."
NO_STORE = "This program cannot store the Business Central key. Use the product store."
NOT_SAVED = "Save the server and the sign-in first."
UNLINK_FIRST = "Disconnect this computer first. One connection serves one kind."
CHANGED = "The server changed while the test ran. Press Test connection again."


def offered_kinds(settings: Settings, system: str | None = None) -> tuple[str, ...]:
    """The kinds that the setup page shows: the kinds that ``catalog.offered``
    holds on this system, and Business Central only while ``bc_enabled`` is
    on (§3.8.15.6 step 1, CONN-D4)."""
    kinds = catalog.offered(catalog.this_system() if system is None else system)
    return tuple(k for k in kinds if k != BC or settings.bc_enabled)


def kind_labels(kinds: tuple[str, ...], system: str | None = None) -> list[dict[str, str]]:
    sys_name = catalog.this_system() if system is None else system
    return [{"kind": k, "label": catalog.get(k, sys_name).label} for k in kinds]


def _json(payload: dict[str, Any], status: int = 200) -> JSONResponse:
    return JSONResponse(payload, status_code=status, headers=SECURITY_HEADERS)


def _text(body: dict[str, Any], name: str, limit: int) -> str | None:
    value = body.get(name)
    if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
        return None
    return value.strip()


def _port(value: Any) -> int | None:
    if value is None or value == "":
        return DEFAULT_PORT
    if isinstance(value, bool):
        return None
    try:
        port = int(value)
    except (TypeError, ValueError):
        return None
    return port if 0 < port < 65536 else None


def _place(url: str) -> tuple[str, int]:
    parts = urlsplit(url)
    return parts.hostname or "", parts.port or (443 if parts.scheme == "https" else 80)


class BcSetupApi:
    """The BC routes. *refused_api* is the guard of ``_SetupApi``, and
    *link_mode* gives the mode of the link controller, or ``off``."""

    def __init__(
        self,
        live: LiveSettings,
        store: SettingsStore,
        credentials: BcStore | None,
        refused_api: Callable[..., Response | None],
        link_mode: Callable[[], str],
        client: Callable[[Settings, BcCredential], BcClient] | None = None,
        fingerprint: Callable[[str, int], Awaitable[str]] | None = None,
        on_saved: Callable[[Settings], object] | None = None,
    ) -> None:
        #: TLY-4: a company that leaves the allow-list loses its local copy.
        self._on_saved = on_saved
        self._live = live
        self._store = store
        self._credentials = credentials
        self._refused_api = refused_api
        self._link_mode = link_mode
        self._client = client or (lambda s, cred: BcClient(s, cred))
        self._fingerprint = fingerprint or server_fingerprint

    def routes(self) -> list[Route]:
        return [
            Route("/setup/api/bc/server", self.server, methods=["POST"]),
            Route("/setup/api/bc/test", self.test, methods=["POST"]),
            Route("/setup/api/bc/pin", self.pin, methods=["POST"]),
            Route("/setup/api/bc/companies", self.companies, methods=["POST"]),
        ]

    # --- The parts that each route shares ------------------------------------------

    def _saved(self) -> BcCredential | None:
        if self._credentials is None:
            return None
        try:
            return self._credentials.load()
        except Exception:
            log.warning("setup: the BC credential store cannot be read")
            return None

    def block(self, s: Settings | None = None) -> dict[str, Any]:
        """The BC part of the state. It names the user, never the key."""
        s = s or self._live.current
        host, port = _place(s.bc_url) if s.bc_url else ("", DEFAULT_PORT)
        cred = self._saved()
        return {
            "server": host,
            "port": port,
            "instance": s.bc_instance,
            "tls": s.bc_tls,
            "auth": s.bc_auth,
            "pinned": s.bc_cert_sha256 or None,
            "mode": s.bc_mode or None,
            "user": cred.user if cred else None,
            "key_saved": cred is not None,
            "store": self._credentials is not None,
        }

    async def _body(self, request: Request) -> tuple[dict[str, Any] | None, Response | None]:
        if (no := self._refused_api(request, post=True)) is not None:
            return None, no
        if not self._live.current.bc_enabled:
            return None, _json({"error": BC_OFF}, 403)
        try:
            body = await request.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return None, _json({"error": "Send a JSON object."}, 400)
        return body, None

    def _save(self, new: Settings) -> Response | None:
        try:
            new.validate()
            self._store.save(new)
        except SettingsError as exc:
            return _json({"error": str(exc)}, 400)
        except OSError:
            log.warning("setup: the settings could not be written")
            return _json({"error": "The settings could not be saved. Try again."}, 500)
        self._live.replace(new)
        return None

    def _saved_list(self, new: Settings) -> None:
        """Run ``on_saved`` after a save that changed the allow-list."""
        if self._on_saved is not None:
            try:
                self._on_saved(new)
            except OSError:  # the settings are saved, so the page still says so
                log.warning("setup: the local copy could not drop the old companies")

    def _same_place(self, s: Settings) -> Settings | None:
        """The current settings, when they still name the server of *s*. A
        route that awaits BC reads *s* first. Another save can change the
        server meanwhile, so the route writes only one field on the CURRENT
        settings, and only for the same server."""
        now = self._live.current
        if (now.kind, now.bc_url, now.bc_instance) != (s.kind, s.bc_url, s.bc_instance):
            return None
        return now

    def _ready(self) -> tuple[Settings, BcCredential | None, Response | None]:
        s = self._live.current
        cred = self._saved()
        if s.kind != BC or not s.bc_url or cred is None:
            return s, None, _json({"error": NOT_SAVED}, 409)
        return s, cred, None

    def _said(self, s: Settings, exc: BcError) -> tuple[str, str]:
        """The code and the sentence of the BC tools for *exc* (``bc/tools/guard.py``)."""
        for kinds, say in bc_errors(s, "setup_test").items():
            if isinstance(exc, kinds):
                return say(exc)
        return exc.code, UNREADABLE

    # --- Steps 2 and 3: the server and the sign-in -----------------------------------

    def _typed(self, body: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
        """The checked fields of steps 2 and 3, or the sentence of the first
        bad one. An empty key keeps the saved key of the same user."""
        host = _text(body, "server", 253)
        if host is None or not _HOST.match(host):
            return None, "Type the server name, such as bc01.office.lan."
        port = _port(body.get("port"))
        if port is None:
            return None, "The port is a number from 1 to 65535."
        instance = _text(body, "instance", 64)
        if instance is None:
            return None, "Type the server instance, such as BC230."
        tls, auth = body.get("tls"), body.get("auth")
        if tls not in ("verify", "pin", "plain"):
            return None, "Choose how the program checks the certificate."
        if auth not in ("basic", "windows"):
            return None, "Choose the sign-in mode."
        user = _text(body, "user", MAX_USER)
        if user is None:
            return None, "Type the Business Central user."
        secret = body.get("secret") or ""
        if not isinstance(secret, str) or len(secret) > MAX_SECRET:
            return None, "The key is too long."
        url = f"{'http' if tls == 'plain' else 'https'}://{host}:{port}"
        if not secret:
            # The saved key goes only to the server that it was saved for. A
            # new server, port or instance needs the key again, so a changed
            # address never receives the old key.
            saved, now = self._saved(), self._live.current
            what = "password" if auth == "windows" else "web service access key"
            if saved is None or saved.user != user:
                return None, f"Type the {what}."
            if url != now.bc_url or instance != now.bc_instance:
                return None, f"The server changed. Type the {what} again."
            secret = saved.secret
        if auth == "basic" and not (user.isascii() and secret.isascii()):
            # §3.8.15.3: Basic auth fails with a character outside ASCII.
            return None, (
                "Basic sign-in takes only plain letters, digits and signs, "
                "with no accented or other special letter."
            )
        if auth == "windows" and "\\" not in user:
            return None, "Type the domain user as DOMAIN\\user."
        return {
            "url": url, "instance": instance, "tls": tls, "auth": auth,
            "user": user, "secret": secret,
        }, None

    async def server(self, request: Request) -> Response:
        body, no = await self._body(request)
        if no is not None or body is None:
            return no or _json({"error": "Send a JSON object."}, 400)
        if self._credentials is None:
            return _json({"error": NO_STORE}, 500)
        typed, error = self._typed(body)
        if typed is None:
            return _json({"error": error}, 400)
        url, instance, tls = typed["url"], typed["instance"], typed["tls"]
        s = self._live.current
        if s.kind != BC and self._link_mode() in PAIRED:
            return _json({"error": UNLINK_FIRST}, 409)
        same = url == s.bc_url and instance == s.bc_instance
        cert = s.bc_cert_sha256 if tls == "pin" and same else ""
        if tls == "pin" and not cert:
            return _json(
                {"error": "Choose verify and press Test connection. Then confirm the "
                 "fingerprint that the test shows."},
                400,
            )
        new = dataclasses.replace(
            s,
            kind=BC,
            bc_url=url,
            bc_instance=instance,
            bc_tls=tls,
            bc_auth=typed["auth"],
            bc_cert_sha256=cert,
            # A new server needs a new mode detect and a new allow-list.
            bc_mode=s.bc_mode if same else "",
            allowed_companies=s.allowed_companies if same and s.kind == BC else (),
        )
        try:
            new.validate()
        except SettingsError as exc:
            return _json({"error": str(exc)}, 400)
        from tally_bridge.bc.credentials import BcCredential

        # The credential and the settings change together. When the settings
        # save fails, the store gets its old credential back, so it never
        # holds a new key beside an old server.
        before = self._saved()
        try:
            self._credentials.save(BcCredential(user=typed["user"], secret=typed["secret"]))
        except Exception:
            log.warning("setup: the BC credential could not be stored")
            return _json({"error": "The key could not be stored. Try again."}, 500)
        if (failed := self._save(new)) is not None:
            self._restore(before)
            return failed
        if new.allowed_companies != s.allowed_companies:
            self._saved_list(new)
        return _json({"bc": self.block(new)})

    def _restore(self, before: BcCredential | None) -> None:
        """Put the credential of the store back as it was before a failed save."""
        if self._credentials is None:
            return
        try:
            if before is None:
                self._credentials.delete()
            else:
                self._credentials.save(before)
        except Exception:
            log.warning("setup: the BC credential could not be put back")

    # --- Step 4: Test connection -----------------------------------------------------

    async def test(self, request: Request) -> Response:
        _, no = await self._body(request)
        if no is not None:
            return no
        s, cred, no = self._ready()
        if no is not None or cred is None:
            return no or _json({"error": NOT_SAVED}, 409)
        client = self._client(s, cred)
        try:
            found = await client.detect()
        except BcError as exc:
            code, sentence = self._said(s, exc)
            out: dict[str, Any] = {"ok": False, "code": code, "error": sentence}
            if isinstance(exc, BcTls) and s.bc_url.startswith("https://"):
                try:
                    out["fingerprint"] = await self._fingerprint(*_place(s.bc_url))
                    out["pin_offer"] = True
                except BcError:
                    pass
            return _json(out, 409)
        pages = await self._pages(client, found)
        now = self._same_place(s)
        if now is None:
            return _json({"ok": False, "code": "changed", "error": CHANGED}, 409)
        if found.mode != now.bc_mode:
            # §3.8.15.4: the first connect sets the mode.
            self._save(dataclasses.replace(now, bc_mode=found.mode))
        return _json(
            {
                "ok": True,
                "mode": found.mode,
                "mode_label": MODE_LABELS.get(found.mode, found.mode),
                "version": found.version,
                "companies": [
                    {"name": c["name"], "display_name": c["display_name"]}
                    for c in found.companies
                    if c.get("name")
                ],
                "more": found.more,
                "pages": pages,
                "allowed": list(self._live.current.allowed_companies),
            }
        )

    async def _pages(self, client: BcClient, found: Detected) -> list[dict[str, Any]]:
        """Each OData V4 page of the ledger tools, read once for the first
        company. ``published`` is None when another error hides the answer."""
        first = next((c["name"] for c in found.companies if c.get("name")), None)
        if first is None:
            return []
        out = []
        for service in LEDGER_SERVICES:
            published: bool | None = True
            code = None
            try:
                await client.odata_rows(first, service, cap=1)
            except BcPageMissing:
                published, code = False, "bc_page_missing"
            except BcError as exc:
                published, code = None, exc.code
            out.append(
                {"page": PAGES.get(service, ""), "service": service,
                 "published": published, "code": code}
            )
        return out

    # --- Step 4: pin the certificate -------------------------------------------------

    async def pin(self, request: Request) -> Response:
        body, no = await self._body(request)
        if no is not None or body is None:
            return no or _json({"error": "Send a JSON object."}, 400)
        s = self._live.current
        if s.kind != BC or not s.bc_url.startswith("https://"):
            return _json({"error": NOT_SAVED}, 409)
        try:
            want = normal_pin(str(body.get("sha256") or ""))
        except ValueError as exc:
            return _json({"error": str(exc)}, 400)
        try:
            now = await self._fingerprint(*_place(s.bc_url))
        except BcError as exc:
            return _json({"error": self._said(s, exc)[1]}, 409)
        if not hmac.compare_digest(now, want):
            return _json(
                {"error": "The certificate of the server changed. Press Test connection again."},
                409,
            )
        current = self._same_place(s)
        if current is None:
            return _json({"error": CHANGED}, 409)
        new = dataclasses.replace(current, bc_tls="pin", bc_cert_sha256=want)
        if (failed := self._save(new)) is not None:
            return failed
        return _json({"bc": self.block(new)})

    # --- Step 5: the companies -------------------------------------------------------

    async def companies(self, request: Request) -> Response:
        from tally_bridge.setup.routes import _chosen

        body, no = await self._body(request)
        if no is not None:
            return no
        chosen = _chosen(body)
        if chosen is None:
            return _json({"error": "Send a list of company names."}, 400)
        s, cred, no = self._ready()
        if no is not None or cred is None:
            return no or _json({"error": NOT_SAVED}, 409)
        try:
            found = await self._client(s, cred).detect()
        except BcError as exc:
            return _json({"error": self._said(s, exc)[1]}, 409)
        names = {c["name"] for c in found.companies}
        if any(c not in names for c in chosen):
            return _json(
                {"error": "Choose only companies of this Business Central server."}, 400
            )
        now = self._same_place(s)
        if now is None:
            return _json({"error": CHANGED}, 409)
        new = dataclasses.replace(now, allowed_companies=tuple(chosen), bc_mode=found.mode)
        if (failed := self._save(new)) is not None:
            return failed
        self._saved_list(new)
        return _json({"allowed": list(new.allowed_companies)})
