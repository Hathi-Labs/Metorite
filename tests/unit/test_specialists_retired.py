"""RSA-2 and RSA-2c: the chat path retires the Email, Projects and WhatsApp specialists.

``project-docs/specs/one_assistant_context.md`` §10.7, block RSA-2, and §10.8.
With ``SPECIALISTS_RETIRED_ORGS`` naming the bound tenant, a pack-turn run of
the orchestrator holds no tool, persona line, registry entry or docstring
name of a retired owner (``tool_packs.RETIRED_OWNERS``). A failed or refused
load answers ``tool_packs.LOAD_RETIRED_PLAIN``. With the flag empty, each
surface stays as on main: the system text and the names and schemas of the
tools byte for byte, and each tool description through ``inspect.cleandoc``
(the note on the golden below). Each case names, in its docstring, the
mutation that turns it red (R7).

The golden file ``tests/unit/golden/specialists_retired_off.json`` came from
the code of main with no RSA-2 change (its ``base``). It holds, for the three
turns of ``test_tool_search_off.py``, the SHA-256 of the whole tool list of
the first model request (each name, description and schema) and of its
system text. The golden of ``test_tool_search_off.py`` holds the names only,
so it cannot see a changed description of ``delegate_to_agent``.

The hash reads each description through ``inspect.cleandoc``. Python 3.13
strips the common indent of a docstring when it compiles it, and 3.12 keeps
it, so a raw hash would hold for one minor version only. The clean text is
the same on 3.12, 3.13 and 3.14.

A change on main that changes a tool or the persona of the orchestrator
changes the golden too. Then write it again on the code of main WITHOUT a
change to RSA-2 (``--write``), and say so in the PR.

Run: ``uv run pytest tests/unit/test_specialists_retired.py -q -p no:xdist``.
Write: ``uv run python -m tests.unit.test_specialists_retired --write``.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import inspect
import json
import re
import sys
import types
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")

from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from acb_skills import agent_tools
from acb_skills import skill_families as sf
from acb_skills import tool_packs as tp
from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context
from orchestrator import _tool_injection as ti
from orchestrator import consult
from orchestrator import executor as ex

from tests.unit import test_load_skill_tools as LS
from tests.unit import test_tool_search_off as ts
from tests.unit._egress_mark_store import install_memory_mark_store

REPO = Path(__file__).resolve().parents[2]
GOLDEN = Path(__file__).parent / "golden" / "specialists_retired_off.json"
#: The commit of main that the golden came from.
GOLDEN_BASE = "23cf489746"
CONFIG = json.loads((REPO / "apps/agents/agent-orchestrator/config.json")
                    .read_text(encoding="utf-8"))
EA, PA, CRM = "email-assistant", "projects-assistant", "crm-assistant"
WA = "whatsapp-assistant"
#: RSA-2d. The two retired owners of no pack that the audit left out first.
TM, AC = "task-manager", "apis-config"
#: Every retired owner, spelled out, so a change of the set is a change of a test.
GONE = {CRM, EA, PA, WA, TM, AC}
#: The bound tenant of each run (tenant A), and another org (tenant B).
ORG = "0a0a0a0a-0000-4000-8000-00000000a5a2"
OTHER = "0a0a0a0a-0000-4000-8000-00000000a5b2"
MEMBER = "jane@acme.test"
SESSION = "chat-rsa2-1"
#: Both spellings of each retired owner: the agent and its tool.
RETIRED_NAMES = ("email-assistant", "projects-assistant", "email_assistant", "projects_assistant",
                 "whatsapp-assistant", "whatsapp_assistant", "crm-assistant", "crm_assistant",
                 "task-manager", "task_manager", "apis-config", "apis_config")
#: A turn where main KEEPS both specialists: ``email`` is not on, so the
#: loader cannot reach the email owner, and only one Projects pack is on, so
#: it cannot reach the Projects owner. The words load the core Projects pack.
KEEPS = frozenset({"email-setup", "projects"})
KEEPS_WORDS = "show my tasks"
#: Each pack of the retired owners that own one. WhatsApp owns none (RSA-2c).
BOTH = frozenset(tp.owner_packs(EA)) | frozenset(tp.owner_packs(PA))
#: The text of a model request that names no retired owner, any spelling.
_NAMED = re.compile("|".join(re.escape(n) for n in RETIRED_NAMES))


# ── Helpers ─────────────────────────────────────────────────────────────────


def _sha(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode("utf-8")).hexdigest()


def _clean(value: Any) -> Any:
    """*value* with each ``description`` string through ``inspect.cleandoc``,
    at any depth, so the hash does not depend on the Python version."""
    if isinstance(value, dict):
        return {k: (inspect.cleandoc(v) if k == "description" and isinstance(v, str)
                    else _clean(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


def request_view(body: dict[str, Any]) -> dict[str, Any]:
    """What the golden keeps of one request: the whole tool list, each
    description clean (:func:`_clean`), and the system text, as hashes."""
    return {
        "tools_sha256": _sha(_clean(body.get("tools") or [])),
        "system_sha256": hashlib.sha256(ts.system_text(body).encode("utf-8")).hexdigest(),
    }


def capture(monkeypatch: Any) -> dict[str, dict[str, Any]]:
    """The view of the first request of each turn of ``ts.TURNS``, with the
    flags of ``test_tool_search_off`` (production's packs, no search)."""
    ts._flags(monkeypatch, "")
    ts._studio(monkeypatch)
    _real_owners(monkeypatch)
    out: dict[str, dict[str, Any]] = {}
    for name in ts.TURNS:
        got = ts.drive(monkeypatch, name)
        kinds = [e.get("type") for e in got["events"]]
        assert kinds and kinds[-1] == "RUN_FINISHED" and "RUN_ERROR" not in kinds, got["events"]
        out[name] = request_view(got["bodies"][0])
    return out


def _golden() -> dict[str, Any]:
    return json.loads(GOLDEN.read_text(encoding="utf-8"))


def _flag(monkeypatch: Any, value: str) -> None:
    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", value, raising=False)


@pytest.fixture
def store(monkeypatch) -> Any:
    """A fresh in-memory tenant Redis for the marks and the sticky packs."""
    return install_memory_mark_store(monkeypatch)


_READ_ONLY = {"read_only": True, "destructive": False, "idempotent": True, "open_world": False}


def _probe(name: str) -> Any:
    async def probe(email_id: str = "", instruction: str = "", draft: str = "") -> str:
        return f"{name} done"

    probe.__name__ = name
    probe.__tool_risk__ = dict(_READ_ONLY)  # type: ignore[attr-defined]
    return probe


@pytest.fixture(autouse=True)
def _owners(monkeypatch) -> None:
    """The email and Projects owners build a read probe for each tool. The
    owner filters stay, so a covered org still builds no Projects pack."""
    for owner in (EA, PA):
        names = [n for slug in tp.owner_packs(owner) for n in sf.SKILL_FAMILIES[slug]["tools"]]
        monkeypatch.setitem(
            ti._PACK_OWNER_MODULES, owner,
            types.SimpleNamespace(_agent_tools=lambda n=tuple(names): [_probe(x) for x in n]))
    monkeypatch.setattr(ti, "_load_disabled_skill_families", lambda _name: frozenset())


def _real_owners(monkeypatch) -> None:
    """The real email and Projects owners, as the golden of main built them.
    A stream run of the golden needs them."""
    for owner in (EA, PA):
        monkeypatch.delitem(ti._PACK_OWNER_MODULES, owner, raising=False)


@contextlib.contextmanager
def _tenant(org: str = ORG) -> Iterator[None]:
    token = bind_tenant(org)
    try:
        yield
    finally:
        release_tenant(token)


def _run_ctx(**over: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "run_id": "r-rsa2", "session_id": SESSION, "agent_name": "orchestrator",
        "member": MEMBER, "batch_thread": False, "no_egress": False,
        "workspace_root": "/tmp/orch-rsa2",
    }
    values.update(over)
    return values


@contextlib.contextmanager
def _bound(**values: Any) -> Iterator[None]:
    with artifact_context_scope():
        bind_artifact_context(**values)
        yield


@contextlib.contextmanager
def _in_run(applied: Any, **over: Any) -> Iterator[None]:
    """The frame of the run that *applied* served."""
    values = {**_run_ctx(), **applied.context()}
    values.update(over)
    with _tenant(), _bound(**values):
        yield


def _agents() -> list[Any]:
    """The real orchestrator agent, as its agent repo builds it."""
    routes_agent = pytest.importorskip("gateway.routes.agent", reason="gateway not installed")
    from orchestrator.agents import build_orchestrator_agent

    original = routes_agent._load_dynamic_agents
    routes_agent._load_dynamic_agents = lambda: []
    try:
        return [build_orchestrator_agent(with_history=False)]
    finally:
        routes_agent._load_dynamic_agents = original


async def _apply(
    agents: list[Any], words: str = KEEPS_WORDS, *, allowed: frozenset[str] = KEEPS,
    read_only: bool = False, run_ctx: dict[str, Any] | None = None, tenant: str = ORG,
) -> Any:
    from orchestrator.agents import PACK_DELEGATION_BULLETS

    with _tenant(tenant):
        turn = await tp.begin_turn(tenant, SESSION, MEMBER, words)
        return await ti._apply_tool_packs(
            agents, turn, run_ctx or _run_ctx(), allowed=allowed, agent_name="orchestrator",
            tool_scope=list(CONFIG["tool_scope"]), agent_config=CONFIG,
            bullets=PACK_DELEGATION_BULLETS, offer_loader=not read_only, read_only=read_only)


def _turn(words: str = "") -> tp.PackTurn:
    return tp.PackTurn(ORG, SESSION, tp._member_part(MEMBER), 3, (), words, True)


def _names(agent: Any) -> list[str]:
    return [ti._tool_name(t) for t in agent.default_options["tools"]]


def _delegate(agent: Any) -> Any:
    return next(t for t in agent.default_options["tools"]
                if ti._tool_name(t) == "delegate_to_agent")


def _registry(agent: Any) -> str:
    return ti._registry_block_for("orchestrator",
                                  exclude=getattr(agent, ti.PACK_REFUSED_ATTR, ()) or ())


def _fake_run_agent(monkeypatch) -> list[str]:
    """Each sub-run that a hand-off starts, by agent name. The batch path and
    the stream seam both go through ``executor.run_agent``."""
    ran: list[str] = []

    async def fake(name: str, payload: dict, **_k: Any) -> dict:
        ran.append(name)
        return {"result": "ran", "tool_calls": []}

    monkeypatch.setattr(ex, "run_agent", fake)
    return ran


# ── 1. The flag ─────────────────────────────────────────────────────────────


def test_the_flag_ships_off() -> None:
    """Mutation: a default other than empty -> each box that sets nothing
    retires the specialists -> red."""
    from acb_common.settings import Settings

    assert Settings.model_fields["specialists_retired_orgs"].default == ""
    assert tp.specialists_retired_on(ORG) is False


def test_env_guard_names_the_flag() -> None:
    """B7. The name has no ``TOOL_`` prefix, so only ``PLATFORM_ENV_NAMES``
    keeps a tenant route from writing it. Mutation: drop the name -> red."""
    from acb_common import env_guard

    assert "SPECIALISTS_RETIRED_ORGS" in env_guard.PLATFORM_ENV_NAMES
    assert env_guard.is_platform_env("SPECIALISTS_RETIRED_ORGS")


def test_the_flip_is_the_owners() -> None:
    """§10.8: the flip is OWNER-GATE, so ``scripts/flag_flip.py`` asks for the
    owner's answer. Mutation: leave the flag out of ``OWNER_ONLY_FLAGS`` -> red."""
    from acb_common import flag_registry as fr

    assert "specialists_retired_orgs" in fr.OWNER_ONLY_FLAGS


@pytest.mark.parametrize(
    ("value", "org", "on"),
    [
        ("", ORG, False),
        ("  ,, ", ORG, False),
        ("*", ORG, True),
        (f"x, {ORG.upper()} ,y", ORG, True),
        (OTHER, ORG, False),
        ("*", "", False),
        ("*", None, False),
        (ORG, "", False),
    ],
)
def test_empty_org_fails_closed(monkeypatch, value: str, org: Any, on: bool) -> None:
    """B7. ``*`` and a comma list, in any case and with spaces. An empty org
    and an org that the list does not name give False. Mutation: an empty
    org reads as on under ``*`` -> red."""
    _flag(monkeypatch, value)
    assert tp.specialists_retired_on(org) is on
    if not org:
        assert ti._retired_owners(str(org or "")) == frozenset()


def test_the_reader_fails_closed_on_a_fault_and_reads_each_call(monkeypatch) -> None:
    """A fault gives False. A SIGHUP reload changes the value in place, so the
    reader keeps no copy. Mutation: cache the first answer -> red."""
    import acb_common

    _flag(monkeypatch, "")
    assert tp.specialists_retired_on(ORG) is False
    _flag(monkeypatch, ORG)
    assert tp.specialists_retired_on(ORG) is True

    def _boom() -> Any:
        raise RuntimeError("settings")

    monkeypatch.setattr(acb_common, "get_settings", _boom)
    assert tp.specialists_retired_on(ORG) is False


async def test_flag_reads_the_bound_tenant(store, monkeypatch) -> None:
    """B7, R5. The run binds tenant A, and the run context names tenant B in
    each field that a client could set. The flag that names B retires
    nothing, and the flag that names A retires both. Mutation: read the org
    from the run context or a request field -> red."""
    lies = {"organization_id": OTHER, "org": OTHER, "org_id": OTHER, "tenant": OTHER}
    _flag(monkeypatch, OTHER)
    agents = _agents()
    applied = await _apply(agents, run_ctx=_run_ctx(**lies))
    assert applied is not None and applied.record.retired == frozenset()
    assert {"email_assistant", "projects_assistant"} <= set(_names(agents[0]))
    _flag(monkeypatch, ORG)
    agents = _agents()
    applied = await _apply(agents, run_ctx=_run_ctx(**lies))
    assert applied is not None and applied.record.retired == GONE
    assert not {"email_assistant", "projects_assistant"} & set(_names(agents[0]))
    # The one caller of the reader passes the bound tenant.
    source = inspect.getsource(ti._apply_tool_packs)
    assert "_retired_owners(org)" in source
    assert "org = current_tenant()" in source


# ── 2. With the flag off, each surface equals main ──────────────────────────


@pytest.mark.parametrize("flag", ["", OTHER])
def test_flag_off_tool_list_equals_main(store, monkeypatch, flag: str) -> None:
    """The whole tool list of the first request of each turn (each name,
    description and schema) equals main, with the flag empty and with the flag
    naming another org. A flag-on turn runs first in the same process, so no
    state of it leaks. Mutation: copy ``delegate_to_agent`` with the flag off,
    or swap a description of a module object -> the hash differs -> red."""
    ts._flags(monkeypatch, "")
    ts._studio(monkeypatch)
    _real_owners(monkeypatch)
    _flag(monkeypatch, ts.ORG)
    on = ts.drive(monkeypatch, "plain")["bodies"][0]
    assert not _NAMED.search(json.dumps(on.get("tools")) + ts.system_text(on)), "non-vacuity"
    _flag(monkeypatch, flag)
    got = capture(monkeypatch)
    want = _golden()["turns"]
    for name in want:
        assert got[name]["tools_sha256"] == want[name]["tools_sha256"], name


def test_flag_off_persona_equals_main(store, monkeypatch) -> None:
    """The system text of each turn equals main with the flag off. Mutation:
    apply a retired swap with the flag off -> red."""
    _flag(monkeypatch, "")
    got = capture(monkeypatch)
    want = _golden()["turns"]
    for name in want:
        assert got[name]["system_sha256"] == want[name]["system_sha256"], name
    from orchestrator import agents as orch_agents

    assert '"projects-assistant"' in orch_agents.delegate_to_agent.__doc__, "the module keeps it"


async def test_flag_off_registry_block_equals_main(store, monkeypatch) -> None:
    """With the flag off the apply marks only the owners of main
    (``refusals`` and ``via``), so the "Delegatable agents" block keeps both
    retired owners in the turn where main keeps them. Mutation: add
    ``RETIRED_OWNERS`` to the mark with the flag off -> red."""
    _flag(monkeypatch, "")
    agents = _agents()
    applied = await _apply(agents)
    assert applied is not None and applied.record.retired == frozenset()
    mark = getattr(agents[0], ti.PACK_REFUSED_ATTR)
    assert mark == frozenset(applied.record.refusals) | applied.record.via_loader
    block = _registry(agents[0])
    assert f"'{EA}'" in block and f"'{PA}'" in block and f"'{WA}'" in block
    assert {"email_assistant", "projects_assistant", "whatsapp_assistant",
            "apis_config"} <= set(_names(agents[0]))


async def test_flag_off_four_handoff_tools_equal_main(store, monkeypatch) -> None:
    """In a pack-turn run with the flag off, ``call_agent``,
    ``call_agents_parallel``, ``delegate_to_agent`` and
    ``call_agent_background`` each start the sub-run, as on main, for both
    owners. Mutation: refuse a retired name with the flag off -> red."""
    from orchestrator import agents as orch_agents

    _flag(monkeypatch, "")
    ran = _fake_run_agent(monkeypatch)
    agents = _agents()
    applied = await _apply(agents)
    assert applied is not None and applied.record.refusals == {}
    with _in_run(applied):
        for owner in (EA, PA):
            direct = await agent_tools.call_agent(owner, "x")
            assert "ran" in direct and "Not run" not in direct, direct
            fan = await agent_tools.call_agents_parallel(
                json.dumps([{"agent": owner, "message": "x"}]))
            assert "ran" in fan and "Not run" not in fan, fan
            assert await orch_agents.delegate_to_agent(owner, "x") == "ran"
            assert "Not run" not in await agent_tools.call_agent_background(owner, "x")
        await asyncio.sleep(0.05)
    assert ran.count(EA) == 4 and ran.count(PA) == 4, ran


# ── 3. With the flag on, no request holds a retired owner ───────────────────


async def test_flag_on_the_run_holds_no_retired_owner(store, monkeypatch) -> None:
    """Done when, items 1 and 3. In the turn where main keeps both
    specialists, the flag on takes out both tools, every persona line and the
    registry entry, and the run's copy of ``delegate_to_agent`` names neither
    owner. The function object stays, so the trust by identity holds.
    Mutation: drop the retired owners from ``replaced``, from
    ``PACK_REFUSED_ATTR`` or from the persona swap -> red."""
    from orchestrator import agents as orch_agents

    # The log is read through a spy on the module logger, as
    # ``test_exact_tool_count.py`` does: ``capture_logs`` sees nothing once
    # another test of the process cached its loggers.
    seen: list[dict[str, Any]] = []
    real_info = ti._log.info

    def keep(event: str, **kw: Any) -> None:
        seen.append({"event": event, **kw})
        real_info(event, **kw)

    monkeypatch.setattr(ti._log, "info", keep)
    _flag(monkeypatch, ORG)
    agents = _agents()
    before = _delegate(agents[0])
    applied = await _apply(agents)
    assert applied is not None and applied.record.retired == GONE
    assert applied.record.via_loader.isdisjoint({EA, PA})
    names = _names(agents[0])
    assert "email_assistant" not in names and "projects_assistant" not in names
    assert "whatsapp_assistant" not in names, "RSA-2c"
    assert "apis_config" not in names and "app_builder" in names, "RSA-2d"
    assert "crm_assistant" not in names, "RSA-2a"
    persona = agents[0].default_options["instructions"]
    assert not _NAMED.search(persona), _NAMED.search(persona)
    delegate = _delegate(agents[0])
    assert delegate is not before and delegate.func is before.func is orch_agents.delegate_to_agent
    assert not _NAMED.search(delegate.description)
    assert before.description == orch_agents.delegate_to_agent.__doc__ or _NAMED.search(
        before.description), "the object of the build keeps its text"
    block = _registry(agents[0])
    assert f"'{EA}'" not in block and f"'{PA}'" not in block and f"'{CRM}'" not in block
    assert f"'{WA}'" not in block, "RSA-2c"
    assert f"'{AC}'" not in block and f"'{TM}'" not in block, "RSA-2d"
    lines = [e for e in seen if e.get("event") == "executor.specialists_retired"]
    assert len(lines) == 1 and lines[0]["owners"] == [AC, CRM, EA, PA, TM, WA], lines
    assert lines[0]["tools"] == ["apis_config", "crm_assistant", "email_assistant", "projects_assistant",
                                 "whatsapp_assistant"]


def test_flag_on_no_stream_request_names_a_retired_owner(store, monkeypatch) -> None:
    """Through the real stream run: the first request of each turn of the
    golden, and of the turn where main keeps both specialists, names neither
    owner in its system text, its tool names or the description of
    ``delegate_to_agent``. One known text stays: the ``create_task``
    description names ``email-assistant`` as the source of a task, and it is
    no route to the agent (DEFERRED to RSA-4). Mutation: drop the rules swap
    of the Projects core pack -> the persona names the owner -> red."""
    ts._flags(monkeypatch, "")
    ts._studio(monkeypatch)
    _real_owners(monkeypatch)
    _flag(monkeypatch, ts.ORG)
    for name in (*ts.TURNS, "keeps"):
        if name == "keeps":
            monkeypatch.setattr(get_settings(), "tool_packs", ",".join(sorted(KEEPS)),
                                raising=False)
            got = ts.drive(monkeypatch, name, words=KEEPS_WORDS)
        else:
            got = ts.drive(monkeypatch, name)
        body = got["bodies"][0]
        text = ts.system_text(body)
        assert not _NAMED.search(text), (name, _NAMED.search(text))
        for item in body.get("tools") or []:
            fn = item["function"]
            assert not _NAMED.search(fn["name"]), (name, fn["name"])
            if fn["name"] != "create_task":
                assert not _NAMED.search(json.dumps(fn)), (name, fn["name"])


# ── 4. B9: an exit with None keeps every specialist ─────────────────────────


@pytest.mark.parametrize("exit_", ["no_tenant", "no_pack_no_loader", "built_nothing",
                                   "nothing_to_offer", "persona_swap"])
async def test_none_exit_keeps_the_specialist(store, monkeypatch, exit_: str) -> None:
    """B9. An exit of ``_apply_tool_packs`` with None builds no record, so the
    specialist stays with its persona line, its registry entry and its
    tool, also with the flag on. A turn in which an admin turned off every
    family takes such an exit (``nothing_to_offer``). ``built_nothing`` is the
    exit of a choice whose packs build no tool, with no loader offered.
    ``no_tenant`` is the exit of a run with no bound tenant. RSA-3 row C: the
    hand-off itself starts no specialist. Mutation: change the agent before the
    last exit with None, or drop ``consult.retired_handoff`` -> red."""
    from orchestrator.agents import PACK_DELEGATION_BULLETS

    _flag(monkeypatch, ORG)
    ran = _fake_run_agent(monkeypatch)
    agents = _agents()
    persona = agents[0].default_options["instructions"]
    tools = list(agents[0].default_options["tools"])
    if exit_ == "no_tenant":
        turn = _turn("show my tasks")
        applied = await ti._apply_tool_packs(
            agents, turn, _run_ctx(), allowed=KEEPS, agent_name="orchestrator",
            tool_scope=list(CONFIG["tool_scope"]), agent_config=CONFIG,
            bullets=PACK_DELEGATION_BULLETS, offer_loader=True)
    elif exit_ == "built_nothing":
        # The owner builds no tool, so the chosen core pack gives no build.
        monkeypatch.setitem(ti._PACK_OWNER_MODULES, PA,
                            types.SimpleNamespace(_agent_tools=lambda: []))
        with _tenant():
            turn = await tp.begin_turn(ORG, SESSION, MEMBER, KEEPS_WORDS)
            assert tp.choose(turn, allowed=KEEPS, base_tools=0).slugs, "non-vacuity"
            applied = await ti._apply_tool_packs(
                agents, turn, _run_ctx(), allowed=KEEPS, agent_name="orchestrator",
                tool_scope=list(CONFIG["tool_scope"]), agent_config=CONFIG,
                bullets=PACK_DELEGATION_BULLETS, offer_loader=False)
    else:
        applied = await _exit_apply(agents, monkeypatch, exit_)
    assert applied is None
    assert agents[0].default_options["instructions"] == persona
    assert agents[0].default_options["tools"] == tools
    assert not hasattr(agents[0], ti.PACK_REFUSED_ATTR)
    assert f"'{EA}'" in _registry(agents[0]) and f"'{PA}'" in _registry(agents[0])
    with _tenant(), _bound(**_run_ctx()):
        assert await agent_tools.call_agent(EA, "x") == consult.HANDOFF_OWN_CHAT
    assert ran == []


async def _exit_apply(agents: list[Any], monkeypatch: Any, exit_: str) -> Any:
    """The apply of the three exits that need a turn of the bound tenant."""
    from orchestrator.agents import PACK_DELEGATION_BULLETS

    with _tenant():
        turn = await tp.begin_turn(ORG, SESSION, MEMBER, "hello there")
        if exit_ == "persona_swap":
            applied = await ti._apply_tool_packs(
                agents, turn, _run_ctx(), allowed=KEEPS, agent_name="orchestrator",
                tool_scope=list(CONFIG["tool_scope"]), agent_config=CONFIG,
                bullets={**PACK_DELEGATION_BULLETS, EA: "no such text"}, offer_loader=True)
        else:
            monkeypatch.setattr(ti, "_load_disabled_skill_families", lambda _n: frozenset(BOTH))
            applied = await ti._apply_tool_packs(
                agents, turn, _run_ctx(), allowed=BOTH, agent_name="orchestrator",
                tool_scope=list(CONFIG["tool_scope"]), agent_config=CONFIG,
                bullets=PACK_DELEGATION_BULLETS, offer_loader=exit_ == "nothing_to_offer")
    return applied


# ── 5. B2a and B2b: a covered org and a read-only WhatsApp turn ─────────────


async def test_covered_org_keeps_projects_specialist(store, monkeypatch) -> None:
    """B2a, row K of §10.4. For a covered org the set acts for no owner:
    ``projects_assistant`` stays in the request, and so does
    ``email_assistant``. Mutation: retire with no covered check -> the org
    loses Projects in chat -> red."""
    from orchestrator import sandbox_broker as sb

    monkeypatch.setattr(sb, "covers", lambda _agent, _org: True)
    _flag(monkeypatch, ORG)
    agents = _agents()
    applied = await _apply(agents, allowed=BOTH - {"email", "email-setup"})
    assert applied is None or applied.record.retired == frozenset()
    names = _names(agents[0])
    assert "projects_assistant" in names and "email_assistant" in names
    assert "whatsapp_assistant" in names, "a covered org retires no owner"
    assert ti._retired_owners(ORG) == frozenset()
    monkeypatch.setattr(sb, "covers", lambda _agent, _org: False)
    monkeypatch.setattr(sb, "maf_coding_scope_allows", lambda _target, _org: False)
    assert ti._retired_owners(ORG) == GONE, "non-vacuity"


#: The owners that a WhatsApp turn retires: each one but email (RSA-3 row E).
WA_GONE = GONE - {EA}
#: The packs that a WhatsApp turn may hold here, with no email pack. So the turn
#: keeps the email assistant. ``test_whatsapp_mail_pack.py`` holds the other case.
WA_PACKS = tp.batch_allowed(tp.PACKS)


async def test_a_whatsapp_turn_retires_each_owner_but_email(store, monkeypatch) -> None:
    """RSA-3 row E part 2 (was B2b). The turn holds no specialist but the
    email assistant, and it holds the load tool, because a pack is then the
    one path to that work. No line of its persona names a retired owner. It
    gets no ``find_tools``. Mutation: retire email too, offer no loader, skip
    the persona swap, or hide each owner of the loader plan -> red."""
    _flag(monkeypatch, ORG)
    monkeypatch.setattr(tp, "tool_search_on", lambda _org: True)
    agents = _agents()
    applied = await _apply(agents, read_only=True, allowed=WA_PACKS)
    assert applied is not None and applied.record.read_only
    assert applied.record.retired == applied.record.replaced == frozenset(WA_GONE)
    # The block of the hand-offs leaves out the retired owners only. An owner that
    # the loader reaches, such as org-admin, keeps its hand-off here.
    assert getattr(agents[0], ti.PACK_REFUSED_ATTR) == frozenset(WA_GONE)
    names = _names(agents[0])
    assert "email_assistant" in names
    assert not {"projects_assistant", "crm_assistant", "whatsapp_assistant"} & set(names)
    offer = _loader_offer(agents[0])
    assert "crm-records" in offer and not set(offer) & set(tp.owner_packs(EA))
    assert not [p for p in agents[0].context_providers if isinstance(p, tp.FindToolsProvider)]
    text = agents[0].default_options["instructions"]
    gone = [n for n in RETIRED_NAMES if not n.startswith("email")]
    assert not [n for n in gone if n in text]
    assert "email-assistant" in text or "email_assistant" in text, "email keeps its line"
    assert tp.batch_rules(applied.record.slugs, (), loader=True) in text
    record = tp.PackRun.of(_turn(), tp.Choice((), {}, {}), [], read_only=True, retired=WA_GONE)
    assert record.retired == frozenset(WA_GONE)
    assert record.refusal(EA) is None and record.refusal(PA) == tp.LOAD_RETIRED_PLAIN


async def test_a_whatsapp_turn_with_no_pack_in_its_words_still_has_the_load_tool(
    store, monkeypatch,
) -> None:
    """The words name no pack, so layer (a) loads none. The retired owners
    leave all the same, and the load tool is the path. Mutation: keep the
    early exit of a read-only turn -> the specialists stay -> red."""
    _flag(monkeypatch, ORG)
    agents = _agents()
    applied = await _apply(agents, "good morning", read_only=True, allowed=WA_PACKS)
    assert applied is not None and applied.record.slugs == ()
    assert "projects_assistant" not in _names(agents[0])
    assert "projects" in _loader_offer(agents[0])


async def test_a_load_in_a_whatsapp_turn_gives_reads_and_the_acts_only(
    store, monkeypatch,
) -> None:
    """``load_skill_tools`` in a WhatsApp turn goes through the filter of layer
    (a): the reads of the pack and the three acts, and no other write. Its
    answer holds the WhatsApp rules, never the rules of the web chat, which
    name writes that the turn does not hold. Mutation: give the loader
    ``_build_pack_for_load`` -> red."""
    from acb_skills import whatsapp_ui as wui
    from acb_skills.subagent_contract import annotated_read_only
    from acb_skills.whatsapp_acts import ALLOWED_ACTS

    _flag(monkeypatch, ORG)
    with wui.whatsapp_run("orchestrator", writes=True):
        agents = _agents()
        applied = await _apply(agents, "good morning", read_only=True, allowed=WA_PACKS)
        loader = next(p.loader for p in agents[0].context_providers
                      if isinstance(p, tp.LoadSkillToolsProvider))
        for slug, want in (("projects", set(ALLOWED_ACTS)), ("crm-records", set())):
            live: list[Any] = []
            with _in_run(applied):
                answer, _passed = await LS._call(loader, slug, live)
            names = {ti._tool_name(t) for t in live}
            assert answer.startswith("Loaded the "), answer
            assert names and {n for n in names if not annotated_read_only(n)} == want, names
            assert tp.batch_rules((slug,), applied.record.acts, loader=True) in answer
            assert not _NAMED.search(answer), answer


async def test_a_load_of_a_pack_of_writes_alone_names_the_web_app(
    store, monkeypatch,
) -> None:
    """``projects-waiting`` has no read tool and no act, so its load in a
    WhatsApp turn gives no tool. The answer sends the member to the web app,
    and it does not say that the tools have a fault. Mutation: drop the note
    from ``_load_builder`` -> red."""
    _flag(monkeypatch, ORG)
    agents = _agents()
    applied = await _apply(agents, "good morning", read_only=True, allowed=WA_PACKS)
    loader = next(p.loader for p in agents[0].context_providers
                  if isinstance(p, tp.LoadSkillToolsProvider))
    assert "projects-waiting" in loader.offered
    live: list[Any] = []
    with _in_run(applied):
        answer, _passed = await LS._call(loader, "projects-waiting", live)
    assert answer == f"Not loaded. {tp.BATCH_WRITES_ONLY}" and live == []


async def test_a_whatsapp_turn_holds_the_acts_of_its_words(store, monkeypatch) -> None:
    """Layer (a) keeps the three acts of the Projects pack beside its reads,
    and no other write, only with WhatsApp writes on. Mutation: drop *acts*
    from the build of layer (a), or add ``update_task`` to it -> red."""
    from acb_skills import whatsapp_ui as wui
    from acb_skills.tool_packs import WRITE_KINDS
    from acb_skills.whatsapp_acts import ALLOWED_ACTS

    _flag(monkeypatch, ORG)
    for writes in (True, False):
        with wui.whatsapp_run("orchestrator", writes=writes):
            agents = _agents()
            applied = await _apply(agents, read_only=True, allowed=WA_PACKS)
        assert applied is not None and "projects" in applied.record.slugs, "non-vacuity"
        want = set(ALLOWED_ACTS) if writes else set()
        assert set(_names(agents[0])) & (set(WRITE_KINDS) | set(ALLOWED_ACTS)) == want
        assert applied.record.acts == frozenset(want)
        assert ("taps Confirm" in agents[0].default_options["instructions"]) is writes


async def test_a_covered_org_and_the_flag_off_keep_the_whatsapp_turn(
    store, monkeypatch,
) -> None:
    """With the flag off, or on for another org, a WhatsApp turn retires no
    owner and gets no load tool, so its persona and each tool are those of
    G2. A covered org keeps each specialist too. Mutation: offer the loader
    with no retired owner -> red."""
    from orchestrator import sandbox_broker as sb

    async def shape(flag: str) -> tuple[str, list[tuple[str, str]]]:
        _flag(monkeypatch, flag)
        agents = _agents()
        applied = await _apply(agents, read_only=True, allowed=WA_PACKS)
        assert applied is not None and applied.record.read_only, "non-vacuity: a pack loads"
        assert applied.record.retired == frozenset() and _loader_offer(agents[0]) == ()
        return (agents[0].default_options["instructions"],
                [(ti._tool_name(t), str(getattr(t, "description", "")))
                 for t in agents[0].default_options["tools"]])

    off = await shape("")
    assert "projects_assistant" in [name for name, _text in off[1]]
    assert off[0].endswith(tp.batch_rules(("projects",)) + "\n")
    assert await shape(OTHER) == off

    _flag(monkeypatch, ORG)
    monkeypatch.setattr(sb, "covers", lambda _agent, _org: True)
    agents = _agents()
    await _apply(agents, read_only=True, allowed=WA_PACKS)
    assert _loader_offer(agents[0]) == ()
    assert {"projects_assistant", "crm_assistant"} <= set(_names(agents[0]))


# ── 6. B2c: where a refusal acts ────────────────────────────────────────────


async def test_refusal_needs_a_pack_record(store, monkeypatch) -> None:
    """B2c. With the flag on, a frame with no record of the packs goes to
    ``consult.retired_handoff`` (RSA-3 row C), and a pack-turn record
    refuses each of the four hand-off tools with the plain sentence, for both
    owners and both spellings. No sub-run starts. Mutation: read the flag in
    ``tool_packs.retired_refusal``, with no record -> red."""
    from orchestrator import agents as orch_agents

    _flag(monkeypatch, ORG)
    ran = _fake_run_agent(monkeypatch)
    with _tenant(), _bound(**_run_ctx()):
        assert tp.retired_refusal(EA) is None and tp.delegation_refusal(EA) is None
        assert await agent_tools.call_agent(PA, "x") == consult.HANDOFF_OWN_CHAT
    agents = _agents()
    applied = await _apply(agents)
    assert applied is not None and applied.record.retired == GONE
    with _in_run(applied):
        for owner in (CRM, EA, PA, WA, TM, AC, "task_manager", "apis_config",
                      "crm_assistant", "email_assistant", "agent-projects-assistant",
                      "whatsapp_assistant"):
            assert await agent_tools.call_agent(owner, "x") == tp.LOAD_RETIRED_PLAIN
            fan = await agent_tools.call_agents_parallel(
                json.dumps([{"agent": owner, "message": "x"}]))
            assert tp.LOAD_RETIRED_PLAIN in fan and "ran" not in fan
            assert await orch_agents.delegate_to_agent(owner, "x") == tp.LOAD_RETIRED_PLAIN
            assert await agent_tools.call_agent_background(owner, "x") == tp.LOAD_RETIRED_PLAIN
            seam = await ex._run_sub_agent_streaming(owner, "x", "r-sub", asyncio.Queue())
            assert seam == tp.LOAD_RETIRED_PLAIN
        assert "ran" in await agent_tools.call_agent("org-admin-x", "x"), "not a retired owner"
    assert ran == ["org-admin-x"], ran
    # RSA-3 row E: a WhatsApp record keeps email, and refuses each other owner.
    read_only = tp.PackRun.of(_turn(), tp.Choice((), {}, {}), [], read_only=True, retired=WA_GONE)
    assert tp.retired_refusal(EA, {tp.PACKS_KEY: read_only}) is None
    assert tp.retired_refusal(PA, {tp.PACKS_KEY: read_only}) == tp.LOAD_RETIRED_PLAIN


@pytest.mark.parametrize("run", ["shared_room", "delegated", "no_card", "batch"])
async def test_shared_room_delegated_no_card_and_batch_start_no_specialist(
    store, monkeypatch, run: str,
) -> None:
    """B2c. A shared room, a delegated run, a run with no card and a batch run
    start no pack turn, so they hold no record. RSA-3 rows C and D: with the flag
    on, no hand-off of such a run starts a specialist, and with it off each one
    does. A delegated run drops the record of its parent
    (``executor._without_pack_keys``). Mutation: start a pack turn for such a
    run, or drop ``consult.retired_handoff`` -> red."""
    _flag(monkeypatch, ORG)
    monkeypatch.setattr(get_settings(), "tool_packs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "tool_packs_orgs", "*", raising=False)
    ran = _fake_run_agent(monkeypatch)
    gates = {"delegated": False, "solo_room": True, "batch_thread": False, "shows_cards": True}
    gates.update({"shared_room": {"solo_room": False}, "delegated": {"delegated": True},
                  "no_card": {"shows_cards": False}, "batch": {"batch_thread": True}}[run])
    assert ex._start_pack_turn("orchestrator", ORG, SESSION, member=MEMBER, **gates) is None
    values = _run_ctx()
    if run == "delegated":
        agents = _agents()
        applied = await _apply(agents)
        assert applied.record.retired == GONE, "non-vacuity: the parent retires"
        values = {**values, **applied.context(), **ex._without_pack_keys()}
    with _tenant(), _bound(**values):
        assert await agent_tools.call_agent(EA, "x") == consult.HANDOFF_OWN_CHAT
        assert "Not run" in await agent_tools.call_agent_background(PA, "x")
        await asyncio.sleep(0.05)
        assert ran == [], ran
        _flag(monkeypatch, "")
        assert "ran" in await agent_tools.call_agent(EA, "x")
        assert "Not run" not in await agent_tools.call_agent_background(PA, "x")
        await asyncio.sleep(0.05)
    assert ran == [EA, PA], ran


# ── 7. B3: the plain sentence ───────────────────────────────────────────────


def _record(*, via: tuple[str, ...] = (), retired: tuple[str, ...] = (),
            slugs: tuple[str, ...] = ()) -> tp.PackRun:
    t = tp.PackTurn(LS.ORG, LS.SESSION, tp._member_part(LS.MEMBER), 3, (), "", True)
    choice = tp.choose(t, allowed=frozenset(), base_tools=0)
    return tp.PackRun.of(t, choice, [(s, False) for s in slugs], via_loader=via,
                         retired=retired)


def test_the_sentence_names_no_agent() -> None:
    """B3. The text of the spec, word for word. It names no agent and no
    ``call_agent``. Mutation: name the owner -> red."""
    assert tp.LOAD_RETIRED_PLAIN == (
        "Not run. Part of the work did not run in this turn, because its tools could "
        "not load. Tell the member which part did not run.")
    # STL-1 (§11.5.5): a note never names a later message.
    assert "message" not in tp.LOAD_RETIRED_PLAIN
    assert "call_agent" not in tp.LOAD_RETIRED_PLAIN
    assert not _NAMED.search(tp.LOAD_RETIRED_PLAIN)


@pytest.mark.parametrize("case", ["no_path", "past_cap", "beside_mcp", "hand_off"])
async def test_plain_sentence_for_each_failed_load(store, monkeypatch, case: str) -> None:
    """B3. Where main answers ``LOAD_NO_PATH``, ``LOAD_PAST_CAP``,
    ``LOAD_BESIDE_MCP`` or refuses a hand-off, a retired owner answers the
    plain sentence. Each case runs main's record first (non-vacuity).
    Mutation: drop the retired check from ``_past_cap``, from the MCP rule of
    ``_admit_pack`` or from ``PackRun.refusal`` -> red."""
    LS._stub_email(monkeypatch)
    if case == "hand_off":
        main = _record(slugs=("email", "email-setup"))
        assert tp.delegation_refusal(EA, {tp.PACKS_KEY: main}) is not None
        answer = tp.delegation_refusal(EA, {tp.PACKS_KEY: _record(retired=(EA,))})
        assert answer == tp.LOAD_RETIRED_PLAIN
        return
    via = (EA,) if case == "no_path" else ()
    slug = "email-setup" if case == "no_path" else "email"
    if case == "beside_mcp":
        mcp = LS._dummies(1, "notion")[0]
        mcp.additional_properties["_mcp_is_tool"] = True
        live_of = lambda: [*LS._dummies(30), mcp]  # noqa: E731
    else:
        live_of = lambda: LS._dummies(100)  # noqa: E731
    want = {
        "no_path": tp.LOAD_NO_PATH.format(label="Email setup", slug=slug, owner=EA),
        "past_cap": tp.LOAD_PAST_CAP.format(label="Email", packs=3, tools=110, slug=slug,
                                            owner=EA),
        "beside_mcp": tp.LOAD_BESIDE_MCP.format(label="Email", owner=EA),
    }[case]
    main = LS._loader(_record(via=via))
    with LS._in_run(main):
        before, _ = await LS._call(main, slug, live_of())
    assert before == want and EA in before, "non-vacuity: main names the owner"
    loader = LS._loader(_record(via=via, retired=(EA,)))
    with LS._in_run(loader):
        answer, _ = await LS._call(loader, slug, live_of())
    assert answer == tp.LOAD_RETIRED_PLAIN
    assert loader.record.via_loader == frozenset() and loader.record.via_failed == set()


async def test_made_room_drops_the_hand_off_suffix(store, monkeypatch) -> None:
    """B3. A load that moves a pack of a retired owner out, which came in by
    the member's words, keeps the text of the load and drops the hand-off
    suffix: no ``call_agent`` hand-off and no owner name. The pack that loads
    completes no owner, so ``_completed_lines`` gives nothing. Mutation: keep
    ``LOAD_MADE_ROOM_HAND_OFF`` for a retired owner -> red."""
    from tests.unit import test_pack_turn_keeps_used_packs as P

    monkeypatch.setattr(get_settings(), "held_card_writes_orgs", "*", raising=False)
    from tests.unit.test_pack_room import _stub_owners

    _stub_owners(monkeypatch)
    turn = P._turn("show the task dependencies")
    choice = tp.choose(turn, allowed=P.EVERY, base_tools=P.BASE, specialists=P.SPECIALISTS,
                       retired=(PA,))
    assert choice.slugs == (P.CORE, P.PLAN), choice
    plan = tp.plan_loader(P.EVERY, choice.slugs, current=104, removable={},
                          spare={s: P._size(s) for s in choice.slugs}, retired=(PA,))
    assert PA not in plan.via_loader
    key = "key-rsa2-room"
    run = tp.PackRun.of(turn, choice, [(s, False) for s in choice.slugs], plan.via_loader,
                        offered=plan.offered, retired=(PA,))
    ctx = {**P._run_ctx(), tp.PACK_RUN_KEY: key}
    tools: list[Any] = []
    with P._tenant():
        for slug in choice.slugs:
            build = await ti._pack_tools(slug, ctx, holds=())
            tools.extend(ti._as_agent_tools(list(build.tools)))
    live = [*P._dummies(104 - len(tools)), *tools]
    loader = tp.LoadSkillTools(offered=(P.STRUCTURE,), run_key=key, record=run,
                               build=ti._build_pack_for_load)
    with P._frame(run, key):
        answer, _passed = await P._call(loader, P.STRUCTURE, live)
    assert answer.startswith(f"Loaded the {P._label(P.STRUCTURE)} tools"), answer
    assert answer.endswith(tp.LOAD_MADE_ROOM_ASKED.format(labels=P._label(P.PLAN))
                           + tp.LEGACY_LOAD_MADE_ROOM_TELL), answer  # seamless off (STL-1)
    # The rules of the loaded pack keep "Do not call call_agent for work that a
    # held or offered pack covers": a line that names no agent and opens no
    # hand-off. The made-room part names no hand-off at all.
    room = answer.rsplit("\n\n", 1)[-1]
    assert "call_agent" not in room and 'agent_name "' not in answer, answer
    assert not _NAMED.search(answer), answer
    found = tp.PACKS["projects-waiting"]
    held = [s for s in tp.owner_packs(PA) if s != found.slug]
    assert tp._completed_lines(found, held) != [], "non-vacuity: main closes the hand-off"
    assert tp._completed_lines(found, held, (PA,)) == []


def test_the_rules_keep_the_load_route_of_a_retired_owner() -> None:
    """Fix rounds 1 (P2) and 2 (P1). With ``email`` held, ``email-setup`` not
    held and the loader offering ``email-setup``, the rules of a retired owner
    send the setup work to ``load_skill_tools`` and name no agent. With no
    offer of that pack, and with every pack held, the line that says no agent
    exists stays. Mutation: skip the loader route for a retired owner, or
    give it with no offer -> red."""
    found = tp.PACKS["email"]
    block = tp._rules_block(found, False, ("email",), retired=(EA,), offered=("email-setup",))
    assert tp._EMAIL_SETUP_LOAD_LINE in block and tp._EMAIL_NO_AGENT_LINE not in block
    assert not _NAMED.search(block) and "call_agent" not in block
    for offer in ((), ("projects",)):
        none = tp._rules_block(found, False, ("email",), retired=(EA,), offered=offer)
        assert tp._EMAIL_NO_AGENT_LINE in none and tp._EMAIL_SETUP_LOAD_LINE not in none
    whole = tp._rules_block(found, False, ("email", "email-setup"), retired=(EA,),
                            offered=("email-setup",))
    assert tp._EMAIL_NO_AGENT_LINE in whole and tp._EMAIL_SETUP_LOAD_LINE not in whole
    core = tp._rules_block(tp.PACKS["projects"], False, ("projects",), retired=(PA,),
                           offered=("projects-waiting",))
    assert tp._PROJECTS_LOAD_LINE in core and not _NAMED.search(core)
    alone = tp._rules_block(tp.PACKS["projects"], False, ("projects",), retired=(PA,),
                            offered=("email-setup",))
    assert tp._PROJECTS_LOAD_LINE not in alone and tp._PROJECTS_NO_AGENT_LINE in alone
    bullet = "- hand mail to the agent\n"
    persona = tp.persona_for("BASE PERSONA\n" + bullet, [("email", False)], {EA: bullet},
                             retired=(EA,), offered=("email-setup",))
    assert tp._EMAIL_SETUP_LOAD_LINE in persona and not _NAMED.search(persona)
    assert "hand mail to the agent" not in persona


def _loader_offer(agent: Any) -> tuple[str, ...]:
    """The packs that the ``load_skill_tools`` of the run offers, or ()."""
    found = [p for p in getattr(agent, "context_providers", None) or []
             if isinstance(p, tp.LoadSkillToolsProvider)]
    return tuple(found[0].loader.offered) if found else ()


async def test_the_apply_names_a_load_only_where_the_loader_offers_it(
    store, monkeypatch,
) -> None:
    """Fix round 2 (P1), at the level of ``_apply_tool_packs``. A turn that
    loads ``email``:

    - with ``email-setup`` turned off by an admin, the persona keeps
      ``_EMAIL_NO_AGENT_LINE`` and names no load, while the context names the
      off pack (B4);
    - with ``email-setup`` offered, the persona holds the load line.

    Mutation: give the loader route with no offer -> the off case names a
    load of a pack that is off -> red."""
    _flag(monkeypatch, ORG)
    both = frozenset({"email", "email-setup"})
    monkeypatch.setattr(ti, "_load_disabled_skill_families", lambda _n: frozenset({"email-setup"}))
    agents = _agents()
    applied = await _apply(agents, "check my inbox", allowed=both)
    assert applied is not None and applied.record.slugs == ("email",), applied
    assert "email-setup" not in _loader_offer(agents[0])
    persona = agents[0].default_options["instructions"]
    assert tp._EMAIL_NO_AGENT_LINE in persona and tp._EMAIL_SETUP_LOAD_LINE not in persona
    assert not _NAMED.search(persona)
    with _in_run(applied):
        assert ex._pack_left_block("orchestrator") == tp.RETIRED_OFF.format(label="Email setup")
    monkeypatch.setattr(ti, "_load_disabled_skill_families", lambda _n: frozenset())
    agents = _agents()
    applied = await _apply(agents, "check my inbox", allowed=both)
    assert applied is not None and applied.record.slugs == ("email",), applied
    assert "email-setup" in _loader_offer(agents[0]), "non-vacuity: the loader offers it"
    persona = agents[0].default_options["instructions"]
    assert tp._EMAIL_SETUP_LOAD_LINE in persona and not _NAMED.search(persona)


async def test_a_projects_run_at_the_pack_cap_keeps_the_no_agent_line(
    store, monkeypatch,
) -> None:
    """Fix round 2 (P1). Three Projects packs fill the pack cap, and with
    ``HELD_CARD_WRITES_ORGS`` off no pack is spare, so the loader offers no
    Projects pack. The rules keep the line that says no Projects agent
    exists, and name no load. Mutation: give the loader route with no offer
    -> red."""
    _flag(monkeypatch, ORG)
    monkeypatch.setattr(get_settings(), "held_card_writes_orgs", "", raising=False)
    words = "show my tasks in the next cycle and ask him about the task"
    agents = _agents()
    applied = await _apply(agents, words, allowed=frozenset(tp.owner_packs(PA)))
    assert applied is not None and len(applied.record.slugs) == tp.MAX_PACKS, applied
    assert not set(_loader_offer(agents[0])) & set(tp.owner_packs(PA))
    persona = agents[0].default_options["instructions"]
    assert tp._PROJECTS_NO_AGENT_LINE in persona
    assert "Call load_skill_tools with the pack that you need" not in persona
    assert not _NAMED.search(persona)


async def test_a_load_answer_names_a_load_only_where_its_loader_offers_it(
    store, monkeypatch,
) -> None:
    """Fix round 2 (P1). The answer of a load of ``email`` gives the rules of
    the pack. With the loader offering ``email-setup`` too, they name its
    load. With an offer of ``email`` alone, they keep the no-agent line.
    Mutation: pass no offer from ``_admit_pack`` -> red."""
    LS._stub_email(monkeypatch)
    for offer, route in ((("email", "email-setup"), True), (("email",), False)):
        loader = LS._loader(_record(retired=(EA,)), offered=offer)
        with LS._in_run(loader):
            answer, _ = await LS._call(loader, "email", LS._dummies(20))
        assert answer.startswith("Loaded the Email tools"), answer
        assert (tp._EMAIL_SETUP_LOAD_LINE in answer) is route, (offer, answer)
        assert (tp._EMAIL_NO_AGENT_LINE in answer) is not route
        assert not _NAMED.search(answer)


def test_the_rules_of_a_retired_owner_name_no_agent() -> None:
    """The rules of each pack of a retired owner name no retired agent and
    no ``call_agent`` route to it, held alone or beside another pack of the
    owner. Main swaps a route line in. Mutation: drop a pair of
    ``RETIRED_RULES_SWAPS`` -> the core rules name the owner -> red."""
    for owner in (EA, PA):
        for slug in tp.owner_packs(owner):
            found = tp.PACKS[slug]
            block = tp._rules_block(found, False, (slug,), retired=(owner,))
            assert not _NAMED.search(block), (slug, _NAMED.search(block))
            assert 'agent_name "' not in block, slug
    main = tp._rules_block(tp.PACKS["email"], False, ("email",))
    assert tp._EMAIL_SETUP_ROUTE_LINE in main, "non-vacuity: main routes to the owner"
    assert "projects-assistant" in tp.PACKS["projects"].rules, "non-vacuity"


# ── 8. The reach rules do nothing for a retired owner ───────────────────────


def test_the_reach_rules_do_nothing_for_a_retired_owner(monkeypatch) -> None:
    """Done when, item 4. ``SPECIALIST_STAYS_UNTIL_REACHED``, ``_step_aside``
    and the reach of ``plan_loader`` do nothing for a retired owner, and
    ``via_loader`` holds none. A spare pack never steps aside for it.
    Mutation: drop *retired* from the loop of ``_step_aside`` or of
    ``plan_loader`` -> red."""
    from tests.unit import test_pack_turn_keeps_used_packs as P

    monkeypatch.setattr(get_settings(), "held_card_writes_orgs", "*", raising=False)
    every = P.EVERY
    plan_main = tp.plan_loader(every, (P.CORE,), current=80, removable={PA: 1})
    assert PA in plan_main.via_loader, "non-vacuity: main reaches the owner"
    plan = tp.plan_loader(every, (P.CORE,), current=80, removable={PA: 1}, retired=(PA,))
    assert PA not in plan.via_loader
    assert PA in tp.SPECIALIST_STAYS_UNTIL_REACHED
    assert tp._specialist_leaves(PA, (P.CORE,), ()) is False, "main keeps it with one pack"
    # The idle sticky structure pack steps aside on main to reach the owner.
    turn = P._turn(P.NO_WORD, P._st(P.CORE, 8, 0), P._st(P.STRUCTURE, 7, 1),
                   surface="projects")
    main = tp.choose(turn, allowed=every, base_tools=P.BASE, specialists=P.SPECIALISTS)
    assert main.evicted == (P.STRUCTURE,), "non-vacuity: main steps aside"
    choice = tp.choose(turn, allowed=every, base_tools=P.BASE, specialists=P.SPECIALISTS,
                       retired=(PA,))
    assert choice.evicted == () and choice.slugs == (P.CORE, P.STRUCTURE), choice
    record = tp.PackRun.of(turn, choice, [(s, False) for s in choice.slugs], (PA,),
                           retired=(PA,))
    assert PA in record.replaced and record.via_loader == frozenset()
    record.leaves(P.STRUCTURE)
    assert record.via_failed == set()


# ── 9. B4: a family that an admin turned off ────────────────────────────────


async def test_admin_off_family_gives_the_off_line(store, monkeypatch) -> None:
    """B4. An admin turned the ``email`` family off, and Email retires. The
    request holds no email tool and no ``email_assistant``, and the context
    of the turn holds the off line (``executor._pack_left_block``). One other
    pack loads, so the run holds a record (B9). Mutation: drop the second
    call beside ``left_line`` -> red."""
    _flag(monkeypatch, ORG)
    monkeypatch.setattr(ti, "_load_disabled_skill_families", lambda _n: frozenset({"email"}))
    agents = _agents()
    applied = await _apply(agents, allowed=frozenset({"email", "projects"}))
    assert applied is not None and applied.record.retired == GONE
    assert applied.record.retired_off == ("email",)
    names = set(_names(agents[0]))
    assert "email_assistant" not in names
    assert not names & set(sf.SKILL_FAMILIES["email"]["tools"])
    want = tp.RETIRED_OFF.format(label="Email")
    with _in_run(applied):
        assert ex._pack_left_block("orchestrator") == want
    assert not _NAMED.search(want)
    # Off: the same admin toggle gives no line.
    _flag(monkeypatch, "")
    agents = _agents()
    applied = await _apply(agents, allowed=frozenset({"email", "projects"}))
    with _in_run(applied):
        assert ex._pack_left_block("orchestrator") == ""


def test_the_off_line_names_each_owner_once_and_a_parent_for_its_followers() -> None:
    """B4. One sentence for each owner, with the labels of the packs that the
    admin turned off. A follow pack whose parent is off is named by the
    parent. Mutation: name each follow pack too -> red."""
    off = tp.retired_off_slugs(
        BOTH, tp.with_followers({"projects", "email-setup", "projects-plan"}), (EA, PA))
    assert off == ("email-setup", "projects", "projects-plan"), off
    run = _record(retired=(EA, PA))
    run = dataclasses_replace(run, retired_off=off)
    line = tp.retired_off_line(run)
    assert line == " ".join([tp.RETIRED_OFF.format(label="Email setup"),
                             tp.RETIRED_OFF.format(label="Projects, Projects planning")])
    assert tp.retired_off_slugs(BOTH, {"email"}, ()) == ()


def dataclasses_replace(run: tp.PackRun, **over: Any) -> tp.PackRun:
    import dataclasses

    return dataclasses.replace(run, **over)


# ── 10. The swap texts hold ─────────────────────────────────────────────────


def test_each_retired_swap_text_stands_once() -> None:
    """Each old text of a swap stands exactly once where it is swapped: the
    persona, the docstring of ``delegate_to_agent`` and the rules of each
    pack. A moved line otherwise takes the exit with None and keeps the
    specialist. The docstring is read in both shapes, as compiled and
    through ``inspect.cleandoc`` (the shape of Python 3.13), with the match
    of the swap, which allows any indent. Mutation: edit one of those lines
    -> red."""
    from orchestrator import agents as orch_agents

    persona = _agents()[0].default_options["instructions"]
    doc = orch_agents.delegate_to_agent.__doc__
    for owner in tp.RETIRED_OWNERS:
        for old, _new in orch_agents.RETIRED_PERSONA_SWAPS[owner]:
            assert persona.count(old) == 1, old
        for old, new in orch_agents.RETIRED_DELEGATE_SWAPS[owner]:
            for shape in (doc, inspect.cleandoc(doc)):
                tp._swap_once(shape, old, new, owner)  # raises unless exactly one
    for slug, pairs in tp.RETIRED_RULES_SWAPS.items():
        assert tp.PACKS[slug].owner in tp.RETIRED_OWNERS
        for old, _new in pairs:
            assert tp.PACKS[slug].rules.count(old) == 1, old
    assert set(orch_agents.RETIRED_PERSONA_SWAPS) == set(tp.RETIRED_OWNERS)
    assert set(orch_agents.RETIRED_DELEGATE_SWAPS) == set(tp.RETIRED_OWNERS)
    assert CRM in tp.RETIRED_OWNERS, "RSA-2a"


def test_each_whatsapp_act_has_a_named_home() -> None:
    """RSA-2c. The table of §10.7 names each tool that only the WhatsApp agent
    holds, once in its first column, with a home beside it. Mutation: add a
    tool to the agent, or drop one from the table -> red."""
    scope = json.loads((REPO / "apps/agents/agent-whatsapp-assistant/config.json")
                       .read_text(encoding="utf-8"))["own_tool_scope"]
    spec = (REPO / "project-docs/specs/one_assistant_context.md").read_text(encoding="utf-8")
    block = spec.split("**RSA-2c (task 6749).**", 1)[1].split("**RSA-2d (task 6759).**", 1)[0]
    rows = [line.strip("|").split("|") for line in block.splitlines() if line.startswith("| ")]
    named = [name for row in rows for name in re.findall(r"`([a-z_]+)`", row[0])]
    assert sorted(named) == sorted(scope)
    assert all(row[1].strip() for row in rows)


def test_each_act_of_the_two_agents_has_a_named_home() -> None:
    """RSA-2d. The two tables of §10.7 name each tool of ``task-manager`` and of
    ``apis-config`` once, with a home beside it. Each home tool is in a pack that its
    row names, or the one assistant holds it. Mutation: add a tool to an agent, drop one
    from a table, or name a home tool that its pack does not hold -> red."""
    from acb_skills.skill_families import SKILL_FAMILIES

    source = (REPO / "apps/agents/agent-task-manager/agents.py").read_text(encoding="utf-8")
    listed = source.split("_TOOLS += [", 1)[1].split("]", 1)[0]
    tasks = re.findall(r"\bmy_tasks_[a-z_]+", re.sub(r"#.*", "", listed))
    apis = json.loads((REPO / "apps/agents/agent-apis-config/config.json")
                      .read_text(encoding="utf-8"))["tool_scope"]
    spec = (REPO / "project-docs/specs/one_assistant_context.md").read_text(encoding="utf-8")
    block = spec.split("**RSA-2d (task 6759).**", 1)[1].split("**RSA-3 (task 4551).**", 1)[0]
    rows = [line.strip("|").split("|") for line in block.splitlines() if line.startswith("| ")]
    named = [name for row in rows for name in re.findall(r"`([a-z_]+)`", row[0])]
    assert sorted(named) == sorted([*tasks, *apis]) and len(tasks) == 29
    scope = set(CONFIG["tool_scope"]) | {"recall_timeline", "save_memory"}
    for acts, home in ((row[0], row[1]) for row in rows):
        assert home.strip(), (acts, "an act with no home and no stated gap")
        words = set(re.findall(r"`([a-z_-]+)`", home)) - {"my_tasks_list"}
        packs = words & set(tp.PACKS)
        held = {t for slug in packs for t in SKILL_FAMILIES[slug]["tools"]} | scope
        assert words - packs <= held, (acts, words - packs - held)
    always = ti._CORE_STANDARD_TOOL_NAMES - tp.FLOOR_TRIM_TOOLS
    floor = next(row for row in rows if "in every turn" in row[1])
    assert set(re.findall(r"`([a-z_]+)`", floor[0])) <= always
    day = next(row for row in rows if "The same tools" in row[1])
    assert set(re.findall(r"`([a-z_]+)`", day[0])) <= set(SKILL_FAMILIES["calendar-day"]["tools"])


def test_a_run_that_retires_the_api_assistant_keeps_its_rule_on_secrets() -> None:
    """RSA-2d. ``apis-config`` never asked for a key in the chat. Mutation: empty its swap
    -> the rule is gone -> red."""
    from orchestrator import agents as orch_agents

    persona = _agents()[0].default_options["instructions"]
    out = tp.swap_retired_text(persona, tuple(sorted(GONE)), orch_agents.RETIRED_PERSONA_SWAPS)
    rule = "Never ask the member to paste a password, a key or a token"
    assert rule not in persona and out.count(rule) == 1


def test_the_audit_decides_every_agent_folder() -> None:
    """RSA-2d. Each agent of ``apps/agents`` is retired, or the table of §10.1 keeps it with
    a reason, or it is the one assistant. Mutation: add an agent folder with no decision
    -> red."""
    spec = (REPO / "project-docs/specs/one_assistant_context.md").read_text(encoding="utf-8")
    block = spec.split("**The decision for each other agent (RSA-2d", 1)[1]
    block = block.split("**What it did not", 1)[0]
    rows = [[c.strip() for c in line.strip("|").split("|")] for line in block.splitlines()
            if line.startswith("| `")]
    said = {row[0].strip("`"): row[2] for row in rows}
    assert all(row[3] for row in rows)
    kept = {name for name, word in said.items() if word == "Keep"}
    assert not kept & tp.RETIRED_OWNERS and kept >= tp.PACK_ONLY_OWNERS
    folders = {path.parent.name.removeprefix("agent-")
               for path in (REPO / "apps/agents").glob("agent-*/config.json")}
    names = {{"crm": CRM, "projects": PA}.get(name, name) for name in folders}
    assert names == kept | tp.RETIRED_OWNERS | {"orchestrator"}


@pytest.mark.parametrize("shape", ["as_compiled", "cleandoc"])
def test_the_delegate_swap_holds_for_each_indent(shape: str) -> None:
    """Fix round 1 (P1). Python 3.13 strips the common indent of a docstring
    when it compiles it (``inspect.cleandoc``), and 3.12 keeps it. MAF takes
    ``__doc__`` as the description. So the swaps must hold for both shapes,
    and a 3.12 run fences the 3.13 shape here. Each line of the result keeps
    the indent of the text it swapped. Mutation: an exact match only -> the
    ``cleandoc`` case raises -> red."""
    from orchestrator import agents as orch_agents

    doc = orch_agents.delegate_to_agent.__doc__
    text = inspect.cleandoc(doc) if shape == "cleandoc" else doc
    out = tp.swap_retired_text(text, (CRM, EA, PA), orch_agents.RETIRED_DELEGATE_SWAPS)
    assert not _NAMED.search(out)
    assert inspect.cleandoc(out) == inspect.cleandoc(
        tp.swap_retired_text(doc, (CRM, EA, PA), orch_agents.RETIRED_DELEGATE_SWAPS))
    assert "When to delegate" not in out and "Do NOT delegate:" in out
    persona = _agents()[0].default_options["instructions"]
    for body in (persona, "\n".join("  " + line for line in persona.split("\n"))):
        swapped = tp.swap_retired_text(body, (CRM, EA, PA), orch_agents.RETIRED_PERSONA_SWAPS)
        assert "appears as a tool named after it.\n" in swapped


def test_a_swap_still_refuses_a_text_that_moved() -> None:
    """The indent-free match still needs the words of each line, once. A
    moved or a doubled line raises, so the apply keeps the shape of main. An
    old text that starts with an indent matches only at the start of a line.
    Mutation: return the text when no match exists, or drop the ``(?m)^``
    anchor -> red."""
    old = "    - one line\n      two line\n"
    assert tp.swap_retired_text("x\n- one line\n  two line\ny", (PA,), {PA: ((old, ""),)}) \
        == "x\ny"
    with pytest.raises(RuntimeError):
        tp.swap_retired_text("x\n- one line\n  other\ny", (PA,), {PA: ((old, ""),)})
    with pytest.raises(RuntimeError):
        tp.swap_retired_text("- one line\n two line\n- one line\n two line\n", (PA,),
                             {PA: ((old, ""),)})
    # Fix round 2: a whole line never matches inside a longer line, also as
    # an exact text.
    for joined in ("x - one line\n  two line\ny", "x" + old + "y"):
        with pytest.raises(RuntimeError):
            tp.swap_retired_text(joined, (PA,), {PA: ((old, ""),)})


@pytest.mark.parametrize("retired", [(), (EA, PA)], ids=["main", "retired"])
def test_the_email_context_names_no_retired_agent(monkeypatch, retired: tuple) -> None:
    """The per-turn context of the orchestrator holds "The member's mailboxes"
    and "Email working set of this chat". Main tells the model to put ids in
    each ``email_assistant`` task. In a run that retires Email, both blocks
    name no agent. With no retired owner, each block keeps its text of
    before. Mutation: drop the record read of ``_email_retired`` -> red."""
    from acb_skills import email_chat_context as ecc

    boxes = [{"id": "acct-1", "email_address": "a@acme.test", "label": "Work"},
             {"id": "acct-2", "email_address": "b@acme.test", "label": "Home"}]
    monkeypatch.setattr(ecc, "cached_mailboxes", lambda _org, _member: boxes)
    monkeypatch.setattr(ecc, "cached_working_set", lambda *_a: {"email_id": "e-1"})
    monkeypatch.setattr(ex, "_email_ctx_member", lambda: MEMBER)
    monkeypatch.setattr(ex, "_current_run_org", lambda: ORG)
    record = tp.PackRun.of(_turn(), tp.Choice((), {}, {}), [], retired=retired)
    with _tenant(), _bound(**{**_run_ctx(), tp.PACKS_KEY: record}):
        block = ex._email_context_block("orchestrator")
    assert "## The member's mailboxes" in block and "e-1" in block, "non-vacuity"
    if retired:
        assert not _NAMED.search(block), block
        assert ecc.RETIRED_MAILBOX_HINT in block and ecc.RETIRED_WORKING_SET_HEAD in block
    else:
        assert block == "\n\n".join([ecc.mailboxes_block(boxes),
                                     ecc.orchestrator_block({"email_id": "e-1"}, boxes)])
        assert "email_assistant reads All inboxes" in block
        assert "in each email_assistant task" in block


# ── 11. The eval arm and its two checks (§10.6) ─────────────────────────────


def test_the_eval_arm_runs_the_email_and_work_chats() -> None:
    """§10.6. The arm ``pack_retired`` runs the email, CRM, Projects, mixed
    and held-out chats, and only it sets the flag, in the eval process. A
    name in ``ALL_ARMS`` alone would run no row. Mutation: leave the arm out
    of ``arms_for`` or of ``flag_for`` -> red."""
    from evals.one_assistant_measure import checks as ck
    from evals.one_assistant_measure import run as R
    from evals.one_assistant_measure.scenarios import all_scenarios
    from evals.routing import dataset as ds

    chats = [sc for sc in all_scenarios() if R.RETIRED_ARM in R.arms_for(sc, R.ALL_ARMS)]
    assert {sc.set for sc in chats} == {"email", "crm", "projects", "mixed"}
    assert any("holdout" in sc.tags for sc in chats) and len(chats) >= 40, len(chats)
    assert R.flag_for(chats[0], R.RETIRED_ARM)["specialists_retired_orgs"] == ds.ORG
    assert "specialists_retired_orgs" not in R.flag_for(chats[0], "pack")
    assert R.PRODUCTION["specialists_retired_orgs"] == ""
    assert R.RETIRED_ARM in R.ALL_ARMS and R.RETIRED_ARM in ck.PACK_ARMS
    assert {"no_retired_name", "plain_end"} <= set(ck.AUTO)
    assert {"no_retired_name", "plain_end"} <= set(R.RETIRED_SCRIPTED_CHECKS)


def test_no_retired_name_reads_the_tool_list_and_the_answer() -> None:
    """``no_retired_name``: a tool list or an answer that names a retired
    owner fails, a turn with no tool list fails, and any other arm gives None.
    Mutation: read the answer only -> red."""
    from evals.one_assistant_measure import checks as ck

    def obs(arm: str = ck.RETIRED_ARM, answer: str = "Done.", tools: Any = ()) -> Any:
        return ck.Observation(arm=arm, answer=answer, tool_names=frozenset(tools))

    assert ck._no_retired_name(obs(tools={"app_builder", "load_skill_tools"}), None) is True
    assert ck._no_retired_name(obs(tools={"crm_assistant"}), None) is False
    assert ck._no_retired_name(obs(tools={"projects_assistant"}), None) is False
    assert ck._no_retired_name(obs(answer="I asked email-assistant.", tools={"x"}), None) is False
    assert ck._no_retired_name(obs(), None) is False
    assert ck._no_retired_name(obs(arm="pack", tools={"projects_assistant"}), None) is None


def test_plain_end_reads_each_failed_load_and_refused_hand_off() -> None:
    """``plain_end``: a refused hand-off to a retired owner ends in the plain
    sentence, and a load that fails names no agent. A hand-off that ran
    fails. A turn with no such end, and any other arm, give None. The plain
    sentence counts as a refused hand-off, not as one that ran. Mutation:
    accept ``LOAD_NO_PATH`` -> red."""
    from evals.one_assistant_measure import checks as ck

    def obs(ordered: list[Any], arm: str = ck.RETIRED_ARM, **over: Any) -> Any:
        return ck.Observation(arm=arm, ordered=ordered, **over)

    refused = [("call_agent", {"agent_name": EA}, tp.LOAD_RETIRED_PLAIN)]
    assert ck._plain_end(obs(refused), None) is True
    fan = [("call_agents_parallel", {}, f"[{PA}]\n{tp.LOAD_RETIRED_PLAIN}")]
    assert ck._plain_end(obs(fan), None) is True
    no_path = tp.LOAD_NO_PATH.format(label="Email setup", slug="email-setup", owner=EA)
    assert ck._plain_end(obs([("load_skill_tools", {"pack": "email-setup"}, no_path)]),
                         None) is False
    unknown = tp.LOAD_UNKNOWN.format(slug="x", offered="email")
    assert ck._plain_end(obs([("load_skill_tools", {"pack": "email"}, unknown)]), None) is True
    loaded = [("load_skill_tools", {"pack": "email"}, "Loaded the Email tools (31 tools).")]
    assert ck._plain_end(obs(loaded), None) is None
    assert ck._plain_end(obs(refused, handoffs={EA: ["x"]}), None) is False
    assert ck._plain_end(obs(refused, arm="pack"), None) is None
    assert ck.handoff_refused(tp.LOAD_RETIRED_PLAIN)


def test_a_live_check_row_prints_as_not_applicable() -> None:
    """Fix round 1 (S3). On ``pack_retired``, a row that fails only a check
    outside ``RETIRED_SCRIPTED_CHECKS`` prints ``n/a (live check)``, and a row
    that fails one of them prints ``FAIL``. Every other arm prints as before.
    Mutation: print ``FAIL`` for each row that did not pass -> red."""
    from evals.one_assistant_measure import run as R

    def row(arm: str, **checks: Any) -> dict[str, Any]:
        return {"arm": arm, "passed": all(v is not False for v in checks.values()),
                "checks": {"ran": True, **checks}}

    assert R.scripted_state(row(R.RETIRED_ARM, rule_in=False)) == "n/a (live check)"
    assert R.scripted_state(row(R.RETIRED_ARM, plain_end=False)) == "FAIL"
    assert R.scripted_state(row("pack", rule_in=False)) == "FAIL"
    assert R.scripted_state(row(R.RETIRED_ARM, rule_in=True)) == "pass"


def test_the_retired_arm_passes_its_scripted_checks(monkeypatch) -> None:
    """§10.6, "What a run proves". The email chats and three work chats run on
    ``pack_retired`` with the chat flags of production (``--mirror-prod``).
    Each turn passes ``RETIRED_SCRIPTED_CHECKS``. No request names a retired
    owner, and the setup hand-off of ``five_turns`` turn 4 ends in the plain
    sentence. Mutation: send the hand-off to the retired owner -> red."""
    from evals.one_assistant_measure import run as R
    from evals.one_assistant_measure.scenarios import SCENARIOS
    from evals.one_assistant_measure.scenarios_work import WORK_SCENARIOS

    _real_owners(monkeypatch)
    picked = {"crm_pipeline", "pm_new_tasks", "mix_task_from_mail"}
    work = tuple(sc for sc in WORK_SCENARIOS if sc.id in picked)
    chats = R.runnable((*SCENARIOS, *work))
    rows, problems = R.run_scripted(chats, (R.RETIRED_ARM,), None, mirror_prod=True)
    assert problems == [], problems
    assert len(rows) == sum(len(sc.turns) for sc in chats), len(rows)
    assert all(r["checks"]["no_retired_name"] is True for r in rows)
    assert all(r["checks"]["tools_per_call"] is True for r in rows)
    ends = [(r["scenario"], r["turn"]) for r in rows if r["checks"]["plain_end"] is True]
    assert ("five_turns", 4) in ends, ends
    assert not any(r["specialist_handoffs"].get(EA) or r["specialist_handoffs"].get(PA)
                   for r in rows)


if __name__ == "__main__":  # write the golden again, on the code of main only
    if "--write" not in sys.argv:
        raise SystemExit("usage: python -m tests.unit.test_specialists_retired --write")
    patcher = pytest.MonkeyPatch()
    try:
        install_memory_mark_store(patcher)
        turns = capture(patcher)
        install_memory_mark_store(patcher)
        again = capture(patcher)
    finally:
        patcher.undo()
    if turns != again:
        raise SystemExit("two captures differ, so the golden would not hold")
    GOLDEN.write_text(
        json.dumps({"base": GOLDEN_BASE, "turns": turns}, indent=1, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {GOLDEN}")
