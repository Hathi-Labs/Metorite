"""The Studio write of a run that a record change started (WS-STU BRAIN-5b).

Row: ``project-docs/specs/ai_studio_rows/BRAIN-5.md``, slice 5b, task 6687.

``WORKFLOW_STUDIO_WRITE_ORGS`` opens it, and ``core.studio_write_on`` is its
one reader. With an org off the flag, nothing here runs, and a run of an event
does what it did before. A schedule run (STU-B2c-2d) never comes here.

This module holds the RULES. It is no second approval and no second writer:

* **The gate.** ``service._hold_at_gate`` calls :func:`hold`, which asks the
  owner of the workflow through ``park.park_with_decision``. It never takes the
  broker door, where any approver could answer. A fact that is missing ends
  the run with plain words and shows no card.
* **The write.** ``service._studio_writer`` calls :func:`before_write`, and
  ``invoke.run_workflow_write`` then asks :func:`refusal_at_write` in the
  transaction of the write, as the last step before the record.
* **The cap.** One workflow holds at most :data:`OPEN_CARDS_MAX` open cards.
  :func:`hold` counts under a lock on the row of the workflow, so two events at
  one time cannot pass it. :func:`cap_reason` skips the next events at the
  door, before a run starts.
* **The restart.** :func:`repark_unwritten` puts a run back on its answered
  card when the process died before the write.

**Exactly one write for one yes.** :func:`_claim` marks the stored pause row in
the transaction of the write. The mark and the record commit together, or
neither does. So a second yes, a second scan and a second process find the mark.

Each fact comes from a stored row, in the org of the run (R5). A trigger
payload never decides: a signed webhook can name the source ``studio`` with any
payload, but only ``studio/preview.py`` gives a run its record link.
"""
from __future__ import annotations

import asyncio
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import Any

from acb_common.db import bind_tenant, release_tenant
from gateway.routes.workflows import park, record_condition, record_values, unattended
from gateway.routes.workflows.core import _log, _tenant_session, parse_jsonb, studio_write_on
from gateway.routes.workflows.engine import record_refs
from gateway.routes.workflows.engine.graph import runtime_gate_of
from gateway.routes.workflows.engine.handlers import NodeExecutionError
from sqlalchemy import text

#: The most open write cards of one workflow.
OPEN_CARDS_MAX = 5

#: The key of the mark that a write leaves on its pause row (:func:`_claim`).
WRITTEN = "write_spent"

#: The most characters of the description of a card. A longer write gets no
#: card, because the owner must see each value.
CARD_MAX = 8000

# ── The words of the run history ────────────────────────────────────────────

NOT_A_CHANGE = "not_a_record_change"
CARDS_OFF = "approval_cards_off"
UNATTENDED_OFF = "unattended_off"
STUDIO_OFF = "studio_off"
OWNER_GONE = "owner_gone"
BAD_STEP = "bad_step"
NOT_FIXED = "value_not_fixed"
CARD_TOO_LONG = "card_too_long"
CANNOT_SHOW = "value_not_shown"
CARD_FAILED = "card_failed"
WRITE_FAILED = "write_failed"
WORKFLOW_GONE = "workflow_gone"
WORKFLOW_OFF = "workflow_off"
WORKFLOW_PAUSED = "workflow_paused"
STEP_CHANGED = "step_changed"
NOT_APPROVED = "not_approved"
SPENT = "spent"
#: Codes of `invoke` and of the store that the card gives too.
FIELD_INVALID = record_values.FIELD_INVALID
OBJECT_MISSING = "object_missing"
COMPUTED = "computed_field"

#: True also when an earlier step of the run wrote a record.
_NOTHING = "This step wrote nothing"

#: The sentence of each refusal, by its code. ``invoke`` owns the codes of its
#: door, so the keys of the second part are the values of its constants.
WORDS: dict[str, str] = {
    NOT_A_CHANGE: "Only a record change or a schedule may start a run that writes to an app.",
    CARDS_OFF: "Approval cards of workflows are off for this organization, so the owner of the "
               "workflow cannot approve the write.",
    UNATTENDED_OFF: "Workflows that run without a person are off for this organization.",
    STUDIO_OFF: "Studio apps are off for this organization.",
    OWNER_GONE: "The owner of the workflow is not an active member of this organization, so "
                "nobody can approve the write.",
    BAD_STEP: "The write step has no approval step of its own directly above it.",
    NOT_FIXED: "The write step names a value in a form that a workflow cannot read. A value of "
               "the record is the whole value of one field.",
    CARD_TOO_LONG: "The write holds too many values for one card, so the owner cannot check it.",
    CANNOT_SHOW: "The write sets a sensitive field, and a card must not show its value. So the "
                 "owner cannot check it.",
    CARD_FAILED: "The approval card could not be made.",
    WRITE_FAILED: "The app could not save the record.",
    WORKFLOW_GONE: "The workflow was deleted.",
    WORKFLOW_OFF: "The workflow is switched off or not published.",
    WORKFLOW_PAUSED: "The workflow is paused, because a connection that it needs is missing.",
    STEP_CHANGED: "The workflow changed after the card, and this step is not the approved step.",
    NOT_APPROVED: "No yes of the present owner of the workflow covers this write.",
    SPENT: "This approval already gave its one write.",
    park.WRITE_UNRESOLVED: "The owner of the workflow cannot run this action now: the app, the "
                           "action or the right is missing, or the app is paused.",
    park.RECORD_GONE: "The record that this step changes is gone.",
    # The codes of `invoke`.
    "workflow_delete_refused": "This step deletes a record, and a workflow cannot delete.",
    "write_verb_mismatch": "The action of this step and its record do not match.",
    "no_feature": "The owner of the workflow has no right to use Studio apps.",
    "not_found": "The app is gone, or the owner of the workflow cannot open it.",
    "write_mismatch": "The write is not the write that the owner approved.",
    "new_app_version": "The app has a new version since the card, so the approval does not cover "
                       "this write.",
    "package_paused": "The app is paused.",
    "not_published": "The app has no published version.",
    "not_declared": "The app does not have this action now.",
    OBJECT_MISSING: "The app does not have this list now.",
    "read_only": "The owner of the workflow may only read this app.",
    "needs_connection": "The app needs a connection that the owner of the workflow does not have.",
    "access_denied": "The owner of the workflow has no right to write this record.",
    FIELD_INVALID: "A value does not fit its field, or a required field has no value.",
    "record_invalid": "The app does not accept these values.",
    "rule_refused": "A rule of the app refused these values.",
    "set_conflict": "The step sets a field that the action sets itself.",
    "store_busy": "The app was busy.",
    COMPUTED: "The app computes this field, so no step may set it.",
    "bad_lines": "The lines of the record do not have the form that the app takes.",
    "too_many_lines": "The record has more lines than one write may hold.",
    "org_cap_reached": "The organization holds the most records that it may hold.",
    "record_values_changed": "A value of the record that started this run changed after the card, "
                             "so the yes does not cover this write.",
    **record_values.WORDS,
    **record_condition.WORDS,
}

#: The row of a run that the cap skipped. The same text at the door and at the
#: gate, so the door finds the row and writes no second one.
CAP_REASON = (
    f"Skipped: {OPEN_CARDS_MAX} write cards of this workflow wait for the answer of its owner. "
    "Answer them, and the next record change starts a run again."
)


def is_refusal(code: str | None) -> bool:
    """True when the platform refused the write with a code of :data:`WORDS`.
    The run is then ``cancelled``, as a skipped run is, so it never counts for
    the auto-disable of ``service.evaluate_automation_health``. A card that
    could not be made, a write that broke and an unknown code are faults, and the run is ``failed``."""
    return code in WORDS and code not in (CARD_FAILED, WRITE_FAILED)


def _ended(code: str, field: str | None = None) -> tuple[str, str]:
    """The status and the error of a run that :func:`hold` ends."""
    return ("cancelled" if is_refusal(code) else "failed"), words(code, field)


def words(code: str | None, field: str | None = None) -> str:
    """The plain error of a refused write, with its code. *field* is the key of
    the field that the app names, never a value."""
    said = WORDS.get(str(code or ""), "The app refused this write.")
    named = f" Field: {field}." if field else ""
    return f"{said}{named} {_NOTHING} ({code or 'refused'})."


# ── The pinned graph ────────────────────────────────────────────────────────


def _blocks(serialized: Any) -> dict[str, dict[str, Any]]:
    blocks = serialized.get("blocks") if isinstance(serialized, dict) else None
    return {str(b.get("id")): b for b in blocks or [] if isinstance(b, dict)}


def _below(serialized: Any, node_id: str) -> list[str]:
    conns = serialized.get("connections") if isinstance(serialized, dict) else None
    return [str(c.get("target")) for c in conns or [] if str(c.get("source")) == node_id]


def _is_write(block: dict[str, Any] | None) -> bool:
    return str((block or {}).get("type") or "") == "studio_write"


def has_write(serialized: Any) -> bool:
    """True when the run model holds a Studio write step."""
    return any(_is_write(b) for b in _blocks(serialized).values())


def gate_is_for_write(serialized: Any, gate: str) -> bool:
    """True when a Studio write stands directly below the approval *gate*, also
    in a wrong shape. A wrong shape then fails here, never at a broker card."""
    blocks = _blocks(serialized)
    return any(_is_write(blocks.get(nid)) for nid in _below(serialized, gate))


def _step(serialized: Any, node_id: str) -> tuple[Any, Any]:
    """What the owner approves of a step: its config and its gate."""
    block = _blocks(serialized).get(node_id)
    if not _is_write(block):
        return None, None
    return (block or {}).get("config") or {}, runtime_gate_of(serialized, node_id)


# ── The flags ───────────────────────────────────────────────────────────────


def flag_refusal(org: str) -> str | None:
    """The code of the first switch that is off, or None. The write of a record
    change needs each of them, at the card and at the write."""
    from gateway.routes.studio import flags as studio_flags

    if not unattended.org_allowed(org):
        return UNATTENDED_OFF
    if not park.park_allowed(org):
        return CARDS_OFF
    if not studio_flags.studio_allowed(org):
        return STUDIO_OFF
    return None


# ── The stored facts ────────────────────────────────────────────────────────

#: ``heard`` holds the event triggers of the workflow now, for the condition of
#: 5f (``record_condition.refusal_at_write``). It rides here, so a run with no
#: condition costs no statement more.
_RUN_SQL = (
    "SELECT trigger_kind, started_by, package_id, record_id, change_id, trigger_payload, "
    "       trigger_payload ->> 'event_type' AS event_type, "
    "       (SELECT jsonb_agg(t.config) FROM workflow_triggers t "
    "         WHERE t.workflow_id = workflow_runs.workflow_id "
    "           AND t.kind = 'event' AND t.enabled) AS heard "
    "  FROM workflow_runs WHERE id = CAST(:run AS uuid)"
)


async def _from_record_change(db: Any, run_id: str) -> Any | None:
    """The stored row of the run when a record change started it, else None.

    The record link is the proof. ``dispatch_event`` takes it from the emit of
    a write in ``studio/preview.py``, never from a payload. A signed webhook
    that names the source ``studio`` has no link. A timer has a link, but not
    the starter and not the event type. A form has neither."""
    from gateway.routes.workflows.triggers import RECORD_CAPPED_TYPES
    from gateway.studio.preview import RECORD_EVENT_SOURCE

    row = (await db.execute(text(_RUN_SQL), {"run": run_id})).fetchone()
    found = (row is not None and row.trigger_kind == "event"
             and row.started_by == f"event:{RECORD_EVENT_SOURCE}"
             and row.package_id is not None and row.record_id is not None
             and row.event_type in RECORD_CAPPED_TYPES)
    return row if found else None


#: The lock of the row holds off a disable, a publish and a delete until the
#: transaction ends. ``NO KEY UPDATE`` also makes two cards of one workflow
#: wait for each other, so the count of :func:`_open_cards` is exact.
_WORKFLOW_SQL = "SELECT status, owner_email, latest_version FROM workflows WHERE id = CAST(:wid AS uuid)"
_LOCK_CARD = _WORKFLOW_SQL + " FOR NO KEY UPDATE"
_LOCK_WRITE = _WORKFLOW_SQL + " FOR SHARE"
_VERSION_SQL = (
    "SELECT serialized FROM workflow_versions "
    " WHERE workflow_id = CAST(:wid AS uuid) AND version = :v"
)


async def _workflow_refusal(
    db: Any, lock: str, *, workflow_id: str, node_id: str, serialized: Any, owner: str,
) -> str | None:
    """Why the workflow does not stand behind the step *node_id* now, or None.
    It locks the row with *lock* first, so the answer holds to the commit."""
    row = (await db.execute(text(lock), {"wid": workflow_id})).fetchone()
    if row is None:
        return WORKFLOW_GONE
    if str(row.status) != "published" or row.latest_version is None:
        return WORKFLOW_OFF
    if str(row.owner_email or "").strip().lower() != owner:
        return NOT_APPROVED
    live = (await db.execute(text(_VERSION_SQL), {
        "wid": workflow_id, "v": int(row.latest_version)})).fetchone()
    now = None if live is None else parse_jsonb(live.serialized, None)
    wanted = _step(serialized, node_id)
    if wanted[1] is None or _step(now, node_id) != wanted:
        return STEP_CHANGED
    return None


_OPEN_CARDS_SQL = (
    "SELECT count(*) AS n FROM workflow_run_pauses p "
    "  JOIN workflow_runs r ON r.id = p.run_id "
    "  JOIN pm_decisions d ON d.id = CAST(p.snapshot ->> 'decision_id' AS uuid) "
    " WHERE r.workflow_id = CAST(:wid AS uuid) AND r.status = 'paused' "
    "   AND p.status = 'pending' AND p.reason = 'approval' AND d.answered_at IS NULL "
    # Nobody can answer a card whose task is deleted, so it holds no place.
    "   AND EXISTS (SELECT 1 FROM pm_tasks t WHERE t.id = d.subject_id) "
    f"   AND (d.payload ->> '{park.WRITE_DIGEST}') IS NOT NULL"
)
#: BRAIN-5f-3c. A run *r* of a record change that has its yes, before a pass goes on with it. It
#: holds its place for one hour, so an answer that no pass can settle frees it again.
_ANSWERED = (
    "(r.started_by = 'event:studio' AND r.status = 'paused' AND r.id IN ("
    "SELECT p.run_id FROM workflow_run_pauses p "
    "JOIN pm_decisions d ON d.id = CAST(p.snapshot ->> 'decision_id' AS uuid) "
    f"WHERE p.status = 'pending' AND p.reason = 'approval' AND d.answer_key = '{park.YES}' "
    "AND d.answered_at > now() - interval '1 hour'))"
)
#: The same run after that pass, until its next card or its end. ``record_queue._LIVE`` counts
#: each of these too. So the sweep never starts a change that the gate sends back at once.
_GOES_ON = (
    "(r.started_by = 'event:studio' AND (r.status = 'running' OR (r.status = 'paused' "
    "AND r.id NOT IN (SELECT p.run_id FROM workflow_run_pauses p WHERE p.status = 'pending'))) "
    "AND r.id IN (SELECT p.run_id FROM workflow_run_pauses p WHERE p.reason = 'approval' "
    "AND p.resolved_at > now() - interval '1 hour'))"
)
#: The places that the first card of the match *:run* finds taken. One statement, because an
#: answer between two would take its run out of both counts. Each other card counts open cards.
_PLACES_AT_GATE_SQL = (
    f"SELECT ({_OPEN_CARDS_SQL}) + CASE WHEN EXISTS (SELECT 1 FROM workflow_runs o "
    "WHERE o.id = CAST(:run AS uuid) AND o.delivery_key LIKE 'record:%' AND NOT EXISTS ("
    "SELECT 1 FROM workflow_run_pauses p WHERE p.run_id = o.id)) "
    "THEN (SELECT count(*) FROM workflow_runs r WHERE r.workflow_id = CAST(:wid AS uuid) "
    f"AND ({_ANSWERED} OR {_GOES_ON})) ELSE 0 END AS n"
)


async def _open_cards(db: Any, workflow_id: str, first_of: str | None = None) -> int:
    """The write cards of the workflow that wait for an answer, from the stored
    rows. A card of a schedule run counts too. With *first_of*, the id of a run that may
    wait, its first card also counts the runs that go on after a yes (BRAIN-5f-3c)."""
    if first_of is None:
        row = (await db.execute(text(_OPEN_CARDS_SQL), {"wid": workflow_id})).fetchone()
    else:
        row = (await db.execute(text(_PLACES_AT_GATE_SQL), {
            "wid": workflow_id, "run": first_of})).fetchone()
    return int(row.n)


async def cap_reason(
    org: str, workflow_id: str, source: str, event_type: str, serialized: Any,
) -> str:
    """The reason to skip a record event at the door, or ``""``. It counts only
    for an org on the flag and a workflow with a write step. A count that fails
    skips nothing, because :func:`hold` counts again under its lock."""
    from gateway.routes.workflows.triggers import RECORD_CAPPED_TYPES
    from gateway.studio.preview import RECORD_EVENT_SOURCE

    if (source != RECORD_EVENT_SOURCE or event_type not in RECORD_CAPPED_TYPES
            or not studio_write_on(org) or not has_write(serialized)):
        return ""
    try:
        async with _tenant_session(org) as db:
            full = await _open_cards(db, workflow_id) >= OPEN_CARDS_MAX
    except Exception as exc:
        _log.warning("workflows.open_cards_unread", workflow_id=workflow_id,
                     error=type(exc).__name__)
        return ""
    return CAP_REASON if full else ""


async def _paused(org: str, workflow_id: str) -> bool:
    """True when the live version is paused (WS-STU I10b), or when the check
    could not run. It opens its own sessions, so the caller holds none."""
    from gateway.routes.workflows import publish

    try:
        async with _tenant_session(org) as db:
            row = (await db.execute(text(_WORKFLOW_SQL), {"wid": workflow_id})).fetchone()
            facts = None if row is None or row.latest_version is None else (
                await publish.pause_facts(db, org, workflow_id, int(row.latest_version)))
        return await publish.trigger_pause(org, facts) is not None
    except publish.PauseUnchecked:
        return True


# ── The card ────────────────────────────────────────────────────────────────

#: The parts of a field key that name a secret. A whole part must match, so
#: ``shipping`` and ``author`` stay readable.
_SECRET_PARTS = frozenset({
    "token", "secret", "password", "passcode", "credential", "credentials", "apikey", "pin"})
_SECRET_PAIRS = ("api_key", "access_key", "private_key")


def _must_hide(field: Any, key: str) -> bool:
    """True when a card must not show the value of the field: its level in the
    app is not normal, or its key names a secret."""
    from acb_common.studio_fields import NORMAL

    low = key.lower()
    return ((field is not None and field.level != NORMAL)
            or not _SECRET_PARTS.isdisjoint(re.split(r"[^a-z0-9]+", low))
            or any(p in low for p in _SECRET_PAIRS))


def shown(value: Any) -> str:
    """*value* that a person wrote, as ONE line of a card. A line break is a
    space, so a title or a value makes no line of its own. A character that a
    person cannot see, such as a right-to-left mark, reads as its code."""
    from acb_common.card_body import one_line, unseen_escaped

    return unseen_escaped(one_line(value))


def _quoted(value: Any) -> str:
    """:func:`shown` in a Markdown code span. The task page draws a description
    as Markdown, and a link or a mark in a value could hide a part of it."""
    said = shown(value)
    if not said:
        return "(empty)"
    fence = "`" * (max((len(run) for run in re.findall("`+", said)), default=0) + 1)
    pad = " " if "`" in (said[0], said[-1]) else ""
    return f"{fence}{pad}{said}{pad}{fence}"


#: What a card says for a value that it cannot name. No card shows a raw id.
GONE_RECORD = "a record that is gone, or that you may not open"
NO_TITLE = "a record with no title that a card may show"
_FILE_WORDS = {"add": "adds {}", "keep": "keeps a file that it holds now", "remove": "takes out {}"}


@dataclass(frozen=True)
class _Card:
    """What each line of one card reads: the owner, the app, the files of the
    write (``invoke.workflow_files``), and the values that come from the record
    that started the run (BRAIN-5d)."""

    db: Any
    member: str
    package_id: str
    files: list[dict[str, Any]]
    values: record_values.Found | None = None
    #: STU-MCP S3h. The installed version of a member who does not own the app.
    installed: Any = None

    def origin(self, key: str) -> str:
        """Where the value of the field *key* of the record comes from."""
        if self.values is None or key not in self.values.fields:
            return ""
        return f", from {_quoted(self.values.fields[key])} of {_quoted(self.values.app)}"


def title_or_none(title: str | None) -> str | None:
    """*title*, or None for a title that is an id. The store names a record with
    no title by its id, in one of the forms of a UUID: with or without hyphens,
    in capitals, as a URN. No card and no question draws one."""
    try:
        uuid.UUID(str(title).strip())
    except ValueError:
        return title or None
    return None


async def _titles(card: _Card, field: Any, ids: list[str]) -> str:
    """The records that a relation names, each by the title that the owner
    reads. A gone record and a record that the owner may not open read the same,
    so the card is no oracle. A record outside the app has no title here. The
    store reads the titles of the first ``RELATION_NAMES_CAP`` ids. The card
    counts the others, because nobody read them, so it cannot say "gone"."""
    from gateway.routes.studio import invoke
    from gateway.studio.objects_store import RELATION_NAMES_CAP

    if not re.fullmatch(r"[a-z][a-z0-9_]*", str(field.to or "")):
        names: dict[str, str | None] = {}
    else:
        names = await invoke.workflow_titles(
            card.db, member=card.member, package_id=card.package_id, target=str(field.to), ids=ids)
    read = set(list(dict.fromkeys(ids))[:RELATION_NAMES_CAP])
    out: list[str] = []
    for rid in ids:
        if names and rid not in read:
            continue
        title = names.get(rid)
        if not names:
            out.append(f"a record outside this app ({_quoted(field.to)}), "
                       "and its name is not known here")
        elif title is None:
            out.append(GONE_RECORD)
        else:
            known = title_or_none(title)
            out.append(NO_TITLE if known is None else _quoted(known))
    more = len(ids) - len(out)
    if more:
        out.append(f"and {more} more linked record{'s' if more > 1 else ''}, not named here")
    return ", ".join(out)


def _copied_links(found: record_values.Found, field: Any) -> str:
    """BRAIN-5g. Each link that the field copies from the record: the name and the hint
    of the CRM record, as the owner reads them. ``prepare`` opened it, and no id shows."""
    out: list[str] = []
    for ref in found.links[field.key]:
        linked = found.opened[ref]
        if linked.title is None:
            raise park.ParkRefused(record_values.LINK_NO_NAME, field.key)
        hint = f" ({_quoted(linked.hint)})" if linked.hint else ""
        out.append(_quoted(linked.title) + hint)
    return ", ".join(out)


def _file_words(card: _Card, key: str, where: tuple[str | None, int | None]) -> str:
    """What the write does with each file of the field *key*, by its name."""
    said = [_FILE_WORDS[e["change"]].format(_quoted(e["name"]) if e.get("name") else "a file")
            for e in card.files
            if e["field"] == key and (e.get("list"), e.get("line")) == where]
    return ", ".join(said) or "(empty)"


async def _said(
    card: _Card, field: Any, value: Any, where: tuple[str | None, int | None],
) -> str:
    """The value of *field* in plain words. ``record_document.value_text`` is the
    ONE text of each field type, so a new type needs its rule there. A value that
    the store does not take gets no card, so no other shape reaches a person."""
    from acb_common.studio_fields import FieldError, check_value, is_blank
    from gateway.studio.record_document import value_text

    if field.type == "autonumber" or field.fill is not None:
        raise park.ParkRefused(FIELD_INVALID, field.key)  # the store fills it
    if is_blank(value):
        return _file_words(card, field.key, where) if field.type == "file" else "(empty)"
    try:
        kept = check_value(field, value)
    except FieldError:
        raise park.ParkRefused(FIELD_INVALID, field.key) from None
    if field.type == "file":
        return _file_words(card, field.key, where)
    many = field.many or field.type == "multiSelect"
    items = kept if many else [kept]
    if (card.values is not None and where == (None, None)
            and field.key in card.values.links):
        return _copied_links(card.values, field)
    if field.type == "relation":
        return await _titles(card, field, [str(v["id"]) for v in items])
    one = replace(field, many=False)
    texts = [value_text(one, [v] if field.type == "multiSelect" else v, {}) for v in items]
    return ", ".join(texts if field.type == "checkbox" else [_quoted(t) for t in texts])


async def _value_lines(
    card: _Card, obj: Any, data: dict[str, Any], *, change: bool,
    where: tuple[str | None, int | None] = (None, None), indent: str = "",
) -> list[str]:
    """One line for each value of *data*, with the label of the field, in the
    order of the fields of the app. *change* is True for a record that exists.
    *where* is the lines field and the place of a line (C13)."""
    from acb_common.studio_fields import drop_unsaveable_blanks
    from gateway.studio import objects_store

    if obj is None:
        raise park.ParkRefused(OBJECT_MISSING)
    fields = {f.key: f for f in obj.fields}
    sent = drop_unsaveable_blanks(obj.fields, data) if change else data
    out: list[str] = []
    for key in [k for k in fields if k in data] + [k for k in data if k not in fields]:
        field, value = fields.get(key), data[key]
        if _must_hide(field, str(key)):
            raise park.ParkRefused(CANNOT_SHOW)
        if field is None:
            raise park.ParkRefused(FIELD_INVALID, str(key))
        if key in obj.computed:
            raise park.ParkRefused(COMPUTED, str(key))
        name = _quoted(field.label or key)
        if field.lines is None:
            said = await _said(card, field, value, where) if key in sent else "(no change)"
            if card.values is not None and not indent and key in card.values.empty:
                said = "(empty, not set)"
            out.append(f"{indent}- {name}: {said}{'' if indent else card.origin(key)}")
            continue
        child = await objects_store.get_object_by_name(
            card.db, str(field.to), package_id=card.package_id)
        if child is not None and card.installed is not None:
            child = card.installed.relabel(child)
        for place, item in enumerate(value, start=1):
            old = item.get("id") is not None
            out.append(f"{indent}- {name}, line {place}{' (a line that exists)' if old else ''}:")
            out.extend(await _value_lines(
                card, child, item["data"], change=old, where=(key, place), indent=indent + "  "))
        if not value:
            out.append(f"{indent}- {name}: (no line)")
    return out


async def card_detail(
    db: Any, *, member: str, workflow_name: str, package_id: str, plan: Any, record_id: Any,
    values: record_values.Found | None = None,
) -> str:
    """The description of the card: the workflow, the app and its version, the
    action and EACH value that the write sets. Nothing is cut or hidden: a
    write that a card cannot show in full raises :class:`park.ParkRefused`.

    BRAIN-5d: *values* names the source of each value of the record, and the keys
    that the write leaves out because their value is empty."""
    from gateway.routes.studio import invoke
    from gateway.studio import objects_store

    obj = await objects_store.get_object_by_name(db, plan.object, package_id=package_id)
    if obj is None:
        raise park.ParkRefused(OBJECT_MISSING)
    installed = getattr(plan, "installed", None)
    if installed is not None:
        obj = installed.relabel(obj)
    what = _quoted(obj.label or plan.object)
    change = plan.op == "update"
    lines = [
        "A record change started this workflow, and the workflow wants to write to an app. "
        "Answer Yes to let it write exactly the values below, one time. Answer No to stop it. "
        "If nobody answers in 7 days, the run stops and this write does not happen.",
        "",
        f"Workflow: {_quoted(workflow_name)}",
        f"App: {_quoted(plan.package_name)} (version {plan.version})",
        f"Action: {'change a record' if change else 'add a record'} in {what}",
    ]
    if change:
        lines.append("Record: " + (park.HIDDEN if plan.title_hidden else
                                   _quoted(plan.title) if plan.title else NO_TITLE))
    data = plan.data if isinstance(plan.data, dict) else {}
    if values is not None:
        if (closed := values.refused_link()) is not None:
            raise park.ParkRefused(*closed)
        lines.append(
            f"Some values come from the record that changed, in {_quoted(values.listing)} of the "
            f"app {_quoted(values.app)}. Each person who can read {what} in the app "
            f"{_quoted(plan.package_name)} can then read them.")
    lines.append(f"Values ({len(data) + (len(values.empty) if values else 0)}):")
    files, code, field = await invoke.workflow_files(
        db, member=member, package_id=package_id, obj=obj, data=data,
        record_id=record_id if change else None)
    if code is not None:
        raise park.ParkRefused(code, field)
    card = _Card(db, member, package_id, files, values, installed)
    empty = dict.fromkeys(values.empty) if values else {}
    lines.extend(await _value_lines(card, obj, {**data, **empty}, change=change))
    detail = "\n".join(lines)
    if len(detail) > CARD_MAX:
        raise park.ParkRefused(CARD_TOO_LONG)
    return detail


# ── The gate ────────────────────────────────────────────────────────────────


async def _may_use_studio(owner: str, org: str) -> bool:
    """True when *owner* holds ``feature:studio`` now (BRAIN-5d), as at the door. The
    card shows values of a record, so the right is read before it. It opens its
    own session, so the caller holds none."""
    from gateway.studio.access import members_holding_studio

    return bool((await members_holding_studio([owner], org)).get(owner.strip().lower()))


def schedule_refusal(serialized: Any, gate: str) -> tuple[str, str] | None:
    """The end of a schedule run whose write takes values of a record, or None
    (BRAIN-5d). A schedule has no record. Without this, the plan would hold the
    text of the reference, with the flag on or off. A publish refused each
    ``{{`` before 5d, so no other run changes."""
    blocks = _blocks(serialized)
    for nid in _below(serialized, gate):
        if _is_write(blocks.get(nid)) and record_refs.holds_mark(blocks[nid].get("config")):
            return _ended(record_values.NO_RECORD_VALUES)
    return None


class _NoCard(Exception):
    """This run gets no card now. The text is the error of the run."""


#: BRAIN-5f-3c. The run ended while its step ran, and its change may have a new start.
RUN_ENDED = "The run ended before its approval card. This step made no card and wrote nothing."
#: The same, when the pause of the run was never stored.
STILL_RUNNING = (
    "The pause of the run could not be stored. This step made no card and wrote nothing."
)
_LOCK_RUN = "SELECT status FROM workflow_runs WHERE id = CAST(:run AS uuid) FOR NO KEY UPDATE"


async def _take_place(db: Any, *, workflow_id: str, run_id: str, waits: bool) -> None:
    """Raise :class:`_NoCard` unless the run may make its card now. The caller holds the lock on
    the workflow, and both locks hold to the commit of the card. Another process can have ended
    this run, and its change can have a new start. *waits* is ``record_queue.can_wait``."""
    status = (await db.execute(text(_LOCK_RUN), {"run": run_id})).scalar()
    if status != "paused":
        raise _NoCard(STILL_RUNNING if status == "running" else RUN_ENDED)
    if await _open_cards(db, workflow_id, run_id if waits else None) >= OPEN_CARDS_MAX:
        raise _NoCard(CAP_REASON)


async def hold(
    *,
    run_id: str,
    workflow_id: str,
    workflow_name: str,
    node_id: str,
    node_label: str,
    serialized: dict[str, Any],
    snapshot: dict[str, Any],
    organization_id: str | None,
    owner_of: Callable[[str, str | None], Awaitable[tuple[str, str]]],
    session: Callable[[str | None], Any],
) -> tuple[str, str] | None:
    """Ask the owner of the workflow for one write, or say why not.

    None when the run is parked on its card. Else ``(status, error)``, and the
    caller ends the run with it: ``cancelled`` for the cap and for each refusal,
    and ``failed`` for a fault (:func:`is_refusal`). Nothing is stored then, because the card, its task and
    the pause row are one transaction. It never files a broker card.

    *owner_of* and *session* are ``service._workflow_owner`` and
    ``service._run_session``."""
    from gateway.routes.workflows import record_queue  # late: it imports this module

    org = str(organization_id or "").strip().lower()
    code: str | None = None
    waits = False
    try:
        code = NOT_A_CHANGE
        if org:
            async with _tenant_session(org) as db:
                run = await _from_record_change(db, run_id)
                if run is not None:
                    code = flag_refusal(org)
                    waits = record_queue.can_wait(
                        org, serialized, (str(run.package_id), str(run.record_id), run.change_id))
        if code is not None:
            return _ended(code)
        write = next((n for n in _below(serialized, node_id)
                      if _is_write(_blocks(serialized).get(n))), "")
        config, gate = _step(serialized, write)
        if gate != node_id:
            return _ended(BAD_STEP)
        if record_refs.problem(config) is not None:
            return _ended(NOT_FIXED)
        try:
            _, owner = await owner_of(workflow_id, organization_id)
        except NodeExecutionError:  # no row, so no owner
            return _ended(WORKFLOW_GONE)
        if record_refs.references(config) and not await _may_use_studio(owner, org):
            return _ended("no_feature")
        if await _paused(org, workflow_id):
            return _ended(WORKFLOW_PAUSED)
        # BRAIN-5g: the CRM reader opens its own sessions, so it runs before this one.
        values = await record_values.prepared(config, org=org, run_id=run_id, member=owner)
        token = bind_tenant(org)
        try:
            async with session(organization_id) as db:
                refused = await _workflow_refusal(
                    db, _LOCK_CARD, workflow_id=workflow_id, node_id=write,
                    serialized=serialized, owner=owner)
                if refused is not None:
                    raise park.ParkRefused(refused)
                await _take_place(db, workflow_id=workflow_id, run_id=run_id, waits=waits)
                await park.park_with_decision(
                    db, organization_id=org, owner=owner, workflow_id=workflow_id,
                    workflow_name=workflow_name, run_id=run_id, node_id=node_id,
                    node_label=node_label, snapshot=snapshot, record_write=True, values=values)
        finally:
            release_tenant(token)
    except asyncio.CancelledError:
        raise
    except _NoCard as exc:
        return "cancelled", str(exc)
    except Exception as exc:
        reason = str(getattr(exc, "reason", "") or "")
        _log.warning("workflows.record_write_card_refused", run_id=run_id,
                     reason=(reason or type(exc).__name__)[:80])
        if reason in ("owner_not_member", "no_owner"):
            reason = OWNER_GONE
        return (_ended(reason, getattr(exc, "field", None)) if reason in WORDS
                else _ended(CARD_FAILED))
    _log.info("workflows.record_write_parked", run_id=run_id)
    await park.bump_owner_my_day(org, owner)
    return None


# ── The write ───────────────────────────────────────────────────────────────

_CLAIM_SQL = (
    "UPDATE workflow_run_pauses "
    f"   SET snapshot = snapshot || jsonb_build_object('{WRITTEN}', true) "
    " WHERE id = CAST(:pid AS uuid) AND run_id = CAST(:run AS uuid) "
    f"   AND status <> 'rejected' AND (snapshot ->> '{WRITTEN}') IS NULL RETURNING id"
)


async def _claim(db: Any, *, pause_id: str, run_id: str) -> bool:
    """Take the ONE write of the card, in the transaction of the write. A
    second taker waits for the row, and then finds the mark."""
    return (await db.execute(text(_CLAIM_SQL), {"pid": pause_id, "run": run_id})
            ).fetchone() is not None


async def refusal_at_write(
    db: Any, *, org: str, run_id: str, workflow_id: str, node_id: str, serialized: Any,
    owner: str, pause_id: str,
) -> str | None:
    """Why the approved write may not run NOW, or None. ``run_workflow_write``
    calls it in the transaction of the write, after its own checks. The locks
    hold to the commit, so no disable, publish or delete comes in between. The
    claim is the last step."""
    if not studio_write_on(org):
        return NOT_A_CHANGE
    run = await _from_record_change(db, run_id)
    if run is None:
        return NOT_A_CHANGE
    if not await park._owner_in_org(db, owner, org):
        return OWNER_GONE
    refused = await _workflow_refusal(
        db, _LOCK_WRITE, workflow_id=workflow_id, node_id=node_id, serialized=serialized,
        owner=owner)
    if refused is None:
        # BRAIN-5f: the field still has the value that started the run. Before
        # the claim, so a refused write takes no mark.
        refused = await record_condition.refusal_at_write(
            db, org=org, owner=owner, run=run, run_id=run_id)
    if refused is not None:
        return refused
    return None if await _claim(db, pause_id=pause_id, run_id=run_id) else SPENT


async def before_write(
    *, org: str, run_id: str, workflow_id: str, node_id: str, serialized: Any, owner: str,
    decision_id: str, pause_id: str,
) -> tuple[str | None, dict[str, Any]]:
    """``(code, {})`` when the write may not run, else ``(None, extra)``.
    *extra* goes to ``invoke.run_workflow_write``: the version of the app that
    the card named, and :func:`refusal_at_write` bound to this run."""
    if await _paused(org, workflow_id):
        return WORKFLOW_PAUSED, {}
    async with _tenant_session(org) as db:
        version = await park.approved_app_version(
            db, organization_id=org, owner=owner, decision_id=decision_id, run_id=run_id,
            pause_id=pause_id)
    if version is None:
        return NOT_APPROVED, {}

    async def still(db: Any) -> str | None:
        # BRAIN-5g: after the digest, so these links are the links of the card.
        if (values is not None and values.found is not None
                and (closed := values.found.refused_link()) is not None):
            return closed[0]
        return await refusal_at_write(
            db, org=org, run_id=run_id, workflow_id=workflow_id, node_id=node_id,
            serialized=serialized, owner=owner, pause_id=pause_id)

    config = _step(serialized, node_id)[0]
    if record_refs.problem(config) is not None:
        return NOT_FIXED, {}
    try:
        values = await record_values.prepared(config, org=org, run_id=run_id, member=owner)
    except park.ParkRefused as exc:
        return exc.reason, {}
    except Exception as exc:
        # A fault and no refusal. Its text can hold an id, and the run stores it.
        _log.warning("workflows.record_write_unprepared", run_id=run_id, error=type(exc).__name__)
        raise NodeExecutionError(words(WRITE_FAILED)) from None
    return None, {"expected_version": version, "still_allowed": still,
                  **({"resolve": values} if values is not None else {})}


# ── The restart ─────────────────────────────────────────────────────────────

_CUT_SQL = (
    "SELECT DISTINCT ON (r.id) r.id AS run_id, p.id AS pause_id, p.node_id, p.status, "
    "       p.snapshot, (d.payload ->> :key) IS NOT NULL AS bound "
    "  FROM workflow_runs r "
    "  JOIN workflow_run_pauses p ON p.run_id = r.id "
    "  LEFT JOIN pm_decisions d ON d.id = CAST(p.snapshot ->> 'decision_id' AS uuid) "
    " WHERE r.status = 'running' AND r.trigger_kind = 'event' "
    " ORDER BY r.id, p.created_at DESC"
)
_REPARK_PAUSE_SQL = (
    "UPDATE workflow_run_pauses SET status = 'pending', resolved_at = NULL "
    f" WHERE id = CAST(:pid AS uuid) AND status = 'resolved' AND (snapshot ->> '{WRITTEN}') IS NULL "
    "RETURNING id"
)
_REPARK_RUN_SQL = (
    "UPDATE workflow_runs SET status = 'paused' "
    " WHERE id = CAST(:run AS uuid) AND status = 'running'"
)


async def repark_unwritten(db: Any, org: str) -> int:
    """Put each run that a dead process left between the yes and the write back
    on its card, in the session *db* of the startup sweep.

    The answer stays stored, so the next scan resumes the run and the write
    runs through each check again. Only a run whose LAST pause is an answered
    write card with no mark goes back, and only when nothing but the write
    stands directly below that approval. Else another step could run two times,
    and the sweep fails the run as before."""
    if not studio_write_on(org):
        return 0
    back = 0
    for row in (await db.execute(text(_CUT_SQL), {"key": park.APP_VERSION})).fetchall():
        snapshot = parse_jsonb(row.snapshot, {}) or {}
        serialized = snapshot.get("serialized")
        below = _below(serialized, str(row.node_id))
        if (not row.bound or row.status != "resolved" or len(below) != 1
                or not gate_is_for_write(serialized, str(row.node_id))):
            continue
        won = (await db.execute(text(_REPARK_PAUSE_SQL), {"pid": str(row.pause_id)})).fetchone()
        if won is not None:
            await db.execute(text(_REPARK_RUN_SQL), {"run": str(row.run_id)})
            back += 1
    if back:
        _log.info("workflows.record_write_reparked", organization_id=org, count=back)
    return back
