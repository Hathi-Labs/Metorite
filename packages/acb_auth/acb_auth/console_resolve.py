"""CP-2b — asking the Customer Console whether a sign-in may proceed.

Spec: ``project-docs/specs/customer_console.md`` §6 CP-2b (clauses 6, 7, 8, 9's
deployment half, 11, 12's cache half) · §6(c) failure semantics · §6(e) this
module's home · §6(j) the four outcomes · §6(k) the join key · §5.2 · D32.4 ·
``user_management_contract.md`` R11.

**This is what makes the seat cap real.** A person cannot become a user of an
organization without the Customer Console allocating them a seat, because the
box asks before admitting them.

## Why here

Identity resolution is ``acb_auth``'s job: the seam that already owns *"somebody
is knocking at the front door"* is this package, and putting the decision in a
gateway-service module would place an identity decision outside the identity
seam. This module owns the HTTP call, the read-through cache, the
``invalidate()`` escape hatch and the projection read/write.

## The ONE SEAT-ALLOCATING caller, and why it is not ``resolve_access``

:func:`resolve_for_signin` — the function that allocates a Core seat — is called
from ``apps/services/gateway/gateway/routes/signin.py`` and **nothing else**. The
proposed default was to wire it behind ``access.resolve_access``; that was
refused, and the code is why — ``resolve_access`` has six production call sites
and one of them (``routes/rooms.py``) fans it over every participant of a room.
A seat-allocating cross-service call there would fire one Console request **and
one seat allocation** per participant per room load, which is precisely the
farmable cap clause 11 exists to prevent. ``resolve_access``,
``_with_resolved_access`` and ``_ACCESS_SQL`` are untouched by this module.

The MODULE has four importers, each reaching a different, non-seat-allocating
function, and each a **session-email-only** route: ``routes/signin.py``
(:func:`resolve_for_signin`), ``routes/signup.py``
(:func:`provision_org_on_console`), ``routes/seats.py`` (the two seat-admin
writes) and — since CP-2f, 2026-08-24 — ``routes/admin/members.py``
(:func:`invite_member_on_console`). A FIFTH is the drift. Fence:
``tests/unit/test_console_dependency_boundary.py``, whose allow-list is the
statement of that rule.

## Two caches, two axes, and this one is NOT ``access._cache``

``access._cache`` caches *what this person may do inside a tenant*; this one
caches *which tenant, and what the registry last said about it* — the two axes
D12 already separates. One dict for both would be the second scoping doctrine
root ``AGENTS.md`` §11 forbids, and a second value type inside ``access._cache``
would break ``_cache_get``. What is shared is the **idiom and the escape
hatch**: a module-level dict keyed on ``lower(email)`` with a monotonic
deadline and a public :func:`invalidate`, in the shape of ``access.py:73-98``.

⚠️ **The authoritative store is the projection ROW, not this dict.** A 24-hour
ceiling is unenforceable in a per-process dictionary that a restart wipes, so
the dict is a read-through in FRONT of migration 159's tables and every bound
below is evaluated against ``org_membership.resolved_at``. Consequences to hold
in mind: two workers may each hold a copy for up to a minute, so
:func:`invalidate` is per-process and the authoritative revocation is the row;
and a restart clears the dict but does **not** re-consult the Console for
everyone at once, because the rows still carry the answer.

## Fail closed, degrade bounded — and the bound is a PAIR

* Console **reachable** → a cached answer is re-consulted past
  ``CUSTOMER_CONSOLE_RESOLVE_TTL_SECONDS``.
* **"Unreachable" is a behaviour, not a socket.** A 5xx, a ``401`` (this box's
  own credential is wrong — never a fact about the person), a ``408`` or a
  ``429`` all mean *no answer was produced*, so they take the path below rather
  than the refusal path. Reading them as refusals showed every user of every
  tenant *"your account isn't authorized"* during one nginx hiccup, while the
  same outage over a closed port degraded gracefully (finding P1-1).
* Console **unreachable** → a cached person proceeds up to
  ``CUSTOMER_CONSOLE_RESOLVE_MAX_STALENESS_SECONDS`` and is refused past it. A
  cache with no ceiling is not a cache, it is a second identity system that
  never expires — and the day it matters is the day an account is suspended for
  non-payment.
* No cached answer and no Console → **refuse**, with the service-unavailable
  copy, never "access denied": the person has done nothing wrong, and a
  wrong-looking denial generates a support ticket and a password reset that fix
  nothing (D33.1).
* A cached ``sign_in: false`` outranks the TTL and refuses **immediately**,
  Console reachable or not — but it stops at ``MAX_STALENESS`` like every other
  record. Unbounded it was an **unrecoverable lockout of every member of the
  organization** (finding P1-2): the 403 writes a person fact onto an ORG row,
  the read serves it to everyone with a resolution, and the only thing that
  could clear it was a 200 the short-circuit itself prevented. Past the ceiling
  the record is re-consulted; nothing is relaxed by that, because an
  unreachable Console then refuses on the uncached path anyway. Staleness may
  only ever make the cache MORE restrictive.
* Freshness is measured with :func:`_within`, so a record stamped in the
  **future** (two clocks: the database's ``now()`` vs this process's) is stale,
  never maximally fresh (finding P2).

## It branches on the OUTCOME, never on a lifecycle string

``capabilities_of`` lives in the Console package and this package must not
import it, so the capability decision is made Console-side and only its result
crosses the wire. The four outcomes (§6(j)) are the whole branch surface:

===  =========================  ==========================  ==================
 #   Resolve outcome            Sign-in                     What is cached
===  =========================  ==========================  ==================
 i   200, exactly ONE org       admit                       the whole record
 ii  403                        refuse (AccessDenied)       ``{sign_in: false}``
iii  200, MORE THAN one org     refuse (chooser required)   nothing
 iv  200, ZERO orgs             refuse (AccessDenied)       nothing + forget
===  =========================  ==========================  ==================

A fifth outcome has to be named here, in :func:`resolve_for_signin`, and in
``test_the_four_resolve_outcomes_are_each_handled``. There is one today that
the ticket did not name — the Console's ``409`` at the seat cap — and it is
handled explicitly in :func:`resolve_for_signin` with its reasoning at the
branch. It gives ``seat-waiting`` for a caller that asks for it (SGN-7), and
``AccessDenied`` for each other caller. Nothing is cached either way. ``registry_status`` is stored, and its ONLY use anywhere is the word a
person is shown; a box that read it and decided would be a second copy of the
state machine spelled as an ``if``.

## Ships dark — this half of it

With ``CUSTOMER_CONSOLE_URL`` or ``CUSTOMER_CONSOLE_DEPLOYMENT_KEY`` unset,
:func:`resolve_for_signin` admits without a call, a query or a write.

⚠️ That is a statement about **this module**, not about sign-in end to end, and
the difference was finding F1 (2026-08-18). The browser tier decides
separately whether to ask at all: the BFF's ``signIn`` callback
(``workbench/control_plane/src/auth.ts``) gates on its own Next-side flag,
``CUSTOMER_CONSOLE_RESOLVE_ENABLED``, default unset = OFF. So "half-configured
here" no longer means "the product still behaves as it did before CP-2b" by
implication — it means this function admits, while whether the hop is attempted
at all is the flag's answer. Wiring a live deployment, and flipping that flag on
one, are both 🔴 OWNER-GATE (§8 gate 7); declaring the settings is not.

⚠️ **The fail-open branch below stops at this module's edge: the ROUTE refuses.**
*(Repair of finding F5, 2026-08-18 — a P0 one hop down from F1.)* The two
switches live in different containers with different env files, so "Next flag on,
gateway env empty" is an ordinary provisioning slip rather than an exotic one —
and passing this function's ``admit=True, source="unwired"`` through would admit
every sign-in with no seat allocated and no log line. ``routes/signin.py``
therefore checks :func:`is_wired` **itself** and answers ``ConsoleUnavailable``
before calling this at all: reaching that route means somebody declared the box
wired. This branch stays as it is for the module's own contract (and for a
caller that is not the route); it is not the product's ship-dark guarantee, and
reading it as one is what F5 was. Fence:
``tests/unit/test_signin_resolve_route.py``.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, Literal

from acb_common import get_logger, get_settings

# The one shared pool (BO-10). The same private name and the same acquisition
# idiom `access.py` uses, so H2's conversion stays mechanical.
#
# ⚠️ Deliberately NOT `tenant_session()`. At sign-in there is no tenant bound —
# the tenant is the ANSWER — so a tenant-bound session would raise
# `TenantUnbound` on the one path that has to work before anybody is inside a
# tenant. The three tables read here (`organization`, `org_membership`,
# `user_identity`) are cross-tenant BY DESIGN and are already exempt from the
# RLS generator for exactly that reason: a policy that hid the tenant list from
# the connection resolving which tenant this is would make the box unable to
# answer its own first question.
from acb_common.db import get_session_factory as _get_session_factory

from acb_auth.org_aliases import console_org_aliases, console_slug_for_org

_log = get_logger("acb_auth.console_resolve")

__all__ = [
    "ACCESS_DENIED",
    "BILLING_READ_DOORS",
    "CAPABILITY_REFUSAL_PREFIX",
    "CONSOLE_UNAVAILABLE",
    "RUN_CEILING_HEADER",
    "RUN_SPEND_DOOR",
    "SANDBOX_ADMIT_DOOR",
    "SANDBOX_RECORD_DOOR",
    "SEAT_WAITING",
    "TICKET_REDEEM_DOOR",
    "TIER_WINDOWS_DOOR",
    "TRANSCRIBE_TIER",
    "WORKSPACE_CHOOSER_REQUIRED",
    "ConsoleBillingUnavailable",
    "ConsoleMemberWriteUnavailable",
    "ConsoleProviderHealthUnavailable",
    "ConsoleProvisionRefused",
    "ConsoleProvisionSlugTaken",
    "ConsoleProvisionUnavailable",
    "ConsoleRouterUnavailable",
    "ConsoleSandboxUnavailable",
    "ConsoleSeatWriteUnavailable",
    "ConsoleTicketUnavailable",
    "ConsoleUsageNoAnswer",
    "ConsoleUsageRefused",
    "ConsoleUsageUnavailable",
    "DomainJoinResult",
    "ReconcileSummary",
    "ResolveDecision",
    "ask_credits_on_console",
    "assign_seat_on_console",
    "billing_read_on_console",
    "chat_completion_on_console",
    "create_order_on_console",
    "decide_on_console",
    "embeddings_on_console",
    "forget_usage_on_console",
    "images_on_console",
    "invalidate",
    "invite_member_on_console",
    "is_wired",
    "join_by_domain_on_console",
    "provider_health_on_console",
    "provision_org_on_console",
    "push_usage_days_on_console",
    "read_order_on_console",
    "reconcile",
    "redeem_code_on_console",
    "redeem_ticket_on_console",
    "release_seat_on_console",
    "remove_member_on_console",
    "rename_org_on_console",
    "resolve_for_signin",
    "router_is_wired",
    "router_tier_windows_on_console",
    "run_spend_on_console",
    "sandbox_admit_on_console",
    "sandbox_meter_credential",
    "sandbox_record_on_console",
    "seat_overview_on_console",
    "serving_stops_on_console",
    "transcribe_on_console",
]

#: Auth.js v5's vocabulary is FIXED — returning `false` from the `signIn`
#: callback produces `AccessDenied` and nothing else, whose shipped copy
#: ("Your account isn't authorized for this workspace") is the phrasing D33.1
#: forbids for two of the refusals below. Two distinguishable reasons therefore
#: need two codes Auth.js does not define, carried by the callback returning a
#: redirect string. Copy lives in one place, `signin/errorCopy.ts`.
CONSOLE_UNAVAILABLE = "ConsoleUnavailable"
WORKSPACE_CHOOSER_REQUIRED = "WorkspaceChooserRequired"
#: The genuine not-authorized case, where the shipped copy is simply TRUE.
ACCESS_DENIED = "AccessDenied"
#: No seat is free for this person (SGN-7, ``signin_and_joining.md`` §3.2). It
#: means the 409 ``seat_cap_exceeded`` of the Console and nothing else. Only the
#: landing asks for it, for an org in ``SEAT_WAITING_ORGS``.
SEAT_WAITING = "seat-waiting"

#: How long a resolved record may be answered from THIS PROCESS's dict before
#: the projection row is re-read. Deliberately the same 60s
#: `access.CACHE_TTL_SECONDS` uses — one idiom — but its own constant, because
#: the two cache different things on different axes and a shared number would
#: couple a permission-revocation latency to a registry-freshness one.
_PROCESS_CACHE_TTL_SECONDS = 60.0

#: A sign-in must never hang on a third party. Short enough that an unreachable
#: Console degrades to the cached path (or to an honest refusal) inside a
#: person's patience, long enough to survive a cold connection.
_HTTP_TIMEOUT_SECONDS = 5.0

_cache: dict[str, tuple[float, _Record]] = {}


class _Unreachable(Exception):
    """The Customer Console did not give us an answer we could read."""


class ConsoleProvisionUnavailable(Exception):
    """The Customer Console could not mirror a signup provision.

    Transient by construction — the box is not wired, the network failed, or
    the Console answered anything other than a readable 200 (a 5xx, a 401 on
    this box's own key, a 408/429, or a 4xx we should not treat as a verdict).
    A FRESH tenant-born slug cannot be *permanently* refused by the Console:
    slice 1's create-only guard (``store.org_owned_by_other``) rejects only an
    org already owned by a DIFFERENT identity, and this slug's owner is the same
    session email the tenant plane just made owner — so any non-200 here is an
    outage, never a real "slug taken". CP-2c's signup route maps this to
    ``ConsoleUnavailable`` and a resubmit converges, because both planes are
    idempotent on the slug.

    ⚠️ **Narrowed 2026-09-15**: a 400 or 422 is now
    :class:`ConsoleProvisionRefused` instead, because it is not an outage. See
    that class.
    """


class ConsoleProvisionRefused(Exception):
    """The Customer Console REFUSED a provision on its shape. Permanent.

    Split out of :class:`ConsoleProvisionUnavailable` on 2026-09-15, because
    that class's "any non-200 is transient" reasoning stopped being true the day
    ``ProvisionRequest`` grew a slug validator.

    A tenant organization whose slug that validator refuses — a legacy row, or
    one written before the rule existed — answers **422 on every pass, for
    ever**. Treated as transient it was logged as an outage to retry and retried
    a minute later, indefinitely, with nothing surfacing the real cause.

    Nothing retries its way out of a malformed body. The reconciler counts this
    as a refusal and reports it at ERROR, so somebody can fix the row.
    """


class ConsoleProvisionSlugTaken(ConsoleProvisionRefused):
    """The Console answered a bare 409, "slug unavailable". Permanent.

    Task 6336 (Fault 2). The deployment-key arm answers it when the slug is
    placed on another box, or has an owner who is not this request's owner.

    ⚠️ Since SGN-8 the same 409 also means that THIS customer left (its Console
    state is ``cancelled`` or ``deleted``), or that no seat is free for the
    owner. The wire does not say which one, on purpose: a split answer tells a
    stranger about another org. So this type is never a reason to rename or
    remove a tenant org that exists. A cancelled customer still has its export
    window there.

    The class docstring of :class:`ConsoleProvisionUnavailable`
    said a fresh slug cannot meet that. It can: a tenant slug is unique only on
    its own box, and a Console org of another tenant can hold the same slug. The
    signup route answers ``SlugTaken`` and removes the tenant org it made, so no
    tenant org shares a slug with the Console org of another tenant. A subclass
    of :class:`ConsoleProvisionRefused`, so the reconciler counts it as refused.
    """


@dataclass(frozen=True)
class _Record:
    """What the projection last recorded about one person's organization."""

    slug: str
    #: The capability object EXACTLY as the wire carried it. A missing key
    #: means NOT OBSERVED, never False.
    capabilities: dict[str, bool]
    #: Refusal copy only. Never an input to a branch.
    registry_status: str | None
    resolved_at: datetime
    #: The TENANT org id of the row. ``slug`` is the tenant slug here, which is
    #: not always the Console slug (``acb_auth.org_aliases``).
    org_id: str | None = None


@dataclass(frozen=True)
class ResolveDecision:
    """The answer the sign-in path acts on.

    ``code`` is ``None`` exactly when ``admit`` is True. ``source`` says which
    of the four paths produced it and exists for operators reading logs, never
    for a caller to branch on.

    ``signup_eligible`` is the ONE load-bearing signal a caller MAY branch on
    (WS-31 CP-2c). It is ``True`` for exactly one outcome — a 200 with **zero**
    organizations, the genuinely org-less person — and ``False`` for every
    other, admissions and refusals alike. It exists so the self-serve-signup
    "limbo" branch can funnel only the zero-org case: a SUSPENDED / non-paying
    org (``console-refused``, ``cache-dead``) and a seat-capped one
    (``console-error``) all carry ``AccessDenied`` too, and re-keying the funnel
    on the code would readmit a non-paying customer into an org-less session,
    regaining access the registry suspension is meant to deny. ``source`` stays
    log-only and MUST NOT be branched on; this is the field that is.
    """

    admit: bool
    code: str | None = None
    slug: str | None = None
    capabilities: dict[str, bool] = field(default_factory=dict)
    registry_status: str | None = None
    source: str = ""
    #: True for the zero-org outcome ALONE (outcome iv, ``console-empty``); set
    #: directly on that return, never inferred from ``source``. Default False,
    #: so an undefined value fails closed — no funnel.
    signup_eligible: bool = False


# ── Wiring ──────────────────────────────────────────────────────────────────

def is_wired() -> bool:
    """Whether this deployment has been told how to reach the Console.

    BOTH the address and the key, because either alone is a misconfiguration
    rather than a partial capability — and a box that guessed a host would be
    the fail-open posture CP-0 existed to remove.
    """
    settings = get_settings()
    return bool(
        settings.customer_console_url.strip()
        and settings.customer_console_deployment_key.strip()
    )


# ── Cache (the idiom, not the dict, is shared with access.py) ───────────────

def invalidate(email: str | None = None) -> None:
    """Drop this process's cached resolution for one person, or for everyone.

    The named escape hatch of §6(c), in the shape ``access.invalidate`` already
    has. ⚠️ **Per process, and therefore not a revocation.** The authoritative
    record is the projection row; this only stops one worker answering from a
    minute-old copy. Moving an organization off this deployment revokes when
    the next resolve answer stops listing it (which needs the Console
    reachable) or when an operator runs the placement-move runbook against the
    losing box. Absent both, the bound is ``MAX_STALENESS``.
    """
    if email:
        _cache.pop(email.lower().strip(), None)
    else:
        _cache.clear()


def _cache_get(key: str) -> _Record | None:
    hit = _cache.get(key)
    if hit is None:
        return None
    expires_at, record = hit
    if expires_at < time.monotonic():
        _cache.pop(key, None)
        return None
    return record


def _cache_put(key: str, record: _Record) -> None:
    _cache[key] = (time.monotonic() + _PROCESS_CACHE_TTL_SECONDS, record)


def _age_seconds(record: _Record) -> float:
    """How stale the record is, in seconds. **May be NEGATIVE.**

    ⚠️ It used to be floored at zero, with a comment claiming the floor was the
    fail-CLOSED choice. It was the fail-OPEN one, and the comment described the
    bug as the fix (review finding P2, 2026-08-18): floored to ``0.0``, a
    record stamped in the FUTURE read as *maximally fresh* and was served from
    the cache without anybody being asked — precisely the direction a freshness
    bound must never be wrong in. Callers use :func:`_within`, which reads a
    negative age as **stale**.

    ⚠️ Two clocks, honestly: ``resolved_at`` is the DATABASE's ``now()`` and
    the comparison is against this app process's, so a skew between them is a
    real state rather than a hypothetical one — which is why the sign matters
    at all.
    """
    stamped = record.resolved_at
    if stamped.tzinfo is None:
        stamped = stamped.replace(tzinfo=UTC)
    return (datetime.now(UTC) - stamped).total_seconds()


#: How far into the future a ``resolved_at`` may sit and still be read as
#: "now" rather than as a broken clock.
#:
#: ⚠️ **A tolerance is required because two clocks exist**, not because of any
#: one measured offset. ``resolved_at`` is stamped by the DATABASE's ``now()``
#: while the freshness comparison uses the APP process's ``datetime.now(UTC)``
#: — different machines in the ordinary deployment (app container vs database
#: container), so some skew in either direction is a standing condition, and
#: observed magnitudes vary run to run (samples on the local scratch container
#: ranged from ~0.01s to ~0.4s across sessions — do not treat either figure as
#: a property of the system). With a hard ``0.0`` floor a DB clock running
#: ahead makes freshly-written records read "born in the future" = stale,
#: silently disabling the read-through cache for as long as the skew holds.
#:
#: 60 seconds is 1/15th of the default TTL and 1/1440th of the ceiling, so what
#: a skew can buy is negligible against both; a stamp further out than this is
#: not jitter, it is a clock that stepped, and such a record is treated as
#: STALE (re-consult; refuse if the Console cannot be reached).
_CLOCK_SKEW_TOLERANCE_SECONDS = 60.0


def _within(record: _Record, bound_seconds: float) -> bool:
    """Whether *record* is inside *bound_seconds* of now, failing closed on skew.

    An age below ``-_CLOCK_SKEW_TOLERANCE_SECONDS`` (``resolved_at`` materially
    in the FUTURE) is **outside every bound** — the same treatment as
    past-ceiling: re-consult, and if the Console cannot be reached, refuse
    rather than admit on a record no clock in the system agrees about. Fence:
    ``test_a_record_stamped_in_the_future_is_not_treated_as_fresh``.

    ⚠️ The residual, stated rather than implied: a clock that steps BACKWARDS
    shifts every age down together, so it lengthens every bound by however far
    it stepped. Nothing in a process without a trusted monotonic anchor to the
    row's clock can fix that; what this stops is the unbounded version, where
    any future stamp whatsoever read as maximally fresh.
    """
    return -_CLOCK_SKEW_TOLERANCE_SECONDS <= _age_seconds(record) <= bound_seconds


# ── The HTTP hop ────────────────────────────────────────────────────────────

def _new_http_client(timeout: float = _HTTP_TIMEOUT_SECONDS) -> Any:
    """The one place an HTTP client for the Console is built.

    A function rather than an inline constructor so the timeout is configured
    once — and so a test can drive the four outcomes through a real
    ``httpx.MockTransport`` instead of stubbing out the request-building code
    that is half of what there is to get wrong here.

    ⚠️ The timeout is a PARAMETER as of CP-11 slice 2, and the default is
    unchanged. The Router hop needs a far longer one than a sign-in resolve
    does (see ``_ROUTER_TIMEOUT_SECONDS``), and the alternative was a second
    client factory — which is the thing this module's own note forbids.
    """
    import httpx

    return httpx.AsyncClient(timeout=timeout)


async def _post_resolve(
    email: str, display_name: str, *, tenant_org_id: str | None = None
) -> tuple[int, dict[str, Any]]:
    """Present the deployment key and ask about one address.

    ⚠️ The body carries the EMAIL and nothing about which company it belongs
    to. The org is the ANSWER, not the assertion — R11 at its strongest
    available reading, *"the caller makes no tenant claim at all"* — and the
    Console refuses a deployment key that names an ``org_slug`` with 400 rather
    than ignoring it. With *tenant_org_id*, the org of the person row, the
    header ``X-CC-Session-Org`` names it. It chooses nothing (task 7079).
    """
    settings = get_settings()
    base = settings.customer_console_url.strip().rstrip("/")
    key = settings.customer_console_deployment_key.strip()

    payload: dict[str, Any] = {"email": email}
    if display_name:
        payload["display_name"] = display_name

    named = await _person_org_headers(tenant_org_id)
    try:
        client = _new_http_client()
        async with client:
            response = await client.post(
                f"{base}/registry/resolve",
                headers={"Authorization": f"Bearer {key}", **named},
                json=payload,
            )
    except Exception as exc:
        raise _Unreachable(str(exc)[:200]) from exc

    # ── A status that proves we got no ANSWER is an outage, not a verdict ────
    #
    # Repair of review finding P1-1 (2026-08-18). Everything that was not
    # 200/403 used to end at `AccessDenied`, so a Console 502 behind nginx —
    # or a rotated `cc_depl_` key answering 401 — told every user of every
    # tenant *"your account isn't authorized"*, the exact wrong-looking denial
    # D33.1 forbids, while the SAME outage over a closed port degraded to the
    # cache. Two spellings of one event, two opposite behaviours.
    #
    # The line drawn: **5xx** (the Console or something in front of it is
    # broken), **401** (this box's own credential is wrong — never a fact about
    # the person), **408** and **429** (no answer was produced, try later) are
    # transport failures and take the unreachable path, which is bounded by
    # MAX_STALENESS and refuses when nothing is cached — still fail-closed,
    # just honest about why. **403 and 409 are ANSWERS** and keep their meaning.
    if response.status_code >= 500 or response.status_code in (401, 408, 429):
        raise _Unreachable(f"HTTP {response.status_code}")

    if response.status_code == 200:
        try:
            body = response.json()
        except Exception as exc:
            raise _Unreachable("unreadable 200 body") from exc
        if not isinstance(body, dict):
            raise _Unreachable("a 200 body that is not an object")
        return 200, body
    if response.status_code == 409:
        # SGN-7: the one refusal whose body has a reason that a caller reads. A
        # body that we cannot read is a 409 with no reason, never an outage.
        try:
            body = response.json()
        except Exception:
            body = None
        return 409, body if isinstance(body, dict) else {}
    return response.status_code, {}


# ── The Console-provision client (CP-2c slice 2) ─────────────────────────────
#
# ⚠️ **This module is the ONE Console httpx client and the sole reader of
# `CUSTOMER_CONSOLE_URL` / `CUSTOMER_CONSOLE_DEPLOYMENT_KEY` (`is_wired()`).** A
# second httpx client for the Console anywhere — e.g. one built inside the
# signup route — is root `CLAUDE.md` §5's defect by name (a second way to do an
# existing thing). CP-2c's route calls `provision_org_on_console` and holds no
# client, no URL and no key of its own; WS-30 SC-2a's seat writes
# (`assign_seat_on_console` / `release_seat_on_console`, below) are here for the
# same reason, and the gateway seat route likewise holds no client, URL or key.


async def _post_provision(
    slug: str,
    name: str,
    owner_email: str,
    gstin: str | None,
    billing_state: str | None,
    core_seats: int | None = None,
) -> dict[str, Any]:
    """Present the deployment key to the ``/orgs/provision`` DEPLOYMENT-KEY arm.

    ⚠️ **The body carries NO ``deployment_label``** — the key IS the deployment,
    and the Console refuses a deployment key that names one with a 400 (R11, the
    same rule the resolve arm applies to ``org_slug``). ``gstin`` and
    ``billing_state`` thread straight to the Console org row; the Console side
    already accepts both (``main.py:169-170``), so no Console change is needed.

    ⚠️ **``core_seats`` is sent, and omitting it was a LIVE DEFECT.** The
    Console default was **1** then, so the founder took the only seat, and the
    first colleague they invited was refused at the cap. The signup route sends
    the number the founder gave, or ``signup_default_core_seats``.

    ``None`` omits the field, so the Console default applies. That default is
    **5** since SGN-6 (``signin_and_joining.md`` §4.5). It is the number of a
    NEW company, so a caller that acts for a company that exists must send its
    own count. :func:`reconcile` does.
    """
    settings = get_settings()
    base = settings.customer_console_url.strip().rstrip("/")
    key = settings.customer_console_deployment_key.strip()

    payload: dict[str, Any] = {
        "slug": slug,
        "name": name,
        "owner_email": owner_email,
    }
    if gstin:
        payload["gstin"] = gstin
    if billing_state:
        payload["billing_state"] = billing_state
    # Omitted when None, so the Console's own default (5) applies to any
    # caller that has nothing to say about team size. `ge=1` is the Console's
    # fence; the gateway route bounds the upper end before it reaches here.
    if core_seats is not None:
        payload["core_seats"] = core_seats

    try:
        client = _new_http_client()
        async with client:
            response = await client.post(
                f"{base}/orgs/provision",
                headers={"Authorization": f"Bearer {key}"},
                json=payload,
            )
    except Exception as exc:
        raise ConsoleProvisionUnavailable(str(exc)[:200]) from exc

    if response.status_code == 200:
        try:
            body = response.json()
        except Exception as exc:
            raise ConsoleProvisionUnavailable("unreadable 200 body") from exc
        if not isinstance(body, dict):
            raise ConsoleProvisionUnavailable("a 200 body that is not an object")
        return body

    # ⚠️ **A 400 or 422 is PERMANENT, and calling it transient made the
    # reconciler loop for ever** (review finding, 2026-09-15). The blanket rule
    # below was true when every refusal this door could produce was an outage or
    # the create-only guard. It stopped being true the day `ProvisionRequest`
    # grew a slug validator: a tenant organization whose slug that validator
    # refuses — a legacy row, or one an operator wrote before the rule existed —
    # answers 422 on EVERY pass, for ever, logged as "an outage to retry".
    #
    # Nothing retries its way out of a malformed body, so it is raised as a
    # distinct type the reconciler counts as REFUSED and reports, rather than
    # burying at warning level in a retry loop nobody reads.
    if response.status_code == 409:
        raise ConsoleProvisionSlugTaken("HTTP 409: slug unavailable")
    if response.status_code in (400, 422):
        raise ConsoleProvisionRefused(
            f"HTTP {response.status_code}: {response.text[:200]}"
        )

    # Everything else is TRANSIENT for a fresh tenant-born slug: the create-only
    # guard cannot permanently refuse the same owner, so a 5xx / 401 / 408 / 429
    # is an outage to retry, never a real "slug taken". Raising the same type for
    # all of them is what keeps the route from ever answering a false
    # `SlugTaken` off the Console plane.
    raise ConsoleProvisionUnavailable(f"HTTP {response.status_code}")


async def provision_org_on_console(
    slug: str,
    name: str,
    owner_email: str,
    *,
    gstin: str | None = None,
    billing_state: str | None = None,
    core_seats: int | None = None,
) -> dict[str, Any]:
    """Mirror a signup provision onto the Customer Console. Idempotent on slug.

    Step 2 of CP-2c's two-plane signup orchestration: the tenant plane is
    provisioned FIRST (the hard one-email-one-org guard), then this mirrors the
    org onto the Console so the registry can meter and cap it. Returns the
    Console's ``{organization_id, slug}`` on success.

    Args:
        core_seats: how many Core seats to grant on FIRST provision — the team
            size the founder gave at signup. ``None`` omits the field and the
            Console grants its default of 5 (SGN-6). The Console grants seats
            only when the org has no Core grant yet, so a retry never buys a
            second batch.

    Raises:
        ConsoleProvisionUnavailable: TRANSIENT — the box is not wired, or the
            Console answered a 5xx / 401 / 408 / 429. The route maps this to
            ``ConsoleUnavailable`` and a resubmit converges (both planes
            idempotent on the slug).
        ConsoleProvisionRefused: PERMANENT — the Console refused the body's
            SHAPE (a 400 or 422). Unreachable for a fresh tenant-born slug the
            gateway shape-checked first, and reachable for a LEGACY row the
            reconciler re-drives. Retrying cannot fix it.
    """
    if not is_wired():
        # Ship-dark: an unwired box has no Console to mirror onto. Transient by
        # the same logic — the caller has already committed the tenant plane, so
        # the org works dark, and a wired resubmit catches the Console up.
        raise ConsoleProvisionUnavailable("unwired")
    return await _post_provision(
        slug, name, owner_email, gstin, billing_state, core_seats
    )


# ── The seat-admin client (WS-30 SC-2a / customer_console.md §6 item (h), CP-2h) ─
#
# ⚠️ **Still the ONE Console httpx client** (the note above): these functions
# are the gateway's path to the Console's deployment-key `seat_admin` door
# (`POST /registry/seats`, `/registry/seats/release` and — since CP-2h slice 1,
# D-SEAT-4 — the READ `/registry/seats/overview`, and `/registry/seats/tier` since
# PLN-3), and they live HERE —
# beside `_post_provision`/`_post_resolve`, reusing `_new_http_client` /
# `is_wired` / the settings reads — because a second Console client anywhere is
# root `CLAUDE.md` §5's defect by name. The gateway route
# (`gateway/routes/seats.py`) holds no client, no URL and no key; it supplies the
# acting `actor_email` (the authenticated SESSION email, R11) and relays what the
# Console answers.
#
# ⚠️ **The body carries `actor_email` and NO `org_slug`.** The org is the ANSWER,
# derived Console-side from `deployment_visible_orgs(deployment_id, actor_email)`
# — the same R11 shape `_post_resolve`/`_post_provision` apply (the caller makes
# no tenant claim), and the Console 400s a deployment key that names an
# `org_slug`. The "admin, not any member" decision also stays Console-side
# (`_seat_admin_for_deployment` 403s a non-admin actor); this client relays that
# refusal rather than pre-judging it.


class ConsoleSeatWriteUnavailable(Exception):
    """The Customer Console produced no seat-door answer we could relay.

    Transport-only, the line `_post_resolve` draws: the box is not wired, the
    network failed, or the Console answered with a status proving no ANSWER was
    produced (a 5xx, a 401 on this box's own deployment key, a 408 or a 429). A
    genuine verdict — 200, or the 400/403/404/409 the ``seat_admin`` door itself
    issues — is NOT this: it is returned as ``(status_code, body)`` for the
    gateway route to relay, so a member's "not an admin" (403) or "at the cap"
    (409) reaches the surface as itself, never as an outage.

    ⚠️ **The name says WRITE and it now also covers the CP-2h READ**
    (``seat_overview_on_console``), deliberately: there is ONE `seat_admin`
    transport with ONE no-answer policy, and a second exception type would be a
    second vocabulary for the identical fact — the caller's only question is
    "verdict or outage", and it is answered the same way for all three arms.
    Renaming it would touch the gateway route and its fence for no behaviour.
    """


async def _post_seat_call(
    endpoint: str, payload: dict[str, Any]
) -> tuple[int, dict[str, Any]]:
    """Present the deployment key to a ``seat_admin`` arm and read the answer.

    The ONE transport for all three arms (assign · release · overview): one
    bearer, one timeout, one verdict-vs-outage policy. A 5xx / 401 / 408 / 429
    proves no answer was produced and raises
    :class:`ConsoleSeatWriteUnavailable`; every other status is a verdict and is
    returned for the route to relay.

    ⚠️ Callers build the payload; this function never adds a field. In particular
    it never adds an ``org_slug`` — the org is derived Console-side from
    ``deployment_visible_orgs(deployment_id, actor_email)`` (R11), and the Console
    400s a deployment key that names one.
    """
    return await _post_deployment_door(
        endpoint, payload, unavailable=ConsoleSeatWriteUnavailable
    )


async def _post_deployment_door(
    endpoint: str,
    payload: dict[str, Any],
    *,
    unavailable: type[Exception],
    key: str | None = None,
    extra_headers: dict[str, str] | None = None,
    timeout: float = _HTTP_TIMEOUT_SECONDS,
) -> tuple[int, dict[str, Any]]:
    """The ONE deployment-key door transport: bearer, timeout, verdict policy.

    Extracted from ``_post_seat_call`` when the billing reads (H-152) needed the
    identical hop. The seat arms and the billing arms differ only in which
    exception names an outage, so the caller passes it. A second copy of this
    body would be a second verdict-vs-outage policy, and the copy is the one
    that drifts.

    SBX-7b: the sandbox meter presents its OWN key (``sandbox_meter``) and the
    member headers, so *key*, *extra_headers* and *timeout* are parameters.
    With none of them, the hop is unchanged: the deployment key, no member
    header and the default timeout.
    """
    settings = get_settings()
    base = settings.customer_console_url.strip().rstrip("/")
    if key is None:
        key = settings.customer_console_deployment_key.strip()
    headers = {"Authorization": f"Bearer {key}"}
    if extra_headers:
        headers.update(extra_headers)
    # The person who acts: the body of a member door, or the member header of the
    # sandbox door.
    headers.update(await _session_org_headers(
        payload.get("actor_email") or headers.get("X-CC-Member")
    ))

    try:
        # The default timeout calls the factory with no argument, as before.
        client = (
            _new_http_client() if timeout == _HTTP_TIMEOUT_SECONDS
            else _new_http_client(timeout)
        )
        async with client:
            response = await client.post(
                f"{base}{endpoint}",
                headers=headers,
                json=payload,
            )
    except Exception as exc:
        raise unavailable(str(exc)[:200]) from exc

    # A status that proves we got no ANSWER is an outage, not a verdict — the
    # same line `_post_resolve` draws (finding P1-1): 5xx (the Console is broken),
    # 401 (this box's own deployment key is wrong — never a fact about the
    # member), 408/429 (no answer produced). Everything else (200, and the
    # 400/403/404/409 the door issues) is an answer the caller may act on.
    if response.status_code >= 500 or response.status_code in (401, 408, 429):
        raise unavailable(f"HTTP {response.status_code}")

    try:
        body = response.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    return response.status_code, body


def _seat_payload(
    *,
    actor_email: str,
    member_email: str,
    plan_slug: str,
    source: str | None,
) -> dict[str, Any]:
    """The seat WRITE body: the target, the plan, the acting admin — no org (R11)."""
    payload: dict[str, Any] = {
        "member_email": member_email,
        "plan_slug": plan_slug,
        "actor_email": actor_email,
    }
    if source is not None:
        payload["source"] = source
    return payload


async def assign_seat_on_console(
    *,
    actor_email: str,
    member_email: str,
    plan_slug: str,
    source: str,
) -> tuple[int, dict[str, Any]]:
    """Assign a seat via the Console's deployment-key ``seat_admin`` door.

    Returns the Console's ``(status_code, body)`` verbatim for the gateway route
    to relay. Raises :class:`ConsoleSeatWriteUnavailable` when the box is unwired
    or the Console produced no answer (see :func:`_post_seat_call`).
    """
    if not is_wired():
        # Ship-dark: an unwired box has no Console to write to. The gateway route
        # also guards this itself (F5) and refuses before calling; this is the
        # same guarantee one layer down.
        raise ConsoleSeatWriteUnavailable("unwired")
    return await _post_seat_call(
        "/registry/seats",
        _seat_payload(
            actor_email=actor_email,
            member_email=member_email,
            plan_slug=plan_slug,
            source=source,
        ),
    )


async def release_seat_on_console(
    *,
    actor_email: str,
    member_email: str,
    plan_slug: str,
) -> tuple[int, dict[str, Any]]:
    """Release a seat via the Console's deployment-key ``seat_admin`` door.

    The release arm takes no ``source`` (freeing a seat needs no billing
    category). Returns the Console's ``(status_code, body)`` verbatim; raises
    :class:`ConsoleSeatWriteUnavailable` on an unwired box or a no-answer status.
    """
    if not is_wired():
        raise ConsoleSeatWriteUnavailable("unwired")
    return await _post_seat_call(
        "/registry/seats/release",
        _seat_payload(
            actor_email=actor_email,
            member_email=member_email,
            plan_slug=plan_slug,
            source=None,
        ),
    )


async def change_seat_tier_on_console(
    *, actor_email: str, member_email: str, seat_tier: str
) -> tuple[int, dict[str, Any]]:
    """Move a member to another seat tier via the ``seat_admin`` door (PLN-3).

    Returns the Console's ``(status_code, body)`` verbatim; raises
    :class:`ConsoleSeatWriteUnavailable` on an unwired box or a no-answer status.
    """
    if not is_wired():
        raise ConsoleSeatWriteUnavailable("unwired")
    return await _post_seat_call(
        "/registry/seats/tier",
        {"actor_email": actor_email, "member_email": member_email, "seat_tier": seat_tier},
    )


async def cancel_seat_tier_change_on_console(
    *, actor_email: str, member_email: str
) -> tuple[int, dict[str, Any]]:
    """Cancel the tier change that waits for a member, on the same door (PLN-3b)."""
    if not is_wired():
        raise ConsoleSeatWriteUnavailable("unwired")
    return await _post_seat_call(
        "/registry/seats/tier/cancel",
        {"actor_email": actor_email, "member_email": member_email},
    )


async def seat_overview_on_console(
    *, actor_email: str
) -> tuple[int, dict[str, Any]]:
    """Read the acting admin's seat grid + roster (CP-2h slice 1, **D-SEAT-4**).

    The READ arm of the same ``seat_admin`` door the two writes above use, and
    the reason it exists: the customer Seats tab used to compose its picture from
    the Console's ORGANIZATION-key reads (``GET /me/seats`` + ``GET /me/members``)
    through a per-org ``CUSTOMER_CONSOLE_ORG_KEY``. On a SHARED multi-tenant box
    no single org key is correct, so the surface failed closed to "not configured
    for this deployment". The deployment key is per-BOX, so this arm works for
    every tenant on it.

    ⚠️ **Non-allocating, exactly like its two siblings.** It drives the
    admin-gated ``seat_admin`` door and never touches ``resolve_for_signin``, so
    it allocates no seat and the cap cannot be farmed through it — which is the
    condition on `console_resolve` having importers at all
    (``test_console_dependency_boundary.py``).

    The body carries ``actor_email`` alone: the org is DERIVED Console-side from
    ``deployment_visible_orgs(deployment_id, actor_email)`` (R11), so the caller
    makes no tenant claim, and the "admin, not any member" decision stays
    Console-side too. Returns the Console's ``(status_code, body)`` verbatim —
    a 403 (not an admin) or a 409 (member of more than one org on this box) is a
    verdict to relay, never an outage. Raises
    :class:`ConsoleSeatWriteUnavailable` on an unwired box or a no-answer status.
    """
    if not is_wired():
        raise ConsoleSeatWriteUnavailable("unwired")
    return await _post_seat_call(
        "/registry/seats/overview", {"actor_email": actor_email}
    )


# ── The MEMBER-write client (CP-2f · customer_console.md, D50.2) ─────────────
#
# ⚠️ **Still the ONE Console httpx client** (the note above the seat writes):
# this function is the gateway's path to the Console's deployment-key
# `member_admin` door (`POST /registry/members`), and it lives HERE — beside
# `_post_provision` / `_post_resolve` / `_post_seat_write`, reusing
# `_new_http_client` / `is_wired` / the settings reads — because a second Console
# client anywhere is root `CLAUDE.md` §5's defect by name. `routes/admin/
# members.py` holds no client, no URL and no key; it supplies the acting
# `actor_email` (the AUTHENTICATED ADMIN's session email, R11) and ignores the
# answer, because the tenant-plane write it mirrors has already committed.
#
# ⚠️ **The body carries `member_email` + `actor_email` and NO `org_slug`.** The
# org is the ANSWER, derived Console-side from
# `deployment_visible_orgs(deployment_id, actor_email)` — the same R11 shape the
# three siblings apply — and the Console 400s a deployment key that names an
# `org_slug`.
#
# ⚠️ **It carries no ROLE either, and that is a decision, not an omission.** The
# tenant's role slugs and the registry's `{owner,admin,member}` are two
# vocabularies (D12); mapping one onto the other on this wire would mint the
# second grant vocabulary. The Console writes its column default.


class ConsoleMemberWriteUnavailable(Exception):
    """The Customer Console produced no member-write answer we could read.

    Transport-only, the line `_post_resolve` draws: the box is not wired, the
    network failed, or the Console answered with a status proving no ANSWER was
    produced (a 5xx, a 401 on this box's own deployment key, a 408 or a 429). A
    genuine verdict — 200, or the 400/403/409 the ``member_admin`` door itself
    issues — is NOT this: it is returned as ``(status_code, body)``.

    ⚠️ Unlike the seat write, **the caller does not relay this to a browser**.
    The invite's authoritative tenant-plane write has already committed, so every
    outcome here — outage and verdict alike — is best-effort telemetry. The type
    exists so the two are still distinguishable in a log line.
    """


async def invite_member_on_console(
    *,
    actor_email: str,
    member_email: str,
    display_name: str = "",
) -> tuple[int, dict[str, Any]]:
    """Mirror an invited member onto the Customer Console (CP-2f, D50.2).

    Writes an ``org_membership`` row with ``status='invited'`` for the
    organization the acting admin belongs to on THIS deployment, so the invited
    colleague is visible to ``GET /me/members``, is seat-assignable before their
    first sign-in, and — the load-bearing one — resolves to their employer's org
    rather than into the self-serve signup funnel.

    Returns the Console's ``(status_code, body)``.

    Raises:
        ConsoleMemberWriteUnavailable: the box is not wired, or the Console
            produced no answer. Never raised for a verdict.
    """
    if not is_wired():
        # Ship-dark: an unwired box has no Console to mirror onto. The caller
        # treats this exactly like any other failure — best-effort, post-commit,
        # and it never changes the invite's answer.
        raise ConsoleMemberWriteUnavailable("unwired")

    settings = get_settings()
    base = settings.customer_console_url.strip().rstrip("/")
    key = settings.customer_console_deployment_key.strip()

    payload: dict[str, Any] = {
        "member_email": member_email,
        "actor_email": actor_email,
    }
    if display_name:
        payload["display_name"] = display_name

    try:
        client = _new_http_client()
        async with client:
            response = await client.post(
                f"{base}/registry/members",
                headers={"Authorization": f"Bearer {key}",
                         **await _session_org_headers(actor_email)},
                json=payload,
            )
    except Exception as exc:
        raise ConsoleMemberWriteUnavailable(str(exc)[:200]) from exc

    # The same line `_post_resolve` and `_post_seat_write` draw (finding P1-1):
    # 5xx / 401 / 408 / 429 prove no answer was produced. Everything else is an
    # answer.
    if response.status_code >= 500 or response.status_code in (401, 408, 429):
        raise ConsoleMemberWriteUnavailable(f"HTTP {response.status_code}")

    try:
        body = response.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    return response.status_code, body


async def remove_member_on_console(
    *,
    actor_email: str,
    member_email: str,
) -> tuple[int, dict[str, Any]]:
    """Mirror a member removal onto the Customer Console (owner request, 2026-10-15).

    The reverse of :func:`invite_member_on_console`, on the same
    ``member_admin`` door family: ``POST /registry/members/remove``. The
    Console sets the membership to ``removed`` and releases every live seat
    that person holds in the org. It never mints an identity, so an unknown
    address answers 200 ``{"found": false}``.

    The body carries ``member_email`` and ``actor_email`` only. The org is
    the ANSWER, derived Console-side (R11), exactly as at the invite door.

    It goes through :func:`_post_deployment_door`, the ONE deployment-key
    transport, so the verdict-or-outage line is the one every door draws.

    Returns the Console's ``(status_code, body)``.

    Raises:
        ConsoleMemberWriteUnavailable: the box is not wired, or the Console
            produced no answer. Never raised for a verdict.
    """
    if not is_wired():
        # Ship-dark, the invite mirror's posture: an unwired box makes no hop.
        raise ConsoleMemberWriteUnavailable("unwired")
    return await _post_deployment_door(
        "/registry/members/remove",
        {"member_email": member_email, "actor_email": actor_email},
        unavailable=ConsoleMemberWriteUnavailable,
    )


@dataclass(frozen=True)
class DomainJoinResult:
    """What the Console said about one join by domain (SGN-4b).

    * ``added``: the Console now lists the person as ``invited``.
    * ``already``: it listed the person before. ``status`` is the Console's
      word for the row.
      🔴 ``already`` with ``active`` is NOT a yes for a person who has no
      tenant row. An admin can purge a person while the Console does not
      answer, and the Console then still says ``active``. The caller must
      refuse that person, or send them to an admin.
    * ``refused``: a verdict. ``reason`` is one word: ``member_removed``,
      ``member_suspended`` or ``org_locked``.
    * ``unavailable``: no verdict, so the caller may try again. ``reason`` is
      for a log line only.
    """

    outcome: Literal["added", "already", "refused", "unavailable"]
    status: str = ""
    reason: str = ""


#: Each refusal of the join door: the HTTP status, and how its reason starts.
#: Any other pair is not a verdict that this client knows. A 409 is about the
#: person, and the Console owns the word after ``member_`` (§6(d)).
_DOMAIN_JOIN_REFUSALS = {403: "org_locked", 409: "member_"}


async def join_by_domain_on_console(
    *,
    organization_id: str | None,
    organization_slug: str | None,
    member_email: str | None,
) -> DomainJoinResult:
    """Tell the Console that a person joined a company by its domain (SGN-4b).

    ``POST /registry/members/domain-join``, behind the capability
    ``domain_join``. No live key holds it until the owner adds it by hand.

    The two org values are the TENANT id and the TENANT slug. The Console slug
    can differ (Aroh), so ``org_aliases.console_slug_for_org`` translates them.
    🔴 The caller must take the org from its own list of companies and the
    address from the session, never from request input (R11).

    It allocates no seat and never calls :func:`resolve_for_signin`. It never
    raises: an outage, an unwired box, a missing value, a key without the
    capability and an answer that it cannot read are all ``unavailable``.
    """
    if not is_wired():
        return DomainJoinResult("unavailable", reason="unwired")
    address = (member_email or "").strip()
    if not organization_id or not organization_slug or not address:
        _log.error("domain_join.missing_value")
        return DomainJoinResult("unavailable", reason="missing_value")
    slug = console_slug_for_org(
        organization_id=organization_id, tenant_slug=organization_slug
    )
    if slug is None:
        _log.error("domain_join.no_console_slug", organization_id=organization_id)
        return DomainJoinResult("unavailable", reason="no_console_slug")
    try:
        code, body = await _post_deployment_door(
            "/registry/members/domain-join",
            {"org_slug": slug, "member_email": address},
            unavailable=ConsoleMemberWriteUnavailable,
        )
    except ConsoleMemberWriteUnavailable as exc:
        _log.warning("domain_join.console_unavailable", error=str(exc))
        return DomainJoinResult("unavailable", reason="no_answer")

    outcome, status = body.get("outcome"), body.get("status")
    if code == 200 and outcome in ("added", "already") and isinstance(status, str):
        return DomainJoinResult(outcome, status=status)
    detail = body.get("detail")
    reason = detail.get("reason") if isinstance(detail, dict) else None
    refusal = _DOMAIN_JOIN_REFUSALS.get(code)
    if refusal and isinstance(reason, str) and reason.startswith(refusal):
        return DomainJoinResult("refused", reason=reason)
    if code == 404 and reason == "unknown_org":
        # It can pass: a sign-up during a Console outage is mirrored later.
        _log.warning("domain_join.unknown_org", organization_id=organization_id)
        return DomainJoinResult("unavailable", reason="unknown_org")
    # A key without the capability lands here too: a setting of this box, and
    # never a fact about the person.
    # Only a plain text goes to the log: a 422 list repeats the address.
    _log.error(
        "domain_join.console_answer_unread",
        status_code=code,
        detail=detail[:200] if isinstance(detail, str) else "",
    )
    return DomainJoinResult("unavailable", reason="unread_answer")


async def rename_org_on_console(
    *,
    actor_email: str,
    name: str,
) -> tuple[int, dict[str, Any]]:
    """Mirror an organization rename onto the Customer Console (CP-8, 2026-10-27).

    The same ``member_admin`` door family as the two member doors above:
    ``POST /registry/orgs/rename``. The Console writes ``organization.name``,
    the only name it stores, so the Operator Console shows the name the
    customer's admin chose.

    The body carries ``name`` and ``actor_email`` only. The org is the ANSWER,
    derived Console-side from placement and membership (R11), exactly as at
    the member doors. An actor in two organizations on this box gets a 409,
    which is a verdict and is returned.

    It goes through :func:`_post_deployment_door`, the ONE deployment-key
    transport. It allocates no seat and never touches
    :func:`resolve_for_signin`.

    Returns the Console's ``(status_code, body)``.

    Raises:
        ConsoleMemberWriteUnavailable: the box is not wired, or the Console
            produced no answer. Never raised for a verdict.
    """
    if not is_wired():
        # Ship-dark, the member mirrors' posture: an unwired box makes no hop.
        raise ConsoleMemberWriteUnavailable("unwired")
    return await _post_deployment_door(
        "/registry/orgs/rename",
        {"name": name, "actor_email": actor_email},
        unavailable=ConsoleMemberWriteUnavailable,
    )


# ── The customer BILLING client (H-152, the billing half) ───────────────────
#
# ⚠️ **Still the ONE Console httpx client.** These functions are the gateway's
# path to the Console's deployment-key `billing_read` doors, and they reuse
# `_post_deployment_door` — the seat arms' transport — rather than a second
# client. `gateway/routes/billing.py` holds no client, no URL and no key.
#
# **Why they exist.** The customer billing pages read the Console with
# `CUSTOMER_CONSOLE_ORG_KEY`, which names ONE tenant. The deployment key is
# per-BOX, so these reads work for every tenant on a shared box, and the
# Console derives the organization from placement ∩ membership.
#
# ⚠️ **The body carries `actor_email` and NO `org_slug`** (R11), exactly as the
# seat overview's does. A spend read adds `scope` — `self` or `org` — and never
# a member email: the only person the wire can name is the actor.
#
# **Non-allocating.** Every door here is a READ. None touches
# `resolve_for_signin`, so nothing here can burn a seat.


class ConsoleBillingUnavailable(Exception):
    """The Customer Console produced no billing answer we could relay.

    Transport-only, the line ``_post_resolve`` draws: the box is not wired, the
    network failed, or the Console answered 5xx / 401 / 408 / 429. A verdict —
    200, or the 400/403/409 a billing door issues — is returned as
    ``(status_code, body)`` for the route to relay.
    """


#: The billing READ doors, by the name the gateway route uses. A closed map:
#: the route cannot reach a Console path that is not listed here.
BILLING_READ_DOORS: dict[str, str] = {
    "summary": "/registry/billing/summary",
    "seats": "/registry/billing/seats",
    "members": "/registry/billing/members",
    "catalog": "/registry/billing/catalog",
    "usage_activity": "/registry/usage/activity",
    "usage_apps": "/registry/usage/apps",
    "usage_members": "/registry/usage/members",
}

#: The two doors that take a ``scope``. Every other door refuses the field
#: (``extra: forbid`` on the Console), so it is sent to these two alone.
_SCOPED_BILLING_DOORS = frozenset({"usage_activity", "usage_apps"})

#: The two doors that take a window of India days (``launch_surface.md``
#: §12.8). The usage report sends one to the per-member door (ORG-USAGE-1).
#: The member's own usage page sends one to the activity door, with
#: ``scope = self`` (ORG-USAGE-3). The Billing page sends none, so its answer
#: does not change.
_WINDOWED_BILLING_DOORS = frozenset({"usage_members", "usage_activity"})

#: The words the Console's ``deployment_or_operator`` opens a capability
#: refusal with. The gateway reads a 403 that starts with them as "this box is
#: not configured for billing", never as "you may not". Fence:
#: ``test_billing_proxy_route.py`` asserts the Console still says it.
CAPABILITY_REFUSAL_PREFIX = "deployment key lacks the "


async def billing_read_on_console(
    door: str,
    *,
    actor_email: str,
    scope: str | None = None,
    window: tuple[date, date] | None = None,
) -> tuple[int, dict[str, Any]]:
    """Read one billing door for the acting member's organization.

    ``door`` is a key of :data:`BILLING_READ_DOORS`. ``scope`` is ``"self"`` or
    ``"org"`` and is sent only to the two spend doors that take it; the
    gateway route decides it from the TENANT plane's ``is_admin``.

    ``window`` is ``(start, end)``, two inclusive India days. It goes only to
    the per-member door (ORG-USAGE-1) and the activity door (ORG-USAGE-3), as
    ISO dates. Any other door raises ``ValueError`` before any hop, because
    the Console would refuse the field.

    Returns the Console's ``(status_code, body)`` verbatim. Raises
    :class:`ConsoleBillingUnavailable` on an unwired box or a no-answer status.

    Raises:
        KeyError: ``door`` is not a billing read door. A programming error,
            raised before any hop.
    """
    endpoint = BILLING_READ_DOORS[door]
    if window is not None and door not in _WINDOWED_BILLING_DOORS:
        raise ValueError(f"the billing door {door!r} takes no window")
    if not is_wired():
        raise ConsoleBillingUnavailable("unwired")
    payload: dict[str, Any] = {"actor_email": actor_email}
    if door in _SCOPED_BILLING_DOORS:
        # The narrow reading unless the caller asked for the wide one. The
        # Console defaults the same way, so a dropped field fails closed.
        payload["scope"] = "org" if scope == "org" else "self"
    if window is not None:
        payload["start"] = window[0].isoformat()
        payload["end"] = window[1].isoformat()
    return await _post_deployment_door(
        endpoint, payload, unavailable=ConsoleBillingUnavailable
    )


#: The Console door of the spend of ONE run (AUTO-8b-2d,
#: ``proactive_agent.md`` §4.4). ⚠️ It is NOT in :data:`BILLING_READ_DOORS`,
#: because each entry there has a browser route (``gateway/routes/billing.py``,
#: fence ``test_billing_proxy_route.py``). Only the headless turn's meter
#: calls this door, from the job worker.
RUN_SPEND_DOOR = "/registry/usage/run"


async def run_spend_on_console(
    *, actor_email: str, run_id: str
) -> tuple[int, dict[str, Any]]:
    """Read the credits that run *run_id* spent, for *actor_email*'s org.

    The body is ``{"actor_email", "run_id"}`` and nothing else. The Console
    derives the org from this box's deployment key and the member (R11), the
    way the Router metered the call. A 200 answers ``{"credits": "7.5000"}``.

    The caller passes the PROVEN member of the run (``job_member_scope``),
    never a value from a payload. Returns the Console's ``(status_code,
    body)``. Raises :class:`ConsoleBillingUnavailable` on an unwired box or a
    no-answer status, the transport rule of the billing reads. Non-allocating:
    a read, and it never touches ``resolve_for_signin``.
    """
    if not is_wired():
        raise ConsoleBillingUnavailable("unwired")
    return await _post_deployment_door(
        RUN_SPEND_DOOR,
        {"actor_email": actor_email, "run_id": run_id},
        unavailable=ConsoleBillingUnavailable,
    )


# ── The usage doors (USG-3, operator_usage_analytics.md §5.3) ───────────────
#
# The gateway half of `POST /registry/usage/days` and `/forget`, on the same
# deployment key and the same transport. The one caller is
# `gateway/usage_push.py`, a job. Neither door allocates a seat.
#
# ⚠️ Unlike the member doors, the body names the ORG. The caller finds the slug
# from the tenant row and the server map (`org_aliases`), never from a request,
# and the Console takes it only when this deployment serves that org.

#: The two doors of the record of module use.
USAGE_DAYS_DOOR = "/registry/usage/days"
USAGE_FORGET_DOOR = "/registry/usage/forget"

#: One day of 500 people is one write. The job worker waits on it, so it is short.
#: It limits the WHOLE call. httpx limits each phase only, so a Console that drips
#: bytes would hold the call for longer.
_USAGE_TIMEOUT_SECONDS = 10.0


class ConsoleUsageUnavailable(Exception):
    """The Console did not take a usage call: the box is not wired, the network
    failed, or the status is not 200. The message is our own word, an HTTP status
    or the class of an error. It holds no address and no text of the answer."""


class ConsoleUsageRefused(ConsoleUsageUnavailable):
    """HTTP 413 or 422: the Console refused this body. Another body can still pass."""


class ConsoleUsageNoAnswer(ConsoleUsageUnavailable):
    """The network failed, or the limit of the call passed. The Console can still
    commit the call after this."""


async def _post_usage(endpoint: str, payload: dict[str, Any]) -> dict[str, Any]:
    if not is_wired():
        raise ConsoleUsageUnavailable("unwired")
    try:
        async with asyncio.timeout(_USAGE_TIMEOUT_SECONDS):
            status, body = await _post_deployment_door(
                endpoint, payload, unavailable=ConsoleUsageUnavailable,
                timeout=_USAGE_TIMEOUT_SECONDS)
    except TimeoutError:
        raise ConsoleUsageNoAnswer("TimeoutError") from None
    except ConsoleUsageUnavailable as exc:
        cause = exc.__cause__
        if cause is None:
            raise  # Ours: an HTTP status.
        # The text of a transport error can echo a request. Keep the class.
        raise ConsoleUsageNoAnswer(type(cause).__name__) from None
    if status in (413, 422):
        raise ConsoleUsageRefused(f"HTTP {status}")
    if status != 200:
        raise ConsoleUsageUnavailable(f"HTTP {status}")
    return body


async def push_usage_days_on_console(
    *, org_slug: str, day: date, people: list[dict[str, Any]], not_measured: bool = False,
) -> list[int]:
    """Replace the usage rows of each of *people* for one India day.

    Each person is ``{email, department, role, rows}``, 500 at most. The answer
    is the positions in *people* that the Console dropped, because they have no
    membership there. Raises :class:`ConsoleUsageUnavailable` for each other
    answer, and for a 200 that names no legal positions: the caller must not
    mark a person whose rows the Console may not hold.

    *not_measured* goes with no people. It takes back the mark of a measured day.
    """
    payload: dict[str, Any] = {"org_slug": org_slug, "day": day.isoformat(), "people": people}
    if not_measured:
        payload["not_measured"] = True
    body = await _post_usage(USAGE_DAYS_DOOR, payload)
    dropped = body.get("dropped")
    if not isinstance(dropped, list) or not all(
            type(at) is int and 0 <= at < len(people) for at in dropped):
        raise ConsoleUsageUnavailable("a 200 with no legal positions")
    return dropped


async def forget_usage_on_console(*, org_slug: str, emails: list[str]) -> None:
    """Delete each named usage row of *emails* in the org, 100 at most. It
    returns only after a 200 with exactly ``{"forgotten": true}``. A proxy can
    answer 200 with a page of its own, and that proves nothing. Raises
    :class:`ConsoleUsageUnavailable`."""
    body = await _post_usage(USAGE_FORGET_DOOR, {"org_slug": org_slug, "emails": emails})
    if list(body) != ["forgotten"] or body["forgotten"] is not True:
        raise ConsoleUsageUnavailable("a 200 that does not say forgotten")


# ── The sandbox meter doors (SBX-7b, agent_sandbox.md §12.9) ────────────────
#
# The gateway half of the doors that SBX-7a built (customer_console.md
# §6A.17c). The one caller is `acb_skills.sandbox_meter.metered_step`. The
# broker holds no Console call (decision 5).
#
# 🔴 **Its own key, never the Router key** (decision 1). The key holds the
# capability `sandbox_meter` only, so a sandbox step can never spend tokens
# with it. It stays in this process: no child env and no broker call takes it.

#: The two doors of SBX-7a.
SANDBOX_ADMIT_DOOR = "/sandbox/steps/admit"
SANDBOX_RECORD_DOOR = "/sandbox/steps/record"

#: One admit or one record is a short ledger write. A slow Console must not
#: hold a chat turn, and the step fails closed when it gives up.
_SANDBOX_TIMEOUT_SECONDS = 10.0


class ConsoleSandboxUnavailable(Exception):
    """The sandbox meter door gave no answer: the box is unwired, the network
    failed, or the status was 5xx, 401, 408 or 429. Each refuses the step
    (decision 9). A 402, 403, 409 or 422 is a verdict, and comes back as a
    value."""


def sandbox_meter_credential() -> str | None:
    """The ``sandbox_meter`` key of this box, or ``None`` when it is unwired.

    The address AND the key, for :func:`is_wired`'s reason. The one reader of
    ``customer_console_sandbox_key``.
    """
    settings = get_settings()
    if not settings.customer_console_url.strip():
        return None
    key = str(getattr(settings, "customer_console_sandbox_key", "") or "").strip()
    return key or None


async def _post_sandbox_door(
    endpoint: str, payload: dict[str, Any], *, member: str, member_proven: bool
) -> tuple[int, dict[str, Any]]:
    """One sandbox door call on the one deployment-door transport.

    🔴 **Only a PROVEN member travels.** On these doors the member picks the
    org that pays, so the local refusal mirrors the Console's
    (``auth._proven_member``). An unproven member costs no request.
    """
    key = sandbox_meter_credential()
    if key is None:
        raise ConsoleSandboxUnavailable("unwired")
    who = (member or "").strip()
    if not who or not member_proven:
        raise ConsoleSandboxUnavailable("no proven member")
    return await _post_deployment_door(
        endpoint, payload, unavailable=ConsoleSandboxUnavailable, key=key,
        extra_headers={"X-CC-Member": who, "X-CC-Member-Proven": "1"},
        timeout=_SANDBOX_TIMEOUT_SECONDS,
    )


async def sandbox_admit_on_console(
    *, member: str, member_proven: bool, kind: str, budget_s: int,
    run_id: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """Ask the Console to admit one sandbox step (``POST /sandbox/steps/admit``).

    The body is ``kind``, ``budget_s`` and an optional ``run_id``. It never
    names an org: the Console derives it from the key and the member (R11).
    A 200 holds ``request_id``, ``organization_id``, ``organization_slug``
    and ``hold_credits``. ⚠️ There is no retry. A retry would place a second
    hold, and the sweeper frees a lost one.
    """
    body: dict[str, Any] = {"kind": kind, "budget_s": int(budget_s)}
    if run_id:
        body["run_id"] = run_id
    return await _post_sandbox_door(
        SANDBOX_ADMIT_DOOR, body, member=member, member_proven=member_proven
    )


async def sandbox_record_on_console(
    *, member: str, member_proven: bool, request_id: str, kind: str,
    seconds: int, outcome: str,
) -> tuple[int, dict[str, Any]]:
    """Record one sandbox step (``POST /sandbox/steps/record``).

    The body is ``request_id``, ``kind``, ``seconds`` and ``outcome``. It has
    NO ``run_id``: the Console reads the run of the admit from its step row.
    It sends no credits: the Console prices the step. A retry with the same
    ``request_id`` draws once (decision 6). The caller retries.
    """
    body = {
        "request_id": request_id, "kind": kind, "seconds": int(seconds),
        "outcome": outcome,
    }
    return await _post_sandbox_door(
        SANDBOX_RECORD_DOOR, body, member=member, member_proven=member_proven
    )


# ── The ticket of an operator act (OPC-ID-6) ────────────────────────────────
#
# `operator_signin_and_record.md` §4.3. The one caller is
# `gateway/routes/operator.py`.

#: The Console door that uses a ticket one time. Capability ``door_redeem``.
TICKET_REDEEM_DOOR = "/registry/tickets/redeem"


class ConsoleTicketUnavailable(Exception):
    """The Console said nothing about the ticket: the box is unwired, the network
    failed, or the status was 5xx, 401, 408 or 429. A 403 is a verdict."""


async def redeem_ticket_on_console(
    *, ticket: str, org_slug: str, act: str, target: str, value: str
) -> tuple[int, dict[str, Any]]:
    """Use the ticket of ONE operator act, and say what this box is about to do.

    A 200 holds ``record``, ``actor`` and ``actor_kind``. ⚠️ There is no retry:
    a lost answer can have used the ticket, and a second call then says "used".

    Raises:
        ConsoleTicketUnavailable: there is no answer.
    """
    if not is_wired():
        raise ConsoleTicketUnavailable("unwired")
    return await _post_deployment_door(
        TICKET_REDEEM_DOOR,
        {"ticket": ticket, "org_slug": org_slug, "act": act,
         "target": target, "value": value},
        unavailable=ConsoleTicketUnavailable,
    )


# ── The vendor alert read (AO-2, customer_console.md §6A.17b) ───────────────
#
# The Console judges each vendor, and this box tells the admins of the
# operator org. The box asks, as `bootstrap_placed_orgs` does: every arrow
# runs from the box to the Console. Its one caller is
# `gateway/provider_alerts.py`.

#: The Console door of the vendor alert words. Capability ``serve``.
PROVIDER_HEALTH_DOOR = "/registry/providers/health"

#: The words that the Console may send. A row with another word is dropped.
PROVIDER_ALERT_SIGNALS = frozenset({"out", "low", "serving", "clear", "other"})

#: A vendor id is short and plain: the catalog prefix of a model.
_PROVIDER_ID = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,39}$")
#: The longest display name kept. The registry's longest is under 20.
_LABEL_MAX = 40
#: A days-left value is a short decimal string, as the Console sends money.
_DAYS_LEFT = re.compile(r"^\d{1,5}(\.\d{1,2})?$")


class ConsoleProviderHealthUnavailable(Exception):
    """The Console gave no vendor alert answer that this box can read.

    The box is not wired, the network failed, or the door answered with any
    status other than 200. A 403 means the deployment key lacks ``serve``.
    The message is ours, never a vendor's: an HTTP status or a transport
    error class.
    """


def _alert_row(raw: Any) -> dict[str, Any] | None:
    """One checked row, or None. Only four keys survive, each in a closed
    shape, so no free text that a vendor wrote can pass through."""
    if not isinstance(raw, dict):
        return None
    provider = raw.get("provider")
    signal = raw.get("signal")
    label = raw.get("label")
    days = raw.get("days_left")
    if not isinstance(provider, str) or not _PROVIDER_ID.match(provider):
        return None
    if signal not in PROVIDER_ALERT_SIGNALS:
        return None
    if not isinstance(label, str) or not label.strip() or len(label) > _LABEL_MAX:
        label = provider
    if not (isinstance(days, str) and _DAYS_LEFT.match(days)):
        days = None
    return {"provider": provider, "label": " ".join(label.split()),
            "signal": signal, "days_left": days}


async def provider_health_on_console() -> list[dict[str, Any]]:
    """Read one alert word per vendor from the Console.

    Returns rows of ``{"provider", "label", "signal", "days_left"}``, each
    checked by :func:`_alert_row`. Raises
    :class:`ConsoleProviderHealthUnavailable` on an unwired box, a transport
    fault, or any status other than 200. Non-allocating: a read, with no
    member and no org in the body. It never touches ``resolve_for_signin``.
    """
    if not is_wired():
        raise ConsoleProviderHealthUnavailable("unwired")
    status, body = await _post_deployment_door(
        PROVIDER_HEALTH_DOOR, {}, unavailable=ConsoleProviderHealthUnavailable
    )
    if status != 200:
        raise ConsoleProviderHealthUnavailable(f"HTTP {status}")
    rows = body.get("providers")
    if not isinstance(rows, list):
        raise ConsoleProviderHealthUnavailable("a body with no providers list")
    return [row for row in (_alert_row(r) for r in rows) if row is not None]


#: The Console door that hears a stop of this box. Capability ``serve``.
SERVING_STOPS_DOOR = "/registry/serving/stops"


async def serving_stops_on_console() -> bool:
    """Tell the Console that this box stops now, so a cut answer is free (7069).

    True when the Console took it. It never raises: a stop goes on in each case.
    """
    if not is_wired():
        return False
    try:
        status, _body = await _post_deployment_door(
            SERVING_STOPS_DOOR, {}, unavailable=ConsoleProviderHealthUnavailable,
            # Below the 3 s that the stop step gives this call.
            timeout=2.0)
    except ConsoleProviderHealthUnavailable:
        return False
    return status == 204


# ── The customer CHECKOUT client (H-152, the checkout half) ─────────────────
#
# The same transport and the same R11 shape as the reads above, on the
# Console's `billing_purchase` doors. The body names the actor and the basket
# or the code — never an organization and never an amount. The price is the
# catalog's, Console-side.
#
# **Non-allocating.** None of these doors touches `resolve_for_signin`. A
# redeemed code can grant seats through `payments.fulfil`, which is the one
# edge the Console's transitive fence permits, and the code is the operator's
# pre-authorization, not this box's.

#: The Console path of the order doors. The order id is quoted into the path,
#: and the Console validates it as a UUID.
_ORDERS_PATH = "/registry/billing/orders"


def _order_path(order_id: str, suffix: str = "") -> str:
    from urllib.parse import quote

    return f"{_ORDERS_PATH}/{quote(order_id, safe='')}{suffix}"


async def create_order_on_console(
    *, actor_email: str, lines: list[dict[str, Any]]
) -> tuple[int, dict[str, Any]]:
    """Create a pending order for the acting member's organization.

    ``lines`` is ``[{plan_slug, quantity}]`` and nothing else; the gateway
    route rebuilds it from the browser body. Returns the Console's
    ``(status_code, body)``. Raises :class:`ConsoleBillingUnavailable` on an
    unwired box or a no-answer status.
    """
    if not is_wired():
        raise ConsoleBillingUnavailable("unwired")
    return await _post_deployment_door(
        _ORDERS_PATH,
        {"actor_email": actor_email, "lines": lines},
        unavailable=ConsoleBillingUnavailable,
    )


async def read_order_on_console(
    *, actor_email: str, order_id: str
) -> tuple[int, dict[str, Any]]:
    """Read one order of the acting member's organization back."""
    if not is_wired():
        raise ConsoleBillingUnavailable("unwired")
    return await _post_deployment_door(
        _order_path(order_id),
        {"actor_email": actor_email},
        unavailable=ConsoleBillingUnavailable,
    )


async def ask_credits_on_console(
    *, actor_email: str, credits: int | None = None
) -> tuple[int, dict[str, Any]]:
    """Ask for credits (task 7139). It moves no credit.

    With *credits*, an admin asks us. With none, a member asks their admins. The
    gateway route decides who is an admin. The answer and the raise are those of
    :func:`create_order_on_console`.
    """
    if not is_wired():
        raise ConsoleBillingUnavailable("unwired")
    asked = credits is not None
    return await _post_deployment_door(
        "/registry/billing/credit-request" if asked else "/registry/billing/credit-ask",
        {"actor_email": actor_email, **({"credits": credits} if asked else {})},
        unavailable=ConsoleBillingUnavailable,
    )


async def redeem_code_on_console(
    *, actor_email: str, order_id: str, code: str
) -> tuple[int, dict[str, Any]]:
    """Present a discount code against one order of the member's organization.

    ⚠️ The code is a bearer secret. This function never logs it; the
    transport logs nothing about a body.
    """
    if not is_wired():
        raise ConsoleBillingUnavailable("unwired")
    return await _post_deployment_door(
        _order_path(order_id, "/redeem"),
        {"actor_email": actor_email, "code": code},
        unavailable=ConsoleBillingUnavailable,
    )


# ── The signup Console-mirror reconciler (CP-2e slice) ───────────────────────
#
# ⚠️ **The closer for CP-2c done-when 5's named dark window.** A TRANSIENT Console
# failure during signup leaves an org live on the TENANT plane but never mirrored
# to the Console, and step 0a's `membership_of → AlreadyMember` short-circuits any
# literal route resubmit — so the org is un-metered until reconciled and nothing
# in the signup route re-drives it. This is that path: an out-of-band SWEEP over
# tenant orgs whose Console mirror is missing, re-driving the SAME create-only-
# guarded arm through the ONE existing Console client, `provision_org_on_console`.
#
# It lives HERE, not in a new module, because a second Console client anywhere is
# root `CLAUDE.md` §5's defect by name and the reconciler must re-drive exactly
# the arm the signup route does. It recovers `owner_email` with the SAME owner
# join `access._ORG_OWNER_SQL` uses (via the public `access.org_owner_of` seam) —
# no second owner grammar — and every read + the marker write go through
# `get_session_factory`, the unbound idiom this module already uses ("the tenant
# is the ANSWER"), except the owner read inside `org_owner_of`, which binds the
# org it found (`tenant_session(org)`, task 4174: `user_role` and `app_user` are
# FORCE-RLS'd): no new engine site (R5(b)), no tenant/identity from request
# input (R11 — the sweep takes nothing from a caller, it re-drives what the tenant
# plane already persisted).
#
# ⚠️ **Ships dark, fail-closed.** With the box unwired it is a logged no-op that
# touches neither the Console nor the tenant DB (the early guard below) — so the
# `scripts/` CLI that triggers it is inert until §8 gates 2 + 8 (Console deployed,
# a `{provision}` key wired) are the owner's acts. `provision_org_on_console`
# raising `ConsoleProvisionUnavailable("unwired")` is the same guarantee one layer
# down. Fence: `tests/unit/test_signup_reconciler.py`.

#: Tenant orgs not yet mirrored to the Console. `first_party = false` EXCLUDES the
#: operator's own bootstrap org (migration 157 backfilled `default` to true): it is
#: not a metered self-serve customer, and mirroring it into the customer billing
#: registry would route the first-party path through the customer Console — the
#: bypass D36.2/D36.3 forbids. Every signup-born org is `first_party = false` by
#: the 157 default, so this catches exactly them.
#:
#: ⚠️ ``signup_core_seats`` (migration 198) joined this SELECT on 2026-09-15,
#: and its absence was a real defect rather than a missing nicety. This sweep is
#: the ONLY repair for a signup whose step 2 failed — step 0a's
#: ``AlreadyMember`` blocks every resubmit once step 1 has committed — so a
#: column it does not read is a value the customer loses permanently:
#: ``grant_seats`` runs once only, so the founder's organization keeps the wrong
#: count for ever.
_SELECT_UNMIRRORED_ORGS_SQL = """
    SELECT slug              AS slug,
           display_name      AS display_name,
           gstin             AS gstin,
           billing_state     AS billing_state,
           signup_core_seats AS signup_core_seats
      FROM organization
     WHERE console_mirrored_at IS NULL
       AND first_party = false
     ORDER BY slug
"""


@dataclass(frozen=True)
class ReconcileSummary:
    """Counts from one reconcile pass, for the operator reading the CLI output.

    ``selected`` is the orgs the sweep predicate matched; ``mirrored`` those the
    Console accepted (its row now exists and the marker was stamped);
    ``unavailable`` those a transient Console failure (or an unwired box, or the
    create-only refusal of a hijack attempt) left for a later pass, marker still
    NULL; ``skipped_no_owner`` the crash-resume shape (an org with no owner yet)
    the sweep cannot reconstruct a Console call for.
    """

    selected: int = 0
    mirrored: int = 0
    unavailable: int = 0
    skipped_no_owner: int = 0


async def reconcile() -> ReconcileSummary:
    """Re-drive the Console mirror for every tenant org that is missing one.

    One idempotent pass: select the unmirrored non-first-party orgs, reconstruct
    each ``(slug, display_name, owner_email, gstin, billing_state)`` from the
    tenant plane, call :func:`provision_org_on_console` (idempotent-on-slug,
    create-only guarded on the Console side), and on SUCCESS stamp
    ``console_mirrored_at`` so a later pass skips it. A transient failure leaves
    the marker NULL and the org for the next pass; the reconciler writes NO tenant
    org/owner, so it can neither fork the tenant plane nor move ownership.

    Cadence is the operator's — this is a single pass, not a scheduler. Returns a
    :class:`ReconcileSummary` of counts.
    """
    # Ship-dark, fail-closed: an unwired box has no Console to mirror onto, so the
    # whole pass is a logged no-op that touches neither the Console nor the tenant
    # DB. `provision_org_on_console` would raise `ConsoleProvisionUnavailable
    # ("unwired")` per org anyway; this early guard makes the CLI inert BEFORE any
    # query, which is what lets it run harmlessly on a box that predates the
    # Console deployment.
    if not is_wired():
        _log.info("console_resolve.reconcile_unwired_noop")
        return ReconcileSummary()

    from sqlalchemy import text

    factory = _get_session_factory()
    async with factory() as session:
        rows = (
            await session.execute(text(_SELECT_UNMIRRORED_ORGS_SQL))
        ).mappings().all()

    # Imported at call time (not module scope) so importing this module drags in
    # neither `acb_auth.access` nor `acb_common.provisioning`, and so there is no
    # import-time cycle with `access` (which may import this module).
    from acb_common.provisioning import mark_console_mirrored

    from acb_auth.access import org_owner_of

    summary = {"selected": len(rows), "mirrored": 0,
               "unavailable": 0, "skipped_no_owner": 0}

    for row in rows:
        slug = row["slug"]
        # owner_email via the SAME join `access._ORG_OWNER_SQL` uses — reused, not
        # re-derived. `org_owner_of` degrades to None on a transient read error,
        # which is the safe direction here: skip and let a later pass retry.
        owner_email = await org_owner_of(slug)
        if not owner_email:
            summary["skipped_no_owner"] += 1
            _log.warning("console_resolve.reconcile_no_owner", slug=slug)
            continue

        try:
            await provision_org_on_console(
                slug,
                row["display_name"],
                owner_email,
                gstin=row["gstin"],
                billing_state=row["billing_state"],
                # The team size the founder gave at signup (migration 198).
                # ⚠️ NULL means that the row is older than the column, so it is
                # a company that EXISTS. It got the Console default of 1, and
                # SGN-6 keeps that number for it: a company that exists keeps
                # its count, and 5 is for a new company only
                # (`signin_and_joining.md` §4.5). So this sends the 1 by name.
                # With the field omitted, the Console would grant 5. A new row
                # whose best-effort profile write failed also reads NULL. The
                # two look the same here, so it gets the 1 too.
                core_seats=row["signup_core_seats"] or 1,
            )
        except ConsoleProvisionRefused as exc:
            # PERMANENT — the Console refused the body's shape (today: a slug
            # its validator will not accept). Retrying cannot fix it, so it is
            # reported at ERROR rather than buried in the retry log. Counted as
            # `unavailable` because the marker stays NULL either way and this
            # summary's fields are the operator's, not a taxonomy; the LOG is
            # what distinguishes the two, and it is the thing somebody reads.
            # Task 6336: a 409 (`ConsoleProvisionSlugTaken`) arrives here too.
            # The Console gives one bare answer for several causes, so the
            # detail names them and orders no act on the tenant org (SGN-8): for
            # a cancelled customer that org is their own, in its export window.
            summary["unavailable"] += 1
            taken = isinstance(exc, ConsoleProvisionSlugTaken)
            _log.error(
                "console_resolve.reconcile_refused",
                slug=slug, error=str(exc)[:200],
                cause="slug_taken" if taken else "shape",
                detail=(
                    "the Console refuses this slug (409): another org holds "
                    "it, or this customer left, or no seat is free for the "
                    "owner. Read the org on the Console before any act, and "
                    "change nothing in the app"
                    if taken else
                    "the Console refused this org's SHAPE and will refuse it "
                    "on every future pass — a human has to fix the row"
                ),
            )
            continue
        except ConsoleProvisionUnavailable as exc:
            # Transient (unwired mid-sweep, network, 5xx). Task 6336: the
            # create-only guard's 409 (a slug owned by a DIFFERENT identity) is
            # `ConsoleProvisionSlugTaken` now, in the branch above. The marker
            # stays NULL, no second org/owner is written, the pass continues.
            summary["unavailable"] += 1
            _log.warning(
                "console_resolve.reconcile_unavailable",
                slug=slug, error=str(exc)[:200],
            )
            continue

        summary["mirrored"] += 1
        if not await mark_console_mirrored(slug):
            # The Console has the row but the marker write did not stamp it (a
            # best-effort miss, or a concurrent stamp). Harmless: the mirror is
            # idempotent-on-slug, so a later pass re-affirms and re-marks.
            _log.warning("console_resolve.reconcile_marker_missed", slug=slug)

    _log.info("console_resolve.reconcile_pass", **summary)
    return ReconcileSummary(**summary)


# ── The INBOUND bootstrap (2026-09-15) — the mirror image of `reconcile()` ───
#
# Spec: `customer_console.md` §6 CP-2i (the owning section) · board
# `work_plan.md` §2.0 row M2.3b.
#
# ⚠️ **The defect this closes: an operator-created customer could not use the
# product.** `POST /orgs/provision`'s OPERATOR arm writes the Console plane only
# — org, placement, seats, owner membership, trial. Nothing has ever written the
# TENANT plane for it: `provision_local_organization` has exactly one production
# caller and it is the self-serve signup route. So the owner signed in,
# `resolve_for_signin` admitted them off a perfectly good registry answer,
# `_record_answer` found no local `organization` row and logged
# `unprovisioned_org`, and `/me/access` — which reads the tenant plane —
# returned no organization. They landed on AccessGate's *"No organization is
# linked to this email"*, while the Operator Console's success panel told the
# operator they could sign in with no invite needed. The gap was recorded in
# prose (`deploy/hostinger/CUSTOMER_CONSOLE.md`: "pure operator onboarding … is
# NOT wired") while the button that does it shipped anyway.
#
# ⚠️ **Why a SWEEP and not a call at the moment of provisioning.** Three hops
# were possible and two are closed by recorded constraints: this service is
# never called BY the Console (nothing there makes an outbound deployment
# request), and the Operator Console may not reach a tenant deployment at all
# (`operator_console/src/lib/console.ts`). The third — creating the row inside
# the sign-in callback, where `_record_answer` already notices it is missing —
# is refused by that function's own docstring, for the right reason: it would
# put tenant creation in a sign-in callback, driven by whoever can reach the
# resolve route. So the box ASKS, over the arrow that already exists, and
# provisions what it is supposed to be serving.
#
# ⚠️ **It is the same shape as `reconcile()` pointing the other way**, and it
# lives HERE for that reason plus the standing one: a second Console client
# anywhere is root `CLAUDE.md` §5's defect by name. `reconcile()` pushes
# tenant-born orgs UP to the Console; this pulls Console-born orgs DOWN to the
# tenant. Between them the two planes converge from either direction.
#
# ⚠️ **Ships dark, fail-closed.** Unwired ⇒ a logged no-op that touches neither
# plane. It writes NO Console row, so it can never mint a customer; it only ever
# creates the local half of one the Console already placed here.

#: The one door this reads. Deployment-key only, `provision` capability.
_PLACED_ORGS_PATH = "/registry/orgs"


@dataclass(frozen=True)
class BootstrapSummary:
    """Counts from one inbound bootstrap pass, for the operator reading the CLI.

    ``placed`` is what the Console says this deployment serves; ``already_local``
    those that already had a tenant row (the steady state — almost always all of
    them); ``provisioned`` the ones this pass created locally;
    ``skipped_not_serving`` those the Console says must not be given a workspace
    (a cancelled or suspended customer — see the door's own note);
    ``skipped_no_owner`` Console rows with no owner membership yet, which cannot
    be completed here; ``refused`` those the tenant plane refused (the
    one-email-one-org guard, or a slug already owned by another address
    locally); ``failed`` any other error, left for the next pass;
    ``skipped_bad_alias`` those whose alias names a tenant org that does not
    exist (``acb_auth.org_aliases``).
    """

    placed: int = 0
    already_local: int = 0
    provisioned: int = 0
    skipped_not_serving: int = 0
    skipped_no_owner: int = 0
    refused: int = 0
    failed: int = 0
    skipped_bad_alias: int = 0


#: Does this slug already exist on the tenant plane? The same question
#: `_record_answer` asks before it writes its projection, and deliberately the
#: same join key. The id is there for an aliased Console slug.
_LOCAL_SLUGS_SQL = "SELECT id::text AS id, slug FROM organization"


async def _post_placed_orgs() -> list[dict[str, Any]]:
    """Ask the Console which organizations are placed on THIS deployment.

    Presents the deployment key, exactly as `_post_provision` does — the key IS
    the deployment, so the request carries no body and names nothing. A caller
    cannot ask about a box that is not its own.

    Raises:
        ConsoleProvisionUnavailable: the Console produced no readable answer.
            Every non-200 is transient here: this is a READ, so there is no
            refusal it could be legitimately expressing.
    """
    settings = get_settings()
    base = settings.customer_console_url.strip().rstrip("/")
    key = settings.customer_console_deployment_key.strip()

    try:
        client = _new_http_client()
        async with client:
            response = await client.post(
                f"{base}{_PLACED_ORGS_PATH}",
                headers={"Authorization": f"Bearer {key}"},
                json={},
            )
    except Exception as exc:
        raise ConsoleProvisionUnavailable(str(exc)[:200]) from exc

    if response.status_code != 200:
        raise ConsoleProvisionUnavailable(f"HTTP {response.status_code}")
    try:
        body = response.json()
    except Exception as exc:
        raise ConsoleProvisionUnavailable("unreadable 200 body") from exc
    if not isinstance(body, dict):
        raise ConsoleProvisionUnavailable("a 200 body that is not an object")
    organizations = body.get("organizations")
    if not isinstance(organizations, list):
        raise ConsoleProvisionUnavailable("a body with no organizations list")
    return [o for o in organizations if isinstance(o, dict)]


async def placed_org(slug: str) -> dict[str, Any] | None:
    """The roster row of ONE Console org placed on this deployment, or None.

    The read of the operator's create door (SGN-8). ``POST /registry/orgs``
    takes no slug, because the key is its whole subject, so the filter is here.
    The slug is compared byte for byte.

    Raises:
        ConsoleProvisionUnavailable: the box is not wired, or the Console gave
            no readable answer. It is never None: "I could not ask" and "the
            Console does not place it here" are different facts.
    """
    if not is_wired():
        raise ConsoleProvisionUnavailable("unwired")
    return next(
        (org for org in await _post_placed_orgs() if org.get("slug") == slug), None
    )


async def create_placed_org(org: dict[str, Any]) -> str:
    """Create the TENANT half of one roster row. The one body of both callers.

    The sweep below and the operator's create door (``gateway/routes/
    operator.py``, SGN-8) both call it, so a company means one thing whichever
    made it. The caller has checked ``provisionable`` and ``owner_email``.

    Returns the tenant organization id.

    Raises:
        AlreadyProvisioned: the slug names a tenant org now. Nothing was
            written. The other caller can win the race to here.
        OwnerBelongsElsewhere, SlugOwnedByAnother: a real conflict on the
            tenant plane. Nothing was written.
    """
    from acb_common.provisioning import (
        mark_console_mirrored,
        persist_org_billing_profile,
        provision_local_organization,
    )

    slug = str(org["slug"])
    org_id = await provision_local_organization(
        slug,
        str(org.get("display_name") or "") or None,
        owner_email=str(org["owner_email"]).strip(),
        create_only=True,
    )
    # Best-effort, and in the same order the signup route writes them: the GST
    # profile is persisted nowhere else on the tenant plane, and the mirror
    # marker stops `reconcile()` from pushing this org straight back up to the
    # Console it just came from.
    await persist_org_billing_profile(
        slug,
        gstin=(str(org["gstin"]) if org.get("gstin") else None),
        billing_state=(str(org["billing_state"]) if org.get("billing_state") else None),
    )
    await mark_console_mirrored(slug)
    return org_id


async def bootstrap_placed_orgs() -> BootstrapSummary:
    """Provision, on the TENANT plane, every org the Console places here.

    One idempotent pass, and the inverse of :func:`reconcile`. Ask the Console
    for this deployment's roster, read the slugs the tenant plane already holds,
    and for each difference call ``provision_local_organization`` — the SAME seam
    the self-serve signup route uses, so there is no second tenant-creation path
    and migration 179 stays the one act.

    Idempotent twice over: the local-slug read skips what exists, and 179 itself
    converges on one organization when called twice with one slug. So a pass that
    dies halfway is simply re-run.

    **It never writes the Console.** A failure here leaves the tenant plane
    without a row and the org for the next pass. The Console's registry — which
    is the authority for who exists and what they pay — is untouched either way.

    Returns a :class:`BootstrapSummary` of counts. Cadence is the caller's; this
    is a single pass, not a scheduler, exactly as ``reconcile()`` is.
    """
    if not is_wired():
        # Ship-dark: an unwired box has no Console to ask, and every org it
        # serves got here through self-serve signup, which provisions both
        # planes itself. A logged no-op before any query or call.
        _log.info("console_resolve.bootstrap_unwired_noop")
        return BootstrapSummary()

    try:
        placed = await _post_placed_orgs()
    except ConsoleProvisionUnavailable as exc:
        # The Console is unreachable or answered something unreadable. Nothing
        # is provisioned and nothing is wrong locally — a later pass converges.
        _log.warning("console_resolve.bootstrap_unavailable", error=str(exc)[:200])
        return BootstrapSummary()

    from sqlalchemy import text

    factory = _get_session_factory()
    async with factory() as session:
        rows = (await session.execute(text(_LOCAL_SLUGS_SQL))).mappings().all()
    local = {row["slug"] for row in rows}
    local_ids = {str(row["id"]) for row in rows}
    aliases = console_org_aliases()

    # Imported at call time, for the reason `reconcile()` gives: importing this
    # module must not drag `acb_common.provisioning` in with it.
    from acb_common.provisioning import (
        AlreadyProvisioned,
        OwnerBelongsElsewhere,
        SlugOwnedByAnother,
    )

    summary = {"placed": len(placed), "already_local": 0, "provisioned": 0,
               "skipped_not_serving": 0, "skipped_no_owner": 0,
               "refused": 0, "failed": 0, "skipped_bad_alias": 0}

    for org in placed:
        slug = str(org.get("slug") or "").strip()
        if not slug:
            summary["failed"] += 1
            continue
        # An alias says which tenant org this Console org IS (SGN-1), so the
        # sweep must never make a second one. When the named org is missing,
        # the alias is wrong, and only an operator can repair it.
        aliased = aliases.get(slug)
        if aliased is not None:
            if aliased in local_ids:
                summary["already_local"] += 1
            else:
                summary["skipped_bad_alias"] += 1
                _log.error(
                    "console_resolve.bootstrap_bad_alias",
                    slug=slug, tenant_org=aliased,
                )
            continue
        if slug in local:
            summary["already_local"] += 1
            continue

        # ⚠️ The Console's lifecycle verdict, as a BOOLEAN. This box must never
        # branch on a lifecycle WORD — that is a second copy of the Console's
        # state machine spelled as an `if` (§6(d), and the `_LIFECYCLE_WORDS`
        # fence). Absent ⇒ FALSE: a Console that predates the field tells us
        # nothing, and building a workspace on silence is the wrong direction.
        if org.get("provisionable") is not True:
            summary["skipped_not_serving"] += 1
            _log.info("console_resolve.bootstrap_not_serving", slug=slug)
            continue

        owner_email = str(org.get("owner_email") or "").strip()
        if not owner_email:
            # The Console's own crash-resume shape: an organization created
            # before its owner membership. Provisioning it here WITHOUT an owner
            # would leave a tenant org nobody can sign in to, which is a worse
            # state than the one we are in — so report it and leave it.
            summary["skipped_no_owner"] += 1
            _log.warning("console_resolve.bootstrap_no_owner", slug=slug)
            continue

        try:
            await create_placed_org({**org, "slug": slug})
        except AlreadyProvisioned:
            # Another caller made it after the read above: a signup, or the
            # operator's create door (SGN-8).
            local.add(slug)
            summary["already_local"] += 1
            continue
        except (OwnerBelongsElsewhere, SlugOwnedByAnother) as exc:
            # A REAL conflict on the tenant plane, and never something to force:
            # the owner already belongs to another local org, or this slug is
            # already owned locally by a different address. Both mean the two
            # planes genuinely disagree about a person, which is an operator's
            # problem to look at — not a sweep's to overwrite.
            summary["refused"] += 1
            _log.error(
                "console_resolve.bootstrap_refused",
                # The TYPE only. The text of P1001 holds the other company's id.
                slug=slug, owner=owner_email, error=type(exc).__name__,
            )
            continue
        except Exception as exc:
            summary["failed"] += 1
            _log.error(
                "console_resolve.bootstrap_failed",
                slug=slug, error=str(exc)[:200],
            )
            continue

        # Added to `local` so a slug the Console lists TWICE is provisioned once.
        # The operator arm of `/orgs/provision` can leave two `role='owner'`
        # rows (it skips the create-only guard), and the door's LEFT JOIN then
        # returns that slug once per owner. Without this the second attempt goes
        # to migration 179 and comes back as `bootstrap_refused` — an error
        # naming a conflict that does not exist.
        local.add(slug)
        summary["provisioned"] += 1
        _log.info(
            "console_resolve.bootstrap_provisioned",
            slug=slug, owner=owner_email,
        )

    _log.info("console_resolve.bootstrap_pass", **summary)
    return BootstrapSummary(**summary)


async def _bootstrap_loop(interval_seconds: int) -> None:
    """Run :func:`bootstrap_placed_orgs` forever, swallowing every pass error.

    One failed pass must never kill the loop: the Console being briefly
    unreachable is the ordinary case this exists to survive, and a loop that
    dies on it would leave the next operator-created customer stranded with no
    log line saying why.
    """
    import asyncio

    while True:
        try:
            await bootstrap_placed_orgs()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            _log.error(
                "console_resolve.bootstrap_loop_error", error=str(exc)[:200]
            )
        await asyncio.sleep(interval_seconds)


#: The running loop's task. Held at module scope for the reason
#: ``routes/workflows/scheduler.py`` holds ``_scheduler_task`` and
#: ``tasks/scheduler.py`` holds ``_scheduler_tasks``: the event loop keeps only a
#: WEAK reference to a task, so one nobody holds may be garbage-collected
#: mid-flight. It is also the only handle anything has — without it the sweep
#: cannot be cancelled at shutdown and nothing can ask whether it is running.
_bootstrap_task: Any = None


def console_bootstrap_task() -> Any:
    """The running bootstrap loop's task, or ``None``. For tests and shutdown."""
    return _bootstrap_task


def start_console_bootstrap() -> Any:
    """Start the inbound bootstrap loop, or return ``None`` if it is off.

    ⚠️ **The flag is read HERE and nowhere else**, which is the rule
    ``gateway/main.py``'s kill-switch note states: a gate that also appears as
    an ``if`` at the call site is two readers that have to agree, and that is
    how a loop ends up running with its flag off. The lifespan calls this
    unconditionally.

    Ships dark. Unset (the default) ⇒ no task, and the gateway is byte-identical
    to before this existed. An unwired box is a second, independent no-op one
    layer down.
    """
    import asyncio

    global _bootstrap_task

    settings = get_settings()
    if settings.console_bootstrap_enabled != "true":
        _log.info("console_resolve.bootstrap_disabled")
        return None
    running = _bootstrap_task
    if running is not None and not running.done():
        # ⚠️ **And it has to belong to THIS event loop.** `done()` alone was not
        # enough: a task left pending when its loop closed — which happens every
        # time one process runs the lifespan twice, as a `TestClient` context
        # manager does — stays `done() == False` for ever. The guard then handed
        # back a task from a dead loop, the sweep never ran again, and nothing
        # said so.
        try:
            same_loop = running.get_loop() is asyncio.get_running_loop()
        except RuntimeError:  # pragma: no cover — called with no running loop
            same_loop = False
        if same_loop:
            # Already running here. A second loop would double every pass and
            # race the first one's `local` read.
            return running
        _log.info("console_resolve.bootstrap_restarted_on_new_loop")
    interval = max(10, int(settings.console_bootstrap_interval_seconds))
    _log.info("console_resolve.bootstrap_started", interval_seconds=interval)
    _bootstrap_task = asyncio.create_task(_bootstrap_loop(interval))
    return _bootstrap_task


async def stop_console_bootstrap() -> None:
    """Cancel the bootstrap loop and wait for it. Idempotent.

    ⚠️ **Every sibling loop in ``gateway/main.py`` has one of these, and this
    one did not** (review finding). Starting a task nobody stops is what left a
    pending task behind a closed event loop, which then poisoned the
    already-running guard above. It also means a shutdown does not wait on a
    pass that is mid-flight.
    """
    import asyncio

    global _bootstrap_task

    task = _bootstrap_task
    _bootstrap_task = None
    if task is None or task.done():
        return
    task.cancel()
    try:
        await task
    except (asyncio.CancelledError, Exception):
        # Shutdown swallows everything: a loop that failed on its way out must
        # not take the process's shutdown path with it.
        pass
    _log.info("console_resolve.bootstrap_stopped")


# ── The projection (migration 159 + 177) ────────────────────────────────────
#
# ⚠️ `user_identity.email` here is plain TEXT with a UNIQUE INDEX on
# `lower(email)` — NOT the Customer Console's CITEXT. Match on `lower(email)`
# on both sides or a UPN case change mints a second human (R10). And the person
# column is `org_membership.user_id` where the Console calls the same thing
# `user_identity_id`: two names, one thing, named here or it is a silent no-op.

_READ_SQL = """
    SELECT o.id::text        AS org_id,
           o.slug            AS slug,
           o.registry_status AS registry_status,
           o.registry_capabilities AS registry_capabilities,
           m.resolved_at     AS resolved_at
      FROM user_identity ui
      JOIN org_membership m ON m.user_id = ui.id
      JOIN organization o   ON o.id = m.organization_id
     WHERE lower(ui.email) = :email
       AND m.resolved_at IS NOT NULL
     ORDER BY m.resolved_at DESC
     LIMIT 1
"""

_UPSERT_IDENTITY_SQL = """
    INSERT INTO user_identity (email, display_name)
    VALUES (:email, :name)
    ON CONFLICT (lower(email)) DO UPDATE
       SET display_name = COALESCE(NULLIF(EXCLUDED.display_name, ''),
                                   user_identity.display_name),
           updated_at = now()
    RETURNING id::text AS id
"""

#: §6(k): the join key is the SLUG. The Console's `organization_id` is a UUID in
#: a DIFFERENT database — writing it into `organization.id` or
#: `org_membership.organization_id` would either violate the FK or insert a
#: second organization row and split the tenant in half.
_ORG_BY_SLUG_SQL = "SELECT id::text AS id FROM organization WHERE slug = :slug"

#: An alias names a tenant org by id. It counts only when that org exists.
_ORG_BY_ID_SQL = "SELECT id::text AS id FROM organization WHERE id = CAST(:org AS UUID)"

_WRITE_ORG_SQL = """
    UPDATE organization
       SET registry_status = :status,
           registry_capabilities = CAST(:caps AS JSONB),
           registry_trial_ends_at = CAST(:trial_ends_at AS TIMESTAMPTZ),
           updated_at = now()
     WHERE id = CAST(:org AS UUID)
"""

#: A 403 proves exactly one thing and exactly that is recorded. `registry_status`
#: is NOT in this statement: the 403 body is a human sentence, not a field, and
#: parsing a word out of it would couple this box to the Console's message
#: wording (§6(j) row ii).
_WRITE_REFUSAL_SQL = """
    UPDATE organization
       SET registry_capabilities = CAST(:caps AS JSONB),
           updated_at = now()
     WHERE id = CAST(:org AS UUID)
"""

#: The projection's membership read and touch live in ``acb_auth.access``
#: (task 6336, Fault 2): ``OWN_MEMBERSHIP_SQL`` and ``TOUCH_OWN_MEMBERSHIP_SQL``.
#: They name MEMBERSHIP statuses, the vocabulary of the identity plane. This
#: module names no status word (``test_console_dependency_boundary.py``).

_RESOLVED_ORGS_SQL = """
    SELECT o.id::text AS id, o.slug AS slug
      FROM user_identity ui
      JOIN org_membership m ON m.user_id = ui.id
      JOIN organization o   ON o.id = m.organization_id
     WHERE lower(ui.email) = :email
       AND m.resolved_at IS NOT NULL
"""

#: Back to NULL, i.e. back to NEVER OBSERVED — which is not a refusal, it is the
#: absence of a fallback. The next unreachable-Console sign-in then fails closed.
_FORGET_SQL = """
    UPDATE org_membership m
       SET resolved_at = NULL
      FROM user_identity ui
     WHERE m.user_id = ui.id
       AND lower(ui.email) = :email
       AND m.organization_id = CAST(:org AS UUID)
"""

#: The 403 is an observation like any other, so the clock moves with it.
_TOUCH_MEMBERSHIP_SQL = """
    UPDATE org_membership m
       SET resolved_at = now()
      FROM user_identity ui
     WHERE m.user_id = ui.id
       AND lower(ui.email) = :email
       AND m.organization_id = CAST(:org AS UUID)
"""


def _as_capabilities(raw: Any) -> dict[str, bool]:
    """Read the JSONB column back as a plain dict of booleans.

    Tolerates a driver that hands back the raw JSON text: SQLAlchemy's asyncpg
    dialect installs a json codec, but this module must not break if the DSN is
    ever served by one that does not.
    """
    if raw is None:
        return {}
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    if not isinstance(raw, dict):
        return {}
    return {k: bool(v) for k, v in raw.items() if isinstance(v, bool)}


async def _read_record(email: str) -> _Record | None:
    """The last thing the registry said about this person, or None.

    None covers three different situations on purpose — no identity row, no
    membership, and a membership whose ``resolved_at`` is NULL — because all
    three mean the same thing to the caller: *this box has no cached answer to
    fall back on.* In particular migration 159 seeded memberships from
    ``app_user`` with a NULL clock, and those must never read as a resolution
    nobody ever received.
    """
    try:
        from sqlalchemy import text

        factory = _get_session_factory()
        async with factory() as session:
            row = (
                await session.execute(text(_READ_SQL), {"email": email})
            ).mappings().first()
    except Exception as exc:
        # Fail CLOSED: no cache is the safe reading of "we could not read the
        # cache", because the only thing a cache does here is ADMIT somebody.
        _log.warning("console_resolve.projection_read_failed",
                     error=str(exc)[:200])
        return None
    if row is None:
        return None
    return _Record(
        slug=row["slug"],
        capabilities=_as_capabilities(row["registry_capabilities"]),
        registry_status=row["registry_status"],
        resolved_at=row["resolved_at"],
        org_id=row["org_id"],
    )


def _as_datetime(raw: Any) -> Any:
    """An ISO-8601 string from the wire as a ``datetime``, else ``None``.

    ⚠️ **asyncpg binds parameters by PYTHON type, before the SQL cast runs**, so
    a `CAST(:x AS TIMESTAMPTZ)` does not save a string: the driver refuses it
    with *"expected a datetime.date or datetime.datetime"*. The projection write
    is best-effort and swallows its exceptions, so this failed SILENTLY — the
    column stayed NULL for ever and the banner it feeds rendered nothing, which
    looks exactly like an organization with no trial. A test caught it, not the
    logs.

    Junk is ``None`` rather than a raise, for the reason every read in this
    module degrades that way: a malformed date from the registry must not fail a
    sign-in over a value that is only ever displayed.
    """
    from datetime import datetime

    if raw is None or raw == "":
        return None
    if isinstance(raw, datetime):
        return raw
    if not isinstance(raw, str):
        return None
    try:
        # `fromisoformat` handles the trailing "Z" from 3.11, and the Console's
        # `_iso()` emits `datetime.isoformat()` anyway.
        return datetime.fromisoformat(raw)
    except ValueError:
        _log.warning("console_resolve.unparseable_trial_ends_at", value=raw[:40])
        return None


async def _tenant_org_for_slug(session: Any, slug: str) -> str | None:
    """The tenant org id of a CONSOLE slug, or None. The one lookup of this module.

    An alias of the deployment wins over the slug, as at the member doors
    (``acb_auth.org_aliases``). An alias to an org that does not exist is None,
    never a fall back to the slug.
    """
    from sqlalchemy import text

    aliased = console_org_aliases().get(slug)
    row = (
        await session.execute(
            *(
                (text(_ORG_BY_SLUG_SQL), {"slug": slug})
                if aliased is None
                else (text(_ORG_BY_ID_SQL), {"org": aliased})
            )
        )
    ).mappings().first()
    return None if row is None else str(row["id"])


async def _is_tenant_org(slug: str, org_id: str) -> bool:
    """Does the Console slug name the tenant org *org_id*? A failed read raises."""
    factory = _get_session_factory()
    async with factory() as session:
        return await _tenant_org_for_slug(session, slug) == org_id


async def _record_answer(
    email: str, display_name: str, org: dict[str, Any]
) -> None:
    """Cache one admitted organization, and forget any this box no longer serves.

    ⚠️ **When no local ``organization`` row carries the slug: SKIP the write,
    FORGET the organizations this box previously resolved them into, log ONE
    structured warning, and let the sign-in proceed on the fresh answer.** Not
    an error, not a refusal, not an insert. Creating that row is
    **provisioning's** act — CP-2a's lifecycle path and WS-29's tenant
    bootstrap — and inventing it here would put tenant creation in a sign-in
    callback, which is both the wrong layer and a write driven by whoever can
    reach the resolve route. The box then has no fallback cache for that person
    until the row exists, which degrades to the uncached case, i.e. fail-closed
    on the next Console outage — the safe direction.

    ⚠️ **The forget is the half that was missing, and it made this docstring
    false** (review finding P1-3, 2026-08-18). The branch used to `return`
    before ``_forget_others``, so a person the Console had MOVED to an
    organization placed here but not yet bootstrapped kept a live
    ``resolved_at`` on the organization they LEFT — and was admitted back into
    it for up to ``MAX_STALENESS`` on the next outage, into an org the registry
    no longer places them in. "Nothing to cache" and "keep the last thing we
    cached" are different answers; only the first degrades in the direction
    §6(k) argues for. Fence:
    ``test_a_move_to_an_unprovisioned_org_clears_the_OLD_admission``.
    """
    slug = org.get("slug") or ""
    capabilities = {
        k: bool(v)
        for k, v in (org.get("capabilities") or {}).items()
        if isinstance(v, bool)
    }
    status = org.get("status")
    # CP-2j. Absent — an older Console, or an organization with no subscription
    # row — reads as None, and the column then means "the registry has not told
    # us". The surface renders nothing for that, never an invented deadline.
    trial_ends_at = _as_datetime(org.get("trial_ends_at"))

    try:
        from sqlalchemy import text

        factory = _get_session_factory()
        async with factory() as session:
            org_id = await _tenant_org_for_slug(session, slug)
            if org_id is None:
                # Keep NOTHING: this answer places the person somewhere this
                # box cannot record, so every organization it previously
                # resolved them into is now the WRONG one to fall back on.
                # `keep=set()` is §6(c)'s trigger (a) with an empty keep set.
                await _forget_others(session, email, keep=set())
                await session.commit()
                _log.warning(
                    "console_resolve.unprovisioned_org",
                    slug=slug,
                    detail=(
                        "the Customer Console placed this person in an "
                        "organization this deployment has no local row for. "
                        "Sign-in proceeds on the fresh answer, NOTHING is "
                        "cached and any earlier resolution is forgotten; "
                        "creating the row is provisioning's act "
                        "(customer_console.md §6(k))."
                    ),
                )
                return

            # ⚠️ Task 6336 (Fault 2): the slug is a join key, not a grant. Two
            # cases give a Console slug that names a tenant org the person is
            # not in. One: two tenants share one Console org (an Aroh box). Two:
            # a public sign-up took the slug of a Console org of another tenant.
            # So the write runs only for an ACTIVE or INVITED member of the
            # org. For anyone else it writes nothing and forgets the old
            # admission, as for an unprovisioned slug. The tenant gate decides
            # access, and this write never makes a membership.
            from acb_auth.access import (
                OWN_MEMBERSHIP_SQL,
                TOUCH_OWN_MEMBERSHIP_SQL,
                repair_shadow_membership,
            )

            member = (
                await session.execute(
                    text(OWN_MEMBERSHIP_SQL), {"email": email, "org": org_id},
                )
            ).mappings().first()
            # The verifier's P1: a real app_user of the org whose best-effort
            # shadow mirror failed has no row here. Under IDENTITY_CUTOVER they
            # then cannot bind. The repair mirrors their row through the one
            # seam, and only for an app_user of THIS org.
            if member is None and await repair_shadow_membership(
                email=email, org_id=org_id, display_name=display_name or "",
            ):
                member = (
                    await session.execute(
                        text(OWN_MEMBERSHIP_SQL), {"email": email, "org": org_id},
                    )
                ).mappings().first()
            if member is None:
                await _forget_others(session, email, keep=set())
                await session.commit()
                _log.warning(
                    "console_resolve.not_a_member",
                    slug=slug,
                    detail=(
                        "the Customer Console answered a slug whose local "
                        "organization does not hold this person as a member. "
                        "NOTHING is written: a resolve never makes a tenant "
                        "membership (task 6336)."
                    ),
                )
                return
            identity = (
                await session.execute(
                    text(_UPSERT_IDENTITY_SQL),
                    {"email": email, "name": display_name or ""},
                )
            ).mappings().first()
            await session.execute(
                text(_WRITE_ORG_SQL),
                {"status": status, "caps": json.dumps(capabilities),
                 # CP-2j. NULL when the Console did not say (an older Console,
                 # or an org with no subscription row): the column then means
                 # "not told", and the surface renders nothing. CAST explicitly
                 # — an untyped NULL through asyncpg leaves the server to infer
                 # a type for a parameter with no value.
                 "trial_ends_at": trial_ends_at,
                 "org": org_id},
            )
            await session.execute(
                text(TOUCH_OWN_MEMBERSHIP_SQL),
                {"org": org_id, "uid": identity["id"]},
            )
            await _forget_others(session, email, keep={org_id})
            await session.commit()
    except Exception as exc:
        # Never changes the caller's answer: the Console said yes, and a
        # failed cache write is a missing fallback, not a refusal.
        _log.warning("console_resolve.projection_write_failed",
                     error=str(exc)[:200])


async def _forget_others(session: Any, email: str, keep: set[str]) -> None:
    """Clear ``resolved_at`` on every resolved row for *email* outside *keep*.

    §6(c)'s named ``invalidate()`` trigger (a): an answer that no longer lists
    an organization this deployment previously served. Read-then-update rather
    than one statement with an array parameter, because the set is almost
    always empty or a single row and a driver-portable list bind is not worth
    the surface.
    """
    from sqlalchemy import text

    rows = (
        await session.execute(text(_RESOLVED_ORGS_SQL), {"email": email})
    ).mappings().all()
    for row in rows:
        if row["id"] in keep:
            continue
        await session.execute(
            text(_FORGET_SQL), {"email": email, "org": row["id"]}
        )


async def _record_refusal(email: str) -> None:
    """Write ``{sign_in: false}`` on the org row this box last admitted them into.

    Exactly the fact the 403 proved and nothing else. ``write_seats`` and
    ``use_ai`` are **absent**, not False, because the 403 body does not carry
    them and a value the Console never sent is minted information — a missing
    key means *not observed*. ``registry_status`` is untouched for the reason
    in ``_WRITE_REFUSAL_SQL``'s note.

    The 403 names no organization, so the target is the row this box previously
    resolved this person into. With no prior row there is nothing to write and
    nothing is lost: a person this box never admitted has no cached admission
    to fall back on either, so the next unreachable-Console sign-in refuses
    anyway.
    """
    try:
        from sqlalchemy import text

        factory = _get_session_factory()
        async with factory() as session:
            rows = (
                await session.execute(text(_RESOLVED_ORGS_SQL),
                                      {"email": email})
            ).mappings().all()
            if not rows:
                return
            for row in rows:
                await session.execute(
                    text(_WRITE_REFUSAL_SQL),
                    {"caps": json.dumps({"sign_in": False}),
                     "org": row["id"]},
                )
                await session.execute(
                    text(_TOUCH_MEMBERSHIP_SQL),
                    {"email": email, "org": row["id"]},
                )
            await session.commit()
    except Exception as exc:
        _log.warning("console_resolve.refusal_write_failed",
                     error=str(exc)[:200])


async def _forget_all(email: str) -> None:
    """Drop every cached resolution for this person, row and dict alike."""
    invalidate(email)
    try:
        from sqlalchemy import text

        factory = _get_session_factory()
        async with factory() as session:
            rows = (
                await session.execute(text(_RESOLVED_ORGS_SQL),
                                      {"email": email})
            ).mappings().all()
            for row in rows:
                await session.execute(
                    text(_FORGET_SQL), {"email": email, "org": row["id"]}
                )
            await session.commit()
    except Exception as exc:
        _log.warning("console_resolve.forget_failed", error=str(exc)[:200])


async def forget_signin_answer(email: str) -> None:
    """Make the next sign-in of this person ask the Console (task 7084). Never raises."""
    key = (email or "").lower().strip()
    if key:
        await _forget_all(key)


# ── The decision ────────────────────────────────────────────────────────────

def _admit(record: _Record, source: str) -> ResolveDecision:
    return ResolveDecision(
        admit=True,
        slug=record.slug,
        capabilities=dict(record.capabilities),
        registry_status=record.registry_status,
        source=source,
    )


async def _cached_record(key: str, tenant_org_id: str | None) -> _Record | None:
    """The last answer of the registry about this person, or None.

    With *tenant_org_id*, a record of another org is not an answer about this
    sign-in, so it reads as None and the Console is asked.
    """
    cached = _cache_get(key)
    if cached is None:
        cached = await _read_record(key)
        if cached is not None:
            _cache_put(key, cached)
    if tenant_org_id is not None and cached is not None and cached.org_id != tenant_org_id:
        return None
    return cached


async def _other_org_refusal(
    org: dict[str, Any], tenant_org_id: str
) -> ResolveDecision | None:
    """The refusal when the Console org is not the org of the tenant row, or None.

    Reading A4 of ``signin_and_joining.md`` §4.1. It writes nothing. A check
    that failed refuses too, because the pair is then not known.
    """
    slug = str(org.get("slug") or "")
    try:
        if await _is_tenant_org(slug, tenant_org_id):
            return None
    except Exception as exc:
        _log.error("console_resolve.org_check_failed", error=str(exc)[:200])
        return ResolveDecision(
            admit=False, code=CONSOLE_UNAVAILABLE, source="org-check-failed"
        )
    _log.error(
        "console_resolve.org_mismatch",
        console_slug=slug, tenant_org=tenant_org_id,
        detail=(
            "the Console org of this person is not the org of their tenant "
            "row. Refused, and nothing is written in the tenant plane. An "
            "operator must repair the pair."
        ),
    )
    return ResolveDecision(admit=False, code=CONSOLE_UNAVAILABLE, source="org-mismatch")


#: The seat words of the Console that mean "this person holds a seat".
_SEATED = frozenset({"allocated", "already_held"})


def _has_no_seat(org: dict[str, Any]) -> bool:
    """Did the Console list this person and give no seat, in an org that may?

    The Console admits a person whose own Console membership is removed or
    suspended, and it answers ``not_allocated``. When the state of the ORG locks
    seat writes, the same word blames nobody, so that person stays admitted. A
    missing word is a doubt, and a doubt has no seat.
    """
    if (org.get("capabilities") or {}).get("write_seats") is False:
        return False
    return org.get("seat") not in _SEATED


async def _landing_refusal(
    key: str, org: dict[str, Any], *, tenant_org_id: str | None, require_seat: bool
) -> ResolveDecision | None:
    """The refusal of a listed org that only the landing asks for, or None.

    It runs BEFORE :func:`_record_answer`, so no refused answer is ever cached.
    An older admission would still admit this person at the next outage, so a
    refusal for the seat forgets it.
    """
    if tenant_org_id is not None:
        other = await _other_org_refusal(org, tenant_org_id)
        if other is not None:
            return other
    if require_seat and _has_no_seat(org):
        await _forget_all(key)
        _log.warning("console_resolve.no_seat", slug=str(org.get("slug") or ""))
        return ResolveDecision(
            admit=False, code=ACCESS_DENIED, source="console-no-seat"
        )
    return None


def _is_seat_cap(status_code: int, body: dict[str, Any]) -> bool:
    """Did the Console refuse because no seat of the person's tier is free?

    The real answer nests the reason under ``detail``, as FastAPI writes an
    ``HTTPException``. Any other shape and any other reason are not the cap. The
    tier is in ``buy_more.plan_slug``, and nothing here reads it: a full Pro
    pool is the cap for a Pro person, also when Core has a free seat.
    """
    detail = body.get("detail")
    return (
        status_code == 409
        and isinstance(detail, dict)
        and detail.get("reason") == "seat_cap_exceeded"
    )


async def resolve_for_signin(
    email: str, display_name: str = "", *, tenant_org_id: str | None = None,
    require_seat: bool = False, tell_seat_cap: bool = False,
) -> ResolveDecision:
    """Decide whether a sign-in that is COMPLETING may proceed.

    *Is* completing, not *has* completed: the resolve has to be able to refuse,
    so it runs inside the decision rather than after it.

    Args:
        email: a **provider-verified** address. Never request input — the
            caller establishes it from the IdP profile (R11).
        display_name: a label for the projection. Never an identity and never
            a tenant.
        tenant_org_id: the org of the person's tenant row, when the landing
            read one (``acb_auth.landing``). A cached answer for another org
            is then not used. A Console answer that names another org refuses,
            and it writes nothing in the tenant plane (reading A4 of
            ``signin_and_joining.md`` §4.1). None keeps the older behaviour.
        require_seat: refuse an answer that gave no seat (:func:`_has_no_seat`).
            The landing sets it. False keeps the older behaviour.
        tell_seat_cap: answer ``seat-waiting`` when no seat is free, and forget
            an older admission after a 409 (SGN-7). The landing sets it for an
            org in ``SEAT_WAITING_ORGS``. False keeps the older behaviour.
    """
    if not is_wired():
        # Ships dark. No call, no query, no write — byte-identical to the
        # behaviour before CP-2b.
        return ResolveDecision(admit=True, source="unwired")

    key = (email or "").lower().strip()
    if not key:
        # Nothing to ask about. Fail closed rather than admit an anonymous
        # caller into whichever organization the Console guesses.
        return ResolveDecision(
            admit=False, code=CONSOLE_UNAVAILABLE, source="no-subject"
        )

    cached = await _cached_record(key, tenant_org_id)

    settings = get_settings()
    ceiling = settings.customer_console_resolve_max_staleness_seconds

    # ── The dead-state rule: it outranks the TTL, and stops at the CEILING ──
    # A cached answer more restrictive than "admit" applies at once, without
    # re-consulting and without any grace: Console reachable or not, inside the
    # TTL or outside it. Staleness may only ever make the cache MORE
    # restrictive — a record is relaxed by a successful re-consult, never by
    # expiry.
    #
    # ⚠️ **Bounded by MAX_STALENESS, 2026-08-18 (review finding P1-2), and the
    # unbounded version was an unrecoverable lockout.** `_record_refusal`
    # writes a PERSON fact (`{"sign_in": false}`) onto an ORG row — the org this
    # box last resolved that person into, possibly an unrelated live one — and
    # `_READ_SQL` then hands it to EVERY member with a non-NULL `resolved_at`.
    # Unbounded, that refused every member of that organization forever, at any
    # freshness, and the only thing that could clear it was a successful 200
    # this very branch prevented from ever being requested. Recovery was a
    # manual UPDATE on the tenant database. (`capabilities_of` returning
    # `STATES["deleted"]` for any UNRECOGNISED status string is the amplifier: a
    # typo Console-side 403s a paying customer.)
    #
    # Past the ceiling the record is re-consulted like any other, which is NOT
    # a relaxation: with the Console unreachable a past-ceiling record buys
    # nothing on the fallback path either, so it still refuses; a genuinely
    # dead organization 403s again and re-arms the record. The whole change is
    # that a WRONG record heals within 24h instead of never.
    if (
        cached is not None
        and cached.capabilities.get("sign_in") is False
        and _within(cached, ceiling)
    ):
        return ResolveDecision(
            admit=False,
            code=ACCESS_DENIED,
            slug=cached.slug,
            capabilities=dict(cached.capabilities),
            registry_status=cached.registry_status,
            source="cache-dead",
        )

    if cached is not None and _within(
        cached, settings.customer_console_resolve_ttl_seconds
    ):
        return _admit(cached, "cache-fresh")

    try:
        status_code, body = await _post_resolve(
            key, display_name, tenant_org_id=tenant_org_id)
    except _Unreachable as exc:
        if cached is not None and _within(cached, ceiling):
            _log.warning(
                "console_resolve.degraded_to_cache",
                error=str(exc), age_seconds=int(_age_seconds(cached)),
            )
            return _admit(cached, "cache-stale")
        _log.warning("console_resolve.unreachable", error=str(exc))
        return ResolveDecision(
            admit=False, code=CONSOLE_UNAVAILABLE, source="unreachable"
        )

    # ── Outcome ii — 403 ───────────────────────────────────────────────────
    if status_code == 403:
        await _record_refusal(key)
        invalidate(key)
        return ResolveDecision(
            admit=False, code=ACCESS_DENIED, source="console-refused"
        )

    if status_code != 200:
        # ⚠️ The FIFTH outcome, which the ticket's four-row table does not
        # name: 409 at the seat cap, plus any other status in which the CONSOLE
        # ANSWERED and the answer was not an admission (400, 404, 422 — a
        # request this box built wrong). It is a refusal — the Console did not
        # admit this person — and it caches NOTHING, because an answer we do
        # not understand proves nothing worth recording.
        #
        # SGN-7 (owner answer on task 6610, question 3): the cap has a code of
        # its own, `seat-waiting`, for a caller that sets `tell_seat_cap`. Every
        # other answer here stays `AccessDenied`: a 409 with another reason or a
        # body that we cannot read, a 400, a 404 and a 422. With the keyword off
        # the cap is `AccessDenied` too, as it always was.
        #
        # A 409 also means that the Console refused a person whom an older
        # record admits. That record would let them in at the next outage, so
        # the caller of SGN-7 forgets it, as `_landing_refusal` does.
        #
        # ⚠️ This branch no longer covers "any status this box cannot READ"
        # (P1-1, 2026-08-18): 5xx, 401, 408 and 429 never reach it, because
        # `_post_resolve` raises `_Unreachable` for them. A transport failure
        # is an outage and takes the degrade-bounded path; only a decision
        # arrives here.
        _log.warning("console_resolve.refused", status_code=status_code)
        if tell_seat_cap and status_code == 409:
            await _forget_all(key)
            if _is_seat_cap(status_code, body):
                return ResolveDecision(
                    admit=False, code=SEAT_WAITING, source="console-seat-cap"
                )
        return ResolveDecision(
            admit=False, code=ACCESS_DENIED, source="console-error"
        )

    organizations = body.get("organizations") or []

    # ── Outcome iii — more than one visible organization ───────────────────
    # Cache nothing and do NOT forget: the answer still lists organizations
    # this deployment serves, so §6(c)'s invalidate trigger does not fire.
    # Stated honestly rather than glossed — a person who has SINCE become
    # multi-org keeps an older single-org admitted row, so on a later Console
    # outage they are admitted into the one organization this box last resolved
    # them into, bounded by MAX_STALENESS. That is deliberate: it admits them
    # somewhere they demonstrably belong, never somewhere they do not, and
    # poisoning the cache on a refusal that is about AMBIGUITY would lock a
    # paying user out on an outage.
    if len(organizations) > 1:
        return ResolveDecision(
            admit=False,
            code=WORKSPACE_CHOOSER_REQUIRED,
            source="console-multi-org",
        )

    # ── Outcome iv — zero ──────────────────────────────────────────────────
    # The genuine not-authorized case: no membership visible to this
    # deployment at all, and §6(c)'s named invalidate trigger.
    if not organizations:
        await _forget_all(key)
        # ⚠️ The ONLY ``signup_eligible=True`` return in this module. Set here
        # DIRECTLY — never derived from ``source`` — because this is the sole
        # genuinely org-less outcome: the Console answered 200 and listed no
        # organization at all, so there is no tenant to be suspended or capped.
        # The refusals that also carry ``AccessDenied`` (``console-refused`` /
        # ``cache-dead`` for a suspended org, ``console-error`` at the seat cap)
        # leave this default False, so the self-serve funnel cannot readmit a
        # non-paying customer.
        return ResolveDecision(
            admit=False,
            code=ACCESS_DENIED,
            source="console-empty",
            signup_eligible=True,
        )

    # ── Outcome i — exactly one ────────────────────────────────────────────
    org = organizations[0]
    refusal = await _landing_refusal(
        key, org, tenant_org_id=tenant_org_id, require_seat=require_seat
    )
    if refusal is not None:
        return refusal
    await _record_answer(key, display_name, org)
    invalidate(key)
    capabilities = {
        k: bool(v)
        for k, v in (org.get("capabilities") or {}).items()
        if isinstance(v, bool)
    }
    return ResolveDecision(
        admit=True,
        slug=org.get("slug"),
        capabilities=capabilities,
        registry_status=org.get("status"),
        source="console",
    )


# ── The AI Router client (CP-11 slice 2) ────────────────────────────────────
#
# ⚠️ **Still the ONE Console httpx client** (the note above `_post_provision`).
# This is the tenant box's path to the Console's AI Router
# (`POST /v1/chat/completions`) and it lives HERE for the reason the seat client
# does: a second Console client anywhere is root `CLAUDE.md` §5's defect by name.
#
# ⚠️ **A DIFFERENT CREDENTIAL from every arm above it.** Resolve, provision and
# seat all present `CUSTOMER_CONSOLE_DEPLOYMENT_KEY` (`cc_depl_`). This arm
# presents `CUSTOMER_CONSOLE_ORG_KEY` (`cc_live_`), because the Router's door is
# `KeyCaller` and the ORGANIZATION is a property of that credential.
# `customer_console.md` §6B.2 tabulates the pair — they are the most confusable
# thing in the system. So `is_wired()` is the wrong question here, and
# `router_is_wired()` is the right one.
#
# ⚠️ **SHIPS DARK — nothing calls this.** `v1_compat.py` still serves
# `/v1/chat/completions` from litellm directly. Moving it behind
# `ROUTER_SERVING_ENABLED` is CP-11 slice 3, and that slice owns §6B.5's four
# hazards (streaming, latency, `_ensure_keys_loaded`, attribution).

#: A completion is not a sign-in. `_HTTP_TIMEOUT_SECONDS` is 5s, chosen so an
#: unreachable Console degrades inside a person's patience. Applied to a model
#: call it would abort essentially every real completion. This is long enough
#: for a slow model and still bounded, so a wedged Router cannot pin a gateway
#: worker for ever.
_ROUTER_TIMEOUT_SECONDS = 120.0

#: The Router's own "I cannot do that" for a streaming request. It is a VERDICT
#: and not an outage, even though it is a 5xx: CP-4b is unbuilt, the Console
#: refuses EXPLICITLY rather than silently de-streaming, and slice 3 has to see
#: that answer to decide what to do about it (§6B.5 hazard 1).
_ROUTER_NOT_IMPLEMENTED = 501


class ConsoleRouterUnavailable(Exception):
    """The Router produced no answer we could relay.

    Transport-only, the same line :func:`_post_seat_call` draws: the box is
    unwired, the network failed, or the Console answered with a status proving
    no ANSWER was produced (5xx, 401, 408, 429).

    A genuine verdict is NOT this. It comes back as ``(status_code, body)``,
    and four of them carry meaning the caller must not flatten into "outage":

    * **402** — the balance gate refused (CP-6). The tenant has to see "out of
      credits" as itself.
    * **400** — an unknown tier. A misconfigured agent must be visible, not
      quietly billed (D32.7).
    * **403** — the per-run circuit breaker.
    * **501** — streaming, which CP-4b has not built.
    """


def router_credential() -> tuple[str, str] | None:
    """Which credential this box presents to the Router, and of which kind.

    Returns ``(kind, token)`` where kind is ``"org"`` or ``"deployment"``, or
    ``None`` when the box is not wired for AI at all.

    🔴 **Why there are two (H-152).** ``customer_console_org_key`` is ONE
    value naming ONE tenant. A box serving several therefore had one slot and
    N tenants: it served the first and was dark for the rest, without failing.
    The DEPLOYMENT key is per-box, so it works for every tenant placed here,
    and the Console derives the organization from the acting member.

    ⚠️ **The ORG key wins when both are set, and that is for compatibility,
    not preference.** A box already serving one tenant on an org key must not
    change behaviour the day somebody adds a deployment key for an unrelated
    reason — resolve and provision have wanted that key since CP-2b. So the
    shared-box arm arms only when the single-tenant answer is absent, which
    makes this change ship dark by construction.

    ⚠️ **Both set is a MISCONFIGURATION and says so.** One box has one answer:
    the org key for a single tenant, the deployment key for several. Holding
    both means somebody believes two different things about this box.
    """
    settings = get_settings()
    if not settings.customer_console_url.strip():
        return None

    org = settings.customer_console_org_key.strip()
    depl = settings.customer_console_deployment_key.strip()

    if org and depl and settings.customer_console_router_uses_deployment_key:
        _log.warning(
            "router.two_credentials",
            extra={"router_kind": "org", "router_note": "deployment key ignored"},
        )
    if org:
        return ("org", org)
    # ⚠️ **The FLAG, not the key's presence.** Every box holds a deployment
    # key already — resolve, provision and the seat doors have needed one
    # since CP-2b. Arming here on presence alone would break the property
    # `test_the_deployment_key_alone_does_not_arm_the_router` holds: a box
    # wired for SIGN-IN is not thereby wired for AI.
    if depl and settings.customer_console_router_uses_deployment_key:
        return ("deployment", depl)
    return None


def router_is_wired() -> bool:
    """Whether this box can reach the Console's AI Router.

    The address AND a credential, for :func:`is_wired`'s reason: either one
    alone is a misconfiguration rather than a partial capability.

    📌 **Either credential now counts** (H-152, 2026-09-23). It used to demand
    the ORG key by name, which is what made a shared box structurally unable
    to serve its second tenant. :func:`router_credential` picks, and states
    why the org key still wins a tie.

    ⚠️ Deliberately SEPARATE from :func:`is_wired`. A box can be wired for
    sign-in resolution and not for AI, and one predicate for both would arm one
    capability the moment somebody configured the other.
    """
    return router_credential() is not None


#: The ceiling of one run (AUTO-8b-2b). ``acb_llm.attribution.RUN_CEILING``
#: spells the same name. This package does not import ``acb_llm``, so a test
#: pins the two (``tests/unit/test_run_ceiling_header.py``).
RUN_CEILING_HEADER = "X-CC-Run-Ceiling"

#: The key of one Studio build (STU-J3b-2a). ``acb_llm.attribution.BUILD``
#: spells the same name, and ``tests/unit/test_build_key_header.py`` pins the
#: two.
BUILD_HEADER = "X-CC-Build"


def _attribution_headers(
    *,
    member: str | None,
    agent: str | None,
    module_slug: str | None,
    run_id: str | None,
    member_proven: bool = False,
    run_ceiling: str | None = None,
    build_id: str | None = None,
) -> dict[str, str]:
    """The ``X-CC-*`` headers that let a ``usage_event`` answer *who burned it*.

    ⚠️ §6B.5 hazard 4: an unattributed usage row can never become a per-member
    cap (CP-7) or a usage statement (SC-4f), so these are not a later nicety.

    Every one is OPTIONAL on the wire and the Console binds an absent header to
    ``None``. An EMPTY value is therefore omitted rather than sent, because
    sending it would record the empty string as a member — which reads as an
    attribution nobody made rather than as the absence of one.

    🔴 **``run_ceiling`` is the one exception** (AUTO-8b-2b). It is a limit on
    money, not attribution. It travels EXACTLY as the caller sent it, the
    empty string too, and only ``None`` (no header) omits it. This side
    parses nothing. The Console parses it, takes the min with its own ceiling,
    and answers 400 ``run_ceiling_invalid`` to a bad value. Dropping a bad
    value here would serve the call at the default ceiling.

    🔴 **``build_id`` travels the same way** (STU-J3b-2a). It is the key of a
    cap, so only ``None`` omits it. The Console parses it and answers 400
    ``build_id_invalid`` to a bad value. Dropping it here would serve the
    call with no build cap.
    """
    pairs = (
        ("X-CC-Member", member),
        ("X-CC-Agent", agent),
        ("X-CC-Module", module_slug),
        ("X-CC-Run", run_id),
        # 🔴 **Whether the member PROVED it, which is what a cap may key on**
        # (H-73). `X-CC-Member` is the caller's claim, and the capped party
        # must not choose which cap applies. The gateway sets this only after
        # `member_proof.verify_member` answered, so it travels beside the
        # address rather than replacing it — attribution keeps working for
        # every existing report, and only enforcement waits for the proof.
        #
        # ⚠️ The CONSOLE may trust this because the gateway already holds the
        # credential that authorises every unit of spending on this box. A
        # party that could forge this header could simply spend directly.
        ("X-CC-Member-Proven", "1" if (member_proven and member) else ""),
    )
    headers = {name: value for name, value in pairs if value}
    if run_ceiling is not None:
        headers[RUN_CEILING_HEADER] = run_ceiling
    if build_id is not None:
        headers[BUILD_HEADER] = build_id
    return headers


#: The organization of the session, by its CONSOLE slug (task 7058). The Console
#: compares it with its own answer, and never selects with it.
SESSION_ORG_HEADER = "X-CC-Session-Org"

#: One model call must not cost one read. A person who changes organization
#: waits this long at most.
_SESSION_ORG_TTL_SECONDS = 60.0

#: A slow directory must not hold a chat turn. A memory search has 2 seconds in
#: all, so this is shorter.
_SESSION_ORG_TIMEOUT_SECONDS = 1.0

_session_orgs: dict[str, tuple[float, str | None]] = {}


def _console_slug(org_id: str, slug: str) -> str:
    """The slug of the Console for one org of this box. The first org can have two."""
    return next((c for c, t in console_org_aliases().items() if t == org_id), slug)


async def _person_org_headers(org_id: str | None) -> dict[str, str]:
    """The header that names the org of the person row at a sign-in (task 7079).

    ``active_org_of`` cannot answer here, because the person can still be
    ``invited``. With no answer it sends no header, and the Console refuses two
    rows as before.
    """
    if not org_id:
        return {}
    try:
        from acb_auth.access import org_slug_of

        slug = await asyncio.wait_for(org_slug_of(org_id), _SESSION_ORG_TIMEOUT_SECONDS)
    except Exception as exc:
        _log.warning("console_resolve.person_org_unread", error=type(exc).__name__)
        return {}
    return {SESSION_ORG_HEADER: _console_slug(org_id, slug)} if slug else {}


async def _session_org_headers(member: str | None) -> dict[str, str]:
    """The header that names the organization where *member* works on THIS box.

    🔴 **Read from our own directory, never from the request** (R11). The two
    planes keep their own rows, so the Console compares.

    With no answer it sends no header, and the Console decides alone, as it did
    before. A directory that is down must not stop each AI call of the box.
    """
    key = (member or "").strip().lower()
    if not key:
        return {}
    now = time.monotonic()
    hit = _session_orgs.get(key)
    if hit is None or hit[0] < now:
        try:
            from acb_auth.access import active_org_of

            found = await asyncio.wait_for(
                active_org_of(key), _SESSION_ORG_TIMEOUT_SECONDS
            )
        except Exception as exc:
            _log.warning("console_resolve.session_org_unread", error=type(exc).__name__)
            return {}
        slug = None
        if found is not None:
            org_id, slug = found
            slug = _console_slug(org_id, slug)
        if len(_session_orgs) >= 10_000:
            _session_orgs.clear()
        hit = (now + _SESSION_ORG_TTL_SECONDS, slug)
        _session_orgs[key] = hit
    return {SESSION_ORG_HEADER: hit[1]} if hit[1] else {}


def _require_proven_member_on_deployment(
    kind: str, member: str | None, member_proven: bool
) -> None:
    """Refuse, locally, a deployment-key call whose member is not PROVEN.

    ⚠️ **A deployment key CANNOT resolve a tenant without the member**, and
    the Console answers 400 to say so. Refusing here turns a remote 400 that
    reads as "the Router is broken" into a local message naming the input.

    🔴 **And the member must be PROVEN (2026-09-28).** On this arm the member
    decides which organization pays. `X-CC-Member` reaches `/v1` from any
    holder of the gateway's LLM key, so an unsigned one could bill another
    tenant. Only a member `member_proof.verify_member` accepted, or one the
    run context bound as verified, may travel. The Console refuses the rest
    too (`auth.organization_from_key_or_deployment`), so neither lock alone
    carries the rule. The org arm needs no member: its key fixes the tenant.
    """
    if kind != "deployment":
        return
    if not (member or "").strip():
        raise ConsoleRouterUnavailable(
            "this box presents a deployment key, which needs the acting "
            "member to resolve a tenant, and none was supplied"
        )
    if not member_proven:
        raise ConsoleRouterUnavailable(
            "this box presents a deployment key, and the acting member is not "
            "proven; an unsigned member cannot choose the organization"
        )


async def chat_completion_on_console(
    payload: dict[str, Any],
    *,
    member: str | None = None,
    #: Whether the gateway VERIFIED that member (H-73). A cap may key on it.
    member_proven: bool = False,
    agent: str | None = None,
    module_slug: str | None = None,
    run_id: str | None = None,
    #: STU-J3b-2a: ``X-CC-Build`` as the caller sent it. Not parsed here.
    build_id: str | None = None,
    #: ``X-CC-Run-Ceiling`` as the caller sent it (AUTO-8b-2b). Not parsed
    #: here. :func:`_attribution_headers` states why.
    run_ceiling: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """Serve one completion through the Console Router, on OUR provider account.

    Returns the Console's ``(status_code, body)`` for the caller to relay, and
    raises :class:`ConsoleRouterUnavailable` when no answer was produced.

    ⚠️ **``payload["model"]`` must name a TIER, not a model.** The Console 400s
    a bare model id rather than coercing it to a default (D32.7). That refusal
    is a VERDICT this function returns, never an exception it raises.

    ⚠️ **THERE IS NO RETRY, and the omission is deliberate.** Every other arm in
    this module tolerates a retry because a resolve is idempotent. A completion
    is not: the Console meters and CHARGES on the way through, so blindly
    retrying a request that actually succeeded bills the customer twice for one
    answer. An outage fails closed and hands the decision to the caller.
    """
    if not router_is_wired():
        # Ship-dark: an unwired box has no Router to call. Slice 3's flag also
        # guards this, and this is the same guarantee one layer down.
        raise ConsoleRouterUnavailable("unwired")

    settings = get_settings()
    base = settings.customer_console_url.strip().rstrip("/")
    # 🔴 **The credential is CHOSEN, never assumed to be the org key** (H-152).
    # `router_credential` states why the org key still wins a tie.
    chosen = router_credential()
    if chosen is None:  # pragma: no cover - `router_is_wired` guards above
        raise ConsoleRouterUnavailable("unwired")
    kind, key = chosen

    # ⚠️ **A deployment key CANNOT resolve a tenant without the member**, and
    # the Console answers 400 to say so. Refusing here instead turns a remote
    # 400 that reads as "the Router is broken" into a local message naming the
    # one missing input. The org arm needs no member — its organization is a
    # property of the credential — so this is asked of one arm only.
    _require_proven_member_on_deployment(kind, member, member_proven)

    headers = {"Authorization": f"Bearer {key}"}
    headers.update(
        _attribution_headers(
            member=member, agent=agent, module_slug=module_slug, run_id=run_id,
            member_proven=member_proven, run_ceiling=run_ceiling, build_id=build_id,
        )
    )
    if kind == "deployment":
        headers.update(await _session_org_headers(member))

    try:
        client = _new_http_client(_ROUTER_TIMEOUT_SECONDS)
        async with client:
            response = await client.post(
                f"{base}/v1/chat/completions", headers=headers, json=payload
            )
    except Exception as exc:
        raise ConsoleRouterUnavailable(str(exc)[:200]) from exc

    # The verdict-vs-outage line, with ONE carve-out from the seat arm's rule.
    # 501 is a 5xx and is nonetheless an ANSWER: the Router saying CP-4b is
    # unbuilt so streaming is refused. Folding it into the outage branch would
    # report an unreachable Console to somebody whose real problem is that they
    # asked for a stream.
    status = response.status_code
    if status != _ROUTER_NOT_IMPLEMENTED and (
        status >= 500 or status in (401, 408, 429)
    ):
        raise ConsoleRouterUnavailable(f"HTTP {status}")

    try:
        body = response.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    return status, body


# ── The tier window read (task 5883) ────────────────────────────────────────
#
# The box asks the Router for the live chat chain of each tier and the least
# window over it. `acb_llm.model_limits` is the one reader, through
# `acb_llm.routed.router_tier_windows`. The same credential as the chat hop
# (`router_credential`), and no member: the answer names no organization.

#: The Console door of the tier windows. The same text as
#: ``customer_console.main.TIER_WINDOWS_DOOR``.
TIER_WINDOWS_DOOR = "/v1/tiers/windows"

#: A tier slug is short and plain, as the Console's `tier_catalog` writes it.
_TIER_SLUG = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,63}$")


def _tier_window_row(raw: Any) -> dict[str, Any] | None:
    """One checked tier row, or None. A window must be a positive integer."""
    if not isinstance(raw, dict):
        return None
    window = raw.get("context_window")
    output = raw.get("max_output")
    models = raw.get("models")
    if not isinstance(window, int) or isinstance(window, bool) or window <= 0:
        return None
    if not (isinstance(output, int) and not isinstance(output, bool) and output > 0):
        output = None
    if not isinstance(models, list) or not all(isinstance(m, str) for m in models):
        models = []
    unprofiled = raw.get("unprofiled")
    if not isinstance(unprofiled, list) or not all(isinstance(m, str) for m in unprofiled):
        unprofiled = []
    return {
        "context_window": window,
        "max_output": output,
        "models": list(models),
        "partial": raw.get("partial") is True,
        "unprofiled": list(unprofiled),
    }


async def router_tier_windows_on_console(
    timeout: float = _HTTP_TIMEOUT_SECONDS,
) -> dict[str, dict[str, Any]]:
    """Read ``{tier: {context_window, max_output, models, partial, unprofiled}}``.

    Raises :class:`ConsoleRouterUnavailable` on an unwired box, a transport
    fault, or any status other than 200. A row with no positive window is
    dropped. It sends the Router credential and no member, and it bills
    nothing.
    """
    chosen = router_credential()
    if chosen is None:
        raise ConsoleRouterUnavailable("unwired")
    _kind, key = chosen
    status, body = await _post_deployment_door(
        TIER_WINDOWS_DOOR, {}, unavailable=ConsoleRouterUnavailable,
        key=key, timeout=timeout,
    )
    if status != 200:
        raise ConsoleRouterUnavailable(f"HTTP {status}")
    tiers = body.get("tiers")
    if not isinstance(tiers, dict):
        raise ConsoleRouterUnavailable("a body with no tiers map")
    out: dict[str, dict[str, Any]] = {}
    for tier, raw in tiers.items():
        if not isinstance(tier, str) or not _TIER_SLUG.match(tier):
            continue
        row = _tier_window_row(raw)
        if row is not None:
            out[tier] = row
    return out


#: A decision is not a completion. The vendor states 70 to 500 ms end to end,
#: and the caller holds a fallback path (§6A.14 adoption rule 3). So a slow
#: decision should give up soon and let the caller take its old path. The
#: 120s completion bound would pin a worker for two minutes on a call whose
#: whole point is speed. ⚠️ The Console may still meter an answer we abandon.
#: There is no retry, so that is one charge at most.
_DECIDE_TIMEOUT_SECONDS = 10.0


async def decide_on_console(
    payload: dict[str, Any],
    *,
    member: str | None = None,
    #: Whether the gateway VERIFIED that member (H-73). A cap may key on it.
    member_proven: bool = False,
    agent: str | None = None,
    module_slug: str | None = None,
    run_id: str | None = None,
    #: STU-J3b-2a: ``X-CC-Build`` as the caller sent it. Not parsed here.
    build_id: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """Ask the Console's ``POST /v1/decide`` door one set of typed questions.

    WS-31 CP-13c (§6A.14, D75). ``payload`` is OUR wire body:
    ``{"tier": "tier-decide", "state": ..., "questions": {...}}``.

    Returns the Console's ``(status_code, body)``, and raises
    :class:`ConsoleRouterUnavailable` when no answer was produced. The line
    between the two is the one :func:`chat_completion_on_console` draws, with
    ONE difference: there is no 501 carve-out. That carve-out exists for a
    refused stream, and a decision never streams, so every 5xx is an outage.

    🔴 **The credential path is the chat client's, exactly.** The same
    :func:`router_is_wired` gate, the same :func:`router_credential` pick and
    the same :func:`_attribution_headers`. A second credential picker here
    would be the second Console client this module forbids.

    ⚠️ **THERE IS NO RETRY**, for the chat client's reason. The Console meters
    and CHARGES a decision on the way through.

    ⚠️ **The Console is the ONE validator of clause 13's limits.** This
    function checks none of them, and :mod:`acb_llm.decide` copies none. A
    breach comes back as a 400 verdict that names the rule.
    """
    if not router_is_wired():
        raise ConsoleRouterUnavailable("unwired")

    settings = get_settings()
    base = settings.customer_console_url.strip().rstrip("/")
    # 🔴 **The credential is CHOSEN, never assumed to be the org key** (H-152).
    chosen = router_credential()
    if chosen is None:  # pragma: no cover - `router_is_wired` guards above
        raise ConsoleRouterUnavailable("unwired")
    kind, key = chosen

    # ⚠️ The same local refusal the chat client makes. A deployment key cannot
    # resolve a tenant without the member, and the Console answers 400 to say
    # so. Refusing here costs no request and names the missing input.
    _require_proven_member_on_deployment(kind, member, member_proven)

    headers = {"Authorization": f"Bearer {key}"}
    headers.update(
        _attribution_headers(
            member=member, agent=agent, module_slug=module_slug, run_id=run_id,
            member_proven=member_proven, build_id=build_id,
        )
    )
    if kind == "deployment":
        headers.update(await _session_org_headers(member))

    try:
        client = _new_http_client(_DECIDE_TIMEOUT_SECONDS)
        async with client:
            response = await client.post(
                f"{base}/v1/decide", headers=headers, json=payload
            )
    except Exception as exc:
        raise ConsoleRouterUnavailable(str(exc)[:200]) from exc

    status = response.status_code
    if status >= 500 or status in (401, 408, 429):
        raise ConsoleRouterUnavailable(f"HTTP {status}")

    try:
        body = response.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    return status, body


async def embeddings_on_console(
    payload: dict[str, Any],
    *,
    timeout: float,
    member: str | None = None,
    #: Whether the gateway VERIFIED that member (H-73). A cap may key on it.
    member_proven: bool = False,
    agent: str | None = None,
    module_slug: str | None = None,
    run_id: str | None = None,
    #: STU-J3b-2a: ``X-CC-Build`` as the caller sent it. Not parsed here.
    build_id: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """Ask the Console's ``POST /v1/embeddings`` door for vectors.

    WS-31 CP-EMB (``customer_console.md`` §6A.16). ``payload`` is the
    OpenAI-shaped body: ``{"model": "tier-embed", "input": [...]}``.

    Returns the Console's ``(status_code, body)``, and raises
    :class:`ConsoleRouterUnavailable` when no answer was produced. The line
    between the two is the one :func:`decide_on_console` draws: every 5xx,
    401, 408 and 429 is an outage, because an embedding never streams.

    🔴 **The credential path is the chat client's, exactly.** The same
    :func:`router_is_wired` gate, the same :func:`router_credential` pick
    and the same :func:`_attribution_headers`. A second credential picker
    here would be the second Console client this module forbids.

    ⚠️ **``timeout`` is the CALLER's.** A search embeds its words inside a
    short bound and an index write takes longer. There is no retry, so one
    request is one meter row at most.
    """
    if not router_is_wired():
        raise ConsoleRouterUnavailable("unwired")

    settings = get_settings()
    base = settings.customer_console_url.strip().rstrip("/")
    chosen = router_credential()
    if chosen is None:  # pragma: no cover - `router_is_wired` guards above
        raise ConsoleRouterUnavailable("unwired")
    kind, key = chosen

    # The same local refusal the chat and decide clients make.
    _require_proven_member_on_deployment(kind, member, member_proven)

    headers = {"Authorization": f"Bearer {key}"}
    headers.update(
        _attribution_headers(
            member=member, agent=agent, module_slug=module_slug, run_id=run_id,
            member_proven=member_proven, build_id=build_id,
        )
    )
    if kind == "deployment":
        headers.update(await _session_org_headers(member))

    try:
        client = _new_http_client(timeout)
        async with client:
            response = await client.post(
                f"{base}/v1/embeddings", headers=headers, json=payload
            )
    except Exception as exc:
        raise ConsoleRouterUnavailable(str(exc)[:200]) from exc

    status = response.status_code
    if status >= 500 or status in (401, 408, 429):
        raise ConsoleRouterUnavailable(f"HTTP {status}")

    try:
        body = response.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    return status, body


#: The ONE tier that names a picture (`016_tier_task.sql` binds it to the
#: `image` task). The door bills one unit for each picture that it returns.
IMAGE_TIER = "tier-image"

#: The Console's worst case for one picture (PR 4187 review P2-2). Its image
#: door (``customer_console/main.py`` ``images_generations``) calls each step
#: of its chain with ``"timeout": 120`` and ``"num_retries": 1``, so a step
#: tries twice. A chain holds at most ``router.MAX_CHAIN_ATTEMPTS`` steps, 3.
#: ``test_studio_logo.py`` reads the three numbers from the Console code.
CONSOLE_IMAGE_STEPS = 3
CONSOLE_IMAGE_TRIES_PER_STEP = 2
CONSOLE_IMAGE_STEP_SECONDS = 120.0
#: The bound of this client is LONGER than the Console's worst case, 3 x 2 x
#: 120 s = 720 s, with 30 s for the door. A shorter bound gives up while the
#: Console can still bill the picture, and a retry then bills a second one.
IMAGES_TIMEOUT_SECONDS = (
    CONSOLE_IMAGE_STEPS * CONSOLE_IMAGE_TRIES_PER_STEP * CONSOLE_IMAGE_STEP_SECONDS + 30.0)


async def images_on_console(
    payload: dict[str, Any],
    *,
    member: str | None = None,
    #: Whether the gateway VERIFIED that member (H-73). A cap may key on it.
    member_proven: bool = False,
    agent: str | None = None,
    module_slug: str | None = None,
    run_id: str | None = None,
    #: STU-J3b-2a: ``X-CC-Build`` as the caller sent it. Not parsed here.
    build_id: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """Ask the Console's ``POST /v1/images/generations`` door for a picture.

    STU-LOGO (task 5588). ``payload`` is ``{"model": "tier-image", "prompt":
    ..., "n": 1}``. The door refuses any other field (``extra="forbid"``), and
    in particular a ``size``, so the caller sends none.

    Returns the Console's ``(status_code, body)``, and raises
    :class:`ConsoleRouterUnavailable` when no answer was produced. The line
    between the two is the one :func:`embeddings_on_console` draws.

    🔴 **The credential path is the chat client's, exactly.** The same
    :func:`router_is_wired` gate, the same :func:`router_credential` pick and
    the same :func:`_attribution_headers`. A second credential picker here
    would be the second Console client this module forbids.

    ⚠️ **THERE IS NO RETRY.** The Console CHARGES each picture that it
    returns, so a blind retry of a request that succeeded bills twice.
    """
    if not router_is_wired():
        raise ConsoleRouterUnavailable("unwired")

    settings = get_settings()
    base = settings.customer_console_url.strip().rstrip("/")
    chosen = router_credential()
    if chosen is None:  # pragma: no cover - `router_is_wired` guards above
        raise ConsoleRouterUnavailable("unwired")
    kind, key = chosen

    # The same local refusal the chat and decide clients make.
    _require_proven_member_on_deployment(kind, member, member_proven)

    headers = {"Authorization": f"Bearer {key}"}
    headers.update(
        _attribution_headers(
            member=member, agent=agent, module_slug=module_slug, run_id=run_id,
            member_proven=member_proven, build_id=build_id,
        )
    )
    if kind == "deployment":
        headers.update(await _session_org_headers(member))

    try:
        client = _new_http_client(IMAGES_TIMEOUT_SECONDS)
        async with client:
            response = await client.post(
                f"{base}/v1/images/generations", headers=headers, json=payload
            )
    except Exception as exc:
        raise ConsoleRouterUnavailable(str(exc)[:200]) from exc

    status = response.status_code
    if status >= 500 or status in (401, 408, 429):
        raise ConsoleRouterUnavailable(f"HTTP {status}")

    try:
        body = response.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    return status, body


#: The ONE tier the chat's voice input names (`projects_ai_chat.md` §31,
#: VOX-1). The Console's `016_tier_task.sql` binds it to `transcribe`, so the
#: door declares the task and the operator's binding picks the model.
TRANSCRIBE_TIER = "tier-stt"

#: A clip is not a chat turn. The Console gives each step of the chain 120 s
#: (`main.py::audio_transcriptions`), and a 120 s clip that fails over to a
#: second step passes `_ROUTER_TIMEOUT_SECONDS`. This bound is longer, so the
#: gateway does not drop an answer that the Console has already billed. It is
#: still finite, so a wedged Console cannot hold a gateway worker for ever.
_TRANSCRIBE_TIMEOUT_SECONDS = 180.0


async def transcribe_on_console(
    audio: bytes,
    *,
    filename: str,
    content_type: str,
    member: str | None = None,
    #: Whether the gateway VERIFIED that member (H-73). A cap may key on it.
    member_proven: bool = False,
    agent: str | None = None,
    module_slug: str | None = None,
    #: STU-J3b-2a: ``X-CC-Build`` as the caller sent it. Not parsed here.
    build_id: str | None = None,
    #: VLANG-2 (task 4554): the member's own voice language, read on the
    #: server from their profile (``auto``, ``hi-IN``, ``hinglish`` and so
    #: on). None sends no field, and the door answers as before.
    language: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """Ask the Console's ``POST /v1/audio/transcriptions`` door for one transcript.

    WS-31 §6A.10a is the door, and ``projects_ai_chat.md`` §31 VOX-1 is its
    first tenant caller: the chat's mic. The body is multipart. It holds the
    field ``file``, whose name carries the extension (an OpenAI-family
    provider reads the format from it), and the form field
    ``model=tier-stt``. It never sends ``stream``: the door answers 400 to a
    truthy one. No ``run_id`` travels, because a gateway route is not a run.
    With *language* the form also holds ``language``, and the answer then holds
    ``language`` (the code that the speech service detected) and ``vendor``
    (the id of the service that served), each only when known (VLANG-3).

    Returns the Console's ``(status_code, body)`` for EVERY answer, a 5xx
    included. ⚠️ **This is the one difference from the chat client.** The
    caller maps each status to one sentence for the member, and a 503 that
    says "no provider credential" is a setup fault, not an outage. The chat
    client's rule, which turns each 5xx into "unavailable", would hide that.
    It raises :class:`ConsoleRouterUnavailable` only when no answer came: the
    box is unwired, the member is not proven on a deployment key, or the
    network failed or timed out.

    🔴 **The credential path is the chat client's, exactly.** The same
    :func:`router_is_wired` gate, the same :func:`router_credential` pick, the
    same :func:`_require_proven_member_on_deployment` refusal and the same
    :func:`_attribution_headers`. A second credential picker here would be the
    second Console client this module forbids.

    ⚠️ **THERE IS NO RETRY**, for the chat client's reason. The Console meters
    and CHARGES a transcript per minute on the way through.

    ⚠️ **The audio is held in memory only.** httpx builds the multipart body
    from ``audio``, and nothing here writes it to disk.
    """
    if not router_is_wired():
        raise ConsoleRouterUnavailable("unwired")

    settings = get_settings()
    base = settings.customer_console_url.strip().rstrip("/")
    # 🔴 **The credential is CHOSEN, never assumed to be the org key** (H-152).
    chosen = router_credential()
    if chosen is None:  # pragma: no cover - `router_is_wired` guards above
        raise ConsoleRouterUnavailable("unwired")
    kind, key = chosen

    # The same local refusal the chat, decide and embed clients make.
    _require_proven_member_on_deployment(kind, member, member_proven)

    headers = {"Authorization": f"Bearer {key}"}
    headers.update(
        _attribution_headers(
            member=member, agent=agent, module_slug=module_slug, run_id=None,
            member_proven=member_proven, build_id=build_id,
        )
    )
    if kind == "deployment":
        headers.update(await _session_org_headers(member))

    try:
        client = _new_http_client(_TRANSCRIBE_TIMEOUT_SECONDS)
        async with client:
            response = await client.post(
                f"{base}/v1/audio/transcriptions",
                headers=headers,
                data=(
                    {"model": TRANSCRIBE_TIER, "language": language}
                    if language else {"model": TRANSCRIBE_TIER}
                ),
                files={"file": (filename, audio, content_type)},
            )
    except Exception as exc:
        raise ConsoleRouterUnavailable(str(exc)[:200]) from exc

    try:
        body = response.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    return response.status_code, body


#: The yes-or-no question is one read, so a slow Console must not hold a click.
_AI_ALLOWED_TIMEOUT_SECONDS = 5.0


async def ai_allowed_on_console(
    *,
    member: str | None = None,
    member_proven: bool = False,
    agent: str | None = None,
    module_slug: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """Ask the Console's ``POST /v1/ai/allowed`` door: may this org use AI now?

    Task 6836. For a call that goes to a vendor directly, such as speech-to-text
    (``acb_stt.gate`` is the one caller). It sends no content and no org: the
    Console finds the org from the credential, or from the proven member.

    Returns ``(status_code, body)`` for EVERY answer. A 200 holds
    ``{"use_ai": true}``. It raises :class:`ConsoleRouterUnavailable` only when no
    answer came. The credential path is the chat client's, exactly. There is no
    retry, because the caller treats "no answer" as "do not spend"."""
    if not router_is_wired():
        raise ConsoleRouterUnavailable("unwired")
    base = get_settings().customer_console_url.strip().rstrip("/")
    chosen = router_credential()
    if chosen is None:  # pragma: no cover - `router_is_wired` guards above
        raise ConsoleRouterUnavailable("unwired")
    kind, key = chosen
    _require_proven_member_on_deployment(kind, member, member_proven)
    headers = {"Authorization": f"Bearer {key}"}
    headers.update(_attribution_headers(
        member=member, agent=agent, module_slug=module_slug, run_id=None,
        member_proven=member_proven,
    ))
    if kind == "deployment":
        headers.update(await _session_org_headers(member))
    try:
        async with _new_http_client(_AI_ALLOWED_TIMEOUT_SECONDS) as client:
            response = await client.post(f"{base}/v1/ai/allowed", headers=headers)
    except Exception as exc:
        raise ConsoleRouterUnavailable(str(exc)[:200]) from exc
    try:
        body = response.json()
    except Exception:
        body = {}
    return response.status_code, body if isinstance(body, dict) else {}


class ConsoleRouterVerdict(Exception):
    """The Router ANSWERED a streamed request, and the answer was not 200.

    A verdict is not an outage, and the difference decides what the caller
    does. ``ConsoleRouterUnavailable`` means no answer was produced, so the
    caller returns 502. A verdict carries the Router's own status and body —
    400 for a bare model id, 402 out of credits, 403 for the breaker — and the
    caller relays it unchanged.

    ⚠️ It exists ONLY for the streaming arm, and only because a stream has no
    other way to say it. The buffered client returns ``(status, body)`` and
    needs no exception. A streamed call must decide before the first byte,
    because after that the status line is already 200 and a refusal delivered
    inside an SSE frame is one every client renders as CONTENT.
    """

    def __init__(self, status: int, body: dict[str, Any]) -> None:
        super().__init__(f"HTTP {status}")
        self.status = status
        self.body = body


async def stream_completion_on_console(
    payload: dict[str, Any],
    *,
    member: str | None = None,
    #: Whether the gateway VERIFIED that member (H-73). A cap may key on it.
    member_proven: bool = False,
    agent: str | None = None,
    module_slug: str | None = None,
    run_id: str | None = None,
    #: STU-J3b-2a: ``X-CC-Build`` as the caller sent it. Not parsed here.
    build_id: str | None = None,
    #: ``X-CC-Run-Ceiling`` as the caller sent it (AUTO-8b-2b). Not parsed
    #: here. :func:`_attribution_headers` states why.
    run_ceiling: str | None = None,
) -> AsyncIterator[bytes]:
    """Stream one completion through the Console Router, on OUR account.

    Yields the Router's bytes as they arrive, unaltered. Raises
    :class:`ConsoleRouterVerdict` or :class:`ConsoleRouterUnavailable` **before
    the first yield**, so the caller can still choose a status code.

    ⚠️ **Chunks are relayed as `aiter_bytes` produces them, and they do NOT
    align with SSE frame boundaries.** That is deliberate. Re-framing would mean
    parsing and re-emitting, and the Console already guarantees byte-identity
    for what it was given. Bytes are bytes, so passing them through is both
    cheaper and more faithful than any repair.

    ⚠️ **THERE IS NO RETRY**, for the reason ``chat_completion_on_console``
    gives: the Console meters and CHARGES on the way through. A retried stream
    that actually succeeded bills the customer twice for one answer. This is
    worse on a stream, not better — a stream can fail after most of its frames
    have been delivered AND metered.
    """
    if not router_is_wired():
        raise ConsoleRouterUnavailable("unwired")

    settings = get_settings()
    base = settings.customer_console_url.strip().rstrip("/")
    # 🔴 **The credential is CHOSEN, never assumed to be the org key** (H-152).
    # `router_credential` states why the org key still wins a tie.
    chosen = router_credential()
    if chosen is None:  # pragma: no cover - `router_is_wired` guards above
        raise ConsoleRouterUnavailable("unwired")
    kind, key = chosen

    # ⚠️ **A deployment key CANNOT resolve a tenant without the member**, and
    # the Console answers 400 to say so. Refusing here instead turns a remote
    # 400 that reads as "the Router is broken" into a local message naming the
    # one missing input. The org arm needs no member — its organization is a
    # property of the credential — so this is asked of one arm only.
    _require_proven_member_on_deployment(kind, member, member_proven)
    headers = {"Authorization": f"Bearer {key}"}
    headers.update(
        _attribution_headers(
            member=member, agent=agent, module_slug=module_slug, run_id=run_id,
            member_proven=member_proven, run_ceiling=run_ceiling, build_id=build_id,
        )
    )
    if kind == "deployment":
        headers.update(await _session_org_headers(member))

    try:
        client = _new_http_client(_ROUTER_TIMEOUT_SECONDS)
        async with client, client.stream(
            "POST", f"{base}/v1/chat/completions",
            headers=headers, json=payload,
        ) as response:
            status = response.status_code
            if status != 200:
                raw = await response.aread()
                body = _json_object(raw)
                # The verdict-vs-outage line, with the SAME 501 carve-out
                # the buffered arm makes. A Console too old to stream still
                # answers 501, and reporting that as "unreachable" would
                # send somebody hunting a network fault. 501 here means
                # "deploy CP-4b", which is a sentence worth relaying.
                if status != _ROUTER_NOT_IMPLEMENTED and (
                    status >= 500 or status in (401, 408, 429)
                ):
                    raise ConsoleRouterUnavailable(f"HTTP {status}")
                raise ConsoleRouterVerdict(status, body)

            async for chunk in response.aiter_bytes():
                yield chunk
    except (ConsoleRouterUnavailable, ConsoleRouterVerdict):
        raise
    except Exception as exc:
        # ⚠️ This also catches a failure MID-stream, after bytes have gone. The
        # caller cannot change the status by then, and that is honest: the
        # connection breaks rather than ending in a tidy `[DONE]` that would
        # claim a complete answer.
        raise ConsoleRouterUnavailable(str(exc)[:200]) from exc


def _json_object(raw: bytes) -> dict[str, Any]:
    """Parse a body we intend to relay. Never raises, always a dict."""
    try:
        parsed = json.loads(raw)
    except Exception:
        return {}
    return parsed if isinstance(parsed, dict) else {}
