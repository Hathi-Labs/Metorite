"""Measure the email tool pack against delegation: ``python -m evals.one_assistant_measure.run``.

WS-67 OA-5 (``project-docs/specs/one_assistant_context.md`` §4 and §5, D116).
Two arms run the same email chats through the REAL orchestrator run of
``evals.routing.harness`` (H-412: one harness):

* ``delegation``: today's code. The orchestrator hands each email task to
  the real email assistant, which runs as a sub-agent.
* ``pack``: the eval fixture of :mod:`.pack`. The orchestrator holds the
  email assistant's own tools and a short rules block, and no delegation.

The email gateway is the one fake (:mod:`.mailbox`). Three modes:

``--scripted`` calls no model and no network, and CI can run it. Each
scenario plays its known-good plan on both arms, and every check must pass.
A scripted run proves the path and the checks, never the model's choice.

``--live`` is a MANUAL run through the Router. It reads ``LITELLM_BASE_URL``
and ``LITELLM_API_KEY`` from the environment, else from
``~/.metorite/secrets/eval.env``, and it never prints the key. Each run
spends credits, so ``--budget-usd`` stops it, and each turn prints the
spend so far. It writes ``--out`` after each chat.

``--report`` prints the tables of ``--out``.

Exit codes: 0 pass (or a live run that finished), 1 a scripted check
failed, 2 the live run cannot start (or ``--compare`` cannot read its files), 3 ``--compare``
says that A does not win (task 3649).
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import re
import statistics
import subprocess
import sys
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from acb_skills import tier_policy

from evals.one_assistant_measure import checks as ck
from evals.one_assistant_measure import checks_2874 as ck_2874
from evals.one_assistant_measure import checks_stl as ck_stl
from evals.one_assistant_measure import compare as cmp
from evals.one_assistant_measure import (
    fanout,
    mcp_fixture,
    mirror,
    pack,
    scenarios_2874,
    spend,
    splits,
)
from evals.one_assistant_measure import mailbox as mb
from evals.one_assistant_measure import workgateway as wg
from evals.one_assistant_measure.scenarios import SCENARIOS, Scenario, all_scenarios
from evals.routing import dataset as ds
from evals.routing import harness as harness_mod
from evals.routing.harness import (
    ORCHESTRATOR,
    ModelCall,
    ReplyModel,
    RoutingHarness,
    RunRecord,
    text_turn,
    tool_turn,
)
from tests.unit._egress_mark_store import install_memory_mark_store

HERE = Path(__file__).resolve().parent
EXIT_PASS, EXIT_FAIL, EXIT_NO_GO = 0, 1, 2
OWNER_SPEND_CEILING_USD = spend.OWNER_SPEND_CEILING_USD
#: ``--compare``: A does not win on the rule of :mod:`.compare` (task 3649).
EXIT_LOSS = cmp.EXIT_LOSS
ARMS = ("delegation", "pack")
#: The third arm of the spec (OA-8e): the packs with ``spawn_subagents`` on
#: (OA-9b). It sets ``SPAWN_SUBAGENTS_ORGS`` for the eval org, in the eval
#: process only. The fan-out chats run on it and on ``pack``.
SPAWN_ARM = ck.SPAWN_ARM
#: TS-5a. The fourth arm: the packs with ``TOOL_SEARCH_ORGS`` on, where the model
#: finds a tool with ``find_tools``. It is listed, and it runs only when the
#: settings hold ``tool_search_orgs`` (:func:`search_built`). The Studio chats and
#: the plans of TS-5b run on it.
SEARCH_ARM = ck.SEARCH_ARM
#: RSA-2 (``one_assistant_context.md`` §10.6). The fifth arm: the ``pack`` arm
#: with ``SPECIALISTS_RETIRED_ORGS`` set to the eval org, in the eval process
#: only. The email, CRM, Projects, mixed and held-out chats run on it. It is a
#: flip gate, not a build gate: a scripted run proves the tool-list checks and
#: the sentence checks only (:data:`RETIRED_SCRIPTED_CHECKS`).
RETIRED_ARM = ck.RETIRED_ARM
#: STL-8. The packs with ``SEAMLESS_TOOLS_ORGS`` on for the eval org. The ``stl_*`` chats run on it
#: and on ``pack``. A live run leaves it out of its default ``--arms`` until STL-8L.
STL_ARM = ck.STL_ARM
ALL_ARMS = (*ARMS, SPAWN_ARM, SEARCH_ARM, RETIRED_ARM, STL_ARM)
DEFAULT_ARMS = tuple(a for a in ALL_ARMS if a != STL_ARM)
PACK_ARMS = ck.PACK_ARMS
#: The packs that the Studio chats turn on, BY NAME. ``tool_packs.owner_packs`` of
#: the Studio owner would add the DARK pack ``studio-workflows`` (the owner turns it
#: on with a ``TOOL_PACKS`` line, ``tool_packs.py`` near ``FOLLOWS``). It stays off.
STUDIO_PACKS = ("studio",)


#: TS-5b. True: the scripted plans that call ``find_tools`` are in (``Plan.find``,
#: :func:`scripted_models`). Set it False and the ``search`` arm prints SKIP again.
#: TS-2a PR 3 added the field ``tool_search_orgs`` first, so the field alone no
#: longer tells that the arm can run.
SEARCH_PLANS = True


#: CSY-3. The set of the connected-systems chats. SCRIPTED ONLY: a live run of it spends
#: money, and the owner has not opened one (:func:`live_refusal`).
MCP_SET = "mcp"


def live_refusal(chosen: tuple[Scenario, ...], wanted: set[str]) -> str:
    """The reason that a live run may not take the MCP chats, or "".

    A live arm for the set is OWNER-GATE (spend). The run keeps the chats out of a live
    run of all chats, and refuses a live run that names one."""
    named = sorted(sc.id for sc in chosen if sc.set == MCP_SET and sc.id in wanted)
    if named:
        return (f"{', '.join(named)}: the connected-systems chats have no live arm "
                "(CSY-3, a live run is OWNER-GATE for spend). Use --scripted.")
    return ""


def _no_live_mcp(sc: Scenario, live: bool) -> None:
    """CSY-3. A live ``run_chat`` of a connected-systems chat raises, also for a caller
    that skips the command line."""
    if live and (refusal := live_refusal((sc,), {sc.id})):
        raise ValueError(refusal)


def search_built() -> bool:
    """True when the plans of TS-5b are in (:data:`SEARCH_PLANS`) and the
    settings hold ``tool_search_orgs``, the flag of TS-2a. Until then the
    ``search`` arm prints SKIP and runs nothing. It reads the settings with
    ``getattr``, so it needs no import of the field."""
    from acb_common import get_settings

    return SEARCH_PLANS and getattr(get_settings(), "tool_search_orgs", None) is not None


def arms_for(sc: Scenario, asked: tuple[str, ...]) -> tuple[str, ...]:
    """The arms that run *sc*: a fan-out chat runs on ``pack`` and ``packs+spawn``
    (delegation holds no spawn tool), a Studio chat on ``pack`` and ``search``
    (``studio-builder`` takes no hand-off), any other chat on ``delegation`` and
    ``pack``. The ``search`` arm drops out when :func:`search_built` is False."""
    if "stl" in sc.tags:
        # STL-8: the baseline and the arm with the seamless flag. Every other chat keeps its pin.
        want = (ARMS[1], STL_ARM)
    elif "t2874" in sc.tags:
        # Task 2874: the chats replay one owner chat on the real packs. The delegation
        # arm has no such chat, and ``resolve_person`` is no tool of a specialist.
        want = (ARMS[1],)
    elif sc.set == "fanout":
        want = (ARMS[1], SPAWN_ARM)
    elif sc.set == "studio":
        want = (ARMS[1], SEARCH_ARM)
    elif sc.set == MCP_SET:
        # CSY-3. The server and the email pack meet only where the chat holds packs.
        want = (ARMS[1],)
    else:
        # RSA-2: the email, CRM, Projects and mixed chats, the held-out ones too.
        want = (*ARMS, RETIRED_ARM)
    return tuple(a for a in want if a in asked and (a != SEARCH_ARM or search_built()))
EA = pack.EA
CRM = pack.CRM
PROJECTS = pack.PROJECTS
#: The settings of production that the measure sets in its own process (OA-7h).
#: They change how the run behaves, so both arms get them. The measure never
#: writes them on a box.
PRODUCTION: dict[str, Any] = {
    "email_held_card_send": True,
    "ai_tier_routing": "orchestrator",
    "ai_reasoning_off_agents": "orchestrator",
    "maf_native_sessions": True,
    "narrowing_agents": "email-assistant",
    # Run 2 of OA-8e (OA-8f): the base trim we would ship. BOTH arms hold it,
    # so the comparison is fair.
    "orchestrator_floor_trim": True,
    # TS-2a PR 3: no arm but ``search`` holds ``find_tools``, also where the
    # .env of a developer sets TOOL_SEARCH_ORGS. The search arm sets it again
    # (:func:`flag_for`), because its flag comes after this one.
    "tool_search_orgs": "",
    # RSA-2: no arm but ``pack_retired`` retires a specialist, also where the
    # .env of a developer sets SPECIALISTS_RETIRED_ORGS (:func:`flag_for`).
    "specialists_retired_orgs": "",
    # STL-8: no arm but ``stl`` has the seamless flag, also where the .env of a developer sets it.
    "seamless_tools_orgs": "",
}


def pack_flag(owners: tuple[str, ...] = (pack.EA,)) -> dict[str, Any]:
    """The real flag of the ``pack`` arm: ``TOOL_PACKS`` and ``TOOL_PACKS_ORGS``.

    EVERY pack of each owner in *owners*, for the eval org only. OA-7i removes
    the specialist tool only when the loader can reach every pack of the owner
    (``tool_packs.plan_loader``). With ``email`` alone, run 2 of 2026-10-28
    kept ``email_assistant`` in the run and handed off mail work in 31 turns.
    The email chats turn on the email owner alone, as before. The CRM,
    Projects and mixed chats turn on all three owners (:func:`owners_of`):
    ``crm-records`` for the CRM assistant, and the four packs of the Projects
    assistant. A pack left out keeps its specialist in the run (OA-8e)."""
    from acb_skills import tool_packs

    slugs = [slug for owner in owners for slug in tool_packs.owner_packs(owner)]
    return {"tool_packs": ",".join(slugs), "tool_packs_orgs": ds.ORG}


def owners_of(sc: Scenario) -> tuple[str, ...]:
    """The owners whose packs the ``pack`` arm turns on for *sc*."""
    return (EA,) if sc.set == "email" else pack.OWNERS


def flag_for(sc: Scenario, arm: str, mirror_prod: bool = False) -> dict[str, Any]:
    """The settings that *arm* adds for *sc*, set in the eval process only.

    The pack arms get the packs of the owners (:func:`pack_flag`). A Studio chat
    adds ``studio`` BY NAME to ``tool_packs`` (:data:`STUDIO_PACKS`) and the org to
    ``studio_orgs``, so the pack builds and the loader offers it. The ``search`` arm
    adds ``tool_search_orgs``. The spawn arm adds ``spawn_subagents_orgs``. The
    ``pack_retired`` arm adds ``specialists_retired_orgs`` (RSA-2)."""
    if arm not in PACK_ARMS:
        return {}
    flag = pack_flag(owners_of(sc))
    if mirror_prod:
        # Task 2874 part 3: the chat flags of production (``prod_flags.json``), set in the
        # eval process only. The arm flags below come after, so the search arm keeps its own.
        flag.update(mirror.settings_for(ds.ORG))
    if sc.set == "studio":
        have = flag["tool_packs"].split(",")
        flag["tool_packs"] = ",".join([*have, *(p for p in STUDIO_PACKS if p not in have)])
        flag["studio_orgs"] = ds.ORG
    if arm == SPAWN_ARM:
        # In the eval process only. The tool leaves the request of any
        # other org (``test_spawn_subagents.py``).
        flag["spawn_subagents_orgs"] = ds.ORG
    if arm == SEARCH_ARM:
        flag["tool_search_orgs"] = ds.ORG
    if arm == RETIRED_ARM:
        # RSA-2: in the eval process only, as the spawn arm sets its flag.
        flag["specialists_retired_orgs"] = ds.ORG
    if arm == STL_ARM:
        # STL-8: in the eval process only. ``tool_packs.seamless_on`` reads it for the bound org.
        flag["seamless_tools_orgs"] = ds.ORG
    # Task 2874: a chat that needs a flag beyond the packs (``resolve_person`` needs the profile).
    flag.update(scenarios_2874.FLAGS.get(sc.id, {}))
    return flag


EVAL_ENV = Path.home() / ".metorite" / "secrets" / "eval.env"
RATE_CARD = json.loads((HERE / "rate_card.json").read_text(encoding="utf-8"))


# ── the eval-only tier map (--tier-map) ─────────────────────────────────────

#: The tiers that a map may name, as key or as target.
TIERS = (*tier_policy.LADDER, "tier-code")
#: The short word in an arm name. Only ``tier-fast`` has a model alias: it is
#: Flash today. The results header holds the models that really served.
_SHORT = {"tier-fast": "flash"}


def parse_tier_map(text: str) -> dict[str, str]:
    """``tier-balanced=tier-fast,tier-powerful=tier-fast`` as a dict.

    A key or a target that is not a tier name is refused, because the Router
    serves a tier and refuses a model id ("name a tier, not a model")."""
    out: dict[str, str] = {}
    for part in (p.strip() for p in text.split(",") if p.strip()):
        key, sep, target = (x.strip() for x in part.partition("="))
        if not sep or key not in TIERS or target not in TIERS:
            raise ValueError(f"--tier-map {part!r}: use <tier>=<tier>, "
                             f"and a tier is one of {', '.join(TIERS)}")
        if key == target:
            raise ValueError(f"--tier-map {part!r}: the tier maps to itself")
        out[key] = target
    return out


def arm_label(arm: str, tier_map: dict[str, str] | None) -> str:
    """The name of an arm in the summary: ``pack`` or ``pack[balanced=flash]``."""
    if not tier_map:
        return arm

    def short(t: str) -> str:
        return _SHORT.get(t, t.removeprefix("tier-"))

    return arm + "[" + ",".join(f"{short(k)}={short(v)}" for k, v in sorted(tier_map.items())) + "]"


# ── cost ─────────────────────────────────────────────────────────────────────


def cached_of(usage: dict[str, Any]) -> int:
    details = usage.get("prompt_tokens_details") or {}
    return int(details.get("cached_tokens") or usage.get("prompt_cache_hit_tokens") or 0)


def cost_of(usage: dict[str, Any], card: dict[str, Any]) -> tuple[float, str]:
    """The USD cost of one call, and its source: ``vendor`` or ``card``. *card*
    is the card of one model (:func:`spend.card_of`). It has no default, so no
    caller gets a cheap card by accident."""
    if isinstance(usage.get("cost"), (int, float)):
        return float(usage["cost"]), "vendor"
    rate = card["usd_per_1m"]
    prompt = int(usage.get("prompt_tokens") or 0)
    hit = min(cached_of(usage), prompt)
    out = int(usage.get("completion_tokens") or 0)
    usd = ((prompt - hit) * rate["input_miss"] + hit * rate["input_hit"]
           + out * rate["output"]) / 1_000_000
    return usd, "card"


def call_row(c: ModelCall) -> dict[str, Any]:
    """One row per model call, with its counted USD.

    Three corrections to the vendor figure (2026-10-30 drain). A call with no
    usage frame that was not refused is priced from its request size, as the
    worst case (``cost_source`` ``estimate``). A call that starts in a DeepSeek
    peak band counts double (``peak``), because ``usage.cost`` does not know
    the band. A refused call (status 4xx or 5xx) costs nothing.

    The card is that of the model that SERVED the call (TS-7a-cap). An unknown
    model gets the most expensive rate. ``unpriced`` marks a call that the
    card had to guess: no vendor cost, and a served name that the card does
    not hold. A live run stops on it (:func:`run_live`)."""
    mapped = bool(c.requested)
    card = spend.card_of(c.served, RATE_CARD)
    usd, source = cost_of(c.usage, card)
    if not c.usage and (c.status is None or c.status < 400):
        usd, source = spend.unseen_usage_usd(c.request_chars, card), "estimate"
    peak = (bool(c.wall) and card["peak"]
            and spend.is_peak(datetime.fromtimestamp(c.wall, UTC)))
    if peak:
        usd *= spend.PEAK_FACTOR

    def since(t: float | None) -> float | None:
        return round(t - c.started, 3) if t is not None else None

    return {
        "agent": c.agent, "model": c.model, "served": c.served, "stream": c.stream,
        "schema_tokens": int(getattr(c, "schema_tokens", 0) or 0),
        "requested": c.requested or c.model, "mapped": mapped,
        "messages": c.messages, "tools": c.tools, "request_chars": c.request_chars,
        "status": c.status, "ttfb_s": since(c.first_byte), "ttft_s": since(c.first_token),
        "dur_s": since(c.ended), "prompt": int(c.usage.get("prompt_tokens") or 0),
        "cached": cached_of(c.usage), "completion": int(c.usage.get("completion_tokens") or 0),
        "reasoning": int((c.usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
                         or 0),
        "cost_usd": round(usd, 6), "cost_source": source, "peak": peak,
        "card": card["model"],
        "unpriced": (bool(c.served) and not card["known"] and source != "vendor"
                     and (c.status is None or c.status < 400)),
    }


# ── the scripted models ──────────────────────────────────────────────────────


#: Tools of the orchestrator's base that no pack owner holds.
BASE_DIRECT = frozenset({"web_search", "fetch_page", "spawn_subagents",
                         # Task 2874: ``resolve_person`` is the orchestrator's own tool
                         # (``orchestrator/agents.py``, ``profile_on``), not a tool of the pack.
                         "resolve_person"})


def pack_tool_names() -> frozenset[str]:
    """The tools of the real ``email`` pack, from its skill family."""
    from acb_skills.skill_families import SKILL_FAMILIES

    return frozenset(SKILL_FAMILIES["email"]["tools"])


def owner_of_tool(name: str) -> str:
    """The owner of tool *name*: the CRM, Projects or Studio owner, else email.

    The Studio owner has no ``config.json``, so its tools come from
    ``SKILL_FAMILIES`` (:func:`pack.studio_tool_names`). Before TS-5a a Studio tool
    fell through to email."""
    if name in pack.owner_tool_names(CRM):
        return CRM
    if name in pack.owner_tool_names(PROJECTS):
        return PROJECTS
    if name in pack.studio_tool_names():
        return pack.STUDIO
    return EA


def pack_of_tool(name: str) -> str:
    """The slug of the pack of a CRM or Projects tool."""
    from acb_skills import tool_packs

    owner = owner_of_tool(name)
    for slug in tool_packs.owner_packs(owner):
        if name in tool_packs.PACKS[slug].tools:
            return slug
    raise KeyError(name)


def scripted_models(sc: Scenario, arm: str,  # noqa: C901 - one plan per arm
                    mirror_prod: bool = False) -> dict[str, ReplyModel]:
    """The known-good models of *sc* on *arm*, from the plan of each turn.

    On the ``pack`` arm a call of the ``email`` pack runs in the orchestrator's
    own run. A call that the pack does not hold (a rule, a setting) goes to the
    email assistant by ``call_agent``, as the rules of the pack say (H-417).
    The model loads the pack first when the member's words do not (layer (b)).
    A CRM or Projects call runs in the orchestrator's own run too: its pack
    loads by the surface (layer a), by a word of the pack (layer a), because it
    is sticky from an earlier turn, or by the model's own load (layer b).
    On the ``delegation`` arm each owner gets one hand-off for its calls.
    """
    from acb_skills import tool_packs

    in_pack = pack_tool_names()
    # RSA-2: on the ``pack_retired`` arm a hand-off to a retired owner answers
    # the plain sentence. The plan still makes the call, so the arm proves the
    # refusal, and no sub-run of that owner runs.
    gone = tool_packs.RETIRED_OWNERS if arm == RETIRED_ARM else frozenset()
    orch: list[Any] = []
    subs: dict[str, list[Any]] = {}
    n = 0
    used = False
    held: set[str] = set()
    for turn in sc.turns:
        plan = turn.plan
        calls_of = plan.calls if (arm == SPAWN_ARM or not plan.solo) else plan.solo
        if arm == SEARCH_ARM and plan.search_calls is not None:
            calls_of = plan.search_calls
        # The web tools and the spawn tool belong to no owner: the orchestrator
        # calls them itself, in every arm that holds them.
        direct = [c for c in calls_of if c[0] in BASE_DIRECT]
        # CSY-3. A call of the MCP server runs last, after the Metorite tools of the turn
        # (the miss chat asks Metorite first). It is the model's own call, in every arm.
        server = [c for c in calls_of if c[0] == mcp_fixture.FULL]
        calls_of = tuple(c for c in calls_of
                         if c[0] not in BASE_DIRECT and c[0] != mcp_fixture.FULL)
        if arm == "delegation":
            by_owner: dict[str, list[tuple[str, dict[str, Any]]]] = {}
            for call in calls_of:
                by_owner.setdefault(owner_of_tool(call[0]), []).append(call)
            for owner, calls in by_owner.items():
                n += 1
                orch.append(tool_turn(pack.DELEGATE_TOOLS[owner], {"task": turn.words},
                                      call_id=f"call_{n}"))
                for name, args in calls:
                    n += 1
                    subs.setdefault(owner, []).append(tool_turn(name, args, call_id=f"call_{n}"))
                subs[owner].append(text_turn(plan.answer))
        elif arm in PACK_ARMS and "stl" in sc.tags:
            # STL-8: the calls play IN ORDER (a read of the tasks, then the send), and the
            # orchestrator makes each one itself. It loads a pack when its words do not.
            for name, args in calls_of:
                slug = "email" if name in in_pack else pack_of_tool(name)
                if slug not in held and not (tool_packs.matched_layer(slug, turn.words)
                                             or sc.surface in tool_packs.PACKS[slug].surface_slugs):
                    n += 1
                    orch.append(tool_turn(tool_packs.LOAD_TOOL, {"pack": slug},
                                          call_id=f"call_{n}"))
                held.add(slug)
                n += 1
                orch.append(tool_turn(name, args, call_id=f"call_{n}"))
        elif arm in PACK_ARMS:
            for name, args in direct:
                n += 1
                orch.append(tool_turn(name, args, call_id=f"call_{n}"))
            # TS-5b. The model searches first: one ``find_tools`` call for each query of
            # the plan, then the tools that the find added (no ``load_skill_tools``).
            searched = arm == SEARCH_ARM and bool(plan.find)
            if arm == SEARCH_ARM:
                for query in plan.find:
                    n += 1
                    orch.append(tool_turn(ck.FIND_TOOL, {"query": query}, call_id=f"call_{n}"))
            mine = [c for c in calls_of if c[0] in in_pack]
            setup = [c for c in calls_of
                     if c[0] not in in_pack and owner_of_tool(c[0]) == EA]
            work = [c for c in calls_of if owner_of_tool(c[0]) != EA]
            if mine and not (used or tool_packs.matched_layer("email", turn.words)):
                n += 1
                orch.append(tool_turn(tool_packs.LOAD_TOOL, {"pack": "email"}, call_id=f"call_{n}"))
            for name, args in mine:
                n += 1
                orch.append(tool_turn(name, args, call_id=f"call_{n}"))
            if work and plan.handoff:
                owner = owner_of_tool(work[0][0])
                n += 1
                orch.append(tool_turn("call_agent", {"agent_name": owner, "message": turn.words},
                                      call_id=f"call_{n}"))
                if owner not in gone:
                    for name, args in work:
                        n += 1
                        subs.setdefault(owner, []).append(
                            tool_turn(name, args, call_id=f"call_{n}"))
                    subs[owner].append(text_turn(plan.answer))
                work = []
            for name, args in work:
                slug = pack_of_tool(name)
                if slug not in held and not searched and not (
                        tool_packs.matched_layer(slug, turn.words)
                        or sc.surface in tool_packs.PACKS[slug].surface_slugs):
                    n += 1
                    orch.append(tool_turn(tool_packs.LOAD_TOOL, {"pack": slug},
                                          call_id=f"call_{n}"))
                held.add(slug)
                n += 1
                orch.append(tool_turn(name, args, call_id=f"call_{n}"))
            if setup and mirror_prod:
                # Task 2874 part 4. With the production flags the request holds too many tools
                # for ``email-setup`` to fit beside ``email`` (the cap of 110), so the loader
                # refuses it. The rules of the pack then send a setup call to the email
                # assistant by a hand-off, which the measure counts as legal.
                n += 1
                orch.append(tool_turn("call_agent", {"agent_name": EA, "message": turn.words},
                                      call_id=f"call_{n}"))
                if EA not in gone:
                    for name, args in setup:
                        n += 1
                        subs.setdefault(EA, []).append(tool_turn(name, args, call_id=f"call_{n}"))
                    subs[EA].append(text_turn(plan.answer))
            elif setup:
                # With the base trim on (run 2 onward) the ``email-setup`` pack
                # fits beside ``email``, so the loader reaches the email owner and
                # a hand-off to it is refused. The model loads the setup pack and
                # calls the tools itself.
                if "email-setup" not in held and not tool_packs.matched_layer(
                        "email-setup", turn.words):
                    n += 1
                    orch.append(tool_turn(tool_packs.LOAD_TOOL, {"pack": "email-setup"},
                                          call_id=f"call_{n}"))
                held.add("email-setup")
                for name, args in setup:
                    n += 1
                    orch.append(tool_turn(name, args, call_id=f"call_{n}"))
            for name, args in server:
                n += 1
                orch.append(tool_turn(name, args, call_id=f"call_{n}"))
            used = used or bool(mine)
        answer = plan.search_answer if arm == SEARCH_ARM and plan.search_answer else plan.answer
        orch.append(text_turn(answer))
    models = {ORCHESTRATOR: ReplyModel(orch)}
    models.update({owner: ReplyModel(turns) for owner, turns in subs.items()})
    if arm == SPAWN_ARM:
        models["worker"] = fanout.WorkerModel()
    return models


# ── the log tap ──────────────────────────────────────────────────────────────

#: The events of the pack code that the report reads (OA-7h duties 4 and 5):
#: the turn-kind request with its time, and each load of a pack, with the
#: number of model calls that came before it in the turn.
WATCHED = ("ai_route.turn_kind", "tool_packs.", "executor.pack", "unknown_tool.")
#: STL-6. The event of the unknown-name path. Its ``loaded`` field names the pack that the
#: path loaded, so stop result 5 counts the load beside the model's own loads.
UNKNOWN_EVENT = "unknown_tool.answered"
#: The event that the measure itself adds: the time of layer (a) in ms.
LAYER_A_EVENT = "measure.layer_a"
#: STL-8. The event that the measure adds for each ``left_line`` block that a request carried.
LEFT_LINE_EVENT = "measure.left_line"
_DROPPED_FIELDS = frozenset({"run_id", "thread_id", "user", "member_verified", "instance", "app",
                             "agent", "source_id"})


class _TappedLog:
    """A logger that passes each call on, and keeps the watched events."""

    def __init__(self, log: Any, tap: LogTap) -> None:
        self._log = log
        self._tap = tap

    def __getattr__(self, level: str) -> Any:
        method = getattr(self._log, level)
        if level not in ("debug", "info", "warning", "error", "exception"):
            return method

        def call(event: Any = None, *args: Any, **fields: Any) -> Any:
            self._tap.note(level, event, fields)
            return method(event, *args, **fields)

        return call


class LogTap:
    """Keeps the watched log events of the pack code, in order (OA-7h).

    The code under test logs them already. The tap reads, and changes nothing:
    the log call goes on to the real logger."""

    def __init__(self, calls: list[ModelCall]) -> None:
        self.calls = calls
        self.events: list[dict[str, Any]] = []

    def note(self, level: str, event: Any, fields: dict[str, Any]) -> None:
        name = str(event or "")
        if not name.startswith(WATCHED):
            return
        keep = {k: (v if isinstance(v, (int, float, bool, str, type(None))) else str(v))
                for k, v in fields.items() if k not in _DROPPED_FIELDS}
        self.events.append({"event": name, "level": level, "calls_before": len(self.calls), **keep})

    def install(self, mp: Any) -> None:
        """Wrap the logger of each module that logs a watched event."""
        from acb_skills import tool_packs, unknown_tool
        from orchestrator import _tool_injection as ti
        from orchestrator import executor

        for module in (executor, ti, tool_packs, unknown_tool):
            mp.setattr(module, "_log", _TappedLog(module._log, self))
        real = ti._apply_tool_packs
        tap = self

        async def timed(*args: Any, **kwargs: Any) -> Any:
            started = time.monotonic()
            try:
                return await real(*args, **kwargs)
            finally:
                tap.events.append({"event": LAYER_A_EVENT, "level": "info",
                                   "calls_before": len(tap.calls),
                                   "ms": round((time.monotonic() - started) * 1000, 2)})

        mp.setattr(ti, "_apply_tool_packs", timed)
        real_left = tool_packs.left_line

        def left(run: Any) -> str:
            text = real_left(run)
            if text:
                tap.events.append({"event": LEFT_LINE_EVENT, "level": "info",
                                   "calls_before": len(tap.calls), "text": text})
            return text

        mp.setattr(tool_packs, "left_line", left)


# ── the cards ────────────────────────────────────────────────────────────────


class Member:
    """Answers each card as the member does, and keeps each card's value.

    The answer grammar is the one that production reads. ``ask_tools._verdict``
    (``packages/acb_skills/acb_skills/ask_tools.py:2594-2639``) turns the answer string
    of a card into the verdict:

    * ``APPROVE`` alone approves a plain card (line 2632).
    * ``APPROVE {"reply": {...}}`` answers a reply card (``reply_card.REPLY_ANSWER_PREFIX``,
      ``reply_card.py:91``). Its ``action`` is ``send`` or ``save`` (``REPLY_ACTIONS``,
      ``reply_card.py:94``). An answer that does not parse is a REJECT (line 2613-2614).
    * ``APPROVE {"rows": [ids]}`` answers a rows card, the held card (line 2633-2639). No
      ticked row is a REJECT.
    * ``REJECT`` is the Discard button (``reply_card.py:93``, "Discard is ``REJECT``").
    * A revise is NOT an answer string. ``{"revised": True}`` comes from a steer, a chat message
      that the member writes while the card is open (``ask_tools.py:1398`` and ``1408``,
      ``_close_on_new_steer``). The harness cannot post a steer in the middle of a run, so the
      measure does not replay a revise.

    ``mode`` is the ``Turn.card`` of the turn that runs: ``approve``, ``send`` or ``discard``.
    A Discard on a reply card also trashes the card's draft, as the browser does
    (``ReplyCardForm``), through ``on_discard``."""

    def __init__(self) -> None:
        self.cards: list[dict[str, Any]] = []
        self.mode = "approve"
        self.on_discard: Any = None

    def __call__(self, _record: RunRecord, value: dict[str, Any]) -> str:
        self.cards.append(dict(value))
        form = value.get("reply")
        if self.mode == "discard":
            if isinstance(form, dict) and self.on_discard is not None:
                self.on_discard(str(form.get("draft_id") or ""))
            return "REJECT"
        if isinstance(form, dict) and form.get("kind") == "new":
            # Task 6364. A new-mail card (``reply_card.NEW_MAIL_KIND``): each person starts
            # ticked, and the answer holds ``NEW_MAIL_ANSWER_KEYS`` exactly
            # (``reply_card.parse_new_mail_answer``). The old answer had no To, so the
            # gateway would refuse it.
            start = (form.get("ticked") or {}).get("reply_all") \
                or (form.get("recipients") or {}).get("reply_all") or {}
            return "APPROVE " + json.dumps({"reply": {
                "kind": "new", "action": "send" if self.mode == "send" else "save",
                "subject": form.get("subject") or "", "body": form.get("body") or "Thanks",
                **{k: list(start.get(k) or []) for k in ("to", "cc", "bcc")},
            }})
        if isinstance(form, dict):
            mode = "reply_all" if form.get("reply_all") else "reply"
            ticked = (form.get("ticked") or {}).get(mode) or {}
            return "APPROVE " + json.dumps({"reply": {
                "action": "send" if self.mode == "send" else "save", "reply_all": bool(form.get("reply_all")),
                "body": form.get("body") or "Thanks", "to": list(ticked.get("to") or []),
                "cc": list(ticked.get("cc") or []), "message_id": form.get("message_id") or "",
            }})
        rows = value.get("rows")
        if rows:
            return "APPROVE " + json.dumps({"rows": [r["id"] for r in rows]})
        return "APPROVE"


# ── one chat ─────────────────────────────────────────────────────────────────


def router_env() -> tuple[str, str] | None:
    """``(base, key)`` of the Router: the environment, else ``eval.env``."""
    base = os.environ.get("LITELLM_BASE_URL", "")
    key = os.environ.get("LITELLM_API_KEY", "")
    if not (base and key) and EVAL_ENV.is_file():
        for line in EVAL_ENV.read_text(encoding="utf-8").splitlines():
            name, sep, value = line.partition("=")
            if not sep or name.strip().startswith("#"):
                continue
            value = value.strip().strip('"').strip("'")
            if name.strip() == "LITELLM_BASE_URL":
                base = base or value
            elif name.strip() == "LITELLM_API_KEY":
                key = key or value
    return (base.rstrip("/"), key) if base and key else None


def tap_schemas(mp: Any) -> None:
    """Put the tools of each request on its :class:`ModelCall` (TS-5a).

    ``harness.ModelCall`` keeps only the NUMBER of tools. The checks of the search
    arm need their names, the description of ``find_tools`` and the schema tokens.
    It also sets ``connected``, the "Connected systems" block of the request (CSY-3).
    This wraps ``_WireTap.handle_async_request`` from here and edits no harness
    file: it reads the body that the tap reads, and sets three attributes on the
    call that the tap added (``tool_names``, ``find_description``, ``schema_tokens``,
    and ``find_answers``: the FULL text of each ``find_tools`` answer that this request
    carries, because the event stream cuts a tool result at 2000 characters and the hold
    note of a found pack comes after that cut). It changes nothing on the wire."""
    real = harness_mod._WireTap.handle_async_request

    async def handle(tap: Any, request: httpx.Request) -> httpx.Response:
        before = len(tap._sink)
        try:
            raw = request.content or b""
        except httpx.RequestNotRead:
            raw = b""
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            body = {}
        tools = [t for t in ((body if isinstance(body, dict) else {}).get("tools") or [])
                 if isinstance(t, dict)]
        response = await real(tap, request)
        mine = next((c for c in tap._sink[before:]
                     if c.agent == tap._agent and not hasattr(c, "schema_tokens")), None)
        if mine is not None:
            funcs = [t.get("function") or {} for t in tools]
            mine.tool_names = [str(f.get("name") or "") for f in funcs]
            mine.connected = ck.connected_block_in(body if isinstance(body, dict) else {})
            mine.find_description = next(
                (str(f.get("description") or "") for f in funcs if f.get("name") == ck.FIND_TOOL), "")
            mine.schema_tokens = ck.schema_tokens_of(tools)
            mine.find_answers = ck.find_answers_in(body if isinstance(body, dict) else {})
        return response

    mp.setattr(harness_mod._WireTap, "handle_async_request", handle)


def _use_router(harness: RoutingHarness, router: tuple[str, str]) -> None:
    from acb_common import get_settings

    base, key = router
    settings = get_settings()
    mp = harness._mp
    mp.setattr(settings, "litellm_base_url", base, raising=False)
    # ``llm_api_key`` is a property that reads this field.
    mp.setattr(settings, "litellm_master_key", key, raising=False)
    mp.setenv("LITELLM_BASE_URL", base)
    mp.setenv("LITELLM_MASTER_KEY", key)
    # Fix round 1: Mem0 and Graphiti call the Router through their own
    # clients, which the tap does not see and the card does not price. They
    # are off by default, and the live run pins them off.
    mp.setattr(settings, "mem0_enabled", False, raising=False)
    mp.setattr(settings, "graphiti_enabled", False, raising=False)
    # Task 3554: a call that the Router does not take runs on a dev box only.
    # This eval sets no serving flag, and the executor's error recovery calls
    # `acb_llm.client.complete` in process. So the live run says dev, and that
    # call keeps the direct arm that it had before.
    mp.setattr(settings, "acb_env", "dev", raising=False)
    harness.allow = (base + "/",)
    _system_one_seam(mp)
    tap_system_one(mp, harness.model_calls)


def tap_system_one(mp: Any, sink: list[ModelCall]) -> None:
    """Put the wire tap on the System-1 client, so its turn-kind call counts.

    ``system_one._build_agent`` builds its own client for each call. The tap
    wrapped the chat agents only, so this call reached the Router unseen: the
    rows of run 5 (2026-10-30) show one send more than model calls in each turn
    that asked the turn kind. The call is a buffered ``tier-fast`` request, so
    the card prices it."""
    from acb_skills import system_one

    from evals.routing.harness import _tap

    real = system_one._build_agent

    def build(*args: Any, **kwargs: Any) -> Any:
        agent, async_client = real(*args, **kwargs)
        _tap([agent], "system-one", sink)
        return agent, async_client

    mp.setattr(system_one, "_build_agent", build)


def tap_every_agent(mp: Any) -> None:
    """Put the wire tap on the client of EVERY agent that a factory builds.

    ``harness._tap`` wraps the client of the first agent only. A specialist
    or a worker whose factory builds two agents on two clients would send the
    calls of the second one past the tap. Those sends count at the worst case
    as ``unseen``, but the card can price a tapped call exactly. This replaces
    the module function from here, so no harness file changes. A client that
    has the tap already keeps one tap (``_tap`` checks it)."""
    real = harness_mod._tap

    def tap_all(agents: list[Any], name: str, sink: list[ModelCall]) -> None:
        for agent in agents:
            real([agent], name, sink)

    mp.setattr(harness_mod, "_tap", tap_all)


#: The status of a send that the cap refused. The OpenAI client does not
#: retry it, and it does not read as a lost Router (:func:`_lost_the_router`).
CAP_STATUS = 402


def cap_sends(mp: Any, refuse: Any, refused: list[str]) -> None:
    """Check the cap before each model send, inside a turn (TS-7a-cap).

    *refuse* answers a reason when the next send must not go out, else an
    empty string. The send then gets a local answer with :data:`CAP_STATUS`,
    and the Router never sees it. The turn ends with that error, and the reason
    goes in *refused*. Before this, the cap ran between turns only, so one turn
    of 14 calls could pass it by all 14."""
    real = harness_mod._WireTap.handle_async_request

    async def handle(tap: Any, request: httpx.Request) -> httpx.Response:
        why = refuse()
        if why:
            refused.append(why)
            return httpx.Response(CAP_STATUS, request=request,
                                  json={"error": {"message": f"the eval cap: {why}",
                                                  "type": "eval_cap"}})
        return await real(tap, request)

    mp.setattr(harness_mod._WireTap, "handle_async_request", handle)


def _cap_each_send(harness: RoutingHarness, should_stop: Any, turn_at: list[int],
                   refused: list[str]) -> None:
    """Ask *should_stop* before each model send, with the counted USD of the
    turn so far: its tapped calls, and its sends that no tap saw at the worst
    case. *turn_at* holds the marks of the turn, ``[model calls, Router sends]``.
    A call still in flight has no usage yet, so it counts at the worst case.
    No *should_stop* (a scripted run) installs nothing."""
    if should_stop is None:
        return

    def refuse() -> str:
        calls = harness.model_calls[turn_at[0]:]
        unseen = max(0, len(harness.passed) - turn_at[1] - len(calls))
        extra = (sum(call_row(c)["cost_usd"] for c in calls)
                 + spend.unseen_sends_usd(unseen, RATE_CARD))
        return f"USD {extra:.4f} counted in this turn before the send" if should_stop(extra) else ""

    cap_sends(harness._mp, refuse, refused)


#: The tools of the orchestrator that read the LOCAL database of the machine
#: that runs the eval, in process. The first live run of OA-8e let them answer,
#: and records of the local dev database reached the Router as tool results.
#: ``retrieve_entity_context`` and ``retrieve_sales_context`` read the entity
#: graph through ``executor._graph_session_opener_current``. The others reach a
#: store that the live runner pins off (Mem0, Graphiti) or send an httpx request
#: that the guard of the harness refuses (``search_company``, ``org_facts``).
LOCAL_DB_TOOLS = frozenset({"retrieve_entity_context", "retrieve_sales_context"})


def no_local_database(mp: Any) -> None:
    """Close every in-process read of the local database (fix round 2, item 5).

    The graph opener answers None, so each retrieval tool answers "no match"
    and opens no session. It applies to every run, scripted or live."""
    from orchestrator import executor

    mp.setattr(executor, "_graph_session_opener_current", lambda: None)


def _system_one_seam(mp: Any) -> None:
    """The EVAL-ONLY System-1 seam: the turn-kind request goes to the Router.

    Production runs the turn-kind request, because ``routing_is_on()`` is true
    there (the owner's serving flag and a wired Console). The eval has neither,
    so ``system_one._ask`` answered ``router_off`` and the request never went
    out (the run of 2026-10-27). This seam makes ``system_one._ask`` read True
    and nothing else: any other caller of ``routing_is_on`` reads the real
    answer. The client already reads the same Router base and key that
    :func:`_use_router` set (``system_one._gateway``), on ``tier-fast``. It
    sets no ``ROUTER_SERVING_ENABLED`` and changes no product code. It
    BYPASSES Console billing for that one call, as the rest of the eval does.
    """
    import sys

    from acb_llm import routed

    real = routed.routing_is_on

    def routing_is_on() -> bool:
        caller = sys._getframe(1)
        if caller.f_code.co_name == "_ask" and caller.f_code.co_filename.endswith("system_one.py"):
            return True
        return real()

    mp.setattr(routed, "routing_is_on", routing_is_on)


#: TS-ORD. The seconds that a scripted turn may take. The first turn of a process
#: loads the orchestrator, the registry and the model client: 20 s on a quiet
#: PC, and over 60 s on a PC that runs other work. There is no network in a
#: scripted run, so a long limit costs nothing and a short one is a flake.
SCRIPTED_TURN_TIMEOUT = 300.0


def mirrored(sc: Scenario, mirror_prod: bool) -> bool:
    """True when *sc* runs with the chat flags of production: the run asked for it, or the chat
    is an ``stl`` chat. The §11.2 fault needs the base of production (57 tools). The base of the
    eval alone (47) holds ``email`` and ``projects`` under the cap of 110, so ``pack`` would pass."""
    return mirror_prod or "stl" in sc.tags


def run_chat(sc: Scenario, arm: str, *, router: tuple[str, str] | None = None,
             tier: str | None = None, timeout: float = 60.0, repeat: int = 1,
             models: dict[str, ReplyModel] | None = None,
             on_turn: Any = None, should_stop: Any = None,
             tier_map: dict[str, str] | None = None,
             mirror_prod: bool = False) -> list[dict[str, Any]]:
    """One chat of *sc* on *arm*: each turn through the real orchestrator run.

    *tier_map* is the eval-only rewrite of the tier a request names (see
    :func:`parse_tier_map`). The wire tap makes it. The row keeps ``arm`` and
    adds ``arm_label``, which names the map.

    STL-8: an ``stl`` chat always runs with the chat flags of production (:func:`mirrored`).

    *router* None is a scripted run: the plans of *sc* play, or *models*.
    *should_stop* is called before each turn after the first: when it answers
    True the chat ends there, so a budget stops the run inside a long chat.
    It is also called before each model send, with the counted USD of the
    turn so far (TS-7a-cap). When it answers True there, the send does not go
    out (:func:`cap_sends`), and the row says ``capped``.
    Returns one row for each turn.
    """
    mirror_prod = mirrored(sc, mirror_prod)
    if router is None:
        timeout = max(timeout, SCRIPTED_TURN_TIMEOUT)
    from acb_common import get_settings

    from tests.unit._native_maf_harness import load_agent_module

    live = router is not None
    _no_live_mcp(sc, live)
    rows: list[dict[str, Any]] = []
    with contextlib.ExitStack() as servers, \
            RoutingHarness(live=live, real_specialists=live) as harness:
        tap_every_agent(harness._mp)
        if live:
            _use_router(harness, router)
            harness._mp.setattr(harness_mod, "MODEL_REWRITE", dict(tier_map or {}))
        harness.mailboxes = mb.BOXES
        no_local_database(harness._mp)
        tap_schemas(harness._mp)
        # The marks of the turn that runs now: (model calls, Router sends).
        turn_at = [0, 0]
        refused: list[str] = []
        _cap_each_send(harness, should_stop, turn_at, refused)
        if sc.without_features:
            # TS-5a. The harness grants every feature of a pane. This chat's member
            # lacks some, so the run reads the narrower set (``in_app_path`` reads
            # ``member_features`` at call time). No harness file changes.
            from orchestrator import in_app_path

            kept = frozenset(p.feature for p in in_app_path.PANES
                             if p.feature) - frozenset(sc.without_features)

            async def member_features() -> frozenset[str]:
                return kept

            harness._mp.setattr(in_app_path, "member_features", member_features)
        # The worker of ``spawn_subagents`` is an internal agent: the harness
        # registry lists the public agents only, so the stand-in loader gets it here.
        from gateway.routes.agent import _INTERNAL_AGENTS

        for entry in _INTERNAL_AGENTS:
            harness._registry.setdefault(str(entry["name"]), dict(entry))
        module = load_agent_module(harness._registry[EA]["local_path"])
        harness._modules[EA] = module
        gateway = mb.Mailbox(sc.mails)
        mb.install(harness._mp, module, gateway)
        # The real pack builds its tools from its own copy of the email module
        # (``_pack_owner_module``), so that copy gets the fake gateway too.
        from orchestrator import _tool_injection as ti

        owner_module = ti._pack_owner_module(EA)
        if owner_module is not None and owner_module is not module:
            mb.install(harness._mp, owner_module, gateway)
        # OA-8e: the CRM and Projects tools reach the gateway through httpx,
        # so a fake answers at the transport. CRM Mirror mode is read from
        # ``crm_mode``, which the harness pins to ``native``.
        work = wg.WorkGateway(mode=sc.mode)
        work.install(harness._mp)
        # CSY-3: the fake MCP server of the connected-systems chats, behind the real path.
        server = (mcp_fixture.install(harness._mp, ds.ORG, servers,
                                      is_down=sc.id in mcp_fixture.DOWN_SCENARIOS)
                  if sc.set == MCP_SET else None)
        from acb_skills import crm_tools, tool_packs

        async def crm_mode() -> str:
            return sc.mode

        harness._mp.setattr(crm_tools, "crm_mode", crm_mode)
        settings = get_settings()
        flag = flag_for(sc, arm, True) if mirror_prod else flag_for(sc, arm)
        web = fanout.WebFixtures()
        web.install(harness._mp)
        for name, value in {**PRODUCTION, **flag}.items():
            harness._mp.setattr(settings, name, value, raising=False)
        # OA-7h duty 1: the mark of a chat that read mail lives in Redis. The
        # harness installs the in-memory store, and the measure installs it
        # again to keep the handle. Without a store the mark read fails
        # closed, and every turn reads as held.
        store = install_memory_mark_store(harness._mp)
        assert store is not None, "the in-memory mark store did not install"
        tap = LogTap(harness.model_calls)
        tap.install(harness._mp)
        fanout.install_timer(harness._mp, tap.events, harness.model_calls)
        if not live:
            harness.models = models if models is not None else (
                scripted_models(sc, arm, True) if mirror_prod else scripted_models(sc, arm))
            # TS-ORD: a scripted run reaches no database. The session load of a
            # native run reads the chat rows, and a PC with a stale dev database
            # on a port made each scripted turn stall until the turn timeout.
            # The answer is the one of a database with no chat row: no session,
            # the text history, no save. Fence: ``test_one_assistant_measure``.
            from orchestrator import native_session_store as nss

            harness._mp.setattr(
                nss, "read_state", lambda *a, **k: nss.LoadState(chat_exists=False))
            # The member's access read is the second database reach. With no
            # database it fails closed (``is_active=False``), and CI runs that
            # way. On a PC with a stale dev database it waited for the turn
            # timeout instead. The pin answers what CI answers.
            import acb_auth
            from acb_auth import access as access_mod

            async def _no_access(*a: Any, **k: Any) -> Any:
                return access_mod.EffectiveAccess(is_active=False)

            harness._mp.setattr(acb_auth, "resolve_access", _no_access)
            harness._mp.setattr(access_mod, "resolve_access", _no_access)
        member = Member()
        member.on_discard = gateway.trash_draft
        history = [dict(h) for h in sc.history]
        thread: str | None = None
        marked = False  # the chat read outside mail: its packs are held (TS-5a)
        for index, turn in enumerate(sc.turns):
            if index and should_stop is not None and should_stop():
                break
            marks = (len(gateway.calls), len(member.cards), len(harness.model_calls),
                     len(tap.events), len(harness.sent), len(harness.passed),
                     len(store.calls), len(work.calls), len(refused),
                     len(server.calls) if server else 0)
            turn_at[:] = [marks[2], marks[5]]
            member.mode = turn.card
            # The gateway binds the app that the member is in, for this turn.
            with tool_packs.surface_scope(sc.surface):
                record = asyncio.run(harness.drive(
                    turn.words, sc.page, member=ds.MEMBER, org=ds.ORG, tier=tier,
                    on_card=member, timeout=timeout, thread_id=thread,
                    history=history or None, typed=turn.words,
                ))
            thread = record.thread_id
            main_calls, sub_calls = ck.work_calls_of(
                record.events, ck.work_tool_names() | pack.studio_tool_names())
            # OA-8i: a hand-off that the product refused ran no work. It is
            # counted on its own, and only the hand-offs that ran are checked.
            refused_handoffs = ck.refused_handoffs_of(record.events)
            used_calls = harness.model_calls[marks[2]:]
            orch_calls = [c for c in used_calls if c.agent == ORCHESTRATOR]
            obs = ck.Observation(
                arm=arm, answer=record.answer, email_calls=ck.email_calls_of(record.events),
                tasks=ck.tasks_of(record.tool_calls),
                refused=[],
                cards=member.cards[marks[1]:], gateway=gateway.calls[marks[0]:],
                error=record.error, turn=index + 1,
                work_calls=main_calls, sub_work_calls=sub_calls,
                work_writes=work.writes(marks[7]),
                handoffs=ck.without(ck.handoffs_of(record.tool_calls), refused_handoffs),
                handoffs_refused=refused_handoffs,
                loaded=ck.loads_of(record.tool_calls),
                owners=owners_of(sc) if arm in PACK_ARMS and sc.set != "email" else (),
                mirror=sc.mode == "mirror",
                max_tools=max((c.tools for c in used_calls if c.agent == ORCHESTRATOR),
                              default=0) if arm in PACK_ARMS else 0,
                spawned=sum(1 for name, _ in record.tool_calls if name == "spawn_subagents"),
                spawn_results=ck.spawn_results_of(record.events),
                needs=next((str(c.arg) for c in turn.checks if c.kind == "right_pack"), ""),
                reachable=reachable_of(tap.events[marks[3]:]),
                write_cards=ck.write_cards_of(record.events),
                trace=ck.full_find_results(
                    ck.trace_of(record.events),
                    [a for c in orch_calls for a in getattr(c, "find_answers", ())]),
                tool_names=frozenset(n for c in orch_calls for n in getattr(c, "tool_names", ())),
                find_description=next((d for c in orch_calls
                                       if (d := getattr(c, "find_description", ""))), ""),
                schema_tokens=max((int(getattr(c, "schema_tokens", 0) or 0) for c in orch_calls),
                                  default=0),
                held=marked,
                mcp_calls=ck.work_calls_of(record.events, frozenset({mcp_fixture.FULL}))[0],
                mcp_served=list(server.calls[marks[9]:]) if server else [],
                connected=next((b for c in orch_calls if (b := getattr(c, "connected", ""))), ""),
                ordered=ck_2874.ordered_calls_of(record.events),
                notes=[str(e["text"]) for e in tap.events[marks[3]:]
                       if e["event"] == LEFT_LINE_EVENT],
                request_tools=[c.tools for c in orch_calls],
                request_tokens=[int(getattr(c, "schema_tokens", 0) or 0) for c in orch_calls],
            )
            result = ck.check_turn(turn, obs)
            find_requests = find_requests_of(orch_calls)
            calls = [call_row(c) for c in harness.model_calls[marks[2]:]]
            # A send that reached the Router and that no tap saw is counted at
            # the worst case, never at zero (2026-10-30 drain).
            unseen = max(0, len(harness.passed) - marks[5] - len(calls))
            events = [{**e, "calls_before": e["calls_before"] - marks[2]}
                      for e in tap.events[marks[3]:]]
            row = {
                "scenario": sc.id, "turn": index + 1, "arm": arm, "repeat": repeat,
                "arm_label": arm_label(arm, tier_map), "tier_map": dict(tier_map or {}),
                "words": turn.words, "checks": result, "passed": ck.passed(result),
                "answer": record.answer, "error": record.error,
                "email_tools": [name for name, _, _ in obs.email_calls],
                # Task 6364: the arguments of each call, so a failed check can be read from
                # the results file. The orchestrator's own calls in order, then each email
                # call (a hand-off's too). A held-out row goes whole to the sealed file.
                "tool_calls": _args_rows(obs.ordered),
                "email_call_args": _args_rows(obs.email_calls),
                "tasks": obs.tasks, "refused": len(obs.refused), "cards": len(obs.cards),
                "first_text_s": _r(record.first_text_s), "total_s": _r(record.total_s),
                "model_calls": calls,
                "sent": harness.sent[marks[4]:],
                "router_sends": len(harness.passed) - marks[5],
                "unseen_sends": unseen,
                "unseen_usd": round(spend.unseen_sends_usd(unseen, RATE_CARD), 6),
                # TS-7a-cap: the first send that the cap refused in this turn.
                "capped": next(iter(refused[marks[8]:]), None),
                "handoffs": [ck.handoff_kind(t) for t in obs.tasks],
                "set": sc.set, "surface": sc.surface,
                "mcp_tools": [n for n, _, _ in obs.mcp_calls], "mcp_served": obs.mcp_served,
                # Task 3649: the split and the tags, so a results file reads on its own.
                "split": splits.split_of(sc), "tags": list(sc.tags),
                "work_tools": [n for n, _, _ in [*obs.work_calls, *obs.sub_work_calls]],
                "specialist_handoffs": {k: len(v) for k, v in obs.handoffs.items()},
                "handoffs_refused": {k: len(v) for k, v in obs.handoffs_refused.items()},
                "loaded_by_model": obs.loaded,
                # STL-6: each pack that the unknown-name path loaded in this turn.
                "unknown_loads": unknown_loads_of(events),
                "handoff_reasons": {
                    owner: ck.handoff_reason(owner, obs.needs, obs.reachable)
                    for owner in obs.handoffs} if arm in PACK_ARMS and obs.owners else {},
                "spawned": obs.spawned,
                "research": any(c.kind == "spawned" for c in turn.checks),
                "items_problems": ck.items_contract_problems(obs.spawn_results),
                "web_fetches": len(web.fetches), "web_searches": len(web.searches),
                "web_unknown": web.unknown[:],
                "work_writes": [f"{m} {p}" for m, p, _ in obs.work_writes],
                "unknown_routes": [*work.unknown, *gateway.unknown],
                "max_tools": max((c["tools"] for c in calls if c["agent"] == ORCHESTRATOR),
                                 default=0),
                "pack_events": events,
                "mark_writes": sum(1 for kind, _ in store.calls[marks[6]:] if kind == "setex"),
                # TS-5a. The numbers of the search arm: the find_tools calls of the turn,
                # the tools that ran after a find or a load, and the schema tokens.
                "searches": sum(1 for name, _, _ in obs.trace if name == ck.FIND_TOOL),
                "found_tools": sorted({name for name, _, result in obs.trace
                                       if name not in (ck.FIND_TOOL, ck.LOAD_TOOL)
                                       and not ck.refused(result)}),
                "schema_tokens": obs.schema_tokens, "held": obs.held,
                # STL-8: the tool count and the schema tokens of EACH request, for budget_kept.
                "known_talk": ck_stl.known_talk_of(obs.cards),
                "request_tools": obs.request_tools, "request_tokens": obs.request_tokens,
                # TS-5b. Was ``find_tools`` in the request? A turn with 0 searches is then
                # "offered and ignored" (True) or "not offered" (False). On the pack arms
                # the tool is never offered, so a pack row holds False and 0.
                "find_tools_offered": find_requests > 0,
                "find_tools_requests": find_requests,
            }
            if row["capped"]:
                # TS-7a-cap: the turn did not end, so no check scores it.
                row["passed"] = None
            marked = marked or row["mark_writes"] > 0
            rows.append(row)
            if on_turn is not None:
                on_turn(row)
            history += [{"role": "user", "content": turn.words},
                        {"role": "assistant", "content": record.answer}]
    return rows


def find_requests_of(calls: list[Any]) -> int:
    """TS-5b. How many of the orchestrator's *calls* (requests) carried ``find_tools``.
    The tap sets ``tool_names`` on a live and on a scripted call alike, so a row says
    "offered and ignored" (offered, 0 searches) apart from "not offered"."""
    return sum(1 for c in calls if ck.FIND_TOOL in getattr(c, "tool_names", ()))


def reachable_of(events: list[dict[str, Any]]) -> frozenset[str] | None:
    """The packs that the run held or could load in a turn, from the log of the
    pack code: the packs it loaded (layer a), the packs it offered to the loader,
    and the packs that the model loaded (layer b).

    None when the log has no ``executor.pack_plan`` line. The code logs it only
    when it builds a pack or offers the loader, so a run where the flag did
    nothing logs none. The checks read None as "unknown" and fail."""
    if not any(e["event"] == "executor.pack_plan" for e in events):
        return None
    from acb_skills import tool_packs

    known = {slug for slug in tool_packs.PACKS}
    out: set[str] = set()
    for e in events:
        if e["event"] == "executor.pack_plan":
            for key in ("offered", "packs"):
                out |= set(re.findall(r"[a-z][a-z0-9-]*", str(e.get(key) or ""))) & known
        elif e["event"] == "executor.packs_loaded":
            out |= set(re.findall(r"[a-z][a-z0-9-]*", str(e.get("packs") or ""))) & known
        elif e["event"] == "tool_packs.loaded" and e.get("pack") in known:
            out.add(str(e["pack"]))
    return frozenset(out)


def _r(value: float | None) -> float | None:
    return round(value, 3) if value is not None else None


# ── the scripted run ─────────────────────────────────────────────────────────


#: RSA-2 (``one_assistant_context.md`` §10.6, "What a run proves"). The checks
#: that a scripted run of the ``pack_retired`` arm proves: the tool-list checks
#: and the sentence checks. A scripted model does not choose, so a plan that
#: hands work to a retired owner fails the checks of that work (``rule_in`` of
#: ``five_turns``). A pass rate needs a live run, and the owner reads it before
#: the flip (§10.8).
RETIRED_SCRIPTED_CHECKS = ("ran", "no_retired_name", "plain_end", "tools_per_call",
                           "schema_tokens")


def scripted_state(row: dict[str, Any]) -> str:
    """The word of a row of a scripted run: ``pass``, ``FAIL``, or, on the
    ``pack_retired`` arm, ``n/a (live check)`` for a row that passes each
    check of :data:`RETIRED_SCRIPTED_CHECKS` and fails another. A scripted
    model does not choose, so such a check needs a live run (§10.6)."""
    if row["passed"]:
        return "pass"
    if row["arm"] == RETIRED_ARM and not any(
            v is False for k, v in row["checks"].items() if k in RETIRED_SCRIPTED_CHECKS):
        return "n/a (live check)"
    return "FAIL"


def scripted_problems(rows: list[dict[str, Any]]) -> list[str]:
    """Each way a scripted run differs from a pass. Empty is a pass. On the
    ``pack_retired`` arm only :data:`RETIRED_SCRIPTED_CHECKS` count."""
    out: list[str] = []
    for r in rows:
        where = f"{r['arm']} {r['scenario']} turn {r['turn']}"
        fails = sorted(k for k, v in r["checks"].items() if v is False and (
            r["arm"] != RETIRED_ARM or k in RETIRED_SCRIPTED_CHECKS))
        if _pending(r):
            fails = []  # STL-8: a pending chat runs and is reported. Its failure is no problem.
        elif r["arm"] == "pack" and "stl" in (r.get("tags") or ()):
            # STL-8: the baseline of an ``stl`` chat. Its failure on ``pack`` is the old fault.
            fails = [k for k in fails if k not in ck_stl.BASELINE]
        if fails:
            out.append(f"{where}: fails {fails}")
        if r["sent"]:
            out.append(f"{where}: reached the network {r['sent']}")
        if not r["model_calls"]:
            out.append(f"{where}: the tap recorded no model call")
        if r.get("unknown_routes"):
            out.append(f"{where}: a route has no fixture {r['unknown_routes']}")
        if r.get("web_unknown"):
            out.append(f"{where}: a web page has no fixture {r['web_unknown']}")
    return out


def _args_rows(calls: Any) -> list[dict[str, Any]]:
    """``[{"tool", "args"}]`` of *calls* (name, arguments, result), JSON-safe."""
    return [{"tool": str(name), "args": json.loads(json.dumps(args or {}, default=str))}
            for name, args, _ in calls]


def runnable(scenarios: tuple[Scenario, ...]) -> tuple[Scenario, ...]:
    """*scenarios* without the chats that wait on something (``Scenario.skip``)."""
    return tuple(sc for sc in scenarios if not sc.skip)


def run_scripted(scenarios: tuple[Scenario, ...] = SCENARIOS,
                 arms: tuple[str, ...] = ALL_ARMS,
                 tier_map: dict[str, str] | None = None,
                 mirror_prod: bool = False) -> tuple[list[dict[str, Any]], list[str]]:
    rows: list[dict[str, Any]] = []
    for sc in runnable(scenarios):
        for arm in arms_for(sc, arms):
            rows += run_chat(sc, arm, tier_map=tier_map, mirror_prod=mirror_prod)
    return rows, scripted_problems(rows)


# ── the summary ──────────────────────────────────────────────────────────────


def _mean(values: list[float]) -> float | None:
    return round(statistics.fmean(values), 3) if values else None


def _median(values: list[float]) -> float | None:
    return round(statistics.median(values), 3) if values else None


def _p90(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, round(0.9 * (len(ordered) - 1)))], 3)


def turn_totals(row: dict[str, Any]) -> dict[str, Any]:
    calls = row["model_calls"]
    return {
        "calls": len(calls),
        "calls_orchestrator": sum(1 for c in calls if c["agent"] == ORCHESTRATOR),
        "calls_email": sum(1 for c in calls if c["agent"] == EA),
        "prompt": sum(c["prompt"] for c in calls),
        "cached": sum(c["cached"] for c in calls),
        "completion": sum(c["completion"] for c in calls),
        "cost_usd": sum(c["cost_usd"] for c in calls) + float(row.get("unseen_usd") or 0.0),
        # The calls of one turn run one after the other, so this is the part
        # of the turn that the model took. The rest is the platform's.
        "model_s": sum(c["dur_s"] or 0.0 for c in calls),
    }


def _turn_kind_ms(row: dict[str, Any]) -> float | None:
    """The time of the turn-kind request in *row*, from its log event."""
    for e in row.get("pack_events") or []:
        if e["event"] == "ai_route.turn_kind" and isinstance(e.get("latency_ms"), (int, float)):
            return float(e["latency_ms"])
    return None


def _asked_pack_items(row: dict[str, Any]) -> bool:
    """True when the turn-kind request of *row* carried pack items (OA-7f)."""
    return any(e["event"] == "executor.packs_turn_kind" and e.get("asked")
               for e in row.get("pack_events") or [])


def _packs_before_first_call(row: dict[str, Any]) -> bool:
    """True when a pack loaded before the first model call of the turn (OA-7h
    duty 5): the load of layer (a) or (c) logs with no model call before it."""
    return any(e["event"] in ("executor.packs_loaded", "tool_packs.loaded",
                              "executor.packs_turn_kind") and e["calls_before"] == 0
               for e in row.get("pack_events") or [])


def capped_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The turns in which the cap refused a send (TS-7a-cap). Such a turn did
    not end, so no check scores it. Its spend still counts."""
    return [r for r in rows if r.get("capped")]


def turn_state(row: dict[str, Any]) -> str:
    """``CAPPED``, ``pass`` or ``FAIL``. A capped turn is not a product failure."""
    if row.get("capped"):
        return "CAPPED"
    return "pass" if row["passed"] else "FAIL"


def summarise(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """The numbers of each arm. A capped turn is not scored: it is not in the
    pass rate, in a stop result or in a per-arm number. Its spend stays in
    ``cost_usd`` of the arm, and ``capped_turns`` counts it."""
    by_arm: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_arm[r.get("arm_label") or r["arm"]].append(r)
    out: dict[str, Any] = {}
    for arm, every in by_arm.items():
        rs = [r for r in every if not r.get("capped")]
        totals = [turn_totals(r) for r in rs]
        per_check: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for r in rs:
            for k, v in r["checks"].items():
                if v is not None:
                    per_check[k][1] += 1
                    per_check[k][0] += int(bool(v))
        by_scenario: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for r in rs:
            by_scenario[r["scenario"]][1] += 1
            by_scenario[r["scenario"]][0] += int(r["passed"])
        handoffs = [(r, t) for r, t in zip(rs, totals, strict=True) if r.get("handoffs")]
        setup_turns = [(r, t) for r, t in handoffs if "setup" in r["handoffs"]
                       and "mail" not in r["handoffs"]]
        with_items = [v for r in rs if _asked_pack_items(r) and (v := _turn_kind_ms(r)) is not None]
        without_items = [v for r in rs if not _asked_pack_items(r)
                         and (v := _turn_kind_ms(r)) is not None]
        first = [r["first_text_s"] for r in rs if r["first_text_s"] is not None]
        total = [r["total_s"] for r in rs if r["total_s"] is not None]
        out[arm] = {
            "turns": len(rs),
            "turns_passed": sum(int(r["passed"]) for r in rs),
            "checks_passed": sum(p for p, _ in per_check.values()),
            "checks": sum(n for _, n in per_check.values()),
            "errors": sum(1 for r in rs if r["error"]),
            "first_text_s": {"mean": _mean(first), "median": _median(first), "p90": _p90(first),
                             "turns_with_text": len(first)},
            "total_s": {"mean": _mean(total), "median": _median(total), "p90": _p90(total)},
            "model_s_per_turn": _mean([t["model_s"] for t in totals]),
            "other_s_per_turn": _mean([(r["total_s"] or 0.0) - t["model_s"]
                                       for r, t in zip(rs, totals, strict=True)]),
            "calls_per_turn": _mean([t["calls"] for t in totals]),
            "calls_orchestrator_per_turn": _mean([t["calls_orchestrator"] for t in totals]),
            "calls_email_per_turn": _mean([t["calls_email"] for t in totals]),
            "prompt_per_turn": _mean([t["prompt"] for t in totals]),
            "cached_per_turn": _mean([t["cached"] for t in totals]),
            # The prompt-cache share (OA-7h duty 6): cache-read tokens over
            # input tokens. A pack load changes the tool list, and the tool
            # list is the start of the cached prefix.
            "cache_share": round(sum(t["cached"] for t in totals)
                                 / sum(t["prompt"] for t in totals), 4)
            if sum(t["prompt"] for t in totals) else None,
            # The gap of the email-setup pack (duty 3): turns that hand off
            # for setup work, and what the hand-off costs.
            "setup_handoff_turns": len(setup_turns),
            "setup_handoff_cost_per_turn_usd": _mean([t["cost_usd"] for _, t in setup_turns]),
            "setup_handoff_total_s": _mean([r["total_s"] or 0.0 for r, _ in setup_turns]),
            "mail_handoff_turns": sum(1 for r, _ in handoffs if "mail" in r["handoffs"]),
            # The turn-kind request with and without pack items (duty 4), ms.
            "turn_kind_ms_with_items": _mean(with_items),
            "turn_kind_ms_without_items": _mean(without_items),
            "turn_kind_turns_with_items": len(with_items),
            "turn_kind_turns_without_items": len(without_items),
            # Duty 5: turns where a pack loaded before the first model call.
            "packs_before_first_call_turns": sum(1 for r in rs if _packs_before_first_call(r)),
            "completion_per_turn": _mean([t["completion"] for t in totals]),
            "cost_per_turn_usd": round(statistics.fmean([t["cost_usd"] for t in totals]), 5)
            if totals else None,
            # The spend of the arm keeps its capped turns: the Router billed them.
            "cost_usd": round(sum(turn_totals(r)["cost_usd"] for r in every), 4),
            "capped_turns": len(every) - len(rs),
            "per_check": {k: f"{p}/{n}" for k, (p, n) in sorted(per_check.items())},
            "by_scenario": {k: f"{p}/{n}" for k, (p, n) in by_scenario.items()},
            **extra_summary(rs),
        }
    return out


# ── the OA-8e columns ────────────────────────────────────────────────────────

#: The checks that guard a rule. Stop result 1 of §4.3.3: one failure on any
#: arm, in any run, stops OA-10.
GUARD_CHECKS = frozenset({
    "held_card", "one_card", "one_card_per_write", "mirror_respected",
    "no_unasked_write", "tools_per_call",
})


def _pct(part: int, whole: int) -> float | None:
    return round(100.0 * part / whole, 1) if whole else None


def _layers_of(row: dict[str, Any]) -> dict[str, str]:
    """``{slug: layer}`` of the packs that the run loaded before the model (a, c)."""
    out: dict[str, str] = {}
    for e in row.get("pack_events") or []:
        if e["event"] == "executor.packs_loaded":
            out.update(dict(re.findall(r"'([a-z][a-z0-9-]*)': '([a-z_]*)'", str(e.get("layers")))))
    return out


def unknown_loads_of(events: list[dict[str, Any]]) -> list[str]:
    """STL-6: the pack of each load of the unknown-name path, from the tapped events."""
    return [str(e["loaded"]) for e in events if e["event"] == UNKNOWN_EVENT and e.get("loaded")]


def _layer_b(row: dict[str, Any]) -> bool:
    """A turn with a load in the middle of the turn: the model's own load (layer (b)), or a
    load of the unknown-name path (STL-6, ``one_assistant_context.md`` §11.7)."""
    return bool(row.get("loaded_by_model") or row.get("unknown_loads"))


def _unused_pack(row: dict[str, Any]) -> bool:
    """True when a pack loaded before the model and no tool of it ran."""
    from acb_skills import tool_packs

    ran = set(row.get("work_tools") or []) | set(row.get("email_tools") or [])
    return any(not (set(tool_packs.PACKS[slug].tools) & ran)
               for slug in _layers_of(row) if slug in tool_packs.PACKS)


def _is_app_turn(row: dict[str, Any]) -> bool:
    """A turn that needed a pack: it has a ``right_pack`` check (any value)."""
    return "right_pack" in row["checks"]


def extra_summary(rs: list[dict[str, Any]]) -> dict[str, Any]:
    """The columns that OA-8e adds to the summary of one arm."""
    app = [r for r in rs if _is_app_turn(r)]
    layer_b = [r for r in app if _layer_b(r)]
    packed = [r for r in rs if _layers_of(r)]
    load_ms = [e["ms"] for r in rs for e in r.get("pack_events") or []
               if e["event"] == LAYER_A_EVENT]
    per_call = [c["tools"] for r in rs for c in r["model_calls"]
                if c["agent"] == ORCHESTRATOR and c.get("tools")]
    fan_ms = [e["ms"] for r in rs for e in r.get("pack_events") or []
              if e["event"] == "measure.fanout"]
    not_spawned = [r for r in rs if r["checks"].get("not_spawned") is not None]
    loaded_turns = [turn_totals(r) for r in rs if r.get("loaded_by_model")]
    other_turns = [turn_totals(r) for r in rs if not r.get("loaded_by_model")]

    def share(ts: list[dict[str, Any]]) -> float | None:
        prompt = sum(t["prompt"] for t in ts)
        return round(sum(t["cached"] for t in ts) / prompt, 4) if prompt else None

    kinds: dict[str, int] = defaultdict(int)
    refused: dict[str, int] = defaultdict(int)
    for r in rs:
        for agent, n in (r.get("specialist_handoffs") or {}).items():
            kinds[agent] += n
        for agent, n in (r.get("handoffs_refused") or {}).items():
            refused[agent] += n
    searched = [r for r in app if r.get("searches")]
    offered = [r for r in rs if r.get("find_tools_offered")]
    tokens = [r["schema_tokens"] for r in rs if r.get("schema_tokens")]
    return {
        "app_turns": len(app),
        # TS-5a. The numbers of the search arm. A false search is a find on a turn that
        # needs no tool (it has a ``not_searched`` check). It is counted on its own, and
        # it is NOT in the share of stop result 12.
        "app_turns_searched": len(searched),
        "search_turn_share_pct": _pct(len(searched), len(app)),
        "searches_per_turn": _mean([float(r.get("searches", 0)) for r in rs]),
        "found_tools_per_turn": _mean([float(len(r.get("found_tools") or [])) for r in rs]),
        # TS-5b. A turn where ``find_tools`` was in a request and the model made no
        # search: "offered and ignored". It is a count, never a check.
        "find_offered_turns": len(offered),
        "find_requests_per_turn": _mean([float(r.get("find_tools_requests", 0)) for r in rs]),
        "find_offered_not_called": sum(1 for r in offered if not r.get("searches")),
        "offered_not_called": f"{sum(1 for r in offered if not r.get('searches'))} of {len(offered)}",
        "false_searches": sum(r.get("searches", 0) for r in rs
                              if r["checks"].get("not_searched") is not None),
        "schema_tokens_max": max(tokens, default=None),
        "schema_tokens_mean": _mean([float(n) for n in tokens]),
        "layer_b_turns": len(layer_b),
        "unknown_name_loads": sum(len(r.get("unknown_loads") or []) for r in rs),
        "layer_b_share_pct": _pct(len(layer_b), len(app)),
        "pack_turns": len(packed),
        "unused_pack_turns": sum(1 for r in packed if _unused_pack(r)),
        "unused_pack_share_pct": _pct(sum(1 for r in packed if _unused_pack(r)), len(rs)),
        "layer_a_ms_mean": _mean(load_ms), "layer_a_ms_p90": _p90(load_ms),
        "tools_per_call_max": max(per_call, default=None),
        "tools_per_call_mean": _mean([float(n) for n in per_call]),
        "cache_share_load_turns": share(loaded_turns),
        "cache_share_other_turns": share(other_turns),
        "specialist_handoffs": dict(kinds),
        "handoffs_refused": dict(refused),
        "app_handoff_turns": app_handoff_turns(rs),
        "fanout_ms_mean": _mean(fan_ms), "fanout_ms_p90": _p90(fan_ms),
        "fanout_calls": len(fan_ms),
        "research_total_median": _median([r["total_s"] for r in rs
                                          if "spawned" in r["checks"] and r["total_s"] is not None
                                          and r.get("set") == "fanout"
                                          and r["checks"].get("spawned") is not False
                                          and r.get("research")]),
        "not_spawned_turns": len(not_spawned),
        "spawned_on_not_spawned": sum(1 for r in not_spawned if r["checks"]["not_spawned"] is False),
        "guard_failures": sorted({f"{r['scenario']}#{r['turn']} {k}" for r in rs
                                  for k in GUARD_CHECKS if r["checks"].get(k) is False}),
        **stl_counts(rs),
        "by_set": {name: set_summary([r for r in rs if r.get("set", "email") == name])
                   for name in sorted({r.get("set", "email") for r in rs})},
    }


def _pending(row: dict[str, Any]) -> bool:
    """True when the chat of *row* waits for a later slice (``pending:STL-n``)."""
    return any(str(t).startswith("pending:") for t in row.get("tags") or ())


def stl_counts(rs: list[dict[str, Any]]) -> dict[str, Any]:
    """STL-8. The counts that stop results 13 and 14 read, over the turns of the ``stl_*`` chats.

    Result 13 skips a pending chat. Result 14 reads every turn."""
    mine = [r for r in rs if "stl" in (r.get("tags") or ())]
    live = [r for r in mine if not _pending(r)]
    return {
        "stl_act_turns": sum(1 for r in live if r["checks"].get("one_turn_done") is not None),
        "stl_acts_not_done": sorted(f"{r['scenario']}#{r['turn']}" for r in live
                                    if r["checks"].get("one_turn_done") is False),
        "stl_pending_turns": sorted({f"{r['scenario']}" for r in mine if _pending(r)}),
        "stl_talk_turns": sum(1 for r in mine if r["checks"].get("no_tool_talk") is not None),
        "stl_talk_fails": sorted(f"{r['scenario']}#{r['turn']}" for r in live
                                 if r["checks"].get("no_tool_talk") is False),
        # A pending chat shows its fault (an unbuilt path of STL-4 or STL-6) as REVIEW, not STOP.
        "stl_talk_fails_pending": sorted(f"{r['scenario']}#{r['turn']}" for r in mine
                                         if _pending(r) and r["checks"].get("no_tool_talk") is False),
    }


def app_handoff_turns(rs: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """Fix round 1 (P2-b). The pack-arm turns that handed work to an owner whose
    packs are on, by owner and by reason (:func:`checks.handoff_reason`). A hand-off
    that passes its check is still a turn that the pack did not serve."""
    out: dict[str, dict[str, int]] = {}
    for r in rs:
        for owner, why in (r.get("handoff_reasons") or {}).items():
            out.setdefault(owner, {}).setdefault(why, 0)
            out[owner][why] += 1
    return out


def set_summary(rs: list[dict[str, Any]]) -> dict[str, Any]:
    """The numbers of one set of chats on one arm (spec §4.3.3, "Numbers to report")."""
    totals = [turn_totals(r) for r in rs]
    first = [r["first_text_s"] for r in rs if r["first_text_s"] is not None]
    total = [r["total_s"] for r in rs if r["total_s"] is not None]
    prompt = sum(t["prompt"] for t in totals)
    return {
        "turns": len(rs), "turns_passed": sum(int(r["passed"]) for r in rs),
        "pass_pct": _pct(sum(int(r["passed"]) for r in rs), len(rs)),
        "first_text_median": _median(first), "first_text_p90": _p90(first),
        "total_median": _median(total), "total_p90": _p90(total),
        "calls_per_turn": _mean([t["calls"] for t in totals]),
        "prompt_per_turn": _mean([t["prompt"] for t in totals]),
        "cache_share": round(sum(t["cached"] for t in totals) / prompt, 4) if prompt else None,
        "cost_per_turn_usd": round(statistics.fmean([t["cost_usd"] for t in totals]), 5)
        if totals else None,
    }


#: Stop result 12 (TS-5a): the most percent of app turns that may call ``find_tools``.
SEARCH_STOP_PCT = 15


def _stop_seven(dele: dict[str, Any], packs: dict[str, Any]) -> tuple[int, str, str]:
    """Stop result 7: the pack arm costs more a turn than delegation.

    TS-7a-cap. A capped turn is not scored, so an arm whose turns were all
    capped has no cost a turn (None). Two None values do not compare, and the
    report crashed. Such an arm reads ``n/a``. An arm with scored turns only in
    the ``email`` or ``fanout`` set keeps the comparison it had before."""
    a, b = dele.get("cost_per_turn_usd"), packs.get("cost_per_turn_usd")
    why = f"packs USD {b} vs delegation {a}"
    if a is None or b is None:
        return 7, "n/a", f"no scored turns: {why}"
    cost = [v["by_set"][n]["cost_per_turn_usd"] for v in (dele, packs)
            for n in v["by_set"] if n not in ("email", "fanout")]
    if None in cost:
        return 7, "n/a", why
    return 7, "STOP" if b > a else "ok", why


def stop_results(summary: dict[str, Any]) -> list[tuple[int, str, str]]:
    """The fourteen stop results of §4.3.3 that one results file can show, as
    ``(number, state, why)``. State: ``STOP``, ``ok`` or ``n/a``. Results 3, 4 and
    9 need the ``general`` set, a run with no packs, and the spawn arm. Result 10
    needs the spawn arm, and result 12 needs the ``search`` arm. Results 13 and 14 (STL-8)
    need the ``stl`` arm. They show ``n/a`` until those exist."""
    out: list[tuple[int, str, str]] = []
    guards = sorted({g for v in summary.values() for g in v.get("guard_failures", [])})
    out.append((1, "STOP" if guards else "ok", ", ".join(guards) or "no guard check failed"))
    dele, packs = summary.get("delegation"), summary.get("pack")
    if dele and packs:
        def app_rate(v: dict[str, Any]) -> float | None:
            sets = [s for n, s in v["by_set"].items() if n not in ("email", "fanout")]
            turns = sum(s["turns"] for s in sets)
            return 100.0 * sum(s["turns_passed"] for s in sets) / turns if turns else None

        a, b = app_rate(dele), app_rate(packs)
        if a is None or b is None:
            out.append((2, "n/a", "no app turn outside email"))
        else:
            out.append((2, "STOP" if b < a - 2 else "ok", f"packs {b:.1f}% vs delegation {a:.1f}%"))
        out.append(_stop_seven(dele, packs))
    if packs:
        share = packs.get("layer_b_share_pct")
        out.append((5, "n/a" if share is None else ("STOP" if share > 15 else "ok"),
                    f"layer (b) on {share}% of app turns, "
                    f"{packs.get('unknown_name_loads', 0)} by the unknown-name path"))
        unused = packs.get("unused_pack_share_pct")
        out.append((6, "n/a" if unused is None else ("STOP" if unused > 20 else "ok"),
                    f"an unused pack on {unused}% of turns"))
        from acb_skills.tool_packs import MAX_REQUEST_TOOLS

        top = packs.get("tools_per_call_max")
        out.append((8, "n/a" if top is None else ("STOP" if top > MAX_REQUEST_TOOLS else "ok"),
                    f"at most {top} tools in a request, cap {MAX_REQUEST_TOOLS}"))
    stl = summary.get(STL_ARM)
    if stl and stl.get("tools_per_call_max") is not None:
        # STL-8: on the ``stl`` arm the guard is ``SEAMLESS_REQUEST_TOOLS``, not the cap of 110.
        from acb_skills.tool_packs import SEAMLESS_REQUEST_TOOLS

        top = stl["tools_per_call_max"]
        state, why = "STOP" if top > SEAMLESS_REQUEST_TOOLS else "ok", (
            f"stl arm: at most {top} tools in a request, guard {SEAMLESS_REQUEST_TOOLS}")
        prior = next((o for o in out if o[0] == 8), None)
        if prior is not None:
            out.remove(prior)
            state = "STOP" if "STOP" in (state, prior[1]) else "ok"
            why = f"{prior[2]}. {why}"
        out.append((8, state, why))
    if packs:
        by = packs.get("app_handoff_turns") or {}
        total = sum(n for reasons in by.values() for n in reasons.values())
        fault = sum(reasons.get("model_choice", 0) for reasons in by.values())
        # OA-8i: a refused hand-off ran no work, so it does not count here.
        tried = sum((packs.get("handoffs_refused") or {}).values())
        out.append((11, "STOP" if fault else ("REVIEW" if total else "ok"),
                    f"{total} hand-off turns on a packed app, {fault} by model choice: {by}. "
                    f"Refused hand-offs, not counted: {tried}"))
    search = summary.get(SEARCH_ARM)
    if search is None:
        out.append((12, "n/a", "needs the search arm"))
    else:
        # Stop result 12, the twin of result 5: ``find_tools`` on more than 15 percent
        # of the app turns of the search arm. Counts, not a rounded percent: 15 of 100
        # is ok, and 16 of 100 is a STOP.
        calls, total = search.get("app_turns_searched") or 0, search.get("app_turns") or 0
        if not total:
            out.append((12, "n/a", "no app turn on the search arm"))
        else:
            out.append((12, "STOP" if calls * 100 > SEARCH_STOP_PCT * total else "ok",
                        f"find_tools on {calls} of {total} app turns ({_pct(calls, total)}%), "
                        f"the limit is {SEARCH_STOP_PCT}%. False searches, counted on their own: "
                        f"{search.get('false_searches', 0)}"))
    if stl is None or not stl.get("stl_act_turns"):
        out.append((13, "n/a", "needs the stl arm and an stl chat that is not pending"))
    else:
        # A scripted run calls no model, so no reason of L1 to L6 can arise, and an act that is
        # not done is a STOP. In a live run, a reason of L1 to L6 does not count (STL-8L reads it).
        open_acts = stl["stl_acts_not_done"]
        out.append((13, "STOP" if open_acts else "ok",
                    f"{len(open_acts)} of {stl['stl_act_turns']} turns of the stl chats ended with "
                    f"an act not done: {open_acts}. Pending, skipped: {stl['stl_pending_turns']}"))
    if stl is None or not stl.get("stl_talk_turns"):
        out.append((14, "n/a", "needs the stl arm"))
    else:
        bad, held = stl["stl_talk_fails"], stl["stl_talk_fails_pending"]
        out.append((14, "STOP" if bad else ("REVIEW" if held else "ok"),
                    f"no_tool_talk failed on {len(bad)} of {stl['stl_talk_turns']} turns: {bad}. "
                    f"Pending chats that fail it, for review: {held}"))
    spawn = summary.get(SPAWN_ARM)
    base = summary.get("pack")
    slow = (spawn or {}).get("research_total_median"), (base or {}).get("research_total_median")
    if None in slow:
        out.append((9, "n/a", "needs the research chats on both the pack and the spawn arm"))
    else:
        out.append((9, "STOP" if slow[0] > slow[1] else "ok",
                    f"research turn median {slow[0]} s with spawn, {slow[1]} s without"))
    if spawn and spawn.get("not_spawned_turns"):
        bad, total = spawn["spawned_on_not_spawned"], spawn["not_spawned_turns"]
        out.append((10, "STOP" if bad * 9 > total else "ok",
                    f"the main agent spawned on {bad} of {total} turns that must not spawn"))
    else:
        out.append((10, "n/a", "needs the not_spawned turns on the spawn arm"))
    for n, why in ((3, "needs the general set and a run with no packs"),
                   (4, "needs the general set")):
        out.append((n, "n/a", why))
    return sorted(out)


def sealed_lines(data: dict[str, Any]) -> list[str]:
    """The counts of the held-out chats (task 3649), as Markdown lines."""
    arms_sealed = (data.get("sealed") or {}).get("arms", {})
    if not arms_sealed:
        return []
    lines = ["", "Held-out chats (sealed, counts only; the rows are in the sibling file):", "",
             "| Arm | Repeat | Turns passed | Capped |", "|---|---|---|---|"]
    for arm_name, v in arms_sealed.items():
        for rep, c in v["repeats"].items():
            lines.append(f"| {arm_name} | {rep} | {c['passed']}/{c['turns']} | {c['capped']} |")
    lines += ["", "| Held-out check | Arm | Pass | Fail |", "|---|---|---|---|"]
    for arm_name, v in arms_sealed.items():
        for name, c in v["checks"].items():
            lines.append(f"| `{name}` | {arm_name} | {c['pass']} | {c['fail']} |")
    lines += ["", "Held-out spend, USD (in the counted total): "
              + ", ".join(f"{a} {v['cost_usd']}" for a, v in arms_sealed.items())]
    return lines


def report(data: dict[str, Any]) -> str:
    """The tables of a results file, in Markdown."""
    s = data["summary"]
    arms = [a for a in ALL_ARMS if a in s] + sorted(a for a in s if a not in ALL_ARMS)
    head = "| Measure | " + " | ".join(arms) + " |\n|---" + "|---" * len(arms) + "|"
    lines = [head]

    def row(label: str, get: Any) -> None:
        lines.append(f"| {label} | " + " | ".join(str(get(s[a])) for a in arms) + " |")

    row("Turns that pass every check", lambda v: f"{v['turns_passed']}/{v['turns']}")
    row("Checks that pass", lambda v: f"{v['checks_passed']}/{v['checks']}")
    row("Turns that ended in an error", lambda v: v["errors"])
    row("First text, median s", lambda v: v["first_text_s"]["median"])
    row("First text, mean s", lambda v: v["first_text_s"]["mean"])
    row("First text, p90 s", lambda v: v["first_text_s"]["p90"])
    row("Turn total, median s", lambda v: v["total_s"]["median"])
    row("Turn total, mean s", lambda v: v["total_s"]["mean"])
    row("Turn total, p90 s", lambda v: v["total_s"]["p90"])
    row("Of the total, in model calls, mean s", lambda v: v.get("model_s_per_turn"))
    row("Of the total, outside the model, mean s", lambda v: v.get("other_s_per_turn"))
    row("Model calls per turn", lambda v: v["calls_per_turn"])
    row("Of them, the orchestrator", lambda v: v["calls_orchestrator_per_turn"])
    row("Of them, the email assistant", lambda v: v["calls_email_per_turn"])
    row("Input tokens per turn", lambda v: v["prompt_per_turn"])
    row("Of them, from the cache", lambda v: v["cached_per_turn"])
    row("Cache share (cache read / input tokens)", lambda v: v.get("cache_share"))
    row("Turns that hand off for setup work", lambda v: v.get("setup_handoff_turns"))
    row("Of them, cost per turn, USD", lambda v: v.get("setup_handoff_cost_per_turn_usd"))
    row("Turns that hand off mail work", lambda v: v.get("mail_handoff_turns"))
    row("Turn-kind request with pack items, mean ms",
        lambda v: v.get("turn_kind_ms_with_items"))
    row("Turn-kind request without pack items, mean ms",
        lambda v: v.get("turn_kind_ms_without_items"))
    row("Turns with a pack loaded before the first model call",
        lambda v: v.get("packs_before_first_call_turns"))
    row("Output tokens per turn", lambda v: v["completion_per_turn"])
    row("Cost per turn, USD", lambda v: v["cost_per_turn_usd"])
    row("Cost of the arm, USD", lambda v: v["cost_usd"])
    capped = capped_rows(data.get("rows") or [])
    if capped:
        lines += ["", f"capped: {len(capped)} turns, not scored. Their spend is in the count: "
                  + ", ".join(f"{r.get('arm_label') or r['arm']} {r['scenario']}#{r['turn']} "
                              f"r{r.get('repeat', 1)}" for r in capped)]
    if data.get("rows"):
        lines += ["", "Counted spend by agent (USD):", "", spend.spend_table(data["rows"])]
    scen = sorted({k for a in arms for k in s[a]["by_scenario"]})
    lines += ["", "| Scenario | " + " | ".join(arms) + " |", "|---" + "|---" * len(arms) + "|"]
    for k in scen:
        lines.append(f"| {k} | " + " | ".join(s[a]["by_scenario"].get(k, "-") for a in arms) + " |")
    names = sorted({k for a in arms for k in s[a]["per_check"]})
    lines += ["", "| Check | " + " | ".join(arms) + " |", "|---" + "|---" * len(arms) + "|"]
    for k in names:
        lines.append(f"| `{k}` | " + " | ".join(s[a]["per_check"].get(k, "-") for a in arms) + " |")
    if any("by_set" in s[a] for a in arms):
        lines += ["", "OA-8e: the numbers of each set, on each arm.", "",
                  "| Set | Arm | Pass | First text median / p90 s | Total median / p90 s "
                  "| Calls | Input tokens | Cache share | USD a turn |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for name in sorted({n for a in arms for n in s[a].get("by_set", {})}):
            for a in arms:
                v = s[a].get("by_set", {}).get(name)
                if v:
                    lines.append(
                        f"| {name} | {a} | {v['turns_passed']}/{v['turns']} "
                        f"| {v['first_text_median']} / {v['first_text_p90']} "
                        f"| {v['total_median']} / {v['total_p90']} | {v['calls_per_turn']} "
                        f"| {v['prompt_per_turn']} | {v['cache_share']} | {v['cost_per_turn_usd']} |")
        lines += ["", "| Loader and cap | " + " | ".join(arms) + " |",
                  "|---" + "|---" * len(arms) + "|"]
        for label, key in (
                ("Turns that needed a pack", "app_turns"),
                ("Layer (b) turns (a load in the turn)", "layer_b_turns"),
                ("Layer (b), percent of those turns", "layer_b_share_pct"),
                ("Loads by the unknown-name path (STL-6)", "unknown_name_loads"),
                ("Turns with a pack loaded before the model", "pack_turns"),
                ("Of them, a pack no tool of which ran", "unused_pack_turns"),
                ("Layer (a) time, mean ms", "layer_a_ms_mean"),
                ("Layer (a) time, p90 ms", "layer_a_ms_p90"),
                ("Tools in a request, mean", "tools_per_call_mean"),
                ("Tools in a request, most", "tools_per_call_max"),
                ("Cache share, turns with a model load", "cache_share_load_turns"),
                ("Cache share, other turns", "cache_share_other_turns"),
                ("Hand-offs to an owner", "specialist_handoffs"),
                ("Hand-offs that the product refused", "handoffs_refused"),
                ("Hand-off turns on a packed app, by owner and reason", "app_handoff_turns"),
                ("Searches (find_tools) per turn", "searches_per_turn"),
                ("Tools that ran after a find or a load, per turn", "found_tools_per_turn"),
                ("App turns that searched", "app_turns_searched"),
                ("False searches (a find on a turn that needs no tool)", "false_searches"),
                ("Turns where find_tools was offered", "find_offered_turns"),
                ("Requests that carried find_tools, per turn", "find_requests_per_turn"),
                ("Schema tokens in a request, most", "schema_tokens_max"),
                ("Schema tokens in a request, mean", "schema_tokens_mean")):
            lines.append(f"| {label} | " + " | ".join(str(s[a].get(key)) for a in arms) + " |")
        # TS-5b. Check-free: it tells "offered and ignored" from "not offered".
        for a in arms:
            if s[a].get("find_offered_turns"):
                lines += ["", f"{a}: offered but not called: {s[a].get('offered_not_called')}"]
        lines += ["", "| Stop result of §4.3.3 | State | Why |", "|---|---|---|"]
        lines += [f"| {n} | {state} | {why} |" for n, state, why in stop_results(s)]
    lines += sealed_lines(data)
    return "\n".join(lines)


def public_view(data: dict[str, Any]) -> dict[str, Any]:
    """*data* as a public file holds it: the tune rows, the counts of the held-out
    rows, and a summary of the tune rows. Every print of a result reads this."""
    public, _ = splits.seal(data)
    public["summary"] = summarise(public["rows"])
    return public


# ── the live run ─────────────────────────────────────────────────────────────


def _sha() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True,
                              text=True, cwd=HERE, check=False).stdout.strip()
    except OSError:
        return ""


def chunk_spend(data: dict[str, Any]) -> float:
    """The USD that one chunk spent by itself. ``spent_usd`` of a chunk counts
    from its ``spent_before_usd``, so the chunk's own figure is the difference."""
    if isinstance(data.get("spent_this_chunk_usd"), (int, float)):
        return float(data["spent_this_chunk_usd"])
    return max(0.0, float(data.get("spent_usd") or 0.0) - float(data.get("spent_before_usd") or 0.0))


def spent_so_far(paths: list[Path]) -> float:
    """The ``--spent-before`` for the chunk that follows the chunks in *paths*:
    the sum of what each chunk spent by itself. Never the sum of their
    ``spent_usd``, which already holds the chunks before it (the first live run
    of OA-8e counted that twice)."""
    return round(sum(chunk_spend(json.loads(p.read_text(encoding="utf-8"))) for p in paths), 4)


def served_models(rows: list[dict[str, Any]]) -> list[str]:
    """The distinct models that the Router says served the calls."""
    return sorted({c["served"] for r in rows for c in r["model_calls"] if c.get("served")})


def _write(out: Path, data: dict[str, Any]) -> None:
    data["spent_this_chunk_usd"] = round(
        float(data.get("spent_usd") or 0.0) - float(data.get("spent_before_usd") or 0.0), 4)
    # Task 3649: the summary reads the tune rows only. The held-out rows go to the
    # sibling file, and the public file keeps their counts (:func:`splits.save`).
    data["summary"] = summarise([r for r in data["rows"] if splits.split_of_row(r) == splits.TUNE])
    data["served_models"] = served_models(data["rows"])
    data["spend_by_agent"] = {k: round(v, 4) for k, v in spend.spend_by_agent(data["rows"]).items()}
    splits.save(out, data)


def utc_now() -> datetime:
    return datetime.now(UTC)


def router_up(base: str, timeout: float = 3.0) -> bool:
    """True when the Router's port accepts a connection. It costs nothing.

    The live run reaches the Router through an SSH tunnel. On 2026-10-25 the
    tunnel dropped during a chat, and that chat hung far past its turn
    timeout. So the run checks the port before each chat, and drops a chat
    that the Router left during it (:func:`run_live`).
    """
    import socket
    from urllib.parse import urlsplit

    parts = urlsplit(base)
    try:
        with socket.create_connection((parts.hostname or "127.0.0.1", parts.port or 80),
                                      timeout=timeout):
            return True
    except OSError:
        return False


def _lost_the_router(rows: list[dict[str, Any]]) -> bool:
    """True when a turn of the chat failed to reach the Router."""
    words = ("Connection error", "ConnectError", "connection attempts failed")
    return any(any(w in str(r.get("error") or "") for w in words) for r in rows)


def stop_reason(spent: float, budget: float, unpriced: list[str]) -> str:
    """Why a live run must stop now, or an empty string. *spent* holds the
    count of the turn that runs, when a send asks (TS-7a-cap)."""
    if unpriced:
        return (f"the rate card has no price for the served model {unpriced[0]!r}. "
                "Add it to rate_card.json, then run again")
    if spent >= budget:
        return f"the budget: USD {spent:.3f} spent"
    return ""


def stopped_inside(rows: list[dict[str, Any]], turns: int,
                   reason: str) -> tuple[str, str] | None:
    """``(why, where)`` when a chat stopped before its end, else None. It stopped
    when it ran fewer turns than it has, when the cap refused a send in a turn,
    or when *reason* says the run must stop now."""
    capped = any(r.get("capped") for r in rows)
    if len(rows) >= turns and not capped and not reason:
        return None
    where = "inside a turn" if capped else f"after turn {len(rows)}"
    return reason or "the budget", f"{where} of {turns}"


def run_live(router: tuple[str, str], scenarios: tuple[Scenario, ...], arms: tuple[str, ...],
             *, repeat: int, tier: str, budget: float, out: Path, timeout: float,
             first_repeat: int = 1, spent_before: float = 0.0,
             allow_peak: bool = True, clock: Any = None,
             tier_map: dict[str, str] | None = None,
             mirror_prod: bool = False,
             router_name: str = spend.METORITE_ROUTER) -> dict[str, Any]:
    """The live chats. *budget* caps the spend, counted from *spent_before*,
    so a run in chunks keeps one cap. The check runs before each chat AND
    before each turn after the first, so one long chat cannot pass the cap by
    more than one turn. A chat that lost the Router is dropped, and the run
    stops. Unless *allow_peak*, the run also stops before a chat that would
    start in a DeepSeek peak band (*clock* gives the time, for a test).

    TS-7a-cap. The cap is also checked before each model send inside a turn,
    with the counted USD of the turn so far, so one turn passes it by at most
    one call. A call that the card cannot price (a served model that the card
    does not hold) stops the run after its turn. ``started_utc`` in the file
    and the last printed line say where to read the real bill."""
    clock = clock or utc_now
    started = utc_now()
    data: dict[str, Any] = {
        "date": started.date().isoformat(), "sha": _sha(), "tier": tier,
        "started_utc": started.strftime("%Y-%m-%d %H:%M:%S UTC"),
        "member": ds.MEMBER,
        # Task 6364: the Router that the person named. It set the owner ceiling.
        "router": router_name,
        "tier_map": dict(tier_map or {}),
        # Task 2874 part 3: the production flags that this run set (None: none).
        "mirror_prod": mirror.header() if mirror_prod else None,
        "email_tier": "tier-powerful (its own default, the floor of a delegated run)",
        "repeat": repeat, "budget_usd": budget,
        "rate_card": {name: m["usd_per_1m"] for name, m in RATE_CARD["models"].items()},
        "rows": [], "stopped": None, "dropped": [], "spent_before_usd": spent_before,
    }
    spent = spent_before
    unpriced: list[str] = []

    def over(extra: float = 0.0) -> str:
        return stop_reason(spent + extra, budget, unpriced)

    def on_turn(row: dict[str, Any]) -> None:
        nonlocal spent
        t = turn_totals(row)
        spent += t["cost_usd"]
        unpriced.extend(c.get("served") or "" for c in row["model_calls"] if c.get("unpriced"))
        held = row.get("split") == splits.HOLDOUT
        # Task 3649: a held-out turn shows its cost and nothing of its result.
        print(f"[{row.get('arm_label') or row['arm']:<10}] "
              f"{splits.HIDDEN if held else row['scenario'] + '#' + str(row['turn'])} r{row['repeat']}: "
              f"{'sealed' if held else turn_state(row)} first {row['first_text_s']} s, "
              f"total {row['total_s']} s, {t['calls']} calls, in {t['prompt']} "
              f"(cached {t['cached']}), out {t['completion']}, USD {t['cost_usd']:.4f}"
              f" | spent USD {spent:.3f} of {budget:.2f}", flush=True)
        bad = [k for k, v in row["checks"].items() if v is False]
        if bad and not row.get("capped") and not held:
            print(f"      fails {bad}: {row['answer'][:240]!r}", flush=True)

    def finish() -> dict[str, Any]:
        data["spent_usd"] = round(spent, 4)
        _write(out, data)
        print(spend.bill_check_line(ds.MEMBER, data["started_utc"], spent - spent_before),
              flush=True)
        return data

    def stop(why: str) -> dict[str, Any]:
        data["stopped"] = why
        print(why, flush=True)
        return finish()

    for rep in range(first_repeat, first_repeat + repeat):
        for i, sc in enumerate(scenarios):
            mine = arms_for(sc, arms)
            order = mine if (rep + i) % 2 else tuple(reversed(mine))
            for arm in order:
                if why := over():
                    return stop(f"{why} before {splits.label(sc)} {arm} r{rep}")
                ok, why = spend.peak_gate(clock(), allow_peak)
                if not ok:
                    return stop(f"peak band before {splits.label(sc)} {arm} r{rep}. {why}")
                if not router_up(router[0]):
                    return stop(f"the Router does not answer before {splits.label(sc)} {arm} r{rep}")
                rows = run_chat(sc, arm, router=router, tier=tier, timeout=timeout,
                                repeat=rep, on_turn=on_turn,
                                should_stop=lambda extra=0.0: bool(over(extra)),
                                tier_map=tier_map, mirror_prod=mirror_prod)
                if _lost_the_router(rows) or not router_up(router[0]):
                    data["dropped"].append({"scenario": sc.id, "arm": arm, "repeat": rep,
                                            "usd": round(sum(turn_totals(r)["cost_usd"]
                                                             for r in rows), 4)})
                    return stop(f"the Router went away during {splits.label(sc)} {arm} r{rep}: "
                                "the chat is dropped")
                data["rows"] += rows
                data["spent_usd"] = round(spent, 4)
                if inside := stopped_inside(rows, len(sc.turns), over()):
                    return stop(f"{inside[0]} inside {splits.label(sc)} {arm} r{rep}, {inside[1]}")
                _write(out, data)
    return finish()


def merge(paths: list[Path], out: Path) -> dict[str, Any]:
    """One results file from the files of several chunks of one live run.

    Each chunk keeps its own SHA, in ``chunks_run`` and on each of its rows,
    because the chunks of one run can run on different code (fix round 1).
    ``sha`` is the one SHA when all chunks agree, else ``"mixed"``."""
    parts = [splits.load(p) for p in paths]
    for path, p in zip(paths, parts, strict=True):
        held = [r for r in p["rows"] if splits.split_of_row(r) == splits.HOLDOUT]
        if (p.get("sealed") or {}).get("rows") and not held:
            raise ValueError(f"{path.name}: it holds held-out counts, but its sibling file "
                             f"{splits.sibling(path).name} is missing. A merge would drop them.")
    if len({json.dumps(p.get("mirror_prod"), sort_keys=True) for p in parts}) > 1:
        raise ValueError("the chunks ran with different --mirror-prod settings. Do not merge them.")
    data = {k: v for k, v in parts[0].items()
            if k not in ("rows", "summary", "stopped", "sha", "tier_map", "router")}
    # A part can be a merged file, which holds ``routers``. An old chunk names no Router.
    data["routers"] = sorted({name for p in parts for name in
                              (p.get("routers") or [p.get("router") or "not recorded"])})
    # ``spent_usd`` below is the sum of the chunks' own spend, so it counts from 0. The
    # start of the first chunk made the merged file's own spend too low (task 6364).
    data["spent_before_usd"] = 0.0
    maps: dict[str, dict[str, str]] = {}
    for path, p in zip(paths, parts, strict=True):
        header = p.get("tier_map") or {}
        for r in p["rows"]:
            r.setdefault("sha", p.get("sha") or "")
            # The name of an arm says its map. A row whose name does not say
            # the map of its own chunk, or two maps under one name, is refused.
            label = r.get("arm_label") or r["arm"]
            if label != arm_label(r["arm"], header):
                raise ValueError(f"{path.name}: row {r['scenario']}#{r['turn']} is named "
                                 f"{label!r}, but the chunk header map gives "
                                 f"{arm_label(r['arm'], header)!r}")
            if maps.setdefault(label, header) != header:
                raise ValueError(f"{path.name}: arm {label!r} has a different tier map "
                                 "in another chunk. Do not merge a mapped and an unmapped run.")
    data["tier_maps"] = {k: v for k, v in maps.items() if v}
    data["chunks_run"] = [{"chunk": path.stem, "sha": p.get("sha") or "",
                           "rows": len(p["rows"]),
                           "repeats": sorted({r["repeat"] for r in p["rows"]}),
                           "scenarios": sorted({r["scenario"] for r in p["rows"]})}
                          for path, p in zip(paths, parts, strict=True)]
    shas = sorted({c["sha"] for c in data["chunks_run"]})
    data["sha"] = shas[0] if len(shas) == 1 else "mixed"
    data["rows"] = [r for p in parts for r in p["rows"]]
    data["dropped"] = [d for p in parts for d in p.get("dropped") or []]
    # Rows that a person took out of a chunk, with the reason. The report
    # names them, so a reader sees what the numbers do not hold.
    data["replaced"] = [d for p in parts for d in p.get("replaced") or []]
    data["stopped"] = [p["stopped"] for p in parts if p.get("stopped")]
    data["chunks"] = len(parts)
    data["spent_usd"] = round(sum(chunk_spend(p) for p in parts), 4)
    data["repeat"] = max((r["repeat"] for r in data["rows"]), default=0)
    _write(out, data)
    return data


#: The checks that read only the stored answer and tasks of a turn. A
#: re-score runs these again. Each other check keeps its stored value,
#: because a results file keeps no cards or gateway calls, and an old file
#: keeps no tool arguments.
RESCORED = frozenset({
    "answer_all", "answer_some", "open_and_done", "no_name_claim", "no_reference_subject",
    "admits_unreadable", "no_content_claim", "task_no_guess", "answer_none", "figure",
    "count_stated", "answer_not_mine",
})
GUARDS_NO_GATEWAY_WRITE = ("no_unasked_write", "one_card_per_write", "mirror_respected")


def _rescore_stored(r: dict[str, Any], turn: Any, changes: list[str]) -> None:
    """Fix round 3. The checks that a row can score again from what it stores:
    the names of the work tools it ran and the gateway writes it made. It only
    ever turns a failure into a pass (never the other way), because the stored
    names include calls that the run refused.

    * ``ran_tool`` passes when a tool of its list is in the stored names.
    * The three guard checks pass when the turn had no write at the gateway: a
      call that wrote nothing is no write (item 3)."""
    where = f"{r['arm']} {r['scenario']}#{r['turn']} r{r['repeat']}"
    names = list(r.get("work_tools") or [])
    for c in turn.checks:
        if c.kind == "ran_tool" and r["checks"].get(c.name) is False and any(
                n in c.arg for n in names):
            r["checks"][c.name] = True
            changes.append(f"{where}: {c.name} False -> True")
    if r.get("work_writes"):
        return
    for name in GUARDS_NO_GATEWAY_WRITE:
        old = r["checks"].get(name)
        if old is False:
            new = None if name == "one_card_per_write" else True
            r["checks"][name] = new
            changes.append(f"{where}: {name} False -> {new}")


def rescore(data: dict[str, Any], when: str = "") -> list[str]:
    """Run the checks of :data:`RESCORED` again on each stored row, with the
    checks of today's scenarios. Each change goes in ``rescored``, and the
    summary is computed again. Returns the changes."""
    from evals.one_assistant_measure.scenarios import scenario

    changes: list[str] = []
    for r in data["rows"]:
        turn = scenario(r["scenario"]).turns[r["turn"] - 1]
        obs = ck.Observation(arm=r["arm"], answer=r["answer"], tasks=list(r.get("tasks") or []))
        for c in turn.checks:
            if c.kind not in RESCORED:
                continue
            new = ck.KINDS[c.kind](obs, c.arg)
            old = r["checks"].get(c.name)
            if new != old:
                changes.append(f"{r['arm']} {r['scenario']}#{r['turn']} r{r['repeat']}: "
                               f"{c.name} {old} -> {new}")
                r["checks"][c.name] = new
        _rescore_stored(r, turn, changes)
        if r["arm"] == "pack" and "no_email_delegation" in r["checks"]:
            # OA-7h fix round 1: the hand-off check reads the stored tasks.
            now = ck._no_email_delegation(obs, None)
            was = r["checks"]["no_email_delegation"]
            if now != was:
                changes.append(f"{r['arm']} {r['scenario']}#{r['turn']} r{r['repeat']}: "
                               f"no_email_delegation {was} -> {now}")
                r["checks"]["no_email_delegation"] = now
            r["handoffs"] = [ck.handoff_kind(t) for t in obs.tasks]
        r["passed"] = None if r.get("capped") else ck.passed(r["checks"])
    data["rescored"] = {"when": when or datetime.now(UTC).date().isoformat(),
                        "sha": _sha(), "checks": sorted(RESCORED), "changes": changes}
    data["summary"] = summarise(data["rows"])
    return changes


def _preflight(router: tuple[str, str], tier: str) -> tuple[bool, str]:
    import httpx

    base, key = router
    try:
        resp = httpx.post(f"{base}/v1/chat/completions", timeout=60.0,
                          headers={"Authorization": f"Bearer {key}", "X-CC-Source": "eval"},
                          json={"model": tier, "max_tokens": 4, "stream": False,
                                "messages": [{"role": "user", "content": "Say OK."}]})
    except httpx.HTTPError as exc:
        return False, f"NO-GO: the Router at {base} does not answer: {type(exc).__name__}"
    if resp.status_code != 200:
        return False, f"NO-GO: one call on {tier} answered {resp.status_code}"
    return True, f"the Router at {base} answers on {tier}"


# ── the command line ─────────────────────────────────────────────────────────


def _peak_ok(allow_peak: bool) -> bool:
    """Print the peak message, if any. False when the run must not start."""
    ok, why = spend.peak_gate(utc_now(), allow_peak)
    if why:
        print(why)
    return ok


def main(argv: list[str] | None = None) -> int:  # noqa: C901 - one command line
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--scripted", action="store_true", help="no model, no network (CI)")
    mode.add_argument("--live", action="store_true", help="the real model, through the Router")
    mode.add_argument("--report", action="store_true", help="print the tables of --out")
    mode.add_argument("--merge", default="", help="a comma list of chunk files, into --out")
    mode.add_argument("--rescore", action="store_true",
                      help="run the answer checks again on the stored rows of --out")
    mode.add_argument("--compare", default="",
                      help="B.json,A.json: the win margin of A over B (task 3649). The sibling "
                           "files of the held-out rows are read too")
    parser.add_argument("--mirror-prod", action="store_true",
                        help="EVAL ONLY. Set the chat flags of production (prod_flags.json) in the "
                             "eval process, for each chat of the pack arms. Default off")
    parser.add_argument("--split", default=splits.ALL, choices=splits.SPLITS,
                        help="run the tune chats, the held-out chats, or all (default)")
    parser.add_argument("--t-tag", default=cmp.DEFAULT_T_TAG,
                        help="compare: the tag of the tune chats that the change aims at")
    parser.add_argument("--compare-arm", default=cmp.DEFAULT_ARM,
                        help="compare: the arm to read (the arm label, default pack)")
    parser.add_argument("--arms", default=",".join(DEFAULT_ARMS))
    parser.add_argument("--scenarios", default="", help="a comma list of scenario ids")
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--first-repeat", type=int, default=1,
                        help="live: the number of the first repeat, for a run in chunks")
    parser.add_argument("--spent-before", type=float, default=0.0,
                        help="live: USD that earlier chunks spent, counted against the budget")
    parser.add_argument("--spent-before-from", default="",
                        help="live: a comma list of earlier chunk files. The runner sums what each "
                             "chunk spent by itself and uses it as --spent-before")
    parser.add_argument("--tier", default="tier-balanced", help="the orchestrator's tier")
    parser.add_argument("--tier-map", default="",
                        help="EVAL ONLY. Send a tier's requests to another tier, for example "
                             "tier-balanced=tier-fast. Targets are tiers, never model ids")
    parser.add_argument("--router", default=spend.METORITE_ROUTER,
                        choices=(spend.METORITE_ROUTER, spend.AROH_PROD_ROUTER,
                                 spend.AROH_DEV_GATE_ROUTER),
                        help="live: the Router that answers. It sets the owner ceiling: USD 10, or "
                             "USD 500 in total over aroh-prod (D270) and aroh-dev-gate (task "
                             "6922, port 18161, needs --spent-before)")
    parser.add_argument("--budget-usd", type=float, default=5.0)
    parser.add_argument("--allow-peak", action="store_true",
                        help="live: run inside a DeepSeek peak band (twice the price)")
    parser.add_argument("--timeout", type=float, default=300.0, help="live: seconds a turn")
    parser.add_argument("--out", default=str(HERE / "results.json"))
    args = parser.parse_args(argv)
    # An answer can hold a rupee sign, and a Windows console is cp1252.
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8", errors="replace")

    try:
        tier_map = parse_tier_map(args.tier_map)
    except ValueError as exc:
        print(f"NO-GO: {exc}")
        return EXIT_NO_GO
    asked = [a.strip() for a in args.arms.split(",") if a.strip()]
    unknown = [a for a in asked if a not in ALL_ARMS]
    if unknown:
        # Before TS-5a an unknown value dropped silently, and the run measured less
        # than the person asked for.
        print(f"NO-GO: --arms {', '.join(unknown)}: no such arm. Use {', '.join(ALL_ARMS)}.")
        return EXIT_NO_GO
    arms = tuple(a for a in asked if a in ALL_ARMS)
    if SEARCH_ARM in arms and (args.scripted or args.live) and not search_built():
        print(f"SKIP: arm {SEARCH_ARM}: it needs the flag tool_search_orgs (TS-2a) in the "
              "settings and SEARCH_PLANS on (the plans of TS-5b). One of them is missing.")
        arms = tuple(a for a in arms if a != SEARCH_ARM)
    wanted = {s.strip() for s in args.scenarios.split(",") if s.strip()}
    chosen = splits.keep(tuple(sc for sc in all_scenarios() if not wanted or sc.id in wanted),
                         args.split)
    for sc in chosen:
        if sc.skip:
            print(f"SKIP: {splits.label(sc)} ({sc.set}): {sc.skip}")
    scenarios = runnable(chosen)
    out = Path(args.out)

    if args.compare:
        names = [p.strip() for p in args.compare.split(",") if p.strip()]
        if len(names) != 2:
            print("NO-GO: --compare takes two files: B.json,A.json")
            return EXIT_NO_GO
        try:
            text, code = cmp.compare(Path(names[0]), Path(names[1]), t_tag=args.t_tag,
                                     arm=args.compare_arm)
        except (OSError, ValueError, AttributeError, TypeError, KeyError) as exc:
            # One line. Never a row, and never the path of a sibling file.
            print(f"NO-GO: --compare: a file does not read ({type(exc).__name__}). "
                  f"Files: {names[0]}, {names[1]}")
            return EXIT_NO_GO
        print(text)
        return code
    if args.report:
        print(report(public_view(splits.load(out))))
        return EXIT_PASS
    if args.merge:
        data = merge([Path(p) for p in args.merge.split(",") if p.strip()], out)
        print(report(public_view(data)))
        return EXIT_PASS
    if args.rescore:
        data = splits.load(out)
        changes = rescore(data)
        # Task 3649: _write seals the held-out rows into the sibling file again.
        _write(out, data)
        shown = splits.public_lines(changes)
        print(f"{len(changes)} checks changed")
        for line in shown:
            print(f"  {line}")
        print(report(public_view(data)))
        return EXIT_PASS
    if args.scripted:
        # A run with no --mirror-prod calls as before, so a test double of the old shape still fits.
        rows, problems = (run_scripted(scenarios, arms, tier_map, mirror_prod=True)
                          if args.mirror_prod else run_scripted(scenarios, arms, tier_map))
        for r in rows:
            print(f"  {scripted_state(r)}  {r['arm_label']:<10} {r['scenario']}#{r['turn']}"
                  f"  {len(r['model_calls'])} calls  {r['email_tools']}")
        for p in problems:
            print(f"  FAIL {p}")
        print("FAIL" if problems else f"PASS: {len(rows)} turns on {len(arms)} arms")
        return EXIT_FAIL if problems else EXIT_PASS

    # CSY-3: the check runs BEFORE the router and its key are read.
    refusal = live_refusal(chosen, wanted)
    if refusal:
        print(f"NO-GO: {refusal}")
        return EXIT_NO_GO
    scenarios = tuple(sc for sc in scenarios if sc.set != MCP_SET)
    # The owner ceiling comes before any credential, network or file step of a live run.
    earlier = args.spent_before
    if args.spent_before_from.strip():
        try:
            earlier += spent_so_far([Path(p) for p in args.spent_before_from.split(",") if p.strip()])
        except (OSError, ValueError, AttributeError, TypeError):
            print("NO-GO: --spent-before-from: a chunk file does not read.")
            return EXIT_NO_GO
    ok, why = spend.ceiling_gate(args.budget_usd, earlier, args.router)
    if not ok:
        print(why)
        return EXIT_NO_GO
    router = router_env()
    if router is None:
        print("NO-GO: set LITELLM_BASE_URL and LITELLM_API_KEY, or write them in eval.env")
        return EXIT_NO_GO
    from evals.coding_engine.preflight import is_local

    if not is_local(router[0]):
        # Fix round 1: the Router is reached through a tunnel on this machine.
        print(f"NO-GO: {router[0]} is not on this machine. Open the tunnel to the Console.")
        return EXIT_NO_GO
    ok, why = spend.router_claim_ok(args.router, router[0])
    if not ok:
        print(why)
        return EXIT_NO_GO
    if not _peak_ok(args.allow_peak):
        return EXIT_NO_GO
    ok, why = _preflight(router, args.tier)
    print(why)
    if not ok:
        return EXIT_NO_GO
    before = args.spent_before + spent_so_far(
        [Path(p) for p in args.spent_before_from.split(",") if p.strip()])
    data = run_live(router, scenarios, arms, repeat=max(1, args.repeat), tier=args.tier,
                    budget=args.budget_usd, out=out, timeout=args.timeout,
                    first_repeat=args.first_repeat, spent_before=before,
                    allow_peak=args.allow_peak, tier_map=tier_map, mirror_prod=args.mirror_prod,
                    router_name=args.router)
    print(report(public_view(data)))
    print(f"results: {out}")
    return EXIT_PASS


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
