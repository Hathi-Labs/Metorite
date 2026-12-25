"""WhatsApp background enrichment scheduler (W9).

The group-summary and voice-transcription batches (``summarize_stale_groups``,
``transcribe_pending``) are bounded, watermarked passes meant for a schedule, not
the hot webhook path (both make LLM / STT calls). WhatsApp is otherwise
webhook-driven with no background loop, so this adds ONE lightweight loop that
periodically sweeps every live account and runs those two passes — turning the
built-but-on-demand enrichers into autonomous refresh.

Cost-gated: OFF unless ``WHATSAPP_ENRICHMENT=1``, since each cycle can call the
LLM (summaries) and STT (voice). Both passes are per-pass bounded and only touch
stale / pending rows, so a caught-up account does no work. The pure interval
resolver + the single-cycle sweep are unit-testable; the ``while`` loop is
trivial and mirrors the tasks/email scheduler lifecycle.
"""

from __future__ import annotations

import asyncio
import os
from typing import Any

from acb_common import get_logger
from sqlalchemy import text

_log = get_logger("gateway.whatsapp.scheduler")

_DEFAULT_INTERVAL_SECS = 900          # 15 min
_MIN_INTERVAL_SECS = 120
_ENABLED_ENV = "WHATSAPP_ENRICHMENT"
_INTERVAL_ENV = "WHATSAPP_ENRICHMENT_INTERVAL_SECS"

_task: asyncio.Task[Any] | None = None


def enrichment_enabled(env: dict[str, str] | None = None) -> bool:
    """True when the cost-gated enrichment loop should run. Pure."""
    src = env if env is not None else os.environ
    return str(src.get(_ENABLED_ENV, "")).strip().lower() in {"1", "true", "yes", "on"}


def resolve_interval(raw: str | int | None) -> int:
    """Parse + clamp the cycle interval (seconds), defaulting on bad input. Pure."""
    try:
        val = (
            int(raw) if raw is not None and str(raw).strip()
            else _DEFAULT_INTERVAL_SECS
        )
    except (ValueError, TypeError):
        val = _DEFAULT_INTERVAL_SECS
    return max(val, _MIN_INTERVAL_SECS)


#: The sweep set: every MEMBER account not in a hard error state. An org
#: number (WS-WB WB-1a, ``whatsapp_bots.md`` §6.2) gets no summary, no
#: transcription and no embedding of the member inbox. The filter is always
#: on, with no flag. Fence: tests/unit/test_wa_event_pipeline_r8.py.
#: The provider filter leaves out an old row of the retired personal bridge
#: (FO-70d). No driver can fetch its media.
LIVE_ACCOUNTS_SQL = (
    "SELECT id, user_id FROM wa_accounts "
    "WHERE sync_status <> 'error' AND owner_kind = 'member' "
    "AND provider = 'cloud_api'"
)


async def _live_accounts() -> list[tuple[str, str]]:
    """The sweep set of the bound org, as ``(account id, owner email)``."""
    from gateway.routes.whatsapp.core import _tenant_session

    async with _tenant_session() as db:
        rows = (await db.execute(text(LIVE_ACCOUNTS_SQL))).fetchall()
    return [(str(r.id), str(r.user_id or "").strip()) for r in rows]


async def _owner_cannot_pay(org: str, owner: str) -> str | None:
    """Why the owner of an account cannot pay for *org*, or None when they can.

    🔴 Money and privacy. The Router gets the member and no org, and the Console
    bills the org that it resolves from the member. So a person who left this org
    would bill another one, and the loop would go on reading their chats. This is
    the one departed rule of the gateway (``my_day_loop.departed``). A failed read
    proves nothing, so the account waits for the next cycle."""
    from gateway import my_day_loop

    if not owner:
        return "no_owner"
    try:
        return await my_day_loop.departed(org, owner)
    except Exception:
        return "unverified"


async def _embed_account(account_id: str) -> int:
    """Backfill a bounded batch of message embeddings for one account of the
    bound org. No-op (0) when ``whatsapp_semantic_search_enabled`` is off (W10)."""
    from gateway.routes.whatsapp.core import _tenant_session
    from whatsapp_ingestion.wa_embeddings import embed_pending_messages

    async with _tenant_session() as db:
        return await embed_pending_messages(db, account_id)


async def run_enrichment_cycle() -> dict[str, int]:
    """One sweep: for each org, each live account gets its stale groups
    summarized, its pending voice transcribed and its messages embedded. Each
    pass is gated and bounded on its own. A failure of one account or of one org
    is logged and never stops the sweep. Returns ``{accounts, summarized,
    transcribed, embedded}``.

    🔒 Task 566 S3: the loop has no request, so it binds each org itself and
    releases it before the next one. Every read and write below runs in
    ``tenant_session``, under FORCE RLS. The org list is the one unbound read, and
    ``org_events._organization_ids`` owns it. Before, each pass ran unbound and
    read no row. Fence: ``tests/unit/test_wa_enrichment_bound_r8.py``."""
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.whatsapp.org_events import _organization_ids

    total = {"accounts": 0, "summarized": 0, "transcribed": 0, "embedded": 0}
    for org in await _organization_ids():
        token = bind_tenant(org)
        try:
            await _enrich_bound_org(org, total)
        except Exception as exc:
            _log.warning("whatsapp.enrichment.org_failed",
                         organization_id=org, error=str(exc)[:200])
        finally:
            release_tenant(token)
    _log.info("whatsapp.enrichment.cycle_done", **total)
    return total


async def _enrich_bound_org(org: str, total: dict[str, int]) -> None:
    """The three passes for each live account of the bound *org* whose owner can
    pay for it. Adds to *total*."""
    from gateway.routes.whatsapp.automation.groups import summarize_stale_groups
    from gateway.routes.whatsapp.automation.transcription import transcribe_pending

    for aid, owner in await _live_accounts():
        if (reason := await _owner_cannot_pay(org, owner)) is not None:
            _log.info("whatsapp.enrichment.account_skipped", account_id=aid, reason=reason)
            continue
        total["accounts"] += 1
        for key, failed, work in (
            ("summarized", "whatsapp.enrichment.groups_failed", summarize_stale_groups),
            ("transcribed", "whatsapp.enrichment.transcribe_failed", transcribe_pending),
            ("embedded", "whatsapp.enrichment.embed_failed", _embed_account),
        ):
            try:
                total[key] += await work(aid)
            except Exception as exc:
                _log.warning(failed, account_id=aid, error=str(exc)[:200])


async def _loop(interval_secs: int) -> None:
    from acb_common.db import mark_background

    mark_background()  # its sessions take the background share of the pool
    _log.info("whatsapp.enrichment.loop_started", interval_secs=interval_secs)
    while True:
        try:
            await run_enrichment_cycle()
        except Exception as exc:                       # never let the loop die
            _log.warning("whatsapp.enrichment.cycle_error", error=str(exc)[:200])
        await asyncio.sleep(interval_secs)


async def start_whatsapp_enrichment() -> bool:
    """Start the enrichment loop if enabled by env. Returns True when running.
    Idempotent — a second call while a loop is alive is a no-op."""
    global _task
    if not enrichment_enabled():
        _log.info("whatsapp.enrichment.disabled")
        return False
    if _task is not None and not _task.done():
        return True
    interval = resolve_interval(os.environ.get(_INTERVAL_ENV))
    _task = asyncio.create_task(_loop(interval))
    return True


async def stop_whatsapp_enrichment() -> None:
    """Cancel the enrichment loop (lifespan shutdown)."""
    global _task
    if _task is None:
        return
    _task.cancel()
    try:
        await _task
    except asyncio.CancelledError:
        pass
    except Exception as exc:
        _log.warning("whatsapp.enrichment.stop_error", error=str(exc)[:200])
    _task = None
