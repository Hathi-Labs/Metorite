"""The company details for documents: the rules and the routes (OI-6a, task 7092).

Spec: ``project-docs/specs/organization_identity.md`` §4a. Code:
``gateway/document_details.py`` (the store and each rule of a field) and
``gateway/routes/document_details.py`` (the two admin routes). The database half
is ``test_org_document_details_r8.py``.

⚠️ The details hold a bank account. :data:`SECRET` is a made-up account number,
and the tests below look for it in each log line, audit event and refusal.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import copy
import itertools
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import structlog
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway import document_details as store
from gateway.places_data import GSTIN_STATES, STATE_NAME
from gateway.routes import document_details as routes

_ROOT = Path(__file__).resolve().parents[2]
ORG = "11111111-1111-4111-8111-111111111111"
OTHER_ORG = "22222222-2222-4222-8222-222222222222"
ADMIN = "asha@oi6.test"
PATH = "/settings/document-details"

#: A made-up account number. It must never leave the answer to the admin.
SECRET = "99887766554433"

#: GSTINs with a true check character, over a made-up PAN of the GST manuals.
GSTIN_MH = "27AAPFU0939F1ZV"
GSTIN_KA = "29AAPFU0939F1ZR"
GSTIN_97 = "97AAPFU0939F1ZO"
GSTIN_28 = "28AAPFU0939F1ZT"


def _doc(**groups: Any) -> dict[str, Any]:
    """A filled document. Each keyword replaces keys of one group."""
    doc = store.empty_doc()
    doc["company"].update(legal_name="Kite Private Limited", gstin=GSTIN_MH, pan="AAPFU0939F",
                          registered_address="1 Example Road\nPune 411001")
    doc["premises"] = [
        {"name": "Pune works", "address": "1 Example Road", "state": "MH", "gstin": GSTIN_MH},
        {"name": "Bengaluru office", "address": "2 Sample Street", "state": "KA",
         "gstin": GSTIN_KA},
    ]
    doc["payment"].update(bank_name="Example Bank", account_number=SECRET, ifsc="SBIN0001234")
    doc["defaults"].update(validity_days=30)
    for name, values in groups.items():
        if name == "premises":
            doc[name] = values
        else:
            doc[name].update(values)
    return doc


def _problems(doc: dict[str, Any]) -> dict[str, store.FieldProblem]:
    with pytest.raises(store.DetailsInvalid) as got:
        store.clean_doc(doc)
    return {p.field: p for p in got.value.problems}


# ── The rules of the fields ─────────────────────────────────────────────────


def test_an_empty_form_and_each_empty_field_are_legal() -> None:
    assert store.clean_doc(store.empty_doc()) == store.empty_doc()


def test_a_good_document_stays_as_it_is() -> None:
    assert store.clean_doc(_doc()) == _doc()


def test_a_code_with_spaces_hyphens_and_small_letters_is_cleaned() -> None:
    out = store.clean_doc(_doc(
        company={"gstin": " 27 aapfu-0939 f1zv ", "pan": "aapfu 0939 f"},
        payment={"ifsc": "sbin 0001234"}))
    assert out["company"]["gstin"] == GSTIN_MH
    assert out["company"]["pan"] == "AAPFU0939F"
    assert out["payment"]["ifsc"] == "SBIN0001234"


@pytest.mark.parametrize(("prefix", "start", "bad"), [
    ("KM-", "142", []), ("", "1", []), ("QTN/26-27/", "999999", []), ("a", "0007", []),
    # A digit at the end makes "A1" + "0002" read as "A" + "10002".
    ("A1", "1", ["numbers.prefix"]), ("KM 1-", "1", ["numbers.prefix"]),
    ("K.M", "1", ["numbers.prefix"]), ("क-", "1", ["numbers.prefix"]),
    ("K" * 11, "1", ["numbers.prefix"]), ("", "0", ["numbers.start"]),
    ("", "1000000", ["numbers.start"]), ("", "-1", ["numbers.start"]),
    ("", "1.5", ["numbers.start"]), ("", "१", ["numbers.start"]),
])
def test_the_number_series_takes_only_a_safe_start(prefix: str, start: str, bad: list[str]) -> None:
    doc = _doc(numbers={"prefix": prefix, "start": start})
    if bad:
        assert list(_problems(doc)) == bad
    else:
        assert store.clean_doc(doc)["numbers"] == {"prefix": prefix, "start": str(int(start))}


#: The web form reads the same cases (``documentDetails.test.ts``), so that a 412
#: on its own save is not "someone else changed these details".
CLEAN_CASES = json.loads(
    (_ROOT / "tests/fixtures/document_details_clean_cases.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CLEAN_CASES["fields"], ids=lambda c: c["name"])
def test_each_field_is_cleaned_as_the_web_form_reads_it(case: dict[str, str]) -> None:
    raw, want = store.empty_doc(), store.empty_doc()
    raw[case["group"]][case["field"]] = case["raw"]
    want[case["group"]][case["field"]] = case["clean"]
    assert store.clean_doc(raw) == want


def test_the_premises_are_cleaned_as_the_web_form_reads_them() -> None:
    raw = {**store.empty_doc(), "premises": CLEAN_CASES["premises"]["raw"]}
    assert store.clean_doc(raw)["premises"] == CLEAN_CASES["premises"]["clean"]


@pytest.mark.parametrize(("group", "key", "bad", "label"), [
    ("company", "gstin", "27AAPFU0939F1ZX", "GSTIN"),  # the check character is wrong
    ("company", "gstin", "29AAPFU0939F1Z", "GSTIN"),
    ("company", "gstin", "99AAPFU0939F1ZV", "GSTIN"),
    ("company", "pan", "AAPF10939F", "PAN"),
    ("company", "pan", "ABCDE1234", "PAN"),
    ("company", "pan", "AAPFU09\u0663\u0669F", "PAN"),  # Arabic digits
    ("payment", "ifsc", "SBIN1001234", "IFSC"),  # the fifth mark is a zero
    ("payment", "ifsc", "SBI00001234", "IFSC"),
    ("payment", "ifsc", "HDFC000123", "IFSC"),
])
def test_a_bad_code_names_its_field_and_never_its_value(
        group: str, key: str, bad: str, label: str) -> None:
    got = _problems(_doc(**{group: {key: bad}}))
    assert list(got) == [f"{group}.{key}"]
    problem = got[f"{group}.{key}"]
    assert problem.label == label and label in problem.message
    assert bad not in problem.message and problem.row is None


def test_a_bad_gstin_of_a_premises_names_the_row() -> None:
    doc = _doc()
    doc["premises"][1]["gstin"] = "29AAPFU0939F1ZX"
    got = _problems(doc)
    assert list(got) == ["premises.1.gstin"]
    assert got["premises.1.gstin"].row == 2


def test_each_bad_field_comes_in_one_answer() -> None:
    doc = _doc(company={"gstin": "x", "pan": "x"}, payment={"ifsc": "x"},
               defaults={"validity_days": 0, "currency": "XXX"})
    doc["premises"][0]["gstin"] = "x"
    assert set(_problems(doc)) == {
        "company.gstin", "company.pan", "payment.ifsc", "defaults.validity_days",
        "defaults.currency", "premises.0.gstin"}


def test_the_gstin_rule_is_the_one_of_the_graph(monkeypatch: pytest.MonkeyPatch) -> None:
    """No second checker. Mutation: a local pattern -> red."""
    from gateway.kb_entities import graph

    asked: list[str] = []
    monkeypatch.setattr(graph, "valid_gstin", lambda v: asked.append(v) or True)
    store.clean_doc(_doc())
    assert asked == [GSTIN_MH, GSTIN_MH, GSTIN_KA]


@pytest.mark.parametrize("state", ["KA", ""])
def test_the_state_agrees_with_the_gstin(state: str) -> None:
    doc = _doc()
    doc["premises"][0]["state"] = state
    got = _problems(doc)
    assert list(got) == ["premises.0.state"]
    assert "Maharashtra" in got["premises.0.state"].message
    assert got["premises.0.state"].row == 1


@pytest.mark.parametrize(("gstin", "state"), [
    (GSTIN_28, "AP"),   # 28 is Andhra Pradesh of before 2014
    (GSTIN_97, "GJ"),   # 97 names no state, so each state agrees
    (GSTIN_97, ""),
    ("", "GJ"),         # no GSTIN, so there is nothing to agree with
])
def test_a_state_that_agrees_is_legal(gstin: str, state: str) -> None:
    doc = _doc(premises=[{"name": "One", "address": "", "state": state, "gstin": gstin}])
    assert store.clean_doc(doc)["premises"][0]["state"] == state


def test_an_unknown_state_is_refused() -> None:
    doc = _doc(premises=[{"name": "One", "address": "", "state": "ZZ", "gstin": ""}])
    assert list(_problems(doc)) == ["premises.0.state"]


def test_a_blank_premises_goes_away() -> None:
    doc = _doc()
    doc["premises"].insert(1, {"name": " ", "address": "\n", "state": "", "gstin": ""})
    assert store.clean_doc(doc)["premises"] == _doc()["premises"]


def test_each_text_field_has_a_length() -> None:
    for group, specs in store.GROUPS.items():
        for spec in specs:
            if spec.picks or spec.name in {"gstin", "pan", "ifsc", "currency", "seller_gstin",
                                           "start"}:
                continue  # the pattern, the list of words or the GSTINs of the form bound these
            ok = store.clean_doc(_doc(**{group: {spec.name: "a" * spec.max_chars}}))
            assert len(ok[group][spec.name]) == spec.max_chars
            got = _problems(_doc(**{group: {spec.name: "a" * (spec.max_chars + 1)}}))
            assert list(got) == [f"{group}.{spec.name}"]


def test_the_number_of_premises_has_a_cap() -> None:
    one = {"name": "x", "address": "", "state": "", "gstin": ""}
    assert len(store.clean_doc(_doc(premises=[one] * store.MAX_PREMISES))["premises"]) == \
        store.MAX_PREMISES
    assert list(_problems(_doc(premises=[one] * (store.MAX_PREMISES + 1)))) == ["premises"]


def test_the_largest_legal_document_fits_the_body_cap() -> None:
    """A Hindi letter takes 3 bytes. Mutation: MAX_BODY_BYTES = 64 KiB -> red."""
    doc = store.empty_doc()
    for group, specs in store.GROUPS.items():
        for spec in specs:
            doc[group][spec.name] = "\u0905" * spec.max_chars
    row = {s.name: "\u0905" * s.max_chars for s in store.PREMISES_FIELDS}
    doc["premises"] = [row] * store.MAX_PREMISES
    size = len(json.dumps(doc, ensure_ascii=False).encode("utf-8"))
    assert 64 * 1024 < size < routes.MAX_BODY_BYTES


def test_a_validity_is_a_whole_number_of_days() -> None:
    assert store.clean_doc(_doc(defaults={"validity_days": None}))
    for bad in (0, -1, 366, 10**30):
        assert list(_problems(_doc(defaults={"validity_days": bad}))) == ["defaults.validity_days"]
    for shape in (True, "30", 30.5):
        with pytest.raises(store.DetailsShape):
            store.clean_doc(_doc(defaults={"validity_days": shape}))


def test_a_text_loses_what_a_person_cannot_see() -> None:
    """A direction override could print another account number than the screen."""
    out = store.clean_doc(_doc(
        payment={"bank_name": "A\u202eB\x00\ud800  C\u200b", "payment_terms": "\r\nOne\r\n\tTwo\x07\n"},
        company={"legal_name": "\u0915\u094d\u200d\u0937"}))
    assert out["payment"]["bank_name"] == "AB C"
    assert out["payment"]["payment_terms"] == "One\nTwo"
    assert out["company"]["legal_name"] == "\u0915\u094d\u200d\u0937"  # the joiner stays


def _without(doc: dict[str, Any], group: str, key: str | None = None) -> dict[str, Any]:
    out = copy.deepcopy(doc)
    if key is None:
        del out[group]
    else:
        del out[group][key]
    return out


@pytest.mark.parametrize("bad", [
    None, [], {}, _without(_doc(), "format"), _without(_doc(), "format", "unit"),
    _without(_doc(), "numbers"), _without(_doc(), "numbers", "start"),
    _without(_doc(), "payment"), _without(_doc(), "payment", "ifsc"),
    {**_doc(), "organization_id": OTHER_ORG}, {**_doc(), "premises": {}},
    {**_doc(), "premises": [{"name": "x"}]}, _doc(company={"legal_name": 7}),
])
def test_a_body_of_another_shape_is_refused(bad: Any) -> None:
    """A save replaces the whole document. So a body with no bank is refused, and
    it never wipes the bank."""
    with pytest.raises(store.DetailsShape):
        store.clean_doc(bad)


@pytest.mark.parametrize("value", [
    "not json", 7, [], {"premises": 7}, {"company": {"legal_name": 7}},
    {"company": {"new_field": "x"}}, {"new_group": {}}, {"premises": ["x"]},
    {"defaults": {"validity_days": "x"}}, {"defaults": 7}, {"format": {"unit": "no"}},
    {"format": {"image": "show"}}, {"tax": {"mode": "igst"}}, {"tax": {"rate": "18"}},
])
def test_a_stored_value_of_another_shape_raises(value: Any) -> None:
    row = SimpleNamespace(value=value, updated_by="a@b.c", updated_at=datetime.now(UTC))
    with pytest.raises(store.DetailsCorrupt):
        store._parse(row)


def test_a_stored_value_with_a_missing_field_reads_it_as_empty() -> None:
    row = SimpleNamespace(value={"company": {"legal_name": "Kite"}}, updated_by="a@b.c",
                          updated_at=datetime.now(UTC))
    doc = store._parse(row).doc
    assert doc["company"]["legal_name"] == "Kite" and doc["company"]["pan"] == ""
    assert doc["premises"] == [] and doc["defaults"]["validity_days"] is None


def test_a_column_shows_until_an_admin_turns_it_off() -> None:
    shown = {"layout": "standard", "hsn_sac": "show", "unit": "show", "discount": "show",
             "picture": "hide"}
    assert store.empty_doc()["format"] == shown
    row = SimpleNamespace(value={"format": {"unit": "hide"}}, updated_by="a@b.c",
                          updated_at=datetime.now(UTC))
    assert store._parse(row).doc["format"] == {**shown, "unit": "hide"}
    got = _problems(_doc(format={"unit": "no"}))
    assert [(p.field, p.label) for p in got.values()] == [("format.unit", "Unit column")]


def _sells(gstin: str, **groups: Any) -> dict[str, Any]:
    return _doc(tax={"mode": "gst", "seller_gstin": gstin}, **groups)


def test_the_gstin_that_sells_is_one_of_the_form() -> None:
    """Mutations: no check; a check of the company alone."""
    assert store.clean_doc(_doc())["tax"] == {"mode": "none", "seller_gstin": ""}
    for gstin in (GSTIN_MH, GSTIN_KA, " 29aapfu-0939 f1zr "):
        want = GSTIN_MH if gstin == GSTIN_MH else GSTIN_KA
        assert store.clean_doc(_sells(gstin))["tax"] == {"mode": "gst", "seller_gstin": want}
    for gstin, words in (("", store.PICK_SELLER), (GSTIN_28, store.SELLER_GONE), ("x", store.SELLER_GONE)):
        got = _problems(_sells(gstin))
        assert [(p.field, p.message) for p in got.values()] == [("tax.seller_gstin", words)]


def test_the_premises_that_sells_cannot_go_while_gst_is_on() -> None:
    doc = _sells(GSTIN_KA)
    doc["premises"].pop()
    assert list(_problems(doc)) == ["tax.seller_gstin"]
    # An empty GSTIN of the company is no seller.
    assert list(_problems(_sells("", company={"gstin": ""}))) == ["tax.seller_gstin"]
    doc["tax"]["mode"] = "none"
    assert store.clean_doc(doc)["tax"] == {"mode": "none", "seller_gstin": ""}


def test_the_place_that_sells_has_an_address() -> None:
    doc = _sells(GSTIN_KA)
    doc["premises"][1]["address"] = " "
    assert [(p.field, p.message) for p in _problems(doc).values()] == [
        ("tax.seller_gstin", store.SELLER_NO_ADDRESS)]
    # Two places share the GSTIN, and one has an address.
    doc["premises"].append({**doc["premises"][1], "name": "Depot", "address": "3 Depot Road"})
    assert store.clean_doc(doc)["tax"]["seller_gstin"] == GSTIN_KA


def test_a_pick_that_the_form_does_not_draw_gets_no_message() -> None:
    """GST on with a GSTIN that is too long, then off again. Mutation: the length rule."""
    out = store.clean_doc(_doc(tax={"mode": "none", "seller_gstin": GSTIN_MH + "2"}))
    assert out["tax"] == {"mode": "none", "seller_gstin": ""}
    assert [p.message for p in _problems(_sells(GSTIN_MH + "2")).values()] == [store.SELLER_GONE]


def test_a_document_never_names_another_seller() -> None:
    """A row that somebody changed by hand. The form still opens, so an admin repairs it."""
    row = _sells(GSTIN_28)
    assert asyncio.run(store.read_details(FakeDB(row))).doc["tax"]["seller_gstin"] == GSTIN_28
    with pytest.raises(store.DetailsCorrupt):
        asyncio.run(store.printable_details(FakeDB(row)))


def test_the_row_holds_the_tax_only_while_gst_is_on(api: Any) -> None:
    first = _put(api, _doc())
    assert "tax" not in api.db.row.value
    on = _put(api, _sells(GSTIN_KA), first.json()["updated_at"])
    assert api.db.row.value["tax"] == {"mode": "gst", "seller_gstin": GSTIN_KA}
    assert "format" not in api.db.row.value
    event = api.audits[-1]
    assert event.payload["fields"] == ["tax.mode", "tax.seller_gstin"]
    assert GSTIN_KA not in repr(event)
    assert _put(api, _doc(), on.json()["updated_at"]).json()["changed"]
    assert "tax" not in api.db.row.value


def test_the_row_holds_the_columns_only_when_one_is_off(api: Any) -> None:
    """A process before OI-6b-1 refuses the group, so a rollback must not meet it.
    Mutation: write each group always."""
    first = _put(api, _doc())
    assert "format" not in api.db.row.value and first.json()["details"]["format"]["unit"] == "show"
    off = _put(api, _doc(format={"unit": "hide"}), first.json()["updated_at"])
    assert api.db.row.value["format"] == {"hsn_sac": "show", "unit": "hide", "discount": "show"}
    assert api.audits[-1].payload["fields"] == ["format.unit"]
    assert api.client.get(PATH).json()["details"]["format"]["unit"] == "hide"
    back = _put(api, _doc(), off.json()["updated_at"])
    assert back.json()["changed"] and "format" not in api.db.row.value


def test_the_row_holds_the_pictures_only_while_they_are_on(api: Any) -> None:
    """A process before OI-6b-5b refuses the field. Mutation: write the usual one too."""
    first = _put(api, _doc(format={"picture": "show"}))
    assert first.status_code == 200 and api.db.row.value["format"]["picture"] == "show"
    off = _put(api, _doc(format={"unit": "hide"}), first.json()["updated_at"])
    assert off.status_code == 200 and "picture" not in api.db.row.value["format"]
    assert api.client.get(PATH).json()["details"]["format"]["picture"] == "hide"


def test_the_row_holds_the_layout_only_when_it_is_not_the_usual_one(api: Any) -> None:
    """A process before OI-6b-2 refuses the field. Mutation: write the usual one too."""
    first = _put(api, _doc(format={"layout": "compact"}))
    assert first.status_code == 200 and api.db.row.value["format"]["layout"] == "compact"
    assert api.client.get(PATH).json()["details"]["format"]["layout"] == "compact"
    back = _put(api, _doc(format={"unit": "hide"}), first.json()["updated_at"])
    assert back.json()["changed"] and "layout" not in api.db.row.value["format"]
    assert api.client.get(PATH).json()["details"]["format"]["layout"] == "standard"
    assert [(p.field, p.label) for p in _problems(_doc(format={"layout": "tall"})).values()] == [
        ("format.layout", "Layout of a quote")]
    assert _put(api, _doc(format={"layout": "tall"}), back.json()["updated_at"]).status_code == 422


def test_the_changed_fields_are_names_only() -> None:
    old, new = _doc(), _doc(payment={"account_number": "1", "ifsc": ""})
    new["premises"].pop()
    names = store.changed_fields(old, new)
    assert names == ("payment.account_number", "payment.ifsc", "premises.2.name",
                     "premises.2.address", "premises.2.state", "premises.2.gstin")
    assert store.changed_fields(old, old) == ()


def test_the_classes_hide_the_document_from_a_log() -> None:
    details = store.Details(doc=_doc())
    saved = store.Saved(details, (), True)
    assert SECRET not in repr(details) + repr(saved) + repr(store.DetailsStale(details))


def test_the_choices_hold_each_state_with_its_digits() -> None:
    choices = store.form_choices()
    assert {s["code"]: s["name"] for s in choices["states"]} == STATE_NAME
    assert {d: s["code"] for s in choices["states"] for d in s["gstin"]} == GSTIN_STATES
    assert choices["currencies"][0] == "INR"


# ── The routes ──────────────────────────────────────────────────────────────

_CLOCK = itertools.count(1)


def _now() -> datetime:
    return datetime(2026, 12, 1, tzinfo=UTC) + timedelta(seconds=next(_CLOCK))


class FakeDB:
    """One org's row. *fail* names the statement that raises, with the bound
    JSON in its text, as a SQLAlchemy error has it."""

    def __init__(self, value: Any = None, fail: str = "") -> None:
        self.row = None if value is None else self._new(value, "seed@oi6.test")
        self.fail = fail
        self.writes = 0

    @staticmethod
    def _new(value: Any, by: str) -> Any:
        return SimpleNamespace(value=copy.deepcopy(value), updated_by=by, updated_at=_now())

    async def execute(self, stmt: Any, params: dict[str, Any]) -> Any:
        sql = str(stmt)
        assert params["key"] == "document_details"
        verb = sql.split()[0]
        if self.fail == verb:
            raise RuntimeError(f"[SQL: {sql}] [parameters: {params} {SECRET}]")
        first = self.row
        if verb == "INSERT":
            first = None
            if self.row is None:
                first = self.row = self._new(json.loads(params["value"]), params["by"])
                self.writes += 1
        if verb == "UPDATE":
            first = self.row = self._new(json.loads(params["value"]), params["by"])
            self.writes += 1
        return SimpleNamespace(first=lambda: first)


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> Any:
    """The real router over one fake row, with the flag on for :data:`ORG`."""
    box = SimpleNamespace(db=FakeDB(), org=ORG, grants=["admin:settings:manage"], audits=[],
                          sessions=0)
    monkeypatch.setattr(get_settings(), "org_document_details_orgs", ORG, raising=False)

    @contextlib.asynccontextmanager
    async def _session() -> Any:
        box.sessions += 1
        yield box.db

    monkeypatch.setattr(routes, "_tenant_session", _session)
    monkeypatch.setattr(routes, "record", box.audits.append)
    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email=ADMIN, role=UserRole.EMPLOYEE, organization_id=box.org,
        access=build_access(box.grants))
    box.client = TestClient(app, raise_server_exceptions=False)
    return box


_OF_THE_SESSION = object()


def _put(api: Any, doc: Any, token: str | None = None, form: Any = _OF_THE_SESSION) -> Any:
    """*form* is the organization that the page read. None sends no header."""
    headers = {"content-type": "application/json"}
    if form is _OF_THE_SESSION:
        form = api.org or ""
    if form is not None:
        headers[routes.EXPECTED_ORG] = form
    if token is not None:
        headers["If-Match"] = token
    content = doc if isinstance(doc, bytes) else json.dumps(doc)
    return api.client.put(PATH, content=content, headers=headers)


def test_get_answers_an_empty_form_and_the_choices(api: Any) -> None:
    body = api.client.get(PATH).json()
    assert body["details"] == store.empty_doc()
    assert body["updated_at"] is None and len(body["choices"]["states"]) == 36


def test_two_premises_keep_their_own_address_and_gstin(api: Any) -> None:
    first = _put(api, _doc())
    assert first.status_code == 200, first.text
    again = api.client.get(PATH).json()
    assert again["details"] == _doc() == first.json()["details"]
    assert again["updated_by"] == ADMIN and again["updated_at"] == first.json()["updated_at"]
    assert [(p["address"], p["gstin"]) for p in again["details"]["premises"]] == [
        ("1 Example Road", GSTIN_MH), ("2 Sample Street", GSTIN_KA)]


@pytest.mark.parametrize("grants", [[], ["admin:members:read", "admin:access:manage"]])
def test_a_member_without_the_right_gets_403(api: Any, grants: list[str]) -> None:
    api.grants = grants
    api.db = FakeDB(_doc())
    for answer in (api.client.get(PATH), _put(api, _doc())):
        assert answer.status_code == 403
        assert SECRET not in answer.text
    assert api.sessions == 0 and api.db.writes == 0


@pytest.mark.parametrize("org", [OTHER_ORG, "", None])
def test_an_org_off_the_flag_gets_404_before_the_403(api: Any, org: str | None) -> None:
    api.org = org
    for grants in (["admin:settings:manage"], []):
        api.grants = grants
        # A body that is not JSON gets 404 too, so the body is read after the flag.
        assert api.client.get(PATH).status_code == _put(api, b"{").status_code == 404
    assert api.sessions == 0


@pytest.mark.parametrize(("value", "on"), [
    ("", False), (ORG, True), (f" {OTHER_ORG} , {ORG.upper()} ", True), ("*", True),
    (OTHER_ORG, False)])
def test_the_flag_lists_organizations(monkeypatch: pytest.MonkeyPatch, value: str,
                                      on: bool) -> None:
    monkeypatch.setattr(get_settings(), "org_document_details_orgs", value, raising=False)
    assert store.details_allowed(ORG) is on
    assert store.details_allowed(None) is False and store.details_allowed("") is False


def test_get_names_the_org_of_the_session(api: Any) -> None:
    assert api.client.get(PATH).json()["organization_id"] == ORG


@pytest.mark.parametrize("form", [None, "", "  ", "x", OTHER_ORG, f"{ORG},{OTHER_ORG}"])
def test_a_form_of_another_org_is_409_and_writes_nothing(api: Any, form: str | None) -> None:
    """The organization gate of a save (task 7249). Mutations: drop the gate, or
    accept a missing header -> red."""
    api.db = FakeDB(_doc())
    token = api.client.get(PATH).json()["updated_at"]
    api.sessions = 0
    # A body that is not JSON gets 409 too, so no body is read.
    for body in (_doc(payment={"bank_name": "New"}), b"{"):
        answer = _put(api, body, token, form=form)
        assert answer.status_code == 409, answer.text
        assert answer.json() == {"detail": {
            "code": "other_organization", "message": routes.OTHER_ORG_TEXT}}
    assert api.sessions == 0 and api.db.writes == 0 and api.audits == []


def test_the_form_header_never_chooses_the_org(api: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """R5: the flag, the right and the audit line all read the session. A header that
    names an org with the flag on opens nothing for a session of another org."""
    api.org = OTHER_ORG
    assert _put(api, _doc(), form=ORG).status_code == 404
    monkeypatch.setattr(get_settings(), "org_document_details_orgs", "*", raising=False)
    assert _put(api, _doc(), form=ORG).status_code == 409
    assert _put(api, _doc(), form=f" {OTHER_ORG.upper()} ").status_code == 200
    assert [e.organization_id for e in api.audits] == [OTHER_ORG]
    api.grants = []
    assert _put(api, _doc(), form=ORG).status_code == 403


def test_a_bad_field_is_422_with_its_path_and_its_row(api: Any) -> None:
    doc = _doc(payment={"ifsc": "WRONG"})
    doc["premises"][1]["gstin"] = "29WRONG"
    answer = _put(api, doc)
    assert answer.status_code == 422
    detail = answer.json()["detail"]
    assert detail["code"] == "bad_fields"
    assert [(e["field"], e.get("row")) for e in detail["errors"]] == [
        ("payment.ifsc", None), ("premises.1.gstin", 2)]
    for value in ("WRONG", SECRET):
        assert value not in answer.text
    assert api.sessions == 0


@pytest.mark.parametrize("body", [b"", b"{", b"[" * 5000, b"\xff", b"{}", b'"x"'])
def test_a_body_of_another_shape_is_422(api: Any, body: bytes) -> None:
    answer = _put(api, body)
    assert answer.status_code == 422 and answer.json()["detail"]["code"] == "bad_body"
    assert api.sessions == 0


def test_a_body_over_the_cap_is_413(api: Any) -> None:
    assert _put(api, b" " * (routes.MAX_BODY_BYTES + 1)).status_code == 413
    assert api.sessions == 0


def test_a_save_with_the_token_of_the_read_writes(api: Any) -> None:
    api.db = FakeDB(_doc())
    token = api.client.get(PATH).json()["updated_at"]
    answer = _put(api, _doc(payment={"bank_name": "New Bank"}), token)
    assert answer.status_code == 200 and answer.json()["changed"] is True
    assert api.db.row.value["payment"]["bank_name"] == "New Bank"


def test_a_stale_token_is_412_and_writes_nothing(api: Any) -> None:
    api.db = FakeDB(_doc())
    token = api.client.get(PATH).json()["updated_at"]
    assert _put(api, _doc(payment={"bank_name": "First"}), token).status_code == 200
    answer = _put(api, _doc(payment={"bank_name": "Second"}), token)
    assert answer.status_code == 412
    detail = answer.json()["detail"]
    assert detail["code"] == "precondition_failed"
    assert detail["current"]["details"]["payment"]["bank_name"] == "First"
    assert api.db.row.value["payment"]["bank_name"] == "First"
    assert api.db.writes == 1 and len(api.audits) == 1


def test_a_save_with_no_token_over_saved_details_is_412(api: Any) -> None:
    """Two admins open the empty form. The second one must not write over the
    first. Mutation: skip the check when no header comes -> red."""
    assert _put(api, _doc()).status_code == 200
    assert _put(api, _doc(payment={"bank_name": "Second"})).status_code == 412
    assert api.db.row.value["payment"]["bank_name"] == "Example Bank"


def test_a_token_with_no_row_is_412(api: Any) -> None:
    assert _put(api, _doc(), "2026-12-01T00:00:00+00:00").status_code == 412
    assert api.db.row is None


def test_a_token_that_is_no_time_is_400(api: Any) -> None:
    for token in ("x", "2026-12-01T00:00:00"):
        assert _put(api, _doc(), token).status_code == 400
    assert api.sessions == 0


def test_one_write_makes_one_audit_event_with_names_only(api: Any) -> None:
    token = _put(api, _doc()).json()["updated_at"]
    token = _put(api, _doc(payment={"account_number": SECRET + "1"}), token).json()["updated_at"]
    assert _put(api, _doc(payment={"account_number": SECRET + "1"}), token).json()["changed"] is False
    assert [e.payload for e in api.audits][1] == {"by": ADMIN,
                                                 "fields": ["payment.account_number"]}
    assert len(api.audits) == 2  # the save with no change writes no event
    for event in api.audits:
        assert event.organization_id == ORG and event.actor == f"user:{ADMIN}"
        for value in (SECRET, GSTIN_MH, "SBIN0001234", "Kite", "Example"):
            assert value not in repr(event)


@pytest.mark.parametrize(("verb", "code"), [
    ("SELECT", "details_unreadable"), ("INSERT", "details_not_saved"),
    ("UPDATE", "details_not_saved")])
def test_a_fault_is_503_and_no_line_holds_a_value(api: Any, verb: str, code: str,
                                                  caplog: pytest.LogCaptureFixture) -> None:
    """The text of the fault holds the account number. Mutation: log
    ``str(exc)``, or put it in the answer -> red."""
    api.db = FakeDB(None if verb == "INSERT" else _doc(), fail=verb)
    token = None if api.db.row is None else api.db.row.updated_at.isoformat()
    with structlog.testing.capture_logs() as lines:
        answer = api.client.get(PATH) if verb == "SELECT" else _put(
            api, _doc(payment={"bank_name": "New"}), token)
    assert answer.status_code == 503 and answer.json()["detail"]["code"] == code
    assert "details" not in answer.json()
    assert [line["error"] for line in lines] == ["RuntimeError"]
    assert SECRET not in answer.text + repr(lines) + caplog.text
    assert api.audits == []


def test_a_corrupt_row_is_503_and_no_save_replaces_it(api: Any) -> None:
    api.db = FakeDB({"payment": 7})
    assert api.client.get(PATH).status_code == 503
    assert _put(api, _doc(), api.db.row.updated_at.isoformat()).status_code == 503
    assert api.db.writes == 0


def test_the_gateway_mounts_both_routes() -> None:
    """The mount is in a try, so a broken import looks like "flag off". A request
    with no identity gets 401 from a route and 404 from a path with no route."""
    from gateway.main import app

    client = TestClient(app, raise_server_exceptions=False)
    assert client.get(PATH).status_code == 401
    assert client.put(PATH, content=b"{}").status_code == 401
    assert client.get(PATH + "-none").status_code == 404


# ── What a document prints ──────────────────────────────────────────────────


def test_the_printable_details_name_each_state_and_raise_on_a_fault() -> None:
    out = asyncio.run(store.printable_details(FakeDB(_doc())))
    assert [(p["address"], p["gstin"], p["state_name"]) for p in out["premises"]] == [
        ("1 Example Road", GSTIN_MH, "Maharashtra"), ("2 Sample Street", GSTIN_KA, "Karnataka")]
    assert out["payment"]["account_number"] == SECRET
    assert "updated_by" not in out
    with pytest.raises(RuntimeError):
        asyncio.run(store.printable_details(FakeDB(_doc(), fail="SELECT")))


# ── The one owner of the key ────────────────────────────────────────────────


def _python_files() -> list[Path]:
    return [p for top in ("apps", "packages") for p in (_ROOT / top).rglob("*.py")
            if ".venv" not in p.parts and "node_modules" not in p.parts]


def naming_the_key(sources: dict[str, str]) -> list[str]:
    """Each file with a string constant that is the key, or holds it in quotes."""
    out = []
    for name, src in sources.items():
        if store.SETTING_KEY not in src:
            continue
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and (
                    node.value == store.SETTING_KEY or f"'{store.SETTING_KEY}'" in node.value):
                out.append(name)
                break
    return sorted(out)


def test_only_the_store_names_the_key() -> None:
    sources = {p.relative_to(_ROOT).as_posix(): p.read_text(encoding="utf-8")
               for p in _python_files()}
    assert naming_the_key(sources) == ["apps/services/gateway/gateway/document_details.py"]
    assert store.SETTING_KEY == "document_details"


def test_a_second_owner_of_the_key_fails_the_scan() -> None:
    assert naming_the_key({
        "a.py": "K = 'document_details'\n",
        "b.py": "Q = \"SELECT value FROM org_settings WHERE key = 'document_details'\"\n",
        "c.py": "from gateway import document_details\n"}) == ["a.py", "b.py"]


def test_the_store_never_reads_through_the_default_on_fault_seam() -> None:
    src = Path(store.__file__).read_text(encoding="utf-8")
    names = {getattr(n, "id", getattr(n, "attr", None)) for n in ast.walk(ast.parse(src))}
    assert not names & {"load_org_setting", "save_org_setting"}


def test_each_statement_names_the_bound_org() -> None:
    sqls = {n: v for n, v in vars(store).items() if n.endswith("_SQL")}
    assert set(sqls) == {"_READ_SQL", "_LOCK_SQL", "_INSERT_SQL", "_UPDATE_SQL"}
    assert "app.tenant_id" in store._BOUND_ORG
    for name, sql in sqls.items():
        want = f"VALUES ({store._BOUND_ORG}, :key" if name == "_INSERT_SQL" else \
            f"WHERE organization_id = {store._BOUND_ORG} AND key = :key"
        assert want in sql, name


# ── The usual validity, for a new quote (CRX 10g-2) ─────────────────────────


class SavepointDB(FakeDB):
    """:class:`FakeDB` with the savepoint that the read opens."""

    def begin_nested(self) -> Any:
        return contextlib.nullcontext()


@pytest.mark.parametrize("stored,expected", [
    ({"defaults": {"validity_days": 30}}, 30), ({"defaults": {"validity_days": 1}}, 1),
    ({"defaults": {"validity_days": store.MAX_VALIDITY_DAYS + 1}}, None),
    ({"defaults": {"validity_days": 0}}, None), ({"defaults": {"validity_days": None}}, None), (None, None),
])
async def test_the_usual_validity_is_one_number(stored: Any, expected: int | None) -> None:
    doc = None if stored is None else _doc(**stored)
    assert await store.usual_validity_days(SavepointDB(doc)) == expected


@pytest.mark.parametrize("db", [
    SavepointDB(_doc(), fail="SELECT"), SavepointDB({"company": SECRET}), SavepointDB(SECRET),
])
async def test_a_fault_of_the_details_gives_no_validity_and_leaks_nothing(
        db: Any, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture) -> None:
    assert await store.usual_validity_days(db) is None
    out = capsys.readouterr()
    assert SECRET not in out.out + out.err + caplog.text
