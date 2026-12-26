"""The rows of "Connect your work" (OB-15a, task 1356).

Spec: ``project-docs/specs/onboarding.md`` §12.4. The panel ranks the surfaces,
and each row says what it unlocks, who connects it and its live state. This
module answers the last two. The words and the rank live in the workbench
(``connectWorkModel.ts``), beside the preset that ranks them.

**No second list (D96).** The state comes from the read model of the one
connection registry, ``integrations_connections.build_rows``. The page of each
row comes from ``setup_href_for``, so a row opens the app's own connect flow.
This module holds no connection query, no OAuth flow and no credential.

**What a member learns.** ``build_rows`` reads each connection of the org, for
the console of an admin. A member gets a state from their OWN rows and from the
org's rows only. A row of a colleague never counts, and no label, address or
owner leaves this module.

**Two gates.** A surface that each member connects (``scope`` "member") opens
for the member. A surface of the org opens only for a member who holds the
permission of its connect route. Every other member reads "your admin connects
this", with no page to open. The CRM row also asks the access rule of the CRM
(``require_crm_access``), so a member who cannot open the CRM has no row.

**The import is a choice.** It is no connection, so it has no state. It shows
only to a member who may import, and it opens the settings of Projects, which
hold it (D81.5).

**No row for WhatsApp.** Nobody connects the WhatsApp of a person (D241.14). The
page of a member's old number only disconnects it, and that deletes its chats.

**Dark.** ``CONNECT_SURFACES_ORGS`` names the orgs. :func:`surfaces_on` is its
one reader. Off, the route answers 404 and the step is not in the setup list.
Fence: ``tests/unit/test_connect_surfaces.py`` and
``tests/unit/test_connect_surfaces_r8.py``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from acb_common import get_logger, get_settings

_log = get_logger("gateway.connect_surfaces")

#: The answers of ``state``. ``None`` is a row with no connection (the import).
CONNECTED, ATTENTION, NOT_CONNECTED, UNKNOWN = (
    "connected", "attention", "not_connected", "unknown")

#: Who connects a row.
YOU, ADMIN = "you", "admin"

#: The setup step that this panel does.
STEP_ID = "connect_surfaces"

Check = Callable[[str], bool]


@dataclass(frozen=True)
class Surface:
    """One row of the panel."""

    id: str
    #: The features the member needs to use the surface, all of them.
    features: tuple[str, ...]
    #: ``member``: each member connects their own. ``org``: an admin connects it.
    scope: str
    #: The connector whose app connects this surface (``connector_list.json``).
    #: ``None``: no connection, so no state.
    connector: str | None
    #: The provider ids and owning apps of the registry rows that count.
    providers: frozenset[str]
    #: The source of ``build_rows`` that holds the rows.
    source: str
    #: The permissions of the act of an org surface, all of them.
    permissions: tuple[str, ...] = ()
    #: The page, where ``setup_href_for`` names none.
    href: str | None = None


SURFACES: tuple[Surface, ...] = (
    Surface("mail", ("email",), "member", "mailbox",
            frozenset({"gmail", "outlook", "imap"}), "mailboxes"),
    # The Calendar app has no feature of its own: `feature:tasks` opens it (`nav.ts`).
    # Its consent comes back through the email router, which asks for `feature:email`.
    Surface("calendar", ("tasks", "email"), "member", "google_calendar",
            frozenset({"google_calendar", "outlook_calendar"}), "registry"),
    Surface("crm", ("crm",), "org", "zoho", frozenset({"zoho"}), "registry",
            permissions=("admin:access:manage",)),
    Surface("documents", ("knowledge",), "member", "google_drive",
            frozenset({"google_drive"}), "registry"),
    Surface("import", ("projects",), "org", None, frozenset(), "",
            permissions=("admin:access:manage",), href="/projects?app=settings"),
)


def surfaces_on(org: object) -> bool:
    """``CONNECT_SURFACES_ORGS`` holds *org*, or ``*``. No org is false."""
    name = str(org or "").strip().lower()
    if not name:
        return False
    raw = str(getattr(get_settings(), "connect_surfaces_orgs", "") or "")
    listed = {part.strip().lower() for part in raw.split(",") if part.strip()}
    return "*" in listed or name in listed


def _live(surface_id: str, org: str, member: str) -> bool:
    """The connect flow of the surface is on for this org and member.

    Each app owns its own flag, and this asks that flag's one reader. A row
    whose connect flow answers 404 would send the member to nothing."""
    if surface_id == "calendar":
        from gateway.calendar_sync.flags import read_allowed

        return read_allowed(org, member)
    if surface_id == "crm":
        from gateway.routes.crm.flags import crm_mirror_allowed

        return crm_mirror_allowed(org)
    if surface_id == "documents":
        from gateway.routes.knowledge.flags import knowledge_source_google_allowed

        return knowledge_source_google_allowed(org)
    if surface_id == "import":
        from gateway.routes.projects.imports import import_enabled

        return import_enabled()
    return True


def offered(org: str, member: str, *, permission: Check, feature: Check) -> list[Surface]:
    """The surfaces that this member sees, in the order of :data:`SURFACES`."""
    return [
        s for s in SURFACES
        if all(feature(f) for f in s.features)
        and (s.connector is not None or all(permission(p) for p in s.permissions))
        and _live(s.id, org, member)
    ]


def step_offered(org: str, member: str, feature: Check) -> bool:
    """The step ``connect_surfaces`` shows to this member.

    It needs the flag, and one surface beside mail that the member connects
    alone. Mail has a step of its own, and a step that only an admin can do
    would never tick for a member."""
    return surfaces_on(org) and any(
        s.scope == "member" and s.id != "mail"
        for s in offered(org, member, permission=lambda _p: False, feature=feature))


def _state(rows: Iterable[Any]) -> str:
    """One state for the rows of one surface. A row that needs work wins."""
    found = [r for r in rows if r.status != "disconnected"]
    if not found:
        return NOT_CONNECTED
    return CONNECTED if all(r.status == "connected" for r in found) else ATTENTION


def _counts(surface: Surface, row: Any, member: str) -> bool:
    """*row* is of this surface, and it is the org's or this member's own."""
    if row.provider not in surface.providers or row.scope != surface.scope:
        return False
    return surface.scope == "org" or (row.owner or "").strip().lower() == member


async def _native_crm(org: str) -> bool:
    """The org works in the CRM of Metorite, so it connects no outside CRM."""
    from gateway.routes.crm.connection import works_native

    return await works_native(org)


async def _crm_opens(user: Any) -> bool:
    """The CRM router admits *user*. It asks the router's own gate, so the access
    rule of the org has one copy. A member outside the rule never learns the
    state of the CRM. A fault reads as no, because the gate did not say yes."""
    from fastapi import HTTPException

    from gateway.routes.crm.access import require_crm_access

    try:
        await require_crm_access(user)
    except HTTPException:
        return False
    except Exception as exc:  # one fault costs one row, never the panel
        _log.warning("connect_surfaces.crm_access_failed", error=type(exc).__name__)
        return False
    return True


async def connect_surfaces(org: str, user: Any) -> list[dict[str, Any]]:
    """The rows for *user* in *org*: ``{id, who, state, href}``.

    *org* and *user* come from the session (R5). ``href`` is ``None`` when the
    member cannot do the act. ``state`` is ``unknown`` when the source did not
    answer, so a fault never reads as "not connected"."""
    from gateway.routes import integrations_connections as registry

    member = str(user.email or "").strip().lower()
    shown = offered(org, member, permission=user.has_permission, feature=user.can_use_feature)
    failed: set[str] = set()
    if any(s.id == "crm" for s in shown) and not await _crm_opens(user):
        shown = [s for s in shown if s.id != "crm"]
    if any(s.id == "crm" for s in shown):
        try:
            if await _native_crm(org):
                shown = [s for s in shown if s.id != "crm"]
        except Exception as exc:  # one fault costs one state, never the panel
            _log.warning("connect_surfaces.crm_mode_failed", error=type(exc).__name__)
            failed.add("crm")
    sources = frozenset(s.source for s in shown if s.source)
    rows, unavailable = (
        await registry.build_rows(org, user, sources=sources) if sources else ([], []))
    out: list[dict[str, Any]] = []
    for s in shown:
        may = s.scope == "member" or all(user.has_permission(p) for p in s.permissions)
        if s.connector is None:
            state = None
        elif s.source in unavailable or s.id in failed:
            state = UNKNOWN
        else:
            state = _state(r for r in rows if _counts(s, r, member))
        href = s.href or registry.setup_href_for(s.connector or "")
        out.append({
            "id": s.id,
            "who": YOU if may else ADMIN,
            "state": state,
            "href": href if may else None,
        })
    return out
