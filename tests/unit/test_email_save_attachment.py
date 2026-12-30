"""FILES-1 (task 5624): the chat keeps the ORIGINAL file of an email attachment.

The owner asked a chat for a zip of two notices, and got two text copies:
``read_email_attachment`` gave words only. With ``save_file`` it puts the bytes
of the download route into the chat's upload folder (``inputs/<thread slug>/``
in a shared agent's dir). It is one tool with one
more argument, not a new tool: a new email tool would push the Email pack past
the tool cap of a request (``test_projects_packs.py``, ``test_pack_room.py``).

R7 fences named here:

* the saved file equals the provider bytes, and a zip of two saved files holds
  the two originals;
* a second chat cannot name the file;
* a name with ``..`` is refused, and so is a folder that goes through a link;
* the blob row names the agent of the chat's working dir, not the pack owner;
* with ``EMAIL_SAVE_ATTACHMENT_ORGS`` empty the tool is as before, and nothing
  saves; on, the tool list keeps the same names.

Run::

    uv run pytest tests/unit/test_email_save_attachment.py -v
"""
from __future__ import annotations

import asyncio
import importlib
import importlib.util
import inspect
import io
import os
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings
from acb_skills import chat_inputs as ci

wa = importlib.import_module("acb_skills.write_artifact")
pa = importlib.import_module("acb_skills.package_artifacts")

_AGENT = Path(__file__).resolve().parents[2] / "apps/agents/agent-email-assistant/agents.py"


def _load_agents():
    spec = importlib.util.spec_from_file_location("ea_save_attachment", _AGENT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


agents = _load_agents()

ORG = "11111111-1111-4111-8111-111111111111"
CHAT = "22222222-2222-4222-8222-222222222222"
OTHER_CHAT = "33333333-3333-4333-8333-333333333333"
MAIL_ID = "44444444-4444-4444-8444-444444444444"
A_ID = "55555555-5555-4555-8555-555555555555"
B_ID = "66666666-6666-4666-8666-666666666666"
# Bytes that no text path keeps: a NUL, a CR and a high byte.
PDF_A = b"%PDF-1.7\x00\r\n\xff notice A"
PDF_B = b"%PDF-1.7\x00\r\n\xfe notice B"


class _Gateway:
    """One mail with two files, and the download route."""

    def __init__(self) -> None:
        self.names = {A_ID: "Notice A.pdf", B_ID: "Notice B.pdf"}
        self.bytes = {A_ID: PDF_A, B_ID: PDF_B}
        self.sizes: dict[str, int] = {}
        self.downloads: list[str] = []

    async def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return {"attachments": [
            {"id": k, "filename": v, "size_bytes": self.sizes.get(k, len(self.bytes[k]))}
            for k, v in self.names.items()
        ]}

    async def request(self, method: str, path: str, **_kw: Any) -> Any:
        assert method == "GET" and path.endswith("/download"), path
        self.downloads.append(path)
        return SimpleNamespace(content=self.bytes[path.split("/")[-2]])


@pytest.fixture()
def gw(monkeypatch: pytest.MonkeyPatch) -> _Gateway:
    g = _Gateway()
    monkeypatch.setattr(agents, "_get", g.get)
    monkeypatch.setattr(agents, "_request", g.request)
    return g


@pytest.fixture()
def seen(monkeypatch: pytest.MonkeyPatch) -> dict[str, list]:
    """The blob mirror and the card, recorded."""
    out: dict[str, list] = {"mirrored": [], "cards": []}

    async def mirror(rel: str, data: bytes, **kw: Any) -> None:
        out["mirrored"].append((rel, data, (kw.get("target") or {}).get("agent_name")))

    async def notify(*, artifact: dict, **_kw: Any) -> None:
        out["cards"].append((artifact["path"], artifact["size"]))

    monkeypatch.setattr(wa, "mirror_to_blob_store", mirror)
    monkeypatch.setattr(wa, "_notify", notify)
    return out


@pytest.fixture()
def flag(monkeypatch: pytest.MonkeyPatch):
    def _set(value: str) -> None:
        monkeypatch.setattr(get_settings(), "email_save_attachment_orgs", value, raising=False)

    _set("*")
    return _set


@pytest.fixture()
def ws(tmp_path: Path) -> Path:
    """The tenant dir of the one assistant: ``state/<agent>/<slug>``."""
    root = tmp_path / "state" / "orchestrator" / "o-dir"
    root.mkdir(parents=True)
    return root


async def save(email_id: str, attachment: str) -> str:
    """The tool as an org on the flag holds it."""
    return await agents._read_or_save_email_attachment(email_id, attachment, save_file=True)


def _bind(ws: Path, chat: str = CHAT, **more: Any) -> None:
    # agent_name is the OWNER of the pack, as `tool_packs.owner_scope` binds it.
    wa.bind_artifact_context(
        workspace_root=str(ws), session_id=chat, instance=f"o:{ORG}",
        agent_name="email-assistant", member="member@contoso.test", **more,
    )


def _run(coro_fn) -> Any:
    async def _go():
        with wa.artifact_context_scope():
            out = await coro_fn()
            rest = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
            await asyncio.gather(*rest, return_exceptions=True)
            return out

    return asyncio.run(_go())


def _slug(chat: str = CHAT) -> str:
    from acb_skills.agent_paths import thread_slug

    return thread_slug(chat)


def _files(ws: Path) -> list[str]:
    return sorted(p.relative_to(ws).as_posix() for p in ws.rglob("*") if p.is_file())


def test_the_zip_holds_the_original_bytes_of_two_attachments(
    gw: _Gateway, seen: dict, flag: Any, ws: Path,
) -> None:
    async def go():
        _bind(ws)
        first = await save(MAIL_ID, "Notice A.pdf")
        second = await save(MAIL_ID, B_ID)
        paths = [f"inputs/{_slug()}/Notice A.pdf", f"inputs/{_slug()}/Notice B.pdf"]
        return first, second, paths, await pa.package_artifacts(paths, "notices")

    first, second, paths, zipped = _run(go)
    assert (ws / paths[0]).read_bytes() == PDF_A
    assert (ws / paths[1]).read_bytes() == PDF_B
    assert paths[0] in first and paths[1] in second
    assert "%PDF" not in first + second, "the bytes never reach the model"
    assert gw.downloads == [
        f"/email/attachments/{A_ID}/download", f"/email/attachments/{B_ID}/download",
    ]
    with zipfile.ZipFile(io.BytesIO((ws / zipped["path"]).read_bytes())) as zf:
        got = {Path(n).name: zf.read(n) for n in zf.namelist()}
    assert got == {"Notice A.pdf": PDF_A, "Notice B.pdf": PDF_B}
    # The row names the agent of the working dir, so the chat finds it again.
    assert seen["mirrored"][0] == (paths[0], PDF_A, "orchestrator")
    assert (paths[0], len(PDF_A)) in seen["cards"]


def test_a_second_chat_cannot_name_the_file(
    gw: _Gateway, seen: dict, flag: Any, ws: Path,
) -> None:
    async def one():
        _bind(ws)
        return await save(MAIL_ID, A_ID)

    _run(one)

    async def zip_from_another_chat():
        _bind(ws, OTHER_CHAT)
        return await pa.package_artifacts([f"inputs/{_slug()}/Notice A.pdf"])

    out = _run(zip_from_another_chat)
    assert "another chat" in out["error"]


def test_a_second_save_keeps_one_file_and_a_new_file_gets_a_new_name(
    gw: _Gateway, seen: dict, flag: Any, ws: Path,
) -> None:
    async def one():
        _bind(ws)
        return await save(MAIL_ID, A_ID)

    _run(one)
    _run(one)
    assert _files(ws) == [f"inputs/{_slug()}/Notice A.pdf"]
    gw.bytes[A_ID] = PDF_B
    _run(one)
    assert (ws / f"inputs/{_slug()}/Notice A.pdf").read_bytes() == PDF_A, "never replaced"
    assert (ws / f"inputs/{_slug()}/Notice A (1).pdf").read_bytes() == PDF_B
    _run(one)
    assert len(_files(ws)) == 2, "a repeat of the second file adds no third copy"


def test_a_personal_dir_keeps_the_upload_folder(
    gw: _Gateway, seen: dict, flag: Any, tmp_path: Path,
) -> None:
    """A thread folder there would outlive the delete of its chat."""
    mine = tmp_path / "state" / "email-assistant" / "u-dir"
    mine.mkdir(parents=True)

    async def one():
        with wa.artifact_context_scope():
            wa.bind_artifact_context(
                workspace_root=str(mine), session_id=CHAT, instance="u:member@contoso.test",
                agent_name="email-assistant", member="member@contoso.test",
            )
            return await save(MAIL_ID, A_ID)

    assert "inputs/Notice A.pdf" in _run(one)
    assert _files(mine) == ["inputs/Notice A.pdf"]


@pytest.mark.parametrize("name", ["../evil.pdf", "a/../../evil.pdf", "..\\evil.pdf", ".."])
def test_a_name_that_climbs_is_refused(
    gw: _Gateway, seen: dict, flag: Any, ws: Path, name: str,
) -> None:
    gw.names[A_ID] = name

    async def one():
        _bind(ws)
        return await save(MAIL_ID, A_ID)

    assert "nothing was saved" in _run(one)
    assert _files(ws) == [] and not seen["mirrored"] and not seen["cards"]


@pytest.mark.parametrize("name", [".env", "my-credentials.txt", "id_rsa"])
def test_a_hidden_or_secret_name_is_refused(
    gw: _Gateway, seen: dict, flag: Any, ws: Path, name: str,
) -> None:
    gw.names[A_ID] = name

    async def one():
        _bind(ws)
        return await save(MAIL_ID, A_ID)

    assert "never kept" in _run(one)
    assert _files(ws) == []


@pytest.mark.parametrize(("name", "saved"), [
    ("Invoice 12/2026.pdf", "Invoice 12_2026.pdf"),
    ("Re: terms?.pdf", "Re_ terms_.pdf"),
    ("CON.pdf", "_CON.pdf"),
    ("", "attachment"),
])
def test_any_other_name_is_cleaned(name: str, saved: str) -> None:
    assert ci.input_name(name) == saved


def test_a_long_name_keeps_its_suffix() -> None:
    got = ci.input_name("é" * 400 + ".pdf")
    assert got is not None and got.endswith(".pdf") and len(got.encode()) <= 180


@pytest.mark.skipif(os.name == "nt", reason="a symlink needs a right on Windows")
def test_a_folder_that_goes_through_a_link_is_refused(
    gw: _Gateway, seen: dict, flag: Any, ws: Path, tmp_path: Path,
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (ws / "inputs").mkdir()
    (ws / "inputs" / _slug()).symlink_to(outside, target_is_directory=True)

    async def one():
        _bind(ws)
        return await save(MAIL_ID, A_ID)

    assert "link" in _run(one)
    assert list(outside.iterdir()) == []


@pytest.mark.parametrize("stored_size", [True, False])
def test_a_file_over_the_cap_is_not_saved(
    gw: _Gateway, seen: dict, flag: Any, ws: Path,
    monkeypatch: pytest.MonkeyPatch, stored_size: bool,
) -> None:
    monkeypatch.setattr(ci, "MAX_INPUT_BYTES", 8)
    if not stored_size:
        gw.sizes[A_ID] = 0

    async def one():
        _bind(ws)
        return await save(MAIL_ID, A_ID)

    assert "larger than" in _run(one)
    assert _files(ws) == []
    assert bool(gw.downloads) is (not stored_size), "a stored size stops before the fetch"


def test_the_cap_is_the_cap_of_a_chat_upload() -> None:
    from gateway.routes import workspace

    assert ci.MAX_INPUT_BYTES == workspace._MAX_UPLOAD_BYTES


@pytest.mark.parametrize("more", [
    {"batch_thread": True}, {wa.DELIVER_TO: {"workspace_root": "x"}},
])
def test_a_run_with_no_chat_of_its_own_saves_nothing(
    gw: _Gateway, seen: dict, flag: Any, ws: Path, more: dict,
) -> None:
    async def one():
        _bind(ws, **more)
        return await save(MAIL_ID, A_ID)

    _run(one)
    assert _files(ws) == []


@pytest.mark.parametrize(("instance", "state", "saves"), [
    ("t:sales", "READ", False), ("", "READ", False), ("t:sales", "UNKNOWN", False),
    ("t:sales", "CLEAR", True), (f"o:{ORG}", "READ", True), ("u:member@contoso.test", "READ", True),
])
def test_a_chat_that_read_a_team_chat_saves_mail_where_nobody_else_reads(
    gw: _Gateway, seen: dict, flag: Any, ws: Path, monkeypatch: pytest.MonkeyPatch,
    instance: str, state: str, saves: bool,
) -> None:
    """FILES-3c (``team_chats.md`` §7.15.7 item 13). Mutation: drop
    ``team_chat_write_refusal`` from ``save_chat_input`` -> red."""
    from acb_skills import egress

    async def read(_ctx: Any = None) -> Any:
        return egress.TeamChatState[state]

    monkeypatch.setattr(egress, "team_chat_state", read)

    async def one():
        wa.bind_artifact_context(
            workspace_root=str(ws), session_id=CHAT, instance=instance,
            agent_name="email-assistant", member="member@contoso.test")
        return await save(MAIL_ID, A_ID)

    said = _run(one)
    if saves:
        assert "Saved the original file" in said and len(_files(ws)) == 1
        return
    assert said == (ci.CHAT_SAVE_NOT_CHECKED if state == "UNKNOWN" else ci.TEAM_CHAT_SAVE_REFUSED)
    assert _files(ws) == [] and not seen["mirrored"] and not seen["cards"]


def _built(name: str = "read_email_attachment") -> Any:
    found = [fn for fn in agents._agent_tools() if fn.__name__ == name]
    assert len(found) == 1, "one tool of that name"
    return found[0]


def _params() -> list[str]:
    return list(inspect.signature(_built()).parameters)


def test_the_flag_off_keeps_the_read_tool_and_saves_nothing(
    gw: _Gateway, seen: dict, flag: Any, ws: Path,
) -> None:
    flag("")

    async def one():
        _bind(ws)
        return await save(MAIL_ID, A_ID)

    assert "not on" in _run(one)
    assert not gw.downloads and _files(ws) == []
    assert _params() == ["email_id", "attachment", "offset"]
    # The read tool, in the form that ATTACHMENT_OCR gives (task 6040).
    from acb_skills.attachment_ocr import ocr_words

    assert _built().__doc__ == ocr_words(
        agents.read_email_attachment.__doc__, agents._OCR_OFF, agents._OCR_ON)


def test_the_flag_on_adds_save_file_and_no_tool(
    gw: _Gateway, seen: dict, flag: Any, ws: Path,
) -> None:
    flag("")
    off = [fn.__name__ for fn in agents._agent_tools()]
    flag("*")
    assert [fn.__name__ for fn in agents._agent_tools()] == off
    assert _params() == ["email_id", "attachment", "offset", "save_file"]

    async def one():
        _bind(ws)
        return await _built()(email_id=MAIL_ID, attachment=A_ID, save_file=True)

    assert "Saved the original file" in _run(one)
    assert (ws / f"inputs/{_slug()}/Notice A.pdf").read_bytes() == PDF_A


def test_the_flag_names_organizations(flag: Any) -> None:
    flag(f" {ORG} ")
    assert ci.save_attachment_on(ORG) is True
    assert ci.save_attachment_on(OTHER_CHAT) is False
    assert ci.save_attachment_on() is False, "no bound tenant"
    flag("*")
    assert ci.save_attachment_on() is True
