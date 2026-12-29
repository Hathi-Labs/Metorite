"""POST /signin/resolve — the ONE place the product asks the registry.

Spec: ``project-docs/specs/customer_console.md`` §6 CP-2b clause 11 · §6(e) ·
§6(g) hop 3 · ``user_management_contract.md`` R11 · D32.4.

A sign-in is COMPLETING for this address; may it? The BFF's ``signIn`` callback
calls this before a session exists and turns the answer into an admit or a
refusal with honest copy.

## Why this route exists at all, instead of hanging the call off the auth path

``acb_auth.deps._with_resolved_access`` runs on **every authenticated request**,
and the email it carries is an ``X-User-Email`` the internal Bearer is trusted
to assert. Hang a **seat-allocating** call there and the seat cap becomes
farmable: internal token ⇒ resolve any address you like ⇒ burn a paying
customer's cap to 409 ⇒ their staff cannot sign in, and the customer's remedy is
to buy seats they did not need. So the resolve fires from exactly one site — the
completion of a sign-in — and ``_with_resolved_access`` keeps doing precisely
what it does today and gains nothing.

🔓 **Named accepted risk, pre-existing and NOT inherited silently — and it is
ONE credential, not two.** This route sits behind the app-wide
``require_authenticated``, which accepts the internal Bearer plus an
``X-User-Email`` of the caller's choosing and trusts it by design (*"whoever
holds the internal token can already assert any X-User-Email, so a narrower set
would be theatre"*, ``deps.py``). So the honest statement is: **a holder of the
INTERNAL TOKEN ALONE can drive resolve for arbitrary addresses, using this
box's own deployment key.** The attacker never needs the ``cc_depl_`` key; the
box presents it for them. Clause 11 reduces the surface from *every
authenticated request* to *one call site*; it does not remove it, and nothing
here does. The residual is bounded by seat idempotence — a second resolve for
the same address allocates nothing — so the cost is one seat per DISTINCT
address. **The gate that NARROWS it is §4.3's ``GATEWAY_INTERNAL_TOKEN`` /
``LITELLM_MASTER_KEY`` split (work_plan §6, §8 gate 1); today one secret opens
both doors.** Accepted, named, and unchanged by this ticket.

## Not in PUBLIC_ROUTES, deliberately

Authentication here is by construction — ``FastAPI(dependencies=[…])`` covers
every route including tomorrow's — and adding an entry to ``PUBLIC_ROUTES`` to
"make it reachable" is forbidden by name (root ``AGENTS.md`` constraint 10).
The BFF reaches it with the internal bearer, which it already holds.

## The landing (SGN-1, ``signin_and_joining.md`` §4.1)

A request that carries ``landing`` asks for the landing decision, and
``acb_auth.landing.resolve_landing`` answers it. A request without it gets the
older answer, unchanged. The gateway trusts the claims because it trusts the
bearer, so no control-plane route may pass a browser body here. Fence:
``workbench/control_plane/src/lib/signinClaims.test.ts``.

## The join by a mail domain (SGN-4c, §4.4)

``POST /signin/join`` is the press on **Join**. It completes the same sign-in, so
it takes the same proof and asks the same landing, before the write and after it.
``signin_join.py`` holds the write. It answers 404 with either flag off.

## The list of the join screen (SGN-4d-1, §3.2)

``POST /signin/companies`` decides case 6 of §3.0 at each read. It takes the
proof and the session address, and it names the companies that the person can
join. 🔴 The ROUTE is a read: no seat, no promotion and no write on either plane.
So it never asks the landing, and never asks ``resolve_for_signin``.

⚠️ The sign-in dependency of the app runs before each route, and it is older. For
a stranger it can still file one pending ``access_request`` row, the knock
(``acb_auth.access``, ``colleague_onboarding.md`` §6).

One file of the workbench calls both routes: ``src/lib/signinJoin.ts``.
"""

from __future__ import annotations

from typing import Annotated, Any

from acb_auth import UserContext, get_current_user
from acb_auth.access import (
    companies_open_to_domain,
    promote_invited_member,
    read_person_row,
)
from acb_auth.console_resolve import (
    CONSOLE_UNAVAILABLE,
    is_wired,
    person_is_listed_on_console,
    resolve_for_signin,
)
from acb_auth.domain_join import joinable_address
from acb_auth.landing import (
    LANDING_OFF,
    SignInClaims,
    landing_is_on,
    proof_refusal,
    resolve_landing,
)
from acb_common import get_logger, get_settings
from acb_common.domain_join_flag import domain_join_orgs
from fastapi import APIRouter, Depends, HTTPException
from gateway.routes import signin_join
from pydantic import BaseModel, ConfigDict, Field

_log = get_logger("gateway.signin")

router = APIRouter(prefix="/signin", tags=["signin"])


class LandingClaims(BaseModel):
    """The proof of the address, as the identity provider gave it.

    It carries claims, never an address and never an org. The two proofs are
    ``Any``, so a value that is not a boolean reaches ``proof_refusal`` and
    reads as "not proved". Pydantic must not turn ``"true"`` into True.
    """

    provider: Any = None
    email_verified: Any = None
    xms_edov: Any = None


class SignInResolveRequest(BaseModel):
    """What the caller may say, which is deliberately almost nothing.

    ⚠️ **No ``email`` and no org.** The address comes from the authenticated
    context (``X-User-Email``, established by the caller that verified it with
    the IdP), never from the body — R11, and the same reason the Customer
    Console refuses a deployment key that names an ``org_slug``. ``display_name``
    is a LABEL for the projection: not an identity, not a tenant, and nothing
    branches on it.
    """

    display_name: str = Field(default="", max_length=200)
    #: Present only on a landing call. It is also the marker of one.
    landing: LandingClaims | None = None


class JoinRequest(BaseModel):
    """What the press on **Join** may say. ``extra="forbid"`` refuses an address,
    a domain, a role and a status.

    ⚠️ ``company`` is a CHOICE and not an assertion. The server computes the list
    of companies again from the session address, and it takes the choice only when
    it is on that list (contract R11, the second corollary).
    """

    model_config = ConfigDict(extra="forbid")

    company: str = Field(min_length=1, max_length=64)
    display_name: str = Field(default="", max_length=200)
    landing: LandingClaims


class CompaniesRequest(BaseModel):
    """What the list may say: the proof of the address, and nothing else."""

    model_config = ConfigDict(extra="forbid")

    landing: LandingClaims


def _claims(said: LandingClaims) -> SignInClaims:
    return SignInClaims(said.provider, said.email_verified, said.xms_edov)


def _joiner(user: UserContext | None) -> str:
    """The address of the person who asks to join, or the refusal of the request."""
    if not landing_is_on() or not domain_join_orgs():
        raise HTTPException(status_code=404, detail="Not Found")
    if user is None or not user.email or user.agent or user.sandbox or user.run_agent:
        raise HTTPException(status_code=403, detail="Only a person joins a company.")
    return user.email


async def _land(req: SignInResolveRequest, claims: LandingClaims, email: str) -> dict[str, Any]:
    """The answer of a landing call. ``landing`` names the case, or ``off``.

    With the flag off, this makes no Console call and no write. The control
    plane reads ``off`` and runs its old path, so sign-in does not change.
    """
    if not landing_is_on():
        return {
            "admit": False,
            "code": CONSOLE_UNAVAILABLE,
            "source": "landing-off",
            "signup_eligible": False,
            "landing": LANDING_OFF,
        }
    landing = await resolve_landing(
        email,
        req.display_name,
        claims=_claims(claims),
    )
    line = _log.info if landing.admit else _log.warning
    line("signin.landed", case=landing.case.value, code=landing.code, source=landing.source)
    return {
        "admit": landing.admit,
        "code": landing.code,
        "source": landing.source,
        "signup_eligible": landing.signup_eligible,
        "landing": landing.case.value,
    }


@router.post("/resolve")
async def resolve_sign_in(
    req: SignInResolveRequest | None = None,
    user: Annotated[UserContext, Depends(get_current_user)] = None,  # type: ignore[assignment]
) -> dict[str, Any]:
    """Answer *admit* or *refuse with a code* for the person signing in.

    Always 200: the refusal is the ANSWER, not an error. A 4xx here would make
    "the Console says no" indistinguishable from "the route is broken" at the
    one call site whose whole job is telling those two apart, and the caller
    would render the wrong copy for both.

    ⚠️ **Reaching this route AT ALL means somebody declared the box wired, so an
    unwired box refuses here rather than admitting.** *(Repair of finding F5,
    independent review 2026-08-18 — a P0.)* ``resolve_for_signin`` fails **open**
    when ``is_wired()`` is false, and that is correct *for the module*: it is
    what "ships dark" means for a deployment nobody configured. It is wrong for
    this route, because the two switches sit in **different containers with
    different env files** — Next's ``CUSTOMER_CONSOLE_RESOLVE_ENABLED`` and the
    gateway's ``CUSTOMER_CONSOLE_URL`` / ``CUSTOMER_CONSOLE_DEPLOYMENT_KEY``. An
    owner who flips the Next flag on a gateway whose env is empty would
    otherwise have every sign-in admitted with no seat allocated, nothing asked
    and, because the line below only fires on a refusal, **no log signal at
    all**. §6(g) and ``auth.ts`` both promise the opposite in as many words;
    this is where the promise is kept. Ship-dark is untouched — with the flag
    off the BFF never calls this route.

    Fence: ``tests/unit/test_signin_resolve_route.py``.
    """
    if req is not None and req.landing is not None:
        return await _land(req, req.landing, (user.email or "") if user else "")

    if not is_wired():
        _log.error(
            "signin.resolve_unwired",
            detail=(
                "somebody asked this box to resolve a sign-in, so somebody "
                "declared it wired — but CUSTOMER_CONSOLE_URL and "
                "CUSTOMER_CONSOLE_DEPLOYMENT_KEY are not both set on the "
                "gateway. Refusing: a half-provisioned deployment must not "
                "silently admit (customer_console.md §6(g))."
            ),
        )
        return {
            "admit": False,
            "code": CONSOLE_UNAVAILABLE,
            "source": "unwired",
            # Wire-shape parity: an unwired box is not the zero-org case, so the
            # self-serve funnel must never open here. Always False.
            "signup_eligible": False,
        }

    decision = await resolve_for_signin(
        (user.email or "") if user else "",
        display_name=(req.display_name if req else ""),
    )
    if decision.admit:
        # ── D50.3, the TENANT half ─────────────────────────────────────────
        # The Console just admitted this sign-in and (if they were `invited`)
        # promoted its REGISTRY membership; this is the twin that activates the
        # TENANT plane (`app_user` + the identity shadow) so the person lands
        # in a working app instead of the AccessGate's "account is not active"
        # dead end. Only at sign-in completion — the same
        # farmable-surface argument (module docstring) that keeps the resolve
        # itself off the per-request path applies here verbatim. Best-effort:
        # `promote_invited_member` never raises and never changes the answer
        # below; a failed promotion fails CLOSED (they stay invited).
        # Guarded to `invited` ONLY, in the UPDATE's own WHERE — suspended and
        # removed members are never touched (D50.3; the guard is fenced).
        await promote_invited_member(email=(user.email or "") if user else "")
    if not decision.admit:
        # One line per refusal, because the person on the other side is about
        # to see a page that cannot say why in any more detail than the copy.
        _log.warning(
            "signin.resolve_refused",
            code=decision.code,
            source=decision.source,
        )
    return {
        "admit": decision.admit,
        "code": decision.code,
        "source": decision.source,
        # WS-31 CP-2c: the ONE load-bearing signal the BFF's limbo branch keys
        # on. True for the zero-org outcome ALONE (``console-empty``); passed
        # through verbatim, never re-derived from ``source`` (which is log-only).
        # A suspended/seat-cap refusal carries ``AccessDenied`` too but leaves
        # this False, so the self-serve funnel stays shut on them.
        "signup_eligible": decision.signup_eligible,
    }


@router.post("/join")
async def join_company(
    req: JoinRequest,
    user: Annotated[UserContext, Depends(get_current_user)] = None,  # type: ignore[assignment]
) -> dict[str, str]:
    """Join a company by its mail domain. One word says what comes next
    (``signin_join.JoinWord``).

    The person must have proved the address, hold no row, and have no company on
    the Console. The first landing call asks all three, at the press and before
    any list is read. A person who already holds a row gets the answer of that
    row, so a second press and an older invite both end well.
    """
    email = _joiner(user)
    claims = _claims(req.landing)
    before = await resolve_landing(email, req.display_name, claims=claims)
    if not before.may_join:
        return {"join": signin_join.word_of(before).value}
    pressed = await signin_join.press(
        email=email, display_name=req.display_name,
        provider=str(claims.provider), company=req.company,
    )
    word = pressed.word
    if word is None:
        after = await resolve_landing(
            email, req.display_name, claims=claims, finish=False)
        word = await signin_join.settle(pressed, after, email)
    _log.info("signin.join_pressed", word=word.value)
    return {"join": word.value}


async def _listed_elsewhere(email: str) -> bool:
    """Does the Console list the person? Only a dev box may have no Console (F5)."""
    if not is_wired() and get_settings().acb_env == "dev":
        return False
    return await person_is_listed_on_console(email)


@router.post("/companies")
async def companies_to_join(
    req: CompaniesRequest,
    user: Annotated[UserContext, Depends(get_current_user)] = None,  # type: ignore[assignment]
) -> dict[str, Any]:
    """The companies that this person can join by the mail domain (case 6 of §3.0).

    ``answer`` is ``choose`` with one to five companies, ``none``, or
    ``sign-in-again`` when the sign-in holds no proof. The last two name nobody.
    A member row of any status gives ``none``, and so does a company on the
    Console: such a person can never join (``Landing.may_join``). An address that
    the press always refuses gives ``none`` too, before any read.

    🔴 A fault is a 503. It is never an empty list, because the person would then
    make a second company. The route only reads, so it never asks the landing.
    """
    email = _joiner(user)
    nothing: dict[str, Any] = {"answer": "none", "companies": []}
    if proof_refusal(_claims(req.landing)) is not None:
        return {"answer": signin_join.JoinWord.SIGN_IN_AGAIN.value, "companies": []}
    if joinable_address(email) is None:
        return nothing
    try:
        if await read_person_row(email) is not None:
            return nothing
        listed = await companies_open_to_domain(email)
        # The Console last, and only for a person who would read a name.
        if not listed or await _listed_elsewhere(email):
            return nothing
    except Exception as exc:
        # The type only: the text of a database error can hold the address.
        _log.error("signin.companies_failed", error=type(exc).__name__)
        raise HTTPException(
            status_code=503, detail="The list of companies cannot be read now.") from exc
    _log.info("signin.companies_listed", count=len(listed))
    return {"answer": "choose", "companies": listed}
