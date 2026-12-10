"""The approve form of a local connector (WS-LNK LNK-2).

Spec: ``project-docs/specs/integrations_console.md`` §3.8.4, §3.8.7 rules a,
h, i and k, §3.8.8 and §3.9.

    POST /integrations/connectors/pair/lookup
    POST /integrations/connectors/pair/approve

The program on the customer's machine starts a pairing at the agent edge
(``agent_edge/connector_pairing.py``) and shows a user code. An admin of the
org types that code here. The lookup shows what the program sent, and takes
nothing. The approve writes the ``link`` row of the registry in the tenant of
the admin's session, and the program's next poll takes the credential.

**The gates, in order.** The flag (404 for an org off
``LINK_CONNECTOR_ORGS``), the feature ``integrations``, then the right
``integrations:manage``. Each handler reads its body by hand AFTER the gates,
so a dark route is 404 for any body, and no 422 of FastAPI echoes a code.
BC-OP-4a (§3.8.15.7): a record of the kind ``business-central`` is also a
404 for an org off ``BC_CONNECTOR_ORGS``. That answer writes no miss and
keeps the record (``connector_pairing.connector_kind_allowed``).

**The org (LNK-Q1, owner answer of 2026-12-01).** The org comes only from
the session. The typed domain is a label: the lookup says when it differs
from ``organization.domain``, and the approve then needs
``confirm_other_domain``. It grants nothing.

**The limits.** Each request takes the advisory lock of the org's form first
(``connector_pairing.lock_org``), then checks the pause of every org and the
lockout of this org, before it tries a code. A wrong, used or expired code
writes one miss, and the miss commits also when the answer is a refusal. A
malformed code is a 422 with no miss.

**The approve is ONE transaction** in ``tenant_session(org)``: the form lock
and the limits, the pending row (``FOR UPDATE``), the domain and the notice
(neither takes the record), the conditional update (rule k), the org row lock
of the access rules, ``mcp.save_link``, the revoke of each live credential of
the row, the access rule (``integration_access.write_rule``, the one writer),
and the connection id on the record. A refusal at any step rolls back each
write, so the record stays usable. The audit line and the cache clear come
after the commit.

**No secret in a log.** No line, no audit payload and no error holds a code
or a credential. Fence: ``tests/unit/test_connector_pairing_r8.py``.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Annotated, Any

from acb_auth import (
    UserContext,
    get_current_user,
    invalidate_access,
    require_feature_router,
    require_permission,
)
from acb_auth import connector_pairing as pairing
from acb_auth.integration_access import parse_rules
from acb_common import get_logger
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from gateway.connections import mcp
from gateway.connections.mcp_tools import mcp_service
from gateway.db import tenant_session
from gateway.routes.admin._common import org_integration_rules, record_admin_change
from gateway.routes.admin.integration_access import ACCESS_MANAGE, parse_rule, write_rule

_log = get_logger("gateway.integrations.connectors")

#: The right of each route (§3.8.4 step 4).
MANAGE_PERMISSION = "integrations:manage"

#: The cap of one body, read by hand.
MAX_BODY_BYTES = 8192

#: The longest label of a connector.
LABEL_MAX = 100

#: The audit action of an approval.
PAIRED_ACTION = "integrations.connector_paired"


async def require_link_connectors(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless ``LINK_CONNECTOR_ORGS`` holds the org of the session.

    It reads ``user.organization_id`` and nothing else from the request.
    """
    if not pairing.link_connector_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


router = APIRouter(
    prefix="/integrations", tags=["integrations"],
    # ⚠️ The ORDER is load-bearing: the flag runs first, so a dark route is a
    # 404 for every caller, also one that the feature gate would refuse.
    dependencies=[
        Depends(require_link_connectors),
        require_feature_router("integrations"),
        require_permission(MANAGE_PERMISSION),
    ],
)


# ── Answers ─────────────────────────────────────────────────────────────────


def _org(user: UserContext) -> str:
    """The caller's organization, from the server. None is a 403 (R5)."""
    if not user.organization_id:
        raise HTTPException(status_code=403, detail="Forbidden: you are in no organization.")
    return str(user.organization_id)


def _refusal(status: int, code: str, **extra: Any) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, **extra})


def _malformed() -> HTTPException:
    return _refusal(422, "malformed_code")


def _wrong_code() -> HTTPException:
    """One answer for a wrong, a used and an expired code."""
    return _refusal(422, "wrong_code")


def _gate_answer(gate: pairing.Gate) -> JSONResponse:
    return JSONResponse(
        {"detail": {"code": gate.code}}, status_code=429,
        headers={"Retry-After": str(gate.retry_after)},
    )


def _busy() -> HTTPException:
    return _refusal(503, "busy")


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None and hasattr(value, "isoformat") else None


async def _read_json(request: Request) -> dict[str, Any]:
    """The JSON object of the body, read with a cap, or a 422."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            raise HTTPException(status_code=413, detail="The body is too large.")
    try:
        value = json.loads(bytes(body).decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise _refusal(422, "bad_body") from None
    if not isinstance(value, dict):
        raise _refusal(422, "bad_body")
    return value


def _code_of(body: dict[str, Any]) -> str:
    code = pairing.normalise_user_code(body.get("user_code"))
    if code is None:
        raise _malformed()
    return code


# ── The lookup ──────────────────────────────────────────────────────────────


async def _lookup_in(org: str, code: str) -> tuple[str, Any]:
    """``("gate", Gate)``, ``("miss", None)``, ``("dark", None)`` or
    ``("ok", (Pending, domain))``. ``"dark"`` is a record of a kind that is
    off for *org* (``BC_CONNECTOR_ORGS``, BC-OP-4a).

    It returns rather than raises, so the miss row commits."""
    async with tenant_session(org) as db:
        await pairing.lock_org(db, org)
        gate = await pairing.gate(db, org)
        if gate is not None:
            return "gate", gate
        pending = await pairing.find_pending(db, code)
        if pending is None:
            await pairing.record_miss(db, org)
            return "miss", None
        if not pairing.connector_kind_allowed(pending.kind, org):
            # BC-OP-4a (§3.8.15.7): no miss, and the record stays.
            return "dark", None
        return "ok", (pending, await pairing.org_domain(db, org))


@router.post("/connectors/pair/lookup")
async def lookup_pairing(
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> Any:
    """What the program sent with the code: the machine, the kind, the
    version, the typed domain, the source address and the start time. It
    takes nothing, so the admin can read it twice."""
    org = _org(user)
    code = _code_of(await _read_json(request))
    try:
        outcome, value = await _lookup_in(org, code)
    except pairing.PairingUnavailable:
        _log.error("connector_pair.no_key")
        raise _busy() from None
    except HTTPException:
        raise
    except Exception as exc:  # the class only: a message can echo a value
        _log.warning("connector_pair.lookup_failed", error=type(exc).__name__)
        raise _busy() from None
    if outcome == "gate":
        return _gate_answer(value)
    if outcome == "miss":
        _log.info("connector_pair.miss", act="lookup")
        raise _wrong_code()
    if outcome == "dark":
        # BC-OP-4a: the kind is off for the org, as an org off the link flag.
        _log.info("connector_pair.kind_dark", act="lookup")
        raise HTTPException(status_code=404, detail="Not Found")
    pending, stored = value
    return {
        "kind": pending.kind,
        "machine": pending.machine,
        "version": pending.version,
        "domain": pending.domain,
        "domain_matches": pairing.domain_matches(pending.domain, stored),
        "org_domain": stored,
        "source_addr": pending.source_addr,
        "started_at": _iso(pending.started_at),
        "expires_at": _iso(pending.expires_at),
    }


# ── The approve ─────────────────────────────────────────────────────────────


def _label_of(body: dict[str, Any], name: str) -> str:
    raw = body.get("label", "")
    if raw is None:
        raw = ""
    if not isinstance(raw, str):
        raise _refusal(422, "bad_label")
    label = raw.strip()
    if len(label) > LABEL_MAX or not label.isprintable():
        raise _refusal(422, "bad_label")
    return label or name


def _name_of(body: dict[str, Any]) -> str:
    name = body.get("name")
    if not isinstance(name, str) or not mcp.NAME_RE.match(name):
        raise _refusal(422, "bad_name")
    return name


async def _approve_in(
    org: str, user: UserContext, code: str, *, name: str, label: str,
    mode: str, slugs: list[str], people: list[str], notice: str, confirm: bool,
) -> tuple[str, Any]:
    """``("gate", Gate)``, ``("miss", None)``, ``("dark", None)`` or
    ``("ok", dict)``. ``"dark"`` is as in :func:`_lookup_in`. A refusal that
    must write nothing raises inside the session, so it rolls back."""
    service = mcp_service(name)
    async with tenant_session(org) as db:
        await pairing.lock_org(db, org)
        gate = await pairing.gate(db, org)
        if gate is not None:
            return "gate", gate
        pending = await pairing.find_pending(db, code)
        if pending is None:
            await pairing.record_miss(db, org)
            return "miss", None
        if not pairing.connector_kind_allowed(pending.kind, org):
            # BC-OP-4a (§3.8.15.7): no miss, and the record stays.
            return "dark", None
        stored_domain = await pairing.org_domain(db, org)
        matches = pairing.domain_matches(pending.domain, stored_domain)
        if not matches and not confirm:
            raise _refusal(409, "domain_mismatch", domain=pending.domain,
                           org_domain=stored_domain)
        if notice != pairing.DATA_NOTICE_VERSION:
            raise _refusal(409, "notice_changed", notice_version=pairing.DATA_NOTICE_VERSION)
        if not await pairing.approve(db, org, pending, code):
            await pairing.record_miss(db, org)
            return "miss", None
        # The org row lock of the access rules (ACC-1, `ORG_RULE_LOCKS`).
        stored_rules, _readable = parse_rules(
            await org_integration_rules(db, org, lock="update"))
        rule_stored = service in stored_rules
        if mode == "everyone" and rule_stored and not user.has_permission(ACCESS_MANAGE):
            # Clearing a stored rule widens who may use the server.
            raise _refusal(403, "access_manage_needed", permission=ACCESS_MANAGE)
        accepted_at = datetime.now(UTC).isoformat()
        try:
            conn = await mcp.save_link(db, org, name=name, connected_by=user.email or "",
                                       label=label, connector={
                                           "kind": pending.kind,
                                           "machine": pending.machine,
                                           "version": pending.version,
                                           "domain": pending.domain,
                                           "notice_version": notice,
                                           "notice_accepted_at": accepted_at,
                                       })
        except mcp.LinkNameTaken:
            raise _refusal(409, "name_taken") from None
        revoked = await pairing.revoke_connection_credentials(
            db, org, conn.id, reason=pairing.REVOKE_REPLACED)
        written = None
        if mode != "everyone" or rule_stored:
            written = await write_rule(db, org, service, mode=mode, slugs=slugs,
                                       people=people, set_by=user.email or "")
        expired = await pairing.attach_connection(db, org, pending.id, conn.id)
        return "ok", {
            "pending": pending, "connection_id": conn.id, "status": conn.status,
            "matches": matches, "accepted_at": accepted_at, "revoked": revoked,
            "expired": expired, "written": written,
        }


@router.post("/connectors/pair/approve")
async def approve_pairing(
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> Any:
    """Approve a pairing for the org of the session.

    The body is ``{user_code, name, label?, access: {mode, people, groups},
    notice_version, confirm_other_domain}``. ``chosen`` needs
    ``admin:access:manage``. ``admins`` needs nothing more. ``everyone`` needs
    it only when a rule of the server is stored, because it clears that rule.
    """
    org = _org(user)
    body = await _read_json(request)
    code = _code_of(body)
    name = _name_of(body)
    label = _label_of(body, name)
    access = body.get("access")
    if not isinstance(access, dict):
        raise _refusal(422, "bad_access")
    mode, slugs, people = parse_rule(access)
    notice = body.get("notice_version")
    if not isinstance(notice, str) or not notice.strip():
        raise _refusal(422, "notice_required")
    confirm = body.get("confirm_other_domain", False)
    if not isinstance(confirm, bool):
        raise _refusal(422, "bad_confirm")
    if mode == "chosen" and not user.has_permission(ACCESS_MANAGE):
        raise _refusal(403, "access_manage_needed", permission=ACCESS_MANAGE)

    try:
        outcome, value = await _approve_in(
            org, user, code, name=name, label=label, mode=mode, slugs=slugs,
            people=people, notice=notice.strip(), confirm=confirm)
    except pairing.PairingUnavailable:
        _log.error("connector_pair.no_key")
        raise _busy() from None
    except HTTPException:
        raise
    except Exception as exc:  # the class only: a message can echo a value
        _log.warning("connector_pair.approve_failed", error=type(exc).__name__)
        raise _busy() from None
    if outcome == "gate":
        return _gate_answer(value)
    if outcome == "miss":
        _log.info("connector_pair.miss", act="approve")
        raise _wrong_code()
    if outcome == "dark":
        # BC-OP-4a: the kind is off for the org, as an org off the link flag.
        _log.info("connector_pair.kind_dark", act="approve")
        raise HTTPException(status_code=404, detail="Not Found")

    pending: pairing.Pending = value["pending"]
    service = mcp_service(name)
    record_admin_change(
        user.email, PAIRED_ACTION, f"integration:{service}",
        connection_id=value["connection_id"], pairing_id=pending.id, name=name,
        kind=pending.kind, machine=pending.machine, version=pending.version,
        domain=pending.domain, domain_matches=value["matches"],
        notice_version=pairing.DATA_NOTICE_VERSION, notice_accepted_at=value["accepted_at"],
        access_mode=mode, revoked_credentials=value["revoked"],
        expired_pairings=value["expired"],
    )
    written = value["written"]
    if written is not None:
        record_admin_change(
            user.email, "org.integration_access_set", f"integration:{service}",
            mode=mode, subjects=written.subjects,
        )
    invalidate_access()
    _log.info("connector_pair.approved", pairing=pending.id,
              connection=value["connection_id"], by=user.email)
    return {
        "connector_id": value["connection_id"],
        "name": name,
        "status": value["status"],
        "domain_matches": value["matches"],
        "access": written.item if written is not None else {"service": service,
                                                            "mode": "everyone"},
    }
