"""WS-STU BRAIN-4c (task 6719): the named member answers a run-as ask in the chat. No database.

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-4.md``, act 2. ``studio_list_approvals`` lists
the installs that name the member. ``studio_install_package`` with ``act`` ``consent`` or
``withdraw`` answers after ONE card. The fake gateway checks each verb and path against the REAL
router. The twin on a real database is ``test_studio_run_as_tool_r8.py``.

**The mutations (R7).** Each one is in ``studio_tools.py`` unless a line says so.

* M1 (point 1). ``_with_run_as``: give the refusal with no run_as key.
  ``test_a_member_who_may_not_approve_still_sees_the_waits`` goes red.
* M2 (point 2). ``_run_as_consents`` or ``_run_as_withdraw``: ignore the first read.
  ``test_with_the_flag_off_no_card_shows_and_nothing_is_sent`` goes red.
* M3 (point 4). ``_run_as_consents`` or ``_run_as_withdraw``: send the write for any decision.
  ``test_only_approved_writes`` goes red.
* M4 (point 6). ``_run_as_consents``: no second read.
  ``test_a_change_behind_the_card_writes_nothing`` goes red.
* M5 (point 7). ``_run_as_named`` or ``_run_as_held``: another sentence for an empty list.
  ``test_each_miss_reads_the_same`` goes red.
* M6 (point 8). ``_run_as_consents``: drop the ``_hidden_in`` check.
  ``test_a_hidden_character_in_the_name_gives_no_card`` goes red.
* M7 (review P1). ``_run_as_withdraw``: any new refusal before the DELETE, such as the
  ``_hidden_in`` check of the consent. ``test_no_rule_stops_a_withdraw`` goes red.
* M8 (review P1). ``_run_as_withdraw``: draw the name with ``_shown`` in place of ``_run_as_text``.
  ``test_a_withdraw_card_for_a_name_with_a_hidden_character`` goes red.
* M9 (review P3). ``_run_as_names``: one read after the other.
  ``test_the_names_are_read_together_and_in_one_time`` goes red.
"""
from __future__ import annotations

import ast
import asyncio
import inspect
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
        self.list_fails = 0
        self.truncated = False
        self.raw = False  # Give each item, also one of another app.
        self.name_status = 200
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
            items = [i for i in self.items
                     if self.raw or only in (None, i.get("package_id"))]
            if self.list_fails:
                return httpx.Response(self.list_fails, json={})
            return httpx.Response(200, json={"items": items, "truncated": self.truncated})
        if path == "/studio/approvals":
            return httpx.Response(self.approvals[0], json=self.approvals[1])
        if path == CONSENT and method in ("POST", "DELETE"):
            status, data = self.write or (200, {"install": {}, "run_as": MIA,
                                                "consented": method == "POST"})
            return httpx.Response(status, json=data)
        pid = path.rsplit("/", 1)[1]
        return httpx.Response(self.name_status, json={"package": {"id": pid, "name": self.name}})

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


async def test_each_miss_of_a_withdraw_reads_the_same(gw: Gateway, card: Card) -> None:
    seen = [await _act("withdraw", pid=OTHER), await _act("withdraw", scope="org")]
    for items, is_open in (([_item(run_as="ned@acme.test")], True), ([], True), ([], False)):
        gw.items, gw.open = items, is_open
        seen.append(await _act("withdraw"))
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
        "To take it back: ask here to withdraw your consent, while you still see this app."]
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


# -- 4b. No rule of a consent stops a withdraw (review P1) -----------------------------


HIDDEN = "Cla\u200bims\u2067"


async def test_a_withdraw_card_for_a_name_with_a_hidden_character(gw: Gateway, card: Card) -> None:
    gw.items, gw.name = [_item(consented=True, set_by="ow\u200ben@acme.test")], HIDDEN
    out = await _act("withdraw")
    [shown] = card.shown
    assert shown["title"] == "Take back your consent for this app?"
    assert shown["context"].split("\n") == [
        "Approve to say no: this app does not run as you. Reject to change nothing.",
        "App: The name of this app cannot be shown safely.",
        f"Package: {PID}",
        "Installed for: the group «ops»",
        "Who named you: a text that cannot be shown safely",
        f"The member that it runs as: «{MIA}»",
        "What it means: a run of this app with no person in it cannot read with your access.",
        "To change it: ask here to consent, while this app still names you."]
    assert "\u200b" not in json.dumps(shown, ensure_ascii=False) and "Cla" not in str(shown)
    assert gw.writes() == [("DELETE", CONSENT, {"scope": "group:ops"})] and out["ok"] is True


#: Each fact that stops a consent, or that a withdraw cannot read.
BLOCKS: dict[str, dict[str, Any]] = {
    "a hidden character in the name": {"name": HIDDEN},
    "a name that is no text": {"name": None},
    "a name longer than a card": {"name": "x" * 9000},
    "a failed package read": {"name_status": 503},
    "an app that the member sees no more": {"name_status": 404},
    "a hidden character in the namer": {"items": [_item(consented=True, set_by=HIDDEN)]},
    "a namer longer than a card": {"items": [_item(consented=True, set_by="o" * 9000)]},
    "a namer of another shape": {"items": [_item(consented=True, set_by=3)]},
    "a state of another shape": {"items": [_item(consented=1, declined="x", set_at=7)]},
    "a bad row of another app": {"raw": True, "items": [
        {"package_id": OTHER, "scope": 3}, _item(consented=True)]},
    "a bad row with no id": {"raw": True, "items": [{}, _item(consented=True)]},
    "a row with no member": {"items": [_item(consented=True, run_as=None)]},
    "a list that is cut": {"items": [], "truncated": True},
    "a list of another shape": {"list_fails": 200},
    "a list that fails": {"list_fails": 503},
}


@pytest.mark.parametrize("what", [*BLOCKS, "all of them"])
async def test_no_fact_stops_a_withdraw(gw: Gateway, card: Card, what: str) -> None:
    gw.items = [_item(consented=True)]
    many = [{"name": HIDDEN, "name_status": 503, "raw": True, "items": [
        {}, {"package_id": OTHER}, _item(consented=1, declined=2, set_by=HIDDEN, set_at=7)]}]
    for facts in many if what == "all of them" else [BLOCKS[what]]:
        for key, value in facts.items():
            setattr(gw, key, value)
    out = await _act("withdraw")
    assert len(card.shown) == 1 and f"Package: {PID}" in card.shown[0]["context"]
    assert gw.writes() == [("DELETE", CONSENT, {"scope": "group:ops"})] and out["ok"] is True, out


@pytest.mark.parametrize("facts", [
    {"items": [_item(consented=1)]}, {"items": [_item(consented=None)]},
    {"items": [], "truncated": True}, {"list_fails": 503}])
async def test_a_title_names_no_consent_that_the_list_did_not_show(
    gw: Gateway, card: Card, facts: dict[str, Any],
) -> None:
    """BRAIN-4d. Mutation: "Take back your consent" for an unread state -> red."""
    for key, value in facts.items():
        setattr(gw, key, value)
    await _act("withdraw")
    [shown] = card.shown
    assert shown["title"] == "Say no: the app «Claims» does not run as you?"
    assert gw.writes() == [("DELETE", CONSENT, {"scope": "group:ops"})]


@pytest.mark.parametrize("change", [
    {"set_by": "ben@acme.test"}, {"set_at": "2026-12-24T09:00:00+00:00"}, {"set_by": HIDDEN},
    {"consented": False}, "list fails", "no answer"])
async def test_a_change_behind_the_card_does_not_stop_a_withdraw(
    gw: Gateway, card: Card, change: Any,
) -> None:
    gw.items = [_item(consented=True)]

    def move() -> None:
        if change == "list fails":
            gw.list_fails = 503
        elif change == "no answer":
            gw.fail = "GET"
        else:
            gw.items = [_item(**{"consented": True, **change})]

    card.between = move
    out = await _act("withdraw")
    assert out["ok"] is True and [c[0] for c in gw.writes()] == ["DELETE"]


@pytest.mark.parametrize("change", [{"run_as": "ned@acme.test"}, {"scope": "org"}, None])
async def test_a_row_that_names_the_member_no_more_stops_a_withdraw(
    gw: Gateway, card: Card, change: dict[str, Any] | None,
) -> None:
    gw.items = [_item(consented=True)]

    def move() -> None:
        gw.items = [] if change is None else [_item(consented=True, **change)]

    card.between = move
    out = await _act("withdraw")
    assert _msg(out) == st._RUN_MISS and out["decision"] == "approved" and gw.writes() == []


def test_no_rule_stops_a_withdraw() -> None:
    """The general rule. A withdraw has five ways out before the DELETE: the list does not name
    the member (two times), the answer stands already, the member did not approve, and the
    gateway gave no answer. A new check in ``_run_as_withdraw`` adds a way out, or a call, and
    turns this red. Do not raise a count: move the check to ``_run_as_consents``."""
    tree = ast.parse(inspect.getsource(st._run_as_withdraw))
    ways = sorted(ast.unparse(n.value.func) for n in ast.walk(tree)
                  if isinstance(n, ast.Return) and isinstance(n.value, ast.Call))
    assert ways == ["_pkg_not_done", "_refusal", "_refusal", "_refusal", "_result", "_run_as_done"]
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.Raise | ast.Assert)]
    calls = {ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    assert calls == {
        "_run_as_held", "_run_as_name", "_run_as_text", "_run_as_done", "_card", "_decide", "_send",
        "_title_name", "_current_user_email", "_refusal", "_result", "_pkg_not_done", "isinstance",
        "str", "row.get", "app.startswith", "scope.removeprefix", "_RUN_MAYBE.format"}


# -- 4c. The reads of the list (review P3) ---------------------------------------------


async def test_the_names_are_read_together_and_in_one_time(gw: Gateway, monkeypatch) -> None:
    now = {"in": 0, "most": 0}

    async def slow(pid: str) -> str:
        now["in"] += 1
        now["most"] = max(now["most"], now["in"])
        try:
            await asyncio.sleep(0.01 if pid != PID else 60)
        finally:
            now["in"] -= 1
        return "Claims"

    monkeypatch.setattr(st, "_run_as_name", slow)
    monkeypatch.setattr(st, "RUN_AS_NAMES_SECONDS", 0.5)
    gw.items = [_item(), *(_item(package_id=str(uuid.uuid4())) for _ in range(9))]
    out = await asyncio.wait_for(st.studio_list_approvals(), 10)
    names = [r["name"] for r in _rows(out)]
    assert names.count("«Claims»") == 9 and names.count(None) == 1
    assert now["most"] == st.RUN_AS_NAME_READS and now["in"] == 0


async def test_a_list_with_no_row_to_read_never_reads_as_none(gw: Gateway) -> None:
    gw.items = [_item(consented=1), {}]
    out = await st.studio_list_approvals()
    assert out["run_as_note"] == st._RUN_LIST_UNREAD and "run_as" not in out
    gw.items = [_item(consented=1), _item()]
    out = await st.studio_list_approvals()
    assert out["run_as_count"] == 1 and "1 more could not be read." in out["run_as_note"]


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
    "take my consent back from the leave app", "take back my consent from the leave app",
    "decline the claims app", "Decline my claims app, please.",
    "I do not want the claims app to run as me any more", "stop the leave app from running as me",
    "consent to the claims app running as me", "I consent to the claims app as me",
    "withdraw my consent for the leave app, please", "I consent to letting my claims app run as me",
    "withdraw my consent for the leave app immediately", "remove my consent to the leave app and tell me",
    "revoke my consent for the leave app for the ops group", "I consent to the claims app for my team",
    "I do not consent to the leave app anymore", "my consent for the claims app is withdrawn",
    "I consent to the claims app acting as me", "I consent to my claims app's running as me",
])
def test_the_words_load_the_pack(words: str) -> None:
    """Mutation: drop ``references`` of the pack -> red."""
    assert tp.matched_layer("studio-approvals", words), words


@pytest.mark.parametrize("words", [
    "consent to the terms of the contract", "draft a consent form for patients", "run as me",
    "withdraw my consent for the mailing list", "consent for the Tasks app",
    "let the CRM app run as me", "get consent for the app store listing",
    "take back my leave request", "decline the meeting", "decline the claims app invoice",
    "decline the calendar app", "decline the offer from the app developer",
    "take my consent back from the clinic", "get consent from the client for the app",
    "stop the leave app", "I do not want the claims app any more",
    "I consent to the app terms", "I consent to the app terms of the vendor",
    "consent for the claims app newsletter", "the client consented to the app design",
    "I consent to the app's privacy policy", "I consent to the app's updated terms",
])
def test_the_words_of_other_things_do_not_load_the_pack(words: str) -> None:
    """Mutation: a bare "consent" in the words of the pack -> red. BRAIN-4d: drop
    ``_NO_APP_TEXT`` -> red."""
    assert tp.matched_layer("studio-approvals", words) is None, words


def test_the_two_rows_are_covered_and_no_tool_was_added() -> None:
    assert cp.COVERED["GET /api/studio/run-as/consent"] == "studio_list_approvals"
    row = "POST /api/studio/packages/{}/install/run-as/consent"
    assert cp.COVERED[row] == "studio_install_package" and row not in cp.DEBT
    assert len(st.STUDIO_APPROVAL_TOOLS) == 6
    rules = " ".join(tp.PACKS["studio-approvals"].rules.split())
    assert "Never advise the member to consent." in rules
    assert not re.search(r"never lasts|forever", rules)
