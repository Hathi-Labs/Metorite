"""A chat's files outlive the chat (WS-60 AM-10, D162.8).

Spec: ``project-docs/specs/artifact_management.md`` §7.3 and §11 AM-10. Owner,
2026-11-02: "we should be able to delete a session chat without deleting its
generated files".

With ``ARTIFACT_REGISTRY_ENABLED`` on, a chat delete KEEPS the chat's files.
``routes/chat._delete_and_keep`` owns the transaction and its lock, and calls
the three steps here. With it off, the delete purges
(``routes/workspace.purge_thread_files``), and nothing here runs.

1. :func:`locate` reads where the chat's files lie. It changes nothing.
2. :func:`move`, in the transaction that also deletes the chat row, puts every
   file in the store's kept folder, ``outputs/.kept/<uuid>/``. The bytes and the
   hashes do not change. ``GET /artifacts/{id}/content`` is their one reader.
3. :func:`clear`, after the commit, removes the disk copy of a file whose bytes
   the store holds. It never removes another one.

**Why the store and not the disk.** The store is the source of truth, and the
working dir is a cache (``acb_memory.blob_store``). A kept file on disk would
count against the quota of every chat in the organization, and one more rule
would have to hide it from each reader of that dir. So a kept file has no disk
copy, and the rehydrate makes none.

**Why files must move at all.** A client chooses a chat's id, so a member who
knows it can make a new chat with it. The thread folders would then hand that
chat the old files (H-227). No client can name the kept folder: the server
makes its UUID, and every session route refuses the path.

**What stays behind.** A file over the cap of the file routes (50 MB) opens for
nobody today. It stays on disk where it is, with a log line, and so does one
whose name is not text. A hidden, secret or build file that no file route
serves goes from the disk and from the store, as the purge takes it.
"""
from __future__ import annotations

import asyncio
import contextlib
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any

from acb_common import get_logger

_log = get_logger("gateway.chat_keep")

__all__ = ["ChatFiles", "clear", "locate", "move", "rescue"]


@dataclass
class ChatFiles:
    """Where the files of one chat lie. :func:`locate` makes it."""

    session_id: str
    organization_id: str
    #: The store key of the organization's shared agents, ``o:<org>``.
    key: str
    #: The chat's thread slug. ``None`` for an id that names no folder.
    slug: str | None
    #: The tenant dir of each shared agent, by agent name.
    dirs: dict[str, Path]
    #: A personal or a team chat's own working dir, for its zips only.
    own: tuple[str, Path] | None = None
    #: The name of this delete's kept folder. The server makes it.
    kept_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    #: The loose files that the moves kept, and those that they purged.
    loose: set[tuple[str, str]] = field(default_factory=set)
    dropped: set[tuple[str, str]] = field(default_factory=set)

    def folders(self) -> tuple[str, ...]:
        """The thread folders of the chat, relative to a working dir."""
        from acb_skills.agent_paths import THREAD_HEADS

        return tuple(f"{head}/{self.slug}" for head in THREAD_HEADS) if self.slug else ()


def _slug_of(session_id: str) -> str | None:
    from acb_skills.agent_paths import thread_slug

    try:
        return thread_slug(session_id)
    except ValueError:
        return None  # an id that names no folder has no thread folders


def locate(session_id: str, organization_id: str, *, member: str) -> ChatFiles:
    """Read where the files of *session_id* lie. It changes nothing.

    Call it before the transaction of the move: it reads the chat's working dir
    through a session of its own, and the sync pool is small.
    """
    from acb_skills.agent_paths import tenant_instance
    from acb_skills.write_artifact import workspace_agent_name

    from gateway.routes import workspace

    slug = _slug_of(session_id)
    dirs = {ws.parent.name: ws for ws in workspace._tenant_dirs(organization_id)}
    own = None
    if slug:
        ws = workspace._get_workspace_path(session_id, member, organization_id)
        if ws is not None and all(ws.resolve() != d.resolve() for d in dirs.values()):
            own = (workspace_agent_name(ws), ws)
    return ChatFiles(
        session_id, organization_id, tenant_instance(organization_id), slug, dirs, own,
    )


def move(s: Any, files: ChatFiles, *, owner: str, title: str | None) -> Any:
    """Move the chat's files to the kept folder, in the open session *s*.

    It raises on any error, and the caller then rolls back. Returns the
    ``acb_memory.KeepResult``. A second call finds what came since.
    """
    from acb_memory import keep_in_session, purge_files
    from acb_skills.agent_paths import kept_rel

    from gateway.routes import workspace

    # The store calls are async on this one session, one after another, as in
    # ``chat._open_new_session_locked``.
    began = asyncio.run(workspace._began_loose(
        files.session_id, files.organization_id, files.key, db=s,
    ))
    mine = {k: shas for k, shas in began.items() if shas is not None}
    others = tuple(k for k in began if k not in mine)
    if others:
        # Another session wrote the newest bytes, which the member who deletes
        # may not read. So the file goes, as it does today (H-242 step 2).
        asyncio.run(purge_files(
            instance=files.key, organization_id=files.organization_id, paths=others, db=s,
        ))
    result = keep_in_session(
        s, instance=files.key, kept=kept_rel(files.kept_id) + "/",
        session_id=files.session_id,
        to=lambda rel: kept_rel(files.kept_id, rel, files.slug),
        prefixes=tuple(f"{folder}/" for folder in files.folders()),
        paths=tuple(mine), disk=tuple(_disk_files(files, mine)),
        owner_email=owner, source_title=title, listable=_listable,
    )
    files.loose |= set(mine)
    files.dropped |= set(others)
    return result


def rescue(
    session_id: str, organization_id: str, *, loose: tuple[tuple[str, str], ...], db: Any = None,
) -> None:
    """Keep the library files that lie where a NEW chat with an old id would look.

    A run that still writes after its chat was deleted leaves its file at the
    thread folder, with a row in its owner's library. The doors of a new chat
    call this before they purge the id. Each row keeps its owner, so the member
    who makes the new chat gets nothing.
    """
    from acb_graph import tenant_session
    from acb_memory import keep_in_session
    from acb_skills.agent_paths import THREAD_HEADS, kept_rel, tenant_instance

    slug = _slug_of(session_id)
    if slug is None and not loose:
        return
    kept_id = str(uuid.uuid4())
    with contextlib.nullcontext(db) if db is not None else tenant_session(organization_id) as s:
        moved = keep_in_session(
            s, instance=tenant_instance(organization_id), kept=kept_rel(kept_id) + "/",
            session_id=session_id, to=lambda rel: kept_rel(kept_id, rel, slug),
            prefixes=tuple(f"{head}/{slug}/" for head in THREAD_HEADS) if slug else (),
            paths=loose, owner_email=None,
        ).moved
    if moved:
        _log.info("chat_keep.rescued", session_id=session_id[:12], files=moved)


def clear(files: ChatFiles, safe: frozenset[tuple[str, str, str]]) -> None:
    """Remove the disk copy of each file that *safe* says the store now holds.

    Call it after the commit of the move. A file whose bytes are not in *safe*
    stays: a run wrote it since, and the next :func:`move` keeps it. A name that
    no reader serves goes. Then the links and the empty dirs go. Best effort: a
    file that cannot go is logged.
    """
    from acb_skills import safe_open
    from acb_skills.agent_paths import is_blocked_rel

    from gateway.routes.workspace import _safe_sha256

    for agent, ws, rel, _size in _walk(files):
        goes = is_blocked_rel(rel) or (agent, rel) in files.dropped
        if goes or (agent, rel, _safe_sha256(ws, rel)) in safe:
            try:
                safe_open.unlink(ws, rel)
            except (safe_open.UnsafePath, OSError):
                _log.warning("chat_keep.unlink_failed", path=rel[:200])
    roots = [*files.dirs.values(), *([files.own[1]] if files.own else [])]
    for ws in roots:
        for folder in files.folders():
            try:
                safe_open.remove_empty_tree(ws, folder)
            except (safe_open.UnsafePath, OSError):
                _log.warning("chat_keep.prune_failed", path=folder)


def _listable(rel: str) -> bool:
    """True when a file route would serve *rel*, so the library may list it."""
    from acb_skills.agent_paths import is_blocked_rel

    try:
        rel.encode("utf-8")
    except UnicodeEncodeError:
        return False  # a name that no text column can hold
    return not is_blocked_rel(rel)


def _walk(files: ChatFiles) -> Iterator[tuple[str, Path, str, int]]:
    """``(agent, working dir, path, size)`` of each file of the chat on disk.

    The files of its thread folders, the zips of its own working dir and its
    loose files. No link is followed, and a link is never a file here.
    """
    from acb_skills import safe_open
    from acb_skills.agent_paths import is_thread_package_rel

    for agent, ws in files.dirs.items():
        for folder in files.folders():
            for rel, size, _mtime in _walk_dir(ws, folder):
                yield agent, ws, rel, size
    if files.own is not None:
        agent, ws = files.own
        for rel, size, _mtime in _walk_dir(ws, f"outputs/{files.slug}"):
            if is_thread_package_rel(rel, files.session_id):
                yield agent, ws, rel, size
    for agent, rel in sorted(files.loose | files.dropped):
        ws = files.dirs.get(agent)
        if ws is None:
            continue
        with contextlib.suppress(safe_open.UnsafePath, OSError):
            st = safe_open.stat_file(ws, rel)
            if st is not None:
                yield agent, ws, rel, st.st_size


def _walk_dir(ws: Path, folder: str) -> list[tuple[str, int, float]]:
    from acb_skills import safe_open

    try:
        return safe_open.walk_files(ws, folder)
    except safe_open.UnsafePath:
        _log.warning("chat_keep.link", path=folder)
        return []


def _disk_files(
    files: ChatFiles, mine: dict[tuple[str, str], frozenset[str]],
) -> Iterator[Any]:
    """A ``DiskFile`` for each file on disk that the move may have to store."""
    from acb_memory import DiskFile
    from acb_skills import safe_open
    from acb_skills.agent_paths import is_loose_rel

    from gateway.routes.workspace import _MAX_FILE_BYTES, _safe_sha256

    probe = ChatFiles(
        files.session_id, files.organization_id, files.key, files.slug, files.dirs,
        files.own, loose=set(mine),
    )
    for agent, ws, rel, size in _walk(probe):
        if not _listable(rel):
            continue
        if size > _MAX_FILE_BYTES:
            _log.warning("chat_keep.too_large", path=rel[:200], size=size)
            continue
        sha = _safe_sha256(ws, rel)
        if sha is None or (is_loose_rel(rel) and sha not in mine.get((agent, rel), ())):
            continue  # gone, or a loose file whose bytes another session wrote
        yield DiskFile(
            agent, rel, sha,
            partial(safe_open.read_bytes, ws, rel, limit=_MAX_FILE_BYTES),
        )
