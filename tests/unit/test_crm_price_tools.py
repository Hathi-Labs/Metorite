"""CRX 10f-1 (task 6199): the chat tools of the products and their prices.

Spec: ``project-docs/specs/crm_complete.md`` 10f. Code:
``apps/agents/agent-crm/agents.py`` and the dark pack ``crm-prices``. No model
runs, and no database: a fake gateway answers. The real routes answer in
``test_crm_prices_r8.py``.

1. The reads give the products by page and the prices of one product.
2. A write shows one card before its one request, and a "no" sends nothing.
3. A started price is refused before any card, and the route refuses it too.
4. The words of each refusal: the flag off, Mirror mode and a code of the route.
5. The pack and its tools reach no org off ``CRM_PRICES_ORGS``.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("agent_framework")

from acb_common import get_settings
from acb_skills import tool_packs as tp

from tests.unit._crm_agent_fakes import approve, deny, fake_gateway, load_agent_module, writes
from tests.unit._crm_price_fakes import LATER_ID, NOT_MINE, PRODUCT_ID, STARTED_ID, price_answer
from tests.unit.test_crm_form_write_tools import _StatusClient

_M = load_agent_module("crm_assistant_price_tools")

ORG = "00000000-0000-0000-0000-00000000bbbb"
TOOLS = ("crm_add_price", "crm_change_price", "crm_list_prices", "crm_list_products")


@pytest.fixture(autouse=True)
def _internal_token_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "test-internal-token")


def _route(write: Any = None, read: Any = None) -> Any:
    def answer(call: dict) -> tuple[int, Any]:
        if call["method"] == "GET" and read is not None:
            return read(call)
        if call["method"] != "GET" and write is not None:
            return write(call)
        got = price_answer(call)
        assert got is not NOT_MINE, call
        return 200, got

    return answer


def _gateway(monkeypatch: Any, responder: Any = None) -> list[dict]:
    return fake_gateway(_M, monkeypatch, responder or _route(), client_class=_StatusClient)


def _card_text(card: dict) -> str:
    return " · ".join(str(card.get(k) or "") for k in ("title", "detail", "context"))


# ── 1. The reads ────────────────────────────────────────────────────────────


async def test_the_products_read_by_page_with_the_search(monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    out = await _M.crm_list_products("prn", page=3)
    assert calls[-1]["params"] == {"limit": 50, "offset": 100, "q": "prn"}
    assert "«PRN-1» · «3D printer»" in out and f"id={PRODUCT_ID}" in out
    assert "GST «18»%, no HSN/SAC code, unit «NOS»" in out, "no code is said"
    assert "No product" in await _M.crm_list_products("zzz")
    assert "whole number" in await _M.crm_list_products(page="x")


async def test_the_prices_of_a_product_by_its_sku(monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    out = await _M.crm_list_prices("prn-1")
    assert [c["path"] for c in calls] == ["/crm/products", "/crm/prices"]
    assert calls[-1]["params"] == {"product": PRODUCT_ID}
    assert "the price of today" in out and "starts later" in out and f"id={LATER_ID}" in out
    assert "No product has the SKU" in await _M.crm_list_prices("SCN-9")


# ── 2. One card, then one write ─────────────────────────────────────────────


async def test_a_new_price_shows_one_card_and_sends_the_route_body(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_add_price("PRN-1", "1400", currency="inr", valid_from="2027-05-01")
    assert len(cards) == 1 and len(writes(calls)) == 1
    card = _card_text(cards[0])
    assert "«INR» «1250.50»" in card and "«2027-05-01»" in card
    assert writes(calls)[0]["path"] == "/crm/prices"
    assert writes(calls)[0]["json"] == {"product_id": PRODUCT_ID, "amount": "1400",
                                        "currency": "INR", "valid_from": "2027-05-01"}
    assert "Added the price" in out


async def test_a_no_sends_nothing(monkeypatch) -> None:
    deny(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_add_price("PRN-1", "1400")
    await _M.crm_change_price("PRN-1", LATER_ID, amount="1350")
    assert writes(calls) == []


async def test_a_change_of_a_later_price_sends_its_updated_at(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_change_price("PRN-1", LATER_ID, amount="1350", valid_to="none")
    assert len(cards) == 1 and "«1300.00» → «1350»" in _card_text(cards[0])
    sent = writes(calls)[0]
    assert sent["method"] == "PATCH" and sent["path"] == f"/crm/prices/{LATER_ID}"
    assert sent["json"] == {"updated_at": "2027-03-01T10:00:00+00:00", "amount": "1350",
                            "valid_to": None}
    assert "Changed the price" in out


# ── 3. A started price never changes ────────────────────────────────────────


async def test_a_started_price_is_refused_before_any_card(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_change_price("PRN-1", STARTED_ID, amount="1")
    assert "never changes" in out and cards == [] and writes(calls) == []
    assert "Say what changes" in await _M.crm_change_price("PRN-1", LATER_ID)


async def test_the_route_refusal_of_a_started_price_is_said_in_its_words(monkeypatch) -> None:
    approve(monkeypatch)
    started = {"detail": {"code": "price_started", "message": "This price has started."}}
    _gateway(monkeypatch, _route(write=lambda _c: (409, started)))
    out = await _M.crm_change_price("PRN-1", LATER_ID, amount="1350")
    assert out.startswith("Nothing was changed.") and "(code price_started)" in out


# ── 4. The words of each refusal ────────────────────────────────────────────


async def test_the_flag_off_and_mirror_mode_are_words(monkeypatch) -> None:
    off = lambda _c: (404, {"detail": "Not Found"})  # noqa: E731
    _gateway(monkeypatch, _route(read=off))
    assert await _M.crm_list_prices("PRN-1") == _M._PRICES_OFF
    assert "Nothing was changed" in await _M.crm_add_price("PRN-1", "10")
    approve(monkeypatch)
    mirror = {"detail": {"code": "mirror_mode_create", "message": "Zoho owns the prices."}}
    calls = _gateway(monkeypatch, _route(write=lambda _c: (409, mirror)))
    out = await _M.crm_add_price("PRN-1", "10")
    assert "Zoho owns the prices." in out and len(writes(calls)) == 1
    room = {"detail": {"code": "catalog_no_room", "message": "No room."}}
    _gateway(monkeypatch, _route(read=lambda c: (409, room) if c["path"] == "/crm/prices"
                                 else (200, price_answer(c))))
    assert "(code catalog_no_room)" in await _M.crm_list_prices("PRN-1")


# ── 5. The pack is dark ─────────────────────────────────────────────────────


@pytest.fixture
def box(monkeypatch: pytest.MonkeyPatch):
    s = get_settings()
    for name, value in (("tool_packs", "*"), ("tool_packs_orgs", "*"), ("crm_enabled", True),
                        ("crm_orgs", "*"), ("crm_products_orgs", "*"), ("crm_prices_orgs", "")):
        monkeypatch.setattr(s, name, value, raising=False)
    return s


def test_an_org_off_the_flag_never_gets_the_pack(box, monkeypatch) -> None:
    for prices, products, crm, on in (("", "*", True, False), ("other", "*", True, False),
                                      (ORG, "", True, False), (ORG, "*", False, False),
                                      (ORG, "*", True, True), ("*", ORG, True, True)):
        monkeypatch.setattr(box, "crm_prices_orgs", prices)
        monkeypatch.setattr(box, "crm_products_orgs", products)
        monkeypatch.setattr(box, "crm_enabled", crm)
        assert (tp.PRICES_PACK in tp.packs_on(ORG)) is on, (prices, products, crm)
        assert (tp.PRICES_PACK not in tp.hidden_packs(ORG)) is on, (prices, products, crm)
    monkeypatch.setattr(box, "tool_packs", "projects")
    assert tp.PRICES_PACK not in tp.packs_on(ORG), "it follows crm-records"


def test_the_flag_reader_is_the_one_of_the_gateway(box, monkeypatch) -> None:
    from gateway.routes.crm import flags

    for prices, products in (("", "*"), (ORG, "*"), (ORG, ""), ("*", ORG), ("other", "*")):
        monkeypatch.setattr(box, "crm_prices_orgs", prices)
        monkeypatch.setattr(box, "crm_products_orgs", products)
        assert tp._prices_on(box, ORG) == (flags.prices_allowed(ORG) and flags.products_allowed(ORG))


async def test_a_run_of_an_org_off_the_flag_loses_the_tools(monkeypatch) -> None:
    from orchestrator import _tool_injection as ti

    assert frozenset(TOOLS) == ti.PRICE_TOOLS

    def tool(name: str):
        def fn() -> None: ...
        fn.__name__ = name
        return fn

    pool = [tool("crm_list_records"), *(tool(t) for t in TOOLS)]
    monkeypatch.setattr(ti, "_crm_prices_open", lambda: False)
    kept, dropped = await ti._drop_pack_mirror_writes(list(pool), [], held=False)
    assert [t.__name__ for t in kept] == ["crm_list_records"] and set(TOOLS) <= set(dropped)
    monkeypatch.setattr(ti, "_crm_prices_open", lambda: True)
    kept, dropped = await ti._drop_pack_mirror_writes(list(pool), [], held=False)
    assert set(TOOLS) <= {t.__name__ for t in kept} and not set(TOOLS) & set(dropped)


def test_the_flag_of_a_run_fails_closed(monkeypatch) -> None:
    from orchestrator import _tool_injection as ti

    monkeypatch.setattr(ti, "_run_org_or_none", lambda: None)
    assert ti._crm_prices_open() is False


def test_the_pack_holds_the_four_tools_and_the_manifest_names_them() -> None:
    from acb_common.app_manifests.crm import CRM
    from acb_skills import skill_packs as skp
    from acb_skills.skill_families import SKILL_FAMILIES

    assert SKILL_FAMILIES[tp.PRICES_PACK]["tools"] == TOOLS
    assert tp.PRICES_PACK in skp.CHAT_TOOL_LEFT_OUT
    assert tp.FOLLOWS[tp.PRICES_PACK] == "crm-records"
    for name in TOOLS:
        assert name in tp.PACKS[tp.PRICES_PACK].rules
    got = {(r.method, r.path): (r.tool, r.cls) for r in CRM.routes
           if r.path.startswith(("/crm/prices", "/crm/products"))}
    assert got == {
        ("GET", "/crm/products"): ("crm_list_products", "A"),
        ("POST", "/crm/products"): ("", "X"),
        ("PATCH", "/crm/products/{product_id}"): ("crm_set_product_tax", "B"),
        ("PUT", "/crm/products/{product_id}/picture"): ("", "X"),
        ("GET", "/crm/products/{product_id}/picture"): ("", "X"),
        ("DELETE", "/crm/products/{product_id}/picture"): ("", "X"),
        ("GET", "/crm/prices"): ("crm_list_prices", "A"),
        ("POST", "/crm/prices"): ("crm_add_price", "B"),
        ("PATCH", "/crm/prices/{price_id}"): ("crm_change_price", "B"),
        ("POST", "/crm/prices/import"): ("", "X"),
    }
