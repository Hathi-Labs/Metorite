"""``/admin/organization/domain-join``: an owner decides who can join by the mail domain.

Spec: ``project-docs/specs/signin_and_joining.md`` §4.2 (SGN-3, task 6616).
Dark behind ``DOMAIN_JOIN_ORGS``: with the org off the list, each route answers
404, and Settings draws no "Who can join" control.

**Who.** An owner only. :data:`_OWNER_SQL` reads the owner role from the
database on each call. ``has_permission("*")`` is not the test: an admin role or
the service principal can hold a wildcard, and none of them is an owner. An
agent, a sandbox run and a dispatched run are refused too, although each one
acts as a member. The act opens the company, so a person does it.

**What.** The domain of the address of the SESSION. The body holds one word,
``join``, and any other key is a 422. So a request can never name a domain, an
org or an address (contract R3 and R11).

**Off, and withdrawn** (SGN-4a, task 6944). ``join: false`` keeps the claims, so
the company keeps its queue of requests. DELETE takes no body and deletes each
claim of the company. Its audit rows are in the transaction of the delete.

The SQL of the claims is in ``acb_auth.access``, which is the one module that
names the table (``tests/unit/test_organization_domain_source.py``).

Fences: ``tests/unit/test_organization_domain_route.py`` and
``tests/unit/test_organization_domain_r8.py`` (R8).
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext, require_permission
from acb_auth.access import (
    DomainNotClaimable,
    close_company_to_domains,
    domain_claims,
    open_company_to_domain,
    withdraw_company_domains,
)
from acb_auth.public_mail import domain_of, is_public_mail_domain
from acb_common.domain_join_flag import domain_join_allowed
from fastapi import Depends, HTTPException
from gateway.routes.admin._common import (
    _log,
    _tenant_session,
    get_org_id,
    record_admin_change,
    require_admin_user,
    router,
    write_admin_change,
)
from pydantic import BaseModel, ConfigDict, StrictBool
from sqlalchemy import text

OWNER_ONLY = "Only an owner can change who can join."
NOT_CLAIMABLE = (
    "Your address is at a public mail service, so nobody can join with its domain. "
    "Sign in with an address at the domain of your company."
)

#: The slug of the org when the caller is an active owner of it, else no row.
_OWNER_SQL = """
    SELECT o.slug
      FROM app_user u
      JOIN user_role ur   ON ur.user_id = u.id
      JOIN org_role r     ON r.id = ur.role_id AND r.organization_id = u.organization_id
      JOIN organization o ON o.id = u.organization_id
     WHERE lower(u.email) = :email
       AND u.status = 'active'
       AND u.organization_id = CAST(:org AS uuid)
       AND r.slug = 'owner'
     LIMIT 1
"""


class DomainJoin(BaseModel):
    """What the control draws. ``domain`` is the caller's own, for a switch that is off."""

    #: The domain of the session address, or ``None`` when it has none.
    domain: str | None
    #: True when nobody can own that domain, so the switch cannot go on.
    public: bool
    #: True when people of one domain or more can join.
    join: bool
    #: The domains whose people can join now.
    domains: list[str]
    #: Each domain that the company holds, with the join on or off. DELETE
    #: takes these away.
    claimed: list[str]


class DomainJoinChange(BaseModel):
    """One word. ``extra="forbid"`` refuses a domain, an org or an address."""

    model_config = ConfigDict(extra="forbid")

    join: StrictBool


async def _owner_org(db: Any, user: UserContext) -> tuple[str, str]:
    """``(org id, slug)`` of an owner in person. 404 with the flag off, 403 for anybody else."""
    org_id = await get_org_id(db, user)
    if not domain_join_allowed(org_id):
        raise HTTPException(status_code=404, detail="Not Found")
    if user.agent or user.sandbox or user.run_agent:
        raise HTTPException(status_code=403, detail=OWNER_ONLY)
    row = (
        await db.execute(text(_OWNER_SQL), {"email": (user.email or "").lower(), "org": org_id})
    ).first()
    if row is None:
        raise HTTPException(status_code=403, detail=OWNER_ONLY)
    return org_id, str(row[0])


async def _state(db: Any, org_id: str, user: UserContext) -> DomainJoin:
    domain = domain_of(user.email)
    claims = await domain_claims(db, org_id)
    domains = [name for name, is_open in claims.items() if is_open]
    return DomainJoin(
        domain=domain,
        public=domain is None or is_public_mail_domain(domain),
        join=bool(domains),
        domains=domains,
        claimed=list(claims),
    )


@router.get(
    "/organization/domain-join",
    summary="Who can join the caller's organization by the mail domain",
    dependencies=[require_permission("admin:settings:manage")],
)
async def read_domain_join(admin: UserContext = Depends(require_admin_user)) -> DomainJoin:
    async with _tenant_session() as db:
        org_id, _slug = await _owner_org(db, admin)
        return await _state(db, org_id, admin)


@router.put(
    "/organization/domain-join",
    summary="Turn the join by the mail domain on or off",
    dependencies=[require_permission("admin:settings:manage")],
)
async def set_domain_join(
    change: DomainJoinChange,
    admin: UserContext = Depends(require_admin_user),
) -> DomainJoin:
    async with _tenant_session() as db:
        org_id, slug = await _owner_org(db, admin)
        try:
            changed = (
                await open_company_to_domain(db, org_id, admin.email or "")
                if change.join
                else await close_company_to_domains(db, org_id)
            )
        except DomainNotClaimable:
            raise HTTPException(status_code=422, detail=NOT_CLAIMABLE) from None
        state = await _state(db, org_id, admin)
    # After the commit, and one row for each domain that changed. A second
    # press of the same switch changes nothing, so it writes nothing.
    action = "org.domain_join_on" if change.join else "org.domain_join_off"
    for domain in changed:
        _log.info(action, org=org_id, by=admin.email, domain=domain)
        record_admin_change(admin.email, action, f"org:{slug}", domain=domain)
    return state


@router.delete(
    "/organization/domain-join",
    summary="Withdraw each mail domain of the organization",
    dependencies=[require_permission("admin:settings:manage")],
)
async def withdraw_domain_join(admin: UserContext = Depends(require_admin_user)) -> DomainJoin:
    """A second call finds no claim. It is a 200, and it writes no audit row."""
    async with _tenant_session() as db:
        org_id, slug = await _owner_org(db, admin)
        gone = await withdraw_company_domains(db, org_id)
        for domain in gone:
            await write_admin_change(
                db, admin.email, "org.domain_join_withdrawn", f"org:{slug}", domain=domain)
        state = await _state(db, org_id, admin)
    for domain in gone:
        _log.info("org.domain_join_withdrawn", org=org_id, by=admin.email, domain=domain)
    return state
