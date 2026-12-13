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
   (``run_tools.open_channel_run``). The row moves to ``sent`` or ``failed``.

Each refusal fails the node with words that name the reason, so the run
console says why. A refusal after the decision read writes a ``refused`` row.

**The text (decision 5).** The config is literal: :func:`pinned_post` reads
the pinned graph of the run, and it refuses a ``{{`` in any value, as publish
does (``graph._validate_channel_post_config``). No output of an agent node
reaches the text.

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

Fences: ``tests/unit/test_workflow_channel_post.py`` and
``tests/unit/test_workflow_channel_post_r8.py`` (R8).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from acb_common import get_logger, get_settings
from gateway.routes.workflows import park, unattended
from gateway.routes.workflows.core import _tenant_session
from gateway.routes.workflows.engine.graph import (
    CHANNEL_POST_KEYS,
    CHANNEL_POST_TEXT_MAX,
    channel_post_refs,
    runtime_gate_of,
)
from gateway.routes.workflows.engine.handlers import NodeExecutionError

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
    """The literal config of one ``channel_post`` node of the pinned graph."""

    channel_id: str
    text: str
    refs: tuple[tuple[str, str], ...]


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
        refs = channel_post_refs(config.get("refs", []))
        if refs is None or not isinstance(body, str) or not body.strip():
            return None
        if len(body) > CHANNEL_POST_TEXT_MAX:
            return None
        try:
            cid = str(uuid.UUID(str(channel)))
        except ValueError:
            return None
        return PinnedPost(channel_id=cid, text=body, refs=tuple(refs))
    return None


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
    """
    from gateway.team_channels.store import resolve_channel

    node_id = post_below(serialized, gate)
    post = pinned_post(serialized, node_id) if node_id is not None else None
    if post is None:
        raise park.ParkRefused(BAD_CONFIG)
    channel = await resolve_channel(db, post.channel_id)
    if channel is None or channel.state != "active":
        raise park.ParkRefused("no_channel")
    return park.PostPark(
        question=post_question(channel.title, post.text),
        description=post_detail(channel.title, post),
        digest=post_digest(post.channel_id, post.text, post.refs, reader),
    )


def precheck(
    *,
    organization_id: str,
    test_run: bool,
    parked: Any,
    serialized: dict[str, Any] | None,
    node_id: str,
) -> str | None:
    """The refusals before any read, or None. Pure, but for the flag reads.

    Only the resume of the decided scan passes: a run with an org, not a
    Test of the draft, with the parked decision of the approval directly
    above this node, in an org that :func:`org_allowed` opens, with a config
    that keeps the rule of publish.
    """
    if not organization_id:
        return NO_ORG
    if test_run:
        return TEST_RUN
    if parked is None:
        return NO_DECISION
    if not org_allowed(organization_id):
        return FLAG_OFF
    if runtime_gate_of(serialized or {}, node_id) != getattr(parked, "gate", None):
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
) -> dict[str, Any]:
    """Run the step *node_id* once (CH-TEAM-2b, steps 1 to 5).

    *owner_of* is ``service._workflow_owner``: the stored owner, read in the
    org of the run. *spent* is the set of gates of this execution that a post
    used, so one decision clears one post. Raises ``NodeExecutionError`` with
    the words of :func:`refusal_words` on each refusal.
    """
    from acb_common.db import bind_tenant, release_tenant
    from gateway.team_channels import posts

    org = str(organization_id or "").strip().lower()
    code = precheck(organization_id=org, test_run=test_run, parked=parked,
                    serialized=serialized, node_id=node_id)
    if code is None and parked.gate in spent:
        code = SPENT
    if code is not None:
        raise _refuse(run_id, code)
    spent.add(parked.gate)
    post = pinned_post(serialized, node_id)
    if post is None:  # precheck read the same config, so this does not happen
        raise _refuse(run_id, BAD_CONFIG)
    _, reader = await owner_of(workflow_id, org)
    digest = post_digest(post.channel_id, post.text, post.refs, reader)
    facts = posts.PostFacts(
        organization_id=org, channel_id=post.channel_id, workflow_id=workflow_id,
        run_id=run_id, node_id=node_id, reader=reader,
        decision_id=parked.decision_id, digest=digest)
    token = bind_tenant(org)
    try:
        claim = await _claim(facts, parked, posts)
        if not claim.may_send:
            raise _refuse(run_id, claim.reason)
        result = await _send(facts, post, claim, posts)
    finally:
        release_tenant(token)
    if not result.sent:
        raise _refuse(run_id, str(result.reason or "failed"))
    removed = len(result.verdict.removed) if result.verdict is not None else 0
    _log.info("workflows.channel_post_sent", run_id=run_id, post_id=claim.post_id,
              removed=removed)
    return {"sent": True, "post_id": claim.post_id, "channel_id": post.channel_id,
            "refs_removed": removed}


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


async def _send(facts: Any, post: PinnedPost, claim: Any, posts: Any) -> Any:
    """Step 5: the send as the reader, then the row to its end state.

    The send runs in its own session. The ``sending`` row committed before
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
    """Open the channel run of the reader and send through the seam. A raise
    after the claim gives ``send_error:<class>``, because the mail may have
    gone (B8)."""
    from gateway.team_channels.adapters import SendResult, send_to_channel
    from gateway.team_channels.posts import SEND_ERROR
    from gateway.team_channels.run_tools import open_channel_run

    try:
        async with _tenant_session(facts.organization_id) as db:
            run = await open_channel_run(db, post.channel_id, facts.reader)
            if run is None:
                return SendResult(False, "no_channel")
            for kind, rid in post.refs:
                run.pin.returned[rid] = kind
            return await send_to_channel(db, run, post_text(post))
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
