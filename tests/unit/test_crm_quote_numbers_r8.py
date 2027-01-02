"""R8 — the number of a quote (OI-6b-3, task 7495).

Spec: ``project-docs/specs/organization_identity.md`` §4a. Code: ``_number`` of
``routes/crm/quotes.py``. The form of the series is ``test_org_document_details.py``.

What this proves against a REAL Postgres, as the NON-privileged role of the phase-4
rehearsal, through the real ``/crm`` router, with two organizations:

1. The migration runs again with no change.
2. Two first downloads at once on two deals give two numbers. Two of one quote give one.
3. A failed page and a second try use one number, and ``updated_at`` stays.
4. No number comes twice: not after a deal goes for good, and not after a lower start.
5. A new prefix changes no old quote. Two organizations count apart.
6. The page, the file name, each answer and ``quotes.csv`` show the number.

⚠️ Without ``TENANT_LADDER_DATABASE_URL`` every test here SKIPS, and the run reads green.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
import subprocess
from typing import Any
from urllib.parse import unquote

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from gateway import pdf_render

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_product_r8 import _app_dsn, _call, _member
from tests.unit.test_crm_quote_pdf_r8 import (  # noqa: F401
    _ROOT,
    _company,
    _pdf,
    _seen,
    _text,
    pq,
)
from tests.unit.test_crm_quotes_r8 import (  # noqa: F401
    _details,
    _in_org,
    _item,
    _no,
    _ok,
    _product,
    _quote,
    _stored,
    qs,
)
from tests.unit.test_crm_recycle_r8 import _make, _run, ns  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

GSTIN = "27AAPFU0939F1ZV"


@pytest.fixture
def nq(pq):
    """Two organizations that gave no number yet."""
    def clear() -> None:
        for org in (pq.org_a, pq.org_b):
            _run(pq, "DELETE FROM crm_quote_numbers WHERE organization_id = CAST(:o AS uuid)",
                 o=org)
    clear()
    yield pq
    clear()


def _series(p: Any, org: str, prefix: str, start: str) -> None:
    doc = _company("Kite", GSTIN)
    doc["numbers"].update(prefix=prefix, start=start)
    _details(p, org, doc)


async def _new(p: Any, org: str, deal: str | None = None) -> Any:
    return await _quote(p, org, deal or _make(p, org, "crm_deals"),
                        _item(await _product(p, org, "1250.50")))


async def _now(p: Any, org: str, quote: Any) -> Any:
    return await _ok(p, _member(org), "GET", f"/crm/quotes/{quote['id']}")


def _held(p: Any, org: str) -> list[tuple[int, str]]:
    return [tuple(r) for r in _run(
        p, "SELECT seq, number FROM crm_quote_numbers WHERE organization_id = CAST(:o AS uuid) "
           "ORDER BY seq", o=org)]


def test_r8_the_migration_runs_again(qs) -> None:
    files = [f for f in (_ROOT / "infra" / "postgres").glob("*.sql")
             if "CREATE TABLE IF NOT EXISTS crm_quote_numbers" in f.read_text(encoding="utf-8")]
    assert len(files) == 1
    dsn = qs.admin_engine.url.set(drivername="postgresql").render_as_string(hide_password=False)
    for _ in range(2):
        done = subprocess.run(["psql", dsn, "-v", "ON_ERROR_STOP=1", "-q", "-f", str(files[0])],
                              capture_output=True, text=True, check=False)
        assert done.returncode == 0, done.stderr


async def test_r8_first_downloads_at_once_give_one_number_to_each_deal(nq, app_engine) -> None:
    """Mutations: no lock on the series; a number for each quote and not for each deal."""
    member = _member(nq.org_a)
    quotes = [await _new(nq, nq.org_a) for _ in range(3)]
    got = await asyncio.gather(*(
        _call(nq, member, "POST", f"/crm/quotes/{q['id']}/pdf", _seen(q))
        for q in (*quotes, quotes[0])))
    # The renderer takes a few pages at a time, so one more press gets each page.
    for q, r in zip((*quotes, quotes[0]), got, strict=True):
        assert r.status_code == 200 or r.status_code in (429, 503), r.text
        await _pdf(nq, member, q)
    said = [(await _now(nq, nq.org_a, q))["number"] for q in quotes]
    assert sorted(said) == ["0001", "0002", "0003"]
    assert _held(nq, nq.org_a) == [(1, "0001"), (2, "0002"), (3, "0003")]


async def test_r8_two_takers_of_one_series_wait_in_turn(nq, app_engine) -> None:
    """The database alone, with no renderer. Each transaction reads the series of the one
    before it. Mutation: no lock, and then the key of the table refuses one of them."""
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.crm import quotes

    deals = [_make(nq, nq.org_a, "crm_deals") for _ in range(4)]

    async def take(deal: str) -> str:
        async with quotes._tenant_session() as db:
            number = await quotes._number(db, deal, {"prefix": "", "start": "1"})
            await asyncio.sleep(0.05)
            return number

    scope = bind_tenant(nq.org_a)
    try:
        async with tenant_engine_scope(_app_dsn(nq)):
            got = await asyncio.gather(*(take(d) for d in (*deals, deals[0])))
    finally:
        release_tenant(scope)
    assert sorted(set(got)) == ["0001", "0002", "0003", "0004"] and got[0] == got[4]


async def test_r8_a_failed_page_and_a_second_try_use_one_number(
    nq, app_engine, monkeypatch) -> None:
    """Mutations: a number in the transaction of ``issued_at``; a new ``updated_at``."""
    member = _member(nq.org_a)
    quote = await _new(nq, nq.org_a)
    before = _stored(nq, nq.org_a)
    with monkeypatch.context() as broken:
        broken.setattr(pdf_render, "_worker_argv", lambda kind: ["false"])
        for _ in range(2):
            await _no(nq, member, "POST", f"/crm/quotes/{quote['id']}/pdf", _seen(quote), 422,
                      "pdf_failed")
    assert _stored(nq, nq.org_a) == before, "the quote itself does not change"
    assert _held(nq, nq.org_a) == [(1, "0001")]
    await _pdf(nq, member, quote)
    assert _held(nq, nq.org_a) == [(1, "0001")]


async def test_r8_a_refused_download_takes_no_number(nq, app_engine) -> None:
    empty = await _quote(nq, nq.org_a, _make(nq, nq.org_a, "crm_deals"))
    await _no(nq, _member(nq.org_a), "POST", f"/crm/quotes/{empty['id']}/pdf", _seen(empty),
              409, "quote_empty")
    assert _held(nq, nq.org_a) == []


async def test_r8_no_number_comes_twice(nq, app_engine) -> None:
    """A deal that goes for good leaves its number, and a lower start gives no old one.
    Mutations: ``forget`` takes the number too; the start counts alone."""
    from gateway.routes.crm import quotes

    member = _member(nq.org_a)
    _series(nq, nq.org_a, "KM-", "142")
    first = await _new(nq, nq.org_a)
    await _pdf(nq, member, first)
    await _in_org(nq, nq.org_a, lambda db: quotes.forget(db, "deals", [first["deal_id"]]))
    _series(nq, nq.org_a, "KM-", "5")
    second = await _new(nq, nq.org_a)
    await _pdf(nq, member, second)
    _series(nq, nq.org_a, "KM-", "12000")
    third = await _new(nq, nq.org_a)
    await _pdf(nq, member, third)
    assert [n for _, n in _held(nq, nq.org_a)] == ["KM-0142", "KM-0143", "KM-12000"]


async def test_r8_a_new_prefix_changes_no_old_quote(nq, app_engine) -> None:
    """The next version of a numbered deal keeps the number too, and org B counts apart."""
    member, other = _member(nq.org_a), _member(nq.org_b)
    _series(nq, nq.org_a, "KM-", "1")
    deal = _make(nq, nq.org_a, "crm_deals")
    one = await _new(nq, nq.org_a, deal)
    await _pdf(nq, member, one)
    _series(nq, nq.org_a, "QTN/26-27/", "1")
    two = await _new(nq, nq.org_a, deal)
    assert two["number"] == "KM-0001", "a draft of the same deal shows the number already"
    await _pdf(nq, member, two)
    assert (await _now(nq, nq.org_a, one))["number"] == "KM-0001"
    new = await _new(nq, nq.org_a)
    await _pdf(nq, member, new)
    assert (await _now(nq, nq.org_a, new))["number"] == "QTN/26-27/0002"
    theirs = await _new(nq, nq.org_b)
    await _pdf(nq, other, theirs)
    assert _held(nq, nq.org_b) == [(1, "0001")]


async def test_r8_each_place_shows_the_number(nq, app_engine) -> None:
    """Mutations: the list, the CSV, the page or the file name without it."""
    from gateway.routes.crm import quotes

    member = _member(nq.org_a)
    _series(nq, nq.org_a, "QTN/", "7")
    quote = await _new(nq, nq.org_a)
    assert quote["number"] is None
    r = await _pdf(nq, member, quote)
    assert "Quote number" in _text(r.content) and "QTN/0007" in _text(r.content)
    assert "Quotation QTN/0007, version 1" in _text(r.content)
    name = unquote(r.headers["content-disposition"].split("filename*=UTF-8''")[1])
    assert name.startswith("Quote QTN-0007 ") and name.endswith(" version 1 DRAFT.pdf")
    listed = await _ok(nq, member, "GET", f"/crm/deals/{quote['deal_id']}/quotes")
    assert [q["number"] for q in listed["quotes"]] == ["QTN/0007"]

    async def copied(db: Any) -> list[list[Any]]:
        return [x async for page in quotes.copy_pages(db, nq.org_a, lines=False) for x in page]

    rows = await _in_org(nq, nq.org_a, copied)
    at = quotes.COPY_QUOTES.index("number")
    assert [x[at] for x in rows if x[0] == quote["id"]] == ["QTN/0007"]
    assert get_settings().crm_quote_tax_orgs == "", "the number needs no GST"
