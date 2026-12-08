"""Transport · the import estimate of a mailbox (WS-17 EM-S7, HIST-1).

``GET /email/accounts/{account_id}/import/estimate`` answers, for each window
that the member can choose, the count of mail from the provider and the AI
calls that the count implies. Spec: ``email_app_master_plan.md`` §14.4.5
item 3 and §14.6.7, task 5262. Owner decision D-EM-57.

The rules of the route:

* While ``EMAIL_SYNC_WINDOW_CHOICE`` is off, it answers 404 and opens no
  session (``window_policy.choice_on``).
* The owner read runs first, through ``mailbox_predicate``. A mailbox of
  another member, or of another organization, is 404. The tenant and the
  member come from the session, never from the request.
* **No session is open across a provider call** (the EM-T4a-1 pattern).
  Block A reads the account, its credentials and the Insights opt-in, and
  closes. The provider then signs in and counts with no session open. Block
  B opens only when the provider rotated its tokens, and writes them.
* The counts run 4 at a time at most (``ESTIMATE_COUNTS_AT_ONCE`` of the
  provider can lower it), under one total timeout of 20 s. A count that
  fails, or that has no answer at the timeout, gives ``messages: null`` for
  its choice. The choice still shows.
* ``window_policy.window_max_days(None)`` bounds the choices. While
  ``html_tier.hot_only()`` is false, the answer leaves out each choice over
  180 days, and a custom date older than 180 days answers 409.
* A complete answer stays in tenant Redis for 10 minutes, through the prefix
  wrapper (R5). An answer with a null count is not cached, so the next call
  asks the provider again.

Fence: ``tests/unit/test_email_import_estimate.py`` (hermetic and R8).
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common.tenant_redis import get_tenant_redis, key, organization_scope
from email_ingestion import window_policy
from email_ingestion.import_window import (
    DAYS_PER_MONTH,
    MAX_WINDOW_DAYS,
    WINDOW_PRESET_MONTHS,
)
from email_ingestion.providers.base import ProviderSignInUnchecked
from fastapi import Depends, HTTPException, Query
from gateway.routes.email.account_ref import resolve_account_filter
from gateway.routes.email.core import (
    _decrypt_credentials,
    _instantiate_provider,
    _log,
    _persist_rotated_creds,
    _scope_provider,
    _tenant_session,
    router,
)
from gateway.routes.email.mailbox_access import mailbox_predicate
from pydantic import BaseModel
from sqlalchemy import text

#: The total timeout of the counts of one request, in seconds (§14.4.5 item 3).
ESTIMATE_TIMEOUT_S = 20.0
#: The most counts of one request that run at once (§14.6.7).
ESTIMATE_COUNTS_AT_ONCE = 4
#: How long a complete answer stays in tenant Redis (§14.6.7).
ESTIMATE_CACHE_TTL_SECS = 600
#: The namespace of the cache key, under the tenant prefix.
ESTIMATE_CACHE_NAMESPACE = "email-import-estimate"

# ── The AI calls of a count (§13.6, D-EM-43) ─────────────────────────────────
#
# The ONE place that reads the numbers of §13.6. It holds call counts, and no
# price. A sorted message costs one `decide` request (§14.4.7). An Insights
# message: the free filters skip 60 %, the screen costs 1 call, and a mail
# that passes (15 %) costs 1 body call and half a file call on average.

#: The share of mail that the free filters of Insights do not skip.
INSIGHTS_SCREENED_SHARE = 0.4
#: The share of screened mail that the screen passes (Finance).
INSIGHTS_PASS_RATE = 0.15
#: The extraction calls of one mail that passes: the body, and half a file.
INSIGHTS_CALLS_PER_PASS = 1.5
#: The `decide` requests of one message when the member sorts the import.
RULES_CALLS_PER_MESSAGE = 1


def ai_calls(messages: int | None, *, insights_on: bool) -> tuple[int | None, int | None]:
    """``(rules_calls, insights_calls)`` of ``messages`` mails.

    Both are None when the count is None. ``insights_calls`` is 0 when
    Insights is off for the mailbox."""
    if messages is None:
        return None, None
    rules = messages * RULES_CALLS_PER_MESSAGE
    if not insights_on:
        return rules, 0
    per_mail = INSIGHTS_SCREENED_SHARE * (1 + INSIGHTS_PASS_RATE * INSIGHTS_CALLS_PER_PASS)
    return rules, round(messages * per_mail)


class EstimateChoiceModel(BaseModel):
    """One window of the estimate. ``months`` is null for a custom date."""

    months: int | None = None
    since: str
    messages: int | None = None
    rules_calls: int | None = None
    insights_calls: int | None = None
    exact: bool


class ImportEstimateModel(BaseModel):
    """The answer of ``GET /email/accounts/{id}/import/estimate``.

    ``max_days`` is the bound of a new choice. ``source`` says ``provider``
    for a fresh count and ``cache`` for an answer from tenant Redis."""

    account_id: str
    max_days: int
    choices: list[EstimateChoiceModel]
    source: str = "provider"


def _account_sql() -> str:
    """The read of the mailbox, with its Insights opt-in through the ONE text
    ``insights_store.opt_in_sql`` (D-EM-75). A missing row reads ON."""
    from gateway.routes.email.automation.insights_store import opt_in_sql

    return (
        "SELECT ea.id, ea.provider, ea.credentials_encrypted, "
        f"{opt_in_sql('s')} AS insights_opt_in "
        "FROM email_accounts ea "
        "LEFT JOIN email_assistant_settings s ON s.account_id = ea.id "
        "WHERE ea.id = CAST(:id AS uuid) AND "
    )


def _windows(now: datetime, bound: int, custom: datetime | None) -> list[tuple[int | None, datetime]]:
    """``(months, since)`` of each choice inside ``bound`` days, and the
    custom date last."""
    out: list[tuple[int | None, datetime]] = [
        (months, now - timedelta(days=DAYS_PER_MONTH * months))
        for months in WINDOW_PRESET_MONTHS if DAYS_PER_MONTH * months <= bound]
    if custom is not None:
        out.append((None, custom))
    return out


def _custom_start(since: date | None, now: datetime, bound: int) -> datetime | None:
    """The start of a custom date, or None. 422 for a date in the future or
    more than ``MAX_WINDOW_DAYS`` back. 409 for a date past ``bound``."""
    if since is None:
        return None
    # Whole days, so a date exactly ``bound`` days back is inside the bound,
    # as the preset of the same length is (review round 1).
    back = (now.date() - since).days
    if back < 0:
        raise HTTPException(status_code=422, detail="The start date is in the future.")
    start = datetime(since.year, since.month, since.day, tzinfo=UTC)
    if back > MAX_WINDOW_DAYS:
        raise HTTPException(
            status_code=422, detail="The start date is more than 24 months back.")
    if back > bound:
        raise HTTPException(
            status_code=409, detail="This window is not available yet.")
    return start


def _cache_key(account_id: str, bound: int, custom: datetime | None,
               insights_on: bool) -> Any:
    """The cache key of one answer. Call it inside ``organization_scope``.

    The bound is part of the key, so an answer cached while ``hot_only()``
    was true never serves a request after it became false. So is the state
    of Insights, so a change of it never serves a stale ``insights_calls``."""
    day = custom.date().isoformat() if custom is not None else "-"
    return key(ESTIMATE_CACHE_NAMESPACE, account_id, str(bound), day,
               "insights" if insights_on else "no-insights")


async def _cached(
    org_id: str | None, account_id: str, bound: int, custom: datetime | None,
    insights_on: bool,
) -> ImportEstimateModel | None:
    """A cached answer, or None. A Redis failure or a bad entry is a miss."""
    if not org_id:
        return None
    try:
        with organization_scope(org_id):
            raw = await get_tenant_redis().get(
                _cache_key(account_id, bound, custom, insights_on))
        if not raw:
            return None
        answer = ImportEstimateModel.model_validate(json.loads(raw))
    except Exception:  # the cache is best effort
        return None
    answer.source = "cache"
    return answer


async def _remember(
    org_id: str | None, custom: datetime | None, insights_on: bool,
    answer: ImportEstimateModel,
) -> None:
    """Cache a complete answer for 10 minutes. Best effort."""
    if not org_id:
        return
    try:
        with organization_scope(org_id):
            await get_tenant_redis().setex(
                _cache_key(answer.account_id, answer.max_days, custom, insights_on),
                ESTIMATE_CACHE_TTL_SECS, answer.model_dump_json())
    except Exception:  # the cache is best effort
        pass


async def _count_all(
    provider: Any, starts: list[datetime], until: datetime | None = None,
) -> list[int | None]:
    """The count of each start, at most 4 at a time, under the total timeout.

    A count that raises, or that has no answer at the timeout, gives None.
    The caller holds no session."""
    at_once = max(1, min(ESTIMATE_COUNTS_AT_ONCE,
                         int(getattr(provider, "ESTIMATE_COUNTS_AT_ONCE",
                                     ESTIMATE_COUNTS_AT_ONCE))))
    gate = asyncio.Semaphore(at_once)

    async def _one(start: datetime) -> int | None:
        async with gate:
            return await provider.estimate_window(start, until)

    tasks = [asyncio.create_task(_one(start)) for start in starts]
    if not tasks:
        return []
    done, pending = await asyncio.wait(tasks, timeout=ESTIMATE_TIMEOUT_S)
    for task in pending:
        task.cancel()
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)
    out: list[int | None] = []
    for task in tasks:
        if task not in done or task.cancelled() or task.exception() is not None:
            out.append(None)
            continue
        value = task.result()
        out.append(value if isinstance(value, int) and not isinstance(value, bool)
                   and value >= 0 else None)
    return out


async def _signed_in(provider: Any) -> bool:
    """True when the provider signed in. A sign-in with no answer is False,
    so each count of the answer is null and the step still shows. A failed
    sign-in of another kind, such as a network error, is False too."""
    try:
        return bool(await provider.authenticate())
    except ProviderSignInUnchecked:
        return False
    except Exception as exc:  # a provider failure gives null counts (§14.6.7)
        _log.warning("email.import_estimate.sign_in_error", error=type(exc).__name__)
        return False


def _insights_on(opt_in: Any) -> bool:
    """True when Insights is on for the mailbox: the flag of the bound
    organization and the opt-in of the mailbox."""
    from gateway.routes.email.automation.insights_store import (
        insights_enabled,
    )
    return bool(opt_in) and insights_enabled()


@router.get("/accounts/{account_id}/import/estimate",
            response_model=ImportEstimateModel)
async def import_estimate(
    account_id: str,
    since: date | None = Query(None, description="A custom start date"),
    user: UserContext = Depends(get_current_user),
) -> ImportEstimateModel:
    """The count of mail and the AI calls of each window (WS-17 EM-S7).

    See the module text for the rules. ``since`` adds one custom date to the
    preset windows."""
    if not window_policy.choice_on():
        raise HTTPException(status_code=404, detail="Not found")
    owner = user.email or "anonymous"
    # The one reader of `account_id` (account_ref). An id of no shape is 404
    # with no session, and "all" is 422. An address opens its own short
    # session for the one read, and the owner read below checks it again.
    aid = await resolve_account_filter(
        None, account_id, owner, required=True, bad_is_not_found=True)
    now = datetime.now(UTC)
    bound = window_policy.window_max_days(None)
    custom = _custom_start(since, now, bound)

    # Block A: the owner read. It opens OUTSIDE any try, so `TenantUnbound`
    # and a refused connect reach the handlers of main.py.
    async with _tenant_session() as db:
        row = (await db.execute(
            text(_account_sql() + mailbox_predicate("ea", uid="uid")),
            {"id": aid, "uid": owner},
        )).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Account not found")

    # Ownership is proved. Only NOW is the cache safe to read.
    org_id = user.organization_id
    insights_on = _insights_on(getattr(row, "insights_opt_in", False))
    hit = await _cached(org_id, aid, bound, custom, insights_on)
    if hit is not None:
        return hit

    windows = _windows(now, bound, custom)
    creds, store = _decrypt_credentials(row.credentials_encrypted)
    provider = _instantiate_provider(row.provider, creds)
    _scope_provider(provider, aid)
    counts: list[int | None] = [None] * len(windows)
    try:
        if await _signed_in(provider):
            counts = await _count_all(provider, [start for _m, start in windows])
        else:
            _log.warning("email.import_estimate.sign_in_failed", account_id=aid)
    finally:
        # Close a connection that a count left open, also after a timeout,
        # with no wait (IMAP logs out on a thread of its own).
        try:
            await provider.close_open_connection()
        except Exception as exc:  # never fail the estimate on it
            _log.warning("email.import_estimate.release_failed",
                         account_id=aid, error=type(exc).__name__)
        # Block B: keep a token that the provider rotated, also after a
        # failed count. It writes `email_accounts` only.
        if provider.credentials_dirty():
            try:
                async with _tenant_session() as db:
                    await _persist_rotated_creds(db, store, aid, provider)
            except Exception as exc:  # never fail the estimate on it
                _log.warning("email.import_estimate.creds_persist_failed",
                             account_id=aid, error=type(exc).__name__)

    exact = bool(getattr(provider, "ESTIMATE_EXACT", True))
    choices = []
    for (months, start), messages in zip(windows, counts, strict=True):
        rules, insights = ai_calls(messages, insights_on=insights_on)
        choices.append(EstimateChoiceModel(
            months=months, since=start.isoformat(), messages=messages,
            rules_calls=rules, insights_calls=insights, exact=exact))
    answer = ImportEstimateModel(account_id=aid, max_days=bound, choices=choices)
    if all(c is not None for c in counts):
        await _remember(org_id, custom, insights_on, answer)
    return answer
