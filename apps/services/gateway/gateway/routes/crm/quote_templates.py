"""CRM · the quote templates of a company (CRX 10j-4, task 7564).

Spec: ``project-docs/specs/crm_complete.md`` §16, "The slices of 10j".

    GET    /crm/quote-templates                  the templates of the company
    GET    /crm/quote-templates/{template_id}    the words and the lines of one (an admin)
    POST   /crm/quote-templates                  save a quote as a template (an admin)
    PATCH  /crm/quote-templates/{template_id}    rename it, or save a quote over it (an admin)
    DELETE /crm/quote-templates/{template_id}    delete it (an admin)

``POST /crm/deals/{deal_id}/quotes`` of ``quotes.py`` with ``template_id`` makes a quote from
one, for each member. It calls :func:`start`.

**The gates.** The CRM router, then ``flags.require_crm_quotes`` (404), then
``admin:access:manage`` for a write (403). In a Mirror CRM a create and a change are 409
``mirror_mode_quote``. The list and the delete work in each mode, because a template can
hold the name of a person.

**A template holds no price.** It has the products, the quantities, the discounts, the words,
the days and the own words of a quote. It has no price, tax rate, HSN code, unit, currency or
address. The server reads the lines from the stored quote, so a body with a line is 422. A
quote from a template goes through ``quotes._fill``, the one path that reads a price, and it
gets the prices of that day.

**The days.** A template holds 0 to 365 days from the date of the quote to its last day. A quote
with no last day, or with a later one, gives a template with no days. A quote from that one has the
usual days of the company. The answer has ``validity_days`` null, so the screen can say it.

**No link.** A quote does not name its template. So a change or a delete of a template changes
no quote.

**A product that is gone** is 409 ``template_product_gone`` with the id, the SKU and the name of
each one. A member who accepts that sends these ids in ``without_gone``. An id that is not in
that list is 409 again, so no product ever goes with no word. An id of a product that is there
changes nothing.

**A discount above 10%** is 422 ``template_discount``. A member could not save a quote from it.

**Two admins.** A change carries the ``updated_at`` that the admin read, and the second one is
409 ``template_changed``. One lock for each company holds the names and the limit.

**Tenancy (R5).** The org is the bound session, never a key of the request, and FORCE RLS holds
the table (migration 943). The start over keeps the templates (``core.RESET_KEEPS``).

Fence: ``tests/unit/test_crm_quote_templates_r8.py`` (R8).
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from acb_auth import UserContext, get_current_user, require_permission
from acb_common import get_logger
from fastapi import Depends, HTTPException, Request, Response
from gateway.document_details import MAX_VALIDITY_DAYS
from gateway.routes.crm import change_log, flags, prices, quote_money, quotes
from gateway.routes.crm.access import ADMIN_PERMISSION
from gateway.routes.crm.change_log import Change, log_change, quoted
from gateway.routes.crm.core import (
    CRM_QUOTES,
    _tenant_session,
    actor,
    assert_writable,
    current_tenant,
    from_jsonb,
    router,
    wire,
)
from gateway.routes.crm.import_plan import fold
from gateway.routes.crm.own_modules import _clean, _plain
from gateway.routes.crm.products import _refused
from pydantic import AwareDatetime, BaseModel, ConfigDict, StrictStr, ValidationError
from sqlalchemy import text

_log = get_logger("gateway.crm.quote_templates")

#: The area of the Change history.
AREA = "quote_template"
NAME_MAX = 80
#: The letters of a SKU and a name that a template keeps. They only name a product that is gone, and
#: a product can have 2,000. So 100 lines always fit the CHECK of the table.
LABEL_MAX = 200
#: The most templates of one company.
MAX_TEMPLATES = 50

_GATES = [Depends(flags.require_crm_quotes)]
_ADMIN = [*_GATES, require_permission(ADMIN_PERMISSION)]

GONE_TEXT = "This template was deleted. Read the list again."
CHANGED_TEXT = "Somebody changed this template a moment ago. Read the list again."
NAME_TEXT = (f"A template has a name of 1 to {NAME_MAX} characters, with at least one letter or "
             "digit.")
UNREAD_TEXT = ("This template cannot be read now. Try again in a moment. If that does not help, an "
               "admin saves the template again.")
EMPTY_TEXT = "This quote has no products. Add one and save, then save it as a template."
DISCOUNT_TEXT = ("A discount above 10% cannot go into a template, because a member could not "
                 "save a quote from it. Lower it in the quote first.")

_MINE = "organization_id = CAST(:org AS uuid)"
_COUNTS = (
    "(SELECT count(*) FROM jsonb_array_elements(t.lines) x WHERE x->>'kind' = 'item') AS items, "
    "(SELECT count(*) FROM jsonb_array_elements(t.lines) x WHERE x->>'kind' = 'item' "
    "AND (x->>'optional')::boolean) AS optional")
_FIELDS = f"t.id, t.name, t.validity_days, t.updated_at, {_COUNTS}"
_LIST_SQL = f"SELECT {_FIELDS} FROM crm_quote_templates t WHERE {_MINE} ORDER BY t.name_fold"
_INSERT_SQL = (
    "INSERT INTO crm_quote_templates AS t (organization_id, name, name_fold, validity_days, terms, "
    "lines, created_by, updated_by) VALUES (CAST(:org AS uuid), :name, :fold, "
    "CAST(:days AS int), CAST(:terms AS jsonb), CAST(:lines AS jsonb), :who, :who) "
    f"RETURNING {_FIELDS}")
#: The new time is always later than the old one, so a stale change never agrees.
_TOUCH = ("updated_by = :who, updated_at = GREATEST(clock_timestamp(), "
          "t.updated_at + interval '1 microsecond')")
_ONE = f"{_MINE} AND t.id = CAST(:id AS uuid)"
_RENAME_SQL = (f"UPDATE crm_quote_templates t SET name = :name, name_fold = :fold, {_TOUCH} "
               f"WHERE {_ONE} RETURNING {_FIELDS}")
_REPLACE_SQL = (
    "UPDATE crm_quote_templates t SET name = :name, name_fold = :fold, "
    "validity_days = CAST(:days AS int), terms = CAST(:terms AS jsonb), "
    f"lines = CAST(:lines AS jsonb), {_TOUCH} WHERE {_ONE} RETURNING {_FIELDS}")


# ── The bodies ──────────────────────────────────────────────────────────────


class FromQuote(BaseModel):
    """The quote whose lines go into a template, and the ``updated_at`` that the admin saw."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    updated_at: AwareDatetime


class TemplateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: StrictStr
    quote: FromQuote


class TemplatePatch(BaseModel):
    """A new name, or a quote that replaces the whole content, or both."""

    model_config = ConfigDict(extra="forbid")

    updated_at: AwareDatetime
    name: StrictStr | None = None
    quote: FromQuote | None = None


# ── The store ───────────────────────────────────────────────────────────────


def _out(row: Any) -> dict[str, Any]:
    return {"id": str(row.id), "name": row.name, "item_count": row.items,
            "optional_count": row.optional, "validity_days": row.validity_days,
            "updated_at": wire(row.updated_at)}


def _gone() -> HTTPException:
    return _refused(404, "template_not_found", GONE_TEXT)


def _checked_name(raw: str) -> str:
    name = _clean(raw)
    if not _plain(name, NAME_MAX):
        raise _refused(422, "template_name", NAME_TEXT, "name")
    return name


async def _hold(db: Any) -> None:
    """One admin of a company at a time, so two names never meet and the limit holds."""
    await db.execute(text(quotes._LOCK_SQL), {"key": f"crm_quote_templates:{quotes._org()}"})


async def _free_name(db: Any, name: str, *, but: str | None = None) -> None:
    """Refuse a name that another template has. The caller holds :func:`_hold`."""
    if (await db.execute(text(
            f"SELECT 1 FROM crm_quote_templates t WHERE {_MINE} AND t.name_fold = :fold "
            "AND t.id IS DISTINCT FROM CAST(:but AS uuid)"),
            {"org": quotes._org(), "fold": fold(name), "but": but})).first() is not None:
        raise _refused(409, "template_name_taken",
                       f"You have a template called {quoted(name)} already.", "name")


def _label(value: str | None) -> str | None:
    return None if value is None else value[:LABEL_MAX]


async def _content(db: Any, said: FromQuote) -> dict[str, Any]:
    """The content of a template from a stored quote: its lines, its days and its own words.
    A downloaded quote and a replaced one work too, because nothing changes the quote."""
    row = await quotes._open(db, str(said.id))
    if row.updated_at != said.updated_at:
        raise _refused(409, "quote_changed", quotes.CHANGED_TEXT)
    lines = quotes._stored(row)
    if not any(x.kind == "item" for x in lines):
        raise _refused(422, "template_empty", EMPTY_TEXT)
    for n, x in enumerate(lines):
        if x.discount_bp > quotes.FREE_DISCOUNT_BP:
            raise _refused(422, "template_discount", DISCOUNT_TEXT, f"lines.{n}.discount_bp")
    days = None if row.valid_until is None else (row.valid_until - row.quote_date).days
    return {
        "days": days if days is not None and days <= MAX_VALIDITY_DAYS else None,
        "terms": quotes._terms_json(quotes._terms_of(row)),
        # ⚠️ Name each key. A price, a rate or a unit never comes in.
        "lines": json.dumps([
            {"kind": x.kind, "product_id": x.product_id, "sku": _label(x.sku),
             "name": _label(x.name), "qty": quote_money.qty_text(x.qty or 0), "discount_bp": x.discount_bp,
             "optional": x.optional} if x.kind == "item" else {"kind": x.kind, "text": x.text}
            for x in lines], ensure_ascii=False)}


async def _one(db: Any, template_id: str) -> Any:
    """The template, held to the end of the transaction. 404 when it is not there."""
    found = quotes._uuid(template_id)
    row = None if found is None else (await db.execute(text(
        f"SELECT {_FIELDS} FROM crm_quote_templates t WHERE {_ONE} FOR UPDATE OF t"),
        {"org": quotes._org(), "id": found})).first()
    if row is None:
        raise _gone()
    return row


async def _note(db: Any, user: UserContext, action: str, said: str, row: Any, **more: Any) -> None:
    """The row of the Change history. ⚠️ It holds the name and the counts, and no text of a
    line or of the terms. No Undo reverses it."""
    await log_change(db, user, Change(AREA, action, said, change_log.TEAM, str(row.id),
                                      reversible=False, **more))


def _seen(row: Any) -> dict[str, Any]:
    return {"name": row.name, "products": row.items}


change_log.gated(AREA, flags.quotes_allowed)


# ── The routes ──────────────────────────────────────────────────────────────


@router.get("/quote-templates", dependencies=_GATES)
async def list_templates(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """The templates of the company by name, with their counts and no line."""
    async with _tenant_session() as db:
        rows = (await db.execute(text(_LIST_SQL), {"org": quotes._org()})).fetchall()
    return {"templates": [_out(r) for r in rows],
            "can_edit": bool(user.has_permission(ADMIN_PERMISSION))}


@router.get("/quote-templates/{template_id}", dependencies=_ADMIN)
async def read_template(template_id: str) -> dict[str, Any]:
    """One template with its lines and its own words, as it is stored. An admin looks for the name
    of a customer here. A Mirror CRM reads it too."""
    found = quotes._uuid(template_id)
    async with _tenant_session() as db:
        row = None if found is None else (await db.execute(text(
            f"SELECT {_FIELDS}, t.terms, t.lines FROM crm_quote_templates t WHERE {_ONE}"),
            {"org": quotes._org(), "id": found})).first()
    if row is None:
        raise _gone()
    return {**_out(row), "terms": quotes._terms_of(row), "lines": from_jsonb(row.lines) or []}


@router.post("/quote-templates", status_code=201, dependencies=_ADMIN)
async def make_template(
    request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Save a quote as a new template."""
    body = await prices._read_body(request, TemplateIn)
    name = _checked_name(body.name)
    async with _tenant_session() as db:
        await assert_writable(db, current_tenant(), CRM_QUOTES, creating=True)
        content = await _content(db, body.quote)
        await _hold(db)
        await _free_name(db, name)
        args = {"org": quotes._org()}
        if (await db.execute(text(f"SELECT count(*) FROM crm_quote_templates WHERE {_MINE}"),
                             args)).scalar() >= MAX_TEMPLATES:
            raise _refused(409, "too_many_templates", (
                f"Your company has {MAX_TEMPLATES} templates, which is the most. Delete one first."))
        row = (await db.execute(text(_INSERT_SQL), {
            **args, **content, "name": name, "fold": fold(name),
            "who": actor(user).lower()})).first()
        await _note(db, user, change_log.CREATE, f"Made the quote template {quoted(name)}", row,
                    after=_seen(row))
    _log.info("crm.quote_templates.created", template_id=str(row.id), lines=row.items)
    return _out(row)


@router.patch("/quote-templates/{template_id}", dependencies=_ADMIN)
async def change_template(
    template_id: str, request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Rename a template, or save a quote over it. No quote from it changes."""
    body = await prices._read_body(request, TemplatePatch)
    name = None if body.name is None else _checked_name(body.name)
    async with _tenant_session() as db:
        await assert_writable(db, current_tenant(), CRM_QUOTES)
        content = None if body.quote is None else await _content(db, body.quote)
        await _hold(db)
        old = await _one(db, template_id)
        if old.updated_at != body.updated_at:
            raise _refused(409, "template_changed", CHANGED_TEXT)
        name = old.name if name is None else name
        if content is None and name == old.name:
            return _out(old)
        await _free_name(db, name, but=str(old.id))
        row = (await db.execute(text(_RENAME_SQL if content is None else _REPLACE_SQL), {
            "org": quotes._org(), "id": str(old.id), **(content or {}), "name": name,
            "fold": fold(name), "who": actor(user).lower()})).first()
        said = (f"Renamed the quote template {quoted(old.name)} to {quoted(name)}"
                if content is None else f"Saved a quote over the quote template {quoted(name)}")
        await _note(db, user, change_log.CHANGE, said, row, before=_seen(old), after=_seen(row))
    _log.info("crm.quote_templates.changed", template_id=str(row.id), lines=row.items)
    return _out(row)


@router.delete("/quote-templates/{template_id}", status_code=204, dependencies=_ADMIN)
async def delete_template(
    template_id: str, user: UserContext = Depends(get_current_user),
) -> Response:
    """Delete a template. Each quote from it stays. It has no Undo, so the screen asks first.

    It runs in each mode, because a template can hold the name of a person, and an admin
    must be able to remove it."""
    async with _tenant_session() as db:
        await _hold(db)
        old = await _one(db, template_id)
        await db.execute(text(f"DELETE FROM crm_quote_templates t WHERE {_ONE}"),
                         {"org": quotes._org(), "id": str(old.id)})
        await _note(db, user, change_log.DELETE,
                    f"Deleted the quote template {quoted(old.name)}", old, before=_seen(old))
    _log.info("crm.quote_templates.deleted", template_id=str(old.id))
    return Response(status_code=204)


# ── A quote from a template ─────────────────────────────────────────────────


@dataclass(frozen=True)
class Start:
    """What a new quote takes from a template. ``labels`` holds the SKU and the name of each
    line, for the words on a product that is gone."""

    lines: list[quotes.LineIn]
    labels: list[dict[str, Any]]
    validity_days: int | None
    terms: dict[str, str]

    def until(self, day: date) -> date | None:
        """The last day of a quote of *day*. None when the template has no days."""
        try:
            return None if self.validity_days is None else day + timedelta(days=self.validity_days)
        except OverflowError:
            return None

    def without(self, gone: Sequence[int], accepted: Sequence[uuid.UUID]) -> None:
        """Refuse the lines *gone*, whose products are not in the CRM, unless the member
        *accepted* each one by its id."""
        known = {str(x) for x in accepted}
        left = list({self.labels[n]["product_id"]: self.labels[n] for n in gone
                     if self.labels[n]["product_id"] not in known}.values())
        if left:
            names = ", ".join(quoted(x["name"]) for x in left[:5])
            more = f" and {len(left) - 5} more" if len(left) > 5 else ""
            raise HTTPException(status_code=409, detail={
                "code": "template_product_gone", "field": "without_gone", "products": left,
                "message": f"Your CRM does not have these products now: {names}{more}. Make the "
                           "quote without them, or pick another template."})


async def start(db: Any, template_id: uuid.UUID) -> Start:
    """The content of a template as the lines of a new quote, with no price. A key of a newer
    release is 409 ``template_unreadable``: a line that loses a part must never go out."""
    row = (await db.execute(text(
        f"SELECT t.validity_days, t.terms, t.lines FROM crm_quote_templates t WHERE {_ONE}"),
        {"org": quotes._org(), "id": str(template_id)})).first()
    if row is None:
        raise _gone()
    held = from_jsonb(row.lines) or []
    try:
        lines = [quotes.LineIn(**{k: v for k, v in x.items() if k not in ("sku", "name")})
                 for x in held]
    except ValidationError as exc:
        _log.warning("crm.quote_templates.unreadable", template_id=str(template_id))
        raise _refused(409, "template_unreadable", UNREAD_TEXT) from exc
    return Start(
        lines=lines,
        labels=[{k: x.get(k) for k in ("product_id", "sku", "name")} for x in held],
        validity_days=row.validity_days, terms=quotes._terms_of(row))


__all__ = ["AREA", "Start", "start"]
