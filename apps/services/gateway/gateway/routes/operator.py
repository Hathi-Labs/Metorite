"""The operator door — seven acts on the tenant plane, all staff-only.

1. **Organization purge (CP-2g).** ``DELETE /internal/operator/organizations/
   {slug}`` destroys every tenant-plane row an organization owns. Since WS-17
   EM-G11f1c it also tears down each mailbox of the org, as the member purge
   does: :func:`plan_org_teardown` runs inside the purge, and
   ``finish_teardowns`` runs after it.
2. **Member removal (owner request, 2026-10-15).** ``DELETE /internal/operator/
   organizations/{slug}/members/{email}?mode=remove|purge&confirm=<email>``
   removes or purges ONE member of one organization. It runs the SAME
   in-transaction body as the admin routes (``routes/admin/members.py``
   ``remove_member_rows`` / ``purge_member_rows``), so a removal means one
   thing whichever door does it.
3. **Organization rename (CP-8, owner request, 2026-10-27).** ``PATCH
   /internal/operator/organizations/{slug}`` sets ``organization.display_name``.
   It runs the SAME UPDATE body as ``PATCH /admin/organization``
   (``routes/admin/organization.py`` ``rename_org_row``), after the same
   ``clean_display_name``. The slug never changes. Like the member door, it
   does not call the Customer Console: the BFF calls the Console's
   ``POST /registry/orgs/rename`` itself, after this door answered 200.

4. **Closing one public form (task 5900).** ``POST /internal/operator/forms/
   find`` names the organization of a public link. ``POST /internal/operator/
   organizations/{slug}/forms/{form_id}/close`` takes that ONE form off the
   public host for good (``routes/crm/forms.py`` ``take_down``). All companies
   share the host, so one bad page can harm each of them.

5. **Member add (task 6348, Ishaan, 2026-12-15).** ``POST /internal/operator/
   organizations/{slug}/members`` makes one person an ACTIVE member, through
   ``provision_member``, the one member writer of the in-app invite. "Assign
   seat" on the operator console calls it after the Console seated the
   person, so one operator act lets the person in.

6. **Make owner (task 6438, AROH-OPS).** ``POST /internal/operator/
   organizations/{slug}/members/{email}/make-owner`` adds the ``owner`` role
   to one member. The roles the member holds stay. It writes through
   ``resolve_assignable_roles`` and ``set_roles``, the seam of
   ``PUT /admin/members/{email}/roles``. The act is OPT-IN: an unset
   ``GATEWAY_OPERATOR_ACTS`` does not allow it, so Metorite does not change.

7. **Create a company (SGN-8, task 6621).** ``POST /internal/operator/
   organizations/{slug}/provision`` makes the company of ONE Console org, with
   its owner, through ``acb_auth.console_resolve.create_placed_org``. The
   bootstrap sweep uses the same function. The name and the owner come from
   the Console and never from the caller. The act is OPT-IN too.

**The ticket (OPC-ID-6, task 6975, dark).** Each act can name its person. With
``GATEWAY_OPERATOR_TICKET`` on, each of the seven writes also needs a ticket in
``X-Operator-Ticket``, which the Console made for one named person and one act.
The two reads and the two checks need none.

The operator console's BFF is the ONLY intended caller. It holds
``GATEWAY_OPERATOR_TOKEN`` server-side (the ``CUSTOMER_CONSOLE_OPERATOR_TOKEN``
idiom applied to the gateway). For the org purge it sequences the Console's
authority check FIRST (``organization.status == 'deleted'`` — terminal on the
lifecycle graph, so it cannot be un-entered between check and purge), and only
then calls this door. That ordering is fenced from the BFF side
(``operator_console/src/app/api/operator/purge/route.test.ts``).

⚠️ **The member door does NOT call the Customer Console.** The BFF calls the
Console's ``POST /registry/members/remove`` itself, with its own operator
token. The gateway's Console client holds a DEPLOYMENT key, which acts for a
member of the org, and an operator is not one.

## Two tokens, deliberately (repair round 1)

The gateway mounts ``require_authenticated`` as an APP-LEVEL dependency, and
these routes are intentionally NOT in ``PUBLIC_ROUTES`` — so a caller must first
clear the gateway's ordinary machine auth (``Authorization: Bearer`` with the
internal token), and THEN present the door's own credential in
``X-Operator-Token``. Review round 1's P0 was the first draft reading the
operator token from ``Authorization``: the app-level gate consumed that header
and refused every call — the door was a shipped no-op, green only against a
bare test app. The fix is NOT an auth exemption: the internal token alone must
never suffice (its unprovisioned-box fallback is ``LITELLM_MASTER_KEY`` — a
credential agents hold cannot double as an org-destroy credential), and the
operator token alone must not bypass the gateway's ordinary gate either. Both,
always. ``test_operator_door.py`` runs against the REAL ``gateway.main.app``
for exactly this reason.

Ship-dark: with ``GATEWAY_OPERATOR_TOKEN`` unset the door answers **503** on
every call that cleared the app-level gate — same posture as the Console's own
auth ("not configured" is a server state, not a caller error), and the state
every box is in until the owner writes the env. Deploy-side, ``/internal/*``
is additionally blocked at Caddy so the door is loopback-only.

R11: the org comes from the slug in the PATH, looked up server-side. That is
the operator's subject, the same shape as the org purge. The operator is
cross-tenant by design and names the tenant it acts on. No tenant comes from a
header, and no member identity becomes the actor.
"""
from __future__ import annotations

import os
import re
import secrets
import uuid
from dataclasses import dataclass
from functools import partial
from typing import Annotated, Any

from acb_auth import EffectiveAccess, UserContext, UserRole
from acb_auth.access import (
    mirror_identity_membership,
    mirror_membership_status,
    purge_identity_shadow,
)
from acb_auth.console_resolve import (
    ConsoleProvisionUnavailable,
    ConsoleTicketUnavailable,
    create_placed_org,
    placed_org,
    redeem_ticket_on_console,
)
from acb_auth.org_aliases import console_org_aliases
from acb_common import get_logger
from acb_common.provisioning import (
    AlreadyProvisioned,
    OwnerBelongsElsewhere,
    SlugOwnedByAnother,
    provision_local_organization,
)
from fastapi import APIRouter, Header, HTTPException, Query
from gateway.db import acting_as, bind_actor
from gateway.db import tenant_session as _tenant_session
from gateway.routes.admin._common import (
    find_member,
    invalidate_for,
    provision_member,
    record_admin_change,
    resolve_assignable_roles,
    roles_for_user,
    set_roles,
)
from gateway.routes.admin.members import (
    PurgeResult,
    purge_member_rows,
    remove_member_rows,
    sync_legacy_role,
)
from gateway.routes.admin.organization import clean_display_name, rename_org_row
from gateway.routes.email.memory_purge import RECORD_DETACHED_PURGES_SQL
from gateway.routes.email.teardown import (
    OrgScope,
    TeardownCounts,
    TeardownPlan,
    finish_teardowns,
    read_teardown_plans,
)
from pydantic import BaseModel, Field
from sqlalchemy import text

_log = get_logger("gateway.routes.operator")

#: The first statement of the org purge callback (EM-G11f1c, fix round 1).
#: It locks the org row until the purge commits. A mailbox connect inserts an
#: ``email_accounts`` row whose foreign key takes a KEY SHARE lock on that org
#: row, so it waits for the purge and then fails on the foreign key. No
#: mailbox can join the org between the plan read and the cascade.
ORG_LOCK_SQL = "SELECT 1 FROM organization WHERE id = CAST(:org AS uuid) FOR UPDATE"

router = APIRouter(prefix="/internal/operator", tags=["operator"])

#: The two member modes. ``remove`` is the soft off-boarding and the default,
#: because it is the reversible one. ``purge`` is the hard delete, and the
#: caller must name it.
_MEMBER_MODES = ("remove", "purge")

#: Who the audit entry names for an operator act. The operator is not a member
#: of the org, so no member address is the actor.
_OPERATOR_ACTOR = "operator"

#: LOG-2 (project_management_app.md §3.8a.4): the actor of a database session of
#: a door that changes a logged Projects table. Its channel is ``automation``.
#: Two doors do: the member door seals the personal tree and ends the person
#: roles, and the org purge deletes each project row by a cascade.
_SESSION_ACTOR = "system:operator"


class OrganizationRename(BaseModel):
    """The body of the rename door. It names the new name and nothing else.

    ⚠️ **Extra fields are refused (422).** The tenant comes from the PATH slug
    (R11). An ``organization_id`` or a ``slug`` here would be a caller who
    believes the body chose the tenant, or could move the slug.
    """

    model_config = {"extra": "forbid"}

    name: str


class ProvisionCheck(BaseModel):
    """The body of the CHECK mode of the provision door (SGN-8).

    The Console org does not exist yet at the check, so the caller must say the
    name and the owner that the create will send there. The WRITE takes no
    body: it reads both from the Console. Extra fields are refused (422).
    """

    model_config = {"extra": "forbid"}

    name: str = Field(min_length=1, max_length=500)
    owner_email: str = Field(min_length=3, max_length=254)


class FormLink(BaseModel):
    """The body of the find door: the public link of a form, or its token."""

    model_config = {"extra": "forbid"}

    link: str = Field(max_length=2000)


class FormClose(BaseModel):
    """The body of the close door. The org comes from the PATH (R11)."""

    model_config = {"extra": "forbid"}

    reason: str = Field(max_length=1000)
    #: The person at the operator console, for our own records. Empty for the
    #: break-glass token, which names nobody. The company never reads it.
    staff: str = Field(default="", max_length=320)


#: The token of a public link (``public_door.TOKEN_RE``), alone or after ``/f/``.
_LINK_RE = re.compile(r"(?:\A|/f/)([A-Za-z0-9_-]{43})(?:\Z|[/?#])")


#: The acts of the operator door. ``GATEWAY_OPERATOR_ACTS`` names the acts
#: that one deployment allows (task 6348). Unset or blank allows every act
#: except the opt-in acts below, so Metorite does not change. Aroh leaves
#: ``purge`` out of the list.
OPERATOR_ACTS = frozenset(
    {"purge", "rename", "form_find", "form_read", "form_close", "member_add",
     "member_remove", "member_make_owner", "organization_provision", "nudge_report"}
)

#: The acts that only an explicit ``GATEWAY_OPERATOR_ACTS`` entry allows
#: (task 6438). An unset or blank list keeps them OFF. ``member_make_owner``
#: gives a person the tenant ``owner`` role, and before this act no operator
#: door could give a role. So a deployment that did not name it keeps the
#: doors it had. ``organization_provision`` (SGN-8) makes a company with its
#: owner, so the same rule holds for it. ``nudge_report`` (WN-9) is a new read,
#: so it stays off until a deployment names it.
OPT_IN_ACTS = frozenset({"member_make_owner", "organization_provision", "nudge_report"})


def _operator_act_enabled(act: str) -> bool:
    raw = os.environ.get("GATEWAY_OPERATOR_ACTS", "").strip()
    if not raw:
        return act not in OPT_IN_ACTS
    return act in {a.strip() for a in raw.split(",") if a.strip()}


def _require_operator_token(presented: str | None, act: str) -> None:
    """Constant-time check of ``X-Operator-Token`` against the env.

    Reads the env per-request (not module-load) so tests and env reloads see
    the current value — and because a cached secret is a rotation hazard.
    Then it refuses an act that ``GATEWAY_OPERATOR_ACTS`` leaves out (403).
    Fence: tests/unit/test_operator_member_add.py.
    """
    if act not in OPERATOR_ACTS:
        raise ValueError(f"unknown operator act {act!r}")
    expected = os.environ.get("GATEWAY_OPERATOR_TOKEN", "").strip()
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="GATEWAY_OPERATOR_TOKEN is not configured",
        )
    presented = (presented or "").strip()
    if not presented or not secrets.compare_digest(presented, expected):
        raise HTTPException(status_code=401, detail="operator token refused")
    if not _operator_act_enabled(act):
        raise HTTPException(status_code=403, detail="act not enabled on this deployment")


_ORG_EXISTS_SQL = "SELECT id FROM organization WHERE id = CAST(:org AS uuid)"


#: The Console slug to tenant org id map of this deployment (task 6417). It is
#: the ONE shared map of ``acb_auth.org_aliases``, which the landing and the
#: bootstrap sweep read too (SGN-1, task 6614).
_operator_org_aliases = console_org_aliases


async def _member_door_org_id(slug: str) -> str | None:
    """The tenant org of a member door's PATH slug, or None (task 6417).

    An alias wins over the slug lookup: it is the deployment's explicit
    statement of which tenant org a Console org is. The aliased id must name
    an org that exists, else the answer is None and the door says 404, as for
    an unknown slug. ``organization`` is RLS-exempt, so the check runs in a
    session bound to that id, and this module opens no unbound session.

    With no alias for the slug, this is ``organization_id_for_slug`` of the
    trimmed slug, byte for byte the lookup that the doors used before.
    Only the two member doors use this. The purge, the rename and the form
    doors keep the exact slug lookup.
    """
    from acb_auth.offboard import organization_id_for_slug

    s = (slug or "").strip()
    aliased = _operator_org_aliases().get(s)
    if aliased is None:
        return await organization_id_for_slug(s)
    async with _tenant_session(aliased) as db:
        found = (
            await db.execute(text(_ORG_EXISTS_SQL), {"org": aliased})
        ).scalar_one_or_none()
    return None if found is None else str(found)


async def plan_org_teardown(db: Any, org_id: str) -> list[TeardownPlan]:
    """The callback of the org purge (WS-17 EM-G11f1c, §12.3.13.9.2).

    ``acb_auth.offboard.purge_tenant_organization`` runs it in its tenant
    session, BEFORE its first delete, so each write here commits with
    ``DELETE FROM organization`` or not at all. It opens nothing and commits
    nothing. It makes no network call.

    0. It locks the org row (:data:`ORG_LOCK_SQL`), so no mailbox can join the
       org before the cascade.
    1. It reads the teardown plan of each mailbox of the org, under FORCE RLS
       in the session that the purge bound. More than
       ``TEARDOWN_MAX_MAILBOXES`` mailboxes raise a 409, and the purge rolls
       back whole.
    2. It calls the SECURITY DEFINER ``record_detached_purges`` of migration
       276. That function writes one ``email_detached_purges`` row for each
       mailbox, and moves each open ``email_mailbox_purges`` row of the org
       there. The cascade of the org delete would delete those rows, and then
       no sweep could find the Mem0 purges that the org owes. The function
       takes rows only from the org that this transaction binds.

    It returns the plans, and the purge puts them in its receipt. The door
    takes them out before it answers, because a plan holds a credential blob.
    """
    await db.execute(text(ORG_LOCK_SQL), {"org": org_id})
    plans = await read_teardown_plans(db, OrgScope(org_id))
    recorded = int((await db.execute(
        text(RECORD_DETACHED_PURGES_SQL), {"org": org_id})).scalar() or 0)
    # A mailbox that a member connected after the plan read goes with the
    # delete, and it has no plan, so nothing revokes its grant. The line says
    # so, with counts and no address.
    if recorded > len(plans):
        _log.warning("email.teardown.unplanned_mailbox",
                     planned=len(plans), deleted=recorded)
    return plans


#: The ticket of an act (OPC-ID-6, ``operator_signin_and_record.md`` §4.3).
TicketHeader = Annotated[str | None, Header(alias="X-Operator-Ticket")]


#: The words of a refusal. The console app shows them to the operator.
_TICKET_REFUSED = {
    403: "The app did not accept the permission of this act. Nothing was changed.",
    503: "The app could not check the permission of this act. Nothing was changed.",
}


@dataclass(frozen=True)
class _Ticket:
    """What the Console said about a ticket that it accepted."""

    #: The id of the ticket at the Console. It opens nothing.
    record: str
    #: The person, or ``breakglass``. For our own logs. The company never reads it.
    actor: str


def _ticket_mode() -> str:
    """``GATEWAY_OPERATOR_TICKET``, read for each request: off, report or require.

    A word that is none of the three is a 503. It must not read as ``off``: the
    person who set it believes that the door is closed.
    """
    mode = os.environ.get("GATEWAY_OPERATOR_TICKET", "").strip().lower() or "off"
    if mode not in ("off", "report", "require"):
        raise HTTPException(
            status_code=503, detail="GATEWAY_OPERATOR_TICKET holds an unknown value")
    return mode


async def _redeem(
    presented: str | None, act: str, slug: str, target: str, value: str
) -> tuple[_Ticket | None, int, str]:
    """``(ticket, status, reason)``. With no ticket, the status is the refusal of
    ``require``: 403 for a bad ticket, and 503 when this box could not ask."""
    if not (presented or "").strip():
        return None, 403, "ticket_missing"
    try:
        status, body = await redeem_ticket_on_console(
            ticket=str(presented).strip(), org_slug=slug.strip(), act=act,
            target=target, value=value)
    except ConsoleTicketUnavailable:
        return None, 503, "ticket_no_answer"
    if status == 200 and body.get("record") and body.get("actor"):
        return _Ticket(str(body["record"]), str(body["actor"])), 200, ""
    detail = body.get("detail")
    if status == 403 and isinstance(detail, dict) and detail.get("reason"):
        return None, 403, str(detail["reason"])
    if status == 403:
        # The key of this box lacks `door_redeem`. No new ticket can repair that.
        return None, 503, "ticket_no_capability"
    if status == 422:
        return None, 403, "ticket_not_valid"
    return None, 503, "ticket_no_answer"


async def _take_ticket(
    presented: str | None, act: str, slug: str, *, target: str = "", value: str = ""
) -> _Ticket | None:
    """Use the ticket of a WRITE, before the write. ``None`` means no ticket.

    ``off`` asks nothing and logs nothing. ``report`` logs each act that has no
    good ticket, with its reason, and lets it go on. ``require`` refuses it.
    Fence: ``tests/unit/test_operator_door_ticket.py``.
    """
    mode = _ticket_mode()
    if mode == "off":
        return None
    ticket, status, reason = await _redeem(presented, act, slug, target, value)
    if ticket is not None:
        _log.info("operator_ticket_used", act=act, slug=slug, record=ticket.record)
        return ticket
    _log.warning("operator_ticket_refused", act=act, slug=slug, reason=reason, mode=mode)
    if mode == "require":
        raise HTTPException(status_code=status, detail={
            "reason": reason, "message": _TICKET_REFUSED[status]})
    return None


def _record_of(ticket: _Ticket | None) -> dict[str, str]:
    """The id for the audit entry of the company. It names no person of ours."""
    return {} if ticket is None else {"operator_record": ticket.record}


@router.delete("/organizations/{slug}")
async def purge_organization(
    slug: str,
    confirm: str,
    x_operator_token: Annotated[
        str | None, Header(alias="X-Operator-Token")
    ] = None,
    x_operator_ticket: TicketHeader = None,
) -> dict[str, Any]:
    """Destroy every tenant-plane row the organization owns.

    ``confirm`` must echo the slug — the typed-confirmation contract the
    operator UI enforces, repeated here so a mis-wired caller cannot purge by
    accident. Idempotent: an already-absent org answers 200 with
    ``already_absent: true`` (the retry arm for a half-failed two-plane purge;
    the BFF surfaces that answer to the operator rather than treating it as
    success — the wrong-box case must reach a human).

    **The mailboxes (WS-17 EM-G11f1c).** The purge runs
    :func:`plan_org_teardown` in its transaction, before its first delete.
    Above the mailbox cap that callback answers 409, and the purge rolls back
    whole. After the purge returns, the door logs the purge, and THEN tears
    down each mailbox through ``finish_teardowns``: the sync loop, the
    filters and rules, the Google grant, the Graph subscription and the Redis
    keys. The door waits ``TEARDOWN_WAIT_S`` at most, and the receipt carries
    the ``mailboxes`` counts. The plans never reach the receipt.

    **The files of the WhatsApp groups (FILES-1a, team_chats.md §7.15.4).** Their
    rows went with the org. LAST, after the teardown, the door deletes their
    objects, for ``PURGE_WAIT_S`` at most. The receipt carries the ``files``
    count, and ``complete`` is false when objects may stay.
    """
    from gateway.routes.team_chats.group_files import purge_objects

    _require_operator_token(x_operator_token, "purge")
    if confirm != slug:
        raise HTTPException(
            status_code=400,
            detail="confirm must equal the organization slug, verbatim",
        )
    await _take_ticket(x_operator_ticket, "purge", slug)

    from acb_auth.offboard import purge_tenant_organization

    # LOG-2: for the rest of this request. The middleware ends it with the scope.
    bind_actor(_SESSION_ACTOR, via="")
    try:
        receipt = await purge_tenant_organization(
            slug=slug, before_delete=plan_org_teardown)
    except HTTPException:
        # The 409 of the mailbox cap. The purge rolled back and deleted
        # nothing, and the operator must hear the count, not a 502.
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # a half-failed purge must be REPORTED, not 500'd bare
        _log.error("tenant_org_purge_failed", slug=slug, error=str(exc))
        raise HTTPException(
            status_code=502,
            detail=f"tenant purge failed and was rolled back: {exc}",
        ) from exc
    plans: list[TeardownPlan] = receipt.pop("before_delete", None) or []
    org_id = receipt.get("organization_id")
    if not plans or not org_id:
        receipt["mailboxes"] = TeardownCounts().model_dump()
        if org_id:
            receipt["files"] = await purge_objects(org_id)
        return receipt
    # EM-G11f1c (email_app_master_plan.md §12.3.13.9.2): the same teardown as
    # the member purge, after the commit. It goes LAST, after the log line,
    # so a stop of the process in its wait loses no record. The org and its
    # members are gone, so no My Day is bumped.
    _log.warning("operator_org_purged", slug=slug, organization_id=org_id,
                 mailboxes=len(plans))
    mailboxes = await finish_teardowns(
        org_id, plans, open_session=partial(_tenant_session, org_id),
        stop_loops=True, bump_owners=False)
    receipt["mailboxes"] = mailboxes.model_dump()
    receipt["files"] = await purge_objects(org_id)
    return receipt


@router.patch("/organizations/{slug}")
async def rename_organization(
    slug: str,
    body: OrganizationRename,
    x_operator_token: Annotated[
        str | None, Header(alias="X-Operator-Token")
    ] = None,
    x_operator_ticket: TicketHeader = None,
) -> dict[str, Any]:
    """Set one organization's display name (CP-8, owner request, 2026-10-27).

    **The order of the refusals.** FastAPI validates the body first, so a body
    with no ``name`` or with an extra field gets its 422 before this runs.
    Inside the body the operator token comes first: an unconfigured box
    answers 503 and a wrong token 401. Then :func:`clean_display_name` answers
    422 for a name that is empty, too long or not printable. Then the slug.

    **The org.** Looked up by the PATH slug, unbound, through
    ``acb_auth.offboard.organization_id_for_slug``, as the member door does.
    An unknown slug is 404, because a rename for an org that is not here is a
    wrong box, and the operator must hear that.

    **The write.** The tenant session is bound to that org, and the one shared
    body :func:`rename_org_row` runs in it. The slug does not change. The
    audit entry names ``operator``, because the operator is not a member.

    A repeat with the same name writes the same value, so the BFF may tell
    the operator that a retry is safe.
    """
    _require_operator_token(x_operator_token, "rename")
    name = clean_display_name(body.name)
    # The ticket binds the name as the operator sent it, before the clean-up.
    ticket = await _take_ticket(x_operator_ticket, "rename", slug, value=body.name)

    from acb_auth.offboard import organization_id_for_slug

    # Whitespace-trim ONLY, never case-fold: the org purge's rule.
    org_id = await organization_id_for_slug((slug or "").strip())
    if org_id is None:
        raise HTTPException(status_code=404, detail=f"no organization {slug!r}")

    async with _tenant_session(org_id) as db:
        row = await rename_org_row(db, org_id, name)
    if row is None:
        # The row went between the lookup and the write: a purge ran.
        raise HTTPException(status_code=404, detail=f"no organization {slug!r}")

    _log.info("operator_org_renamed", slug=row["slug"], organization_id=org_id)
    # Task 2221: the door binds no tenant, so it names the org it wrote.
    record_admin_change(_OPERATOR_ACTOR, "org.renamed", f"org:{row['slug']}",
                        organization_id=org_id, display_name=name, via="operator",
                        **_record_of(ticket))
    return {"slug": row["slug"], "organization_id": row["id"],
            "display_name": row["display_name"]}


_ORG_OF_SQL = "SELECT slug, display_name FROM organization WHERE id = CAST(:org AS uuid)"


@router.post("/forms/find")
async def find_public_form(
    body: FormLink,
    x_operator_token: Annotated[
        str | None, Header(alias="X-Operator-Token")
    ] = None,
) -> dict[str, Any]:
    """Whose form a public link opens, so a person sees it before they close it
    (task 5900). It changes nothing.

    The operator token comes first. Then 400 for a text that holds no link, and
    404 for a link that opens no form now. The org is the one of the door row
    (``public_door.resolve``), never a value of the body."""
    _require_operator_token(x_operator_token, "form_find")
    found = _LINK_RE.search(body.link.strip())
    if found is None:
        raise HTTPException(status_code=400, detail="This is not the link of a form.")

    from gateway import public_door
    from gateway.routes.crm import forms

    door = await public_door.resolve(found.group(1))
    if door is None or door.kind != forms.DOOR_KIND:
        raise HTTPException(status_code=404, detail="No form is open at this link.")
    async with _tenant_session(door.organization_id) as db:
        org = (await db.execute(text(_ORG_OF_SQL), {"org": door.organization_id})).first()
        form = await forms.public_form(db, door.ref_id)
    if org is None or form is None:
        raise HTTPException(status_code=404, detail="No form is open at this link.")
    return {"slug": org.slug, "organization": org.display_name, **form}


async def _form_org(slug: str) -> str:
    """The org of the PATH slug, or a 404. Whitespace-trim ONLY, never
    case-fold: the org purge's rule."""
    from acb_auth.offboard import organization_id_for_slug

    org_id = await organization_id_for_slug((slug or "").strip())
    if org_id is None:
        raise HTTPException(status_code=404, detail=f"no organization {slug!r}")
    return org_id


@router.get("/organizations/{slug}/forms/{form_id}")
async def read_public_form(
    slug: str,
    form_id: uuid.UUID,
    x_operator_token: Annotated[
        str | None, Header(alias="X-Operator-Token")
    ] = None,
) -> dict[str, Any]:
    """One form as it is now: its name, its status, and ``up``, which says if
    its link opens it (task 5900). The console reads it before a close, and
    after a close whose answer it lost. It changes nothing."""
    _require_operator_token(x_operator_token, "form_read")
    from gateway.routes.crm import forms

    org_id = await _form_org(slug)
    async with _tenant_session(org_id) as db:
        form = await forms.public_form(db, str(form_id))
    if form is None:
        raise HTTPException(status_code=404, detail="no such form in this organization")
    return {"slug": slug.strip(), **form}


@router.get("/organizations/{slug}/nudges")
async def read_nudge_report(
    slug: str,
    days: Annotated[int, Query(ge=1, le=30)] = 14,
    x_operator_token: Annotated[
        str | None, Header(alias="X-Operator-Token")
    ] = None,
) -> dict[str, Any]:
    """The WhatsApp nudges of one company by day: sent, opened, and the members
    who came back (WN-9, ``proactive_reach.md`` §13.5). Counts only (D273): the
    answer names no member. It changes nothing."""
    _require_operator_token(x_operator_token, "nudge_report")
    from gateway.reach import report

    org_id = await _form_org(slug)
    return {"slug": slug.strip(), "days": await report.nudge_days(org_id, days)}


@router.post("/organizations/{slug}/forms/{form_id}/close")
async def close_public_form(
    slug: str,
    form_id: uuid.UUID,
    body: FormClose,
    x_operator_token: Annotated[
        str | None, Header(alias="X-Operator-Token")
    ] = None,
    x_operator_ticket: TicketHeader = None,
) -> dict[str, Any]:
    """Take ONE form off the public host for good (task 5900).

    The org is looked up by the PATH slug, as the rename door does, and the
    tenant session is bound to it. So a form of another org is a 404. The one
    writer of ``crm_forms`` does the rest (``forms.take_down``): the form
    closes, its link opens nothing, the Change history says why, and the CRM
    admins of the company read it in their bell. A repeat changes nothing and
    answers ``already_closed``, so a retry is safe."""
    _require_operator_token(x_operator_token, "form_close")

    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.crm import forms

    reason = forms.clean_reason(body.reason)
    if reason is None:
        raise HTTPException(status_code=422, detail="Say why, in a few words. The company reads it.")
    ticket = await _take_ticket(
        x_operator_ticket, "form_close", slug, target=str(form_id), value=body.reason)
    # With a ticket, the name comes from the Console and never from the request.
    staff = ticket.actor if ticket else " ".join(body.staff.split())
    org_id = await _form_org(slug)
    # The Change history reads the bound tenant, and this door binds none.
    bound = bind_tenant(org_id)
    try:
        async with _tenant_session(org_id) as db:
            done = await forms.take_down(db, str(form_id), reason, staff)
    finally:
        release_tenant(bound)
    if done is None:
        raise HTTPException(status_code=404, detail="no such form in this organization")
    if not done["already_closed"]:
        _log.warning("operator_form_closed", slug=slug, organization_id=org_id,
                     form_id=str(form_id), reason=reason, staff=staff)
        record_admin_change(_OPERATOR_ACTOR, "crm.form_taken_down", f"form:{form_id}",
                            organization_id=org_id, reason=reason, staff=staff, via="operator",
                            **_record_of(ticket))
    return {"slug": slug.strip(), "organization_id": org_id, **done}


class MemberSeat(BaseModel):
    """The body of the member-add door (task 6348). It names the person only.

    ⚠️ **Extra fields are refused (422).** The tenant comes from the PATH slug
    (R11). A ``role`` here would let the operator console mint a role, and a
    ``status`` would let it un-suspend somebody. Neither is a thing this door
    does: it writes the ``member`` role and the ``active`` status, and nothing
    else.
    """

    model_config = {"extra": "forbid"}

    email: str = Field(min_length=3, max_length=254)
    display_name: str = Field(default="", max_length=200)


#: The statuses the add door refuses to change. An admin of the org removed or
#: suspended this person. An operator seat must not undo that in silence, so
#: the door answers 409 and writes nothing.
_HELD_BACK_STATUSES = ("removed", "suspended")

#: The roles a NEW member gets from the add door: the role an in-app invite
#: gives by default (``InviteRequest``).
_ADD_DOOR_ROLES = ["member"]


def _operator_context() -> UserContext:
    """The acting context of the add and make-owner doors, for the rank check.

    :func:`resolve_assignable_roles` asks whether the caller outranks the
    roles it hands out. The operator is not a member, so an ordinary context
    has no rank and could not give even ``member``. This context holds ``*``
    so that the rank check passes. It is safe because the door alone chooses
    the roles. The add door gives ``member`` to a new person, and the roles
    the person already holds to an invited one. The make-owner door gives the
    roles the person holds plus ``owner`` (task 6438). No body can name a role.
    The context never leaves this module.
    """
    return UserContext(
        email=_OPERATOR_ACTOR,
        role=UserRole.EMPLOYEE,
        access=EffectiveAccess(roles=frozenset({"owner"}), role_granted=frozenset({"*"})),
    )


@router.post("/organizations/{slug}/members")
async def add_organization_member(
    slug: str,
    body: MemberSeat,
    x_operator_token: Annotated[
        str | None, Header(alias="X-Operator-Token")
    ] = None,
    x_operator_ticket: TicketHeader = None,
) -> dict[str, Any]:
    """Make one person an ACTIVE member of one organization (task 6348).

    The operator console calls it when an operator seats a person by email on
    the People & seats tab. Before this door, the seat landed on the Console
    only, and the person still saw the no-company screen of the app: a seat
    is not a membership (``customer_console`` ``POST /billing/seats``).

    **The seam.** The ONE member writer of the tenant plane,
    ``provision_member``, which the in-app invite (``members.invite_member``)
    and the sign-in approval (``access_requests``) use. Then the same
    post-commit mirrors as those two doors. This door writes no second
    INSERT.

    **Active, not invited.** An invite of the app writes ``invited``, and the
    first sign-in promotes it only when sign-in resolve is on
    (``routes/signin.py``). An operator who seats a person has approved them,
    as an admin who approves a sign-in request has. So the door writes
    ``active``, and the next sign-in or "check again" lets the person in.

    **The answers.**

    * A new address: 200 ``{"created": true, "status": "active"}``, role
      ``member``.
    * An ``invited`` member: activated, with the roles they hold. 200
      ``{"created": false, "status": "active"}``.
    * An ``active`` member: nothing is written. 200 ``{"created": false,
      "status": "active", "already_member": true}``. So a retry is safe.
    * A ``removed`` or ``suspended`` member: 409, nothing written. An admin
      of the org made that decision, and the operator must hear it.
    * An address that is a member of ANOTHER organization: 404 from
      ``provision_member``, the answer the in-app invite gives.

    The org comes from the PATH slug (R11), as at the other doors. The door
    does not call the Customer Console. The BFF writes the registry half
    itself, with its own operator credential (module docstring).
    """
    _require_operator_token(x_operator_token, "member_add")
    email = (body.email or "").strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=400, detail="A valid email is required.")
    ticket = await _take_ticket(
        x_operator_ticket, "member_add", slug, target=email, value=body.display_name)

    # Task 6417: a Console slug that this deployment aliases to a tenant org
    # finds that org. With no alias, the exact slug lookup, as before.
    org_id = await _member_door_org_id(slug)
    if org_id is None:
        raise HTTPException(status_code=404, detail=f"no organization {slug!r}")

    actor = _operator_context()
    async with _tenant_session(org_id) as db:
        existing = await find_member(db, org_id, email)
        if existing is not None and existing["status"] == "active":
            return {"email": existing["email"], "created": False,
                    "status": "active", "already_member": True}
        if existing is not None and existing["status"] in _HELD_BACK_STATUSES:
            raise HTTPException(
                status_code=409,
                detail={
                    "reason": f"member_{existing['status']}",
                    "status": existing["status"],
                    "message": (
                        f"{existing['email']} is {existing['status']} in this "
                        "organization. An admin of the organization must "
                        "reinstate them in the app first. Nothing was changed."
                    ),
                },
            )
        roles = _ADD_DOOR_ROLES
        if existing is not None:
            roles = await roles_for_user(db, existing["id"]) or _ADD_DOOR_ROLES
        member, roles = await provision_member(
            db, org_id,
            email=email,
            display_name=body.display_name or "",
            roles=roles,
            admin=actor,
            status="active",
        )

    # After the commit, as `members.invite_member` does: the identity shadow,
    # then its status, then the cached access.
    await mirror_identity_membership(
        email=member["email"],
        display_name=member.get("display_name") or "",
        org_id=org_id,
        status=member["status"],
    )
    await mirror_membership_status(
        email=member["email"], org_id=org_id, status=member["status"],
    )
    invalidate_for(member["email"])
    _log.warning("operator_member_added", slug=slug, email=member["email"],
                 status=member["status"], created=existing is None)
    record_admin_change(_OPERATOR_ACTOR, "org.member_added", f"user:{member['email']}",
                        organization_id=org_id, roles=roles,
                        status=member["status"], via="operator",
                        **_record_of(ticket))
    return {"email": member["email"], "created": existing is None,
            "status": member["status"], "roles": roles}


@router.delete("/organizations/{slug}/members/{email}")
async def remove_organization_member(
    slug: str,
    email: str,
    confirm: str,
    mode: str = "remove",
    x_operator_token: Annotated[
        str | None, Header(alias="X-Operator-Token")
    ] = None,
    x_operator_ticket: TicketHeader = None,
) -> dict[str, Any]:
    """Remove or purge one member of one organization (owner request, 2026-10-15).

    **The order of the refusals.** FastAPI validates the query first, so a
    request with no ``confirm`` at all gets its 422 before this body runs.
    Inside the body the operator token comes first, so an unconfigured box
    answers 503 and a wrong token 401 before ``confirm``, ``mode`` or the slug
    is checked. Then ``confirm`` must equal the email VERBATIM (400): the typed
    confirmation, repeated here so a mis-wired caller cannot remove somebody
    by accident. Then ``mode`` must be ``remove`` or ``purge`` (400).

    **The org.** Looked up by slug, unbound, through
    ``acb_auth.offboard.organization_id_for_slug``. An unknown slug is 404,
    because a member of an org that is not here is a wrong box, and the
    operator must hear that.

    **The member.** An address with no row in that org answers 200
    ``{"already_absent": true, "email": ...}``. It is not a 404, because the
    BFF relays it and the Console half may still hold the person.

    **The guard.** Invariant 1 (``assert_owner_survives``) runs inside the
    shared body and answers 409. There is no self-lockout guard, because the
    operator is not a member.

    **After the commit.** ``remove`` mirrors the status into the identity
    shadow, drops the cached access and writes one audit entry.
    ``purge`` deletes the shadow row and drops the cached access. Its audit
    entry is written before the commit, inside the shared body. Then it tears
    down each mailbox of the member through ``finish_teardowns`` (EM-G11f1b),
    and the answer carries the ``mailboxes`` counts. Neither mode calls the
    Customer Console, as the module docstring explains.
    """
    _require_operator_token(x_operator_token, "member_remove")
    if confirm != email:
        raise HTTPException(
            status_code=400,
            detail="confirm must equal the member email, verbatim",
        )
    if mode not in _MEMBER_MODES:
        raise HTTPException(
            status_code=400,
            detail=f"mode must be one of {list(_MEMBER_MODES)}",
        )
    ticket = await _take_ticket(
        x_operator_ticket, "member_remove", slug, target=email, value=mode)

    # Whitespace-trim ONLY, never case-fold: the org purge's rule, and its
    # reason (a mixed-case slug must not read as absent). Task 6417: a Console
    # slug that this deployment aliases finds its tenant org.
    org_id = await _member_door_org_id(slug)
    if org_id is None:
        raise HTTPException(status_code=404, detail=f"no organization {slug!r}")

    async with acting_as(_SESSION_ACTOR), _tenant_session(org_id) as db:
        member = await find_member(db, org_id, email)
        if member is None:
            return {"already_absent": True, "email": email}
        if mode == "remove":
            tree_projects = await remove_member_rows(
                db, org_id, member, actor_email=_OPERATOR_ACTOR)
        else:
            knowledge_revokes: list[Any] = []
            deleted, kept, plans = await purge_member_rows(
                db, org_id, member, actor_email=_OPERATOR_ACTOR,
                knowledge_revokes=knowledge_revokes,
            )

    if mode == "remove":
        await mirror_membership_status(
            email=member["email"], org_id=org_id, status="removed",
        )
        invalidate_for(member["email"])
        _log.warning("operator_member_removed", slug=slug,
                     email=member["email"], tree_projects=tree_projects)
        record_admin_change(_OPERATOR_ACTOR, "org.member_removed",
                            f"user:{member['email']}", organization_id=org_id,
                            tree="sealed",
                            tree_projects=tree_projects, via="operator",
                            **_record_of(ticket))
        return {"status": "removed", "email": member["email"],
                "tree_projects": tree_projects}

    addr = (member["email"] or "").strip().lower()
    await purge_identity_shadow(email=addr, org_id=org_id)
    invalidate_for(member["email"])
    _log.warning("operator_member_purged", slug=slug, email=member["email"],
                 deleted=deleted, kept=kept)
    # EM-G11f1b (email_app_master_plan.md §12.3.13.9.2): the same teardown as
    # the admin door, after the session block exits. It goes LAST, after the
    # log line, so a stop of the process in its wait loses no record.
    mailboxes = await finish_teardowns(
        org_id, plans, open_session=partial(_tenant_session, org_id),
        stop_loops=True, bump_owners=False)

    # WS-61 KC-1a (review P1): the Google revokes of the leaver's Drive, after
    # the email teardown. Its check ran with the Drive rows already gone, so
    # an address that a Gmail plan covers is left to it: one grant, one revoke.
    from gateway.routes.knowledge import sources as kb_sources

    await kb_sources.finish_purge_revokes(
        org_id, knowledge_revokes,
        gmail_addresses={p.email_address or "" for p in plans if p.provider == "gmail"})
    return PurgeResult(email=member["email"], deleted=deleted,
                       kept=kept, mailboxes=mailboxes).model_dump()


#: The role that the make-owner door adds. It is the only role this door
#: writes, and the body cannot name another one.
_OWNER_ROLE = "owner"


@router.post("/organizations/{slug}/members/{email}/make-owner")
async def make_organization_owner(
    slug: str,
    email: str,
    check: bool = False,
    x_operator_token: Annotated[
        str | None, Header(alias="X-Operator-Token")
    ] = None,
    x_operator_ticket: TicketHeader = None,
) -> dict[str, Any]:
    """Add the ``owner`` role to one member of one organization (task 6438).

    The operator console calls it after the Customer Console made the same
    person a registry owner (``POST /registry/members/make-owner``). The BFF
    writes the registry half itself, with its own operator credential, as
    at the other member doors (module docstring).

    **The seam.** ``resolve_assignable_roles``, then ``set_roles``, then
    ``sync_legacy_role``: the role write of ``PUT /admin/members/{email}/
    roles``. The door asks for the roles the member holds now PLUS
    ``owner``, so the write is additive. It removes no role, and it touches
    no other member, so every owner of the org stays an owner.

    **The answers.**

    * The act is not in ``GATEWAY_OPERATOR_ACTS``: 403. An unset list keeps
      this act OFF (``OPT_IN_ACTS``).
    * An unknown slug: 404. An address with no row in that org: 404.
    * A ``removed`` or ``suspended`` member: 409, and nothing is written. An
      admin of the org made that decision.
    * A member that holds ``owner`` now: 200 ``{"changed": false}``, and no
      audit entry.
    * Else: 200 ``{"changed": true}``, with the roles after the write. An
      ``invited`` member takes the role too, and the first sign-in makes the
      membership active (task 6395).

    **The check mode** (``?check=true``, review P1). The BFF calls it BEFORE
    the Console write. It runs the same gate, the same slug lookup and the
    same member rules, and so it gives the same 403, 404 or 409. Then it
    answers 200 ``{"eligible": true, "already_owner": ...}``. It writes no
    role and no audit entry. So a refusal of the app stops the act before
    either plane changes.

    The org comes from the PATH slug (R11), through ``_member_door_org_id``.
    The request has no body, so no role and no tenant come from the caller.
    """
    _require_operator_token(x_operator_token, "member_make_owner")
    addr = (email or "").strip().lower()
    if "@" not in addr:
        raise HTTPException(status_code=400, detail="A valid email is required.")
    # The check writes nothing, so it needs no ticket.
    ticket = None if check else await _take_ticket(
        x_operator_ticket, "member_make_owner", slug, target=addr)

    org_id = await _member_door_org_id(slug)
    if org_id is None:
        raise HTTPException(status_code=404, detail=f"no organization {slug!r}")

    async with _tenant_session(org_id) as db:
        member = await find_member(db, org_id, addr)
        if member is None:
            raise HTTPException(
                status_code=404,
                detail=f"{addr} is not a member of this organization",
            )
        if member["status"] in _HELD_BACK_STATUSES:
            raise HTTPException(
                status_code=409,
                detail={
                    "reason": f"member_{member['status']}",
                    "status": member["status"],
                    "message": (
                        f"{member['email']} is {member['status']} in this "
                        "organization. An admin of the organization must "
                        "reinstate them in the app first. Nothing was changed."
                    ),
                },
            )
        before = await roles_for_user(db, member["id"])
        if check:
            return {"email": member["email"], "eligible": True,
                    "already_owner": _OWNER_ROLE in before,
                    "status": member["status"], "roles": before}
        if _OWNER_ROLE in before:
            return {"email": member["email"], "changed": False,
                    "status": member["status"], "roles": before}
        role_ids = await resolve_assignable_roles(
            db, org_id, [*before, _OWNER_ROLE], _operator_context())
        await set_roles(db, member["id"], role_ids, _OPERATOR_ACTOR)
        await sync_legacy_role(db, member["id"], role_ids)
        roles = await roles_for_user(db, member["id"])

    invalidate_for(member["email"])
    _log.warning("operator_member_made_owner", slug=slug, email=member["email"],
                 roles=roles)
    record_admin_change(_OPERATOR_ACTOR, "org.member_made_owner",
                        f"user:{member['email']}", organization_id=org_id,
                        roles=roles, previous_roles=before, via="operator",
                        **_record_of(ticket))
    return {"email": member["email"], "changed": True,
            "status": member["status"], "roles": roles}


# ── Create the company of a Console org (SGN-8, task 6621) ──────────────────

#: The one sentence for an address with a row in another company. It names no
#: company: the operator of this door is not a member of that one.
_BELONGS_ELSEWHERE = "This address already belongs to another company."


def _provision_refused(reason: str, message: str) -> HTTPException:
    """A 409 of the provision door. Nothing was changed on this plane."""
    return HTTPException(status_code=409, detail={"reason": reason, "message": message})


def _provision_unavailable(slug: str, stage: str, exc: Exception) -> HTTPException:
    """A 503 of the provision door: a read or a write gave no answer.

    ⚠️ The log names the TYPE of the fault and never its text. The text of a
    provisioning error can hold the address and the id of another company.
    """
    _log.error("operator_provision_unavailable", slug=slug, stage=stage,
               error=type(exc).__name__)
    return HTTPException(
        status_code=503,
        detail={
            "reason": "unavailable",
            "message": "The app could not read or write what it needs. Try again.",
        },
    )


def _refuse_slug_conflict(exc: Exception) -> HTTPException:
    if isinstance(exc, OwnerBelongsElsewhere):
        return _provision_refused("owner_belongs_elsewhere", _BELONGS_ELSEWHERE)
    return _provision_refused(
        "slug_owned_by_another",
        "Another company in the app uses this short ID, and this address is not "
        "its owner. Nothing was changed in the app.",
    )


async def _existing_org_of(slug: str, owner_email: str) -> str | None:
    """The tenant org that holds *slug*, or None. 409 when it is not this owner's.

    A company that exists is never written here. The create SQL sets a removed
    or a suspended owner back to ``active``, and an admin of the company made
    that decision. A slug can also name a company of ANOTHER person that signed
    up by itself. So the owner that the Console names must be an ACTIVE owner
    here, and any other state is a 409 that says so.
    """
    from acb_auth.offboard import organization_id_for_slug

    org_id = await organization_id_for_slug(slug)
    if org_id is None:
        return None
    async with _tenant_session(org_id) as db:
        member = await find_member(db, org_id, owner_email)
        roles = [] if member is None else await roles_for_user(db, member["id"])
    if member is None or _OWNER_ROLE not in roles:
        raise _refuse_slug_conflict(SlugOwnedByAnother())
    if member["status"] != "active":
        raise _provision_refused(
            f"owner_{member['status']}",
            f"The company exists in the app, and its owner is {member['status']} "
            "there. Nothing was changed in the app.",
        )
    return org_id


async def _check_provision(slug: str, org: dict[str, Any] | None,
                           body: ProvisionCheck) -> dict[str, Any]:
    """The check mode: would the create be refused? It writes nothing.

    The dry run is the create itself, rolled back. A read of the member table
    is not enough: ``access.membership_of`` fails open, and row security hides
    the row of another company from every other read.
    """
    owner = body.owner_email.strip()
    if "@" not in owner:
        raise HTTPException(status_code=400, detail="A valid owner email is required.")
    if org is not None and org.get("provisionable") is not True:
        raise _not_provisionable()
    # The write makes the company for the owner of the ROSTER. An org can hold
    # two owners, and the roster names the first one. So a typed second owner
    # stops here: the write would seat the first one, and the form would name
    # the second.
    named = str((org or {}).get("owner_email") or "").strip()
    if named and named.lower() != owner.lower():
        raise _provision_refused(
            "owner_is_another",
            "The billing registry names another owner for this customer. Open "
            "the customer to see its owner, and use that address.",
        )
    existing = await _existing_org_of(slug, owner)
    if existing is None:
        await provision_local_organization(
            slug, body.name.strip() or None, owner_email=owner, dry_run=True)
    return {"slug": slug, "eligible": True, "exists": existing is not None}


def _not_provisionable() -> HTTPException:
    """The Console's own verdict, as a boolean. This service never reads the
    lifecycle word behind it (``customer_console.md`` §6(d))."""
    return _provision_refused(
        "not_provisionable",
        "The Customer Console does not serve this customer now, so the app makes "
        "no company for it. Nothing was changed in the app.",
    )


async def _create_company(slug: str, org: dict[str, Any] | None) -> tuple[str, str, bool]:
    """``(tenant org id, owner, created)`` for the write mode, or a refusal."""
    if org is None:
        raise HTTPException(
            status_code=404,
            detail=f"the Customer Console places no organization {slug!r} on this deployment",
        )
    if org.get("provisionable") is not True:
        raise _not_provisionable()
    owner = str(org.get("owner_email") or "").strip()
    if not owner:
        raise _provision_refused(
            "no_owner",
            "The Customer Console names no owner for this organization. Nothing "
            "was changed in the app.",
        )
    existing = await _existing_org_of(slug, owner)
    if existing is not None:
        return existing, owner, False
    try:
        return await create_placed_org({**org, "slug": slug}), owner, True
    except AlreadyProvisioned:
        # The sweep, or a second press, won the race after the read above.
        existing = await _existing_org_of(slug, owner)
        if existing is None:
            raise
        return existing, owner, False


@router.post("/organizations/{slug}/provision")
async def provision_company(
    slug: str,
    check: bool = False,
    body: ProvisionCheck | None = None,
    x_operator_token: Annotated[
        str | None, Header(alias="X-Operator-Token")
    ] = None,
    x_operator_ticket: TicketHeader = None,
) -> dict[str, Any]:
    """Make the company of ONE Console org on this deployment (SGN-8, task 6621).

    The operator console calls it after ``POST /orgs/provision`` wrote the
    Console plane. Before this door, only the bootstrap sweep made the company,
    and on 2026-12-23 it was off: the owner signed in to nothing (task 6592).
    The sweep stays as the repair, and both call ``create_placed_org``.

    **It takes no body.** The name and the owner come from the Console, through
    this deployment's own key (``POST /registry/orgs``). So the caller of this
    door names no person and no tenant (R11). It makes one slug, and it never
    sweeps the others.

    **The answers, in this order.**

    * 503 for an unset operator token, 401 for a wrong one, 403 when
      ``GATEWAY_OPERATOR_ACTS`` does not name ``organization_provision``. An
      unset list keeps this act OFF (``OPT_IN_ACTS``).
    * 409 for a slug with an alias: the alias already names its company.
    * 503 when the Console is not wired or gave no answer.
    * 404 when the Console places no such organization on this deployment.
    * 409 when the Console does not serve it, or names no owner.
    * 200 ``created: false`` when the company exists and the owner of the
      Console is an active owner of it. Nothing is written.
    * 409 when the company exists and that is not so.
    * 409 when the owner has a row in another company. The answer names no
      company, and the log does not either.
    * Else 200 ``created: true``, with one audit entry.

    **The check mode** (``?check=true``, with :class:`ProvisionCheck`). The BFF
    calls it BEFORE the Console write. It runs the same gates and the same SQL
    and rolls it back, so a refusal here stops the act before either plane
    changes. It gives no 404 for the roster, because the Console org does not
    exist yet. It still reads the roster, so a deployment key without the
    ``provision`` capability stops the act too. When the roster names an owner,
    the typed address must be that owner, or the answer is 409. A fault is a 503 and never an
    "eligible".
    """
    _require_operator_token(x_operator_token, "organization_provision")
    if check is (body is None):
        raise HTTPException(
            status_code=422,
            detail="the check mode needs a body, and the write takes none",
        )
    # Whitespace-trim ONLY, never case-fold: the org purge's rule.
    slug = (slug or "").strip()
    if slug in _operator_org_aliases():
        raise _provision_refused(
            "slug_has_an_alias",
            "This short ID already points to a company in the app by an alias. "
            "Nothing was changed in the app.",
        )
    ticket = None if check else await _take_ticket(
        x_operator_ticket, "organization_provision", slug)
    try:
        org = await placed_org(slug)
        if body is not None:
            return await _check_provision(slug, org, body)
        org_id, owner, created = await _create_company(slug, org)
    except HTTPException:
        raise
    except (OwnerBelongsElsewhere, SlugOwnedByAnother) as exc:
        _log.warning("operator_provision_refused", slug=slug, error=type(exc).__name__)
        # `from None`: the cause holds the other company's id.
        raise _refuse_slug_conflict(exc) from None
    except ConsoleProvisionUnavailable as exc:
        raise _provision_unavailable(slug, "console", exc) from None
    except Exception as exc:
        raise _provision_unavailable(slug, "tenant", exc) from None

    # OB-0b: a person who tried to sign in before the company existed has a
    # refusal in the access cache. Signup drops it at the same point.
    invalidate_for(owner)
    if created:
        _log.warning("operator_org_provisioned", slug=slug, organization_id=org_id)
        record_admin_change(_OPERATOR_ACTOR, "org.provisioned", f"org:{slug}",
                            organization_id=org_id, owner=owner, via="operator",
                            **_record_of(ticket))
    return {"slug": slug, "organization_id": org_id, "created": created}
