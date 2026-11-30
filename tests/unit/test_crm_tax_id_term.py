"""WS-SEM SEM-22 — the identifier term ``tax_id``, hermetic (task 4247).

Spec: ``project-docs/specs/semantic_model.md`` §10.2, the SEM-22 row.

An admin certifies one text field of the CRM companies as the tax id, in the
store of the money terms (``term_answers`` of ``zoho:questions``). These
tests need no database:

* The candidates: text fields only, ranked by the words of a tax id. A
  money field and a pick list are never one, and a field with a hint word
  only in the middle of a word is no hit.
* The one rule of a certified key (``terms.certified_tax_id``): no answer,
  a gone field and a field that is no longer text give None.
* The question: dark with no fields, open with a choice, answered with a
  certified key, and a dismissal that holds until the fields change.
* The answers: an option and "None of these" are legal for the tax id, and
  a money term keeps its rule.
* The write: one entry under the one id, so a second answer replaces the
  first. "None of these" removes the answer and dismisses the question.
* The gates: the flag off gives no question and a read with no SQL. The
  answer route keeps the admin guard of the money terms.

``test_crm_tax_id_term_r8.py`` proves the SQL, the route and the tenancy on a
real Postgres. Mutation: let ``identifier_fields`` take ``currency`` and
``test_a_money_field_is_never_a_tax_id`` fails. Drop the ``tax_id_on`` check
of ``certified_tax_id_field`` and ``test_the_read_is_dark_and_sends_no_sql``
fails.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from typing import Any

import pytest
from gateway.crm_sync import catalogue as cat
from gateway.crm_sync import questions as qs
from gateway.crm_sync import terms

ORG = "11111111-1111-1111-1111-111111111111"


def _f(key: str, kind: str = "text", label: str | None = None) -> cat.Field:
    return cat.Field(key, label or key.replace("_", " "), kind)


COMPANY_FIELDS = (
    _f("Region"),
    _f("GSTIN_No", label="GSTIN No"),
    _f("GST_Amount", "currency"),
    _f("PAN", label="PAN"),
    _f("Company_Type", "select"),
    _f("Notes", "textarea"),
)

ACCOUNTS = cat.Source(module="Accounts", entity="organizations", kind="entity",
                      label="Accounts", records=40)


def _inputs(identifiers: Any = COMPANY_FIELDS, answers: dict[str, str] | None = None,
            dismissed: dict[str, str | None] | None = None) -> qs.Inputs:
    return qs.Inputs(entries=(), sources={"Accounts": ACCOUNTS},
                     term_answers=answers or {}, dismissed=dismissed or {},
                     identifiers=tuple(identifiers))


# ── The candidates ──────────────────────────────────────────────────────────


def test_only_text_fields_can_hold_an_identifier() -> None:
    keys = [c.key for c in terms.identifier_fields(COMPANY_FIELDS)]
    assert keys == ["Region", "GSTIN_No", "PAN"]


def test_a_money_field_is_never_a_tax_id() -> None:
    """A currency field named for GST is a money field, never a candidate."""
    cands = [c.key for c in terms.tax_id_candidates(COMPANY_FIELDS)]
    assert cands == ["GSTIN_No", "PAN"]
    assert "GST_Amount" not in cands


def test_the_money_candidates_never_give_a_text_field() -> None:
    """The money term rule stays: ``candidates`` takes money fields only."""
    assert all(c.key != "GSTIN_No" for c in terms.candidates(COMPANY_FIELDS, None, "gstin"))


def test_a_hint_must_be_a_whole_word() -> None:
    fields = (_f("Company_Pantry"), _f("Taxonomy"), _f("VAT_Number"), _f("Tin"))
    assert [c.key for c in terms.tax_id_candidates(fields)] == ["VAT_Number", "Tin"]


def test_the_choices_stop_at_three() -> None:
    fields = tuple(_f(f"GST_{i}") for i in range(5))
    assert len(terms.tax_id_candidates(fields)) == terms.MAX_CANDIDATES


def test_a_key_word_and_a_sum_are_no_field() -> None:
    fields = (_f("@gst"), _f("GST_A+GST_B"), _f("GST"))
    assert [c.key for c in terms.identifier_fields(fields)] == ["GST"]


# ── The one rule of a certified key ─────────────────────────────────────────


def test_an_uncertified_field_gives_no_key() -> None:
    assert terms.certified_tax_id({}, COMPANY_FIELDS) is None
    assert terms.certified_tax_id(None, COMPANY_FIELDS) is None


def test_a_certified_field_gives_its_key() -> None:
    answers = {terms.TAX_ID_QUESTION: "GSTIN_No"}
    assert terms.certified_tax_id(answers, COMPANY_FIELDS) == "GSTIN_No"


def test_any_text_field_can_be_certified() -> None:
    """The hints only rank. The admin decides."""
    answers = {terms.TAX_ID_QUESTION: "Region"}
    assert terms.certified_tax_id(answers, COMPANY_FIELDS) == "Region"


def test_a_gone_or_changed_field_gives_no_key() -> None:
    answers = {terms.TAX_ID_QUESTION: "GSTIN_No"}
    gone = tuple(f for f in COMPANY_FIELDS if f.key != "GSTIN_No")
    assert terms.certified_tax_id(answers, gone) is None
    changed = tuple(replace(f, type="number") if f.key == "GSTIN_No" else f
                    for f in COMPANY_FIELDS)
    assert terms.certified_tax_id(answers, changed) is None
    renamed = tuple(replace(f, key="GSTIN") if f.key == "GSTIN_No" else f
                    for f in COMPANY_FIELDS)
    assert terms.certified_tax_id(answers, renamed) is None


def test_a_money_term_answer_is_no_tax_id() -> None:
    answers = {terms.term_id("Accounts", "gstin no"): "GSTIN_No"}
    assert terms.certified_tax_id(answers, COMPANY_FIELDS) is None


def test_the_id_is_no_id_of_a_money_term() -> None:
    """A Zoho API name never starts with ``@``, so no module term meets it."""
    assert terms.TAX_ID_QUESTION.startswith(terms.TERM_PREFIX + "@")
    assert terms.term_answer({terms.TAX_ID_QUESTION: "GSTIN_No"}, "Accounts",
                             "tax id") is None


# ── The question ────────────────────────────────────────────────────────────


def test_no_fields_give_no_question() -> None:
    """The route reads no field while the flag is off, so it asks nothing."""
    assert qs.tax_id_question(_inputs(())) is None
    assert all(q.id != terms.TAX_ID_QUESTION for q in qs.build(_inputs(())))


def test_an_open_question_offers_the_hinted_fields_first() -> None:
    q = qs.tax_id_question(_inputs())
    assert q is not None
    assert (q.id, q.kind, q.money, q.none, q.other) == (
        terms.TAX_ID_QUESTION, qs.KIND_TERM, False, True, True)
    assert [c.value for c in q.choices] == ["GSTIN_No", "PAN"]
    assert q.choices[0].best
    assert [c.value for c in q.options] == ["Region", "GSTIN_No", "PAN"]
    assert q.label == "Accounts" and q.reason == qs.REASON_OPEN
    assert q.id in {x.id for x in qs.build(_inputs())}


def test_no_hinted_field_opens_no_question() -> None:
    assert qs.tax_id_question(_inputs((_f("Region"),))) is None


def test_a_certified_field_answers_the_question() -> None:
    inputs = _inputs(answers={terms.TAX_ID_QUESTION: "Region"})
    assert qs.tax_id_question(inputs) is None
    q = qs.tax_id_question(inputs, answered=True)
    assert q is not None and q.current == "Region" and q.by == "admin"
    assert q.id in {x.id for x in qs.answered(inputs)}


def test_an_answer_of_a_gone_field_opens_the_question_again() -> None:
    inputs = _inputs(answers={terms.TAX_ID_QUESTION: "Old_GST"})
    assert qs.tax_id_question(inputs, answered=True) is None
    assert qs.tax_id_question(inputs) is not None


def test_a_dismissal_holds_until_the_fields_change() -> None:
    q = qs.tax_id_question(_inputs())
    assert q is not None
    dismissed = {q.id: q.hash}
    assert q.id not in {x.id for x in qs.build(_inputs(dismissed=dismissed))}
    more = (*COMPANY_FIELDS, _f("VAT_No"))
    assert q.id in {x.id for x in qs.build(_inputs(more, dismissed=dismissed))}


def test_the_tax_id_ranks_after_the_money_questions() -> None:
    q = qs.tax_id_question(_inputs())
    assert q is not None and qs._tier(q) == 3


def test_the_card_asks_for_the_tax_id_and_reads_no_total() -> None:
    q = qs.tax_id_question(_inputs())
    assert q is not None
    assert qs.ask_sentence(q) == "Which field of Accounts holds the tax id of each company?"
    assert "measure" not in qs.override_of(q, "PAN", {})


# ── The answers ─────────────────────────────────────────────────────────────


def test_an_option_and_none_of_these_answer_the_tax_id() -> None:
    q = qs.tax_id_question(_inputs())
    assert q is not None
    assert qs.answer_problem(q, "Region") is None
    assert qs.answer_problem(q, "GSTIN_No") is None
    assert qs.answer_problem(q, None) is None
    assert qs.answer_problem(q, "GST_Amount") == "bad_answer"
    assert qs.answer_problem(q, "Notes") == "bad_answer"
    assert qs.answer_problem(q, ["PAN", "Region"]) == "bad_answer"
    assert qs.chat_choice(q, "Region") == (True, "Region")
    assert qs.chat_choice(q, qs.NONE_KEY) == (True, None)


def test_a_money_term_keeps_its_rule() -> None:
    q = qs.Question(id="term:Invoices:fee", kind=qs.KIND_TERM, label="Invoices",
                    reason=qs.REASON_OPEN, records=1, money=True, why="",
                    choices=(qs.Choice("A", "A"), qs.Choice("B", "B")))
    assert qs.answer_problem(q, None) == "bad_answer"
    assert qs.answer_problem(q, "C") == "bad_answer"
    assert qs.answer_problem(q, "A") is None
    assert qs._tier(q) == 1


# ── The write ───────────────────────────────────────────────────────────────


class _Runs:
    """The cursor seam of ``crm_sync/runs.py``, recorded."""

    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []

    async def lock_cursor(self, db: Any, org: str, module: str) -> dict:
        self.calls.append(("lock", org, module))
        return {}

    async def merge_cursor_entry(self, db: Any, org: str, module: str, bucket: str,
                                 key: str, entry: Any) -> None:
        self.calls.append(("merge", org, module, bucket, key, entry))

    async def drop_cursor_entry(self, db: Any, org: str, module: str, bucket: str,
                                key: str) -> bool:
        self.calls.append(("drop", org, module, bucket, key))
        return True


@pytest.fixture
def runs(monkeypatch) -> _Runs:
    from gateway.crm_sync import runs as real

    fake = _Runs()
    for name in ("lock_cursor", "merge_cursor_entry", "drop_cursor_entry"):
        monkeypatch.setattr(real, name, getattr(fake, name))
    return fake


def test_a_certification_is_one_entry_under_the_one_id(runs) -> None:
    from gateway.routes.crm.questions import write_term_answer

    q = qs.tax_id_question(_inputs())
    assert q is not None
    out = asyncio.run(write_term_answer(None, ORG, q, "Region"))
    assert ("merge", ORG, qs.QUESTIONS_ROW, terms.TERM_ANSWERS_BUCKET, terms.TAX_ID_QUESTION,
            {"field": "Region"}) in runs.calls
    assert out.line == "Region in Accounts is now the tax id, for everyone."


def test_none_of_these_removes_the_answer_and_dismisses(runs) -> None:
    from gateway.routes.crm.questions import write_term_answer

    q = qs.tax_id_question(_inputs(answers={terms.TAX_ID_QUESTION: "PAN"}), answered=True)
    assert q is not None
    asyncio.run(write_term_answer(None, ORG, q, None))
    assert ("drop", ORG, qs.QUESTIONS_ROW, terms.TERM_ANSWERS_BUCKET,
            terms.TAX_ID_QUESTION) in runs.calls
    assert ("merge", ORG, qs.QUESTIONS_ROW, "dismissed", terms.TAX_ID_QUESTION,
            {"schema": q.hash}) in runs.calls
    assert not any(c[0] == "merge" and c[3] == terms.TERM_ANSWERS_BUCKET for c in runs.calls)


def test_a_value_outside_the_question_writes_nothing(runs) -> None:
    from fastapi import HTTPException
    from gateway.routes.crm.questions import write_term_answer

    q = qs.tax_id_question(_inputs())
    assert q is not None
    with pytest.raises(HTTPException) as caught:
        asyncio.run(write_term_answer(None, ORG, q, "GST_Amount"))
    assert caught.value.status_code == 422
    assert runs.calls == []


# ── The gates ───────────────────────────────────────────────────────────────


def _flags(monkeypatch, *, tax: str, questions: str = "*") -> None:
    from acb_common import get_settings

    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    settings = get_settings()
    for name, value in {"crm_catalogue_orgs": "*", "crm_questions_orgs": questions,
                        "crm_tax_id_term_orgs": tax}.items():
        monkeypatch.setattr(settings, name, value, raising=False)


def test_the_flag_is_off_by_default_and_needs_the_questions(monkeypatch) -> None:
    from gateway.routes.crm.flags import tax_id_term_allowed
    from gateway.routes.crm.questions import tax_id_on

    _flags(monkeypatch, tax="")
    assert not tax_id_term_allowed(ORG) and not tax_id_on(ORG)
    _flags(monkeypatch, tax=ORG.upper())
    assert tax_id_term_allowed(ORG) and tax_id_on(ORG)
    assert not tax_id_on(None)
    _flags(monkeypatch, tax="*", questions="")
    assert tax_id_term_allowed(ORG) and not tax_id_on(ORG)


class _NoSql:
    async def execute(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the read is dark: it sends no SQL")


def test_the_read_is_dark_and_sends_no_sql(monkeypatch) -> None:
    from gateway.routes.crm.questions import certified_tax_id_field

    _flags(monkeypatch, tax="")
    assert asyncio.run(certified_tax_id_field(_NoSql(), ORG)) is None


def test_the_answer_route_keeps_the_admin_guard() -> None:
    """Only an admin certifies: ``/answer`` carries the guards of the money
    terms, and ``/reply`` decides the admin branch by the same permission."""
    import inspect

    from gateway.routes.crm import questions as routes
    from gateway.routes.crm.access import ADMIN_PERMISSION
    from gateway.routes.crm.field_rules import _GUARDS

    route = next(r for r in routes.router.routes
                 if getattr(r, "path", "").endswith("/questions/{question_id}/answer"))
    held = [d.dependency for d in route.dependencies]
    assert all(g.dependency in held for g in _GUARDS)
    assert "admin = user.has_permission(ADMIN_PERMISSION)" in inspect.getsource(routes.reply_as)
    assert ADMIN_PERMISSION == "admin:access:manage"
