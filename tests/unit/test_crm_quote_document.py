"""The page of a quote (CRX 10g-3, task 7296). Hermetic: no database.

Spec: ``project-docs/specs/crm_complete.md`` §16 10g. Code: ``quote_document.py`` and the
format ``quote`` of ``gateway/pdf_render.py``. The route is ``test_crm_quote_pdf_r8.py``.

What this proves: each page says DRAFT and has its number, each page with lines has their head, no
text meets another one or leaves the page, the letters of Devanagari, Tamil and Arabic
join, no markup of a member works, and the format ``record`` draws as before.
"""

from __future__ import annotations

import base64
import hashlib
import io
import itertools
import json
import os
import re
import time
from collections import Counter
from pathlib import Path
from typing import Any

import pymupdf
import pytest
from gateway import document_details, pdf_render
from gateway.document_details import HIDE, SHOW, empty_doc
from gateway.pdf_render import PdfRenderError, document_to_pdf, quote_source, record_source
from gateway.places_data import STATE_NAME
from gateway.routes.crm import quote_document

HINDI = "क्षत्रिय प्रिंटर की स्थापना"
TAMIL = "அச்சுப்பொறி நிறுவல்"
ARABIC = "تركيب الطابعة"
SCRIPTS = {"hindi": HINDI, "tamil": TAMIL, "arabic": ARABIC}
_MONEY = Path(__file__).resolve().parents[1] / "fixtures" / "crm_quote_money_cases.json"
BLANK = dict.fromkeys(("name", "address", "state_code", "pin", "gstin"), "")


def _item(name: str = "Printer", **more: Any) -> dict[str, Any]:
    return {"kind": "item", "name": name, "hsn_sac": "8485", "unit": "NOS", "qty": "3",
            "price": "1250.50", "discount_bp": 750, "amount": "3470.14", "product_id": None,
            "optional": False, **more}


def _note(text: str, kind: str = "note") -> dict[str, Any]:
    return {"kind": kind, "text": text}


def _quote(*lines: Any, **more: Any) -> dict[str, Any]:
    return {"number": None, "version": 2, "currency": "INR", "quote_date": "2027-03-10",
            "valid_until": "2027-04-09", "subtotal": "103592531.25", "bill_to": BLANK,
            "ship_to": BLANK, "lines": list(lines) or [_item()],
            "terms": dict.fromkeys(("payment_terms", "delivery_terms", "warranty"), ""), **more}


def _details(**company: str) -> dict[str, Any]:
    doc = empty_doc()
    doc["company"].update(legal_name="Kite Private Limited", registered_address="1 Mill Road\nPune",
                          gstin="27AAPFU0939F1ZV", **company)
    doc["payment"].update(bank_name="Kite Bank", account_number="0011223344",
                          payment_terms="Half now.\nHalf later.")
    doc["defaults"].update(warranty="One year.", delivery_terms="Ex works.")
    return doc


def _pdf(quote: Any, details: Any = None, logo: bytes | None = None,
         pictures: Any = None) -> pymupdf.Document:
    layout = quote_document.quote_layout(quote, details or _details(), logo, pictures)
    return pymupdf.open("pdf", document_to_pdf(quote_source(layout)))


def _words(page: pymupdf.Page) -> list[tuple[pymupdf.Rect, str]]:
    """Each word of *page* but the DRAFT marks."""
    return [(pymupdf.Rect(w[:4]), w[4]) for w in page.get_text("words") if w[4] != "DRAFT"]


def _is_clean(doc: pymupdf.Document) -> None:
    """Each word is inside the margins, and no two words meet."""
    for page in doc:
        words = _words(page)
        for box, word in words:
            assert box.x0 >= 41 and box.x1 <= page.rect.width - 41, (page.number, word, box)
            assert box.y0 >= 10 and box.y1 <= page.rect.height - 20, (page.number, word, box)
        words.sort(key=lambda w: w[0].y0)
        for n, (a, one) in enumerate(words):
            for b, two in words[n + 1:]:
                if b.y0 > a.y1:
                    break
                wide = min(a.x1, b.x1) - max(a.x0, b.x0)
                high = min(a.y1, b.y1) - max(a.y0, b.y0)
                assert wide < 1.5 or high < 0.5 * min(a.height, b.height), (
                    page.number, one, two, a, b)


# ── The words of the page ───────────────────────────────────────────────────


def test_a_page_has_each_part_of_a_quote() -> None:
    buyer = {"name": "Asha Traders", "address": "12 Mill Road\nCamp", "state_code": "MH",
             "pin": "411001", "gstin": "29AAGCB7383J1Z4"}
    doc = _pdf(_quote(_note("Machines", "section"), _item(), _note("Ships in two boxes."),
                      bill_to=buyer, ship_to={**buyer, "address": "7 Yard"}),
               _details(phone="020 5550", website="kite.example"))
    text = doc[0].get_text()
    for word in ("Quotation", "Kite Private Limited", "1 Mill Road", "GSTIN 27AAPFU0939F1ZV",
                 "Phone 020 5550", "kite.example", "10 Mar 2027", "Valid until", "9 Apr 2027",
                 "Invoice address", "Delivery address", "Asha Traders", "12 Mill Road", "7 Yard",
                 "Maharashtra 411001", "GSTIN 29AAGCB7383J1Z4", "Machines", "Printer", "8485",
                 "NOS", "1,250.50", "7.5%", "3,470.14", "Ships in two boxes.", "Subtotal (INR)",
                 "10,35,92,531.25", "Tax as applicable", "Payment terms", "Half later.",
                 "Delivery terms", "Warranty", "Account number: 0011223344", "Page 1 of 1"):
        assert word in text, word
    assert "UPI" not in text and "IFSC" not in text, "an empty detail prints no label"
    _is_clean(doc)


@pytest.mark.parametrize(("amount", "said"), [
    ("0.01", "0.01"), ("999.00", "999.00"), ("1000.00", "1,000.00"),
    ("99999999999.90", "99,99,99,99,999.90"), ("100000.5", "1,00,000.5"),
    ("2.335", "2.335"), ("12", "12"),
])
def test_the_commas_change_no_digit(amount: str, said: str) -> None:
    assert quote_document._grouped(amount) == said
    assert said.replace(",", "") == amount


def test_an_amount_has_the_figures_of_the_screen() -> None:
    """``lib/quoteMoney.test.ts`` reads the same file. Mutation: groups of three."""
    held = json.loads(_MONEY.read_text(encoding="utf-8"))
    for currency in held["currencies"]:
        for amount, figures in held["cases"]:
            layout = quote_document.quote_layout(
                _quote(_item(price=amount, amount=amount), currency=currency, subtotal=amount),
                _details(), None)
            line = layout["lines"][0]
            assert [line["price"], line["amount"], layout["totals"][0]["value"]] == [figures] * 3


def test_a_discount_keeps_its_digits() -> None:
    assert [quote_document._percent(n) for n in (0, 1, 50, 750, 1000, 1005, 10000)] == [
        "-", "0.01%", "0.5%", "7.5%", "10%", "10.05%", "100%"]


def test_the_layout_never_reads_the_tax_rate_of_a_product() -> None:
    layout = quote_document.quote_layout(_quote(_item(gst_rate="18", gst_bp=1800)), _details(), None)
    assert "18" not in json.dumps(layout)
    assert layout["totals"][-1] == {"label": "Tax as applicable", "value": "", "strong": ""}


#: The ten rates that a product can have, as ``quotes.quote_out`` gives the tax of a quote.
_RATES = ("0", "0.1", "0.25", "1.5", "3", "5", "12", "18", "28", "40")


def _taxed(*names: str, rates: tuple[str, ...] = ("18",), **more: Any) -> dict[str, Any]:
    rows = [{"name": name, "rate": rate, "value": "103592531.25", "amount": "18646655.63"}
            for rate in rates for name in names]
    return {"off": False, "reason": None, "seller_state": "MH", "place_state": "KA", "rows": rows,
            "amount": "18646655.63", "total": "122239186.88", **more}


def test_the_page_prints_the_tax_and_the_total_of_the_quote() -> None:
    """Mutations: the line "Tax as applicable" stays; the subtotal stays the bold one."""
    quote = _quote(tax=_taxed("IGST"))
    layout = quote_document.quote_layout(quote, _details(), None)
    assert layout["totals"] == [
        {"label": "Subtotal (INR)", "value": "10,35,92,531.25", "strong": ""},
        {"label": "IGST 18% on 10,35,92,531.25", "value": "1,86,46,655.63", "strong": ""},
        {"label": "Total (INR)", "value": "12,22,39,186.88", "strong": "yes"}]
    doc = _pdf(quote)
    spans = [s for b in doc[0].get_text("dict")["blocks"] for line in b.get("lines", ())
             for s in line["spans"]]
    total = next(s for s in spans if s["text"] == "12,22,39,186.88")
    other = next(s for s in spans if s["text"] == "1,86,46,655.63")
    assert total["size"] > other["size"] and "Bold" in total["font"] and "Bold" not in other["font"]
    assert "Tax as applicable" not in doc[0].get_text()
    _is_clean(doc)


@pytest.mark.parametrize("reason", ["off", "no_place", "needs_price"])
def test_a_quote_with_no_sum_prints_no_reason(reason: str) -> None:
    """A customer reads the page, and the reason is for the member."""
    tax = _taxed(rates=(), reason=reason, amount=None, total=None, place_state=None)
    with_key = quote_document.quote_layout(_quote(tax=tax), _details(), None)
    assert with_key == quote_document.quote_layout(_quote(), _details(), None)


@pytest.mark.parametrize("lines", [1, 24, 27, 30])
def test_ten_rates_fit_on_the_page(lines: int) -> None:
    """Two taxes for each rate. The rows stay together, also near the end of a page."""
    from acb_common.app_manifests.crm_objects import GST_RATES

    assert GST_RATES == _RATES
    doc = _pdf(_quote(*[_item(f"Part {n}") for n in range(lines)],
                      tax=_taxed("CGST", "SGST", rates=_RATES)))
    _is_clean(doc)
    pages = [p.get_text() for p in doc]
    first = next(n for n, text in enumerate(pages) if "Subtotal (INR)" in text)
    assert "Total (INR)\n" in pages[first] and pages[first].count("CGST ") == 10
    assert sum(text.count("SGST ") for text in pages) == 10


def test_the_page_prints_the_place_of_its_tax_sum() -> None:
    """Mutation: the place of the addresses beside the sum of another place."""
    buyer = {**BLANK, "name": "Asha", "state_code": "MH"}
    details = _with_gst("27AAPFU0939F1ZV")
    assert "Maharashtra" in _said(_quote(bill_to=buyer), details)
    layout = quote_document.quote_layout(_quote(bill_to=buyer, tax=_taxed("IGST")), details, None)
    assert {"label": "Place of supply", "value": "Karnataka"} in layout["facts"]


# ── The place of each text ──────────────────────────────────────────────────


def test_each_page_has_the_mark_the_head_and_its_number() -> None:
    """Mutations: the mark on page 1 only; a head that does not come back."""
    doc = _pdf(_quote(*[_item(f"Part {n}") for n in range(90)], _note("End")))
    assert doc.page_count >= 3
    for n, page in enumerate(doc, start=1):
        text = page.get_text()
        assert text.count("DRAFT") == 2 and f"Page {n} of {doc.page_count}" in text
        if "Part " in text:
            assert "HSN/SAC" in text and "Amount (INR)" in text
    said = "".join(p.get_text() for p in doc)
    assert [f"Part {n}\n" in said for n in range(90)] == [True] * 90
    _is_clean(doc)


#: The head and a value of each column that an admin can turn off.
_COLUMNS = {"hsn_sac": ("HSN/SAC", "8485"), "unit": ("Unit", "NOS"), "discount": ("Discount", "-")}


@pytest.mark.parametrize("off", [
    set(c) for n in range(4) for c in itertools.combinations(_COLUMNS, n)],
    ids=lambda c: "+".join(sorted(c)) or "none")
def test_a_column_that_is_off_is_not_in_the_file(off: set[str]) -> None:
    """Mutations: the head only; the value only; the room of the column stays."""
    details = _details()
    details["format"].update(dict.fromkeys(off, HIDE))
    lines = [_item(f"Part {n}", discount_bp=0) for n in range(60)]
    source = quote_source(quote_document.quote_layout(_quote(*lines), details, None))
    doc = pymupdf.open("pdf", document_to_pdf(source))
    assert doc.page_count >= 2
    for page in doc:
        words = [w for _, w in _words(page)]
        if "Part" not in words:
            continue
        for key, pair in _COLUMNS.items():
            for word in pair:
                assert (word in words) == (key not in off), (key, word)
    for key in off:
        assert f'"{key}"' not in source
    _is_clean(doc)
    boxes = {w: box for box, w in _words(doc[0])}
    assert round(boxes["3,470.14"].x1) == 553, "the amount stays at the margin"


def _with_gst(gstin: str) -> dict[str, Any]:
    """Three places: the company and a shop in Maharashtra, and a works in Karnataka."""
    details = _details()
    details["premises"] = [
        {"name": "Shop", "address": "5 Shop Road", "state": "MH", "gstin": "27AAPFU0939F1ZV"},
        {"name": "Works", "address": "9 Works Road", "state": "KA", "gstin": "29AAPFU0939F1ZR"}]
    details["tax"].update(mode="gst", seller_gstin=gstin)
    return details


def _said(quote: Any, details: Any) -> str:
    return _pdf(quote, details)[0].get_text()


@pytest.mark.parametrize(("gstin", "address"), [
    ("27AAPFU0939F1ZV", "1 Mill Road"), ("29AAPFU0939F1ZR", "9 Works Road")])
def test_the_page_names_the_place_that_sells(gstin: str, address: str) -> None:
    """Mutations: always the company; the address of one place with the GSTIN of another."""
    text = _said(_quote(), _with_gst(gstin))
    assert f"GSTIN {gstin}" in text and address in text
    others = {"1 Mill Road", "5 Shop Road", "9 Works Road"} - {address}
    assert [x for x in others if x in text] == [] and text.count("GSTIN ") == 1
    assert "Kite Private Limited" in text and "Tax as applicable" in text


def test_a_shared_gstin_prints_the_first_place_with_an_address() -> None:
    details = _with_gst("27AAPFU0939F1ZV")
    details["company"]["registered_address"] = ""
    assert "5 Shop Road" in _said(_quote(), details)


def test_with_gst_off_the_page_is_as_before() -> None:
    buyer = {**BLANK, "name": "Asha", "state_code": "KA"}
    off = _with_gst("29AAPFU0939F1ZR")
    off["tax"]["mode"] = "none"
    assert _said(_quote(bill_to=buyer), off) == _said(_quote(bill_to=buyer), _details())


_MH, _KA = "27AAPFU0939F1ZV", "29AAGCB7383J1Z4"


@pytest.mark.parametrize(("bill", "ship", "said"), [
    # One address, or two in one state.
    ({"state_code": "MH"}, {}, "Maharashtra"),
    ({}, {"state_code": "KA"}, "Karnataka"),
    ({}, {"state_code": "KA", "gstin": _KA}, None),
    ({"name": "Asha", "state_code": "KA"}, {"name": "Meena", "state_code": "KA"}, "Karnataka"),
    # The goods go to the buyer in another state.
    ({"state_code": "MH"}, {"state_code": "KA"}, "Karnataka"),
    ({"name": "Asha  Traders", "state_code": "MH", "gstin": _MH},
     {"name": "asha traders", "state_code": "KA"}, "Karnataka"),
    # They go to another person for the buyer: two GSTINs.
    ({"name": "Asha", "state_code": "MH", "gstin": _MH},
     {"name": "Meena", "state_code": "KA", "gstin": _KA}, "Maharashtra"),
    # No guess: two names and no two GSTINs, a GSTIN on one side, or no state.
    ({"name": "Asha", "state_code": "MH", "gstin": _MH}, {"name": "Meena", "state_code": "KA"}, None),
    ({"name": "Asha", "state_code": "MH"}, {"state_code": "KA", "gstin": _KA}, None),
    ({"state_code": "MH"}, {"address": "1 Dock Road, Dubai"}, None),
    ({"name": "Asha"}, {}, None),
    ({"gstin": _MH}, {"state_code": "KA", "gstin": _KA}, None),
    ({}, {}, None),
])
def test_the_place_of_supply_is_never_a_guess(bill: Any, ship: Any, said: str | None) -> None:
    quote = _quote(bill_to={**BLANK, **bill}, ship_to={**BLANK, **ship})
    facts = quote_document.quote_layout(quote, _with_gst("27AAPFU0939F1ZV"), None)["facts"]
    assert {f["label"]: f["value"] for f in facts}.get("Place of supply") == said


def test_the_page_gives_the_rule_the_codes_of_its_products() -> None:
    """Work on a building follows the building, so the page names no place. A note has no
    code and is no doubt. Mutations: pass no code; pass the lines that are notes too."""
    def place(*lines: Any) -> list[str]:
        quote = _quote(*lines, bill_to={**BLANK, "state_code": "KA"})
        facts = quote_document.quote_layout(quote, _with_gst(_MH), None)["facts"]
        return [f["value"] for f in facts if f["label"] == "Place of supply"]

    assert place(_item(), _note("Install", "section"), _note("Thank you")) == ["Karnataka"]
    assert place(_item(), _item("Work on site", hsn_sac="995411")) == []
    assert place(_item(hsn_sac=None)) == []


def test_the_state_of_the_premises_prints_once() -> None:
    details = _with_gst("29AAPFU0939F1ZR")
    assert "9 Works Road\nKarnataka\nGSTIN" in _said(_quote(), details)
    details["premises"][1]["address"] = "9 Works Road\nBengaluru, karnataka 560001"
    assert _said(_quote(), details).casefold().count("karnataka") == 1


def test_the_longest_state_fits_beside_the_dates() -> None:
    longest = max(STATE_NAME, key=lambda c: len(STATE_NAME[c]))
    doc = _pdf(_quote(ship_to={**BLANK, "state_code": longest}), _with_gst("29AAPFU0939F1ZR"))
    text = " ".join(doc[0].get_text().split())
    assert "Place of supply" in text
    _is_clean(doc)


def test_a_discount_prints_while_one_line_has_it() -> None:
    """Without it, the quantity times the price is not the amount."""
    details = _details()
    details["format"].update(discount=HIDE)
    text = _pdf(_quote(_item(discount_bp=0), _item(), _note("x")), details)[0].get_text()
    assert "Discount" in text and "7.5%" in text
    text = _pdf(_quote(_item(discount_bp=0), _note("x")), details)[0].get_text()
    assert "Discount" not in text


def test_each_number_ends_at_the_right_of_its_column() -> None:
    lines = [_item(qty="1", price="5.00", discount_bp=0, amount="5.00"),
             _item(qty="999999999.999", price="100.00", amount="99999999999.90"),
             _item(qty="12.5", price="999999999999.99", amount="999999999999.99")]
    doc = _pdf(_quote(*lines))
    ends: dict[str, set[int]] = {}
    for box, word in _words(doc[0]):
        for column, values in (("qty", {"1", "99,99,99,999.999", "12.5"}),
                               ("price", {"100.00"}),
                               ("amount", {"99,99,99,99,999.90"})):
            if word in values and box.x0 > 200 and box.y0 < 700:
                ends.setdefault(column, set()).add(round(box.x1))
    assert len(ends["qty"]) == 1 and len(ends["amount"]) == 1
    assert max(ends["qty"]) < max(ends["price"]) < max(ends["amount"]) == 553
    _is_clean(doc)


def test_a_section_never_ends_a_page() -> None:
    """Mutation: a section with no room for the line under it."""
    for before in range(12, 24):
        doc = _pdf(_quote(*[_item() for _ in range(before)], _note("Parts", "section"),
                          _item("Under it")))
        page = next(p for p in doc if "Parts" in p.get_text())
        assert "Under it" in page.get_text(), before


@pytest.mark.parametrize("text", ["Long name of a machine ", "W", *SCRIPTS.values()])
def test_a_hundred_of_the_longest_lines_fit_and_nothing_meets(text: str) -> None:
    """A name of 2,000 characters, a note of 1,000, and a name with no space. The limit of
    the layout is 13 s in the route. Mutation: the wrap that measures the line again."""
    name, note = (text * 2000)[:2000], ((text + " ") * 1000)[:1000]
    start = time.process_time()
    doc = _pdf(_quote(*[_item(name) if n % 2 else _note(note) for n in range(100)]),
               _details())
    assert time.process_time() - start < 10
    assert doc.page_count <= pdf_render.MAX_QUOTE_PAGES
    if text.isascii():
        said = "".join(p.get_text() for p in doc).replace("\n", "").replace(" ", "")
        plain = text.replace(" ", "")
        assert said.count(plain) >= 50 * (2000 // len(text)) * 0.95
    for page in list(doc)[:6]:
        one = pymupdf.open()
        one.insert_pdf(doc, from_page=page.number, to_page=page.number)
        _is_clean(one)


@pytest.mark.parametrize("before", [12, 16, 19])
def test_a_text_over_a_page_break_loses_no_word(before: int) -> None:
    """Mutation: ``at + len(part) + 1`` in ``_QuoteCanvas._written``, which drops a line at
    each break."""
    words = [f"w{n:04}" for n in range(660)]
    doc = _pdf(_quote(*[_item() for _ in range(before)], _note(" ".join(words))))
    found = Counter(w for page in doc for _, w in _words(page) if w[0] == "w" and w[1:].isdigit())
    assert sum(any(w in p.get_text() for w in words) for p in doc) >= 2, "it breaks"
    assert found == Counter(words)


def test_a_quote_of_too_many_pages_is_a_refusal() -> None:
    with pytest.raises(PdfRenderError) as err:
        _pdf(_quote(*[_note("\n".join("a" * 500)) for _ in range(60)]))
    assert err.value.status == 413


# ── The three layouts (OI-6b-2) ─────────────────────────────────────────────

LOOKS = list(pdf_render.QUOTE_LOOKS)


def _look(name: str, **company: str) -> dict[str, Any]:
    details = _details(**company)
    details["format"]["layout"] = name
    return details


def _plain(doc: pymupdf.Document, skip: str = r"Page \d+ of \d+") -> Counter[str]:
    """The letters of the lines of a quote, with no break, no head and no foot."""
    said = re.sub(skip, "", "".join(p.get_text() for p in doc))
    return Counter(re.sub(r"\s", "", said))


def test_the_admin_and_the_page_have_the_same_layouts() -> None:
    assert tuple(LOOKS) == document_details.LAYOUTS
    assert document_details.empty_doc()["format"]["layout"] == LOOKS[0]


@pytest.mark.parametrize("look", LOOKS)
@pytest.mark.parametrize("script", ["Printer", *SCRIPTS.values()], ids=["latin", *SCRIPTS])
@pytest.mark.parametrize("lines", [1, 100])
def test_each_layout_draws_each_script(look: str, script: str, lines: int) -> None:
    """Mutation: a size that lets two texts meet, or a page with no mark."""
    doc = _pdf(_quote(*[_item(f"{script} {n}") for n in range(lines)],
                      tax=_taxed("CGST", "SGST", rates=_RATES)),
               _look(look, trade_name=script))
    _is_clean(doc)
    for n, page in enumerate(doc, start=1):
        text = page.get_text()
        assert text.count("DRAFT") == 2 and f"Page {n} of {doc.page_count}" in text
        assert ("HSN/SAC" in text) == ("3,470.14" in text), "the head is over each line"


def test_each_layout_prints_the_same_words() -> None:
    """On one page each, so no head or foot comes twice. Mutation: a layout drops a part."""
    buyer = {"name": "Asha Traders", "address": "12 Mill Road\nCamp", "state_code": "MH",
             "pin": "411001", "gstin": "29AAGCB7383J1Z4"}
    quote = _quote(_note("Machines", "section"), *[_item(f"Part {n}") for n in range(4)],
                   _note("Ships in two boxes."), bill_to=buyer, ship_to=buyer, tax=_taxed("IGST"))
    docs = [_pdf(quote, _look(look)) for look in LOOKS]
    assert [d.page_count for d in docs] == [1, 1, 1]
    assert _plain(docs[0]) == _plain(docs[1]) == _plain(docs[2])


def test_the_layouts_differ_in_size() -> None:
    quote = _quote(*[_item(f"Part {n}") for n in range(100)])
    standard, compact, spacious = (_pdf(quote, _look(look)).page_count for look in LOOKS)
    assert compact < standard < spacious


@pytest.mark.parametrize("look", LOOKS)
def test_a_section_never_stands_alone_in_a_layout(look: str) -> None:
    """Mutation: the room under a section stays that of Standard."""
    name = "A long name of a machine " * 5
    for before in range(8, 42):
        doc = _pdf(_quote(*[_item() for _ in range(before)], _note("Alone", "section"), _item(name)),
                   _look(look))
        page = next(p.get_text() for p in doc if "Alone" in p.get_text())
        assert "A long name" in page, before


@pytest.mark.parametrize("look", LOOKS)
def test_a_section_keeps_a_product_with_a_picture(look: str) -> None:
    """The note moves the section down in small steps. Mutation: the room of a line of text."""
    art = {"p": _art(64, 64)}
    for before in range(24, 50):
        for lines in range(1, 6):
            doc = _pdf(_quote(*[_item() for _ in range(before)], _note("\n".join("x" * lines)),
                              _note("Alone", "section"), _item("Shown", product_id="p")),
                       _pictured(look), None, art)
            page = next(p.get_text() for p in doc if "Alone" in p.get_text())
            assert "Shown" in page, (before, lines)


@pytest.mark.parametrize("shown", [False, True], ids=["words", "pictures"])
@pytest.mark.parametrize("look", ["standard", "spacious"])
def test_the_table_head_keeps_its_first_product(look: str, shown: bool) -> None:
    """A long address moves the table down, and a long section stands first. Mutation: the
    room of the head without the section."""
    art = {"p": _art(64, 64)}
    for words in (30, 80):
        for lines in range(24, 46):
            buyer = {**BLANK, "name": "Asha", "address": "\n".join("x" * lines)}
            doc = _pdf(_quote(_note("Machines " * words, "section"), _item("Shown", product_id="p"),
                              bill_to=buyer), _pictured(look) if shown else _look(look), None, art)
            page = next(p.get_text() for p in doc if "Amount (INR)" in p.get_text())
            assert "Shown" in page, (words, lines)


@pytest.mark.parametrize("look", LOOKS)
def test_a_title_of_the_terms_never_ends_a_page(look: str) -> None:
    """Task 7537. The bank has four lines, and a page can end at each place of the foot.
    Mutation: room for the title and two lines only, and then a low text goes on alone."""
    titles = {"Payment terms", "Delivery terms", "Warranty", "Bank details"}
    details = _look(look)
    details["payment"].update(ifsc="SBIN0001234", upi="kite@bank")
    for lines in range(1, 61):
        for page in _pdf(_quote(*[_item() for _ in range(lines)]), details):
            said = [(b[1], b[4].strip().splitlines()[-1]) for b in page.get_text("blocks")
                    if b[1] < page.rect.height - 58 and b[4].strip() != "DRAFT"]
            assert max(said)[1] not in titles, (lines, page.number)


def test_a_shaped_text_keeps_its_title_in_the_last_room_of_a_page() -> None:
    """The page ends just under the text. Mutation: no slack, and then MuPDF breaks the text
    in a box of its own height."""
    from gateway.pdf_render import QUOTE_LOOKS, _quote_foot, _QuoteCanvas, _Writer

    text = "\n".join([TAMIL] * 3)
    for step in range(60):
        w = _Writer()
        cv = _QuoteCanvas(w, "x", QUOTE_LOOKS["standard"])
        title = cv.words(cv.MARGIN, cv.inner, "Bank", "#000000", size=9, bold=True)
        high = cv.whole(cv.words(cv.MARGIN, cv.inner, text, "#000000"))
        # 4 points over the totals, 10 over the title and 2 under it.
        cv.y = cv.bottom - 16 - title.lead - high - step / 40
        _quote_foot(cv, {"totals": [], "blocks": [{"title": "Bank", "text": text}]})
        cv.flush()
        page = next(p for p in w.doc if "Bank" in p.get_text())
        assert page.number == w.doc.page_count - 1, step


@pytest.mark.parametrize("name", ["Payment terms", "அச்சு"])
def test_long_terms_break_over_pages_and_lose_no_word(name: str) -> None:
    """A text of more than half a page never moves whole. Mutation: it starts a new page."""
    details = _details()
    details["payment"]["payment_terms"] = "\n".join(f"{name} {n}." for n in range(70))
    doc = _pdf(_quote(*[_item() for _ in range(15)]), details)
    text = "".join(page.get_text() for page in doc)
    assert all(f" {n}." in text for n in range(70))
    first = next(page for page in doc if " 0." in page.get_text())
    assert "3,470.14" in first.get_text(), "the terms start under the totals"


@pytest.mark.parametrize("look", LOOKS)
def test_the_optional_lines_stand_after_the_totals(look: str) -> None:
    """CRX 10j-1. The numbers go on, and the columns of the two tables stand in one line."""
    doc = _pdf(_quote(_item("Laser", optional=True, amount="98765432.10"), _item("Printer"),
                      _note("Ships in two boxes.")), _look(look))
    # The text of a PDF has no order of the page, so each word is found by its place.
    places = [doc[0].search_for(x)[0].y0 for x in ("Printer", "Ships in two boxes.", "Subtotal (INR)",
                                      quote_document.OPTIONS_TITLE, quote_document.OPTIONS_NOTE,
                                      "Laser", "Payment terms")]
    assert places == sorted(places) and len(set(places)) == len(places)
    text = doc[0].get_text()
    assert "9,87,65,432.10" in text and text.count("Amount (INR)") == 2
    found = {word: box for box, word in _words(doc[0]) if word in ("Laser", "Printer")}
    assert found["Laser"].x0 == pytest.approx(found["Printer"].x0, abs=0.5)
    numbers = {word: box for box, word in _words(doc[0])
               if word in ("1", "2") and box.x0 < 60}
    assert numbers["1"].y0 < numbers["2"].y0
    _is_clean(doc)


@pytest.mark.parametrize("over", [(), (_note("Extras", "section"),)], ids=["line", "section"])
@pytest.mark.parametrize("look", LOOKS)
def test_the_title_of_the_optional_lines_never_ends_a_page(look: str, over: Any) -> None:
    """Mutation: no room is kept for the head of the table, its section and its first line."""
    for lines in range(1, 45):
        doc = _pdf(_quote(*[_item() for _ in range(lines)], *over, _item("Laser", optional=True)),
                   _look(look))
        page = next(p for p in doc if quote_document.OPTIONS_TITLE in p.get_text())
        assert "Laser" in page.get_text(), lines


def test_a_section_of_optional_lines_only_goes_with_them() -> None:
    """CRX 10j-2. The screen has the same case in ``quotes.test.ts``. Mutation: the section
    stays in the first table, and prints as a heading over nothing."""
    def extra(name: str) -> dict[str, Any]:
        return _item(name, optional=True)

    def section(text: str) -> dict[str, Any]:
        return _note(text, "section")

    layout = quote_document.quote_layout(
        _quote(extra("A"), section("Machines"), _item("B"), extra("C"), section("Extras"),
               extra("D"), _note("N"), section("More"), _item("E"), extra("F"), section("Empty")),
        _details(), None)

    def said(lines: list[dict[str, str]]) -> list[str]:
        return [f"{x['no']} {x['name']}" if x["kind"] == "item" else x["text"] for x in lines]

    assert said(layout["lines"]) == ["Machines", "1 B", "More", "2 E", "Empty"]
    assert said(layout["options"]["lines"]) == ["3 A", "4 C", "5 F", "Extras", "6 D", "N"]


def test_a_quote_has_at_most_100_lines_with_the_optional_ones() -> None:
    with pytest.raises(PdfRenderError, match="at most 100"):
        _pdf(_quote(*[_item() for _ in range(60)], *[_item(optional=True) for _ in range(41)]))


def test_an_own_word_of_a_quote_comes_before_the_one_of_the_company() -> None:
    """CRX 10j-3. Each word alone, and the bank stays the one of the company."""
    def blocks(**own: str) -> dict[str, str]:
        terms = {"payment_terms": "", "delivery_terms": "", "warranty": "", **own}
        layout = quote_document.quote_layout(_quote(terms=terms), _details(), None)
        return {x["title"]: x["text"] for x in layout["blocks"]}

    usual = blocks()
    assert usual["Warranty"] == "One year."
    for key, title in (("payment_terms", "Payment terms"), ("delivery_terms", "Delivery terms"),
                       ("warranty", "Warranty")):
        assert blocks(**{key: "Own."}) == {**usual, title: "Own."}


def test_an_optional_service_changes_no_place_of_supply_on_the_page() -> None:
    """Mutation: ``_supply`` reads the code of the optional line. A service settles no place."""
    details = _details()
    details["tax"].update(mode="gst", seller_gstin="27AAPFU0939F1ZV")
    buyer = {**BLANK, "name": "Asha", "state_code": "MH"}

    def place(optional: bool) -> str | None:
        layout = quote_document.quote_layout(
            _quote(_item(), _item("Visit", hsn_sac="998713", optional=optional), bill_to=buyer),
            details, None)
        return {x["label"]: x["value"] for x in layout["facts"]}.get("Place of supply")

    assert (place(True), place(False)) == ("Maharashtra", None)


def test_a_quote_with_no_optional_line_has_no_such_key() -> None:
    assert "options" not in quote_document.quote_layout(_quote(), _details(), None)


@pytest.mark.parametrize("look", LOOKS)
def test_two_sections_keep_their_bands_apart(look: str) -> None:
    """Mutation: the band of Compact starts where the one over it ends."""
    page = _pdf(_quote(_note("One", "section"), _note("Two", "section"), _item()), _look(look))[0]
    bands = sorted((d["rect"] for d in page.get_drawings() if d["type"] == "f"), key=lambda r: r.y0)
    assert len(bands) == 2 and bands[1].y0 - bands[0].y1 >= 0.9


@pytest.mark.parametrize("look", LOOKS)
def test_numbers_that_fit_in_standard_fit_in_each_layout(look: str) -> None:
    """Mutation: the smallest size of the numbers grows with the layout."""
    wide = {"price": "9" * 16 + ".99", "amount": "9" * 19 + ".99", "qty": "9" * 9 + ".999"}
    _is_clean(_pdf(_quote(_item("Part", **wide)), _look(look)))


@pytest.mark.parametrize("look", ["", "tall", None, 1, ["compact"]])
def test_an_unknown_layout_draws_nothing(look: Any) -> None:
    source = json.loads(quote_source(quote_document.quote_layout(_quote(), _details(), None)))
    with pytest.raises(PdfRenderError) as err:
        document_to_pdf(json.dumps({**source, "look": look}))
    assert err.value.status == 422


# ── The letters ─────────────────────────────────────────────────────────────


def _glyphs(doc: pymupdf.Document) -> bytes:
    """The ink of the first page, small enough to compare."""
    return bytes(doc[0].get_pixmap(dpi=100, colorspace=pymupdf.csGRAY).samples)


@pytest.mark.parametrize("name", list(SCRIPTS))
def test_the_letters_of_a_script_join(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """The text writer draws each code point alone. The page must not look like that.
    Mutation: ``plain`` says yes to each text."""
    quote = _quote(_item(SCRIPTS[name]), _note(SCRIPTS[name]))
    details = _details(trade_name=SCRIPTS[name])
    joined = _pdf(quote, details)
    fonts = {f[3] for f in joined[0].get_fonts()} | {
        f[3] for f in joined.get_page_fonts(0, full=True)}
    assert any("Noto" in f for f in fonts), fonts
    with monkeypatch.context() as alone:
        alone.setattr(pdf_render._QuoteCanvas, "plain", lambda self, text, bold: True)
        apart = _pdf(quote, details)
    assert _glyphs(joined) != _glyphs(apart)
    _is_clean(joined)


def test_no_markup_link_or_image_of_a_member_works() -> None:
    """In the text writer and in the shaper. Mutation: no escape in the shaper."""
    bad = ('<a href="https://evil.example">x</a> <img src="file:///etc/passwd"> **b** {{x}} '
           "<script>alert(1)</script> &lt;b&gt; R&D &amp;")
    for text in (bad, f"{HINDI} {bad}"):
        doc = _pdf(_quote(_item(text), _note(text), _note(text, "section"),
                          bill_to={**BLANK, "name": text, "address": text}),
                   _details(trade_name=text))
        said = "".join(p.get_text() for p in doc).replace("\n", "").replace(" ", "")
        for word in ("<ahref=", "<imgsrc=", "**b**", "{{x}}", "<script>", "&lt;b&gt;", "R&D&amp;"):
            assert said.count(word) >= 6, (word, said)
        assert all(not p.get_links() and not p.get_images() for p in doc)


def test_the_layout_takes_its_own_shape_only() -> None:
    good = json.loads(quote_source(quote_document.quote_layout(_quote(), _details(), None)))

    def refused(**more: Any) -> int:
        with pytest.raises(PdfRenderError) as err:
            document_to_pdf(json.dumps({**good, **more}))
        return err.value.status

    assert refused(image="file:///etc/passwd") == 422
    assert refused(lines=[{"kind": "item", "name": "x"}]) == 422
    assert refused(lines=[{"kind": "total", "text": "x"}]) == 422
    assert refused(lines=[_note("x")] * 101) == 413
    assert refused(seller={"name": "x", "text": "y", "logo": "z"}) == 422
    assert refused(logo="not base64") == 422
    assert refused(totals=None) == 422
    # A line and the head have the same columns, and the other five always print.
    assert refused(heads={k: v for k, v in good["heads"].items() if k != "unit"}) == 422
    assert refused(heads={k: v for k, v in good["heads"].items() if k != "price"}) == 422
    # Also when the head and each line agree: only HSN, unit and discount can go.
    for fixed in ("name", "qty", "price", "amount"):
        assert refused(
            heads={k: v for k, v in good["heads"].items() if k != fixed},
            lines=[{k: v for k, v in x.items() if k != fixed} for x in good["lines"]],
        ) == 422, fixed
    assert refused(heads={**good["heads"], "image": "x"}) == 422
    # A column of pictures is in the head and in each line, and each key has its picture.
    drawn = {"heads": {**good["heads"], "picture": "Picture"},
             "lines": [{**x, "picture": "p"} for x in good["lines"]]}
    png = base64.b64encode(_art(9, 9)).decode()
    assert document_to_pdf(json.dumps({**good, **drawn, "pictures": {"p": png}}))[:4] == b"%PDF"
    for bad in ({}, {"q": png}, {"p": png, "q": png}, {"p": "file:///etc/passwd"}, {"p": None},
                {"p": base64.b64encode(b"<svg/>").decode()}, [], None):
        assert refused(**drawn, pictures=bad) == 422, bad
    assert refused(heads=drawn["heads"]) == 422


# ── The pictures of the products (OI-6b-5b, task 7544) ──────────────────────


def _art(width: int, height: int, colour: tuple[int, ...] = (200, 30, 30), *, clear: bool = False,
         noise: bool = False) -> bytes:
    """A picture as the store holds it: a JPEG, or a PNG with clear parts."""
    if noise:
        raw = os.urandom(width * height * (4 if clear else 3))
    else:
        raw = bytes((*colour, 0) if clear else colour) * (width * height)
    pix = pymupdf.Pixmap(pymupdf.csRGB, width, height, raw, clear)
    return pix.tobytes("png") if clear else pix.tobytes("jpeg")


def _dots(colours: int) -> bytes:
    """256 x 256 pixels of noise in a few colours, with one clear pixel, as a PNG."""
    from PIL import Image

    shades = [(220, 0, 0), (0, 0, 220), (0, 200, 0), (230, 220, 0)][:colours]
    image = Image.new("P", (256, 256))
    image.putpalette([v for c in [(255, 255, 255), *shades] for v in c])
    image.putdata([0, *(1 + b % colours for b in os.urandom(256 * 256 - 1))])
    out = io.BytesIO()
    image.save(out, "PNG", transparency=0, optimize=True)
    return out.getvalue()


def _pictured(look: str = "standard") -> dict[str, Any]:
    details = _look(look)
    details["format"]["picture"] = SHOW
    return details


def _places(page: pymupdf.Page) -> list[pymupdf.Rect]:
    return sorted((pymupdf.Rect(i["bbox"]) for i in page.get_image_info()), key=lambda b: b.y0)


def _images(doc: pymupdf.Document) -> set[int]:
    return {i[0] for page in doc for i in page.get_images()}


def test_the_pictures_are_off_until_an_admin_turns_them_on() -> None:
    """Mutations: the column on by default; the column with no picture in it."""
    lines = [_item(f"Part {n}", product_id=f"p{n}") for n in range(60)]
    art = {"p3": _art(20, 20)}
    before = [p.get_text("words") for p in _pdf(_quote(*lines), _details())]
    for details, pictures in ((_details(), art), (_pictured(), None), (_pictured(), {}),
                              (_pictured(), {"of-another-quote": _art(20, 20)})):
        doc = _pdf(_quote(*lines), details, None, pictures)
        assert [p.get_text("words") for p in doc] == before
        assert _images(doc) == set()


@pytest.mark.parametrize("look", LOOKS)
def test_a_picture_stands_in_the_row_of_its_product(look: str) -> None:
    """A wide one, a high one and a line with none. Each keeps its own shape."""
    lines = [_note("Machines", "section"), _item("Wide", product_id="w"), _note("A note."),
             _item("None", product_id="n"), _item("High", product_id="h")]
    doc = _pdf(_quote(*lines), _pictured(look), None, {"w": _art(200, 100), "h": _art(60, 120)})
    wide, high = _places(doc[0])
    assert (round(wide.width), round(wide.height)) == (40, 20)
    assert (round(high.width), round(high.height)) == (20, 40)
    words = {w: box for box, w in _words(doc[0])}
    assert "Picture" in words
    for box, word in ((wide, "Wide"), (high, "High")):
        assert abs(box.y0 - words[word].y0) < 4 and box.x1 < words[word].x0, word
    assert words["None"].x0 == words["Wide"].x0, "an empty cell keeps the column"
    _is_clean(doc)


def test_ten_lines_of_one_product_hold_one_image() -> None:
    """Also over two pages. MuPDF joins equal bytes too, so this fences the file alone."""
    lines = [_item(f"Part {n}", product_id="p") for n in range(30)]
    doc = _pdf(_quote(*lines), _pictured(), None, {"p": _art(200, 200)})
    assert doc.page_count > 1 and len(_images(doc)) == 1
    assert sum(len(_places(page)) for page in doc) == 30


def test_a_clear_part_of_a_picture_prints_white() -> None:
    """What hides under a clear pixel never shows. Mutation: drop the clear parts alone."""
    doc = _pdf(_quote(_item(product_id="p")), _pictured(), None,
               {"p": _art(64, 64, (200, 0, 0), clear=True)})
    pix = pymupdf.Pixmap(doc, next(iter(_images(doc))))
    assert min(pix.pixel(30, 30)) > 245


@pytest.mark.parametrize("look", LOOKS)
def test_the_pictures_go_when_the_name_has_no_room(look: str) -> None:
    """Very wide numbers. The quote still prints, and it loses no number. A quote in lakhs
    keeps its pictures. Mutations: no second try; the name at any width."""
    art = {"p": _art(64, 64)}
    wide = {"qty": "999999999.999", "price": "99999999999999.99", "amount": "9999999999999999.99",
            "hsn_sac": "99887766554433", "unit": "THOUSANDS OF"}
    doc = _pdf(_quote(_item("Printer", product_id="p", **wide)), _pictured(look), None, art)
    assert _images(doc) == set() and "Picture" not in doc[0].get_text()
    assert "9,99,99,99,99,99,99,999.99" in doc[0].get_text()
    _is_clean(doc)
    lakhs = {"qty": "12", "price": "1250000.00", "amount": "15000000.00"}
    doc = _pdf(_quote(_item("Printer", product_id="p", **lakhs)), _pictured(look), None, art)
    assert len(_images(doc)) == 1
    _is_clean(doc)


@pytest.mark.parametrize("look", LOOKS)
@pytest.mark.parametrize("kind", ["jpeg", "two", "four"])
def test_a_hundred_pictures_stay_in_the_limits(look: str, kind: str) -> None:
    """The worst pictures that the store takes: 32 KiB of noise each, and a PNG of 256 pixels
    with two or four colours. The limits are 10 MB and 13 s. Mutation: one quality for each
    JPEG that the page makes."""
    from gateway.routes.crm import product_pictures

    art = {f"p{n}": _art(118, 118, noise=True) if kind == "jpeg" else
           _dots({"two": 2, "four": 4}[kind]) for n in range(100)}
    sizes = [len(x) for x in art.values()]
    assert 8_000 < max(sizes) <= product_pictures.MOST, max(sizes)
    start = time.process_time()
    layout = quote_document.quote_layout(
        _quote(*[_item(f"Part {n}", product_id=f"p{n}") for n in range(100)]), _pictured(look),
        None, art)
    pdf = document_to_pdf(quote_source(layout))
    assert time.process_time() - start < 8
    assert len(pdf) < pdf_render.MAX_DOCUMENT_PDF_BYTES * 0.8
    doc = pymupdf.open("pdf", pdf)
    assert len(_images(doc)) == 100
    for page in doc:
        for a, b in itertools.pairwise(_places(page)):
            assert a.y1 < b.y0
        assert all(b.y1 < page.rect.height - 40 for b in _places(page))


# ── The record, and the name of the file ────────────────────────────────────


def test_the_format_record_draws_as_before() -> None:
    """The words of a record of four pages, and the place of each. Taken from the code before 10g-3."""
    pdf = document_to_pdf(record_source({
        "title": "Invoice INV-0042", "logo": None,
        "fields": [{"label": "Customer", "value": "Acme Works " * 30}],
        "columns": ["Item", "Qty", "Amount"],
        "rows": [[f"Bracket {n}", "4", "120.00"] for n in range(120)]}))
    with pymupdf.open("pdf", pdf) as doc:
        words = [[(round(v, 1) if isinstance(v, float) else v) for v in w[:5]]
                 for page in doc for w in page.get_text("words")]
        assert doc.page_count == RECORD_PAGES
    assert hashlib.sha256(json.dumps(words).encode()).hexdigest() == RECORD_WORDS


def test_a_quote_with_each_column_draws_as_before() -> None:
    """The words of a quote of three pages, and the place of each. Taken from the code
    before OI-6b-1."""
    buyer = {"name": "Asha Traders", "address": "12 Mill Road\nCamp", "state_code": "MH",
             "pin": "411001", "gstin": "29AAGCB7383J1Z4"}
    doc = _pdf(_quote(_note("Machines", "section"), *[_item(f"Part {n}") for n in range(60)],
                      _note("Ships in two boxes."), bill_to=buyer))
    words = [[(round(v, 1) if isinstance(v, float) else v) for v in w[:5]]
             for page in doc for w in page.get_text("words")]
    assert doc.page_count == 3
    assert hashlib.sha256(json.dumps(words).encode()).hexdigest() == QUOTE_WORDS


QUOTE_WORDS = "9ee509922a00568a9805b2ede9bb94e7d3887f64227661822681146c96bae9e3"
RECORD_PAGES = 4
RECORD_WORDS = "c32556913ee92bf2e902936dc1e8aa4d36cff67c656774e95734ffbf659addc2"


@pytest.mark.parametrize(("buyer", "deal", "said"), [
    ("Asha Traders", "Deal", "Quote Asha Traders version 2 DRAFT.pdf"),
    ("", "Mill: 3 printers?", "Quote Mill 3 printers version 2 DRAFT.pdf"),
    ("", None, "Quote version 2 DRAFT.pdf"),
    ("x" * 400, None, f"Quote {'x' * 60} version 2 DRAFT.pdf"),
    ("a.b\u202epdf.exe", None, "Quote a.bpdf.exe version 2 DRAFT.pdf"),
])
def test_the_name_of_the_file(buyer: str, deal: str | None, said: str) -> None:
    quote = _quote(bill_to={**BLANK, "name": buyer})
    assert quote_document.file_name(quote, deal) == said


def test_the_number_is_on_each_page_and_in_the_name() -> None:
    """Mutations: no number in the head of the later pages; a "/" in the name of the file."""
    with _pdf(_quote(*[_item(f"Printer {n}") for n in range(60)], number="KM-0142")) as doc:
        assert len(doc) > 1
        assert "Quote number" in doc[0].get_text() and "KM-0142" in doc[0].get_text()
        assert all("Quotation KM-0142, version 2" in page.get_text() for page in list(doc)[1:])
    with _pdf(_quote()) as doc:
        assert "Quote number" not in doc[0].get_text() and "None" not in doc[0].get_text()
    assert quote_document.file_name(_quote(number="QTN/26-27/0142"), "Deal") == (
        "Quote QTN-26-27-0142 Deal version 2 DRAFT.pdf")
    assert quote_document.file_name(_quote(), "Deal") == "Quote Deal version 2 DRAFT.pdf"


@pytest.mark.parametrize("look", LOOKS)
def test_a_wide_number_stays_on_one_line(look: str) -> None:
    """A cut number reads as another one. Mutation: the room of a usual number."""
    for number in ("WWWWWWWWW-1000000", "COMMUNITY/1000000"):
        doc = _pdf(_quote(number=number), _look(look, trade_name="A long name of a trade " * 8))
        _is_clean(doc)
        words = doc[0].get_text("words")
        at = {w[4]: w[1] for w in words}
        assert number in at, "the number is one word"
        assert at[number] == pytest.approx(at["number"], abs=0.1)
        assert at["Date"] == pytest.approx(min(w[1] for w in words if w[4] == "2027"), abs=0.1)
