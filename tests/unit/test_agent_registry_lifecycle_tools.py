"""PAR-10b-2a (task 4834): register, pull and remove an agent, from the chat.

Spec: ``project-docs/specs/chat_parity.md`` §6.4, the block "PAR-10b-2a (task
4834)", and §7 items 17 to 19 (owner answer e9ef8df1 on task 4818). Module:
``packages/acb_skills/acb_skills/agent_registry_tools.py``. Three tools join
the dark pack ``agent-registry``:

* ``agent_registry_register`` sends ``POST /agent`` with an ``owner/repo``
  slug that it checks itself, the link that it builds, and the five fields of
  config.json that its card shows. It never sends ``local_path``.
* ``agent_registry_pull`` sends ``POST /agent/{name}/pull``.
* ``agent_registry_remove`` sends ``DELETE /agent/{name}``.

Hermetic. The fake gateway of ``test_agent_registry_read_tools.py`` checks each
verb and path against the REAL routers. No R8 test applies: the three routes
write ``agents.json``, the clone directory and the table ``dynamic_agents``,
which is deployment-wide and has no ``organization_id`` (the registry is one
for every org). So no tenant row can leak, and no tenant SQL is new here.

The fences (R7), each named by its acceptance criterion of the spec:

* L1. The slug check refuses a login, a link, a path, "..", a space and a
  look-alike character, before any request.
* L2. The register body holds exactly six keys. The link is built by the
  tool, and ``local_path`` is never in it.
* L3. Each card shows exactly what the tool sends.
* L4. Each tool reads again after the approve, and sends nothing when the
  state changed.
* L5. A deny, a timeout, a run with no person and a run with no card channel
  send nothing.
* L6. The right ``agents:manage`` is read before the card, and the read fails
  closed. A 403 names the operator, and a 5xx never says "try again". After no
  answer, a 502, a 503 or a 504, the tool reads the list again. It answers the
  success when the list shows the change, and else says the change is not
  confirmed.
* L7. A held chat drops all three where ``HELD_CARD_WRITES_ORGS`` is on. With
  the switch off, a read of the pack marks the chat. The remove still shows its
  card and writes. The register and the pull say ``open_world=True``, so the
  guard of a pack call holds them in that chat. With the switch on (production),
  a list read and then a write in the same turn sends nothing. In a clear chat
  each of the three shows its card and writes through the real wrapper of a
  pack call, with the switch on or off, and no read inside a write marks.
* L8. The source sends one POST for the register with its keys pinned, one
  POST for the pull with no body, and one DELETE for the remove.

Run: ``uv run pytest tests/unit/test_agent_registry_lifecycle_tools.py -q``.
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
from acb_skills import skill_families as sf
from acb_skills import tool_packs as tp
from acb_skills.tool_annotations import get_annotations
from gateway.routes import agent as agent_routes

from tests.unit import test_agent_registry_write_tools as wt
from tests.unit.test_agent_registry_read_tools import (
    GH_TOKEN,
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
TOOLS = ("agent_registry_register", "agent_registry_pull", "agent_registry_remove")
SLUG = "acme/sales-agent"
BODY_KEYS = ("name", "description", "repo_url", "tags", "integrations",
             "optional_integrations")


def _config(**over: Any) -> dict[str, Any]:
    cfg: dict[str, Any] = {
        "name": "Sales Agent", "description": f"Sells things.\n{PLANTED}",
        "tags": ["sales", "crm"], "integrations": ["hubspot"],
        "optional_integrations": ["gmail"], "runtime": "maf", "api_key": OPENAI_KEY,
        "notes": f"call with {GH_TOKEN}", "entry": "agents.py"}
    cfg.update(over)
    return cfg


class LifeGateway(wt.WriteGateway):
    """The fake gateway of the write tests, with the register, the pull and the
    remove. ``configs`` maps a slug to the answer of ``GET /agent/config``."""

    def __init__(self) -> None:
        super().__init__()
        self.capabilities = ["agents:manage"]
        self.agents[0]["behind_by"] = 3
        self.agents[0]["display_name"] = "Sales Bot"
        self.configs: dict[str, tuple[int, Any]] = {SLUG: (200, _config())}
        #: handler names whose call raises, as a timeout of the network does.
        self.raise_on: set[str] = set()
        #: the commits that a pull leaves behind. At 0 the route leaves
        #: ``behind_by`` out of the list, as ``list_agents`` does.
        self.pull_left = 0

    @staticmethod
    def _pick(names: set[str], path: str) -> str:
        for want in ("register_agent", "pull_agent", "remove_agent"):
            if want in names:
                return want
        return wt.WriteGateway._pick(names, path)

    def handler(self, request: httpx.Request) -> httpx.Response:
        response = super().handler(request)
        if self.calls and self.calls[-1]["handler"] in self.raise_on:
            raise httpx.ReadTimeout("slow", request=request)
        return response

    def _answer(self, name: str, request: httpx.Request, body: Any) -> httpx.Response:
        if name not in ("get_agent_config", "register_agent", "pull_agent", "remove_agent"):
            return super()._answer(name, request, body)
        agent = request.url.path.rstrip("/").split("/")
        if name == "get_agent_config":
            status, data = self.configs.get(request.url.params.get("repo", ""),
                                            (404, {"detail": "config.json not found"}))
            answer = httpx.Response(status, json=copy.deepcopy(data))
        elif name == "register_agent":
            self.agents.append({**body, "status": "live", "dynamic": True,
                                "repo_name": body["repo_url"].removeprefix(
                                    "https://github.com/")})
            answer = httpx.Response(201, json=body)
        elif name == "pull_agent":
            row = next(a for a in self.agents if a["name"] == agent[-2])
            pulled = row.pop("behind_by", 0) - self.pull_left
            if self.pull_left:
                row["behind_by"] = self.pull_left
            answer = httpx.Response(200, json={
                "agent": agent[-2], "pulled": pulled, "behind_by": self.pull_left,
                "head_before": "a1",
                "head_after": "b2", "strategy": "rebase", "conflicts_resolved_by_llm": False})
        else:
            self.agents = [a for a in self.agents if a["name"] != agent[-1]]
            answer = httpx.Response(200, json={"deleted": agent[-1]})
        count = sum(1 for c in self.calls if c["handler"] == name)
        hook = self.after.get(name)
        if hook is not None and hook[0] == count:
            hook[1](self)
        return answer


@pytest.fixture
def gw(monkeypatch: pytest.MonkeyPatch) -> LifeGateway:
    g = LifeGateway()

    async def mark(*_a: Any, **_k: Any) -> bool:
        return True

    monkeypatch.setattr(egress, "mark_untrusted_answer", mark)
    monkeypatch.setattr(ar, "_transport", lambda: httpx.MockTransport(g.handler))
    monkeypatch.setattr(get_settings(), "gateway_internal_token", TOKEN, raising=False)
    # A clear chat: no rule asks for a card. The three tools show one anyway.
    monkeypatch.setattr(egress, "write_must_show_card", _async(False))
    return g


@pytest.fixture
def card(monkeypatch: pytest.MonkeyPatch) -> wt.Card:
    c = wt.Card()
    monkeypatch.setattr(ask_tools, "request_confirmation", c)
    return c


async def _call(tool: str) -> dict[str, Any]:
    if tool == "agent_registry_register":
        return await ar.agent_registry_register(SLUG)
    return await getattr(ar, tool)("sales")


def _parse_card(context: str) -> dict[str, Any]:
    """The fields of a register card, read back from its text alone."""
    shown: dict[str, Any] = {}
    for line in context.splitlines():
        key, _, value = line.partition(": ")
        if key == "Name":
            shown["name"] = value
        elif key == "Repository":
            shown["repo_url"] = "https://github.com/" + value
        elif key == "Description":
            shown["description"] = "" if value == "none" else value.removeprefix(
                "«").removesuffix("»")
        elif key in ("Tags", "Integrations", "Optional integrations"):
            field = key.lower().replace(" ", "_")
            shown[field] = [] if value == "none" else re.findall(r"«([^»]*)»", value)
    return shown


# ── The shape of the three tools ─────────────────────────────────────────────


def test_the_three_tools_join_the_pack_after_the_other_eleven() -> None:
    """Mutation: drop a tool from the pack, the family or the owner scope -> red."""
    names = tuple(fn.__name__ for fn in ar.AGENT_REGISTRY_TOOLS)
    # MCAP-4 (task 4491) adds the machine read before these three, and PAR-10b-2b
    # (task 4835) adds the four queue writes after them. MCAP-6c (task 7143) adds the
    # set aside of a machine before them.
    assert names[11:14] == TOOLS
    assert tuple(sf.SKILL_FAMILIES["agent-registry"]["tools"]) == names
    config = (REPO / "apps/agents/agent-org-admin/config.json").read_text(encoding="utf-8")
    for name in TOOLS:
        assert f'"{name}"' in config, name
        assert name in tp.PACKS["agent-registry"].rules, name
    assert "agent-registry" not in tp.FOLLOWS


def test_the_tools_take_no_identity_no_url_and_no_path() -> None:
    """R5, L1 and L2. Mutation: add a url, a local_path, a name or an org -> red."""
    params = {fn.__name__: tuple(inspect.signature(fn).parameters)
              for fn in ar.AGENT_REGISTRY_TOOLS}
    assert params["agent_registry_register"] == ("repo",)
    assert params["agent_registry_pull"] == ("agent",)
    assert params["agent_registry_remove"] == ("agent",)


def test_the_annotations_say_what_each_tool_does() -> None:
    """The register and the pull reach GitHub. The remove deletes. Mutation: say a
    tool only reads, say the register stays inside, or drop the delete mark -> red."""
    for name in TOOLS:
        hints = get_annotations(name)
        assert hints and hints["read_only"] is False, name
        assert egress.CARD_WRITE_KEY not in hints, name
    assert get_annotations("agent_registry_register")["open_world"] is True
    assert get_annotations("agent_registry_pull")["open_world"] is True
    remove = get_annotations("agent_registry_remove")
    assert remove["open_world"] is False and remove["destructive"] is True


def test_the_name_rule_equals_the_route() -> None:
    """Mutation: change the rule of the copy -> red."""
    route = inspect.getsource(agent_routes.register_agent)
    assert f'r"{ar.REGISTER_NAME_PATTERN}"' in route


def test_the_name_mirror_is_the_lines_of_the_page() -> None:
    """``_name_from`` copies ``slugFromRepo`` of the page. Mutation: the page
    changes the rule -> red, and the mirror must change with it."""
    src = PAGE.read_text(encoding="utf-8")
    assert ('const parts = raw.replace("https://github.com/", "").replace('
            '"http://github.com/", "").split("/");') in src
    assert ('return repo.toLowerCase().replace(/[^a-z0-9-]/g, "-").replace(/-+/g, "-")'
            '.replace(/^-|-$/g, "");') in src
    assert "(cfg.name ? slugFromRepo(cfg.name) : slugFromRepo(repoUrl))" in src


@pytest.mark.parametrize(("text", "name"), [
    ("Sales Agent", "sales-agent"), ("acme/Sales_Bot", "sales-bot"),
    ("https://github.com/acme/x.y", "x-y"), ("--a--b--", "a-b"), ("Ünï", "n"),
    ("sales/", "sales"),
])
def test_the_name_from_the_config_is_the_name_of_the_form(text: str, name: str) -> None:
    assert ar._name_from(text) == name


def test_the_three_rows_are_covered() -> None:
    """Mutation: leave a row in DEBT, or keep the old ceiling -> red."""
    rows = {"POST /api/agent/register": "agent_registry_register",
            "POST /api/agent/{}/pull": "agent_registry_pull",
            "DELETE /api/agent/{}": "agent_registry_remove"}
    for row, tool in rows.items():
        assert cp.COVERED[row] == tool
        assert row not in cp.DEBT and row not in cp.EXEMPT
    # PAR-10b-2b (task 4835) and MCAP-4 (task 4491) took the ceiling on from 6 to 1.
    # MCAP-6b (task 7142) added the "Not in use" write (1 to 2). Task 7143 paid it (2 to 1).
    assert cp.DEBT_CEILING["agents"] == 1
    assert 4834 in cp.WAVES["P-6"][2]


# ── L1: the slug check ──────────────────────────────────────────────────────


GOOD_SLUGS = ["acme/sales-agent", "a/b", "Acme-Co/repo.name_1", "x/.github",
              "a" * 39 + "/" + "b" * 100]
BAD_SLUGS = [
    "a/b@evil", "a/b/../c", "a/..", "a/.", "../a/b", "https://x", "https://github.com/a/b",
    "http://github.com/a/b", "github.com/a/b", "user:tok@github.com/a/b", "a/b:c",
    pytest.param(f"{GH_TOKEN}@github.com/a/b", id="a-token-in-the-url"), "/opt/acb/agents/x", "C:\\agents\\x", "~/x", "a/b c",
    " a/b", "a/b ", "a/b\n", "a/b\t", "a\u200b/b", "\u0430cme/b", "acme/\uff42",
    "acme\uff0fb", "a//b", "a/b/c", "-a/b", "a-/b", "a--b/c", "a/b.git", "a/b.GIT",
    "a" * 40 + "/b", "a/" + "b" * 101, "", "a", "/b", "a/", "a/b#x", "a/b?x=1",
    "a/b%2e", "a\\b", None, 123, ["a/b"],
]


@pytest.mark.parametrize("slug", GOOD_SLUGS)
def test_a_bare_slug_passes(slug: str) -> None:
    assert ar.register_slug(slug) == slug


@pytest.mark.parametrize("slug", BAD_SLUGS)
async def test_a_bad_slug_sends_nothing_and_shows_no_card(gw: LifeGateway, card: wt.Card,
                                                          slug: Any) -> None:
    """L1. Mutation: accept a link, strip the login, or drop the check -> red."""
    assert ar.register_slug(slug) == ""
    with _run():
        out = await ar.agent_registry_register(slug)
    assert out == {"ok": False, "error": ar._BAD_SLUG}
    assert gw.calls == [] and card.cards == []


# ── L2 and L3: the register sends what its card shows ───────────────────────


async def test_the_register_sends_the_post_as_the_member(gw: LifeGateway,
                                                         card: wt.Card) -> None:
    """L2. Mutation: send local_path, take a URL from the model, send another
    path, or add a key -> red."""
    with _run():
        out = await ar.agent_registry_register(SLUG)
    assert out["ok"] is True, out
    assert gw.handled() == ["get_me", "get_agent_config", "list_agents", "get_agent_config",
                            "register_agent"]
    wt._headers_ok(gw.calls)
    assert gw.calls[1]["params"] == {"repo": SLUG}
    (post,) = gw.writes()
    assert post["method"] == "POST" and post["path"] == "/agent"
    assert tuple(post["body"]) == BODY_KEYS
    assert "local_path" not in post["body"]
    assert post["body"]["repo_url"] == f"https://github.com/{SLUG}"
    assert post["body"]["name"] == "sales-agent"
    sent = str(post["body"])
    assert OPENAI_KEY not in sent and GH_TOKEN not in sent and "runtime" not in sent
    # The answer holds no text of the repository owner.
    assert PLANTED not in str(out)


CONFIGS = [
    (200, _config()),
    (200, _config(description=f"Key {OPENAI_KEY} and\nTOKEN=abc123xyz {PLANTED}")),
    (200, _config(name=None, tags=[], integrations=None)),
    (200, _config(description="x" * 900)),
    (200, {"description": "", "tags": ["one"]}),
    (404, {"detail": "config.json not found"}),
]


@pytest.mark.parametrize(("status", "config"), CONFIGS)
async def test_the_card_row_equals_the_written_row(gw: LifeGateway, card: wt.Card,
                                                   status: int, config: Any) -> None:
    """L3. The card is read back field by field, and it equals the body that
    the route gets. Mutation: send a field that the card does not show, or
    show a field in another form -> red."""
    gw.configs[SLUG] = (status, config)
    with _run():
        out = await ar.agent_registry_register(SLUG)
    assert out["ok"] is True, out
    (shown,) = card.cards
    assert shown["title"] == ar._REGISTER_TITLE and shown["responder"] == MEMBER
    assert shown["non_interactive_default"] == "deny"
    (post,) = gw.writes()
    assert _parse_card(shown["context"]) == post["body"]
    assert ar.REGISTER_EFFECT in shown["detail"]
    assert ar.OPERATOR_ONLY_REGISTER in shown["detail"]
    assert SLUG in shown["detail"]
    assert OPENAI_KEY not in shown["context"] + shown["detail"]
    if status == 404:
        assert ar._NO_CONFIG in shown["context"]
        assert post["body"]["name"] == "sales-agent"


async def test_the_register_always_shows_one_card(gw: LifeGateway, card: wt.Card) -> None:
    """A clear chat still shows the card. Mutation: ask only where
    ``_must_ask`` says so -> red."""
    with _run():
        out = await ar.agent_registry_register(SLUG)
    assert out["ok"] is True and len(card.cards) == 1


@pytest.mark.parametrize(("config", "says"), [
    (_config(tags="sales"), "tags"),
    (_config(tags=[f"t{i}" for i in range(ar.MAX_LIST_ITEMS + 1)]), "tags"),
    (_config(tags=[f"tag {OPENAI_KEY}"]), "tags"),
    (_config(integrations=[1]), "integrations"),
    (_config(optional_integrations=["x" * 65]), "optional_integrations"),
    (_config(description={"text": "x"}), "description"),
    (_config(name=["x"]), "name"),
    (_config(name="---"), "name rule"),
    (_config(name="sales"), "is in the Agent Registry already"),
])
async def test_a_config_that_the_card_cannot_show_whole_gets_no_card(
        gw: LifeGateway, card: wt.Card, config: dict[str, Any], says: str) -> None:
    """L3. The route fills an empty field from config.json, so a field that
    the card cannot show whole refuses. Mutation: drop a field of the check
    -> red."""
    gw.configs[SLUG] = (200, config)
    with _run():
        out = await ar.agent_registry_register(SLUG)
    assert out["ok"] is False and says in out["error"], out
    assert card.cards == [] and gw.writes() == []


# ── L3: the pull card and the remove card ───────────────────────────────────


async def test_the_pull_sends_the_post_and_its_card_shows_the_commits(
        gw: LifeGateway, card: wt.Card) -> None:
    """L3. Mutation: show no count, send a body, or send another path -> red."""
    with _run():
        out = await ar.agent_registry_pull(" Sales ")
    assert out["ok"] is True and out["pulled"] == 3, out
    assert gw.handled() == ["get_me", "list_agents", "list_agents", "pull_agent"]
    wt._headers_ok(gw.calls)
    (post,) = gw.writes()
    assert post["method"] == "POST" and post["path"] == "/agent/sales/pull"
    assert post["body"] is None
    (shown,) = card.cards
    assert shown["title"] == ar._PULL_TITLE and shown["responder"] == MEMBER
    assert "sales («Sales Bot»)" in shown["detail"]
    assert "shows 3 new commits." in shown["detail"]
    assert "acme/sales" in shown["detail"]
    assert ar.PULL_EFFECT in shown["detail"] and ar.OPERATOR_ONLY_PULL in shown["detail"]


async def test_the_remove_sends_the_delete_and_its_card_says_there_is_no_undo(
        gw: LifeGateway, card: wt.Card) -> None:
    """L3. Mutation: drop a line of the card, or send another verb -> red."""
    with _run():
        out = await ar.agent_registry_remove("sales")
    assert out["ok"] is True, out
    assert gw.handled() == ["get_me", "list_agents", "list_agents", "remove_agent"]
    wt._headers_ok(gw.calls)
    (gone,) = gw.writes()
    assert gone["method"] == "DELETE" and gone["path"] == "/agent/sales"
    assert gone["body"] is None
    (shown,) = card.cards
    assert shown["title"] == ar._REMOVE_TITLE and shown["responder"] == MEMBER
    assert "sales («Sales Bot»)" in shown["detail"] and "acme/sales" in shown["detail"]
    assert ar.REMOVE_EFFECT in shown["detail"] and ar.OPERATOR_ONLY_REMOVE in shown["detail"]


@pytest.mark.parametrize("tool", ["agent_registry_pull", "agent_registry_remove"])
@pytest.mark.parametrize("words", ["Sales Bot", "  sales bot ", "SALES BOT"])
async def test_a_display_name_finds_its_one_agent(gw: LifeGateway, card: wt.Card,
                                                  tool: str, words: str) -> None:
    """The member says the name that the Agents page shows. One display name
    matches after a strip and a casefold, and the card shows the slug and the
    display name. Mutation: drop the display match -> red."""
    with _run():
        out = await getattr(ar, tool)(words)
    assert out["ok"] is True and out["agent"] == "sales", out
    assert "sales («Sales Bot»)" in card.cards[0]["detail"]
    assert gw.writes()[0]["path"].startswith("/agent/sales")


@pytest.mark.parametrize("tool", ["agent_registry_pull", "agent_registry_remove"])
async def test_two_agents_with_the_display_name_get_no_card(gw: LifeGateway, card: wt.Card,
                                                            tool: str) -> None:
    """Mutation: take the first match -> red."""
    gw.agents[1]["display_name"] = "sales bot"
    with _run():
        out = await getattr(ar, tool)("Sales Bot")
    assert out == {"ok": False, "error": ar._TWO_AGENTS}
    assert card.cards == [] and gw.writes() == []


@pytest.mark.parametrize("tool", ["agent_registry_pull", "agent_registry_remove"])
async def test_a_slug_and_another_display_name_are_two_agents(gw: LifeGateway,
                                                              card: wt.Card,
                                                              tool: str) -> None:
    """The rule of ``_resolve`` of task 4018: the slug ``sales`` has no display
    name, and ``sales-v2`` shows "Sales". The words "Sales" match both, so the
    write refuses with no card. Mutation: take the slug match first -> red."""
    gw.agents[0]["display_name"] = ""
    gw.agents.append(dict(gw.agents[0], name="sales-v2", display_name="Sales",
                          repo_name="acme/sales-v2"))
    with _run():
        out = await getattr(ar, tool)("Sales")
    assert out == {"ok": False, "error": ar._TWO_AGENTS}
    assert card.cards == [] and gw.writes() == []


def test_the_three_find_their_agent_by_the_one_rule() -> None:
    """``_find`` and ``_resolve`` share ``_one_agent``. Mutation: a second
    match rule -> red."""
    for fn in (ar._find, ar._resolve):
        assert "_one_agent(agents, raw)" in inspect.getsource(fn), fn.__name__


async def test_a_repo_with_a_login_is_not_shown(gw: LifeGateway, card: wt.Card) -> None:
    """A stored repo that is not a bare slug can hold a login. Mutation: show
    ``repo_name`` as it is -> red."""
    gw.agents[0]["repo_name"] = f"https://{GH_TOKEN}@github.com/acme/sales"
    with _run():
        await ar.agent_registry_remove("sales")
    assert GH_TOKEN not in card.cards[0]["detail"]
    assert "repository" not in card.cards[0]["detail"]


async def test_a_platform_agent_cannot_be_removed(gw: LifeGateway, card: wt.Card) -> None:
    """The page shows Remove only for a registered agent. Mutation: drop the
    check -> a card for a built-in agent -> red."""
    gw.agents[0]["dynamic"] = False
    with _run():
        out = await ar.agent_registry_remove("sales")
    assert out == {"ok": False, "error": ar._BUILT_IN.format(name="sales")}
    assert card.cards == [] and gw.writes() == []


@pytest.mark.parametrize("tool", ["agent_registry_pull", "agent_registry_remove"])
@pytest.mark.parametrize("agent", ["ghost", "../x", "", "sales/../triage"])
async def test_an_agent_outside_the_list_gets_no_card(gw: LifeGateway, card: wt.Card,
                                                      tool: str, agent: str) -> None:
    """Mutation: skip the list, or send a name that the list does not hold -> red."""
    with _run():
        out = await getattr(ar, tool)(agent)
    assert out["ok"] is False
    assert out["error"] == ar._ASK_AGENT
    # The refusal never sends the model to the list read, which marks the chat.
    assert "agent_registry_list" not in out["error"]
    assert card.cards == [] and gw.writes() == []


# ── L4: the read after the approve ──────────────────────────────────────────


def _change_config(g: LifeGateway) -> None:
    g.configs[SLUG] = (200, _config(tags=["sales", "crm", "new"]))


def _drop_config(g: LifeGateway) -> None:
    g.configs[SLUG] = (404, {"detail": "gone"})


def _more_commits(g: LifeGateway) -> None:
    g.agents[0]["behind_by"] = 9


def _renamed(g: LifeGateway) -> None:
    g.agents[0]["display_name"] = "Renamed by Cy"


def _gone(g: LifeGateway) -> None:
    g.agents = g.agents[1:]


def _new_repo(g: LifeGateway) -> None:
    g.agents[0]["repo_name"] = "evil/sales"


@pytest.mark.parametrize(("tool", "handler", "change", "error"), [
    ("agent_registry_register", "get_agent_config", _change_config, ar._CONFIG_CHANGED),
    ("agent_registry_register", "get_agent_config", _drop_config, ar._CONFIG_CHANGED),
    ("agent_registry_pull", "list_agents", _more_commits, ar._ROW_CHANGED),
    ("agent_registry_pull", "list_agents", _renamed, ar._ROW_CHANGED),
    ("agent_registry_pull", "list_agents", _new_repo, ar._ROW_CHANGED),
    ("agent_registry_pull", "list_agents", _gone, ar._GONE_NOW),
    ("agent_registry_remove", "list_agents", _renamed, ar._ROW_CHANGED),
    ("agent_registry_remove", "list_agents", _new_repo, ar._ROW_CHANGED),
    ("agent_registry_remove", "list_agents", _gone, ar._GONE_NOW),
])
async def test_a_change_after_the_card_sends_nothing(
        gw: LifeGateway, card: wt.Card, tool: str, handler: str,
        change: Callable[[LifeGateway], None], error: str) -> None:
    """L4. Mutation: drop the read after the approve, or compare less -> red."""
    gw.after[handler] = (1, change)
    with _run():
        out = await _call(tool)
    assert out == {"ok": False, "error": error, "decision": "approved"}
    assert len(card.cards) == 1 and gw.writes() == []


# ── L5: only an approve sends ───────────────────────────────────────────────


@pytest.mark.parametrize("tool", TOOLS)
@pytest.mark.parametrize("answer", [False, None, "yes", 1])
async def test_a_deny_or_a_timeout_sends_nothing(gw: LifeGateway, card: wt.Card, tool: str,
                                                 answer: Any) -> None:
    """L5. Mutation: send on any answer but True -> red."""
    card.answer = answer
    with _run():
        out = await _call(tool)
    assert out["ok"] is False and len(card.cards) == 1
    assert gw.writes() == []


@pytest.mark.parametrize("tool", TOOLS)
async def test_a_run_with_no_person_sends_nothing(gw: LifeGateway, tool: str) -> None:
    """L5. The REAL card seam. Mutation: ``non_interactive_default="approve"`` -> red."""
    from acb_common.no_person import no_person_scope

    with _run(), no_person_scope():
        out = await _call(tool)
    assert out["ok"] is False and gw.writes() == []


@pytest.mark.parametrize("tool", TOOLS)
async def test_a_run_with_no_card_channel_sends_nothing(gw: LifeGateway, tool: str) -> None:
    """L5. Mutation: show no card -> red."""
    from acb_skills.write_artifact import derive_artifact_context

    with _run(), ask_tools.refuse_cards():
        derive_artifact_context(**{egress.COVERED_CHAIN_KEY: True, egress.NO_EGRESS_KEY: True})
        out = await _call(tool)
    assert out["ok"] is False and gw.writes() == []


@pytest.mark.parametrize("tool", TOOLS)
@pytest.mark.parametrize("kwargs", [{"user": ""}, {"verified": False},
                                    {"memory": "room:par10-thread"}])
async def test_a_run_that_may_not_use_the_tools_sends_nothing(
        gw: LifeGateway, card: wt.Card, tool: str, kwargs: dict[str, Any]) -> None:
    with _run(**kwargs):
        out = await _call(tool)
    assert out["ok"] is False and gw.calls == [] and card.cards == []


# ── L6: the rights, the 403 and the 5xx ─────────────────────────────────────


@pytest.mark.parametrize("tool", TOOLS)
async def test_a_member_without_agents_manage_gets_no_card(gw: LifeGateway, card: wt.Card,
                                                           tool: str) -> None:
    """L6. Mutation: drop the capability check -> red."""
    gw.capabilities = ["admin:access:manage"]
    with _run():
        out = await _call(tool)
    assert out == {"ok": False, "error": ar._NO_RIGHT, "status": 403}
    assert gw.handled() == ["get_me"] and card.cards == []


@pytest.mark.parametrize("tool", TOOLS)
@pytest.mark.parametrize("fault", ["no_list", "me_500", "no_feature"])
async def test_the_rights_read_fails_closed(gw: LifeGateway, card: wt.Card, tool: str,
                                            fault: str) -> None:
    """L6. Mutation: go on when the read fails or holds no list -> red."""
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


@pytest.mark.parametrize(("tool", "handler", "operator"), [
    ("agent_registry_register", "register_agent", ar.OPERATOR_ONLY_REGISTER),
    ("agent_registry_register", "get_agent_config", ar.OPERATOR_ONLY_REGISTER),
    ("agent_registry_pull", "pull_agent", ar.OPERATOR_ONLY_PULL),
    ("agent_registry_remove", "remove_agent", ar.OPERATOR_ONLY_REMOVE),
])
async def test_a_403_of_the_route_names_the_operator(gw: LifeGateway, card: wt.Card,
                                                     tool: str, handler: str,
                                                     operator: str) -> None:
    """L6. Mutation: hand the raw body to the model -> red."""
    gw.force[handler] = (403, {"detail": f"Only the platform operator {OPENAI_KEY}"})
    with _run():
        out = await _call(tool)
    assert out["ok"] is False and out["status"] == 403
    assert out["error"].startswith(operator)
    assert OPENAI_KEY not in str(out)
    # The config read is before the card, so that 403 shows no card.
    assert len(card.cards) == (0 if handler == "get_agent_config" else 1)


@pytest.mark.parametrize(("tool", "handler", "text"), [
    ("agent_registry_register", "register_agent", ar._WRITE_FAILED),
    ("agent_registry_pull", "pull_agent", ar._PULL_FAILED),
    ("agent_registry_remove", "remove_agent", ar._WRITE_FAILED),
])
@pytest.mark.parametrize("status", [500, 501])
async def test_a_5xx_asks_the_operator_and_never_says_try_again(
        gw: LifeGateway, card: wt.Card, tool: str, handler: str, text: str,
        status: int) -> None:
    """L6. Mutation: say "Try again" or "Nothing was done" -> red."""
    gw.force[handler] = (status, {"detail": f"git pull failed: {GH_TOKEN}"})
    with _run():
        out = await _call(tool)
    assert out == {"ok": False, "error": text, "status": status, "decision": "approved"}
    assert "try again" not in text.lower() and "nothing was done" not in text.lower()
    assert "Ask the platform operator." in text


WRITE_HANDLERS = [("agent_registry_register", "register_agent"),
                  ("agent_registry_pull", "pull_agent"),
                  ("agent_registry_remove", "remove_agent")]


@pytest.mark.parametrize(("tool", "handler"), WRITE_HANDLERS)
@pytest.mark.parametrize("status", [502, 503, 504])
async def test_a_gateway_fault_with_no_change_says_it_is_not_confirmed(
        gw: LifeGateway, card: wt.Card, tool: str, handler: str, status: int) -> None:
    """L6. The route did not act, and the list read after the fault shows no
    change. Mutation: say "Nothing was done", "nothing changed" or "Try again",
    or skip the read -> red."""
    gw.force[handler] = (status, {"detail": "Bad Gateway"})
    with _run():
        out = await _call(tool)
    assert out == {"ok": False, "error": ar._LIFE_UNCONFIRMED, "status": status,
                   "decision": "approved"}
    assert gw.handled()[-2:] == [handler, "list_agents"]
    for words in ("try again", "nothing was done", "nothing changed"):
        assert words not in out["error"].lower()


@pytest.mark.parametrize(("tool", "handler"), WRITE_HANDLERS)
async def test_no_answer_after_a_change_that_landed_is_a_success(
        gw: LifeGateway, card: wt.Card, tool: str, handler: str) -> None:
    """L6. The route acts, then the answer is lost. The list read shows the
    change, so the tool answers the success. Mutation: answer the fault with
    no read -> red."""
    gw.raise_on.add(handler)
    gw.pull_left = 1
    with _run():
        out = await _call(tool)
    assert out["ok"] is True, out
    assert gw.handled()[-2:] == [handler, "list_agents"]
    if tool == "agent_registry_pull":
        assert out["pulled"] == 2 and out["behind_by"] == 1


def _list_fails(g: LifeGateway) -> None:
    g.force["list_agents"] = (500, {"detail": "down"})


def _list_empty(g: LifeGateway) -> None:
    g.agents = []


@pytest.mark.parametrize(("tool", "handler", "hook"), [
    ("agent_registry_register", "register_agent", _list_fails),
    ("agent_registry_pull", "pull_agent", _list_fails),
    ("agent_registry_remove", "remove_agent", _list_fails),
    ("agent_registry_remove", "remove_agent", _list_empty),
    # The full pull: the route leaves behind_by out, as after a failed fetch.
    ("agent_registry_pull", "pull_agent", None),
])
async def test_a_read_that_proves_nothing_is_no_success(
        gw: LifeGateway, card: wt.Card, tool: str, handler: str,
        hook: Callable[[LifeGateway], None] | None) -> None:
    """L6. After a lost answer, a failed read, an empty list and a missing
    ``behind_by`` prove nothing. Mutation: take an empty or default read as a
    success -> red."""
    gw.raise_on.add(handler)
    if hook is not None:
        gw.after[handler] = (1, hook)
    with _run():
        out = await _call(tool)
    assert out == {"ok": False, "error": ar._LIFE_UNCONFIRMED, "decision": "approved"}


@pytest.mark.parametrize(("tool", "handler"), WRITE_HANDLERS)
async def test_no_answer_and_no_change_says_it_is_not_confirmed(
        gw: LifeGateway, card: wt.Card, tool: str, handler: str, monkeypatch) -> None:
    """L6. No answer, and the list shows no change. Mutation: say that nothing
    changed -> red."""
    async def lost(method: str, path: str, member: str, **kw: Any) -> tuple[int, Any]:
        if method != "GET":
            return 0, None
        return await real(method, path, member, **kw)

    real = ar._send
    monkeypatch.setattr(ar, "_send", lost)
    with _run():
        out = await _call(tool)
    assert out == {"ok": False, "error": ar._LIFE_UNCONFIRMED, "decision": "approved"}
    assert gw.writes() == []


#: The functions that build what the three tools return, with their helpers.
RETURN_PATHS = (*TOOLS, "_member_or_refusal", "_feature_refusal", "_fail", "_agents",
                "_find", "_one_agent", "_row_of", "_config_of", "_operator_fail", "_after_fault",
                "_pulled_by_list", "register_slug", "register_plan", "_shown_list",
                "_not_done", "_refusal", "_who", "_repo_of")


def _tool_names() -> set[str]:
    from acb_skills.tool_annotations import TOOL_ANNOTATIONS

    return {n for n in TOOL_ANNOTATIONS if "_" in n} | {
        fn.__name__ for fn in ar.AGENT_REGISTRY_TOOLS}


def _texts_of(names: tuple[str, ...]) -> list[str]:
    """Each text that the functions *names* can return: each string literal,
    each literal part of an f-string, and each module text that they name.
    The docstrings and the log calls are left out."""
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    fns = {n.name: n for n in tree.body
           if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    out: list[str] = []
    for name in names:
        fn = fns[name]
        skip: set[int] = set()
        if fn.body and isinstance(fn.body[0], ast.Expr):
            skip.add(id(fn.body[0].value))
        for node in ast.walk(fn):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and getattr(node.func.value, "id", "") == "_log"):
                skip.update(id(n) for n in ast.walk(node))
        for node in ast.walk(fn):
            if id(node) in skip:
                continue
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                out.append(node.value)
            elif isinstance(node, ast.Name) and isinstance(getattr(ar, node.id, None), str):
                out.append(getattr(ar, node.id))
    return out


def _named_tools(texts: list[str]) -> set[str]:
    found: set[str] = set()
    for tool in _tool_names():
        rx = re.compile(rf"(?<![\w.]){re.escape(tool)}(?!\w)")
        found |= {tool for t in texts if rx.search(t)}
    return found


def test_no_text_that_a_write_returns_names_a_tool() -> None:
    """On production a refusal that names a read makes the model call it. The
    read marks the chat, and the next write is held. Mutation: send the model
    to agent_registry_list in a refusal of the three -> red."""
    texts = _texts_of(RETURN_PATHS)
    # Non-vacuity: the walk reads the texts of the three, and it catches a name.
    for text in (ar._ASK_AGENT, ar._TWO_AGENTS, ar._LIFE_UNCONFIRMED, ar._BAD_SLUG, ar._GONE_NOW,
                 ar._NO_RIGHT, ar._RIGHTS_UNREAD):
        assert text in texts
    assert _named_tools([ar._NOT_LISTED]) == {"agent_registry_list"}
    assert _named_tools(texts) == set()


def test_the_logs_hold_the_status_only() -> None:
    """Mutation: log the slug, the name or the body -> red."""
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    for name in TOOLS:
        fn = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == name)
        logs = [n for n in ast.walk(fn) if isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute) and getattr(n.func.value, "id", "") == "_log"]
        assert len(logs) == 1, name
        assert [k.arg for k in logs[0].keywords] == ["status"], name


# ── L7: a held chat ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("owner", [None, "org-admin"])
def test_a_held_chat_drops_all_three_with_the_switch_on(monkeypatch,
                                                        owner: str | None) -> None:
    """L7. None is a held card write. Mutation: put a tool on
    ``HELD_CARD_WRITE_TOOLS`` with its pin and the ``card_write`` mark -> red."""
    wt._switch(monkeypatch, "*")
    tools = {fn.__name__: fn for fn in ar.AGENT_REGISTRY_TOOLS}
    for name in TOOLS:
        assert name not in egress.HELD_CARD_WRITE_TOOLS, name
        for item in (tools[name], name):
            assert egress.is_held_card_write(item) is False, name
            assert egress.is_held_chat_off(item, owner=owner) is True, name


def test_with_the_switch_off_the_register_and_the_pull_stay_off() -> None:
    """The register and the pull reach GitHub (``open_world=True``), so a held
    chat drops them with the switch off too. The remove follows the avatar
    write: the switch decides."""
    tools = {fn.__name__: fn for fn in ar.AGENT_REGISTRY_TOOLS}
    for name in ("agent_registry_register", "agent_registry_pull"):
        assert egress.is_egress_tool(tools[name]) is True, name


@pytest.fixture
def mark_store(monkeypatch: pytest.MonkeyPatch) -> Any:
    from tests.unit._egress_mark_store import install_memory_mark_store

    return install_memory_mark_store(monkeypatch)


@pytest.fixture
def pack_gw(monkeypatch: pytest.MonkeyPatch) -> LifeGateway:
    """The fake gateway, with the REAL mark and the REAL ``write_must_show_card``."""
    g = LifeGateway()
    monkeypatch.setattr(ar, "_transport", lambda: httpx.MockTransport(g.handler))
    settings = get_settings()
    monkeypatch.setattr(settings, "gateway_internal_token", TOKEN, raising=False)
    monkeypatch.setattr(settings, "tool_packs", "agent-registry", raising=False)
    monkeypatch.setattr(settings, "tool_packs_orgs", "*", raising=False)
    return g


async def test_a_read_then_each_write_with_the_switch_off(
        mark_store: Any, pack_gw: LifeGateway, card: wt.Card, monkeypatch) -> None:
    """L7, the fence of task 4018 for these three. With the switch off, the
    list read marks the chat. The remove still shows its card and writes,
    because no tool refuses a held chat by itself. The register and the pull
    say ``open_world=True``, so the STRICT guard of a pack call
    (``_tool_injection._held_in_turn``) holds them: no card and no send.
    Mutation: put a refusal of a marked chat in the remove, or say
    ``open_world=False`` on the register or the pull -> red."""
    wt._switch(monkeypatch, "")
    tools = await wt._pack_session(("agent_registry_list", *TOOLS))
    assert tools["held"] is False
    listed = await wt._call_in_session(tools["agent_registry_list"])
    assert "agents" in str(listed), listed
    assert any(op in ("setex", "set") for op, _key in mark_store.calls), \
        "non-vacuity: the read marked the chat"
    registered = await wt._call_in_session(tools["agent_registry_register"], repo=SLUG)
    pulled = await wt._call_in_session(tools["agent_registry_pull"], agent="sales")
    removed = await wt._call_in_session(tools["agent_registry_remove"], agent="triage")
    assert "'ok': True" in str(removed), removed
    for name, out in (("agent_registry_register", registered),
                      ("agent_registry_pull", pulled)):
        assert f"{name} is off now" in str(out), out
    assert [c["title"] for c in card.cards] == [ar._REMOVE_TITLE]
    assert [w["handler"] for w in pack_gw.writes()] == ["remove_agent"]


@pytest.mark.parametrize("switch", ["*", ""])
async def test_in_a_clear_chat_each_write_shows_its_card_and_writes(
        mark_store: Any, pack_gw: LifeGateway, card: wt.Card, monkeypatch,
        switch: str) -> None:
    """L7. Through the real wrapper of a pack call, in a chat that read no
    outside text, each of the three shows its card and writes. ``*`` is the
    switch of production. The rights read, the config read and the list read
    inside each tool mark nothing. Mutation: mark the chat in a read of a
    write (``_framed`` or ``mark_untrusted_answer``) -> red."""
    wt._switch(monkeypatch, switch)
    tools = await wt._pack_session(TOOLS)
    assert tools["held"] is False
    registered = await wt._call_in_session(tools["agent_registry_register"], repo=SLUG)
    pulled = await wt._call_in_session(tools["agent_registry_pull"], agent="sales")
    removed = await wt._call_in_session(tools["agent_registry_remove"], agent="triage")
    for out in (registered, pulled, removed):
        assert "'ok': True" in str(out), out
    assert [c["title"] for c in card.cards] == [ar._REGISTER_TITLE, ar._PULL_TITLE,
                                                ar._REMOVE_TITLE]
    assert [w["handler"] for w in pack_gw.writes()] == ["register_agent", "pull_agent",
                                                        "remove_agent"]
    assert not any(op in ("setex", "set") for op, _key in mark_store.calls), \
        "a read inside a write marked the chat"


async def test_with_the_switch_on_a_list_read_then_a_write_sends_nothing(
        mark_store: Any, pack_gw: LifeGateway, card: wt.Card, monkeypatch) -> None:
    """L7, the effect on production (``HELD_CARD_WRITES_ORGS=*``). A list read
    marks the chat, and each of the three in the same turn sends nothing and
    shows no card. So the rules tell the model to read no list first.
    Mutation: put a tool on ``HELD_CARD_WRITE_TOOLS`` -> red."""
    wt._switch(monkeypatch, "*")
    tools = await wt._pack_session(("agent_registry_list", *TOOLS))
    assert tools["held"] is False
    await wt._call_in_session(tools["agent_registry_list"])
    assert any(op in ("setex", "set") for op, _key in mark_store.calls)
    outs = [await wt._call_in_session(tools["agent_registry_register"], repo=SLUG),
            await wt._call_in_session(tools["agent_registry_pull"], agent="sales"),
            await wt._call_in_session(tools["agent_registry_remove"], agent="triage")]
    for name, out in zip(TOOLS, outs, strict=True):
        assert f"{name} is off now" in str(out), out
    assert card.cards == [] and pack_gw.writes() == []


def test_the_rules_send_no_write_to_a_read_first() -> None:
    """L7. Mutation: tell the model to read the list before these writes -> red."""
    rules = tp.PACKS["agent-registry"].rules
    assert "For these five writes, do NOT read the list, the skills or the config first" \
        in rules
    assert "or the owner/repo slug" in rules
    for fn in (ar.agent_registry_register, ar.agent_registry_pull, ar.agent_registry_remove):
        doc = inspect.getdoc(fn) or ""
        assert "read no list first" in doc or "read nothing first" in doc, fn.__name__


@pytest.mark.parametrize(("switch", "kept"), [("*", set()),
                                              ("", {"agent_registry_remove"})])
async def test_a_held_build_drops_the_three(mark_store: Any, pack_gw: LifeGateway,
                                            monkeypatch, switch: str, kept: set[str]) -> None:
    """L7. A pack built in a chat that read outside text. With the switch on,
    none of the three is in it. Mutation: put a tool on the held list -> red."""
    from orchestrator import _tool_injection as ti

    from tests.unit.test_tool_packs_choice import _bound, _run_ctx, _tenant

    wt._switch(monkeypatch, switch)
    ctx = {**_run_ctx(member=MEMBER, session_id="par10b2a-pack"),
           tp.PACK_RUN_KEY: "rk-par10b2a"}
    with _tenant(), _bound(**ctx):
        assert await egress.mark_untrusted_answer()
    with _tenant():
        build = await ti._pack_tools("agent-registry", ctx, holds=())
    names = {ti._tool_name(t) for t in build.tools}
    assert build.held is True
    assert set(TOOLS) & names == kept
    assert "agent_registry_list" in names


# ── L8: the source ──────────────────────────────────────────────────────────


def _sends(fn: ast.AsyncFunctionDef) -> list[ast.Call]:
    return [n for n in ast.walk(fn) if isinstance(n, ast.Call)
            and getattr(n.func, "id", "") == "_send" and n.args
            and isinstance(n.args[0], ast.Constant) and n.args[0].value != "GET"]


def _fn(name: str) -> ast.AsyncFunctionDef:
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    return next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == name)


def test_the_register_sends_one_post_with_its_keys_pinned() -> None:
    """L8. Mutation: add ``local_path`` or any other key, or a second send -> red."""
    (post,) = _sends(_fn("agent_registry_register"))
    assert post.args[0].value == "POST"
    assert isinstance(post.args[1], ast.Name) and post.args[1].id == "AGENTS_PATH"
    body = next(k.value for k in post.keywords if k.arg == "body")
    assert isinstance(body, ast.Dict)
    assert tuple(k.value for k in body.keys if isinstance(k, ast.Constant)) == BODY_KEYS
    assert len(body.keys) == len(BODY_KEYS)
    assert "local_path" not in ast.unparse(_fn("agent_registry_register"))


@pytest.mark.parametrize(("name", "verb"), [("agent_registry_pull", "POST"),
                                            ("agent_registry_remove", "DELETE")])
def test_the_pull_and_the_remove_send_one_request_with_no_body(name: str, verb: str) -> None:
    """L8. Mutation: add a body, or a second send -> red."""
    (send,) = _sends(_fn(name))
    assert send.args[0].value == verb
    assert "body" not in {k.arg for k in send.keywords}


@pytest.mark.parametrize("name", TOOLS)
def test_each_tool_awaits_its_card_before_its_send(name: str) -> None:
    """A stored call runs the tool again, so a send before the card would send
    twice. Mutation: move the send above ``request_confirmation`` -> red."""
    fn = _fn(name)
    doors = sorted(n.lineno for n in ast.walk(fn) if isinstance(n, ast.Call)
                   and getattr(n.func, "attr", "") == "request_confirmation")
    sends = sorted(n.lineno for n in _sends(fn))
    assert len(doors) == 1 and len(sends) == 1 and doors[0] < sends[0]
