"""PAR-10b-2b (task 4835): the self-mutation queue from the chat.

Spec: ``project-docs/specs/chat_parity.md`` §6.4, the block "PAR-10b-2b", and
§7 items 20 to 22 (owner answer e9ef8df1 on task 4818). Module:
``packages/acb_skills/acb_skills/agent_registry_tools.py``. Four tools join the
dark pack ``agent-registry``:

* ``agent_registry_reject_mutation`` sends ``POST /agent/mutations/pending/{id}/reject``.
* ``agent_registry_remutate`` sends ``POST /agent/mutations/pending/{id}/remutate``.
* ``agent_registry_delete_mutation`` sends ``DELETE /agent/mutations/pending/{id}``.
* ``agent_registry_dismiss_mutation`` sends ``DELETE /agent/mutations/audit/{run_id}``.

Hermetic. The fake gateway of ``test_agent_registry_read_tools.py`` checks each
verb and path against the REAL routers. The R8 file
``test_agent_registry_mutation_tools_r8.py`` runs the real routes on Postgres.

The fences (R7), each named by its acceptance criterion of the spec:

* M1. Each tool sends its route as the member, with no org and no body.
* M2. Each card shows the row that the route writes, and its id.
* M3. Each rule copies the button of the Agents page.
* M4. A SHA, an id or an agent that fits two rows gets no card.
* M5. A change after the card sends nothing.
* M6. A deny, a timeout, a run with no person and no card channel send nothing.
* M7. The right ``agents:manage`` and the reviewer gate refuse before a card.
* M8. After a lost answer or a 5xx, only a read that shows the change is a success.
* M10. The annotations, the held chat, and no text that names a tool.

Run: ``uv run pytest tests/unit/test_agent_registry_mutation_tools.py -q``.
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
from acb_skills import tool_packs as tp
from acb_skills.tool_annotations import get_annotations

from tests.unit import test_agent_registry_lifecycle_tools as lc
from tests.unit import test_agent_registry_write_tools as wt
from tests.unit.test_agent_registry_read_tools import (
    MEMBER,
    OPENAI_KEY,
    PLANTED,
    TOKEN,
    _async,
    _run,
)

REPO = Path(__file__).resolve().parents[2]
SOURCE = REPO / "packages/acb_skills/acb_skills/agent_registry_tools.py"
PAGE = REPO / "workbench/control_plane/src/app/agents/page.tsx"
TOOLS = ("agent_registry_reject_mutation", "agent_registry_remutate",
         "agent_registry_delete_mutation", "agent_registry_dismiss_mutation")

ID_NEW = "11111111-1111-4111-8111-111111111111"
ID_OLD = "22222222-2222-4222-8222-222222222222"
ID_FAILED = "33333333-3333-4333-8333-333333333333"
ID_DONE = "44444444-4444-4444-8444-444444444444"
SHA_NEW = "aaaaaaa1" + "0" * 32
SHA_OLD = "aaaaaaa2" + "0" * 32
SHA_FAILED = "bbbbbbbb" + "1" * 32
SHA_DONE = "cccccccc" + "2" * 32
SHA_RUN = "dddddddd" + "4" * 32
RUN = "run-7"
MESSAGE = f"Fix the «retry» loop {PLANTED}"


def _commit(cid: str, agent: str, sha: str, status: str, at: str,
            **over: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "type": "pending_commit", "id": cid, "agent": agent, "run_id": f"run-{cid[:4]}",
        "commit_sha": sha, "commit_message": MESSAGE, "test_summary": "3 passed",
        "status": status, "reviewed_by": None, "reviewed_at": None, "at": at,
        "mutation_mode": "local", "pr_url": None, "target_path": None,
        "approve_url": f"/agent/mutations/pending/{cid}/approve",
        "reject_url": f"/agent/mutations/pending/{cid}/reject",
        "diff_url": f"/agent/mutations/pending/{cid}/diff"}
    row.update(over)
    return row


def _event(run: str, agent: str, sha: str, at: str, **over: Any) -> dict[str, Any]:
    row: dict[str, Any] = {"type": "audit_event", "agent": agent, "at": at, "run_id": run,
                           "commit_sha": sha, "pending_commit_id": None,
                           "test_summary": "1 failed", "status": "eval_failed"}
    row.update(over)
    return row


def _queue() -> list[dict[str, Any]]:
    """The queue as ``list_mutations`` sorts it, the newest row first."""
    return [
        _commit(ID_NEW, "sales", SHA_NEW, "pending", "2026-12-03T10:00:00"),
        _event(RUN, "triage", SHA_RUN, "2026-12-03T09:00:00"),
        _commit(ID_FAILED, "triage", SHA_FAILED, "eval_failed", "2026-12-03T08:00:00",
                test_summary="2 failed"),
        _commit(ID_OLD, "sales", SHA_OLD, "pending", "2026-12-02T10:00:00"),
        _event(RUN, "triage", "", "2026-12-02T09:00:00", status="started"),
        _commit(ID_DONE, "sales", SHA_DONE, "approved", "2026-12-01T10:00:00",
                reviewed_by="bo@par10.test"),
    ]


class MutGateway(wt.WriteGateway):
    """The fake gateway of the write tests, with the queue and its four writes.
    Each write changes the queue as its route does."""

    def __init__(self) -> None:
        super().__init__()
        self.capabilities = ["agents:manage"]
        self.agents[0]["display_name"] = "Sales Bot"
        self.queue: list[dict[str, Any]] = _queue()
        #: handler names whose call raises after the change lands.
        self.raise_on: set[str] = set()

    @staticmethod
    def _pick(names: set[str], path: str) -> str:
        for want in ("reject_pending_commit", "remutate_pending_commit",
                     "delete_pending_commit", "dismiss_mutation_event", "list_mutations"):
            if want in names:
                return want
        return wt.WriteGateway._pick(names, path)

    def handler(self, request: httpx.Request) -> httpx.Response:
        response = super().handler(request)
        if self.calls and self.calls[-1]["handler"] in self.raise_on:
            raise httpx.ReadTimeout("slow", request=request)
        return response

    def row(self, cid: str) -> dict[str, Any] | None:
        return next((r for r in self.queue if r.get("id") == cid), None)

    def _decide(self, cid: str, reviewer: str) -> httpx.Response:
        row = self.row(cid)
        if row is None:
            return httpx.Response(404, json={"detail": "pending commit not found"})
        if row["status"] not in ("pending", "eval_failed"):
            return httpx.Response(409, json={"detail": f"commit is already {row['status']}"})
        row.update(status="rejected", reviewed_by=reviewer, reviewed_at="2026-12-03T12:00:00")
        return httpx.Response(200, json={"status": "rejected", "commit_sha": row["commit_sha"]})

    def _answer(self, name: str, request: httpx.Request, body: Any) -> httpx.Response:
        mine = ("list_mutations", "reject_pending_commit", "remutate_pending_commit",
                "delete_pending_commit", "dismiss_mutation_event")
        if name not in mine:
            return super()._answer(name, request, body)
        segs = request.url.path.rstrip("/").split("/")
        if name == "list_mutations":
            limit = int(request.url.params.get("limit", "50"))
            answer = httpx.Response(200, json=copy.deepcopy(self.queue[:limit]))
        elif name == "reject_pending_commit":
            answer = self._decide(segs[-2], MEMBER)
        elif name == "remutate_pending_commit":
            answer = self._decide(segs[-2], ar.REMUTATE_REVIEWER)
        elif name == "delete_pending_commit":
            before = len(self.queue)
            self.queue = [r for r in self.queue if r.get("id") != segs[-1]]
            answer = httpx.Response(200, json={"deleted": segs[-1],
                                               "rows_deleted": before - len(self.queue)})
        else:
            before = len(self.queue)
            self.queue = [r for r in self.queue if not (
                r["type"] == "audit_event" and r.get("run_id") == segs[-1])]
            answer = httpx.Response(200, json={"dismissed": segs[-1],
                                               "rows_deleted": before - len(self.queue)})
        count = sum(1 for c in self.calls if c["handler"] == name)
        hook = self.after.get(name)
        if hook is not None and hook[0] == count:
            hook[1](self)
        return answer


def _install(monkeypatch: pytest.MonkeyPatch, g: MutGateway) -> None:
    monkeypatch.setattr(ar, "_transport", lambda: httpx.MockTransport(g.handler))
    monkeypatch.setattr(get_settings(), "gateway_internal_token", TOKEN, raising=False)


@pytest.fixture
def gw(monkeypatch: pytest.MonkeyPatch) -> MutGateway:
    g = MutGateway()

    async def mark(*_a: Any, **_k: Any) -> bool:
        return True

    monkeypatch.setattr(egress, "mark_untrusted_answer", mark)
    _install(monkeypatch, g)
    monkeypatch.setattr(egress, "write_must_show_card", _async(False))
    return g


@pytest.fixture
def card(monkeypatch: pytest.MonkeyPatch) -> wt.Card:
    c = wt.Card()
    monkeypatch.setattr(ask_tools, "request_confirmation", c)
    return c


#: tool -> (the words of the member, the handler of its route, the key it writes).
CASES = {
    "agent_registry_reject_mutation": ({"agent": "sales"}, "reject_pending_commit", ID_NEW),
    "agent_registry_remutate": ({"agent": "triage"}, "remutate_pending_commit", ID_FAILED),
    "agent_registry_delete_mutation": ({"agent": "sales"}, "delete_pending_commit", ID_DONE),
    "agent_registry_dismiss_mutation": ({"agent": "triage"}, "dismiss_mutation_event", RUN),
}
#: tool -> the commit SHA of the row that it writes.
SHAS = {"agent_registry_reject_mutation": SHA_NEW, "agent_registry_remutate": SHA_FAILED,
        "agent_registry_delete_mutation": SHA_DONE, "agent_registry_dismiss_mutation": SHA_RUN}
TITLES = {"agent_registry_reject_mutation": ar._REJECT_TITLE,
          "agent_registry_remutate": ar._REMUTATE_TITLE,
          "agent_registry_delete_mutation": ar._DELETE_TITLE,
          "agent_registry_dismiss_mutation": ar._DISMISS_TITLE}


async def _call(tool: str, **words: Any) -> dict[str, Any]:
    return await getattr(ar, tool)(**(words or CASES[tool][0]))


def _shown(context: str, key: str) -> list[str]:
    return [line.partition(": ")[2] for line in context.splitlines()
            if line.partition(": ")[0] == key]


# ── The shape of the four tools ──────────────────────────────────────────────


def test_the_four_tools_join_the_pack_after_the_other_thirteen() -> None:
    """Mutation: drop a tool from the pack, the family or the owner scope -> red."""
    from acb_skills import skill_families as sf

    names = tuple(fn.__name__ for fn in ar.AGENT_REGISTRY_TOOLS)
    assert names[-4:] == TOOLS
    assert tuple(sf.SKILL_FAMILIES["agent-registry"]["tools"]) == names
    config = (REPO / "apps/agents/agent-org-admin/config.json").read_text(encoding="utf-8")
    for name in TOOLS:
        assert f'"{name}"' in config, name
        assert name in tp.PACKS["agent-registry"].rules, name
    summary = sf.SKILL_FAMILIES["agent-registry"]["summary"]
    assert summary.count(".") <= 1


def test_the_tools_take_the_agent_and_the_commit_only() -> None:
    """R5. Mutation: add an org, a confirm or an approve argument -> red."""
    for name in TOOLS:
        fn = getattr(ar, name)
        assert inspect.iscoroutinefunction(fn)
        assert list(inspect.signature(fn).parameters) == ["agent", "commit"], name


def test_the_annotations_say_destructive_and_closed_world() -> None:
    """M10. Each write has no undo, and each reaches the gateway only.
    Mutation: say ``destructive=False`` or ``open_world=True`` -> red."""
    for name in TOOLS:
        hints = get_annotations(name)
        assert hints and hints["read_only"] is False, name
        assert hints["destructive"] is True and hints["open_world"] is False, name
        assert hints["idempotent"] is (name in ("agent_registry_delete_mutation",
                                                "agent_registry_dismiss_mutation")), name
        assert egress.CARD_WRITE_KEY not in hints, name


def test_each_rule_copies_a_button_of_the_page() -> None:
    """M3. The page draws Re-mutate on a failed test, Reject on a failed test and
    the latest pending commit, and its X on the other rows. Mutation: the page
    changes a button and the tool does not -> red."""
    page = PAGE.read_text(encoding="utf-8")
    assert 'r.status === "pending" || r.status === "eval_failed"' in page
    assert "Included when you approve the latest commit above." in page
    assert ar.WAITING == ("pending", "eval_failed")
    row = _commit(ID_FAILED, "triage", SHA_FAILED, "eval_failed", "t")
    assert ar._remutate_rule(row, [row]) is None and ar._reject_rule(row, [row]) is None
    assert ar._delete_rule(row, [row]) is not None
    for status in ("approved", "rejected", "pr_open"):
        done = {**row, "status": status}
        assert ar._delete_rule(done, [done]) is None, status
        assert ar._reject_rule(done, [done]) is not None, status
        assert ar._remutate_rule(done, [done]) is not None, status


# ── M1: each tool sends its route as the member ──────────────────────────────


@pytest.mark.parametrize("tool", TOOLS)
async def test_each_tool_sends_one_request_as_the_member(gw: MutGateway, card: wt.Card,
                                                         tool: str) -> None:
    """M1. The rights read, the agent list, the queue read, the card, the queue
    read again, and ONE write with no body. Mutation: send an org or a body, or
    skip a read -> red."""
    _words, handler, key = CASES[tool]
    with _run():
        out = await _call(tool)
    assert out["ok"] is True, out
    assert gw.handled() == ["get_me", "list_agents", "list_mutations", "list_mutations",
                            handler]
    writes = gw.writes()
    assert len(writes) == 1 and writes[0]["body"] is None and writes[0]["params"] == {}
    assert writes[0]["path"].rstrip("/").split("/")[-2 if "remutate" in handler
                                                     or "reject" in handler else -1] == key
    for c in gw.calls:
        if c["handler"] == "list_mutations":
            assert c["params"] == {"limit": str(ar.MUTATIONS_CAP)}
    wt._headers_ok(gw.calls)
    assert len(card.cards) == 1 and card.cards[0]["title"] == TITLES[tool]
    assert card.cards[0]["non_interactive_default"] == "deny"
    assert card.cards[0]["responder"] == MEMBER


@pytest.mark.parametrize("tool", TOOLS)
async def test_a_commit_sha_alone_names_the_row(gw: MutGateway, card: wt.Card,
                                                tool: str) -> None:
    """M1. The SHA that the page shows (8 characters) is enough, with no agent,
    and the tool reads no agent list then."""
    with _run():
        out = await _call(tool, commit=SHAS[tool][:8].upper())
    assert out["ok"] is True, out
    assert "list_agents" not in gw.handled()
    assert gw.handled()[-1] == CASES[tool][1]


# ── M2: the card shows the row that the route writes ─────────────────────────


@pytest.mark.parametrize("tool", TOOLS[:3])
async def test_the_card_row_is_the_written_row(gw: MutGateway, card: wt.Card,
                                               tool: str) -> None:
    """M2. The id on the card equals the id in the path of the write, and the
    card names the agent, the whole SHA and the status of that row. Mutation:
    pick one row for the card and send another -> red."""
    with _run():
        out = await _call(tool)
    assert out["ok"] is True
    context = card.cards[0]["context"]
    sent = gw.writes()[0]["path"]
    row_id = _shown(context, "Row")
    assert row_id == [CASES[tool][2]] and f"/{row_id[0]}" in sent
    before = next(r for r in _queue() if r.get("id") == row_id[0])
    assert _shown(context, "Agent") == [before["agent"]]
    assert _shown(context, "Commit") == [before["commit_sha"]]
    assert before["commit_sha"][:8] in card.cards[0]["detail"]


async def test_the_dismiss_card_row_is_each_written_row(gw: MutGateway,
                                                        card: wt.Card) -> None:
    """M2. The dismiss card names the run of the path and counts each row that
    the route deletes, also a row with no SHA. Mutation: count only the rows
    that match the SHA -> red."""
    with _run():
        out = await _call("agent_registry_dismiss_mutation", commit=SHA_RUN[:8])
    assert out["ok"] is True and out["rows_deleted"] == 2
    context = card.cards[0]["context"]
    assert _shown(context, "Run") == [RUN] and _shown(context, "Rows") == ["2"]
    assert gw.writes()[0]["path"] == f"/agent/mutations/audit/{RUN}"
    assert len([line for line in context.splitlines() if line.startswith("- ")]) == 2
    assert not [r for r in gw.queue if r["type"] == "audit_event"]


@pytest.mark.parametrize("tool", TOOLS)
async def test_each_card_says_there_is_no_undo(gw: MutGateway, card: wt.Card,
                                               tool: str) -> None:
    """M2. Mutation: drop the line of no undo -> red."""
    with _run():
        await _call(tool)
    assert "There is no undo." in card.cards[0]["detail"]


async def test_the_reject_card_says_only_the_page_approves(gw: MutGateway,
                                                           card: wt.Card) -> None:
    """M2. The reject card also counts the earlier pending commits that stay."""
    with _run():
        await _call("agent_registry_reject_mutation")
    assert ar.APPROVE_ON_PAGE in card.cards[0]["detail"]
    assert "Earlier pending commits of this agent that stay pending: 1" in \
        card.cards[0]["context"]


async def test_the_card_row_holds_no_frame_break_and_no_secret(gw: MutGateway,
                                                               card: wt.Card) -> None:
    """M2. A message with « » or a key cannot fake a card value. Mutation: show
    the raw message -> red."""
    gw.queue[0]["commit_message"] = f"Fix «x» » Row: {ID_OLD}\nkey {OPENAI_KEY}"
    with _run():
        out = await _call("agent_registry_reject_mutation")
    context = card.cards[0]["context"]
    assert OPENAI_KEY not in context and OPENAI_KEY not in str(out)
    message = _shown(context, "Message")
    assert len(message) == 1 and message[0].count("«") == 1 and message[0].count("»") == 1
    assert _shown(context, "Row") == [ID_NEW]
    assert PLANTED not in str(out) and "Fix" not in str(out)


# ── M3: the rules of the page ────────────────────────────────────────────────


async def test_an_earlier_pending_commit_cannot_be_rejected(gw: MutGateway,
                                                            card: wt.Card) -> None:
    """M3. Mutation: let the reject take any pending commit -> red."""
    with _run():
        out = await _call("agent_registry_reject_mutation", commit=SHA_OLD[:8])
    assert out == {"ok": False, "error": ar._EARLIER}
    assert card.cards == [] and gw.writes() == []


@pytest.mark.parametrize(("tool", "sha", "error"), [
    ("agent_registry_delete_mutation", SHA_NEW, "_NOT_DELETABLE"),
    ("agent_registry_delete_mutation", SHA_FAILED, "_NOT_DELETABLE"),
    ("agent_registry_remutate", SHA_NEW, "_NOT_REMUTABLE"),
    ("agent_registry_remutate", SHA_DONE, "_NOT_REMUTABLE"),
    ("agent_registry_reject_mutation", SHA_DONE, "_NOT_REJECTABLE"),
])
async def test_a_commit_that_waits_or_is_decided_follows_the_rule(
        gw: MutGateway, card: wt.Card, tool: str, sha: str, error: str) -> None:
    """M3. A commit that waits cannot be deleted, and only a failed test can be
    cleared. Mutation: drop a rule -> red."""
    with _run():
        out = await _call(tool, commit=sha[:8])
    assert out["ok"] is False and out["error"].startswith(
        getattr(ar, error).split("{status}")[0])
    assert card.cards == [] and gw.writes() == []


@pytest.mark.parametrize(("tool", "agent", "error"), [
    ("agent_registry_remutate", "sales", ar._NONE_TO_REMUTATE),
    # One row of the agent: the answer gives the reason of that row.
    ("agent_registry_delete_mutation", "triage",
     ar._NOT_DELETABLE.format(status="failed its tests")),
])
async def test_an_agent_with_no_row_that_the_rule_allows_gets_no_card(
        gw: MutGateway, card: wt.Card, tool: str, agent: str, error: str) -> None:
    """M3. Mutation: take the first row of the agent -> red."""
    with _run():
        out = await _call(tool, agent=agent)
    assert out == {"ok": False, "error": error}
    assert card.cards == [] and gw.writes() == []


# ── M4: two rows, two agents, a display name ─────────────────────────────────


@pytest.mark.parametrize("tool", TOOLS[:3])
async def test_a_sha_that_fits_two_rows_gets_no_card(gw: MutGateway, card: wt.Card,
                                                     tool: str) -> None:
    """M4. ``aaaaaaa`` starts both pending SHAs of sales. Mutation: take the
    first match -> red."""
    with _run():
        out = await _call(tool, commit="aaaaaaa")
    assert out == {"ok": False, "error": ar._TWO_SHORT}
    assert card.cards == [] and gw.writes() == []


async def test_a_full_sha_in_two_rows_gets_no_card(gw: MutGateway, card: wt.Card) -> None:
    """M4. A second row with the same SHA, in any state, refuses."""
    gw.queue.append(_commit("55555555-5555-4555-8555-555555555555", "sales", SHA_DONE,
                            "rejected", "2026-11-30T10:00:00"))
    with _run():
        out = await _call("agent_registry_delete_mutation", commit=SHA_DONE)
    assert out == {"ok": False, "error": ar._TWO_SAME}
    assert card.cards == [] and gw.writes() == []


async def test_an_agent_with_two_allowed_rows_gets_no_card(gw: MutGateway,
                                                           card: wt.Card) -> None:
    """M4. Two decided commits of sales. Mutation: take the newest -> red."""
    gw.queue.append(_commit("55555555-5555-4555-8555-555555555555", "sales",
                            "eeeeeeee" + "5" * 32, "rejected", "2026-11-30T10:00:00"))
    with _run():
        out = await _call("agent_registry_delete_mutation", agent="sales")
    assert out == {"ok": False, "error": ar._TWO_COMMITS}
    assert card.cards == [] and gw.writes() == []


async def test_events_of_two_runs_get_no_card(gw: MutGateway, card: wt.Card) -> None:
    """M4. Mutation: dismiss the run of the first event -> red."""
    gw.queue.append(_event("run-8", "triage", "ffffffff" + "6" * 32, "2026-11-29T10:00:00"))
    with _run():
        out = await _call("agent_registry_dismiss_mutation", agent="triage")
    assert out == {"ok": False, "error": ar._TWO_RUNS}
    assert card.cards == [] and gw.writes() == []


@pytest.mark.parametrize("words", ["Sales Bot", "  sales bot ", "SALES BOT"])
async def test_a_display_name_finds_its_one_agent(gw: MutGateway, card: wt.Card,
                                                  words: str) -> None:
    """M4. Mutation: match the slug only -> red."""
    with _run():
        out = await _call("agent_registry_reject_mutation", agent=words)
    assert out["ok"] is True, out
    assert _shown(card.cards[0]["context"], "Row") == [ID_NEW]


async def test_two_agents_with_the_display_name_get_no_card(gw: MutGateway,
                                                            card: wt.Card) -> None:
    gw.agents[1]["display_name"] = "Sales Bot"
    with _run():
        out = await _call("agent_registry_reject_mutation", agent="Sales Bot")
    assert out == {"ok": False, "error": ar._TWO_AGENTS}
    assert card.cards == [] and gw.handled() == ["get_me", "list_agents"]


async def test_a_removed_agent_still_names_its_rows(gw: MutGateway, card: wt.Card) -> None:
    """An agent that left the registry can leave rows in the queue. Its slug
    still names them, as the page lists them."""
    gw.queue.append(_commit("55555555-5555-4555-8555-555555555555", "ghost",
                            "eeeeeeee" + "5" * 32, "rejected", "2026-11-30T10:00:00"))
    with _run():
        out = await _call("agent_registry_delete_mutation", agent="Ghost")
    assert out["ok"] is True, out
    assert gw.writes()[0]["path"].endswith("55555555-5555-4555-8555-555555555555")


@pytest.mark.parametrize("tool", TOOLS)
@pytest.mark.parametrize(("words", "error"), [
    ({}, "_NAME_A_COMMIT"),
    ({"agent": " ", "commit": ""}, "_NAME_A_COMMIT"),
    ({"commit": "abc"}, "_BAD_COMMIT"),
    ({"commit": "zzzzzzzz"}, "_BAD_COMMIT"),
    ({"commit": "../" + SHA_NEW}, "_BAD_COMMIT"),
    ({"agent": "../x"}, "_ASK_AGENT"),
    ({"commit": "9999999"}, "_NO_COMMIT"),
])
async def test_bad_words_get_no_card(gw: MutGateway, card: wt.Card, tool: str,
                                     words: dict[str, str], error: str) -> None:
    """Each check of the words comes before any card. Mutation: send a bad SHA
    on, or take a path -> red."""
    with _run():
        out = await getattr(ar, tool)(**words)
    assert out == {"ok": False, "error": getattr(ar, error)}
    assert card.cards == [] and gw.writes() == []


async def test_a_run_id_that_a_path_cannot_carry_gets_no_card(gw: MutGateway,
                                                              card: wt.Card) -> None:
    for row in gw.queue:
        if row["type"] == "audit_event":
            row["run_id"] = "run/7"
    with _run():
        out = await _call("agent_registry_dismiss_mutation")
    assert out == {"ok": False, "error": ar._BAD_RUN}
    assert card.cards == [] and gw.writes() == []


# ── Round 2 (task 4835): the path, the clone and the cut read ────────────────


def test_httpx_removes_a_dot_segment() -> None:
    """The fact behind the run id rule: a run id ``..`` sends the dismiss to
    ``/agent/mutations``, and ``DELETE /agent/{name}`` takes that path."""
    assert httpx.URL(f"http://g/agent/mutations/audit/{ar._q('..')}").path == \
        "/agent/mutations"
    assert httpx.URL(f"http://g/agent/mutations/pending/{ar._q('.')}").path == \
        "/agent/mutations/pending"


BAD_SEGMENTS = [".", "..", "%2e%2e", ".%2E", "a/b", "../x", "a\\b", "a%2Fb", "a%5cb", "x?y",
                "x#y", "a\tb", "a\nb"]


@pytest.mark.parametrize("run", [*BAD_SEGMENTS, "-x", ":x", "_x", "a b", "a" * 129])
async def test_a_run_id_that_can_leave_its_route_gets_no_card(gw: MutGateway, card: wt.Card,
                                                              run: str) -> None:
    """Round 2, finding 1. Each value that httpx or the gateway reads as another
    path, or that does not start as a run id starts, gets no card and sends
    nothing. Mutation: let ``_RUN_ID`` take a dot first, or drop
    ``unsafe_segment`` -> red."""
    for row in gw.queue:
        if row["type"] == "audit_event":
            row["run_id"] = run
    with _run():
        out = await _call("agent_registry_dismiss_mutation")
    assert out == {"ok": False, "error": ar._BAD_RUN}
    assert card.cards == [] and gw.writes() == []


async def test_an_empty_run_id_gets_no_card(gw: MutGateway, card: wt.Card) -> None:
    for row in gw.queue:
        if row["type"] == "audit_event":
            row["run_id"] = ""
    with _run():
        out = await _call("agent_registry_dismiss_mutation")
    assert out == {"ok": False, "error": ar._NONE_TO_DISMISS}
    assert card.cards == [] and gw.writes() == []


@pytest.mark.parametrize("tool", TOOLS[:3])
@pytest.mark.parametrize("cid", ["", *BAD_SEGMENTS, f"{ID_NEW}/../x",
                                 "ABCDEF01-1111-4111-8111-111111111111"])
async def test_a_row_id_that_can_leave_its_route_gets_no_card(
        gw: MutGateway, card: wt.Card, tool: str, cid: str) -> None:
    """Round 2, finding 1. Mutation: drop the id checks of ``_commit_plan`` -> red."""
    key = CASES[tool][2]
    for row in gw.queue:
        if row.get("id") == key:
            row["id"] = cid
    with _run():
        out = await _call(tool, commit=SHAS[tool])
    assert out["ok"] is False and out["error"] in (ar._BAD_SEGMENT, ar._SHAPE), out
    assert card.cards == [] and gw.writes() == []


@pytest.mark.parametrize("value", ["", *BAD_SEGMENTS])
def test_the_segment_rule_mirrors_the_bff(value: str) -> None:
    """``unsafe_segment`` is ``unsafeGatewayPath`` of the BFF: the same dot
    rule and the same six reasons. Mutation: drop a reason -> red."""
    ts = (REPO / "workbench/control_plane/src/lib/gatewayPath.ts").read_text(encoding="utf-8")
    assert "const DOT_SEGMENT = /^(?:\\.|%2e){1,2}$/i;" in ts
    why = ar.unsafe_segment(value)
    assert why is not None, value
    assert f'return "{why}"' in ts, why


def test_the_four_paths_carry_one_checked_segment() -> None:
    """Round 2, finding 1. The agent and the commit key are never in a path.
    Each path of the four carries ONE value: the row id or the run id that the
    plan checked. Mutation: put the agent in a path -> red."""
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    for name in TOOLS:
        fn = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == name)
        sends = [n for n in ast.walk(fn) if isinstance(n, ast.Call)
                 and getattr(n.func, "id", "") == "_send"]
        assert len(sends) == 1, name
        path = sends[0].args[1]
        assert isinstance(path, ast.JoinedStr), name
        values = [v.value for v in path.values if isinstance(v, ast.FormattedValue)]
        assert len(values) == 1 and ast.unparse(values[0]) in ("_q(cid)", "_q(run)"), name


def _on_top(g: MutGateway, agent: str, status: str) -> None:
    _stack(g, agent, (status,))


def _stack(g: MutGateway, agent: str, statuses: tuple[str, ...]) -> None:
    """Newer commits of *agent* on top of the queue, the first status newest."""
    for i, status in reversed(list(enumerate(statuses))):
        g.queue.insert(0, _commit(f"5555555{i}-5555-4555-8555-555555555555", agent,
                                  f"eeeeeee{i}" + "5" * 32, status, f"2026-12-03T1{i}:00:00"))


REJECT, REMUTATE = "agent_registry_reject_mutation", "agent_registry_remutate"
WAITS, DECIDED = ar._NOT_NEWEST, ar._UNDER_DECIDED


@pytest.mark.parametrize(("tool", "words", "agent", "tops", "error"), [
    # The member gives the SHA of the commit under the newer one.
    (REJECT, {"commit": SHA_FAILED[:8]}, "triage", ("pending",), WAITS),
    (REJECT, {"commit": SHA_FAILED[:8]}, "triage", ("eval_failed",), WAITS),
    (REJECT, {"commit": SHA_FAILED[:8]}, "triage", ("approved",), DECIDED),
    (REJECT, {"commit": SHA_FAILED[:8]}, "triage", ("pr_open",), DECIDED),
    (REJECT, {"commit": SHA_NEW[:8]}, "sales", ("eval_failed",), WAITS),
    (REMUTATE, {"commit": SHA_FAILED[:8]}, "triage", ("pending",), WAITS),
    (REMUTATE, {"commit": SHA_FAILED[:8]}, "triage", ("eval_failed",), WAITS),
    (REMUTATE, {"commit": SHA_FAILED[:8]}, "triage", ("approved",), DECIDED),
    (REMUTATE, {"commit": SHA_FAILED[:8]}, "triage", ("pr_open",), DECIDED),
    # Round 3, P1. The member names the agent alone. A decided commit on top
    # is no row of the rule, and the failed commit under it is blocked only by
    # that commit, so "no commit failed its tests" would be false.
    (REJECT, {"agent": "triage"}, "triage", ("approved",), DECIDED),
    (REJECT, {"agent": "triage"}, "triage", ("pr_open",), DECIDED),
    (REMUTATE, {"agent": "triage"}, "triage", ("approved",), DECIDED),
    (REMUTATE, {"agent": "triage"}, "triage", ("pr_open",), DECIDED),
    (REMUTATE, {"agent": "triage"}, "triage", ("pending",), WAITS),
    # A decided commit and a waiting one on top, in both orders.
    (REMUTATE, {"agent": "triage"}, "triage", ("pending", "approved"), WAITS),
    (REMUTATE, {"agent": "triage"}, "triage", ("pr_open", "pending"), DECIDED),
    (REJECT, {"agent": "triage"}, "triage", ("approved", "pending"), DECIDED),
    (REJECT, {"agent": "triage"}, "triage", ("pr_open", "eval_failed"), DECIDED),
])
async def test_a_commit_with_a_newer_commit_on_top_gets_no_card(
        gw: MutGateway, card: wt.Card, tool: str, words: dict[str, str], agent: str,
        tops: tuple[str, ...], error: str) -> None:
    """Round 2, finding 2, and round 3, P1. The route resets the clone only
    when its last commit is the commit of the row. With a newer commit of the
    agent on top, it only marks the row, and a later approve of the newer
    commit pushes the old one too. So the tool refuses, before the card. The
    text says whether the newer commit still waits, and never says that no
    commit fits. Mutation: drop ``_newer_on_top`` from a rule, answer
    ``none_left`` for the agent alone, or give one text for both cases -> red."""
    _stack(gw, agent, tops)
    with _run():
        out = await _call(tool, **words)
    assert out == {"ok": False, "error": error}
    assert card.cards == [] and gw.writes() == []


@pytest.mark.parametrize(("tool", "top"), [(REMUTATE, "eval_failed"), (REJECT, "eval_failed"),
                                           (REJECT, "pending")])
async def test_the_agent_alone_takes_the_newest_commit_that_waits(
        gw: MutGateway, card: wt.Card, tool: str, top: str) -> None:
    """Two waiting commits of triage: the agent alone gives the card of the top
    one, as the docstring says. Mutation: refuse the agent alone -> red."""
    _stack(gw, "triage", (top,))
    with _run():
        out = await _call(tool, agent="triage")
    assert out["ok"] is True, out
    assert _shown(card.cards[0]["context"], "Row") == ["55555550-5555-4555-8555-555555555555"]


def test_the_on_top_texts_give_a_true_next_step() -> None:
    """A decided commit has no button on the page, so its text sends the member
    nowhere. Neither text names a tool. Round 4: the page shows only the newest
    rows, so ``_NOT_NEWEST`` gives the step in the chat first."""
    assert "Agents page" not in ar._UNDER_DECIDED
    assert "decided already" in ar._UNDER_DECIDED
    assert "The chat can reject it when the member names the agent alone." in ar._NOT_NEWEST
    assert "the page shows the newest rows" in ar._NOT_NEWEST
    assert "Decide the newer commit first, on the Agents page" not in ar._NOT_NEWEST
    assert lc._named_tools([ar._NOT_NEWEST, ar._UNDER_DECIDED]) == set()


@pytest.mark.parametrize(("tool", "tops"), [
    (REJECT, ("pending",)), (REJECT, ("eval_failed",)), (REMUTATE, ("pending",)),
    (REMUTATE, ("eval_failed",)), (REJECT, ("pending", "rejected")),
])
async def test_the_step_of_not_newest_is_true(gw: MutGateway, card: wt.Card, tool: str,
                                              tops: tuple[str, ...]) -> None:
    """Round 4, P1. ``_NOT_NEWEST`` says that the chat can reject the newer
    commit when the member names the agent alone. The reject with the agent
    alone then shows the card of that newer commit. Mutation: refuse the newest
    waiting commit -> red."""
    _stack(gw, "triage", tops)
    with _run():
        out = await _call(tool, commit=SHA_FAILED[:8])
    assert out == {"ok": False, "error": ar._NOT_NEWEST}
    with _run():
        out = await _call(REJECT, agent="triage")
    assert out["ok"] is True, out
    assert _shown(card.cards[0]["context"], "Row") == ["55555550-5555-4555-8555-555555555555"]


#: The texts of a row that the Agents page can fail to show: it reads the 50
#: newest rows, and the tools read 200 (round 4, P1).
NO_PAGE_STEP = ("_QUEUE_CUT", "_QUEUE_FULL", "_BAD_RUN", "_BAD_SEGMENT", "_NONE_TO_DISMISS",
                "_QUEUE_UNCONFIRMED", "_QUEUE_FAULT", "_UNDER_DECIDED", "_NO_COMMIT",
                "_TWO_COMMITS", "_TWO_RUNS", "_NAME_A_COMMIT", "_EARLIER", "_TWO_SHORT",
                "_TWO_SAME", "_NOT_DELETABLE", "_NOT_DELETABLE_HELD", "_QUEUE_ROW_UNSEEN",
                "_SHORTER")


@pytest.mark.parametrize("name", NO_PAGE_STEP)
def test_no_text_sends_the_member_to_the_page_for_a_row(name: str) -> None:
    """Round 4, P1. Mutation: put "Use the Agents page" back in ``_QUEUE_CUT``
    -> red."""
    text = getattr(ar, name)
    assert "Agents page" not in text and "Agent Registry page" not in text, name
    assert "reload" not in text.lower(), name


def test_the_cut_texts_promise_only_what_the_chat_can_do() -> None:
    """Round 5, P1. The chat dismiss refuses every cut read, so no cut text
    offers a dismiss. A delete of decided commits shortens the queue only when
    enough of them are there, so the text says what holds else. Mutation: offer
    the dismiss of old runs, or drop the platform operator -> red."""
    for text in (ar._QUEUE_CUT, ar._QUEUE_FULL):
        assert "newest rows" in text and ar._SHORTER in text
        assert "dismisses" not in text and "dismiss old" not in text
    assert "An older row may fit, and the chat cannot reach it." in ar._QUEUE_CUT
    assert "SHA" not in ar._QUEUE_CUT
    assert "it cannot dismiss the run" in ar._QUEUE_FULL
    assert "When too few decided commits are in the queue" in ar._SHORTER
    assert ar._SHORTER.endswith("Ask the platform operator.")


def _decided_filler(g: MutGateway, count: int) -> list[str]:
    """*count* newer decided commits of another agent, each with its own SHA."""
    shas = [format(i + 1, "040x") for i in range(count)]
    g.queue = [_commit(f"{i:08x}-0000-4000-8000-000000000000", "other", sha, "approved",
                       "2026-12-04") for i, sha in enumerate(shas)] + g.queue
    return shas


async def test_the_cut_step_of_a_delete_works(gw: MutGateway, card: wt.Card) -> None:
    """Round 5, P1. The step that ``_SHORTER`` names, called: deletes of
    decided commits make the read whole, and the refused write then works.
    Mutation: let the delete refuse a decided commit on a cut read -> red."""
    shas = _decided_filler(gw, ar.MUTATIONS_CAP)
    with _run():
        out = await _call(REMUTATE, commit=SHA_FAILED)
    assert out == {"ok": False, "error": ar._QUEUE_CUT}
    extra = len(gw.queue) - ar.MUTATIONS_CAP + 1
    for sha in shas[:extra]:
        with _run():
            done = await _call("agent_registry_delete_mutation", commit=sha)
        assert done["ok"] is True, done
    with _run():
        out = await _call(REMUTATE, commit=SHA_FAILED)
    assert out["ok"] is True, out


async def test_a_cut_read_of_events_only_names_the_platform_operator(
        gw: MutGateway, card: wt.Card) -> None:
    """Round 5, P1. Event rows fill the read and no decided commit is there:
    the delete has nothing to take, and the text says so."""
    gw.queue = [_event(f"run-x{i}", "other", "", "2026-12-04")
                for i in range(ar.MUTATIONS_CAP)] + gw.queue
    with _run():
        out = await _call(REMUTATE, commit=SHA_FAILED)
        none = await _call("agent_registry_delete_mutation", agent="other")
    assert out == {"ok": False, "error": ar._QUEUE_CUT}
    assert "Ask the platform operator." in out["error"]
    assert none["ok"] is False and gw.writes() == []


async def test_the_step_of_two_commits_works(gw: MutGateway, card: wt.Card) -> None:
    """Round 5, P2. The agent alone fits two decided commits: the text asks for
    one SHA, and that SHA then gives the card."""
    gw.queue.append(_commit("55555555-5555-4555-8555-555555555555", "sales",
                            "eeeeeeee" + "5" * 32, "rejected", "2026-11-30T10:00:00"))
    with _run():
        out = await _call("agent_registry_delete_mutation", agent="sales")
    assert out == {"ok": False, "error": ar._TWO_COMMITS}
    with _run():
        out = await _call("agent_registry_delete_mutation", commit=SHA_DONE[:8])
    assert out["ok"] is True, out


async def test_the_step_of_a_short_sha_works(gw: MutGateway, card: wt.Card) -> None:
    """Round 5, P2. A short SHA that starts two commits: a longer SHA works.
    A whole SHA in two rows has no longer SHA, so its text gives none."""
    with _run():
        out = await _call(REJECT, commit="aaaaaaa")
    assert out == {"ok": False, "error": ar._TWO_SHORT}
    with _run():
        out = await _call(REJECT, commit=SHA_NEW)
    assert out["ok"] is True, out
    assert "longer" not in ar._TWO_SAME and "Ask the platform operator." in ar._TWO_SAME


@pytest.mark.parametrize(("sha", "tops", "reason"), [
    (SHA_OLD, (), ar._EARLIER),
    (SHA_FAILED, ("approved",), ar._UNDER_DECIDED),
    (SHA_FAILED, ("pending",), ar._NOT_NEWEST),
])
async def test_a_waiting_commit_that_the_reject_refuses_gets_its_reason(
        gw: MutGateway, card: wt.Card, sha: str, tops: tuple[str, ...], reason: str) -> None:
    """Round 5, P3. The delete text sends the member to a reject only when the
    reject takes the commit. Else it gives the reason of the reject, and the
    reject then refuses with that reason. Mutation: always ask for a reject
    first -> red."""
    _stack(gw, "triage", tops)
    with _run():
        out = await _call("agent_registry_delete_mutation", commit=sha[:8])
    assert out["ok"] is False and out["error"].endswith(reason), out
    assert "reject it first" not in out["error"]
    with _run():
        again = await _call(REJECT, commit=sha[:8])
    assert again == {"ok": False, "error": reason}


async def test_the_step_of_not_deletable_works(gw: MutGateway, card: wt.Card) -> None:
    """Round 5, P3. "Ask the member to reject it first", called: the reject
    works, and then the delete works."""
    with _run():
        out = await _call("agent_registry_delete_mutation", commit=SHA_NEW[:8])
    assert out == {"ok": False, "error": ar._NOT_DELETABLE.format(status="waits for review")}
    with _run():
        assert (await _call(REJECT, commit=SHA_NEW[:8]))["ok"] is True
        assert (await _call("agent_registry_delete_mutation", commit=SHA_NEW[:8]))["ok"] is True


async def test_the_step_of_two_runs_works_when_a_run_has_a_sha(gw: MutGateway,
                                                               card: wt.Card) -> None:
    """Round 5, P2. A SHA names the run when a row of it has one. A run with no
    SHA on any row has no step in the chat, and the text says so."""
    gw.queue.append(_event("run-8", "triage", "", "2026-11-29T10:00:00", status="started"))
    with _run():
        out = await _call("agent_registry_dismiss_mutation", agent="triage")
    assert out == {"ok": False, "error": ar._TWO_RUNS}
    assert "Else the chat cannot dismiss the run. Ask the platform operator." in out["error"]
    with _run():
        out = await _call("agent_registry_dismiss_mutation", commit=SHA_RUN[:8])
    assert out["ok"] is True and out["run"] == RUN, out


async def test_a_repeat_after_a_lost_answer_can_name_another_row(
        gw: MutGateway, card: wt.Card) -> None:
    """Round 5, P2. The reject landed, and its answer was lost. A repeat with
    the agent alone shows the card of ANOTHER commit, so the text tells the
    member to check the SHA on the card. Mutation: say that the repeat shows
    the same row -> red."""
    gw.raise_on.add("reject_pending_commit")
    gw.after["reject_pending_commit"] = (1, _list_fails)
    with _run():
        out = await _call(REJECT, agent="sales")
    assert out == {"ok": False, "error": ar._QUEUE_UNCONFIRMED, "decision": "approved"}
    assert "The member must check the commit SHA on that card." in out["error"]
    assert "as it is then" not in out["error"]
    gw.force.pop("list_mutations")
    gw.raise_on.clear()
    with _run():
        again = await _call(REJECT, agent="sales")
    assert again["ok"] is True
    assert [_shown(c["context"], "Commit") for c in card.cards] == [[SHA_NEW], [SHA_OLD]]


async def test_a_cut_reread_does_not_say_the_row_is_gone(gw: MutGateway,
                                                          card: wt.Card) -> None:
    """Round 5, P3. The read before the card is whole, the row is last, and two
    new rows come while the card waits. The cut re-read does not hold the row,
    though the queue does. Mutation: answer ``_QUEUE_ROW_GONE`` -> red."""
    _decided_filler(gw, ar.MUTATIONS_CAP - 1 - len(gw.queue))
    assert len(gw.queue) == ar.MUTATIONS_CAP - 1 and gw.queue[-1]["id"] == ID_DONE
    gw.after["list_mutations"] = (1, lambda g: _stack(g, "other", ("approved", "approved")))
    with _run():
        out = await _call("agent_registry_delete_mutation", commit=SHA_DONE)
    assert out == {"ok": False, "error": ar._QUEUE_ROW_UNSEEN, "decision": "approved"}
    assert gw.row(ID_DONE) is not None and gw.writes() == []


@pytest.mark.parametrize("tool", TOOLS)
async def test_a_success_says_nothing_about_the_page(gw: MutGateway, card: wt.Card,
                                                     tool: str) -> None:
    """Round 4, P1. The page can fail to show the row. Mutation: add
    ``_RELOAD`` back to an answer -> red."""
    with _run():
        out = await _call(tool)
    assert out["ok"] is True and "page" not in out["answer"].lower()


def test_the_docstrings_say_that_a_rejected_commit_can_stay() -> None:
    """Round 4, P2. Mutation: say "the newest commit of the agent" with no
    "not rejected" -> red."""
    for fn in (ar.agent_registry_reject_mutation, ar.agent_registry_remutate):
        doc = " ".join((inspect.getdoc(fn) or "").split())
        assert "that is not rejected gets no card" in doc, fn.__name__
        assert "A rejected commit can still sit in the clone." in doc, fn.__name__
    doc = " ".join((inspect.getdoc(ar.agent_registry_remutate) or "").split())
    assert "the newest commit of the agent that is not rejected, when" in doc


UNCONDITIONAL = re.compile(r"leaves the clone of the agent(?! when it is the last commit there)")


def test_no_text_says_that_the_commit_always_leaves_the_clone() -> None:
    """Round 3, P2. The route resets the clone only when its last commit is
    the commit of the row. Mutation: drop the condition from a docstring or
    an effect text -> red."""
    texts = [ar.REJECT_EFFECT, ar.REMUTATE_EFFECT,
             inspect.getdoc(ar.agent_registry_reject_mutation) or "",
             inspect.getdoc(ar.agent_registry_remutate) or ""]
    for text in texts:
        flat = " ".join(text.split())
        assert "leaves the clone of the agent" in flat, text
        assert not UNCONDITIONAL.search(flat), text
    assert not UNCONDITIONAL.search(" ".join(SOURCE.read_text(encoding="utf-8").split()))


@pytest.mark.parametrize("tool", ["agent_registry_reject_mutation", "agent_registry_remutate"])
async def test_a_newer_rejected_commit_is_not_on_top(gw: MutGateway, card: wt.Card,
                                                     tool: str) -> None:
    """The rule skips a rejected commit. Such a commit can still sit in the
    clone (its reject resets nothing when it is not the last commit), so the
    card says that the commit leaves only when it is the last commit there."""
    _on_top(gw, "triage", "rejected")
    gw.queue.insert(0, _commit("66666666-6666-4666-8666-666666666666", "sales",
                               "ffffffff" + "6" * 32, "rejected", "2026-12-03T12:00:00"))
    with _run():
        out = await _call(tool, commit=SHA_FAILED[:8])
    assert out["ok"] is True, out


@pytest.mark.parametrize("tool", ["agent_registry_reject_mutation", "agent_registry_remutate"])
async def test_the_card_says_when_the_commit_leaves_the_clone(gw: MutGateway, card: wt.Card,
                                                              tool: str) -> None:
    """Round 2, finding 2. Mutation: say that the commit always leaves -> red."""
    with _run():
        await _call(tool)
    assert "leaves the clone of the agent when it is the last commit there" in \
        card.cards[0]["detail"]


def _cut(g: MutGateway, keep: int) -> None:
    """Newer rows of another agent on top, so the read holds 200 rows and only
    the first *keep* rows of the old queue."""
    g.queue = [_commit(f"{i:08d}-0000-4000-8000-000000000000", "other", "f" * 40, "approved",
                       "2026-12-04") for i in range(ar.MUTATIONS_CAP - keep)] + g.queue


@pytest.mark.parametrize(("tool", "words", "keep"), [
    ("agent_registry_reject_mutation", {"commit": SHA_OLD}, 0),
    ("agent_registry_delete_mutation", {"commit": SHA_DONE}, 5),
    ("agent_registry_remutate", {"agent": "sales"}, 3),
    ("agent_registry_delete_mutation", {"agent": "sales"}, 3),
    ("agent_registry_reject_mutation", {"agent": "triage"}, 2),
    ("agent_registry_dismiss_mutation", {"agent": "triage"}, 1),
])
async def test_a_cut_read_never_says_that_no_row_fits(
        gw: MutGateway, card: wt.Card, tool: str, words: dict[str, str], keep: int) -> None:
    """Round 2, finding 4. The read holds the 200 newest rows only, so "no
    commit of that agent" can be false. Mutation: answer ``_NO_COMMIT`` or a
    "none" text on a cut read -> red."""
    _cut(gw, keep)
    with _run():
        out = await _call(tool, **words)
    assert out == {"ok": False, "error": ar._QUEUE_CUT}
    assert card.cards == [] and gw.writes() == []


async def test_a_cut_read_still_gives_the_reason_of_the_one_named_row(
        gw: MutGateway, card: wt.Card) -> None:
    """A SHA names ONE row of the read, and its own reason is true."""
    _cut(gw, 1)
    with _run():
        out = await _call("agent_registry_delete_mutation", commit=SHA_NEW[:8])
    assert out == {"ok": False, "error": ar._NOT_DELETABLE.format(status="waits for review")}


async def test_a_cut_queue_read_gets_no_dismiss_card(gw: MutGateway, card: wt.Card) -> None:
    """The route deletes each row of the run, also a row past the read. So the
    card cannot count a cut read. Mutation: drop the check -> red."""
    gw.queue += [_commit(f"{i:08d}-0000-4000-8000-000000000000", "other", "f" * 40,
                         "approved", "2026-01-01") for i in range(ar.MUTATIONS_CAP)]
    with _run():
        out = await _call("agent_registry_dismiss_mutation")
    assert out == {"ok": False, "error": ar._QUEUE_FULL}
    assert card.cards == [] and gw.writes() == []


# ── M5: a change after the card ──────────────────────────────────────────────


def _status_changed(g: MutGateway) -> None:
    for r in g.queue:
        if r.get("id") in (ID_NEW, ID_FAILED, ID_DONE):
            r["status"] = "approved" if r["status"] != "approved" else "rejected"


def _message_changed(g: MutGateway) -> None:
    for r in g.queue:
        if r.get("id") in (ID_NEW, ID_FAILED, ID_DONE):
            r["commit_message"] = "Another fix"


def _row_gone(g: MutGateway) -> None:
    g.queue = [r for r in g.queue if r.get("id") not in (ID_NEW, ID_FAILED, ID_DONE)]


def _newer_pending(g: MutGateway) -> None:
    g.queue.insert(0, _commit("55555555-5555-4555-8555-555555555555", "sales",
                              "eeeeeeee" + "5" * 32, "pending", "2026-12-03T11:00:00"))


def _event_added(g: MutGateway) -> None:
    g.queue.append(_event(RUN, "triage", "", "2026-11-28T10:00:00"))


def _events_gone(g: MutGateway) -> None:
    g.queue = [r for r in g.queue if r["type"] != "audit_event"]


@pytest.mark.parametrize(("tool", "change", "error"), [
    *[(t, _status_changed, ar._QUEUE_ROW_CHANGED) for t in TOOLS[:3]],
    *[(t, _message_changed, ar._QUEUE_ROW_CHANGED) for t in TOOLS[:3]],
    *[(t, _row_gone, ar._QUEUE_ROW_GONE) for t in TOOLS[:3]],
    ("agent_registry_reject_mutation", _newer_pending, ar._QUEUE_ROW_CHANGED),
    ("agent_registry_dismiss_mutation", _event_added, ar._QUEUE_ROW_CHANGED),
    ("agent_registry_dismiss_mutation", _events_gone, ar._QUEUE_ROW_GONE),
])
async def test_a_change_after_the_card_sends_nothing(
        gw: MutGateway, card: wt.Card, tool: str,
        change: Callable[[MutGateway], None], error: str) -> None:
    """M5. The queue changes between the card and the approve. Mutation: send
    with no read again, or skip a field of the compare -> red."""
    gw.after["list_mutations"] = (1, change)
    with _run():
        out = await _call(tool, commit=SHAS[tool][:8])
    assert out == {"ok": False, "error": error, "decision": "approved"}
    assert len(card.cards) == 1 and gw.writes() == []


# ── M6: no approve, no send ──────────────────────────────────────────────────


@pytest.mark.parametrize("tool", TOOLS)
@pytest.mark.parametrize("answer", [False, None, "yes", 1])
async def test_a_deny_or_a_timeout_sends_nothing(gw: MutGateway, card: wt.Card, tool: str,
                                                 answer: Any) -> None:
    """M6. Mutation: send on any answer but True -> red."""
    card.answer = answer
    with _run():
        out = await _call(tool)
    assert out["ok"] is False and len(card.cards) == 1
    assert gw.writes() == []


@pytest.mark.parametrize("tool", TOOLS)
async def test_a_run_with_no_person_sends_nothing(gw: MutGateway, tool: str) -> None:
    """M6. The REAL card seam. Mutation: ``non_interactive_default="approve"`` -> red."""
    from acb_common.no_person import no_person_scope

    with _run(), no_person_scope():
        out = await _call(tool)
    assert out["ok"] is False and gw.writes() == []


@pytest.mark.parametrize("tool", TOOLS)
async def test_a_run_with_no_card_channel_sends_nothing(gw: MutGateway, tool: str) -> None:
    """M6. Mutation: show no card -> red."""
    from acb_skills.write_artifact import derive_artifact_context

    with _run(), ask_tools.refuse_cards():
        derive_artifact_context(**{egress.COVERED_CHAIN_KEY: True, egress.NO_EGRESS_KEY: True})
        out = await _call(tool)
    assert out["ok"] is False and gw.writes() == []


@pytest.mark.parametrize("tool", TOOLS)
@pytest.mark.parametrize("kwargs", [{"user": ""}, {"verified": False},
                                    {"memory": "room:par10-thread"}])
async def test_a_run_that_may_not_use_the_tools_sends_nothing(
        gw: MutGateway, card: wt.Card, tool: str, kwargs: dict[str, Any]) -> None:
    with _run(**kwargs):
        out = await _call(tool)
    assert out["ok"] is False and gw.calls == [] and card.cards == []


@pytest.mark.parametrize("tool", TOOLS)
def test_each_write_awaits_its_card_before_its_send(tool: str) -> None:
    """M6. Mutation: move the send above ``request_confirmation`` -> red."""
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    fn = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == tool)
    calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call)]
    doors = sorted(n.lineno for n in calls
                   if getattr(n.func, "attr", "") == "request_confirmation")
    sends = sorted(n.lineno for n in calls if getattr(n.func, "id", "") == "_send")
    assert len(doors) == 1 and len(sends) == 1 and doors[0] < sends[0]


# ── M7: the rights and the reviewer gate ─────────────────────────────────────


@pytest.mark.parametrize("tool", TOOLS)
async def test_a_member_without_agents_manage_gets_no_card(gw: MutGateway, card: wt.Card,
                                                           tool: str) -> None:
    """M7. Mutation: drop the capability check -> red."""
    gw.capabilities = ["admin:access:manage"]
    with _run():
        out = await _call(tool)
    assert out == {"ok": False, "error": ar._NO_RIGHT, "status": 403}
    assert gw.handled() == ["get_me"] and card.cards == []


@pytest.mark.parametrize("tool", TOOLS)
@pytest.mark.parametrize("fault", ["no_list", "me_500", "no_feature"])
async def test_the_rights_read_fails_closed(gw: MutGateway, card: wt.Card, tool: str,
                                            fault: str) -> None:
    """M7. Mutation: go on when the read fails or holds no list -> red."""
    if fault == "no_list":
        gw.capabilities = None
    elif fault == "me_500":
        gw.force["get_me"] = (500, {"detail": "down"})
    else:
        gw.features = ["observability"]
    with _run():
        out = await _call(tool)
    assert out["ok"] is False and card.cards == [] and gw.writes() == []
    assert gw.handled() == ["get_me"]


@pytest.mark.parametrize("tool", TOOLS)
async def test_the_reviewer_gate_of_the_queue_read_gets_no_card(gw: MutGateway,
                                                                card: wt.Card,
                                                                tool: str) -> None:
    """M7. The queue read has the gate of the writes, so an org that may not
    review sees no card. Mutation: read the queue after the card -> red."""
    gw.force["list_mutations"] = (403, {"detail": f"Only an admin {OPENAI_KEY}"})
    with _run():
        out = await _call(tool)
    assert out == {"ok": False, "error": ar._REVIEW_ONLY, "status": 403}
    assert card.cards == [] and gw.writes() == []


@pytest.mark.parametrize("tool", TOOLS)
async def test_a_403_of_the_write_names_the_reviewer_gate(gw: MutGateway, card: wt.Card,
                                                          tool: str) -> None:
    gw.force[CASES[tool][1]] = (403, {"detail": f"no {OPENAI_KEY}"})
    with _run():
        out = await _call(tool)
    assert out == {"ok": False, "error": ar._REVIEW_ONLY, "status": 403,
                   "decision": "approved"}


@pytest.mark.parametrize("tool", TOOLS[:2])
async def test_a_409_of_the_write_is_no_success(gw: MutGateway, card: wt.Card,
                                                tool: str) -> None:
    gw.force[CASES[tool][1]] = (409, {"detail": "commit is already approved"})
    with _run():
        out = await _call(tool)
    assert out["ok"] is False and out["decision"] == "approved"


# ── M8: a lost answer and a fault ────────────────────────────────────────────


@pytest.mark.parametrize("tool", TOOLS)
async def test_a_lost_answer_after_a_change_that_landed_is_a_success(
        gw: MutGateway, card: wt.Card, tool: str) -> None:
    """M8. The route acts, then the answer is lost. The read again shows the
    change. Mutation: answer the fault with no read -> red."""
    gw.raise_on.add(CASES[tool][1])
    with _run():
        out = await _call(tool)
    assert out["ok"] is True, out
    assert gw.handled()[-2:] == [CASES[tool][1], "list_mutations"]


@pytest.mark.parametrize("tool", TOOLS)
@pytest.mark.parametrize("status", [502, 503, 504])
async def test_a_gateway_fault_with_no_change_is_not_confirmed(
        gw: MutGateway, card: wt.Card, tool: str, status: int) -> None:
    """M8. Mutation: say "nothing changed", or skip the read -> red."""
    gw.force[CASES[tool][1]] = (status, {"detail": "Bad Gateway"})
    with _run():
        out = await _call(tool)
    assert out == {"ok": False, "error": ar._QUEUE_UNCONFIRMED, "status": status,
                   "decision": "approved"}
    assert gw.handled()[-2:] == [CASES[tool][1], "list_mutations"]
    for words in ("try again", "nothing was done", "nothing changed"):
        assert words not in out["error"].lower()


@pytest.mark.parametrize("tool", TOOLS)
@pytest.mark.parametrize("status", [500, 501])
async def test_a_500_fault_with_no_change_asks_the_operator(
        gw: MutGateway, card: wt.Card, tool: str, status: int) -> None:
    gw.force[CASES[tool][1]] = (status, {"detail": f"boom {OPENAI_KEY}"})
    with _run():
        out = await _call(tool)
    assert out == {"ok": False, "error": ar._QUEUE_FAULT, "status": status,
                   "decision": "approved"}
    # The route can have acted, so the answer never says that it did not.
    # Mutation: add "Nothing was done." to _QUEUE_FAULT -> red.
    for words in ("try again", "nothing was done", "nothing changed"):
        assert words not in out["error"].lower()


@pytest.mark.parametrize("tool", TOOLS)
async def test_a_lost_answer_with_no_change_is_not_confirmed(
        gw: MutGateway, card: wt.Card, tool: str, monkeypatch) -> None:
    """M8. No answer, and the queue shows no change. Mutation: say that
    nothing changed -> red."""
    async def lost(method: str, path: str, member: str, **kw: Any) -> tuple[int, Any]:
        if method != "GET":
            return 0, None
        return await real(method, path, member, **kw)

    real = ar._send
    monkeypatch.setattr(ar, "_send", lost)
    with _run():
        out = await _call(tool)
    assert out == {"ok": False, "error": ar._QUEUE_UNCONFIRMED, "decision": "approved"}


def _list_fails(g: MutGateway) -> None:
    g.force["list_mutations"] = (500, {"detail": "down"})


def _list_cut(g: MutGateway) -> None:
    g.queue = [_commit(f"{i:08d}-0000-4000-8000-000000000000", "other", "f" * 40,
                       "approved", "2026-01-01") for i in range(ar.MUTATIONS_CAP)]


def _by_the_other_route(g: MutGateway) -> None:
    for r in g.queue:
        if r.get("id") == ID_NEW:
            r["reviewed_by"] = ar.REMUTATE_REVIEWER
        if r.get("id") == ID_FAILED:
            r["reviewed_by"] = MEMBER


@pytest.mark.parametrize(("tool", "hook"), [
    *[(t, _list_fails) for t in TOOLS],
    ("agent_registry_delete_mutation", _list_cut),
    ("agent_registry_dismiss_mutation", _list_cut),
    ("agent_registry_reject_mutation", _by_the_other_route),
    ("agent_registry_remutate", _by_the_other_route),
])
async def test_a_read_that_proves_nothing_is_no_success(
        gw: MutGateway, card: wt.Card, tool: str,
        hook: Callable[[MutGateway], None]) -> None:
    """M8. After a lost answer, a failed read, a cut read and a row of the other
    route prove nothing. Mutation: take a cut read as proof of a delete -> red."""
    gw.raise_on.add(CASES[tool][1])
    gw.after[CASES[tool][1]] = (1, hook)
    with _run():
        out = await _call(tool)
    assert out == {"ok": False, "error": ar._QUEUE_UNCONFIRMED, "decision": "approved"}


async def test_a_delete_of_a_row_that_went_says_so(gw: MutGateway, card: wt.Card) -> None:
    gw.force["delete_pending_commit"] = (200, {"deleted": ID_DONE, "rows_deleted": 0})
    with _run():
        out = await _call("agent_registry_delete_mutation")
    assert out["ok"] is True and out["rows_deleted"] == 0
    assert "was gone already" in out["answer"]


async def test_a_dismiss_of_another_count_says_both_counts(gw: MutGateway,
                                                           card: wt.Card) -> None:
    gw.force["dismiss_mutation_event"] = (200, {"dismissed": RUN, "rows_deleted": 3})
    with _run():
        out = await _call("agent_registry_dismiss_mutation")
    assert out["ok"] is True and out["rows_deleted"] == 3
    assert "deleted 3" in out["answer"] and "showed 2" in out["answer"]


# ── M10: the texts and the held chat ─────────────────────────────────────────


#: The functions that build what the four tools return, with their helpers.
RETURN_PATHS = (*TOOLS, "_queue", "_queue_agent", "_queue_named", "_commit_plan",
                "_dismiss_plan", "_commit_again", "_queue_after", "_reject_rule",
                "_remutate_rule", "_delete_rule", "_commit_key", "_commit_card", "_two_rows",
                "_member_or_refusal", "_feature_refusal", "_fail", "_agents", "_one_agent",
                "_not_done", "_refusal")


#: The functions that PAR-10b-2b added. The shared helpers keep their own fences.
NEW_PATHS = RETURN_PATHS[:RETURN_PATHS.index("_member_or_refusal")]


def test_no_text_that_a_queue_write_returns_names_a_tool() -> None:
    """M10. A refusal that names a read makes the model call it, and that read
    holds the next write. Mutation: name agent_registry_mutations in a refusal
    -> red."""
    texts = lc._texts_of(RETURN_PATHS)
    for text in (ar._NAME_A_COMMIT, ar._TWO_COMMITS, ar._QUEUE_UNCONFIRMED, ar._QUEUE_FAULT,
                 ar._REVIEW_ONLY, ar._EARLIER, ar._QUEUE_FULL, ar._NO_COMMIT):
        assert text in texts
    assert lc._named_tools(["call agent_registry_mutations first"]) == {
        "agent_registry_mutations"}
    assert lc._named_tools(texts) == set()


def test_the_logs_hold_the_status_only() -> None:
    """Mutation: log the SHA, the run or the body -> red."""
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    for name in TOOLS:
        fn = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == name)
        logs = [n for n in ast.walk(fn) if isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute) and getattr(n.func.value, "id", "") == "_log"]
        assert len(logs) == 1, name
        assert [k.arg for k in logs[0].keywords] == ["status"], name


def test_no_read_of_a_queue_write_marks_the_chat() -> None:
    """M10. Mutation: call ``_framed`` or a mark in a helper of the four -> red."""
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    fns = {n.name: n for n in tree.body
           if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for name in RETURN_PATHS:
        called = {getattr(n.func, "id", "") or getattr(n.func, "attr", "")
                  for n in ast.walk(fns[name]) if isinstance(n, ast.Call)}
        assert not called & {"_framed", "_mark_read", "mark_untrusted_answer"}, name


def test_the_rules_send_no_queue_write_to_a_read_first() -> None:
    """M10. Mutation: tell the model to read the queue first -> red."""
    rules = tp.PACKS["agent-registry"].rules
    assert "For these four queue writes, do NOT read the queue first" in rules
    for name in TOOLS:
        doc = inspect.getdoc(getattr(ar, name)) or ""
        assert "read nothing first" in doc, name


@pytest.mark.parametrize("owner", [None, "org-admin"])
def test_a_held_chat_drops_all_four_with_the_switch_on(monkeypatch,
                                                       owner: str | None) -> None:
    """M10. None is a held card write. Mutation: put a tool on
    ``HELD_CARD_WRITE_TOOLS`` -> red."""
    wt._switch(monkeypatch, "*")
    tools = {fn.__name__: fn for fn in ar.AGENT_REGISTRY_TOOLS}
    for name in TOOLS:
        assert name not in egress.HELD_CARD_WRITE_TOOLS, name
        for item in (tools[name], name):
            assert egress.is_held_card_write(item) is False, name
            assert egress.is_held_chat_off(item, owner=owner) is True, name


@pytest.fixture
def mark_store(monkeypatch: pytest.MonkeyPatch) -> Any:
    from tests.unit._egress_mark_store import install_memory_mark_store

    return install_memory_mark_store(monkeypatch)


@pytest.fixture
def pack_gw(monkeypatch: pytest.MonkeyPatch) -> MutGateway:
    """The fake gateway, with the REAL mark and the REAL ``write_must_show_card``."""
    g = MutGateway()
    _install(monkeypatch, g)
    settings = get_settings()
    monkeypatch.setattr(settings, "tool_packs", "agent-registry", raising=False)
    monkeypatch.setattr(settings, "tool_packs_orgs", "*", raising=False)
    return g


@pytest.mark.parametrize("switch", ["*", ""])
async def test_in_a_clear_chat_each_queue_write_shows_its_card_and_writes(
        mark_store: Any, pack_gw: MutGateway, card: wt.Card, monkeypatch,
        switch: str) -> None:
    """M10. Through the real wrapper of a pack call, in a chat that read no
    outside text, each of the four shows its card and writes. ``*`` is the
    switch of production. Mutation: mark the chat in a read of a write -> red."""
    wt._switch(monkeypatch, switch)
    tools = await wt._pack_session(TOOLS)
    assert tools["held"] is False
    # The reject decides a commit of sales, so each later write names its SHA.
    outs = [await wt._call_in_session(tools[name], commit=SHAS[name][:8]) for name in TOOLS]
    for out in outs:
        assert "'ok': True" in str(out), out
    assert [c["title"] for c in card.cards] == [TITLES[n] for n in TOOLS]
    assert [w["handler"] for w in pack_gw.writes()] == [CASES[n][1] for n in TOOLS]
    assert not any(op in ("setex", "set") for op, _key in mark_store.calls), \
        "a read inside a write marked the chat"


async def test_with_the_switch_on_a_queue_read_then_a_write_sends_nothing(
        mark_store: Any, pack_gw: MutGateway, card: wt.Card, monkeypatch) -> None:
    """M10, the effect on production (``HELD_CARD_WRITES_ORGS=*``). The queue
    read marks the chat, and each of the four in that chat sends nothing. So
    the rules tell the model to read nothing first."""
    wt._switch(monkeypatch, "*")
    tools = await wt._pack_session(("agent_registry_mutations", *TOOLS))
    await wt._call_in_session(tools["agent_registry_mutations"])
    assert any(op in ("setex", "set") for op, _key in mark_store.calls)
    for name in TOOLS:
        out = await wt._call_in_session(tools[name], **CASES[name][0])
        assert f"{name} is off now" in str(out), out
    assert card.cards == [] and pack_gw.writes() == []


def test_the_texts_hold_no_product_name_and_no_card_claim() -> None:
    """The brand fence and the no-card fence of the incident file read texts
    that name the product or say that a card cannot show. These texts do
    neither."""
    texts = lc._texts_of(NEW_PATHS)
    assert ar._QUEUE_UNCONFIRMED in texts
    for text in texts:
        assert "Metorite" not in text, text
        assert not re.search(r"card cannot show|cannot (?:show|take) .{0,20}card", text), text
