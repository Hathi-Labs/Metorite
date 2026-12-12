"""CRM · the hosted page and the submit pipeline of a web form (CRM-FORMS S3).

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms", the
public routes, the answers of the submit route and the "S3 build notes",
which win where they differ. Task 4937, epic 4933. No migration.

This module is the surface handler of the door kind ``crm_form``. The door
(``gateway/public_door.py``) checks the size, the token, ``PUBLIC_DOOR_ORGS``,
the Origin and the address limit. Then it binds the org of the token row and
calls :class:`FormSurface` in ``tenant_session(org)``. Each method RETURNS a
response. It never raises on purpose, because an error becomes the flat 404
and rolls the transaction back.

**A page read** (``GET /f/{token}``), :meth:`FormSurface.view`:

* The form of the door row, not deleted. An org off ``CRM_FORMS_ORGS``
  (``flags.forms_allowed``), an org in Mirror mode, a deleted form and a
  draft give ``public_door.not_found(VIEW)``: one static page, the same bytes
  as an unknown token.
* A closed form, and a form past ``closes_at``: 200 with "This form is
  closed." A paused form: 200 with its own text (FX-19, FX-63). A live form
  with no ``privacy_contact`` shows the paused page too (S4, B4).
* A live form: the page of ``form_page.render_form``, with a fresh nonce, the
  CSP of ``form_page.page_csp``, a signed issue time ``ft``, the consent
  notice, the marketing box when it shows, and ``nv``, the version of those
  texts (``form_consent.render``).
* A live form with a landing page (WF-4, task 5900): ``form_landing.shown``
  picks it, and ``form_page.render_form`` draws it with the same value of the
  script and the same CSP. With ``embed=1`` it never shows.
* The page context (S6, task 4939): :func:`_context` keeps the origin and the
  path of ``page_url`` (with its ``utm_*`` keys) and of ``referrer``. With
  ``embed=1``, :func:`resize_target` picks the origin that the page posts its
  height to, as ``pm`` in the value of the script, or None for no message.
* The install check (UX-5, task 5015): the last act of a live page is
  ``form_seen.record``. It keeps the website that loaded the form, so the
  Share tab says "Connected". It never raises, and the page never waits for
  it. No other state of a form calls it.

**A post** (``POST /f/{token}/submit``), :meth:`FormSurface.submit`, in order:

1. The body is a JSON object, else 400 ``invalid``. A NUL byte or a lone
   UTF-16 surrogate in any key or value is 400. The ``context`` is not
   checked here: :func:`_context` drops a bad value in it (S6, B5).
2. The form, the flag, the mode and the state, as for a page read. Any miss
   is the flat JSON 404, and so is a closed, paused or past form, and a live
   form with no ``privacy_contact`` (S4, B4).
3. The honeypot ``hp``: a hit answers the thank-you and writes nothing.
4. The fill time ``ft`` (:func:`check_ft`): missing, false, from the future
   or younger than 2 seconds is 429 ``too_fast`` with the honest text of
   Forms UX Decision 2. Older than 24 hours is 422 ``reload``.
5. The consent version (S4, B3): ``consent.notice_version`` must equal the
   version of the texts that the server renders now. Missing or stale is 422
   ``reload``, and nothing is written. It sits after ``ft``, so a fast fill
   keeps its honest text, and before the values, so a stale page reloads
   before the visitor corrects a field.
6. The values (:func:`check_values`): 400 ``{error:"invalid", fields}``.
7. In one savepoint: the form row ``FOR UPDATE``, the retry key (UX-1a,
   below), the daily cap (429
   ``form_full``) and the limit of 60 stored posts a minute (429
   ``too_many``), both counted in UTC under the lock. Then the ``create`` of
   the target in its own savepoint, the submission row and its consent rows
   (:func:`_consent_rows`). A failed submission or consent insert rolls the
   savepoint back and answers 503 ``unavailable`` (FX-72). A failed
   ``create`` stores the row as ``failed``, with its consent rows. The
   ``create``, the submission row, the consent rows and the mail of step 9
   are ONE helper, :func:`write_post`, in that order (UX-4, task 5014). The
   test of a member (``routes/crm/form_test.py``) calls the same helper and
   rolls its savepoint back. The door has no test mode and reads no test
   key: a post that sends one is a normal post.
8. The thank-you: ``{ok:true, message}`` or ``{ok:true, redirect_url}``.
   A new person, a match, a duplicate, a failed write, a tick, no tick and a
   honeypot hit get the same bytes. The answer never says who is a contact
   (FX-61).
9. The thank-you mail (S13b, task 5349): inside the savepoint of step 7,
   after the consent rows, ``form_mail.enqueue`` queues one mail or one
   skipped row for the outcomes ``created``, ``linked`` and ``needs_fix``.
   It runs in its own savepoint and never raises, so the answer is the
   same. It writes nothing while the org is off ``CRM_FORMS_MAIL_ORGS`` or
   the mail block of the form is off.
10. The retry key (UX-1a, task 5011): see "The retry key" below.
11. The event (S3b, task 5009): for the outcomes ``created``, ``linked`` and
   ``needs_fix``, the thank-you carries a ``BackgroundTask`` of
   ``core_events.emit_form_submitted`` (:func:`with_event`). It runs after the
   door commits and releases the tenant, with the org of the door row. The
   payload holds ids, the target, the outcome and the checked tag, never an
   answer. A failed commit gives no event.
12. The retry (UX-1b, task 5557): a ``failed`` row gets one job
   ``crm.form_retry`` and the outcome ``retrying``, when the job queue is on.
   See "The retry" below.

**The retry key** (UX-1a, task 5011). The page makes one key ``idem`` on
each page load, and each post of that page sends it. Only a value that
matches :data:`IDEM_RE` counts. Any other value, and no value, is no key: the
post works as before UX-1a and stores NULL, so an old cached page never
fails. Under the form lock, before the counts, :data:`_IDEM_SQL` looks for
the key of the door's org and of this form. A hit rolls the savepoint back
and answers the thank-you of the form (:func:`_replay`): no submission row,
no consent row, no mail row, no ``submissions_total`` bump, no event, and no
count against the daily cap or the minute limit. The answers of the replay
do not count, so the bytes never say what the first post did. The unique
index ``crm_form_submissions_idem_uniq`` (migration 650) is the backstop: a
clash on it at the INSERT is a replay too, never a 503 (:func:`_idem_clash`).
The door counts the address before the surface runs, so a replay still
counts against the address limit. A replay after the form closes gets the
flat 404, as each post to a closed form does. No log line holds the key.

**The retry** (UX-1b, task 5557). The door already stores a failed write:
``_create`` runs in its own savepoint, and the row goes in as ``failed`` with
its consent rows. When ``worker.worker_enabled()`` is true and the target has
a ``create``, :func:`_queue_retry` opens one more savepoint. In it, the door
queues ``crm.form_retry`` with the submission id only, due in
:data:`RETRY_DELAY`, with the dedupe key ``form_retry:<id>``, and sets the
outcome ``retrying``. A failure of that savepoint keeps ``failed``, and the
visitor still gets the thank-you. With the queue off, nothing changes.

:func:`retry_one` is one try, on the session of the job. The org is the org
of the job row, and each statement names it too. In this order:

1. The mode of the org ``FOR SHARE``, as the door reads it, then the form
   row ``FOR UPDATE`` (a deleted form too), then the submission row ``FOR
   UPDATE``. A row that is gone, or not ``retrying``, gives ``gone`` and no
   write. So the lock order is that of the door. A try of a CRM admin
   (``form_again.py``) takes a row that reads as ``failed`` instead, and a row
   of any other outcome gives ``not_failed``.
2. A deleted form, an org off ``CRM_FORMS_ORGS``, a Mirror org and a row older
   than :data:`RETRY_STUCK` give ``failed`` with no record. That is the one
   age of the retry: the bell shows such a row as failed, so a try never
   makes a record after it. A paused or closed form, and a form past
   ``closes_at``, still get the record.
3. :func:`_create` with the form of now and the stored answers, in a
   savepoint. The twin window counts from the ``created_at`` of the row, not
   from now: another submission of the same answers to the same record,
   made from :data:`DUPLICATE_MINUTES` before the row up to now, gives
   ``duplicate`` (:data:`_RECENT_SINCE_SQL`). The row itself never counts.
   The deal target reads its candidate deals from the same anchor
   (``SubmitContext.window_since``). A failure rolls the savepoint back. Before the last try it
   gives ``again``, and the job raises. On the last try the row is
   ``failed``.
4. A success sets the outcome and the record of the row, and calls
   ``form_mail.enqueue``, in the transaction of the job.

The job holds no answer, and no log line holds an answer or a key. A
``retrying`` row older than :data:`RETRY_STUCK` reads as ``failed``
(``forms.STUCK_FAILED_SQL``). A lost lease on the last try leaves one, and so
does any other failure of the last try outside the write.
``routes/crm/form_retry.py`` holds the handler.

A form that moved while the row waited (WF-2a) gets the record in its NEW
place, because the answer made no record yet, so it has no old place. Often the
move is the repair of the place that failed. A required question of now that
the stored answers lack gives ``needs_fix``.

**The place** (WF-2a and WF-2b). :func:`_create` asks ``form_routing.place_for``
where the record goes, so the door, the test and the retry pick alike. The door
takes the target, the questions and the place from the row under the lock. When
the questions changed since the first read, it checks the answers again, and a
miss is 422 ``reload``.

**The consent rows** (S4, task 1439). Each stored submission gets one
``enquiry_notice`` row. A ``marketing_email`` row goes in only when
``consent.marketing`` is the JSON ``true``, the box showed
(``form_consent.box_shows``), and the post holds a valid email. Any other
value stores no marketing consent, and it is not an error. A row holds the
text and the version that the server rendered, never a value of the client.
``confirmed_at`` stays NULL: a tick is a record, not a permission to send.
This module is the ONE writer of a new ``crm_consents`` row. A merge of two CRM
records, and its Undo, point a row at the other record (``routes/crm/merge.py``).

**The targets.** ``lead`` (``form_lead.py``, S3) and ``deal``
(``form_deal.py``, S7, task 4940). The :class:`SubmitContext` carries the
lead pipeline, and the deal pipeline and stage, of the form row. A module of
the company (``form_module.py``, WF-2c) comes from
``form_targets.post_target``, which reads in its own savepoint. The id is the
one of the form row under the lock, never a value of the body.

**The owner** (:class:`_Owner`). A member rule takes that member when the
member is active. A round robin skips members who are not active, and moves
``rr_cursor`` under the form lock for a new record only. With no active member
of the rule, the owner is the member who made the form. If that member left
too, the owner is the fallback owner (UX-1c, task 5558, FX-10 and FX-11): the
earliest active member of the org who holds ``admin:access:manage``
(:func:`_first_admin`). The post derives it and no column stores it. The
fallback never moves ``rr_cursor``. With no active admin, no owner and no task.
A failed read of the fallback gives no owner and never fails the post.
CRX 10b: for a NEW lead of an org on ``CRM_LEAD_ASSIGN_ORGS``, the rules of its
lead list (``assign.pick_owner``) come after the member of a WF-2b rule and before
the form's own rule. A rule that fits takes the lead, ``rr_cursor`` stays, and the
lead keeps the reason in ``owner_reason``. With no rule that fits, the form's own
rule decides as before. The round robin steps with ``assign.next_in_turn``.

**The fill-time token.** ``ft`` is ``<issued>.<mac>``. The mac is an
HMAC-SHA256 of the door id and the issue time, keyed with
``gateway_session_secret`` under its own domain (:data:`FT_DOMAIN`). An empty
or public secret (``acb_auth.member_proof._usable``) gives no ``ft``, so
every post reads as a fast fill. The secret never falls back to a weak key.

**Tenancy (R5).** The org comes only from the door row. No body key and no
query value names an org, a member or a record. Each statement runs in the
session of the door, and each call that takes an org gets the door's org.

**Cookies.** None. The door strips a ``Set-Cookie`` and reads none.

This module and ``routes/crm/forms.py`` are the two that run SQL on
``crm_forms`` and ``crm_form_submissions``. ``routes/crm/form_seen.py`` is the
one writer of ``crm_forms.seen_on``. ``routes/crm/form_test.py`` runs
them through :func:`lock_form_by_id` and :func:`write_post`. Fences:
``tests/unit/test_crm_public_form.py``,
``tests/unit/test_crm_public_form_r8.py`` (R8),
``tests/unit/test_crm_consent.py``, ``tests/unit/test_crm_consent_r8.py``
(R8) and ``tests/unit/test_crm_public_form_retry_r8.py`` (R8).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import re
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit

from acb_auth import build_access
from acb_common import get_logger, get_settings
from fastapi import HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from gateway import core_events, form_targets, public_door
from gateway.jobs import queue, worker
from gateway.routes.crm import (
    assign,
    flags,
    form_consent,
    form_design,
    form_kit,
    form_landing,
    form_layout,
    form_mail,
    form_module,
    form_page,
    form_pictures,
    form_routing,
    form_seen,
    touch,
)
from gateway.routes.crm.access import ADMIN_PERMISSION
from gateway.routes.crm.core import is_mirror_mode
from gateway.routes.crm.form_lead import lead_status, phone_key
from gateway.routes.crm.forms import (
    DOOR_KIND,
    RETRY_STUCK_SECONDS,
    STUCK_FAILED_SQL,
    TAG_RE,
    redirect_ok,
)
from gateway.routes.crm.records import ACTIVE_MEMBER_RULE, refuse_nul_tree
from gateway.routes.projects.core import _EFFECTIVE_PERMISSIONS_SQL
from sqlalchemy import text
from starlette.background import BackgroundTask
from starlette.responses import Response

_log = get_logger("gateway.crm.public_form")

#: The domain of the fill-time HMAC, so no other use of the secret can make one.
FT_DOMAIN = b"metorite:crm-form-ft:v1:"
#: A post sooner than this after the page read is a fast fill.
MIN_FILL_SECONDS = 2
#: A page older than this asks for a reload.
FT_MAX_AGE_SECONDS = 24 * 3600
#: How far in the future an issue time may be (clock skew between processes).
FT_SKEW_SECONDS = 60

#: The most letters of one answer (FX-36).
VALUE_MAX = 2000
#: The most answers that no form field names. They stay on the submission.
UNKNOWN_MAX = 60
#: The longest page URL and referrer that a submission keeps.
URL_MAX = 2048
#: The utm keys that a submission keeps.
UTM_KEYS: tuple[str, ...] = ("utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content")
UTM_MAX = 200

#: The stored posts of one form in one minute, past which a post is 429.
MINUTE_LIMIT = 60
#: The window in which the same answers to the same record are a duplicate.
DUPLICATE_MINUTES = 10

#: The job kind of a retry of a failed write (UX-1b).
RETRY_KIND = "crm.form_retry"
#: The tries of one retry job. The queue's own backoff spaces them.
RETRY_ATTEMPTS = 5
#: The wait before the first retry.
RETRY_DELAY = timedelta(seconds=60)
#: A ``retrying`` row older than this reads as ``failed``
#: (``forms.STUCK_FAILED_SQL``), and a try on it writes ``failed`` and no
#: record. It is the one age of the retry.
RETRY_STUCK = timedelta(seconds=RETRY_STUCK_SECONDS)
#: Each value of ``crm_form_submissions.outcome`` (migration 651). A
#: ``create`` never answers ``retrying``, so ``form_targets.OUTCOMES`` stays.
SUBMISSION_OUTCOMES: tuple[str, ...] = (*form_targets.OUTCOMES, "retrying")

_KEY_RE = re.compile(r"\A[A-Za-z0-9_.-]{1,64}\Z")
#: The shape of the retry key of a page (UX-1a). Any other value is no key.
IDEM_RE = re.compile(r"\A[A-Za-z0-9_-]{22,64}\Z")
#: The unique index that backs the key lookup (migration 650).
IDEM_INDEX = "crm_form_submissions_idem_uniq"
_EMAIL_RE = form_consent.EMAIL_RE
_DATE_RE = re.compile(r"\A[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
_PHONE_CHARS = re.compile(r"\A\+?[0-9 ().-]{1,32}\Z")
_FT_ISSUED = re.compile(r"\A[0-9]{1,12}\Z")

#: The error text of each field check (FX-5, FX-23, FX-36).
FIELD_TEXT: dict[str, str] = {
    "required": "Fill in this field.",
    "email": "Enter an email address.",
    "phone": "Enter a phone number with 7 to 15 digits.",
    "number": "Enter a number.",
    "date": "Enter a date as YYYY-MM-DD.",
    "select": "Choose one of the options.",
    "checkbox": "Tick or untick this box.",
    "text": "Enter text.",
    "multiselect": "Choose from the options.",
    "rating": "Choose a number from 1 to 5.",
    "too_long": f"Keep this under {VALUE_MAX} letters.",
}


def _now() -> float:
    return time.time()


# ── The fill-time token ─────────────────────────────────────────────────────


def _ft_key() -> bytes | None:
    """The key of ``ft``, or None when the secret is empty or public."""
    from acb_auth.member_proof import _usable

    raw = str(getattr(get_settings(), "gateway_session_secret", "") or "")
    if not _usable(raw):
        return None
    return raw.encode("utf-8")


def _ft_mac(key: bytes, door_id: str, issued: int) -> str:
    msg = FT_DOMAIN + f"{door_id}:{issued}".encode("ascii")
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def issue_ft(door_id: str, now: float | None = None) -> str:
    """A signed issue time for one page read, or ``""`` with no usable secret."""
    key = _ft_key()
    if key is None:
        return ""
    issued = int(now if now is not None else _now())
    return f"{issued}.{_ft_mac(key, door_id, issued)}"


def check_ft(door_id: str, ft: Any, now: float | None = None) -> str | None:
    """None for a good ``ft``, else ``"too_fast"`` or ``"reload"``."""
    key = _ft_key()
    if key is None or not isinstance(ft, str) or len(ft) > 100 or "." not in ft:
        return "too_fast"
    issued_raw, mac = ft.split(".", 1)
    # ASCII only: "²".isdigit() is True and int() refuses it, and
    # compare_digest raises on a non-ASCII str. Each is a fast fill, not a 404.
    if not _FT_ISSUED.match(issued_raw) or not mac.isascii():
        return "too_fast"
    issued = int(issued_raw)
    if not hmac.compare_digest(mac, _ft_mac(key, door_id, issued)):
        return "too_fast"
    current = now if now is not None else _now()
    age = current - issued
    if age < -FT_SKEW_SECONDS or age < MIN_FILL_SECONDS:
        return "too_fast"
    if age > FT_MAX_AGE_SECONDS:
        return "reload"
    return None


# ── The answers ─────────────────────────────────────────────────────────────


def _json(value: Any) -> Any:
    if isinstance(value, str | bytes):
        return json.loads(value)
    return value


def thank_you_body(thank_you: Any) -> dict[str, Any]:
    """The 200 body of a post. Only a stored https URL is a redirect."""
    stored = _json(thank_you) if thank_you is not None else None
    if isinstance(stored, dict) and stored.get("kind") == "redirect":
        url = str(stored.get("url") or "").strip()
        if redirect_ok(url):
            return {"ok": True, "redirect_url": url}
    if isinstance(stored, dict) and stored.get("kind") == "message" and stored.get("text"):
        return {"ok": True, "message": str(stored["text"])}
    return {"ok": True, "message": form_page.TEXTS["thanks"]}


def _thanks(form: Any) -> Response:
    return JSONResponse(thank_you_body(form.thank_you), status_code=200)


def _error(status: int, code: str, **extra: Any) -> Response:
    return JSONResponse({"error": code, **extra}, status_code=status)


def contact_line(contact: str | None) -> str:
    """The honest text of a fast fill or a rate limit (Forms UX, Decision 2)."""
    base = "We could not send this. Please try again in a minute"
    contact = (contact or "").strip()
    return f"{base}, or write to {contact}." if contact else f"{base}."


#: A NUL byte, or a lone UTF-16 surrogate. JSON can carry ``\ud800``, and
#: Python decodes it to a ``str`` that no UTF-8 write takes, so the store
#: would answer 503 for each retry. The door refuses both with 400.
_SURROGATE = re.compile("[\ud800-\udfff]")


def _unstorable(body: Any) -> bool:
    """True when a key or a value, at any depth, holds a character that
    Postgres cannot store: a NUL, by the ONE guard of ``records.py``, or a
    lone surrogate."""
    try:
        refuse_nul_tree(body)
    except HTTPException:
        return True
    todo = [body]
    while todo:
        node = todo.pop()
        if isinstance(node, str):
            if _SURROGATE.search(node):
                return True
        elif isinstance(node, dict):
            todo.extend(node.keys())
            todo.extend(node.values())
        elif isinstance(node, list):
            todo.extend(node)
    return False


def _phone(raw: str) -> str | None:
    """A phone as ``+`` and digits, or digits. 7 to 15 digits, else None."""
    value = raw.strip()
    if not _PHONE_CHARS.match(value):
        return None
    digits = re.sub(r"\D", "", value)
    if not 7 <= len(digits) <= 15:
        return None
    return ("+" if value.startswith("+") else "") + digits


def _check_number(raw: Any) -> tuple[Any, str | None]:
    if isinstance(raw, bool):
        return None, FIELD_TEXT["number"]
    try:
        number = float(raw) if isinstance(raw, int | float) else float(str(raw).strip())
    except (TypeError, ValueError):
        return None, FIELD_TEXT["number"]
    if not math.isfinite(number) or abs(number) >= 1e12:
        return None, FIELD_TEXT["number"]
    return (int(number) if number.is_integer() else number), None


def _check_text(kind: str, field: dict[str, Any], value: str) -> tuple[Any, str | None]:
    """A trimmed text answer of *kind*: email, phone, date, select or text."""
    if kind == "email":
        value = value.lower()
        ok = len(value) <= 254 and bool(_EMAIL_RE.match(value))
        return (value, None) if ok else (None, FIELD_TEXT["email"])
    if kind == "phone":
        phone = _phone(value)
        return (phone, None) if phone else (None, FIELD_TEXT["phone"])
    if kind == "date":
        try:
            ok = bool(_DATE_RE.match(value)) and bool(date.fromisoformat(value))
        except ValueError:
            ok = False
        return (value, None) if ok else (None, FIELD_TEXT["date"])
    if kind == "select":
        options = [str(o) for o in field.get("options") or []]
        return (value, None) if value in options else (None, FIELD_TEXT["select"])
    return value, None


def _check_many(field: dict[str, Any], raw: Any) -> tuple[Any, str | None]:
    """The choices of a choose-many answer (WF-3d). With none, it is empty."""
    picked = [] if raw in ([], None) else form_kit.many(field, raw)
    if picked is None:
        return None, FIELD_TEXT["multiselect"]
    if not picked:
        return (None, FIELD_TEXT["required"]) if field.get("required") else (None, None)
    if len(form_kit.text_of(picked)) > VALUE_MAX:
        return None, FIELD_TEXT["too_long"]
    return picked, None


def check_value(field: dict[str, Any], raw: Any) -> tuple[Any, str | None]:
    """``(value, error)`` of one answer. An empty answer is ``(None, None)``,
    or the ``required`` error. A date stays as typed (FX-37)."""
    kind = form_targets.form_type(str(field.get("type") or "text"))
    required = bool(field.get("required"))
    if kind == "checkbox":
        if raw is None or raw is False or raw == "":
            return (None, FIELD_TEXT["required"]) if required else (False, None)
        if raw is True or raw in ("1", "on", "true"):
            return True, None
        return None, FIELD_TEXT["checkbox"]
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return (None, FIELD_TEXT["required"]) if required else (None, None)
    if kind == form_kit.CHOOSE_MANY:
        return _check_many(field, raw)
    if kind == form_kit.RATING:
        number = form_kit.rating(raw)
        return (number, None) if number is not None else (None, FIELD_TEXT["rating"])
    if kind == "number":
        return _check_number(raw)
    if not isinstance(raw, str):
        return None, FIELD_TEXT.get(kind, FIELD_TEXT["text"])
    if len(raw) > VALUE_MAX:
        return None, FIELD_TEXT["too_long"]
    return _check_text(kind, field, raw.strip())


def check_values(fields: list[dict[str, Any]], given: Any,
                 switch: str | None = None) -> tuple[dict[str, Any], dict[str, str]]:
    """``(answers, errors)``. The answers hold each form field by key and at
    most :data:`UNKNOWN_MAX` other keys, each cut to :data:`VALUE_MAX`
    letters (FX-16: a removed field stays on the submission only).

    *switch* is the key of the question that picks the pipeline (WF-2b). A
    text answer to it that the question does not offer is no error, because
    the page of a visitor can be older than the choices. It goes to "Anything
    else", and no CRM field takes it (:func:`_create`).

    A question whose "show only if" rule hides it is never an error, and its
    answer is dropped (WF-3d). The rule reads the checked answers, so no key
    of the body decides it."""
    given = given if isinstance(given, dict) else {}
    answers: dict[str, Any] = {}
    errors: dict[str, str] = {}
    known = set()
    rules = form_kit.rules(fields)
    for field in fields:
        key = str(field.get("key") or "")
        known.add(key)
        if rules and key in form_kit.hidden_by(rules, answers):
            continue
        value, error = check_value(field, given.get(key))
        if error == FIELD_TEXT["select"] and key == switch and isinstance(given.get(key), str):
            value, error = given[key].strip(), None
        if error:
            errors[key] = error
        elif value is not None:
            answers[key] = value
    extra = 0
    for key, raw in given.items():
        if key in known or extra >= UNKNOWN_MAX or not isinstance(key, str) or not _KEY_RE.match(key):
            continue
        if isinstance(raw, bool) or (isinstance(raw, int | float) and math.isfinite(raw)):
            answers[key] = raw
        elif isinstance(raw, str) and raw.strip():
            answers[key] = raw.strip()[:VALUE_MAX]
        elif isinstance(raw, list) and raw and all(isinstance(o, str) and o.strip() for o in raw):
            # A choose-many question that a member removed after the page loaded.
            answers[key] = form_kit.text_of(raw)[:VALUE_MAX]
        else:
            continue
        extra += 1
    return answers, errors


def summary(fields: list[dict[str, Any]], answers: dict[str, Any]) -> str:
    """Each answer to a form field as ``label: value``, one to a line, in the
    form's order. An answer to a key that no form field names stays on the
    submission only (FX-16), so the note, the task and the minimal lead
    description never show it. A field with a broken mapping is still a form
    field, so its answer stays in the summary."""
    lines = []
    seen: set[str] = set()
    for field in fields:
        key = str(field.get("key") or "")
        if not key or key in seen or key not in answers:
            continue
        seen.add(key)
        value = answers[key]
        shown = ("Yes" if value else "No") if isinstance(value, bool) else form_kit.text_of(value)
        lines.append(f"{field.get('label') or key}: {shown}")
    return "\n".join(lines)


#: A NUL, a C0 control character or a lone surrogate. A context value that
#: holds one is dropped, on the page read and on the store (S6, B5).
_BAD_CONTEXT = re.compile("[\x00-\x1f\ud800-\udfff]")

#: The most bytes of the context as JSON (``ensure_ascii``, an upper bound of
#: what the page posts). The page posts the context back, so the bound keeps a
#: long form under the 16 KiB cap of the door (S6, B5).
CONTEXT_MAX_BYTES = 3072


def _context_text(raw: Any, cap: int) -> str | None:
    """A trimmed context value cut to *cap*, or None for an empty value or a
    value with a character of :data:`_BAD_CONTEXT`."""
    if not isinstance(raw, str) or _BAD_CONTEXT.search(raw):
        return None
    value = raw.strip()
    return value[:cap] if value else None


def origin_of(raw: Any) -> str | None:
    """``scheme://host[:port]`` in lower case for an http or https origin with
    no path, no query and no user part, or None."""
    value = _context_text(raw, URL_MAX)
    if value is None:
        return None
    try:
        parts = urlsplit(value)
        host, port = parts.hostname, parts.port
    except ValueError:
        return None
    if (parts.scheme.lower() not in ("http", "https") or not host or "@" in parts.netloc
            or parts.path or parts.query or parts.fragment):
        return None
    netloc = f"[{host}]" if ":" in host else host
    return f"{parts.scheme.lower()}://{netloc}" + (f":{port}" if port is not None else "")


def clean_url(raw: Any, *, keep_utm: bool = False) -> str | None:
    """The origin and the path of an http or https URL, with no user part, no
    fragment and no query. With *keep_utm*, the ``utm_*`` keys of the query
    stay (the first of each key, cut to :data:`UTM_MAX`). Cut to
    :data:`URL_MAX`. Any other value is None (S6, B3)."""
    if not isinstance(raw, str) or _BAD_CONTEXT.search(raw) or not raw.strip():
        return None
    try:
        parts = urlsplit(raw.strip())
        host, port = parts.hostname, parts.port
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not host:
        return None
    netloc = f"[{host}]" if ":" in host else host
    if port is not None:
        netloc += f":{port}"
    out = f"{parts.scheme.lower()}://{netloc}{parts.path or '/'}"
    if keep_utm:
        kept: dict[str, str] = {}
        for key, value in parse_qsl(parts.query):
            text_value = _context_text(value, UTM_MAX)
            if key in UTM_KEYS and key not in kept and text_value:
                kept[key] = text_value
        if kept:
            out += "?" + urlencode(kept)
    return out[:URL_MAX]


def _context_size(page_url: str | None, referrer: str | None, utm: dict[str, str] | None) -> int:
    return len(json.dumps({"page_url": page_url, "referrer": referrer, "utm": utm or {}}).encode("ascii"))


def _context(given: Any) -> tuple[str | None, str | None, dict[str, str] | None]:
    """``(page_url, referrer, utm)`` of the post or of the page query. Display
    only. Each URL is the origin and the path (the page URL keeps its utm
    keys), each value is capped, and a value with a NUL, a C0 control or a
    lone surrogate is dropped. Past :data:`CONTEXT_MAX_BYTES`, the referrer
    goes first, then the page URL, then the utm keys (S6, B3 and B5)."""
    ctx = given if isinstance(given, dict) else {}
    utm_in = ctx.get("utm") if isinstance(ctx.get("utm"), dict) else {}
    utm = {k: v for k in UTM_KEYS if (v := _context_text(utm_in.get(k), UTM_MAX))} or None
    page_url = clean_url(ctx.get("page_url"), keep_utm=True)
    referrer = clean_url(ctx.get("referrer"))
    if _context_size(page_url, referrer, utm) > CONTEXT_MAX_BYTES:
        referrer = None
    if _context_size(page_url, referrer, utm) > CONTEXT_MAX_BYTES:
        page_url = None
    if _context_size(page_url, referrer, utm) > CONTEXT_MAX_BYTES:
        utm = None
    return page_url, referrer, utm


def resize_target(query: Any, allowed: Any) -> str | None:
    """The target origin of the resize message of the page, or None for no
    message (S6, B1). Only a page with ``embed=1`` posts. With an allowed
    list, the ``origin`` query value counts only when the list holds it, and
    the page never posts to ``*``. With an empty list, it is that value when
    it is a valid origin, else ``*``."""
    query = query if isinstance(query, dict) else {}
    if query.get("embed") != "1":
        return None
    origin = origin_of(query.get("origin"))
    listed = [str(o).strip().rstrip("/").lower() for o in (allowed or ()) if o]
    if listed:
        return origin if origin is not None and origin in listed else None
    return origin or "*"


def _tag(raw: Any, form: Any) -> str | None:
    tag = raw.strip().lower() if isinstance(raw, str) else ""
    return tag if tag and TAG_RE.match(tag) and tag in list(form.source_tags or []) else None


# ── The SQL ─────────────────────────────────────────────────────────────────

_FORM_COLUMNS = (
    "id, name, target, lead_pipeline_id, deal_pipeline_id, deal_stage_id, fields, owner_rule, "
    "rr_cursor, allowed_origins, thank_you, show_marketing_box, source_tags, daily_cap, landing, "
    "privacy_contact, closes_at, status, door_id, created_by, deleted_at, confirmation_mail, "
    "design, routing, seen_on"
)
_FORM_SQL = (
    f"SELECT {_FORM_COLUMNS} FROM crm_forms WHERE id = CAST(:id AS uuid) "
    "AND door_id = CAST(:door AS uuid) AND deleted_at IS NULL"
)
_COUNTS_SQL = (
    "SELECT count(*) FILTER (WHERE created_at >= "
    "(date_trunc('day', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC')) AS today, "
    "count(*) FILTER (WHERE created_at > now() - interval '60 seconds') AS minute "
    "FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid) "
    "AND created_at >= now() - interval '1 day'"
)
_INSERT_SQL = (
    "INSERT INTO crm_form_submissions (form_id, idem_key, outcome, tag, utm, page_url, "
    "referrer, answers, record_kind, record_id, address_hash) VALUES (CAST(:form AS uuid), "
    ":idem, :outcome, :tag, CAST(:utm AS jsonb), :page_url, :referrer, "
    "CAST(:answers AS jsonb), :record_kind, CAST(:record_id AS uuid), :address_hash) RETURNING id"
)
#: The retry key lookup (UX-1a): the door's org, this form, this key.
_IDEM_SQL = (
    "SELECT 1 FROM crm_form_submissions WHERE organization_id = CAST(:org AS uuid) "
    "AND form_id = CAST(:f AS uuid) AND idem_key = :k LIMIT 1"
)
#: The one INSERT of ``crm_consents`` (S4). No code changes what a person agreed to.
#: A merge points ``record_id`` at the record that stays (``routes/crm/merge.py``).
_CONSENT_SQL = (
    "INSERT INTO crm_consents (form_id, submission_id, purpose, wording_version, "
    "wording_text, email, phone_key, record_kind, record_id) VALUES (CAST(:form AS uuid), "
    "CAST(:submission AS uuid), :purpose, :version, :wording, :email, :phone_key, "
    ":record_kind, CAST(:record_id AS uuid))"
)
_TOTAL_SQL = (
    "UPDATE crm_forms SET submissions_total = submissions_total + 1 WHERE id = CAST(:f AS uuid)"
)
_RECENT_SQL = (
    "SELECT 1 FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid) "
    "AND record_kind = :k AND record_id = CAST(:r AS uuid) "
    "AND answers = CAST(:a AS jsonb) "
    f"AND created_at > now() - interval '{DUPLICATE_MINUTES} minutes' LIMIT 1"
)
#: The twin check of a retry (UX-1b): the window starts
#: :data:`DUPLICATE_MINUTES` before the post of the retried row, and the row
#: itself never counts. So a late try sees the twin that the door saw.
_RECENT_SINCE_SQL = (
    "SELECT 1 FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid) "
    "AND record_kind = :k AND record_id = CAST(:r AS uuid) "
    "AND answers = CAST(:a AS jsonb) AND id <> CAST(:self AS uuid) "
    f"AND created_at > CAST(:since AS timestamptz) - interval '{DUPLICATE_MINUTES} minutes' "
    "LIMIT 1"
)
#: The twin check of a minimal write (task 5569): each record that the same
#: answers reached from this form, in the window of :data:`_RECENT_SQL` at the
#: door and of :data:`_RECENT_SINCE_SQL` in a retry. It names no person, so it
#: still works when the match of the full write failed.
_TWINS_SQL = (
    "SELECT record_kind, record_id FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid) "
    "AND answers = CAST(:a AS jsonb) AND record_id IS NOT NULL "
    "AND id IS DISTINCT FROM CAST(:self AS uuid) "
    "AND created_at > COALESCE(CAST(:since AS timestamptz), now()) "
    f"- interval '{DUPLICATE_MINUTES} minutes' "
    "ORDER BY created_at DESC, id DESC LIMIT 20"
)
_ACTIVE_SQL = (
    "SELECT lower(email) AS email FROM app_user "
    f"WHERE {ACTIVE_MEMBER_RULE} AND organization_id = CAST(:org AS uuid) "
    "AND lower(email) = ANY(CAST(:emails AS text[]))"
)
#: The only grants that can match ``admin:access:manage``
#: (``acb_auth.permissions.permission_matches``).
_ADMIN_GRANTS_SQL = "('*', 'admin:*', 'admin:access:*', 'admin:access:manage')"
#: The candidates of the fallback owner (UX-1c), the earliest member first:
#: each active member with such a grant. So an org with no admin runs no grant
#: read for its other members. The matcher of ``acb_auth`` still decides,
#: because a deny can take the grant away (:func:`_first_admin`).
_ADMIN_CANDIDATES_SQL = (
    "SELECT lower(email) AS email FROM app_user u "
    f"WHERE {ACTIVE_MEMBER_RULE} AND organization_id = CAST(:org AS uuid) "
    "AND (EXISTS (SELECT 1 FROM user_role ur "
    "  JOIN org_role_permission rp ON rp.role_id = ur.role_id "
    f"  WHERE ur.user_id = u.id AND lower(rp.permission) IN {_ADMIN_GRANTS_SQL}) "
    " OR EXISTS (SELECT 1 FROM user_permission_override o WHERE o.user_id = u.id "
    f"  AND o.effect = 'allow' AND lower(o.permission) IN {_ADMIN_GRANTS_SQL})) "
    "ORDER BY COALESCE(joined_at, created_at), lower(email)"
)
#: The retry (UX-1b). Each statement names the org of the job too.
_RETRYING_SQL = (
    "UPDATE crm_form_submissions SET outcome = 'retrying' WHERE id = CAST(:id AS uuid) "
    "AND organization_id = CAST(:org AS uuid) AND outcome = 'failed'"
)
_RETRY_FORM_ID_SQL = (
    "SELECT form_id FROM crm_form_submissions WHERE id = CAST(:id AS uuid) "
    "AND organization_id = CAST(:org AS uuid)"
)
#: The form of a retry, a deleted form too, under the lock of the door.
_RETRY_FORM_SQL = (
    f"SELECT {_FORM_COLUMNS} FROM crm_forms WHERE id = CAST(:f AS uuid) "
    "AND organization_id = CAST(:org AS uuid) FOR UPDATE"
)
_RETRY_ROW_SQL = (
    "SELECT id, outcome, answers, tag, created_at, utm, page_url, referrer, "
    f"(created_at < now() - interval '{RETRY_STUCK_SECONDS} seconds') AS stale, "
    "(created_at < now() - interval '24 hours') AS day_old "
    "FROM crm_form_submissions WHERE id = CAST(:id AS uuid) "
    "AND organization_id = CAST(:org AS uuid) FOR UPDATE"
)
_RETRY_SETTLE_SQL = (
    "UPDATE crm_form_submissions SET outcome = :outcome, record_kind = :kind, "
    "record_id = CAST(:record AS uuid) WHERE id = CAST(:id AS uuid) "
    "AND organization_id = CAST(:org AS uuid) AND outcome = :was"
)
_CURSOR_SQL = "SELECT rr_cursor FROM crm_forms WHERE id = CAST(:f AS uuid)"
_MOVE_CURSOR_SQL = "UPDATE crm_forms SET rr_cursor = :c WHERE id = CAST(:f AS uuid)"


async def load_form(db: Any, door: public_door.Door, *, lock: bool = False) -> Any:
    """The form of a door row, or None. The form names the door, and the door
    names the form, so a row of another form never answers."""
    sql = _FORM_SQL + (" FOR UPDATE" if lock else "")
    return (await db.execute(text(sql), {"id": door.ref_id, "door": door.id})).first()


async def _open_org(db: Any, org: str) -> bool:
    """True when the org takes forms now: on ``CRM_FORMS_ORGS`` and Native."""
    if not flags.forms_allowed(org):
        return False
    return not await is_mirror_mode(db, org, lock=True)


def _contact(form: Any) -> str | None:
    """The privacy contact of a form, or None. A live form with none shows
    the paused page, and its submit is the flat 404 (S4, B4). The server
    never uses the address of a member in its place."""
    contact = str(form.privacy_contact or "").strip()
    return contact or None


async def _wording(db: Any, org: str, contact: str) -> form_consent.Rendered:
    """The consent texts of the door's org and the form's contact, now."""
    return form_consent.render(await form_consent.org_name(db, org), contact)


def _past(form: Any, now: datetime | None = None) -> bool:
    closes = form.closes_at
    if closes is None:
        return False
    if closes.tzinfo is None:
        closes = closes.replace(tzinfo=UTC)
    return closes <= (now or datetime.now(UTC))


# ── The owner ───────────────────────────────────────────────────────────────


async def _first_admin(db: Any, org: str) -> str | None:
    """The earliest active member of *org* who holds ``admin:access:manage``,
    or None (UX-1c). It reads on *db*, the session of the door, so a post never
    takes a second pool connection under the form lock. The grants and the
    matcher are those of ``projects.core.resolve_visibility_for``."""
    rows = (await db.execute(text(_ADMIN_CANDIDATES_SQL), {"org": org})).fetchall()
    for row in rows:
        grants = (await db.execute(
            text(_EFFECTIVE_PERMISSIONS_SQL), {"email": row.email})).fetchall()
        access = build_access(
            [g.permission for g in grants if g.from_role],
            [(g.permission, g.effect) for g in grants if not g.from_role])
        if access.has(ADMIN_PERMISSION):
            return str(row.email)
    return None


class _Owner:
    """The owner callbacks of one post (see the module docstring). *first* is
    the owner of the rule that the post matched (WF-2b). *lead* is
    ``(pipeline_id, values)`` of a post that makes a lead, for the rules of the
    lead list (CRX 10b), and None for each other target."""

    def __init__(self, db: Any, org: str, form: Any, first: str | None = None) -> None:
        self.db, self.org, self.form = db, org, form
        self.first = str(first or "").strip().lower()
        self.lead: tuple[str | None, dict[str, Any]] | None = None
        #: Why a rule of the lead list gave the last owner, or None (CRX 10b).
        self.reason: str | None = None
        rule = _json(form.owner_rule) or {}
        if rule.get("kind") == "round_robin":
            self.emails = [str(e).strip().lower() for e in rule.get("emails") or [] if e]
            self.round_robin = True
        else:
            self.emails = [str(rule.get("email") or "").strip().lower()]
            self.round_robin = False

    async def _active_set(self, emails: list[str]) -> set[str]:
        wanted = [e for e in emails if e]
        if not wanted:
            return set()
        rows = (await self.db.execute(text(_ACTIVE_SQL), {"org": self.org, "emails": wanted})).fetchall()
        return {r.email for r in rows}

    async def active(self, email: str | None) -> bool:
        who = str(email or "").strip().lower()
        return bool(who) and who in await self._active_set([who])

    def owner_reason(self) -> str | None:
        return self.reason

    async def _by_rules(self) -> assign.Pick | None:
        """CRX 10b: the rules of the lead list of a NEW lead, as for a typed lead.
        An org off ``CRM_LEAD_ASSIGN_ORGS`` runs no statement here."""
        if self.lead is None or not flags.lead_assign_allowed(self.org):
            return None
        pipeline, _status = await lead_status(self.db, self.lead[0])
        return await assign.pick_owner(self.db, self.org, pipeline_id=pipeline, lead=self.lead[1])

    async def owner(self, advance: bool) -> str | None:
        self.reason = None
        fallback = str(self.form.created_by or "").strip().lower()
        live = await self._active_set([self.first, *self.emails, fallback])
        if self.first and self.first in live:
            return self.first  # WF-2b: the rule names a member. The cursor stays.
        if advance:
            pick = await self._by_rules()
            if pick is not None:
                self.reason = pick.reason
                return pick.email
        if self.round_robin and self.emails:
            n = len(self.emails)
            cursor = int((await self.db.execute(text(_CURSOR_SQL), {"f": str(self.form.id)})).scalar_one() or 0)
            index = assign.next_in_turn(self.emails, cursor, live)
            if index is not None:
                if advance:
                    await self.db.execute(text(_MOVE_CURSOR_SQL),
                                          {"c": (index + 1) % n, "f": str(self.form.id)})
                return self.emails[index]
        elif self.emails and self.emails[0] in live:
            return self.emails[0]
        if fallback in live:
            return fallback
        return await self._fallback_admin()

    async def _fallback_admin(self) -> str | None:
        """:func:`_first_admin` in its own savepoint (UX-1c). A fault gives no
        owner, so the record still goes in."""
        try:
            async with self.db.begin_nested():
                return await _first_admin(self.db, self.org)
        except Exception as exc:  # the record matters more than its owner
            _log.warning("crm.public_form.fallback_owner_failed", form_id=str(self.form.id),
                         error_class=type(exc).__name__)
            return None


# ── The surface ─────────────────────────────────────────────────────────────


def _answers_json(answers: dict[str, Any]) -> str:
    return json.dumps(answers, sort_keys=True, separators=(",", ":"))


class FormSurface:
    """The handler of the door kind ``crm_form``."""

    async def view(self, req: public_door.DoorRequest) -> Response:
        db, org = req.db, req.door.organization_id
        form = await load_form(db, req.door)
        if form is None or form.status == "draft" or not await _open_org(db, org):
            return public_door.not_found(public_door.VIEW)
        nonce = secrets.token_urlsafe(16)
        origins = list(form.allowed_origins or [])
        # WF-1a: the words and the look. A visitor reads the headline, and the
        # name of the form only when it has none.
        design = form_design.design_of(getattr(form, "design", None))
        # Both embed codes send ``embed=1``. The page then has no card. It also
        # tells its frame its height, when ``resize_target`` allows that.
        embedded = req.query.get("embed") == "1"
        if form.status == "closed" or _past(form):
            return _page(form_page.render_message(form.name, form_page.CLOSED_TEXT, nonce, design,
                                                  embedded=embedded),
                         form_page.page_csp(nonce, origins, script=False))
        contact = _contact(form)
        if form.status == "paused" or contact is None:
            return _page(form_page.render_message(form.name, form_page.PAUSED_TEXT, nonce, design,
                                                  embedded=embedded),
                         form_page.page_csp(nonce, origins, script=False))
        fields = list(_json(form.fields) or [])
        wording = await _wording(db, org, contact)
        page_url, referrer, utm = _context({
            "page_url": req.query.get("page_url"), "referrer": req.query.get("referrer"),
            "utm": {k: req.query.get(k) for k in UTM_KEYS},
        })
        rate = contact_line(form.privacy_contact)
        config = {
            "fields": [{"key": str(f.get("key")),
                        "type": form_targets.form_type(str(f.get("type") or "text"))}
                       for f in fields],
            "ft": issue_ft(req.door.id),
            "tag": _tag(req.query.get("tag"), form),
            "context": {"page_url": page_url, "referrer": referrer, "utm": utm or {}},
            "pm": resize_target(req.query, origins),
            # The script puts the button word back after a refused post.
            "t": {**form_page.TEXTS, "send": form_page.send_word(design)},
            "nv": wording.notice_version,
            "codes": {
                "rate_limited": rate, "too_many": rate, "form_full": form_page.TEXTS["full"],
                "origin": form_page.TEXTS["origin"], "reload": form_page.TEXTS["reload"],
                "not_found": form_page.TEXTS["gone"], "too_large": form_page.TEXTS["too_large"],
                "unavailable": form_page.TEXTS["error"],
            },
        }
        if form_kit.uses_kit(fields):
            config.update(kit=True, rules=form_kit.rules(fields))  # WF-3d
        if form_layout.steps(design, fields):  # WF-3e: one question at a time
            config["s"] = form_layout.steps_config(fields, FIELD_TEXT["required"])
        if embedded and req.query.get("popup") == "1":
            config["popup"] = True  # WF-3e: the form is in the dialog of a website
        if flags.form_retry_allowed(org):
            config["again"] = True  # task 6096: the page sends a post again after a 503
        box = wording.box if form_consent.box_shows(fields, form.show_marketing_box) else None
        logo = None
        if design.get("logo"):
            logo = await form_design.read_logo(db, org, await form_consent.org_name(db, org),
                                               design)
        landing = await _landing(db, org, form, embedded)
        # A landing page has pictures of its own, so the one of the look is for
        # the plain form (WF-3e).
        picture = await form_pictures.of_look(db, org, design) if landing is None else None
        page = _page(form_page.render_form(form.name, fields, nonce, config,
                                           notice=wording.notice, box=box, design=design,
                                           embedded=embedded,
                                           landing=landing, picture=picture,
                                           logo=logo),
                     form_page.page_csp(nonce, origins, script=True,
                                        image=logo is not None or picture is not None
                                        or _has_pictures(landing)))
        # UX-5: last, so a sighting holds the form row for the commit only.
        await form_seen.record(req, form)
        return page

    async def submit(self, req: public_door.DoorRequest) -> Response:
        db, org = req.db, req.door.organization_id
        try:
            body = json.loads(req.body or b"null")
        except (json.JSONDecodeError, UnicodeDecodeError):
            body = None
        # The context is display only. ``_context`` drops a bad value in it,
        # so a link with ``utm_source=%00`` never blocks a submit (S6, B5).
        if not isinstance(body, dict) or _unstorable(
                {k: v for k, v in body.items() if k != "context"}):
            return _error(400, "invalid", fields={})
        form = await load_form(db, req.door)
        contact = _contact(form) if form is not None else None
        if (form is None or form.status != "live" or _past(form) or contact is None
                or not await _open_org(db, org)):
            return public_door.not_found(public_door.SUBMIT)
        hp = body.get("hp")
        if hp not in (None, "", False):
            _log.info("crm.public_form.refused", reason="honeypot", form_id=str(form.id))
            return _thanks(form)
        verdict = check_ft(req.door.id, body.get("ft"))
        if verdict == "reload":
            _log.info("crm.public_form.refused", reason="reload", form_id=str(form.id))
            return _error(422, "reload")
        if verdict is not None:
            _log.info("crm.public_form.refused", reason="too_fast", form_id=str(form.id))
            return _error(429, "too_fast", message=contact_line(form.privacy_contact))
        wording = await _wording(db, org, contact)
        if not _version_ok(body.get("consent"), wording):
            _log.info("crm.public_form.refused", reason="stale_notice", form_id=str(form.id))
            return _error(422, "reload")
        fields = list(_json(form.fields) or [])
        answers, errors = check_values(fields, body.get("fields"), form_routing.switch_key(form))
        if errors:
            return _error(400, "invalid", fields=errors)
        return await _store(req, form, fields, answers, body, wording)


async def _landing(db: Any, org: str, form: Any, embedded: bool) -> form_landing.Page | None:
    """The landing page that a visitor of *form* sees (WF-4), or None for the
    plain form."""
    landing = form_landing.shown(getattr(form, "landing", None), org, embedded=embedded)
    if landing is None:
        return None
    return form_landing.Page(landing, await form_consent.org_name(db, org),
                             await form_pictures.read(db, org, landing))


def _has_pictures(landing: form_landing.Page | None) -> bool:
    """True when the page draws a picture, so its CSP lets a ``data:`` image in."""
    return landing is not None and bool(landing.pictures)


def _version_ok(consent: Any, wording: form_consent.Rendered) -> bool:
    """True when the page sent the version of the texts that the server
    renders now (S4, B3). Never trusted for more than this match."""
    sent = consent.get("notice_version") if isinstance(consent, dict) else None
    if not isinstance(sent, str) or not sent.isascii() or len(sent) > 64:
        return False
    return hmac.compare_digest(sent, wording.notice_version)


def wants_marketing(consent: Any, fields: list[dict[str, Any]], form: Any,
                    email: str | None) -> bool:
    """True only for the JSON ``true``, a box that showed and a valid email
    (S4, B6). Any other value is no marketing consent, and not an error."""
    ticked = isinstance(consent, dict) and consent.get("marketing") is True
    return ticked and email is not None and form_consent.box_shows(fields, form.show_marketing_box)


async def _consent_rows(db: Any, form: Any, submission_id: str, made: form_targets.Made,
                        fields: list[dict[str, Any]], answers: dict[str, Any],
                        consent: Any, wording: form_consent.Rendered) -> tuple[str, ...]:
    """The consent rows of one stored submission, in its savepoint (S4).
    Answers the purpose of each row, in order (UX-4 reads it)."""
    email = form_consent.first_answer(fields, answers, "email")
    phone = phone_key(form_consent.first_answer(fields, answers, "phone")) or None
    purposes = [(form_consent.ENQUIRY_NOTICE, wording.notice)]
    if wants_marketing(consent, fields, form, email):
        purposes.append((form_consent.MARKETING_EMAIL, wording.box))
    for purpose, words in purposes:
        await db.execute(text(_CONSENT_SQL), {
            "form": str(form.id), "submission": submission_id, "purpose": purpose,
            "version": wording.version, "wording": words, "email": email, "phone_key": phone,
            "record_kind": made.record_kind, "record_id": made.record_id,
        })
    return tuple(purpose for purpose, _ in purposes)


def idem_key(raw: Any) -> str | None:
    """The retry key of a post, or None for no key (UX-1a). A value of the
    wrong shape is no key, and never an error."""
    return raw if isinstance(raw, str) and IDEM_RE.match(raw) else None


def _idem_clash(exc: BaseException) -> bool:
    """True when *exc* is a clash on the unique index of the retry key.

    Only the constraint name that the database sets counts: asyncpg puts it
    on the error as ``constraint_name``, and psycopg puts it on ``diag``. No
    text of an error counts, because SQLAlchemy's text holds the bound
    values, and a visitor answer can hold the index name (FX-72)."""
    seen: list[BaseException] = []
    todo: list[Any] = [exc]
    while todo:
        err = todo.pop()
        if not isinstance(err, BaseException) or any(err is e for e in seen):
            continue
        seen.append(err)
        names = (getattr(err, "constraint_name", None),
                 getattr(getattr(err, "diag", None), "constraint_name", None))
        if IDEM_INDEX in names:
            return True
        todo.extend([getattr(err, "orig", None), err.__cause__, err.__context__])
    return False


def _replay(form: Any, fid: str) -> Response:
    """The answer of a post whose key is stored: the thank-you of the form,
    with no event. The log line holds no key and no answer."""
    _log.info("crm.public_form.replayed", form_id=fid)
    return _thanks(form)


def _page(content: bytes, csp: str) -> Response:
    return HTMLResponse(content, status_code=200, headers={
        "Content-Security-Policy": csp,
        "Referrer-Policy": "same-origin",
    })


@dataclass(frozen=True, slots=True)
class Seen:
    """The checked context of one post (:func:`_context`), for its touch."""

    utm: Any = None
    page_url: str | None = None
    referrer: str | None = None


@dataclass(frozen=True, slots=True)
class Wrote:
    """What :func:`write_post` wrote, in the savepoint of its caller.

    ``consent`` is the purpose of each consent row, in order. ``mail`` is the
    value of ``form_mail.enqueue``: ``queued``, a skip reason, or None."""

    made: form_targets.Made
    submission_id: str
    consent: tuple[str, ...]
    mail: str | None


async def write_post(db: Any, org: str, form: Any, locked: Any,
                     target: form_targets.FormTarget | None, fields: list[dict[str, Any]],
                     answers: dict[str, Any], tag: str | None, *, consent: Any,
                     wording: form_consent.Rendered, idem: str | None,
                     utm: dict[str, str] | None, page_url: str | None, referrer: str | None,
                     address_hash: str | None) -> Wrote:
    """The ONE write of a post (CRM-M10-UX-4): the ``create`` of the target,
    the submission row, its consent rows and the thank-you mail, in this
    order. The door (:func:`_store`) and the test of a member
    (``routes/crm/form_test.py``) call it, each inside its own savepoint and
    under the form lock. It never commits. *form* is the row that the post
    checked, and *locked* is the same row read ``FOR UPDATE``."""
    made = await _create(db, org, locked, target, fields, answers, tag,
                         seen=Seen(utm, page_url, referrer))
    submission_id = str((await db.execute(text(_INSERT_SQL), {
        "form": str(form.id), "outcome": made.outcome, "tag": tag,
        "utm": json.dumps(utm) if utm else None, "page_url": page_url, "referrer": referrer,
        "answers": _answers_json(answers), "record_kind": made.record_kind,
        "record_id": made.record_id, "address_hash": address_hash,
        "idem": idem,
    })).scalar_one())
    purposes = await _consent_rows(db, form, submission_id, made, fields, answers,
                                   consent, wording)
    # S13b: the thank-you mail, in its own savepoint. It never raises.
    mail = await form_mail.enqueue(db, org, locked, submission_id, made.outcome,
                                   fields, answers)
    return Wrote(made, submission_id, purposes, mail)


_FORM_BY_ID_SQL = (
    f"SELECT {_FORM_COLUMNS} FROM crm_forms WHERE id = CAST(:id AS uuid) "
    "AND deleted_at IS NULL FOR UPDATE"
)


async def lock_form_by_id(db: Any, form_id: str) -> Any:
    """The form *form_id* of the bound org, not deleted, ``FOR UPDATE``, with
    the columns of a post, or None (UX-4). A draft has no door row, so the
    test of a member reads the form by its id. RLS binds the org."""
    return (await db.execute(text(_FORM_BY_ID_SQL), {"id": form_id})).first()


async def _store(req: public_door.DoorRequest, form: Any, fields: list[dict[str, Any]],
                 answers: dict[str, Any], body: dict[str, Any],
                 wording: form_consent.Rendered) -> Response:
    """Step 7 of the module docstring, in one savepoint."""
    db, org, fid = req.db, req.door.organization_id, str(form.id)
    page_url, referrer, utm = _context(body.get("context"))
    tag = _tag(body.get("tag"), form)
    idem = idem_key(body.get("idem"))
    outer = await db.begin_nested()
    try:
        # WF-2c: a post waits for the form row with a bound, whatever the target.
        async with form_module.form_wait(db):
            locked = await load_form(db, req.door, lock=True)
        if locked is None or locked.status != "live" or _past(locked):
            await outer.rollback()
            return public_door.not_found(public_door.SUBMIT)
        # UX-1a: a stored key is a replay. Under the lock, before the counts.
        if idem is not None and (await db.execute(text(_IDEM_SQL), {
                "org": org, "f": fid, "k": idem})).first() is not None:
            await outer.rollback()
            return _replay(form, fid)
        counts = (await db.execute(text(_COUNTS_SQL), {"f": fid})).first()
        if int(counts.today or 0) >= int(locked.daily_cap):
            await outer.rollback()
            _log.info("crm.public_form.refused", reason="form_full", form_id=fid)
            return _error(429, "form_full")
        if int(counts.minute or 0) >= MINUTE_LIMIT:
            await outer.rollback()
            _log.info("crm.public_form.refused", reason="too_many", form_id=fid)
            return _error(429, "too_many")
        # WF-2a: the form can change between the first read and the lock. The
        # row under the lock decides the target, the questions and the place.
        now_fields, switch = list(_json(locked.fields) or []), form_routing.switch_key(locked)
        if now_fields != fields or switch != form_routing.switch_key(form):
            fields = now_fields
            answers, errors = check_values(fields, body.get("fields"), switch)
            if errors:
                await outer.rollback()
                _log.info("crm.public_form.refused", reason="form_changed", form_id=fid)
                return _error(422, "reload")
        target = await form_targets.post_target(db, str(locked.target))
        wrote = await write_post(
            db, org, locked, locked, target, fields, answers, tag,
            consent=body.get("consent"), wording=wording, idem=idem, utm=utm,
            page_url=page_url, referrer=referrer, address_hash=req.address[:128] or None)
        made = wrote.made
        stored = made.outcome
        if made.outcome == "failed" and target is not None and target.create is not None:
            stored = await _queue_retry(db, org, wrote.submission_id, fid)
        await db.execute(text(_TOTAL_SQL), {"f": fid})
        await outer.commit()
    except Exception as exc:  # FX-72: never the thank-you without a stored row
        if outer.is_active:
            await outer.rollback()
        if idem is not None and _idem_clash(exc):
            return _replay(form, fid)  # UX-1a: the index backstop
        _log.warning("crm.public_form.store_failed", form_id=fid, error_class=type(exc).__name__)
        return _error(503, "unavailable")
    _log.info("crm.public_form.stored", form_id=fid, outcome=stored, kind=made.record_kind)
    return with_event(_thanks(form), org, locked, made, tag)


async def _queue_retry(db: Any, org: str, submission_id: str, fid: str) -> str:
    """Queue the retry of a ``failed`` row, and mark it ``retrying`` (UX-1b).
    Answers the stored outcome. With the queue off, or on any fault, the row
    stays ``failed``. It runs in its own savepoint and never raises, so the
    answer to the visitor never changes. The payload holds the id only."""
    if not worker.worker_enabled():
        return "failed"
    try:
        async with db.begin_nested():
            await queue.enqueue(
                db, RETRY_KIND, {"submission_id": submission_id},
                run_at=datetime.now(UTC) + RETRY_DELAY,
                dedupe_key=f"form_retry:{submission_id}", max_attempts=RETRY_ATTEMPTS)
            await db.execute(text(_RETRYING_SQL), {"id": submission_id, "org": str(org)})
    except Exception as exc:  # the row stays `failed`, and the visitor still gets the thanks
        _log.warning("crm.public_form.retry_queue_failed", form_id=fid,
                     error_class=type(exc).__name__)
        return "failed"
    return "retrying"


# ── The retry (UX-1b) ───────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Retried:
    """What one try of :func:`retry_one` did.

    ``state`` is ``done`` (the row has its new outcome), ``again`` (the write
    failed, and a later try may work), ``stopped`` (the row is ``failed`` for
    good), ``gone`` (no ``retrying`` row, so nothing was written) or, for a
    try of an admin, ``not_failed`` (the row worked, or a job has it). ``made``,
    ``form`` and ``tag`` are set for ``done``, for the event. ``day_old`` is True
    for a row older than 24 hours: it sends no mail and no event."""

    state: str
    made: form_targets.Made | None = None
    form: Any = None
    tag: str | None = None
    day_old: bool = False


async def _stop(db: Any, org: str, submission_id: str, reason: str,
                was: str = "retrying") -> Retried:
    await db.execute(text(_RETRY_SETTLE_SQL), {
        "outcome": "failed", "kind": None, "record": None, "id": submission_id, "org": str(org),
        "was": was})
    _log.info("crm.public_form.retry_stopped", reason=reason)
    return Retried("stopped")


async def retry_one(db: Any, org: str, submission_id: str, *, last: bool,
                    by_hand_of: str | None = None) -> Retried:
    """One try of the write of a ``retrying`` row (UX-1b), on the session of
    the job, which binds *org*. See "The retry" in the module docstring.
    *last* is True on the last try of the job. It never commits.

    *by_hand_of* is the form id of a try that a CRM admin asked for (UX-1b2,
    ``form_again.py``). Such a try takes a row of that form that reads as
    ``failed``: a ``failed`` row, or a ``retrying`` row older than
    :data:`RETRY_STUCK`. It has no age limit, because a person asked. A row
    older than 24 hours queues no thank-you mail, and the route sends no event
    for it (``day_old``). Each other step is the same,
    and so are the locks and their order: the form, then the submission. So of
    two tries at one time, the second sees the outcome of the first."""
    org = str(org)
    found = (await db.execute(text(_RETRY_FORM_ID_SQL), {
        "id": submission_id, "org": org})).first()
    if found is None or (by_hand_of is not None and str(found.form_id) != by_hand_of):
        return Retried("gone")
    open_org = flags.forms_allowed(org) and not await is_mirror_mode(db, org, lock=True)
    form = (await db.execute(text(_RETRY_FORM_SQL), {"f": str(found.form_id), "org": org})).first()
    row = (await db.execute(text(_RETRY_ROW_SQL), {"id": submission_id, "org": org})).first()
    if row is None or form is None:
        return Retried("gone")
    if by_hand_of is not None:
        if row.outcome != "failed" and not (row.outcome == "retrying" and row.stale):
            return Retried("not_failed")
    elif row.outcome != "retrying":
        return Retried("gone")
    was = str(row.outcome)
    if form.deleted_at is not None:
        return await _stop(db, org, submission_id, "form_deleted", was)
    if not open_org:
        return await _stop(db, org, submission_id, "org_closed", was)
    if row.stale and by_hand_of is None:
        return await _stop(db, org, submission_id, "too_old")
    fields = list(_json(form.fields) or [])
    answers = dict(_json(row.answers) or {})
    target = await form_targets.post_target(db, str(form.target))
    inner = None
    try:
        inner = await db.begin_nested()
        made = await _create(db, org, form, target, fields, answers, row.tag,
                             twin_of=(submission_id, row.created_at),
                             seen=Seen(_json(row.utm), row.page_url, row.referrer))
        if made.outcome == "failed":
            await inner.rollback()
        else:
            await inner.commit()
    except Exception as exc:  # the try failed. Its writes roll back
        if inner is not None and inner.is_active:
            await inner.rollback()
        _log.warning("crm.public_form.retry_create_failed", form_id=str(form.id),
                     error_class=type(exc).__name__)
        made = form_targets.Made("failed")
    if made.outcome == "failed":
        if last:
            return await _stop(db, org, submission_id, "create_failed", was)
        return Retried("again")
    await db.execute(text(_RETRY_SETTLE_SQL), {
        "outcome": made.outcome, "kind": made.record_kind, "record": made.record_id,
        "id": submission_id, "org": org, "was": was})
    if by_hand_of is None or not row.day_old:
        await form_mail.enqueue(db, org, form, submission_id, made.outcome, fields, answers)
    _log.info("crm.public_form.retried", form_id=str(form.id), outcome=made.outcome,
              kind=made.record_kind)
    return Retried("done", made, form, row.tag, bool(row.day_old))


def with_event(resp: Response, org: str, form: Any, made: form_targets.Made,
               tag: str | None) -> Response:
    """Put the ``crm.form.submitted`` emit on the thank-you as a
    ``BackgroundTask`` (S3b, B1). The door commits before it sends the answer,
    so the task runs after the commit, and a failed commit sends the flat 404
    with no task. *org* is the org of the door row. *tag* is the checked
    ``_tag()``. Another outcome gets no task. The bytes do not change."""
    if made.outcome in core_events.FORM_EMIT_OUTCOMES:
        resp.background = BackgroundTask(
            core_events.emit_form_submitted, str(org), str(form.id), str(form.target),
            made.record_kind, made.record_id, made.outcome, tag, made.new)
    return resp


async def _create(db: Any, org: str, form: Any, target: form_targets.FormTarget | None,
                  fields: list[dict[str, Any]], answers: dict[str, Any],
                  tag: str | None, *,
                  twin_of: tuple[str, datetime] | None = None,
                  seen: Seen | None = None) -> form_targets.Made:
    """The ``create`` of the target, in its own savepoint. Any error is the
    outcome ``failed``, and the submission row still goes in.

    *twin_of* is ``(id, created_at)`` of the row that a retry writes. With it,
    the twin window counts from that ``created_at`` (:data:`_RECENT_SINCE_SQL`).
    The door passes none, so its window counts from now. *seen* is the context
    of the post, for the touch of the record (CRX 2a)."""
    if target is None or target.create is None:
        _log.warning("crm.public_form.no_create", form_id=str(form.id), target=str(form.target))
        return form_targets.Made("failed")
    try:
        by_key = {f.field_key: f for f in await target.fields(db)}
        place = await form_routing.place_for(db, form, fields, answers)
        owner = _Owner(db, org, form, place.owner)
        switch = form_routing.switch_key(form)
        values: dict[str, Any] = {}
        # WF-2b: a place that is gone. The task says so (``place_note``).
        broken = place.note is not None
        hidden = form_kit.hidden_keys(fields, answers)  # WF-3d
        for field in fields:
            # WF-2a: a retry after a move. An answer that the form needs now
            # was no question of the page, so a member must look.
            if (twin_of is not None and field.get("required") and field.get("key") not in answers
                    and field.get("key") not in hidden):
                broken = True
            maps = field.get("maps_to") if isinstance(field.get("maps_to"), dict) else None
            key = str(field.get("key") or "")
            if not maps or key not in answers:
                continue
            # WF-2d: an answer may fill a field of the person too (``also``). Each
            # place stands alone, so a field that is gone never takes the other.
            for place_key in [maps.get("field_key"), *([maps["also"]] if maps.get("also") else [])]:
                if maps.get("target_id") != target.target_id or place_key not in by_key:
                    broken = True
                    continue
                # FX-6: a choice may name a picklist option by its label. A choice
                # that now names two options stays on the submission only.
                target_field = by_key[place_key]
                if (target_field.ambiguous(answers[key])
                        or form_routing.unknown_choice(switch, field, answers[key])):
                    broken = True
                    continue
                values[str(place_key)] = target_field.stored(form_kit.text_of(answers[key]))

        seen_touch = touch.of_post(org, str(form.id), tag, seen,
                                   at=twin_of[1] if twin_of is not None else None)
        if target.target_id == "lead":
            # CRX 10b: what the rules of the lead list read. The source of a lead
            # is the tag when the post gave none, as ``touch.of_new_lead`` writes.
            given = values.get("lead_source")
            owner.lead = (place.pipeline_id, {
                "source": "form",
                "lead_source": given or (seen_touch or {}).get("tag")})

        async def recent(kind: str, record_id: str) -> bool:
            params = {"f": str(form.id), "k": kind, "r": record_id, "a": _answers_json(answers)}
            if twin_of is None:
                return (await db.execute(text(_RECENT_SQL), params)).first() is not None
            params.update({"self": twin_of[0], "since": twin_of[1]})
            return (await db.execute(text(_RECENT_SINCE_SQL), params)).first() is not None

        async def twins() -> list[tuple[str, str]]:
            rows = (await db.execute(text(_TWINS_SQL), {
                "f": str(form.id), "a": _answers_json(answers),
                "self": twin_of[0] if twin_of is not None else None,
                "since": twin_of[1] if twin_of is not None else None})).fetchall()
            return [(str(r.record_kind), str(r.record_id)) for r in rows]

        ctx = form_targets.SubmitContext(
            db=db, org=org, form_id=str(form.id), form_name=str(form.name), values=values,
            summary=summary(fields, answers), tag=tag,
            pipeline_id=place.pipeline_id if target.target_id == "lead" else None,
            broken=broken, owner=owner.owner, active=owner.active, recent=recent,
            deal_pipeline_id=place.pipeline_id if target.target_id == "deal" else None,
            deal_stage_id=place.stage_id, place_note=place.note,
            window_since=twin_of[1] if twin_of is not None else None,
            twins=twins,
            touch=seen_touch, owner_reason=owner.owner_reason,
        )
        async with db.begin_nested():
            made = await target.create(ctx)
        if made.outcome not in form_targets.OUTCOMES:
            raise ValueError("unknown outcome")
        return made
    except Exception as exc:  # the row stays, as `failed`
        _log.warning("crm.public_form.create_failed", form_id=str(form.id),
                     error_class=type(exc).__name__)
        return form_targets.Made("failed")


SURFACE = FormSurface()


def register() -> None:
    """Register the surface of ``crm_form`` once. A second call does nothing."""
    if public_door.surface_for(DOOR_KIND) is None:
        public_door.register_surface(DOOR_KIND, SURFACE)


register()


__all__ = [
    "FIELD_TEXT",
    "FT_DOMAIN",
    "IDEM_RE",
    "MINUTE_LIMIT",
    "RETRY_KIND",
    "RETRY_STUCK",
    "STUCK_FAILED_SQL",
    "SUBMISSION_OUTCOMES",
    "SURFACE",
    "FormSurface",
    "Retried",
    "Wrote",
    "check_ft",
    "check_value",
    "check_values",
    "contact_line",
    "idem_key",
    "issue_ft",
    "load_form",
    "lock_form_by_id",
    "register",
    "retry_one",
    "summary",
    "thank_you_body",
    "wants_marketing",
    "with_event",
    "write_post",
]
