"""Skills catalog — WS-23 S1 (specs/skills_registry.md §4, read-only).

GET /integrations/skills
    The skill-family catalog (``acb_skills.skill_families.SKILL_FAMILIES``)
    with per-family MEASURED token cost — each family's marginal system-prompt
    addendum (rendered by the real ``_build_injected_tools_addendum``) plus
    its tools' JSON schemas, counted with the same tokenizer
    ``assemble_run_context`` uses — and a per-agent matrix of which families
    each registered agent's declared ``config.json: tool_scope`` intersects.

Read-only by design: S1 changes NOTHING about what is injected into a run.
Toggles (settings table + PUT) are S2. Gated exactly like the sibling
``/integrations`` endpoints: router-level ``require_feature_router
("integrations")`` + the app-wide default-deny auth, ``get_current_user`` on
the endpoint.

WS-67 OA-7a: a tool pack (a family with an ``owner``) is priced from its
owner's own tools, which ``_platform_tools_by_name`` never sees, so
:func:`_pack_tools_by_name` adds them. The matrix shows no pack for any
agent, because no run is injected with one.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from acb_auth import UserContext, get_current_user, require_feature_router
from acb_common import get_logger
from fastapi import APIRouter, Depends

_log = get_logger("gateway.integrations_skills")

router = APIRouter(
    prefix="/integrations", tags=["integrations"],
    dependencies=[require_feature_router("integrations")],
)


# ── Seams (module-level so tests patch the SUT submodule, hermetically) ─────

def _platform_tools_by_name() -> dict[str, Any]:
    """name → callable for every statically injectable platform tool.

    The static set from ``_collect_injectable_platform_tools`` plus the
    workflow trio (injected per-agent but with fixed names/signatures).
    Dynamic ``app_<slug>_<action>`` tools are per-grant and excluded.
    """
    out: dict[str, Any] = {}
    try:
        from orchestrator._tool_injection import (  # noqa: PLC0415
            _collect_injectable_platform_tools,
        )
        for fn in _collect_injectable_platform_tools():
            out[getattr(fn, "__name__", "")] = fn
    except Exception:  # noqa: BLE001 — orchestrator not importable here
        _log.warning("skills.platform_tools_unavailable")
    try:
        from orchestrator.workflow_tools import (  # noqa: PLC0415
            get_workflow_run, list_workflows, run_workflow,
        )
        for fn in (list_workflows, run_workflow, get_workflow_run):
            out[fn.__name__] = fn
    except Exception:  # noqa: BLE001
        pass
    out.pop("", None)
    return out


def _owner_module(owner: str) -> Any | None:
    """The ``agents.py`` module of in-repo agent *owner*, or None.

    WS-67 OA-7b: the ONE loader of a pack owner is
    ``orchestrator._tool_injection._pack_owner_module``, which the run
    builder uses too. It imports the module once for this process, from the
    STATIC ``_AGENT_REGISTRY`` only. It keeps a failed import as None, so a
    catalog GET does not import a broken owner again (OA-7a verifier F2).
    An owner that raises ``SystemExit`` at import gives None and cannot stop
    the process (F3). The catalog reads the signature and the docstring of
    each tool for the price, and it calls no tool.
    """
    from orchestrator._tool_injection import _pack_owner_module

    return _pack_owner_module(owner)


def _pack_tools_by_name() -> dict[str, Any]:
    """name → callable for the tools of each tool pack (WS-67 OA-7a).

    A pack holds its owner's own tools, which injection never offers. The
    tools are the ones the owner builds (``tool_packs.owner_tools``), so the
    price follows the owner's real signatures and docstrings. Best-effort:
    an owner that does not load prices nothing, as an unimportable platform
    tool does in :func:`_platform_tools_by_name`.
    """
    from acb_skills import skill_families
    from acb_skills.tool_guard import tool_name
    from orchestrator._tool_injection import _owner_pack_tools

    out: dict[str, Any] = {}
    for slug in skill_families.pack_slugs():
        owner = str(skill_families.SKILL_FAMILIES[slug]["owner"])
        try:
            module = _owner_module(owner)
            if module is None:
                _log.warning("skills.pack_owner_unavailable", pack=slug, owner=owner)
                continue
            # OA-8b: the run path's per-owner cache, so a catalog read does
            # not build the 120 Projects tools again for each pack.
            for fn in _owner_pack_tools(slug, owner, module):
                # OA-8b: a MAF ``FunctionTool`` (the Projects tools) has a
                # ``name`` and no ``__name__``, so ``tool_name`` reads both.
                out[tool_name(fn)] = fn
        except Exception as exc:  # a price never breaks the catalog
            _log.warning(
                "skills.pack_tools_unavailable", pack=slug, owner=owner,
                error_type=type(exc).__name__,
            )
    out.pop("", None)
    return out


def _addendum_for_scope(scope: frozenset[str] | None) -> str:
    """Render the real injected-tools addendum for an effective scope."""
    from orchestrator._tool_injection import (  # noqa: PLC0415
        _build_injected_tools_addendum,
    )
    from acb_common.assistant_profile import image_analysis_for  # noqa: PLC0415
    from acb_common.db import current_tenant  # noqa: PLC0415

    # WS-VOX VOX-3: the text depends on the org flag, so the key says it.
    return _build_injected_tools_addendum(
        effective_scope=scope,
        image_org_on=bool(image_analysis_for(current_tenant())),
    )


def _count_tokens(text: str) -> int:
    """Same tokenizer as ``assemble_run_context`` (acb_llm.context)."""
    from acb_llm.context import count_message_tokens  # noqa: PLC0415
    return count_message_tokens([{"role": "system", "content": text}])


def _core_tool_names() -> frozenset[str]:
    from orchestrator._tool_injection import (  # noqa: PLC0415
        _CORE_STANDARD_TOOL_NAMES,
    )
    return frozenset(_CORE_STANDARD_TOOL_NAMES)


def _disabled_families_by_agent(
    organization_id: str | None,
) -> dict[str, frozenset[str]]:
    """agent name → families an admin disabled (WS-23 S2), best-effort.

    Reads the same ``agent_skill_setting`` rows the enforcement seam
    (``_tool_injection._load_disabled_skill_families``) resolves at run
    start, so the matrix shows the EFFECTIVE surface — stored settings on top
    of declared scope. Any failure (table not migrated, DB down) returns
    empty: the catalog then shows declared scope only, exactly S1's view.

    H-201: the read binds the caller's tenant (``agent_skill_setting`` has
    FORCE RLS). With no tenant it reads nothing and returns empty. The
    statement names the tenant too, for a role that bypasses RLS (task 3861).
    """
    if not organization_id:
        return {}
    try:
        from acb_graph import tenant_session  # noqa: PLC0415
        from gateway.routes.agent_skills import _BOUND_ORG  # noqa: PLC0415
        from sqlalchemy import text as _text  # noqa: PLC0415
        with tenant_session(organization_id) as s:
            rows = s.execute(
                _text(
                    "SELECT agent_name, family FROM agent_skill_setting "
                    f"WHERE organization_id = {_BOUND_ORG} "
                    "AND instance = '' AND enabled = false"
                ),
            ).fetchall()
        out: dict[str, set[str]] = {}
        for r in rows:
            out.setdefault(str(r[0]), set()).add(str(r[1]))
        return {k: frozenset(v) for k, v in out.items()}
    except Exception:  # noqa: BLE001 — settings must never break the catalog
        return {}


def _list_agents() -> list[dict[str, Any]]:
    """Every registered agent (static registry + dynamic table), best-effort."""
    try:
        from gateway.routes.agent import (  # noqa: PLC0415
            _AGENT_REGISTRY, _load_dynamic_agents,
        )
        dynamic = _load_dynamic_agents()
        dyn_names = {a.get("name") for a in dynamic}
        return [a for a in _AGENT_REGISTRY if a.get("name") not in dyn_names] + dynamic
    except Exception:  # noqa: BLE001
        _log.warning("skills.agent_registry_unavailable")
        return []


def _declared_tool_scope(
    agent_name: str, local_path: str | None = None,
) -> list[str] | None:
    """Read ``config.json: tool_scope`` the same way the executor's loader
    sees it — clone/workspace first, then the ``local_path`` source (the
    ``_declared_runtime`` convention in routes/agent.py). ``None`` = the agent
    declares no scope (injection is fail-open: it receives everything)."""
    candidates: list[Path] = []
    try:
        from gateway.routes.workspace import (  # noqa: PLC0415
            _agent_workspace_dir,
        )
        ws = _agent_workspace_dir(agent_name)
        if ws is not None:
            candidates.append(Path(ws) / "config.json")
    except Exception:  # noqa: BLE001
        pass
    if local_path:
        candidates.append(Path(local_path) / "config.json")
    for cfg_path in candidates:
        try:
            if cfg_path.is_file():
                data = json.loads(
                    cfg_path.read_text(encoding="utf-8", errors="replace")
                )
                scope = data.get("tool_scope")
                if isinstance(scope, list) and scope:
                    return [str(s) for s in scope]
                return None  # config found, no scope declared
        except Exception:  # noqa: BLE001
            continue
    return None


# ── Endpoint ────────────────────────────────────────────────────────────────

@router.get("/skills")
async def skills_catalog(
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The read-only skills catalog + per-agent family matrix (S1)."""
    from acb_skills import skill_families, tool_packs  # noqa: PLC0415
    from orchestrator._tool_injection import (  # noqa: PLC0415
        _resolve_injected_scope,
    )

    # A pack is priced from its owner's tools (WS-67 OA-7a). A pack name
    # never shadows a platform tool: the drift gate keeps each name in one
    # family.
    catalog = skill_families.build_catalog(
        tools_by_name={**_pack_tools_by_name(), **_platform_tools_by_name()},
        addendum_for_scope=_addendum_for_scope,
        count_tokens=_count_tokens,
        core_tool_names=_core_tool_names(),
    )

    # FORGE-W4: a pack that this org must not see yet has no row.
    hidden = tool_packs.hidden_packs(user.organization_id)
    catalog["families"] = [f for f in catalog["families"] if f["slug"] not in hidden]

    disabled_map = _disabled_families_by_agent(user.organization_id)

    agents_out: list[dict[str, Any]] = []
    for a in _list_agents():
        name = (a.get("name") or "").strip()
        if not name:
            continue
        scope = _declared_tool_scope(name, a.get("local_path"))
        # S2: stored settings intersect the declared scope — the SAME resolve
        # the injection seam runs, so the matrix shows the effective surface.
        disabled = disabled_map.get(name, frozenset())
        resolved = _resolve_injected_scope(scope, disabled_families=disabled)
        fams = skill_families.families_for_scope(
            scope,
            resolved_scope=frozenset(resolved) if resolved is not None else None,
        )
        # Scope-independent families (workflows) are honored at their own
        # append site, not via the resolved tool set — subtract explicitly.
        # core/apps stay: the API refuses toggling them, and enforcement
        # ignores such rows defensively, so the display matches enforcement
        # even against a hand-edited table.
        fams = [f for f in fams if f not in disabled or f in ("core", "apps")]
        agents_out.append({
            "name": name,
            "description": a.get("description", ""),
            "tool_scope_declared": scope is not None,
            "families": fams,
            # Families an admin explicitly toggled off (agent_skill_setting).
            "disabled_families": sorted(disabled),
            # No tool_scope ⇒ injection is fail-open today (spec rule 3):
            # the agent receives every family (minus explicit disables).
            "all_families": scope is None and not disabled,
        })

    return {**catalog, "agents": agents_out}
