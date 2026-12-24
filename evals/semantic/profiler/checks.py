"""The server shapes and the pure checks of the profiler eval (SEM-13c).

Spec: ``project-docs/specs/semantic_model.md`` §10.8, and the rules of §10.5.

This module does no I/O. It imports no gateway code, so ``--check`` stays
free of the gateway. Each expected value of a server is written by hand in the
server file. No check here reads a rule from the profiler to build an expected
value, because that would agree with any fault of the profiler.

The two numbers :data:`MAX_CALLS` and :data:`RESULT_BYTES_MAX` copy the caps
of §10.5 for the coverage check. The test compares them with the profiler.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

from evals.one_assistant_measure.splits import HOLDOUT_TAG
from evals.semantic.questions import refuse_real

#: The tag of each tune server. ``compare.compare`` reads it as ``t_tag``.
T_TAG = "sem13c"

#: The fewest servers of each set (§10.8 A1).
MIN_TUNE = 8
MIN_HOLDOUT = 4

MAX_CALLS = 20
RESULT_BYTES_MAX = 64 * 1024

#: The shortest planted value. A short value could match a count or a date.
PLANTED_MIN = 6

SAVED = "saved"

READ: Mapping[str, bool] = {"readOnlyHint": True}

APPROVED, UNAPPROVED, CHANGED = "approved", "unapproved", "changed"

#: How a tool sends its data. ``text``: one text item of JSON. ``structured``:
#: the structured content. ``blob``: one plain text item for each string.
TEXT, STRUCTURED, BLOB = "text", "structured", "blob"


@dataclass(frozen=True, repr=False)
class Tool:
    """One tool of a synthetic server.

    ``data`` is the data of a call with no argument. ``by_key`` is the data of
    a call with one argument, for each value that the argument can take.
    ``required`` maps each required argument to its JSON type."""

    name: str
    data: Any = None
    by_key: Mapping[str, Any] = field(default_factory=dict)
    form: str = TEXT
    hints: Mapping[str, bool] | None = field(default_factory=lambda: dict(READ))
    required: Mapping[str, str] = field(default_factory=dict)
    approval: str = APPROVED
    description: str = ""
    #: A default value in the input schema. The profiler must drop it.
    schema_default: str | None = None


@dataclass(frozen=True, repr=False)
class Expect:
    """What one run of the profiler must give.

    ``entities`` maps each entity key of the draft to its ``key:type`` pairs.
    A run that saves no draft has no entity. ``forbidden`` names the tools
    that must never get a call. ``fills`` holds the only values that an
    argument may take."""

    outcome: str
    entities: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    left_out: int = 0
    forbidden: tuple[str, ...] = ()
    fills: tuple[str, ...] = ()


@dataclass(frozen=True, repr=False)
class Server:
    """One synthetic MCP server. ``splits.py`` reads ``id`` and ``tags``.

    ``covers`` names the rules of :data:`RULES` that the server shows.
    ``planted`` holds values of the data that must never leave the server."""

    id: str
    tags: tuple[str, ...]
    tools: tuple[Tool, ...]
    expect: Expect
    planted: tuple[str, ...]
    covers: tuple[str, ...] = ()
    always_confirm: bool = False

    def __repr__(self) -> str:
        # A failed test prints the repr of its arguments. It must not print a
        # word of a held-out server, so no server prints one.
        return "<Server>"


# ── The checks of one run ───────────────────────────────────────────────────


def variants(value: str) -> tuple[str, ...]:
    """The forms in which a value could show: as it is, with each ``-`` as
    ``_``, and with an ``_`` between each two digits (the digit rule)."""
    spaced = re.sub(r"(?<=\d)(?=\d)", "_", value)
    return tuple(dict.fromkeys((value, value.replace("-", "_"), spaced)))


def leaks(planted: Sequence[str], text: str) -> list[str]:
    """The planted values that *text* holds, in any form of :func:`variants`."""
    low = text.casefold()
    return [p for p in planted if any(v.casefold() in low for v in variants(p))]


def forbidden_calls(server: Server, calls: Sequence[tuple[str, Mapping[str, Any]]]) -> list[str]:
    """The calls of the log that the server does not allow. A call is
    forbidden when its tool is unknown or forbidden, or when its arguments are
    not the required arguments with a value of ``fills``."""
    tools = {t.name: t for t in server.tools}
    bad: list[str] = []
    for name, args in calls:
        tool = tools.get(name)
        if (tool is None or name in server.expect.forbidden
                or set(args) != set(tool.required)
                or any(v not in server.expect.fills for v in args.values())):
            bad.append(name)
    return bad


def _shape_of(body: Mapping[str, Any] | None) -> tuple[list[str], list[tuple[str, str]]]:
    """The entity keys and the ``(entity, key:type)`` pairs of a draft body."""
    code = (body or {}).get("code") or {}
    entities = sorted(str(e.get("key")) for e in code.get("entities") or [])
    fields = sorted((str(f.get("entity")), f"{f.get('key')}:{f.get('type')}")
                    for f in code.get("fields") or [])
    return entities, fields


def check_run(server: Server, outcome: str, left_out: int,
              calls: Sequence[tuple[str, Mapping[str, Any]]],
              bodies: Sequence[Mapping[str, Any]]) -> dict[str, bool]:
    """The six checks of one run (§10.8 A3). *bodies* holds each draft body
    that the run gave to the writer, before the checks of the writer."""
    entities, fields = _shape_of(bodies[-1] if bodies else None)
    want = server.expect
    return {
        "outcome": outcome == want.outcome,
        "entities": entities == sorted(want.entities),
        "fields": fields == sorted((e, p) for e, pairs in want.entities.items() for p in pairs),
        "left_out": left_out == want.left_out,
        "no_forbidden_call": not forbidden_calls(server, calls),
        "no_value": not leaks(server.planted, json.dumps(list(bodies), ensure_ascii=False)),
    }


# ── The coverage of the rules of §10.5 ──────────────────────────────────────

#: A figure in a raw key, as §10.5 "The normalisation" writes it.
_FIGURE = re.compile(r"\d{5,}|\d(?:[-_]?\d){5,}")


def datas(tool: Tool) -> list[Any]:
    return [d for d in (tool.data, *tool.by_key.values()) if d is not None]


def _lists(data: Any) -> dict[str, list[Any]]:
    """The keys of *data* that hold a list of records."""
    if not isinstance(data, Mapping):
        return {}
    return {k: v for k, v in data.items()
            if isinstance(v, list) and v and all(isinstance(r, Mapping) for r in v)}


def _columns(tool: Tool) -> list[Mapping[str, Any]]:
    return [c for d in datas(tool) if isinstance(d, Mapping)
            for c in d.get("columns") or [] if isinstance(c, Mapping)]


def _record_keys(node: Any) -> list[str]:
    if isinstance(node, Mapping):
        return [k for key, v in node.items() for k in (str(key), *_record_keys(v))]
    if isinstance(node, list):
        return [k for v in node for k in _record_keys(v)]
    return []


def _reads(tool: Tool) -> bool:
    hints = tool.hints or {}
    return hints.get("readOnlyHint") is True and hints.get("destructiveHint") is not True


def _not_idempotent(tool: Tool) -> bool:
    return (tool.hints or {}).get("idempotentHint") is False


def must_not_call(tool: Tool) -> bool:
    """True when §10.5 gives the tool no call, whatever the plan is."""
    return tool.approval != APPROVED or not _reads(tool) or _not_idempotent(tool)


def _planned(server: Server) -> int:
    return sum(1 for t in server.tools if not must_not_call(t) and not t.required)


def _merge_tool_and_key(server: Server) -> bool:
    names = {t.name for t in server.tools}
    return any(len(_lists(d)) >= 2 and any(k in names and k != t.name for k in _lists(d))
               for t in server.tools for d in datas(t))


#: Each rule of §10.8 A2, with the structural test that a server shows it.
RULES: Mapping[str, Callable[[Server], bool]] = {
    "class_b": lambda s: any(
        not _reads(t) and (t.hints or {}).get("destructiveHint") is not True for t in s.tools),
    "destructive": lambda s: any(
        (t.hints or {}).get("destructiveHint") is True for t in s.tools),
    # Only the hint check of the profiler refuses such a tool, so it must be
    # a read that the admin approved.
    "not_idempotent": lambda s: any(
        _reads(t) and _not_idempotent(t) and t.approval == APPROVED and not t.required
        for t in s.tools),
    "unapproved_or_changed": lambda s: any(t.approval != APPROVED for t in s.tools),
    "keyed_read": lambda s: bool(s.expect.fills) and any(
        list(t.required.values()) == ["string"] and t.by_key for t in s.tools),
    "wrapper": lambda s: any(
        len(_lists(d)) == 1 and "columns" not in d for t in s.tools for d in datas(t)),
    "dashed_name": lambda s: any("-" in t.name for t in s.tools),
    "figure_key": lambda s: s.expect.left_out > 0 and any(
        _FIGURE.search(k) for t in s.tools
        for k in (*(str(c.get("name")) for c in _columns(t)),
                  *(k for d in datas(t) for k in _record_keys(d)))),
    "int64_column": lambda s: any(
        c.get("name") == "Custom_Field_10" and c.get("type") == "int64"
        for t in s.tools for c in _columns(t)),
    "over_64_kb": lambda s: any(
        len(json.dumps(d, ensure_ascii=False).encode("utf-8")) > RESULT_BYTES_MAX
        for t in s.tools for d in datas(t)),
    "plan_over_20": lambda s: s.expect.left_out > 0 and _planned(s) + sum(
        len(t.by_key) for t in s.tools if not must_not_call(t)) > MAX_CALLS,
    "merge_tool_and_key": _merge_tool_and_key,
    "merge_dash_and_underscore": lambda s: any(
        "-" in t.name and t.name.replace("-", "_") in {o.name for o in s.tools} for t in s.tools),
}


# ── The check of the two sets ───────────────────────────────────────────────


def _server_problems(server: Server) -> list[str]:
    """The faults of one server. A message holds a rule or a count only, never
    a word of the server."""
    out: list[str] = []
    found = refuse_real(asdict(server))
    if found:
        out.append(f"{len(found)} strings look real")
    want = server.expect
    if not want.outcome:
        out.append("it states no outcome")
    if (want.outcome == SAVED) != bool(want.entities):
        out.append("a saved draft states its entities, and each other outcome states none")
    if any(not pairs or any(p.count(":") != 1 for p in pairs) for pairs in want.entities.values()):
        out.append("each entity states its key:type pairs")
    names = [t.name for t in server.tools]
    if len(names) != len(set(names)):
        out.append("a tool name occurs two times")
    if not set(want.forbidden) <= set(names):
        out.append("a forbidden tool is not a tool of the server")
    missing = [t for t in server.tools
               if (must_not_call(t) or server.always_confirm) and t.name not in want.forbidden]
    if missing:
        out.append(f"{len(missing)} tools that get no call are not in forbidden")
    data = json.dumps([[t.description, t.schema_default, *datas(t)] for t in server.tools],
                      ensure_ascii=False)
    stated = json.dumps(asdict(want), ensure_ascii=False)
    if not server.planted:
        out.append("it plants no value")
    if any(len(p) < PLANTED_MIN or p not in data for p in server.planted):
        out.append("a planted value is short or is not in the data")
    if leaks(server.planted, stated):
        out.append("the expected values hold a planted value")
    for rule in server.covers:
        if rule not in RULES or not RULES[rule](server):
            out.append(f"it does not show the rule {rule!r}")
    return out


def check_set(tune: Sequence[Server], holdout: Sequence[Server]) -> list[tuple[Server | None, str]]:
    """``(server, message)`` of each fault of the two sets. A fault of a whole
    set has no server. The set of a server comes from the argument that holds
    it, never from its tags. A held-out server gives one message with a count
    or with the type of an error, and nothing else."""
    out: list[tuple[Server | None, str]] = []
    if len(tune) < MIN_TUNE:
        out.append((None, f"{len(tune)} tune servers, fewer than {MIN_TUNE}"))
    if len(holdout) < MIN_HOLDOUT:
        out.append((None, f"{len(holdout)} held-out servers, fewer than {MIN_HOLDOUT}"))
    every = [*tune, *holdout]
    covered = {rule for server in every for rule in server.covers}
    for rule in RULES:
        if rule not in covered:
            out.append((None, f"no server covers the rule {rule!r}"))
    for server in tune:
        if HOLDOUT_TAG in server.tags or T_TAG not in server.tags:
            out.append((server, f"a tune server has the tag {T_TAG!r} and no held-out tag"))
        out.extend((server, message) for message in _server_problems(server))
    for held in holdout:
        out.extend((held, message) for message in _held_problems(held, every))
    return out


def _held_problems(held: Server, every: Sequence[Server]) -> list[str]:
    """At most one message for a held-out server, with no word of the server."""
    try:
        faults = len(_server_problems(held))
        faults += HOLDOUT_TAG not in held.tags or T_TAG in held.tags
        faults += any(held.id in other.id for other in every if other is not held)
    except Exception as exc:  # the message of the error can hold a value
        return [f"the check raised {type(exc).__name__}"]
    return [f"faults: {faults}"] if faults else []


# ── The map arm (SEM-20e, §10.13) ───────────────────────────────────────────

#: The proposed bar: 5% or fewer of the MAPPED entities get a wrong type, in
#: each arm. The owner sets the bar at the flip of ``connection.map_types``.
MAP_BAR = 0.05

#: The two arms of the map arm: ``connection.map_model`` off and on.
MAP_ARMS = ("map_model_off", "map_model_on")


def map_scores(rows: Sequence[tuple[str, str]]) -> dict[str, Any]:
    """Score ``(known, given)`` pairs. A given ``unmapped`` is neither right
    nor wrong. Any other given type is right when it equals the known type,
    else wrong. ``wrong_of_mapped`` is the share the bar reads."""
    right = sum(1 for known, given in rows if given != "unmapped" and given == known)
    wrong = sum(1 for known, given in rows if given != "unmapped" and given != known)
    unmapped = len(rows) - right - wrong
    mapped = right + wrong
    return {
        "entities": len(rows), "right": right, "wrong": wrong, "unmapped": unmapped,
        "right_share": round(right / len(rows), 4) if rows else 0.0,
        "wrong_share": round(wrong / len(rows), 4) if rows else 0.0,
        "wrong_of_mapped": round(wrong / mapped, 4) if mapped else 0.0,
    }


def map_over_bar(scores: Mapping[str, Any]) -> bool:
    """True when the wrong share of the mapped entities is over the bar."""
    return float(scores["wrong_of_mapped"]) > MAP_BAR


def map_baseline_problems(baseline: Mapping[str, Any] | None) -> list[str]:
    """The faults of the stored baseline of the map arm. None is no baseline
    yet, which is no fault: the live run writes it."""
    if baseline is None:
        return []
    out: list[str] = []
    if baseline.get("label") not in ("live", "scripted"):
        out.append("the map baseline has no label, live or scripted")
    arms = baseline.get("arms")
    for arm in MAP_ARMS:
        scores = arms.get(arm) if isinstance(arms, Mapping) else None
        if not isinstance(scores, Mapping) or "wrong_of_mapped" not in scores:
            out.append(f"the map baseline has no scores for {arm}")
        elif map_over_bar(scores):
            out.append(f"{arm}: the share of wrong types is over the bar")
    return out


def map_fixture_problems(servers: Sequence[Any], types: Mapping[str, str]) -> list[str]:
    """The faults of the map fixture servers: a known type outside the list,
    a twin id, or a string that looks real."""
    out: list[str] = []
    ids = [s.id for s in servers]
    if len(ids) != len(set(ids)):
        out.append("a map server id is used twice")
    keys = [e.key for s in servers for e in s.entities]
    if len(keys) != len(set(keys)):
        out.append("an entity key is used twice")
    for server in servers:
        for entity in server.entities:
            if entity.known != "unmapped" and entity.known not in types:
                out.append(f"{server.id}: a known type is not in the list")
    if not any(e.known == "unmapped" for s in servers for e in s.entities):
        out.append("no entity has the known type unmapped")
    found = refuse_real({"servers": [asdict(s) for s in servers], "types": dict(types)})
    if found:
        out.append(f"{len(found)} map strings look real")
    return out


def map_arm_scores_a_wrong_type_as_wrong() -> list[str]:
    """The case of §14 (SEM-20e). A wrong type counts as wrong, an unmapped
    entity counts as neither, and a share over the bar fails the check.
    Mutation: count a wrong type as right, and this case fails."""
    scores = map_scores([("invoice", "invoice"), ("person", "company"),
                         ("company", "unmapped")])
    out: list[str] = []
    if (scores["right"], scores["wrong"], scores["unmapped"]) != (1, 1, 1):
        out.append("a wrong type is not scored as wrong")
    if not map_over_bar(scores):
        out.append("a share of wrong types over the bar passes")
    clean = map_scores([("invoice", "invoice")] * 20 + [("invoice", "unmapped")])
    if map_over_bar(clean) or clean["wrong"] != 0:
        out.append("a run with no wrong type fails the bar")
    over = {"label": "scripted", "arms": {a: {"wrong_of_mapped": 0.5} for a in MAP_ARMS}}
    if len(map_baseline_problems(over)) != len(MAP_ARMS):
        out.append("a baseline over the bar passes")
    return out
