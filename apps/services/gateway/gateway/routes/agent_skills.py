"""Per-agent skill toggles — WS-23 S2 (specs/skills_registry.md §3, §4).

GET /agent/{name}/skills
    Gated ``feature:agents`` (task 4110). The stored ``agent_skill_setting`` rows for one agent (agent-wide
    ``instance = ''``), plus the derived disabled-family list and which
    families are not toggleable and why.

PUT /agent/{name}/skills
    Replace the agent's settings wholesale (the ``PUT
    /admin/members/{email}/overrides`` convention — the body is the complete
    explicit state, provenance columns reason/set_by/set_at recorded on every
    row). Gated ``admin:access:manage``: a skill toggle is an access decision,
    the same seam that governs member overrides.

Rules enforced HERE, at the API (the spec's three rules §2):
    * a family must exist in ``SKILL_FAMILIES`` — unknown slugs are 422;
    * ``core`` is the un-toggleable floor — 422 (rule 2);
    * ``apps`` is managed via App grants (an app grant is an explicit
      per-agent permission with its own management surface) — 422;
    * writes always record reason / set_by.

Enforcement of stored rows happens in ONE place for both runtimes:
``orchestrator._tool_injection._resolve_injected_scope`` (intersection only —
a toggle can only narrow; no rows ⇒ byte-identical to today).

Every I/O seam is a module-level function so route tests patch the SUT
submodule hermetically (the ``test_admin_groups.py`` convention).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from acb_auth import UserContext, get_current_user, require_feature, require_permission
from acb_common import get_logger
from fastapi import APIRouter, Depends, HTTPException
from gateway.db import tenant_session as _tenant_session
from pydantic import BaseModel
from sqlalchemy import text

# H2 (task 566): `agent_skill_setting` is a tenant table. Both handlers run in a
# member's request, where `get_current_user` bound the tenant from the identity,
# so the ambient `tenant_session()` is the right seam. The block is ONE
# transaction and COMMITS ON EXIT: a `commit()` inside it ends the transaction and
# drops the bind (`SET LOCAL`). The next read then matches no row, with no error,
# and the PUT would answer that no family is off. So each handler reads its answer
# INSIDE the block, and never commits there. Fence: `tests/unit/test_agent_skills_per_org_r8.py`.
#
# Task 3861 (migration 934): the key starts with the organization, so two orgs
# can hold one family of one agent. Each statement names the bound org. A role
# that bypasses RLS would else read, and delete, the switches of another org.
# With no tenant the value is NULL and matches no row.
_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

_log = get_logger("gateway.agent_skills")

router = APIRouter(prefix="/agent", tags=["agents"])

#: Families the toggle surface refuses, with the reason the UI shows.
NON_TOGGLEABLE: dict[str, str] = {
    "core": (
        "The guaranteed core floor — always injected, never toggleable "
        "(skills_registry.md rule 2)."
    ),
    "apps": (
        "Managed via App grants — a granted Custom App is an explicit "
        "per-agent permission with its own management surface."
    ),
}


# ── Models ──────────────────────────────────────────────────────────────────

class SkillSettingEntry(BaseModel):
    family: str
    enabled: bool
    reason: str = ""


class SkillSettingsRequest(BaseModel):
    settings: list[SkillSettingEntry]


# ── Seams (module-level so tests patch the SUT submodule, hermetically) ─────

def _known_agent_names() -> set[str] | None:
    """Registered agent names, or ``None`` when the registry is unavailable
    (best-effort — a registry hiccup must not 404 every settings read)."""
    try:
        from gateway.routes.agent import (  # noqa: PLC0415
            _AGENT_REGISTRY, _load_dynamic_agents,
        )
        return {
            str(a.get("name"))
            for a in _load_dynamic_agents() + _AGENT_REGISTRY
            if a.get("name")
        }
    except Exception:  # noqa: BLE001
        return None


def _record_change(actor: str | None, action: str, target: str,
                   **payload: Any) -> None:
    """Append to the audit log, best-effort, through the ONE admin writer.

    ``admin._common.record_admin_change`` stamps the bound tenant and skips
    a tenant-less event with ``ACB_GRAPH_TENANT_BIND`` on (task 2221). So the
    row lands in the admin's org, never under the operator org. A failed
    audit still never fails the toggle. Fence:
    ``tests/unit/test_agent_skills_audit_org_r8.py`` (R8).
    """
    from gateway.routes.admin._common import record_admin_change

    record_admin_change(actor, action, target, **payload)


def _iso(value: Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return "" if value is None else str(value)


# ── Shared read ─────────────────────────────────────────────────────────────

async def _settings_payload(db: Any, name: str) -> dict[str, Any]:
    rows = (
        await db.execute(
            text(
                "SELECT family, enabled, reason, set_by, set_at "
                "  FROM agent_skill_setting "
                f" WHERE organization_id = {_BOUND_ORG} "
                "   AND agent_name = :name AND instance = '' "
                " ORDER BY family"
            ),
            {"name": name},
        )
    ).mappings().all()
    settings = [
        {
            "family": r["family"],
            "enabled": bool(r["enabled"]),
            "reason": r["reason"] or "",
            "set_by": r["set_by"] or "",
            "set_at": _iso(r["set_at"]),
        }
        for r in rows
    ]
    return {
        "agent": name,
        "instance": "",
        "settings": settings,
        "disabled_families": sorted(
            s["family"] for s in settings if not s["enabled"]
        ),
        "non_toggleable": NON_TOGGLEABLE,
    }


def _require_known_agent(name: str) -> None:
    known = _known_agent_names()
    if known is not None and name not in known:
        raise HTTPException(
            status_code=404, detail=f"No registered agent '{name}'."
        )


# ── Endpoints ───────────────────────────────────────────────────────────────

# Task 4110: the read takes ``feature:agents``, the gate of the Agents pane.
@router.get("/{name}/skills", summary="Per-agent skill-family settings",
            dependencies=[require_feature("agents")])
async def get_agent_skills(
    name: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Stored skill settings for one agent (agent-wide instance)."""
    _require_known_agent(name)
    async with _tenant_session() as db:
        return await _settings_payload(db, name)


@router.put("/{name}/skills",
            summary="Replace an agent's skill-family settings",
            dependencies=[require_permission("admin:access:manage")])
async def set_agent_skills(
    name: str,
    req: SkillSettingsRequest,
    admin: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Replace the agent's settings wholesale.

    The body is the complete explicit state for ``instance = ''``: a family
    not listed reverts to the default (enabled — injection unchanged, spec
    rule 3). Enforcement reads only ``enabled = false`` rows, so the minimal
    body is just the disabled families; explicit ``enabled = true`` rows are
    kept as a recorded decision.
    """
    from acb_skills.skill_families import SKILL_FAMILIES  # noqa: PLC0415

    _require_known_agent(name)

    cleaned: list[tuple[str, bool, str]] = []
    seen: set[str] = set()
    for entry in req.settings:
        family = (entry.family or "").strip()
        if family in NON_TOGGLEABLE:
            raise HTTPException(status_code=422, detail=NON_TOGGLEABLE[family])
        if family not in SKILL_FAMILIES:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Unknown skill family '{family}'. Valid families: "
                    f"{sorted(set(SKILL_FAMILIES) - set(NON_TOGGLEABLE))}."
                ),
            )
        if family in seen:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Duplicate setting for '{family}' — one row per family."
                ),
            )
        seen.add(family)
        cleaned.append((family, bool(entry.enabled), entry.reason or ""))

    async with _tenant_session() as db:
        await db.execute(
            text(
                "DELETE FROM agent_skill_setting "
                f" WHERE organization_id = {_BOUND_ORG} "
                "   AND agent_name = :name AND instance = ''"
            ),
            {"name": name},
        )
        for family, enabled, reason in cleaned:
            await db.execute(
                text(
                    "INSERT INTO agent_skill_setting "
                    "  (organization_id, agent_name, instance, family, enabled, "
                    "   reason, set_by) "
                    f"VALUES ({_BOUND_ORG}, :name, '', :family, :enabled, :reason, :by)"
                ),
                {"name": name, "family": family, "enabled": enabled,
                 "reason": reason, "by": admin.email},
            )
        # No `commit()` here: the block commits on exit, and the read below
        # must run in the same bound transaction.
        payload = await _settings_payload(db, name)

    _log.info("agent_skills_set", agent=name, by=admin.email,
              count=len(cleaned),
              disabled=payload["disabled_families"])
    # The settings themselves, not just the count: "which agent lost memory
    # and why" is the question this record exists to answer.
    _record_change(admin.email, "agents.skill_settings_set", f"agent:{name}",
                   settings=[{"family": f, "enabled": e, "reason": r}
                             for f, e, r in cleaned])
    return payload
