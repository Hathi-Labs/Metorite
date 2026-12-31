"""H-227 — a shared agent's uploads and S8 documents are thread-scoped (D12).

Spec ``project-docs/specs/maf_coding_engine.md`` §16.3 ("Uploads and S8
documents are thread-scoped") and ``project-docs/specs/projects_ai_chat.md``
§21.15 and §22. HANDOFF H-227.

Every session of a shared agent in one organization opens the same tenant
dir, ``state/<agent>/<slug of o:<org>>``. Before H-227:

* an S8 document that ``write_artifact`` wrote landed in the shared
  ``outputs/``, so any member of the org could read it from a session;
* an upload landed in ``inputs/<thread slug>/`` (H-229), but the workspace
  routes, ``TenantFileStore`` and the container still reached the
  ``inputs/`` folder of another thread.

Now ONE slug rule (``agent_paths.thread_slug``) names both folders of a
thread, and ONE rule (``agent_paths.is_other_thread_rel``) hides the folders
of another thread from every reader. A loose file, one in ``inputs/`` or
``outputs/`` but in no thread folder, comes from before the thread folders.
The routes serve it only to the session that the blob history shows wrote
those bytes (``workspace._session_wrote``).

Four halves:

* the pure rules, ``write_artifact`` and ``share_artifact``, with no database;
* ``TenantFileStore`` and the broker's mounts, on the fake Docker;
* the routes on the R8 database as the NOBYPASSRLS app role, with the real
  workspace router (``TENANT_LADDER_DATABASE_URL``);
* the ``sandbox_docker`` half, on the coding image, which
  ``.github/workflows/sandbox-docker.yml`` runs and which fails on a skip.

Mutations this suite catches (R7). The spec's table carries the counts.

* ``is_other_thread_rel`` checks ``outputs/`` only again;
* ``write_artifact`` drops ``_thread_scoped`` (the flat ``outputs/`` again);
* ``share_artifact`` drops ``_thread_scoped``, or shows a loose file;
* ``TenantFileStore`` maps ``inputs/`` to the shared ``inputs/`` again;
* ``projects_mounts`` drops the ``inputs/<thread slug>/`` cover, or makes it
  writable;
* the tree, file, history, delete, PUT or promote route drops its loose rule;
* ``_session_wrote`` ignores the session, or the sha256;
* the fault-in writes a loose file before the history check;
* ``_session_history`` reads the ``.cc-instance`` marker for the store key.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_h227_thread_scope.py -v -rs
"""
from __future__ import annotations

import asyncio
import importlib
import uuid
from pathlib import Path
from typing import Any

import pytest
from orchestrator import sandbox_broker as sb

from tests.unit._data_folder import files_below
from tests.unit._sandbox_broker_fakes import bound_run, configure_env, mounts_of
from tests.unit._sandbox_tools_fakes import (  # noqa: F401 — fixtures by name
    ORG_A,
    PA,
    new_thread,
    sandbox,
    short_tmp,
)

wa = importlib.import_module("acb_skills.write_artifact")


# ═════════════════════════ the pure rules ═══════════════════════════════════


def test_one_slug_rule_names_both_folders_of_a_thread() -> None:
    from acb_skills.agent_paths import (
        tenant_instance,
        thread_inputs_rel,
        thread_outputs_rel,
        thread_slug,
        upload_dir_rel,
    )

    t = new_thread()
    slug = thread_slug(t)
    assert thread_outputs_rel(t) == f"outputs/{slug}"
    assert thread_inputs_rel(t) == f"inputs/{slug}"
    assert upload_dir_rel(tenant_instance(ORG_A), t) == thread_inputs_rel(t)
    assert upload_dir_rel("u:alice@x.io", t) == "inputs", "a personal agent keeps inputs/"


def test_another_threads_upload_folder_is_another_chats() -> None:
    from acb_skills.agent_paths import is_loose_rel, is_other_thread_rel, thread_slug

    mine, other = thread_slug(new_thread()), thread_slug(new_thread())
    for head in ("inputs", "outputs"):
        assert is_other_thread_rel(f"{head}/{other}/x.docx", mine), head
        assert not is_other_thread_rel(f"{head}/{mine}/x.docx", mine), head
        assert is_loose_rel(f"{head}/x.docx"), head
        assert not is_loose_rel(f"{head}/{mine}/x.docx"), head
    # A member's own folder that only looks like a slug is loose, not a thread's.
    assert is_loose_rel("outputs/q3-20240101/x.md")
    assert not is_loose_rel("agent-data/NOTES.md") and not is_loose_rel("outputs")


def test_a_path_moves_into_the_threads_own_folder() -> None:
    from acb_skills.agent_paths import thread_scoped_rel, thread_slug

    t = new_thread()
    slug, other = thread_slug(t), thread_slug(new_thread())
    assert thread_scoped_rel("outputs/report.md", t) == f"outputs/{slug}/report.md"
    assert thread_scoped_rel("outputs/q2/report.md", t) == f"outputs/{slug}/q2/report.md"
    assert thread_scoped_rel("inputs/data.csv", t) == f"inputs/{slug}/data.csv"
    assert thread_scoped_rel("outputs", t) == f"outputs/{slug}"
    # Already in a thread folder: it stays, so the caller still refuses another's.
    assert thread_scoped_rel(f"outputs/{other}/x", t) == f"outputs/{other}/x"
    assert thread_scoped_rel("agent-data/NOTES.md", t) == "agent-data/NOTES.md"
    with pytest.raises(ValueError):
        thread_scoped_rel("outputs/x", "Thread With Spaces!")


def test_the_history_rule_needs_this_session_and_these_bytes() -> None:
    from gateway.routes.workspace import _session_wrote

    row = {"path": "outputs/plan.md", "session_id": "s-alice", "sha256": "a" * 64,
           "action": "create", "actor": "agent"}
    assert _session_wrote([row], "s-alice", "a" * 64)
    assert _session_wrote([{**row, "action": "modify", "actor": "user"}], "s-alice", "a" * 64)
    assert not _session_wrote([row], "s-bob", "a" * 64), "another session's row"
    assert not _session_wrote([row], "s-alice", "b" * 64), "other bytes at the path"
    assert not _session_wrote([{**row, "action": "delete"}], "s-alice", "a" * 64)
    assert not _session_wrote([], "s-alice", "a" * 64)


def test_ownership_never_moves_to_a_second_session() -> None:
    """PR #616 review, P1: a later write of another session (before H-227,
    a ``save_note`` on a colleague's loose file) makes that session no
    owner. The file then has no owner at all."""
    from gateway.routes.workspace import _session_wrote

    alice = {"path": "outputs/q3.md", "session_id": "s-alice", "sha256": "a" * 64,
             "action": "create", "created_at": "2026-10-01 09:00:00+00:00"}
    bob = {"path": "outputs/q3.md", "session_id": "s-bob", "sha256": "b" * 64,
           "action": "modify", "created_at": "2026-10-02 09:00:00.250000+00:00"}
    rows = [bob, alice]  # newest first, as file_history returns them
    assert not _session_wrote(rows, "s-bob", "b" * 64), "the later writer took the file"
    assert not _session_wrote(rows, "s-alice", "b" * 64), "these bytes are not Alice's"
    assert _session_wrote(rows, "s-alice", "a" * 64)
    # Alice's own later edit keeps the file hers.
    edit = {**alice, "sha256": "c" * 64, "action": "modify",
            "created_at": "2026-10-03 09:00:00+00:00"}
    assert _session_wrote([edit, alice], "s-alice", "c" * 64)


# ═════════════════════════ write_artifact and share_artifact ═══════════════


@pytest.fixture
def runs(monkeypatch: pytest.MonkeyPatch, short_tmp: Path) -> dict[str, list]:  # noqa: F811
    """A scratch clone root, and the blob mirror and the card recorded."""
    configure_env(monkeypatch, short_tmp)
    seen: dict[str, list] = {"mirrored": [], "cards": []}

    async def mirror(rel: str, data: bytes, **kw: Any) -> None:
        seen["mirrored"].append(rel)
        seen.setdefault("actors", []).append(kw.get("actor", "agent"))

    async def notify(*, artifact: dict, **_kw: Any) -> None:
        seen["cards"].append(artifact["path"])

    monkeypatch.setattr(wa, "mirror_to_blob_store", mirror)
    monkeypatch.setattr(wa, "_notify", notify)
    return seen


async def _write(path: str, body: str = "BODY", **kw: Any) -> dict:
    out = await wa.write_artifact(path, body, **kw)
    rest = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
    await asyncio.gather(*rest, return_exceptions=True)
    return out


async def test_an_s8_document_of_a_shared_agent_lands_in_the_thread_folder(runs) -> None:
    from acb_skills.agent_paths import thread_slug

    t = new_thread()
    slug = thread_slug(t)
    with bound_run(ORG_A, agent=PA, thread=t) as ws:
        doc = await _write("report.md", "# The plan")
        data = await _write("inputs/data.csv", "a,b")
    assert doc["path"] == f"outputs/{slug}/report.md"
    assert doc["download_url"] == f"/api/agent/workspace/{t}/file?path=outputs/{slug}/report.md"
    assert (ws / doc["path"]).read_text(encoding="utf-8") == "# The plan"
    assert not (ws / "outputs" / "report.md").exists(), "the shared outputs/ again"
    assert data["path"] == f"inputs/{slug}/data.csv"
    # The card and the blob row carry the same path as the link.
    assert runs["cards"] == [doc["path"], data["path"]]
    assert runs["mirrored"] == [doc["path"], data["path"]]


async def test_a_document_with_no_thread_folder_writes_nothing(runs) -> None:
    with bound_run(ORG_A, agent=PA, thread="Thread With Spaces!") as ws:
        out = await _write("report.md")
    # A client sends a thread id shaped like a batch thread, "<agent>:<run id>".
    # Only the executor's own flag makes a batch run, so this run writes nothing.
    with bound_run(ORG_A, agent=PA, thread=f"{PA}:{uuid.uuid4()}"):
        batch = await _write("report.md")
    with bound_run(ORG_A, agent=PA, thread=new_thread()):
        bare = await _write("outputs")
    assert "no thread folder" in out.get("error", ""), out
    assert "no thread folder" in batch.get("error", ""), batch
    assert "names no file" in bare.get("error", ""), bare
    assert not [p for p in files_below(ws) if p.name != ".cc-instance"]
    assert runs["cards"] == [] and runs["mirrored"] == []


async def test_a_personal_agent_writes_where_it_always_did(runs) -> None:
    from acb_skills.agent_paths import ensure_state_dir

    key = "u:alice@example.com"
    ws = ensure_state_dir(PA, key)
    with bound_run(ORG_A, agent=PA, thread=new_thread(), instance=key, workspace=str(ws)):
        doc = await _write("report.md")
        shared = await wa.share_artifact("outputs")
    assert doc["path"] == "outputs/report.md"
    assert [a["path"] for a in shared["artifacts"]] == ["outputs/report.md"]


async def test_share_artifact_shows_only_this_chats_folders(runs) -> None:
    from acb_skills.agent_paths import thread_slug

    t = new_thread()
    slug, other = thread_slug(t), thread_slug(new_thread())
    with bound_run(ORG_A, agent=PA, thread=t) as ws:
        for rel, body in (
            ("outputs/old-plan.md", "A COLLEAGUE'S OLD DOC"),
            (f"outputs/{other}/theirs.md", "ANOTHER THREAD"),
            ("inputs/old-upload.txt", "AN OLD UPLOAD"),
            (f"inputs/{other}/brief.txt", "A COLLEAGUE'S UPLOAD"),
            (f"outputs/{slug}/mine.md", "MINE"),
            (f"inputs/{slug}/attached.txt", "ATTACHED HERE"),
        ):
            (ws / rel).parent.mkdir(parents=True, exist_ok=True)
            (ws / rel).write_text(body, encoding="utf-8")
        outputs = await wa.share_artifact("outputs")
        everything = await wa.share_artifact(".")
        loose = await wa.share_artifact("outputs/old-plan.md")
    assert [a["path"] for a in outputs["artifacts"]] == [f"outputs/{slug}/mine.md"]
    shown = {a["path"] for a in everything["artifacts"]}
    assert {f"outputs/{slug}/mine.md", f"inputs/{slug}/attached.txt"} <= shown, shown
    assert not shown & {"outputs/old-plan.md", f"outputs/{other}/theirs.md",
                        "inputs/old-upload.txt", f"inputs/{other}/brief.txt"}, shown
    assert loose["artifacts"] == [] and "File not found" in loose["error"]


async def test_save_note_and_recall_notes_keep_to_the_thread(runs) -> None:
    """PR #616 review, P1: in a tenant dir the notes tools read ``inputs/``
    and ``outputs/`` as this chat's own folders. A colleague's loose file
    and the folder of another chat are out of reach. ``agent-data/NOTES.md``
    stays where it was."""
    from acb_skills.agent_paths import thread_slug
    from acb_skills.note_tools import recall_notes, save_note

    t = new_thread()
    mine, other = thread_slug(t), thread_slug(new_thread())
    secret = "Salary bands: confidential"
    with bound_run(ORG_A, agent=PA, thread=t, member="bob@example.com") as ws:
        for rel in ("outputs/q3-board-pack.md", f"outputs/{other}/plan.md",
                    f"inputs/{other}/brief.txt"):
            (ws / rel).parent.mkdir(parents=True, exist_ok=True)
            (ws / rel).write_text(secret, encoding="utf-8")
        saved = await save_note("outputs/q3-board-pack.md", "planted by bob")
        read = await recall_notes("outputs/q3-board-pack.md")
        refused = [await recall_notes(f"outputs/{other}/plan.md"),
                   await recall_notes(f"inputs/{other}/brief.txt"),
                   await save_note(f"outputs/{other}/plan.md", "x"),
                   await save_note("outputs", "x")]
        notes = await save_note("NOTES.md", "a fact")
        rest = [x for x in asyncio.all_tasks() if x is not asyncio.current_task()]
        await asyncio.gather(*rest, return_exceptions=True)
    assert saved == f"Saved to outputs/{mine}/q3-board-pack.md", saved
    assert (ws / "outputs" / "q3-board-pack.md").read_text(encoding="utf-8") == secret
    assert "planted by bob" in read and secret not in read
    assert all(r.startswith("Refused") and secret not in r for r in refused), refused
    assert notes == "Saved to agent-data/NOTES.md"
    assert runs["mirrored"] == [f"outputs/{mine}/q3-board-pack.md", "agent-data/NOTES.md"]


async def test_a_personal_agent_keeps_its_flat_notes(runs) -> None:
    from acb_skills.agent_paths import ensure_state_dir
    from acb_skills.note_tools import recall_notes, save_note

    key = "u:alice@example.com"
    ws = ensure_state_dir(PA, key)
    with bound_run(ORG_A, agent=PA, thread=new_thread(), instance=key, workspace=str(ws)):
        assert await save_note("outputs/notes.md", "mine") == "Saved to outputs/notes.md"
        assert "mine" in await recall_notes("outputs/notes.md")


async def test_a_planted_link_never_shows_another_chats_file(runs) -> None:
    """PR #616 review, P3: a run can plant a link in its own folder. A
    directory share checks the real path, and it skips a link, so the name
    and the size of a file of another chat never show."""
    import os

    from acb_skills.agent_paths import thread_slug

    t = new_thread()
    mine, other = thread_slug(t), thread_slug(new_thread())
    with bound_run(ORG_A, agent=PA, thread=t) as ws:
        (ws / "outputs" / other).mkdir(parents=True)
        theirs = ws / "outputs" / other / "salaries-2026.xlsx"
        theirs.write_bytes(b"x" * 4321)
        (ws / "outputs" / mine / "sub").mkdir(parents=True)
        (ws / "outputs" / mine / "mine.md").write_text("MINE", encoding="utf-8")
        try:
            os.symlink(theirs, ws / "outputs" / mine / "alias.xlsx")
            os.symlink(ws / "outputs" / other, ws / "outputs" / mine / "sub" / "dir",
                       target_is_directory=True)
        except OSError as exc:  # pragma: no cover - CI is Linux
            pytest.skip(f"no symlink here: {exc}")
        shared = await wa.share_artifact("outputs")
    shown = shared["artifacts"]
    assert [a["path"] for a in shown] == [f"outputs/{mine}/mine.md"], shown
    assert all(a["size"] != 4321 and "salaries" not in a["name"] for a in shown)


# ═════════════════════════ batch documents (the H-227 decision) ════════════


def test_only_the_executor_makes_a_batch_run(disk, wiring) -> None:  # noqa: F811
    """A run with no chat and no parent run is a batch run, and only the
    executor knows that: it minted the thread. A thread id that a client
    sends never makes one, also one shaped ``<agent>:<run id>``. A run under
    a parent run (a delegation) is no batch run either."""
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context
    from orchestrator import executor

    def batch_flag(**kw: Any) -> Any:
        asyncio.run(executor.run_agent(_S, {"message": "hi"}, organization_id="org-b", **kw))
        return wiring["context"].get("batch_thread")

    assert batch_flag(run_id="r-1") is True
    assert batch_flag(run_id="r-2", thread_id=str(uuid.uuid4())) is False
    assert batch_flag(run_id="r-3", thread_id=f"{_S}:r-3") is False, "a forged batch id"

    async def _nested() -> Any:
        with artifact_context_scope():
            bind_artifact_context(session_id="parent-chat", agent_name="other")
            await executor.run_agent(_S, {"message": "hi"}, run_id="r-4", organization_id="org-b")
        return wiring["context"].get("batch_thread")

    assert asyncio.run(_nested()) is False, "a delegated run of a chat"


async def test_a_batch_run_writes_the_flat_folder_and_replaces_nothing(runs) -> None:
    from acb_skills.write_artifact import derive_artifact_context

    run = f"r-{uuid.uuid4().hex[:6]}"
    with bound_run(ORG_A, agent=PA, thread=f"{PA}:{run}") as ws:
        derive_artifact_context(batch_thread=True, run_id=run)
        (ws / "outputs").mkdir(exist_ok=True)
        (ws / "outputs" / "q3.md").write_text("A MEMBER'S LOOSE FILE", encoding="utf-8")
        doc = await _write("weekly.md", "THE WEEK")
        again = await _write("q3.md", "BATCH", overwrite=True)
    assert doc["path"] == "outputs/weekly.md", doc
    assert again["path"] == "outputs/q3 (1).md", again
    assert (ws / "outputs" / "q3.md").read_text(encoding="utf-8") == "A MEMBER'S LOOSE FILE"
    assert runs["mirrored"] == ["outputs/weekly.md", "outputs/q3 (1).md"]
    assert runs["actors"] == ["batch", "batch"]


async def test_a_batch_run_never_takes_a_name_the_store_still_holds(runs, monkeypatch) -> None:
    """Fix round 2: a member's loose file can be missing on disk and kept in
    the store (the fault-in state). A batch run takes no name that the
    history still holds, so the member's link keeps its bytes."""
    import acb_memory
    from acb_skills.write_artifact import derive_artifact_context

    async def history(agent, path=None, limit=200, **_kw):
        if path == "outputs/q3.md":
            return [{"path": path, "action": "create", "session_id": "s-alice", "sha256": "a" * 64}]
        return []

    monkeypatch.setattr(acb_memory, "file_history", history)
    run = f"r-{uuid.uuid4().hex[:6]}"
    with bound_run(ORG_A, agent=PA, thread=f"{PA}:{run}") as ws:
        derive_artifact_context(batch_thread=True, run_id=run)
        doc = await _write("q3.md", "BATCH")
    assert doc["path"] == "outputs/q3 (1).md", doc
    assert not (ws / "outputs" / "q3.md").exists(), "the batch bytes took the member's name"


async def test_two_batch_runs_never_write_one_name(runs, monkeypatch) -> None:
    """Fix round 2: the name is taken by one exclusive create. A second batch
    run that wins the name between the check and the write keeps its bytes."""
    wa_mod = importlib.import_module("acb_skills.write_artifact")
    from acb_skills.write_artifact import derive_artifact_context

    run = f"r-{uuid.uuid4().hex[:6]}"
    with bound_run(ORG_A, agent=PA, thread=f"{PA}:{run}") as ws:
        derive_artifact_context(batch_thread=True, run_id=run)
        (ws / "outputs").mkdir(exist_ok=True)

        async def racer(rel: str, _ctx: Any) -> bool:
            if rel == "outputs/weekly.md":  # the other run takes it right now
                (ws / rel).write_text("THE OTHER RUN", encoding="utf-8")
            return False

        monkeypatch.setattr(wa_mod, "_path_has_history", racer)
        doc = await _write("weekly.md", "THIS RUN")
    assert doc["path"] == "outputs/weekly (1).md", doc
    assert (ws / "outputs" / "weekly.md").read_text(encoding="utf-8") == "THE OTHER RUN"
    assert (ws / "outputs" / "weekly (1).md").read_text(encoding="utf-8") == "THIS RUN"


def test_a_batch_row_needs_both_marks() -> None:
    """A batch row needs the actor ``batch`` AND a session that ends with its
    own run id, the thread that the executor mints. Either mark alone is no
    batch row, so neither a forged actor nor a chat id shaped like a batch
    thread opens a file to the organization."""
    from gateway.routes.workspace import _batch_readable, _is_batch_row

    row = {"path": "outputs/w.md", "session_id": "projects-assistant:r-9", "run_id": "r-9",
           "actor": "batch", "action": "create", "sha256": "a" * 64,
           "created_at": "2026-10-04 09:00:00+00:00"}
    assert _is_batch_row(row) and _batch_readable([row], "a" * 64)
    assert not _batch_readable([row], "b" * 64), "other bytes at the path"
    for change in ({"session_id": "chat-123"}, {"run_id": "r-8"}, {"run_id": None},
                   {"actor": "agent"}, {"actor": "user"}):
        assert not _is_batch_row({**row, **change}), change
        assert not _batch_readable([{**row, **change}], "a" * 64), change


def test_an_older_batch_row_is_told_by_its_exact_session() -> None:
    """Fix round 3 of PR #616. Before H-227 the executor wrote a batch
    document with the actor ``agent``, and the session of the thread it
    minted, ``<agent>:<run id>``. Only that exact form is a batch row: the
    row's own agent, a colon, the row's own run id."""
    from gateway.routes.workspace import _batch_readable, _is_batch_row

    row = {"path": "outputs/w.md", "session_id": "projects-assistant:r-9", "run_id": "r-9",
           "agent": "projects-assistant", "actor": "agent", "action": "create",
           "sha256": "a" * 64, "created_at": "2026-10-04 09:00:00+00:00"}
    assert _is_batch_row(row) and _batch_readable([row], "a" * 64)
    for change in ({"session_id": "x-projects-assistant:r-9"}, {"session_id": "other-agent:r-9"},
                   {"agent": "other-agent"}, {"agent": None}, {"run_id": "r-8"},
                   {"run_id": None}, {"actor": "user"}):
        assert not _is_batch_row({**row, **change}), change


def test_a_new_chat_id_with_a_colon_is_refused_before_any_purge(monkeypatch) -> None:
    """Fix round 3 of PR #616. A new chat refuses a run's id (400) before the
    purge runs, and a failed purge refuses the new chat (503)."""
    from fastapi import HTTPException
    from gateway.routes import chat, workspace

    calls: list[str] = []

    async def purge(sid: str, _org: Any, **_k: Any) -> None:
        calls.append(sid)

    monkeypatch.setattr(workspace, "purge_thread_files", purge)
    for bad in ("projects-assistant:r-1", "email-chat:a@b.c:k", ":"):
        with pytest.raises(HTTPException) as refused:
            asyncio.run(chat.prepare_new_session(bad, ORG_A))
        assert refused.value.status_code == 400 and calls == [], bad
    good = str(uuid.uuid4())
    asyncio.run(chat.prepare_new_session(good, ORG_A))
    assert calls == [good]

    async def broken(*_a: Any, **_k: Any) -> None:
        raise workspace.ThreadPurgeFailed("the database is gone")

    monkeypatch.setattr(workspace, "purge_thread_files", broken)
    with pytest.raises(HTTPException) as refused:
        asyncio.run(chat.prepare_new_session(good, ORG_A))
    assert refused.value.status_code == 503


def test_a_run_prepares_a_thread_with_no_row_or_no_room(monkeypatch) -> None:
    """The run doors open a new chat when the room lookup found no row. A room
    that exists, or a lookup that failed, is never purged. H-242 step 1: a
    room of ``None`` is "not new" ONLY for the internal caller. For any other
    caller, the locked step itself checks for the row (``chat.open_new_session``)."""
    from types import SimpleNamespace

    from acb_auth.access import SERVICE_ACCESS
    from acb_auth.roles import UserContext, UserRole
    from gateway.routes import agent, chat

    calls: list[str] = []

    async def open_new(sid: str, _org: Any, *, insert: Any) -> bool:
        assert callable(insert)
        calls.append(sid)
        return True

    monkeypatch.setattr(chat, "open_new_session", open_new)
    member = UserContext(email="m@a.test", role=UserRole.EMPLOYEE, organization_id=ORG_A)
    nobody = UserContext(email=None, role=UserRole.EMPLOYEE, organization_id=ORG_A)
    service = UserContext(email="", role=UserRole.AGENT, access=SERVICE_ACCESS)
    new = SimpleNamespace(unknown_session=True, resolve_failed=False)
    for room in (SimpleNamespace(unknown_session=False, resolve_failed=False),
                 SimpleNamespace(unknown_session=True, resolve_failed=True)):
        asyncio.run(agent._prepare_if_new_thread(room, "t-1", ORG_A, member, "x"))
    asyncio.run(agent._prepare_if_new_thread(new, "", ORG_A, member, "x"))
    asyncio.run(agent._prepare_if_new_thread(None, "t-1", ORG_A, service, "x"))
    assert calls == []
    asyncio.run(agent._prepare_if_new_thread(new, "t-1", ORG_A, member, "x"))
    asyncio.run(agent._prepare_if_new_thread(None, "t-2", ORG_A, member, "x"))
    asyncio.run(agent._prepare_if_new_thread(None, "t-3", ORG_A, nobody, "x"))
    assert calls == ["t-1", "t-2", "t-3"], calls


class _Result:
    rowcount = 0

    def fetchall(self) -> list:
        return []

    def first(self) -> None:
        return None


class _Session:
    """A stand-in for a bound sync session. It records each statement."""

    def __init__(self, log: list) -> None:
        self.log = log

    def execute(self, stmt: Any, params: Any = None) -> _Result:
        self.log.append(("sql", " ".join(str(stmt).split()), dict(params or {})))
        return _Result()

    def commit(self) -> None:
        self.log.append(("commit",))


def _fake_step(monkeypatch: pytest.MonkeyPatch, *, exists: bool) -> list:
    """Wire ``chat.open_new_session`` to fakes: the tenant session, the row
    check and the purge. Returns the log of what ran, in order."""
    import contextlib

    import acb_graph
    from gateway.routes import chat, workspace

    log: list = []

    @contextlib.contextmanager
    def tenant_session(org: Any) -> Any:
        log.append(("begin", org))
        try:
            yield _Session(log)
        except BaseException:
            log.append(("rollback",))
            raise
        log.append(("end-commit",))

    def check(s: Any, sid: str) -> bool:
        log.append(("check", sid))
        return exists

    async def purge(sid: str, org: Any, **kw: Any) -> None:
        log.append(("purge", sid, kw.get("db")))

    monkeypatch.setattr(acb_graph, "tenant_session", tenant_session)
    monkeypatch.setattr(chat, "_refuse_if_elsewhere", check)
    monkeypatch.setattr(workspace, "purge_thread_files", purge)
    return log


def test_the_new_chat_step_locks_checks_purges_and_inserts_in_one_transaction(
    monkeypatch,
) -> None:
    """H-242 step 3, with no database. ``open_new_session`` takes the lock of
    the id, checks for the row, purges in the SAME session, and inserts, all
    before the one commit. The R8 race test proves the lock on Postgres."""
    from gateway.routes import chat

    log = _fake_step(monkeypatch, exists=False)
    made = asyncio.run(chat.open_new_session(
        "c-1", ORG_A, insert=lambda s: log.append(("insert", s))))
    assert made is True
    kinds = [e[0] if e[0] != "sql" else e[1].split("(")[0] for e in log]
    assert kinds == ["begin", "SELECT set_config", "SELECT pg_advisory_xact_lock",
                     "check", "purge", "insert", "end-commit"], log
    assert "hashtextextended('chat_new:' || :id, 0)" in log[2][1]
    assert log[2][2] == {"id": "c-1"}
    # The key has its own prefix, so no chat id can take the lock of another
    # feature, such as ``package_install:<org id>`` of the package host.
    assert "'chat_new:' ||" in log[2][1]
    session = log[-2][1]
    assert log[4][2] is session, "the purge ran in another session"


def test_the_new_chat_step_purges_nothing_when_the_row_exists(monkeypatch) -> None:
    """The door that comes second finds the row under the lock. It purges
    nothing, inserts nothing, and answers False."""
    from gateway.routes import chat

    log = _fake_step(monkeypatch, exists=True)
    made = asyncio.run(chat.open_new_session(
        "c-1", ORG_A, insert=lambda s: log.append(("insert", s))))
    assert made is False
    assert not [e for e in log if e[0] in ("purge", "insert")], log


@pytest.mark.parametrize(("sid", "status"), [("a:b", 400), ("c-1", 503)])
def test_a_refused_new_chat_step_rolls_back(monkeypatch, sid, status) -> None:
    """A colon id answers 400. A failed insert answers 503. Either way the
    transaction rolls back, so no row and no lock stay."""
    from fastapi import HTTPException
    from gateway.routes import chat

    log = _fake_step(monkeypatch, exists=False)

    def broken(_s: Any) -> None:
        raise RuntimeError("the insert failed")

    with pytest.raises(HTTPException) as refused:
        asyncio.run(chat.open_new_session(sid, ORG_A, insert=broken))
    assert refused.value.status_code == status
    assert log[-1] == ("rollback",), log


def test_the_store_runs_in_the_callers_session_and_never_commits_it(monkeypatch) -> None:
    """H-242 step 3: with ``db=`` the purge reads and deletes in the caller's
    session, opens none of its own, and leaves the commit to the caller."""
    import acb_graph
    import acb_memory.blob_store as bs

    def no_session(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the store opened its own session")

    monkeypatch.setattr(acb_graph, "tenant_session", no_session)
    log: list = []
    db = _Session(log)
    assert bs._sync_session_paths("c-1", "o:x", ORG_A, db) == []
    assert bs._sync_history("a", "outputs/x", 10, "o:x", ORG_A, None, False, db) == []
    bs._sync_purge("o:x", ORG_A, prefixes=("outputs/s/",), paths=(("a", "outputs/x"),),
                   session_id="c-1", db=db)
    assert log and ("commit",) not in log, log


def test_the_purge_takes_a_file_the_chat_began_whoever_wrote_last(monkeypatch, tmp_path) -> None:
    """H-242 step 2, with no database. The chat began a loose file, and Bob's
    session wrote its newest bytes. The purge deletes the file on disk and
    names its path to the store, so every row at the path goes. A file that
    another session began stays. The R8 test runs the same case on Postgres."""
    import acb_memory
    from gateway.routes import workspace

    ws = tmp_path / _S / "o-x"
    (ws / "outputs").mkdir(parents=True)
    for name in ("rw.md", "bobs.md"):
        (ws / "outputs" / name).write_bytes(b"ALICE + BOB")
    history = {
        "outputs/rw.md": [
            {"session_id": "c-1", "action": "create", "created_at": "2026-11-22 09:00:00+00:00"},
            {"session_id": "s-bob", "action": "modify", "created_at": "2026-11-22 09:05:00+00:00"},
        ],
        "outputs/bobs.md": [
            {"session_id": "s-bob", "action": "create", "created_at": "2026-11-22 09:00:00+00:00"},
            {"session_id": "c-1", "action": "modify", "created_at": "2026-11-22 09:05:00+00:00"},
        ],
    }
    sent: dict[str, Any] = {}

    async def session_paths(*_a: Any, **_k: Any) -> list:
        return [(_S, p) for p in history]

    async def file_history(_agent: str, path: str, *_a: Any, instance: str = "", **_k: Any) -> list:
        return history[path] if instance else []

    async def purge_files(**kw: Any) -> int:
        sent.update(kw)
        return 0

    monkeypatch.setattr(acb_memory, "session_paths", session_paths)
    monkeypatch.setattr(acb_memory, "file_history", file_history)
    monkeypatch.setattr(acb_memory, "purge_files", purge_files)
    monkeypatch.setattr(workspace, "_tenant_dirs", lambda _org: [ws])
    asyncio.run(workspace.purge_thread_files("c-1", ORG_A))
    assert not (ws / "outputs" / "rw.md").exists(), "the purge kept a file that the chat began"
    assert (_S, "outputs/rw.md") in sent["paths"], sent
    assert (ws / "outputs" / "bobs.md").exists(), "the purge took a file that Bob began"
    assert (_S, "outputs/bobs.md") not in sent["paths"], sent


@pytest.mark.parametrize("door", ["sync", "async"])
def test_both_run_doors_with_no_stream_call_the_guard(monkeypatch, door) -> None:
    """``POST /agent/run`` and ``/agent/run/async`` call ``_guard_run_thread``
    before any run, with the client's thread id."""
    from acb_auth import UserContext
    from acb_auth.roles import UserRole
    from fastapi import BackgroundTasks, HTTPException
    from gateway.routes import agent

    seen: list[Any] = []

    async def guard(_user: Any, thread_id: Any, *_a: Any) -> None:
        seen.append(thread_id)
        raise HTTPException(status_code=418, detail="guarded")

    async def allowed(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(agent, "_guard_run_thread", guard)
    monkeypatch.setattr(agent, "_resolve_agent_for_run", lambda *_a, **_k: "projects-assistant")
    monkeypatch.setattr(agent, "assert_can_run_agent_in_session", allowed)
    user = UserContext(email="bob@example.com", role=UserRole.EMPLOYEE, organization_id=ORG_A)
    req = agent.AgentRunRequest(agent="projects-assistant", payload={"message": "hi"},
                                thread_id="t-alice")
    call = (agent.run_agent_sync(req, user) if door == "sync"
            else agent.run_agent_async(req, BackgroundTasks(), user))
    with pytest.raises(HTTPException) as refused:
        asyncio.run(call)
    assert refused.value.status_code == 418 and seen == ["t-alice"]


def test_a_path_form_that_folds_onto_another_name_is_refused() -> None:
    from gateway.routes.workspace import _odd_name_form

    for rel in ("INPUTS/t-1a2b3c4d/x.docx", "Outputs/x.md", "outputs/t-1a2b3c4d./x",
                "inputs/t-1a2b3c4d /x", "agent-data/notes.md.", "outputs/x.md "):
        assert _odd_name_form(rel), rel
    for rel in ("inputs/t-1a2b3c4d/x.docx", "outputs/x.md", "agent-data/NOTES.md", "Docs/x.md"):
        assert not _odd_name_form(rel), rel


# ═════════════════════════ the file store and the mounts ═══════════════════


def _store(box: Any, b: sb.RunBinding, *, inputs: bool = True) -> Any:
    from acb_skills import sandbox_tools as st
    from acb_skills.tenant_file_store import TenantFileStore

    return TenantFileStore(
        workspace=b.workspace, outputs_rel=b.outputs_rel, run_data=b.run_data,
        guard=st._BrokerGuard(box.broker, b), member="member@example.com",
        instance=b.instance, **({"inputs_rel": b.inputs_rel} if inputs else {}),
    )


@pytest.mark.parametrize("inputs", [True, False], ids=["from-binding", "derived"])
async def test_the_file_tools_see_only_this_threads_uploads(sandbox, inputs) -> None:  # noqa: F811
    from acb_skills import safe_open
    from acb_skills.agent_paths import thread_slug

    t, other = new_thread(), thread_slug(new_thread())
    with bound_run(ORG_A, agent=PA, thread=t) as ws:
        b = sb.read_run_binding()
        for rel, body in ((f"inputs/{thread_slug(t)}/mine.txt", "MINE"),
                          (f"inputs/{other}/alice.txt", "ALICE UPLOAD"),
                          ("inputs/flat.txt", "AN OLD UPLOAD")):
            (ws / rel).parent.mkdir(parents=True, exist_ok=True)
            (ws / rel).write_text(body, encoding="utf-8")
        store = _store(sandbox, b, inputs=inputs)
        assert await store.read("inputs/mine.txt") == "MINE"
        with pytest.raises(safe_open.UnsafePath):
            await store.read(f"inputs/{other}/alice.txt")
        assert await store.read("inputs/flat.txt") is None
        assert [e.name for e in await store.list_children("inputs")] == ["mine.txt"]
        await store.write("inputs/new.txt", "NEW")
        # The upload message names inputs/<thread slug>/x, and the model copies
        # it (the PR #616 verifier). The own slug names the same file.
        mine = thread_slug(t)
        assert await store.read(f"inputs/{mine}/mine.txt") == "MINE"
        assert sorted(e.name for e in await store.list_children(f"inputs/{mine}")) == [
            "mine.txt", "new.txt",
        ]
        assert sorted(e.name for e in await store.list_children("inputs")) == [
            "mine.txt", "new.txt",
        ], "the alias mountpoint shows as a folder"
        await store.write(f"outputs/{mine}/chart.svg", "<svg/>")
        assert await store.read("outputs/chart.svg") == "<svg/>"
    assert (ws / b.inputs_rel / "new.txt").read_text(encoding="utf-8") == "NEW"
    assert (ws / b.outputs_rel / "chart.svg").is_file()
    assert not (ws / b.outputs_rel / mine / "chart.svg").exists()
    assert not (ws / "inputs" / "new.txt").exists()
    assert (f"{b.inputs_rel}/new.txt", b"NEW") in sandbox.mirrored
    assert sandbox.cards == [f"{b.outputs_rel}/chart.svg"], "only the output is a card"


async def test_a_projects_container_mounts_only_its_own_uploads_read_only(sandbox) -> None:  # noqa: F811
    t1, t2 = new_thread(), new_thread()
    for t in (t1, t2):
        with bound_run(ORG_A, agent=PA, thread=t):
            await sandbox.broker.acquire()
    with bound_run(ORG_A, agent=PA, thread=t1):
        b1 = sb.read_run_binding()
    with bound_run(ORG_A, agent=PA, thread=t2):
        b2 = sb.read_run_binding()
    run1, run2 = (mounts_of(r) for r in sandbox.docker.runs())
    assert f"type=bind,source={b1.workspace / b1.inputs_rel},target=/workspace/inputs,readonly" in run1
    assert f"type=bind,source={b2.workspace / b2.inputs_rel},target=/workspace/inputs,readonly" in run2
    assert str(b1.workspace / b1.inputs_rel) not in " ".join(run2)
    assert not any(f"source={b1.workspace / 'inputs'}," in m for m in run1 + run2), (
        "the shared inputs/ is never a mount source"
    )
    assert (b1.workspace / b1.inputs_rel).is_dir(), "the host made no folder, so Docker would"
    # The alias of each folder at its own slug (the PR #616 verifier): the
    # message path inputs/<thread slug>/x reaches the file in a command too.
    s1 = b1.thread_slug
    assert f"type=bind,source={b1.workspace / b1.inputs_rel},target=/workspace/inputs/{s1},readonly" in run1
    assert f"type=bind,source={b1.workspace / b1.outputs_rel},target=/workspace/outputs/{s1}" in run1
    assert (b1.workspace / b1.inputs_rel / s1).is_dir() and (b1.workspace / b1.outputs_rel / s1).is_dir()
    assert not any(f"/workspace/inputs/{b2.thread_slug}" in m for m in run1)


async def test_another_target_gets_no_upload_cover(sandbox, monkeypatch) -> None:  # noqa: F811
    sandbox.set_scope(monkeypatch, "code_task:*")
    with bound_run(ORG_A, agent="agent-x", thread=new_thread()):
        await sandbox.broker.acquire()
    assert not any("/workspace/inputs" in m for m in mounts_of(sandbox.docker.runs()[0]))


# ═════════════════════════ the routes (R8) ══════════════════════════════════

# Task 4831: a run door reads the live run of a thread with no row from Redis
# (`rooms.refuse_run_of_another_org`), and it answers 503 when Redis does not
# answer. So each case below that sends a run door on such a thread gets an
# empty relay, which reads "no live run".
from tests.unit.test_chat_deploy_recovery import fake_redis  # noqa: E402,F401
from tests.unit.test_chat_write_under_rls import (  # noqa: E402,F401 — fixtures by name
    _ALICE,
    _BOB,
    _CAROL,
    _user,
    async_app_db,
    graph_as_app,
    members,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: E402,F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_h201_readers_under_rls import _seed_session  # noqa: E402
from tests.unit.test_h201_tenant_workdirs import (  # noqa: E402,F401 — fixtures by name
    _P,
    _S,
    _client,
    _rows,
    _run_write,
    _tenant_dir,
    disk,
    wiring,
)


def _files(client: Any, sid: str) -> set[str]:
    return {f["path"] for f in client.get(f"/agent/workspace/{sid}").json()["files"]}


def _history(client: Any, sid: str, path: str | None = None) -> list[dict]:
    params = {"path": path} if path else {}
    return client.get(f"/agent/workspace/{sid}/history", params=params).json()["history"]


def _absent_for(client: Any, sid: str, path: str) -> None:
    """*path* is absent for *client*'s session through every route."""
    base = f"/agent/workspace/{sid}"
    assert path not in _files(client, sid), path
    assert client.get(f"{base}/file", params={"path": path}).status_code == 404, path
    assert _history(client, sid, path) == [], path
    assert not any(h["path"] == path for h in _history(client, sid)), path
    assert client.delete(f"{base}/file", params={"path": path}).status_code == 404, path
    assert client.put(f"{base}/file", params={"path": path},
                      json={"content": "OVERWRITTEN"}).status_code == 404, path
    if path.startswith("inputs/"):
        assert client.post(f"{base}/promote", json={"path": path}).status_code == 404, path


def _seed_blob(org: str, path: str, data: bytes, *, session_id: str, actor: str,
               instance: str | None = None, run_id: str | None = None) -> None:
    from acb_memory import put_file
    from acb_skills.agent_paths import tenant_instance

    meta = asyncio.run(put_file(
        _S, path, data, action="create", session_id=session_id, actor=actor,
        instance=tenant_instance(org) if instance is None else instance,
        organization_id=org, run_id=run_id,
    ))
    assert meta is not None, path


@_DB_GATE
def test_alices_upload_and_document_are_invisible_to_bob(graph_as_app, disk) -> None:  # noqa: F811
    from acb_skills.agent_paths import thread_slug

    a, b = graph_as_app.org_a, graph_as_app.org_b
    sa = _seed_session(graph_as_app, a, _ALICE, None, agent=_S)
    sbob = _seed_session(graph_as_app, a, _BOB, None, agent=_S)
    sc = _seed_session(graph_as_app, b, _CAROL, None, agent=_S)
    alice, bob, carol = (_client(_user(e, o)) for e, o in ((_ALICE, a), (_BOB, a), (_CAROL, b)))
    slug = thread_slug(sa)

    # Alice attaches a file, and her run writes an S8 document.
    name = f"brief-{uuid.uuid4().hex[:6]}.txt"
    up = alice.post(f"/agent/workspace/{sa}/upload", files={"files": (name, b"ALICE UPLOAD")})
    assert up.status_code == 200, up.text
    upload = up.json()[0]["path"]
    res, _ws, _key = _run_write(disk, a, sa, f"plan-{uuid.uuid4().hex[:6]}.md", "ALICE PLAN")
    doc = res["path"]
    assert upload == f"inputs/{slug}/{name}" and doc.startswith(f"outputs/{slug}/")
    assert res["download_url"] == f"/api/agent/workspace/{sa}/file?path={doc}"

    # Alice lists and reads both, and the card's link opens.
    assert {upload, doc} <= _files(alice, sa)
    # The empty dir of the alias mount (sandbox_broker.projects_mounts) is no
    # file of the chat, and the tree lists only files.
    alias = _tenant_dir(a) / "outputs" / slug / slug
    if len(str(alias)) < 240:  # the 260-character limit of a Windows dev box
        alias.mkdir(parents=True, exist_ok=True)
        assert not any(f"{slug}/{slug}" in p for p in _files(alice, sa))
    assert alice.get(res["download_url"][len("/api"):]).text == "ALICE PLAN"
    assert alice.get(f"/agent/workspace/{sa}/file", params={"path": upload}).text == "ALICE UPLOAD"

    # Bob, same org, his own session of the same agent: absent everywhere.
    for path in (upload, doc):
        _absent_for(bob, sbob, path)
    assert not any(p.startswith((f"inputs/{slug}", f"outputs/{slug}")) for p in _files(bob, sbob))
    # The card's link names Alice's session, and Bob is not in her room.
    assert bob.get(res["download_url"][len("/api"):]).status_code == 404
    # Another org reaches nothing.
    assert carol.get(f"/agent/workspace/{sa}").json()["files"] == []
    assert carol.get(f"/agent/workspace/{sc}/file", params={"path": doc}).status_code == 404

    ws = _tenant_dir(a)
    assert (ws / upload).read_bytes() == b"ALICE UPLOAD", "a refused write changed the file"
    assert (ws / doc).read_text(encoding="utf-8") == "ALICE PLAN"
    # The fault-in never restores Alice's document for Bob.
    (ws / doc).unlink()
    assert bob.get(f"/agent/workspace/{sbob}/file", params={"path": doc}).status_code == 404
    assert not (ws / doc).exists()
    assert alice.get(f"/agent/workspace/{sa}/file", params={"path": doc}).text == "ALICE PLAN"


@_DB_GATE
@pytest.mark.parametrize("instance", ["tenant", "older"])
def test_an_old_flat_document_opens_for_the_thread_that_wrote_it_only(
    graph_as_app, disk, instance,  # noqa: F811
) -> None:
    """Item 4 of H-227: an S8 document from before this change lies in the
    flat ``outputs/``. Its blob row names the session of the run that wrote
    it, under the tenant key or under the older ``''`` key (§21.15). Its old
    link opens for that session, and for no other session of the org."""
    a = graph_as_app.org_a
    sa = _seed_session(graph_as_app, a, _ALICE, None, agent=_S)
    sbob = _seed_session(graph_as_app, a, _BOB, None, agent=_S)
    alice, bob = _client(_user(_ALICE, a)), _client(_user(_BOB, a))
    assert alice.get(f"/agent/workspace/{sa}").status_code == 200  # makes the tenant dir
    old = f"outputs/plan-{uuid.uuid4().hex[:6]}.md"
    ws = _tenant_dir(a)
    (ws / old).parent.mkdir(parents=True, exist_ok=True)
    (ws / old).write_text("ALICE OLD PLAN", encoding="utf-8")
    _seed_blob(a, old, b"ALICE OLD PLAN", session_id=sa, actor="agent",
               instance=None if instance == "tenant" else "")

    # Bob: not listed, not served, no history, and no write or delete.
    _absent_for(bob, sbob, old)
    assert (ws / old).read_text(encoding="utf-8") == "ALICE OLD PLAN"
    # Alice: the old link still opens, and the file manager lists it.
    assert alice.get(f"/agent/workspace/{sa}/file", params={"path": old}).text == "ALICE OLD PLAN"
    assert old in _files(alice, sa)
    assert [h["session_id"] for h in _history(alice, sa, old)] == (
        [sa] if instance == "tenant" else []
    ), "the history route reads the tenant key, as before"

    # With the disk copy gone, the fault-in restores it for Alice only.
    (ws / old).unlink()
    assert bob.get(f"/agent/workspace/{sbob}/file", params={"path": old}).status_code == 404
    assert not (ws / old).exists(), "the fault-in wrote the file before the history check"
    assert alice.get(f"/agent/workspace/{sa}/file", params={"path": old}).text == "ALICE OLD PLAN"
    # Other bytes at the path now: the row proves nothing, also for Alice.
    (ws / old).write_text("SOMETHING ELSE", encoding="utf-8")
    assert alice.get(f"/agent/workspace/{sa}/file", params={"path": old}).status_code == 404


@_DB_GATE
@pytest.mark.usefixtures("async_app_db")
def test_an_old_flat_upload_opens_for_its_thread_only(graph_as_app, disk) -> None:  # noqa: F811
    """An upload from before H-229 lies in the flat ``inputs/``, with the row
    that the old route wrote. Bob cannot read, list or promote it."""
    a = graph_as_app.org_a
    sa = _seed_session(graph_as_app, a, _ALICE, None, agent=_S)
    sbob = _seed_session(graph_as_app, a, _BOB, None, agent=_S)
    alice, bob = _client(_user(_ALICE, a)), _client(_user(_BOB, a))
    assert alice.get(f"/agent/workspace/{sa}").status_code == 200
    old = f"inputs/brief-{uuid.uuid4().hex[:6]}.txt"
    ws = _tenant_dir(a)
    (ws / old).parent.mkdir(parents=True, exist_ok=True)
    (ws / old).write_bytes(b"ALICE OLD UPLOAD")
    _seed_blob(a, old, b"ALICE OLD UPLOAD", session_id=sa, actor="user")

    _absent_for(bob, sbob, old)
    assert (ws / old).read_bytes() == b"ALICE OLD UPLOAD"
    assert old in _files(alice, sa)
    assert alice.get(f"/agent/workspace/{sa}/file", params={"path": old}).text == "ALICE OLD UPLOAD"
    assert alice.post(f"/agent/workspace/{sa}/promote", json={"path": old}).status_code == 200


@_DB_GATE
def test_a_rewritten_marker_does_not_switch_the_loose_rule_off(graph_as_app, disk) -> None:  # noqa: F811
    """A container writes the dir it mounts. The rule takes the store key from
    the path and the caller's tenant, never from the ``.cc-instance`` marker."""
    a = graph_as_app.org_a
    sa = _seed_session(graph_as_app, a, _ALICE, None, agent=_S)
    sbob = _seed_session(graph_as_app, a, _BOB, None, agent=_S)
    alice, bob = _client(_user(_ALICE, a)), _client(_user(_BOB, a))
    assert alice.get(f"/agent/workspace/{sa}").status_code == 200
    old = f"outputs/plan-{uuid.uuid4().hex[:6]}.md"
    ws = _tenant_dir(a)
    (ws / old).parent.mkdir(parents=True, exist_ok=True)
    (ws / old).write_text("ALICE OLD PLAN", encoding="utf-8")
    _seed_blob(a, old, b"ALICE OLD PLAN", session_id=sa, actor="agent")
    (ws / ".cc-instance").write_text(f"u:{_BOB}", encoding="utf-8")
    assert bob.get(f"/agent/workspace/{sbob}/file", params={"path": old}).status_code == 404
    assert old not in _files(bob, sbob)
    assert alice.get(f"/agent/workspace/{sa}/file", params={"path": old}).text == "ALICE OLD PLAN"


def _in_run(disk_: Any, org: str, sid: str, member: str, call: Any,
            batch_run: str | None = None) -> Any:
    """Await *call()* in a run of the shared agent, bound as the executor binds
    it: the tenant dir, the run's tenant and the real blob write-through.

    *batch_run* binds a batch run as the executor binds one when it mints the
    thread: the session ``<agent>:<run id>`` and ``batch_thread=True``."""
    from acb_common.db import bind_tenant, release_tenant
    from acb_skills.write_artifact import bind_artifact_context
    from orchestrator.executor import _resolve_run_workspace

    from tests.unit.test_h201_tenant_workdirs import _cfg

    ws, key = _resolve_run_workspace(disk_.shared, _cfg(None), organization_id=org)

    async def _go() -> Any:
        token = bind_tenant(org)
        extra = {"batch_thread": True} if batch_run else {}
        bind_artifact_context(
            session_id=f"{_S}:{batch_run}" if batch_run else sid, agent_name=_S,
            run_id=batch_run or f"r-{uuid.uuid4().hex[:6]}",
            workspace_root=ws, instance=key, member=member,
            gateway_url="http://127.0.0.1:9", gateway_token="x", **extra,
        )
        try:
            out = await call()
            rest = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
            await asyncio.gather(*rest, return_exceptions=True)
            return out
        finally:
            release_tenant(token)

    return asyncio.run(_go())


_PACK = b"# Q3 board pack" + bytes([10]) + b"Salary bands: confidential" + bytes([10])


@_DB_GATE
def test_save_note_cannot_take_a_colleagues_loose_file(graph_as_app, disk) -> None:  # noqa: F811
    """PR #616 review, P1, the exact scenario. Alice's loose
    ``outputs/q3-board-pack.md`` came from before the thread folders. Bob, in
    his own session of the same agent, calls ``save_note`` on its name. His
    note goes to his own thread's folder, the real store records it there,
    and Alice keeps her file through every route."""
    from acb_skills.agent_paths import thread_slug
    from acb_skills.note_tools import save_note

    a = graph_as_app.org_a
    sa = _seed_session(graph_as_app, a, _ALICE, None, agent=_S)
    sbob = _seed_session(graph_as_app, a, _BOB, None, agent=_S)
    alice, bob = _client(_user(_ALICE, a)), _client(_user(_BOB, a))
    assert alice.get(f"/agent/workspace/{sa}").status_code == 200  # makes the tenant dir
    old = f"outputs/q3-board-pack-{uuid.uuid4().hex[:6]}.md"
    ws = _tenant_dir(a)
    (ws / old).parent.mkdir(parents=True, exist_ok=True)
    (ws / old).write_bytes(_PACK)
    _seed_blob(a, old, _PACK, session_id=sa, actor="agent")

    said = _in_run(disk, a, sbob, _BOB, lambda: save_note(old, "planted by bob"))
    assert said == f"Saved to outputs/{thread_slug(sbob)}/{old.split('/', 1)[1]}", said
    assert (ws / old).read_bytes() == _PACK, "Bob's note changed Alice's file"
    _absent_for(bob, sbob, old)
    assert (ws / old).read_bytes() == _PACK
    assert alice.get(f"/agent/workspace/{sa}/file", params={"path": old}).content == _PACK
    assert old in _files(alice, sa)


@_DB_GATE
def test_a_later_write_of_another_session_takes_no_file(graph_as_app, disk) -> None:  # noqa: F811
    """Before this PR, Bob's ``save_note`` appended to Alice's loose file and
    wrote a ``modify`` row under his session. That row makes Bob no owner,
    and the bytes are not Alice's either, so the file opens for nobody."""
    from acb_memory import put_file
    from acb_skills.agent_paths import tenant_instance

    a = graph_as_app.org_a
    sa = _seed_session(graph_as_app, a, _ALICE, None, agent=_S)
    sbob = _seed_session(graph_as_app, a, _BOB, None, agent=_S)
    alice, bob = _client(_user(_ALICE, a)), _client(_user(_BOB, a))
    assert alice.get(f"/agent/workspace/{sa}").status_code == 200
    old = f"outputs/q3-board-pack-{uuid.uuid4().hex[:6]}.md"
    forged = _PACK + b"- planted by bob"
    ws = _tenant_dir(a)
    (ws / old).parent.mkdir(parents=True, exist_ok=True)
    _seed_blob(a, old, _PACK, session_id=sa, actor="agent")
    (ws / old).write_bytes(forged)
    assert asyncio.run(put_file(
        _S, old, forged, action="modify", session_id=sbob, actor="agent",
        instance=tenant_instance(a), organization_id=a,
    )) is not None
    _absent_for(bob, sbob, old)
    assert alice.get(f"/agent/workspace/{sa}/file", params={"path": old}).status_code == 404


def _chat_and_files(user: Any) -> Any:
    """The real chat create and delete routes, beside the real workspace router."""
    from acb_auth import get_current_user
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from gateway.routes import workspace
    from gateway.routes.chat import delete_session, upsert_session

    app = FastAPI()
    app.include_router(workspace.router)
    app.post("/chat/sessions")(upsert_session)
    app.delete("/chat/sessions/{session_id}", status_code=204)(delete_session)
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app)


@_DB_GATE
def test_a_deleted_chat_leaves_nothing_for_a_new_session_with_its_id(graph_as_app, disk) -> None:  # noqa: F811
    """PR #616 review: a client chooses the id of a chat session. After Alice
    deletes her chat, Bob makes a new session with the SAME id. The delete
    removed the thread folders, the loose file that the chat began and their
    rows, so his session finds none of Alice's files. A loose file that
    another session began stays, and its ownership does not move."""
    from acb_skills.agent_paths import thread_slug
    from acb_skills.attachment_tools import read_attachment

    a = graph_as_app.org_a
    # Any id the client picks. (A full UUID, as `sessions.ts` makes it, passes
    # the 260-character path limit of a Windows dev box under pytest.)
    sid = f"chat-{uuid.uuid4().hex[:12]}"
    alice, bob = _chat_and_files(_user(_ALICE, a)), _chat_and_files(_user(_BOB, a))
    made = alice.post("/chat/sessions", json={
        "id": sid, "agent_name": _S, "title": "Alice", "last_preview": None,
        "message_count": 0,
    })
    assert made.status_code == 200, made.text
    name = f"brief-{uuid.uuid4().hex[:6]}.txt"
    up = alice.post(f"/agent/workspace/{sid}/upload", files={"files": (name, b"ALICE UPLOAD")})
    assert up.status_code == 200, up.text
    upload = up.json()[0]["path"]
    doc = _in_run(disk, a, sid, _ALICE, lambda: wa.write_artifact("plan.md", "ALICE PLAN"))["path"]
    ws = _tenant_dir(a)
    began = f"outputs/old-{uuid.uuid4().hex[:6]}.md"  # a loose file the chat began
    (ws / began).write_bytes(b"ALICE OLD PLAN")
    _seed_blob(a, began, b"ALICE OLD PLAN", session_id=sid, actor="agent")
    carols = f"outputs/carol-{uuid.uuid4().hex[:6]}.md"  # another session began it
    _seed_blob(a, carols, b"CAROL", session_id="s-carol", actor="agent")
    (ws / carols).write_bytes(b"CAROL + ALICE")
    _seed_blob(a, carols, b"CAROL + ALICE", session_id=sid, actor="agent")
    # The chat began this one, and Bob's session wrote its bytes later (main
    # let any session do that). H-242 step 2: those bytes can hold the chat's
    # text, so the purge deletes the file and every row at its path.
    rewritten = f"outputs/rw-{uuid.uuid4().hex[:6]}.md"
    sbob = _seed_session(graph_as_app, a, _BOB, None, agent=_S)
    _seed_blob(a, rewritten, b"ALICE FIRST", session_id=sid, actor="agent")
    (ws / rewritten).write_bytes(b"BOB AFTER")
    _seed_blob(a, rewritten, b"BOB AFTER", session_id=sbob, actor="agent")
    # Carol uploaded a name before #609 and deleted it. Alice's chat then
    # uploaded the same name. Carol began the path, so the file stays, and
    # only the purge of the chat's own rows keeps read_attachment from it.
    again_name = f"brief-{uuid.uuid4().hex[:6]}.txt"
    (ws / "inputs").mkdir(exist_ok=True)
    _seed_blob(a, f"inputs/{again_name}", b"CAROL BRIEF", session_id="s-carol", actor="user")
    (ws / "inputs" / again_name).write_bytes(b"ALICE BRIEF")
    _seed_blob(a, f"inputs/{again_name}", b"ALICE BRIEF", session_id=sid, actor="user")
    assert "ALICE BRIEF" in _in_run(disk, a, sid, _ALICE, lambda: read_attachment(again_name))
    assert {upload, doc, began} <= _files(alice, sid)

    gone = alice.delete(f"/chat/sessions/{sid}")
    assert gone.status_code == 204, gone.text
    slug = thread_slug(sid)
    for rel in (f"inputs/{slug}", f"outputs/{slug}", began):
        assert not (ws / rel).exists(), rel
    assert (ws / carols).read_bytes() == b"CAROL + ALICE", "a file Alice did not begin"
    for rel in (upload, doc, began):
        assert _rows(graph_as_app, rel) == [], rel
    # H-242 step 2: no session inherits a file that the chat began.
    assert not (ws / rewritten).exists(), "the purge kept a file that the chat began"
    assert _rows(graph_as_app, rewritten) == [] and _history_rows(graph_as_app, rewritten) == []
    assert bob.get(f"/agent/workspace/{sbob}/file", params={"path": rewritten}).status_code == 404

    # Bob chooses the same id for a new chat of his own.
    again = bob.post("/chat/sessions", json={
        "id": sid, "agent_name": _S, "title": "Bob", "last_preview": None,
        "message_count": 0,
    })
    assert again.status_code == 200, again.text
    assert not ({upload, doc, began, carols, rewritten} & _files(bob, sid))
    for rel in (upload, doc, began, carols, rewritten):
        assert bob.get(f"/agent/workspace/{sid}/file", params={"path": rel}).status_code == 404, rel
    hist = bob.get(f"/agent/workspace/{sid}/history").json()["history"]
    assert not {h["path"] for h in hist} & {upload, doc, began, carols, rewritten}, hist
    read = _in_run(disk, a, sid, _BOB, lambda: read_attachment(name))
    assert "ALICE UPLOAD" not in read and read.startswith(f"No file named {name}"), read
    read = _in_run(disk, a, sid, _BOB, lambda: read_attachment(again_name))
    assert "ALICE BRIEF" not in read and read.startswith(f"No file named {again_name}"), read


@_DB_GATE
def test_a_failed_purge_keeps_the_chat_and_every_row(graph_as_app, disk, monkeypatch) -> None:  # noqa: F811
    """Fix round 2. The purge runs BEFORE the chat row goes. When it cannot
    read what the chat wrote, the delete answers 503, the chat stays, and no
    row or file goes, so no ownership moves. A second try then removes it
    all."""
    import acb_memory.blob_store as bs

    a = graph_as_app.org_a
    sid = f"chat-{uuid.uuid4().hex[:12]}"
    alice = _chat_and_files(_user(_ALICE, a))
    assert alice.post("/chat/sessions", json={
        "id": sid, "agent_name": _S, "title": "Alice", "last_preview": None,
        "message_count": 0,
    }).status_code == 200
    up = alice.post(f"/agent/workspace/{sid}/upload", files={"files": ("b.txt", b"ALICE UPLOAD")})
    assert up.status_code == 200, up.text
    upload = up.json()[0]["path"]
    ws = _tenant_dir(a)
    began = f"outputs/old-{uuid.uuid4().hex[:6]}.md"
    (ws / "outputs").mkdir(parents=True, exist_ok=True)
    (ws / began).write_bytes(b"ALICE OLD PLAN")
    _seed_blob(a, began, b"ALICE OLD PLAN", session_id=sid, actor="agent")

    def broken(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("the database is gone")

    async def no_history(*_a: Any, **_k: Any) -> list:
        return []

    for patch in ((bs, "_sync_session_paths", broken), (bs, "file_history", no_history)):
        with monkeypatch.context() as m:
            m.setattr(*patch)
            if patch[1] == "file_history":
                import acb_memory

                m.setattr(acb_memory, "file_history", no_history)
            gone = alice.delete(f"/chat/sessions/{sid}")
        assert gone.status_code == 503, (patch[1], gone.text)
        assert {upload, began} <= _files(alice, sid), "the chat or a file went"
        for rel in (upload, began):
            assert (ws / rel).exists(), rel
            assert _rows(graph_as_app, rel), rel
            assert [h["session_id"] for h in _history(alice, sid, rel)] == [sid], rel

    assert alice.delete(f"/chat/sessions/{sid}").status_code == 204
    for rel in (upload, began):
        assert not (ws / rel).exists() and _rows(graph_as_app, rel) == [], rel


@_DB_GATE
def test_a_batch_document_is_the_orgs_to_read_and_nobodys_to_change(graph_as_app, disk) -> None:  # noqa: F811
    """The H-227 decision: a document of a run with no chat belongs to the
    organization, as on main. Alice and Bob both list it, open it and read
    its history. Neither can change or delete it. A chat run's document stays
    private. No client can name a chat with the batch session id (fix
    round 3), and a purge of that id removes nothing of the batch run."""
    a = graph_as_app.org_a
    sa = _seed_session(graph_as_app, a, _ALICE, None, agent=_S)
    sbob = _seed_session(graph_as_app, a, _BOB, None, agent=_S)
    alice, bob = _chat_and_files(_user(_ALICE, a)), _chat_and_files(_user(_BOB, a))
    run = f"r-{uuid.uuid4().hex[:8]}"
    doc = _in_run(disk, a, "", _ALICE, lambda: wa.write_artifact(
        f"weekly-{run}.md", "THE WEEK"), batch_run=run)["path"]
    private = _in_run(disk, a, sa, _ALICE, lambda: wa.write_artifact("mine.md", "ALICE ONLY"))["path"]
    assert doc == f"outputs/weekly-{run}.md", doc

    for client, sid in ((alice, sa), (bob, sbob)):
        assert doc in _files(client, sid)
        got = client.get(f"/agent/workspace/{sid}/file", params={"path": doc})
        assert got.status_code == 200 and got.text == "THE WEEK"
        assert [h["path"] for h in _history(client, sid, doc)] == [doc]
        assert client.put(f"/agent/workspace/{sid}/file", params={"path": doc},
                          json={"content": "CHANGED"}).status_code == 404
        assert client.delete(f"/agent/workspace/{sid}/file", params={"path": doc}).status_code == 404
    assert (_tenant_dir(a) / doc).read_text(encoding="utf-8") == "THE WEEK"
    assert bob.get(f"/agent/workspace/{sbob}/file", params={"path": private}).status_code == 404

    # Bob names a chat with the batch session id: refused, and no row.
    forged = f"{_S}:{run}"
    made = bob.post("/chat/sessions", json={
        "id": forged, "agent_name": _S, "title": "x", "last_preview": None,
        "message_count": 0,
    })
    assert made.status_code == 400, made.text
    assert bob.delete(f"/agent/workspace/{forged}/file", params={"path": doc}).status_code == 404
    assert bob.delete(f"/chat/sessions/{forged}").status_code == 404
    # A purge of that id never removes a row of the batch run.
    from gateway.routes.workspace import purge_thread_files

    asyncio.run(purge_thread_files(forged, a))
    assert _rows(graph_as_app, doc), "the purge deleted the batch run's row"
    assert (_tenant_dir(a) / doc).read_text(encoding="utf-8") == "THE WEEK"
    assert alice.get(f"/agent/workspace/{sa}/file", params={"path": doc}).text == "THE WEEK"


def _history_rows(promoted, path: str) -> list[str]:  # noqa: F811
    """The session of every history row at *path*, of the shared agent."""
    from sqlalchemy import text

    with promoted.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT session_id FROM agent_file_history WHERE agent_name = :a AND path = :p"),
            {"a": _S, "p": path}).fetchall()
    return [str(r[0]) for r in rows]


def _make_chat(client: Any, sid: str, title: str) -> Any:
    return client.post("/chat/sessions", json={
        "id": sid, "agent_name": _S, "title": title, "last_preview": None,
        "message_count": 0,
    })


@_DB_GATE
@pytest.mark.parametrize("door", ["chat-create", "run"])
def test_a_chat_deleted_before_the_purge_hands_nothing_to_a_new_chat(
    graph_as_app, disk, door, fake_redis,  # noqa: F811
) -> None:
    """Fix round 3 of PR #616, the verifier's repro. Main's delete route
    removed the chat row and nothing else, so the thread folders, the loose
    file and their rows stayed. Bob then makes a chat with the same id. Each
    door that makes a new chat purges the id first, so Bob reads nothing."""
    from acb_skills.agent_paths import thread_slug
    from acb_skills.attachment_tools import read_attachment
    from gateway.routes.agent import _guard_run_thread
    from sqlalchemy import text

    a = graph_as_app.org_a
    sid = f"chat-{uuid.uuid4().hex[:12]}"
    alice, bob = _chat_and_files(_user(_ALICE, a)), _chat_and_files(_user(_BOB, a))
    assert _make_chat(alice, sid, "Alice").status_code == 200
    name = f"payslip-{uuid.uuid4().hex[:6]}.txt"
    up = alice.post(f"/agent/workspace/{sid}/upload", files={"files": (name, b"ALICE PAYSLIP")})
    assert up.status_code == 200, up.text
    upload = up.json()[0]["path"]
    doc = _in_run(disk, a, sid, _ALICE, lambda: wa.write_artifact("plan.md", "ALICE PLAN"))["path"]
    ws = _tenant_dir(a)
    began = f"outputs/old-{uuid.uuid4().hex[:6]}.md"
    (ws / began).write_bytes(b"ALICE OLD PLAN")
    _seed_blob(a, began, b"ALICE OLD PLAN", session_id=sid, actor="agent")

    # An update of the chat's own row (the browser sends one at every turn)
    # is no new chat, and it purges nothing.
    assert _make_chat(alice, sid, "Alice again").status_code == 200
    assert all((ws / rel).exists() for rel in (upload, doc, began)), "an update purged"

    # Main's delete: the row goes, and nothing else does.
    with graph_as_app.admin_engine.begin() as c:
        c.execute(text("DELETE FROM chat_session WHERE id = :s"), {"s": sid})
    assert all((ws / rel).exists() for rel in (upload, doc, began))

    if door == "chat-create":
        assert _make_chat(bob, sid, "Bob").status_code == 200
    else:
        # The run door prepares the id. Since H-242 it makes the row itself,
        # in the step that purges. The run's mint then finds the row, as
        # `_ensure_session` does (ON CONFLICT DO NOTHING), with no purge.
        asyncio.run(_guard_run_thread(_user(_BOB, a), sid))
        with graph_as_app.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO chat_session (id, user_id, agent_name, organization_id) "
                "VALUES (:s, :u, :a, CAST(:o AS uuid)) ON CONFLICT (id) DO NOTHING"),
                {"s": sid, "u": _BOB, "a": _S, "o": a})
    slug = thread_slug(sid)
    for rel in (f"inputs/{slug}", f"outputs/{slug}", began):
        assert not (ws / rel).exists(), rel
    for rel in (upload, doc, began):
        assert _rows(graph_as_app, rel) == [] and _history_rows(graph_as_app, rel) == [], rel
        assert rel not in _files(bob, sid), rel
        assert bob.get(f"/agent/workspace/{sid}/file", params={"path": rel}).status_code == 404, rel
    assert not {h["path"] for h in _history(bob, sid)} & {upload, doc, began}
    read = _in_run(disk, a, sid, _BOB, lambda: read_attachment(name))
    assert "ALICE PAYSLIP" not in read and read.startswith(f"No file named {name}"), read


@_DB_GATE
def test_an_older_batch_document_is_the_orgs_to_read_and_nobodys_to_claim(
    graph_as_app, disk, fake_redis,  # noqa: F811
) -> None:
    """Fix round 3 of PR #616. A batch document written on main has the actor
    ``agent`` and the session ``<agent>:<run id>``, and its card shows the run
    id. Alice and Bob both read it, and neither changes it (rule 8). Bob can
    make no chat with that id, at the chat door or at a run door, and a purge
    of that id removes nothing of it."""
    from fastapi import HTTPException
    from gateway.routes.agent import _guard_run_thread
    from gateway.routes.workspace import purge_thread_files

    a = graph_as_app.org_a
    sa = _seed_session(graph_as_app, a, _ALICE, None, agent=_S)
    sbob = _seed_session(graph_as_app, a, _BOB, None, agent=_S)
    alice, bob = _chat_and_files(_user(_ALICE, a)), _chat_and_files(_user(_BOB, a))
    assert alice.get(f"/agent/workspace/{sa}").status_code == 200  # makes the tenant dir
    run = str(uuid.uuid4())
    forged = f"{_S}:{run}"
    doc = f"outputs/weekly-{run[:8]}.md"
    ws = _tenant_dir(a)
    (ws / "outputs").mkdir(parents=True, exist_ok=True)
    (ws / doc).write_text("THE OLD WEEK", encoding="utf-8")
    _seed_blob(a, doc, b"THE OLD WEEK", session_id=forged, actor="agent", run_id=run)

    for client, sid in ((alice, sa), (bob, sbob)):
        assert doc in _files(client, sid)
        assert client.get(f"/agent/workspace/{sid}/file", params={"path": doc}).text == "THE OLD WEEK"
        assert [h["path"] for h in _history(client, sid, doc)] == [doc]
        assert client.put(f"/agent/workspace/{sid}/file", params={"path": doc},
                          json={"content": "CHANGED"}).status_code == 404
        assert client.delete(f"/agent/workspace/{sid}/file", params={"path": doc}).status_code == 404

    assert _make_chat(bob, forged, "x").status_code == 400
    with pytest.raises(HTTPException) as refused:
        asyncio.run(_guard_run_thread(_user(_BOB, a), forged))
    assert refused.value.status_code == 400
    asyncio.run(purge_thread_files(forged, a))
    assert _history_rows(graph_as_app, doc) == [forged], "the purge deleted the run's row"
    assert (ws / doc).read_text(encoding="utf-8") == "THE OLD WEEK"
    assert bob.get(f"/agent/workspace/{sbob}/file", params={"path": doc}).text == "THE OLD WEEK"


@_DB_GATE
def test_the_run_doors_with_no_stream_check_the_room(graph_as_app, disk) -> None:  # noqa: F811
    """Fix round 3 of PR #616. ``POST /agent/run`` and ``/agent/run/async``
    took a thread id with no room check, so Bob ran a shared agent in Alice's
    chat and read its folders. They now refuse him, and they purge nothing of
    a chat that exists."""
    from fastapi import HTTPException
    from gateway.routes.agent import _guard_run_thread

    a = graph_as_app.org_a
    sa = _seed_session(graph_as_app, a, _ALICE, None, agent=_S)
    alice = _chat_and_files(_user(_ALICE, a))
    up = alice.post(f"/agent/workspace/{sa}/upload", files={"files": ("b.txt", b"ALICE")})
    assert up.status_code == 200, up.text
    with pytest.raises(HTTPException) as refused:
        asyncio.run(_guard_run_thread(_user(_BOB, a), sa))
    assert refused.value.status_code == 403
    asyncio.run(_guard_run_thread(_user(_ALICE, a), sa))
    assert (_tenant_dir(a) / up.json()[0]["path"]).read_bytes() == b"ALICE"


@_DB_GATE
def test_a_case_variant_path_reaches_nothing(graph_as_app, disk) -> None:  # noqa: F811
    """The PR #616 verifier, on a case-insensitive file system: Bob's GET of
    ``INPUTS/<thread slug of Alice>/x`` read Alice's file, and a trailing dot
    told him that a file existed. Every route now refuses such a form."""
    from acb_skills.agent_paths import thread_slug

    a = graph_as_app.org_a
    sa = _seed_session(graph_as_app, a, _ALICE, None, agent=_S)
    sbob = _seed_session(graph_as_app, a, _BOB, None, agent=_S)
    bob = _client(_user(_BOB, a))
    assert bob.get(f"/agent/workspace/{sbob}").status_code == 200
    slug = thread_slug(sa)
    # On Windows this is Alice's own folder. On Linux it is another folder,
    # which only the refusal keeps from a member who knows its name.
    planted = _tenant_dir(a) / "INPUTS" / slug / "salaries.docx"
    planted.parent.mkdir(parents=True, exist_ok=True)
    planted.write_bytes(b"SALARIES")
    # Fix round 3: a missing file in such a form gets the same 404 as a real
    # one. Windows resolved a missing `a /x` or `a../x` outside the root, so
    # the containment check answered 400 and told that no file was there.
    for rel in (f"INPUTS/{slug}/salaries.docx", f"inputs/{slug}./salaries.docx",
                f"Outputs/{slug}/x.md", f"inputs/{slug} /none.docx",
                f"inputs/{slug}../none.docx", f"inputs/{slug}/none.docx."):
        got = bob.get(f"/agent/workspace/{sbob}/file", params={"path": rel})
        assert got.status_code == 404 and b"SALARIES" not in got.content, rel
        assert _history(bob, sbob, rel) == [], rel
        assert bob.delete(f"/agent/workspace/{sbob}/file", params={"path": rel}).status_code == 404, rel
    assert planted.read_bytes() == b"SALARIES"


@_DB_GATE
def test_a_personal_agent_keeps_its_flat_folders(graph_as_app, disk) -> None:  # noqa: F811
    """A personal agent's dir holds only its member's files, so no loose rule
    applies: a flat ``outputs/`` file is listed and served with no history."""
    from acb_skills.agent_paths import agent_state_dir

    a = graph_as_app.org_a
    sid = _seed_session(graph_as_app, a, _ALICE, None, agent=_P)
    alice = _client(_user(_ALICE, a))
    assert alice.get(f"/agent/workspace/{sid}").status_code == 200
    ws = agent_state_dir(_P, f"u:{_ALICE}")
    (ws / "outputs").mkdir(parents=True, exist_ok=True)
    (ws / "outputs" / "mine.md").write_text("MINE", encoding="utf-8")
    assert "outputs/mine.md" in _files(alice, sid)
    assert alice.get(f"/agent/workspace/{sid}/file", params={"path": "outputs/mine.md"}).text == "MINE"
    put = alice.put(f"/agent/workspace/{sid}/file", params={"path": "outputs/new.md"},
                    json={"content": "NEW"})
    assert put.status_code == 200, put.text


# ═════════════════════ H-242: three edges of the new-chat purge ═════════════

def _left_by_a_deleted_chat(promoted, disk_: Any, org: str, sid: str) -> tuple[str, str, str]:  # noqa: F811
    """Alice's chat *sid* with an upload, a document and a loose file it began.
    Then main's delete: the row goes, and its files and rows stay."""
    from sqlalchemy import text

    alice = _chat_and_files(_user(_ALICE, org))
    assert _make_chat(alice, sid, "Alice").status_code == 200
    name = f"payslip-{uuid.uuid4().hex[:6]}.txt"
    up = alice.post(f"/agent/workspace/{sid}/upload", files={"files": (name, b"ALICE PAYSLIP")})
    assert up.status_code == 200, up.text
    doc = _in_run(disk_, org, sid, _ALICE, lambda: wa.write_artifact("plan.md", "ALICE PLAN"))["path"]
    ws = _tenant_dir(org)
    began = f"outputs/old-{uuid.uuid4().hex[:6]}.md"
    (ws / began).write_bytes(b"ALICE OLD PLAN")
    _seed_blob(org, began, b"ALICE OLD PLAN", session_id=sid, actor="agent")
    with promoted.admin_engine.begin() as c:
        c.execute(text("DELETE FROM chat_session WHERE id = :s"), {"s": sid})
    return up.json()[0]["path"], doc, began


def _all_gone(promoted, org: str, sid: str, paths: tuple[str, ...]) -> None:  # noqa: F811
    from acb_skills.agent_paths import thread_slug

    ws, slug = _tenant_dir(org), thread_slug(sid)
    for rel in (f"inputs/{slug}", f"outputs/{slug}", paths[-1]):
        assert not (ws / rel).exists(), rel
    for rel in paths:
        assert _rows(promoted, rel) == [] and _history_rows(promoted, rel) == [], rel


def _rooms_down(monkeypatch: pytest.MonkeyPatch) -> None:
    import gateway.rooms as rooms

    def _down(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("the room layer is gone")

    monkeypatch.setattr(rooms, "resolve_room_access", _down)


@_DB_GATE
@pytest.mark.parametrize("why", ["no-email", "lookup-raised"])
def test_a_null_room_still_purges_a_new_id(graph_as_app, disk, monkeypatch, why) -> None:  # noqa: F811
    """H-242 step 1. ``_resolve_room`` gives ``None`` to a caller with no email,
    and when the room lookup raises. On main the run door read ``None`` as
    "not new", so the run's mint made the row over the files of a deleted
    chat. Only the internal caller may skip the step now."""
    from gateway.routes.agent import _guard_run_thread

    a = graph_as_app.org_a
    sid = f"chat-{uuid.uuid4().hex[:12]}"
    left = _left_by_a_deleted_chat(graph_as_app, disk, a, sid)
    if why == "no-email":
        caller = _user(None, a)
    else:
        _rooms_down(monkeypatch)
        caller = _user(_BOB, a)
    asyncio.run(_guard_run_thread(caller, sid))
    _all_gone(graph_as_app, a, sid, left)


@_DB_GATE
def test_a_null_room_on_a_chat_that_exists_removes_nothing(graph_as_app, disk, monkeypatch) -> None:  # noqa: F811
    """The inverse of H-242 step 1. A ``None`` room on an id with a row is no
    new chat, so the step removes nothing of it."""
    from gateway.routes.agent import _guard_run_thread

    a = graph_as_app.org_a
    sid = f"chat-{uuid.uuid4().hex[:12]}"
    alice = _chat_and_files(_user(_ALICE, a))
    assert _make_chat(alice, sid, "Alice").status_code == 200
    up = alice.post(f"/agent/workspace/{sid}/upload", files={"files": ("b.txt", b"ALICE")})
    assert up.status_code == 200, up.text
    upload = up.json()[0]["path"]
    _rooms_down(monkeypatch)
    for caller in (_user(None, a), _user(_BOB, a)):
        asyncio.run(_guard_run_thread(caller, sid))
    assert (_tenant_dir(a) / upload).read_bytes() == b"ALICE"
    assert _rows(graph_as_app, upload), "the step deleted a row of a live chat"


_NOTES = b"# Alice's notes" + bytes([10]) + b"Offer to Ravi: 42 lakh" + bytes([10])


@_DB_GATE
def test_the_purge_deletes_a_file_that_another_session_rewrote(graph_as_app, disk) -> None:  # noqa: F811
    """H-242 step 2. Alice's chat began a loose file. Bob's ``save_note`` of main
    appended to it, so the bytes on disk still hold Alice's text. On main the
    purge kept the file and deleted only Alice's rows, and Bob's session then
    owned it. Now the purge deletes the file and every row at its path."""
    a = graph_as_app.org_a
    sid = f"chat-{uuid.uuid4().hex[:12]}"
    alice = _chat_and_files(_user(_ALICE, a))
    bob = _chat_and_files(_user(_BOB, a))
    assert _make_chat(alice, sid, "Alice").status_code == 200
    sbob = _seed_session(graph_as_app, a, _BOB, None, agent=_S)
    assert bob.get(f"/agent/workspace/{sbob}").status_code == 200  # makes the tenant dir
    ws = _tenant_dir(a)
    rewritten = f"outputs/rw-{uuid.uuid4().hex[:6]}.md"
    appended = _NOTES + b"- planted by bob"
    (ws / "outputs").mkdir(parents=True, exist_ok=True)
    _seed_blob(a, rewritten, _NOTES, session_id=sid, actor="agent")
    (ws / rewritten).write_bytes(appended)
    _seed_blob(a, rewritten, appended, session_id=sbob, actor="agent")

    gone = alice.delete(f"/chat/sessions/{sid}")
    assert gone.status_code == 204, gone.text
    got = bob.get(f"/agent/workspace/{sbob}/file", params={"path": rewritten})
    assert got.status_code == 404, f"Bob reads Alice's text: {got.status_code} {got.text[:60]}"
    assert not (ws / rewritten).exists(), "the purge kept bytes that hold Alice's text"
    assert _rows(graph_as_app, rewritten) == [] and _history_rows(graph_as_app, rewritten) == []
    assert rewritten not in _files(bob, sbob)


@_DB_GATE
def test_a_run_door_makes_the_row_so_a_late_create_purges_nothing(
    graph_as_app, disk, fake_redis,  # noqa: F811
) -> None:
    """H-242 step 3, residual 6 of §22.9. A run door purged a new id, and the
    mint timed out, so the run wrote with no row. A ``POST /chat/sessions`` in
    that window purged the run's first document. Now the run door makes the
    row in the step that purges, so the create finds a row and purges
    nothing."""
    from gateway.routes.agent import _guard_run_thread
    from sqlalchemy import text

    a = graph_as_app.org_a
    sid = f"chat-{uuid.uuid4().hex[:12]}"
    bob = _chat_and_files(_user(_BOB, a))
    asyncio.run(_guard_run_thread(_user(_BOB, a), sid))
    # No mint here: the mint timed out. The run writes its first document.
    doc = _in_run(disk, a, sid, _BOB, lambda: wa.write_artifact("first.md", "BOB FIRST"))["path"]
    assert _make_chat(bob, sid, "Bob").status_code == 200
    assert _rows(graph_as_app, doc), "the late create purged the run's document"
    assert (_tenant_dir(a) / doc).read_text(encoding="utf-8") == "BOB FIRST"
    assert doc in _files(bob, sid)
    with graph_as_app.admin_engine.connect() as c:
        owner = c.execute(text(
            "SELECT s.user_id, p.role FROM chat_session s JOIN chat_session_participant p "
            "ON p.session_id = s.id WHERE s.id = :s"), {"s": sid}).fetchall()
    assert [(r[0], r[1]) for r in owner] == [(_BOB, "owner")], owner


@_DB_GATE
def test_a_run_door_answers_503_when_it_cannot_make_the_row(
    graph_as_app, disk, monkeypatch, fake_redis,  # noqa: F811
) -> None:
    """H-242 step 3. The row is no longer best effort for a new thread. When
    the insert fails, the run door answers 503, and the run does not start.
    The empty relay makes sure that the 503 is the insert's (task 4831)."""
    from fastapi import HTTPException
    from gateway.routes import chat
    from gateway.routes.agent import _guard_run_thread
    from sqlalchemy import text

    def _broken(*_a: Any, **_k: Any) -> None:
        raise RuntimeError("the insert failed")

    monkeypatch.setattr(chat, "_ensure_session_rows", _broken)
    a = graph_as_app.org_a
    sid = f"chat-{uuid.uuid4().hex[:12]}"
    with pytest.raises(HTTPException) as refused:
        asyncio.run(_guard_run_thread(_user(_BOB, a), sid))
    assert refused.value.status_code == 503
    assert refused.value.detail == chat._NOT_STARTED, refused.value.detail
    with graph_as_app.admin_engine.connect() as c:
        assert c.execute(text("SELECT 1 FROM chat_session WHERE id = :s"), {"s": sid}).first() is None


def _advisory_waiters(promoted) -> int:  # noqa: F811
    from sqlalchemy import text

    with promoted.admin_engine.connect() as c:
        return int(c.execute(text(
            # CIV-4e-2: this database only. Another xdist worker shares the server.
            "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted "
            "AND database = (SELECT oid FROM pg_database WHERE datname = current_database())",
        )).scalar() or 0)


@_DB_GATE
def test_a_create_that_races_a_run_door_never_purges_the_runs_files(
    graph_as_app, disk, monkeypatch, fake_redis,  # noqa: F811
) -> None:
    """H-242 step 3, the race itself. Two doors make the same new chat at once:
    a run door (A) and ``POST /chat/sessions`` (B). Both read "no row". A
    purges, and a pause hook holds A there. The run's first document lands.
    Then B runs. On main B purged that document. Now B waits on the advisory
    lock of the id, finds A's row when A commits, and purges nothing.

    The pause is a controlled hook in ``chat.prepare_new_session``, the purge
    step of each door. So the order is fixed, and the test is deterministic."""
    import threading
    import time

    from gateway.routes import chat
    from gateway.routes.agent import _guard_run_thread

    a = graph_as_app.org_a
    sid = f"chat-{uuid.uuid4().hex[:12]}"
    real = chat.prepare_new_session
    purged: list[str] = []
    a_purged, go = threading.Event(), threading.Event()

    async def _hooked(session_id: str, org: Any, **kw: Any) -> None:
        first = not purged
        purged.append("A" if first else "B")
        await real(session_id, org, **kw)
        if first:
            a_purged.set()
            await asyncio.to_thread(go.wait, 30)

    monkeypatch.setattr(chat, "prepare_new_session", _hooked)
    errors: list[BaseException] = []
    answers: list[int] = []

    def _door_a() -> None:
        try:
            asyncio.run(_guard_run_thread(_user(_BOB, a), sid))
        except BaseException as exc:  # reported below
            errors.append(exc)

    def _door_b() -> None:
        try:
            answers.append(_make_chat(_chat_and_files(_user(_BOB, a)), sid, "Bob").status_code)
        except BaseException as exc:  # reported below
            errors.append(exc)

    door_a = threading.Thread(target=_door_a, daemon=True)
    door_a.start()
    assert a_purged.wait(30), errors
    # The run's first document lands after A purged.
    doc = _in_run(disk, a, sid, _BOB, lambda: wa.write_artifact("first.md", "BOB FIRST"))["path"]
    door_b = threading.Thread(target=_door_b, daemon=True)
    door_b.start()
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if "B" in purged or _advisory_waiters(graph_as_app) or not door_b.is_alive():
            break
        time.sleep(0.05)
    go.set()
    door_a.join(30)
    door_b.join(30)
    assert not errors, errors
    assert answers == [200], answers
    assert purged == ["A"], f"door B purged too: {purged}"
    assert _rows(graph_as_app, doc), "door B purged the run's document"
    assert (_tenant_dir(a) / doc).read_text(encoding="utf-8") == "BOB FIRST"


# ═════════════════════════ the sandbox_docker half ══════════════════════════

from tests.unit.test_coding_sandbox_image import coding_sandbox_image  # noqa: E402,F401
from tests.unit.test_run_data_hygiene import DOCKER_ORG, real_projects  # noqa: E402,F401
from tests.unit.test_sandbox_exec_hygiene import (  # noqa: E402,F401
    bind_mounts_work,
    docker_image,
)


@pytest.mark.sandbox_docker
async def test_docker_a_thread_sees_only_its_own_uploads(real_projects) -> None:  # noqa: F811
    from acb_skills.agent_paths import thread_slug

    broker = real_projects["broker"]
    t1, t2 = new_thread(), new_thread()
    with bound_run(DOCKER_ORG, agent=PA, thread=t1) as ws:
        # Before either container starts: Alice's upload in her thread's
        # folder, an older upload and an older S8 document in the flat folders.
        for rel, body in ((f"inputs/{thread_slug(t1)}/alice.txt", "ALICE UPLOAD"),
                          ("inputs/old-upload.txt", "AN OLD UPLOAD"),
                          ("outputs/old-plan.md", "AN OLD DOC")):
            (ws / rel).parent.mkdir(parents=True, exist_ok=True)
            (ws / rel).write_text(body, encoding="utf-8")
        h1 = await broker.acquire()
    own = await broker.exec(h1, "cat /workspace/inputs/alice.txt", 30)
    assert own.exit_code == 0 and "ALICE UPLOAD" in own.output, own.output
    wrote = await broker.exec(h1, "echo x > /workspace/inputs/planted.txt", 30)
    assert wrote.exit_code != 0, "the upload folder is writable in the container"
    # The path that the upload message names, copied into a command (the PR
    # #616 verifier): it reads, and the alias of the upload folder is
    # read-only too. The alias of the output folder writes the folder itself.
    s1 = thread_slug(t1)
    alias = await broker.exec(h1, f"cd /workspace && cat inputs/{s1}/alice.txt", 30)
    assert alias.exit_code == 0 and "ALICE UPLOAD" in alias.output, alias.output
    assert (await broker.exec(h1, f"echo x > /workspace/inputs/{s1}/z.txt", 30)).exit_code != 0
    made = await broker.exec(h1, f"echo CHART > /workspace/outputs/{s1}/chart.txt && cat /workspace/outputs/chart.txt", 30)
    assert made.exit_code == 0 and "CHART" in made.output, made.output

    with bound_run(DOCKER_ORG, agent=PA, thread=t2):
        h2 = await broker.acquire()
    # Bob's upload folder holds only the empty dir of his own alias mount.
    listed = await broker.exec(h2, "ls -A /workspace/inputs", 30)
    assert listed.output.split() == [thread_slug(t2)], listed.output
    for path in (f"/workspace/inputs/{thread_slug(t1)}/alice.txt", "/workspace/inputs/old-upload.txt",
                 "/workspace/outputs/old-plan.md"):
        read = await broker.exec(h2, f"cat {path}", 30)
        assert read.exit_code != 0 and "ALICE UPLOAD" not in read.output, (path, read.output)
    found = await broker.exec(
        h2, "find /workspace \\( -name alice.txt -o -name old-upload.txt -o -name old-plan.md \\)"
            " -print 2>/dev/null", 30,
    )
    assert found.output.strip() == "", found.output
