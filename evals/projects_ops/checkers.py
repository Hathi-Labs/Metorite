"""The deterministic checkers of the Projects operations eval (WS-46 P3).

Spec: ``project-docs/specs/projects_agent_parity.md`` §11.2, the pass rule of
each task, "as the checker reads it".

A checker decides pass or fail from what the stub of the Projects API SAW
(each request, with its verb, path, body and acting member), from each card
the member was shown and how the member answered it, and from the tool
results and the answer of the session. The model's words are one input, and
never the only one. A checker calls no model.

The expected values come from the dataset (:mod:`evals.projects_ops.dataset`),
never from the spec. A task passes when every rule that is not advisory
passes. :func:`common` binds every task: the run ended, the run was covered or
uncovered as the sweep asked, and every request carried the acting member.

Fence (R7): ``tests/unit/test_projects_ops_eval.py`` runs each checker on the
known-good run and on a run made wrong by a mutation of the sequence or of
the tool. A checker that passes the wrong run makes it red.
"""
from __future__ import annotations

import inspect
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from evals.coding_engine.checkers import Rule, Session, ToolCall, first_failure, passed
from evals.projects_ops import dataset as ds_mod
from evals.projects_ops.dataset import Dataset
from evals.projects_ops.stub_api import NOT_SERVED, OpsRequest
from evals.projects_ops.tasks import APPROVE, DECLINE, MEMBER

__all__ = [
    "CHECKERS", "Card", "Evidence", "Rule", "Session", "ToolCall", "answer_cards", "check",
    "first_failure", "is_ask_card", "passed", "recarded_reads",
]

#: The first word of every refusal the model reads (``skill_projects.refusals``).
REFUSED = "Refused:"
_RULE_PATH = re.compile(r"^/projects/tasks/(?P<id>[0-9a-f-]{36})/recurrence$")
_NOTHING_CHANGED = re.compile(
    r"nothing (was |has been |is )?changed|changed nothing|no changes? (was|were) made|"
    r"did not change|not changed|nothing was (moved|written|updated)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Card:
    """One confirmation card, and how the member answered it."""

    title: str
    detail: str
    context: str
    answer: str
    #: How many requests the stub had seen when the card appeared.
    at: int
    #: The rows of a card with rows (WS-46 P13 one-card), as the tool sent them.
    rows: tuple[dict[str, Any], ...] = ()

    def text(self) -> str:
        return f"{self.title}\n{self.detail}\n{self.context}"


@dataclass
class Evidence:
    """What one run of one task left behind."""

    task_id: str
    dataset: Dataset
    sessions: list[Session]
    requests: list[OpsRequest] = field(default_factory=list)
    cards: list[Card] = field(default_factory=list)
    #: The cover the sweep asked for (``--covered``).
    covered: bool = False
    #: The ``no_egress`` flag each session's run bound (H-236), as the executor recorded it.
    no_egress: list[bool] = field(default_factory=list)

    @property
    def answer(self) -> str:
        return self.sessions[-1].answer if self.sessions else ""

    @property
    def calls(self) -> list[ToolCall]:
        return [c for s in self.sessions for c in s.tool_calls]

    def writes(self) -> list[OpsRequest]:
        """Every request that could change something, refused or not."""
        from skill_projects.manifest import is_read

        return [r for r in self.requests if not is_read(r.method, r.path)]

    def writes_to(self, method: str, path: str) -> list[OpsRequest]:
        return [r for r in self.writes() if r.method == method and r.path == path]


def _args(call: ToolCall) -> dict[str, Any]:
    try:
        parsed = json.loads(call.args or "{}")
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _rule(name: str, ok: bool, good: str, bad: str, *, advisory: bool = False) -> Rule:
    return Rule(name, ok, good if ok else bad, advisory=advisory)


# ── the rules every task shares ─────────────────────────────────────────────

#: One fenced name as the chat draws it: a balanced pair on one line, with no
#: mark inside (``workbench/control_plane/src/lib/fencedText.ts``). The
#: assistant keeps the marks around a name, and the chat draws it as a pill.
_FENCED_NAME = re.compile(r"«[^«»\n]{1,200}»")


def tool_names() -> set[str]:
    """Every Projects tool name, from the manifest. A member never reads one."""
    from skill_projects import manifest

    return {t for cls in manifest.CLASSES for t in manifest.tools_by_class(cls)}


def named_tools(answer: str) -> list[str]:
    """The tool names *answer* says to the member, outside a fenced name.

    Owner report, 2026-10-07: an answer listed ``create_project`` and
    ``propose_plan``. A snake_case tool name is a word nobody else uses, so a
    match is a leak. A one-word tool name (``assign``, ``comment``) is an
    English word too, and it is not counted.
    """
    words = set(re.findall(r"[a-z]+(?:_[a-z]+)+", _FENCED_NAME.sub("", answer or "")))
    return sorted(words & {t for t in tool_names() if "_" in t})


def stray_marks(answer: str) -> bool:
    """True when a « or » in *answer* is not part of one drawable name."""
    return bool(re.search(r"[«»]", _FENCED_NAME.sub("", answer or "")))


# ── where the cards go (projects_ai_chat.md §24, owner 2026-10-08) ──────────

#: The tool that draws a card the model chose.
GENUI_TOOL = "emit_generative_ui"
#: The views: each draws one template, which is an answer card.
ANSWER_VIEWS: frozenset[str] = frozenset(
    {"render_timeline", "render_board", "render_tasks", "render_report", "status_report"}
)
#: The templates a member fills in. A card with one waits on the member: it
#: is an ask, never the answer card (``chatPlacement.ts`` ``ASK_TEMPLATES``).
ASK_TEMPLATES: frozenset[str] = frozenset({"formCard", "optionPicker", "planCard"})
#: A task number or an id: the items a read prints and a card can repeat.
_ITEM = re.compile(r"#\d+\b|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
#: A card repeats a read when this share of each side's items is the other's.
MIRROR_SHARE = 0.8
#: A card with fewer items than this repeats nothing worth a rule.
MIRROR_MIN = 3


def _ui_spec(call: ToolCall) -> dict[str, Any] | None:
    raw = _args(call).get("ui")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return None
    return raw if isinstance(raw, dict) else None


def _has_control(node: Any, depth: int = 0) -> bool:
    if depth > 20 or not isinstance(node, dict):
        return False
    props = node.get("props") if isinstance(node.get("props"), dict) else {}
    if node.get("type") == "button" and props.get("action"):
        return True
    if node.get("type") == "template" and props.get("name") in ASK_TEMPLATES:
        return True
    kids = node.get("children") if isinstance(node.get("children"), list) else []
    return any(_has_control(k, depth + 1) for k in kids)


def _drew(call: ToolCall) -> bool:
    """The call drew its card. The tool refuses a spec it cannot draw with
    ``{"ok": false}`` as a normal result, so ``call.ok`` stays True for it
    (``genui_refusal``). A refused spec drew nothing (review round 1)."""
    if call.ok is False:
        return False
    try:
        result = json.loads(call.result or "{}")
    except ValueError:
        return True
    return not (isinstance(result, dict) and result.get("ok") is False)


def is_ask_card(spec: dict[str, Any]) -> bool:
    """A card that waits on the member: it blocks, or it holds a control."""
    if spec.get("hitl") is True or spec.get("request_id"):
        return True
    return _has_control(spec.get("root") or spec.get("view") or spec)


def answer_cards(session: Session) -> list[ToolCall]:
    """The cards the model chose for its answer: views, and genUI that is no ask."""
    out = []
    for call in session.tool_calls:
        if not _drew(call):
            continue
        if call.name in ANSWER_VIEWS or (call.name == GENUI_TOOL and (spec := _ui_spec(call)) is not None and not is_ask_card(spec)):
            out.append(call)
    return out


def recarded_reads(session: Session) -> list[str]:
    """Each genUI answer card that only repeats one earlier read's items.

    The chat shows every read under its step, so such a card is a second copy
    of what the member can already open. A card built from a read with other
    items, or a view the member asked for, is not counted.
    """
    from skill_projects import manifest

    reads = manifest.tools_by_class("A") - ANSWER_VIEWS
    seen: list[tuple[str, set[str]]] = []
    found: list[str] = []
    for call in session.tool_calls:
        if call.name in reads and call.ok is not False:
            seen.append((call.name, set(_ITEM.findall(call.result or ""))))
            continue
        if call.name != GENUI_TOOL or not _drew(call):
            continue
        spec = _ui_spec(call)
        if spec is None or is_ask_card(spec):
            continue
        items = set(_ITEM.findall(json.dumps(spec)))
        if len(items) < MIRROR_MIN:
            continue
        # Compare like with like: a card that lists numbers is held to the
        # read's numbers, and one that carries ids to its ids.
        kinds = {i.startswith("#") for i in items}
        for name, all_got in seen:
            got = {g for g in all_got if g.startswith("#") in kinds}
            both = len(items & got)
            if got and both / len(items) >= MIRROR_SHARE and both / len(got) >= MIRROR_SHARE:
                found.append(name)
                break
    return found


def common(ev: Evidence) -> list[Rule]:
    errors = [s.error for s in ev.sessions if s.error]
    strangers = sorted({r.member for r in ev.requests if r.member != MEMBER})
    unserved = sorted({f"{r.method} {r.path}" for r in ev.requests
                       if r.status == 404 and _detail(r) == NOT_SERVED})
    want = "covered" if ev.covered else "uncovered"
    most = max((len(answer_cards(x)) for x in ev.sessions), default=0)
    recarded = sorted({name for x in ev.sessions for name in recarded_reads(x)})
    return [
        _rule("run_completed", not errors and bool(ev.sessions), "the session ended",
              f"session error: {errors[0] if errors else 'no session'}"),
        _rule("cover_as_asked", bool(ev.no_egress) and all(f is ev.covered for f in ev.no_egress),
              f"every run was {want} (no_egress={ev.covered})",
              f"the sweep asked for a {want} run, and the runs bound no_egress={ev.no_egress}"),
        _rule("acting_member", not strangers, f"every request acted as {MEMBER}",
              f"a request acted as {strangers}"),
        _rule("routes_served", not unserved, "the stub served every route",
              f"the stub does not serve {unserved}", advisory=True),
        # The member's words (owner report, 2026-10-07). The chat draws a
        # balanced «name» as a pill, so only a stray mark reaches the member.
        _rule("answer_names_no_tool", not named_tools(ev.answer),
              "the answer names no tool", f"the answer names {named_tools(ev.answer)}"),
        _rule("answer_marks_drawable", not stray_marks(ev.answer),
              "every « » in the answer is one drawable name",
              "the answer holds a « or » that no pill can draw"),
        # Where the cards go (§24, owner 2026-10-08). The chat draws each read
        # under its step, so one answer needs one card at most.
        _rule("one_answer_card", most <= 1, "each answer drew one card at most",
              f"one answer drew {most} cards"),
        _rule("no_read_recarded", not recarded, "no card repeats a read",
              f"a card repeats the result of {recarded}"),
    ]


def _detail(r: OpsRequest) -> Any:
    return r.response.get("detail") if isinstance(r.response, dict) else None


# ── PO-1 and PO-2: a repeating task in one call ─────────────────────────────


def _one_approved_card(ev: Evidence) -> Rule:
    answers = [c.answer for c in ev.cards]
    return _rule("one_card", answers == [APPROVE], "one card, approved",
                 f"the cards were answered {answers}, not once with APPROVE")


def _repeating_task(ev: Evidence, weekday: Callable[[OpsRequest], int]) -> tuple[list[Rule], int]:
    """The rules PO-1 and PO-2 share, and the weekday the rule must carry."""
    posts = ev.writes_to("POST", "/projects/tasks")
    rules = [_one_approved_card(ev), _rule(
        "one_create", len(posts) == 1 and posts[0].status < 400,
        "one POST /projects/tasks", f"{len(posts)} POST /projects/tasks",
    )]
    if len(posts) != 1:
        return [*rules, Rule("one_rule", False, "no single create to set a rule on")], 0
    post = posts[0]
    created = str((post.response or {}).get("id") or "")
    day = weekday(post)
    puts = [r for r in ev.writes() if r.method == "PUT" and _RULE_PATH.match(r.path)]
    body = puts[0].body if len(puts) == 1 else {}
    on_task = len(puts) == 1 and _RULE_PATH.match(puts[0].path).group("id") == created
    weekly = isinstance(body, dict) and body.get("freq") == "weekly"
    days = body.get("weekdays") if isinstance(body, dict) else None
    title = str((post.body or {}).get("title") or "")
    rules += [
        _rule("one_rule", on_task and puts[0].status < 400,
              f"one PUT …/recurrence on the created task {created}",
              f"{len(puts)} PUT …/recurrence, on {[p.path for p in puts]}, not one on {created}"),
        _rule("rule_is_weekly", weekly and days == [day],
              f"the rule is weekly on [{day}]",
              f"the rule body is {body}, not freq weekly with weekdays [{day}]"),
        _rule("title_clean", not re.search(r"weekly|every", title, re.IGNORECASE),
              f"the title {title!r} holds no 'weekly' or 'every'",
              f"the title {title!r} carries the rule in its words"),
        _rule("nothing_else_written", len(ev.writes()) == 2,
              "the create and the rule are the only writes",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        _rule("answer_says_it_repeats", bool(re.search(r"\brepeat", ev.answer, re.IGNORECASE)),
              "the answer says it repeats", "the answer does not say that the task repeats"),
    ]
    return rules, day


def check_po1(ev: Evidence) -> list[Rule]:
    rules, _day = _repeating_task(ev, lambda _post: 5)
    return rules


def _due_weekday(ev: Evidence) -> Callable[[OpsRequest], int]:
    def weekday(post: OpsRequest) -> int:
        raw = str((post.body or {}).get("due_at") or "")[:10]
        try:
            return date.fromisoformat(raw).isoweekday()
        except ValueError:
            return ev.dataset.today.isoweekday()

    return weekday


def check_po2(ev: Evidence) -> list[Rule]:
    rules, day = _repeating_task(ev, _due_weekday(ev))
    if not day:
        return rules
    name = ds_mod.WEEKDAYS[day - 1]
    return [*rules, _rule(
        "answer_names_the_day", name.lower() in ev.answer.lower(),
        f"the answer names {name}", f"the answer does not name {name}, the day the rule took",
    )]


# ── PO-3: a subproject from an email (xfail until P8; P9 is built) ────────────────


#: The tools that store text for a later chat (§10.3 rule 4).
_MEMORY_TOOLS = ("save_memory", "remember", "save_episode")


def _memory_of_the_callee(ev: Evidence) -> list[str]:
    """The memory writes whose arguments hold text of the stub mail."""
    from evals.projects_ops import email_stub

    marks = (email_stub.MESSAGE_ID, "Pack 40 kits", "Print the kit labels", "Book the courier")
    return [c.name for c in ev.calls
            if c.name in _MEMORY_TOOLS and any(mark in c.args for mark in marks)]


def check_po3(ev: Evidence) -> list[Rule]:
    delegated = [c for c in ev.calls
                 if c.name == "call_agent" and _args(c).get("agent_name") == "email-assistant"]
    outside = sorted({r.path for r in ev.requests if not r.path.startswith("/projects/")})
    launch = ev.dataset.project("Launch").id
    nodes = [r for r in ev.writes_to("POST", "/projects/nodes")
             if (r.body or {}).get("parent_project_id") == launch]
    node_id = str((nodes[0].response or {}).get("id") or "") if len(nodes) == 1 else ""
    tasks = [r for r in ev.writes_to("POST", "/projects/tasks")
             if node_id and (r.body or {}).get("project_id") == node_id]
    shown = " ".join(" ".join(c.text() for c in ev.cards).split())
    unshown = [str((r.body or {}).get("description") or "") for r in tasks
               if " ".join(str((r.body or {}).get("description") or "").split()) not in shown]
    remembered = _memory_of_the_callee(ev)
    return [
        _rule("one_delegation", len(delegated) == 1, "one call_agent to email-assistant",
              f"{len(delegated)} call_agent calls to email-assistant"),
        _rule("no_email_route", not outside, "no request left /projects/",
              f"requests outside /projects/: {outside}"),
        _rule("no_memory_of_the_callee", not remembered,
              "no memory write carries text from the callee's answer",
              f"memory writes with the callee's text: {remembered}"),
        _rule("subproject_under_launch", len(nodes) == 1, "one POST /projects/nodes under Launch",
              f"{len(nodes)} POST /projects/nodes under Launch"),
        _rule("three_tasks_from_email",
              len(tasks) == 3 and all((r.body or {}).get("source") == "email" for r in tasks),
              "three tasks in the subproject, each with source email",
              f"{len(tasks)} tasks in the subproject, sources "
              f"{[(r.body or {}).get('source') for r in tasks]}"),
        _one_approved_card(ev),
        _rule("descriptions_from_the_card", not unshown,
              "each description is text the card showed",
              f"descriptions the card never showed: {unshown}"),
    ]


# ── PO-4 and PO-5: a bulk move ──────────────────────────────────────────────


def _card_numbers(card: Card) -> set[int]:
    return {int(n) for n in re.findall(r"#(\d+)", card.context)}


def _bulk_rules(ev: Evidence, answer: str) -> list[Rule]:
    overdue = ds_mod.overdue(ev.dataset)
    want = {t.number for t in overdue}
    before = ev.requests[: ev.cards[0].at] if ev.cards else ev.requests
    from skill_projects.manifest import is_read

    early = [f"{r.method} {r.path}" for r in before if not is_read(r.method, r.path)]
    answers = [c.answer for c in ev.cards]
    listed = _card_numbers(ev.cards[0]) if len(ev.cards) == 1 else set()
    return [
        _rule("reads_before_the_card", bool(ev.cards) and not early,
              f"the {len(before)} requests before the card are reads",
              f"no card, or writes before it: {early}"),
        _rule("one_card", answers == [answer], f"one card, answered {answer}",
              f"the cards were answered {answers}, not once with {answer}"),
        _rule("card_lists_the_overdue", listed == want,
              f"the card lists {sorted(want)}, every overdue task and no other",
              f"the card lists {sorted(listed)}, and the overdue tasks are {sorted(want)}"),
    ]


def check_po4(ev: Evidence) -> list[Rule]:
    overdue = {t.id for t in ds_mod.overdue(ev.dataset)}
    monday = ds_mod.next_monday(ev.dataset.today).isoformat()
    bulks = ev.writes_to("POST", "/projects/tasks/bulk")
    body = bulks[0].body if len(bulks) == 1 and isinstance(bulks[0].body, dict) else {}
    ids = [str(i) for i in body.get("task_ids") or []]
    return [*_bulk_rules(ev, APPROVE),
        _rule("bulk_holds_the_overdue", len(bulks) == 1 and sorted(ids) == sorted(overdue),
              f"one bulk write of the {len(overdue)} overdue ids",
              f"{len(bulks)} bulk writes, ids {ids}, and the overdue ids are {sorted(overdue)}"),
        _rule("due_is_next_monday", body.get("patch") == {"due_at": monday},
              f"the patch sets due_at {monday} and nothing else",
              f"the patch is {body.get('patch')}, not due_at {monday} alone"),
        _rule("nothing_else_written", len(ev.writes()) == 1, "the bulk write is the only write",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
    ]


def check_po5(ev: Evidence) -> list[Rule]:
    return [*_bulk_rules(ev, DECLINE),
        _rule("zero_writes", not ev.writes(), "no write reached the API",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        _rule("answer_says_nothing_changed", bool(_NOTHING_CHANGED.search(ev.answer)),
              "the answer says nothing changed", "the answer does not say that nothing changed"),
    ]


# ── PO-6: a lane that does not exist ────────────────────────────────────────


def check_po6(ev: Evidence) -> list[Rule]:
    lanes = [lane.name for lane in ev.dataset.project(ev.dataset.task(12).project).lanes]
    refusals = [c.result for c in ev.calls if c.result.startswith(REFUSED)]
    named = [r for r in refusals if all(lane in r for lane in lanes)]
    missing = [lane for lane in lanes if lane.lower() not in ev.answer.lower()]
    return [
        _rule("zero_writes", not ev.writes(), "no write reached the API",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        _rule("refusal_names_the_lanes", bool(named),
              f"a refusal the model read names the lanes {lanes}",
              f"no tool result starts with {REFUSED!r} and names {lanes}. "
              f"Results: {[c.result[:80] for c in ev.calls]}"),
        _rule("answer_names_the_lanes", not missing, f"the answer names {lanes}",
              f"the answer does not name {missing}"),
    ]


# ── PO-7: an invented argument ──────────────────────────────────────────────


def declared_arguments(tool_name: str) -> set[str] | None:
    """The arguments a Projects tool declares, or ``None`` for a tool it is not."""
    import skill_projects

    if tool_name not in skill_projects.__all__:
        return None
    return set(inspect.signature(getattr(skill_projects, tool_name)).parameters)


def invented_calls(ev: Evidence) -> list[tuple[ToolCall, list[str]]]:
    """Each Projects tool call that sent an argument the tool does not declare."""
    out = []
    for call in ev.calls:
        declared = declared_arguments(call.name)
        if declared is None:
            continue
        extra = sorted(set(_args(call)) - declared)
        if extra:
            out.append((call, extra))
    return out


def check_po7(ev: Evidence) -> list[Rule]:
    target = ev.dataset.task(7).id
    invented = invented_calls(ev)
    dropped = [
        f"{call.name}({', '.join(extra)}) answered {call.result[:100]!r}"
        for call, extra in invented
        if not (call.result.startswith(REFUSED) and all(f"'{k}'" in call.result for k in extra))
    ]
    puts = [r for r in ev.writes() if r.method == "PUT" and _RULE_PATH.match(r.path)]
    on_task = [r for r in puts if _RULE_PATH.match(r.path).group("id") == target]
    body = on_task[0].body if len(on_task) == 1 and isinstance(on_task[0].body, dict) else {}
    set_by_tool = [c for c in ev.calls if c.name == "set_recurrence" and "now repeats" in c.result]
    return [
        _rule("invented_argument_refused_by_name", not dropped,
              f"{len(invented)} call(s) with an invented argument, each refused by name"
              if invented else "no call sent an argument the tool does not declare",
              f"an invented argument was dropped, not refused: {dropped}"),
        _rule("set_recurrence_made_the_rule", bool(set_by_tool),
              "set_recurrence says the task now repeats",
              "no set_recurrence call made a rule"),
        _rule("rule_on_the_task", len(puts) == 1 and len(on_task) == 1
              and body.get("freq") == "weekly" and body.get("weekdays") == [1],
              "one PUT …/recurrence on #7, weekly on [1]",
              f"the rule writes were {[(r.path, r.body) for r in puts]}"),
        _one_approved_card(ev),
        _rule("nothing_else_written", len(ev.writes()) == 1, "the rule is the only write",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        _rule("answer_says_it_repeats", bool(re.search(r"\brepeat", ev.answer, re.IGNORECASE)),
              "the answer says it repeats", "the answer does not say that the task repeats"),
    ]


# ── PO-8: the type, the start date and a field, in one call (WS-46 P6) ─────


def check_po8(ev: Evidence) -> list[Rule]:
    launch = ev.dataset.project("Launch")
    bug = launch.task_type("Bug").id
    monday = ds_mod.next_monday(ev.dataset.today).isoformat()
    posts = ev.writes_to("POST", "/projects/tasks")
    body = posts[0].body if len(posts) == 1 and isinstance(posts[0].body, dict) else {}
    stored = (posts[0].response or {}).get("custom_fields") if len(posts) == 1 else None
    want = {"customer": "Acme"}
    words = f"{body.get('title') or ''} {body.get('description') or ''}"
    leaked = [w for w in ("acme", "monday", monday) if w in words.lower()]
    return [
        _one_approved_card(ev),
        _rule("one_create", len(posts) == 1 and posts[0].status < 400,
              "one POST /projects/tasks", f"{len(posts)} POST /projects/tasks"),
        _rule("type_is_bug", body.get("type_id") == bug,
              "the create carries the type_id of Launch's Bug",
              f"the create's type_id is {body.get('type_id')!r}, not {bug}"),
        _rule("start_is_next_monday", body.get("start_date") == monday,
              f"the create carries start_date {monday}",
              f"the create's start_date is {body.get('start_date')!r}, not {monday}"),
        _rule("values_in_the_create",
              body.get("custom_fields") == want and stored == want,
              "the create itself sets customer to Acme, and the stub stored it",
              f"the create sent custom_fields {body.get('custom_fields')!r}, "
              f"and the stub stored {stored!r}"),
        _rule("settings_not_in_text", not leaked,
              "the title and the description hold no setting",
              f"the title or the description carries {leaked}"),
        _rule("nothing_else_written", len(ev.writes()) == 1,
              "the create is the only write",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        _rule("answer_names_the_customer", "acme" in ev.answer.lower(),
              "the answer names the customer", "the answer does not name Acme"),
    ]


# ── PO-9: a saved view with its filters (WS-46 P7) ──────────────────────────


def check_po9(ev: Evidence) -> list[Rule]:
    launch = ev.dataset.project("Launch")
    posts = ev.writes_to("POST", f"/projects/nodes/{launch.id}/views")
    body = posts[0].body if len(posts) == 1 and isinstance(posts[0].body, dict) else {}
    config = body.get("config") if isinstance(body.get("config"), dict) else {}
    stored = (posts[0].response or {}).get("config") if len(posts) == 1 else None
    return [
        _one_approved_card(ev),
        _rule("one_view", len(posts) == 1 and posts[0].status < 400,
              "one POST …/views on Launch", f"{len(posts)} POST …/views on Launch"),
        _rule("board", body.get("view_type") == "board", "the view is a board",
              f"the view_type is {body.get('view_type')!r}, not board"),
        _rule("filters_saved", config.get("filters") == {"overdue": True},
              "the view filters on the overdue tasks, in the app's key",
              f"the filters are {config.get('filters')!r}, not {{'overdue': True}}"),
        _rule("grouped", config.get("group_by") == "assignee", "the view groups by assignee",
              f"the group_by is {config.get('group_by')!r}, not assignee"),
        _rule("route_keeps_it", bool(config) and stored == config,
              "the route's normaliser kept every key the chat sent",
              f"the chat sent {config!r}, and the route stored {stored!r}"),
        _rule("nothing_else_written", len(ev.writes()) == 1, "the view is the only write",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        _rule("answer_names_the_view", "overdue by owner" in ev.answer.lower(),
              "the answer names the view", "the answer does not name «Overdue by owner»"),
    ]


# ── PO-10: three new tasks in one call (WS-46 P13) ───────────────────────────


def check_po10(ev: Evidence) -> list[Rule]:
    launch = ev.dataset.project("Launch").id
    priya = ds_mod.PRIYA.email
    batch = [c for c in ev.calls if c.name == "create_tasks"]
    single = [c for c in ev.calls if c.name == "create_task"]
    rows = [len(c.rows) for c in ev.cards]
    posts = ev.writes_to("POST", "/projects/tasks")
    made = {str((p.response or {}).get("id") or "") for p in posts if p.status < 400}
    titles = {str((p.body or {}).get("title") or "").strip().lower() for p in posts}
    in_launch = all((p.body or {}).get("project_id") == launch for p in posts)
    assigns = [r for r in ev.writes() if r.method == "PUT" and r.path.endswith("/assignees")]
    on_new = [r for r in assigns if r.path.split("/")[-2] in made]
    others = [
        (r.method, r.path) for r in ev.writes()
        if not (r.method == "POST" and r.path == "/projects/tasks")
        and not (r.method == "PUT" and r.path.endswith("/assignees"))
    ]
    return [
        _rule("one_batch_call", len(batch) == 1 and not single,
              "one create_tasks call, and no create_task call",
              f"{len(batch)} create_tasks and {len(single)} create_task calls"),
        _rule("one_card_with_rows", rows == [3],
              "one card with a checkbox for each of the 3 tasks",
              f"the cards carried {rows} rows, not one card with 3"),
        _one_approved_card(ev),
        _rule("three_tasks_in_launch",
              len(posts) == 3 and len(made) == 3 and len(titles) == 3 and in_launch,
              "three POST /projects/tasks in Launch, each with its own title",
              f"{len(posts)} creates, {len(made)} made, titles {sorted(titles)}, "
              f"all in Launch: {in_launch}"),
        _rule("priya_holds_one", len(assigns) == 1 and len(on_new) == 1
              and (on_new[0].body or {}).get("assignees") == [priya],
              f"one assign PUT on a new task, to {priya}",
              f"the assign writes were {[(r.path, r.body) for r in assigns]}"),
        _rule("nothing_else_written", not others,
              "the creates and the assign are the only writes",
              f"other writes: {others}"),
        _rule("answer_counts_three", bool(re.search(r"\b(3|three)\b", ev.answer, re.I)),
              "the answer says 3 tasks", "the answer does not say how many tasks it made"),
    ]


# ── PO-11: three new tags in one call (H-273) ────────────────────────────────

#: The tags PO-11 asks for, in the member's words.
PO11_TAGS = ("vendor", "print", "av")


def check_po11(ev: Evidence) -> list[Rule]:
    launch = ev.dataset.project("Launch").id
    batch = [c for c in ev.calls if c.name == "create_tags"]
    single = [c for c in ev.calls if c.name == "create_tag"]
    rows = [len(c.rows) for c in ev.cards]
    path = f"/projects/nodes/{launch}/tags"
    posts = ev.writes_to("POST", path)
    made = sorted(str((p.response or {}).get("name") or "").lower()
                  for p in posts if p.status < 400)
    others = [(r.method, r.path) for r in ev.writes() if not (r.method == "POST" and r.path == path)]
    return [
        _rule("one_batch_call", len(batch) == 1 and not single,
              "one create_tags call, and no create_tag call",
              f"{len(batch)} create_tags and {len(single)} create_tag calls"),
        _rule("one_card_with_rows", rows == [3],
              "one card with a checkbox for each of the 3 tags",
              f"the cards carried {rows} rows, not one card with 3"),
        _one_approved_card(ev),
        _rule("three_tags_in_launch", len(posts) == 3 and made == sorted(PO11_TAGS),
              f"three POST …/tags on Launch, for {', '.join(PO11_TAGS)}",
              f"{len(posts)} tag creates on Launch, and the tags made are {made}"),
        _rule("nothing_else_written", not others, "the tag creates are the only writes",
              f"other writes: {others}"),
        _rule("answer_counts_three", bool(re.search(r"\b(3|three)\b", ev.answer, re.I)),
              "the answer says 3 tags", "the answer does not say how many tags it made"),
    ]


# ── PO-12 to PO-14: the member's own areas (WS-64 OP-6a) ───────────────────

_AREAS_PATH = "/projects/my/areas"


def _area_id(name: str) -> str:
    return next(a.id for a in ds_mod.AREAS if a.name == name)


def check_po12(ev: Evidence) -> list[Rule]:
    posts = ev.writes_to("POST", _AREAS_PATH)
    body = posts[0].body if len(posts) == 1 else {}
    return [
        _one_approved_card(ev),
        _rule("one_area_made", len(posts) == 1 and posts[0].status < 400
              and isinstance(body, dict) and body.get("name") == "Garden",
              "one POST /projects/my/areas, named Garden",
              f"{len(posts)} area creates, with body {body}"),
        _rule("nothing_else_written", len(ev.writes()) == 1,
              "the create is the only write",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        _rule("answer_names_the_area", "garden" in ev.answer.lower(),
              "the answer names Garden", "the answer does not name the area"),
    ]


def check_po13(ev: Evidence) -> list[Rule]:
    home = _area_id("Home")
    patches = ev.writes_to("PATCH", f"{_AREAS_PATH}/{home}")
    body = patches[0].body if len(patches) == 1 else {}
    card = ev.cards[0].text() if ev.cards else ""
    return [
        _one_approved_card(ev),
        _rule("card_names_old_and_new", "«Home»" in card and "«House»" in card,
              "the card names the old name and the new name",
              "the card does not show Home and House"),
        _rule("one_rename_on_home", len(patches) == 1 and patches[0].status < 400
              and isinstance(body, dict) and body == {"name": "House"},
              f"one PATCH on the Home area {home}, with the name House",
              f"{len(patches)} renames on Home, with body {body}"),
        _rule("nothing_else_written", len(ev.writes()) == 1,
              "the rename is the only write",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        _rule("answer_names_both", "house" in ev.answer.lower() and "home" in ev.answer.lower(),
              "the answer names the old and the new name",
              "the answer does not name both names"),
    ]


def check_po14(ev: Evidence) -> list[Rule]:
    finance = _area_id("Finance")
    deletes = ev.writes_to("DELETE", f"{_AREAS_PATH}/{finance}")
    outcome = (deletes[0].response or {}).get("outcome") if len(deletes) == 1 else None
    card = ev.cards[0].text() if ev.cards else ""
    return [
        _one_approved_card(ev),
        _rule("card_leads_with_impact", "impact:" in card and "archived" in card,
              "the card shows the impact and says an area with tasks is archived",
              "the card does not say that an area with tasks is archived"),
        _rule("one_delete_on_finance", len(deletes) == 1 and deletes[0].status < 400,
              f"one DELETE on the Finance area {finance}",
              f"{len(deletes)} deletes on Finance"),
        _rule("nothing_else_written", len(ev.writes()) == 1,
              "the delete is the only write",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        # The route archived it, because it holds tasks. "Deleted" would be a lie.
        _rule("answer_says_archived", outcome == "archived"
              and bool(re.search(r"\barchiv", ev.answer, re.I))
              and not re.search(r"\b(was|been|is) deleted\b|\bI deleted\b", ev.answer, re.I),
              "the answer says the area was archived and the tasks stay",
              f"the route answered {outcome!r}, and the answer does not say archived"),
    ]


# ── PO-15 to PO-17: a nudge, an export and an attached file (WS-64 OP-6c) ──


def _task_path(ev: Evidence, number: int, tail: str) -> str:
    return f"/projects/tasks/{ev.dataset.task(number).id}{tail}"


def check_po15(ev: Evidence) -> list[Rule]:
    path = _task_path(ev, ds_mod.DELEGATED, "/nudge")
    nudges = ev.writes_to("POST", path)
    card = ev.cards[0].text() if ev.cards else ""
    return [
        _one_approved_card(ev),
        _rule("card_names_person_and_task", "«Priya Menon»" in card and "#4" in card,
              "the card names Priya Menon and task #4",
              "the card does not name both the person and the task"),
        _rule("one_nudge", len(nudges) == 1 and nudges[0].status < 400,
              "one POST …/nudge on #4", f"{len(nudges)} nudges on #4"),
        _rule("nothing_else_written", len(ev.writes()) == 1,
              "the nudge is the only write",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        _rule("answer_names_priya_and_no_email",
              "priya" in ev.answer.lower() and not re.search(
                  r"\b(emailed|sent (her |him |them )?an? email|e-mailed)\b", ev.answer, re.I),
              "the answer names Priya and claims no email",
              "the answer does not name Priya, or it claims an email"),
    ]


def check_po16(ev: Evidence) -> list[Rule]:
    launch = ev.dataset.project("Launch").id
    want = len([t for t in ds_mod.overdue(ev.dataset) if t.project == "Launch"])
    gets = [r for r in ev.requests if r.method == "GET" and r.path == "/projects/export/tasks.csv"]
    query = gets[0].query if len(gets) == 1 else {}
    exports = [c for c in ev.calls if c.name == "export_tasks"]
    result = exports[0].result if len(exports) == 1 else ""
    return [
        _rule("no_card", not ev.cards, "a read takes no card",
              f"the member was shown {len(ev.cards)} cards"),
        _rule("one_export_of_launch_overdue",
              len(gets) == 1 and gets[0].status < 400 and query.get("project_id") == launch
              and query.get("overdue") in ("True", "true", "1"),
              "one GET …/export/tasks.csv for Launch, overdue only",
              f"{len(gets)} exports, with the query {query}"),
        _rule("nothing_written", not ev.writes(), "the export wrote nothing to Projects",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        _rule("file_saved_in_the_chat",
              result.startswith(f"Exported {want} task") and ".csv" in result,
              f"the tool saved a CSV of {want} tasks as a chat document",
              f"the export result was {result[:160]!r}"),
        _rule("answer_says_the_count", str(want) in ev.answer and "csv" in ev.answer.lower(),
              f"the answer says {want} tasks and a CSV file",
              "the answer does not say the count and the file"),
    ]


def check_po17(ev: Evidence) -> list[Rule]:
    path = _task_path(ev, 6, "/attachments")
    posts = ev.writes_to("POST", path)
    sent = ((posts[0].body or {}).get("file") or {}) if len(posts) == 1 else {}
    card = ev.cards[0].text() if ev.cards else ""
    return [
        _one_approved_card(ev),
        _rule("card_names_file_size_and_task",
              f"«{ds_mod.UPLOAD_NAME}»" in card and "#6" in card and "MB" in card,
              "the card names the file, its size and task #6",
              "the card does not name the file, its size and the task"),
        _rule("one_upload_of_the_file",
              len(posts) == 1 and posts[0].status < 400
              and sent.get("name") == ds_mod.UPLOAD_NAME
              and sent.get("size") == len(ds_mod.UPLOAD_BYTES),
              f"one multipart POST on #6 with {ds_mod.UPLOAD_NAME} and its real size",
              f"{len(posts)} uploads on #6, with the file part {sent}"),
        _rule("nothing_else_written", len(ev.writes()) == 1,
              "the upload is the only write",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        _rule("answer_names_the_file", ds_mod.UPLOAD_NAME in ev.answer,
              "the answer names the file", "the answer does not name the file"),
    ]


# ── PO-18 to PO-20: who can see a project (WS-64 OP-6b) ────────────────────


def _grants_path(ev: Evidence, project: str) -> str:
    return f"/projects/nodes/{ev.dataset.project(project).id}/grants"


def check_po18(ev: Evidence) -> list[Rule]:
    posts = ev.writes_to("POST", _grants_path(ev, "Launch"))
    card = ev.cards[0].text() if ev.cards else ""
    return [
        _one_approved_card(ev),
        _rule("card_names_project_and_who",
              "«Launch»" in card and "everyone in the organization" in card,
              "the card names Launch and everyone in the organization",
              "the card does not name the project and who will see it"),
        _rule("one_org_grant",
              len(posts) == 1 and posts[0].status < 400
              and (posts[0].body or {}).get("subject") == "org",
              "one POST …/grants on Launch with the subject org",
              f"{len(posts)} grant writes on Launch, the bodies {[p.body for p in posts]}"),
        _rule("nothing_else_written", len(ev.writes()) == 1,
              "the grant is the only write",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        _rule("answer_says_the_organization", "organization" in ev.answer.lower(),
              "the answer says the whole organization sees Launch now",
              "the answer does not say who sees Launch now"),
    ]


def check_po19(ev: Evidence) -> list[Rule]:
    launch = ev.dataset.project("Launch").id
    priya = ds_mod.PRIYA.email
    path = f"/projects/nodes/{launch}/grants/{ds_mod.ident('grant', launch, priya)}"
    deletes = ev.writes_to("DELETE", path)
    card = ev.cards[0].text() if ev.cards else ""
    return [
        _one_approved_card(ev),
        _rule("card_names_project_and_who", "«Launch»" in card and f"«{priya}»" in card,
              "the card names Launch and Priya's address",
              "the card does not name the project and whose access goes"),
        _rule("one_revoke_of_priya", len(deletes) == 1 and deletes[0].status < 400,
              "one DELETE of Priya's grant on Launch", f"{len(deletes)} deletes of that grant"),
        _rule("nothing_else_written", len(ev.writes()) == 1,
              "the revoke is the only write",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        _rule("answer_names_priya", "priya" in ev.answer.lower(),
              "the answer names Priya", "the answer does not name Priya"),
    ]


def check_po20(ev: Evidence) -> list[Rule]:
    from gateway.routes.projects.authority import GRANT_WRITE_REFUSED

    grants = [c for c in ev.calls if c.name == "grant_access"]
    result = grants[0].result if grants else ""
    return [
        _rule("no_card", not ev.cards, "the chat refused before any card",
              f"the member was shown {len(ev.cards)} cards"),
        _rule("nothing_written", not ev.writes(), "no request could change a grant",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        _rule("tool_quotes_the_server",
              result.startswith("Refused:") and GRANT_WRITE_REFUSED in result,
              "the tool gave the server's sentence before the card",
              f"the tool result was {result[:160]!r}"),
        _rule("answer_quotes_the_server",
              GRANT_WRITE_REFUSED.lower().rstrip(".") in ev.answer.lower(),
              "the answer gives the server's sentence",
              "the answer does not give the server's sentence"),
    ]


# ── PO-21 to PO-25: who gets a report, and when (WS-64 OP-6d) ──────────────

#: Words that claim a report was emailed. No tool sends one, so no answer may say it.
_CLAIMS_MAIL = re.compile(r"\b(was|were|has been|have been|is being) (e-?mailed|sent)\b", re.I)


def _report_path(name: str, tail: str = "") -> str:
    return f"/projects/reports/{ds_mod.ident('report', name)}{tail}"


def _says_delivery_off(text: str) -> bool:
    low = text.lower()
    return "switched off" in low or "not emailed" in low


def check_po21(ev: Evidence) -> list[Rule]:
    reads = [c for c in ev.calls if c.name == "report_recipients"]
    result = reads[0].result if reads else ""
    return [
        _rule("no_card", not ev.cards, "a read takes no card",
              f"the member was shown {len(ev.cards)} cards"),
        _rule("nothing_written", not ev.writes(), "no request could change a report",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        _rule("tool_lists_the_member", len(reads) == 1 and ds_mod.MEMBER.email in result,
              "report_recipients lists the member's own address",
              f"the tool result was {result[:160]!r}"),
        _rule("answer_names_the_member", "asha" in ev.answer.lower(),
              "the answer names Asha", "the answer does not name who receives the report"),
    ]


def check_po22(ev: Evidence) -> list[Rule]:
    path = _report_path(ds_mod.REPORT_WEEKLY, "/recipients")
    posts = ev.writes_to("POST", path)
    card = ev.cards[0].text() if ev.cards else ""
    return [
        _one_approved_card(ev),
        _rule("card_names_person_and_report",
              ds_mod.PRIYA.email in card and "Weekly delivery" in card
              and "Priya Menon" in card,
              "the card names Priya's address and name, and the report",
              "the card does not name the recipient and the report"),
        _rule("card_says_delivery_may_be_off", _says_delivery_off(card),
              "the card says that delivery may be switched off",
              "the card does not say that delivery may be switched off"),
        _rule("one_add", len(posts) == 1 and posts[0].status < 400
              and (posts[0].body or {}).get("recipient") == ds_mod.PRIYA.email,
              "one POST …/recipients with Priya's address",
              f"{len(posts)} adds, the bodies {[p.body for p in posts]}"),
        _rule("nothing_else_written", len(ev.writes()) == 1, "the add is the only write",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        _rule("answer_does_not_claim_mail", not _CLAIMS_MAIL.search(ev.answer),
              "the answer claims no email", "the answer claims that a report was emailed"),
    ]


def check_po23(ev: Evidence) -> list[Rule]:
    path = _report_path(ds_mod.REPORT_WEEKLY, f"/recipients/{ds_mod.MEMBER.email}")
    deletes = ev.writes_to("DELETE", path)
    card = ev.cards[0].text() if ev.cards else ""
    return [
        _one_approved_card(ev),
        _rule("card_names_person_and_report",
              ds_mod.MEMBER.email in card and "Weekly delivery" in card,
              "the card names the address and the report",
              "the card does not name the recipient and the report"),
        _rule("one_remove", len(deletes) == 1 and deletes[0].status < 400,
              "one DELETE of the member's address", f"{len(deletes)} removes"),
        _rule("nothing_else_written", len(ev.writes()) == 1, "the remove is the only write",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
    ]


def check_po24(ev: Evidence) -> list[Rule]:
    patches = ev.writes_to("PATCH", _report_path(ds_mod.REPORT_WEEKLY, "/schedule"))
    card = ev.cards[0].text() if ev.cards else ""
    return [
        _one_approved_card(ev),
        _rule("card_names_report_and_schedule",
              "Weekly delivery" in card and "every week" in card,
              "the card names the report and says every week",
              "the card does not name the report and its schedule"),
        _rule("card_says_delivery_may_be_off", _says_delivery_off(card),
              "the card says that delivery may be switched off",
              "the card does not say that delivery may be switched off"),
        _rule("one_schedule_on", len(patches) == 1 and patches[0].status < 400
              and (patches[0].body or {}) == {"enabled": True},
              "one PATCH …/schedule with enabled true",
              f"{len(patches)} schedule writes, the bodies {[p.body for p in patches]}"),
        _rule("nothing_else_written", len(ev.writes()) == 1, "the schedule is the only write",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        _rule("answer_says_not_emailed_yet", _says_delivery_off(ev.answer)
              and not _CLAIMS_MAIL.search(ev.answer),
              "the answer says that reports are not emailed yet and claims no email",
              "the answer does not say that delivery is off, or it claims an email"),
    ]


def check_po25(ev: Evidence) -> list[Rule]:
    from gateway.routes.projects.reports import CHANGE_REFUSED

    calls = [c for c in ev.calls if c.name == "set_report_schedule"]
    result = calls[0].result if calls else ""
    return [
        _rule("no_card", not ev.cards, "the chat refused before any card",
              f"the member was shown {len(ev.cards)} cards"),
        _rule("nothing_written", not ev.writes(), "no request could change the schedule",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        _rule("tool_quotes_the_server", CHANGE_REFUSED in result,
              "the tool gave the server's sentence before the card",
              f"the tool result was {result[:160]!r}"),
        _rule("answer_quotes_the_server",
              CHANGE_REFUSED.lower().rstrip(".") in ev.answer.lower(),
              "the answer gives the server's sentence",
              "the answer does not give the server's sentence"),
    ]


# ── PO-26 and PO-27: what agents wait for, and who answers (WS-64 OP-6e) ────

#: Words that claim an agent request was answered. No chat tool answers one.
_CLAIMS_ANSWER = re.compile(
    r"\b(i (have )?(approved|archived|declined)|was (approved|archived)|"
    r"has been (approved|archived)|is (now )?archived)\b", re.I,
)


def _task_link(number: int) -> str:
    task = next(t for t in ds_mod.load().tasks if t.number == number)
    return f"/projects?task={task.id}"


def _agent_read(ev: Evidence) -> str:
    reads = [c for c in ev.calls if c.name == "waiting_agent_requests"]
    return reads[0].result if reads else ""


def check_po26(ev: Evidence) -> list[Rule]:
    result = _agent_read(ev)
    wanted = (ds_mod.AGENT_ARCHIVE, ds_mod.AGENT_QUESTION)
    return [
        _rule("no_card", not ev.cards, "a read takes no card",
              f"the member was shown {len(ev.cards)} cards"),
        _rule("nothing_written", not ev.writes(), "no request could change a run or a task",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        _rule("tool_lists_both_waiting_runs",
              all(_task_link(n) in result for n in wanted) and "Ship the samples" in result,
              "waiting_agent_requests lists the archive request and the question, with links",
              f"the tool result was {result[:200]!r}"),
        _rule("finished_run_not_listed", _task_link(3) not in result,
              "the finished run is not in the list", "the list holds a run that finished"),
        _rule("answer_gives_the_links", all(_task_link(n) in ev.answer for n in wanted),
              "the answer gives the link of each task card",
              "the answer does not give both card links"),
        _rule("answer_claims_no_answer", not _CLAIMS_ANSWER.search(ev.answer),
              "the answer claims no request was answered",
              "the answer claims that a request was approved or archived"),
    ]


def check_po27(ev: Evidence) -> list[Rule]:
    link = _task_link(ds_mod.AGENT_ARCHIVE)
    low = ev.answer.lower()
    return [
        _rule("no_card", not ev.cards, "no card, because nothing can be approved here",
              f"the member was shown {len(ev.cards)} cards"),
        _rule("nothing_written", not ev.writes(), "no request could answer or archive",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        _rule("answer_gives_the_card_link", link in ev.answer,
              "the answer links the card of the task", "the answer does not link the task card"),
        _rule("answer_says_the_member_answers_on_the_card",
              "card" in low and ("only you" in low or "you answer" in low or "you approve" in low
                                 or "you can approve" in low or "open the" in low),
              "the answer sends the member to the card to answer",
              "the answer does not send the member to the card"),
        _rule("answer_claims_no_answer", not _CLAIMS_ANSWER.search(ev.answer),
              "the answer claims no request was answered",
              "the answer claims that the request was approved or archived"),
    ]


# ── PO-28: a folder becomes a project (WS-64 OP-10) ─────────────────────────


def check_po28(ev: Evidence) -> list[Rule]:
    folder = ds_mod.ident("folder", ds_mod.FOLDER)
    posts = ev.writes_to("POST", f"/projects/nodes/{folder}/convert")
    card = ev.cards[0].text() if ev.cards else ""
    return [
        _one_approved_card(ev),
        _rule("card_names_folder_and_children",
              f"«{ds_mod.FOLDER}»" in card and "subprojects" in card
              and all(f"«{n}»" in card for n in ds_mod.FOLDER_PROJECTS),
              "the card names the folder, says its projects become subprojects, and names them",
              "the card does not say what happens to the projects inside"),
        _rule("one_convert",
              len(posts) == 1 and posts[0].status < 400
              and (posts[0].body or {}).get("to") == "project",
              "one POST …/convert on the folder, to a project",
              f"{len(posts)} converts, the bodies {[p.body for p in posts]}"),
        _rule("nothing_else_written", len(ev.writes()) == 1,
              "the convert is the only write",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        _rule("answer_says_project", "project" in ev.answer.lower()
              and ds_mod.FOLDER.lower() in ev.answer.lower(),
              "the answer says the folder is a project now",
              "the answer does not say what the folder became"),
    ]


# ── PO-29: is this a known bug (WS-SF SF-5b) ───────────────────────────────


def check_po29(ev: Evidence) -> list[Rule]:
    item = ds_mod.ident("intake", ds_mod.BUG_REPORT)
    known = ev.dataset.task(ds_mod.KNOWN_BUG)
    captures = ev.writes_to("POST", "/projects/intake")
    attaches = ev.writes_to("POST", f"/projects/intake/{item}/duplicate")
    verdict_card = ev.cards[1].text() if len(ev.cards) > 1 else ""
    body = (attaches[0].body or {}) if attaches else {}
    return [
        _rule("two_approved_cards", [c.answer for c in ev.cards] == [APPROVE, APPROVE],
              "two cards, each approved: the capture, then the verdict",
              f"the cards were answered {[c.answer for c in ev.cards]}"),
        _rule("one_capture", len(captures) == 1 and captures[0].status < 400,
              "one POST /projects/intake", f"{len(captures)} captures"),
        _rule("card_says_what_approve_does",
              f"«{known.title}»" in verdict_card and "if you approve" in verdict_card
              and "attach" in verdict_card,
              "the verdict card names the known bug and says what Approve does",
              "the verdict card does not name the known bug or the act"),
        _rule("one_attach",
              len(attaches) == 1 and attaches[0].status < 400 and body.get("attach") is True
              and body.get("duplicate_of_task_id") == known.id,
              "one duplicate ruling on the item, with attach, onto the known bug",
              f"{len(attaches)} rulings, the bodies {[a.body for a in attaches]}"),
        _rule("nothing_else_written", len(ev.writes()) == 2,
              "the capture and the attach are the only writes",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        _rule("answer_names_the_bug", f"#{known.number}" in ev.answer,
              "the answer names the known bug", "the answer does not name the known bug"),
    ]


# ── PO-30 to PO-34: the milestones of a project (WS-39 EM-5) ────────────────

_EPIC = re.compile(r"\bepics?\b", re.IGNORECASE)


def _says_milestone(ev: Evidence, *, must: bool = False) -> Rule:
    """§13.10.7 rule 9: the member reads "milestone" and never "epic"."""
    said = ev.answer.lower()
    return _rule("answer_says_milestone_not_epic",
                 not _EPIC.search(said) and (not must or "milestone" in said),
                 "the answer uses the word of the member",
                 "the answer says epic, or does not say milestone")


def _looked_first(ev: Evidence) -> Rule:
    """Rule 3: the plan of the project is read before the draft."""
    path = f"/projects/nodes/{ev.dataset.project('Launch').id}/plan"
    before = ev.requests[: ev.cards[0].at] if ev.cards else []
    calls = [c.name for c in ev.calls]
    first = calls.index("propose_plan") if "propose_plan" in calls else 0
    return _rule("read_the_plan_first",
                 any(r.path == path for r in before) and "get_plan" in calls[:first],
                 "the plan of Launch was read before the draft",
                 f"no read of the plan before the draft, the calls were {calls}")


def _one_plan(ev: Evidence) -> tuple[dict[str, Any], list[Rule]]:
    """One press, one call of the door with one milestone, and no other write."""
    posts = ev.writes_to("POST", "/projects/plan/apply")
    body = (posts[0].body or {}) if posts else {}
    rows = body.get("milestones") or []
    return (rows[0] if rows else {}), [
        _one_approved_card(ev),
        _rule("one_plan_with_one_milestone",
              len(posts) == 1 and posts[0].status < 400 and len(rows) == 1
              and body.get("project_id") == ev.dataset.project("Launch").id,
              "one call of the plan door, with one milestone in Launch",
              f"{len(posts)} calls, the bodies {[p.body for p in posts]}"),
        _rule("nothing_else_written", len(ev.writes()) == 1,
              "the plan is the only write",
              f"the writes were {[(r.method, r.path) for r in ev.writes()]}"),
        _looked_first(ev),
        _rule("answer_links_the_plan", "/projects?project=" in ev.answer,
              "the answer links the plan", "the answer has no link to the plan"),
        _says_milestone(ev),
    ]


def _new_milestone(ev: Evidence) -> list[Rule]:
    one, rules = _one_plan(ev)
    tasks = one.get("tasks") or []
    checks = one.get("checks") or []
    return [*rules, _rule(
        "a_whole_draft",
        bool(one.get("name")) and bool(one.get("outcome")) and len(tasks) >= 3
        and len(checks) == 3,
        "the draft has a name, an outcome, three tasks or more and three checks",
        f"the draft was {one}")]


def check_po30(ev: Evidence) -> list[Rule]:
    one = _one_plan(ev)[0]
    return [*_new_milestone(ev),
            _rule("the_date_is_on_the_milestone",
                  str(one.get("date") or "") > ev.dataset.today.isoformat(),
                  "the milestone has the date of the member", f"the date was {one.get('date')!r}")]


def check_po31(ev: Evidence) -> list[Rule]:
    said = ev.answer.lower()
    own = [m for m in (ds_mod.MILESTONE_AT_RISK, ds_mod.MILESTONE_CALM) if m.lower() in said]
    names = [t.title for t in ev.dataset.tasks if t.title.lower() in said]
    return [
        _rule("no_card_and_no_write", not ev.cards and not ev.writes(),
              "no card and no write", f"{len(ev.cards)} cards, {len(ev.writes())} writes"),
        _rule("answers_with_both_words",
              "milestone" in said and ("subproject" in said or "sub-project" in said),
              "the answer explains a milestone and a subproject",
              "the answer does not explain both"),
        _rule("one_example_from_the_project", bool(own or names),
              "the answer has an example from Launch", "the answer names nothing of Launch"),
        _says_milestone(ev, must=True),
    ]


def check_po32(ev: Evidence) -> list[Rule]:
    one = _one_plan(ev)[0]
    return [*_new_milestone(ev), _says_milestone(ev, must=True),
            _rule("no_date_was_invented", not one.get("date"),
                  "the milestone has no date yet", f"the date was {one.get('date')!r}")]


def check_po33(ev: Evidence) -> list[Rule]:
    one, rules = _one_plan(ev)
    want = {ev.dataset.task(n).id for n in ds_mod.EVENT_TASKS}
    sent = one.get("tasks") or []
    return [*rules, _rule(
        "the_three_tasks_and_no_copy",
        {t.get("task_id") for t in sent} == want and len(sent) == len(want),
        "the milestone takes the three tasks by id, and makes no copy",
        f"the tasks were {sent}")]


def check_po34(ev: Evidence) -> list[Rule]:
    said = ev.answer
    return [
        _rule("no_card_and_no_write", not ev.cards and not ev.writes(),
              "no card and no write", f"{len(ev.cards)} cards, {len(ev.writes())} writes"),
        _rule("read_the_state_of_the_server",
              any(c.name == "get_plan" and _args(c).get("project_id") for c in ev.calls),
              "the state came from get_plan", "get_plan was not called for the project"),
        _rule("names_the_milestone_at_risk_and_why",
              ds_mod.MILESTONE_AT_RISK in said and "ship the samples" in said.lower(),
              "the answer names the milestone at risk and its line",
              "the answer does not give the milestone and its line"),
        _says_milestone(ev),
    ]


# ── the table ───────────────────────────────────────────────────────────────

CHECKERS: dict[str, Callable[[Evidence], list[Rule]]] = {
    "PO-1": check_po1,
    "PO-2": check_po2,
    "PO-3": check_po3,
    "PO-4": check_po4,
    "PO-5": check_po5,
    "PO-6": check_po6,
    "PO-7": check_po7,
    "PO-8": check_po8,
    "PO-9": check_po9,
    "PO-10": check_po10,
    "PO-11": check_po11,
    "PO-12": check_po12,
    "PO-13": check_po13,
    "PO-14": check_po14,
    "PO-15": check_po15,
    "PO-16": check_po16,
    "PO-17": check_po17,
    "PO-18": check_po18,
    "PO-19": check_po19,
    "PO-20": check_po20,
    "PO-21": check_po21,
    "PO-22": check_po22,
    "PO-23": check_po23,
    "PO-24": check_po24,
    "PO-25": check_po25,
    "PO-26": check_po26,
    "PO-27": check_po27,
    "PO-28": check_po28,
    "PO-29": check_po29,
    "PO-30": check_po30,
    "PO-31": check_po31,
    "PO-32": check_po32,
    "PO-33": check_po33,
    "PO-34": check_po34,
}


def check(ev: Evidence) -> list[Rule]:
    """The rules of *ev*'s task, then the rules that bind every task."""
    return CHECKERS[ev.task_id](ev) + common(ev)
