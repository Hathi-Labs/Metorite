"""The post ledger and the pause of the posts of a team channel (CH-TEAM-2b, task 6008).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 CH-TEAM-2
decision 6 and CH-TEAM-2b. ``front_office_apps.md`` §2.7 rule 9 (the audit
row). Migration 784 (``team_channel_posts``).

A workflow step ``channel_post`` sends one post to a team channel after the
workflow owner approves it (``routes/workflows/channel_post.py``). At Act
and report (CH-TEAM-2c, migration 785), the stored level stands in for the
approval, and the row has no decision and the level ``act_and_report``. This
module holds the store of that step:

* :func:`claim_post` locks the channel row, reads the pause key, counts the
  posts of the UTC day and writes ONE row for the ``(run, node)``. A
  ``sending`` row lets the send go. A ``refused`` row names why it did not.
  A row that exists for the same ``(run, node)`` stops the step, so a resume
  never sends twice.
* :func:`record_refused` writes the ``refused`` row of a refusal before the
  claim, such as a changed digest or a reader who left the org.
* :func:`settle_state` names the end state of a send, and
  :func:`finish_post` moves a ``sending`` row to that state.
* :func:`read_pause` and :func:`set_pause` read and write the pause key
  :data:`PAUSE_KEY` of ``org_settings``. Only
  ``routes/admin/team_channel_posts.py`` calls :func:`set_pause`.
* :func:`recent_posts`, :func:`approved_streak`, :func:`offered_since_edit`
  and :func:`mark_offered` hold the ledger half of Mira's offer
  (CH-TEAM-2d-2, migration 791). ``routes/workflows/channel_post_offer.py``
  calls them.
* :func:`claim_report` and :func:`open_reports` hold the ledger half of the
  report of a post at Act and report (CH-TEAM-2f, migration 792). The run
  (``channel_post._report_sent``) and the sweep
  (``scheduler.scan_channel_reports``) take the same conditional UPDATE of
  ``reported_at``, so exactly one of them files the report.
* ``digest_text`` (CH-TEAM-3d, migration 795) holds the exact text of a
  computed post at Act and report. :func:`claim_post` writes it in the
  INSERT of the ``sending`` row, so it is in the ledger before the send.
  :func:`open_reports` reads it back for the sweep. :func:`claim_report`
  clears it when the report is filed, and :func:`finish_post` clears it
  when the row ends ``failed``. :func:`clear_stale_texts` (CH-TEAM-3e)
  clears it on a row that the sweep no longer reads, because the row is
  older than the lookback. No other statement names it.

Rules that must stay true:

* It is the ONE writer of ``team_channel_posts``, and the ONE module that
  names :data:`PAUSE_KEY` (fence: ``test_workflow_channel_post.py``).
* It runs in the caller's tenant session, and it opens no connection. Each
  statement names the bound org beside RLS (R5). It takes no org from an
  argument for a write: the row takes the bound org.
* The cap counts each row where the mail may have gone (B8): ``sending``,
  ``sent`` and ``unsure``. A ``refused`` or ``failed`` row does not count,
  because no mail left. A send that the mail server refused in part is
  ``sent``, with the reason ``partial_refused:<n>``, because the mail went
  to the others. A raise or a cancel after the claim is ``unsure``.
* A row that stays ``sending`` counts too. That is the row of a send whose
  last write failed. The unique key stops a second send.
* The channel row lock of :func:`claim_post` makes two claims of one
  channel take turns, so the count is exact. The R8 file proves it with two
  claims at once.
* A fault of the pause read raises. It never reads as "not paused". A
  stored value of another shape reads as paused.
* It never calls ``resolve_session_access`` (D-CHT-2).
* ``digest_text`` holds the task titles that the owner's scope reads. Only
  a ``sending`` row at Act and report gets it (:func:`_kept_text`). Only
  ``_OPEN_REPORTS_SQL`` reads it, and the sweep files it to the owner of
  the row only. It lives only until the report: the claim of the report
  and the end state ``failed`` set it to NULL. The sweep reads it before
  its claim (fence: ``test_workflow_channel_post_report_sweep.py``). The
  sweep clears the text of each row older than the lookback (CH-TEAM-3e),
  so a row that gets no report keeps its text for about one lookback. The
  clear and the read take the same bound, so no row is in both. The clear
  runs only for an org that ``channel_post.org_allowed`` opens: an org
  that the gate closes after a post keeps the text of its old rows until
  the gate opens it again, or until the org is purged.

Fences: ``tests/unit/test_workflow_channel_post.py`` and
``tests/unit/test_workflow_channel_post_r8.py`` (R8). The offer:
``tests/unit/test_workflow_channel_post_offer.py`` and
``tests/unit/test_workflow_channel_post_offer_r8.py`` (R8). The report:
``tests/unit/test_workflow_channel_post_report_sweep.py`` and
``tests/unit/test_workflow_channel_post_report_sweep_r8.py`` (R8).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text

from gateway.team_channels.post_levels import ACT_AND_REPORT, ASK_EACH_RUN
from gateway.team_channels.store import _BOUND_ORG, _channel_uuid, _lock_channel

#: The states of a post (the CHECK of migration 784).
SENDING, SENT, UNSURE = "sending", "sent", "unsure"
REFUSED, FAILED = "refused", "failed"
STATES: tuple[str, ...] = (SENDING, SENT, UNSURE, REFUSED, FAILED)
#: The states that count toward the daily cap: the mail may have gone (B8).
COUNTED: tuple[str, ...] = (SENDING, SENT, UNSURE)
#: The states of a row at Act and report whose report can be open
#: (CH-TEAM-2f): the mail went, or may have gone. A ``sending`` row is the
#: row of a crash during the send, or of a cancel whose last write failed.
REPORT_OPEN: tuple[str, ...] = (SENDING, SENT, UNSURE)

#: The start of a reason where the mail went to some of the members.
PARTLY_SENT = "partial_refused:"
#: The start of a reason where a raise came after the claim.
SEND_ERROR = "send_error:"
#: The reason of a send that the engine cancelled.
CANCELLED = "cancelled"

#: The most posts of one channel in one UTC day (W-CHT-3, a working default).
DAILY_CAP = 10

#: The key in ``org_settings``. ⚠️ The ONE place that names it.
PAUSE_KEY = "team_channel_posts_paused"

#: Why a claim wrote a ``refused`` row, or wrote nothing.
NO_CHANNEL = "no_channel"
PAUSED = "paused"
CAP_REACHED = "daily_cap"
#: A row for the same ``(run, node)`` exists. The claim writes nothing.
DUPLICATE = "duplicate"
#: The longest reason (the CHECK of migration 784).
REASON_MAX = 200

_BOUND_ORG_SQL = f"SELECT {_BOUND_ORG}::text AS org"

_EXISTING_SQL = f"""
SELECT id::text AS id, state, reason
  FROM team_channel_posts
 WHERE organization_id = {_BOUND_ORG}
   AND run_id = CAST(:run AS uuid)
   AND node_id = :node
"""

#: The posts of one channel in the UTC day of the DB clock.
_COUNT_SQL = f"""
SELECT count(*) AS n
  FROM team_channel_posts
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
   AND state IN ('{SENDING}', '{SENT}', '{UNSURE}')
   AND created_at >= (date_trunc('day', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC')
"""

_INSERT_SQL = f"""
INSERT INTO team_channel_posts
       (organization_id, channel_id, workflow_id, run_id, node_id, reader,
        decision_id, post_digest, state, reason, level, digest_text)
VALUES ({_BOUND_ORG}, CAST(:cid AS uuid), CAST(:wid AS uuid), CAST(:run AS uuid),
        :node, :reader, CAST(:did AS uuid), :digest, :state, :reason, :level,
        :digest_text)
ON CONFLICT (organization_id, run_id, node_id) DO NOTHING
RETURNING id::text AS id
"""

#: A ``failed`` row sent nothing and gets no report, so the end state
#: ``failed`` clears ``digest_text`` (CH-TEAM-3d).
_FINISH_SQL = f"""
UPDATE team_channel_posts
   SET state = :state, reason = :reason, updated_at = now(),
       digest_text = CASE WHEN :state = '{FAILED}' THEN NULL ELSE digest_text END
 WHERE organization_id = {_BOUND_ORG}
   AND id = CAST(:id AS uuid)
   AND state = '{SENDING}'
RETURNING id
"""

#: The approved runs in a row that bring Mira's offer (D131.5).
OFFER_RUNS = 5

#: The newest rows of one step, newest first. ``id`` breaks a tie of the
#: transaction clock.
_RECENT_SQL = f"""
SELECT id::text AS id, state, level, decision_id::text AS decision_id,
       post_digest, offered_at
  FROM team_channel_posts
 WHERE organization_id = {_BOUND_ORG}
   AND workflow_id = CAST(:wid AS uuid)
   AND node_id = :node
 ORDER BY created_at DESC, id DESC
 LIMIT :n
"""

#: An offer for *digest* since the last row of the step with another digest.
#: An edit gives a new digest, so an offer before the edit does not count
#: (owner answer 4a90cff3, ``after_edit``).
_OFFERED_SQL = f"""
SELECT EXISTS (
  SELECT 1
    FROM team_channel_posts p
   WHERE p.organization_id = {_BOUND_ORG}
     AND p.workflow_id = CAST(:wid AS uuid)
     AND p.node_id = :node
     AND p.post_digest = :digest
     AND p.offered_at IS NOT NULL
     AND p.created_at > COALESCE((
           SELECT max(o.created_at)
             FROM team_channel_posts o
            WHERE o.organization_id = {_BOUND_ORG}
              AND o.workflow_id = CAST(:wid AS uuid)
              AND o.node_id = :node
              AND o.post_digest <> :digest), '-infinity'::timestamptz)
) AS offered
"""

_MARK_OFFERED_SQL = f"""
UPDATE team_channel_posts
   SET offered_at = now(), updated_at = now()
 WHERE organization_id = {_BOUND_ORG}
   AND id = CAST(:id AS uuid)
   AND offered_at IS NULL
RETURNING id
"""

# ── CH-TEAM-2f: the report of a post at Act and report (migration 792) ──

#: The open rows of Act and report: the report is not filed yet.
_REPORT_OPEN_SQL = (
    f"organization_id = {_BOUND_ORG} AND level = '{ACT_AND_REPORT}' "
    f"AND state IN ({', '.join(repr(s) for s in REPORT_OPEN)}) "
    "AND reported_at IS NULL"
)

#: The claim of the report of one ``(run, node)``. ONE conditional UPDATE.
#: A second claim waits on the row lock, reads ``reported_at`` again, and
#: changes no row. The claim clears ``digest_text`` (CH-TEAM-3d): each
#: caller holds the text in memory, and the report goes in the same
#: transaction, so a fault rolls back the clear too.
_CLAIM_REPORT_SQL = f"""
UPDATE team_channel_posts
   SET reported_at = now(), digest_text = NULL
 WHERE {_REPORT_OPEN_SQL}
   AND run_id = CAST(:run AS uuid)
   AND node_id = :node
RETURNING id
"""

#: The open rows of the bound org that the sweep takes: older than the
#: grace time and younger than the lookback, by the DB clock. Oldest first.
_OPEN_REPORTS_SQL = f"""
SELECT id::text AS id, organization_id::text AS organization_id,
       channel_id::text AS channel_id, workflow_id::text AS workflow_id,
       run_id::text AS run_id, node_id, reader, post_digest, state, digest_text
  FROM team_channel_posts
 WHERE {_REPORT_OPEN_SQL}
   AND updated_at <= now() - make_interval(secs => :grace)
   AND updated_at > now() - make_interval(secs => :lookback)
 ORDER BY updated_at, id
 LIMIT :n
"""

#: CH-TEAM-3e: the stored text of a row older than the lookback goes to
#: NULL. The sweep never reads such a row again, so the text has no reader.
#: The bound is the complement of the lookback bound of
#: ``_OPEN_REPORTS_SQL``, by the DB clock. It leaves ``updated_at`` as it
#: is, so a cleared row never comes back into the window of the sweep.
_CLEAR_STALE_TEXT_SQL = f"""
UPDATE team_channel_posts
   SET digest_text = NULL
 WHERE organization_id = {_BOUND_ORG}
   AND digest_text IS NOT NULL
   AND updated_at <= now() - make_interval(secs => :lookback)
RETURNING id
"""

_PAUSE_READ_SQL = (
    "SELECT value, updated_by, updated_at FROM org_settings "
    f"WHERE organization_id = {_BOUND_ORG} AND key = :key"
)

_PAUSE_ENSURE_SQL = (
    "INSERT INTO org_settings (organization_id, key, value, updated_by, updated_at) "
    f"VALUES ({_BOUND_ORG}, :key, CAST(:value AS JSONB), :by, now()) "
    "ON CONFLICT (organization_id, key) DO NOTHING"
)

_PAUSE_LOCK_SQL = _PAUSE_READ_SQL + " FOR UPDATE"

_PAUSE_UPDATE_SQL = (
    "UPDATE org_settings SET value = CAST(:value AS JSONB), updated_by = :by, "
    f"updated_at = now() WHERE organization_id = {_BOUND_ORG} AND key = :key "
    "RETURNING updated_by, updated_at"
)


class PostStoreError(RuntimeError):
    """The session is not bound to the org of the post. Nothing is written."""


@dataclass(frozen=True)
class PostFacts:
    """What one post row names. Each value comes from the run and the
    pinned graph, never from a model or a request.

    A post at Act and report (CH-TEAM-2c) has no decision: *decision_id* is
    None and *level* is ``act_and_report``. The CHECK of migration 785
    refuses a row with no decision at another level.

    *digest_text* (CH-TEAM-3d) is the exact text of a computed post at Act
    and report, which the step computed at this run. It is None for each
    other post. Only the ``sending`` row keeps it (:func:`_kept_text`)."""

    organization_id: str
    channel_id: str
    workflow_id: str
    run_id: str
    node_id: str
    reader: str
    decision_id: str | None
    digest: str
    level: str = "ask_each_run"
    digest_text: str | None = None


@dataclass(frozen=True)
class Claim:
    """What :func:`claim_post` did. ``post_id`` is None only for
    :data:`DUPLICATE`. ``state`` is :data:`SENDING` when the send may go."""

    post_id: str | None
    state: str
    reason: str

    @property
    def may_send(self) -> bool:
        return self.state == SENDING and self.post_id is not None


@dataclass(frozen=True)
class Streak:
    """Five approved runs in a row of one step (CH-TEAM-2d-2).

    *post_id* is the newest row, which the offer marks. *decision_ids* are
    the decisions of the five rows, newest first."""

    post_id: str
    digest: str
    decision_ids: tuple[str, ...]


@dataclass(frozen=True)
class PauseState:
    """The pause of the posts of the bound org."""

    paused: bool
    updated_by: str | None = None
    updated_at: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"paused": self.paused, "updated_by": self.updated_by,
                "updated_at": self.updated_at}


def _clip_reason(reason: str) -> str:
    return str(reason or "")[:REASON_MAX]


async def _require_bound(db: Any, organization_id: str) -> None:
    """The session must bind the org of the post, before any read or write."""
    bound = (await db.execute(text(_BOUND_ORG_SQL))).scalar()
    org = str(organization_id or "").strip().lower()
    if not org or not bound or str(bound).lower() != org:
        raise PostStoreError("The session is not bound to the org of the post.")


def _kept_text(facts: PostFacts, state: str) -> str | None:
    """The ``digest_text`` of a new row (CH-TEAM-3d). Only a ``sending`` row
    at Act and report keeps the text of a computed post. A ``refused`` row
    sent nothing, and a row at Ask each run has its text in the decision, so
    each keeps NULL."""
    if state != SENDING or facts.level != ACT_AND_REPORT or not facts.digest_text:
        return None
    return str(facts.digest_text)


async def _insert(db: Any, facts: PostFacts, state: str, reason: str) -> str | None:
    row = (await db.execute(text(_INSERT_SQL), {
        "cid": facts.channel_id, "wid": facts.workflow_id, "run": facts.run_id,
        "node": facts.node_id, "reader": facts.reader.strip().lower(),
        "did": facts.decision_id, "digest": facts.digest, "state": state,
        "reason": _clip_reason(reason), "level": facts.level,
        "digest_text": _kept_text(facts, state),
    })).first()
    return str(row.id) if row is not None else None


def _paused_value(value: Any) -> bool:
    """True unless the stored value says ``{"paused": false}``. A value of
    another shape reads as paused (fail closed)."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return True
    if not isinstance(value, dict):
        return True
    flag = value.get("paused")
    return flag is not False


def _iso(value: Any) -> str | None:
    return value.isoformat() if hasattr(value, "isoformat") else None


async def read_pause(db: Any) -> PauseState:
    """The pause of the bound org. No row is not paused. A fault raises."""
    row = (await db.execute(text(_PAUSE_READ_SQL), {"key": PAUSE_KEY})).first()
    if row is None:
        return PauseState(False)
    return PauseState(_paused_value(row.value), row.updated_by or None, _iso(row.updated_at))


async def set_pause(db: Any, *, paused: bool, by: str) -> tuple[PauseState, PauseState]:
    """Write the pause of the bound org. Returns the old and the new state.

    It makes sure the row exists, then locks it, then writes. Two writes at
    once take turns on the one row.
    """
    if not isinstance(paused, bool):
        raise ValueError("paused is true or false")
    who = str(by or "").strip().lower()
    await db.execute(text(_PAUSE_ENSURE_SQL), {
        "key": PAUSE_KEY, "value": json.dumps({"paused": False}), "by": who})
    row = (await db.execute(text(_PAUSE_LOCK_SQL), {"key": PAUSE_KEY})).first()
    if row is None:
        raise PostStoreError("The pause row did not read back.")
    old = PauseState(_paused_value(row.value), row.updated_by or None, _iso(row.updated_at))
    done = (await db.execute(text(_PAUSE_UPDATE_SQL), {
        "key": PAUSE_KEY, "value": json.dumps({"paused": paused}), "by": who})).first()
    new = PauseState(paused, done.updated_by if done is not None else who,
                     _iso(done.updated_at) if done is not None else None)
    return old, new


async def existing_post(db: Any, run_id: str, node_id: str) -> Claim | None:
    """The row of ``(run, node)`` in the bound org, or None."""
    row = (await db.execute(text(_EXISTING_SQL), {"run": run_id, "node": node_id})).first()
    if row is None:
        return None
    return Claim(str(row.id), str(row.state), str(row.reason or ""))


async def posts_today(db: Any, channel_id: str) -> int:
    """The posts of *channel_id* in the UTC day that count (:data:`COUNTED`)."""
    return int((await db.execute(text(_COUNT_SQL), {"cid": channel_id})).scalar() or 0)


async def record_refused(db: Any, facts: PostFacts, reason: str) -> Claim:
    """Write the ``refused`` row of *facts* with *reason*. A row that exists
    for the same ``(run, node)`` stays, and nothing is written."""
    await _require_bound(db, facts.organization_id)
    found = await existing_post(db, facts.run_id, facts.node_id)
    if found is not None:
        return Claim(None, found.state, DUPLICATE)
    post_id = await _insert(db, facts, REFUSED, reason)
    if post_id is None:
        return Claim(None, REFUSED, DUPLICATE)
    return Claim(post_id, REFUSED, _clip_reason(reason))


async def claim_post(db: Any, facts: PostFacts, *, cap: int = DAILY_CAP) -> Claim:
    """Steps 3 and 4 of the resume (CH-TEAM-2b): the lock, the pause, the
    count, and one row.

    Nothing here commits. The caller commits, so the ``sending`` row counts
    for the next claim before the send starts. The channel row lock makes
    two claims of one channel take turns, so the count is exact.
    """
    await _require_bound(db, facts.organization_id)
    found = await existing_post(db, facts.run_id, facts.node_id)
    if found is not None:
        return Claim(None, found.state, DUPLICATE)
    cid = _channel_uuid(facts.channel_id)
    channel = await _lock_channel(db, cid) if cid is not None else None
    if channel is None:
        reason = NO_CHANNEL
    elif (await read_pause(db)).paused:
        reason = PAUSED
    elif await posts_today(db, channel.id) >= cap:
        reason = CAP_REACHED
    else:
        post_id = await _insert(db, facts, SENDING, "")
        if post_id is None:
            return Claim(None, SENDING, DUPLICATE)
        return Claim(post_id, SENDING, "")
    post_id = await _insert(db, facts, REFUSED, reason)
    if post_id is None:
        return Claim(None, REFUSED, DUPLICATE)
    return Claim(post_id, REFUSED, reason)


def settle_state(sent: bool, reason: str) -> str:
    """The end state of a send of the adapter seam.

    ``sent`` when the adapter took the message, or when the mail server
    refused only some addresses (:data:`PARTLY_SENT`). ``unsure`` when a
    raise or a cancel came after the claim (:data:`SEND_ERROR`,
    :data:`CANCELLED`), because the mail may have gone. ``failed`` only for
    a refusal before the send started.
    """
    code = str(reason or "")
    if sent or code.startswith(PARTLY_SENT):
        return SENT
    if code.startswith(SEND_ERROR) or code == CANCELLED:
        return UNSURE
    return FAILED


async def finish_post(db: Any, post_id: str, *, sent: bool, reason: str = "") -> bool:
    """Move the ``sending`` row *post_id* to the state of
    :func:`settle_state`. False when the row was not ``sending``. A
    ``failed`` row gets no report, so its ``digest_text`` goes to NULL
    (CH-TEAM-3d)."""
    row = (await db.execute(text(_FINISH_SQL), {
        "id": post_id, "state": settle_state(sent, reason),
        "reason": "" if sent else _clip_reason(reason),
    })).first()
    return row is not None


# ── CH-TEAM-2d-2: the ledger half of Mira's offer ───────────────────────────


async def recent_posts(db: Any, workflow_id: str, node_id: str,
                       n: int = OFFER_RUNS) -> list[Any]:
    """The *n* newest rows of the step *node_id* in the bound org, newest
    first."""
    return list((await db.execute(text(_RECENT_SQL), {
        "wid": workflow_id, "node": node_id, "n": int(n)})).fetchall())


def approved_streak(rows: list[Any], n: int = OFFER_RUNS) -> Streak | None:
    """The streak of *rows* (newest first), or None. Pure.

    Each of the *n* newest rows must be an approved run: ``sent``, at Ask
    each run, with a decision. All must hold one ``post_digest``. A
    ``refused``, ``failed`` or ``unsure`` row breaks the row, and so does a
    post at Act and report or a new digest. Fewer than *n* rows is no
    streak.
    """
    rows = list(rows)[:n]
    if len(rows) < n:
        return None
    digests = {str(r.post_digest) for r in rows}
    if len(digests) != 1:
        return None
    for r in rows:
        if str(r.state) != SENT or str(r.level) != ASK_EACH_RUN or not r.decision_id:
            return None
    return Streak(post_id=str(rows[0].id), digest=digests.pop(),
                  decision_ids=tuple(str(r.decision_id) for r in rows))


async def offered_since_edit(db: Any, workflow_id: str, node_id: str, digest: str) -> bool:
    """True when Mira offered for *digest* after the last edit of the step:
    a row with *digest* and ``offered_at``, newer than each row of the step
    with another digest."""
    return bool((await db.execute(text(_OFFERED_SQL), {
        "wid": workflow_id, "node": node_id, "digest": digest})).scalar())


async def mark_offered(db: Any, post_id: str) -> bool:
    """Set ``offered_at`` on the row *post_id* of the bound org. False when
    the row has a mark, or is not in the org."""
    row = (await db.execute(text(_MARK_OFFERED_SQL), {"id": post_id})).first()
    return row is not None


# ── CH-TEAM-2f: the ledger half of the report at Act and report ─────────────


async def claim_report(db: Any, run_id: str, node_id: str) -> bool:
    """Set ``reported_at`` on the open row of ``(run_id, node_id)`` in the
    bound org. True only when this call changed the row.

    The caller files the report in the same transaction, so a fault rolls
    back the claim and the report together, and the row stays open. The
    claim sets ``digest_text`` to NULL (CH-TEAM-3d), so the caller must
    hold the text before it calls this. A rollback keeps the text. A row
    that another caller claimed, a row at Ask each run, a ``refused`` or
    ``failed`` row, and a row of another org all give False."""
    row = (await db.execute(text(_CLAIM_REPORT_SQL), {
        "run": run_id, "node": node_id})).first()
    return row is not None


async def open_reports(db: Any, *, grace: float, lookback: float, limit: int) -> list[Any]:
    """The open rows of the bound org (:data:`REPORT_OPEN`, at Act and
    report, with no ``reported_at``) whose ``updated_at`` is at least
    *grace* seconds old and less than *lookback* seconds old, oldest first,
    *limit* at most. It writes nothing. Each row holds ``digest_text``, the
    text of a computed post, or None (CH-TEAM-3d)."""
    return list((await db.execute(text(_OPEN_REPORTS_SQL), {
        "grace": float(grace), "lookback": float(lookback), "n": int(limit)})).fetchall())


async def clear_stale_texts(db: Any, *, lookback: float) -> int:
    """Set ``digest_text`` to NULL on each row of the bound org that holds
    a text and whose ``updated_at`` is *lookback* seconds old or older
    (CH-TEAM-3e). :func:`open_reports` never reads such a row, so its text
    would have no end date. It changes no other column. Returns the number
    of rows that it cleared."""
    return len((await db.execute(text(_CLEAR_STALE_TEXT_SQL), {
        "lookback": float(lookback)})).fetchall())
