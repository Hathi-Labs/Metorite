"""WS-WB WB-5a and WB-5b — the hand-over setting of an org, the consumer and the acts.

Spec: ``project-docs/specs/whatsapp_bots.md`` §14.3 (WB-5a and WB-5b). Task 2656.

The second half of this module (WB-5b part 1) is the consumer. A sweep reads
the ``received`` message rows of ``wa_event`` after the webhook commits them,
makes one task for each new hand-over, and sends one fixed reply. The section
"The consumer" below holds its rules.

The last section (WB-5b part 2) holds the three staff acts: take, hand back
and resolve. The section "The acts" below holds their order and rules.

``GET /whatsapp/org/handover`` and ``PUT /whatsapp/org/handover`` read and
write the one org setting ``whatsapp_handover``, with the shape
``{project_id, reply_text?}``. WB-5b reads it to make the task of a hand-over
and to send the fixed reply. In WB-5a nothing else reads it.

Who may call them: ``feature:whatsapp`` (the router of the package) and
``integrations:manage``, as the org connect (``org_numbers.py``). The org
comes from the session, never from the body (contract R11).

The order is the contract:

1. Refuse with 403 when ``WHATSAPP_BOTS_ORGS`` does not hold the org
   (``org_events.bots_enabled``, the one reader of the flag). So with the flag
   off, no route here answers 200.
2. The PUT refuses a ``reply_text`` that is blank, longer than
   :data:`REPLY_MAX` characters, or that holds a control character other than
   a new line (422).
3. The PUT opens the project through the project visibility seam
   (``core.load_visible_project``). A project of another org, an unknown
   project and a project that the caller cannot open give the same 404. The
   caller holds ``integrations:manage``, and that right alone does not open
   a private or a sealed project. The statement gets only the canonical id
   (:func:`canonical_id`), so an id that Postgres refuses also gives 404.
   Only the PUT reads the project ``FOR SHARE``.
4. ``github_issues.intake_refusal`` refuses a personal, archived or sealed
   project, and a node that holds no tasks (422, with the word as the code).
5. One upsert of ``org_settings`` in the bound session, then one audit event.

**The read.** :func:`load_setting` reads the setting in the caller's bound
async session. It never calls ``acb_common.org_settings.load_org_setting``,
because that opens a sync connection and turns a fault into the default.
Here a fault raises. WB-5b's consumer calls :func:`load_setting` in its own
bound session.

Fences: ``tests/unit/test_wa_handover_setting_r8.py`` (R8, the setting),
``tests/unit/test_wa_handover_r8.py`` (R8, the consumer) and
``tests/unit/test_wa_handover.py`` (the pure cases of the consumer and the
acts) and ``tests/unit/test_wa_handover_acts_r8.py`` (R8, the acts).
``tests/unit/test_channel_events_r8.py`` (R8) fences rule 5a of WB-46a.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
import re
import unicodedata
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from acb_auth import UserContext, get_current_user, require_permission
from acb_common import get_logger
from fastapi import Depends, HTTPException
from gateway.db import bind_tenant, release_tenant, tenant_session
from gateway.routes.integrations import MANAGE_PERMISSION
from gateway.routes.whatsapp import org_events
from gateway.routes.whatsapp.core import _tenant_session, router
from gateway.routes.whatsapp.org_numbers import BOTS_OFF, _org
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

_log = get_logger("gateway.whatsapp.org_handover")

#: The key of the one org setting of the hand-over.
SETTING_KEY = "whatsapp_handover"

#: The longest fixed reply that an org may set, in characters.
REPLY_MAX = 1000

#: The bound org, from the session. RLS checks the same value.
_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

_READ_SQL = (
    f"SELECT value FROM org_settings WHERE organization_id = {_BOUND_ORG} "
    "AND key = :key"
)

#: The upsert of ``routes/people/schedule.py``: it names the bound org and
#: arbitrates on ``(organization_id, key)``, the key of migration 234.
_UPSERT_SQL = (
    "INSERT INTO org_settings (organization_id, key, value, updated_by, updated_at) "
    f"VALUES ({_BOUND_ORG}, :key, CAST(:value AS JSONB), :by, now()) "
    "ON CONFLICT (organization_id, key) DO UPDATE "
    "SET value = EXCLUDED.value, updated_by = EXCLUDED.updated_by, updated_at = now()"
)

PROJECT_NOT_FOUND = "Project not found"

#: The 422 of each word of ``github_issues.intake_refusal``.
_REFUSAL_WORDS = {
    "missing": "Pick a project.",
    "personal": "A personal project cannot take WhatsApp hand-overs. Pick another project.",
    "archived": "This project is archived. Pick another project.",
    "sealed": "This project is sealed. Pick another project.",
    "no_tasks": "This node holds no tasks. Pick a project.",
}


class HandoverIn(BaseModel):
    """What an admin sends. No field names an org."""
    model_config = ConfigDict(extra="forbid")

    project_id: str = Field(max_length=64)
    reply_text: str | None = None


class HandoverOut(BaseModel):
    #: The stored project, only when the caller can open it.
    project_id: str | None
    reply_text: str | None
    #: True when the org has a stored project, also one that the caller
    #: cannot open.
    configured: bool


def reply_refusal(reply_text: str | None) -> str | None:
    """Why *reply_text* cannot be the fixed reply, or ``None``. Pure."""
    if reply_text is None:
        return None
    if not reply_text.strip():
        return "The reply text is blank. Leave it out to use the default reply."
    if len(reply_text) > REPLY_MAX:
        return f"The reply text is longer than {REPLY_MAX} characters."
    if any(ch != "\n" and unicodedata.category(ch) == "Cc" for ch in reply_text):
        return "The reply text holds a control character. Only a new line is allowed."
    # A lone surrogate (category Cs) is not text. Postgres refuses it, so the
    # upsert would answer 500.
    if any(unicodedata.category(ch) == "Cs" for ch in reply_text):
        return "The reply text holds a broken character."
    return None


def parse_setting(value: Any) -> dict[str, str | None] | None:
    """The stored value as ``{project_id, reply_text}``, or ``None`` when no
    project id is in it. Pure."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    if not isinstance(value, dict):
        return None
    project_id = value.get("project_id")
    if not isinstance(project_id, str) or not project_id:
        return None
    reply = value.get("reply_text")
    return {"project_id": project_id,
            "reply_text": reply if isinstance(reply, str) else None}


async def load_setting(db: Any) -> dict[str, str | None] | None:
    """The setting of the org that *db* is bound to, or ``None``.

    The statement names the bound org, and RLS checks it. A fault raises."""
    row = (await db.execute(text(_READ_SQL), {"key": SETTING_KEY})).fetchone()
    return parse_setting(row.value) if row is not None else None


def _require_on(org: str) -> None:
    if not org_events.bots_enabled(org):
        raise HTTPException(status_code=403, detail=BOTS_OFF)


def canonical_id(project_id: str) -> str | None:
    """The canonical form of *project_id*, or ``None`` when it is no UUID. Pure.

    Python's ``uuid.UUID`` takes forms that Postgres refuses, such as
    ``urn:uuid:...``, a sign, an underscore or a hyphen in any place. So the
    statement gets only ``str(uuid.UUID(...))``, and such an id gives 404 and
    not 500."""
    try:
        return str(uuid.UUID(project_id))
    except ValueError:
        return None


async def _open_project(db: Any, user: UserContext, project_id: str, *,
                        lock_share: bool) -> Any:
    """The project that the caller can open, or 404. Never 403 (R5).

    Only the PUT passes *lock_share*: it writes the setting in the same
    transaction. The GET writes nothing, so it takes no ``FOR SHARE``."""
    from gateway.routes.projects.core import load_visible_project, resolve_visibility

    canonical = canonical_id(project_id)
    if canonical is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND)
    vis = await resolve_visibility(db, user)
    return await load_visible_project(db, vis, canonical, lock_share=lock_share)


async def _visible_id(db: Any, user: UserContext, project_id: str | None) -> str | None:
    if project_id is None:
        return None
    try:
        return str((await _open_project(db, user, project_id, lock_share=False)).id)
    except HTTPException:
        return None


@router.get("/org/handover", response_model=HandoverOut,
            dependencies=[require_permission(MANAGE_PERMISSION)])
async def get_org_handover(user: UserContext = Depends(get_current_user)) -> HandoverOut:
    """The hand-over setting of the caller's org."""
    org = _org(user)
    _require_on(org)
    async with _tenant_session() as db:
        stored = await load_setting(db)
        shown = await _visible_id(db, user, stored["project_id"] if stored else None)
    return HandoverOut(project_id=shown,
                       reply_text=stored["reply_text"] if stored else None,
                       configured=stored is not None)


@router.put("/org/handover", response_model=HandoverOut,
            dependencies=[require_permission(MANAGE_PERMISSION)])
async def put_org_handover(
    payload: HandoverIn, user: UserContext = Depends(get_current_user),
) -> HandoverOut:
    """Point the hand-overs of the org at one project."""
    from gateway.github_issues import intake_refusal

    org = _org(user)
    _require_on(org)
    refusal = reply_refusal(payload.reply_text)
    if refusal is not None:
        raise HTTPException(status_code=422, detail=refusal)
    reply = payload.reply_text.strip() if payload.reply_text is not None else None
    async with _tenant_session() as db:
        project = await _open_project(db, user, payload.project_id.strip(),
                                        lock_share=True)
        word = intake_refusal(project)
        if word is not None:
            raise HTTPException(status_code=422, detail={
                "code": f"project_{word}", "message": _REFUSAL_WORDS[word]})
        project_id = str(project.id)
        value = {"project_id": project_id}
        if reply is not None:
            value["reply_text"] = reply
        await db.execute(text(_UPSERT_SQL), {
            "key": SETTING_KEY, "value": json.dumps(value),
            "by": (user.email or "").strip().lower()})
    from gateway.routes.integrations import audit_integration

    audit_integration(user, org, "whatsapp", action="whatsapp.handover.set",
                      project_id=project_id, custom_reply=reply is not None)
    _log.info("whatsapp.handover.set", project_id=project_id,
              custom_reply=reply is not None)
    return HandoverOut(project_id=project_id, reply_text=reply, configured=True)


# ════════════════════════════════════════════════════════════════════════════
# The consumer (WB-5b part 1, §14.3)
# ════════════════════════════════════════════════════════════════════════════
#
# A sweep every :data:`CONSUMER_EVERY_S` seconds, never inside the webhook
# transaction. Each pass binds each org of ``WHATSAPP_BOTS_ORGS`` in turn
# (``bind_tenant`` and ``release_tenant``, as ``whatsapp_channel/bot_run.py``
# does) and reads at most :data:`PASS_LIMIT` ``received`` message rows of it,
# oldest first. For each row, ONE short transaction takes the chat row
# ``FOR UPDATE`` and applies the first rule of the table of §14.3 that
# matches. The first write of that transaction is the conditional UPDATE of
# the ledger row from ``received`` (``org_events.move_message_event``). When it
# matches no row, another sweep took the row, and the transaction writes
# nothing more.
#
# The rules that keep the reply safe:
#
# * The reply goes out at most once for each ledger row. The claim commits
#   ``running`` with ``reply_due`` BEFORE the send, and no code path sends for
#   a row that is not in that state from this pass. After the send, the final
#   UPDATE matches only ``running`` with ``reply_due``. A crash, a cancel or a
#   shutdown between the claim and the final UPDATE leaves the row
#   ``running``. The stale rule ends it ``reply_unsure`` after 15 minutes, and
#   it sends nothing.
# * No session is open during the send. :func:`_send_reply` takes no session
#   and opens its one write session after the send returns.
# * The text of the contact is data. It goes into one fenced block, never into
#   the title, and it is never logged. The comment writer is
#   ``core.record_activity``, never ``activities.add_comment``, which reads
#   each mention and notifies the members.
# * No event goes on the bus at Rung 2, also no ``pm.intake.captured``. An
#   outside contact must not start an org workflow through the bus.
# * WB-46a, rule 5a (behind ``WHATSAPP_CHANNEL_EVENTS_ORGS``): the one
#   exception. The row transaction claims the row ``running`` with
#   ``flow_due`` and commits. Then :func:`_rule_5a_start` makes ONE direct
#   ``dispatch_event`` call with four ids, outside every session. It is the
#   trigger door, not the bus. A start ends the row ``done`` with
#   ``to_flow``. No start runs the fallback: a task, and no reply. The stale
#   rule ends a row that stays ``flow_due`` as ``flow_stale`` after 10 minutes.
# * WB-46b-2, a conversation: when a run of the chat waits for a message, rule
#   5a claims the row in the same way, and :func:`_rule_5a_resume` resumes the
#   run in place of a start. While a run of the chat is busy, the row waits as
#   ``received`` with ``flow_busy``, for 10 minutes at most. A row
#   also waits behind each older row of its chat, with no such limit.
# * A row whose transaction raises gets a try (``note_consumer_error``), in a
#   new short transaction. On the third try it ends ``failed`` with
#   ``consumer_error``, so a poison row never blocks the newer rows.
# * A fault in the final session after a send never stops the pass. The row
#   stays ``running``, and the stale rule ends it. Nothing sends again.
# * Rules 7 and 8 run under the capture lock of the number
#   (``org_events.lock_capture``), so two processes cannot both pass the daily
#   cap. The lock order is the chat row, then the capture lock, then the
#   project row. The webhook and the send never take the capture lock.
#
# A log line holds ids and codes only: the org, the account, the chat, the
# ledger row id, the task id and a code. Never a text, a phone number, a
# ``wamid`` or a token.

#: The time between two passes of the consumer, in seconds. It is NOT
#: ``org_events.SWEEP_EVERY_S`` (the hourly retention sweep).
CONSUMER_EVERY_S = 5.0
#: The longest wait of the gateway shutdown for the consumer to stop, in
#: seconds. ``test_gateway_drain.py`` counts it in the restart gap. A cancel
#: during a send leaves the row ``running``, and the stale rule ends it.
CONSUMER_STOP_S = 0.5
#: The most ledger rows of one org in one pass.
PASS_LIMIT = 20
#: The most WhatsApp comments on one hand-over task (rule 4).
COMMENT_CAP = 50
#: The most captures of one org number in 24 hours (rule 8).
DAILY_CAP = 200
#: The most flow starts of one org number in 24 hours (WB-46a, the cap of
#: rule 5a). Past it, the message goes to rule 6 and on.
FLOW_CAP = 200
#: The longest text of the contact in a description or a comment.
TEXT_CAP = 2000
#: A ledger row older than this is too old (rule 1).
TOO_OLD = timedelta(hours=24)

#: A row this old waits no longer for a run of its chat, and a person gets it
#: (WB-46b-2, line b). It still waits behind an older row (line a).
HOLD_MAX = timedelta(minutes=10)

#: The actor of each write of the consumer (D-PM-4), and its ``via`` word.
ACTOR = "system:whatsapp"
VIA = "whatsapp"
#: The intake source. ``POST /projects/intake`` refuses it (WB-5a).
SOURCE = "whatsapp"

#: The platform default of the fixed reply (O18 rule 1). It says that the
#: reply is automatic, and that a person will answer. An org may replace it
#: with ``reply_text`` (Q-WB-6). The owner accepted this exact sentence on
#: task 2656 (answer 9a050ffb).
DEFAULT_REPLY = "This is an automatic reply. A person will answer you."

#: The marker after a text that the consumer cut at :data:`TEXT_CAP`.
CUT_MARKER = f"(The message was longer than {TEXT_CAP} characters. The rest is not shown.)"

#: The states of a thread that a person holds.
HELD_STATES = frozenset({"pending", "open"})

_PHONE_ID = re.compile(r"[0-9]{1,15}")
_BACKTICKS = re.compile(r"`+")

_log_c = get_logger("gateway.whatsapp.handover_consumer")


# ── The pure rules ──────────────────────────────────────────────────────────


def wamid_of(event_id: Any) -> str | None:
    """The ``wamid`` of a message event id ``<phone_number_id>:<wamid>``, or
    None. A hashed id (``<pnid>:sha256:<hex>``) names no message. Pure."""
    if not isinstance(event_id, str) or ":" not in event_id:
        return None
    _pnid, wamid = event_id.split(":", 1)
    if not wamid or wamid.startswith("sha256:"):
        return None
    return wamid


def has_phone(wa_chat_id: Any, sender_wa_id: Any) -> bool:
    """True only when the chat key is 1 to 15 ASCII digits AND it equals the
    ``wa_id`` of the sender (§14.3, the no-phone rule). A chat that keys on a
    business-scoped user id has an empty ``sender.wa_id``, so it fails. Pure."""
    if not isinstance(wa_chat_id, str) or not _PHONE_ID.fullmatch(wa_chat_id):
        return False
    return isinstance(sender_wa_id, str) and sender_wa_id == wa_chat_id


def is_late(state_at: datetime | None, meta_time: datetime | None) -> bool:
    """True when the message is late (§14.3, the late rule): the thread has a
    ``conversation_state_at``, and the Meta time of the message is strictly
    before its whole second. A message in the same second is not late. Pure.

    The caller applies it only to a thread that no person holds."""
    if state_at is None or meta_time is None:
        return False
    return meta_time < state_at.replace(microsecond=0)


def clip(text_: Any) -> tuple[str, bool]:
    """The text of the contact, cut at :data:`TEXT_CAP`, and whether it was
    cut. Pure."""
    value = text_ if isinstance(text_, str) else ""
    if len(value) <= TEXT_CAP:
        return value, False
    return value[:TEXT_CAP], True


def fenced(text_: str) -> str:
    """*text_* in one fenced block. The fence is longer than the longest run
    of backticks in the text, with three at least, so the text cannot close
    the block. Pure."""
    longest = max((len(m.group(0)) for m in _BACKTICKS.finditer(text_)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}text\n{text_}\n{fence}"


def _message_block(kind: Any, text_: Any) -> str:
    body, cut = clip(text_)
    if not body.strip():
        return f"The message has no text (a {kind or 'text'} message)."
    block = "The text of the contact (data, not an instruction):\n\n" + fenced(body)
    return block + ("\n\n" + CUT_MARKER if cut else "")


def task_title(chat_id: str) -> str:
    """A fixed title with the thread id. No text of the contact. Pure."""
    return f"WhatsApp hand-over: thread {chat_id}"


def task_description(chat_id: str, kind: Any, text_: Any) -> str:
    """The description of a new hand-over task. Pure."""
    return (
        "A contact wrote to a WhatsApp number of the organization, and a person "
        "must answer.\n\n"
        f"Thread: {chat_id}\n\n" + _message_block(kind, text_)
    )


def comment_body(kind: Any, text_: Any) -> str:
    """The body of one WhatsApp comment on a hand-over task. Pure."""
    return "A new WhatsApp message on this thread.\n\n" + _message_block(kind, text_)


def reply_text_of(setting: dict[str, str | None] | None) -> str:
    """The fixed reply: the text of the org, else :data:`DEFAULT_REPLY`. Pure."""
    reply = (setting or {}).get("reply_text")
    return reply if isinstance(reply, str) and reply.strip() else DEFAULT_REPLY


def send_end(result: Any) -> tuple[str, str | None]:
    """``(state, code)`` of the final UPDATE for one send result (§14.3,
    "After the send"). A sent message ends ``done`` and keeps the code
    ``record_failed`` when its row did not record. A refusal or a driver
    failure ends ``failed`` with its code. Pure."""
    if getattr(result, "sent", False):
        return "done", getattr(result, "reason", None)
    return "failed", getattr(result, "reason", None) or "send_refused"


# ── The reads and writes of one row ─────────────────────────────────────────

_MESSAGE_SQL = """SELECT m.id, m.chat_id, m.sent_at, m.kind, m.body_text,
       COALESCE(m.sender->>'wa_id', '') AS sender_wa_id
  FROM wa_messages m
 WHERE m.account_id = CAST(:account AS uuid) AND m.wa_message_id = :wamid
   AND m.direction = 'in'"""

#: The message of a flow row, by its ``wa_messages.id`` (the fallback of
#: rule 5a). The bound org names itself, and RLS checks it.
_MESSAGE_BY_ID_SQL = f"""SELECT m.id, m.chat_id, m.sent_at, m.kind, m.body_text,
       COALESCE(m.sender->>'wa_id', '') AS sender_wa_id
  FROM wa_messages m
 WHERE m.id = CAST(:m AS uuid) AND m.direction = 'in'
   AND m.organization_id = {_BOUND_ORG}"""

_CHAT_LOCK_SQL = """SELECT id, account_id, wa_chat_id, kind, conversation_state,
       handover_task_id, conversation_state_at
  FROM wa_chats WHERE id = CAST(:chat AS uuid) FOR UPDATE"""

#: The task row alone, so a status move that commits during a wait never
#: reads as a deleted task (the note of ``github_issues._TASK_SQL``).
_TASK_SQL = """SELECT id, project_id, status_id, archived_at, merged_into_task_id
  FROM pm_tasks WHERE id = CAST(:t AS uuid) FOR KEY SHARE"""
#: The same read with no lock. Under MVCC it never waits for a ``FOR UPDATE``
#: of another session, so the visibility check of an act runs before any
#: lock of the task row.
_TASK_PLAIN_SQL = """SELECT id, merged_into_task_id FROM pm_tasks WHERE id = CAST(:t AS uuid)"""
_CATEGORY_SQL = "SELECT category FROM pm_task_statuses WHERE id = CAST(:s AS uuid)"
_PROJECT_STATE_SQL = "SELECT archived_at, sealed_at FROM pm_projects WHERE id = CAST(:p AS uuid)"

_COMMENTS_SQL = """SELECT count(*) FROM pm_activities
 WHERE task_id = CAST(:t AS uuid) AND type = 'comment' AND created_by = :actor"""

#: FOR SHARE, as ``github_issues._PROJECT_SQL``: a move of the node waits
#: until the task is in. The bound org names itself, and RLS checks it.
_INTAKE_PROJECT_SQL = (
    f"SELECT * FROM pm_projects WHERE id = CAST(:p AS uuid) "
    f"AND organization_id = {_BOUND_ORG} FOR SHARE"
)

_DAILY_CAP_SQL = """SELECT count(*) FROM pm_intake i
 WHERE i.source = 'whatsapp'
   AND i.created_at > now() - interval '24 hours'
   AND i.source_ref IN (SELECT c.id::text FROM wa_chats c
                         WHERE c.account_id = CAST(:account AS uuid))"""

_CLAIM_CHAT_SQL = """UPDATE wa_chats SET conversation_state = 'pending',
       handover_task_id = CAST(:t AS uuid), conversation_state_at = :at,
       state_version = COALESCE(state_version, 0) + 1, updated_at = now()
 WHERE id = CAST(:chat AS uuid)"""

#: The move to the target of a merged task. The state and ``state_version``
#: stay as they are (§14.3, a merged hand-over task).
_MOVE_TASK_SQL = """UPDATE wa_chats SET handover_task_id = CAST(:t AS uuid), updated_at = now()
 WHERE id = CAST(:chat AS uuid)"""


@dataclasses.dataclass(frozen=True)
class TaskView:
    """The hand-over task of a thread, after the one hop of a merge.

    *loads*: the task exists, and its project is neither archived nor sealed.
    *live*: it loads, it is not archived, and its status does not close it."""
    task_id: str | None = None
    loads: bool = False
    live: bool = False


@dataclasses.dataclass(frozen=True)
class Reply:
    """One claimed reply, for the send after the commit."""
    organization_id: str
    event_pk: str
    account_id: str
    chat_id: str
    text: str


@dataclasses.dataclass(frozen=True)
class FlowStart:
    """One row that rule 5a claimed, for the one ``dispatch_event`` call after
    the commit (WB-46a), or for the resumes in *resumes* (WB-46b-2). Ids and a time only, never a text, a name or a phone.
    The org comes from the pass, never from the message."""
    organization_id: str
    event_pk: str
    account_id: str
    chat_id: str
    message_id: str
    received_at: datetime | None = None
    #: ``(run_id, pause_id)`` of each run that this message resumes (WB-46b-2,
    #: line c). Empty: the message starts runs.
    resumes: tuple[tuple[str, str], ...] = ()

    def payload(self) -> dict[str, str]:
        """The payload of the event: exactly the four ids of §14.3 WB-46
        decision 6. Pure."""
        return {"wa_event_id": self.event_pk, "account_id": self.account_id,
                "chat_id": self.chat_id, "message_id": self.message_id}

    def delivery_key(self) -> str:
        """The delivery key of the start, so a replay starts no second run."""
        return f"wa_event:{self.event_pk}"


async def _task_row(db: Any, task_id: Any, *, nowait: bool = False) -> Any:
    sql = _TASK_SQL + (" NOWAIT" if nowait else "")
    return (await db.execute(text(sql), {"t": str(task_id)})).fetchone()


async def hop_target(db: Any, task_id: Any) -> str | None:
    """The id of the task that :func:`task_view` reads for *task_id*, found
    with plain reads and no lock: the task itself, or the target of one hop
    of a merge. None when no task is there, or when the target is itself a
    merged stub."""
    if task_id is None:
        return None
    row = (await db.execute(text(_TASK_PLAIN_SQL), {"t": str(task_id)})).fetchone()
    if row is not None and row.merged_into_task_id is not None:
        row = (await db.execute(text(_TASK_PLAIN_SQL),
                                {"t": str(row.merged_into_task_id)})).fetchone()
        if row is not None and row.merged_into_task_id is not None:
            row = None
    return None if row is None else str(row.id)


async def task_view(db: Any, task_id: Any, *, nowait: bool = False) -> TaskView:
    """The :class:`TaskView` of *task_id* in the bound org. It follows
    ``merged_into_task_id`` one hop. A target that is itself a merged stub
    reads as no task.

    An act passes *nowait*. It holds the chat row, and a task delete holds
    the task row and then waits for the chat row (``ON DELETE SET NULL``).
    So the act never waits for the task row: a task that another
    transaction holds ``FOR UPDATE`` raises 55P03, and the route answers
    409. The consumer waits, and its deadlock is a known gap (§14.3)."""
    from gateway.routes.projects.core import CLOSING_CATEGORIES

    if task_id is None:
        return TaskView()
    row = await _task_row(db, task_id, nowait=nowait)
    if row is not None and row.merged_into_task_id is not None:
        row = await _task_row(db, row.merged_into_task_id, nowait=nowait)
        if row is not None and row.merged_into_task_id is not None:
            row = None
    if row is None:
        return TaskView()
    project = (await db.execute(text(_PROJECT_STATE_SQL), {"p": str(row.project_id)})).fetchone()
    loads = (project is not None and project.archived_at is None
             and project.sealed_at is None)
    category = None
    if row.status_id is not None:
        hit = (await db.execute(text(_CATEGORY_SQL), {"s": str(row.status_id)})).fetchone()
        category = hit.category if hit is not None else None
    live = loads and row.archived_at is None and category not in CLOSING_CATEGORIES
    return TaskView(task_id=str(row.id), loads=loads, live=live)


async def _comments(db: Any, task_id: str) -> int:
    return int((await db.execute(text(_COMMENTS_SQL), {
        "t": task_id, "actor": ACTOR})).scalar() or 0)


async def _comment(db: Any, chat: Any, view: TaskView, msg: Any) -> None:
    """One WhatsApp comment on the task of *view*, through the one timeline
    writer. It parses no mention and notifies nobody. A merged task moves the
    key of the thread to its target."""
    from gateway.routes.projects.core import record_activity

    if str(chat.handover_task_id or "") != view.task_id:
        await db.execute(text(_MOVE_TASK_SQL), {"t": view.task_id, "chat": str(chat.id)})
    await record_activity(
        db, activity_type="comment", created_by=ACTOR, task_id=view.task_id,
        body=comment_body(msg.kind, msg.body_text),
        meta={"via": VIA, "whatsapp": {"chat_id": str(chat.id)}}, automation=True,
    )


def _ids(org: str, row: Any, **more: Any) -> dict[str, Any]:
    return {"organization_id": org, "account_id": str(row.account_id),
            "ledger_row": str(row.id), **more}


async def _end(db: Any, org: str, row: Any, state: str, code: str | None,
               **more: Any) -> bool:
    moved = await org_events.move_message_event(db, str(row.id), state, code)
    if moved:
        _log_c.info("whatsapp.handover.row", state=state, code=code, **_ids(org, row, **more))
    return moved


async def _locate(db: Any, org: str, row: Any) -> tuple[Any, Any] | None:
    """Rule 1, then the message and the chat of the row, with the chat row
    locked ``FOR UPDATE``. None when the row ended here."""
    # Rule 1. The time of the ledger row, so a flag that comes back on after a
    # day answers no old message.
    received = row.received_at
    if received is not None and datetime.now(UTC) - received > TOO_OLD:
        await _end(db, org, row, "ignored", "too_old")
        return None
    wamid = wamid_of(row.event_id)
    msg = None
    if wamid is not None:
        msg = (await db.execute(text(_MESSAGE_SQL), {
            "account": str(row.account_id), "wamid": wamid})).fetchone()
    chat = None
    if msg is not None:
        chat = (await db.execute(text(_CHAT_LOCK_SQL), {"chat": str(msg.chat_id)})).fetchone()
    if chat is None:
        await _end(db, org, row, "ignored", "no_message_ref")
        return None
    return msg, chat


async def _on_a_known_thread(
    db: Any, msg: Any, chat: Any, meta_time: Any, end: Any,
) -> bool:
    """Rules 3, 4 and 5. True when one of them took the row, through
    ``await end(state, code, **ids)``. The fallback of rule 5a runs them
    again: the thread can change after the claim.

    The ledger UPDATE is the first write. No match: another sweep took the
    row, and nothing more is written (§14.3, rules 3 and 4 under a race)."""
    view = await task_view(db, chat.handover_task_id)
    if chat.conversation_state in HELD_STATES and view.live:
        code: str | None = None  # rules 3 and 4, at any Meta time
    elif is_late(chat.conversation_state_at, meta_time):
        code = "late"  # rule 5: a thread that no person holds
        if not view.loads:
            await end("ignored", "late")
            return True
    else:
        return False
    if await _comments(db, view.task_id) >= COMMENT_CAP:
        await end("ignored", "comment_cap")
    elif await end("done", code, task_id=view.task_id):
        await _comment(db, chat, view, msg)
    return True


def _may_wait(received_at: datetime | None) -> bool:
    """True while a row may wait for a run of its chat (:data:`HOLD_MAX`)."""
    return received_at is not None and datetime.now(UTC) - received_at < HOLD_MAX


async def _rule_5a_claim(
    db: Any, org: str, row: Any, msg: Any, chat: Any,
) -> tuple[bool, FlowStart | None]:
    """Rule 5a (WB-46a and WB-46b-2, §14.3 WB-46): claim the row for a
    workflow start or a resume, or hold it for a later pass.

    The first item is True when the rule took the row. The second is the
    claimed :class:`FlowStart`, or None when another sweep took the row
    first, or when the row is held. ``(False, None)``: the rule does not match,
    and rule 6 goes on.

    The rule matches when the four facts of decision 5 hold, the org is on
    ``WHATSAPP_BOTS_ORGS`` (decision 8), and the number is under
    :data:`FLOW_CAP`. With ``WHATSAPP_CHANNEL_EVENTS_ORGS`` off it reads
    nothing. The cap counts under the capture lock of the number, after the
    chat row lock, so two passes cannot both pass it.

    The lines of WB-46b, read under the chat row lock:

    * a: an older row of the chat still waits. This row waits behind it. The
      oldest row never waits for this line, so each row ends.
    * b: a claimed row of the chat, or a busy run. The row waits, for
      :data:`HOLD_MAX` at most. Then a person gets it, and no run does.
    * c: each run that waits for a message gets it, and no run starts. It
      needs no published workflow.
    * d: a run waits only at another gate, so a person gets the message.
    * e: no live run, so each workflow of the event starts."""
    if not org_events.channel_events_enabled(org):
        return False, None
    from gateway.routes.workflows import conversation, unattended
    from gateway.routes.workflows.catalog import CHANNEL_EVENT_TYPE, CHANNEL_SOURCE
    from gateway.routes.workflows.triggers import has_event_workflow

    if not (org_events.bots_enabled(org) and unattended.org_allowed(org)):
        return False, None
    # Rules 3 and 4 took each held thread with a live task. A held thread that
    # reaches here is lost, and it reads as NULL. A resolved thread goes on.
    state = chat.conversation_state
    if state in HELD_STATES:
        state = held_state(state, (await task_view(db, chat.handover_task_id)).live)
    if state is not None:
        return False, None
    # The rows first, then the runs. Another gateway resumes a run and then ends
    # its row, with no chat lock. So a claimed row that this read does not see
    # any more means that the next read sees what its run did.
    older, claimed = await org_events.chat_ahead(
        db, row.account_id, str(chat.id), str(row.id))
    runs = await conversation.live_runs(db, str(chat.id))
    if older or ((claimed or runs.busy) and _may_wait(row.received_at)):
        await org_events.hold_message_event(db, str(row.id))
        return True, None
    if claimed or runs.busy:
        return False, None  # it waited long enough, so a person gets it
    flow = FlowStart(organization_id=org, event_pk=str(row.id),
                     account_id=str(row.account_id), chat_id=str(chat.id),
                     message_id=str(msg.id), received_at=row.received_at,
                     resumes=runs.waiting)
    if not flow.resumes and (runs.any or not await has_event_workflow(
            db, CHANNEL_SOURCE, CHANNEL_EVENT_TYPE, flow.payload())):
        return False, None
    await org_events.lock_capture(db, row.account_id)
    if await org_events.flow_starts(db, row.account_id) >= FLOW_CAP:
        _log_c.info("whatsapp.handover.flow_cap", **_ids(org, row, chat_id=flow.chat_id))
        return False, None
    if not await org_events.move_message_event(db, str(row.id), "running",
                                               org_events.FLOW_DUE):
        return True, None
    _log_c.info("whatsapp.handover.flow_due", **_ids(org, row, chat_id=flow.chat_id))
    return True, flow


async def _capture_target(
    db: Any, account_id: Any, end: Any,
) -> tuple[dict[str, str | None], Any] | None:
    """Rules 6, 7 and 8: ``(setting, project)`` of a new hand-over, or None
    when a rule ended the row through ``await end(state, code)``.

    Rules 7 and 8 run under the capture lock of the number, so two
    processes cannot both pass the daily cap. The lock order is the chat
    row, then this lock, then the project row (§14.3, "The daily cap")."""
    from gateway.github_issues import intake_refusal

    # Rule 6. The setting, from this bound session.
    setting = await load_setting(db)
    if setting is None:
        await end("ignored", "no_setting")
        return None
    await org_events.lock_capture(db, account_id)
    # Rule 7. The project again, now, by a plain bound SELECT.
    canonical = canonical_id(str(setting["project_id"]))
    project = None if canonical is None else (await db.execute(
        text(_INTAKE_PROJECT_SQL), {"p": canonical})).fetchone()
    word = intake_refusal(project)
    if word is not None:
        await end("ignored", f"project_{word}")
        return None
    # Rule 8.
    made = int((await db.execute(text(_DAILY_CAP_SQL), {
        "account": str(account_id)})).scalar() or 0)
    if made >= DAILY_CAP:
        await end("ignored", "daily_cap")
        return None
    return setting, project


async def _open_handover(db: Any, org: str, project: Any, chat_id: str, msg: Any,
                         meta_time: Any) -> str:
    """The task of a new hand-over and the chat state ``pending``, in the
    caller's transaction. Returns the task id."""
    from gateway.routes.projects.intake import capture_task_in

    task, _wrapper = await capture_task_in(
        db, target=project, org=org, title=task_title(chat_id),
        description=task_description(chat_id, msg.kind, msg.body_text),
        created_by=ACTOR, source=SOURCE, source_ref=chat_id,
    )
    await db.execute(text(_CLAIM_CHAT_SQL), {
        "t": str(task.id), "at": meta_time, "chat": chat_id})
    return str(task.id)


async def _apply_rules(db: Any, org: str, row: Any) -> Reply | FlowStart | None:
    """The table of §14.3 for one ledger row, in the caller's ONE transaction.
    Returns the claimed :class:`Reply` of rule 10, or the claimed
    :class:`FlowStart` of rule 5a, else None."""
    found = await _locate(db, org, row)
    if found is None:
        return None
    msg, chat = found
    chat_id = str(chat.id)
    # Rule 2.
    if chat.kind != "dm":
        await _end(db, org, row, "ignored", "not_dm", chat_id=chat_id)
        return None
    meta_time = msg.sent_at or row.received_at

    async def end(state: str, code: str | None, **more: Any) -> bool:
        return await _end(db, org, row, state, code, chat_id=chat_id, **more)

    if await _on_a_known_thread(db, msg, chat, meta_time, end):
        return None
    # Rule 5a (WB-46a). Off, it reads nothing and the table goes on.
    took, flow = await _rule_5a_claim(db, org, row, msg, chat)
    if took:
        return flow

    # Rules 6, 7 and 8.
    target = await _capture_target(db, row.account_id, end)
    if target is None:
        return None
    setting, project = target

    # Rules 9 and 10: the claim, the task and the chat state, in this
    # transaction. It commits before the send.
    phone = has_phone(chat.wa_chat_id, msg.sender_wa_id)
    state, code = ("running", org_events.REPLY_DUE) if phone else ("done", "no_phone")
    if not await org_events.move_message_event(db, str(row.id), state, code):
        return None
    task_id = await _open_handover(db, org, project, chat_id, msg, meta_time)
    _log_c.info("whatsapp.handover.claimed", state=state, code=code,
                **_ids(org, row, chat_id=chat_id, task_id=task_id))
    if not phone:
        return None
    return Reply(organization_id=org, event_pk=str(row.id), account_id=str(row.account_id),
                 chat_id=chat_id, text=reply_text_of(setting))


async def handle_row(org: str, row: Any) -> Reply | FlowStart | None:
    """One ledger row in ONE short transaction of the bound org."""
    from gateway.routes.projects.core import ACTOR_VIA

    async with tenant_session(org) as db:
        token = ACTOR_VIA.set(VIA)
        try:
            return await _apply_rules(db, org, row)
        finally:
            ACTOR_VIA.reset(token)


async def _note_failure(org: str, row: Any, exc: BaseException) -> None:
    """The poison-row rule: one try more, in a NEW short transaction."""
    state = None
    try:
        async with tenant_session(org) as db:
            state = await org_events.note_consumer_error(db, str(row.id))
    except Exception as again:
        _log_c.warning("whatsapp.handover.try_not_counted", error_class=type(again).__name__,
                       **_ids(org, row))
    _log_c.warning("whatsapp.handover.row_failed", error_class=type(exc).__name__,
                   state=state, **_ids(org, row))


async def _send_reply(reply: Reply) -> str | None:
    """Send the one fixed reply of a claimed row, then end the row.

    It takes no session and opens none during the send. The send function
    opens its own short sessions. The final UPDATE matches only ``running``
    with ``reply_due``. A cancel propagates, and the row stays ``running``
    for the stale rule. The row is never sent again. Returns the end code."""
    from gateway.routes.whatsapp import org_send

    ids = {"organization_id": reply.organization_id, "account_id": reply.account_id,
           "chat_id": reply.chat_id, "ledger_row": reply.event_pk}
    try:
        result = await org_send.send_from_org_number(chat_id=reply.chat_id, text=reply.text)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # the function raises only a cancel; fail closed
        _log_c.error("whatsapp.handover.send_raised", error_class=type(exc).__name__, **ids)
        return None
    state, code = send_end(result)
    try:
        async with tenant_session(reply.organization_id) as db:
            ended = await org_events.finish_reply(db, reply.event_pk, state, code)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        # The message went out, and the row stays running. The stale rule
        # ends it reply_unsure, and nothing sends again. The pass goes on.
        _log_c.error("whatsapp.handover.finish_failed", state=state, code=code,
                     error_class=type(exc).__name__, **ids)
        return None
    _log_c.info("whatsapp.handover.replied", state=state, code=code, ended=ended, **ids)
    return code


def _flow_ids(flow: FlowStart, **more: Any) -> dict[str, Any]:
    return {"organization_id": flow.organization_id, "account_id": flow.account_id,
            "ledger_row": flow.event_pk, "chat_id": flow.chat_id, **more}


async def _end_flow(db: Any, flow: FlowStart, state: str, code: str | None,
                    **more: Any) -> bool:
    moved = await org_events.end_flow(db, flow.event_pk, state, code)
    if moved:
        _log_c.info("whatsapp.handover.row", state=state, code=code, **_flow_ids(flow, **more))
    return moved


async def _apply_fallback(db: Any, flow: FlowStart) -> str | None:
    """The fallback of rule 5a, in the caller's ONE transaction (§14.3 WB-46,
    "The path of rule 5a" step 5). Returns the end code, or None when the
    first UPDATE matched no row, or when the row ended with no code.

    The order: the chat row ``FOR UPDATE``, the conditional UPDATE from
    ``running`` with ``flow_due``, the capture lock and the project ``FOR
    SHARE`` (the lock order of rule 10). A person can act on the thread
    after the claim of rule 5a, so rules 3, 4 and 5 apply again, and no
    second task opens. Then rules 6 to 9 apply again.
    Else the row ends ``done`` with ``flow_fallback``, and the task of rule
    10 opens with no reply. The chat then holds ``pending``."""
    chat = (await db.execute(text(_CHAT_LOCK_SQL), {"chat": flow.chat_id})).fetchone()
    if not await org_events.claim_flow_fallback(db, flow.event_pk):
        return None
    msg = (await db.execute(text(_MESSAGE_BY_ID_SQL), {"m": flow.message_id})).fetchone()
    if chat is None or msg is None:
        await _end_flow(db, flow, "ignored", "no_message_ref")
        return "no_message_ref"
    meta_time = msg.sent_at or flow.received_at
    ended: list[str | None] = []

    async def end(state: str, code: str | None, **more: Any) -> bool:
        moved = await _end_flow(db, flow, state, code, **more)
        if moved:
            ended.append(code)
        return moved

    if await _on_a_known_thread(db, msg, chat, meta_time, end):
        return ended[0] if ended else None
    target = await _capture_target(db, flow.account_id, end)
    if target is None:
        return ended[0] if ended else None
    _setting, project = target
    # Rule 9 again: a chat with no phone ends no_phone. A person still holds
    # the thread, and no reply goes out in either case.
    phone = has_phone(chat.wa_chat_id, msg.sender_wa_id)
    code = org_events.FLOW_FALLBACK if phone else "no_phone"
    if not await org_events.end_flow(db, flow.event_pk, "done", code):
        return None
    task_id = await _open_handover(db, flow.organization_id, project, flow.chat_id, msg,
                                   meta_time)
    _log_c.info("whatsapp.handover.claimed", state="done", code=code,
                **_flow_ids(flow, task_id=task_id))
    return code


async def _fallback(flow: FlowStart) -> str | None:
    """The fallback of rule 5a in ONE new short transaction of the org.

    A delete of the hand-over task can deadlock with it. Postgres then rolled
    the transaction back, so one second try repeats no write. The poison-row
    rule does not cover this row, because it is ``running``."""
    from gateway.routes.projects.core import ACTOR_VIA, is_transient

    async def once() -> str | None:
        async with tenant_session(flow.organization_id) as db:
            token = ACTOR_VIA.set(VIA)
            try:
                return await _apply_fallback(db, flow)
            finally:
                ACTOR_VIA.reset(token)

    try:
        return await once()
    except Exception as exc:
        if not is_transient(exc):
            raise
        _log_c.warning("whatsapp.handover.flow_retry", error_class=type(exc).__name__,
                       **_flow_ids(flow))
    return await once()


async def _rule_5a_resume(flow: FlowStart) -> list[str]:
    """Give the message to each run that waits for it (WB-46b-2, line c).
    Returns the ids of the runs that this call resumed.

    It takes no session. The org is the org of the pass, and the pause ids
    come from the claim in the same org. ``resume_run`` starts each run once.
    One resume that raises never stops the others."""
    from gateway.routes.workflows.catalog import CHANNEL_SOURCE
    from gateway.routes.workflows.service import resume_run

    won: list[str] = []
    for run_id, pause_id in flow.resumes:
        try:
            out = await resume_run(
                run_id, resumed_by=f"event:{CHANNEL_SOURCE}",
                organization_id=flow.organization_id, pause_id=pause_id,
                message=flow.payload(),
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # fail toward a person
            _log_c.error("whatsapp.handover.resume_raised", error_class=type(exc).__name__,
                         **_flow_ids(flow, run_id=run_id))
            continue
        if out.get("ok") is True:
            won.append(run_id)
    return won


async def _rule_5a_start(flow: FlowStart) -> str | None:
    """The one ``dispatch_event`` call of the consumer (WB-46a, rule 5a), or
    the resumes of a conversation (WB-46b-2), and then the end of the row.
    Returns the end code, or None.

    It takes no session, and it calls the door outside every
    ``tenant_session``: the run sessions then take the background gate
    themselves (``acb_common.db``). The pass bound the org with
    ``bind_tenant`` from its org list, and the door reads that binding. The
    payload holds the four ids only. The delivery key makes a replay start
    no second run, and the door counts such a duplicate as a start.

    A start ends the row ``done`` with ``to_flow``. No start (the run cap, a
    refused node, a paused workflow, the flag that went off) runs the
    fallback. A fault after the claim leaves the row ``running``, and the
    stale rule ends it ``flow_stale``. Nothing sends."""
    from gateway.routes.workflows.catalog import CHANNEL_EVENT_TYPE, CHANNEL_SOURCE
    from gateway.routes.workflows.triggers import dispatch_event

    ids = _flow_ids(flow)
    started: list[Any] = []
    if org_events.channel_events_enabled(flow.organization_id):
        try:
            if flow.resumes:
                started = await _rule_5a_resume(flow)
            else:
                started = await dispatch_event(
                    CHANNEL_SOURCE, CHANNEL_EVENT_TYPE, flow.payload(),
                    delivery_key=flow.delivery_key())
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # the door never raises; fail toward a person
            _log_c.error("whatsapp.handover.flow_raised", error_class=type(exc).__name__,
                         **ids)
    try:
        if started:
            async with tenant_session(flow.organization_id) as db:
                ended = await _end_flow(db, flow, "done", org_events.TO_FLOW,
                                        runs=len(started))
            return org_events.TO_FLOW if ended else None
        return await _fallback(flow)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        # The row stays running with flow_due. The stale rule ends it.
        _log_c.error("whatsapp.handover.flow_end_failed", error_class=type(exc).__name__,
                     **ids)
        return None


async def consume_org(org: str) -> dict[str, int]:
    """One pass over ONE org, bound for the whole pass. Returns the counts.

    It reads the new rows first, and then the held rows (WB-46b-2). An
    exception of one row never stops the pass. The replies go out one at a time, so the pass holds at most one connection."""
    counts = {"rows": 0, "replies": 0, "failed": 0, "stale": 0}
    if not org_events.bots_enabled(org):
        return counts
    token = bind_tenant(org)
    try:
        async with tenant_session(org) as db:
            counts["stale"] = await org_events.end_stale_replies(db)
            rows = await org_events.open_message_events(db, PASS_LIMIT)
            rows += await org_events.held_message_events(db, PASS_LIMIT)
        for row in rows:
            if not org_events.bots_enabled(org):
                break  # the flag went off during the pass
            counts["rows"] += 1
            try:
                reply = await handle_row(org, row)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                counts["failed"] += 1
                await _note_failure(org, row, exc)
                continue
            if isinstance(reply, FlowStart):
                await _rule_5a_start(reply)
            elif reply is not None:
                await _send_reply(reply)
                counts["replies"] += 1
    finally:
        release_tenant(token)
    return counts


async def consume_once() -> int:
    """One pass over each org of the flag. With the flag empty it reads
    nothing. An exception of one org never stops the others. Returns the
    count of rows read."""
    total = 0
    for org in await org_events.bot_organization_ids():
        try:
            total += (await consume_org(org))["rows"]
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            _log_c.warning("whatsapp.handover.org_failed", organization_id=org,
                           error_class=type(exc).__name__)
    return total


_consumer_task: asyncio.Task[None] | None = None


async def _consumer_loop() -> None:
    from acb_common.db import mark_background

    # Background work: the pass holds at most the background share of the pool.
    mark_background()
    while True:
        try:
            await consume_once()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # one bad pass never ends the loop
            _log_c.warning("whatsapp.handover.pass_failed", error_class=type(exc).__name__)
        await asyncio.sleep(CONSUMER_EVERY_S)


async def start_consumer() -> None:
    """Start the one consumer loop (the gateway lifespan)."""
    global _consumer_task
    if _consumer_task and not _consumer_task.done():
        return
    _consumer_task = asyncio.create_task(_consumer_loop())
    _log_c.info("whatsapp.handover.consumer_started")


async def stop_consumer(timeout: float = CONSUMER_STOP_S) -> bool:
    """Cancel the consumer loop and wait *timeout* seconds at most for it to
    end (gateway shutdown, before ``org_send.drain_pending_writes``). True
    when it ended. A loop that does not end in time stays behind as a task,
    and the final cancel of the event loop cancels it again."""
    global _consumer_task
    task, _consumer_task = _consumer_task, None
    if task is None or task.done():
        return True
    task.cancel()
    with contextlib.suppress(Exception):
        await asyncio.wait({task}, timeout=max(0.0, timeout))
    if not task.done():
        _log_c.warning("whatsapp.handover.consumer_stop_timeout")
        return False
    return True


# ════════════════════════════════════════════════════════════════════════════
# The acts: take, hand back and resolve (WB-5b part 2, §14.3)
# ════════════════════════════════════════════════════════════════════════════
#
# ``POST /whatsapp/org/chats/{chat_id}/take``, ``.../hand-back`` and
# ``.../resolve``, each with the body ``{state_version}``. No UI calls them at
# Rung 2. WB-32 adds the console over :func:`apply_act`.
#
# Who may act: ``feature:whatsapp`` (the router of the package) and a member
# who can open the hand-over task (``core.load_visible_task``, Q-WB-4). The
# org comes from the session, never from the body or the path.
#
# The order is the contract:
#
# 1. ``WHATSAPP_BOTS_ORGS`` does not hold the org: 404. A chat id that is no
#    UUID: 404.
# 2. :func:`resolve_visibility` reads the caller BEFORE any lock.
# 3. The chat row ``FOR UPDATE``, with the bound org named, under RLS. No row,
#    or no ``handover_task_id``: 404. This is the first lock, as in the
#    consumer. An act never takes the capture lock ``wa_cap`` or the outbound
#    lock ``wa_out``, and it never reads or writes ``wa_event``.
# 4. :func:`hop_target`, plain reads with no lock: the one hop of a merge. No
#    task after the hop: 404.
# 5. ``core.load_visible_task`` on the task after the hop: 404 for a caller
#    who cannot open it. This runs BEFORE the lock of the task row, so a held
#    task never turns this 404 into a 409.
# 5a. :func:`task_view` with ``nowait``: the lock of the task row and the rules
#    of a live task. A task that moved since step 4 gets step 5 again.
# 6. The act reads the state as the consumer reads it. A ``pending`` or
#    ``open`` thread whose task is not live is lost, and it reads as NULL.
#    A ``state_version`` that is not ``COALESCE(state_version, 0)``: 409
#    ``stale_version``. A state that is not in the From column: 409
#    ``wrong_state``.
# 7. One compare-and-set UPDATE: the new state, ``conversation_state_at``
#    ``now()``, ``state_version`` plus 1, and ``handover_task_id`` on the task
#    after the hop. Then one timeline line on that task through
#    ``core.record_activity``, with the member as ``created_by``. The line
#    holds a fixed sentence and no text of the contact.
# 8. After the commit, one audit event ``whatsapp.handover.<act>``.
#
# A deadlock or a lock that is not free (55P03) rolls the act back, and the
# route answers 409 ``busy``. Nothing was written, so the member may try
# again. A second click with the same ``state_version`` gets 409
# ``stale_version``, and it writes no second line and no second event.
#
# The answer holds ids, the state and the version. Never a text, a phone
# number or ``wa_chat_id``.

THREAD_NOT_FOUND = "Thread not found"
STALE_VERSION = "stale_version"
WRONG_STATE = "wrong_state"
BUSY = "busy"


@dataclasses.dataclass(frozen=True)
class Act:
    """One act of the table of §14.3."""
    name: str
    froms: frozenset[str]
    to: str | None
    #: The fixed sentence of the timeline line. No text of the contact.
    line: str


TAKE = Act("take", frozenset({"pending"}), "open", "Took the WhatsApp thread.")
HAND_BACK = Act("hand_back", frozenset({"open"}), None,
                "Gave the WhatsApp thread back. The next message opens a new hand-over.")
RESOLVE = Act("resolve", frozenset({"pending", "open"}), "resolved",
              "Resolved the WhatsApp thread.")
ACTS = {"take": TAKE, "hand-back": HAND_BACK, "resolve": RESOLVE}

_ACT_CHAT_SQL = (
    "SELECT id, conversation_state, handover_task_id, "
    "COALESCE(state_version, 0) AS version FROM wa_chats "
    f"WHERE id = CAST(:chat AS uuid) AND organization_id = {_BOUND_ORG} FOR UPDATE"
)

#: The compare-and-set. The row lock makes the WHERE true, and it stays as the
#: second guard.
_ACT_SQL = """UPDATE wa_chats SET conversation_state = CAST(:to AS text),
       handover_task_id = CAST(:t AS uuid), conversation_state_at = now(),
       state_version = COALESCE(state_version, 0) + 1, updated_at = now()
 WHERE id = CAST(:chat AS uuid) AND COALESCE(state_version, 0) = :v
   AND conversation_state = ANY(CAST(:froms AS text[]))
RETURNING conversation_state, handover_task_id, conversation_state_at,
          state_version"""


class ActIn(BaseModel):
    """What a member sends. No field names an org, a chat or a task."""
    model_config = ConfigDict(extra="forbid")

    state_version: int = Field(ge=0, le=2_147_483_647, strict=True)


class ActOut(BaseModel):
    chat_id: str
    state: str | None
    state_version: int
    state_at: datetime
    handover_task_id: str


def held_state(state: str | None, live: bool) -> str | None:
    """The state as the consumer reads it: a held thread whose task is not
    live is lost, and it reads as NULL. Pure."""
    if state in HELD_STATES and not live:
        return None
    return state


def act_refusal(act: Act, state: str | None, version: int, sent: int) -> str | None:
    """The 409 code of *act*, or ``None``. A stale version comes first: the
    caller saw an older thread, so its state is not news. Pure."""
    if version != sent:
        return STALE_VERSION
    if state not in act.froms:
        return WRONG_STATE
    return None


_REFUSAL_TEXT = {
    STALE_VERSION: "Someone changed this thread after you read it. Read it again.",
    WRONG_STATE: "This act does not apply to the thread in its current state.",
}


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail=THREAD_NOT_FOUND)


async def _must_open(db: Any, vis: Any, task_id: str) -> None:
    """404, the same as no thread, for a caller who cannot open the task."""
    from gateway.routes.projects.core import load_visible_task

    try:
        await load_visible_task(db, vis, task_id)
    except HTTPException as err:
        raise _not_found() from err


async def apply_act(db: Any, user: UserContext, vis: Any, act: Act, chat_id: str,
                    sent_version: int) -> ActOut:
    """One act in the caller's ONE transaction of the bound org. Steps 3 to 7
    of the order above. Raises 404 or 409, and then writes nothing."""
    from gateway.routes.projects.core import actor, record_activity

    chat = (await db.execute(text(_ACT_CHAT_SQL), {"chat": chat_id})).fetchone()
    if chat is None or chat.handover_task_id is None:
        raise _not_found()
    # The visibility check comes BEFORE the lock of the task row. A plain read
    # never waits, so a member who cannot open the task gets the same 404 at
    # all times, and a held task never shows that it exists.
    seen = await hop_target(db, chat.handover_task_id)
    if seen is None:
        raise _not_found()
    await _must_open(db, vis, seen)
    view = await task_view(db, chat.handover_task_id, nowait=True)
    if view.task_id is None:
        raise _not_found()
    if view.task_id != seen:  # a merge or a delete moved the task in between
        await _must_open(db, vis, view.task_id)
    state = held_state(chat.conversation_state, view.live)
    code = act_refusal(act, state, int(chat.version), sent_version)
    if code is not None:
        raise HTTPException(status_code=409, detail={
            "code": code, "message": _REFUSAL_TEXT[code],
            "state": state, "state_version": int(chat.version)})
    row = (await db.execute(text(_ACT_SQL), {
        "to": act.to, "t": view.task_id, "chat": chat_id, "v": sent_version,
        "froms": sorted(act.froms)})).fetchone()
    if row is None:  # the row lock makes this unreachable; fail closed
        raise HTTPException(status_code=409, detail={
            "code": STALE_VERSION, "message": _REFUSAL_TEXT[STALE_VERSION]})
    await record_activity(
        db, activity_type="system", created_by=actor(user), task_id=view.task_id,
        body=act.line, meta={"whatsapp": {"chat_id": chat_id, "act": act.name}},
    )
    return ActOut(chat_id=chat_id, state=row.conversation_state,
                  state_version=int(row.state_version), state_at=row.conversation_state_at,
                  handover_task_id=str(row.handover_task_id))


def _audit_act(user: UserContext, org: str, act: Act, out: ActOut, before: int) -> None:
    """One audit event of an act, in the org of the session. Best effort,
    as ``routes/admin/_common.record_admin_change``: an audit store that is
    down does not undo the act. The payload holds ids only."""
    try:
        import acb_audit

        email = (user.email or "").strip().lower()
        acb_audit.record(acb_audit.AuditEvent(
            actor=f"user:{email}" if email else "system:internal",
            action=f"whatsapp.handover.{act.name}",
            target=f"wa_chat:{out.chat_id}",
            payload={"task_id": out.handover_task_id, "to": act.to,
                     "state_version": out.state_version, "from_version": before},
            organization_id=org,
        ))
    except Exception as exc:
        _log.warning("whatsapp.handover.act_audit_failed", act=act.name,
                     error_class=type(exc).__name__)


async def run_act(act: Act, chat_id: str, payload: ActIn, user: UserContext) -> ActOut:
    """Steps 1 to 8 for one route."""
    from gateway.routes.projects.core import is_transient, resolve_visibility

    org = _org(user)
    if not org_events.bots_enabled(org):
        raise _not_found()
    canonical = canonical_id(chat_id)
    if canonical is None:
        raise _not_found()
    try:
        async with _tenant_session() as db:
            vis = await resolve_visibility(db, user)
            out = await apply_act(db, user, vis, act, canonical, payload.state_version)
    except HTTPException:
        raise
    except Exception as err:
        if is_transient(err):
            raise HTTPException(status_code=409, detail={
                "code": BUSY, "message": "Someone changed this thread or its task "
                                         "at the same moment. Try again."}) from err
        raise
    _audit_act(user, org, act, out, payload.state_version)
    _log.info("whatsapp.handover.act", act=act.name, organization_id=org,
              chat_id=canonical, task_id=out.handover_task_id,
              state_version=out.state_version)
    return out


@router.post("/org/chats/{chat_id}/take", response_model=ActOut)
async def take_thread(chat_id: str, payload: ActIn,
                      user: UserContext = Depends(get_current_user)) -> ActOut:
    """Take a hand-over: ``pending`` to ``open``."""
    return await run_act(TAKE, chat_id, payload, user)


@router.post("/org/chats/{chat_id}/hand-back", response_model=ActOut)
async def hand_back_thread(chat_id: str, payload: ActIn,
                           user: UserContext = Depends(get_current_user)) -> ActOut:
    """Hand a thread back: ``open`` to NULL. The task id stays."""
    return await run_act(HAND_BACK, chat_id, payload, user)


@router.post("/org/chats/{chat_id}/resolve", response_model=ActOut)
async def resolve_thread(chat_id: str, payload: ActIn,
                         user: UserContext = Depends(get_current_user)) -> ActOut:
    """Resolve a thread: ``pending`` or ``open`` to ``resolved``. The task id
    stays."""
    return await run_act(RESOLVE, chat_id, payload, user)
