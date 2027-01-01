"""The company list of Setup: what the company has not set up yet (SH-12).

Spec: ``project-docs/specs/personalization.md`` §18.15 (D282). The rows are the
``company`` rows of the ONE registry, ``gateway.setup_status``. This module
reads their state for one admin. ``setup_org_store`` keeps the snooze and the
"We do not use this" of the org.

**Dark.** ``SETUP_HEALTH_ORGS`` names the orgs, and :func:`setup_health_on` is
its one reader. Off, both routes answer 404.

**An item shows only when three things hold.** The viewer passes the access rule
of its app. The fix flow is on for the org. The company can use it. Any other
item is absent from the answer. An item that is already done stays, also when
its fix flow is off, and it then has no link. The access rule always holds.

**The states.** ``done`` wins, then ``skipped``, then ``open``. A snoozed item is
``open`` with ``snoozed_until``, as a snoozed step is (SH-12a). ``unknown`` says
that a read failed. A fault never reads as "not set up".

**A broken connection stays done** and carries ``attention``. The case belongs to
``OWN_RECONNECT_ORGS``, not to this list. An offline computer of a local
connector sets ``attention`` too, so it does not always need a new sign-in.

**No content.** Each check reads counts, dates and settings. No label, address
or owner of a connection leaves this module.

⚠️ :func:`company_setup` may call ``build_rows`` for the books row. That read
uses Redis, and it can start a background health probe. Do not call this
function on each feed read or chat turn. SH-14 and SH-15 settle a cache first.

**Tenancy (R5).** The org and the member come from the session of the caller.
Fence: ``tests/unit/test_setup_company.py`` and
``tests/unit/test_setup_company_r8.py``.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from acb_common import get_logger, get_settings
from acb_common.db import tenant_session
from sqlalchemy import text

from gateway import setup_org_store
from gateway.setup_status import (
    COMPANY,
    CRM_ACCESS_RULE,
    DONE,
    OPEN,
    REGISTRY,
    SKIPPED,
    Step,
    _iso,
    _snoozes,
    rows_of,
)

_log = get_logger("gateway.setup_company")

#: A read of this item failed, so nobody knows its state.
UNKNOWN = "unknown"

#: The permission of the list, the same test as ``is_admin`` of ``/auth/me``.
READ_PERMISSION = "admin:members:read"
#: The permission of a snooze or a skip on an item with no fix permission.
SETTINGS_PERMISSION = "admin:settings:manage"

#: The one template of the API connections that reads the books.
_BOOKS_API = "api:zoho_books"


def setup_health_on(org: object) -> bool:
    """``SETUP_HEALTH_ORGS`` holds *org*, or ``*``. No org is false."""
    name = str(org or "").strip().lower()
    if not name:
        return False
    raw = str(getattr(get_settings(), "setup_health_orgs", "") or "")
    listed = {part.strip().lower() for part in raw.split(",") if part.strip()}
    return "*" in listed or name in listed


@dataclass(frozen=True)
class Fact:
    """What one check found."""

    done: bool = False
    done_at: str | None = None
    #: The read failed. ``done`` then says nothing.
    failed: bool = False
    #: The connection behind a done item is broken.
    attention: bool = False
    #: The two counts of a row that counts people. Never a name.
    have: int | None = None
    total: int | None = None
    #: The website form is live. An open item with a live form waits for an enquiry.
    live: bool | None = None


_FAILED = Fact(failed=True)


def company_item(item_id: str) -> Step | None:
    """The company row with that id, or None. A step of a member is None."""
    return next((s for s in rows_of(COMPANY) if s.id == item_id), None)


def snooze_permission(step: Step) -> str:
    """The permission to snooze or skip *step* for the company (§18.15 e)."""
    return step.fix_permission or SETTINGS_PERMISSION


# ── Who sees a row ──────────────────────────────────────────────────────────


def _app_on(app: str, org: str) -> bool:
    """The app of the row serves *org*. An app that answers 404 has no row."""
    if app == "crm":
        from gateway.routes.crm.flags import crm_org_allowed

        return crm_org_allowed(org)
    if app == "knowledge":
        from gateway.routes.knowledge.flags import knowledge_sources_allowed

        return knowledge_sources_allowed(org)
    return True


async def _crm_opens(user: Any) -> bool:
    """The CRM router admits *user*. A fault is a no."""
    from gateway import connect_surfaces

    return await connect_surfaces._crm_opens(user)


async def _may_see(steps: Iterable[Step], org: str, user: Any) -> list[Step]:
    """The rows whose app admits *user*. The rule of the CRM is asked once."""
    crm: bool | None = None
    out: list[Step] = []
    for step in steps:
        if not _app_on(step.app, org):
            continue
        features = [r.removeprefix("feature:") for r in step.app_rule if r != CRM_ACCESS_RULE]
        if not all(user.can_use_feature(f) for f in features):
            continue
        if CRM_ACCESS_RULE in step.app_rule:
            crm = await _crm_opens(user) if crm is None else crm
            if not crm:
                continue
        out.append(step)
    return out


# ── The fix flow ────────────────────────────────────────────────────────────


async def _form_flow(org: str) -> bool:
    """Forms are on, and the CRM of the org is its own. A CRM in Mirror mode
    cannot publish a form."""
    from gateway.routes.crm.core import is_mirror_mode
    from gateway.routes.crm.flags import forms_allowed

    if not forms_allowed(org):
        return False
    async with tenant_session(org) as db:
        return not await is_mirror_mode(db, org)


async def _books_flow(org: str) -> bool:
    from acb_auth.connector_pairing import link_connector_allowed
    from acb_common.api_connections_flag import api_connections_allowed

    return bool(api_connections_allowed(org) or link_connector_allowed(org))


async def _documents_flow(org: str) -> bool:
    from gateway.routes.knowledge.flags import knowledge_source_google_allowed

    return knowledge_source_google_allowed(org)


#: The rows whose fix flow has a switch of its own. Each other flow is always on.
_FLOWS: dict[str, Callable[[str], Awaitable[bool]]] = {
    "co.website_form": _form_flow,
    "co.books": _books_flow,
    "co.documents": _documents_flow,
}


async def _flow_on(step: Step, org: str) -> bool:
    flow = _FLOWS.get(step.id)
    return True if flow is None else await flow(org)


# ── The checks ──────────────────────────────────────────────────────────────


def _is_books(row: Any) -> bool:
    """*row* is a books connection of the org that somebody finished once.

    A broken one counts: a Tally computer that is off reads ``error`` each
    evening, and the item must not open again. A pairing is saved as
    ``needs_reconnect`` before its program ever ran, so there the row counts
    only with a stored error or with the time of a first poll."""
    from acb_auth.connector_pairing import BC_KIND

    from gateway.connections import mcp, store

    if row.scope != store.SCOPE_ORG:
        return False
    if row.provider == _BOOKS_API:
        return row.status in (store.STATUS_CONNECTED, "error", store.STATUS_NEEDS_RECONNECT)
    if row.kind != "mcp" or row.detail.get("transport") != mcp.LINK_TRANSPORT:
        return False
    kind = str(row.detail.get("connector_kind") or "").strip().lower()
    if kind not in mcp.TALLY_KINDS and kind != BC_KIND:
        return False
    if row.status == store.STATUS_NEEDS_RECONNECT:
        return bool(row.last_error or row.link_first_poll_at)
    return row.status in (store.STATUS_CONNECTED, "error")


def _healthy(row: Any) -> bool:
    return row.status == "connected" or bool(row.link_first_poll_at)


async def _books(org: str, user: Any) -> Fact:
    """The books, from the read model of the one connection registry (D96)."""
    from gateway.routes import integrations_connections as registry

    try:
        rows, unavailable = await registry.build_rows(
            org, user, sources=frozenset({"registry", "mcp"}))
        found = [r for r in rows if _is_books(r)]
    except Exception as exc:  # one fault costs one row, never the list
        _log.warning("setup_company.books_failed", error=type(exc).__name__)
        return _FAILED
    if found:
        return Fact(done=True, attention=not any(_healthy(r) for r in found))
    # A source that did not answer must not read as "not connected".
    return _FAILED if unavailable else Fact()


#: The readers that a row may name in ``Step.reader``.
_READERS: dict[str, Callable[[str, Any], Awaitable[Fact]]] = {"books": _books}


def _sql_of(step: Step) -> str | None:
    """The statement of *step*, or the one of the built step with the same fact."""
    if step.same_as is not None:
        return next(s.done_sql for s in REGISTRY if s.id == step.same_as)
    return step.done_sql


def _fact(row: Any) -> Fact:
    if row is None:
        return Fact()
    got = row._mapping
    return Fact(
        done=int(got["n"] or 0) > 0, done_at=_iso(got["done_at"]),
        attention=bool(got.get("attention")), have=got.get("have"), total=got.get("total"),
        live=got.get("live"),
    )


async def _sql_facts(org: str, member: str, steps: list[Step]) -> tuple[
        dict[str, Fact], dict[str, dict[str, Any]] | None]:
    """The facts of the SQL rows, and the stored choices of the org. The choices
    are None when their read failed.

    Each read has a savepoint, because one error aborts the transaction for the
    rest."""
    facts: dict[str, Fact] = {}
    choices: dict[str, dict[str, Any]] | None = None
    async with tenant_session(org) as db:
        try:
            async with db.begin_nested():
                choices = await setup_org_store.read_items(db)
        except Exception as exc:
            _log.warning("setup_company.choices_failed", error=type(exc).__name__)
        for step in steps:
            sql = _sql_of(step)
            if sql is None:
                continue
            try:
                async with db.begin_nested():
                    facts[step.id] = _fact((await db.execute(text(sql), {"m": member})).first())
            except Exception as exc:  # the class only: a message can hold a value
                _log.warning("setup_company.check_failed", item=step.id, error=type(exc).__name__)
                facts[step.id] = _FAILED
    return facts, choices


async def _facts(org: str, user: Any, steps: list[Step]) -> tuple[
        dict[str, Fact], dict[str, dict[str, Any]] | None]:
    facts, choices = await _sql_facts(org, user.email, steps)
    for step in steps:
        if step.reader is not None:
            facts[step.id] = await _READERS[step.reader](org, user)
    return facts, choices


# ── The answer ──────────────────────────────────────────────────────────────


def _choice(stored: dict[str, Any], item_id: str, now: datetime) -> dict[str, Any]:
    """The part of the answer that an admin chose: a skip, or a snooze that runs."""
    who = {k: stored[k] for k in ("by", "at") if isinstance(stored.get(k), str)}
    skipped_at = _iso(stored.get("skipped_at"))
    if skipped_at is not None:
        return {"status": SKIPPED, "skipped_at": skipped_at, **who}
    end = _snoozes([{item_id: stored.get("snoozed_until")}], now).get(item_id)
    return {"status": OPEN} | ({"snoozed_until": end, **who} if end is not None else {})


def _answer(step: Step, fact: Fact, flow: bool, user: Any,
            choices: dict[str, dict[str, Any]] | None) -> dict[str, Any]:
    may_fix = step.fix_permission is None or user.has_permission(step.fix_permission)
    may_open = step.href_feature is None or user.can_use_feature(step.href_feature)
    out: dict[str, Any] = {
        "id": step.id, "app": step.app, "area": step.area, "unlocks": step.unlocks,
        "needs": list(step.needs), "weight": step.weight, "status": UNKNOWN,
        "done_at": None, "attention": False,
        "fix_permission": step.fix_permission, "can_fix": may_fix,
        "can_snooze": user.has_permission(snooze_permission(step)),
        "href": step.href if may_fix and may_open and flow else None,
    }
    for key in ("have", "total", "live"):
        if getattr(fact, key) is not None:
            out[key] = getattr(fact, key)
    if fact.failed:
        return out
    if fact.done:
        return out | {"status": DONE, "done_at": fact.done_at, "attention": fact.attention}
    if choices is None:  # a skipped item must not read as open
        return out
    return out | _choice(choices.get(step.id, {}), step.id, datetime.now(UTC))


async def company_setup(org: str, user: Any) -> list[dict[str, Any]]:
    """The items of the company list that *user* may see, in registry order.

    *org* and *user* come from the session (R5). The route checks the flag and
    :data:`READ_PERMISSION` first."""
    steps = await _may_see(rows_of(COMPANY), org, user)
    facts, choices = await _facts(org, user, steps)
    out: list[dict[str, Any]] = []
    for step in steps:
        fact = facts[step.id]
        try:
            flow = await _flow_on(step, org)
        except Exception as exc:  # nobody knows if the item may show
            _log.warning("setup_company.flow_failed", item=step.id, error=type(exc).__name__)
            flow, fact = False, fact if fact.done else _FAILED
        else:
            # A read that failed says nothing, so its row stays as ``unknown``.
            if not flow and not fact.done and not fact.failed:
                continue
        out.append(_answer(step, fact, flow, user, choices))
    return out


async def item_shows(org: str, user: Any, step: Step) -> bool:
    """*step* is in the list of *user*, by the rules of :func:`company_setup`."""
    if not await _may_see([step], org, user):
        return False
    if await _flow_on(step, org):
        return True
    fact = (await _facts(org, user, [step]))[0][step.id]
    if fact.failed:  # nobody knows if the item shows, so the route answers 503
        raise RuntimeError("setup_company: the check failed")
    return fact.done


async def choose(org: str, user: Any, step: Step, field: str, value: Any) -> dict[str, Any]:
    """Save one choice for the company, and return the stored item.

    ``skipped`` takes a boolean, and the server writes the time. ``by`` and
    ``at`` name the admin of the last write. It makes no audit event: it changes
    a list of hints, and no data or access of the company (§18.15 e)."""
    now = datetime.now(UTC).isoformat()
    change = ({"skipped_at": now if value else None} if field == "skipped"
              else {"snoozed_until": value})
    async with tenant_session(org) as db:
        stored = await setup_org_store.write_item(
            db, step.id, change | {"by": user.email, "at": now}, user.email)
    _log.info("setup_company.chosen", item=step.id, field=field)
    return {"id": step.id} | {
        k: stored.get(k) for k in ("snoozed_until", "skipped_at", "by", "at")}
