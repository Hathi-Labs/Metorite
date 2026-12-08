"""The map arm of the profiler eval (SEM-20e). See README.md.

Spec: ``project-docs/specs/semantic_model.md`` §10.13 and §15.8.

It drives the REAL ``profiler_types.map_types`` with a fake ``TypeSource``
and a caller that the run gives. The fake seams are the payer check, the
day counter and the cool-down. No network call and no model call happens in
this module: the caller is an argument, and ``acb_llm.decide`` is a guard.
The run is twice: ``connection.map_model`` off (the state has no closed
words of SEM-13b) and on.

``--check`` never imports this module. It needs the gateway.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any
from unittest import mock

import acb_llm
from acb_common import get_settings
from gateway import decide_features as df
from gateway.connections import profiler_decide as pd
from gateway.connections import profiler_types as pt
from gateway.crm_sync import map_pipeline as mp
from gateway.crm_sync import note_labels

from evals.semantic.profiler import checks
from evals.semantic.profiler.map_servers import FAKE_TYPES, MAP_SERVERS, MapServer

ORG = "5e000014-0000-4000-8000-00000000000c"
PAYER = "admin@semantic-eval.test"
SURE = 0.9

#: ``(state entity) -> type id or "unmapped"``. A scripted caller reads the
#: key and the fields of the entity that the request sent, and nothing else.
Chooser = Callable[[Mapping[str, Any]], str]


class FakeSource:
    """A ``TypeSource`` with the fake list."""

    def core_types(self) -> Mapping[str, str]:
        return dict(FAKE_TYPES)

    def pack_types(self, pack_id: str) -> None:
        return None

    def chosen_pack(self, org: str) -> None:
        return None


@dataclass
class ArmResult:
    arm: str
    pairs: list[tuple[str, str]] = field(default_factory=list)
    sent: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)

    def scores(self) -> dict[str, Any]:
        return checks.map_scores(self.pairs)


def scripted_caller(chooser: Chooser, sent: list[str]) -> Callable[..., Awaitable[Any]]:
    """A caller in the place of ``profiler_decide._ask``. It records each
    request as JSON, then answers each question from *chooser*."""

    async def _ask(member: str, requests: Sequence[tuple[Any, Any]], *, feature: str) -> Any:
        answers: dict[str, Any] = {}
        for state, questions in requests:
            sent.append(json.dumps({"state": state, "questions": {
                ref: {"instructions": q.instructions, "criteria": dict(q.criteria)}
                for ref, q in questions.items()}}, sort_keys=True, ensure_ascii=False))
            for ref in questions:
                choice = chooser(state["entities"][ref])
                answers[ref] = acb_llm.ChoiceAnswer(
                    choice=choice, probabilities={choice: SURE, "none": round(1 - SURE, 4)},
                    confidence=SURE)
        return SimpleNamespace(answers=answers)

    return _ask


def _body(server: MapServer, *, words: bool) -> dict[str, Any]:
    code = {"entities": [{"key": e.key} for e in server.entities],
            "fields": [{"entity": e.key, "key": k, "type": t}
                       for e in server.entities for k, t in e.fields]}
    ai: dict[str, Any] = {}
    if words:
        ai["fields"] = [{"entity": e.key, "key": k, **w}
                        for e in server.entities for k, w in e.words.items()]
    return {"v": 1, "code": code, "ai": ai, "admin": {}}


@contextmanager
def _seams() -> Any:
    """The fake seams. ``acb_llm.decide`` is a guard that fails the run."""
    async def _no_member_left(org: str, member: str) -> None:
        return None

    async def _reserve(*_a: Any, **_kw: Any) -> bool:
        return True

    def _guard(*_a: Any, **_kw: Any) -> Any:
        raise RuntimeError("the map arm reached a model")

    settings = get_settings()
    patches = [
        mock.patch.object(settings, "connection_model_orgs", "*"),
        mock.patch.object(settings, "decide_feature_modes", f"{pt.FEATURE}=on"),
        mock.patch.object(df, "cooling", lambda *_a, **_kw: False),
        mock.patch.object(note_labels, "_member_left", _no_member_left),
        mock.patch.object(mp, "reserve_requests", _reserve),
        mock.patch.object(acb_llm, "decide", _guard),
    ]
    for patch in patches:
        patch.start()
    try:
        yield
    finally:
        for patch in reversed(patches):
            patch.stop()


def run_arm(arm: str, chooser: Chooser, servers: Sequence[MapServer] = MAP_SERVERS,
            ) -> ArmResult:
    """One arm. ``map_model_on`` puts the closed words of SEM-13b into the
    body, so the state holds them. An entity with no item is ``unmapped``."""
    words = arm == "map_model_on"
    result = ArmResult(arm)
    types = pt.type_list(ORG, FakeSource())
    with _seams():
        for server in servers:
            body = _body(server, words=words)
            caller = scripted_caller(chooser, result.sent)
            with mock.patch.object(pd, "_ask", caller):
                out = asyncio.run(pt.map_types(ORG, PAYER, body, types))
            result.reasons.append(out.reason)
            given = {i["entity"]: i["type"] for i in out.items}
            result.pairs.extend((e.known, given.get(e.key, "unmapped")) for e in server.entities)
    return result


def knows_each_type(entity: Mapping[str, Any]) -> str:
    """The scripted caller of the committed run: it names the known type of
    each fixture entity, by the key. It stands in for a perfect model."""
    known = {e.key: e.known for s in MAP_SERVERS for e in s.entities}
    return known[entity["key"]]


def run_both(chooser: Chooser = knows_each_type) -> dict[str, ArmResult]:
    return {arm: run_arm(arm, chooser) for arm in checks.MAP_ARMS}


def report(results: Mapping[str, ArmResult], label: str) -> dict[str, Any]:
    """The baseline file of a run. *label* is ``scripted`` or ``live``."""
    return {"eval": "profiler_map", "label": label,
            "bar": checks.MAP_BAR, "arms": {a: r.scores() for a, r in results.items()}}
