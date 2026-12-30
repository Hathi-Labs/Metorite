"""WS-STU BRAIN-3: Mira makes the PDF of one record from the chat, the hermetic half.

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-3.md``. The door runs whole over
the fake store of ``test_studio_document_render.py``, with a fake request
store. That session logs each open, close and SAVEPOINT, so a test reads the
order of the steps. The tool half runs over a fake ``_send``. The R8 twin,
on a real Postgres with two orgs, is ``test_studio_chat_render_r8.py``.

Each test names its mutation. The builder ran each one on 2026-12-23.
"""

from __future__ import annotations

import ast
import inspect
import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings, studio_flags
from acb_common.no_person import no_person_scope
from acb_common.studio_manifest import OBJECT_OP_CLASSES, parse_uses
from acb_skills import studio_tools as st
from gateway import app_requests, pdf_render
from gateway.routes.studio import invoke
from gateway.studio import objects_store

from tests.unit import test_studio_document_render as dr
from tests.unit.test_studio_document_render import rw  # noqa: F401

RID = str(uuid.uuid4())
#: The record of the ask, then the live version of the app (BRAIN-F1).
STAMP = f"{dr.NOW.isoformat()} app_version=1"
FID = str(uuid.uuid4())
PID = str(uuid.uuid4())
REC = str(uuid.uuid4())
RENDER = parse_uses("object:invoice.render")


# ── The door ───────────────────────────────────────────────────────────────


@pytest.fixture
def chat(rw, monkeypatch):  # noqa: F811
    """The render world with the flags on and one approved request. ``refuses`` is
    the reason of a spend that finds no row."""
    w = rw
    monkeypatch.setattr(get_settings(), "app_requests_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_chat_render_orgs", "*")
    w.refuses, w.closed, w.opened, w.close_finds = None, [], [], True
    w.call = {"body": {"id": w.rid, "field": "pdf"}, "if_match": STAMP}

    async def read(_db: Any, **_k: Any) -> Any:
        return {"call": w.call}

    async def spend(_db: Any, **_k: Any) -> Any:
        w.log.append("spend")
        return None if w.refuses else SimpleNamespace(call=w.call)

    async def classify(_db: Any, **_k: Any) -> str:
        return w.refuses or "spent"

    async def close(_db: Any, **kw: Any) -> bool:
        w.log.append("close_unrun")
        w.closed.append(kw["code"])
        return w.close_finds

    async def find(_db: Any, **_k: Any) -> None:
        return None

    async def open_(_db: Any, **kw: Any) -> Any:
        w.opened.append(kw)
        return app_requests.Opened(RID, str(uuid.uuid4()), "awaiting", "2099-01-01", True)

    async def names(_db: Any, **kw: Any) -> Any:
        return {pair: "old.pdf" for pair in kw["wanted"]}

    monkeypatch.setattr(app_requests, "read_request", read)
    monkeypatch.setattr(app_requests, "close_unrun", close)
    monkeypatch.setattr(app_requests, "open_studio_request", find)
    monkeypatch.setattr(app_requests, "open_request", open_)
    monkeypatch.setattr(invoke.store, "spend", spend)
    monkeypatch.setattr(invoke.store, "classify_refusal", classify)
    monkeypatch.setattr(invoke.files_store, "held_names", names)

    async def apply_writes(db: Any, actor: str, *, via: Any = None, **kw: Any) -> Any:
        w.via = via
        return await w.apply_writes(db, actor, **kw)

    monkeypatch.setattr(invoke.objects_store, "apply_writes", apply_writes)
    return w


def _ask(w: Any, body: Any = None) -> Any:
    return dr._render(w, body, signed=False, query="?ask=1")


def _spend(w: Any) -> Any:
    return dr._render(w, signed=False, query=f"?request_id={RID}")


def test_an_ask_runs_the_checks_and_starts_no_child(chat) -> None:
    """Check 1. Mutation: drop ``_render_read`` of the ask, or build the PDF there -> red."""
    w = chat
    w.record.data["pdf"] = {"id": FID}
    r = _ask(w)
    assert r.status_code == 202 and r.json()["request_id"] == RID, r.text
    (kw,) = w.opened
    assert kw["cls"] == "B" and kw["call"]["body"] == {"id": w.rid, "field": "pdf"}
    assert kw["call"]["if_match"] == STAMP
    assert "invoice" in kw["title"] and "field pdf" in kw["title"] and "old.pdf" not in kw["title"]
    assert kw["files"] == [{"field": "pdf", "change": "remove", "name": "old.pdf"}]
    assert w.renders == [] and w.puts == [] and "spend" not in w.log
    assert [a["detail"]["outcome"] for a in w.audits_in] == ["asked"]
    assert kw["class_line"] == "You cannot undo this: the old file is deleted."
    # A bad ask opens no card.
    for body in ({"id": w.rid, "field": "title"}, {"id": w.rid}, {"id": "x", "field": "pdf"}):
        assert _ask(w, body).status_code == 422
    assert len(w.opened) == 1


def test_the_pdf_is_made_with_no_session_and_the_spend_sits_with_the_write(chat) -> None:
    """Care point 1. Mutation: render inside session A, or spend outside the SAVEPOINT of
    the write -> red. Mutation: read the body of a resend -> red."""
    w = chat
    r = _spend(w)
    assert r.status_code == 200, r.text
    (render,) = w.renders
    assert render["open"] == 0 and render["slots"] == {} and "body" not in w.log
    b = w.log[w.log.index("render_pdf"):]
    steps = [x for x in b if x in ("spend", "lock_record", "put_file", "write", "drop",
                                   "audit_in", "savepoint", "release_savepoint", "close")]
    assert steps == ["savepoint", "spend", "lock_record", "savepoint", "put_file", "write", "drop",
                     "release_savepoint", "release_savepoint", "audit_in", "close"]
    a = w.log[:w.log.index("render_pdf")]
    at = a.index("spend")
    assert a[at - 1] == "savepoint" and a[at + 1] == "rollback_savepoint", "the test spend rolls back"
    assert at < a.index("get_record")
    assert w.via == ("agent", RID)
    detail = w.audits_in[-1]["detail"]
    assert detail["request_id"] == RID and detail["outcome"] == "ran"


@pytest.mark.parametrize("why,want", [(k, (v[0], v[1])) for k, v in invoke.SPEND_REFUSALS.items()])
def test_a_request_that_cannot_spend_starts_no_child(chat, why, want) -> None:
    """Check 4. Mutation: return *asked* from ``_approved_render`` at once -> red."""
    chat.refuses = why
    r = _spend(chat)
    assert (r.status_code, dr._code(r)) == want
    assert chat.renders == [] and chat.puts == [] and chat.closed == []


@pytest.mark.parametrize("stamp", ["app_version=1", "not_a_time app_version=1",
                                   "2026-12-01T09:30:01+00:00 app_version=1"])
def test_a_stamp_that_does_not_match_closes_the_request(chat, stamp) -> None:
    """Check 5. It fails closed. Mutation: ``_same_stamp`` returns True -> red."""
    chat.call = {**chat.call, "if_match": stamp}
    r = _spend(chat)
    assert (r.status_code, dr._code(r)) == (409, "record_changed")
    assert chat.closed == ["record_changed"] and chat.renders == []
    assert chat.audits_in[-1]["detail"]["reason"] == "record_changed"


@pytest.mark.parametrize("stamp", [None, "", dr.NOW.isoformat(),
                                   f"{dr.NOW.isoformat()} app_version=2"])
def test_a_card_of_another_version_is_app_changed(chat, stamp) -> None:
    """BRAIN-F1. A call with no version fails closed. Mutation: drop the version compare
    of ``_moved_since_ask`` -> red."""
    chat.call = {**chat.call, "if_match": stamp}
    r = _spend(chat)
    assert (r.status_code, dr._code(r)) == (409, "app_changed"), r.text
    assert r.json()["detail"]["message"] == invoke.APP_CHANGED_ASK_TEXT
    assert chat.closed == ["app_changed"] and chat.renders == [] and chat.puts == []


def test_a_hidden_title_field_gives_no_file_name(chat) -> None:
    """BRAIN-F1. The set of ``reader_hidden_keys`` decides. Mutation: read the held name
    in each case -> red."""
    chat.record.data["pdf"] = {"id": FID}
    chat.hidden = frozenset({"title"})
    assert _ask(chat).status_code == 202
    (kw,) = chat.opened
    assert kw["files"] == [{"field": "pdf", "change": "remove"}]
    assert "old.pdf" not in json.dumps(kw["files"]) and FID not in json.dumps(kw["files"])


def test_only_the_steps_of_a_render_give_via_to_the_store() -> None:
    """BRAIN-F1. ``via`` names the agent and its request in the history. One function calls
    ``_render_store``, and one caller of that function sends a ``via``: the spend. Mutation:
    call ``_render_store`` with a ``via`` in ``_render_write`` -> red."""
    calls: dict[str, list[tuple[str, str | None]]] = {"_render_store": [], "_render_into": []}
    for fn in ast.parse(inspect.getsource(invoke)).body:
        for node in ast.walk(fn):
            name = getattr(node.func, "id", None) if isinstance(node, ast.Call) else None
            if name in calls:
                via = next((ast.unparse(k.value) for k in node.keywords if k.arg == "via"), None)
                calls[name].append((getattr(fn, "name", "?"), via))
    assert calls["_render_store"] == [("_render_into", "via")]
    assert calls["_render_into"] == [
        ("_render_write", None), ("_spend_render", "(AGENT_VIA, str(out.request_id))")]


def test_a_stamp_that_moved_by_another_resend_says_spent(chat) -> None:
    """The other resend wrote the record between the two reads of session A. The close
    finds no approved request. Mutation: drop the ``not await close_unrun`` branch -> red."""
    chat.call, chat.close_finds = {
        **chat.call, "if_match": "2026-12-01T09:30:01+00:00 app_version=1"}, False
    r = _spend(chat)
    assert (r.status_code, dr._code(r)) == (409, "request_spent")


@pytest.mark.parametrize("status,closes", [(429, False), (503, False), (413, True), (422, True)])
def test_a_failed_render_spends_nothing(chat, status, closes) -> None:
    """Check 6. Only a refusal that a second try keeps closes the request. Mutation:
    close at each failed render, or never -> red."""
    chat.render_raises = pdf_render.PdfRenderError("The renderer says no.", status=status)
    r = _spend(chat)
    assert (r.status_code, dr._code(r)) == (status, "render_failed")
    assert chat.puts == [] and chat.closed == (["render_failed"] if closes else [])
    assert chat.log.count("spend") == 1, "the one test spend of session A"


def test_a_busy_store_in_session_b_keeps_the_approval(chat) -> None:
    """Check 6. The write waits too long, so the spend rolls back and nothing closes.
    Mutation: drop the ``_closes_request`` guard of ``_spend_render`` and of
    ``_close_render`` -> red. Each guard alone keeps this case green."""
    chat.write_raises = objects_store.StoreBusy("busy")
    r = _spend(chat)
    assert (r.status_code, dr._code(r)) == (503, "store_busy"), r.text
    b = chat.log[chat.log.index("render_pdf"):]
    assert "spend" in b and "release_savepoint" not in b and "rollback_savepoint" in b
    assert chat.closed == []


def test_only_the_missing_approval_of_a_delegated_render_opens(monkeypatch) -> None:
    """Checks 7 and 10. Mutation: drop any one condition of ``_chat_render_open`` -> red."""
    monkeypatch.setattr(get_settings(), "studio_chat_render_orgs", dr.ORG)
    other = parse_uses("logic:post_entry")

    def opens(ref: Any = RENDER, org: str | None = dr.ORG, **kw: Any) -> bool:
        out = invoke._Outcome(action="slip", **{
            "chat_render": True, "refusal": invoke.APPROVAL_REQUIRED, **kw})
        return invoke._chat_render_open(ref, out, org)

    assert opens()
    for refusal in (None, invoke.READ_ONLY, invoke.SOURCE_NOT_OPEN, invoke.PACKAGE_PAUSED):
        assert not opens(refusal=refusal), refusal
    assert not opens(chat_render=False)
    assert not opens(other), "a logic action stays with B4b"
    assert not opens(org=str(uuid.uuid4())) and not opens(org=None)


async def test_a_workflow_check_never_opens_a_render(chat) -> None:
    """Check 8. A workflow calls ``_check`` with ``delegated=True`` and its own outcome.
    Mutation: read *delegated* and not ``chat_render`` in ``_check`` -> red. Mutation: add
    the render to an executor set -> red."""
    key = ("object", invoke.RENDER_OP)
    assert key not in invoke.DIRECT_EXECUTORS and key not in invoke.DELEGATED_EXECUTORS
    out = invoke._Outcome(action="slip")
    async with chat.session() as db:
        await invoke._check(db, dr.ANA, chat.pid, "slip", out, False, True, org=dr.ORG)
    assert out.refusal == invoke.APPROVAL_REQUIRED
    whole = inspect.getsource(invoke)
    assert whole.count("out.chat_render = ") == 1
    assert "out.chat_render = delegated" in inspect.getsource(invoke.invoke_action)
    assert OBJECT_OP_CLASSES[invoke.RENDER_OP] == "B"


def test_a_run_with_no_person_opens_no_card_and_spends_none(chat) -> None:
    """Nobody sees the card. Mutation: leave the render out of ``_DELEGATED_MODES`` -> red."""
    with no_person_scope():
        got = [_ask(chat), _spend(chat)]
    assert [dr._code(r) for r in got] == ["no_person_present"] * 2
    assert chat.opened == [] and chat.renders == []


@pytest.mark.parametrize("off", ["studio_chat_render_orgs", "app_requests_orgs",
                                 "studio_documents_orgs"])
def test_with_a_flag_off_an_ask_opens_nothing(chat, monkeypatch, off) -> None:
    """Check 10. Mutation: ``chat_render_on`` returns True -> red for the first case."""
    monkeypatch.setattr(get_settings(), off, "")
    want = "source_not_open" if off == "studio_documents_orgs" else "approval_required"
    for r in (_ask(chat), _spend(chat)):
        assert (r.status_code, dr._code(r)) == (403, want)
    assert "body" not in chat.log and chat.opened == [] and chat.renders == []


def test_the_flag_reader_fails_closed(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_chat_render_orgs", f" {dr.ORG.upper()} ,x")
    assert studio_flags.chat_render_on(dr.ORG) and not studio_flags.chat_render_on("y")
    assert not studio_flags.chat_render_on(None) and not studio_flags.chat_render_on("")

    def broken() -> Any:
        raise RuntimeError("no settings")

    monkeypatch.setattr(studio_flags, "get_settings", broken)
    assert not studio_flags.chat_render_on(dr.ORG)


# ── The tool ───────────────────────────────────────────────────────────────


@pytest.fixture
def tool(monkeypatch):
    """The tool over a fake ``_send``: a package read, the member's read of a request,
    and the door. ``calls`` holds each call with its client limit."""
    w = SimpleNamespace(calls=[], uses="object:claim.render", door=None, on=True, actions=[
        {"id": "set_pdf", "uses": "object:claim.render", "set": {"a": 1}},
        *({"id": f"a{i}", "uses": "object:claim.get"} for i in range(80)),
        {"id": "slip", "uses": "object:claim.render"}])

    async def send(method: str, path: str, body: Any, act: str = "", miss: str = "",
                   timeout: float = 15.0, **_k: Any) -> Any:
        w.calls.append((method, path, body, timeout))
        if path.startswith("/agent-access/requests/"):
            return st._Reply(200, {"request_id": RID, "source": "studio", "subject": PID, "call": {
                "method": "POST", "path": f"/studio/apps/{PID}/actions/slip",
                "query": [["uses", w.uses]], "body": {"id": REC, "field": "pdf"}}})
        if method == "GET":
            return st._Reply(200, {"package": {"id": PID, "manifest": {"actions": w.actions}}})
        if w.door is not None:
            return st._Reply(*w.door)
        if "ask=1" in path:
            return st._Reply(202, {"state": "awaiting", "request_id": RID, "expires_at": "2099"})
        return st._Reply(200, {"file": {"id": FID, "name": "Claim — Hotel.pdf", "size_bytes": 9},
                               "record": {"id": REC}})

    monkeypatch.setattr(st, "_send", send)
    monkeypatch.setattr(st, "_chat_render", lambda: w.on)
    return w


def _said(out: dict[str, Any]) -> str:
    return out["errors"][0]["message"]


async def test_the_tool_asks_with_the_id_and_the_field_only(tool) -> None:
    """Points 1 and 2. The action is past the 60th, and a set-action is no render.
    Mutation: read ``_declared_actions`` -> red."""
    out = await st.studio_record_update(PID, "claim", REC, pdf_field="pdf")
    assert out["saved"] is False and out["request_id"] == RID and out["state"] == "awaiting"
    assert tool.calls[-1][:3] == ("POST", f"/studio/apps/{PID}/actions/slip?ask=1",
                                  {"id": REC, "field": "pdf"})
    tool.actions = [{"id": "peek", "uses": "object:claim.get"}]
    out = await st.studio_record_update(PID, "claim", REC, pdf_field="pdf")
    assert "object:claim.render" in _said(out) and tool.calls[-1][0] == "GET"


@pytest.mark.parametrize("args,words", [
    ({"data": {"a": 1}}, "no data"), ({"action": "slip"}, "no action"),
    ({"request_id": RID}, "only the request_id"), ({"pdf_field": "Bad Key"}, "file field"),
    ({"record_id": "x"}, "record_id"), ({"object": ""}, "object"), ({"package_id": "x"}, "")])
async def test_a_bad_ask_of_the_tool_sends_nothing(tool, args, words) -> None:
    """Mutation: drop the data check of ``_record_pdf`` -> red."""
    out = await st.studio_record_update(**{
        "package_id": PID, "object": "claim", "record_id": REC, "pdf_field": "pdf", **args})
    assert out["saved"] is False and words in _said(out) and tool.calls == []


@pytest.mark.parametrize("args", [{}, {"package_id": PID, "object": "claim"}])
async def test_a_resend_of_the_tool_gives_the_ids_the_name_and_the_size(tool, args) -> None:
    """Points 8 and 9. Mutation: drop ``timeout`` -> red. Mutation: return the name with
    no frame -> red. Mutation: drop the flag of ``_record_write`` -> red for the second case."""
    out = await st.studio_record_update(request_id=RID, **args)
    assert out["ok"] and out["saved"], out
    assert tool.calls == [
        ("GET", f"/agent-access/requests/{RID}", None, 15.0),
        ("POST", f"/studio/apps/{PID}/actions/slip?request_id={RID}", None, 45.0)]
    assert {k: out[k] for k in ("package_id", "object", "record_id", "file_id", "size_bytes")} == {
        "package_id": PID, "object": "claim", "record_id": REC, "file_id": FID, "size_bytes": 9}
    lines = out["file_name"].splitlines()
    assert lines[1] == "Claim — Hotel.pdf" and lines[0].startswith("<<<STUDIO FILE ")
    # The stream of the chat cuts a result at 2,000 characters, and the ids survive.
    assert json.dumps(out).index(FID) < 600


async def test_a_plain_update_still_resends_as_a_change(tool) -> None:
    tool.uses = "object:claim.update"
    tool.door = (200, {"record": {"id": REC, "data": {}}})
    out = await st.studio_record_update(request_id=RID)
    assert out["saved"] and "file_id" not in out and tool.calls[-1][3] == 15.0


async def test_the_other_tools_do_not_run_a_render(tool) -> None:
    for fn in (st.studio_record_create, st.studio_record_delete):
        out = await fn(request_id=RID)
        assert _said(out) == st._NOT_A_RECORD_REQUEST
    assert all(c[0] == "GET" for c in tool.calls)


@pytest.mark.parametrize("uses", ["crm.update_deal", "projects.create_task"])
async def test_no_record_tool_runs_a_core_write(tool, uses) -> None:
    """BRAIN-8c: Mira's tools never spend the card of a core write. Mutation: accept each
    ``uses`` in ``_resend_target`` -> red."""
    tool.uses = uses
    for fn in (st.studio_record_create, st.studio_record_update, st.studio_record_delete):
        out = await fn(request_id=RID)
        assert out["saved"] is False and _said(out) == st._NOT_A_RECORD_REQUEST
    assert all(c[0] == "GET" for c in tool.calls)


@pytest.mark.parametrize("door,words,again", [
    ((409, "record_changed"), "Moved.", "no request_id"),
    ((422, "access_denied"), "Moved.", "no request_id"),
    # SHARE-1c-1: ``app_changed`` has a row for a record write. A PDF keeps the door's words.
    ((409, "app_changed"), "Moved.", "no request_id"),
    ((429, "render_failed"), "Moved.", "the approval stays"),
    ((503, "render_failed"), "Moved.", "the approval stays"),
    ((423, "package_paused"), "Moved.", "the approval stays"),
    ((409, "request_spent"), "ran once already", "no request_id"),
    ((409, "request_awaiting"), "has not approved", "only the request_id")])
async def test_each_refusal_says_the_next_step(tool, door, words, again) -> None:
    """Mutation: send each code to ``_write_fail`` -> red."""
    tool.door = (door[0], {"detail": {"code": door[1], "message": "Moved."}})
    out = await st.studio_record_update(request_id=RID)
    assert out["ok"] is False and out["saved"] is False and out["code"] == door[1]
    assert words in _said(out) and again in _said(out)


async def test_a_200_of_another_shape_is_not_a_made_pdf(tool) -> None:
    for data in ({}, {"file": {"id": FID}, "record": {"id": REC}}, {"record": {"id": REC}}):
        tool.door = (200, data)
        assert (await st.studio_record_update(request_id=RID))["saved"] is False


async def test_with_the_flag_off_the_tool_refuses_the_pdf(tool) -> None:
    """Check 10. Mutation: drop the check of ``_record_pdf`` or of ``_render_of`` -> red."""
    tool.on = False
    out = await st.studio_record_update(PID, "claim", REC, pdf_field="pdf")
    assert _said(out) == st._PDF_OFF and tool.calls == []
    out = await st.studio_record_update(request_id=RID)
    assert _said(out) == st._NOT_A_RECORD_REQUEST
    assert [c[0] for c in tool.calls] == ["GET"]


def test_the_flag_of_the_tool_reads_the_org_of_the_run(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_chat_render_orgs", dr.ORG)
    monkeypatch.setattr(st, "_run_org", lambda: dr.ORG)
    assert st._chat_render()
    monkeypatch.setattr(st, "_run_org", lambda: "")
    assert not st._chat_render()


def test_no_tool_was_added() -> None:
    """Check 11. The mode is an argument. ``test_studio_split_matrix.py`` holds the count
    of each turn at 110. Mutation: add a render tool -> red here and there."""
    assert [t.__name__ for t in st.STUDIO_RECORD_TOOLS] == [
        "studio_package_get", "studio_record_list", "studio_record_create",
        "studio_record_update", "studio_record_delete", "studio_app_read"]
    assert "pdf_field" in inspect.signature(st.studio_record_update).parameters
