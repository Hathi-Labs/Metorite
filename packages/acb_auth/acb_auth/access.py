"""DB-backed resolution of a member's effective access.

Reads the org/role/override tables from ``infra/postgres/130_org_access_control.sql``
and turns an email into an :class:`~acb_auth.permissions.EffectiveAccess`.
Pure matching logic lives in :mod:`acb_auth.permissions`; this module is the
I/O half.

Spec: ``project-docs/specs/org_access_control.md`` §5.

Why resolve per request instead of stuffing permissions in the session JWT: a
JWT outlives an access change. "I revoked WhatsApp an hour ago and they still
have it" is the failure that makes people stop trusting the whole model, so
the session carries identity only and access is resolved server-side behind a
short TTL cache.
"""
from __future__ import annotations

import os
import time
from collections.abc import Iterable
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, TypedDict

from acb_common import db_busy, get_logger

# The one shared pool (BO-10) — see the Engine section below. `get_session_factory`
# is re-exported under the private name this module has always used
# (`tests/unit/test_signin_requests.py` monkeypatches it onto a fixture engine).
# `current_tenant` + `tenant_session` are the ONE tenant-GUC seam (db.py), reused
# (never re-implemented) by BOTH the bound role leg in `resolve_access` (under
# IDENTITY_CUTOVER) and the RBAC bridge (which writes RLS-FORCED tables and so
# must SET LOCAL `app.tenant_id` before its UPDATEs) — R5.
from acb_common.db import current_tenant, tenant_session
from acb_common.db import get_session_factory as _get_session_factory
from acb_common.domain_join_flag import domain_join_allowed, domain_join_orgs

from acb_auth.integration_access import narrow as _narrow_by_rules
from acb_auth.permissions import (
    LEGACY_ROLE_MAP,
    EffectiveAccess,
    build_access,
)
from acb_auth.public_mail import PUBLIC_MAIL_DOMAINS, domain_of, is_public_mail_domain

_log = get_logger("acb_auth.access")


#: Did THIS request's identity read FAIL, as opposed to finding nobody?
#:
#: 🔴 **The distinction is the whole point.** Both outcomes stop a
#: tenant-scoped request, so it is tempting to treat them alike — and this
#: repo did, returning ``(None, None)`` for both. They give the person
#: opposite instructions:
#:
#: * *no rows*     → "an administrator has to add you to an organization"
#: * *read failed* → "try again in a moment"
#:
#: Telling somebody the first when the truth is the second sends them to an
#: administrator who finds nothing wrong, while the real fault goes
#: unreported because the member believed the message. It happened — see the
#: ``except`` block in :func:`resolve_identity`.
#:
#: ⚠️ **A ContextVar and NOT an exception, and the test suite is why.**
#: Raising made a failed read fail the whole auth dependency, so a directory
#: blip took down routes that need no tenant at all: `test_rbac`'s bearer
#: chain and `test_observability_access`'s "degrades to empty without db"
#: both went red. Those degrade gracefully today and must keep doing so. The
#: flag changes the ANSWER only where a route actually needed a tenant and
#: ``TenantUnbound`` was going to be raised regardless — no new failures,
#: only an honest reason for an existing one.
#:
#: Per-task by construction, so one request cannot read another's value — the
#: same property ``bind_tenant`` relies on.
_identity_read_failed: ContextVar[bool] = ContextVar(
    "acb_auth_identity_read_failed", default=False,
)


#: WS-55 EA-3a, fix round 3. Did THIS task's last role read
#: (:func:`resolve_access`) fail because the database could not be reached?
#: A sibling of ``_identity_read_failed``, kept apart on purpose: only branch 0
#: of ``deps.get_current_user`` reads it (:func:`role_read_failed`), so the
#: answers of ``gateway.main`` and of the WhatsApp channel, which read
#: :func:`identity_read_failed`, do not change.
_role_read_failed: ContextVar[bool] = ContextVar(
    "acb_auth_role_read_failed", default=False,
)


#: The address whose identity read, in THIS request, worked and named no
#: organization (task 6025). A sibling of ``_identity_read_failed``. It holds
#: the address, so a read of another person's identity can never stand for the
#: caller's. Absent, nothing may say "you are not a member": a route that lost
#: the tenant of a REAL member on the way looks the same from outside.
_identity_no_org: ContextVar[str | None] = ContextVar(
    "acb_auth_identity_no_org", default=None,
)


def note_identity(email: str | None, organization_id: str | None) -> None:
    """Record what the identity read of the CALLER found.

    Only ``deps._resolve_and_bind`` calls it, right after the read.
    """
    known = not organization_id and not _identity_read_failed.get()
    key = (email or "").strip().lower()
    _identity_no_org.set(key if known and key else None)


def identity_has_no_org(email: str | None) -> bool:
    """True when this request read the identity of *email*, the read worked,
    and it named no organization. It is a fact, and never a guess."""
    key = (email or "").strip().lower()
    return bool(key) and _identity_no_org.get() == key


def role_read_failed() -> bool:
    """True when this task's last :func:`resolve_access` hit a database outage.

    Cleared on the way in to every :func:`resolve_access`, so a cache hit or a
    good read leaves it False. Set only for ``db_busy.is_db_outage``: any other
    failure keeps the degraded answer and leaves this False.
    """
    return _role_read_failed.get()


def identity_read_failed() -> bool:
    """True when this request's identity read FAILED rather than found nobody.

    ``gateway.main._tenant_unbound`` reads this to choose between a 503 ("we
    could not reach the directory, try again") and a 403 ("you are not a
    member of any organization").
    """
    return _identity_read_failed.get()


class IdentityUnavailable(RuntimeError):
    """The identity read got no database connection in time (2026-10-07).

    🔴 **Measured on production, 2026-10-07.** The email sync starved the IO
    budget of the database. The pool queue then timed out, and the two
    resolvers below swallowed it. ``resolve_access`` returned NO ACCESS and
    ``resolve_identity`` returned ``(None, None)``, so a live member signed in
    as "nobody in no org". ``/auth/me`` answered 200 with that.

    So a pool or connect TIMEOUT now raises this, and
    ``deps._with_resolved_access`` turns it into a retryable 503. Only the
    timeout case. A missing table, a SQL error and "no such member" keep the
    answers they had. ``acb_common.db_busy.is_db_timeout`` decides.

    Fence: ``tests/unit/test_identity_pool_timeout.py``.
    """


def _raise_if_pool_timeout(exc: BaseException, leg: str) -> None:
    """Raise :class:`IdentityUnavailable` when *exc* is a pool or connect timeout."""
    if db_busy.is_db_timeout(exc):
        db_busy.mark()
        _log.warning("auth.identity_pool_timeout", leg=leg,
                     error=type(exc).__name__)
        raise IdentityUnavailable(leg) from exc


#: Short enough that a revocation lands within a minute, long enough that a
#: chatty page does not issue one query per API call.
CACHE_TTL_SECONDS = 60.0

#: Possession of the internal bearer token is already total authority (it can
#: assert any X-User-Email), so the service principal is granted everything
#: rather than pretending to a narrower set it could trivially escape.
SERVICE_ACCESS = EffectiveAccess(
    roles=frozenset({"agent_service"}),
    role_granted=frozenset({"*"}),
)

_cache: dict[str, tuple[float, EffectiveAccess]] = {}
#: Set once the access tables are confirmed missing, so we degrade to the
#: legacy mapping without re-querying a failing table on every request.
_tables_missing = False


# ── H6 slice 3b — the read cutover flag (DARK, default OFF) ──────────────────

def identity_cutover_enabled() -> bool:
    """Whether sign-in resolves identity through the RLS-EXEMPT shadow tables.

    WS-29 H6 slice 3b (D48). After H3's phase-4 RLS the tenant-DISCOVERY read on
    the sign-in path runs on an UNBOUND session — the tenant is what it is trying
    to resolve — so a read of the FORCE-RLS'd ``app_user`` returns ZERO rows and
    every sign-in bricks (`saas_multitenancy_handover.md` §H6, characterized by
    ``test_h3_rls_promotion_rehearsal.py``). With this flag ON,
    :func:`resolve_identity` reads ``user_identity ⋈ org_membership ⋈
    organization`` instead — the same RLS-EXEMPT tables ``console_resolve``
    already reads unbound — filtered to an ACTIVE membership, and
    ``deps._with_resolved_access`` binds the resolved tenant BEFORE the bound
    role leg (``resolve_access``) reads ``app_user``.

    **Default is UNSET = OFF, fail-closed — byte-identical to today.** Building
    the branch DARK is AGENT-SAFE (D48); FLIPPING it on a live box is OWNER-GATE,
    as are H3 phase-4 promotion and the prod backfill. Read here (not the
    Next-side ``CUSTOMER_CONSOLE_RESOLVE_ENABLED``): the two-phase resolve is
    entirely server-side in ``acb_auth``. The env idiom matches
    ``deps._trust_unverified_sso_headers``.
    """
    return os.getenv("IDENTITY_CUTOVER", "").strip().lower() in {
        "1", "true", "yes", "on",
    }


# ── Engine (the one shared pool — acb_common.db, BO-10) ─────────────────────
#
# This module used to build its own 5+10 engine. It ran *inside* the gateway
# process alongside the route packages' pools, so it was the reason the gateway
# could never get to one pool by converting routes alone — hence the seam living
# in `acb_common`, the only package both sides already depend on.
#
# Two things came free with the move. This engine never carried the connect-phase
# and `idle in transaction` bounds that came out of the 2026-08-06 incident
# (`acb_common.db.engine_connect_args`) — a permission resolution that hung used
# to hold its lock indefinitely. And it resolved `DATABASE_URL` with its own copy
# of the coercion, which is now one function.
#
# `_get_session_factory` is imported at the top of this module. It keeps the
# private name so `tests/unit/test_signin_requests.py`, which monkeypatches it
# onto a fixture engine, keeps working.


# ── Cache ───────────────────────────────────────────────────────────────────

def invalidate(email: str | None = None) -> None:
    """Drop cached access for one member, or everyone when email is None.

    Every admin write path calls this. Without it the 60s TTL becomes the
    latency of a permission change, which is fine for revocation-by-timeout
    but infuriating for an admin watching a toggle appear to do nothing.
    """
    if email:
        _cache.pop(email.lower().strip(), None)
    else:
        _cache.clear()


def _cache_get(email: str) -> EffectiveAccess | None:
    hit = _cache.get(email)
    if hit is None:
        return None
    expires_at, access = hit
    if expires_at < time.monotonic():
        _cache.pop(email, None)
        return None
    return access


def _cache_put(email: str, access: EffectiveAccess) -> None:
    _cache[email] = (time.monotonic() + CACHE_TTL_SECONDS, access)


# ── Legacy fallback ─────────────────────────────────────────────────────────

def legacy_fallback_enabled() -> bool:
    """Whether a missing access table degrades to the legacy role mapping.

    **Off by default** since BO-2 residual #1 landed. Before authentication was
    enforced app-wide, refusing everyone when the tables were absent would have
    been an outage with no way back in, so the fallback was automatic. Now that
    an unauthenticated caller is rejected outright, the remaining case is an
    authenticated member on a deployment whose migration has not run — and
    quietly granting them an *approximation* of access is worse than refusing:
    it is the access model silently not being the access model.

    Deploy order makes this safe: ``.github/workflows/deploy.yml`` runs
    ``apply_migrations.sh`` before restarting the gateway, so by the time this
    code serves traffic the tables exist.

    ``ACCESS_LEGACY_FALLBACK=1`` re-enables it. That is the recovery hatch for
    a failed migration — turn it on, fix the migration, turn it off.
    """
    return os.getenv("ACCESS_LEGACY_FALLBACK", "").strip().lower() in {
        "1", "true", "yes", "on",
    }


def legacy_access(role: str | None) -> EffectiveAccess:
    """Approximate the pre-128 world from the legacy ``executive``/``employee``.

    Reached only when the access tables are absent AND
    :func:`legacy_fallback_enabled` is on — see spec §7. A member whose row
    *does* exist never lands here; an unknown user resolves to nothing.
    """
    slug = LEGACY_ROLE_MAP.get((role or "employee").lower(), "member")
    if slug in ("admin", "agent_service"):
        return build_access(
            ["feature:*", "agents:run:*", "agents:manage", "apps:use:*",
             "apps:create", "apps:publish", "workflows:publish",
             "admin:members:read",
             "admin:members:invite", "admin:members:manage",
             "admin:roles:manage", "admin:access:manage",
             "admin:settings:manage", "admin:audit:read",
             "integrations:manage", "data:org:read"],
            roles=[slug],
        )
    return build_access(
        ["feature:chat", "feature:email", "feature:tasks", "feature:notes",
         "feature:memory", "feature:dashboard", "feature:artifacts",
         "agents:run:*", "apps:use:*"],
        roles=[slug],
    )


def _degraded(legacy_role: str | None) -> EffectiveAccess:
    """What a failed/absent access lookup resolves to.

    Fail CLOSED unless the operator opted into the legacy mapping. See
    :func:`legacy_fallback_enabled` for why the default flipped.
    """
    if legacy_fallback_enabled():
        return legacy_access(legacy_role)
    return EffectiveAccess(is_active=False)


# ── Resolution ──────────────────────────────────────────────────────────────

_ACCESS_SQL = """
    SELECT u.id::text                       AS user_id,
           u.organization_id::text          AS organization_id,
           u.status                         AS status,
           u.role                           AS legacy_role,
           COALESCE(
               (SELECT array_agg(DISTINCT r.slug)
                  FROM user_role ur
                  JOIN org_role r ON r.id = ur.role_id
                 WHERE ur.user_id = u.id),
               ARRAY[]::text[]
           )                                AS roles,
           COALESCE(
               (SELECT array_agg(DISTINCT rp.permission)
                  FROM user_role ur
                  JOIN org_role_permission rp ON rp.role_id = ur.role_id
                 WHERE ur.user_id = u.id),
               ARRAY[]::text[]
           )                                AS role_permissions,
           COALESCE(
               (SELECT array_agg(o.permission || '=' || o.effect)
                  FROM user_permission_override o
                 WHERE o.user_id = u.id),
               ARRAY[]::text[]
           )                                AS overrides
      FROM app_user u
     WHERE lower(u.email) = :email
     LIMIT 1
"""


#: ACC-1 (``integrations_console.md`` §3.9.2): the integration rules of one org
#: and the group slugs of one member in it.
#:
#: ⚠️ **A separate statement, never a part of** :data:`_ACCESS_SQL`. A failure
#: there removes all access, and its "does not exist" text latches
#: ``_tables_missing`` until a restart. This read runs after the access row is
#: in hand, inside a savepoint, and its failure narrows integrations only
#: (:func:`read_integration_rules`).
#:
#: ``organization`` carries no row security. ``org_group`` has it since
#: migration 776, but a role that bypasses RLS reads every company. So the
#: statement names the org on both (R5). The org is the org of the member's ``app_user``
#: row, or the org of the run, never a request field. ``org_group_member``
#: has the row policy of ``user_role``, so this group read agrees with the
#: role read of :data:`_ACCESS_SQL`.
_INTEGRATION_RULES_SQL = """
    SELECT o.settings -> 'integration_access'    AS rules,
           COALESCE(
               (SELECT array_agg(DISTINCT g.slug)
                  FROM org_group_member gm
                  JOIN org_group g ON g.id = gm.group_id
                 WHERE gm.user_id = CAST(:uid AS uuid)
                   AND g.organization_id = o.id),
               ARRAY[]::text[]
           )                                    AS groups
      FROM organization o
     WHERE o.id = CAST(:org AS uuid)
"""


class IntegrationRules:
    """What :func:`read_integration_rules` found: the raw rules, the member's
    group slugs, and whether the read failed."""

    __slots__ = ("failed", "groups", "raw")

    def __init__(self, raw: object = None, groups: tuple[str, ...] = (),
                 failed: bool = False) -> None:
        self.raw = raw
        self.groups = groups
        self.failed = failed


async def read_integration_rules(
    session: object, org_id: object, user_id: object,
) -> IntegrationRules:
    """Read :data:`_INTEGRATION_RULES_SQL` on *session*. Never raises.

    The read runs in a savepoint (``begin_nested``), so a failed statement
    leaves the caller's transaction usable (H-249). A failure of any kind
    gives ``failed=True``, and the caller refuses integrations only. A blank
    org or member gives no rule: a member row with no org has no org to hold
    a rule.
    """
    try:
        org = str(org_id or "").strip()
        uid = str(user_id or "").strip()
        if not org or not uid:
            return IntegrationRules()
        from sqlalchemy import text

        async with session.begin_nested():  # type: ignore[attr-defined]
            row = (
                await session.execute(  # type: ignore[attr-defined]
                    text(_INTEGRATION_RULES_SQL), {"org": org, "uid": uid},
                )
            ).mappings().first()
        if row is None:
            return IntegrationRules()
        groups = tuple(str(g) for g in (row["groups"] or ()) if g)
        return IntegrationRules(row["rules"], groups)
    except Exception as exc:  # a fault narrows, it never escapes
        _log.warning("access.integration_rules_read_failed", error=type(exc).__name__)
        return IntegrationRules(failed=True)


async def _rules_for_row(session: object, row: object, org_id: object = None) -> IntegrationRules:
    """The rules for one access row, or none for a member who is not active.

    Never raises. *org_id* names the org when the caller holds it (the org of
    a run). Else the org is the org of the member's row. A missing row
    (``None``) gives no rule and reads nothing.
    """
    if row is None:
        return IntegrationRules()
    try:
        if row["status"] != "active":  # type: ignore[index]
            return IntegrationRules()
        org = org_id or row["organization_id"]  # type: ignore[index]
        uid = row["user_id"]  # type: ignore[index]
    except Exception as exc:
        _log.warning("access.integration_rules_row_unreadable", error=type(exc).__name__)
        return IntegrationRules(failed=True)
    return await read_integration_rules(session, org, uid)


def _apply_rules(access: EffectiveAccess, email: str, rules: IntegrationRules) -> EffectiveAccess:
    """The access after the integration rules (``integration_access.narrow``)."""
    return _narrow_by_rules(
        access, rules.raw, email=email, groups=rules.groups, read_failed=rules.failed,
    ).access


#: One row per address, bumped on every repeat knock. ``status`` is deliberately
#: NOT in the DO UPDATE arm: a denied address that keeps signing in must move
#: ``last_seen_at``/``attempt_count`` without returning to the owner's queue
#: (spec §6 done-when 9). ``first_seen_at`` is likewise never rewritten — "first
#: locked out at 16:21 yesterday" is the fact that makes the row legible.
_ACCESS_REQUEST_UPSERT_SQL = """
    INSERT INTO access_request (email, display_name)
    VALUES (:email, :name)
    ON CONFLICT (lower(email)) DO UPDATE
       SET last_seen_at  = now(),
           attempt_count = access_request.attempt_count + 1,
           display_name  = COALESCE(NULLIF(EXCLUDED.display_name, ''),
                                    access_request.display_name)
"""

#: Which organization an address is asking to join, by its email DOMAIN.
#:
#: ⚠️ **`organization` is the one table with NO row-level security** — it is the
#: tenant registry itself, so this read works on an UNBOUND session. That is
#: what breaks the chicken-and-egg: the knock has no tenant yet, and it cannot
#: get one from a table whose policy needs one.
#:
#: `domain IS NOT NULL` matters. Several organizations legitimately have no
#: domain set, and `lower(NULL) = lower('x')` is NULL rather than true — but
#: stating it keeps the intent readable and survives a future `DEFAULT ''`.
#:
#: SGN-3: it reads the claims of ``organization_domain`` AND the old column
#: ``organization.domain``, and the GROUP BY gives each organization once. The
#: old column stays, because a company of before SGN-3 has no claim row, and no
#: migration writes one.
#:
#: SGN-4a: a claim that is ``on`` and the old column are FIRM. A claim that is
#: ``off`` counts only when no company is firm, so a company with the join off
#: keeps its queue, and it never stops the queue of another company. With no
#: claim row, the answer is that of the old column alone, as before SGN-3.
#: ``:claims`` is false for a domain of the wide public list (§3.7), so no claim
#: takes such a domain. The old column keeps its own short list.
#:
#: ⚠️ It returns at most TWO rows on purpose. The caller refuses to route when
#: more than one organization claims a domain: guessing between two tenants is
#: how one customer's colleague lands in another customer's queue, and a
#: duplicate domain is a data defect somebody must fix, not a tie to break.
_ORG_FOR_DOMAIN_SQL = """
    WITH match AS (
        SELECT organization_id AS id, join_mode = 'on' AS firm FROM organization_domain
         WHERE domain = :domain AND CAST(:claims AS boolean)
        UNION ALL
        SELECT id, true AS firm FROM organization
         WHERE domain IS NOT NULL AND lower(domain) = :domain
    ), company AS (
        SELECT id, bool_or(firm) AS firm FROM match GROUP BY id
    )
    SELECT id FROM company
     WHERE firm OR NOT EXISTS (SELECT 1 FROM company WHERE firm)
     LIMIT 2
"""


#: Mail domains NOBODY owns, so a match on one means nothing.
#:
#: ⚠️ **The hole this closes.** A claim of a company domain has no proof that
#: the company owns the domain, before rung 6 of ``signin_and_joining.md``. An
#: organization that claimed ``gmail.com`` would receive the knock of every
#: Gmail user who ever signed in, learning their addresses. So a public domain
#: never claims a company, and it never matches one.
#:
#: ⚠️ This is the guard of the LIVE queue, for the old column. Each CLAIM uses
#: the wide list, ``public_mail.PUBLIC_MAIL_DOMAINS`` (SGN-3), so no claim row
#: holds a public domain. The wide list also names some real companies. So the
#: queue must not read it before an operator compares ``organization.domain``
#: with the list (``signin_and_joining.md`` §3.7). ``agent-email-assistant``
#: imports this name. Add a host to the wide list, never here.
_PUBLIC_MAIL_DOMAINS: frozenset[str] = frozenset({
    "gmail.com", "googlemail.com",
    "outlook.com", "hotmail.com", "live.com", "msn.com",
    "yahoo.com", "yahoo.co.in", "yahoo.co.uk", "ymail.com",
    "icloud.com", "me.com", "mac.com",
    "aol.com", "gmx.com", "gmx.net", "mail.com",
    "proton.me", "protonmail.com", "pm.me",
    "zoho.com", "yandex.com", "fastmail.com", "hey.com",
    "rediffmail.com",
})


async def _organization_for_email(email: str) -> str | None:
    """The organization whose domain matches this address, or ``None``.

    ``None`` means "no organization claims this domain", which is NOT an error:
    it is the answer for somebody who is not a colleague of any existing
    customer. Owner decision, 2026-09-24 — those people belong on the
    self-serve path that creates their own organization, and filing them into
    a customer's queue would both mislead the admin and leak that the address
    knocked.

    ⚠️ A **public** mail domain never routes, whatever the database says. See
    :data:`_PUBLIC_MAIL_DOMAINS`. The check happens BEFORE the query, so a row
    claiming ``gmail.com`` cannot route even once.
    """
    domain = email.rpartition("@")[2].strip().lower()
    if not domain:
        return None
    if domain in _PUBLIC_MAIL_DOMAINS:
        # Not logged per knock: on a deployment where colleagues sign in with
        # personal addresses this would be every sign-in, and a line that
        # fires constantly is one nobody reads. The outcome is identical to
        # "no organization claims this domain", which the caller already logs.
        return None
    try:
        rows = await _read_with_no_tenant(
            _ORG_FOR_DOMAIN_SQL,
            {"domain": domain, "claims": not is_public_mail_domain(domain)},
        )
    except Exception as exc:  # noqa: BLE001
        _log.warning(
            "access_request_org_lookup_failed",
            email=email, error=str(exc)[:200],
        )
        return None
    if len(rows) != 1:
        # 0 = nobody claims it. 2 = two tenants claim it, and picking one is
        # the leak described above.
        return None
    return str(rows[0][0])


async def _read_with_no_tenant(sql: str, params: dict[str, Any]) -> list[Any]:
    """One read of the domain claims, on a session with no tenant bound.

    A person who proved an address has no company yet, so no tenant can be
    bound. ``organization`` is RLS-exempt, and any session reads
    ``organization_domain`` (its policy opens SELECT only). This opens the one
    session of both domain readers, and it writes nothing.
    """
    from sqlalchemy import text

    factory = _get_session_factory()
    async with factory() as session:
        return list((await session.execute(text(sql), params)).fetchall())


# ── The domain claim: who can join a company by its domain (SGN-3) ───────────
#
# Spec: ``signin_and_joining.md`` §4.2. ``organization_domain`` holds one row
# for each domain that a company claimed. This module is the ONE reader and the
# ONE writer of the table. Fence: tests/unit/test_organization_domain_source.py.
#
# ⚠️ Any session reads the table, so RLS does not scope a SELECT to the bound
# tenant. Each read below that is for one company names that company. Only the
# bound tenant writes its own rows, and each write names the company too.

#: How many companies a person sees for one domain (§3.6).
JOIN_LIST_MAX = 5

#: The companies that a person of a domain can join, the one with the most
#: members first: the join is ``on``, and ``DOMAIN_JOIN_ORGS`` lists the
#: company. The flag is in the WHERE, so a company with the flag off never
#: takes a place of the five.
#:
#: ⚠️ The count reads ``org_membership`` and never ``app_user``. ``app_user`` is
#: under FORCE RLS, so this session with no tenant would count 0 for each
#: company, with no error.
#:
#: ``registry_status`` is the LAST word that the Console said (migration 177),
#: so it can be old. It only takes a dead company off this list. It never lets
#: a person in: the Console door of SGN-4b decides that. NULL means that the
#: Console never said a word, and such a company stays.
#:
#: It has no LIMIT. :func:`companies_open_to_domain` stops at the fifth company
#: that has an owner, and a LIMIT here would count one that has none.
_JOIN_ORGS_FOR_DOMAIN_SQL = """
    SELECT o.id::text AS id, o.display_name AS name,
           (SELECT count(*) FROM org_membership m
             WHERE m.organization_id = o.id AND m.status = 'active') AS members
      FROM organization_domain d
      JOIN organization o ON o.id = d.organization_id
     WHERE d.domain = :domain
       AND d.join_mode = 'on'
       AND (CAST(:every AS boolean) OR d.organization_id::text = ANY(CAST(:orgs AS text[])))
       AND COALESCE(lower(o.registry_status), '') NOT IN ('suspended', 'cancelled', 'deleted')
     ORDER BY members DESC, d.set_at, o.id
"""

#: The owner that the join list names: active, and the first one by the age of
#: the member row, so the answer is the same on each read. ⚠️ Run it on a
#: session that is BOUND to the company. ``user_role``, ``org_role`` and
#: ``app_user`` answer no row with no tenant. ``org_owner_of`` is not this read:
#: it hides a fault, and it can name an owner who left.
_ACTIVE_OWNER_SQL = """
    SELECT u.email
      FROM app_user u
      JOIN user_role ur ON ur.user_id = u.id
      JOIN org_role r   ON r.id = ur.role_id AND r.organization_id = u.organization_id
     WHERE u.organization_id = CAST(:org AS uuid)
       AND u.status = 'active'
       AND r.slug = 'owner'
     ORDER BY u.created_at, lower(u.email)
     LIMIT 1
"""

_DOMAIN_CLAIMS_SQL = """
    SELECT domain, join_mode = 'on' AS open FROM organization_domain
     WHERE organization_id = CAST(:org AS uuid)
     ORDER BY domain
"""

#: A claim that exists keeps its proof. The WHERE makes a second "on" touch no
#: row, so it moves no date and it writes no audit row.
_OPEN_DOMAIN_SQL = """
    INSERT INTO organization_domain AS d (organization_id, domain, join_mode, proof)
    VALUES (CAST(:org AS uuid), :domain, 'on', 'founder_address')
    ON CONFLICT (organization_id, domain) DO UPDATE
       SET join_mode = 'on', set_at = now()
     WHERE d.join_mode = 'off'
    RETURNING d.domain
"""

_CLOSE_DOMAINS_SQL = """
    UPDATE organization_domain
       SET join_mode = 'off', set_at = now()
     WHERE organization_id = CAST(:org AS uuid) AND join_mode = 'on'
    RETURNING domain
"""

_WITHDRAW_DOMAINS_SQL = """
    DELETE FROM organization_domain
     WHERE organization_id = CAST(:org AS uuid)
    RETURNING domain
"""


#: Is the join of this company on for this one domain? Any session reads the
#: table, so the company is a predicate here (SGN-4c).
_DOMAIN_IS_OPEN_SQL = """
    SELECT EXISTS (SELECT 1 FROM organization_domain
                    WHERE organization_id = CAST(:org AS uuid)
                      AND domain = :domain AND join_mode = 'on')
"""


class OpenCompany(TypedDict):
    """One company of the join list (§3.2 step 2)."""

    id: str
    name: str
    #: The address of one active owner, so a person can tell two companies apart.
    owner: str
    #: The active members. An owner is one of them, so it is never 0.
    members: int


async def companies_open_to_domain(email: str) -> list[OpenCompany]:
    """The companies that this address can join by its domain, at most five.

    SGN-4c calls it, after a proof of the address (§4.3), because the answer
    names an owner. A public domain matches nobody, and the check runs before
    the query. A company with no active owner takes no place: nobody there
    could answer for the join. A failure raises: the caller must not read "no
    company" from a database that is down.
    """
    domain = domain_of(email)
    if not domain or domain in PUBLIC_MAIL_DOMAINS:
        return []
    listed = domain_join_orgs()
    if not listed:
        return []
    rows = await _read_with_no_tenant(
        _JOIN_ORGS_FOR_DOMAIN_SQL,
        {"domain": domain, "every": "*" in listed, "orgs": sorted(listed)},
    )
    from sqlalchemy import text

    # At most five, one short session for each. An ownerless company adds one.
    found: list[OpenCompany] = []
    for org_id, name, members in rows:
        # The org comes from the registry row above, never from a request (R5).
        async with tenant_session(str(org_id)) as session:
            owner = (await session.execute(text(_ACTIVE_OWNER_SQL), {"org": org_id})).scalar()
        if owner is None:
            continue
        # The member mirror can miss a row, and an active owner is a member.
        found.append(OpenCompany(id=str(org_id), name=str(name), owner=str(owner),
                                 members=max(int(members), 1)))
        if len(found) == JOIN_LIST_MAX:
            break
    return found


async def domain_is_open(session: Any, org_id: str, email: str) -> bool:
    """Can a person with this address join THIS company by its domain, now?

    The list of :func:`companies_open_to_domain` is a read of before the press.
    The join asks again in its own transaction, and a sign-in that finishes a
    join asks too (SGN-4c). It reads the flag and the public list, as the list
    does. A failure raises.
    """
    domain = domain_of(email)
    if not domain or domain in PUBLIC_MAIL_DOMAINS or not domain_join_allowed(org_id):
        return False
    from sqlalchemy import text

    row = await session.execute(text(_DOMAIN_IS_OPEN_SQL), {"org": org_id, "domain": domain})
    return row.scalar() is True


async def domain_claims(session: Any, org_id: str) -> dict[str, bool]:
    """Each domain that this company claimed, in order of name, and if it is on."""
    from sqlalchemy import text

    rows = await session.execute(text(_DOMAIN_CLAIMS_SQL), {"org": org_id})
    return {str(row[0]): bool(row[1]) for row in rows.fetchall()}


class DomainNotClaimable(ValueError):
    """The address has no domain, or its domain is public. Nobody can claim it."""


async def open_company_to_domain(session: Any, org_id: str, email: str) -> list[str]:
    """Claim the domain of ``email`` for a company, with the join on.

    The caller passes the address of the SESSION, never a field of a request,
    and a session that is bound to ``org_id``. Returns the domains that
    changed: one, or none when the join was on already. A second company can
    claim the same domain (§3.6). Raises :class:`DomainNotClaimable`.
    """
    domain = domain_of(email)
    if not domain or domain in PUBLIC_MAIL_DOMAINS:
        raise DomainNotClaimable(domain or "")
    from sqlalchemy import text

    rows = await session.execute(text(_OPEN_DOMAIN_SQL), {"org": org_id, "domain": domain})
    return [str(row[0]) for row in rows.fetchall()]


async def close_company_to_domains(session: Any, org_id: str) -> list[str]:
    """Turn the join off for EACH domain of a company. The claims stay.

    Each domain, and not only the one of the caller: the owner who turned the
    join on can leave, and the next owner can have another domain. Returns the
    domains that changed. The members who joined keep their access.
    """
    from sqlalchemy import text

    rows = await session.execute(text(_CLOSE_DOMAINS_SQL), {"org": org_id})
    return [str(row[0]) for row in rows.fetchall()]


async def withdraw_company_domains(session: Any, org_id: str) -> list[str]:
    """Delete EACH domain claim of a company, on or off (SGN-4a, §10 risk 10).

    The company then holds no claim, so it leaves the join list and the request
    queue of those domains. ``organization.domain``, the old column, does not
    change. The members who joined keep their access. Returns the domains that
    went, and none on a second call. The caller writes the audit in the same
    transaction.
    """
    from sqlalchemy import text

    rows = await session.execute(text(_WITHDRAW_DOMAINS_SQL), {"org": org_id})
    return sorted(str(row[0]) for row in rows.fetchall())


async def _record_signin_request(email: str, display_name: str = "") -> None:
    """File an unprovisioned sign-in in ``access_request``. Best-effort.

    Spec: ``project-docs/specs/colleague_onboarding.md`` §6 (N6a).

    **Never raises, never changes the caller's answer.** The queue is a
    convenience for the owner; the refusal above it is the security answer, and
    a missing table, a full disk or a lock timeout must not turn "you have no
    access" into a 500. It opens its own short session rather than reusing the
    resolution one so a failed write cannot poison the read that produced it.

    Deliberately does **not** touch ``_tables_missing``: that flag means "the
    access model is not deployed" and permanently degrades every resolution.
    A deployment on which migration 143 has not run yet has a perfectly working
    access model and merely no queue, so it logs once per TTL and carries on.

    ``display_name`` is accepted and stored but the resolver has none to give —
    ``UserContext`` carries an email only. The column exists so an approval
    path (or a future IdP claim) can fill it; the UI falls back to the address.

    ⚠️ **IT RAN GUC-UNBOUND UNTIL 2026-09-24, AND THAT MEANT IT NEVER WROTE
    ANYTHING** (H-118). Measured on production: 20 failures in seven days,
    including the owner's own two addresses on 2026-09-23.

    `access_request` was swept into the tenancy retrofit like every other
    table. It carries
    ``organization_id uuid NOT NULL DEFAULT (current_setting('app.tenant_id',
    true))::uuid`` and ``FORCE ROW LEVEL SECURITY`` keyed on the same GUC. On
    an unbound session ``current_setting`` is ``''``, so the cast raised
    ``invalid input syntax for type uuid: ""`` and the best-effort ``except``
    swallowed it. **The queue could not record the one kind of person it
    exists to record.**

    Two bugs, and the second only shows after the first is fixed: even a
    successful insert would have been INVISIBLE, because the policy hides any
    row whose ``organization_id`` is not the reader's tenant.

    **Both close by binding the tenant instead of loosening the table.** The
    organization is resolved from the email domain first (see
    :func:`_organization_for_email`), then the upsert runs inside
    ``tenant_session(org_id)`` — the same ONE GUC seam (R5) the RBAC bridge
    above uses, and for the same reason. The ``DEFAULT`` then resolves to the
    right tenant, the ``WITH CHECK`` passes, and the admin of that
    organization sees the row in their Requests tab.

    📌 **No migration, and that is deliberate.** Making ``organization_id``
    nullable would have made the column mean two things and would have needed
    the RLS policy widened to match — a hole in the wall D15 rests on, cut to
    solve a problem that was never about the schema.
    """
    # ⚠️ INSIDE the guard, not before it. `_organization_for_email` catches its
    # own failures today, so putting this outside a `try` looked safe — but
    # that is safety by coincidence, and this function's contract is "never
    # raises, never changes the caller's answer". A bug in the lookup would
    # otherwise propagate into `resolve_access` and turn every unprovisioned
    # sign-in into a 500. Caught by
    # `test_a_registry_read_that_explodes_files_nothing_and_never_raises`,
    # which was written against the contract rather than against the code.
    try:
        org_id = await _organization_for_email(email)
    except Exception as exc:  # noqa: BLE001
        _log.warning(
            "access_request_org_lookup_failed",
            email=email, error=str(exc)[:200],
        )
        return
    if org_id is None:
        # Not a colleague of any existing customer. Owner decision 2026-09-24:
        # these people take the self-serve path that creates their OWN
        # organization, so there is no queue for this knock to join. Logged at
        # info because it is an ordinary outcome, not a failure — and named
        # distinctly so it can never be read as the H-118 defect returning.
        _log.info(
            "access_request_no_matching_org",
            email=email,
            detail=(
                "no organization claims this email domain — the caller belongs "
                "on the self-serve signup path, not in a customer's queue"
            ),
        )
        return
    try:
        from sqlalchemy import text  # noqa: PLC0415

        # tenant_session applies SET LOCAL app.tenant_id and commits on exit.
        # SET LOCAL, never SET: the engine pools connections, and a session
        # -scoped bind would follow the connection to its next borrower.
        async with tenant_session(org_id) as session:
            await session.execute(
                text(_ACCESS_REQUEST_UPSERT_SQL),
                {"email": email, "name": display_name},
            )
    except Exception as exc:  # noqa: BLE001
        _log.warning(
            "access_request_record_failed", email=email, error=str(exc)[:200],
        )


_ACCESS_REQUEST_STATUS_SQL = """
    SELECT status FROM access_request WHERE lower(email) = lower(:email)
"""


async def request_to_join(email: str, display_name: str, org_id: str) -> bool:
    """File a request in the queue of ONE company, for the join past the limit.

    ``signin_and_joining.md`` §4.4 (SGN-4c). The person picked the company, so
    this does not guess it from the domain, as :func:`_record_signin_request`
    must. The caller takes *org_id* from its own list, never from a request.

    True ONLY when an admin of that company can see a pending request now. An
    older answer (approved or denied) stays as it is, and the queue does not
    show it. A row in the queue of ANOTHER company also stops the write,
    because the address is unique over all companies. Each of those is False,
    and so is a fault. The caller must then never say "request sent".
    """
    try:
        from sqlalchemy import text  # noqa: PLC0415

        async with tenant_session(org_id) as session:
            await session.execute(
                text(_ACCESS_REQUEST_UPSERT_SQL), {"email": email, "name": display_name},
            )
            status = (
                await session.execute(text(_ACCESS_REQUEST_STATUS_SQL), {"email": email})
            ).scalar()
        return status == "pending"
    except Exception as exc:  # noqa: BLE001
        _log.warning("join_request_failed", org=org_id, error=str(exc)[:200])
        return False


# ── Identity shadow mirror (WS-29 H6 slice 1, MT-1a-2) — DARK ────────────────
#
# After H3's phase-4 RLS, identity resolution (which reads `app_user` on an
# UNBOUND session) bricks; H6 moves it onto the RLS-EXEMPT tables `user_identity`
# + `org_membership`. Before ANY read can move, those tables must be COMPLETE and
# kept CURRENT. Migration 159 seeded them once; migration 182 catches up the gap
# since; this keeps them current going forward by DUAL-WRITING on the two
# `app_user` write paths (`_BOOTSTRAP_OWNER_SQL` here, `_PROVISION_MEMBER_SQL` in
# the gateway admin package). It moves NO read — `app_user` stays authoritative —
# so this is dark by construction (`saas_multitenancy_handover.md` §H6).
#
# ⚠️ **Same SHAPE as `console_resolve._UPSERT_IDENTITY_SQL` / `_ORG_BY_SLUG_SQL`
# — the tenant-plane identity-write idiom — reused, not forked.** The constants
# are DEFINED here rather than imported from `console_resolve` on purpose:
# `test_console_dependency_boundary.py` caps that module's importers at the three
# sign-in-path callers because it allocates a SEAT (`resolve_for_signin`), and
# this dual-write allocates none. Two structurally-identical statements on the
# `(lower(email))` functional index cannot drift into two behaviours; a fourth
# `console_resolve` importer would break a farmable-cap fence.

#: One row per human, keyed on `lower(email)` (162's functional index; R10). The
#: `display_name` arm never blanks a stored name — same COALESCE as the Console
#: projection's upsert.
_MIRROR_IDENTITY_SQL = """
    INSERT INTO user_identity (email, display_name)
    VALUES (:email, :name)
    ON CONFLICT (lower(email)) DO UPDATE
       SET display_name = COALESCE(NULLIF(EXCLUDED.display_name, ''),
                                   user_identity.display_name),
           updated_at = now()
    RETURNING id::text AS id
"""

#: ⚠️ **CREATE-ONLY, and that is the load-bearing invariant (§H6:672-674).**
#: `ON CONFLICT (organization_id, user_id) DO NOTHING` — a membership already
#: mirrored is left EXACTLY as it was, and a human who belongs to a second org
#: gets a SECOND row rather than having the first rewritten. There is deliberately
#: NO `SET organization_id`: the invite path is "an account-takeover primitive
#: under two orgs", and an UPDATE of the identity's org between orgs is exactly
#: what this refuses. `resolved_at` is left NULL — a bootstrap/invite is NOT a
#: registry resolution (that column is `console_resolve`'s), and NULL is what 159
#: seeded and 182 backfills, so a dual-written row and a backfilled row match. No
#: `role` column exists on this table.
_MIRROR_MEMBERSHIP_SQL = """
    INSERT INTO org_membership (organization_id, user_id, status, joined_at)
    VALUES (CAST(:org AS UUID), CAST(:uid AS UUID), :status,
            CASE WHEN :status = 'active' THEN now() END)
    ON CONFLICT (organization_id, user_id) DO NOTHING
"""

#: §6(k)'s join key is the SLUG, never the Console's UUID. Same shape as
#: `console_resolve._ORG_BY_SLUG_SQL`; used only by the bootstrap caller, which
#: knows its org by slug rather than by id.
_MIRROR_ORG_BY_SLUG_SQL = "SELECT id::text AS id FROM organization WHERE slug = :slug"


async def mirror_identity_membership(
    *,
    email: str,
    display_name: str = "",
    org_id: str | None = None,
    org_slug: str | None = None,
    status: str = "active",
) -> None:
    """Mirror an ``app_user`` write into ``user_identity`` + ``org_membership``.

    Best-effort, and **never raises, never changes the caller's answer** — the
    exact posture of :func:`_record_signin_request` above, and for the same
    reason: ``app_user`` is authoritative and its write must be BYTE-IDENTICAL to
    today (`saas_multitenancy_handover.md` §H6). It opens its OWN short session
    rather than riding the caller's transaction so a failed shadow write cannot
    poison the authoritative one; **this function's own writes touch
    ``user_identity`` + ``org_membership``, which are RLS-EXEMPT, so THOSE need no
    tenant bind.** (The RBAC bridge it calls at the end writes RLS-FORCED tables and
    so DOES run GUC-bound — see :func:`_bridge_rbac_to_identity`; do not read this
    exemption as covering it.) A failure leaves the row for migration 182's
    idempotent catch-up to reconcile.

    Pass ``org_id`` when the caller already holds it (the invite path) or
    ``org_slug`` when it knows the org by name (the bootstrap path). One row per
    ``lower(email)`` in ``user_identity``; a create-only INSERT into
    ``org_membership`` that never moves an identity between orgs.

    ⚠️ **Create-only: this mirrors membership EXISTENCE, not later STATUS.** The
    ``ON CONFLICT DO NOTHING`` means a subsequent suspend / remove / reactivate
    (``members.py``, which mutates ``app_user.status`` and does NOT call this
    helper) is NOT propagated — ``org_membership.status`` drifts stale. Harmless
    while dark (no tenant-plane reader consumes it), but the H6 read-cutover MUST
    add status mirroring to those paths, or reconcile status against ``app_user``,
    before it reads ``org_membership.status`` — else a suspended member is
    admitted from a stale row. See migration 182's header and §H6.
    """
    email = (email or "").strip()
    if not email or "@" not in email:
        return
    identity_id: str | None = None
    bridge_org: str | None = None
    try:
        from sqlalchemy import text

        factory = _get_session_factory()
        async with factory() as session:
            resolved_org = org_id
            if resolved_org is None:
                if not org_slug:
                    return
                row = (
                    await session.execute(
                        text(_MIRROR_ORG_BY_SLUG_SQL), {"slug": org_slug}
                    )
                ).mappings().first()
                if row is None:
                    return
                resolved_org = row["id"]

            identity = (
                await session.execute(
                    text(_MIRROR_IDENTITY_SQL),
                    {"email": email, "name": display_name or ""},
                )
            ).mappings().first()
            if identity is None:
                return
            await session.execute(
                text(_MIRROR_MEMBERSHIP_SQL),
                {"org": str(resolved_org), "uid": identity["id"], "status": status},
            )
            await session.commit()
            identity_id = identity["id"]
            # The human's org — carried out of the (RLS-exempt) mirror session so
            # the RBAC bridge below can GUC-bind it. It equals the human's
            # `app_user.organization_id` (a human is in ONE org, migration 162), and
            # binding it is the ONLY way the bridge's UPDATEs can see the RLS-FORCED
            # RBAC rows; `app_user` cannot be re-read here to derive it (unbound → 0
            # rows). See `_bridge_rbac_to_identity`.
            bridge_org = str(resolved_org)
    except Exception as exc:
        _log.warning(
            "identity_mirror_failed", email=email, error=str(exc)[:200],
        )
        return

    # H6 slice 4 (D48) — the identity is now DURABLE, so bridge this human's RBAC
    # rows that were written BEFORE it existed. The canonical case is a
    # PROVISIONED owner: `provision_org_owner` (the tenant-plane SQL, migration
    # 180) INSERTs the owner's `user_role` with no identity yet to resolve, and
    # this mirror mints that identity only AFTER provisioning commits — so the
    # dual-write's identity-FIRST bridge (migration 184) never fired for it. A
    # bootstrap owner and any future RBAC-first order are the same shape. Running
    # the backfill HERE — inside the ONE identity-creation seam, called by
    # invite / approve / bootstrap AND now provision — closes every such case in
    # one place, robust to creation order. Separate best-effort step on its OWN
    # session, so a failure never touches the identity/membership write just
    # committed (see `_bridge_rbac_to_identity`).
    await _bridge_rbac_to_identity(
        email=email, identity_id=identity_id, org_id=bridge_org,
    )


# ── Identity shadow: RBAC re-key bridge (WS-29 H6 slice 4, D48) — DARK ──
#
# Migration 184 added a nullable `user_identity_id` to the three RBAC tables and
# DUAL-WRITES it on the five Python RBAC INSERTs (`set_roles`, `add_group_member`
# x2, `set_member_overrides`, `_BOOTSTRAP_OWNER_SQL`), each resolving the identity
# through the `lower(email)` bridge at INSERT time — the identity-FIRST order.
#
# There is a SIXTH RBAC INSERT the dual-write cannot reach: `provision_org_owner`
# (the tenant-plane SQL function, `infra/postgres/180_...:153-155`), which INSERTs
# the owner's `user_role` DURING provisioning — before any `user_identity` exists,
# because provisioning mints the owner's identity only AFTER it commits (via this
# module's mirror, called from the provision caller). That is the RBAC-FIRST order,
# and migration 184's one-shot backfill only catches rows that predate IT. So
# whenever the mirror ensures a human's identity, it ALSO backfills that human's
# existing RBAC rows here — closing the provisioned owner (who would otherwise get
# a NULL `user_role.user_identity_id` and, once IDENTITY_CUTOVER flips the role leg
# onto it, NO roles → locked out of their own org) and every future RBAC-first
# case in ONE place. `app_user.id` stays authoritative; this writes only the shadow
# column, which nothing reads yet (dark).
#
# ⚠️ **The bridge writes the three RLS-FORCED RBAC tables, so it runs GUC-BOUND —
# unlike the mirror's OWN writes above, which touch the RLS-EXEMPT `user_identity`
# / `org_membership` and need no bind.** `user_role` / `user_permission_override` /
# `org_group_member` all carry `FORCE ROW LEVEL SECURITY` keyed on
# `organization_id = current_setting('app.tenant_id', true)::uuid`
# (`generated/04_policies.sql`), so an UPDATE on an UNBOUND session sees the GUC as
# NULL → 0 visible rows → it silently no-ops (best-effort swallows it), leaving the
# provisioned owner's `user_identity_id` NULL — the same class of bug as slice 3b's
# unbound resolve. The fix binds `app.tenant_id` to the human's org (a human is in
# ONE org — `app_user` is globally unique on `lower(email)`, migration 162) via the
# ONE GUC seam `tenant_session()` (`SET LOCAL`, so it never leaks back to the pool),
# so the UPDATE sees + writes the rows. The org is the mirror's already-resolved
# org (== the human's `app_user.organization_id`); it CANNOT be re-derived by
# reading `app_user` here, because that read is itself unbound → 0 rows (the H3
# rehearsal's chicken-and-egg, `test_the_unbound_tenant_discovery_read_returns_
# nothing`). This same GUC-bind requirement binds ANY H6 write path that touches an
# RLS-FORCED table — see migration 179's "REVISIT AT H3" note and 184's header.

#: The three RBAC tables D48 re-keys.
_BRIDGE_RBAC_TABLES = ("user_role", "user_permission_override", "org_group_member")

#: One scoped UPDATE per RBAC table, via the SAME `lower(email)` bridge migration
#: 184 uses (RBAC.user_id → app_user.id → lower(email) → identity), narrowed to
#: ONE human and setting ONLY the still-NULL shadow column — never a grant key, so
#: it can never move a role/permission/group membership, and `IS NULL` makes a
#: re-run touch zero rows (idempotent). `table` is a fixed literal from the tuple
#: above, never request input.
#:
#: ⚠️ **These UPDATEs target RLS-FORCED tables, so they run inside
#: `tenant_session()` bound to the human's org** (see `_bridge_rbac_to_identity`):
#: unbound, FORCE RLS makes each match 0 rows. Neither statement names
#: `organization_id` — the bound tenant is what makes the row visible (USING) and
#: the unchanged `organization_id` is what passes WITH CHECK.
_BRIDGE_RBAC_SQL: tuple[str, ...] = tuple(
    f"""
    UPDATE {table} rbac
       SET user_identity_id = CAST(:identity AS uuid)
      FROM app_user au
     WHERE rbac.user_id = au.id
       AND lower(au.email) = lower(:email)
       AND rbac.user_identity_id IS NULL
    """
    for table in _BRIDGE_RBAC_TABLES
)


async def _bridge_rbac_to_identity(
    *, email: str, identity_id: str, org_id: str | None,
) -> None:
    """Backfill a human's existing RBAC rows' ``user_identity_id`` (H6 slice 4).

    Called by :func:`mirror_identity_membership` AFTER the identity is durable, so
    the "RBAC row created before the identity existed" order — a PROVISIONED owner
    (`provision_org_owner`'s ``user_role`` INSERT), a bootstrap owner, any future
    one — ends with the shadow column populated, matching migration 184's
    dual-write of the identity-FIRST order. One scoped UPDATE per RBAC table via
    the same ``lower(email)`` bridge, setting ONLY ``user_identity_id`` and only
    where it is still NULL: idempotent, moves no grant, and never overwrites a
    value 184 or a dual-write already set correctly.

    ⚠️ **GUC-BOUND, because the three RBAC tables are RLS-FORCED.** ``user_role`` /
    ``user_permission_override`` / ``org_group_member`` all carry ``FORCE ROW LEVEL
    SECURITY`` keyed on ``organization_id = current_setting('app.tenant_id',
    true)::uuid`` (``generated/04_policies.sql``). Run UNBOUND, each UPDATE sees the
    GUC as NULL → 0 visible rows → it silently no-ops and the provisioned owner's
    ``user_identity_id`` stays NULL — the SAME class as slice 3b's unbound resolve,
    NOT the exempt-table case the mirror's own ``user_identity`` / ``org_membership``
    writes are (those legitimately need no bind). So this runs inside the ONE GUC
    seam :func:`acb_common.db.tenant_session` (``SET LOCAL app.tenant_id`` — never a
    session ``SET``, so it cannot leak to the next pooled borrower), bound to
    ``org_id`` = the human's org. That org is threaded in from the mirror's
    already-resolved org (== the human's ``app_user.organization_id``; a human is in
    ONE org — ``app_user`` is globally unique on ``lower(email)``, migration 162).
    It is NOT re-derived by reading ``app_user`` here: that read is itself unbound →
    0 rows, the chicken-and-egg the H3 rehearsal pins
    (``test_the_unbound_tenant_discovery_read_returns_nothing``). The UPDATE writes
    ONLY ``user_identity_id`` (never ``organization_id``), so the bound tenant makes
    the rows visible (USING) and the unchanged ``organization_id`` passes WITH CHECK.

    Best-effort, and **never raises, never changes the caller's answer** — the
    exact posture of :func:`mirror_identity_membership`. It opens its OWN short
    session via the shared engine seam (``tenant_session`` → ``get_session_factory``
    — no new connection site and no second GUC-application path, R5) AFTER the
    identity commit, so a failure here (e.g. a deployment where migration 184 has
    not yet added the column, or no org to bind) is logged and swallowed and can
    never roll back the identity/membership write. DARK: it writes only the shadow
    column, which nothing reads yet.
    """
    email = (email or "").strip()
    if not email or "@" not in email or not identity_id or not org_id:
        return
    try:
        from sqlalchemy import text

        # tenant_session applies SET LOCAL app.tenant_id for org_id and commits on
        # exit; the UPDATEs run inside that one bound transaction. Reusing it keeps
        # this to the ONE GUC seam (R5) — no set_config re-implementation here.
        async with tenant_session(str(org_id)) as session:
            for sql in _BRIDGE_RBAC_SQL:
                await session.execute(
                    text(sql), {"identity": str(identity_id), "email": email},
                )
    except Exception as exc:
        _log.warning(
            "identity_rbac_bridge_failed", email=email, error=str(exc)[:200],
        )


# ── Identity shadow: forward STATUS mirror (WS-29 H6 slice 3a, D48) — DARK ────
#
# Slice 1's `mirror_identity_membership` above is CREATE-ONLY: `ON CONFLICT DO
# NOTHING` mirrors membership EXISTENCE and never touches an existing row. So the
# lifecycle paths that mutate `app_user.status` — `members.py`'s suspend / remove
# / reactivate, and approve's invited→active transition — did NOT propagate, and
# `org_membership.status` drifted STALE (migration 182's header + §H6:671-681
# document this as a latent P0 for the read cutover). D48 (2026-08-22, owner-
# ratified) mirrors status FORWARD into the RLS-EXEMPT `org_membership.status`,
# because reconciling from `app_user` post-RLS is impossible — the identity leg
# reads UNBOUND while `app_user` is RLS-forced. STILL DARK: no reader consumes
# `org_membership.status` yet (that is slice 3b).

#: ⚠️ **A SCOPED UPDATE of an EXISTING (org, identity) row — it NEVER creates a
#: row and NEVER moves an identity between orgs (§H6:672-674; R7).** It sets ONLY
#: `status` (and `joined_at` on activation, exactly as the authoritative
#: `app_user` write does — see `members.update_member` / `_PROVISION_MEMBER_SQL`).
#: `organization_id` and `user_id` appear ONLY in the WHERE and are NEVER in a
#: SET clause; the identity is resolved by `lower(email)` (162's functional
#: index; R10) inside the predicate. If no membership row exists (a member who
#: predates the shadow, or whose slice-1 existence mirror failed) the UPDATE
#: no-ops (0 rows) — existence is the reconcile migration's + slice-1's job, and
#: the status path must never mint a row. `last_active_at` is deliberately NOT
#: written: the `app_user` status write does not touch it either, so mirroring it
#: would make the shadow DIVERGE from what it mirrors rather than converge.
_MIRROR_STATUS_SQL = """
    UPDATE org_membership
       SET status = :status,
           joined_at = CASE WHEN :status = 'active'
                            THEN COALESCE(joined_at, now())
                            ELSE joined_at END
     WHERE organization_id = CAST(:org AS UUID)
       AND user_id = (
           SELECT id FROM user_identity WHERE lower(email) = lower(:email)
       )
"""


async def mirror_membership_status(
    *,
    email: str,
    org_id: str,
    status: str,
) -> None:
    """Propagate an ``app_user`` status change into ``org_membership.status``.

    WS-29 H6 slice 3a (D48), DARK. The forward half of the status-drift the
    slice-1 create-only mirror left open: ``members.py``'s suspend / remove /
    reactivate and approve's invited→active transition mutate ``app_user.status``
    and the create-only :func:`mirror_identity_membership`
    (``ON CONFLICT DO NOTHING``) never touches the existing row, so
    ``org_membership.status`` drifted stale (§H6:671-681, migration 182's header).

    Best-effort, and **never raises, never changes the caller's answer** — the
    exact posture of :func:`mirror_identity_membership` and
    :func:`_record_signin_request`, and for the same reason: ``app_user`` is
    authoritative and its write must be BYTE-IDENTICAL to today
    (`saas_multitenancy_handover.md` §H6). It opens its OWN short session rather
    than riding the caller's transaction, so a failed shadow write cannot poison
    the authoritative one; the shadow tables are RLS-EXEMPT, so no tenant bind is
    needed.

    ⚠️ **Preserves slice 1's invariant: this is a SCOPED UPDATE of an EXISTING
    (org, identity) row.** It updates ONLY ``status`` (and ``joined_at`` on
    activation); it never writes ``organization_id`` or ``user_id`` and so can
    never move an identity between orgs (R7 — fenced by
    ``test_h6_identity_shadow.py``). A missing membership row is a 0-row no-op:
    the status path never creates a row.
    """
    email = (email or "").strip()
    if not email or "@" not in email or not org_id or not status:
        return
    try:
        from sqlalchemy import text

        factory = _get_session_factory()
        async with factory() as session:
            await session.execute(
                text(_MIRROR_STATUS_SQL),
                {"status": status, "org": str(org_id), "email": email},
            )
            await session.commit()
    except Exception as exc:
        _log.warning(
            "identity_status_mirror_failed", email=email, error=str(exc)[:200],
        )


# ── Invited-member promotion, TENANT plane (WS-30/31 CP-2f, D50.3) ───────────
#
# The other half of D50.3. The Console promotes its registry membership at first
# resolve (`store.activate_invited_member`); WITHOUT this twin the colleague then
# hits the tenant plane still `invited` and dead-ends at the AccessGate: flag-OFF
# reads `app_user.status == "active"` (:~873) and flag-ON's identity leg filters
# `m.status = 'active'` (`_IDENTITY_LEG_SQL`) — both fail closed on 'invited',
# which is correct for every OTHER status and wrong only for the person the org
# explicitly invited and whose sign-in the Console just ADMITTED. So the
# promotion fires only at sign-in completion, `POST /signin/resolve`, after
# `decision.admit`: in the route itself, or in `acb_auth.landing` when
# `SIGNIN_LANDING_ENABLED` is on (SGN-1). One request takes one of the two. It mirrors where the registry does it, and NEVER on the
# per-request access path (the same farmable-surface argument that keeps the
# resolve itself off `_with_resolved_access`).

#: The status of this email's ``app_user`` row in ONE org, when it is
#: ``active`` or ``invited``. Run inside ``tenant_session(org)``: ``app_user``
#: is RLS-FORCED, and the org is also a predicate, so the bind never widens it.
_APP_USER_STATUS_IN_ORG_SQL = """
    SELECT status
      FROM app_user
     WHERE lower(email) = lower(:email)
       AND organization_id = CAST(:org AS uuid)
       AND status IN ('active', 'invited')
     LIMIT 1
"""


async def repair_shadow_membership(
    *, email: str, org_id: str, display_name: str = "",
) -> bool:
    """Mirror a missing shadow membership for a real ``app_user`` of *org_id*.

    Task 6336, the verifier's P1. Every ``app_user`` writer makes the shadow row
    only through :func:`mirror_identity_membership`, which is best-effort. When
    it failed, the sign-in resolve used to repair the row with its own INSERT.
    That INSERT also made a membership for a person who is NOT a member
    (Fault 2), so the resolve now asks here first. This function mirrors ONLY
    when the org holds an ``active`` or ``invited`` ``app_user`` row for the
    email, with that row's status, through the one mirror seam. A person of
    another tenant has no such row, so nothing is written for them.

    True when it called the mirror. Never raises: a failed read answers False,
    and the caller then writes nothing.
    """
    email = (email or "").strip()
    if not email or not org_id:
        return False
    try:
        from sqlalchemy import text  # noqa: PLC0415

        async with tenant_session(org_id) as session:
            status = (
                await session.execute(
                    text(_APP_USER_STATUS_IN_ORG_SQL),
                    {"email": email, "org": org_id},
                )
            ).scalar_one_or_none()
    except Exception as exc:  # noqa: BLE001
        _log.warning("shadow_repair_read_failed", error=str(exc)[:200])
        return False
    if status is None:
        return False
    await mirror_identity_membership(
        email=email, display_name=display_name, org_id=org_id, status=str(status),
    )
    return True


#: Is this person an ``active`` or ``invited`` member of this tenant org?
#: Task 6336 (Fault 2). ``console_resolve._record_answer`` writes its
#: projection only for a "yes", and touches the row with the UPDATE below.
OWN_MEMBERSHIP_SQL = """
    SELECT ui.id::text AS uid
      FROM user_identity ui
      JOIN org_membership m ON m.user_id = ui.id
     WHERE lower(ui.email) = :email
       AND m.organization_id = CAST(:org AS UUID)
       AND m.status IN ('active', 'invited')
     LIMIT 1
"""

#: `resolved_at` moves and NOTHING else is rewritten — clause 8. An UPDATE of
#: the row that exists, never an INSERT (task 6336, Fault 2). The column
#: default of `org_membership.status` is `'active'` (159_control_plane.sql),
#: and with IDENTITY_CUTOVER on, an active row IS tenant access. So an INSERT
#: in the resolve made a Console answer into a tenant grant.
TOUCH_OWN_MEMBERSHIP_SQL = """
    UPDATE org_membership
       SET resolved_at = now()
     WHERE organization_id = CAST(:org AS UUID)
       AND user_id = CAST(:uid AS UUID)
       AND status IN ('active', 'invited')
"""

#: The orgs this address is INVITED to, read UNBOUND from the RLS-EXEMPT shadow
#: (`user_identity ⋈ org_membership` — the identity-plane tables, readable
#: pre-bind by design). `status = 'invited'` is load-bearing: suspended, removed
#: and active rows never surface here, so they can never be promoted.
_INVITED_MEMBERSHIPS_SQL = """
    SELECT m.organization_id::text AS org_id
      FROM user_identity ui
      JOIN org_membership m ON m.user_id = ui.id
     WHERE lower(ui.email) = lower(:email)
       AND m.status = 'invited'
"""

#: The authoritative half. `app_user` is RLS-FORCED post-H3, so this runs inside
#: `tenant_session(org)` (the ONE GUC seam, R5) — the bind narrows visible rows
#: to that org, and the `AND status = 'invited'` guard lives in the UPDATE's own
#: WHERE, same discipline as the Console's `activate_invited_member`: the
#: natural "anything not active → activate" silently un-suspends people, the
#: exact failure `colleague_onboarding.md` §6 predicted. Same SET shape as the
#: admin approve writer (`members.py` — `status`, `updated_at = now()`).
_PROMOTE_APP_USER_SQL = """
    UPDATE app_user
       SET status = 'active', updated_at = now()
     WHERE lower(email) = lower(:email)
       AND status = 'invited'
"""


async def promote_invited_member(*, email: str) -> None:
    """Activate an ``invited`` member on the TENANT plane at sign-in completion.

    D50.3's tenant half (the registry half is the Console's
    ``activate_invited_member``, fired inside the same resolve that admitted this
    sign-in). Best-effort, and **never raises, never changes the resolve
    answer** — the posture of every mirror in this module: a failed promotion
    leaves the person ``invited`` and they see the same AccessGate screen as
    before this existed, which is the fail-closed direction.

    Idempotent by construction: a second sign-in finds no ``invited`` shadow row
    and does nothing. Multi-org note: ``app_user`` holds one row for an address,
    and ``provision_member`` refuses an address of another org. So the loop below
    promotes at most one org. ⚠️ The Console's multi-org arm is no guard here:
    since task 7052 it admits a person who is active in one org and only invited
    to another.

    R11: the email is the AUTHENTICATED session's (the route's ``UserContext``),
    never a body field; the org comes from the exempt shadow the invite itself
    wrote, never from request input.
    """
    email = (email or "").strip()
    if not email or "@" not in email:
        return
    try:
        from sqlalchemy import text

        factory = _get_session_factory()
        async with factory() as session:
            rows = (
                await session.execute(
                    text(_INVITED_MEMBERSHIPS_SQL), {"email": email}
                )
            ).mappings().all()
        for row in rows:
            org_id = str(row["org_id"])
            # tenant_session applies SET LOCAL app.tenant_id and commits on
            # exit — the ONE GUC seam (R5), same usage as the RBAC bridge above.
            async with tenant_session(org_id) as session:
                result = await session.execute(
                    text(_PROMOTE_APP_USER_SQL), {"email": email}
                )
                promoted = result.rowcount or 0
            # Forward the shadow the same way every other status change does —
            # reuse, not a fork; it stamps joined_at on activation and its own
            # WHERE scopes to (org, identity).
            await mirror_membership_status(
                email=email, org_id=org_id, status="active"
            )
            if promoted:
                _log.info(
                    "invited_member_promoted", email=email, org=org_id,
                )
    except Exception as exc:
        _log.warning(
            "invited_member_promotion_failed", email=email, error=str(exc)[:200],
        )
    finally:
        # OB-0d (task 1350): an earlier resolve in this process may have cached
        # the person as invited or refused (60 s). Drop the entry AFTER the
        # commit, in every outcome, so the first /auth/me reads the new status.
        # A failed promotion leaves them invited, and the next read says so.
        invalidate(email)


# ── The person row of an address, for the landing (SGN-1, task 6614) ─────────


@dataclass(frozen=True)
class PersonRow:
    """The one ``app_user`` row of an address: the org and the status."""

    org_id: str
    status: str


class PersonReadFailed(RuntimeError):
    """The person row could not be read. It never means "no row"."""


#: The orgs that MAY hold this address, read UNBOUND from the RLS-EXEMPT shadow.
#: Every status, because the landing must see a paused or a removed person. The
#: shadow status is not the answer: :data:`_PERSON_STATUS_SQL` reads that.
_PERSON_ORGS_SQL = """
    SELECT m.organization_id::text AS org_id
      FROM user_identity ui
      JOIN org_membership m ON m.user_id = ui.id
     WHERE lower(ui.email) = lower(:email)
     ORDER BY m.organization_id
"""

#: The status of the address in ONE org, any status. ``app_user`` is RLS-FORCED,
#: so this runs inside ``tenant_session(org)``. The org is a predicate too.
_PERSON_STATUS_SQL = """
    SELECT status
      FROM app_user
     WHERE lower(email) = lower(:email)
       AND organization_id = CAST(:org AS uuid)
     LIMIT 1
"""


async def read_person_row(email: str) -> PersonRow | None:
    """The person row of *email*, in any status, or None when none is found.

    ``signin_and_joining.md`` §4.1, the tenant step of the landing.

    ⚠️ **An unbound read of ``app_user`` returns zero rows under FORCE RLS**, so
    it would read each member as "nobody". This finds the org first, from the
    RLS-EXEMPT shadow, and then confirms the status inside
    ``tenant_session(org)``. A shadow row whose org holds no ``app_user`` row (a
    purge orphan) is not a person row.

    ⚠️ **The shadow is best effort, so its absence is not proof.** When it names
    no org, this also asks :func:`resolve_identity`, the read that the gate of
    each request uses. So the landing never says "nobody" about a person whom
    that gate would let in.

    Raises:
        PersonReadFailed: a read failed, or two orgs hold the address. A
            caller must refuse. It must never read this as "no row".
    """
    email = (email or "").strip()
    if not email or "@" not in email:
        raise PersonReadFailed("no address")
    try:
        from sqlalchemy import text

        factory = _get_session_factory()
        async with factory() as session:
            orgs = [
                str(o) for o in (
                    await session.execute(text(_PERSON_ORGS_SQL), {"email": email})
                ).scalars().all()
            ]
        found = await _person_rows_in(email, orgs)
        if not found:
            _, gate_org = await resolve_identity(email)
            if identity_read_failed():
                raise PersonReadFailed("the identity read failed")
            if gate_org and gate_org not in orgs:
                found = await _person_rows_in(email, [gate_org])
    except PersonReadFailed:
        raise
    except Exception as exc:
        raise PersonReadFailed(str(exc)[:200]) from exc
    if len(found) > 1:
        # `app_user_email_lower_key` forbids this until rung 5 (PLN-26). Then a
        # chooser picks the company, and this function never does.
        raise PersonReadFailed("two organizations hold this address")
    return found[0] if found else None


async def gate_opens(email: str, org_id: str) -> bool:
    """Would the gate of each request put *email* in *org_id*?

    With ``IDENTITY_CUTOVER`` on, that gate reads the ``org_membership`` shadow
    and not ``app_user``. One failed mirror then leaves an active member with an
    ``invited`` shadow, and the landing would open a company that each request
    refuses. So the landing asks here before it says "open".

    Raises:
        PersonReadFailed: the read failed. A caller must refuse.
    """
    try:
        if identity_cutover_enabled():
            _, gate_org = await resolve_identity(email)
            if identity_read_failed():
                raise PersonReadFailed("the identity read failed")
            return gate_org == org_id
        return await is_active_member(email, org_id, strict=True)
    except IdentityUnavailable as exc:
        raise PersonReadFailed(str(exc)[:200]) from exc


async def _person_rows_in(email: str, orgs: list[str]) -> list[PersonRow]:
    """The ``app_user`` row of *email* in each of *orgs*, one bind for each org."""
    from sqlalchemy import text

    found: list[PersonRow] = []
    for org_id in orgs:
        async with tenant_session(org_id) as session:
            status = (
                await session.execute(
                    text(_PERSON_STATUS_SQL), {"email": email, "org": org_id},
                )
            ).scalar_one_or_none()
        if status is not None:
            found.append(PersonRow(org_id=org_id, status=str(status)))
    return found


# ── Identity shadow: PURGE closure (WS-29 H6 orphan-closure, D48) — DARK ──────
#
# The mirror image of `mirror_identity_membership`. A member PURGE
# (`gateway/routes/admin/members.purge_member`) deletes the authoritative
# `app_user` row and every credential/grant, but the create-only slice-1 mirror
# never removed the RLS-EXEMPT shadow — so a purged ACTIVE member left an active
# `org_membership` ORPHAN (identity present, no `app_user`). While dark that is
# harmless (nothing reads `org_membership.status`), but the moment the H6 read
# cutover stops gating on `app_user` that orphan is a wrong-ADMIT, and reconcile
# 183 CANNOT fix it (it joins `app_user`, which is gone). This closes it at the
# SOURCE by deleting ONLY THIS org's `org_membership` row.
#
# ⚠️ **The purge NEVER deletes `user_identity` — that is load-bearing, not an
# omission (R7 fence: `no-user_identity-delete-on-purge`,
# `test_h6_identity_shadow.py`).** Deleting the GLOBAL identity on the human's
# LAST membership was a check-then-cascade RACE: the `NOT EXISTS` re-eval runs on
# the purge's ORIGINAL snapshot and cannot see a concurrent (other-org,
# same-human) membership committed in between, so `org_membership.user_id ...
# ON DELETE CASCADE` then erased that OTHER org's row — org A's purge wiping org
# B's member, the exact cross-tenant erasure this closure was meant to make
# impossible. A membership-less `user_identity` row is instead HARMLESS: the read
# cutover's identity leg reads `user_identity ⋈ org_membership`, so an identity
# with zero memberships resolves to no org → no access (fail-closed), and a later
# re-join reuses it via `ON CONFLICT (lower(email))`. Dropping the identity
# delete removes the race BY CONSTRUCTION; global `user_identity`
# lifecycle/pruning of the membership-less leftover is deferred to slice 5's
# atomic mirror+prune (§H6).

#: Delete THIS org's membership for the identity resolved by `lower(email)`
#: (162's functional index; R10). Scoped to `(org, identity)` — it removes at
#: most the one row and never another org's membership for the same human.
_PURGE_MEMBERSHIP_SQL = """
    DELETE FROM org_membership m
     USING user_identity ui
     WHERE m.user_id = ui.id
       AND lower(ui.email) = lower(:email)
       AND m.organization_id = CAST(:org AS UUID)
"""


async def purge_identity_shadow(*, email: str, org_id: str) -> None:
    """Remove THIS org's identity-shadow membership for a member being PURGED.

    WS-29 H6 orphan-closure (D48), DARK. The mirror image of
    :func:`mirror_identity_membership`: where provisioning create-only-INSERTs
    the shadow, a purge deletes ONLY the org's ``org_membership`` row — the
    active shadow the read cutover would otherwise wrong-ADMIT (a member of
    another org keeps every one of their memberships untouched, because this is
    scoped to ``(org, identity)``).

    ⚠️ **It NEVER deletes ``user_identity``, and that is deliberate (R7 fence:
    ``no-user_identity-delete-on-purge``).** Deleting the GLOBAL identity on the
    human's LAST membership was a check-then-cascade RACE: the ``NOT EXISTS``
    re-eval ran on the purge's ORIGINAL snapshot and could not see a concurrent
    (other-org, same-human) membership committed in between, so
    ``org_membership.user_id ... ON DELETE CASCADE`` then erased that OTHER org's
    row — org A's purge wiping org B's member. A membership-less ``user_identity``
    is HARMLESS instead: the read cutover's identity leg reads
    ``user_identity ⋈ org_membership``, so zero memberships resolve to no org →
    no access (fail-closed), and a later re-join reuses the row via
    ``ON CONFLICT (lower(email))``. Global ``user_identity`` lifecycle/pruning of
    the membership-less leftover is deferred to slice 5's atomic mirror+prune
    (§H6).

    Best-effort, and **never raises, never changes the caller's answer** — the
    exact posture of :func:`mirror_identity_membership` /
    :func:`mirror_membership_status`, and for the same reason: ``app_user`` is
    authoritative and the purge transaction must be untouched by a shadow write.
    It opens its OWN short session AFTER the authoritative purge has committed,
    so a failed shadow delete cannot poison (or roll back) the irreversible
    purge; the shadow tables are RLS-EXEMPT, so no tenant bind is needed.

    ⚠️ **A failed best-effort delete is NOT self-healed by migration 182/183.**
    182 only ``INSERT ... DO NOTHING`` (it never deletes) and 183
    ``UPDATE ... FROM app_user`` joins the now-purged ``app_user`` row, so
    neither can reach a purge orphan (stated in 183's header, §H6 and
    ``members.py``). If this throws after the authoritative purge commits, the
    active ``org_membership`` shadow orphan REMAINS — closing that
    swallowed-failure window is slice 5's atomic prune (or a dedicated
    purge-reconcile), so the failure is logged rather than silently trusted to
    reconcile.
    """
    email = (email or "").strip()
    if not email or "@" not in email or not org_id:
        return
    try:
        from sqlalchemy import text

        factory = _get_session_factory()
        async with factory() as session:
            await session.execute(
                text(_PURGE_MEMBERSHIP_SQL),
                {"email": email, "org": str(org_id)},
            )
            await session.commit()
    except Exception as exc:
        _log.warning(
            "identity_shadow_purge_failed", email=email, error=str(exc)[:200],
        )


async def resolve_access(
    email: str | None,
    *,
    legacy_role: str | None = None,
    use_cache: bool = True,
    record_request: bool = False,
) -> EffectiveAccess:
    """Resolve a member's effective access by email.

    An unknown email resolves to no access. A suspended or removed member
    resolves to no access regardless of the roles still on their row — the
    status check is not a filter on the query but a property of the result, so
    a stale cache entry can never outlive a suspension by more than the TTL.

    ``record_request`` opts the caller into filing an unprovisioned email as a
    sign-in request. It defaults to **False** and must stay that way: this
    function is not sign-in-only. ``routes/rooms.py`` fans it out over room
    participants' emails and :func:`resolve_session_access` folds it over
    session subjects — neither is somebody knocking at the front door, and
    filing them would fill the owner's queue with people who never tried to
    sign in. Exactly one function passes it: ``acb_auth.deps._resolve_and_bind``,
    which runs per authenticated request, and for ``deps.member_context`` (a
    WhatsApp member's own message, WS-47 WAC-10c, also the member knocking).
    See spec §6 done-when 3.
    """
    global _tables_missing

    _role_read_failed.set(False)
    if not email:
        return EffectiveAccess(is_active=False)
    key = email.lower().strip()

    if use_cache:
        cached = _cache_get(key)
        if cached is not None:
            return cached

    if _tables_missing:
        return _degraded(legacy_role)

    try:
        from sqlalchemy import text  # noqa: PLC0415

        # H6 slice 3b — the ROLE LEG session. Under H3 phase-4 RLS ``app_user``
        # is FORCE-RLS'd, so when the cutover is ON and ``deps._with_resolved_access``
        # has already bound the tenant (the identity leg resolved the org), this
        # read MUST run on a session whose ``app.tenant_id`` GUC is set — else RLS
        # returns zero rows and a live member resolves ``is_active=False``, the
        # total-lockout brick the cutover exists to fix. Reuse the ONE GUC seam
        # (``tenant_session`` → ``set_config``, db.py); do NOT apply the GUC a
        # second way (R5). Flag OFF — or ON with nothing bound (a background
        # fan-out over someone else's email) — is byte-identical to today: a raw
        # unbound session, no GUC, ``app_user`` read by email as it always was.
        if identity_cutover_enabled() and current_tenant() is not None:
            session_cm = tenant_session()
        else:
            session_cm = _get_session_factory()()
        async with session_cm as session:
            row = (
                await session.execute(text(_ACCESS_SQL), {"email": key})
            ).mappings().first()
            # ACC-1: the integration rules, as their own statement in a
            # savepoint. `_rules_for_row` never raises, so a fault here can
            # never reach the `except` below (no lockout, no latch). A
            # missing row gives no rule and reads nothing.
            rules = await _rules_for_row(session, row)
    except Exception as exc:  # noqa: BLE001
        # A pool or connect TIMEOUT is not "no access". It raises, and the
        # auth dependency answers 503 (2026-10-07, see IdentityUnavailable).
        _raise_if_pool_timeout(exc, "access")
        # WS-55 EA-3a: an outage is recorded for branch 0 (role_read_failed).
        # The answer to THIS caller does not change: it still degrades.
        if db_busy.is_db_outage(exc):
            _role_read_failed.set(True)
        # Distinguish "migration hasn't run" (degrade to legacy, permanently)
        # from a transient DB blip (degrade for this request only).
        message = str(exc).lower()
        if "does not exist" in message or "undefinedtable" in message:
            _tables_missing = True
            _log.error(
                "access_tables_missing",
                detail=(
                    "apply infra/postgres/130_org_access_control.sql. Members "
                    "resolve to NO ACCESS until it runs; set "
                    "ACCESS_LEGACY_FALLBACK=1 to degrade to the legacy "
                    "executive/employee mapping instead."
                ),
            )
        else:
            _log.warning("access_resolve_failed", error=str(exc))
        return _degraded(legacy_role)

    if row is None:
        # Authenticated by the IdP but not provisioned here. No access, and
        # deliberately not auto-provisioned: an admin invites people. Logged
        # loudly because the 2026-07-30 lockout was exactly this branch firing
        # silently — the operator saw a dead-end screen with no server-side
        # trace of WHO was being refused or WHY. Cached like every other
        # resolution, so the warning fires once per TTL, not per request.
        _log.warning(
            "access_unprovisioned_signin",
            email=key,
            detail=(
                "authenticated by the IdP but has no app_user row — an owner "
                "must invite them via /settings/members (or see "
                "ensure_owner_bootstrap if NOBODY holds owner)"
            ),
        )
        # The log line above is what the 2026-07-30 lockout needed and what
        # 2026-08-04 proved insufficient: 53 of them for one address over 18
        # hours, and nothing read them back. AFTER the log, never instead of
        # it, and only for a real sign-in (see the docstring).
        if record_request:
            await _record_signin_request(key)
        refused = EffectiveAccess(is_active=False)
        if use_cache:
            _cache_put(key, refused)
        return refused

    overrides: list[tuple[str, str]] = []
    for entry in row["overrides"] or []:
        perm, _, effect = str(entry).rpartition("=")
        if perm and effect in ("allow", "deny"):
            overrides.append((perm, effect))

    access = build_access(
        row["role_permissions"] or [],
        overrides,
        roles=row["roles"] or [],
        is_active=row["status"] == "active",
    )
    # ACC-1: a rule only narrows. A failed read refuses integrations, and that
    # answer is not cached, so the next request reads again.
    access = _apply_rules(access, key, rules)

    if use_cache and not rules.failed:
        _cache_put(key, access)
    return access


#: ⚠️ **H6 slice 3b — the IDENTITY LEG (DARK behind ``IDENTITY_CUTOVER``).**
#: The tenant-discovery read that resolves *which tenant* and *is this member
#: live*, from the RLS-EXEMPT ``user_identity ⋈ org_membership ⋈ organization``
#: — the SAME tables (and unbound posture) ``console_resolve._READ_SQL`` already
#: reads at sign-in, reused not forked. Filtered to an ACTIVE membership: a
#: suspended / removed / invited member (or one with no shadow row) resolves to
#: no org, so nothing binds and the bound role leg then refuses — fail-closed.
#: Returns ``id``/``org`` under the SAME column aliases as the ``app_user`` read
#: below, so :func:`resolve_identity` is source-agnostic. NEVER names
#: ``app_user`` (FORCE-RLS'd → 0 rows unbound, the brick this replaces). The
#: status filter is only SAFE because the orphan-closure slice keeps
#: ``org_membership`` free of purged/rolled-back ghosts (§H6).
#:
#: ⚠️ **``LIMIT 2``, not ``LIMIT 1`` — the P2a multi-org-safe fetch.** A human
#: may hold an ACTIVE membership in more than one org, and console-created
#: memberships leave ``joined_at`` NULL, so the old ``ORDER BY joined_at DESC …
#: LIMIT 1`` would tiebreak on ``slug`` and silently bind the WRONG org.
#: Fetching TWO lets :func:`resolve_identity` decide by COUNT: exactly one
#: active membership binds; MORE THAN ONE with no disambiguating host is the
#: WorkspaceChooserRequired / deny case (host-based selection is MT-1f, not this
#: slice). The ``ORDER BY o.slug`` only stabilises the two-row window; it never
#: DECIDES which org wins, because two rows always deny.
_IDENTITY_LEG_SQL = """
    SELECT ui.id::text AS id,
           o.id::text  AS org
      FROM user_identity ui
      JOIN org_membership m ON m.user_id = ui.id
      JOIN organization o   ON o.id = m.organization_id
     WHERE lower(ui.email) = :email
       AND m.status = 'active'
     ORDER BY o.slug
     LIMIT 2
"""


async def resolve_identity(email: str | None) -> tuple[str | None, str | None]:
    """Return ``(user_id, organization_id)`` for an email, or ``(None, None)``.

    ⚠️ **``(None, None)`` means "the read worked and nobody matched", or that
    the read failed and** :func:`identity_read_failed` **says so.** The two
    have opposite meanings to the person waiting: one is "an administrator has
    to add you", the other is "try again in a moment". They were the same
    return value until 2026-09-20, and the second was being reported as the
    first — see the ``except`` block for the measurement. A read that timed
    out waiting for a connection raises :class:`IdentityUnavailable` instead
    (2026-10-07).

    ⚠️ **H6 slice 3b — the read cutover, DARK behind ``IDENTITY_CUTOVER``.** This
    is the tenant-DISCOVERY read on the sign-in path
    (``deps._with_resolved_access``): it runs UNBOUND, because the tenant is what
    it resolves, so after H3's phase-4 RLS the default ``app_user`` read returns
    ZERO rows (``app_user`` is FORCE-RLS'd) and sign-in bricks. With
    :func:`identity_cutover_enabled` ON it reads :data:`_IDENTITY_LEG_SQL` — the
    RLS-EXEMPT ``user_identity ⋈ org_membership ⋈ organization``, filtered to an
    ACTIVE membership — and ``deps`` binds the resolved tenant BEFORE the bound
    role leg (:func:`resolve_access`) reads ``app_user``. Flag OFF is
    byte-identical to today: the same ``app_user`` statement, so the shadow is
    never consulted while the flag is unset.

    ⚠️ **The returned ``user_id`` is id-space-dependent (P2b).** OFF it is
    ``app_user.id``; ON it is the RLS-EXEMPT ``user_identity.id`` — a stable
    per-human identity id, a DIFFERENT UUID space. It is an opaque identity token
    for display/correlation only (``/auth/me`` surfaces it), never an
    ``app_user`` foreign key: the backend keys on email, and the org is the
    second element, bound before :func:`resolve_access`'s ``app_user`` read.

    ⚠️ **Multi-org SAFE, never silently-wrong (P2a).** A human with exactly ONE
    active membership binds it. A human with >1 active membership and no
    disambiguating host resolves to ``(None, None)`` — the deny / chooser case
    (host-based selection is MT-1f); this NEVER arbitrarily picks one.
    """
    if not email:
        return None, None
    # ⚠️ Cleared on the way IN, not only set on the way out. A task that
    # handled a failing request before this one must not leave the flag
    # standing and turn the next member's genuine "no membership" into a
    # "try again" they can never satisfy.
    _identity_read_failed.set(False)
    key = email.lower().strip()
    try:
        from sqlalchemy import text  # noqa: PLC0415

        factory = _get_session_factory()
        async with factory() as session:
            if identity_cutover_enabled():
                # P2a: fetch up to TWO active memberships and decide by COUNT —
                # exactly one binds; zero is "not a member"; more than one is the
                # deny / WorkspaceChooserRequired case, never an arbitrary bind.
                rows = (
                    await session.execute(
                        text(_IDENTITY_LEG_SQL), {"email": key},
                    )
                ).mappings().all()
                if len(rows) != 1:
                    return None, None
                return rows[0]["id"], rows[0]["org"]
            # Flag OFF — byte-identical to today: the single ``app_user`` read.
            row = (
                await session.execute(
                    text(
                        "SELECT id::text AS id, organization_id::text AS org "
                        "FROM app_user WHERE lower(email) = :email LIMIT 1"
                    ),
                    {"email": key},
                )
            ).mappings().first()
    except Exception as exc:  # noqa: BLE001
        # A pool or connect TIMEOUT raises (2026-10-07). Every route then
        # answers 503, not only a tenant-scoped one, so `/auth/me` cannot
        # report "no org" for it. See IdentityUnavailable.
        _raise_if_pool_timeout(exc, "identity")
        # 🔴 **THE OUTAGE THAT BECAME AN ACCUSATION. It happened.**
        #
        # This block used to log and `return None, None`. Its own comment said
        # the two cases "have to differ somewhere, and a log line is the
        # cheapest place" — but a log line is read by US, and the person is
        # told, in so many words, that they belong to no organization.
        #
        # Measured on production 2026-09-20: eleven of these in six hours, and
        # ten `tenant.unbound` 403s beside them, every one carrying
        # `tenant_had_user_header: True` — a signed-in member with a healthy
        # membership. The exception underneath was always the same:
        #
        #     asyncpg.exceptions.InternalServerError: (EMAXCONNSESSION)
        #     max clients reached in session mode — max clients are limited
        #     to pool_size: 15
        #
        # The owner saw "This account is not a member of any organization"
        # while looking at their own board.
        #
        # ⚠️ **So it RAISES now, and the old fear was the wrong way round.**
        # The comment said raising "would brick sign-in on a transient blip".
        # Returning `(None, None)` does not un-brick it — the request fails
        # either way. All the swallow bought was a WRONG REASON. A 503 that
        # says "we could not reach your workspace, try again" is honest and
        # retryable; a 403 that says "you are not a member" sends the person
        # to an administrator over a connection-pool limit.
        #
        # ⚠️ Still swallowed — routes that need no tenant must keep degrading
        # gracefully, and raising here broke them. What changes is that the
        # reason is now RECORDED, so the one place that turns "no tenant" into
        # a sentence for a person can tell the two cases apart.
        _identity_read_failed.set(True)
        _log.exception(
            "auth.identity_resolve_failed",
            extra={"identity_email_present": True},
        )
        return None, None
    if row is None:
        # The genuine case, and the ONLY one that now reaches the 403: the
        # read worked and nobody matched.
        return None, None
    return row["id"], row["org"]


# ── H-232b — the (email, org) reads of a run gate (task 1712) ───────────────
#
# :func:`resolve_identity` answers "which ONE org is this person in". With
# ``IDENTITY_CUTOVER`` on, a person with two active memberships has no answer,
# and PLN-Q5 (2026-11-02) allows that person. So a gate that already knows the
# run's org asks the narrower question: "is this person an active member of
# THIS org". Fence: ``tests/unit/test_member_of_org_read.py`` (R8) and
# ``tests/unit/test_root_agent_first_party.py``.
#
# Both reads open ``tenant_session(org)``, bound to the org they ask about.
# The statements name the org as a predicate too, so the bind can never widen
# a read. It only keeps the ``app_user`` reads working under phase-4 RLS, and
# it adds no unbound factory open (``test_db_engine_seam.py``).

#: Flag ON. The RLS-EXEMPT tables of :data:`_IDENTITY_LEG_SQL`, with the org as
#: a predicate.
_MEMBER_OF_ORG_IDENTITY_SQL = """
    SELECT 1
      FROM user_identity ui
      JOIN org_membership m ON m.user_id = ui.id
     WHERE lower(ui.email) = :email
       AND m.organization_id = CAST(:org AS uuid)
       AND m.status = 'active'
     LIMIT 1
"""

#: Flag OFF. The ``app_user`` row that the flag-OFF :func:`resolve_identity`
#: reads, with the org as a predicate. ``app_user`` is unique on
#: ``lower(email)`` (migration 162), so this is "the person's one org is
#: :org". The status test matches ``resolve_access``'s ``is_active``.
_MEMBER_OF_ORG_APP_USER_SQL = """
    SELECT 1
      FROM app_user
     WHERE lower(email) = :email
       AND organization_id = CAST(:org AS uuid)
       AND status = 'active'
     LIMIT 1
"""

#: The role read of :data:`_ACCESS_SQL`, limited to the ``app_user`` row of
#: ONE org. The roles of a person are the roles of their ``app_user`` row, and
#: that row is in one org only. So the access "in org X" is that row's access
#: when the row is in X, and no access when it is not.
_ACCESS_IN_ORG_SQL = _ACCESS_SQL.replace(
    "WHERE lower(u.email) = :email",
    "WHERE lower(u.email) = :email\n       AND u.organization_id = CAST(:org AS uuid)",
)
if _ACCESS_IN_ORG_SQL == _ACCESS_SQL:  # pragma: no cover - import-time guard
    raise RuntimeError("_ACCESS_IN_ORG_SQL: the org predicate did not apply")


async def active_member_in(
    session: Any, email: str, org_id: str, *, both: bool = False,
) -> bool:
    """The read of :func:`is_active_member` on an open *session* that is bound
    to *org_id*. A read error goes up, so the caller can roll back.

    For a caller that holds a transaction already (``foreman_enroll.trade``,
    SRV-2a). The agent edge has ONE database connection, so a second session
    there would wait for the first one.

    With *both*, the ``app_user`` row of the organization must be active too
    while ``IDENTITY_CUTOVER`` is on. An admin writes that row, and the identity
    tables are a copy of it. So a copy that is late lets nobody in. The roles of
    a person come from the same row, so a person with no such row has no access
    here (:data:`_ACCESS_IN_ORG_SQL`).
    """
    from sqlalchemy import text

    reads = [_MEMBER_OF_ORG_APP_USER_SQL]
    if identity_cutover_enabled():
        reads = [_MEMBER_OF_ORG_IDENTITY_SQL, *(reads if both else ())]
    params = {"email": email.lower().strip(), "org": str(org_id).strip()}
    for sql in reads:
        if (await session.execute(text(sql), params)).first() is None:
            return False
    return True


async def is_active_member(
    email: str | None, org_id: str | None, *, strict: bool = False,
) -> bool:
    """True only when the read worked and *email* is an active member of *org_id*.

    The gate of a run already holds the run's org (bound server-side, never
    from the request), so it asks about that one org. A person with an active
    membership in two orgs passes for each of the two (PLN-Q5).

    * ``IDENTITY_CUTOVER`` **ON**: reads :data:`_MEMBER_OF_ORG_IDENTITY_SQL`,
      the RLS-EXEMPT ``user_identity ⋈ org_membership``. An invited, suspended
      or removed membership answers False.
    * ``IDENTITY_CUTOVER`` **OFF**: reads :data:`_MEMBER_OF_ORG_APP_USER_SQL`,
      the same ``app_user`` table as the flag-OFF :func:`resolve_identity`,
      with the org and the active status as predicates. The read runs on
      ``tenant_session(org_id)`` (see below), not on an unbound session.
      ``app_user`` holds one org per person, so the answer is that of H-232's
      org compare.

    Both run on ``tenant_session(org_id)``. The GUC changes nothing for the
    RLS-EXEMPT tables. For ``app_user`` it keeps the read working under
    phase-4 RLS, where H-232's unbound read found no row.

    **Fails CLOSED.** A blank email or org, an org that is not a UUID, a
    missing table and any read error answer False. A pool or connect timeout
    raises :class:`IdentityUnavailable`, as in the neighbouring reads, and the
    caller refuses. It never sets :func:`identity_read_failed`, because only
    the sign-in path reads that flag.

    With *strict* (WS-STU I10b-1), a read error raises
    :class:`IdentityUnavailable` too, so the caller can tell a fault from a
    true no. Only the pause check of a live trigger
    (``routes/workflows/publish.trigger_pause``) passes it. The default stays
    as above.
    """
    if not email or not org_id:
        return False
    try:
        org = str(org_id).strip()
        async with tenant_session(org) as session:
            return await active_member_in(session, email, org)
    except Exception as exc:
        _raise_if_pool_timeout(exc, "member_of_org")
        _log.warning("auth.member_of_org_failed", error=str(exc)[:200])
        if strict:
            raise IdentityUnavailable("member_of_org") from exc
        return False


async def resolve_access_in_org(
    email: str | None, org_id: str | None, *, strict: bool = False,
) -> EffectiveAccess:
    """The access of *email* in *org_id*, or no access. Never cached.

    :func:`resolve_access` reads the roles of the person's ``app_user`` row by
    email alone, so it answers with the roles of the person's OWN org, which
    need not be the run's org. This read is the same statement with the org as
    a predicate (:data:`_ACCESS_IN_ORG_SQL`). The row is in one org only, so a
    person whose row is in another org has no access here.

    The session is ``tenant_session(org_id)``, the one GUC seam, in both flag
    states, because ``app_user`` is FORCE-RLS'd after H3. The org predicate
    is in the statement too, so before phase 4 the answer is the same.

    **Fails CLOSED.** It never falls back to the legacy role map. A blank email
    or org, no row, a missing table and a read error give
    ``EffectiveAccess(is_active=False)``. A pool or connect timeout raises
    :class:`IdentityUnavailable`.

    With *strict* (STU-E9a), a read error raises :class:`IdentityUnavailable`
    too, so the caller can tell a fault from a true no. Only the Studio timer
    scan passes it. It disarms a timer on a true no, and keeps the arm on a
    fault. The default stays as above.
    """
    refused = EffectiveAccess(is_active=False)
    if not email or not org_id:
        return refused
    key = email.lower().strip()
    org = str(org_id).strip()
    rules = IntegrationRules()
    try:
        from sqlalchemy import text

        async with tenant_session(org) as session:
            row = (
                await session.execute(
                    text(_ACCESS_IN_ORG_SQL), {"email": key, "org": org},
                )
            ).mappings().first()
            # ACC-1: the rules of THIS org, in a savepoint. Never raises.
            if row is not None:
                rules = await _rules_for_row(session, row, org)
    except Exception as exc:
        _raise_if_pool_timeout(exc, "access_in_org")
        _log.warning("auth.access_in_org_failed", error=str(exc)[:200])
        if strict:
            raise IdentityUnavailable("access_in_org") from exc
        return refused
    if row is None:
        return refused
    overrides: list[tuple[str, str]] = []
    for entry in row["overrides"] or []:
        perm, _, effect = str(entry).rpartition("=")
        if perm and effect in ("allow", "deny"):
            overrides.append((perm, effect))
    return _apply_rules(build_access(
        row["role_permissions"] or [],
        overrides,
        roles=row["roles"] or [],
        is_active=row["status"] == "active",
    ), key, rules)


#: The most members of one :func:`members_with_feature` read: one page of names.
MAX_MEMBERS_AT_ONCE = 50


def _access_of_members_sql() -> str:
    """:data:`_ACCESS_SQL` for many addresses of the BOUND org, with the address
    in each row. The org is the GUC of the session and never a parameter, so no
    caller can name another org. An unbound session finds no row."""
    out = _ACCESS_SQL
    for old, new in (
        ("SELECT u.id::text ", "SELECT lower(u.email) AS email,\n           u.id::text "),
        ("WHERE lower(u.email) = :email\n     LIMIT 1",
         "WHERE lower(u.email) = ANY(CAST(:emails AS text[]))\n"
         "       AND u.organization_id ="
         " CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"),
    ):
        if out.count(old) != 1:
            raise RuntimeError(f"_ACCESS_SQL changed shape. It must hold {old!r} once.")
        out = out.replace(old, new)
    return out


_ACCESS_OF_MEMBERS_SQL = _access_of_members_sql()


async def members_with_feature(
    session: object, emails: Iterable[str], slug: str,
) -> frozenset[str]:
    """Which of *emails* may open the feature *slug* in the org of *session*.

    The batch form of ``resolve_access_in_org(..).can_use_feature(slug)``, for a
    caller that holds a ``tenant_session(org)`` and must not open one for each
    member (WS-STU SHARE-3a-1). One read of :data:`_ACCESS_OF_MEMBERS_SQL`, and
    :func:`build_access` is the only matcher. The answer holds folded addresses.
    A person with no row in the bound org, or who is not active, is not in it.

    It answers for a FEATURE only. It does not read the integration rules of
    the org (:func:`_rules_for_row`), which narrow ``integrations:`` alone.

    ⚠️ It is a statement of its own. Under READ COMMITTED it can see a role
    that is newer than an earlier read of the caller. It is never cached, and
    it is for a screen that names people. It is no gate for a request.

    An error reaches the caller, because the transaction is then broken too. It
    never becomes "no access", which would be a false statement about a person.
    More than :data:`MAX_MEMBERS_AT_ONCE` addresses raise ``ValueError``."""
    wanted = sorted({e.strip().lower() for e in emails} - {""})
    if len(wanted) > MAX_MEMBERS_AT_ONCE:
        raise ValueError(f"at most {MAX_MEMBERS_AT_ONCE} members in one read")
    if not wanted:
        return frozenset()
    from sqlalchemy import text

    rows = (
        await session.execute(  # type: ignore[attr-defined]
            text(_ACCESS_OF_MEMBERS_SQL), {"emails": wanted},
        )
    ).mappings().all()
    found = set()
    for row in rows:
        split = [str(entry).rpartition("=") for entry in row["overrides"] or []]
        access = build_access(
            row["role_permissions"] or [],
            [(perm, effect) for perm, _, effect in split
             if perm and effect in ("allow", "deny")],
            roles=row["roles"] or [],
            is_active=row["status"] == "active",
        )
        if access.can_use_feature(slug):
            found.add(str(row["email"]))
    return frozenset(found)


_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

#: What decides the access of each ACTIVE member of the bound org: the ids of the
#: roles and the overrides, as two ``text[]``, a type that asyncpg knows. Each part is one pass over a table, so
#: 5,000 members cost no 15,000 lookups.
_ACCESS_PARTS_SQL = f"""
    SELECT lower(u.email) AS email, held.roles, own.overrides
      FROM app_user u
      LEFT JOIN (SELECT ur.user_id,
                        array_agg(ur.role_id::text ORDER BY ur.role_id) AS roles
                   FROM user_role ur GROUP BY ur.user_id) held ON held.user_id = u.id
      LEFT JOIN (SELECT o.user_id,
                        array_agg(o.permission || '=' || o.effect
                                  ORDER BY o.permission, o.effect) AS overrides
                   FROM user_permission_override o GROUP BY o.user_id) own ON own.user_id = u.id
     WHERE u.organization_id = {_BOUND_ORG}
       AND u.status = 'active'
"""

#: The slug and the permissions of each role that a member of the bound org holds.
_ROLES_HELD_SQL = f"""
    SELECT r.id::text AS id, r.slug, array_agg(rp.permission) AS permissions
      FROM org_role r LEFT JOIN org_role_permission rp ON rp.role_id = r.id
     WHERE r.id IN (SELECT ur.role_id FROM user_role ur JOIN app_user u ON u.id = ur.user_id
                     WHERE u.organization_id = {_BOUND_ORG})
     GROUP BY r.id, r.slug
"""


async def org_with_feature(session: object, slug: str) -> frozenset[str]:
    """The folded address of EACH active member of the org of *session* who may
    open the feature *slug* (WS-STU SHARE-1g-1).

    The form of :func:`members_with_feature` for a count over the whole org, and
    each word of its text holds here: a feature only, a statement of its own, never
    cached, no gate, and an error reaches the caller. :func:`build_access` is the
    only matcher. It runs once for each different set of roles and overrides, so
    the cost follows these sets and not the members. Fence:
    ``test_access_of_members_r8.py`` compares the two forms."""
    from sqlalchemy import text

    roles = {r["id"]: r for r in (
        await session.execute(text(_ROLES_HELD_SQL))  # type: ignore[attr-defined]
    ).mappings().all()}
    opens: dict[tuple[tuple[str, ...], tuple[str, ...]], bool] = {}
    found = set()
    for row in (
        await session.execute(text(_ACCESS_PARTS_SQL))  # type: ignore[attr-defined]
    ).mappings().all():
        parts = (tuple(row["roles"] or ()), tuple(row["overrides"] or ()))
        if parts not in opens:
            held = [roles[i] for i in parts[0] if i in roles]
            split = [entry.rpartition("=") for entry in parts[1]]
            opens[parts] = build_access(
                [p for r in held for p in r["permissions"] if p],
                [(perm, effect) for perm, _, effect in split
                 if perm and effect in ("allow", "deny")],
                roles=[r["slug"] for r in held],
                is_active=True,
            ).can_use_feature(slug)
        if opens[parts]:
            found.add(str(row["email"]))
    return frozenset(found)


#: The id of the organization with a given slug. ``organization`` carries no
#: RLS policy (it is the tenant registry itself), so this read needs no bind.
#: It finds the tenant that :data:`_ORG_OWNER_SQL` must then be bound to.
_ORG_ID_BY_SLUG_SQL = """
    SELECT o.id::text AS id FROM organization o WHERE o.slug = :slug LIMIT 1
"""

#: The address that holds ``owner`` in the organization with a given slug. Joins
#: user_role → org_role('owner') → app_user, scoped to the org by slug. One row
#: is returned because an org has one owner in practice; ``LIMIT 1`` makes the
#: read total even if a historical co-owner exists.
#:
#: ⚠️ ``user_role`` and ``app_user`` are FORCE-RLS'd (``generated/04_policies.sql``).
#: This statement must run on a session BOUND to the org (``tenant_session(org)``);
#: unbound it returns no row for every org (task 4174).
_ORG_OWNER_SQL = """
    SELECT au.email AS email
      FROM organization o
      JOIN org_role r ON r.organization_id = o.id AND r.slug = 'owner'
      JOIN user_role ur ON ur.role_id = r.id
      JOIN app_user au ON au.id = ur.user_id
     WHERE o.slug = :slug
     LIMIT 1
"""


async def org_owner_of(slug: str | None) -> str | None:
    """Return the email that OWNS the organization with this ``slug``, or ``None``.

    A plain identity READ, the sibling of :func:`resolve_identity`, placed here
    for CP-2c step 0's pre-flight ``SlugTaken`` classification — the read analogue
    of the Console's ``membership_of``, so a self-serve signup can classify a
    taken slug BEFORE any write, exactly as migration 180's create-only guard
    refuses it at write time (``saas_multitenancy.md`` §11 slice 7). ``None`` for
    an unknown slug, an unplaced slug, or a slug whose org has no owner yet (the
    crash-resume shape — not a conflict). **This read is UX-only, not the
    boundary:** it never raises (a lookup error resolves to ``None``, matching
    :func:`resolve_identity`'s posture), so on a transient failure it returns
    ``None`` = "not taken" and the signup proceeds to the write — where
    migration 180's guard is the authoritative refusal (``SlugOwnedByAnother``).
    Degrading open here trades a friendly pre-flight "that name is taken" for a
    hard write-time error on the rare read failure; it can never admit a hijack,
    because the DB-level guard, not this read, is what enforces create-only.
    """
    if not slug:
        return None
    try:
        from sqlalchemy import text

        # Step 1, unbound: the slug → the org id. ``organization`` has no policy.
        factory = _get_session_factory()
        async with factory() as session:
            org_id = (
                await session.execute(text(_ORG_ID_BY_SLUG_SQL), {"slug": slug})
            ).scalar()
        if org_id is None:
            return None
        # Step 2, BOUND to that org (task 4174). ``user_role`` and ``app_user``
        # are FORCE-RLS'd, so an unbound read saw no owner for ANY org, and
        # ``reconcile_console_mirror`` skipped every tenant-born org as "no
        # owner". The ONE GUC seam (``tenant_session`` → SET LOCAL, R5); the
        # org comes from the registry row above, never from request input.
        async with tenant_session(str(org_id)) as session:
            row = (
                await session.execute(text(_ORG_OWNER_SQL), {"slug": slug})
            ).mappings().first()
    except Exception:
        return None
    if row is None:
        return None
    return row["email"]


#: The organization a person already belongs to, by their globally-unique
#: ``app_user`` row. ``app_user`` is unique on ``lower(email)`` since migration
#: 162, so one address is a member of at most one organization; the join carries
#: the org's ``slug`` and ``display_name`` back so a caller can NAME the caller's
#: OWN org without a second read.
_MEMBERSHIP_SQL = """
    SELECT o.slug         AS slug,
           o.display_name AS display_name
      FROM app_user au
      JOIN organization o ON o.id = au.organization_id
     WHERE lower(au.email) = :email
     LIMIT 1
"""

#: The RLS-EXEMPT read of the same fact, the one sign-in already trusts
#: (:data:`_IDENTITY_LEG_SQL`).
#:
#: 🔴 **Measured on production, 2026-09-26.** `app_user` is FORCE-RLS'd and
#: this pre-flight runs UNBOUND, so :data:`_MEMBERSHIP_SQL` sees ZERO rows for
#: a member of any organization. `vjvarada@hathilabs.com` owns Hathi Labs LLP,
#: the pre-flight answered "not a member", and the write then failed on RLS.
#: The person was told "sign-in is temporarily unavailable", nine times.
_MEMBERSHIP_IDENTITY_SQL = """
    SELECT o.slug         AS slug,
           o.display_name AS display_name
      FROM user_identity ui
      JOIN org_membership m ON m.user_id = ui.id
      JOIN organization o   ON o.id = m.organization_id
     WHERE lower(ui.email) = :email
       AND m.status = 'active'
     ORDER BY o.slug
     LIMIT 1
"""


#: Two rows, so that a person of two organizations gives no answer.
_SESSION_ORG_SQL = """
    SELECT o.id::text AS id, o.slug AS slug
      FROM user_identity ui
      JOIN org_membership m ON m.user_id = ui.id
      JOIN organization o   ON o.id = m.organization_id
     WHERE lower(ui.email) = :email
       AND m.status = 'active'
     LIMIT 2
"""


async def active_org_of(email: str) -> tuple[str, str] | None:
    """``(org_id, slug)`` of the ONE organization where *email* works on this box.

    ``None`` for nobody, and for more than one. It reads the RLS-exempt identity
    tables, so it needs no tenant. A failed read raises: the caller says what a
    missing answer means. Unlike :func:`membership_of` it never picks one of two.
    """
    from sqlalchemy import text

    factory = _get_session_factory()
    async with factory() as session:
        rows = (await session.execute(
            text(_SESSION_ORG_SQL), {"email": email.lower().strip()},
        )).mappings().all()
    return (rows[0]["id"], rows[0]["slug"]) if len(rows) == 1 else None


async def org_slug_of(org_id: str) -> str | None:
    """The slug of one organization of this box. A failed read raises."""
    from sqlalchemy import text

    async with tenant_session(org_id) as session:
        return (await session.execute(
            text("SELECT slug FROM organization WHERE id = CAST(:org AS uuid)"), {"org": org_id},
        )).scalar_one_or_none()


async def membership_of(email: str | None) -> tuple[str, str] | None:
    """Return ``(org_slug, org_display_name)`` for the org this email belongs to.

    A plain identity READ, the sibling of :func:`org_owner_of` and
    :func:`resolve_identity`, placed here for CP-2c step 0a's ``AlreadyMember``
    pre-flight — the tenant-plane analogue of the Console's ``membership_of``.
    It reads ``app_user ⋈ organization``; ``app_user`` is globally unique on
    ``lower(email)`` (migration 162), so a hit is the caller's ONE own
    organization. Returns the caller's OWN org (slug + display_name), or
    ``None``.

    ``None`` means **"not a member"** — no ``app_user`` row, or a row with a
    NULL ``organization_id``. It is the answer a self-serve signup pre-flight
    wants: *nobody by this address yet, proceed*.

    **This read is UX-only, not the boundary, and it fails OPEN.** A transient
    lookup error resolves to ``None`` (same posture as :func:`org_owner_of` and
    :func:`resolve_identity`), because the DB-level guards are authoritative: a
    ``None`` from a read failure just lets the signup proceed to the WRITE,
    where migration 180's create-only guard / the cross-tenant guard
    (``SlugOwnedByAnother`` / ``OwnerBelongsElsewhere``) is the real refusal.
    Degrading open here can never admit a hijack — it only trades a friendly
    pre-flight ``AlreadyMember`` for the write-time typed raise on the rare read
    failure, which CP-2c's route maps to the SAME code.
    """
    if not email:
        return None
    try:
        from sqlalchemy import text

        factory = _get_session_factory()
        async with factory() as session:
            key = email.lower().strip()
            # The identity leg FIRST: it is the read that can see across
            # tenants. `app_user` stays as the fallback for a member the
            # identity mirror has not reached yet.
            row = None
            for sql in (_MEMBERSHIP_IDENTITY_SQL, _MEMBERSHIP_SQL):
                try:
                    row = (
                        await session.execute(text(sql), {"email": key})
                    ).mappings().first()
                except Exception:  # a missing shadow table
                    await session.rollback()
                    continue
                if row is not None:
                    break
    except Exception:
        return None
    if row is None:
        return None
    return row["slug"], row["display_name"]


# ── Shared-session authority (groups_sessions_authority.md §3) ──────────────

#: A room of more people than this gets no run: each person costs one resolve.
_MAX_PARTICIPANT_EXPANSION = 200


class _RoomTooLarge(ValueError):
    """The room has more people than :data:`_MAX_PARTICIPANT_EXPANSION`."""


#: Who reads the room. A room with the visibility ``org`` is open to every
#: member of the organization with no participant row, so it adds the ``org``
#: subject (task 6173). The fold then caps the room as the same row does.
_PARTICIPANT_SQL = """
SELECT subject FROM chat_session_participant WHERE session_id = :sid
UNION
SELECT 'org' FROM chat_session WHERE id = :sid AND visibility = 'org'
"""

#: Both expansions are scoped to the actor's organization, joined in as `actor`.
#:
#: `org_group.slug` is unique only *within* an organization (`UNIQUE
#: (organization_id, slug)`, `138_groups_and_session_participants.sql:49`), so
#: the slug-only join matched every tenant's group of that name at once; and the
#: `org` subject, with no filter at all, expanded to every active user on the
#: box (`saas_multitenancy.md` §6.4, §6.5 — under D15 the tenant boundary is a
#: row, so both leak for real). This is the most consequential place to get it
#: wrong: `resolve_session_access` folds an *intersection*, and admitting a
#: member who was never in the room widens the fold rather than narrowing it.
#:
#: The organization is derived from the acting user's own `app_user` row, not
#: from a literal org slug, so it cannot go stale (`tenancy_and_visibility.md`
#: §2 done-when 1). An actor with no `app_user` row — or a member row with a
#: NULL `organization_id`, which migration 130 backfilled but nothing enforces
#: — matches nothing and drops out of the expansion. That fails *closed*: the
#: run keeps the actor's own access instead of borrowing someone else's.
_GROUP_MEMBER_SQL = """
SELECT au.email
FROM org_group g
JOIN org_group_member m ON m.group_id = g.id
JOIN app_user au ON au.id = m.user_id
JOIN app_user actor ON lower(actor.email) = :actor_email
WHERE g.slug = :slug
  AND au.status = 'active'
  AND g.organization_id = actor.organization_id
  AND au.organization_id = actor.organization_id
"""

_ORG_MEMBER_SQL = """
SELECT au.email
FROM app_user au
JOIN app_user actor ON lower(actor.email) = :actor_email
WHERE au.status = 'active'
  AND au.organization_id = actor.organization_id
"""


async def resolve_session_access(
    session_id: str | None,
    actor_email: str | None,
    *,
    strict: bool = False,
) -> tuple[EffectiveAccess, list[str]]:
    """The authority a run in *session_id* acts with, and whose it is.

    The rule (``groups_sessions_authority.md`` §3): **a shared run acts with
    the intersection of every participant's resolved access — viewers
    included — attributed to the typer.** Actor-authority ("whoever typed")
    leaks by construction: the permitted member's tool output lands in a
    transcript the denied member reads.

    Mechanics:

    * Participant subjects are expanded at read time — an email is itself,
      ``group:<slug>`` becomes the group's active members, ``org`` becomes
      every active member (an org-visible room is readable by all of them,
      so all of them cap it). Both expansions stay inside the *actor's*
      organization; see ``_GROUP_MEMBER_SQL``.
    * The actor is always included, so a solo session — or any session
      recorded before migration 138 — resolves to exactly the actor's own
      access, byte-identically to today. Everything here activates only when
      a second distinct member exists.
    * Each member resolves through :func:`resolve_access` (shared 60s cache);
      a suspended member resolves inactive, which zeroes the intersection —
      the room is capped until they are removed, which is the visible act.
    * A room of more people than :data:`_MAX_PARTICIPANT_EXPANSION` holds
      nothing (task 6173).
    * Fail-open to actor-only on any other lookup error, matching
      :func:`resolve_access`'s posture: the sharing feature must not become
      a new way for a solo run to lose its authority. (Pre-133 databases land
      here via the missing-table branch.) With *strict* the error goes to the
      caller, and a read with no tenant bound is an error too (task 6875).

    Returns ``(access, members)`` where *members* is the sorted list of
    emails the intersection covered — the provenance the room UI shows, so a
    cap is never silent.
    """
    actor = (actor_email or "").lower().strip()
    actor_access = await _access_or_inactive(actor)
    if not session_id:
        return actor_access, [actor] if actor else []

    emails: set[str] = {actor} if actor else set()
    try:
        from sqlalchemy import text

        # H6 — the participant/member expansion under phase-4 RLS. This block
        # reads `chat_session_participant`, `org_group_member` and `app_user`
        # (via `_PARTICIPANT_SQL` / `_ORG_MEMBER_SQL` / `_GROUP_MEMBER_SQL`), all
        # FORCE-RLS'd (`generated/04_policies.sql`), so an UNBOUND read returns
        # ZERO rows once the cutover is live and the shared-run authority would
        # silently collapse to actor-only. When the cutover is ON and a tenant is
        # bound — the request path, where `deps._with_resolved_access` binds the
        # resolved org before `assert_can_run_agent_in_session` reaches here —
        # read through the ONE GUC seam `tenant_session()` (`SET LOCAL
        # app.tenant_id`, reused not forked — R5), exactly as `resolve_access`'s
        # role leg does. Flag OFF, or ON with nothing bound, stays the raw
        # unbound session: byte-identical to today.
        #
        # Task 6061a: the background callers bind too. `chat_fold._run_authority`
        # binds the run's own org. The run paths of the executor bind the org
        # that their caller passes. So flag ON with nothing bound is a defect of
        # the caller. The read then sees no row and the fold is actor-only,
        # which OPENS a shared room. A solo run looks the same from here, so
        # this only warns, and the answer does not change.
        cutover = identity_cutover_enabled()
        if cutover and current_tenant() is not None:
            session_cm = tenant_session()
        else:
            if cutover:
                _log.warning("session_access_unbound", session=session_id)
                if strict:
                    raise RuntimeError("no tenant is bound")
            session_cm = _get_session_factory()()
        async with session_cm as session:
            subjects = [
                r[0]
                for r in (
                    await session.execute(
                        text(_PARTICIPANT_SQL), {"sid": session_id},
                    )
                ).fetchall()
            ]
            for subject in subjects:
                s = (subject or "").strip()
                if not s:
                    continue
                if s == "org":
                    rows = (
                        await session.execute(
                            text(_ORG_MEMBER_SQL), {"actor_email": actor},
                        )
                    ).fetchall()
                    emails.update(r[0].lower() for r in rows if r[0])
                elif s.startswith("group:"):
                    rows = (
                        await session.execute(
                            text(_GROUP_MEMBER_SQL),
                            {"slug": s[len("group:"):], "actor_email": actor},
                        )
                    ).fetchall()
                    emails.update(r[0].lower() for r in rows if r[0])
                elif "@" in s:
                    emails.add(s.lower())
                if len(emails) > _MAX_PARTICIPANT_EXPANSION:
                    raise _RoomTooLarge(
                        f"session {session_id!r} expands past "
                        f"{_MAX_PARTICIPANT_EXPANSION} members"
                    )
    except _RoomTooLarge:
        # Task 6173: it returned the actor's own access, so the largest rooms
        # had no cap at all. Nobody resolved these people, so nothing is allowed.
        _log.warning("session_access_room_too_large", session=session_id)
        return EffectiveAccess(is_active=False), sorted(emails)
    except Exception as exc:
        message = str(exc).lower()
        if "does not exist" in message or "undefinedtable" in message:
            _log.debug("session_access_tables_missing", session=session_id)
        else:
            _log.warning(
                "session_access_resolve_failed",
                session=session_id, error=str(exc)[:200],
            )
        if strict:
            raise
        return actor_access, sorted(emails)

    if len(emails) <= 1:
        return actor_access, sorted(emails)

    folded = actor_access
    for email in sorted(emails - {actor}):
        folded = folded.intersect(await _access_or_inactive(email))
    return folded, sorted(emails)


async def _access_or_inactive(email: str) -> EffectiveAccess:
    """:func:`resolve_access`, with a pool timeout read as INACTIVE.

    ⚠️ **The fold must fail CLOSED (review round 1, 2026-10-07).** A pool
    timeout in :func:`resolve_access` raises :class:`IdentityUnavailable`.
    Here it must not leave this function. ``executor._integration_authorizer``
    catches any exception and returns ``None``, which means "no filter", so a
    participant timeout gave a shared-room run every credential. Inactive
    zeroes the intersection, which is the answer this fold gave before.
    """
    try:
        return await resolve_access(email)
    except IdentityUnavailable:
        return EffectiveAccess(is_active=False)


# ── Ownership bootstrap (the way back in) ───────────────────────────────────

#: The organization this deployment bootstraps an owner into.
#:
#: Still a literal — provisioning a *customer* organization's first owner is
#: onboarding's job, not an env var's, and EXECUTIVE_EMAILS names the operator
#: of this box. Named once and bound into both queries below so the guard and
#: the insert can never disagree about which organization they mean; the guard
#: used to answer a different question from the insert, which is the whole bug
#: (`tenancy_and_visibility.md` §1.1 site 9).
_BOOTSTRAP_ORG_SLUG = "default"

_BOOTSTRAP_OWNER_SQL = """
WITH org AS (
    SELECT id FROM organization WHERE slug = :org_slug
),
member AS (
    INSERT INTO app_user (email, display_name, role, status,
                          organization_id, joined_at)
    SELECT :email, :email, 'executive', 'active', org.id, now() FROM org
    -- `(lower(email))`, not `(email)`: migration 162 replaced `app_user`'s
    -- byte-exact `app_user_email_key` with `app_user_email_lower_key ON
    -- app_user (lower(email))`, and an `ON CONFLICT` target must name an index
    -- that EXISTS. Against the post-162 ladder `(email)` raises 42P10 —
    -- `there is no unique or exclusion constraint matching the ON CONFLICT
    -- specification` — at PLAN time, so it took out the fresh-insert path too,
    -- not just the conflict one, and `ensure_owner_bootstrap()`'s catch-all
    -- turned that into a silent `ownership_bootstrap_failed`: an ownerless box
    -- that never bootstraps and never says so. Reproduced red against a
    -- ladder-replayed Postgres before this line changed (WS-29 MT-1j slice 6,
    -- `saas_multitenancy.md` §11). Fence: `tests/unit/test_app_user_upserts.py`.
    ON CONFLICT (lower(email)) DO UPDATE
        SET status = 'active',
            organization_id = COALESCE(app_user.organization_id,
                                       EXCLUDED.organization_id)
    RETURNING id
)
-- H6 slice 4 (D48) DUAL-WRITE: the RBAC re-key EXPAND shadows `user_identity_id`
-- on every RBAC INSERT so migration 184's column stays current. At bootstrap the
-- identity is created by `mirror_identity_membership` AFTER this commit, so the
-- LEFT JOIN resolves NULL on a fresh box (correct — "NULL only where no identity
-- exists"; the mirror + a later backfill re-run reconcile it). `app_user.id`
-- stays the AUTHORITATIVE key; this only READS `user_identity`, never writes it.
INSERT INTO user_role (user_id, role_id, assigned_by, user_identity_id)
SELECT member.id, r.id, 'bootstrap:executive_emails', ui.id
FROM member, org_role r, org
LEFT JOIN user_identity ui ON lower(ui.email) = lower(:email)
WHERE r.organization_id = org.id AND r.slug = 'owner'
ON CONFLICT DO NOTHING
"""

#: Does *this* organization have an owner — not "does an owner exist anywhere".
#:
#: `org_role` is per-organization, so an unscoped `r.slug = 'owner'` answered a
#: question nobody asked: once any one tenant had an owner, the guard below went
#: permanently false and `ensure_owner_bootstrap()` became a no-op for an
#: organization that had none. That is a **lockout, not a leak** — no owner
#: means no inviter, and the only way in is hand-run SQL. RLS does not fix it,
#: because the defect is a missing WHERE on a startup path, not a visible row
#: (`saas_multitenancy.md` §6.4; `tenancy_and_visibility.md` §1.1 site 9).
_HAS_OWNER_SQL = """
SELECT 1 FROM user_role ur
JOIN org_role r ON r.id = ur.role_id AND r.slug = 'owner'
JOIN organization o ON o.id = r.organization_id AND o.slug = :org_slug
LIMIT 1
"""


async def ensure_owner_bootstrap() -> str | None:
    """If NOBODY holds ``owner``, provision the first ``EXECUTIVE_EMAILS``
    address as an active owner — creating the ``app_user`` row if needed.

    Exists because of the 2026-07-30 production lockout: the model is
    invite-only ("an admin invites people"), and migration 128's SQL
    bootstrap can only *promote an existing row* — SQL cannot read env vars,
    so the spec's promised EXECUTIVE_EMAILS fallback was never implementable
    there. On a deployment where ``app_user`` was empty, that left zero
    members, zero owners, and **no inviter**: everyone authenticated, nobody
    provisioned, and the only fix was hand-run SQL. This closes the loop at
    gateway startup, the first place both the database AND the environment
    are readable.

    Deliberately narrow: it runs only when nobody holds ``owner`` **in the
    organization it would provision into** (``_BOOTSTRAP_ORG_SLUG``) — one
    real owner there (however provisioned) makes this a no-op forever, so a
    stale or placeholder EXECUTIVE_EMAILS can never overwrite real
    membership. The scoping is the 2026-08-08 fix: unscoped, another tenant's
    owner satisfied the guard and re-locked this deployment out of its own
    bootstrap. Returns the provisioned email, or ``None`` when it did
    nothing. Never raises: an ownerless deployment with a broken bootstrap
    should still boot and serve /health, not crash-loop.
    """
    raw = os.environ.get("EXECUTIVE_EMAILS", "")
    candidate = next(
        (e.strip().lower() for e in raw.split(",") if "@" in e), None,
    )
    try:
        from sqlalchemy import text  # noqa: PLC0415

        # H6 — bind the has-owner read + the bootstrap INSERT under phase-4 RLS.
        # `_HAS_OWNER_SQL` (via `user_role`) and `_BOOTSTRAP_OWNER_SQL`'s INSERT
        # both touch the FORCE-RLS'd `app_user`/`user_role`, and this runs at
        # gateway STARTUP with no request — so nothing binds and, under phase-4,
        # the read says "ownerless" while the INSERT's WITH CHECK compares
        # `organization_id` against the unset GUC (NULL) and REFUSES it: an
        # ownerless box could never bootstrap its first owner (the still-open
        # write-brick §H6 flagged; characterized by
        # `test_the_unbound_owner_bootstrap_write_is_rejected`). Fix: resolve the
        # default org's id from the RLS-EXEMPT `organization` table (readable
        # unbound — `gen_tenant_migration.EXEMPT`), then run both statements
        # inside `tenant_session(default_org_id)` — the ONE GUC seam, reused not
        # forked (R5). The `default` org row is seeded (migration 178), so the
        # bind is possible; if it is somehow absent there is nothing to bootstrap
        # into, so fall back to the raw unbound session, byte-identical to the
        # pre-H6 path (and a no-op under phase-4 RLS — fail-closed).
        factory = _get_session_factory()
        async with factory() as probe:
            org_row = (
                await probe.execute(
                    text("SELECT id FROM organization WHERE slug = :org_slug"),
                    {"org_slug": _BOOTSTRAP_ORG_SLUG},
                )
            ).first()
        default_org_id = str(org_row[0]) if org_row else None

        session_cm = (
            tenant_session(default_org_id)
            if default_org_id is not None
            else factory()
        )
        async with session_cm as session:
            has_owner = await session.execute(
                text(_HAS_OWNER_SQL), {"org_slug": _BOOTSTRAP_ORG_SLUG},
            )
            if has_owner.first() is not None:
                return None
            if candidate is None:
                _log.warning(
                    "ownership_bootstrap_no_candidate",
                    detail=(
                        "no member holds 'owner' and EXECUTIVE_EMAILS names "
                        "no address — nobody can grant access; set "
                        "EXECUTIVE_EMAILS or provision an owner by SQL"
                    ),
                )
                return None
            await session.execute(
                text(_BOOTSTRAP_OWNER_SQL),
                {"email": candidate, "org_slug": _BOOTSTRAP_ORG_SLUG},
            )
            # `tenant_session()` commits on exit; the raw-session fallback does
            # not, so commit explicitly only in that branch.
            if default_org_id is None:
                await session.commit()
        invalidate(candidate)
        # H6 slice 1: keep the identity shadow current. Best-effort and after the
        # authoritative commit above — a failure here changes nothing about the
        # owner that was just provisioned.
        await mirror_identity_membership(
            email=candidate, display_name=candidate,
            org_slug=_BOOTSTRAP_ORG_SLUG, status="active",
        )
        _log.warning(
            "ownership_bootstrapped",
            email=candidate,
            detail="no member held 'owner'; provisioned from EXECUTIVE_EMAILS",
        )
        return candidate
    except Exception as exc:
        _log.warning("ownership_bootstrap_failed", error=str(exc)[:200])
        return None
