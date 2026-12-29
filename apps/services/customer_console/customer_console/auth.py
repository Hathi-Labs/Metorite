"""Five authentication schemes, deliberately separate.

Spec: ``project-docs/specs/customer_console.md`` §4.3 (CP-3) · §6 CP-2b (the
fourth) · ``user_management_contract.md`` R11 ("never trust a tenant from
request input").

  * **Operator** — a shared staff token. Reaches cross-organization surfaces:
    provisioning, seat writes, credit grants, key issuance, the console.
  * **Internal** — the Router's own token. Writes the meter, for any
    organization, because the Router legitimately serves all of them.
  * **Organization key** — ``cc_live_<prefix>_<secret>``, one per customer.
    **Read-only.** Identifies the caller and reports their balance; it cannot
    write a ledger row.
  * **Deployment key** — ``cc_depl_<prefix>_<secret>``, one per *deployment*.
    It is the credential that lets a box ask *"this person just signed in — do
    you know them, and may they have a seat?"* **What it reaches is decided
    per door by its CAPABILITY SET, never by the scheme**: ``resolve`` opens
    ``POST /registry/resolve`` (CP-2b), ``provision`` opens the second arm
    of ``POST /orgs/provision`` (CP-2c slice 1, 2026-08-19), ``seat_admin``
    opens ``POST /registry/seats{,/release}`` (§6 item (h)) and
    ``member_admin`` opens ``POST /registry/members`` (CP-2f, 2026-08-24),
    ``serve`` opens the Router (H-152), ``billing_read`` opens the
    customer billing reads ``POST /registry/{billing,usage}/*`` and
    ``billing_purchase`` the checkout ``POST /registry/billing/orders*``
    (both H-152), and ``domain_join`` opens the join by domain
    ``POST /registry/members/domain-join`` (SGN-4b). A
    key carrying only ``{resolve}`` — the column default, and the only set
    anything mints by accident — is refused at every one of the other three
    with a **403**, and the refusal is logged. Growing a REAL key's set is
    OWNER-GATE (§8 gate 7 / gate 8's capability-growth class).
  * **Operator session** — ``cc_sess_<prefix>_<secret>``, one per signed-in
    **person** (CP-12b, D64). The FIFTH scheme, and it earns its place on
    the same argument the fourth did: *the operator token identifies no
    one, and a staff session identifies somebody*. It reaches the same
    doors the shared token does, and unlike the shared token it puts a
    name in ``control_audit.actor``. See
    ``specs/operator_identity_and_access.md`` §4.4.

⚠️ **Why the fourth scheme rather than reusing one of the three.** The operator
token is cross-organization and staff-held, and this service already argues in
its own words that a tenant deployment must not hold it. The internal token is
the Router's and is equally cross-organization. The organization key is
org-scoped, which is right for ``/me`` and wrong here: a **pooled** deployment
must resolve *any* email to *its* org, and the org is not known before the
answer. So the deployment key's subject is a ``deployment``, and what it may
learn is bounded by ``org_placement`` — never a balance, never an invoice, and
never the existence of an organization it does not serve (CP-2b clauses 4-5).

⚠️ **Why the customer key cannot write the meter, and why that was a real bug.**
CP-3 first shipped ``/usage/record`` under organization-key auth. Independent
verification found two consequences, both measured on a live database:

  1. A negative ``billed_credits`` became a *positive* ledger delta — a
     customer-reachable **credit-minting endpoint** (balance 989 → 100,989).
  2. More fundamentally, it made the metered party the reporter of its own
     usage, which contradicts the argument the entire workstream rests on
     (``customer_console.md`` §4.1: *"Metering anywhere else means either
     trusting a client's self-report… That is not a meter, it is a
     suggestion."*).

The organization key's job is to authenticate the customer's **LLM traffic to
the Router**; the Router — our infrastructure, holding the internal token —
counts the tokens it has just proxied and writes the row. Restoring that
separation is what :data:`Internal` is for. Do not merge the two "because the
Router has the org key anyway": whoever can present a customer key must not be
able to move that customer's balance.

**The load-bearing rule, unchanged: the KEY resolves the organization.**
Attribution headers (``X-CC-Member``, ``X-CC-Agent``, ``X-CC-Module``,
``X-CC-Run``) refine *within* the organization the key pinned. A forged header
can misattribute usage inside one customer — their own problem — but can never
move a call, a charge or a read to a different customer.

This is why :func:`organization_from_key` returns the org id and the caller must
use it, rather than accepting an ``org_slug`` in the request body. A body field
naming the tenant is the exact shape R11 forbids: it makes the caller the
authority on who they are.
"""
from __future__ import annotations

import logging
import os
import secrets
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any

from fastapi import Depends, Header, HTTPException, Request

from customer_console import operator_breakglass, payments, store
from customer_console.apps import app_attribution
from customer_console.audit import Actor, ActorKind
from customer_console.credits import (
    BUILD_ID_INVALID,
    RUN_CEILING_INVALID,
    BuildIdInvalid,
    RunCeilingInvalid,
    parse_build_id,
    parse_run_ceiling,
)
from customer_console.db import get_engine
from customer_console.keys import (
    is_deployment_key,
    is_operator_session,
    names_another_scheme,
    split_key,
    verify_secret,
)
from customer_console.lifecycle import OrgCapabilities, capabilities_of

__all__ = [
    "AUTHENTICATING_DEPENDENCIES",
    "BILLING_PURCHASE_CAPABILITY",
    "BILLING_READ_CAPABILITY",
    "DOMAIN_JOIN_CAPABILITY",
    "DOOR_REDEEM_CAPABILITY",
    "MEMBER_ADMIN_CAPABILITY",
    "ORGANIZATION_KEY_DEPENDENCIES",
    "PROVISION_CAPABILITY",
    "RESOLVE_CAPABILITY",
    "SANDBOX_METER_CAPABILITY",
    "SEAT_ADMIN_CAPABILITY",
    "SERVE_CAPABILITY",
    "SHARED_TOKEN_ACTOR",
    "BillingPurchaseCaller",
    "BillingReadCaller",
    "Caller",
    "CatalogCaller",
    "DeploymentCaller",
    "DomainJoinCaller",
    "DoorRedeemCaller",
    "Internal",
    "KeyCaller",
    "MemberAdminCaller",
    "Operator",
    "PayingCaller",
    "ProvisionCaller",
    "ResolveCaller",
    "ResolveCheckCaller",
    "RouterReader",
    "SandboxAdmitCaller",
    "SandboxMeterCaller",
    "SandboxRecordCaller",
    "SandboxRecordDoor",
    "SeatAdminCaller",
    "ServeReadCaller",
    "ServingCaller",
    "SignedWebhook",
    "StaffIdentity",
    "customer_or_operator",
    "deployment_or_operator",
    "organization_for_payment",
    "organization_from_key",
    "organization_from_key_or_deployment",
    "razorpay_webhook_event",
    "require_internal",
    "require_operator",
    "router_reader",
    "sandbox_meter_caller",
    "sandbox_record_caller",
]

_log = logging.getLogger("platform.auth")

#: The capability that gates sign-in. Named once so the string is not retyped
#: at the mint site, the check and the tests.
RESOLVE_CAPABILITY = "resolve"

#: The second capability, and the one CP-2b's non-goals predicted it would earn
#: ("plausibly the second capability it earns, and explicitly not now"). It
#: gates the deployment-key arm of ``POST /orgs/provision`` — WS-31 CP-2c
#: slice 1, D43-2's open sub-question answered by D46.6.
#:
#: ⚠️ **A capability is not a scheme.** Holding this one lets a box create an
#: organization *on itself*; it does not make the credential an operator token,
#: and every other door on this service refuses it exactly as before. Which
#: capability a door demands is written at the door, never inferred from how
#: many the caller happens to hold.
#:
#: ⚠️ **No migration carries this string and none may be minted for it.**
#: ``deployment_key.capabilities`` is ``TEXT[]`` with no ``CHECK``
#: (``006_deployment_key.sql:56``), so the wider set is insertable today and
#: the enforcement is entirely :func:`deployment_or_operator`. Widening a REAL
#: deployment key is OWNER-GATE (``customer_console.md`` §8 gate 7) and there
#: is deliberately no HTTP route that issues or edits one.
PROVISION_CAPABILITY = "provision"

#: The THIRD capability — WS-31 §6 item (h). It gates the customer-authenticated
#: seat WRITE (``POST /registry/seats`` + ``/registry/seats/release``), the
#: write-side twin of item (g)'s ``GET /me/seats`` read. It is the door on which
#: the Console can itself authorise "admin, not any member": a ``cc_live_`` org
#: key is *the org* with no member, so it cannot reach a role; the deployment
#: key resolves a MEMBER through ``store.deployment_visible_orgs``, whose role
#: ``org_membership`` then carries.
#:
#: ⚠️ **Same three rules as ``provision``, and for the same reasons.** A
#: capability is not a scheme — holding this one lets a box do seat admin for
#: the orgs placed on it and makes it no operator, and every other door refuses
#: it exactly as before. **No migration carries this string and none may be
#: minted for it**: ``deployment_key.capabilities`` is ``TEXT[]`` with no
#: ``CHECK`` (``006_deployment_key.sql:56``), so the enforcement is entirely
#: :func:`deployment_or_operator`. Adding it to a REAL deployment key is
#: OWNER-GATE (``customer_console.md`` §8 gate 8's capability-growth class), and
#: there is deliberately no HTTP route that issues or edits a key's set — so the
#: door ships dark by construction: no live key carries it until the owner adds
#: it by hand.
SEAT_ADMIN_CAPABILITY = "seat_admin"

#: The FOURTH capability — WS-31 CP-2f (D50.2). It gates the customer-authenticated
#: MEMBER write (``POST /registry/members``), the door through which a colleague
#: who was INVITED — rather than a founder who signed up — reaches the registry at
#: all.
#:
#: ⚠️ **Deliberately NOT a reuse of** :data:`SEAT_ADMIN_CAPABILITY`. Which
#: capability a door demands is written at the door, never inferred from how many
#: the caller happens to hold — and folding *"may create memberships"* into
#: *"may move seats"* would silently widen a credential that was argued for on the
#: narrower basis. They are also different acts: a seat costs money and is capped,
#: a membership costs nothing and is what makes the cap addressable.
#:
#: ⚠️ **Same three rules as ``provision`` and ``seat_admin``.** A capability is
#: not a scheme; **no migration carries this string and none may be minted for
#: it** (``deployment_key.capabilities`` is ``TEXT[]`` with no ``CHECK``,
#: ``006_deployment_key.sql:56``), so the enforcement is entirely
#: :func:`deployment_or_operator`; and there is deliberately no HTTP route that
#: issues or edits a key's set — so **the door ships dark by construction**: no
#: live key carries it until the owner adds it by hand (``customer_console.md``
#: §8 gate 8's capability-growth class, registered in ``work_plan.md`` §6).
MEMBER_ADMIN_CAPABILITY = "member_admin"

#: **The FIFTH capability, and the one that serves AI** (H-152).
#:
#: 🔴 **Why a deployment key needs to reach the Router at all.** The gateway
#: presents ONE `CUSTOMER_CONSOLE_ORG_KEY` from its environment, and that names
#: one tenant. A shared box has one slot and N tenants, so every tenant after
#: the first can never be served — the box does not fail, it serves tenant one
#: and is dark for the rest. `gateway/routes/seats.py` states the same shape in
#: its own words: *"On a shared multi-tenant deployment no single org key is
#: correct ... a STRUCTURAL dark, not a missing flag flip."*
#:
#: D-SEAT-4 already solved this one plane over. `GET /seats/overview` presents
#: the DEPLOYMENT key, which is per-box, and the Console derives the
#: organization from placement ∩ membership. This is the same move for the
#: Router.
#:
#: ⚠️ **Same three rules as `provision`, `seat_admin` and `member_admin`.** The
#: column default is `{resolve}`, so no existing key gains this by accident. A
#: key is widened by hand under §8 gate 7, and there is no HTTP route that
#: grants it.
SERVE_CAPABILITY = "serve"

#: **The SIXTH capability: a member reads their own organization's billing**
#: (H-152, the billing half).
#:
#: 🔴 **Why it exists.** The customer billing pages read the Console through
#: ``CUSTOMER_CONSOLE_ORG_KEY``, and that key names ONE tenant. On a shared box
#: the pages were either dark for every tenant, or showed one tenant's balance
#: to all of them. This capability opens the SAME reads under the per-box
#: deployment key, and the Console derives the organization from placement ∩
#: membership, as ``/registry/seats/overview`` does (D-SEAT-4).
#:
#: ⚠️ **Not a reuse of** :data:`SEAT_ADMIN_CAPABILITY` **or**
#: :data:`MEMBER_ADMIN_CAPABILITY`. Those open admin WRITES. This one opens
#: READS that any active member may make, and a balance is a different fact
#: from a seat. Folding it into either would widen a credential that was argued
#: for on a narrower basis.
#:
#: ⚠️ **Same three rules as the four before it.** A capability is not a scheme.
#: No migration carries this string. No HTTP route grants it, so a box's key
#: gains it by a hand edit under §8 gate 7, and the door ships dark until then.
BILLING_READ_CAPABILITY = "billing_read"

#: **The SEVENTH capability: a member buys for their own organization** (H-152,
#: the checkout half). It opens order creation, the order read-back and code
#: redemption under the deployment key — the three checkout doors the
#: organization key opened before.
#:
#: ⚠️ **Deliberately NOT folded into** :data:`BILLING_READ_CAPABILITY`. Reading
#: what was spent and spending are two different acts, and a key argued for on
#: "may read the bill" must not silently gain "may start a payment".
#:
#: ⚠️ **The Console asks only for an ACTIVE membership.** WHO may spend is the
#: tenant plane's ``billing:purchase``, checked at the gateway, exactly as the
#: workbench checked it for the organization key. The same three rules as the
#: capabilities above apply: no migration, no granting route, a hand edit.
BILLING_PURCHASE_CAPABILITY = "billing_purchase"

#: **The EIGHTH capability: the gateway meters sandbox time** (SBX-7a,
#: ``agent_sandbox.md`` §12.9 decision 1, confirmed by the owner 2026-12-02).
#: It opens ``POST /sandbox/steps/admit`` and ``POST /sandbox/steps/record``.
#:
#: 🔴 **It goes on its OWN deployment key.** The Internal token and the
#: ``serve`` key do not open these doors. A sandbox must not spend tokens, so
#: the key that admits a sandbox step must not also reach the Router. The
#: metered party never reports its own usage: the Console prices the step
#: from its own card, and the gateway sends only seconds.
#:
#: ⚠️ **Same three rules as the capabilities above.** A capability is not a
#: scheme. No migration carries this string. No HTTP route grants it, so the
#: production key is minted by hand (O-b, §8 gate 7), and the doors ship
#: dark until then.
SANDBOX_METER_CAPABILITY = "sandbox_meter"

#: **The NINTH capability: a box redeems the ticket of an operator act**
#: (OPC-ID-6, ``operator_signin_and_record.md`` §4.3). It opens
#: ``POST /registry/tickets/redeem`` and no door that makes a ticket.
#:
#: ⚠️ The same three rules as the capabilities above. The door is dark until a
#: key holds it. On Aroh, ``deploy/gcp/cc_key.sh`` gives it to the box key only
#: while the owner has ``AROH_OPERATOR_TICKET`` on (task 6976).
DOOR_REDEEM_CAPABILITY = "door_redeem"

#: **The TENTH capability: a person joins a company by its domain** (SGN-4b,
#: ``signin_and_joining.md`` §4.4). It opens ``POST /registry/members/domain-join``
#: and nothing else.
#:
#: 🔴 **Its door is the ONE door where a deployment key names an organization with
#: no other proof.** (The redeem door above names one too, and a ticket binds it.)
#: The owner approved that exception to R11 on 2026-12-27. The joiner is a
#: member of nothing yet, so placement ∩ membership has no answer to give. The
#: door accepts an org only when its current placement is the box of the key.
#:
#: ⚠️ **Not a reuse of** :data:`MEMBER_ADMIN_CAPABILITY`. That one adds a person
#: whom an active member invited. This one adds a person whom nobody invited,
#: into an org that the box names. A key argued for on the first basis must not
#: gain the second.
#:
#: ⚠️ **Same three rules as the capabilities above.** A capability is not a
#: scheme. No migration carries this string. No HTTP route grants it, so the
#: owner adds it by hand on each box (§8 gate 8), and the door ships dark. No
#: script and no env template names it. Fence:
#: ``tests/unit/test_console_domain_join.py``.
DOMAIN_JOIN_CAPABILITY = "domain_join"


@dataclass(frozen=True)
class Caller:
    """A verified organization key holder."""

    organization_id: str
    key_prefix: str
    #: The owning organization's lifecycle state, already resolved alongside the
    #: key (:func:`customer_console.store.resolve_key` returns it so callers do
    #: not each run a second query). CP-6's balance gate needs it: a **trial**
    #: organization gets no overdraft grace, because an unpaid account is where
    #: overdraft turns into unrecoverable cost.
    #:
    #: Defaults to ``"trial"`` rather than ``"active"`` deliberately — a path
    #: that forgets to set it then denies grace instead of granting it.
    organization_status: str = "trial"
    #: Attribution only. Never used to select rows, never used to authorise.
    member: str | None = None
    #: True when the holder of the API key says that it verified the member's
    #: signed proof (H-73, PLN-6a). :func:`_says_proven` says what that is worth.
    #: The usage row records it, and nothing else reads it yet. It is False
    #: when nobody proved the name in :attr:`member`, so a name alone can never
    #: draw an allowance (``seat_plans.md`` §4 rule 9).
    member_proven: bool = False
    agent: str | None = None
    module_slug: str | None = None
    run_id: str | None = None
    #: The ceiling of this run that the caller asked for (``X-CC-Run-Ceiling``,
    #: AUTO-8b-2b), parsed by :func:`_run_ceiling_of`. ``None`` means no header.
    #: ⚠️ It can only LOWER the fixed tripwire. ``main._spend_refusal`` takes
    #: ``credits.run_ceiling_for``, the min of the two, and only with the spend
    #: gate on. It selects no row and authorises nothing.
    run_ceiling: Decimal | None = None
    #: The key of one Studio build (``X-CC-Build``, STU-J3b-2a), parsed by
    #: :func:`_build_id_of`. ``None`` means no header. The gateway derives it
    #: on the server. ``main._spend_refusal`` sums the build for
    #: :attr:`organization_id`, never for an org that a header names.
    build_id: str | None = None


#: What ``control_audit.actor`` records for the SHARED operator token.
#:
#: ⚠️ **CP-12e renamed this from ``operator`` to ``breakglass``**, and the new
#: word is the whole point. The shared token bypasses every control in
#: ``operator_identity_and_access.md`` — the role matrix cannot judge a
#: credential that carries no role — so after CP-12e it IS the break-glass
#: path and nothing else (§6.4). A row carrying this actor is a row somebody
#: should look at, and calling it ``operator`` made it look routine.
#:
#: ⚠️ Old rows keep the old word. This changes what NEW rows say, not history.
SHARED_TOKEN_ACTOR = "breakglass"


@dataclass(frozen=True)
class StaffIdentity:
    """Who is doing a staff action, and how they proved it.

    The FIFTH scheme (CP-12b), and it earns its place on the same argument the
    fourth did. **The operator token identifies no one. A staff session
    identifies a person.** An actor *header* beside the shared token would not
    give that property: a leaked operator token could then forge any actor, and
    it would forge it exactly when the log matters most.
    """

    #: What lands in ``control_audit.actor`` — an email, or
    #: :data:`SHARED_TOKEN_ACTOR`.
    actor: str
    #: ``None`` under the shared token, which belongs to no person.
    operator_id: str | None = None
    #: ``None`` under the shared token. CP-12c binds this to the route matrix.
    role: str | None = None
    session_id: str | None = None

    @property
    def is_session(self) -> bool:
        """True when a PERSON proved this, not a shared secret."""
        return self.session_id is not None

    @property
    def actor_kind(self) -> ActorKind:
        """The kind for ``control_audit.actor_kind``. Only a session is staff."""
        return "staff" if self.is_session else "breakglass"

    @property
    def audit_actor(self) -> Actor:
        """The name and the kind of each record that this credential writes."""
        return Actor(self.actor, self.actor_kind)


def _staff_session(token: str) -> StaffIdentity:
    """Resolve a ``cc_sess_`` token to the person behind it, or refuse **401**.

    The credential resolves the actor, and nothing else may — the property
    ``keys.py`` already states for organization keys, applied to staff.
    """
    from customer_console import operator_sessions

    split = split_key(token)
    if split is None:
        raise HTTPException(status_code=401, detail="Unauthorized")
    prefix, secret = split

    now = datetime.now(UTC)
    with get_engine().begin() as conn:
        row = store.operator_session_by_prefix(conn, prefix)
        try:
            operator_sessions.verify(row, secret=secret, now=now)
        except operator_sessions.SessionRejected:
            # One refusal for every cause. A 401 that said which would tell a
            # stranger whether a prefix they guessed exists.
            raise HTTPException(
                status_code=401, detail="Unauthorized"
            ) from None
        # Only an ADMITTED request moves the idle clock. Touching on refusal
        # would let a holder of a revoked token keep the row warm.
        store.operator_session_touch(conn, str(row["id"]))

    return StaffIdentity(
        actor=str(row["email"]),
        operator_id=str(row["operator_id"]),
        role=str(row["role"]),
        session_id=str(row["id"]),
    )


def _stash(request: Request, identity: StaffIdentity) -> StaffIdentity:
    """Record the identity on the request, and return it.

    ⚠️ **One setter, and this is it.** A dual-arm door (``/orgs/provision``,
    ``/registry/seats``) resolves its caller through a dependency that returns
    ``None`` for the operator arm, so the route body has no other way to learn
    who acted. ``request.state`` is FastAPI's own place for per-request context
    set by a dependency, so this is the idiom rather than a second channel —
    but it is written in ONE function precisely so it cannot become one.
    """
    request.state.staff = identity
    return identity


def _enforce_role(request: Request, identity: StaffIdentity) -> None:
    """Apply the §5 matrix to a SESSION. Refuses **403**, fails CLOSED.

    The route TEMPLATE is read from the matched route rather than from the URL,
    so a path parameter cannot smuggle a caller into a different rule.
    """
    from customer_console import operator_elevation, operator_roles

    route = request.scope.get("route")
    path = getattr(route, "path", None) or request.url.path
    try:
        rule = operator_roles.check_route(identity.role, request.method, path)
    except operator_roles.RoleForbidden:
        raise HTTPException(status_code=403, detail="Forbidden") from None

    if not rule.elevated:
        return

    # ⚠️ **D72 (2026-09-18) — elevation is OFF unless a deployment asks for
    # it.** The rank check above already ran and still binds; this is the
    # second factor on top of a rank the person holds. With two operators who
    # are both owners, it stood between the owner and a reversible act rather
    # than between an attacker and the data. `operator_elevation` carries the
    # reasoning and the trigger to turn it back on.
    if not operator_elevation.elevation_required():
        return

    # D64.4 — the sharp edges need a WINDOW as well as the role. The window is
    # read per request, so one that expired mid-session stops the next action
    # rather than the next sign-in.
    with get_engine().begin() as conn:
        window = store.operator_elevation_live(conn, identity.operator_id)
    try:
        operator_elevation.check_window(window, now=datetime.now(UTC))
    except operator_elevation.NotElevated:
        # Same 403 body as a rank refusal. Telling the two apart would say
        # "your role is fine, you just need to elevate", which is a hint an
        # attacker holding a stolen admin session would act on.
        raise HTTPException(status_code=403, detail="Forbidden") from None


def require_operator(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
) -> StaffIdentity:
    """Refuse anything that is not staff. Fails CLOSED when unconfigured.

    Two credentials reach this door, and which one is presented decides which
    check runs. It is never both:

      * ``cc_sess_<prefix>_<secret>`` — an **operator session** (CP-12b). A
        person. The shared token is not consulted, so a box that has retired it
        still admits real operators.
      * anything else — the **shared operator token**, unchanged from CP-3.
        Scripts hold it today. After CP-12e it is the break-glass path.

    ⚠️ The return value changed in CP-12b from ``None`` to a
    :class:`StaffIdentity`. Routes that only need the gate keep writing
    ``_: Operator`` and are unaffected. Routes that AUDIT must pass
    ``actor=staff.audit_actor`` rather than a literal actor, and
    ``test_operator_session.py`` fails on any that do not.
    """
    presented = ""
    if authorization and authorization.startswith("Bearer "):
        presented = authorization.removeprefix("Bearer ").strip()

    if presented and is_operator_session(presented):
        # Stash BEFORE the role check. A refusal of the check then has a name,
        # and `main._audit_refusals` records who tried a write.
        identity = _stash(request, _staff_session(presented))
        _enforce_role(request, identity)
        return identity

    expected = os.environ.get("CUSTOMER_CONSOLE_OPERATOR_TOKEN", "").strip()
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="CUSTOMER_CONSOLE_OPERATOR_TOKEN is not configured",
        )
    if not presented:
        # No key at all is not a guess, so it does not count.
        raise HTTPException(status_code=401, detail="Unauthorized")
    # ⚠️ The compare comes BEFORE the limit, so a correct key always passes
    # (``operator_signin_and_record.md`` §5.2 point 6). Bytes, because
    # `compare_digest` raises on a str that is not ASCII, and a header can
    # hold one: a wrong key would then answer 500 and not count.
    if not secrets.compare_digest(presented.encode(), expected.encode()):
        if names_another_scheme(presented, than=expected):
            # A key of another class at the wrong door is not a guess of this
            # one. A box with a wrong setting must not raise the alarm.
            raise HTTPException(status_code=401, detail="Unauthorized")
        # The operator arm of a dual-arm door counts here too, or that door
        # would be the way around the limit.
        raise operator_breakglass.refuse_wrong_key(request)
    # ⚠️ The SHARED token carries no role, so the matrix cannot judge it and
    # deliberately does not try. It keeps reaching everything, which is what
    # makes it the BREAK-GLASS credential (§6.4) — and is exactly why using it
    # is an owner act (work_plan.md §6.1, CP-12 block (f)).
    #
    # Every use is announced: a WARNING that an alert rule can fire on, and one
    # row a minute for each route. The Console does not send the mail itself.
    operator_breakglass.announce_use(
        request,
        actor=SHARED_TOKEN_ACTOR,
        alert_to=os.environ.get("OPERATOR_ALERT_EMAIL", "<unset>"),
    )
    return _stash(request, StaffIdentity(actor=SHARED_TOKEN_ACTOR))


def require_internal(
    authorization: Annotated[str | None, Header()] = None,
) -> None:
    """Refuse anything that is not the Router (or another internal component).

    A **distinct** secret from the operator token, not an alias for it. The
    operator token is held by staff and used from consoles and scripts; this one
    is held by a service and used on the metering path. Sharing them would mean
    a leaked console credential could rewrite ledgers — and on the running
    Metorite box, `GATEWAY_INTERNAL_TOKEN` being byte-identical to
    `LITELLM_MASTER_KEY` is exactly that mistake, already recorded as an
    owner-gated defect (work_plan.md §6). Do not repeat it here.
    """
    expected = os.environ.get("CUSTOMER_CONSOLE_INTERNAL_TOKEN", "").strip()
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="CUSTOMER_CONSOLE_INTERNAL_TOKEN is not configured",
        )
    presented = ""
    if authorization and authorization.startswith("Bearer "):
        presented = authorization.removeprefix("Bearer ").strip()
    if not presented or not secrets.compare_digest(presented, expected):
        raise HTTPException(status_code=401, detail="Unauthorized")


# Which states may spend AI is decided by ONE state machine, in
# `customer_console.lifecycle`, read by every surface. This used to be a local
# frozenset here — a second copy of the answer, and the copy that drifts
# permissively is the one that gives away product.


def _caller_from_key(
    authorization: str | None, *, permits: Callable[[OrgCapabilities], bool],
) -> Caller:
    """Resolve and gate an organization key. **One key resolution, two gates.**

    ``permits`` is the lifecycle question this door asks — never a second copy
    of the state machine, and never a local frozenset of state names. Two
    doors ask two different questions of the SAME machine:

    * ``can_use_ai`` for the Router and ``/me`` — spending is the first thing
      to go, because it is the thing that costs us money in real time;
    * ``can_pay`` for the checkout — because ``can_use_ai`` is false for
      exactly the ``suspended`` customer who most needs to pay, and shutting
      the checkout on them was the measured defect CP-9 §9.3(5) records.

    Raises 401 for a missing, malformed, unknown or revoked key. The four cases
    return the SAME message on purpose: distinguishing "no such key" from
    "wrong secret" tells an attacker which half of their guess was right.
    """
    token = ""
    if authorization and authorization.startswith("Bearer "):
        token = authorization.removeprefix("Bearer ").strip()

    parsed = split_key(token) if token else None
    if parsed is None:
        raise HTTPException(status_code=401, detail="Invalid API key")
    prefix, secret = parsed

    with get_engine().begin() as conn:
        resolved = store.resolve_key(conn, prefix=prefix)

    # Verify even when the prefix is unknown, against a dummy hash, so the two
    # rejection paths execute the same work.
    #
    # ⚠️ Do NOT record this as a proven constant-time property. Measured during
    # verification: one hash costs ~0.0006 ms against a ~3.3 ms request, and the
    # observed unknown-vs-wrong-secret delta was noise (and negative). What it
    # does not equalise is the real discriminator — an index hit versus a miss
    # on llm_api_key.prefix. It is cheap defence in depth; the property that IS
    # tested is that both paths return an identical response body.
    _dummy = "0" * 64
    if resolved is None:
        verify_secret(secret, _dummy)
        raise HTTPException(status_code=401, detail="Invalid API key")

    organization_id, key_hash, org_status = resolved
    if not verify_secret(secret, key_hash):
        raise HTTPException(status_code=401, detail="Invalid API key")

    # A live key belonging to a dead organization is still a dead organization
    # (F4 — verification found a `cancelled` org metering happily). 403, not
    # 401: the credential is valid and the caller should be told the account is
    # the problem, not sent to re-authenticate in a loop.
    if not permits(capabilities_of(org_status)):
        raise HTTPException(
            status_code=403,
            detail=f"organization is {org_status}",
        )

    return Caller(
        organization_id=organization_id,
        key_prefix=prefix,
        organization_status=org_status,
    )


def _run_ceiling_of(raw: str | None, run_id: str | None) -> Decimal | None:
    """The parsed ``X-CC-Run-Ceiling`` of a call (AUTO-8b-2b), or ``None``.

    Both arms call it AFTER the credential checks, so a caller with no valid
    credential still gets its 401 or 403 first.

    🔴 **400 ``run_ceiling_invalid``, never the default.** A value that
    :func:`credits.parse_run_ceiling` refuses is a 400. So is a ceiling with
    no ``X-CC-Run``: the ceiling binds one run, and a call with no run has
    nothing to bind. Ignoring it would serve a caller that asked for a lower
    ceiling with no ceiling at all.

    ⚠️ The 400 holds with the spend gate off too, because the header is a wire
    contract. A value that parses changes nothing until the gate is on.
    No meter row is written: the dependency raises before the serving route
    runs, so ``main._REFUSAL_REASONS`` stays closed.
    """
    if raw is None:
        return None
    try:
        ceiling = parse_run_ceiling(raw)
    except RunCeilingInvalid as exc:
        raise HTTPException(
            status_code=400,
            detail={"reason": RUN_CEILING_INVALID, "message": str(exc)},
        ) from None
    if not (run_id or "").strip():
        raise HTTPException(
            status_code=400,
            detail={
                "reason": RUN_CEILING_INVALID,
                "message": "X-CC-Run-Ceiling needs X-CC-Run: the ceiling binds one run",
            },
        )
    return ceiling


def _build_id_of(raw: str | None) -> str | None:
    """The parsed ``X-CC-Build`` of a call (STU-J3b-2a), or ``None``.

    Both arms call it AFTER the credential checks, at the point where
    :func:`_run_ceiling_of` parses ``X-CC-Run-Ceiling``.

    🔴 **400 ``build_id_invalid``, never a drop.** A dropped value would
    serve the call with no build cap. The 400 holds with the spend gate off
    too, because the header is a wire contract. No meter row is written: the
    dependency raises before the serving route runs.
    """
    try:
        return parse_build_id(raw)
    except BuildIdInvalid as exc:
        raise HTTPException(
            status_code=400,
            detail={"reason": BUILD_ID_INVALID, "message": str(exc)},
        ) from None


def _says_proven(x_cc_member: str | None, x_cc_member_proven: str | None) -> bool:
    """True when the call names a member AND says that the gateway proved it.

    ⚠️ It is a claim of the KEY HOLDER. The deployment arm also asks for a
    membership row, of any status, so a suspended member passes. The org-key arm
    asks for none. So an allowance needs its own check of an active member with a
    live seat, on both arms (PLN-7). A browser never reaches this door.
    """
    return bool((x_cc_member or "").strip()) and (x_cc_member_proven or "").strip() == "1"


def organization_from_key(
    authorization: Annotated[str | None, Header()] = None,
    x_cc_member: Annotated[str | None, Header()] = None,
    x_cc_agent: Annotated[str | None, Header()] = None,
    x_cc_module: Annotated[str | None, Header()] = None,
    x_cc_run: Annotated[str | None, Header()] = None,
    x_cc_run_ceiling: Annotated[str | None, Header()] = None,
    x_cc_build: Annotated[str | None, Header()] = None,
    x_cc_member_proven: Annotated[str | None, Header()] = None,
) -> Caller:
    """Resolve the calling organization from its API key, gated on ``can_use_ai``.

    Note what is deliberately absent: there is no ``X-CC-Org`` parameter and no
    ``org_slug`` body field. The organization is a property of the credential,
    full stop. If a caller sends ``X-CC-Org``, FastAPI ignores it — it is not
    bound anywhere — which is the desired outcome and is pinned by a test rather
    than left to a reader's confidence.

    ``X-CC-Run-Ceiling`` (AUTO-8b-2b) is a number and never names an org. It
    can only lower the ceiling of the caller's OWN run, because the run spend
    is summed for the org that the key resolved (:func:`_run_ceiling_of`).
    """
    caller = _caller_from_key(
        authorization, permits=lambda caps: caps.can_use_ai
    )
    return replace(
        caller,
        member=x_cc_member,
        member_proven=_says_proven(x_cc_member, x_cc_member_proven),
        agent=x_cc_agent,
        module_slug=x_cc_module,
        run_id=x_cc_run,
        run_ceiling=_run_ceiling_of(x_cc_run_ceiling, x_cc_run),
        build_id=_build_id_of(x_cc_build),
    )


def organization_from_key_or_deployment(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
    x_cc_member: Annotated[str | None, Header()] = None,
    x_cc_agent: Annotated[str | None, Header()] = None,
    x_cc_module: Annotated[str | None, Header()] = None,
    x_cc_run: Annotated[str | None, Header()] = None,
    #: "1" when the gateway VERIFIED the member's signed proof (H-73). The
    #: deployment arm requires it. The org arm records it on the usage row and
    #: refuses nothing (PLN-6a).
    x_cc_member_proven: Annotated[str | None, Header()] = None,
    #: AUTO-8b-2b. Both arms parse it with :func:`_run_ceiling_of`.
    x_cc_run_ceiling: Annotated[str | None, Header()] = None,
    #: STU-J3b-2a. Both arms parse it with :func:`_build_id_of`.
    x_cc_build: Annotated[str | None, Header()] = None,
    #: A check and never a choice: :func:`check_session_org`. The deployment
    #: arm only, because an org key fixes its organization.
    x_cc_session_org: Annotated[str | None, Header()] = None,
) -> Caller:
    """The Router's door, opened by an ORG key or a DEPLOYMENT key (H-152).

    🔴 **A self-serve customer could never be served.** The gateway holds one
    ``CUSTOMER_CONSOLE_ORG_KEY``, which names one tenant, so a shared box is
    dark for every tenant after the first. Minting more organization keys does
    not help — there is one environment slot and N tenants, so the second key
    has nowhere to live.

    **The deployment key is per-BOX**, so it works for every tenant on it. The
    organization is then DERIVED Console-side from placement ∩ membership,
    exactly as ``GET /seats/overview`` derives it (D-SEAT-4).

    ⚠️ **The caller still makes no tenant claim (R11).** It presents its own
    credential and the acting member, and the Console decides which
    organization that pair resolves to. There is no ``X-CC-Org``, on either
    arm, for the reason :func:`organization_from_key` states.

    ⚠️ **The org arm is UNCHANGED and is still the first thing tried**, so
    every existing caller, test and refusal keeps its exact behaviour. The
    shape of the token dispatches, never a fallback ladder — an org key that
    fails is refused as an org key, not retried as a deployment key.

    Three refusals the deployment arm adds, and each is a different question:

    * **400** — no ``X-CC-Member``. The arm cannot derive an organization
      without one, and guessing "the only org on this box" is the
      ``count(*) = 1`` inference D46.6 item 3 forbids by name.
    * **403** — the member resolves to NO organization on this deployment.
      Same body as an unknown member on purpose: telling those two apart is an
      existence oracle over the membership of every tenant on the box.
    * **409** — the member belongs to MORE THAN ONE organization here. A
      ``deleted`` one does not count (:func:`_drop_closed_orgs`). The same
      answer ``/registry/seats/overview`` gives, for the same reason: the
      Console will not pick one, because picking would bill the wrong tenant.

    **An APP box (CP-APP, Aroh).** When the key's deployment names an app
    (``deployment.app``), the organization comes from ``org_app`` instead of
    ``org_placement`` (:func:`store.app_visible_orgs`). Two things change, and
    nothing else does:

    * **403** when the member holds no live seat of the app. The seat count is
      the cap on who may spend through the app.
    * The call is metered under the app's name when the box sends no
      ``X-CC-Agent`` or ``X-CC-Module`` (:func:`apps.app_attribution`).
    """
    token = ""
    if authorization and authorization.startswith("Bearer "):
        token = authorization.removeprefix("Bearer ").strip()
    parsed = split_key(token) if token else None

    # ⚠️ Shape dispatch. Anything that is not a deployment key — including a
    # malformed token — goes to the organization arm and gets its refusal,
    # unchanged. This must never become a ladder that retries.
    if parsed is None or not is_deployment_key(parsed[0]):
        return organization_from_key(
            authorization, x_cc_member, x_cc_agent, x_cc_module, x_cc_run,
            x_cc_run_ceiling=x_cc_run_ceiling,
            x_cc_build=x_cc_build,
            x_cc_member_proven=x_cc_member_proven,
        )

    prefix, secret = parsed
    with get_engine().begin() as conn:
        resolved = store.resolve_deployment_key(conn, prefix=prefix)

    # The same dummy-hash shape both sibling doors use, and the same single
    # body for all four bad-credential cases.
    if resolved is None:
        verify_secret(secret, "0" * 64)
        raise HTTPException(status_code=401, detail="Invalid API key")
    deployment_id, key_hash, capabilities = resolved
    if not verify_secret(secret, key_hash):
        raise HTTPException(status_code=401, detail="Invalid API key")

    if SERVE_CAPABILITY not in capabilities:
        _log.warning(
            "deployment_key.capability_refused",
            extra={"capability": SERVE_CAPABILITY, "key_prefix": prefix},
        )
        raise HTTPException(
            status_code=403,
            detail=f"deployment key lacks the {SERVE_CAPABILITY!r} capability",
        )

    return _caller_for_member(
        deployment_id=deployment_id,
        prefix=prefix,
        x_cc_member=x_cc_member,
        x_cc_member_proven=x_cc_member_proven,
        x_cc_agent=x_cc_agent,
        x_cc_module=x_cc_module,
        x_cc_run=x_cc_run,
        x_cc_run_ceiling=x_cc_run_ceiling,
        x_cc_build=x_cc_build,
        x_cc_session_org=x_cc_session_org,
    )


def _proven_member(
    x_cc_member: str | None, x_cc_member_proven: str | None, *, prefix: str
) -> str:
    """The member a deployment key names, only when the gateway proved it.

    The two header checks of :func:`_caller_for_member`, moved here with no
    change so that the sandbox record door (SBX-7a) applies them too. That
    door reads the org from the hold, so it needs the member only for the
    usage row.
    """
    member = (x_cc_member or "").strip()
    if not member:
        raise HTTPException(
            status_code=400,
            detail=(
                "a deployment key must send X-CC-Member; the organization is "
                "derived from it, never inferred"
            ),
        )
    # 🔴 **Only a PROVEN member may pick the organization (2026-09-28).** On
    # this arm the member IS the tenant decision, and `X-CC-Member` is a claim
    # any holder of the gateway's LLM key can make: every agent, and the
    # mutation sandbox. Without this check one tenant's code could name another
    # tenant's member and bill that tenant. The gateway sets the flag only
    # after `member_proof.verify_member` accepts a signature minted for a
    # session-verified or server-derived member (H-73), and it refuses to send
    # an unproven member on this arm too. This is the second of the two locks.
    # The org arm needs neither: its organization is fixed by the key.
    if not _says_proven(x_cc_member, x_cc_member_proven):
        _log.warning("deployment_key.member_unproven", extra={"key_prefix": prefix})
        raise HTTPException(
            status_code=403,
            detail=(
                "a deployment key must send a PROVEN member; an unsigned "
                "X-CC-Member cannot choose the organization"
            ),
        )

    return member


#: Refuse each call whose box names another organization (task 7058). Off by
#: default. The Console reads it on each request.
SESSION_ORG_FLAG = "CUSTOMER_CONSOLE_SESSION_ORG_REFUSES"


def session_org_refuses(env: Mapping[str, str] | None = None) -> bool:
    """Does EVERY mismatch of the organization stop the call? **Off** unless set."""
    source = os.environ if env is None else env
    return (source.get(SESSION_ORG_FLAG) or "").strip().lower() in ("1", "true", "yes", "on")


def names_another_org(org: Mapping[str, Any], said: str | None) -> str | None:
    """The slug that the box sent, when it is not *org*. Else None."""
    named = (said or "").strip().lower()
    return None if named in ("", str(org["slug"]).lower()) else named


def check_session_org(
    conn: Any,
    org: Mapping[str, Any],
    said: str | None,
    *,
    email: str,
    deployment_id: str,
    key_prefix: str,
    door: str,
) -> None:
    """Compare OUR answer with the organization that the box signed the person in to.

    The two planes keep their own membership rows, so they can differ (task 7058).

    🔴 **``X-CC-Session-Org`` never selects** (R11). *org* is the answer of
    placement ∩ membership, made before this runs. The header can only stop a
    call. So a false header gains nothing: it refuses the call of its own sender.

    Two mismatches, and only one waits for the flag:

    * The person HAS a row in the named organization. This is always **409**.
    * The person has none. One organization can have two slugs, so the flag decides.

    A box that sends no header is an old box or an app box, and it passes.
    """
    named = names_another_org(org, said)
    if named is None:
        return
    known = store.has_membership_row(
        conn, deployment_id=deployment_id, email=email, slug=named
    )
    refuses = known or session_org_refuses()
    # The line names OUR organization by id, and no person. It never repeats the
    # header, which is text from outside. 🔴 The values are in the MESSAGE: this
    # service has no formatter, so the journal does not show an `extra`.
    _log.warning(
        "deployment_key.session_org_mismatch door=%s known=%s refused=%s "
        "organization_id=%s key_prefix=%s",
        door, str(known).lower(), str(refuses).lower(), org["organization_id"], key_prefix,
    )
    if refuses:
        raise HTTPException(
            status_code=409,
            detail=(
                "this person works in another organization on this deployment "
                "than the Console has on record; ask an operator to correct it"
            ),
        )


def _drop_closed_orgs(visible: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """*visible* without each organization that nobody can sign in to (task 6641).

    A ``deleted`` organization keeps its membership rows. It is not a second
    choice for the member, so it must not make :func:`_caller_for_member`
    answer 409. The test is ``can_sign_in``, as in resolve and the admin doors.
    So a ``suspended`` or ``cancelled`` organization still counts.

    When every organization is closed, one closed row stays. The lifecycle
    gate of the caller then answers 403 with the state, and never serves it.
    """
    open_orgs = [o for o in visible if capabilities_of(str(o["status"])).can_sign_in]
    return open_orgs or visible[:1]


def _caller_for_member(
    *,
    deployment_id: str,
    prefix: str,
    x_cc_member: str | None,
    x_cc_member_proven: str | None,
    x_cc_agent: str | None = None,
    x_cc_module: str | None = None,
    x_cc_run: str | None = None,
    x_cc_run_ceiling: str | None = None,
    x_cc_build: str | None = None,
    x_cc_session_org: str | None = None,
) -> Caller:
    """The organization of a PROVEN member on this box, as a :class:`Caller`.

    The member half of :func:`organization_from_key_or_deployment`, moved here
    with no change so that two doors share it. The Router door calls it after
    the ``serve`` check. The sandbox meter doors call it after the
    ``sandbox_meter`` check (SBX-7a, :func:`sandbox_meter_caller`).

    🔴 **One derivation, never two.** Placement ∩ membership, the app-box
    seat rule, the 400, 403 and 409 refusals and the lifecycle gate live here
    once. A second copy would let the two doors bill different tenants for one
    member.
    """
    member = _proven_member(x_cc_member, x_cc_member_proven, prefix=prefix)

    with get_engine().begin() as conn:
        # CP-APP: an APP box (Aroh) sees members through `org_app`, never
        # through `org_placement`. Which read runs is decided by the box the
        # key belongs to, never by a header.
        app = store.deployment_app(conn, deployment_id=deployment_id)
        if app is None:
            placed = store.deployment_visible_orgs(
                conn, deployment_id=deployment_id, email=member, works_in=x_cc_session_org
            )
            visible = _drop_closed_orgs(placed)
            # 🔴 This read still returns a removed person, unlike the app read
            # below. It hides an unaccepted invitation only. So when the drop
            # leaves one organization, check it here. If not, a person who was
            # removed from that live organization would spend its credits, where
            # they got 409 before.
            if (
                len(placed) > len(visible) == 1
                and store.membership_status(
                    conn,
                    org_id=visible[0]["organization_id"],
                    identity_id=visible[0]["identity_id"],
                )
                in ("removed", "suspended")
            ):
                visible = []
            seated = True
        else:
            visible = _drop_closed_orgs(
                store.app_visible_orgs(
                    conn, deployment_id=deployment_id, app=app, email=member
                )
            )
            # 🔴 An app member spends only while they hold the app's seat.
            # Without this the one key of the app box would serve every
            # member of an entitled organization, and the seat count would
            # cap nothing.
            seated = len(visible) == 1 and store.has_live_seat(
                conn,
                org_id=visible[0]["organization_id"],
                plan_slug=app,
                identity_id=visible[0]["identity_id"],
            )
    if not visible:
        # 403 and NOT a message naming the member or the box. Telling "no such
        # member" apart from "not on this deployment" reads out the membership
        # of every tenant placed here.
        # Task 6818: one line, so an operator can find this refusal. It names no
        # member and no organization.
        _log.warning("deployment_key.no_organization", extra={"key_prefix": prefix})
        raise HTTPException(status_code=403, detail="no organization for this member")
    if len(visible) > 1:
        raise HTTPException(
            status_code=409,
            detail=(
                "this member belongs to more than one organization on this "
                "deployment; the Console will not choose one"
            ),
        )

    org = visible[0]
    # The compare is first, so a healthy call opens no second transaction.
    if names_another_org(org, x_cc_session_org):
        with get_engine().begin() as conn:
            check_session_org(
                conn, org, x_cc_session_org, email=member,
                deployment_id=deployment_id, key_prefix=prefix, door="ai",
            )
    org_status = str(org.get("status") or "trial")
    # ⚠️ **The SAME lifecycle gate the organization arm applies.** Without this
    # the deployment arm would serve a `suspended` or `cancelled` tenant that
    # the org-key door refuses — F4's defect, reachable through a second door.
    if not capabilities_of(org_status).can_use_ai:
        raise HTTPException(status_code=403, detail=f"organization is {org_status}")

    # AUTO-8b-2b: each `Caller` below parses `X-CC-Run-Ceiling` last, after
    # every credential, tenant and seat check, as the org arm does.
    if app is not None:
        if not seated:
            _log.warning("deployment_key.app_unseated", extra={"key_prefix": prefix})
            raise HTTPException(
                status_code=403,
                detail=f"this member holds no {app} seat; take one first",
            )
        # The call is metered under the app's name when the box does not
        # name an agent or a module itself (`apps.app_attribution`).
        agent, module_slug = app_attribution(
            app, agent=x_cc_agent, module_slug=x_cc_module
        )
        return Caller(
            organization_id=str(org["organization_id"]),
            key_prefix=prefix,
            organization_status=org_status,
            member=x_cc_member,
            member_proven=True,  # `_proven_member` refused every other call
            agent=agent,
            module_slug=module_slug,
            run_id=x_cc_run,
            run_ceiling=_run_ceiling_of(x_cc_run_ceiling, x_cc_run),
            build_id=_build_id_of(x_cc_build),
        )

    return Caller(
        organization_id=str(org["organization_id"]),
        # The DEPLOYMENT key's prefix. It is what acted, and the usage row has
        # to name the credential that acted rather than an org key that was
        # never presented.
        key_prefix=prefix,
        organization_status=org_status,
        member=x_cc_member,
        member_proven=True,  # `_proven_member` refused every other call
        agent=x_cc_agent,
        module_slug=x_cc_module,
        run_id=x_cc_run,
        run_ceiling=_run_ceiling_of(x_cc_run_ceiling, x_cc_run),
        build_id=_build_id_of(x_cc_build),
    )


def organization_for_payment(
    authorization: Annotated[str | None, Header()] = None,
) -> Caller:
    """The checkout's door: the same key, gated on ``can_pay`` (CP-9 §9.3(5)).

    **Not a fifth scheme.** It reuses ``organization_from_key``'s resolution
    verbatim — same table, same prefix lookup, same constant-time verify, same
    identical refusal for the four bad-credential cases — and differs in
    exactly one respect: which lifecycle question it asks. Measured 2026-08-18:
    ``organization_from_key`` 403s a ``suspended`` organization, so the
    customer who most needs to pay was the one the door was shut on.

    ⚠️ It binds **no attribution headers**. ``X-CC-Member`` and friends refine
    LLM usage attribution inside an organization; an order has no member and
    inventing one from a header would be the first step towards a header that
    decides something.
    """
    return _caller_from_key(authorization, permits=lambda caps: caps.can_pay)


def customer_or_operator(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
) -> Caller | None:
    """The catalog's door: a CUSTOMER key on ``can_pay``, **or** the operator.

    ``GET /billing/catalog`` is read by two different people asking the same
    question. A customer reads it on the way to paying us. **Platform staff
    read it on the way to activating that customer manually** — the Operator
    Console's activate form is a plan picker, and a picker needs the ladder.
    Until this arm existed the staff surface presented the one credential it
    holds, got the customer door's *"Invalid API key"*, and rendered an empty
    dropdown over a disabled button (measured 2026-08-23 against `hathilabs`).

    **Widened rather than duplicated.** A second Operator-gated catalog route
    would be a second answer to "what may be sold", which root ``CLAUDE.md``
    §5 forbids by name and which :func:`deployment_or_operator` already
    declined to do for the same reason. One route, two schemes.

    **Why the operator arm leaks nothing.** This is the one door where the two
    schemes can share a body without an argument, because the body is not
    per-organization *by construction*: ``store.active_plans`` takes no
    organization, the route binds no caller, and
    ``test_the_catalog_read_carries_no_per_org_state_and_paise_only`` pins both
    halves. There is no cross-tenant fact here for staff to over-read — which
    is exactly why the widening is safe HERE and would not be on
    ``/me/seats``, its ``PayingCaller`` sibling one route along, whose whole
    body is one organization's numbers.

    **The token's shape dispatches, and it is not a fallback ladder** — the
    property :func:`deployment_or_operator` states and the reason is identical.
    A token that parses as ``cc_<env>_<prefix>_<secret>`` goes to the customer
    arm and is refused there or nowhere; it is never retried as an operator
    token. The one exception is the session scheme of the next paragraph. So an operator token shaped like a key stays refused, the rule
    ``test_a_key_shaped_operator_token_is_still_not_a_key`` already pins.

    🔴 **One scheme of that shape is not a key: ``cc_sess_``, the session of a
    named person** (CP-12b). It parses, so this door sent it to the customer
    arm, and each person who signed in by name got a 401 (task 7057). It goes
    to the operator arm ONLY, and it is never tried as a customer key. The test
    is :func:`is_operator_session` on the whole token, the same call that
    :func:`require_operator` makes, so the two cannot disagree on a token.
    Fence: ``TestTheCatalogsNamedSession`` in ``test_customer_console_payments``.

    Anything else — including **no token at all** — goes to
    :func:`require_operator` unchanged, and that carries its **503 when the
    operator token is unconfigured**: widening a door must not make it the one
    surface that opens on a box where the rest of the service fails closed.

    Returns the :class:`Caller` on the customer arm and ``None`` on the
    operator arm, the same two-arm shape :data:`ResolveCaller` uses. The route
    binds it to ``_``: neither arm has an organization the catalog could use.
    """
    token = ""
    if authorization and authorization.startswith("Bearer "):
        token = authorization.removeprefix("Bearer ").strip()

    if is_operator_session(token) or split_key(token) is None:
        require_operator(request, authorization)
        return None

    return _caller_from_key(authorization, permits=lambda caps: caps.can_pay)


@dataclass(frozen=True)
class DeploymentCaller:
    """A verified deployment key holder — CP-2b's fourth scheme.

    Note what is **not** here: no ``organization_id``. A deployment is not a
    tenant (D15 — a deployment is a *placement*), and which organizations this
    caller may see is a live property of ``org_placement``, resolved per
    request. Caching an org list on the credential would make a re-placement
    take effect whenever the key was last minted.
    """

    deployment_id: str
    key_prefix: str
    #: What this credential was issued for, as stored. The capabilities are
    #: the ``*_CAPABILITY`` constants of this module, and a key
    #: may hold any subset; the DEFAULT here is the narrowest one, so a
    #: construction that forgets to pass the set denies rather than grants.
    #: Checked in the dependency below, before the route body runs — never by an
    #: ``if`` inside an endpoint.
    capabilities: frozenset[str] = frozenset({RESOLVE_CAPABILITY})
    #: ``X-CC-Session-Org`` as sent. A claim for :func:`check_session_org` to
    #: compare, and nothing may select a row with it.
    session_org: str | None = None


def deployment_or_operator(capability: str):
    """Build the dependency for an endpoint **both** schemes may open.

    One endpoint, two schemes, and the *credential* chooses which
    (``customer_console.md`` §6 CP-2b clause 3, clause 12). Two endpoints would
    be a second way to do an existing thing, which root ``CLAUDE.md`` §5
    forbids by name.

    **The token's shape dispatches, and it is not a fallback ladder.** A token
    whose canonical prefix names the deployment env goes to the deployment arm
    and is refused there or nowhere — it is never retried as an operator token.
    Anything else goes to :func:`require_operator`, unchanged, including its
    **503 when the operator token is unconfigured**: this endpoint must not
    become the one door that opens on a box where the rest of the service fails
    closed.

    A consequence worth stating, because it is a property and not an accident:
    an operator token that happens to be *shaped* like a deployment key is
    refused. That is the same rule
    ``test_a_key_shaped_operator_token_is_still_not_a_key`` already pins for
    the organization key, and the reason is identical — a credential's scheme
    must be decided by what it is, not by trying each comparison until one
    passes.
    """

    def _dependency(
        request: Request,
        authorization: Annotated[str | None, Header()] = None,
    ) -> DeploymentCaller | None:
        """Return the deployment caller, or ``None`` for the operator arm."""
        token = ""
        if authorization and authorization.startswith("Bearer "):
            token = authorization.removeprefix("Bearer ").strip()

        parsed = split_key(token) if token else None
        if parsed is None or not is_deployment_key(parsed[0]):
            # The identity lands on `request.state.staff`, which is how the
            # operator arm of a DUAL-ARM door names the person in its audit
            # row. CP-12b could not, and said so.
            require_operator(request, authorization)
            return None

        prefix, secret = parsed
        with get_engine().begin() as conn:
            resolved = store.resolve_deployment_key(conn, prefix=prefix)

        # Same shape as `organization_from_key`: verify against a dummy hash on
        # the unknown-prefix path so both rejections do the same work, and
        # return the SAME body either way — "no such key" told apart from
        # "wrong secret" tells an attacker which half of a guess was right.
        if resolved is None:
            verify_secret(secret, "0" * 64)
            raise HTTPException(status_code=401, detail="Invalid API key")

        deployment_id, key_hash, capabilities = resolved
        if not verify_secret(secret, key_hash):
            raise HTTPException(status_code=401, detail="Invalid API key")

        if capability not in capabilities:
            # 403, not 401: the credential is valid and the caller should be
            # told what it lacks rather than sent to re-authenticate in a loop.
            #
            # **Logged**, which is a named half of CP-2c done-when 6 and was
            # missing until slice 1: this raise carried no log line, so a key
            # reaching for something it was not issued for was invisible. It
            # is the signal that a widening was forgotten (a capability set is
            # edited by hand under §8 gate 7 — there is no route) or that a
            # leaked key is being probed, and neither is inferable from a 403
            # count alone. **The prefix, never the secret**: the prefix is the
            # public half by construction — it is what
            # ``store.resolve_deployment_key`` looks up — and putting the
            # other half in a log is how a credential leaks into a log
            # aggregator. Warning rather than error: a refusal is the door
            # working, the same level ``payments.webhook_refused`` takes.
            _log.warning(
                "deployment_key.capability_refused",
                extra={"capability": capability, "key_prefix": prefix},
            )
            raise HTTPException(
                status_code=403,
                detail=f"deployment key lacks the {capability!r} capability",
            )

        return DeploymentCaller(
            deployment_id=deployment_id,
            key_prefix=prefix,
            capabilities=frozenset(capabilities),
            session_org=request.headers.get("x-cc-session-org"),
        )

    return _dependency


async def razorpay_webhook_event(request: Request) -> payments.WebhookEvent:
    """Authenticate a provider webhook **by its signature over the raw bytes**.

    ⚠️ **This is an AUTHENTICATING dependency, not a validator**, and saying so
    in :data:`AUTHENTICATING_DEPENDENCIES` is what keeps CP-2b clause 1's fence
    (``test_the_unauthenticated_route_set_is_exactly_health``) meaningful. The
    webhook is a door with no bearer token; expressed as anything else it would
    make the route look unauthenticated — correctly, because a route whose
    signature check is an ``if`` in the body is one refactor away from not
    having one.

    Three refusals, and the order is the acceptance criterion (§9.5):

    1. **No credentials configured → 503.** The seam refuses rather than
       accepting a body it cannot verify. Absence of credentials is how CP-9
       ships dark, and it is observable rather than a flag nobody reads.
    2. **Unsigned or mis-signed → 400**, logged, *nothing read* — the body is
       not parsed as anything but bytes until the signature over those bytes
       verifies. Never 200-and-ignore: a provider that receives 200 stops
       retrying, so "accept and drop" silently loses captured payments.
    3. **Verified but unusable → 400** (no event id, or a body that will not
       parse). An event with no id has no transport dedup key.

    Declared ``async`` so it can await the raw body. Starlette caches it, so
    the route below sees the same bytes without a second read.
    """
    try:
        provider = payments.provider()
    except payments.ProviderUnconfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None

    raw = await request.body()
    event = provider.verify_webhook(raw, request.headers)
    if event is None:
        # The prefix of nothing is logged: there is no credential here to name,
        # and echoing an unverified body would put an attacker's bytes in our
        # logs. The count is the signal a rate limiter would later be sized on.
        _log.warning("payments.webhook_refused")
        raise HTTPException(
            status_code=400,
            detail="webhook signature verification failed",
        )
    return event


Operator = Annotated[StaffIdentity, Depends(require_operator)]
Internal = Annotated[None, Depends(require_internal)]
KeyCaller = Annotated[Caller, Depends(organization_from_key)]
#: The ROUTER's door (H-152). Same `Caller`, two ways in: the organization key
#: a single-tenant box holds, or the per-box deployment key that works for
#: every tenant on a shared one.
#:
#: ⚠️ Deliberately SEPARATE from :data:`KeyCaller`. `/me`, the checkout and the
#: customer's own reads stay organization-key only — widening them would let a
#: box read any tenant it hosts, which is a different decision with a different
#: blast radius. This alias names exactly the doors that SERVE AI.
ServingCaller = Annotated[Caller, Depends(organization_from_key_or_deployment)]
#: CP-9's checkout door. Same credential as :data:`KeyCaller`, different
#: lifecycle gate — see :func:`organization_for_payment`.
PayingCaller = Annotated[Caller, Depends(organization_for_payment)]
#: The catalog's door — see :func:`customer_or_operator`. ``None`` means the
#: OPERATOR arm; a :class:`Caller` means a customer key passed ``can_pay``.
CatalogCaller = Annotated[Caller | None, Depends(customer_or_operator)]
SignedWebhook = Annotated[
    payments.WebhookEvent, Depends(razorpay_webhook_event)
]

#: Built once at module scope rather than inline in the ``Annotated`` alias, so
#: the callable has a stable identity that :data:`AUTHENTICATING_DEPENDENCIES`
#: — and therefore the clause-1 fence — can recognise.
_resolve_dependency = deployment_or_operator(RESOLVE_CAPABILITY)

#: The provision arm's dependency — WS-31 CP-2c slice 1. Built here for the
#: same stable-identity reason, and built from the SAME factory: the two doors
#: differ in the capability they demand and in nothing else, so a second
#: dispatcher would be a second answer to "which scheme is at the door".
_provision_dependency = deployment_or_operator(PROVISION_CAPABILITY)

#: The seat-admin arm's dependency — WS-31 §6 item (h). A THIRD closure from the
#: same factory, differing from the two above only in the capability it demands.
#: Built at module scope for the stable identity :data:`AUTHENTICATING_DEPENDENCIES`
#: recognises, and registered there so item (h)'s two write routes read as
#: authenticating — CP-2b clause 1's fence
#: (``test_the_unauthenticated_route_set_is_exactly_health``) covers them the day
#: they land.
_seat_admin_dependency = deployment_or_operator(SEAT_ADMIN_CAPABILITY)

#: The member-write arm's dependency — WS-31 CP-2f. A FOURTH closure from the same
#: factory, differing from the three above only in the capability it demands, and
#: registered in :data:`AUTHENTICATING_DEPENDENCIES` in the SAME change that
#: creates it so CP-2b clause 1's fence covers its route the day it lands.
_member_admin_dependency = deployment_or_operator(MEMBER_ADMIN_CAPABILITY)

#: The billing-read arm's dependency — H-152's billing half. A FIFTH closure
#: from the same factory, registered in :data:`AUTHENTICATING_DEPENDENCIES` in
#: the change that creates it. Its routes refuse the operator arm themselves
#: (``main._billing_member_context``): the operator reads a customer's billing
#: through its own cross-org doors, and these doors exist for the member.
_billing_read_dependency = deployment_or_operator(BILLING_READ_CAPABILITY)

#: The checkout arm's dependency — H-152's checkout half. A SIXTH closure from
#: the same factory, registered below in the change that creates it. Its routes
#: refuse the operator arm, as the billing reads do.
_billing_purchase_dependency = deployment_or_operator(BILLING_PURCHASE_CAPABILITY)

#: The vendor-health read of a box that serves AI (AO-2, ``customer_console.md``
#: §6A.17b). A SEVENTH closure from the same factory, and NOT a new capability.
#: A box that holds ``serve`` sends its chat through the Router, so whether the
#: Router's vendors can serve is a fact about the service it already uses. The
#: chat doors take ``serve`` through ``organization_from_key_or_deployment``,
#: which also admits an org key. This read is for a box only, so it takes the
#: plain two-arm closure, and its route refuses the operator arm.
_serve_read_dependency = deployment_or_operator(SERVE_CAPABILITY)

#: The sandbox meter's key check (SBX-7a). An EIGHTH closure from the same
#: factory, registered in :data:`AUTHENTICATING_DEPENDENCIES` in the change
#: that creates it. :func:`sandbox_meter_caller` refuses its operator arm.
_sandbox_meter_dependency = deployment_or_operator(SANDBOX_METER_CAPABILITY)

#: The join-by-domain door's key check (SGN-4b). A TENTH closure from the same
#: factory, registered in :data:`AUTHENTICATING_DEPENDENCIES` in the change that
#: creates it. :func:`domain_join_caller` refuses its operator arm.
_domain_join_dependency = deployment_or_operator(DOMAIN_JOIN_CAPABILITY)


def domain_join_caller(
    deployment: Annotated[DeploymentCaller | None, Depends(_domain_join_dependency)],
) -> DeploymentCaller:
    """The box that calls the join by domain. **403** for each operator.

    A dependency, so an operator is refused before the body is judged, as the
    scope class ``global`` asks (OPC-ID-9b).
    """
    if deployment is None:
        raise HTTPException(
            status_code=403,
            detail="this door serves the key of a box; an operator does not join for a person",
        )
    return deployment


def resolve_check_caller(
    deployment: Annotated[DeploymentCaller | None, Depends(_resolve_dependency)],
) -> DeploymentCaller:
    """The box that asks if it lists a person (SGN-4d-1). **403** for each operator.

    It has the capability of the resolve, because a box that may resolve a person
    learns the same fact there. A dependency, for the reason of
    :func:`domain_join_caller`.
    """
    if deployment is None:
        raise HTTPException(status_code=403, detail="this door serves the key of a box")
    return deployment


#: The redeem of an operator ticket (OPC-ID-6). Its route refuses the operator arm.
_door_redeem_dependency = deployment_or_operator(DOOR_REDEEM_CAPABILITY)

#: The refusal for an operator token at the sandbox meter. Written once.
_SANDBOX_OPERATOR_REFUSAL = (
    "this door serves the sandbox meter key of a box on behalf of a member; "
    "the operator does not meter a sandbox step"
)


@dataclass(frozen=True)
class SandboxAdmitCaller:
    """The admit's caller: the derived :class:`Caller` and the key's box.

    The admit writes the box on the step row, so only a key of the same box
    can record the step (SBX-7a).
    """

    caller: Caller
    deployment_id: str


def sandbox_meter_caller(
    deployment: Annotated[
        DeploymentCaller | None, Depends(_sandbox_meter_dependency)
    ],
    x_cc_member: Annotated[str | None, Header()] = None,
    x_cc_member_proven: Annotated[str | None, Header()] = None,
    x_cc_session_org: Annotated[str | None, Header()] = None,
) -> SandboxAdmitCaller:
    """The organization a sandbox step bills, derived and never claimed (SBX-7a).

    The key check is :func:`deployment_or_operator` with ``sandbox_meter``. So a
    key without it is 403, and an org key or the Internal token is 401. The
    operator arm is 403: staff do not run sandbox steps.

    The member and the proof of the member are the same two headers the Router
    door reads (``X-CC-Member``, ``X-CC-Member-Proven``). The organization is
    then :func:`_caller_for_member`'s answer, the same derivation the Router
    uses. The body can never name an organization (R11).
    """
    if deployment is None:
        raise HTTPException(status_code=403, detail=_SANDBOX_OPERATOR_REFUSAL)
    return SandboxAdmitCaller(
        caller=_caller_for_member(
            deployment_id=deployment.deployment_id,
            prefix=deployment.key_prefix,
            x_cc_member=x_cc_member,
            x_cc_member_proven=x_cc_member_proven,
            x_cc_session_org=x_cc_session_org,
        ),
        deployment_id=deployment.deployment_id,
    )

@dataclass(frozen=True)
class SandboxRecordCaller:
    """Who calls the sandbox record door: a ``sandbox_meter`` key and a member.

    🔴 **It carries NO organization, on purpose** (SBX-7a). The record bills
    the org of the step row that the admit wrote (``store.sandbox_step``),
    and only when this box and this member are the admit's. So a suspend or
    a lost app seat between the admit and the record cannot make the step
    free, and a key of another box cannot bill it. The body never names an
    org either (R11).
    """

    deployment_id: str
    key_prefix: str
    member: str


def sandbox_record_caller(
    deployment: Annotated[
        DeploymentCaller | None, Depends(_sandbox_meter_dependency)
    ],
    x_cc_member: Annotated[str | None, Header()] = None,
    x_cc_member_proven: Annotated[str | None, Header()] = None,
) -> SandboxRecordCaller:
    """The record door's credential check (SBX-7a). No org, no lifecycle gate.

    The key check is the admit's: a key without ``sandbox_meter`` is 403, an
    org key or the Internal token is 401, and the operator arm is 403. The
    member must be proven, as on the admit, because it reaches the usage row.
    """
    if deployment is None:
        raise HTTPException(status_code=403, detail=_SANDBOX_OPERATOR_REFUSAL)
    return SandboxRecordCaller(
        deployment_id=deployment.deployment_id,
        key_prefix=deployment.key_prefix,
        member=_proven_member(
            x_cc_member, x_cc_member_proven, prefix=deployment.key_prefix
        ),
    )


def router_reader(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
) -> None:
    """The door of a box that reads the Router's tier windows (task 5883).

    A box reads the windows with the credential that it already presents to
    the Router (``acb_auth.console_resolve.router_credential``). That is an
    org key (``cc_live_``) or a deployment key that holds ``serve``. So this
    door takes both, and the token's shape decides the arm, as
    :func:`organization_from_key_or_deployment` decides it.

    🔴 **No member, on purpose.** The answer is a fact about the GLOBAL
    ``tier_binding`` chains and ``model_profile``, and it names no
    organization. The Router door needs a proven member to choose the org
    that pays. This door bills nobody, so it needs none. A refresh thread on
    the box has no member to send.

    * A deployment-shaped token goes to :data:`_serve_read_dependency`. A key
      without ``serve`` gets 403, and a bad key gets 401.
    * Any other token goes to :func:`_caller_from_key` with ``can_use_ai``.
      An operator token or no token gets 401, so the operator arm is closed.

    It returns nothing: the route reads no caller field.
    """
    token = ""
    if authorization and authorization.startswith("Bearer "):
        token = authorization.removeprefix("Bearer ").strip()
    parsed = split_key(token) if token else None
    if parsed is not None and is_deployment_key(parsed[0]):
        _serve_read_dependency(request, authorization)
        return None
    _caller_from_key(authorization, permits=lambda caps: caps.can_use_ai)
    return None


#: The tier window read (task 5883). An org key or a ``serve`` deployment key,
#: and no member. The route binds it to ``_``.
RouterReader = Annotated[None, Depends(router_reader)]


#: ``None`` means *the operator arm*; a :class:`DeploymentCaller` means the
#: deployment arm. The route reads the credential's identity, never the header.
ResolveCaller = Annotated[DeploymentCaller | None, Depends(_resolve_dependency)]

#: The same two-arm shape for ``POST /orgs/provision``. ``None`` is the
#: operator, who must then NAME a deployment because that credential has none;
#: a :class:`DeploymentCaller` **is** the deployment, and naming one in the
#: body is refused rather than ignored (R11).
ProvisionCaller = Annotated[
    DeploymentCaller | None, Depends(_provision_dependency)
]

#: The box that redeems an operator ticket (OPC-ID-6). ``None`` is an operator,
#: and the route refuses it.
DoorRedeemCaller = Annotated[
    DeploymentCaller | None, Depends(_door_redeem_dependency)
]

#: The same two-arm shape for item (h)'s seat WRITE. ``None`` is the operator,
#: who NAMES the org (a cross-org staff act, as at ``POST /billing/seats``); a
#: :class:`DeploymentCaller` **is** the deployment, from which the org and the
#: acting member are DERIVED via ``store.deployment_visible_orgs`` — naming an
#: org in the body is refused rather than ignored (R11).
SeatAdminCaller = Annotated[
    DeploymentCaller | None, Depends(_seat_admin_dependency)
]

#: The same two-arm shape for CP-2f's member WRITE. ``None`` is the operator, who
#: NAMES the org; a :class:`DeploymentCaller` **is** the deployment, from which the
#: org and the acting member are DERIVED via ``store.deployment_visible_orgs`` —
#: naming an org in the body is refused rather than ignored (R11).
MemberAdminCaller = Annotated[
    DeploymentCaller | None, Depends(_member_admin_dependency)
]

#: The billing READS under the deployment key (H-152). ``None`` is the operator
#: arm, which these routes refuse; a :class:`DeploymentCaller` is the box, and
#: the org is DERIVED from placement ∩ the acting member's membership (R11).
BillingReadCaller = Annotated[
    DeploymentCaller | None, Depends(_billing_read_dependency)
]

#: The checkout under the deployment key (H-152). The same two-arm shape; the
#: routes refuse ``None`` and derive the org from the acting member.
BillingPurchaseCaller = Annotated[
    DeploymentCaller | None, Depends(_billing_purchase_dependency)
]

#: The vendor-health read of a box (AO-2). The same two-arm shape. The route
#: refuses ``None``: the operator reads ``GET /providers/health`` instead.
ServeReadCaller = Annotated[
    DeploymentCaller | None, Depends(_serve_read_dependency)
]

#: The join by domain (SGN-4b). Never ``None``: the dependency refuses the
#: operator arm itself, because an operator does not join for a person.
DomainJoinCaller = Annotated[DeploymentCaller, Depends(domain_join_caller)]

#: The read of the resolve (SGN-4d-1). Never ``None``, as above.
ResolveCheckCaller = Annotated[DeploymentCaller, Depends(resolve_check_caller)]

#: The sandbox admit door (SBX-7a). A :class:`Caller` whose organization comes
#: from the ``sandbox_meter`` key and the proven member, and the key's box.
#: Never ``None``: the dependency refuses the operator arm itself.
SandboxMeterCaller = Annotated[SandboxAdmitCaller, Depends(sandbox_meter_caller)]

#: The sandbox record door (SBX-7a). The key and the proven member, and no
#: org: the record reads the org from the hold.
SandboxRecordDoor = Annotated[SandboxRecordCaller, Depends(sandbox_record_caller)]

#: Every dependency in this module that authenticates somebody.
#:
#: This exists so CP-2b clause 1's fence
#: (``test_the_unauthenticated_route_set_is_exactly_health``) can DERIVE which
#: routes authenticate nothing instead of comparing one hand-list against
#: another. A fifth scheme added here is covered on the day it lands; one that
#: forgets to register itself makes every route it guards look unauthenticated,
#: which fails loudly rather than passing quietly.
#: ⚠️ **Each capability's dependency is a SEPARATE closure and each must be
#: listed.** ``deployment_or_operator`` returns a new function per call, so
#: ``_provision_dependency`` is not ``_resolve_dependency`` and registering one
#: does not cover the other — a door built from this factory and left out here
#: makes its route read as authenticating nobody, which the clause-1 fence
#: reports as `/orgs/provision` having joined `/health` in the open set.
AUTHENTICATING_DEPENDENCIES: frozenset = frozenset({
    require_operator,
    require_internal,
    organization_from_key,
    organization_from_key_or_deployment,
    organization_for_payment,
    customer_or_operator,
    razorpay_webhook_event,
    _resolve_dependency,
    _provision_dependency,
    _seat_admin_dependency,
    _member_admin_dependency,
    _billing_read_dependency,
    _billing_purchase_dependency,
    _domain_join_dependency,
    _serve_read_dependency,
    _sandbox_meter_dependency,
    _door_redeem_dependency,
    router_reader,
})

#: The dependencies a CUSTOMER's own ``cc_live_`` key opens — all three.
#:
#: Derived from here by CP-9's transitive fence
#: (``test_no_org_key_route_writes_an_entitlement_or_ledger_row``) rather than
#: hand-listed in the test, for the reason every list in this tree gets derived:
#: a third org-key door added later is covered on the day it lands, and one
#: that forgets to register itself makes the routes it guards look unreachable
#: by a customer — which fails loudly at the fence rather than passing quietly
#: while the widest credential in the product reaches a grant writer.
ORGANIZATION_KEY_DEPENDENCIES: frozenset = frozenset({
    organization_from_key,
    # ⚠️ **The Router's dual-arm door belongs here, not only above** (H-152).
    # Its deployment arm is new, but its ORGANIZATION arm is unchanged — a
    # customer's `cc_live_` key still opens it. Registering it only as
    # authenticating would make every route it guards look unreachable by a
    # customer, and CP-9's transitive fence would stop watching the widest
    # credential in the product on exactly the doors that spend money.
    organization_from_key_or_deployment,
    organization_for_payment,
    # A customer key still opens the catalog — the operator arm is ADDITIONAL,
    # not a replacement — so the transitive fence must keep covering it.
    customer_or_operator,
    # Task 5883: a customer's `cc_live_` key reads the tier windows too. The
    # route writes nothing, and the transitive fence keeps watching it.
    router_reader,
})
