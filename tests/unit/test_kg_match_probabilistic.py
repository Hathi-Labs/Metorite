"""KG-22a (task 4177): the name scorer of the graph, with no database.

Spec: ``project-docs/specs/knowledge_graph.md`` §9 (the KG-22a row) and
``project-docs/specs/semantic_model.md`` §15.6 to §15.8 (KG-V1). Code:
``gateway/kb_entities/probable.py`` and the name match half of
``gateway/kb_entities/graph.py``. The real database cases are in
``test_kg_match_probabilistic_r8.py``.

1. On the gold set of SEM-VM, the scorer passes the gate of §15.7, and each
   category with no right pick gives no pick.
2. Two runs, and each order of the candidates, give the same answer.
3. The constants are pinned, and ``PICK_THRESHOLD`` stays over 0.5.
4. ``probable.py`` imports the standard library and the one name matcher
   only: no network, no model, no database.
5. The read and the write name the org, the write touches a live AMBIGUOUS
   row of the resolver only, and the job runs the scorer only behind the flag.
6. KG-22a-2 (task 5384): a letter with no fold makes no false initial, the
   scorer leaves time to the job, the review shows no suggestion with the
   flag off, and a failed ``participant`` form stops the scorer.
"""

from __future__ import annotations

import ast
import math
import unicodedata
from pathlib import Path
from typing import Any

import pytest
from acb_common import get_settings
from gateway.kb_entities import graph, probable

from evals.kg_name_match import score as gold

ROOT = Path(__file__).resolve().parents[2]
PROBABLE = ROOT / "apps/services/gateway/gateway/kb_entities/probable.py"
#: The gold set by path, so a change of the data picks this suite.
GOLD = ROOT / "evals/kg_name_match/gold.json"


def _candidates(s: dict[str, Any]) -> list[probable.Candidate]:
    return [probable.Candidate(c["id"], c["kind"], c["name"], c["company"], c["company_domain"])
            for c in s["candidates"]]


def _domain(s: dict[str, Any]) -> str:
    return s["identifier"].rsplit("@", 1)[1] if s["kind"] == "address" else ""


def _picks(sets: list[dict[str, Any]]) -> dict[str, str | None]:
    return {s["id"]: probable.score_set(s["display_name"], _domain(s), _candidates(s))[0]
            for s in sets}


# ── 1. The gold set ─────────────────────────────────────────────────────────

def test_the_scorer_passes_the_gate_on_the_gold_set() -> None:
    assert gold.GOLD == GOLD
    sets = gold.load()
    got = gold.score(sets, _picks(sets))
    assert got.passes, got
    assert got.precision is not None and got.precision >= gold.MIN_PRECISION
    assert got.coverage >= gold.MIN_COVERAGE
    # The run of the spec audit (2026-12-05): 31 picks, 31 right.
    assert (got.picks, got.right, got.wrong) == (31, 31, ())


def test_each_category_with_no_right_pick_gives_no_pick() -> None:
    sets = gold.load()
    picks = _picks(sets)
    held = [s["id"] for s in sets if s["category"] in gold.NO_PICK and picks[s["id"]]]
    assert held == []
    # Non-vacuity: each category of NO_PICK has sets.
    assert {s["category"] for s in sets if s["category"] in gold.NO_PICK} == set(gold.NO_PICK)


def test_a_name_that_fits_one_candidate_gives_one_pick_and_two_give_none() -> None:
    one = [probable.Candidate("p", "person", "Asha Menon"),
           probable.Candidate("c", "contact", "Rahul Iyer")]
    pick, scores = probable.score_set("Asha Menon", "", one)
    assert pick == "p" and scores == {"c": 0.0001, "p": 0.9974}
    two = [probable.Candidate("p", "person", "Asha Menon"),
           probable.Candidate("c", "contact", "Asha Menon")]
    assert probable.score_set("Asha Menon", "", two)[0] is None
    # An empty name, an address and a role name give no pick.
    for shown in ("", "  ", "asha@x.example.com", "Sales Team", "+999000000001"):
        assert probable.score_set(shown, "", one)[0] is None, shown
    # One candidate, or five, is no set.
    assert probable.score_set("Asha Menon", "", one[:1]) == (None, {})
    five = [probable.Candidate(str(i), "contact", f"N{i} X") for i in range(5)]
    assert probable.score_set("N1 X", "", five) == (None, {})


def test_one_word_on_either_side_is_first_at_most_and_never_picks() -> None:
    """A one-word name never tells two people apart (verifier round of
    2026-12-05): "Asha" against the record "Asha" gave 0.9505 at ``near``."""
    assert probable.name_level(("asha",), ("asha",)) is probable.NAME_FIRST
    assert probable.name_level(("asha",), ("asha", "menon")) is probable.NAME_FIRST
    assert probable.name_level(("asha", "menon"), ("asha",)) is probable.NAME_FIRST
    assert probable.name_level(("asha",), ("rahul",)) is probable.NAME_NONE
    assert probable.name_level(("asha", "menon"), ("asha", "menon")) is probable.NAME_FULL
    for shown, names in (("Asha", ["Asha", "Rahul Iyer"]), ("Asha Menon", ["Asha", "Rahul Iyer"]),
                         ("Asha", ["Asha Menon", "Rahul Iyer"])):
        cands = [probable.Candidate(str(i), "contact", n) for i, n in enumerate(names)]
        assert probable.score_set(shown, "", cands)[0] is None, (shown, names)


def test_a_company_or_a_domain_breaks_a_tie_of_names() -> None:
    twins = [probable.Candidate("a", "contact", "Amit Kumar", "Lumen", "lumen.example.com"),
             probable.Candidate("b", "contact", "Amit Kumar", "Orbit", "orbit.example.com")]
    assert probable.score_set("Amit Kumar", "", twins)[0] is None
    assert probable.score_set("Amit Kumar - Lumen", "", twins)[0] == "a"
    assert probable.score_set("Amit Kumar", "orbit.example.com", twins)[0] == "b"
    # A company alone, with no person name, picks nothing.
    assert probable.score_set("Sales - Lumen", "", twins)[0] is None
    assert probable.score_set("Lumen", "", twins)[0] is None
    # A role record is never the pick, whatever its company.
    role = [probable.Candidate("r", "contact", "Sales Team", "Lumen", "lumen.example.com"),
            probable.Candidate("m", "contact", "Mei Tanaka", "Orbit", "orbit.example.com")]
    assert probable.score_set("Asha - Lumen", "lumen.example.com", role)[0] is None


def test_two_candidates_with_one_id_raise() -> None:
    with pytest.raises(ValueError):
        probable.score_set("A B", "", [probable.Candidate("x", "person", "A B"),
                                       probable.Candidate("x", "contact", "A B")])


# ── 2. The same answer each run and in each order ───────────────────────────

def test_two_runs_and_each_order_give_the_same_answer() -> None:
    for s in gold.load():
        cands = _candidates(s)
        first = probable.score_set(s["display_name"], _domain(s), cands)
        assert probable.score_set(s["display_name"], _domain(s), cands) == first
        for k in range(1, len(cands)):
            turned = cands[k:] + cands[:k]
            assert probable.score_set(s["display_name"], _domain(s), turned) == first, s["id"]
        assert probable.score_set(s["display_name"], _domain(s), cands[::-1]) == first


# ── 3. The constants ────────────────────────────────────────────────────────

def test_the_constants_are_pinned() -> None:
    weights = {
        "full": probable.NAME_FULL, "near": probable.NAME_NEAR, "first": probable.NAME_FIRST,
        "none": probable.NAME_NONE, "domain_agree": probable.DOMAIN_AGREE,
        "domain_disagree": probable.DOMAIN_DISAGREE, "company": probable.COMPANY_AGREE,
    }
    assert {k: (v.m, v.u) for k, v in weights.items()} == {
        "full": (0.80, 0.002), "near": (0.10, 0.005), "first": (0.06, 0.03),
        "none": (0.04, 0.963), "domain_agree": (0.70, 0.10),
        "domain_disagree": (0.10, 0.60), "company": (0.20, 0.001)}
    assert {k: round(v.weight, 2) for k, v in weights.items()} == {
        "full": 8.64, "near": 4.32, "first": 1.0, "none": -4.59, "domain_agree": 2.81,
        "domain_disagree": -2.58, "company": 7.64}
    assert probable.NONE_WEIGHT == 0.0 and probable.SCORE_PLACES == 4
    assert probable.PICK_THRESHOLD == 0.95 and probable.PICK_THRESHOLD > 0.5
    assert (probable.MIN_CANDIDATES, probable.MAX_CANDIDATES) == (2, 4)
    assert probable.MAX_CANDIDATES == gold.MAX_CANDIDATES == graph.SHARED_KEY_MIN - 1
    assert {"dr", "mr", "mrs", "ms", "miss", "prof", "sir", "shri", "smt"} == probable.TITLES
    assert {
        "sales", "team", "support", "info", "admin", "accounts", "account", "billing",
        "office", "hr", "careers", "contact", "enquiry", "enquiries", "help", "noreply",
        "reply", "service", "services", "marketing", "finance", "operations", "desk",
        "hello", "mail", "care", "customer", "purchase", "purchasing", "procurement",
        "department", "dept"} == probable.ROLE_WORDS
    assert graph.NAME_MATCH_MAX_ROWS == 100_000


def test_a_tie_has_no_pick_at_any_score() -> None:
    """Two equal candidates share the mass, so each stays under 0.5."""
    for w in (0.0, 8.64, 19.09):
        p = 2.0 ** w / (2 * 2.0 ** w + 2.0 ** probable.NONE_WEIGHT)
        assert p < 0.5 < probable.PICK_THRESHOLD
    assert math.isclose(probable.NAME_FULL.weight, math.log2(400))


# ── 4. No network, no model, no database ────────────────────────────────────

def test_probable_imports_the_standard_library_and_the_name_matcher_only() -> None:
    tree = ast.parse(PROBABLE.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            found |= {f"{node.module}.{a.name}" if node.module == "acb_common" else
                      str(node.module) for a in node.names}
    assert found == {"__future__", "math", "unicodedata", "collections.abc",
                     "dataclasses",
                     "acb_common.name_match"}, found
    source = PROBABLE.read_text(encoding="utf-8")
    assert "name_match.word_score" in source and "name_match.NEAR_SCORE" in source
    assert "similarity(" not in source


# ── 5. The read, the write, the derived pick and the switch ─────────────────

def test_the_read_and_the_write_name_the_org_and_touch_own_rows_only() -> None:
    read = graph._NAME_SETS_SQL
    # amb, the two halves of shown, the two halves of cand, and the row join.
    assert read.count("organization_id = CAST(:org AS uuid)") >= 7
    assert "co.organization_id = CAST(:org AS uuid)" in read
    assert "l.created_by = :resolver" in read and "LIMIT :cap" in read
    for private in ("p.phone", "p.personal_email", "p.birthday", "p.emergency_contact"):
        assert private not in read
    write = graph._NAME_PICKS_SQL
    for part in ("l.organization_id = CAST(:org AS uuid)", "l.page_id IS NULL",
                 "l.removed_at IS NULL", "l.created_by = :resolver",
                 "l.provenance = 'AMBIGUOUS'"):
        assert part in write, part
    assert "SET confidence = u.score " in write and "provenance =" not in write.split("WHERE")[0]


class _Nested:
    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, *exc: Any) -> bool:
        return False


class _Result:
    rowcount = 0

    def scalar_one(self) -> str:
        return "0"

    def fetchall(self) -> list[Any]:
        return []


class _FakeDb:
    """A session with no database. It keeps each statement that it gets."""

    def __init__(self) -> None:
        self.sql: list[tuple[str, dict[str, Any]]] = []

    def begin_nested(self) -> _Nested:
        return _Nested()

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> _Result:
        self.sql.append((str(stmt), dict(params or {})))
        return _Result()


def _edge(i: str, conf: float, prov: str = "AMBIGUOUS", kept: bool = False) -> graph.Edge:
    return graph.Edge(id=i, source_kind="email", source_id="m1", relation="participant",
                      target_kind="person", target_id=f"t{i}", provenance=prov,
                      confidence=conf, removed=False, kept=kept)


def test_a_pick_is_derived_and_the_suggestion_is_the_one_pick() -> None:
    import struct

    stored = struct.unpack("f", struct.pack("f", 0.95))[0]  # a `real` reads 0.949999988
    assert stored < 0.95 and graph.is_probable(_edge("a", stored))
    assert graph.is_probable(_edge("a", 0.9974))
    assert not graph.is_probable(_edge("a", 0.5))
    assert not graph.is_probable(_edge("a", 0.9974, "INFERRED"))
    assert not graph.is_probable(_edge("a", 1.0, "EXTRACTED", kept=True))

    def one(*edges: graph.Edge) -> graph.ReviewSet:
        return graph.ReviewSet("email", "m1", "participant", 0.5, tuple(edges))

    assert graph.suggestion_of(one(_edge("a", 0.9974), _edge("b", 0.5))) == "a"
    assert graph.suggestion_of(one(_edge("a", 0.5), _edge("b", 0.5))) is None
    assert graph.suggestion_of(one(_edge("a", 0.97), _edge("b", 0.97))) is None
    kept = _edge("k", 1.0, "EXTRACTED", kept=True)
    assert graph.suggestion_of(one(_edge("a", 0.9974), kept)) is None


def test_the_review_answer_holds_the_suggestion_and_each_score() -> None:
    from gateway.routes.knowledge import graph_review

    got = graph_review.set_dict(graph.ReviewSet(
        "email", "m1", "participant", 0.5, (_edge("a", 0.9974), _edge("b", 0.5))),
        scored=True)
    assert got["suggestion"] == "a"
    assert [(c["edge_id"], c["score"]) for c in got["candidates"]] == [("a", 0.9974), ("b", 0.5)]


def test_the_switch_is_off_by_default_and_reads_a_list(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "graph_name_match_orgs", "", raising=False)
    assert not graph.name_match_allowed("acme")
    monkeypatch.setattr(get_settings(), "graph_name_match_orgs", " Acme , beta", raising=False)
    assert graph.name_match_allowed("acme") and graph.name_match_allowed("BETA")
    assert not graph.name_match_allowed("gamma") and not graph.name_match_allowed(None)
    monkeypatch.setattr(get_settings(), "graph_name_match_orgs", "*", raising=False)
    assert graph.name_match_allowed("gamma")


@pytest.mark.parametrize("sweep_on,match_on,runs", [
    (True, True, 1), (True, False, 0), (False, True, 0)])
async def test_the_job_runs_the_scorer_behind_both_switches(
        monkeypatch, sweep_on: bool, match_on: bool, runs: int) -> None:
    calls: list[str] = []

    async def fake_sweep(db: Any, org: str) -> graph.SweepResult:
        calls.append("sweep")
        return graph.SweepResult()

    async def fake_score(db: Any, org: str, **kw: Any) -> graph.NameMatchResult:
        calls.append("score")
        return graph.NameMatchResult(sets=2, picks=1, written=1)

    monkeypatch.setattr(graph, "current_tenant", lambda: "acme")
    monkeypatch.setattr(graph, "sweep_org", fake_sweep)
    monkeypatch.setattr(graph, "score_names", fake_score)
    monkeypatch.setattr(get_settings(), "graph_sweep_orgs", "acme" if sweep_on else "",
                        raising=False)
    monkeypatch.setattr(get_settings(), "graph_name_match_orgs", "acme" if match_on else "",
                        raising=False)
    await graph.sweep_job(_FakeDb(), {})
    assert calls.count("score") == runs
    assert calls[:1] == (["sweep"] if sweep_on else [])


async def test_a_fault_of_the_scorer_never_stops_the_sweep(monkeypatch) -> None:
    async def broken(db: Any, org: str, **kw: Any) -> graph.NameMatchResult:
        raise RuntimeError("boom")

    monkeypatch.setattr(graph, "score_names", broken)
    await graph._name_match_step(_FakeDb(), "acme", 60.0)  # no raise


# ── 6. KG-22a-2 (task 5384) ─────────────────────────────────────────────────

def test_a_letter_with_no_fold_makes_no_false_initial() -> None:
    """"ð" and "ħ" have no fold to a to z, so ``name_match.words`` splits
    "ħasħ" into ``as``, and "Guðr" into ``gu`` and ``r``. Such a piece was an
    initial of the wrong candidate, and made a pick at 0.9926."""
    cands = [probable.Candidate("a", "person", "Selim Ren Kaya"),
             probable.Candidate("b", "person", "Isik Kaya")]
    assert probable.score_set("S\u00f0ren Kaya", "", cands)[0] is None
    hole = probable._is_hole
    assert [hole(w) for w in probable._words("\u0127s\u0127k Kaya")] == [True, False]
    assert probable._words("S\u00f0ren Kaya") == ("\x00s\u00f0ren", "kaya")
    # A token of two letters that folds to one letter gives no initial.
    assert probable._words("\u0127d Kaya") == ("\x00\u0127d", "kaya")
    assert probable.score_set("\u0127d Kaya", "", [
        probable.Candidate("a", "person", "D Kaya"),
        probable.Candidate("b", "person", "Isik Kaya")])[0] is None
    # The company splits by the same rule, so its run still cuts the name.
    holding = probable.Candidate("a", "contact", "Ali Kaya", "\u0127s\u0127k Holding")
    assert probable._company_words(holding) == ("\x00\u0127s\u0127k", "holding")
    assert probable.score_set("Ali Kaya \u0127s\u0127k Holding", "", [
        holding, probable.Candidate("b", "person", "Veli Kaya")])[0] == "a"
    # A first letter with no fold left a cut word that equals an initial.
    # Each of these picked the initial at 0.9926 (verifier, 2026-12-07).
    for shown, wrong, right in (
            ("\u0126ukasz Nowak", "U. Nowak", "Piotr Nowak"),
            ("\u00d0yvind Hansen", "Y. Hansen", "Erik Hansen"),
            ("\u0127dris Kaya", "D. Kaya", "Selim Kaya")):
        got = probable.score_set(shown, "", [probable.Candidate("a", "person", wrong),
                                             probable.Candidate("b", "person", right)])
        assert got[0] != "a", (shown, got)
        assert [hole(w) for w in probable._words(shown)] == [True, False], shown
    # A split whose first piece has two letters: the whole token goes.
    from acb_common import name_match

    assert name_match.words("I\u015f\u0127k") == ["is", "k"]
    assert probable._words("I\u015f\u0127k Kaya") == ("\x00i\u015f\u0127k", "kaya")
    # The placeholder keeps its place: the rest is not the whole name.
    jan = probable.score_set("Jan Micha\u0127 Kowalski", "", [
        probable.Candidate("a", "person", "Jan Kowalski"),
        probable.Candidate("b", "person", "Micha\u0127 Kowalski")])
    assert jan[0] is None and jan[1]["a"] < probable.PICK_THRESHOLD
    assert probable.name_level(probable._words("Jan Micha\u0127 Kowalski"),
                               probable._words("Jan Kowalski")) == probable.NAME_FIRST
    # Two placeholders never match: such a name against itself is only
    # ``first``, so it gives no pick, and never a wrong one.
    pawe = probable._words("Pawe\u0127 Nowak")
    assert probable.name_level(pawe, pawe) == probable.NAME_FIRST
    assert probable.score_set("Pawe\u0127 Nowak", "", [
        probable.Candidate("a", "person", "Pawe\u0127 Nowak"),
        probable.Candidate("b", "person", "Piotr Nowak")])[0] is None
    # NFD text (macOS, vCard): each mark stays on its letter, so no mark
    # splits a token into a false initial.
    def nfd(x: str) -> str:
        return unicodedata.normalize("NFD", x)

    assert probable._words(nfd("Müller")) == ("muller",)
    assert probable._words(nfd("José García")) == ("jose", "garcia")
    assert probable._words(nfd("Nguyễn Văn An")) == ("nguyen", "van", "an")
    assert probable._words(nfd("\u0131ş\u0131k Kaya")) == probable._words("\u0131ş\u0131k Kaya")
    # A mark with no NFC form stays on its letter: one letter, one initial.
    assert probable._words("J\u0301 Kaya") == ("j", "kaya")
    # A mark that NFC cannot join (U+0332) stays on its letter too.
    assert probable._words("Ka\u0332ya") == ("kaya",)
    cafe = probable.Candidate("a", "contact", "Ana Ruiz", nfd("Café Müller"))
    assert probable._company_words(cafe) == ("cafe", "muller")
    assert probable.score_set(nfd("Ana Ruiz Café Müller"), "", [
        cafe, probable.Candidate("b", "person", "Eva Ruiz")])[0] == "a"
    # No false initial: the NFD name picks its own record, not "A N Garcia".
    assert probable.score_set(nfd("José García"), "", [
        probable.Candidate("a", "person", "A N Garcia"),
        probable.Candidate("b", "person", "Jose Garcia")])[0] == "b"
    assert probable.score_set(nfd("Nguyễn Văn An"), "", [
        probable.Candidate("a", "person", "N V Nguye Va An"),
        probable.Candidate("b", "person", "Nguyen Van An")])[0] == "b"
    # A token of one word keeps it, so these names do not change.
    assert probable._words("J. R. Tolkien") == ("j", "r", "tolkien")
    assert probable._words("O'Brien") == ("o", "brien")
    assert probable._words("Dr. Sofía Álvarez") == ("sofia", "alvarez")
    # Non-vacuity: the folded spelling still picks its candidate.
    assert probable.score_set("Isik Kaya", "", [
        probable.Candidate("a", "person", "Selim Kaya"),
        probable.Candidate("b", "person", "Isik Kaya")])[0] == "b"


def test_the_scorer_leaves_time_to_the_job() -> None:
    from gateway.jobs import worker

    assert graph.NAME_MATCH_MARGIN_S > 0
    assert graph.NAME_MATCH_MAX_S < worker.HANDLER_TIMEOUT
    assert 0 < graph.NAME_MATCH_MIN_S < graph.NAME_MATCH_MAX_S
    assert graph.name_match_budget(0.0) == graph.NAME_MATCH_MAX_S
    late = worker.HANDLER_TIMEOUT - graph.NAME_MATCH_MARGIN_S - 5.0
    assert graph.name_match_budget(late) == 5.0 < graph.NAME_MATCH_MIN_S


async def test_each_statement_of_the_scorer_runs_under_the_time_left(monkeypatch) -> None:
    db = _FakeDb()
    monkeypatch.setattr(graph, "current_tenant", lambda: "acme")
    await graph._name_match_step(db, "acme", 60.0)
    kinds = [("read" if "current_setting('statement_timeout')" in q else
              "limit" if "set_config('statement_timeout'" in q else
              "sets" if "WITH amb AS" in q else "other") for q, _ in db.sql]
    # No set: the read, then no write. The old timeout comes back at the end.
    assert kinds == ["read", "limit", "sets", "limit"], kinds
    first, last = db.sql[1][1]["ms"], db.sql[-1][1]["ms"]
    assert 0 < int(first) <= 60_000 and last == "0"
    # Past the deadline, the scorer reads nothing and writes nothing.
    db = _FakeDb()
    got = await graph.score_names(db, "acme", deadline=0.0)
    assert got.late and db.sql == []


async def test_with_too_little_time_the_scorer_does_not_run(monkeypatch) -> None:
    import structlog
    from gateway.jobs import worker

    calls: list[str] = []

    async def fake_sweep(db: Any, org: str) -> graph.SweepResult:
        return graph.SweepResult()

    async def fake_score(db: Any, org: str, **kw: Any) -> graph.NameMatchResult:
        calls.append("score")
        return graph.NameMatchResult()

    monkeypatch.setattr(graph, "current_tenant", lambda: "acme")
    monkeypatch.setattr(graph, "sweep_org", fake_sweep)
    monkeypatch.setattr(graph, "score_names", fake_score)
    monkeypatch.setattr(get_settings(), "graph_sweep_orgs", "acme", raising=False)
    monkeypatch.setattr(get_settings(), "graph_name_match_orgs", "acme", raising=False)
    monkeypatch.setattr(worker, "HANDLER_TIMEOUT", graph.NAME_MATCH_MARGIN_S + 5.0)
    with structlog.testing.capture_logs() as logs:
        await graph.sweep_job(_FakeDb(), {})
    assert calls == []
    assert [e["reason"] for e in logs if e["event"] == "graph.name_match.skipped"] == ["no_time"]


def test_with_the_flag_off_the_review_shows_no_suggestion(monkeypatch) -> None:
    """An unconfirm leaves the kept row at 1.0 when no sibling comes back, and
    no scorer wrote it. With the scorer off, no row is a suggestion."""
    from gateway.routes.knowledge import graph_review

    lone = graph.ReviewSet("email", "m1", "participant", 0.5,
                           (_edge("a", 1.0), _edge("b", 0.5)))
    monkeypatch.setattr(get_settings(), "graph_name_match_orgs", "", raising=False)
    assert graph_review.set_dict(lone)["suggestion"] is None
    off = graph.name_match_allowed("acme")
    assert graph_review.set_dict(lone, scored=off)["suggestion"] is None
    # Non-vacuity: the same set with the scorer on suggests the row.
    assert graph_review.set_dict(lone, scored=True)["suggestion"] == "a"


async def test_a_failed_participant_form_stops_the_scorer(monkeypatch) -> None:
    import structlog

    calls: list[str] = []
    broken = {"participant"}

    async def fake_write(db: Any, org: str, form: Any, extra: Any = None) -> int:
        if form.relation in broken:
            raise RuntimeError("boom")
        return 0

    async def fake_reconcile(db: Any, org: str, form: Any, extra: Any = None) -> tuple[int, int]:
        return 0, 0

    async def fake_calling(db: Any, org: str) -> dict[str, Any]:
        return {}

    async def fake_score(db: Any, org: str, **kw: Any) -> graph.NameMatchResult:
        calls.append("score")
        return graph.NameMatchResult()

    monkeypatch.setattr(graph, "current_tenant", lambda: "acme")
    monkeypatch.setattr(graph, "_write_edges", fake_write)
    monkeypatch.setattr(graph, "_reconcile", fake_reconcile)
    monkeypatch.setattr(graph, "_calling_params", fake_calling)
    monkeypatch.setattr(graph, "score_names", fake_score)
    monkeypatch.setattr(get_settings(), "graph_sweep_orgs", "acme", raising=False)
    monkeypatch.setattr(get_settings(), "graph_name_match_orgs", "acme", raising=False)
    assert "participant" in {f.relation for f in graph.sweep_forms("acme")}
    with structlog.testing.capture_logs() as logs:
        await graph.sweep_job(_FakeDb(), {})
    assert calls == []
    assert [e["reason"] for e in logs if e["event"] == "graph.name_match.skipped"] == [
        "form_failed"]
    # Non-vacuity: with no failed form, the scorer runs.
    broken.clear()
    await graph.sweep_job(_FakeDb(), {})
    assert calls == ["score"]


def test_a_letter_of_the_matcher_makes_a_word_and_no_placeholder() -> None:
    """Task 5427: ``name_match.LETTERS`` folds dotless i, ø, ł, đ, æ, œ and þ. So the
    name picks its own record, never the record of a false initial, and a
    middle name still counts as a word."""
    for shown, wrong, right in (
            ("\u0131\u015f\u0131k Kaya", "Selim Kaya", "Isik Kaya"),
            ("Łukasz Nowak", "U. Nowak", "Lukasz Nowak"),
            ("Øyvind Hansen", "Y. Hansen", "Oyvind Hansen"),
            ("Đức Nguyen", "U. Nguyen", "Duc Nguyen"),
            ("Paweł Nowak", "Piotr Nowak", "Paweł Nowak"),
            ("Þór Jonsson", "R. Jonsson", "Thor Jonsson")):
        got = probable.score_set(shown, "", [probable.Candidate("a", "person", wrong),
                                             probable.Candidate("b", "person", right)])
        assert got[0] == "b", (shown, got)
        assert not any(probable._is_hole(w) for w in probable._words(shown)), shown
    assert probable.name_level(probable._words("Jan Michał Kowalski"),
                               probable._words("Jan Kowalski")) == probable.NAME_FIRST
