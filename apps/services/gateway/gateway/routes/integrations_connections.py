"""The read model of the Integrations console (WS-54 IN-1).

Spec: ``project-docs/specs/integrations_console.md`` §3.2, §3.5, §4 and §7.2.

    GET   /integrations/connections
    GET   /integrations/connections/{id}/users      (IN-10a, dark)
    POST  /integrations/connections/{id}/disconnect
    POST  /integrations/mcp/{name}/test

**One row shape over five sources.** the registry table (Zoho, GitHub, and
the next providers), ``email_accounts``, ``wa_accounts``, the MCP servers and
``provider_keys``. The console never sees a credential. Each SELECT below names
its columns, and none names a blob, a header value, a key value or a message
column (D-EM-4). A free text from a provider never reaches ``last_error``:
only a short code does.

**MCP (IN-4).** The MCP servers are rows of the registry too, with the
provider ``mcp:<name>``. ``gateway.connections.mcp`` reads them, and their
headers stay in the encrypted blob. The registry source skips them, so each
server is listed once, in the MCP row shape.

**MCP OAuth (IN-8c, D98).** With ``MCP_OAUTH_ENABLED`` on, an MCP row names
the admin that its OAuth connection acts as (``acts_as``, from
``connected_by``), and ``can_connect`` says that the caller may start a
consent. With the flag off, both keep their defaults, so the row is the row
of IN-4. The Test of an OAuth row refreshes a token that is due, by the rule
of a run (``mcp.oauth_test_header``).

**The last Test (INT-WALK-2, task 5187).** The Test of an MCP row writes its
result on the row (``mcp.record_test``), and the list returns it as
``last_test``. ``test_state`` on each MCP row says whether
``MCP_TEST_STATE_ORGS`` holds the org. The flag comes with the rows in one
read. Only with it does the console say "Not tested yet" or "Test failed".

**The health (CSY-12, task 5300).** With ``MCP_SERVER_HEALTH_ORGS`` on for the
org, each MCP row that a chat turn reached carries ``health``, from
``acb_common.mcp_health``: up with the last answer, or down since the first
failed turn, with a reason code. A Test that passes closes the breaker and the
bell note of the server. Off, ``health`` is ``None`` and nothing reads Redis.

**The connect guide (LCJ-1, task 5677).** ``connect_guide`` says whether
``CONNECT_GUIDE_ORGS`` holds the org. Only then does the Add menu show
"Connect Tally" and "Connect Business Central (on-premises)".

**Tenancy (R5).** The organization comes from the server-side ``UserContext``,
never from the request. the registry table, ``email_accounts`` and
``wa_accounts`` are read inside ``tenant_session(org)`` (FORCE RLS binds the
tenant). ``provider_keys`` is RLS-exempt, so its ``organization_id`` predicate
is the boundary.

**Who may do what (§3.5).** The read needs ``admin:members:read``. Each write
needs ``integrations:manage``. A mailbox and a WhatsApp number belong to a
member, so the console disconnects neither. It answers 409 and links to the
place that does (D96.1). For a mailbox that is the Email app. For a number it
is the API keys view of the console, with the WhatsApp tile named in the link,
and only the owner of the number gets the link (D241.18, QW-4). An org number
(WS-WB) has no member owner. Its 409 has the code ``org_number`` and a
message, because its full disconnect is WB-3.

**The state of an API row (FLOW-1, §3.11.3).** Each ``api:`` row carries
``attention``, ``reasons`` and ``missing`` from ``connect.attention``, the
one function. Each other row has ``attention`` ``None``. The list never
sends ``finishing``, and never a pick choice. ``status`` and ``last_error``
stay as they were (R6).

**Audit (§4.4).** A disconnect writes one audit event through ``acb_audit``:
who, what, when, which organization. Fence:
``tests/unit/test_integrations_connections.py`` and
``tests/unit/test_integrations_connections_r8.py``.
"""

from __future__ import annotations

import uuid
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import urlsplit

from acb_auth import (
    UserContext,
    get_current_user,
    require_feature_router,
    require_permission,
)
from acb_common import get_logger, get_settings
from acb_common.brand import branded
from fastapi import APIRouter, Depends, HTTPException
from gateway.connections import store
from gateway.db import tenant_session
from gateway.routes import integrations
from pydantic import BaseModel, Field
from sqlalchemy import text

_log = get_logger("gateway.integrations.connections")

READ_PERMISSION = "admin:members:read"
MANAGE_PERMISSION = integrations.MANAGE_PERMISSION

router = APIRouter(
    prefix="/integrations", tags=["integrations"],
    dependencies=[require_feature_router("integrations")],
)

#: Where each owning app connects its own accounts (D96.1). WS-STU I8a adds
#: Calendar (its settings sheet, CE-10c) and Knowledge (the Sources view,
#: KC-1b), so a calendar row and a Drive row link to their own app.
#: ``whatsapp`` is the one exception (D241.18, QW-4): no page sends a member into
#: the WhatsApp app. Its owner disconnects a number in the API keys view, and
#: ``service`` names the tile that the view opens (``SERVICE_PARAM`` in
#: ``app/integrations/lib/views.ts``).
_SETUP_HREF = {
    "crm": "/crm",
    "email": "/email",
    "whatsapp": "/integrations?view=keys&service=whatsapp",
    "calendar": "/calendar?settings=1",
    "knowledge": "/knowledge/sources",
    "integrations": "/integrations",
}
_KNOWN_APPS = frozenset(_SETUP_HREF)
#: The name of the console in the connector list (IN-11). The registry and
#: :data:`_SETUP_HREF` name the same app ``integrations``.
_CONSOLE = "console"


def _app_of(owning_app: str | None) -> str:
    """The key of :data:`_SETUP_HREF` for *owning_app*. ``console`` and an
    app that the map does not hold are the console, ``integrations``."""
    app = "integrations" if owning_app == _CONSOLE else owning_app
    return app if app in _KNOWN_APPS else "integrations"


def setup_href_for(provider: str) -> str:
    """Where a member connects *provider* (WS-STU I8a): the connect flow of
    its owning app, never a copy of it (D96.1, ``ai_studio.md`` §8.1 rule 1).

    The provider-level map. A connection that is missing has no registry
    row, so its link cannot come from a row. ``mcp:<server>`` opens the Add
    form of the console with the name filled in. A provider id reads its
    owning app from the connector list (IN-11), and an id that the list does
    not hold opens the console. Studio's read calls it, and copies no path."""
    from acb_common.connector_list import connector
    from gateway.connections import mcp as mcp_registry

    if provider.startswith(mcp_registry.PREFIX):
        name = provider[len(mcp_registry.PREFIX):]
        if mcp_registry.NAME_RE.fullmatch(name):
            return f"{_SETUP_HREF['integrations']}?add=mcp&name={name}"
        return _SETUP_HREF["integrations"]
    row = connector(provider)
    return _SETUP_HREF[_app_of(row["owning_app"] if row else None)]


def may_connect(user: UserContext, provider: str) -> bool:
    """True when *user* may start the connect of *provider* (WS-STU I8a).

    The floor of §3.5: an org connection needs ``integrations:manage``, and a
    member connects their own member connection in the owning app. The scope
    comes from the connector list (IN-11). An MCP server and an id that the
    list does not hold are org connections, so they need the right. The
    owning app checks its own rule again, so this answer only picks the words
    that Studio shows."""
    from acb_common.connector_list import connector
    from gateway.connections import mcp as mcp_registry

    if _can_manage(user):
        return True
    row = None if provider.startswith(mcp_registry.PREFIX) else connector(provider)
    return bool(row and row.get("scope") == "member")

#: The code of an error that the console may show. No provider text.
_ERR_AUTH = "auth_failed"
_ERR_SYNC = "sync_failed"
#: The old personal WhatsApp number, whose connection ended (FO-70d).
_ERR_RETIRED = "number_retired"


def _row_href(app: str, owner: str | None, user: UserContext) -> str | None:
    """The ``setup_href`` of a row of *app* that *owner* holds, for *user*.

    The API keys view lists the numbers of the caller only. So a WhatsApp
    number of another member gets no link (D241.18, QW-4)."""
    if app == "whatsapp" and (not owner or owner != user.email):
        return None
    return _SETUP_HREF[app]


class LastTestOut(BaseModel):
    """The last console Test of an MCP server. A short code, never a message."""

    ok: bool
    code: str | None = None
    at: str


class HealthOut(BaseModel):
    """CSY-12 (task 5300): the health of an MCP server, as the chat saw it.

    ``state`` is ``up`` or ``down``. A down server names the first failed turn
    of its outage (``since``) and a reason code of ``mcp_health.REASONS``.
    Times are epoch seconds. No message, no URL and no member."""

    state: str
    since: int | None = None
    reason: str | None = None
    last_ok_at: int | None = None
    fails_in_row: int = 0
    breaker_open: bool = False


class Row(BaseModel):
    """One connection. It holds no credential, ever (spec §3.2)."""

    id: str
    kind: str
    provider: str
    label: str
    owning_app: str
    scope: str
    owner: str | None = None
    status: str
    last_sync_at: str | None = None
    #: LCJ-1b (task 5826): the program polled, and the next run read saves the
    #: row as ``connected``. An ISO time on a ``link`` row that stays
    #: ``needs_reconnect`` in the store, for an org on ``LINK_CONNECTOR_ORGS``,
    #: after the first poll with its source up. ``None`` on each other row.
    #: Only the connect guide reads it. The Test and the run filters do not.
    link_first_poll_at: str | None = None
    #: LCJ-5 (task 5879): a ``link`` row that needs an admin, by the one rule
    #: of ``mcp.link_down_states``: ``needs_pairing`` or ``not_polling``. The
    #: bell reads the same rule. ``None`` on each other row, and for an org off
    #: ``CONNECT_GUIDE_ORGS``. The row then offers "Connect again".
    link_attention: str | None = None
    last_error: str | None = None
    setup_href: str | None = None
    can_disconnect: bool = False
    detail: dict[str, str] = Field(default_factory=dict)
    #: IN-8c (D98): the admin that an OAuth MCP connection acts as, from
    #: ``connected_by``. ``None`` on every other row, and while
    #: ``MCP_OAUTH_ENABLED`` is off.
    acts_as: str | None = None
    #: IN-8c: the caller may start an OAuth consent for this MCP row. Only
    #: with the flag on, and only for ``integrations:manage``.
    can_connect: bool = False
    #: INT-WALK-2 (task 5187): the last console Test of an MCP row, as
    #: ``mcp.StoredServer.last_test`` reads it. ``None`` on every other row,
    #: and on an MCP row that no Test reached since its last save.
    last_test: LastTestOut | None = None
    #: INT-WALK-2: ``MCP_TEST_STATE_ORGS`` holds the org of the session. On an
    #: MCP row only. The console then reads ``last_test`` for the state chip.
    #: The flag rides on the row, so the console needs no second read.
    test_state: bool = False
    #: WS-STU I9b-2: the registry id and the consent of an ORG row of the
    #: registry, which the body of an account approval names
    #: (``POST /studio/packages/{id}/versions/{n}/approval/account``).
    #: ``None`` on a member row and on each row outside the registry. Neither
    #: is a secret.
    connection_id: str | None = None
    consent_id: str | None = None
    #: CSY-12 (task 5300): the health of an MCP row, from the chat's turns
    #: (``acb_common.mcp_health``). Only while ``MCP_SERVER_HEALTH_ORGS`` holds
    #: the org, and only for a server that a turn reached. ``None`` otherwise.
    health: HealthOut | None = None
    #: FLOW-1 (§3.11.3): the state of an ``api:`` row, from
    #: ``connect.attention``. ``None`` on each other row. Never ``finishing``.
    attention: str | None = None
    #: The reason codes of the closed list. Empty for ``none`` and ``None``.
    reasons: list[str] = Field(default_factory=list)
    #: ``{"scopes": [{id, title}], "operations": [{id, title}]}``. Both
    #: lists are empty unless ``attention`` is ``more_access``.
    missing: dict[str, list[dict[str, str]]] = Field(default_factory=lambda: {
        "scopes": [], "operations": []})


class ConnectionsOut(BaseModel):
    connections: list[Row]
    #: The sources that could not be read, by name. Empty when all five read.
    unavailable: list[str] = Field(default_factory=list)
    #: LNK-4: ``LINK_CONNECTOR_ORGS`` holds the org of the session. The console
    #: shows "Pair a local connector" only when this is true.
    link_connectors: bool = False
    #: LNK-5: ``LINK_DOWNLOAD_ON`` is on. The pairing dialog shows its Download
    #: button only when this is true.
    link_download: bool = False
    #: CONN-11f: ``LINK_DOWNLOAD_MACOS_ON`` and ``LINK_DOWNLOAD_ON`` are on. The
    #: console shows "Download for macOS" only when this is true.
    link_download_macos: bool = False
    #: LCJ-1 (task 5677): ``CONNECT_GUIDE_ORGS`` holds the org of the session.
    #: The console shows "Connect Tally" and "Connect Business Central
    #: (on-premises)" only when this is true.
    connect_guide: bool = False


class McpTestOut(BaseModel):
    ok: bool
    tools: int | None = None
    error: str | None = None


def _org(user: UserContext) -> str:
    """The caller's organization, from the server. None is a 403 (R5)."""
    if not user.organization_id:
        raise HTTPException(status_code=403, detail="Forbidden: you are in no organization.")
    return str(user.organization_id)


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None and hasattr(value, "isoformat") else None


def _can_manage(user: UserContext) -> bool:
    return bool(user.has_permission(MANAGE_PERMISSION))


def _host_only(url: str | None) -> str:
    """The host of a URL. No scheme, user, port, path or query."""
    if not url:
        return ""
    try:
        return urlsplit(url).hostname or ""
    except ValueError:
        return ""


# ── API-10a-ui: an API connection whose template gained ops ────────────────

#: ``last_error`` of an API row that the admin must approve again (§2.2).
_ERR_OPS_CHANGED = "operations_changed"
#: ``last_error`` of an API row whose template does not load.
_ERR_NO_TEMPLATE = "template_unavailable"


async def _api_templates_of(db: Any, org: str,
                            conns: list[store.Connection]) -> dict[str, Any]:
    """``{template id: template or None}`` for each ``api:`` row, with ONE
    read (``api_org_templates.load_many``)."""
    names = sorted({c.provider.removeprefix("api:") for c in conns
                    if c.provider.startswith("api:")})
    if not names:
        return {}
    from gateway.connections import api_org_templates

    return await api_org_templates.load_many(db, org, names)


async def _approvals(db: Any, org: str, conns: list[store.Connection],
                     templates: dict[str, Any] | None = None) -> dict[str, str]:
    """``{row id: code}`` for each connected API row that serves no call.

    The call route answers 409 ``operations_changed`` when the row did not
    approve the ops of its template, and 404 when the template does not load.
    The list must not read such a row as usable, so it fails closed.
    *templates* is the answer of :func:`_api_templates_of`, when the caller
    has read it already.
    """
    api_rows = [c for c in conns
                if c.provider.startswith("api:") and c.status == store.STATUS_CONNECTED]
    if not api_rows:
        return {}
    from gateway.routes.api_connections import ops_approved

    if templates is None:
        templates = await _api_templates_of(db, org, api_rows)
    out: dict[str, str] = {}
    for conn in api_rows:
        template = templates.get(conn.provider.removeprefix("api:"))
        if template is None:
            out[conn.id] = _ERR_NO_TEMPLATE
        elif not ops_approved(conn, template):
            out[conn.id] = _ERR_OPS_CHANGED
    return out


def _with_attention(row: Row, conn: store.Connection, templates: dict[str, Any]) -> Row:
    """*row* with the three keys of §3.11.3 when *conn* is an ``api:`` row.

    ``connect.attention`` is the one rule. The list never passes
    ``finishing``. Each other row keeps ``attention`` ``None``."""
    if not conn.provider.startswith("api:"):
        return row
    from gateway.connections.api import connect

    found = connect.attention(conn.status, conn.last_error,
                              templates.get(conn.provider.removeprefix("api:")),
                              conn.provider_meta, conn.scopes)
    return row.model_copy(update=found.keys())


def _unapproved(row: Row, code: str | None) -> Row:
    """*row* as the console shows it when *code* says that no call works."""
    if code is None:
        return row
    status = store.STATUS_NEEDS_RECONNECT if code == _ERR_OPS_CHANGED else "error"
    return row.model_copy(update={"status": status, "last_error": code})


# ── The five sources ────────────────────────────────────────────────────────


def _registry_label(provider: str) -> str:
    """The name of a registry row. An API connection (``api:<template>``,
    API-5) takes the label of its connector-list row, so the console says
    "Zoho Books" and not "Api:Zoho Books". Each other row keeps its rule."""
    if provider == "zoho":
        return "Zoho CRM"
    if provider.startswith("api:"):
        from acb_common.connector_list import connector

        row = connector(provider)
        if row is not None:
            return str(row["label"])
    return provider.replace("_", " ").title()


def _api_scope_missing(conn: store.Connection) -> bool:
    """True for a connected ``api:`` row of a T1 template whose consent lacks
    the scope of an op (API-10c). The row then reads ``needs_reconnect``, as
    in the status route of API-2, so the console offers "Connect again".
    ``connect.missing_scopes`` is the one rule."""
    if conn.status != store.STATUS_CONNECTED or not conn.provider.startswith("api:"):
        return False
    from gateway.connections.api import connect

    template = _api_templates().template(conn.provider[len("api:"):])
    return template is not None and bool(connect.missing_scopes(template, conn.scopes))


def _registry_row(conn: store.Connection, user: UserContext) -> Row:
    """A row of the registry table. The Zoho CRM row is the first."""
    app = _app_of(conn.owning_app)
    detail: dict[str, str] = {}
    location = conn.provider_meta.get("location") if conn.provider_meta else None
    if location:
        detail["location"] = str(location)[:40]
    if conn.scopes:
        detail["scopes"] = str(len(conn.scopes))
    org_scope = conn.scope_kind == store.SCOPE_ORG
    return Row(
        id=f"{conn.provider}:{conn.id}",
        kind="oauth",
        provider=conn.provider,
        label=_registry_label(conn.provider),
        owning_app=app,
        scope=conn.scope_kind,
        owner=(conn.member_email if not org_scope else conn.connected_by) or None,
        # CRM-X0: `needs_reset` is the CRM's own state. The console has one
        # word for "an admin must act in the app". Its link opens the CRM,
        # and the CRM's banner leads to the setup hub and the start over.
        # API-10c: an API row whose consent lacks the scope of an op reads
        # ``needs_reconnect`` too.
        status=(
            store.STATUS_NEEDS_RECONNECT
            if conn.status == store.STATUS_NEEDS_RESET or _api_scope_missing(conn)
            else conn.status
        ),
        last_sync_at=_iso(conn.last_sync_at),
        last_error=store.safe_error_code(conn.last_error) if conn.last_error else None,
        setup_href=_row_href(app, conn.member_email, user),
        can_disconnect=org_scope and conn.status != store.STATUS_DISCONNECTED
        and _can_manage(user),
        detail=detail,
        connection_id=conn.id if org_scope else None,
        consent_id=conn.consent_id if org_scope else None,
    )


_MAILBOX_SQL = (
    "SELECT id, user_id, provider, email_address, sync_status, sync_error, "
    "last_synced_at FROM email_accounts ORDER BY created_at"
)

_WHATSAPP_SQL = (
    "SELECT id, user_id, owner_kind, phone_number, display_name, provider, "
    "sync_status, last_synced_at FROM wa_accounts ORDER BY created_at"
)

_MAIL_PROVIDERS = {"gmail": "gmail", "microsoft": "outlook", "imap": "imap"}


def _mailbox_row(r: Any) -> Row:
    # The same test as the Email app (``accounts.needs_reconnect``).
    from gateway.routes.email.transport.accounts import needs_reconnect

    if needs_reconnect(r.sync_status, r.sync_error):
        status, err = "needs_reconnect", _ERR_AUTH
    elif r.sync_status == "error":
        status, err = "error", _ERR_SYNC
    else:
        status, err = "connected", None
    return Row(
        id=f"mailbox:{r.id}",
        kind="mailbox",
        provider=_MAIL_PROVIDERS.get(str(r.provider), str(r.provider or "imap")),
        label=str(r.email_address),
        owning_app="email",
        scope="member",
        owner=str(r.user_id) if r.user_id else None,
        status=status,
        last_sync_at=_iso(r.last_synced_at),
        last_error=err,
        setup_href=_SETUP_HREF["email"],
        can_disconnect=False,
        detail={"provider": str(r.provider or "")},
    )


def _whatsapp_row(r: Any, user: UserContext) -> Row:
    from gateway.routes.whatsapp import reauth
    from whatsapp_ingestion.providers.factory import retired_reason

    # An old row of the retired personal bridge can still store 'live' (FO-70d).
    retired = retired_reason(getattr(r, "provider", None)) is not None
    failed = retired or r.sync_status == "error"
    # WS-20 WA-C4b: Meta refused the token of the number, as `_mailbox_row`
    # says it for a mailbox. It reads no flag, and a retired number wins.
    refused = reauth.needs_reconnect(r)
    # WS-WB WB-1a (whatsapp_bots.md §6.2): an org number has no member owner.
    # It lists at org scope, with no owner and no link into a member's inbox.
    # Always on, with no flag. Fence: tests/unit/test_wa_event_pipeline_r8.py.
    org_number = getattr(r, "owner_kind", None) == "org"
    owner = str(r.user_id) if r.user_id and not org_number else None
    return Row(
        id=f"whatsapp:{r.id}",
        kind="whatsapp",
        provider="whatsapp",
        label=str(r.display_name or r.phone_number),
        owning_app="whatsapp",
        scope="org" if org_number else "member",
        owner=owner,
        status=("needs_reconnect" if refused else "error" if failed else "connected"),
        last_sync_at=_iso(r.last_synced_at),
        last_error=(_ERR_AUTH if refused else _ERR_RETIRED if retired
                    else _ERR_SYNC if failed else None),
        setup_href=_row_href("whatsapp", owner, user),
        can_disconnect=False,
        detail={"provider": str(getattr(r, "provider", None) or "cloud")},
    )


def _is_mcp(conn: store.Connection) -> bool:
    """A registry row of an MCP server. :func:`_mcp_rows` lists it, once."""
    from gateway.connections import mcp as mcp_registry

    return (
        conn.provider.startswith(mcp_registry.PREFIX)
        and conn.owning_app == mcp_registry.OWNING_APP
    )


def _mcp_status(srv: Any) -> str:
    """The console status of one MCP server. IN-8b: an OAuth row whose
    refresh token died shows ``needs_reconnect``, not ``disconnected``, so an
    admin sees that a new consent repairs it (§3.6.7, O8)."""
    if getattr(srv, "status", None) == store.STATUS_NEEDS_RECONNECT:
        return store.STATUS_NEEDS_RECONNECT
    return "connected" if srv.enabled else "disconnected"


def _mcp_oauth_on() -> bool:
    """``MCP_OAUTH_ENABLED``, through its one reader. A broken import of the
    OAuth module reads as off, so the console never loses its MCP rows."""
    try:
        from gateway.connections import mcp_oauth
    except Exception:  # the class only
        return False
    return mcp_oauth.oauth_enabled()


def _mcp_can_connect(srv: Any, user: UserContext, oauth_on: bool) -> bool:
    """IN-8c: the row offers Connect (or Reconnect) to this caller.

    The flag is on, the caller holds ``integrations:manage``, and the row is
    an http server with a url that is not disabled. A row with a stored
    header map is a key connection, so it offers no consent. An OAuth row
    always offers one, because a new consent repairs ``needs_reconnect``
    and a reconnect by another admin changes who it acts as (§3.6.9)."""
    if not (oauth_on and _can_manage(user)):
        return False
    if srv.transport == "stdio" or not srv.url or srv.status == store.STATUS_DISCONNECTED:
        return False
    return bool(srv.oauth) or not srv.header_names


#: The detail key of the console, and the key of ``provider_meta.connector``
#: that a link row sends under it. BC-OP-4a (BC-D3): ``connector_kind`` holds
#: ``connector.kind``, so it does not clash with the row field ``kind``.
_LINK_DETAIL_KEYS = (
    ("machine", "machine"),
    ("version", "version"),
    ("notice_accepted_at", "notice_accepted_at"),
    ("connector_kind", "kind"),
)


@dataclass(frozen=True)
class _LinkLive:
    """What the list shows of one ``link`` row beyond its stored state.
    ``status`` is ``None`` to keep the stored one. ``entry`` is the input of
    the one rule of LCJ-5 (``mcp.link_down_states``)."""

    status: str | None
    last_error: str | None
    last_sync_at: str | None
    first_poll_at: str | None
    entry: tuple[Any, Any, bool]


async def _link_live_facts(org: str, srv: Any, status: str,
                           detail: dict[str, str]) -> _LinkLive | None:
    """The live facts of one ``link`` row, or ``None`` to show the stored row.

    * LNK-4c (§3.8.6): a ``connected`` row reads its health key. One read
      for each link row, and none when the org is off ``LINK_CONNECTOR_ORGS``.
      A fault keeps the stored row.
    * LCJ-1b (task 5826): a row that waits for its first poll keeps its
      stored status and error, as the Test and the run filters read them. The
      poll time of a first poll with the source up rides in its own field.

    The list writes no row. *detail* takes ``copy_at``."""
    from gateway.connections import mcp as mcp_registry

    if status == "connected":
        view = await mcp_registry.link_view(org, srv)
        if view is None:
            return None
        if view.copy_at:
            detail["copy_at"] = view.copy_at
        return _LinkLive(
            status="error" if view.code else None,
            last_error=view.code or None,
            last_sync_at=_iso(view.polled_at) if view.polled_at is not None else None,
            first_poll_at=None,
            entry=(srv, view.polled_at or srv.last_sync_at, False),
        )
    if status == store.STATUS_NEEDS_RECONNECT:
        shown = await mcp_registry.link_display_state(org, srv)
        first = (_iso(shown.polled_at) if shown is not None and shown.code is None
                 and shown.polled_at is not None else None)
        return _LinkLive(status=None, last_error=None, last_sync_at=None,
                         first_poll_at=first, entry=(srv, None, shown is not None))
    return None


async def _mcp_rows(org: str, user: UserContext) -> list[Row]:
    """The MCP servers of *org*, from the registry (IN-4). Never a header."""
    from gateway.connections import mcp as mcp_registry
    from gateway.connections import mcp_health_probe

    oauth_on = _mcp_oauth_on()
    test_on = mcp_test_state_allowed(org)
    guide_on = connect_guide_allowed(org)
    out: list[Row] = []
    servers = await mcp_registry.list_servers(org)
    # CSY-12: one read of the health of each server. Off, no read.
    health = await _mcp_health(org, [srv.name for srv in servers],
                               live={srv.name for srv in servers if mcp_health_probe.live(srv)})
    #: LCJ-5: ``(server, polled_at, first_poll)`` of each link row, for the one rule.
    down: list[tuple[Any, Any, bool]] = []
    for srv in servers:
        detail = {
            "name": srv.name,
            "transport": srv.transport,
            "agent_scope": ", ".join(srv.agent_scope),
            # H-300: the console draws this key as a switch, not as text.
            "always_confirm": "true" if srv.always_confirm else "false",
            # MCP-C2: a switch too. The one parse is ``StoredServer``.
            "read_only_key": "true" if srv.read_only_key else "false",
        }
        if srv.description:
            # CSY-7: the panel edits it in place, so it is not a line of text.
            detail["description"] = srv.description
        host = _host_only(srv.url)
        if host:
            detail["host"] = host
        if srv.transport == mcp_registry.LINK_TRANSPORT:
            # LNK-4: the facts the console draws on the row of a local
            # connector. Display facts only, never a credential (§3.8.3).
            for key, source in _LINK_DETAIL_KEYS:
                if srv.connector.get(source):
                    detail[key] = srv.connector[source]
        status = _mcp_status(srv)
        last_error = (store.safe_error_code(srv.last_error)
                      if srv.status == store.STATUS_NEEDS_RECONNECT and srv.last_error
                      else None)
        last_sync_at: str | None = None
        link_first_poll_at: str | None = None
        if srv.transport == mcp_registry.LINK_TRANSPORT and srv.connection_id:
            live = await _link_live_facts(org, srv, status, detail)
            if live is not None:
                status = live.status or status
                last_error = live.last_error if live.status else last_error
                last_sync_at, link_first_poll_at = live.last_sync_at, live.first_poll_at
                if guide_on:
                    down.append(live.entry)
        out.append(Row(
            id=f"mcp:{srv.name}",
            kind="mcp",
            provider="mcp",
            label=srv.label or srv.name,
            owning_app="integrations",
            scope="org",
            owner=None,
            status=status,
            last_sync_at=last_sync_at,
            link_first_poll_at=link_first_poll_at,
            # IN-8b: the safe code of a row that needs an admin, never a token.
            last_error=last_error,
            setup_href=_SETUP_HREF["integrations"],
            can_disconnect=_can_manage(user),
            detail=detail,
            # IN-8c (D98): who the connection acts as. Dark with the flag.
            acts_as=(srv.connected_by or None) if oauth_on and srv.oauth else None,
            can_connect=_mcp_can_connect(srv, user, oauth_on),
            last_test=LastTestOut(**srv.last_test) if srv.last_test else None,
            test_state=test_on,
            connection_id=srv.connection_id or None,
            consent_id=srv.consent_id or None,
            health=HealthOut(**health[srv.name]) if srv.name in health else None,
        ))
    if down:
        # LCJ-5: the one rule of the bell. It reads the working week once, and
        # only when a row has been quiet for 2 clock hours.
        states = await mcp_registry.link_down_states(org, down)
        out = [row.model_copy(update={"link_attention": states[row.detail["name"]].state})
               if row.detail.get("transport") == mcp_registry.LINK_TRANSPORT
               and row.detail.get("name") in states else row
               for row in out]
    return out


async def _mcp_health(org: str, names: list[str], *,
                      live: AbstractSet[str] = frozenset()) -> dict[str, dict[str, Any]]:
    """CSY-12: the health of each server of *names*, for an org with
    ``MCP_SERVER_HEALTH_ORGS`` on. Empty with the flag off, and on a fault
    (``mcp_health.read_health`` never raises but a cancel). A server of
    *live* (enabled and connected) with an open breaker gets one background
    probe (``mcp_health_probe.schedule``). A disabled server gets none."""
    from acb_common import mcp_health
    from gateway.connections import mcp_health_probe

    if not mcp_health.health_org_allowed(org):
        return {}
    health = await mcp_health.read_health(org, names)
    # §3.6 rule 5: an open breaker starts one background probe. The list
    # does not wait on it.
    mcp_health_probe.schedule(
        org, [n for n, h in health.items() if h["breaker_open"] and n in live])
    return health


#: The names of one org's stored keys. No ``encrypted`` column, so no value.
_KEY_NAMES_SQL = (
    "SELECT provider, service FROM provider_keys "
    "WHERE organization_id = :org_id AND credential_type = 'integration' "
    "ORDER BY provider"
)


async def _key_names(org: str) -> list[dict[str, Any]]:
    """Through the one key-store query site of ``routes/integrations.py``."""
    return await integrations._db_query(_KEY_NAMES_SQL, org_id=org)


def _key_groups(names: list[dict[str, Any]]) -> dict[str, list[str]]:
    """The stored providers of each service, by the prefix of the provider.

    The ONE grouping, for the list and for the delete, so a listed key row is
    removable exactly when the delete can reach it. A legacy row with no colon
    forms a group of its own and is never removable here.
    """
    groups: dict[str, list[str]] = {}
    for item in names:
        provider = str(item["provider"])
        groups.setdefault(provider.split(":", 1)[0], []).append(provider)
    return groups


def _key_removable(service: str, providers: list[str]) -> bool:
    return service in integrations._SETUP_GUIDES and all(":" in p for p in providers)


async def _key_rows(org: str, user: UserContext) -> list[Row]:
    """One row for each service that holds a stored key. Never a value."""
    out: list[Row] = []
    for service, providers in _key_groups(await _key_names(org)).items():
        guide = integrations._SETUP_GUIDES.get(service, {})
        out.append(Row(
            id=f"key:{service}",
            kind="api_key",
            provider=service,
            label=str(guide.get("label") or service),
            owning_app="integrations",
            scope="org",
            status="configured",
            setup_href=_SETUP_HREF["integrations"],
            can_disconnect=_can_manage(user) and _key_removable(service, providers),
            detail={"keys": str(len(providers)), "key_names": ", ".join(sorted(providers))},
        ))
    return out


async def build_rows(
    org: str, user: UserContext, *, sources: AbstractSet[str] | None = None,
) -> tuple[list[Row], list[str]]:
    """Every connection of *org*, sorted, and the sources that failed to read.

    *sources* names the sources to read, for a caller that needs a few of them
    (OB-15a, ``gateway.connect_surfaces``). ``None`` reads each one. The rows
    hold the connections of every member, so a caller that serves a member
    must keep that member's own rows only."""
    rows: list[Row] = []
    unavailable: list[str] = []

    async def _source(name: str, read: Any) -> None:
        if sources is not None and name not in sources:
            return
        try:
            rows.extend(await read())
        except Exception as exc:  # one broken source must not blank the console
            # The class only: a DB message can echo a bound value.
            _log.warning("connections.source_failed", source=name, error=type(exc).__name__)
            unavailable.append(name)

    async def _registry() -> list[Row]:
        async with tenant_session(org) as db:
            conns = await store.list_all(db, org)
            templates = await _api_templates_of(db, org, conns)
            stale = await _approvals(db, org, conns, templates)
        # An MCP server is listed by ``_mcp`` in its own row shape (H).
        return [_with_attention(_unapproved(_registry_row(c, user), stale.get(c.id)), c, templates)
                for c in conns if not _is_mcp(c)]

    async def _mailboxes() -> list[Row]:
        async with tenant_session(org) as db:
            return [_mailbox_row(r) for r in (await db.execute(text(_MAILBOX_SQL))).fetchall()]

    async def _numbers() -> list[Row]:
        async with tenant_session(org) as db:
            found = (await db.execute(text(_WHATSAPP_SQL))).fetchall()
        return [_whatsapp_row(r, user) for r in found]

    async def _mcp() -> list[Row]:
        return await _mcp_rows(org, user)

    async def _keys() -> list[Row]:
        return await _key_rows(org, user)

    await _source("registry", _registry)
    await _source("mailboxes", _mailboxes)
    await _source("whatsapp", _numbers)
    await _source("mcp", _mcp)
    await _source("keys", _keys)
    rows.sort(key=lambda r: (r.owning_app, r.label.lower(), r.id))
    return rows, unavailable


# ── GET ─────────────────────────────────────────────────────────────────────


@router.get(
    "/connections", response_model=ConnectionsOut,
    dependencies=[require_permission(READ_PERMISSION)],
)
async def list_connections(
    user: UserContext = Depends(get_current_user),
) -> ConnectionsOut:
    """Every connection of the caller's organization, in one row shape.

    No credential, no message and no free text from a provider.
    """
    rows, unavailable = await build_rows(_org(user), user)
    from acb_auth import connector_download, connector_pairing

    return ConnectionsOut(
        connections=rows, unavailable=unavailable,
        link_connectors=connector_pairing.link_connector_allowed(user.organization_id),
        link_download=connector_download.download_on(),
        link_download_macos=connector_download.download_macos_on(),
        connect_guide=connect_guide_allowed(user.organization_id),
    )


def connect_guide_allowed(organization_id: object) -> bool:
    """``CONNECT_GUIDE_ORGS`` holds the org, or ``*`` (LCJ-1, task 5677).

    The parsing lives in ``acb_common.guide_flags``, so the orchestrator
    reads the same rule (LCJ-1d)."""
    from acb_common.guide_flags import connect_guide_allowed as _allowed

    return _allowed(organization_id)


def mcp_test_state_allowed(organization_id: object) -> bool:
    """``MCP_TEST_STATE_ORGS`` holds the org, or ``*`` (INT-WALK-2).

    The ONE reader of the flag. Default off. The org comes from the session,
    never from the request (R5). It reads the value on each call, so a SIGHUP
    reload applies a change."""
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "mcp_test_state_orgs", "") or "")
    listed = {part.strip().lower() for part in raw.split(",") if part.strip()}
    return "*" in listed or org in listed


# ── Used by (IN-10a) ────────────────────────────────────────────────────────

#: The row kinds that carry no connection name: no list exists for them.
_NO_NAME_PREFIXES = frozenset({"mailbox", "whatsapp", "key"})


def _users_out(found: Any | None) -> dict[str, Any]:
    """The answer of the used-by read. *found* is a ``used_by.UsedBy``, or
    None for a row with no connection name (``listable`` false)."""
    from gateway.connections import used_by

    if found is None:
        zero = dict.fromkeys(used_by.KINDS, 0)
        return {"available": True, "listable": False, "items": [],
                "total": zero, "hidden": dict(zero)}
    return {
        "available": True, "listable": True,
        "items": [{"kind": i.kind, "id": i.id, "name": i.name} for i in found.items],
        "total": dict(found.total), "hidden": dict(found.hidden),
    }


async def _named_row(db: Any, org: str, connection_id: str) -> Any | None:
    """The registry row of *connection_id* in *org*, as the list shows it, or
    None. An MCP row is ``mcp:<name>``. Each other row is
    ``<provider>:<uuid>``, and an MCP row never answers to that form."""
    provider, key = _split_id(connection_id)
    if provider == "mcp":
        from gateway.connections import mcp as mcp_registry

        rows = await store.list_by_prefix(db, org, mcp_registry.PREFIX, mcp_registry.OWNING_APP)
        return next((c for c in rows if c.provider == connection_id), None)
    conn = await store.get_by_id(db, org, key)
    if conn is None or conn.provider != provider or _is_mcp(conn):
        return None
    return conn


@router.get(
    "/connections/{connection_id}/users",
    dependencies=[require_permission(READ_PERMISSION)],
)
async def connection_users(
    connection_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Each app, workflow and skill of the org that names this connection
    (IN-10a, spec §3.7 rule 2).

    Dark: while ``STUDIO_CONNECTION_GATE_ORGS`` does not hold the org, it
    answers ``{"available": false}`` and reads nothing. A mailbox, a WhatsApp
    number and a key row have no connection name, so ``listable`` is false.
    The caller sees the name of an item only when the reader of that item
    lets the caller open it. Each other item is a count in ``hidden``
    (``connections/used_by.py``). An id of another org is 404.
    """
    from acb_common.studio_flags import connection_gate_on
    from gateway.connections import used_by

    org = _org(user)
    if not connection_gate_on(org):
        return {"available": False}
    provider, _key = _split_id(connection_id)
    if provider in _NO_NAME_PREFIXES:
        return _users_out(None)
    async with tenant_session(org) as db:
        conn = await _named_row(db, org, connection_id)
        if conn is None:
            raise _not_found()
        kind = "mcp" if _is_mcp(conn) else "oauth"
        name = used_by.connection_name_of(
            {"id": connection_id, "kind": kind, "provider": conn.provider})
        if name is None:
            return _users_out(None)
        found = await used_by.read_used_by(
            db, name, viewer=user.email,
            can_open_workflows=bool(user.can_use_feature(used_by.WORKFLOWS_FEATURE)))
    return _users_out(found)


# ── Disconnect ──────────────────────────────────────────────────────────────


def _audit(user: UserContext, org: str, target: str, **payload: Any) -> None:
    """One audit event of a disconnect (spec §4.4), through the one helper."""
    integrations.audit_integration(
        user, org, target, action="integration.disconnect", **payload,
    )


def _member_refusal(setup_href: str | None) -> HTTPException:
    """The 409 of a member connection. *setup_href* is None when the caller has
    no place to go: a WhatsApp number of another member."""
    return HTTPException(
        status_code=409,
        detail={"code": "member_connection", "setup_href": setup_href},
    )


#: The 409 of an org WhatsApp number. The console shows its message.
ORG_NUMBER_REFUSAL = {
    "code": "org_number",
    "message": branded("Metorite cannot disconnect an organization's WhatsApp "
                       "number from this page yet. Contact support to remove it."),
}


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Connection not found.")


def _split_id(connection_id: str) -> tuple[str, str]:
    """The provider and the key of a row id.

    An API connection (API-2) has the provider ``api:<template>``, so its
    row id is ``api:<template>:<uuid>``. It splits at the LAST colon. Each
    other id splits at the first one, because an MCP server name and a key
    service can hold no colon, and a registry id ends with a uuid.
    """
    if connection_id.startswith("api:"):
        prefix, sep, rest = connection_id.rpartition(":")
    else:
        prefix, sep, rest = connection_id.partition(":")
    if not sep or not prefix or not rest:
        raise _not_found()
    return prefix, rest


async def _member_row(org: str, sql: str, key: str) -> Any | None:
    """The row of a member connection of *org*, or None for an unknown id."""
    try:
        uuid.UUID(key)
    except ValueError:
        return None
    async with tenant_session(org) as db:
        return (await db.execute(text(sql), {"id": key})).first()


def _api_templates() -> Any:
    """The T1 templates (``connections/api``), imported late as the other
    disconnect paths are."""
    from gateway.connections import api as api_templates

    return api_templates


async def _disconnect_registry(org: str, provider: str, key: str, user: UserContext) -> Row:
    async with tenant_session(org) as db:
        conn = await store.get_by_id(db, org, key)
    if conn is None or conn.provider != provider:
        raise _not_found()
    if conn.scope_kind != store.SCOPE_ORG:
        raise _member_refusal(_row_href(_app_of(conn.owning_app), conn.member_email, user))
    if conn.provider == "zoho" and conn.owning_app == "crm":
        from gateway.routes.crm.connection import disconnect_zoho

        after = await disconnect_zoho(org)
    elif conn.provider == "github" and conn.owning_app == "integrations":
        # IN-7: GitHub deletes the blob AND the old `provider_keys` row. GitHub
        # cannot revoke a device-flow token without the client secret, so there
        # is no revoke call to make.
        from gateway.connections import github as github_connection

        await github_connection.disconnect(org)
        async with tenant_session(org) as db:
            after = await store.get_by_id(db, org, conn.id)
    elif conn.provider == "api:zoho_books" and conn.owning_app == "integrations":
        # API-2: revoke the refresh token at Zoho, then the store disconnect,
        # under the connect lock of the Books flow.
        from gateway.routes.integrations_api_connect import disconnect_books

        after = await disconnect_books(org)
    elif conn.provider == "api:salesforce" and conn.owning_app == "integrations":
        # API-11: revoke the token at the SEALED host, then drop the blob.
        from gateway.routes.integrations_api_connect import disconnect_salesforce

        after = await disconnect_salesforce(org)
    elif conn.provider.startswith("api:") and conn.owning_app == "integrations" and (
            conn.provider[len("api:"):] not in _api_templates().TEMPLATES):
        # API-8a S3b: an org template. The template row and the sealed key go
        # in one transaction, under the connect lock.
        from gateway.routes.integrations_api_connect import disconnect_org_template

        after = await disconnect_org_template(org, conn.provider)
    else:
        async with tenant_session(org) as db:
            after = await store.disconnect(db, org, conn.id)
    if after is None:
        raise _not_found()
    # FLOW-1: a T1 template loads with no read. The row is disconnected now,
    # so the state does not depend on an org template.
    name = after.provider.removeprefix("api:")
    return _with_attention(_registry_row(after, user), after,
                           {name: _api_templates().template(name)})


async def _disconnect_keys(org: str, service: str, user: UserContext) -> dict[str, Any]:
    providers = _key_groups(await _key_names(org)).get(service, [])
    if not providers or not _key_removable(service, providers):
        raise _not_found()
    suffixes = [p.split(":", 1)[1] for p in providers]
    # Check the whole request before the first delete, as the key route does.
    try:
        for suffix in suffixes:
            env_var = integrations._guide_env_var(service, suffix)
            if env_var is not None:
                integrations._refuse_unsafe_env_writes([(env_var, "")], actor=user.email)
                integrations._refuse_provider_key_without_byok([env_var])
    except HTTPException as exc:
        if exc.status_code != 403:
            raise
        raise HTTPException(status_code=409, detail={
            "code": "key_locked",
            "message": branded("Metorite locks this key, so an admin cannot remove it here."),
        }) from None
    for suffix in suffixes:
        await integrations.delete_integration_key(
            integrations.IntegrationKeyDelete(service=service, key_name=suffix), user=user,
        )
    return {"removed": True}


@router.post(
    "/connections/{connection_id}/disconnect",
    dependencies=[require_permission(MANAGE_PERMISSION)],
)
async def disconnect_connection(
    connection_id: str,
    user: UserContext = Depends(get_current_user),
) -> Any:
    """Disconnect an org connection. A member connection is 409.

    A Zoho row reuses the CRM disconnect. An MCP row reuses the MCP delete
    and a key row reuses the key delete. An id that is unknown, or that
    belongs to another organization, is 404.
    """
    org = _org(user)
    provider, key = _split_id(connection_id)
    if provider == "mailbox":
        if await _member_row(
            org, "SELECT 1 FROM email_accounts WHERE id = CAST(:id AS uuid)", key,
        ) is None:
            raise _not_found()
        raise _member_refusal(_SETUP_HREF["email"])
    if provider == "whatsapp":
        number = await _member_row(
            org, "SELECT user_id, owner_kind FROM wa_accounts "
                 "WHERE id = CAST(:id AS uuid)", key,
        )
        if number is None:
            raise _not_found()
        if number[1] == "org":
            # WS-WB WB-1b: an org number has no member to send the admin to,
            # and its full disconnect is WB-3 (whatsapp_bots.md §14.2).
            raise HTTPException(status_code=409, detail=ORG_NUMBER_REFUSAL)
        raise _member_refusal(_row_href("whatsapp", number[0], user))
    if provider == "mcp":
        # IN-4: the registry row and any old ``mcp_servers`` row of the org.
        from gateway.connections import mcp as mcp_registry

        if not await mcp_registry.remove(org, key, actor=user.email):
            raise _not_found()
        result: Any = {"removed": True}
    elif provider == "key":
        result = await _disconnect_keys(org, key, user)
    else:
        result = await _disconnect_registry(org, provider, key, user)
    _audit(user, org, connection_id, provider=provider, outcome="disconnected")
    return result


# ── MCP test, with the stored headers ───────────────────────────────────────


@router.post(
    "/mcp/{name}/test", response_model=McpTestOut,
    dependencies=[require_permission(MANAGE_PERMISSION)],
)
async def run_stored_mcp_test(
    name: str,
    user: UserContext = Depends(get_current_user),
) -> McpTestOut:
    """Test an MCP server of the caller's organization with its STORED headers.

    The list returns no header since IN-0, so the browser cannot send them.
    Since IN-4 the headers come out of the encrypted registry blob, through
    ``gateway.connections.mcp.get_one`` inside ``tenant_session(org)``.
    Since task 4625 the Test is an MCP ``initialize`` and ``tools/list``
    (``mcp_tools.handshake``), through the pinned client of the one URL guard
    (``gateway/outbound_guard.py``). A refused URL sends no request. The answer holds a short code and never a
    header, a URL or a provider message.
    """
    from gateway.connections import mcp as mcp_registry
    from gateway.connections import mcp_probe, mcp_tools

    org = _org(user)
    try:
        srv = await mcp_registry.get_one(org, name)
    except Exception as exc:  # the class only: a DB message can echo a value
        _log.warning("mcp.test_read_failed", name=name, error=type(exc).__name__)
        return McpTestOut(ok=False, error="request_failed")
    if srv is None:
        raise HTTPException(status_code=404, detail=f"MCP server '{name}' not found.")
    if srv.transport == mcp_registry.LINK_TRANSPORT:
        out = await _link_test(org, srv)
        if out.ok:
            # CSY-12: a link row gets no read probe, so a Test that passes (a
            # fresh poll) is how an admin closes its breaker and bell row.
            from acb_common import mcp_health

            await mcp_health.answered(org, srv.name)
        return out
    url = srv.url
    if srv.transport == "stdio":
        return McpTestOut(ok=False, error="stdio_unsupported")
    if not url:
        return McpTestOut(ok=False, error="no_url")
    headers = dict(srv.headers)
    if srv.oauth:
        # WS-54 IN-8a (review of #931): the Test of an OAuth server sends the
        # stored bearer, the header that a run sends. With the flag off it
        # sends none, as before.
        try:
            bearer, extra = await mcp_registry.oauth_test_header(org, name)
        except Exception as exc:  # the class only
            _log.warning("mcp.test_read_failed", name=name, error=type(exc).__name__)
            return McpTestOut(ok=False, error="request_failed")
        if bearer == mcp_registry.TEST_BEARER_EXPIRED:
            await _record_test(org, srv, ok=False, code=mcp_registry.TEST_BEARER_EXPIRED)
            return McpTestOut(ok=False, error="token_expired")
        headers.update(extra)
    # Task 4625: a real MCP handshake through the pinned client. A plain GET
    # said "answered" for any web page that gave a status under 500.
    try:
        tools = await mcp_tools.handshake(replace(srv, headers=headers))
    except Exception as exc:  # the class and a code only: a message can echo a header
        code = mcp_probe.failure_code(exc)
        _log.warning("mcp.test_failed", name=name, code=code, error=type(exc).__name__,
                     actor=user.email)
        await _record_test(org, srv, ok=False, code=code)
        return McpTestOut(ok=False, error=code)
    await _record_test(org, srv, ok=True)
    # CSY-12: a Test that passed is an answer. It closes the breaker and the
    # note of the server. With MCP_SERVER_HEALTH_ORGS off it writes nothing.
    from acb_common import mcp_health

    await mcp_health.answered(org, srv.name)
    return McpTestOut(ok=True, tools=tools)


async def _link_test(org: str, srv: Any) -> McpTestOut:
    """LNK-4b part (d) (§3.8.6): the Test of a ``link`` row makes no call.

    It reads the row and its health key, through ``mcp_registry.link_view``.
    An org off ``LINK_CONNECTOR_ORGS`` answers ``link_off`` with no Redis
    read. A row in ``needs_reconnect`` with ``link_revoked`` answers it. A
    waiting row (no code) first takes the row write of the run read, for
    that one row (task 5860), so a fresh poll makes it ``connected``. A row
    that still waits answers ``link_no_poll``. A Redis fault
    answers ``link_no_poll``, because the run read also drops the row then and
    no fresh poll is proven. A fresh poll with the source up answers ok with
    no tool count."""
    from acb_auth import connector_pairing
    from gateway.connections import mcp as mcp_registry

    if not connector_pairing.link_connector_allowed(org):
        return McpTestOut(ok=False, error="link_off")
    if getattr(srv, "status", None) == store.STATUS_NEEDS_RECONNECT:
        if srv.last_error == mcp_registry.LINK_REVOKED:
            return McpTestOut(ok=False, error=mcp_registry.LINK_REVOKED)
        row = await mcp_registry.settle_link_row(org, srv)
        if row is None or row.status == store.STATUS_NEEDS_RECONNECT:
            return McpTestOut(ok=False, error=mcp_registry.LINK_NO_POLL)
    view = await mcp_registry.link_view(org, srv) if srv.connection_id else None
    if view is None:
        return McpTestOut(ok=False, error=mcp_registry.LINK_NO_POLL)
    if view.code:
        return McpTestOut(ok=False, error=view.code)
    return McpTestOut(ok=True)


async def _record_test(org: str, srv: Any, *, ok: bool, code: str | None = None) -> None:
    """INT-WALK-2 (task 5187): keep the result on the row, for the console.

    A failed write logs the class only and never changes the answer of the
    Test. A read failure, a stdio row and a row with no URL record nothing,
    because no Test of the server ran."""
    from gateway.connections import mcp as mcp_registry

    try:
        await mcp_registry.record_test(org, srv, ok=ok, code=code)
    except Exception as exc:  # the class only: a DB message can echo a value
        _log.warning("mcp.test_record_failed", name=srv.name, error=type(exc).__name__)
