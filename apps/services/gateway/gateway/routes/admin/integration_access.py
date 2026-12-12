"""Who can use an integration: the admin routes (ACC-1).

Spec: ``project-docs/specs/integrations_console.md`` §3.9.2 to §3.9.4.

* ``GET /admin/integration-access`` lists each service of the closed list
  with its rule.
* ``PUT /admin/integration-access/{service}`` takes
  ``{"mode": "everyone"|"chosen"|"admins", "groups": [], "people": []}``.

Both routes answer 404 for an org off ``INTEGRATION_ACCESS_ORGS``, first.
Then both need ``integrations:manage`` AND ``admin:access:manage``, on top of
the package floor ``require_admin_user``: a rule is an access write.

The rules sit in ``organization.settings`` under ``integration_access``. This
module is the ONE writer of that key. ``organization`` carries no row
security, so each statement names the org of the session (R5), from
:func:`get_org_id`. No route takes an org from the request.

The resolver (``acb_auth.access``) applies a stored rule whatever the flag
says. A rule only narrows, and ``acb_auth.integration_access`` holds the one
rule of how.

The closed list of services (§3.9.2):

* each MCP server of the org: ``mcp-<name>``, the rule of
  ``connections.mcp_tools.mcp_service`` and ``orchestrator._maf_mcp``;
* each API template: ``api-<template>``, the name that
  ``routes/api_connections.py`` checks.

A key of ``acb_skills.integrations._REGISTRY`` is not on the list (ACC-1 fix
round 2): its tools read the credential with no access check
(:func:`closed_list`). Any other service gets 422. One exception: ``everyone`` on a service that
holds a stored rule clears it, also when the service has left the list.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from acb_auth import UserContext, get_current_user, invalidate_access
from acb_auth.integration_access import (
    MANAGE,
    RULE_SOURCE,
    mode_of,
    parse_rules,
    parse_subject,
    rule_value,
    service_name_ok,
    split_subjects,
    without_member,
)
from fastapi import Depends, HTTPException, Request
from gateway.routes.admin._common import (
    ORG_RULE_LOCKS,
    _log,
    _tenant_session,
    get_org_id,
    integration_access_allowed,
    org_integration_rules,
    record_admin_change,
    require_admin_user,
    router,
)
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import text

#: The second right a rule write needs. A rule is an access write.
ACCESS_MANAGE = "admin:access:manage"

#: The one write of a rule. It sets the key of one service, and it makes the
#: parent object when none exists: a plain ``jsonb_set`` on a missing parent
#: changes nothing and reports success. ``CAST(:svc AS text)`` is load-bearing
#: on asyncpg, which cannot type a parameter of ``jsonb_build_object``.
SET_RULE_SQL = """
    UPDATE organization
       SET settings = jsonb_set(
               settings, '{integration_access}',
               COALESCE(settings -> 'integration_access', '{}'::jsonb)
                 || jsonb_build_object(CAST(:svc AS text), CAST(:rule AS jsonb)))
     WHERE id = CAST(:org AS uuid)
"""

#: The removal of a rule: it deletes the key of one service.
REMOVE_RULE_SQL = """
    UPDATE organization
       SET settings = jsonb_set(
               settings, '{integration_access}',
               COALESCE(settings -> 'integration_access', '{}'::jsonb) - CAST(:svc AS text))
     WHERE id = CAST(:org AS uuid)
"""

#: The removal of the rule of a removed MCP server (task 5189). It writes
#: only when the key exists, so a remove with no rule changes no settings.
#: A value that is not an object stays. It already means admins only.
FORGET_RULE_SQL = """
    UPDATE organization
       SET settings = jsonb_set(
               settings, '{integration_access}',
               (settings -> 'integration_access') - CAST(:svc AS text))
     WHERE id = CAST(:org AS uuid)
       AND jsonb_typeof(settings -> 'integration_access') = 'object'
       AND (settings -> 'integration_access') ? CAST(:svc AS text)
"""

#: The org row lock of a rule write, with no read of the value. The remove of
#: an MCP server takes it (:func:`lock_rules`).
LOCK_RULES_SQL = (
    "SELECT 1 FROM organization WHERE id = CAST(:org AS uuid)" + ORG_RULE_LOCKS["update"]
)

#: The write of the scrub of a member purge (:func:`scrub_member_rules`). It
#: sets the whole value that the scrub read under its row lock. The key exists,
#: because the scrub writes only when it took an address off a rule.
SCRUB_RULES_SQL = """
    UPDATE organization
       SET settings = jsonb_set(settings, '{integration_access}', CAST(:rules AS jsonb))
     WHERE id = CAST(:org AS uuid)
"""

#: The groups of the org among the named slugs. ``org_group`` has row
#: security since migration 734. A role that bypasses RLS reads every company,
#: so the org is in the statement.
_KNOWN_GROUPS_SQL = (
    "SELECT slug FROM org_group "
    " WHERE organization_id = CAST(:org AS uuid) AND slug = ANY(CAST(:slugs AS text[]))"
)

#: The members of the org among the named addresses.
_KNOWN_PEOPLE_SQL = (
    "SELECT lower(email) AS email FROM app_user "
    " WHERE organization_id = CAST(:org AS uuid) "
    "   AND lower(email) = ANY(CAST(:emails AS text[]))"
)


class RuleIn(BaseModel):
    """The body of a PUT. An unknown key, such as an org, is a 422."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["everyone", "chosen", "admins"]
    groups: list[str] = Field(default_factory=list)
    people: list[str] = Field(default_factory=list)


async def require_integration_access_flag(
    user: UserContext = Depends(get_current_user),
) -> None:
    """404 unless ``INTEGRATION_ACCESS_ORGS`` holds the org of the session.

    It reads ``user.organization_id`` and nothing else from the request.
    """
    if not integration_access_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_rule_admin(
    admin: UserContext = Depends(require_admin_user),
) -> UserContext:
    """403 without ``integrations:manage`` or without ``admin:access:manage``."""
    for permission in (MANAGE, ACCESS_MANAGE):
        if not admin.has_permission(permission):
            raise HTTPException(
                status_code=403, detail=f"Forbidden: missing permission '{permission}'.",
            )
    return admin


async def closed_list(db: Any, org_id: str, *, connected_only: bool = False) -> dict[str, str]:
    """``{service: kind}`` for each service that may hold a rule in *org_id*.

    The console lists each MCP row, whatever its status, because an admin may
    set a rule on a disabled server. With *connected_only*, an MCP row whose
    status is not ``connected`` stays off the list, as the chat attaches only
    those rows (``connections.mcp._read``). The self view
    (``my_integrations``, ACC-3b) asks for that. It is the same store read.
    Task 5688: with *connected_only*, a ``link`` row also passes the flag gates
    of the metadata read (``mcp._link_meta_pass``, ``"flag"``), so the self
    view names no dark server.

    *kind* is ``mcp`` or ``api``. ⚠️ No key of ``acb_skills.integrations._REGISTRY``
    is on the list (ACC-1 fix round 2). A tool reads those credentials through
    ``credential()``, which reads the process environment first and checks no
    access. So a rule on such a key would stop nothing. ACC-Q4 of
    ``integrations_console.md`` §10 owns them.

    API-8a (``api_connections.md`` §2.14): the ids of the org templates of
    *org_id* join the T1 ids, through ``api_org_templates.org_ids``. It reads
    no row while ``API_DISCOVERY_ORGS`` does not hold the org.
    """
    out: dict[str, str] = {}
    from gateway.connections import api as api_templates
    from gateway.connections import api_org_templates, mcp, store
    from gateway.connections.mcp_tools import mcp_service

    out.update({f"api-{tid}": "api" for tid in api_templates.TEMPLATES})
    out.update({f"api-{tid}": "api" for tid in await api_org_templates.org_ids(db, org_id)})
    conns = await store.list_by_prefix(db, org_id, mcp.PREFIX, mcp.OWNING_APP)
    if connected_only:
        conns = [c for c in conns if c.status == store.STATUS_CONNECTED]
        conns = await mcp._link_meta_pass(org_id, conns, "flag")
    for conn in conns:
        out[mcp_service(conn.provider[len(mcp.PREFIX):])] = "mcp"
    return {name: kind for name, kind in out.items() if service_name_ok(name)}


def _item(service: str, kind: str, raw_rule: Any, subjects: Any, *, listed: bool,
          readable: bool) -> dict[str, Any]:
    """One row of the answer. ``subjects`` is the parsed rule, or ``None``."""
    if raw_rule is None and readable:
        return {"service": service, "kind": kind, "mode": "everyone", "groups": [],
                "people": [], "set_by": "", "set_at": "", "listed": listed,
                "readable": True}
    groups, people = split_subjects(subjects)
    meta = raw_rule if isinstance(raw_rule, dict) else {}
    return {
        "service": service, "kind": kind,
        "mode": mode_of(subjects) if readable else "admins",
        "groups": groups, "people": people,
        "set_by": str(meta.get("set_by") or ""), "set_at": str(meta.get("set_at") or ""),
        "listed": listed, "readable": readable and subjects is not None,
    }


def _decoded(raw: Any) -> dict[str, Any]:
    """The stored value as a dict, for the ``set_by`` and ``set_at`` of a row."""
    try:
        value = json.loads(raw) if isinstance(raw, str | bytes) else raw
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _items(services: dict[str, str], raw: Any) -> tuple[list[dict[str, Any]], bool]:
    rules, readable = parse_rules(raw)
    stored = _decoded(raw)
    names = sorted(set(services) | set(rules))
    return [
        _item(name, services.get(name, ""), stored.get(name), rules.get(name),
              listed=name in services, readable=readable)
        for name in names
    ], readable


@router.get(
    "/integration-access", summary="Who can use each integration",
    dependencies=[Depends(require_integration_access_flag)],
)
async def list_integration_access(
    admin: UserContext = Depends(require_rule_admin),
) -> dict[str, Any]:
    """Each service of the closed list with its rule, and each stored rule.

    A stored rule of a service that left the list has ``listed`` false, so
    an admin can see it and clear it. ``readable`` false means the code
    cannot read the stored value: every integration is then admins only.
    """
    async with _tenant_session() as db:
        org_id = await get_org_id(db, admin)
        services = await closed_list(db, org_id)
        raw = await org_integration_rules(db, org_id)
    items, readable = _items(services, raw)
    return {"services": items, "readable": readable, "source": RULE_SOURCE}


def _unprocessable(detail: str) -> HTTPException:
    return HTTPException(status_code=422, detail=detail)


def _clean_subjects(rule: RuleIn) -> tuple[list[str], list[str]]:
    """``(group slugs, addresses)``, folded, or a 422.

    ``org`` and any value outside the D12 grammar are refused.
    """
    if rule.mode != "chosen" and (rule.groups or rule.people):
        raise _unprocessable(f"The mode '{rule.mode}' takes no groups and no people.")
    slugs: set[str] = set()
    for raw in rule.groups:
        value = (raw or "").strip()
        subject = parse_subject(value if value.startswith("group:") else f"group:{value}")
        if subject is None or not subject.startswith("group:"):
            raise _unprocessable(f"'{raw}' is not a group.")
        slugs.add(subject[len("group:"):])
    people: set[str] = set()
    for raw in rule.people:
        subject = parse_subject(raw)
        if subject is None or subject.startswith("group:"):
            raise _unprocessable(f"'{raw}' is not an email address.")
        people.add(subject)
    return sorted(slugs), sorted(people)


async def _check_known(db: Any, org_id: str, slugs: list[str], people: list[str]) -> None:
    """422 for a group or an address that is not in the org."""
    if slugs:
        found = {r[0] for r in (await db.execute(
            text(_KNOWN_GROUPS_SQL), {"org": org_id, "slugs": slugs})).fetchall()}
        missing = [s for s in slugs if s not in found]
        if missing:
            raise _unprocessable(f"Unknown group(s): {missing}.")
    if people:
        found = {r[0] for r in (await db.execute(
            text(_KNOWN_PEOPLE_SQL), {"org": org_id, "emails": people})).fetchall()}
        missing = [p for p in people if p not in found]
        if missing:
            raise _unprocessable(f"Not a member of this organization: {missing}.")


async def _read_body(request: Request) -> RuleIn:
    """The body, read AFTER the flag and the permissions, so a dark route is
    404 for any body."""
    try:
        raw = await request.json()
    except ValueError as exc:
        raise _unprocessable("The body is not JSON.") from exc
    try:
        return RuleIn.model_validate(raw)
    except ValidationError as exc:
        raise _unprocessable(
            "The body is {\"mode\": \"everyone\"|\"chosen\"|\"admins\", "
            "\"groups\": [], \"people\": []}."
        ) from exc


def parse_rule(raw: Any) -> tuple[str, list[str], list[str]]:
    """``(mode, group slugs, addresses)`` of a rule body, or a 422.

    The rule of the PUT body, for a caller that holds the rule inside a
    larger body: the approval of a local connector (LNK-2, ``access``).
    """
    try:
        rule = RuleIn.model_validate(raw)
    except ValidationError as exc:
        raise _unprocessable(
            "The rule is {\"mode\": \"everyone\"|\"chosen\"|\"admins\", "
            "\"groups\": [], \"people\": []}."
        ) from exc
    slugs, people = _clean_subjects(rule)
    return rule.mode, slugs, people


@router.put(
    "/integration-access/{service}", summary="Set who can use one integration",
    dependencies=[Depends(require_integration_access_flag)],
)
async def set_integration_access(
    service: str,
    request: Request,
    admin: UserContext = Depends(require_rule_admin),
) -> dict[str, Any]:
    """Set, change or clear the rule of one service.

    ``everyone`` deletes the key. ``admins`` stores a rule with no subject.
    ``chosen`` stores the groups and the people. One row must change, and the
    route reads the rule back before it answers. Then it records the audit
    line and clears the access cache of every member.
    """
    rule = await _read_body(request)
    if service == "org" or not service_name_ok(service):
        raise _unprocessable(f"Unknown service '{service}'.")
    slugs, people = _clean_subjects(rule)

    async with _tenant_session() as db:
        org_id = await get_org_id(db, admin)
        written = await write_rule(db, org_id, service, mode=rule.mode, slugs=slugs,
                                   people=people, set_by=admin.email or "")

    record_admin_change(
        admin.email, "org.integration_access_set", f"integration:{service}",
        mode=rule.mode, subjects=written.subjects,
    )
    invalidate_access()
    _log.info("integration_access_set", service=service, mode=rule.mode, by=admin.email)
    return written.item


@dataclass(frozen=True)
class WrittenRule:
    """What :func:`write_rule` wrote: the subjects, and the row of the answer."""

    subjects: list[str]
    item: dict[str, Any]


async def write_rule(
    db: Any, org_id: str, service: str, *, mode: str, slugs: list[str],
    people: list[str], set_by: str,
) -> WrittenRule:
    """The ONE write of a rule, in the caller's session *db* (ACC-1).

    The PUT above and the approval of a local connector
    (``routes/integrations_connectors.py``, LNK-2) call it. It takes the org
    row lock first (``_common.ORG_RULE_LOCKS``), checks the service against
    the closed list and the groups and the people against the org, writes,
    and reads the rule back. ``everyone`` deletes the key. ``admins`` stores
    a rule with no subject. ``chosen`` stores the groups and the people.
    *slugs* and *people* are the folded values of :func:`_clean_subjects`.
    It raises ``HTTPException`` 422 or 500, so the caller's transaction rolls
    back. The caller writes the audit line and clears the access cache after
    its commit.
    """
    subjects = [f"group:{s}" for s in slugs] + people
    # ACC-1 fix round 1: the row lock first, before the checks that the
    # groups and the people exist. A member write to a group, a group
    # delete and a member purge each lock the same row first
    # (`_common.ORG_RULE_LOCKS`). So none of them can run between the
    # check and the write below.
    stored, _readable = parse_rules(
        await org_integration_rules(db, org_id, lock="update"))
    services = await closed_list(db, org_id)
    clearing_stale = mode == "everyone" and service in stored
    if service not in services and not clearing_stale:
        raise _unprocessable(f"Unknown service '{service}'.")
    await _check_known(db, org_id, slugs, people)

    if mode == "everyone":
        result = await db.execute(text(REMOVE_RULE_SQL), {"svc": service, "org": org_id})
    else:
        value = rule_value(subjects, set_by=(set_by or "").lower(),
                           set_at=datetime.now(UTC).isoformat())
        result = await db.execute(
            text(SET_RULE_SQL),
            {"svc": service, "rule": json.dumps(value), "org": org_id},
        )
    if getattr(result, "rowcount", 0) != 1:
        raise HTTPException(status_code=500, detail="The rule was not saved.")

    raw = await org_integration_rules(db, org_id)
    after, readable = parse_rules(raw)
    want = None if mode == "everyone" else frozenset(subjects)
    if not readable or after.get(service) != want:
        raise HTTPException(status_code=500, detail="The rule did not read back.")
    return WrittenRule(subjects=subjects, item=_item(
        service, services.get(service, ""), _decoded(raw).get(service),
        after.get(service), listed=service in services, readable=True))


async def lock_rules(db: Any, org_id: str) -> None:
    """Take the ``update`` row lock of the rules of *org_id* (task 5189).

    ``mcp.remove`` calls it before its first row lock, so the order stays the
    org row first (``_common.ORG_RULE_LOCKS``). The lock holds to the end of
    the caller's transaction.
    """
    await db.execute(text(LOCK_RULES_SQL), {"org": org_id})


async def forget_rule(db: Any, org_id: str, service: str) -> bool:
    """Delete the rule of *service* in *org_id*, in the caller's session *db*.

    ``mcp.remove`` calls it in the transaction of the delete, after
    :func:`lock_rules` (task 5189). The rule is keyed by the server name. If
    it stayed, it would apply to a new server of the same name, and no admin
    would see why. True when a rule was there. The caller clears the access
    cache after its commit.
    """
    result = await db.execute(text(FORGET_RULE_SQL), {"svc": service, "org": org_id})
    return bool(getattr(result, "rowcount", 0))


#: The ``cause`` of the audit line of a rule that a server remove deleted.
FORGOT_WITH_SERVER = "mcp_server_removed"


def record_rule_forgotten(actor: str | None, org_id: str, service: str) -> None:
    """The audit line of a rule that :func:`forget_rule` deleted (task 5189).

    ``mcp.remove`` calls it after its commit, as the PUT records after its
    own. The action and the shape are the PUT's for ``everyone``, plus a
    ``cause``. The org comes from the remove, never from the request (R5).
    Best effort, as :func:`record_admin_change` is.
    """
    record_admin_change(
        actor, "org.integration_access_set", f"integration:{service}",
        organization_id=org_id, mode="everyone", subjects=[], cause=FORGOT_WITH_SERVER,
    )


async def scrub_member_rules(db: Any, org_id: str, email: str) -> int:
    """Take a purged member's address off each rule of *org_id* (ACC-1 fix round 1).

    The member purge (``members.purge_member_rows``) calls this in its own
    transaction, as its FIRST statement. It reads the rules with the
    ``update`` row lock (``_common.ORG_RULE_LOCKS``), so no PUT and no group
    gate runs between the read and the write. Returns the number of rules
    that changed.

    Without it, the address stays on a rule after the ``app_user`` row goes.
    A PUT of the stored list then gets 422, and a later invite of the same
    address passes the rule, which §3.9.2 rule 5 forbids.

    A rule only gets narrower here. A rule that becomes empty stays, and it
    then means admins only, plus its teams. A value or a rule that the code
    cannot read stays as it is, because it already means admins only.
    """
    raw = await org_integration_rules(db, org_id, lock="update")
    scrubbed, changed = without_member(raw, email)
    if not changed:
        return 0
    result = await db.execute(
        text(SCRUB_RULES_SQL), {"rules": json.dumps(scrubbed), "org": org_id})
    if getattr(result, "rowcount", 0) != 1:
        # The purge must not commit with the address still on a rule.
        raise HTTPException(
            status_code=500,
            detail="Could not take the member off who can use each integration.",
        )
    _log.info("integration_access_member_scrubbed", rules=changed)
    return changed
