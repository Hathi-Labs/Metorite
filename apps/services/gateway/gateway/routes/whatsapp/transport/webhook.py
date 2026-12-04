"""Transport · webhook — the public Meta Cloud API endpoint.

Two verbs, no auth (Meta calls it):

* ``GET  /whatsapp/webhook`` — the subscription handshake. Meta sends
  ``hub.mode/hub.verify_token/hub.challenge``; we echo the challenge when the
  token matches the configured one.
* ``POST /whatsapp/webhook`` — the event feed. We verify the
  ``X-Hub-Signature-256`` HMAC over the RAW body, parse it, resolve the owning
  account AND its tenant by ``phone_number_id``, bind that tenant, persist
  idempotently, and fire the post-sync hooks. We return 200 fast so Meta
  doesn't retry a slow-but-successful batch.

WS-20 WA-C1 (``whatsapp_message_manager.md`` §12.4). Meta sends no member
session, so the POST binds the tenant that owns the number. The owner comes
from ``wa_account_for_phone_number_id``, a SECURITY DEFINER read that sees
through FORCE RLS. Before WA-C1 the route read ``wa_accounts`` unbound, saw no
row, and dropped every batch as an unknown number (F1).

WS-47 WAC-2 (``whatsapp_assistant_channel.md`` §5.4). The group of the bot
number (``whatsapp_channel.flags.bot_phone_number_id``) goes to
``whatsapp_channel.inbound`` and never reaches :func:`_ingest_number`. Every
other group takes the path above, unchanged. The bot's replies go out after
the 200, as a background task.

WS-WB WB-1a (``whatsapp_bots.md`` §8). After the bind, the route reads
``owner_kind`` of the account. An org number goes to
:func:`gateway.routes.whatsapp.org_events.ingest` in the same transaction,
behind ``WHATSAPP_BOTS_ORGS``, and runs no post-sync hook. A member number
takes the path above, unchanged.

WS-WB WB-1b (``whatsapp_bots.md`` §9.7). A change of an account field
(``org_events.ACCOUNT_FIELDS``) names no phone number id. :func:`split_by_account`
groups it by the account id that it names (``waba_info.waba_id`` of a partner
event, else ``entry.id``). That id is UNTRUSTED until it matches a verified
org row. :func:`_resolve_waba` reads only through the SECURITY
DEFINER ``wa_org_accounts_for_waba_id``, and the route binds the org only
when the rows name exactly one org. Else it drops the change and logs one
line. A member row and the bot number never answer, so their account events
are dropped as before.
"""

from __future__ import annotations

import hashlib
import hmac
import os
from typing import Any

from acb_common import get_logger, get_settings
from fastapi import Request, Response
from gateway.db import bind_tenant, release_tenant
from gateway.routes.whatsapp import org_events
from gateway.routes.whatsapp.core import (
    _get_db,
    _tenant_session,
    fire_post_sync_hooks,
    router,
)
from sqlalchemy import text
from starlette.background import BackgroundTask

_log = get_logger("gateway.whatsapp.webhook")


def verify_signature(app_secret: str | None, raw_body: bytes, header: str | None) -> bool:
    """Verify Meta's ``X-Hub-Signature-256: sha256=<hex>`` over the raw body.

    Pure + unit-testable. When no ``app_secret`` is configured we return True and
    log a warning (dev/self-host without the secret set). A malformed/missing
    header with a secret present fails closed. ⚠️ The route, not this function,
    refuses a missing secret outside dev (F8, ``receive_webhook``).
    """
    if not app_secret:
        _log.warning("whatsapp.webhook.signature_unverified_no_secret")
        return True
    if not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(
        app_secret.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    provided = header.split("=", 1)[1]
    return hmac.compare_digest(expected, provided)


@router.get("/webhook")
async def verify_webhook(request: Request):
    """Meta subscription verification handshake."""
    params = request.query_params
    mode = params.get("hub.mode")
    token = params.get("hub.verify_token")
    challenge = params.get("hub.challenge", "")
    configured = os.environ.get("WHATSAPP_VERIFY_TOKEN")

    ok_token = configured and token == configured
    if not ok_token:
        # Fall back to matching any stored per-account verify token.
        # H4/H6: service-identity route — Meta calls this with no session and
        # no ambient tenant; the lookup is deliberately cross-account, and a
        # tenant would have to come from the matched wa_accounts row.
        db = await _get_db()
        try:
            row = (await db.execute(
                text("""SELECT 1 FROM wa_accounts
                        WHERE webhook_verify_token = :t LIMIT 1"""),
                {"t": token},
            )).fetchone()
            ok_token = bool(row)
        finally:
            await db.close()

    if mode == "subscribe" and ok_token:
        return Response(content=challenge, media_type="text/plain")
    return Response(status_code=403, content="verification failed")


async def _resolve_account(phone_number_id: str | None) -> tuple[str, str] | None:
    """Which Cloud API account, and which tenant, own a Meta number.

    Tenant DISCOVERY, so the read cannot run bound: the organization is its
    answer. It runs on an unbound session and reads only through the SECURITY
    DEFINER function of the WA-C1 migration, which sees through FORCE RLS and
    returns ``(account_id, organization_id)``. Only ``acb_app`` may run it.

    Returns ``None`` when no Cloud API account holds the number, when the row
    has no tenant, or when the function cannot see through RLS (it then
    returns no row and warns in the Postgres log). The index of the same
    migration makes a Cloud API number unique, so two rows cannot happen.
    """
    if not phone_number_id:
        return None
    db = await _get_db()
    try:
        rows = (await db.execute(
            text("""SELECT account_id, organization_id
                    FROM public.wa_account_for_phone_number_id(:pnid)"""),
            {"pnid": phone_number_id},
        )).fetchall()
    finally:
        await db.close()
    if len(rows) != 1 or rows[0].organization_id is None:
        return None
    return str(rows[0].account_id), str(rows[0].organization_id)


@router.post("/webhook")
async def receive_webhook(request: Request):
    """Ingest a Meta event batch: verify → split by number → for each number,
    resolve its tenant → persist → hooks."""
    raw = await request.body()
    app_secret = os.environ.get("WHATSAPP_APP_SECRET")
    if not app_secret and get_settings().acb_env != "dev":
        # F8: with no secret, verify_signature accepts any body. Outside dev
        # that lets anyone write messages into a connected number's inbox.
        _log.warning("whatsapp.webhook.refused_no_app_secret")
        return Response(status_code=403, content="webhook not configured")
    if not verify_signature(
        app_secret, raw, request.headers.get("X-Hub-Signature-256"),
    ):
        return Response(status_code=403, content="bad signature")

    import json
    try:
        payload = json.loads(raw or b"{}")
    except ValueError:
        return Response(status_code=400, content="invalid json")

    groups, unrouted = split_by_number(payload)
    accounts = split_by_account(payload)
    unrouted -= sum(len(v) for v in accounts.values())
    if unrouted:
        _log.warning("whatsapp.webhook.changes_without_number", changes=unrouted)
    # Every customer WABA subscribes the one Tech Provider app, so one POST
    # can carry several numbers, and so several tenants. Each number is one
    # unit: resolve its owner, bind that org, persist, fire the hooks. One
    # failed unit must not stop the others. The persist path is idempotent on
    # `wa_message_id`, so the 500 below makes Meta send the whole batch again
    # and the units that landed write nothing new.
    #
    # WAC-2: the bot number's group is the assistant channel's, never the
    # inbox's. Its replies wait for the 200 (below).
    bot_number_id = _bot_phone_number_id()
    replies: list[Any] = []
    failed = 0
    for phone_number_id, sub_payload in groups.items():
        if bot_number_id is not None and phone_number_id == bot_number_id:
            try:
                replies.extend(
                    await _bot_group(sub_payload, signed=bool(app_secret))
                )
            except Exception as exc:
                failed += 1
                # WAC-3: the runs that the group recorded before or after the
                # failure still start. Their redelivery records nothing new.
                replies.extend(getattr(exc, "runs", None) or [])
                # The class only: a constraint DETAIL can hold a phone number.
                _log.warning("whatsapp.webhook.bot_group_failed",
                             error_type=type(exc).__name__)
            continue
        try:
            await _ingest_number(phone_number_id, sub_payload)
        except Exception as exc:
            failed += 1
            _log.warning(
                "whatsapp.webhook.number_failed",
                phone_number_id=phone_number_id, error=str(exc)[:200],
            )
    # WB-1b: the account events. One account is one unit, as one number is.
    # They run after every number, so each member and bot message of the
    # batch has committed before a resolver error can give the 500 (a resend
    # writes nothing new for them). Dark means dark: with no org on the flag,
    # an account change is dropped with no database read. A lapse is the one
    # exception: it still clears the claim, because a dropped lapse is lost
    # for good and clearing only narrows access (delta review A).
    if accounts and not org_events.bots_on_for_any_org():
        kept = {w: [c for c in cs if org_events.is_lapse_change(w, c)]
                for w, cs in accounts.items()}
        kept = {w: cs for w, cs in kept.items() if cs}
        _log.info("whatsapp.webhook.account_dark",
                  changes=sum(len(v) for v in accounts.values()),
                  lapses=sum(len(v) for v in kept.values()))
        accounts = kept
    for waba_id, changes in accounts.items():
        try:
            await _ingest_account(waba_id, changes)
        except Exception as exc:
            failed += 1
            # The class only: a constraint DETAIL can hold a value of the body.
            _log.warning("whatsapp.webhook.account_failed",
                         error_type=type(exc).__name__)
    if failed:
        # Meta sends the batch again. The bot's replies come again with it:
        # a redelivered link message gets the success reply again (§5.4).
        # WAC-3: a recorded run does NOT come again (its row exists), so the
        # runs start now, and no fixed reply goes out twice.
        runs = _bot_runs(replies)
        if runs:
            return Response(status_code=500, content="retry",
                            background=BackgroundTask(_send_bot_replies, runs))
        return Response(status_code=500, content="retry")
    if replies:
        return Response(status_code=200, content="ok",
                        background=BackgroundTask(_send_bot_replies, replies))
    return Response(status_code=200, content="ok")


def _bot_phone_number_id() -> str | None:
    """The bot number's Meta id, or None when it is unset (WAC-2)."""
    from gateway.routes.whatsapp_channel import flags

    return flags.bot_phone_number_id()


async def _bot_group(sub_payload: dict[str, Any], *, signed: bool) -> list[Any]:
    """The bot number's group goes to the assistant channel (WAC-2)."""
    from gateway.routes.whatsapp_channel import inbound

    return await inbound.handle_bot_group(sub_payload, signed=signed)


def _bot_runs(items: list[Any]) -> list[Any]:
    """The recorded runs among the bot's work (WAC-3)."""
    from gateway.routes.whatsapp_channel import inbound

    return inbound.runs_of(items)


async def _send_bot_replies(replies: list[Any]) -> None:
    from gateway.routes.whatsapp_channel import inbound

    await inbound.send_replies(replies)


def split_by_number(payload: Any) -> tuple[dict[str, dict[str, Any]], int]:
    """Split a webhook body into one sub-payload for each Meta number.

    The key is ``change.value.metadata.phone_number_id``. Each sub-payload
    keeps Meta's ``entry`` / ``changes`` shape, so ``parse_webhook`` reads it
    as it reads a full body. A change with no number goes to no group and is
    counted in the second value. Total: a malformed body gives no groups and
    never raises.

    The parser keeps only the FIRST number of a batch. Before this split, a
    batch that carried org A's number first put org B's messages under org
    A's account (WA-C1 review P0).
    """
    groups: dict[str, dict[str, Any]] = {}
    # The index of the source entry that each group's last entry copies.
    last_source: dict[str, int] = {}
    unrouted = 0
    if not isinstance(payload, dict):
        return groups, unrouted
    entries = payload.get("entry")
    if not isinstance(entries, list):
        return groups, unrouted
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            continue
        changes = entry.get("changes")
        if not isinstance(changes, list):
            continue
        for change in changes:
            value = change.get("value") if isinstance(change, dict) else None
            meta = value.get("metadata") if isinstance(value, dict) else None
            pnid = meta.get("phone_number_id") if isinstance(meta, dict) else None
            if not isinstance(pnid, str) or not pnid:
                unrouted += 1
                continue
            group = groups.setdefault(pnid, {
                "object": payload.get("object"), "entry": [],
            })
            # One entry per source entry, in order, so the shape stays Meta's.
            if last_source.get(pnid) != index:
                group["entry"].append({"id": entry.get("id"), "changes": []})
                last_source[pnid] = index
            group["entry"][-1]["changes"].append(change)
    return groups, unrouted


def split_by_account(payload: Any) -> dict[str, list[Any]]:
    """The changes of an account field, grouped by the account they name (WB-1b).

    A change goes here only when it names no phone number id and its field is
    one of ``org_events.ACCOUNT_FIELDS``. ``org_events.target_account_id``
    names the account: ``value.waba_info.waba_id`` when the value holds
    ``waba_info`` (a partner event, whose ``entry.id`` is the partner's
    business id), else ``entry.id``. A change that names no account in digits
    goes to no group. Each change keeps ``entry.time``. Total: a malformed
    body gives no group and never raises (WB-1b F3). Pure.
    """
    out: dict[str, list[Any]] = {}
    if not isinstance(payload, dict) or not isinstance(payload.get("entry"), list):
        return out
    for entry in payload["entry"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("changes"), list):
            continue
        for change in entry["changes"]:
            if not isinstance(change, dict):
                continue
            field = change.get("field")
            value = change.get("value")
            meta = value.get("metadata") if isinstance(value, dict) else None
            pnid = meta.get("phone_number_id") if isinstance(meta, dict) else None
            if isinstance(pnid, str) and pnid:
                continue
            # A list or an object is not hashable, so test the type first.
            if not isinstance(field, str) or field not in org_events.ACCOUNT_FIELDS:
                continue
            waba_id = org_events.target_account_id(entry.get("id"), value)
            if waba_id is None:
                continue
            out.setdefault(waba_id, []).append(org_events.AccountChange(
                field=field, value=value, time=entry.get("time")))
    return out


async def _resolve_waba(waba_id: str) -> tuple[str, list[str]] | None:
    """The one org and its verified org numbers of a WhatsApp Business Account.

    Tenant DISCOVERY, as :func:`_resolve_account`: the org is the answer, so
    the read runs unbound and only through the SECURITY DEFINER function
    ``wa_org_accounts_for_waba_id``. It returns rows only for org numbers
    whose account id Meta confirmed at the org connect. None when no row
    comes back, or when the rows name more than one org.
    """
    db = await _get_db()
    try:
        rows = (await db.execute(
            text("""SELECT account_id, organization_id
                    FROM public.wa_org_accounts_for_waba_id(:waba)"""),
            {"waba": waba_id},
        )).fetchall()
    finally:
        await db.close()
    orgs = {str(r.organization_id) for r in rows if r.organization_id is not None}
    if len(orgs) != 1:
        if rows:
            _log.warning("whatsapp.webhook.account_ambiguous", orgs=len(orgs))
        return None
    return orgs.pop(), [str(r.account_id) for r in rows]


async def _ingest_account(waba_id: str, changes: list[Any]) -> None:
    """Apply one account's changes under the one org that owns it (WB-1b).

    An account with no verified org row writes nothing and is not an error.
    """
    owner = await _resolve_waba(waba_id)
    if owner is None:
        _log.info("whatsapp.webhook.account_dropped", changes=len(changes))
        return
    organization_id, account_ids = owner
    token = bind_tenant(organization_id)
    try:
        async with _tenant_session() as db:
            counts = await org_events.apply_account_events(
                db, organization_id=organization_id, waba_id=waba_id,
                account_ids=account_ids, changes=changes)
        if counts is not None:
            _log.info("whatsapp.webhook.account_events", **counts)
    finally:
        release_tenant(token)


def defer_chat_sweep(counts: dict[str, int], *, has_progress: bool) -> bool:
    """True when a batch carried history and nothing live, and the import is
    not complete yet. Then the webhook runs no post-sync hook. Pure.

    The chunk that completes the import, and any history chunk after it,
    runs `classify_chats` once, so every imported chat gets its reply state
    (Q1, "triage normally"). A batch with a live message runs the hooks as
    before. WS-20 WA-C3 fix round P2-2, after `bridge.py`'s backfill rule.
    """
    if counts.get("messages", 0):
        return False
    carried_history = bool(counts.get("history_messages", 0)) or has_progress
    return carried_history and not counts.get("history_complete", 0)


async def _ingest_number(phone_number_id: str, sub_payload: dict[str, Any]) -> None:
    """Persist one number's part of a batch under the tenant that owns it.

    An unknown number writes nothing and is not an error.
    """
    from whatsapp_ingestion.persist import persist_sync_result
    from whatsapp_ingestion.providers.webhook import parse_webhook

    result = parse_webhook(sub_payload)
    if result.errors:
        # The parser is total (never raises); surface malformed changes instead of
        # swallowing them silently.
        _log.warning("whatsapp.webhook.parse_errors", errors=result.errors[:5])

    owner = await _resolve_account(phone_number_id)
    if owner is None:
        _log.warning(
            "whatsapp.webhook.unknown_number", phone_number_id=phone_number_id,
        )
        return
    account_id, organization_id = owner

    # Bind the account's tenant for the persist AND the hooks, and release it
    # in `finally` (the shape of `routes/email/transport/sync.py`
    # `_webhook_sync`). `run_hook` awaits each hook in this task, so the two
    # hooks' own `_tenant_session()` reads this binding.
    token = bind_tenant(organization_id)
    try:
        # WS-WB WB-1a: the owner of the number comes from the bound row,
        # never from the body. An org number writes its ledger rows and its
        # messages in this ONE transaction, so a failed write loses neither.
        org_counts: dict[str, int] | None = None
        async with _tenant_session() as db:
            org_number = await org_events.is_org_account(db, account_id)
            if org_number:
                org_counts = await org_events.ingest(
                    db, account_id=account_id, organization_id=organization_id,
                    phone_number_id=phone_number_id, result=result)
            else:
                counts = await persist_sync_result(db, account_id, result)
        if org_number:
            # An org number runs no post-sync hook: no reply state, intent or
            # digest job of the member inbox (whatsapp_bots.md §6.3).
            if org_counts is not None:
                _log.info("whatsapp.webhook.org_number_ingested",
                          account_id=account_id, **org_counts)
            return

        # Fire the shared post-sync pipeline (same brain the whatsmeow bridge uses).
        # A batch of history alone counts no `messages`, so it does not fire
        # `on_new_messages` (WS-20 WA-C3 P8). It also skips the chat sweep
        # until the import is complete (fix round P2-2, the bridge's backfill
        # rule): the sweep reads every chat, and on a large import Meta would
        # time out and send the chunk again.
        if defer_chat_sweep(counts, has_progress=bool(result.history_progress)):
            _log.info("whatsapp.webhook.chat_sweep_deferred",
                      account_id=account_id,
                      history_messages=counts.get("history_messages", 0))
        else:
            await fire_post_sync_hooks(account_id, counts)

        _log.info(
            "whatsapp.webhook.ingested",
            account_id=account_id, messages=counts["messages"],
            history_messages=counts.get("history_messages", 0),
            statuses=len(result.statuses),
            contact_changes=len(result.contact_changes),
        )
    finally:
        release_tenant(token)
