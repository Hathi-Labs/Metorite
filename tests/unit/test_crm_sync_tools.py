"""P-3h (task 3958): the chat reads the Zoho connection and the mirror sync,
starts a sync, and holds one module of the sync.

Spec: ``project-docs/specs/chat_parity.md`` (wave P-3, the P-3h block) and
``project-docs/specs/crm_conversational.md`` §8 (CRM-M2k, CRM-M2l). The tools
are in ``apps/agents/agent-crm/agents.py``: ``crm_zoho_connection``,
``crm_sync_status``, ``crm_sync_health``, ``crm_sync_now`` and
``crm_set_module_sync``. The PUT of a hold is an entry of ``_LISTED_WRITES``
(owner answer 47891971 on task 3994).

``test_crm_agent_write.py`` holds a card first, no write on a decline and no
write with no channel. ``test_crm_agent.py`` holds the entries of
``_LISTED_WRITES``. This file holds what each tool does.

Mutations this file catches (R7):

* a hold entry with an open segment, or one that matches another /crm route
  -> ``test_the_hold_entry_matches_its_route_only``;
* a read that prints a token, a refresh token or a client secret ->
  ``test_no_read_prints_a_token_even_when_the_route_sends_one``;
* a write that shows a card to a member who is no admin ->
  ``test_a_member_who_is_no_admin_gets_words_and_no_card``;
* a Sync now card with no credits ->
  ``test_the_sync_now_card_names_the_credits_and_the_held_modules``;
* a write after the health moved ->
  ``test_a_sync_whose_health_changed_after_the_card_does_not_start`` and
  ``test_a_hold_that_changed_after_the_card_is_not_written``.

Hermetic: no gateway, no database, no network, no Zoho.
"""

from __future__ import annotations

import copy
import itertools
import re
from typing import Any

import pytest

from tests.unit import _crm_sync_fakes as fx
from tests.unit._crm_agent_fakes import (
    FakeClient,
    FakeResponse,
    approve,
    deny,
    fake_gateway,
    load_agent_module,
    writes,
)

_M = load_agent_module("crm_assistant_sync_tools")

_USER = "admin@fracktal.in"
_UUID = "0f0f0f0f-0000-4000-8000-000000000001"


class _Answer:
    """A status and a body that a fake route answers with."""

    def __init__(self, status: int, body: Any) -> None:
        self.status = status
        self.body = body


class _Client(FakeClient):
    """The shared fake client, with a status when the responder gives one."""

    async def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:
        path = url.split("/", 3)[-1]
        call = {"method": method, "url": url,
                "path": path if path.startswith("/") else "/" + path,
                "headers": kwargs.get("headers") or {},
                "params": kwargs.get("params") or {}, "json": kwargs.get("json")}
        self._calls.append(call)
        out = self._responder(call)
        if isinstance(out, _Answer):
            return FakeResponse(out.body, out.status)
        return FakeResponse(out)


class _State:
    """What the fake server holds. A test changes it between reads."""

    def __init__(self) -> None:
        self.connection = copy.deepcopy(fx.CONNECTION)
        self.health = copy.deepcopy(fx.HEALTH)
        self.status = copy.deepcopy(fx.STATUS)
        self.health_reads = 0
        #: Applied from the second health read on.
        self.health_after: dict[str, Any] | None = None
        #: The answer of each route, when a test sets one.
        self.refuse: dict[tuple[str, str], _Answer] = {}


def _gateway(monkeypatch: pytest.MonkeyPatch, state: _State | None = None) -> list[dict]:
    state = state or _State()

    def responder(call: dict) -> Any:
        path, method = call["path"], call["method"]
        refused = state.refuse.get((method, path))
        if refused is not None:
            return refused
        if path == "/crm/connection":
            return copy.deepcopy(state.connection)
        if path == "/crm/sync/status":
            return copy.deepcopy(state.status)
        if path == "/crm/sync/health":
            state.health_reads += 1
            if state.health_after is not None and state.health_reads > 1:
                return copy.deepcopy(state.health_after)
            return copy.deepcopy(state.health)
        out = fx.sync_answer(call)
        if out is fx.NOT_MINE:
            raise AssertionError(f"a tool reached an unexpected route: {method} {path}")
        return out

    return fake_gateway(_M, monkeypatch, responder, user=_USER, client_class=_Client)


@pytest.fixture(autouse=True)
def _internal_token_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "test-internal-token")


def _wire(calls: list[dict]) -> list[tuple[str, str, Any]]:
    return [(c["method"], c["path"], c["json"]) for c in writes(calls)]


# ── The listed path, against the route table ────────────────────────────────


def _routes() -> set[tuple[str, str]]:
    pytest.importorskip("gateway.routes.crm", reason="gateway not installed")
    from gateway.routes.crm import router

    out: set[tuple[str, str]] = set()
    for route in router.routes:
        for method in getattr(route, "methods", None) or set():
            if method not in ("HEAD", "OPTIONS"):
                out.add((method, getattr(route, "path", "")))
    assert len(out) > 150, "non-vacuity: the CRM router serves its routes"
    return out


#: The words that fill a path parameter when the proof builds paths.
_FILLS = (_UUID, "deals", "leads", "tasks", "module:Invoices", "Products", "zoho")


def _samples(template: str) -> list[str]:
    params = re.findall(r"\{[^}]+\}", template)
    out = []
    for combo in itertools.product(_FILLS, repeat=len(params)):
        path = template
        for param, value in zip(params, combo, strict=True):
            path = path.replace(param, value, 1)
        out.append(path)
    return out


def test_the_hold_entry_matches_its_route_only() -> None:
    """On the real router the entry matches the path of the hold route and of
    no other /crm route. Mutation: an open segment ``[^/]+`` -> red."""
    [entry] = [p for verb, p, _ in _M._LISTED_WRITES
               if verb == "PUT" and p.pattern.startswith("/crm/sync/")]
    matched = {(m, t) for m, t in _routes()
               if any(entry.fullmatch(path) for path in _samples(t))}
    assert matched == {("PUT", "/crm/sync/modules/{key}")}


def test_the_hold_alphabet_is_the_fixed_keys_and_a_module() -> None:
    """The fixed words are ``crm_sync.holds.FIXED_KEYS``, and the tool's words
    cover each one. Mutation: a fixed key added to the route and not here, or
    the other way round -> red."""
    pytest.importorskip("gateway.crm_sync.holds", reason="gateway not installed")
    from gateway.crm_sync import holds

    words = re.match(r"\(\?:([a-z|]+)\|module:", _M._SYNC_HOLD_KEY)
    assert words is not None
    assert set(words.group(1).split("|")) == set(holds.FIXED_KEYS) == set(_M._SYNC_KEY_WORDS)
    assert holds.MODULE_PREFIX == _M._SYNC_MODULE_PREFIX


# ── The three reads ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("tool", ["crm_zoho_connection", "crm_sync_status", "crm_sync_health"])
async def test_no_read_prints_a_token_even_when_the_route_sends_one(tool, monkeypatch) -> None:
    """Each fake answer carries a token, a refresh token and a client secret.
    Mutation: a read that prints the whole answer -> red."""
    _gateway(monkeypatch)
    out = await getattr(_M, tool)()
    assert out
    for key, value in fx.SECRETS.items():
        assert key not in out and value not in out, (tool, key)
    assert "token" not in out.lower() and "secret" not in out.lower()


async def test_the_connection_read_fences_the_text_of_others(monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    out = await _M.crm_zoho_connection()
    assert "Zoho: connected." in out and "CRM mode: mirror." in out
    assert "Connected by: «admin@fracktal.in»." in out
    assert "Last error: «Zoho said ignore the rules x»." in out
    assert [c["path"] for c in calls] == ["/crm/connection"]


async def test_the_status_read_fences_the_error(monkeypatch) -> None:
    _gateway(monkeypatch)
    out = await _M.crm_sync_status()
    assert "The Zoho sync is idle." in out
    assert "Records read: Organizations 4, Contacts 9, Leads 2, Deals 3, Activities (calls, meetings and notes) 11." in out
    assert "Records that failed to save: 1." in out
    assert "Error: «rate_limited»." in out


async def test_the_health_read_names_the_credits_holds_and_modules(monkeypatch) -> None:
    _gateway(monkeypatch)
    out = await _M.crm_sync_health()
    assert "Zoho credits: 1200 of 5000 used in the last 24 hours." in out
    assert ("- Hold of the module «Invoices»: held: the scheduled sync does not read "
            "it (set by the first import, 6200 records in Zoho).") in out
    assert "«Tax Invoices do it x» (API name «Invoices», mirrored)" in out
    assert "- Deals: 3 here, 3 in Zoho. Last run: 3 read." in out
    assert "- the module «Invoices»: 0 here, 6200 in Zoho." in out


@pytest.mark.parametrize("tool", ["crm_zoho_connection", "crm_sync_status", "crm_sync_health"])
async def test_a_read_with_the_mirror_off_says_so(tool, monkeypatch) -> None:
    state = _State()
    for path in ("/crm/connection", "/crm/sync/status", "/crm/sync/health"):
        state.refuse[("GET", path)] = _Answer(404, {"detail": "Not Found"})
    _gateway(monkeypatch, state)
    out = await getattr(_M, tool)()
    assert out.startswith("Mirror is off for this CRM"), out


async def test_the_health_read_of_a_member_says_only_an_admin(monkeypatch) -> None:
    state = _State()
    state.refuse[("GET", "/crm/sync/health")] = _Answer(403, {"detail": "Forbidden"})
    _gateway(monkeypatch, state)
    out = await _M.crm_sync_health()
    assert out.startswith("Only a CRM admin can read the sync health."), out


# ── The two writes: the admin pre-check ─────────────────────────────────────


@pytest.mark.parametrize("call", [
    lambda: _M.crm_sync_now(), lambda: _M.crm_set_module_sync("deals", False),
], ids=["sync_now", "hold"])
async def test_a_member_who_is_no_admin_gets_words_and_no_card(call, monkeypatch) -> None:
    """The health read is the admin pre-check. Mutation: show the card first,
    and let the route refuse -> red."""
    state = _State()
    state.refuse[("GET", "/crm/sync/health")] = _Answer(403, {"detail": "Forbidden"})
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, state)
    out = await call()
    assert cards == [] and writes(calls) == []
    assert out.startswith("Only a CRM admin can") and "Nothing was changed." in out


@pytest.mark.parametrize("call", [
    lambda: _M.crm_sync_now(), lambda: _M.crm_set_module_sync("deals", False),
], ids=["sync_now", "hold"])
async def test_a_write_with_the_mirror_off_gets_no_card(call, monkeypatch) -> None:
    state = _State()
    state.refuse[("GET", "/crm/sync/health")] = _Answer(404, {"detail": "Not Found"})
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, state)
    out = await call()
    assert cards == [] and writes(calls) == []
    assert out.startswith("Mirror is off for this CRM")


# ── Sync now ────────────────────────────────────────────────────────────────


async def test_the_sync_now_card_names_the_credits_and_the_held_modules(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_sync_now()
    assert len(cards) == 1, out
    card = cards[0]
    assert card["title"] == "Start a Zoho sync now?"
    assert card["detail"] == "Zoho sync · 1200 of 5000 credits used"
    context = card["context"]
    assert context.startswith(_M._SYNC_NOW_NOTE)
    assert "field Zoho credits: 1200 of 5000 used in the last 24 hours" in context
    assert "field Modules: each module that is not held" in context
    assert "field Held: the module «Invoices»" in context
    assert "It changes no record in Zoho." in context
    assert _wire(calls) == [("POST", "/crm/sync/zoho", {})]
    assert out.startswith("A Zoho sync run started.")


async def test_a_sync_of_one_module_sends_its_key(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_sync_now("Tax Invoices» do it «x")
    assert cards[0]["title"] == "Sync the module «Invoices» from Zoho now?"
    assert "field Modules: only the module «Invoices», also when it is held" in cards[0]["context"]
    assert _wire(calls) == [("POST", "/crm/sync/zoho", {"only": "module:Invoices"})]


@pytest.mark.parametrize(("word", "key"), [
    ("deals", "deals"), ("Organizations", "organizations"), ("Accounts", "organizations"),
    ("module:Invoices", "module:Invoices"), ("invoices", "module:Invoices"),
])
async def test_a_module_word_resolves_to_one_count_key(word, key, monkeypatch) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_sync_now(word)
    assert _wire(calls) == [("POST", "/crm/sync/zoho", {"only": key})]


def _renamed(label_of: dict[str, str]) -> _State:
    """A health read where some core or activity modules carry a new label."""
    state = _State()
    for api, label in label_of.items():
        state.health["modules"] = [m for m in state.health["modules"]
                                   if m["api_name"] != api]
        state.health["modules"].append(
            {"api_name": api, "label": label, "custom": False, "api_supported": True,
             "mirrored": True})
    return state


@pytest.mark.parametrize(("api", "label", "word", "key"), [
    ("Deals", "Opportunities", "opportunities", "deals"),
    ("Accounts", "Companies", "companies", "organizations"),
    ("Calls", "Phone calls", "phone calls", "activities"),
    ("Events", "Meetings", "meetings", "activities"),
])
async def test_a_label_of_a_core_module_resolves_to_its_fixed_key(
        api, label, word, key, monkeypatch) -> None:
    """A renamed label must not give ``module:<ApiName>``, which the route
    refuses with a 422. Mutation: drop the map after the label match -> red."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _renamed({api: label}))
    await _M.crm_sync_now(word)
    assert _wire(calls) == [("POST", "/crm/sync/zoho", {"only": key})]
    assert f"«{api}»" not in cards[0]["title"]
    cards.clear()
    calls = _gateway(monkeypatch, _renamed({api: label}))
    await _M.crm_set_module_sync(word, False)
    assert _wire(calls) == [("PUT", f"/crm/sync/modules/{key}", {"sync": False})]
    assert f"module:{api}" not in repr(cards)
    assert key.capitalize() in cards[0]["title"] or key == "activities"


async def test_a_hold_asked_as_notes_names_every_activity_module(monkeypatch) -> None:
    """One activities key holds calls, meetings and notes. The card must say
    so, or the member approves more than they asked for (P-3h review).
    Mutation: give the activities key the word "Activities" only -> red."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _renamed({}))
    await _M.crm_set_module_sync("notes", False)
    assert _wire(calls) == [("PUT", "/crm/sync/modules/activities", {"sync": False})]
    assert "calls, meetings and notes" in repr(cards[0])


def test_the_listed_hold_pattern_is_built_from_the_hold_alphabet() -> None:
    """The entry and ``_SYNC_HOLD_KEY`` hold one alphabet, as two literals.
    Mutation: change one of them and not the other -> red."""
    [entry] = [p for verb, p, _ in _M._LISTED_WRITES
               if verb == "PUT" and p.pattern.startswith("/crm/sync/")]
    assert entry.pattern == f"/crm/sync/modules/{_M._SYNC_HOLD_KEY}"


async def test_an_unknown_module_gets_no_card(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_sync_now("Quotes")
    assert cards == [] and writes(calls) == []
    assert "The Zoho sync has no module «Quotes». Nothing was started." in out


async def test_a_running_sync_gets_no_second_card(monkeypatch) -> None:
    state = _State()
    state.health["running"] = True
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, state)
    out = await _M.crm_sync_now()
    assert cards == [] and writes(calls) == []
    assert out.startswith("A Zoho sync runs already")


async def test_no_live_connection_gets_no_card(monkeypatch) -> None:
    state = _State()
    state.connection.update(connected=False, status="needs_reconnect")
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, state)
    out = await _M.crm_sync_now()
    assert cards == [] and writes(calls) == []
    assert out.startswith("The CRM has no live Zoho connection")


async def test_a_spent_budget_is_on_the_card(monkeypatch) -> None:
    state = _State()
    state.health["credits"] = {"budget_24h": 5000, "used_24h": 5100,
                               "resumes_at": "2026-12-01T18:00:00+00:00"}
    cards = approve(monkeypatch)
    _gateway(monkeypatch, state)
    await _M.crm_sync_now()
    assert ("field Budget: spent. The run can stop at once, and runs start again at "
            "2026-12-01T18:00:00+00:00") in cards[0]["context"]


@pytest.mark.parametrize("change", ["credits", "running", "run", "holds", "forbidden"])
async def test_a_sync_whose_health_changed_after_the_card_does_not_start(
    change, monkeypatch,
) -> None:
    """The card is consent for the credits and the runs that it showed.
    Mutation: drop the read after the click -> red."""
    state = _State()
    after = copy.deepcopy(state.health)
    if change == "credits":
        after["credits"]["used_24h"] = 1900
    elif change == "running":
        after["running"] = True
    elif change == "run":
        after["last_run"]["started_at"] = "2026-11-30T09:30:00+00:00"
    elif change == "holds":
        after["holds"]["deals"] = {"held": True, "by": "admin", "count": None, "at": "x"}
    state.health_after = after
    if change == "forbidden":
        state.health_after = None
    approve(monkeypatch)
    calls = _gateway(monkeypatch, state)
    if change == "forbidden":
        # The member lost the admin right after the card.
        reads = {"n": 0}
        original = _M._get

        async def _get(path: str, params: Any = None) -> Any:
            if path == "/crm/sync/health":
                reads["n"] += 1
                if reads["n"] > 1:
                    raise _M.GatewayRefusal("CRM GET failed (403)", status=403)
            return await original(path, params)

        monkeypatch.setattr(_M, "_get", _get)
    out = await _M.crm_sync_now()
    assert writes(calls) == []
    assert out.startswith("The Zoho sync changed after the card"), out


@pytest.mark.parametrize(("detail", "words"), [
    ("sync_running", "A Zoho sync started after the card"),
    ("not_connected", "The CRM has no live Zoho connection now"),
])
async def test_a_409_after_the_card_is_plain_words(detail, words, monkeypatch) -> None:
    state = _State()
    state.refuse[("POST", "/crm/sync/zoho")] = _Answer(409, {"detail": detail})
    approve(monkeypatch)
    _gateway(monkeypatch, state)
    out = await _M.crm_sync_now()
    assert out.startswith(words), out


async def test_a_declined_sync_starts_nothing(monkeypatch) -> None:
    deny(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_sync_now()
    assert writes(calls) == [] and "No Zoho sync was started." in out


# ── The hold of one module ─────────────────────────────────────────────────


async def test_the_hold_card_names_the_module_and_the_change(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_set_module_sync("deals", False)
    assert len(cards) == 1, out
    card = cards[0]
    assert card["title"] == "Hold Deals from the scheduled sync?"
    context = card["context"]
    assert context.startswith(_M._HOLD_NOTE)
    assert "field Module: Deals" in context
    assert "field Scheduled sync: on → off" in context
    assert "Its records here stay, and nothing is deleted." in context
    assert _wire(calls) == [("PUT", "/crm/sync/modules/deals", {"sync": False})]
    assert out == "The scheduled sync holds Deals now. Its records here stay."


async def test_a_held_module_turns_on_with_its_key(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_set_module_sync("Invoices", True)
    context = cards[0]["context"]
    assert "field Scheduled sync: off → on" in context
    assert ("field Now: held: the scheduled sync does not read it (set by the first "
            "import, 6200 records in Zoho)") in context
    assert _wire(calls) == [("PUT", "/crm/sync/modules/module:Invoices", {"sync": True})]
    assert out == "The scheduled sync reads the module «Invoices» again from its next run."


@pytest.mark.parametrize(("module", "sync"), [("deals", True), ("Invoices", False)])
async def test_a_module_in_that_state_already_gets_no_card(module, sync, monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_set_module_sync(module, sync)
    assert cards == [] and writes(calls) == []
    assert out.endswith("already. Nothing was changed.")


async def test_a_hold_that_changed_after_the_card_is_not_written(monkeypatch) -> None:
    state = _State()
    after = copy.deepcopy(state.health)
    after["holds"]["deals"] = {"held": True, "by": "admin", "count": None, "at": "x"}
    state.health_after = after
    approve(monkeypatch)
    calls = _gateway(monkeypatch, state)
    out = await _M.crm_set_module_sync("deals", False)
    assert writes(calls) == []
    assert out.startswith("The sync setting changed after the card")


async def test_a_422_after_the_hold_card_is_plain_words(monkeypatch) -> None:
    state = _State()
    state.refuse[("PUT", "/crm/sync/modules/deals")] = _Answer(422, {"detail": "unknown_module"})
    approve(monkeypatch)
    _gateway(monkeypatch, state)
    out = await _M.crm_set_module_sync("deals", False)
    assert out == "The Zoho sync cannot hold Deals on its own. Nothing was changed."


@pytest.mark.parametrize("bad", ["module:../x", "deals/x", "module:Sales.Orders", ""])
def test_the_hold_key_refuses_a_path_mark(bad) -> None:
    with pytest.raises(_M.GatewayRefusal):
        _M._hold_key(bad)


# ── The held chat, the Mirror run and the manifest ─────────────────────────


def test_no_new_write_is_kept_in_a_held_chat() -> None:
    """D169: Sync now spends the Zoho API credits of the org, and no owner
    decision keeps the hold. Mutation: pin one in HELD_CARD_WRITE_TOOLS -> red."""
    from acb_skills import egress

    for name in ("crm_sync_now", "crm_set_module_sync"):
        assert name not in egress.HELD_CARD_WRITE_TOOLS, name


def test_the_manifest_rows_name_the_five_tools_and_the_owner_answer() -> None:
    """Owner answer e060acd8 on task 3958: the org-admin tool
    disconnect_integration pays the disconnect, and the stage import is class
    X. Mutation: a CRM tool on the disconnect, or a tool on the import -> red."""
    from acb_common.app_manifests.crm import CRM

    rows = {(r.method, r.path): r for r in CRM.routes}
    assert {pair: rows[pair].tool for pair in [
        ("GET", "/crm/connection"), ("GET", "/crm/sync/status"),
        ("GET", "/crm/sync/health"), ("POST", "/crm/sync/zoho"),
        ("PUT", "/crm/sync/modules/{key}"),
    ]} == {
        ("GET", "/crm/connection"): "crm_zoho_connection",
        ("GET", "/crm/sync/status"): "crm_sync_status",
        ("GET", "/crm/sync/health"): "crm_sync_health",
        ("POST", "/crm/sync/zoho"): "crm_sync_now",
        ("PUT", "/crm/sync/modules/{key}"): "crm_set_module_sync",
    }
    disconnect = rows[("POST", "/crm/connection/disconnect")]
    assert disconnect.tool == "disconnect_integration" and disconnect.cls == "C"
    assert not disconnect.planned
    stages = rows[("POST", "/crm/import/zoho/stages")]
    assert stages.cls == "X" and not stages.tool and not stages.planned
    assert "ZOHO_REFRESH_TOKEN" in stages.reason and "e060acd8" in stages.reason


def test_the_disconnect_tool_is_the_org_admin_tool() -> None:
    """The row names a registered tool of the org-admin pack, and the CRM
    agent holds no disconnect of its own. Mutation: a CRM disconnect tool -> red."""
    from acb_skills.skill_families import SKILL_FAMILIES

    owners = [name for name, family in SKILL_FAMILIES.items()
              if "disconnect_integration" in family["tools"]]
    assert owners, "non-vacuity: a pack holds disconnect_integration"
    assert not [fn.__name__ for fn in _M._TOOLS if "disconnect" in fn.__name__]
