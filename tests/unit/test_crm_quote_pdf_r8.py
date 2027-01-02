"""R8 — the PDF of a quote, marked DRAFT (CRX 10g-3, task 7296).

Spec: ``project-docs/specs/crm_complete.md`` §16 10g. Code: ``quote_pdf`` of
``routes/crm/quotes.py``, ``quote_document.py`` and the format ``quote`` of
``gateway/pdf_render.py``. The page alone is ``test_crm_quote_document.py``.

What this proves against a REAL Postgres, as the NON-privileged role of the phase-4
rehearsal, through the real ``/crm`` router and the real child process, with two
organizations and two customers each:

1. The migration runs again with no change.
2. Each PDF holds the text of its own customer, organization and logo, and no other.
3. The money of the page is the hand count of the 20 quotes.
4. The first download sets ``issued_at``, after the page and before the first byte. A
   failure sets nothing. The layout holds no lock, and a quote that changed meanwhile is 409.
5. Each refusal, and no word of the bank in an answer or a log line.

⚠️ Without ``TENANT_LADDER_DATABASE_URL`` every test here SKIPS, and the run reads green.
A skip is not a pass.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import re
import subprocess
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import pytest

pytest.importorskip("sqlalchemy")

import pymupdf
from acb_common import get_settings
from gateway import pdf_render
from sqlalchemy import text as sa_text

from tests.unit._crm_quote_sums import QUOTES
from tests.unit.test_crm_product_r8 import _admin, _app_dsn, _call, _member
from tests.unit.test_crm_quotes_r8 import (  # noqa: F401
    _details,
    _item,
    _no,
    _ok,
    _price,
    _product,
    _quote,
    _save,
    _stored,
    _together,
    qs,
)
from tests.unit.test_crm_recycle_r8 import _make, _run, ns  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_ROOT = Path(__file__).resolve().parents[2]


def _logo(red: int, green: int, blue: int) -> bytes:
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 20), False)
    pix.set_rect(pix.irect, (red, green, blue))
    return pix.tobytes("png")


def _set(p: Any, org: str, key: str, value: Any) -> None:
    _run(p, "DELETE FROM org_settings WHERE organization_id = CAST(:o AS uuid) AND key = :k",
         o=org, k=key)
    if value is not None:
        _run(p, "INSERT INTO org_settings (organization_id, key, value) "
                "VALUES (CAST(:o AS uuid), :k, CAST(:v AS jsonb))",
             o=org, k=key, v=json.dumps(value))


def _uri(data: bytes, mime: str = "image/png") -> dict[str, Any]:
    return {"logo": {"dataUri": f"data:{mime};base64,{base64.b64encode(data).decode()}"}}


def _company(word: str, gstin: str) -> dict[str, Any]:
    """The details of a company whose each word holds *word*."""
    from gateway.document_details import empty_doc

    doc = empty_doc()
    doc["company"].update(legal_name=f"{word} Private Limited", gstin=gstin,
                          registered_address=f"1 {word} Road\nPune",
                          email=f"sales@{word.lower()}.example")
    doc["payment"].update(bank_name=f"{word} Bank", account_number=f"{word}ACCOUNT",
                          ifsc="SBIN0001234", payment_terms=f"{word} terms")
    return doc


@pytest.fixture
def pq(qs, monkeypatch):
    """Two orgs with the quotes, the company details and a logo of their own."""
    from acb_common import org_settings
    from acb_common.dsn import conninfo

    monkeypatch.setattr(get_settings(), "org_document_details_orgs", "*", raising=False)
    # The logo has its own reader of the settings, with its own connection.
    monkeypatch.setattr(org_settings, "_conninfo", lambda: conninfo(_app_dsn(qs)))
    looks = {qs.org_a: ("Kite", "27AAPFU0939F1ZV", (200, 10, 10)),
             qs.org_b: ("Heron", "29AAGCB7383J1Z4", (10, 10, 200))}
    for org, (word, gstin, colour) in looks.items():
        _details(qs, org, _company(word, gstin))
        _set(qs, org, "branding", _uri(_logo(*colour)))
    yield qs
    for org in looks:
        _details(qs, org, None)
        _set(qs, org, "branding", None)


def _seen(quote: Any) -> dict[str, Any]:
    """The body of a download: the version that the page shows."""
    return {"updated_at": quote["updated_at"]}


async def _pdf(p: Any, user: Any, quote: Any) -> Any:
    r = await _call(p, user, "POST", f"/crm/quotes/{quote['id']}/pdf", _seen(quote))
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf" and r.content.startswith(b"%PDF")
    return r


def _text(pdf: bytes) -> str:
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        return "\n".join(page.get_text() for page in doc)


def _colour(pdf: bytes) -> tuple[int, ...]:
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        images = doc[0].get_images()
        assert len(images) == 1
        return tuple(pymupdf.Pixmap(doc, images[0][0]).pixel(5, 5))


def _when(p: Any, quote: str) -> Any:
    return _run(p, "SELECT issued_at FROM crm_quotes WHERE id = CAST(:q AS uuid)", q=quote)[0][0]


# ── 1. The migration ────────────────────────────────────────────────────────


def test_r8_the_migration_runs_again(qs) -> None:
    files = [f for f in (_ROOT / "infra" / "postgres").glob("*.sql")
             if "ADD COLUMN IF NOT EXISTS issued_at" in f.read_text(encoding="utf-8")]
    assert len(files) == 1
    dsn = qs.admin_engine.url.set(drivername="postgresql").render_as_string(hide_password=False)
    for _ in range(2):
        done = subprocess.run(["psql", dsn, "-v", "ON_ERROR_STOP=1", "-q", "-f", str(files[0])],
                              capture_output=True, text=True, check=False)
        assert done.returncode == 0, done.stderr
    assert tuple(_run(qs, "SELECT is_nullable, column_default FROM information_schema.columns "
                          "WHERE table_name = 'crm_quotes' AND column_name = 'issued_at'")[0]) == (
        "YES", None)


# ── 2. No page holds a word of another ──────────────────────────────────────


async def test_r8_each_pdf_holds_its_own_customer_and_its_own_company(pq, app_engine) -> None:
    """Mutations: the details, the logo or the lines of another org; a quote of another
    deal."""
    made: dict[str, tuple[Any, str]] = {}
    words: dict[str, list[str]] = {}
    buyers = (("Asha", "27AAKFA1111A1ZC", "1111.11"), ("Meena", "27AAKFM2222B1ZS", "2222.22"),
              ("Ravi", "27AAKFR3333C1ZF", "3333.33"), ("Leela", "27AAKFL4444D1ZD", "4444.44"))
    for n, (name, gstin, price) in enumerate(buyers):
        org = (pq.org_a, pq.org_b)[n // 2]
        buyer = {"name": f"{name} Traders", "address": f"9 {name} Lane", "state_code": "MH",
                 "pin": f"41100{n}", "gstin": gstin}
        quote = await _quote(
            pq, org, _make(pq, org, "crm_deals", name=f"{name} deal"),
            _item(await _product(pq, org, price)), {"kind": "note", "text": f"For {name} only"},
            bill_to=buyer, ship_to={**buyer, "address": f"7 {name} Yard"})
        made[name] = (quote, org)
        words[name] = [f"{name} Traders", f"{name} Lane", f"{name} Yard", f"For {name} only",
                       f"41100{n}", f"{price[0]},{price[1:]}", gstin]
    company = {pq.org_a: "Kite", pq.org_b: "Heron"}
    taxes = {pq.org_a: "27AAPFU0939F1ZV", pq.org_b: "29AAGCB7383J1Z4"}
    for name, (quote, org) in made.items():
        for _ in range(2):
            got = await _pdf(pq, _member(org), quote)
            text = _text(got.content)
            for word in (*words[name], f"{company[org]} Private Limited", f"{company[org]} Road",
                         f"{company[org]}ACCOUNT", f"{company[org]} terms", taxes[org], "DRAFT"):
                assert word in text, (name, word)
            others = [w for n, ws in words.items() if n != name for w in ws]
            others += [w for of in (company, taxes) for o, w in of.items() if o != org]
            assert [w for w in others if w in text] == []
            assert text.count(words[name][-1]) == 2, "one for each address"
        assert _colour(got.content)[0 if org == pq.org_a else 2] > 150
        other = pq.org_b if org == pq.org_a else pq.org_a
        await _no(pq, _admin(other), "POST", f"/crm/quotes/{quote['id']}/pdf",
                  _seen(quote), 404, "quote_not_found")


async def test_r8_a_second_download_gives_the_same_page(pq, app_engine) -> None:
    """The lines stay. The head follows the company details, which is a stated limit."""
    deal, product = _make(pq, pq.org_a, "crm_deals"), await _product(pq, pq.org_a, "1250.50")
    quote = await _quote(pq, pq.org_a, deal, _item(product, "3", 750))
    first = await _pdf(pq, _member(pq.org_a), quote)
    when = _when(pq, quote["id"])
    await _price(pq, pq.org_a, await _product(pq, pq.org_a, None), "9.00")
    second = await _pdf(pq, _admin(pq.org_a), quote)
    assert _text(first.content) == _text(second.content)
    assert _when(pq, quote["id"]) == when, "the first download keeps its time"
    _details(pq, pq.org_a, _company("Osprey", "27AAPFU0939F1ZV"))
    text = _text((await _pdf(pq, _member(pq.org_a), quote)).content)
    assert "Osprey Private Limited" in text and "3,470.14" in text


async def test_r8_each_org_prints_its_own_columns(pq, app_engine) -> None:
    """Org A turns two columns off. Mutation: the format of another org."""
    made = {}
    for org in (pq.org_a, pq.org_b):
        made[org] = await _quote(
            pq, org, _make(pq, org, "crm_deals"), _item(await _product(pq, org, "1250.50")))
    mine = _company("Kite", "27AAPFU0939F1ZV")
    mine["format"].update(hsn_sac="hide", discount="hide")
    _details(pq, pq.org_a, mine)
    a = _text((await _pdf(pq, _member(pq.org_a), made[pq.org_a])).content)
    b = _text((await _pdf(pq, _member(pq.org_b), made[pq.org_b])).content)
    assert [w in a for w in ("HSN/SAC", "Discount", "Unit")] == [False, False, True]
    assert [w in b for w in ("HSN/SAC", "Discount", "Unit")] == [True] * 3


def _picture_row(p: Any, org: str, product: str, pdf_colour: tuple[int, int, int]) -> None:
    """The picture of a product, as the route stores it."""
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 40), False)
    pix.set_rect(pix.irect, pdf_colour)
    data = pix.tobytes("jpeg")
    with p.admin_engine.begin() as c:
        c.execute(sa_text(
            "INSERT INTO studio_record_files (organization_id, package_id, object_id, record_id, "
            "field_key, name, mime, size_bytes, content, created_by, source) "
            "SELECT r.organization_id, o.package_id, r.object_id, r.id, 'picture', 'a.jpg', "
            "'image/jpeg', :n, :d, 'rep@x.test', 'render' FROM studio_records r "
            "JOIN studio_objects o ON o.id = r.object_id "
            "WHERE r.id = CAST(:i AS uuid) AND r.organization_id = CAST(:o AS uuid)"),
            {"n": len(data), "d": data, "i": product, "o": org})


async def test_r8_a_page_prints_the_pictures_of_its_own_products(pq, app_engine, monkeypatch) -> None:
    """Org A turns the column on, and org B does not. A failed read freezes nothing.
    Mutations: the pictures of another org; the read after the commit."""
    from gateway.routes.crm import product_pictures
    from sqlalchemy.exc import OperationalError

    made = {}
    for org, colour in ((pq.org_a, (10, 200, 10)), (pq.org_b, (10, 10, 200))):
        product = await _product(pq, org, "1250.50")
        _picture_row(pq, org, product, colour)
        made[org] = await _quote(pq, org, _make(pq, org, "crm_deals"), _item(product))
    mine = _company("Kite", "27AAPFU0939F1ZV")
    mine["format"].update(picture="show")
    _details(pq, pq.org_a, mine)

    async def lost(*_a: Any, **_k: Any) -> Any:
        raise OperationalError("read", {}, Exception("gone"))

    with monkeypatch.context() as m:
        m.setattr(product_pictures.files_store, "field_bytes", lost)
        await _no(pq, _member(pq.org_a), "POST", f"/crm/quotes/{made[pq.org_a]['id']}/pdf",
                  _seen(made[pq.org_a]), 503, "pictures_unread")
        # Org B has the column off, so nothing of it is read.
        b = (await _pdf(pq, _member(pq.org_b), made[pq.org_b])).content
    assert _when(pq, made[pq.org_a]["id"]) is None, "the quote stays open for changes"
    a = (await _pdf(pq, _member(pq.org_a), made[pq.org_a])).content
    colours = []
    with pymupdf.open(stream=a, filetype="pdf") as doc:
        for image in doc[0].get_images():
            colours.append(pymupdf.Pixmap(doc, image[0]).pixel(5, 5)[:3])
    assert len(colours) == 2, "the logo and one picture"
    assert sum(c[1] > 150 and c[0] < 60 and c[2] < 60 for c in colours) == 1, colours
    assert _colour(b)[2] > 150, "the logo of org B alone"


async def test_r8_each_org_prints_its_own_seller(pq, app_engine) -> None:
    """Org A sells from its works in Karnataka. Org B has no GST on."""
    mine = _company("Kite", "27AAPFU0939F1ZV")
    mine["premises"] = [{"name": "Works", "address": "9 Works Road", "state": "KA",
                         "gstin": "29AAPFU0939F1ZR"}]
    mine["tax"].update(mode="gst", seller_gstin="29AAPFU0939F1ZR")
    _details(pq, pq.org_a, mine)
    blank = dict.fromkeys(("name", "address", "state_code", "pin", "gstin"), "")
    said = {}
    for org in (pq.org_a, pq.org_b):
        quote = await _quote(pq, org, _make(pq, org, "crm_deals"),
                             _item(await _product(pq, org, "1250.50")),
                             bill_to={**blank, "name": "Asha", "state_code": "MH"})
        said[org] = _text((await _pdf(pq, _member(org), quote)).content)
    a, b = said[pq.org_a], said[pq.org_b]
    for word in ("9 Works Road", "GSTIN 29AAPFU0939F1ZR", "Place of supply", "Tax as applicable"):
        assert word in a, word
    assert "27AAPFU0939F1ZV" not in a and "1 Kite Road" not in a
    assert "GSTIN 29AAGCB7383J1Z4" in b and "1 Heron Road" in b and "Place of supply" not in b


# ── 3. The money ────────────────────────────────────────────────────────────


async def test_r8_the_page_prints_the_hand_count(pq, app_engine) -> None:
    """Mutations: a sum that the renderer makes; a tax from the rate of the product."""
    user, products = _admin(pq.org_a), {}
    deal = _make(pq, pq.org_a, "crm_deals")
    for sheet in QUOTES:
        lines = []
        for x in sheet.lines:
            key = (x.price, sheet.currency)
            if key not in products:
                products[key] = await _product(pq, pq.org_a, *key)
            lines.append(_item(products[key], x.qty, x.discount_bp))
        made = await _quote(pq, pq.org_a, deal, *lines, user=user, currency=sheet.currency)
        text = _text((await _pdf(pq, user, made)).content)
        said = [w.replace(",", "") for w in text.split()]
        for amount in [x.amount for x in sheet.lines] + [sheet.subtotal]:
            assert amount in said, (sheet.name, amount)
        # Each money text of the page is a price, a sum of a line or the subtotal.
        money = {w for w in said if re.fullmatch(r"\d+\.\d\d", w)}
        assert money <= {x.price for x in sheet.lines} | {x.amount for x in sheet.lines} | {
            sheet.subtotal} | {x.qty for x in sheet.lines}, sheet.name
        assert "Tax as applicable" in text


# ── 4. The first download ───────────────────────────────────────────────────


async def test_r8_a_failure_sets_nothing(pq, app_engine, monkeypatch) -> None:
    """Mutation: ``issued_at`` before the page, in a transaction of its own."""
    member = _member(pq.org_a)
    quote = await _quote(pq, pq.org_a, _make(pq, pq.org_a, "crm_deals"),
                         _item(await _product(pq, pq.org_a)))
    before = _stored(pq, pq.org_a)
    path = f"/crm/quotes/{quote['id']}"
    with monkeypatch.context() as broken:
        broken.setattr(pdf_render, "_worker_argv", lambda kind: ["false"])
        await _no(pq, member, "POST", f"{path}/pdf", _seen(quote), 422, "pdf_failed")
        broken.setattr(pdf_render, "RENDER_TIMEOUT_S", 0.3)
        broken.setattr(pdf_render, "_worker_argv", lambda kind: ["sleep", "9"])
        await _no(pq, member, "POST", f"{path}/pdf", _seen(quote), 503, "pdf_failed")
    assert _stored(pq, pq.org_a) == before
    assert not pdf_render._members_rendering and not pdf_render._orgs_rendering
    saved = await _ok(pq, member, "PUT", path, _save(quote))
    assert saved["issued_at"] is None
    await _pdf(pq, member, saved)
    assert _when(pq, quote["id"]) is not None


def _hold(p: Any, monkeypatch: Any, module: Any, nth: int) -> tuple[asyncio.Event, list[int]]:
    """The *nth* session of *module* stays open after its last statement, until another
    connection waits for one of its locks. The event says that it holds them."""
    real, held, waits, calls = module._tenant_session, asyncio.Event(), [], iter(range(1, 99))

    @contextlib.asynccontextmanager
    async def session(*args: Any, **more: Any) -> Any:
        mine = next(calls) == nth
        async with real(*args, **more) as db:
            yield db
            if mine:
                held.set()
                for _ in range(100):
                    n = _run(p, "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = "
                                "'Lock' AND datname = current_database()")[0][0]
                    if n:
                        waits.append(n)
                        break
                    await asyncio.sleep(0.1)

    monkeypatch.setattr(module, "_tenant_session", session)
    return held, waits


@pytest.mark.parametrize("act", ["save", "delete", "bin", "next"])
async def test_r8_a_write_during_the_layout_drops_the_page(
        pq, app_engine, monkeypatch, act) -> None:
    """The write starts while the page is laid out, and it does not wait for that. The
    download then waits for the write, and freezes nothing. Mutations: no second check of
    ``updated_at``; the second check before the lock; a lock during the layout; no check of
    ``replaced_by`` in the last step (CRX 10g-5)."""
    from gateway.routes.crm import quotes, records

    admin, deal = _admin(pq.org_a), _make(pq, pq.org_a, "crm_deals")
    quote = await _quote(pq, pq.org_a, deal, _item(await _product(pq, pq.org_a, "100.00")))
    path, real, layout = f"/crm/quotes/{quote['id']}", pdf_render._run_child, asyncio.Event()
    # The download opens the first session of ``quotes`` and the one of its number (OI-6b-3).
    # The write opens the third one.
    held, waits = _hold(pq, monkeypatch, *((records, 1) if act == "bin" else (quotes, 3)))

    async def slow(*args: Any) -> bytes:
        layout.set()
        await asyncio.wait_for(held.wait(), 20)
        return await real(*args)

    monkeypatch.setattr(pdf_render, "_run_child", slow)
    line = {**_save(quote)["lines"][0], "qty": "7"}
    write = {"save": ("PUT", path, _save(quote, line)), "delete": ("DELETE", path, None),
             "bin": ("DELETE", f"/crm/deals/{deal}", None), "next": (
                 "POST", f"{path}/next", {"idem_key": str(uuid.uuid4()), "today": "2027-03-10"})}[act]
    pdf, done = await _together(pq, admin, [("POST", f"{path}/pdf", _seen(quote)), write],
                                after=layout)
    assert waits, "the download never waited for the write"
    assert done.status_code == {"delete": 204, "next": 201}.get(act, 200), done.text
    assert (pdf.status_code, pdf.json()["detail"]["code"]) == (
        {"save": (409, "quote_changed"), "next": (409, "quote_replaced")}.get(
            act, (404, "quote_not_found")))
    monkeypatch.setattr(pdf_render, "_run_child", real)
    if act == "delete":
        assert _run(pq, "SELECT 1 FROM crm_quotes WHERE id = CAST(:q AS uuid)", q=quote["id"]) == []
        return
    assert _when(pq, quote["id"]) is None
    if act == "save":
        # The old version of the page stays refused, and the new one goes out.
        await _no(pq, admin, "POST", f"{path}/pdf", _seen(quote), 409, "quote_changed")
        assert "700.00" in _text((await _pdf(pq, admin, done.json())).content)


async def test_r8_a_replaced_version_keeps_its_file(pq, app_engine) -> None:
    """CRX 10g-5. The customer can have it, so a second download gives the same page, and the
    next version says nothing of the old price."""
    member, deal = _member(pq.org_a), _make(pq, pq.org_a, "crm_deals")
    quote = await _quote(pq, pq.org_a, deal, _item(await _product(pq, pq.org_a, "100.00")))
    first = _text((await _pdf(pq, member, quote)).content)
    when, path = _when(pq, quote["id"]), f"/crm/quotes/{quote['id']}"
    made = await _ok(pq, member, "POST", f"{path}/next",
                     {"idem_key": str(uuid.uuid4()), "today": "2027-03-10"}, 201)
    assert _text((await _pdf(pq, member, quote)).content) == first
    assert _when(pq, quote["id"]) == when
    assert "Old price" not in _text((await _pdf(pq, member, made)).content)


@pytest.mark.parametrize("act", ["save", "delete", "bin"])
async def test_r8_a_write_that_waits_for_the_download(pq, app_engine, monkeypatch, act) -> None:
    """The download holds the quote for its last step. A save and a delete then get 409. The
    bin takes the deal, with its issued quote. Mutations: no lock in the last step; the
    check of ``issued_at`` before the lock of the write."""
    from gateway.routes.crm import quotes

    admin, deal = _admin(pq.org_a), _make(pq, pq.org_a, "crm_deals")
    quote = await _quote(pq, pq.org_a, deal, _item(await _product(pq, pq.org_a)))
    path = f"/crm/quotes/{quote['id']}"
    held, waits = _hold(pq, monkeypatch, quotes, 3)
    write = {"save": ("PUT", path, _save(quote)), "delete": ("DELETE", path, None),
             "bin": ("DELETE", f"/crm/deals/{deal}", None)}[act]
    pdf, late = await _together(pq, admin, [("POST", f"{path}/pdf", _seen(quote)), write],
                                after=held)
    assert waits, "the write never waited for the download"
    assert pdf.status_code == 200, pdf.text
    assert _when(pq, quote["id"]) is not None
    if act == "bin":
        assert late.status_code == 200, late.text
        await _no(pq, admin, "POST", f"{path}/pdf", _seen(quote), 404, "quote_not_found")
    else:
        assert (late.status_code, late.json()["detail"]["code"]) == (409, "quote_issued")
        assert (await _ok(pq, admin, "GET", path))["lines"] == quote["lines"]


async def test_r8_two_first_downloads_give_one_time(pq, app_engine, monkeypatch) -> None:
    """The second one waits for the last step of the first, and sends the same lines. Then a
    download of an issued quote writes nothing. Mutations: a refusal of a quote that is
    issued meanwhile; a second ``issued_at``; a write for each download."""
    from gateway.routes.crm import quotes

    member = _member(pq.org_a)
    quote = await _quote(pq, pq.org_a, _make(pq, pq.org_a, "crm_deals"),
                         _item(await _product(pq, pq.org_a)))
    call = ("POST", f"/crm/quotes/{quote['id']}/pdf", _seen(quote))
    names, real = iter(range(9)), quotes._issue
    monkeypatch.setattr(quotes, "actor", lambda user: f"rep{next(names)}@opm1b-r8.test")
    held, waits = _hold(pq, monkeypatch, quotes, 3)
    times: list[Any] = []

    async def last(db: Any, *args: Any) -> None:
        await real(db, *args)
        times.append((await db.execute(sa_text(
            "SELECT issued_at FROM crm_quotes WHERE id = CAST(:q AS uuid)"),
            {"q": quote["id"]})).scalar())

    monkeypatch.setattr(quotes, "_issue", last)
    one, two = await _together(pq, member, [call, call], after=held)
    assert waits, "the second download never waited for the first"
    assert (one.status_code, two.status_code) == (200, 200), two.text
    assert _text(one.content) == _text(two.content)
    assert len(times) == 2 and times[0] == times[1] == _when(pq, quote["id"])
    await _pdf(pq, member, quote)
    assert len(times) == 2, "a download of an issued quote needs no write"


async def test_r8_a_locked_crm_holds_no_slot_of_the_renderer(
        pq, app_engine, monkeypatch) -> None:
    """A write in one CRM holds ``crm_settings``, as a reset does. The other companies share
    the one slot, and they still download. Mutation: the first session of the route reads
    the mode with a lock."""
    monkeypatch.setattr(pdf_render, "MAX_CONCURRENT_RENDERS", 1)
    made = {}
    for org in (pq.org_a, pq.org_b):
        made[org] = await _quote(pq, org, _make(pq, org, "crm_deals"),
                                 _item(await _product(pq, org)))
    laid_out, real = asyncio.Event(), pdf_render._run_child
    _run(pq, "INSERT INTO crm_settings (organization_id, mode) VALUES (CAST(:o AS uuid), "
             "'native') ON CONFLICT (organization_id) DO NOTHING", o=pq.org_a)

    async def child(*args: Any) -> bytes:
        out = await real(*args)
        laid_out.set()
        return out

    monkeypatch.setattr(pdf_render, "_run_child", child)

    def path(org: str) -> tuple[str, str, Any]:
        return "POST", f"/crm/quotes/{made[org]['id']}/pdf", _seen(made[org])

    with pq.admin_engine.begin() as reset:
        assert reset.execute(sa_text(
            "SELECT 1 FROM crm_settings WHERE organization_id = CAST(:o AS uuid) FOR UPDATE"),
            {"o": pq.org_a}).scalar() == 1
        late = asyncio.create_task(_call(pq, _member(pq.org_a), *path(pq.org_a)))
        await asyncio.wait_for(laid_out.wait(), 20)
        for _ in range(100):
            if waits := _run(pq, "SELECT count(*) FROM pg_stat_activity WHERE "
                                 "wait_event_type = 'Lock' AND datname = current_database()"
                                 )[0][0]:
                break
            await asyncio.sleep(0.1)
        assert waits, "the last step reads the mode under the lock"
        assert not pdf_render._orgs_rendering and not pdf_render._slot_semaphore().locked()
        assert not late.done()
    assert (await late).status_code == 200
    assert (await _call(pq, _member(pq.org_b), *path(pq.org_b))).status_code == 200


async def test_r8_a_download_names_the_version_that_the_page_shows(
        pq, app_engine, monkeypatch) -> None:
    """Mutation: the check of ``updated_at`` after the layout only."""
    member = _member(pq.org_a)
    quote = await _quote(pq, pq.org_a, _make(pq, pq.org_a, "crm_deals"),
                         _item(await _product(pq, pq.org_a)))
    path = f"/crm/quotes/{quote['id']}"
    newer = await _ok(pq, member, "PUT", path, _save(quote))
    with monkeypatch.context() as never:
        never.setattr(pdf_render, "_worker_argv", lambda kind: ["false"])
        await _no(pq, member, "POST", f"{path}/pdf", _seen(quote), 409, "quote_changed")
    for body in (None, {}, {"updated_at": "2027-01-01T00:00:00"}, {**_seen(newer), "x": 1}):
        assert (await _call(pq, member, "POST", f"{path}/pdf", body)).status_code == 422, body
    assert _when(pq, quote["id"]) is None
    await _pdf(pq, member, newer)


async def test_r8_a_time_that_does_not_land_gives_no_page(pq, app_engine, monkeypatch) -> None:
    """A write that fails gives no page. Mutation: a fault of the write that the route hides."""
    from gateway.routes.crm import quotes

    quote = await _quote(pq, pq.org_a, _make(pq, pq.org_a, "crm_deals"),
                         _item(await _product(pq, pq.org_a)))
    monkeypatch.setattr(quotes, "_ISSUE_SQL", quotes._ISSUE_SQL.replace(
        "clock_timestamp()", "CAST('no time' AS timestamptz)"))
    with pytest.raises(Exception, match="no time"):
        await _call(pq, _member(pq.org_a), "POST", f"/crm/quotes/{quote['id']}/pdf",
                    _seen(quote))
    assert _when(pq, quote["id"]) is None


async def test_r8_a_download_that_waits_holds_no_connection(pq, app_engine, monkeypatch) -> None:
    """One member gets 429 at once. Three members of one org take turns. No transaction is open
    while a page is laid out. Mutations: the session before the turn of the renderer; the
    layout inside the session."""
    from gateway.routes.crm import quotes

    quote = await _quote(pq, pq.org_a, _make(pq, pq.org_a, "crm_deals"),
                         _item(await _product(pq, pq.org_a)))
    path, real, holds = f"/crm/quotes/{quote['id']}/pdf", pdf_render._run_child, asyncio.Event()
    opened: list[int] = []

    async def slow(*args: Any) -> bytes:
        holds.set()
        await asyncio.sleep(1)
        opened.append(_run(pq, "SELECT count(*) FROM pg_stat_activity WHERE state <> 'idle' "
                               "AND xact_start IS NOT NULL AND pid <> pg_backend_pid() "
                               "AND datname = current_database()")[0][0])
        return await real(*args)

    monkeypatch.setattr(pdf_render, "_run_child", slow)
    got = await _together(pq, _member(pq.org_a), [("POST", path, _seen(quote))] * 4, after=holds)
    assert sorted(r.status_code for r in got) == [200, 429, 429, 429]
    names = iter(range(9))
    monkeypatch.setattr(quotes, "actor", lambda user: f"rep{next(names)}@opm1b-r8.test")
    holds.clear()
    got = await _together(pq, _member(pq.org_a), [("POST", path, _seen(quote))] * 3, after=holds)
    assert [r.status_code for r in got] == [200, 200, 200], [r.text[:200] for r in got]
    assert opened == [0] * 4


# ── 5. The refusals ─────────────────────────────────────────────────────────


async def test_r8_each_refusal_says_what_to_do_and_sets_nothing(
        pq, app_engine, monkeypatch, capfd) -> None:
    """Mutations: a price of zero for a missing one; an empty form for a fault."""
    from gateway import document_details

    o, member = pq.org_a, _member(pq.org_a)
    deal = _make(pq, o, "crm_deals")
    good = await _quote(pq, o, deal, _item(await _product(pq, o)))
    bare = await _quote(pq, o, deal, _item(await _product(pq, o, None)))
    empty = await _quote(pq, o, deal, {"kind": "note", "text": "x"})
    answers: list[str] = []

    async def refused(quote: Any, status: int, code: str) -> None:
        r = await _call(pq, member, "POST", f"/crm/quotes/{quote['id']}/pdf", _seen(quote))
        assert (r.status_code, r.json()["detail"]["code"]) == (status, code), r.text
        answers.append(r.text)

    await refused(bare, 409, "quote_needs_price")
    await refused(empty, 409, "quote_empty")
    for bad in ("no-id", str(uuid.uuid4())):
        await refused({**good, "id": bad}, 404, "quote_not_found")
    nameless = _company("Kite", "27AAPFU0939F1ZV")
    nameless["company"]["legal_name"] = ""
    for stored in (None, nameless):
        _details(pq, o, stored)
        await refused(good, 409, "company_details_missing")
    _details(pq, o, {"company": "KiteACCOUNT"})
    await refused(good, 503, "company_details_unread")
    assert "Contact support" in answers[-1] and "Try again" not in answers[-1]
    gone = _company("Kite", "27AAPFU0939F1ZV")
    gone["tax"].update(mode="gst", seller_gstin="29AAGCB7383J1Z4")
    _details(pq, o, gone)
    await refused(good, 503, "company_details_unread")
    assert "An admin corrects it" in answers[-1] and "29AAGCB" not in answers[-1]
    _details(pq, o, _company("Kite", "27AAPFU0939F1ZV"))
    with monkeypatch.context() as broken:
        broken.setattr(document_details, "_READ_SQL",
                       "SELECT 'KiteACCOUNT' FROM no_such_table WHERE :key = ''")
        await refused(good, 503, "company_details_unread")
        assert "Try again" in answers[-1]
    with monkeypatch.context() as off:
        off.setattr(get_settings(), "org_document_details_orgs", pq.org_b, raising=False)
        await refused(good, 409, "company_details_off")
    _set(pq, o, "branding", _uri(b"GIF89a" + b"\0" * 40, "image/gif"))
    await refused(good, 422, "logo_type")
    for quote in (good, bare, empty):
        assert _when(pq, quote["id"]) is None
    # With no logo, the page has none, and the name of the company stands alone.
    _set(pq, o, "branding", None)
    with pymupdf.open(stream=(await _pdf(pq, member, good)).content, filetype="pdf") as doc:
        assert doc[0].get_images() == []
    said = "".join(answers) + "".join(capfd.readouterr())
    assert "ACCOUNT" not in said and "Kite Bank" not in said


async def test_r8_the_name_of_the_file_is_the_buyer_and_the_version(pq, app_engine) -> None:
    deal = _make(pq, pq.org_a, "crm_deals", name='Deal "A"/B\r\nX-Bad: 1')
    product = await _product(pq, pq.org_a)
    for buyer, name in (
            ("आशा ट्रेडर्स", "Quote {} आशा ट्रेडर्स version 1 DRAFT.pdf"),
            ('A"b\\c/d:e', "Quote {} A_b_c_d e version 2 DRAFT.pdf"),
            ("", "Quote {} Deal _A__B X-Bad 1 version 3 DRAFT.pdf")):
        quote = await _quote(pq, pq.org_a, deal, _item(product), bill_to={"name": buyer})
        r = await _pdf(pq, _member(pq.org_a), quote)
        number = _run(pq, "SELECT number FROM crm_quote_numbers WHERE deal_id = "
                          "CAST(:d AS uuid)", d=deal)[0][0]
        said = r.headers["content-disposition"]
        assert said.startswith("attachment; ") and "\r" not in said and "x-bad" not in r.headers
        assert unquote(said.split("filename*=UTF-8''")[1]) == name.format(number)
        assert (r.headers["x-content-type-options"], r.headers["cache-control"]) == (
            "nosniff", "no-store")


