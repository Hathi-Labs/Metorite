"""Projects · agent runs on a task, after Plane (WS-55 EA-12a).

Spec: ``project-docs/specs/external_agent_access.md`` §12.1 (D-EA-10, the
decisions EA12-1 to EA12-13) and row EA-12a of §15.

    GET  /projects/tasks/{task_id}/agent-runs     → {rows}
    POST /projects/tasks/{task_id}/agent-runs     → {run, created}
    GET  /projects/agent-runs                     → {rows, next_cursor}
    GET  /projects/agent-runs/{run_id}            → {run, activities, cursor}
    POST /projects/agent-runs/{run_id}/activities → {activity, run, created}
    POST /projects/agent-runs/{run_id}/finish     → {run, activity}
    POST /projects/agent-runs/{run_id}/release    → {run, released}   (EA-14a)
    POST /projects/agents/sessions/{node_id}/release
                                                  → {released, skipped, waiting}
                                                                      (SW-62 item 4)
    POST /projects/agent-runs/{run_id}/resume     → {run, activity, resumed, created}
                                                                      (SW-11a)
    POST /projects/tasks/{task_id}/archive-request    → {activity, run, created}
    POST /projects/agent-runs/{run_id}/archive-approval
                                                  → {activity, run, created, archived}
    POST /projects/agent-runs/{run_id}/outside-decision
                                                  → {activity, run, created}  (MCP-G15)
    POST /projects/agent-runs/{run_id}/children   → {run, created, ended}
                                                          (SW-39, SW-114)
        ``run_id`` may be the word ``session``: the newest open run of the
        caller's member, connection and MCP session key (SW-114c).
    GET  /projects/agent-runs/{run_id}/children   → {rows}  (SW-39)
    POST /projects/agent-runs/{run_id}/jobs       → {run, created, moved}  (SW-116)
    PUT  /projects/agent-runs/{run_id}/plan       → {activity, run}           (SW-32)
    POST /projects/agent-runs/{run_id}/dispatches → {dispatch}            (SW-108b-1)

An outside agent works on a task inside a RUN. The run holds typed
ACTIVITIES: ``prompt``, ``thought``, ``action``, ``response``,
``elicitation`` and ``error``. An ``elicitation`` asks a member a question,
and the run waits (``awaiting``) until a member writes a ``prompt``. These
routes are the only writer of ``pm_agent_runs`` and
``pm_agent_run_activities``.

**One AI for each task (EA-14a).** A task has at most ONE open run, across
every member and every client. A start or a claim on a task that another run
holds answers 409 with the code ``task_held``. A run keeps its task while its
last activity is newer than the lease (:func:`filters.agent_run_lease_s`, two
hours, or three leases while it waits on a question). After that, the next
claim takes the task over: the old run becomes ``abandoned``. The holder, a
person who owns the run or the task, or an admin may release a run
(``released``). Fence: ``tests/unit/test_agent_run_exclusive.py``.

The rules, each one stated in the spec:

* **The flag.** ``agent_runs_enabled`` is off by default, and each route then
  answers 404 (EA12-3).
* **Access is the task's.** Each route loads the task through
  ``core.load_visible_task``, with the agent scope of §7.3 for an agent. A
  task or a run that the caller cannot see answers 404, never 403.
* **The gateway sets every status** (:func:`transition`, EA12-5). Each write
  locks the run row with ``SELECT ... FOR UPDATE`` first. A move that the
  table of §12.1 does not list answers 409.
* **Who writes what.** An agent (a ``UserContext`` with ``.agent`` set by
  branch 0) writes ``thought``, ``action``, ``response``, ``elicitation`` and
  ``error``, and only on a run of its own member. A member writes ``prompt``
  only. Anything else is 422. A ``prompt`` from an agent would forge an
  answer.
* **The tenant, the member and the client come from the context.** No body
  names an organization, a member or a ``via`` (``extra="forbid"``).
* **One comment for each non-ephemeral activity**, through
  ``core.record_activity``, with ``meta`` of ``agent_run_id``,
  ``agent_activity_id`` and ``agent_kind``. ``thought`` and ``action`` are
  ephemeral: they write no comment, and the run keeps the newest 20 only.
* **The question notifies the run's member** (EA12-8): the actor of the
  ``agent_question`` row is the run's ``mcp:<slug>``, so ``notifiable()``
  does not drop the member.
* **The long poll holds no session while it sleeps** (EA12-4). Each read
  opens and closes its own session and checks the task again.
* **The archive with an approval** (WS-55 EA-6g, EA3-33 and EA3-40). An
  agent asks with ``archive-request``. The route writes an elicitation that
  the SERVER types: ``content_metadata.request`` holds the kind and the
  expiry, and the server fixes the two options. No body can write
  ``content_metadata``, so a free question with an option ``approve`` is
  never a request. Only the run's member answers, through
  ``archive-approval``, which is NOT in ``MCP_ROUTES``. An approve writes
  the answer and archives the task in ONE transaction, through
  ``tasks.archive_task_in``, and never the subtasks. The generic answer
  route refuses a ``prompt`` on a typed request. SW-10a: an approve also
  closes the run (``completed``, with a system line) in that transaction.
* **Stranded runs** (WS-55 SW-10a, spec §12.6). The runs wire carries
  ``needs_agent`` (why the run waits for an agent) and ``stranded`` (the
  open strand that the sweep of ``gateway/agent_run_sweep.py`` found). The sweep
  decides; the writes to these two tables stay here
  (:func:`close_archived_runs`, :func:`write_strand_line`).
* **A decision made outside Metorite** (WS-55 MCP-G15, Metorite task 1567).
  The member can answer the agent's question in another place, such as the
  agent's own chat. The agent then records it through ``outside-decision``
  on its OWN awaiting run. The route writes an AGENT ``response``, never a
  ``prompt``: the server sets its ``in_reply_to`` to the open question and
  types it with ``content_metadata.decided_elsewhere``. So every open-question
  read finds the question closed, and the run moves ``awaiting`` →
  ``in_progress``. A typed request (EA-6g) never closes this way: only the
  member answers it, in Metorite.
* **Who may answer** (WS-55 EA-18a, D-EA-14, spec §12.8). With
  ``AGENT_QUESTIONS_ORGS`` on for the org, a person's answer to an open question
  needs :func:`may_answer_run`: the creator of the task, an assignee, the run's
  member, or the role owner, admin or manager. A Stop and a reply to a run that
  is not ``awaiting`` stay open to each member who sees the task. The list of
  ``agent_questions.py`` reads the same text, so it never offers a button that
  this route refuses.
* **Images on a question** (WS-55 CIV-14b, spec §12.9). An agent activity
  takes ``attachment_ids``: at most four images of the run's OWN task, read
  after the replay check (:func:`_task_images`). Another task's file is 422.
  ``content.attachments`` keeps each id, name, type and size, so the card
  draws the images from the cookie serve route. Dark behind
  ``mcp_image_upload_orgs`` (``agent_oauth.image_upload_allowed``).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
import unicodedata
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal
from urllib.parse import urlsplit, urlunsplit

from acb_auth import UserContext, agent_oauth, get_current_user
from acb_auth.agent_oauth import ACTOR_VIA_PATTERN, PROJECTS_WRITE, actor_via_for
from acb_common import get_logger
from acb_common.brand import branded, product_name
from acb_common.db import current_tenant
from acb_common.image_probe import RASTER_MIMES
from acb_common.no_person import NO_PERSON_PRESENT, NO_PERSON_TEXT, no_person_present
from fastapi import Depends, HTTPException, Query, Response
from gateway import agent_places
from gateway.routes.projects import agent_results, limit_pause
from gateway.routes.projects.attachments import served_url
from gateway.routes.projects.authority import LED_SUBTREE_SQL
from gateway.routes.projects.claim_gate import check_claim_gate
from gateway.routes.projects.claim_scope import (
    apply_warning,
    check_claim_scope,
    record_outside_claim,
)
from gateway.routes.projects.core import (
    LANE_STAGE_REVIEW,
    LANE_STAGE_TODO,
    STARTED_CATEGORY,
    _tenant_session,
    actor,
    apply_status_transition,
    board_lanes,
    emit,
    from_jsonb,
    lane_like,
    load_visible_task,
    lock_task,
    pick_lane,
    record_activity,
    require_row,
    resolve_visibility,
    router,
    task_row,
    task_visibility_clause,
    wire,
)
from gateway.routes.projects.filters import (
    ADDRESSED_TYPE,
    AGENT_RUN_ANSWER_WAITS_SQL,
    AGENT_RUN_OPEN_STATUSES,
    AGENT_RUN_STATE_SQL,
    AGENT_RUN_WAITING_MAX_MIN,
    ALSO_FOR_KEY,
    ANSWERER_STAMPS,
    ASK_FOR_KEY,
    BOUND_ORG_SQL,
    OPEN_STRANDS_SQL,
    addressed_answer_sql,
    addressee_sql,
    agent_questions_allowed,
    agent_ready_allowed,
    agent_run_lease_s,
    agent_run_waiting_cap_min,
    agent_runs_enabled,
    answer_addressee_only,
    answer_change_enabled,
    answer_giver_sql,
    answer_stand_ins_on,
    answer_taker_sql,
    app_lead_runs_allowed,
    ask_for_is_sql,
    attach_agent_state,
    box_checked_sql,
    connection_gone_sql,
    holder_free,
    holder_free_sql,
    host_source_of,
    lease_expired,
    lease_held_sql,
    live_answer_sql,
    open_recovery_sql,
    open_strand_sql,
    rule_bound_sql,
    run_idle_s_sql,
    run_life_at_sql,
    steers_of,
    stranded_of,
    task_closed_sql,
    waiting_of,
)
from gateway.routes.projects.forge_checks import CLI_KEY_PATTERN
from gateway.routes.projects.notifications import (
    deliverable,
    excerpt_of,
    mark_rows_read,
    mark_rows_unread,
    notify,
    task_audience,
)
from gateway.routes.projects.tasks import archive_task_in
from gateway.routes.projects.write_fence import check_task
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

_log = get_logger("gateway.projects.agent_runs")

# ── The vocabulary ──────────────────────────────────────────────────────────

#: The eight statuses of Plane's ``AgentRun``, and the two of EA-14a:
#: ``abandoned`` (another session took the task over after the lease) and
#: ``released`` (the holder gave the task up). ``stale`` is never stored: it
#: is derived on read (:data:`AGENT_RUN_STATE_SQL`). The CHECK of the
#: EA-14a migration lists the stored ones.
RUN_STATUSES: tuple[str, ...] = (
    "created", "in_progress", "awaiting", "completed",
    "stopping", "stopped", "failed", "stale", "abandoned", "released",
)
OPEN_STATUSES: frozenset[str] = frozenset(AGENT_RUN_OPEN_STATUSES)
#: Terminal for the agent. A member ``prompt`` on ``completed`` opens it again.
TERMINAL_STATUSES: frozenset[str] = frozenset(
    {"completed", "stopped", "failed", "abandoned", "released"},
)
#: The stable code of the 409 for a task that another run holds (EA-14a).
TASK_HELD = "task_held"

#: The mirror of the CHECK of ``pm_agent_run_activities.type`` (267, and 640
#: for ``addressed``). Fence: ``tests/unit/test_question_send_to_me.py``.
ACTIVITY_TYPES: tuple[str, ...] = (
    "prompt", "thought", "action", "response", "elicitation", "error", ADDRESSED_TYPE,
)
AGENT_TYPES: frozenset[str] = frozenset(
    {"thought", "action", "response", "elicitation", "error"},
)
EPHEMERAL_TYPES: frozenset[str] = frozenset({"thought", "action"})

#: The run keeps this many ephemeral rows. The next one deletes the oldest.
EPHEMERAL_CAP = 20
#: The longest ``body`` of an activity, in characters.
MAX_BODY = 20_000
#: SW-7b (``agent_coordination.md`` §3.7 item 2). The longest
#: ``agent_label`` after the clean, in characters.
AGENT_LABEL_MAX = 40
#: SW-7b. The longest ``agent_label`` that a body may send before the clean.
#: A longer value is 422, so no big text reaches the clean.
AGENT_LABEL_INPUT_MAX = 200
#: SW-104 (``agent_coordination.md`` §3.12.3). The longest ``host`` and
#: ``model`` after the clean, in characters. The CHECKs of the migration hold
#: the same number. A body may send at most :data:`AGENT_LABEL_INPUT_MAX`.
AGENT_PLACE_MAX = 60
#: SW-104. A ``host`` or a ``model`` of a body holds no C0 or C1 control
#: character, else 422 at the schema. The edge has the same pattern.
AGENT_PLACE_PATTERN = r"^[^\x00-\x1f\x7f-\x9f]+$"
#: SW-104 (§3.12.7 rule 5). The kind of the machine of an agent session.
HostKind = Literal["computer", "server", "cloud"]
#: The kinds, in the order of the spec. The CHECK of the migration holds them.
AGENT_HOST_KINDS: tuple[str, ...] = ("computer", "server", "cloud")
#: SW-104 (SW-50). The kind that a box token sets.
BOX_HOST_KIND = "server"
#: SW-59a (``agent_coordination.md`` SW-59 and §3.12.10). The role of an
#: agent session. Display data only: it grants nothing (R7).
RunRole = Literal["orchestrator", "builder", "verifier", "reviewer", "merger"]
#: The roles, in the order of the spec. The CHECK of the migration holds them.
AGENT_RUN_ROLES: tuple[str, ...] = ("orchestrator", "builder", "verifier", "reviewer", "merger")
#: SW-115 (``agent_coordination.md`` §3.12.10 and §3.12.11). The topology of
#: the team that the agent of a run leads. Display data only: it grants
#: nothing (R7). The edge holds a copy (``tools.RUN_TOPOLOGIES``), and
#: ``test_agent_label_fence.py`` pins the two equal.
RunTopology = Literal["pipeline", "router", "fan_out", "orchestrator_workers",
                      "creator_critic", "hierarchical", "swarm", "debate"]
#: The topologies, in the order of the spec. The CHECK of the migration holds them.
RUN_TOPOLOGIES: tuple[str, ...] = (
    "pipeline", "router", "fan_out", "orchestrator_workers", "creator_critic",
    "hierarchical", "swarm", "debate")
#: SW-107 (``agent_coordination.md`` §3.12.3). ``dispatched_by`` of a body is
#: the id of a run, else 422 at the schema. The edge has the same pattern.
DISPATCHED_BY_PATTERN = (
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
#: SW-107. The gateway walks this many dispatcher steps up from the named run,
#: and drops a value that reaches the run itself within them.
DISPATCH_LOOP_STEPS = 5
#: SW-107. The fixed text of each dropped ``dispatched_by``, by its code. A
#: run of another organization and a run that does not exist read the same,
#: so the answer tells nothing about another organization. The edge holds the
#: same codes (``tools.DISPATCH_TEXTS``), and a pin test compares them.
DISPATCH_DROPS: dict[str, str] = {
    "unknown": branded("Metorite kept no dispatcher: your organization has no run with that id."),
    "self": branded("Metorite kept no dispatcher: a run cannot dispatch itself."),
    "loop": branded("Metorite kept no dispatcher: that run would make a loop of dispatchers."),
    "no_run": branded("Metorite kept no dispatcher, because the claim opened no run."),
    # SW-108b-2: a dispatch record for the label of the session wins over the
    # sent value. The text names no run, so no id of the record leaks.
    "replaced": branded("Metorite kept the dispatcher of the dispatch record for your"
                        " session, and not the run that you sent."),
}
#: ``wait_s`` of the long poll, at most.
MAX_WAIT_S = 20
#: The long poll reads again after this many seconds.
POLL_S = 2.0
#: The most activities that one read returns.
MAX_ACTIVITIES = 200
#: SW-125. The order of a page of activities. ``oldest`` is the default.
RunOrder = Literal["oldest", "newest"]
#: ``action`` parameters: a flat map of strings, as in Plane.
MAX_PARAMETERS = 50
MAX_PARAMETER_KEY = 100
MAX_PARAMETER_VALUE = 2_000

_OPTION_ID = r"^[A-Za-z0-9_-]{1,64}$"
_ACTION_NAME = re.compile(r"^[A-Za-z0-9_.:/-]{1,200}$")

# ── The archive with an approval (EA-6g, EA3-40) ────────────────────────────

#: The ``kind`` of a typed archive request, in ``content_metadata.request``.
ARCHIVE_REQUEST_KIND = "archive_task"
#: A typed archive request lives this long (EA3-40 rule 5). No sweeper: the
#: approval route checks ``expires_at`` when it reads the request.
ARCHIVE_REQUEST_TTL = timedelta(hours=24)
#: The two decisions of the member, and the option ids of the request.
ARCHIVE_APPROVE = "approve"
ARCHIVE_DECLINE = "decline"
#: The text of the request, fixed by the server. The agent sends no text.
ARCHIVE_REQUEST_BODY = (
    "The agent asks to archive this task. The subtasks stay where they are. "
    "Only the member of this agent run can approve or decline."
)
#: SW-10a (spec §12.6, part 1 item 2). The system line of a run that an
#: approved archive closed. Before SW-10a such a run read ``answered`` until
#: an agent came back, and in production none came (tasks #129 and #248).
ARCHIVE_CLOSED_BODY = (
    "Closed: the member approved the archive, and the task is archived."
)

#: The sleep of the long poll. A name of its own, so the fence of R11 can
#: wrap it and assert that no session is open while it runs.
_sleep = asyncio.sleep


# ── The flag (EA12-3) ───────────────────────────────────────────────────────


async def require_agent_runs() -> None:
    """404 while ``agent_runs_enabled`` is off, as
    ``agent_access._require_enabled`` does."""
    if not agent_runs_enabled():
        raise HTTPException(status_code=404, detail="Not Found")


_ENABLED = [Depends(require_agent_runs)]


async def require_answer_change() -> None:
    """404 while ``agent_answer_change_enabled`` is off (SW-43)."""
    if not answer_change_enabled():
        raise HTTPException(status_code=404, detail="Not Found")


# ── The request shapes ──────────────────────────────────────────────────────


class OptionIn(BaseModel):
    """One choice of a ``select`` (Plane's shape, plus ``recommended``)."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=_OPTION_ID)
    label: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1_000)
    recommended: bool = False
    #: SW-43b. A costly choice (stops machines, ends sessions, deletes data).
    #: The question card asks "Are you sure?" before it sends this option.
    #: ``None`` is left out of the stored option, so old rows keep their shape.
    confirm: bool | None = None


class StartIn(BaseModel):
    """``POST /projects/tasks/{id}/agent-runs``.

    An agent sends ``external_link``, ``idempotency_key``, ``agent_label``,
    ``host``, ``model`` and ``host_kind`` only. SW-7b: ``agent_label`` is the
    display name of the agent's own session, and a member's body that names
    it is 422. SW-104: ``host``, ``model`` and ``host_kind`` name the machine
    and the model of the session, by the same rule. SW-107:
    ``dispatched_by`` is the run of the session that dispatched this one, by
    the same rule. SW-59a: ``role`` is the role of the session, one of
    :data:`AGENT_RUN_ROLES`, by the same rule. A member
    (EA-12d) also sends ``connection_id``, one of their own live agent
    connections, and ``body``, the first ``prompt``. The tenant and the member
    never come from this body (R5).
    """

    model_config = ConfigDict(extra="forbid")

    external_link: str | None = Field(default=None, max_length=2_048)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    connection_id: str | None = None
    body: str | None = Field(default=None, max_length=MAX_BODY)
    agent_label: str | None = Field(default=None, max_length=AGENT_LABEL_INPUT_MAX)
    host: str | None = Field(default=None, max_length=AGENT_LABEL_INPUT_MAX,
                             pattern=AGENT_PLACE_PATTERN)
    model: str | None = Field(default=None, max_length=AGENT_LABEL_INPUT_MAX,
                              pattern=AGENT_PLACE_PATTERN)
    host_kind: HostKind | None = None
    dispatched_by: str | None = Field(default=None, pattern=DISPATCHED_BY_PATTERN)
    role: RunRole | None = None
    #: FORGE-3b. The key of a CLI on a start at a seat of Metorite Forge.
    #: Any other start that sends it is 422 (``agent_run_starts.check_start``).
    agent: str | None = Field(default=None, pattern=CLI_KEY_PATTERN)
    #: FORGE-9c. A person states that the start must open a NEW run. Then a
    #: start that finds the caller's own open run is 409, and it writes no
    #: prompt (:func:`_refuse_stated_join`). An agent that sends it is 422.
    new_run: bool | None = None


#: Task 1045a. The longest ``note`` of a wait, in characters.
MAX_WAITING_NOTE = 200
#: The code of the 422 for a wait that passes the cap of
#: ``filters.agent_run_waiting_cap_min`` (D140.8, SW-4 item 2).
WAITING_TOO_LONG = "waiting_too_long"

#: CIV-14b (spec §12.9 item 2). The codes of a 422 of ``attachment_ids``: an
#: id that is not a file of the run's task, and a file that is not a png,
#: jpeg, gif or webp image. The edge maps each code to a fixed text.
ATTACHMENT_NOT_ON_TASK = "attachment_not_on_task"
ATTACHMENT_NOT_IMAGE = "attachment_not_image"
#: CIV-14b fix round 1. The code of a 422 of ``attachment_ids`` on a type
#: outside ``agent_oauth.IMAGE_ACTIVITY_TYPES``.
ATTACHMENTS_NOT_ON_TYPE = "attachments_not_on_type"


#: SW-117. The bound and the shape of ``ref.job``: the ``job_id`` of SW-116
#: (:data:`JOB_ID_MAX`, :data:`JOB_ID_PATTERN`, defined further down), which
#: the row id of a job also fits. ``test_agent_run_wait_ref_r8.py`` pins the
#: copies equal.
WAITING_REF_JOB_MAX = 64
WAITING_REF_JOB_PATTERN = r"^[A-Za-z0-9._:-]+$"


class WaitingRefIn(BaseModel):
    """``waiting.ref`` of an agent activity (WS-MCP SW-117,
    ``agent_coordination.md`` §3.12.12). The holder of the work that the
    agent waits on, with exactly one key:

    * ``run_id``: another task run of the same organization;
    * ``job``: an open job of SW-116 under the same run, by the id that
      ``report_job`` answered or by the ``job_id`` that the agent reported;
    * ``member``: the address of a member who can see the task;
    * ``question``: the activity id of an open question on the task.

    :func:`wait_ref_of` checks the target before any write. A holder is
    display data only, and it grants nothing."""

    model_config = ConfigDict(extra="forbid")

    run_id: uuid.UUID | None = None
    job: str | None = Field(default=None, min_length=1, max_length=WAITING_REF_JOB_MAX,
                            pattern=WAITING_REF_JOB_PATTERN)
    member: str | None = Field(default=None, min_length=3,
                               max_length=agent_oauth.RUN_WAITING_REF_TARGET_MAX)
    question: uuid.UUID | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> WaitingRefIn:
        if len(self.model_fields_set & set(WAITING_REF_KEYS)) != 1 or sum(
                getattr(self, key) is not None for key in WAITING_REF_KEYS) != 1:
            raise ValueError("ref takes exactly one of run_id, job, member and question.")
        return self

    def kind_and_raw(self) -> tuple[str, str]:
        """``(kind, raw target)``: the kind is a word of
        ``agent_oauth.RUN_WAITING_REF_KINDS``."""
        for key, kind in zip(WAITING_REF_KEYS, agent_oauth.RUN_WAITING_REF_KINDS, strict=True):
            value = getattr(self, key)
            if value is not None:
                return kind, str(value)
        raise ValueError("ref takes exactly one key.")  # pragma: no cover - the validator


#: SW-117. The keys of ``waiting.ref``, in the order of
#: ``agent_oauth.RUN_WAITING_REF_KINDS``: the key of each kind.
WAITING_REF_KEYS: tuple[str, ...] = ("run_id", "job", "member", "question")


class WaitingIn(BaseModel):
    """``waiting`` of an agent activity (task 1045a, ``agent_coordination.md``
    §3.2). What the agent waits on, how long, and a short note. The run reads
    ``waiting`` until the time passes or a later activity comes. SW-117: an
    optional ``ref`` names the holder of the work (:class:`WaitingRefIn`)."""

    model_config = ConfigDict(extra="forbid")

    on: Literal["ci", "review", "deploy", "member", "agent"]
    until_minutes: int = Field(ge=1, le=AGENT_RUN_WAITING_MAX_MIN)
    note: str | None = Field(default=None, max_length=MAX_WAITING_NOTE)
    ref: WaitingRefIn | None = None


#: SW-121a (``agent_coordination.md`` §5.13.8, the orchestrator reading of
#: Q24c). The kinds of question that stay with the addressee, also when the
#: addressee has a stand-in: a flag flip, a production act, money and
#: identity. The asker marks the question with ``giver_only`` at ask time,
#: and the server keeps the mark in ``content.giver_only``. The stand-in arm of
#: :func:`answer_right` then refuses (403 :data:`ANSWER_GIVER_ONLY`).
GIVER_ONLY_KINDS: tuple[str, ...] = ("flag_flip", "production", "money", "identity")
GiverOnlyKind = Literal["flag_flip", "production", "money", "identity"]
#: SW-121a. The key of ``content`` of a question that holds the mark.
GIVER_ONLY_KEY = "giver_only"


class ActivityIn(BaseModel):
    """``POST /projects/agent-runs/{id}/activities``.

    ``options`` makes the ``select`` signal of an ``elicitation``.
    ``selected`` answers it, on a ``prompt``. ``signal`` is the member's
    ``continue`` (the default) or ``stop``. The server sets ``select`` and
    ``in_reply_to`` itself (EA12-7). Task 1045a: ``waiting`` goes on an
    agent ``thought``, ``action`` or ``response`` only. CIV-14b:
    ``attachment_ids`` goes on an agent activity only, at most
    ``agent_oauth.ACTIVITY_IMAGES_MAX`` images of the run's task.
    AP-16 (D239): ``for`` goes on an agent ``elicitation`` only. It names
    the person that the question is for (:func:`ask_for_of`).
    SW-121a: ``giver_only`` goes on an elicitation with ``for`` only. It marks
    a question that only the addressee answers, never a stand-in
    (:data:`GIVER_ONLY_KINDS`).
    SW-121f (task 5042): ``also_for`` goes on an elicitation with ``for``
    only. It names a second person (:func:`also_for_of`).
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal["prompt", "thought", "action", "response", "elicitation", "error"]
    idempotency_key: str = Field(min_length=1, max_length=128)
    #: AP-16. ``for`` is a Python keyword, so the field takes it as an alias.
    ask_for: str | None = Field(default=None, alias="for", min_length=3,
                                max_length=agent_oauth.RUN_ASK_FOR_MAX)
    body: str | None = Field(default=None, max_length=MAX_BODY)
    options: list[OptionIn] | None = Field(default=None, min_length=2, max_length=10)
    allow_multiple: bool | None = None
    selected: list[str] | None = Field(default=None, min_length=1, max_length=10)
    action: str | None = Field(default=None, min_length=1, max_length=200)
    parameters: dict[str, str] | None = None
    signal: Literal["continue", "stop"] | None = None
    waiting: WaitingIn | None = None
    attachment_ids: list[uuid.UUID] | None = Field(
        default=None, min_length=1, max_length=agent_oauth.ACTIVITY_IMAGES_MAX)
    #: SW-121a. The kind of a question that stays with the addressee.
    giver_only: GiverOnlyKind | None = None
    #: SW-121f. A second named person, beside ``for`` (Q24g choice (d)).
    also_for: str | None = Field(default=None, min_length=3,
                                 max_length=agent_oauth.RUN_ASK_FOR_MAX)


#: SW-24. The most characters of one text of a handoff note.
HANDOFF_TEXT_MAX = 1000
#: SW-24. The four texts of a handoff note, in the order that a reader meets them.
HANDOFF_KEYS: tuple[str, ...] = ("done", "left", "evidence", "next")
#: SW-24. The refusal of a handoff with work left and no next step.
HANDOFF_NEEDS_NEXT = "A handoff with work left needs a next step."

#: SW-118. The keys of ``handoff.to``, in the order of
#: ``agent_oauth.RUN_HANDOFF_TO_KINDS``: the key of each kind.
HANDOFF_TO_KEYS: tuple[str, ...] = ("run_id", "lane", "member")


class HandoffToIn(BaseModel):
    """``handoff.to`` (WS-MCP SW-118, ``agent_coordination.md`` §3.12.12). Who
    takes the work, with exactly one key:

    * ``run_id``: another task run of the same organization;
    * ``lane``: the label of a session of the same member, by the rules of
      :func:`clean_agent_label`. The map resolves it when it reads;
    * ``member``: the address of a member who can see the task.

    :func:`handoff_to_of` checks the target before any write. A taker is
    display data only, and it grants nothing."""

    model_config = ConfigDict(extra="forbid")

    run_id: uuid.UUID | None = None
    lane: str | None = Field(default=None, min_length=1, max_length=AGENT_LABEL_INPUT_MAX)
    member: str | None = Field(default=None, min_length=3,
                               max_length=agent_oauth.RUN_WAITING_REF_TARGET_MAX)

    @model_validator(mode="after")
    def _exactly_one(self) -> HandoffToIn:
        if len(self.model_fields_set & set(HANDOFF_TO_KEYS)) != 1 or sum(
                getattr(self, key) is not None for key in HANDOFF_TO_KEYS) != 1:
            raise ValueError("to takes exactly one of run_id, lane and member.")
        return self

    def kind_and_raw(self) -> tuple[str, str]:
        """``(kind, raw target)``: the kind is a word of
        ``agent_oauth.RUN_HANDOFF_TO_KINDS``."""
        for key, kind in zip(HANDOFF_TO_KEYS, agent_oauth.RUN_HANDOFF_TO_KINDS, strict=True):
            value = getattr(self, key)
            if value is not None:
                return kind, str(value)
        raise ValueError("to takes exactly one key.")  # pragma: no cover - the validator


class HandoffIn(BaseModel):
    """SW-24. The note of an agent that stops: what is done, what is left, the
    proof, and the next step. Plain strings, at most :data:`HANDOFF_TEXT_MAX`
    characters each. ``left`` names work that remains, so it needs ``next``.
    SW-118: an optional ``to`` names who takes the work (:class:`HandoffToIn`)."""

    model_config = ConfigDict(extra="forbid")

    done: str | None = Field(default=None, max_length=HANDOFF_TEXT_MAX)
    left: str | None = Field(default=None, max_length=HANDOFF_TEXT_MAX)
    evidence: str | None = Field(default=None, max_length=HANDOFF_TEXT_MAX)
    next: str | None = Field(default=None, max_length=HANDOFF_TEXT_MAX)
    to: HandoffToIn | None = None


class FinishIn(BaseModel):
    """``POST /projects/agent-runs/{id}/finish``. ``summary`` writes a final
    ``response`` with ``idempotency_key``. SW-24: ``handoff`` rides on that
    ``response`` as ``content.handoff``."""

    model_config = ConfigDict(extra="forbid")

    summary: str | None = Field(default=None, max_length=MAX_BODY)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    handoff: HandoffIn | None = None


class ReleaseIn(BaseModel):
    """``POST /projects/agent-runs/{id}/release`` (EA-14a). The run is the
    path, and the actor is the context. SW-24: an optional ``handoff``, so an
    old client that sends no body keeps working.

    ``expected_status`` (FORGE-4c-3) is the Cancel of a start: ``created``
    releases the run only while no agent holds it (:func:`_start_is_free`,
    read under the lock of the run)."""

    model_config = ConfigDict(extra="forbid")

    handoff: HandoffIn | None = None
    expected_status: Literal["created"] | None = None


class SessionReleaseIn(BaseModel):
    """``POST /projects/agents/sessions/{node_id}/release`` (SW-62 item 4,
    task 4137). The node is the path, and the actor is the context.

    ``confirm`` releases a run that waits on a person (``awaiting``) too.
    Without it, such a run makes the route answer 409 with their count, and
    nothing is released. A run parked on a pending wait (``waiting``) with a
    live lease is working, so no ``confirm`` releases it.
    ``project_id`` keeps the scope of the map that the member sees, as the
    ``session=`` read takes it."""

    model_config = ConfigDict(extra="forbid")

    confirm: bool = False
    project_id: str | None = None


class ResumeIn(BaseModel):
    """``POST /projects/agent-runs/{id}/resume`` (WS-55 SW-11a, spec §12.7).
    The key only. The run is the path, the actor is the context, and the text
    of the prompt is the server's (:data:`RESUME_BODY`)."""

    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(min_length=1, max_length=128)


class WithdrawIn(BaseModel):
    """``POST /projects/agent-runs/{id}/answer/withdraw`` (SW-43, spec
    ``agent_coordination.md`` §3.9). The answer to take back and the key. The
    run is the path, and the actor is the context."""

    model_config = ConfigDict(extra="forbid")

    answer_id: str = Field(min_length=1, max_length=64)
    idempotency_key: str = Field(min_length=1, max_length=128)


class ReplaceIn(BaseModel):
    """``POST /projects/agent-runs/{id}/answer/replace`` (SW-43b, spec
    ``agent_coordination.md`` §3.9). The answer to replace, the new option
    ids and the key. The run is the path, and the actor is the context."""

    model_config = ConfigDict(extra="forbid")

    answer_id: str = Field(min_length=1, max_length=64)
    selected: list[str] | None = Field(default=None, min_length=1, max_length=10)
    body: str | None = Field(default=None, max_length=MAX_BODY)
    idempotency_key: str = Field(min_length=1, max_length=118)


class ArchiveRequestIn(BaseModel):
    """``POST /projects/tasks/{id}/archive-request`` (EA-6g). The key only.
    The target is the task of the path, the text and the options are the
    server's, and the expiry is the server's clock (EA3-40 rule 1)."""

    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(min_length=1, max_length=128)


class ArchiveApprovalIn(BaseModel):
    """``POST /projects/agent-runs/{id}/archive-approval`` (EA-6g). The run's
    member answers a typed archive request (EA3-40 rule 2)."""

    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "decline"]
    idempotency_key: str = Field(min_length=1, max_length=128)


#: MCP-G15. The longest ``decision`` and ``where`` of an outside decision.
MAX_DECISION = 2_000
MAX_WHERE = 80


class OutsideDecisionIn(BaseModel):
    """``POST /projects/agent-runs/{id}/outside-decision`` (WS-55 MCP-G15).

    ``decision`` is the member's decision in the member's words. ``selected``
    names the option ids of the open question, when the member picked one.
    ``where`` says where the member decided, for example "Claude Code chat".
    The server sets ``in_reply_to`` and the marker. No body names them.
    """

    model_config = ConfigDict(extra="forbid")

    decision: str = Field(min_length=1, max_length=MAX_DECISION)
    where: str = Field(min_length=1, max_length=MAX_WHERE)
    selected: list[str] | None = Field(default=None, min_length=1, max_length=10)
    idempotency_key: str = Field(min_length=1, max_length=128)


#: SW-32 (task 1049). The most steps of a run plan, the most characters of one
#: step, and the four statuses of a step. The edge holds copies, and
#: ``test_agent_runs_r8.py`` pins them. The migration CHECK holds the 30.
MAX_PLAN_STEPS = 30
MAX_PLAN_STEP = 200
PLAN_STATUSES: tuple[str, ...] = ("pending", "inProgress", "completed", "canceled")
#: The action name of the activity that each plan write leaves on the run.
PLAN_ACTION = "set_run_plan"


class PlanStepIn(BaseModel):
    """One step of a run plan. ``content`` is untrusted text: the gateway
    stores it as a JSON string and no reader runs it."""

    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=MAX_PLAN_STEP)
    status: Literal["pending", "inProgress", "completed", "canceled"]


class PlanIn(BaseModel):
    """``PUT /projects/agent-runs/{id}/plan`` (SW-32, D140.7). The list
    replaces the whole plan. An empty list clears it.

    SW-115: ``topology`` is the topology of the team that the agent leads,
    one of :data:`RUN_TOPOLOGIES`, else 422 at the schema. A value replaces
    the one that the run holds, and no value keeps it. Display data only."""

    model_config = ConfigDict(extra="forbid")

    steps: list[PlanStepIn] = Field(max_length=MAX_PLAN_STEPS)
    topology: RunTopology | None = None


#: The two options of every typed archive request. The server fixes them,
#: and no input names them (EA3-40 rule 1).
ARCHIVE_OPTIONS: tuple[OptionIn, ...] = (
    OptionIn(id=ARCHIVE_APPROVE, label="Approve"),
    OptionIn(id=ARCHIVE_DECLINE, label="Decline"),
)


def archive_request_of(row: Any) -> dict[str, Any] | None:
    """The typed archive request of an elicitation row, or ``None``.

    Only :func:`request_task_archive` writes ``content_metadata.request``. No
    request body can carry it (``extra="forbid"``), so an option id
    ``approve`` on a free question is never a request (EA3-40, G2).
    """
    if row is None or getattr(row, "type", None) != "elicitation":
        return None
    request = (from_jsonb(row.content_metadata) or {}).get("request")
    if isinstance(request, dict) and request.get("kind") == ARCHIVE_REQUEST_KIND:
        return request
    return None


def _request_expired(request: dict[str, Any], at: Any) -> bool:
    """True when *request* expired at the instant *at*. A stamp that does
    not parse reads as expired, so it never approves."""
    try:
        expires = datetime.fromisoformat(str(request.get("expires_at")))
    except ValueError:
        return True
    if expires.tzinfo is None:
        return True
    return bool(at >= expires)


# ── The status machine (EA12-5) ─────────────────────────────────────────────

#: ``event -> {from: to}``. A pair that is not here answers 409. ``stale`` is
#: never stored, so it is read as ``in_progress`` where it occurs.
_MOVES: dict[str, dict[str, str]] = {
    # A thought, an action or a response keeps an open status. Not a 409.
    "agent_activity": {
        "created": "in_progress", "in_progress": "in_progress",
        "awaiting": "awaiting", "stopping": "stopped",
    },
    # A second question while one waits is a 409.
    "agent_elicitation": {
        "created": "awaiting", "in_progress": "awaiting", "stopping": "stopped",
    },
    "agent_error": {
        "created": "failed", "in_progress": "failed", "awaiting": "failed",
        "stopping": "stopped",
    },
    "agent_finish": {
        "in_progress": "completed", "awaiting": "completed", "stopping": "stopped",
    },
    "member_prompt": {
        "awaiting": "in_progress", "in_progress": "in_progress",
        "completed": "in_progress",
    },
    "member_stop": {
        "created": "stopping", "in_progress": "stopping", "awaiting": "stopping",
    },
    # The member's first instruction, inside the start of a `created` run
    # (EA-12d). Only `start_agent_run` passes it. No route takes it as input.
    "member_start": {"created": "created"},
    # EA-14a. The holder (or a person) gives the task up, and a later claim
    # takes a task over after the lease. Both end an OPEN run only.
    "release": {
        "created": "released", "in_progress": "released", "awaiting": "released",
        "stopping": "released",
    },
    "abandon": {
        "created": "abandoned", "in_progress": "abandoned", "awaiting": "abandoned",
        "stopping": "abandoned",
    },
    # SW-10a (spec §12.6). The member approved the agent's archive request
    # and the task is archived: the work is over, so the run closes. Only
    # `close_archived_run` passes it. The approval moved the run from
    # `awaiting` to `in_progress` the moment before.
    "archive_close": {"in_progress": "completed"},
    # SW-10a fix round. The task of the run is done, cancelled or archived,
    # and the run was quiet for the stale band: the sweep closes it. Only
    # `close_closed_task_run` passes it. H-409 item 1 (task 748): a person
    # closes the task, and `end_runs_of_closed_task` ends its open run at
    # once, from any open status. The sweep still reads `in_progress` only.
    "task_close": {
        "created": "completed", "in_progress": "completed", "awaiting": "completed",
        "stopping": "completed",
    },
    # Task 7430 (`metorite_forge.md` §4.7). A person pressed Stop, and the
    # Foreman reported that the job ended. Only `close_stopped_run` passes it.
    "job_ended": {"stopping": "stopped"},
    # H-409 fix round 1 (task 748). The inverse of a task-side `task_close`:
    # the task was put back (an Undo, a move out of a closing lane, an
    # unarchive) inside the undo window, so the run goes back to the open
    # status that the close moved it from. One event for each status, so
    # `transition` stays the one status machine. Only
    # `reopen_run_of_reopened_task` passes them, after its own checks.
    **{f"task_reopen:{s}": {"completed": s} for s in AGENT_RUN_OPEN_STATUSES},
    # SW-10a fix round. The agent of a run that the SERVER closed (one of
    # the two moves above) finishes later with a summary. The summary is kept
    # as a `response`, and the run stays `completed`. Only `finish_agent_run`
    # passes it, after `_server_closed` holds.
    "late_summary": {"completed": "completed"},
    # MCP-P1b-1 (spec §19.5, AD-5). An app run opens with its one request:
    # `gateway/app_requests.open_request` writes the elicitation and moves a
    # `created` run to `awaiting`. Only that function passes it.
    "app_ask": {"created": "awaiting"},
    # MCP-P1b-1. A decline closes a waiting app request (`app_requests.decide`).
    # The spend closes an approved one: `acb_auth.app_requests.SPEND_SQL` writes
    # that move in its one UPDATE, because `acb_auth` cannot import the
    # gateway. An approve is the `member_prompt` above.
    "app_close": {"awaiting": "completed", "in_progress": "completed"},
    # WS-55 MCP-G15. The member decided outside Metorite, and the agent
    # records it: its `response` closes the open question, so the run works
    # again. Only `record_outside_decision` passes it, after its own checks.
    # It is an AGENT event: no agent ever writes `member_prompt`. An app run
    # (MCP-P1b-1) is 404 to it: `_load_visible_run` reads task runs only,
    # so an agent never approves its own app request this way.
    "agent_outside_decision": {"awaiting": "in_progress"},
    # SW-43. The member takes back an answer that no agent has read. The
    # question is open again, so the run waits for a person. Only
    # `withdraw_agent_answer` passes it, after `answer_changeable_sql` holds.
    "member_withdraw": {"in_progress": "awaiting"},
    # SW-18a. A person approved the agent's work, and the task is done: the
    # run closes, from each open status. A Stop that waits still ends as
    # `stopped`. Only `close_reviewed_run` passes it.
    "review_close": {
        "created": "completed", "in_progress": "completed", "awaiting": "completed",
        "stopping": "stopped",
    },
}


def transition(status: str, event: str) -> str:
    """The status after *event* on a run in *status*, or a 409.

    The table of §12.1 with the rules of EA12-5: a Stop wins (an agent write
    on ``stopping`` gives ``stopped``), any agent write on a terminal run is
    409, and a member ``prompt`` on ``created``, ``stopping``, ``failed`` or
    ``stopped`` is 409.
    """
    current = "in_progress" if status == "stale" else status
    moves = _MOVES.get(event)
    if moves is None:
        raise ValueError(f"unknown event {event!r}")
    to = moves.get(current)
    if to is None:
        if status == "abandoned":
            detail = (
                "Another AI session took this task over. This run is abandoned. "
                "Stop the work on this task."
            )
        elif status == "created" and event == "member_prompt":
            detail = "The agent has not picked this run up yet. Wait for it to start, then reply."
        else:
            detail = f"This agent run is {status}. It cannot take this activity."
        raise HTTPException(status_code=409, detail=detail)
    return to


def _event_of(kind: str, signal: str | None) -> str:
    if kind == "prompt":
        return "member_stop" if signal == "stop" else "member_prompt"
    if kind == "elicitation":
        return "agent_elicitation"
    if kind == "error":
        return "agent_error"
    return "agent_activity"


# ── Small helpers ───────────────────────────────────────────────────────────


def _parse_uuid(value: str, what: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=f"{what} not found") from exc


def _member(user: UserContext) -> str:
    return actor(user).strip().lower()


def _agent_via(user: UserContext) -> str | None:
    """``mcp:<slug>`` of an agent caller, or ``None`` for a person.

    An agent write needs ``projects:write`` (branch 0 checks it for each pair
    of ``MCP_WRITE_ROUTES`` too) and a stamp of the right shape.
    """
    agent = getattr(user, "agent", None)
    if agent is None:
        return None
    via = str(getattr(agent, "actor_via", "") or "")
    if not (via.startswith("mcp:") and ACTOR_VIA_PATTERN.fullmatch(via)):
        raise HTTPException(status_code=403, detail="This agent connection has no client stamp.")
    return via


def _require_write_scope(user: UserContext) -> None:
    agent = getattr(user, "agent", None)
    if agent is not None and PROJECTS_WRITE not in tuple(agent.scopes or ()):
        raise HTTPException(status_code=403, detail="This connection may not write.")


def _clean_body(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.replace("\x00", "").strip()
    return cleaned or None


def clean_agent_label(value: str | None) -> str | None:
    """SW-7b (``agent_coordination.md`` §3.7 item 2). The display label of an
    agent session, cleaned by the rules of :func:`_clean_body`: no NUL and no
    space at either end. It also drops each control and format character,
    keeps one space for each run of white space, and keeps at most
    :data:`AGENT_LABEL_MAX` characters. ``None`` when nothing is left.

    Display data only. No authorization check, no visibility rule, no run
    slot and no session key reads it. Fence: ``test_agent_label_fence.py``.
    """
    return _clean_name(value, AGENT_LABEL_MAX)


def _clean_name(value: str | None, cap: int) -> str | None:
    """The one clean of a name that an agent sends (SW-7b, SW-104). It lives
    in ``agent_oauth.clean_agent_name``, so the edge cleans a box name the
    same way (BOX-ON-2)."""
    return agent_oauth.clean_agent_name(value, cap)


def box_place_name(value: str | None) -> str | None:
    """BOX-ON-3 (task 5302). The name of a box, as the Agents map shows it:
    ``agent_oauth.box_name_shown`` with the cap :data:`AGENT_PLACE_MAX`.
    ``None`` when the name holds a box token, its start or a long token run.

    :func:`clean_agent_place` must never show a box name. It cuts with no
    token check, and its clean puts a token back together when a zero-width
    or bidi character split it. Fence: ``tests/unit/test_box_name_token.py``.
    """
    return agent_oauth.box_name_shown(value, AGENT_PLACE_MAX)


def clean_agent_place(value: str | None) -> str | None:
    """SW-104 (``agent_coordination.md`` §3.12.3). The clean of ``host`` and
    ``model``: the rules of :func:`clean_agent_label`, with the cap
    :data:`AGENT_PLACE_MAX`. ``None`` when nothing is left.

    Display data only. No authorization check, no visibility rule, no run
    slot and no session key reads it. Fence: ``test_agent_label_fence.py``.
    """
    return _clean_name(value, AGENT_PLACE_MAX)


@dataclass(frozen=True, slots=True)
class AgentPlace:
    """SW-104. The machine, the kind of machine and the model of an agent
    session, each cleaned, or ``None`` when the agent sent none. SW-59a: and
    the role of the session, one of :data:`AGENT_RUN_ROLES` or ``None``."""

    host: str | None = None
    model: str | None = None
    host_kind: str | None = None
    role: str | None = None

    def empty(self) -> bool:
        return (self.host is None and self.model is None and self.host_kind is None
                and self.role is None)


def agent_place_of(user: UserContext, host: str | None, model: str | None,
                   host_kind: str | None, role: str | None = None) -> AgentPlace:
    """SW-104. The cleaned ``host``, ``model`` and ``host_kind`` of the body
    of a claim or a start. SW-59a: and its ``role``.

    Only a signed agent names its own machine and model, as only it names its
    session (:func:`agent_label_of`). So a person's body that names one is
    422. The values come only from that body, never from a header. A box
    token's connection name wins later (:func:`_box_place`). The role is
    display data only: no gate, holder rule or session key reads it (R7).
    """
    if host is None and model is None and host_kind is None and role is None:
        return AgentPlace()
    if getattr(user, "agent", None) is None:
        if role is not None:
            raise HTTPException(
                status_code=422,
                detail="Only an agent sends role, the role of its session.",
            )
        raise HTTPException(
            status_code=422,
            detail="Only an agent sends host, model and host_kind, the place of its session.",
        )
    return AgentPlace(host=clean_agent_place(host), model=clean_agent_place(model),
                      host_kind=host_kind if host_kind in AGENT_HOST_KINDS else None,
                      role=role if role in AGENT_RUN_ROLES else None)


def dispatched_by_of(user: UserContext, value: str | None) -> str | None:
    """SW-107. The ``dispatched_by`` of the body of a claim or a start, as a
    canonical run id, or ``None``.

    Only a signed agent names the run that dispatched it, as only it names
    its session (:func:`agent_label_of`). So a person's body that names one
    is 422. The schema already refused a value that is not an id. The value
    is only a claim of the agent: :func:`set_run_dispatcher` checks it.
    """
    if value is None:
        return None
    if getattr(user, "agent", None) is None:
        raise HTTPException(
            status_code=422,
            detail="Only an agent sends dispatched_by, the run that dispatched it.",
        )
    return str(uuid.UUID(value))


#: SW-104 (SW-50). The name and the credential of the caller's own
#: connection. RLS keeps the read in the bound tenant.
_BOX_NAME_SQL = (
    "SELECT client_name, credential FROM agent_connection"
    " WHERE id = CAST(:cid AS uuid)"
)


async def _box_place(db: Any, user: UserContext, place: AgentPlace) -> AgentPlace:
    """SW-104. For a box token, the connection name wins over ``host``, and
    ``host_kind`` is ``server`` (``agent_coordination.md`` §3.12.3, §3.12.7
    rule 5). Any other caller keeps *place*. The model stays the agent's own,
    and so does the role (SW-59a).

    The stamp ``mcp:box:`` of branch 0 marks a box caller, and the row's
    ``credential`` confirms it. Display data only: the result chooses no run.
    """
    agent = getattr(user, "agent", None)
    if agent is None or not str(getattr(agent, "actor_via", "")).startswith(
            agent_oauth.BOX_STAMP_PREFIX):
        return place
    row = (await db.execute(text(_BOX_NAME_SQL),
                            {"cid": str(agent.connection_id)})).fetchone()
    if row is None or row.credential != agent_oauth.BOX_CREDENTIAL:
        return place
    # BOX-ON-3: the token check runs on the uncut name, and a name that
    # holds a token, its start or a long token run shows no name. The host
    # that the agent sent stays then.
    return AgentPlace(host=box_place_name(row.client_name) or place.host,
                      model=place.model, host_kind=BOX_HOST_KIND, role=place.role)


#: FORGE-W3. The runs of one member's connections in a window, one row for
#: each connection and machine, for the names of ``GET /agent-access/connections``.
#: ``pm_agent_runs_member`` (organization, member, created_at) serves it, and
#: RLS keeps it in the bound tenant. A press that no agent wrote on is no use.
_PLACE_USES_SQL = (
    "SELECT r.connection_id, r.agent_host, r.agent_host_kind,"
    "       max(r.last_agent_activity_at) AS newest,"
    # Task 7328: the sessions that work now. A run of no session counts alone.
    "       count(DISTINCT coalesce(r.session_key, CAST(r.id AS text))) FILTER ("
    "         WHERE r.status = 'in_progress'"
    "           AND r.last_agent_activity_at >= :live) AS live"
    "  FROM pm_agent_runs r"
    f" WHERE r.organization_id = {BOUND_ORG_SQL}"
    "   AND r.member_email = :me AND r.created_at >= :since"
    "   AND r.task_id IS NOT NULL"
    "   AND r.connection_id = ANY(CAST(:ids AS uuid[]))"
    "   AND r.last_agent_activity_at IS NOT NULL"
    " GROUP BY r.connection_id, r.agent_host, r.agent_host_kind"
)


async def place_uses(email: str, connection_ids: list[str], since: Any,
                     live: Any) -> list[Any]:
    """FORGE-W3. The runs of *email* on *connection_ids* since *since*, in ONE
    query in the tenant session. The member comes from the session of the
    caller, never from input. Display data only."""
    async with _tenant_session() as db:
        return list((await db.execute(text(_PLACE_USES_SQL), {
            "me": email.lower(), "ids": connection_ids, "since": since,
            "live": live})).fetchall())


#: Task 4594 (MCP-HOST). The place of the newest OTHER run of the same member,
#: client stamp and connection, in any status and with any session key, that
#: has a host. A connection is usually one machine. The stamp cannot tell two
#: machines apart (spec 3.12), so this is display data only. A terminal move
#: clears ``session_key`` (``_move_run``), so the key cannot find a finished
#: run. The model has its own read (:data:`_SESSION_MODEL_SQL`).
#: ``created_at >= :since`` bounds the read, so the
#: index ``pm_agent_runs_member`` (organization, member, created_at) serves
#: it. RLS keeps it in the bound tenant, and ``BOUND_ORG_SQL`` is defence in
#: depth.
_SESSION_PLACE_SQL = (
    "SELECT r.agent_host, r.agent_host_kind"
    "  FROM pm_agent_runs r"
    f" WHERE r.organization_id = {BOUND_ORG_SQL}"
    "   AND r.member_email = :me AND r.client_via = :via"
    "   AND r.created_at >= :since"
    "   AND r.task_id IS NOT NULL AND r.parent_run_id IS NULL"
    "   AND r.agent_host IS NOT NULL"
    "   AND r.connection_id = CAST(:cid AS uuid)"
    " ORDER BY r.created_at DESC, r.id DESC LIMIT 1"
)

#: Task 4594. The model of a run of the same session. It is a second read,
#: because the newest run of the connection may be of another lane.
_SESSION_MODEL_SQL = (
    "SELECT r.agent_model FROM pm_agent_runs r"
    f" WHERE r.organization_id = {BOUND_ORG_SQL}"
    "   AND r.member_email = :me AND r.client_via = :via"
    "   AND r.created_at >= :since"
    "   AND r.task_id IS NOT NULL AND r.parent_run_id IS NULL"
    "   AND r.agent_model IS NOT NULL"
    "   AND r.connection_id = CAST(:cid AS uuid)"
    "   AND r.session_key = CAST(:sk AS text)"
    " ORDER BY r.created_at DESC, r.id DESC LIMIT 1"
)

#: Task 4594. The read takes a run that is at most this many hours old.
SESSION_PLACE_CONNECTION_HOURS = 12


async def _session_place(db: Any, user: UserContext, place: AgentPlace, *,
                         via: str, child: bool = False) -> AgentPlace:
    """Task 4594 (MCP-HOST, owner 2026-11-30). A new run of an agent that sent
    no host takes the host and the kind of the newest OTHER run of the same
    member, client stamp and connection. That run is at most
    :data:`SESSION_PLACE_CONNECTION_HOURS` hours old, in any status.

    A null model fills only from a run of the same non-null session key,
    because one box token serves many lanes. The label is never inherited,
    because the claim gate reads it (``claim_gate.py``, LBB-2). The order of
    strength: the body, then the box name (:func:`_box_place`), then this
    read. It fills the host and the kind together, and only when both are
    ``None``. With *child*, only the host and the kind. A person's start gets
    no read. It reads other runs only, so a value that
    :func:`_clear_run_label` cleared stays cleared.

    Display data only: no gate, no holder rule and no session key reads it.
    Fence: ``test_agent_run_place_model_r8.py``.
    """
    if getattr(user, "agent", None) is None:
        return place
    connection = _agent_connection(user)
    if connection is None:
        return place
    session = _agent_session(user)
    host_open = place.host is None and place.host_kind is None
    model_open = place.model is None and not child and session is not None
    if not host_open and not model_open:
        return place
    binds = {
        "me": _member(user), "via": via, "sk": session, "cid": connection,
        "since": await _clock(db) - timedelta(hours=SESSION_PLACE_CONNECTION_HOURS),
    }
    host, kind, model = place.host, place.host_kind, place.model
    if host_open:
        row = (await db.execute(text(_SESSION_PLACE_SQL), binds)).fetchone()
        if row is not None:
            host, kind = row.agent_host, row.agent_host_kind
    if model_open:
        model = (await db.execute(text(_SESSION_MODEL_SQL), binds)).scalar()
    return AgentPlace(host=host, model=model, host_kind=kind, role=place.role)


def agent_label_of(user: UserContext, value: str | None) -> str | None:
    """SW-7b. The cleaned ``agent_label`` of the body of a claim or a start.

    Only a signed agent names its own session. So a person's body that names
    a label is 422. The label comes only from that body, never from a header,
    the token row or the connection.
    """
    if value is None:
        return None
    if getattr(user, "agent", None) is None:
        raise HTTPException(
            status_code=422, detail="Only an agent sends agent_label, the name of its session.",
        )
    return clean_agent_label(value)


def _handoff_of(note: HandoffIn | None) -> dict[str, Any] | None:
    """The cleaned handoff note, or ``None`` when it holds no text (SW-24).

    Each text is trimmed by :func:`_clean_body`, and an empty one is left out.
    ``left`` names work that remains, so a note with ``left`` and no ``next``
    is 422 with :data:`HANDOFF_NEEDS_NEXT`.
    """
    if note is None:
        return None
    clean: dict[str, Any] = {
        k: v for k in HANDOFF_KEYS if (v := _clean_body(getattr(note, k))) is not None}
    if "left" in clean and "next" not in clean:
        raise HTTPException(status_code=422, detail=HANDOFF_NEEDS_NEXT)
    # SW-118. A note with only `to` is a note too. The route adds the checked
    # `to` (:func:`handoff_to_of`) before it writes.
    return clean if clean or note.to is not None else None


#: SW-118. The words of the comment line of a taker, by kind. They name no
#: run, no session and no person, because each reader of the task reads the
#: comment. The map names the taker only to a viewer who may see it.
HANDOFF_TO_WORDS: dict[str, str] = {
    "run": "another agent", "lane": "another agent", "member": "a person",
}


def _handoff_body(note: dict[str, Any]) -> str:
    """The Markdown of the timeline comment of a handoff note. SW-118: a
    checked ``to`` adds one line of :data:`HANDOFF_TO_WORDS`, never its
    target."""
    labels = {"done": "Done", "left": "Left", "evidence": "Evidence", "next": "Next"}
    lines = [f"**{labels[k]}:** {note[k]}" for k in HANDOFF_KEYS if k in note]
    to = note.get("to")
    if isinstance(to, dict) and to.get("kind") in HANDOFF_TO_WORDS:
        lines.append(f"**Handed to:** {HANDOFF_TO_WORDS[to['kind']]}")
    return "\n".join(lines)


def _shown_content(content: Any) -> Any:
    """SW-118. *content* of an activity as each reader of the task gets it.
    The address of a ``member`` taker of a handoff note stays on the row and
    leaves as null, because the run read goes to each reader of the task. A
    run id and a lane label leave as they are."""
    if not isinstance(content, dict):
        return content
    note = content.get("handoff")
    to = note.get("to") if isinstance(note, dict) else None
    if not isinstance(to, dict) or to.get("kind") != "member":
        return content
    return {**content, "handoff": {**note, "to": {"kind": "member", "target": None}}}


def _check_link(value: str | None) -> str | None:
    link = (value or "").strip()
    if not link:
        return None
    if not link.lower().startswith("https://") or any(ch.isspace() for ch in link):
        raise HTTPException(status_code=422, detail="external_link must be an https link.")
    return link


def _jsonb(value: Any) -> str | None:
    return None if value is None else json.dumps(value, ensure_ascii=False)


def with_image_urls(content: Any) -> Any:
    """*content* of an activity with the ``url`` of each image (CIV-14b).

    The row keeps the id, the name, the type and the size of each image, and
    no url. The url is the cookie serve route (``attachments.served_url``),
    built at each read, so the path of the BFF never sits in the database.
    Any other content comes back as it is."""
    images = content.get("attachments") if isinstance(content, dict) else None
    if not isinstance(images, list):
        return content
    return {**content, "attachments": [
        {**item, "url": served_url(item.get("attachment_id"), str(item.get("name") or "image"))}
        for item in images if isinstance(item, dict)
    ]}


def _activity_out(row: Any) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "run_id": str(row.run_id),
        "task_id": str(row.task_id),
        "seq": int(row.seq),
        "type": row.type,
        "content": with_image_urls(_shown_content(from_jsonb(row.content) or {})),
        "content_metadata": from_jsonb(row.content_metadata),
        "ephemeral": bool(row.ephemeral),
        "signal": row.signal,
        "signal_metadata": from_jsonb(row.signal_metadata),
        "actor": row.actor,
        "actor_via": row.actor_via,
        "in_reply_to": wire(row.in_reply_to),
        "pm_activity_id": wire(row.pm_activity_id),
        "idempotency_key": row.idempotency_key,
        "created_at": wire(row.created_at),
        # SW-121 (spec §5.13.8 item 7). True or false on an answer that the
        # rule bound, else null. The agent reads it, and holds no copy of the
        # rule. It reads the stamp of the row, never the flag of today.
        "steers": steers_of(from_jsonb(row.content)) if row.type == "prompt" else None,
    }


#: SW-121a (Q24a, owner answer ``8e5baab5``). The organization roles that may
#: be a stand-in: a person whom an addressee lets answer for them. The create
#: reads them from the database (:data:`RANKED_SQL`), and the answer reads
#: them from the session (:func:`holds_stand_in_role`).
STAND_IN_ROLES: frozenset[str] = frozenset({"owner", "admin"})

#: SW-121a, rule 2 test 1. The active record that names the addressee as its
#: giver and the reader as its stand-in, in the bound org (FORCE RLS). No
#: chain: only ``giver = :giver`` counts (rule 3). The stand-in must still be
#: an active member of the bound org, read as :data:`RANKED_SQL` reads it, so
#: a member who left does not answer on a session that still says admin.
def _active_stand_in_where(giver: str, me: str | None, alias: str = "s") -> str:
    """SW-121e. The WHERE of an active record over the alias *alias* (default
    ``s``; the reader uses ``sis`` so it cannot shadow an outer ``s``): its giver
    is the SQL expression *giver*, and its stand-in is *me*. With *me* None,
    any stand-in of the giver (the pool of :func:`question_audience`). The
    one text of the write test (:data:`_ACTIVE_STAND_IN_SQL`) and of the
    reader test (:func:`answer_right_sql`)."""
    a = alias
    who = "" if me is None else f" AND {a}.stand_in = {me}"
    return (
        f" WHERE {a}.giver = {giver}{who} AND {a}.revoked_at IS NULL"
        f"   AND ({a}.expires_at IS NULL OR {a}.expires_at > now())"
        "   AND EXISTS (SELECT 1 FROM app_user su"
        f"     WHERE lower(su.email) = {a}.stand_in AND su.status = 'active'"
        f"      AND su.organization_id = {BOUND_ORG_SQL})"
    )


def _giver_only_sql(question: str) -> str:
    """SW-121e. The SQL twin of ``content.get(GIVER_ONLY_KEY)`` in
    :func:`_stand_in_test`: the question alias *question* holds a true mark."""
    falsy = ", ".join(f"'{v}'::jsonb" for v in ("null", "false", "0", '""', "[]", "{}"))
    return f"coalesce(({question}.content -> '{GIVER_ONLY_KEY}') NOT IN ({falsy}), false)"


def _not_before_reopen_sql(q: str) -> str:
    """SW-127 (``agent_coordination.md`` §5.13, FM 14). The elicitation alias
    *q* was not asked before the newest ``reopens`` marker (RA-4b) of its run:
    the member prompt that reopened a finished run. A finish ends the
    questions of a run, so after a reopen an old question is not open. A task
    reopen writes no marker, so the question of a run that it puts back stays
    open. A run that ended and did not reopen keeps its question: SW-117 lets
    another run wait on that dangling question.

    ONE text. :data:`_OPEN_ELICITATIONS_SQL` (the run wire, For me, the wait
    holder) and :func:`_newest_open_question` (the answer, the outside
    decision, the archive approval) both read it. Fence:
    ``tests/unit/test_agent_run_reopen_question_r8.py``."""
    return (
        f" AND NOT EXISTS (SELECT 1 FROM pm_agent_run_activities m"
        f"                  WHERE m.run_id = {q}.run_id AND m.type = 'prompt'"
        f"                    AND m.content ? 'reopens' AND m.seq > {q}.seq)"
    )


#: SW-122. The test of "the activity ``a`` is an open elicitation". ONE text:
#: :data:`_OPEN_ELICITATIONS_SQL` and :func:`open_question_sql` both read it.
_OPEN_ELICITATION_TEST = (
    "   AND a.type = 'elicitation'"
    "   AND NOT EXISTS (SELECT 1 FROM pm_agent_run_activities p"
    "                    WHERE p.run_id = a.run_id AND p.in_reply_to = a.id)"
    + _not_before_reopen_sql("a")
)


#: SW-121e2 (``agent_coordination.md`` §5.13.8, "The gone addressee"). The two
#: binds of :data:`_NEEDS_AGENT_REASON_SQL`. Each executor of
#: :data:`_RUN_SELECT` passes both (:func:`needs_agent_binds`). A missed bind
#: raises ``StatementError``. Fence: ``tests/unit/test_addressee_gone.py``.
ADDR_GONE_BIND = "addr_gone_on"
STAND_INS_BIND = "stand_ins_on"


def needs_agent_binds(organization_id: str | None) -> dict[str, bool]:
    """SW-121e2. The binds of :data:`_NEEDS_AGENT_REASON_SQL` for the org
    *organization_id*: ``AGENT_ANSWER_ADDRESSEE_ORGS``
    (:func:`filters.answer_addressee_only`) and ``AGENT_ANSWER_STAND_INS_ORGS``
    (:func:`filters.answer_stand_ins_on`). The org comes from the session or
    from :func:`acb_common.db.current_tenant`, never from request input (R5).
    With no org, both are false, so ``needs_agent`` is as on ``main``."""
    org = str(organization_id or "").strip() or None
    return {ADDR_GONE_BIND: answer_addressee_only(org),
            STAND_INS_BIND: answer_stand_ins_on(org)}


def _bound_needs_agent_binds() -> dict[str, bool]:
    """SW-121e2. :func:`needs_agent_binds` for the bound tenant of the
    session (``current_tenant``). The sweep opens ``tenant_session(org)`` and
    never calls ``bind_tenant``, so there ``current_tenant()`` is None and
    both binds are false. Its closers do not read ``needs_agent``."""
    return needs_agent_binds(current_tenant())


def _active_member_sql(address: str) -> str:
    """SW-121e2. The SQL expression *address* names an active ``app_user`` of
    the bound org. The text of the member arm of :data:`_ASK_FOR_SQL`."""
    return (
        "EXISTS (SELECT 1 FROM app_user gu"
        f" WHERE lower(gu.email) = {address} AND gu.status = 'active'"
        f"  AND gu.organization_id = {BOUND_ORG_SQL})"
    )


def _stand_in_role_sql(stand_in: str) -> str:
    """SW-121e2. The SQL expression *stand_in* holds a role of
    :data:`STAND_IN_ROLES` in the bound org, read from the database as
    :func:`ranked_sql` reads it. A list read has no ``:me``, so the roles are
    an SQL literal and not a bind."""
    roles = ", ".join(f"'{r}'" for r in sorted(STAND_IN_ROLES))
    return (
        "EXISTS (SELECT 1 FROM app_user gr"
        "   JOIN user_role gur ON gur.user_id = gr.id"
        "   JOIN org_role gro ON gro.id = gur.role_id"
        f"  WHERE lower(gr.email) = {stand_in} AND gr.status = 'active'"
        f"   AND gr.organization_id = {BOUND_ORG_SQL}"
        "   AND gro.organization_id = gr.organization_id"
        f"   AND gro.slug IN ({roles}))"
    )


def _live_stand_in_sql(giver: str, member: str) -> str:
    """SW-121e2. An active record names the SQL expression *giver* as its
    giver (:func:`_active_stand_in_where`, the one record test), and its
    stand-in holds a stand-in role and is not the run's member *member*
    (Q24h). The test "can open the task" runs on the single read only."""
    return (
        "EXISTS (SELECT 1 FROM pm_answer_stand_ins gs"
        + _active_stand_in_where(giver, None, "gs")
        + f" AND {_stand_in_role_sql('gs.stand_in')}"
        f" AND gs.stand_in <> lower({member}))"
    )


def addressee_gone_sql(run: str, stand_ins: str = f":{STAND_INS_BIND}") -> str:
    """SW-121e2. True when the newest open question of the run alias *run*
    names a person (:func:`filters.addressee_sql`) and nobody of the
    question can answer it in the bound org:

    * the addressee has no active ``app_user``,
    * the person in ``also_for`` has no active ``app_user``, and
    * with *stand_ins* true, no stand-in of the addressee passes
      :func:`_live_stand_in_sql`, or the question is ``giver_only``.

    A question with no ``for`` is never gone. The single read adds the test
    "can open the task" in Python (:func:`_gone_on_single_read`)."""
    giver = addressee_sql("gq")
    also = f"lower(nullif(gq.content ->> '{ALSO_FOR_KEY}', ''))"
    test = (
        f"coalesce({giver}, '') <> ''"
        f" AND NOT {_active_member_sql(giver)}"
        f" AND NOT {_active_member_sql(also)}"
        f" AND NOT ({stand_ins} AND NOT {_giver_only_sql('gq')}"
        f"          AND {_live_stand_in_sql(giver, f'{run}.member_email')})"
    )
    return (
        "EXISTS (SELECT 1 FROM (SELECT a.id, a.run_id, a.content"
        "   FROM pm_agent_run_activities a"
        f"  WHERE a.run_id = {run}.id" + _OPEN_ELICITATION_TEST
        + "  ORDER BY a.seq DESC LIMIT 1) gq"
        f" WHERE {test})"
    )


#: SW-121e2. The statuses of a run whose question can be gone. A question
#: moves its run to ``awaiting`` (``_MOVES``). ONE text for the arm of
#: :data:`_NEEDS_AGENT_REASON_SQL` and for the key of :func:`_runs_out`.
GONE_STATUSES: tuple[str, ...] = ("in_progress", "awaiting")
_GONE_STATUSES = ", ".join(f"'{s}'" for s in GONE_STATUSES)

#: ``needs_agent``: the reason that a run waits for an agent, or NULL. ONE
#: text for the filter ``needs_agent=true`` (:data:`_NEEDS_AGENT_SQL`) and for
#: the field of the runs wire, so the two cannot disagree.
#:
#: * ``queued``: a ``created`` run (a member queued work, EA-12d).
#: * ``stopping``: a member pressed Stop.
#: * ``answered``: the RAW answered rule (``filters.AGENT_RUN_ANSWER_WAITS_SQL``).
#:   SW-10a: the derived state of such a run reads ``stale`` after five
#:   minutes (spec §12.6), and this reason still says ``answered``, so
#:   ``my_work`` keeps offering the answer as ``run_answered``.
#: * ``stranded``: SW-10a. The sweep nudged the member about this run, and no
#:   activity came since (``filters.open_strand_sql``). Derived from the
#:   ``pm_agent_run_strands`` table, with no column on the run.
#: * ``addressee_gone``: SW-121e2. With ``AGENT_ANSWER_ADDRESSEE_ORGS`` on
#:   (``:addr_gone_on``), nobody can answer the open question of an open
#:   run (:func:`addressee_gone_sql`). A question moves its run to
#:   ``awaiting`` (``_MOVES``), so the arm reads ``awaiting`` as well as the
#:   ``in_progress`` of the spec text. It comes after
#:   ``answered`` and ``stranded``, so those win. The text binds
#:   ``:addr_gone_on`` and ``:stand_ins_on`` (:func:`needs_agent_binds`).
_NEEDS_AGENT_REASON_SQL = (
    "(CASE WHEN r.status = 'created' THEN 'queued'"
    " WHEN r.status = 'stopping' THEN 'stopping'"
    f" WHEN r.status = 'in_progress' AND {AGENT_RUN_ANSWER_WAITS_SQL} THEN 'answered'"
    f" WHEN {open_strand_sql('r')} THEN 'stranded'"
    f" WHEN r.status IN ({_GONE_STATUSES}) AND :{ADDR_GONE_BIND}"
    f"  AND {addressee_gone_sql('r')} THEN 'addressee_gone'"
    " END)"
)

#: ``needs_agent=true``: a run the agent must act on. A ``created`` run, a
#: ``stopping`` run, a run whose answer waits, or a stranded run (SW-10a).
_NEEDS_AGENT_SQL = f"({_NEEDS_AGENT_REASON_SQL} IS NOT NULL)"

#: SW-50 (``agent_coordination.md`` §3.10.4). The box of the run ``r``: the
#: name of its connection when that connection is a box token
#: (``credential = 'box'``), of the same organization as the run, and not
#: revoked or expired (:func:`filters.connection_gone_sql`). Else NULL. The
#: server reads its own record of the connection, never a word of the agent.
#: The organization arm is defence in depth beside FORCE RLS. Display data
#: only: no gate, holder rule or visibility helper reads it. Fence:
#: ``tests/unit/test_agent_run_box_r8.py``.
_RUN_BOX_SQL = (
    f"(CASE WHEN NOT {connection_gone_sql('r')} THEN"
    " (SELECT bx.client_name FROM agent_connection bx"
    "   WHERE bx.id = r.connection_id"
    "     AND bx.organization_id = r.organization_id"
    f"     AND bx.credential = '{agent_oauth.BOX_CREDENTIAL}')"
    " END)"
)

#: EA-14a: every read of a run also carries ``idle_s`` (the seconds since its
#: life clock, ``filters.run_idle_s_sql``, for the lease) and the display
#: name of its member. SW-10a:
#: and ``needs_agent``, the reason it waits for an agent.
#:
#: H-409 item 3 (task 748): the join to the org of the bound session
#: (``filters.BOUND_ORG_SQL``) is defence in depth beside FORCE RLS. It is in
#: the prefix, so each read that starts with it holds it, and the prefix
#: keeps no WHERE of its own. Task 3887: ``box_checked``
#: (``filters.box_checked_sql``) feeds ``host_source`` of the wire. It is
#: display data, and no WHERE, gate or holder rule reads it.
_RUN_SELECT = (
    f"SELECT r.*, {AGENT_RUN_STATE_SQL} AS state, "
    f" {_NEEDS_AGENT_REASON_SQL} AS needs_agent, "
    f" {run_idle_s_sql('r')} AS idle_s, "
    f" {connection_gone_sql('r')} AS connection_gone, "
    f" {box_checked_sql('r')} AS box_checked, "
    f" {_RUN_BOX_SQL} AS box, "
    " (SELECT u.display_name FROM app_user u"
    "   WHERE lower(u.email) = lower(r.member_email) LIMIT 1) AS member_name "
    "FROM pm_agent_runs r"
    f" JOIN (SELECT {BOUND_ORG_SQL} AS id) bound_org ON r.organization_id = bound_org.id"
)

def question_cols(alias: str) -> str:
    """Task 5284. The columns of a question row over the alias *alias*: the
    row, and ``addressee``, the person it is for by the one text of
    :func:`filters.addressee_sql`. :func:`addressee_of` reads that column.
    Each read of a question that feeds :func:`addressee_of` selects these."""
    return f"{alias}.*, {addressee_sql(alias)} AS addressee"


_OPEN_ELICITATIONS_SQL = (
    "SELECT DISTINCT ON (a.run_id) " + question_cols("a") +
    "  FROM pm_agent_run_activities a"
    " WHERE a.run_id = ANY(CAST(:ids AS uuid[]))"
    + _OPEN_ELICITATION_TEST
    + " ORDER BY a.run_id, a.seq DESC"
)


def open_question_sql(run_id: str) -> str:
    """SW-122. True when the run whose id is the SQL expression *run_id* has an
    open elicitation, as :data:`_OPEN_ELICITATIONS_SQL` finds it. For me keeps
    a run only when that read finds its question, so :func:`waits_on_sql` needs
    the same test in SQL."""
    return (
        "EXISTS (SELECT 1 FROM pm_agent_run_activities a"
        f" WHERE a.run_id = {run_id}" + _OPEN_ELICITATION_TEST + ")"
    )


_LATEST_EPHEMERAL_SQL = """
SELECT DISTINCT ON (a.run_id) a.*
  FROM pm_agent_run_activities a
 WHERE a.run_id = ANY(CAST(:ids AS uuid[])) AND a.ephemeral
 ORDER BY a.run_id, a.seq DESC
"""

#: SW-10a (spec §12.6). The open strand of each run, for ``stranded`` on the
#: runs wire. The one text lives in ``filters`` (task 1045d), because the
#: task row reads it too.
_OPEN_STRANDS_SQL = OPEN_STRANDS_SQL


#: Task 1045a. The note of the newest waiting line of each run. Any later
#: activity clears the wait, so while a run reads ``waiting`` this row is the
#: line that set it.
_WAITING_NOTES_SQL = """
SELECT DISTINCT ON (a.run_id) a.run_id, a.content->'waiting'->>'note' AS note
  FROM pm_agent_run_activities a
 WHERE a.run_id = ANY(CAST(:ids AS uuid[])) AND a.content ? 'waiting'
 ORDER BY a.run_id, a.seq DESC
"""


def _waiting_out(row: Any, notes: dict[str, Any]) -> dict[str, Any] | None:
    """``waiting`` of one run on the wire (task 1045a): ``{on, until, note}``
    while the run reads ``waiting``, else ``None``. The note is the agent's
    own text, and the edge sends it on as untrusted text."""
    found = waiting_of(getattr(row, "state", None), getattr(row, "waiting_on", None),
                       getattr(row, "waiting_until", None))
    if found is None:
        return None
    return {**found, "note": notes.get(str(row.id))}


def _host_source_out(row: Any) -> str | None:
    """Task 3887. ``host_source`` of one run on the wire, by the one rule
    :func:`filters.host_source_of`. The row is of :data:`_RUN_SELECT`, which
    carries ``box_checked``. A kind outside :data:`AGENT_HOST_KINDS` counts
    as no kind, as on the map read."""
    host = getattr(row, "agent_host", None) or None
    kind = getattr(row, "agent_host_kind", None)
    return host_source_of(host, kind if kind in AGENT_HOST_KINDS else None,
                          getattr(row, "box_checked", None))


#: The shape of one open strand. The one builder lives in ``filters``.
_stranded_out = stranded_of


#: SW-121e2. The key of ``open_elicitation`` on the runs wire: nobody can
#: answer the question (:func:`addressee_gone_sql`). Present only with
#: ``AGENT_ANSWER_ADDRESSEE_ORGS`` on for the run's org, so a flag-off wire
#: is unchanged.
ADDRESSEE_GONE_KEY = "addressee_gone"

#: SW-121e2. The ``needs_agent`` value of a run whose question nobody can
#: answer. The SQL arm of :data:`_NEEDS_AGENT_REASON_SQL` writes it, and so
#: does the single read (:func:`_gone_on_single_read`).
NEEDS_AGENT_ADDRESSEE_GONE = "addressee_gone"


def _gone_runs_sql() -> str:
    """SW-121e2. The runs of ``:ids`` whose open question nobody can answer,
    by the one text of :data:`_NEEDS_AGENT_REASON_SQL`."""
    return (f"SELECT r.id FROM pm_agent_runs r"
            f" WHERE r.id = ANY(CAST(:ids AS uuid[])) AND r.task_id IS NOT NULL"
            f" AND r.status IN ({_GONE_STATUSES}) AND {addressee_gone_sql('r')}")


async def gone_run_ids(db: Any, run_ids: list[str]) -> set[str] | None:
    """SW-121e3 (task 6002). The runs of *run_ids* whose open question nobody
    can answer, by :func:`_gone_runs_sql`, the one text. The list of
    ``agent_questions.py`` reads it. The org is the bound tenant of the
    session (:func:`_bound_needs_agent_binds`), never request input (R5).
    ``None`` when ``AGENT_ANSWER_ADDRESSEE_ORGS`` does not hold the org, so
    the caller sends no key and a flag-off wire is the wire of ``main``."""
    binds = _bound_needs_agent_binds()
    if not binds[ADDR_GONE_BIND]:
        return None
    if not run_ids:
        return set()
    found = await db.execute(
        text(_gone_runs_sql()),
        {"ids": list(run_ids), STAND_INS_BIND: binds[STAND_INS_BIND]},
    )
    return {str(row.id) for row in found.fetchall()}


async def _runs_out(db: Any, rows: list[Any]) -> list[dict[str, Any]]:
    """The wire shape of each run, with its derived ``state``, its open
    elicitation, its newest ephemeral line and its open strand (SW-10a).
    Three queries for the list."""
    ids = [str(r.id) for r in rows]
    questions: dict[str, dict[str, Any]] = {}
    lines: dict[str, dict[str, Any]] = {}
    strands: dict[str, Any] = {}
    notes: dict[str, Any] = {}
    answers: dict[str, dict[str, Any]] = {}
    # LIMIT-1b (§3.12.20): the paused word of each run, only while
    # AGENT_LIMIT_ALERTS_ORGS holds the org, so a flag-off wire is unchanged.
    limits_on = bool(ids) and limit_pause.limits_on()
    paused = await limit_pause.paused_marks(db, ids) if limits_on else {}
    # SW-64b (task 5620): "Steer not read", only while AGENT_NOTICES_ORGS holds
    # the bound org, so a flag-off wire is unchanged. A lazy import: the
    # notices module imports this one.
    from gateway.routes.projects import agent_notices
    steer = await agent_notices.steer_unread_of(db, ids) if ids else None
    if ids:
        for found in (await db.execute(text(_OPEN_ELICITATIONS_SQL), {"ids": ids})).fetchall():
            questions[str(found.run_id)] = _activity_out(found)
        for found in (await db.execute(text(_LATEST_EPHEMERAL_SQL), {"ids": ids})).fetchall():
            lines[str(found.run_id)] = _activity_out(found)
        for found in (await db.execute(text(_OPEN_STRANDS_SQL), {"ids": ids})).fetchall():
            strands[str(found.run_id)] = found
        waits = [str(r.id) for r in rows if getattr(r, "state", None) == "waiting"]
        if waits:
            for found in (await db.execute(text(_WAITING_NOTES_SQL), {"ids": waits})).fetchall():
                notes[str(found.run_id)] = found.note
        # SW-121e2: the gone addressee, only with AGENT_ANSWER_ADDRESSEE_ORGS on
        # for the org of the run's row (R5), so a flag-off wire is unchanged.
        gone_binds = needs_agent_binds(str(getattr(rows[0], "organization_id", "") or ""))
        if gone_binds[ADDR_GONE_BIND] and questions:
            gone = {str(found.id) for found in (await db.execute(
                text(_gone_runs_sql()),
                {"ids": list(questions), STAND_INS_BIND: gone_binds[STAND_INS_BIND]},
            )).fetchall()}
            for run_key, question in questions.items():
                question[ADDRESSEE_GONE_KEY] = run_key in gone
        if answer_change_enabled():
            for found in (await db.execute(
                text(live_answer_sql("p.run_id = ANY(CAST(:ids AS uuid[]))")),
                {"ids": ids, "addressee_only": _addressee_only_of(rows[0])},
            )).fetchall():
                answers[str(found.run_id)] = {
                    "id": str(found.id), "seq": int(found.seq),
                    "changeable": bool(found.changeable),
                    # SW-121 item 5: who answered, as whom, and for whom, with
                    # `steers` (item 7). Null on a row from before the stamp.
                    "by": found.by, "answered_as": found.answered_as,
                    "on_behalf_of": found.on_behalf_of, "steers": found.steers,
                }
    out: list[dict[str, Any]] = []
    for row in rows:
        key = str(row.id)
        strand = strands.get(key)
        out.append({
            "id": key,
            "task_id": str(row.task_id),
            "member_email": row.member_email,
            # EA-14a: the name for "Held by <member> via <client>", and whether
            # the lease ended (the run no longer keeps its task).
            "member_name": getattr(row, "member_name", None) or row.member_email,
            "lease_expired": bool(
                row.status in OPEN_STATUSES
                and getattr(row, "idle_s", None) is not None
                and lease_expired(row.status, float(row.idle_s))
            ),
            # SW-4: the holder-free answer of the gate and of `held_by.stale`
            # (`filters.holder_free`): the lease ended, or the connection is
            # revoked or expired. The panel reads this, not `lease_expired`.
            "holder_free": bool(
                row.status in OPEN_STATUSES
                and getattr(row, "idle_s", None) is not None
                and holder_free(row.status, float(row.idle_s),
                                getattr(row, "connection_gone", False) is True)
            ),
            "connection_id": wire(row.connection_id),
            # SW-7: the MCP session key, so `my_work` keeps this session's
            # runs. The key alone is no credential: it binds only together
            # with the member and the connection of the signed call. On
            # 2025-11-25 the edge verifies the HMAC of the session id before
            # it signs a key in (spec §12.5). On 2026-07-28 a bearer can name
            # its own key through the header Metorite-Session (EA-3c-5, spec
            # §12.5a), so the key has the trust of that bearer only.
            "session_key": getattr(row, "session_key", None),
            "client_via": row.client_via,
            # EA-13d: the curated name and the verified host of the stamp, for
            # the run pill "<client_name> · <host>". The name comes from the one
            # map `CLIENT_LABELS`, never from the self-declared client name.
            "client_name": agent_oauth.client_label(row.client_via),
            "client_host": agent_oauth.client_host(row.client_via),
            # SW-7b: the label that the agent gave its session, for "Claude
            # Code (backend-worker-3)". Display data only: no gate reads it,
            # and the edge sends it on as untrusted text.
            "agent_label": getattr(row, "agent_label", None),
            # SW-104: the machine, its kind and the model of the session, as
            # the agent or its box token reported them. Display data only.
            "agent_host": agent_oauth.host_shown(getattr(row, "agent_host", None)),
            "agent_model": getattr(row, "agent_model", None),
            "agent_host_kind": getattr(row, "agent_host_kind", None),
            # Task 3887 (SW-106): ``checked`` when the run's own connection
            # is a box token of its organization, ``reported`` for an agent's
            # machine, else None. The one rule of the map read. Display data
            # only: no gate, holder rule or WHERE reads it.
            "host_source": _host_source_out(row),
            # SW-50: the box that the run runs on, from the server's own record
            # of the connection (`_RUN_BOX_SQL`), or None. A revoked or
            # expired box token reads None. Display data only.
            "box": box_place_name(getattr(row, "box", None)),
            # SW-59a: the role of the session, one of AGENT_RUN_ROLES or
            # None. Display data only: it grants nothing.
            "role": getattr(row, "role", None),
            # SW-107: the run that dispatched this one, an id or None. The
            # gateway checked it on the write. Display data only.
            "dispatched_by_run_id": wire(getattr(row, "dispatched_by_run_id", None)),
            # SW-39: `run`, or `child` for a sub-agent, and its parent run.
            # A task run is always `run` with no parent: a child has no task,
            # so no task-run read returns one (`child_run_out` shows it).
            "kind": getattr(row, "kind", None) or "run",
            "parent_run_id": wire(getattr(row, "parent_run_id", None)),
            "status": row.status,
            "state": row.state,
            "started_by": row.started_by,
            "created_at": wire(row.created_at),
            "started_at": wire(row.started_at),
            "ended_at": wire(row.ended_at),
            "stopped_at": wire(row.stopped_at),
            "stopped_by": row.stopped_by,
            "external_link": row.external_link,
            "last_activity_at": wire(row.last_activity_at),
            "last_agent_activity_at": wire(row.last_agent_activity_at),
            "error_metadata": from_jsonb(row.error_metadata),
            "open_elicitation": questions.get(key) if row.status in OPEN_STATUSES else None,
            "latest_ephemeral": lines.get(key),
            # SW-10a (spec §12.6): why the run waits for an agent, and the
            # open strand that the sweep found, if any.
            "needs_agent": getattr(row, "needs_agent", None),
            "stranded": (_stranded_out(strand, getattr(row, "idle_s", None))
                         if strand is not None else None),
            # Task 1045a (agent_coordination.md §3.2): the wait of a run that
            # reads `waiting`, else null.
            "waiting": _waiting_out(row, notes),
            # SW-32 (task 1049): the checklist that the agent keeps, or null.
            "plan": from_jsonb(getattr(row, "plan", None)),
        })
        if answer_change_enabled():
            # SW-43. Only with the flag on, so a flag-off wire is unchanged.
            out[-1]["answer"] = answers.get(key)
        if limits_on:
            # LIMIT-1b: `usage_limit`, `credits_out`, `signed_out` or null. Display data
            # only: no gate, holder rule or visibility helper reads it.
            # FLEET-4: `paused_resets_at` is the future reset of a
            # subscription limit, or null.
            out[-1]["paused_limit"], out[-1]["paused_resets_at"] = paused.get(key, (None, None))
        if steer is not None:
            # SW-64b: the count and the oldest time of the unread steers that
            # are 10 minutes old. Display data only. No body, no sender.
            out[-1][agent_notices.STEER_UNREAD_KEY] = steer.get(
                key, {"count": 0, "oldest_at": None})
    return out


#: MCP-P1b-1 (AD-16). A run has ONE subject: a task, or an app (migration
#: ``pm_agent_runs_app_subject``). Each read of this module names the task
#: subject, so an app run never shows in the runs list, the pill, the board,
#: ``my_work``, Needs attention or the sweep. Fence:
#: ``test_every_pm_agent_runs_query_names_its_subject``.
_LOAD_TASK_RUN_SQL = f"{_RUN_SELECT} WHERE r.id = CAST(:rid AS uuid) AND r.task_id IS NOT NULL"
#: The load of an app run, for ``gateway/app_requests.py`` only.
_LOAD_APP_RUN_SQL = f"{_RUN_SELECT} WHERE r.id = CAST(:rid AS uuid) AND r.app IS NOT NULL"


async def _load_run(db: Any, run_id: str, *, app: bool = False) -> Any:
    """One run by id, or 404. A task run, or with *app* an app run. A run of
    the other subject is 404, never a 500 on its NULL task."""
    row = (await db.execute(
        text(_LOAD_APP_RUN_SQL if app else _LOAD_TASK_RUN_SQL),
        {"rid": run_id, **_bound_needs_agent_binds()},
    )).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Agent run not found")
    return row


async def _load_visible_run(db: Any, user: UserContext, run_id: str) -> Any:
    """One run whose task the caller may see, or 404 for both "no such run"
    and "not yours" (R6)."""
    row = await _load_run(db, run_id)
    vis = await resolve_visibility(db, user)
    try:
        await load_visible_task(db, vis, str(row.task_id))
    except HTTPException as exc:
        raise HTTPException(status_code=404, detail="Agent run not found") from exc
    return row


#: The lock of one run of each subject (EA12-5, MCP-P1b-1).
_LOCK_TASK_RUN_SQL = (
    "SELECT id FROM pm_agent_runs WHERE id = CAST(:rid AS uuid)"
    " AND task_id IS NOT NULL FOR UPDATE"
)
_LOCK_APP_RUN_SQL = (
    "SELECT id FROM pm_agent_runs WHERE id = CAST(:rid AS uuid)"
    " AND app IS NOT NULL FOR UPDATE"
)


async def _lock_run(db: Any, run_id: str, *, app: bool = False) -> Any:
    """The run row, locked for this transaction (EA12-5). *app* locks an app
    run (MCP-P1b-1). A run of the other subject takes no lock and is 404."""
    await db.execute(
        text(_LOCK_APP_RUN_SQL if app else _LOCK_TASK_RUN_SQL), {"rid": run_id},
    )
    return await _load_run(db, run_id, app=app)


#: SW-64. The run that a steer names: a task run, or a child run with the id
#: of its parent. The bound org reads the row (FORCE RLS). This module holds
#: the read, because only it names the child columns (SW-39).
_STEER_TARGET_SQL = (
    "SELECT r.id, CASE WHEN r.kind = 'child' THEN r.parent_run_id END AS parent_id"
    "  FROM pm_agent_runs r"
    " WHERE r.id = CAST(:rid AS uuid)"
    "   AND (r.task_id IS NOT NULL OR r.kind = 'child')"
)


async def steer_target(db: Any, run_id: str) -> tuple[bool, str | None]:
    """SW-64. ``(found, parent)``: *found* is False for no such run, and
    *parent* is the id of the parent run when *run_id* is a child run. The
    caller checks the visibility of the run that it steers."""
    row = (await db.execute(text(_STEER_TARGET_SQL), {"rid": run_id})).fetchone()
    if row is None:
        return False, None
    return True, (str(row.parent_id) if row.parent_id else None)


async def _clock(db: Any) -> Any:
    """One instant, read after the lock. ``now()`` is the start of the
    transaction, and a write that waited on the lock would stamp a time
    before the write it waited for. So ``answered`` would lie."""
    return (await db.execute(text("SELECT clock_timestamp()"))).scalar()


# ── Validation of one activity ──────────────────────────────────────────────


def _validate(payload: ActivityIn, *, agent: bool) -> None:
    """Refuse an activity that its writer may not send, or a field that its
    type does not take. Every refusal is 422 (R2)."""
    kind = payload.type
    if agent and kind not in AGENT_TYPES:
        raise HTTPException(status_code=422, detail="An agent cannot write a prompt.")
    if not agent and kind != "prompt":
        raise HTTPException(status_code=422, detail="A member writes a prompt only.")
    _validate_fields(payload)
    body = _clean_body(payload.body)
    if kind in ("thought", "response", "elicitation", "error") and not body:
        raise HTTPException(status_code=422, detail=f"A {kind} needs a body.")
    if kind == "action":
        _validate_action(payload)
    if kind == "elicitation" and payload.options is not None:
        ids = [o.id for o in payload.options]
        if len(set(ids)) != len(ids):
            raise HTTPException(status_code=422, detail="Each option needs its own id.")
        if sum(1 for o in payload.options if o.recommended) > 1:
            raise HTTPException(status_code=422, detail="At most one option is recommended.")
    if kind == "prompt":
        if payload.signal == "stop":
            if payload.selected is not None:
                raise HTTPException(status_code=422, detail="A stop carries no selected.")
        elif not body and not payload.selected:
            raise HTTPException(status_code=422, detail="A prompt needs selected, a body or both.")


def _validate_fields(payload: ActivityIn) -> None:
    """Each optional field belongs to one type."""
    kind = payload.type
    if payload.signal is not None and kind != "prompt":
        raise HTTPException(status_code=422, detail="Only a prompt carries a signal.")
    if (payload.options is not None or payload.allow_multiple is not None) and kind != "elicitation":
        raise HTTPException(status_code=422, detail="Only an elicitation carries options.")
    if payload.selected is not None and kind != "prompt":
        raise HTTPException(status_code=422, detail="Only a prompt carries selected.")
    if (payload.action is not None or payload.parameters is not None) and kind != "action":
        raise HTTPException(status_code=422, detail="Only an action carries action and parameters.")
    if payload.attachment_ids is not None and kind not in agent_oauth.IMAGE_ACTIVITY_TYPES:
        # CIV-14b: the card draws images on a question and on the line of the
        # newest thought or action only. A response or an error becomes a
        # comment, which draws no image, so it would store images that no one
        # sees. A person attaches in the Files tab, so a prompt takes none.
        raise HTTPException(status_code=422, detail={
            "error": ATTACHMENTS_NOT_ON_TYPE,
            "message": "Only a thought, an action or an elicitation carries attachment_ids.",
        })
    if payload.waiting is not None:
        _validate_waiting(payload)
    if payload.ask_for is not None and kind != "elicitation":
        # AP-16: only a question waits on a person, so only a question names one.
        raise HTTPException(status_code=422, detail="Only an elicitation carries for.")
    if payload.giver_only is not None and (kind != "elicitation" or payload.ask_for is None):
        # SW-121a: only an addressed question has a giver to keep it.
        raise HTTPException(status_code=422, detail="Only an elicitation with for carries giver_only.")
    if payload.also_for is not None and (kind != "elicitation" or payload.ask_for is None):
        # SW-121f: the second person stands beside the first, never alone.
        raise HTTPException(status_code=422, detail="Only an elicitation with for carries also_for.")
    if payload.also_for is not None and payload.giver_only is not None:
        # SW-121f, the orchestrator reading of Q24c: a flag flip, a production
        # act, money or identity stays with the person in `for` alone. So a
        # question with `giver_only` names no second person.
        raise HTTPException(status_code=422, detail=ALSO_FOR_GIVER_ONLY_REFUSAL)


def _validate_waiting(payload: ActivityIn) -> None:
    """Task 1045a. A wait goes on an agent ``thought``, ``action`` or
    ``response``. A question waits on a person through ``awaiting``, and an
    error ends the run, so neither takes a wait. The wait never passes the
    cap (D140.8): 120 minutes, or the lease when it is shorter."""
    if payload.type not in ("thought", "action", "response"):
        raise HTTPException(
            status_code=422, detail="Only a thought, an action or a response carries waiting.",
        )
    cap = agent_run_waiting_cap_min()
    if payload.waiting is not None and payload.waiting.until_minutes > cap:
        raise HTTPException(status_code=422, detail={
            "error": WAITING_TOO_LONG,
            "message": f"until_minutes is at most {cap}, one lease.",
        })


def _validate_action(payload: ActivityIn) -> None:
    """A tool name, and a flat map of strings that is not too large."""
    if not payload.action or not _ACTION_NAME.fullmatch(payload.action):
        raise HTTPException(status_code=422, detail="An action needs an action name.")
    params = payload.parameters or {}
    if len(params) > MAX_PARAMETERS or any(
        not key or len(key) > MAX_PARAMETER_KEY or len(value) > MAX_PARAMETER_VALUE
        for key, value in params.items()
    ):
        raise HTTPException(status_code=422, detail="The action parameters are too large.")


def _comment_body(kind: str, content: dict[str, Any], signal_meta: dict | None, *,
                  giver_name: str | None = None) -> str:
    """The Markdown of the timeline comment. An elicitation lists its options,
    so a reader with no card still sees the choices. SW-121a: *giver_name* is
    the display name of the addressee of a stand-in answer
    (:func:`_giver_name`)."""
    body = str(content.get("body") or "")
    if kind == "elicitation":
        lines = [body]
        options = (signal_meta or {}).get("options") or []
        if options:
            many = (signal_meta or {}).get("allow_multiple")
            lines.append("")
            lines.append("Choose one or more:" if many else "Choose one:")
            for option in options:
                line = f"- **{option['label']}**"
                if option.get("description"):
                    line += f" — {option['description']}"
                if option.get("recommended"):
                    line += " (recommended)"
                lines.append(line)
        return "\n".join(lines)
    if kind == "error":
        return f"**Agent error:** {body}"
    if kind == "prompt":
        if content.get("withdraws"):
            return "Withdrew the answer"
        if content.get("signal") == "stop":
            return "Stopped the agent run." + (f"\n\n{body}" if body else "")
        labels = content.get("labels") or []
        # SW-121a: the answer of a stand-in names the addressee.
        giver = _stand_in_giver(content)
        head = f"Answered for {giver_name or giver}" if giver else "Answered"
        answer = f"{head}: {', '.join(labels)}" if labels else (head if giver else "")
        return "\n\n".join(part for part in (answer, body) if part)
    return body


# ── The one write path of an activity ───────────────────────────────────────


async def _existing_activity(db: Any, run_id: str, key: str | None) -> Any | None:
    if not key:
        return None
    return (await db.execute(
        text(
            "SELECT * FROM pm_agent_run_activities "
            " WHERE run_id = CAST(:rid AS uuid) AND idempotency_key = :key"
        ),
        {"rid": run_id, "key": key},
    )).fetchone()


async def _newest_open_question(db: Any, run_id: str) -> Any | None:
    """The newest elicitation of the run that no prompt answers (EA12-7).

    SW-127 (FM 14). The prompt that reopens a finished run answers nothing:
    ``ended_at`` is still set while :func:`_answer` runs, and a question from
    before it is not open here. After the reopen, :func:`_not_before_reopen_sql`
    keeps a later prompt off the old question, until the agent asks again.
    Only a ``completed`` run takes a prompt (:func:`transition`), so the
    ``ended_at`` arm binds that reopening prompt alone.
    """
    return (await db.execute(
        text(
            f"SELECT {question_cols('a')} FROM pm_agent_run_activities a "
            " WHERE a.run_id = CAST(:rid AS uuid) AND a.type = 'elicitation' "
            "   AND NOT EXISTS (SELECT 1 FROM pm_agent_run_activities p "
            "                    WHERE p.run_id = a.run_id AND p.in_reply_to = a.id) "
            + "   AND NOT EXISTS (SELECT 1 FROM pm_agent_runs e "
            "                    WHERE e.id = a.run_id AND e.task_id IS NOT NULL "
            "                      AND e.ended_at IS NOT NULL "
            "                      AND a.created_at <= e.ended_at) "
            + _not_before_reopen_sql("a")
            + " ORDER BY a.seq DESC LIMIT 1"
        ),
        {"rid": run_id},
    )).fetchone()


async def _has_answered_select(db: Any, run_id: str) -> bool:
    """Whether the newest elicitation of the run is a ``select`` that a
    prompt already answers."""
    newest = (await db.execute(
        text(
            "SELECT a.signal, EXISTS (SELECT 1 FROM pm_agent_run_activities p "
            "                          WHERE p.run_id = a.run_id AND p.in_reply_to = a.id) "
            "       AS answered "
            "  FROM pm_agent_run_activities a "
            " WHERE a.run_id = CAST(:rid AS uuid) AND a.type = 'elicitation' "
            " ORDER BY a.seq DESC LIMIT 1"
        ),
        {"rid": run_id},
    )).fetchone()
    return newest is not None and newest.signal == "select" and bool(newest.answered)


async def _answer(
    db: Any, run_id: str, content: dict[str, Any], selected: list[str] | None,
    *, typed: bool = False, status: str | None = None,
) -> tuple[str | None, dict[str, Any] | None]:
    """``(in_reply_to, content_metadata)`` of a member prompt (EA12-7).

    The server sets ``in_reply_to`` to the newest unanswered elicitation, and
    never takes it from input. ``selected`` is valid only on a ``select``: the
    ids must be options of that question, one id unless ``allow_multiple``
    (R3). The labels go into *content*, so a reader gets them with the ids.

    A typed archive request (EA-6g) takes an answer ONLY from the approval
    route, which passes *typed*. A generic prompt with ``selected`` gets 422
    (EA3-40 rule 4). While the run is ``awaiting`` (*status*), a generic
    prompt with a body only gets 409: it would close the request, and only
    the run's member may close it (rule 3). On a run that no longer waits,
    or after the request expired (fix round 1), the request is stale. A
    reply then answers nothing and moves the run on, so an expired request
    never holds a run in ``awaiting``.
    """
    question = await _newest_open_question(db, run_id)
    request = archive_request_of(question)
    if typed and request is None:
        raise HTTPException(status_code=409, detail="This run waits for no archive request.")
    if not typed and request is not None:
        if selected is not None:
            raise HTTPException(
                status_code=422,
                detail="Answer an archive request with Approve or Decline on the task.",
            )
        if status == "awaiting" and not _request_expired(request, await _clock(db)):
            raise HTTPException(
                status_code=409,
                detail="This agent run waits for an archive approval. Only its member answers it.",
            )
        question = None
    reply = str(question.id) if question is not None else None
    if selected is None:
        return reply, None
    if question is None and await _has_answered_select(db, run_id):
        # Two members answered at once, and the other one won. A retry
        # cannot help, so this is a conflict and not a bad request.
        raise HTTPException(status_code=409, detail="This question already has an answer.")
    meta = from_jsonb(question.signal_metadata) if question is not None else None
    if question is None or question.signal != "select" or not meta:
        raise HTTPException(
            status_code=422,
            detail="selected answers a question with options, and none is open.",
        )
    labels = option_labels(meta, selected)
    content["selected"] = list(selected)
    content["labels"] = labels
    return reply, {"question_id": str(question.id)}


def option_labels(meta: dict[str, Any], selected: list[str]) -> list[str]:
    """The labels of *selected*, the option ids of one ``select`` (R3).

    Each id must be an option of the question, with no repeat, and one id
    unless ``allow_multiple``. Else 422. ONE rule: a member's answer
    (:func:`_answer`) and an outside decision (MCP-G15) both read it.
    """
    by_id = {o["id"]: o for o in meta.get("options") or []}
    if len(set(selected)) != len(selected) or any(s not in by_id for s in selected):
        raise HTTPException(status_code=422, detail="selected names an id that is not an option.")
    if len(selected) > 1 and not meta.get("allow_multiple"):
        raise HTTPException(status_code=422, detail="This question takes one option.")
    return [by_id[s]["label"] for s in selected]


async def _prompt_reply(
    db: Any, run: Any, content: dict[str, Any], selected: list[str] | None,
    signal: str, *, typed: bool, withdraws: str | None,
) -> tuple[str | None, dict[str, Any] | None]:
    """``(in_reply_to, content_metadata)`` of a member prompt. A Stop and a
    withdraw marker (SW-43, *withdraws*) answer no question. Any other prompt
    answers the newest open one (:func:`_answer`)."""
    if withdraws is not None:
        content["withdraws"] = withdraws
        return None, None
    if signal == "stop":
        return None, None
    return await _answer(db, str(run.id), content, selected, typed=typed, status=run.status)


class _Written:
    """What one write did, for the response and the event after commit.

    *cleared* names each member whose question bell rows the write marked
    read (:func:`_close_question_bells`, AP-BUG-3). The route moves their My
    Day after its commit (:func:`_bump_cleared`)."""

    def __init__(self, activity: Any, created: bool, commented: bool,
                 cleared: list[str] | None = None) -> None:
        self.activity = activity
        self.created = created
        self.commented = commented
        self.cleared = list(cleared or [])


def _refuse_a_marked_prompt(kind: str, run_id: str) -> None:
    """AUTO-7a (``proactive_agent.md`` §4.2). A prompt is a person's word, and
    it answers the open question. A run with no person present gets 403
    ``no_person_present``, before any read or write. The mark is a ContextVar,
    so it binds an in-process caller. An HTTP call does not carry it."""
    if kind == "prompt" and no_person_present():
        _log.warning("agent_runs.no_person_refused", run_id=run_id)
        raise HTTPException(
            status_code=403,
            detail={"error": NO_PERSON_PRESENT, "message": NO_PERSON_TEXT},
        )


#: CIV-14b. The files of ONE task among the given ids. The join row is the
#: rule of the serve route: a file is readable by each person who can see a
#: task that it hangs off. FORCE RLS binds the tenant of both tables.
_TASK_IMAGES_SQL = (
    "SELECT a.id, a.name, a.mime, a.size_bytes"
    "  FROM pm_task_attachments ta"
    "  JOIN attachments a ON a.id = ta.attachment_id"
    " WHERE ta.task_id = CAST(:tid AS uuid)"
    "   AND ta.attachment_id = ANY(CAST(:ids AS uuid[]))"
)


async def _image_content(db: Any, task_id: str, ids: list[str] | None) -> dict[str, Any]:
    """The ``content`` keys of the images of an activity: ``{}`` with no
    ids, else ``{"attachments": [...]}`` from :func:`_task_images`."""
    if not ids:
        return {}
    return {"attachments": await _task_images(db, task_id, ids)}


async def _task_images(db: Any, task_id: str, ids: list[str]) -> list[dict[str, Any]]:
    """The image rows of *ids* on the task, in the order of *ids*, once each.

    CIV-14b (spec §12.9 item 2). An id that is not a file of THIS task is a
    422 with :data:`ATTACHMENT_NOT_ON_TASK`: the serve route would serve a
    file of any task that the reader can see, so the check is here. A file
    whose stored type is not a png, jpeg, gif or webp image is a 422 with
    :data:`ATTACHMENT_NOT_IMAGE`. Each row holds the id, the name, the type
    and the size, and no address.
    """
    wanted = list(dict.fromkeys(i.lower() for i in ids))
    rows = (await db.execute(
        text(_TASK_IMAGES_SQL), {"tid": task_id, "ids": wanted},
    )).fetchall()
    found = {str(r.id).lower(): r for r in rows}
    if any(i not in found for i in wanted):
        raise HTTPException(status_code=422, detail={
            "error": ATTACHMENT_NOT_ON_TASK,
            "message": "Each attachment_id must be a file of the task of this run.",
        })
    out: list[dict[str, Any]] = []
    for i in wanted:
        row = found[i]
        mime = str(row.mime or "").split(";")[0].strip().lower()
        if mime not in RASTER_MIMES:
            raise HTTPException(status_code=422, detail={
                "error": ATTACHMENT_NOT_IMAGE,
                "message": "Each attachment_id must be a PNG, JPEG, GIF or WebP image.",
            })
        out.append({"attachment_id": i, "name": str(row.name or ""), "mime": mime,
                    "size": int(row.size_bytes or 0)})
    return out


# ── SW-117: the holder of a wait (agent_coordination.md §3.12.12) ──────────

#: SW-117. The code of the 422 of a holder that :func:`wait_ref_of` refuses.
#: The edge maps it to one fixed text.
WAITING_REF_REFUSED = agent_oauth.RUN_WAITING_REF_REFUSED

#: SW-117. The fixed text of each refusal, by kind. No text echoes the input.
WAITING_REF_REFUSALS: dict[str, str] = {
    "run": "ref.run_id must be another agent run of your organization.",
    "job": "ref.job must be an open job of this run. Report it with report_job first.",
    "member": "ref.member must be a member who can see the task of this run.",
    "question": "ref.question must be an open question on the task of this run.",
}

#: SW-117. A task run of the bound organization, by id. FORCE RLS hides a run
#: of another organization, and the org predicate is defence in depth.
_WAIT_REF_RUN_SQL = (
    "SELECT id FROM pm_agent_runs"
    " WHERE id = CAST(:target AS uuid) AND task_id IS NOT NULL"
    f"   AND organization_id = {BOUND_ORG_SQL}"
)

#: SW-117. An OPEN job (SW-116) of THIS run, by its row id or by the key of
#: its ``job_id`` (:func:`job_key`). A sub-agent is no job, and an ended job
#: holds no work. The index ``pm_agent_runs_parent`` serves the read.
_WAIT_REF_JOB_SQL = (
    "SELECT id FROM pm_agent_runs"
    " WHERE kind = 'child' AND job_kind IS NOT NULL"
    "   AND parent_run_id = CAST(:rid AS uuid) AND status = ANY(:open)"
    "   AND (CAST(id AS text) = :target OR idempotency_key = :key)"
    " ORDER BY created_at, id LIMIT 1"
)

#: SW-117. The run of an elicitation on the task. :data:`_OPEN_ELICITATIONS_SQL`
#: then decides whether it is open: the ONE rule of an open question.
_WAIT_REF_QUESTION_SQL = (
    "SELECT a.run_id FROM pm_agent_run_activities a"
    " WHERE a.id = CAST(:target AS uuid) AND a.task_id = CAST(:tid AS uuid)"
    "   AND a.type = 'elicitation'"
)


def _wait_ref_refused(kind: str) -> HTTPException:
    return HTTPException(status_code=422, detail={
        "error": WAITING_REF_REFUSED, "message": WAITING_REF_REFUSALS[kind]})


async def _other_task_run(db: Any, run: Any, raw: str) -> str | None:
    """SW-117 and SW-118. The id of the task run *raw* of the bound
    organization, or ``None``. *run* itself is never the answer. ONE check
    for the holder of a wait (:func:`wait_ref_of`) and the taker of a handoff
    (:func:`handoff_to_of`)."""
    if raw == str(run.id):
        return None
    found = (await db.execute(text(_WAIT_REF_RUN_SQL), {"target": raw})).scalar()
    return str(found) if found is not None else None


async def _member_who_sees(db: Any, run: Any, raw: str) -> str | None:
    """SW-117 and SW-118. The address *raw* in lower case when
    :func:`notifications.deliverable` finds that it can open the task of
    *run*, else ``None``. That is the one rule of who can see a task (both
    arms, and the tenant). ONE check for :func:`wait_ref_of` and
    :func:`handoff_to_of`."""
    address = raw.strip().lower()
    if not address or run.task_id is None:
        return None
    return address if await deliverable(db, [address], str(run.task_id)) else None


# ── SW-118: the taker of a handoff (agent_coordination.md §3.12.12) ────────

#: SW-118. The code of the 422 of a taker that :func:`handoff_to_of` refuses.
HANDOFF_TO_REFUSED = agent_oauth.RUN_HANDOFF_TO_REFUSED

#: SW-118. The fixed text of each refusal, by kind. No text echoes the input.
HANDOFF_TO_REFUSALS: dict[str, str] = {
    "run": "handoff.to.run_id must be another agent run of your organization.",
    "lane": "handoff.to.lane must be the name of a session, as agent_label takes it.",
    "member": "handoff.to.member must be a member who can see the task of this run.",
}


def _handoff_to_refused(kind: str) -> HTTPException:
    return HTTPException(status_code=422, detail={
        "error": HANDOFF_TO_REFUSED, "kind": kind, "message": HANDOFF_TO_REFUSALS[kind]})


async def handoff_to_of(db: Any, run: Any, to: HandoffToIn | None) -> dict[str, str] | None:
    """SW-118. ``{"kind", "target"}`` of the taker that *to* names, after the
    check of its kind, else ``None`` with no ``to``. It runs inside the
    caller's transaction and before any write, so a refusal (422
    :data:`HANDOFF_TO_REFUSED`) leaves the run and the task as they were:

    * ``run``: a task run of the bound organization, and not *run* itself
      (:func:`_other_task_run`). The target is the run id.
    * ``lane``: a session label, cleaned by :func:`clean_agent_label`. The
      write checks only its shape. The map read resolves it to the newest
      session node of that label of the SAME member as *run*, that the viewer
      sees (``agent_summary._MAP_HANDOFFS_SQL``).
    * ``member``: an address that can open the task of *run*
      (:func:`_member_who_sees`). The target is the address in lower case.

    The taker is display data only. No gate, holder rule or visibility seam
    reads it. The comment of the note says only :data:`HANDOFF_TO_WORDS`."""
    if to is None:
        return None
    kind, raw = to.kind_and_raw()
    if kind == "run":
        target = await _other_task_run(db, run, raw)
    elif kind == "lane":
        target = clean_agent_label(raw)
    else:
        target = await _member_who_sees(db, run, raw)
    if target is None:
        raise _handoff_to_refused(kind)
    return {"kind": kind, "target": target}


async def wait_ref_of(db: Any, run: Any, ref: WaitingRefIn | None) -> tuple[str, str] | None:
    """SW-117. ``(kind, target)`` of the holder that *ref* names, after the
    check of its kind, else ``None`` with no ref. It runs inside the caller's
    transaction and before any write, so a refusal (422
    :data:`WAITING_REF_REFUSED`) leaves the wait as it was:

    * ``run``: a task run of the bound organization, and not *run* itself.
    * ``job``: an open job of SW-116 under *run*. The target is the row id
      of the job, which the map gives as ``child_id``.
    * ``member``: an address that :func:`notifications.deliverable` finds can
      open the task of *run*: the one rule of who can see a task (both arms,
      and the tenant). The target is the address in lower case.
    * ``question``: an elicitation on the task of *run* that
      :data:`_OPEN_ELICITATIONS_SQL` reads as open: no prompt answers it.

    The holder is display data only. No gate, holder rule or visibility
    seam reads it. The map read gives its target only to a viewer who may see
    it (``agent_summary._wait_ref_out``)."""
    if ref is None:
        return None
    kind, raw = ref.kind_and_raw()
    run_id, task_id = str(run.id), str(run.task_id)
    target: str | None = None
    if kind == "run":
        target = await _other_task_run(db, run, raw)
    elif kind == "job":
        found = (await db.execute(text(_WAIT_REF_JOB_SQL), {
            "rid": run_id, "open": list(AGENT_RUN_OPEN_STATUSES), "target": raw.lower(),
            "key": job_key(run_id, raw)})).scalar()
        target = str(found) if found is not None else None
    elif kind == "member":
        target = await _member_who_sees(db, run, raw)
    else:
        found = (await db.execute(text(_WAIT_REF_QUESTION_SQL),
                                  {"target": raw, "tid": task_id})).scalar()
        if found is not None:
            open_rows = (await db.execute(text(_OPEN_ELICITATIONS_SQL),
                                          {"ids": [str(found)]})).fetchall()
            if any(str(r.id) == raw for r in open_rows):
                target = raw
    if target is None:
        raise _wait_ref_refused(kind)
    return kind, target


# ── AP-16: the person that a question is for (waiting_on_me.md §4.5, D239) ──

#: AP-16. ``ASK_FOR_KEY`` (imported from ``filters``, SW-120) is the key of
#: ``content`` of an elicitation that holds the address of the named person,
#: in lower case. Only :func:`ask_for_of` fills it. It goes in ``content`` and
#: not in ``content_metadata``, because a question with ``content_metadata``
#: is a typed request that only the member answers (:func:`typed_question`).

#: AP-16. The code of the 422 of a ``for`` that :func:`ask_for_of` refuses.
ASK_FOR_REFUSED = agent_oauth.RUN_ASK_FOR_REFUSED

#: AP-16. The one text of each refusal. It does not say which test failed, so
#: an agent cannot use it to learn who is a member, and it never echoes the
#: input.
ASK_FOR_REFUSAL = (
    "for must be a member of your organization who can open the task. That"
    " member must also be the creator, an assignee, a watcher or the lead of"
    " the task, or hold the role owner, admin or manager."
)

#: AP-16. Three tests of the named person, in the BOUND organization. The org
#: comes from the session, never from the request (R5). ``member``: an active
#: account of the org. ``ranked``: it holds a role of
#: :data:`ANSWER_REVIEW_ROLES`, read as ``acb_auth`` reads ``UserContext.roles``
#: (the slug of each ``org_role`` of the account). ``leads``: it leads the
#: project of the task or an ancestor, by the walk of ``authority.py``,
#: embedded and not copied.
#: SW-121a reads ``RANKED_SQL`` alone at the create of a stand-in record, with
#: :data:`STAND_IN_ROLES` as ``:ranks``: the first half of the role test
#: ("The stand-in record", item 3).
def ranked_sql(me: str = "me", ranks: str = "ranks") -> str:
    """The text of :data:`RANKED_SQL` over the bind ``:<me>`` and ``:<ranks>``.
    SW-121e: the bell reads it for each offered address
    (:func:`question_audience`), because a bell recipient has no session."""
    return (
        "EXISTS (SELECT 1 FROM app_user fu"
        "   JOIN user_role fur ON fur.user_id = fu.id"
        "   JOIN org_role fro ON fro.id = fur.role_id"
        f"   WHERE lower(fu.email) = :{me} AND fu.status = 'active'"
        f"    AND fu.organization_id = {BOUND_ORG_SQL}"
        "    AND fro.organization_id = fu.organization_id"
        f"    AND fro.slug = ANY(:{ranks}))"
    )


RANKED_SQL = ranked_sql()
_ASK_FOR_SQL = (
    "SELECT"
    " EXISTS (SELECT 1 FROM app_user fu"
    "   WHERE lower(fu.email) = :me AND fu.status = 'active'"
    f"    AND fu.organization_id = {BOUND_ORG_SQL}) AS member,"
    f" {RANKED_SQL} AS ranked,"
    " EXISTS (SELECT 1 FROM pm_tasks ft WHERE ft.id = CAST(:tid AS uuid)"
    f"   AND ft.project_id IN ({LED_SUBTREE_SQL})) AS leads"
)


async def _stamp_answer(
    db: Any, run: Any, user: UserContext, content: dict[str, Any], *,
    kind: str, in_reply_to: str | None,
) -> None:
    """SW-121 items 2 and 8. Write ``answered_as`` and ``rule_bound`` into
    *content* of a person's answer: a ``prompt`` that answers the question
    *in_reply_to* of *run*. Any other activity gets no stamp.

    It also holds the rule table for EVERY door that writes such a prompt
    (review P1): the activities route, the member's start on an open run,
    Resume, and the new answer of a replace. On an ``awaiting`` run, with the
    flag on, an answer to an addressed question from a person with no right
    gets 403 ``answer_addressee_only`` before any row is written. The archive
    approval and a review wake never answer an addressed question: a typed
    request names nobody in ``for``, and a wake skips a run with an open
    question (:func:`review_wake_skip`).

    ``answered_as`` is :func:`answer_right`, with the flag off too (item 6).
    ``rule_bound`` is true when the flag binds and the question names a
    person, the only case that the rule table changes. ``steers`` reads it,
    so a row keeps its value after a flip. SW-121a writes ``on_behalf_of``
    (the addressee) and ``stand_in_id`` (the record) for a stand-in, and
    takes both keys out of each other answer.

    Only the server writes these keys: no request body holds them
    (``extra="forbid"``), and :func:`_write_activity` calls this after
    ``extra``. The names are ``filters.ANSWERED_AS_KEY`` and
    ``filters.RULE_BOUND_KEY``, written out so the content fence of
    ``test_edge_projection_fence.py`` sees them."""
    if kind != "prompt" or in_reply_to is None or _agent_via(user) is not None:
        return
    question = (await db.execute(
        text(f"SELECT {question_cols('a')} FROM pm_agent_run_activities a"
             " WHERE a.id = CAST(:qid AS uuid) AND a.run_id = CAST(:rid AS uuid)"),
        {"qid": in_reply_to, "rid": str(run.id)},
    )).fetchone()
    right = await answer_right(db, run, question, user)
    bound = addressee_of(question) is not None and answer_addressee_only(
        getattr(user, "organization_id", None))
    if bound and right is None and run.status == "awaiting":
        raise await _answer_refusal(db, run, question, user)
    content["answered_as"] = right
    content["rule_bound"] = bound
    content.pop("on_behalf_of", None)
    content.pop("stand_in_id", None)
    if right == "stand_in":
        # SW-121a: both identities. `actor` is the stand-in. A revoke that
        # committed after `answer_right` leaves no live record here, and then
        # the answer gets the 403 of a revoked record: never a stand-in stamp
        # with no record.
        record, block = await _stand_in_test(db, run, question, user)
        if record is None or block is not None:
            raise await _answer_refusal(db, run, question, user)
        content["on_behalf_of"] = addressee_of(question)
        content["stand_in_id"] = record


def _addressed(addressee: str | None, giver_only: str | None = None,
               also_for: str | None = None) -> dict[str, str]:
    """AP-16. The ``content`` key of the named person, or nothing. SW-121a:
    with a named person, the ``giver_only`` mark of the asker too. Only an
    addressed question has a giver to keep it. SW-121f: with a named person,
    the second named person too (:func:`also_for_of`). The key name is
    :data:`filters.ALSO_FOR_KEY`, written out so the content fence of
    ``test_edge_projection_fence.py`` sees it."""
    content: dict[str, str] = {}
    if addressee is not None:
        content[ASK_FOR_KEY] = addressee
        if giver_only is not None:
            content["giver_only"] = giver_only
        if also_for is not None:
            content["also_for"] = also_for
    return content


def _ask_for_refused() -> HTTPException:
    return HTTPException(status_code=422, detail={
        "error": ASK_FOR_REFUSED, "message": ASK_FOR_REFUSAL})


async def ask_for_of(db: Any, run: Any, raw: str | None) -> str | None:
    """AP-16 (D239). The address that ``for`` names, in lower case, or
    ``None`` with no ``for``. It runs inside the caller's transaction, after
    the replay check and before any write. So a refusal (422
    :data:`ASK_FOR_REFUSED`) writes no question, no comment and no bell (V11).

    The named person passes three tests:

    * an active member of the bound organization (``_ASK_FOR_SQL``);
    * who can open the task of *run* (:func:`_member_who_sees`, the one rule
      of who can see a task);
    * who is in the circle of the task, or holds the role owner, admin or
      manager. The circle is the run's member, the creator of the task,
      :func:`task_audience` (the assignees, the task watchers and the
      watchers of the project chain) and the lead of the project or of an
      ancestor. Migration 165 makes the creator a watcher, and the creator
      is in the answer set of D-EA-14 already, so the circle names them.

    The answer set then holds that person for this question
    (:func:`answer_reason_sql`, ``asked_you``)."""
    if raw is None:
        return None
    address = await _member_who_sees(db, run, raw)
    if address is None:
        raise _ask_for_refused()
    task_id = str(run.task_id)
    tests = (await db.execute(text(_ASK_FOR_SQL), {
        "me": address, "tid": task_id, "ranks": sorted(ANSWER_REVIEW_ROLES),
    })).one()
    if not tests.member:
        raise _ask_for_refused()
    if tests.ranked or tests.leads:
        return address
    circle = {str(who).strip().lower() for who in await task_audience(db, task_id)}
    circle.add(str(run.member_email or "").strip().lower())
    circle.add(str(await _task_creator(db, task_id) or "").strip().lower())
    if address not in circle:
        raise _ask_for_refused()
    return address


#: SW-121f, the orchestrator reading of Q24c. The text of the 422 of a
#: question that sets ``giver_only`` and ``also_for`` together. The edge
#: refuses the same call before the run starts.
ALSO_FOR_GIVER_ONLY_REFUSAL = (
    "A question with giver_only carries no also_for. A flag flip, a production"
    " act, money or identity stays with the person in for."
)
#: SW-121f (task 5042). The code of the 422 of an ``also_for`` that
#: :func:`also_for_of` refuses.
ALSO_FOR_REFUSED = agent_oauth.RUN_ALSO_FOR_REFUSED
#: SW-121f. The one text of each refusal of ``also_for``. As
#: :data:`ASK_FOR_REFUSAL`, it does not say which test failed, and it never
#: echoes the input.
ALSO_FOR_REFUSAL = (
    "also_for must pass each test of for. It must not be the member of the run"
    " or the person in for."
)


async def also_for_of(db: Any, run: Any, addressee: str | None, raw: str | None) -> str | None:
    """SW-121f (``agent_coordination.md`` §5.13.8, Q24g choice (d), amends
    D239.1). The address of the second named person, in lower case, or
    ``None`` with no ``also_for``. *addressee* is the answer of
    :func:`ask_for_of` for ``for``. It runs where :func:`ask_for_of` runs,
    after the replay check and before any write, so a refusal (422
    :data:`ALSO_FOR_REFUSED`) writes no question, no comment and no bell.

    The person passes each test of :func:`ask_for_of`. Two more tests:

    * the person is not the run's member, so a member never approves their
      own run;
    * the person is not the person in ``for``.

    With ``AGENT_ANSWER_ADDRESSEE_ORGS`` on, the person answers as
    ``addressee`` (:func:`_answer_right_of`). With the flag off, the answer
    set is as on ``main``. The bell does not add the person."""
    if raw is None:
        return None
    if addressee is None:
        raise HTTPException(status_code=422, detail="Only an elicitation with for carries also_for.")
    try:
        address = await ask_for_of(db, run, raw)
    except HTTPException as error:
        # The refusal of a test of `for` becomes the refusal of `also_for`.
        # Any other status keeps its own answer.
        if error.status_code != 422:
            raise
        raise _also_for_refused() from None
    if address is None or address == addressee:
        raise _also_for_refused()
    if address == str(run.member_email or "").strip().lower():
        raise _also_for_refused()
    return address


def _also_for_refused() -> HTTPException:
    return HTTPException(status_code=422, detail={
        "error": ALSO_FOR_REFUSED, "message": ALSO_FOR_REFUSAL})


async def _write_activity(
    db: Any,
    run: Any,
    user: UserContext,
    *,
    kind: str,
    key: str | None,
    body: str | None,
    options: list[OptionIn] | None = None,
    allow_multiple: bool = False,
    selected: list[str] | None = None,
    action: str | None = None,
    parameters: dict[str, str] | None = None,
    signal: str | None = None,
    event: str | None = None,
    request: dict[str, Any] | None = None,
    typed: bool = False,
    extra: dict[str, Any] | None = None,
    quiet: bool = False,
    closes: str | None = None,
    metadata: dict[str, Any] | None = None,
    withdraws: str | None = None,
    waiting: WaitingIn | None = None,
    attachment_ids: list[str] | None = None,
    ask_for: str | None = None,
    giver_only: str | None = None,
    also_for: str | None = None,
) -> _Written:
    """Write one activity on a LOCKED run, inside the caller's transaction.

    The idempotency check runs first, so a replay writes nothing and moves no
    status (R5). Then the status machine, the row, the cap of ephemeral rows,
    the comment, the notifications and the run's new status.

    EA-6g. *request* types an elicitation as an archive request: it goes into
    ``content_metadata``, and the question notifies the run's member only.
    *typed* lets a prompt answer such a request, and only the approval route
    passes it. *extra* adds the server's own keys to ``content``.

    SW-11a. *quiet* keeps the timeline comment and sends no bell: Resume
    writes a note to the agent, not a comment to people (spec §12.7).

    MCP-G15. *closes* and *metadata* go on an agent ``response`` only. Only
    :func:`record_outside_decision` passes them, and it checks the kind:
    *closes* is the id of the open question, which becomes ``in_reply_to``,
    and *metadata* becomes ``content_metadata``. The server reads both,
    never a request body.

    SW-43. *withdraws* is the id of the answer that a member took back. It
    types the prompt as the marker of a withdraw: no ``in_reply_to``, so
    :func:`_answer` does not run. Only :func:`withdraw_agent_answer` passes
    it.

    AUTO-7a. This is the one write path of an activity, so a marked prompt
    stops here (:func:`_refuse_a_marked_prompt`).

    Task 1045a. *waiting* is the wait of an agent activity. It goes into
    ``content.waiting``, so the note stays with its line, and
    :func:`_move_run` sets ``waiting_on`` and ``waiting_until``. An activity
    with no *waiting* clears both, whoever writes it.

    SW-117. ``waiting.ref`` names the holder of the work. :func:`wait_ref_of`
    checks it after the replay check and before any write, so a refusal is a
    422 that leaves the wait as it was. :func:`_move_run` writes the holder
    in the same assignment as the wait. The holder stays out of ``content``,
    because the timeline shows the content to each reader of the task.

    CIV-14b (spec §12.9 item 2). *attachment_ids* are images of the run's
    task, read AFTER the replay check, so a retry returns its first row.
    :func:`_task_images` refuses an id of another task or a file that is not
    an image, and ``content.attachments`` keeps the id, the name, the type and
    the size of each. The card draws each one from the cookie serve route.

    AP-16 (D239). *ask_for* names the person that a question is for.
    :func:`ask_for_of` checks it after the replay check and before any write,
    so a refusal is a 422 that writes no row and no bell (V11). The address
    goes into ``content.for``. With ``AGENT_QUESTIONS_ORGS`` on, the
    question's bell reaches that person too.

    Task 5019. An AGENT caller whose own connection is revoked or expired
    gets the 401 of branch 0 first, before the replay check and before any
    write (:func:`_refuse_dead_connection`). A revoke that commits after this
    check meets the live arm of :func:`_move_run`, and that 401 rolls back
    the activity, its comment and its bells.

    SW-121a. *giver_only* marks an addressed question that only the addressee
    answers (:data:`GIVER_ONLY_KINDS`). It goes into ``content.giver_only``
    with the flag off too, so a later flip reads the mark of the asker.

    SW-121f. *also_for* names a second person beside *ask_for*.
    :func:`also_for_of` checks it with the check of *ask_for*, before any
    write. It goes into ``content.also_for`` with the flag off too.
    """
    run_id = str(run.id)
    task_id = str(run.task_id)
    await _refuse_dead_connection(db, _agent_connection(user))
    _refuse_a_marked_prompt(kind, run_id)
    found = await _existing_activity(db, run_id, key)
    if found is not None:
        return _Written(found, False, False)

    via = _agent_via(user)
    is_agent = via is not None
    me = _member(user)
    if is_agent and run.member_email != me:
        raise HTTPException(status_code=403, detail="This agent run belongs to another member.")
    # CIV-14b: before any write, so a refused id moves no status.
    images = await _image_content(db, task_id, attachment_ids)
    # SW-117: before any write too, so a refused holder leaves the wait as it was.
    wait_ref = await wait_ref_of(db, run, waiting.ref if waiting is not None else None)
    # AP-16: before any write too, so a refused person leaves no question.
    # `_validate_fields` keeps `for` on an elicitation only.
    addressee = await ask_for_of(db, run, ask_for)
    # SW-121f: the second person, by the same tests, before any write too.
    second = await also_for_of(db, run, addressee, also_for)

    new_status = transition(run.status, event or _event_of(kind, signal))
    reopened_end: str | None = None
    if run.status in TERMINAL_STATUSES and new_status in OPEN_STATUSES:
        # RA-4b. Read the end BEFORE the move clears it: the report takes the
        # idle gap of a reopened run from this end to the prompt.
        ended = getattr(run, "ended_at", None)
        reopened_end = ended.isoformat() if isinstance(ended, datetime) else None
        await _clear_for_reopen(db, run, user)
        # SW-7b. The ended run kept the label of the session that ran it. The
        # reopen hands the run to the next session, so the old name goes.
        await _clear_run_label(db, str(run.id))

    content: dict[str, Any] = {"body": body}
    # MCP-G15: only `record_outside_decision` passes these, on a response.
    content_metadata: dict[str, Any] | None = dict(metadata) if metadata is not None else None
    signal_out: str | None = None
    signal_meta: dict[str, Any] | None = None
    in_reply_to: str | None = closes
    if kind == "elicitation" and options:
        signal_out = "select"
        signal_meta = {
            "options": [o.model_dump(exclude_none=True) for o in options],
            "allow_multiple": bool(allow_multiple),
        }
        if request is not None:
            content_metadata = {"request": dict(request)}
    elif kind == "action":
        content["action"] = action
        content["parameters"] = dict(parameters or {})
    elif kind == "prompt":
        signal_out = signal or "continue"
        content["signal"] = signal_out
        in_reply_to, content_metadata = await _prompt_reply(
            db, run, content, selected, signal_out, typed=typed, withdraws=withdraws,
        )
    if extra:
        content.update(extra)
    # SW-121 item 2: the stamp of an answer. After `extra`, so no caller key
    # can stand in for it.
    await _stamp_answer(db, run, user, content, kind=kind, in_reply_to=in_reply_to)
    # SW-121f: only the server writes the second person, so no caller key of
    # that name stays.
    content.pop(ALSO_FOR_KEY, None)
    content.update(_addressed(addressee, giver_only, second))
    content.update(images)
    if waiting is not None:
        content["waiting"] = {
            "on": waiting.on, "until_minutes": waiting.until_minutes,
            "note": _clean_body(waiting.note),
        }
    if kind == "prompt" and reopened_end is not None:
        # RA-4b. The marker of a REAL reopen. The report reads it for the idle
        # gap (`analytics_agents._REOPEN_GAPS_JOIN`), never the row trail,
        # because the cap of ephemeral rows deletes the rows between two acts.
        content["reopens"] = {"ended_at": reopened_end}

    ts = await _clock(db)
    ephemeral = kind in EPHEMERAL_TYPES
    made = (await db.execute(
        text(
            "INSERT INTO pm_agent_run_activities "
            "(run_id, task_id, type, content, content_metadata, ephemeral, signal, "
            " signal_metadata, actor, actor_via, in_reply_to, idempotency_key) "
            "VALUES (CAST(:rid AS uuid), CAST(:tid AS uuid), :type, CAST(:content AS jsonb), "
            "        CAST(:cmeta AS jsonb), :ephemeral, :signal, CAST(:smeta AS jsonb), "
            "        :actor, :via, CAST(:reply AS uuid), :key) "
            "ON CONFLICT DO NOTHING RETURNING *"
        ),
        {
            "rid": run_id, "tid": task_id, "type": kind,
            "content": _jsonb(content), "cmeta": _jsonb(content_metadata),
            "ephemeral": ephemeral, "signal": signal_out, "smeta": _jsonb(signal_meta),
            "actor": me, "via": via, "reply": in_reply_to, "key": key,
        },
    )).fetchone()
    if made is None:  # the same key, written between the check and the insert
        again = await _existing_activity(db, run_id, key)
        if again is None:
            raise HTTPException(status_code=409, detail="Write the activity again.")
        return _Written(again, False, False)

    if ephemeral:
        # The cap: the 21st ephemeral row deletes the oldest (R7).
        await db.execute(
            text(
                "DELETE FROM pm_agent_run_activities "
                " WHERE run_id = CAST(:rid AS uuid) AND ephemeral "
                "   AND id NOT IN (SELECT id FROM pm_agent_run_activities "
                "                   WHERE run_id = CAST(:rid AS uuid) AND ephemeral "
                "                   ORDER BY seq DESC LIMIT :cap)"
            ),
            {"rid": run_id, "cap": EPHEMERAL_CAP},
        )

    commented = not ephemeral
    if commented:
        made = await _comment(
            db, run, made, author=me, via=via,
            text_=_comment_body(kind, content, signal_meta,
                                giver_name=await _giver_name(db, content)) or kind,
            question=(kind == "elicitation" and new_status == "awaiting"),
            member_only=request is not None,
            quiet=quiet,
            addressee=addressee,
            on_behalf_of=_stand_in_giver(content),
        )

    cleared = await _move_run(
        db, run, new_status, ts=ts, user=user, via=via,
        error_body=body if kind == "error" else None,
        error_activity=str(made.id) if kind == "error" else None,
        stop=(kind == "prompt" and signal_out == "stop"),
        # Only an `in_progress` run reads `waiting` (§3.2), so no other
        # status keeps a wait.
        wait=((waiting.on, waiting.until_minutes)
              if waiting is not None and new_status == "in_progress" else None),
        wait_ref=wait_ref,
    )
    # FORGE-6a: after the write, never on a replay (returned above).
    await _after_person_prompt(db, run, user, kind=kind, answered=in_reply_to is not None,
                               withdraws=withdraws, stopped=signal_out == "stop")
    return _Written(made, True, commented, cleared)


async def _after_person_prompt(db: Any, run: Any, user: UserContext, *, kind: str,
                               answered: bool, withdraws: str | None,
                               stopped: bool = False) -> None:
    """FORGE-6a (``metorite_forge.md`` §4.9). A NEW prompt of a person on the
    locked run, in the transaction of :func:`_write_activity`. An answer of
    the run's member makes one start order, and a withdraw cancels one that
    did not start (``agent_run_starts.after_member_prompt``). A Stop closes a
    run whose job is over (``agent_run_starts.after_stop``, task 7432)."""
    if kind != "prompt" or _agent_via(user) is not None:
        return
    from gateway.routes.projects import agent_run_starts as forge

    if stopped:
        await forge.after_stop(db, run)
        return
    await forge.after_member_prompt(db, run, user, answered=answered, withdraws=withdraws)


async def _giver_name(db: Any, content: dict[str, Any]) -> str | None:
    """SW-121a. The display name of the addressee of a stand-in answer, as
    the pill row and the refusals read it (:data:`_DISPLAY_NAME_SQL`), or
    ``None`` for each other activity."""
    giver = _stand_in_giver(content)
    if giver is None:
        return None
    return (await db.execute(text(_DISPLAY_NAME_SQL), {"e": giver})).scalar() or giver


def _stand_in_giver(content: dict[str, Any]) -> str | None:
    """SW-121a. The addressee for whom a stand-in wrote this answer, from the
    stamp of :func:`_stamp_answer`, or ``None``."""
    if content.get("answered_as") != "stand_in":
        return None
    giver = content.get("on_behalf_of")
    return giver if isinstance(giver, str) and giver else None


async def _comment(
    db: Any, run: Any, made: Any, *, author: str, via: str | None, text_: str,
    question: bool, member_only: bool = False, quiet: bool = False,
    addressee: str | None = None, on_behalf_of: str | None = None,
) -> Any:
    """The timeline comment of one non-ephemeral activity, and its bell rows.

    One ``comment`` through ``record_activity``, authored by the member, with
    ``meta.via`` naming the client for an agent. A question that sets
    ``awaiting`` notifies the run's member and ``task_audience()`` with the
    kind ``agent_question`` and the CLIENT as the actor (EA12-8). Every other
    comment sends the ``comment`` kind to ``task_audience()``, as
    ``add_comment`` does, with no mention pass.

    A typed archive request (EA-6g, *member_only*) notifies the run's member
    only, because nobody else may answer it (EA12-8 as amended by EA3-40).

    *quiet* (SW-11a, Resume) writes the comment and sends no bell at all.

    EA-18a (D-EA-14 point 4). With ``AGENT_QUESTIONS_ORGS`` on for the run's
    org, the creator of the task joins the audience of a question. ``notify``
    lower-cases and folds the recipients (``notifiable``), so one person gets
    one row, whatever the case of each address. It also drops the actor and
    each person who cannot open the task.

    AP-16 (D239). With ``AGENT_QUESTIONS_ORGS`` on for the run's org, the
    *addressee*, the person that the question is for, joins the audience of
    the question. It ships dark with the read routes. :func:`ask_for_of`
    already checked them. The run's member keeps the bell too, because the
    answer goes back to the member's session.

    SW-126 (``agent_coordination.md`` §5.13, FM 6). With the flag on, the
    audience of a question is :func:`question_audience`: each person whom the
    answer set names, read from :func:`person_may_answer_sql`, the text of For
    me and of the write route. So a watcher who may not answer gets no bell,
    and the bell never names a person whom For me leaves out. With the flag
    off, the audience stays the member and ``task_audience()``.

    SW-121a. *on_behalf_of* is the addressee of an answer that a stand-in
    wrote. The comment bell reaches that person too. ``notify`` folds the
    recipients, so the addressee gets one row for each answer of a stand-in.
    """
    task_id = str(run.task_id)
    meta: dict[str, Any] = {
        "agent_run_id": str(run.id),
        "agent_activity_id": str(made.id),
        "agent_kind": made.type,
    }
    if via:
        meta["via"] = via
    comment = await record_activity(
        db, activity_type="comment", created_by=author, task_id=task_id,
        body=text_, meta=meta,
    )
    linked = (await db.execute(
        text(
            "UPDATE pm_agent_run_activities SET pm_activity_id = CAST(:pm AS uuid) "
            " WHERE id = CAST(:aid AS uuid) RETURNING *"
        ),
        {"pm": str(comment.id), "aid": str(made.id)},
    )).fetchone()
    if quiet:
        return linked
    audience = [] if member_only else await task_audience(db, task_id)
    snippet = excerpt_of(text_)
    if question:
        if not member_only and agent_questions_allowed(getattr(run, "organization_id", None)):
            recipients = await question_audience(db, run, [
                *await _task_assignees(db, task_id), await _task_creator(db, task_id),
                addressee])
        else:
            recipients = [run.member_email, *audience]
        await notify(
            db, recipients=recipients, kind="agent_question",
            task_id=task_id, actor_id=run.client_via, activity_id=str(comment.id),
            excerpt=snippet,
        )
    else:
        await notify(
            db, recipients=[*audience, *([on_behalf_of] if on_behalf_of else [])],
            kind="comment", task_id=task_id,
            actor_id=author, activity_id=str(comment.id), excerpt=snippet,
        )
    return linked


async def _task_assignees(db: Any, task_id: str) -> list[str]:
    """SW-126. The assignees of one task, as written. The pool of
    :func:`question_audience` offers them, and not the watchers: no watcher
    is in the answer set unless named, so a column per watcher of a long
    project chain is waste (and Postgres refuses 1664 columns)."""
    return [r.assignee for r in (await db.execute(
        text("SELECT assignee FROM pm_task_assignees WHERE task_id = CAST(:tid AS uuid)"),
        {"tid": task_id},
    )).fetchall() if r.assignee]


async def _task_creator(db: Any, task_id: str) -> str | None:
    """``pm_tasks.created_by`` of one task, as written. ``None`` adds nobody:
    ``notifiable`` drops an empty recipient."""
    return (await db.execute(
        text("SELECT created_by FROM pm_tasks WHERE id = CAST(:tid AS uuid)"),
        {"tid": task_id},
    )).scalar()


#: SW-39 (``agent_coordination.md`` §3.11.9). The end of each open child of
#: one run. A child takes the status of its parent. SW-116 (§3.12.11): that
#: status does not say how a job ended, so an open job (``job_kind`` set)
#: takes :data:`JOB_ABANDONED_STATUS` instead. The index
#: ``pm_agent_runs_parent`` serves the read. A child has no task and no app,
#: so it names its own subject: ``kind = 'child'``.
_END_CHILDREN_SQL = (
    "UPDATE pm_agent_runs SET"
    " status = CASE WHEN job_kind IS NULL THEN :status ELSE :abandoned END,"
    " ended_at = :ts, last_activity_at = :ts,"
    " waiting_on = NULL, waiting_until = NULL,"
    " waiting_ref_kind = NULL, waiting_ref_target = NULL"
    " WHERE parent_run_id = CAST(:rid AS uuid) AND kind = 'child'"
    "   AND status = ANY(:open)"
)


async def _end_children(db: Any, run_id: str, new_status: str, ts: Any) -> None:
    """SW-39. A child ends when its parent ends. Each move of a run to a
    terminal status calls this, in the caller's transaction:
    :func:`_move_run` (finish, release, stop, the sweeps, the task close, an
    app request) and :func:`_take_over`. Each child that is still open takes
    the parent's terminal status, and an open job takes ``abandoned``
    (SW-116). A move to an open status ends nothing.

    No race with a new child: :func:`start_child_run` locks the parent row
    before it reads the parent's status, and each move holds the parent row
    from its UPDATE to the commit. So a new child sees the closed parent, or
    this UPDATE sees the new child."""
    if new_status not in TERMINAL_STATUSES:
        return
    await db.execute(text(_END_CHILDREN_SQL), {
        "rid": str(run_id), "status": new_status, "abandoned": JOB_ABANDONED_STATUS,
        "ts": ts, "open": list(AGENT_RUN_OPEN_STATUSES)})


async def _move_run(
    db: Any, run: Any, new_status: str, *, ts: Any, user: UserContext | None,
    via: str | None,
    error_body: str | None = None, error_activity: str | None = None, stop: bool = False,
    wait: tuple[str, int] | None = None,
    wait_ref: tuple[str, str] | None = None,
    own: str | None = None,
) -> list[str]:
    """Set the run's status and stamps. Column names are fixed here, and
    only the values are bound.

    Task 5019, the live arm (:data:`OWN_CONNECTION_LIVE_SQL`). ``:own`` is
    the connection of an AGENT *user*. A person binds NULL, and so does a
    move that the server makes with no *user*, unless it passes *own*. The
    two task-side moves pass the connection of the agent that moved the
    task: the close (:func:`end_runs_of_closed_task`, through
    :func:`close_closed_task_run`) and the put-back
    (:func:`reopen_run_of_reopened_task`). The sweep passes none. The arm
    reads the CALLER's connection, never the run's, so a person's Stop on a
    run of a dead connection still moves it. A move that changes no row reads the
    connection again, and a dead one is the 401 of branch 0. So a revoke
    that commits after the route's checks moves no run.

    AP-BUG-3. A move OUT of ``awaiting`` closes the run's questions, so it
    marks their bell rows read for every recipient
    (:func:`_close_question_bells`). It returns those recipients, so the
    route moves their My Day after its commit. Every other move returns
    ``[]``.

    Task 1045a, the wait of the run (``agent_coordination.md`` §3.2). *wait*
    is ``(on, minutes)`` of an activity with ``waiting``, and only
    :func:`_write_activity` passes it. It sets ``waiting_on`` and
    ``waiting_until``, which is *ts* plus the minutes. Every other move
    clears both: a later activity of any author, and a close. So the run
    reads ``waiting`` only while the waiting line is the newest activity.

    SW-117. *wait_ref* is ``(kind, target)`` of the holder that
    :func:`wait_ref_of` checked. ``waiting_ref_kind`` and
    ``waiting_ref_target`` take it in the same assignment as the wait, and
    only while *wait* is set. So every move that clears the wait clears the
    holder too, and the CHECK ``pm_agent_runs_waiting_ref_pair`` holds.

    *user* is ``None`` only for a move that the server makes with no caller:
    the archive close of the SW-10a sweep (:func:`close_archived_run`). Such a
    move passes no *via* and no *stop*, so it reads nothing of a user.

    SW-7 (spec §12.5), the session key of the run, ONE assignment:

    * A terminal status clears it (a takeover clears it in ``_take_over``).
      A reopen of a finished run then finds no key, and the next session
      adopts the run.
    * A person's move that is not terminal keeps the key: a plain prompt,
      an answer to the session's question, and a Stop. The asking session
      may be alive and polling, so an answer must not hand its run to a
      sibling. A sibling sees a waiting run once its lease ended
      (``my_work``, group 1).
    * An agent move on the SAME connection adopts a run with no key and
      keeps a key that is set (``COALESCE``).
    * An agent move from ANOTHER connection writes the caller's key, which
      may be NULL. A key minted for the old connection never survives.
    """
    sets = [
        "status = :status", "last_activity_at = :ts",
        "waiting_on = CAST(:won AS text)",
        "waiting_until = CASE WHEN CAST(:won AS text) IS NULL THEN NULL"
        " ELSE CAST(:ts AS timestamptz) + make_interval(mins => CAST(:wmin AS integer)) END",
        # SW-117: the holder moves with the wait, in this one assignment.
        "waiting_ref_kind = CAST(:wrk AS text)",
        "waiting_ref_target = CAST(:wrt AS text)",
    ]
    held = wait_ref if wait is not None else None
    connection = _agent_connection(user) if user is not None else own
    params: dict[str, Any] = {
        "rid": str(run.id), "status": new_status, "ts": ts, "own": connection,
        "won": wait[0] if wait is not None else None,
        "wmin": wait[1] if wait is not None else None,
        "wrk": held[0] if held is not None else None,
        "wrt": held[1] if held is not None else None,
    }
    if via is not None:
        agent = getattr(user, "agent", None)
        sets.append("last_agent_activity_at = :ts")
        sets.append("connection_id = CAST(:cid AS uuid)")
        params["cid"] = str(agent.connection_id) if agent is not None else None
        params["sk"] = getattr(agent, "session_key", None) if agent is not None else None
    if new_status == "in_progress" and run.started_at is None:
        sets.append("started_at = :ts")
    # Only a terminal status clears the key. Every run that reached one went
    # through here or `_take_over`, and a run that ended before migration 302
    # never had a key, so a reopen needs no clear of its own.
    if new_status in TERMINAL_STATUSES:
        sets.append("session_key = NULL")
    elif via is not None:
        sets.append(
            "session_key = CASE WHEN pm_agent_runs.connection_id"
            " IS DISTINCT FROM CAST(:cid AS uuid)"
            " THEN CAST(:sk AS text) ELSE COALESCE(session_key, CAST(:sk AS text)) END")
    # A late summary goes from terminal to terminal, so the end stays.
    if new_status in TERMINAL_STATUSES and run.status not in TERMINAL_STATUSES:
        sets.append("ended_at = :ts")
    elif new_status in OPEN_STATUSES and run.status in TERMINAL_STATUSES:
        sets.append("ended_at = NULL")
    if stop and user is not None:
        sets.append("stopped_at = :ts")
        sets.append("stopped_by = :stopped_by")
        params["stopped_by"] = _member(user)
    if new_status == "failed":
        sets.append("error_metadata = CAST(:err AS jsonb)")
        params["err"] = _jsonb({"activity_id": error_activity, "body": error_body})
    # Task 5019: the live arm. The FROM of the arm has a `connection_id`
    # too, so the CASE above names the run's own column.
    update = text(
        f"UPDATE pm_agent_runs SET {', '.join(sets)}{OWN_CONNECTION_LIVE_SQL}"
        "  AND pm_agent_runs.id = CAST(:rid AS uuid) RETURNING pm_agent_runs.id")
    if not (run.status in TERMINAL_STATUSES and new_status in OPEN_STATUSES):
        if (await db.execute(update, params)).fetchone() is None:
            # Task 5019: the caller's connection died after the checks.
            await _refuse_dead_connection(db, connection)
        # SW-39: the open children of the run end with it.
        await _end_children(db, str(run.id), new_status, ts)
        return await _close_question_bells(db, run, new_status)
    # A reopen starts from a terminal status, never from `awaiting`, so it
    # closes no question and returns `[]` below.
    # H-409 item 1. Two members prompt two completed runs of one task at once.
    # Both pass `_clear_for_reopen`, and the second UPDATE breaks
    # `pm_agent_runs_one_open_per_task`. Inside a savepoint that error is a
    # 409 `task_held` that names the run that won, not a 500 that aborts the
    # whole transaction.
    try:
        async with _savepoint(db):
            moved = (await db.execute(update, params)).fetchone()
    except IntegrityError:
        holder = (await db.execute(
            text(_HOLDER_SQL), {"tid": str(run.task_id), "open": list(AGENT_RUN_OPEN_STATUSES)},
        )).fetchone()
        if holder is None:
            raise HTTPException(status_code=409, detail="Try the call again.") from None
        raise _task_held(holder) from None
    if moved is None:
        # Task 5019: the caller's connection died after the checks.
        await _refuse_dead_connection(db, connection)
    return []


#: AP-BUG-3. The unread bell rows of every question of one run, for every
#: recipient. ``_comment`` writes an ``agent_question`` row with
#: ``activity_id`` = the timeline row of the question, and the question keeps
#: that row as ``pm_activity_id``.
_RUN_QUESTION_BELLS_SQL = (
    "SELECT n.id, n.recipient FROM pm_notifications n"
    " WHERE n.kind = 'agent_question' AND n.read_at IS NULL"
    "   AND n.activity_id IN (SELECT a.pm_activity_id FROM pm_agent_run_activities a"
    "                          WHERE a.run_id = CAST(:rid AS uuid)"
    "                            AND a.type = 'elicitation'"
    "                            AND a.pm_activity_id IS NOT NULL)"
)


async def _close_question_bells(db: Any, run: Any, new_status: str) -> list[str]:
    """AP-BUG-3 (owner, 2026-11-08). Mark read the bell rows of the run's
    questions when the run leaves ``awaiting``, in the caller's transaction.

    My Day's "Needs you" and its feed cards read the UNREAD Projects bell
    (``shell.needs._projects``). A member's answer is a ``prompt``, and it
    never touched the bell, so an answered question stayed in My Day. One
    rule now: when a run leaves ``awaiting``, no question of it waits, so no
    bell row of it asks. That holds for an answer, an outside decision, Stop,
    Release, Finish, a failure and each sweep, because each one moves the run
    here.

    Every recipient's row goes, not only the answerer's:
    ``waiting_on_me.md`` V10, "the first answer closes it for all of them".
    A watcher still learns the answer, because the answer is a timeline
    comment and sends them its own ``comment`` row.

    The write goes through the ONE writer of ``read_at``
    (``notifications.mark_rows_read``), once for each recipient. It returns
    the recipients it marked, sorted. Fence (R8):
    ``tests/unit/test_mcp_edge_outside_decision.py``,
    ``TestTheQuestionBellClosesWithTheRun`` and ``test_d2b``.
    """
    if run.status != "awaiting" or new_status == "awaiting":
        return []
    rows = (await db.execute(text(_RUN_QUESTION_BELLS_SQL), {"rid": str(run.id)})).fetchall()
    by_recipient: dict[str, list[str]] = {}
    for row in rows:
        by_recipient.setdefault(str(row.recipient), []).append(str(row.id))
    cleared: list[str] = []
    for recipient in sorted(by_recipient):
        if await mark_rows_read(db, recipient, by_recipient[recipient]):
            cleared.append(recipient)
    return cleared


async def _bump_cleared(user: UserContext, recipients: list[str]) -> None:
    """After the commit: move the My Day of each member whose question rows
    :func:`_close_question_bells` marked read. A read emits no ``pm.*``
    event, so a member with a cached feed needs this bump
    (``personal.bump_my_day``, as ``notifications.mark_read`` does)."""
    if not recipients:
        return
    from gateway.routes.projects.personal import bump_my_day

    for email in recipients:
        await bump_my_day(user.organization_id, email)


@asynccontextmanager
async def _savepoint(db: Any) -> AsyncIterator[None]:
    """A ``SAVEPOINT`` around one statement, so its error leaves the
    transaction usable. The test fakes have no nested transactions, so there
    it is a pass-through (the idiom of ``crm.core``)."""
    begin_nested = getattr(db, "begin_nested", None)
    if begin_nested is None:  # pragma: no cover — only the fakes lack it
        yield
        return
    async with begin_nested():
        yield


# ── The routes ──────────────────────────────────────────────────────────────


@router.get("/tasks/{task_id}/agent-runs", dependencies=_ENABLED)
async def list_task_agent_runs(
    task_id: str, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The runs of one task, newest first, each with its derived state and
    its open elicitation."""
    task_id = _parse_uuid(task_id, "Task")
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        await load_visible_task(db, vis, task_id)
        rows = (await db.execute(
            text(
                f"{_RUN_SELECT} WHERE r.task_id = CAST(:tid AS uuid) "
                "   AND r.task_id IS NOT NULL"
                " ORDER BY r.created_at DESC, r.id DESC LIMIT 50"
            ),
            {"tid": task_id, **needs_agent_binds(getattr(user, "organization_id", None))},
        )).fetchall()
        # SW-24. The newest handoff note of the task, for `get_task_context`.
        # It rides on this read, so the context makes no new gateway call.
        # SW-118: a note that holds only `to` has no text, so it is no note
        # here (:data:`_NOTE_WITH_TEXT_SQL`), as `newestHandoff` of the web.
        note = (await db.execute(
            text(
                "SELECT a.content, a.actor, a.actor_via, a.run_id, a.created_at"
                "  FROM pm_agent_run_activities a"
                " WHERE a.task_id = CAST(:tid AS uuid) AND a.type = 'response'"
                f"   AND {_NOTE_WITH_TEXT_SQL}"
                " ORDER BY a.seq DESC LIMIT 1"
            ),
            {"tid": task_id},
        )).fetchone()
        out = {"rows": await _runs_out(db, list(rows)), "handoff": _handoff_out(note)}
        # FORGE-STEER: ``reach`` and ``steers`` on the caller's own runs, only
        # while FORGE_STEER_ORGS holds the org. A lazy import: the module
        # imports this one.
        from gateway.routes.projects import agent_reach

        await agent_reach.decorate(db, user, list(rows), out["rows"])
        # SW-64. The unread notices of the caller's own OPEN runs of the task,
        # for `get_task_context`. It rides on this read, so the context makes
        # no new gateway call. The key is absent while the flag is off, and
        # when no open run of the task is the caller's own. So a person's read
        # never carries it, as for list_my_agent_runs.
        from gateway.routes.projects import agent_notices

        found = await agent_notices.notices_for(
            db, user, [r for r in rows if r.status in OPEN_STATUSES])
        if found:
            out[agent_notices.NOTICES_KEY] = [n for shown, _ in found.values() for n in shown]
        return out


#: SW-118. True in SQL when the activity ``a`` holds a handoff note with at
#: least one of the four texts. The write stores only a text that is not
#: empty (:func:`_handoff_of`), so a key that is there holds text. A note that
#: holds only ``to`` draws a map line, and it is no note for a reader.
_NOTE_WITH_TEXT_SQL = (
    "jsonb_exists_any(a.content -> 'handoff', ARRAY["
    + ", ".join(f"'{k}'" for k in HANDOFF_KEYS) + "])"
)


def _handoff_out(row: Any) -> dict[str, Any] | None:
    """The wire of the newest handoff note, or ``None`` (SW-24)."""
    if row is None:
        return None
    note = (from_jsonb(row.content) or {}).get("handoff")
    if not isinstance(note, dict):
        return None
    return {
        **{k: note.get(k) for k in HANDOFF_KEYS},
        "actor": row.actor, "actor_via": row.actor_via,
        "run_id": str(row.run_id), "created_at": wire(row.created_at),
    }


# ── One AI for each task (WS-55 EA-14a) ─────────────────────────────────────

#: The open run of a task, whoever holds it, with its idle time and the name
#: of its member. At most one row exists, because the partial unique index
#: ``pm_agent_runs_one_open_per_task`` allows one open run for each task.
#: SW-13c: ``connection_gone`` is true when the run's agent connection is
#: revoked or expired, and :func:`_free` then lets the gate take it over.
#: H-409 item 3 (task 748): the run is of the org of the bound session
#: (``filters.BOUND_ORG_SQL``), as defence in depth beside FORCE RLS.
_HOLDER_SQL = (
    f"SELECT r.*, {AGENT_RUN_STATE_SQL} AS state, "
    f" {run_idle_s_sql('r')} AS idle_s, "
    f" {connection_gone_sql('r')} AS connection_gone, "
    " (SELECT u.display_name FROM app_user u"
    "   WHERE lower(u.email) = lower(r.member_email) LIMIT 1) AS member_name "
    "FROM pm_agent_runs r WHERE r.task_id = CAST(:tid AS uuid) "
    "  AND r.task_id IS NOT NULL AND r.status = ANY(:open) "
    f"  AND r.organization_id = {BOUND_ORG_SQL} "
    "ORDER BY r.created_at DESC, r.id DESC LIMIT 1"
)

_NAME_SQL = (
    "SELECT display_name FROM app_user WHERE lower(email) = lower(:me) LIMIT 1"
)


async def _member_name(db: Any, email: str) -> str:
    found = (await db.execute(text(_NAME_SQL), {"me": email})).scalar()
    return str(found or email)


#: SW-13c fix round 1 (P2-a), and SW-7. The hint of a 409 whose holder is the
#: caller's OWN run from another session of the same client: another
#: terminal (SW-7), another machine, or an earlier sign-in (SW-13c). The
#: release checks the member and the stamp only, so the agent may end it.
SAME_CLIENT_HINT = (
    "This is your own run from another session of this client: another"
    " machine, an earlier sign-in, or another terminal when MCP sessions are"
    " on. If that session has ended, release it with release_task and this"
    " run_id, then claim again."
)


def _same_client(holder: Any, me: str | None, via: str | None,
                 connection: str | None, session: str | None = None) -> bool:
    """True when *holder* is of the caller's member and stamp, in ANOTHER
    session: another connection (SW-13c), or another MCP session of the same
    connection (SW-7). Only an agent caller passes a connection."""
    return (connection is not None and holder.member_email == me
            and holder.client_via == via
            and (str(holder.connection_id or "") != connection
                 or getattr(holder, "session_key", None) != session))


def _task_held(holder: Any, *, me: str | None = None, via: str | None = None,
               connection: str | None = None,
               session: str | None = None) -> HTTPException:
    """The 409 ``task_held``. The message names the holder, the client, the
    start and the last activity, and tells the caller to pick another task.

    SW-13c fix round 1: ``same_client`` is true when the holder is the
    caller's own run from another connection of the same client. Then the
    detail also carries ``run_id`` and :data:`SAME_CLIENT_HINT`, because only
    then may the caller release that run. Another member's run id never
    leaves."""
    name = holder.member_name or holder.member_email
    client = agent_oauth.client_label(holder.client_via)
    since = wire(holder.started_at or holder.created_at)
    last = wire(holder.last_activity_at)
    message = (
        f"Another AI session holds this task. {name} holds it through {client}. "
        f"The run began at {since}. The last activity was at {last}. "
        "Pick another task. Do not try this task again."
    )
    own = _same_client(holder, me, via, connection, session)
    detail: dict[str, Any] = {
        "error": TASK_HELD, "message": message, "same_client": own,
        "held_by": {
            "member": holder.member_email, "member_name": name,
            "client_via": holder.client_via, "client_name": client,
            "since": since, "last_activity_at": last,
        },
    }
    if own:
        detail["message"] = f"{message} {SAME_CLIENT_HINT}"
        detail["run_id"] = str(holder.id)
        detail["hint"] = SAME_CLIENT_HINT
    return HTTPException(status_code=409, detail=detail)


async def _system_activity(db: Any, run: Any, *, actor_email: str, via: str | None,
                           body: str, server_close: str | None = None,
                           extra: dict[str, Any] | None = None) -> None:
    """One ``response`` row on *run* that the SERVER writes, as the record of
    a takeover or a release. No comment and no notification.

    SW-10a: *server_close* names why the server closed the run (``archive``,
    ``done``, ``cancelled`` or ``archived``, and ``review`` since SW-18a).
    ``_server_closed`` reads it, so the agent may still leave one late
    summary."""
    content: dict[str, Any] = {"body": body, "system": True, **(extra or {})}
    if server_close is not None:
        content["server_close"] = server_close
    await db.execute(
        text(
            "INSERT INTO pm_agent_run_activities "
            "(run_id, task_id, type, content, ephemeral, signal, actor, actor_via) "
            "VALUES (CAST(:rid AS uuid), CAST(:tid AS uuid), 'response', "
            "        CAST(:content AS jsonb), false, NULL, :actor, :via)"
        ),
        {"rid": str(run.id), "tid": str(run.task_id), "actor": actor_email, "via": via,
         "content": _jsonb(content)},
    )


async def _take_over(db: Any, holder: Any, *, me: str, via: str | None) -> bool:
    """Move a run whose lease ended to ``abandoned``, and write the line
    "Taken over by <member>/<client>". False when the run moved in the
    meantime: a heartbeat changes ``last_activity_at``, so the guard misses
    and the caller reads the holder again. Task 1045b: a linked event renews
    the lease too, so the guard holds ``last_signal_at`` as well.

    AP-BUG-3. This is the one move out of ``awaiting`` that does not go
    through :func:`_move_run`, so it closes the question bells itself."""
    ts = await _clock(db)
    to = transition(holder.status, "abandon")
    moved = (await db.execute(
        text(
            "UPDATE pm_agent_runs SET status = :to, ended_at = :ts, session_key = NULL "
            " WHERE id = CAST(:rid AS uuid) AND status = ANY(:open) "
            "   AND last_activity_at = :seen"
            "   AND last_signal_at IS NOT DISTINCT FROM CAST(:signal AS timestamptz)"
            " RETURNING id"
        ),
        {"to": to, "ts": ts, "rid": str(holder.id),
         "open": list(AGENT_RUN_OPEN_STATUSES), "seen": holder.last_activity_at,
         "signal": getattr(holder, "last_signal_at", None)},
    )).fetchone()
    if moved is None:
        return False
    # SW-39: the open children of the old run end with it.
    await _end_children(db, str(holder.id), to, ts)
    await _close_question_bells(db, holder, to)
    client = agent_oauth.client_label(via) if via else "the app"
    await _system_activity(
        db, holder, actor_email=me, via=via,
        body=f"Taken over by {await _member_name(db, me)}/{client}",
    )
    return True


#: FORGE-6b (``metorite_forge.md`` §14.2 FORGE-6b item 6). The abandon of a
#: run whose answer went to a new run. It is not :func:`_take_over`: the
#: guard there tests ``last_activity_at``, and the answer changed it. It moves
#: the run only while its status is open.
_ANSWER_ABANDON_SQL = (
    "UPDATE pm_agent_runs SET status = :to, ended_at = :ts, session_key = NULL"
    " WHERE id = CAST(:rid AS uuid) AND task_id IS NOT NULL AND status = ANY(:open)"
    " RETURNING id"
)


async def hand_run_to_seat(db: Any, run: Any, *, seat: str, via: str,
                           body: str) -> str | None:
    """FORGE-6b (``metorite_forge.md`` §4.9 item 2). On the LOCKED open
    *run* of a task: move it to ``abandoned``, and open a new ``created``
    run of the same task and member at *seat*, with the stamp *via*, no
    session key and no act of an agent. The id of the new run, or ``None``
    when the run was not open or the insert found another open run of the
    task. The caller holds a savepoint and rolls it back on ``None``.

    The abandon comes first, because the index
    ``pm_agent_runs_one_open_per_task`` is not deferrable. As in
    :func:`_take_over`, the open children end and the question bells close.
    *body* is the fixed system line on the old run. Only
    ``agent_run_starts.start_answer_run`` calls it, for an answer, for the
    recover step of a restarted machine (FORGE-10a) and for the press on a
    silent machine (FORGE-4c)."""
    rid = str(run.id)
    ts = await _clock(db)
    to = transition(run.status, "abandon")
    gone = (await db.execute(text(_ANSWER_ABANDON_SQL), {
        "to": to, "ts": ts, "rid": rid, "open": list(AGENT_RUN_OPEN_STATUSES)})).fetchone()
    if gone is None:
        return None
    await _end_children(db, rid, to, ts)
    # The answer moved the run out of `awaiting`, so this marks no bell in the
    # common case. A run that asked again keeps no bell that asks.
    await _close_question_bells(db, run, to)
    await _system_activity(db, run, actor_email=run.member_email, via=None, body=body)
    made = (await db.execute(text(_INSERT_RUN_SQL), {
        "tid": str(run.task_id), "me": run.member_email, "cid": seat, "via": via,
        "status": "created", "by": run.member_email, "started": None, "link": None,
        "ts": ts, "agent_ts": None, "key": None, "sk": None, "label": None, "own": None,
        **_place_binds(None),
    })).fetchone()
    return str(made.id) if made is not None else None


#: Task 4996. The caller's own connection as a row of the bound org, so
#: ``filters.connection_gone_sql`` reads it as it reads the connection of a
#: run. ONE text for the gate check (:data:`_OWN_CONNECTION_GONE_SQL`) and
#: the live arm of each insert (:data:`OWN_CONNECTION_LIVE_SQL`, task 5005).
#: ``:own`` is NULL for a person.
_OWN_CONNECTION_ROW = (
    f"(SELECT CAST(:own AS uuid) AS connection_id, {BOUND_ORG_SQL} AS organization_id)"
    " own_conn"
)

_OWN_CONNECTION_GONE_SQL = (
    f"SELECT {connection_gone_sql('own_conn')} FROM {_OWN_CONNECTION_ROW}"
)

#: Task 5005. The live arm of each insert of ``pm_agent_runs``: a FROM and a
#: WHERE that give no row when the caller's own connection (``:own``) is
#: revoked or expired. ``:own`` NULL passes: a person, or a Studio request.
#: ONE text for :data:`_INSERT_RUN_SQL`, :data:`_INSERT_CHILD_SQL` and
#: ``gateway.app_requests._INSERT_APP_RUN_SQL``, so the three inserts and
#: :data:`_OWN_CONNECTION_GONE_SQL` read one rule. The predicate is in
#: parentheses, so an insert can add an arm with AND. Task 5008: the two
#: updates of a child, :data:`_MOVE_JOB_SQL` and :data:`_STOP_CHILD_SQL`,
#: read the same text as their FROM and the start of their WHERE.
OWN_CONNECTION_LIVE_SQL = (
    f" FROM {_OWN_CONNECTION_ROW}"
    f" WHERE (own_conn.connection_id IS NULL OR NOT {connection_gone_sql('own_conn')}) "
)

#: The detail of the default deny. Branch 0 answers it for a revoked or an
#: expired connection (``deps._agent_user`` step 4), so the gate answers the
#: same 401 when the connection dies after the sign-in.
_SIGNED_OUT = "Authentication required"


async def _refuse_dead_connection(db: Any, connection: str | None) -> None:
    """Task 4996. Raise the 401 of branch 0 when the AGENT caller's own
    *connection* is revoked or expired. A person passes ``None``, and the
    check does nothing.

    Branch 0 read the connection live, but a revoke can commit after that
    read. Then a takeover or a new run would act for a connection that the
    member already ended. The gate calls this before each step that lets the
    caller write. The insert has the same arm, for a revoke that commits
    after this check."""
    if connection is None:
        return
    gone = (await db.execute(text(_OWN_CONNECTION_GONE_SQL), {"own": connection})).scalar()
    if gone is True:
        _log.warning("agent_runs.connection_gone", connection_id=connection)
        raise HTTPException(status_code=401, detail=_SIGNED_OUT)


def _free(holder: Any) -> bool:
    """True when *holder*, an open run of :data:`_HOLDER_SQL`, keeps its task
    no longer: its lease ended, or its connection is revoked or expired
    (SW-13c, ``filters.holder_free``)."""
    return holder_free(holder.status, float(holder.idle_s),
                       getattr(holder, "connection_gone", False) is True)


def _agent_session(user: UserContext) -> str | None:
    """SW-7 (spec §12.5). The MCP session key of an AGENT caller, from
    ``UserContext.agent``, which branch 0 fills from the SIGNED
    ``X-Agent-Session``. Never from a body. ``None`` for a person, and for an
    agent call outside an MCP session."""
    agent = getattr(user, "agent", None)
    return getattr(agent, "session_key", None) if agent is not None else None


def _agent_connection(user: UserContext) -> str | None:
    """SW-13c. The connection of an AGENT caller, from ``UserContext.agent``,
    which branch 0 builds from the signed ``X-Agent-Connection`` and the token
    row. Never from a body. ``None`` for a person."""
    agent = getattr(user, "agent", None)
    return str(agent.connection_id) if agent is not None else None


async def check_fix_run(db: Any, run: Any, user: UserContext) -> None:
    """FORGE-12 (``metorite_forge.md`` §9 rule B4). The ONE call of
    ``agent_run_starts.check_fix_claim`` for a route that writes on a run it
    has locked. It does nothing for a person, and for a run with no task.

    Each agent write route on one run calls it after :func:`_lock_run`: the
    activity, the plan, the outside decision, the dispatch, the finish, the
    release, and the sub-agent and job reports (:func:`_parent_for_child`).
    The gate :func:`_gate_task` calls ``check_fix_claim`` itself for a start,
    an adoption and a takeover."""
    if getattr(user, "agent", None) is None or getattr(run, "task_id", None) is None:
        return
    from gateway.routes.projects import agent_run_starts as forge

    await forge.check_fix_claim(db, str(run.task_id), connection=_agent_connection(user),
                                organization_id=getattr(user, "organization_id", None))


async def _own_run(db: Any, args: dict[str, Any], session: str | None) -> Any | None:
    """The caller's own open run (:data:`_OPEN_RUN_SQL`), or None. SW-7: an
    agent session adopts an own run that has no session key.

    Task 5019: an adoption that writes no row reads the caller's connection
    again (:func:`_refuse_dead_connection`). A sibling session that won the
    race passes, and the read below then finds a holder. A connection that
    died after the read of the own run is the 401 of branch 0, not the
    ``task_held`` of a lost race."""
    own = (await db.execute(text(_OPEN_RUN_SQL), args)).fetchone()
    if own is not None and session is not None and own.session_key is None:
        adopted = (await db.execute(text(_ADOPT_SQL), {
            "rid": str(own.id), "sk": session, "own": args["cid"]})).fetchone()
        if adopted is None:
            await _refuse_dead_connection(db, args["cid"])
        own = (await db.execute(text(_OPEN_RUN_SQL), args)).fetchone()
    return own


async def _gate_task(db: Any, task_id: str, me: str, *, via: str,
                     connection: str | None, session: str | None) -> Any | None:
    """The ONE gate of EA-14a, before any run opens on *task_id*.

    * The caller's own open run (same member, same client, EA12-6): that run.
      SW-13c: for an AGENT caller, *connection* is its own connection, and
      the run must carry it too. Two machines of one member share the stamp,
      so a run of the same member and stamp on ANOTHER connection is a
      holder like any other. A person passes ``None`` and keeps the old rule.
      SW-7: an agent's own run is of its own MCP *session* too. A run with no
      session key (a member start, or a run from before SW-7) counts as the
      own run of any session of its connection, and the gate stamps the
      caller's key on it (adoption). A sibling session that loses the race
      to adopt reads the run again and finds a holder.
    * No open run: None. The caller may insert.
    * Another run whose lease ended (and, for a question, three leases), or
      whose connection is revoked or expired (SW-13c): the run moves to
      ``abandoned``, and None comes back.
    * Any other open run: 409 ``task_held``. Task 4994: first the gate reads
      the own run again. A start of this caller can commit between the first
      read and the read of the holder, because each statement sees new
      commits. Then the holder is the caller's own run, and the gate returns
      it.
    * Task 4996: an AGENT caller whose own connection is revoked or expired
      gets the 401 of branch 0 (:func:`_refuse_dead_connection`). The gate
      checks after each holder read, before it returns None, a 409 or a
      takeover. So a live holder of another member gives the 401 too, not
      ``task_held``. The
      own-run read skips a run of a dead connection, so the caller's own run
      reads as a free holder. Without the check, the gate took that run
      over. :data:`_INSERT_RUN_SQL` reads the connection too, so a revoke
      that commits after the check writes no run. The caller then runs this
      gate again and gets the 401, and the 401 rolls back the takeover.

    There is no task row lock. The arbiter is the partial unique index
    ``pm_agent_runs_one_open_per_task``: two callers that both read "free"
    both insert, and the second insert finds no row (``ON CONFLICT DO
    NOTHING``), so the caller runs this gate again and gets ``task_held``.
    A takeover locks only the old run, with the guard on ``last_activity_at``.
    So the gate never takes the task row before a run, which keeps the lock
    order of ``open_run_for_claim`` (run, then task row).

    FORGE-12 (``metorite_forge.md`` §9 rule B4). For an AGENT caller, the
    gate first runs ``agent_run_starts.check_fix_claim``. So a start, an
    adoption and a takeover of a task with an open fix order need the pinned
    box connection too, as the claim does. A person passes ``None``, and
    with ``FORGE_FIX_ORGS`` off the check does nothing.
    """
    if connection is not None:
        from gateway.routes.projects import agent_run_starts as forge

        await forge.check_fix_claim(db, task_id, connection=connection,
                                    organization_id=current_tenant())
    args = _open_run_args(task_id, me, via, connection, session)
    own = await _own_run(db, args, session)
    if own is not None:
        return own
    for _ in range(3):
        holder = (await db.execute(
            text(_HOLDER_SQL), {"tid": task_id, "open": list(AGENT_RUN_OPEN_STATUSES)},
        )).fetchone()
        # Task 4996: a dead own connection gets the 401 in each branch below.
        await _refuse_dead_connection(db, connection)
        if holder is None:
            return None
        if not _free(holder):
            own = await _own_run(db, args, session)  # task 4994
            if own is not None:
                return own
            raise _task_held(holder, me=me, via=via, connection=connection,
                             session=session)
        if await _take_over(db, holder, me=me, via=via):
            return None
    raise HTTPException(status_code=409, detail="Try the call again.")


async def _clear_for_reopen(db: Any, run: Any, user: UserContext) -> None:
    """A member's prompt opens a ``completed`` run again. The task must have
    no OTHER open run, or the unique index would refuse the move with a 500.
    A run whose lease ended, or whose connection is revoked or expired
    (SW-13c), is taken over, as a claim would."""
    holder = (await db.execute(
        text(_HOLDER_SQL), {"tid": str(run.task_id), "open": list(AGENT_RUN_OPEN_STATUSES)},
    )).fetchone()
    if holder is None or str(holder.id) == str(run.id):
        return
    via = _agent_via(user)
    if not _free(holder) or not await _take_over(db, holder, me=_member(user), via=via):
        raise _task_held(holder, me=_member(user), via=via,
                         connection=_agent_connection(user),
                         session=_agent_session(user))


#: Task 4996: the live arm. ``:own`` is the AGENT caller's own connection,
#: and the insert writes no row when that connection is revoked or expired
#: (:data:`_OWN_CONNECTION_ROW`). So a revoke that commits after the gate's
#: check still opens no run. The caller reads "no row" as it reads a lost
#: race, runs the gate again, and the gate answers the 401. A person binds
#: NULL, and the arm holds. A SELECT gives no column type to its binds, so
#: each value has its own CAST.
_INSERT_RUN_SQL = (
    "INSERT INTO pm_agent_runs "
    "(task_id, member_email, connection_id, client_via, status, started_by, "
    " started_at, external_link, last_activity_at, last_agent_activity_at, "
    " idempotency_key, session_key, agent_label, agent_host, agent_model, "
    " agent_host_kind, role) "
    "SELECT CAST(:tid AS uuid), CAST(:me AS text), CAST(:cid AS uuid), "
    "       CAST(:via AS text), CAST(:status AS text), CAST(:by AS text), "
    "       CAST(:started AS timestamptz), CAST(:link AS text), "
    "       CAST(:ts AS timestamptz), CAST(:agent_ts AS timestamptz), "
    "       CAST(:key AS text), CAST(:sk AS text), "
    "       CAST(:label AS text), CAST(:host AS text), CAST(:model AS text), "
    "       CAST(:kind AS text), CAST(:role AS text) "
    f"{OWN_CONNECTION_LIVE_SQL}"
    "ON CONFLICT DO NOTHING RETURNING id"
)


#: CIV-14a. The newest link of the run's own caller wins.
_SET_LINK_SQL = (
    "UPDATE pm_agent_runs SET external_link = :link "
    " WHERE id = CAST(:rid AS uuid) AND external_link IS DISTINCT FROM :link"
)


async def _set_run_link(db: Any, run_id: str, link: str | None) -> None:
    """Set the link of an open run that the caller already owns. A call with no
    link keeps the old one. The run came from the gate (``_gate_task``), so it
    is the run of this member and connection (CIV-14a)."""
    if link is None:
        return
    await db.execute(text(_SET_LINK_SQL), {"rid": run_id, "link": link})


#: SW-7b. The newest label of the run's own agent session wins.
_SET_LABEL_SQL = (
    "UPDATE pm_agent_runs SET agent_label = CAST(:label AS text) "
    " WHERE id = CAST(:rid AS uuid) AND agent_label IS DISTINCT FROM CAST(:label AS text)"
)


async def _set_run_label(db: Any, run_id: str, label: str | None) -> None:
    """SW-7b. Set the label of an open run that the caller already owns, as
    :func:`_set_run_link` sets the link. A call with no label keeps the old
    one. A Resume and a reopen clear the label (:func:`_clear_run_label`), so
    a label never outlives its session on an open run. The run came from the
    gate, so the label never chooses the run."""
    if label is None:
        return
    await db.execute(text(_SET_LABEL_SQL), {"rid": run_id, "label": label})


#: SW-104. The newest place of the run's own agent session wins, value by
#: value. A value that the call did not send keeps the old one.
_SET_PLACE_SQL = (
    "UPDATE pm_agent_runs SET"
    " agent_host = COALESCE(CAST(:host AS text), agent_host),"
    " agent_model = COALESCE(CAST(:model AS text), agent_model),"
    " agent_host_kind = COALESCE(CAST(:kind AS text), agent_host_kind),"
    " role = COALESCE(CAST(:role AS text), role)"
    " WHERE id = CAST(:rid AS uuid)"
    "   AND (agent_host IS DISTINCT FROM COALESCE(CAST(:host AS text), agent_host)"
    "        OR agent_model IS DISTINCT FROM COALESCE(CAST(:model AS text), agent_model)"
    "        OR agent_host_kind IS DISTINCT FROM"
    "           COALESCE(CAST(:kind AS text), agent_host_kind)"
    "        OR role IS DISTINCT FROM COALESCE(CAST(:role AS text), role))"
)


def _place_binds(place: AgentPlace | None) -> dict[str, str | None]:
    """The binds ``host``, ``model`` and ``kind`` of *place* (SW-104), and
    ``role`` (SW-59a)."""
    place = place or AgentPlace()
    return {"host": place.host, "model": place.model, "kind": place.host_kind,
            "role": place.role}


async def _set_run_place(db: Any, run_id: str, place: AgentPlace | None) -> None:
    """SW-104. Set the machine, its kind and the model of an open run that the
    caller already owns, as :func:`_set_run_label` sets the label. SW-59a:
    and the role, by the same rule, so a later role replaces it. A value
    that the call did not send keeps the old one. A Resume and a reopen clear
    them with the label (:func:`_clear_run_label`). The run came from the
    gate, so the place never chooses the run."""
    if place is None or place.empty():
        return
    await db.execute(text(_SET_PLACE_SQL), {"rid": run_id, **_place_binds(place)})


#: SW-107. The named run and its dispatchers, up to
#: :data:`DISPATCH_LOOP_STEPS` steps. It runs in the caller's tenant session,
#: so RLS hides a run of another organization, and the walk stops there. Only
#: a task run can dispatch (AD-16).
_DISPATCH_CHAIN_SQL = (
    "WITH RECURSIVE chain (id, up, step) AS ("
    " SELECT r.id, r.dispatched_by_run_id, 1 FROM pm_agent_runs r"
    "  WHERE r.id = CAST(:d AS uuid) AND r.task_id IS NOT NULL"
    " UNION ALL"
    " SELECT r.id, r.dispatched_by_run_id, c.step + 1 FROM chain c"
    "   JOIN pm_agent_runs r ON r.id = c.up"
    "  WHERE c.step < :steps AND r.task_id IS NOT NULL"
    ") SELECT id, step FROM chain"
)

#: SW-107. A value replaces the old one. The call writes only on a change.
#:
#: Task 5019: the live arm of :data:`OWN_CONNECTION_LIVE_SQL`. ``:own`` is
#: the caller's own connection, so a revoke that commits after the gate
#: writes no dispatcher. :func:`set_run_dispatcher` then reads the
#: connection again and answers the 401.
_SET_DISPATCHER_SQL = (
    "UPDATE pm_agent_runs SET dispatched_by_run_id = CAST(:d AS uuid)"
    f"{OWN_CONNECTION_LIVE_SQL}"
    "  AND pm_agent_runs.id = CAST(:rid AS uuid)"
    "   AND pm_agent_runs.dispatched_by_run_id IS DISTINCT FROM CAST(:d AS uuid)"
    " RETURNING pm_agent_runs.id"
)


async def set_run_dispatcher(db: Any, run_id: str | None,
                             dispatched_by: str | None, *, own: str | None) -> str | None:
    """SW-107 (``agent_coordination.md`` §3.12.3). Set the dispatcher of a run
    that the caller already owns. Return ``None``, or the code of
    :data:`DISPATCH_DROPS` when the value drops.

    *db* is the caller's tenant session, so RLS hides a run of another
    organization. The value drops when the session cannot read that run, when
    it is the run itself, or when the run is among its dispatchers within
    :data:`DISPATCH_LOOP_STEPS` steps. A dropped value fails nothing: the
    caller adds the text of its code as a ``warning``. A call with no value
    keeps the old one, as :func:`_set_run_place` does. A Resume and a reopen
    keep the dispatcher by design, so a lane that restarts keeps its line
    (§3.12.3).

    The chain read takes no lock, and the UPDATE's foreign key check takes a
    KEY SHARE lock on the dispatcher row. A dispatcher that a delete removes
    between the two makes that check fail (23503). A savepoint maps the
    failure to the ``unknown`` drop, so the claim still works.

    Two concurrent calls can each pass the loop check and together make a
    loop, because neither sees the other's write. So each reader that walks
    the dispatchers (the map, SW-109) must bound its walk. The map reads one
    step only.

    Display data only. The run came from the gate, so the value never
    chooses a run, and no authorization check, visibility rule, run slot or
    session key reads it. Fence: ``test_agent_label_fence.py``.

    Task 5019. *own* is the caller's own connection (``None`` for a
    person). The UPDATE has the live arm, so it changes no row when that
    connection is revoked or expired. An UPDATE that changes no row reads
    the connection again, and a dead one is the 401 of branch 0. The 401
    rolls back the run that the claim or the start opened.
    """
    if dispatched_by is None:
        return None
    if run_id is None:
        return "no_run"
    chain = (await db.execute(text(_DISPATCH_CHAIN_SQL), {
        "d": dispatched_by, "steps": DISPATCH_LOOP_STEPS})).fetchall()
    if not chain:
        return "unknown"
    for row in chain:
        if str(row.id) == run_id:
            return "self" if int(row.step) == 1 else "loop"
    try:
        async with _savepoint(db):
            changed = (await db.execute(text(_SET_DISPATCHER_SQL), {
                "rid": run_id, "d": dispatched_by, "own": own})).fetchone()
    except IntegrityError:
        # The dispatcher went after the chain read (23503). Drop, never fail.
        return "unknown"
    if changed is None:
        # Task 5019: the same value again, or the caller's connection died
        # after the gate and the live arm changed no row.
        await _refuse_dead_connection(db, own)
    return None


def warn_dispatch(result: dict[str, Any], dropped: str | None) -> None:
    """SW-107. Add the fixed text of a dropped ``dispatched_by`` to the
    ``warning`` of *result*, after any warning it holds (SW-63), and its code
    as ``dispatched_by_dropped``. The text holds no user text."""
    if dropped is None:
        return
    said = result.get("warning")
    note = DISPATCH_DROPS[dropped]
    result["warning"] = f"{said} {note}" if isinstance(said, str) and said else note
    result["dispatched_by_dropped"] = dropped


#: SW-108b-2 (``agent_coordination.md`` §3.12.10, Q4). The newest open
#: dispatch record of the task for the label of the session, in the window of
#: the map (``agent_summary.MAP_ENDED_WINDOW_S``). A NULL label takes only a
#: row with no label. The pick takes NO lock: :func:`_take_dispatch` locks the
#: dispatcher run first (:data:`_DISPATCHER_SHARE_SQL`), and the record after
#: it (:data:`_DISPATCH_LOCK_SQL`). A delete of the dispatcher run locks that
#: run first and the record after it, through the CASCADE of
#: ``dispatcher_run_id``. So both take the two rows in one order, and no
#: deadlock forms (review P2 of 2026-11-30). The org predicate is defence in
#: depth beside FORCE RLS. The label test is display data: it picks the line
#: of a map, and it chooses no run, holder or session. The label fence names
#: this statement as its one display exemption of the table.
_DISPATCH_PICK_SQL = (
    "SELECT d.id, d.dispatcher_run_id FROM pm_agent_dispatches d"
    " WHERE d.organization_id = CAST(:org AS uuid)"
    "   AND d.task_id = CAST(:tid AS uuid)"
    "   AND d.used_by_run_id IS NULL"
    "   AND d.created_at > now() - make_interval(secs => :window)"
    "   AND d.agent_label IS NOT DISTINCT FROM CAST(:label AS text)"
    " ORDER BY d.created_at DESC, d.id DESC LIMIT 1"
)

#: SW-108b-2, the first lock. The KEY SHARE lock on the dispatcher run, the
#: lock that the foreign key of :func:`set_run_dispatcher` takes later. A run
#: that a delete removed gives no row, and the claim takes no record.
#: ``NOWAIT`` (delta review of 2026-11-30): the claim never waits on the
#: dispatcher run. A run that another transaction holds (a delete, a bulk
#: delete, the CASCADE ``SET NULL`` of a delete) gives 55P03, and
#: :func:`_take_dispatch` maps it to no record. So no wait cycle can pass
#: through the dispatcher run.
_DISPATCHER_SHARE_SQL = (
    "SELECT 1 FROM pm_agent_runs WHERE id = CAST(:d AS uuid) AND task_id IS NOT NULL"
    " FOR KEY SHARE NOWAIT"
)

#: SW-108b-2, the second lock. The record of the pick, by its id, while it is
#: unused. ``FOR UPDATE`` holds it until the claim commits, so two claims
#: never take one record. A record that another claim used, or that a delete
#: removed, gives no row.
_DISPATCH_LOCK_SQL = (
    "SELECT d.id, d.dispatcher_run_id FROM pm_agent_dispatches d"
    " WHERE d.id = CAST(:id AS uuid) AND d.used_by_run_id IS NULL FOR UPDATE"
)

#: SW-108b-2 (Q6). The claim marks the row that it took. The test of
#: ``used_by_run_id`` holds again here, so a row is used once.
_DISPATCH_MARK_SQL = (
    "UPDATE pm_agent_dispatches SET used_by_run_id = CAST(:rid AS uuid)"
    " WHERE id = CAST(:id AS uuid) AND used_by_run_id IS NULL"
)

#: SW-108b-2 (review P2). A lock error inside :func:`_take_dispatch` rolls
#: back to its savepoint, and the claim takes no record: a deadlock (40P01)
#: or a lock that is not available (55P03). That is the SW-107 result.
_DISPATCH_LOCK_ERRORS = frozenset({"40P01", "55P03"})

#: SW-108b-2 (Q3). The label of the session, as the claim or the start wrote
#: it on its own run.
_RUN_LABEL_SQL = (
    "SELECT agent_label FROM pm_agent_runs WHERE id = CAST(:rid AS uuid)"
    " AND task_id IS NOT NULL"
)


def _dispatch_record_on(user: UserContext) -> bool:
    """SW-108b-1 and SW-108b-2. The dispatch record is dark until both
    ``AGENT_DISPATCH_RECORD_ORGS`` (``agent_oauth.dispatch_record_allowed``)
    and ``AGENT_MAP_ORGS`` (:func:`_child_writes_on`) allow the org of the
    signed context. The route and the claim read the same two flags."""
    return (agent_oauth.dispatch_record_allowed(getattr(user, "organization_id", None))
            and _child_writes_on(user))


async def _take_dispatch(db: Any, user: UserContext, vis: Any, task_id: str,
                         run_id: str, label: str | None) -> Any:
    """SW-108b-2 (Q5). Take the open record of *task_id* for *label*, or
    return ``None``.

    The steps, in this order: the pick with no lock, the KEY SHARE lock on
    the dispatcher run, the lock on the record by its id. Then the record
    wins only when *user* sees its dispatcher run through the ONE sight rule
    (``agent_summary.run_seen_by``), and when :func:`set_run_dispatcher`
    links that run with no drop. Then the claim marks the record used. A
    record that fails a test stays unused, and it makes no warning, so a
    hidden dispatcher leaks no id.

    The steps run in a savepoint. A lock error of
    :data:`_DISPATCH_LOCK_ERRORS` rolls them back, and the claim takes no
    record and passes, as SW-107 did."""
    try:
        async with _savepoint(db):
            return await _take_dispatch_steps(db, user, vis, task_id, run_id, label)
    except DBAPIError as exc:
        if _sqlstate_of(exc) not in _DISPATCH_LOCK_ERRORS:
            raise
        return None


def _sqlstate_of(exc: BaseException) -> str | None:
    """The SQLSTATE of *exc*, or of a driver error under it. SQLAlchemy wraps
    the asyncpg error, so the walk reads ``orig`` and ``__cause__``."""
    seen: BaseException | None = exc
    for _ in range(5):
        if seen is None:
            return None
        code = getattr(seen, "sqlstate", None) or getattr(seen, "pgcode", None)
        if isinstance(code, str):
            return code
        seen = getattr(seen, "orig", None) or seen.__cause__
    return None


async def _take_dispatch_steps(db: Any, user: UserContext, vis: Any, task_id: str,
                               run_id: str, label: str | None) -> Any:
    """The steps of :func:`_take_dispatch`, inside its savepoint."""
    from gateway.routes.projects.agent_summary import MAP_ENDED_WINDOW_S, run_seen_by

    pick = (await db.execute(text(_DISPATCH_PICK_SQL), {
        "org": str(vis.organization_id), "tid": task_id, "window": MAP_ENDED_WINDOW_S,
        "label": label,
    })).fetchone()
    if pick is None:
        return None
    dispatcher = str(pick.dispatcher_run_id)
    if (await db.execute(text(_DISPATCHER_SHARE_SQL), {"d": dispatcher})).fetchone() is None:
        return None
    row = (await db.execute(text(_DISPATCH_LOCK_SQL), {"id": str(pick.id)})).fetchone()
    if row is None:
        return None
    if not await run_seen_by(db, user, vis, dispatcher):
        return None
    if await set_run_dispatcher(db, run_id, dispatcher,
                                own=_agent_connection(user)) is not None:
        return None
    await db.execute(text(_DISPATCH_MARK_SQL), {"rid": run_id, "id": str(row.id)})
    return row


async def resolve_run_dispatcher(db: Any, user: UserContext, vis: Any, task_id: str,
                                 run_id: str | None, sent: str | None) -> str | None:
    """SW-108b-2 (``agent_coordination.md`` §3.12.10, Q1 to Q6). Set the
    dispatcher of the caller's own run *run_id* on *task_id*. Return ``None``,
    or the code of :data:`DISPATCH_DROPS` for :func:`warn_dispatch`.

    The claim and the start call it after the run opens, and before
    ``lock_task``. *sent* is the ``dispatched_by`` of the worker, already
    checked by :func:`dispatched_by_of`.

    While a flag of :func:`_dispatch_record_on` is off, for a person, and
    with no run, it is exactly :func:`set_run_dispatcher`, and it reads no
    record. Else the sources come in this order:

    1. The session has a label: the record of that label wins over *sent*.
       The answer is ``replaced`` when *sent* names another run.
    2. Else *sent*, through :func:`set_run_dispatcher`.
    3. Else a record with no label.

    The lock order is the own run (the claim already wrote it), then the
    KEY SHARE lock on the dispatcher run, then the record (``FOR UPDATE``),
    then the task row of the caller. The KEY SHARE lock is ``NOWAIT``, so
    the claim never waits on the dispatcher run. A dispatcher run that
    another transaction holds means no record for this claim. A delete of
    the dispatcher run takes the run before the record too. A lock error
    gives no record and no 500 (:func:`_take_dispatch`). Display data
    only: no gate, holder rule, visibility rule or session key reads a
    record."""
    own = _agent_connection(user)
    if run_id is None or getattr(user, "agent", None) is None or not _dispatch_record_on(user):
        return await set_run_dispatcher(db, run_id, sent, own=own)
    label = (await db.execute(text(_RUN_LABEL_SQL), {"rid": run_id})).scalar()
    if label is not None:
        taken = await _take_dispatch(db, user, vis, task_id, run_id, label)
        if taken is not None:
            return "replaced" if sent is not None and sent != str(taken.dispatcher_run_id) else None
    if sent is not None:
        return await set_run_dispatcher(db, run_id, sent, own=own)
    await _take_dispatch(db, user, vis, task_id, run_id, None)
    return None


#: SW-7b. The clear of the label when the run passes to the next session.
#: SW-104: the machine, its kind and the model of that session go with it.
_CLEAR_LABEL_SQL = (
    "UPDATE pm_agent_runs SET agent_label = NULL, agent_host = NULL,"
    " agent_model = NULL, agent_host_kind = NULL, role = NULL, reach = NULL"
    " WHERE id = CAST(:rid AS uuid)"
    "   AND (agent_label IS NOT NULL OR agent_host IS NOT NULL"
    "        OR agent_model IS NOT NULL OR agent_host_kind IS NOT NULL"
    "        OR role IS NOT NULL OR reach IS NOT NULL)"
)


async def _clear_run_label(db: Any, run_id: str) -> None:
    """SW-7b. Clear the label of a run that passes to the next session of
    its connection: a Resume (it clears the key) and a reopen. A label never
    outlives its session on an open run, so a call with no label can always
    keep the old one (:func:`_set_run_label`). It is a separate statement,
    so no run-slot rule names the label (the fence of §3.7). SW-104: the
    machine, its kind and the model go in the same statement, by the same
    rule. SW-59a: so does the role, because it is the role of that session.
    SW-107: the dispatcher stays by design (§3.12.3). FORGE-STEER: ``reach``
    goes too, because it opens the session that ran the run."""
    await db.execute(text(_CLEAR_LABEL_SQL), {"rid": run_id})


#: The ONE open-run read of EA12-6: the open run of a task for a member and a
#: client stamp. The start, the archive request and the claim read it.
#:
#: It matches the stamp of the caller only. When the connection's client id
#: gives a slug, an open run under its legacy host stamp ``mcp:<host>`` is not
#: found (H-356 closed the window of EA-13a fix round 1, spec §12.2 item 1).
#: When it gives no slug, ``mcp:<host>`` is the caller's own stamp, so the
#: read finds that run.
#:
#: SW-13c: ``:cid`` is the connection of an AGENT caller, and the run must
#: carry it. A person binds NULL, and the read keeps the old rule (member and
#: stamp). One query for both, so the rule cannot fork.
#:
#: Fix round 1 (P2-b): a run whose connection is revoked or expired is never
#: anyone's own. So a person's start does not write into a dead run that the
#: next claim abandons: the gate takes it over, and a new run opens on the
#: live connection that the person names. An agent's own connection is live
#: (branch 0 refuses a dead one), so the arm changes nothing for an agent.
#:
#: SW-7 (spec §12.5): an agent also binds its MCP session key ``:sk``. Its
#: own run carries that key, or no key (the transition rule: a member start
#: and a run from before SW-7). An agent with no session owns only runs with
#: no key, so leaving the header out never reaches the run of a session. A
#: person binds NULL connection and skips the arm.
_OPEN_RUN_SQL = (
    f"{_RUN_SELECT} WHERE r.task_id = CAST(:tid AS uuid) AND r.member_email = :me "
    "   AND r.task_id IS NOT NULL"
    "   AND r.status = ANY(:open) AND r.client_via = :via "
    "   AND (CAST(:cid AS uuid) IS NULL OR r.connection_id = CAST(:cid AS uuid)) "
    "   AND (CAST(:cid AS uuid) IS NULL OR r.session_key IS NULL "
    "        OR r.session_key = CAST(:sk AS text)) "
    f"   AND NOT {connection_gone_sql('r')} "
    " ORDER BY r.created_at DESC LIMIT 1"
)


def _open_run_args(task_id: str, me: str, via: str,
                   connection: str | None, session: str | None) -> dict[str, Any]:
    """The binds of :data:`_OPEN_RUN_SQL`. *connection* (SW-13c) and
    *session* (SW-7) have no default, so each caller names them. SW-121e2:
    the binds of ``needs_agent``, for the bound tenant of the session."""
    return {"tid": task_id, "me": me, "via": via, "cid": connection, "sk": session,
            "open": list(AGENT_RUN_OPEN_STATUSES), **_bound_needs_agent_binds()}


#: SW-7: the adoption of a run with no session key by the first agent
#: session that the gate finds it for. The guard on NULL makes a race of two
#: sibling sessions give the run to ONE of them.
#:
#: Task 5019: the live arm of :data:`OWN_CONNECTION_LIVE_SQL`. ``:own`` is
#: the caller's own connection, so a revoke that commits after the read of
#: the own run writes no key. :func:`_own_run` then reads the connection
#: again and answers the 401.
_ADOPT_SQL = (
    "UPDATE pm_agent_runs SET session_key = :sk"
    f"{OWN_CONNECTION_LIVE_SQL}"
    "  AND pm_agent_runs.id = CAST(:rid AS uuid) AND pm_agent_runs.session_key IS NULL"
    " RETURNING pm_agent_runs.id"
)


async def _replay_start(db: Any, me: str, key: str | None, task_id: str) -> dict | None:
    """The first answer of a start that carried this ``idempotency_key``, or
    None. A key that started a run on another task is a 409."""
    if not key:
        return None
    by_key = (await db.execute(
        text(f"{_RUN_SELECT} WHERE r.member_email = :me AND r.idempotency_key = :key"
             " AND r.task_id IS NOT NULL"),
        {"me": me, "key": key, **_bound_needs_agent_binds()},
    )).fetchone()
    if by_key is None:
        return None
    if str(by_key.task_id) != task_id:
        raise HTTPException(status_code=409, detail="This idempotency_key started another run.")
    return {"run": (await _runs_out(db, [by_key]))[0], "created": False}


#: FORGE-9c. The 409 of a stated start that finds the caller's own open run.
STATED_START_JOINS = (
    "You already have an agent session on this task. Nothing was sent. "
    "Answer it or stop it on the task."
)


def _refuse_stated_join(via: str | None, payload: StartIn) -> None:
    """FORGE-9c (``metorite_forge.md`` §4.5). A person's start that states
    ``new_run`` and finds the caller's own open run is 409. So the body never
    becomes a prompt that answers the run's open question.

    The caller calls it at the head of the join, after the replay read of
    ``idempotency_key``. A retry after a lost 201 replays its first answer
    and is never refused. A start that does not state it joins as before."""
    if via is None and payload.new_run:
        raise HTTPException(status_code=409, detail=STATED_START_JOINS)


async def member_connection_stamp(db: Any, connection_id: str, me: str) -> tuple[Any, str]:
    """``(row, client_via)`` of the live connection *connection_id* of the
    member *me*, or ``(None, "")`` for a connection of another member, or
    one that is revoked or expired. The ONE read of the stamp of a member's
    connection: the member start, and the new run of an answer (FORGE-6b,
    ``agent_run_starts.start_answer_run``). The caller tests the stamp with
    ``ACTOR_VIA_PATTERN``.

    EA-13a: the stamp of the connection's own client id, the one branch 0
    gives the agent's calls on this connection."""
    conn = (await db.execute(
        text(
            "SELECT id, client_origin, client_id, credential, client_name"
            "  FROM agent_connection "
            " WHERE id = CAST(:cid AS uuid) AND lower(member_email) = :me "
            "   AND revoked_at IS NULL AND expires_at > now()"
        ),
        {"cid": connection_id, "me": str(me).strip().lower()},
    )).fetchone()
    if conn is None:
        return None, ""
    return conn, actor_via_for(
        conn.client_origin, client_id=conn.client_id,
        # EA-19b: the stamp of a box connection.
        credential=conn.credential, connection_id=str(conn.id),
        client_name=conn.client_name,
    )


#: The 422 of a start that names no live connection of its member.
NOT_OWN_CONNECTION = "Name one of your own live agent connections."


async def _own_connection(db: Any, payload: StartIn, me: str) -> tuple[str, str]:
    """``(connection id, client_via)`` of the live connection of *me* that a
    member start names. One and the same 422 for each other id."""
    cid = _parse_uuid(str(payload.connection_id), "Connection")
    conn, client_via = await member_connection_stamp(db, cid, me)
    if conn is None or not ACTOR_VIA_PATTERN.fullmatch(client_via):
        raise HTTPException(status_code=422, detail=NOT_OWN_CONNECTION)
    return cid, client_via


@router.post("/tasks/{task_id}/agent-runs", status_code=201, dependencies=_ENABLED)
async def start_agent_run(
    task_id: str, payload: StartIn, response: Response,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Start a run. An agent gets ``in_progress``. A member gets ``created``
    and sends the first ``prompt`` in ``body`` (EA-12d).

    201 with ``created: true``, or 200 with ``created: false`` and the run
    that the key or the open-run rule found (EA12-6).

    SW-45 (review P1). An agent's start on a task that does not hold the
    session member gets the scope check of ``claim_task``
    (``claim_scope.check_claim_scope``).
    Outside the member's own apps, mode ``warn`` starts the run, writes one
    timeline line for a new run, and the answer has ``warning`` and
    ``outside_apps``. Mode ``refuse`` answers 403 ``outside_apps`` and
    writes nothing. A replay of the same key is not checked again. The MCP
    ``ask_on_task`` starts its run here, so it gets the same answer. A run
    that the member queued here (``via is None``) lets the member's agent
    in, and a run that an agent started does not.
    """
    task_id = _parse_uuid(task_id, "Task")
    _require_write_scope(user)
    via = _agent_via(user)
    me = _member(user)
    link = _check_link(payload.external_link)
    body = _clean_body(payload.body)
    # SW-7b: an agent's own label, display data only. A person's is 422.
    label = agent_label_of(user, payload.agent_label)
    # SW-104: and its machine, its kind and its model. SW-59a: and its role.
    # A person's is 422.
    place = agent_place_of(user, payload.host, payload.model, payload.host_kind,
                           payload.role)
    # SW-107: the run that dispatched it. A person's is 422.
    dispatched_by = dispatched_by_of(user, payload.dispatched_by)
    dropped: str | None = None
    if via is not None and (payload.connection_id is not None or payload.body is not None
                            or payload.new_run is not None):
        raise HTTPException(
            status_code=422,
            detail="An agent sends no connection_id, no body and no new_run to start a run.",
        )
    if via is None and (not payload.connection_id or not body):
        raise HTTPException(
            status_code=422, detail="A member names one of their connections and an instruction.",
        )
    # FORGE-3b: a member start at a seat writes its start order (one door).
    from gateway.routes.projects import agent_run_starts as forge

    forge_on, order = forge.forge_start(user, payload), None
    # FORGE-READY (§21.7): the press tests the rule of a ready place again.
    ready_on = forge_on and forge.forge_ready_allowed(getattr(user, "organization_id", None))

    written: _Written | None = None
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        task = await load_visible_task(db, vis, task_id)
        # FORGE-READY: the own connection first, so each other id gets one answer.
        own = await _own_connection(db, payload, me) if ready_on else None
        forge_on = await forge.check_start(db, user, task, payload, on=forge_on, ready=ready_on)
        if via is not None:
            client_via, connection_id = via, str(user.agent.connection_id)  # type: ignore[union-attr]
            # SW-104 (SW-50): a box token's connection name wins over `host`.
            place = await _box_place(db, user, place)
        else:
            connection_id, client_via = own or await _own_connection(db, payload, me)

        replay = await _replay_start(db, me, payload.idempotency_key, task_id)
        if replay is not None:
            response.status_code = 200
            return replay
        # FORGE-3b: after the replay read, so a replay commits no takeover.
        await forge.free_stale_own_run(db, user, task, on=forge_on)

        # SW-45 (review P1): an agent's start on a task that does not hold
        # the member holds it as a claim does. So the claim's ONE check runs here, before
        # any write, and `refuse` has no second door.
        # LBB-2: the claim gate runs in it too, right after the scope check.
        scope_note = await _start_scope(db, user, via, task, vis, label)

        # EA-14a: ONE AI for each task. The gate returns this caller's own
        # open run, or None for a free task, or it raises 409 `task_held`.
        # SW-13c: an agent's own run is of its own connection. A member's
        # start keeps the old rule (member and stamp), so it binds no
        # connection here, though its insert stores the one it names.
        own_connection = _agent_connection(user)
        own_session = _agent_session(user)
        existing = await _gate_task(db, task_id, me, via=client_via,
                                    connection=own_connection, session=own_session)
        asked = place
        if existing is None:
            # FORGE-READY: only a NEW run needs a ready place. A refusal raises,
            # so each write before it rolls back.
            await forge.check_ready(db, task, me=me, seat=connection_id, wanted=payload.agent,
                                    on=ready_on)
            # Task 4594: a new run of an agent session takes the place.
            place = await _session_place(db, user, place, via=client_via)
            ts = await _clock(db)
            made = (await db.execute(text(_INSERT_RUN_SQL), {
                "tid": task_id, "me": me, "cid": connection_id, "via": client_via,
                "status": "in_progress" if via is not None else "created",
                "by": via if via is not None else me,
                "started": ts if via is not None else None,
                "link": link, "ts": ts, "agent_ts": ts if via is not None else None,
                "key": payload.idempotency_key, "sk": own_session, "label": label,
                "own": own_connection, **_place_binds(place),
            })).fetchone()
            # A concurrent start won the open-run or the key index, or (task
            # 4996) the agent's own connection died after the gate.
            if made is None:
                # A retry with the same key that lost the race replays the
                # winner, as the key read above would have, and writes nothing.
                replay = await _replay_start(db, me, payload.idempotency_key, task_id)
                if replay is not None:
                    response.status_code = 200
                    return replay
                existing = await _gate_task(db, task_id, me, via=client_via,
                                            connection=own_connection,
                                            session=own_session)
                if existing is None:
                    raise HTTPException(status_code=409, detail="Start the run again.")
        if existing is not None and via is not None:
            # CIV-14a: an agent's start on its open run sets the link.
            await _set_run_link(db, str(existing.id), link)
            # SW-7b: and the label of its session.
            await _set_run_label(db, str(existing.id), label)
            # SW-104: and its machine, its kind and its model. Task 4594: only
            # what the caller sent, never a value that the inherit added.
            await _set_run_place(db, str(existing.id), asked)
            # SW-107: and its dispatcher, checked in this tenant session.
            # SW-108b-2: a dispatch record of the task may give it.
            dropped = await resolve_run_dispatcher(db, user, vis, task_id, str(existing.id),
                                                   dispatched_by)
            existing = await _load_run(db, str(existing.id))
        if existing is not None:
            # FORGE-9c: a person who states a new run never joins one. First,
            # so it writes no prompt and no order read.
            _refuse_stated_join(via, payload)
            # The open run is the answer (EA12-6). A member's instruction is
            # not dropped: it is a prompt on that run, and the status machine
            # decides. A refusal is a 409 that names the run's status.
            # FORGE-3b: a double click joins with no second order. Only a run
            # still `created`, or a start of `/starts`, takes no prompt.
            order = await forge.order_of_run(db, str(existing.id), on=forge_on)
            if via is None and not await forge.skips_prompt(db, existing, payload, on=forge_on):
                locked = await _lock_run(db, str(existing.id))
                written = await _write_activity(
                    db, locked, user, kind="prompt", key=payload.idempotency_key, body=body,
                )
                existing = await _load_run(db, str(existing.id))
            response.status_code = 200
            out = (await _runs_out(db, [existing]))[0]
            created = False
        else:
            # SW-107: the new run's dispatcher. Only an agent sends one.
            # SW-108b-2: a dispatch record of the task may give it.
            dropped = await resolve_run_dispatcher(db, user, vis, task_id, str(made.id),
                                                   dispatched_by)
            run = await _load_run(db, str(made.id))
            if via is None:
                # The member's instruction is the first prompt. It is the act
                # of creation, so it moves no status: the run stays `created`.
                written = await _write_activity(
                    db, run, user, kind="prompt", key=None, body=body, event="member_start",
                )
            # FORGE-3b: the order commits with the run, or neither does.
            order = await forge.write_order(db, on=forge_on, run_id=str(made.id),
                                            task_id=task_id, me=me, seat=connection_id,
                                            agent=payload.agent)
            run = await _load_run(db, str(made.id))
            out = (await _runs_out(db, [run]))[0]
            created = True
            # SW-45: the ONE timeline line, only for the start that made the run.
            await _record_start_scope(db, user, task_id, scope_note)
    if written is not None and written.commented:
        await emit("pm.task.comment_added", {"task_id": task_id})
    # SW-45: the warning of a start outside the own apps first. SW-107: then
    # the fixed text of a dropped dispatcher.
    result = _with_scope_warning({"run": out, "created": created}, scope_note)
    warn_dispatch(result, dropped)
    return forge.with_start(result, order, on=forge_on)


async def _start_scope(db: Any, user: UserContext, via: str | None, task: Any,
                       vis: Any, label: str | None = None) -> dict[str, Any] | None:
    """SW-45: the scope check of an agent's start, or ``None`` for a member.
    It reads the assignees of the task. Only the session member among them
    is a pass (review P1 of 2026-11-17). The other passes are in
    ``check_claim_scope``.

    LBB-2 (``engineering_practice.md`` §7b.2): then the claim gate of the
    start, with the start's *label*, before any write. A member's start is
    never checked, and a start on the agent's own open run passes (trap 2)."""
    if via is None:
        return None
    current = {
        str(r.assignee) for r in (await db.execute(
            text("SELECT assignee FROM pm_task_assignees WHERE task_id = CAST(:tid AS uuid)"),
            {"tid": str(task.id)},
        )).fetchall()
    }
    note = await check_claim_scope(db, user, task, current, vis)
    await check_claim_gate(db, user, str(task.id), vis, label)
    return note


def _with_scope_warning(result: dict[str, Any],
                        note: dict[str, Any] | None) -> dict[str, Any]:
    """SW-45: *result* with the warning of *note*, in mode ``warn``."""
    if note is not None:
        apply_warning(result, note)
    return result


async def _record_start_scope(db: Any, user: UserContext, task_id: str,
                              note: dict[str, Any] | None) -> None:
    """SW-45: the ONE timeline line of a new run outside the own apps."""
    if note is not None:
        await record_outside_claim(db, user, task_id, note)


# ── Child runs (WS-MCP SW-39, SW-114) ───────────────────────────────────────

#: SW-39. The ONE refusal of a child start. An unknown run, a run of another
#: organization (RLS hides it), a closed run, a child, a run of another
#: member, and a run that no longer holds its task all read the same, so the
#: answer tells nothing about another organization or another member.
CHILD_PARENT_REFUSED = "No open run of yours holds a task with that id."
#: SW-39. A person never starts a child run: a hook of the agent reports it.
CHILD_PERSON_REFUSED = "Only an agent starts a child run, for one of its sub-agents."
#: SW-114. The 403 of a child write under an agent run of the caller's OWN
#: member that another connection holds. The caller's member owns both
#: connections, so the answer tells the member only about the member's own
#: run. A run of another member stays the 404 of :data:`CHILD_PARENT_REFUSED`.
CHILD_OTHER_CONNECTION = "That run belongs to another connection of yours."
#: SW-114. The most OPEN children of one run. The start of one more is 429.
MAX_OPEN_CHILDREN = 20
CHILD_CAP_REFUSED = (
    "This run already has 20 open sub-agents. Stop one before you start another.")
#: SW-114. The 409 of a start whose key another run of the member holds. Only
#: the member's own runs can hold it, because the unique index of migration
#: 267 is on (organization, member, key).
CHILD_KEY_USED = "That agent_id is the key of another run of yours."
#: SW-114. The shape of ``agent_id``, the id that Claude Code gives a
#: sub-agent. The edge has the same pattern and cap, and a pin test holds them.
CHILD_AGENT_ID_MAX = 64
CHILD_AGENT_ID_PATTERN = r"^[A-Za-z0-9._:-]+$"
#: SW-114. The status that a stop gives an open child.
CHILD_STOPPED_STATUS = "completed"
#: SW-114c. The path word that stands for "the run of my MCP session" in
#: place of a run id. ``agent_oauth.MCP_PATH_SHAPES`` lets the edge send it
#: on this one pair. The route then takes the newest open task run of the
#: caller's member, connection AND session key (:data:`_SESSION_RUN_SQL`).
CHILD_SESSION_RUN = "session"

#: SW-114c. The newest open task run of one MCP session: the caller's member,
#: the caller's connection and the SW-7 key of the signed ``X-Agent-Session``,
#: all three. A run with no key is of no session, so it never matches. The
#: org of the bound session holds beside FORCE RLS. The route then locks and
#: checks the run through :func:`_parent_for_child`, as for a run id.
_SESSION_RUN_SQL = (
    "SELECT r.id FROM pm_agent_runs r"
    f" JOIN (SELECT {BOUND_ORG_SQL} AS id) bound_org ON r.organization_id = bound_org.id"
    " WHERE r.task_id IS NOT NULL AND r.kind = 'run'"
    "   AND r.member_email = :me AND r.connection_id = CAST(:cid AS uuid)"
    "   AND r.session_key IS NOT NULL AND r.session_key = CAST(:sk AS text)"
    "   AND r.status = ANY(:open)"
    " ORDER BY r.created_at DESC, r.id DESC LIMIT 1"
)

#: SW-114c (review P2-2). The lock of one MCP session for its child writes.
#: The box hook and the ``mcp_tool`` hook report one sub-agent at the same
#: moment, and they can name two parents. Each child write of a session takes
#: this lock first, before the lock of a parent row, so the second write reads
#: the child that the first one wrote. The key is the caller's connection and
#: the session key. A connection is of one member and one org.
_SESSION_LOCK_SQL = (
    "SELECT pg_advisory_xact_lock(hashtextextended("
    "'child_session:' || CAST(:cid AS text) || ':' || CAST(:sk AS text), 0))"
)

#: SW-114c (review P1-1). The session key of a run that a child write names,
#: read with no lock. The box hook sends no MCP session, so the session of a
#: write by run id is the one of the named run, never of the caller. The
#: write takes the lock of that session, then the lock of the run, and then
#: checks that the key did not change.
_RUN_SESSION_KEY_SQL = (
    "SELECT session_key FROM pm_agent_runs WHERE id = CAST(:rid AS uuid)"
    " AND task_id IS NOT NULL AND kind = 'run'"
)


async def _child_session(db: Any, user: UserContext,
                         target: _ChildTarget) -> str | None:
    """SW-114c. The session of a child write, with its lock taken. For the
    word :data:`CHILD_SESSION_RUN` it is the caller's key. For a run id it is
    the key of the named run (:data:`_RUN_SESSION_KEY_SQL`), so the box hook,
    which has no key, still meets the child of the ``mcp_tool`` hook. A run
    with no key takes no lock and gives ``None``, so its child writes stay as
    they were. The caller compares the key with the locked parent
    (:func:`_parent_session`)."""
    if target.run_id is None:
        session = target.session
    else:
        session = (await db.execute(text(_RUN_SESSION_KEY_SQL), {
            "rid": target.run_id})).scalar()
    if session:
        await db.execute(text(_SESSION_LOCK_SQL), {
            "cid": _agent_connection(user), "sk": session})
    return session or None


def _parent_session(parent: Any, session: str | None) -> str | None:
    """SW-114c. *session* when the locked *parent* still carries it, else
    ``None``. An end clears the key, so a run that ended after the read
    without a lock takes no twin. :func:`_parent_for_child` already holds
    the parent to the caller's member and connection."""
    if session and getattr(parent, "session_key", None) == session:
        return session
    return None


async def _open_session_child(db: Any, user: UserContext, session: str,
                              agent_id: str) -> Any | None:
    """SW-114c. The open sub-agent *agent_id* under any open task run of the
    caller's session (:data:`_SESSION_CHILD_SQL`), or ``None``."""
    return (await db.execute(text(_SESSION_CHILD_SQL), {
        "me": _member(user), "cid": _agent_connection(user), "sk": session,
        "aid": agent_id, "open": list(AGENT_RUN_OPEN_STATUSES)})).fetchone()


@dataclass(frozen=True)
class _ChildTarget:
    """SW-114c. The parent that a child write names. *run_id* is a parsed
    run id, or ``None`` for the path word :data:`CHILD_SESSION_RUN`. Then
    *session* is the caller's SW-7 key, which the parent must carry."""

    run_id: str | None
    session: str | None


def _child_target(user: UserContext, run_id: str) -> _ChildTarget:
    """SW-114c. Parse the path of a child write before any read. A run id
    names its run. The word :data:`CHILD_SESSION_RUN` names the run of the
    caller's MCP session, and a caller with no session key gets the one 404
    of :data:`CHILD_PARENT_REFUSED`. The key comes from the signed
    ``X-Agent-Session`` only (:func:`_agent_session`), never from a body."""
    if run_id == CHILD_SESSION_RUN:
        session = _agent_session(user)
        if not session:
            raise HTTPException(status_code=404, detail=CHILD_PARENT_REFUSED)
        return _ChildTarget(None, session)
    try:
        return _ChildTarget(str(uuid.UUID(str(run_id))), None)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=CHILD_PARENT_REFUSED) from exc


async def _child_parent(db: Any, user: UserContext, target: _ChildTarget, *,
                        start: bool = True) -> Any:
    """SW-114c. The locked parent of a child write. A run id goes straight to
    :func:`_parent_for_child`. With no run id, :data:`_SESSION_RUN_SQL` picks
    the newest open run of the caller's session first. No such run is the one
    404. The pick then takes the same lock and the same checks as a run id,
    and the locked row must still carry the session key and the connection."""
    parent_id = target.run_id
    if parent_id is None:
        picked = (await db.execute(text(_SESSION_RUN_SQL), {
            "me": _member(user), "cid": _agent_connection(user), "sk": target.session,
            "open": list(AGENT_RUN_OPEN_STATUSES)})).fetchone()
        if picked is None:
            raise HTTPException(status_code=404, detail=CHILD_PARENT_REFUSED)
        parent_id = str(picked.id)
    return await _parent_for_child(db, user, parent_id, start=start,
                                   session=target.session)


class ChildIn(BaseModel):
    """``POST /projects/agent-runs/{run_id}/children`` (SW-39, SW-114,
    §3.12.7 rule 11). One event of a sub-agent under an open run of the
    caller. ``agent_id`` is the id of the sub-agent, and the key of its
    child: a replayed start writes nothing. ``event`` is ``start`` or
    ``stop``. ``agent_label`` is the name of its agent type, needed for a
    start. ``host``, ``model`` and ``host_kind`` are its place (SW-104). The
    parent, the member, the connection and the tenant come from the path and
    the signed context, never from this body (R5)."""

    model_config = ConfigDict(extra="forbid")

    agent_id: str = Field(min_length=1, max_length=CHILD_AGENT_ID_MAX,
                          pattern=CHILD_AGENT_ID_PATTERN)
    event: Literal["start", "stop"] = "start"
    agent_label: str | None = Field(default=None, min_length=1,
                                    max_length=AGENT_LABEL_INPUT_MAX)
    host: str | None = Field(default=None, max_length=AGENT_LABEL_INPUT_MAX,
                             pattern=AGENT_PLACE_PATTERN)
    model: str | None = Field(default=None, max_length=AGENT_LABEL_INPUT_MAX,
                              pattern=AGENT_PLACE_PATTERN)
    host_kind: HostKind | None = None


def child_key(parent_id: str, agent_id: str) -> str:
    """SW-114. The ``idempotency_key`` of a child: the parent and the
    ``agent_id`` of the sub-agent. The unique index
    ``pm_agent_runs_idempotency_key`` (migration 267) is on organization,
    member and key, and it takes a row with no task. So one sub-agent has at
    most one child under one parent, and a replay finds it. A parent id of
    36 characters and an id of at most 64 give at most 107 characters, under
    the CHECK of 128."""
    return f"child:{parent_id}:{agent_id}"


#: SF-10. The binds of a child with no review record: a sub-agent, a job of
#: another kind, and a review job that reports no verdict.
NO_REVIEW: dict[str, Any] = {
    "review_verdict": None, "review_round": None, "review_pr": None,
}

#: FLEET-9. The binds of a child with no switch record: a sub-agent, a job of
#: another kind, and a switch job that reports no record.
NO_SWITCH: dict[str, Any] = {
    "switch_box": None, "switch_from": None, "switch_to": None, "switch_test": None,
}

#: SW-39. The one writer of a child run. No task, no app, no lease and no
#: session key: a child shows only under its parent. SW-114: the key of
#: :func:`child_key`. A conflict on the key writes nothing and returns no id.
#: ``organization_id`` takes the default of the bound tenant. SW-116: a job
#: is a child too, so this statement writes it, with its status, its
#: ``job_kind`` and its link (:func:`_child_binds`). A sub-agent binds the
#: status ``in_progress`` and NULL for the two job columns.
#:
#: Task 5005: the live arm of :data:`OWN_CONNECTION_LIVE_SQL`. ``:own`` is the
#: caller's own connection, so a revoke that commits after
#: :func:`_check_open_parent` still writes no child. The caller then reads
#: the connection again and answers the 401. A SELECT gives no column type
#: to its binds, so each value has its own CAST.
#:
#: SF-10c (task 4387): ``started_by`` is ``:by``. An agent binds the stamp of
#: the parent, as before. A person's review record binds the member, as a
#: run that a member starts does, so the row tells a person record from an
#: agent's. ``:cid`` and ``:via`` are those of the parent for both.
_INSERT_CHILD_SQL = (
    "INSERT INTO pm_agent_runs "
    "(task_id, app, kind, parent_run_id, member_email, connection_id, client_via,"
    " status, started_by, started_at, ended_at, last_activity_at, last_agent_activity_at,"
    " idempotency_key, session_key, agent_label, agent_host, agent_model,"
    " agent_host_kind, job_kind, external_link,"
    " review_verdict, review_round, review_pr,"
    " switch_box, switch_from, switch_to, switch_test) "
    "SELECT CAST(NULL AS uuid), CAST(NULL AS text), 'child', CAST(:parent AS uuid),"
    "       CAST(:me AS text), CAST(:cid AS uuid), CAST(:via AS text),"
    "       CAST(:status AS text), CAST(:by AS text), CAST(:started AS timestamptz),"
    "       CAST(:ended AS timestamptz), CAST(:ts AS timestamptz),"
    "       CAST(:ts AS timestamptz), CAST(:key AS text), CAST(NULL AS text),"
    "       CAST(:label AS text),"
    "       CAST(:host AS text), CAST(:model AS text), CAST(:kind AS text),"
    "       CAST(:job_kind AS text), CAST(:link AS text),"
    "       CAST(:review_verdict AS text), CAST(:review_round AS integer),"
    "       CAST(:review_pr AS text),"
    "       CAST(:switch_box AS text), CAST(:switch_from AS text),"
    "       CAST(:switch_to AS text), CAST(:switch_test AS text) "
    f"{OWN_CONNECTION_LIVE_SQL}"
    "ON CONFLICT DO NOTHING RETURNING id"
)


def _child_binds(*, status: str, ts: Any, job_kind: str | None = None,
                 link: str | None = None,
                 review: dict[str, Any] | None = None,
                 switch: dict[str, Any] | None = None) -> dict[str, Any]:
    """SW-116. The binds of :data:`_INSERT_CHILD_SQL` that tell a sub-agent
    from a job. A sub-agent starts ``in_progress``, with no job kind and no
    link. A job starts in the status of its first report: a queued job has
    no start time yet, and a final one has its end time. SF-10: *review* is
    the record of :func:`review_record`, or ``None``. FLEET-9: *switch* is
    the record of :func:`switch_record`, or ``None``."""
    return {
        "status": status,
        "started": None if status == "created" else ts,
        "ended": ts if status in TERMINAL_STATUSES else None,
        "job_kind": job_kind, "link": link,
        **(review or NO_REVIEW),
        **(switch or NO_SWITCH),
    }


#: SW-39. The one column list of a child run, over the alias ``c``. The map
#: read of SW-110 (``agent_summary._MAP_CHILDREN_SQL``) reads the same list.
#: SW-116 adds the kind and the link of a job: display data only.
CHILD_COLUMNS = (
    "c.id, c.parent_run_id, c.kind, c.status, c.agent_label, c.agent_host,"
    " c.agent_model, c.agent_host_kind, c.created_at, c.started_at, c.ended_at,"
    " c.last_activity_at, c.job_kind, c.external_link,"
    " c.review_verdict, c.review_round, c.review_pr"
)

#: SW-39. The columns of the children of one run, in the org of the bound
#: session (``filters.BOUND_ORG_SQL``) beside FORCE RLS. A child names its
#: own subject, ``kind = 'child'``.
_CHILD_SELECT = (
    f"SELECT {CHILD_COLUMNS}"
    " FROM pm_agent_runs c"
    f" JOIN (SELECT {BOUND_ORG_SQL} AS id) bound_org ON c.organization_id = bound_org.id"
    " WHERE c.kind = 'child' AND c.parent_run_id = CAST(:rid AS uuid)"
)

#: SW-39. The children of one run, newest first. The caller reads the parent
#: first, with the visibility of its task.
_CHILDREN_SQL = (
    f"{_CHILD_SELECT}"
    "   AND (CAST(:child AS uuid) IS NULL OR c.id = CAST(:child AS uuid))"
    " ORDER BY c.created_at DESC, c.id DESC LIMIT :limit"
)
#: SW-39. The most children that one read returns.
MAX_CHILDREN = 100

#: SW-114. The one child of a parent with this key (:func:`child_key`). The
#: key names the parent too, and the read names both.
_CHILD_BY_KEY_SQL = f"{_CHILD_SELECT} AND c.idempotency_key = :key"

#: SW-114. The count of the open sub-agents of one run, for the cap. The
#: parent row is locked first, so two starts under one parent count in turn.
#: SW-116: a job has its own cap (:data:`_OPEN_JOBS_SQL`), so this count
#: reads only ``job_kind IS NULL``.
_OPEN_CHILDREN_SQL = (
    "SELECT count(*) FROM pm_agent_runs"
    " WHERE kind = 'child' AND parent_run_id = CAST(:rid AS uuid)"
    "   AND job_kind IS NULL AND status = ANY(:open)"
)

#: SW-114. The stop of one open child: the child of this parent with this
#: key, of this member. It never ends a run that is not a child of the
#: parent, and an ended child stays as it is.
#:
#: Task 5008: the live arm of :data:`OWN_CONNECTION_LIVE_SQL`. ``:own`` is
#: the caller's own connection, so a revoke that commits after the check of
#: :func:`_stop_child` ends no child. :func:`_stop_under` then reads the
#: connection again and answers the 401.
_STOP_CHILD_SQL = (
    "UPDATE pm_agent_runs SET status = :status, ended_at = :ts, last_activity_at = :ts,"
    " waiting_on = NULL, waiting_until = NULL,"
    " waiting_ref_kind = NULL, waiting_ref_target = NULL"
    f"{OWN_CONNECTION_LIVE_SQL}"
    "  AND kind = 'child' AND parent_run_id = CAST(:rid AS uuid)"
    "   AND idempotency_key = :key AND member_email = :me"
    "   AND status = ANY(:open)"
    " RETURNING id"
)

#: SW-114c (review P2-1, P2-2). The OPEN sub-agent with this ``agent_id``
#: under ANY open task run of one MCP session: the caller's member, the
#: caller's connection and the SW-7 key, all three, as in
#: :data:`_SESSION_RUN_SQL`. The key of the child names its parent
#: (:func:`child_key`), so the child is the one of that parent. A stop through
#: the word ``session`` ends it where it is, and a start of either path
#: answers it in place of a second child. It never matches across two
#: sessions or two connections.
_SESSION_CHILD_SQL = (
    f"SELECT {CHILD_COLUMNS} FROM pm_agent_runs c"
    " JOIN pm_agent_runs r ON r.id = c.parent_run_id"
    f" JOIN (SELECT {BOUND_ORG_SQL} AS id) bound_org"
    "   ON c.organization_id = bound_org.id AND r.organization_id = bound_org.id"
    " WHERE c.kind = 'child' AND c.job_kind IS NULL AND c.status = ANY(:open)"
    "   AND c.member_email = :me"
    "   AND c.idempotency_key = 'child:' || r.id::text || ':' || CAST(:aid AS text)"
    "   AND r.task_id IS NOT NULL AND r.kind = 'run'"
    "   AND r.member_email = :me AND r.connection_id = CAST(:cid AS uuid)"
    "   AND r.session_key IS NOT NULL AND r.session_key = CAST(:sk AS text)"
    "   AND r.status = ANY(:open)"
    " ORDER BY c.created_at DESC, c.id DESC LIMIT 1"
)


def child_run_out(row: Any) -> dict[str, Any]:
    """The wire shape of one child run (SW-39). The name, the place and the
    model are the agent's own text: display data only."""
    return {
        "id": str(row.id),
        "parent_run_id": wire(row.parent_run_id),
        "kind": row.kind,
        "status": row.status,
        "agent_label": row.agent_label,
        "agent_host": agent_oauth.host_shown(row.agent_host),
        "agent_model": row.agent_model,
        "agent_host_kind": row.agent_host_kind,
        "created_at": wire(row.created_at),
        "started_at": wire(row.started_at),
        "ended_at": wire(row.ended_at),
        "last_activity_at": wire(row.last_activity_at),
        # SW-116: the kind and the link of a job. NULL for a sub-agent.
        "job_kind": getattr(row, "job_kind", None),
        "external_link": getattr(row, "external_link", None),
        # SF-10: the review record of a review job. NULL for every other child.
        "review_verdict": getattr(row, "review_verdict", None),
        "review_round": getattr(row, "review_round", None),
        "review_pr": getattr(row, "review_pr", None),
    }


async def _parent_for_child(db: Any, user: UserContext, parent_id: str, *,
                            start: bool = True, session: str | None = None) -> Any:
    """SW-39. The parent of a child: a task run of the caller's member and
    connection. For a start it must be open and hold its task, on a task that
    the caller still sees. It locks the parent row first, so a parent that
    ends at the same time either ends before this read or sees the new child
    (:func:`_end_children`). Any miss is 404 :data:`CHILD_PARENT_REFUSED`.

    SW-114: a run of the caller's own member that another connection holds is
    403 :data:`CHILD_OTHER_CONNECTION`. The member test comes first, so a run
    of another member is still the one 404. A run that a person started has
    no connection, so it is the 404 too. A stop (*start* false) needs only
    the member and the connection: an ended parent has no open child, so the
    stop that follows changes nothing.

    The read runs in the caller's tenant session, so RLS hides a run of
    another organization. A child has no task, so the task-run lock and load
    never find one, and a child is never a parent (no grandchildren).

    SW-114c: *session* is set when the caller named no run id
    (:func:`_child_parent`). Then the locked run must carry that session key
    and be of the caller's connection, else the one 404. So a pick that a
    concurrent write made stale writes nothing, and never answers the 403.

    SF-10c (task 4387): a PERSON caller reaches this only from
    :func:`report_job`, for a review record, after its own flag. The member
    test is the same, so a run of another member is the one 404. A person
    has no connection and no session key, so the connection tests do not
    apply, and a *session* is the one 404. A first report needs an open run
    that holds its task, on a task that the person still sees."""
    refused = HTTPException(status_code=404, detail=CHILD_PARENT_REFUSED)
    await db.execute(text(_LOCK_TASK_RUN_SQL), {"rid": parent_id})
    parent = (await db.execute(text(_LOAD_TASK_RUN_SQL), {
        "rid": parent_id, **needs_agent_binds(getattr(user, "organization_id", None))})).fetchone()
    if (parent is None or getattr(parent, "kind", "run") != "run"
            or parent.member_email != _member(user) or parent.connection_id is None):
        raise refused
    if getattr(user, "agent", None) is None:
        if session is not None:
            raise refused
        if start:
            await _check_open_parent(db, user, parent)
        else:
            await _person_sees_task(db, user, parent)
        return parent
    if session is not None and (
            getattr(parent, "session_key", None) != session
            or str(parent.connection_id) != (_agent_connection(user) or "")):
        raise refused
    if str(parent.connection_id) != (_agent_connection(user) or ""):
        raise HTTPException(status_code=403, detail=CHILD_OTHER_CONNECTION)
    # FORGE-12 (§9 rule B4): a sub-agent or a job of a fix run needs the
    # pinned box connection too.
    await check_fix_run(db, parent, user)
    if start:
        await _check_open_parent(db, user, parent)
    return parent


async def _person_sees_task(db: Any, user: UserContext, parent: Any) -> None:
    """SF-10c (verifier P2-1). A person report on a key that holds a job
    needs the person to still see the task of *parent*, as
    :func:`_check_open_parent` asks of a first report. Else the one 404
    :data:`CHILD_PARENT_REFUSED`, before any read of a job row. So a hidden
    task shows no row, no stored kind and no 409, whatever the key."""
    try:
        await load_visible_task(db, await resolve_visibility(db, user), str(parent.task_id))
    except HTTPException as exc:
        raise HTTPException(status_code=404, detail=CHILD_PARENT_REFUSED) from exc


async def _check_open_parent(db: Any, user: UserContext, parent: Any) -> None:
    """SW-39. The rest of the parent check of a start: the parent is open, it
    holds its task, and the caller still sees that task. Any miss is 404
    :data:`CHILD_PARENT_REFUSED`. :func:`_parent_for_child` locked the
    parent row first. SW-116 calls it apart, for the first report of a job.

    Task 5005: a caller whose own connection is revoked or expired gets the
    401 of branch 0 (:func:`_refuse_dead_connection`). The check comes
    first in this function, so the dead connection gets the 401 and not a
    start replay, the 404 of a closed parent or the 429 of a cap. A 404 or
    403 of :func:`_parent_for_child` about the parent's owner comes before
    this check, and it writes nothing. :data:`_INSERT_CHILD_SQL` reads the
    connection too, for a revoke that commits after this check."""
    await _refuse_dead_connection(db, _agent_connection(user))
    refused = HTTPException(status_code=404, detail=CHILD_PARENT_REFUSED)
    if parent.status not in OPEN_STATUSES:
        raise refused
    holder = (await db.execute(
        text(_HOLDER_SQL), {"tid": str(parent.task_id), "open": list(AGENT_RUN_OPEN_STATUSES)},
    )).fetchone()
    if holder is None or str(holder.id) != str(parent.id):
        raise refused
    try:
        await load_visible_task(db, await resolve_visibility(db, user), str(parent.task_id))
    except HTTPException as exc:
        raise refused from exc


def _child_writes_on(user: UserContext) -> bool:
    """SW-114. The child writes are dark behind ``AGENT_MAP_ORGS``, the flag
    of the map that draws them. ``agent_summary.agent_map_allowed`` is the one
    reader of that flag. The organization is the one of the signed context,
    which also binds the tenant session, never a value of the request (R5).
    The import is local because ``agent_summary`` imports this module."""
    from gateway.routes.projects.agent_summary import agent_map_allowed

    return agent_map_allowed(getattr(user, "organization_id", None))


def _person_review_on(user: UserContext) -> bool:
    """SF-10c (task 4387). The review record of a person is dark behind
    ``AGENT_PERSON_REVIEW_ORGS``, a flag of its own, because
    ``AGENT_MAP_ORGS`` is ``*`` on production.
    ``agent_summary.agent_person_review_allowed`` is the one reader. The
    organization is the one of the signed context, never a value of the
    request (R5). The import is local, as in :func:`_child_writes_on`."""
    from gateway.routes.projects.agent_summary import agent_person_review_allowed

    return agent_person_review_allowed(getattr(user, "organization_id", None))


@router.post("/agent-runs/{run_id}/children", status_code=201, dependencies=_ENABLED)
async def start_child_run(
    run_id: str, payload: ChildIn, response: Response,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """SW-39 and SW-114 (``agent_coordination.md`` §3.11.9, §3.12.7 rule 11).
    One event of a sub-agent under the caller's open run *run_id*. Answers
    ``{run, created, ended}``, where ``run`` is the child or null.

    A ``start`` writes one child, 201. The child holds no lease and no claim,
    so a second normal run on the task still meets ``task_held``. It has no
    session key of its own. It ends when its parent ends
    (:func:`_end_children`), and a delete of the parent deletes it (ON
    DELETE CASCADE). A replayed start with the same ``agent_id`` writes
    nothing and answers the first child, 200. The 21st open child is 429.

    A ``stop`` ends the open child of that ``agent_id``, 200. A stop of an
    unknown or ended child changes nothing, and answers 200 too. Task 5008:
    a stop of a revoked or expired connection is the 401, and ends nothing.

    Only a signed agent sends one: a person's call is 422.

    SW-114c: *run_id* may be the word :data:`CHILD_SESSION_RUN`. The parent
    is then the newest open task run of the caller's member, connection and
    MCP session key (:func:`_child_parent`). No key, or no such run, is the
    one 404, and nothing is written. The pick never crosses two sessions of
    one connection, and it never matches on the member and connection alone.

    SW-114c (review P2-2, P1-1): a box runs two hooks, and they can name two
    runs of one session. The box hook has no session key, so the session of
    a run id is the key of the named run. A start first takes the lock of
    that session (:func:`_child_session`). With the word, an open child of
    this ``agent_id`` under any open run of the session is the answer, 200,
    after the lock and the checks of its parent. With a run id, the same
    open child under another run of the named run's session is the answer.
    A run with no session key keeps the run id rules as they were.

    Dark (SW-114): the route answers the one 404 of :data:`CHILD_PARENT_REFUSED`
    while ``AGENT_MAP_ORGS`` leaves out the caller's organization. That check
    comes first, before any read, lock or write (:func:`_child_writes_on`)."""
    if not _child_writes_on(user):
        raise HTTPException(status_code=404, detail=CHILD_PARENT_REFUSED)
    if getattr(user, "agent", None) is None:
        raise HTTPException(status_code=422, detail=CHILD_PERSON_REFUSED)
    _require_write_scope(user)
    _agent_via(user)  # 403 for a connection with no client stamp
    target = _child_target(user, run_id)
    if payload.event == "stop":
        return await _stop_child(user, target, payload.agent_id, response)
    label = clean_agent_label(payload.agent_label)
    if label is None:
        raise HTTPException(status_code=422, detail="agent_label names the agent type.")
    place = agent_place_of(user, payload.host, payload.model, payload.host_kind)
    async with _tenant_session() as db:
        session = await _child_session(db, user, target)
        if target.run_id is None:
            twin = await _open_session_child(db, user, target.session, payload.agent_id)
            if twin is not None:
                # The twin's parent takes the lock and every check of a start.
                # A parent that no longer passes them is the one 404.
                held = await _parent_for_child(db, user, str(twin.parent_run_id),
                                               session=target.session)
                row = (await db.execute(text(_CHILD_BY_KEY_SQL), {
                    "rid": str(held.id),
                    "key": child_key(str(held.id), payload.agent_id)})).fetchone()
                response.status_code = 200
                return {"run": child_run_out(row), "created": False, "ended": False}
        parent = await _child_parent(db, user, target)
        session = _parent_session(parent, session)
        parent_id = str(parent.id)
        key = child_key(parent_id, payload.agent_id)
        old = (await db.execute(text(_CHILD_BY_KEY_SQL), {
            "rid": parent_id, "key": key})).fetchone()
        if old is None and target.run_id is not None and session is not None:
            old = await _open_session_child(db, user, session, payload.agent_id)
        if old is not None:
            response.status_code = 200
            return {"run": child_run_out(old), "created": False, "ended": False}
        open_now = (await db.execute(text(_OPEN_CHILDREN_SQL), {
            "rid": parent_id, "open": list(AGENT_RUN_OPEN_STATUSES)})).scalar()
        if int(open_now or 0) >= MAX_OPEN_CHILDREN:
            raise HTTPException(status_code=429, detail=CHILD_CAP_REFUSED)
        place = await _box_place(db, user, place)
        # Task 4594: a child takes the host and the kind of the connection, never
        # the model.
        place = await _session_place(db, user, place, via=parent.client_via, child=True)
        ts = await _clock(db)
        made = (await db.execute(text(_INSERT_CHILD_SQL), {
            "parent": parent_id, "me": parent.member_email, "cid": _agent_connection(user),
            "own": _agent_connection(user),
            "via": parent.client_via, "by": parent.client_via, "ts": ts, "key": key,
            "label": label,
            **_place_binds(place), **_child_binds(status="in_progress", ts=ts),
        })).fetchone()
        if made is None:
            # Task 5005: the connection died after the checks, so the live arm
            # wrote no row. That is the 401, not a used key.
            await _refuse_dead_connection(db, _agent_connection(user))
            raise HTTPException(status_code=409, detail=CHILD_KEY_USED)
        row = (await db.execute(text(_CHILDREN_SQL), {
            "rid": parent_id, "child": str(made.id), "limit": 1})).fetchone()
    return {"run": child_run_out(row), "created": True, "ended": False}


async def _stop_child(user: UserContext, target: _ChildTarget, agent_id: str,
                      response: Response) -> dict[str, Any]:
    """SW-114. End the open child of *agent_id* under the caller's run. The
    parent check is the one of :func:`_parent_for_child` with ``start=False``.
    The UPDATE names the child, the parent, the key and the member, so it
    never ends another run. An unknown or ended child changes nothing.

    SW-114c (review P2-1, P1-1, P1-2): the stop first ends the open child
    under its own parent: the named run, or the newest open run of the
    session for the word (:func:`_child_parent`). Only when that run has no
    open child of *agent_id* does it end the open child of the same session
    under another run, after the lock and the re-check of that run. The
    session is the one of :func:`_child_session`. So each of two stops ends
    its own child, and a newer run never hides a child. With no child, the
    answer is the one of a run id for an unknown child."""
    async with _tenant_session() as db:
        session = await _child_session(db, user, target)
        parent = await _child_parent(db, user, target, start=False)
        # Task 5008: a dead connection gets the 401 of branch 0, after the
        # parent lock and before any stop, as a start does.
        await _refuse_dead_connection(db, _agent_connection(user))
        session = _parent_session(parent, session)
        ended, row = await _stop_under(db, user, parent, agent_id)
        if ended is None and session is not None:
            twin = await _open_session_child(db, user, session, agent_id)
            if twin is not None and str(twin.parent_run_id) != str(parent.id):
                other = await _parent_for_child(db, user, str(twin.parent_run_id),
                                                start=False, session=session)
                ended, row = await _stop_under(db, user, other, agent_id)
    response.status_code = 200
    return {"run": child_run_out(row) if row is not None else None,
            "created": False, "ended": ended is not None}


async def _stop_under(db: Any, user: UserContext, parent: Any,
                      agent_id: str) -> tuple[Any, Any]:
    """SW-114. End the open child of *agent_id* under the locked *parent*.
    Gives the id that the UPDATE ended, or ``None``, and the child row of the
    key, or ``None``.

    Task 5008: the UPDATE reads the caller's own connection. When it ends no
    child, this function reads the connection again. A connection that died
    after the check of :func:`_stop_child` gets the 401, not ``ended``
    false."""
    parent_id = str(parent.id)
    key = child_key(parent_id, agent_id)
    ts = await _clock(db)
    ended = (await db.execute(text(_STOP_CHILD_SQL), {
        "rid": parent_id, "key": key, "me": parent.member_email, "ts": ts,
        "status": CHILD_STOPPED_STATUS, "open": list(AGENT_RUN_OPEN_STATUSES),
        "own": _agent_connection(user),
    })).fetchone()
    if ended is None:
        await _refuse_dead_connection(db, _agent_connection(user))
    row = (await db.execute(text(_CHILD_BY_KEY_SQL), {
        "rid": parent_id, "key": key})).fetchone()
    return ended, row


@router.get("/agent-runs/{run_id}/children", dependencies=_ENABLED)
async def list_child_runs(
    run_id: str, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """SW-39. The child runs of one run, newest first. A viewer sees a child
    only under a parent that the viewer can see: the parent loads with the
    visibility of its task (D12), else 404, as ``get_agent_run`` does."""
    run_id = _parse_uuid(run_id, "Agent run")
    async with _tenant_session() as db:
        await _load_visible_run(db, user, run_id)
        rows = (await db.execute(text(_CHILDREN_SQL), {
            "rid": run_id, "child": None, "limit": MAX_CHILDREN})).fetchall()
    return {"rows": [child_run_out(r) for r in rows]}


# ── External jobs (WS-MCP SW-116, agent_coordination.md §3.12.11) ───────────

#: SW-116. The kinds of a job. The CHECK ``pm_agent_runs_job_kind_check_v2``
#: of the migration holds the same list, and the edge holds a copy. FLEET-9
#: (task 5090) adds ``account_switch``: the record of a switch of the account
#: of a machine (``agent_coordination.md`` §3.14 rule F7).
JOB_KINDS: tuple[str, ...] = (
    "github_action", "ci_local", "merge_queue", "release", "review", "account_switch")
#: SW-116. The four states that a lane reports, in their order.
JOB_STATES: tuple[str, ...] = ("queued", "running", "passed", "failed")
#: SW-116. The run status that each state writes. ``passed`` and ``failed``
#: are final, and they set ``ended_at``.
JOB_STATUS: dict[str, str] = {
    "queued": "created", "running": "in_progress", "passed": "completed", "failed": "failed",
}
#: SW-116. The rank of each status of a job. A report moves a row only to a
#: higher rank (:data:`_MOVE_JOB_SQL`), so a job never steps back.
JOB_RANK: dict[str, int] = {"created": 0, "in_progress": 1, "completed": 2, "failed": 2}
#: SW-116. The status that :func:`_end_children` gives an open job when its
#: parent ends first. The status of the parent does not say how a job ended.
JOB_ABANDONED_STATUS = "abandoned"
#: SW-116. The most OPEN jobs of one run. The first report of one more is 429.
#: It is a cap of its own: open sub-agents do not count toward it.
MAX_OPEN_JOBS = 20
JOB_CAP_REFUSED = (
    "This run already has 20 open jobs. Report the end of one before you report another.")
#: SW-116. A person never reports a job: a hook of the agent reports it.
#: SF-10c (task 4387): the one exception is a review record from a member,
#: under an open run of that member (:func:`_person_record_only`).
JOB_PERSON_REFUSED = (
    "Only an agent reports a job, under one of its runs. A person sends only kind"
    " review, with verdict, round and pr.")
#: SF-10c. The 409 of a person report on the key of an OPEN job. A person
#: record ends at its first report, so an open job is always the agent's, and
#: a person never moves it.
JOB_PERSON_OPEN_JOB = "That job_id is an open job of your agent."
#: SW-116. The 409 of a first report whose key another run of the member holds.
JOB_KEY_USED = "That job_id is the key of another run of yours."
#: SW-116. The 422 of a link that is not https, or that names a user or a
#: password. The edge maps it by this text.
JOB_LINK_REFUSED = "link must be an https link with no user name and no password."
#: SW-116. The shape of ``job_id``: the rule of ``agent_id`` (SW-114).
JOB_ID_MAX = CHILD_AGENT_ID_MAX
JOB_ID_PATTERN = CHILD_AGENT_ID_PATTERN
#: SW-116. The longest link, as the CHECK of migration 267 holds it.
JOB_LINK_MAX = 2_048

JobKind = Literal[
    "github_action", "ci_local", "merge_queue", "release", "review", "account_switch"]
JobState = Literal["queued", "running", "passed", "failed"]

# ── The review-round record (WS-SF SF-10, software_factory.md §5.3) ─────────

#: SF-10. The verdicts of one review round, and the job state that each one
#: goes with. The CHECK ``pm_agent_runs_review_verdict_check`` holds the same
#: words, and the edge holds a copy.
REVIEW_VERDICT_STATE: dict[str, str] = {
    "approve": "passed", "changes": "failed", "block": "failed",
}
REVIEW_VERDICTS: tuple[str, ...] = tuple(REVIEW_VERDICT_STATE)
ReviewVerdict = Literal["approve", "changes", "block"]
#: SF-10. The highest round, as the CHECK ``pm_agent_runs_review_round_check``.
REVIEW_ROUND_MAX = 1000
#: SF-10. ``owner/repo#N`` in lower case: the key of ``pm_task_refs.ref`` for
#: a pull request, as ``releases._PR_REF`` and the CHECK
#: ``pm_agent_runs_review_pr_check``. A pin test holds the three equal.
REVIEW_PR_PATTERN = r"^[a-z0-9._-]{1,100}/[a-z0-9._-]{1,100}#[1-9][0-9]{0,9}$"
#: SF-10. The longest ``pr``: two names of 100, ``/``, ``#`` and 10 digits.
REVIEW_PR_MAX = 212
#: SF-10. The 422 texts of a record. The edge maps each one by its text.
REVIEW_FIELDS_REFUSED = (
    "verdict, round and pr come together, only with kind review and a state of"
    " passed or failed.")
REVIEW_STATE_REFUSED = (
    "approve goes with state passed. changes and block go with state failed.")
REVIEW_PR_REFUSED = "pr must be owner/repo#N, such as acme/app#12."
REVIEW_KIND_REFUSED = (
    "That job_id is a job of another kind. Report a review under its own job_id.")

# ── The switch record (FLEET-9, agent_coordination.md §3.14 rules F4, F7) ──

#: FLEET-9. The job kind of a switch of the account of a machine.
SWITCH_KIND = "account_switch"
#: FLEET-9. The results of the test call after a switch (rule F6). The CHECK
#: ``pm_agent_runs_switch_test_check`` holds the same words, and the edge
#: holds a copy.
SWITCH_TESTS: tuple[str, ...] = ("passed", "failed", "not_run")
SwitchTest = Literal["passed", "failed", "not_run"]
#: FLEET-9. A masked name: ``agent_oauth.BOX_ACCOUNT_MASKED_PATTERN``. The
#: CHECKs ``pm_agent_runs_switch_from_check`` and ``_to_check`` hold the same
#: pattern, anchored. A pin test holds the two equal.
SWITCH_ACCOUNT_RE = re.compile(agent_oauth.BOX_ACCOUNT_MASKED_PATTERN)
#: FLEET-9. The longest masked name that the pattern takes: one character,
#: ``***@`` and a domain of 253. The body model caps the input with it.
SWITCH_ACCOUNT_MAX = 258
#: FLEET-9. The body model caps ``box`` here. :func:`switch_record` holds the
#: real rule of the label (``agent_oauth.BOX_HOST_LABEL_MAX``) with its own
#: 422 text.
SWITCH_BOX_INPUT_MAX = 200
#: FLEET-9. The 422 texts of a switch record. The edge maps each one by its
#: text.
SWITCH_FIELDS_REFUSED = (
    "box, to_account and test come together, only with kind account_switch and a"
    " state of passed or failed. from_account comes only with them.")
SWITCH_BOX_REFUSED = (
    "box must be the label of the machine: 1 to 60 characters, with no @ and no"
    " control or format character.")
SWITCH_ACCOUNT_REFUSED = (
    "from_account and to_account must be masked names, such as a***@example.com.")
SWITCH_STATE_REFUSED = "state passed needs test passed."
SWITCH_NAME_REFUSED = "The name of an account switch must not hold @."
#: A link path is free text, so a switch job takes no link (F7).
SWITCH_LINK_REFUSED = "An account switch takes no link."
SWITCH_KIND_REFUSED = (
    "That job_id is a job of another kind. Report a switch under its own job_id.")


class JobIn(BaseModel):
    """``POST /projects/agent-runs/{run_id}/jobs`` (SW-116, §3.12.11). One
    report of an external job under an open run of the caller. ``job_id`` is
    the id of the job in its own system, and the key of its row: a second
    report of the same id moves that row. ``name`` is the label that people
    see, cleaned as ``agent_label``. ``link`` is an optional https link. The
    parent, the member, the connection and the tenant come from the path and
    the signed context, never from this body (R5).

    SF-10: ``verdict``, ``round`` and ``pr`` are the review record. They are
    optional, and :func:`review_record` holds their rules.

    FLEET-9: ``box``, ``from_account``, ``to_account`` and ``test`` are the
    switch record. They are optional, and :func:`switch_record` holds their
    rules."""

    model_config = ConfigDict(extra="forbid")

    job_id: str = Field(min_length=1, max_length=JOB_ID_MAX, pattern=JOB_ID_PATTERN)
    kind: JobKind
    name: str = Field(min_length=1, max_length=AGENT_LABEL_INPUT_MAX)
    state: JobState
    link: str | None = Field(default=None, max_length=JOB_LINK_MAX)
    verdict: ReviewVerdict | None = None
    round: int | None = Field(default=None, strict=True, ge=1, le=REVIEW_ROUND_MAX)
    pr: str | None = Field(default=None, max_length=REVIEW_PR_MAX)
    box: str | None = Field(default=None, max_length=SWITCH_BOX_INPUT_MAX)
    from_account: str | None = Field(default=None, max_length=SWITCH_ACCOUNT_MAX)
    to_account: str | None = Field(default=None, max_length=SWITCH_ACCOUNT_MAX)
    test: SwitchTest | None = None


def review_record(payload: JobIn) -> dict[str, Any] | None:
    """SF-10. The binds of the review record of one report, or ``None`` when
    it sends none of the three fields. A report with no record still works, so
    a lane of before SF-10 changes nothing (R6). Nothing guesses a field from
    a name, a link or a comment.

    The three come together, only with kind ``review`` and a final state, else
    422 :data:`REVIEW_FIELDS_REFUSED`. The verdict goes with its state
    (:data:`REVIEW_VERDICT_STATE`), else 422 :data:`REVIEW_STATE_REFUSED`.
    ``pr`` is stored in lower case, because GitHub treats the names as case
    insensitive and ``pm_task_refs.ref`` holds them so. Another shape is 422
    :data:`REVIEW_PR_REFUSED`."""
    verdict, number, ref = payload.verdict, payload.round, payload.pr
    if verdict is None and number is None and ref is None:
        return None
    if (verdict is None or number is None or ref is None or payload.kind != "review"
            or payload.state not in REVIEW_VERDICT_STATE.values()):
        raise HTTPException(status_code=422, detail=REVIEW_FIELDS_REFUSED)
    if REVIEW_VERDICT_STATE[verdict] != payload.state:
        raise HTTPException(status_code=422, detail=REVIEW_STATE_REFUSED)
    # ASCII first: ``lower`` maps some other letters (the Kelvin sign) onto
    # ASCII ones. ``fullmatch`` refuses a trailing newline.
    key = ref.lower()
    if not ref.isascii() or re.fullmatch(REVIEW_PR_PATTERN, key) is None:
        raise HTTPException(status_code=422, detail=REVIEW_PR_REFUSED)
    return {"review_verdict": verdict, "review_round": number, "review_pr": key}


def _person_record_only(payload: JobIn) -> None:
    """SF-10c (task 4387). A person sends only a review record: kind
    ``review`` and all three of ``verdict``, ``round`` and ``pr``. Any other
    kind, a plain job, a review with no record or a part of one, and an
    account switch are 422 :data:`JOB_PERSON_REFUSED`. :func:`review_record`
    then holds the rest of the rules: a final state that goes with the
    verdict, and the shape of ``pr``."""
    if (payload.kind != "review" or payload.verdict is None or payload.round is None
            or payload.pr is None):
        raise HTTPException(status_code=422, detail=JOB_PERSON_REFUSED)


def switch_record(payload: JobIn) -> dict[str, Any] | None:
    """FLEET-9 (``agent_coordination.md`` §3.14 rules F4 and F7). The binds of
    the switch record of one report, or ``None`` when it sends none of the
    four fields. A report with no record still works (R6). Nothing guesses a
    field from a name, a link or a comment.

    ``box``, ``to_account`` and ``test`` come together, only with kind
    ``account_switch`` and a final state. ``from_account`` is optional, and
    it comes only with them. Else 422 :data:`SWITCH_FIELDS_REFUSED`. The
    state ``passed`` needs the test ``passed``, else 422
    :data:`SWITCH_STATE_REFUSED`. ``box`` takes the rule of a lane: 1 to
    ``BOX_HOST_LABEL_MAX`` characters with no ``@`` and no control or format
    character, else 422 :data:`SWITCH_BOX_REFUSED`. Each account must be a
    masked name, never a full address or a token, else 422
    :data:`SWITCH_ACCOUNT_REFUSED` (rule F4). The box is stored with no outer
    white space, and :func:`box_health.list_agent_machines` matches it to the
    label of the machine."""
    box, source, target, test = (
        payload.box, payload.from_account, payload.to_account, payload.test)
    if box is None and source is None and target is None and test is None:
        return None
    if (box is None or target is None or test is None or payload.kind != SWITCH_KIND
            or payload.state not in ("passed", "failed")):
        raise HTTPException(status_code=422, detail=SWITCH_FIELDS_REFUSED)
    if payload.state == "passed" and test != "passed":
        raise HTTPException(status_code=422, detail=SWITCH_STATE_REFUSED)
    label = box.strip()
    if (not label or len(label) > agent_oauth.BOX_HOST_LABEL_MAX
            or agent_oauth.box_lane_refused(label)):
        raise HTTPException(status_code=422, detail=SWITCH_BOX_REFUSED)
    # ``fullmatch`` refuses a trailing newline, and the pattern is ASCII only.
    for account in (source, target):
        if account is not None and SWITCH_ACCOUNT_RE.fullmatch(account) is None:
            raise HTTPException(status_code=422, detail=SWITCH_ACCOUNT_REFUSED)
    return {"switch_box": label, "switch_from": source, "switch_to": target,
            "switch_test": test}


def job_key(parent_id: str, job_id: str) -> str:
    """SW-116. The ``idempotency_key`` of a job: ``job:<parent>:<job id>``,
    as :func:`child_key` gives a sub-agent. The two prefixes differ, so a job
    and a sub-agent never share a key. A parent id of 36 characters and an id
    of at most 64 give at most 105 characters, under the CHECK of 128."""
    return f"job:{parent_id}:{job_id}"


def clean_job_link(value: str | None) -> str | None:
    """SW-116. The link of a job, or ``None``. It must be https
    (:func:`_check_link`, and the CHECK of migration 267). A user name, a
    password, a control character or no host is 422 :data:`JOB_LINK_REFUSED`.
    The query and the fragment are dropped, so a token in a query never
    reaches the row. The link may name any host: a release or a box CI page
    is not on GitHub. It is display data only."""
    refused = HTTPException(status_code=422, detail=JOB_LINK_REFUSED)
    try:
        link = _check_link(value)
    except HTTPException as exc:
        raise refused from exc
    if link is None:
        return None
    if any(unicodedata.category(ch) in ("Cc", "Cf") for ch in link):
        raise refused
    try:
        parts = urlsplit(link)
        host = parts.hostname
        user, password = parts.username, parts.password
    except ValueError as exc:
        raise refused from exc
    if parts.scheme.lower() != "https" or not host or "@" in parts.netloc:
        raise refused
    if user is not None or password is not None:
        raise refused
    return urlunsplit(("https", parts.netloc, parts.path, "", ""))


#: SW-116. The count of the open jobs of one run, for the cap. The parent row
#: is locked first, so two first reports under one parent count in turn.
_OPEN_JOBS_SQL = (
    "SELECT count(*) FROM pm_agent_runs"
    " WHERE kind = 'child' AND parent_run_id = CAST(:rid AS uuid)"
    "   AND job_kind IS NOT NULL AND status = ANY(:open)"
)

#: SW-116. The forward move of one job: the job of this parent with this key,
#: of this member, only from a status of a LOWER rank (``:lower``). So a
#: report of a lower or equal state, and any report after the end, match no
#: row and change nothing. The link of the report replaces the old one only
#: when the report sends one.
#:
#: Task 5008: the live arm of :data:`OWN_CONNECTION_LIVE_SQL`. ``:own`` is
#: the caller's own connection, so a revoke that commits after the check of
#: :func:`report_job` moves no job. The route then reads the connection
#: again and answers the 401.
_MOVE_JOB_SQL = (
    "UPDATE pm_agent_runs SET status = :status,"
    " started_at = COALESCE(started_at, :ts),"
    " ended_at = CAST(:ended AS timestamptz),"
    " last_activity_at = :ts, last_agent_activity_at = :ts,"
    " external_link = COALESCE(CAST(:link AS text), external_link),"
    # SF-10: only a final report carries a record, and the status guard below
    # takes only an open row. So an ended job never gains or changes one.
    " review_verdict = CAST(:review_verdict AS text),"
    " review_round = CAST(:review_round AS integer),"
    " review_pr = CAST(:review_pr AS text),"
    # FLEET-9: the switch record, under the same rule as the review record.
    " switch_box = CAST(:switch_box AS text),"
    " switch_from = CAST(:switch_from AS text),"
    " switch_to = CAST(:switch_to AS text),"
    " switch_test = CAST(:switch_test AS text)"
    f"{OWN_CONNECTION_LIVE_SQL}"
    "  AND kind = 'child' AND job_kind IS NOT NULL"
    "   AND parent_run_id = CAST(:rid AS uuid)"
    "   AND idempotency_key = :key AND member_email = :me"
    "   AND status = ANY(:lower)"
    " RETURNING id"
)


def _lower_statuses(status: str) -> list[str]:
    """SW-116. The open statuses of a job that rank below *status*."""
    return [s for s, rank in JOB_RANK.items()
            if rank < JOB_RANK[status] and s in OPEN_STATUSES]


def _job_caller(user: UserContext, payload: JobIn) -> bool:
    """SW-116 and SF-10c. The checks of a job report that read no row, in
    their order. Gives True for a person, False for an agent.

    The map flag comes first (:func:`_child_writes_on`): off, the one 404.
    An agent then needs the write scope and a client stamp. A person needs
    ``AGENT_PERSON_REVIEW_ORGS`` (:func:`_person_review_on`), else the one
    404 before any read, and a body that is a review record
    (:func:`_person_record_only`), else 422."""
    if not _child_writes_on(user):
        raise HTTPException(status_code=404, detail=CHILD_PARENT_REFUSED)
    if getattr(user, "agent", None) is not None:
        _require_write_scope(user)
        _agent_via(user)  # 403 for a connection with no client stamp
        return False
    if not _person_review_on(user):
        raise HTTPException(status_code=404, detail=CHILD_PARENT_REFUSED)
    _person_record_only(payload)
    return True


def _person_replay(old: Any) -> dict[str, Any]:
    """SF-10c. A person report on a key that holds a job never moves it. A
    person record ends at its first report, so an open job is the agent's:
    409 :data:`JOB_PERSON_OPEN_JOB`. An ended job answers as it is."""
    if old.status in OPEN_STATUSES:
        raise HTTPException(status_code=409, detail=JOB_PERSON_OPEN_JOB)
    return {"run": child_run_out(old), "created": False, "moved": False}


def _job_writer_binds(user: UserContext, parent: Any, *, person: bool) -> dict[str, Any]:
    """SW-116 and SF-10c. The binds of :data:`_INSERT_CHILD_SQL` that name
    the writer of a job. An agent binds its own connection and the stamp of
    the parent as ``started_by``, as before. A person's row carries the
    connection and the stamp of the parent, and the member as
    ``started_by``. ``:own`` is NULL for a person, so the live arm passes, as
    for any person write. Nothing here comes from the body (R5)."""
    if person:
        return {"cid": str(parent.connection_id), "own": None,
                "via": parent.client_via, "by": _member(user)}
    return {"cid": _agent_connection(user), "own": _agent_connection(user),
            "via": parent.client_via, "by": parent.client_via}


@router.post("/agent-runs/{run_id}/jobs", status_code=201, dependencies=_ENABLED)
async def report_job(
    run_id: str, payload: JobIn, response: Response,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """SW-116 (``agent_coordination.md`` §3.12.11). One report of an external
    job under the caller's open run *run_id*. Answers ``{run, created,
    moved}``, where ``run`` is the job: a child run with ``job_kind`` set.

    The first report of a ``job_id`` writes one job, 201, in the status of
    its state (:data:`JOB_STATUS`). The parent must be open, hold its task
    and be visible, as for a sub-agent. The 21st open job is 429. Open
    sub-agents do not count toward that cap.

    A later report of the same ``job_id`` moves the row forward only, 200. A
    lower or equal state, or any report after the end, changes nothing and
    answers the row as it is (``moved`` false). An own run of another
    connection is 403. Every other miss is the one 404 of
    :data:`CHILD_PARENT_REFUSED`. A person gets 422, except for the record
    of SF-10c below.

    Task 5008: a caller whose own connection is revoked or expired gets the
    401 of branch 0 for a move and for a replay, and no row changes. So a
    replay of a job answers as a replayed start of a sub-agent does.

    Dark (SW-114): the route answers the one 404 while ``AGENT_MAP_ORGS``
    leaves out the caller's organization, before any read, lock or write.
    A job is display data: no gate, holder rule or merge gate reads it.

    SF-10: a final report of a review job may carry the review record
    (:func:`review_record`): one job for each verdict. A move that carries a
    record onto a job of another kind is 422 :data:`REVIEW_KIND_REFUSED`. A
    report after the end changes nothing, so a job never gains or changes a
    record once it ended.

    FLEET-9: a final report of an ``account_switch`` job may carry the switch
    record (:func:`switch_record`) under the same rules. The name of a switch
    job holds no ``@`` (422 :data:`SWITCH_NAME_REFUSED`), so no address
    reaches the row through the name. A switch job takes no link (422
    :data:`SWITCH_LINK_REFUSED`). A switch writes one child row and
    nothing else: no gate, holder rule or slot reads it.

    SF-10c (task 4387, ``software_factory.md`` §5.3): a signed-in member, a
    person with no agent, records one review verdict under an open run of
    that member. It is dark: while ``AGENT_PERSON_REVIEW_ORGS``
    (:func:`_person_review_on`) leaves out the org, a person gets the one 404
    before any read, lock or write. The member comes from the session, never
    from the body. The run must be a task run of that member
    (:func:`_parent_for_child`), and a first report needs it open, holding
    its task and visible (:func:`_check_open_parent`). A person sends only a
    review record (:func:`_person_record_only`), so the row is final at its
    first report. The row carries the connection and the stamp of the parent,
    and the member as ``started_by``. A person never moves a row: a report
    on the key of an open job, which is always the agent's, is 409
    :data:`JOB_PERSON_OPEN_JOB`. A report on the key of an ended job changes
    nothing, 200. A later report of the agent on the key of a person record
    meets an ended row, so it moves nothing either."""
    person = _job_caller(user, payload)
    try:
        parent_id = str(uuid.UUID(str(run_id)))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=CHILD_PARENT_REFUSED) from exc
    label = clean_agent_label(payload.name)
    if label is None:
        raise HTTPException(status_code=422, detail="name names the job.")
    if payload.kind == SWITCH_KIND and "@" in payload.name:
        raise HTTPException(status_code=422, detail=SWITCH_NAME_REFUSED)
    if payload.kind == SWITCH_KIND and payload.link:
        raise HTTPException(status_code=422, detail=SWITCH_LINK_REFUSED)
    link = clean_job_link(payload.link)
    review = review_record(payload)
    switch = switch_record(payload)
    key = job_key(parent_id, payload.job_id)
    status = JOB_STATUS[payload.state]
    async with _tenant_session() as db:
        parent = await _parent_for_child(db, user, parent_id, start=False)
        old = (await db.execute(text(_CHILD_BY_KEY_SQL), {
            "rid": parent_id, "key": key})).fetchone()
        if old is not None:
            # Task 5008: a dead connection gets the 401 of branch 0 before a
            # move or a replay, as a replayed start of a sub-agent does.
            await _refuse_dead_connection(db, _agent_connection(user))
            # SF-10: a move ignores ``kind``, so check the kind that is stored.
            if review is not None and old.job_kind != "review":
                raise HTTPException(status_code=422, detail=REVIEW_KIND_REFUSED)
            if switch is not None and old.job_kind != SWITCH_KIND:
                raise HTTPException(status_code=422, detail=SWITCH_KIND_REFUSED)
            if link is not None and old.job_kind == SWITCH_KIND:
                raise HTTPException(status_code=422, detail=SWITCH_LINK_REFUSED)
            response.status_code = 200
            if person:
                return _person_replay(old)
            lower = _lower_statuses(status)
            moved = None
            if lower:
                ts = await _clock(db)
                moved = (await db.execute(text(_MOVE_JOB_SQL), {
                    "rid": parent_id, "key": key, "me": parent.member_email,
                    "status": status, "ts": ts, "link": link, "lower": lower,
                    "ended": ts if status in TERMINAL_STATUSES else None,
                    "own": _agent_connection(user), **(review or NO_REVIEW),
                    **(switch or NO_SWITCH),
                })).fetchone()
                if moved is None:
                    # Task 5008: the move was not forward, or the connection
                    # died after the check and the live arm moved no row.
                    await _refuse_dead_connection(db, _agent_connection(user))
            if moved is None:
                return {"run": child_run_out(old), "created": False, "moved": False}
            row = (await db.execute(text(_CHILD_BY_KEY_SQL), {
                "rid": parent_id, "key": key})).fetchone()
            return {"run": child_run_out(row), "created": False, "moved": True}
        await _check_open_parent(db, user, parent)
        if status in OPEN_STATUSES:
            open_now = (await db.execute(text(_OPEN_JOBS_SQL), {
                "rid": parent_id, "open": list(AGENT_RUN_OPEN_STATUSES)})).scalar()
            if int(open_now or 0) >= MAX_OPEN_JOBS:
                raise HTTPException(status_code=429, detail=JOB_CAP_REFUSED)
        ts = await _clock(db)
        made = (await db.execute(text(_INSERT_CHILD_SQL), {
            "parent": parent_id, "me": parent.member_email,
            **_job_writer_binds(user, parent, person=person),
            "ts": ts, "key": key, "label": label,
            **_place_binds(None),
            **_child_binds(status=status, ts=ts, job_kind=payload.kind, link=link,
                           review=review, switch=switch),
        })).fetchone()
        if made is None:
            # Task 5005: as for a sub-agent, a dead connection is the 401.
            await _refuse_dead_connection(db, _agent_connection(user))
            raise HTTPException(status_code=409, detail=JOB_KEY_USED)
        row = (await db.execute(text(_CHILDREN_SQL), {
            "rid": parent_id, "child": str(made.id), "limit": 1})).fetchone()
    return {"run": child_run_out(row), "created": True, "moved": False}


# ── The dispatch record (WS-MCP SW-108b-1, agent_coordination.md §3.12.10) ─

#: The action name of the activity that each dispatch record leaves on the
#: run of the orchestrator. Its parameters are empty: the activity holds no
#: task id and no label (§3.12.12 rule 8).
DISPATCH_ACTION = "dispatch_task"
#: The 403 of a person. Only the agent of a run records a dispatch.
DISPATCH_PERSON_REFUSED = "Only the agent of a run records a dispatch."
#: The coded 403 of a run that is not the caller's own run.
DISPATCH_RUN_NOT_OWN_TEXT = (
    "That run belongs to another member, another agent client or another session.")
#: The coded 409 of an own run that ended or that stops.
DISPATCH_RUN_NOT_OPEN_TEXT = "That run ended. Record a dispatch from an open run."
#: The open status that takes no dispatch: the member asked the run to stop.
DISPATCH_STOPPING_STATUS = "stopping"

#: Task 5019: the live arm of :data:`OWN_CONNECTION_LIVE_SQL`. ``:own`` is
#: the caller's own connection, so a revoke that commits after the checks of
#: :func:`dispatch_task` writes no record. The route then reads the
#: connection again and answers the 401. A SELECT gives no column type to
#: its binds, so each value has its own CAST.
_INSERT_DISPATCH_SQL = (
    "INSERT INTO pm_agent_dispatches (task_id, dispatcher_run_id, agent_label, created_by)"
    " SELECT CAST(:tid AS uuid), CAST(:rid AS uuid), CAST(:label AS text), CAST(:by AS text)"
    f"{OWN_CONNECTION_LIVE_SQL}"
    "RETURNING id, task_id, dispatcher_run_id, agent_label, created_at"
)

#: Task 5019. The 409 of a record insert that wrote no row while the
#: caller's connection is live. The insert has no conflict arm, so only a
#: connection that came back between the two reads gives it.
DISPATCH_AGAIN = "Record the dispatch again."


class DispatchIn(BaseModel):
    """``POST /projects/agent-runs/{run_id}/dispatches`` (SW-108b-1). The task
    that the orchestrator gives out, and the session label of the lane that
    takes it. The label is display data: :func:`clean_agent_label` shapes it,
    and nothing grants on it."""

    model_config = ConfigDict(extra="forbid")

    task_id: str = Field(pattern=DISPATCHED_BY_PATTERN)
    agent_label: str | None = Field(default=None, max_length=AGENT_LABEL_INPUT_MAX)


def dispatch_out(row: Any) -> dict[str, Any]:
    """The wire of one dispatch record. ``run_id`` is the dispatcher run."""
    return {
        "id": str(row.id),
        "task_id": str(row.task_id),
        "run_id": str(row.dispatcher_run_id),
        "agent_label": row.agent_label,
        "created_at": row.created_at.isoformat() if row.created_at is not None else None,
    }


def _own_open_run(run: Any, user: UserContext, *, own: bool) -> None:
    """SW-108b-1. The run of a dispatch is the caller's own open task run.
    *own* is the answer of :func:`may_end_run`. The run must also carry the
    caller's connection, and its session key when it has one. A miss is the
    coded 403. An own run that ended is the coded 409. So is a run that is
    ``stopping``: the member asked it to stop, and the activity of a
    dispatch would move it to ``stopped``."""
    connection = str(run.connection_id) if run.connection_id is not None else None
    session = getattr(run, "session_key", None)
    if (not own or connection != _agent_connection(user)
            or (session is not None and session != _agent_session(user))):
        raise _refusal(403, agent_oauth.RUN_DISPATCH_NOT_OWN, DISPATCH_RUN_NOT_OWN_TEXT)
    if run.status not in OPEN_STATUSES or run.status == DISPATCH_STOPPING_STATUS:
        raise _refusal(409, agent_oauth.RUN_DISPATCH_NOT_OPEN, DISPATCH_RUN_NOT_OPEN_TEXT)


@router.post("/agent-runs/{run_id}/dispatches", status_code=201, dependencies=_ENABLED)
async def dispatch_task(
    run_id: str, payload: DispatchIn, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """SW-108b-1 (``agent_coordination.md`` §3.12.10, "The dispatch record").
    The orchestrator records one task that it gives out from its own open
    run *run_id*. Answers ``{dispatch}``, 201.

    The checks, in this order:

    1. Dark: while ``AGENT_DISPATCH_RECORD_ORGS``
       (``agent_oauth.dispatch_record_allowed``) or ``AGENT_MAP_ORGS`` leaves
       out the caller's organization, the route answers 404 before any read.
    2. A person gets 403 :data:`DISPATCH_PERSON_REFUSED`.
    3. The write scope and the client stamp.
    4. The label goes through :func:`clean_agent_label`. A blank label
       stores NULL.
    5. A run that the caller cannot see is 404 (:func:`_load_visible_run`).
    6. The lock. A run that is not a task run is 404.
    7. A run of another member, client, connection or session is 403
       ``dispatch_run_not_own`` (:func:`_own_open_run`).
    8. An own run that ended or that is ``stopping`` is 409
       ``dispatch_run_not_open``.
    9. A task that the caller cannot see, an unknown task and a task of
       another organization are one 404 (``load_visible_task``).

    Then one row of ``pm_agent_dispatches``, with the org of the bound
    tenant (the DEFAULT) and the actor, in lower case, as ``created_by``. Then one ``action``
    activity on the run, with no parameters, so the activity holds no task
    id and no label (§3.12.12 rule 8). As a plan write, it ends a wait.

    Display data only. No gate, holder rule, visibility rule or session key
    reads the row. SW-108b-1 has no read of the table. SW-108b-2 (task 4579)
    lets a claim take an open row. Fences: ``test_agent_run_dispatch_r8.py``
    (``TestTheDispatchRecord``) and ``test_agent_label_fence.py``
    (``TestTheDispatchRecordGrantsNothing``).

    Task 5019: an agent whose own connection is revoked or expired gets the
    401 of branch 0 before the first read, and no record and no activity
    stay. The insert has the live arm (:data:`_INSERT_DISPATCH_SQL`) for a
    revoke that commits after the checks. Fence:
    ``test_agent_run_dispatch_r8.py`` (``TestADispatchOfADeadConnection``)."""
    if not _dispatch_record_on(user):
        raise HTTPException(status_code=404, detail="Agent run not found")
    if getattr(user, "agent", None) is None:
        raise HTTPException(status_code=403, detail=DISPATCH_PERSON_REFUSED)
    _require_write_scope(user)
    _agent_via(user)  # 403 for a connection with no client stamp
    label = clean_agent_label(payload.agent_label)
    run_id = _parse_uuid(run_id, "Agent run")
    task_id = _parse_uuid(payload.task_id, "Task")
    async with _tenant_session() as db:
        # Task 5019: a dead connection is the 401 of branch 0, first.
        await _refuse_dead_connection(db, _agent_connection(user))
        await _load_visible_run(db, user, run_id)
        run = await _lock_run(db, run_id)
        if getattr(run, "kind", "run") != "run" or run.task_id is None:
            raise HTTPException(status_code=404, detail="Agent run not found")
        _own_open_run(run, user, own=await may_end_run(db, run, user))
        await check_fix_run(db, run, user)  # FORGE-12 (§9 rule B4)
        task = await load_visible_task(db, await resolve_visibility(db, user), task_id)
        row = (await db.execute(text(_INSERT_DISPATCH_SQL), {
            "tid": str(task.id), "rid": run_id, "label": label, "by": _member(user),
            "own": _agent_connection(user),
        })).fetchone()
        if row is None:
            # Task 5019: the connection died after the checks.
            await _refuse_dead_connection(db, _agent_connection(user))
            raise HTTPException(status_code=409, detail=DISPATCH_AGAIN)
        await _write_activity(
            db, run, user, kind="action", key=None, body=None,
            action=DISPATCH_ACTION, parameters={},
        )
    return {"dispatch": dispatch_out(row)}


def _waiting_on_clause(user: UserContext, won: str) -> tuple[str, dict[str, Any]]:
    """SW-122. The clause and the binds of ``waiting_on``: For me of the person
    *won*, under the rule of the caller's org. SW-121e: that person is not the
    session, so the role of a stand-in comes from the database, as for a bell
    recipient (:func:`ranked_sql`)."""
    rule = reader_rule(getattr(user, "organization_id", None),
                       stand_in_role=ranked_sql(me="won", ranks="stand_in_ranks"))
    binds: dict[str, Any] = {"won": won}
    if rule.stand_ins:
        binds["stand_in_ranks"] = sorted(STAND_IN_ROLES)
    return waits_on_sql("r", me="won", rule=rule), binds


#: FORGE-W4. How long an ended run stays on the list of sessions, in hours.
SESSIONS_ENDED_H = 24
#: FORGE-W4 (``metorite_forge.md`` §11.5). The sessions of the chat: the open
#: runs, and the runs that ended in the last :data:`SESSIONS_ENDED_H` hours.
_SESSIONS_SQL = (
    "(r.status = ANY(:open_runs)"
    f" OR r.ended_at > now() - interval '{SESSIONS_ENDED_H} hours')"
)


def _state_clauses(clauses: list[str], params: dict[str, Any], status: str | None,
                   needs_agent: bool, sessions: bool) -> None:
    """Add the clauses of :func:`list_my_agent_runs` that read the state of a
    run, and their binds."""
    if status == "stale":
        # `stale` is never stored (§12.1). It is the derived state.
        clauses.append(f"({AGENT_RUN_STATE_SQL}) = 'stale'")
    elif status is not None:
        clauses.append("r.status = :status")
        params["status"] = status
    if needs_agent:
        clauses.append(_NEEDS_AGENT_SQL)
    if sessions:
        clauses.append(_SESSIONS_SQL)
        params["open_runs"] = list(AGENT_RUN_OPEN_STATUSES)


def _name_sessions(rows: list[dict[str, Any]], sessions: bool) -> None:
    """FORGE-W4. Give each row of a ``sessions=true`` read its ``name``
    (:func:`agent_places.session_name`, spec §11.4): its label, else the number
    and the title of its task. Both are in the row already, so the name shows
    nothing new. The read of the edge never sends ``sessions``, so this text
    never reaches an outside agent with no frame."""
    for row in rows if sessions else ():
        task = row.get("task") or {}
        row["name"] = agent_places.session_name(
            row.get("agent_label"), task.get("number"), task.get("title"))


@router.get("/agent-runs", dependencies=_ENABLED)
async def list_my_agent_runs(
    status: str | None = None,
    needs_agent: bool = False,
    task_id: str | None = None,
    client_via: str | None = None,
    limit: int = Query(50, ge=1, le=100),
    cursor: str | None = None,
    order: str = Query("newest", pattern="^(newest|oldest)$"),
    with_task: bool = False,
    sessions: bool = False,
    waiting_on: str | None = Query(None, max_length=320),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The caller member's runs across the tasks they can see, newest first.

    ``cursor`` is the opaque ``next_cursor`` of the page before. A new agent
    session calls this with ``needs_agent=true`` first. ``order=oldest`` lists
    the oldest run first (the "Waiting for you" list). ``with_task=true`` adds
    ``task: {number, title, project_name}`` to each row, from one more query.
    ``sessions=true`` (FORGE-W4) keeps the open runs, and the runs that ended
    in the last :data:`SESSIONS_ENDED_H` hours, and it gives each row its
    ``name`` (:func:`_name_sessions`). The chat tool ``agent_sessions`` sends it.

    SW-122. ``waiting_on`` names a person. Then the rows are the runs that For
    me of that person lists (:func:`waits_on_sql`), from each member, and not
    only the caller's runs. The task visibility of the CALLER still bounds
    them, so the read never widens visibility (R5). The caller can open each
    such run through its task already. The address is folded to lower case.
    The other filters still apply. With ``AGENT_QUESTIONS_ORGS`` off for the
    org, For me answers 404, and so does ``waiting_on``. With no
    ``waiting_on``, the read is as it was.
    """
    won = None if waiting_on is None else waiting_on.strip().lower()
    if won is not None and not agent_questions_allowed(
        getattr(user, "organization_id", None),
    ):
        raise HTTPException(status_code=404, detail="Not Found")
    if status is not None and status not in RUN_STATUSES:
        raise HTTPException(
            status_code=422, detail=f"Unknown status '{status}'. One of: {list(RUN_STATUSES)}.",
        )
    try:
        offset = int(cursor) if cursor else 0
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Unknown cursor.") from exc
    if offset < 0:
        raise HTTPException(status_code=422, detail="Unknown cursor.")
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        clauses = [
            "r.member_email = :me",
            "EXISTS (SELECT 1 FROM pm_tasks t WHERE t.id = r.task_id"
            f" AND {task_visibility_clause(vis)})",
        ]
        params: dict[str, Any] = {
            **vis.params, "me": _member(user),
            **needs_agent_binds(getattr(user, "organization_id", None))}
        if won is not None:
            # SW-122. For me of the named person replaces "the caller's own
            # runs". The visibility clause above stays.
            clauses[0], binds = _waiting_on_clause(user, won)
            params.update(binds)
        _state_clauses(clauses, params, status, needs_agent, sessions)
        # FORGE-5 (§4.9): one starter for each run. With FORGE_ORGS on, the
        # needs_agent list leaves out a run whose order a Foreman holds. A
        # `waiting` order keeps the run on the list. Off, no clause is added.
        from gateway.routes.projects import agent_run_starts as forge

        hide = forge.one_starter_clause(user) if needs_agent else None
        if hide is not None:
            clauses.append(hide)
        if task_id:
            clauses.append("r.task_id = CAST(:tid AS uuid)")
            params["tid"] = _parse_uuid(task_id, "Task")
        if client_via:
            clauses.append("r.client_via = :via")
            params["via"] = client_via.strip().lower()
        direction = "r.created_at ASC" if order == "oldest" else "r.created_at DESC"
        rows = (await db.execute(
            text(
                f"{_RUN_SELECT} WHERE r.task_id IS NOT NULL AND {' AND '.join(clauses)} "
                f" ORDER BY {direction}, r.id {'ASC' if order == 'oldest' else 'DESC'}"
                " LIMIT :limit OFFSET :offset"
            ),
            {**params, "limit": limit + 1, "offset": offset},
        )).fetchall()
        more = len(rows) > limit
        out = await _runs_out(db, list(rows[:limit]))
        # SW-64. Each row of the caller's OWN agent carries its unread count
        # and its unread notices, for `my_work`. No key while the flag is off,
        # and no key on a row of another session or of a person's read.
        from gateway.routes.projects import agent_notices

        found = await agent_notices.notices_for(
            db, user, [r for r in rows[:limit] if r.status in OPEN_STATUSES])
        for item in out if found else ():
            if item["id"] in found:
                shown, unread = found[item["id"]]
                item[agent_notices.UNREAD_KEY] = unread
                item[agent_notices.NOTICES_KEY] = shown
        if with_task and out:
            # One query for the page. The runs passed the visibility clause
            # above, so their tasks are the member's to read.
            facts = {
                str(t.id): {"number": t.task_number, "title": t.title,
                            "project_name": t.project_name}
                for t in (await db.execute(
                    text(
                        "SELECT t.id, t.task_number, t.title, p.name AS project_name"
                        "  FROM pm_tasks t LEFT JOIN pm_projects p ON p.id = t.project_id"
                        " WHERE t.id = ANY(CAST(:ids AS uuid[]))"
                    ),
                    {"ids": [r["task_id"] for r in out]},
                )).fetchall()
            }
            for item in out:
                item["task"] = facts.get(item["task_id"])
        _name_sessions(out, sessions)
    return {"rows": out, "next_cursor": str(offset + limit) if more else None}


#: SW-43. Stamp ``read_at`` once on the live answer. The window of a withdraw
#: closes at the first agent read.
_STAMP_READ_SQL = (
    "UPDATE pm_agent_run_activities SET content = content || CAST(:mark AS jsonb)"
    " WHERE id = CAST(:aid AS uuid) AND NOT (content ? 'read_at')"
)


def _reads_for_member(run: Any, user: UserContext) -> bool:
    """SW-43. True when the caller is the AGENT of the run's own member and
    the flag is on. The agent of another member who sees the task reads the
    run and closes no window."""
    return (
        answer_change_enabled()
        and _agent_via(user) is not None
        and str(run.member_email).strip().lower() == _member(user)
    )


_LIVE_PROBE = live_answer_sql("p.run_id = CAST(:rid AS uuid)")


async def _live_unread(db: Any, run: Any) -> Any | None:
    """The live answer of *run* when no agent has read it, else None."""
    live = (await db.execute(text(_LIVE_PROBE), {
        "rid": str(run.id), "addressee_only": _addressee_only_of(run),
    })).fetchone()
    if live is None or not await _unread(db, str(live.id)):
        return None
    return live


async def _stamp(db: Any, answer_id: str) -> None:
    await db.execute(text(_STAMP_READ_SQL), {
        "aid": answer_id, "mark": _jsonb({"read_at": (await _clock(db)).isoformat()}),
    })


async def _stamp_answer_read(db: Any, run: Any, user: UserContext) -> None:
    """SW-43. A read by the run's own agent closes the window of its live
    answer (the claim path). The plain probe takes no lock. The stamp takes
    the lock of the run, the one that the withdraw route takes, then looks
    again, so a read and a withdraw serialize: one wins."""
    if not _reads_for_member(run, user) or await _live_unread(db, run) is None:
        return
    await _lock_run(db, str(run.id))
    live = await _live_unread(db, run)
    if live is not None:
        await _stamp(db, str(live.id))


async def _unread(db: Any, answer_id: str) -> bool:
    return not (await db.execute(
        text("SELECT content ? 'read_at' FROM pm_agent_run_activities"
             " WHERE id = CAST(:aid AS uuid)"), {"aid": answer_id},
    )).scalar()


async def _stamp_returned(db: Any, run: Any, rows: list[Any], locked: bool) -> list[Any]:
    """SW-43. Stamp the live answer when the rows just read hold it, so an
    answer that an agent received is never unstamped. When the answer
    committed after the first probe, the lock is taken now and the probe runs
    again. An answer that a withdraw took back meanwhile is dropped from the
    rows."""
    run_id = str(run.id)
    live = await _live_unread(db, run)
    if live is None or str(live.id) not in {str(r.id) for r in rows}:
        return rows
    if not locked:
        await _lock_run(db, run_id)
        again = await _live_unread(db, run)
        if again is None or str(again.id) != str(live.id):
            return [r for r in rows if str(r.id) != str(live.id)]
    await _stamp(db, str(live.id))
    return rows


#: SW-121e2. The active people of ``:people`` in the bound org, by the text
#: of the member arm of :data:`_ASK_FOR_SQL`.
_ACTIVE_PEOPLE_SQL = (
    "SELECT lower(gu.email) AS email FROM app_user gu"
    " WHERE lower(gu.email) = ANY(:people) AND gu.status = 'active'"
    f"  AND gu.organization_id = {BOUND_ORG_SQL}"
)

#: SW-121e2. The stand-ins of ``:giver`` that pass the record test, the role
#: test and "not the run's member" (:func:`_live_stand_in_sql`, the same
#: tests). The single read then tests "can open the task".
_LIVE_STAND_INS_SQL = (
    "SELECT gs.stand_in FROM pm_answer_stand_ins gs"
    + _active_stand_in_where(":giver", None, "gs")
    + f" AND {_stand_in_role_sql('gs.stand_in')}"
    " AND gs.stand_in <> lower(:member)"
)


async def _gone_on_single_read(db: Any, run: Any, out_run: dict[str, Any]) -> None:
    """SW-121e2 (spec §5.13.8, "The gone addressee", item 2). On the read of
    one run, the addressee is also gone when they cannot open the task
    (:func:`notifications.deliverable`). The list never runs this test, and
    no SQL twin of the visibility closure exists.

    It acts only when :func:`_runs_out` put the key on the question (the flag
    is on) and the SQL found the question not gone. The question is not gone
    when the addressee, the person in ``also_for`` or a stand-in of
    :func:`_live_stand_in_sql` is active and can open the task. Else the key
    reads true, and ``needs_agent`` reads ``addressee_gone`` when the SQL gave
    no other reason, so ``queued``, ``stopping``, ``answered`` and
    ``stranded`` win."""
    shown = out_run.get("open_elicitation")
    if (not isinstance(shown, dict) or shown.get(ADDRESSEE_GONE_KEY) is not False
            or getattr(run, "status", None) not in GONE_STATUSES):
        return
    question = await _newest_open_question(db, str(run.id))
    named = addressee_of(question)
    if named is None or str(question.id) != shown.get("id"):
        return
    task_id = str(run.task_id)
    people = [p for p in (named, also_for_named(question)) if p]
    active = [str(r.email) for r in (await db.execute(
        text(_ACTIVE_PEOPLE_SQL), {"people": people})).fetchall()]
    if active and await deliverable(db, active, task_id):
        return
    content = from_jsonb(getattr(question, "content", None)) or {}
    if answer_stand_ins_on(str(getattr(run, "organization_id", "") or "")) and not content.get(
            GIVER_ONLY_KEY):
        stand_ins = sorted({str(r.stand_in) for r in (await db.execute(
            text(_LIVE_STAND_INS_SQL),
            {"giver": named, "member": str(run.member_email or "")})).fetchall()})
        if stand_ins and await deliverable(db, stand_ins, task_id):
            return
    shown[ADDRESSEE_GONE_KEY] = True
    if out_run.get("needs_agent") is None:
        out_run["needs_agent"] = NEEDS_AGENT_ADDRESSEE_GONE


async def _mark_refused(db: Any, run: Any, out_run: dict[str, Any]) -> None:
    """Task 7417. ``start_refused``, always true, when the machine refused the
    newest order of a start. That is final, also when it goes offline later."""
    from gateway.routes.projects import agent_run_starts as forge

    order = await forge.order_of_run(db, str(run.id), on=forge.forge_allowed(str(current_tenant())))
    if order is not None and order["state"] == "refused":
        out_run["start_refused"] = True


async def _read_run(
    user: UserContext, run_id: str, after: int | None, order: RunOrder = "oldest",
    deadline: float | None = None,
) -> tuple[dict, list, bool]:
    """One read of the long poll. It opens and closes its own session, and it
    checks the task again each time, so a revoke takes effect at the next
    read (EA12-4). SW-125: with *order* ``newest``, the page is the newest
    :data:`MAX_ACTIVITIES` rows after *after*, newest first.

    SW-121e2. The third value is True when this read ends the long poll: it
    found activities, or *deadline* passed, or there is no *deadline*. Only
    that read runs :func:`_gone_on_single_read`, so a 2-second tick does not
    run the visibility test of each person again."""
    async with _tenant_session() as db:
        run = await _load_visible_run(db, user, run_id)
        own = _reads_for_member(run, user)
        locked = False
        if own and await _live_unread(db, run) is not None:
            # A live answer waits: lock first, so a withdraw cannot slip in
            # between this read and the stamp.
            await _lock_run(db, run_id)
            locked = True
        rows = list((await db.execute(
            text(
                "SELECT * FROM pm_agent_run_activities "
                " WHERE run_id = CAST(:rid AS uuid) AND seq > :after "
                # SW-43. A withdrawn answer is gone from the read of the agent.
                "   AND NOT (type = 'prompt' AND content ? 'withdrawn') "
                + (" ORDER BY seq DESC" if order == "newest" else " ORDER BY seq")
                + " LIMIT :limit"
            ),
            {"rid": run_id, "after": -1 if after is None else after, "limit": MAX_ACTIVITIES},
        )).fetchall())
        if own:
            rows = await _stamp_returned(db, run, rows, locked)
        out_run = (await _runs_out(db, [run]))[0]
        final = bool(rows) or deadline is None or time.monotonic() >= deadline
        if final:
            # SW-121e2: the single read adds the test "can open the task".
            await _gone_on_single_read(db, run, out_run)
        # EA-18b. With the flag on, a person's read says if they may answer the
        # open question, from the ONE rule of the write route. The run panel
        # shows a read-only card from it. With the flag off the key is absent.
        if _agent_via(user) is None and agent_questions_allowed(
            getattr(user, "organization_id", None),
        ):
            out_run["can_answer"] = await may_answer_run(db, run, user)
        # FORGE-W5: the files and links added to the task while the run lived.
        # The run is visible, so the task is. Two bounded queries.
        # A person's read only: the agent has no use for it, and its long poll
        # reads again every 2 seconds.
        if _agent_via(user) is None:
            out_run["results"] = await agent_results.results_of(db, run)
            # FORGE-4c-3: the card draws Cancel of a start from the ONE end rule.
            if run.status == "created":
                out_run["may_end"] = await may_end_run(db, run, user)
                # Task 7383: the words of the card and the refusal of Cancel
                # come from the same test.
                out_run["agent_has_it"] = not _start_is_free(run)
                await _mark_refused(db, run, out_run)
        from gateway.routes.projects import agent_reach

        await agent_reach.decorate(db, user, [run], [out_run])
        return out_run, [_activity_out(r) for r in rows], final


@router.get("/agent-runs/{run_id}", dependencies=_ENABLED)
async def get_agent_run(
    run_id: str,
    after: int | None = Query(None, ge=0),
    wait_s: int = Query(0, ge=0, le=MAX_WAIT_S),
    order: RunOrder = Query("oldest"),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The run and its activities after the cursor ``after`` (a ``seq``).

    With ``wait_s``, the answer waits until a new activity arrives, for at
    most that many seconds. The gateway reads again every 2 seconds, and NO
    session is open while it sleeps (EA12-4, fence R11).

    SW-125 (FM 11). ``order=newest`` gives the newest page after ``after``,
    newest first, so one read holds the newest answer. ``cursor`` is the
    highest seq of the page in both orders. The default order is unchanged.
    Fence: ``tests/unit/test_agent_run_newest_r8.py``.
    """
    run_id = _parse_uuid(run_id, "Agent run")
    deadline = time.monotonic() + wait_s
    while True:
        run, activities, final = await _read_run(user, run_id, after, order, deadline)
        if final:
            break
        await _sleep(max(0.0, min(POLL_S, deadline - time.monotonic())))
    cursor = max((a["seq"] for a in activities), default=after)
    return {"run": run, "activities": activities, "cursor": cursor}


#: FORGE-W8. The one write of ``pm_agent_run_seen`` (migration 763). ONE
#: statement reads the run under the tenant session (FORCE RLS on both tables)
#: and stores its ``ended_at`` as ``seen_at``. So the mark hides exactly the
#: end that the caller's read saw, and never an end that commits later. An
#: open run (``ended_at`` NULL) gets no row. A second mark updates only the
#: caller's own row, through the key (org, run, member), to the end it read.
#: The org of a new row comes from the DEFAULT, the bound tenant, and the run
#: must be of the same org (the org arm, and the same-org guard of 491).
_MARK_SEEN_SQL = (
    "INSERT INTO pm_agent_run_seen (run_id, member_email, seen_at)"
    " SELECT r.id, :me, r.ended_at FROM pm_agent_runs r"
    " WHERE r.id = CAST(:rid AS uuid) AND r.task_id IS NOT NULL"
    f"   AND r.organization_id = {BOUND_ORG_SQL}"
    "   AND r.ended_at IS NOT NULL"
    " ON CONFLICT ON CONSTRAINT pm_agent_run_seen_one"
    " DO UPDATE SET seen_at = EXCLUDED.seen_at"
    " RETURNING seen_at"
)


@router.post("/agent-runs/{run_id}/seen", dependencies=_ENABLED)
async def mark_agent_run_seen(
    run_id: str, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The caller saw the result of this run (FORGE-W8, ``metorite_forge.md``
    §11.6a). The board card then stops saying Ready for this caller only.

    * Dark: ``AGENT_READY_ORGS`` (:func:`agent_ready_allowed`) must hold the
      org, or the route answers 404 before any read, as the other dark routes
      of this module do.
    * A person only. A signed agent gets 403, because the mark says that a
      person looked.
    * A run that does not exist and a run whose task the caller cannot see
      get the same 404 (:func:`_load_visible_run`).
    * The address is the signed session's, in lower case. No body, query or
      header value names the member (R5).
    * The mark stores the ``ended_at`` that it read, so it hides that end
      only, and the run reads Ready again when it ends again. A second mark
      updates the caller's own row only, and the table keeps one row.
    * An open run gets no row. The answer is still 200, with ``seen: false``.
      For an ended run the answer is ``{run_id, seen: true}``.
    """
    if not agent_ready_allowed(getattr(user, "organization_id", None)):
        raise HTTPException(status_code=404, detail="Not Found")
    run_id = _parse_uuid(run_id, "Agent run")
    if _agent_via(user) is not None:
        raise HTTPException(status_code=403, detail="Only a member marks a run seen.")
    me = _member(user)
    async with _tenant_session() as db:
        await _load_visible_run(db, user, run_id)
        stored = (await db.execute(
            text(_MARK_SEEN_SQL), {"rid": run_id, "me": me})).fetchone()
    return {"run_id": run_id, "seen": stored is not None}


@router.post("/agent-runs/{run_id}/activities", status_code=201, dependencies=_ENABLED)
async def post_agent_activity(
    run_id: str, payload: ActivityIn, response: Response,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Write one activity. 201 with the new row, or 200 with the row that
    already holds this ``idempotency_key`` (R5). EA-18a: a person's answer to
    an open question needs :func:`may_answer_run`, or it gets 403."""
    run_id = _parse_uuid(run_id, "Agent run")
    _require_write_scope(user)
    agent = _agent_via(user) is not None
    _validate(payload, agent=agent)
    if payload.attachment_ids is not None and not agent_oauth.image_upload_allowed(
            getattr(user, "organization_id", None)):
        # CIV-14b: dark until `mcp_image_upload_orgs` names the org.
        raise HTTPException(status_code=422, detail={
            "error": agent_oauth.IMAGE_UPLOAD_OFF,
            "message": "Images on an activity are off for this organization.",
        })
    async with _tenant_session() as db:
        await _load_visible_run(db, user, run_id)
        run = await _lock_run(db, run_id)
        if not agent:
            await _refuse_an_outside_answer(db, run, user, payload)
        else:
            # FORGE-12 (§9 rule B4): an agent writes on the run of a task with
            # an open fix order only from the pinned box connection. A run
            # that the seat holds with no session reaches this route without
            # the gate, so the route checks it too (:func:`check_fix_run`).
            await check_fix_run(db, run, user)
        written = await _write_activity(
            db, run, user, kind=payload.type, key=payload.idempotency_key,
            body=_clean_body(payload.body), options=payload.options,
            allow_multiple=bool(payload.allow_multiple), selected=payload.selected,
            action=payload.action, parameters=payload.parameters, signal=payload.signal,
            waiting=payload.waiting,
            attachment_ids=([str(a) for a in payload.attachment_ids]
                            if payload.attachment_ids is not None else None),
            ask_for=payload.ask_for, giver_only=payload.giver_only,
            also_for=payload.also_for,
        )
        if not written.created:
            response.status_code = 200
        # SW-64. A thought of the run's own agent that names a notice reads
        # it, before the notices of this answer are read.
        from gateway.routes.projects import agent_notices

        await agent_notices.mark_read(db, run, user, payload.type, payload.body)
        moved = await _load_run(db, run_id)
        out_run = (await _runs_out(db, [moved]))[0]
        out_activity = _activity_out(written.activity)
        # Task 5270: after the write, because the audience reads the question.
        # A replay reads the state of now, not of the write, so it gets none.
        for_me = (await no_decider_audience(db, run, payload)
                  if written.created else None)
        # SW-64. The unread notices ride the answer of the run's own agent.
        notices = await agent_notices.notices_of_run(db, user, moved)
    if written.commented:
        await emit("pm.task.comment_added", {"task_id": out_run["task_id"]})
    # AP-BUG-3: an answer closed the question, so its bell rows are read.
    await _bump_cleared(user, written.cleared)
    # SW-64: the key `notices` (agent_notices.NOTICES_KEY) is absent while
    # the flag is off, and for a caller who is not the run's own agent.
    return {"activity": out_activity, "run": out_run, "created": written.created,
            FOR_ME_KEY: for_me, **({"notices": notices} if notices is not None else {})}


async def _refuse_an_outside_answer(
    db: Any, run: Any, user: UserContext, payload: ActivityIn,
) -> None:
    """The write rule of D-EA-14 (spec §12.8), on a LOCKED run, so the status
    that it reads is the status that the write moves.

    It binds ONLY an answer: a person's ``prompt`` while the run is ``awaiting``
    on an open question that is not a typed archive request. D-EA-14 decided
    who may answer, and it decided nothing else. So a Stop, and a reply to a run
    that is not ``awaiting``, stay open to each member who sees the task
    (D-EA-10 point 1). The narrower archive rule stays in :func:`_answer`.

    The mark and the replay keep their order. A marked run still gets
    ``no_person_present`` first. A retry of a key that the run already holds
    returns its first row and writes nothing (R5).

    SW-121 (D249). :func:`answer_right` decides. With
    ``AGENT_ANSWER_ADDRESSEE_ORGS`` on, an addressed question takes the answer
    of its addressee only, and each other person gets 403
    ``answer_addressee_only`` (:func:`_addressee_only_refusal`).
    """
    if payload.type != "prompt" or payload.signal == "stop" or run.status != "awaiting":
        return
    if not agent_questions_allowed(getattr(user, "organization_id", None)):
        return
    run_id = str(run.id)
    _refuse_a_marked_prompt(payload.type, run_id)
    if await _existing_activity(db, run_id, payload.idempotency_key) is not None:
        return
    question = await _newest_open_question(db, run_id)
    if question is None or archive_request_of(question) is not None:
        return
    if await answer_right(db, run, question, user) is not None:
        return
    name = getattr(run, "member_name", None) or run.member_email
    # Task 5284: the one reader, so a person who took the question counts.
    named = addressee_of(question)
    if named is not None and answer_addressee_only(
            getattr(user, "organization_id", None)):
        # SW-121 rule 5: the rule table refuses with a code, and the text
        # names the addressee only. SW-121a: a stand-in that Q24h or a
        # `giver_only` mark stops gets its own code.
        raise await _answer_refusal(db, run, question, user)
    if named:
        # AP-16: the refusal names the person that the question is for.
        shown = (await db.execute(text(_DISPLAY_NAME_SQL), {"e": named})).scalar()
        raise HTTPException(status_code=403, detail=ANSWER_REFUSED_FOR.format(
            named=shown or named, name=name))
    raise HTTPException(status_code=403, detail=ANSWER_REFUSED.format(name=name))


#: AP-16. The display name of one address, as the pill row reads
#: ``member_name`` (``filters.agent_state_sql``).
_DISPLAY_NAME_SQL = (
    "SELECT u.display_name FROM app_user u WHERE lower(u.email) = lower(:e) LIMIT 1"
)


async def _addressee_only_refusal(db: Any, question: Any) -> HTTPException:
    """SW-121 rule 5. The 403 ``answer_addressee_only`` of an addressed
    *question*, in the shape of :func:`_refusal`, with the display name of the
    addressee."""
    named = addressee_of(question) or ""
    shown = (await db.execute(text(_DISPLAY_NAME_SQL), {"e": named})).scalar()
    return _refusal(403, ANSWER_ADDRESSEE_ONLY,
                    ANSWER_ADDRESSEE_ONLY_TEXT.format(named=shown or named))


#: The statuses that a finish leaves: ``completed``, or ``stopped`` when a
#: Stop waited (EA12-5). A second finish with no summary returns the run.
_FINISHED: frozenset[str] = frozenset({"completed", "stopped"})


@router.post("/agent-runs/{run_id}/finish", dependencies=_ENABLED)
async def finish_agent_run(
    run_id: str, payload: FinishIn, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The agent finishes its run: ``completed``, with an optional final
    ``response``. A Stop wins: on a ``stopping`` run this gives ``stopped``.
    A person cannot finish a run. They press Stop. SW-118: ``handoff.to``
    names who takes the work. :func:`handoff_to_of` checks it after the replay
    check and before any write, and a refused taker is 422 with nothing
    written.

    Task 5019: an agent whose own connection is revoked or expired gets the
    401 of branch 0 before any write, and the run stays as it was."""
    run_id = _parse_uuid(run_id, "Agent run")
    _require_write_scope(user)
    if _agent_via(user) is None:
        raise HTTPException(status_code=403, detail="Only the agent finishes its run.")
    summary = _clean_body(payload.summary)
    handoff = _handoff_of(payload.handoff)
    written: _Written | None = None
    cleared: list[str] = []
    async with _tenant_session() as db:
        await _load_visible_run(db, user, run_id)
        run = await _lock_run(db, run_id)
        # Task 5019: before the replay and before any write.
        await _refuse_dead_connection(db, _agent_connection(user))
        await check_fix_run(db, run, user)  # FORGE-12 (§9 rule B4)
        replay = await _existing_activity(db, run_id, payload.idempotency_key)
        if replay is not None:
            out_run = (await _runs_out(db, [run]))[0]
            return {"run": out_run, "activity": _activity_out(replay)}
        if run.member_email != _member(user):
            raise HTTPException(status_code=403, detail="This agent run belongs to another member.")
        if handoff is not None and payload.handoff is not None and payload.handoff.to is not None:
            # SW-118. The taker is checked before any write, so a refused
            # `to` is a 422 and the finish does not happen.
            handoff["to"] = await handoff_to_of(db, run, payload.handoff.to)
        # SW-24. A note with no summary is its own summary, so the finish still
        # writes the one `response` that moves the run.
        if handoff is not None and not summary:
            summary = _handoff_body(handoff)
        note = {"handoff": handoff} if handoff is not None else None
        if not summary and run.status in _FINISHED:
            # A retry of a finish with no summary. That finish wrote no
            # activity, so no key finds it. The run is the result, as the
            # edge's `finish_agent_run` reads it. H-409 fix round 2: on a run
            # that a task close ended, the finish spends the marker of the
            # close, so a later put-back never reopens a finished run.
            await _spend_marker_on_finish(db, run, user)
            return {"run": (await _runs_out(db, [run]))[0], "activity": None}
        if summary and run.status == "completed" and await _server_closed(db, run_id):
            # SW-10a fix round. The server closed this run (an approved
            # archive, or a closed task), and its agent now finishes with a
            # summary. Before, that answered 409 and the summary was lost.
            # The summary is kept as a `response`, and the run stays closed.
            written = await _write_activity(
                db, run, user, kind="response", key=payload.idempotency_key, body=summary,
                event="late_summary", extra=note,
            )
        elif summary:
            # The response and the finish are ONE move: the response is
            # written under the event `agent_finish`, so it sets `completed`
            # (or `stopped`, when a Stop waits) itself.
            written = await _write_activity(
                db, run, user, kind="response", key=payload.idempotency_key, body=summary,
                event="agent_finish", extra=note,
            )
        else:
            new_status = transition(run.status, "agent_finish")
            cleared = await _move_run(db, run, new_status, ts=await _clock(db), user=user,
                                      via=_agent_via(user))
        out_run = (await _runs_out(db, [await _load_run(db, run_id)]))[0]
        out_activity = _activity_out(written.activity) if written is not None else None
    if written is not None and written.commented:
        await emit("pm.task.comment_added", {"task_id": out_run["task_id"]})
    # AP-BUG-3: a finish of an awaiting run closes its question.
    await _bump_cleared(user, written.cleared if written is not None else cleared)
    return {"run": out_run, "activity": out_activity}


# ── Release (WS-55 EA-14a) ──────────────────────────────────────────────────

#: The permission that makes a member an org admin for a release (and for
#: Resume, and for ``can_act`` of Needs attention). H-409 item 2 (task 748):
#: the owner decided Q5 of ``agent_coordination.md`` §8 on 2026-11-06 (task
#: 1874). Ending another member's run is a write, so a read permission
#: (``admin:members:read``, which the ``manager`` role holds) does not give
#: it. The Release button of the run panel reads the same slug
#: (``agentRuns.ts`` ``RELEASE_ADMIN_PERMISSION``), so the two cannot
#: disagree. Fence: ``test_agent_run_task_close_r8.py``.
RELEASE_ADMIN_PERMISSION = "admin:members:manage"


def person_may_end_sql(run: str) -> str:
    """Who may END a run, for a PERSON, in SQL over the run alias *run*
    (EA-14a): the run's member, or an assignee of its task. It binds ``:me``,
    the caller's address in lower case. An org admin may too, and
    :func:`may_end_run` adds that half from the context.

    SW-48 (``agent_coordination.md`` §3.10.2, Q9): a lead of the project of
    the run's task, or of any ancestor project, may end the run too. The walk
    is ``authority.LED_SUBTREE_SQL``, embedded and not copied. It binds the
    same ``:me``. The arm binds ``:lead_runs``, the answer of
    ``filters.app_lead_runs_allowed`` for the session's org. Off, the arm is
    false and the rule is EA-14a's exactly. The lead gains Release and Resume
    only. The answer set (:func:`person_may_answer_sql`) does not read this
    text.

    ONE text. The release route and the resume route read it through
    :func:`may_end_run`. Needs attention (``needs_attention.py``, WS-55 SW-11a,
    spec §12.7) reads it for ``can_act`` on each row, so the list never
    offers a button that the route refuses. Each reader binds ``:lead_runs``
    with :func:`lead_runs_param`. ``record_outside_decision`` and
    ``set_run_plan`` call :func:`may_end_run` for a signed agent only, so this
    text never decides them.
    """
    return (
        f"({run}.member_email = :me OR EXISTS (SELECT 1 FROM pm_task_assignees ra"
        f" WHERE ra.task_id = {run}.task_id AND lower(ra.assignee) = :me)"
        f" OR (CAST(:lead_runs AS boolean) AND EXISTS (SELECT 1 FROM pm_tasks lt"
        f" WHERE lt.id = {run}.task_id AND lt.project_id IN ({LED_SUBTREE_SQL}))))"
    )


def lead_runs_param(user: UserContext) -> bool:
    """The value of ``:lead_runs`` in :func:`person_may_end_sql` for *user*:
    ``APP_LEAD_RUNS_ORGS`` on for the session's org (SW-48). The org comes
    from the session, never from the request (R5)."""
    return app_lead_runs_allowed(getattr(user, "organization_id", None))


async def may_end_run(db: Any, run: Any, user: UserContext) -> bool:
    """True when *user* may end *run*: a release (EA-14a) or a resume
    (SW-11a).

    * An agent ends its OWN run only: the same member and the same stamp.
    * A person ends a run when they are its member, an assignee of its task,
      or, with ``APP_LEAD_RUNS_ORGS`` on, a lead of its task's project or an
      ancestor (:func:`person_may_end_sql`), or hold
      :data:`RELEASE_ADMIN_PERMISSION`.
    """
    via = _agent_via(user)
    me = _member(user)
    if via is not None:
        return run.member_email == me and run.client_via == via
    if user.has_permission(RELEASE_ADMIN_PERMISSION):
        return True
    held = (await db.execute(
        text(f"SELECT {person_may_end_sql('r')} FROM pm_agent_runs r"
             " WHERE r.id = CAST(:rid AS uuid) AND r.task_id IS NOT NULL"),
        {"rid": str(run.id), "me": me, "lead_runs": lead_runs_param(user)},
    )).scalar()
    return bool(held)


# ── Who may answer (WS-55 EA-18a, D-EA-14, spec §12.8) ──────────────────────

#: The organization roles that may answer any question the reader can see, and
#: that read the "Everyone" tab. A role, and not a permission (D-EA-14). The
#: owner decided in Q5 that a read permission does not END the run of another
#: member (H-409 item 2, :data:`RELEASE_ADMIN_PERMISSION`). An answer is no
#: end. "Manager" is this role, not the manager of a space.
ANSWER_REVIEW_ROLES: frozenset[str] = frozenset({"owner", "admin", "manager"})

#: The 403 of an answer from a person outside the set. It says who may answer
#: and what the person can do next. A comment stays open to them.
ANSWER_REFUSED = (
    "Only {name}, the creator of the task, its assignees, or an owner, admin or "
    "manager can answer this question. Ask one of them, or open the task and add "
    "a comment."
)

#: AP-16 (D239). The 403 of an answer to a question that names a person
#: (``content.for``). It names that person first. With no ``for``, the
#: refusal is :data:`ANSWER_REFUSED`, as it was.
ANSWER_REFUSED_FOR = (
    "Only {named}, whom the agent asked, {name}, the creator of the task, its "
    "assignees, or an owner, admin or manager can answer this question. Ask one "
    "of them, or open the task and add a comment."
)


def asked_you_sql(run_id: str, *, me: str = "me", also_for: bool = False) -> str:
    """AP-16 (D239). True when the NEWEST open elicitation of the run whose id
    is the SQL expression *run_id* names the reader in ``content.for``. The
    newest open elicitation is the one that :func:`answerable_question_sql`
    reads. It binds ``:me``, or the name in *me*. ``ask_for_of`` writes the
    address in lower case, and the test folds it again.

    SW-121f. With *also_for* true, the second named person counts too
    (:func:`filters.ask_for_is_sql`). Only :func:`question_reason_sql` passes
    it, so ``why`` of For me reads ``asked_you`` for both people, and the
    answer set stays as on ``main``."""
    return newest_question_is_sql(run_id, ask_for_is_sql('fn', f':{me}', also_for=also_for))


def newest_question_is_sql(run_id: str, test: str) -> str:
    """True when the NEWEST open elicitation of the run whose id is the SQL
    expression *run_id* passes *test*, an SQL boolean over the alias ``fn``
    (``id``, ``run_id`` and ``content``). The newest open elicitation is the
    one that :func:`answerable_question_sql` reads. :func:`asked_you_sql` and
    :func:`answer_right_sql` read it (SW-121e)."""
    return (
        "EXISTS (SELECT 1 FROM (SELECT fq.id, fq.run_id, fq.content"
        "   FROM pm_agent_run_activities fq"
        f"  WHERE fq.run_id = {run_id} AND fq.type = 'elicitation'"
        "    AND NOT EXISTS (SELECT 1 FROM pm_agent_run_activities fp"
        "                     WHERE fp.run_id = fq.run_id AND fp.in_reply_to = fq.id)"
        "  ORDER BY fq.seq DESC LIMIT 1) fn"
        f" WHERE {test})"
    )


@dataclass(frozen=True)
class ReaderRule:
    """SW-121e (spec §5.13.8, Q24d). How a reader text applies the rule of
    :func:`answer_right`. The caller builds it from the flags of the org, never
    from request input (R5).

    * ``addressee_only``: :func:`filters.answer_addressee_only` of the org.
      False gives the text of ``main``, byte for byte.
    * ``stand_ins``: :func:`filters.answer_stand_ins_on` of the org.
    * ``stand_in_role``: an SQL boolean, the role test of a stand-in. A reader
      with a session passes ``TRUE`` or ``FALSE`` from
      :func:`holds_stand_in_role`. A bell recipient has no session, so the
      bell passes :func:`ranked_sql` (the database).
    * ``also_for``: the second named person counts. True for For me and
      Waiting on me. The bell passes false (D249: the bell follows ``for``).
    """

    addressee_only: bool = False
    stand_ins: bool = False
    stand_in_role: str = "FALSE"
    also_for: bool = True


#: SW-121e. The rule of ``main``: each reader text as it was.
MAIN_READ = ReaderRule()


def reader_rule(organization_id: str | None, *, stand_in_role: str = "FALSE",
                also_for: bool = True) -> ReaderRule:
    """SW-121e. The :class:`ReaderRule` of the org *organization_id* (from the
    session or the run's row, R5). With ``AGENT_ANSWER_ADDRESSEE_ORGS`` off it
    is :data:`MAIN_READ`."""
    if not answer_addressee_only(organization_id):
        return MAIN_READ
    stand_ins = answer_stand_ins_on(organization_id)
    return ReaderRule(addressee_only=True, stand_ins=stand_ins,
                      stand_in_role=stand_in_role if stand_ins else "FALSE",
                      also_for=also_for)


def session_reader_rule(user: UserContext) -> ReaderRule:
    """SW-121e. The :class:`ReaderRule` of a reader with a session: For me,
    ``can_answer`` and Waiting on me. The role comes from the session
    (:func:`holds_stand_in_role`), as :func:`_stand_in_test` reads it."""
    return reader_rule(getattr(user, "organization_id", None),
                       stand_in_role="TRUE" if holds_stand_in_role(user) else "FALSE")


def answer_reason_sql(run: str, *, me: str = "me", run_id: str | None = None,
                      also_for: bool = False) -> str:
    """Why a person sees the question of the run alias *run*: ``asked_you``,
    ``created``, ``assigned`` or ``my_agent``, the first true test in that
    order, or NULL.

    ONE text with :func:`person_may_answer_sql`, so ``why`` and the answer set
    cannot disagree. It binds ``:me``, or the name in *me*, to the caller's
    address in lower case. Each address test compares with ``lower()``, because
    ``created_by`` holds the actor as written. The role test is not here, and it
    never goes into this text (:func:`holds_answer_role`).

    AP-16 (D239). ``asked_you`` comes first: the agent named the reader in
    ``for`` of the open question (:func:`asked_you_sql`). The named person is
    the one that the decision belongs to, so that reason is the truest one,
    also when the person created the task. *run_id* is the SQL expression of
    the run id, ``<run>.id`` when it is not given. The pill row of
    ``filters.agent_focus_clause`` names it ``run_id``.

    SW-121f. *also_for* is as :func:`asked_you_sql` takes it. The answer set
    (:func:`person_may_answer_sql`) and the right of :func:`_answer_right_of`
    keep it false.
    """
    rid = run_id if run_id is not None else f"{run}.id"
    return (
        "(CASE"
        f" WHEN {asked_you_sql(rid, me=me, also_for=also_for)} THEN 'asked_you'"
        " WHEN EXISTS (SELECT 1 FROM pm_tasks qt"
        f" WHERE qt.id = {run}.task_id AND lower(qt.created_by) = :{me}) THEN 'created'"
        " WHEN EXISTS (SELECT 1 FROM pm_task_assignees qa"
        f" WHERE qa.task_id = {run}.task_id AND lower(qa.assignee) = :{me}) THEN 'assigned'"
        f" WHEN lower({run}.member_email) = :{me} THEN 'my_agent'"
        " END)"
    )


def answerable_question_sql(run_id: str) -> str:
    """The run whose id is the SQL expression *run_id* waits on a question that
    a person answers through the generic route. Its NEWEST open elicitation, as
    :data:`_OPEN_ELICITATIONS_SQL` picks it, is not a typed archive request.

    The SQL twin of ``archive_request_of(question) is None``. Only the run's
    member answers a typed request, through ``archive-approval``. So
    :func:`listed_question_sql` shows a typed request to that member only.
    """
    return (
        "EXISTS (SELECT 1 FROM (SELECT oq.content_metadata"
        "   FROM pm_agent_run_activities oq"
        f"  WHERE oq.run_id = {run_id} AND oq.type = 'elicitation'"
        "    AND NOT EXISTS (SELECT 1 FROM pm_agent_run_activities op"
        "                     WHERE op.run_id = oq.run_id AND op.in_reply_to = oq.id)"
        "  ORDER BY oq.seq DESC LIMIT 1) nq"
        " WHERE coalesce(nq.content_metadata -> 'request' ->> 'kind', '')"
        f" <> '{ARCHIVE_REQUEST_KIND}')"
    )


def listed_question_sql(run: str, *, me: str = "me") -> str:
    """ONE text of "the list shows the question of the run alias *run* to the
    reader" (WS-55 EA-18a fix rounds 1 and 2, spec §12.8). It binds ``:me``,
    or the name in *me*, to the reader's address in lower case.

    * A question on a closed task shows to nobody.
    * A typed archive request shows to the run's member only, because only
      that member approves it (§12.1). Every other reader, the creator, an
      assignee and an owner, admin or manager too, does not see it.
    * Any other open question shows by the answer set of the caller.

    ``agent_questions.questions_sql`` and the flag-on branch of
    ``filters.agent_focus_clause("waiting")`` both read it, so "For me" and
    "Waiting on me" count the same questions.
    """
    return (
        f"(NOT {task_closed_sql(run)}"
        f" AND ({answerable_question_sql(f'{run}.id')}"
        f" OR lower({run}.member_email) = :{me}))"
    )


def question_reason_sql(run: str, *, me: str = "me", rule: ReaderRule = MAIN_READ) -> str:
    """``why`` of a row of the list, over the run alias *run* (spec §12.8,
    EA-18a fix round 4). It binds ``:me``, or the name in *me*.

    For a typed archive request, the reason is always ``my_agent``. Only the
    run's member answers it, so "Your agent asked" is the true reason, also
    when that member created the task or is an assignee. Any other question
    takes :func:`answer_reason_sql`, in the order created, assigned, own agent.
    The answer set does not change: the member is in it in each case.

    SW-121f (task 5042). The second named person (``content.also_for``)
    reads ``asked_you`` here, so For me lists the question for both people.
    The answer set does not read it: with ``AGENT_ANSWER_ADDRESSEE_ORGS``
    off, that person answers only by the rule of ``main``.

    SW-121e. *rule* is the :class:`ReaderRule` of the reader. With the flag
    on, an addressed question reads ``asked_you`` or ``stand_in`` for the
    people whom :func:`answer_right` names, and NULL for each other person
    (:func:`answer_right_sql`).
    """
    return (
        f"(CASE WHEN NOT {answerable_question_sql(f'{run}.id')}"
        f" AND lower({run}.member_email) = :{me} THEN 'my_agent'"
        f" ELSE {answer_right_sql(run, me=me, also_for=True, rule=rule)} END)"
    )


def waits_on_sql(run: str, *, me: str = "me", rule: ReaderRule = MAIN_READ) -> str:
    """SW-122 (``agent_coordination.md`` §5.13.6). ONE text of "For me of the
    person lists the run alias *run*". It binds ``:me``, or the name in *me*,
    to the address of that person in lower case.

    The run is a task run in ``awaiting``. It has an open question
    (:func:`open_question_sql`). The list shows that question to the person
    (:func:`listed_question_sql`), and the person has a reason
    (:func:`question_reason_sql`). The role test is not here: For me is the
    "mine" list, and a role does not put a question in it.

    ``agent_questions.questions_sql`` reads it for For me, and
    ``list_my_agent_runs`` reads it for ``waiting_on``. So the two reads cannot
    drift. Neither read checks task visibility here. Each caller adds its own
    ``task_visibility_clause``. Fence: ``tests/unit/test_waiting_on_r8.py``.

    SW-121e. *rule* is the :class:`ReaderRule` of the reader, as
    :func:`question_reason_sql` takes it.
    """
    return (
        f"({run}.task_id IS NOT NULL AND {run}.status = 'awaiting'"
        f" AND {open_question_sql(f'{run}.id')}"
        f" AND {listed_question_sql(run, me=me)}"
        f" AND {question_reason_sql(run, me=me, rule=rule)} IS NOT NULL)"
    )


def answer_right_sql(run: str, *, me: str = "me", run_id: str | None = None,
                     also_for: bool = False, rule: ReaderRule = MAIN_READ) -> str:
    """SW-121e (spec §5.13.8, Q24d). The reader twin of :func:`answer_right`
    for the address ``:<me>`` over the run alias *run*: the reason that names
    the reader, or NULL with no right. *run_id* and *also_for* are as
    :func:`answer_reason_sql` takes them.

    * *rule* off (:data:`MAIN_READ`): the text of :func:`answer_reason_sql`,
      byte for byte, as on ``main``.
    * *rule* on, and the newest open question names a person: ``asked_you``
      for the addressee, and for the person in ``also_for`` when
      ``rule.also_for`` is true. ``stand_in`` for an active stand-in of the
      addressee, with ``rule.stand_ins`` on. The member, the creator, an
      assignee and the role arm give nothing here.
    * *rule* on, and the question names nobody: the text of ``main``.

    The stand-in arm holds the four tests of :func:`_stand_in_test`: an active
    record of the addressee (:func:`_active_stand_in_where`), the role
    (``rule.stand_in_role``), not the run's member (Q24h) and no
    ``giver_only`` mark. The fourth test of rule 2, that the stand-in can open
    the task, is the visibility of each reader. ``notify`` holds it for the
    bell. Fence: ``tests/unit/test_signal_matrix_r8.py`` (the parity test).
    """
    main = answer_reason_sql(run, me=me, run_id=run_id, also_for=also_for)
    if not rule.addressee_only:
        return main
    rid = run_id if run_id is not None else f"{run}.id"
    arms = f" WHEN {asked_you_sql(rid, me=me, also_for=rule.also_for)} THEN 'asked_you'"
    if rule.stand_ins:
        arms += f" WHEN {_stand_in_reader_sql(run, rid, me, rule.stand_in_role)} THEN 'stand_in'"
    addressed = newest_question_is_sql(rid, f"coalesce({addressee_sql('fn')}, '') <> ''")
    return f"(CASE WHEN {addressed} THEN (CASE{arms} END) ELSE {main} END)"




def _stand_in_reader_sql(run: str, rid: str, me: str, role: str) -> str:
    """SW-121e. The stand-in arm of :func:`answer_right_sql`: the four tests of
    :func:`_stand_in_test` over the newest open question (alias ``fn``) of the
    run whose id is *rid*. *role* is the SQL role test of the reader."""
    giver = addressee_sql("fn")
    test = (
        f"{role} AND lower({run}.member_email) <> :{me}"
        f" AND {giver} <> :{me} AND NOT {_giver_only_sql('fn')}"
        " AND EXISTS (SELECT 1 FROM pm_answer_stand_ins sis"
        f"{_active_stand_in_where(giver, f':{me}', 'sis')})"
    )
    return newest_question_is_sql(rid, test)


def person_may_answer_sql(run: str, *, me: str = "me", run_id: str | None = None,
                          rule: ReaderRule = MAIN_READ) -> str:
    """The three groups of D-EA-14: the creator of the task, an assignee, or
    the run's member, in SQL over the run alias *run*. AP-16 (D239) adds a
    fourth: the person that the open question names in ``for``. *run_id* is
    as :func:`answer_reason_sql` takes it.

    ONE text, as :func:`person_may_end_sql` set for Release. The list reads it
    for ``can_answer`` and for "For me" (``agent_questions.py``). The write
    route reads it through :func:`may_answer_run`. ``filters.agent_focus_clause``
    reads it for "Waiting on me". So the list never offers a button that the
    route refuses.

    SW-121e. It reads :func:`answer_right_sql`, the reader twin of
    :func:`answer_right`, under *rule*. With :data:`MAIN_READ` the text is the
    one of ``main``.
    """
    return f"({answer_right_sql(run, me=me, run_id=run_id, rule=rule)} IS NOT NULL)"


def holds_answer_role(user: UserContext) -> bool:
    """True for a PERSON with a role of :data:`ANSWER_REVIEW_ROLES`, from the
    session. The other half of the answer set, and the gate of the "Everyone"
    tab. A signed agent holds no role here: a prompt is a person's word, and a
    connection does not carry its member's rank.
    """
    if getattr(user, "agent", None) is not None:
        return False
    return bool(user.roles & ANSWER_REVIEW_ROLES)


def holds_stand_in_role(user: UserContext) -> bool:
    """SW-121a, rule 2 test 2. True for a PERSON with a role of
    :data:`STAND_IN_ROLES`, from the session, as :func:`holds_answer_role`
    reads it. A stand-in who loses the role loses the right at once, with no
    write. A signed agent holds no role here."""
    if getattr(user, "agent", None) is not None:
        return False
    return bool(user.roles & STAND_IN_ROLES)


#: SW-121 (spec §5.13.8). The rights of :func:`answer_right`, by the reason
#: of :func:`answer_reason_sql` that gives them. ``stand_in`` is not a reason:
#: :func:`_stand_in_test` gives it (SW-121a).
ANSWER_RIGHT_OF_REASON: dict[str, str] = {
    "asked_you": "addressee", "created": "creator", "assigned": "assigned",
    "my_agent": "member",
}

#: SW-121. The rights that answer an addressed question while the flag binds.
ADDRESSEE_RIGHTS: frozenset[str] = frozenset(ANSWERER_STAMPS)

#: SW-121 rule 5. The code and the text of the 403 of the rule table. The
#: text names the addressee only, and never lists the stand-ins.
ANSWER_ADDRESSEE_ONLY = "answer_addressee_only"
#: Task 5284. :func:`addressee_of` tells a row with no ``addressee`` column
#: from a row whose column is NULL.
_NO_COLUMN = object()
ANSWER_ADDRESSEE_ONLY_TEXT = (
    "Only {named} can answer this question, or an admin that {named} chose. "
    "Add a comment on the task."
)

#: SW-121a (Q24h). The 403 of a stand-in who is the run's member. The run's
#: member asked through their own agent, so they may not also answer it for
#: the addressee.
ANSWER_OWN_RUN = "answer_own_run"
ANSWER_OWN_RUN_TEXT = (
    "You run this agent, so you cannot answer its question for {named}. "
    "Ask {named} to answer it."
)

#: SW-121a, the orchestrator reading of Q24c. The 403 of a stand-in on a
#: question that the asker marked ``giver_only`` (:data:`GIVER_ONLY_KINDS`).
ANSWER_GIVER_ONLY = "answer_giver_only"
ANSWER_GIVER_ONLY_TEXT = (
    "Only {named} can answer this question. It is about a flag flip, a "
    "production act, money or identity. Add a comment on the task."
)

_ACTIVE_STAND_IN_SQL = (
    "SELECT s.id FROM pm_answer_stand_ins s"
    + _active_stand_in_where(":giver", ":me")
    + " ORDER BY s.created_at DESC LIMIT 1"
)

#: SW-121e. The stand-ins of one giver, for the pool of the bell. The bell
#: then tests each one with :func:`answer_right_sql`, which decides.
_STAND_INS_OF_SQL = (
    "SELECT s.stand_in FROM pm_answer_stand_ins s"
    + _active_stand_in_where(":giver", None)
)


def addressee_of(question: Any) -> str | None:
    """SW-121. The address that the elicitation row *question* names in
    ``for`` (AP-16), in lower case, or ``None``. ``ask_for_of`` wrote it.

    Task 5284. A row read with :func:`question_cols` carries ``addressee``,
    the one text of :func:`filters.addressee_sql`: the newest ``addressed``
    row of a person who took the question wins over ``for``. Each read of a
    question that reaches this function selects that column."""
    if question is None:
        return None
    taken = getattr(question, "addressee", _NO_COLUMN)
    named = (taken if taken is not _NO_COLUMN
             else (from_jsonb(getattr(question, "content", None)) or {}).get(ASK_FOR_KEY))
    if not isinstance(named, str) or not named.strip():
        return None
    return named.strip().lower()


def also_for_named(question: Any) -> str | None:
    """SW-121f. The address that the elicitation row *question* names in
    ``also_for``, in lower case, or ``None``. :func:`also_for_of` wrote it."""
    if question is None:
        return None
    named = (from_jsonb(getattr(question, "content", None)) or {}).get(ALSO_FOR_KEY)
    if not isinstance(named, str) or not named.strip():
        return None
    return named.strip().lower()


def _addressee_only_of(run: Any) -> bool:
    """SW-121. The flag for the org of the run's row (R5: never a request
    input). ``:addressee_only`` of :func:`filters.live_answer_sql` binds it."""
    return answer_addressee_only(str(getattr(run, "organization_id", "") or ""))


async def _answer_right_of(
    db: Any, run: Any, question: Any, me: str, *, role: bool, addressee_only: bool,
) -> str | None:
    """The core of :func:`answer_right` for the address *me* in lower case.
    *role* is the role test of the session (:func:`holds_answer_role`)."""
    named = addressee_of(question)
    if named is not None and named == me:
        # Rule 1: the addressee answers as the addressee, the run's member too.
        return "addressee"
    if named is not None and addressee_only and also_for_named(question) == me:
        # SW-121f (Q24g choice (d)): the second named person answers as the
        # addressee, with the flag on only. `also_for_of` kept the run's
        # member out of the key. With the flag off, the rule of main decides.
        return "addressee"
    if named is not None and addressee_only:
        # The rule table: only the addressee answers here. `answer_right`
        # adds a stand-in (SW-121a).
        return None
    reason = (await db.execute(
        text(f"SELECT {answer_reason_sql('r')} FROM pm_agent_runs r"
             " WHERE r.id = CAST(:rid AS uuid) AND r.task_id IS NOT NULL"),
        {"rid": str(run.id), "me": me},
    )).scalar()
    if reason is not None:
        return ANSWER_RIGHT_OF_REASON.get(str(reason))
    return "role" if role else None


async def _stand_in_test(
    db: Any, run: Any, question: Any, user: UserContext,
) -> tuple[str | None, str | None]:
    """SW-121a, rule 2. ``(record, block)`` for *user* as a stand-in of the
    addressee of *question*. *record* is the id of the active record, or
    ``None``. *block* is :data:`ANSWER_OWN_RUN` or :data:`ANSWER_GIVER_ONLY`
    when a record and the role exist but the answer is refused, else ``None``.

    The four tests: the record is active and its stand-in is an active member
    of the org (:data:`_ACTIVE_STAND_IN_SQL`), the
    session holds a stand-in role (:func:`holds_stand_in_role`), the stand-in
    can open the task (the caller passed ``_load_visible_run``), and the
    stand-in is not the run's member (Q24h). It acts only with
    :func:`filters.answer_stand_ins_on` for the org of the session (R5)."""
    named = addressee_of(question)
    if (named is None or _agent_via(user) is not None
            or not answer_stand_ins_on(getattr(user, "organization_id", None))
            or not holds_stand_in_role(user)):
        return None, None
    me = _member(user)
    if me == named:
        return None, None
    record = (await db.execute(text(_ACTIVE_STAND_IN_SQL), {"giver": named, "me": me})).scalar()
    if record is None:
        return None, None
    if me == str(run.member_email or "").strip().lower():
        return str(record), ANSWER_OWN_RUN
    content = from_jsonb(getattr(question, "content", None)) or {}
    if content.get(GIVER_ONLY_KEY):
        return str(record), ANSWER_GIVER_ONLY
    return str(record), None


async def _answer_refusal(
    db: Any, run: Any, question: Any, user: UserContext,
) -> HTTPException:
    """SW-121a. The 403 of a person with no right on the addressed
    *question*: :data:`ANSWER_OWN_RUN` or :data:`ANSWER_GIVER_ONLY` for a
    stand-in that one of those two tests stops, else the 403
    ``answer_addressee_only`` of rule 5. Each text names the addressee only,
    and never a stand-in."""
    _record, block = await _stand_in_test(db, run, question, user)
    if block is None:
        return await _addressee_only_refusal(db, question)
    named = addressee_of(question) or ""
    shown = (await db.execute(text(_DISPLAY_NAME_SQL), {"e": named})).scalar() or named
    if block == ANSWER_OWN_RUN:
        return _refusal(403, ANSWER_OWN_RUN, ANSWER_OWN_RUN_TEXT.format(named=shown))
    return _refusal(403, ANSWER_GIVER_ONLY, ANSWER_GIVER_ONLY_TEXT.format(named=shown))


async def answer_right(db: Any, run: Any, question: Any, user: UserContext) -> str | None:
    """SW-121 (spec §5.13.8, "The one answerer text" item 1). The right by
    which *user* answers the elicitation *question* of *run*: ``addressee``,
    ``stand_in``, ``member``, ``creator``, ``assigned``, ``role``, or ``None``
    with no right.

    * The addressee of *question* (``for``) answers as ``addressee`` in both
      states of the flag (rule 1).
    * With ``AGENT_ANSWER_ADDRESSEE_ORGS`` on (:func:`answer_addressee_only`),
      nobody else answers an addressed question, except a stand-in of the
      addressee that passes the four tests of :func:`_stand_in_test`, with
      ``AGENT_ANSWER_STAND_INS_ORGS`` on too (SW-121a).
    * Else the rule of D-EA-14 as on ``main``: the reason of
      :func:`answer_reason_sql` (the one text of For me), then the role test.

    The write rule (:func:`_refuse_an_outside_answer`) calls it under the lock
    of the run, the stamp of :func:`_write_activity` reads it, and
    :func:`may_answer_run` is its reader, so ``can_answer`` cannot drift from
    the route. An agent never answers. The caller has passed
    ``_load_visible_run``, so the reader sees the task (D87 rule 4).
    """
    if _agent_via(user) is not None:
        return None
    addressee_only = answer_addressee_only(getattr(user, "organization_id", None))
    right = await _answer_right_of(
        db, run, question, _member(user), role=holds_answer_role(user),
        addressee_only=addressee_only,
    )
    if right is not None or not addressee_only:
        return right
    record, block = await _stand_in_test(db, run, question, user)
    return "stand_in" if record is not None and block is None else None


async def may_answer_run(db: Any, run: Any, user: UserContext) -> bool:
    """True when *user* may answer the open question of *run* (D-EA-14 point
    2). SW-121: the reader of :func:`answer_right` over the newest open
    question. With the flag off, that is the role test or the one text of
    :func:`person_may_answer_sql`, as before.

    The caller has already passed ``_load_visible_run``, so the reader sees the
    task (D87 rule 4). An agent never answers.
    """
    if _agent_via(user) is not None:
        return False
    question = await _newest_open_question(db, str(run.id))
    return await answer_right(db, run, question, user) is not None


async def question_audience(db: Any, run: Any, pool: list[str | None]) -> list[str]:
    """SW-126 (``agent_coordination.md`` §5.13, FM 6). Who gets the bell of
    the open question of *run*, with ``AGENT_QUESTIONS_ORGS`` on: the run's
    member, and each address of *pool* that the answer set names.

    ONE text. Each address passes :func:`listed_question_sql` and
    :func:`person_may_answer_sql`, the texts that For me reads
    (``agent_questions.questions_sql``) and that the write route reads
    (:func:`may_answer_run`). *pool* only offers people. It never decides.
    The caller offers the assignees, the creator and the addressee: the
    people whom the answer set can name. The pool stays small, so the one
    SELECT has a few columns.
    The role half of the answer set (:func:`holds_answer_role`) gets no bell:
    an owner, admin or manager reads Everyone, and gets the bell only when
    the agent names them in ``for``.

    The question row must exist before the call, because the ``asked_you``
    arm reads the newest open question. ``notify`` still drops the actor and
    each person who cannot open the task. Fence:
    ``tests/unit/test_question_bell_audience_r8.py``.

    SW-121e (Q24d). With ``AGENT_ANSWER_ADDRESSEE_ORGS`` on for the run's org,
    the one text is :func:`answer_right_sql` under the rule of the org
    (:func:`reader_rule`). On an addressed question, the bell then reaches the
    addressee, and each active stand-in of the addressee with
    ``AGENT_ANSWER_STAND_INS_ORGS`` on too. The pool adds those stand-ins
    (:data:`_STAND_INS_OF_SQL`). A bell recipient has no session, so the role
    of a stand-in comes from the database (:func:`ranked_sql`). The run's
    member then keeps the bell only when the rule names them. The person in
    ``also_for`` gets no bell (D249). With the flag off, it is as on ``main``.
    """
    offered = sorted({str(a).strip().lower() for a in pool if a and str(a).strip()})
    keep: list[str] = [run.member_email]
    on = _addressee_only_of(run)
    if on:
        offered = await _with_stand_ins(db, run, offered)
    if not offered and not on:
        return keep
    binds: dict[str, Any] = {"rid": str(run.id)}
    cols = []
    if on:
        member_rule = _bell_rule(run, "cm")
        if member_rule.stand_ins:
            binds["stand_in_ranks"] = sorted(STAND_IN_ROLES)
        binds["cm"] = str(run.member_email or "").strip().lower()
        cols.append(f"{person_may_answer_sql('r', me='cm', rule=member_rule)} AS am")
    for i, address in enumerate(offered):
        binds[f"c{i}"] = address
        rule = _bell_rule(run, f"c{i}") if on else MAIN_READ
        cols.append(f"({listed_question_sql('r', me=f'c{i}')}"
                    f" AND {person_may_answer_sql('r', me=f'c{i}', rule=rule)}) AS a{i}")
    row = (await db.execute(
        text(f"SELECT {', '.join(cols)} FROM pm_agent_runs r"
             " WHERE r.id = CAST(:rid AS uuid) AND r.task_id IS NOT NULL"),
        binds,
    )).fetchone()
    if row is None:
        return keep
    if on and not row.am:
        keep = []
    return keep + [a for i, a in enumerate(offered) if getattr(row, f"a{i}")]


def _bell_rule(run: Any, me: str) -> ReaderRule:
    """SW-121e. The :class:`ReaderRule` of one bell recipient, bound as
    ``:<me>``: the flags of the run's org, the role from the database, and no
    ``also_for`` (D249)."""
    return reader_rule(str(getattr(run, "organization_id", "") or ""),
                       stand_in_role=ranked_sql(me=me, ranks="stand_in_ranks"),
                       also_for=False)


async def _with_stand_ins(db: Any, run: Any, offered: list[str]) -> list[str]:
    """SW-121e. *offered*, plus the active stand-ins of the addressee of the
    open question of *run*, with ``AGENT_ANSWER_STAND_INS_ORGS`` on for the
    run's org. The pool only offers: :func:`answer_right_sql` decides."""
    if not answer_stand_ins_on(str(getattr(run, "organization_id", "") or "")):
        return offered
    named = addressee_of(await _newest_open_question(db, str(run.id)))
    if named is None:
        return offered
    found = (await db.execute(text(_STAND_INS_OF_SQL), {"giver": named})).scalars().all()
    return sorted(set(offered) | {str(a).strip().lower() for a in found if a})


#: Task 5270. The key of the activity answer that names who sees a question
#: with no ``for`` in For me. ``ask_on_task`` turns it into its audience line.
FOR_ME_KEY = "for_me"


async def no_decider_audience(db: Any, run: Any, payload: ActivityIn) -> list[str] | None:
    """Task 5270. Who sees a question with no ``for`` in For me: the run's
    member, the creator and the assignees, as :func:`question_audience` reads
    them. The text is the one of the bell, so the line and For me cannot
    drift.

    ``None`` for each other write: an activity that is not a question, a
    question that names a person in ``for``, and an organization off
    ``AGENT_QUESTIONS_ORGS``, where For me is off. So a question with ``for``
    costs no query here. The question row must exist first, because
    :func:`question_audience` reads the open question.
    """
    if payload.type != "elicitation" or payload.ask_for is not None:
        return None
    if not agent_questions_allowed(getattr(run, "organization_id", None)):
        return None
    task_id = str(run.task_id)
    return await question_audience(db, run, [
        *await _task_assignees(db, task_id), await _task_creator(db, task_id)])


# ── Task 5284: a person takes a question that names nobody ("Send to me") ───

#: Task 5284. The codes of the refusals of a take. Each refusal writes nothing.
TAKE_NOT_OPEN = "question_not_open"
TAKE_HAS_DECIDER = "question_has_decider"
TAKE_REFUSED = "take_refused"

#: Task 5284. The one-line text of each refusal, for a person.
TAKE_NOT_OPEN_TEXT = "This question is not open now. Read the list again."
TAKE_TYPED_TEXT = "Only the member of the run decides this request."
TAKE_HAS_DECIDER_TEXT = "This question is already for {named}."
TAKE_REFUSED_TEXT = (
    "You cannot take this question. Only a person of the circle of the task,"
    " or an owner, admin or manager, can take it."
)
TAKE_AGENT_TEXT = "Only a person takes a question."

#: Task 5284. The line of the timeline. The display name of the person who
#: took the question goes in ``{name}``.
TAKEN_BODY = "{name} took this question"


def take_key(question_id: str, me: str) -> str:
    """Task 5284. The idempotency key of the take of *question_id* by the
    session member *me*. The server makes it, so a repeat by the same person
    finds the first row and writes no second one. A hash of the address keeps
    the key under the 128 characters of the CHECK of 267."""
    digest = hashlib.sha256(me.encode("utf-8")).hexdigest()[:24]
    return f"{ADDRESSED_TYPE}:{question_id}:{digest}"


async def _write_take(
    db: Any, run: Any, user: UserContext, question_id: str, key: str,
) -> _Written:
    """Task 5284. The checks and the row of a take, on a LOCKED run, inside
    the caller's transaction. Each refusal comes before the insert, so it
    writes no row, no comment and no bell.

    * The run waits (``awaiting``), and *question_id* is its newest open
      question (:func:`_newest_open_question`). Else 409 :data:`TAKE_NOT_OPEN`.
    * A typed request is the member's alone: 409 :data:`TAKE_NOT_OPEN`.
    * The question names nobody, by the one reader :func:`addressee_of`: no
      ``for`` and no earlier take. Else 409 :data:`TAKE_HAS_DECIDER`.
    * The session member passes :func:`ask_for_of`, the one circle check of
      AP-16 (D239). Else 403 :data:`TAKE_REFUSED`.

    The row is of the type ``addressed``. Its ``for`` is the session member,
    never a request field (R5). It does not move the run: no
    :func:`transition`, no :func:`_move_run`, and no change to
    ``last_activity_at``. Its timeline comment sends no bell
    (``quiet``): the person took the question, so the person needs no bell.
    """
    run_id = str(run.id)
    me = _member(user)
    question = (await _newest_open_question(db, run_id)
                if run.status == "awaiting" else None)
    if question is None or str(question.id) != question_id:
        raise _refusal(409, TAKE_NOT_OPEN, TAKE_NOT_OPEN_TEXT)
    if typed_question(question):
        raise _refusal(409, TAKE_NOT_OPEN, TAKE_TYPED_TEXT)
    named = addressee_of(question)
    if named is not None:
        shown = (await db.execute(text(_DISPLAY_NAME_SQL), {"e": named})).scalar()
        raise _refusal(409, TAKE_HAS_DECIDER, TAKE_HAS_DECIDER_TEXT.format(
            named="you" if named == me else (shown or "a member")))
    try:
        address = await ask_for_of(db, run, me)
    except HTTPException as exc:
        if exc.status_code == 422:
            raise _refusal(403, TAKE_REFUSED, TAKE_REFUSED_TEXT) from exc
        raise
    if address is None:
        raise _refusal(403, TAKE_REFUSED, TAKE_REFUSED_TEXT)
    body = TAKEN_BODY.format(name=await _member_name(db, address))
    content: dict[str, Any] = {"body": body, ASK_FOR_KEY: address, "question": question_id}
    made = (await db.execute(
        text(
            "INSERT INTO pm_agent_run_activities "
            "(run_id, task_id, type, content, ephemeral, actor, actor_via, idempotency_key) "
            "VALUES (CAST(:rid AS uuid), CAST(:tid AS uuid), :type, CAST(:content AS jsonb), "
            "        false, :actor, NULL, :key) "
            "ON CONFLICT DO NOTHING RETURNING *"
        ),
        {"rid": run_id, "tid": str(run.task_id), "type": ADDRESSED_TYPE,
         "content": _jsonb(content), "actor": me, "key": key},
    )).fetchone()
    if made is None:  # the same key, written between the check and the insert
        again = await _existing_activity(db, run_id, key)
        if again is None:
            raise HTTPException(status_code=409, detail="Send it again.")
        return _Written(again, False, False)
    made = await _comment(db, run, made, author=me, via=None, text_=body,
                          question=False, quiet=True)
    return _Written(made, True, True)


@router.post("/agent-runs/{run_id}/questions/{question_id}/take", status_code=201,
             dependencies=_ENABLED)
async def take_agent_question(
    run_id: str, question_id: str, response: Response,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Task 5284 ("Send to me", AP-16, ``waiting_on_me.md``). The session
    member takes an open question that names nobody. 201 with the new
    ``addressed`` row, or 200 with the first row on a repeat by the same
    person (R5). The question then shows in that person's For me, with the
    reason ``asked_you``, because each reader of "the person a question is
    for" reads :func:`filters.addressee_sql`.

    Dark with the Questions list: 404 while ``AGENT_QUESTIONS_ORGS`` does not
    hold the session's org, and while ``agent_runs_enabled`` is off. The
    request has no body: the person is the session member, never input.
    An agent caller gets 403. :func:`_write_take` holds the other refusals.
    """
    run_id = _parse_uuid(run_id, "Agent run")
    question_id = _parse_uuid(question_id, "Question")
    if not agent_questions_allowed(getattr(user, "organization_id", None)):
        raise HTTPException(status_code=404, detail="Not Found")
    if _agent_via(user) is not None:
        raise _refusal(403, TAKE_REFUSED, TAKE_AGENT_TEXT)
    key = take_key(question_id, _member(user))
    async with _tenant_session() as db:
        await _load_visible_run(db, user, run_id)
        run = await _lock_run(db, run_id)
        found = await _existing_activity(db, run_id, key)
        written = (_Written(found, False, False) if found is not None
                   else await _write_take(db, run, user, question_id, key))
        out_run = (await _runs_out(db, [await _load_run(db, run_id)]))[0]
        out_activity = _activity_out(written.activity)
    # No `pm.task.comment_added`, as Resume: the line says that a person took
    # the question, and a workflow that fires on a comment must not run on it.
    if not written.created:
        response.status_code = 200
    return {"activity": out_activity, "run": out_run, "created": written.created}


# ── The lane of a released task (task 3648) ─────────────────────────────────

#: The references of a task that show started work.
_REFS_OF_TASK_SQL = "SELECT kind, state FROM pm_task_refs WHERE task_id = CAST(:tid AS uuid)"

MOVES_SINCE_MAX = 50

#: Every status move of a task since a run began, oldest first, with who wrote
#: it. The first one is the claim's own move. Later ones are the agent's or a
#: person's.
_MOVES_SINCE_SQL = (
    "SELECT created_by, created_at, meta FROM pm_activities"
    " WHERE task_id = CAST(:tid AS uuid) AND type = 'status_change'"
    " AND created_at >= :since ORDER BY created_at, id LIMIT " + str(MOVES_SINCE_MAX + 1)
)


#: A pull request in these states is open. A pull request with no state read
#: (no GitHub token) counts as open: the agent attached it for review.
_OPEN_PR_STATES = frozenset({None, "open", "draft"})

#: Why the release left or moved the task: the closed list of the ``reason``
#: of ``task_status`` in the answer of the tool.
RELEASE_REASONS = (
    "already_released", "not_started_lane", "archived",
    "open_pull_request", "started_work", "nothing_started", "no_todo_lane",
    "no_status_before_claim", "no_task",
)


def _lane_report(lane: Any, *, moved: bool, reason: str) -> dict[str, Any]:
    return {"name": getattr(lane, "name", None), "category": getattr(lane, "category", None),
            "moved": moved, "reason": reason}


async def _settle_task_lane(
    db: Any, run: Any, user: UserContext, handoff: dict[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Move the task of a released run to the right lane, in the release's own
    transaction. Returns the report for the tool and the status move, if any.

    The owner's stages: Backlog is a task nobody started. To Do is a task
    planned soon AND a started task that is paused or given back. In progress
    is work that moves now: a live run, or an open pull request that waits.

    **A release undoes what the claim of this agent did (owner default,
    2026-11-17).** It acts only when the last status move of the task is the
    claim's own move into a started lane: the same member, through the same
    client (``meta.via``), and written no earlier than this run. A task that
    was already in progress before the claim is the live work of a person:
    the release leaves the status alone, whatever refs it holds. For a task
    that the claim moved, in this order:

    1. An open pull request: it stays in progress, in a review lane if the
       board has one.
    2. Started work (a handoff ``done``, or a branch, a commit or a pull
       request on the task): the To Do lane (:func:`pick_lane`). A board with
       no To Do lane keeps the task where it is. **It never goes to Backlog.**
    3. Nothing started: the lane that the claim left (:func:`lane_like`).

    A task that is archived, or not in a started lane, stays.
    (``pm_agent_runs_one_open_per_task`` allows ONE open run for each task, so
    no other live run holds the task when this one is released.)
    """
    tid = str(run.task_id) if run.task_id is not None else None
    if tid is None:
        return {"name": None, "category": None, "moved": False, "reason": "no_task"}, None
    task = await lock_task(db, tid)
    status = await require_row(db, "pm_task_statuses", str(task.status_id), "Status")
    if getattr(task, "archived_at", None) is not None:
        return _lane_report(status, moved=False, reason="archived"), None
    if status.category != STARTED_CATEGORY:
        return _lane_report(status, moved=False, reason="not_started_lane"), None
    moves = (await db.execute(
        text(_MOVES_SINCE_SQL), {"tid": tid, "since": run.created_at},
    )).fetchall()
    # The move of THIS claim is the first status move since the run began. It
    # counts only when it was made by the member of the RUN (not by whoever
    # presses Release: an admin or an assignee may close the run), through the
    # same client (`meta.via`, which a person's move in the app never
    # carries), and into a started lane. Each later move must be the agent's
    # own too. A move that a person made by hand, even the same member's, is
    # never reversed (verifier F4), and a task that was in progress before the
    # claim has no such move: it is a person's live work, and the release
    # leaves it alone (owner default, F5). The lane that the claim LEFT is the
    # `from` of the first move, also when the agent moved the task again.
    owner = str(run.member_email or "").strip().lower()
    metas = [from_jsonb(m.meta) for m in moves]
    # A claim moves a task only OUT of backlog or todo into a started lane
    # (`claim_task`). So the first move must leave a lane that is not started:
    # the agent's own move from one started lane to another (In progress to In
    # review, as the routine asks) is never the claim (verifier N2).
    mine = bool(moves) and len(moves) <= MOVES_SINCE_MAX and all(
        str(m.created_by or "").strip().lower() == owner
        and isinstance(meta, dict) and meta.get("via") == run.client_via
        for m, meta in zip(moves, metas, strict=True)
    ) and metas[0].get("to_category") == STARTED_CATEGORY \
        and metas[0].get("from_category") not in (None, STARTED_CATEGORY)
    meta = metas[0] if mine else None
    if not mine:
        return _lane_report(status, moved=False, reason="no_status_before_claim"), None
    refs = (await db.execute(text(_REFS_OF_TASK_SQL), {"tid": tid})).fetchall()
    lanes = await board_lanes(db, str(task.project_id))

    if any(r.kind == "pull_request" and r.state in _OPEN_PR_STATES for r in refs):
        target = pick_lane(lanes, LANE_STAGE_REVIEW)
        reason = "open_pull_request"
    elif (handoff and handoff.get("done")) or any(
        r.kind in ("branch", "commit", "pull_request") for r in refs
    ):
        target = pick_lane(lanes, LANE_STAGE_TODO)
        reason = "started_work" if target is not None else "no_todo_lane"
    else:
        target = lane_like(lanes, meta.get("from"), meta.get("from_category"))
        reason = "nothing_started" if target is not None else "no_status_before_claim"

    if target is None or str(target.id) == str(status.id):
        return _lane_report(status, moved=False, reason=reason), None
    moved = await apply_status_transition(db, task, str(target.id), created_by=actor(user))
    return _lane_report(target, moved=True, reason=reason), {
        "task_id": tid, "from": moved["from"].name, "to": moved["to"].name,
        "to_category": moved["to"].category,
    }


class _Released:
    """What one release did, for the answer and for the events after commit
    (:func:`_release_locked`, :func:`_after_release`)."""

    __slots__ = ("cleared", "lane", "move", "written")

    def __init__(self, written: _Written | None, cleared: list[str],
                 lane: dict[str, Any] | None, move: dict[str, Any] | None) -> None:
        self.written = written
        self.cleared = cleared
        self.lane = lane
        self.move = move


async def _release_locked(
    db: Any, run: Any, user: UserContext, handoff: dict[str, Any] | None, *,
    note_is_work: bool = True, quiet: bool = False, to: HandoffToIn | None = None,
) -> _Released:
    """Release ONE locked run in the caller's transaction: the one release
    write. The route of one run (:func:`release_agent_run`) and the release of
    a session (:func:`release_session_runs`, SW-62 item 4) both call it, so a
    release has one SQL path and one lane rule (:func:`_settle_task_lane`).

    The caller locked *run* and checked :func:`may_end_run`. A run that is
    already ``released`` writes nothing, and ``lane`` is ``None``.

    *note_is_work* passes *handoff* to :func:`_settle_task_lane`, which reads
    its ``done`` as started work. The release of a session passes False,
    because its fixed note records no work. So the lane rule reads only the
    references of the task. *quiet* keeps the timeline comment of the note
    and sends no bell.

    *to* is the SW-118 taker of the handoff. :func:`handoff_to_of` checks it
    after the replay check and before any write, so a refused taker is 422
    with nothing written. It applies only with a *handoff*. The release of a
    session passes none.

    Task 5019: an agent whose own connection is revoked or expired gets the
    401 of branch 0 before any write (:func:`_refuse_dead_connection`). The
    move has the live arm (:func:`_move_run`) for a later revoke.
    """
    via = _agent_via(user)
    me = _member(user)
    await _refuse_dead_connection(db, _agent_connection(user))
    if run.status == "released":
        return _Released(None, [], None, None)
    if handoff is not None and to is not None:
        # SW-118. The taker is checked before any write, so a refused
        # `to` is a 422 and the release does not happen.
        handoff["to"] = await handoff_to_of(db, run, to)
    written: _Written | None = None
    if handoff is not None:
        # SW-24. The note and the release are ONE move, in this
        # transaction: the `response` is written under the event
        # `release`, so it sets `released` itself.
        written = await _write_activity(
            db, run, user, kind="response", key=None,
            body=_handoff_body(handoff), event="release",
            extra={"handoff": handoff}, quiet=quiet,
        )
        cleared = written.cleared
    else:
        new_status = transition(run.status, "release")
        ts = await _clock(db)
        cleared = await _move_run(db, run, new_status, ts=ts, user=user, via=via)
    client = agent_oauth.client_label(via) if via else "the app"
    await _system_activity(
        db, run, actor_email=me, via=via,
        body=f"Released by {await _member_name(db, me)}/{client}",
    )
    # Task 3648: the task goes to the right lane in the same
    # transaction, so a released task is never left In progress with
    # nobody on it.
    lane, move = await _settle_task_lane(db, run, user, handoff if note_is_work else None)
    return _Released(written, cleared, lane, move)


async def _after_release(user: UserContext, done: _Released, task_id: str | None) -> None:
    """After the commit of one release: the events and the My Day moves."""
    # AP-BUG-3: a release of an awaiting run closes its question, and a
    # release emits no `pm.*` event, so each cleared member's My Day moves here.
    if done.written is not None and done.written.commented and task_id is not None:
        await emit("pm.task.comment_added", {"task_id": task_id})
    await _bump_cleared(user, done.cleared)
    if done.move is not None:
        await emit("pm.task.updated", {"task_id": done.move["task_id"]})
        await emit("pm.task.status_changed", done.move)


#: The 409 of a release with ``expected_status`` when the start is not free.
#: The task card shows it, so it uses the words of a person.
RELEASE_MOVED = (
    "An agent has this task, so nothing was stopped. To end it, open Details and "
    "press Release."
)


def _start_is_free(run: Any) -> bool:
    """True while no agent holds the start *run* (FORGE-4c-3). The status is not
    enough: a claim or a start by an agent session adopts the run
    (:data:`_ADOPT_SQL`), and the status stays ``created`` until the first act.
    ``_TAKEABLE_SQL`` of ``agent_run_starts`` tests the same facts. Known limit:
    a client with no MCP session writes neither fact before its first act."""
    return (run.status == "created" and run.session_key is None
            and run.last_agent_activity_at is None)


@router.post("/agent-runs/{run_id}/release", dependencies=_ENABLED)
async def release_agent_run(
    run_id: str, payload: ReleaseIn, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Give a task up without finishing it: the run moves to ``released``.
    Every assignee stays. The task goes to the right lane (task 3648,
    :func:`_settle_task_lane`): an open pull request keeps it in progress,
    started work puts it in To Do, and a task that nobody started goes back
    to the lane it had. It never goes to Backlog. The answer names the lane
    in ``task_status``.

    * An agent releases its OWN run only: the same member and the same
      client stamp.
    * A person releases a run when they are its member, an assignee of the
      task, or an org admin. With the flag ``APP_LEAD_RUNS_ORGS`` on, the
      lead of the task's project, or of an ancestor, may release too.
    * A caller who cannot see the task gets 404. A caller who sees it and
      has no right to release gets 403.
    * A run that is already ``released`` answers 200 again, with no write.
      Any other terminal run is 409.
    * FORGE-4c-3: with ``expected_status``, a run that an agent holds, or that
      ended, is 409 with nothing written. A run that is already ``released``
      keeps 200.
    * SW-118: ``handoff.to`` names who takes the work. :func:`handoff_to_of`
      checks it before any write, and a refused taker is 422 with nothing
      written.
    """
    run_id = _parse_uuid(run_id, "Agent run")
    _require_write_scope(user)
    handoff = _handoff_of(payload.handoff)
    async with _tenant_session() as db:
        await _load_visible_run(db, user, run_id)
        run = await _lock_run(db, run_id)
        if not await may_end_run(db, run, user):
            raise HTTPException(
                status_code=403, detail="You may not release this agent run.",
            )
        await check_fix_run(db, run, user)  # FORGE-12 (§9 rule B4)
        if payload.expected_status and run.status != "released" and not _start_is_free(run):
            raise HTTPException(status_code=409, detail=RELEASE_MOVED)
        # SW-118: the taker rides into the one release body, which checks
        # it after the replay check and before any write.
        to = payload.handoff.to if payload.handoff is not None else None
        done = await _release_locked(db, run, user, handoff, to=to)
        out_run = (await _runs_out(db, [await _load_run(db, run_id)]))[0]
        lane = done.lane
        if lane is None:
            # A second release of a released run: no write, the lane as it is.
            held = None
            if run.task_id is not None:
                task = await require_row(db, "pm_tasks", str(run.task_id), "Task")
                held = await require_row(db, "pm_task_statuses", str(task.status_id), "Status")
            lane = (_lane_report(held, moved=False, reason="already_released")
                    if held is not None
                    else {"name": None, "category": None, "moved": False,
                          "reason": "no_task"})
    await _after_release(user, done, out_run["task_id"])
    return {"run": out_run, "released": True, "task_status": lane}


# ── The release of a session (SW-62 item 4, task 4137) ──────────────────────

#: The handoff note of each run that the release of a session ends. ``{who}``
#: is the name of the member who released it and ``{date}`` the day in UTC,
#: as ``YYYY-MM-DD``.
SESSION_RELEASE_DONE = "Released in bulk by {who} on {date}: the session ended."
SESSION_RELEASE_LEFT = "Whatever the run did not finish."
SESSION_RELEASE_NEXT = "Claim the task again with my_work."

#: The 409 of a release of a session that holds a run that waits on a person.
#: The route releases nothing until the member confirms.
SESSION_RELEASE_WAITING = (
    "{n} of these runs wait on a person. Confirm to release them too."
)
SESSION_RELEASE_WAITING_ONE = "1 of these runs waits on a person. Confirm to release it too."


def session_release_waiting(n: int) -> str:
    """The message of the 409 for *n* runs that wait on a person."""
    return SESSION_RELEASE_WAITING_ONE if n == 1 else SESSION_RELEASE_WAITING.format(n=n)

def _session_class_sql() -> str:
    """The class of each open run of a session, in one statement.

    ``may_end`` is the person half of the end rule (:func:`person_may_end_sql`).
    ``waits`` is a run that waits on a person (``awaiting``). ``live``
    is a run whose lease holds on a live connection (:func:`lease_held_sql`).
    A run with ``live`` and not ``waits`` is working, and no release of a
    session ends it. A run parked on a pending wait (task 1045a) is
    ``in_progress``, so its lease decides it: a live park is working. The lease is read when the text is built, never at import.
    """
    return (
        "SELECT r.id, r.status,"
        f" {person_may_end_sql('r')} AS may_end,"
        " (r.status = 'awaiting') AS waits,"
        f" (COALESCE({lease_held_sql('r')}, false) AND NOT {connection_gone_sql('r')}) AS live"
        " FROM pm_agent_runs r"
        " WHERE r.id = ANY(CAST(:ids AS uuid[])) AND r.task_id IS NOT NULL"
        " ORDER BY r.id"
    )


def _session_kind(row: Any, *, admin: bool) -> str:
    """``closed``, ``refused``, ``waits``, ``working`` or ``free``: what the
    release of a session does with the run *row* of :func:`_session_class_sql`.
    An admin passes the end rule by :data:`RELEASE_ADMIN_PERMISSION`."""
    if row.status not in OPEN_STATUSES:
        return "closed"
    if not (admin or row.may_end):
        return "refused"
    if row.waits:
        return "waits"
    return "working" if row.live else "free"


async def may_end_any(db: Any, user: UserContext, ids: list[str]) -> bool:
    """True when the person *user* may end at least one OPEN task run of *ids*
    (SW-62 item 4). The ``session=`` read of the map reads it for
    ``can_release``, so the view never offers a release that ends nothing.

    The rule is the end rule of :func:`may_end_run`: the admin permission, or
    the ONE text :func:`person_may_end_sql`. A signed agent ends no run of a
    session, so it is False.
    """
    if not ids or _agent_via(user) is not None:
        return False
    open_ = ", ".join(f"'{st}'" for st in AGENT_RUN_OPEN_STATUSES)
    if user.has_permission(RELEASE_ADMIN_PERMISSION):
        held = (await db.execute(text(
            "SELECT EXISTS (SELECT 1 FROM pm_agent_runs r WHERE r.id = ANY(CAST(:ids AS uuid[]))"
            f" AND r.task_id IS NOT NULL AND r.status IN ({open_}))"), {"ids": ids})).scalar()
        return bool(held)
    held = (await db.execute(text(
        "SELECT EXISTS (SELECT 1 FROM pm_agent_runs r WHERE r.id = ANY(CAST(:ids AS uuid[]))"
        f" AND r.task_id IS NOT NULL AND r.status IN ({open_}) AND {person_may_end_sql('r')})"),
        {"ids": ids, "me": _member(user), "lead_runs": lead_runs_param(user)},
    )).scalar()
    return bool(held)


async def _session_classes(db: Any, user: UserContext, ids: list[str]) -> dict[str, str]:
    rows = (await db.execute(text(_session_class_sql()), {
        "ids": ids, "me": _member(user), "lead_runs": lead_runs_param(user),
    })).fetchall()
    admin = user.has_permission(RELEASE_ADMIN_PERMISSION)
    return {str(r.id): _session_kind(r, admin=admin) for r in rows}


@router.post("/agents/sessions/{node_id}/release", dependencies=_ENABLED)
async def release_session_runs(
    node_id: str, payload: SessionReleaseIn, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Release each open run of one session node of the Agents map (SW-62
    item 4, ``agent_coordination.md`` §3.12.10 cause 4). Answers
    ``{released, skipped, waiting}``.

    * Dark: ``agent_runs_enabled``, ``AGENTS_VIEW_ORGS``, ``AGENT_MAP_ORGS``
      and ``AGENT_BULK_RELEASE_ORGS`` must hold the org, or it is 404, as the
      dark map is. A bad node id and a bad ``project_id`` are the same 404.
    * A person only. A signed agent gets 403: it releases its own run.
    * The node resolves to its open runs through the ONE ``seen`` text of the
      map (``agent_summary.session_open_runs``, D12). A node that the caller
      sees no current run of is 404.
    * Each run takes the end rule (:func:`may_end_run`, SW-62 item 6). A run
      that the caller may not end is skipped. A working run is skipped, and
      it is never released. ``skipped`` counts both.
    * A run that waits on a person (``awaiting``) is released only with
      ``confirm``. Without it, the route answers 409 with their count in
      ``detail.waiting`` and releases nothing. ``waiting`` counts them.
    * Each run is released by :func:`_release_locked`, the one release write,
      in its own transaction, with the fixed handoff note. The lane rule reads
      the references of the task only (To Do when work started, else the lane
      that the claim left). The note sends no bell.
    * A second call finds no open run, so it releases nothing.
    """
    from gateway.routes.projects.agent_summary import (
        MAP_NODE_ID,
        agent_bulk_release_allowed,
        agent_map_allowed,
        agents_view_allowed,
        parse_map_query,
        session_open_runs,
    )

    org = getattr(user, "organization_id", None)
    if not (agents_view_allowed(org) and agent_map_allowed(org)
            and agent_bulk_release_allowed(org)):
        raise HTTPException(status_code=404, detail="Not Found")
    if MAP_NODE_ID.fullmatch(node_id) is None:
        raise HTTPException(status_code=404, detail="Not Found")
    parsed = parse_map_query(payload.project_id, None)
    if parsed is None:
        raise HTTPException(status_code=404, detail="Not Found")
    if _agent_via(user) is not None:
        raise HTTPException(status_code=403, detail="Only a member releases a session.")
    ids = await session_open_runs(user, node_id=node_id, project_id=parsed[0])
    if ids is None:
        raise HTTPException(status_code=404, detail="Not Found")
    if not ids:
        return {"released": 0, "skipped": 0, "waiting": 0}

    me = _member(user)
    async with _tenant_session() as db:
        kinds = await _session_classes(db, user, ids)
        who = await _member_name(db, me)
        day = (await _clock(db)).date().isoformat()
    waiting = sum(1 for k in kinds.values() if k == "waits")
    if waiting and not payload.confirm:
        raise HTTPException(status_code=409, detail={
            "error": "runs_wait", "waiting": waiting,
            "message": session_release_waiting(waiting),
        })
    note = {"done": SESSION_RELEASE_DONE.format(who=who, date=day),
            "left": SESSION_RELEASE_LEFT, "next": SESSION_RELEASE_NEXT}
    released = skipped = 0
    for rid, kind in kinds.items():
        if kind == "closed":
            continue
        if kind in ("refused", "working"):
            skipped += 1
            continue
        async with _tenant_session() as db:
            try:
                run = await _lock_run(db, rid)
            except HTTPException:
                continue  # A delete took the run since the read.
            # Read again under the lock: the run may have moved since.
            now_kind = (await _session_classes(db, user, [rid])).get(rid, "closed")
            if now_kind == "closed":
                continue
            if (now_kind not in ("free", "waits") or not await may_end_run(db, run, user)
                    or (now_kind == "waits" and not payload.confirm)):
                skipped += 1
                continue
            done = await _release_locked(db, run, user, dict(note), note_is_work=False,
                                         quiet=True)
        await _after_release(user, done, str(run.task_id))
        released += 1
    return {"released": released, "skipped": skipped, "waiting": waiting}


# ── Resume (WS-55 SW-11a, spec §12.7) ───────────────────────────────────────

#: The fixed text of the member prompt that Resume writes. It holds no member
#: text, and the agent reads it as the member's answer (``needs_agent``
#: ``answered``).
RESUME_BODY = "Resume this work: pick this run up where it stopped."

#: The open recovery record of one run that still fits it. The rule is
#: ``filters.open_recovery_sql``, the text that the "stalled" kind of Needs
#: attention reads, so Resume takes exactly the rows that the list shows.
_OPEN_RECOVERY_SQL = (
    "SELECT s.id FROM pm_agent_run_strands s"
    " JOIN pm_agent_runs r ON r.id = s.run_id"
    f" WHERE r.id = CAST(:rid AS uuid) AND r.task_id IS NOT NULL"
    f"   AND {open_recovery_sql('s', 'r')}"
    " LIMIT 1"
)

#: True when the agent connection of the run is revoked or expired
#: (``filters.connection_gone_sql``). No session of that client can come back,
#: so Resume refuses, and Close the run is the act (spec §12.7).
_RUN_CONNECTION_GONE_SQL = (
    f"SELECT {connection_gone_sql('r')} FROM pm_agent_runs r WHERE r.id = CAST(:rid AS uuid)"
    " AND r.task_id IS NOT NULL"
)

#: The refusal of Resume on a run with a dead connection.
RESUME_CONNECTION_GONE = (
    "The agent connection of this run is revoked or expired, so no agent can"
    " resume it. Close the run instead."
)

#: SW-7: Resume hands the run to the next session of its connection.
_RESUME_KEY_SQL = "UPDATE pm_agent_runs SET session_key = NULL WHERE id = CAST(:rid AS uuid)"

#: True when the task of the run is closed (``filters.task_closed_sql``).
_RUN_TASK_CLOSED_SQL = (
    f"SELECT {task_closed_sql('r')} FROM pm_agent_runs r WHERE r.id = CAST(:rid AS uuid)"
    " AND r.task_id IS NOT NULL"
)


def _is_resume(row: Any) -> bool:
    """True when *row* is a prompt that Resume wrote (``content.resume``)."""
    return row.type == "prompt" and bool((from_jsonb(row.content) or {}).get("resume"))


@router.post("/agent-runs/{run_id}/resume", dependencies=_ENABLED)
async def resume_agent_run(
    run_id: str, payload: ResumeIn, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Mark a stalled run as needing an agent again (SW-11a, spec §12.7).

    A member act on a run whose open recovery record still fits it. It writes
    ONE member ``prompt`` with :data:`RESUME_BODY`, through
    :func:`_write_activity`, the one write path of an activity. The run then
    reads ``needs_agent`` ``answered``, so ``list_agent_runs`` with
    ``needs_agent=true`` lists it and ``my_work`` offers it as
    ``run_answered``. The prompt renews the lease, and the strand stops
    fitting at once. The sweep clears it with ``new_activity`` at its next
    tick, and it stays the only writer of ``pm_agent_run_strands``.

    * The rule of Release decides who may (:func:`may_end_run`). An agent
      caller gets 403: it has its own paths.
    * A caller who cannot see the task gets 404. A closed task gets 409, and
      so does a run with no open recovery record that fits it, and a run
      whose agent connection is revoked or expired (Close the run instead).
    * It is quiet: the timeline keeps the prompt, and no bell and no event
      go out. It is a note to the agent, not a comment to people.
    * A replay of the key returns the first answer, and it writes nothing.
    * It never changes the task.

    READY-4 (``metorite_forge.md`` §21.12). While ``FORGE_READY_ORGS`` holds
    the org, a prompt that no machine acts on is not enough. After the tests
    above, a new agent goes on at the machine of the run
    (``agent_run_starts.resume_target``), in the same transaction. The answer
    then holds the NEW run, its server prompt and ``start``. When no agent can
    start there now, it is 409 with a code, and nothing is written.
    """
    from gateway.routes.projects import agent_run_starts as forge

    run_id = _parse_uuid(run_id, "Agent run")
    if _agent_via(user) is not None:
        raise HTTPException(status_code=403, detail="Only a member resumes an agent run.")
    written: _Written | None = None
    on: forge.GoesOn | None = None
    async with _tenant_session() as db:
        await _load_visible_run(db, user, run_id)
        run = await _lock_run(db, run_id)
        if not await may_end_run(db, run, user):
            raise HTTPException(status_code=403, detail="You may not resume this agent run.")
        replay = await _existing_activity(db, run_id, payload.idempotency_key)
        if replay is not None and not _is_resume(replay):
            raise HTTPException(status_code=409, detail=_KEY_USED)
        if replay is None:
            if (await db.execute(text(_RUN_TASK_CLOSED_SQL), {"rid": run_id})).scalar():
                raise HTTPException(
                    status_code=409,
                    detail="The task of this agent run is closed. Close the run instead.",
                )
            if (await db.execute(text(_OPEN_RECOVERY_SQL), {"rid": run_id})).fetchone() is None:
                raise HTTPException(
                    status_code=409,
                    detail="This agent run has no open recovery record, so nothing waits to resume.",
                )
            # Resume asks the SAME agent client to continue. A dead connection
            # can send nothing again, so only Close the run helps (§12.7).
            if (await db.execute(text(_RUN_CONNECTION_GONE_SQL), {"rid": run_id})).scalar():
                raise HTTPException(status_code=409, detail=RESUME_CONNECTION_GONE)
            target = await forge.resume_target(db, user, run)
            # `quiet`: a note to the agent, not a comment to people. The
            # timeline keeps the row, and no bell and no event go out.
            written = await _write_activity(
                db, run, user, kind="prompt", key=payload.idempotency_key,
                body=RESUME_BODY, extra={"resume": True}, quiet=True,
            )
            # SW-7 (spec §12.5). The session that held the run went quiet past
            # its lease, so its key names nobody. A run with no key is the own
            # run of any session of its connection, so the next one adopts it.
            # A person's prompt keeps the key (`_move_run`), so Resume clears
            # it here, once, in the same transaction.
            await db.execute(text(_RESUME_KEY_SQL), {"rid": run_id})
            # SW-7b. The label names the quiet session, so it goes too.
            await _clear_run_label(db, run_id)
            if target is not None:
                on = await forge.resume_at(db, await _load_run(db, run_id), target)
        else:
            on = await forge.goes_on(db, run)
        out_run = (await _runs_out(db, [await _load_run(db, on.run_id if on else run_id)]))[0]
        activity = written.activity if written is not None else replay
        if on is not None:
            activity = on.prompt
        out_activity = _activity_out(activity)
    # No `pm.task.comment_added`: a workflow that fires on a comment must not
    # take a note to the agent for a comment to people.
    result = {"run": out_run, "activity": out_activity, "resumed": True,
              "created": written is not None and written.created}
    return forge.with_start(result, on.order if on else None, on=on is not None)


_ANSWER_STALE = "The agent already has your answer. Send a comment instead."
_ANSWER_GONE = "This answer is no longer the live answer. The question may be open again."

#: SW-43. The live answer of ONE run, with ``changeable``, read under the lock.
_LIVE_ANSWER_ONE_SQL = live_answer_sql("p.run_id = CAST(:rid AS uuid)")

#: SW-43. The mark on the answer: it answers nothing, and it keeps the id of
#: the question in ``content_metadata`` so the history can name it.
_WITHDRAW_MARK_SQL = (
    "UPDATE pm_agent_run_activities SET in_reply_to = NULL,"
    " content = content || CAST(:mark AS jsonb),"
    " content_metadata = COALESCE(content_metadata, '{}'::jsonb)"
    "                    || CAST(:qmeta AS jsonb)"
    " WHERE id = CAST(:aid AS uuid)"
)


#: SW-121 rule 7. One answer of the run by id, with ``addressed`` and its
#: ``taker`` under the rule (:func:`filters.answer_taker_sql`). A withdrawn
#: answer lost ``in_reply_to``, and its ``content_metadata.question_id``
#: still names the question, so a replay finds the same taker.
_ANSWER_TAKER_SQL = (
    f"SELECT p.question_id, {addressed_answer_sql('p')} AS addressed,"
    f" {rule_bound_sql('p')} AS bound,"
    f" {answer_taker_sql('p', 'r', 'TRUE')} AS taker,"
    f" {answer_giver_sql('p')} AS giver"
    " FROM (SELECT x.id, x.run_id, x.type, x.actor, x.content, q.id AS question_id,"
    "              q.id AS in_reply_to"
    "         FROM pm_agent_run_activities x"
    "         JOIN pm_agent_run_activities q ON q.run_id = x.run_id"
    "          AND q.id = coalesce(x.in_reply_to,"
    "                              CAST(x.content_metadata ->> 'question_id' AS uuid))"
    "        WHERE x.id = CAST(:aid AS uuid) AND x.run_id = CAST(:rid AS uuid)"
    "          AND x.type = 'prompt') p"
    " JOIN pm_agent_runs r ON r.id = p.run_id AND r.task_id IS NOT NULL"
)


async def _refuse_a_taker(
    db: Any, run: Any, user: UserContext, answer_id: str, *, replace: bool,
) -> None:
    """SW-121 rule 7 (FM 15), with the flag on, on a LOCKED run. Who may
    withdraw or replace the answer *answer_id*.

    * An answer that the rule did not bind (a question with no ``for``, or
      ``rule_bound`` not true), or an id that names no answer: the run's
      member only, as on ``main`` (SW-43). The stamp decides, not the flag.
    * An answer that the rule bound: the person who wrote it, with the stamp
      of the addressee (:func:`filters.answer_taker_sql`). The run's member
      has no such right. Else 403 ``answer_addressee_only``.
    * SW-121a: the addressee may also take back the answer of a stand-in
      (:func:`filters.answer_giver_sql`).
    * A replace writes a new answer, so *replace* runs :func:`answer_right`
      again. A person who lost the right gets the 403 of the rule table, and
      the old answer stays. The shared write (:func:`_stamp_answer`) checks
      the new answer too, so a replace of an old row cannot pass the rule.
    """
    row = (await db.execute(text(_ANSWER_TAKER_SQL),
                            {"aid": answer_id, "rid": str(run.id)})).fetchone()
    if row is None or not (row.addressed and row.bound):
        if run.member_email != _member(user):
            raise HTTPException(status_code=403, detail="This agent run belongs to another member.")
        return
    question = (await db.execute(
        text(f"SELECT {question_cols('a')} FROM pm_agent_run_activities a"
             " WHERE a.id = CAST(:qid AS uuid)"),
        {"qid": str(row.question_id)},
    )).fetchone()
    if _member(user) not in {row.taker, row.giver}:
        raise await _addressee_only_refusal(db, question)
    if replace and await answer_right(db, run, question, user) not in ADDRESSEE_RIGHTS:
        raise await _answer_refusal(db, run, question, user)


def _is_withdraw(row: Any) -> bool:
    """True when *row* is the marker prompt of a withdraw (``content.withdraws``)."""
    return row.type == "prompt" and bool((from_jsonb(row.content) or {}).get("withdraws"))


@router.post("/agent-runs/{run_id}/answer/withdraw",
             dependencies=[*_ENABLED, Depends(require_answer_change)])
async def withdraw_agent_answer(
    run_id: str, payload: WithdrawIn, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Take back the answer of a member until an agent reads it or posts,
    whichever is first (SW-43, spec ``agent_coordination.md`` §3.9). An agent
    read (``get_agent_run``, a claim that finds the run) stamps
    ``content.read_at`` on the answer, under the lock of the run.

    * Only the run's member, and never an agent caller (403). The task must
      be visible (404).
    * Under the lock of the run, :func:`filters.answer_changeable_sql` must
      hold and *answer_id* must be the live answer, else 409. The agent post
      takes the same lock, so the two writes serialize: one wins.
    * The answer loses its ``in_reply_to``, so the question is open again for
      every read. A quiet marker prompt (``content.withdraws``) tells an agent
      that long polls. The run returns to ``awaiting``.
    * A replay of the key returns the first answer and writes nothing.
    """
    run_id = _parse_uuid(run_id, "Agent run")
    answer_id = _parse_uuid(payload.answer_id, "Answer")
    if _agent_via(user) is not None:
        raise HTTPException(status_code=403, detail="Only a member withdraws an answer.")
    written: _Written | None = None
    async with _tenant_session() as db:
        seen = await _load_visible_run(db, user, run_id)
        addressee_only = _addressee_only_of(seen)
        if not addressee_only and seen.member_email != _member(user):
            raise HTTPException(status_code=403, detail="This agent run belongs to another member.")
        run = await _lock_run(db, run_id)
        if addressee_only:
            # SW-121 rule 7, under the lock: the taker of the answer.
            await _refuse_a_taker(db, run, user, answer_id, replace=False)
        replay = await _existing_activity(db, run_id, payload.idempotency_key)
        if replay is not None and not _is_withdraw(replay):
            raise HTTPException(status_code=409, detail=_KEY_USED)
        if replay is None:
            live = (await db.execute(text(_LIVE_ANSWER_ONE_SQL), {
                "rid": run_id, "addressee_only": addressee_only})).fetchone()
            if live is None or str(live.id) != answer_id:
                raise HTTPException(status_code=409, detail=_ANSWER_GONE)
            if not live.changeable:
                raise HTTPException(status_code=409, detail=_ANSWER_STALE)
            ts = await _clock(db)
            await db.execute(text(_WITHDRAW_MARK_SQL), {
                "aid": answer_id,
                "mark": _jsonb({"withdrawn": {"at": ts.isoformat(), "by": _member(user)}}),
                "qmeta": _jsonb({"question_id": str(live.in_reply_to)}),
            })
            written = await _write_activity(
                db, run, user, kind="prompt", key=payload.idempotency_key,
                body="Withdrew the answer", extra=None, quiet=True,
                event="member_withdraw", withdraws=answer_id,
            )
        out_run = (await _runs_out(db, [await _load_run(db, run_id)]))[0]
        activity = written.activity if written is not None else replay
        out_activity = _activity_out(activity)
    return {"run": out_run, "activity": out_activity, "withdrawn": True,
            "created": written is not None and written.created}


def _is_replace(row: Any) -> bool:
    """True when *row* is the new answer of a replace (``content.replaces``)."""
    return row.type == "prompt" and bool((from_jsonb(row.content) or {}).get("replaces"))


@router.post("/agent-runs/{run_id}/answer/replace",
             dependencies=[*_ENABLED, Depends(require_answer_change)])
async def replace_agent_answer(
    run_id: str, payload: ReplaceIn, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Withdraw the answer of a member and answer again, in ONE transaction,
    until an agent reads it or posts (SW-43b, spec ``agent_coordination.md``
    §3.9). The rules of :func:`withdraw_agent_answer` hold: the run's member
    only, never an agent (403), the lock of the run, and
    :func:`filters.answer_changeable_sql` under the lock (409).

    The old answer is marked as a withdraw does, with its quiet marker
    prompt. The new answer is an ordinary member prompt with
    ``content.replaces`` set to the old answer id, so an agent that long polls
    sees both in order. A bad ``selected`` gives 422 and rolls the withdraw
    back. A replay of the key returns the first answer and writes nothing.
    """
    run_id = _parse_uuid(run_id, "Agent run")
    answer_id = _parse_uuid(payload.answer_id, "Answer")
    if _agent_via(user) is not None:
        raise HTTPException(status_code=403, detail="Only a member changes an answer.")
    if not payload.selected and not _clean_body(payload.body):
        raise HTTPException(status_code=422, detail="Pick an option or type an answer.")
    written: _Written | None = None
    async with _tenant_session() as db:
        seen = await _load_visible_run(db, user, run_id)
        addressee_only = _addressee_only_of(seen)
        if not addressee_only and seen.member_email != _member(user):
            raise HTTPException(status_code=403, detail="This agent run belongs to another member.")
        run = await _lock_run(db, run_id)
        replay = await _existing_activity(db, run_id, payload.idempotency_key)
        if addressee_only:
            # SW-121 rule 7, under the lock: the taker of the answer, and a
            # new answer runs `answer_right` again. A replay writes nothing.
            await _refuse_a_taker(db, run, user, answer_id, replace=replay is None)
        if replay is not None and not _is_replace(replay):
            raise HTTPException(status_code=409, detail=_KEY_USED)
        if replay is None:
            live = (await db.execute(text(_LIVE_ANSWER_ONE_SQL), {
                "rid": run_id, "addressee_only": addressee_only})).fetchone()
            if live is None or str(live.id) != answer_id:
                raise HTTPException(status_code=409, detail=_ANSWER_GONE)
            if not live.changeable:
                raise HTTPException(status_code=409, detail=_ANSWER_STALE)
            ts = await _clock(db)
            await db.execute(text(_WITHDRAW_MARK_SQL), {
                "aid": answer_id,
                "mark": _jsonb({"withdrawn": {"at": ts.isoformat(), "by": _member(user)}}),
                "qmeta": _jsonb({"question_id": str(live.in_reply_to)}),
            })
            await _write_activity(
                db, run, user, kind="prompt", key=f"{payload.idempotency_key}:w",
                body="Withdrew the answer", extra=None, quiet=True,
                event="member_withdraw", withdraws=answer_id,
            )
            # The marker moved the run to `awaiting`. Read it again, then
            # answer the question that is open again. A bad `selected`
            # raises here, and the transaction rolls the withdraw back.
            run = await _lock_run(db, run_id)
            written = await _write_activity(
                db, run, user, kind="prompt", key=payload.idempotency_key,
                body=_clean_body(payload.body), selected=payload.selected,
                extra={"replaces": answer_id},
            )
        out_run = (await _runs_out(db, [await _load_run(db, run_id)]))[0]
        activity = written.activity if written is not None else replay
        out_activity = _activity_out(activity)
    if written is not None and written.commented:
        await emit("pm.task.comment_added", {"task_id": out_run["task_id"]})
    return {"run": out_run, "activity": out_activity, "replaced": True,
            "created": written is not None and written.created}


# ── Stranded runs (WS-55 SW-10a, spec §12.6) ────────────────────────────────
#
# This module stays the only writer of `pm_agent_runs` and
# `pm_agent_run_activities`. The sweep (`gateway/agent_run_sweep.py`) decides WHICH
# run to close or to mark, and calls these three to write.


async def close_archived_run(db: Any, run: Any) -> None:
    """Close a run whose archive request the member approved (SW-10a, part 1
    item 2). The run moves to ``completed`` and gets
    :data:`ARCHIVE_CLOSED_BODY` as a system line, in the caller's
    transaction. *run* is a row of :data:`_RUN_SELECT` in ``in_progress``.

    The approval route calls it in the transaction of the archive, and the
    sweep calls it for a run of the old shape. No caller passes a user: the
    server closes the run, so no agent stamp and no session key move."""
    new_status = transition(run.status, "archive_close")
    await _move_run(db, run, new_status, ts=await _clock(db), user=None, via=None)
    await _system_activity(db, run, actor_email=run.member_email, via=None,
                           body=ARCHIVE_CLOSED_BODY, server_close="archive")


#: Task 7430. The system line of a run that the end of its job closed.
JOB_STOPPED_BODY = "The agent stopped."


async def close_stopped_run(db: Any, run_id: str) -> bool:
    """Tasks 7430 and 7432 (``metorite_forge.md`` §4.7). The job of a
    ``stopping`` run ended or was refused, so no agent is left to finish it: the run moves to ``stopped``.
    Any other status stays, and the result is then False. The caller holds
    the lock of the run. The server closes it, so no agent stamp moves."""
    run = await _load_run(db, run_id)
    if run.status != "stopping":
        return False
    await _move_run(db, run, transition(run.status, "job_ended"),
                    ts=await _clock(db), user=None, via=None)
    await _system_activity(db, run, actor_email=run.member_email, via=None,
                           body=JOB_STOPPED_BODY)
    return True


#: SW-10a. An open run of the OLD archive shape: the newest prompt of the run
#: approved an archive request (``content.archived``, which only the approval
#: route writes), the task is archived, and no agent activity followed. The
#: approval route closes a new one at once, so the sweep finds a run of the
#: deploy window only. ``SKIP LOCKED``: a writer that holds the run wins.
_ARCHIVE_APPLIED_SQL = (
    "SELECT r.id FROM pm_agent_runs r"
    " WHERE r.status = 'in_progress' AND r.task_id IS NOT NULL"
    f"   AND {AGENT_RUN_ANSWER_WAITS_SQL}"
    "   AND EXISTS (SELECT 1 FROM pm_tasks t WHERE t.id = r.task_id"
    "               AND t.archived_at IS NOT NULL)"
    "   AND (SELECT a.content->>'archived' FROM pm_agent_run_activities a"
    "         WHERE a.run_id = r.id AND a.type = 'prompt'"
    "         ORDER BY a.seq DESC LIMIT 1) = 'true'"
    f" ORDER BY {run_life_at_sql('r')}, r.id LIMIT :n FOR UPDATE OF r SKIP LOCKED"
)


async def archive_applied_run_ids(db: Any, *, limit: int) -> list[str]:
    """The open runs of the old archive shape, at most *limit*, locked for
    the caller's tenant transaction (SW-10a). The sweep closes each one with
    :func:`close_archived_run` in a savepoint of its own."""
    return [str(r.id) for r in (await db.execute(
        text(_ARCHIVE_APPLIED_SQL), {"n": limit})).fetchall()]


async def load_run(db: Any, run_id: str) -> Any:
    """One run as :data:`_RUN_SELECT` reads it, for the closers of the
    sweep (SW-10a)."""
    return await _load_run(db, run_id)


#: SW-10a fix round. The text of the system line of a run that the sweep
#: closed because its task is closed, by the reason.
CLOSED_TASK_BODIES: dict[str, str] = {
    "done": "Closed: the task is done.",
    "cancelled": "Closed: the task is cancelled.",
    "archived": "Closed: the task is archived.",
}

def _closed_task_runs_sql() -> str:
    """SW-10a. An ``in_progress`` run whose task is closed
    (``filters.task_closed_sql``) and whose holder is free by the rule of the
    gate (``filters.holder_free_sql``): its lease ended, or its connection is
    revoked or expired. The bar is the LEASE, not the stale band. An agent
    that moves its own task to done and then waits in a long call, for a
    deploy for example, keeps its run, and any activity, a member's answer
    too, renews the lease. ``why`` is ``archived`` first, then the status
    category. Built when a tick runs, because the lease is read then."""
    return (
        "SELECT r.id, CASE WHEN t.archived_at IS NOT NULL THEN 'archived'"
        "                  ELSE st.category END AS why"
        "  FROM pm_agent_runs r"
        "  JOIN pm_tasks t ON t.id = r.task_id"
        "  LEFT JOIN pm_task_statuses st ON st.id = t.status_id"
        " WHERE r.status = 'in_progress' AND r.task_id IS NOT NULL"
        f"   AND {holder_free_sql('r')}"
        f"   AND {task_closed_sql('r')}"
        f" ORDER BY {run_life_at_sql('r')}, r.id LIMIT :n FOR UPDATE OF r SKIP LOCKED"
    )


async def closed_task_runs(db: Any, *, limit: int) -> list[tuple[str, str]]:
    """``(run_id, why)`` of each open run whose task is closed and whose
    lease ended, at most *limit*, locked for the caller's tenant transaction
    (SW-10a)."""
    return [(str(r.id), str(r.why)) for r in (await db.execute(
        text(_closed_task_runs_sql()), {"n": limit})).fetchall()]


async def close_closed_task_run(db: Any, run: Any, why: str,
                                undo: dict[str, Any] | None = None, *,
                                own: str | None = None) -> list[str]:
    """Close a run whose task is closed (SW-10a fix round). The run moves to
    ``completed`` and gets the line of :data:`CLOSED_TASK_BODIES`. The task is
    never touched. Nobody can claim a closed task, so a nudge would be false,
    and the run would hold nothing.

    *undo* (H-409 fix round 1) is the marker ``task_close`` of a task-side
    close (:func:`end_runs_of_closed_task`). The line carries it, so a put-back
    of the task inside the undo window can reopen the run
    (:func:`reopen_run_of_reopened_task`). The sweep passes none, so a run
    that the sweep closed never reopens.

    It returns the members whose question bells the move marked read
    (AP-BUG-3), for a caller that moves their My Day after its commit. The
    sweep and :func:`end_runs_of_closed_task` call it.

    Task 5019. *own* is the connection of an agent that closed the task.
    The move reads it (the live arm of :func:`_move_run`), so a revoke that
    commits after the check of :func:`end_runs_of_closed_task` moves no run
    and writes no line: the move answers the 401 first. The sweep passes
    none."""
    new_status = transition(run.status, "task_close")
    pending = await _unread_question_bells(db, run) if undo is not None else []
    cleared = await _move_run(db, run, new_status, ts=await _clock(db), user=None, via=None,
                              own=own)
    if pending:
        # Fix round 2: the exact rows that THIS close marked read. The bell
        # writer stamps `now()`, the start of this transaction, so a click of
        # a member in another transaction never counts here.
        undo = {**undo, "bells": await _bells_marked_now(db, pending)}
    await _system_activity(db, run, actor_email=run.member_email, via=None,
                           body=CLOSED_TASK_BODIES[why], server_close=why,
                           extra={"task_close": undo} if undo is not None else None)
    return cleared


#: H-409 fix round 2. Of the rows *ids*, the ones that this transaction marked
#: read (``notifications.mark_rows_read`` writes ``now()``).
_BELLS_MARKED_NOW_SQL = (
    "SELECT id FROM pm_notifications WHERE id = ANY(CAST(:ids AS uuid[]))"
    " AND read_at = now() ORDER BY id"
)


async def _unread_question_bells(db: Any, run: Any) -> list[str]:
    """The unread bell rows of the questions of an ``awaiting`` run, which the
    close is about to mark read (AP-BUG-3). Any other run has none to mark."""
    if run.status != "awaiting":
        return []
    rows = (await db.execute(text(_RUN_QUESTION_BELLS_SQL), {"rid": str(run.id)})).fetchall()
    return [str(r.id) for r in rows]


async def _bells_marked_now(db: Any, ids: list[str]) -> list[str]:
    return [str(r.id) for r in (await db.execute(
        text(_BELLS_MARKED_NOW_SQL), {"ids": ids})).fetchall()]


#: H-409 item 1 (task 748). The open runs of one task, locked for the end of
#: a run at the moment its task closes. ⚠️ ``NOWAIT``: an agent write takes
#: the run first and the task row second (EA-13c), and the close already
#: holds the task row. A wait here could close a cycle, so the close refuses
#: at once: Postgres raises 55P03, and the route answers 409 through
#: ``core.transient_as_409``. Nothing is written, and the person tries again.
#: ``NO KEY UPDATE`` is the lock of the status UPDATE that follows. It meets
#: the ``FOR UPDATE`` of ``_lock_run`` in each run write, and it lets a bare
#: foreign key check (``FOR KEY SHARE``) pass, so that check gives no 409.
#:
#: Fix round 1: the run of the closing AGENT (the same member and the same
#: stamp, the rule of an agent's own run for a release) is never read here.
#: Its close is its own disposition, so the run stays open, and a parallel
#: write of that agent on its own run gives it no 409. A person binds a NULL
#: stamp, and the row compare is then always distinct.
_LOCK_OPEN_TASK_RUNS_SQL = (
    "SELECT id FROM pm_agent_runs WHERE task_id = CAST(:tid AS uuid)"
    " AND task_id IS NOT NULL AND status = ANY(:open)"
    f" AND organization_id = {BOUND_ORG_SQL}"
    " AND (member_email, client_via) IS DISTINCT FROM (CAST(:me AS text), CAST(:via AS text))"
    " ORDER BY id FOR NO KEY UPDATE NOWAIT"
)


def _closer_binds(closer: UserContext) -> dict[str, Any]:
    """The member and the stamp of the closer, for the own-run arm of
    :data:`_LOCK_OPEN_TASK_RUNS_SQL`. The stamp comes from
    ``UserContext.agent``, which branch 0 builds from the signed request,
    never from a body. A person has no stamp."""
    agent = getattr(closer, "agent", None)
    via = str(getattr(agent, "actor_via", "") or "") if agent is not None else ""
    return {"me": _member(closer), "via": via or None}


async def end_runs_of_closed_task(db: Any, task_id: str, why: str,
                                  closer: UserContext, *,
                                  status_id: str | None = None) -> list[str]:
    """H-409 item 1 (task 748, spec §12.3). End each open run of *task_id* at
    the moment its task closes, in the caller's transaction. *why* is
    ``done``, ``cancelled`` or ``archived``: the key of
    :data:`CLOSED_TASK_BODIES`. *status_id* is the closing status of a status
    move, and ``None`` for an archive.

    * Each run moves to ``completed`` by the move ``task_close``, with one
      server-close line (:func:`close_closed_task_run`, the writer of the
      sweep). So the agent may still leave ONE late summary, and the run
      analytics read the run as ``server_closed``.
    * The line carries the marker ``task_close``: the status the run had,
      its last activity, its wait and the closing status. Fix round 1: a
      put-back inside the undo window reopens the run from it
      (:func:`reopen_run_of_reopened_task`).
    * The run of the closing AGENT stays open, and the lock never reads it
      (:data:`_LOCK_OPEN_TASK_RUNS_SQL`). Its close is its own disposition:
      it finishes the run itself, and the sweep closes it after its lease
      (§12.6 step 2).
    * Exactly once. The runs are locked first, and only an open run moves. A
      second close of the task finds none.
    * While ``agent_runs_enabled`` is off, no statement runs.
    * Task 5019: an AGENT *closer* whose own connection is revoked or
      expired gets the 401 of branch 0 before the lock, and the 401 rolls
      the close back. Each move reads that connection too (the live arm of
      :func:`_move_run`), for a revoke that commits after this check. A
      person binds no connection.

    It returns the members whose question bells closed (AP-BUG-3).
    """
    if not agent_runs_enabled():
        return []
    own = _agent_connection(closer)
    await _refuse_dead_connection(db, own)
    locked = (await db.execute(
        text(_LOCK_OPEN_TASK_RUNS_SQL),
        {"tid": str(task_id), "open": list(AGENT_RUN_OPEN_STATUSES), **_closer_binds(closer)},
    )).fetchall()
    cleared: list[str] = []
    for found in locked:
        run = await _load_run(db, str(found.id))
        if run.status not in OPEN_STATUSES:
            continue
        undo = {
            "from": run.status, "seen": wire(run.last_activity_at),
            "waiting_on": run.waiting_on, "waiting_until": wire(run.waiting_until),
            "status_id": status_id,
        }
        cleared.extend(await close_closed_task_run(db, run, why, undo, own=own))
    return sorted(set(cleared))


# ── The put-back of a closed task (H-409 fix round 1, task 748) ────────────

#: The undo window of a task-side close, in seconds: 15 minutes. A put-back
#: of the task inside it (the Undo of the board, a move out of the closing
#: lane, an unarchive) reopens the run that the close ended. After it, the
#: put-back is a new decision, and the run stays closed.
TASK_CLOSE_UNDO_DEFAULT_S = 900


def task_close_undo_s() -> int:
    """The undo window: 15 minutes, or the lease when the lease is shorter.
    Read on each call, so the environment override of the lease works in a
    running process."""
    return max(1, min(TASK_CLOSE_UNDO_DEFAULT_S, agent_run_lease_s()))


#: The system line of a reopened run.
REOPENED_BODY = "Reopened: the task was put back."

#: Why a put-back left a closed run closed, by reason. The line keeps
#: ``server_close``, so the agent may still leave one late summary.
REOPEN_REFUSED_BODIES: dict[str, str] = {
    "window": "Not reopened: the task was put back after the undo window.",
    "newer_run": "Not reopened: a newer run of this task exists.",
    "held": "Not reopened: another run holds the task.",
    "race": "Not reopened: another run took the task at the same moment.",
    "other_close": "Not reopened: this put-back does not undo the close of this run.",
}

#: Fix round 2. The line of a finish with no summary on a run that a task
#: close ended. It keeps ``server_close``, and it carries no marker, so no
#: later put-back reopens the run.
FINISHED_AFTER_CLOSE_BODY = "Finished: the agent ended its run after the close."

#: The one candidate of a put-back: the newest run of the task that is
#: ``completed`` and whose newest line that is not ephemeral is the line of a
#: task-side close (the marker ``task_close``, with the open status that the
#: close moved the run from). Fix round 2: of any kind. The caller decides if
#: the kind matches the put-back, and spends a marker that does not match
#: when the task comes back open. The run is locked as the close locks it
#: (``NOWAIT``, because the task row is held). ``in_window`` and ``newer``
#: are the rules (d) and (b) of the fix round.
_REOPEN_CANDIDATE_SQL = (
    "SELECT r.id, a.id AS line_id, a.content AS line,"
    " (a.created_at >= clock_timestamp() - CAST(:win AS integer) * interval '1 second')"
    "   AS in_window,"
    " EXISTS (SELECT 1 FROM pm_agent_runs n WHERE n.task_id = r.task_id"
    "         AND n.organization_id = r.organization_id"
    "         AND (n.created_at, n.id) > (r.created_at, r.id)) AS newer"
    " FROM pm_agent_runs r"
    " JOIN LATERAL (SELECT x.id, x.content, x.created_at FROM pm_agent_run_activities x"
    "                WHERE x.run_id = r.id AND NOT x.ephemeral"
    "                ORDER BY x.seq DESC LIMIT 1) a ON true"
    " WHERE r.task_id = CAST(:tid AS uuid) AND r.task_id IS NOT NULL"
    "   AND r.status = 'completed'"
    f"  AND r.organization_id = {BOUND_ORG_SQL}"
    "   AND a.content->'task_close'->>'from' = ANY(:open)"
    " ORDER BY r.created_at DESC, r.id DESC LIMIT 1"
    " FOR NO KEY UPDATE OF r NOWAIT"
)

#: The reopen spends the marker: the close line keeps its text, and
#: ``server_close`` becomes ``server_close_undone``. So the run analytics
#: read the end of the run that follows, and no later put-back matches.
_SPEND_CLOSE_LINE_SQL = (
    "UPDATE pm_agent_run_activities"
    " SET content = (content - 'server_close' - 'task_close')"
    "     || jsonb_build_object('server_close_undone', CAST(:why AS text))"
    " WHERE id = CAST(:aid AS uuid)"
)

#: The wait that the run had before the close, restored with the run.
#: SW-117: the holder of the wait does not come back. The marker keeps no
#: holder, because the close line shows to each reader of the task, and a
#: member address must not. So the wait comes back with no holder.
#:
#: Task 5019: the live arm of :data:`OWN_CONNECTION_LIVE_SQL`. ``:own`` is
#: the connection of the agent that put the task back, so a revoke that
#: commits after the move of the run restores no wait. The caller then
#: reads the connection again and answers the 401.
_RESTORE_WAIT_SQL = (
    "UPDATE pm_agent_runs SET waiting_on = CAST(:won AS text),"
    " waiting_until = CAST(:wun AS timestamptz),"
    " waiting_ref_kind = NULL, waiting_ref_target = NULL"
    f"{OWN_CONNECTION_LIVE_SQL}"
    "  AND pm_agent_runs.id = CAST(:rid AS uuid)"
    " RETURNING pm_agent_runs.id"
)


def _instant(value: Any) -> datetime | None:
    """An instant of the marker (the ``wire`` form), or None."""
    try:
        return datetime.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


async def _refuse_reopen(db: Any, run: Any, why: str, reason: str) -> None:
    """Leave a candidate run closed, with one line that says why. The line
    keeps ``server_close``, so the agent may still leave one late summary, and
    it carries no marker, so no later put-back matches (it spends the marker)."""
    await _system_activity(db, run, actor_email=run.member_email, via=None,
                           body=REOPEN_REFUSED_BODIES[reason], server_close=why,
                           extra={"reopen_refused": reason})


def _undoes(marker: dict[str, Any], why: str, status_id: str | None) -> bool:
    """True when the put-back undoes the close of *marker*: a status put-back
    leaves the closing status of the close, and an unarchive undoes an
    archive close."""
    if status_id is None:
        return why == "archived"
    return marker.get("status_id") == status_id


async def reopen_run_of_reopened_task(db: Any, task_id: str, *, status_id: str | None,
                                      task_open: bool,
                                      closer: UserContext | None) -> list[str]:
    """H-409 fix rounds 1 and 2 (task 748, spec §12.3). The task left a closed
    state: a status move out of the closing status *status_id*, or an
    unarchive (``None``). *task_open* is true when the task is open after the
    put-back (not archived, and not in a closing lane). Reopen the run that
    the task-side close ended, in the caller's transaction, when ALL of these
    hold:

    (a) The run is the candidate of :data:`_REOPEN_CANDIDATE_SQL`: its newest
        line that is not ephemeral is the line of a task-side close, by the
        marker ``task_close``, never by the text, and the put-back undoes
        THAT close (:func:`_undoes`). A run that the sweep closed carries no
        marker. A run with a later line (a late summary, a finish, a refusal)
        is no candidate.
    (b) The run is still the newest run of the task.
    (c) No other run is open on the task (``_HOLDER_SQL``). The unique index
        ``pm_agent_runs_one_open_per_task`` decides a race.
    (d) The close is inside the undo window (:func:`task_close_undo_s`).

    The run goes back to the open status that the close moved it from, with
    the last activity and the wait that it had, so its lease is the lease it
    had. An ``awaiting`` run keeps the same question, because (a) means that
    no answer came, and the bell rows that the close marked read are unread
    again (``notifications.mark_rows_unread``). It gets the line
    :data:`REOPENED_BODY`. The session key stays clear, and the next write of
    the agent's connection adopts the run (SW-7).

    Fix round 2: an unarchive decides by the marker in any lane, so the run
    of an agent that moved its own task to done comes back too. A status
    put-back that undoes the close of a task that stays archived waits: the
    marker stays for the unarchive.

    Every other put-back of a candidate SPENDS the marker, with one line of
    :data:`REOPEN_REFUSED_BODIES`: a candidate that fails (b), (c) or (d), and
    a put-back that undoes another close and leaves the task open. So no later
    put-back reopens the run by surprise. While ``agent_runs_enabled`` is
    off, no statement runs. It returns the members whose question bells came
    back, for the caller's My Day bump after its commit.

    Task 5019. *closer* is the caller of the door that put the task back. An
    AGENT closer whose own connection is revoked or expired gets the 401 of
    branch 0 before any write to the candidate, and the 401 rolls the
    put-back back. The move of the run and the restore of the wait have the
    live arm, for a revoke that commits after that check. A person and a
    door with no caller bind no connection."""
    if not agent_runs_enabled():
        return []
    found = (await db.execute(text(_REOPEN_CANDIDATE_SQL), {
        "tid": str(task_id), "win": task_close_undo_s(), "open": list(AGENT_RUN_OPEN_STATUSES),
    })).fetchone()
    if found is None:
        return []
    own = _agent_connection(closer) if closer is not None else None
    await _refuse_dead_connection(db, own)
    line = from_jsonb(found.line) or {}
    marker = line["task_close"]
    why = str(line.get("server_close") or "")
    run = await _load_run(db, str(found.id))
    if not _undoes(marker, why, status_id):
        if task_open:
            await _refuse_reopen(db, run, why, "other_close")
        return []
    if status_id is not None and not task_open:
        return []
    reason = await _reopen_refusal(db, run, found, task_id, own=own)
    if reason is not None:
        await _refuse_reopen(db, run, why, reason)
        return []
    wait_until = _instant(marker.get("waiting_until"))
    if marker.get("waiting_on") and wait_until is not None:
        restored = (await db.execute(text(_RESTORE_WAIT_SQL), {
            "rid": str(run.id), "won": marker["waiting_on"], "wun": wait_until, "own": own,
        })).fetchone()
        if restored is None:
            # Task 5019: the closer's connection died after the move.
            await _refuse_dead_connection(db, own)
    bells = (await mark_rows_unread(db, list(marker.get("bells") or []))
             if marker["from"] == "awaiting" else [])
    await db.execute(text(_SPEND_CLOSE_LINE_SQL), {"aid": str(found.line_id), "why": why})
    await _system_activity(db, run, actor_email=run.member_email, via=None,
                           body=REOPENED_BODY, extra={"server_reopen": why})
    return bells


async def _reopen_refusal(db: Any, run: Any, found: Any, task_id: str, *,
                          own: str | None) -> str | None:
    """The rules (b), (c) and (d) of :func:`reopen_run_of_reopened_task`, then
    the move. None when the run reopened, else the reason that it did not.

    Task 5019: *own* is the connection of an agent closer. The move reads it
    (the live arm of :func:`_move_run`), and its 401 is not a lost race, so
    it goes up to the route."""
    if not found.in_window:
        return "window"
    if found.newer:
        return "newer_run"
    holder = (await db.execute(
        text(_HOLDER_SQL), {"tid": str(task_id), "open": list(AGENT_RUN_OPEN_STATUSES)},
    )).fetchone()
    if holder is not None:
        return "held"
    marker = (from_jsonb(found.line) or {})["task_close"]
    seen = _instant(marker.get("seen")) or await _clock(db)
    try:
        await _move_run(db, run, transition(run.status, f"task_reopen:{marker['from']}"),
                        ts=seen, user=None, via=None, own=own)
    except HTTPException as exc:
        if exc.status_code == 401:
            raise  # Task 5019: a dead connection, not a race.
        return "race"
    return None


#: Fix round 2. The newest line of a run that is not ephemeral, for the spend
#: of a marker by a finish with no summary.
_NEWEST_LINE_SQL = (
    "SELECT a.content FROM pm_agent_run_activities a"
    " WHERE a.run_id = CAST(:rid AS uuid) AND NOT a.ephemeral"
    " ORDER BY a.seq DESC LIMIT 1"
)


async def _spend_marker_on_finish(db: Any, run: Any, user: UserContext) -> None:
    """H-409 fix round 2. A finish with no summary on a run that a task close
    ended writes one line, :data:`FINISHED_AFTER_CLOSE_BODY`. It keeps
    ``server_close``, so a late summary still works, and it carries no
    marker. So rule (a) of :func:`reopen_run_of_reopened_task` no longer
    matches, and a put-back never reopens a run that its agent finished. A
    retry finds no marker and writes nothing."""
    if run.status != "completed":
        return
    found = (await db.execute(text(_NEWEST_LINE_SQL), {"rid": str(run.id)})).fetchone()
    line = from_jsonb(found.content) if found is not None else None
    if not isinstance(line, dict) or "task_close" not in line:
        return
    await _system_activity(db, run, actor_email=_member(user), via=_agent_via(user),
                           body=FINISHED_AFTER_CLOSE_BODY,
                           server_close=str(line.get("server_close") or ""),
                           extra={"agent_finished": True})


async def bump_closed_questions(user: UserContext, recipients: list[str]) -> None:
    """After the commit of a task close: move the My Day of each member whose
    question bells :func:`end_runs_of_closed_task` marked read (AP-BUG-3).
    The task routes call it, as the run routes call ``_bump_cleared``."""
    await _bump_cleared(user, recipients)


#: SW-10a fix round. True when the newest activity of the run that is not
#: ephemeral is a server-close line. Then the run's agent may still leave
#: ONE summary: after it, the newest such activity is the summary.
_SERVER_CLOSED_SQL = (
    "SELECT (a.content ? 'server_close') AS closed FROM pm_agent_run_activities a"
    " WHERE a.run_id = CAST(:rid AS uuid) AND NOT a.ephemeral"
    " ORDER BY a.seq DESC LIMIT 1"
)


#: SW-18a. The system line of a run that a person's approve closed.
REVIEW_CLOSED_BODY = "Closed: a person approved the work, and the task is done."


async def lock_open_task_run(db: Any, task_id: str) -> Any | None:
    """The open run of *task_id*, locked for the caller's transaction, or
    ``None`` (SW-18a). The approve of agent work calls it BEFORE its write of
    the task row. An agent write locks the run and then bumps the task, so
    the run first keeps one lock order and no deadlock."""
    holder = (await db.execute(text(_HOLDER_SQL), {
        "tid": task_id, "open": list(AGENT_RUN_OPEN_STATUSES),
    })).fetchone()
    if holder is None:
        return None
    run = await _lock_run(db, str(holder.id))
    # Another writer can end it during the lock wait.
    return run if run.status in OPEN_STATUSES else None


async def close_reviewed_run(db: Any, run: Any) -> tuple[str, list[str]]:
    """Close *run*, a row of :func:`lock_open_task_run`, after a person
    approved the agent's work (SW-18a), in the caller's transaction.

    The run moves by the event ``review_close`` and gets
    :data:`REVIEW_CLOSED_BODY` as a system line with ``server_close`` set to
    ``review``. So the agent may still leave one late summary, as after the
    other server closes. No caller passes a user: the server closes the run.

    Returns the run id and the members whose question rows the close marked
    read (an ``awaiting`` run). The caller hands them to
    :func:`bump_cleared` after its commit, so their My Day moves.
    """
    new_status = transition(run.status, "review_close")
    cleared = await _move_run(db, run, new_status, ts=await _clock(db), user=None, via=None)
    await _system_activity(db, run, actor_email=run.member_email, via=None,
                           body=REVIEW_CLOSED_BODY, server_close="review")
    return str(run.id), cleared


async def bump_cleared(user: UserContext, recipients: list[str]) -> None:
    """:func:`_bump_cleared` for a caller outside this module (SW-18a)."""
    await _bump_cleared(user, recipients)


# ── The run that a request for changes wakes (SW-18b) ─────────────────────

#: SW-18b (G1, option A, decided 2026-11-30, task 349, answer f5d51cda). The
#: run of a task that a request for changes wakes: the open run of the task,
#: whoever started it, else the newest run that an agent wrote on. The index
#: ``pm_agent_runs_one_open_per_task`` allows one open run that is not a
#: child, so the first arm is unique. The read names its subject, so it never
#: finds a child run or an app run. It does not read ``started_by``: a run of
#: a member start (EA-12d) holds the member's email there, and an agent works
#: on it. The org arm is defence in depth beside FORCE RLS.
_REVIEW_RUN_SQL = (
    "SELECT r.id FROM pm_agent_runs r"
    " WHERE r.task_id = CAST(:tid AS uuid) AND r.task_id IS NOT NULL"
    f"   AND r.organization_id = {BOUND_ORG_SQL}"
    "   AND (r.status = ANY(:open) OR r.last_agent_activity_at IS NOT NULL)"
    " ORDER BY (r.status = ANY(:open)) DESC, r.created_at DESC, r.id DESC LIMIT 1"
)

#: SW-18b (G2). The codes of the state of the run of G1. Each one is the
#: ``wake_skipped`` of the answer, or the ``error`` of a 409.
REVIEW_RUN_QUEUED = "run_queued"
REVIEW_RUN_STOPPING = "run_stopping"
REVIEW_RUN_ENDED = "run_ended"
REVIEW_CONNECTION_GONE = "connection_gone"
REVIEW_QUESTION_OPEN = "question_open"
REVIEW_ARCHIVE_PENDING = "archive_pending"
#: SW-18b (G2). The states that refuse the request with 409. Nothing changes.
REVIEW_WAKE_REFUSALS: frozenset[str] = frozenset({
    REVIEW_RUN_QUEUED, REVIEW_RUN_STOPPING, REVIEW_QUESTION_OPEN, REVIEW_ARCHIVE_PENDING,
})


async def lock_review_run(db: Any, task_id: str) -> Any | None:
    """The run of G1 for *task_id*, locked for the caller's transaction, or
    ``None`` (SW-18b). A request for changes calls it BEFORE its write of the
    task row, so the lock order is the order of the approve: the run first,
    then the task row. The row is read again after the lock, so the state
    that :func:`review_wake_skip` reads is the state that the wake moves."""
    found = (await db.execute(text(_REVIEW_RUN_SQL), {
        "tid": task_id, "open": list(AGENT_RUN_OPEN_STATUSES),
    })).fetchone()
    if found is None:
        return None
    return await _lock_run(db, str(found.id))


async def review_wake_skip(db: Any, run: Any) -> str | None:
    """The G2 code of *run*, a row of :func:`lock_review_run`, or ``None``
    when the request wakes it (SW-18b). The rows go in order of precedence,
    and the first match wins:

    * A revoked or expired connection (``connection_gone``): no wake.
    * ``created`` and ``stopping``: the status machine takes no member prompt
      there (:data:`_MOVES`), so 409.
    * Any other status that takes no member prompt (``run_ended``): no wake.
    * Q, the newest open question (:func:`_newest_open_question`), is a plain
      question: a member prompt would answer it (:func:`_answer`), so 409.
    * Q is an archive request that :func:`_answer` refuses a prompt for: the
      run is ``awaiting`` and the request has not expired. 409.
    * Else ``None``: the prompt answers no question, and the run wakes.
    """
    if getattr(run, "connection_gone", False) is True:
        return REVIEW_CONNECTION_GONE
    if run.status == "created":
        return REVIEW_RUN_QUEUED
    if run.status == "stopping":
        return REVIEW_RUN_STOPPING
    if run.status not in _MOVES["member_prompt"]:
        return REVIEW_RUN_ENDED
    question = await _newest_open_question(db, str(run.id))
    if question is None:
        return None
    request = archive_request_of(question)
    if request is None:
        return REVIEW_QUESTION_OPEN
    if run.status == "awaiting" and not _request_expired(request, await _clock(db)):
        return REVIEW_ARCHIVE_PENDING
    return None


async def wake_for_changes(db: Any, run: Any, user: UserContext, body: str) -> list[str]:
    """Wake *run* with the request for changes of a person (SW-18b), in the
    caller's transaction. *run* is a row of :func:`lock_review_run`, and
    :func:`review_wake_skip` returned ``None`` for it.

    ONE member ``prompt`` through :func:`_write_activity`, the one write path
    of an activity, with ``content.review_changes``. It is quiet: the timeline
    keeps the comment, and no bell goes out. A ``completed`` run opens again
    (:func:`_clear_for_reopen`), and the run then reads ``needs_agent``
    ``answered``. It returns the members whose question rows the move marked
    read, for :func:`bump_cleared` after the commit: an ``awaiting`` run with
    an expired archive request leaves ``awaiting``."""
    written = await _write_activity(
        db, run, user, kind="prompt", key=None, body=body, quiet=True,
        extra={"review_changes": True},
    )
    return written.cleared


async def _server_closed(db: Any, run_id: str) -> bool:
    found = (await db.execute(text(_SERVER_CLOSED_SQL), {"rid": run_id})).fetchone()
    return found is not None and bool(found.closed)


async def write_strand_line(db: Any, run: Any, body: str) -> None:
    """The system line of a recovery record on *run* (SW-10a, second miss).
    It moves no status and no stamp, so the run stays stranded."""
    await _system_activity(db, run, actor_email=run.member_email, via=None, body=body)


async def member_name(db: Any, email: str) -> str:
    """The display name of a member, or the address (SW-10a texts)."""
    return await _member_name(db, email)


# ── The archive with an approval (EA-6g, EA3-33 and EA3-40) ─────────────────


_KEY_USED = "This idempotency_key was used for another activity. Send a new key."


async def _earlier_archive_request(db: Any, task_id: str, me: str, key: str) -> Any | None:
    """The activity that this member wrote with *key* on a run of this task,
    or ``None``. A replay finds its first request here, also after its run
    moved on, so a replay never starts a second run."""
    return (await db.execute(
        text(
            "SELECT a.* FROM pm_agent_run_activities a "
            "  JOIN pm_agent_runs r ON r.id = a.run_id "
            " WHERE r.task_id = CAST(:tid AS uuid) AND r.member_email = :me "
            "   AND r.task_id IS NOT NULL AND a.idempotency_key = :key "
            " ORDER BY a.seq DESC LIMIT 1"
        ),
        {"tid": task_id, "me": me, "key": key},
    )).fetchone()


async def _agent_open_run(db: Any, user: UserContext, task_id: str, me: str,
                          via: str, link: str | None = None,
                          label: str | None = None,
                          place: AgentPlace | None = None) -> tuple[str | None, bool]:
    """The id of the agent's open run on the task, or of a new
    ``in_progress`` run (EA12-6), and True when this call made it.

    The ONE place where an agent's act, not a start, opens a run: the archive
    request (EA-6g) and the claim (EA-13c). It writes no activity and no
    comment. The id is None only when a concurrent start won the open-run
    index and then rolled back, which the caller answers as a retry.
    """
    # EA-14a: the gate returns the caller's own open run, None for a free
    # task, or raises 409 `task_held`. A lease that ended is taken over.
    existing = await _gate_task(db, task_id, me, via=via,
                                connection=_agent_connection(user),
                                session=_agent_session(user))
    if existing is not None:
        await _set_run_link(db, str(existing.id), link)
        await _set_run_label(db, str(existing.id), label)
        await _set_run_place(db, str(existing.id), place)
        return str(existing.id), False
    asked = place or AgentPlace()
    place = await _session_place(db, user, asked, via=via)
    ts = await _clock(db)
    made = (await db.execute(text(_INSERT_RUN_SQL), {
        "tid": task_id, "me": me, "cid": str(user.agent.connection_id),  # type: ignore[union-attr]
        "via": via, "status": "in_progress", "by": via, "started": ts,
        "link": link, "ts": ts, "agent_ts": ts, "key": None,
        "sk": _agent_session(user), "label": label,
        "own": _agent_connection(user), **_place_binds(place),
    })).fetchone()
    if made is not None:
        return str(made.id), True
    # A concurrent start won the open-run index. Its run is the answer when it
    # is this caller's own. Another member's run is `task_held`. Task 4996:
    # or the caller's own connection died after the gate, and the gate now
    # answers the 401.
    existing = await _gate_task(db, task_id, me, via=via,
                                connection=_agent_connection(user),
                                session=_agent_session(user))
    if existing is not None:
        await _set_run_link(db, str(existing.id), link)
        await _set_run_label(db, str(existing.id), label)
        await _set_run_place(db, str(existing.id), asked)
    return (str(existing.id) if existing is not None else None), False


async def _open_or_new_run(db: Any, user: UserContext, task_id: str, me: str,
                           via: str) -> Any:
    """The open run of this member and client on the task, or a new
    ``in_progress`` run, LOCKED for this transaction (EA12-6, as
    ``ask_on_task`` gets it through the start)."""
    run_id, _ = await _agent_open_run(db, user, task_id, me, via)
    if run_id is None:
        raise HTTPException(status_code=409, detail="Send the request again.")
    return await _lock_run(db, run_id)


async def open_run_for_claim(db: Any, task_id: str, user: UserContext,
                             link: str | None = None,
                             label: str | None = None,
                             place: AgentPlace | None = None) -> str | None:
    """WS-55 EA-13c (spec §12.2 item 3, EA3-42). A claim by an agent opens
    its run, so the card reads "working" even when the agent skips
    ``start_agent_run``. ``claim_task`` calls it in the claim's OWN
    transaction, so a refused claim (C4, C5) rolls the run back with it.

    * Only for a signed agent claim (``UserContext.agent``) while
      ``agent_runs_enabled`` is on. A member's claim opens no run, and None
      comes back.
    * With an open run of this task, member and stamp (EA12-6), it writes
      nothing and returns that run. CIV-14a: a *link* (already checked by
      ``check_run_link``) is the one exception. It sets the link of the run
      or of the new run, and the newest link wins. SW-7b: a *label*
      (already cleaned by ``agent_label_of``) acts in the same way, and so
      does a SW-104 *place* (``agent_place_of``). A box token's connection
      name wins over its host (:func:`_box_place`). Else it
      inserts one ``in_progress`` run, started by the stamp, with the
      connection and ``last_agent_activity_at`` now. No activity row, no
      comment and no notification (C7 and C9 of EA-6b).
    * ``start_agent_run`` after the claim finds this run and answers
      ``created: false``. After a Stop and a terminal run, the next claim
      opens a new run.

    ⚠️ The lock order. ``claim_task`` calls this BEFORE its row lock. A run
    writer that comments (a member's start, the archive request) takes the
    run first and the task row after it, so the claim takes them in the same
    order. O-M9 of ``test_mcp_edge_claim.py`` deadlocks when the claim takes
    the row first. The call also sits after the assignee key, but that place
    is not a rule: no run writer takes an assignee key, so no cycle passes
    through the key.
    """
    if getattr(user, "agent", None) is None or not agent_runs_enabled():
        return None
    place = await _box_place(db, user, place or AgentPlace())
    run_id, made = await _agent_open_run(db, user, task_id, _member(user),
                                         _agent_via(user) or "", link, label, place)
    if run_id is not None and not made:
        # SW-43. The claim finds the run of the agent: that is a read.
        await _stamp_answer_read(db, await _load_run(db, run_id), user)
    return run_id


#: FORGE-5 (``metorite_forge.md`` §4.6). The statuses of a run that a claim
#: with a start order takes from the stamp of its seat. A ``stopping`` run
#: stays with its seat: the agent must stop, not take it.
SEAT_TAKE_STATUSES: tuple[str, ...] = ("created", "in_progress", "awaiting")

#: FORGE-5. The run moves from the stamp of its seat to the caller's own
#: connection, stamp and MCP session, in one guarded UPDATE. The guard is the
#: connection and the session key that the caller read under the lock: the
#: seat stamp, or a session whose lease ended (task 7404). So two sessions that
#: race give the run to ONE of them, and the other then gets ``task_held``
#: from the gate. The live arm of :data:`OWN_CONNECTION_LIVE_SQL` writes no
#: row for a connection that a revoke ended (task 4996).
_TAKE_SEAT_RUN_SQL = (
    "UPDATE pm_agent_runs SET connection_id = CAST(:cid AS uuid),"
    " client_via = CAST(:via AS text), session_key = CAST(:sk AS text),"
    " status = CAST(:to AS text),"
    " started_at = COALESCE(pm_agent_runs.started_at, CAST(:ts AS timestamptz)),"
    " last_activity_at = CAST(:ts AS timestamptz),"
    " last_agent_activity_at = CAST(:agent_ts AS timestamptz),"
    " waiting_on = NULL, waiting_until = NULL,"
    " waiting_ref_kind = NULL, waiting_ref_target = NULL"
    f"{OWN_CONNECTION_LIVE_SQL}"
    "  AND pm_agent_runs.id = CAST(:rid AS uuid) AND pm_agent_runs.task_id IS NOT NULL"
    "  AND pm_agent_runs.member_email = :me AND pm_agent_runs.status = :was"
    "  AND pm_agent_runs.connection_id IS NOT DISTINCT FROM CAST(:from_cid AS uuid)"
    "  AND pm_agent_runs.session_key IS NOT DISTINCT FROM CAST(:from_sk AS text)"
    " RETURNING pm_agent_runs.id"
)


async def _lease_over(db: Any, run: Any, connection: str | None,
                      session: str | None) -> bool:
    """Task 7404. True when the LOCKED open *run* is on the caller's own
    *connection*, in another session, and keeps its task no longer. The last
    part is the rule of a takeover (:func:`_free`), on the same read. The
    caller's own run is False: the gate finds it. A run on another connection
    is False: that is another sign-in, and the gate takes the task over."""
    if str(run.connection_id or "") != connection or run.session_key in (None, session):
        return False
    holder = (await db.execute(text(_HOLDER_SQL), {
        "tid": str(run.task_id), "open": list(AGENT_RUN_OPEN_STATUSES)})).fetchone()
    return holder is not None and str(holder.id) == str(run.id) and _free(holder)


async def take_seat_run(db: Any, user: UserContext, run: Any, *, seat: str) -> bool:
    """FORGE-5 (§4.6). The AGENT caller takes *run* from the stamp of its
    *seat*, and True when it did. ``agent_run_starts.claim_with_order`` calls
    it after it checked the order. *run* is the row of :func:`_lock_run`, so
    it was read under the lock, and this function reads it no second time.

    The run must still hold the seat stamp: the connection *seat*, no session
    key, and a status of :data:`SEAT_TAKE_STATUSES`. Then the run takes the
    caller's connection, stamp and session, all from ``UserContext.agent``,
    never from a body. ``created`` moves to ``in_progress`` by the status
    machine (``agent_activity``). Any other run is left as it is, and the
    gate of the claim decides: the caller's own run, or ``task_held``. A dead
    own connection is the 401 of branch 0 (task 4996).

    Task 7404. A run of another session of the SAME connection whose lease
    ended is taken too (:func:`_lease_over`). Its agent comes back after a
    sleep with a new session key, and the order proves it. Without this, the
    gate abandoned the run and opened a new one, and the next sync stopped
    the agent, because the order names the old run. The run then reads
    ``answered`` as before when a member answered during the sleep:
    ``last_agent_activity_at`` does not move. A wait of the old session ends."""
    connection, session = _agent_connection(user), _agent_session(user)
    await _refuse_dead_connection(db, connection)
    if run.status not in SEAT_TAKE_STATUSES:
        return False
    stamped = run.session_key is None and str(run.connection_id or "") == seat
    if not stamped and not await _lease_over(db, run, connection, session):
        return False
    ts = await _clock(db)
    # With no act of an agent yet, no question exists, so no answer waits.
    unread = (not stamped and run.last_agent_activity_at is not None
              and run.last_activity_at > run.last_agent_activity_at)
    moved = (await db.execute(text(_TAKE_SEAT_RUN_SQL), {
        "cid": connection, "via": _agent_via(user), "sk": session,
        "to": transition(run.status, "agent_activity"), "was": run.status, "ts": ts,
        "agent_ts": run.last_agent_activity_at if unread else ts,
        "own": connection, "rid": str(run.id), "me": _member(user),
        "from_cid": str(run.connection_id) if run.connection_id else None,
        "from_sk": run.session_key,
    })).fetchone()
    if moved is None:
        await _refuse_dead_connection(db, connection)
        return False
    if not stamped:
        _log.info("projects.agent_run.session_resumed", run=str(run.id))
    return True


def check_run_link(value: str | None) -> str | None:
    """The https check of ``external_link`` for the claim route (CIV-14a)."""
    return _check_link(value)


@router.post("/tasks/{task_id}/archive-request", status_code=201, dependencies=_ENABLED)
async def request_task_archive(
    task_id: str, payload: ArchiveRequestIn, response: Response,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """An agent asks the run's member to archive this task (EA3-40 rule 1).

    It starts or reuses the member's open run, as ``ask_on_task`` does, and
    writes ONE typed elicitation: ``content_metadata.request`` holds the kind
    and ``expires_at``, the options are the server's two, and the target is
    the run's task. It archives nothing. 201 with ``created: true``, or 200
    with the first request of this ``idempotency_key``.
    """
    task_id = _parse_uuid(task_id, "Task")
    _require_write_scope(user)
    via = _agent_via(user)
    if via is None:
        raise HTTPException(
            status_code=403, detail="Only an agent asks to archive a task. A member archives it.",
        )
    me = _member(user)
    key = payload.idempotency_key
    written: _Written | None = None
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        await load_visible_task(db, vis, task_id)
        # SW-16b: the write fence, after the visibility load.
        await check_task(db, user, task_id)
        found = await _earlier_archive_request(db, task_id, me, key)
        if found is not None:
            if archive_request_of(found) is None:
                raise HTTPException(status_code=409, detail=_KEY_USED)
            response.status_code = 200
            run = await _load_run(db, str(found.run_id))
            return {"activity": _activity_out(found),
                    "run": (await _runs_out(db, [run]))[0], "created": False}
        run = await _open_or_new_run(db, user, task_id, me, via)
        if run.status == "stopping":
            # A Stop waits. The agent must stop, not ask for an archive.
            raise HTTPException(
                status_code=409, detail="This agent run is stopping. It cannot take this activity.",
            )
        expires = await _clock(db) + ARCHIVE_REQUEST_TTL
        written = await _write_activity(
            db, run, user, kind="elicitation", key=key, body=ARCHIVE_REQUEST_BODY,
            options=list(ARCHIVE_OPTIONS),
            request={"kind": ARCHIVE_REQUEST_KIND, "expires_at": expires.isoformat()},
        )
        if not written.created:
            # The same key, written by a concurrent call on this run.
            if archive_request_of(written.activity) is None:
                raise HTTPException(status_code=409, detail=_KEY_USED)
            response.status_code = 200
        out_run = (await _runs_out(db, [await _load_run(db, str(run.id))]))[0]
        out_activity = _activity_out(written.activity)
    if written.commented:
        await emit("pm.task.comment_added", {"task_id": task_id})
    return {"activity": out_activity, "run": out_run, "created": written.created}


def _replayed_decision(row: Any) -> str | None:
    """The decision of an earlier answer to a typed request, or ``None`` when
    *row* is not such an answer."""
    content = from_jsonb(row.content) or {}
    if row.type != "prompt" or "archived" not in content:
        return None
    selected = content.get("selected") or []
    return selected[0] if len(selected) == 1 else None


@router.post("/agent-runs/{run_id}/archive-approval", dependencies=_ENABLED)
async def approve_task_archive(
    run_id: str, payload: ArchiveApprovalIn, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The run's member approves or declines a typed archive request.

    ⚠️ This route is NOT in ``MCP_ROUTES``, so branch 0 refuses a signed
    request to it with 401 (EA3-40 rule 2). It refuses an agent caller too.

    * Only ``run.member_email`` answers. Another member who sees the task
      gets 403, and nothing changes (rule 3). A hidden run is 404.
    * A run that is not ``awaiting`` on an open typed request gets 409, and
      nothing changes. An APPROVE past ``expires_at`` gets 409 too (rule 5).
      A decline still closes an expired request (fix round 1): it archives
      nothing and moves the run on, so the run never stays ``awaiting``.
    * An approve archives the task through ``tasks.archive_task_in``, with no
      cascade to the subtasks, and writes the answer through
      :func:`_write_activity`, in ONE transaction (rule 2). The answer's
      ``content`` carries ``archived``. SW-10a: in the same transaction the
      run closes (:func:`close_archived_run`), so it never waits as
      ``answered`` for an agent that has nothing left to do.
    * The same ``idempotency_key`` again returns the first answer with 200.
      A second answer with a new key finds no open request: 409. So a second
      approve never archives twice. Every answer, a replay too, returns the
      task as it is now, so a retried click shows ``archived_at``.
    """
    run_id = _parse_uuid(run_id, "Agent run")
    if _agent_via(user) is not None:
        raise HTTPException(status_code=403, detail="Only the member approves an archive.")
    me = _member(user)
    decision = payload.decision
    key = payload.idempotency_key
    outcome = None
    written: _Written | None = None
    async with _tenant_session() as db:
        await _load_visible_run(db, user, run_id)
        run = await _lock_run(db, run_id)
        if run.member_email != me:
            raise HTTPException(
                status_code=403, detail="Only the member of this agent run answers it.",
            )
        replay = await _existing_activity(db, run_id, key)
        if replay is not None:
            if _replayed_decision(replay) != decision:
                raise HTTPException(status_code=409, detail=_KEY_USED)
            out_run = (await _runs_out(db, [run]))[0]
            archived = bool((from_jsonb(replay.content) or {}).get("archived"))
            return {"activity": _activity_out(replay), "run": out_run, "created": False,
                    "archived": archived, "task": await _task_now(db, user, str(run.task_id))}
        request = archive_request_of(await _newest_open_question(db, run_id))
        if run.status != "awaiting" or request is None:
            raise HTTPException(status_code=409, detail="This run waits for no archive request.")
        if decision == ARCHIVE_APPROVE and _request_expired(request, await _clock(db)):
            raise HTTPException(
                status_code=409, detail="This archive request expired. Decline it to close it.",
            )
        archived = False
        if decision == ARCHIVE_APPROVE:
            vis = await resolve_visibility(db, user)
            task = await load_visible_task(db, vis, str(run.task_id))
            # The ONE core, never the subtree (EA3-33).
            outcome = await archive_task_in(db, vis, task, user, include_subtasks=False)
            archived = True
        written = await _write_activity(
            db, run, user, kind="prompt", key=key, body=None, selected=[decision],
            typed=True, extra={"archived": archived},
        )
        if archived and written.created:
            # SW-10a (spec §12.6, part 1 item 2). The archive was the agent's
            # disposition, so the run closes in the SAME transaction. Before,
            # the run read `answered` until an agent came back, and none did.
            await close_archived_run(db, await _load_run(db, run_id))
        out_run = (await _runs_out(db, [await _load_run(db, run_id)]))[0]
        out_activity = _activity_out(written.activity)
        task_now = (outcome.row if outcome is not None
                    else await _task_now(db, user, str(run.task_id)))
    if written.commented:
        await emit("pm.task.comment_added", {"task_id": out_run["task_id"]})
    if outcome is not None and not outcome.was_archived:
        await emit("pm.task.archived", {"task_id": out_run["task_id"]})
    return {"activity": out_activity, "run": out_run, "created": written.created,
            "archived": archived, "task": task_now}


async def _task_now(db: Any, user: UserContext, task_id: str) -> dict[str, Any]:
    """The task as the member sees it now, with its agent pill."""
    vis = await resolve_visibility(db, user)
    row = await task_row(db, vis, await load_visible_task(db, vis, task_id))
    await attach_agent_state(db, [row])
    return row


# ── A decision made outside Metorite (WS-55 MCP-G15, task 1567) ─────────────

#: The key of the marker in ``content_metadata`` of the agent's response.
DECIDED_ELSEWHERE = "decided_elsewhere"

#: The stable codes of the refusals. Each detail is ``{"error", "message"}``,
#: and the edge maps the code to its own fixed text (§9.6 rule 13).
OUTSIDE_NOT_YOURS = "run_not_yours"
OUTSIDE_NOT_AWAITING = "run_not_awaiting"
OUTSIDE_NO_QUESTION = "no_open_question"
OUTSIDE_TYPED = "typed_request"
OUTSIDE_SELECTED = "selected_refused"
#: SW-121 rule 6. With ``AGENT_ANSWER_ADDRESSEE_ORGS`` on, a question that
#: names another person than the run's member is not the member's to decide.
OUTSIDE_ADDRESSED = "addressed_question"
OUTSIDE_CODES: tuple[str, ...] = (
    OUTSIDE_NOT_YOURS, OUTSIDE_NOT_AWAITING, OUTSIDE_NO_QUESTION, OUTSIDE_TYPED,
    OUTSIDE_SELECTED, OUTSIDE_ADDRESSED,
)


def _refusal(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"error": code, "message": message})


def typed_question(row: Any) -> bool:
    """True when the elicitation *row* is typed by the server.

    Only the server writes ``content_metadata`` on an elicitation, and no
    request body can carry it (``extra="forbid"``). Today the one kind is the
    archive request of EA-6g (:func:`archive_request_of`). Any later kind
    counts too: only the member answers a typed request, in Metorite.
    """
    return bool(from_jsonb(getattr(row, "content_metadata", None)))


def outside_comment(where: str, decision: str, labels: list[str]) -> str:
    """The timeline text: "Decided outside Metorite (Claude Code chat):
    Approve. <note>". The labels lead. When the decision already starts with
    them, the decision stands alone, so the text never says a label twice."""
    head = f"Decided outside {product_name()} ({where}): "
    picked = ", ".join(labels)
    if not labels or decision.casefold().startswith(picked.casefold()):
        return head + decision
    return f"{head}{picked}. {decision}"


async def _addressed_to_another(db: Any, run: Any, question: Any) -> bool:
    """SW-121 rule 6. True when the flag binds and the run's member may not
    answer *question*: it names another person in ``for``. The agent records
    the decision of its own member, so :func:`_answer_right_of` decides for
    that member, with no role (a connection does not carry its member's rank).
    With the flag off, or with no ``for``, it is false, as on ``main``."""
    org = str(getattr(run, "organization_id", "") or "")
    if addressee_of(question) is None or not answer_addressee_only(org):
        return False
    right = await _answer_right_of(
        db, run, question, str(run.member_email or "").strip().lower(),
        role=False, addressee_only=True)
    return right not in ADDRESSEE_RIGHTS


def _marked_outside(row: Any) -> bool:
    """True when *row* is the response of an outside decision."""
    meta = from_jsonb(row.content_metadata) or {}
    return row.type == "response" and isinstance(meta.get(DECIDED_ELSEWHERE), dict)


@router.post("/agent-runs/{run_id}/outside-decision", status_code=201,
             dependencies=_ENABLED)
async def record_outside_decision(
    run_id: str, payload: OutsideDecisionIn, response: Response,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The agent records a decision that its member made outside Metorite.

    The member can answer the agent's question in another place, such as the
    agent's own chat. Without this route the run stays ``awaiting``, and the
    task keeps asking the member for an answer that the member already gave.

    * **An agent act, never a member prompt.** The route writes one AGENT
      ``response`` through :func:`_write_activity`, the one write path. The
      server sets its ``in_reply_to`` to the open question and its
      ``content_metadata.decided_elsewhere`` (``where``, ``question_id`` and
      ``decision``). So every open-question read finds the question closed:
      ``_OPEN_ELICITATIONS_SQL``, :func:`_newest_open_question` and
      :func:`_has_answered_select`. The event ``agent_outside_decision``
      moves the run ``awaiting`` → ``in_progress``. The response is the
      newest agent activity, so the derived state reads ``working``.
    * **The agent's OWN run.** :func:`may_end_run` decides, the rule of
      Release: the same member and the same client stamp. Else 403
      ``run_not_yours``. A person gets 403: a person answers on the task.
    * **One open question, and not a typed one.** A run that is not
      ``awaiting`` gets 409 ``run_not_awaiting``. A run with no open question
      gets 409 ``no_open_question``. A typed request (EA-6g, and any later
      kind, :func:`typed_question`) gets 409 ``typed_request``: only the
      member answers it, in Metorite.
    * ``selected`` names option ids of that question, by the rule of a
      member's answer (:func:`option_labels`). Else 422 ``selected_refused``.
    * The same ``idempotency_key`` again returns the first response with
      200. A key of another activity gets 409.
    * **The bell** (fix round 1, widened by AP-BUG-3). The move out of
      ``awaiting`` marks the ``agent_question`` rows of the run read for
      every recipient, in the same transaction (:func:`_close_question_bells`,
      inside :func:`_move_run`). So the bell and My Day stop asking. After
      the commit, ``personal.bump_my_day`` moves each cleared member's My Day.

    Fences: ``tests/unit/test_mcp_edge_outside_decision.py`` (R8 and
    database-free).
    """
    run_id = _parse_uuid(run_id, "Agent run")
    _require_write_scope(user)
    via = _agent_via(user)
    if via is None:
        raise HTTPException(
            status_code=403,
            detail=branded("Only an agent records a decision made outside Metorite. "
                   "Answer the question on the task."),
        )
    decision = _clean_body(payload.decision)
    where = " ".join((payload.where or "").replace("\x00", "").split())
    if not decision or not where:
        raise HTTPException(status_code=422, detail="decision and where need text.")
    key = payload.idempotency_key
    async with _tenant_session() as db:
        await _load_visible_run(db, user, run_id)
        run = await _lock_run(db, run_id)
        if not await may_end_run(db, run, user):
            raise _refusal(403, OUTSIDE_NOT_YOURS,
                           "This agent run belongs to another member or another agent client.")
        await check_fix_run(db, run, user)  # FORGE-12 (§9 rule B4)
        replay = await _existing_activity(db, run_id, key)
        if replay is not None:
            if not _marked_outside(replay):
                raise HTTPException(status_code=409, detail=_KEY_USED)
            response.status_code = 200
            out_run = (await _runs_out(db, [run]))[0]
            return {"activity": _activity_out(replay), "run": out_run, "created": False}
        if run.status != "awaiting":
            raise _refusal(409, OUTSIDE_NOT_AWAITING,
                           f"This agent run is {run.status}. No question waits on the member.")
        question = await _newest_open_question(db, run_id)
        if question is None:
            raise _refusal(409, OUTSIDE_NO_QUESTION, "This agent run has no open question.")
        if typed_question(question):
            raise _refusal(409, OUTSIDE_TYPED,
                           branded("Only the member answers this request, on the task in Metorite."))
        if await _addressed_to_another(db, run, question):
            raise _refusal(409, OUTSIDE_ADDRESSED, branded(
                "This question is for another person. Only that person answers it,"
                " on the task in Metorite."))
        labels = _outside_labels(question, payload.selected)
        record: dict[str, Any] = {
            "where": where, "question_id": str(question.id), "decision": decision,
        }
        written = await _write_activity(
            db, run, user, kind="response", key=key,
            body=outside_comment(where, decision, labels),
            event="agent_outside_decision", closes=str(question.id),
            metadata={DECIDED_ELSEWHERE: record},
            extra=({"selected": list(payload.selected), "labels": labels}
                   if payload.selected is not None else None),
        )
        if not written.created:
            response.status_code = 200
        out_run = (await _runs_out(db, [await _load_run(db, run_id)]))[0]
        out_activity = _activity_out(written.activity)
    if written.commented:
        await emit("pm.task.comment_added", {"task_id": out_run["task_id"]})
    # Fix round 1 (P2), widened by AP-BUG-3. The member answered, so each
    # bell row of the question, and the My Day card it makes, went in the
    # move out of `awaiting`. A replay clears nothing, so it moves no My Day.
    await _bump_cleared(user, written.cleared)
    return {"activity": out_activity, "run": out_run, "created": written.created}


def _plan_steps(payload: PlanIn) -> list[dict[str, str]]:
    """The steps as stored: the text with no NUL and no edge space. A step
    that is empty after that is 422."""
    steps: list[dict[str, str]] = []
    for step in payload.steps:
        content = " ".join(step.content.replace("\x00", "").split())
        if not content:
            raise HTTPException(status_code=422, detail="Each plan step needs text.")
        steps.append({"content": content, "status": step.status})
    return steps


@router.put("/agent-runs/{run_id}/plan", dependencies=_ENABLED)
async def set_run_plan(
    run_id: str, payload: PlanIn, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The agent sets the plan of its run (SW-32, task 1049, D140.7).

    * **Replace.** The list is the whole plan. An empty list clears it. Over
      30 steps, a step over 200 characters or an unknown status is 422.
    * **The agent's OWN run.** Only an agent writes it, and
      :func:`may_end_run` refuses another member or another client stamp
      with 403.
      A run that ended is 409, by the status machine. A person gets 403.
    * **A wait.** The activity carries no ``waiting``, so a plan write ends a
      wait of the run (task 1045a). The agent posts its wait after the plan.
    * **A heartbeat.** The call writes one ``action`` activity, with the
      counts as its parameters. The plan itself stays in ``plan``, so the
      step text is in no activity and in no comment.
    * **The topology (SW-115).** A ``topology`` in the body replaces the one
      of the run, in the same write as the plan. No ``topology`` keeps it.
      It goes through the same checks as the plan, so a run of another
      member or another client gets the same 404 or 403.

    Fence: ``tests/unit/test_agent_runs_r8.py`` (the plan tests) and
    ``tests/unit/test_agent_map_r8.py`` (``TestTheLineKinds``).
    """
    run_id = _parse_uuid(run_id, "Agent run")
    _require_write_scope(user)
    if _agent_via(user) is None:
        raise HTTPException(
            status_code=403, detail="Only the agent of a run sets its plan.",
        )
    steps = _plan_steps(payload)
    counts = {
        "steps": str(len(steps)),
        "completed": str(sum(1 for s in steps if s["status"] == "completed")),
        "in_progress": str(sum(1 for s in steps if s["status"] == "inProgress")),
    }
    async with _tenant_session() as db:
        await _load_visible_run(db, user, run_id)
        run = await _lock_run(db, run_id)
        if not await may_end_run(db, run, user):
            raise HTTPException(
                status_code=403,
                detail="This agent run belongs to another member or another agent client.")
        await check_fix_run(db, run, user)  # FORGE-12 (§9 rule B4)
        written = await _write_activity(
            db, run, user, kind="action", key=None, body=None,
            action=PLAN_ACTION, parameters=counts,
        )
        await db.execute(
            text("UPDATE pm_agent_runs SET plan = CAST(:plan AS jsonb),"
                 " topology = COALESCE(CAST(:topology AS text), topology)"
                 " WHERE id = CAST(:rid AS uuid)"),
            {"plan": _jsonb(steps), "topology": payload.topology, "rid": run_id},
        )
        out_run = (await _runs_out(db, [await _load_run(db, run_id)]))[0]
        out_activity = _activity_out(written.activity)
    return {"activity": out_activity, "run": out_run}


def _outside_labels(question: Any, selected: list[str] | None) -> list[str]:
    """The labels of the option ids that the member chose, or ``[]`` with no
    ids. A question with no options gets 422 ``selected_refused``, and so does
    an id that :func:`option_labels` refuses."""
    if selected is None:
        return []
    meta = from_jsonb(question.signal_metadata)
    if question.signal != "select" or not meta:
        raise _refusal(422, OUTSIDE_SELECTED, "selected names options, and this question has none.")
    try:
        return option_labels(meta, selected)
    except HTTPException as exc:
        raise _refusal(422, OUTSIDE_SELECTED, str(exc.detail)) from None


# ── Task 1045b: linked events count as life (agent_coordination.md) ─────────

#: The words of the one line that a linked event writes on each run. The
#: webhook picks a key, and only the pull request number goes in. So the
#: line holds fixed words and a number, and never text from the payload.
LINKED_EVENT_LINES: dict[str, str] = {
    "push": "New commits on PR {pr}.",
    "ci_started": "CI started on PR {pr}.",
    "ci_passed": "CI passed on PR {pr}.",
    "ci_failed": "CI failed on PR {pr}.",
    "ci_ended": "CI ended on PR {pr}.",
}

#: The match of a linked event on ``pm_task_refs``: the pull request by its
#: reference (a push), or by its head commit (a check event).
_LINKED_MATCH: dict[str, str] = {
    "ref": "f.ref = :key",
    "head_sha": "f.head_sha = :key",
}


def _signal_sql(match: str) -> str:
    """Move ``last_signal_at`` of each ``in_progress`` run of a task that a
    GitHub pull request reference links, and return each run once with the
    number of that pull request. ``last_activity_at`` and
    ``last_agent_activity_at`` stay, so the answered rule does not change
    (1045b item 4). The org arm is defence in depth beside FORCE RLS."""
    return (
        "UPDATE pm_agent_runs r SET last_signal_at = clock_timestamp()"
        "  FROM (SELECT DISTINCT ON (lr.id) lr.id, f.ref"
        "          FROM pm_task_refs f"
        "          JOIN pm_agent_runs lr ON lr.task_id = f.task_id"
        "           AND lr.organization_id = f.organization_id"
        "         WHERE f.organization_id = CAST(:org AS uuid)"
        "           AND f.provider = 'github' AND f.kind = 'pull_request'"
        f"          AND {_LINKED_MATCH[match]}"
        "           AND lr.status = 'in_progress' AND lr.task_id IS NOT NULL"
        "         ORDER BY lr.id, f.ref) hit"
        " WHERE r.id = hit.id AND r.status = 'in_progress'"
        " RETURNING r.id, r.task_id, r.member_email, hit.ref"
    )


_NEWEST_BODY_SQL = (
    "SELECT a.content->>'body' AS body, (a.content->>'system') = 'true' AS system"
    "  FROM pm_agent_run_activities a WHERE a.run_id = CAST(:rid AS uuid)"
    " ORDER BY a.seq DESC LIMIT 1"
)


def _pr_number(ref: Any) -> int | None:
    """The number of the pull request reference ``owner/repo#<n>``, or None."""
    tail = str(ref or "").rpartition("#")[2]
    return int(tail) if tail.isdigit() and len(tail) <= 9 else None


async def signal_linked_runs(db: Any, org: str, *, match: str, key: str,
                             event: str) -> int:
    """Task 1045b. A linked event counts as life for each ``in_progress``
    run of a task that references the pull request. *match* is ``ref`` (a
    push, ``owner/repo#<n>``) or ``head_sha`` (a check event). *event* is a
    key of :data:`LINKED_EVENT_LINES`.

    Each run gets ``last_signal_at`` set to now, which renews the lease and
    the stale band (``filters.run_life_at_sql``). Each run also gets ONE
    system line through :func:`_system_activity`, unless its newest
    activity is the same system line, so a burst of check events writes one
    line. Returns the number of runs. Runs in the caller's bound tenant
    session (R5)."""
    words = LINKED_EVENT_LINES[event]
    hits = (await db.execute(text(_signal_sql(match)),
                             {"org": org, "key": key})).fetchall()
    for hit in hits:
        number = _pr_number(hit.ref)
        if number is None:
            continue
        body = words.format(pr=number)
        newest = (await db.execute(text(_NEWEST_BODY_SQL), {"rid": str(hit.id)})).first()
        if newest is not None and newest.system and newest.body == body:
            continue
        await _system_activity(db, hit, actor_email=hit.member_email, via=None, body=body)
    return len(hits)


__all__ = [
    "ACTIVITY_TYPES",
    "ARCHIVE_APPROVE",
    "ARCHIVE_CLOSED_BODY",
    "ARCHIVE_DECLINE",
    "ARCHIVE_OPTIONS",
    "ARCHIVE_REQUEST_KIND",
    "ARCHIVE_REQUEST_TTL",
    "CLOSED_TASK_BODIES",
    "DECIDED_ELSEWHERE",
    "EPHEMERAL_CAP",
    "LINKED_EVENT_LINES",
    "MAX_WAIT_S",
    "OUTSIDE_CODES",
    "OUTSIDE_NOT_AWAITING",
    "OUTSIDE_NOT_YOURS",
    "OUTSIDE_NO_QUESTION",
    "OUTSIDE_SELECTED",
    "OUTSIDE_TYPED",
    "POLL_S",
    "RUN_STATUSES",
    "TASK_HELD",
    "ActivityIn",
    "ArchiveApprovalIn",
    "ArchiveRequestIn",
    "FinishIn",
    "OptionIn",
    "OutsideDecisionIn",
    "ReleaseIn",
    "StartIn",
    "archive_applied_run_ids",
    "archive_request_of",
    "bump_closed_questions",
    "close_archived_run",
    "close_closed_task_run",
    "closed_task_runs",
    "end_runs_of_closed_task",
    "load_run",
    "member_name",
    "option_labels",
    "outside_comment",
    "record_outside_decision",
    "reopen_run_of_reopened_task",
    "signal_linked_runs",
    "transition",
    "typed_question",
    "write_strand_line",
]
