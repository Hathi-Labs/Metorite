"""Agent workspace file-browser API (ST-AV-01).

Endpoints
---------
GET  /agent/workspace/{session_id}
    Returns a JSON tree of files in the session's workspace directory.
    Response: { "session_id": str, "root": str, "files": [FileEntry] }

GET  /agent/workspace/{session_id}/file?path=<rel_path>
    Returns the raw file bytes (streamed).  50 MB cap.

GET  /agent/artifacts?agent=<name>&category=<inputs|outputs|agent-data>
    Artifact browser — lists the files of the CALLER'S OWN agent
    workspaces (a ``personal`` agent's state dir). A shared agent's clone is
    one folder for every tenant, so it is never served (H-201 part 2).
    Supports filtering by agent name and category (folder).
    Response: { "artifacts": [ArtifactEntry] }
    Use Content-Disposition: inline for browser display.

DELETE /agent/workspace/{session_id}/file?path=<rel_path>
    Delete a file from the workspace.

POST /agent/workspace/{session_id}/upload
    Upload one or more files (multipart/form-data).  Files land in the
    session's attachment folder: ``inputs/<thread slug>/`` in a shared agent's
    tenant dir, else ``inputs/`` (H-229).  Returns the created FileEntry objects.

PATCH /agent/workspace/{session_id}
    Set or update the workspace_path for a session (called by write_artifact tool).

POST /agent/workspace/{session_id}/events
    Push an artifact_created / artifact_updated event from a tool call.
    Stored in a per-session in-memory queue consumed by the SSE endpoint.

GET /agent/workspace/{session_id}/events
    SSE stream: emits artifact_created / artifact_updated events pushed via POST.
    Consumed by the Next.js proxy to forward them into the existing chat SSE stream.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import mimetypes
import os
import stat as _stat_mod
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from acb_auth import UserContext, get_current_user
from acb_common import get_logger

# The excluded dirs, the secret and junk names and the blocked-path rule are
# ONE rule in ``acb_skills.agent_paths`` since 2026-10-11, because
# ``package_artifacts`` must leave out the same files. These names are aliases.
from acb_skills.agent_paths import EXCLUDED_DIRS as _EXCLUDED_DIRS
from acb_skills.agent_paths import is_blocked_rel as _is_blocked_path
from acb_skills.agent_paths import is_hidden_or_secret_name as _is_hidden_or_secret_file
from acb_skills.agent_paths import is_thread_package_rel
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response, StreamingResponse
from gateway.file_headers import file_headers
from pydantic import BaseModel

_log = get_logger("gateway.workspace")

router = APIRouter(prefix="/agent", tags=["workspace"])

_MAX_FILE_BYTES = 50 * 1024 * 1024  # 50 MB hard cap

# In-memory queues: session_id → list of asyncio.Queue
# Each SSE subscriber gets its own queue so multiple browser tabs work.
_artifact_subscribers: dict[str, list[asyncio.Queue]] = defaultdict(list)


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------

class FileEntry(BaseModel):
    path: str           # relative to workspace root
    name: str
    size: int           # bytes
    modified_at: str    # ISO-8601
    mime_type: str
    is_dir: bool = False


class WorkspaceTree(BaseModel):
    session_id: str
    root: str           # absolute workspace root path (for display only)
    files: list[FileEntry]


class WorkspacePatchRequest(BaseModel):
    workspace_path: str


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _blob_key_for_workspace(workspace: Path) -> tuple[str, str]:
    """The blob-store ``(agent_name, instance)`` key for a workspace root.

    A shared workspace lives at ``{agents_clone_dir}/repos/<agent_name>`` (the
    basename IS the agent name); a tenant workspace at
    ``{agents_clone_dir}/state/<agent_name>/<slug>`` carries its instance in
    the ``.cc-instance`` marker. One mapping, shared with the agent-side
    write-through (``acb_skills.agent_paths.workspace_blob_key``), so a file
    edited in the file manager lands in the SAME partition the run that
    created it used.
    """
    try:
        from acb_skills.agent_paths import workspace_blob_key

        return workspace_blob_key(workspace)
    except Exception:
        return workspace.name, ""


async def _mirror_gateway_write(
    workspace: Path,
    rel_path: str,
    data: bytes,
    *,
    action: str,
    session_id: str | None,
    organization_id: str | None = None,
    owner_email: str | None = None,
    via: str = "upload",
) -> None:
    """Write-through a gateway file write into the authoritative blob store.

    Mirrors app-side writes (PUT save, upload) to Postgres so a file edited in
    the file manager is as durable as one the agent wrote. No-op for paths
    outside agent-data/inputs/outputs or when the store is unavailable.

    *organization_id* is the caller's tenant, from the authenticated identity
    (H-201 part 2). ``None`` falls back to the tenant the request bound.

    *owner_email* and *via* are the provenance of the registry row (WS-60
    AM-1): the member who uploaded or saved the file, and the door
    (``upload`` or ``app``). With no owner, no row is registered.
    """
    try:
        from acb_memory import is_stored_path, put_file
        from acb_memory.artifacts import Provenance
    except ImportError:
        return
    rel = rel_path.replace("\\", "/")
    if not is_stored_path(rel):
        return
    import mimetypes as _mt

    mime = _mt.guess_type(rel)[0] or "application/octet-stream"
    agent, instance = _blob_key_for_workspace(workspace)
    prov = (
        Provenance(owner_email=owner_email, made_by="member", via=via, session_id=session_id)
        if owner_email else None
    )
    try:
        await put_file(
            agent, rel, data,
            mime_type=mime, action=action, session_id=session_id, actor="user",
            instance=instance, organization_id=organization_id, provenance=prov,
        )
    except Exception as exc:
        from acb_memory.blob_store import log_fields

        _log.warning("workspace.blob_mirror_failed", **log_fields(rel, exc))


async def _faultin_from_store(
    workspace: Path, rel_path: str, organization_id: str | None = None,
    *, accept: Any = None,
) -> bool:
    """Restore a file missing from the disk cache from the authoritative store.

    Returns True and writes the file to disk if the store had it, else False.
    Only applies to the three backed folders; a no-op otherwise.
    *organization_id* is the caller's tenant (see :func:`_mirror_gateway_write`).

    *accept* is an async check on the stored bytes, made BEFORE anything is
    written (H-227). A loose file of a shared agent's tenant dir restores
    only for a session that the blob history shows wrote those bytes
    (:func:`_session_owns_loose`). A refused file is never written to disk.

    H-201 part 3 (``projects_ai_chat.md`` §21.15):

    * It never writes into a shared clone. That is a backstop, because no
      session root lies in ``repos/`` any more.
    * A tenant dir (``o:<org>``) restores only for a caller of that tenant.
    * A tenant dir that misses its own key reads this tenant's older row
      (``instance=''``). That row is how a document that the Projects chat
      linked before the tenant dir existed still opens, for its own tenant
      only. The read is in the caller's tenant, so another org's row is
      never seen.
    """
    rel = rel_path.replace("\\", "/").lstrip("/")
    try:
        from acb_memory import get_file, is_stored_path
        from acb_skills.agent_paths import is_kept_rel, is_tenant_instance, tenant_instance
    except ImportError:
        return False
    if not is_stored_path(rel) or is_kept_rel(rel):
        return False  # AM-10: a kept file is the library's, and never a file on disk
    if _is_shared_clone(workspace):
        return False
    agent, instance = _blob_key_for_workspace(workspace)
    tenant_dir = is_tenant_instance(instance)
    if tenant_dir and (
        not organization_id or instance != tenant_instance(organization_id)
    ):
        return False
    data = await get_file(agent, rel, instance=instance, organization_id=organization_id)
    if data is None and tenant_dir:
        data = await get_file(agent, rel, instance="", organization_id=organization_id)
    if data is None:
        return False
    if accept is not None and not await accept(data):
        return False
    from acb_skills import safe_open

    # WS-43d (§7.5 rule B): the blob goes back into the dir through the safe
    # opener, so a link that a container planted cannot point the write at a
    # host file.
    try:
        await asyncio.to_thread(
            safe_open.write_bytes, workspace, _open_rel(workspace, rel), data,
        )
    except (safe_open.UnsafePath, OSError) as exc:
        _log.warning("workspace.faultin_refused", agent=agent, path=rel, error=str(exc)[:200])
        return False
    _log.info("workspace.faulted_in", agent=agent, path=rel)
    return True


async def _mirror_gateway_delete(
    workspace: Path, rel_path: str, *, session_id: str | None,
    organization_id: str | None = None,
) -> None:
    """Write-through a gateway file delete into the blob store.

    H-201 part 3: a delete in a tenant dir (``o:<org>``) also deletes this
    tenant's older row at the same path (``instance=''``). Otherwise the next
    rehydrate would bring the file back from that row.
    """
    try:
        from acb_memory import delete_file, is_stored_path
        from acb_skills.agent_paths import is_tenant_instance
    except ImportError:
        return
    rel = rel_path.replace("\\", "/")
    if not is_stored_path(rel):
        return
    agent, instance = _blob_key_for_workspace(workspace)
    keys = [instance, ""] if is_tenant_instance(instance) else [instance]
    for key in keys:
        try:
            await delete_file(
                agent, rel,
                session_id=session_id, actor="user", instance=key,
                organization_id=organization_id,
            )
        except Exception as exc:
            _log.warning("workspace.blob_delete_mirror_failed", path=rel, error=str(exc)[:200])


def _is_under(path: Path, root: Path, *, strictly: bool = False) -> bool:
    """True when *path* is *root* or lies below it. Both are resolved."""
    try:
        if not path.is_relative_to(root):
            return False
    except ValueError:
        return False
    return path != root if strictly else True


def _app_workspace_for(
    resolved: Path, user_email: str | None, organization_id: str | None,
    *, write: bool,
) -> bool:
    """True when *resolved* is inside the workspace of an app of this tenant.

    The ``apps`` read runs in the caller's tenant, so an app of another
    tenant is not found. A write also needs edit rights on that app, the
    same rule the app routes use (``_common.can_edit``).

    ⚠️ A Studio package (``format = 'manifest'``, WS-STU A3) is not an app
    here, and it stores ``workspace_path = ''``. ``Path('')`` resolves to the
    working directory of the process, so a package would bind a session to
    that whole folder. Two guards: the query skips a package, and
    ``workspace_dir`` refuses an empty or blank path. Fences:
    ``test_studio_packages_r8.py`` and ``test_studio_packages_store.py``.
    """
    from acb_auth import UserContext as _UC
    from acb_auth.roles import UserRole
    from acb_graph import tenant_session
    from gateway.routes.apps._common import can_edit, workspace_dir
    from sqlalchemy import text

    with tenant_session(organization_id) as s:
        apps = s.execute(text(
            "SELECT id, owner_email, workspace_path FROM apps "
            "WHERE workspace_path IS NOT NULL "
            "AND format IS DISTINCT FROM 'manifest'")).fetchall()
        for app in apps:
            folder = workspace_dir(app.workspace_path)
            if folder is None:
                continue
            try:
                ws = folder.resolve(strict=True)
            except OSError:
                continue
            if not _is_under(resolved, ws):
                continue
            if not write:
                return True
            grants = [(g.subject, g.role) for g in s.execute(
                text("SELECT subject, role FROM app_grants WHERE app_id = :i"),
                {"i": app.id}).fetchall()]
            member = _UC(email=user_email, role=UserRole.EMPLOYEE,
                         organization_id=organization_id)
            if can_edit(app, member, grants):
                return True
    return False


def _allowed_workspace(
    raw: str, *, session_id: str, user_email: str | None,
    organization_id: str | None, write: bool,
) -> Path | None:
    """The resolved workspace root, or ``None`` when *raw* is not allowed.

    H-201 fix round 1 (P0). ``chat_session.workspace_path`` is the root that
    every file route trusts, and ``_safe_resolve`` checks containment only
    against it. So a PATCH of ``/`` made the whole disk readable. The path is
    resolved with every symlink followed, and it must then lie under a root
    that the server derives:

    * **Write (the PATCH).** The browser is the only member writer. It binds
      the Workshop session to the workspace of an app that the member may
      edit, in the member's tenant. Nothing else is allowed.
    * **Read.** A writer (``write_artifact``) stores the run's own
      directory. So a read also takes the caller's own state directory for
      that agent, the caller's tenant dir for that agent, or this session's
      scratch directory. Anything else counts as absent.

    H-201 part 3 (``projects_ai_chat.md`` §21.15): a read no longer takes a
    directory below an agent clone root, ``repos/``. A shared agent runs
    each tenant in its own tenant dir, so a stored clone path of an older
    session counts as absent. Step 2 of :func:`_get_workspace_path` then gives
    the caller's tenant dir.
    """
    import tempfile

    try:
        resolved = Path(raw).expanduser().resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        return None
    if not resolved.is_dir():
        return None

    from gateway.routes.apps._common import apps_root

    if _is_under(resolved, apps_root().resolve(), strictly=True):
        return resolved if _app_workspace_for(
            resolved, user_email, organization_id, write=write) else None
    if write:
        return None

    from acb_skills.agent_paths import (
        agent_state_dir,
        is_valid_agent_name,
        state_root,
        tenant_instance,
    )

    try:
        state = state_root().resolve()
    except OSError:
        state = None
    if state is not None and _is_under(resolved, state, strictly=True):
        agent = resolved.relative_to(state).parts[0]
        if not is_valid_agent_name(agent):
            return None
        instance = _agent_instance_for(agent, user_email)
        if instance:
            own = agent_state_dir(agent, instance).resolve()
            if _is_under(resolved, own):
                return resolved
        if organization_id:
            tenant = agent_state_dir(agent, tenant_instance(organization_id)).resolve()
            if _is_under(resolved, tenant):
                return resolved
        return None

    scratch = (Path(tempfile.gettempdir()) / "acb_artifacts" / session_id).resolve()
    if _is_under(resolved, scratch):
        return resolved
    return None


def _is_shared_clone(workspace: Path) -> bool:
    """True when *workspace* lies under an agent clone root, ``repos/``.

    That is a shared agent's one clone, which holds its code for every
    tenant. H-201 part 2, P0-A: no member may change it through a session
    route. H-201 part 3 moved each run into a tenant dir, and no session
    root lies in ``repos/`` any more. This check stays as a backstop.
    """
    from acb_common import get_settings

    settings = get_settings()
    clone_root = Path(getattr(
        settings, "agents_clone_dir", str(Path.home() / ".acb" / "agents")))
    try:
        resolved = workspace.resolve()
    except OSError:
        return True
    for repos in (clone_root / "repos", Path("/tmp/acb_agents") / "repos"):
        try:
            if _is_under(resolved, repos.resolve()):
                return True
        except OSError:
            continue
    return False


def _refuse_shared_clone_write(workspace: Path) -> None:
    """403 when a session route would change a shared agent's clone."""
    if _is_shared_clone(workspace):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="A shared agent's workspace is read-only.",
        )


#: The names of a chat session that mean the default agent. The chat proxy
#: (`app/api/agent/chat/route.ts`) runs each of them as the orchestrator, from
#: `DEFAULT_AGENT_NAMES` in `workbench/control_plane/src/lib/chatMemorySave.ts`.
#: This set mirrors that one. Fence: `src/lib/chatUpload.test.ts` compares them.
_DEFAULT_CHAT_AGENT_ALIASES: frozenset[str] = frozenset({
    "orchestrator", "default", "metorite", "",
})


def _chat_agent_name(name: str | None) -> str:
    """The agent that runs a chat session named *name*, as the proxy maps it."""
    clean = str(name or "").strip()
    return "orchestrator" if clean.lower() in _DEFAULT_CHAT_AGENT_ALIASES else clean


def _get_workspace_path(
    session_id: str, user_email: str | None, organization_id: str | None,
) -> Path | None:
    """Look up workspace_path from Postgres for this session.

    H-201 (``projects_ai_chat.md`` §21.13). ``chat_session`` is FORCE RLS in
    production, so the read opens ``acb_graph.tenant_session`` for the
    caller's tenant. The route passes ``user.organization_id``, which the
    server resolves from the authenticated identity, never from the request.
    With no tenant the read raises ``TenantUnbound`` and the app handler
    answers 403. Nothing falls back to an unbound session.

    Fallback chain:
    1. Explicit ``workspace_path`` column (set by write_artifact or PATCH
       endpoint) — for an instanced agent this already points at the tenant
       state dir the run used, so no user is needed to resolve it.
    2. Agent workspace derived from the session's ``agent_name``, resolved
       for the viewer (H-201 part 3, ``projects_ai_chat.md`` §21.15):

       * a ``personal`` agent gives the viewer's own state dir
         (:func:`_member_agent_workspace`);
       * a ``shared`` agent gives the viewer's tenant dir, keyed by
         *organization_id* (:func:`_tenant_agent_workspace`). It is never
         the clone;
       * a ``team`` agent keeps the older rule.
    """
    from acb_graph import tenant_session
    from gateway.db import TenantUnbound

    try:
        from sqlalchemy import text

        with tenant_session(organization_id) as s:
            row = s.execute(
                text("SELECT workspace_path, agent_name FROM chat_session WHERE id = :id"),
                {"id": session_id},
            ).fetchone()

        if row is None:
            return None

        # ── 1. Explicit workspace_path ──────────────────────────────────────
        # H-201 fix round 1 (P0): a stored value is attacker input, because
        # an earlier PATCH or a legacy writer put it there. A value that
        # fails the allowed-root check counts as absent, so the chain goes on
        # to step 2 and a warning is logged.
        if row.workspace_path:
            allowed = _allowed_workspace(
                row.workspace_path, session_id=session_id,
                user_email=user_email, organization_id=organization_id,
                write=False,
            )
            if allowed is not None:
                return allowed
            _log.warning(
                "workspace.stored_path_rejected", session_id=session_id,
                workspace_path=str(row.workspace_path)[:200],
            )

        # ── 2. Derive from agent clone directory ────────────────────────────
        # The orchestrator is a shared agent like any other (2026-10-09). Its
        # runs work in its tenant dir (`executor._resolve_run_workspace`), so
        # its sessions resolve that dir here too. This line returned None for
        # it from June 2026, when the main chat had no agent clone, so every
        # upload into a new main chat answered 404. The chat proxy runs each
        # alias of the default agent as the orchestrator, so a legacy session
        # named "metorite" or "default" resolves the same dir.
        # Fence: tests/unit/test_orchestrator_upload.py.
        agent_name: str = _chat_agent_name(row.agent_name)

        # H-201 part 3: a personal agent gives the viewer's own folder, and a
        # shared agent the viewer's tenant dir. Neither is ever the clone.
        instance = _agent_instance_for(agent_name, user_email)
        if not instance:
            return _tenant_agent_workspace(agent_name, organization_id)
        if user_email and instance == f"u:{user_email}":
            return _member_agent_workspace(agent_name, user_email)

        # A team agent. H-201 fix round 2 (P0): the derived root passes the
        # same read check as a stored one. ``agent_name`` came from the
        # session row, which a member wrote, and ``_agent_clone_dir`` already
        # refuses a bad name.
        derived = _resolve_agent_workspace(agent_name, user_email)
        if derived is None:
            return None
        return _allowed_workspace(
            str(derived), session_id=session_id, user_email=user_email,
            organization_id=organization_id, write=False,
        )

    except TenantUnbound:
        raise
    except Exception as exc:
        _log.warning("workspace.db_lookup_failed", session_id=session_id, error=str(exc))
    return None


def _agent_instance_for(agent_name: str, user_email: str | None) -> str:
    """The tenant partition a viewer resolves to for *agent_name*.

    Reads the agent's ``sharing`` declaration from its clone's ``config.json``
    (the same file the executor resolves at run time) and keys it by the
    viewing member — so the file manager, the artifact viewer and the email
    attachment flow open the SAME directory the member's runs write to.

    ``''`` for every shared agent, for anonymous/internal callers, and on any
    read/parse failure — i.e. exactly today's behaviour unless the agent
    explicitly declared otherwise. Never raises.
    """
    if not user_email or "@" not in user_email:
        return ""
    try:
        import json

        from acb_skills.manifest import AgentManifest

        code_dir = _agent_clone_dir(agent_name)
        if code_dir is None:
            return ""
        cfg_path = code_dir / "config.json"
        if not cfg_path.is_file():
            return ""
        cfg = json.loads(cfg_path.read_text(encoding="utf-8", errors="replace"))
        return AgentManifest.from_config(cfg, name=agent_name).instance_key(
            user_email,
        )
    except Exception:
        return ""


def _agent_clone_dir(agent_name: str) -> Path | None:
    """The agent's clone-cache checkout, or ``None`` if it has never run.

    Tries the bare agent name first, then the ``agent-`` prefixed variant,
    since older clones may use either convention.  Each name is looked up
    under BOTH the configured ``agents_clone_dir`` and the legacy
    ``/tmp/acb_agents`` default — older clones (created before the clone root
    moved under ``$HOME``) still live in ``/tmp`` until the agent next runs,
    and we must still surface their files.

    H-201 fix round 2 (P0): *agent_name* is data. It comes from a query, a
    request body or a ``chat_session`` row. A name such as ``../../..``
    joined onto ``repos/`` escaped to ``/``. A name that fails the one rule
    (``agent_paths.is_valid_agent_name``) has no clone dir. A candidate
    must also resolve strictly below its ``repos/`` root.
    """
    from acb_common import get_settings
    from acb_skills.agent_paths import is_valid_agent_name

    if not is_valid_agent_name(agent_name):
        _log.warning("workspace.agent_name_rejected", agent=str(agent_name)[:80])
        return None
    settings = get_settings()
    configured = getattr(
        settings, "agents_clone_dir", str(Path.home() / ".acb" / "agents")
    )
    # Search the configured clone root first, then the legacy /tmp default so
    # clones stranded there before the relocation are still found.
    clone_roots: list[Path] = [Path(configured) / "repos"]
    legacy = Path("/tmp/acb_agents") / "repos"
    if legacy not in clone_roots:
        clone_roots.append(legacy)

    names = [agent_name]
    if agent_name.startswith("agent-"):
        names.append(agent_name[len("agent-"):])
    else:
        names.append(f"agent-{agent_name}")

    for clone_root in clone_roots:
        for name in names:
            candidate = clone_root / name
            if candidate.is_dir() and _is_under(
                candidate.resolve(), clone_root.resolve(), strictly=True,
            ):
                return candidate
    return None


def _agent_workspace_dir(
    agent_name: str, user_email: str | None = None,
) -> Path | None:
    """Return the on-disk workspace directory for an agent.

    This MUST mirror ``loader.load_agent`` + the executor's directory
    resolution: a shared agent runs from ``{agents_clone_dir}/repos/{agent}``
    (``clone_as=agent_name``) — whether sourced from a GitHub repo or a local
    ``local_path``.  The registry's ``local_path`` is only a *load-time source
    pointer*: the loader copies it into the clone-cache and runs from there,
    so the agent and all its artefacts (``outputs/``, ``inputs/``,
    ``agent-data/``) live in the cache, NOT at ``local_path``.  Using
    ``local_path`` as the workspace points the file browsers at the
    (artefact-free) monorepo source — which is exactly why generated files
    were invisible in the UI.

    ``user_email`` makes the resolution tenant-aware: a ``personal``/``team``
    agent resolves to that member's state directory
    (:func:`acb_skills.agent_paths.agent_state_dir`) — the directory their
    runs actually write to — created on first resolution so every caller's
    ``is_dir()`` contract holds.  Callers WITHOUT a user (startup sweeps,
    dep-status checks) keep the clone dir, byte-identically, as do all
    shared agents.  Returns ``None`` when no clone exists yet (the agent has
    never run, so it has no artefacts).
    """
    code_dir = _agent_clone_dir(agent_name)
    if code_dir is None:
        return None
    instance = _agent_instance_for(agent_name, user_email)
    if instance:
        from acb_skills.agent_paths import ensure_state_dir

        return ensure_state_dir(code_dir.name, instance)
    return code_dir


def _canonical_workspace_dir(agent_name: str) -> Path:
    """The path the loader WOULD use for *agent_name* — whether or not it
    exists on disk yet.

    Equals ``{agents_clone_dir}/repos/{agent_name}`` (the loader always clones
    with ``clone_as=agent_name``).  Used so a registered-but-never-run agent
    still appears in the artifacts viewer with empty folders, instead of
    vanishing entirely just because it has no clone yet.
    """
    from acb_common import get_settings

    settings = get_settings()
    configured = getattr(
        settings, "agents_clone_dir", str(Path.home() / ".acb" / "agents")
    )
    from acb_skills.agent_paths import require_agent_name

    # H-201 fix round 2: raises InvalidAgentName for a name that is not one
    # safe path segment.
    return Path(configured) / "repos" / require_agent_name(agent_name)


def _resolve_agent_workspace(
    agent_name: str, user_email: str | None = None,
) -> Path | None:
    """Return the workspace directory for a named agent.

    Resolves to the directory the loader actually runs the agent from — the
    clone cache, or the viewing member's tenant state dir for an instanced
    agent (see :func:`_agent_workspace_dir` for both rules, and for why the
    registry ``local_path`` is never used here).
    """
    try:
        return _agent_workspace_dir(agent_name, user_email)
    except Exception as exc:
        _log.warning(
            "workspace.agent_resolve_failed",
            agent=agent_name,
            error=str(exc),
        )
    return None


def _member_agent_workspace(
    agent_name: str, user_email: str | None,
) -> Path | None:
    """The caller's OWN workspace for *agent_name*, or ``None``.

    H-201 part 2 (``projects_ai_chat.md`` §21.14). This is the only root the
    four global artifact routes (``/agent/artifacts``, ``.../file`` GET and
    PUT, ``.../upload``) may use.

    * A ``personal`` agent gives the member a private state directory, keyed
      ``u:<email>``. That directory holds only this member's files, so it is
      the root.
    * A ``shared`` agent runs every tenant in ONE clone, ``repos/<agent>``.
      Its ``inputs/``, ``outputs/`` and ``agent-data/`` can hold the run output
      of another org. So a shared agent has no root here, for every member.
    * A ``team`` agent is keyed ``t:<team>`` by the team name alone, so two
      orgs with one team name share one folder. It has no root here either.
    * An agent with no clone has no readable ``config.json``. Nothing can
      prove that it is instanced, so it has no root. The old fallback to the
      canonical ``repos/<agent>`` path was a shared folder.

    The result must also lie strictly below ``state_root()``, so a link or a
    bad name cannot move it into ``repos/`` or out of the tree. Never raises.
    """
    if not user_email or "@" not in user_email:
        return None
    from acb_skills.agent_paths import (
        agent_state_dir,
        ensure_state_dir,
        is_valid_agent_name,
        state_root,
    )

    if not is_valid_agent_name(agent_name):
        return None
    try:
        code_dir = _agent_clone_dir(agent_name)
        if code_dir is None:
            return None
        if _agent_instance_for(agent_name, user_email) != f"u:{user_email}":
            return None
        instance = f"u:{user_email}"
        root = state_root().resolve()
        # Check BEFORE ensure_state_dir: it makes the folder and writes the
        # marker, so a link at state/<agent> must be refused first.
        planned = agent_state_dir(code_dir.name, instance).resolve()
        if not _is_under(planned, root, strictly=True):
            return None
        ws = ensure_state_dir(code_dir.name, instance)
        if not _is_under(ws.resolve(), root, strictly=True):
            return None
    except Exception as exc:
        _log.warning(
            "workspace.member_workspace_failed", agent=agent_name, error=str(exc)[:200],
        )
        return None
    return ws


def _tenant_agent_workspace(
    agent_name: str, organization_id: str | None,
) -> Path | None:
    """The caller's TENANT dir of a shared agent, or ``None``.

    H-201 part 3 (``projects_ai_chat.md`` §21.15). A shared agent's run works
    in ``state/<agent>/<slug of o:<org>>``, one folder per tenant, and never
    in the clone. This is the same folder, keyed by the caller's
    *organization_id*. The route passes ``user.organization_id``, which the
    server resolves from the authenticated identity, never from the request.

    * No tenant gives no folder.
    * An agent with no clone gives no folder, as it has never run here.
    * The folder must lie strictly below ``state_root()`` with every link
      followed, and the check comes BEFORE ``ensure_state_dir``. So a link
      planted at ``state/<agent>`` makes no folder and no marker in a clone.

    Never raises.
    """
    if not organization_id:
        return None
    from acb_skills.agent_paths import (
        agent_state_dir,
        ensure_state_dir,
        is_valid_agent_name,
        state_root,
        tenant_instance,
    )

    if not is_valid_agent_name(agent_name):
        return None
    try:
        code_dir = _agent_clone_dir(agent_name)
        if code_dir is None:
            return None
        key = tenant_instance(organization_id)
        root = state_root().resolve()
        planned = agent_state_dir(code_dir.name, key).resolve()
        if not _is_under(planned, root, strictly=True):
            return None
        ws = ensure_state_dir(code_dir.name, key)
        if not _is_under(ws.resolve(), root, strictly=True):
            return None
    except Exception as exc:
        _log.warning(
            "workspace.tenant_workspace_failed", agent=agent_name, error=str(exc)[:200],
        )
        return None
    return ws


def _safe_resolve(root: Path, rel: str) -> Path:
    """Resolve a relative path under root, raising 400 on traversal attempts."""
    # Normalise separators and strip leading slashes/dots
    clean = rel.replace("\\", "/").lstrip("/.")
    resolved = (root / clean).resolve()
    # H-201 fix round 1: a path check, not a string prefix. "/srv/app2" starts
    # with "/srv/app", and the old check let it through.
    if not _is_under(resolved, root.resolve()):
        raise HTTPException(status_code=400, detail="Path traversal not allowed")
    return resolved


# ---------------------------------------------------------------------------
# The safe opener (WS-43d, maf_coding_engine.md §7.5 rule B)
# ---------------------------------------------------------------------------
# A sandbox container can write anything in the dir it mounts: a link, or a
# part that turns into a link while the host reads it. So every route that
# reads or writes a workspace file by path opens it with
# ``acb_skills.safe_open``. ``_safe_resolve`` still answers 400 for an escape,
# and the opener then refuses a link at any depth, which reads as absent.


def _odd_name_form(rel: str) -> bool:
    """True for a path form that a case-insensitive file system folds onto
    another name (H-227, the PR #616 verifier).

    NTFS and the default file system of macOS read ``INPUTS/`` as ``inputs/``,
    and Windows drops a dot or a space at the end of a name. So on such a dev
    box, ``INPUTS/<thread slug>/x`` or ``outputs/<thread slug>./x`` reaches the
    folder of a thread while the thread rule reads another name. A head that
    is ``inputs`` or ``outputs`` in any case but lower, and any name that ends
    in a dot or a space, is refused. Production runs on Linux, where such a
    path names another file, and the refusal costs nothing there.
    """
    from acb_skills.agent_paths import THREAD_HEADS

    parts = [p for p in str(rel or "").replace("\\", "/").split("/") if p not in ("", ".")]
    if parts and parts[0] not in THREAD_HEADS and parts[0].lower() in THREAD_HEADS:
        return True
    # A Windows dev box reads ``AGENT-~1`` (an 8.3 short name) and
    # ``skills::$INDEX_ALLOCATION`` (an NTFS stream) as real folders, which no
    # rule here names (WS-43v review). Linux names other files with them.
    if os.name == "nt" and any(":" in p or "~" in p for p in parts):
        return True
    # The skill rule reads ``agent-data/skills/`` in lower case too (WS-43v).
    if parts and parts[0].lower() == "agent-data" and (
        parts[0] != "agent-data" or (
            len(parts) > 1 and parts[1].lower() == "skills" and parts[1] != "skills"
        )
    ):
        return True
    return any(p.endswith((".", " ")) for p in parts)


def _open_rel(root: Path, rel: str) -> str:
    """*rel* as the safe opener takes it, after the containment check.

    A path form that a case-insensitive file system would fold onto a thread
    folder answers as absent (:func:`_odd_name_form`), in every route.

    That check runs BEFORE the containment check (fix round 3 of PR #616).
    Windows resolves a missing ``a /x`` or ``a../x`` outside the root, so the
    containment check answered 400 for a missing file and 404 for a real one.
    """
    from acb_skills import safe_open

    clean = rel.replace("\\", "/").lstrip("/.")
    if _odd_name_form(clean):
        raise HTTPException(status_code=404, detail="File not found")
    _safe_resolve(root, rel)
    try:
        return "/".join(safe_open.split_rel(clean))
    except safe_open.UnsafePath as exc:
        raise HTTPException(status_code=400, detail="Path traversal not allowed") from exc


def _safe_stat(root: Path, rel: str) -> os.stat_result | None:
    """The stat of a regular file reached with no link, or ``None``."""
    from acb_skills import safe_open

    try:
        return safe_open.stat_file(root, rel)
    except (safe_open.UnsafePath, OSError):
        return None


def _safe_chunks(root: Path, rel: str):
    """Yield the bytes of ``root/rel``, opened with the safe opener."""
    from acb_skills import safe_open

    fh = safe_open.open_read(root, rel)
    if fh is None:
        return
    with fh:
        while chunk := fh.read(65536):
            yield chunk


def _safe_write(root: Path, rel: str, data: bytes) -> None:
    """Write ``root/rel`` with the safe opener. A link answers 400."""
    from acb_skills import safe_open

    try:
        safe_open.write_bytes(root, rel, data)
    except safe_open.UnsafePath as exc:
        raise HTTPException(status_code=400, detail="That path is not a plain file.") from exc


def _safe_upload(root: Path, folder: str, name: str, data: bytes) -> str:
    """Write an upload under *folder* with a free name. Returns its rel path.

    The exclusive create picks the name in the same call that writes, so two
    uploads of one name never overwrite each other.
    """
    from acb_skills import safe_open

    stem, ext = Path(name).stem, Path(name).suffix
    candidate, counter = name, 1
    while True:
        rel = f"{folder}/{candidate}"
        try:
            safe_open.write_bytes(root, rel, data, exclusive=True)
            return rel
        except FileExistsError:
            candidate = f"{stem} ({counter}){ext}"
            counter += 1
        except safe_open.UnsafePath as exc:
            raise HTTPException(status_code=400, detail="That folder is not a plain dir.") from exc


def _publish_upload(root: Path, folder: str, name: str, data: bytes) -> str:
    """:func:`_safe_upload` for a caller that can try again (FILES-5a).

    A name of the row ``name``, ``name (1)``, ... that holds the same bytes is the
    same save, so it is kept, as in ``chat_inputs._publish``, but with no last
    name. The file comes through ``safe_open.publish_stream``: a crash leaves no
    partial file.
    """
    from acb_skills import safe_open
    from acb_skills.write_artifact import _holds_same

    stem, ext = Path(name).stem, Path(name).suffix
    counter = 0
    while True:
        rel = f"{folder}/{name if counter == 0 else f'{stem} ({counter}){ext}'}"
        if safe_open.stat_file(root, rel) is None:
            with contextlib.suppress(FileExistsError):  # taken since: compare it
                return safe_open.publish_stream(root, [rel], lambda out: out.write(data))
        if _holds_same(root, rel, data):
            return rel
        counter += 1


# ---------------------------------------------------------------------------
# The thread's own folders (WS-43d and H-227, maf_coding_engine.md §16.3, D12)
# ---------------------------------------------------------------------------
# Every session of a shared agent in one organization opens the same tenant
# dir. A run writes its outputs to its thread's own folder,
# ``outputs/<thread slug>/``, and an upload lands in ``inputs/<thread slug>/``.
# So for a session of a shared agent, the routes list and serve, under
# ``outputs/`` and ``inputs/``, only the folders of THAT session's thread.
# The folder of another thread is hidden and answers 404. The room check stays.
#
# H-227: a LOOSE file, one in ``inputs/`` or ``outputs/`` but in no thread
# folder, comes from before the thread folders: an S8 document or an upload.
# It is listed and served only to a session that the blob history shows
# wrote those exact bytes (:func:`_session_owns_loose`). For any other
# session it is absent.


def _own_thread_slug(
    workspace: Path, session_id: str, organization_id: str | None,
) -> str | None:
    """This session's thread slug in a shared agent's tenant dir, else ``None``.

    ``None`` means the rule does not apply: a personal agent's own dir or an
    app workspace holds no other member's thread.

    ⚠️ The tenant dir is told from its PATH and the caller's own tenant, and
    never from its ``.cc-instance`` marker. A container writes the dir it
    mounts, so a marker it rewrote would switch this rule off.
    """
    if not organization_id:
        return None
    from acb_skills.agent_paths import instance_slug, state_root, tenant_instance

    try:
        ws = workspace.resolve()
        root = state_root().resolve()
    except (OSError, RuntimeError):
        return None
    if ws.parent.parent != root or ws.name != instance_slug(tenant_instance(organization_id)):
        return None
    return instance_slug(str(session_id or ""))


def _is_other_thread_path(rel: str, own_slug: str | None) -> bool:
    """True when *rel* lies in the output or upload folder of a thread that is
    not *own_slug*.

    ``None`` (no tenant dir) never matches, except the kept folder of deleted
    chats (AM-10): no session of any dir reaches a kept file. The rule is
    ``agent_paths.is_other_thread_rel``, the one rule of every writer.
    """
    from acb_skills.agent_paths import is_kept_rel, is_other_thread_rel

    if own_slug is None:
        return is_kept_rel(rel)
    return is_other_thread_rel(rel, own_slug)


def _is_loose_path(rel: str, own_slug: str | None) -> bool:
    """True when *rel* is a loose file of a shared agent's tenant dir (H-227).

    ``None`` (no tenant dir) never matches: a personal agent's own dir holds
    only its member's files, so its flat ``inputs/`` and ``outputs/`` stay.
    """
    if own_slug is None:
        return False
    from acb_skills.agent_paths import is_loose_rel

    return is_loose_rel(rel)


def _is_run_output(rel: str, own_slug: str | None) -> bool:
    """True when *rel* is a file that a run of this chat saved (task 6875).

    ``None`` (no tenant dir) never matches. For a personal agent that dir holds
    the reader's own files, and an app workspace has its own rules. An upload in ``inputs/`` is a member's file and not a run's.
    """
    if own_slug is None:
        return False
    return str(rel or "").replace("\\", "/").lstrip("/").split("/")[0].lower() == "outputs"


async def _hides_run_output(session_id: str, user: UserContext) -> bool:
    """True when the chat holds a reply that this member may not read (task 6875).

    A file has no label, so the label of the replies decides for each file that
    a run saved in the chat. False while ``CHAT_REPLY_LABEL_ORGS`` is off.
    Fence: ``tests/unit/test_reply_label_other_readers_r8.py``.
    """
    from gateway.routes.chat import hidden_reply_chats

    return session_id in await hidden_reply_chats([session_id], user)


def _chat_path_parts(rel: str) -> tuple[list[str], str] | None:
    """The parts of ``<inputs|outputs>/<thread slug>/<file>`` and the chat id
    that the slug names, else ``None`` (task 3598).

    The shape is the one rule of ``agent_paths.thread_file_parts``. Here a
    blocked name and a path form that a case-blind disk folds give ``None``
    too."""
    from acb_skills.agent_paths import thread_file_parts

    clean = str(rel or "").replace("\\", "/")
    if _odd_name_form(clean) or _is_blocked_path(clean):
        return None
    return thread_file_parts(clean)


def _chat_thread_file(
    agent_name: str | None, rel: str, user_email: str | None,
    organization_id: str | None,
) -> tuple[Path, str] | None:
    """``(tenant dir, path)`` of a file of a chat that the caller may write
    to, in a shared agent's tenant dir. Else ``None`` (task 3598).

    A shared agent writes the files of a chat to ``outputs/<thread slug>/``
    and ``inputs/<thread slug>/`` of the tenant dir. ``make_document`` gives
    that path. The tenant dir holds the chats of every member of the org, so
    only the chat folder can say whose file it is. The rule:

    * the path is ``<inputs|outputs>/<thread slug>/<file>``. A loose file, a
      path with ``..`` or an absolute path, a blocked name and a path form that
      a case-blind disk folds give ``None``;
    * the slug names one chat. ``resolve_room_access`` must give the caller
      ``can_send`` in it (an owner or a member). A viewer, a reader of an org
      chat, a member who left and a chat with no row give ``None``. A failed
      lookup answers 503;
    * the tenant dir comes from *organization_id*, the caller's tenant from
      the server-side identity, never from the request (R5);
    * the file opens with no link at any depth (``acb_skills.safe_open``).

    *agent_name* is the agent that the ref names, as in
    ``artifact:<agent>:<path>``. No name, or a ``personal`` or ``team``
    agent, gives ``None``. The one caller is ``send._resolve_artifact`` for an
    ``artifact:`` ref (``metorite_files._artifact``), because only that ref
    pins a digest. The call is sync and reads the database, so an async
    caller runs it in a thread.
    """
    from acb_skills import safe_open
    from acb_skills.agent_paths import is_valid_agent_name
    from gateway.rooms import resolve_room_access

    email = str(user_email or "").strip()
    named = str(agent_name or "").strip()
    if "@" not in email or not organization_id or not named:
        return None
    found = _chat_path_parts(rel)
    if found is None:
        return None
    parts, session_id = found
    own = parts[1]
    agent = _chat_agent_name(named)
    if not is_valid_agent_name(agent) or _agent_instance_for(agent, email):
        return None
    room = resolve_room_access(session_id, email, organization_id=organization_id)
    if room.resolve_failed:
        raise HTTPException(status_code=503, detail=room.denied("attach its files"))
    if room.unknown_session or not room.can_send:
        return None
    if parts[0] == "outputs":
        # Task 6875. This call is sync, so it cannot resolve the access of the
        # caller. A person who was not in the run attaches no file of the chat.
        from gateway.routes.chat import chats_with_a_hidden_reply

        if chats_with_a_hidden_reply([session_id], email, None,
                                     organization_id=organization_id):
            return None
    ws = _tenant_agent_workspace(agent, organization_id)
    if ws is None:
        return None
    rel_clean = "/".join(parts)
    try:
        real = _safe_resolve(ws, rel_clean).relative_to(ws.resolve()).as_posix()
    except (HTTPException, OSError, ValueError):
        return None
    if (real.split("/")[:2] != parts[:2] or _is_other_thread_path(real, own)
            or _is_loose_path(real, own)):
        return None
    if not safe_open.is_file(ws, rel_clean):
        return None
    return ws, rel_clean


def _skill_top(rel: str, own_slug: str | None) -> str | None:
    """The skill folder of *rel* in a shared agent's tenant dir, else ``None``.

    ``None`` (no tenant dir) never matches: a personal agent's own dir holds
    only its member's skills, and they carry no author marker.
    """
    if own_slug is None:
        return None
    from acb_skills.agent_paths import skill_top_rel

    return skill_top_rel(rel)


def _not_my_skill(workspace: Path, top: str, member: str | None) -> bool:
    """True unless the skill folder *top* is *member*'s own (WS-43v).

    Another member's folder, an unreadable marker, and a folder with no
    marker are all not the member's, so the rule fails closed.
    """
    from acb_skills.agent_paths import SKILL_MINE, skill_owner

    return skill_owner(workspace, top, member) != SKILL_MINE


async def _hide_skill(
    workspace: Path, top: str, user: UserContext, *, faultin: bool = False,
) -> bool:
    """True when a route must answer as if *top* did not exist (WS-43v).

    With *faultin*, a folder with no marker on the disk first gets its marker
    back from the store, so the author still reads a folder that the disk
    cache lost. Only the marker comes back, never a file of the folder.
    """
    from acb_skills.agent_paths import (
        SKILL_AUTHOR_MARKER,
        SKILL_MINE,
        SKILL_UNCLAIMED,
        skill_owner,
    )

    owner = await asyncio.to_thread(skill_owner, workspace, top, user.email)
    if owner == SKILL_UNCLAIMED and faultin and await _faultin_from_store(
        workspace, f"{top}/{SKILL_AUTHOR_MARKER}", organization_id=user.organization_id,
    ):
        owner = await asyncio.to_thread(skill_owner, workspace, top, user.email)
    return owner != SKILL_MINE


async def _restore_skill_marker(workspace: Path, top: str, user: UserContext) -> None:
    """Bring a skill folder's marker back from the store when the disk lost it.

    The write rules call it first. Else a member could write into a folder
    whose marker only the store still holds, take it, and read its files
    through the fault-in (WS-43v review). Only the marker comes back.
    """
    from acb_skills.agent_paths import SKILL_AUTHOR_MARKER, SKILL_UNCLAIMED, skill_owner

    owner = await asyncio.to_thread(skill_owner, workspace, top, user.email)
    if owner == SKILL_UNCLAIMED:
        await _faultin_from_store(
            workspace, f"{top}/{SKILL_AUTHOR_MARKER}", organization_id=user.organization_id,
        )


def _hidden_skills(
    workspace: Path, paths: list[str], own_slug: str | None, member: str | None,
) -> set[str]:
    """The skill folders among *paths* that are not *member*'s own. One read per folder."""
    tops = {t for p in paths if (t := _skill_top(p, own_slug)) is not None}
    return {t for t in tops if _not_my_skill(workspace, t, member)}


def _history_time(row: dict) -> Any:
    """When a history row was written. A row with no readable time sorts last."""
    from datetime import UTC, datetime

    try:
        when = datetime.fromisoformat(str(row.get("created_at") or ""))
    except ValueError:
        return datetime.max.replace(tzinfo=UTC)
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def _session_wrote(rows: list[dict], session_id: str, sha256: str) -> bool:
    """THE history rule of a loose file (H-227): this session owns these bytes.

    *rows* are the history rows of ONE path, of every session. Two things
    must hold:

    1. **This session began the path.** Its row is the oldest row there that
       writes bytes. So ownership never moves to a second session: a later
       write of another session does not make that session the owner (PR
       #616 review, P1, the ``save_note`` takeover).
    2. **This session wrote these exact bytes.** One of its rows that writes
       names this sha256. So when another session wrote the bytes that lie
       there now, the file has no owner, and it opens for nobody.

    A ``delete`` row proves nothing. An upload (``user``), an edit in the
    file manager (``user``) and a document of the run (``agent``) all count.
    A path that a batch run began has no owner (:func:`_batch_readable`).
    ``read_attachment`` keeps its narrower form of the rule, an upload only
    (H-229).
    """
    if _first_writer(rows) != session_id:
        return False
    return any(
        r.get("session_id") == session_id and r.get("sha256") == sha256
        and r.get("action") != "delete"
        for r in rows
    )


def _first_write(rows: list[dict]) -> dict | None:
    """The oldest row that writes bytes at a path, or ``None``."""
    writes = [r for r in rows if r.get("action") != "delete"]
    return min(writes, key=_history_time) if writes else None


def _last_write(rows: list[dict]) -> dict | None:
    """The newest row that writes bytes at a path, or ``None``."""
    writes = [r for r in rows if r.get("action") != "delete"]
    return max(writes, key=_history_time) if writes else None


def _is_batch_row(row: dict) -> bool:
    """True for a row that a batch run wrote (the H-227 decision, PR #616).

    Two marks, and a request can make neither. The actor is ``batch``, which
    only ``write_artifact`` sets, and only when the executor minted the
    thread of a run with no chat and no parent. The session is that minted
    thread, ``<agent>:<run id>``, so it ends with the row's own run id.

    An OLDER row (fix round 3 of PR #616): before H-227 the executor wrote a
    batch document with the actor ``agent``. Its session is exactly
    ``<agent>:<run id>``, with the row's own agent and run id. No new chat can
    take an id with a colon (``chat.refuse_run_shaped_id``), so no chat can
    forge that form. ``acb_memory.blob_store._RUN_ROW`` is the same rule in
    SQL. A batch row at a path that the chat began goes with the purge. A
    new batch run cannot add such a row. ``write_artifact._take_batch_name``
    skips each name that ``_path_has_history`` finds written. So this touches
    legacy rows only.
    """
    session, run = str(row.get("session_id") or ""), str(row.get("run_id") or "")
    if not run:
        return False
    if row.get("actor") == "batch":
        return session.endswith(f":{run}")
    agent = str(row.get("agent") or "")
    return row.get("actor") == "agent" and bool(agent) and session == f"{agent}:{run}"


def _first_writer(rows: list[dict]) -> str | None:
    """The session that began the path: the session of its oldest row that
    writes bytes. ``None`` when no row writes, or when a batch run began the
    path, because a batch document has no owner."""
    first = _first_write(rows)
    if first is None or _is_batch_row(first):
        return None
    return first.get("session_id")


def _batch_readable(rows: list[dict], sha256: str) -> bool:
    """True when a batch run began the path and wrote these exact bytes.

    The H-227 decision (PR #616): a document of a run with no chat belongs
    to the organization, as it did before H-227. So every member may list,
    open and read the history of such a loose file. Nobody may change,
    delete or promote it, because :func:`_first_writer` names no owner.
    """
    first = _first_write(rows)
    if first is None or not _is_batch_row(first):
        return False
    return any(
        _is_batch_row(r) and r.get("session_id") == first.get("session_id")
        and r.get("sha256") == sha256
        for r in rows
    )


def _may_read_loose(rows: list[dict], session_id: str, sha256: str) -> bool:
    """True when this session may read a loose file with these bytes: it owns
    the file, or a batch run wrote it."""
    if _batch_readable(rows, sha256):
        return True
    return bool(session_id) and _session_wrote(rows, session_id, sha256)


async def _tenant_history(
    workspace: Path, organization_id: str | None, *,
    path: str | None = None, session_id: str | None = None,
    run_rows: bool = False,
) -> list[dict]:
    """Rows of a tenant dir's blob history: of one *path*, one *session_id*,
    or of the runs with no chat (*run_rows*, ``blob_store._RUN_ROW``).

    Call it only when :func:`_own_thread_slug` is not ``None``, so the
    workspace IS the caller's tenant dir. So the store key comes from the
    path and the caller's tenant, never from the ``.cc-instance`` marker.
    It reads the tenant key ``o:<org>`` and this tenant's older rows
    (``instance=''``), from before the tenant dir existed (§21.15). The read
    is in the caller's tenant. A missing store or an error gives ``[]``, so
    the rule fails closed.
    """
    try:
        from acb_memory import file_history
    except ImportError:
        return []
    from acb_skills.agent_paths import tenant_instance

    if not organization_id or not (path or session_id or run_rows):
        return []
    agent = workspace.resolve().parent.name
    rows: list[dict] = []
    for key in (tenant_instance(organization_id), ""):
        rows += await file_history(
            agent, path, 1000, instance=key,
            organization_id=organization_id, session_id=session_id, run_rows=run_rows,
        )
    return rows


async def _session_owns_loose(
    workspace: Path, rel: str, data: bytes, session_id: str,
    organization_id: str | None,
) -> bool:
    """True when the history shows that *session_id* owns *data* at *rel*."""
    import hashlib

    if not session_id:
        return False
    rows = await _tenant_history(workspace, organization_id, path=rel)
    return _session_wrote(rows, session_id, hashlib.sha256(data).hexdigest())


async def _session_may_read_loose(
    workspace: Path, rel: str, data: bytes, session_id: str,
    organization_id: str | None,
) -> bool:
    """True when *session_id* may read *data* at *rel*: it owns the bytes, or a
    batch run wrote them (:func:`_may_read_loose`)."""
    import hashlib

    rows = await _tenant_history(workspace, organization_id, path=rel)
    return _may_read_loose(rows, session_id, hashlib.sha256(data).hexdigest())


class ThreadPurgeFailed(RuntimeError):
    """The files of a chat could not all be removed. The chat must stay."""


async def purge_thread_files(
    session_id: str, organization_id: str | None, *, best_effort: bool = False,
    member: str | None = None, db: Any = None,
) -> None:
    """Delete the files of a chat that its owner deletes (H-227, PR #616 review).

    ⚠️ With the artifact registry on, the delete route KEEPS the files
    (``gateway.chat_keep``, WS-60 AM-10) and does not call this. The doors of a
    new chat still do, and a file of a member's library then survives
    (``chat_keep.rescue``).

    A client chooses the id of a chat session (``POST /chat/sessions`` takes
    ``id`` from the body). So after a delete, any member who knows the id can
    make a new session with it, and the thread rule would hand that session
    the folders and the loose files of the old chat. So the delete route calls
    this BEFORE it deletes the row (fix round 2): a failure raises
    :class:`ThreadPurgeFailed`, the chat stays, and the member can try again.
    After the row is gone the route calls it once more with *best_effort*,
    for a file that a run wrote in between. Every door that makes a NEW chat
    calls it too, before the first row (fix round 3,
    ``chat.prepare_new_session``). So a chat that a member deleted before
    this purge existed hands its files to nobody. It removes, in every tenant
    dir of the caller's organization:

    * ``inputs/<thread slug>/`` and ``outputs/<thread slug>/`` on disk, with
      the safe opener, and their rows in the blob store and its history;
    * each loose file that this chat began (:func:`_first_writer`), on disk
      and in the store, with every row at its path, so its ownership cannot
      move to another session. ⚠️ Also when another session wrote its newest
      bytes (H-242 step 2, the decision of 2026-11-22). Such bytes can still
      hold this chat's text, as a ``save_note`` append of main did. To keep the
      file would hand that text to the next writer, so it goes;
    * every other history row of this chat under ``inputs/`` and ``outputs/``.
      A batch row at a path that the chat began goes too (``blob_store._RUN_ROW``,
      legacy rows only, because ``write_artifact._take_batch_name`` never takes
      a name that has history);
    * the zips of ``package_artifacts`` in the chat's own working dir, also a
      personal or a team one (2026-10-11). A zip is never in the blob store,
      so ``session_paths`` cannot find it. It lies at
      ``agent_paths.thread_package_rel``, and the dir is the session's
      ``workspace_path``, resolved for *member* (:func:`_get_workspace_path`).
      The delete route passes the member who deletes. A new chat has no row
      yet, so it has no such dir.

    *db* is the open tenant session of ``chat.open_new_session`` (H-242 step
    3). The reads and the deletes of the store then run in its transaction,
    beside its lock and its new row, and take no second connection.

    The organization is the caller's, from the authenticated identity. A
    failure is logged as ``workspace.thread_purge_failed``.
    """
    if not session_id or not organization_id:
        return
    try:
        await _purge_thread_files(session_id, organization_id, member=member, db=db)
    except Exception as exc:
        _log.warning(
            "workspace.thread_purge_failed", session_id=session_id[:12],
            error=str(exc)[:200], best_effort=best_effort,
        )
        if not best_effort:
            raise ThreadPurgeFailed(str(exc)[:200]) from exc


def _tenant_dirs(organization_id: str) -> list[Path]:
    """The tenant dir of every shared agent of one organization, links left out."""
    from acb_skills.agent_paths import (
        instance_slug,
        is_valid_agent_name,
        state_root,
        tenant_instance,
    )

    root = state_root()
    if not root.is_dir():
        return []
    name = instance_slug(tenant_instance(organization_id))
    found = []
    for agent_dir in sorted(root.iterdir()):
        ws = agent_dir / name
        if (
            is_valid_agent_name(agent_dir.name) and not agent_dir.is_symlink()
            and not ws.is_symlink() and ws.is_dir()
        ):
            found.append(ws)
    return found


async def _purge_thread_files(
    session_id: str, organization_id: str, *, member: str | None = None,
    db: Any = None,
) -> None:
    """Read first, then change (fix round 2 of PR #616). Every read that can
    fail runs before the first removal, so a failure changes nothing. The
    disk goes before the store, so a retry still finds the rows it needs."""
    from acb_memory import artifacts as registry
    from acb_memory import purge_files
    from acb_skills import safe_open
    from acb_skills.agent_paths import THREAD_HEADS, tenant_instance, thread_slug

    key = tenant_instance(organization_id)
    try:
        slug: str | None = thread_slug(session_id)
    except ValueError:
        slug = None  # an id that names no folder has no thread folders
    # 1. The reads. `session_paths` raises on a database error.
    loose = await _began_loose(session_id, organization_id, key, db=db)
    began = list(loose)
    dirs = {ws.parent.name: ws for ws in await asyncio.to_thread(_tenant_dirs, organization_id)}
    # The chat's own working dir, for its zips (a read, so it comes first).
    chat_dir = await _chat_dir(session_id, member, organization_id, slug)
    if registry.enabled():
        # AM-10: the delete of a chat keeps its files, and does not come here.
        # So this is a new chat that takes an old id. A file that a run wrote
        # after that chat was deleted can lie here, in the library of its
        # owner. It leaves the new chat's reach, and it is not lost.
        from gateway import chat_keep

        await asyncio.to_thread(
            chat_keep.rescue, session_id, organization_id,
            loose=tuple(k for k, shas in loose.items() if shas is not None), db=db,
        )
    # 2. The disk.
    if slug:
        for ws in dirs.values():
            for head in THREAD_HEADS:
                try:
                    await asyncio.to_thread(safe_open.remove_tree, ws, f"{head}/{slug}")
                except safe_open.UnsafePath:
                    _log.warning("workspace.thread_purge_link", path=f"{head}/{slug}")
        await asyncio.to_thread(_purge_packages, chat_dir, session_id, slug)
    for agent, path in began:
        if agent in dirs:
            try:
                await asyncio.to_thread(safe_open.unlink, dirs[agent], path)
            except (safe_open.UnsafePath, IsADirectoryError, OSError):
                _log.warning("workspace.thread_purge_unlink_failed", path=path[:200])
    # 3. The store.
    gone = await purge_files(
        instance=key, organization_id=organization_id,
        prefixes=tuple(f"{head}/{slug}/" for head in THREAD_HEADS) if slug else (),
        paths=tuple(began), session_id=session_id, db=db,
    )
    _log.info(
        "workspace.thread_purged", session_id=session_id[:12],
        dirs=len(dirs), loose=len(began), rows=gone,
    )


async def _began_loose(
    session_id: str, organization_id: str, key: str, *, db: Any = None,
) -> dict[tuple[str, str], frozenset[str] | None]:
    """The loose files that *session_id* began (:func:`_first_writer`).

    ``{(agent, path): shas}``. *shas* are the bytes that this session wrote
    there, when it also wrote the newest ones. It is ``None`` when another
    session wrote the newest bytes (main let any session change a loose file).
    The purge deletes both kinds (H-242 step 2): such bytes can hold this
    chat's text, and a kept file would make that session the owner. The keep of
    AM-10 keeps only the first kind, because the member who deletes may not
    read another session's bytes (:func:`_session_wrote`).

    It reads only, so a failure changes nothing. ``session_paths`` raises on a
    database error, and an empty history raises :class:`ThreadPurgeFailed`.
    """
    from acb_memory import file_history, session_paths
    from acb_skills.agent_paths import is_loose_rel

    began: dict[tuple[str, str], frozenset[str] | None] = {}
    for agent, path in await session_paths(
        session_id, instance=key, organization_id=organization_id, db=db,
    ):
        if not is_loose_rel(path):
            continue
        rows: list[dict] = []
        for instance in (key, ""):
            rows += await file_history(
                agent, path, 1000, instance=instance, organization_id=organization_id,
                db=db,
            )
        if not rows:
            # The chat wrote at this path, so its history cannot be empty: the
            # read failed. Stop before anything goes.
            raise ThreadPurgeFailed(f"no history read for {path[:120]}")
        if _first_writer(rows) != session_id:
            continue
        newest = _last_write(rows)
        mine = newest is not None and newest.get("session_id") == session_id
        began[(agent, path)] = frozenset(
            str(r.get("sha256") or "") for r in rows
            if r.get("session_id") == session_id and r.get("action") != "delete"
        ) if mine else None
    return began


async def _chat_dir(
    session_id: str, member: str | None, organization_id: str, slug: str | None,
) -> Path | None:
    """The chat's own working dir, resolved for *member*, or ``None``."""
    if not (slug and member):
        return None
    return await asyncio.to_thread(_get_workspace_path, session_id, member, organization_id)


def _purge_packages(workspace: Path | None, session_id: str, slug: str) -> int:
    """Remove the zips of ``package_artifacts`` in ``outputs/<slug>/`` of *workspace*.

    Only a ``.zip`` right in the folder goes (``is_thread_package_rel``), and
    the folder too when it is then empty. Links are never followed. Returns
    how many zips went.
    """
    from acb_skills import safe_open

    if workspace is None:
        return 0
    folder = f"outputs/{slug}"
    try:
        entries = safe_open.list_dir(workspace, folder)
    except safe_open.UnsafePath:
        _log.warning("workspace.thread_purge_link", path=folder)
        return 0
    gone = 0
    for name, kind in entries or []:
        rel = f"{folder}/{name}"
        if kind == "file" and is_thread_package_rel(rel, session_id):
            try:
                gone += bool(safe_open.unlink(workspace, rel))
            except (safe_open.UnsafePath, OSError):
                _log.warning("workspace.thread_purge_unlink_failed", path=rel[:200])
    if entries is not None and not safe_open.list_dir(workspace, folder):
        with contextlib.suppress(safe_open.UnsafePath, OSError):
            safe_open.remove_tree(workspace, folder)
    return gone


def _safe_sha256(root: Path, rel: str) -> str | None:
    """The sha256 of the regular file ``root/rel``, read with the safe opener."""
    import hashlib

    from acb_skills import safe_open

    try:
        fh = safe_open.open_read(root, rel)
    except (safe_open.UnsafePath, OSError):
        return None
    if fh is None:
        return None
    digest = hashlib.sha256()
    with fh:
        while chunk := fh.read(65536):
            digest.update(chunk)
    return digest.hexdigest()


async def _session_owns_disk_file(
    workspace: Path, rel: str, session_id: str, organization_id: str | None,
) -> bool:
    """:func:`_session_owns_loose` for the file on disk. An absent file is not owned."""
    if not session_id:
        return False
    sha = await asyncio.to_thread(_safe_sha256, workspace, rel)
    if sha is None:
        return False
    rows = await _tenant_history(workspace, organization_id, path=rel)
    return _session_wrote(rows, session_id, sha)


async def _session_may_read_disk_file(
    workspace: Path, rel: str, session_id: str, organization_id: str | None,
) -> bool:
    """:func:`_session_may_read_loose` for the file on disk. An absent file reads as absent."""
    sha = await asyncio.to_thread(_safe_sha256, workspace, rel)
    if sha is None:
        return False
    rows = await _tenant_history(workspace, organization_id, path=rel)
    return _may_read_loose(rows, session_id, sha)


async def _keep_owned_loose(
    workspace: Path, files: list[FileEntry], session_id: str,
    organization_id: str | None,
) -> list[FileEntry]:
    """*files* without the loose files that this session may not read (H-227).

    One history read per store key finds the paths that this session wrote,
    and one more finds the paths that a batch run wrote. Only those paths
    cost a read of their whole history, which the rule needs to find the
    session that began the path.
    """
    from acb_skills.agent_paths import is_loose_rel

    loose = [f for f in files if is_loose_rel(f.path)]
    if not loose:
        return files
    rows = await _tenant_history(workspace, organization_id, run_rows=True)
    if session_id:
        rows += await _tenant_history(workspace, organization_id, session_id=session_id)
    candidates = {str(r.get("path") or "") for r in rows}
    kept: set[str] = set()
    for f in loose:
        if f.path not in candidates:
            continue  # neither this session nor a batch run wrote it, so no read
        sha = await asyncio.to_thread(_safe_sha256, workspace, f.path)
        if sha is not None and _may_read_loose(
            await _tenant_history(workspace, organization_id, path=f.path), session_id, sha,
        ):
            kept.add(f.path)
    return [f for f in files if not is_loose_rel(f.path) or f.path in kept]


async def _apply_write_rules(
    workspace: Path, rel: str, user: UserContext, session_id: str, *, claim: bool,
) -> None:
    """The write rules of ``agent_paths.refused_write``, and the skill author.

    WS-43d (review P1, fix round 1). The skill author marker is reserved
    (400), and a skill folder that another member made is theirs (403). In a
    shared agent's tenant dir, the first member who writes into a skill folder
    becomes its author, and the marker goes to the blob store too. The marker
    holds an opaque member id (``agent_paths.skill_author_id``), never the
    address (WS-43v). A sandboxed run loads, and runs the scripts of, only its
    own member's skills. A name that no member owns but that is taken answers
    409, and a store that cannot check the name answers 503 (H-245 review).
    """
    from acb_skills.agent_paths import (
        SKILL_AUTHOR_MARKER,
        SkillNameRefused,
        claim_skill,
        refused_write,
    )

    if rel.rsplit("/", 1)[-1] == SKILL_AUTHOR_MARKER:
        raise HTTPException(status_code=400, detail="That file name is reserved.")
    own = _own_thread_slug(workspace, session_id, user.organization_id)
    top = _skill_top(rel, own)
    if top is not None:
        await _restore_skill_marker(workspace.resolve(), top, user)
    reason = await asyncio.to_thread(
        refused_write, workspace.resolve(), rel, member=user.email, thread_id=session_id,
    )
    if reason and "member" in reason:
        raise HTTPException(status_code=403, detail="That skill belongs to another member.")
    if reason:
        raise HTTPException(status_code=404, detail="File not found")
    if not claim or own is None:
        return
    from acb_skills.agent_paths import SkillClaimRefusal, SkillOwnedElsewhere, tenant_instance

    try:
        # ``own`` is set only in this tenant's own dir, told from its path, so
        # the store key is ``o:<org>`` from the session, never the dir's
        # ``.cc-instance`` marker (H-245 review, P3).
        claimed = await asyncio.to_thread(
            claim_skill, workspace.resolve(), rel, user.email,
            organization_id=user.organization_id,
            instance=tenant_instance(user.organization_id),
        )
    except SkillNameRefused as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except SkillOwnedElsewhere as exc:
        # H-245 review, P2: each reason has its own status and text.
        # FOREIGN (403): another member's folder, or their claim won a race.
        # IN_USE (409): no member owns the folder, but the name is taken, so
        # another name works.
        # STORE_UNREAD (503): the store did not answer. A retry can pass.
        status = {
            SkillClaimRefusal.IN_USE: 409,
            SkillClaimRefusal.STORE_UNREAD: 503,
        }.get(exc.reason, 403)
        raise HTTPException(status_code=status, detail=exc.member_text) from None
    except ValueError:
        # No member id: no member, or no usable session secret. A skill folder
        # with no author would go to the next member who writes into it, with
        # this member's files in it, so the write is refused (WS-43v).
        raise HTTPException(
            status_code=403, detail="This server cannot record the author of a skill.",
        ) from None
    if claimed is not None:
        await _mirror_gateway_write(
            workspace, claimed[0], claimed[1], action="create", session_id=session_id,
            organization_id=user.organization_id,
        )


# The three "special" workspace directories.  Agents are encouraged to write
# deliverables to outputs/ (uploads land in inputs/, reference data in
# agent-data/), and these are always created up-front so they show in the UI.
# NOTE: the Files Viewer is NOT limited to these — GitHub Copilot SDK agents
# create/edit files directly in the working-directory root (reports, scripts,
# code), so the viewer surfaces the whole working tree (minus the excludes
# below).  These three are kept only for up-front creation and categorisation.
_VISIBLE_WORKSPACE_DIRS = frozenset({"inputs", "outputs", "agent-data"})

# Directories excluded from traversal (``_EXCLUDED_DIRS``, imported above):
# VCS, dependency, build, and cache noise. Pruned wherever they appear so a
# whole-repo clone doesn't flood the UI with node_modules/.git/etc.

#: The answer for a package of THIS chat that is gone from the disk. A zip
#: is derived and never in the blob store (``package_artifacts``), so a disk
#: wipe ends it, and the member asks for it again. HTTP 410 Gone.
PACKAGE_EXPIRED = (
    "This package expired. Ask the assistant to zip the files again."
)

# A zip is served as application/zip on every box. A Windows registry can
# map .zip to application/x-zip-compressed, and the file card reads the type
# (package_artifacts, 2026-10-11).
mimetypes.add_type("application/zip", ".zip")

# Hard cap on files returned per workspace walk — bounds huge monorepo clones.
_MAX_TREE_FILES = 4000


def _ensure_workspace_dirs(root: Path) -> None:
    """Create inputs/, outputs/, and agent-data/ if they don't exist yet."""
    for d in _VISIBLE_WORKSPACE_DIRS:
        (root / d).mkdir(parents=True, exist_ok=True)


def _walk_tree(root: Path) -> list[FileEntry]:
    """Walk the agent's whole working tree and return a flat list of files.

    Unlike the old behaviour (which only traversed ``inputs/``, ``outputs/``,
    and ``agent-data/``), this surfaces every file the agent created or edited
    — GitHub Copilot SDK agents write reports, scripts, and code directly in
    the working-directory root, so restricting to the three special dirs hid
    all of their output.  ``_EXCLUDED_DIRS`` (VCS/deps/build/cache) and
    :func:`_is_hidden_or_secret_file` (dotfiles, keys, credential caches) keep
    the listing useful and prevent secret leakage.  Capped at
    ``_MAX_TREE_FILES``.
    """
    entries: list[FileEntry] = []
    try:
        _ensure_workspace_dirs(root)

        for dirpath, dirnames, filenames in os.walk(root):
            # Prune VCS / dependency / build / cache directories everywhere.
            dirnames[:] = sorted(
                d for d in dirnames
                if not d.startswith(".") and d not in _EXCLUDED_DIRS
            )
            dp = Path(dirpath)
            rel_dir = dp.relative_to(root)

            for fname in sorted(filenames):
                if _is_hidden_or_secret_file(fname):
                    continue
                fpath = dp / fname
                try:
                    # WS-43d (§7.5 rule B): a link is never listed, so the
                    # tree never shows the size of a host file.
                    if fpath.is_symlink():
                        continue
                    stat = fpath.lstat()
                    # A FIFO, a socket or a device is never a workspace file.
                    if not _stat_mod.S_ISREG(stat.st_mode):
                        continue
                    rel_path = str(rel_dir / fname).replace("\\", "/")
                    mime, _ = mimetypes.guess_type(fname)
                    entries.append(FileEntry(
                        path=rel_path,
                        name=fname,
                        size=stat.st_size,
                        modified_at=__import__("datetime").datetime.fromtimestamp(
                            stat.st_mtime, tz=__import__("datetime").timezone.utc
                        ).isoformat(),
                        mime_type=mime or "application/octet-stream",
                        is_dir=False,
                    ))
                    if len(entries) >= _MAX_TREE_FILES:
                        _log.warning(
                            "workspace.walk_capped",
                            root=str(root), cap=_MAX_TREE_FILES,
                        )
                        return entries
                except OSError:
                    continue
    except Exception as exc:
        _log.warning("workspace.walk_failed", root=str(root), error=str(exc))
    return entries


def _is_visible_workspace_path(rel_path: str) -> bool:
    """Check whether *rel_path* is within one of the visible workspace dirs."""
    clean = rel_path.replace("\\", "/").lstrip("/")
    return any(
        clean == d or clean.startswith(d + "/")
        for d in _VISIBLE_WORKSPACE_DIRS
    )


# ``_is_blocked_path`` (``acb_skills.agent_paths.is_blocked_rel``, imported
# above): the file browser lists the whole working tree, so the raw-file
# endpoints must refuse anything the walkers hide. Otherwise a crafted
# ``?path=.env`` would stream a secret that never appeared in any listing.


async def _room_for(session_id: str, user: UserContext) -> Any:
    """This caller's place in the session's room, in the caller's tenant.

    H-201 fix round 1 (P1). The workspace belongs to the session, so the
    session's room decides who may reach it. This is S15's
    ``resolve_room_access``, with its rules for an unsaved id, an id of
    another tenant and a failed lookup.
    """
    from gateway.rooms import resolve_room_access

    return await asyncio.to_thread(
        resolve_room_access, session_id, user.email or "",
        organization_id=user.organization_id,
    )


async def _refuse_unless_room(
    session_id: str, user: UserContext, *, send: bool,
) -> None:
    """A read needs ``can_read`` and a change needs ``can_send``.

    A read that is refused answers 404, the same as a session with no
    workspace. A change that is refused answers 403, as a chat save does.
    """
    room = await _room_for(session_id, user)
    if send:
        if not room.can_send:
            raise HTTPException(
                status_code=room.refusal_status,
                detail=room.denied("change its files"),
            )
    elif not room.can_read:
        if room.resolve_failed:
            raise HTTPException(status_code=503, detail=room.denied("read its files"))
        raise HTTPException(status_code=404, detail="Workspace not found for session")


def _is_service_caller(user: UserContext) -> bool:
    """The internal-token caller with no member, which holds every right."""
    from acb_auth.roles import UserRole

    return user.role is UserRole.AGENT and user.has_permission("*")


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/workspace/{session_id}", response_model=WorkspaceTree)
async def get_workspace_tree(
    session_id: str,
    _user: UserContext = Depends(get_current_user),
) -> WorkspaceTree:
    """Return the file tree for a session's workspace directory.

    If the session has no explicit workspace_path set, the agent's clone
    directory is used automatically (derived from the session's agent_name).
    """
    # H-201 fix round 1 (P1): a room you cannot read gets the same empty
    # tree as a session with no workspace, as chat gives [].
    if not (await _room_for(session_id, _user)).can_read:
        return WorkspaceTree(session_id=session_id, root="", files=[])
    import asyncio
    loop = asyncio.get_event_loop()
    workspace = await loop.run_in_executor(
        None, _get_workspace_path, session_id, _user.email,
        _user.organization_id,
    )
    if workspace is None or not workspace.exists():
        return WorkspaceTree(session_id=session_id, root="", files=[])

    files = await loop.run_in_executor(None, _walk_tree, workspace)
    # H-245 step 4: a path form that GET refuses in every dir
    # (``_odd_name_form``, such as an ``agent-data/Skills/`` head) is not
    # listed either, so the tree never names a file that GET answers 404 for.
    files = [f for f in files if not _odd_name_form(f.path)]
    # WS-43d (§16.3) and H-227: another thread's output and upload folders
    # are not listed, and a loose file only for the session that wrote it.
    own = _own_thread_slug(workspace, session_id, _user.organization_id)
    files = [f for f in files if not _is_other_thread_path(f.path, own)]
    if own is not None:
        files = await _keep_owned_loose(workspace, files, session_id, _user.organization_id)
        # WS-43v: a skill folder that is not this member's is not listed, not
        # even by name.
        hidden = await asyncio.to_thread(
            _hidden_skills, workspace, [f.path for f in files], own, _user.email,
        )
        files = [f for f in files if _skill_top(f.path, own) not in hidden]
        if await _hides_run_output(session_id, _user):
            files = [f for f in files if not _is_run_output(f.path, own)]
    return WorkspaceTree(session_id=session_id, root=str(workspace), files=files)


@router.get("/workspace/{session_id}/file", response_model=None)
async def get_workspace_file(
    session_id: str,
    path: str = Query(..., description="Relative path within the workspace"),
    format_: Literal["pdf", "table", "slides", "text"] | None = Query(
        None,
        alias="format",
        description=(
            "`pdf` converts a Markdown or HTML file and sends it as a download. "
            "`table` (FV-1) gives a workbook, a CSV or a TSV as JSON sheets. "
            "`slides` (FV-2) gives a deck as JSON slides"
        ),
    ),
    _user: UserContext = Depends(get_current_user),
) -> StreamingResponse | Response:
    """Stream a single file from the session workspace.

    ``?format=pdf`` (WS-27bm S8) converts a Markdown or HTML file through the
    one seam, ``gateway.pdf_render``, AFTER the same workspace, blocked-path
    and containment checks as a raw read. Any other file type is a 415.
    """
    await _refuse_unless_room(session_id, _user, send=False)
    import asyncio
    workspace = await asyncio.get_event_loop().run_in_executor(
        None, _get_workspace_path, session_id, _user.email,
        _user.organization_id,
    )
    if workspace is None or not workspace.exists():
        raise HTTPException(status_code=404, detail="Workspace not found for session")

    if _is_blocked_path(path):
        raise HTTPException(status_code=404, detail="File not found")
    rel = _open_rel(workspace, path)
    # WS-43d (§16.3): another thread's output folder answers as absent, and
    # BEFORE the fault-in, so the store cannot restore it either.
    org = _user.organization_id
    own = _own_thread_slug(workspace, session_id, org)
    if _is_other_thread_path(rel, own):
        raise HTTPException(status_code=404, detail="File not found")
    if _is_run_output(rel, own) and await _hides_run_output(session_id, _user):
        raise HTTPException(status_code=404, detail="File not found")
    # WS-43v: a skill folder that is not this member's answers as absent, and
    # BEFORE the fault-in, so the store cannot restore it either.
    top = _skill_top(rel, own)
    if top is not None and await _hide_skill(workspace, top, _user, faultin=True):
        raise HTTPException(status_code=404, detail="File not found")
    # H-227: a loose file (an S8 document or an upload from before the thread
    # folders) opens only for the session that wrote it. That keeps its old
    # link working for that thread, and for no other session.
    loose = _is_loose_path(rel, own)
    st = await asyncio.to_thread(_safe_stat, workspace, rel)
    if st is None:
        # Fault-in: the store is authoritative, so a file missing from the disk
        # cache may still live in the blob store (e.g. after a volume wipe before
        # the agent has re-run). Restore it on demand, then serve.
        async def _owned(data: bytes) -> bool:
            return await _session_may_read_loose(workspace, rel, data, session_id, org)

        restored = await _faultin_from_store(
            workspace, path, organization_id=org, accept=_owned if loose else None,
        )
        st = await asyncio.to_thread(_safe_stat, workspace, rel) if restored else None
        if st is None:
            # A package of THIS session's own thread folder says why it is
            # gone. The room check and the other-thread check ran first, so
            # any other caller got the plain 404 above.
            if is_thread_package_rel(rel, session_id):
                raise HTTPException(status_code=410, detail=PACKAGE_EXPIRED)
            raise HTTPException(status_code=404, detail="File not found")
    elif loose and not await _session_may_read_disk_file(workspace, rel, session_id, org):
        raise HTTPException(status_code=404, detail="File not found")

    file_size = st.st_size
    name = rel.rsplit("/", 1)[-1]
    if format_ == "pdf":
        # The member is the authenticated caller, never request input.
        return await _file_as_pdf(
            workspace, rel, name, file_size, member=_user.email or "",
        )
    if file_size > _MAX_FILE_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File too large ({file_size} bytes). Maximum is {_MAX_FILE_BYTES} bytes.",
        )

    if format_ in ("table", "slides", "text"):
        return await _file_as_preview(workspace, rel, name, format_)

    mime, _ = mimetypes.guess_type(name)
    media_type = mime or "application/octet-stream"

    return StreamingResponse(
        _safe_chunks(workspace, rel),
        media_type=media_type,
        headers={**file_headers(media_type, name), "Content-Length": str(file_size)},
    )


async def _file_as_preview(workspace: Path, rel: str, name: str, fmt: str) -> Response:
    """A workbook, CSV, TSV (``table``, FV-1) or deck (``slides``, FV-2) of the workspace as JSON.

    The caller ran the workspace, containment, size and loose-file checks of a
    raw read first. The read is the safe opener, and the parse is the capped
    reader (``gateway.table_preview``).
    """
    from acb_skills import safe_open
    from gateway.table_preview import preview_response

    try:
        raw = await asyncio.to_thread(
            safe_open.read_bytes, workspace, rel, limit=_MAX_FILE_BYTES,
        )
    except (safe_open.UnsafePath, OSError) as exc:
        raise HTTPException(status_code=404, detail="File not found") from exc
    if raw is None:
        raise HTTPException(status_code=404, detail="File not found")
    return await preview_response(fmt, raw, Path(name).suffix, chat=True)


async def _file_as_pdf(
    workspace: Path, rel: str, name: str, file_size: int, *, member: str,
) -> Response:
    """A workspace document as a PDF download (WS-27bm S8, spec §14).

    The type check comes before the size check and before any read, so a
    refused type costs nothing. The read runs in a thread, and the layout
    runs in a child process (``pdf_render.render_pdf``).
    """
    from acb_skills import safe_open
    from gateway.db import current_tenant
    from gateway.pdf_render import (
        MAX_SOURCE_BYTES,
        SOURCE_KINDS,
        PdfRenderError,
        attachment_disposition,
        pdf_filename,
        render_pdf,
    )

    kind = SOURCE_KINDS.get(Path(name).suffix.lower())
    if kind is None:
        raise HTTPException(
            status_code=415,
            detail="Only a Markdown or HTML file can be downloaded as a PDF.",
        )
    if file_size > MAX_SOURCE_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File too large for a PDF ({file_size} bytes). Maximum is {MAX_SOURCE_BYTES} bytes.",
        )
    try:
        raw = await asyncio.to_thread(
            safe_open.read_bytes, workspace, rel, limit=MAX_SOURCE_BYTES,
        )
    except (safe_open.UnsafePath, OSError) as exc:
        raise HTTPException(status_code=404, detail="File not found") from exc
    if raw is None:
        raise HTTPException(status_code=404, detail="File not found")
    source = raw.decode("utf-8", errors="replace")
    try:
        # Out of process, with a timeout: a MuPDF crash or hang is a refusal
        # here, never the gateway's death (fix round 1).
        pdf = await render_pdf(kind, source, member=member, org=current_tenant())
    except PdfRenderError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": attachment_disposition(pdf_filename(name))},
    )


@router.patch("/workspace/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def set_workspace_path(
    session_id: str,
    body: WorkspacePatchRequest,
    _user: UserContext = Depends(get_current_user),
) -> None:
    """Record the workspace_path for a session.

    H-201: the UPDATE runs in the caller's tenant. Under FORCE RLS an unbound
    UPDATE matches no row and changes nothing. With no tenant the write
    raises ``TenantUnbound``, and the app handler answers it.

    H-201 fix round 1 (P0): the path must resolve, with symlinks followed,
    inside the workspace of an app that the caller may edit in their tenant
    (:func:`_allowed_workspace`). Anything else gets 422, and no row changes.
    The stored value is the resolved path.
    """
    await _refuse_unless_room(session_id, _user, send=True)
    import asyncio

    from acb_graph import tenant_session
    from gateway.db import TenantUnbound

    organization_id = _user.organization_id
    allowed = await asyncio.to_thread(
        _allowed_workspace, body.workspace_path, session_id=session_id,
        user_email=_user.email, organization_id=organization_id, write=True,
    )
    if allowed is None:
        _log.warning("workspace.patch_path_rejected", session_id=session_id,
                     workspace_path=body.workspace_path[:200])
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="That workspace path is not an app workspace you may edit.",
        )
    try:
        from sqlalchemy import text

        def _write() -> None:
            # tenant_session commits when the block ends.
            with tenant_session(organization_id) as s:
                s.execute(
                    text(
                        "UPDATE chat_session SET workspace_path = :path "
                        "WHERE id = :id"
                    ),
                    {"path": str(allowed), "id": session_id},
                )

        await asyncio.to_thread(_write)
    except TenantUnbound:
        raise
    except Exception as exc:
        _log.warning("workspace.patch_failed", session_id=session_id, error=str(exc))
        raise HTTPException(status_code=500, detail="Failed to update workspace path") from exc


# ---------------------------------------------------------------------------
# Artifact event push (called by write_artifact tool) + SSE stream
# ---------------------------------------------------------------------------

class ArtifactEvent(BaseModel):
    name: str  # "artifact_created" | "artifact_updated"
    path: str
    sha256: str | None = None
    size: int | None = None
    #: The registry row (WS-60 AM-1). None for a write with no row.
    artifact_id: str | None = None


@router.post("/workspace/{session_id}/events", status_code=status.HTTP_204_NO_CONTENT)
async def push_artifact_event(
    session_id: str,
    event: ArtifactEvent,
    _user: UserContext = Depends(get_current_user),
) -> None:
    """Receive an artifact event from the write_artifact tool and fan it out
    to any subscribed SSE consumers for this session."""
    # The write_artifact tool posts here with the internal token and no
    # member. That caller already holds every right, so it skips the room.
    if not _is_service_caller(_user):
        await _refuse_unless_room(session_id, _user, send=True)
    payload = event.model_dump()
    for q in list(_artifact_subscribers.get(session_id, [])):
        try:
            q.put_nowait(payload)
        except asyncio.QueueFull:
            pass
    _log.info(
        "workspace.artifact_event",
        session_id=session_id,
        name=event.name,
        path=event.path,
    )


@router.get("/workspace/{session_id}/events")
async def stream_artifact_events(
    session_id: str,
    _user: UserContext = Depends(get_current_user),
) -> StreamingResponse:
    """SSE stream — yields artifact_created / artifact_updated events pushed
    by the write_artifact tool for this session.

    The Next.js api/agent/chat route (or a dedicated proxy) can subscribe
    here and forward custom events into the existing chat SSE stream.
    """
    await _refuse_unless_room(session_id, _user, send=False)
    q: asyncio.Queue = asyncio.Queue(maxsize=256)
    _artifact_subscribers[session_id].append(q)

    async def _generate():
        try:
            while True:
                try:
                    payload = await asyncio.wait_for(q.get(), timeout=30.0)
                    if await _hides_run_output(session_id, _user):
                        continue  # task 6875: the event names a file of a run
                    yield f"data: {json.dumps({'type': 'custom', 'name': payload['name'], 'data': payload})}\n\n"
                except TimeoutError:
                    # heartbeat keep-alive
                    yield ": keep-alive\n\n"
        finally:
            try:
                _artifact_subscribers[session_id].remove(q)
            except ValueError:
                pass
            if not _artifact_subscribers[session_id]:
                del _artifact_subscribers[session_id]

    return StreamingResponse(
        _generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


# ---------------------------------------------------------------------------
# POST /workspace/{session_id}/upload  — user file upload
# ---------------------------------------------------------------------------

from fastapi import UploadFile

#: The cap of ONE chat file (task 7362). Keep it equal to
#: ``acb_skills.attachment_text.CHAT_MAX_FILE_BYTES`` and to the browser's
#: ``CHAT_UPLOAD_MAX_BYTES``. Fences: ``tests/unit/test_chat_file_cap.py`` and
#: ``chatUpload.test.ts``.
_MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB per file
#: The cap of one file of ``/artifacts/upload``, the draft files of a mail rule.
#: It is a limit of mail and not of a chat.
_MAX_AGENT_UPLOAD_BYTES = 25 * 1024 * 1024
#: The large chat files that the upload route holds in memory at one time, in the
#: process. A file at or under :data:`_GATED_UPLOAD_BYTES` takes no slot. The
#: others wait, and hold only the spool file of the parser. Advisory (R7) for
#: the size of the threshold: ``test_chat_file_cap.py`` holds the bound.
_LARGE_UPLOAD_SLOTS = 2
_GATED_UPLOAD_BYTES = 10 * 1024 * 1024
#: One gate for each event loop, because an ``asyncio.Semaphore`` binds to one.
_UPLOAD_GATES: dict[int, asyncio.Semaphore] = {}


def _upload_gate() -> asyncio.Semaphore:
    loop = id(asyncio.get_running_loop())
    gate = _UPLOAD_GATES.get(loop)
    if gate is None:
        gate = _UPLOAD_GATES[loop] = asyncio.Semaphore(_LARGE_UPLOAD_SLOTS)
    return gate


def _too_large_upload(name: str, cap: int) -> str:
    """The sentence for a file above *cap*. It says the cap in MB."""
    return f"File '{name}' is larger than {cap // (1024 * 1024)} MB. Attach a smaller file."
#: Every kind that ``read_attachment`` reads must be here, ``.htm`` too
#: (2026-10-09). The chat's file picker mirrors this list exactly
#: (``CHAT_UPLOAD_ACCEPT``). Fences:
#: ``workbench/control_plane/src/lib/chatUpload.test.ts`` and
#: ``tests/unit/test_attachment_formats.py``.
_ALLOWED_EXTENSIONS = {
    ".md", ".txt", ".pdf", ".docx", ".pptx", ".xlsx", ".csv", ".tsv",
    ".odt", ".ods", ".odp", ".rtf", ".eml", ".doc", ".xls", ".ppt",
    ".json", ".yaml", ".yml", ".xml", ".html", ".htm", ".css", ".js", ".ts",
    ".py", ".sh", ".ps1", ".toml", ".ini", ".cfg",
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico",
    ".tif", ".tiff", ".bmp", ".msg", ".ics", ".vcf", ".docm", ".xlsm", ".pptm",
    ".mp3", ".wav", ".mp4", ".webm",
    ".zip", ".tar", ".gz", ".bz2", ".7z",
    ".log", ".sql", ".db", ".sqlite",
}


def _refuse_legacy_office(ext: str, data: bytes) -> None:
    """Refuse an older binary Office file at upload, with the sentence that
    says how to fix it. No reader takes it, so the member hears it at once,
    and not after a chat turn. Many an export only has the name, and it is a
    web page or rows of text, so the bytes decide (task 6040). Since the reader
    takes a true old Office file, only a file of another binary kind is refused."""
    from acb_skills.attachment_text import AttachmentRefused, check_legacy_office

    try:
        check_legacy_office(data, ext)
    except AttachmentRefused as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


class UploadRefused(Exception):
    """:func:`store_chat_upload` kept no file.

    ``reason`` is ``thread``, ``kind``, ``too_large``, ``legacy``, ``unsafe`` or
    ``not_stored``. ``detail`` is the sentence for a web upload, and it can hold
    the file name, so no caller logs it.
    """

    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


#: The HTTP status of each ``UploadRefused.reason``. A name outside it is 400.
_UPLOAD_STATUS = {"too_large": 413, "not_stored": 500}


def _upload_folder(workspace: Path, session_id: str, organization_id: str | None) -> str:
    """The folder of an upload in this chat, or :class:`UploadRefused`.

    The tenant dir is told from its PATH and the caller's own tenant, as
    `_own_thread_slug` tells it, never from the `.cc-instance` marker that a
    container could rewrite.
    """
    from acb_skills.agent_paths import tenant_instance, upload_dir_rel

    tenant_key = (
        tenant_instance(organization_id)
        if _own_thread_slug(workspace, session_id, organization_id) is not None else ""
    )
    try:
        return upload_dir_rel(tenant_key, session_id)
    except ValueError as exc:
        raise UploadRefused(
            "thread",
            "This chat cannot take an upload: its id is not a plain thread id.",
        ) from exc


def _upload_name(name: str) -> tuple[str, str]:
    """The last part of *name* and its ending, or :class:`UploadRefused`."""
    safe_name = Path(name or "untitled").name
    ext = Path(safe_name).suffix.lower()
    if ext not in _ALLOWED_EXTENSIONS:
        raise UploadRefused(
            "kind", f"Unsupported file type: {ext}. "
                    f"Allowed: {', '.join(sorted(_ALLOWED_EXTENSIONS))}")
    return safe_name, ext


async def store_chat_upload(
    workspace: Path, session_id: str, name: str, data: bytes, *,
    organization_id: str | None, owner_email: str | None, reuse_same: bool = False,
) -> FileEntry:
    """Keep one file that a member adds to a chat. THE one write of it.

    The upload route and the WhatsApp bot (FILES-5a) both call it, each after its
    own access check. The folder is ``agent_paths.upload_dir_rel``. The workspace,
    the tenant and the owner come from the caller's server-side identity.

    *reuse_same* keeps a file of the same name with the same bytes, so a second
    try of the bot adds none (:func:`_publish_upload`). The route never sets it.
    It raises :class:`UploadRefused`, and never an HTTP error.
    """
    from acb_skills import safe_open
    from acb_skills.attachment_text import AttachmentRefused, check_legacy_office

    folder = _upload_folder(workspace, session_id, organization_id)
    safe_name, ext = _upload_name(name)
    if len(data) > _MAX_UPLOAD_BYTES:
        raise UploadRefused("too_large", _too_large_upload(safe_name, _MAX_UPLOAD_BYTES))
    try:
        check_legacy_office(data, ext)
    except AttachmentRefused as exc:
        raise UploadRefused("legacy", str(exc)) from None

    try:
        if reuse_same:
            rel_path = await asyncio.to_thread(
                _publish_upload, workspace, folder, safe_name, data)
        else:
            # Avoid overwrites: append (1), (2), etc. WS-43d (§7.5 rule B): the
            # name is taken and written in one exclusive create, with no link.
            rel_path = await asyncio.to_thread(
                _safe_upload, workspace, folder, safe_name, data)
    except HTTPException as exc:
        raise UploadRefused("unsafe", str(exc.detail)) from exc
    except safe_open.UnsafePath as exc:
        raise UploadRefused("unsafe", "That folder is not a plain dir.") from exc
    stat = await asyncio.to_thread(_safe_stat, workspace, rel_path)
    if stat is None:
        raise UploadRefused("not_stored", "The upload was not stored.")
    # Write-through: a member's file (inputs/) is durable state too.
    await _mirror_gateway_write(
        workspace, rel_path, data, action="create", session_id=session_id,
        organization_id=organization_id, owner_email=owner_email, via="upload",
    )
    # The folder and no name: a file name can tell what the file holds.
    _log.info("workspace.file_uploaded", session_id=session_id, folder=folder,
              size=stat.st_size)
    return FileEntry(
        path=rel_path,
        name=rel_path.rsplit("/", 1)[-1],
        size=stat.st_size,
        modified_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat(),
        mime_type=mimetypes.guess_type(safe_name)[0] or "application/octet-stream",
        is_dir=False,
    )


@router.post("/workspace/{session_id}/upload")
async def upload_files(
    session_id: str,
    files: list[UploadFile],
    _user: UserContext = Depends(get_current_user),
) -> list[FileEntry]:
    """Upload one or more files into the session's attachment folder.

    The folder is ``acb_skills.agent_paths.upload_dir_rel`` (H-229). A shared
    agent's tenant dir is one folder for every member of the organization, so
    there a file lands in ``inputs/<thread slug>/``, the folder of this
    session's thread. ``read_attachment`` reads it only in a run of that
    thread (D12). Since H-227 the session file routes, the sandbox file store
    and the container also keep to the session's own thread folder. Any other
    workspace keeps ``inputs/``. The browser tells the agent the names and the
    paths in the next message.
    """
    await _refuse_unless_room(session_id, _user, send=True)
    workspace = await asyncio.get_event_loop().run_in_executor(
        None, _get_workspace_path, session_id, _user.email,
        _user.organization_id,
    )
    if workspace is None:
        raise HTTPException(
            status_code=404,
            detail="No workspace found for this session. "
                   "Start a chat with an agent first.",
        )
    _refuse_shared_clone_write(workspace)

    # The session id is the thread id, and the room check above admitted the
    # caller to it. The thread and the ending are refused before any read.
    uploaded: list[FileEntry] = []
    try:
        _upload_folder(workspace, session_id, _user.organization_id)
        for f in files:
            name, _ext = _upload_name(f.filename or "untitled")
            # The parser knows the size, so a large file is refused with no
            # byte of it in memory.
            size = f.size or 0
            if size > _MAX_UPLOAD_BYTES:
                raise UploadRefused("too_large", _too_large_upload(name, _MAX_UPLOAD_BYTES))
            gate = (contextlib.nullcontext() if 0 < size <= _GATED_UPLOAD_BYTES
                    else _upload_gate())
            async with gate:
                uploaded.append(await store_chat_upload(
                    workspace, session_id, name, await f.read(_MAX_UPLOAD_BYTES + 1),
                    organization_id=_user.organization_id, owner_email=_user.email,
                ))
    except UploadRefused as exc:
        raise HTTPException(
            status_code=_UPLOAD_STATUS.get(exc.reason, 400), detail=exc.detail,
        ) from exc
    return uploaded


@router.post("/artifacts/upload")
async def upload_artifact(
    files: list[UploadFile],
    agent: str = Query(...),
    category: str = Query("agent-data"),  # agent-data | inputs | outputs
    _user: UserContext = Depends(get_current_user),
) -> list[FileEntry]:
    """Upload file(s) directly into an AGENT's workspace folder (by agent name,
    not chat session). Used by the email rule editor to add draft attachments —
    files land in the uploader's own state dir for a ``personal`` agent, and
    can then be picked via ``GET /agent/artifacts?agent=…&category=…`` — which
    resolves the SAME directory for the same member. H-201 part 2: a shared
    or team agent, or one with no clone, answers 404
    (:func:`_member_agent_workspace`)."""
    from acb_skills.agent_paths import is_valid_agent_name

    # H-201 fix round 2 (P0): the agent name is a query string, and it is
    # joined onto repos/. A name that is not one safe segment gets 422.
    if not is_valid_agent_name(agent):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Not a valid agent name.",
        )
    cat = category if category in ("agent-data", "inputs", "outputs") else "agent-data"
    # H-201 part 2: only the caller's own instanced folder. A shared agent's
    # clone, a team folder and the canonical fallback are never a target.
    workspace = _member_agent_workspace(agent, _user.email)
    if workspace is None:
        raise HTTPException(
            status_code=404, detail=f"Agent workspace not found: {agent}",
        )
    upload_dir = workspace / cat
    try:
        upload_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise HTTPException(
            status_code=500, detail=f"Cannot create {cat} directory: {exc}",
        ) from exc

    uploaded: list[FileEntry] = []
    for f in files:
        safe_name = Path(f.filename or "untitled").name
        ext = Path(safe_name).suffix.lower()
        if ext not in _ALLOWED_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file type: {ext}. "
                       f"Allowed: {', '.join(sorted(_ALLOWED_EXTENSIONS))}",
            )
        content = await f.read(_MAX_AGENT_UPLOAD_BYTES + 1)
        if len(content) > _MAX_AGENT_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=_too_large_upload(safe_name, _MAX_AGENT_UPLOAD_BYTES),
            )
        _refuse_legacy_office(ext, content)
        # WS-43d (§7.5 rule B): one exclusive create, with no link followed.
        rel_path = await asyncio.to_thread(_safe_upload, workspace, cat, safe_name, content)
        stat = await asyncio.to_thread(_safe_stat, workspace, rel_path)
        if stat is None:
            raise HTTPException(status_code=500, detail="The upload was not stored.")
        mime, _ = mimetypes.guess_type(safe_name)
        # Write-through to the authoritative blob store.
        await _mirror_gateway_write(
            workspace, rel_path, content, action="create", session_id=None,
            organization_id=_user.organization_id,
            owner_email=_user.email, via="upload",
        )
        uploaded.append(FileEntry(
            path=rel_path, name=rel_path.rsplit("/", 1)[-1], size=stat.st_size,
            modified_at=__import__("datetime").datetime.fromtimestamp(
                stat.st_mtime, tz=__import__("datetime").timezone.utc
            ).isoformat(),
            mime_type=mime or "application/octet-stream", is_dir=False,
        ))
        _log.info("workspace.artifact_uploaded", agent=agent,
                  path=rel_path, size=stat.st_size)
    return uploaded


# ---------------------------------------------------------------------------
# DELETE /workspace/{session_id}/file  — remove a file
# ---------------------------------------------------------------------------

class DeleteResponse(BaseModel):
    deleted: bool
    path: str


@router.delete("/workspace/{session_id}/file", response_model=DeleteResponse)
async def delete_workspace_file(
    session_id: str,
    path: str = Query(..., description="Relative path within the workspace"),
    _user: UserContext = Depends(get_current_user),
) -> DeleteResponse:
    """Delete a file from the session workspace."""
    await _refuse_unless_room(session_id, _user, send=True)
    workspace = await asyncio.get_event_loop().run_in_executor(
        None, _get_workspace_path, session_id, _user.email,
        _user.organization_id,
    )
    if workspace is None or not workspace.exists():
        raise HTTPException(
            status_code=404, detail="Workspace not found for session"
        )
    _refuse_shared_clone_write(workspace)

    from acb_skills import safe_open

    rel = _open_rel(workspace, path)
    # WS-43d (§16.3) and H-227: another thread's folders answer as absent,
    # and so does a loose file that this session did not write.
    own = _own_thread_slug(workspace, session_id, _user.organization_id)
    if _is_other_thread_path(rel, own):
        raise HTTPException(status_code=404, detail="File not found")
    # Task 6875: a person changes no file that they may not read.
    if _is_run_output(rel, own) and await _hides_run_output(session_id, _user):
        raise HTTPException(status_code=404, detail="File not found")
    if _is_loose_path(rel, own) and not await _session_owns_disk_file(
        workspace, rel, session_id, _user.organization_id,
    ):
        raise HTTPException(status_code=404, detail="File not found")
    # WS-43v: a skill folder that is not this member's answers as absent.
    top = _skill_top(rel, own)
    if top is not None and await _hide_skill(workspace, top, _user):
        raise HTTPException(status_code=404, detail="File not found")
    # Only allow deletion of files within the visible workspace dirs.
    if not _is_visible_workspace_path(rel):
        raise HTTPException(
            status_code=400,
            detail="Deletion is restricted to inputs/, outputs/, and agent-data/.",
        )
    await _apply_write_rules(workspace, rel, _user, session_id, claim=False)
    try:
        # WS-43d (§7.5 rule B): no part of the path is followed as a link.
        deleted = await asyncio.to_thread(safe_open.unlink, workspace, rel)
    except IsADirectoryError as exc:
        if rel.startswith("agent-data/skills/"):
            # A skill folder answers as a missing file, so a DELETE never tells
            # whether a skill name exists (WS-43v review).
            raise HTTPException(status_code=404, detail="File not found") from exc
        raise HTTPException(status_code=400, detail="Cannot delete directories") from exc
    except safe_open.UnsafePath as exc:
        raise HTTPException(status_code=404, detail="File not found") from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="File not found")
    # Write-through the delete to the authoritative store (records a delete
    # version in history).
    await _mirror_gateway_delete(
        workspace, rel, session_id=session_id,
        organization_id=_user.organization_id,
    )
    _log.info(
        "workspace.file_deleted",
        session_id=session_id,
        path=path,
    )
    return DeleteResponse(deleted=True, path=path)


# ---------------------------------------------------------------------------
# POST /workspace/{session_id}/promote — move an inputs/ file to agent-data/
# ---------------------------------------------------------------------------
# A user upload lands in inputs/. Promoting it to agent-data/ makes it durable,
# behaviour-shaping knowledge (agent-data is an extension of the system prompt).


#: The refusals of a promote in a chat that read a team chat (FILES-3c). Each is
#: one line of 200 characters at most, because ``chat_pin_tools._detail`` drops
#: a longer one and ``promote_chat_file`` then says nothing of the reason.
PROMOTE_TEAM_CHAT = (
    "This chat used a team chat, so its files can't move to Agent Data. "
    "Other people or a later chat can read that folder."
)
PROMOTE_NOT_CHECKED = "This chat could not be checked. Try again in a minute."


async def _refuse_team_chat_promote(session_id: str, organization_id: str | None) -> None:
    """409 when the chat read a team chat, 503 when nobody could say, and 404
    when a delete took the chat.

    ``agent-data/`` is refused to such a chat in every dir
    (``team_chats.md`` §6.1 and §7.15.7 item 13). It asks no flag, because a
    saved file stays when the org leaves ``TEAM_CHATS_ORGS``. A chat that is gone
    can have read a team chat before its delete, so it moves nothing. Fence: ``tests/unit/test_team_chats_guards_r8.py``.
    """
    from gateway import team_chat_mark

    state = await team_chat_mark.chat_state(organization_id, session_id)
    if state == team_chat_mark.USED:
        raise HTTPException(status_code=409, detail=PROMOTE_TEAM_CHAT)
    if state == team_chat_mark.GONE:
        raise HTTPException(status_code=404, detail="source file not found")
    if state != team_chat_mark.CLEAR:
        raise HTTPException(status_code=503, detail=PROMOTE_NOT_CHECKED)


class PromoteRequest(BaseModel):
    path: str
    """inputs/ path to promote, e.g. "inputs/spec.pdf"."""
    dest: str | None = None
    """Optional agent-data/ destination; defaults to agent-data/<basename>."""


@router.post("/workspace/{session_id}/promote")
async def promote_input_to_agent_data(
    session_id: str, body: PromoteRequest,
    _user: UserContext = Depends(get_current_user),
) -> FileEntry:
    """Move an inputs/ file into agent-data/ (permanent, prompt-shaping storage)."""
    await _refuse_unless_room(session_id, _user, send=True)
    workspace = await asyncio.get_event_loop().run_in_executor(
        None, _get_workspace_path, session_id, _user.email,
        _user.organization_id,
    )
    if workspace is None or not workspace.exists():
        raise HTTPException(status_code=404, detail="workspace not found")
    _refuse_shared_clone_write(workspace)

    src_rel = body.path.replace("\\", "/").lstrip("/")
    if not src_rel.startswith("inputs/"):
        raise HTTPException(status_code=400, detail="only inputs/ files can be promoted")
    from acb_skills import safe_open

    # WS-43d (§7.5 rule B): the read, the write and the unlink all go
    # through the safe opener. A link reads as absent.
    src_rel = _open_rel(workspace, src_rel)
    # H-227: another thread's upload, and a loose file that this session did
    # not write, are absent here too. Else a member could move a colleague's
    # upload into the shared agent-data/.
    own = _own_thread_slug(workspace, session_id, _user.organization_id)
    if _is_other_thread_path(src_rel, own):
        raise HTTPException(status_code=404, detail="source file not found")
    try:
        data = await asyncio.to_thread(safe_open.read_bytes, workspace, src_rel)
    except (safe_open.UnsafePath, OSError):
        data = None
    if data is None or (
        _is_loose_path(src_rel, own) and not await _session_owns_loose(
            workspace, src_rel, data, session_id, _user.organization_id,
        )
    ):
        raise HTTPException(status_code=404, detail="source file not found")
    # After the read of the bytes: a chat is marked BEFORE a file of a group is
    # saved in it, so bytes that came from a group always find the mark here.
    await _refuse_team_chat_promote(session_id, _user.organization_id)
    src_name = src_rel.rsplit("/", 1)[-1]

    dest_rel = (body.dest or f"agent-data/{src_name}").replace("\\", "/").lstrip("/")
    if not dest_rel.startswith("agent-data/"):
        raise HTTPException(status_code=400, detail="destination must be under agent-data/")
    dest_rel = _open_rel(workspace, dest_rel)
    await _apply_write_rules(workspace, dest_rel, _user, session_id, claim=True)
    await asyncio.to_thread(_safe_write, workspace, dest_rel, data)
    await asyncio.to_thread(safe_open.unlink, workspace, src_rel)
    dest_name = dest_rel.rsplit("/", 1)[-1]

    mime, _ = mimetypes.guess_type(dest_name)
    mime = mime or "application/octet-stream"
    # Store: record the new agent-data version (promote) + the inputs delete.
    await _mirror_gateway_write(
        workspace, dest_rel, data, action="promote", session_id=session_id,
        organization_id=_user.organization_id,
    )
    await _mirror_gateway_delete(
        workspace, src_rel, session_id=session_id,
        organization_id=_user.organization_id,
    )

    stat = await asyncio.to_thread(_safe_stat, workspace, dest_rel)
    if stat is None:
        raise HTTPException(status_code=500, detail="The promoted file was not stored.")
    _log.info("workspace.promoted", session_id=session_id, src=src_rel, dest=dest_rel)
    return FileEntry(
        path=dest_rel,
        name=dest_name,
        size=stat.st_size,
        modified_at=__import__("datetime").datetime.fromtimestamp(
            stat.st_mtime, tz=__import__("datetime").timezone.utc
        ).isoformat(),
        mime_type=mime,
        is_dir=False,
    )


# ---------------------------------------------------------------------------
# GET /workspace/{session_id}/history — version history of tracked files
# ---------------------------------------------------------------------------


@router.get("/workspace/{session_id}/history")
async def get_workspace_history(
    session_id: str, path: str | None = None, limit: int = 200,
    _user: UserContext = Depends(get_current_user),
) -> dict:
    """Version history for this agent's files (all, or one *path*), newest first.

    Every unique version an agent created/modified over time is a row, so a user
    can track and directly access the full history of any file.
    """
    # H-201 fix round 1 (P1): the same empty answer as no workspace.
    if not (await _room_for(session_id, _user)).can_read:
        return {"history": []}
    workspace = await asyncio.get_event_loop().run_in_executor(
        None, _get_workspace_path, session_id, _user.email,
        _user.organization_id,
    )
    if workspace is None:
        return {"history": []}
    try:
        from acb_memory import file_history
    except ImportError:
        return {"history": []}
    agent, instance = _blob_key_for_workspace(workspace)
    own = _own_thread_slug(workspace, session_id, _user.organization_id)
    if path and (_is_other_thread_path(path, own) or _odd_name_form(path)):
        return {"history": []}
    # WS-43v: no row of a skill folder that is not this member's, not even its
    # name. The rule reads the folder's marker on the disk.
    skill = _skill_top(path, own) if path else None
    if skill is not None and await _hide_skill(workspace, skill, _user):
        return {"history": []}
    rows = await file_history(
        agent, path, limit, instance=instance,
        organization_id=_user.organization_id,
    )
    # WS-43d (§16.3) and H-227: the files of another thread's folders are not
    # listed, not even by name. A row of a loose file shows only when this
    # session wrote that row AND began the path (:func:`_first_writer`), so
    # another session's versions stay hidden, and a later write of this
    # session on a colleague's file shows nothing either.
    rows = [r for r in rows if not _is_other_thread_path(str(r.get("path") or ""), own)]
    hidden = await asyncio.to_thread(
        _hidden_skills, workspace, [str(r.get("path") or "") for r in rows], own,
        _user.email,
    )
    rows = [r for r in rows if _skill_top(str(r.get("path") or ""), own) not in hidden]
    firsts: dict[str, dict | None] = {}
    kept = []
    for r in rows:
        rel = str(r.get("path") or "")
        if _is_loose_path(rel, own):
            if rel not in firsts:
                firsts[rel] = _first_write(await _tenant_history(
                    workspace, _user.organization_id, path=rel,
                ))
            first = firsts[rel]
            if first is None:
                continue
            if _is_batch_row(first):
                # A batch document: every member reads the rows of its run.
                if not (_is_batch_row(r) and r.get("session_id") == first.get("session_id")):
                    continue
            elif not (first.get("session_id") == session_id == r.get("session_id")):
                continue
        kept.append(r)
    if any(_is_run_output(str(r.get("path") or ""), own) for r in kept) and (
            await _hides_run_output(session_id, _user)):
        kept = [r for r in kept if not _is_run_output(str(r.get("path") or ""), own)]
    return {"history": kept}


# ---------------------------------------------------------------------------
# PUT /workspace/{session_id}/file  — edit/write a file in place
# ---------------------------------------------------------------------------

class WriteFileRequest(BaseModel):
    content: str
    """New file content.  Written as UTF-8 text for text/code files;
    base64-decodable payloads are written as binary bytes."""
    encoding: str = "utf-8"
    """'utf-8' (default — text content), 'base64' (binary content)."""


@router.put("/workspace/{session_id}/file")
async def write_workspace_file(
    session_id: str,
    body: WriteFileRequest,
    path: str = Query(..., description="Relative path within the workspace"),
    _user: UserContext = Depends(get_current_user),
) -> FileEntry:
    """Overwrite or create a file in the workspace.  Directories are
    created automatically.  Safe — resolves against workspace root only.

    Accepts text (encoding='utf-8') and binary (encoding='base64') content.
    Returns the updated FileEntry with fresh stat metadata.
    """
    await _refuse_unless_room(session_id, _user, send=True)
    import base64

    loop = asyncio.get_event_loop()
    workspace = await loop.run_in_executor(
        None, _get_workspace_path, session_id, _user.email,
        _user.organization_id,
    )
    if workspace is None or not workspace.exists():
        raise HTTPException(
            status_code=404, detail="Workspace not found for session"
        )
    _refuse_shared_clone_write(workspace)

    rel = _open_rel(workspace, path)
    # Only allow writes within the visible workspace dirs (inputs/, outputs/,
    # agent-data/).  The agent itself can write anywhere, but the frontend
    # user is restricted to the three visible folders.
    if not _is_visible_workspace_path(rel):
        raise HTTPException(
            status_code=400,
            detail="Writes are restricted to inputs/, outputs/, and agent-data/.",
        )
    # WS-43d (§16.3) and H-227: another thread's folders answer as absent.
    # A loose file can change only from the session that wrote it. A new
    # loose path gets the same answer, so the answer tells no one which loose
    # file exists. A new file goes in the thread's own folder.
    own = _own_thread_slug(workspace, session_id, _user.organization_id)
    if _is_other_thread_path(rel, own):
        raise HTTPException(status_code=404, detail="File not found")
    # Task 6875: a person changes no file that they may not read.
    if _is_run_output(rel, own) and await _hides_run_output(session_id, _user):
        raise HTTPException(status_code=404, detail="File not found")
    if _is_loose_path(rel, own) and not await _session_owns_disk_file(
        workspace, rel, session_id, _user.organization_id,
    ):
        raise HTTPException(status_code=404, detail="File not found")
    await _apply_write_rules(workspace, rel, _user, session_id, claim=True)

    _existed = await asyncio.to_thread(_safe_stat, workspace, rel) is not None
    data = (
        base64.b64decode(body.content) if body.encoding == "base64"
        else body.content.encode("utf-8")
    )
    # WS-43d (§7.5 rule B): parent dirs and the file, with no link followed.
    await asyncio.to_thread(_safe_write, workspace, rel, data)

    # Build response
    stat = await asyncio.to_thread(_safe_stat, workspace, rel)
    if stat is None:
        raise HTTPException(status_code=500, detail="The file was not stored.")
    file_name = rel.rsplit("/", 1)[-1]
    mime, _ = mimetypes.guess_type(file_name)
    rel_path = rel

    # Write-through to the authoritative blob store.
    await _mirror_gateway_write(
        workspace, rel_path, data,
        action="modify" if _existed else "create", session_id=session_id,
        organization_id=_user.organization_id,
        owner_email=_user.email, via="app",
    )

    _log.info(
        "workspace.file_written",
        session_id=session_id,
        path=rel_path,
        size=stat.st_size,
    )

    return FileEntry(
        path=rel_path,
        name=file_name,
        size=stat.st_size,
        modified_at=__import__("datetime").datetime.fromtimestamp(
            stat.st_mtime, tz=__import__("datetime").timezone.utc
        ).isoformat(),
        mime_type=mime or "application/octet-stream",
        is_dir=False,
    )


# ---------------------------------------------------------------------------
# Global artifact browser — lists files from ALL agent workspaces
# ---------------------------------------------------------------------------

class ArtifactEntry(BaseModel):
    agent_name: str
    path: str           # relative to workspace root
    name: str
    size: int
    modified_at: str
    mime_type: str
    category: str       # "inputs" | "outputs" | "agent-data"
    is_dir: bool = False


class ArtifactListResponse(BaseModel):
    artifacts: list[ArtifactEntry]


def _discover_agent_workspaces(
    user_email: str | None = None,
) -> dict[str, Path]:
    """Return {agent_name: workspace_path} for the caller's OWN workspaces.

    Collects the names of every live agent from the registries, then resolves
    each through :func:`_member_agent_workspace` for the viewing member. That
    is the member's private state dir of a ``personal`` agent, the directory
    their runs write to.

    H-201 part 2 (``projects_ai_chat.md`` §21.14). A shared agent, a team
    agent and an agent with no clone have NO entry. Their folder is one
    folder for every tenant, so it is never listed, read or written here. No
    caller (``None`` or no ``@``) gets an empty dict.

    Name sources:
    1. Static agent registry (``_AGENT_REGISTRY``) — all entries are live.
    2. Dynamic agent registry (Postgres-backed) — ``status == 'live'`` only.
    3. Agents.json file (legacy fallback) — all listed names.
    """
    names: set[str] = set()

    # ── 1. Static registry (in-code _AGENT_REGISTRY) ──────────────────────
    try:
        from gateway.routes.agent import _AGENT_REGISTRY
        for entry in _AGENT_REGISTRY:
            name = entry.get("name")
            if name:
                names.add(name)
    except Exception:
        pass

    # ── 2. Dynamic registry (Postgres-backed) — live agents only ──────────
    try:
        from gateway.routes.agent import _load_dynamic_agents
        for entry in _load_dynamic_agents():
            name = entry.get("name")
            if name and entry.get("status", "live") == "live":
                names.add(name)
    except Exception:
        pass

    # ── 3. Agents.json file (legacy fallback) ─────────────────────────────
    try:
        import json as _json
        agents_file = Path(__file__).resolve()
        for _ in range(8):
            agents_file = agents_file.parent
            if (agents_file / "pyproject.toml").exists():
                agents_file = agents_file / "agents.json"
                break
        if agents_file.exists() and agents_file.name == "agents.json":
            entries = _json.loads(agents_file.read_text(encoding="utf-8"))
            for entry in entries:
                name = entry.get("name")
                if name:
                    names.add(name)
    except Exception:
        pass

    # ── Resolve each name to the caller's own workspace. H-201 part 2: the
    # old fallback to the canonical repos/<agent> path is gone. That path is
    # the shared clone, one folder for every tenant.
    workspaces: dict[str, Path] = {}
    for name in names:
        ws = _member_agent_workspace(name, user_email)  # never raises
        if ws is not None:
            workspaces[name] = ws

    return workspaces


def _category_for(rel_path: str) -> str:
    """Label an entry by its top-level segment: one of the three special dirs,
    or ``"workspace"`` for everything in the working-directory root/tree."""
    first = rel_path.replace("\\", "/").split("/", 1)[0]
    return first if first in _VISIBLE_WORKSPACE_DIRS else "workspace"


def _walk_agent_artifacts(
    agent_name: str,
    workspace: Path,
    category_filter: str | None = None,
) -> list[ArtifactEntry]:
    """Walk an agent's whole working tree and return ArtifactEntry objects
    (files + directories).

    Surfaces every file the agent created or edited — not just ``inputs/``,
    ``outputs/``, ``agent-data/`` — because GitHub Copilot SDK agents write
    reports, scripts, and code directly into the working-directory root.
    ``_EXCLUDED_DIRS`` and :func:`_is_hidden_or_secret_file` strip VCS/build
    noise and secrets; the listing is capped at ``_MAX_TREE_FILES``.  When
    *category_filter* names a special dir, only that subtree is walked.
    """
    import datetime as _dt

    entries: list[ArtifactEntry] = []
    emitted_dirs: set[str] = set()

    # Always surface the three special folders FIRST so every agent renders in
    # the viewer — even one with no clone on disk yet (never run / wiped).
    # Real mtime when the folder exists, else epoch (synthetic placeholder).
    synth_cats = (
        [category_filter]
        if category_filter and category_filter in _VISIBLE_WORKSPACE_DIRS
        else sorted(_VISIBLE_WORKSPACE_DIRS)
    )
    for cat in synth_cats:
        cat_dir = workspace / cat
        try:
            mtime = cat_dir.stat().st_mtime
        except OSError:
            mtime = 0.0
        entries.append(ArtifactEntry(
            agent_name=agent_name,
            path=cat,
            name=cat,
            size=0,
            modified_at=_dt.datetime.fromtimestamp(
                mtime, tz=_dt.UTC,
            ).isoformat(),
            mime_type="inode/directory",
            category=cat,
            is_dir=True,
        ))
        emitted_dirs.add(cat)

    if category_filter and category_filter in _VISIBLE_WORKSPACE_DIRS:
        start = workspace / category_filter
        if not start.is_dir():
            return entries
    else:
        start = workspace

    if not start.exists():
        return entries  # no clone yet — the synthetic folders above are all we have

    file_count = 0
    for dirpath, dirnames, filenames in os.walk(start):
        dirnames[:] = sorted(
            d for d in dirnames
            if not d.startswith(".") and d not in _EXCLUDED_DIRS
        )
        dp = Path(dirpath)
        try:
            rel_dir = dp.relative_to(workspace)
        except ValueError:
            continue

        # Directory entries (the root itself is skipped — only its children).
        for dname in dirnames:
            dpath = dp / dname
            try:
                dstat = dpath.stat()
            except OSError:
                continue
            rel_dpath = str(rel_dir / dname).replace("\\", "/")
            if rel_dpath in emitted_dirs:
                continue  # already emitted as a synthetic special folder
            emitted_dirs.add(rel_dpath)
            entries.append(ArtifactEntry(
                agent_name=agent_name,
                path=rel_dpath,
                name=dname,
                size=0,
                modified_at=_dt.datetime.fromtimestamp(
                    dstat.st_mtime, tz=_dt.UTC,
                ).isoformat(),
                mime_type="inode/directory",
                category=_category_for(rel_dpath),
                is_dir=True,
            ))

        # File entries.
        for fname in sorted(filenames):
            if _is_hidden_or_secret_file(fname):
                continue
            fpath = dp / fname
            try:
                stat = fpath.stat()
            except OSError:
                continue
            rel_path = str(rel_dir / fname).replace("\\", "/")
            mime, _ = mimetypes.guess_type(fname)
            entries.append(ArtifactEntry(
                agent_name=agent_name,
                path=rel_path,
                name=fname,
                size=stat.st_size,
                modified_at=_dt.datetime.fromtimestamp(
                    stat.st_mtime, tz=_dt.UTC,
                ).isoformat(),
                mime_type=mime or "application/octet-stream",
                category=_category_for(rel_path),
                is_dir=False,
            ))
            file_count += 1
            if file_count >= _MAX_TREE_FILES:
                _log.warning(
                    "workspace.artifacts_walk_capped",
                    agent=agent_name, cap=_MAX_TREE_FILES,
                )
                return entries

    return entries


@router.get("/artifacts", response_model=ArtifactListResponse)
async def get_artifacts(
    agent: str | None = Query(None, description="Filter by agent name"),
    category: str | None = Query(
        None, description="Filter: 'inputs', 'outputs', or 'agent-data'"
    ),
    _user: UserContext = Depends(get_current_user),
) -> ArtifactListResponse:
    """Artifact browser — lists the files of the caller's own workspaces.

    Returns every file of each workspace that
    :func:`_discover_agent_workspaces` gives the caller: the state dir of
    each ``personal`` agent. A shared agent is absent (H-201 part 2).
    Supports optional filtering by agent name and category.
    """
    import asyncio as _asyncio
    loop = _asyncio.get_event_loop()

    # Validate category filter early
    if category and category not in _VISIBLE_WORKSPACE_DIRS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid category. Must be one of: "
                   f"{', '.join(sorted(_VISIBLE_WORKSPACE_DIRS))}.",
        )

    workspaces = await loop.run_in_executor(
        None, _discover_agent_workspaces, _user.email
    )

    # Filter by agent if requested
    if agent:
        ws = workspaces.get(agent)
        if ws is None:
            return ArtifactListResponse(artifacts=[])
        workspaces = {agent: ws}

    all_artifacts: list[ArtifactEntry] = []
    for ag_name, ws_path in sorted(workspaces.items()):
        batch = await loop.run_in_executor(
            None,
            _walk_agent_artifacts,
            ag_name,
            ws_path,
            category,
        )
        all_artifacts.extend(batch)

    return ArtifactListResponse(artifacts=all_artifacts)


@router.get("/artifacts/file", response_model=None)
async def get_artifact_file(
    agent: str = Query(..., description="Agent name"),
    path: str = Query(..., description="Relative path within the workspace"),
    format_: Literal["table", "slides", "text"] | None = Query(
        None,
        alias="format",
        description="`table` (FV-1) gives a sheet as JSON. `slides` (FV-2) gives a deck as JSON",
    ),
    _user: UserContext = Depends(get_current_user),
) -> StreamingResponse | Response:
    """Stream a single file from the caller's own workspace for *agent*.

    A shared agent, or an agent the caller has no workspace for, is 404
    (H-201 part 2, :func:`_member_agent_workspace`).
    """
    import asyncio as _asyncio
    loop = _asyncio.get_event_loop()
    workspaces = await loop.run_in_executor(
        None, _discover_agent_workspaces, _user.email
    )
    workspace = workspaces.get(agent)
    if workspace is None or not workspace.exists():
        raise HTTPException(
            status_code=404, detail=f"Agent workspace not found: {agent}"
        )

    if _is_blocked_path(path):
        raise HTTPException(status_code=404, detail="File not found")
    rel = _open_rel(workspace, path)
    st = await _asyncio.to_thread(_safe_stat, workspace, rel)
    if st is None:
        # Fault-in: the store is authoritative, so a file missing from the disk
        # cache may still live in the blob store (e.g. after a volume wipe before
        # the agent has re-run). Restore it on demand, then serve.
        restored = await _faultin_from_store(
            workspace, path, organization_id=_user.organization_id,
        )
        st = await _asyncio.to_thread(_safe_stat, workspace, rel) if restored else None
        if st is None:
            raise HTTPException(status_code=404, detail="File not found")

    file_size = st.st_size
    if file_size > _MAX_FILE_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File too large ({file_size} bytes). "
                   f"Maximum is {_MAX_FILE_BYTES} bytes.",
        )

    name = rel.rsplit("/", 1)[-1]
    if format_ in ("table", "slides", "text"):
        return await _file_as_preview(workspace, rel, name, format_)
    mime, _ = mimetypes.guess_type(name)
    media_type = mime or "application/octet-stream"

    return StreamingResponse(
        _safe_chunks(workspace, rel),
        media_type=media_type,
        headers={**file_headers(media_type, name), "Content-Length": str(file_size)},
    )


@router.put("/artifacts/file")
async def write_artifact_file(
    agent: str = Query(..., description="Agent name"),
    path: str = Query(..., description="Relative path within the workspace"),
    body: WriteFileRequest = ...,
    _user: UserContext = Depends(get_current_user),
) -> ArtifactEntry:
    """Overwrite a file in the caller's own workspace for *agent*.

    Uses the same discovery as GET /artifacts/file, so a shared agent is 404
    (H-201 part 2).
    Accepts text (encoding='utf-8') and binary (encoding='base64') content.
    Returns the updated ArtifactEntry with fresh stat metadata.
    """
    import asyncio as _asyncio
    import base64
    loop = _asyncio.get_event_loop()

    workspaces = await loop.run_in_executor(
        None, _discover_agent_workspaces, _user.email
    )
    workspace = workspaces.get(agent)
    if workspace is None or not workspace.exists():
        raise HTTPException(
            status_code=404, detail=f"Agent workspace not found: {agent}"
        )

    rel = _open_rel(workspace, path)
    # Restrict writes to visible workspace dirs
    if not _is_visible_workspace_path(rel):
        raise HTTPException(
            status_code=400,
            detail="Writes are restricted to inputs/, outputs/, and agent-data/.",
        )

    _existed = await _asyncio.to_thread(_safe_stat, workspace, rel) is not None
    data = (
        base64.b64decode(body.content) if body.encoding == "base64"
        else body.content.encode("utf-8")
    )
    # WS-43d (§7.5 rule B): parent dirs and the file, with no link followed.
    await _asyncio.to_thread(_safe_write, workspace, rel, data)

    # Build response
    stat = await _asyncio.to_thread(_safe_stat, workspace, rel)
    if stat is None:
        raise HTTPException(status_code=500, detail="The file was not stored.")
    file_name = rel.rsplit("/", 1)[-1]
    mime, _ = mimetypes.guess_type(file_name)
    rel_path = rel

    # Write-through to the authoritative blob store (agent = the explicit target).
    await _mirror_gateway_write(
        workspace, rel_path, data,
        action="modify" if _existed else "create", session_id=None,
        organization_id=_user.organization_id,
        owner_email=_user.email, via="app",
    )

    # Determine category from path
    cat = "agent-data"
    for c in _VISIBLE_WORKSPACE_DIRS:
        if rel_path.startswith(c + "/") or rel_path == c:
            cat = c
            break

    _log.info(
        "workspace.artifact_file_written",
        agent=agent,
        path=rel_path,
        size=stat.st_size,
    )

    return ArtifactEntry(
        agent_name=agent,
        path=rel_path,
        name=file_name,
        size=stat.st_size,
        modified_at=__import__("datetime").datetime.fromtimestamp(
            stat.st_mtime, tz=__import__("datetime").timezone.utc
        ).isoformat(),
        mime_type=mime or "application/octet-stream",
        category=cat,
        is_dir=False,
    )
