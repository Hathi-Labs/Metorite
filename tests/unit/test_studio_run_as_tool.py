"""WS-STU BRAIN-4c (task 6719): the named member answers a run-as ask in the chat. No database.

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-4.md``, act 2. ``studio_list_approvals`` lists
the installs that name the member. ``studio_install_package`` with ``act`` ``consent`` or
``withdraw`` answers after ONE card. The fake gateway checks each verb and path against the REAL
router. The twin on a real database is ``test_studio_run_as_tool_r8.py``.

**The mutations (R7).** Each one is in ``studio_tools.py`` unless a line says so.

* M1 (point 1). ``_with_run_as``: give the refusal with no run_as key.
  ``test_a_member_who_may_not_approve_still_sees_the_waits`` goes red.
* M2 (point 2). ``_run_as_answer``: no first call of ``_run_as_named``.
  ``test_with_the_flag_off_no_card_shows_and_nothing_is_sent`` goes red.
* M3 (point 4). ``_run_as_answer``: send the write for any decision.
  ``test_only_approved_writes`` goes red.
* M4 (point 6). ``_run_as_answer``: no second read.
  ``test_a_change_behind_the_card_writes_nothing`` goes red.
* M5 (point 7). ``_run_as_named``: another sentence for an empty list.
  ``test_each_miss_reads_the_same`` goes red.
* M6 (point 8). ``_run_as_answer``: drop the ``_hidden_in`` check.
  ``test_a_hidden_character_in_the_name_gives_no_card`` goes red.
"""
from __future__ import annotations

import json
import re
import uuid
from typing import Any

import httpx
import pytest
from acb_common import no_person
from acb_skills import ask_tools, egress
from acb_skills import chat_parity as cp
from acb_skills import studio_tools as st
from acb_skills import tool_packs as tp
from acb_skills.untrusted import MARKER_LINE_RE
from gateway.routes.studio import router as studio_router

from tests.unit.test_studio_skill_tools import Card, Mark

MIA = "mia@acme.test"
OWEN = "owen@acme.test"
PID, OTHER = str(uuid.uuid4()), str(uuid.uuid4())
CONSENT = f"/studio/packages/{PID}/install/run-as/consent"


def _item(**over: Any) -> dict[str, Any]:
    return {"package_id": PID, "scope": "group:ops", "run_as": MIA, "set_by": OWEN,
            "set_at": "2026-12-24T08:00:00+00:00", "consented": False, "declined": False, **over}


def _served(method: str, path: str) -> None:
    """Fail unless the REAL router serves *method* on *path*."""
    for r in studio_router.routes:
        if method in getattr(r, "methods", ()) and r.path_regex.match(path):  # type: ignore[attr-defined]
            return
    raise AssertionError(f"no route serves {method} {path}")


class Gateway:
    """The list, the two writes, the package read and the approvals."""

    def __init__(self) -> None:
        self.items: list[Any] = [_item()]
        self.open = True
        self.name: Any = "Claims"
        self.approvals: tuple[int, Any] = (403, {"detail": {
            "code": "no_right", "message": "You need studio:publish."}})
        self.write: tuple[int, Any] | None = None
        self.fail: str | None = None
        self.seen: list[tuple[str, str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        method, path = request.method, request.url.path
        self.seen.append((method, path, body))
        _served(method, path)
        if self.fail == method:
            raise httpx.ReadTimeout("late")
        if path == "/studio/run-as/consent":
            if not self.open:
                return httpx.Response(404, json={"detail": "Not found"})
            only = request.url.params.get("package")
            items = [i for i in self.items if only in (None, i.get("package_id"))]
            return httpx.Response(200, json={"items": items, "truncated": False})
        if path == "/studio/approvals":
            return httpx.Response(self.approvals[0], json=self.approvals[1])
        if path == CONSENT and method in ("POST", "DELETE"):
            status, data = self.write or (200, {"install": {}, "run_as": MIA,
                                                "consented": method == "POST"})
            return httpx.Response(status, json=data)
        pid = path.rsplit("/", 1)[1]
        return httpx.Response(200, json={"package": {"id": pid, "name": self.name}})

    def writes(self) -> list[tuple[str, str, Any]]:
        return [c for c in self.seen if c[0] != "GET"]


@pytest.fixture
def gw(monkeypatch) -> Gateway:
    fake, real, mark = Gateway(), httpx.AsyncClient, Mark()
    monkeypatch.setattr(st.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(fake), **kw))
    monkeypatch.setattr(st, "_current_user_email", lambda: MIA)
    monkeypatch.setattr(egress, "write_must_show_card", mark)
    monkeypatch.setattr(egress, "chat_is_held", mark.chat_is_held)
    return fake


@pytest.fixture
def card(monkeypatch) -> Card:
    fake = Card()
    monkeypatch.setattr(ask_tools, "request_confirmation", fake)
    monkeypatch.setattr(ask_tools, "confirmation_channel_open", lambda: fake.open)
    return fake


def _act(act: str = "consent", pid: str = PID, scope: str = "group:ops"):
    return st.studio_install_package(pid, scope, act)


def _msg(out: dict[str, Any]) -> str:
    return out["errors"][0]["message"]


def _rows(out: dict[str, Any]) -> list[dict[str, Any]]:
    lines = out["run_as"].split("\n")
    assert MARKER_LINE_RE.match(lines[0]) and MARKER_LINE_RE.match(lines[-1])
    return json.loads("\n".join(lines[1:-1]))


# -- 1. The list ----------------------------------------------------------------


async def test_a_member_who_may_not_approve_still_sees_the_waits(gw: Gateway) -> None:
    gw.items = [_item(package_id=OTHER, scope="org", consented=True), _item()]
    out = await st.studio_list_approvals()
    assert out["ok"] is True and out["run_as_count"] == 2 and out["run_as_left_out"] == 0
    assert out["approvals_refused"] == "You need studio:publish." and "approvals" not in out
    first, second = _rows(out)
    assert first == {"package_id": PID, "name": "«Claims»", "scope": "group:ops", "named_by": OWEN,
                     "named_at": "2026-12-24T08:00:00+00:00", "answer": "waits"}
    assert second["answer"] == "consented"


async def test_a_holder_reads_the_approvals_and_the_waits(gw: Gateway) -> None:
    gw.approvals = (200, {"approvals": []})
    out = await st.studio_list_approvals()
    assert out["ok"] is True and out["count"] == 0 and len(_rows(out)) == 1


@pytest.mark.parametrize("off", [True, False])
async def test_with_no_wait_the_answer_is_that_of_before(gw: Gateway, off: bool) -> None:
    gw.open, gw.items = not off, []
    out = await st.studio_list_approvals()
    assert out["ok"] is False and _msg(out) == "You need studio:publish."
    assert not [k for k in out if k.startswith("run_as")]


async def test_a_long_list_counts_the_rest_and_a_failed_read_says_so(gw: Gateway) -> None:
    """Mutation: drop ``run_as_left_out`` -> red."""
    gw.items = [_item(package_id=str(uuid.uuid4())) for _ in range(st.MAX_RUN_AS_ROWS + 3)]
    out = await st.studio_list_approvals()
    assert len(_rows(out)) == st.MAX_RUN_AS_ROWS and out["run_as_left_out"] == 3
    gw.items = None  # type: ignore[assignment]
    gw.approvals = (200, {"approvals": []})
    real = gw.__call__
    gw.open = True
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(Gateway, "__call__", lambda self, req: (
            httpx.Response(503, json={}) if req.url.path == "/studio/run-as/consent" else real(req)))
        out = await st.studio_list_approvals()
    assert out["ok"] is True and out["run_as_note"] == st._RUN_LIST_UNREAD


# -- 2. The flag, the misses and the input ----------------------------------------


@pytest.mark.parametrize("act", ["consent", "withdraw"])
async def test_with_the_flag_off_no_card_shows_and_nothing_is_sent(
    gw: Gateway, card: Card, act: str,
) -> None:
    gw.open = False
    out = await _act(act)
    assert out["ok"] is False and card.shown == [] and gw.writes() == []


async def test_each_miss_reads_the_same(gw: Gateway, card: Card) -> None:
    """No app, another member, another scope and the flag off give one answer."""
    seen = [await _act(pid=OTHER), await _act(scope="org")]
    gw.items = [_item(run_as="ned@acme.test")]
    seen.append(await _act())
    gw.items = []
    seen.append(await _act())
    gw.open = False
    seen.append(await _act())
    assert all(out == seen[0] for out in seen) and _msg(seen[0]) == st._RUN_MISS
    assert card.shown == [] and gw.writes() == []


async def test_a_bad_input_sends_nothing(gw: Gateway, card: Card) -> None:
    for out in (await _act("approve"), await _act(pid="x"), await _act(scope="ann@x.test")):
        assert out["ok"] is False
    assert gw.seen == [] and card.shown == []


@pytest.mark.parametrize("bad", [{"consented": 1}, {"run_as": None}, {"set_by": 3}])
async def test_a_row_of_another_shape_stops(gw: Gateway, card: Card, bad: dict[str, Any]) -> None:
    gw.items = [_item(**bad)]
    out = await _act()
    assert _msg(out) == st._RUN_SHAPE and card.shown == [] and gw.writes() == []


# -- 3. The card --------------------------------------------------------------------


async def test_the_consent_card_word_for_word(gw: Gateway, card: Card) -> None:
    out = await _act()
    [shown] = card.shown
    assert shown["title"] == "Let the app «Claims» run as you?"
    assert shown["detail"] == "Only you can give this answer."
    assert shown["responder"] == MIA and shown["non_interactive_default"] == "deny"
    assert shown["context"].split("\n") == [
        "Approve to let this app run as you. Reject to change nothing.",
        "App: «Claims»",
        f"Package: {PID}",
        "Installed for: the group «ops»",
        f"Who named you: «{OWEN}»",
        f"The member that it runs as: «{MIA}»",
        "What it means: a run of this app with no person in it reads with your access.",
        "Later versions: your consent also holds for later versions of this app.",
        "End date: none.",
        "To take it back: ask here to withdraw your consent for this app."]
    assert gw.writes() == [("POST", CONSENT, {"scope": "group:ops"})]
    assert out["ok"] is True and out["consented"] is True and out["decision"] == "approved"


@pytest.mark.parametrize(("consented", "title"), [
    (True, "Take back your consent for the app «Claims»?"),
    (False, "Decline to let the app «Claims» run as you?")])
async def test_a_withdraw_and_a_decline_send_the_delete(
    gw: Gateway, card: Card, consented: bool, title: str,
) -> None:
    gw.items = [_item(consented=consented, scope="org", set_by=None)]
    out = await _act("withdraw", scope="org")
    [shown] = card.shown
    assert shown["title"] == title and "Who named you: not recorded" in shown["context"]
    assert "Installed for: the whole organization" in shown["context"]
    assert "cannot read with your access" in shown["context"] and "End date" not in shown["context"]
    assert gw.writes() == [("DELETE", CONSENT, {"scope": "org"})]
    assert out["ok"] is True and out["consented"] is False


@pytest.mark.parametrize(("act", "state"), [("consent", {"consented": True}),
                                            ("withdraw", {"declined": True})])
async def test_an_answer_that_stands_shows_no_card(
    gw: Gateway, card: Card, act: str, state: dict[str, Any],
) -> None:
    gw.items = [_item(**state)]
    out = await _act(act)
    assert out["ok"] is True and out["changed"] is False
    assert card.shown == [] and gw.writes() == []


async def test_a_hidden_character_in_the_name_gives_no_card(gw: Gateway, card: Card) -> None:
    gw.name = "Claims\u200b\u2067"
    out = await _act()
    assert _msg(out) == st._RUN_HIDDEN and card.shown == [] and gw.writes() == []
    gw.name = None
    assert _msg(await _act()) == st._RUN_NO_NAME and card.shown == []


# -- 4. Only approved writes -------------------------------------------------------


@pytest.mark.parametrize("act", ["consent", "withdraw"])
@pytest.mark.parametrize(("answer", "is_open", "decision"), [
    (False, True, "stopped"), (ask_tools.REVISED, True, "revised"), (False, False, "no_card")])
async def test_only_approved_writes(
    gw: Gateway, card: Card, act: str, answer: Any, is_open: bool, decision: str,
) -> None:
    card.answer, card.open = answer, is_open
    out = await _act(act)
    assert out["ok"] is False and out["decision"] == decision and gw.writes() == []
    assert _msg(out).startswith(st._RUN_KEPT)


@pytest.mark.parametrize("where", ["no_person", "no_cards"])
async def test_a_run_with_no_person_or_on_whatsapp_changes_nothing(gw: Gateway, where: str) -> None:
    """The REAL ``request_confirmation``. A WhatsApp run holds ``refuse_cards``, and its reply
    code confirms the listed acts only. Mutation: ``non_interactive_default="approve"`` -> red."""
    scope = no_person.no_person_scope() if where == "no_person" else ask_tools.refuse_cards()
    with scope:
        out = await _act()
    assert out["ok"] is False and out["decision"] == "no_card" and gw.writes() == []


@pytest.mark.parametrize("change", [
    {"set_by": "ben@acme.test"}, {"set_at": "2026-12-24T09:00:00+00:00"},
    {"run_as": "ned@acme.test"}, {"scope": "org"}, {"consented": True}, None])
async def test_a_change_behind_the_card_writes_nothing(
    gw: Gateway, card: Card, change: dict[str, Any] | None,
) -> None:
    def move() -> None:
        gw.items = [] if change is None else [_item(**change)]

    card.between = move
    out = await _act()
    assert out["ok"] is False and out["decision"] == "approved" and gw.writes() == []
    assert _msg(out) in (st._RUN_CHANGED, st._RUN_MISS)


# -- 5. The answer of the write ------------------------------------------------------


async def test_a_refused_and_a_lost_write_say_what_is_true(gw: Gateway, card: Card) -> None:
    gw.write = (422, {"detail": {"code": "run_as_refused", "message": "This app does not name you."}})
    out = await _act()
    assert _msg(out) == "This app does not name you." and out["code"] == "run_as_refused"
    for status in (500, 503):
        gw.write = (status, {})
        assert "may have worked" in _msg(await _act())
    gw.write = (200, {"consented": False})
    assert "may have worked" in _msg(await _act())
    gw.write, gw.fail = None, "POST"
    assert "may have worked" in _msg(await _act())


# -- 6. The words, the rules and the parity ----------------------------------------------


@pytest.mark.parametrize("words", [
    "consent to run the claims app as me", "withdraw my consent for the leave app",
    "which apps run as me?", "let the claims app run as me", "I consent to the claims app",
    "stop the claims app from running as me", "decline to let my claims app run as me",
])
def test_the_words_load_the_pack(words: str) -> None:
    """Mutation: drop ``references`` of the pack -> red."""
    assert tp.matched_layer("studio-approvals", words), words


@pytest.mark.parametrize("words", [
    "consent to the terms of the contract", "draft a consent form for patients", "run as me",
    "withdraw my consent for the mailing list", "consent for the Tasks app",
    "let the CRM app run as me", "get consent for the app store listing",
])
def test_the_words_of_other_things_do_not_load_the_pack(words: str) -> None:
    """Mutation: a bare "consent" in the words of the pack -> red."""
    assert tp.matched_layer("studio-approvals", words) is None, words


def test_the_two_rows_are_covered_and_no_tool_was_added() -> None:
    assert cp.COVERED["GET /api/studio/run-as/consent"] == "studio_list_approvals"
    row = "POST /api/studio/packages/{}/install/run-as/consent"
    assert cp.COVERED[row] == "studio_install_package" and row not in cp.DEBT
    assert cp.DEBT_CEILING["studio"] <= 9 and len(st.STUDIO_APPROVAL_TOOLS) == 6
    rules = " ".join(tp.PACKS["studio-approvals"].rules.split())
    assert "Never advise the member to consent." in rules
    assert not re.search(r"never lasts|forever", rules)
