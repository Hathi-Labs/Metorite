"""The plan of an import, with no database (CRX 6a, ``import_plan.py``)."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest
from gateway.routes.crm import import_plan as ip


def _def(key: str, kind: str = "text", label: str | None = None, **more):
    return SimpleNamespace(**{
        "key": key, "label": label or key.replace("_", " ").title(), "type": kind,
        "is_system": False, "retired": False, "required": False, "options": (),
        "default_value": None, **more})


def _fields(entity: str, *custom):
    from gateway.routes.crm.core import SYSTEM_FIELDS

    fixed = [_def(f.key, f.type, f.label, is_system=True) for f in SYSTEM_FIELDS[entity]]
    return ip.import_fields(entity, [*fixed, *custom])


def _ctx(entity="leads", headers=(), mapping=(), custom=(), **more) -> ip.Context:
    return ip.Context(entity=entity, fields=_fields(entity, *custom), mapping=list(mapping),
                      headers=list(headers or mapping), **more)


# ── The map ─────────────────────────────────────────────────────────────────


def test_the_first_map_reads_names_then_values() -> None:
    heads = ["Full Name", "E-mail", "Mobile No.", "Company", "Lead Source", "Shoe size"]
    got = ip.first_map("leads", _fields("leads"), heads, [["A", "a@x.test", "1", "B", "C", "9"]])
    assert [k for k, _ in got] == [
        "full_name", "email", "mobile", "organization_name", "lead_source", None]
    got = ip.first_map("leads", _fields("leads"), ["A", "B"],
                       [["x", "a@x.test"], ["y", "b@x.test"]])
    assert got == [(None, None), ("email", "values")]


def test_a_retired_field_and_a_lookup_take_no_column() -> None:
    fields = _fields("leads", _def("gone", retired=True), _def("link", "lookup"), _def("ok"))
    assert {k for k in fields if k.startswith("custom.")} == {"custom.ok"}


@pytest.mark.parametrize("given", [["email"], ["email", "email"], ["email", "password"],
                                   ["email", "organization_id"], ["email", {"a": 1}]])
def test_a_map_that_the_file_or_the_crm_does_not_hold_is_refused(given) -> None:
    with pytest.raises(ValueError):
        ip.clean_map(_fields("leads"), ["a", "b"], given)


# ── Two readings ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("text", "order"), [
    ("25/12/2026", "dmy"), ("12/25/2026", "mdy"), ("03/04/2026", "?"), ("04/04/2026", None),
    ("2026-04-03", None), ("3 Apr 2026", None), ("hello", None)])
def test_the_order_that_a_date_proves(text: str, order) -> None:
    assert ip.date_order_of(text) == order


@pytest.mark.parametrize(("text", "style"), [
    ("1,234.50", "point"), ("1.234,50", "comma"), ("1,234", "?"), ("1.234", "?"),
    ("1.5", "point"), ("1,5", "comma"), ("1,23,456", "point"), ("1.234.567", "comma"),
    ("0,125", "comma"), ("1234", None), ("₹ 1,23,456.00", "point"), ("abc", None)])
def test_the_style_that_a_number_proves(text: str, style) -> None:
    assert ip.number_style_of(text) == style


def test_a_question_is_asked_and_never_guessed() -> None:
    ctx = _ctx(headers=["Day"], mapping=["custom.day"], custom=[_def("day", "date")])
    asked = ip.questions(ctx, [["03/04/2026"], ["05/06/2026"]])
    assert [(q.kind, q.answer, q.by) for q in asked] == [("dates", None, None)]
    told = ip.questions(ctx, [["03/04/2026"], ["25/06/2026"]])
    assert [(q.answer, q.by) for q in told] == [("dmy", "file")]
    both = ip.questions(ctx, [["03/04/2026"], ["25/06/2026"], ["06/25/2026"]])
    assert both[0].answer is None
    mine = ip.questions(replace(ctx, date_order="mdy"), [["03/04/2026"]])
    assert [(q.answer, q.by) for q in mine] == [("mdy", "you")]
    # With no answer, a row says so and stays out.
    assert ip.plan_row(1, ["03/04/2026"], ctx).problems


@pytest.mark.parametrize(("text", "order", "want"), [
    ("03/04/2026", "dmy", "2026-04-03"), ("03/04/2026", "mdy", "2026-03-04"),
    ("3-Apr-26", None, "2026-04-03"), ("April 3, 2026", None, "2026-04-03"),
    ("2026/4/3 10:30", None, "2026-04-03"), ("03.04.99", "dmy", "1999-04-03")])
def test_a_date_reads(text: str, order, want: str) -> None:
    assert ip.parse_date(text, order).date().isoformat() == want


@pytest.mark.parametrize("text", ["31/02/2026", "45/45/2026", "yesterday", "", "1/1/0001"])
def test_a_text_that_is_no_date_is_refused(text: str) -> None:
    with pytest.raises(ValueError):
        ip.parse_date(text, "dmy")


@pytest.mark.parametrize(("text", "style", "want"), [
    ("1,234", "point", 1234), ("1,234", "comma", 1.234), ("₹1,23,456.50", "point", 123456.5),
    ("-€ 1.234,50", "comma", -1234.5), ("12%", None, 12), ("+7", None, 7)])
def test_a_number_reads(text: str, style, want) -> None:
    assert ip.parse_number(text, style) == want


@pytest.mark.parametrize("text", ["1,2,3", "12 apples", "1e999", "nan", "--1", "Infinity"])
def test_a_text_that_is_no_number_is_refused(text: str) -> None:
    with pytest.raises(ValueError):
        ip.parse_number(text, "point")


# ── Cells and rows ──────────────────────────────────────────────────────────


def _one(kind: str, cell, **more):
    ctx = _ctx(headers=["X"], mapping=["custom.x"], custom=[_def("x", kind, **more)],
               date_order="dmy", number_style="point")
    return ip.coerce(ctx.fields["custom.x"], cell, ctx)


HOT = ({"value": "hot", "label": "Hot"}, {"value": "cold", "label": "Cold"})


def test_the_cell_of_each_type() -> None:
    assert _one("email", " Asha@X.test ") == "asha@x.test"
    assert _one("url", "www.x.test") == "https://www.x.test"
    assert _one("boolean", "yes") is True and _one("boolean", "0") is False
    assert _one("boolean", True) is True
    assert _one("select", "HOT", options=HOT) == "hot"
    assert _one("multiselect", "hot; cold", options=HOT) == ["hot", "cold"]
    assert _one("date", "03/04/2026") == "2026-04-03"
    assert _one("text", "'+91 98") == "+91 98"
    assert _one("text", 98765.0) == "98765"


@pytest.mark.parametrize(("kind", "cell"), [
    ("email", "asha"), ("boolean", "maybe"), ("number", "12.5x"), ("date", 45000),
    ("url", "nothing"), ("text", "#REF!"), ("text", "#NO RESULT")])
def test_a_bad_cell_says_the_field_and_why(kind: str, cell) -> None:
    with pytest.raises(ip.CellProblem, match=r"^X: "):
        _one(kind, cell)


def test_a_row_with_more_cells_than_headings_is_bad() -> None:
    ctx = _ctx(mapping=["email", "phone"])
    assert "comma" in ip.plan_row(1, ["a@x.test", "1", "2"], ctx).problems[0]
    assert not ip.plan_row(1, ["a@x.test", "9876543210", "", ""], ctx).problems


def test_an_unknown_owner_goes_to_the_report_and_never_to_the_record() -> None:
    ctx = _ctx(mapping=["email", "owner_email"], emails=frozenset({"rep@x.test"}),
               names={"rep one": "rep@x.test", "twin": None})
    assert ip.plan_row(1, ["a@x.test", "REP@x.test"], ctx).values["owner_email"] == "rep@x.test"
    assert ip.plan_row(1, ["a@x.test", "Rep One"], ctx).values["owner_email"] == "rep@x.test"
    for stranger in ("boss@other.test", "Twin", "nobody"):
        row = ip.plan_row(1, ["a@x.test", stranger], ctx)
        assert "owner_email" not in row.values and "not a member" in row.notes[0]


def test_a_status_by_its_name_and_a_lost_one_needs_a_reason() -> None:
    stages = {"won over": ip.Stage("1", "Won over", "open"), "dead": ip.Stage("2", "Dead", "lost")}
    ctx = _ctx(mapping=["email", "status_id", "lost_reason_id"], stages=stages,
               reasons={"price": "r1"})
    assert ip.plan_row(1, ["a@x.test", "WON OVER", ""], ctx).values["status_id"] == "1"
    assert ip.plan_row(1, ["a@x.test", "Dead", ""], ctx).missing
    assert ip.plan_row(1, ["a@x.test", "Dead", "Price"], ctx).values["lost_reason_id"] == "r1"
    odd = ip.plan_row(1, ["a@x.test", "Zzz", ""], ctx)
    assert "status_id" not in odd.values and odd.notes and not odd.missing


def test_what_each_record_needs() -> None:
    need = _def("need", required=True, label="Need")
    ctx = _ctx(mapping=["email", "custom.need"], custom=[need])
    assert ip.plan_row(1, ["a@x.test", ""], ctx).missing
    assert not ip.plan_row(1, ["a@x.test", "x"], ctx).missing
    assert ip.plan_row(1, ["", "x"], ctx).missing
    assert ip.plan_row(1, ["https://x.test"],
                       _ctx("organizations", mapping=["website"])).missing


# ── Duplicates ──────────────────────────────────────────────────────────────


def _lead(n: int, **values) -> ip.Row:
    return ip.Row(n, values=values)


def test_a_duplicate_is_an_email_then_a_phone_then_a_name() -> None:
    index = ip.Index("leads")
    index.add(ip.Known("leads", "1", "Asha Rao", "a@x.test", ("9876543210",)))
    hit = index.find(_lead(1, email="A@X.test"))
    assert hit and hit[1] == "email"
    hit = index.find(_lead(1, first_name="asha", last_name="rao", phone="+91 98765 43210"))
    assert hit and hit[1] == "phone"
    # A person with another email is another person, with the same name too.
    assert index.find(_lead(1, first_name="Asha", last_name="Rao", email="b@x.test")) is None
    assert index.find(_lead(1, first_name="asha", last_name="RAO"))
    assert index.find(_lead(1, phone="123")) is None


def test_the_phone_of_an_office_makes_two_people_one_never() -> None:
    index = ip.Index("contacts")
    for i, (name, mail) in enumerate([("Asha Rao", "a@x.test"), ("Ben Roy", ""),
                                      ("98765 43210", "")]):
        index.add(ip.Known("contacts", str(i), name, mail, ("9876543210",)))

    def find(**values):
        hit = index.find(_lead(9, phone="9876543210", **values))
        return hit and hit[0].id

    assert find(first_name="Asha", last_name="Rao", email="other@x.test") is None
    assert find(first_name="Cara", email="c@x.test") is None
    assert find(first_name="Cara") is None
    assert find(first_name="asha", last_name="rao") == "0"
    # Not the first one with the phone, and it is still found.
    assert find(first_name="Ben", last_name="Roy", email="b@x.test") == "1"
    lead = ip.Index("leads")
    lead.add(ip.Known("leads", "1", "Ravi (by Anil)", "", ("9876543210",), person="Ravi Kumar"))
    assert lead.find(_lead(1, phone="9876543210", first_name="Ravi", last_name="Kumar"))


def test_the_currencies_of_a_file_are_said() -> None:
    ctx = _ctx(headers=["X", "N"], mapping=["custom.x", "first_name"],
               custom=[_def("x", "currency")])
    assert ip.money_marks(ctx, [["₹ 5", "$ 1"], ["USD 5"], ["Rs. 7"], [5]]) == ["$", "₹"]
    assert ip.money_marks(ctx, [["5", "$"]]) == []


def test_a_contact_with_the_name_of_a_lead_row_is_no_duplicate() -> None:
    index = ip.Index("leads")
    index.add(ip.Known("contacts", "1", "Asha Rao", "a@x.test"))
    assert index.find(_lead(1, first_name="Asha", last_name="Rao")) is None
    assert index.find(_lead(1, email="a@x.test"))


def test_a_company_is_its_site_or_its_name() -> None:
    index = ip.Index("organizations")
    index.add(ip.Known("organizations", "1", "Acme Ltd", site="acme.test"))
    assert index.find(_lead(1, name="Other", website="https://www.ACME.test/in"))
    assert index.find(_lead(1, name="  acme   LTD "))
    assert index.find(_lead(1, name="Other", website="https://facebook.com/acme")) is None
    assert ip.site("https://facebook.com/acme") == ""


def test_the_words_of_a_duplicate() -> None:
    row = ip.known_of("leads", _lead(4, email="a@x.test", first_name="Asha"), "")
    assert ip.match_words(row, "email") == "Same email as row 4 of this file"
