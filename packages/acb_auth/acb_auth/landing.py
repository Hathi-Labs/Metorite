"""The landing decision at sign-in: one function decides where a person lands.

Spec: ``project-docs/specs/signin_and_joining.md`` §3.0 and §4.1 (SGN-1, task
6614). ``POST /signin/resolve`` is the ONE caller, and it calls only for a
request that carries the landing claims, with ``SIGNIN_LANDING_ENABLED`` on.

Two steps, in this order:

1. **The tenant step.** ``access.read_person_row`` reads the person row.
2. **The seat step.** ``console_resolve.resolve_for_signin`` asks the Console.
   It allocates a seat, so it runs only for a proved address. It does not run
   for a row that reads paused or removed. A lost shadow row hides that state,
   so the step can then run. It still opens no company (spec §4.1).

The cases of §3.0, and what each one gives:

=====  ==========================  =======================================
Case   The person                  The landing
=====  ==========================  =======================================
0      no proof of the address     refuse
1      active row, seat            the company opens
2      invited row, seat           the row becomes active, the company opens
3      active or invited, no seat  refuse, the row does not change. "No seat"
                                   is a 409, or an answer that gave none. The
                                   409 gives ``seat-waiting`` for an org in
                                   ``SEAT_WAITING_ORGS`` (SGN-7)
4      suspended row               a session with no company, no seat step
5      removed row                 a session with no company, no seat step
7      no row, sign-up open        a session with no company
8      no row, sign-up closed      a session with no company
=====  ==========================  =======================================

Case 6 (join by domain) has no answer of its own here. The person gets case 7 or
8, and ``POST /signin/companies`` reads the list of case 6 after it (SGN-4d-1).
For such a person ``Landing.may_join`` is True. ``POST /signin/join`` (SGN-4c,
``gateway/routes/signin_join.py``) reads it, writes the ``invited`` row, and asks
for the landing again. The person is then case 2 or 3, so the join has no seat
step and no promotion of its own. A session with no company opens nothing: the
gateway gates each request on the person row.

Each doubt refuses. A read that failed is never "no row".

Fences: ``tests/unit/test_signin_landing_r8.py`` (R8),
``tests/unit/test_console_dependency_boundary.py`` (the importer list),
``tests/unit/test_domain_join_r8.py`` (R8, the join).
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

from acb_common import get_logger, get_settings

from acb_auth.access import (
    PersonReadFailed,
    PersonRow,
    gate_opens,
    promote_invited_member,
    read_person_row,
)
from acb_auth.console_resolve import (
    CONSOLE_UNAVAILABLE,
    SEAT_WAITING,
    ResolveDecision,
    is_wired,
    resolve_for_signin,
)
from acb_auth.domain_join import finish_join
from acb_auth.seat_waiting import clear_waiting, record_waiting, seat_waiting_allowed

__all__ = [
    "LANDING_OFF",
    "Landing",
    "LandingCase",
    "SignInClaims",
    "landing_is_on",
    "proof_refusal",
    "resolve_landing",
]

_log = get_logger("acb_auth.landing")

#: The ``landing`` word of a gateway whose flag is off. The control plane then
#: runs its old path (reading A1). ``src/lib/signinClaims.ts`` holds the twin.
LANDING_OFF = "off"

#: The ``?error=`` codes of a refused proof. ``signin/errorCopy.ts`` holds the
#: copy of each, and the control plane's own checks use the same two.
_GOOGLE_UNPROVED = "EmailUnverified"
_ENTRA_UNPROVED = "EntraDomainUnverified"

#: The provider ids of ``src/auth.ts``.
_GOOGLE = "google"
_ENTRA = "microsoft-entra-id"
_EMAIL_CODE = "resend"


class LandingCase(StrEnum):
    """Which case of §3.0 matched. It goes to the log and to the caller."""

    UNPROVED = "unproved"
    OPEN = "open"
    REFUSED = "refused"
    PAUSED = "paused"
    LEFT = "left"
    NEW_COMPANY = "new-company"
    NO_COMPANY = "no-company"


@dataclass(frozen=True)
class SignInClaims:
    """What the control plane says that the provider said.

    The two proofs are ``object`` on purpose. Only a boolean ``True`` counts,
    so a string ``"true"`` or a 1 is a claim that we cannot read.
    """

    provider: object = None
    email_verified: object = None
    xms_edov: object = None


@dataclass(frozen=True)
class Landing:
    """The answer. ``code`` is None exactly when ``admit`` is True."""

    case: LandingCase
    admit: bool
    code: str | None = None
    source: str = ""
    #: True for case 7 alone. The control plane admits on ``admit`` and never
    #: on this, so a refusal can never open the sign-up funnel.
    signup_eligible: bool = False
    #: True when the person holds no row, the address is proved, and the Console
    #: lists no company for it. Only such a person can join by the domain
    #: (SGN-4c). A person with a company on EITHER plane is never one.
    may_join: bool = False
    #: True for a refused MEMBER whom the Console lists in no company. A press on
    #: **Join** reads it (``signin_join.settle``). No caller admits on it.
    unlisted: bool = False


def landing_is_on() -> bool:
    """The gateway's one reader of ``SIGNIN_LANDING_ENABLED``. Exactly "true"."""
    return get_settings().signin_landing_enabled == "true"


def proof_refusal(claims: SignInClaims) -> str | None:
    """The refusal code of a sign-in with no proof of the address, or None.

    The ``verified_address`` mode of §4.3. It reads no setting, so the two older
    variables of the control plane cannot weaken it. A missing or an unknown
    provider is not a proof. The email code is a proof because the control plane
    calls only after the code matched, and never at "send me a code".
    """
    if claims.provider == _GOOGLE:
        return None if claims.email_verified is True else _GOOGLE_UNPROVED
    if claims.provider == _ENTRA:
        return None if claims.xms_edov is True else _ENTRA_UNPROVED
    if claims.provider == _EMAIL_CODE:
        return None
    return CONSOLE_UNAVAILABLE


def _refused(code: str | None, source: str) -> Landing:
    return Landing(
        LandingCase.REFUSED, admit=False, code=code or CONSOLE_UNAVAILABLE, source=source,
    )


def _nobody(no_org_listed: bool) -> Landing:
    """Cases 7 and 8: a person with no row. *no_org_listed* is the Console's word."""
    signup = no_org_listed and get_settings().self_serve_signup_enabled == "true"
    return Landing(
        LandingCase.NEW_COMPANY if signup else LandingCase.NO_COMPANY,
        admit=True, source="no-row", signup_eligible=signup, may_join=no_org_listed,
    )


async def _refused_member(
    email: str, person: PersonRow, decision: ResolveDecision
) -> Landing:
    """The refusal of a member whom the Console did not admit (case 3).

    🔴 The waiting card says that the admin can see the person. So the row comes
    first, and with no row the honest answer is an outage (SGN-7).
    """
    if decision.code == SEAT_WAITING and not await record_waiting(
        email=email, org_id=person.org_id,
    ):
        return _refused(CONSOLE_UNAVAILABLE, "waiting-write-failed")
    return replace(
        _refused(decision.code, decision.source), unlisted=decision.signup_eligible)


async def _seat_step(
    email: str, display_name: str, person: PersonRow, *, finish: bool
) -> ResolveDecision | Landing:
    """Ask the Console for the seat of a member. A ``Landing`` is a refusal.

    It also finishes a join by domain that the Console did not hear (§10 risk 9).
    ``signup_eligible`` is the one answer "the Console lists no company". For a
    person with an ``invited`` row that is a lockout, unless a join wrote the
    row. A refusal of the door keeps the older answer. An outage, and a company
    that the Console does not know YET, say "try later" and never "refused".
    """
    async def ask() -> ResolveDecision:
        # SGN-7. The org is the org of the person row, never request input.
        return await resolve_for_signin(
            email, display_name, tenant_org_id=person.org_id, require_seat=True,
            tell_seat_cap=seat_waiting_allowed(person.org_id),
        )

    decision = await ask()
    if not finish or not decision.signup_eligible or person.status != "invited":
        return decision
    told = await finish_join(email, person.org_id)
    if told is not None and told.outcome in ("added", "already"):
        # The Console lists the person now, so ask for the seat again, once.
        return await ask()
    if told is not None and told.reason in ("no_answer", "unknown_org"):
        return _refused(CONSOLE_UNAVAILABLE, "join-unfinished")
    return decision


async def _made_active(email: str, person: PersonRow) -> bool:
    """Is the admitted person active on both tables that a request reads?

    It promotes an invited row. It also promotes for an active row whose shadow
    stayed behind, because the promotion moves the shadow too, and one failed
    mirror would lock that member out for ever. It leaves a member alone whom
    the gate already lets in. The promotion never raises and returns nothing,
    so both tables are read again after it.
    """
    if person.status == "active" and await gate_opens(email, person.org_id):
        return True
    await promote_invited_member(email=email)
    now = await read_person_row(email)
    if now is None or now.org_id != person.org_id or now.status != "active":
        return False
    return await gate_opens(email, person.org_id)


async def resolve_landing(
    email: str, display_name: str = "", *, claims: SignInClaims,
    finish: bool = True,
) -> Landing:
    """Decide where a person who completes a sign-in lands.

    Args:
        email: the address of the authenticated context, never of a body (R11).
        display_name: a label. It decides nothing.
        claims: the proof of the address.
        finish: may this call finish a join that the Console did not hear? The
            press on **Join** passes False for its second call, because it called
            the door itself. So one request never calls the door twice.
    """
    unproved = proof_refusal(claims)
    if unproved is not None:
        return Landing(LandingCase.UNPROVED, admit=False, code=unproved, source="proof")

    wired = is_wired()
    if not wired and get_settings().acb_env != "dev":
        # F5: a box that lost its Console key admits nobody, in each case. Only
        # a dev box lets the tenant step decide alone.
        _log.error(
            "signin.landing_unwired",
            detail=(
                "CUSTOMER_CONSOLE_URL and CUSTOMER_CONSOLE_DEPLOYMENT_KEY are "
                "not both set, and ACB_ENV is not dev. Each sign-in is refused."
            ),
        )
        return _refused(CONSOLE_UNAVAILABLE, "unwired")

    try:
        person = await read_person_row(email)
        no_org_listed = True
        if person is None and wired:
            # The lifecycle refusals hold for this person too (reading A3). The
            # resolve also repairs a lost shadow row, so read again after it:
            # "no shadow row" is not proof of "no person".
            first = await resolve_for_signin(email, display_name, require_seat=True)
            if not first.admit and not first.signup_eligible:
                return _refused(first.code, first.source)
            no_org_listed = first.signup_eligible
            person = await read_person_row(email)

        if person is None:
            return _nobody(no_org_listed)

        # Cases 4 and 5 (reading A2): a session with no company, and no seat step.
        if person.status == "suspended":
            return Landing(LandingCase.PAUSED, admit=True, source="tenant-row")
        if person.status == "removed":
            return Landing(LandingCase.LEFT, admit=True, source="tenant-row")
        if person.status not in ("active", "invited"):
            _log.error("signin.landing_unknown_status", org=person.org_id)
            return _refused(CONSOLE_UNAVAILABLE, "unknown-status")

        source = "tenant-row"
        if wired:
            decision = await _seat_step(email, display_name, person, finish=finish)
            if isinstance(decision, Landing):
                return decision
            if not decision.admit:
                # 🔴 ``signup_eligible`` stays False here. The Console may list
                # no org for a person who holds a tenant row. An org-less
                # session would then open the company with no seat, because the
                # gateway gates on the tenant row only.
                return await _refused_member(email, person, decision)
            source = decision.source

        if not await _made_active(email, person):
            _log.error("signin.landing_promotion_failed", org=person.org_id)
            return _refused(CONSOLE_UNAVAILABLE, "promotion-failed")
        if seat_waiting_allowed(person.org_id):
            await clear_waiting(email=email, org_id=person.org_id)
        return Landing(LandingCase.OPEN, admit=True, source=source)
    except PersonReadFailed as exc:
        _log.error("signin.landing_read_failed", error=str(exc)[:200])
        return _refused(CONSOLE_UNAVAILABLE, "tenant-read-failed")
