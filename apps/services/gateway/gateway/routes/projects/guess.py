"""Projects · the guess: which project does this line belong to? (WS-64 PF-2).

Spec: ``project-docs/specs/one_projects_app.md`` §9f.5 · D274 · task 6577.

    POST /projects/my/guess   {text}   → {strength, project, why, others}

The capture line (PF-3) and the sort card (PF-4) show the answer before the
member presses Enter. The route writes nothing, asks no model and makes no
embed call.

**Two signals.**

1. **The name.** The text holds the name of a project, or a part of it
   (:func:`name_scores`).
2. **Like work.** Tasks that share words with the text, and the projects that
   hold them (:func:`like_scores`, over ``similar.tasks_that_share_words``).

:func:`standings` joins the two scores of a project, so two signals that agree
count for more than one.

**What can show.** Only the projects of ``core.company_task_homes``: visible
to the member, with no archived project in the line, no space, no folder, no
personal project and no Area. Both signals read that one rule. The words of
``why`` come from the text of the member, so they say nothing about a task.

**Strong.** The first project reaches :data:`STRONG_SCORE`, and it leads the
second by :data:`STRONG_LEAD`. ``scripts/eval_project_guess.py`` measures both
numbers, and §9f.5 item 4 states them. A name of short words only ("PM") is
never strong by itself, and a finished project is never strong.

**A time limit.** Each statement has a LOCAL ``statement_timeout`` of
:data:`READ_MS`. Past it the answer is :data:`NO_GUESS`, and not an error. The
limit binds a statement and not the request, and a wait for a connection is
outside it. So a screen needs its own time limit (§9f.6 item 4).

**Dark by org.** :func:`require_plain_flow` reads ``PLAIN_FLOW_ORGS`` before
the fields are checked and before a session opens. The log line holds the
strength, the kind and the time, and no text (§9f.5 item 7).

Fences: ``tests/unit/test_projects_guess_r8.py`` (R8),
``tests/unit/test_projects_guess.py`` and
``tests/unit/test_projects_guess_body.py`` (each refused body).
"""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Collection, Iterable, Sequence
from typing import Any, NamedTuple

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from fastapi import Depends, HTTPException
from gateway.no_echo import NoEchoRoute
from gateway.routes.projects.core import (
    Visibility,
    _tenant_session,
    company_task_homes,
    resolve_visibility,
    router,
)
from gateway.routes.projects.flags import plain_flow_allowed
from gateway.routes.projects.similar import (
    MIN_WORD,
    SharedTask,
    tasks_that_share_words,
    telling_words,
    word_spans,
)
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import StatementError

_log = get_logger("gateway.projects.guess")

#: The most characters of a text. The route answers 422 for a longer one.
TEXT_CHARS = 500

#: The bar and the lead of a strong guess (§9f.5 item 4). ⚠️ Starting values:
#: the eval has not run on real tasks yet.
STRONG_SCORE = 0.75
STRONG_LEAD = 0.25

#: A project below this score does not show at all.
WEAK_SCORE = 0.2

#: What ONE shared word is worth, against two or more. A single word of a
#: name says more than a single word of a task title.
ONE_NAME_WORD = 0.8
ONE_TASK_WORD = 0.5
#: A name of short words only, such as "C", "PM" or "R&D", is never strong by
#: itself: "call Ravi at 5 PM" says nothing about the project PM. It is below
#: 0.5, because one shared task word (:data:`ONE_TASK_WORD`) must not lift it to
#: :data:`STRONG_SCORE`: "lunch at 5 PM", and a task "Team lunch" in PM.
SHORT_NAME = 0.4

#: The most other projects in an answer.
MAX_OTHERS = 2

#: The LOCAL ``statement_timeout`` of each statement of the route, in ms. The
#: target of §9f.5 item 3 is 300 ms at p95, so only a sick read gets here.
READ_MS = 1000
_READ_LIMIT_SQL = text("SELECT set_config('statement_timeout', :ms, true)")
_QUERY_CANCELED = "57014"


class Score(NamedTuple):
    """The score of one project by one signal, from 0 to 1, and the words of
    the text behind it, as the member typed them."""

    value: float
    words: tuple[str, ...]


# ── The two signals ─────────────────────────────────────────────────────────


def _tokens(raw: str) -> list[tuple[str, str]]:
    """Each word of *raw* with the characters before it. Spaces, one hyphen or
    one low line between two words all count as nothing."""
    out: list[tuple[str, str]] = []
    last = 0
    for start, end in word_spans(raw):
        gap = raw[last:start]
        out.append(("" if gap in ("-", "_") else "".join(gap.split()), raw[start:end]))
        last = end
    return out


def _folded(tokens: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """*tokens* for a comparison: a long word in lower case, and a word shorter
    than ``MIN_WORD`` as it is spelled."""
    return [(gap, word if len(word) < MIN_WORD else word.lower()) for gap, word in tokens]


def _says_name(name: list[tuple[str, str]], text: list[tuple[str, str]],
               places: dict[str, list[int]]) -> bool:
    """True when *text* holds the whole of *name* as one phrase. Both are
    :func:`_folded`. *places* gives the places of each word of the text, so
    the cost does not grow with the text for each project."""
    return any(text[at + 1:at + len(name)] == name[1:] for at in places.get(name[0][1], ()))


def name_scores(text: str, homes: Iterable[Any]) -> dict[str, Score]:
    """The share of the name of each project that *text* holds.

    A word counts whole, in any case and in any place. A word shorter than
    ``MIN_WORD`` characters counts only when the text holds the whole name as
    one phrase. So "it" never finds the project IT, and "vitamin C or D" never
    finds the project C D. A word that many names hold weighs less. A filler
    word ("the", "email") never counts.

    ⚠️ A script with no spaces, such as Japanese, gives one long word, so a
    name inside it is missed. A test of the letters alone is wrong there: the
    name of Tokyo holds the name of Kyoto (§9f.5 item 1)."""
    said = _tokens(text)
    typed: dict[str, str] = {}
    for _, word in said:
        typed.setdefault(word.lower(), word)
    folded = _folded(said)
    places: dict[str, list[int]] = {}
    for at, (_, word) in enumerate(folded):
        places.setdefault(word, []).append(at)
    # `telling_words` drops the filler words and each short word. A short word
    # of the name comes back here, so "Phase 2" is not all of "Phase 3".
    names: dict[str, tuple[list[tuple[str, str]], list[str]]] = {}
    for home in homes:
        tokens = _tokens(str(home.name or ""))
        long_words = {w.lower() for w in telling_words(" ".join(w for _, w in tokens))}
        if not long_words and any(len(w) >= MIN_WORD for _, w in tokens):
            continue  # filler words only, such as "Email"
        kept = [w for _, w in tokens if w.lower() in long_words or len(w) < MIN_WORD]
        names[str(home.id)] = tokens, list({w.lower(): w for w in kept}.values())
    spread = Counter(w.lower() for _, words in names.values() for w in words)

    out: dict[str, Score] = {}
    for project_id, (tokens, words) in names.items():
        short = any(len(w) < MIN_WORD for w in words)
        whole = short and _says_name(_folded(tokens), folded, places)
        held = [w for w in words if (w.lower() in typed if len(w) >= MIN_WORD else whole)]
        if not held:
            continue
        weight = sum(1 / spread[w.lower()] for w in held)
        value = weight / sum(1 / spread[w.lower()] for w in words)
        if all(len(w) < MIN_WORD for w in words):
            value *= SHORT_NAME
        elif len(held) == 1:
            value *= ONE_NAME_WORD
        out[project_id] = Score(
            value, tuple(typed[w.lower()] if len(w) >= MIN_WORD else w for w in held))
    return out


def like_scores(words: Sequence[str], tasks: Sequence[SharedTask]) -> dict[str, Score]:
    """How much the like tasks point at each project.

    The share of the project in all the like tasks, times the share of *words*
    that its best task holds."""
    if not words or not tasks:
        return {}
    total = sum(len(task.held) for task in tasks)
    pull: Counter[str] = Counter()
    best: dict[str, tuple[int, ...]] = {}
    for task in tasks:
        pull[task.project_id] += len(task.held)
        if len(task.held) > len(best.get(task.project_id, ())):
            best[task.project_id] = task.held
    return {
        project_id: Score(
            pull[project_id] / total * len(held) / len(words)
            * (ONE_TASK_WORD if len(held) == 1 else 1.0),
            tuple(words[i] for i in held),
        )
        for project_id, held in best.items()
    }


# ── The answer ──────────────────────────────────────────────────────────────


class Standing(NamedTuple):
    """One project of the answer, with its joined score and its two signals."""

    score: float
    home: Any
    by_name: Score
    by_task: Score


def standings(homes: Iterable[Any], by_name: dict[str, Score],
              by_task: dict[str, Score]) -> list[Standing]:
    """The projects at :data:`WEAK_SCORE` or more, best first."""
    none = Score(0.0, ())
    out: list[Standing] = []
    for home in homes:
        a, b = by_name.get(str(home.id), none), by_task.get(str(home.id), none)
        score = round(1 - (1 - a.value) * (1 - b.value), 3)
        if score >= WEAK_SCORE:
            out.append(Standing(score, home, a, b))
    return sorted(out, key=lambda s: (-s.score, str(s.home.name or "").lower(), str(s.home.id)))


def is_strong(found: Sequence[Standing], *, score: float = STRONG_SCORE,
              lead: float = STRONG_LEAD) -> bool:
    """True when the first project reaches *score* and leads by *lead*. A
    finished project is never strong: new work there is a rare choice, so the
    member makes it."""
    if not found or found[0].score < score or found[0].home.finished:
        return False
    second = found[1].score if len(found) > 1 else 0.0
    return round(found[0].score - second, 3) >= lead


#: The answer with no project.
NO_GUESS: dict[str, Any] = {"strength": "none", "project": None, "why": None, "others": []}


def answer_of(found: Sequence[Standing]) -> dict[str, Any]:
    """The body of the answer (§9f.5)."""
    if not found:
        return dict(NO_GUESS)
    first = found[0]
    named = first.by_name.value >= first.by_task.value
    return {
        "strength": "strong" if is_strong(found) else "weak",
        "project": {"id": str(first.home.id), "name": first.home.name},
        "why": {"kind": "name" if named else "similar",
                "words": list((first.by_name if named else first.by_task).words)},
        "others": [{"id": str(s.home.id), "name": s.home.name}
                   for s in found[1:1 + MAX_OTHERS]],
    }


async def guess_standings(
    db: Any, vis: Visibility, text: str, *, exclude_task_ids: Collection[str] = (),
) -> list[Standing]:
    """The projects for *text*, best first, as the member of *vis*. It writes
    nothing.

    *exclude_task_ids* is for the eval only. The route never takes it."""
    homes = await company_task_homes(db, vis)
    if not homes:
        return []
    words = telling_words(text)
    tasks = await tasks_that_share_words(db, vis, words, exclude_task_ids=exclude_task_ids)
    return standings(homes, name_scores(text, homes), like_scores(words, tasks))


# ── The route ───────────────────────────────────────────────────────────────


class GuessIn(BaseModel):
    """The text that the member typed. The member and the org come from the
    session, so a body that names either gets 422 (``extra="forbid"``)."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(max_length=TEXT_CHARS)


async def require_plain_flow(user: UserContext = Depends(get_current_user)) -> None:
    """404 while ``PLAIN_FLOW_ORGS`` does not hold the org of the caller. It
    runs before the fields are checked, so a dark org gets a 404 and no SQL.
    FastAPI parses the JSON first, so a body that is not JSON gets a 422, also
    with no SQL. ``NoEchoRoute`` keeps the text out of each 422."""
    if not plain_flow_allowed(getattr(user, "organization_id", None)):
        raise HTTPException(status_code=404, detail="Not Found")


async def guess_my_project(
    payload: GuessIn, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The company project that a typed line most likely belongs to.

    ``strength`` is ``strong``, ``weak`` or ``none``. A weak guess names its
    best project too, and the screen offers it and never files there. A read
    past :data:`READ_MS` answers ``none``."""
    started = time.perf_counter()
    late = False
    try:
        async with _tenant_session() as db:
            await db.execute(_READ_LIMIT_SQL, {"ms": str(READ_MS)})
            vis = await resolve_visibility(db, user)
            answer = answer_of(await guess_standings(db, vis, payload.text))
    except StatementError as exc:
        # The error text of a failed statement holds its binds, and the binds
        # hold the words of the member. The log must not (§9f.5 item 7).
        exc.hide_parameters = True
        late = str(getattr(exc.orig, "sqlstate", "") or "") == _QUERY_CANCELED
        if not late:
            raise
        answer = dict(NO_GUESS)
    _log.info(
        "projects.guess", strength=answer["strength"],
        kind="timeout" if late else answer["why"]["kind"] if answer["why"] else "none",
        ms=round((time.perf_counter() - started) * 1000),
    )
    return answer


# The body holds what the member typed, so no error of it may come back or
# reach a log (§9f.5 item 7).
router.add_api_route(
    "/my/guess", guess_my_project, methods=["POST"],
    dependencies=[Depends(require_plain_flow)], route_class_override=NoEchoRoute)


__all__ = [
    "MAX_OTHERS",
    "NO_GUESS",
    "ONE_NAME_WORD",
    "ONE_TASK_WORD",
    "READ_MS",
    "SHORT_NAME",
    "STRONG_LEAD",
    "STRONG_SCORE",
    "TEXT_CHARS",
    "WEAK_SCORE",
    "Score",
    "Standing",
    "answer_of",
    "guess_standings",
    "is_strong",
    "like_scores",
    "name_scores",
    "require_plain_flow",
    "standings",
]
