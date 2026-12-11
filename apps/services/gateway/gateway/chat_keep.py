"""A chat's files outlive the chat (WS-60 AM-10, D162.8).

Spec: ``project-docs/specs/artifact_management.md`` §7.3 and §11 AM-10. Owner,
2026-11-02: "we should be able to delete a session chat without deleting its
generated files".

With ``ARTIFACT_REGISTRY_ENABLED`` on, a chat delete KEEPS the chat's files.
``routes/chat._delete_and_keep`` owns the transactions and their lock, and calls
the steps here. With it off, the delete purges
(``routes/workspace.purge_thread_files``), and nothing here runs.

1. :func:`locate` reads where the chat's files lie, and :func:`scan` hashes
   them. Neither holds a connection.
2. :func:`prepare` stores and registers what the store does not hold yet, in
   short transactions. A large chat never holds a connection for long.
3. :func:`move`, in the transaction that also deletes the chat row, puts every
   file in the store's kept folder, ``outputs/.kept/<uuid>/``, with a fixed
   number of statements. The bytes and the hashes do not change.
   ``GET /artifacts/{id}/content`` is their one reader.
4. :func:`clear`, after the commit, removes the disk copy of a file whose bytes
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
whose name is not text.

**What goes.** :func:`stays` is the one rule. A hidden, secret or build file
that no file route serves goes from the disk and from the store, as the purge
takes it. ⚠️ A member's UPLOAD stays, whatever its name: "Secretary
minutes.docx" reads as a secret name. The delete dialog counts by the same rule.
"""
from __future__ import annotations

import asyncio
import contextlib
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any

from acb_common import get_logger

_log = get_logger("gateway.chat_keep")

__all__ = [
    "ChatFiles", "Found", "clear", "locate", "move", "prepare", "rescue", "scan", "stays",
]

#: How many files one short transaction of :func:`prepare` takes, and how many
#: bytes. One larger file is a batch of its own.
_BATCH = 50
_BATCH_BYTES = 16 * 1024 * 1024


@dataclass(frozen=True)
class Found:
    """One file of a chat on disk, as :func:`scan` read it."""

    agent: str
    ws: Path
    rel: str
    size: int
    mtime_ns: int
    #: ``None`` for a file that the move cannot store: over the cap, or gone.
    sha: str | None
    #: True for a loose file, from before the thread folders.
    loose: bool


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


def stays(rel: str) -> bool:
    """True when a chat delete keeps the file *rel*. THE one rule.

    A file route of the chat would serve it, or a member uploaded it: the
    upload folder ``inputs/`` holds the member's own files, and a name such as
    ``Doctor credentials.pdf`` is no secret of ours. *rel* is a path of a
    working dir, or a kept path (its part below ``outputs/.kept/<id>/``). A
    name that no text column can hold is False too.
    """
    from acb_skills.agent_paths import is_blocked_rel, is_kept_rel

    try:
        rel.encode("utf-8")
    except UnicodeEncodeError:
        return False
    parts = [p for p in rel.replace("\\", "/").split("/") if p not in ("", ".")]
    if is_kept_rel(rel):
        parts = parts[3:]
    if parts[:1] == ["loose"]:
        parts = parts[1:]
    return (len(parts) > 1 and parts[0] == "inputs") or not is_blocked_rel("/".join(parts))


def _slug_of(session_id: str) -> str | None:
    from acb_skills.agent_paths import thread_slug

    try:
        return thread_slug(session_id)
    except ValueError:
        return None  # an id that names no folder has no thread folders


def locate(session_id: str, organization_id: str, *, member: str) -> ChatFiles:
    """Read where the files of *session_id* lie. It changes nothing.

    Call it before the transaction of the move: it reads the chat's working dir
    and its loose files through sessions of its own, and the sync pool is small.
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
    files = ChatFiles(
        session_id, organization_id, tenant_instance(organization_id), slug, dirs, own,
    )
    _note_loose(files, asyncio.run(workspace._began_loose(
        session_id, organization_id, files.key,
    )))
    return files


def _note_loose(files: ChatFiles, began: dict[tuple[str, str], frozenset[str] | None]) -> None:
    files.loose |= {k for k, shas in began.items() if shas is not None}
    files.dropped |= {k for k, shas in began.items() if shas is None}


def scan(files: ChatFiles) -> list[Found]:
    """Read and hash each file of the chat on disk. It holds no connection."""
    from acb_skills import safe_open

    from gateway.routes.workspace import _MAX_FILE_BYTES, _safe_sha256

    found = []
    for agent, ws, rel, loose in _walk(files):
        with contextlib.suppress(safe_open.UnsafePath, OSError):
            st = safe_open.stat_file(ws, rel)
            if st is None:
                continue
            sha = None
            if not stays(rel):
                pass  # it goes, or its name is not text: never read it
            elif st.st_size > _MAX_FILE_BYTES:
                _log.warning("chat_keep.too_large", path=rel[:200], size=st.st_size)
            else:
                sha = _safe_sha256(ws, rel)
            found.append(Found(agent, ws, rel, st.st_size, st.st_mtime_ns, sha, loose))
    return found


def prepare(
    files: ChatFiles, found: list[Found], *, owner: str,
    run: Callable[[Callable[[Any], Any]], Any],
) -> bool:
    """Store and register what the store does not hold yet, before the move.

    *run* calls a step in a short transaction that holds the lock of the chat
    id, and answers ``None`` when the chat is not the member's to delete any
    more. Then this answers False and stops.
    """
    from acb_memory import register_stored, store_disk_files, unstored

    disk = tuple(_disk_file(f) for f in found if f.sha and not f.loose)
    missing = run(lambda s: unstored(s, files.key, disk))
    if missing is None:
        return False
    for batch in _batches(missing):

        def _store(s: Any, batch: list = batch) -> bool:
            store_disk_files(s, batch, instance=files.key, session_id=files.session_id)
            return True

        if run(_store) is None:
            return False
    while done := run(lambda s: register_stored(
        s, _scope(files, ()), session_id=files.session_id, owner_email=owner,
        stays=stays, most=_BATCH,
    )):
        _log.info("chat_keep.registered", session_id=files.session_id[:12], files=done)
    return done is not None


def _batches(missing: list[Any]) -> Iterator[list[Any]]:
    """*missing* in lists of at most :data:`_BATCH` files and :data:`_BATCH_BYTES`."""
    batch: list[Any] = []
    size = 0
    for f in missing:
        if batch and (len(batch) == _BATCH or size + f.size > _BATCH_BYTES):
            yield batch
            batch, size = [], 0
        batch.append(f)
        size += f.size
    if batch:
        yield batch


def _scope(files: ChatFiles, paths: tuple[tuple[str, str], ...]) -> Any:
    from acb_memory import KeepScope

    return KeepScope(files.key, tuple(f"{folder}/" for folder in files.folders()), paths)


def _disk_file(found: Found) -> Any:
    from acb_memory import DiskFile
    from acb_skills import safe_open

    from gateway.routes.workspace import _MAX_FILE_BYTES

    return DiskFile(
        found.agent, found.rel, str(found.sha), found.size,
        partial(safe_open.read_bytes, found.ws, found.rel, limit=_MAX_FILE_BYTES),
    )


def move(
    s: Any, files: ChatFiles, found: list[Found], *, owner: str, title: str | None,
) -> Any:
    """Move the chat's files to the kept folder, in the open session *s*.

    *found* is a :func:`scan` from before the transaction. It raises on any
    error, and the caller then rolls back. Returns the ``acb_memory.KeepResult``.
    A second call finds what came since.
    """
    from acb_memory import keep_in_session, purge_files
    from acb_skills.agent_paths import kept_rel

    from gateway.routes import workspace

    # The store calls are async on this one session, one after another, as in
    # ``chat._open_new_session_locked``.
    began = asyncio.run(workspace._began_loose(
        files.session_id, files.organization_id, files.key, db=s,
    ))
    _note_loose(files, began)
    mine = {k: shas for k, shas in began.items() if shas is not None}
    others = tuple(k for k in began if k not in mine)
    if others:
        # Another session wrote the newest bytes, which the member who deletes
        # may not read. So the file goes, as it does today (H-242 step 2).
        asyncio.run(purge_files(
            instance=files.key, organization_id=files.organization_id, paths=others, db=s,
        ))
    disk = tuple(
        _disk_file(f) for f in found
        if f.sha and (not f.loose or f.sha in mine.get((f.agent, f.rel), ()))
    )
    return keep_in_session(
        s, _scope(files, tuple(mine)), kept=kept_rel(files.kept_id) + "/",
        session_id=files.session_id, to=lambda rel: kept_rel(files.kept_id, rel, files.slug),
        disk=disk, owner_email=owner, source_title=title, stays=stays,
    )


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
    from acb_memory import KeepScope, keep_in_session
    from acb_skills.agent_paths import THREAD_HEADS, kept_rel, tenant_instance

    slug = _slug_of(session_id)
    if slug is None and not loose:
        return
    kept_id = str(uuid.uuid4())
    with contextlib.nullcontext(db) if db is not None else tenant_session(organization_id) as s:
        moved = keep_in_session(
            s,
            KeepScope(
                tenant_instance(organization_id),
                tuple(f"{head}/{slug}/" for head in THREAD_HEADS) if slug else (), loose,
            ),
            kept=kept_rel(kept_id) + "/", session_id=session_id,
            to=lambda rel: kept_rel(kept_id, rel, slug), owner_email=None, stays=stays,
        ).moved
    if moved:
        _log.info("chat_keep.rescued", session_id=session_id[:12], files=moved)


def clear(
    files: ChatFiles, found: list[Found], safe: frozenset[tuple[str, str, str]],
) -> bool:
    """Remove the disk copy of each file that *safe* says the store now holds.

    Call it after the commit of the move, with a :func:`scan` from before this
    transaction. A file whose bytes are not in *safe*, or that changed since
    the scan, stays: a run wrote it, and the next :func:`move` keeps it. A file
    that does not stay (:func:`stays`) goes. Then the links and the empty dirs
    go. Best effort: a file that cannot go is logged. True when no thread
    folder of the chat is left.
    """
    from acb_skills import safe_open

    for f in found:
        if not (_goes(f) or (f.agent, f.rel) in files.dropped
                or (f.agent, f.rel, f.sha) in safe):
            continue
        try:
            st = safe_open.stat_file(f.ws, f.rel)
            if st is not None and (st.st_size, st.st_mtime_ns) == (f.size, f.mtime_ns):
                safe_open.unlink(f.ws, f.rel)
        except (safe_open.UnsafePath, OSError):
            _log.warning("chat_keep.unlink_failed", path=f.rel[:200])
    gone = True
    for ws in [*files.dirs.values(), *([files.own[1]] if files.own else [])]:
        for folder in files.folders():
            try:
                gone = safe_open.remove_empty_tree(ws, folder) and gone
            except (safe_open.UnsafePath, OSError):
                _log.warning("chat_keep.prune_failed", path=folder)
                gone = False
    return gone


def _goes(found: Found) -> bool:
    """True for a file that the delete removes. A name that is not text stays."""
    try:
        found.rel.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return not stays(found.rel)


def _walk(files: ChatFiles) -> Iterator[tuple[str, Path, str, bool]]:
    """``(agent, working dir, path, loose)`` of each file of the chat on disk.

    The files of its thread folders, the zips of its own working dir and its
    loose files. No link is followed, and a link is never a file here.
    """
    from acb_skills.agent_paths import is_thread_package_rel

    for agent, ws in files.dirs.items():
        for folder in files.folders():
            for rel in _walk_dir(ws, folder):
                yield agent, ws, rel, False
    if files.own is not None:
        agent, ws = files.own
        for rel in _walk_dir(ws, f"outputs/{files.slug}"):
            if is_thread_package_rel(rel, files.session_id):
                yield agent, ws, rel, False
    for agent, rel in sorted(files.loose | files.dropped):
        if agent in files.dirs:
            yield agent, files.dirs[agent], rel, True


def _walk_dir(ws: Path, folder: str) -> list[str]:
    from acb_skills import safe_open

    try:
        return [rel for rel, _size, _mtime in safe_open.walk_files(ws, folder)]
    except safe_open.UnsafePath:
        _log.warning("chat_keep.link", path=folder)
        return []
