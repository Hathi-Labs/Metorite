"""The join of a person by the mail domain of a company: the rules (SGN-4c).

Spec: ``project-docs/specs/signin_and_joining.md`` §4.4 (task 6946). Dark behind
``SIGNIN_LANDING_ENABLED`` and ``DOMAIN_JOIN_ORGS``. Three callers use it:

* ``gateway/routes/signin_join.py``, the press on **Join**;
* ``acb_auth.landing``, which finishes a join that the Customer Console did not
  hear (:func:`finish_join`);
* ``gateway/routes/shell/needs.py``, the notice of each join to the admins of the
  company (:func:`lately_joined`, SGN-4e).

It writes NO row of the tenant plane. ``provision_member`` in the gateway is the
one writer of the member (``tests/unit/test_member_writers.py``).

🔴 The caller proves the address first, and passes the address of the session.
The org comes from the list of ``access.companies_open_to_domain``, or from the
member row. Neither comes from a request (R5, contract R11).

Fences: ``tests/unit/test_domain_join_r8.py`` (R8) and
``tests/unit/test_domain_join_notice_r8.py`` (R8, the notice).
"""
from __future__ import annotations

import re
from typing import Any

from acb_common import get_logger
from acb_common.db import tenant_session

from acb_auth.access import domain_is_open
from acb_auth.console_resolve import DomainJoinResult, is_wired, join_by_domain_on_console
from acb_auth.org_aliases import console_org_aliases
from acb_auth.public_mail import domain_of

__all__ = [
    "FINISH_DAYS",
    "JOINED_BY_DOMAIN",
    "JOINS_A_DAY",
    "NOTICE_DAYS",
    "barred_from_company",
    "console_knows_company",
    "finish_join",
    "joinable_address",
    "joins_today",
    "lately_joined",
    "tell_console",
]

_log = get_logger("acb_auth.domain_join")

#: The one value of ``app_user.joined_by`` (migration 892).
JOINED_BY_DOMAIN = "domain"

#: The most joins by domain that one company takes in 24 hours (§4.4, answer 2A).
JOINS_A_DAY = 10

#: How long a sign-in still finishes a join that the Console did not hear. After
#: it, only an admin helps, with an invite. So a broken join does not call the
#: Console for ever, and an old row never gets a new life.
FINISH_DAYS = 7

#: How long an admin reads the notice of a join (SGN-4e). No column says who read
#: it, so an age ends it. The mark in the Members list has no end.
NOTICE_DAYS = 7

#: A local part in visible ASCII. The Console refuses a character that nobody
#: can see. This is stricter: a letter of another script can look like the one
#: of a removed person.
_LOCAL_PART = re.compile(r"[\x21-\x3f\x41-\x7e]+\Z")
#: The bound of ``provision_member``.
_LONGEST = 254


def joinable_address(email: str | None) -> str | None:
    """The address in lower case when it can join by its domain, else None.

    None is for good: a second try gives the same answer. So the caller sends
    the person to an admin. ``ada@acme.com.`` is refused, because the dot at the
    end makes a second address of the same mailbox.
    """
    address = (email or "").strip().lower()
    local, _, domain = address.rpartition("@")
    if len(address) > _LONGEST or not _LOCAL_PART.match(local) or domain_of(address) != domain:
        return None
    return address


def _untagged_sql(address: str) -> str:
    """SQL for *address* in lower case and without its plus tag.

    The rule of the Console door, letter for letter (``customer_console``
    ``store._untagged_sql``). An address that starts with ``+`` stays whole, or
    it would match each other address of that kind. The tenant plane cannot
    import the Console, so a test compares the two texts.
    """
    return (
        f"CASE WHEN {address} LIKE '+%' THEN lower({address}) "
        f"ELSE regexp_replace(lower({address}), '[+][^@]*@', '@') END"
    )


#: Why this mailbox may not join this company, or no row. Each arm names the
#: company AND runs in its tenant session. The operands of the rule are the
#: literals here, never request input.
#:
#: The first arm refuses each status that is not a live one, so a status that
#: somebody adds later blocks the join too. The second arm is an answer that an
#: admin of this company gave: a denied person must not walk in by the domain.
_BARRED_SQL = f"""
    SELECT status FROM app_user
     WHERE organization_id = CAST(:org AS uuid)
       AND status NOT IN ('active', 'invited')
       AND {_untagged_sql("email")} = {_untagged_sql("CAST(:email AS text)")}
    UNION ALL
    SELECT status FROM access_request
     WHERE organization_id = CAST(:org AS uuid)
       AND status = 'denied'
       AND {_untagged_sql("email")} = {_untagged_sql("CAST(:email AS text)")}
     LIMIT 1
"""

_JOINS_TODAY_SQL = """
    SELECT count(*) FROM app_user
     WHERE organization_id = CAST(:org AS uuid)
       AND joined_by = :by
       AND created_at > now() - interval '24 hours'
"""

_COMPANY_SQL = """
    SELECT slug, console_mirrored_at IS NOT NULL AS mirrored
      FROM organization WHERE id = CAST(:org AS uuid)
"""

#: An invited row that a join wrote, and that is not old.
_UNFINISHED_SQL = """
    SELECT 1 FROM app_user
     WHERE organization_id = CAST(:org AS uuid)
       AND lower(email) = lower(:email)
       AND status = 'invited'
       AND joined_by = :by
       AND created_at > now() - make_interval(days => :days)
"""

#: The joins that the admins of this company read as a notice. A suspended or a
#: removed person is out. ``invited_by`` is NULL until an admin approves the person:
#: an invite, an approval of a sign-in request and Activate each write it
#: (``routes/admin/_common._PROVISION_MEMBER_SQL`` and ``members.update_member``).
#: The purge deletes the row. The filter starts with the two columns of
#: ``app_user_org_status_idx``.
_LATELY_JOINED_SQL = """
    SELECT id::text AS id, email, status, created_at
      FROM app_user
     WHERE organization_id = CAST(:org AS uuid)
       AND status IN ('active', 'invited')
       AND joined_by = :by
       AND invited_by IS NULL
       AND created_at > now() - make_interval(days => :days)
     ORDER BY created_at DESC, id
     LIMIT :limit
"""


async def barred_from_company(session: Any, org_id: str, email: str) -> str | None:
    """``suspended``, ``removed`` or ``denied`` when an admin took this mailbox out."""
    from sqlalchemy import text

    row = await session.execute(text(_BARRED_SQL), {"org": org_id, "email": email})
    status = row.scalar()
    return None if status is None else str(status)


async def joins_today(session: Any, org_id: str) -> int:
    """The joins by domain of this company in the last 24 hours.

    🔴 Lock the ``organization`` row FIRST, in the same transaction. Without the
    lock, eleven presses at one moment each read a count below the limit. A
    member who was removed again still counts. A purge deletes the row, so a
    purged one does not.
    """
    from sqlalchemy import text

    row = await session.execute(
        text(_JOINS_TODAY_SQL), {"org": org_id, "by": JOINED_BY_DOMAIN})
    return int(row.scalar() or 0)


async def lately_joined(org_id: str, *, limit: int) -> list[dict[str, Any]]:
    """Who joined *org_id* by the mail domain in :data:`NOTICE_DAYS`, newest first.

    Each row holds ``id``, ``email``, ``status`` and ``created_at``, the time of the
    press. The address is personal data, so the caller proves an admin of the org
    first, and never logs it. *org_id* is the org of the session. It reads no flag,
    and it raises when the database fails.
    """
    from sqlalchemy import text

    async with tenant_session(org_id) as session:
        rows = await session.execute(text(_LATELY_JOINED_SQL), {
            "org": org_id, "by": JOINED_BY_DOMAIN, "days": NOTICE_DAYS, "limit": limit})
        return [dict(r) for r in rows.mappings().all()]


async def _company(session: Any, org_id: str) -> tuple[str, bool]:
    """``(tenant slug, does the Console know the company)``, from the registry row."""
    from sqlalchemy import text

    row = (await session.execute(text(_COMPANY_SQL), {"org": org_id})).first()
    if row is None:
        return "", False
    return str(row[0]), bool(row[1]) or org_id in console_org_aliases().values()


async def console_knows_company(session: Any, org_id: str) -> bool:
    """May the join name this company to the Console? True on an unwired box.

    Two planes can hold one slug for two companies. So the door needs a proof
    that the pair is one company: the mirror stamp ``console_mirrored_at``, or
    an alias of this box (Aroh). A sign-up during a Console outage has neither
    until the sweep runs. That is "not ready yet", and never a refusal.
    """
    return not is_wired() or (await _company(session, org_id))[1]


async def tell_console(org_id: str, email: str) -> DomainJoinResult:
    """One call of the Console door for a join. Never raises, and never repeats.

    The slug comes from the registry row of *org_id*, never from a caller.
    """
    if not is_wired():
        return DomainJoinResult("unavailable", reason="unwired")
    try:
        async with tenant_session(org_id) as session:
            slug, known = await _company(session, org_id)
    except Exception as exc:
        _log.warning("domain_join.company_read_failed", org=org_id, error=str(exc)[:200])
        return DomainJoinResult("unavailable", reason="no_answer")
    if not known:
        _log.warning("domain_join.company_not_mirrored", org=org_id)
        return DomainJoinResult("unavailable", reason="unknown_org")
    return await join_by_domain_on_console(
        organization_id=org_id, organization_slug=slug, member_email=email)


async def finish_join(email: str, org_id: str) -> DomainJoinResult | None:
    """Tell the Console about a join that it did not hear, or None (§10 risk 9).

    The landing calls it at a sign-in, when the Console lists NO company for a
    person with an ``invited`` row of *org_id*. Without it, one failed door call
    locks that person out until an admin acts.

    None means that this is not such a join, and the refusal stays as it was. A
    join is finished only while it could still start: the flag and the switch of
    the company are on, no admin took the mailbox out, and the row is not older
    than :data:`FINISH_DAYS`. One sign-in makes one call. Never raises.
    """
    from sqlalchemy import text

    try:
        async with tenant_session(org_id) as session:
            if not await domain_is_open(session, org_id, email):
                return None
            unfinished = await session.execute(text(_UNFINISHED_SQL), {
                "org": org_id, "email": email, "by": JOINED_BY_DOMAIN, "days": FINISH_DAYS})
            if unfinished.first() is None or await barred_from_company(session, org_id, email):
                return None
    except Exception as exc:
        _log.warning("domain_join.finish_read_failed", org=org_id, error=str(exc)[:200])
        return None
    result = await tell_console(org_id, email)
    _log.info("domain_join.finished", org=org_id, outcome=result.outcome, reason=result.reason)
    return result
