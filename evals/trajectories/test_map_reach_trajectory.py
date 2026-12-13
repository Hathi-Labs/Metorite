"""Golden trajectory: Mira reaches for the map when a question needs it (MAPS-1b-i).

Spec: ``project-docs/specs/ai_studio_rows/STU-MAPS.md``, MAPS-1b D5, done-when 9.
Task 6256. The owner asked on 2026-12-13 that the AI reaches for the map when a
question needs it, and picks the map that fits the question.

Each turn goes through the real layer (a) of the packs (``tool_packs.choose``) for
an org on ``MAPS_ORGS``, and then through the real ``show_map``. A scripted model
makes the calls, so this proves the path and never the choice of a live model:

1. Three place questions load the pack ``maps``, so the request offers
   ``show_map``. The scripted call draws ONE card ``map_card``, with the basemap
   that fits the question: points on the street map, figures by state on the
   outline map.
2. Three questions with no place load no ``maps`` pack, so the request offers no
   ``show_map``, and no card draws.

It is advisory, as each file of this folder is. A live model eval needs the
owner, because it costs more than USD 0.50. The blocking fences are
``tests/unit/test_map_pack_words.py`` and ``tests/unit/test_map_tools.py``.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")

from acb_common import bind_run_context, get_settings, run_context_scope
from acb_skills import crm_tools
from acb_skills import map_tools as mt
from acb_skills import skill_families as sf
from acb_skills import tool_packs as tp
from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context

ORG = "0f0f0f0f-0000-4000-8000-0000000000c3"
MEMBER = "asha@maps1b-eval.test"
A = "aaaaaaaa-1111-4111-8111-111111111111"
B = "bbbbbbbb-2222-4222-8222-222222222222"

#: The scripted model: for each question, the call that it makes when the request
#: offers ``show_map``, or None for a text answer.
SCRIPT: dict[str, dict[str, Any] | None] = {
    "show our customers on a map": {
        "source": json.dumps({"entity": "companies", "ids": [A, B]}), "title": "Customers"},
    "sales by state": {
        "regions": json.dumps({"Karnataka": 1200000, "Maharashtra": 800000}),
        "title": "Sales by state"},
    "where are our customer sites?": {
        "source": json.dumps({"entity": "companies", "ids": [A]}), "title": "Customer sites"},
    "summarise my unread email": None,
    "what is the state of the Acme deal?": None,
    "map the CSV columns to the CRM fields": None,
}

#: The golden: the pack, the call and the basemap of each turn.
GOLDEN: dict[str, tuple[bool, str | None]] = {
    "show our customers on a map": (True, "street"),
    "sales by state": (True, "outline"),
    "where are our customer sites?": (True, "street"),
    "summarise my unread email": (False, None),
    "what is the state of the Acme deal?": (False, None),
    "map the CSV columns to the CRM fields": (False, None),
}


@contextlib.contextmanager
def _turn(words: str) -> Iterator[None]:
    from acb_skills.memory_tools import _bind_memory_user_id, _unbind_memory_user_id

    with run_context_scope(), artifact_context_scope():
        bind_run_context(run_id="r-maps-eval", user=MEMBER, member_verified=True)
        bind_artifact_context(session_id="maps-eval", member=MEMBER, agent_name="orchestrator",
                              run_id="r-maps-eval", member_message=words)
        binding = _bind_memory_user_id(MEMBER)
        try:
            yield
        finally:
            _unbind_memory_user_id(binding)


@pytest.fixture
def box(monkeypatch: pytest.MonkeyPatch) -> asyncio.Queue[dict[str, Any]]:
    from orchestrator import executor

    s = get_settings()
    # Fix round 3: no token. ``crm_tools`` sends ``internal_auth_headers()``, which is
    # empty with no token, and the fake gateway checks none.
    for name, value in (("tool_packs", "*"), ("tool_packs_orgs", "*"), ("maps_orgs", ORG)):
        monkeypatch.setattr(s, name, value, raising=False)

    def handler(request: httpx.Request) -> httpx.Response:
        points = [{"id": A, "name": "Kaveri Foods", "lat": 12.97, "lng": 77.59,
                   "precision": "pin", "kind": None, "owner": "ravi@x.test"},
                  {"id": B, "name": "Shree Mills", "lat": 18.52, "lng": 73.86,
                   "precision": "city", "kind": None, "owner": "asha@x.test"}]
        return httpx.Response(200, json={"points": points})

    real = httpx.AsyncClient
    monkeypatch.setattr(crm_tools.httpx, "AsyncClient",
                        lambda *a, **k: real(*a, transport=httpx.MockTransport(handler), **k))
    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    monkeypatch.setattr(executor, "resolve_run_queue", lambda key=None: queue)
    return queue


def _offered(words: str) -> tuple[str, ...]:
    member = tp._member_part(MEMBER)
    turn = tp.PackTurn(ORG, "maps-eval", member, 1, (), words, True)
    choice = tp.choose(turn, allowed=tp.packs_on(ORG), base_tools=56)
    tools: list[str] = []
    for slug in choice.slugs:
        tools.extend(sf.SKILL_FAMILIES[slug]["tools"])
    return tuple(tools)


@pytest.mark.parametrize("words", list(GOLDEN))
async def test_mira_reaches_for_the_map_only_for_a_place_question(box, words) -> None:
    """Mutation: a bare "map" or "state" in the pack words, or no "by state" -> red."""
    offered = _offered(words)
    loads, basemap = GOLDEN[words]
    assert ("show_map" in offered) is loads, (words, offered)
    call = SCRIPT[words] if "show_map" in offered else None
    if call is None:
        assert box.empty(), "no card draws for a text answer"
        return
    with _turn(words):
        answer = await mt.show_map(**call)
    assert answer.startswith("Map shown"), answer
    event = box.get_nowait()
    assert event["name"] == "map_card" and box.empty()
    assert event["value"]["basemap"] == basemap
    assert "12.97" not in answer and "77.59" not in answer
