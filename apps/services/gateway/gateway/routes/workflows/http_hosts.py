"""The allowed hosts of ``http.request`` (FO-62a, task 4476, D241.10).

Spec: ``project-docs/specs/workflows_app.md`` §16.6. This module holds the ONE
normaliser of a host, the ONE read and the ONE write of
``workflow_http_hosts``, and the check of a call.

* ``GET /workflows/settings/http-hosts`` reads the list. It needs
  ``require_admin_user``.
* ``PUT`` the same path replaces the whole list. It also needs
  ``admin:settings:manage``.

Both work with the org off ``WORKFLOW_HTTP_ALLOWLIST_ORGS``, because an admin
fills the list before the flip. The org is the tenant of the session, and no
request field names it (R5).

:func:`check_call` is the check. ``tools.http_request`` calls it before its
public-host guard, with the host that httpx puts on the wire. So a refused
name gets no DNS lookup, which would send the name out. Each fault
refuses the call: no org, a host off the list, an empty list, and a list that
cannot be read.

Fence: ``tests/unit/test_workflows_http_allow_list_r8.py`` (R8).
"""

from __future__ import annotations

import re
from typing import Any

import httpx
from acb_auth import UserContext, require_permission
from fastapi import Depends, HTTPException
from gateway.routes.admin._common import record_admin_change, require_admin_user
from gateway.routes.workflows.core import (
    _log,
    _tenant_session,
    http_allowlist_any,
    http_allowlist_on,
    iso,
    router,
)
from gateway.routes.workflows.engine.handlers import NodeExecutionError
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

HOSTS_MAX = 200
HOST_CHARS_MAX = 253

_PATH = "/settings/http-hosts"

#: The bound tenant. RLS gives the same answer, and this holds for a role that
#: RLS does not bind.
_BOUND_ORG = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"

_READ_SQL = (
    "SELECT host, added_by, added_at FROM workflow_http_hosts "
    f"WHERE organization_id = {_BOUND_ORG} ORDER BY host COLLATE \"C\""
)
#: Two saves of one org go one after the other, so the list is never a mix.
_LOCK_SQL = (
    "SELECT pg_advisory_xact_lock(hashtextextended("
    "'workflow_http_hosts:' || current_setting('app.tenant_id', true), 0))"
)
#: A host that stays keeps who added it, and when.
_REMOVE_SQL = (
    f"DELETE FROM workflow_http_hosts WHERE organization_id = {_BOUND_ORG} "
    "AND host <> ALL(CAST(:hosts AS text[]))"
)
_ADD_SQL = (
    "INSERT INTO workflow_http_hosts (organization_id, host, added_by) "
    f"SELECT {_BOUND_ORG}, h, :by FROM unnest(CAST(:hosts AS text[])) AS h "
    "ON CONFLICT (organization_id, host) DO NOTHING"
)

# ── The one normaliser ───────────────────────────────────────────────────────

_NOT_A_NAME = re.compile(r"[\s\x00-\x1f\x7f/\\?#@:\[\]*%]")
_LABEL = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")
#: A last label that is a number makes an IP address: ``127.1``, ``0x7f.1``,
#: ``2130706433``.
_NUMBER = re.compile(r"[0-9]+|0x[0-9a-f]*")


class HostRefused(ValueError):
    """The text is not a host that a list can hold."""


def normalise_host(raw: str) -> str:
    """The one form of a host: lower case, punycode, and no final dot.

    ``httpx`` makes the punycode, because it also makes the name that it
    calls. So the name of the list and the name of a call have one rule.
    Raises :class:`HostRefused` for each text that is not a plain DNS name.
    """
    if not raw:
        raise HostRefused("it is empty")
    if _NOT_A_NAME.search(raw):
        raise HostRefused("give a host name only, with no port, path, wildcard or space")
    try:
        name = httpx.URL(f"https://{raw}/").raw_host.decode("ascii").lower()
    except (httpx.InvalidURL, UnicodeError) as exc:
        raise HostRefused("it is not a DNS name") from exc
    name = name.removesuffix(".")
    labels = name.split(".")
    if len(name) > HOST_CHARS_MAX or not all(_LABEL.fullmatch(label) for label in labels):
        raise HostRefused("it is not a DNS name")
    if _NUMBER.fullmatch(labels[-1]):
        raise HostRefused("an IP address is not allowed")
    return name


# ── The read, and the check of a call ────────────────────────────────────────


async def read_hosts(db: Any) -> list[Any]:
    """The rows of the bound org, in the order of the host. The one read."""
    return list((await db.execute(text(_READ_SQL))).fetchall())


def restricts(organization_id: str | None) -> bool:
    """True when a call of this org needs the check. A call with no org needs
    it when the flag lists any org, because its own flag is unknown."""
    if organization_id:
        return http_allowlist_on(organization_id)
    return http_allowlist_any()


async def check_call(organization_id: str | None, host: str) -> None:
    """Refuse a call of *organization_id* to *host*, or return.

    *host* is the host on the wire (``httpx.URL.raw_host``). The session
    closes before this returns, so no session is open during the call. The
    error names the host only, because a URL can hold a secret.
    """
    if not organization_id:
        raise NodeExecutionError(
            f"the call to '{host}' was refused, because the run has no organization")
    try:
        async with _tenant_session(organization_id) as db:
            allowed = {str(row.host) for row in await read_hosts(db)}
    except Exception as exc:
        _log.warning("workflows.http_hosts_read_failed", organization_id=organization_id,
                     error=type(exc).__name__)
        raise NodeExecutionError(
            f"the call to '{host}' was refused, because the list of allowed hosts could "
            "not be read") from exc
    try:
        listed = normalise_host(host) in allowed
    except HostRefused:
        listed = False
    if not listed:
        raise NodeExecutionError(
            f"the host '{host}' is not on the list of allowed hosts of this organization. "
            "An admin can add it.")


# ── The routes ───────────────────────────────────────────────────────────────


class HttpHostsIn(BaseModel):
    """The whole list. An unknown key, such as an org, is a 422."""

    model_config = ConfigDict(extra="forbid")

    hosts: list[str] = Field(max_length=HOSTS_MAX)


def _answer(rows: list[Any]) -> dict[str, Any]:
    return {
        "hosts": [{"host": r.host, "added_by": r.added_by, "added_at": iso(r.added_at)}
                  for r in rows],
        "max_hosts": HOSTS_MAX,
    }


def _clean(raw: list[str]) -> list[str]:
    hosts: set[str] = set()
    for item in raw:
        try:
            hosts.add(normalise_host(item))
        except HostRefused as exc:
            # A lone surrogate has no UTF-8 form, so the answer shows its escape.
            shown = item[:HOST_CHARS_MAX].encode("utf-8", "backslashreplace").decode("utf-8")
            raise HTTPException(
                status_code=422, detail=f"'{shown}' cannot be on the list: {exc}.",
            ) from exc
    return sorted(hosts)


@router.get(_PATH, summary="Read the hosts that a workflow step may call")
async def get_http_hosts(
    user: UserContext = Depends(require_admin_user),
) -> dict[str, Any]:
    async with _tenant_session() as db:
        return _answer(await read_hosts(db))


@router.put(
    _PATH,
    summary="Replace the hosts that a workflow step may call",
    dependencies=[require_permission("admin:settings:manage")],
)
async def put_http_hosts(
    body: HttpHostsIn,
    user: UserContext = Depends(require_admin_user),
) -> dict[str, Any]:
    hosts = _clean(body.hosts)
    async with _tenant_session() as db:
        await db.execute(text(_LOCK_SQL))
        before = {str(r.host) for r in await read_hosts(db)}
        await db.execute(text(_REMOVE_SQL), {"hosts": hosts})
        await db.execute(text(_ADD_SQL), {"hosts": hosts, "by": str(user.email).lower()})
        rows = await read_hosts(db)
    added, removed = sorted(set(hosts) - before), sorted(before - set(hosts))
    _log.info("workflows.http_hosts_set", by=user.email, added=len(added), removed=len(removed))
    record_admin_change(user.email, "workflow_http_hosts.set", "workflows:http-hosts",
                        added=added, removed=removed)
    return _answer(rows)
