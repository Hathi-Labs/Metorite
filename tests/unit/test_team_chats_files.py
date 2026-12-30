"""TC-3a: a chat that read a team chat writes no file that others read (task 6044).

Spec: ``project-docs/specs/team_chats.md`` §6.1. Only a person whom the admin
names may read a group (D271). ``agent-data/`` is the memory of an agent: each
later run reads it with ``recall_notes``, and the dir of a shared agent is one
folder for every member of the organization. ``save_note`` refuses in a chat
that read outside text. ``write_artifact`` wrote the same file with no card.

The rule is ``write_artifact.team_chat_write_refusal``. This file proves it
through each writer of a working dir: ``write_artifact``, the delivery of a
delegated run, ``documents.save_outputs`` (``make_document``, the reports and
the sheets), ``TenantFileStore`` (the file tools of a sandboxed run) and
``chat_inputs.save_chat_input`` (the save of a mail file and of a file of a
group, FILES-3c).

Mutations, each red here (R7): drop the call from one of the five writers; test
the path that the model sent and not the resolved one; leave ``agent-data/`` of
a personal dir open; read a fault as clear; refuse a file in the chat's own
folder; refuse in a chat that read no team chat.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
from importlib import import_module
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_skills import egress
from acb_skills.agent_paths import thread_slug

# acb_skills/__init__ rebinds the name to the function, so import the module.
wa = import_module("acb_skills.write_artifact")

ORG = "6044bbbb-0000-4000-8000-000000000001"
SHARED = f"o:{ORG}"
CHAT = "tc3a-files-chat"
MEMBER = "alice@tc3a.test"
OWN = thread_slug(CHAT)
READ, CLEAR, UNKNOWN = (egress.TeamChatState.READ, egress.TeamChatState.CLEAR,
                        egress.TeamChatState.UNKNOWN)

#: Each way to name a shared file. ``agent-data/`` first, then the rest of the
#: dir of a shared agent.
AGENT_DATA = (
    "agent-data/group.md", "/agent-data/group.md", "./agent-data/group.md",
    "agent-data\\group.md", "agent-data/./group.md", "agent-data/x/../group.md",
    "outputs/../agent-data/group.md", "inputs/../agent-data/group.md",
    "outputs\\..\\agent-data\\group.md", "agent-data/skills/groups/SKILL.md",
    f"outputs/{OWN}/../../agent-data/group.md",
)
SHARED_DIR = ("outputs/../group.md", "inputs/../instructions.md")
#: The chat's own folder, in the dir of a shared agent.
OWN_FILES = ("report.md", "outputs/report.md", "inputs/list.csv", "outputs/a/b.md",
             f"outputs/{OWN}/report.md", "agent-data/../outputs/report.md")


@pytest.fixture
def chat(tmp_path, monkeypatch) -> Any:
    """A run in the dir of a shared agent. ``chat.state`` is what the column
    says, and ``chat.asked`` counts the reads of it."""
    from acb_common.db import bind_tenant, release_tenant

    class _Chat:
        root = tmp_path
        state: Any = READ
        asked = 0

        async def read(self, _ctx: Any = None) -> Any:
            self.asked += 1
            return self.state

        def bind(self, **ctx: Any) -> None:
            wa.bind_artifact_context(**{
                "session_id": CHAT, "member": MEMBER, "agent_name": "orchestrator",
                "workspace_root": str(tmp_path), "instance": SHARED, **ctx})

        def files(self) -> list[str]:
            return sorted(p.relative_to(tmp_path).as_posix()
                          for p in tmp_path.rglob("*") if p.is_file())

    async def _nothing(*_a: Any, **_k: Any) -> None:
        return None

    @contextlib.asynccontextmanager
    async def _no_broker(_root: Any):
        yield False

    monkeypatch.setattr(wa, "_notify", _nothing)
    monkeypatch.setattr(wa, "mirror_to_blob_store", _nothing)
    monkeypatch.setattr(wa, "_chat_dir_guard", _no_broker)
    one = _Chat()
    monkeypatch.setattr(egress, "team_chat_state", one.read)
    token = bind_tenant(ORG)
    try:
        with wa.artifact_context_scope():
            one.bind()
            yield one
    finally:
        release_tenant(token)


# ── write_artifact ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("path", [*AGENT_DATA, *SHARED_DIR])
async def test_a_shared_file_is_refused(chat, path: str) -> None:
    out = await wa.write_artifact(path, "The group said: we lose the customer.")
    assert "team chat" in out["error"], out
    assert chat.files() == []


@pytest.mark.parametrize("path", [*AGENT_DATA, *SHARED_DIR])
async def test_a_chat_that_nobody_could_check_is_refused(chat, path: str) -> None:
    chat.state = UNKNOWN
    out = await wa.write_artifact(path, "x")
    assert wa.CHAT_NOT_CHECKED in out["error"] and "team chat" not in out["error"]
    assert chat.files() == []


@pytest.mark.parametrize("path", OWN_FILES)
async def test_a_file_of_the_chat_is_written_and_costs_no_read(chat, path: str) -> None:
    out = await wa.write_artifact(path, "x")
    assert "error" not in out, out
    assert out["path"].split("/")[:2] in (["outputs", OWN], ["inputs", OWN])
    assert chat.files() == [out["path"]] and chat.asked == 0


@pytest.mark.parametrize("path", ["agent-data/group.md", "outputs/../agent-data/group.md",
                                  "outputs/../group.md"])
async def test_another_chat_writes_as_before(chat, path: str) -> None:
    """Item 4. A chat that read mail, and one that read nothing."""
    chat.state = CLEAR
    assert await egress.mark_untrusted_answer()
    out = await wa.write_artifact(path, "x")
    assert "error" not in out, out
    assert chat.files() == [out["path"]]


def _link(target: Path, at: Path) -> None:
    try:
        os.symlink(target, at, target_is_directory=True)
    except OSError:
        import _winapi  # type: ignore[import-not-found]

        _winapi.CreateJunction(str(target), str(at))


async def test_a_link_reads_as_the_folder_that_it_reaches(chat, tmp_path_factory) -> None:
    """A link in the chat's own folder, to a shared folder of the dir, and to a
    folder outside it. The second is refused in every chat."""
    outside = tmp_path_factory.mktemp("outside")
    (chat.root / "agent-data").mkdir()
    own = chat.root / "outputs" / OWN
    own.mkdir(parents=True)
    _link(chat.root / "agent-data", own / "notes")
    _link(outside, own / "away")
    out = await wa.write_artifact("outputs/notes/group.md", "x")
    assert "team chat" in out["error"], out
    chat.state = CLEAR
    out = await wa.write_artifact("outputs/away/group.md", "x")
    assert "escapes" in out["error"], out
    assert list((chat.root / "agent-data").iterdir()) == [] == list(outside.iterdir())


@pytest.mark.parametrize("instance", ["u:alice@tc3a.test", "t:sales", "", None])
async def test_agent_data_is_refused_in_each_dir(chat, instance: str | None) -> None:
    """A personal dir is the member's own, and a later chat of the member can
    be a shared one."""
    chat.bind(instance=instance)
    out = await wa.write_artifact("agent-data/group.md", "x")
    assert "team chat" in out["error"]
    assert chat.files() == []


@pytest.mark.parametrize(("instance", "refused"), [
    ("u:alice@tc3a.test", False), ("t:sales", True), ("", True),
])
async def test_a_flat_folder_is_free_only_in_a_personal_dir(chat, instance, refused) -> None:
    chat.bind(instance=instance)
    out = await wa.write_artifact("outputs/report.md", "x")
    assert ("error" in out) is refused, out


@pytest.mark.parametrize("instance", [SHARED, "u:alice@tc3a.test", "t:sales", ""])
async def test_the_folder_that_the_text_names_is_free(chat, instance: str) -> None:
    """The flat ``outputs/`` of a team dir is refused too, so the text names
    the folder of the chat there."""
    chat.bind(instance=instance)
    said = (await wa.write_artifact("agent-data/group.md", "x"))["error"]
    folder = said.partition("Save it in ")[2].partition(" instead")[0]
    assert folder == ("outputs/" if instance[:2] in ("o:", "u:") else f"outputs/{OWN}/")
    out = await wa.write_artifact(f"{folder}group.md", "x")
    assert "error" not in out, out


# ── A delegated run ─────────────────────────────────────────────────────────


@pytest.fixture
def delegated(chat) -> Any:
    """A run that the marked chat started, in a dir of its own."""
    own = chat.root / "sub"
    target = chat.root / "asked"
    own.mkdir()
    target.mkdir()
    chat.bind(session_id="its-own-run-id", agent_name="projects-assistant",
              workspace_root=str(own), sub_run=True,
              deliver_to={"session_id": CHAT, "workspace_root": str(target),
                          "agent_name": "orchestrator", "instance": SHARED})
    return chat


async def test_a_delegated_run_writes_no_shared_file(delegated) -> None:
    out = await wa.write_artifact("agent-data/group.md", "x")
    assert "team chat" in out["error"]
    assert delegated.files() == []


async def test_a_delegated_run_delivers_to_the_chat(delegated) -> None:
    out = await wa.write_artifact("outputs/report.md", "x")
    assert "error" not in out, out
    assert delegated.files() == [f"asked/outputs/{OWN}/report.md"]


async def test_a_delegated_run_delivers_to_no_shared_dir(delegated) -> None:
    target = delegated.root / "asked"
    delegated.bind(session_id="its-own-run-id", workspace_root=str(delegated.root / "sub"),
                   deliver_to={"session_id": CHAT, "workspace_root": str(target),
                               "agent_name": "orchestrator", "instance": "t:sales"})
    out = await wa.write_artifact("outputs/report.md", "x")
    assert "team chat" in out["error"]
    assert delegated.files() == []


# ── The documents ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(("instance", "refused"), [(SHARED, False), ("t:sales", True)])
async def test_a_document_goes_to_the_chat_only(chat, instance, refused) -> None:
    from acb_skills.documents import save_outputs

    chat.bind(instance=instance)
    out = await save_outputs("plan", (".md",), lambda rels: {".md": b"x"}, announce=False)
    await asyncio.sleep(0)
    assert ("error" in out) is refused, out
    assert chat.files() == ([] if refused else [f"outputs/{OWN}/plan.md"])


# ── The file tools of a sandboxed run ───────────────────────────────────────


class _Guard:
    @contextlib.asynccontextmanager
    async def hold(self):
        yield

    async def prepare(self) -> None:
        return None

    def writes_refused(self) -> bool:
        return False


def _store(root: Path, instance: str = SHARED) -> Any:
    from acb_skills.tenant_file_store import TenantFileStore

    run_data = root / ".run-data"
    run_data.mkdir(exist_ok=True)
    (root / "outputs" / OWN).mkdir(parents=True, exist_ok=True)
    (root / "agent-data").mkdir(exist_ok=True)
    return TenantFileStore(workspace=root, outputs_rel=f"outputs/{OWN}", run_data=run_data,
                           guard=_Guard(), member=MEMBER, instance=instance)


@pytest.mark.parametrize("instance", [SHARED, "t:sales", "u:alice@tc3a.test"])
async def test_a_file_tool_writes_no_shared_file(chat, instance: str) -> None:
    store = _store(chat.root, instance)
    for path in ("agent-data/group.md", "agent-data/skills/groups/SKILL.md"):
        with pytest.raises(ValueError, match="team chat"):
            await store.write(path, "x")
    assert chat.files() == []


async def test_a_file_tool_writes_in_the_chat(chat) -> None:
    await _store(chat.root).write("outputs/report.md", "x")
    assert chat.files() == [f"outputs/{OWN}/report.md"]
    assert chat.asked == 0


async def test_a_file_tool_of_another_chat_writes_as_before(chat) -> None:
    chat.state = CLEAR
    await _store(chat.root).write("agent-data/notes.md", "x")
    assert chat.files() == ["agent-data/notes.md"]


# ── The save of a file that a tool fetched (FILES-3c) ───────────────────────


@pytest.mark.parametrize(("instance", "state", "words"), [
    ("t:sales", READ, "TEAM_CHAT_SAVE_REFUSED"), ("", READ, "TEAM_CHAT_SAVE_REFUSED"),
    (None, READ, "TEAM_CHAT_SAVE_REFUSED"), ("t:sales", UNKNOWN, "CHAT_SAVE_NOT_CHECKED"),
    ("", UNKNOWN, "CHAT_SAVE_NOT_CHECKED"),
])
async def test_a_save_goes_to_no_folder_that_others_read(chat, instance, state, words) -> None:
    from acb_skills import chat_inputs as ci

    chat.bind(instance=instance)
    chat.state = state
    assert await ci.save_chat_input("Offer.pdf", b"%PDF-") == {"error": getattr(ci, words)}
    assert chat.files() == []
    # The folder that the words of a writer name is not one that a save can take.
    assert "outputs/" not in getattr(ci, words)


@pytest.mark.parametrize(("instance", "folder"), [
    (SHARED, f"inputs/{OWN}"), ("u:alice@tc3a.test", "inputs")])
@pytest.mark.parametrize("state", [READ, UNKNOWN])
async def test_a_save_goes_to_the_folder_of_the_chat(chat, instance, folder, state) -> None:
    from acb_skills import chat_inputs as ci

    chat.bind(instance=instance)
    chat.state = state
    assert (await ci.save_chat_input("Offer.pdf", b"%PDF-"))["path"] == f"{folder}/Offer.pdf"
    assert chat.files() == [f"{folder}/Offer.pdf"] and chat.asked == 0


@pytest.mark.parametrize("instance", ["t:sales", ""])
async def test_a_save_of_another_chat_is_as_before(chat, instance) -> None:
    from acb_skills import chat_inputs as ci

    chat.bind(instance=instance)
    chat.state = CLEAR
    assert (await ci.save_chat_input("Offer.pdf", b"%PDF-"))["path"] == "inputs/Offer.pdf"


# ── save_note needs no call of the rule ─────────────────────────────────────


async def test_a_note_is_a_store_write() -> None:
    """The gate of the tool holds it, so the rule is not in ``note_tools``."""
    assert "save_note" in egress.STORE_WRITES
