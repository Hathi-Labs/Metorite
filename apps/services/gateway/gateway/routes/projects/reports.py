"""Projects · reports — a saved question, rendered from §9.12.7's own numbers.

Spec: ``project-docs/specs/project_management_app.md`` §9.12.8.

    GET    /projects/reports              → every report the caller may open
    GET    /projects/reports/templates    → the template catalogue (R2)
    GET    /projects/reports/subjects     → who the caller may report on (R5a)
    POST   /projects/reports              → save a definition
    GET    /projects/reports/{id}
    PATCH  /projects/reports/{id}
    DELETE /projects/reports/{id}
    GET    /projects/reports/{id}/render  → the body, computed now
    POST   /projects/reports/preview      → the body of an unsaved config

**The owner drew the line: analytics is what you look at, a report is what
gets delivered.** So this is built ON §9.12.7 and after it.

⚠️ **A REPORT STORES THE QUESTION, NEVER THE ANSWER.** Every section below
re-runs `analytics.py`'s own SQL at render time. §9.12.8 says a report with no
analytics behind it "would mint a second set of numbers, and two sets of
numbers disagree" — and a cached `results` column would be exactly that, ageing
quietly while the dashboard beside it moved on.

⚠️ **Render first, deliver second — §9.12.8's own order.** This slice is the
render. There are no recipients here, no schedule and no send. Those are
additive columns in a later migration (R6), and building them now would arm a
delivery path with nothing rendering through it.

⚠️ **The period a REPORT wants is not the period a dashboard wants.** A weekly
report describes a week that ENDED. §9.12.7(d) settled the mechanism —
`skip_current_week` — and `_DEFAULTS` below turns it ON, because a saved
definition that re-reports the running week sends a different number every
time nobody did anything.
"""

from __future__ import annotations

import copy
import os
from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException
from gateway.routes.projects.analytics import (
    MAX_PEOPLE,
    MAX_WEEKS,
    STALE_BANDS,
    _hours,
    actor_split_body,
    blocked_body,
    cycle_summary_sql,
    finished_period_sql,
    finished_sql,
    hygiene_body,
    load_body,
    outlook_body,
    overdue_by_project_sql,
    scope_clause,
    scope_params,
    stale_bands_sql,
    weekly_sql,
)
from gateway.routes.projects.analytics_agent_runs import agent_runs_body
from gateway.routes.projects.analytics_agents import (
    finished_actor_body,
    finished_summary,
    kpis_body,
    throughput_actor_body,
)
from gateway.routes.projects.analytics_all_projects import (
    SECTION as ALL_PROJECTS,
)
from gateway.routes.projects.analytics_all_projects import (
    TEMPLATE as ALL_PROJECTS_TEMPLATE,
)
from gateway.routes.projects.analytics_all_projects import (
    all_projects_body,
)
from gateway.routes.projects.analytics_capacity import capacity_body
from gateway.routes.projects.analytics_client_update import (
    ALONE_REASON,
    NO_SCHEDULE_REASON,
    client_update_body,
    config_texts,
)
from gateway.routes.projects.analytics_client_update import (
    SECTION as CLIENT_UPDATE,
)
from gateway.routes.projects.analytics_client_update import (
    TEMPLATE as CLIENT_TEMPLATE,
)
from gateway.routes.projects.analytics_conflicts import conflicts_body
from gateway.routes.projects.analytics_date_moves import (
    SECTION as DATE_MOVES,
)
from gateway.routes.projects.analytics_date_moves import (
    TEMPLATE as LOOK_BACK_TEMPLATE,
)
from gateway.routes.projects.analytics_date_moves import (
    date_moves_body,
)
from gateway.routes.projects.analytics_milestones import (
    SECTION as MILESTONES,
)
from gateway.routes.projects.analytics_milestones import (
    STATUS_TEMPLATE,
    load_plan,
    milestones_body,
    stand_in,
)
from gateway.routes.projects.analytics_pulse import pulse_body
from gateway.routes.projects.analytics_quality import quality_body
from gateway.routes.projects.analytics_rebalance import rebalance_body
from gateway.routes.projects.analytics_waiting import waiting_body
from gateway.routes.projects.core import (
    _PLAIN_UUID,
    CLOSING_CATEGORIES,
    COMPLETED_CATEGORY,
    REPORTABLE_STATUSES,
    STARTED_CATEGORY,
    _tenant_session,
    actor,
    insert_row,
    load_visible_project,
    reader_day_start,
    reportable_with_ancestors_clause,
    require_row,
    resolve_visibility,
    router,
    row_to_dict,
    task_visibility_clause,
    triage_exclusion_clause,
    update_row,
)
from gateway.routes.projects.flags import plan_view_allowed
from gateway.routes.projects.report_scope import (
    NO_SUBJECT_REASON,
    NO_SUBJECT_SECTIONS,
    filter_conflict_rows,
    filter_person_rows,
    normalise_subject,
    reader_scope,
    require_subject,
    resolve_subject,
    subject_choices,
    subject_params,
    with_subject,
)
from gateway.routes.tasks.core import can_read_hr_fields
from pydantic import BaseModel
from sqlalchemy import text

#: The sections a definition may ask for, and the order they render in.
#:
#: ⚠️ **Order is DECLARED here, not taken from the caller's list.** A report
#: that renders its sections in whatever order they were saved reads
#: differently every time somebody edits it, and two people comparing last
#: week's copy to this week's would find the difference in the layout rather
#: than in the numbers. What we finished leads, because that is the answer the
#: reader came for.
#:
#: `capacity` (WS-27bm S7a) sits beside `load`, because it reads the same open
#: work and names who has the hours for it. `conflicts` (WS-27bm S7c) comes
#: after `stuck`: both say what is wrong with the open work, and conflicts
#: says what is wrong with the plan for it.
#:
#: WS-27bn R3 declares the whole order (`projects_reports.md` §8 R3):
#: finished, throughput, outlook, load, capacity, pulse, stuck, hygiene,
#: conflicts, rebalance. Each slice adds its own name in that place. R3a adds
#: `outlook`, after the past and before the open work, because a forecast
#: reads the rate that the two sections above it measured. R3b adds
#: `rebalance` LAST: it says what to do about the problems the sections
#: above it found. R3c adds `hygiene` after `stuck`: both read the open work,
#: and hygiene says which tasks lack the data the other sections need.
#: R3d adds `pulse` after `capacity`: both read the same person rows, and
#: pulse says who needs help today. RA-3 adds `waiting` after `stuck`
#: (`projects_reports.md` §6.8 A, question 3): stuck says what stalls, and
#: waiting says on whom it waits. RA-4 adds `agent_runs` after `waiting`:
#: both read the agent runs of the scope, and agent_runs says how they end.
#: RA-5 adds `quality` after `agent_runs`: runs say how the work ran, and
#: quality says whether the speed is real (pull requests, rework, CI red).
#: EM-13a adds `milestones` FIRST: it opens with the answer of the report. It
#: lives behind ``PROJECTS_PLAN_VIEW_ORGS`` (:func:`known_sections`). EM-13b adds
#: `all_projects` before it, behind the same flag: each project on one picture.
#: EM-13d adds `date_moves` after it: how the milestone dates moved. EM-13e adds
#: `client_update` LAST. It can leave the company, so it stands alone in a report.
SECTIONS: tuple[str, ...] = (
    "all_projects", "milestones", "date_moves", "finished", "throughput", "outlook", "load",
    "capacity", "pulse", "stuck", "waiting", "agent_runs", "quality", "hygiene", "conflicts", "rebalance",
    "client_update",
)

#: The sections a definition with no `sections` key renders.
#:
#: ⚠️ **An explicit list, never `list(SECTIONS)`.** `capacity` is OPT-IN
#: (`projects_ai_chat.md` §13.3 rule 4), and so is `conflicts` (§13.5 rule 12). While this was `list(SECTIONS)`,
#: adding a section to the vocabulary added it to every saved report that
#: never asked for it — and capacity carries hours, which is not what a
#: weekly delivery report was saved to say.
DEFAULT_SECTIONS: tuple[str, ...] = ("finished", "throughput", "load", "stuck")


#: The sections that need ``PROJECTS_PLAN_VIEW_ORGS``.
PLAN_SECTIONS: frozenset[str] = frozenset(
    {ALL_PROJECTS, MILESTONES, DATE_MOVES, CLIENT_UPDATE})


def known_sections(organization_id: str | None) -> tuple[str, ...]:
    """The sections that this org may ask for. With ``PROJECTS_PLAN_VIEW_ORGS``
    off, the sections of the plan are unknown words, as before EM-13a."""
    if plan_view_allowed(organization_id):
        return SECTIONS
    return tuple(s for s in SECTIONS if s not in PLAN_SECTIONS)


#: What a definition means when it does not say.
#:
#: `skip_current_week` is TRUE here and FALSE on the dashboard, and the
#: difference is the whole of §9.12.8's shape. See the module header.
_DEFAULTS: dict[str, Any] = {
    "weeks": 1,
    "skip_current_week": True,
    "include_subtree": True,
    "sections": list(DEFAULT_SECTIONS),
}

#: Any scope a report can take once R5 adds people and teams.
_ANY_SCOPE: tuple[str, ...] = ("person", "team", "project", "org")


def _coming(
    key: str, name: str, question: str, scope_kinds: tuple[str, ...],
    waits_for: str,
) -> dict[str, Any]:
    """A template the gallery shows and a member cannot choose yet."""
    return {
        "key": key, "name": name, "question": question,
        "scope_kinds": list(scope_kinds), "available": False,
        "waits_for": waits_for,
    }


#: The template catalogue (`projects_reports.md` §4), in catalogue order.
#:
#: WS-27bn R2. A template is a named question with a preset of sections and a
#: period. The builder, the chat and the email read this one map. The client
#: holds NO copy of it: `GET /projects/reports/templates` serves it.
#:
#: ⚠️ **The keys are APPEND-ONLY.** A saved report keeps its template key in
#: `config.template`, and `normalise_report_config` runs on every READ. A key
#: removed here makes every list and render of such a report answer 422.
#: `test_projects_report_sections_lockstep.py` pins the set of 13.
#:
#: ⚠️ **An unavailable template carries NO sections.** It waits for a section,
#: a scope or a period that does not exist yet, and `waits_for` names it in
#: words a member reads on the gallery card (§8 names the slice). A
#: preset that named a missing section would be a save the server refuses.
#: `weekly_delivery` (T4) is live since R2, `project_status` (T5) since
#: R3a, `data_hygiene` (T13) since R3c, and `team_pulse` (T1) since R3d.
#: `my_day` (T2) and `one_on_one` (T6) are live since R5b.
#:
#: ⚠️ **`requires_subject`** (R5b) is ``"self"`` or ``"person"``. A config
#: with that template and no person subject gets 422 from
#: `normalise_report_config`, which reads the shape only. That rule runs on
#: every READ through `_report_dict`, so a stricter rule added later can 422
#: the whole list. Put a rule that needs the reader or the database in
#: `require_template_subject`, which only create, patch and preview call.
#: T11 waits for a filter on the conflict kind, because `conflicts_body`
#: takes no kinds argument.
TEMPLATES: dict[str, dict[str, Any]] = {
    t["key"]: t
    for t in (
        {
            # WS-27bn R3d. The three sections ignore the period: `pulse`
            # reads today, and the other two read their own horizons. So
            # one week with the current week kept says "now". R5b adds the
            # `team` scope.
            "key": "team_pulse", "name": "Team pulse",
            "question": "How is each person on the team today, and who needs help?",
            "scope_kinds": ["team", "project", "org"], "available": True,
            "sections": ["pulse", "conflicts", "rebalance"],
            "weeks": 1, "skip_current_week": False,
        },
        {
            # WS-27bn R5b. `pulse` on one person: the reader. Its waiting
            # items show on the reader's own row (Q6), so T2 needs no
            # `waiting` section. The subject is always the AUTHOR (R5b-1),
            # and `require_template_subject` says so on create, patch and
            # preview.
            "key": "my_day", "name": "My day",
            "question": "What do I work on today, and what waits on me?",
            "scope_kinds": ["person"], "available": True,
            "sections": ["pulse"],
            "weeks": 1, "skip_current_week": False,
            "requires_subject": "self",
        },
        _coming(
            "what_changed", "What changed",
            "What happened since I last read this?",
            _ANY_SCOPE,
            "Stored runs and the changes section",
        ),
        {
            "key": "weekly_delivery", "name": "Weekly delivery",
            "question": "What did we finish last week, and how fast?",
            "scope_kinds": ["project", "org"], "available": True,
            # Exactly DEFAULT_SECTIONS. The lockstep test pins the equality.
            "sections": ["finished", "throughput", "load", "stuck"],
            "weeks": 1, "skip_current_week": True,
        },
        {
            # WS-27bn R3a. "This week" is the running week: one week, with
            # the current week kept. The sections are in SECTIONS order.
            "key": "project_status", "name": "Project status",
            "question": "Will this project finish on time, and what blocks it?",
            "scope_kinds": ["project"], "available": True,
            "sections": ["finished", "outlook", "stuck", "conflicts"],
            "weeks": 1, "skip_current_week": False,
        },
        {
            # WS-27bn R5b. Four closed weeks on one person. §7.1 decides
            # who may open it, as for every subject.
            "key": "one_on_one", "name": "1:1 prep",
            "question": "How is this person doing over a month?",
            "scope_kinds": ["person"], "available": True,
            "sections": ["finished", "throughput", "pulse"],
            "weeks": 4, "skip_current_week": True,
            "requires_subject": "person",
        },
        _coming(
            "exceptions", "Exceptions",
            "What is wrong right now, and nothing else?",
            _ANY_SCOPE,
            "A today period, and a rule for which hygiene rows are high",
        ),
        _coming(
            "capacity_outlook", "Capacity outlook",
            "Do we have the people for the next weeks?",
            ("team", "org"),
            "The outlook section, and a forward period",
        ),
        {
            # WS-39 EM-13e. Safe to send outside the company, so its one section
            # names no person and no task. It sends nothing. While the plan view
            # is off, the card is coming soon, as the one of "All projects" is.
            "key": "stakeholder_update", "name": "Client update",
            "question": "What can I tell the client?",
            "scope_kinds": ["project"], "available": True,
            "sections": ["client_update"],
            "weeks": 2, "skip_current_week": False,
        },
        {
            # WS-39 EM-13b. The picture of the Overview as a report. The section
            # reads the state now, so one week with the current week kept says
            # "now". While the plan view is off, `list_report_templates` shows
            # the card as coming soon. The entry itself stays live, because
            # `_config_template` runs on every READ of a saved report.
            "key": "portfolio_health", "name": "All projects",
            "question": "Which projects are late, and what comes next?",
            "scope_kinds": ["org"], "available": True,
            "sections": ["all_projects"],
            "weeks": 1, "skip_current_week": False,
        },
        _coming(
            "focus_switching", "Focus and switching",
            "Who is spread over too many projects?",
            ("team", "org"),
            "A filter on the kind of conflict",
        ),
        {
            # WS-39 EM-13d. How each milestone date moved, over the last 12 weeks.
            # While the plan view is off, the card is coming soon, as the one of
            # "All projects" is.
            "key": "retrospective", "name": "Look back",
            "question": "Which dates moved, and when?",
            "scope_kinds": ["project"], "available": True,
            "sections": ["date_moves"],
            "weeks": 12, "skip_current_week": False,
        },
        {
            # WS-27bn R3c. The section reads the state now and ignores the
            # period, so one week with the current week kept says "now".
            "key": "data_hygiene", "name": "Data hygiene",
            "question": "Which tasks make every other report wrong?",
            "scope_kinds": ["project", "org"], "available": True,
            "sections": ["hygiene"],
            "weeks": 1, "skip_current_week": False,
        },
    )
}

#: A name long enough to be useful and short enough for a subject line.
#: The schedules the job can read. NULL in the table means "not scheduled",
#: which is a different thing from a word the job does not recognise.
SCHEDULES: tuple[str, ...] = ("weekly",)


def delivery_armed() -> bool:
    """Whether THIS deployment may send a report at all.

    ⚠️ The second of two locks. A member can arm a report's schedule; only the
    deployment can arm delivery, and §9.12.8 makes that the owner's: *"the
    schedule is owner-gated to arm. Build it dark, default off."*

    An exact match on `"true"`. `bool("false")` is `True`, and a flag that arms
    on the string "false" is the worst possible default for something that
    mails real people. The same rule `isReportEmailEnabled` applies on the
    other side of the seam.
    """
    return os.environ.get("PROJECT_REPORT_EMAIL_ENABLED", "") == "true"


MAX_NAME = 120


def normalise_report_config(
    raw: Any, known: tuple[str, ...] = SECTIONS,
) -> dict[str, Any]:
    """Validate a saved definition, and fill what it leaves out.

    ⚠️ **It REJECTS rather than repairs an unknown section.** The instinct is
    to drop it and carry on, and that is wrong here: a report is read by
    somebody who was not in the room when it was saved. A section that silently
    vanishes leaves them with a document that is missing a part nobody can see
    is missing. `pm_views` can shrug off an unknown key because a view is a
    live surface the author is looking at; a report is not.

    Every bound is re-checked here rather than trusted from the row, because a
    definition saved before a limit changed is still in the table.

    EM-13a. ``known`` is what a WRITE and a preview may ask for
    (:func:`known_sections`). A read takes the default, so a report that was
    saved while a flag was on still opens after the flag goes off.
    """
    config = dict(_DEFAULTS)
    if raw is None:
        return config
    if not isinstance(raw, dict):
        raise HTTPException(
            status_code=422, detail="config must be an object.",
        )

    if "sections" in raw:
        asked = raw["sections"]
        if not isinstance(asked, list) or not asked:
            raise HTTPException(
                status_code=422,
                detail="config.sections must be a non-empty list.",
            )
        unknown = [s for s in asked if s not in known]
        if unknown:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Unknown report section(s): {', '.join(map(str, unknown))}."
                    f" Known sections: {', '.join(known)}."
                ),
            )
        # Declared order, de-duplicated. See SECTIONS.
        config["sections"] = [s for s in SECTIONS if s in set(asked)]
        if CLIENT_UPDATE in asked and len(config["sections"]) > 1:
            raise HTTPException(status_code=422, detail=ALONE_REASON)

    if "weeks" in raw:
        try:
            weeks = int(raw["weeks"])
        except (TypeError, ValueError):
            raise HTTPException(
                status_code=422, detail="config.weeks must be a whole number.",
            ) from None
        if not 1 <= weeks <= MAX_WEEKS:
            raise HTTPException(
                status_code=422,
                detail=f"config.weeks must be between 1 and {MAX_WEEKS}.",
            )
        config["weeks"] = weeks

    for flag in ("skip_current_week", "include_subtree"):
        if flag in raw:
            if not isinstance(raw[flag], bool):
                raise HTTPException(
                    status_code=422, detail=f"config.{flag} must be true or false.",
                )
            config[flag] = raw[flag]

    # WS-27bn R5a. The SHAPE of the subject only. This runs on every read,
    # so it never reads the database. The directory check and §7.1's rule
    # run on create, patch, preview and render (`report_scope`). An absent
    # or null subject adds NO key, so a config saved before R5a holds
    # exactly what it held.
    config.update(_config_subject(raw, config["sections"]))

    config.update(_config_template(raw, config.get("subject")))
    # EM-13e. What a person wrote for the client. An absent text adds no key, and a
    # report of another kind keeps none.
    if CLIENT_UPDATE in config["sections"]:
        config.update(config_texts(raw))

    return config


def _config_template(
    raw: dict[str, Any], subject: dict[str, str] | None,
) -> dict[str, Any]:
    """``{"template": key}``, or ``{}`` when the config names no template.

    422 for an unknown key, a coming-soon key, and a template that needs a
    person subject and has none (WS-27bn R5b).
    """
    # WS-27bn R2. The template is an ORIGIN LABEL, and it presets nothing
    # here: a member may change the sections or the period and keep the
    # key. An absent or null template adds NO key, so a config saved with no
    # template holds exactly what R1 saved.
    template = raw.get("template")
    if template is None:
        return {}
    if not isinstance(template, str) or template not in TEMPLATES:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Unknown report template: {template!r}."
                f" Known templates: {', '.join(TEMPLATES)}."
            ),
        )
    if not TEMPLATES[template]["available"]:
        raise HTTPException(
            status_code=422,
            detail=(
                f"The template {template!r} is coming soon. It waits for:"
                f" {TEMPLATES[template]['waits_for']}."
            ),
        )
    # WS-27bn R5b. T2 and T6 are about one person. The SHAPE only: the
    # subject kind. Who that person may be needs the reader, and
    # `require_template_subject` decides it.
    needs = TEMPLATES[template].get("requires_subject")
    if needs and (subject is None or subject["kind"] != "person"):
        raise HTTPException(
            status_code=422,
            detail=(
                f"The template {template!r} is about one person."
                " Choose a person as its subject."
            ),
        )
    return {"template": template}


#: The 422 reason when a PATCH moves a T2 away from its author (R5b-1).
T2_AUTHOR_REASON = "My day is always about its author."


def require_template_subject(
    user: Any, config: dict[str, Any], *, author: str | None = None,
) -> None:
    """422 when a T2 config names the wrong person (R5b).

    ``My day`` is ALWAYS about its author. On create and preview the author
    is the caller, so the subject must be the caller, an admin included.
    On a PATCH the caller passes ``author``, the stored row's
    ``created_by``. So an admin may rename or re-period a member's T2 and it
    stays about that member (§9 Q13), and a PATCH that moves the subject
    away from the author gets 422.

    Create, patch and preview call this BEFORE the §7.1 check, so an admin
    gets this 422 and not a 200. A render does not call it: a saved row
    renders for whoever may open it. ``config`` is already normalised.
    """
    template = config.get("template")
    if not template or TEMPLATES[template].get("requires_subject") != "self":
        return
    subject = config.get("subject") or {}
    if author is not None:
        if subject.get("email") != author.strip().lower():
            raise HTTPException(
                status_code=422,
                detail=(
                    f"{T2_AUTHOR_REASON} The subject of this"
                    f" {template!r} report must stay {author.strip().lower()}."
                ),
            )
        return
    me = str(getattr(user, "email", "") or "").strip().lower()
    if subject.get("email") != me:
        raise HTTPException(
            status_code=422,
            detail=(
                f"The template {template!r} is your own day."
                " Its subject must be you."
            ),
        )


def _config_subject(
    raw: dict[str, Any], sections: list[str],
) -> dict[str, Any]:
    """``{"subject": ...}``, or ``{}`` when the config names no subject.

    The subject's shape, and 422 for a section that refuses a subject.
    """
    subject = normalise_subject(raw.get("subject"))
    if subject is None:
        return {}
    refused = [s for s in sections if s in NO_SUBJECT_SECTIONS]
    if refused:
        raise HTTPException(
            status_code=422,
            detail=f"The section {', '.join(refused)} is {NO_SUBJECT_REASON}.",
        )
    return {"subject": subject}


def _with_hidden(
    section: dict[str, Any], hidden: int, allowed: frozenset[str] | None,
) -> dict[str, Any]:
    """``section`` with ``hidden_people``, for a restricted reader only.

    WS-27bn R5a. An admin's section carries no new key, so an admin's render
    of a row with no subject is exactly what it was before R5a.
    """
    if allowed is not None:
        section["hidden_people"] = hidden
    return section


def _clean_name(raw: Any) -> str:
    name = str(raw or "").strip()
    if not name:
        raise HTTPException(status_code=422, detail="A report needs a name.")
    if len(name) > MAX_NAME:
        raise HTTPException(
            status_code=422,
            detail=f"A report name is at most {MAX_NAME} characters.",
        )
    return name


def _row_subject(config: Any) -> dict[str, str] | None:
    """The saved subject of a row, through the shape check. 422 when bad."""
    if not isinstance(config, dict):
        return None
    return normalise_subject(config.get("subject"))


#: The 403 reason of the delete rule (WS-27bn R5d, §9 Q12). The chat tool
#: ``report_delete`` prints the same words when ``can_delete`` is false.
DELETE_REFUSED = "Only the author of this report or an admin may delete it."

#: The 403 reason of the change rule (WS-27bn R5d, §9 Q13): a PATCH, a
#: recipient add or remove, and the schedule. The chat tool ``report_save``
#: prints the same words when ``can_edit`` is false.
CHANGE_REFUSED = "Only the author of this report or an admin may change it."


def _may_change(row: Any, user: Any) -> bool:
    """The author of the report, or an admin (§9 Q12 and Q13).

    ONE rule for a delete and for a change. The server decides. ⚠️ Do not
    copy it for a new act on a report. Call it.
    """
    author = (row.created_by or "").strip().lower()
    return can_read_hr_fields(user) or (bool(author) and author == actor(user).lower())


async def _visible_report(
    db: Any, vis: Any, report_id: str, user: Any, *, refusal: str | None = None,
) -> Any:
    """One report, or 404, or 403.

    The tenant is enforced by RLS on the row (migration 204), so a report from
    another organization is already invisible here. What this adds is the
    PROJECT check: a report scoped to a node the caller cannot see must not
    answer, because its name and its period describe that node.

    WS-27bn R5a. **The subject check comes second, and it answers 403 with
    the reason** (§7.1 rule 2). The list hides the same row, so the list
    and this refusal cannot disagree. A lead who leaves a team loses the
    saved reports on its members on the next request.

    ``refusal`` (WS-27bn R5d, §9 Q12 and Q13): **the author-or-admin rule
    replaces the subject check** for a delete or a change. The caller
    passes :data:`DELETE_REFUSED` or :data:`CHANGE_REFUSED`. The project
    404 still comes first. Then the author or an admin
    (``admin:members:read``) passes, and every other reader gets 403 with
    that reason. So the author changes or deletes their report when the
    subject check now refuses them, or when the stored subject has a bad
    shape.

    An id that is not a uuid names no report, so it is 404 too, as
    `load_visible_project` answers. The database would refuse the cast.
    """
    if not _PLAIN_UUID.fullmatch(report_id):
        raise HTTPException(status_code=404, detail="Report not found")
    row = await require_row(db, "pm_reports", report_id, "Report")
    if row.project_id is not None:
        await load_visible_project(db, vis, str(row.project_id))
    if refusal is not None:
        if _may_change(row, user):
            return row
        raise HTTPException(status_code=403, detail=refusal)
    subject = _row_subject(row.config)
    ok, reason = (await reader_scope(db, user, vis)).allows(subject)
    if not ok:
        raise HTTPException(status_code=403, detail=reason)
    return row


class ReportModel(BaseModel):
    """One saved report, as the wire sees it.

    ⚠️ **This model did not exist, and `_report_dict` called
    `row_to_dict(row)` with no model at all.** `row_to_dict(row, model)` has
    always taken two arguments, so EVERY call raised `TypeError` and
    `POST /projects/reports` answered 500 from the day §9.12.8 slice 1
    merged. `GET /projects/reports` looked healthy only because the list was
    empty — the first saved report would have taken it down too.

    Nothing caught it because `test_projects_reports.py` reads the module's
    SOURCE. It asserts the route exists and the SQL has the right shape; it
    never calls the route. That is the same gap that shipped
    `/analytics/stuck` broken, two features apart.
    """

    id: str
    #: NULL means the PORTFOLIO. `_report_dict` says so as `scope` rather
    #: than leaving two clients to infer it two different ways.
    project_id: str | None = None
    name: str
    config: dict[str, Any] = {}
    #: Migration 205. Both default off — a member arms the schedule, and only
    #: the deployment arms delivery.
    schedule: str | None = None
    enabled: bool = False
    last_sent_at: Any | None = None
    created_by: str | None = None
    created_at: Any | None = None
    updated_at: Any | None = None


def _report_dict(row: Any, user: Any = None) -> dict[str, Any]:
    out = row_to_dict(row, ReportModel)
    if user is not None:
        # WS-27bn R2. "Your reports" on the home screen. The SERVER decides
        # who wrote a report, from the authenticated caller, never the client.
        out["mine"] = (
            (row.created_by or "").strip().lower() == actor(user).lower()
        )
        # WS-27bn R5d. The delete and change rule, computed here as `mine`
        # is, so the chat asks before its card and never shows a card that
        # gets 403, and the UI hides an Edit it would refuse. One rule, two
        # names: each client reads the name of the act it offers.
        may = _may_change(row, user)
        out["can_delete"] = may
        out["can_edit"] = may
    out["config"] = normalise_report_config(out.get("config"))
    out["project_id"] = (
        str(row.project_id) if row.project_id is not None else None
    )
    # ⚠️ Said explicitly, never inferred from a null id by the client. Two
    # clients would infer it two ways, and one of them would call it "all".
    out["scope"] = "portfolio" if row.project_id is None else "node"
    return out


@router.get("/reports")
async def list_reports(
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Every report the caller may open, newest first.

    RLS bounds the list to one tenant. A portfolio report (``project_id``
    NULL) is always listed.

    ⚠️ **A node report is listed only when the caller can see its node**
    (H-182, closed in WS-27bn R2). `_visible_report` refuses that row with 404
    on get, patch and render. A list that still showed it gave away its name
    and its scope, so the list told a reader more than the rest of the API.
    The clause is `Visibility.project_clause`, the one that
    `load_visible_project` uses, so the list and the 404 cannot disagree.

    Each row carries ``mine`` (WS-27bn R2): true when the caller wrote it.

    WS-27bn R5a. **A report whose subject the caller may not report on is
    not listed** (§7.1). ⚠️ A row whose subject fails the shape check is
    left out too, and never answers 422 for the whole list: one bad row
    must not hide every good one.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        rows = (
            await db.execute(
                text(
                    "SELECT * FROM pm_reports"
                    " WHERE project_id IS NULL"
                    f" OR {vis.project_clause('project_id')}"
                    " ORDER BY created_at DESC LIMIT 200"
                ),
                vis.params,
            )
        ).fetchall()
        scope = await reader_scope(db, user, vis)
        listed = []
        for r in rows:
            # ⚠️ The whole per-row normalise is inside the try (R5b-1). A
            # stored T2 with no subject passes `_row_subject` and then gets
            # 422 from `normalise_report_config` in `_report_dict`. Outside
            # the try, that one row made the whole list answer 422.
            try:
                subject = _row_subject(r.config)
                if not scope.allows(subject)[0]:
                    continue
                listed.append(_report_dict(r, user))
            except HTTPException:
                continue
        return {"reports": listed}


@router.get("/reports/templates")
async def list_report_templates(
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The template catalogue, in catalogue order (WS-27bn R2).

    ⚠️ **Declared ABOVE ``GET /reports/{report_id}``.** FastAPI matches in
    registration order, and the id route would capture "templates" as an id.
    `test_projects_report_templates.py` calls this path through the app
    router to prove it.

    It opens no session: the catalogue is code. EM-13a: with
    ``PROJECTS_PLAN_VIEW_ORGS`` on, a NEW project status report asks for the
    plan. A saved report keeps the sections that it holds, and the render puts
    the four sections of ``TEMPLATES`` in place of the plan for a project with
    no milestone. EM-13b: with the flag off, "All projects" is coming soon,
    because a new report could not hold its one section. EM-13d: "Look back" too,
    and EM-13e: "Client update".
    """
    templates = copy.deepcopy(TEMPLATES)
    if plan_view_allowed(getattr(user, "organization_id", None)):
        templates[STATUS_TEMPLATE]["sections"] = [MILESTONES]
    else:
        for key in (ALL_PROJECTS_TEMPLATE, LOOK_BACK_TEMPLATE, CLIENT_TEMPLATE):
            card = templates[key]
            templates[key] = _coming(
                card["key"], card["name"], card["question"],
                tuple(card["scope_kinds"]), "Milestones in your organization",
            )
    return {"templates": list(templates.values())}


@router.get("/reports/subjects")
async def list_report_subjects(
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The people and the teams the caller may report on (WS-27bn R5a).

    The builder's picker reads this, so it lists what `may_report_on`
    allows and never shows a subject that the render then refuses (§7.1
    rule 1). An admin gets every active person and every team. A lead gets
    themselves, the teams they lead and the members of those teams. Any
    other member gets themselves.

    ⚠️ **Declared ABOVE ``GET /reports/{report_id}``**, as the templates
    route is, or the id route would capture "subjects" as an id.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        return await subject_choices(db, user, vis)


@router.post("/reports", status_code=201)
async def create_report(
    payload: dict[str, Any],
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Save a definition.

    ``project_id`` may be absent or null, which is the PORTFOLIO — the scope a
    weekly report most often wants.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        project_id = payload.get("project_id")
        if project_id is not None:
            # Seeing the node is required to report on it.
            await load_visible_project(db, vis, str(project_id))
        config = normalise_report_config(
            payload.get("config"), known_sections(vis.organization_id),
        )
        # WS-27bn R5b. T2's subject is the reader, before §7.1.
        require_template_subject(user, config)
        # WS-27bn R5a. The directory (422), then §7.1's rule (403).
        await require_subject(db, user, vis, config.get("subject"))

        row = await insert_row(
            db,
            "pm_reports",
            {
                "project_id": str(project_id) if project_id else None,
                # ⚠️ Set HERE, not left to the trigger. The trigger reads the
                # tenant off the parent project, and a portfolio report has no
                # parent — the same path a root project takes (migration 204).
                "organization_id": vis.organization_id,
                "name": _clean_name(payload.get("name")),
                "config": config,
                "created_by": actor(user),
            },
        )
        return _report_dict(row, user)


@router.get("/reports/{report_id}")
async def get_report(
    report_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        return _report_dict(await _visible_report(db, vis, report_id, user), user)


def _known_for_edit(vis: Any, stored: Any) -> tuple[str, ...]:
    """EM-13a. An edit may keep a section that the saved report already has."""
    kept = (stored.config or {}).get("sections") or []
    return SECTIONS if PLAN_SECTIONS & set(kept) else known_sections(vis.organization_id)


@router.patch("/reports/{report_id}")
async def update_report(
    report_id: str,
    payload: dict[str, Any],
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Rename a report, or change what it asks.

    ⚠️ ``config`` is REPLACED, never merged. A merge would let a half-sent
    payload leave a definition in a state nobody chose — the sections from one
    edit and the period from another — and the author would not see it until
    the next render.

    WS-27bn R5d (§9 Q13): only the author or an admin may change a report.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        stored = await _visible_report(
            db, vis, report_id, user, refusal=CHANGE_REFUSED,
        )

        values: dict[str, Any] = {}
        if "name" in payload:
            values["name"] = _clean_name(payload["name"])
        if "config" in payload:
            values["config"] = normalise_report_config(
                payload["config"], _known_for_edit(vis, stored),
            )
            # WS-27bn R5b. T2's subject is its AUTHOR, before §7.1. An
            # admin who edits a member's T2 keeps it about the member.
            author = stored.created_by or ""
            require_template_subject(user, values["config"], author=author)
            # WS-27bn R5a. The NEW subject passes the same two checks.
            await require_subject(
                db, user, vis, values["config"].get("subject"),
            )
            # EM-13e. A schedule that is on would send the client update.
            if stored.enabled and CLIENT_UPDATE in values["config"]["sections"]:
                raise HTTPException(status_code=422, detail=NO_SCHEDULE_REASON)
        if not values:
            raise HTTPException(
                status_code=422, detail="Nothing to change.",
            )
        # ⚠️ No `updated_at` here. `update_row` already appends
        # `updated_at = now()`, and a second assignment made Postgres refuse
        # every PATCH ("multiple assignments to same column"). Found by the
        # WS-27bn R1 real-DB test. A fake database accepted it.
        row = await update_row(db, "pm_reports", report_id, values)
        return _report_dict(row, user)


@router.delete("/reports/{report_id}", status_code=204)
async def delete_report(
    report_id: str,
    user: UserContext = Depends(get_current_user),
) -> None:
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        await _visible_report(db, vis, report_id, user, refusal=DELETE_REFUSED)
        await db.execute(
            text("DELETE FROM pm_reports WHERE id = CAST(:i AS uuid)"),
            {"i": report_id},
        )


async def render_body(  # noqa: C901 - one branch for each section, which the lockstep test reads
    db: Any,
    vis: Any,
    user: UserContext,
    *,
    project_id: str | None,
    config: dict[str, Any],
    kpis: bool = False,
) -> dict[str, Any]:
    """The period and the sections of one report config, computed NOW.

    WS-27bn RA-2. ``kpis`` adds the ``kpis`` key: the figures of the
    Overview's KPI strip that no section holds (`analytics_agents.kpis_body`).
    Only the Overview asks for it, through the preview. A saved report, the
    email and the chat render no strip, so they run none of its queries.

    WS-27bn R1. **The one render function** (`projects_reports.md` §8a). The
    saved-report render and the unsaved preview both call it, and a later
    schedule, chat tool or workflow step calls it too. A second render path
    is a defect: two paths give two answers for one config.

    ``config`` is already normalised by `normalise_report_config`. The
    caller has already checked that ``project_id`` is visible. ``user``
    decides the HR tier, so the reader's grant decides it, as before.

    WS-27bn R5a. **The subject and the reader are decided HERE**, so every
    path that renders passes §7.1. A subject is checked against the
    directory (422) and the rule (403), and a team expands to its active
    members now. Each section narrows its scope to the tasks that those
    people hold. Then the row filter keeps the people the READER may
    report on, in `load`, `capacity`, `pulse` and the rows about one
    person in `conflicts`. ``hidden_people`` counts what it removed, and
    only a restricted reader receives the key, so an admin's render of a
    row with no subject is exactly what it was.
    """
    subject_people = await resolve_subject(
        db, user, vis, config.get("subject"),
    )
    allowed = (await reader_scope(db, user, vis)).people_filter
    scope_sql = await scope_clause(
        db, vis, project_id, bool(config["include_subtree"]),
    )
    scope_sql = with_subject(scope_sql, subject_people)
    # The history predicate, matching `throughput` and `finished`:
    # deliberately WITHOUT `archived_at IS NULL`, because a report
    # describes the past and an archive sweep must not empty it.
    past_where = (
        f"{scope_sql}"
        f" AND ({task_visibility_clause(vis, 't')})"
        f" AND ({triage_exclusion_clause('t')})"
    )
    # The open-work predicate, matching `load` and `stuck`.
    #
    # ⚠️ **D-PM-32(b) lands HERE and not on `past_where`, and the split is
    # the point.** A stopped project's outstanding work leaves the report,
    # because nobody is going to do it. What it already FINISHED stays,
    # for the reason the comment above gives about archiving: a report
    # describes the past, and stopping a project in September must not
    # empty July. Putting the clause on `past_where` would rewrite every
    # week we have already sent.
    open_where = (
        f"{past_where}"
        f" AND t.archived_at IS NULL"
        f" AND ({reportable_with_ancestors_clause('t')})"
        f" AND s.category <> ALL(CAST(:closed AS text[]))"
    )
    params: dict[str, Any] = {
        **vis.params,
        **scope_params(project_id),
        "reportable_states": sorted(REPORTABLE_STATUSES),
        "weeks": int(config["weeks"]),
        "closing": sorted(CLOSING_CATEGORIES),
        "closed": sorted(CLOSING_CATEGORIES),
        "done_cat": COMPLETED_CATEGORY,
        "started_cat": STARTED_CATEGORY,
        **subject_params(subject_people),
    }
    skip = bool(config["skip_current_week"])

    window = (
        await db.execute(
            text(finished_period_sql(skip_current_week=skip)),
            {"weeks": int(config["weeks"])},
        )
    ).one()

    sections: dict[str, Any] = {}
    # WS-27bn RA-1. `finished` and `throughput` read ONE split: the same
    # predicate, binds and window, so the render runs the query once.
    actor_split: dict[str, int] | None = None
    # EM-13a. The plan is read first, because a project with no milestone keeps
    # the project status report of before.
    asked, plan = config["sections"], []
    plan_only = {ALL_PROJECTS, DATE_MOVES}
    if plan_only & set(asked) and not plan_view_allowed(vis.organization_id):
        # EM-13b, EM-13d. The flag went off after the save. The rest of the report
        # stands, and a report of such a section alone draws the classic ones.
        asked = [s for s in asked if s not in plan_only] or list(
            TEMPLATES[STATUS_TEMPLATE]["sections"])
    # EM-13e. `client_update` stays with the flag off, and says nothing of the plan.
    # The classic parts name people, so they never stand in for it.
    if {MILESTONES, DATE_MOVES, CLIENT_UPDATE} & set(asked):
        plan = await load_plan(
            db, vis, project_id, bool(config["include_subtree"]),
        )
        asked = stand_in(
            asked, config.get("template"), plan,
            TEMPLATES[STATUS_TEMPLATE]["sections"], SECTIONS,
            plan_view_allowed(vis.organization_id),
        )
    for name in asked:
        if name in ("finished", "throughput") and actor_split is None:
            actor_split = await actor_split_body(
                db, past_where, params, skip_current_week=skip,
            )
        if name == "all_projects":
            sections[name] = await all_projects_body(
                db, vis, project_id=project_id,
                include_subtree=bool(config["include_subtree"]),
            )
        elif name == "date_moves":
            sections[name] = await date_moves_body(
                db, vis, plan, project_id=project_id, weeks=int(config["weeks"]),
                period=(window.period_start, window.period_end), skip_current_week=skip,
            )
        elif name == "client_update":
            sections[name] = await client_update_body(
                db, vis, plan, project_id=project_id, weeks=int(config["weeks"]),
                period=(window.period_start, window.period_end), skip_current_week=skip,
                note=config.get("client_note", ""), ask=config.get("client_ask", ""),
            )
        elif name == "milestones":
            sections[name] = await milestones_body(
                db, vis, plan, project_id=project_id, scope_sql=scope_sql,
                params=params, period=(window.period_start, window.period_end),
                skip_current_week=skip,
            )
        elif name == "finished":
            rows = (
                await db.execute(
                    text(finished_sql(past_where, skip_current_week=skip)),
                    params,
                )
            ).fetchall()
            totals = (
                await db.execute(
                    text(
                        cycle_summary_sql(past_where, skip_current_week=skip)
                    ),
                    params,
                )
            ).one()
            sections[name] = {
                "projects": [
                    {
                        "project_id": str(r.project_id),
                        "name": r.name,
                        "completed": int(r.completed),
                        "cancelled": int(r.cancelled),
                        # WS-27bn R2b. Passed through from `finished_sql`,
                        # which already selects it. The panel's tooltip
                        # reads it. No query and no arithmetic is added.
                        "median_hours": _hours(r.median_hours),
                    }
                    for r in rows
                ],
                "total_completed": int(totals.completed or 0),
                "total_cancelled": int(totals.cancelled or 0),
                # WS-27bn RA-1. Who finished `total_completed`, by label.
                "actor_split": dict(actor_split or {}),
                # WS-27bn RA-2. "Who did the work": the sentence, each week
                # by label, and each agent under its member, for the reader.
                "actor_summary": finished_summary(actor_split or {}),
                **await finished_actor_body(
                    db, past_where, params, skip_current_week=skip, allowed=allowed,
                ),
            }
        elif name == "throughput":
            # ⚠️ `weekly_sql` has no `skip_current_week` arm, and that is
            # correct: a trend wants every week including the running one,
            # and the summary beside it already answers the closed period.
            series = (
                await db.execute(text(weekly_sql(past_where)), params)
            ).fetchall()
            totals = (
                await db.execute(
                    text(
                        cycle_summary_sql(past_where, skip_current_week=skip)
                    ),
                    params,
                )
            ).one()
            sections[name] = {
                # WS-27bn R5f. Each week carries the route's figures, so the
                # panel draws the weekly hover and the Finished cell.
                "series": [
                    {
                        "week_start": w.week.date().isoformat(),
                        "completed": int(w.completed or 0),
                        "cancelled": int(w.cancelled or 0),
                        "measured": int(w.measured or 0),
                        "no_start": int(w.no_start or 0),
                        "median_hours": _hours(w.median_hours),
                        "p90_hours": _hours(w.p90_hours),
                    }
                    for w in series
                ],
                "completed": int(totals.completed or 0),
                "median_hours": _hours(totals.median_hours),
                "measured": int(totals.measured or 0),
                # WS-27bn R2b. Passed through from `_CYCLE_MEASURES`, which
                # the summary row already selects. The panel draws them
                # beside the median, as the Analytics panel does.
                "p90_hours": _hours(totals.p90_hours),
                "no_start": int(totals.no_start or 0),
                "cancelled": int(totals.cancelled or 0),
                # WS-27bn RA-1. Who finished `completed`, over the same window.
                "actor_split": dict(actor_split or {}),
                # WS-27bn RA-2. The median and the p90 of people and of
                # agents, and the sentence that says them.
                **await throughput_actor_body(
                    db, past_where, params, skip_current_week=skip,
                ),
            }
        elif name == "load":
            # WS-27bn R5a. The Load route's OWN body, imported, as
            # `capacity` does, and the route's own row filter. So the panel
            # and the report are one computation for one reader.
            found = await load_body(
                db, vis,
                project_id=project_id,
                include_subtree=bool(config["include_subtree"]),
                subject_people=subject_people,
            )
            people, hidden = filter_person_rows(found["people"], allowed)
            section = {
                "people": [
                    {
                        "assignee": p["assignee"],
                        "open_tasks": p["open_tasks"],
                        "overdue": p["overdue"],
                        # WS-27bn R2b. The other two buckets `load_sql`
                        # already selects, so the panel draws the stacked
                        # bar the Analytics app draws.
                        "due_next_7d": p["due_next_7d"],
                        "later": p["later"],
                        # WS-27bn R5f. The estimate of each plate, so the
                        # panel draws the effort line of the Load route.
                        "est_mins": p["est_mins"],
                        "estimated": p["estimated"],
                    }
                    for p in people[:MAX_PEOPLE]
                ],
                "total_tasks": found["total_tasks"],
                "people_total": found["people_total"],
                "effort": found["effort"],
                # WS-27bn RA-1. Who holds the open tasks now.
                "holder_split": found["holder_split"],
                # WS-27bn RA-6. The open tasks with no assignee and no open
                # run, and whether they lead the open work (§6.8 B).
                "needs_owner": found["needs_owner"],
            }
            sections[name] = _with_hidden(section, hidden, allowed)
        elif name == "outlook":
            # WS-27bn R3a. The outlook route's OWN body, imported, as
            # `capacity` does. The panel and the report are one computation.
            #
            # ⚠️ **No `weeks=` here, on purpose.** The forecast reads
            # FORECAST_WEEKS of history, whatever period the report names.
            # `config["weeks"]` of 1 would clamp to 2 and change the forecast,
            # so the report and the Analytics panel would disagree. The
            # outlook covers the report's scope only. A forecast for each
            # child project waits for the T10 slice.
            #
            # WS-27bm S11. Leave reduces the hours only for a READER who
            # holds `admin:members:read`, as in `capacity` below
            # (`projects_ai_chat.md` §17.3 rule 5).
            sections[name] = await outlook_body(
                db, vis,
                hr_visible=can_read_hr_fields(user),
                project_id=project_id,
                include_subtree=bool(config["include_subtree"]),
            )
        elif name == "capacity":
            # WS-27bm S7a. The capacity route's OWN body, imported: the
            # panel and the report are one computation. The HR tier is the
            # READER's grant, as every other number here is the reader's.
            cap = await capacity_body(
                db, vis,
                hr_visible=can_read_hr_fields(user),
                project_id=project_id,
                include_subtree=bool(config["include_subtree"]),
                subject_people=subject_people,
            )
            # WS-27bn R5a. The row filter runs HERE, after the body, as in
            # the route. `people_total` still counts every person.
            rows, hidden = filter_person_rows(cap["rows"], allowed)
            named = [r for r in rows if r["kind"] != "unassigned"]
            nobody = [r for r in rows if r["kind"] == "unassigned"]
            sections[name] = _with_hidden({
                # WS-27bn R5f. Every row, as the capacity route sends them,
                # so Overview shows what the Analytics app showed. The email
                # and the download cut their own lists (`MAX_EMAIL_ROWS`).
                "people": named + nobody,
                "people_total": cap["people_total"],
                "total_tasks": cap["total_tasks"],
                "hr_visible": cap["hr_visible"],
                "horizon_days": cap["horizon_days"],
                "windows": cap["windows"],
            }, hidden, allowed)
        elif name == "conflicts":
            # WS-27bm S7c. The conflicts route's OWN body, imported, as
            # `capacity` does. The HR kinds follow the READER's grant.
            found = await conflicts_body(
                db, vis,
                hr_visible=can_read_hr_fields(user),
                project_id=project_id,
                include_subtree=bool(config["include_subtree"]),
                subject_people=subject_people,
            )
            # WS-27bn R5a. The rows about one person follow the reader.
            # A dependency row keeps its holders.
            rows, hidden = filter_conflict_rows(found["rows"], allowed)
            sections[name] = _with_hidden({
                # WS-27bn R5f. Every row, as the conflicts route sends them.
                # The email and the download cut their own lists.
                "rows": rows,
                "total": found["total"],
                "by_kind": found["by_kind"],
                "hr_visible": found["hr_visible"],
                "horizon_days": found["horizon_days"],
                "window": found["window"],
            }, hidden, allowed)
        elif name == "rebalance":
            # WS-27bn R3b. The rebalance route's OWN body, imported, as
            # `conflicts` does. The HR gate is the READER's grant: without
            # `admin:members:read` the body has no `at_risk` and no
            # `pickups` key, so a reader who may not see skills sees none.
            #
            # ⚠️ **No `config["weeks"]` here, on purpose.** Rebalancing
            # reads its own 14-day horizon (`HORIZON_DAYS`), which is a
            # window ahead of today. The report period is a window behind
            # it, so passing the period would change which tasks are at
            # risk, and the report and the route would disagree.
            found = await rebalance_body(
                db, vis,
                hr_visible=can_read_hr_fields(user),
                project_id=project_id,
                include_subtree=bool(config["include_subtree"]),
                subject_people=subject_people,
            )
            # A copy of the body. `at_risk` stays as the route serves it,
            # because the join already caps it at eight tasks.
            section = dict(found)
            if "pickups" in found:
                # Capped like `load`. `pickups_total` counts every idle
                # person with a match, so a reader sees what the cap cut.
                section["pickups"] = found["pickups"][:MAX_PEOPLE]
                section["pickups_total"] = len(found["pickups"])
            sections[name] = section
        elif name == "pulse":
            # WS-27bn R3d. `pulse_body`, imported, as `hygiene` does. The
            # reader decides the HR half of each card and which cards the
            # body carries (edits E4 and E5), so the READER goes in.
            #
            # ⚠️ **No period here, on purpose.** The section reads one UTC
            # day, today.
            sections[name] = await pulse_body(
                db, vis, user,
                project_id=project_id,
                include_subtree=bool(config["include_subtree"]),
                subject_people=subject_people,
            )
        elif name == "hygiene":
            # WS-27bn R3c. `hygiene_body`, imported, as `outlook` does. Its
            # open-work predicate is Load's, bound from the reader's own
            # visibility, so every count is the reader's.
            #
            # ⚠️ **No period here, on purpose.** The section reads the
            # state now. A missing due date last week is not a question a
            # member can act on.
            sections[name] = await hygiene_body(
                db, vis,
                project_id=project_id,
                include_subtree=bool(config["include_subtree"]),
            )
        elif name == "waiting":
            # WS-27bn RA-3. `waiting_body`, imported, as `hygiene` does. The
            # three lists read the state now, through Load's open-work
            # predicate. The answer time reads the report period, so the
            # period goes in, as it does for `finished`.
            sections[name] = await waiting_body(
                db, vis,
                project_id=project_id,
                include_subtree=bool(config["include_subtree"]),
                weeks=int(config["weeks"]),
                skip_current_week=skip,
            )
        elif name == "agent_runs":
            # WS-27bn RA-4. `agent_runs_body`, imported, as `waiting` does.
            #
            # ⚠️ **No period here, on purpose.** The outcomes and the sizes
            # read their own window of 14 days, as the merge rate of RA-2
            # does, and the silent runs read the state now. A report of one
            # week would else show a success rate of one week, and the KPI
            # strip beside it would read 14 days.
            sections[name] = await agent_runs_body(
                db, vis,
                project_id=project_id,
                include_subtree=bool(config["include_subtree"]),
            )
        elif name == "quality":
            # WS-27bn RA-5. `quality_body`, imported, as `agent_runs` does.
            #
            # ⚠️ **No period here, on purpose.** The pull requests and the
            # rework read their own 14 days back from now, as the merge rate
            # of RA-2 does, so this panel and the KPI strip agree.
            sections[name] = await quality_body(
                db, vis,
                project_id=project_id,
                include_subtree=bool(config["include_subtree"]),
            )
        elif name == "stuck":
            # What is overdue, by project, and (WS-27bn R3a) how long open
            # work has sat untouched, in the route's four bands.
            #
            # ⚠️ The builders are ANALYTICS', imported. A count written
            # here would be the second set of numbers §9.12.8 forbids.
            # `open_where` above is the `stuck` route's predicate, so the
            # bands equal `/analytics/stuck` for the same scope and reader.
            band_sql, band_params = stale_bands_sql(open_where)
            stale_row = (
                await db.execute(text(band_sql), {**params, **band_params})
            ).fetchone()
            overdue = (
                await db.execute(
                    text(overdue_by_project_sql(open_where)),
                    {**params, "day_start": await reader_day_start(db, vis.email)},
                )
            ).fetchall()
            # WS-27bn R5f. The route's blocked list, from the one helper.
            blocked_total, blocked = await blocked_body(
                db, vis, open_where, params,
            )
            sections[name] = {
                "overdue": [
                    {
                        "project_id": str(o.project_id),
                        "name": o.name,
                        "overdue": int(o.overdue),
                    }
                    for o in overdue
                ],
                "overdue_total": sum(int(o.overdue) for o in overdue),
                # The route's own shape: a list of {band, n}, in STALE_BANDS
                # order. The panel then draws its band chart in a report.
                "stale": [
                    {"band": band, "n": int(getattr(stale_row, band, 0) or 0)}
                    for band, _, _ in STALE_BANDS
                ],
                "blocked_total": blocked_total,
                "blocked": blocked,
            }

    return {
        # ⚠️ From the SERVER. A client that derives the window from its own
        # clock disagrees across a timezone, and two copies of one report
        # then name different weeks.
        "period_start": window.period_start.isoformat(),
        "period_end": window.period_end.isoformat(),
        "sections": sections,
        # WS-27bn RA-2. The same predicates, binds and reader as the
        # sections above, so a tile and a panel describe the same tasks.
        **({
            "kpis": await kpis_body(
                db, past_where=past_where, open_where=open_where, params=params,
                skip_current_week=skip, allowed=allowed,
            ),
        } if kpis else {}),
    }


@router.get("/reports/{report_id}/render")
async def render_report(
    report_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The report's body, computed NOW from §9.12.7's own SQL.

    ⚠️ **Every number here comes from the analytics module's query builders,
    imported rather than rewritten.** That is the rule §9.12.8 states as its
    reason for existing: a report with its own queries would be a second set of
    numbers, and the dashboard and the report would disagree about one period
    while each looked right on its own.

    ⚠️ **Visibility is the CALLER's, not the author's.** A report saved by
    somebody who can see everything must not become a way to read what the
    reader cannot. So the clause is rebuilt per request from the caller's own
    grants, and two people opening one report legitimately see two different
    numbers. That is the correct answer, and the alternative is a disclosure
    channel with a name and a schedule.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        row = await _visible_report(db, vis, report_id, user)
        config = normalise_report_config(row.config)

        project_id = str(row.project_id) if row.project_id is not None else None
        body = await render_body(
            db, vis, user, project_id=project_id, config=config,
        )
        return {"report": _report_dict(row, user), **body}


#: The name a preview shows while the builder's name field is still empty.
PREVIEW_NAME = "Untitled report"


@router.post("/reports/preview")
async def preview_report(
    payload: dict[str, Any],
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Render a config that is NOT saved, and write no row (WS-27bn R1).

    The builder calls this on each change, so a member sees what a report
    says before they save it. It takes ``{project_id?, name?, config}``.

    ⚠️ **It validates exactly as create does.** The config goes through
    `normalise_report_config`, and a ``project_id`` goes through
    `load_visible_project`. A preview that accepted what a save refuses
    would show a member a report that they cannot keep.

    ⚠️ **It writes nothing**, so the chat manifest lists it in
    ``READ_ONLY_POSTS``. The ``report`` in the answer is a stub with no
    ``id``, because no row exists.

    EM-13a. An edit sends ``report_id``, so the preview accepts a section that
    the saved report already has, as the PATCH does (:func:`_known_for_edit`).
    """
    known = known_sections(getattr(user, "organization_id", None))
    if payload.get("report_id") and MILESTONES not in known:
        async with _tenant_session() as db:
            vis = await resolve_visibility(db, user)
            known = _known_for_edit(vis, await _visible_report(
                db, vis, str(payload["report_id"]), user, refusal=CHANGE_REFUSED,
            ))
    config = normalise_report_config(payload.get("config"), known)
    # WS-27bn R5b. T2's subject is the reader, before the §7.1 check that
    # `render_body` runs.
    require_template_subject(user, config)
    raw_name = payload.get("name")
    name = (
        _clean_name(raw_name) if str(raw_name or "").strip() else PREVIEW_NAME
    )
    raw_project = payload.get("project_id")
    project_id = str(raw_project) if raw_project else None
    # WS-27bn RA-2. The Overview asks for its KPI strip. Only a literal true
    # asks: the key changes which figures come back, never whose.
    kpis = payload.get("kpis") is True

    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        if project_id is not None:
            # The same refusal as create: seeing the node is required.
            await load_visible_project(db, vis, project_id)
        body = await render_body(
            db, vis, user, project_id=project_id, config=config, kpis=kpis,
        )
        return {
            "report": {
                "id": None,
                "project_id": project_id,
                "name": name,
                "config": config,
                "scope": "portfolio" if project_id is None else "node",
            },
            **body,
        }


# ── Who a report goes to — §9.12.8 slice 3 ──────────────────────────────────
#
# ⚠️ **Two rulings, delegated by the owner on 2026-09-17, and they answer each
# other.**
#
# **A recipient is an address we ALREADY mail, never free text.** A free-text
# field turns an internal analytics tool into an open mail relay: anybody who
# can save a report could send company delivery figures to any address on the
# internet, on a timer, from our one verified sender. That is an exfiltration
# path, and a reputation risk to the only sending domain we have.
#
# **Any member may add any member, and the reason is not politeness.** The send
# renders ONCE PER RECIPIENT, with that recipient's own visibility —
# `render_report` already resolves visibility from the caller rather than the
# author, and the job keeps that property by rendering per address rather than
# once. So adding somebody to a report can never show them more than they could
# already see by opening the app. A permission check on "may I add you" would
# guard a door onto the room the person is already standing in.
#
# ⚠️ That is about WHO may be added. WHO may change the list is narrower since
# WS-27bn R5d (§9 Q13): the author of the report or an admin, as for a PATCH
# and the schedule. `_may_change` holds that rule.


async def _known_member(db: Any, email: str) -> bool:
    """Is this address one the directory already knows?

    `app_user` is under FORCE RLS (`app_user_tenant_isolation`), and this
    runs in the tenant session, so a match means "somebody in THIS
    organization signs in with this address". An outside address, or a user
    of another organization, gets no row and the route answers 422.
    """
    row = (await db.execute(
        text("SELECT 1 FROM app_user WHERE lower(email) = :e LIMIT 1"),
        {"e": email},
    )).fetchone()
    return row is not None


@router.get("/reports/{report_id}/recipients")
async def list_recipients(
    report_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        await _visible_report(db, vis, report_id, user)
        rows = (await db.execute(
            text(
                "SELECT recipient, created_by, created_at"
                "  FROM pm_report_recipients"
                " WHERE report_id = CAST(:r AS uuid)"
                " ORDER BY recipient"
            ),
            {"r": report_id},
        )).fetchall()
        return {
            "report_id": report_id,
            "recipients": [
                {
                    "recipient": r.recipient,
                    "added_by": r.created_by,
                    "added_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in rows
            ],
        }


@router.post("/reports/{report_id}/recipients", status_code=201)
async def add_recipient(
    report_id: str,
    payload: dict[str, Any],
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Add one address to a report's audience.

    Idempotent: adding twice is adding. The UNIQUE constraint carries that, so
    this does not read first and then write — two requests racing would both
    pass the read.
    """
    email = str(payload.get("recipient") or "").strip().lower()
    if not email or "@" not in email:
        raise HTTPException(
            status_code=422, detail="A recipient must be an email address.",
        )
    if email.startswith("agent:"):
        # The CHECK refuses it too. Answering here names the actual mistake
        # instead of surfacing a constraint violation as a 500.
        raise HTTPException(
            status_code=422,
            detail="A report goes to a person, never to an agent.",
        )

    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        # WS-27bn R5d (§9 Q13). The audience is part of the report.
        await _visible_report(db, vis, report_id, user, refusal=CHANGE_REFUSED)

        if not await _known_member(db, email):
            raise HTTPException(
                status_code=422,
                detail=(
                    f"{email} is not an address this directory knows. A report"
                    " goes to people who already sign in — see the note on"
                    " free text in the route module."
                ),
            )

        await db.execute(
            text(
                "INSERT INTO pm_report_recipients"
                " (report_id, recipient, created_by)"
                " VALUES (CAST(:r AS uuid), :e, :by)"
                " ON CONFLICT (report_id, recipient) DO NOTHING"
            ),
            {"r": report_id, "e": email, "by": actor(user)},
        )
        return {"report_id": report_id, "recipient": email}


@router.delete("/reports/{report_id}/recipients/{email}", status_code=204)
async def remove_recipient(
    report_id: str,
    email: str,
    user: UserContext = Depends(get_current_user),
) -> None:
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        await _visible_report(db, vis, report_id, user, refusal=CHANGE_REFUSED)
        await db.execute(
            text(
                "DELETE FROM pm_report_recipients"
                " WHERE report_id = CAST(:r AS uuid) AND recipient = :e"
            ),
            {"r": report_id, "e": email.strip().lower()},
        )


@router.patch("/reports/{report_id}/schedule")
async def set_schedule(
    report_id: str,
    payload: dict[str, Any],
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Arm or disarm a report's schedule.

    ⚠️ **This flips a ROW, and the row is not what sends.** Nothing leaves the
    building until `PROJECT_REPORT_EMAIL_ENABLED` is also true on the
    deployment, and that is an owner act (§9.12.8: *"the schedule is owner-gated
    to arm. Build it dark, default off."*). Two locks, and a member holds one.

    A report with no recipients cannot be enabled. Arming a send to nobody
    looks armed on every screen and delivers nothing, which is the failure this
    whole feature is written to avoid.
    """
    enabled = payload.get("enabled")
    if not isinstance(enabled, bool):
        raise HTTPException(
            status_code=422, detail="enabled must be true or false.",
        )
    schedule = payload.get("schedule", "weekly" if enabled else None)
    if schedule is not None and schedule not in SCHEDULES:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown schedule. Known: {', '.join(SCHEDULES)}.",
        )

    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        row = await _visible_report(db, vis, report_id, user, refusal=CHANGE_REFUSED)

        if enabled:
            if CLIENT_UPDATE in normalise_report_config(row.config)["sections"]:
                raise HTTPException(status_code=422, detail=NO_SCHEDULE_REASON)
            count = int((await db.execute(
                text(
                    "SELECT count(*) FROM pm_report_recipients"
                    " WHERE report_id = CAST(:r AS uuid)"
                ),
                {"r": report_id},
            )).scalar() or 0)
            if count == 0:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        "Add at least one recipient before you turn this on."
                        " A schedule with no audience reads as armed and"
                        " delivers nothing."
                    ),
                )

        # ⚠️ No `updated_at` here, for the reason `update_report` gives.
        # `update_row` already appends `updated_at = now()`, and a second
        # assignment made Postgres refuse every call ("multiple assignments
        # to same column"). H-183. Fence: test_projects_report_schedule.py.
        row = await update_row(
            db,
            "pm_reports",
            report_id,
            {
                "enabled": enabled,
                "schedule": schedule if enabled else None,
            },
        )
        return {
            # The caller goes in, so this answer carries `mine` as
            # `PATCH /reports/{id}` does. One report, one shape.
            **_report_dict(row, user),
            # ⚠️ Read from the environment, never hardcoded. A member who
            # just turned this on would otherwise believe mail is going out.
            # A literal `False` here would become a lie the moment somebody
            # arms the deployment, and nobody would think to change it.
            "delivery_armed_on_this_deployment": delivery_armed(),
        }
