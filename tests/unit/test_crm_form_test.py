"""CRM-M10-UX-4 (task 5014): the test submit of a web form, with no database.

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms", the
"UX-4 build notes". Code: ``gateway/routes/crm/form_test.py`` and the write
helper ``public_form.write_post``. The real-database half is
``test_crm_form_test_r8.py``.

Mutations this file catches (R7):

* a second route path or a route with no flag gate -> ``test_the_route``;
* an admin check after the body or the session ->
  ``test_the_admin_check_comes_before_the_body_and_the_session``;
* a gate out of the order of the spec -> ``test_the_gates_run_in_the_order_of_the_spec``;
* a savepoint that a raise, a refusal or a clean end leaves in place ->
  ``TestTheSavepoint``;
* a second copy of the write of a post -> ``test_the_door_and_the_test_call_one_write_helper``;
* an id, an owner or a value of a match in the answer ->
  ``test_a_linked_or_duplicate_answer_names_no_match``;
* a job, an event, Redis or HTTP in the test ->
  ``test_the_test_reaches_no_job_no_event_no_redis_and_no_http``;
* a test key at the door -> ``test_the_door_reads_no_test_key``;
* a code of the route with no words in the chat ->
  ``test_each_code_of_the_route_has_words_in_the_chat``;
* a tool that a held chat drops, or a manifest row that names no tool ->
  ``test_the_tool_is_a_read_that_a_held_chat_keeps`` and
  ``test_the_manifest_row_names_the_tool``.
"""

from __future__ import annotations

import ast
import inspect
import re
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("gateway.routes.crm", reason="gateway not installed")

from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from gateway import form_targets
from gateway.routes.crm import flags, form_test, public_form

from tests.unit._crm_agent_fakes import load_agent_module

_ROOT = Path(__file__).resolve().parents[2]
_FORM_TEST_PY = _ROOT / "apps/services/gateway/gateway/routes/crm/form_test.py"
_PUBLIC_FORM_PY = _ROOT / "apps/services/gateway/gateway/routes/crm/public_form.py"
FID = "3f2b8c1e-5d4a-4b7e-9c11-0a1b2c3d4e5f"
PATH = "/crm/forms/{form_id}/test"

_M = load_agent_module("crm_assistant_form_test_tool")


def _route() -> Any:
    from gateway.routes.crm import router

    found = [r for r in router.routes if getattr(r, "path", "") == PATH]
    assert len(found) == 1, found
    return found[0]


# ── The route and its gates ─────────────────────────────────────────────────


def test_the_route() -> None:
    route = _route()
    assert route.methods == {"POST"}
    assert flags.require_crm_forms in [d.dependency for d in route.dependencies]
    assert route.endpoint is form_test.form_test_submit


def test_the_admin_check_comes_before_the_body_and_the_session() -> None:
    src = inspect.getsource(form_test.form_test_submit)
    assert src.index("_require_admin(user)") < src.index("_read_json(request)")
    assert src.index("_require_admin(user)") < src.index("_tenant_session()")


def test_the_gates_run_in_the_order_of_the_spec() -> None:
    """Admin, body shape, Mirror, unknown form, closed form, the checks of a
    publish for a draft only, the answers, the busy lock, then the run."""
    src = inspect.getsource(form_test.form_test_submit)
    order = ["_require_admin(user)", "parse_body(", "await _refuse_mirror(db)", "await _load(db, fid)",
             "if _closed(row)", 'if row.status == "draft":', "await check_publish(",
             "_unstorable(", "check_values(", "_LOCK_SQL", "await run_form_test("]
    at = [src.index(step) for step in order]
    assert at == sorted(at), dict(zip(order, at, strict=True))


@pytest.mark.parametrize("raw", [None, [], "x", 3])
def test_a_body_that_is_no_object_is_422(raw: Any) -> None:
    with pytest.raises(RequestValidationError):
        form_test.parse_body(raw)


@pytest.mark.parametrize("raw", [
    {"fields": [], "tag": None}, {"fields": {}, "tag": 3}, {"fields": {}, "marketing": "true"},
    {"fields": {}, "marketing": 1}, {"fields": {}, "marketing": False}, {"fields": {}, "is_test": True},
    {"fields": {}, "org": "x"},
])
def test_a_bad_key_or_value_is_422(raw: Any) -> None:
    with pytest.raises(RequestValidationError):
        form_test.parse_body(raw)


def test_a_good_body() -> None:
    assert form_test.parse_body({}) == ({}, None, False)
    assert form_test.parse_body({"fields": {"email": "a@b.test"}, "tag": "stall",
                                 "marketing": True}) == ({"email": "a@b.test"}, "stall", True)
    assert form_test.parse_body({"fields": {}, "marketing": None})[2] is False


# ── The savepoint always rolls back ─────────────────────────────────────────


class _Savepoint:
    def __init__(self, log: list[str], fail: BaseException | None = None) -> None:
        self.log = log
        self.is_active = True
        self.fail = fail

    async def rollback(self) -> None:
        self.log.append("rollback")
        if self.fail is not None:
            raise self.fail
        self.is_active = False

    async def commit(self) -> None:  # pragma: no cover — a commit is the bug
        self.log.append("commit")
        self.is_active = False


class _Db:
    def __init__(self, rollback_fails: BaseException | None = None) -> None:
        self.log: list[str] = []
        self.rollback_fails = rollback_fails

    async def begin_nested(self) -> _Savepoint:
        self.log.append("begin_nested")
        return _Savepoint(self.log, self.rollback_fails)

    async def commit(self) -> None:  # pragma: no cover — a commit is the bug
        self.log.append("commit")


def _form_row(**over: Any) -> Any:
    row = {"id": FID, "status": "draft", "target": "lead", "privacy_contact": "p@shop.test",
           "source_tags": ["stall"], "closes_at": None, "daily_cap": 100,
           "confirmation_mail": None}
    row.update(over)
    return SimpleNamespace(**row)


@pytest.fixture
def run(monkeypatch) -> Any:
    """Patch the reads and the write of a run. ``state`` holds what each one did."""
    state: dict[str, Any] = {"locked": _form_row(), "write": None, "answer": None}

    async def lock(db: Any, fid: str) -> Any:
        db.log.append("lock")
        return state["locked"]

    async def wording(db: Any, org: str, contact: str) -> Any:
        return SimpleNamespace(notice="n", box="b", version="v1", notice_version="nv")

    async def write(db: Any, *args: Any, **kw: Any) -> Any:
        db.log.append("write")
        state["kw"] = kw
        if state["write"] is not None:
            raise state["write"]
        return public_form.Wrote(form_targets.Made("created", "lead", FID), FID, ("enquiry_notice",), None)

    async def door(db: Any, org: str, form: Any) -> str:
        db.log.append("door")
        return "draft"

    async def answer(db: Any, fid: str, wrote: Any, **kw: Any) -> dict[str, Any]:
        db.log.append("answer")
        state["answer_kw"] = kw
        if state["answer"] is not None:
            raise state["answer"]
        return {"outcome": wrote.made.outcome}

    monkeypatch.setattr(public_form, "lock_form_by_id", lock)
    monkeypatch.setattr(public_form, "_wording", wording)
    monkeypatch.setattr(public_form, "write_post", write)
    monkeypatch.setattr(form_test, "answer_of", answer)
    monkeypatch.setattr(form_test, "door_state", door)
    return state


class TestTheSavepoint:

    async def test_a_clean_run_rolls_back_and_never_commits(self, run) -> None:
        db = _Db()
        out = await form_test.run_form_test(db, "org-a", FID, [], {}, "stall", True)
        assert out == {"outcome": "created"}
        assert db.log == ["begin_nested", "lock", "door", "write", "answer", "rollback"]
        assert run["answer_kw"] == {"door": "draft", "mail_is_on": False,
                                    "post": (run["locked"], [], {})}
        kw = run["kw"]
        assert kw["idem"] is None and kw["address_hash"] is None and kw["utm"] is None
        assert kw["consent"] == {"marketing": True}

    async def test_a_raise_in_the_write_rolls_back_and_is_503(self, run) -> None:
        run["write"] = RuntimeError("boom")
        db = _Db()
        with pytest.raises(HTTPException) as err:
            await form_test.run_form_test(db, "org-a", FID, [], {}, None, False)
        assert err.value.status_code == 503 and err.value.detail["code"] == "unavailable"
        assert db.log[-1] == "rollback" and "commit" not in db.log

    async def test_a_raise_after_the_write_rolls_back(self, run) -> None:
        run["answer"] = ValueError("late")
        db = _Db()
        with pytest.raises(HTTPException):
            await form_test.run_form_test(db, "org-a", FID, [], {}, None, False)
        assert db.log == ["begin_nested", "lock", "door", "write", "answer", "rollback"]

    async def test_a_refusal_in_the_run_rolls_back(self, run) -> None:
        run["answer"] = HTTPException(status_code=418)
        db = _Db()
        with pytest.raises(HTTPException) as err:
            await form_test.run_form_test(db, "org-a", FID, [], {}, None, False)
        assert err.value.status_code == 418
        assert db.log[-1] == "rollback"

    async def test_a_cancel_rolls_back_too(self, run) -> None:
        """A ``BaseException`` (a cancel) is not turned into a 503, and the
        ``finally`` still rolls the savepoint back."""
        import asyncio

        run["write"] = asyncio.CancelledError()
        db = _Db()
        with pytest.raises(asyncio.CancelledError):
            await form_test.run_form_test(db, "org-a", FID, [], {}, None, False)
        assert db.log[-1] == "rollback"

    @pytest.mark.parametrize(("locked", "status"), [
        (None, 404), (_form_row(status="closed"), 409),
        # Fix round B: a live form past ``closes_at`` is closed, as at the door.
        (_form_row(status="live", closes_at=datetime(2020, 1, 1, tzinfo=UTC)), 409),
    ])
    async def test_a_form_that_went_away_under_the_lock(self, run, locked: Any, status: int) -> None:
        run["locked"] = locked
        db = _Db()
        with pytest.raises(HTTPException) as err:
            await form_test.run_form_test(db, "org-a", FID, [], {}, None, False)
        assert err.value.status_code == status
        assert "write" not in db.log and db.log[-1] == "rollback"

    @pytest.mark.parametrize("before", [None, RuntimeError("boom"), HTTPException(status_code=404)])
    async def test_a_rollback_that_raises_is_503_never_500(self, run, before: Any) -> None:
        """Fix round H. A dead connection makes the rollback raise. The answer
        is 503 ``unavailable``, after a clean run and after a raise, and the
        run never commits. Mutation: drop the guard in ``_roll_back`` -> the
        raw ``OSError`` leaves the run, a 500."""
        run["write"] = before
        db = _Db(rollback_fails=OSError("connection is closed"))
        with pytest.raises(HTTPException) as err:
            await form_test.run_form_test(db, "org-a", FID, [], {}, None, False)
        assert err.value.status_code == 503 and err.value.detail["code"] == "unavailable"
        assert "commit" not in db.log and db.log[-1] == "rollback"


# ── One write helper ────────────────────────────────────────────────────────


def _calls(fn: Any) -> list[str]:
    tree = ast.parse(inspect.getsource(fn).lstrip())
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            out.append(f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", ""))
    return out


def test_the_door_and_the_test_call_one_write_helper() -> None:
    """Criterion 8. The write of a post is in ``write_post`` only, in its
    order. The door and the test each call it once."""
    door = _calls(public_form._store)
    test = _calls(form_test.run_form_test)
    assert door.count("write_post") == 1 and test.count("write_post") == 1
    for name in ("_create", "_consent_rows", "enqueue"):
        assert name not in door, name
        assert name not in test, name
    src = inspect.getsource(public_form.write_post)
    at = [src.index(s) for s in ("await _create(", "text(_INSERT_SQL)", "await _consent_rows(",
                                 "await form_mail.enqueue(")]
    assert at == sorted(at)
    # The door keeps its own steps around the helper, in their order.
    store = inspect.getsource(public_form._store)
    at = [store.index(s) for s in ("load_form(db, req.door, lock=True)", "_IDEM_SQL", "_COUNTS_SQL",
                                   "await write_post(", "_queue_retry(", "_TOTAL_SQL",
                                   "outer.commit()")]
    assert at == sorted(at)


def test_the_test_reaches_no_job_no_event_no_redis_and_no_http() -> None:
    src = _FORM_TEST_PY.read_text(encoding="utf-8")
    tree = ast.parse(src)
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            names.add(node.module or "")
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
    for bad in ("core_events", "queue", "worker", "tenant_redis", "redis", "httpx", "requests",
                "door_limiter", "change_log", "BackgroundTask"):
        assert bad not in names, bad
    for bad in ("_queue_retry", "with_event", "emit_form_submitted", "_TOTAL_SQL",
                ".commit(", "INSERT ", "UPDATE ", "DELETE "):
        assert bad not in src, bad


def test_the_door_reads_no_test_key() -> None:
    """Criterion 11, the source half. The rows half is in the R8 suite."""
    assert "is_test" not in _PUBLIC_FORM_PY.read_text(encoding="utf-8")


# ── The answer ──────────────────────────────────────────────────────────────


class _AnswerDb:
    """A db whose reads answer from a script. It records each SQL text."""

    def __init__(self, record: Any = None, task: Any = None, match: Any = None) -> None:
        self.sql: list[str] = []
        self._record, self._task, self._match = record, task, match

    async def execute(self, stmt: Any, params: Any = None) -> Any:
        sql = str(stmt)
        self.sql.append(sql)
        if "crm_activities" in sql:
            row = self._task
        elif sql.startswith("SELECT owner_email"):
            row = self._match
        else:
            row = self._record
        return SimpleNamespace(first=lambda: row)


async def _answer(db: Any, wrote: Any) -> dict[str, Any]:
    return await form_test.answer_of(db, FID, wrote, door="open", mail_is_on=True)


@pytest.mark.parametrize("outcome", ["linked", "duplicate"])
async def test_a_linked_or_duplicate_answer_names_no_match(outcome: str) -> None:
    """Criterion 9. The match is a real person of the CRM."""
    db = _AnswerDb(record=SimpleNamespace(rec={"id": FID, "owner_email": "real@shop.test",
                                               "email": "real@shop.test"}),
                   task=SimpleNamespace(created_by="real@shop.test"),
                   match=SimpleNamespace(owner_email="real@shop.test"))
    wrote = public_form.Wrote(form_targets.Made(outcome, "lead", FID), "sub-1", ("enquiry_notice",),
                              None)
    out = await _answer(db, wrote)
    assert out["record"] is None
    assert out["task_to"] in (None, form_test.MATCH_OWNER)
    blob = repr(out)
    assert FID not in blob and "real@shop.test" not in blob and "sub-1" not in blob
    assert not any("to_jsonb" in s for s in db.sql), "no read of the record of a match"


async def test_a_linked_lead_whose_owner_left_names_the_form_owner() -> None:
    """Fix round C. ``form_lead`` gives the task to the owner of the form when
    the owner of the match is not active. Then ``task_to`` is not
    ``match_owner``. Mutation: answer ``match_owner`` for every linked post."""
    db = _AnswerDb(task=SimpleNamespace(created_by="form-owner@shop.test"),
                   match=SimpleNamespace(owner_email="gone@shop.test"))
    wrote = public_form.Wrote(form_targets.Made("linked", "contact", FID), "sub-1", (), None)
    out = await _answer(db, wrote)
    assert out["task_to"] == "form-owner@shop.test"
    assert "gone@shop.test" not in repr(out) and out["record"] is None


async def test_a_linked_deal_shows_the_new_deal_and_its_owner() -> None:
    """Fix round C. A deal post for a known contact makes a NEW deal. The answer
    shows that deal and its owner, and the task follows the deal owner.
    Mutation: the record of ``linked`` is None -> red."""
    db = _AnswerDb(record=SimpleNamespace(rec={
        "id": FID, "name": "Asha - Demo", "amount": 500, "company_id": "c-1",
        "owner_email": "rep@shop.test"}), task=SimpleNamespace(created_by="rep@shop.test"))
    wrote = public_form.Wrote(form_targets.Made("linked", "deal", FID), "sub-1", (), None)
    out = await _answer(db, wrote)
    assert out["record"] == {"values": {"name": "Asha - Demo", "amount": 500},
                             "owner_email": "rep@shop.test"}
    assert out["task_to"] == "rep@shop.test"
    assert "c-1" not in repr(out) and FID not in repr(out)


async def test_a_created_answer_shows_the_values_and_the_owner() -> None:
    db = _AnswerDb(record=SimpleNamespace(rec={
        "id": FID, "organization_id": "org", "first_name": "Asha", "email": "asha@shop.test",
        "lead_name": "Asha", "owner_email": "rep@shop.test", "phone": None, "status_id": "s",
        "custom": {}}), task=SimpleNamespace(created_by="rep@shop.test"))
    wrote = public_form.Wrote(form_targets.Made("created", "lead", FID), "sub-1",
                              ("enquiry_notice", "marketing_email"), "queued")
    out = await _answer(db, wrote)
    assert out == {
        "outcome": "created", "record_kind": "lead",
        "record": {"values": {"first_name": "Asha", "email": "asha@shop.test", "lead_name": "Asha"},
                   "owner_email": "rep@shop.test"}, "place": None,
        "task_to": "rep@shop.test", "consent": ["enquiry_notice", "marketing_email"],
        "mail": "queued", "mail_on": True, "door": "open"}
    assert FID not in repr(out) and "sub-1" not in repr(out)


async def test_a_failed_answer_reads_nothing() -> None:
    db = _AnswerDb()
    wrote = public_form.Wrote(form_targets.Made("failed"), "sub-1", ("enquiry_notice",), None)
    out = await _answer(db, wrote)
    assert (out["record"], out["task_to"], out["record_kind"]) == (None, None, None)
    assert db.sql == []


def test_the_task_read_sees_only_this_transaction() -> None:
    assert "created_at = now()" in form_test._TASK_SQL


# ── The chat tool ───────────────────────────────────────────────────────────


def _route_codes() -> set[str]:
    src = _FORM_TEST_PY.read_text(encoding="utf-8")
    codes = set(re.findall(r'_refused\(\s*"([a-z_]+)"', src))
    codes |= set(re.findall(r'"code": "([a-z_]+)"', src))
    return codes


def test_each_code_of_the_route_has_words_in_the_chat() -> None:
    codes = _route_codes()
    assert {"form_closed", "test_busy", "unavailable", "invalid"} <= codes, "non-vacuity"
    known = set(_M._FORM_TEST_CODE_WORDS) | set(_M._FORM_CODE_WORDS)
    assert codes - known == set()
    for words in _M._FORM_TEST_CODE_WORDS.values():
        assert "_" not in words, words


def test_the_tool_is_a_read_that_a_held_chat_keeps() -> None:
    """Criterion 15. It writes nothing, so a held chat keeps it."""
    from acb_skills import egress
    from acb_skills.tool_annotations import TOOL_ANNOTATIONS

    hints = TOOL_ANNOTATIONS["crm_test_form"]
    assert hints["read_only"] is True and not hints.get("destructive")
    assert egress.is_held_off_write(_M.crm_test_form, owner="crm-assistant") is False
    assert _M.crm_test_form in _M._TOOLS


def test_the_manifest_row_names_the_tool() -> None:
    from acb_common.app_manifests.crm import CRM

    rows = [r for r in CRM.routes if (r.method, r.path) == ("POST", PATH)]
    assert len(rows) == 1
    assert (rows[0].tool, rows[0].cls, rows[0].planned) == ("crm_test_form", "A", "")


def test_the_scope_and_the_instructions_name_the_tool() -> None:
    import json

    config = json.loads((_ROOT / "apps/agents/agent-crm/config.json").read_text(encoding="utf-8"))
    assert "crm_test_form" in config["own_tool_scope"]
    text = (_ROOT / "apps/agents/agent-crm/instructions.md").read_text(encoding="utf-8")
    assert "`crm_test_form`" in text


# ── Fix round B: the state of the door ──────────────────────────────────────


class _CountDb:
    def __init__(self, today: int) -> None:
        self.today = today

    async def execute(self, stmt: Any, params: Any = None) -> Any:
        assert "crm_form_submissions" in str(stmt)
        return SimpleNamespace(first=lambda: SimpleNamespace(today=self.today, minute=0))


@pytest.mark.parametrize(("status", "allowed", "today", "want"), [
    ("draft", True, 0, "draft"),
    ("paused", True, 0, "paused"),
    ("live", False, 0, "door_off"),
    ("live", True, 100, "full_today"),
    ("live", True, 99, "open"),
])
async def test_the_door_state(monkeypatch, status: str, allowed: bool, today: int,
                              want: str) -> None:
    """Mutation: answer ``open`` for each live form -> the paused, full and
    door-off rows go red."""
    from gateway import public_door

    monkeypatch.setattr(public_door, "door_allowed", lambda org: allowed)
    form = _form_row(status=status, daily_cap=100)
    assert await form_test.door_state(_CountDb(today), "org-a", form) == want


@pytest.mark.parametrize(("org_on", "block", "want"), [
    (True, {"enabled": True}, True),
    (True, {"enabled": False}, False),
    (True, None, False),
    (False, {"enabled": True}, False),
])
def test_mail_on(monkeypatch, org_on: bool, block: Any, want: bool) -> None:
    monkeypatch.setattr(flags, "forms_mail_allowed", lambda org: org_on)
    assert form_test.mail_on("org-a", _form_row(confirmation_mail=block)) is want


# ── Fix rounds B and E: the words of the tool ───────────────────────────────


def _lines(**got: Any) -> str:
    base = {"outcome": "created", "record_kind": "lead", "record": None, "task_to": None,
            "consent": [], "mail": None, "mail_on": True, "door": "open"}
    base.update(got)
    return "\n".join(_M._form_test_lines(base, FID))


@pytest.mark.parametrize(("door", "why"), [
    ("draft", "draft"), ("paused", "paused"), ("full_today", "daily limit"),
    ("door_off", "not on for this company"),
])
def test_a_closed_door_is_the_first_line(door: str, why: str) -> None:
    first = _lines(door=door).splitlines()[0]
    assert "NOW gets no record" in first and why in first


def test_an_open_door_says_nothing_of_the_door() -> None:
    assert "NOW gets no record" not in _lines()


@pytest.mark.parametrize(("got", "want"), [
    ({"mail": "queued"}, "one mail would be queued"),
    ({"mail": "suppressed"}, "skipped for this address"),
    ({"mail": "cap_address_form"}, "skipped for this address"),
    ({"mail": "cap_address_org"}, "skipped for this address"),
    ({"mail": "no_mailbox"}, "no mailbox"),
    ({"mail": None, "mail_on": False}, "off for this form"),
    ({"mail": None, "outcome": "duplicate"}, "sends no mail"),
    ({"mail": None, "outcome": "failed"}, "sends no mail"),
    ({"mail": None, "outcome": "created"}, "could not queue it"),
])
def test_the_mail_words(got: dict[str, Any], want: str) -> None:
    """Fix round E. "Off" only when the mail of the form is off, and one
    sentence for the skips that tell about the address."""
    text = _lines(**got)
    assert want in text
    if want != "off for this form":
        assert "off for this form" not in text
    for reason in ("suppressed", "cap_address"):
        assert reason not in text


def test_the_needs_fix_words_name_each_cause() -> None:
    text = _lines(outcome="needs_fix")
    for cause in ("saves to no CRM field", "pipeline or stage", "description"):
        assert cause in text, cause


def test_a_400_invalid_names_the_fields() -> None:
    """Fix round E. Mutation: drop the field names -> red."""
    from acb_common.tool_refusals import GatewayRefusal

    detail = {"code": "invalid", "message": "Some answers are not valid.",
              "fields": {"email": "Enter an email address.", "phone": "Enter a phone number."}}
    refused = GatewayRefusal(f"CRM POST /crm/forms/{FID}/test failed (400): {detail}",
                             status=400, detail="Some answers are not valid.")
    text = _M._form_test_refusal(refused)
    assert "Nothing was tested." in text and "email" in text and "phone" in text
    assert "(code invalid)" in text
