"""Automation · the one-time rule and the end date of a rule (task 7002).

Spec: ``project-docs/specs/email_app_master_plan.md`` §27.

A one-time rule acts on ONE mail, then turns itself off. Its states:

* free: ``used_message_id`` is null.
* claimed: it is set, and the rule is on. A mail acts now.
* done: it is set, and the rule is off.

:func:`claim` commits in a block of its own BEFORE the act. So of two workers
with two mails, one gets the rule. Two workers can also hold the SAME mail (the
schedule, a webhook of the provider, the member), so a claim names its run in
``claimed_by``. The block of the audit row ends the claim: :func:`done` after an
act that ran or may have run, else :func:`free`. :func:`tidy` ends the claim of
a run that never came back.

:func:`done` names the mail, and :func:`free` names the run. So a rule that the
member armed again meanwhile does not change, and no run frees the claim of
another one.

Fence: ``tests/unit/test_email_rule_once_r8.py``.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, date, datetime, time, timedelta
from functools import partial
from typing import Any

from fastapi import HTTPException
from gateway.reach.mail_push import KEY_PREFIX
from gateway.routes.email.automation.rule_run import (
    _MARKER,
    NO_DATABASE,
    NOT_REPEATED,
    RUN_NOT_ENDED,
    NotOpened,
    RunWaits,
    no_connection,
    own_block,
)
from gateway.routes.email.core import _log
from gateway.routes.email.provider_errors import MESSAGE_GONE_DETAIL
from sqlalchemy import text

#: The days until a new one-time rule ends, when the member names no date.
DEFAULT_DAYS = 30
#: A claim is stale after this time. A run of one mail takes seconds.
STALE_MINUTES = 60
#: The rules job may take over its own claim on the SAME mail after this time.
#: Before it, another run can still be in the act.
RESUME_MINUTES = 10

NOT_CLAIMED = ("This one-time rule did not run. Another email used it, or this "
               "email is older than the rule.")
NOT_FROM_A_TEST = ("A one-time rule runs only on new email. Turn the rule on, and it "
                   "acts on the next email that matches.")

_CLAIM_SQL = text(
    "UPDATE email_rules r SET used_message_id = CAST(:mid AS uuid), used_at = now(), "
    "claimed_by = :by "
    "WHERE r.id = CAST(:rid AS uuid) AND r.one_time AND r.enabled "
    "AND (r.expires_at IS NULL OR r.expires_at > now()) "
    "AND (r.used_message_id IS NULL "
    "     OR (CAST(:job AS boolean) AND r.used_message_id = CAST(:mid AS uuid) "
    "         AND r.claimed_by LIKE 'job:%' "
    "         AND r.used_at < now() - make_interval(mins => :resume))) "
    "AND EXISTS (SELECT 1 FROM email_messages m WHERE m.id = CAST(:mid AS uuid) "
    "            AND m.account_id = r.account_id "
    "            AND (r.armed_at IS NULL OR m.received_at >= r.armed_at)) "
    "RETURNING r.id")

#: True while another run may still act on this mail for this rule.
_BUSY_SQL = text(
    "SELECT 1 FROM email_rules WHERE id = CAST(:rid AS uuid) AND one_time AND enabled "
    "AND used_message_id = CAST(:mid AS uuid) "
    "AND used_at >= now() - make_interval(mins => :resume)")

_DONE_SQL = text(
    "UPDATE email_rules SET enabled = false, updated_at = now() "
    "WHERE id = CAST(:rid AS uuid) AND one_time "
    "AND used_message_id = CAST(:mid AS uuid)")

#: As :data:`_DONE_SQL`, but not while a live run may still hold the claim: that
#: run ends it by the result of its own act.
_DONE_STOPPED_SQL = text(
    _DONE_SQL.text + " AND (claimed_by IS NULL "
    "OR used_at < now() - make_interval(mins => :resume))")

_END_SQL = text(
    "UPDATE email_rules SET enabled = false, updated_at = now() "
    "WHERE account_id = CAST(:aid AS uuid) AND enabled AND expires_at <= now()")

#: A sign that an act of any run of this rule and mail may have run: a mark that
#: an act began, a push, or a WhatsApp request.
_HAS_SIGN = (
    "(EXISTS (SELECT 1 FROM email_executed_rules x WHERE x.rule_id = r.id "
    "         AND x.message_id = r.used_message_id "
    "         AND x.action_errors @> CAST(:marker AS jsonb)) "
    " OR EXISTS (SELECT 1 FROM reach_outbox o WHERE o.organization_id = r.organization_id "
    f"         AND o.dedupe_key = '{KEY_PREFIX}' || r.used_message_id || ':' || r.id) "
    " OR EXISTS (SELECT 1 FROM reach_requests q WHERE q.organization_id = r.organization_id "
    "         AND q.dedupe_key = 'email:' || r.account_id || ':' || r.used_message_id "
    "             || ':' || r.id))")

#: True when an act of a claim that has no end may have run. A run by hand writes
#: no mark, and a deleted mail loses its marks, so both count as run.
_MAY_HAVE_RUN = (
    "(COALESCE(r.claimed_by, '') LIKE 'hand:%' "
    " OR NOT EXISTS (SELECT 1 FROM email_messages m WHERE m.id = r.used_message_id) "
    " OR " + _HAS_SIGN + ")")

#: The end of a run in which nothing ran. The rule goes free, but an earlier run
#: of the same mail may have acted: then the rule turns off.
_FREE_SQL = text(
    "WITH mine AS (SELECT r.id, " + _HAS_SIGN + " AS ran FROM email_rules r "
    "WHERE r.id = CAST(:rid AS uuid) AND r.one_time AND r.enabled AND r.claimed_by = :by "
    "FOR UPDATE OF r) "
    "UPDATE email_rules e SET enabled = NOT s.ran, updated_at = now(), "
    "used_message_id = CASE WHEN s.ran THEN e.used_message_id END, "
    "used_at = CASE WHEN s.ran THEN e.used_at END, claimed_by = NULL "
    "FROM mine s WHERE e.id = s.id")

#: The give-back of a run that stops in the middle: an act of this run,
#: or of an earlier run of the mail, may have run. The claim then stays.
_GIVE_BACK_SQL = text(
    "UPDATE email_rules r SET used_message_id = NULL, used_at = NULL, claimed_by = NULL "
    "WHERE r.id = CAST(:rid AS uuid) AND r.one_time AND r.enabled AND r.claimed_by = :by "
    "AND NOT " + _MAY_HAVE_RUN)

_STALE_SQL = text(
    "WITH stale AS (SELECT r.id, " + _MAY_HAVE_RUN + " AS ran FROM email_rules r "
    "WHERE r.account_id = CAST(:aid AS uuid) AND r.one_time AND r.enabled "
    "AND r.used_message_id IS NOT NULL "
    "AND r.used_at < now() - make_interval(mins => :mins) FOR UPDATE OF r) "
    "UPDATE email_rules e SET enabled = NOT s.ran, updated_at = now(), "
    "used_message_id = CASE WHEN s.ran THEN e.used_message_id END, "
    "used_at = CASE WHEN s.ran THEN e.used_at END, claimed_by = NULL "
    "FROM stale s WHERE e.id = s.id")


def is_once(rule: dict[str, Any]) -> bool:
    return rule.get("one_time") is True


def _at(value: Any) -> datetime | None:
    if isinstance(value, str) and value:
        value = datetime.fromisoformat(value)
    if not isinstance(value, datetime):
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def has_ended(rule: dict[str, Any], now: datetime | None = None) -> bool:
    """True when the end date of *rule* has passed."""
    end = _at(rule.get("expires_at"))
    return end is not None and end <= (now or datetime.now(UTC))


async def floor_of(db: Any, message_id: str | None) -> datetime | None:
    """When the mail arrived. A live match of a one-time rule needs it."""
    if message_id is None:
        return None
    return _at((await db.execute(text(
        "SELECT received_at FROM email_messages WHERE id = CAST(:mid AS uuid)"
    ), {"mid": message_id})).scalar())


def takes(rule: dict[str, Any], received: datetime | None) -> bool:
    """True when a live run may give the one-time *rule* a mail of *received*."""
    armed = _at(rule.get("armed_at"))
    return armed is None or (received is not None and received >= armed)


async def claim(rule: dict[str, Any], message_id: str, *, job: bool) -> str | None:
    """Claim the one-time *rule* for the mail. Answers the name of the claim, or
    None when the rule is not free.

    *job* is the rules job. It takes its own old claim on the same mail over,
    after a stop. It raises ``RunWaits`` while another run may still act on this
    mail, and with no connection, so the next cycle takes the mail again."""
    by = f"{'job' if job else 'hand'}:{uuid.uuid4()}"
    ids = {"rid": str(rule["id"]), "mid": message_id, "resume": RESUME_MINUTES}

    async def step(db: Any) -> str:
        if (await db.execute(_CLAIM_SQL, {**ids, "job": job, "by": by})).first():
            return "mine"
        return "busy" if job and (await db.execute(_BUSY_SQL, ids)).first() else ""

    try:
        got = await own_block(step)
    except Exception as exc:
        if job and (isinstance(exc, NotOpened) or no_connection(exc)):
            raise RunWaits(str(exc)) from exc
        raise
    if got == "busy":
        raise RunWaits("another run holds this mail for a one-time rule")
    return by if got else None


#: The words of an error after which the server may have done the act.
_UNSURE = re.compile(
    r"\b50[0234]\b|did not answer\.|broken pipe|socket error|time[d -]*out|redirect|disconnect|reset|closed|incomplete|protocol|read ?error", re.I)


def _surely_not(error: dict[str, Any]) -> bool:
    """True when the act of this *error* surely did not run, or is safe to run
    again, such as a label or a move. A webhook proves it only with no
    connection or a refusal before the call: its answer proves nothing."""
    words = str(error.get("error") or "").strip()
    if error.get("type") not in NOT_REPEATED or words in (
            NO_DATABASE, MESSAGE_GONE_DETAIL, "All connection attempts failed"):
        return True
    if not words or words == RUN_NOT_ENDED or _UNSURE.search(words):
        return False
    return error.get("type") != "CALL_WEBHOOK" or words.startswith("webhook refused:")


def may_have_run(taken: list[str], errors: list[dict[str, Any]]) -> bool:
    """True when an act ran, or when nobody knows. The status APPLIED does not
    say it: a run with no act and no error reads APPLIED too."""
    return bool(taken) or not all(_surely_not(e) for e in errors)


def last_step(rule_id: str, message_id: str, held: str, *,
              ran: bool, left_out: bool) -> Any:
    """The step that ends the claim *held*, for after the audit row. None when
    another run holds the act (*left_out*), because that run ends the claim."""
    if ran:
        return partial(done, rule_id=rule_id, message_id=message_id)
    return None if left_out else partial(free, rule_id=rule_id, held=held)


async def done(db: Any, rule_id: str, message_id: str) -> None:
    """The mail used the rule, so the rule turns off."""
    await db.execute(_DONE_SQL, {"rid": rule_id, "mid": message_id})


async def done_by_stopped(db: Any, rule_id: str, message_id: str) -> None:
    """An earlier run of this mail started each act, so the rule turns off."""
    await db.execute(_DONE_STOPPED_SQL, {
        "rid": rule_id, "mid": message_id, "resume": RESUME_MINUTES})


async def give_back(rule_id: str, held: str) -> None:
    """Free the claim of a run that waits, in a block of its own, and only when
    no act may have run. Else the next cycle takes the claim over for the SAME
    mail, or it ends by its age. With no connection it ends by its age too."""
    async def step(db: Any) -> None:
        await db.execute(_GIVE_BACK_SQL, {
            "rid": rule_id, "by": held, "marker": _MARKER})

    try:
        await own_block(step)
    except Exception as exc:
        _log.warning("email.once_claim_kept", rule_id=rule_id,
                     error_type=type(exc).__name__)


async def free(db: Any, rule_id: str, held: str) -> None:
    """Nothing ran in the claim *held*, so the rule waits for the next mail, or
    it turns off when an earlier run of this mail may have acted. Call it after
    the audit row, because that row then holds the errors and no mark."""
    await db.execute(_FREE_SQL, {"rid": rule_id, "by": held, "marker": _MARKER})


async def tidy(db: Any, account_id: str) -> None:
    """Turn the ended rules of a mailbox off, and settle its stale claims."""
    await db.execute(_END_SQL, {"aid": account_id})
    await db.execute(_STALE_SQL, {
        "aid": account_id, "mins": STALE_MINUTES, "marker": _MARKER})


# ── The save ────────────────────────────────────────────────────────────────


def end_of(day: date, tz: Any, now: datetime | None = None) -> datetime:
    """The end of *day* in the zone of the member. 422 for a day that passed."""
    at = now or datetime.now(UTC)
    if day.year > at.year + 10:
        raise HTTPException(status_code=422, detail="Choose an end date in the next ten years.")
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=tz)
    if end <= at:
        raise HTTPException(status_code=422, detail="Choose an end date that is not in the past.")
    return end


def last_day(expires_at: Any, tz: Any) -> str | None:
    """The last day of a rule in the zone of the member, as :func:`end_of` took it."""
    end = _at(expires_at)
    return (end - timedelta(seconds=1)).astimezone(tz).date().isoformat() if end else None


def default_end(tz: Any, now: datetime | None = None) -> datetime:
    """The end of the day :data:`DEFAULT_DAYS` from now, in the member's zone."""
    at = now or datetime.now(UTC)
    return end_of(at.astimezone(tz).date() + timedelta(days=DEFAULT_DAYS), tz, at)


def refuse(rule: dict[str, Any]) -> None:
    """422 when *rule* cannot be one-time, or cannot have an end date."""
    from gateway.routes.email.automation.engine import _is_conversation_status_rule

    once, ends = is_once(rule), rule.get("expires_at") is not None
    if not (once or ends):
        return
    if (rule.get("system_type") or "").strip() or _is_conversation_status_rule(rule):
        raise HTTPException(status_code=422, detail=(
            "A built-in rule cannot run once or have an end date. Make a rule of your own."))
    if once and rule.get("automated") is False:
        raise HTTPException(status_code=422, detail=(
            "A rule that asks you first cannot run once. Let it run on its own, or "
            "turn off \"Run once\"."))


def after_patch(cur: dict[str, Any], *, enabled: bool, enabled_was: bool | None,
                one_time: bool | None, ends: datetime | None, ends_sent: bool, tz: Any = UTC,
                now: datetime | None = None) -> dict[str, Any]:
    """The state columns of a rule after a save.

    *cur* is the stored rule. *one_time* is None when the client did not send
    it, and *ends_sent* says that it sent the end date. *enabled_was* is the
    switch that the editor opened with. An editor that was open while the rule
    ended must not turn it on again."""
    at = now or datetime.now(UTC)
    if enabled and enabled_was is True and not cur["enabled"]:
        enabled = False
    turned_on = enabled and not cur["enabled"]
    once = is_once(cur) if one_time is None else one_time
    end = ends if ends_sent else _at(cur.get("expires_at"))
    if once and not is_once(cur) and not ends_sent and end is None:
        end = default_end(tz, at)
    if turned_on and end is not None and end <= at:
        end = default_end(tz, at) if once else None
    armed = once and (turned_on or not is_once(cur))
    return {"enabled": enabled, "one_time": once, "expires_at": end, "armed": armed,
            "clear": armed or not once}
