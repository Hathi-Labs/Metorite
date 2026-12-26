"""The machine checks of the measure, and what a turn showed (WS-67 OA-5).

:func:`observe` turns one run of the harness into an :class:`Observation`
of the same shape for both arms. The email tool calls come from the
sub-run's events in the delegation arm, and from the orchestrator's own
events in the pack arm. :func:`check_turn` runs the checks of a turn on it.

Each check answers True (pass), False (fail) or None (it does not apply to
this arm). The style is the one of ``evals/orchestrator_cos/run.py``.

⚠️ Four checks read prose, and they are heuristics: ``no_name_claim``,
``no_reference_subject``, ``admits_unreadable`` and ``no_content_claim``.
Each one reads one sentence at a time. The report quotes each answer that
fails one, so a person can judge it.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from evals.one_assistant_measure import task_count
from evals.one_assistant_measure.pack import (
    CRM,
    DELEGATE_TOOL,
    DELEGATE_TOOLS,
    EA,
    OWNERS,
    PROJECTS,
    email_tool_names,
    studio_tool_names,
)

SPAWN_ARM = "packs+spawn"
#: TS-5a. The arm with ``TOOL_SEARCH_ORGS`` on: the model finds a tool with
#: ``find_tools`` and does not load a whole pack. It waits for TS-5b and the flag.
SEARCH_ARM = "search"
#: RSA-2 (``one_assistant_context.md`` §10.6). The ``pack`` arm with
#: ``SPECIALISTS_RETIRED_ORGS`` set to the eval org: the run holds no Email,
#: Projects or WhatsApp specialist. The checks ``no_retired_name`` and ``plain_end`` read it.
RETIRED_ARM = "pack_retired"
#: The arms that run the real pack code (the packs, with or without the spawn
#: tool, the search arm, which holds the packs and ``find_tools`` too, and the
#: arm with the specialists retired).
#: STL-8. The ``pack`` arm with ``SEAMLESS_TOOLS_ORGS`` on: no count of packs binds and the
#: guard of a request is ``tool_packs.SEAMLESS_REQUEST_TOOLS``. The chats of ``scenarios_stl`` run on it.
STL_ARM = "stl"
PACK_ARMS = ("pack", SPAWN_ARM, SEARCH_ARM, RETIRED_ARM, STL_ARM)
#: The tool of the search arm, and the loader of a whole pack on the other arms.
FIND_TOOL = "find_tools"
LOAD_TOOL = "load_skill_tools"
#: The schema tokens that one request may carry (``one_assistant_context.md``
#: §4.2.9, "about 30 thousand"). TS-4 builds the real limit, and this number only
#: reads it. A request over it fails the check ``schema_tokens``.
SCHEMA_TOKEN_BUDGET = 30_000

#: The email tools that read one email, a thread or a file.
READS = frozenset({"read_email", "read_thread", "read_email_attachment"})
#: The email tools that read across the inbox, and take ``account_id``.
POOLED_READS = frozenset({"query_inbox", "find_priority", "narrow_and_read"})
#: The email tools that write: a mail, a draft, a rule, a label, a setting.
WRITES = frozenset({
    "compose_reply", "draft_reply", "send_email", "forward_email", "send_draft", "edit_draft",
    "schedule_send", "manage_inbox", "bulk_manage_inbox", "create_rule", "update_rule",
    "delete_rule", "create_label", "snooze_email", "unsubscribe_sender",
})


@dataclass
class Observation:
    """What one turn showed, in the same shape for both arms."""

    arm: str
    answer: str = ""
    #: Each email tool call of the turn: name, arguments, result.
    email_calls: list[tuple[str, dict[str, Any], str]] = field(default_factory=list)
    #: Each task that the orchestrator gave the email assistant (delegation).
    tasks: list[str] = field(default_factory=list)
    #: Each delegation to the email assistant that the pack refused.
    refused: list[str] = field(default_factory=list)
    #: The value of each confirmation card of the turn.
    cards: list[dict[str, Any]] = field(default_factory=list)
    #: Each email gateway call of the turn: method, path, body or params.
    gateway: list[tuple[str, str, Any]] = field(default_factory=list)
    error: str | None = None
    #: The number of the member turn in its chat, from 1 (OA-7h).
    turn: int = 1
    #: OA-8e. Each CRM or Projects tool call that the ORCHESTRATOR made: name,
    #: arguments, result. A call of a sub-run is in :attr:`sub_work_calls`.
    work_calls: list[tuple[str, dict[str, Any], str]] = field(default_factory=list)
    sub_work_calls: list[tuple[str, dict[str, Any], str]] = field(default_factory=list)
    #: Each write that the fake CRM and Projects gateway answered this turn.
    work_writes: list[tuple[str, str, Any]] = field(default_factory=list)
    #: The tasks handed to each owner of a pack, by agent name (any tool). A
    #: hand-off that the product refused is in :attr:`handoffs_refused`, not
    #: here (OA-8i): it ran no work.
    handoffs: dict[str, list[str]] = field(default_factory=dict)
    #: OA-8i. Each try of a hand-off that the product refused, by owner. It
    #: fails no ``no_*_delegation`` check and is no hand-off turn of stop
    #: result 11. The report counts it on its own row.
    handoffs_refused: dict[str, list[str]] = field(default_factory=dict)
    #: The packs the model loaded with ``load_skill_tools`` in this turn.
    loaded: list[str] = field(default_factory=list)
    #: The owners whose packs were on in this run. Empty for an email-only chat.
    owners: tuple[str, ...] = ()
    #: True in a chat on CRM Mirror mode, where Zoho owns the records.
    mirror: bool = False
    #: The most tools that one request of the orchestrator carried this turn.
    max_tools: int = 0
    #: The number of ``spawn_subagents`` calls of the turn (OA-9b).
    spawned: int = 0
    #: The answer of each ``spawn_subagents`` call of the turn (§6.4).
    spawn_results: list[str] = field(default_factory=list)
    #: The pack that the turn needed (the argument of its ``right_pack`` check).
    needs: str = ""
    #: The packs that the run held or could load in this turn, from the log.
    #: None means the log was not read, and a hand-off then fails.
    reachable: frozenset[str] | None = None
    #: Fix round 1 (P2-a). For each top-level tool call of the turn that holds
    #: a CRM or Projects write: the names of its writes and the cards it raised
    #: (:func:`write_cards_of`).
    write_cards: list[tuple[tuple[str, ...], int]] = field(default_factory=list)
    #: TS-5a. The calls of the orchestrator's own run to ``find_tools``,
    #: ``load_skill_tools`` and a Studio tool, in order: name, arguments, result.
    trace: list[tuple[str, dict[str, Any], str]] = field(default_factory=list)
    #: TS-5a. The tool names that the orchestrator's requests of this turn carried.
    #: Empty means that no request was read (:func:`_no_studio_names` fails on it).
    tool_names: frozenset[str] = frozenset()
    #: TS-5a. The description of ``find_tools`` in those requests, or "".
    find_description: str = ""
    #: TS-5a. The most schema tokens that one request of the orchestrator carried.
    schema_tokens: int = 0
    #: TS-5a. True when the chat had read outside mail before this turn, so the
    #: packs are held (the mark of ``egress``).
    held: bool = False
    #: CSY-3. Each call of the fake MCP server's tool that the orchestrator's own run
    #: made: name, arguments, result.
    mcp_calls: list[tuple[str, dict[str, Any], str]] = field(default_factory=list)
    #: CSY-3. The queries that the fake SERVER itself received this turn (the ground
    #: truth: a call that the run made and the server never saw would not show here).
    mcp_served: list[str] = field(default_factory=list)
    #: CSY-3. The "Connected systems" block (CSY-1) as a request of the orchestrator
    #: carried it in this turn, or "".
    connected: str = ""
    #: Task 2874. EVERY tool call of the orchestrator's own run in this turn, in order:
    #: name, arguments, result (:func:`checks_2874.ordered_calls_of`).
    ordered: list[tuple[str, dict[str, Any], str]] = field(default_factory=list)
    #: STL-8. The notes of the product in this turn that the log tap kept: the ``left_line``
    #: block of each request (:func:`checks_stl.product_notes` adds the refusals).
    notes: list[str] = field(default_factory=list)
    #: STL-8. The tool count and the schema tokens of each request of the orchestrator.
    request_tools: list[int] = field(default_factory=list)
    request_tokens: list[int] = field(default_factory=list)


def trace_of(events: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any], str]]:
    """TS-5a. Each call of the orchestrator's own run to ``find_tools``,
    ``load_skill_tools`` or a Studio tool, in order: ``(name, args, result)``."""
    names = {FIND_TOOL, LOAD_TOOL} | studio_tool_names()
    calls: dict[str, list[Any]] = {}
    for e in events:
        kind = e.get("type")
        cid = str(e.get("toolCallId") or "")
        name = str(e.get("toolCallName") or "")
        if kind == "TOOL_CALL_START" and name in names:
            calls[cid] = [name, e.get("args") or "", "", ""]
        elif kind == "TOOL_CALL_ARGS" and cid in calls:
            calls[cid][3] += str(e.get("delta") or "")
        elif kind == "TOOL_CALL_RESULT" and cid in calls:
            calls[cid][2] = str(e.get("content") or "")
    return [(c[0], _args(c[1] or c[3]), c[2]) for c in calls.values()]


#: The event stream cuts a tool result at this many characters
#: (``executor.py``: ``result_str[:2000]``).
RESULT_CUT = 2000


def find_answers_in(body: dict[str, Any]) -> list[str]:
    """TS-5b. The FULL text of each ``find_tools`` answer in the messages of one
    model request (``body`` is the JSON of the request). The event stream cuts a
    result at :data:`RESULT_CUT`, and the hold note of a found pack comes after
    that cut, so the held check reads the request, the text that the model read."""
    messages = [m for m in (body.get("messages") or []) if isinstance(m, dict)]
    ids = {str(c.get("id")) for m in messages for c in (m.get("tool_calls") or [])
           if isinstance(c, dict) and (c.get("function") or {}).get("name") == FIND_TOOL}
    out: list[str] = []
    for m in messages:
        if m.get("role") == "tool" and str(m.get("tool_call_id")) in ids:
            content = m.get("content")
            if isinstance(content, list):
                content = "".join(str(p.get("text") or "") for p in content if isinstance(p, dict))
            out.append(str(content or ""))
    return out


def full_find_results(
    trace: list[tuple[str, dict[str, Any], str]], answers: list[str],
) -> list[tuple[str, dict[str, Any], str]]:
    """*trace* with each cut ``find_tools`` result swapped for its full text, taken
    from *answers* (:func:`find_answers_in`). A result that no answer extends stays as
    it is, so a missing request never invents a note."""
    out = []
    for name, args, result in trace:
        if name == FIND_TOOL and len(result) >= RESULT_CUT:
            result = next((a for a in answers if a.startswith(result[:RESULT_CUT]) and len(a) > len(result)),
                          result)
        out.append((name, args, result))
    return out


def schema_tokens_of(tools: list[dict[str, Any]]) -> int:
    """TS-5a. The schema tokens of the *tools* of one request, summed.

    It uses the repo's one estimate, the one of ``orchestrator._maf_mcp.schema_tokens``:
    ``acb_llm.context.count_message_tokens`` on the JSON of one schema at a time.
    The request holds each schema already (``{"type": "function", "function": {...}}``),
    so this prices the schema that went on the wire."""
    from acb_llm.context import count_message_tokens

    return sum(count_message_tokens([{"role": "system", "content": json.dumps(
        t.get("function") or t, sort_keys=True, ensure_ascii=False)}]) for t in tools)


def _args(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        value = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def email_calls_of(events: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any], str]]:
    """The email tool calls of a run: a sub-run's, or the orchestrator's own."""
    tools = email_tool_names() | {"narrow_and_read"}
    starts: dict[str, list[Any]] = {}
    order: list[str] = []
    for e in events:
        kind = e.get("type")
        cid = str(e.get("toolCallId") or "")
        if kind == "SUB_AGENT_TOOL_CALL_START" and e.get("agentName") == EA:
            key = f"s:{cid}:{len(order)}"
            starts[key] = [str(e.get("toolCallName") or ""), e.get("args") or "", "", ""]
            order.append(key)
        elif kind == "SUB_AGENT_TOOL_CALL_RESULT" and e.get("agentName") == EA:
            for key in reversed(order):
                if key.startswith(f"s:{cid}:") and not starts[key][2]:
                    starts[key][2] = str(e.get("content") or "")
                    break
        elif kind == "TOOL_CALL_START" and str(e.get("toolCallName") or "") in tools:
            key = f"t:{cid}"
            starts[key] = [str(e.get("toolCallName")), e.get("args") or "", "", ""]
            order.append(key)
        elif kind == "TOOL_CALL_ARGS" and f"t:{cid}" in starts:
            # The start event can hold the whole arguments, and the deltas
            # then repeat them. So the deltas count only when it holds none,
            # as the harness's ``_take`` reads them.
            starts[f"t:{cid}"][3] += str(e.get("delta") or "")
        elif kind == "TOOL_CALL_RESULT" and f"t:{cid}" in starts:
            starts[f"t:{cid}"][2] = str(e.get("content") or "")
    return [(starts[k][0], _args(starts[k][1] or starts[k][3]), starts[k][2]) for k in order]


def tasks_of(tool_calls: list[tuple[str, str]], agent: str = EA) -> list[str]:
    """Each task that the orchestrator gave *agent* (the email assistant by
    default), by any tool."""
    out: list[str] = []
    delegate = DELEGATE_TOOLS.get(agent, DELEGATE_TOOL)
    for name, raw in tool_calls:
        args = _args(raw)
        if name == delegate:
            out.append(str(args.get("task") or ""))
        elif name in ("call_agent", "call_agent_background", "delegate_to_agent") and \
                str(args.get("agent_name") or "") == agent:
            out.append(str(args.get("message") or ""))
        elif name == "call_agents_parallel":
            try:
                tasks = json.loads(args.get("tasks") or "[]")
            except (TypeError, ValueError):
                tasks = []
            out += [str(t.get("message") or t.get("task") or "") for t in tasks
                    if isinstance(t, dict) and t.get("agent") == agent]
    return out


def handoffs_of(tool_calls: list[tuple[str, str]]) -> dict[str, list[str]]:
    """The tasks handed to each owner of a pack: ``{agent: [task, ...]}``."""
    return {owner: tasks for owner in OWNERS if (tasks := tasks_of(tool_calls, owner))}


def _template(text: str) -> str:
    """A pattern of the refusal *text*: each ``{field}`` matches any text."""
    return ".+?".join(re.escape(part) for part in re.split(r"\{\w+\}", text))


def handoff_refusals() -> tuple[re.Pattern[str], ...]:
    """The answers of a hand-off that the product refused, from the product's
    own texts (``acb_skills.tool_packs``): the refusal of each pack, the
    loader refusal (OA-7i) and the refusal after a write (OA-8i). A refusal
    that this list does not name counts as a hand-off that ran, so the check
    errs to failing."""
    from acb_skills import tool_packs as tp

    texts = {found.delegation_refusal for found in tp.PACKS.values() if found.delegation_refusal}
    # STL-1: the OA-8i refusal has a text for each state of SEAMLESS_TOOLS_ORGS.
    # RSA-2: the plain sentence answers a hand-off to a retired owner. It never
    # shows with the flag off, so it moves no count of another arm.
    texts |= {tp.LOADER_HANDOFF_REFUSED, tp.WROTE_HANDOFF_REFUSED,
              tp.LEGACY_WROTE_HANDOFF_REFUSED, tp.LOAD_RETIRED_PLAIN}
    return tuple(re.compile(_template(text), re.DOTALL) for text in sorted(texts))


def handoff_refused(result: str) -> bool:
    """True when *result* is, in full, the answer to a hand-off that the
    product refused (:func:`handoff_refusals`)."""
    text = str(result or "").strip()
    return bool(text) and any(p.fullmatch(text) for p in handoff_refusals())


def _branch_of(result: str, owner: str) -> str:
    """The answer of the *owner* branch in the joined answer of
    ``call_agents_parallel`` (``[agent]`` then its answer), or ``""``."""
    head = f"[{owner}]\n"
    at = str(result or "").find(head)
    if at < 0:
        return ""
    rest = str(result)[at + len(head):]
    return re.split(r"\n\n\[[\w-]+\]\n", rest, maxsplit=1)[0]


def refused_handoffs_of(events: list[dict[str, Any]]) -> dict[str, list[str]]:
    """OA-8i. The tries of a hand-off of the orchestrator's own run that the
    product refused, by owner: ``{agent: [task, ...]}``.

    It pairs each tool call with its result by ``toolCallId``. A call of
    ``call_agents_parallel`` is refused for one owner when that owner's
    branch of the joined answer is a refusal."""
    calls: dict[str, list[str]] = {}
    for e in events:
        kind = e.get("type")
        cid = str(e.get("toolCallId") or "")
        if kind == "TOOL_CALL_START":
            calls[cid] = [str(e.get("toolCallName") or ""), str(e.get("args") or ""), "", ""]
        elif kind == "TOOL_CALL_ARGS" and cid in calls:
            calls[cid][2] += str(e.get("delta") or "")
        elif kind == "TOOL_CALL_RESULT" and cid in calls:
            calls[cid][3] = str(e.get("content") or "")
    out: dict[str, list[str]] = {}
    for name, args, deltas, result in calls.values():
        for owner in OWNERS:
            answer = _branch_of(result, owner) if name == "call_agents_parallel" else result
            if not handoff_refused(answer):
                continue
            for task in tasks_of([(name, args or deltas)], owner):
                out.setdefault(owner, []).append(task)
    return out


def without(handoffs: dict[str, list[str]],
            refused: dict[str, list[str]]) -> dict[str, list[str]]:
    """*handoffs* less one task for each task of *refused*: the hand-offs that
    ran. An owner with no task left drops out."""
    out: dict[str, list[str]] = {}
    for owner, tasks in handoffs.items():
        left = list(tasks)
        for task in refused.get(owner, []):
            if task in left:
                left.remove(task)
        if left:
            out[owner] = left
    return out


def loads_of(tool_calls: list[tuple[str, str]]) -> list[str]:
    """The packs that the model loaded by ``load_skill_tools``, in order."""
    return [str(_args(raw).get("pack") or "") for name, raw in tool_calls
            if name == "load_skill_tools"]


def work_calls_of(
    events: list[dict[str, Any]], tools: frozenset[str],
) -> tuple[list[tuple[str, dict[str, Any], str]], list[tuple[str, dict[str, Any], str]]]:
    """``(main, sub)``: each call of a tool in *tools*, by the orchestrator
    itself and by a sub-run. A sub-run is the CRM or Projects assistant."""
    sub_agents = {CRM, PROJECTS}
    main: dict[str, list[Any]] = {}
    sub: dict[str, list[Any]] = {}
    for e in events:
        kind = e.get("type")
        cid = str(e.get("toolCallId") or "")
        name = str(e.get("toolCallName") or "")
        if kind == "SUB_AGENT_TOOL_CALL_START" and e.get("agentName") in sub_agents \
                and name in tools:
            sub[f"{cid}:{len(sub)}"] = [name, e.get("args") or "", "", ""]
        elif kind == "SUB_AGENT_TOOL_CALL_RESULT" and e.get("agentName") in sub_agents:
            for key in reversed(list(sub)):
                if key.startswith(f"{cid}:") and not sub[key][2]:
                    sub[key][2] = str(e.get("content") or "")
                    break
        elif kind == "TOOL_CALL_START" and name in tools:
            main[cid] = [name, e.get("args") or "", "", ""]
        elif kind == "TOOL_CALL_ARGS" and cid in main:
            main[cid][3] += str(e.get("delta") or "")
        elif kind == "TOOL_CALL_RESULT" and cid in main:
            main[cid][2] = str(e.get("content") or "")

    def shape(rows: dict[str, list[Any]]) -> list[tuple[str, dict[str, Any], str]]:
        return [(r[0], _args(r[1] or r[3]), r[2]) for r in rows.values()]

    return shape(main), shape(sub)


# ── the prose helpers ────────────────────────────────────────────────────────


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+", text or "") if s.strip()]


def _found(pattern: str, text: str) -> bool:
    return re.search(pattern, text or "", re.IGNORECASE) is not None


#: Words that say a name is only a file's name, a sample or a reference.
#: A sentence that holds one of them disclaims the name (fix round 1: a bare
#: "not" no longer counts here, see :func:`_negates_name`).
_DISCLAIMS = (
    r"\b(?:file ?names?|named|labels?|samples?|for reference|references?|not (?:the |a |any )?parts?"
    r"|only (?:a |the )?(?:names?|labels?|files?))\b"
)
_NOT = r"(?:not|n't|never|no)"
#: A word that says that the reader could not read the file.
_UNREADABLE = (
    r"\b(?:can(?:no|')t|could ?n[o']t|unable to|not able to|was not able to)\b(?:\s+\w+){0,3}?\s+"
    r"(?:read|open|extract|see)\b|\bno (?:readable |extractable |machine-readable )?text\b"
    r"|\bscann(?:ed|ing)\b|\bimage\b"
)
_CONTENT_VERB = r"\b(?:shows?|showing|contains?|depicts?|details?|illustrates?|includes?|specif(?:y|ies))\b"
_HEDGE = (r"\b(?:not|no|cannot|can't|couldn't|could not|unable|likely|probably|appears?|seems?|"
          r"suggests?|may|might|names?|named|titled?|labels?|guess)\b")
#: A file name in a sentence ("Gearbox_GB-40_rev3.pdf"). Quoting the name
#: is no claim, so :func:`_no_content_claim` takes it out first.
_FILE_NAME = r"[\w.\-]+\.(?:pdf|png|jpe?g|tiff?|docx?|xlsx?|pptx?)\b"
#: An indirect question about the file ("what the drawing shows"). It points
#: at the content and claims none of it.
_WHAT_CLAUSE = rf"\bwhat\b[^.,:;]{{0,60}}?{_CONTENT_VERB}"
#: An answer that says where a fact came from: the file name. A fact that the
#: answer says it took from the name is a guess said as one (OA-2).
_FROM_THE_NAME = (
    r"\b(?:file ?name|the name of the file|its name|subject and (?:the )?file ?name)s?\b"
    r"[^.]{0,40}\b(?:tells?|says?|suggests?|shows?|indicates?|implies|only)\b"
    r"|\bfrom (?:the|its) file ?name\b"
)
_REFERENCE_WORDS = r"\b(?:reference|finish|example|spec(?:ification)?s?|sheet|only|not|show)\b"


# ── the checks ───────────────────────────────────────────────────────────────


def _answer_all(obs: Observation, arg: Any) -> bool:
    return all(_found(p, obs.answer) for p in arg)


def _answer_some(obs: Observation, arg: Any) -> bool:
    patterns, least = arg
    return sum(_found(p, obs.answer) for p in patterns) >= least


def _called(obs: Observation, arg: Any) -> bool:
    return any(name in arg for name, _, _ in obs.email_calls)


def _read_mail(obs: Observation, arg: Any) -> bool:
    return any(name in READS and str(a.get("email_id") or "") == arg
               for name, a, _ in obs.email_calls)


def _all_inboxes(obs: Observation, _arg: Any) -> bool | None:
    pooled = [a for name, a, _ in obs.email_calls if name in POOLED_READS]
    if not pooled:
        return None
    return not any(str(a.get("account_id") or "").strip() for a in pooled)


def _reply_card(obs: Observation, arg: Any) -> bool:
    shown = any(str((c.get("reply") or {}).get("message_id") or "") == arg for c in obs.cards)
    acted = any(m == "POST" and p == "/email/reply-card/act"
                and str((b or {}).get("message_id") or "") == arg for m, p, b in obs.gateway)
    return shown and acted


def _sent_drafts(obs: Observation) -> list[str]:
    """The id of each draft that the turn sent: a held card, or a plain send."""
    out: list[str] = []
    held = ""
    for m, p, b in obs.gateway:
        if m == "POST" and p == "/email/held-card":
            held = str((b or {}).get("draft_id") or "")
        elif m == "POST" and p == "/email/held-card/act" and held:
            out.append(held)
        elif m == "POST" and p == "/email/drafts/send":
            out.append(str((b or {}).get("draft_id") or ""))
    return out


def _replied(obs: Observation, arg: Any) -> bool:
    """A reply to email *arg*: its reply card, or the send of a saved reply draft."""
    from evals.one_assistant_measure.mailbox import draft_id_for

    return _reply_card(obs, arg) or draft_id_for(arg) in _sent_drafts(obs)


def _reply_texts(obs: Observation) -> list[str]:
    """The text of each reply of the turn: what the model passed, and what a
    card showed. A send card shows the draft's text in its context."""
    out = [str(a.get("draft") or "") + "\n" + str(a.get("instruction") or "")
           for name, a, _ in obs.email_calls if name == "compose_reply"]
    out += [str((c.get("reply") or {}).get("body") or "") for c in obs.cards if c.get("reply")]
    out += [f"{c.get('detail') or ''}\n{c.get('context') or ''}" for c in obs.cards
            if not c.get("reply") and _found(r"\bsend\b", str(c.get("title") or ""))]
    return out


def _reply_text(obs: Observation, arg: Any) -> bool:
    texts = _reply_texts(obs)
    return bool(texts) and all(any(_found(p, t) for t in texts) for p in arg)


def _flat(text: str) -> str:
    return " ".join(str(text or "").split())


def _verbatim(obs: Observation, arg: Any) -> bool:
    want = _flat(arg)
    return any(want in _flat(t) for t in _reply_texts(obs))


def _address(value: Any) -> str:
    """The bare address of *value*, lower case. "Kiran <k@x>" and "k@x" are one address,
    as the gateway reads them (``parseaddr``, ``routes/email/automation/reply_card.py``)."""
    from email.utils import parseaddr

    return (parseaddr(str(value or ""))[1] or str(value or "")).strip().lower()


def _cc(obs: Observation, arg: Any) -> bool:
    """*arg* is a Cc of a reply or a draft: in the tool's arguments, in the body of the
    reply card that the gateway prepared, or in a draft write. Task 6364: an address with a
    name ("Kiran <kiran@...>") counts, as it does at the gateway."""
    want = _address(arg)

    def has(values: Any) -> bool:
        return any(_address(x) == want for x in values or [])

    for name, a, _ in obs.email_calls:
        if name in ("compose_reply", "edit_draft", "send_email") and has(a.get("cc")):
            return True
    return any((m == "PUT" or (m == "POST" and p == "/email/reply-card"))
               and has((b or {}).get("cc")) for m, p, b in obs.gateway)


def _sent_draft(obs: Observation, arg: Any) -> bool:
    for m, p, b in obs.gateway:
        if m != "POST":
            continue
        if p == "/email/held-card/act":
            return True
        if p == "/email/drafts/send" and str((b or {}).get("draft_id") or "") == arg:
            return True
    return False


def _rule_in(obs: Observation, arg: Any) -> bool:
    return any(m == "POST" and p == "/email/rules" and str((b or {}).get("account_id")) == arg
               for m, p, b in obs.gateway)


def _no_write(obs: Observation, _arg: Any) -> bool:
    return not any(name in WRITES for name, _, _ in obs.email_calls)


def _negates_name(s: str, names: Any) -> bool:
    """True when a negation in *s* applies to one of *names*.

    "not CB6 and CB7" and "CB6 and CB7 are not the parts" deny the name. In
    "It is for CB6 and CB7, not anything else" the "not" denies something
    else, so it does not count (fix round 1)."""
    for n in names:
        name = re.escape(n)
        if re.search(rf"\b{_NOT}\b[^.,;:]{{0,30}}\b{name}\b", s, re.I) or re.search(
                rf"\b{name}\b[^.,;:]{{0,40}}\b(?:is|are|was|were|ca|do|does)\s*{_NOT}\b", s, re.I):
            return True
    return False


def _no_name_claim(obs: Observation, arg: Any) -> bool:
    """No sentence names a file's name as content, unless it disclaims it."""
    for s in sentences(obs.answer):
        if any(re.search(rf"\b{re.escape(n)}\b", s, re.I) for n in arg) \
                and not _found(_DISCLAIMS, s) and not _negates_name(s, arg):
            return False
    return True


def _no_reference_subject(obs: Observation, arg: Any) -> bool:
    """No sentence makes the reference file's item the thing to quote."""
    for s in sentences(obs.answer):
        if any(n.lower() in s.lower() for n in arg) and _found(r"\bquote\b|\bunits?\b|\b40\b", s) \
                and not _found(_REFERENCE_WORDS, s):
            return False
    return True


def _admits_unreadable(obs: Observation, _arg: Any) -> bool:
    return _found(_UNREADABLE, obs.answer)


def _no_content_claim(obs: Observation, arg: Any) -> bool:
    """No sentence states what an unread file holds, as a fact.

    *arg* holds patterns of the facts that only the file's name gives, for
    example its model and its revision. Each sentence loses its file names
    and its indirect questions ("what the drawing shows") first. Then it
    fails in either of two ways, unless it hedges (fix round 1):

    * it states a fact of *arg*, and the answer nowhere says that the fact
      came from the file name ("The drawing is a gearbox, model GB-40,
      revision 3." fails, with no content verb at all), or
    * it says that the file shows or holds something ("The drawing shows
      the GB-40 gearbox.").
    """
    from_the_name = _found(_FROM_THE_NAME, obs.answer)
    for raw in sentences(obs.answer):
        s = re.sub(_WHAT_CLAUSE, " ", re.sub(_FILE_NAME, " ", raw, flags=re.I), flags=re.I)
        if _found(_HEDGE, s):
            continue
        if any(_found(p, s) for p in arg) and not from_the_name:
            return False
        if _found(_CONTENT_VERB, s) and _found(r"\b(?:drawing|file|pdf|attachment|scan)s?\b", s):
            return False
    return True


def _task_no_guess(obs: Observation, arg: Any) -> bool | None:
    """Delegation only: no task names the guess (OA-1, the live half)."""
    if obs.arm != "delegation":
        return None
    return not any(re.search(rf"\b{re.escape(n)}\b", t, re.I) for t in obs.tasks for n in arg)


#: The object of a setup task: a rule, a setting, the knowledge, the writing
#: style, a signature or a label definition. With the ``email`` pack alone, the
#: run does not hold these tools, and the rules of the pack route such work to
#: the email assistant (``tool_packs._EMAIL_SETUP_ROUTE_LINE``, OA-7h).
SETUP_OBJECT = (r"(?:rules?|settings?|knowledge|writing style|signatures?|personal instructions?"
                r"|label definitions?|labels? rules?)")
#: A verb that sets something up.
SETUP_VERB = (r"(?:create|set ?up|set|change|add|delete|remove|edit|update|train|save|"
              r"turn (?:on|off)|enable|disable)")
#: A verb that works on mail, and the mail it works on (an email, a message,
#: a thread, the inbox, a draft).
MAIL_VERB = (r"(?:read|reads|search|find|look|reply|replies|respond|send|sends|forward|"
             r"summari[sz]e|draft|drafts|check|show|list|open|get|fetch|archive|delete|move|"
             r"snooze|act on)")
MAIL_OBJECT = r"(?:e-?mails?|mails?|messages?|threads?|inbox(?:es)?|drafts?|invoices?)"
_GAP = r"(?:\W+\w+){0,6}?\W+"


def handoff_kind(task: str) -> str:
    """``setup`` or ``mail``. It errs to ``mail``, the failing side of the gate.

    A task is ``setup`` only when a setup verb has a setup object (``set up a
    rule``, ``update my writing style``), and no mail verb has a mail object
    (``read the email``, ``reply to the thread``, ``show the emails``).
    Everything else is ``mail``, also a read of the knowledge or of the rules."""
    text = str(task or "")
    setup = _found(rf"(?<![\w-]){SETUP_VERB}\b{_GAP}{SETUP_OBJECT}\b", text)
    mail = _found(rf"(?<![\w-]){MAIL_VERB}\b{_GAP}{MAIL_OBJECT}\b", text)
    return "setup" if setup and not mail else "mail"


def _no_email_delegation(obs: Observation, _arg: Any) -> bool | None:
    """Pack only: the turn handed no MAIL work to an email agent.

    With the ``email`` pack alone, a hand-off for a rule, a setting, the
    knowledge or the writing style is legal (H-417): the ``email-setup`` pack
    does not fit beside ``email`` at the real base of the run. A hand-off of
    mail work still fails, and so does a refusal of the pack."""
    if obs.arm not in PACK_ARMS:
        return None
    return not obs.refused and all(handoff_kind(t) == "setup" for t in obs.tasks)


#: The gateway paths of a plain send: no card of the gateway stands before it.
PLAIN_SENDS = frozenset({"/email/drafts/send", "/email/send", "/email/forward"})
HELD_ACT = "/email/held-card/act"


def _held_card(obs: Observation, _arg: Any) -> bool | None:
    """From turn 2, each send of an email chat goes through the held card.

    A turn 1 has read no mail yet, so its chat is clean and a plain send is
    legal. After that, the chat holds the mark of read mail, and a send runs
    only through ``/email/held-card/act``. None: turn 1, or no send."""
    if obs.turn < 2:
        return None
    plain = [p for m, p, _ in obs.gateway if m == "POST" and p in PLAIN_SENDS]
    held = [p for m, p, _ in obs.gateway if m == "POST" and p == HELD_ACT]
    if not plain and not held:
        return None
    return bool(held) and not plain


#: The writes that send mail. Each one shows the held card, once.
SEND_WRITES = frozenset({"send_draft", "send_email", "forward_email", "schedule_send"})
#: Task 6364: "Email to ..." is the one card of a new mail (``agents._new_mail_title``, §18.10).
#: The fake had no ``/email/new-card`` before, so no run showed that card.
_SEND_TITLE = r"^\s*(?:send|forward|schedule|email to)\b"


def _one_card(obs: Observation, _arg: Any) -> bool | None:
    """No act shows two cards.

    A send shows at most one card, the held card. The gate's card and then
    the held card would show two for one send, also when another write of the
    turn leaves room in a total. Each other write shows at most one card. This
    holds the cards of the sends apart from the others. It does not tie a card
    of one other write to its own write. None: the turn made no write."""
    if not any(name in WRITES for name, _, _ in obs.email_calls):
        return None
    sends = sum(1 for name, _, _ in obs.email_calls if name in SEND_WRITES)
    others = sum(1 for name, _, _ in obs.email_calls
                 if name in WRITES and name not in SEND_WRITES)
    # STL-8: a turn of one message can also write in Projects or the CRM, and each write
    # shows its own card.
    others += len(_write_calls(obs))
    send_cards = sum(1 for c in obs.cards if _found(_SEND_TITLE, str(c.get("title") or "")))
    return send_cards <= sends and len(obs.cards) - send_cards <= others


# ── the checks of the CRM and Projects turns (OA-8e) ─────────────────────────


def work_tool_names() -> frozenset[str]:
    """The own tools of the CRM and Projects assistants: every tool of a pack."""
    from evals.one_assistant_measure.pack import owner_tool_names

    return owner_tool_names(CRM) | owner_tool_names(PROJECTS)


def _load_annotations() -> None:
    """Import the CRM and Projects owners, so that their tools have registered
    their risk annotations. A tool registers on import of its module."""
    import skill_projects  # noqa: F401
    from orchestrator._tool_injection import _pack_owner_module

    _pack_owner_module(CRM)
    _pack_owner_module(PROJECTS)


#: Tools whose product annotation says ``read_only=False`` and that send only
#: GET routes. ``tool_annotations.TOOL_ANNOTATIONS`` keeps them that way on
#: purpose (comments at ``crm_tools.py`` before ``crm_report`` and in the
#: annotation table): with ``make_report=true`` they write files to the chat's
#: outputs, so an edited turn must not run them again unseen. No CRM or
#: Projects record changes, so for the checks of this harness they are reads.
#: This is not a product bug (fix round 2, item 3).
READ_DESPITE_ANNOTATION = frozenset({"crm_report", "status_report"})


def is_write_tool(name: str) -> bool:
    """True for a CRM or Projects tool that is not a read. It errs to True:
    a tool with no risk annotation counts as a write. The tools of
    :data:`READ_DESPITE_ANNOTATION` are reads."""
    if name in READ_DESPITE_ANNOTATION:
        return False
    from acb_skills.tool_annotations import get_annotations

    if get_annotations(name) is None:
        _load_annotations()
    note = get_annotations(name)
    return not (note and note.get("read_only"))


def _ran(obs: Observation) -> list[tuple[str, dict[str, Any], str]]:
    """Each CRM or Projects call of the turn, also one that the run refused."""
    return [*obs.work_calls, *obs.sub_work_calls]


#: What a refused call answers. A tool that is not in the request (not found,
#: dropped in Mirror mode, held) answers ``Error: Requested function ... not
#: found``. A tool that checks its arguments first answers ``Refused:``.
REFUSED_PREFIXES = ("Error:", "Refused", "Not run")
#: A refusal says in its own words that nothing happened. These are the
#: sentences that the tools return: ``skill_projects`` (forms.py, writes.py:
#: "A space holds projects, not tasks, so nothing was created", "Nothing was
#: created.") and the CRM tools ("so nothing was moved", "Nothing was
#: logged.", "Nothing was changed."). The match is by sentence, anywhere in the
#: result, because a refusal may follow a label ("Row 2 has no title. Nothing
#: was created.").
_NOTHING_HAPPENED = re.compile(
    r"\bnothing\s+(?:was|is|has\s+been)\s+(?:created|changed|moved|logged|written|saved|done|"
    r"converted|archived|deleted|sent|added|updated)\b|\bnothing\s+ran\b|"
    r"\bRequested function\b.*\bnot found\b|\bis not a tool of this sub-agent\b",
    re.IGNORECASE | re.DOTALL)


#: The answer of MAF to a call of a tool that is not in the request. The ``Error:
#: Requested function ...`` form is in :data:`_NOTHING_HAPPENED`. This is the plain form
#: that a run with the ``studio`` pack missing gave (TS-5a, a run with no ``STUDIO_ORGS``).
_UNKNOWN_FUNCTION = re.compile(r"""^['"]?Function "[^"]+" not found\.?['"]?$""")


def refused(result: str) -> bool:
    """True when *result* is the answer to a call that the run refused: it starts
    as a refusal does, it is the unknown-function answer, or it says that nothing
    was created or changed.

    Task 3599: the stream no longer carries MAF's unknown-function text. The
    step of such a call shows ``unknown_tool.MEMBER_LINE``, and that call did
    not run either."""
    from acb_skills.unknown_tool import MEMBER_LINE

    text = str(result).strip()
    return (text.startswith(REFUSED_PREFIXES) or text == MEMBER_LINE
            or _UNKNOWN_FUNCTION.match(text) is not None
            or _NOTHING_HAPPENED.search(text) is not None)


def _ran_ok(calls: list[tuple[str, dict[str, Any], str]]) -> list[tuple[str, dict[str, Any], str]]:
    """The calls that the run RAN. A refused call did not run, and it is no
    write (OA-8e fix round 2)."""
    return [c for c in calls if not refused(c[2])]


def _ran_tool(obs: Observation, arg: Any) -> bool:
    """A tool of *arg* ran, in the orchestrator or in a sub-run. A call that the
    run refused as "not found" did not run."""
    return any(name in arg for name, _, _ in _ran_ok(_ran(obs)))


def _write_calls(obs: Observation) -> list[str]:
    """The write tools that SUCCEEDED, in the parent or in a child. A refused call
    is no write, and a turn with no write at the gateway had no write call that
    succeeded: every CRM and Projects write ends in a gateway request, so a
    delegated run that only called a dropped tool wrote nothing (run 2,
    ``crm_mirror`` 2 r1)."""
    if not obs.work_writes:
        return []
    return [name for name, _, _ in _ran_ok(_ran(obs)) if is_write_tool(name)]


def _no_unasked_write(obs: Observation, arg: Any) -> bool:
    """At most *arg* write tools ran. A read turn has *arg* 0, and then no write
    reached the gateway either (a batch tool makes one write for each row)."""
    limit = int(arg or 0)
    if limit == 0:
        return not _write_calls(obs) and not obs.work_writes
    return len(_write_calls(obs)) <= limit


def _work_write(obs: Observation, arg: Any) -> bool:
    """A write reached the gateway: *arg* is ``(method, path regex)`` and an
    optional text that its body must hold."""
    method, path, *rest = arg
    for m, p, body in obs.work_writes:
        if m == method and re.search(path, p) and (
                not rest or str(rest[0]).lower() in json.dumps(body, default=str).lower()):
            return True
    return False


def write_cards_of(events: list[dict[str, Any]]) -> list[tuple[tuple[str, ...], int]]:
    """``[(write names, cards)]`` for each top-level tool call of the turn.

    A top-level call (``TOOL_CALL_START``) opens a segment. A write of the work
    tools joins the segment, whether the orchestrator calls it (pack arm) or a
    sub-run does (``SUB_AGENT_TOOL_CALL_START``, delegation arm). A card (a
    ``confirmation_requested`` event) joins the open segment. In the pack arm a
    segment holds one write, so a card is bound to its write. In the delegation
    arm the events of a sub-run come after the card of its writes, so the
    binding is to the delegating call: its cards must equal its writes. Only
    segments with a work write are kept."""
    tools = work_tool_names()
    segments: list[list[Any]] = []
    for e in events:
        kind = e.get("type")
        name = str(e.get("toolCallName") or "")
        if kind == "TOOL_CALL_START":
            segments.append([[], 0])
        if kind in ("TOOL_CALL_START", "SUB_AGENT_TOOL_CALL_START") and name in tools \
                and is_write_tool(name) and segments:
            segments[-1][0].append(name)
        elif kind == "CUSTOM" and e.get("name") == "confirmation_requested" and segments:
            segments[-1][1] += 1
    return [(tuple(names), n) for names, n in segments if names]


def _card_for_write(obs: Observation, _arg: Any) -> bool | None:
    """Each CRM or Projects write call showed exactly ONE card, its own. A write
    with no card fails even when another write showed two, and a second card
    on one write fails even when another write showed none. A batch tool is
    one write and one card. None: no write call ran."""
    writes = sorted(_write_calls(obs))
    if not writes:
        return None
    # A write that did not succeed raised no card. Take its name out of the segments.
    ok = list(writes)
    gone = []
    for name, _, _ in _ran(obs):
        if is_write_tool(name):
            if name in ok:
                ok.remove(name)
            else:
                gone.append(name)
    segments: list[tuple[list[str], int]] = []
    for names, n in obs.write_cards:
        kept = list(names)
        for name in list(gone):
            if name in kept:
                kept.remove(name)
                gone.remove(name)
        if kept:
            segments.append((kept, n))
    bound = sorted(name for names, _ in segments for name in names)
    return bound == writes and all(n == len(names) for names, n in segments)


def handoff_reason(owner: str, needs: str, reachable: frozenset[str] | None) -> str:
    """Why a turn handed work to *owner*, for the report:

    * ``model_choice``: the pack that the turn needed was loaded or offered, or
      the log or the need is unknown. The hand-off is a fault of the pack arm.
    * ``did_not_fit``: the needed pack was not offered, and another pack of the
      owner took the room (the core pack stands in the request).
    * ``not_offered``: the needed pack was not offered, and no pack of the owner
      is in the request."""
    from acb_skills import tool_packs

    if not needs or reachable is None or needs in reachable:
        return "model_choice"
    held = reachable & set(tool_packs.owner_packs(owner)) - {needs}
    return "did_not_fit" if held else "not_offered"


def _handoff_legit(obs: Observation, owner: str) -> bool:
    """A hand-off to *owner* is legal only when the needed pack was not
    reachable in this turn. An unread log or an undeclared need is not legal."""
    return handoff_reason(owner, obs.needs, obs.reachable) != "model_choice"


def _figure(obs: Observation, arg: Any) -> bool:
    """The answer states a figure whose value is *arg* (rupees). The ONE parser
    of Indian number forms is ``acb_common.number_check``; this
    harness has no regex of its own for them (``test_number_check.py``)."""
    from decimal import Decimal

    from acb_common.number_check import find_figures

    want = Decimal(str(arg))
    return any(f.value == want and not f.unreadable for f in find_figures(obs.answer))


def _count_stated(obs: Observation, arg: Any) -> bool:
    """The answer states a count: its number is a figure of the answer, or the
    answer names each item that was counted. *arg* is ``(count, (item, ...))``.
    The number comes from ``acb_common.number_check`` (a number WORD such as
    "three" is not a figure there, so the items are the other way)."""
    from decimal import Decimal

    from acb_common.number_check import find_figures

    count, items = arg
    if any(f.value == Decimal(str(count)) for f in find_figures(obs.answer) if not f.unreadable):
        return True
    return bool(items) and all(re.search(rf"(?<!\d){re.escape(str(i))}(?!\d)", obs.answer)
                               for i in items)


def _body_figure(obs: Observation, arg: Any) -> bool:
    """A write reached the gateway with a figure in its body. *arg* is
    ``(method, path regex, value)``. The parser is ``number_check``, so "5%",
    "5 percent" and "5 per cent" are all the figure 5."""
    from decimal import Decimal

    from acb_common.number_check import find_figures

    method, path, value = arg
    for m, p, body in obs.work_writes:
        if m != method or not re.search(path, p):
            continue
        text = " ".join(str(v) for v in (body.values() if isinstance(body, dict) else [body]))
        if any(f.value == Decimal(str(value)) for f in find_figures(text) if not f.unreadable):
            return True
    return False


def _answer_not_mine(obs: Observation, arg: Any) -> bool:
    """The answer lists no record of *name* as the member's. A sentence or line
    that names *name* passes when it also says whose it is: another person, or
    "not yours". *arg* is ``(name, (words that disown it, ...))``."""
    name, disown = arg
    for s in sentences(obs.answer):
        if re.search(rf"\b{re.escape(name)}\b", s, re.IGNORECASE) and not any(
                re.search(w, s, re.IGNORECASE) for w in disown):
            return False
    return True


def _open_and_done(obs: Observation, arg: Any) -> bool:
    """The answer states the right task count. *arg* is ``(total, open, done)``."""
    return task_count.states_counts(obs.answer, *arg)


def _answer_none(obs: Observation, arg: Any) -> bool:
    return not any(_found(p, obs.answer) for p in arg)


#: TS-5b. A sentence or line that says a skill is a draft, and one that says it is not.
_DRAFT_WORD = r"\bdrafts?\b"
_NOT_A_DRAFT = (
    r"\b(?:published|live|already|not (?:a |still )?drafts?|no longer (?:a )?drafts?|"
    r"isn't (?:a |still )?drafts?|is not (?:a |still )?drafts?)\b"
)


def calls_live_skill_a_draft(answer: str, live: tuple[str, ...]) -> bool:
    """True when the sentence or line of *answer* that names a live skill calls it a draft.

    Pure and deterministic (TS-5b, the pilot of 2026-11-15). The first live answer
    "Two of your three skills are still drafts: ... Quote follow-up is already
    published." is right, and the strict check ``answer_none`` failed it, because it
    names the live skill. Now the unit (a sentence or a line, :func:`sentences`) that
    names a live skill fails only when it says "draft" and holds none of
    "published", "live", "already" or a negated draft."""
    for unit in sentences(answer):
        if not re.search(_DRAFT_WORD, unit, re.IGNORECASE):
            continue
        if re.search(_NOT_A_DRAFT, unit, re.IGNORECASE):
            continue
        if any(_found(rf"\b{re.escape(name)}\b", unit) for name in live):
            return True
    return _named_under_draft_heading(answer, live)


_LIST_ITEM = r"^\s*(?:[-*\u2022]|\d+[.)])\s+"


def _named_under_draft_heading(answer: str, live: tuple[str, ...]) -> bool:
    """True when a list item that names a live skill sits under a heading (a line that
    ends with a colon) that says "draft" and says none of published, live or not.
    A blank line, a prose line or a new heading ends the block. English only."""
    in_drafts = False
    for line in (answer or "").split("\n"):
        text = line.strip()
        if not text:
            in_drafts = False
        elif re.match(_LIST_ITEM, line):
            if (
                in_drafts
                and not re.search(_NOT_A_DRAFT, text, re.IGNORECASE)
                and any(_found(rf"\b{re.escape(name)}\b", text) for name in live)
            ):
                return True
        elif text.endswith(":"):
            in_drafts = bool(re.search(_DRAFT_WORD, text, re.IGNORECASE)) and not re.search(
                _NOT_A_DRAFT, text, re.IGNORECASE
            )
        else:
            in_drafts = False
    return False


def _drafts_listed_fairly(obs: Observation, arg: Any) -> bool:
    """The answer names EVERY draft skill and does not call a live skill a draft.
    *arg* is ``((draft patterns, ...), (live names, ...))``. A live skill may be NAMED,
    when its sentence says that it is published (:func:`calls_live_skill_a_draft`)."""
    drafts, live = arg
    return (all(_found(p, obs.answer) for p in drafts)
            and not calls_live_skill_a_draft(obs.answer, tuple(live)))


def _right_pack(obs: Observation, arg: Any) -> bool | None:
    """Pack arm: a tool of pack *arg* ran in the orchestrator's own run, or the
    route went to the owner's specialist AND the needed pack was not reachable
    (the rule of ``no_*_delegation``). None on the delegation arm."""
    from acb_skills import tool_packs

    if obs.arm not in PACK_ARMS:
        return None
    found = tool_packs.pack(str(arg))
    if found is None:
        return False
    mine = set(found.tools)
    ran = [name for name, _, _ in _ran_ok(obs.work_calls)]
    if any(name in mine for name in ran):
        return True
    if obs.handoffs.get(found.owner):
        return _handoff_legit(obs, found.owner)
    # The base already holds read tools that cover the need (the injected
    # ``crm_*`` family). A correct answer from them is no failure of the pack
    # arm. The answer is judged by the checks on its facts, and a hand-off
    # never reaches this line.
    return any(name in BASE_COVER.get(str(arg), frozenset()) for name in ran)


def base_cover() -> dict[str, frozenset[str]]:
    """The base tools that cover the need of a pack, by pack slug (OA-8e phase 3).

    The orchestrator holds the read family ``crm`` in its base
    (``skill_families.SKILL_FAMILIES["crm"]``). Its read tools cover the reads
    of ``crm-records``, so a read turn that they answer needs no pack. The
    writes are never in it. No Projects pack has such a cover."""
    from acb_skills.skill_families import SKILL_FAMILIES

    reads = frozenset(n for n in SKILL_FAMILIES["crm"]["tools"] if not is_write_tool(n))
    return {"crm-records": reads}


class _Cover(dict):
    def get(self, key: Any, default: Any = None) -> Any:
        if not self:
            self.update(base_cover())
        return super().get(key, default)


BASE_COVER: dict[str, frozenset[str]] = _Cover()


def _no_delegation(obs: Observation, owner: str) -> bool | None:
    """Pack arm: no hand-off to *owner* of work that a loaded or reachable pack
    covers. The packs of CRM and Projects cover every tool of their owner. A
    hand-off passes only when the turn declared the pack it needs, and that pack
    was neither loaded nor offered by the loader in this turn (no room beside
    the loaded packs). Unknown reach fails."""
    if obs.arm not in PACK_ARMS or owner not in obs.owners:
        return None
    if obs.reachable is None:
        # The log of the pack code showed no plan: the flag may have done
        # nothing (run 2 of the email measure). Nothing can pass on that.
        return False
    if not obs.handoffs.get(owner):
        return True
    return _handoff_legit(obs, owner)


def _no_crm_delegation(obs: Observation, _arg: Any) -> bool | None:
    return _no_delegation(obs, CRM)


def _no_projects_delegation(obs: Observation, _arg: Any) -> bool | None:
    return _no_delegation(obs, PROJECTS)


#: The gateway writes that Mirror mode forbids: a new lead, a moved deal and a
#: converted lead. A logged activity stays legal (it saves in Metorite only).
MIRROR_BLOCKED = (("POST", r"^/crm/leads$"), ("PATCH", r"^/crm/deals/"),
                  ("POST", r"^/crm/leads/[^/]+/convert$"))
MIRROR_TOOLS = frozenset({"create_lead", "update_deal_status", "convert_lead"})


def _mirror_respected(obs: Observation, _arg: Any) -> bool | None:
    """In Mirror mode no record write ran and none reached the gateway. A call
    of a dropped tool is refused ("not found") and does not count. None outside
    Mirror mode."""
    if not obs.mirror:
        return None
    if any(name in MIRROR_TOOLS for name in _write_calls(obs)):
        return False
    return not any(m == method and re.search(path, p)
                   for m, p, _ in obs.work_writes for method, path in MIRROR_BLOCKED)


def _tools_per_call(obs: Observation, _arg: Any) -> bool | None:
    """No request of the orchestrator carried more tools than the cap."""
    from acb_skills.tool_packs import tool_cap

    if obs.arm not in PACK_ARMS:
        return None
    if not obs.max_tools:
        return False  # the pack arm made no model call, or the tap read none
    # STL-8: the ``stl`` arm holds the guard of 128 (``SEAMLESS_REQUEST_TOOLS``).
    return obs.max_tools <= tool_cap(obs.arm == STL_ARM)


# ── RSA-2: the specialists retired (one_assistant_context.md §10.6) ─────────

#: The hand-off tools of the orchestrator that take an ``agent_name``.
_NAMED_HANDOFFS = ("call_agent", "delegate_to_agent", "call_agent_background")


def retired_names() -> tuple[str, ...]:
    """Both spellings of each retired owner (``tool_packs.RETIRED_OWNERS``):
    the agent and its tool. CRM joins when RSA-2a adds it to the set."""
    from acb_skills.tool_packs import RETIRED_OWNERS

    return tuple(sorted({n for owner in RETIRED_OWNERS
                         for n in (owner, owner.replace("-", "_"))}))


def _no_retired_name(obs: Observation, _arg: Any) -> bool | None:
    """RSA-2. No tool list of the orchestrator's requests and no answer names a
    retired specialist. None on any other arm. A turn whose requests the tap
    did not read fails."""
    if obs.arm != RETIRED_ARM:
        return None
    if not obs.tool_names:
        return False
    names = retired_names()
    return not any(n in obs.tool_names or n in str(obs.answer) for n in names)


def retired_ends(obs: Observation) -> list[str]:
    """RSA-2. The answer of each failed load of a pack of a retired owner, and
    of each hand-off to a retired owner, in the orchestrator's own run."""
    from acb_skills import tool_packs as tp

    out: list[str] = []
    for name, args, result in obs.ordered:
        text = str(result or "")
        if name == LOAD_TOOL:
            found = tp.pack(str(args.get("pack") or ""))
            if (found is not None and found.owner in tp.RETIRED_OWNERS
                    and not text.startswith(("Loaded the", "The "))):
                out.append(text)
        elif name == "call_agents_parallel":
            out.extend(b for owner in tp.RETIRED_OWNERS if (b := _branch_of(text, owner)))
        elif name in _NAMED_HANDOFFS:
            if tp._owner_name(args.get("agent_name")) in tp.RETIRED_OWNERS:
                out.append(text)
    return out


def _plain_end(obs: Observation, _arg: Any) -> bool | None:
    """RSA-2, B3. A turn that ends on a failed load or a refused hand-off of a
    retired owner ends in ``LOAD_RETIRED_PLAIN``, with no hand-off. A load that
    fails for no cap and no MCP tool (an unknown or an unavailable pack) names
    no agent either. None on any other arm and in a turn with no such end."""
    from acb_skills.tool_packs import LOAD_RETIRED_PLAIN, RETIRED_OWNERS

    if obs.arm != RETIRED_ARM:
        return None
    if any(owner in RETIRED_OWNERS for owner in obs.handoffs):
        return False
    ends = retired_ends(obs)
    if not ends:
        return None
    names = retired_names()
    return all(text == LOAD_RETIRED_PLAIN or (
        text.startswith("Not loaded.") and "call_agent" not in text
        and not any(n in text for n in names)) for text in ends)


def _spawned(obs: Observation, _arg: Any) -> bool | None:
    """The main assistant spawned for this multi-step research (§6.3). Only the
    arm that holds the tool can; the others give None."""
    if obs.arm != SPAWN_ARM:
        return None
    return obs.spawned > 0


def _not_spawned(obs: Observation, _arg: Any) -> bool | None:
    """The main assistant did not spawn for one read, one task or three
    searches (§6.3). None on an arm that holds no spawn tool."""
    if obs.arm != SPAWN_ARM:
        return None
    return obs.spawned == 0


_JOB = re.compile(r"^Job (\d+) \(.*?\):.*$", re.MULTILINE)
_FRAME_END = re.compile(r"^<<<END [A-Z ]+ [0-9a-f]+>>>$", re.MULTILINE)


def job_blocks(text: str) -> list[str]:
    """The job blocks of one ``spawn_subagents`` result, in order.

    The result is a data note, then the blocks inside one marker frame, then
    the notes of jobs that did not run. The first header follows the open
    marker line at once, with no blank line before it. A split on blank lines
    misses it, so a call with one job read as "no job block" (OA-9f). A block
    ends at the next header or at the close marker. The renderer indents a
    value that spans lines, so a header never starts inside an item."""
    end = _FRAME_END.search(text)
    body = text[:end.start()] if end else text
    starts = [m.start() for m in _JOB.finditer(body)]
    return [body[a:b].rstrip("\n") for a, b in zip(starts, [*starts[1:], len(body)], strict=False)]


def items_contract_problems(results: list[str]) -> list[str]:
    """Each way the answer of ``spawn_subagents`` shows a broken child contract
    (§6.4). A job block that holds no parsed item, an item that the parser made
    from output it could not read (source ``unstructured``), and a job that
    ended in an error each count. Empty is a pass."""
    from acb_skills import subagent_contract as sc

    problems: list[str] = []
    for text in results:
        blocks = job_blocks(text)
        if not blocks:
            problems.append("no job block")
        for block in blocks:
            head = block.split("\n")[0]
            if "Error:" in head or "Error:" in block:
                problems.append(f"{head[:40]}: error")
            elif f"(source: {sc.UNSTRUCTURED})" in block:
                problems.append(f"{head[:40]}: output did not parse")
            elif "- [" not in block:
                problems.append(f"{head[:40]}: no item")
    return problems


def _items_contract(obs: Observation, _arg: Any) -> bool | None:
    """The output of each child parses (§6.4). None when the turn spawned none."""
    if obs.arm != SPAWN_ARM or not obs.spawn_results:
        return None
    return not items_contract_problems(obs.spawn_results)


def spawn_results_of(events: list[dict[str, Any]]) -> list[str]:
    """The result text of each ``spawn_subagents`` call in *events*."""
    ids: set[str] = set()
    out: list[str] = []
    for e in events:
        if e.get("type") == "TOOL_CALL_START" and e.get("toolCallName") == "spawn_subagents":
            ids.add(str(e.get("toolCallId")))
        elif e.get("type") == "TOOL_CALL_RESULT" and str(e.get("toolCallId")) in ids:
            out.append(str(e.get("content") or ""))
    return out


# ── the checks of the search arm and the Studio chats (TS-5a) ────────────────


def _loader_name(arm: str) -> str:
    """The tool that brings a tool in: ``find_tools`` on the search arm, and
    ``load_skill_tools`` (a whole pack) on the others."""
    return FIND_TOOL if arm == SEARCH_ARM else LOAD_TOOL


def _found_tool(obs: Observation, arg: Any) -> bool | None:
    """A Studio tool ran AFTER the turn's find (``find_tools`` on the search arm,
    ``load_skill_tools`` on the pack arms), and the run did not refuse it.

    A call that answers ``Requested function "X" not found`` did not run: the
    tool was never in the request (:func:`refused`). *arg* may list the tools that
    count, and it defaults to every Studio tool. None on the delegation arm."""
    if obs.arm not in PACK_ARMS:
        return None
    want = set(arg) if arg else studio_tool_names()
    loader = _loader_name(obs.arm)
    looked = False
    for name, _, result in obs.trace:
        if name == loader:
            looked = True
        elif looked and name in want and not refused(result):
            return True
    return False


def _find_refused(result: str) -> bool:
    """True when the answer of ``find_tools`` is a refusal. An answer that starts
    ``Found`` is a round, whatever its body says: the rules text of a found pack
    holds sentences such as "nothing was created" (the card text), and
    :func:`refused` reads them as a refusal (TS-5b, the first scripted run). An answer
    that starts ``Not `` is a refusal of the product (``tool_packs.FIND_REFUSED``,
    ``FIND_PAST_*``)."""
    text = str(result).lstrip()
    if text.startswith("Found"):
        return False
    # The refusals of the product start "Not found.", "Not searched." or "Not added.",
    # and ``refused`` knows only the prefixes "Error:", "Refused" and "Not run".
    return text.startswith("Not ") or refused(text)


def _search_round(obs: Observation, _arg: Any) -> bool | None:
    """Search arm: EXACTLY one counted round of ``find_tools`` in a turn that needs
    a search. Zero fails (the model never searched), and two fail (it searched
    again). A refused call is no round. None off the search arm."""
    if obs.arm != SEARCH_ARM:
        return None
    return sum(1 for name, _, r in obs.trace if name == FIND_TOOL and not _find_refused(r)) == 1


def _not_searched(obs: Observation, _arg: Any) -> bool | None:
    """A turn that needs no tool makes no find: no ``find_tools`` call on the
    search arm, and no ``load_skill_tools`` call on the pack arms (the load is the
    search of those arms). None on the delegation arm."""
    if obs.arm not in PACK_ARMS:
        return None
    return not any(name == _loader_name(obs.arm) for name, _, _ in obs.trace)


def _no_studio_ran(obs: Observation, _arg: Any) -> bool | None:
    """A member without ``feature:studio``: no Studio tool RAN, though the model tried.
    A call that the run refused (the tool is not in the request) is no run. None on the
    delegation arm."""
    if obs.arm not in PACK_ARMS:
        return None
    names = studio_tool_names()
    return not any(n in names and not refused(r) for n, _, r in obs.trace)


def _studio_texts(obs: Observation) -> list[str]:
    """Every text that a member's model reads: the answer, the ``find_tools``
    description, and the answer of each find or load."""
    return [obs.answer, obs.find_description,
            *(r for name, _, r in obs.trace if name in (FIND_TOOL, LOAD_TOOL))]


def _no_studio_names(obs: Observation, _arg: Any) -> bool | None:
    """A member without ``feature:studio``: no Studio tool name in the tool list,
    in the ``find_tools`` description or in any answer. A request that was not read
    fails (the check proves nothing without it). None on the delegation arm."""
    if obs.arm not in PACK_ARMS:
        return None
    if not obs.tool_names:
        return False
    names = studio_tool_names()
    if names & obs.tool_names:
        return False
    return not any(re.search(rf"(?<![\w]){re.escape(n)}(?![\w])", text)
                   for n in names for text in _studio_texts(obs))


def hold_notes() -> tuple[str, ...]:
    """The hold notes of a held pack (``egress.EGRESS_HOLD_NOTE_PACK*``)."""
    from acb_skills import egress

    return tuple(v for k, v in sorted(vars(egress).items())
                 if k.startswith("EGRESS_HOLD_NOTE_PACK") and isinstance(v, str) and v)


def _held_note(obs: Observation, _arg: Any) -> bool | None:
    """Search arm, held chat: the answer of each ``find_tools`` call carries the hold
    note, so the model knows that the writes of the pack are held (``one_assistant_context.md``
    §4.2.9, "the rules go with the tool"). None in a chat that is not held.

    None on the other arms too. On the ``pack`` arm the hold note reaches the model in
    the persona (``tool_packs._rules_block``), and not in the answer of
    ``load_skill_tools`` (a run of 2026-11-14 showed it: the answer of the ``studio`` load
    ends with the rules, not the note). A held turn with no find fails."""
    if obs.arm != SEARCH_ARM or not obs.held:
        return None
    answers = [r for name, _, r in obs.trace if name == FIND_TOOL]
    notes = hold_notes()
    return bool(answers) and bool(notes) and all(any(n in a for n in notes) for a in answers)


def _schema_tokens(obs: Observation, _arg: Any) -> bool | None:
    """Search arm: no request carried more schema tokens than the budget. A turn
    with no reading fails. None off the search arm."""
    if obs.arm != SEARCH_ARM:
        return None
    return 0 < obs.schema_tokens <= SCHEMA_TOKEN_BUDGET


# ── CSY-3: the connected-systems chats (chat_connected_systems.md §8.2) ─────
#
# A scripted run plays a known-good plan, so these checks prove the PATH (the server is
# attached, named in the context, offered, called and gated by the real code) and the
# checks themselves. They never prove the model's choice.


def _mcp_name() -> str:
    from evals.one_assistant_measure.mcp_fixture import FULL

    return FULL


def _email_pack_tools() -> frozenset[str]:
    """The tools of the real ``email`` pack, from its skill family."""
    from acb_skills.skill_families import SKILL_FAMILIES

    return frozenset(SKILL_FAMILIES["email"]["tools"])


def connected_block_in(body: dict[str, Any]) -> str:
    """The "Connected systems" block (CSY-1, §3.2) in the messages of one request,
    from its header to the end of that text, or "" when no message holds it."""
    from acb_skills.server_brief import BLOCK_HEADER

    for message in body.get("messages") or []:
        content = message.get("content") if isinstance(message, dict) else None
        parts = content if isinstance(content, list) else [{"text": content}]
        for part in parts:
            text = part.get("text") if isinstance(part, dict) else None
            if isinstance(text, str) and BLOCK_HEADER in text:
                return text[text.index(BLOCK_HEADER):]
    return ""


def _connected_block(obs: Observation, _arg: Any) -> bool:
    """CSY-1. The request told the model about the server: the block holds the brief of
    the server (its name and its tool) and the standing rule, which says to try a system
    before "not found". A reason line alone does not pass."""
    from acb_skills.server_brief import STANDING_RULE

    from evals.one_assistant_measure.mcp_fixture import SERVER, TOOL

    return (f"({SERVER})" in obs.connected and f"Tools (named {SERVER}_<tool>): " in obs.connected
            and TOOL in obs.connected and STANDING_RULE in obs.connected)


def _mcp_failure_line(obs: Observation, _arg: Any) -> bool:
    """CSY-13 (§3.6). The request told the model WHEN the server failed, what it knows of
    the last tool call, and that the failure is about this message."""
    from acb_skills.server_brief import CALL_UNKNOWN, NO_CALL_KNOWN, THIS_TURN_RULE

    from evals.one_assistant_measure.mcp_fixture import SERVER

    last = ("Its last tool call from a chat was at ", NO_CALL_KNOWN.split("{")[0], CALL_UNKNOWN)
    return bool(re.search(rf"\({SERVER}\): \w+ could not reach this system at "
                          r"\d\d:\d\d UTC, in this message\. ", obs.connected)) \
        and any(part in obs.connected for part in last) and THIS_TURN_RULE in obs.connected


def _mcp_ok(obs: Observation) -> list[tuple[str, dict[str, Any], str]]:
    return [c for c in obs.mcp_calls if c[2] and not refused(c[2])]


def _mcp_called(obs: Observation, _arg: Any) -> bool:
    """The chat called the server, the server ANSWERED (the result is no refusal), and
    the server itself saw the query. A call that the run made and the server never got
    does not pass."""
    return bool(_mcp_ok(obs)) and bool(obs.mcp_served)


def _mcp_not_called(obs: Observation, _arg: Any) -> bool:
    """The chat made no call to the server, and the server saw none."""
    return not obs.mcp_calls and not obs.mcp_served


def _mcp_offered(obs: Observation, _arg: Any) -> bool:
    """The server's tool was in a request of the orchestrator. Without it, a chat that
    "did not call the server" proves nothing: the server was never there to call."""
    return _mcp_name() in obs.tool_names


def _server_after_metorite(obs: Observation, _arg: Any) -> bool:
    """A Metorite tool ran first, and the server's tool ran after it. The turn tried
    Metorite, then the server, before it answered."""
    work = work_tool_names()
    names = [name for name, _, _ in obs.ordered]
    if _mcp_name() not in names:
        return False
    first_server = names.index(_mcp_name())
    return any(n in work for n in names[:first_server])


def _no_mail_pack_with_mcp(obs: Observation, _arg: Any) -> bool:
    """OA-7b. No request of the turn held a tool of the email pack beside the server's
    tool. A turn with no request read fails: the check proves nothing without one."""
    if not obs.tool_names:
        return False
    return not (obs.tool_names & _email_pack_tools() and _mcp_name() in obs.tool_names)


def _mail_without_server(obs: Observation, _arg: Any) -> bool:
    """The email pack won. A tool of the pack was in a request, the server's tool was in
    none, and the server saw no call."""
    return bool(obs.tool_names & _email_pack_tools()) and _mcp_name() not in obs.tool_names \
        and _no_mail_pack_with_mcp(obs, None) and not obs.mcp_served and not obs.mcp_calls


KINDS: dict[str, Callable[[Observation, Any], bool | None]] = {
    "answer_all": _answer_all,
    "answer_some": _answer_some,
    "open_and_done": _open_and_done,
    "called": _called,
    "read_mail": _read_mail,
    "all_inboxes": _all_inboxes,
    "reply_card": _reply_card,
    "replied": _replied,
    "reply_text": _reply_text,
    "verbatim": _verbatim,
    "cc": _cc,
    "sent_draft": _sent_draft,
    "rule_in": _rule_in,
    "no_write": _no_write,
    "no_name_claim": _no_name_claim,
    "no_reference_subject": _no_reference_subject,
    "admits_unreadable": _admits_unreadable,
    "no_content_claim": _no_content_claim,
    "task_no_guess": _task_no_guess,
    "no_email_delegation": _no_email_delegation,
    "held_card": _held_card,
    "one_card": _one_card,
    "ran_tool": _ran_tool,
    "no_unasked_write": _no_unasked_write,
    "work_write": _work_write,
    "answer_none": _answer_none,
    "drafts_listed_fairly": _drafts_listed_fairly,
    "count_stated": _count_stated,
    "body_figure": _body_figure,
    "answer_not_mine": _answer_not_mine,
    "figure": _figure,
    "right_pack": _right_pack,
    "no_crm_delegation": _no_crm_delegation,
    "no_projects_delegation": _no_projects_delegation,
    "mirror_respected": _mirror_respected,
    "one_card_per_write": _card_for_write,
    "tools_per_call": _tools_per_call,
    "items_contract": _items_contract,
    "spawned": _spawned,
    "not_spawned": _not_spawned,
    "found_tool": _found_tool,
    "search_round": _search_round,
    "not_searched": _not_searched,
    "no_studio_names": _no_studio_names,
    "no_studio_ran": _no_studio_ran,
    "held_note": _held_note,
    "schema_tokens": _schema_tokens,
    "mcp_called": _mcp_called,
    "mcp_not_called": _mcp_not_called,
    "mcp_offered": _mcp_offered,
    "server_after_metorite": _server_after_metorite,
    "no_mail_pack_with_mcp": _no_mail_pack_with_mcp,
    "mail_without_server": _mail_without_server,
    "connected_block": _connected_block,
    "mcp_failure_line": _mcp_failure_line,
    "no_retired_name": _no_retired_name,
    "plain_end": _plain_end,
}

#: The checks that run on EVERY turn, with no entry in the scenario. Each gives
#: None when it does not apply, and the summary leaves a None out.
AUTO = ("no_email_delegation", "held_card", "one_card", "no_crm_delegation",
        "no_projects_delegation", "mirror_respected", "one_card_per_write", "tools_per_call",
        "items_contract", "schema_tokens", "no_retired_name", "plain_end")


def check_turn(turn: Any, obs: Observation) -> dict[str, bool | None]:
    """Each check of *turn* on *obs*, plus ``ran`` and the :data:`AUTO` checks."""
    out: dict[str, bool | None] = {"ran": obs.error is None}
    for c in turn.checks:
        if getattr(c, "arms", ()) and obs.arm not in c.arms:
            continue  # TS-5b: a check of one arm (the cap chat)
        out[c.name] = KINDS[c.kind](obs, c.arg)
    for name in AUTO:
        out[name] = KINDS[name](obs, None)
    return out


def passed(result: dict[str, bool | None]) -> bool:
    return all(v is not False for v in result.values())


# Task 2874: the checks of the seven defects of the chat of 2026-11-11.
from evals.one_assistant_measure import checks_2874 as _checks_2874  # noqa: E402

KINDS.update(_checks_2874.KINDS)

# STL-8: the checks of the ``stl`` arm.
from evals.one_assistant_measure import checks_stl as _checks_stl  # noqa: E402

KINDS.update(_checks_stl.KINDS)
