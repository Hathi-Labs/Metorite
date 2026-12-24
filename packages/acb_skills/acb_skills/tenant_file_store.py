"""The store under MAF's file tools for a sandboxed run (WS-43d).

Spec ``project-docs/specs/maf_coding_engine.md`` §7.4 (the file tools), §7.5
rule B (the safe opener) and §16.3 (the thread's output folder and the run
data, D86).

``FileAccessProvider`` gives the model eight tools, ``file_access_read`` to
``file_access_grep``. This store is what they read and write. It sees the
SAME files as the run's container sees under ``/workspace``, so a script
that ``run_command`` runs and a file that a file tool writes always agree:

=====================  ===========================================  =========
Tool path              Host path                                    Kept
=====================  ===========================================  =========
``agent-data/…``       ``<working dir>/agent-data/…``               yes
``inputs/…``           ``<working dir>/inputs/<thread slug>/…``     yes
``outputs/…``          ``<working dir>/outputs/<thread slug>/…``    yes
``.run/…``             ``<state root>/.run-data/<org>/<thread>/…``  NO
=====================  ===========================================  =========

* **``outputs/`` is the thread's own folder.** No tool path reaches the
  shared ``outputs/`` or the folder of another thread: ``outputs/x`` always
  maps below ``outputs/<thread slug>/``.
* **``inputs/`` is the thread's own upload folder** (H-227). The same rule
  holds: ``inputs/x`` always maps below ``inputs/<thread slug>/``, so no tool
  path reaches another member's upload or a file in the flat ``inputs/``.
* **The own slug may lead a path** (the PR #616 verifier). The upload message
  and the cards name ``inputs/<thread slug>/x`` and ``outputs/<thread slug>/x``,
  and the model copies them. Both name the same file as ``inputs/x`` and
  ``outputs/x``. The slug of another thread is refused.
* **``.run/`` is the run data.** It lies outside every kept folder, so the
  blob store never holds it, and the broker deletes it when the run ends.
* **Only four heads exist**: ``agent-data/``, ``inputs/``, ``outputs/`` and
  ``.run/``. A file at the root (a planted ``pandas.py``), any other folder,
  and any part that starts with a dot (``.git``, ``.cc-instance``, the skill
  author marker) are refused (review P1, fix round 1).
* **A skill folder belongs to the member who made it**
  (``agent_paths.claim_skill``). The store refuses to read, list, write or
  delete a skill folder that another member made, so no member's skill text
  or code reaches another member's run. In a shared dir of the broker's
  binding, a tenant dir (``o:<org>``) or a team dir (``t:<team>``), it
  also refuses to read or list a skill folder with files and no marker
  (``SKILL_UNCLAIMED``, H-245 step 1), because no member may take it.
  A personal dir keeps no marker on the skills that the Files routes save,
  so there the rule does not bind (H-245 review, P1).
* **Every open goes through** :mod:`acb_skills.safe_open`, so a link at any
  depth fails the call, also one that appears during it.
* **Every call holds the dir lock** (``guard.hold()``, the broker's
  ``host_dir()``), so no exec of any container on the dir runs during it.
* **Each write and each delete in a kept folder goes to the blob store**:
  ``write_artifact.mirror_to_blob_store`` and
  ``write_artifact.mirror_delete_from_blob_store`` (``blob_store.delete_file``),
  under the run's own store key. A write under ``outputs/`` also shows as an
  artifact card that links to ``outputs/<thread slug>/<name>``.
* **A write past the quota is refused, and a delete still works** (§7.1 rule
  10), so the model can free space.
* **Each write and each delete calls ``decide()`` with the real host path**
  (the B6 write veto reads ``path``). In ``enforce`` mode a refusal
  fails the call. No boundary above depends on the permission mode.

This module does not import the orchestrator. The caller passes a guard
(``acb_skills.sandbox_tools``) that holds the broker's lock.

Fences: ``tests/unit/test_projects_sandbox_tools.py`` (WS43-F21),
``tests/unit/test_maf_code_session.py`` (WS43-F7, the store half, R8) and
``tests/unit/test_sandbox_safe_open.py`` (WS43-F14).
"""
from __future__ import annotations

import asyncio
import mimetypes
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from acb_common import get_logger
from agent_framework import AgentFileStore, FileStoreEntry, FileSystemAgentFileStore

from acb_skills import safe_open

_log = get_logger("acb_skills.tenant_file_store")

__all__ = [
    "INPUTS",
    "KEPT_HEADS",
    "OUTPUTS",
    "RUN_DATA",
    "AppWorkspaceFileStore",
    "HostFileGuard",
    "TenantFileStore",
    "WorkspaceFileStore",
    "first_time_shown",
]

#: The tool path of the thread's own output folder.
OUTPUTS = "outputs"
#: The tool path of the thread's own upload folder (H-227).
INPUTS = "inputs"
#: The tool path of the run data (``/workspace/.run`` in the container).
RUN_DATA = ".run"
#: The kept folders a tool path may start with, besides the three above.
KEPT_HEADS = ("agent-data",)


#: The last content shown as a card, per (working dir, path), so an output
#: whose content did not change is never mirrored or shown again (the
#: verifier, fix round 1). The sweep after a command and a file-tool write
#: both ask it. Bounded, and per process, as the broker is.
_SHOWN: dict[tuple[str, str], str] = {}
_SHOWN_MAX = 10_000


def first_time_shown(workspace: Path, rel: str, data: bytes) -> bool:
    """True, and remembered, when *data* is new content for *rel*."""
    import hashlib

    key = (str(workspace), rel)
    digest = hashlib.sha256(data).hexdigest()
    if _SHOWN.get(key) == digest:
        return False
    if key not in _SHOWN and len(_SHOWN) >= _SHOWN_MAX:
        _SHOWN.pop(next(iter(_SHOWN)))
    _SHOWN[key] = digest
    return True


class HostFileGuard(Protocol):
    """What the store needs from the broker. ``acb_skills.sandbox_tools`` makes one."""

    def hold(self) -> Any:
        """An async context manager that holds the dir lock of the working dir."""

    async def prepare(self) -> None:
        """Make the thread's output and upload folders and run-data dir, under the lock."""

    def writes_refused(self) -> bool:
        """True while the working dir is over its quota."""


@dataclass(frozen=True)
class _Place:
    root: Path
    rel: str
    #: The working-dir path a kept file has in the blob store, or ``None``.
    store_rel: str | None
    outputs: bool = False
    run_data: bool = False
    inputs: bool = False


class TenantFileStore(FileSystemAgentFileStore):
    """``FileSystemAgentFileStore`` with the safe opener and the sandbox's map.

    It keeps MAF's root (the working dir) and replaces every open with
    :mod:`acb_skills.safe_open`. See the module docstring for the map.
    """

    def __init__(
        self,
        *,
        workspace: Path,
        outputs_rel: str,
        run_data: Path,
        guard: HostFileGuard,
        member: str = "",
        inputs_rel: str | None = None,
        instance: str,
    ) -> None:
        from acb_skills.agent_paths import is_shared_instance

        super().__init__(workspace)
        self._workspace = Path(workspace)
        #: The run's store key, from the broker's binding (``RunBinding.instance``),
        #: never from the dir's ``.cc-instance`` marker. The orphan rule of
        #: :meth:`_skill_refusal` and the store ask of the claim bind every
        #: shared dir: a tenant dir (``o:<org>``) and a team dir (``t:<team>``).
        #: Only a personal dir (``u:``) is exempt. It has no default, so no
        #: caller can switch the rule off by leaving it out.
        self._instance = str(instance)
        self._shared_dir = is_shared_instance(self._instance)
        self._outputs_rel = outputs_rel.strip("/")
        self._run_data = Path(run_data)
        self._guard = guard
        #: The run's own member, from the run binding: the author of the
        #: skills this run may touch.
        self._member = str(member or "").strip().lower()
        #: This thread's own output folder name: the one ``outputs/`` maps to.
        self._own_slug = self._outputs_rel.rsplit("/", 1)[-1]
        #: This thread's own upload folder, the one ``inputs/`` maps to
        #: (H-227). The broker passes ``RunBinding.inputs_rel``. With none,
        #: it is ``inputs/<the same slug>``, so the two folders never differ.
        self._inputs_rel = (inputs_rel or f"{INPUTS}/{self._own_slug}").strip("/")

    # ── the map ─────────────────────────────────────────────────────────────

    def _place(self, path: str) -> _Place:
        parts = safe_open.split_rel(path)
        if not parts:
            return _Place(self._workspace, "", None)
        head, rest = parts[0], parts[1:]
        if any(part.startswith(".") for part in rest):
            raise safe_open.UnsafePath("A name that starts with a dot is not a workspace file.")
        if head in (OUTPUTS, INPUTS):
            rest = self._own_folder_rest(rest)
        if head == OUTPUTS:
            rel = "/".join([self._outputs_rel, *rest])
            return _Place(self._workspace, rel, rel, outputs=True)
        if head == INPUTS:
            rel = "/".join([self._inputs_rel, *rest])
            return _Place(self._workspace, rel, rel, inputs=True)
        if head == RUN_DATA:
            return _Place(self._run_data, "/".join(rest), None, run_data=True)
        if head not in KEPT_HEADS:
            raise safe_open.UnsafePath(
                f"{head!r} is not a workspace folder. Use agent-data/, inputs/, "
                "outputs/ or .run/."
            )
        rel = "/".join(parts)
        return _Place(self._workspace, rel, rel)

    def _own_folder_rest(self, rest: list[str]) -> list[str]:
        """*rest* of an ``inputs/`` or ``outputs/`` path, with this thread's own
        slug taken off its front (the PR #616 verifier).

        The upload message and the artifact cards name a file as
        ``inputs/<thread slug>/x`` or ``outputs/<thread slug>/x``, and the
        model copies that path. So the own slug names the same file as
        ``inputs/x``. The slug of another thread is refused.
        """
        from acb_skills.agent_paths import is_thread_slug

        if not rest or not is_thread_slug(rest[0]):
            return rest
        if rest[0] != self._own_slug:
            raise safe_open.UnsafePath("That folder belongs to another chat.")
        return rest[1:]

    def _skill_refusal(self, place: _Place) -> str | None:
        """Why *place* lies in a skill folder that this run may not touch, or ``None``.

        * Another member's folder, and one whose marker cannot be read, empty
          or unknown (``agent_paths.skill_owner`` fails closed).
        * In a shared dir (a tenant or a team dir), a folder with no marker
          that holds files (H-245 step 1, task 618 F1). It is the rule of
          ``agent_paths.claim_skill``. A rehydrate that fails part way can
          bring back a member's files with no marker, and no member may take
          them. A missing or empty folder stays free, so a run still makes a
          new skill.

        A personal dir (H-245 review, P1): the Files routes save a skill
        there with no marker (``workspace._skill_top``), so the orphan rule
        would hide the member's own skills. Its member reads that folder, and
        a write claims it (``claim_skill`` writes the marker). The FOREIGN
        rule still binds, because :meth:`_claim` writes a marker in every dir.
        """
        from acb_skills.agent_paths import (
            SKILL_FOREIGN,
            SKILL_UNCLAIMED,
            skill_folder_orphaned,
            skill_owner,
            skill_top_rel,
        )

        if place.store_rel is None or place.root != self._workspace:
            return None
        # A path inside a skill folder, or the skill folder itself.
        top = skill_top_rel(place.store_rel) or skill_top_rel(f"{place.store_rel}/x")
        if top is None:
            return None
        owner = skill_owner(self._workspace, top, self._member)
        if owner == SKILL_FOREIGN:
            return "That skill belongs to another member."
        if (
            self._shared_dir
            and owner == SKILL_UNCLAIMED
            and skill_folder_orphaned(self._workspace, top)
        ):
            return "That skill folder has no author, so no member may read it."
        return None

    def _foreign_skill(self, place: _Place) -> bool:
        """True when *place* lies in a skill folder that this run may not touch."""
        return self._skill_refusal(place) is not None

    def _refuse_foreign_skill(self, place: _Place) -> None:
        reason = self._skill_refusal(place)
        if reason:
            raise ValueError(reason)

    async def _claim(self, place: _Place, *, create: bool = True) -> None:
        """Check the write rules, and record this member on a new skill folder.

        A delete checks the rules with *create* off, so it never makes an author.
        """
        from acb_skills.agent_paths import claim_skill, refused_write

        if place.store_rel is None:
            return
        reason = await asyncio.to_thread(
            refused_write, self._workspace, place.store_rel,
            member=self._member, own_slug=self._own_slug,
        )
        if reason:
            raise ValueError(f"Refused: {reason}.")
        if not create:
            return
        # TC-3a: a chat that read a team chat writes no file that others read.
        from acb_skills.write_artifact import team_chat_write_refusal

        reason = await team_chat_write_refusal(
            place.store_rel, {"instance": self._instance}, own_slug=self._own_slug)
        if reason:
            raise ValueError(f"Refused: {reason}.")
        from acb_skills.agent_paths import SkillOwnedElsewhere

        try:
            claimed = await asyncio.to_thread(
                claim_skill, self._workspace, place.store_rel, self._member,
                instance=self._instance,
            )
        except SkillOwnedElsewhere as exc:
            # Another member's folder (a race), a name in use, or a store that
            # cannot say. Each reason has its own text (H-245 review, P2).
            raise ValueError(f"Refused: {exc.member_text}") from None
        if claimed is not None:
            from acb_skills.write_artifact import mirror_to_blob_store

            await mirror_to_blob_store(
                claimed[0], claimed[1], mime_type="text/plain", action="create",
            )

    async def _prepare(self, place: _Place) -> None:
        if place.outputs or place.inputs or place.run_data:
            await self._guard.prepare()

    def _decide(self, tool_name: str, place: _Place, *, data: bytes | None) -> None:
        """``decide()`` with the REAL host target path, before a write or a delete.

        The B6 write veto reads ``path``, so it gets the host path the call
        will open, never the model's tool path. The containment root of the
        call is the root of that path, set as ``permission_check_root`` for
        this call only (the idiom of ``permission_policy._workspace_root``):
        the working dir for a kept folder, and this run's own run-data dir for
        ``.run/``, which lies outside the working dir by design (§16.3).

        In ``enforce`` mode a refusal raises, and the file tool answers with
        it. In ``audit`` mode it is logged only, and the map and the safe
        opener remain the boundary.
        """
        import os

        from acb_skills.permission_policy import decide
        from acb_skills.write_artifact import artifact_context_scope, derive_artifact_context

        target = str(place.root / place.rel)
        request: dict[str, Any] = {"tool_name": tool_name, "path": target}
        if data is not None:
            request["new_file_contents"] = ""
        with artifact_context_scope():
            derive_artifact_context(permission_check_root=str(place.root))
            try:
                approved, code, _detail = decide(request)
            except Exception:  # a policy bug must not open or brick the tool
                approved, code = True, "decide_error"
        mode = os.environ.get("AGENT_PERMISSION_MODE", "enforce").strip().lower()
        enforced = (not approved) and mode == "enforce"
        _log.info(
            "permission.decision", mode=mode, tool=tool_name, approved=not enforced,
            would_deny=not approved, reason=code, path=target[:300], surface="sandbox_file",
        )
        if enforced:
            raise ValueError(f"blocked by permission policy: {code}")

    # ── the store API ───────────────────────────────────────────────────────

    async def write(self, path: str, content: str, *, overwrite: bool = True) -> None:
        place = self._place(path)
        if not place.rel:
            raise safe_open.UnsafePath("A write needs a file name.")
        if self._guard.writes_refused():
            raise ValueError(
                "The working dir is over its quota. Delete files to free space, "
                "then write again."
            )
        # Task 6440: no file draws the border of India by hand (india_outline_guard).
        from acb_skills.india_outline_guard import outline_refusal

        outline = outline_refusal(content, Path(place.rel).suffix)
        if outline:
            raise ValueError(outline)
        data = content.encode("utf-8")
        self._decide("file_access_write", place, data=data)
        async with self._guard.hold():
            await self._prepare(place)
            await self._claim(place)
            existed = await asyncio.to_thread(safe_open.is_file, place.root, place.rel)
            await asyncio.to_thread(
                safe_open.write_bytes, place.root, place.rel, data, exclusive=not overwrite,
            )
        await self._after_write(place, data, existed=existed)

    async def _after_write(self, place: _Place, data: bytes, *, existed: bool) -> None:
        if place.store_rel is None:
            return
        if place.outputs and not first_time_shown(self._workspace, place.store_rel, data):
            return
        from acb_skills.write_artifact import announce_artifact, mirror_to_blob_store

        mime = mimetypes.guess_type(place.store_rel)[0] or "application/octet-stream"
        await mirror_to_blob_store(
            place.store_rel, data, mime_type=mime,
            action="modify" if existed else "create",
        )
        if place.outputs:
            announce_artifact(place.store_rel, data)

    async def read(self, path: str) -> str | None:
        place = self._place(path)
        if not place.rel:
            return None
        async with self._guard.hold():
            await asyncio.to_thread(self._refuse_foreign_skill, place)
            raw = await asyncio.to_thread(safe_open.read_bytes, place.root, place.rel)
        if raw is None:
            return None
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(f"File '{path}' is not UTF-8 text and cannot be read.") from exc

    async def delete(self, path: str) -> bool:
        place = self._place(path)
        if not place.rel:
            raise safe_open.UnsafePath("A delete needs a file name.")
        self._decide("file_access_delete", place, data=None)
        async with self._guard.hold():
            await self._claim(place, create=False)
            deleted = await asyncio.to_thread(safe_open.unlink, place.root, place.rel)
        if deleted and place.store_rel is not None:
            from acb_skills.write_artifact import mirror_delete_from_blob_store

            await mirror_delete_from_blob_store(place.store_rel)
        return deleted

    async def list_children(self, directory: str = "") -> list[FileStoreEntry]:
        place = self._place(directory)
        async with self._guard.hold():
            await asyncio.to_thread(self._refuse_foreign_skill, place)
            listed = await asyncio.to_thread(safe_open.list_dir, place.root, place.rel)
            entries = [(n, k) for n, k in (listed or []) if not n.startswith(".")]
            if place.root == self._workspace and not place.rel:
                # The root shows the four tool heads, and nothing else.
                heads = (*KEPT_HEADS, INPUTS, OUTPUTS)
                entries = [(n, k) for n, k in entries if k == "dir" and n in heads]
                entries.insert(0, (RUN_DATA, "dir"))
            elif place.store_rel in (self._outputs_rel, self._inputs_rel):
                # The empty dir that the container's alias mount stands on
                # (``sandbox_broker.projects_mounts``) is not a file of the chat.
                entries = [(n, k) for n, k in entries if n != self._own_slug]
            elif place.store_rel == "agent-data/skills":
                entries = [
                    (n, k) for n, k in entries
                    if not self._foreign_skill(self._place(f"agent-data/skills/{n}/SKILL.md"))
                ]
        return [
            FileStoreEntry(
                name, FileStoreEntry.DIRECTORY if kind == "dir" else FileStoreEntry.FILE,
            )
            for name, kind in entries
        ]

    async def file_exists(self, path: str) -> bool:
        place = self._place(path)
        if not place.rel:
            return False
        async with self._guard.hold():
            if await asyncio.to_thread(self._foreign_skill, place):
                return False
            return await asyncio.to_thread(safe_open.is_file, place.root, place.rel)

    async def create_directory(self, path: str) -> None:
        place = self._place(path)
        async with self._guard.hold():
            await self._prepare(place)
            if place.rel:
                await asyncio.to_thread(self._refuse_foreign_skill, place)
                await asyncio.to_thread(safe_open.ensure_dir, place.root, place.rel)

    async def search(
        self,
        directory: str,
        regex_pattern: str,
        glob_pattern: str | None = None,
        *,
        recursive: bool = False,
    ) -> list[Any]:
        """MAF's base search, over :meth:`list_children` and :meth:`read`.

        ``FileSystemAgentFileStore.search`` walks the disk with its own reads,
        so this store uses the base class search, which reads through the
        safe opener here.
        """
        return await AgentFileStore.search(
            self, directory, regex_pattern, glob_pattern, recursive=recursive,
        )


class WorkspaceFileStore(TenantFileStore):
    """The store of the ``code_task`` session's file tools (WS-43e, §7.4, §7.6).

    The same safe opener, dir lock, quota, ``decide()`` and blob-store mirror
    as :class:`TenantFileStore`. One thing differs: the map is FLAT, because
    the ``code_task`` container mounts the whole working dir read-write at
    ``/workspace`` with no nested folder (§7.1 rule 5). So a file tool and a
    command in that container always see the same file:

    =====================  ==============================  =====
    Tool path              Host path                       Kept
    =====================  ==============================  =====
    ``agent-data/…``       ``<working dir>/agent-data/…``  yes
    ``inputs/…``           ``<working dir>/inputs/…``      yes
    ``outputs/…``          ``<working dir>/outputs/…``     yes
    =====================  ==============================  =====

    * There is no ``.run/``. The session has no run data.
    * A file at the root, any other folder, and any part that starts with a
      dot (``.git``, ``.local``, ``.cc-instance``, the skill author marker)
      are refused.
    * A write shows no artifact card. The Copilot path shows none either: the
      session names its files in its report.
    """

    def __init__(
        self, *, workspace: Path, guard: HostFileGuard, member: str = "", instance: str,
    ) -> None:
        # The parent's thread folders are never used: :meth:`_place` maps flat.
        super().__init__(
            workspace=workspace, outputs_rel=OUTPUTS, run_data=Path(workspace),
            guard=guard, member=member, inputs_rel=INPUTS, instance=instance,
        )

    def _place(self, path: str) -> _Place:
        parts = safe_open.split_rel(path)
        if not parts:
            return _Place(self._workspace, "", None)
        head = parts[0]
        if any(part.startswith(".") for part in parts):
            raise safe_open.UnsafePath("A name that starts with a dot is not a workspace file.")
        if head not in (*KEPT_HEADS, INPUTS, OUTPUTS):
            raise safe_open.UnsafePath(
                f"{head!r} is not a workspace folder. Use agent-data/, inputs/ or outputs/."
            )
        rel = "/".join(parts)
        return _Place(self._workspace, rel, rel)

    async def _prepare(self, place: _Place) -> None:
        del place  # no thread folder and no run data to make

    async def _after_write(self, place: _Place, data: bytes, *, existed: bool) -> None:
        if place.store_rel is None:
            return
        from acb_skills.write_artifact import mirror_to_blob_store

        mime = mimetypes.guess_type(place.store_rel)[0] or "application/octet-stream"
        await mirror_to_blob_store(
            place.store_rel, data, mime_type=mime,
            action="modify" if existed else "create",
        )

    async def list_children(self, directory: str = "") -> list[FileStoreEntry]:
        place = self._place(directory)
        async with self._guard.hold():
            await asyncio.to_thread(self._refuse_foreign_skill, place)
            listed = await asyncio.to_thread(safe_open.list_dir, place.root, place.rel)
            entries = [(n, k) for n, k in (listed or []) if not n.startswith(".")]
            if not place.rel:
                # The root shows the three tool heads, and nothing else.
                heads = (*KEPT_HEADS, INPUTS, OUTPUTS)
                entries = [(n, k) for n, k in entries if k == "dir" and n in heads]
            elif place.store_rel == "agent-data/skills":
                entries = [
                    (n, k) for n, k in entries
                    if not self._foreign_skill(self._place(f"agent-data/skills/{n}/SKILL.md"))
                ]
        return [
            FileStoreEntry(
                name, FileStoreEntry.DIRECTORY if kind == "dir" else FileStoreEntry.FILE,
            )
            for name, kind in entries
        ]


class AppWorkspaceFileStore(TenantFileStore):
    """The store of app-builder's file tools on the MAF engine (WS-43h, §7.8).

    The working dir IS the app (``app.json``, ``index.html``, ``src/``,
    ``dist/``, ``inputs/``), so the map is FLAT over the whole dir. The
    ``app_builder`` container mounts the same dir at ``/workspace``, so a file
    tool and a command always see the same file. Every other rule of
    :class:`TenantFileStore` holds: the safe opener, the dir lock, the quota
    and ``decide()`` with the real host path.

    * Any part that starts with a dot is refused: ``.git`` (the App Workshop
      checkpoints), ``.cc-instance`` and every other hidden name. A link at
      any depth fails the call (the safe opener).
    * Nothing goes to the blob store, and no card is shown. The Copilot CLI
      wrote the disk only, and the App Workshop keeps an app through its own
      checkpoints. So a write here never adds an ``instance=''`` row (§21.15).
    * There are no skill folders and no thread folders.
    """

    def __init__(self, *, workspace: Path, guard: HostFileGuard, member: str = "") -> None:
        # An app dir has no store key (``read_run_binding`` with no instance),
        # and this map has no skill folders.
        super().__init__(
            workspace=workspace, outputs_rel=OUTPUTS, run_data=Path(workspace),
            guard=guard, member=member, inputs_rel=INPUTS, instance="",
        )

    def _place(self, path: str) -> _Place:
        parts = safe_open.split_rel(path)
        if any(part.startswith(".") for part in parts):
            raise safe_open.UnsafePath("A name that starts with a dot is not an app file.")
        # store_rel None: no blob-store mirror, no skill rule, no card.
        return _Place(self._workspace, "/".join(parts), None)

    async def _prepare(self, place: _Place) -> None:
        del place  # no thread folder and no run data to make

    async def list_children(self, directory: str = "") -> list[FileStoreEntry]:
        place = self._place(directory)
        async with self._guard.hold():
            listed = await asyncio.to_thread(safe_open.list_dir, place.root, place.rel)
        return [
            FileStoreEntry(
                name, FileStoreEntry.DIRECTORY if kind == "dir" else FileStoreEntry.FILE,
            )
            for name, kind in (listed or []) if not name.startswith(".")
        ]
