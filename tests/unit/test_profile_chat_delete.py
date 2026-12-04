"""PAR-14 (task 5117): the chat deletes of the assistant profile.

Spec: ``project-docs/specs/chat_parity.md`` §6.2 (the settings rows). Owner
ruling: answer cda8cbf1, option a_allow_card. The chat may delete the
assistant profile behind ONE card that names the count of what goes.

The fence holds:

* the gateway takes a chat call (``X-Profile-Via``) of each of the five
  DELETE routes only as ``chat``, with the yes of the card
  (``X-Profile-Offer: 1``), while ``ASSISTANT_PROFILE_CHAT_DELETES_ORGS`` names
  the org of the session. Each other chat call stays a 422 and writes nothing;
* every other route that refuses ``X-Profile-Via`` still refuses it, with the
  yes of a card too;
* the org comes from the server-side ``UserContext``, never from a header or
  the body (R5);
* the tool ``profile_delete`` takes no member and no org. Off, on WhatsApp, or
  with nothing to delete, it shows no card and sends no DELETE. It shows ONE
  card with the count, and only an approve sends the route with the yes;
* the tool and the route agree: the headers of an approved tool call pass the
  real route, and a declined card sends nothing.

The SQL of the five routes did not change. ``test_profile_chat_delete_r8.py``
proves the chat calls against a real Postgres (R8).
"""

# ruff: noqa: F811 — the imported fixture `fake` is the argument of each test
from __future__ import annotations

import inspect
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access
from acb_common import assistant_profile as acp
from acb_common import get_settings
from acb_skills import profile_tools as pt
from gateway.routes.admin import assistant_profile as ap

from tests.unit.test_assistant_profile import (  # noqa: F401 — the fixture `fake`
    _ORG,
    _URL,
    _client,
    _FakeDB,
    _user,
    _writes,
    fake,
)

_OTHER_ORG = "22222222-2222-4222-8222-222222222222"
_YES = {"X-Profile-Via": "chat", "X-Profile-Offer": "1"}

#: The five routes, as ``(gateway path, the SQL marker of its write)``.
_ROUTES = (
    _URL,
    f"{_URL}/interview",
    f"{_URL}/interview/role",
    f"{_URL}/summaries",
    f"{_URL}/summaries/s1",
)


def _flag(monkeypatch: pytest.MonkeyPatch, orgs: str) -> None:
    monkeypatch.setattr(get_settings(), "assistant_profile_chat_deletes_orgs", orgs,
                        raising=False)


@pytest.fixture
def summaries(monkeypatch: pytest.MonkeyPatch, fake: _FakeDB) -> list[str]:
    """The one-summary delete finds the chat, and the fake takes the reset
    of the whole interview. The SQL is proved in R8."""
    gone: list[str] = []

    async def _clear_one(_db: Any, session_id: str, member: str) -> bool:
        gone.append(session_id)
        return True

    monkeypatch.setattr(ap, "clear_one_for_member", _clear_one)
    execute = fake.execute

    async def _execute(stmt: Any, params: dict[str, Any] | None = None) -> Any:
        if "assistant_profile - 'interview'" in str(stmt):
            fake.sql.append((str(stmt), dict(params or {})))
            if isinstance(fake.row, dict):
                fake.row = {k: v for k, v in fake.row.items() if k != "interview"}
            return type("R", (), {"first": lambda self: None})()
        return await execute(stmt, params)

    monkeypatch.setattr(fake, "execute", _execute)
    return gone


# ── The reader of the flag ──────────────────────────────────────────────────


@pytest.mark.parametrize(("raw", "org", "on"), [
    ("", _ORG, False), (_ORG, _ORG, True), ("*", _ORG, True),
    (_OTHER_ORG, _ORG, False), (_ORG, "", False), (_ORG, None, False)])
def test_the_reader_follows_the_list(monkeypatch, raw: str, org: Any, on: bool) -> None:
    _flag(monkeypatch, raw)
    assert acp.chat_deletes_for(org) is on


# ── The gateway: one test per row ───────────────────────────────────────────


@pytest.mark.parametrize("url", _ROUTES)
def test_each_route_takes_a_chat_delete_with_the_yes_of_the_card(
        monkeypatch, fake: _FakeDB, summaries: list[str], url: str) -> None:
    fake.row = {**fake.row, "interview": {"areas": {"role": {"state": "skipped"}}}}
    _flag(monkeypatch, _ORG)
    res = _client().delete(url, headers=_YES)
    assert res.status_code == 204, res.text
    if url.endswith("/s1"):
        assert summaries == ["s1"]
    else:
        assert _writes(fake), "the delete wrote nothing"


@pytest.mark.parametrize("url", _ROUTES)
@pytest.mark.parametrize(("orgs", "headers"), [
    (_ORG, {"X-Profile-Via": "chat"}),                         # no card
    (_ORG, {"X-Profile-Via": "chat", "X-Profile-Offer": "yes"}),
    (_ORG, {"X-Profile-Via": "whatsapp", "X-Profile-Offer": "1"}),
    ("", _YES),                                                # the flag is off
    (_OTHER_ORG, _YES),                                        # on for another org
])
def test_each_route_refuses_a_chat_delete_without_the_card_or_the_flag(
        monkeypatch, fake: _FakeDB, summaries: list[str], url: str,
        orgs: str, headers: dict[str, str]) -> None:
    _flag(monkeypatch, orgs)
    res = _client().delete(url, headers=headers)
    assert res.status_code == 422, res.text
    assert "not from the chat" in res.json()["detail"]
    assert _writes(fake) == [] and summaries == []


@pytest.mark.parametrize("url", _ROUTES)
def test_a_settings_delete_needs_no_card_and_no_flag(
        monkeypatch, fake: _FakeDB, summaries: list[str], url: str) -> None:
    _flag(monkeypatch, "")
    assert _client().delete(url).status_code == 204


def test_the_org_comes_from_the_session_never_from_a_header(
        monkeypatch, fake: _FakeDB, summaries: list[str]) -> None:
    """R5: the member of another org sends a header of a listed org. Only the
    ``UserContext`` decides."""
    _flag(monkeypatch, _ORG)
    stranger = _user(org=_OTHER_ORG)
    for url in _ROUTES:
        res = _client(stranger).delete(
            url, headers={**_YES, "X-Organization-Id": _ORG, "X-Org-Id": _ORG})
        assert res.status_code == 422, (url, res.text)
    assert _writes(fake) == [] and summaries == []


def test_the_other_refusals_of_a_chat_call_stand_with_the_card(
        monkeypatch, fake: _FakeDB) -> None:
    """Only the five deletes read the yes. A PUT of ``learning`` or of an app
    setting, and a concern with the flag of PAR-14 on, stay a 422."""
    _flag(monkeypatch, "*")
    client = _client()
    for body in ({"key": "learning", "value": False},
                 {"key": "apps", "value": {"brief": {"enabled": False}}}):
        res = client.put(_URL, json=body, headers=_YES)
        assert res.status_code == 422, (body, res.text)
    res = client.post(f"{_URL}/facts", json={"text": "Q4", "kind": "concern"}, headers=_YES)
    assert res.status_code == 422, res.text
    assert _writes(fake) == []


def test_only_the_five_routes_read_the_yes_for_a_delete() -> None:
    """A new route that calls ``_chat_delete`` widens the chat. Mutation: call
    it from another route -> red."""
    source = inspect.getsource(ap)
    callers = [name for name, fn in inspect.getmembers(ap, inspect.iscoroutinefunction)
               if "_chat_delete(" in inspect.getsource(fn)]
    assert sorted(callers) == sorted([
        "delete_assistant_profile", "delete_chat_summaries", "delete_chat_summary",
        "reset_assistant_interview", "reset_assistant_interview_area"])
    assert source.count("_chat_delete(user, ") == 5


# ── The tool ────────────────────────────────────────────────────────────────

MEMBER = "ana@alpha.example"
_GATE = {"Authorization": "Bearer x", "X-User-Email": MEMBER, "X-Profile-Via": "chat"}


class _Gateway:
    """A fake gateway for the tool: a profile, the summaries, and a log."""

    def __init__(self) -> None:
        self.profile: dict[str, Any] = {
            "facts": [{"id": "f1", "text": "a", "kind": "about"},
                      {"id": "f2", "text": "b", "kind": "work"}],
            "aliases": [{"id": "a1", "alias": "Raj", "email": "raj@x.in"}],
            "address": {"name": "Ana"}, "style": {},
            "interview": {"areas": {"role": {"state": "skipped"},
                                    "goals": {"state": "answered"}}}}
        self.summaries: list[dict[str, Any]] = [
            {"id": "s1", "title": "Plan", "date": "2026-12-01T10:00:00Z", "text": "x"},
            {"id": "s2", "title": "Ship", "date": "2026-12-02T10:00:00Z", "text": "y"},
            {"id": "s3", "title": "Hire", "date": "2026-12-03T10:00:00Z", "text": "z"}]
        self.calls: list[tuple[str, str, dict[str, str]]] = []

    async def send(self, headers: dict[str, str], method: str, path: str = "",
                   body: Any = None) -> tuple[int, Any]:
        self.calls.append((method, path, dict(headers)))
        if method == "GET" and path == "":
            return 200, self.profile
        if method == "GET" and path == "/summaries":
            return 200, {"summaries": self.summaries, "more": False}
        return 204, None

    def deletes(self) -> list[tuple[str, str, dict[str, str]]]:
        return [c for c in self.calls if c[0] == "DELETE"]


class _Cards(list):
    answer = True


@pytest.fixture
def tool(monkeypatch: pytest.MonkeyPatch):
    """The tool in the member's own web chat, with the flag on for the run's org."""
    gate = _Gateway()
    cards = _Cards()

    async def write_gate() -> dict[str, str]:
        return dict(_GATE)

    async def confirm(shown: str, reasons: list[str] | None = None,
                      title: str = pt.CONFIRM_TITLE) -> None:
        cards.append((title, list(reasons or []), shown))
        if cards.answer is not True:
            raise pt._Refused(pt.DECLINED_TEXT, "declined")

    _flag(monkeypatch, _ORG)
    monkeypatch.setattr(pt, "_run_org", lambda: _ORG)
    monkeypatch.setattr(pt, "_channel", lambda: "chat")
    monkeypatch.setattr(pt, "_write_gate", write_gate)
    monkeypatch.setattr(pt, "_confirm", confirm)
    monkeypatch.setattr(pt, "_send", gate.send)
    return gate, cards


def test_the_tool_takes_no_member_and_no_org() -> None:
    params = set(inspect.signature(pt.profile_delete).parameters)
    assert params == {"scope", "id"}
    risk = pt.profile_delete.__tool_risk__
    assert risk["destructive"] is True and risk["read_only"] is False
    assert risk["open_world"] is False


@pytest.mark.parametrize(("scope", "item", "title", "path"), [
    ("all", "", "Forget everything about you?", ""),
    ("interview", "", "Reset the interview of 2 areas?", "/interview"),
    ("interview_item", "role", "Reset 1 interview area «role»?", "/interview/role"),
    ("summaries", "", "Delete these 3 chat summaries?", "/summaries"),
    ("summary_item", "s2", "Delete this 1 chat summary?", "/summaries/s2"),
])
async def test_each_scope_shows_one_card_with_the_count_and_sends_its_route(
        tool, scope: str, item: str, title: str, path: str) -> None:
    gate, cards = tool
    out = await pt.profile_delete(scope, item)
    assert out.startswith('profile: {"status":"saved"'), out
    assert [c[0] for c in cards] == [title]
    assert pt.NO_UNDO in cards[0][1]
    [(verb, sent, headers)] = gate.deletes()
    assert (verb, sent) == ("DELETE", path)
    assert headers["X-Profile-Offer"] == "1" and headers["X-Profile-Via"] == "chat"
    assert headers["X-User-Email"] == MEMBER
    # No read before the card carries the yes.
    assert all("X-Profile-Offer" not in h for v, _p, h in gate.calls if v == "GET")


async def test_the_card_of_all_names_each_count(tool) -> None:
    _gate, cards = tool
    await pt.profile_delete("all")
    detail = cards[0][1][0]
    assert "2 facts" in detail and "1 name of a colleague" in detail
    assert "3 chat summaries" in detail


@pytest.mark.parametrize(("scope", "item"), [
    ("all", ""), ("interview", ""), ("interview_item", "role"), ("summaries", ""),
    ("summary_item", "s1")])
async def test_a_declined_card_sends_no_delete(tool, scope: str, item: str) -> None:
    gate, cards = tool
    cards.answer = False
    out = await pt.profile_delete(scope, item)
    assert out.endswith(pt.DELETE_DECLINED) and '"reason":"declined"' in out
    assert gate.deletes() == []


async def test_the_flag_off_shows_no_card_and_sends_nothing(tool, monkeypatch) -> None:
    gate, cards = tool
    _flag(monkeypatch, "")
    out = await pt.profile_delete("summaries")
    assert out.endswith(pt.DELETE_OFF)
    assert cards == [] and gate.calls == []


async def test_the_flag_reads_the_run_org_never_an_argument(tool, monkeypatch) -> None:
    """R5: the org is the run's tenant. A run of another org is off."""
    gate, cards = tool
    monkeypatch.setattr(pt, "_run_org", lambda: _OTHER_ORG)
    assert (await pt.profile_delete("all")).endswith(pt.DELETE_OFF)
    assert cards == [] and gate.calls == []


async def test_whatsapp_shows_no_card_and_sends_nothing(tool, monkeypatch) -> None:
    gate, cards = tool
    monkeypatch.setattr(pt, "_channel", lambda: "whatsapp")
    assert (await pt.profile_delete("all")).endswith(pt.DELETE_WHATSAPP)
    assert cards == [] and gate.calls == []


@pytest.mark.parametrize(("scope", "item"), [
    ("interview_item", "people"), ("summary_item", "nope")])
async def test_nothing_to_delete_shows_no_card(tool, scope: str, item: str) -> None:
    gate, cards = tool
    out = await pt.profile_delete(scope, item)
    assert out.endswith(pt.DELETE_NOTHING)
    assert cards == [] and gate.deletes() == []


async def test_a_count_that_moved_while_the_card_waited_deletes_nothing(
        tool, monkeypatch) -> None:
    gate, cards = tool

    async def confirm(shown: str, reasons: Any = None, title: str = "") -> None:
        cards.append(title)
        gate.summaries.append({"id": "s4", "title": "New", "text": "w"})

    monkeypatch.setattr(pt, "_confirm", confirm)
    out = await pt.profile_delete("summaries")
    assert out.endswith(pt.DELETE_CHANGED)
    assert gate.deletes() == []


@pytest.mark.parametrize("scope", ["summaries", "all"])
async def test_a_swap_that_keeps_the_count_deletes_nothing(tool, monkeypatch, scope) -> None:
    """Review P2: one summary goes and another comes while the card waits. The
    count stays 3, and the ids differ, so nothing is deleted."""
    gate, cards = tool

    async def confirm(shown: str, reasons: Any = None, title: str = "") -> None:
        cards.append(title)
        gate.summaries[0] = {"id": "s9", "title": "Swap", "text": "q"}

    monkeypatch.setattr(pt, "_confirm", confirm)
    out = await pt.profile_delete(scope)
    assert out.endswith(pt.DELETE_CHANGED), out
    assert gate.deletes() == []


async def test_a_fact_swap_under_forget_all_deletes_nothing(tool, monkeypatch) -> None:
    gate, cards = tool

    async def confirm(shown: str, reasons: Any = None, title: str = "") -> None:
        cards.append(title)
        gate.profile["facts"] = [{"id": "f9", "text": "new", "kind": "about"},
                                 gate.profile["facts"][1]]

    monkeypatch.setattr(pt, "_confirm", confirm)
    out = await pt.profile_delete("all")
    assert out.endswith(pt.DELETE_CHANGED), out
    assert gate.deletes() == []


async def test_forget_all_counts_a_stored_birthday(tool) -> None:
    """Review P2: only a birthday is stored. The count is above 0, so the card
    shows, and it names the birthday."""
    gate, cards = tool
    gate.profile = {"facts": [], "aliases": [], "address": {}, "style": {},
                    "celebrations": {"birthday": "03-14"}}
    gate.summaries = []
    out = await pt.profile_delete("all")
    assert out.startswith('profile: {"status":"saved"'), out
    assert "your birthday and festival picks" in cards[0][1][0]
    assert [c[0] for c in gate.deletes()] == ["DELETE"]


async def test_forget_all_counts_learning_off(tool) -> None:
    gate, cards = tool
    gate.profile = {"facts": [], "aliases": [], "learning": False}
    gate.summaries = []
    await pt.profile_delete("all")
    assert "your switch that stops learning" in cards[0][1][0]
    assert len(gate.deletes()) == 1


@pytest.mark.parametrize(("scope", "item"), [
    ("everything", ""), ("interview_item", "hobbies"), ("summary_item", "../x")])
async def test_a_bad_scope_or_id_is_refused_before_any_call(tool, scope: str, item: str) -> None:
    gate, cards = tool
    out = await pt.profile_delete(scope, item)  # type: ignore[arg-type]
    assert '"status":"refused"' in out
    assert cards == [] and gate.calls == []


# ── The tool and the route agree ────────────────────────────────────────────


@pytest.mark.parametrize("answer", [True, False])
async def test_an_approved_tool_call_passes_the_real_route_and_a_declined_one_sends_nothing(
        tool, monkeypatch, fake: _FakeDB, answer: bool) -> None:
    """The tool's own headers reach the real route of the gateway. Approve:
    204, and the row is forgotten. Decline: no request, and the row stays."""
    gate, cards = tool
    cards.answer = answer
    client = _client(UserContext(email=MEMBER, role=UserRole.EMPLOYEE, organization_id=_ORG,
                                 access=build_access([], roles=["member"])))

    async def send(headers: dict[str, str], method: str, path: str = "",
                   body: Any = None) -> tuple[int, Any]:
        if method == "GET":
            return await gate.send(headers, method, path, body)
        gate.calls.append((method, path, dict(headers)))
        res = client.request(method, f"{_URL}{path}", headers={
            k: v for k, v in headers.items() if k.startswith("X-Profile")})
        return res.status_code, None

    monkeypatch.setattr(pt, "_send", send)
    out = await pt.profile_delete("all")
    if answer:
        assert out.startswith('profile: {"status":"saved"'), out
        assert fake.row is None, "forget-all must clear the row"
    else:
        assert gate.deletes() == [] and fake.row is not None
