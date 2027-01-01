"""CRX 10g-7 (task 7538): the chat tool of the GST rate and the HSN code of a product.

Spec: ``project-docs/specs/crm_complete.md`` 10g-7. Code: ``crm_set_product_tax`` of
``apps/agents/agent-crm/agents.py``, in the dark pack ``crm-quotes``. No model runs, and no
database. The real routes answer in ``test_crm_prices_r8.py``.

1. With no new value it says the values of now, and sends nothing.
2. One card with the old and the new value, then one write with the ``updated_at`` read.
3. A bad value has the words of the gateway, before any card.
4. The cue of a GST question loads the pack that reads and the pack that sets.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("agent_framework")

from acb_common import get_settings
from acb_skills import tool_packs as tp

from tests.unit._crm_agent_fakes import approve, deny, fake_gateway, load_agent_module, writes
from tests.unit._crm_price_fakes import NOT_MINE, PRODUCT, PRODUCT_ID, price_answer
from tests.unit.test_crm_form_write_tools import _StatusClient

_M = load_agent_module("crm_assistant_product_tax")
SET = _M.crm_set_product_tax


@pytest.fixture(autouse=True)
def _internal_token_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "test-internal-token")


def _gateway(monkeypatch: Any, patch: Any = None) -> list[dict]:
    def answer(call: dict) -> tuple[int, Any]:
        if call["method"] == "PATCH" and patch is not None:
            return patch
        params = call.get("params") or {}
        if call["method"] == "GET" and call["path"] == "/crm/products" and "q" not in params:
            return 200, {"products": [dict(PRODUCT)], "total": 1}
        got = price_answer(call)
        assert got is not NOT_MINE, call
        return 200, got

    return fake_gateway(_M, monkeypatch, answer, client_class=_StatusClient)


def _text(card: dict) -> str:
    return " · ".join(str(card.get(k) or "") for k in ("title", "detail", "context"))


async def test_with_no_new_value_it_says_the_values_of_now(monkeypatch) -> None:
    cards, calls = approve(monkeypatch), _gateway(monkeypatch)
    for product in ("prn-1", "3D Printer", PRODUCT_ID):
        out = await SET(product)
        assert "GST «18»%, no HSN/SAC code" in out and "Say what changes" in out, product
    same = await SET("PRN-1", gst_rate="18 %", hsn_sac="none")
    assert "Nothing was changed." in same and "Say what changes" not in same
    assert cards == [] and writes(calls) == []


@pytest.mark.parametrize(("given", "sent", "words"), [
    ({"gst_rate": "5%"}, {"gst_rate": "5"}, ["gst rate: «18»% → «5»%"]),
    ({"gst_rate": "0"}, {"gst_rate": "0"}, ["gst rate: «18»% → «0»%"]),
    ({"gst_rate": "12.00"}, {"gst_rate": "12"}, ["gst rate: «18»% → «12»%"]),
    ({"gst_rate": "none"}, {"gst_rate": None}, ["gst rate: «18»% → none"]),
    ({"hsn_sac": "8485"}, {"hsn_sac": "8485"}, ["hsn or sac code: none → «8485»"]),
    ({"gst_rate": "5", "hsn_sac": "848510"}, {"gst_rate": "5", "hsn_sac": "848510"},
     ["gst rate: «18»% → «5»%", "hsn or sac code: none → «848510»"])])
async def test_one_card_then_one_write(monkeypatch, given, sent, words) -> None:
    """Mutation: send the values with no ``updated_at`` of the read -> red."""
    cards, calls = approve(monkeypatch), _gateway(monkeypatch)
    out = await SET("PRN-1", **given)
    assert len(cards) == 1 and len(writes(calls)) == 1
    assert all(w in _text(cards[0]) for w in [*words, "«PRN-1» · «3D printer»"]), _text(cards[0])
    assert writes(calls)[0]["path"] == f"/crm/products/{PRODUCT_ID}"
    assert writes(calls)[0]["json"] == {"updated_at": PRODUCT["updated_at"], **sent}
    assert out.startswith("Changed «PRN-1»") and "No quote changed." in out
    assert ("no GST rate" in out) is (sent.get("gst_rate", "") is None)


async def test_a_no_sends_nothing(monkeypatch) -> None:
    deny(monkeypatch)
    calls = _gateway(monkeypatch)
    await SET("PRN-1", "5")
    assert writes(calls) == []


@pytest.mark.parametrize(("given", "words"), [
    ({"gst_rate": "17"}, "GST_RATE_TEXT"), ({"gst_rate": "100"}, "GST_RATE_TEXT"),
    ({"gst_rate": "5 or 12"}, "GST_RATE_TEXT"), ({"hsn_sac": "84"}, "HSN_SAC_TEXT"),
    ({"gst_rate": "5", "hsn_sac": "84857"}, "HSN_SAC_TEXT")])
async def test_a_bad_value_has_the_words_of_the_gateway(monkeypatch, given, words) -> None:
    from gateway.routes.crm import products

    cards, calls = approve(monkeypatch), _gateway(monkeypatch)
    assert await SET("PRN-1", **given) == f"{getattr(products, words)} Nothing was changed."
    assert cards == [] and calls == []


async def test_the_words_of_each_refusal(monkeypatch) -> None:
    approve(monkeypatch)
    for status, detail, words in (
            (404, "Not Found", _M._QUOTES_OFF),
            (404, {"code": "product_not_found", "message": "x"}, "not in your catalog now"),
            (409, {"code": "product_changed", "message": "Somebody changed this product."},
             "Somebody changed this product"),
            (409, {"code": "mirror_mode_create", "message": "Zoho owns the products."},
             "Zoho owns the products")):
        calls = _gateway(monkeypatch, (status, {"detail": detail}))
        out = await SET("PRN-1", "5")
        assert words in out and "Changed" not in out and len(writes(calls)) == 1, out
    calls = _gateway(monkeypatch)
    assert "No product has" in await SET("SCN-9", "5")
    assert "No product has this id" in await SET(PRODUCT_ID[:-1] + "0", "5")
    assert writes(calls) == []


async def test_a_long_name_finds_its_product(monkeypatch) -> None:
    """The route takes a search of 64 characters. Mutation: send the long name to it."""
    from gateway.routes.crm import products

    assert products.MAX_SEARCH_CHARS == _M._PRODUCT_SEARCH
    name = "A printer with a very long name " * 3
    calls = _gateway(monkeypatch)
    monkeypatch.setitem(PRODUCT, "name", name.strip())
    assert "GST «18»%" in await SET(name)
    assert all("q" not in (c.get("params") or {}) for c in calls)


@pytest.mark.parametrize(("words", "match"), [
    ("what is the GST rate of PRN-1?", True), ("set the GST of PRN-1 to 18%", True),
    ("the HSN code of the printer is 8485", True), ("add the SAC code 998313", True),
    ("which GST rate does the filament have", True), ("what GST rates do our products have", True),
    ("change gst to 5", True), ("what is our GST number?", False),
    ("update the GSTIN of Acme", False), ("update the GST number of Acme", False),
    ("file the GST return", False), ("add a task about the sack", False),
    ("set PRN-1 to 18% GST", True), ("what is the GST for PRN-1?", True),
    ("set the printer's GST to 18%", True), ("what GST does the printer have", True),
    ("which products have no GST?", True), ("remind me to pay the GST on Friday", False),
    ("add a task to file GST on Monday", False), ("is GST on?", False),
    ("add GST details to the company", False), ("pay the GST for the month", False),
    ("pay GST for December", False), ("did we pay GST for Q3?", False),
    ("refund GST of 500", False), ("do we pay GST on rent?", False)])
def test_the_cue_loads_the_read_and_the_write(monkeypatch, words, match) -> None:
    s, org = get_settings(), "00000000-0000-0000-0000-00000000bbbb"
    for name, value in (("tool_packs", "*"), ("tool_packs_orgs", "*"), ("crm_enabled", True),
                        ("crm_orgs", "*"), ("crm_products_orgs", "*"), ("crm_prices_orgs", "*"),
                        ("crm_quotes_orgs", "*")):
        monkeypatch.setattr(s, name, value, raising=False)
    turn = tp.PackTurn(org, "chat-7538", tp._member_part("asha@org.test"), 1, (), words, True)
    slugs = tp.choose(turn, allowed=tp.packs_on(org), base_tools=55).slugs
    assert ({tp.PRICES_PACK, tp.QUOTES_PACK} <= set(slugs)) is match, slugs
