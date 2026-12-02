"""The dry run — what an import WOULD write, and what the admin must decide.

Spec: ``project_import.md`` §3.1 (the dry run), §6.2 (people), §6.3
(statuses), §6.6 (completion dates), §6.9 (work that exists) · D80 · WS-41 I-2.

A pure function. It takes the bundle, the admin's mapping, the member
directory and the source ids that already exist, and returns a JSON-ready
dict. It reads nothing and writes nothing: the route does the two reads and
passes the answers in, so ``test_import_plan.py`` can prove the plan never
touches the database by never giving it one.
"""

from __future__ import annotations

import itertools
import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from typing import Any, Literal

from gateway.routes.projects.importer.bundle import LOSS_PRODUCT, ImportBundle
from pydantic import BaseModel, Field, field_validator

Category = Literal["backlog", "todo", "in_progress", "done", "cancelled"]
CLOSED: frozenset[str] = frozenset({"done", "cancelled"})

#: §6.3 — proposed category by the words in a status name, first match wins.
#: "cancel" comes before "done", so "Cancelled - done" reads as cancelled.
#: I-10b (§7.7): work on hold, waiting, blocked, paused or stuck has STARTED,
#: so it is In progress (owner, 2026-10-09). That rule comes before the
#: backlog rule, so "Blocked - backlog" reads as In progress. Review, QA and
#: testing are In progress by a rule, so the Map step does not mark them as
#: a guess.
_PROPOSALS: tuple[tuple[re.Pattern[str], Category], ...] = (
    (re.compile(r"cancel|won'?t|wont|rejected|dropped"), "cancelled"),
    (re.compile(r"\b(done|complete|completed|closed|shipped|resolved|finished)\b"), "done"),
    (re.compile(r"hold|waiting|\bwait\b|blocked|paused|stuck"), "in_progress"),
    (re.compile(r"backlog|someday|later|parked|icebox"), "backlog"),
    (re.compile(r"^(to ?do|open|new|not started|pending)$"), "todo"),
    (re.compile(r"review|\bqa\b|testing|\btest\b"), "in_progress"),
)

#: A group grant is ``group:<slug>``, with the slug rule of the groups the
#: admin can make (``admin/groups._clean_slug``: letters, digits, ``_`` and
#: ``-``, 1 to 64). The wizard offers every group, so a narrower rule here
#: refused real ones like ``qa_team`` (the I-8 verify). Existence is checked
#: against this organization at apply (``import_writer._check_grant``).
_GRANT = re.compile(r"^(org|group:[\w-]{1,64})$")
MAX_NAME = 120


def rule_category(name: str) -> Category | None:
    """The stage a rule of ``_PROPOSALS`` gives the name, or ``None`` when no
    rule matches. ``None`` is what the Map step marks as a guess (I-10b)."""
    folded = " ".join(name.lower().split())
    for pattern, category in _PROPOSALS:
        if pattern.search(folded):
            return category
    return None


def propose_category(name: str) -> Category:
    return rule_category(name) or "in_progress"


#: §6.3 (I-10) — a source name that means one of the usual statuses, folded
#: case-blind with runs of spaces closed up. Anything else keeps its own name.
_SYNONYMS: dict[str, tuple[str, Category]] = {
    **{
        n: ("Done", "done")
        for n in ("done", "closed", "complete", "completed", "finished", "resolved", "shipped")
    },
    **{n: ("To do", "todo") for n in ("to do", "todo", "open", "new", "not started")},
    **{n: ("In progress", "in_progress") for n in ("in progress", "in process", "doing", "wip")},
    "backlog": ("Backlog", "backlog"),
    **{
        n: ("Cancelled", "cancelled")
        # The second spelling uses the typographic apostrophe a tool may write.
        for n in ("cancelled", "canceled", "won't do", "won\u2019t do", "wont do")
    },
}

#: A NEW status name holds 1 to this many characters. The plan refuses a
#: longer one (``_statuses``).
MAX_STATUS = 64
#: What a choice may name at most. A lane the space already holds can be
#: longer than ``MAX_STATUS``, because ``admin.create_status`` sets no limit.
#: So the choice takes it, and the plan checks only a NEW name (the I-10
#: review). A cap stays, because a choice is request input.
MAX_CHOICE = 500
#: What a target takes when an intake lane holds its name (§6.3, P1-b).
IMPORTED = " (imported)"


def imported_name(name: str, taken: Iterable[str] = ()) -> str:
    """The name a target takes beside an intake lane of the same name. The
    plan proposes it, and the writer places into it in each set that holds
    such a lane, so both spell it one way (§6.3).

    ``taken`` holds names (lower case) the result must not be: the intake
    lanes of the set. A member may recategorise "Triage (imported)" into an
    intake lane too, so the name then steps on to "Triage (imported 2)"
    (the PR #784 review). Each step is a new name, so the loop ends."""
    blocked = {_fold(n) for n in taken}
    for step in itertools.count(1):
        suffix = IMPORTED if step == 1 else f" (imported {step})"
        candidate = f"{name[: MAX_STATUS - len(suffix)]}{suffix}"
        if _fold(candidate) not in blocked:
            return candidate
    raise AssertionError("unreachable")


#: One status of a target set: its name and its stage.
StatusTarget = tuple[str, Category]


def _fold(name: str) -> str:
    return " ".join(name.lower().split())


def propose_target(name: str, target: list[StatusTarget]) -> tuple[str, Category, bool]:
    """§6.3 (I-10) — the status a source name proposes to become, its stage,
    and whether the target set already holds it.

    A name the set holds, case-blind, is that status. Then the synonym table.
    Anything else is a new status with the same name and a capital first
    letter, and ``_PROPOSALS`` gives its stage. A proposal that names a status
    of the set takes that status, with its spelling and its stage."""
    held = {_fold(n): (n, c) for n, c in target}
    folded = _fold(name)
    if folded in held:
        return (*held[folded], True)
    if folded in _SYNONYMS:
        proposed, category = _SYNONYMS[folded]
    else:
        spaced = " ".join(name.split())[:MAX_STATUS]
        proposed, category = spaced[:1].upper() + spaced[1:], propose_category(name)
    if _fold(proposed) in held:
        return (*held[_fold(proposed)], True)
    return proposed, category, False


# ── the admin's choices ─────────────────────────────────────────────────────


class StatusChoice(BaseModel):
    """What one source status name becomes. Two names with one ``name``
    merge into one Metorite status (§6.3, "one name, one status")."""

    category: Category
    name: str | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = " ".join(value.split())
        if not value or len(value) > MAX_CHOICE:
            raise ValueError(f"a status name holds 1 to {MAX_CHOICE} characters")
        return value


class Target(BaseModel):
    kind: Literal["new_space", "existing"] = "new_space"
    #: The new space's name. ``None`` takes the source space name.
    name: str | None = None
    #: The existing space, for ``kind='existing'``.
    project_id: str | None = None


ColumnChoice = Literal["skip", "description"]


class ContainerChoice(BaseModel):
    """What one source Space, Folder or List becomes (I-8). ``skip`` leaves
    it out with everything under it. ``name`` renames the node the run
    CREATES. A node an earlier run made keeps the name it has now."""

    name: str | None = None
    skip: bool = False

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = " ".join(value.split())
        if not value or len(value) > MAX_NAME:
            raise ValueError(f"a name holds 1 to {MAX_NAME} characters")
        return value


class ImportMapping(BaseModel):
    #: Person ref → a member's email, or ``None`` for "leave unassigned".
    #: A ref absent from the map takes the proposal.
    people: dict[str, str | None] = Field(default_factory=dict)
    #: Source status name → the choice. Absent takes the proposal.
    statuses: dict[str, StatusChoice] = Field(default_factory=dict)
    target: Target = Field(default_factory=Target)
    grant: str = "org"
    #: I-8 — an unknown column → leave it out (the default, and what every run
    #: before I-8 did) or keep it as a line in the task's description.
    columns: dict[str, ColumnChoice] = Field(default_factory=dict)
    #: I-8 — a container ref → its rename or its skip. Absent keeps it as is.
    containers: dict[str, ContainerChoice] = Field(default_factory=dict)


# ── the admin's tree and columns, applied (I-8) ─────────────────────────────


def skipped_containers(bundle: ImportBundle, mapping: ImportMapping) -> set[str]:
    """Every container the admin left out, with everything under it."""
    children: dict[str, list[str]] = defaultdict(list)
    for c in bundle.containers:
        if c.parent_ref:
            children[c.parent_ref].append(c.ref)
    out: set[str] = set()
    stack = [ref for ref, choice in mapping.containers.items() if choice.skip]
    while stack:
        ref = stack.pop()
        if ref in out:
            continue
        out.add(ref)
        stack.extend(children.get(ref, []))
    return out


def skipped_tasks(bundle: ImportBundle, containers: set[str]) -> set[str]:
    """The tasks in a skipped container, and every subtask under one of them,
    wherever that subtask lives. A subtask never lands without its parent."""
    out = {t.ref for t in bundle.tasks if t.container_ref in containers}
    changed = bool(out)
    while changed:
        changed = False
        for t in bundle.tasks:
            if t.ref not in out and t.parent_ref in out:
                out.add(t.ref)
                changed = True
    return out


def choose(bundle: ImportBundle, mapping: ImportMapping) -> ImportBundle:
    """The bundle as the admin decided it: renamed containers, the skipped
    ones gone with their tasks and comments, and ``extra_columns`` holding
    only the columns kept for the description.

    ⚠️ **The ONE place these choices apply.** The dry run and the writer both
    read the bundle through here, so the plan the admin confirmed is the
    write that happens. A second application in the writer could disagree.
    It returns a copy, and the caller's bundle never changes."""
    gone = skipped_containers(bundle, mapping)
    dropped = skipped_tasks(bundle, gone)
    kept = {col for col, how in mapping.columns.items() if how == "description"}
    out = bundle.model_copy(deep=True)
    out.file_task_refs = bundle.file_task_refs or [t.ref for t in bundle.tasks]
    out.containers = [c for c in out.containers if c.ref not in gone]
    for c in out.containers:
        choice = mapping.containers.get(c.ref)
        if choice and choice.name and choice.name != c.name:
            c.source_name = c.source_name or c.name
            c.name = choice.name
    out.tasks = [t for t in out.tasks if t.ref not in dropped]
    for t in out.tasks:
        t.extra_columns = {k: v for k, v in t.extra_columns.items() if k in kept}
    out.comments = [c for c in out.comments if c.task_ref not in dropped]
    # Recounted from the tasks that stay: a subtask dropped with its parent
    # may have been the only task in a kept list with that status.
    uses = Counter((t.container_ref, t.status_name) for t in out.tasks if t.status_name)
    statuses = []
    for seen in out.statuses:
        n = uses.get((seen.container_ref, seen.name), 0)
        if n:
            statuses.append(seen.model_copy(update={"task_count": n}))
    out.statuses = statuses
    # A person only the skipped tasks name is not in this run.
    named = {r for t in out.tasks for r in t.assignee_refs}
    named |= {c.author_ref for c in out.comments if c.author_ref}
    out.people = [p for p in out.people if p.ref in named]
    return out


def usable_choices(bundle: ImportBundle, mapping: ImportMapping) -> ImportMapping:
    """The mapping without choices for containers or columns the file does
    not hold. An earlier run's choice for a List that has since gone is not
    the admin's mistake now, and the wizard has no control to clear it (the
    I-8 review). `choose` ignores such a ref too, so this only tidies."""
    refs = {c.ref for c in bundle.containers}
    columns = {name for t in bundle.tasks for name in t.extra_columns}
    for w in bundle.warnings:
        if w.code == "unknown_columns":
            columns.update(w.sample_refs)
    return mapping.model_copy(
        update={
            "containers": {k: v for k, v in mapping.containers.items() if k in refs},
            "columns": {k: v for k, v in mapping.columns.items() if k in columns},
        }
    )


# ── the plan ────────────────────────────────────────────────────────────────


def build_plan(
    bundle: ImportBundle,
    mapping: ImportMapping,
    directory: dict[str, str],
    existing_refs: set[str] | None = None,
    legacy_refs: set[str] | None = None,
    target_ok: bool = True,
    target_statuses: list[StatusTarget] | None = None,
    continues: bool = False,
    earlier_names: dict[str, StatusTarget] | None = None,
    reserved_statuses: list[str] | None = None,
    renamed_statuses: dict[str, str] | None = None,
    product: str = LOSS_PRODUCT,
) -> dict[str, Any]:
    """The dry run.

    ``directory`` maps each active member's lowercased email to their name,
    in THIS organization only (§6.2 rule 3). ``existing_refs`` are the source
    ids this organization already imported, and ``legacy_refs`` the ones the
    pre-D52 importer wrote into ``pm_tasks.clickup_id`` (§11 Q-7). Both are
    skipped at apply, so the plan counts them. ``target_ok`` is the route's
    answer to "may this admin write into the chosen existing space".

    I-10 (§6.3): ``target_statuses`` is the set the run writes into, in its
    order: the root seed for a new space, or the set of the existing space's
    status owner. ``continues`` says that the writer goes into an earlier
    import's tree (``import_writer.continues_earlier``), and
    ``earlier_names`` holds the status each source name became in that tree.
    ``reserved_statuses`` names the target set's intake lanes, and
    ``renamed_statuses`` maps an earlier lane's old name to the name a member
    gave it since. The route reads all of these, as it reads the directory.
    ``product`` is the product name of the brand. It goes in place of
    :data:`LOSS_PRODUCT` in the text of each loss (AROH-3d, task 4272).
    """
    existing_refs = existing_refs or set()
    legacy_refs = legacy_refs or set()
    target_statuses = list(target_statuses or [])
    errors: list[str] = []

    # I-8: the tree and the columns are shown IN FULL, so a skipped List can be
    # taken back. Everything the run writes is counted from the chosen bundle.
    full = bundle
    gone = skipped_containers(full, mapping)
    dropped = skipped_tasks(full, gone)
    tree = _tree(full, mapping, gone)
    columns = _columns(full, mapping)
    bundle = choose(full, mapping)
    if full.tasks and not bundle.tasks:
        errors.append("Everything is skipped. Keep at least one list to import.")

    people = _people(bundle, mapping, directory, errors)
    statuses, final = _statuses(
        bundle,
        mapping,
        errors,
        target_statuses,
        continues,
        earlier_names or {},
        reserved_statuses,
        renamed_statuses,
    )

    closed = [t for t in bundle.tasks if t.status_name and final[t.status_name][1] in CLOSED]
    refs = {t.ref for t in bundle.tasks}
    legacy = refs & legacy_refs
    already = (refs & existing_refs) - legacy
    skipped = legacy | already

    target = mapping.target
    # D79, per SET (I-10): a set that holds any done-stage status gains
    # nothing. A new space starts with the seed, which holds Done. An existing
    # space gains one only when neither its set nor the mapping holds one. A
    # run that continues writes into sets an earlier run already completed.
    used = {final[t.status_name][1] for t in bundle.tasks if t.status_name}
    has_done = "done" in used or any(c == "done" for _, c in target_statuses)
    done_added = int(target.kind == "existing" and not continues and not has_done)
    if target.kind == "existing" and not target.project_id:
        errors.append("Choose the existing space to import into.")
    if target.kind == "existing" and target.project_id and not target_ok:
        errors.append("You cannot import into that space.")
    if target.name is not None and not (0 < len(target.name.strip()) <= MAX_NAME):
        errors.append(f"A space name holds 1 to {MAX_NAME} characters.")
    if not _GRANT.match(mapping.grant):
        errors.append("Share the space with the whole organization or with one group.")

    return {
        "summary": bundle.summary(),
        "utc_offset_minutes": (
            int(bundle.utc_offset.total_seconds() // 60) if bundle.utc_offset is not None else None
        ),
        "encoding": bundle.encoding,
        "warnings": [w.model_dump() for w in bundle.warnings],
        "losses": [
            {**loss.model_dump(), "why": loss.why.replace(LOSS_PRODUCT, product)}
            for loss in bundle.losses
        ],
        "people": people,
        # Every member the people step may choose, IN FULL. It is the same
        # set `_people` accepts, so the picker cannot offer a member the plan
        # then refuses. The assignee search caps at 8 (`assignees.MAX_PEOPLE`)
        # and was the picker's source until 2026-10-09.
        "members": _members(directory),
        "statuses": statuses,
        # I-10: the set the statuses land in, in its own order. The Map step
        # offers it as "In this space", and shows its stage as fixed.
        "target_statuses": [{"name": n, "category": c} for n, c in target_statuses],
        # The intake lanes' names, which no target takes (P1-b, §6.3).
        "reserved_statuses": list(reserved_statuses or []),
        "continues": continues,
        "tree": tree,
        "columns": columns,
        # I-8: what the admin's skips leave out. Subtasks follow their parent.
        "skipped_by_choice": {"containers": len(gone), "tasks": len(dropped)},
        "closed_tasks": len(closed),
        # §6.6 — the file carries no completion date, so every closed task
        # gets an estimated one. Never the import time.
        "completed_at_estimated": sum(1 for t in closed if t.completed_at is None),
        "done_status_added": done_added,
        # Owner decision 2026-09-28 (§11 Q-5): a task an earlier import wrote
        # is UPDATED by the three-way rule, not skipped. Only the pre-D52
        # importer's rows are skipped: they hold no snapshot to merge with.
        "skip": {
            "written_by_old_importer": len(legacy),
            "total": len(legacy),
        },
        "to_update": len(already),
        # Comments on tasks to update are checked one by one; each one not
        # imported yet is added (§6.9). An upper bound, not a promise.
        "existing_comments_checked": sum(1 for c in bundle.comments if c.task_ref in already),
        "to_write": {
            "tasks": len(bundle.tasks) - len(already) - len(legacy),
            "comments": sum(1 for c in bundle.comments if c.task_ref not in skipped),
        },
        "target": target.model_dump(),
        "grant": mapping.grant,
        "errors": errors,
        "ready": not errors,
    }


def _members(directory: dict[str, str]) -> list[dict[str, str]]:
    """The directory as picker rows, by name and then by address."""
    rows = [{"email": email, "name": name or email} for email, name in directory.items()]
    rows.sort(key=lambda r: (r["name"].lower(), r["email"]))
    return rows


def _people(
    bundle: ImportBundle,
    mapping: ImportMapping,
    directory: dict[str, str],
    errors: list[str],
) -> list[dict[str, Any]]:
    """§6.2 — propose a member for each person, email first, then an exact
    full name that only ONE member carries. Never invite, never create."""
    by_name: dict[str, list[str]] = defaultdict(list)
    for email, name in directory.items():
        if name:
            by_name[" ".join(name.lower().split())].append(email)

    tasks = Counter(r for t in bundle.tasks for r in t.assignee_refs)
    comments = Counter(c.author_ref for c in bundle.comments if c.author_ref)
    out: list[dict[str, Any]] = []
    for person in bundle.people:
        proposal, how = None, None
        if person.email and person.email in directory:
            proposal, how = person.email, "email"
        else:
            same = by_name.get(" ".join(person.display_name.lower().split()), [])
            if len(same) == 1:
                proposal, how = same[0], "name"
            elif len(same) > 1:
                how = "ambiguous"
        chosen = mapping.people.get(person.ref, proposal)
        if chosen is not None:
            chosen = chosen.strip().lower()
            if chosen not in directory:
                errors.append(
                    f"{person.display_name}: {chosen} is not a member of this organization."
                )
        out.append(
            {
                "ref": person.ref,
                "display_name": person.display_name,
                "email": person.email,
                "tasks": tasks.get(person.ref, 0),
                "comments": comments.get(person.ref, 0),
                "proposed": proposal,
                "match": how,
                "member": chosen,
            }
        )
    out.sort(key=lambda p: (-p["tasks"] - p["comments"], p["display_name"].lower()))
    return out


def _statuses(
    bundle: ImportBundle,
    mapping: ImportMapping,
    errors: list[str],
    target: list[StatusTarget] | None = None,
    continues: bool = False,
    earlier: dict[str, StatusTarget] | None = None,
    reserved: list[str] | None = None,
    renamed: dict[str, str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, tuple[str, Category]]]:
    """§6.3 — one row per distinct source name, across every List. Returns the
    rows and ``source name → (Metorite name, category)``.

    I-10. A run that starts a new tree takes the PROPOSAL where the mapping
    names no status: a choice with no name, or no choice. A run that
    continues an earlier import keeps that import's names: the status each
    source name became then (``earlier``), and else the source name, as
    before I-10. Either way, a name the target set holds takes the stage of
    that status, and the plan shows it as fixed.

    ``reserved`` names the intake lanes of the target set (the I-10 review,
    P1-b). No task of an import lands in one, and the name is taken, so a
    target with that name becomes "<name> (imported)" instead.

    ``renamed`` holds ``old name → name now`` for a lane a member renamed
    since the run this one continues (the I-10 review, P2-b). A run that
    continues follows it, so the plan shows the lane the writer uses."""
    target = list(target or [])
    earlier = earlier or {}
    held = {_fold(n): (n, c) for n, c in target}
    pen = {_fold(n) for n in reserved or []}
    # The names the runs this one continues recorded (`status_names`). A long
    # one is not new, so the 64-character limit does not apply to it.
    recorded = {_fold(target_name) for target_name, _category in earlier.values()}
    moved = {_fold(old): new for old, new in (renamed or {}).items()} if continues else {}

    def off_the_pen(name: str) -> str:
        name = moved.get(_fold(name), name)
        if _fold(name) in pen and _fold(name) not in held:
            return imported_name(name, taken=pen)
        return name

    tasks: Counter[str] = Counter()
    lists: dict[str, set[str]] = defaultdict(set)
    order: list[str] = []
    for seen in bundle.statuses:
        if seen.name not in tasks:
            order.append(seen.name)
        tasks[seen.name] += seen.task_count
        lists[seen.name].add(seen.container_ref)

    final: dict[str, tuple[str, Category]] = {}
    rows = []
    for name in order:
        choice = mapping.statuses.get(name)
        if continues:
            proposed_name, proposed = earlier.get(name, (name, propose_category(name)))
        else:
            proposed_name, proposed, _held = propose_target(name, target)
        proposed_name = off_the_pen(proposed_name)
        named = bool(choice and choice.name)
        target_name = off_the_pen(choice.name if choice and choice.name else proposed_name)
        # On a new tree, a choice with no name comes only from a mapping made
        # before I-10, and it takes the whole proposal. A run that continues
        # keeps the choice's stage, as before I-10.
        category: Category = choice.category if choice and (named or continues) else proposed
        existing = _fold(target_name) in held
        if existing:
            # The status exists: it keeps its own stage and spelling.
            target_name, category = held[_fold(target_name)]
        elif len(target_name) > MAX_STATUS and not (
            continues and _fold(target_name) in {_fold(name), *recorded}
        ):
            # Only a NEW status has the limit. A run that continues keeps the
            # earlier tree's names: the source name, and every name an
            # earlier run recorded. The wizard sends a name on EVERY row, so
            # "no choice" cannot be the test (the PR #784 review).
            errors.append(f"A new status name holds 1 to {MAX_STATUS} characters: {name}.")
        final[name] = (target_name, category)
        # I-10b build rule 1: a GUESS is a stage that only the default of
        # `propose_category` gave: no lane of the set, no synonym, no stage
        # rule, and no stage that an earlier run recorded. A plan saved
        # before I-10b has no field, and the client reads that as false.
        guessed = (
            not existing
            and not (continues and name in earlier)
            and _fold(name) not in held
            and _fold(name) not in _SYNONYMS
            and rule_category(name) is None
        )
        rows.append(
            {
                "name": name,
                "tasks": tasks[name],
                "lists": len(lists[name]),
                "proposed": proposed,
                "proposed_name": proposed_name,
                "category": category,
                "becomes": target_name,
                "existing": existing,
                "guessed": guessed,
            }
        )

    # Two source names merged into one Metorite name must agree on the category.
    merged: dict[str, set[str]] = defaultdict(set)
    for target_name, category in final.values():
        merged[target_name.lower()].add(category)
    for name, categories in sorted(merged.items()):
        if len(categories) > 1:
            errors.append(f'The statuses merged into "{name}" have different stages.')
    return rows, final


def _tree(
    bundle: ImportBundle, mapping: ImportMapping | None = None, gone: set[str] | None = None
) -> list[dict[str, Any]]:
    """Every source container, with the admin's rename and skip (I-8).
    ``skipped`` is true for a container left out by itself OR by a parent."""
    counts = Counter(t.container_ref for t in bundle.tasks)
    choices = mapping.containers if mapping else {}
    gone = gone or set()
    rows = []
    for c in bundle.containers:
        choice = choices.get(c.ref)
        rows.append(
            {
                "ref": c.ref,
                "kind": c.kind,
                "name": c.name,
                "parent_ref": c.parent_ref,
                "tasks": counts.get(c.ref, 0),
                "becomes": choice.name if choice and choice.name else c.name,
                "skip": bool(choice and choice.skip),
                "skipped": c.ref in gone,
            }
        )
    return rows


#: I-8 — how many example values a column shows, and how long each may be.
COLUMN_SAMPLES = 3
COLUMN_SAMPLE_MAX = 60


def _columns(bundle: ImportBundle, mapping: ImportMapping) -> list[dict[str, Any]]:
    """The columns this importer does not read, each with how many tasks fill
    it, a few example values, and the admin's choice (I-8)."""
    unknown: set[str] = set()
    for w in bundle.warnings:
        if w.code == "unknown_columns":
            unknown.update(w.sample_refs)
    filled: Counter[str] = Counter()
    samples: dict[str, list[str]] = defaultdict(list)
    for t in bundle.tasks:
        for col, value in t.extra_columns.items():
            filled[col] += 1
            short = (
                value if len(value) <= COLUMN_SAMPLE_MAX else value[: COLUMN_SAMPLE_MAX - 1] + "…"
            )
            if len(samples[col]) < COLUMN_SAMPLES and short not in samples[col]:
                samples[col].append(short)
    return [
        {
            "name": col,
            "tasks": filled.get(col, 0),
            "samples": samples.get(col, []),
            "choice": mapping.columns.get(col, "skip"),
        }
        for col in sorted(unknown | set(filled))
    ]


# ── what the writer reads ───────────────────────────────────────────────────
#
# The writer (I-3) resolves people and statuses through THESE, so it writes
# exactly what the dry run showed the admin. A second resolution in the writer
# could disagree with the plan the admin confirmed.


def resolve_people(
    bundle: ImportBundle, mapping: ImportMapping, directory: dict[str, str]
) -> dict[str, str | None]:
    """Person ref → the member it lands on, or ``None`` for unassigned. A
    choice outside the directory resolves to ``None``; the plan already
    refused it, so the writer never sees one unless the directory changed."""
    rows = _people(bundle, mapping, directory, [])
    return {r["ref"]: (r["member"] if r["member"] in directory else None) for r in rows}


def resolve_statuses(
    bundle: ImportBundle,
    mapping: ImportMapping,
    target_statuses: list[StatusTarget] | None = None,
    continues: bool = False,
    earlier_names: dict[str, StatusTarget] | None = None,
    reserved_statuses: list[str] | None = None,
    renamed_statuses: dict[str, str] | None = None,
) -> dict[str, tuple[str, Category]]:
    """Source status name → (Metorite status name, stage). It takes the same
    facts as :func:`build_plan`, so the writer lands what the plan showed."""
    return _statuses(
        bundle,
        mapping,
        [],
        target_statuses,
        continues,
        earlier_names,
        reserved_statuses,
        renamed_statuses,
    )[1]
