"""The workflow step ``channel.post``: the node type ``channel_post`` (CH-TEAM-2b, task 6008).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, the
CH-TEAM-2 block (decisions 1 to 8) and ``CH-TEAM-2b``.

A workflow posts one literal text, with typed refs, to a team channel. The
workflow owner approves each post, on every run, attended or not.

**The park (decision 1).** The approval node directly above the step parks for
the owner through the owner park path (``park.park_with_decision``), with a
:class:`park.PostPark` card. :func:`park_post` builds the card: the question
names the channel and the text, and the decision payload binds the digest of
the channel id, the exact text, the refs and the reader
(:func:`post_digest`). ``service._park_channel_post`` calls it. It reads no
``AUTO_PARK_ORGS`` and no ``no_person_present``. :func:`org_allowed` opens it.
No broker proposal and no admin-inbox card is filed.

**The resume (CH-TEAM-2b, steps 1 to 5).** :func:`run_post` runs once for the
node, only on the resume of the decided scan (``service.ParkedApproval``):

1. It reads the decision again (``park.approved_post_digest``) and compares
   the digest. A changed digest voids the approval.
2. It resolves the reader (decision 3): ``workflows.owner_email``. No
   ``package_install`` row links a workflow today, so ``run_as`` is never the
   reader yet. It refuses a reader who is not an active member
   (``park._owner_in_org``).
3. ``team_channels.posts.claim_post`` locks the channel row, reads the pause
   key and counts the posts of the UTC day.
4. The claim writes ONE ledger row for the ``(run, node)``. A row that exists
   stops the step, and nothing goes out again.
5. ``adapters.send_to_channel`` sends through the send check, as the reader
   (``run_tools.open_channel_run``). ``adapters.finish_send`` then sends with
   no session open. The row moves to ``sent``, ``failed`` or ``unsure``.

Each refusal fails the node with words that name the reason, so the run
console says why. A refusal after the decision read writes a ``refused`` row.

**Act and report (CH-TEAM-2c, task 6009).** The owner may move one step up
with the level route (``channel_post_level.py``). Before the engine runs,
``service._execute_run`` asks :func:`level_grants`. A step at Act and report,
under an admin cap that allows it, with the stored channel and the stored
digest, gets a :class:`LevelGrant`, and its gate joins
``resolved_approvals``. The grant needs a gate that clears the post and
nothing else (``graph.gate_clears_only``), because each node below a
cleared gate runs. Each other gate parks as above (DW4). A wider scope sets
the level back (``scope_changed``), and a changed channel or digest sets it
back (``config_changed``), at run time and not in publish. :func:`set_back_on_failure` sets each level back after a
failed run. The claim reads the level and the cap again
(:func:`_claim_level`), so a down-move before the claim stops the send. The
ledger row has no decision and the level ``act_and_report``. Each sent post
and each set-back files one report task for the owner
(``park.file_owner_report``).

**The report after the send (CH-TEAM-2e, task 6332).** At Act and report,
the report of a post that went, or may have gone (D131.3), runs as a
detached task (:func:`_spawn_report`). ``_REPORT_TASKS`` holds a strong
reference to it until it ends. The node returns at once, so the node budget
(``NODE_TIMEOUTS["channel_post"]``) never cuts the report, and the report
always runs. A fault only logs ``workflows.channel_post_report_failed``. The
report never runs a second time, because ``park.file_owner_report`` has no
idempotency key. Mira's offer (``channel_post_offer.py``) still runs inside
the node budget, and :func:`after_send_window` gives it its window.

**A restart never loses the report (CH-TEAM-2f, task 6333, migration 792).**
:func:`_report_sent` first takes ``posts.claim_report``, in the same
transaction as ``park.file_owner_report``. No claim, no report. A fault rolls
back the claim and the report together, so the row stays open. A hard crash
after the send leaves the row open too. Then ``scheduler.scan_channel_reports``
finds it after ``REPORT_GRACE`` and calls :func:`report_open_post`, which
takes the same claim. So exactly one of the two files the report.

**The text (decision 5).** The config is literal: :func:`pinned_post` reads
the pinned graph of the run, and it refuses a ``{{`` in any value, as publish
does (``graph._validate_channel_post_config``). No output of an agent node
reaches the text.

**A computed post (CH-TEAM-3b, task 6435).** A config with
``"digest": "standup"`` holds no text. The step computes the text at each
run with ``team_channels.digest.standup_post`` (:func:`compute_digest`):
the org's local date, the working-day gate, ``channel_read_scope`` of the
owner, and one line for each active member of the bound group (owner
answer 5bdbbf8a, 2026-12-22). A day off, a withheld body and a body with no
line end the run with no post, no park and no ledger row. The node result
and the log line ``workflows.channel_post_skipped`` name the reason. A
scope that reads nothing is no skip: it fails the run, as each refusal does
(:data:`DIGEST_REFUSALS`).

* The config of a computed post is :data:`DIGEST_LABELS` of its kind, so
  the digest of the config, the stored level and Mira's offer bind the
  config, and never one day's text.
* At Ask each run, the park binds the exact text in the decision payload
  (``park.POST_TEXT``), and the card shows it. An approval sends that text
  (``park.approved_post_text``), with no new computation.
* The park also binds the org's local date (``park.POST_DAY``). A yes on
  another local date sends nothing: the run fails with
  :data:`DIGEST_STALE`, because the text tells of a past day.
* At Act and report, the step computes the text, sends it, and the report
  after the node holds that exact text (CH-TEAM-2e).
* The node result never holds the text, because a member who reads the run
  may not read each task of it.
* CH-TEAM-3d (task 6437, migration 795): the claim at Act and report writes
  the exact text to ``team_channel_posts.digest_text``, in the INSERT of
  the ``sending`` row, before the send. When the process stops before the
  report, the sweep of CH-TEAM-2f files that text to the owner
  (:func:`swept_post`). A row with no stored text, such as a row from
  before 795, gets the report with no text (:data:`REPORT_NO_DIGEST_TEXT`).

**The palette gate (decision 7).** :func:`run_refusal` is the run door of the
gate. ``service.start_run`` asks it, so each door refuses a run with the step
in an org that :func:`org_allowed` does not open. ``publish.py`` and
``catalog.py`` hold the other two halves.

Rules that must stay true:

* The step never calls ``_broker_write``, ``routes/actions`` or
  ``resolve_session_access`` (D-CHT-2). It is no tool, so it is not in
  ``tools.destructive_action_names()``.
* The org is the org of the run row. The reader is the stored owner. Neither
  comes from node input, a model or a request (R5).

Fences: ``tests/unit/test_workflow_channel_post.py``,
``tests/unit/test_workflow_channel_post_r8.py`` (R8),
``tests/unit/test_workflow_channel_post_ladder.py``,
``tests/unit/test_workflow_channel_post_ladder_r8.py`` (R8),
``tests/unit/test_workflow_channel_post_report_sweep.py``,
``tests/unit/test_workflow_channel_post_report_sweep_r8.py`` (R8),
``tests/unit/test_workflow_channel_post_digest.py`` and
``tests/unit/test_workflow_channel_post_digest_r8.py`` (R8).
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import hashlib
import json
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from acb_common import get_logger, get_settings
from gateway.db import acting_as, session_actor
from gateway.routes.workflows import park, unattended
from gateway.routes.workflows.core import _tenant_session
from gateway.routes.workflows.engine.graph import (
    CHANNEL_POST_DIGESTS,
    CHANNEL_POST_KEYS,
    CHANNEL_POST_TEXT_MAX,
    channel_post_refs,
    gate_clears_only,
    runtime_gate_of,
)
from gateway.routes.workflows.engine.handlers import (
    DEFAULT_NODE_TIMEOUT,
    NODE_TIMEOUTS,
    NodeExecutionError,
)
from sqlalchemy import text

_log = get_logger("gateway.workflows.channel_post")

#: The node type of the step.
NODE_TYPE = "channel_post"

#: The refusals of the step before the decision read. They write no row.
NO_ORG = "no_org"
TEST_RUN = "test_run"
NO_DECISION = "no_decision"
FLAG_OFF = "flag_off"
BAD_GATE = "bad_gate"
BAD_CONFIG = "bad_config"
SPENT = "spent"
#: The refusals after the decision read. Each writes a ``refused`` row.
READER_NOT_IN_ORG = "reader_not_in_org"
NOT_APPROVED = "not_approved"
DIGEST_CHANGED = "digest_changed"
#: The refusal of a computed post when the yes comes on another local date
#: of the org than the park (CH-TEAM-3b). It writes a ``refused`` row.
DIGEST_STALE = "digest_stale"
#: The refusal at Act and report when the claim reads a lower level or cap,
#: or another config, than the gate read (CH-TEAM-2c). It writes a row.
LEVEL_CHANGED = "level_changed"

#: The words of each refusal that a member reads in the run console. Each
#: names the code, so a log search finds it. A code with no entry reads as
#: :func:`refusal_words` says.
_WORDS: dict[str, str] = {
    TEST_RUN: "A Test of the draft cannot post to a team channel. Publish the "
              "workflow and run it. Nothing was sent (test_run).",
    FLAG_OFF: "Team channel posts are not turned on for this organization. "
              "Nothing was sent (flag_off).",
    NOT_APPROVED: "The owner of the workflow did not approve this post. Nothing "
                  "was sent (not_approved).",
    DIGEST_CHANGED: "The post changed after the owner approved it: the channel, "
                    "the text, the refs or the sender. Nothing was sent "
                    "(digest_changed).",
    READER_NOT_IN_ORG: "The owner of the workflow is not an active member of the "
                       "organization. Nothing was sent (reader_not_in_org).",
    "paused": "An admin paused the team channel posts of this organization. "
              "Nothing was sent (paused).",
    "daily_cap": "This channel had its daily cap of posts today. Nothing was "
                 "sent (daily_cap).",
    "duplicate": "This step already tried its post in this run, so nothing was "
                 "sent again (duplicate).",
    "no_channel": "The team channel of this step does not exist in this "
                  "organization. Nothing was sent (no_channel).",
    LEVEL_CHANGED: "The step went back to Ask each run, or an admin lowered the "
                   "cap, before the post went. Nothing was sent (level_changed).",
    "digest_no_scope": "The channel reads no project for the owner of the workflow, "
                       "or it has no policy or group, so the standup cannot post. "
                       "Nothing was sent (digest_no_scope).",
    DIGEST_STALE: "The owner approved this standup on a later day than the day "
                  "of its text, so the text is old. Nothing was sent "
                  "(digest_stale).",
}

#: The words of an end where the mail went, or may have gone. The code
#: follows each, so a log search finds it.
_PARTLY_WORDS = ("The post went to the channel, but the mail server refused some "
                 "addresses. Nothing tries it again")
_UNSURE_WORDS = ("The send stopped with an error, and the post may have gone. It "
                 "counts toward the daily cap, and nothing tries it again")

#: The longest channel title and text in the question of the card.
_TITLE_IN_QUESTION = 40
_TEXT_IN_QUESTION = 60
#: The first lines of the subject task of the card.
SUBJECT_TEXT = (
    "A workflow wants to post to a team channel, and it waits for your answer. "
    "Answer Yes to send this post once, or No to stop the run. If nobody "
    "answers in 7 days, the run stops and nothing is sent."
)


def refusal_words(code: str) -> str:
    """The run-console words of the refusal *code*."""
    from gateway.team_channels.posts import PARTLY_SENT, SEND_ERROR

    if code.startswith(PARTLY_SENT):
        return f"{_PARTLY_WORDS} ({code})."
    if code.startswith(SEND_ERROR):
        return f"{_UNSURE_WORDS} ({code})."
    return _WORDS.get(code, f"The channel post did not go ({code}).")


def org_allowed(organization_id: str | None) -> bool:
    """True when the step may park and run in the org.

    ``TEAM_CHANNELS_ORGS`` opens it (decision 1). ``DECISIONS_ORGS`` must list
    the org too, because only an org of that list answers a decision.
    ``WORKFLOW_UNATTENDED_ORGS`` must list it too, because only the decided
    scan resumes a parked run, and it runs only for a listed org. Without the
    three, a parked post could never resume, so the step refuses first.
    """
    from gateway.routes.projects.decisions import decisions_allowed
    from gateway.team_channels.flags import team_channels_allowed

    org = str(organization_id or "").strip().lower()
    return bool(org) and team_channels_allowed(org) and decisions_allowed(org) \
        and unattended.org_allowed(org)


def post_nodes(serialized: dict[str, Any] | None) -> list[str]:
    """The ids of the ``channel_post`` nodes of a run model. Pure."""
    return [
        str(block.get("id"))
        for block in (serialized or {}).get("blocks") or []
        if str(block.get("type") or "") == NODE_TYPE
    ]


def run_refusal(
    serialized: dict[str, Any] | None, organization_id: str | None, *, test_run: bool,
) -> str | None:
    """The refusal code of a run with a channel post, or None (decision 7).

    None when the run model has no ``channel_post`` node. A Test of the
    draft refuses, and so does an org that :func:`org_allowed` does not open.
    """
    if not post_nodes(serialized):
        return None
    if test_run:
        return TEST_RUN
    if not org_allowed(organization_id):
        return FLAG_OFF
    return None


def post_below(serialized: dict[str, Any] | None, gate: str) -> str | None:
    """The ``channel_post`` node that the approval *gate* clears, or None."""
    for node_id in post_nodes(serialized):
        if runtime_gate_of(serialized or {}, node_id) == gate:
            return node_id
    return None


@dataclass(frozen=True)
class PinnedPost:
    """The literal config of one ``channel_post`` node of the pinned graph.

    *digest* (CH-TEAM-3b) is the kind of a computed post, or None. For such
    a post, *text* is the label of its kind (:data:`DIGEST_LABELS`), until
    :func:`with_text` puts the text of the run in its place."""

    channel_id: str
    text: str
    refs: tuple[tuple[str, str], ...]
    digest: str | None = None


#: The config text of each kind of computed post (CH-TEAM-3b). The digest of
#: the config, the stored level and Mira's offer bind this text, so a change
#: of a label sets each stored level of its kind back (``config_changed``).
#: ``test_workflow_channel_post_digest.py`` holds the keys equal to
#: ``graph.CHANNEL_POST_DIGESTS``.
DIGEST_LABELS: dict[str, str] = {
    "standup": "The daily standup of the bound group. The step writes the text "
               "at each run (digest: standup).",
}


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


def pinned_post(serialized: dict[str, Any] | None, node_id: str) -> PinnedPost | None:
    """The config of *node_id* in the run's pinned graph, or None when it
    breaks the rule of publish: a key that is not of
    ``graph.CHANNEL_POST_KEYS``, a ``{{`` in any value, a channel id that is
    not a UUID, an empty or long text, or a bad ref. The run reads this, and
    never the live draft or node input."""
    for block in (serialized or {}).get("blocks") or []:
        if str(block.get("id")) != node_id or str(block.get("type") or "") != NODE_TYPE:
            continue
        config = block.get("config")
        if not isinstance(config, dict) or set(config) - CHANNEL_POST_KEYS:
            return None
        if any("{{" in s for s in _strings(config)):
            return None
        channel, body = config.get("channel_id"), config.get("text")
        kind = config.get("digest") if "digest" in config else None
        if "digest" in config:
            # CH-TEAM-3b: a closed kind and no text. The label is the text of
            # the config.
            if "text" in config or not isinstance(kind, str) \
                    or kind not in CHANNEL_POST_DIGESTS or kind not in DIGEST_LABELS:
                return None
            body = DIGEST_LABELS[str(kind)]
        refs = channel_post_refs(config.get("refs", []))
        if refs is None or not isinstance(body, str) or not body.strip():
            return None
        if len(body) > CHANNEL_POST_TEXT_MAX:
            return None
        try:
            cid = str(uuid.UUID(str(channel)))
        except ValueError:
            return None
        return PinnedPost(channel_id=cid, text=body, refs=tuple(refs),
                          digest=str(kind) if kind is not None else None)
    return None


# ── CH-TEAM-3b: the computed post ──────────────────────────────────────────

#: The words of each skip of a computed post. Each names the code.
_SKIP_WORDS: dict[str, str] = {
    "not_a_working_day": "Today is not a working day of the organization, so the "
                         "standup did not post (not_a_working_day).",
    "digest_withheld": "The standup could not read the line settings of the "
                       "members, so it did not post (digest_withheld).",
    "digest_empty": "The standup had no line to post, so it did not post "
                    "(digest_empty).",
}
#: The codes of a computed post that fail the run in place of a skip: the
#: config or the channel is wrong, and the owner must see it. A skip is
#: only a code of :data:`_SKIP_WORDS`.
DIGEST_REFUSALS = frozenset({"digest_no_scope", "digest_unknown"})


def skip_words(code: str) -> str:
    """The run-console words of the skip *code* of a computed post."""
    return _SKIP_WORDS.get(code, f"The standup did not post ({code}).")


class DigestSkipped(Exception):
    """A computed post that does not go on this run (CH-TEAM-3b). The park
    raises it, and the run ends with no post and no park."""

    def __init__(self, reason: str, day: str, detail: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        self.day = day
        self.detail = detail


def _now() -> datetime:
    """The clock of a computed post. A test sets it."""
    return datetime.now(UTC)


def with_text(post: PinnedPost, body: str) -> PinnedPost:
    """*post* with the text of this run in place of its label."""
    return dataclasses.replace(post, text=body)


def skip_result(reason: str, day: str) -> dict[str, Any]:
    """The node result of a computed post that did not go. It holds the
    reason and the day, and no member data."""
    return {"sent": False, "skipped": reason, "day": day, "reason": skip_words(reason)}


async def compute_digest(db: Any, post: PinnedPost, reader: str) -> Any:
    """The text of the computed post *post* for this run, or a skip, on
    *db*, a session that binds the run's org (CH-TEAM-3b).

    It returns a ``team_channels.digest.DigestPost``. The reader is the
    stored owner of the workflow, never an input (R5)."""
    from gateway.team_channels.digest import STANDUP, DigestPost, standup_post

    if post.digest != STANDUP:  # pinned_post admits only a known kind
        return DigestPost(day=_now().date(), skip="digest_unknown")
    return await standup_post(db, post.channel_id, reader, now=_now())


def log_skip(run_id: str, node_id: str, *, reason: str, day: str, detail: str = "") -> None:
    """The one log line of a computed post that did not go. It names the
    reason and the day, and no member data."""
    _log.info("workflows.channel_post_skipped", run_id=run_id, node_id=node_id,
              reason=reason, day=day, detail=detail or None)


def post_digest(channel_id: str, text: str, refs: Any, reader: str) -> str:
    """The digest of one post (decision 1): the channel id, the exact text,
    the refs in their order, and the reader. The park binds it, and the step
    computes it again before the send."""
    canon = json.dumps(
        {"channel_id": str(channel_id).lower(), "text": str(text),
         "refs": [[str(k), str(i).lower()] for k, i in refs],
         "reader": str(reader).strip().lower()},
        sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def _base_url() -> str:
    return str(getattr(get_settings(), "app_public_url", "") or "").rstrip("/")


def ref_link(kind: str, record_id: str) -> str:
    """The Metorite record URL of one ref (decision 4). A task opens in
    Projects. A CRM record takes the link of ``retrieval/sources.crm_href``,
    the ONE builder of that link. ``send_check`` types each one again."""
    from gateway.retrieval.sources import CRM_KINDS, crm_href
    from gateway.team_channels.read_scope import TASK_KIND

    if kind == TASK_KIND:
        return f"{_base_url()}/projects?task={record_id}"
    for key, (_noun, _fields, tab, _param) in CRM_KINDS.items():
        if tab == kind:
            return f"{_base_url()}{crm_href(key, record_id)}"
    raise ValueError(f"no link for the ref kind {kind!r}")


def post_text(post: PinnedPost) -> str:
    """The text of the post: the literal text, then one line for each ref
    with its record URL (decision 4)."""
    lines = [post.text.rstrip()]
    lines.extend(f"- {ref_link(kind, rid)}" for kind, rid in post.refs)
    return "\n".join(lines)


def _clip(value: str, limit: int) -> str:
    clean = " ".join(str(value or "").split())
    return clean if len(clean) <= limit else clean[: limit - 1].rstrip() + "…"


def post_question(channel_title: str, text: str) -> str:
    """The question of the card. It names the channel and the start of the
    text, within ``park.QUESTION_MAX``."""
    title = _clip(channel_title, _TITLE_IN_QUESTION) or "a team channel"
    start = _clip(text, _TEXT_IN_QUESTION)
    return f'Post to "{title}": "{start}"?'[: park.QUESTION_MAX]


def post_detail(channel_title: str, post: PinnedPost) -> str:
    """The description of the subject task: the channel, the whole text and
    each ref. The owner approves what this shows."""
    lines = [SUBJECT_TEXT, "", f"Channel: {channel_title}", "", "The post:", post.text]
    if post.refs:
        lines.extend(["", f"Records ({len(post.refs)}):"])
        lines.extend(f"- {ref_link(kind, rid)}" for kind, rid in post.refs)
    return "\n".join(lines)


async def park_post(
    db: Any, *, serialized: dict[str, Any], gate: str, reader: str,
) -> park.PostPark:
    """The card of the gate *gate*, on the caller's ``_run_session(org)``.

    It reads the channel row in the bound org. Raises ``park.ParkRefused``
    with :data:`BAD_CONFIG` or ``no_channel`` when the post cannot go, so
    the gate fails the run with no card.

    A computed post (CH-TEAM-3b) computes its text here. The card shows it,
    and :attr:`park.PostPark.text` carries it to the payload. The digest
    binds the config. A skip raises :class:`DigestSkipped`, and the caller
    ends the run with no park.
    """
    from gateway.team_channels.store import resolve_channel

    node_id = post_below(serialized, gate)
    post = pinned_post(serialized, node_id) if node_id is not None else None
    if post is None:
        raise park.ParkRefused(BAD_CONFIG)
    channel = await resolve_channel(db, post.channel_id)
    if channel is None or channel.state != "active":
        raise park.ParkRefused("no_channel")
    digest = post_digest(post.channel_id, post.text, post.refs, reader)
    if post.digest is not None:
        # CH-TEAM-3b: the card shows the exact text of this run, and the
        # payload binds it. A skip parks nothing.
        outcome = await compute_digest(db, post, reader)
        if outcome.text is None and outcome.skip in DIGEST_REFUSALS:
            raise park.ParkRefused(str(outcome.skip))
        if outcome.text is None:
            raise DigestSkipped(str(outcome.skip), outcome.day.isoformat(),
                                str(getattr(outcome, "detail", "") or ""))
        shown = with_text(post, outcome.text)
        return park.PostPark(
            question=post_question(channel.title, shown.text),
            description=post_detail(channel.title, shown),
            digest=digest, text=shown.text, day=outcome.day.isoformat(),
        )
    return park.PostPark(
        question=post_question(channel.title, post.text),
        description=post_detail(channel.title, post),
        digest=digest,
    )


@dataclass(frozen=True)
class LevelGrant:
    """The gate of one post that the stored level clears (CH-TEAM-2c).

    Only :func:`level_grants` makes one, in ``service._execute_run``, from the
    stored level, the admin cap, the run's pinned graph and the stored
    owner. It names the node, its gate, the channel and the digest that the
    claim checks again (``post_levels.confirm_grant``)."""

    node_id: str
    gate: str
    channel_id: str
    digest: str


def _cleared_by(
    gate: str | None, parked: Any, level: LevelGrant | None, node_id: str,
) -> str | None:
    """``parked`` or ``level``: what clears the gate *gate* of *node_id*, or
    None. The parked decision of the same gate wins."""
    if gate is None:
        return None
    if parked is not None and getattr(parked, "gate", None) == gate:
        return "parked"
    if level is not None and level.node_id == node_id and level.gate == gate:
        return "level"
    return None


def precheck(
    *,
    organization_id: str,
    test_run: bool,
    parked: Any,
    serialized: dict[str, Any] | None,
    node_id: str,
    level: LevelGrant | None = None,
) -> str | None:
    """The refusals before any read, or None. Pure, but for the flag reads.

    Only two paths pass. The resume of the decided scan, with the parked
    decision of the approval directly above this node (CH-TEAM-2b). Or a
    run where the stored level clears that approval (*level*, CH-TEAM-2c).
    Each needs a run with an org, not a Test of the draft, in an org that
    :func:`org_allowed` opens, with a config that keeps the rule of publish.
    """
    if not organization_id:
        return NO_ORG
    if test_run:
        return TEST_RUN
    if parked is None and level is None:
        return NO_DECISION
    if not org_allowed(organization_id):
        return FLAG_OFF
    if _cleared_by(runtime_gate_of(serialized or {}, node_id), parked, level, node_id) is None:
        return BAD_GATE
    if pinned_post(serialized, node_id) is None:
        return BAD_CONFIG
    return None


def _refuse(run_id: str, code: str) -> NodeExecutionError:
    _log.warning("workflows.channel_post_refused", run_id=run_id, reason=code)
    return NodeExecutionError(refusal_words(code))


async def run_post(
    *,
    organization_id: str,
    run_id: str,
    workflow_id: str,
    node_id: str,
    serialized: dict[str, Any] | None,
    parked: Any,
    test_run: bool,
    owner_of: Callable[[str, str], Awaitable[tuple[str, str]]],
    spent: set[str],
    levels: dict[str, LevelGrant] | None = None,
) -> dict[str, Any]:
    """Run the step *node_id* once (CH-TEAM-2b, steps 1 to 5).

    *owner_of* is ``service._workflow_owner``: the stored owner, read in the
    org of the run. *spent* is the set of gates of this execution that a post
    used, so one decision clears one post. Raises ``NodeExecutionError`` with
    the words of :func:`refusal_words` on each refusal.

    *levels* (CH-TEAM-2c) holds the gates that the stored level cleared. Such
    a post has no decision. The claim reads the level and the cap again
    (:func:`_claim_level`), the row has the level ``act_and_report``, and a
    sent post files one report task for the owner.
    """
    from acb_common.db import bind_tenant, release_tenant
    from gateway.team_channels import post_levels, posts

    started = time.monotonic()  # the node budget runs from here (the offer)
    org = str(organization_id or "").strip().lower()
    level = (levels or {}).get(node_id)
    code = precheck(organization_id=org, test_run=test_run, parked=parked,
                    serialized=serialized, node_id=node_id, level=level)
    gate = runtime_gate_of(serialized or {}, node_id) or ""
    if code is None and gate in spent:
        code = SPENT
    if code is not None:
        raise _refuse(run_id, code)
    spent.add(gate)
    by_level = _cleared_by(gate, parked, level, node_id) == "level"
    post = pinned_post(serialized, node_id)
    if post is None:  # precheck read the same config, so this does not happen
        raise _refuse(run_id, BAD_CONFIG)
    _, reader = await owner_of(workflow_id, org)
    digest = post_digest(post.channel_id, post.text, post.refs, reader)
    # CH-TEAM-3b: the post that goes. A literal post sends its config. A
    # computed post at Act and report computes its text now. At Ask each
    # run, the claim reads the approved text (``_claim_text``).
    sent_post = post
    if by_level and post.digest is not None:
        outcome = await _level_digest(org, post, reader)
        if outcome.text is None and outcome.skip in DIGEST_REFUSALS:
            _log.warning("workflows.channel_post_digest_refused", run_id=run_id,
                         reason=outcome.skip, detail=outcome.detail or None)
            raise _refuse(run_id, str(outcome.skip))
        if outcome.text is None:
            log_skip(run_id, node_id, reason=str(outcome.skip), day=outcome.day.isoformat(),
                     detail=outcome.detail)
            return skip_result(str(outcome.skip), outcome.day.isoformat())
        sent_post = with_text(post, outcome.text)
    facts = posts.PostFacts(
        organization_id=org, channel_id=post.channel_id, workflow_id=workflow_id,
        run_id=run_id, node_id=node_id, reader=reader,
        decision_id=None if by_level else parked.decision_id, digest=digest,
        level=post_levels.ACT_AND_REPORT if by_level else post_levels.ASK_EACH_RUN,
        # CH-TEAM-3d: the claim keeps the computed text for the sweep. A
        # literal post keeps none, because its config holds the text.
        digest_text=sent_post.text if by_level and post.digest is not None else None)
    token = bind_tenant(org)
    claimed = False
    try:
        claim, sent_post = await _claim_for(facts, parked, sent_post, by_level=by_level)
        if not claim.may_send:
            raise _refuse(run_id, claim.reason)
        claimed = True
        result = await _send(facts, sent_post, claim, posts)
    except asyncio.CancelledError:
        # A cancel after the claim leaves the row unsure: the mail may have
        # gone. At Act and report, the owner gets that report (D131.3).
        if by_level and claimed:
            with contextlib.suppress(Exception):
                await asyncio.shield(_report_sent(facts, sent_post, unsure=True))
        raise
    finally:
        release_tenant(token)
    if by_level:
        state = posts.settle_state(bool(result.sent), str(result.reason or ""))
        if state in (posts.SENT, posts.UNSURE):
            # CH-TEAM-2e: the report runs after the node, as a detached task,
            # so the node budget never cuts it and never skips it (D131.3).
            _spawn_report(facts, sent_post, unsure=state == posts.UNSURE)
    if not result.sent:
        raise _refuse(run_id, str(result.reason or "failed"))
    removed = len(result.verdict.removed) if result.verdict is not None else 0
    _log.info("workflows.channel_post_sent", run_id=run_id, post_id=claim.post_id,
              removed=removed, level=facts.level)
    if not by_level:
        # CH-TEAM-2d-2: after an approved post went, Mira may offer the next
        # level. It never raises, and a fault files nothing. It uses only the
        # rest of the node budget, so the node timeout never cuts it and a
        # post that went never fails the run.
        from gateway.routes.workflows.channel_post_offer import offer_next_level

        await offer_next_level(
            organization_id=org, workflow_id=workflow_id, node_id=node_id, gate=gate,
            digest=digest, channel_id=post.channel_id, text=post.text, started=started)
    out: dict[str, Any] = {"sent": True, "post_id": claim.post_id,
                           "channel_id": post.channel_id, "refs_removed": removed,
                           "level": facts.level}
    if post.digest is not None:
        out["digest"] = post.digest  # the kind only: the text stays out (CH-TEAM-3b)
    return out


async def _claim(facts: Any, parked: Any, posts: Any) -> Any:
    """Steps 1 to 4 in ONE transaction of the run's org. A refusal after the
    decision read writes its ``refused`` row in the same transaction."""
    async with _tenant_session(facts.organization_id) as db:
        if not await park._owner_in_org(db, facts.reader, facts.organization_id):
            return await posts.record_refused(db, facts, READER_NOT_IN_ORG)
        approved = await park.approved_post_digest(
            db, organization_id=facts.organization_id, owner=facts.reader,
            decision_id=parked.decision_id, run_id=facts.run_id,
            pause_id=parked.pause_id)
        if approved is None:
            return await posts.record_refused(db, facts, NOT_APPROVED)
        if approved != facts.digest:
            return await posts.record_refused(db, facts, DIGEST_CHANGED)
        return await posts.claim_post(db, facts)


async def _level_digest(org: str, post: PinnedPost, reader: str) -> Any:
    """The text of a computed post at Act and report, computed now, in its
    own session of the run's org (CH-TEAM-3b)."""
    async with _tenant_session(org) as db:
        return await compute_digest(db, post, reader)


async def _claim_for(
    facts: Any, parked: Any, post: PinnedPost, *, by_level: bool,
) -> tuple[Any, PinnedPost]:
    """The claim of the path of this post, and the post that may go.

    At Act and report: :func:`_claim_level`. A computed post at Ask each
    run: :func:`_claim_text`, and the post takes the approved text. Each
    other post: :func:`_claim`."""
    from gateway.team_channels import post_levels, posts

    if by_level:
        return await _claim_level(facts, posts, post_levels), post
    if post.digest is not None:
        claim, approved_text = await _claim_text(facts, parked, posts)
        if claim.may_send:
            return claim, with_text(post, str(approved_text))
        return claim, post
    return await _claim(facts, parked, posts), post


async def _claim_text(facts: Any, parked: Any, posts: Any) -> tuple[Any, str | None]:
    """The claim of a computed post at Ask each run (CH-TEAM-3b), in ONE
    transaction of the run's org: the steps of :func:`_claim`, and the read
    of the approved text (``park.approved_post_text``) before the claim. A
    decision with no text refuses as :data:`NOT_APPROVED` and writes a
    ``refused`` row. The text is never computed again here.

    The text is true only on the org's local date of the park
    (``park.approved_post_day``). A yes on another local date, or a
    decision with no date, refuses as :data:`DIGEST_STALE`. On the same
    date, the exact approved text goes."""
    async with _tenant_session(facts.organization_id) as db:
        if not await park._owner_in_org(db, facts.reader, facts.organization_id):
            return await posts.record_refused(db, facts, READER_NOT_IN_ORG), None
        keys = {"organization_id": facts.organization_id, "owner": facts.reader,
                "decision_id": parked.decision_id, "run_id": facts.run_id,
                "pause_id": parked.pause_id}
        approved = await park.approved_post_digest(db, **keys)
        approved_text = await park.approved_post_text(db, **keys)
        if approved is None or not approved_text:
            return await posts.record_refused(db, facts, NOT_APPROVED), None
        if approved != facts.digest:
            return await posts.record_refused(db, facts, DIGEST_CHANGED), None
        if await park.approved_post_day(db, **keys) != await _today(db):
            return await posts.record_refused(db, facts, DIGEST_STALE), None
        return await posts.claim_post(db, facts), approved_text


async def _today(db: Any) -> str:
    """The org's local date now, as ``YYYY-MM-DD``, on *db*, a session that
    binds the run's org (CH-TEAM-3b)."""
    from gateway.team_channels.digest import local_day
    from gateway.work_schedule import load_policy

    return local_day(await load_policy(db), _now()).isoformat()


async def _claim_level(facts: Any, posts: Any, post_levels: Any) -> Any:
    """The claim at Act and report (CH-TEAM-2c), in ONE transaction of the
    run's org. It reads the level and the cap again under FOR SHARE, so a
    down-move that commits first stops the send (``level_changed``). The
    digest binds the reader, so a new owner stops it too."""
    async with _tenant_session(facts.organization_id) as db:
        if not await park._owner_in_org(db, facts.reader, facts.organization_id):
            return await posts.record_refused(db, facts, READER_NOT_IN_ORG)
        if not await post_levels.confirm_grant(
                db, workflow_id=facts.workflow_id, node_id=facts.node_id,
                channel_id=facts.channel_id, digest=facts.digest):
            return await posts.record_refused(db, facts, LEVEL_CHANGED)
        return await posts.claim_post(db, facts)


async def _send(facts: Any, post: PinnedPost, claim: Any, posts: Any) -> Any:
    """Step 5: the send as the reader, then the row to its end state.

    The checks run in their own session, and the send runs with no session
    open (:func:`_deliver`). The ``sending`` row committed before
    it, so a crash during the send leaves a row that counts and that a
    resume never sends again (B8). ``posts.settle_state`` names the end
    state, so each outcome where the mail may have gone still counts.

    The engine cancels the node at its timeout. ``CancelledError`` is no
    ``Exception``, so a separate branch moves the row to ``unsure``
    (``cancelled``) and raises the cancel again. When the last write fails,
    the row stays ``sending``. It still counts, and the unique key stops a
    second send.
    """
    from gateway.team_channels.email_adapter import ensure_email_adapter

    ensure_email_adapter()
    try:
        result = await _deliver(facts, post)
        async with _tenant_session(facts.organization_id) as db:
            await posts.finish_post(db, claim.post_id, sent=bool(result.sent),
                                    reason=str(result.reason or ""))
    except asyncio.CancelledError:
        await _settle_cancelled(facts, claim, posts)
        raise
    return result


async def _deliver(facts: Any, post: PinnedPost) -> Any:
    """Open the channel run of the reader and send through the seam. The
    session closes before ``finish_send``, so no session is open while the
    mailbox signs in and sends (EM-T4a-4 slice 4d). A raise after the claim
    gives ``send_error:<class>``, because the mail may have gone (B8)."""
    from gateway.team_channels.adapters import SendResult, finish_send, send_to_channel
    from gateway.team_channels.posts import SEND_ERROR
    from gateway.team_channels.run_tools import open_channel_run

    try:
        async with _tenant_session(facts.organization_id) as db:
            run = await open_channel_run(db, post.channel_id, facts.reader)
            if run is None:
                return SendResult(False, "no_channel")
            for kind, rid in post.refs:
                run.pin.returned[rid] = kind
            checked = await send_to_channel(db, run, post_text(post))
        return await finish_send(checked)
    except Exception as exc:
        # The mail may have gone (B8). The row says unsure and counts, and
        # nothing tries the send again.
        return SendResult(False, f"{SEND_ERROR}{type(exc).__name__}")


async def _settle_cancelled(facts: Any, claim: Any, posts: Any) -> None:
    """Move the ``sending`` row of a cancelled send to ``unsure``. The write
    runs shielded, so a second cancel does not stop it. A fault leaves the
    row ``sending``, and that row counts too."""

    async def _write() -> None:
        async with _tenant_session(facts.organization_id) as db:
            await posts.finish_post(db, claim.post_id, sent=False, reason=posts.CANCELLED)

    try:
        await asyncio.shield(_write())
    except Exception:
        _log.warning("workflows.channel_post_cancel_unsettled", post_id=claim.post_id)


# ── CH-TEAM-2c: the level, the set-back and the report ──────────────────────

#: The first lines of the report of a post at Act and report.
REPORT_SENT_TEXT = (
    "A workflow posted to a team channel with no approval, because its step "
    "is at Act and report. A sent mail cannot come back. To approve each post "
    "again, move the step back to Ask each run."
)
#: The first lines of the report of a post at Act and report whose send
#: ended ``unsure``: a raise or a cancel after the claim.
REPORT_UNSURE_TEXT = (
    "A workflow tried to post to a team channel with no approval, because its "
    "step is at Act and report. The send did not end clearly, so the mail may "
    "have gone. Look in the channel before you send the post again."
)
#: The words of each reason to set a level back (D131.6).
_SET_BACK_WORDS: dict[str, str] = {
    "run_failed": "A run of the workflow failed.",
    "config_changed": "The channel, the text, the refs or the owner of the step "
                      "changed after you moved it to Act and report.",
    "scope_changed": "A step now runs beside the post or after it, under the same "
                     "approval. Act and report clears the post only.",
}


def report_sent_title(channel_title: str, text: str) -> str:
    """The title of the report of a sent post."""
    title = _clip(channel_title, _TITLE_IN_QUESTION) or "a team channel"
    return f'Posted to "{title}": "{_clip(text, _TEXT_IN_QUESTION)}"'


def report_unsure_title(channel_title: str, text: str) -> str:
    """The title of the report of a post that may have gone."""
    title = _clip(channel_title, _TITLE_IN_QUESTION) or "a team channel"
    return f'May have posted to "{title}": "{_clip(text, _TEXT_IN_QUESTION)}"'


def report_sent_detail(channel_title: str, post: PinnedPost, *, unsure: bool = False) -> str:
    """The description of the report of a sent post, or of a post that may
    have gone (*unsure*): the channel, the whole text and each ref."""
    head = REPORT_UNSURE_TEXT if unsure else REPORT_SENT_TEXT
    lines = [head, "", f"Channel: {channel_title}", "", "The post:", post.text]
    if post.refs:
        lines.extend(["", f"Records ({len(post.refs)}):"])
        lines.extend(f"- {ref_link(kind, rid)}" for kind, rid in post.refs)
    return "\n".join(lines)


def set_back_title(workflow_name: str) -> str:
    """The title of the report of a set-back."""
    return f'Each post of "{_clip(workflow_name, 60) or "a workflow"}" asks you again'


def set_back_detail(workflow_name: str, node_id: str, reason: str) -> str:
    """The description of the report of a set-back. It names the reason."""
    why = _SET_BACK_WORDS.get(reason, "The level went back.")
    return "\n".join([
        f'The step "{node_id}" of the workflow "{workflow_name}" is at Ask each run '
        "again. Each post now waits for your approval.",
        "",
        f"Why: {why} ({reason})",
    ])


async def _report_sent(facts: Any, post: PinnedPost, *, unsure: bool = False) -> None:
    """One report task for the owner after a post at Act and report went,
    or may have gone (*unsure*, D131.3). It never raises: the post went, or
    may have gone, so a failed report only logs.

    CH-TEAM-2f: it takes ``posts.claim_report`` first, in the transaction of
    the report. When the claim changes no row, the sweep or another caller
    filed the report, so this files nothing and bumps nothing. A fault rolls
    back the claim with the report, and the sweep files it later."""
    from gateway.team_channels import posts
    from gateway.team_channels.store import resolve_channel

    try:
        who = park.asker(facts.workflow_id)
        async with acting_as(who), _tenant_session(facts.organization_id) as db:
            if not await posts.claim_report(db, facts.run_id, facts.node_id):
                _log.info("workflows.channel_post_report_taken", run_id=facts.run_id)
                return
            channel = await resolve_channel(db, post.channel_id)
            title = channel.title if channel is not None else "a team channel"
            name = report_unsure_title if unsure else report_sent_title
            await park.file_owner_report(
                db, owner=facts.reader, title=name(title, post.text),
                description=report_sent_detail(title, post, unsure=unsure))
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        _log.warning("workflows.channel_post_report_failed", run_id=facts.run_id,
                     error=type(exc).__name__)
        return
    await park.bump_owner_my_day(facts.organization_id, facts.reader)


# ── CH-TEAM-2f: the report of an open row, for the sweep ────────────────────

#: The words of a swept report with no post text: the workflow is gone, or
#: its pinned post no longer gives the digest of the row.
REPORT_NO_TEXT = (
    "The post text is not shown here, because the workflow or its version "
    "changed after the run. Look in the channel to read the post."
)
#: The words of a swept report of a computed post whose row holds no
#: ``digest_text`` (CH-TEAM-3b): a row from before migration 795. The
#: report names the channel and the run only. A row with the text gets the
#: text (CH-TEAM-3d).
REPORT_NO_DIGEST_TEXT = (
    "The text of this post was written at the run, and the run keeps no copy "
    "of it. Look in the channel to read the post."
)

_RUN_OF_ROW_SQL = (
    "SELECT id, workflow_id, version FROM workflow_runs "
    "WHERE id = CAST(:id AS uuid) "
    "AND organization_id = CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"
)


async def _computed_row(db: Any, row: Any) -> bool:
    """True when the open ledger row *row* is of a computed post
    (CH-TEAM-3b). A run that is gone reads as False."""
    from gateway.routes.workflows.runs import _pinned_graph

    run = (await db.execute(text(_RUN_OF_ROW_SQL), {"id": str(row.run_id)})).fetchone()
    if run is None:
        return False
    post = pinned_post(await _pinned_graph(db, run), str(row.node_id))
    return post is not None and post.digest is not None


def report_run_title(channel_title: str, run_id: str, *, unsure: bool) -> str:
    """The title of a swept report with no post text. It names the channel
    and the run."""
    title = _clip(channel_title, _TITLE_IN_QUESTION) or "a team channel"
    head = "May have posted to" if unsure else "Posted to"
    return f'{head} "{title}" in the run {str(run_id)[:8]}'


def report_run_detail(channel_title: str, run_id: str, *, unsure: bool,
                      computed: bool = False) -> str:
    """The description of a swept report with no post text: the channel,
    the run, and the words that say the post went or may have gone. A
    *computed* post (CH-TEAM-3b) says why it has no text."""
    head = REPORT_UNSURE_TEXT if unsure else REPORT_SENT_TEXT
    why = REPORT_NO_DIGEST_TEXT if computed else REPORT_NO_TEXT
    return "\n".join([head, "", f"Channel: {channel_title}", f"Run: {run_id}", "",
                      why])


async def swept_post(db: Any, row: Any) -> PinnedPost | None:
    """The post of the open ledger row *row*, or None (CH-TEAM-2f).

    It reads the ``workflow_runs`` row of ``row.run_id`` in the bound org,
    then ``runs._pinned_graph``, then :func:`pinned_post`. It gives the post
    only when :func:`post_digest` with ``row.reader`` equals
    ``row.post_digest``. A run that is gone, a step that is gone and a
    changed text, ref, channel or owner all give None.

    A computed post (CH-TEAM-3b) gives the post with ``row.digest_text``,
    the exact text that the claim stored before the send (CH-TEAM-3d). A
    row with no stored text gives None.

    The stored text counts only after the run read and the digest check
    pass. A run that is gone gives None, so the report has no text. That
    fails closed: no check then ties the text to the reader and the step.

    *row* is the read of ``posts.open_reports`` from before the claim. The
    claim clears the column, so this reads the text from *row* and never
    from the table."""
    from gateway.routes.workflows.runs import _pinned_graph

    run = (await db.execute(text(_RUN_OF_ROW_SQL), {"id": str(row.run_id)})).fetchone()
    if run is None:
        return None
    post = pinned_post(await _pinned_graph(db, run), str(row.node_id))
    if post is None:
        return None
    if post_digest(post.channel_id, post.text, post.refs, str(row.reader)) != str(row.post_digest):
        return None
    if post.digest is not None:
        # CH-TEAM-3b: the config holds the label, not the text that went.
        # CH-TEAM-3d: the ledger row holds that text, from the claim.
        stored = getattr(row, "digest_text", None)
        return with_text(post, str(stored)) if stored else None
    return post


async def report_open_post(db: Any, row: Any) -> bool:
    """Claim and file the report of the open ledger row *row* on *db*, the
    tenant session of the org of the row (CH-TEAM-2f). True when this call
    filed the report.

    ``posts.claim_report`` comes first. When it changes no row, the run or
    another sweep filed the report, so this reads nothing more and files
    nothing. A ``sent`` row gets the words of a sent post. An ``unsure`` or
    ``sending`` row gets the words of a post that may have gone. The owner
    is the ``reader`` of the row, never an input. Nothing here commits, and
    a raise rolls back the claim with the report. The caller bumps My Day
    after its commit.

    A reader who is no longer an active member of the org
    (``park._owner_in_org``) gets no report. The claim stays, so the row
    closes and the next sweep does not read it again. The log names the run
    and never the email."""
    from gateway.team_channels import posts
    from gateway.team_channels.store import resolve_channel

    run_id, node_id = str(row.run_id), str(row.node_id)
    if not await posts.claim_report(db, run_id, node_id):
        return False
    org = str(row.organization_id).strip().lower()
    if not await park._owner_in_org(db, str(row.reader), org):
        _log.info("workflows.channel_post_report_reader_gone", run_id=run_id)
        return False
    channel = await resolve_channel(db, row.channel_id)
    title = channel.title if channel is not None else "a team channel"
    unsure = str(row.state) != posts.SENT
    post = await swept_post(db, row)
    if post is None:
        name = report_run_title(title, run_id, unsure=unsure)
        detail = report_run_detail(title, run_id, unsure=unsure,
                                   computed=await _computed_row(db, row))
    else:
        name = (report_unsure_title if unsure else report_sent_title)(title, post.text)
        detail = report_sent_detail(title, post, unsure=unsure)
    async with session_actor(db, park.asker(str(row.workflow_id))):
        await park.file_owner_report(db, owner=str(row.reader), title=name, description=detail)
    _log.info("workflows.channel_post_report_swept", run_id=run_id, state=str(row.state),
              with_text=post is not None)
    return True


def after_send_window(started: float, *, cap: float, margin: float,
                      now: float | None = None) -> float:
    """The seconds that a step after the send may use inside the node
    budget: the offer (CH-TEAM-2e). *started* is the ``time.monotonic()`` of the start
    of the post node. The window is the rest of the node budget less
    *margin*, and at most *cap*. It is below zero when the budget is gone."""
    budget = NODE_TIMEOUTS.get("channel_post", DEFAULT_NODE_TIMEOUT)
    used = (time.monotonic() if now is None else now) - started
    return min(cap, budget - used - margin)


#: Strong references to the detached reports at Act and report (CH-TEAM-2e).
#: A bare ``create_task`` result can be garbage-collected while it runs.
_REPORT_TASKS: set[asyncio.Task[None]] = set()
#: The name of each detached report task starts with this text.
REPORT_TASK_PREFIX = "channel-post-report:"


def _spawn_report(facts: Any, post: PinnedPost, *, unsure: bool) -> asyncio.Task[None]:
    """Start :func:`_report_detached` as a task that the node does not wait
    for. ``_REPORT_TASKS`` holds it until it ends (the idiom of
    ``notes.recordings._spawn_pipeline``)."""
    task = asyncio.create_task(_report_detached(facts, post, unsure=unsure),
                               name=f"{REPORT_TASK_PREFIX}{facts.run_id}")
    _REPORT_TASKS.add(task)
    task.add_done_callback(_REPORT_TASKS.discard)
    return task


def live_report_count() -> int:
    """The held report tasks of this process that still run. The restart
    drain (``routes.drain``) waits for them, because a cut report cannot
    run again."""
    return sum(1 for task in _REPORT_TASKS if not task.done())


async def _report_detached(facts: Any, post: PinnedPost, *, unsure: bool) -> None:
    """:func:`_report_sent` after the node returned. It never raises, and it
    never runs the report a second time after a fault, because
    ``park.file_owner_report`` has no idempotency key. A fault, or a cancel
    at shutdown, only logs."""
    try:
        await _report_sent(facts, post, unsure=unsure)
    except (Exception, asyncio.CancelledError) as exc:
        _log.warning("workflows.channel_post_report_failed", run_id=facts.run_id,
                     unsure=unsure, error=type(exc).__name__)


async def set_back(
    db: Any, *, workflow_id: str, workflow_name: str, node_id: str, owner: str,
    reason: str, by: str | None = None,
) -> bool:
    """Write Ask each run for *node_id* with *reason*, and file one report
    task for *owner* in a SAVEPOINT. True when the level moved. A failed
    report keeps the set-back. An empty *owner* files no report. *by* is the
    member who moved it, or None for the run (``system:workflow:<id>``).
    Nothing here commits, and the caller bumps My Day after its commit."""
    from gateway.team_channels import post_levels

    moved = await post_levels.set_back(
        db, workflow_id=workflow_id, node_id=node_id, by=by or park.asker(workflow_id),
        reason=reason)
    if moved is None:
        return False
    _log.info("workflows.channel_post_level_set_back", workflow_id=workflow_id,
              node_id=node_id, reason=reason)
    if owner:
        try:
            # A member who moved it is the actor already. Else the run acts.
            async with db.begin_nested(), (
                contextlib.nullcontext() if by
                else session_actor(db, park.asker(workflow_id))
            ):
                await park.file_owner_report(
                    db, owner=owner, title=set_back_title(workflow_name),
                    description=set_back_detail(workflow_name, node_id, reason))
        except Exception as exc:
            _log.warning("workflows.channel_post_set_back_report_failed",
                         workflow_id=workflow_id, error=type(exc).__name__)
    return True


async def level_grants(
    *,
    organization_id: str | None,
    workflow_id: str,
    workflow_name: str,
    serialized: dict[str, Any] | None,
    parked: Any,
    test_run: bool,
    owner_of: Callable[[str, str], Awaitable[tuple[str, str]]],
) -> dict[str, LevelGrant]:
    """The posts of this run that the stored level clears (CH-TEAM-2c).

    ``service._execute_run`` calls it before the engine runs, and it adds
    the gate of each grant to ``resolved_approvals``. Then EACH node below
    the gate runs, so a grant needs the post-only scope of the run's pinned
    graph (``graph.gate_clears_only``, D131.3). A grant also needs a stored
    level of Act and report, a cap that allows it, the stored channel, and
    the stored digest (``post_levels.choose``). A wider scope sets the level
    back (``scope_changed``), and a changed channel or digest sets it back
    (``config_changed``). Then the gate parks as in CH-TEAM-2b. The check
    runs here, at run time, so a new version with a new branch under the
    gate parks too.

    It never raises. A fault gives no grant, so each gate parks (fail
    closed). A run with no org, a Test of the draft, a run with no post and
    an org that :func:`org_allowed` does not open read nothing.
    """
    from gateway.team_channels import post_levels

    org = str(organization_id or "").strip().lower()
    nodes = post_nodes(serialized)
    if not org or test_run or not nodes or not org_allowed(org):
        return {}
    grants: dict[str, LevelGrant] = {}
    moved = False
    try:
        _, owner = await owner_of(workflow_id, org)
        async with _tenant_session(org) as db:
            stored = await post_levels.read_levels(db, workflow_id)
            if any(s.level == post_levels.ACT_AND_REPORT for s in stored.values()):
                cap = (await post_levels.read_cap(db)).level
                for node_id in nodes:
                    gate = runtime_gate_of(serialized or {}, node_id)
                    if gate is None or _cleared_by(gate, parked, None, node_id) == "parked":
                        continue
                    post = pinned_post(serialized, node_id)
                    digest = post_digest(post.channel_id, post.text, post.refs, owner) \
                        if post is not None else None
                    choice = post_levels.choose(
                        stored.get(node_id), cap,
                        channel_id=post.channel_id if post is not None else None,
                        digest=digest,
                        post_only=gate_clears_only(serialized or {}, node_id))
                    if choice.grant and post is not None and digest is not None:
                        grants[node_id] = LevelGrant(node_id=node_id, gate=gate,
                                                     channel_id=post.channel_id, digest=digest)
                    elif choice.set_back is not None:
                        moved = await set_back(
                            db, workflow_id=workflow_id, workflow_name=workflow_name,
                            node_id=node_id, owner=owner, reason=choice.set_back) or moved
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # fail closed: each gate parks
        _log.warning("workflows.channel_post_level_read_failed", workflow_id=workflow_id,
                     error=type(exc).__name__)
        return {}
    if moved:
        await park.bump_owner_my_day(org, owner)
    return grants


async def set_back_on_failure(
    *,
    organization_id: str | None,
    workflow_id: str,
    workflow_name: str,
    serialized: dict[str, Any] | None,
    status: str,
    test_run: bool,
    owner_of: Callable[[str, str], Awaitable[tuple[str, str]]],
) -> int:
    """Set each level of the workflow back to Ask each run after a failed
    run (D131.6). ``service._execute_run`` calls it beside
    ``evaluate_automation_health``. Returns the count of levels that moved.

    Only a ``failed`` run of a workflow with the step, with an org and not a
    Test of the draft, reads anything. It never raises: the run already
    ended, and a fault only logs.
    """
    from gateway.team_channels import post_levels

    org = str(organization_id or "").strip().lower()
    if status != "failed" or test_run or not org or not post_nodes(serialized):
        return 0
    moved = 0
    owner = ""
    try:
        try:
            _, owner = await owner_of(workflow_id, org)
        except Exception:  # the set-back still runs, with no report
            owner = ""
        async with _tenant_session(org) as db:
            stored = await post_levels.read_levels(db, workflow_id)
            for node_id, row in sorted(stored.items()):
                if row.level != post_levels.ACT_AND_REPORT:
                    continue
                if await set_back(db, workflow_id=workflow_id, workflow_name=workflow_name,
                                   node_id=node_id, owner=owner,
                                   reason=post_levels.RUN_FAILED):
                    moved += 1
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        _log.warning("workflows.channel_post_set_back_failed", workflow_id=workflow_id,
                     error=type(exc).__name__)
        return 0
    if moved and owner:
        await park.bump_owner_my_day(org, owner)
    return moved
