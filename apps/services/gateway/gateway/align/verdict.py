"""The triage verdict of one intake item (WS-SF SF-3, task 4309).

Spec: ``project-docs/specs/software_factory.md`` §3.3. This module is the home
of the SF-3 verdict. The verdict is a suggestion, and it changes nothing
(D-PC-13, D237.3). The job ``align.triage`` (``align/triage.py``, SF-3b)
calls it and stores the answer. That job is dark behind ``TRIAGE_VERDICT_ORGS``.

**The flow** (:func:`triage_verdict`):

0. The probe (SF-3d, task 4583). With the feature not ``off``, and an item
   with a source and a reference, one short session runs the SF-2 finder
   with ``exact_only=True``. An exact hit returns at once. It reserves
   nothing, embeds nothing and calls no model. An item with no reference
   gets no probe.
0a. The hook *reserve*, after a probe miss and before the embed. False ends
   the run with None, with no embed and no model call. The caller knows
   the reason from its own hook.
0b. It makes the vector of the item text with ``similar.query_vector``,
   before the main session. See **The vector** below.
1. One session. It resolves the visibility of the ITEM's member
   (``core.resolve_visibility_for``), never of the payer. It runs the SF-2
   finder as that member. It keeps only the candidates that
   ``core.task_visibility_clause`` lets the member see, so the model never
   sees a task that the member cannot see.
2. An ``exact`` candidate (the same source reference) skips the model
   (:func:`decide_skip`).
3. Else the session reads the visible runnable projects and the visible open
   epics, with the ``Rung N`` tag of each. Then the session closes.
4. ONE call on the decide seam, the feature ``projects.triage_verdict``
   (``gateway.decide_features.ask``). No session is open during the call.
   The item, each candidate, each project name and each epic title go in the
   state inside one :class:`~acb_skills.untrusted.UntrustedFrame`.
5. :func:`read_decision` turns the typed answers into a plain mapping.
   :func:`parse_verdict` checks it against the visible ids and fails closed.
   :func:`settle` applies the rung-0 rule (:func:`rung_zero`, D211).

**The reason.** The decide tier answers typed choices and no free text. So the
server writes the one-line reason from closed words and the task number. No
tenant text goes into it.

**Two facts of the code.** A rung is only a task tag ``Rung N`` in the code.
No column holds it. ``get_plan`` suggests no project and no rung: it orders
the slices under one root. So the verdict reads the rung from the tag of the
epic that the model picks.

**SF-2.** The finder is ``gateway.routes.projects.similar.find_similar_tasks``.
:func:`default_finder` and :func:`default_query_vector` import it lazily. When
it is missing, the finder yields no candidate and logs once for each call, and
no vector is made. :meth:`Candidate.of` reads the row of ``similar``: the
``project`` and the ``status`` are mappings with a ``name``, and ``reporters``
is a count. It drops a row that it cannot read, and logs the key.

**The call to SF-2.** A TEXT search: ``text``, ``source``, ``source_ref``,
``limit`` and ``vector``. Never ``task_id``. A search by a task needs a stored
vector, and a fresh capture has none (``capture_intake`` sets no type, so SF-1
makes no vector for it). SF-2 also refuses a source beside a ``task_id``. A
text search leaves nothing out, so the read asks for one row more when the item
has a task, and :func:`visible_candidates` drops that task.

**The vector.** The embed runs with no session open, and only while the feature
is not ``off``, so ``off`` sends no embed call. The org is the bound tenant.
``similar.query_vector`` makes no call for an org off ``TASK_VECTORS_ORGS``.
The call runs in ``job_member_scope`` of *payer*, or of *member* with no payer.
So one person pays for the embed and for the model call, as
``task_vectors`` binds its payer. A payer that is not an address gets no embed
call, so no call goes out with no member. An embed that fails, or that no door
answers, gives no vector, and the exact and the lexical layers still run. An exact-key
hit costs no embed call, because the probe finds it first. No caller of this module serves an outside agent (AD-11).

Fence: ``tests/unit/test_triage_verdict.py``. Eval: ``evals/triage_verdict/``.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

from acb_common import get_logger
from acb_skills.untrusted import UntrustedFrame

_log = get_logger("gateway.align.verdict")

#: The one decide feature of the verdict (``decide_features.FEATURE_TABLE``).
FEATURE = "projects.triage_verdict"
MODULE_SLUG = "projects"

DUPLICATE, RELATED, NEW = "duplicate_of", "related_to", "new"
KINDS: frozenset[str] = frozenset({DUPLICATE, RELATED, NEW})

#: The closed set of flags that make a rung-0 item (D211).
RUNG_ZERO_FLAGS: frozenset[str] = frozenset({"leak", "data_loss", "broken_live_feature"})
FLAG_WORDS: Mapping[str, str] = {
    "leak": "a leak", "data_loss": "data loss", "broken_live_feature": "a broken live feature",
}
RUNG_MIN, RUNG_MAX = 1, 9
REASON_MAX = 200
EXACT_REASON = "same source reference"
MATCHES: frozenset[str] = frozenset({"exact", "similar", "lexical"})

#: A pick needs this probability or more, as ``projects_decide.CHOICE_FLOOR``.
CHOICE_FLOOR = 0.6
#: A flag counts at this probability or more.
FLAG_FLOOR = 0.5
CANDIDATE_LIMIT = 5
OPTION_LIMIT = 40
ITEM_CLIP = 4000
LINE_CLIP = 600
NONE = "none"

_RUNG_TAG = re.compile(r"^\s*rung\s+(\d)\s*$", re.IGNORECASE)


# ── The shapes ─────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Candidate:
    """One SF-2 candidate (``software_factory.md`` §3.2). ``project`` and
    ``status`` hold the NAMES, and ``reporters`` is the count of SF-2."""

    task_id: str
    number: int | None
    title: str
    project: str
    status: str
    reporters: int = 1
    match: str = "similar"
    score: float = 0.0

    @classmethod
    def of(cls, row: Any) -> Candidate | None:
        """A candidate from one row of ``similar.find_similar_tasks``, or from
        a candidate. None for a row that it cannot read. It never raises, and
        the log line names the key, never a value."""
        if isinstance(row, cls):
            return row
        try:
            if not isinstance(row, Mapping):
                return _bad_row("row")
            task_id, number = row.get("task_id"), row.get("number")
            title, match = row.get("title"), row.get("match")
            project, status = _name(row.get("project")), _name(row.get("status"))
            reporters, score = row.get("reporters"), row.get("score")
            bad = [key for key, ok in (
                ("task_id", isinstance(task_id, str) and bool(task_id)),
                ("number", number is None or _is_int(number)),
                ("title", isinstance(title, str)),
                ("project", project is not None),
                ("status", status is not None),
                ("reporters", _is_int(reporters)),
                ("match", isinstance(match, str) and match in MATCHES),
                ("score", _is_int(score) or isinstance(score, float)),
            ) if not ok]
            if bad:
                return _bad_row(",".join(bad))
            return cls(task_id=task_id, number=number, title=title, project=project,
                       status=status, reporters=reporters, match=match, score=float(score))
        except Exception as exc:  # a row that breaks a read is no candidate
            return _bad_row(type(exc).__name__)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _name(value: Any) -> str | None:
    """The ``name`` of the ``project`` or ``status`` mapping of a row."""
    name = value.get("name") if isinstance(value, Mapping) else None
    return name if isinstance(name, str) else None


def _bad_row(keys: str) -> None:
    _log.warning("align.triage_verdict.bad_row", keys=keys)


class SimilarFinder(Protocol):
    """The SF-2 read: ``find_similar_tasks(db, vis, *, text, task_id, source,
    source_ref, limit, vector, exact_only)``. It returns only tasks that
    ``vis`` can open. ``exact_only`` runs only the exact layer."""

    def __call__(self, db: Any, vis: Any, *, text: str | None = None,
                 task_id: str | None = None, source: str | None = None,
                 source_ref: str | None = None, limit: int = CANDIDATE_LIMIT,
                 vector: Sequence[float] | None = None,
                 exact_only: bool = False) -> Awaitable[Sequence[Any]]: ...


#: ``similar.query_vector(org, user, words)``: the vector of a text, or None.
QueryVectorFn = Callable[[str | None, Any, str], Awaitable[Sequence[float] | None]]


@dataclass(frozen=True)
class _Embedder:
    """The caller that ``query_vector`` reads. It reads ``agent`` only, and a
    verdict serves no outside agent."""

    email: str
    agent: None = None


@dataclass(frozen=True)
class Item:
    """The intake item. ``task_id`` is its own task, which never matches."""

    text: str
    task_id: str | None = None
    source: str | None = None
    source_ref: str | None = None


@dataclass(frozen=True)
class Epic:
    """One visible open epic, with the rung of its ``Rung N`` tag."""

    id: str
    title: str
    rung: int | None = None


@dataclass(frozen=True)
class Visible:
    """The ids that the member can see. A verdict names no other id."""

    candidates: Mapping[str, Candidate] = field(default_factory=dict)
    projects: Mapping[str, str] = field(default_factory=dict)
    epics: Mapping[str, Epic] = field(default_factory=dict)


@dataclass(frozen=True)
class Verdict:
    """The suggestion. ``origin`` is ``exact`` or ``model``."""

    kind: str
    reason: str
    task_id: str | None = None
    project_id: str | None = None
    epic_id: str | None = None
    rung: int | None = None
    flags: tuple[str, ...] = ()
    origin: str = "model"
    score: float | None = None


# ── The pure rules ─────────────────────────────────────────────────────────


def decide_skip(candidates: Sequence[Candidate]) -> Verdict | None:
    """The verdict of an exact-key hit, with no model call. None otherwise."""
    for c in candidates:
        if c.match == "exact":
            return Verdict(kind=DUPLICATE, reason=EXACT_REASON, task_id=c.task_id,
                           origin="exact", score=1.0)
    return None


def rung_zero(flags: Sequence[str] | frozenset[str]) -> bool:
    """True when any flag is in the closed set :data:`RUNG_ZERO_FLAGS` (D211)."""
    return any(f in RUNG_ZERO_FLAGS for f in flags)


def clamp_rung(value: Any) -> int | None:
    """The model's own rung: an int from 1 to 9, else None. Rung 0 comes only
    from :func:`rung_zero`."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if RUNG_MIN <= value <= RUNG_MAX else None


def rung_of_tags(tags: Sequence[Any] | None) -> int | None:
    """The lowest ``Rung N`` tag of an epic, or None."""
    rungs = [int(m.group(1)) for t in tags or () if isinstance(t, str)
             and (m := _RUNG_TAG.match(t))]
    return min(rungs) if rungs else None


def _id(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def parse_verdict(raw: Any, visible: Visible) -> Verdict | None:
    """A checked verdict from *raw* (JSON text or a mapping), or None.

    It fails closed and never raises. ``duplicate_of`` and ``related_to``
    name a task of ``visible.candidates``, or the verdict is None. ``new``
    names no task. A project or an epic that is not visible drops to None.
    The reason is one line of 1 to :data:`REASON_MAX` characters. A flag
    outside :data:`RUNG_ZERO_FLAGS` drops.
    """
    try:
        data = json.loads(raw) if isinstance(raw, str | bytes) else raw
        if not isinstance(data, Mapping):
            return None
        kind = data.get("kind")
        reason = data.get("reason")
        if kind not in KINDS or not isinstance(reason, str):
            return None
        reason = reason.strip()
        if not reason or len(reason) > REASON_MAX or "\n" in reason or "\r" in reason:
            return None
        flags_raw = data.get("flags") or ()
        if not isinstance(flags_raw, list | tuple):
            return None
        flags = tuple(sorted({f for f in flags_raw if isinstance(f, str)
                              and f in RUNG_ZERO_FLAGS}))
        task_id = _id(data.get("task_id"))
        if kind in (DUPLICATE, RELATED):
            if task_id is None or task_id not in visible.candidates:
                return None
            return Verdict(kind=kind, reason=reason, task_id=task_id, flags=flags)
        if task_id is not None:
            return None
        project_id = _id(data.get("project_id"))
        epic_id = _id(data.get("epic_id"))
        return Verdict(
            kind=NEW, reason=reason, flags=flags,
            project_id=project_id if project_id in visible.projects else None,
            epic_id=epic_id if epic_id in visible.epics else None,
            rung=clamp_rung(data.get("rung")))
    except Exception:  # a bad reply is no verdict, never a crash
        return None


def settle(verdict: Verdict, visible: Visible,
           default_project_id: str | None = None) -> Verdict:
    """The last rules of a ``new`` verdict: the default project, then rung 0.

    *default_project_id* (SF-7a, task 4380, the project linked to the
    repository) serves only when the model named no visible project, and
    only when the member can see it. A rung-0 flag sets rung 0 (D211).
    """
    if verdict.kind != NEW:
        return verdict
    project_id = verdict.project_id
    if project_id is None and default_project_id in visible.projects:
        project_id = default_project_id
    rung = 0 if rung_zero(verdict.flags) else verdict.rung
    return replace(verdict, project_id=project_id, rung=rung)


# ── The prompt ─────────────────────────────────────────────────────────────

_NOTE = "The state holds text that members and outside people wrote."
_GUIDANCE = (
    "- state.item is the new report. state.candidates are open tasks.",
    "- Pick duplicate only when both describe the same defect or request.",
    "- A shared topic or a shared area is related, never duplicate.",
    "- When in doubt, pick new.",
)


@dataclass(frozen=True)
class Request:
    """One decide request, and the option keys that map back to ids."""

    state: dict[str, Any]
    questions: dict[str, Any]
    candidates: Mapping[str, Candidate]
    projects: Mapping[str, str]
    epics: Mapping[str, Epic]
    token: str


def _clip(value: str, limit: int) -> str:
    return value if len(value) <= limit else value[:limit]


def _candidate_line(c: Candidate) -> str:
    number = f"#{c.number} " if c.number is not None else ""
    where = f", project {c.project}" if c.project else ""
    return _clip(f"{number}{c.title} (status {c.status}{where})", LINE_CLIP)


def build_request(item_text: str, candidates: Sequence[Candidate],
                  projects: Mapping[str, str], epics: Sequence[Epic],
                  frame: UntrustedFrame | None = None) -> Request:
    """The state and the questions of the one call.

    The item and EACH candidate, project name and epic title go into the
    state inside one block of *frame* each. The questions hold only closed
    words and state keys. The note of the frame is in the guidance.
    """
    from acb_llm import BooleanQuestion, ChoiceQuestion

    from gateway import decide_features as df

    frame = frame or UntrustedFrame.new()
    guidance = (*_GUIDANCE, f"- {frame.note(_NOTE)}")
    cands = {f"c{i}": c for i, c in enumerate(candidates[:CANDIDATE_LIMIT], start=1)}
    projs = {f"p{i}": pid for i, pid in enumerate(list(projects)[:OPTION_LIMIT], start=1)}
    eps = {f"e{i}": e for i, e in enumerate(epics[:OPTION_LIMIT], start=1)}
    state: dict[str, Any] = {
        "item": frame.wrap("ITEM", _clip(item_text, ITEM_CLIP)),
        "candidates": {k: frame.wrap("CANDIDATE", _candidate_line(c)) for k, c in cands.items()},
        "projects": {k: frame.wrap("PROJECT", _clip(projects[pid], LINE_CLIP))
                     for k, pid in projs.items()},
        "epics": {k: frame.wrap("EPIC", _clip(e.title, LINE_CLIP)) for k, e in eps.items()},
    }
    verdict_options: dict[str, str] = {}
    for k in cands:
        verdict_options[f"dup_{k}"] = f"The item reports the same work as state.candidates.{k}."
        verdict_options[f"rel_{k}"] = f"The item relates to state.candidates.{k}, but is other work."
    verdict_options[NEW] = "No candidate is the same work or related work."
    questions: dict[str, Any] = {"verdict": ChoiceQuestion(
        instructions=df.instructions("Is state.item a duplicate, related or new?", guidance),
        criteria=df.clip_choice(verdict_options))}
    if projs:
        questions["project"] = ChoiceQuestion(
            instructions=df.instructions(
                "Which project of state.projects should hold state.item?", guidance),
            criteria=df.clip_choice({**{k: f"state.projects.{k}" for k in projs},
                                     NONE: "No project is a sure fit."}))
    if eps:
        questions["epic"] = ChoiceQuestion(
            instructions=df.instructions(
                "Which epic of state.epics should hold state.item?", guidance),
            criteria=df.clip_choice({**{k: f"state.epics.{k}" for k in eps},
                                     NONE: "No epic is a sure fit."}))
    flag_questions = {
        "leak": "Does state.item report private data that reached a wrong person?",
        "data_loss": "Does state.item report data that is lost or destroyed?",
        "broken_live_feature": "Does state.item report a live feature that does not work?",
    }
    for flag, question in flag_questions.items():
        questions[f"flag.{flag}"] = BooleanQuestion(
            instructions=df.instructions(question, guidance))
    return Request(state=state, questions=questions, candidates=cands, projects=projs,
                   epics=eps, token=frame.token)


def _answer(decision: Any, qid: str) -> Any:
    answers = getattr(decision, "answers", None)
    return answers.get(qid) if isinstance(answers, Mapping) else None


def _sure_pick(answer: Any) -> str | None:
    choice = getattr(answer, "choice", None)
    if not isinstance(choice, str):
        return None
    probabilities = getattr(answer, "probabilities", None)
    p = probabilities.get(choice) if isinstance(probabilities, Mapping) else None
    if not isinstance(p, int | float) or isinstance(p, bool):
        p = getattr(answer, "confidence", None)
    ok = isinstance(p, int | float) and not isinstance(p, bool) and p >= CHOICE_FLOOR
    return choice if ok else None


def read_decision(decision: Any, request: Request) -> dict[str, Any]:
    """The typed answers as a plain mapping for :func:`parse_verdict`.

    Option keys map back to ids through *request*. A pick below
    :data:`CHOICE_FLOOR`, or outside the options, gives an empty mapping or
    no project and no epic. The reason uses closed words and the task number.
    """
    pick = _sure_pick(_answer(decision, "verdict"))
    flags = []
    for flag in sorted(RUNG_ZERO_FLAGS):
        p = getattr(_answer(decision, f"flag.{flag}"), "probability", None)
        if isinstance(p, int | float) and not isinstance(p, bool) and p >= FLAG_FLOOR:
            flags.append(flag)
    if pick is None:
        return {}
    if pick != NEW:
        kind_key, _, key = pick.partition("_")
        cand = request.candidates.get(key)
        if kind_key not in ("dup", "rel") or cand is None:
            return {}
        kind = DUPLICATE if kind_key == "dup" else RELATED
        what = "the same work as" if kind == DUPLICATE else "related to"
        number = f"task #{cand.number}" if cand.number is not None else "a candidate task"
        return {"kind": kind, "task_id": cand.task_id, "flags": flags,
                "reason": f"The model rates this item as {what} {number}."}
    project = _sure_pick(_answer(decision, "project"))
    epic_key = _sure_pick(_answer(decision, "epic"))
    epic = request.epics.get(epic_key or "")
    reason = "The model finds no open task that matches this item."
    if flags:
        reason += " It marks " + " and ".join(FLAG_WORDS[f] for f in flags) + "."
    return {"kind": NEW, "reason": reason, "flags": flags,
            "project_id": request.projects.get(project or ""),
            "epic_id": epic.id if epic else None,
            "rung": epic.rung if epic else None}


# ── The reads ──────────────────────────────────────────────────────────────

_VISIBLE_TASKS_SQL = (
    "SELECT t.id, ({project}) AS project_seen FROM pm_tasks t"
    " WHERE t.id = ANY(CAST(:ids AS uuid[])) AND {vis}")

_PROJECTS_SQL = (
    "SELECT p.id, p.name FROM pm_projects p WHERE {vis} AND {runnable}"
    " ORDER BY (p.id = CAST(:dflt AS uuid)) IS TRUE DESC, p.name, p.id LIMIT :lim")

_EPICS_SQL = (
    "SELECT t.id, t.title, t.tags FROM pm_tasks t WHERE {vis} AND {filters}"
    " ORDER BY t.updated_at DESC, t.id LIMIT :lim")


def _uuid(value: Any) -> str | None:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        return None


async def visible_candidates(db: Any, vis: Any, candidates: Sequence[Candidate],
                             own_task_id: str | None = None) -> list[Candidate]:
    """The candidates that the member can see, in order, less the item itself.

    A second check behind SF-2, through ``core.task_visibility_clause``. A
    task that the member opens only as its assignee can sit in a project that
    the member cannot see (``Visibility.project_clause``). That candidate
    stays, with no project name, so the model never reads the name."""
    from sqlalchemy import text

    from gateway.routes.projects.core import task_visibility_clause

    own = _uuid(own_task_id)
    wanted = [c for c in candidates if (u := _uuid(c.task_id)) and u != own]
    if not wanted:
        return []
    rows = (await db.execute(
        text(_VISIBLE_TASKS_SQL.format(vis=task_visibility_clause(vis),
                                       project=vis.project_clause("t.project_id"))),
        {"ids": [_uuid(c.task_id) for c in wanted], **vis.params})).fetchall()
    seen = {str(r.id): bool(r.project_seen) for r in rows}
    return [c if seen[u] else replace(c, project="")
            for c in wanted if (u := _uuid(c.task_id)) in seen]


async def visible_projects(db: Any, vis: Any, default_project_id: str | None = None,
                           ) -> dict[str, str]:
    """The runnable projects that the member can see: id to name. A visible
    *default_project_id* always comes first, so the cap never drops it."""
    from sqlalchemy import text

    from gateway.routes.projects.core import runnable_project_clause

    rows = (await db.execute(
        text(_PROJECTS_SQL.format(vis=vis.project_clause("p.id"),
                                  runnable=runnable_project_clause("p"))),
        {"dflt": _uuid(default_project_id), "lim": OPTION_LIMIT, **vis.params})).fetchall()
    return {str(r.id): str(r.name or "") for r in rows}


async def visible_open_epics(db: Any, vis: Any) -> list[Epic]:
    """The open epics that the member can see, newest first, each with the
    rung of its ``Rung N`` tag. The epic rule and the status rule are those of
    ``filters.build_task_filters``, and the visibility rule is
    ``core.task_visibility_clause``."""
    from sqlalchemy import text

    from gateway.routes.projects.core import task_visibility_clause
    from gateway.routes.projects.filters import build_task_filters

    clauses, params = build_task_filters(
        is_epic=True, status_category="backlog,todo,in_progress")
    rows = (await db.execute(
        text(_EPICS_SQL.format(vis=task_visibility_clause(vis),
                               filters=" AND ".join(clauses))),
        {**params, "lim": OPTION_LIMIT, **vis.params})).fetchall()
    return [Epic(id=str(r.id), title=str(r.title or ""), rung=rung_of_tags(r.tags))
            for r in rows]


# ── SF-2, lazily ───────────────────────────────────────────────────────────


async def _no_candidates(db: Any, vis: Any, **_: Any) -> list[Candidate]:
    _log.info("align.triage_verdict.no_finder", reason="sf2_missing")
    return []


async def _no_vector(org: str | None, user: Any, words: str) -> None:
    return None


def default_query_vector() -> QueryVectorFn:
    """``similar.query_vector``, with the text cut as the SF-2 route cuts it.
    No vector when ``routes/projects/similar.py`` is missing."""
    try:
        from gateway.routes.projects import similar
    except ImportError:
        return _no_vector
    make = getattr(similar, "query_vector", None)
    if make is None:
        return _no_vector

    async def query_vector(org: str | None, user: Any, words: str) -> Any:
        return await make(org, user, words.strip()[:similar.QUERY_CHARS])

    return query_vector


async def _item_vector(make: QueryVectorFn, words: str, payer: str) -> Sequence[float] | None:
    """The vector of the item text, billed to *payer*, or None. Call it with no
    session open. A *payer* that is not an address gets no call. A failure is
    no vector, never no verdict."""
    if "@" not in payer:
        return None
    from acb_common._log import job_member_scope

    from gateway.db import current_tenant

    try:
        with job_member_scope(payer, app=MODULE_SLUG, agent=FEATURE):
            return await make(current_tenant(), _Embedder(payer), words)
    except Exception as exc:
        _log.warning("align.triage_verdict.embed_failed", error_type=type(exc).__name__)
        return None


def default_finder() -> SimilarFinder:
    """The SF-2 read, imported here and nowhere else in this module. A finder
    that yields no candidate when ``routes/projects/similar.py`` is missing."""
    try:
        from gateway.routes.projects import similar
    except ImportError:
        return _no_candidates
    find = getattr(similar, "find_similar_tasks", None)
    if find is None:
        return _no_candidates

    async def finder(db: Any, vis: Any, **kwargs: Any) -> list[Candidate]:
        rows = await find(db, vis, **kwargs)
        return [c for c in (Candidate.of(r) for r in rows or ()) if c is not None]

    return finder


# ── The run ────────────────────────────────────────────────────────────────

AskFn = Callable[..., Awaitable[Any]]


async def triage_verdict(
    item: Item, *, member: str, payer: str | None = None,
    finder: SimilarFinder | None = None,
    open_session: Callable[[], AbstractAsyncContextManager[Any]] | None = None,
    resolve: Callable[[Any, str], Awaitable[Any]] | None = None,
    ask: AskFn | None = None, mode: Callable[[str], str] | None = None,
    default_project_id: str | None = None, limit: int = CANDIDATE_LIMIT,
    query_vector: QueryVectorFn | None = None,
    reserve: Callable[[], Awaitable[bool]] | None = None,
) -> Verdict | None:
    """The verdict of *item*, or None. Never raises.

    *reserve* runs once, after a probe miss and before the embed, with no
    session open. False stops the run with no embed and no model call. An
    exact probe hit and the mode ``off`` never call it.

    *member* is the member of the item, and the finder and each read run as
    that member. *payer* pays for the embed call and for the model call, the
    member by default. The caller takes both from stored rows, never from
    request input (R5). The bound tenant is the caller's (``tenant_session``),
    and the caller holds no session open.
    """
    from gateway import decide_features as df
    from gateway.db import tenant_session
    from gateway.routes.projects.core import resolve_visibility_for

    finder = finder or default_finder()
    query_vector = query_vector or default_query_vector()
    open_session = open_session or tenant_session
    resolve = resolve or resolve_visibility_for
    ask = ask or df.ask
    mode = mode or df.mode_for
    # The item's own task can be a hit, so ask for one row more.
    rows = limit + 1 if item.task_id else limit
    try:
        asking = mode(FEATURE) != "off"
        if asking and item.source and item.source_ref:
            # The probe: the exact layer only, before any spend (SF-3d).
            async with open_session() as db:
                vis = await resolve(db, member)
                found = await finder(db, vis, text=item.text, source=item.source,
                                     source_ref=item.source_ref, limit=rows,
                                     exact_only=True)
                hit = decide_skip(await visible_candidates(
                    db, vis, [c for c in (Candidate.of(r) for r in found) if c],
                    item.task_id))
            if hit is not None:
                return hit
        if asking and reserve is not None and not await reserve():
            return None
        # No session is open here. The embed door is never called inside one.
        vector = (await _item_vector(query_vector, item.text, payer or member)
                  if asking else None)
        async with open_session() as db:
            vis = await resolve(db, member)
            found = await finder(db, vis, text=item.text, source=item.source,
                                 source_ref=item.source_ref, vector=vector, limit=rows)
            cands = (await visible_candidates(
                db, vis, [c for c in (Candidate.of(r) for r in found) if c],
                item.task_id))[:limit]
            exact = decide_skip(cands)
            if exact is not None:
                return exact
            if not asking:
                return None
            projects = await visible_projects(db, vis, default_project_id)
            epics = await visible_open_epics(db, vis)
        # The session is closed. Nothing below touches the database.
        request = build_request(item.text, cands, projects, epics)
        visible = Visible(candidates={c.task_id: c for c in cands}, projects=projects,
                          epics={e.id: e for e in epics})
        asked = len(request.questions)
        raw = await ask(
            FEATURE, build=lambda: (request.state, request.questions),
            read=lambda d: (read_decision(d, request), {"decide_questions": asked}),
            member=payer or member, module_slug=MODULE_SLUG,
            ids={"decide_questions": asked, "triage_candidates": len(cands)})
    except Exception as exc:  # a failed read or call is no verdict
        _log.warning("align.triage_verdict.failed", error_type=type(exc).__name__)
        return None
    if raw is None:
        return None
    verdict = parse_verdict(raw, visible)
    if verdict is None:
        return None
    return settle(verdict, visible, _uuid(default_project_id))
