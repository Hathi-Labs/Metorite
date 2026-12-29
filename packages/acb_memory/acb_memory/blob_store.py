"""Agent workspace blob store (Part 2) — durable, authoritative file storage.

The three MAF agent folders — ``agent-data/`` (the agent's memory + accumulated
knowledge, an extension of its system prompt), ``inputs/`` (user uploads), and
``outputs/`` (everything the agent generates) — are backed here in Postgres. The
store is the SOURCE OF TRUTH; the on-disk workspace is a rehydratable cache. This
is the same model Mem0 uses (Postgres authoritative, disk disposable), so a wiped
volume or a migrated box restores an agent's files from the store.

Two tables (see infra/postgres/71_agent_blob_store.sql):
  agent_blob         — current content of every live file, keyed (agent, path).
  agent_file_history — append-only log of every UNIQUE version (by sha256) an
                       agent created/modified, so every version is trackable and
                       directly retrievable.

Design notes:
  • Keyed by (agent_name, workspace-relative POSIX path). agent_name is the only
    tenant key, so this is portable to a second tenant deployment's MAF agents unchanged.
  • Only the three visible folders are stored (agent-data/inputs/outputs); other
    workspace files (source, .git, caches) are NOT — they come from the agent
    repo, not from accumulated state.
  • Graceful degradation: if the DB is unavailable, every function is a no-op /
    returns empty, so agents keep working off the local disk cache.
  • The underlying acb_graph session is sync; the public API is async (wrapped in
    asyncio.to_thread), matching mem0_client.
  • Every read and write binds a tenant (WS-27bm S15, ``projects_ai_chat.md``
    §21). ``agent_blob`` and ``agent_file_history`` are FORCE RLS in production,
    so an unbound write was refused and the store held no row. A caller may pass
    ``organization_id``. Otherwise :func:`_caller_tenant` reads the tenant bound
    on the caller's frame, BEFORE the worker-thread hop. With no tenant the sync
    helper raises ``TenantUnbound``, and the public function logs and returns
    its empty answer. Nothing falls back to an unbound session.
"""
from __future__ import annotations

import asyncio
import hashlib
import mimetypes
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from dataclasses import dataclass
from typing import Any

from acb_common import get_logger

_log = get_logger("acb_memory.blob_store")

# The three visible workspace folders that are backed by the store. Mirrors
# acb_skills' _VISIBLE_DIRS / the gateway's _VISIBLE_WORKSPACE_DIRS.
STORE_FOLDERS = ("agent-data", "inputs", "outputs")

# Sentinel sha for delete history rows (so a delete never dedupe-collides with a
# prior content version at the same path).
_DELETE_SHA = "0" * 64


#: The kept folder of deleted chats (WS-60 AM-10, D162.8). It is a copy of
#: ``acb_skills.agent_paths.KEPT_PREFIX``, because this package sits below
#: acb_skills. ``tests/unit/test_am10_kept_chat_files.py`` checks that the two
#: agree. A kept row is the library's and no agent's: it is never written to a
#: working dir, and no chat reads it.
KEPT_PREFIX = "outputs/.kept/"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def folder_of(path: str) -> str | None:
    """Return the visible folder a workspace-relative path belongs to, or None.

    "agent-data/x.md" → "agent-data"; "outputs/a/b.txt" → "outputs";
    "config.json" → None (not a stored folder).
    """
    clean = path.replace("\\", "/").lstrip("/")
    first = clean.split("/", 1)[0]
    return first if first in STORE_FOLDERS else None


def log_fields(path: str, exc: BaseException) -> dict[str, str]:
    """The path and the error of a failed write, for a log line.

    A file under ``inputs/`` is a member's own. Its name can tell what it holds,
    and the text of a database error holds the name too. So such a line gets the
    folder and the class of the error.
    """
    clean = path.replace("\\", "/")
    if clean.split("/", 1)[0] != "inputs":
        return {"path": path, "error": str(exc)[:200]}
    return {"folder": clean.rpartition("/")[0], "error": type(exc).__name__}


def is_stored_path(path: str) -> bool:
    """True when *path* lives under one of the three backed folders."""
    return folder_of(path) is not None


@dataclass
class BlobMeta:
    agent_name: str
    path: str
    folder: str
    sha256: str
    size: int
    mime_type: str
    #: The registry row of this write (WS-60 AM-1), when the flag is on and
    #: the caller passed a provenance. ``None`` otherwise.
    artifact_id: str | None = None


def _caller_tenant(organization_id: str | None) -> str | None:
    """The tenant for one blob call: the explicit one, else the bound one.

    The bound one is the async seam's tenant (``acb_common.db.current_tenant``).
    A gateway request binds it from the authenticated identity, and a run binds
    it at run start. Call this on the event-loop frame, because a ContextVar
    does not cross ``asyncio.to_thread``. It never reads a tenant from request
    input. ``None`` means no tenant, and the sync helper then refuses.
    """
    if organization_id:
        return organization_id
    try:
        from acb_common.db import current_tenant
    except ImportError:
        return None
    bound = current_tenant()
    return str(bound) if bound else None


# ---------------------------------------------------------------------------
# Internal sync core (runs in a thread; each helper opens its own session)
# ---------------------------------------------------------------------------

#: A row outside the kept folder. Bind ``:kept`` to :data:`KEPT_PREFIX`. A kept
#: row keeps the session id of its deleted chat, so no purge and no read of a
#: session's paths may reach it. Without this, a new chat with the same id
#: would delete the kept files (AM-10 item 4).
_NOT_KEPT = "left(path, length(:kept)) <> :kept"

#: Upsert the current content of one file. :func:`_sync_put` and the keep of a
#: deleted chat (:func:`keep_in_session`) run it.
_PUT_BLOB_SQL = (
    "INSERT INTO agent_blob "
    "(agent_name, instance, path, folder, content, sha256, size, "
    " mime_type, updated_at) "
    "VALUES (:a, :i, :p, :f, :c, :sha, :sz, :m, now()) "
    "ON CONFLICT (agent_name, instance, path) DO UPDATE SET "
    "content = EXCLUDED.content, sha256 = EXCLUDED.sha256, "
    "size = EXCLUDED.size, mime_type = EXCLUDED.mime_type, "
    "updated_at = now()"
)
#: Append one version-history row, deduped per instance, so two people who
#: write byte-identical content each keep their own provenance.
_PUT_HISTORY_SQL = (
    "INSERT INTO agent_file_history "
    "(agent_name, instance, path, folder, sha256, size, mime_type, "
    " action, run_id, session_id, actor) "
    "VALUES (:a, :i, :p, :f, :sha, :sz, :m, :act, :rid, :sid, :actor) "
    "ON CONFLICT (agent_name, instance, path, sha256, action) DO NOTHING"
)


def _sync_put(
    agent_name: str,
    path: str,
    data: bytes,
    mime_type: str,
    *,
    action: str,
    run_id: str | None,
    session_id: str | None,
    actor: str,
    instance: str = "",
    organization_id: str | None = None,
    provenance: Any = None,
) -> BlobMeta | None:
    from acb_graph import tenant_session  # noqa: PLC0415
    from sqlalchemy import text  # noqa: PLC0415

    folder = folder_of(path)
    if folder is None:
        return None
    sha = _sha256(data)
    size = len(data)
    with tenant_session(organization_id) as s:
        s.execute(
            text(_PUT_BLOB_SQL),
            {"a": agent_name, "i": instance, "p": path, "f": folder, "c": data,
             "sha": sha, "sz": size, "m": mime_type},
        )
        s.execute(
            text(_PUT_HISTORY_SQL),
            {"a": agent_name, "i": instance, "p": path, "f": folder, "sha": sha,
             "sz": size, "m": mime_type, "act": action, "rid": run_id,
             "sid": session_id, "actor": actor},
        )
        # WS-60 AM-1: the registry row, in the same transaction, in a
        # savepoint. The one writer of `artifacts` is acb_memory.artifacts.
        artifact_id = None
        if provenance is not None:
            from acb_memory import artifacts as _artifacts  # noqa: PLC0415

            artifact_id = _artifacts.register_in_session(
                s, agent_name=agent_name, instance=instance, path=path,
                data=data, sha256=sha, mime_type=mime_type, prov=provenance,
            )
        s.commit()
    return BlobMeta(agent_name, path, folder, sha, size, mime_type, artifact_id)


def _sync_get(
    agent_name: str, path: str, instance: str = "",
    organization_id: str | None = None,
) -> bytes | None:
    from acb_graph import tenant_session  # noqa: PLC0415
    from sqlalchemy import text  # noqa: PLC0415

    with tenant_session(organization_id) as s:
        row = s.execute(
            text(
                "SELECT content FROM agent_blob "
                "WHERE agent_name = :a AND instance = :i AND path = :p"
            ),
            {"a": agent_name, "i": instance, "p": path},
        ).fetchone()
    if row is None:
        return None
    content = row[0]
    return bytes(content) if content is not None else None


def _sync_list(
    agent_name: str, prefix: str | None, instance: str = "",
    organization_id: str | None = None,
) -> list[BlobMeta]:
    from acb_graph import tenant_session  # noqa: PLC0415
    from sqlalchemy import text  # noqa: PLC0415

    sql = (
        "SELECT path, folder, sha256, size, mime_type FROM agent_blob "
        "WHERE agent_name = :a AND instance = :i "
        # AM-10: a kept file of a deleted chat is the library's, and no file of
        # the agent. So the rehydrate never writes one into a working dir.
        f"AND {_NOT_KEPT}"
    )
    params: dict = {"a": agent_name, "i": instance, "kept": KEPT_PREFIX}
    if prefix:
        sql += " AND path LIKE :pfx"
        params["pfx"] = prefix.rstrip("/") + "/%"
    sql += " ORDER BY path"
    with tenant_session(organization_id) as s:
        rows = s.execute(text(sql), params).fetchall()
    return [
        BlobMeta(agent_name, r[0], r[1], r[2], int(r[3]), r[4]) for r in rows
    ]


def has_rows_under(
    agent_name: str, prefix: str, *, instances: Any,
    organization_id: str | None = None,
) -> bool:
    """True when the store holds a live row under ``<prefix>/`` in one of *instances*.

    SYNC, for a caller that already runs in a worker thread:
    ``acb_skills.agent_paths.claim_skill`` asks it before it takes a skill
    folder name (HANDOFF H-245 step 2). Unlike the public async functions,
    it RAISES on every error, no tenant and no database too, so that caller
    can fail closed. The tenant is *organization_id*, else the bound one
    (:func:`_caller_tenant`). ``asyncio.to_thread`` carries the bound tenant
    into the thread.

    The match is exact (``starts_with``), so a ``_`` or a ``%`` in a folder
    name matches only itself.
    """
    from acb_graph import tenant_session
    from sqlalchemy import text

    head = str(prefix or "").strip("/") + "/"
    keys = [str(i) for i in instances]
    if not agent_name or head == "/" or not keys:
        return False
    with tenant_session(_caller_tenant(organization_id)) as s:
        for instance in keys:
            row = s.execute(
                text(
                    "SELECT 1 FROM agent_blob WHERE agent_name = :a "
                    "AND instance = :i AND starts_with(path, :p) LIMIT 1"
                ),
                {"a": agent_name, "i": instance, "p": head},
            ).fetchone()
            if row is not None:
                return True
    return False


def _sync_delete(
    agent_name: str, path: str, *, run_id: str | None, session_id: str | None,
    actor: str, instance: str = "", organization_id: str | None = None,
) -> None:
    from acb_graph import tenant_session  # noqa: PLC0415
    from sqlalchemy import text  # noqa: PLC0415

    folder = folder_of(path)
    if folder is None:
        return
    with tenant_session(organization_id) as s:
        s.execute(
            text(
                "DELETE FROM agent_blob "
                "WHERE agent_name = :a AND instance = :i AND path = :p"
            ),
            {"a": agent_name, "i": instance, "p": path},
        )
        s.execute(
            text(
                "INSERT INTO agent_file_history "
                "(agent_name, instance, path, folder, sha256, size, mime_type, "
                " action, run_id, session_id, actor) "
                "VALUES (:a, :i, :p, :f, :sha, 0, '', 'delete', :rid, :sid, :actor) "
                "ON CONFLICT (agent_name, instance, path, sha256, action) DO NOTHING"
            ),
            {"a": agent_name, "i": instance, "p": path, "f": folder,
             "sha": _DELETE_SHA, "rid": run_id, "sid": session_id, "actor": actor},
        )
        # WS-60 AM-1: the registry row goes to trash. The sweep purges it.
        from acb_memory import artifacts as _artifacts  # noqa: PLC0415

        _artifacts.trash_in_session(s, agent_name=agent_name, instance=instance, path=path)
        s.commit()


@contextmanager
def _bound(db: Any, organization_id: str | None) -> Iterator[Any]:
    """The caller's open tenant session *db*, or a new one for this call.

    H-242 (``projects_ai_chat.md`` §22.9): the gateway's new-chat step holds
    ONE transaction for its lock, its check, the purge and the new row. It
    passes that session here, so the purge reads and deletes in it, and takes
    no second connection of the small sync pool. With no *db*, the call opens
    its own ``tenant_session`` and commits it, as before.
    """
    if db is not None:
        yield db
        return
    from acb_graph import tenant_session  # noqa: PLC0415

    with tenant_session(organization_id) as s:
        yield s


def _sync_history(
    agent_name: str, path: str | None, limit: int, instance: str = "",
    organization_id: str | None = None, session_id: str | None = None,
    run_rows: bool = False, db: Any = None,
) -> list[dict]:
    from sqlalchemy import text  # noqa: PLC0415

    sql = (
        "SELECT path, folder, sha256, size, mime_type, action, run_id, "
        "session_id, actor, created_at FROM agent_file_history "
        "WHERE agent_name = :a AND instance = :i"
    )
    params: dict = {"a": agent_name, "i": instance}
    if path:
        sql += " AND path = :p"
        params["p"] = path
    if session_id:
        sql += " AND session_id = :sid"
        params["sid"] = session_id
    if run_rows:
        sql += f" AND {_RUN_ROW}"
    sql += " ORDER BY created_at DESC LIMIT :lim"
    params["lim"] = max(1, min(limit, 1000))
    with _bound(db, organization_id) as s:
        rows = s.execute(text(sql), params).fetchall()
    return [
        {
            "path": r[0], "folder": r[1], "sha256": r[2], "size": int(r[3]),
            "mime_type": r[4], "action": r[5], "run_id": r[6],
            "session_id": r[7], "actor": r[8], "created_at": str(r[9]),
            # H-227 fix round 3: the gateway tells an older batch row by its
            # session, `<agent>:<run id>` (`_RUN_ROW` below).
            "agent": agent_name,
        }
        for r in rows
    ]


#: A row under ``inputs/`` or ``outputs/``, the folders a chat writes. (The
#: "kept" of this name is the folders that the store keeps. It is NOT the kept
#: folder of AM-10, :data:`KEPT_PREFIX`.)
_IN_KEPT_TREE = "(left(path, 7) = 'inputs/' OR left(path, 8) = 'outputs/')"

#: A row that a run with no chat wrote, which no chat may claim or purge
#: (H-227, PR #616). Two forms. Since H-227 the actor is ``batch``. Before
#: H-227 the executor wrote ``agent`` with the minted thread
#: ``<agent>:<run id>`` as the session (fix round 3). The match is exact, and
#: no new chat can take that id (``gateway.routes.chat``). The gateway's
#: ``workspace._is_batch_row`` is the same rule in Python.
_RUN_ROW = (
    "(actor = 'batch' OR (actor = 'agent' AND coalesce(run_id, '') <> '' "
    "AND session_id = agent_name || ':' || run_id))"
)


#: Every other history row of a deleted chat. A kept row stays (AM-10).
_PURGE_SESSION_SQL = (
    "DELETE FROM agent_file_history WHERE session_id = :sid "
    f"AND NOT {_RUN_ROW} AND instance IN (:i, '') AND {_IN_KEPT_TREE} AND {_NOT_KEPT}"
)


def _sync_session_paths(
    session_id: str, instance: str, organization_id: str | None, db: Any = None,
) -> list[tuple[str, str]]:
    from sqlalchemy import text

    with _bound(db, organization_id) as s:
        rows = s.execute(
            text(
                "SELECT DISTINCT agent_name, path FROM agent_file_history "
                "WHERE session_id = :sid AND instance IN (:i, '') "
                f"AND action <> 'delete' AND NOT {_RUN_ROW} AND {_IN_KEPT_TREE} "
                f"AND {_NOT_KEPT}"
            ),
            {"sid": session_id, "i": instance, "kept": KEPT_PREFIX},
        ).fetchall()
    return [(str(r[0]), str(r[1])) for r in rows]


def _sync_purge(
    instance: str, organization_id: str | None, *,
    prefixes: tuple[str, ...], paths: tuple[tuple[str, str], ...],
    session_id: str | None, db: Any = None,
) -> int:
    from sqlalchemy import text

    from acb_memory import artifacts as _artifacts

    gone = 0
    with _bound(db, organization_id) as s:
        # AM-10 item 5: the registry rows of the same paths go in the same
        # transaction, so no `artifacts` row is left with no bytes.
        gone += _artifacts.purge_in_session(
            s, instance=instance, prefixes=prefixes, paths=paths, kept=KEPT_PREFIX,
        )
        for prefix in prefixes:
            # left() and not LIKE: a slug may hold '_', which LIKE reads as
            # any one character.
            for table in ("agent_blob", "agent_file_history"):
                gone += s.execute(
                    text(
                        f"DELETE FROM {table} WHERE instance IN (:i, '') "
                        f"AND left(path, length(:p)) = :p AND {_NOT_KEPT}"
                    ),
                    {"i": instance, "p": prefix, "kept": KEPT_PREFIX},
                ).rowcount or 0
        for agent, path in paths:
            for table in ("agent_blob", "agent_file_history"):
                gone += s.execute(
                    text(
                        f"DELETE FROM {table} WHERE agent_name = :a "
                        f"AND instance IN (:i, '') AND path = :p AND {_NOT_KEPT}"
                    ),
                    {"a": agent, "i": instance, "p": path, "kept": KEPT_PREFIX},
                ).rowcount or 0
        if session_id:
            gone += s.execute(
                text(_PURGE_SESSION_SQL),
                {"sid": session_id, "i": instance, "kept": KEPT_PREFIX},
            ).rowcount or 0
        if db is None:
            s.commit()  # A caller's session commits with the caller.
    return gone


# ---------------------------------------------------------------------------
# Public async API
# ---------------------------------------------------------------------------


async def put_file(
    agent_name: str,
    path: str,
    data: bytes,
    *,
    mime_type: str = "application/octet-stream",
    action: str = "modify",
    run_id: str | None = None,
    session_id: str | None = None,
    actor: str = "agent",
    instance: str = "",
    organization_id: str | None = None,
    provenance: Any = None,
) -> BlobMeta | None:
    """Write-through: store *data* at (agent, instance, path) + a history version.

    No-op (returns None) for paths outside the three backed folders, or on any DB
    error (graceful — the disk cache still holds the file).

        instance:  Partition key — ``""`` (shared, and every pre-migration row),
                   ``"u:<email>"`` for a personal agent, ``"t:<team>"`` for a
                   team one. Defaults to ``""`` so a caller that doesn't know
                   about instances sees exactly what it saw before migration 136.
        provenance: an ``acb_memory.artifacts.Provenance`` (WS-60 AM-1). With
                   one, and the registry flag on, the write also lands one row
                   in ``artifacts``, and the result carries ``artifact_id``.
    """
    if not agent_name or not is_stored_path(path):
        return None
    try:
        return await asyncio.to_thread(
            _sync_put, agent_name, path, data, mime_type,
            action=action, run_id=run_id, session_id=session_id, actor=actor,
            instance=instance, organization_id=_caller_tenant(organization_id),
            provenance=provenance,
        )
    except Exception as exc:  # noqa: BLE001
        _log.warning("blob_store.put_failed", agent=agent_name, **log_fields(path, exc))
        return None


async def get_file(
    agent_name: str, path: str, *, instance: str = "",
    organization_id: str | None = None,
) -> bytes | None:
    """Fault-in read: return stored bytes for (agent, instance, path), or None."""
    if not agent_name or not is_stored_path(path):
        return None
    try:
        return await asyncio.to_thread(
            _sync_get, agent_name, path, instance,
            _caller_tenant(organization_id),
        )
    except Exception as exc:  # noqa: BLE001
        _log.debug("blob_store.get_failed", agent=agent_name, path=path, error=str(exc)[:120])
        return None


async def list_files(
    agent_name: str, prefix: str | None = None, *, instance: str = "",
    organization_id: str | None = None,
) -> list[BlobMeta]:
    """All stored files for one agent instance (optionally under *prefix*)."""
    if not agent_name:
        return []
    try:
        return await asyncio.to_thread(
            _sync_list, agent_name, prefix, instance,
            _caller_tenant(organization_id),
        )
    except Exception as exc:  # noqa: BLE001
        _log.debug("blob_store.list_failed", agent=agent_name, error=str(exc)[:120])
        return []


async def delete_file(
    agent_name: str,
    path: str,
    *,
    run_id: str | None = None,
    session_id: str | None = None,
    actor: str = "agent",
    instance: str = "",
    organization_id: str | None = None,
) -> None:
    """Write-through delete: drop the current blob + record a delete version."""
    if not agent_name or not is_stored_path(path):
        return
    try:
        await asyncio.to_thread(
            _sync_delete, agent_name, path,
            run_id=run_id, session_id=session_id, actor=actor,
            instance=instance, organization_id=_caller_tenant(organization_id),
        )
    except Exception as exc:  # noqa: BLE001
        _log.warning("blob_store.delete_failed", agent=agent_name, path=path, error=str(exc)[:200])


async def file_history(
    agent_name: str, path: str | None = None, limit: int = 200,
    *, instance: str = "", organization_id: str | None = None,
    session_id: str | None = None, run_rows: bool = False, db: Any = None,
) -> list[dict]:
    """Version history for one agent instance, newest first.

    *session_id* keeps only the rows that one chat session wrote, and
    *run_rows* only the rows of a run with no chat (``_RUN_ROW``). The
    gateway's session routes ask for them, to tell which loose file of a
    shared agent's tenant dir a session wrote, or a batch run wrote (H-227).
    *db* is an open tenant session of the caller (:func:`_bound`, H-242).
    """
    if not agent_name:
        return []
    try:
        return await asyncio.to_thread(
            _sync_history, agent_name, path, limit, instance,
            _caller_tenant(organization_id), session_id, run_rows, db,
        )
    except Exception as exc:  # noqa: BLE001
        _log.debug("blob_store.history_failed", agent=agent_name, error=str(exc)[:120])
        return []


async def session_paths(
    session_id: str, *, instance: str, organization_id: str | None = None,
    db: Any = None,
) -> list[tuple[str, str]]:
    """``(agent, path)`` of each ``inputs/`` or ``outputs/`` path that one chat
    session wrote, under *instance* or the older ``''`` key.

    The gateway reads it when a member deletes a chat (H-227), to find the
    loose files that the chat began. It RAISES on a database error (fix round
    2 of PR #616): an empty answer would let the purge delete the chat's
    first-writer rows while its loose files stay on disk.
    """
    if not session_id:
        return []
    return await asyncio.to_thread(
        _sync_session_paths, session_id, instance, _caller_tenant(organization_id), db,
    )


async def purge_files(
    *, instance: str, organization_id: str | None = None,
    prefixes: tuple[str, ...] = (), paths: tuple[tuple[str, str], ...] = (),
    session_id: str | None = None, db: Any = None,
) -> int:
    """Delete stored files AND their history, for a deleted chat (H-227).

    In one tenant, under *instance* and the older ``''`` key:

    * every row under each of *prefixes* (a thread's own folders), of any agent;
    * every row at each ``(agent, path)`` of *paths* (the loose files the chat
      began);
    * every history row of *session_id* under ``inputs/`` or ``outputs/``,
      except a row of a run with no chat (``_RUN_ROW``), which no chat wrote;
    * the ``artifacts`` rows of the same files (AM-10 item 5).

    A row in the kept folder (:data:`KEPT_PREFIX`) never goes. Unlike
    :func:`delete_file` it keeps no delete row: a chat id can come back
    from a client, and a row that names it would hand the next owner of the
    id its files. Returns the rows deleted. Raises on a database error, so
    the caller can log that the purge did not finish. With *db* (H-242) the
    deletes run in the caller's open transaction, and the caller commits.
    """
    return await asyncio.to_thread(
        _sync_purge, instance, _caller_tenant(organization_id),
        prefixes=tuple(prefixes), paths=tuple(paths), session_id=session_id, db=db,
    )


# ---------------------------------------------------------------------------
# The keep — a chat's files outlive the chat (WS-60 AM-10, D162.8)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DiskFile:
    """One file of a deleted chat on disk, with its way to its bytes (AM-10).

    The store is the source of truth, but the disk can hold what the store does
    not: a sandbox file over the sweep's size, a zip, a file whose mirror
    failed. *read* gives the bytes, or ``None`` when the file is gone by then.
    """

    agent_name: str
    path: str
    sha256: str
    size: int
    read: Callable[[], bytes | None]


@dataclass(frozen=True)
class KeepResult:
    """What one :func:`keep_in_session` moved.

    *safe* holds ``(agent, old path, sha256)`` of each file whose bytes the
    store now holds in the kept folder. After the commit, and only then, the
    caller may remove a disk file that is in it.
    """

    safe: frozenset[tuple[str, str, str]]
    moved: int


@dataclass(frozen=True)
class KeepScope:
    """The files of one chat in the store, for :func:`keep_in_session`.

    Under *instance* and the older ``''`` key: every row under each thread
    folder of *prefixes*, of any agent, and the rows of each loose
    ``(agent, path)`` of *paths*. The same scope as :func:`purge_files`.
    """

    instance: str
    prefixes: tuple[str, ...] = ()
    paths: tuple[tuple[str, str], ...] = ()

    def sql(self) -> tuple[str, dict[str, Any]]:
        """The WHERE of the scope, over ``agent_name``, ``instance`` and ``path``."""
        params: dict[str, Any] = {"i": self.instance}
        any_of = []
        for n, prefix in enumerate(self.prefixes):
            any_of.append(f"left(path, length(:p{n})) = :p{n}")
            params[f"p{n}"] = prefix
        if self.paths:
            any_of.append(
                "(agent_name, path) IN (SELECT l.a, l.p FROM "
                "unnest(CAST(:la AS text[]), CAST(:lp AS text[])) AS l(a, p))"
            )
            params["la"] = [a for a, _p in self.paths]
            params["lp"] = [p for _a, p in self.paths]
        return f"instance IN (:i, '') AND ({' OR '.join(any_of) or 'false'})", params


#: The rows that a list of keys names. ``m`` gives the key, and the new path
#: ``t`` when the statement moves. One statement takes every file, so a chat
#: of a thousand files holds its connection as long as a chat of ten.
_KEYS = (
    "unnest(CAST(:ka AS text[]), CAST(:ki AS text[]), CAST(:kp AS text[]), "
    "CAST(:kt AS text[])) AS m(a, i, p, t)"
)
_AT_KEY = "{x}.agent_name = m.a AND {x}.instance = m.i AND {x}.path = m.p"

_Key = tuple[str, str, str]


def keep_in_session(
    s: Any, scope: KeepScope, *, kept: str, session_id: str,
    to: Callable[[str], str], disk: tuple[DiskFile, ...] = (),
    owner_email: str | None, source_title: str | None = None,
    stays: Callable[[str], bool] = lambda _rel: True,
) -> KeepResult:
    """Move the stored files of a deleted chat into its kept folder (AM-10).

    SYNC, in the caller's open tenant session *s*, as one transaction that the
    CALLER commits. It raises on every error, and then nothing changed. *kept*
    is ``outputs/.kept/<id>/``, and *to* gives the kept path of a path
    (``acb_skills.agent_paths.kept_rel``). The moves are a fixed number of
    statements, whatever the number of files.

    1. Each file of *disk* that the store does not hold with the same bytes is
       stored at its own path first. So the move loses no byte that only the
       disk holds. A delete does the most of it before
       (:func:`store_disk_files`), so here it is about none.
    2. Each file's ``agent_blob``, ``agent_file_history`` and ``artifacts`` rows
       move. The bytes and the hashes do not change. A kept file of the same
       name with other bytes keeps its name, and the new one takes
       ``name (n).ext``. So no move replaces a kept file. Two kinds go, as the
       purge takes them, because no route of the chat opened them: a path that
       *stays* refuses, and an older ``''`` row that the row of the instance
       shadows. To keep one would leave bytes that nobody can read or remove.
    3. Each kept file with no true ``artifacts`` row gets one, owned by
       *owner_email*. Without it no reader could find the file again: a run
       with no verified member stores a file and registers none.
    4. The chat's other history rows go, as in the purge, so no new chat with
       this id claims a file through one. Each ``artifacts`` row of the chat
       gets ``source_title`` and ``source_deleted_at``.

    With no *owner_email* (a new chat takes the id, and no member deletes) it
    moves the files that have an active ``artifacts`` row, and each row keeps
    its owner. The purge that follows does the rest.
    """
    from sqlalchemy import text

    from acb_memory import artifacts as _artifacts

    if not kept.startswith(KEPT_PREFIX) or not kept.endswith("/") or kept == KEPT_PREFIX:
        raise ValueError("a keep needs its own kept folder")
    if owner_email:
        store_disk_files(
            s, unstored(s, scope.instance, disk), instance=scope.instance,
            session_id=session_id,
        )
    files = _kept_files(s, scope, registered=not owner_email)
    names = _kept_names(s, kept)
    moves: dict[_Key, str] = {}
    merges: list[_Key] = []
    drops: list[_Key] = []
    safe: set[tuple[str, str, str]] = set()
    for key, sha in files.items():
        agent, inst, path = key
        target = to(path)
        if not target.startswith(kept):
            raise ValueError("a keep moves into its own kept folder")
        if (not inst and files.get((agent, scope.instance, path))) or not stays(path):
            drops.append(key)
            continue
        target, free = _free_kept_path(names, agent, inst, target, sha)
        moves[key] = target
        if sha:
            safe.add((agent, path, sha))
            if not free:
                merges.append(key)
            names[(agent, inst, target)] = sha
    _move_files(s, moves, merges=merges, drops=drops)
    if owner_email:
        _register(
            s, "left(path, length(:kp)) = :kp", {"kp": kept}, session_id=session_id,
            owner_email=owner_email,
        )
        s.execute(
            text(_PURGE_SESSION_SQL),
            {"sid": session_id, "i": scope.instance, "kept": KEPT_PREFIX},
        )
    _artifacts.close_source_in_session(
        s, session_id=session_id, kept=kept, owner_email=owner_email,
        source_title=source_title,
    )
    return KeepResult(frozenset(safe), len(files))


# The three steps below run BEFORE the move, each in short transactions of the
# caller. So the move has nothing left to read, and no connection of the small
# sync pool waits for the bytes of a large chat. The chat is still there, and
# each write is what the file's own mirror should have done.


def unstored(s: Any, instance: str, disk: tuple[DiskFile, ...]) -> list[DiskFile]:
    """The files of *disk* that the store does not hold with the same bytes.

    The disk wins over the store: a chat reads its file from the disk. A row
    under the older ``''`` key counts only when *instance* holds none, as in
    the rehydrate.
    """
    from sqlalchemy import text

    if not disk:
        return []
    rows = s.execute(
        text(
            "SELECT DISTINCT ON (b.agent_name, b.path) b.agent_name, b.path, b.sha256 "
            "FROM agent_blob b JOIN unnest(CAST(:a AS text[]), CAST(:p AS text[])) AS m(a, p) "
            "ON b.agent_name = m.a AND b.path = m.p "
            "WHERE b.instance IN (:i, '') ORDER BY b.agent_name, b.path, (b.instance = '')"
        ),
        {"i": instance, "a": [f.agent_name for f in disk], "p": [f.path for f in disk]},
    ).fetchall()
    held = {(str(r[0]), str(r[1])): str(r[2]) for r in rows}
    return [f for f in disk if held.get((f.agent_name, f.path)) != f.sha256]


def store_disk_files(
    s: Any, files: list[DiskFile], *, instance: str, session_id: str,
) -> None:
    """Store the bytes of each of *files* at its own path. A file that is gone
    by now is skipped."""
    from sqlalchemy import text

    for found in files:
        data = found.read()
        if data is None:
            continue
        folder = folder_of(found.path)
        if folder is None:
            raise ValueError("a chat's file lies in inputs/ or outputs/")
        params = {
            "a": found.agent_name, "i": instance, "p": found.path, "f": folder,
            "sha": _sha256(data), "sz": len(data),
            "m": mimetypes.guess_type(found.path)[0] or "application/octet-stream",
        }
        s.execute(text(_PUT_BLOB_SQL), {**params, "c": data})
        # An upload lies in inputs/, so its actor is the member, as the upload
        # route says.
        s.execute(text(_PUT_HISTORY_SQL),
                  {**params, "act": "modify", "rid": None, "sid": session_id,
                   "actor": "user" if folder == "inputs" else "agent"})


def register_stored(
    s: Any, scope: KeepScope, *, session_id: str, owner_email: str,
    stays: Callable[[str], bool], most: int,
) -> int:
    """Register at most *most* stored files of *scope* that have no true row.

    Call it until it answers 0. :func:`_register` holds the rule.
    """
    where, params = scope.sql()
    return _register(
        s, where, params, session_id=session_id, owner_email=owner_email,
        only=stays, most=most,
    )


def _kept_files(s: Any, scope: KeepScope, *, registered: bool) -> dict[_Key, str | None]:
    """``{(agent, instance, path): sha256}`` of each file that a keep moves, sorted.

    The sha is ``None`` for a file with no bytes: the history and the trashed
    row of a deleted one. *registered* keeps the files that a member's library
    holds: an active ``artifacts`` row with bytes in the store.
    """
    from sqlalchemy import text

    where, params = scope.sql()
    columns = "SELECT agent_name, instance, path FROM"
    if registered:
        inner, join = f"{columns} artifacts WHERE {where} AND status = 'active'", "JOIN"
    else:
        tables = ("agent_blob", "agent_file_history", "artifacts")
        inner = " UNION ".join(f"{columns} {table} WHERE {where}" for table in tables)
        join = "LEFT JOIN"
    sql = (
        f"SELECT k.agent_name, k.instance, k.path, b.sha256 FROM ({inner}) k "
        f"{join} agent_blob b ON b.agent_name = k.agent_name "
        " AND b.instance = k.instance AND b.path = k.path"
    )
    found = {
        (str(r[0]), str(r[1]), str(r[2])): None if r[3] is None else str(r[3])
        for r in s.execute(text(sql), params).fetchall()
        if not str(r[2]).startswith(KEPT_PREFIX)
    }
    return dict(sorted(found.items()))


def _kept_names(s: Any, kept: str) -> dict[_Key, str]:
    """``{(agent, instance, path): sha256}`` of what the kept folder holds already."""
    from sqlalchemy import text

    rows = s.execute(
        text(
            "SELECT agent_name, instance, path, sha256 FROM agent_blob "
            "WHERE left(path, length(:kp)) = :kp"
        ),
        {"kp": kept},
    ).fetchall()
    return {(str(r[0]), str(r[1]), str(r[2])): str(r[3]) for r in rows}


def _free_kept_path(
    names: dict[_Key, str], agent: str, instance: str, target: str, sha: str | None,
) -> tuple[str, bool]:
    """*target*, or ``name (n).ext`` beside it: a kept name that this file may
    take, and True when no file stands there.

    A name that holds the same bytes serves both. A file with no bytes (its
    history, a trashed row) joins what stands at *target*. So a kept file is
    never replaced by another one.
    """
    from pathlib import PurePosixPath

    if sha is None:
        return target, True
    p = PurePosixPath(target)
    for n in range(10_000):
        name = target if n == 0 else str(p.with_name(f"{p.stem} ({n}){p.suffix}"))
        held = names.get((agent, instance, name))
        if held is None or held == sha:
            return name, held is None
    raise RuntimeError(f"no free kept name near {target[:120]}")


def _keys(moves: dict[_Key, str]) -> dict[str, list[str]]:
    """The four arrays of :data:`_KEYS`."""
    return {
        "ka": [k[0] for k in moves], "ki": [k[1] for k in moves],
        "kp": [k[2] for k in moves], "kt": list(moves.values()),
    }


def _move_files(
    s: Any, moves: dict[_Key, str], *, merges: list[_Key], drops: list[_Key],
) -> None:
    """Move the three kinds of row of each file of *moves* to its new path, and
    delete those of each file of *drops*.

    A file of *merges* meets the same bytes at its new path, so its own bytes
    go, and what would collide there goes too.
    """
    from sqlalchemy import text

    from acb_memory import artifacts as _artifacts

    gone = {k: "" for k in [*merges, *drops]}
    if gone:
        at = _AT_KEY.format(x="b")
        s.execute(text(f"DELETE FROM agent_blob b USING {_KEYS} WHERE {at}"), _keys(gone))
    if drops:
        dropped = _keys(dict.fromkeys(drops, ""))
        at = _AT_KEY.format(x="h")
        s.execute(text(f"DELETE FROM agent_file_history h USING {_KEYS} WHERE {at}"), dropped)
        _artifacts.drop_in_session(s, keys_sql=_KEYS, params=dropped)
    if not moves:
        return
    params = _keys(moves)
    at = _AT_KEY.format(x="b")
    s.execute(text(
        f"UPDATE agent_blob b SET path = m.t, folder = 'outputs' FROM {_KEYS} WHERE {at}"), params)
    at = _AT_KEY.format(x="h")
    s.execute(text(
        f"DELETE FROM agent_file_history h USING {_KEYS} WHERE {at} AND EXISTS ("
        "SELECT 1 FROM agent_file_history t WHERE t.agent_name = m.a AND t.instance = m.i "
        "AND t.path = m.t AND t.sha256 = h.sha256 AND t.action = h.action)"), params)
    s.execute(text(
        f"UPDATE agent_file_history h SET path = m.t, folder = 'outputs' FROM {_KEYS} "
        f"WHERE {at}"), params)
    _artifacts.move_in_session(s, keys_sql=_KEYS, params=params)


def _register(
    s: Any, where: str, params: dict[str, Any], *, session_id: str, owner_email: str,
    only: Callable[[str], bool] = lambda _rel: True, most: int | None = None,
) -> int:
    """Give each stored file of *where* a true ``artifacts`` row (AM-10).

    A file with no row gets one. A row that names other bytes, or that is in
    the trash while its file is back, takes the bytes of the file. It raises
    when a file gets no row, so a delete never hides one. Returns how many it
    did, at most *most*.
    """
    from sqlalchemy import text

    from acb_memory import artifacts as _artifacts

    rows = s.execute(
        text(
            f"SELECT b.agent_name, b.instance, b.path FROM agent_blob b WHERE {where} "
            "AND NOT EXISTS (SELECT 1 FROM artifacts a WHERE a.agent_name = b.agent_name "
            " AND a.instance = b.instance AND a.path = b.path "
            " AND a.sha256 = b.sha256 AND a.status = 'active') "
            "ORDER BY b.path"
        ),
        params,
    ).fetchall()
    todo = [(str(r[0]), str(r[1]), str(r[2])) for r in rows if only(str(r[2]))][:most]
    if not todo:
        return 0
    files = s.execute(
        text(
            "SELECT b.agent_name, b.instance, b.path, b.sha256, b.size, b.mime_type, "
            " substring(b.content from 1 for 65536), "
            " (SELECT h.actor FROM agent_file_history h WHERE h.agent_name = b.agent_name "
            "  AND h.instance = b.instance AND h.path = b.path AND h.action <> 'delete' "
            "  ORDER BY h.created_at LIMIT 1) "
            f"FROM agent_blob b JOIN {_KEYS} ON {_AT_KEY.format(x='b')}"
        ),
        _keys(dict.fromkeys(todo, "")),
    ).fetchall()
    for agent, inst, path, sha, size, mime, head, actor in files:
        by_member = actor == "user"
        got = _artifacts.register_in_session(
            s, agent_name=str(agent), instance=str(inst), path=str(path),
            data=bytes(head or b""), sha256=str(sha), mime_type=str(mime or ""),
            size=int(size or 0),
            prov=_artifacts.Provenance(
                owner_email=owner_email, made_by="member" if by_member else str(agent),
                via="upload" if by_member else "chat", session_id=session_id,
            ),
        )
        if got is None:
            raise RuntimeError("a kept file got no registry row")
    return len(files)


# ---------------------------------------------------------------------------
# Rehydrate — restore an agent's workspace folders from the store on load
# ---------------------------------------------------------------------------


class _SafeDisk:
    """The rehydrate's reads and writes, through the safe opener (WS-43d).

    ``maf_coding_engine.md`` §7.5 rule B. A sandbox container can write a
    link into the dir it mounts, and the next rehydrate would then write the
    blob through it, onto a host file. ``acb_skills.safe_open`` refuses a
    link at any depth.

    ⚠️ A deliberate lazy import of ``acb_skills`` from this lower package, at
    the call site and never at module top: the opener lives in
    ``acb_skills`` (spec §7.5), and the rehydrate is the one writer here.
    Without ``acb_skills`` installed there is no sandbox either, so the
    writes fall back to the plain path calls of before.
    """

    def __init__(self, root: Path) -> None:
        self.root = root
        try:
            from acb_skills import safe_open
        except ImportError:  # no acb_skills means no sandbox on this box
            safe_open = None
        self._safe = safe_open

    def read(self, rel: str) -> bytes | None:
        try:
            if self._safe is not None:
                return self._safe.read_bytes(self.root, rel)
            path = self.root / rel
            return path.read_bytes() if path.is_file() else None
        except (OSError, ValueError):
            return None

    def write(self, rel: str, data: bytes) -> bool:
        try:
            if self._safe is not None:
                self._safe.write_bytes(self.root, rel, data)
            else:
                path = self.root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
        except (OSError, ValueError) as exc:
            _log.warning("blob_store.rehydrate_refused", path=rel, error=str(exc)[:200])
            return False
        return True


async def rehydrate_workspace(
    agent_name: str, workspace_root: str, *, instance: str = "",
    organization_id: str | None = None,
    legacy_instance: str | None = None,
) -> int:
    """Restore agent-data/inputs/outputs from the store into *workspace_root*.

    Called when an agent loads so a wiped/migrated volume comes back from the
    authoritative store. Store is authoritative: a stored file is written to disk
    if missing OR if the disk content differs (by sha). Files only on disk (not in
    the store) are left alone — they'll be captured on their next write-through.

    *instance* selects WHICH partition is restored (``""`` = shared, today's
    behaviour). This is the seam that matters most for a personal agent: the
    on-disk workspace is a single directory, so restoring the wrong instance
    would put one person's notes in front of another. Callers that pass a
    non-empty instance must give each instance its own workspace root.

    *legacy_instance* (H-201 part 3, ``projects_ai_chat.md`` §21.15) also
    restores the rows of an older partition, for a path that *instance* does
    not hold. A shared agent's tenant dir (``o:<org>``) passes ``""``. Its rows
    from before the tenant dir existed carry ``instance=''``, and each row
    carries the tenant of the run that wrote it (S15). The read is in one
    tenant, so only this tenant's older rows come back. A row of *instance*
    always wins over a legacy row at the same path.

    Returns the number of files restored/updated. Never raises.
    """
    if not agent_name or not workspace_root:
        return 0
    try:
        org = _caller_tenant(organization_id)
        metas = await list_files(
            agent_name, instance=instance, organization_id=org,
        )
        plan: list[tuple[BlobMeta, str]] = [(m, instance) for m in metas]
        if legacy_instance is not None and legacy_instance != instance:
            held = {m.path for m in metas}
            older = await list_files(
                agent_name, instance=legacy_instance, organization_id=org,
            )
            plan += [(m, legacy_instance) for m in older if m.path not in held]
        if not plan:
            return 0
        root = Path(workspace_root)
        disk = _SafeDisk(root)
        restored = 0
        for meta, from_instance in plan:
            # Skip if disk already has this exact version.
            current = await asyncio.to_thread(disk.read, meta.path)
            if current is not None and _sha256(current) == meta.sha256:
                continue
            data = await get_file(
                agent_name, meta.path, instance=from_instance,
                organization_id=org,
            )
            if data is None:
                continue
            if await asyncio.to_thread(disk.write, meta.path, data):
                restored += 1
        if restored:
            _log.info(
                "blob_store.rehydrated",
                agent=agent_name, instance=instance or "shared", files=restored,
            )
        return restored
    except Exception as exc:  # noqa: BLE001
        _log.warning("blob_store.rehydrate_failed", agent=agent_name, error=str(exc)[:200])
        return 0
