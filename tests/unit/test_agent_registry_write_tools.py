"""PAR-10b-1 (task 4018): the skills write and the rename of the Agent Registry, from the chat.

Spec: ``project-docs/specs/chat_parity.md`` §6.4, the block "PAR-10b (task
4018)". Module: ``packages/acb_skills/acb_skills/agent_registry_tools.py``.
Two tools join the dark pack ``agent-registry``: ``agent_registry_set_skills``
sends ``PUT /agent/{name}/skills``, and ``agent_registry_rename`` sends
``PATCH /agent/{name}`` with ``display_name`` only.

Hermetic. The fake gateway of ``test_agent_registry_read_tools.py`` checks
each verb and path against the REAL routers. ``test_agent_registry_write_tools_r8.py``
runs the skills write through the real route on a real database.

The fences (R7), each named by its acceptance criterion:

* A1. Each tool sends its route as the verified member: the internal bearer
  and ``X-User-Email``, and no org. The skills body equals the body of the
  Skills panel for the same choice.
* A2. The skills write shows ONE card on every call. The card shows the
  families that go off and come back on, the reason and the off list after
  the save, from the read of the same call.
* A3. A deny, a timeout and a run with no person send nothing. A change after
  the approve sends nothing.
* A4. Before any card the skills write refuses an agent outside the list,
  ``core``, ``apps``, an unknown family and a member without the page. A 403
  of the route comes back in plain words.
* A5. The rename sends ``{"display_name": ...}`` and no other key.
* A6. The rename card shows the old and the new name, and who sees it.
* A7. Before any card the rename refuses a hidden character, a credential
  shape and a name over 64 characters.
* A8. With ``HELD_CARD_WRITES_ORGS`` on, a held chat drops both writes, as it
  drops the avatar write (D169). Neither is on ``egress.HELD_CARD_WRITE_TOOLS``.
  With the switch off, a read of the pack does not block them. A run with no
  person sends nothing.

Run: ``uv run pytest tests/unit/test_agent_registry_write_tools.py -q``.
"""

from __future__ import annotations

import ast
import copy
import inspect
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from acb_common import get_settings
from acb_skills import agent_registry_tools as ar
from acb_skills import ask_tools, egress
from acb_skills import chat_parity as cp
from acb_skills import chat_pin_tools as cpt
from acb_skills import skill_families as sf
from acb_skills import tool_packs as tp
from acb_skills.tool_annotations import get_annotations
from gateway.routes import agent_skills as skills_routes

from tests.unit import test_agent_registry_read_tools as base
from tests.unit.test_agent_registry_read_tools import (
    GH_TOKEN,
    HTTPX_OWN,
    MEMBER,
    OPENAI_KEY,
    PLANTED,
    TOKEN,
    _async,
    _run,
)

REPO = Path(__file__).resolve().parents[2]
WRITES = ("agent_registry_set_skills", "agent_registry_rename")
PAGE = REPO / "workbench/control_plane/src/app/agents/page.tsx"
STORED_REASON = f"Too noisy {PLANTED}"


class Card(base.Card):
    """The card seam of the read tests, which also keeps the context of a card."""

    async def __call__(self, title: str, detail: str = "", context: str = "",
                       **kw: Any) -> Any:
        self.cards.append({"title": title, "detail": detail, "context": context, **kw})
        return self.answer


class WriteGateway(base.Gateway):
    """The fake gateway of the read tools, with the skills write and the rename.

    The skills of the agent ``sales`` are a store: the PUT replaces them, as
    the route does, and the GET reads them back."""

    def __init__(self) -> None:
        super().__init__()
        self.settings: list[dict[str, Any]] = [
            {"family": "email", "enabled": False, "reason": STORED_REASON,
             "set_by": "bo@par10.test", "set_at": "2026-11-20T10:00:00"}]
        self.locked: dict[str, str] = dict(skills_routes.NON_TOGGLEABLE)
        #: The resolved capabilities of the member (``GET /auth/me``).
        self.capabilities: list[str] | None = ["admin:access:manage", "agents:manage"]
        #: (status, applied) for the next write: the write lands first when
        #: *applied*, then the answer is *status*, and 0 is a lost answer.
        self.write_fault: tuple[int, bool] | None = None
        #: handler -> (the call number, a hook that runs after that call).
        self.after: dict[str, tuple[int, Callable[[WriteGateway], None]]] = {}

    @staticmethod
    def _pick(names: set[str], path: str) -> str:
        for want in ("set_agent_skills", "patch_agent"):
            if want in names:
                return want
        return base.Gateway._pick(names, path)

    def _skills(self) -> dict[str, Any]:
        return {"agent": "sales", "instance": "", "settings": copy.deepcopy(self.settings),
                "disabled_families": sorted(s["family"] for s in self.settings
                                            if not s["enabled"]),
                "non_toggleable": dict(self.locked)}

    def _answer(self, name: str, request: httpx.Request, body: Any) -> httpx.Response:
        if name == "get_me":
            me: dict[str, Any] = {"email": MEMBER, "features": list(self.features),
                                  "features_denied": []}
            if self.capabilities is not None:
                me["capabilities"] = list(self.capabilities)
            answer = httpx.Response(200, json=me)
        elif name == "get_agent_skills":
            answer = httpx.Response(200, json=self._skills())
        elif name in ("set_agent_skills", "patch_agent") and self.write_fault is not None:
            status, applied = self.write_fault
            self.write_fault = None
            if applied:
                self._answer(name, request, body)
            if status == 0:
                raise httpx.ReadTimeout("lost")
            answer = httpx.Response(status, json={"detail": "busy"})
        elif name == "set_agent_skills":
            self.settings = [{**s, "set_by": MEMBER, "set_at": "2026-12-01T09:00:00"}
                             for s in body["settings"]]
            answer = httpx.Response(200, json=self._skills())
        elif name == "patch_agent":
            agent = request.url.path.rsplit("/", 1)[1]
            for a in self.agents:
                if a["name"] == agent:
                    a["display_name"] = body["display_name"]
            answer = httpx.Response(200, json={"name": agent,
                                               "display_name": body["display_name"]})
        else:
            answer = super()._answer(name, request, body)
        count = sum(1 for c in self.calls if c["handler"] == name)
        hook = self.after.get(name)
        if hook is not None and hook[0] == count:
            hook[1](self)
        return answer


@pytest.fixture
def gw(monkeypatch: pytest.MonkeyPatch) -> WriteGateway:
    g = WriteGateway()

    async def mark(*_a: Any, **_k: Any) -> bool:
        return True

    monkeypatch.setattr(egress, "mark_untrusted_answer", mark)
    monkeypatch.setattr(ar, "_transport", lambda: httpx.MockTransport(g.handler))
    monkeypatch.setattr(get_settings(), "gateway_internal_token", TOKEN, raising=False)
    # A clear chat: no rule asks for a card. The two writes show one anyway.
    monkeypatch.setattr(egress, "write_must_show_card", _async(False))
    return g


@pytest.fixture
def card(monkeypatch: pytest.MonkeyPatch) -> Card:
    c = Card()
    monkeypatch.setattr(ask_tools, "request_confirmation", c)
    return c


def _headers_ok(calls: list[dict[str, Any]]) -> None:
    for c in calls:
        assert c["headers"]["x-user-email"] == MEMBER
        assert c["headers"]["authorization"] == f"Bearer {TOKEN}"
        assert set(c["headers"]) <= HTTPX_OWN | {"authorization", "x-user-email",
                                                 "content-type"}, c["headers"]


# ── The shape of the two tools ───────────────────────────────────────────────


def test_the_two_writes_join_the_pack_and_say_what_they_do() -> None:
    """A8 (annotations) and the pack. Mutation: say a write only reads, or that
    it leaves Metorite, or drop it from the pack -> red."""
    names = tuple(fn.__name__ for fn in ar.AGENT_REGISTRY_TOOLS)
    at = names.index(WRITES[0])
    assert names[at:at + len(WRITES)] == WRITES
    assert tuple(sf.SKILL_FAMILIES["agent-registry"]["tools"]) == names
    for name in WRITES:
        hints = get_annotations(name)
        assert hints and hints["read_only"] is False and hints["open_world"] is False, name
        assert hints["destructive"] is False, name
    assert "agent-registry" not in tp.FOLLOWS


def test_the_tools_take_no_identity_no_org_and_no_other_field() -> None:
    """R5 and A5. Mutation: add an org, a status or a description argument -> red."""
    params = {fn.__name__: tuple(inspect.signature(fn).parameters)
              for fn in ar.AGENT_REGISTRY_TOOLS}
    assert params["agent_registry_set_skills"] == ("agent", "turn_off", "turn_on", "reason")
    assert params["agent_registry_rename"] == ("agent", "display_name")


def test_the_locked_families_equal_the_route() -> None:
    """Mutation: drop ``apps`` from the copy -> red."""
    assert set(ar.NON_TOGGLEABLE) == set(skills_routes.NON_TOGGLEABLE)


def test_the_two_rows_are_covered_by_the_two_tools() -> None:
    """A9. Mutation: leave a row in DEBT -> red."""
    assert cp.COVERED["PUT /api/agent/{}/skills"] == "agent_registry_set_skills"
    assert cp.COVERED["PATCH /api/agent/{}"] == "agent_registry_rename"
    for row in ("PUT /api/agent/{}/skills", "PATCH /api/agent/{}"):
        assert row not in cp.DEBT and row not in cp.EXEMPT
    # PAR-10b-2a (task 4834) took the ceiling on from 9 to 6, MCAP-4 (task 4491)
    # from 6 to 5, and PAR-10b-2b (task 4835) from 5 to 1.
    # MCAP-6b (task 7142) added the "Not in use" write (1 to 2). Task 7143 paid it (2 to 1).
    assert cp.DEBT_CEILING["agents"] == 1
    assert 4018 in cp.WAVES["P-6"][2]


# ── A1: each tool sends its route as the member ──────────────────────────────


async def test_the_skills_write_sends_the_put_as_the_member(gw: WriteGateway,
                                                            card: Card) -> None:
    """A1. Mutation: send another path, add an org header, or skip the read
    after the approve -> red."""
    with _run():
        out = await ar.agent_registry_set_skills("Sales", turn_off=["memory"])
    assert out["ok"] is True, out
    assert gw.handled() == ["get_me", "list_agents", "get_agent_skills", "get_agent_skills",
                            "set_agent_skills"]
    _headers_ok(gw.calls)
    put = gw.writes()[0]
    assert put["method"] == "PUT" and put["path"] == "/agent/sales/skills"
    # The order of the catalog: memory before email. Email keeps its stored reason.
    assert put["body"] == {"settings": [
        {"family": "memory", "enabled": False, "reason": ""},
        {"family": "email", "enabled": False, "reason": STORED_REASON}]}
    assert out["off_now"] == ["email", "memory"]


async def test_the_rename_sends_the_patch_as_the_member(gw: WriteGateway, card: Card) -> None:
    """A1. Mutation: send another verb or path, or an org header -> red."""
    with _run():
        out = await ar.agent_registry_rename("Sales", "  Sales Bot  ")
    assert out["ok"] is True, out
    assert gw.handled() == ["get_me", "list_agents", "list_agents", "patch_agent"]
    _headers_ok(gw.calls)
    patch = gw.writes()[0]
    assert patch["method"] == "PATCH" and patch["path"] == "/agent/sales"
    assert patch["body"] == {"display_name": "Sales Bot"}


def _ui_body(catalog: list[str], state: dict[str, Any], enabled: dict[str, bool],
             reason: str) -> dict[str, Any]:
    """The body of ``save`` in ``AgentSkillsPanel`` (``app/agents/page.tsx``),
    line by line. ``test_the_ui_lines_are_the_lines_of_the_page`` holds the
    page to these lines."""
    non_toggleable = state.get("non_toggleable") or {}
    stored_reasons = {r["family"]: r["reason"] for r in state["settings"] if r["reason"]}
    settings = [{"family": f, "enabled": False,
                 "reason": reason.strip() or stored_reasons.get(f) or ""}
                for f in catalog if f not in non_toggleable and enabled.get(f) is False]
    return {"settings": settings}


def test_the_ui_lines_are_the_lines_of_the_page() -> None:
    """The mirror above copies these lines. Mutation: the page changes its
    body -> red, and the mirror must change with it."""
    src = PAGE.read_text(encoding="utf-8")
    assert "for (const f of fams) map[f.slug] = !s.disabled_families.includes(f.slug);" in src
    assert "for (const row of s.settings) if (row.reason) reasons[row.family] = row.reason;" in src
    assert ('.filter((f) => !(f.slug in nonToggleable) && enabled[f.slug] === false)'
            in src)
    assert ('.map((f) => ({ family: f.slug, enabled: false, reason: reason.trim() || '
            'storedReasons[f.slug] || "" }));') in src
    assert "body: JSON.stringify({ settings })," in src


CHOICES = [
    # (stored off with reasons, turn off, turn on, reason)
    ({"email": "Too noisy"}, ["memory"], [], ""),
    ({"email": "Too noisy"}, ["memory"], [], "context budget"),
    ({"email": "Too noisy", "crm": ""}, [], ["email"], ""),
    ({"email": "Too noisy", "crm": "old"}, ["documents", "coding"], ["crm"], "  why  "),
    ({}, ["memory", "documents"], [], ""),
    ({"memory": "a", "documents": "b"}, [], ["memory", "documents"], ""),
]


@pytest.mark.parametrize(("stored", "off", "on", "reason"), CHOICES)
def test_the_skills_body_equals_the_body_of_the_panel(stored: dict[str, str], off: list[str],
                                                      on: list[str], reason: str) -> None:
    """A1. For the same choice, the tool sends the body that the panel sends.
    Mutation: put the typed reason only on the new families, or sort the rows
    -> red."""
    catalog = list(sf.SKILL_FAMILIES)
    state = {"settings": [{"family": f, "enabled": False, "reason": r, "set_by": "x",
                           "set_at": "t"} for f, r in stored.items()],
             "disabled_families": sorted(stored), "non_toggleable": dict(skills_routes.NON_TOGGLEABLE)}
    enabled = {f: f not in stored for f in catalog}
    for f in off:
        enabled[f] = False
    for f in on:
        enabled[f] = True
    plan = ar.skills_plan(state, off, on, reason)
    assert {"settings": plan["settings"]} == _ui_body(catalog, state, enabled, reason)


# ── A2: ONE card on every call, from the read of the same call ──────────────


async def test_the_skills_write_always_shows_one_card(gw: WriteGateway, card: Card,
                                                      monkeypatch) -> None:
    """A2. The chat is clear (``write_must_show_card`` is False), and the card
    still shows. Mutation: ask only where ``_must_ask`` says so -> red."""
    assert await cpt._must_ask() is False
    with _run():
        out = await ar.agent_registry_set_skills("sales", turn_off=["memory", "documents"],
                                                 turn_on=["email"], reason="Context budget")
    assert out["ok"] is True
    assert len(card.cards) == 1
    shown = card.cards[0]
    assert shown["title"] == ar._SKILLS_TITLE and shown["responder"] == MEMBER
    assert shown["non_interactive_default"] == "deny"
    text = shown["detail"] + "\n" + shown.get("context", "")
    assert "Turn off: memory, documents" in text
    assert "Turn back on: email" in text
    assert "Reason: «Context budget»" in text
    assert "Off after the save: memory, documents" in text
    assert gw.writes()[0]["body"] == {"settings": [
        {"family": "memory", "enabled": False, "reason": "Context budget"},
        {"family": "documents", "enabled": False, "reason": "Context budget"}]}


async def test_the_card_shows_the_row_that_the_route_writes(gw: WriteGateway,
                                                            card: Card) -> None:
    """A2. The off list of the card is the server's pick: a stored family that
    the catalog does not hold, and a family that the server keeps on, go, as
    in the panel. Mutation: build the off list from the model's words alone
    -> red."""
    gw.settings.append({"family": "zz-gone", "enabled": False, "reason": "",
                        "set_by": "x", "set_at": "t"})
    gw.settings.append({"family": "crm", "enabled": False, "reason": "",
                        "set_by": "x", "set_at": "t"})
    gw.locked["crm"] = "The server keeps it on."
    with _run():
        out = await ar.agent_registry_set_skills("sales", turn_off=["memory"])
    assert out["ok"] is True
    context = card.cards[0]["context"]
    off_line = next(line for line in context.splitlines()
                    if line.startswith("Off after the save: "))
    sent = [s["family"] for s in gw.writes()[0]["body"]["settings"]]
    assert off_line == "Off after the save: " + ", ".join(sent) == \
        "Off after the save: memory, email"


async def test_a_typed_reason_names_each_family_whose_reason_it_replaces(
        gw: WriteGateway, card: Card) -> None:
    """A2. As on the page, a typed reason goes on each family that is off. The
    card names the family that loses its stored reason. Mutation: drop the
    line -> red."""
    with _run():
        await ar.agent_registry_set_skills("sales", turn_off=["memory"], reason="Budget")
    assert "replaces the stored reason of: email" in card.cards[0]["context"]
    with _run():
        await ar.agent_registry_set_skills("sales", turn_off=["documents"])
    assert "keeps its stored reason" in card.cards[1]["context"]


# ── A3: only an approve sends, and only on the same state ───────────────────


@pytest.mark.parametrize("answer", [False, None])
async def test_a_deny_or_a_timeout_sends_nothing(gw: WriteGateway, card: Card,
                                                 answer: Any) -> None:
    """A3. Mutation: send on any answer but True -> red."""
    card.answer = answer
    with _run():
        skills = await ar.agent_registry_set_skills("sales", turn_off=["memory"])
        rename = await ar.agent_registry_rename("sales", "Sales Bot")
    assert skills["ok"] is False and rename["ok"] is False
    assert gw.writes() == [] and len(card.cards) == 2
    assert "keeps its skills" in skills["error"] and "keeps its name" in rename["error"]


async def test_a_run_with_no_person_sends_nothing(gw: WriteGateway) -> None:
    """A3. The real card seam in a run with no person denies first. Mutation:
    pass ``non_interactive_default="approve"`` -> red."""
    from acb_common.no_person import no_person_scope

    with _run(), no_person_scope():
        skills = await ar.agent_registry_set_skills("sales", turn_off=["memory"])
        rename = await ar.agent_registry_rename("sales", "Sales Bot")
    assert skills["ok"] is False and rename["ok"] is False
    assert gw.writes() == []


async def test_skills_that_changed_after_the_card_get_no_write(gw: WriteGateway,
                                                               card: Card) -> None:
    """A3. Mutation: drop the read after the approve -> red."""
    def change(g: WriteGateway) -> None:
        g.settings.append({"family": "memory", "enabled": False, "reason": "other admin",
                           "set_by": "cy@par10.test", "set_at": "t2"})

    gw.after["get_agent_skills"] = (1, change)
    with _run():
        out = await ar.agent_registry_set_skills("sales", turn_off=["documents"])
    assert out == {"ok": False, "error": ar._SKILLS_CHANGED, "decision": "approved"}
    assert gw.writes() == []
    assert gw.handled() == ["get_me", "list_agents", "get_agent_skills", "get_agent_skills"]


async def test_a_name_that_changed_after_the_card_gets_no_write(gw: WriteGateway,
                                                                card: Card) -> None:
    """A6. Mutation: drop the read after the approve -> red."""
    def change(g: WriteGateway) -> None:
        g.agents[0]["display_name"] = "Renamed by Cy"

    gw.after["list_agents"] = (1, change)
    with _run():
        out = await ar.agent_registry_rename("sales", "Sales Bot")
    assert out == {"ok": False, "error": ar._NAME_CHANGED, "decision": "approved"}
    assert gw.writes() == []


# ── A4: the refusals of the skills write ─────────────────────────────────────


@pytest.mark.parametrize(("off", "on", "says"), [
    (["core"], [], "always on"),
    (["apps"], [], "always on"),
    (["Core"], [], "always on"),
    ([], ["core"], "No switch changes it"),
    (["dragons"], [], "No skill family is called dragons"),
    ([], ["no-such"], "No skill family"),
    (["memory"], ["memory"], "in both lists"),
    ([], [], "Name at least one"),
])
async def test_a_family_that_the_route_refuses_shows_no_card(gw: WriteGateway, card: Card,
                                                             off: list[str], on: list[str],
                                                             says: str) -> None:
    """A4. Mutation: let ``core`` or an unknown family reach the card -> red."""
    with _run():
        out = await ar.agent_registry_set_skills("sales", turn_off=off, turn_on=on)
    assert out["ok"] is False and says in out["error"], out
    assert gw.calls == [] and card.cards == []


async def test_an_agent_outside_the_list_shows_no_card(gw: WriteGateway, card: Card) -> None:
    """A4. Mutation: skip the list -> red."""
    with _run():
        skills = await ar.agent_registry_set_skills("ghost", turn_off=["memory"])
        rename = await ar.agent_registry_rename("ghost", "Ghost")
    assert skills == {"ok": False, "error": ar._ASK_AGENT}
    assert rename == {"ok": False, "error": ar._ASK_AGENT}
    assert gw.handled() == ["get_me", "list_agents", "get_me", "list_agents"]
    assert card.cards == []


async def test_a_member_without_the_page_shows_no_card(gw: WriteGateway, card: Card) -> None:
    """A4. Mutation: drop the feature check -> red."""
    gw.features = ["observability"]
    with _run():
        skills = await ar.agent_registry_set_skills("sales", turn_off=["memory"])
        rename = await ar.agent_registry_rename("sales", "Sales Bot")
    assert skills["status"] == 403 and rename["status"] == 403
    assert gw.handled() == ["get_me", "get_me"] and card.cards == []
    assert "No switch" not in skills["error"]


@pytest.mark.parametrize(("tool", "right"), [("skills", "admin:access:manage"),
                                             ("rename", "agents:manage")])
async def test_a_member_without_the_right_of_the_route_shows_no_card(
        gw: WriteGateway, card: Card, tool: str, right: str) -> None:
    """The route needs the right, and ``/auth/me`` gives it. So the tool
    refuses before its card. Mutation: drop the capability check -> red."""
    gw.capabilities = [c for c in gw.capabilities or [] if c != right]
    with _run():
        out = (await ar.agent_registry_set_skills("sales", turn_off=["memory"])
               if tool == "skills" else await ar.agent_registry_rename("sales", "Sales Bot"))
    assert out == {"ok": False, "error": ar._NO_RIGHT, "status": 403}
    assert gw.handled() == ["get_me"] and card.cards == []


async def test_no_capability_list_fails_closed(gw: WriteGateway, card: Card) -> None:
    gw.capabilities = None
    with _run():
        out = await ar.agent_registry_rename("sales", "Sales Bot")
    assert out == {"ok": False, "error": ar._RIGHTS_UNREAD}
    assert card.cards == []


@pytest.mark.parametrize("status", [500, 501])
async def test_a_server_fault_of_the_put_names_the_operator(gw: WriteGateway, card: Card,
                                                            status: int) -> None:
    """A 500 of the PUT is the key of a row that another org holds. A new try
    and the Skills panel fail the same way, so the answer names the operator.
    Mutation: name the panel, or say "try again" -> red."""
    gw.force["set_agent_skills"] = (status, {"detail": "Internal Server Error"})
    with _run():
        out = await ar.agent_registry_set_skills("sales", turn_off=["memory"])
    assert out == {"ok": False, "error": ar._SAVE_FAILED, "status": status,
                   "decision": "approved"}
    assert "try again" not in out["error"].lower()
    assert "panel" not in out["error"].lower()
    assert "platform operator" in out["error"]


UNCONFIRMED = [0, 502, 503, 504]


@pytest.mark.parametrize("status", UNCONFIRMED)
async def test_a_lost_answer_of_a_saved_skills_write_reads_again_and_says_done(
        gw: WriteGateway, card: Card, status: int) -> None:
    """The route saved, then the answer was lost (0) or a 502, 503 or 504. The
    tool reads again and the off list matches, so it answers the success.
    Mutation: answer "nothing changed" -> red."""
    gw.write_fault = (status, True)
    with _run():
        out = await ar.agent_registry_set_skills("sales", turn_off=["memory"])
    assert out["ok"] is True, out
    assert out["off_now"] == ["email", "memory"]
    assert gw.handled()[-2:] == ["set_agent_skills", "get_agent_skills"]


@pytest.mark.parametrize("status", UNCONFIRMED)
async def test_a_lost_answer_of_an_unsaved_skills_write_says_read_first(
        gw: WriteGateway, card: Card, status: int) -> None:
    """The route did not save. The tool never says that nothing changed, and
    never says "try again". Mutation: claim the success -> red."""
    gw.write_fault = (status, False)
    with _run():
        out = await ar.agent_registry_set_skills("sales", turn_off=["memory"])
    assert out == {"ok": False, "error": ar._SKILLS_UNCONFIRMED, "status": status,
                   "decision": "approved"}
    assert "nothing" not in out["error"].lower() and "try again" not in out["error"].lower()


@pytest.mark.parametrize("status", UNCONFIRMED)
async def test_a_lost_answer_of_a_saved_rename_reads_again_and_says_done(
        gw: WriteGateway, card: Card, status: int) -> None:
    gw.write_fault = (status, True)
    with _run():
        out = await ar.agent_registry_rename("sales", "Sales Bot")
    assert out["ok"] is True and out["display_name"] == "Sales Bot", out
    assert gw.handled()[-2:] == ["patch_agent", "list_agents"]


@pytest.mark.parametrize("status", UNCONFIRMED)
async def test_a_lost_answer_of_an_unsaved_rename_says_read_first(
        gw: WriteGateway, card: Card, status: int) -> None:
    gw.write_fault = (status, False)
    with _run():
        out = await ar.agent_registry_rename("sales", "Sales Bot")
    assert out == {"ok": False, "error": ar._RENAME_UNCONFIRMED, "status": status,
                   "decision": "approved"}
    assert "nothing" not in out["error"].lower() and "try again" not in out["error"].lower()


async def test_a_failed_read_of_the_rights_fails_closed(gw: WriteGateway, card: Card) -> None:
    """A4. Mutation: go on when ``/auth/me`` fails -> red."""
    gw.force["get_me"] = (500, {"detail": "down"})
    with _run():
        out = await ar.agent_registry_set_skills("sales", turn_off=["memory"])
    assert out == {"ok": False, "error": ar._RIGHTS_UNREAD}
    assert card.cards == [] and gw.writes() == []


async def test_a_refusal_of_the_route_comes_back_in_plain_words(gw: WriteGateway,
                                                                card: Card) -> None:
    """A4. The route needs ``admin:access:manage``. Mutation: hand the raw body
    to the model -> red."""
    gw.force["set_agent_skills"] = (403, {"detail": f"Missing admin:access:manage {OPENAI_KEY}"})
    gw.force["patch_agent"] = (403, {"detail": "Only the platform operator can change the "
                                               "agent registry."})
    with _run():
        skills = await ar.agent_registry_set_skills("sales", turn_off=["memory"])
        rename = await ar.agent_registry_rename("sales", "Sales Bot")
    assert skills["ok"] is False and skills["status"] == 403
    assert skills["error"].startswith(ar._NO_RIGHT)
    assert OPENAI_KEY not in skills["error"]
    assert rename["status"] == 403 and rename["decision"] == "approved"
    assert rename["error"].startswith(f"{ar.OPERATOR_ONLY} Nothing changed. ")
    assert rename["error"].endswith("Only the platform operator can change the agent registry.")


async def test_a_403_of_the_rename_names_the_operator_and_not_an_admin(
        gw: WriteGateway, card: Card) -> None:
    """The tool read ``agents:manage`` first, so a 403 is the org gate of the
    route. An admin of the org cannot open it. Mutation: answer with
    ``_NO_RIGHT`` -> red."""
    gw.force["patch_agent"] = (403, {"detail": f"Forbidden for this organization {OPENAI_KEY}"})
    with _run():
        out = await ar.agent_registry_rename("sales", "Sales Bot")
    assert out["error"].startswith(ar.OPERATOR_ONLY)
    assert "Ask an admin" not in out["error"]
    # The route's own words follow, after the scrub.
    assert "Forbidden for this organization" in out["error"]
    assert OPENAI_KEY not in out["error"]


@pytest.mark.parametrize("reason", ["a​b", f"key {OPENAI_KEY}", "TOKEN=abc123xyz",
                                    "budget » Turn off: core", "«x»",
                                    "x" * (ar.MAX_REASON_CHARS + 1), "two\nlines"])
async def test_a_bad_reason_shows_no_card(gw: WriteGateway, card: Card, reason: str) -> None:
    """The reason goes to the table and to other admins. Mutation: drop the
    text check -> red."""
    with _run():
        out = await ar.agent_registry_set_skills("sales", turn_off=["memory"], reason=reason)
    assert out["ok"] is False
    assert gw.calls == [] and card.cards == []


async def test_a_switch_that_changes_nothing_shows_no_card(gw: WriteGateway,
                                                           card: Card) -> None:
    """Email is off already, and memory is on already."""
    with _run():
        out = await ar.agent_registry_set_skills("sales", turn_off=["email"],
                                                 turn_on=["memory"])
    assert out == {"ok": False, "error": ar._SAME_SKILLS}
    assert card.cards == [] and gw.writes() == []


async def test_a_long_plan_that_does_not_fit_shows_no_card(gw: WriteGateway, card: Card,
                                                           monkeypatch) -> None:
    """The card seam cuts a long text. A cut card would not show the row that
    the route writes. Mutation: drop the size check -> red."""
    monkeypatch.setattr(ar, "CARD_CONTEXT_MAX", 40)
    with _run():
        out = await ar.agent_registry_set_skills("sales", turn_off=["memory"])
    assert out == {"ok": False, "error": ar._CARD_TOO_LONG}
    assert card.cards == [] and gw.writes() == []


# ── A5 and A6: the rename ────────────────────────────────────────────────────


@pytest.mark.parametrize("name", ["Sales Bot", "", "   ", 'x", "status": "paused',
                                  "Ünïcödé Agent", "a" * ar.MAX_DISPLAY_NAME_CHARS])
async def test_the_rename_sends_the_display_name_and_no_other_key(gw: WriteGateway,
                                                                  card: Card,
                                                                  name: str) -> None:
    """A5. Mutation: add a description, a status or tags to the body -> red."""
    gw.agents[0]["display_name"] = "Old Name"
    with _run():
        out = await ar.agent_registry_rename("sales", name)
    assert out["ok"] is True, out
    (patch,) = gw.writes()
    assert set(patch["body"]) == {"display_name"}
    assert patch["body"]["display_name"] == name.strip()


def test_the_source_sends_one_patch_with_one_key() -> None:
    """A5. The AST of the module: the one PATCH sends a dict literal with the
    one key ``display_name``. Mutation: add a key, or a second PATCH -> red."""
    tree = ast.parse((REPO / "packages/acb_skills/acb_skills/agent_registry_tools.py")
                     .read_text(encoding="utf-8"))
    patches = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
               and getattr(n.func, "id", "") == "_send" and n.args
               and isinstance(n.args[0], ast.Constant) and n.args[0].value == "PATCH"]
    assert len(patches) == 1
    body = next(k.value for k in patches[0].keywords if k.arg == "body")
    assert isinstance(body, ast.Dict)
    assert [k.value for k in body.keys if isinstance(k, ast.Constant)] == ["display_name"]
    assert len(body.keys) == 1


@pytest.mark.parametrize(("name", "verb"), [("agent_registry_set_skills", "PUT"),
                                            ("agent_registry_rename", "PATCH")])
def test_each_write_awaits_its_card_before_its_send(name: str, verb: str) -> None:
    """Each write shows its card before its one send, a ``_send`` of a verb that
    is not GET. So a deny, a timeout and a run with no person send nothing.
    Mutation: move the send above ``request_confirmation`` -> red."""
    tree = ast.parse((REPO / "packages/acb_skills/acb_skills/agent_registry_tools.py")
                     .read_text(encoding="utf-8"))
    fn = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == name)
    calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call)]
    doors = sorted(n.lineno for n in calls
                   if getattr(n.func, "attr", "") == "request_confirmation")
    sends = sorted(n.lineno for n in calls if getattr(n.func, "id", "") == "_send"
                   and n.args and isinstance(n.args[0], ast.Constant)
                   and n.args[0].value != "GET")
    assert len(doors) == 1 and len(sends) == 1 and doors[0] < sends[0]
    assert [n.args[0].value for n in calls if getattr(n.func, "id", "") == "_send"] == [verb]


async def test_the_rename_card_shows_the_old_and_the_new_name(gw: WriteGateway,
                                                              card: Card) -> None:
    """A6. Mutation: drop the old name or who sees it -> red."""
    gw.agents[0]["display_name"] = "Old Name"
    with _run():
        await ar.agent_registry_rename("sales", "Sales Bot")
        await ar.agent_registry_rename("sales", "")
    first, second = card.cards
    assert first["title"] == ar._RENAME_TITLE and first["responder"] == MEMBER
    assert "«Old Name»" in first["detail"] and "«Sales Bot»" in first["detail"]
    assert "Each member of your organization sees the change." in first["detail"]
    assert ar.OPERATOR_ONLY in first["detail"]
    assert "clears the name" in second["detail"] and "«Sales Bot»" in second["detail"]


async def test_the_rename_always_shows_one_card(gw: WriteGateway, card: Card) -> None:
    """A6. A clear chat still shows the card. Mutation: ask only where
    ``_must_ask`` says so -> red."""
    with _run():
        out = await ar.agent_registry_rename("sales", "Sales Bot")
    assert out["ok"] is True and len(card.cards) == 1


async def test_the_same_name_shows_no_card(gw: WriteGateway, card: Card) -> None:
    gw.agents[0]["display_name"] = "Sales Bot"
    with _run():
        out = await ar.agent_registry_rename("sales", " Sales Bot ")
    assert out == {"ok": False, "error": ar._SAME_NAME}
    assert card.cards == [] and gw.writes() == []


# ── A7: the rename refuses a bad name before any card ───────────────────────


@pytest.mark.parametrize("name", [
    "Sales​Bot", "Sales‮Bot", "Sales\nBot", "Sales\tBot",
    OPENAI_KEY, pytest.param(f"bot {GH_TOKEN}", id="bot-with-github-token"),
    "password=hunter2abc", "api_key: zzzzzzzz",
    "a" * (ar.MAX_DISPLAY_NAME_CHARS + 1), "Sales «Bot»", "»", "«",
])
async def test_a_bad_name_shows_no_card_and_sends_nothing(gw: WriteGateway, card: Card,
                                                          name: str) -> None:
    """A7. Mutation: drop the hidden, the credential or the length check -> red."""
    with _run():
        out = await ar.agent_registry_rename("sales", name)
    assert out["ok"] is False, out
    assert gw.calls == [] and card.cards == []
    assert OPENAI_KEY not in out["error"] and GH_TOKEN not in out["error"]


# ── A8: a held chat and a no_egress run ──────────────────────────────────────


def _switch(monkeypatch: pytest.MonkeyPatch, orgs: str) -> None:
    monkeypatch.setattr(get_settings(), "held_card_writes_orgs", orgs)


@pytest.mark.parametrize("owner", [None, "org-admin"])
def test_a_held_chat_drops_both_writes_as_it_drops_the_avatar(monkeypatch,
                                                              owner: str | None) -> None:
    """A8 (D169). Neither write is on ``HELD_CARD_WRITE_TOOLS``. A skills write
    can turn an access family back on, and D169 keeps a change of access off.
    So with the switch on, a held chat drops both. Mutation: put a write on the
    list -> red."""
    _switch(monkeypatch, "*")
    assert "org-admin" in egress.HELD_WRITE_OWNERS
    tools = {fn.__name__: fn for fn in ar.AGENT_REGISTRY_TOOLS}
    for name in (*WRITES, "agent_registry_set_avatar"):
        assert name not in egress.HELD_CARD_WRITE_TOOLS, name
        assert egress.CARD_WRITE_KEY not in (get_annotations(name) or {}), name
        for item in (tools[name], name):
            assert egress.is_held_card_write(item) is False, name
            assert egress.is_held_off_write(item, owner=owner) is True, name
            assert egress.is_held_chat_off(item, owner=owner) is True, name


def test_with_the_switch_off_no_write_passes_as_a_held_card_write(monkeypatch) -> None:
    """``HELD_CARD_WRITES_ORGS`` is the kill switch. Off, no tool passes, and
    the rule before D169 binds: an ``open_world=False`` write stays."""
    _switch(monkeypatch, "")
    for fn in [f for f in ar.AGENT_REGISTRY_TOOLS if f.__name__ in WRITES]:
        assert egress.is_held_card_write(fn) is False
        assert egress.is_held_chat_off(fn, owner="org-admin") is False


@pytest.fixture
def mark_store(monkeypatch: pytest.MonkeyPatch) -> Any:
    """The real mark of the chat, with Redis faked at the store layer only."""
    from tests.unit._egress_mark_store import install_memory_mark_store

    return install_memory_mark_store(monkeypatch)


@pytest.fixture
def pack_gw(monkeypatch: pytest.MonkeyPatch) -> WriteGateway:
    """The fake gateway, with the REAL ``mark_untrusted_answer`` and the REAL
    ``write_must_show_card``. The pack ``agent-registry`` is on."""
    g = WriteGateway()
    monkeypatch.setattr(ar, "_transport", lambda: httpx.MockTransport(g.handler))
    settings = get_settings()
    monkeypatch.setattr(settings, "gateway_internal_token", TOKEN, raising=False)
    monkeypatch.setattr(settings, "tool_packs", "agent-registry", raising=False)
    monkeypatch.setattr(settings, "tool_packs_orgs", "*", raising=False)
    return g


async def _pack_session(names: tuple[str, ...]) -> dict[str, Any]:
    """The tools of the pack as the orchestrator builds them for ONE run of
    MEMBER's own chat: each call goes through ``_pack_call``, which binds
    ``owner_scope`` with the mark that the run reads."""
    from orchestrator import _tool_injection as ti

    from tests.unit.test_tool_packs_choice import _run_ctx, _tenant

    ctx = {**_run_ctx(member=MEMBER, session_id="par10b-pack"), tp.PACK_RUN_KEY: "rk-par10b"}
    with _tenant():
        build = await ti._pack_tools("agent-registry", ctx, holds=())
    found = {ti._tool_name(t): t for t in build.tools}
    assert set(names) <= set(found), sorted(found)
    return {"held": build.held, **{n: found[n] for n in names}}


async def _call_in_session(tool: Any, **kwargs: Any) -> Any:
    from tests.unit.test_tool_packs_choice import _bound, _run_ctx, _tenant

    ctx = {**_run_ctx(member=MEMBER, session_id="par10b-pack"), tp.PACK_RUN_KEY: "rk-par10b"}
    with _run(), _tenant(), _bound(**ctx):
        return await getattr(tool, "func", tool)(**kwargs)


async def test_a_read_then_each_write_shows_its_card_and_writes(
        mark_store: Any, pack_gw: WriteGateway, card: Card, monkeypatch) -> None:
    """THE finding of review round 1. The rules say "read agent_registry_list
    first", and that read marks the chat. With ``HELD_CARD_WRITES_ORGS`` off
    (the default), each write must still show its card and write after the
    approve. Mutation: put a refusal of a marked chat back in a write -> red."""
    _switch(monkeypatch, "")
    tools = await _pack_session(("agent_registry_list", "agent_registry_rename",
                                 "agent_registry_set_skills"))
    assert tools["held"] is False
    listed = await _call_in_session(tools["agent_registry_list"])
    assert "agents" in str(listed), listed
    assert any(op in ("setex", "set") for op, _key in mark_store.calls), \
        "non-vacuity: the read marked the chat"
    renamed = await _call_in_session(tools["agent_registry_rename"], agent="sales",
                                     display_name="Sales Bot")
    switched = await _call_in_session(tools["agent_registry_set_skills"], agent="sales",
                                      turn_off=["memory"])
    assert "Sales Bot" in str(renamed), renamed
    assert "memory" in str(switched) and "'ok': False" not in str(switched), switched
    assert [c["title"] for c in card.cards] == [ar._RENAME_TITLE, ar._SKILLS_TITLE]
    assert [w["handler"] for w in pack_gw.writes()] == ["patch_agent", "set_agent_skills"]


@pytest.mark.parametrize("name", WRITES)
async def test_with_the_switch_on_a_direct_write_shows_its_card_and_writes(
        mark_store: Any, pack_gw: WriteGateway, card: Card, monkeypatch, name: str) -> None:
    """The flow of the rules on production (``HELD_CARD_WRITES_ORGS=*``): the
    write goes first, with the name that the member gave, and no read before
    it. Its own reads mark nothing. Mutation: let a check of the write call
    ``_framed`` -> the chat is held -> red."""
    _switch(monkeypatch, "*")
    tools = await _pack_session((name,))
    assert tools["held"] is False
    kwargs = ({"agent": "Sales", "display_name": "Sales Bot"} if name == WRITES[1]
              else {"agent": "Sales", "turn_off": ["memory"]})
    out = await _call_in_session(tools[name], **kwargs)
    assert "'ok': True" in str(out), out
    assert len(card.cards) == 1
    assert [w["handler"] for w in pack_gw.writes()] == [
        "patch_agent" if name == WRITES[1] else "set_agent_skills"]


@pytest.mark.parametrize("name", WRITES)
async def test_with_the_switch_on_a_read_then_a_write_gets_the_held_answer(
        mark_store: Any, pack_gw: WriteGateway, card: Card, monkeypatch, name: str) -> None:
    """A read of the pack marks the chat. With the switch on, a write later in
    the same turn gets the held answer: no card and no send (D169). This is
    why the rules say to call a write first."""
    _switch(monkeypatch, "*")
    tools = await _pack_session(("agent_registry_list", name))
    await _call_in_session(tools["agent_registry_list"])
    kwargs = ({"agent": "sales", "display_name": "Sales Bot"} if name == WRITES[1]
              else {"agent": "sales", "turn_off": ["memory"]})
    out = await _call_in_session(tools[name], **kwargs)
    # The held answer of ``_tool_injection._held_in_turn``, in the run's scope.
    assert isinstance(out, str) and out.startswith(f"{name} is off now."), out
    assert "read text from outside senders" in out
    assert card.cards == [] and pack_gw.writes() == []


@pytest.mark.parametrize("order", [WRITES, WRITES[::-1]])
async def test_with_the_switch_on_a_second_write_works_too(
        mark_store: Any, pack_gw: WriteGateway, card: Card, monkeypatch,
        order: tuple[str, str]) -> None:
    """A write marks nothing, so a second write in the same chat still shows
    its card and writes, in both orders. Mutation: let either write reach
    ``_framed`` -> red."""
    _switch(monkeypatch, "*")
    tools = await _pack_session(WRITES)
    args = {WRITES[0]: {"agent": "sales", "turn_off": ["memory"]},
            WRITES[1]: {"agent": "sales", "display_name": "Sales Bot"}}
    outs = [await _call_in_session(tools[n], **args[n]) for n in order]
    assert all("'ok': True" in str(o) for o in outs), outs
    assert len(card.cards) == 2
    handler = {WRITES[0]: "set_agent_skills", WRITES[1]: "patch_agent"}
    assert [w["handler"] for w in pack_gw.writes()] == [handler[n] for n in order]


@pytest.mark.parametrize("name", WRITES)
async def test_with_the_switch_on_the_display_name_finds_the_agent(
        mark_store: Any, pack_gw: WriteGateway, card: Card, monkeypatch, name: str) -> None:
    """The member says "Sales Bot", the display name of the agent ``sales``.
    The write finds the one agent with no read that marks the chat. The card
    names both, and the send goes to ``sales``. Mutation: refuse a display
    name, or send it as the path -> red."""
    _switch(monkeypatch, "*")
    pack_gw.agents[0]["display_name"] = "Sales Bot"
    tools = await _pack_session((name,))
    kwargs = ({"agent": " sales bot ", "display_name": "Revenue Bot"} if name == WRITES[1]
              else {"agent": "Sales Bot", "turn_off": ["memory"]})
    out = await _call_in_session(tools[name], **kwargs)
    assert "'ok': True" in str(out), out
    (shown,) = card.cards
    assert "sales" in shown["detail"] and "«Sales Bot»" in shown["detail"], shown
    (sent,) = pack_gw.writes()
    assert sent["path"] == ("/agent/sales" if name == WRITES[1] else "/agent/sales/skills")


@pytest.mark.parametrize("name", WRITES)
async def test_two_agents_with_one_display_name_get_no_card(gw: WriteGateway, card: Card,
                                                            name: str) -> None:
    """Only a unique match passes. Mutation: take the first match -> red."""
    gw.agents[0]["display_name"] = "Bot"
    gw.agents[1]["display_name"] = " bot "
    with _run():
        out = (await ar.agent_registry_rename("Bot", "New") if name == WRITES[1]
               else await ar.agent_registry_set_skills("Bot", turn_off=["memory"]))
    assert out == {"ok": False, "error": ar._TWO_AGENTS}
    assert card.cards == [] and gw.writes() == []


@pytest.mark.parametrize(("raw", "agents"), [
    # The slug of one agent and the display name of another: two agents.
    ("Sales", [("sales", ""), ("sales-v2", "Sales")]),
    # U+212A (KELVIN SIGN) casefolds to "k", so it names the slug "kpi" too.
    ("KPI", [("kpi", ""), ("kpi-old", "\u212aPI")]),
])
@pytest.mark.parametrize("name", WRITES)
async def test_a_slug_and_another_display_name_get_no_card(
        gw: WriteGateway, card: Card, name: str, raw: str,
        agents: list[tuple[str, str]]) -> None:
    """``_resolve`` takes the slug match and the display-name matches together.
    Two different agents refuse. Mutation: let the slug win -> red."""
    gw.agents = [base._agent(slug, display_name=shown) for slug, shown in agents]
    with _run():
        out = (await ar.agent_registry_rename(raw, "New") if name == WRITES[1]
               else await ar.agent_registry_set_skills(raw, turn_off=["memory"]))
    assert out == {"ok": False, "error": ar._TWO_AGENTS}
    assert card.cards == [] and gw.writes() == []


async def test_a_slug_that_is_also_its_own_display_name_passes(gw: WriteGateway,
                                                               card: Card) -> None:
    """One agent that matches twice is still one agent."""
    gw.agents[0]["display_name"] = "Sales"
    with _run():
        out = await ar.agent_registry_rename("sales", "Sales Bot")
    assert out["ok"] is True and len(card.cards) == 1


async def test_a_rename_server_fault_keeps_the_decision(gw: WriteGateway, card: Card) -> None:
    gw.force["patch_agent"] = (500, {"detail": "Internal Server Error"})
    with _run():
        out = await ar.agent_registry_rename("sales", "Sales Bot")
    assert out["ok"] is False and out["status"] == 500 and out["decision"] == "approved"


def _write_texts() -> list[str]:
    """Each string that a write path can return: the constants and f-string
    parts inside the two writes and each helper of the module that they call,
    and each module constant that those functions name. Docstrings are out."""
    tree = ast.parse((REPO / "packages/acb_skills/acb_skills/agent_registry_tools.py")
                     .read_text(encoding="utf-8"))
    funcs = {n.name: n for n in tree.body
             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    consts: dict[str, ast.AST] = {}
    for n in tree.body:
        if isinstance(n, (ast.Assign, ast.AnnAssign)):
            targets = n.targets if isinstance(n, ast.Assign) else [n.target]
            for t in targets:
                if isinstance(t, ast.Name) and n.value is not None:
                    consts[t.id] = n.value
    texts: list[str] = []
    seen: set[str] = set()
    todo = list(WRITES)
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        node = funcs.get(name) or consts.get(name)
        if node is None:
            continue
        body = node.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else [node]
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and body and isinstance(
                body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant):
            body = body[1:]
        parts = list(body)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            parts += list(node.args.defaults) + list(node.args.kw_defaults or [])
        for part in parts:
            if part is None:
                continue
            for sub in ast.walk(part):
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                    texts.append(sub.value)
                elif isinstance(sub, ast.Name):
                    todo.append(sub.id)
    return texts


def test_no_refusal_of_a_write_names_a_tool() -> None:
    """A text that names a tool sends the model to it, and a read of this pack
    holds the writes. Mutation: put "Read agent_registry_list" back in a text
    that a write returns -> red."""
    texts = _write_texts()
    assert any("Ask the member for the short" in t for t in texts), "non-vacuity"
    tools = {t for fam in sf.SKILL_FAMILIES.values() for t in fam["tools"]}
    named = sorted({(w, t) for t in texts for w in re.findall(r"[a-z]+(?:_[a-z]+)+", t)
                    if w in tools})
    assert named == [], named


def test_each_switchable_family_is_in_the_refusals_and_the_docstring() -> None:
    """Mutation: drop a family from the docstring -> red."""
    families = ar.switchable_families()
    assert families and "core" not in families and "apps" not in families
    doc = " ".join((ar.agent_registry_set_skills.__doc__ or "").split())
    for family in families:
        assert re.search(rf"(?<![\w-]){re.escape(family)}(?![\w-])", doc), family


async def test_a_refusal_of_a_family_lists_the_families(gw: WriteGateway, card: Card) -> None:
    with _run():
        out = await ar.agent_registry_set_skills("sales", turn_off=["dragons"])
    assert "memory" in out["error"] and "agent-registry" in out["error"]
    assert "agent_registry" not in out["error"]


async def test_a_lost_answer_of_a_clear_never_reads_as_done(gw: WriteGateway,
                                                            card: Card) -> None:
    """A failed read of the aliases gives "" for each agent. So after a lost
    answer, a "" read never proves that a clear saved. Mutation: accept "" ->
    red."""
    gw.agents[0]["display_name"] = "Old Name"
    gw.write_fault = (503, True)
    with _run():
        out = await ar.agent_registry_rename("sales", "")
    assert out == {"ok": False, "error": ar._RENAME_UNCONFIRMED, "status": 503,
                   "decision": "approved"}


async def test_a_403_that_names_a_right_gives_the_words_of_the_route(
        gw: WriteGateway, card: Card) -> None:
    """A route detail that names a missing right is the member's role, not the
    operator gate. Mutation: answer with ``OPERATOR_ONLY`` -> red."""
    gw.force["patch_agent"] = (403, {"detail": "Missing permission agents:manage"})
    with _run():
        out = await ar.agent_registry_rename("sales", "Sales Bot")
    assert ar.OPERATOR_ONLY not in out["error"]
    assert "agents:manage" in out["error"] and out["status"] == 403


def test_no_check_of_a_write_marks_the_chat() -> None:
    """The writes and each helper they call never reach ``_framed`` or
    ``_mark_read``, so a write leaves the chat clear. Mutation: frame a check
    -> red."""
    tree = ast.parse((REPO / "packages/acb_skills/acb_skills/agent_registry_tools.py")
                     .read_text(encoding="utf-8"))
    funcs = {n.name: n for n in tree.body
             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    seen: set[str] = set()
    todo = list(WRITES)
    while todo:
        name = todo.pop()
        if name in seen or name not in funcs:
            continue
        seen.add(name)
        for node in ast.walk(funcs[name]):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                todo.append(node.func.id)
    assert {"_resolve", "_agents", "_skills_state", "_display_name",
            "_feature_refusal"} <= seen
    assert not seen & {"_framed", "_mark_read", "mark_untrusted_answer"}, seen


async def test_a_held_build_drops_both_writes(mark_store: Any, pack_gw: WriteGateway,
                                              monkeypatch) -> None:
    """A8. With the switch on, a pack built in a chat that read outside text
    drops both writes, as it drops the avatar write, and keeps the reads.
    Mutation: put a write on ``HELD_CARD_WRITE_TOOLS`` -> it stays -> red."""
    from tests.unit.test_tool_packs_choice import _bound, _run_ctx, _tenant

    _switch(monkeypatch, "*")
    ctx = {**_run_ctx(member=MEMBER, session_id="par10b-pack"), tp.PACK_RUN_KEY: "rk-par10b"}
    with _tenant(), _bound(**ctx):
        assert await egress.mark_untrusted_answer()
    from orchestrator import _tool_injection as ti

    with _tenant():
        build = await ti._pack_tools("agent-registry", ctx, holds=())
    names = {ti._tool_name(t) for t in build.tools}
    assert build.held is True
    assert not set(WRITES) & names
    assert "agent_registry_set_avatar" not in names
    assert {"agent_registry_list", "agent_registry_skills"} <= names, names


async def test_a_run_with_no_card_channel_sends_nothing(gw: WriteGateway) -> None:
    """A covered run with no card channel reaches the REAL card seam, which
    denies. Mutation: show no card, or pass ``non_interactive_default="approve"``
    -> red."""
    from acb_skills.write_artifact import derive_artifact_context

    with _run(), ask_tools.refuse_cards():
        derive_artifact_context(**{egress.COVERED_CHAIN_KEY: True, egress.NO_EGRESS_KEY: True})
        skills = await ar.agent_registry_set_skills("sales", turn_off=["memory"])
        rename = await ar.agent_registry_rename("sales", "Sales Bot")
    assert skills["ok"] is False and rename["ok"] is False
    assert gw.writes() == []


# ── The runs that may not use the tools ──────────────────────────────────────


@pytest.mark.parametrize("kwargs", [{"user": ""}, {"verified": False},
                                    {"memory": "room:par10-thread"}])
async def test_a_run_that_may_not_use_the_tools_sends_nothing(gw: WriteGateway, card: Card,
                                                              kwargs: dict[str, Any]) -> None:
    with _run(**kwargs):
        skills = await ar.agent_registry_set_skills("sales", turn_off=["memory"])
        rename = await ar.agent_registry_rename("sales", "Sales Bot")
    assert skills["ok"] is False and rename["ok"] is False
    assert gw.calls == [] and card.cards == []


async def test_a_whatsapp_run_sends_nothing(gw: WriteGateway, card: Card, monkeypatch) -> None:
    monkeypatch.setattr(cpt, "_on_whatsapp", lambda: True)
    with _run():
        out = await ar.agent_registry_set_skills("sales", turn_off=["memory"])
    assert out["ok"] is False and "web app" in out["error"]
    assert gw.calls == [] and card.cards == []


def test_the_pack_rules_name_the_two_writes_and_nothing_more() -> None:
    """The rules say what the chat can change, and send the rest to the page.
    Mutation: say the chat registers an agent -> red."""
    rules = tp.PACKS["agent-registry"].rules
    for name in WRITES:
        assert name in rules
    assert "have no tool yet" not in rules
    # PAR-10b-2b (task 4835): the chat may reject, but the approve and the diff
    # stay on the page (chat_parity.md section 7, items 20 and 22).
    assert re.search(r"To approve a commit or to read its diff, tell the member to use\s+the",
                     rules)
    text = sf.SKILL_FAMILIES["agent-registry"]["description"]
    assert "No tool approves a commit or reads a diff" in text
