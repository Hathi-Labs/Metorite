"""The one-time code that connects a machine with nobody at a terminal (SRV-2a).

Spec: ``project-docs/specs/metorite_forge.md`` §23.3 A and B. Migration: the
file that creates ``agent_enroll_code``. Metorite task 7469.

**The flow.** A signed-in person makes a code in the gateway
(``routes/agent_access.py``, :func:`create_code`). The code is ``mec_`` and 43
characters, and the answer shows it one time. A new server sends it to the
public route ``POST /foreman/enroll`` of the agent edge
(``agent_edge/foreman_enroll_door.py``). :func:`trade` spends it and makes the
two connections of the machine. The answer is one setup code, in the form that
``foreman connect --code`` reads.

**The one store.** This module is the ONE reader and the ONE writer of
``agent_enroll_code``. Only the member purge (``routes/admin/members.py``)
deletes rows beside it. The table is RLS-EXEMPT, because the trade finds a code
before it knows a tenant. So :func:`trade` opens the one UNBOUND session of
``agent_tokens``, and each other statement names the organization of the
session as a predicate.

## The rules that are easy to get wrong

1. ⚠️ **The organization, the member and the project come from the ROW**, never
   from the request (R5, R11). The trade binds the organization that its own
   UPDATE returned.
2. ⚠️ **One transaction, and a refusal RAISES.** ``agent_tokens._run`` commits
   when the work returns. So each refusal after the spend raises
   :class:`_NotGood`, and the rollback gives the code back. A returned refusal
   would use up a good code.
3. **One conditional UPDATE spends the code.** Two trades at the same moment
   wait on the row lock, and the second one then finds no live row.
4. ⚠️ **One session.** The edge has ONE database connection
   (``external_agent_access.md`` §15.3). The member check and the audit row use
   the session of the trade. ``acb_audit.record`` opens an engine of its own,
   so the edge never calls it.
5. **No code, hash or token in a log line or an audit row.** A line names an id
   or a reason only.
"""
from __future__ import annotations

import json
import re
import secrets
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from acb_common import get_logger

from acb_auth import access, agent_oauth, agent_tokens

_log = get_logger("acb_auth.foreman_enroll")

#: The start of each code, so a scanner and the mask of a log find it.
CODE_PREFIX = "mec_"
CODE_PATTERN = re.compile(r"mec_[A-Za-z0-9_-]{43}")
#: ⚠️ The life of a code. This is the ONE place that holds it. The table has no
#: CHECK on it, and the screen reads ``expires_at``. An owner question on a
#: longer life for a server is open (``metorite_forge.md`` §23.7, SRV-Q2).
CODE_LIFE_S = 600
#: The most live codes of one person in one organization.
LIVE_CODES_MAX = 5
#: The daily delete takes rows that are older than this many days.
KEEP_DAYS = 7

#: The audit actions: one row for the making and one for the trade.
CREATE_ACTION = "foreman_enroll.create"
TRADE_ACTION = "foreman_enroll.trade"


@dataclass(frozen=True, slots=True)
class EnrollCode:
    """A new code. The raw code lives only here, once."""

    id: str
    code: str = field(repr=False)
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class Traded:
    """The pair of a spent code. ``setup_code`` holds two raw tokens."""

    setup_code: str = field(repr=False)
    code_id: str
    organization_id: str
    agent_connection_id: str
    runner_connection_id: str


class _NotGood(Exception):
    """The trade does not happen, and the transaction rolls back (rule 2)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


# ── SQL ─────────────────────────────────────────────────────────────────────

#: One lock for each person, held to the end of the transaction. So two makings
#: at once cannot both pass :data:`LIVE_CODES_MAX`.
_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(CAST(:key AS TEXT), 0))"

_LIVE_COUNT_SQL = """
SELECT count(*) FROM agent_enroll_code
 WHERE organization_id = CAST(:org AS uuid)
   AND member_email = CAST(:member AS text)
   AND used_at IS NULL
   AND expires_at > now()
"""

_INSERT_SQL = """
INSERT INTO agent_enroll_code
       (organization_id, member_email, name, project_id, days, code_hash, expires_at)
VALUES (CAST(:org AS uuid), CAST(:member AS text), CAST(:name AS text),
        CAST(:project_id AS uuid), CAST(:days AS integer), CAST(:hash AS text),
        now() + make_interval(secs => CAST(:life_s AS double precision)))
RETURNING CAST(id AS text) AS id, expires_at
"""

#: To end a code is to move its end to now. Each reader tests the end already.
_END_SQL = """
UPDATE agent_enroll_code
   SET expires_at = GREATEST(created_at, LEAST(expires_at, now()))
 WHERE id = CAST(:id AS uuid)
   AND organization_id = CAST(:org AS uuid)
   AND member_email = CAST(:member AS text)
   AND used_at IS NULL
   AND expires_at > now()
RETURNING id
"""

#: The end of each live code of one organization, for "Revoke all box tokens".
_END_ALL_SQL = """
UPDATE agent_enroll_code
   SET expires_at = GREATEST(created_at, LEAST(expires_at, now()))
 WHERE organization_id = CAST(:org AS uuid)
   AND used_at IS NULL
   AND expires_at > now()
"""

#: The spend (rule 3). It names no organization, because the trade knows none.
#: ⚠️ The end of the code is against ``clock_timestamp()``. ``now()`` is the start
#: of the transaction, so a trade that began before the person ended the code
#: would still spend it.
_SPEND_SQL = """
UPDATE agent_enroll_code
   SET used_at = now()
 WHERE code_hash = CAST(:hash AS text)
   AND used_at IS NULL
   AND expires_at > clock_timestamp()
RETURNING CAST(id AS text) AS id, CAST(organization_id AS text) AS organization_id,
          member_email, name, CAST(project_id AS text) AS project_id, days
"""

_PAIR_SQL = """
UPDATE agent_enroll_code
   SET agent_connection_id = CAST(:agent AS uuid),
       runner_connection_id = CAST(:runner AS uuid)
 WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid)
"""

#: The audit row, in the transaction of the act, as ``write_admin_change`` of
#: the admin routes writes one. Its tenant comes from the bind (rule 4).
_AUDIT_SQL = """
INSERT INTO audit_event (actor, action, target, payload)
VALUES (:actor, :action, :target, CAST(:payload AS jsonb))
"""

#: The daily delete, on the tenant session of one organization. With no tenant
#: bound it deletes nothing.
_PRUNE_SQL = """
DELETE FROM agent_enroll_code
 WHERE organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
   AND created_at < now() - make_interval(days => CAST(:days AS integer))
RETURNING 1
"""


async def _exec(session: Any, sql: str, **params: Any) -> Any:
    from sqlalchemy import text

    return await session.execute(text(sql), params)


async def _audit(session: Any, member: str, action: str, code_id: str, **payload: Any) -> None:
    await _exec(session, _AUDIT_SQL, actor=f"user:{member}", action=action,
                target=f"agent_enroll_code:{code_id}", payload=json.dumps(payload))


def new_code() -> str:
    """``mec_`` and 43 URL-safe characters: 256 random bits."""
    return CODE_PREFIX + secrets.token_urlsafe(32)


def well_formed(raw: object) -> bool:
    """True when *raw* has the shape of a code."""
    return isinstance(raw, str) and CODE_PATTERN.fullmatch(raw) is not None


def _member(email: str) -> str:
    member = (email or "").strip().lower()
    if not member:
        raise ValueError("a code needs the member's email")
    return member


# ── The person (the gateway, in the tenant session of the request) ──────────


async def create_code(
    member_email: str, name: str, *, project_id: str, days: int,
) -> EnrollCode | None:
    """Make one code for *member_email* in the BOUND tenant, or ``None`` when
    the person has :data:`LIVE_CODES_MAX` live codes.

    The organization is the tenant that the request bound, as in
    ``agent_tokens.create_connection``, so no caller can pass one (R11). The
    route checks the person, the ticket, the flags, the name and the reach
    first. The audit row commits with the code.
    """
    from acb_common.db import current_tenant

    member = _member(member_email)
    raw = new_code()
    async with agent_tokens._tenant_session() as db:
        org = str(current_tenant())
        await _exec(db, _LOCK_SQL, key=f"agent_enroll_member:{org}:{member}")
        live = (await _exec(db, _LIVE_COUNT_SQL, org=org, member=member)).scalar_one()
        if int(live) >= LIVE_CODES_MAX:
            return None
        row = (await _exec(
            db, _INSERT_SQL, org=org, member=member, name=name, project_id=project_id,
            days=days, hash=agent_tokens.hash_token(raw), life_s=float(CODE_LIFE_S))).one()
        await _audit(db, member, CREATE_ACTION, row.id, project_id=project_id, days=days)
    _log.info("foreman_enroll.created", code_id=row.id)
    return EnrollCode(id=row.id, code=raw, expires_at=row.expires_at)


async def end_code(organization_id: str, member_email: str, code_id: str) -> bool:
    """End one live code of this member in this organization. ``False`` for
    each other id: of another person or organization, used, late or unknown."""
    member = _member(member_email)
    try:
        wanted = str(UUID(str(code_id)))
    except ValueError:
        return False
    async with agent_tokens._tenant_session(organization_id) as db:
        row = (await _exec(
            db, _END_SQL, id=wanted, org=organization_id, member=member)).one_or_none()
    if row is not None:
        _log.info("foreman_enroll.ended", code_id=wanted)
    return row is not None


async def end_codes_in(session: Any, organization_id: str) -> None:
    """End each live code of the organization, on the BOUND *session*.

    "Revoke all box tokens" runs it in its own transaction, before it revokes
    the connections (``agent_tokens.revoke_box_connections``). So a code that
    leaked gives no new token after it. A trade that holds its code at that
    moment ends first, and then the revoke finds its two connections.
    """
    await _exec(session, _END_ALL_SQL, org=organization_id)


# ── The machine (the edge, no tenant) ───────────────────────────────────────


def setup_code(agent_token: str, runner_token: str, project_id: str) -> str:
    """The one value that ``foreman connect --code`` reads (``readCode`` of
    ``connect.mjs``, §14.2): the agent token, the runner token and the project,
    with a dot between them."""
    return ".".join((agent_token, runner_token, project_id.lower()))


async def _trade_in(session: Any, digest: str) -> Traded:
    """The body of :func:`trade`, on an open, unbound transaction."""
    row = (await _exec(session, _SPEND_SQL, hash=digest)).one_or_none()
    if row is None:
        raise _NotGood("no_live_code")
    org = row.organization_id
    if not (agent_oauth.forge_enroll_allowed(org) and agent_oauth.writes_enabled()):
        raise _NotGood("flag_off")
    await agent_tokens._bind(session, org)
    if not await access.active_member_in(session, row.member_email, org, both=True):
        raise _NotGood("no_active_member")
    try:
        agent, runner = await agent_tokens.create_machine_pair_in(
            session, org, row.member_email, row.name,
            project_id=row.project_id, days=int(row.days))
    except agent_tokens.MachinePairRefused as refused:
        raise _NotGood(refused.reason) from None
    await _exec(session, _PAIR_SQL, id=row.id, org=org,
                agent=agent.connection_id, runner=runner.connection_id)
    await _audit(session, row.member_email, TRADE_ACTION, row.id,
                 agent_connection_id=agent.connection_id,
                 runner_connection_id=runner.connection_id, days=int(row.days))
    return Traded(
        setup_code=setup_code(agent.token, runner.token, row.project_id),
        code_id=row.id, organization_id=org,
        agent_connection_id=agent.connection_id,
        runner_connection_id=runner.connection_id)


async def trade(raw: object) -> Traded | None:
    """Spend the code *raw* and make the two connections of the machine.

    ``None`` covers each refusal: a bad shape, an unknown, used, late or ended
    code, a flag that is off, a person who is no active member, and a cap that
    is full. The route gives one answer for all of them. A refusal of a live
    code changes nothing, so the code stays good. An error of the database goes
    up, and the transaction rolls back too.
    """
    if not well_formed(raw):
        return None
    digest = agent_tokens.hash_token(str(raw))
    try:
        made = await agent_tokens._run(lambda session: _trade_in(session, digest))
    except _NotGood as refused:
        _log.info("foreman_enroll.trade_refused", reason=refused.reason)
        return None
    _log.info("foreman_enroll.traded", code_id=made.code_id,
              agent_connection_id=made.agent_connection_id,
              runner_connection_id=made.runner_connection_id)
    return made


# ── The daily delete (the job worker, one organization at a time) ───────────


async def prune(db: Any) -> int:
    """Delete the rows of the bound organization that are older than
    :data:`KEEP_DAYS` days. The count of rows deleted."""
    return len((await _exec(db, _PRUNE_SQL, days=KEEP_DAYS)).all())


__all__ = [
    "CODE_LIFE_S",
    "CODE_PATTERN",
    "CODE_PREFIX",
    "CREATE_ACTION",
    "KEEP_DAYS",
    "LIVE_CODES_MAX",
    "TRADE_ACTION",
    "EnrollCode",
    "Traded",
    "create_code",
    "end_code",
    "end_codes_in",
    "new_code",
    "prune",
    "setup_code",
    "trade",
    "well_formed",
]
