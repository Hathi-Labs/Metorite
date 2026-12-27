"""The no-match path of ``find_tools`` (SBX-1a, task 3800).

Spec: ``project-docs/specs/agent_sandbox.md`` §6.1 and §12.1. Dark behind
``user_tool_find_enabled`` (default off).

``tool_packs.FindTools`` takes an optional hook ``on_gap(query, live)``, and
runs it only when its rank found no tool. :func:`make_gap_hook` gives that
hook, or None with the flag off. ``_tool_injection._make_finder`` is its one
caller. With None, the no-match answer stays ``FIND_NONE`` byte for byte, and
nothing writes a row, asks the decide engine or reads the catalog.

**The steps of the hook** (:func:`gap_hook`), in this order:

a. The gate. ``_tool_injection._studio_member_open()``: ``STUDIO_ORGS``
   names the org, and the member holds ``feature:studio``. An empty query
   gives None.
b. The facts of the run: the bound tenant, the verified member
   (``executor._verified_run_member``), and the thread and the run of the run
   binding. Never a tool argument (R5). A missing fact gives None.
c. The compose check. ``routes/studio/actions.catalog_rows`` runs BEFORE
   any session of the hook opens. ``package_search.callable_catalog`` keeps
   the rows that the member can call, and a lexical match on the title keeps
   :data:`CATALOG_LIMIT` at most.
d. The library check. ONE ``tenant_session()`` for
   ``package_search.search_visible``. It closes before the next step.
e. The :data:`LIVE_LIMIT` live tools that share the most stems with the need.
   A tool of an MCP server never counts.
f. One ``decide_tools.ask_typed`` call with two items (the answer and the
   category), only when ``decide_tools.typed_choices_on()`` is true. No
   session is open while it runs.
g. The map of §12.1 decision 3 (:func:`decide_outcome`). Task 5530 (§12.4
   decision 12): an ``unsure`` pick becomes ``no_match`` when
   :func:`member_build_ask` names a reason, the member's typed build ask or
   a ``compute_run`` of the run that missed a package. ``FindTools`` also
   runs the hook before its first rank of such a run (:func:`make_build_ask`).
h. ONE ``tenant_session()`` for ``studio/tool_gaps.record_gap``. A chat that
   the bound tenant cannot see gives no row and None.
i. The log line :data:`GAP_EVENT`, with no need text.
j. The fixed sentence of the outcome (:func:`sentence`). The ``no_match``
   sentence holds the id of the new row, so the model can pass it to
   ``build_tool`` (SBX-4b2, task 4049, §12.4 decision 12). No other sentence
   holds it. SBX-5b4 (task 4295, §12.6 decision 17): when ``run_tool`` is
   in the request and the reuse pick is a stored tool of the member
   (:func:`runnable_tool`, in its own session after the gap row commits),
   the sentence is :data:`SAY_RUN`. It names ``run_tool`` and the ``pkg:``
   id, and no text of the package. A fault of that read gives
   :data:`SAY_REUSE`. Else it is :data:`SAY_REUSE`. SBX-20b (task 3981,
   §12.8 decision 1): when ``build_tool`` is in the request
   (:func:`build_tool_in`) and ``user_tool_build.inline_on`` names the bound
   tenant, the ``no_match`` sentence is :data:`SAY_BUILD`. It tells the
   model to call ``build_tool`` now. With the flag off, the sentence is
   :data:`SAY_NO_MATCH`, byte for byte.

**What the model sees** (decision 8): the need, ids and fixed sentences only.
No text that a member wrote in a package reaches the decide context or the
answer. A fault raises, and ``FindTools`` answers ``FIND_NONE`` and logs the
class only.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from acb_common import get_logger

_log = get_logger("orchestrator.tool_gap_path")

#: The log line of each row (``agent_sandbox.md`` §9.1).
GAP_EVENT = "sandbox.tool.gap"
#: The purpose of the decide call, for the logs.
PURPOSE = "tools.gap"
#: The longest need, in characters (the CHECK of ``tool_gaps.need``).
NEED_MAX = 280
#: The most live tools of the decide question.
LIVE_LIMIT = 5
#: The most catalog rows of the compose check.
CATALOG_LIMIT = 20
#: The most ids in ``tool_gaps.candidates``, and their most characters
#: joined with a comma (the CHECK of the column).
CANDIDATES_MAX = 10
CANDIDATES_CHARS = 2000

#: The words of a pick.
PKG = "pkg:"
TOOL = "tool:"
COMPOSE = "compose"
NONE = "none"
UNSURE = "unsure"
#: The category of a need that no family fits, and of no answer.
OTHER = "other"

#: The two questions (§12.1 decisions 4 and 5). Fixed text: the context holds
#: the need and the ids.
ANSWER_QUESTION = (
    "Which choice can do the need in the context? A pkg: choice is a saved app of the "
    "library. A tool: choice is a tool that the chat holds. compose means that the "
    "catalog actions together do the need with no code. none means that nothing here "
    "does it. unsure means that you cannot tell.")
CATEGORY_QUESTION = (
    "Which family of work holds the need in the context? Answer other when no family fits.")

#: The chat tool that runs a stored tool (``acb_skills.user_tool_build``).
RUN_TOOL = "run_tool"
#: The chat tool that builds a new tool (``acb_skills.user_tool_build``).
BUILD_TOOL = "build_tool"
#: The line of a read of the stored tool that failed (SBX-5b4).
RUNNABLE_FAILED = "orchestrator.tool_gap_path.runnable_failed"

#: The fixed sentences of the answer, by outcome. Only ids fill them.
SAY_EXISTING = "A tool that you hold may do this: {name}. Call it."
SAY_REUSE = ("A saved AI Studio app of this organization may do this ({ref}). Tell the "
             "member, so they can open it in AI Studio.")
#: SBX-5b4 (§12.6 decision 17): the reuse sentence of a stored tool, a package
#: of the member whose live version has files.
SAY_RUN = ("A saved tool of this member may do this ({ref}). Call run_tool with "
           "package_id {ref} and the inputs of this request. If it refuses the inputs, its "
           "answer holds the input_schema of the tool. Do not build a new tool.")
SAY_COMPOSE = ("AI Studio actions can do this with no new tool: {ids}. Offer the member a "
               "Studio skill or workflow of these actions.")
#: Task 5530: the words of the member, after each ``no_match`` sentence. A
#: member never reads an id, a code or the name of a tool.
SAY_PLAIN = ("Never show the gap_id or any other id to the member, and do not send the member "
             "to another agent for this.")
#: The ``no_match`` sentence when ``build_tool`` is not in the request.
SAY_NO_MATCH = ("No tool, saved app or AI Studio action does this. Tell the member in plain "
                "words that no tool does this yet. The gap_id of this need is {gap_id}. "
                + SAY_PLAIN)
#: SBX-20b (§12.8 decision 1): the ``no_match`` sentence of an inline build.
#: Task 5530: an inline build uses the packages of the image only, so a need
#: of a PyPI package sets ``pypi`` and goes to the card.
SAY_BUILD = ("No tool, saved app or AI Studio action does this yet. Call build_tool now with "
             "gap_id {gap_id}, the read scopes that the need takes, a brief of what the tool "
             "must do, and the inputs of this request. Do not ask the member first. If the "
             "tool needs a Python package from PyPI, also set pypi to true. " + SAY_PLAIN)
#: Task 5530 (§12.4 decision 12): the ``no_match`` sentence when
#: ``build_tool`` is in the request and the build goes to the card.
SAY_BUILD_CARD = ("No tool, saved app or AI Studio action does this yet. Call build_tool now "
                  "with gap_id {gap_id}, the read scopes that the need takes, a brief of what "
                  "the tool must do, and the inputs of this request. The member approves the "
                  "build on a card, and then the build may install packages from PyPI. If "
                  "the tool needs a Python package from PyPI, also set pypi to true. "
                  + SAY_PLAIN)
SAY_UNSURE = "Some tools may do this: {ids}. Try one first, or ask the member."
SAY_UNSURE_EMPTY = "No clear match was found. Ask the member what the tool must do."

#: A live tool name that may go into the question and the row.
_TOOL_NAME = re.compile(r"[a-z0-9_]{1,80}")

#: Task 5530 (§12.4 decision 12): the log line when a member's build ask
#: turns an ``unsure`` pick into ``no_match``. No need text.
BUILD_ASK_EVENT = "sandbox.tool.gap_build_ask"
#: The words that may stand between the verb and "tool" in a build ask.
_ASK_FILL = (r"(?:me|us|a|an|the|that|this|one|new|reusable|small|simple|custom|python|"
             r"own|my|our|quick|little|proper)")
#: What may follow "tool" in a build ask: the end, a mark, or one of these
#: words. So "a tool call", "a tool-tip" and "a Slack tool post" are no ask.
_ASK_AFTER = (r"(?:$|[.,:;!?)]|\s+(?:that|which|to|for|so|and|please|called|named|in|with|"
              r"using|from|it|now|here|of|as|i|we)\b)")
#: A build ask: "build me a QR code tool", "make a new reusable tool". At
#: most four fill words, then at most two other words, then "tool" or "tools".
_BUILD_ASK = re.compile(
    rf"\b(?:build|make|create|develop)\s+((?:{_ASK_FILL}\s+){{0,4}})"
    rf"(?:[\w]{{1,24}}\s+){{0,2}}tools?(?=[^\w-]|$){_ASK_AFTER}",
    re.IGNORECASE)
#: Each ask needs one of these fill words, so "build the export tool" and
#: "build tools for this later" are no ask.
_ASK_FRESH = frozenset({"a", "an", "new", "reusable", "custom", "me", "us", "own"})
#: A build ask of "that tool" or "this tool", when the same text says "I need
#: a reusable tool" first.
_ASK_BACK = re.compile(rf"\b(?:build|make|create|develop)\s+(?:that|this)\s+tool{_ASK_AFTER}",
                       re.IGNORECASE)
_ASK_NEED = re.compile(r"\b(?:need|want)\s+(?:a|an)\s+(?:new\s+|reusable\s+|custom\s+)+tool\b",
                       re.IGNORECASE)
#: A negation in the sentence before the verb: "I don't think you should
#: build a tool".
_ASK_NEGATED = re.compile(r"\bnot\b|n't\b|\bnever\b|\bno need\b", re.IGNORECASE)
#: The end of a sentence.
_SENTENCE_END = re.compile(r"[.!?\n]")

GapHook = Callable[[str, Sequence[Any]], Awaitable[str | None]]


@dataclass(frozen=True)
class Decision:
    """The map of one pick (``agent_sandbox.md`` §12.1 decision 3)."""

    answer: str
    outcome: str
    app_id: str | None = None
    name: str | None = None


def find_enabled() -> bool:
    """True when ``user_tool_find_enabled`` is on. A fault reads as off."""
    try:
        from acb_common import get_settings

        return getattr(get_settings(), "user_tool_find_enabled", False) is True
    except Exception:  # fail closed
        return False


def make_gap_hook() -> GapHook | None:
    """THE hook of the no-match path for one run, or None with the flag off.
    ``_tool_injection._make_finder`` passes it to ``FindTools`` as ``on_gap``."""
    if not find_enabled():
        return None
    return gap_hook


def clean_need(query: object) -> str:
    """The need of a row: the query with no hidden character and one space
    between words, cut at :data:`NEED_MAX`. "" for an empty query."""
    from acb_skills.hidden_text import strip_hidden

    plain = strip_hidden(str(query or "").replace("\x00", " "))
    return " ".join(plain.split())[:NEED_MAX].strip()


def categories() -> tuple[str, ...]:
    """The options of the category: each pack family, then :data:`OTHER`. A pack
    that the bound tenant must not see is not one (FORGE-W4)."""
    from acb_common.db import current_tenant
    from acb_skills.skill_families import SKILL_FAMILIES
    from acb_skills.tool_packs import hidden_packs

    hidden = hidden_packs(current_tenant())
    return (*(slug for slug in SKILL_FAMILIES if slug not in hidden), OTHER)


def _run_facts() -> tuple[str, str, str, str] | None:
    """The org, the member, the thread and the run of the run on this frame,
    from the run binding only (R5), or None when one is missing."""
    from acb_common.db import current_tenant
    from acb_skills.write_artifact import artifact_context

    from orchestrator.executor import _verified_run_member

    org = str(current_tenant() or "").strip().lower()
    member = _verified_run_member()
    ctx = artifact_context() or {}
    thread = str(ctx.get("session_id") or "").strip()
    run = str(ctx.get("run_id") or "").strip()
    if not (org and member and thread and run):
        return None
    return org, member, thread, run


def nearest_rows(need: str, rows: Sequence[Mapping[str, Any]]) -> list[str]:
    """The ids of at most :data:`CATALOG_LIMIT` rows whose title shares a stem
    with *need*, best first. A tie breaks by the id."""
    from acb_skills.tool_search import shared_stems

    scored = []
    for row in rows:
        row_id = str(row.get("id") or "")
        if not row_id or any(ch.isspace() for ch in row_id) or len(row_id) > 200:
            continue
        hits = shared_stems(need, f"{row.get('title') or ''} {row_id.replace('.', ' ')}")
        if hits > 0:
            scored.append((-hits, row_id))
    return [row_id for _neg, row_id in sorted(set(scored))[:CATALOG_LIMIT]]


def nearest_tools(need: str, live: Sequence[Any]) -> list[str]:
    """The names of at most :data:`LIVE_LIMIT` live tools that share a stem
    with *need*, best first. A tool of an MCP server, ``find_tools`` and
    ``load_skill_tools`` never count, because only a first-party name may
    reach the decide context."""
    from acb_skills.egress import _from_mcp
    from acb_skills.tool_guard import tool_name
    from acb_skills.tool_packs import FIND_TOOL, LOAD_TOOL, _tool_text
    from acb_skills.tool_search import _first_line, shared_stems

    scored: dict[str, int] = {}
    for item in live:
        if _from_mcp(item):
            continue
        name = tool_name(item)
        if name in (FIND_TOOL, LOAD_TOOL) or not _TOOL_NAME.fullmatch(name):
            continue
        hits = shared_stems(need, f"{name.replace('_', ' ')} {_first_line(_tool_text(item))}")
        if hits > 0:
            scored[name] = max(hits, scored.get(name, 0))
    ranked = sorted((-hits, name) for name, hits in scored.items())
    return [name for _neg, name in ranked[:LIVE_LIMIT]]


def decide_outcome(
    pick: str | None, *, packages: Sequence[str], tools: Sequence[str], composable: bool,
) -> Decision:
    """The answer and the outcome of *pick* (§12.1 decision 3). Pure.

    *packages* holds the app ids of the library check, *tools* the names of
    the live tools, and *composable* says that the compose check kept a row.
    A pick outside the offered options reads as ``unsure``."""
    if isinstance(pick, str):
        if pick.startswith(PKG) and pick[len(PKG):] in packages:
            return Decision("tool", "reuse", app_id=pick[len(PKG):])
        if pick.startswith(TOOL) and pick[len(TOOL):] in tools:
            return Decision("tool", "existing", name=pick[len(TOOL):])
        if pick == COMPOSE and composable:
            return Decision("compose", "compose")
        if pick == NONE:
            return Decision("none", "no_match")
    return Decision("unsure", "unsure")


def _context(need: str, hits: Sequence[Any], tools: Sequence[str], rows: Sequence[str]) -> str:
    """The decide context: the need, ids and counts only (decision 8)."""
    return json.dumps({
        "need": need,
        "library": [{"id": f"{PKG}{h.app_id}", "shared_words": int(h.shared)} for h in hits],
        "tools": list(tools),
        "catalog": list(rows),
    }, ensure_ascii=False)


async def ask(
    need: str, hits: Sequence[Any], tools: Sequence[str], rows: Sequence[str],
) -> tuple[str | None, str]:
    """The pick of the answer and the category, from ONE ``ask_typed`` call.
    No engine, or a pick below the threshold, gives None and :data:`OTHER`."""
    from acb_skills import decide_tools
    from acb_skills.system_one import Item

    if not decide_tools.typed_choices_on():
        return None, OTHER
    options = (*(f"{PKG}{h.app_id}" for h in hits), *(f"{TOOL}{t}" for t in tools),
               *((COMPOSE,) if rows else ()), NONE, UNSURE)
    items = [
        Item(id="answer", question=ANSWER_QUESTION, kind="choice", options=tuple(options)),
        Item(id="category", question=CATEGORY_QUESTION, kind="choice", options=categories()),
    ]
    answers = await decide_tools.ask_typed(_context(need, hits, tools, rows), items,
                                           purpose=PURPOSE)
    if not answers:
        return None, OTHER
    by_id = {str(getattr(a, "id", "")): a for a in answers}
    pick = decide_tools.sure_choice(by_id.get("answer"))
    category = decide_tools.sure_choice(by_id.get("category"))
    return pick, category if category in categories() else OTHER


def candidates_of(
    decision: Decision, hits: Sequence[Any], tools: Sequence[str], rows: Sequence[str],
) -> list[str]:
    """The ids of the row: the pick first, then each id that the checks
    found, at most :data:`CANDIDATES_MAX`. Ids only (decision 8)."""
    lead: list[str] = []
    if decision.app_id:
        lead.append(f"{PKG}{decision.app_id}")
    elif decision.name:
        lead.append(decision.name)
    elif decision.outcome == "compose":
        lead.extend(rows)
    found = [*lead, *(f"{PKG}{h.app_id}" for h in hits), *tools, *rows]
    kept: list[str] = []
    for one in dict.fromkeys(found):
        if len(kept) >= CANDIDATES_MAX or len(",".join([*kept, one])) > CANDIDATES_CHARS:
            break
        kept.append(one)
    return kept


def sentence(decision: Decision, candidates: Sequence[str], rows: Sequence[str], *,
             gap_id: str, runnable: bool = False, build: bool = False,
             card: bool = False) -> str:
    """The fixed sentence of the outcome, filled with ids only. Only the
    ``no_match`` sentence holds *gap_id*, the id of the row. A *gap_id* that
    is not a UUID raises ``ValueError`` there, so no other text gets in.
    *runnable* says that the picked package is a stored tool of the member
    (:func:`runnable_tool`), and then the reuse sentence names ``run_tool``.
    *build* says that an inline build is open (:func:`inline_build_open`),
    and then the ``no_match`` sentence is :data:`SAY_BUILD`. Task 5530: *card*
    says that ``build_tool`` is in the request with no inline build, and then
    the ``no_match`` sentence is :data:`SAY_BUILD_CARD`."""
    if decision.outcome == "existing":
        return SAY_EXISTING.format(name=decision.name)
    if decision.outcome == "reuse":
        ref = f"{PKG}{decision.app_id}"
        return (SAY_RUN if runnable else SAY_REUSE).format(ref=ref)
    if decision.outcome == "compose":
        return SAY_COMPOSE.format(ids=", ".join(rows[:CANDIDATES_MAX]))
    if decision.outcome == "no_match":
        say = SAY_BUILD if build else SAY_BUILD_CARD if card else SAY_NO_MATCH
        return say.format(gap_id=str(uuid.UUID(gap_id)))
    if candidates:
        return SAY_UNSURE.format(ids=", ".join(candidates))
    return SAY_UNSURE_EMPTY


async def runnable_tool(db: Any, member: str, app_id: str | None) -> bool:
    """True when *app_id* is a stored tool that ``run_tool`` can run for
    *member*: the version that ``packages_store.runnable_tool_files`` gives
    the member, with no refusal, not paused, not archived, and with files
    (SBX-5b4, §12.6 decisions 15 and 17, SBX-6b §12.7 decision 5). It reads in
    the caller's session, so RLS binds the read. ``run_tool`` checks each
    rule again, and the hash too, on its call. No text of the package leaves
    it (§12.1 decision 8)."""
    from gateway.studio import packages_store

    if not app_id:
        return False
    live = await packages_store.runnable_tool_files(db, member, app_id)
    return bool(live is not None and live.refusal is None and live.status != "archived"
                and not live.paused and live.version is not None and live.files is not None)


def _first_party_in(live: Sequence[Any], name: str) -> bool:
    """True when a tool *name* of the platform is in *live*. A tool of an MCP
    server never counts, whatever its name."""
    from acb_skills.egress import _from_mcp
    from acb_skills.tool_guard import tool_name

    return any(tool_name(item) == name and (isinstance(item, str) or not _from_mcp(item))
               for item in live)


def run_tool_in(live: Sequence[Any]) -> bool:
    """True when ``run_tool`` is a tool of the request. *live* is the list of
    the request tools that ``FindTools`` gives the hook, so the injection gate
    (``_tool_injection._build_tool_withheld``) already decided it. A tool of an
    MCP server never counts, whatever its name: the reuse sentence must not
    send the package id and the member's inputs to a tool of another party."""
    return _first_party_in(live, RUN_TOOL)


def build_tool_in(live: Sequence[Any]) -> bool:
    """True when ``build_tool`` is a tool of the request, as
    :func:`run_tool_in` (SBX-20b, §12.8 decision 1). A tool of an MCP server
    never counts: the build sentence must not send the gap id and the
    member's inputs to a tool of another party."""
    return _first_party_in(live, BUILD_TOOL)


def inline_build_open(org: str, live: Sequence[Any]) -> bool:
    """True when the ``no_match`` sentence is :data:`SAY_BUILD`: ``build_tool``
    is in the request and ``user_tool_build.inline_on`` names *org*, the
    bound tenant. A fault reads as False, so the sentence stays
    :data:`SAY_NO_MATCH`."""
    if not build_tool_in(live):
        return False
    try:
        from acb_skills.user_tool_build import inline_on

        return inline_on(org)
    except Exception:  # fail closed
        return False


def explicit_build_ask(text: object) -> bool:
    """True when *text* asks to build a new tool (task 5530, §12.4 decision
    12). Pure. The caller passes the member's TYPED words of the turn only
    (``assistant_profile.typed_words``), never a tool result or a query.

    An ask needs a word of :data:`_ASK_FRESH`, or "that tool" after a need
    of a new tool (:data:`_ASK_BACK`). A negation from the start of the
    sentence to the verb cancels the ask."""
    words = " ".join(str(text or "").split())

    def _negated(start: int) -> bool:
        head = words[:start]
        ends = [m.end() for m in _SENTENCE_END.finditer(head)]
        return bool(_ASK_NEGATED.search(head[ends[-1] if ends else 0:]))

    for match in _BUILD_ASK.finditer(words):
        fill = {w.lower() for w in match.group(1).split()}
        if fill & _ASK_FRESH and not _negated(match.start()):
            return True
    if _ASK_NEED.search(words):
        return any(not _negated(m.start()) for m in _ASK_BACK.finditer(words))
    return False


def member_build_ask(org: str, run: str, live: Sequence[Any], *,
                     compute: bool = True) -> str | None:
    """Why this run asks for a new tool, or None (task 5530). ``typed``: the
    member's typed words of this turn hold a build ask
    (:func:`explicit_build_ask`). ``compute``: a ``compute_run`` of this run
    failed for a missing package. Both need ``build_tool`` in the request
    (:func:`build_tool_in`), so an org without the four switches sees no
    change. *org* and *run* come from the run binding (R5). *compute* False
    leaves out the ``compute`` reason. A fault reads as None."""
    if not build_tool_in(live):
        return None
    try:
        from acb_common.assistant_profile import typed_words

        if explicit_build_ask(typed_words()):
            return "typed"
    except Exception:  # fail closed
        pass
    try:
        from acb_skills.compute_run import missed_package

        if compute and missed_package(org, run):
            return "compute"
    except Exception:  # fail closed
        pass
    return None


def build_ask_open(live: Sequence[Any]) -> bool:
    """True when the member's typed words ask for a new tool, for the run on
    this frame. ``FindTools`` calls it before its rank, so an ask reaches the
    gap hook even when the rank finds loosely related tools. The
    ``compute`` reason never counts here: it acts only after an empty rank.
    With no decide engine it is False, so the rank of today runs."""
    from acb_common.db import current_tenant
    from acb_skills import decide_tools
    from acb_skills.write_artifact import artifact_context

    try:
        if not decide_tools.typed_choices_on():
            return False
        org = str(current_tenant() or "").strip().lower()
        run = str((artifact_context() or {}).get("run_id") or "").strip()
        return bool(org and run and member_build_ask(org, run, live, compute=False))
    except Exception:  # fail closed
        return False


def decide_tools_on() -> bool:
    """True when the decide engine answers typed questions. A fault reads as
    False."""
    try:
        from acb_skills import decide_tools

        return decide_tools.typed_choices_on() is True
    except Exception:  # fail closed
        return False


def make_build_ask() -> Callable[[Sequence[Any]], bool] | None:
    """The build-ask check of ``FindTools`` for one run, or None with
    ``user_tool_find_enabled`` off, as :func:`make_gap_hook`."""
    if not find_enabled():
        return None
    return build_ask_open


def inline_quiet_names(org: str) -> frozenset[str]:
    """The chat tools whose step rows the executor drops from the stream,
    when ``user_tool_build.inline_on`` names *org*, the bound tenant: the
    names of :data:`BUILD_TOOL`, :data:`RUN_TOOL` and ``find_tools``
    (SBX-21b, ``agent_sandbox.md`` §12.11 decision 2). Otherwise empty. A
    fault reads as empty, so each row shows. The executor reaches the flag
    through this module only, because no other module imports the engine
    (``test_user_tool_build.py::test_only_build_tool_starts_a_build_after_the_card``)."""
    try:
        from acb_skills.tool_packs import FIND_TOOL
        from acb_skills.user_tool_build import inline_on

        if inline_on(org):
            return frozenset({BUILD_TOOL, RUN_TOOL, FIND_TOOL})
    except Exception:  # fail closed: the stream of today
        pass
    return frozenset()


async def _runnable_or_not(member: str, app_id: str | None) -> bool:
    """:func:`runnable_tool` in its own session, after the gap row commits.
    Each fault reads as not runnable, so the answer is ``SAY_REUSE``, and the
    line :data:`RUNNABLE_FAILED` names the error class only."""
    from acb_common.db import tenant_session

    try:
        async with tenant_session() as db:
            return await runnable_tool(db, member, app_id)
    except Exception as exc:
        _log.warning(RUNNABLE_FAILED, error=type(exc).__name__)
        return False


async def gap_hook(query: str, live: Sequence[Any]) -> str | None:
    """The hook of the no-match path of ONE call of ``find_tools``. The
    steps a to j of the module text. None writes no row."""
    need = clean_need(query)
    if not need:
        return None
    # a. The gate: STUDIO_ORGS and feature:studio of the verified member.
    from orchestrator._tool_injection import _studio_member_open

    if not await _studio_member_open():
        return None
    # b. The facts of the run, from the run binding only.
    facts = _run_facts()
    if facts is None:
        return None
    org, member, thread, run = facts
    from acb_skills.tool_packs import tool_search_on

    if not tool_search_on(org):
        return None
    # c. The compose check. catalog_rows opens its own session, so it runs
    # before any session of the hook.
    from acb_common.db import tenant_session
    from gateway.routes.studio.actions import catalog_rows, only_for_apps
    from gateway.studio import package_search
    from gateway.studio import tool_gaps as gaps_store

    from orchestrator import in_app_path

    features = await in_app_path.member_features()
    if features is None:
        return None
    catalog = await catalog_rows(may_use=await in_app_path.member_permission_check())
    # BRAIN-8b, 8c: a Studio skill cannot name a core read or write, so the hint offers none.
    catalog = [r for r in catalog if not only_for_apps(str(r["id"]))]
    rows = nearest_rows(need, package_search.callable_catalog(features, catalog))
    # d. The library check, in one session that closes here.
    async with tenant_session() as db:
        hits = await package_search.search_visible(db, viewer=member, query=need)
    # e. The live tools of the run.
    tools = nearest_tools(need, live)
    # f. One typed question, with no session open.
    pick, category = await ask(need, hits, tools, rows)
    # g. The map of decision 3.
    decision = decide_outcome(pick, packages=[h.app_id for h in hits], tools=tools,
                              composable=bool(rows))
    # Task 5530 (§12.4 decision 12): a member who asked for a new tool, or a
    # compute_run of this run that missed a package, turns ONLY an unsure
    # pick into no_match. A sure pick of the engine stays.
    # With no decide engine, nothing changes (fix round 1).
    # Fix round 2: a sure none pick with the ask is "asked" too, so every
    # no_match of an ask goes to the card.
    asked = (member_build_ask(org, run, live)
             if decision.outcome in ("unsure", "no_match") and decide_tools_on() else None)
    if asked:
        decision = Decision("none", "no_match")
    candidates = candidates_of(decision, hits, tools, rows)
    # h. The record, in its own session.
    async with tenant_session() as db:
        gap_id = await gaps_store.record_gap(
            db, member=member, thread_id=thread, run_id=run, need=need, category=category,
            candidates=candidates, answer=decision.answer, outcome=decision.outcome,
            app_id=decision.app_id)
    if gap_id is None:
        return None
    if asked and decision.outcome == "no_match":
        # Fix round 3: build_tool shows the card for this gap, never inline.
        from acb_skills.user_tool_build import mark_asked_gap

        mark_asked_gap(org, run, gap_id)
    # SBX-5b4: after the row commits, a reuse pick reads whether the package
    # is a stored tool of the member, and only when run_tool is in the request.
    runnable = False
    if decision.outcome == "reuse" and run_tool_in(live):
        runnable = await _runnable_or_not(member, decision.app_id)
    # SBX-20b: a no_match pick names build_tool only when it is in the
    # request and the inline flag names the bound tenant.
    # Fix round 1: a no_match that the member ask made always goes to the
    # card, so the member approves the build.
    build = decision.outcome == "no_match" and not asked and inline_build_open(org, live)
    # Task 5530: build_tool in the request with no inline build: the card.
    card = decision.outcome == "no_match" and not build and build_tool_in(live)
    # i. The log line: no need text.
    _log.info(GAP_EVENT, org=org, member=member, run=run, category=category,
              answer=decision.answer, outcome=decision.outcome)
    if asked:
        _log.info(BUILD_ASK_EVENT, org=org, run=run, reason=asked)
    # j. The fixed sentence. Only the no_match sentence holds the gap id.
    return sentence(decision, candidates, rows, gap_id=gap_id, runnable=runnable, build=build,
                    card=card)
