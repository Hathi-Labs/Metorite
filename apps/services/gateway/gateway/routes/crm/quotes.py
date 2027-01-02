"""CRM · the quotes of a deal (CRX 10g-1, task 7089). The store and the routes.

Spec: ``project-docs/specs/crm_complete.md`` §16 10g.

    GET    /crm/deals/{deal_id}/quotes    the quotes of one deal, the newest first
    POST   /crm/deals/{deal_id}/quotes    make a quote (201). The same key again: 200
    GET    /crm/quotes/{quote_id}         one quote, with its lines and its sums
    PUT    /crm/quotes/{quote_id}         save the whole quote
    DELETE /crm/quotes/{quote_id}         delete one quote
    POST   /crm/quotes/{quote_id}/pdf     the quote as a PDF marked DRAFT (10g-3)
    POST   /crm/quotes/{quote_id}/next    the next version of the quote (10g-5)
    POST   /crm/quotes/{quote_id}/copy    its lines as a new quote of another deal (10g-5)

**The gates.** The CRM router runs the kill switch (404), ``feature:crm`` (403) and
the access rule (403). Then ``flags.require_crm_quotes`` gives 404 to an org off
``CRM_QUOTES_ORGS``, before the body is read. Each member who passes may make a
quote, because a deal has no finer right.

**The deal comes first.** A quote belongs to one deal, by its id. Each read and
write loads that deal under RLS, so a deal of another org, a deal in the Recycle
bin and a deal that is gone each give 404. The quotes stay while the deal is in the
bin, and a restore brings them back. ⚠️ ``crm_quotes.deal_id`` has no foreign key,
so each path that removes a deal for good calls :func:`forget`, beside
``tags.forget``.

**The server owns each number.** The body holds a product, a quantity and a
discount. A price, a tax or a total in the body is 422. The server copies the price
of today into a line when the line comes in, and a save keeps it. Only
``use_today_price`` reads it again. ``quote_money.py`` works out each sum, and no sum
is stored. A line with no price gives no subtotal, and never 0.

**A discount above 10%** saves only for a holder of ``admin:access:manage`` (422
``discount_needs_approval``). The check reads the whole body, so another member
cannot save a quote that keeps such a line.

**A look before the write** (CRX 10g-4). The create with ``dry_run`` answers the draft
that the same body would make now, and writes no quote. Its ``seen`` names the deal,
the days, the two addresses, the own words, each line and each sum of that draft. The create then carries ``seen``, and a
draft that is not the same in the transaction of the write is 409 ``quote_not_as_shown``.
So a member who approved a card never gets other money. The body holds no price for it.

**An optional line** (10j-1, task 7561). A product line with ``optional`` shows apart, and it
is in no subtotal, no tax, no place of supply and no total. :func:`_sums` is the one place
for the sums. It still has its own price and amount. The 10% rule, the size of a sum
and the count of lines hold for it too, so a later choice never makes a quote that no one
can save. A save with no ``optional`` key keeps the stored mark, because an older screen
does not know it.

**A quote from a template** (10j-4, task 7564). The create with ``template_id`` takes the lines,
the days and the own words of a template of ``quote_templates.py``. :func:`_fill` gives each
line the price of today, as for a line of the body. A quote keeps no link to its template.

**The own words of a quote** (10j-3, task 7563). ``terms`` holds the payment terms, the delivery
terms and the warranty of one quote. An empty one prints the words of the company details.
Only an admin changes them (422 ``terms_need_admin``), and a save with no ``terms`` key, or with
the same words, passes for each member. The next version keeps them. ⚠️ A copy goes to another
customer, so it starts with the words of the company. A quote has no field for a bank detail.

**Two saves.** A save carries the ``updated_at`` that the member read. The row lock
puts two saves in turn, and the second one is 409 ``quote_changed``.

**A download ends the changes** (10g-3, task 7296). The first PDF sets ``issued_at``. From
then on a save and a delete are 409 ``quote_issued``, so a printed page never differs from
its quote, and a printed version never gives its number again. :func:`quote_pdf` lays
the page out with no lock. Then it locks the quote, checks that nobody changed it, commits,
and only then sends the first byte.

**The tax** (10g-6c, task 7509). Behind ``CRM_QUOTE_TAX_ORGS`` each write keeps the state that
sells and the place of supply, and ``quote_tax.py`` works the sum out from them. So a later
change of the GST settings changes no quote, and its download is then 409
``quote_tax_changed``. A first download off the flag is the same 409. ⚠️ The two states count only while ``tax_at`` is ``updated_at``.

**When a version is read-only** (10g-5, task 7298). A version is read-only when somebody
downloaded it (``issued_at``), or when a newer version takes its place (``replaces_id`` of
that one). :func:`_still_draft` is the one check. A save and a delete are then 409, and so
is a first download of a replaced version. A quote has at most one next version. The
delete of a next version that nobody downloaded gives the old one its place back.

**The next version and a copy ask about the prices.** With ``dry_run`` the server reads the
old quote and the catalog of today, and answers both drafts: ``old`` keeps what the old
quote says, and ``new`` takes what the catalog says. ``seen`` is the hash of the two. When a
line differs, the write names ``seen`` and ``prices``, and other drafts at that moment are 409
``quote_not_as_shown``. No body holds a price. An old price that stays keeps an earlier
``price_day``, so :func:`quote_out` marks it ``old_price``. A copy to a deal in another
currency is 409 ``copy_other_currency``, because no price is ever converted.

**A Mirror org** makes no quote: ``core.assert_writable`` gives 409
``mirror_mode_quote``. A read works in each mode.

**Tenancy (R5).** The org is the bound session, and the member is ``user.email``. No
key of the request names either.

Fences: ``tests/unit/test_crm_quotes_r8.py`` (R8), ``test_crm_quote_pdf_r8.py`` (R8) and
``tests/unit/test_crm_quote_money.py``.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections.abc import AsyncIterator, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, timedelta
from decimal import Decimal
from typing import Annotated, Any, Literal

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from fastapi import Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from gateway import pdf_render
from gateway.document_details import (
    CHARGE_GST,
    SHOW,
    DetailsCorrupt,
    FieldSpec,
    SellerGone,
    clean_field,
    details_allowed,
    printable_details,
    usual_validity_days,
)
from gateway.file_headers import type_guard
from gateway.routes.crm import (
    flags,
    price_lists,
    prices,
    product_pictures,
    quote_document,
    quote_money,
    quote_tax,
)
from gateway.routes.crm.access import ADMIN_PERMISSION
from gateway.routes.crm.core import (
    CRM_QUOTES,
    DEALS,
    QUOTE_HAS_DEAL,
    _tenant_session,
    actor,
    assert_writable,
    current_tenant,
    from_jsonb,
    load_row,
    require_row,
    router,
    wire,
)
from gateway.routes.crm.products import _REFUSALS, _refused, _viewer, product_out
from gateway.studio.record_document import LogoType, org_logo
from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
)
from pydantic_core import PydanticCustomError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

_log = get_logger("gateway.crm.quotes")

_GATES = [Depends(flags.require_crm_quotes)]

#: The most lines of a quote, the most quotes of a deal that nobody downloaded, and the
#: most quotes of a deal. No route deletes a downloaded one, so it does not use up the 50.
MAX_LINES = 100
MAX_QUOTES = 50
MAX_ALL_QUOTES = 200
#: The most keys of one object of a body. The widest legal one has 8.
MAX_KEYS = 30
#: The largest JSON body, in bytes. 100 long notes in an Indian script fit.
MAX_BODY_BYTES = 512 * 1024
#: The largest discount that each member may give, in basis points: 10%.
FREE_DISCOUNT_BP = 1_000

#: The fields of an address. ``document_details`` holds the rules of each.
_PARTY: dict[str, FieldSpec] = {
    "name": FieldSpec("name", "Name", 200),
    "address": FieldSpec("address", "Address", 500, lines=True),
    "state_code": FieldSpec("state", "State", 2),
    "pin": FieldSpec("pin", "PIN code", 12),
    "gstin": FieldSpec("gstin", "GSTIN", 15),
}
_WORDS: dict[str, FieldSpec] = {
    "section": FieldSpec("text", "Section", 200),
    "note": FieldSpec("text", "Note", 1000, lines=True),
}

#: The own words of a quote, with the rules of the same words of the company.
_TERMS: dict[str, FieldSpec] = {
    key: FieldSpec(key, label, 1000, lines=True) for key, label in (
        ("payment_terms", "Payment terms"), ("delivery_terms", "Delivery terms"),
        ("warranty", "Warranty"))}

_DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)

NO_QUOTE_TEXT = "This quote is not in your CRM."
CHANGED_TEXT = "Somebody changed this quote a moment ago. Read it again."
UNSEEN_TEXT = ("This quote changed after you opened it. Nothing was downloaded. Look at the new "
               "version, then download it.")
NOT_SHOWN_TEXT = ("A price, a detail, a day, the tax or the deal changed after this quote was shown. "
                  "Look at the new numbers first.")
DAYS_TEXT = "A quote ends on its own date or later."
QTY_TEXT = "A quantity is a number above 0 with at most three decimals, as 3 or 2.335."
DISCOUNT_TEXT = "A discount above 10% needs an admin. Ask one to save this quote."
TERMS_TEXT = ("Only an admin changes the terms of a quote. Ask one to save this quote, or leave "
              "the terms as they are.")
TAX_MOVED_TEXT = ("The GST settings changed after the last save of this quote. "
                  "Save the quote again, and check the tax. Then download it.")
TAX_FIXED_TEXT = ("The GST settings of the company changed after this version was made, and this "
                  "version does not change. Make the next version, or open the newest one.")
NO_TODAY_TEXT = ("This product has no price today in the currency of the quote. "
                 "Add one in Products.")
NO_QTY_PRICE_TEXT = ("This product has no price today for this quantity. Keep the old quantity, or "
                     "add a price in Products.")
LINE_GONE_TEXT = "This line is not in the quote now. Read the quote again."
LINE_FIXED_TEXT = "A line keeps its kind and its product. Remove it, and add a new line."
TOO_MUCH_TEXT = "This sum is too large for a quote."
ISSUED_TEXT = ("This quote was downloaded, so it does not change now. "
               "Make the next version for a change.")
NEEDS_PRICE_TEXT = ("A product in this quote has no price. Add one in Products, use today's "
                    "price on that line, and save. Then download the quote.")
SAME_DEAL_TEXT = "This is the deal of the quote. Pick another deal, or make the next version."
TODAY_TEXT = "The date of your computer is not right. Set it, then try again."
OLD_DISCOUNT_TEXT = ("This quote has a discount above 10%, so an admin makes the new one. "
                     "Ask an admin of the CRM.")
EMPTY_TEXT = "This quote has no products. Add one and save, then download the quote."
ALL_OPTIONAL_TEXT = ("Each product in this quote is optional, so it has no total. Add one product to "
                     "the quote and save, then download it.")
DETAILS_OFF_TEXT = ("Your organization does not have the company details yet, and a quote needs "
                    "them. So no quote can be downloaded now.")
NO_COMPANY_TEXT = ("The company details have no legal name, and a quote needs it. An admin adds "
                   "it in Settings, Organization, Company details.")
DETAILS_UNREAD_TEXT = "We could not read your company details. Nothing was downloaded. Try again."
PICTURES_TEXT = "We could not read the pictures of your products. Nothing was downloaded. Try again."
#: The form opens, and an admin can repair it there.
SELLER_GONE_TEXT = ("The GSTIN that sells has no address in your company details. Nothing was "
                    "downloaded. An admin corrects it in Settings, Organization, Company details.")
#: The form does not open for these, and a second try gives the same answer.
DETAILS_CORRUPT_TEXT = ("This version of the app cannot read your company details. Nothing was "
                        "downloaded. Contact support.")


# ── The bodies ──────────────────────────────────────────────────────────────


def _iso_day(raw: Any) -> Any:
    """Only the text of a day, as 2027-03-10. Pydantic alone reads a number, and a text
    of digits, as seconds since 1970."""
    if isinstance(raw, date) or (isinstance(raw, str) and _DAY_RE.fullmatch(raw)):
        return raw
    raise PydanticCustomError("date_text", "Write the day as 2027-03-10.")


Day = Annotated[date, BeforeValidator(_iso_day)]


class PartyIn(BaseModel):
    """The invoice address or the delivery address. Each field may be empty."""

    model_config = ConfigDict(extra="forbid")

    name: StrictStr = ""
    address: StrictStr = ""
    state_code: StrictStr = ""
    pin: StrictStr = ""
    gstin: StrictStr = ""


class TermsIn(BaseModel):
    """The own words of a quote. A body names each of the three, so a forgotten one is a 422
    and wipes nothing. An empty text takes the words of the company."""

    model_config = ConfigDict(extra="forbid")

    payment_terms: StrictStr
    delivery_terms: StrictStr
    warranty: StrictStr


class LineIn(BaseModel):
    """One line. It has no key for a price, a tax or a sum, so each is a 422.

    ``id`` names a line that the quote has: it keeps its product and its price.
    With no ``id`` the line is new, and an item gets the price of today.
    ``use_today_price`` also takes the name, the SKU, the HSN code, the GST rate and the
    unit of today. With no ``optional``, a line that the quote has keeps its mark, and a
    new one counts."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID | None = None
    kind: Literal["item", "section", "note"]
    product_id: uuid.UUID | None = None
    qty: StrictStr | StrictInt | None = None
    discount_bp: StrictInt = Field(default=0, ge=0, le=quote_money.DISCOUNT_WHOLE)
    text: StrictStr | None = None
    use_today_price: bool = False
    optional: StrictBool | None = None


class QuoteIn(BaseModel):
    """The body of a new quote. ``idem_key`` is a new id for each press of "Make a
    quote". With no ``quote_date``, the quote is of today. With no key ``valid_until``,
    the server fills it (:func:`_usual_end`). An explicit null stays null.

    ``dry_run`` answers the draft of this body and writes no quote. ``seen`` is the
    answer of that look, and the create is 409 when the draft is another one now.

    ``template_id`` takes the lines, the days and the own words of a template (10j-4), so
    ``lines`` must be empty. ``without_gone`` names the products of it that are gone and that
    the member goes without."""

    model_config = ConfigDict(extra="forbid")

    idem_key: uuid.UUID
    currency: StrictStr
    quote_date: Day | None = None
    valid_until: Day | None = None
    bill_to: PartyIn = Field(default_factory=PartyIn)
    ship_to: PartyIn = Field(default_factory=PartyIn)
    lines: list[LineIn] = Field(default_factory=list)
    dry_run: StrictBool = False
    seen: StrictStr | None = Field(default=None, max_length=64)
    template_id: uuid.UUID | None = None
    without_gone: list[uuid.UUID] = Field(default_factory=list, max_length=MAX_LINES)


class QuoteSave(BaseModel):
    """The body of a save: the whole quote. A client that forgets a key is a 422 and wipes
    nothing. The currency never changes. ``tax_off`` turns the tax sum off (CRX 10g-6c).
    A client of before does not know it, so a body without it keeps the stored answer.
    The same holds for ``terms`` (CRX 10j-3), and a null keeps them too."""

    model_config = ConfigDict(extra="forbid")

    updated_at: AwareDatetime
    quote_date: Day
    valid_until: Day | None
    bill_to: PartyIn
    ship_to: PartyIn
    lines: list[LineIn]
    tax_off: StrictBool | None = None
    terms: TermsIn | None = None


class QuoteDownload(BaseModel):
    """The body of a download: the ``updated_at`` of the quote that the member sees."""

    model_config = ConfigDict(extra="forbid")

    updated_at: AwareDatetime


class NextIn(BaseModel):
    """The body of the next version of a quote. ``today`` is the local day of the member.

    ``dry_run`` answers the two drafts and writes nothing. ``seen`` is their hash, and
    ``prices`` is the answer of the member: ``old`` or ``new``. Both are needed when a line of
    the old quote differs from the catalog, or its last day is past. No key holds a price."""

    model_config = ConfigDict(extra="forbid")

    idem_key: uuid.UUID
    today: Day
    prices: Literal["old", "new"] | None = None
    dry_run: StrictBool = False
    seen: StrictStr | None = Field(default=None, max_length=64)


class CopyIn(NextIn):
    """The body of a copy: the same, and the deal that gets the new quote."""

    deal_id: StrictStr = Field(max_length=100)


# ── The checks, with no session ─────────────────────────────────────────────


def _check_shape(doc: Any) -> None:
    """Refuse a body that is too wide, before the model reads it. The model makes one
    error for each bad line and for each unknown key, so a body of 512 KB could hold
    the event loop for seconds and give an answer of many megabytes."""
    if not isinstance(doc, dict):
        return
    lines = doc.get("lines")
    held = lines if isinstance(lines, list) else []
    if len(held) > MAX_LINES:
        raise _refused(422, "too_many_lines", f"A quote has at most {MAX_LINES} lines.", "lines")
    for at, part in (((), doc), (("bill_to",), doc.get("bill_to")),
                     (("ship_to",), doc.get("ship_to")), (("terms",), doc.get("terms")),
                     *((("lines", n), x) for n, x in enumerate(held))):
        if isinstance(part, dict) and len(part) > MAX_KEYS:
            raise RequestValidationError([{
                "type": "too_many_keys", "loc": at,
                "msg": f"An object of a quote has at most {MAX_KEYS} keys."}])


@dataclass(frozen=True)
class _Line:
    """One line as the table holds it. ``qty`` is thousandths. A read for the sums only
    leaves out ``id`` and each other key with a default."""

    kind: str
    id: str = ""
    product_id: str | None = None
    sku: str | None = None
    name: str | None = None
    hsn_sac: str | None = None
    unit: str | None = None
    text: str | None = None
    qty: int | None = None
    price_minor: int | None = None
    price_id: str | None = None
    price_day: str | None = None
    discount_bp: int = 0
    gst_bp: int | None = None
    optional: bool = False
    #: The list that gave the price, and the range of quantities, in thousandths, in which the
    #: price holds (10k-2). With no range, each quantity keeps the price.
    price_list_id: str | None = None
    price_list: str | None = None
    price_from_qty: int | None = None
    price_to_qty: int | None = None

    def outside(self, qty: int | None) -> bool:
        """True when the price of this line does not hold for *qty*."""
        return (qty is not None and self.price_from_qty is not None
                and (qty < self.price_from_qty
                     or (self.price_to_qty is not None and qty >= self.price_to_qty)))

    def item(self) -> quote_money.Item:
        assert self.qty is not None
        return quote_money.Item(self.price_minor, self.qty, self.discount_bp)


def _party(raw: PartyIn, path: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, spec in _PARTY.items():
        out[key], words = clean_field(spec, getattr(raw, key))
        if words is not None:
            raise _refused(422, "address_invalid", words, f"{path}.{key}")
    return out


def _terms_of(row: Any) -> dict[str, str]:
    """The own words of a stored quote, each key with a text."""
    held = from_jsonb(row.terms) or {}
    return {key: held.get(key, "") for key in _TERMS}


def _terms_to_store(raw: TermsIn | None, held: dict[str, str], *, admin: bool) -> dict[str, str]:
    """The words of a save. The words that the quote *held* pass for each member, also when a
    rule of a text changed since then. Another word needs an admin."""
    if raw is None:
        return held
    out: dict[str, str] = {}
    for key, spec in _TERMS.items():
        said = getattr(raw, key)
        out[key], words = (said, None) if said == held[key] else clean_field(spec, said)
        if words is not None:
            raise _refused(422, "terms_invalid", words, f"terms.{key}")
        if out[key] != held[key] and not admin:
            raise _refused(422, "terms_need_admin", TERMS_TEXT, f"terms.{key}")
    return out


def _terms_json(terms: Mapping[str, str]) -> str | None:
    """The stored value. With no own word it is NULL."""
    return json.dumps(dict(terms), ensure_ascii=False) if any(terms.values()) else None


def _check_days(quote_date: date, valid_until: date | None) -> None:
    if valid_until is not None and valid_until < quote_date:
        raise _refused(422, "quote_days", DAYS_TEXT, "valid_until")


async def _usual_end(db: Any, day: date) -> date | None:
    """The day that a new quote of *day* ends: *day* plus the usual validity of the
    company details (OI-6a). The days themselves stay in the details, because a member who
    is not an admin may not read them. None off ``ORG_DOCUMENT_DETAILS_ORGS``, with no
    validity set, and for each fault, so the details never block a quote."""
    if not details_allowed(_org()):
        return None
    days = await usual_validity_days(db)
    try:
        return None if days is None else day + timedelta(days=days)
    except OverflowError:
        return None


def _checked_line(line: LineIn, at: str, *, admin: bool) -> _Line:
    """The part of *line* that the body owns. The product and the price come later."""
    ident = str(line.id) if line.id else str(uuid.uuid4())
    if line.kind != "item":
        if (line.product_id is not None or line.qty is not None or line.discount_bp
                or line.use_today_price or line.optional):
            raise _refused(422, "line_words_only", "A section or a note has only text.", at)
        said, words = clean_field(_WORDS[line.kind], line.text or "")
        if words is None and not said:
            words = "Write the text of this line."
        if words is not None:
            raise _refused(422, "line_text", words, f"{at}.text")
        return _Line(line.kind, ident, text=said)
    if line.text is not None:
        raise _refused(422, "line_item_text", "A product line has no text. Add a note.",
                       f"{at}.text")
    qty = quote_money.qty_parts(line.qty)
    if qty is None:
        raise _refused(422, "qty_invalid", QTY_TEXT, f"{at}.qty")
    if line.discount_bp > FREE_DISCOUNT_BP and not admin:
        raise _refused(422, "discount_needs_approval", DISCOUNT_TEXT, f"{at}.discount_bp")
    return _Line("item", ident, qty=qty, discount_bp=line.discount_bp,
                 optional=bool(line.optional),
                 product_id=str(line.product_id) if line.product_id else None)


def _checked_lines(lines: Sequence[LineIn], *, admin: bool) -> list[_Line]:
    return [_checked_line(x, f"lines.{n}", admin=admin) for n, x in enumerate(lines)]


def _check_size(lines: Iterable[_Line]) -> None:
    items = [(n, x.item()) for n, x in enumerate(lines) if x.kind == "item"]
    try:
        quote_money.check_size([i for _, i in items])
    except quote_money.TooMuch as exc:
        raise _refused(422, "amount_too_large", TOO_MUCH_TEXT,
                       "lines" if exc.line is None else f"lines.{items[exc.line][0]}") from None


# ── The store ───────────────────────────────────────────────────────────────

_MINE = "organization_id = CAST(:org AS uuid)"
_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"

#: What a sum needs of an item, and the rest of a line.
_SUM_KEYS = ("'kind', l.kind, 'qty', CAST(l.qty * 1000 AS bigint), "
             "'price_minor', l.price_minor, 'discount_bp', l.discount_bp, 'gst_bp', l.gst_bp, "
             "'optional', l.optional")
_LINE_KEYS = (_SUM_KEYS + ", 'id', l.id, 'product_id', l.product_id, 'sku', l.sku, "
              "'name', l.name, 'hsn_sac', l.hsn_sac, 'unit', l.unit, 'text', l.text, "
              "'price_id', l.price_id, 'price_day', l.price_day, "
              "'price_list_id', l.price_list_id, 'price_list', l.price_list, "
              "'price_from_qty', CAST(l.price_from_qty * 1000 AS bigint), "
              "'price_to_qty', CAST(l.price_to_qty * 1000 AS bigint)")


def _select(fields: str, keys: str, only: str = "") -> str:
    """One statement for a quote and its lines, so no save lands between the two."""
    return (
        "SELECT q.id, q.deal_id, q.version, q.replaces_id, q.currency, q.quote_date, "
        "(SELECT jsonb_build_object('id', n.id, 'version', n.version) FROM crm_quotes n "
        "WHERE n.organization_id = q.organization_id AND n.replaces_id = q.id "
        "ORDER BY n.version DESC LIMIT 1) AS replaced_by, "
        "(SELECT s.number FROM crm_quote_numbers s WHERE s.organization_id = q.organization_id "
        "AND s.deal_id = q.deal_id) AS number, "
        "q.tax_seller_state, q.tax_place_state, q.tax_off, "
        "COALESCE(q.tax_at = q.updated_at, false) AS tax_fits, "
        f"q.valid_until, q.issued_at, {fields}q.created_by, q.updated_by, q.created_at, q.updated_at, "
        f"COALESCE((SELECT jsonb_agg(jsonb_build_object({keys}) ORDER BY l.position) "
        "FROM crm_quote_lines l WHERE l.organization_id = q.organization_id "
        f"AND l.quote_id = q.id{only}), '[]'::jsonb) AS lines "
        "FROM crm_quotes q WHERE q.organization_id = CAST(:org AS uuid) AND ")


_ITEMS = " AND l.kind = 'item'"
_READ_SQL = _select("q.bill_to, q.ship_to, q.terms, ", _LINE_KEYS)
#: The list of a deal: the sums, with no text of a line and no address.
_LIST_SQL = _select("", _SUM_KEYS, _ITEMS)
#: ``quotes.csv`` of "Download a copy": the sums, the addresses and the own words.
_COPY_SQL = _select("q.bill_to, q.ship_to, q.terms, ", _SUM_KEYS, _ITEMS)
_INSERT_SQL = (
    "INSERT INTO crm_quotes (organization_id, deal_id, idem_key, version, replaces_id, currency, "
    "quote_date, valid_until, bill_to, ship_to, created_by, updated_by, "
    "tax_seller_state, tax_place_state, tax_off, terms, tax_at) VALUES "
    "(CAST(:org AS uuid), CAST(:deal AS uuid), CAST(:key AS uuid), :version, "
    "CAST(:replaces AS uuid), :currency, "
    "CAST(:day AS date), CAST(:until AS date), CAST(:bill AS jsonb), CAST(:ship AS jsonb), "
    # ``updated_at`` has the default ``now()``, so the two times agree.
    ":who, :who, CAST(:tax_seller AS text), CAST(:tax_place AS text), :tax_off, "
    "CAST(:terms AS jsonb), "
    "CASE WHEN CAST(:tax_on AS boolean) THEN now() END) ON CONFLICT ON CONSTRAINT crm_quotes_one_idem DO NOTHING RETURNING id"
)
#: The new time is always later than the old one, so a stale save never agrees. ``tax_at``
#: gets the same time, or NULL off ``CRM_QUOTE_TAX_ORGS``. The clock runs one time only.
_UPDATE_SQL = (
    "UPDATE crm_quotes SET quote_date = CAST(:day AS date), valid_until = CAST(:until AS date), "
    "bill_to = CAST(:bill AS jsonb), ship_to = CAST(:ship AS jsonb), updated_by = :who, "
    "tax_seller_state = CAST(:tax_seller AS text), tax_place_state = CAST(:tax_place AS text), "
    "tax_off = :tax_off, terms = CAST(:terms AS jsonb), (updated_at, tax_at) = (SELECT t.at, "
    "CASE WHEN CAST(:tax_on AS boolean) THEN t.at END FROM (SELECT GREATEST(clock_timestamp(), "
    "crm_quotes.updated_at + interval '1 microsecond') AS at) t) "
    f"WHERE {_MINE} AND id = CAST(:id AS uuid)"
)
#: The number of a deal, and the next place in the series. ⚠️ No code deletes a row of
#: ``crm_quote_numbers``, because the highest one is the counter.
_NUMBER_SQL = (f"SELECT number FROM crm_quote_numbers WHERE {_MINE} "
               "AND deal_id = CAST(:deal AS uuid)")
_NEXT_SEQ_SQL = ("SELECT GREATEST(COALESCE(max(seq), 0) + 1, CAST(:start AS int)) "
                 f"FROM crm_quote_numbers WHERE {_MINE}")
_TAKE_SQL = ("INSERT INTO crm_quote_numbers (organization_id, deal_id, seq, number) VALUES "
             "(CAST(:org AS uuid), CAST(:deal AS uuid), CAST(:seq AS int), :number)")
#: The first download only. A later one keeps the time.
_ISSUE_SQL = (f"UPDATE crm_quotes SET issued_at = clock_timestamp() WHERE {_MINE} "
              "AND id = CAST(:id AS uuid) AND issued_at IS NULL")
_LINE_SQL = (
    "INSERT INTO crm_quote_lines (organization_id, id, quote_id, position, kind, product_id, "
    "sku, name, hsn_sac, unit, text, qty, price_minor, price_id, price_day, discount_bp, "
    "gst_bp, optional, price_list_id, price_list, price_from_qty, price_to_qty) VALUES "
    "(CAST(:org AS uuid), CAST(:id AS uuid), CAST(:quote AS uuid), :position, :kind, "
    "CAST(:product_id AS uuid), :sku, :name, :hsn_sac, :unit, :text, CAST(:qty AS numeric), "
    "CAST(:price_minor AS bigint), CAST(:price_id AS uuid), CAST(:price_day AS date), "
    ":discount_bp, CAST(:gst_bp AS int), :optional, CAST(:price_list_id AS uuid), :price_list, "
    "CAST(:price_from_qty AS numeric), CAST(:price_to_qty AS numeric))"
)


def _org() -> str | None:
    org = current_tenant()
    return str(org) if org else None


def _uuid(value: Any) -> str | None:
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        return None


def _no_quote() -> HTTPException:
    return _refused(404, "quote_not_found", NO_QUOTE_TEXT)


async def _read(db: Any, quote_id: str) -> Any:
    return (await db.execute(text(_READ_SQL + "q.id = CAST(:id AS uuid)"),
                             {"org": _org(), "id": quote_id})).first()


async def _open(db: Any, quote_id: str, *, write: bool = False) -> Any:
    """The quote with its lines, after its deal. 404 for an id that names no quote, and
    for a quote of a deal that is not in the CRM now. With *write*, the deal is held
    ``FOR SHARE`` and then the quote ``FOR UPDATE``. A delete of the deal takes the
    deal first too, so the two never block each other."""
    found = _uuid(quote_id)
    if found is None:
        raise _no_quote()
    args = {"org": _org(), "id": found}
    here = (await db.execute(text(
        f"SELECT deal_id FROM crm_quotes WHERE {_MINE} AND id = CAST(:id AS uuid)"),
        args)).first()
    if here is None or await load_row(
            db, DEALS.table, str(here.deal_id), share=write) is None:
        raise _no_quote()
    if write and (await db.execute(text(
            f"SELECT 1 FROM crm_quotes WHERE {_MINE} AND id = CAST(:id AS uuid) FOR UPDATE"),
            args)).first() is None:
        raise _no_quote()
    row = await _read(db, found)
    if row is None:
        raise _no_quote()
    return row


def _still_draft(row: Any) -> None:
    """Refuse a change of a read-only version: somebody downloaded it, or a newer version
    takes its place. The caller holds its row."""
    if row.issued_at is not None:
        raise _refused(409, "quote_issued", ISSUED_TEXT)
    if (newer := from_jsonb(row.replaced_by)) is not None:
        raise _refused(409, "quote_replaced", replaced_text(newer["version"]))


def replaced_text(version: int) -> str:
    return (f"Version {version} takes the place of this one, so this one does not change now. "
            f"Open version {version}.")


def other_currency_text(old: str, new: str) -> str:
    return (f"This quote is in {old} and that deal is in {new}, so its prices do not fit. "
            "Make a new quote on that deal.")


def _stored(row: Any) -> list[_Line]:
    return [_Line(**x) for x in from_jsonb(row.lines) or []]


def _with(line: _Line, offer: price_lists.Offer, today: date) -> _Line:
    """*line* with each value of the catalog of today. One moment for the whole line: no new
    price beside an old HSN code or unit. With no price today, it has none."""
    product = product_out(offer.product)
    priced = offer.minor is not None
    return replace(
        line, sku=product["sku"], name=product["name"] or product["sku"],
        hsn_sac=product["hsn_sac"], unit=product["unit"],
        gst_bp=quote_money.rate_bp(product["gst_rate"]), price_minor=offer.minor,
        price_id=offer.price_id, price_day=today.isoformat() if priced else None,
        price_list_id=offer.list_id, price_list=offer.list_name,
        price_from_qty=offer.from_qty, price_to_qty=offer.to_qty)


async def _offers(db: Any, user: UserContext, list_id: str | None, currency: str,
                  lines: Sequence[_Line], today: date) -> list[price_lists.Offer | None]:
    """The price of today for each item of *lines*, in their order."""
    try:
        return await price_lists.priced(
            db, _viewer(user), list_id, [(str(x.product_id), x.qty or 0) for x in lines],
            currency, today)
    except _REFUSALS as exc:
        raise prices._price_error(exc) from None


async def _fill(db: Any, user: UserContext, currency: str, lines: Sequence[_Line],
                body: Sequence[LineIn], stored: Mapping[str, _Line], list_id: str | None,
                gone: list[int] | None = None) -> list[_Line]:
    """The lines to store. A line that the quote has keeps its product and its price. A
    new item, and one with ``use_today_price``, gets the price of today. So does a line whose
    new quantity is outside the range of its price (10k-2): else one piece keeps the price of
    a thousand. *list_id* is the price list of the company now.

    *stored* holds the lines of THIS quote only, so the id of a line of another quote
    is 422 and no value of it shows.

    A product that is not in the CRM is 422. With a list *gone*, the place of its line goes
    into that list, and the caller decides (10j-4)."""
    out: list[_Line] = []
    asks: list[int] = []
    seen: set[str] = set()
    for n, (line, said) in enumerate(zip(lines, body, strict=True)):
        old = stored.get(line.id) if said.id else None
        if said.id is not None:
            if old is None or line.id in seen:
                raise _refused(422, "line_unknown", LINE_GONE_TEXT, f"lines.{n}.id")
            seen.add(line.id)
            if old.kind != line.kind or line.product_id not in (None, old.product_id):
                raise _refused(422, "line_fixed", LINE_FIXED_TEXT, f"lines.{n}")
            if line.kind == "item":
                line = replace(old, qty=line.qty, discount_bp=line.discount_bp,
                               optional=old.optional if said.optional is None else line.optional)
        elif line.kind == "item" and line.product_id is None:
            raise _refused(422, "product_invalid", "Pick a product.", f"lines.{n}.product_id")
        if line.kind == "item" and (old is None or said.use_today_price
                                    or old.outside(line.qty)):
            asks.append(n)
        out.append(line)
    if not asks:
        return out
    today = prices._today()
    offers = await _offers(db, user, list_id, currency, [out[n] for n in asks], today)
    for n, got in zip(asks, offers, strict=True):
        if got is None and gone is not None:
            gone.append(n)
            continue
        if got is None:
            raise _refused(422, "product_not_found", prices.NO_PRODUCT_TEXT,
                           f"lines.{n}.product_id")
        if body[n].id is not None and got.minor is None and (
                body[n].use_today_price or out[n].price_minor is not None):
            # The old price stays. No press and no new quantity takes one away.
            raise _refused(422, "no_price_today", NO_TODAY_TEXT if body[n].use_today_price
                           else NO_QTY_PRICE_TEXT, f"lines.{n}")
        out[n] = _with(out[n], got, today)
    return out


async def _put_lines(db: Any, quote_id: str, lines: Sequence[_Line]) -> None:
    """Replace the lines of a quote. The caller holds its row."""
    await db.execute(text(
        f"DELETE FROM crm_quote_lines WHERE {_MINE} AND quote_id = CAST(:quote AS uuid)"),
        {"org": _org(), "quote": quote_id})
    if lines:
        await db.execute(text(_LINE_SQL), [{
            "org": _org(), "quote": quote_id, "position": n, "id": x.id, "kind": x.kind,
            "product_id": x.product_id, "sku": x.sku, "name": x.name, "hsn_sac": x.hsn_sac,
            "unit": x.unit, "text": x.text, "price_minor": x.price_minor,
            "price_id": x.price_id, "discount_bp": x.discount_bp, "gst_bp": x.gst_bp,
            "optional": x.optional, "price_list_id": x.price_list_id, "price_list": x.price_list,
            **{k: None if v is None else Decimal(v) / quote_money.QTY_PARTS for k, v in (
                ("qty", x.qty), ("price_from_qty", x.price_from_qty),
                ("price_to_qty", x.price_to_qty))},
            "price_day": date.fromisoformat(x.price_day) if x.price_day else None,
        } for n, x in enumerate(lines)])


async def forget(
    db: Any, slug: str, record_ids: Iterable[str], *, org: str | None = None,
) -> None:
    """Remove the quotes of deals that go for good. Each caller of ``tags.forget`` calls
    it too, with the slug of its record: only a deal has quotes, so another slug sends no
    SQL. A job names its *org*. It runs off the flag too, because a company can hold
    quotes from a day when it was on."""
    if slug != DEALS.slug:
        return
    await db.execute(text(
        f"DELETE FROM crm_quotes WHERE {_MINE} AND deal_id = ANY(CAST(:ids AS uuid[]))"),
        {"org": org or _org(), "ids": [str(i) for i in record_ids]})


# ── The tax (CRX 10g-6c) ────────────────────────────────────────────────────


@dataclass(frozen=True)
class _TaxKept:
    """What a quote keeps for its tax. ``on`` is false off ``CRM_QUOTE_TAX_ORGS``. The quote
    then has no tax in its answer, and ``off`` is the one thing that it keeps."""

    on: bool
    seller: str | None
    place: str | None
    off: bool

    def args(self) -> dict[str, Any]:
        return {"tax_on": self.on, "tax_seller": self.seller, "tax_place": self.place,
                "tax_off": self.off}


def _selling_state(details: Mapping[str, Any]) -> str | None:
    """The state of the GSTIN that sells, or None while GST is off."""
    tax = details["tax"]
    return quote_tax.seller_state(tax["seller_gstin"]) if tax["mode"] == CHARGE_GST else None


async def _seller_now(db: Any) -> str | None:
    """The state that sells now, for a write of a quote. It never raises: with a fault the
    quote has no tax sum, and it still saves. The log names the class of the fault only."""
    if not flags.quote_tax_allowed(_org()) or not details_allowed(_org()):
        return None
    try:
        async with db.begin_nested():
            return _selling_state(await printable_details(db))
    except Exception as exc:
        _log.warning("crm.quotes.seller_unread", error=type(exc).__name__)
        return None


def _tax_kept(seller: str | None, bill: Mapping[str, str], ship: Mapping[str, str],
              lines: Iterable[_Line], *, off: bool) -> _TaxKept:
    """The tax of a write with these addresses and lines. Each write works it out again. An
    optional line says nothing of the place: it is not sold yet."""
    if not flags.quote_tax_allowed(_org()):
        return _TaxKept(False, None, None, off)
    codes = [x.hsn_sac for x in lines if x.kind == "item" and not x.optional]
    return _TaxKept(True, seller, quote_tax.place_of_supply(bill, ship, codes), off)


def _tax_out(kept: _TaxKept, currency: str, items: Sequence[_Line],
             amounts: Sequence[int | None]) -> dict[str, Any]:
    """``{"tax": …}`` for an answer, or nothing with no tax on record. ``reason`` is null, or
    it says why there is no sum (``quote_tax.REASONS``). This is the one caller of the rule,
    so the list, the quote, the draft and the copy have one total."""
    if not kept.on:
        return {}
    got = quote_tax.work_out(
        [quote_tax.Line(n, x.gst_bp) for x, n in zip(items, amounts, strict=True)],
        currency=currency, seller=kept.seller, place=kept.place, off=kept.off)
    out: dict[str, Any] = {"seller_state": kept.seller, "place_state": kept.place,
                           "off": kept.off, "reason": None, "rows": [], "amount": None,
                           "total": None}
    if isinstance(got, str):
        return {"tax": {**out, "reason": got}}
    rows = [{"name": x.name, "rate": x.rate, "value": _money(x.value),
             "amount": _money(x.amount)} for x in got.rows]
    return {"tax": {**out, "rows": rows, "amount": _money(sum(x.amount for x in got.rows)),
                    "total": _money(got.total)}}


# ── The answers ─────────────────────────────────────────────────────────────


def _money(minor: int | None) -> str | None:
    return None if minor is None else prices.amount_text(minor)


@dataclass(frozen=True)
class _Sums:
    """The sums of a quote. ``amounts`` has one of each item, by the id of its line. The rest
    is of the lines that count, so without the optional ones."""

    amounts: dict[str, int | None]
    counted: list[_Line]
    each: list[int | None]
    subtotal: int | None
    state: str


def _sums(lines: Sequence[_Line]) -> _Sums:
    """⚠️ The one place that leaves an optional line out of the SUMS. ``_tax_kept`` and
    ``quote_document._supply`` leave it out of the place of supply, so change the three
    together. The list reads no id of a line, so no count here goes by the id."""
    counted = [x for x in lines if x.kind == "item" and not x.optional]
    got = quote_money.add_up([x.item() for x in counted])
    return _Sums({x.id: quote_money.line_minor(x.item()) for x in lines if x.kind == "item"},
                 counted, list(got.lines), got.subtotal, got.state)


def _line_out(line: _Line, amount: int | None) -> dict[str, Any]:
    if line.kind != "item":
        return {"id": line.id, "kind": line.kind, "text": line.text}
    return {
        "id": line.id, "kind": line.kind, "product_id": line.product_id, "sku": line.sku,
        "name": line.name, "hsn_sac": line.hsn_sac, "unit": line.unit,
        "qty": quote_money.qty_text(line.qty or 0), "price": _money(line.price_minor),
        "price_id": line.price_id, "price_day": line.price_day,
        "discount_bp": line.discount_bp, "gst_bp": line.gst_bp, "amount": _money(amount),
        "needs_price": line.price_minor is None, "optional": line.optional,
        # Only a company with a price list has these, so each other answer is as before.
        **({} if line.price_from_qty is None else {
            "price_list_id": line.price_list_id, "price_list": line.price_list,
            "price_from_qty": quote_money.qty_text(line.price_from_qty),
            "price_to_qty": (None if line.price_to_qty is None
                             else quote_money.qty_text(line.price_to_qty))}),
    }


def quote_out(row: Any, *, lines: bool = True) -> dict[str, Any]:
    """One quote as the routes answer it. Each price and each sum is a decimal text, or
    null while a price is missing."""
    stored = _stored(row)
    items = [x for x in stored if x.kind == "item"]
    sums = _sums(stored)
    out: dict[str, Any] = {
        "id": str(row.id), "deal_id": str(row.deal_id), "version": row.version,
        "number": row.number,
        "replaces_id": wire(row.replaces_id), "currency": row.currency,
        "quote_date": wire(row.quote_date), "valid_until": wire(row.valid_until),
        "issued_at": wire(row.issued_at), "replaced_by": from_jsonb(row.replaced_by),
        "state": sums.state, "subtotal": _money(sums.subtotal), "item_count": len(items),
        "optional_count": sum(x.optional for x in items),
        "created_by": row.created_by, "created_at": wire(row.created_at),
        "updated_by": row.updated_by, "updated_at": wire(row.updated_at),
        # ⚠️ Old code can save a new address and keep the old states. Then they do not fit.
        **_tax_out(_TaxKept(bool(row.tax_fits), row.tax_seller_state, row.tax_place_state,
                            bool(row.tax_off)), row.currency, sums.counted, sums.each),
    }
    if lines:
        for key in ("bill_to", "ship_to"):
            held = from_jsonb(getattr(row, key)) or {}
            out[key] = {k: held.get(k, "") for k in _PARTY}
        out["terms"] = _terms_of(row)
        out["lines"] = [_line_out(x, sums.amounts.get(x.id)) for x in stored]
        # A price that the server read for this quote has the day of the create or a later one.
        made = row.created_at.astimezone(UTC).date().isoformat()
        for x in out["lines"]:
            if x["kind"] == "item":
                x["old_price"] = x["price_day"] is not None and x["price_day"] < made
    return out


async def _draft_out(db: Any, deal: Any, currency: str, day: date, until: date | None,
                     bill: dict[str, Any], ship: dict[str, Any],
                     lines: Sequence[_Line], tax: _TaxKept,
                     terms: Mapping[str, str] | None = None) -> dict[str, Any]:
    """The quote that a create would make now, as the chat card shows it (CRX 10g-4).

    ``seen`` is the hash of all of it, with the two addresses and the own words. No line id, ``price_id`` or
    ``price_day`` is in it: a new day
    with the same price is the same draft. The create checks it in its own transaction."""
    company = None if deal.company_id is None else (await db.execute(text(
        "SELECT name FROM crm_companies WHERE organization_id = CAST(:org AS uuid) "
        "AND id = CAST(:id AS uuid)"), {"org": _org(), "id": str(deal.company_id)})).scalar()
    sums = _sums(lines)
    out: dict[str, Any] = {
        "deal": {"id": str(deal.id), "name": deal.name, "company": company},
        "currency": currency, "quote_date": day.isoformat(), "valid_until": wire(until),
        "bill_to": {k: bill.get(k, "") for k in _PARTY},
        "ship_to": {k: ship.get(k, "") for k in _PARTY},
        "terms": {k: (terms or {}).get(k, "") for k in _TERMS},
        "state": sums.state, "subtotal": _money(sums.subtotal),
        **_tax_out(tax, currency, sums.counted, sums.each),
        "lines": [{k: v for k, v in _line_out(x, sums.amounts.get(x.id)).items()
                   if k not in ("id", "price_id", "price_day")} for x in lines],
    }
    out["seen"] = hashlib.sha256(json.dumps(out, sort_keys=True).encode()).hexdigest()
    return out


# ── "Download a copy" ───────────────────────────────────────────────────────

_QUOTE_KEYS = ("id", "deal_id", "version", "replaces_id", "currency", "quote_date",
               "valid_until", "issued_at", "state", "subtotal", "created_by", "created_at",
               "updated_by", "updated_at")
_COPY_LINE_KEYS = ("id", "kind", "product_id", "sku", "name", "hsn_sac", "unit", "text",
                   "qty", "discount_bp", "price", "price_id", "price_day", "amount", "gst_bp",
                   "optional", "price_list", "price_from_qty")
COPY_QUOTES = (*_QUOTE_KEYS, *(f"{p}_{k}" for p in ("bill_to", "ship_to") for k in _PARTY),
               "tax", "total", "number", *_TERMS)
COPY_LINES = ("quote_id", "position", "currency", *_COPY_LINE_KEYS)
#: Quotes read at a time. 25 quotes hold at most 2,500 lines.
COPY_PAGE = 25


async def copy_pages(
    db: Any, org: str, *, lines: bool,
) -> AsyncIterator[list[list[Any]]]:
    """The rows of :data:`COPY_QUOTES`, or with *lines* of :data:`COPY_LINES`, for the ZIP
    of ``export.py``. A quote is there only when its deal is in the CRM now, as on each
    route (``core.QUOTE_HAS_DEAL``). Each sum comes from :func:`quote_out`."""
    after: str | None = None
    while True:
        rows = (await db.execute(text(
            (_READ_SQL if lines else _COPY_SQL) + QUOTE_HAS_DEAL
            + ("" if after is None else " AND q.id > CAST(:after AS uuid)")
            + " ORDER BY q.id LIMIT :n"),
            {"org": org, "n": COPY_PAGE, **({} if after is None else {"after": after})},
        )).fetchall()
        if not rows:
            return
        page: list[list[Any]] = []
        for row in rows:
            if lines:
                out = quote_out(row)
                page.extend([out["id"], n, out["currency"], *(x.get(k) for k in _COPY_LINE_KEYS)]
                            for n, x in enumerate(out["lines"]))
                continue
            out = quote_out(row, lines=False)
            parties = [from_jsonb(p) or {} for p in (row.bill_to, row.ship_to)]
            page.append([*(out[k] for k in _QUOTE_KEYS),
                         *(p.get(k, "") for p in parties for k in _PARTY),
                         *((out.get("tax") or {}).get(k) for k in ("amount", "total")),
                         out["number"], *_terms_of(row).values()])
        yield page
        if len(rows) < COPY_PAGE:
            return
        after = str(rows[-1].id)


# ── The routes ──────────────────────────────────────────────────────────────


def _is_admin(user: UserContext) -> bool:
    return bool(user.has_permission(ADMIN_PERMISSION))


@router.get("/deals/{deal_id}/quotes", dependencies=_GATES)
async def list_quotes(
    deal_id: str, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The quotes of one deal, the newest version first, with no lines and no address."""
    async with _tenant_session() as db:
        deal = await require_row(db, DEALS.table, deal_id, DEALS.label)
        rows = (await db.execute(text(
            _LIST_SQL + "q.deal_id = CAST(:deal AS uuid) ORDER BY q.version DESC"),
            {"org": _org(), "deal": str(deal.id)})).fetchall()
    return {"quotes": [quote_out(r, lines=False) for r in rows]}


async def _room(db: Any, args: Mapping[str, Any]) -> Any:
    """The counts of the quotes of a deal, whose lock the caller holds. A full deal is 409.
    ``last`` is the highest version. A replaced draft does not count as a draft, because
    nobody can delete it."""
    n = (await db.execute(text(
        "SELECT count(*) AS n, count(*) FILTER (WHERE issued_at IS NULL AND NOT EXISTS ("
        "SELECT 1 FROM crm_quotes x WHERE x.organization_id = q.organization_id "
        "AND x.replaces_id = q.id)) AS drafts, COALESCE(max(version), 0) AS last "
        "FROM crm_quotes q WHERE organization_id = CAST(:org AS uuid) "
        "AND deal_id = CAST(:deal AS uuid)"), args)).first()
    if n.n >= MAX_ALL_QUOTES:
        raise _refused(409, "too_many_quotes",
                       f"A deal has at most {MAX_ALL_QUOTES} quotes. Delete a draft "
                       "to make a new one." if n.drafts else
                       f"This deal has reached the limit of {MAX_ALL_QUOTES} quotes.")
    if n.drafts >= MAX_QUOTES:
        raise _refused(409, "too_many_quotes",
                       f"A deal has at most {MAX_QUOTES} quotes that nobody downloaded. "
                       "Delete one of them first.")
    return n


@router.post("/deals/{deal_id}/quotes", status_code=201, dependencies=_GATES)
async def create_quote(
    deal_id: str, request: Request, response: Response,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Make a quote on a deal. A key that made a quote of this deal already gives that
    quote as it is now, with 200 and no write.

    With ``dry_run`` the answer is 200 with ``made``, the quote that this key made or
    null, and ``draft``, the one that this body would make (:func:`_draft_out`).

    With ``template_id`` the lines come from that template, with the prices of today."""
    # That module reads this one.
    from gateway.routes.crm import quote_templates

    body = await prices._read_body(request, QuoteIn, most=MAX_BODY_BYTES,
                                   check=_check_shape)
    currency = prices._currency(body.currency)
    day = body.quote_date or prices._today()
    _check_days(day, body.valid_until)
    bill, ship = _party(body.bill_to, "bill_to"), _party(body.ship_to, "ship_to")
    if body.template_id is not None and body.lines:
        raise _refused(422, "template_and_lines", "A quote from a template has the lines of the "
                       "template. Send no line.", "lines")
    checked, said = _checked_lines(body.lines, admin=_is_admin(user)), body.lines
    async with _tenant_session() as db:
        await assert_writable(db, current_tenant(), CRM_QUOTES, creating=True)
        look = body.dry_run
        deal = await require_row(db, DEALS.table, deal_id, DEALS.label, share=not look)
        found, made = str(deal.id), None
        if not look:
            # Two creates of one deal in turn, so each one gets its own version.
            await db.execute(text(_LOCK_SQL), {"key": f"crm_quotes:{_org()}:{found}"})
        args = {"org": _org(), "deal": found, "key": str(body.idem_key)}
        old = (await db.execute(text(
            f"SELECT id, deal_id FROM crm_quotes WHERE {_MINE} "
            "AND idem_key = CAST(:key AS uuid)"), args)).first()
        if old is None:
            n = await _room(db, args)
            start = (None if body.template_id is None
                     else await quote_templates.start(db, body.template_id))
            gone: list[int] = []
            if start is not None:
                checked, said = _checked_lines(start.lines, admin=_is_admin(user)), start.lines
            lines = await _fill(db, user, currency, checked, said, {},
                                await price_lists.list_of_deal(db, deal.company_id),
                                None if start is None else gone)
            if start is not None and gone:
                start.without(gone, body.without_gone)
                lines = [x for n, x in enumerate(lines) if n not in gone]
            _check_size(lines)
            terms = start.terms if start is not None else dict.fromkeys(_TERMS, "")
            if "valid_until" in body.model_fields_set:
                until = body.valid_until
            else:
                until = ((start.until(day) if start is not None else None)
                         or await _usual_end(db, day))
            tax = _tax_kept(await _seller_now(db), bill, ship, lines, off=False)
            if look or body.seen is not None:
                draft = await _draft_out(db, deal, currency, day, until, bill, ship, lines, tax,
                                         terms)
                if look:
                    response.status_code = 200
                    return {"made": None, "draft": draft}
                if draft["seen"] != body.seen:
                    raise _refused(409, "quote_not_as_shown", NOT_SHOWN_TEXT)
            made = (await db.execute(text(_INSERT_SQL), {
                **args, "version": n.last + 1, "currency": currency, "day": day,
                "until": until, "bill": json.dumps(bill), "ship": json.dumps(ship),
                "who": actor(user).lower(), "replaces": None,
                "terms": _terms_json(terms), **tax.args()})).scalar()
        if made is None and (old is None or str(old.deal_id) != found):
            raise _refused(409, "idem_key_used", "This key made a quote of another deal. "
                           "Send a new key.", "idem_key")
        if made is not None:
            await _put_lines(db, str(made), lines)
        out = quote_out(await _read(db, str(made or old.id)))
    if made is None:
        response.status_code = 200
        if look:
            return {"made": out, "draft": None}
    else:
        _log.info("crm.quotes.created", quote_id=out["id"], lines=len(out["lines"]))
    return out


@router.get("/quotes/{quote_id}", dependencies=_GATES)
async def get_quote(
    quote_id: str, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """One quote, with its lines and its sums."""
    async with _tenant_session() as db:
        return quote_out(await _open(db, quote_id))


@router.put("/quotes/{quote_id}", dependencies=_GATES)
async def save_quote(
    quote_id: str, request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Save the whole quote. The body replaces each line, in its order."""
    body = await prices._read_body(request, QuoteSave, most=MAX_BODY_BYTES,
                                   check=_check_shape)
    _check_days(body.quote_date, body.valid_until)
    bill, ship = _party(body.bill_to, "bill_to"), _party(body.ship_to, "ship_to")
    checked = _checked_lines(body.lines, admin=_is_admin(user))
    async with _tenant_session() as db:
        await assert_writable(db, current_tenant(), CRM_QUOTES)
        row = await _open(db, quote_id, write=True)
        _still_draft(row)
        if row.updated_at != body.updated_at:
            raise _refused(409, "quote_changed", CHANGED_TEXT)
        terms = _terms_to_store(body.terms, _terms_of(row), admin=_is_admin(user))
        deal = await require_row(db, DEALS.table, str(row.deal_id), DEALS.label)
        lines = await _fill(db, user, row.currency, checked, body.lines,
                            {x.id: x for x in _stored(row)},
                            await price_lists.list_of_deal(db, deal.company_id))
        _check_size(lines)
        tax = _tax_kept(await _seller_now(db), bill, ship, lines,
                        off=bool(row.tax_off) if body.tax_off is None else body.tax_off)
        await db.execute(text(_UPDATE_SQL), {
            **tax.args(), "terms": _terms_json(terms),
            "org": _org(), "id": str(row.id), "day": body.quote_date, "until": body.valid_until,
            "bill": json.dumps(bill), "ship": json.dumps(ship), "who": actor(user).lower()})
        await _put_lines(db, str(row.id), lines)
        out = quote_out(await _read(db, str(row.id)))
    _log.info("crm.quotes.saved", quote_id=out["id"], lines=len(out["lines"]))
    return out


@router.delete("/quotes/{quote_id}", status_code=204, dependencies=_GATES)
async def delete_quote(
    quote_id: str, user: UserContext = Depends(get_current_user),
) -> Response:
    """Delete one quote and its lines. The deal and its other quotes stay. A quote that
    somebody downloaded stays too, so its version never names another quote."""
    async with _tenant_session() as db:
        await assert_writable(db, current_tenant(), CRM_QUOTES)
        row = await _open(db, quote_id, write=True)
        _still_draft(row)
        await db.execute(text(f"DELETE FROM crm_quotes WHERE {_MINE} AND id = CAST(:id AS uuid)"),
                         {"org": _org(), "id": str(row.id)})
    _log.info("crm.quotes.deleted", quote_id=str(row.id))
    return Response(status_code=204)


# ── The next version, and a copy (10g-5) ────────────────────────────────────

#: What the catalog owns of a line, beside its price and its GST rate.
_OF_PRODUCT = ("sku", "name", "hsn_sac", "unit")
#: A line whose price no list gave.
_NO_LIST = {"price_list_id": None, "price_list": None, "price_from_qty": None,
            "price_to_qty": None}


@dataclass(frozen=True)
class _Both:
    """The lines of an old quote for a new one: as the old quote says, and as the catalog
    says today. ``notes`` has one entry for each line, in their order."""

    old: list[_Line]
    new: list[_Line]
    notes: list[dict[str, Any]]


async def _both(db: Any, user: UserContext, row: Any, list_id: str | None, *,
                own: bool) -> _Both:
    """The two versions of each line of *row*. The server reads each value. *list_id* is the
    price list of the company that gets the new quote, and *own* says that it is the next
    version on the same deal.

    ⚠️ An old price that is not the price of today gets a ``price_day`` before today, so
    ``old_price`` marks it. That day is only a mark. Somebody can correct a price on the day
    of the quote, and the old one was then the price of no earlier day. So the screen shows
    no day beside "Old price". A price that is the same today gets the day of today.

    ⚠️ A copy to a company without the list of a line never offers the price of that list
    (10k-2). Both drafts then have the price of today, and ``lost_list`` of the note names the
    list. A next version still offers the old price, because the company can have another list
    now. ``other_list`` then names the list that gave it: the deal can have another company."""
    stored, today = _stored(row), prices._today()
    items = [x for x in stored if x.kind == "item"]
    offers = iter(await _offers(db, user, list_id, row.currency, items, today))
    before = (today - timedelta(days=1)).isoformat()
    out = _Both([], [], [])
    for line in stored:
        line = replace(line, id=str(uuid.uuid4()))
        got = next(offers) if line.kind == "item" else None
        other = None if line.price_list_id in (None, list_id) else line.price_list
        lost = None if own else other
        if line.kind != "item":
            old = new = line
            changed: list[str] = []
        else:
            new = (_with(line, got, today) if got is not None else
                   replace(line, price_minor=None, price_id=None, price_day=None, **_NO_LIST))
            changed = [k for k in _OF_PRODUCT if (getattr(line, k) or "") != (getattr(new, k) or "")]
            # ⚠️ Never ``or``: a rate of 0 is a rate, and no rate is not 0. A line with no rate
            # asks too, so no rate comes in that the member did not see.
            if line.gst_bp != new.gst_bp:
                changed.append("gst_bp")
            old = line
            of_price = {k: getattr(new, k) for k in ("price_minor", "price_id", "price_day", *_NO_LIST)}
            if line.price_minor != new.price_minor:
                changed.append("price")
                if lost is not None:
                    old = replace(line, **of_price)
                elif line.price_day is not None:
                    old = replace(line, price_day=min(line.price_day, before))
            elif new.price_minor is not None:
                old = replace(line, **of_price)
        out.old.append(old)
        out.new.append(new)
        out.notes.append({"changed": changed, "gone": line.kind == "item" and got is None,
                          **({} if lost is None else {"lost_list": lost}),
                          **({"other_list": other} if own and other is not None else {})})
    return out


async def _from_old(quote_id: str, body: NextIn, user: UserContext, response: Response, *,
                    to: str | None = None) -> dict[str, Any]:
    """A new draft from the lines of a quote: its next version, or with *to* a copy on that
    deal. With ``dry_run`` the answer is ``made``, the quote that this key made or null, and
    ``draft``, with the drafts ``old`` and ``new``."""
    look, own = body.dry_run, to is None
    async with _tenant_session() as db:
        await assert_writable(db, current_tenant(), CRM_QUOTES, creating=True)
        # The next version holds the old one, so no save lands under it, and no second member
        # makes one more next version. A copy changes nothing of the old quote.
        row = await _open(db, quote_id, write=own and not look)
        deal = await require_row(db, DEALS.table, str(row.deal_id) if own else str(to),
                                 DEALS.label, share=not look)
        found = str(deal.id)
        if not own and found == str(row.deal_id):
            raise _refused(422, "copy_same_deal", SAME_DEAL_TEXT, "deal_id")
        if not look:
            await db.execute(text(_LOCK_SQL), {"key": f"crm_quotes:{_org()}:{found}"})
        args = {"org": _org(), "deal": found, "key": str(body.idem_key)}
        replaces = str(row.id) if own else None
        old = (await db.execute(text(
            f"SELECT id, deal_id, replaces_id FROM crm_quotes WHERE {_MINE} "
            "AND idem_key = CAST(:key AS uuid)"), args)).first()
        if old is not None and (str(old.deal_id) != found or wire(old.replaces_id) != replaces):
            raise _refused(409, "idem_key_used", "This key made another quote. Send a new key.",
                           "idem_key")
        made = None
        if old is None:
            if own and (newer := from_jsonb(row.replaced_by)) is not None:
                raise _refused(409, "quote_replaced", replaced_text(newer["version"]))
            theirs = str(deal.currency or "").strip().upper()
            if not own and theirs and theirs != row.currency:
                raise _refused(409, "copy_other_currency", other_currency_text(
                    row.currency, theirs), "deal_id")
            # A member is at most one day away from UTC.
            if abs((body.today - prices._today()).days) > 1:
                raise _refused(422, "day_not_today", TODAY_TEXT, "today")
            n = await _room(db, args)
            both = await _both(db, user, row, await price_lists.list_of_deal(db, deal.company_id),
                               own=own)
            if not _is_admin(user) and any(x.discount_bp > FREE_DISCOUNT_BP for x in both.old):
                raise _refused(422, "discount_needs_approval", OLD_DISCOUNT_TEXT)
            ended = row.valid_until is not None and row.valid_until < body.today
            day, until = row.quote_date, row.valid_until
            if ended or not own:
                day, until = body.today, await _usual_end(db, body.today)
            # ⚠️ A copy goes to another customer. The two addresses of the old deal stay there.
            bill, ship = ((from_jsonb(p) or {} for p in (row.bill_to, row.ship_to)) if own
                          else ({}, {}))
            bill, ship = ({k: p.get(k, "") for k in _PARTY} for p in (bill, ship))
            # The own words of a quote are for its customer too.
            terms = _terms_of(row) if own else dict.fromkeys(_TERMS, "")
            seller = await _seller_now(db)
            # A member who turned the sum off did it for this buyer. A copy has another one.
            taxes = {side: _tax_kept(seller, bill, ship, lines, off=own and bool(row.tax_off))
                     for side, lines in (("old", both.old), ("new", both.new))}
            draft: dict[str, Any] = {
                "version": n.last + 1, "ended": wire(row.valid_until) if own and ended else None,
                "asks": any(x["changed"] or x["gone"] for x in both.notes),
                "notes": both.notes,
                **{side: await _draft_out(db, deal, row.currency, day, until, bill, ship, lines,
                                          taxes[side], terms)
                   for side, lines in (("old", both.old), ("new", both.new))}}
            # The number is no part of it: another new quote of the deal changes no money.
            draft["seen"] = hashlib.sha256(json.dumps(
                {k: v for k, v in draft.items() if k != "version"}, sort_keys=True,
            ).encode()).hexdigest()
            if look:
                return {"made": None, "draft": draft}
            # Only a missing ``seen`` says that no draft was shown. An empty text is a wrong hash.
            shown = body.seen is not None
            told = shown and (body.prices is not None or not draft["asks"])
            if (shown and body.seen != draft["seen"]) or (
                    (draft["asks"] or draft["ended"]) and not told):
                raise _refused(409, "quote_not_as_shown", NOT_SHOWN_TEXT)
            side = "old" if body.prices == "old" else "new"
            lines = getattr(both, side)
            _check_size(lines)
            made = (await db.execute(text(_INSERT_SQL), {
                **args, "version": n.last + 1, "currency": row.currency, "day": day,
                "until": until, "bill": json.dumps(bill), "ship": json.dumps(ship),
                "who": actor(user).lower(), "replaces": replaces,
                "terms": _terms_json(terms),
                **taxes[side].args()})).scalar()
            if made is None:
                raise _refused(409, "idem_key_used", "This key made another quote. "
                               "Send a new key.", "idem_key")
            await _put_lines(db, str(made), lines)
        out = quote_out(await _read(db, str(made or old.id)))
    if made is None:
        return {"made": out, "draft": None} if look else out
    response.status_code = 201
    _log.info("crm.quotes.next" if own else "crm.quotes.copied", quote_id=out["id"],
              source=str(row.id), lines=len(out["lines"]), prices=body.prices)
    return out


@router.post("/quotes/{quote_id}/next", dependencies=_GATES)
async def next_quote(
    quote_id: str, request: Request, response: Response,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Make the next version of a quote on the same deal: 201. The old one is read-only from
    then on. The same key again gives the same version, with 200."""
    return await _from_old(quote_id, await prices._read_body(request, NextIn), user, response)


@router.post("/quotes/{quote_id}/copy", dependencies=_GATES)
async def copy_quote(
    quote_id: str, request: Request, response: Response,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Make a new quote on another deal from the lines of this one: 201. No address and no
    day of the old deal goes along, and the old quote stays as it is."""
    body = await prices._read_body(request, CopyIn)
    return await _from_old(quote_id, body, user, response, to=body.deal_id)


async def _company(db: Any) -> dict[str, Any]:
    """The company details that the page prints. ⚠️ They hold the bank account, so no
    answer and no log line gets a part of them."""
    if not details_allowed(_org()):
        raise _refused(409, "company_details_off", DETAILS_OFF_TEXT)
    try:
        details = await printable_details(db)
    except Exception as exc:
        # The text of a database fault can hold the stored value.
        _log.warning("crm.quotes.details_unread", error=type(exc).__name__)
        said = (SELLER_GONE_TEXT if isinstance(exc, SellerGone)
                else DETAILS_CORRUPT_TEXT if isinstance(exc, DetailsCorrupt)
                else DETAILS_UNREAD_TEXT)
        raise _refused(503, "company_details_unread", said) from None
    if not details["company"]["legal_name"]:
        raise _refused(409, "company_details_missing", NO_COMPANY_TEXT)
    return details


async def _number(db: Any, deal_id: str, series: Mapping[str, str]) -> str:
    """The number of the quotes of a deal (OI-6b-3). The first call for the deal takes the
    next one of the company, and each later call gives the same one.

    ⚠️ The caller commits it before the layout of the page. So a failed page and a second
    try use one number, and no number is on two pages. The lock is for the numbers of one
    company alone. It touches no quote, so ``updated_at`` stays and a save never waits."""
    args = {"org": _org(), "deal": deal_id}
    await db.execute(text(_LOCK_SQL), {"key": f"crm_quote_numbers:{_org()}"})
    held = (await db.execute(text(_NUMBER_SQL), args)).scalar()
    if held is not None:
        return str(held)
    seq = (await db.execute(text(_NEXT_SEQ_SQL),
                            {"org": _org(), "start": int(series["start"])})).scalar()
    number = f"{series['prefix']}{seq:04d}"
    await db.execute(text(_TAKE_SQL), {**args, "seq": seq, "number": number})
    return number


async def _pictures(db: Any, quote: Mapping[str, Any], details: Mapping[str, Any]) -> dict[str, bytes]:
    """The pictures of the products of today, while the admin has their column on
    (OI-6b-5b). A read that fails is 503, and the quote stays open for changes: a page with
    no picture would say that the products have none."""
    if details["format"]["picture"] != SHOW:
        return {}
    ids = {x["product_id"] for x in quote["lines"] if x["kind"] == "item" and x["product_id"]}
    try:
        return await product_pictures.pictures_of(db, ids)
    except (SQLAlchemyError, *_REFUSALS):
        _log.warning("crm.quotes.pictures_unread", quote_id=quote["id"], exc_info=True)
        raise _refused(503, "pictures_unread", PICTURES_TEXT) from None


async def _issue(db: Any, quote_id: str, seen: Any) -> None:
    """Set ``issued_at`` on the quote that the page *seen* was laid out from. It locks the
    deal and the quote as a save does. A quote that changed since then is 409, and its page
    is dropped. A quote that another download issued meanwhile has the same content."""
    await assert_writable(db, current_tenant(), CRM_QUOTES)
    now = await _open(db, quote_id, write=True)
    if now.updated_at != seen.updated_at:
        raise _refused(409, "quote_changed", UNSEEN_TEXT)
    if now.issued_at is None:
        _still_draft(now)
        await db.execute(text(_ISSUE_SQL), {"org": _org(), "id": str(now.id)})


@router.post("/quotes/{quote_id}/pdf", dependencies=_GATES)
async def quote_pdf(
    quote_id: str, body: QuoteDownload, user: UserContext = Depends(get_current_user),
) -> Response:
    """The quote as an A4 PDF marked DRAFT. The first one ends the changes of the quote.

    The body names the ``updated_at`` that the member sees, so nobody freezes lines that
    they did not see: another value is 409 ``quote_changed``. ⚠️ No lock and no connection
    is held while the page is laid out. So :func:`_issue` compares the quote again under
    the locks. ⚠️ The bytes go out after that commit, so a page is never in the hands of a
    member while its quote can change. A later download of the quote writes nothing."""
    try:
        async with pdf_render.render_turn(member=actor(user), org=_org()) as lay_out:
            async with _tenant_session() as db:
                # ⚠️ All companies share the renderer. So this session waits for no lock,
                # and a long write in one CRM never holds a slot.
                await assert_writable(db, current_tenant(), CRM_QUOTES, lock=False)
                row = await _open(db, quote_id)
                if row.updated_at != body.updated_at:
                    raise _refused(409, "quote_changed", UNSEEN_TEXT)
                if row.issued_at is None:
                    _still_draft(row)
                out = quote_out(row)
                if out["state"] == quote_money.EMPTY:
                    raise _refused(409, "quote_empty",
                                   ALL_OPTIONAL_TEXT if out["optional_count"] else EMPTY_TEXT)
                # The page prints the price of an optional line too.
                if any(x.get("needs_price") for x in out["lines"]):
                    raise _refused(409, "quote_needs_price", NEEDS_PRICE_TEXT)
                details = await _company(db)
                # ⚠️ The page prints the GSTIN of today. Another state would sell with a tax
                # that is not its own. A quote with no sum has nothing to contradict.
                tax = out.get("tax")
                # Off the flag, no first page prints a sum. One save takes it away.
                if tax and tax["reason"] is None and (
                        tax["seller_state"] != _selling_state(details)
                        or (not out["issued_at"] and not flags.quote_tax_allowed(_org()))):
                    raise _refused(409, "quote_tax_changed",
                                   TAX_FIXED_TEXT if out["issued_at"] else TAX_MOVED_TEXT)
                deal = await load_row(db, DEALS.table, out["deal_id"])
                pictures = await _pictures(db, out, details)
            if out["number"] is None and out["issued_at"] is None:
                async with _tenant_session() as db:
                    out["number"] = await _number(db, out["deal_id"], details["numbers"])
            pdf = await lay_out("document", pdf_render.quote_source(
                quote_document.quote_layout(out, details, await org_logo(), pictures)))
        if row.issued_at is None:
            async with _tenant_session() as db:
                await _issue(db, quote_id, row)
    except LogoType as exc:
        raise _refused(exc.status, exc.code, str(exc)) from None
    except pdf_render.PdfRenderError as exc:
        raise _refused(exc.status, "pdf_failed", str(exc)) from None
    _log.info("crm.quotes.downloaded", quote_id=out["id"], first=out["issued_at"] is None,
              bytes=len(pdf))
    name = quote_document.file_name(out, deal.name if deal is not None else None)
    return Response(pdf, media_type="application/pdf", headers={
        "Content-Disposition": pdf_render.attachment_disposition(name),
        "Cache-Control": "no-store", **type_guard("application/pdf")})


__all__ = ["MAX_ALL_QUOTES", "MAX_LINES", "MAX_QUOTES", "forget", "quote_out"]
