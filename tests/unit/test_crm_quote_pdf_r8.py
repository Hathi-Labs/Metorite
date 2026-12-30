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
   failure sets nothing. A save and a delete that wait for it get 409.
5. Each refusal, and no word of the bank in an answer or a log line.

⚠️ Without ``TENANT_LADDER_DATABASE_URL`` every test here SKIPS, and the run reads green.
A skip is not a pass.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
import base64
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


async def _pdf(p: Any, user: Any, quote: str) -> Any:
    r = await _call(p, user, "POST", f"/crm/quotes/{quote}/pdf")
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
    buyers = (("Asha", "27AAPFU0939F1ZV", "1111.11"), ("Meena", "29AAGCB7383J1Z4", "2222.22"),
              ("Ravi", "33AAACH7409R1Z8", "3333.33"), ("Leela", "24AAACC1206D1ZM", "4444.44"))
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
                       f"41100{n}", f"{price[0]},{price[1:]}"]
    company = {pq.org_a: "Kite", pq.org_b: "Heron"}
    for name, (quote, org) in made.items():
        for _ in range(2):
            got = await _pdf(pq, _member(org), quote["id"])
            text = _text(got.content)
            for word in (*words[name], f"{company[org]} Private Limited", f"{company[org]} Road",
                         f"{company[org]}ACCOUNT", f"{company[org]} terms", "DRAFT"):
                assert word in text, (name, word)
            others = [w for n, ws in words.items() if n != name for w in ws]
            others += [w for o, w in company.items() if o != org]
            assert [w for w in others if w in text] == []
            assert text.count(dict((b[0], b[1]) for b in buyers)[name]) >= 2
        assert _colour(got.content)[0 if org == pq.org_a else 2] > 150
        other = pq.org_b if org == pq.org_a else pq.org_a
        await _no(pq, _admin(other), "POST", f"/crm/quotes/{quote['id']}/pdf", None, 404,
                  "quote_not_found")


async def test_r8_a_second_download_gives_the_same_page(pq, app_engine) -> None:
    """The lines stay. The head follows the company details, which is a stated limit."""
    deal, product = _make(pq, pq.org_a, "crm_deals"), await _product(pq, pq.org_a, "1250.50")
    quote = await _quote(pq, pq.org_a, deal, _item(product, "3", 750))
    first = await _pdf(pq, _member(pq.org_a), quote["id"])
    when = _when(pq, quote["id"])
    await _price(pq, pq.org_a, await _product(pq, pq.org_a, None), "9.00")
    second = await _pdf(pq, _admin(pq.org_a), quote["id"])
    assert _text(first.content) == _text(second.content)
    assert _when(pq, quote["id"]) == when, "the first download keeps its time"
    _details(pq, pq.org_a, _company("Osprey", "27AAPFU0939F1ZV"))
    text = _text((await _pdf(pq, _member(pq.org_a), quote["id"])).content)
    assert "Osprey Private Limited" in text and "3,470.14" in text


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
        text = _text((await _pdf(pq, user, made["id"])).content)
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
        await _no(pq, member, "POST", f"{path}/pdf", None, 422, "pdf_failed")
        broken.setattr(pdf_render, "RENDER_TIMEOUT_S", 0.3)
        broken.setattr(pdf_render, "_worker_argv", lambda kind: ["sleep", "9"])
        await _no(pq, member, "POST", f"{path}/pdf", None, 503, "pdf_failed")
    assert _stored(pq, pq.org_a) == before
    assert not pdf_render._members_rendering and not pdf_render._orgs_rendering
    saved = await _ok(pq, member, "PUT", path, _save(quote))
    assert saved["issued_at"] is None
    await _pdf(pq, member, quote["id"])
    assert _when(pq, quote["id"]) is not None


@pytest.mark.parametrize("method", ["PUT", "DELETE"])
async def test_r8_a_write_that_waits_for_the_download_gets_409(
        pq, app_engine, monkeypatch, method) -> None:
    """The write comes while the page is laid out. Mutations: no lock in the download; the
    check of ``issued_at`` before the lock of the write."""
    member = _member(pq.org_a)
    quote = await _quote(pq, pq.org_a, _make(pq, pq.org_a, "crm_deals"),
                         _item(await _product(pq, pq.org_a)))
    path, real = f"/crm/quotes/{quote['id']}", pdf_render._run_child
    holds, seen = asyncio.Event(), []

    async def slow(*args: Any) -> bytes:
        holds.set()
        for _ in range(100):
            waits = _run(pq, "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = "
                             "'Lock' AND datname = current_database() "
                             "AND query LIKE 'SELECT 1 FROM crm_quotes%'")[0][0]
            if waits:
                seen.append(waits)
                break
            await asyncio.sleep(0.1)
        return await real(*args)

    monkeypatch.setattr(pdf_render, "_run_child", slow)
    pdf, late = await _together(pq, member, [
        ("POST", f"{path}/pdf", None), (method, path, _save(quote) if method == "PUT" else None)],
        after=holds)
    assert seen, "the write never waited for the download"
    assert pdf.status_code == 200, pdf.text
    assert (late.status_code, late.json()["detail"]["code"]) == (409, "quote_issued")
    assert [x["id"] for x in (await _ok(pq, member, "GET", path))["lines"]] == [
        x["id"] for x in quote["lines"]]


async def test_r8_a_download_waits_for_a_save_and_prints_it(pq, app_engine, monkeypatch) -> None:
    """Mutation: the read of the lines before the lock."""
    from gateway.routes.crm import quotes

    member = _member(pq.org_a)
    quote = await _quote(pq, pq.org_a, _make(pq, pq.org_a, "crm_deals"),
                         _item(await _product(pq, pq.org_a, "100.00")))
    path, real, holds = f"/crm/quotes/{quote['id']}", quotes._put_lines, asyncio.Event()

    async def slow(*args: Any) -> None:
        holds.set()
        await asyncio.sleep(1)
        await real(*args)

    monkeypatch.setattr(quotes, "_put_lines", slow)
    line = {**_save(quote)["lines"][0], "qty": "7"}
    saved, pdf = await _together(pq, member, [
        ("PUT", path, _save(quote, line)), ("POST", f"{path}/pdf", None)], after=holds)
    assert (saved.status_code, pdf.status_code) == (200, 200), pdf.text
    assert "700.00" in _text(pdf.content)


async def test_r8_a_time_that_does_not_land_gives_no_page(pq, app_engine, monkeypatch) -> None:
    """A write that fails gives no page. Mutation: a fault of the write that the route hides."""
    from gateway.routes.crm import quotes

    quote = await _quote(pq, pq.org_a, _make(pq, pq.org_a, "crm_deals"),
                         _item(await _product(pq, pq.org_a)))
    monkeypatch.setattr(quotes, "_ISSUE_SQL", quotes._ISSUE_SQL.replace(
        "clock_timestamp()", "CAST('no time' AS timestamptz)"))
    with pytest.raises(Exception, match="no time"):
        await _call(pq, _member(pq.org_a), "POST", f"/crm/quotes/{quote['id']}/pdf")
    assert _when(pq, quote["id"]) is None


async def test_r8_a_download_that_waits_holds_no_connection(pq, app_engine, monkeypatch) -> None:
    """One member gets 429 at once. Three members of one org take turns, and only the turn
    that runs has a transaction. Mutation: the session before the turn of the renderer."""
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
    got = await _together(pq, _member(pq.org_a), [("POST", path, None)] * 4, after=holds)
    assert sorted(r.status_code for r in got) == [200, 429, 429, 429]
    names = iter(range(9))
    monkeypatch.setattr(quotes, "actor", lambda user: f"rep{next(names)}@opm1b-r8.test")
    holds.clear()
    got = await _together(pq, _member(pq.org_a), [("POST", path, None)] * 3, after=holds)
    assert [r.status_code for r in got] == [200, 200, 200], [r.text[:200] for r in got]
    assert opened == [1] * 4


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

    async def refused(quote: str, status: int, code: str) -> None:
        r = await _call(pq, member, "POST", f"/crm/quotes/{quote}/pdf")
        assert (r.status_code, r.json()["detail"]["code"]) == (status, code), r.text
        answers.append(r.text)

    await refused(bare["id"], 409, "quote_needs_price")
    await refused(empty["id"], 409, "quote_empty")
    for bad in ("no-id", str(uuid.uuid4())):
        await refused(bad, 404, "quote_not_found")
    nameless = _company("Kite", "27AAPFU0939F1ZV")
    nameless["company"]["legal_name"] = ""
    for stored in (None, nameless):
        _details(pq, o, stored)
        await refused(good["id"], 409, "company_details_missing")
    _details(pq, o, {"company": "KiteACCOUNT"})
    await refused(good["id"], 503, "company_details_unread")
    _details(pq, o, _company("Kite", "27AAPFU0939F1ZV"))
    with monkeypatch.context() as broken:
        broken.setattr(document_details, "_READ_SQL",
                       "SELECT 'KiteACCOUNT' FROM no_such_table WHERE :key = ''")
        await refused(good["id"], 503, "company_details_unread")
    with monkeypatch.context() as off:
        off.setattr(get_settings(), "org_document_details_orgs", pq.org_b, raising=False)
        await refused(good["id"], 409, "company_details_off")
    _set(pq, o, "branding", _uri(b"GIF89a" + b"\0" * 40, "image/gif"))
    await refused(good["id"], 422, "logo_type")
    for quote in (good, bare, empty):
        assert _when(pq, quote["id"]) is None
    # With no logo, the page has none, and the name of the company stands alone.
    _set(pq, o, "branding", None)
    with pymupdf.open(stream=(await _pdf(pq, member, good["id"])).content, filetype="pdf") as doc:
        assert doc[0].get_images() == []
    said = "".join(answers) + "".join(capfd.readouterr())
    assert "ACCOUNT" not in said and "Kite Bank" not in said


async def test_r8_the_name_of_the_file_is_the_buyer_and_the_version(pq, app_engine) -> None:
    deal = _make(pq, pq.org_a, "crm_deals", name='Deal "A"/B\r\nX-Bad: 1')
    product = await _product(pq, pq.org_a)
    for buyer, name in (
            ("आशा ट्रेडर्स", "Quote आशा ट्रेडर्स version 1 DRAFT.pdf"),
            ('A"b\\c/d:e', "Quote A_b_c_d e version 2 DRAFT.pdf"),
            ("", "Quote Deal _A__B X-Bad 1 version 3 DRAFT.pdf")):
        quote = await _quote(pq, pq.org_a, deal, _item(product), bill_to={"name": buyer})
        r = await _pdf(pq, _member(pq.org_a), quote["id"])
        said = r.headers["content-disposition"]
        assert said.startswith("attachment; ") and "\r" not in said and "x-bad" not in r.headers
        assert unquote(said.split("filename*=UTF-8''")[1]) == name
        assert (r.headers["x-content-type-options"], r.headers["cache-control"]) == (
            "nosniff", "no-store")


