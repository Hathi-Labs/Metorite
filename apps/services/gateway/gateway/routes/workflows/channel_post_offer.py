"""Mira's offer of the next level of a channel post step (CH-TEAM-2d-2, task 6327).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 CH-TEAM-2d,
D131.5, and the owner answer 4a90cff3 (``after_edit``).

After five approved runs in a row of one step, with one post text, Mira
offers the owner the next level (Act and report) ONCE. She offers again only
after an edit of the post text (a new ``post_digest``) and five new approved
runs. The offer never moves the level. Only the owner moves it up, through
the level route or the chat tool ``studio_workflow_post_level``.

``channel_post.run_post`` calls :func:`offer_next_level` after a post that
the owner approved went (``sent``). The check runs in ONE transaction of the
run's org (``_tenant_session(org)``, R5):

1. ``posts.recent_posts`` and ``posts.approved_streak``: the five newest rows
   of the step are ``sent``, at Ask each run, with a decision, and with one
   digest, the digest of this post. A ``refused``, ``failed`` or ``unsure``
   row, a post at Act and report, or a new digest breaks the row.
2. ``publish._lock_workflow_or_404`` locks the workflow row, so two runs that
   end at once take turns. Then ``posts.offered_since_edit`` finds an offer
   for this digest since the last edit.
3. ``park.post_streak_broken``: a rejected or expired decision of the same
   gate inside the row breaks it.
4. The stored level is not Act and report, and
   ``channel_post_level._up_facts`` passes for the live version, with the
   digest of this post. ``_up_facts`` also checks the admin cap, so a cap of
   Ask each run files no offer.
5. ``posts.mark_offered`` marks the newest row, and
   ``park.file_owner_report`` files ONE task for the owner, in the same
   transaction.

Rules that must stay true:

* It never raises, and it never fails the run. A fault or a slow read
  files nothing and marks nothing, because the transaction rolls back.
* It runs inside the time budget of the post node
  (``engine.handlers.NODE_TIMEOUTS["channel_post"]``). The send comes first,
  so :func:`offer_window` gives the offer only the time that is left, less
  ``OFFER_MARGIN``, and at most ``OFFER_TIMEOUT``. It calls
  ``channel_post.after_send_window`` (CH-TEAM-2e). The report at Act and
  report does not use the window: it runs after the node. With less than
  ``OFFER_MIN`` left, the offer does not run. It marks nothing, and the next
  approved run offers again, because the row of approved runs stays. If the
  node timeout cancelled the offer, a post that went would fail the run, and
  the set-back would move each level of the workflow down.
* It writes no level and no ledger row. ``posts.py`` stays the one writer
  of ``team_channel_posts``, and ``post_levels.py`` the one writer of the
  level.
* The org is the org of the run, and the owner is the stored owner. Neither
  comes from a request or a model (R5).

Fences: ``tests/unit/test_workflow_channel_post_offer.py`` and
``tests/unit/test_workflow_channel_post_offer_r8.py`` (R8).
"""

from __future__ import annotations

import asyncio

from acb_common import get_logger
from fastapi import HTTPException
from gateway.db import acting_as
from gateway.routes.workflows import park
from gateway.routes.workflows.channel_post import after_send_window
from gateway.routes.workflows.core import _tenant_session

_log = get_logger("gateway.workflows.channel_post_offer")

#: The longest wait of the offer check. A slower check files nothing, so
#: the run never waits on it for long.
OFFER_TIMEOUT = 5.0
#: The time that the offer keeps free before the node budget ends. It holds
#: the rollback of a cut check and the return of the node.
OFFER_MARGIN = 10.0
#: With less time than this in the window, the offer does not run.
OFFER_MIN = 1.0

#: The first lines of the offer task.
OFFER_TEXT = (
    "You approved the same post of this workflow five times in a row. Mira "
    "can let the step post with no ask, at Act and report. Then each run "
    "posts, and you get a report of each post. Nothing changed: the step "
    "still asks you on each run."
)
#: How the owner moves the step up.
OFFER_HOW = (
    'To move it up, ask Mira: "Move the post step "{node}" of "{name}" to Act '
    'and report." Mira shows you the post first. Only your approval moves it. '
    "If you edit the post text, Mira offers again after five new approved runs."
)


def offer_title(workflow_name: str) -> str:
    """The title of the offer task."""
    name = str(workflow_name or "").strip()[:60] or "a workflow"
    return f'Let "{name}" post with no ask?'


def offer_detail(workflow_name: str, node_id: str, channel_title: str, text: str) -> str:
    """The description of the offer task: the channel, the whole text, and
    how to move the step up."""
    return "\n".join([
        OFFER_TEXT, "", f"Channel: {channel_title}", "", "The post:", text, "",
        OFFER_HOW.format(node=node_id, name=str(workflow_name or "").strip()),
    ])


def offer_window(started: float, now: float | None = None) -> float:
    """The seconds that the offer may use. *started* is the
    ``time.monotonic()`` of the start of the post node. The window is the
    rest of the node budget less ``OFFER_MARGIN``, and at most
    ``OFFER_TIMEOUT`` (``channel_post.after_send_window``)."""
    return after_send_window(started, cap=OFFER_TIMEOUT, margin=OFFER_MARGIN, now=now)


async def offer_next_level(
    *, organization_id: str, workflow_id: str, node_id: str, gate: str, digest: str,
    channel_id: str, text: str, started: float,
) -> bool:
    """File Mira's offer when the row of approved runs calls for it. True
    when ONE offer task was filed. It never raises, and a fault files
    nothing. *started* is the ``time.monotonic()`` of the start of the post
    node: the offer uses only the window that :func:`offer_window` gives."""
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    window = offer_window(started)
    if window < OFFER_MIN:
        # The send used the budget. The row stays, so the next run offers.
        _log.info("workflows.channel_post_offer_skipped", workflow_id=workflow_id,
                  node_id=node_id, window=round(window, 2))
        return False
    try:
        owner = await asyncio.wait_for(
            _offer(org=org, workflow_id=workflow_id, node_id=node_id, gate=gate,
                   digest=digest, channel_id=channel_id, text=text),
            window)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # the post went: a failed offer only logs
        _log.warning("workflows.channel_post_offer_failed", workflow_id=workflow_id,
                     node_id=node_id, error=type(exc).__name__)
        return False
    if not owner:
        return False
    _log.info("workflows.channel_post_offer_filed", workflow_id=workflow_id, node_id=node_id)
    await park.bump_owner_my_day(org, owner)
    return True


async def _offer(
    *, org: str, workflow_id: str, node_id: str, gate: str, digest: str,
    channel_id: str, text: str,
) -> str | None:
    """Steps 1 to 5 in ONE transaction of *org*. Returns the owner when the
    offer was filed, or None."""
    from gateway.routes.workflows.channel_post_level import _up_facts
    from gateway.routes.workflows.publish import _lock_workflow_or_404
    from gateway.team_channels import post_levels, posts
    from gateway.team_channels.store import resolve_channel

    async with acting_as(park.asker(workflow_id)), _tenant_session(org) as db:
        streak = posts.approved_streak(await posts.recent_posts(db, workflow_id, node_id))
        if streak is None or streak.digest != digest:
            return None
        try:
            row = await _lock_workflow_or_404(db, workflow_id)
        except HTTPException:
            return None
        if await posts.offered_since_edit(db, workflow_id, node_id, digest):
            return None
        if await park.post_streak_broken(db, workflow_id=workflow_id, gate=gate,
                                         decision_ids=streak.decision_ids):
            return None
        stored = await post_levels.read_level(db, workflow_id, node_id)
        if stored is not None and stored.level == post_levels.ACT_AND_REPORT:
            return None
        try:
            facts = await _up_facts(db, row, node_id, org)
        except HTTPException:
            return None
        if facts["digest"] != digest:
            return None
        if not await posts.mark_offered(db, streak.post_id):
            return None
        owner = str(row.owner_email or "").strip().lower()
        name = str(row.name or "")
        channel = await resolve_channel(db, channel_id)
        title = channel.title if channel is not None else "a team channel"
        await park.file_owner_report(
            db, owner=owner, title=offer_title(name),
            description=offer_detail(name, node_id, title, text))
        return owner
