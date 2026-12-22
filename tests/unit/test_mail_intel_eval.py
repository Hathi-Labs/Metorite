"""MIQ-1 (task 5654): the mail fixture loads, and the scorer is deterministic.

Pure: no database and no model. Spec: ``mail_intelligence.md`` §7, R-MIQ-1, R-MIQ-7.
"""
from __future__ import annotations

from evals.search_company import mail_intel as mi


def test_the_fixture_is_whole_and_made_up() -> None:
    fx = mi.build()
    assert mi.problems(fx) == []
    assert (len(fx.mails), len(fx.files), len(fx.counterparts), len(fx.questions)) == (
        400, 120, 20, 40)
    assert all(m.recipient.endswith(".example") and m.sender.endswith(".example")
               for m in fx.mails)


def test_one_seed_gives_one_set() -> None:
    assert mi.build().digest() == mi.build().digest()
    assert mi.build(1).digest() != mi.build(2).digest()


def test_a_reply_without_in_reply_to_and_a_scan_exist() -> None:
    fx = mi.build()
    assert any(m.subject.startswith("Re:") and m.in_reply_to is None for m in fx.mails)
    assert any(f.scan for f in fx.files)
    ids = {m.key for m in fx.mails}
    assert all(m.in_reply_to in ids for m in fx.mails if m.in_reply_to)


def _perfect(fx: mi.Fixture) -> dict[str, mi.Answer]:
    out: dict[str, mi.Answer] = {}
    for q in fx.questions:
        out[q.id] = mi.Answer(
            mails=q.gold_mails, files=(q.gold_file,) if q.gold_file else (),
            number=q.number if q.number >= 0 else None, text=" ".join(q.checklist),
            tokens=100, millis=10)
    return out


def test_the_scorer_is_deterministic_and_a_perfect_reader_scores_one() -> None:
    fx = mi.build()
    a = mi.score(fx, _perfect(fx))
    assert a == mi.score(mi.build(), _perfect(mi.build()))
    assert mi.report(a) == mi.report(mi.score(fx, _perfect(fx)))
    assert all(v == 1.0 for v in a.per_class.values()), a.per_class
    assert (a.citation, a.followup_precision, a.followup_recall) == (1.0, 1.0, 1.0)


def test_an_empty_reader_scores_only_the_honest_zero() -> None:
    fx = mi.build()
    s = mi.score(fx, {})
    assert s.per_class["zero"] == 1.0
    assert all(s.per_class[c] == 0.0 for c in ("meaning", "file", "count", "followup"))


def test_a_wrong_answer_and_an_unknown_id() -> None:
    import pytest
    fx = mi.build()
    ans = _perfect(fx)
    zero = next(q for q in fx.questions if q.cls == "zero")
    ans[zero.id] = mi.Answer(mails=(fx.mails[0].key,))
    assert mi.score(fx, ans).per_class["zero"] == 0.75
    with pytest.raises(ValueError):
        mi.score(fx, {"nope": mi.Answer()})
