"""The founder's mail domain at sign-up: the offer, and the claim (SGN-5, task 6618).

Spec: ``project-docs/specs/signin_and_joining.md`` §3.1 step 5 and §4.2. The
owner answered 1A on 2026-12-27: a NEW company lets the people of its founder's
domain join, unless the founder turns the switch off on the form.

**One predicate**, :func:`_ready`, stands before the offer and before the
claim. So the form never shows a promise that the write then refuses. It asks
three flags, each read on the server on each call:

* ``SIGNUP_DOMAIN_CLAIM_ENABLED``: this line.
* ``SIGNIN_LANDING_ENABLED``: only the landing refuses a sign-in with no proof
  of its address, and the claim trusts the address of the session. This reads
  the flag of the gateway only. The control plane has the same flag, and the
  two go on together (§7).
* ``DOMAIN_JOIN_ORGS`` holds ``*``. A new company has an id that no list names.
  With a list of ids the switch would promise a join that nobody gets. The
  owner would also have no control in Settings to turn it off, and the claim
  could still stop the request queue of another company (§10 risk 10).

**The caller sends one boolean.** The domain is the one of ``user.email``, the
address of the session. ``routes/signup.py`` refuses a body with a ``domain``.

**The claim is the LAST act of a sign-up, in its own transaction.** The company
stands on both planes before it, so a claim that fails undoes nothing and
blocks nobody. It leaves one ERROR line, and the owner can turn the join on in
Settings. A refused sign-up removes its company, and no claim exists yet.

Fences: ``tests/unit/test_signup_domain_route.py`` and
``tests/unit/test_signup_domain_r8.py`` (R8).
"""
from __future__ import annotations

from typing import Any

from acb_auth.access import DomainNotClaimable, open_company_to_domain
from acb_auth.landing import landing_is_on
from acb_auth.public_mail import domain_of, is_public_mail_domain
from acb_common import get_logger, get_settings
from acb_common.db import tenant_session
from acb_common.domain_join_flag import domain_join_orgs
from gateway.routes.admin._common import record_admin_change

_log = get_logger("gateway.signup")


def _ready() -> bool:
    """True when a new company can offer the domain of its founder. Fails closed."""
    if get_settings().signup_domain_claim_enabled != "true":
        return False
    if landing_is_on() and "*" in domain_join_orgs():
        return True
    # The flag is on and the join it promises is not live. Somebody flipped the
    # flags in the wrong order, so say it.
    _log.warning("signup.domain_claim_not_ready",
                 needs="SIGNIN_LANDING_ENABLED=true and DOMAIN_JOIN_ORGS=*")
    return False


def offered_domain(email: str | None) -> str | None:
    """The domain that the form offers this person, or ``None`` for no line."""
    domain = domain_of(email)
    if domain is None or is_public_mail_domain(domain) or not _ready():
        return None
    return domain


def wants_claim(choice: Any) -> bool:
    """The founder's choice. Only the JSON ``true`` is a yes.

    A form with no line sends no choice, and then nobody agreed to a claim. So
    an absent value is a no, and so is a word such as ``"true"``.
    """
    return choice is True and _ready()


async def claim_founder_domain(org_id: str, slug: str, email: str, *, made_new: bool) -> None:
    """Open a NEW company to the domain of its founder. It never raises.

    *made_new* is the proof that this request made ``org_id``, and that the
    founder said yes (``signup._make_tenant_org``). Without it this writes
    nothing, so no sign-up turns a join on for a company that existed. The write
    goes through the one writer of the claims, bound to the new company under
    RLS, with the audit row of Settings.
    """
    if not made_new:
        return
    try:
        async with tenant_session(org_id) as db:
            changed = await open_company_to_domain(db, org_id, email)
    except DomainNotClaimable:
        # The form shows no switch for a public address, so this body is not ours.
        _log.info("signup.domain_claim_refused", org=org_id, reason="public or no domain")
        return
    except Exception as exc:
        _log.error("signup.domain_claim_failed", org=org_id, slug=slug, error=str(exc)[:200])
        return
    # After the commit, as routes/admin/domain_join.py does it.
    for domain in changed:
        _log.info("org.domain_join_on", org=org_id, by=email, domain=domain, via="signup")
        record_admin_change(email, "org.domain_join_on", f"org:{slug}",
                            organization_id=org_id, domain=domain, via="signup")
