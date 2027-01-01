"""R8 — the next version of a quote, and a copy to another deal (CRX 10g-5, task 7298).

Spec: ``project-docs/specs/crm_complete.md`` §16 10g. Code: ``next_quote``, ``copy_quote`` and
``_from_old`` of ``routes/crm/quotes.py``.

What this proves against a REAL Postgres, as the NON-privileged role of the phase-4
rehearsal, through the real ``/crm`` router:

1. The next version takes the lines, the note, the addresses, the discount, the currency and
   the days. The old one is read-only from then on, over each route.
2. A changed price, unit, code or name, and a product that is gone, ask first. The server
   reads both sides, and a price that changes between the question and the yes saves nothing.
3. A copy takes the lines, and no address and no day of the old deal.
4. One key makes one version. Two members at once get one version and one clear refusal.

⚠️ Without ``TENANT_LADDER_DATABASE_URL`` every test here SKIPS, and the run reads green.
A skip is not a pass.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings

from tests.unit.test_crm_product_r8 import _admin, _call, _member, _principal
from tests.unit.test_crm_quotes_r8 import (  # noqa: F401
    BLANK,
    BUYER,
    _item,
    _no,
    _ok,
    _price,
    _product,
    _quote,
    _rate,
    _save,
    _stored,
    _today,
    _together,
    qs,
    usual,
)
from tests.unit.test_crm_recycle_r8 import _make, _run, ns  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

SHIP = {**BUYER, "address": "7 Yard Road", "pin": "411002"}
NOTE = {"kind": "note", "text": "Installation is included."}


@pytest.fixture
def nx(qs, monkeypatch):
    """The day is the real one, because ``old_price`` compares with ``created_at``."""
    _today(monkeypatch, datetime.now(UTC).date())
    return qs


def _day() -> date:
    return datetime.now(UTC).date()


def _body(**more: Any) -> dict[str, Any]:
    return {"idem_key": str(uuid.uuid4()), "today": _day().isoformat(), **more}


async def _was(p: Any, monkeypatch: Any, amount: str) -> str:
    """A product whose price started ten days ago, so a new price can start today."""
    _today(monkeypatch, _day() - timedelta(days=10))
    made = await _product(p, p.org_a, amount)
    _today(monkeypatch, _day())
    return made


async def _look(p: Any, user: Any, path: str, **more: Any) -> dict[str, Any]:
    got = await _ok(p, user, "POST", path, _body(dry_run=True, **more))
    assert got["made"] is None
    return got["draft"]


async def _make_it(p: Any, user: Any, path: str, prices: str | None = None,
                   **more: Any) -> dict[str, Any]:
    """Look, then write with the answer *prices*."""
    draft = await _look(p, user, path, **more)
    return await _ok(p, user, "POST", path, _body(seen=draft["seen"], prices=prices, **more), 201)


def _change(p: Any, product: str, **data: Any) -> None:
    """A change of a product in the catalog. Its screen writes the same document."""
    _run(p, "UPDATE studio_records SET data = data || CAST(:d AS jsonb) "
            "WHERE id = CAST(:i AS uuid)", d=json.dumps(data), i=product)


def _drop(p: Any, product: str) -> None:
    _run(p, "DELETE FROM studio_records WHERE id = CAST(:i AS uuid)", i=product)


def _age(p: Any, quote: str, days: int = 5) -> None:
    """The quote and the days of its prices, as if somebody made it *days* ago."""
    _run(p, "UPDATE crm_quotes SET created_at = created_at - make_interval(days => :n) "
            "WHERE id = CAST(:q AS uuid)", n=days, q=quote)
    _run(p, "UPDATE crm_quote_lines SET price_day = price_day - :n "
            "WHERE quote_id = CAST(:q AS uuid)", n=days, q=quote)


def _words(quote: dict[str, Any]) -> list[Any]:
    return [quote["lines"][0][k] for k in ("sku", "name", "hsn_sac", "unit")]


def _plain(line: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in line.items() if k not in ("id", "price_id", "price_day", "old_price")}


# ── 1. The next version, and the old one ────────────────────────────────────


@pytest.mark.parametrize("issued", [True, False])
async def test_r8_the_next_version_takes_all_and_the_old_one_stays(
        nx, app_engine, issued) -> None:
    """Mutations: a line, a note, an address, the discount or a day that does not come
    along; the check of ``replaced_by`` in a save, in a delete or in a download."""
    member, deal = _member(nx.org_a), _make(nx, nx.org_a, "crm_deals")
    product = await _product(nx, nx.org_a, "1250.50", "USD")
    until = (_day() + timedelta(days=9)).isoformat()
    first = await _quote(
        nx, nx.org_a, deal, {"kind": "section", "text": "Machines"}, _item(product, "3", 750),
        NOTE, bill_to=BUYER, ship_to=SHIP, currency="USD",
        quote_date=(_day() - timedelta(days=3)).isoformat(), valid_until=until)
    await _quote(nx, nx.org_a, deal, NOTE)
    path = f"/crm/quotes/{first['id']}"
    if issued:
        _run(nx, "UPDATE crm_quotes SET issued_at = now() WHERE id = CAST(:q AS uuid)",
             q=first["id"])
    before = [r for r in _stored(nx, nx.org_a) if first["id"] in r]
    made = await _ok(nx, member, "POST", f"{path}/next", _body(), 201)
    assert (made["version"], made["replaces_id"], made["issued_at"], made["replaced_by"]) == (
        3, first["id"], None, None)
    for key in ("deal_id", "currency", "quote_date", "valid_until", "bill_to", "ship_to",
                "subtotal", "state"):
        assert made[key] == first[key], key
    assert [_plain(x) for x in made["lines"]] == [_plain(x) for x in first["lines"]]
    assert not {x["id"] for x in made["lines"]} & {x["id"] for x in first["lines"]}
    # The old one: the same rows, and no route changes them.
    code = "quote_issued" if issued else "quote_replaced"
    now = await _ok(nx, member, "GET", path)
    assert now["replaced_by"] == {"id": made["id"], "version": 3}
    for user in (member, _admin(nx.org_a)):
        await _no(nx, user, "PUT", path, _save(now), 409, code)
        await _no(nx, user, "DELETE", path, None, 409, code)
        said = await _no(nx, user, "POST", f"{path}/next", _body(), 409, "quote_replaced")
        assert "Open version 3" in said["message"]
        if not issued:
            await _no(nx, user, "POST", f"{path}/pdf", {"updated_at": now["updated_at"]}, 409,
                      "quote_replaced")
    after = [r for r in _stored(nx, nx.org_a) if first["id"] in r and made["id"] not in r]
    assert after == before
    listed = (await _ok(nx, member, "GET", f"/crm/deals/{deal}/quotes"))["quotes"]
    assert [(q["version"], (q["replaced_by"] or {}).get("version")) for q in listed] == [
        (3, None), (2, None), (1, 3)]


async def test_r8_a_deleted_next_version_gives_the_old_one_its_place_back(
        nx, app_engine) -> None:
    """A draft again when nobody downloaded it, and read-only still when somebody did."""
    member, deal = _member(nx.org_a), _make(nx, nx.org_a, "crm_deals")
    first = await _quote(nx, nx.org_a, deal, NOTE)
    path = f"/crm/quotes/{first['id']}"
    made = await _ok(nx, member, "POST", f"{path}/next", _body(), 201)
    await _ok(nx, member, "DELETE", f"/crm/quotes/{made['id']}", status=204)
    first = await _ok(nx, member, "PUT", path, _save(first))
    assert first["replaced_by"] is None
    # The number of the deleted draft comes back, because nobody has it. A printed one does not.
    made = await _ok(nx, member, "POST", f"{path}/next", _body(), 201)
    assert made["version"] == 2
    _run(nx, "UPDATE crm_quotes SET issued_at = now() WHERE id = CAST(:q AS uuid)", q=made["id"])
    third = await _ok(nx, member, "POST", f"/crm/quotes/{made['id']}/next", _body(), 201)
    await _ok(nx, member, "DELETE", f"/crm/quotes/{third['id']}", status=204)
    await _no(nx, member, "DELETE", f"/crm/quotes/{made['id']}", None, 409, "quote_issued")
    fourth = [await _quote(nx, nx.org_a, deal) for _ in range(2)]
    assert [q["version"] for q in fourth] == [3, 4]
    # The number comes after the highest one, also when a lower draft went away.
    await _ok(nx, member, "DELETE", f"/crm/quotes/{fourth[0]['id']}", status=204)
    made = await _ok(nx, member, "POST", f"/crm/quotes/{made['id']}/next", _body(), 201)
    assert made["version"] == 5


async def test_r8_a_replaced_draft_does_not_use_up_the_bound(nx, app_engine, monkeypatch) -> None:
    """Nobody can delete it. Mutation: the count of each quote that nobody downloaded."""
    from gateway.routes.crm import quotes

    member, deal = _member(nx.org_a), _make(nx, nx.org_a, "crm_deals")
    last = await _quote(nx, nx.org_a, deal, NOTE)
    monkeypatch.setattr(quotes, "MAX_QUOTES", 2)
    for version in (2, 3, 4):
        last = await _ok(nx, member, "POST", f"/crm/quotes/{last['id']}/next", _body(), 201)
        assert last["version"] == version
    await _quote(nx, nx.org_a, deal, NOTE)
    await _no(nx, member, "POST", f"/crm/quotes/{last['id']}/next", _body(), 409,
              "too_many_quotes")


@pytest.mark.parametrize("past", [False, True])
async def test_r8_a_last_day_that_is_past_asks_and_does_not_come_along(
        usual, app_engine, past) -> None:
    """Mutations: the old day copied; the question left out; the day before today is past,
    and today is not."""
    from tests.unit.test_crm_quotes_r8 import DAY

    member, deal = _member(usual.org), usual.deal
    first = await _quote(usual.p, usual.org, deal, NOTE, quote_date="2027-03-01",
                         valid_until=(DAY - timedelta(days=int(past))).isoformat())
    path = f"/crm/quotes/{first['id']}/next"
    body = {"today": DAY.isoformat()}
    draft = await _look(usual.p, member, path, **body)
    want = ("2027-03-10", "2027-04-09") if past else ("2027-03-01", "2027-03-10")
    assert (draft["ended"], draft["asks"]) == ("2027-03-09" if past else None, False)
    assert (draft["new"]["quote_date"], draft["new"]["valid_until"]) == want
    if past:
        before = _stored(usual.p, usual.org)
        await _no(usual.p, member, "POST", path, _body(**body), 409, "quote_not_as_shown")
        assert _stored(usual.p, usual.org) == before
    made = await _ok(usual.p, member, "POST", path, _body(seen=draft["seen"], **body), 201)
    assert (made["quote_date"], made["valid_until"]) == want


# ── 2. The prices ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("prices", ["old", "new"])
async def test_r8_a_changed_line_asks_and_the_answer_decides(nx, app_engine, monkeypatch, prices) -> None:
    """Six lines: no change, a new price on the same day, a new name with a new unit and code,
    a product that is gone, a price that is gone, and a price that came in. Mutations: a side
    that the server does not read; ``price_day`` of an old price left at today; a mark on a
    price that did not change."""
    member, deal = _member(nx.org_a), _make(nx, nx.org_a, "crm_deals")
    same, dearer, named, gone, ended = [
        await _was(nx, monkeypatch, x) for x in ("10.00", "20.00", "30.00", "40.00", "50.00")]
    bare, late = [await _product(nx, nx.org_a, None) for _ in range(2)]
    first = await _quote(nx, nx.org_a, deal, *[_item(p, "2") for p in (
        same, dearer, named, gone, ended, bare, late)], NOTE)
    path = f"/crm/quotes/{first['id']}/next"
    await _price(nx, nx.org_a, dearer, "25.00")
    _change(nx, named, name="Printer, new model", unit="SET", sku="PRN-9",
            hsn_sac={"system": "HSN_SAC", "code": "8443"})
    _drop(nx, gone)
    _run(nx, "DELETE FROM studio_records WHERE data->'product'->>'id' = :i", i=ended)
    await _price(nx, nx.org_a, late, "7.00")
    draft = await _look(nx, member, path)
    assert draft["asks"] and draft["ended"] is None
    assert [(x["changed"], x["gone"]) for x in draft["notes"]] == [
        ([], False), (["price"], False), (["sku", "name", "hsn_sac", "unit"], False),
        (["price"], True), (["price"], False), ([], False), (["price"], False), ([], False)]
    old, new = draft["old"], draft["new"]
    assert [x.get("price") for x in old["lines"]] == [
        "10.00", "20.00", "30.00", "40.00", "50.00", None, None, None]
    assert [x.get("price") for x in new["lines"]] == [
        "10.00", "25.00", "30.00", None, None, None, "7.00", None]
    assert (new["lines"][2]["name"], new["lines"][2]["unit"], new["lines"][2]["hsn_sac"]) == (
        "Printer, new model", "SET", "8443")
    assert new["lines"][3]["name"] == "3D printer", "a product that is gone keeps its words"
    # No answer, and an answer with no look, save nothing.
    before = _stored(nx, nx.org_a)
    for bad in ({}, {"prices": prices}, {"seen": draft["seen"]}, {"seen": "", "prices": prices},
                {"seen": "0" * 64, "prices": prices}):
        await _no(nx, member, "POST", path, _body(**bad), 409, "quote_not_as_shown")
    assert _stored(nx, nx.org_a) == before
    made = await _ok(nx, member, "POST", path, _body(seen=draft["seen"], prices=prices), 201)
    assert [_plain(x) for x in made["lines"]] == draft[prices]["lines"]
    marks = [x.get("old_price") for x in made["lines"]]
    assert marks == ([False, True, False, True, True, False, False, None] if prices == "old"
                     else [False] * 7 + [None])
    today, yesterday = _day().isoformat(), (_day() - timedelta(days=1)).isoformat()
    assert made["lines"][0]["price_day"] == today
    assert made["lines"][1]["price_day"] == (yesterday if prices == "old" else today)


async def test_r8_a_price_that_changes_before_the_yes_saves_nothing(nx, app_engine, monkeypatch) -> None:
    """For both answers, and for a change of the old quote. Mutations: no compare of ``seen``;
    ``seen`` of one side only; ``prices`` with a price in the body."""
    member, deal = _member(nx.org_a), _make(nx, nx.org_a, "crm_deals")
    product = await _was(nx, monkeypatch, "20.00")
    first = await _quote(nx, nx.org_a, deal, _item(product))
    path = f"/crm/quotes/{first['id']}/next"
    await _price(nx, nx.org_a, product, "25.00")
    draft = await _look(nx, member, path)
    _run(nx, """UPDATE studio_records SET data = jsonb_set(data, '{amount,minor}', '2600')
             WHERE data->'product'->>'id' = :i AND data->'amount'->>'minor' = '2500'""", i=product)
    before = _stored(nx, nx.org_a)
    for prices in ("old", "new"):
        await _no(nx, member, "POST", path, _body(seen=draft["seen"], prices=prices), 409,
                  "quote_not_as_shown")
    assert _stored(nx, nx.org_a) == before
    draft = await _look(nx, member, path)
    line = _save(first)["lines"][0]
    saved = await _ok(nx, member, "PUT", f"/crm/quotes/{first['id']}",
                      _save(first, {**line, "qty": "9"}))
    await _no(nx, member, "POST", path, _body(seen=draft["seen"], prices="old"), 409,
              "quote_not_as_shown")
    for bad in ({"price": "1.00"}, {"lines": []}, {"prices": "mine"}, {"today": 5},
                {"dry_run": "yes"}, {"seen": "x" * 65}):
        r = await _call(nx, member, "POST", path, _body(**bad))
        assert r.status_code == 422, bad
    made = await _make_it(nx, member, path, "new")
    assert (made["lines"][0]["price"], made["lines"][0]["qty"]) == ("26.00", "9")
    assert saved["lines"][0]["price"] == "20.00"


async def test_r8_a_product_that_is_gone_with_no_price_asks(nx, app_engine) -> None:
    """No price differs, because both sides have none. Mutation: only a change asks."""
    member, deal = _member(nx.org_a), _make(nx, nx.org_a, "crm_deals")
    product = await _product(nx, nx.org_a, None)
    first = await _quote(nx, nx.org_a, deal, _item(product))
    _drop(nx, product)
    path = f"/crm/quotes/{first['id']}/next"
    draft = await _look(nx, member, path)
    assert (draft["notes"], draft["asks"]) == ([{"changed": [], "gone": True}], True)
    await _no(nx, member, "POST", path, _body(seen=draft["seen"]), 409, "quote_not_as_shown")
    assert (await _make_it(nx, member, path, "old"))["state"] == "needs_price"


@pytest.mark.parametrize("field", ["sku", "name", "unit", "hsn_sac"])
async def test_r8_each_value_of_a_product_asks_alone(nx, app_engine, field) -> None:
    """Mutation: a value that is not in ``_OF_PRODUCT``."""
    member, deal = _member(nx.org_a), _make(nx, nx.org_a, "crm_deals")
    product = await _product(nx, nx.org_a, "10.00")
    first = await _quote(nx, nx.org_a, deal, _item(product))
    _change(nx, product, **{field: {"system": "HSN_SAC", "code": "8443"} if field == "hsn_sac"
                            else "SET"})
    draft = await _look(nx, member, f"/crm/quotes/{first['id']}/next")
    assert (draft["notes"], draft["asks"]) == ([{"changed": [field], "gone": False}], True)


@pytest.mark.parametrize(("was", "now", "asks"), [
    ("5", "18", True), ("0", "5", True), ("18", "0", True), ("18", None, True), ("0", None, True),
    (None, "18", True), (None, "0", True), ("18", "18", False), (None, None, False)])
async def test_r8_each_change_of_the_gst_rate_asks(
        nx, app_engine, was, now, asks) -> None:
    """Mutations: a compare that takes 0 for no rate; a rate that comes into a line with
    none, with no question or beside its old HSN code; an answer that gives the other side; a copy with another rule."""
    parts = {None: None, "0": 0, "5": 500, "18": 1800}
    member = _member(nx.org_a)
    deal, other = _make(nx, nx.org_a, "crm_deals"), _make(nx, nx.org_a, "crm_deals")
    product = await _product(nx, nx.org_a, "10.00")
    _rate(nx, product, was)
    first = await _quote(nx, nx.org_a, deal, _item(product))
    _rate(nx, product, now)
    want = {"old": parts[was], "new": parts[now]}
    path = f"/crm/quotes/{first['id']}"
    draft = await _look(nx, member, f"{path}/next")
    assert (draft["notes"], draft["asks"]) == (
        [{"changed": ["gst_bp"] if asks else [], "gone": False}], asks)
    assert {k: draft[k]["lines"][0]["gst_bp"] for k in want} == want
    for where, side, more in ((f"{path}/copy", "old", {"deal_id": other}),
                              (f"{path}/copy", "new", {"deal_id": other}),
                              (f"{path}/next", "old", {})):
        made = await _make_it(nx, member, where, side, **more)
        assert made["lines"][0]["gst_bp"] == want[side]
    kept = await _ok(nx, member, "GET", path)
    assert kept["lines"][0]["gst_bp"] == parts[was], "the old quote stays as it was"


@pytest.mark.parametrize("side", ["old", "new"])
async def test_r8_a_price_a_rate_and_a_code_that_change_together_stay_together(
        nx, app_engine, monkeypatch, side) -> None:
    """Mutation: the old side takes the rate or the code of the new one."""
    member, deal = _member(nx.org_a), _make(nx, nx.org_a, "crm_deals")
    product = await _was(nx, monkeypatch, "20.00")
    _rate(nx, product, None)
    first = await _quote(nx, nx.org_a, deal, _item(product))
    await _price(nx, nx.org_a, product, "25.00")
    _rate(nx, product, "18")
    _change(nx, product, hsn_sac={"system": "HSN_SAC", "code": "8443"})
    path = f"/crm/quotes/{first['id']}/next"
    assert (await _look(nx, member, path))["notes"] == [
        {"changed": ["hsn_sac", "gst_bp", "price"], "gone": False}]
    line = (await _make_it(nx, member, path, side))["lines"][0]
    assert (line["price"], line["hsn_sac"], line["gst_bp"]) == (
        ("20.00", "8485", None) if side == "old" else ("25.00", "8443", 1800))


async def test_r8_a_rate_that_changes_before_the_yes_saves_nothing(nx, app_engine) -> None:
    """Mutation: a hash ``seen`` with no rate in it."""
    member, deal = _member(nx.org_a), _make(nx, nx.org_a, "crm_deals")
    product = await _product(nx, nx.org_a, "10.00")
    first = await _quote(nx, nx.org_a, deal, _item(product))
    path = f"/crm/quotes/{first['id']}/next"
    draft = await _look(nx, member, path)
    _rate(nx, product, "5")
    await _no(nx, member, "POST", path, _body(seen=draft["seen"], prices="new"), 409,
              "quote_not_as_shown")


async def test_r8_a_change_of_the_old_side_alone_saves_nothing(nx, app_engine, monkeypatch) -> None:
    """Somebody takes today's price in the old quote, so the new side stays the same. An
    empty hash is a wrong one, also when nothing asks. Mutations: ``seen`` of ``new`` only;
    an empty ``seen`` that reads as none."""
    member = _member(nx.org_a)
    deal, other = _make(nx, nx.org_a, "crm_deals"), _make(nx, nx.org_a, "crm_deals")
    product = await _was(nx, monkeypatch, "20.00")
    first = await _quote(nx, nx.org_a, deal, _item(product))
    await _price(nx, nx.org_a, product, "25.00")
    path = f"/crm/quotes/{first['id']}/next"
    draft = await _look(nx, member, path)
    line = {**_save(first)["lines"][0], "use_today_price": True}
    await _ok(nx, member, "PUT", f"/crm/quotes/{first['id']}", _save(first, line))
    now = await _look(nx, member, path)
    assert (now["new"], now["asks"]) == (draft["new"], False)
    before = _stored(nx, nx.org_a)
    copy = f"/crm/quotes/{first['id']}/copy"
    for where, more in ((path, {"seen": draft["seen"], "prices": "old"}), (path, {"seen": ""}),
                        (copy, {"seen": "", "deal_id": other})):
        await _no(nx, member, "POST", where, _body(**more), 409, "quote_not_as_shown")
    assert _stored(nx, nx.org_a) == before


@pytest.mark.parametrize("days", [-2, -1, 0, 1, 2])
async def test_r8_the_day_of_the_member_is_near_the_day_of_the_server(
        nx, app_engine, days) -> None:
    """A wrong clock cannot pick the date of the quote. A key that made a quote still
    gives it. Mutations: no bound; the bound before the key."""
    member, deal = _member(nx.org_a), _make(nx, nx.org_a, "crm_deals")
    first = await _quote(nx, nx.org_a, deal, NOTE)
    path, today = f"/crm/quotes/{first['id']}/next", (_day() + timedelta(days=days)).isoformat()
    if abs(days) > 1:
        for look in (True, False):
            said = await _no(nx, member, "POST", path, _body(today=today, dry_run=look), 422,
                             "day_not_today")
            assert said["field"] == "today"
        body = _body()
        made = await _ok(nx, member, "POST", path, body, 201)
        again = await _ok(nx, member, "POST", path, {**body, "today": today})
        assert again["id"] == made["id"]
    else:
        await _ok(nx, member, "POST", path, _body(today=today), 201)


async def test_r8_an_old_price_stays_marked_until_a_member_takes_the_new_one(
        nx, app_engine, monkeypatch) -> None:
    member, deal = _member(nx.org_a), _make(nx, nx.org_a, "crm_deals")
    product = await _was(nx, monkeypatch, "20.00")
    first = await _quote(nx, nx.org_a, deal, _item(product))
    _age(nx, first["id"])
    old_day = (_day() - timedelta(days=5)).isoformat()
    assert (await _ok(nx, member, "GET", f"/crm/quotes/{first['id']}"))["lines"][0][
        "old_price"] is False, "it was the price of that day"
    await _price(nx, nx.org_a, product, "25.00")
    _change(nx, product, name="Printer, new model", unit="SET", sku="PRN-9",
            hsn_sac={"system": "HSN_SAC", "code": "8443"})
    made = await _make_it(nx, member, f"/crm/quotes/{first['id']}/next", "old")
    assert (made["lines"][0]["price_day"], made["lines"][0]["old_price"]) == (old_day, True)
    assert _words(made) == _words(first)
    path = f"/crm/quotes/{made['id']}"
    saved = await _ok(nx, member, "PUT", path, _save(made))
    assert saved["lines"][0]["old_price"] is True
    line = {**_save(saved)["lines"][0], "use_today_price": True}
    saved = await _ok(nx, member, "PUT", path, _save(saved, line))
    assert (saved["lines"][0]["price"], saved["lines"][0]["old_price"]) == ("25.00", False)
    # The whole line is of today. Mutation: the new price beside the old HSN code.
    assert _words(saved) == ["PRN-9", "Printer, new model", "8443", "SET"]


async def test_r8_a_sum_that_gets_too_large_is_refused_for_that_answer_only(
        nx, app_engine, monkeypatch) -> None:
    member, deal = _member(nx.org_a), _make(nx, nx.org_a, "crm_deals")
    product = await _was(nx, monkeypatch, "1.00")
    first = await _quote(nx, nx.org_a, deal, _item(product, "2"))
    await _price(nx, nx.org_a, product, "999999999999.99")
    path = f"/crm/quotes/{first['id']}/next"
    draft = await _look(nx, member, path)
    await _no(nx, member, "POST", path, _body(seen=draft["seen"], prices="new"), 422,
              "amount_too_large")
    made = await _ok(nx, member, "POST", path, _body(seen=draft["seen"], prices="old"), 201)
    assert made["subtotal"] == "2.00"


# ── 3. A copy to another deal ───────────────────────────────────────────────


async def test_r8_a_copy_takes_the_lines_and_nothing_of_the_buyer(nx, app_engine, monkeypatch) -> None:
    """Mutations: an address or a day that comes along; ``replaces_id`` on a copy."""
    member = _member(nx.org_a)
    deal, other = _make(nx, nx.org_a, "crm_deals"), _make(nx, nx.org_a, "crm_deals")
    product = await _was(nx, monkeypatch, "20.00")
    first = await _quote(
        nx, nx.org_a, deal, _item(product, "2", 500), NOTE, bill_to=BUYER, ship_to=SHIP,
        quote_date=(_day() - timedelta(days=3)).isoformat(),
        valid_until=(_day() + timedelta(days=9)).isoformat())
    await _price(nx, nx.org_a, product, "25.00")
    await _quote(nx, nx.org_a, other, NOTE)
    path = f"/crm/quotes/{first['id']}/copy"
    draft = await _look(nx, member, path, deal_id=other)
    assert draft["asks"] and [x["changed"] for x in draft["notes"]] == [["price"], []]
    for word in (BUYER["name"], "Mill Road", "Yard Road", BUYER["gstin"], first["quote_date"]):
        assert word not in json.dumps(draft), word
    before = [r for r in _stored(nx, nx.org_a) if first["id"] in r]
    made = await _ok(nx, member, "POST", path,
                     _body(deal_id=other, seen=draft["seen"], prices="old"), 201)
    assert (made["deal_id"], made["version"], made["replaces_id"], made["issued_at"]) == (
        other, 2, None, None)
    assert (made["bill_to"], made["ship_to"]) == (BLANK, BLANK)
    assert (made["quote_date"], made["valid_until"]) == (_day().isoformat(), None)
    assert [_plain(x) for x in made["lines"]] == [_plain(x) for x in first["lines"]]
    assert made["lines"][0]["old_price"] is True
    assert [r for r in _stored(nx, nx.org_a) if first["id"] in r] == before
    await _ok(nx, member, "PUT", f"/crm/quotes/{first['id']}", _save(first))
    said = await _no(nx, member, "POST", path, _body(deal_id=deal), 422, "copy_same_deal")
    assert said["field"] == "deal_id"


async def test_r8_a_copy_to_a_deal_in_another_currency_is_refused(nx, app_engine) -> None:
    """Before the question and at the write. A deal with no currency takes the copy, and
    the next version does not ask the deal. Mutations: no check; a check of the look only."""
    member, deal = _member(nx.org_a), _make(nx, nx.org_a, "crm_deals")
    product = await _product(nx, nx.org_a, "10.00")
    first = await _quote(nx, nx.org_a, deal, _item(product))
    path = f"/crm/quotes/{first['id']}/copy"
    dollars = _make(nx, nx.org_a, "crm_deals", currency="USD")
    before = _stored(nx, nx.org_a)
    for look in (True, False):
        said = await _no(nx, member, "POST", path, _body(deal_id=dollars, dry_run=look), 409,
                         "copy_other_currency")
        assert said["message"] == (
            "This quote is in INR and that deal is in USD, so its prices do not fit. "
            "Make a new quote on that deal.")
    assert _stored(nx, nx.org_a) == before
    for currency in ("INR", " inr ", ""):
        other = _make(nx, nx.org_a, "crm_deals", currency=currency)
        made = await _ok(nx, member, "POST", path, _body(deal_id=other), 201)
        assert made["currency"] == "INR"
    # A key that made a copy gives it, also when the deal has another currency now.
    body = _body(deal_id=_make(nx, nx.org_a, "crm_deals", currency="INR"))
    made = await _ok(nx, member, "POST", path, body, 201)
    _run(nx, "UPDATE crm_deals SET currency = 'USD' WHERE id = ANY(CAST(:i AS uuid[]))",
         i=[deal, body["deal_id"]])
    assert (await _ok(nx, member, "POST", path, body))["id"] == made["id"]
    await _ok(nx, member, "POST", f"/crm/quotes/{first['id']}/next", _body(), 201)


async def test_r8_a_copy_takes_a_downloaded_and_a_replaced_quote(nx, app_engine) -> None:
    member = _member(nx.org_a)
    deal, other = _make(nx, nx.org_a, "crm_deals"), _make(nx, nx.org_a, "crm_deals")
    first = await _quote(nx, nx.org_a, deal, NOTE)
    _run(nx, "UPDATE crm_quotes SET issued_at = now() WHERE id = CAST(:q AS uuid)", q=first["id"])
    await _ok(nx, member, "POST", f"/crm/quotes/{first['id']}/next", _body(), 201)
    made = await _ok(nx, member, "POST", f"/crm/quotes/{first['id']}/copy",
                     _body(deal_id=other), 201)
    assert (made["version"], made["issued_at"], made["replaced_by"]) == (1, None, None)


# ── 4. Two members, one key, and who may ────────────────────────────────────


async def test_r8_one_key_makes_one_version(nx, app_engine) -> None:
    """Mutations: no read of the key; the check of ``replaced_by`` before the key, which
    refuses a retry; a key that crosses a quote or a deal."""
    member, deal = _member(nx.org_a), _make(nx, nx.org_a, "crm_deals")
    other = _make(nx, nx.org_a, "crm_deals")
    first, second = [await _quote(nx, nx.org_a, deal, NOTE) for _ in range(2)]
    path, body = f"/crm/quotes/{first['id']}/next", _body()
    got = await _together(nx, member, [("POST", path, body)] * 4)
    assert sorted(r.status_code for r in got) == [200, 200, 200, 201]
    assert len({r.json()["id"] for r in got}) == 1 and got[0].json()["version"] == 3
    made = (await _ok(nx, member, "POST", path, {**body, "dry_run": True}))["made"]
    assert made["id"] == got[0].json()["id"]
    before = _stored(nx, nx.org_a)
    for wrong, more in ((f"/crm/quotes/{second['id']}/next", {}),
                        (f"/crm/quotes/{first['id']}/copy", {"deal_id": other})):
        said = await _no(nx, member, "POST", wrong, {**body, **more}, 409, "idem_key_used")
        assert made["id"] not in json.dumps(said)
    assert _stored(nx, nx.org_a) == before
    copy = _body(deal_id=other)
    got = await _together(nx, member, [("POST", f"/crm/quotes/{first['id']}/copy", copy)] * 3)
    assert sorted(r.status_code for r in got) == [200, 200, 201]


async def test_r8_two_members_at_once(nx, app_engine) -> None:
    """Of one quote: one next version, and one refusal that names it. Of two quotes of one
    deal: two numbers. Mutations: no lock of the old quote; no lock of the deal."""
    member, deal = _member(nx.org_a), _make(nx, nx.org_a, "crm_deals")
    lines = [_item(await _product(nx, nx.org_a, "10.00"), str(n)) for n in (1, 2, 3)]
    first, second = [await _quote(nx, nx.org_a, deal, *lines) for _ in range(2)]
    got = await _together(nx, member, [
        ("POST", f"/crm/quotes/{first['id']}/next", _body()) for _ in range(3)])
    assert sorted(r.status_code for r in got) == [201, 409, 409]
    assert {(r.json()["detail"]["code"], "Open version 3" in r.text)
            for r in got if r.status_code == 409} == {("quote_replaced", True)}
    third = await _quote(nx, nx.org_a, deal, *lines)
    got = await _together(nx, member, [
        ("POST", f"/crm/quotes/{q['id']}/next", _body()) for q in (second, third)])
    assert sorted(r.json()["version"] for r in got) == [5, 6]
    assert all(len(r.json()["lines"]) == 3 for r in got)
    listed = (await _ok(nx, member, "GET", f"/crm/deals/{deal}/quotes"))["quotes"]
    assert [q["version"] for q in listed] == [6, 5, 4, 3, 2, 1]
    assert {q["subtotal"] for q in listed} == {"60.00"}


@pytest.mark.parametrize("first_in", ["save", "next"])
async def test_r8_a_save_and_a_next_version_take_turns(
        nx, app_engine, monkeypatch, first_in) -> None:
    """No save lands under the new version, and no line of a save gets lost. Mutation: the
    next version does not lock the old quote."""
    from gateway.routes.crm import quotes

    member, deal = _member(nx.org_a), _make(nx, nx.org_a, "crm_deals")
    first = await _quote(nx, nx.org_a, deal, NOTE)
    path, inside, go = f"/crm/quotes/{first['id']}", asyncio.Event(), []
    real = quotes._put_lines

    async def slow(db: Any, quote_id: str, lines: Any) -> None:
        if not inside.is_set():
            inside.set()
            for _ in range(100):
                if _run(nx, "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = "
                            "'Lock' AND datname = current_database()")[0][0]:
                    go.append(1)
                    break
                await asyncio.sleep(0.05)
        await real(db, quote_id, lines)

    monkeypatch.setattr(quotes, "_put_lines", slow)
    save = ("PUT", path, _save(first, {"kind": "note", "text": "Typed at the same time."}))
    more = ("POST", f"{path}/next", _body())
    one, two = await _together(nx, member, [save, more] if first_in == "save" else [more, save],
                               after=inside)
    assert go, "the second write never waited"
    if first_in == "save":
        assert (one.status_code, two.status_code) == (200, 201)
        assert two.json()["lines"][0]["text"] == "Typed at the same time."
    else:
        assert (one.status_code, two.status_code) == (201, 409)
        assert two.json()["detail"]["code"] == "quote_replaced"


async def test_r8_another_org_a_gone_deal_and_a_wrong_id_say_the_same(nx, app_engine) -> None:
    """The refusal of the old quote, and of the deal of a copy, tells nothing."""
    member, theirs = _member(nx.org_a), _member(nx.org_b)
    deal, other = _make(nx, nx.org_a, "crm_deals"), _make(nx, nx.org_a, "crm_deals")
    secret = _make(nx, nx.org_b, "crm_deals", name="Heron secret")
    mine = await _quote(nx, nx.org_a, deal, NOTE)
    hidden = await _quote(nx, nx.org_b, secret, NOTE)
    binned = _make(nx, nx.org_a, "crm_deals")
    in_bin = await _quote(nx, nx.org_a, binned, NOTE)
    await _ok(nx, _admin(nx.org_a), "DELETE", f"/crm/deals/{binned}")
    before = _stored(nx, nx.org_a), _stored(nx, nx.org_b)
    said = set()
    for bad in ("no-id", str(uuid.uuid4()), hidden["id"], in_bin["id"]):
        for look in (True, False):
            for kind, more in (("next", {}), ("copy", {"deal_id": other})):
                r = await _call(nx, member, "POST", f"/crm/quotes/{bad}/{kind}",
                                _body(dry_run=look, **more))
                said.add((r.status_code, r.text))
    assert len(said) == 1 and next(iter(said))[0] == 404
    said = set()
    for bad in ("no-id", str(uuid.uuid4()), secret, binned):
        for look in (True, False):
            r = await _call(nx, member, "POST", f"/crm/quotes/{mine['id']}/copy",
                            _body(dry_run=look, deal_id=bad))
            said.add((r.status_code, r.text))
    assert len(said) == 1 and next(iter(said))[0] == 404
    await _no(nx, theirs, "POST", f"/crm/quotes/{mine['id']}/next", _body(), 404,
              "quote_not_found")
    # A page that changed its account can still send a key of the earlier one (task 7460).
    used = _body(deal_id=other)
    await _call(nx, member, "POST", f"/crm/quotes/{mine['id']}/copy", used)
    before = _stored(nx, nx.org_a), _stored(nx, nx.org_b)
    assert len(before[0]) > 0
    for look in (True, False):
        said = await _no(nx, theirs, "POST", f"/crm/quotes/{mine['id']}/copy",
                         {**used, "dry_run": look}, 404, "quote_not_found")
        assert "made" not in json.dumps(said)
    assert (_stored(nx, nx.org_a), _stored(nx, nx.org_b)) == before


async def test_r8_the_gates_the_mirror_and_the_discount(nx, app_engine, monkeypatch) -> None:
    member, admin = _member(nx.org_a), _admin(nx.org_a)
    deal, other = _make(nx, nx.org_a, "crm_deals"), _make(nx, nx.org_a, "crm_deals")
    product = await _product(nx, nx.org_a)
    first = await _quote(nx, nx.org_a, deal, _item(product, "1", 1500), user=admin)
    before = _stored(nx, nx.org_a)
    calls = [(f"/crm/quotes/{first['id']}/next", _body()),
             (f"/crm/quotes/{first['id']}/copy", _body(deal_id=other))]
    for path, body in calls:
        # The rule of a save: a discount above 10% needs an admin.
        await _no(nx, member, "POST", path, body, 422, "discount_needs_approval")
        out = _principal("out@x.test", nx.org_a, "feature:chat")
        assert (await _call(nx, out, "POST", path, body)).status_code == 403
    _run(nx, "UPDATE crm_settings SET mode = 'mirror' WHERE organization_id = CAST(:o AS uuid)",
         o=nx.org_a)
    for path, body in calls:
        for look in (True, False):
            await _no(nx, admin, "POST", path, {**body, "dry_run": look}, 409,
                      "mirror_mode_quote")
    monkeypatch.setattr(get_settings(), "crm_quotes_orgs", nx.org_b, raising=False)
    for path, _ in calls:
        r = await _call(nx, admin, "POST", path, {"bogus": 1})
        assert (r.status_code, r.json()) == (404, {"detail": "Not Found"})
    assert _stored(nx, nx.org_a) == before


async def test_r8_a_deal_that_goes_for_good_takes_the_whole_chain(nx, app_engine) -> None:
    """The key ``replaces_id`` never blocks the delete."""
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.crm import quotes

    from tests.unit.test_crm_product_r8 import _app_dsn
    from tests.unit.test_crm_quotes_r8 import tenant_engine_scope

    member, deal = _member(nx.org_a), _make(nx, nx.org_a, "crm_deals")
    last = await _quote(nx, nx.org_a, deal, NOTE)
    for _ in range(3):
        last = await _ok(nx, member, "POST", f"/crm/quotes/{last['id']}/next", _body(), 201)
    scope = bind_tenant(nx.org_a)
    try:
        async with tenant_engine_scope(_app_dsn(nx)), quotes._tenant_session() as db:
            await quotes.forget(db, quotes.DEALS.slug, [deal])
    finally:
        release_tenant(scope)
    assert _stored(nx, nx.org_a) == []


def test_the_old_quote_is_held_before_the_deal_is_locked() -> None:
    """The order of the locks is the one of a save: the deal, then the quote. A create takes
    the deal, then the lock of its numbers. So no two of them wait for each other."""
    import inspect

    from gateway.routes.crm import quotes

    body = inspect.getsource(quotes._from_old)
    assert body.index("_open(db, quote_id, write=own and not look)") < body.index("_LOCK_SQL")
