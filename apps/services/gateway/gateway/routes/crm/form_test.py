"""CRM · the test submit of a web form (CRM-M10-UX-4, task 5014).

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms", the
"UX-4 build notes", which win where they differ. Epic 4933. No migration.

    POST /crm/forms/{form_id}/test   {fields, tag, marketing}
        -> {outcome, record_kind, record, task_to, consent, mail}

**Why not the door.** The door is anonymous, and its token is public. A test
flag on the door is a flag that any outsider can set. So the door has no test
mode, and this member route is the one test.

**The gates, in order.** The CRM router (the kill switch, ``feature:crm``, the
access rule). ``flags.require_crm_forms``: 404 off ``CRM_FORMS_ORGS``, before
the body is read. ``admin:access:manage``, else 403 ``not_crm_admin``. The
shape of the body, else 422. A Mirror org is 409 ``mirror_mode_create``. An
unknown or deleted form is 404. A closed form is 409 ``form_closed``. The
checks of a publish (``forms.check_publish``) give their own 422 code. A NUL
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

**The answer.** ``record`` is set for ``created`` and ``needs_fix`` only: the
values that the post wrote on the new lead or deal, and its owner. For
``linked`` and ``duplicate`` it is None, and the answer names no id and no
owner of the match. ``task_to`` is the owner of a new record, ``match_owner``
for a task of a ``linked`` post, or None.

**The log.** One line ``crm.forms.tested`` with the form id and the outcome.
No answer, no address and no value.

**Tenancy (R5).** The org is the bound session of the request. No body key
names an org, a member or a record. Each statement runs in the one
``tenant_session``, so RLS binds it.

Fences: ``tests/unit/test_crm_form_test.py`` and
``tests/unit/test_crm_form_test_r8.py`` (R8, two orgs).
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from fastapi import Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from gateway import form_targets
from gateway.routes.crm import flags, public_form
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
)
from sqlalchemy import text

_log = get_logger("gateway.crm.form_test")

_GATE = [Depends(flags.require_crm_forms)]

#: The keys of the body.
BODY_KEYS: frozenset[str] = frozenset({"fields", "tag", "marketing"})

#: The value of ``task_to`` for a task on a person that the post matched.
MATCH_OWNER = "match_owner"

#: The text of 429 ``test_busy``.
BUSY_TEXT = "A test of a form of your company runs now. Try again in a moment."

#: The keys of a new record that the answer shows, by record kind.
RECORD_KEYS: dict[str, frozenset[str]] = {
    "lead": frozenset({*LEAD_COLUMN_KEYS, "lead_name", "custom"}),
    "deal": frozenset({*DEAL_KEYS, "custom"}),
}

_LOCK_SQL = "SELECT pg_try_advisory_xact_lock(hashtextextended(:k, 0)) AS got"

#: The new record of a post, as JSON. The table comes from :data:`_TABLES`.
_RECORD_SQL = "SELECT to_jsonb(t) AS rec FROM {table} t WHERE t.id = CAST(:r AS uuid)"
_TABLES: dict[str, str] = {"lead": "crm_leads", "deal": "crm_deals"}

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


async def _record(db: Any, made: form_targets.Made) -> dict[str, Any] | None:
    """The values that the post wrote on its new lead or deal, and its owner.
    Only for ``created`` and ``needs_fix``."""
    table = _TABLES.get(str(made.record_kind))
    if made.outcome not in ("created", "needs_fix") or table is None or not made.record_id:
        return None
    row = (await db.execute(text(_RECORD_SQL.format(table=table)), {"r": made.record_id})).first()
    if row is None:
        return None
    rec = public_form._json(row.rec) or {}
    keys = RECORD_KEYS[str(made.record_kind)]
    values = {k: v for k, v in rec.items() if k in keys and v not in (None, "", {}, [])}
    return {"values": values, "owner_email": rec.get("owner_email")}


async def _task_to(db: Any, fid: str, made: form_targets.Made) -> str | None:
    """Who gets the task of the post: the owner of a new record, or
    :data:`MATCH_OWNER` for a ``linked`` post. None for no task."""
    if made.outcome not in ("created", "needs_fix", "linked") or not made.record_id:
        return None
    row = (await db.execute(text(_TASK_SQL), {"f": fid, "r": made.record_id})).first()
    if row is None:
        return None
    return MATCH_OWNER if made.outcome == "linked" else str(row.created_by)


async def answer_of(db: Any, fid: str, wrote: public_form.Wrote) -> dict[str, Any]:
    """The answer of a test, read in the savepoint before the rollback."""
    made = wrote.made
    return {
        "outcome": made.outcome,
        "record_kind": made.record_kind,
        "record": await _record(db, made),
        "task_to": await _task_to(db, fid, made),
        "consent": list(wrote.consent),
        "mail": wrote.mail,
    }


async def run_form_test(db: Any, org: str, fid: str, fields: list[dict[str, Any]],
                   answers: dict[str, Any], tag_raw: str | None, marketing: bool) -> dict[str, Any]:
    """The run of one test, in one savepoint that ALWAYS rolls back. Returns
    the answer. A fault of the write is 503 ``unavailable``."""
    sp = await db.begin_nested()
    try:
        locked = await public_form.lock_form_by_id(db, fid)
        if locked is None:
            raise HTTPException(status_code=404, detail="Form not found")
        if locked.status == "closed":
            raise _refused("form_closed", "This form is closed.", status=409)
        contact = public_form._contact(locked)
        if contact is None:
            raise _refused("privacy_contact_required",
                           "Add the email address that takes privacy requests for this form.")
        wording = await public_form._wording(db, org, contact)
        wrote = await public_form.write_post(
            db, org, locked, locked, form_targets.target_for(str(locked.target)), fields,
            answers, public_form._tag(tag_raw, locked),
            consent={"marketing": True} if marketing else None, wording=wording,
            idem=None, utm=None, page_url=None, referrer=None, address_hash=None)
        return await answer_of(db, fid, wrote)
    except HTTPException:
        raise
    except Exception as exc:  # the test keeps nothing, and says so
        _log.warning("crm.forms.test_failed", form_id=fid, error_class=type(exc).__name__)
        raise _refused("unavailable", "The test did not run. Nothing was kept. Try again.",
                       status=503) from None
    finally:
        if sp.is_active:
            await sp.rollback()


@router.post("/forms/{form_id}/test", dependencies=_GATE)
async def form_test_submit(form_id: str, request: Request,
                    user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Run the write of a real post on a saved form, answer what it did, and
    keep nothing. A CRM admin only."""
    _require_admin(user)
    member = _member(user)
    fid = _form_id(form_id)
    given, tag_raw, marketing = parse_body(await _read_json(request))
    async with _tenant_session() as db:
        await _refuse_mirror(db)
        org = str(current_tenant())
        row = await _load(db, fid)
        if row.status == "closed":
            raise _refused("form_closed", "This form is closed.", status=409)
        await check_publish(db, FormIn.model_validate(_form_in_of(row)), member)
        if public_form._unstorable({"fields": given, "tag": tag_raw}):
            raise _invalid({})
        fields = list(public_form._json(row.fields) or [])
        answers, errors = public_form.check_values(fields, given)
        if errors:
            raise _invalid(errors)
        got = (await db.execute(text(_LOCK_SQL), {"k": lock_key(org)})).first()
        if got is None or not got.got:
            raise _refused("test_busy", BUSY_TEXT, status=429)
        out = await run_form_test(db, org, fid, fields, answers, tag_raw, marketing)
    _log.info("crm.forms.tested", form_id=fid, outcome=out["outcome"])
    return out


__all__ = [
    "BODY_KEYS",
    "MATCH_OWNER",
    "RECORD_KEYS",
    "answer_of",
    "form_test_submit",
    "lock_key",
    "parse_body",
    "run_form_test",
]
