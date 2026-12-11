"""CRM · the test submit of a web form (CRM-M10-UX-4, task 5014).

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms", the
"UX-4 build notes", which win where they differ. Epic 4933. No migration.

    POST /crm/forms/{form_id}/test   {fields, tag, marketing}
        -> {outcome, record_kind, record, place, task_to, consent, mail, mail_on, door}

**Why not the door.** The door is anonymous, and its token is public. A test
flag on the door is a flag that any outsider can set. So the door has no test
mode, and this member route is the one test.

**The gates, in order.** The CRM router (the kill switch, ``feature:crm``, the
access rule). ``flags.require_crm_forms``: 404 off ``CRM_FORMS_ORGS``, before
the body is read. ``admin:access:manage``, else 403 ``not_crm_admin``. The
shape of the body, else 422. A Mirror org is 409 ``mirror_mode_create``. An
unknown or deleted form is 404. A closed form, and a form past ``closes_at``,
is 409 ``form_closed``, as the door treats it. A DRAFT gets the checks of a
publish (``forms.check_publish``), with their own 422 code. A live or paused
form gets none, so the test does what the door does: a mapping that broke
gives ``needs_fix``, and an owner who left gives the fallback owner. A NUL
or a lone surrogate in an answer, and a bad answer
(``public_form.check_values``), give 400 ``invalid`` with ``fields``, the texts
of the door.

**One test at a time for each org.** ``pg_try_advisory_xact_lock`` on the org
(:func:`lock_key`). A second test of the org while one runs gets 429
``test_busy`` at once, and waits for no lock. So a member who presses Test
again and again holds the form lock for one write at a time, and a real post
waits for one test at most.

**The run.** In one savepoint, in the lock order of the door: the mode ``FOR
SHARE`` (the Mirror check), the form ``FOR UPDATE``
(``public_form.lock_form_by_id``), then ``public_form.write_post``, the ONE
write of a post that the door calls too. The route reads what the post wrote.
Then it rolls the savepoint back, also when a statement raises. The test
skips the honeypot, the fill time, the consent version, the retry key, the
daily cap, the minute limit, the retry job, the ``submissions_total`` bump and
the event. So nothing stays: no record, no note, no task, no submission, no
consent row, no mail row, no job, no event, and no move of ``rr_cursor`` or
``version``. The rollback of the savepoint frees the form row lock and the
advisory locks of the write at once (Postgres frees each lock that a
savepoint took when it rolls back). Only the mode ``FOR SHARE`` and the test
lock of the org stay, to the end of the request.

**The answer.** ``record`` is set for a NEW lead or deal: ``created``,
``needs_fix``, and a ``linked`` deal post, which makes a new deal for a known
contact. It holds the values that the post wrote on that record, and its
owner. A record of a module of the company (WF-2c) shows the same way, and its
``place`` names the module and the stage.
For a ``linked`` lead post and ``duplicate`` it is None, and the answer
names no id, no owner and no value of the match. ``place`` says where the new
record lands (WF-2a and WF-2b): ``pipeline`` and ``stage`` are the names on the
record, ``choice`` is the answer whose rule picked the place, ``other`` is True
when the form has rules and none picked it ("Anything else"), and ``gone`` is
True when the place that the form names is gone. It is None with no new record.
``task_to`` is the owner of the task: the owner of the new record, ``match_owner`` when the task goes to
the owner of a matched lead or contact, the owner of the form when that owner
is not active, or None. ``mail`` is the value of ``form_mail.enqueue``, and
``mail_on`` says whether the thank-you mail of the form is on. ``door`` says
what the door does with a real post now (:data:`DOOR_STATES`): only ``open``
takes one.

**The draft of a live form** (WF-3c). ``draft: true`` tests the changes that wait
for Update. The savepoint first writes them with ``forms.save_change``, so the
codes of an Update apply. With no change it is 409 ``nothing_pending``. Off
``CRM_FORM_DRAFT_ORGS`` the key is 422, as each unknown key is.

**The log.** One line ``crm.forms.tested`` with the form id, the outcome
and the door state. No answer, no address and no value. With the mail on, the
write also logs ``crm.form_mail.enqueued`` with the form id and the result, as
a real post does. That line holds no address either.

**Tenancy (R5).** The org is the bound session of the request. No body key
names an org, a member or a record. Each statement runs in the one
``tenant_session``, so RLS binds it.

Fences: ``tests/unit/test_crm_form_test.py`` and
``tests/unit/test_crm_form_test_r8.py`` (R8, two orgs).
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from fastapi import Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from gateway import form_targets, public_door
from gateway.routes.crm import flags, form_mail, form_module, form_routing, public_form
from gateway.routes.crm.core import _tenant_session, current_tenant, router
from gateway.routes.crm.form_deal import DEAL_KEYS
from gateway.routes.crm.form_lead import LEAD_COLUMN_KEYS
from gateway.routes.crm.forms import (
    FormIn,
    _form_id,
    _form_in_of,
    _load,
    _member,
    _read_json,
    _refuse_mirror,
    _refused,
    _require_admin,
    check_publish,
    draft_of,
    save_change,
)
from gateway.studio.packages_store import is_org_object
from sqlalchemy import text

_log = get_logger("gateway.crm.form_test")

_GATE = [Depends(flags.require_crm_forms)]

#: The keys of the body.
BODY_KEYS: frozenset[str] = frozenset({"fields", "tag", "marketing"})
#: One key more while the org is on ``CRM_FORM_DRAFT_ORGS`` (WF-3c): test the changes
#: of a live form that wait, and not the live form.
DRAFT_KEY = "draft"

#: The value of ``task_to`` for a task on a person that the post matched.
MATCH_OWNER = "match_owner"

#: The text of 429 ``test_busy``.
BUSY_TEXT = "A test of a form of your company runs now. Try again in a moment."

#: The keys of a new record that the answer shows, by record kind.
RECORD_KEYS: dict[str, frozenset[str]] = {
    "lead": frozenset({*LEAD_COLUMN_KEYS, "lead_name", "custom"}),
    "deal": frozenset({*DEAL_KEYS, "custom"}),
}

#: The states of the door of the form, for the ``door`` key of the answer.
#: Only ``open`` takes a real post now.
DOOR_STATES: tuple[str, ...] = ("open", "draft", "paused", "full_today", "door_off")

_LOCK_SQL = "SELECT pg_try_advisory_xact_lock(hashtextextended(:k, 0)) AS got"

#: The new record of a post, as JSON. The table comes from :data:`_TABLES`.
_RECORD_SQL = "SELECT to_jsonb(t) AS rec FROM {table} t WHERE t.id = CAST(:r AS uuid)"
_TABLES: dict[str, str] = {"lead": "crm_leads", "deal": "crm_deals"}

#: The names of the pipeline and the stage of the new record.
_PLACE_SQL: dict[str, str] = {
    "lead": (
        "SELECT p.name AS pipeline, s.name AS stage FROM crm_leads r "
        "LEFT JOIN crm_pipelines p ON p.id = r.pipeline_id AND p.kind = 'lead' "
        "LEFT JOIN crm_lead_statuses s ON s.id = r.status_id WHERE r.id = CAST(:r AS uuid)"
    ),
    "deal": (
        "SELECT p.name AS pipeline, s.name AS stage FROM crm_deals r "
        "LEFT JOIN crm_pipelines p ON p.id = r.pipeline_id AND p.kind = 'deal' "
        "LEFT JOIN crm_deal_statuses s ON s.id = r.status_id WHERE r.id = CAST(:r AS uuid)"
    ),
}

#: The owner of a person that a ``linked`` lead post matched. The answer never
#: shows it. The route only compares it with the owner of the task.
_MATCH_OWNER_SQL: dict[str, str] = {
    "lead": "SELECT owner_email FROM crm_leads WHERE id = CAST(:r AS uuid)",
    "contact": "SELECT owner_email FROM crm_contacts WHERE id = CAST(:r AS uuid)",
}

#: The task that this post wrote. ``now()`` is the start of the transaction,
#: so a row of an earlier post never matches.
_TASK_SQL = (
    "SELECT created_by FROM crm_activities WHERE type = 'task' AND created_at = now() "
    "AND meta->>'form_id' = :f AND (lead_id = CAST(:r AS uuid) OR contact_id = CAST(:r AS uuid) "
    "OR deal_id = CAST(:r AS uuid)) ORDER BY id LIMIT 1"
)


def lock_key(org: str) -> str:
    """The advisory lock key of the tests of one org."""
    return f"crm-form-test:{org}"


def _body_error(loc: str, kind: str, msg: str) -> RequestValidationError:
    return RequestValidationError([{"type": kind, "loc": ("body", loc), "msg": msg}])


def parse_body(raw: Any) -> tuple[Any, str | None, bool]:
    """``(fields, tag, marketing)`` of the body, or 422 in the shape of
    FastAPI. ``marketing`` counts only as the JSON ``true``."""
    if not isinstance(raw, dict):
        raise RequestValidationError([{"type": "dict_type", "loc": ("body",),
                                       "msg": "The body is an object."}])
    unknown = sorted(str(k) for k in set(raw) - BODY_KEYS)
    if unknown:
        raise RequestValidationError([{"type": "extra_forbidden", "loc": ("body", k),
                                       "msg": "This key is not a key of a test."} for k in unknown])
    fields = raw.get("fields", {})
    if not isinstance(fields, dict):
        raise _body_error("fields", "dict_type", "The answers are an object.")
    tag = raw.get("tag")
    if tag is not None and not isinstance(tag, str):
        raise _body_error("tag", "string_type", "The tag is text.")
    marketing = raw.get("marketing")
    if marketing is not None and marketing is not True:
        raise _body_error("marketing", "literal_error", "The marketing tick is true or absent.")
    return fields, tag, marketing is True


def _invalid(errors: dict[str, str]) -> HTTPException:
    return HTTPException(status_code=400, detail={
        "code": "invalid", "message": "Some answers are not valid.", "fields": errors})


def _closed(form: Any) -> bool:
    """True for a form that the door treats as closed: the status ``closed``,
    or a ``closes_at`` that is past (``public_form._past``)."""
    return form.status == "closed" or public_form._past(form)


def _form_closed() -> HTTPException:
    return _refused("form_closed", "This form is closed.", status=409)


async def door_state(db: Any, org: str, form: Any) -> str:
    """What the door does with a real post now, one of :data:`DOOR_STATES`.
    A draft and a paused form take no post. A live form takes none when
    ``PUBLIC_DOOR_ORGS`` does not hold the org, or when the stored posts of
    this UTC day reached ``daily_cap``. It reads the day count of the door
    (``public_form._COUNTS_SQL``), before the write of the test."""
    if form.status != "live":
        return "paused" if form.status == "paused" else "draft"
    if not public_door.door_allowed(org):
        return "door_off"
    counts = (await db.execute(text(public_form._COUNTS_SQL), {"f": str(form.id)})).first()
    if counts is not None and int(counts.today or 0) >= int(form.daily_cap):
        return "full_today"
    return "open"


def mail_on(org: str, form: Any) -> bool:
    """True when the thank-you mail of the form is on: the org is on
    ``CRM_FORMS_MAIL_ORGS`` and the stored block is enabled. The answer says
    "off" only when this is False."""
    block = form_mail.stored_block(getattr(form, "confirmation_mail", None))
    return bool(flags.forms_mail_allowed(org) and block and block.get("enabled"))


def _made_new(made: form_targets.Made) -> bool:
    """True for a post that made a new lead or deal. That is ``created`` and
    ``needs_fix``, and a ``linked`` deal post, which makes a new deal for a
    known contact. A ``linked`` lead post and a ``duplicate`` make none."""
    new = made.outcome in ("created", "needs_fix") or (
        made.outcome == "linked" and made.record_kind == "deal")
    return bool(new and made.record_kind in _TABLES and made.record_id)


def _made_module(made: form_targets.Made) -> bool:
    """True for a post that made a record of a module of the company (WF-2c)."""
    return made.outcome in ("created", "linked", "needs_fix") and is_org_object(made.record_kind)


async def _place(db: Any, made: form_targets.Made, form: Any, fields: list[dict[str, Any]],
                 answers: dict[str, Any]) -> dict[str, Any] | None:
    """Where the new record of the post landed, by name (WF-2a and WF-2b), or
    None for no new record. It names no id."""
    if _made_module(made):
        rec = await form_module.made_record(db, made)
        return None if rec is None else {
            "pipeline": rec["module"], "stage": rec["stage"], "choice": None, "other": False,
            "gone": False}
    if not _made_new(made):
        return None
    row = (await db.execute(text(_PLACE_SQL[str(made.record_kind)]),
                            {"r": made.record_id})).first()
    if row is None:
        return None
    picked = await form_routing.place_for(db, form, fields, answers)
    has_rules = form_routing.switch_key(form) is not None
    return {"pipeline": row.pipeline, "stage": row.stage, "choice": picked.choice,
            "other": has_rules and picked.choice is None, "gone": picked.note is not None}


async def _record(db: Any, made: form_targets.Made) -> dict[str, Any] | None:
    """The values that the post wrote on its NEW lead or deal, and its owner,
    or None for no new record (:func:`_made_new`)."""
    if _made_module(made):
        rec = await form_module.made_record(db, made)
        return None if rec is None else {
            "values": rec["values"], "owner_email": rec["owner"]}
    if not _made_new(made):
        return None
    table = _TABLES[str(made.record_kind)]
    row = (await db.execute(text(_RECORD_SQL.format(table=table)), {"r": made.record_id})).first()
    if row is None:
        return None
    rec = public_form._json(row.rec) or {}
    keys = RECORD_KEYS[str(made.record_kind)]
    values = {k: v for k, v in rec.items() if k in keys and v not in (None, "", {}, [])}
    return {"values": values, "owner_email": rec.get("owner_email")}


async def _task_to(db: Any, fid: str, made: form_targets.Made) -> str | None:
    """Who gets the task of the post, or None for no task.

    A new lead or deal (also the new deal of a ``linked`` deal post): the
    address of the task owner, which is the owner of the new record. A
    ``linked`` lead post: :data:`MATCH_OWNER` when the task goes to the owner
    of the match. ``form_lead`` gives it to the owner of the form when that
    owner is not active, and then the answer names the owner of the form."""
    if made.outcome not in ("created", "needs_fix", "linked") or not made.record_id:
        return None
    on = made.record_id
    if _made_module(made):  # WF-2c: the task is on the contact of the record
        on = ((await form_module.made_record(db, made)) or {}).get("contact_id")
        if on is None:
            return None
    row = (await db.execute(text(_TASK_SQL), {"f": fid, "r": on})).first()
    if row is None:
        return None
    to = str(row.created_by)
    sql = _MATCH_OWNER_SQL.get(str(made.record_kind))
    if made.outcome == "linked" and sql is not None:
        match = (await db.execute(text(sql), {"r": made.record_id})).first()
        if match is not None and str(match.owner_email or "").lower() == to.lower():
            return MATCH_OWNER
    return to


async def answer_of(db: Any, fid: str, wrote: public_form.Wrote, *, door: str,
                    mail_is_on: bool,
                    post: tuple[Any, list[dict[str, Any]], dict[str, Any]] | None = None,
                    ) -> dict[str, Any]:
    """The answer of a test, read in the savepoint before the rollback. *post*
    is the form, its questions and the answers, for :func:`_place`."""
    made = wrote.made
    return {
        "outcome": made.outcome,
        "record_kind": made.record_kind,
        "record": await _record(db, made),
        "place": await _place(db, made, *post) if post is not None else None,
        "task_to": await _task_to(db, fid, made),
        "consent": list(wrote.consent),
        "mail": wrote.mail,
        "mail_on": mail_is_on,
        "door": door,
    }


def _unavailable() -> HTTPException:
    return _refused("unavailable", "The test did not run. Nothing was kept. Try again.",
                    status=503)


async def _roll_back(sp: Any, fid: str) -> None:
    """Roll the savepoint back. A rollback that raises (a dead connection) is
    503 ``unavailable``, never a 500 and never a commit: the raise leaves the
    ``tenant_session``, which then rolls the whole transaction back."""
    if not sp.is_active:
        return
    try:
        await sp.rollback()
    except Exception as exc:
        _log.warning("crm.forms.test_rollback_failed", form_id=fid,
                     error_class=type(exc).__name__)
        raise _unavailable() from None


async def run_form_test(db: Any, org: str, fid: str, fields: list[dict[str, Any]],
                        answers: dict[str, Any], tag_raw: str | None,
                        marketing: bool, apply: Any = None) -> dict[str, Any]:
    """The run of one test, in one savepoint that ALWAYS rolls back. Returns
    the answer. *apply* (WF-3c) writes the waiting changes of a live form first,
    in the same savepoint. A fault of the write, or of the rollback, is 503
    ``unavailable``."""
    sp = await db.begin_nested()
    try:
        locked = await public_form.lock_form_by_id(db, fid)
        if locked is None:
            raise HTTPException(status_code=404, detail="Form not found")
        if _closed(locked):
            raise _form_closed()
        if apply is not None:
            await apply()
            locked = await public_form.lock_form_by_id(db, fid)
            if _closed(locked):
                raise _form_closed()
        contact = public_form._contact(locked)
        if contact is None:
            raise _refused("privacy_contact_required",
                           "Add the email address that takes privacy requests for this form.")
        door = await door_state(db, org, locked)
        wording = await public_form._wording(db, org, contact)
        wrote = await public_form.write_post(
            db, org, locked, locked, await form_targets.post_target(db, str(locked.target)),
            fields, answers, public_form._tag(tag_raw, locked),
            consent={"marketing": True} if marketing else None, wording=wording,
            idem=None, utm=None, page_url=None, referrer=None, address_hash=None)
        return await answer_of(db, fid, wrote, door=door, mail_is_on=mail_on(org, locked),
                               post=(locked, fields, answers))
    except HTTPException:
        raise
    except Exception as exc:  # the test keeps nothing, and says so
        _log.warning("crm.forms.test_failed", form_id=fid, error_class=type(exc).__name__)
        raise _unavailable() from None
    finally:
        await _roll_back(sp, fid)


@router.post("/forms/{form_id}/test", dependencies=_GATE)
async def form_test_submit(form_id: str, request: Request,
                           user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Run the write of a real post on a saved form, answer what it did, and
    keep nothing. A CRM admin only."""
    _require_admin(user)
    member = _member(user)
    fid = _form_id(form_id)
    raw = await _read_json(request)
    draft = False
    if isinstance(raw, dict) and DRAFT_KEY in raw and flags.form_draft_allowed(current_tenant()):
        if not isinstance(raw[DRAFT_KEY], bool):
            raise _body_error(DRAFT_KEY, "bool_type", "The draft key is true or false.")
        draft, raw = raw[DRAFT_KEY], {k: v for k, v in raw.items() if k != DRAFT_KEY}
    given, tag_raw, marketing = parse_body(raw)
    async with _tenant_session() as db:
        await _refuse_mirror(db)
        org = str(current_tenant())
        row = await _load(db, fid)
        if _closed(row):
            raise _form_closed()
        # A draft has never passed a publish, so it gets the checks of one. A
        # live or paused form is tested as the door treats it: a mapping that
        # broke gives ``needs_fix``, and an owner who left gives the fallback.
        if row.status == "draft":
            await check_publish(db, FormIn.model_validate(_form_in_of(row)), member)
        if public_form._unstorable({"fields": given, "tag": tag_raw}):
            raise _invalid({})
        shown, apply = row, None
        if draft:
            # WF-3c: an Update of the waiting changes, with the checks of one. The
            # savepoint of the test takes all of it back.
            held = (await draft_of(db, fid)).values
            if not held:
                raise _refused("nothing_pending", "This form has no changes to test.", status=409)
            shown = SimpleNamespace(**{**row._mapping, **held})

            async def apply() -> None:
                # The history row of it goes with the savepoint, so "ui" reaches nobody.
                await save_change(db, user, "ui", await _load(db, fid, lock=True), held)

        fields = list(public_form._json(shown.fields) or [])
        answers, errors = public_form.check_values(fields, given, form_routing.switch_key(shown))
        if errors:
            raise _invalid(errors)
        got = (await db.execute(text(_LOCK_SQL), {"k": lock_key(org)})).first()
        if got is None or not got.got:
            raise _refused("test_busy", BUSY_TEXT, status=429)
        out = await run_form_test(db, org, fid, fields, answers, tag_raw, marketing, apply)
    _log.info("crm.forms.tested", form_id=fid, outcome=out["outcome"], door=out["door"])
    return out


__all__ = [
    "BODY_KEYS",
    "DOOR_STATES",
    "MATCH_OWNER",
    "RECORD_KEYS",
    "answer_of",
    "door_state",
    "form_test_submit",
    "lock_key",
    "mail_on",
    "parse_body",
    "run_form_test",
]
