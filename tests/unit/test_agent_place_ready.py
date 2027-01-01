"""FORGE-READY (task 7330, READY-1a): the one rule of a ready place (hermetic).

Spec ``project-docs/specs/metorite_forge.md`` §21.1 to §21.5. The rule is pure,
so each case is a table row. The routes run in ``test_forge_ready_r8.py``.

**The mutations (R7).** ``P`` is ``gateway/agent_place_ready.py`` and ``A`` is
``gateway/agent_places.py``.

* P1. ``P`` :func:`place_ready` drops the test of the folder.
  ``test_only_one_condition_fails`` and ``test_the_code_is_the_first_thing_to_do``.
* P2. ``P`` :func:`_row_code` drops ``blocked``. ``test_only_one_condition_fails``.
* P3. ``P`` compares the key of a CLI with a name. ``test_no_decision_reads_the_key_of_a_cli``.
* P4. ``A`` sorts two rows of one name by the use alone.
  ``test_a_ready_machine_is_never_behind_a_row_with_its_name``.
* P5. ``A`` :func:`_left_of` ignores ``_covered``.
  ``test_the_token_of_a_machine_that_works_is_no_place``.
* P6. ``P`` :func:`place_ready` never sets ``other``.
  ``test_a_named_cli_that_takes_no_task_has_its_own_words``.
* P7. ``A`` :func:`_left_of` ignores ``checked``. ``test_a_failed_read_blames_no_machine``.
* P8. ``A`` :func:`_one_row_per_machine` drops the loop of task 7417.
  ``test_a_token_that_was_never_used_reads_as_its_machine``.
"""

from __future__ import annotations

import ast
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, get_args

import pytest

pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from gateway import agent_place_ready as rule
from gateway import agent_places as ap
from gateway.agent_place_ready import Machine, Target, Verdict, place_ready
from gateway.routes import box_health, foreman_sync
from gateway.routes.projects import agent_run_starts, forge_checks

from tests.unit.test_agent_place import NOW, RUNNER, Row, ago, box

P1, P2 = "p1", "p2"


def cli(key: str = "claude", **over: Any) -> dict[str, Any]:
    row = {"agent": key, "signed_in": "yes", "takes_tasks": True, **over}
    return {k: v for k, v in row.items() if v is not None}


def ask(*clis: Any, projects: Any = (P1,), wanted: str | None = None, **over: Any) -> Verdict:
    facts = {"clis": clis, "projects": (P1,), **over}
    return place_ready(Machine(**facts), projects, wanted)


class TestTheRule:

    def test_a_machine_that_passes_is_ready(self) -> None:
        assert ask(cli()) == Verdict(None, cli="claude")
        assert ask(cli(signed_in="unknown")).cli == "claude", "only `no` refuses"
        assert ask(cli(), projects=()).code is None

    @pytest.mark.parametrize(("over", "code"), [
        ({"starts": False}, "not_a_place"), ({"foreman": False}, "no_foreman"),
        ({"silent": True}, "offline"), ({"projects": ()}, "no_folder"),
        ({"clis": None}, "foreman_old"), ({"clis": ()}, "agent_missing"),
        ({"clis": (cli(takes_tasks=None),)}, "foreman_old"),
        ({"clis": (cli(takes_tasks=False),)}, "agent_missing"),
        ({"clis": (cli(signed_in="no"),)}, "signed_out"),
        *(({"clis": (cli(blocked=word),)}, word) for word in ("room", "account", "sign_in")),
    ])
    def test_only_one_condition_fails(self, over, code) -> None:
        """Y2. Each other fact is good, so the code proves the one test."""
        verdict = place_ready(Machine(**{"clis": (cli(),), "projects": (P1,), **over}), (P1,))
        assert (verdict.code, verdict.cli) == (code, None)

    def test_the_code_is_the_first_thing_to_do(self) -> None:
        """§21.1: 1, then an old program, 3, 2 and 4."""
        blocked, old = cli(blocked="room"), cli(takes_tasks=None)
        bad: dict[str, Any] = {"projects": ()}
        assert ask(old, starts=False, foreman=False, silent=True, **{"projects": (P1,)}).code == (
            "not_a_place")
        machine = lambda *clis, **kw: place_ready(  # noqa: E731
            Machine(clis=clis, **{**bad, **kw}), (P1,)).code
        assert machine(old, foreman=False, silent=True) == "no_foreman"
        assert machine(old, silent=True) == "offline"
        assert machine(old) == "foreman_old"
        assert machine(blocked) == machine(cli(signed_in="no")) == machine() == "no_folder"
        assert machine(cli(signed_in="no", blocked="account"), projects=(P1,)) == "signed_out"

    def test_the_folder_is_there_for_each_project(self) -> None:
        both = {"projects": (P1, P2)}
        assert ask(cli(), projects=(P1, P2)).code == "no_folder"
        assert place_ready(Machine(clis=(cli(),), **both), (P1, P2)).code is None

    def test_one_cli_passes_both_conditions(self) -> None:
        full, out, none = cli("a", blocked="account"), cli("b", signed_in="no"), cli(
            "c", takes_tasks=False)
        assert ask(full, out, none, cli("d")).cli == "d"
        # A CLI that takes no task, or a blocked one, never lends its sign-in.
        assert ask(cli("a", takes_tasks=False), cli("b", signed_in="no")).code == "signed_out"
        # A signed-in CLI goes before one that does not know, among the ready ones.
        assert ask(full, cli("e", signed_in="unknown"), cli("f")).cli == "f"

    def test_the_code_is_of_the_cli_that_is_nearest(self) -> None:
        full, out, none = cli("a", blocked="account"), cli("b", signed_in="no"), cli(
            "c", takes_tasks=False)
        assert ask(none, out, full) == Verdict("account", about="a")
        assert ask(none, out) == Verdict("signed_out", about="b")
        assert ask(none) == Verdict("agent_missing", about="c")

    def test_a_start_that_names_a_cli_needs_that_one(self) -> None:
        rows = (cli("a"), cli("b", blocked="account"))
        assert ask(*rows, wanted="a").cli == "a"
        assert ask(*rows, wanted="b") == Verdict("account", about="b")
        assert ask(*rows, wanted="c").code == "agent_missing"

    def test_a_named_cli_that_takes_no_task_has_its_own_words(self) -> None:
        """§21.2. "No coding tool" is false while another one takes tasks, also
        when that one is blocked or signed out."""
        out = cli("gemini", takes_tasks=False)
        for rows in ((out, cli()), (cli(),), (out, cli(blocked="room")),
                     (out, cli(signed_in="no"))):
            got = ask(*rows, wanted="gemini")
            assert got == Verdict("agent_missing", about="gemini", other=True), rows
            left = rule.words(got.code or "", "vps", cli=got.about, other=got.other)
            assert left == {
                "code": "agent_missing", "text": "Gemini CLI on vps cannot take a task.",
                "step": "Start it with another tool, or use another machine."}
        for rows in ((out,), (out, cli(takes_tasks=False)), ()):
            assert ask(*rows, wanted="gemini").other is False, rows
        # A start that names none, and each other code, keep the table.
        assert not any(ask(*rows, wanted=w).other for rows in _table()
                       for w in (None, "claude")
                       if w is None or ask(*rows, wanted=w).code != "agent_missing")

    def test_no_start_and_no_order_reads_not_checked(self) -> None:
        """§21.2. The code is of the list only, so the ``reason`` of an order
        never holds it, and a machine cannot send it."""
        codes = {ask(*rows, wanted=w, **over).code for rows in _table()
                 for w in (None, "claude") for over in (
                     {}, {"projects": (P2,)}, {"silent": True}, {"foreman": False},
                     {"starts": False}, {"clis": None}, {"clis": ()})}
        assert codes == set(rule._WORDS) - {
            rule.NOT_CHECKED, rule.ARCHIVED, rule.NOT_YOUR_MACHINE, rule.SIGN_IN} | {None}
        assert rule.NOT_CHECKED not in rule.BLOCKED_WORDS
        for module in (agent_run_starts, foreman_sync, box_health):
            text = Path(module.__file__ or "").read_text(encoding="utf-8")
            assert "NOT_CHECKED" not in text and '"not_checked"' not in text

    def test_one_new_row_makes_a_new_program(self) -> None:
        """§21.4. The row with no key then counts as false."""
        assert ask(cli("a", takes_tasks=None), cli("b")).cli == "b"
        assert ask(cli("a", takes_tasks=None), cli("b", takes_tasks=False)).code == (
            "agent_missing")


def _table() -> list[tuple[Any, ...]]:
    rows = [cli(k, signed_in=s, takes_tasks=t, blocked=b)
            for k in ("claude", "codex") for s in ("yes", "no", "unknown")
            for t in (True, False, None) for b in (None, "room", "account")]
    return [(a, b) for a in rows for b in rows if a["agent"] < b["agent"]]


def test_no_decision_reads_the_key_of_a_cli() -> None:
    """Y7. The same report with made-up keys gives the same answer. And the
    names stand in one table, which only :func:`words` reads."""
    renamed = {"claude": "custom:zz", "codex": "aa9", None: None}

    def under(row: dict[str, Any]) -> dict[str, Any]:
        return {**row, "agent": renamed[row["agent"]]}

    for rows in _table():
        for wanted in (None, "claude", "codex"):
            real = ask(*rows, wanted=wanted)
            other = ask(*map(under, rows), wanted=renamed[wanted])
            assert other == Verdict(
                real.code, renamed[real.cli], renamed[real.about], real.other), rows

    tree = ast.parse(Path(rule.__file__).read_text(encoding="utf-8"))
    table = next(n for n in tree.body if isinstance(n, ast.Assign)
                 and getattr(n.targets[0], "id", None) == "_CLI_NAMES")
    keys = {k.value for k in table.value.keys}  # type: ignore[attr-defined]
    inside = {id(n) for n in ast.walk(table)}
    assert "claude" in keys
    assert not [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant)
                and n.value in keys and id(n) not in inside]
    readers = {f.name for f in ast.walk(tree) if isinstance(f, ast.FunctionDef)
               for n in ast.walk(f) if isinstance(n, ast.Name) and n.id == "_CLI_NAMES"}
    assert readers == {"words"}


class TestTheWords:

    def test_no_word_that_ux_5_forbids(self) -> None:
        """Y14."""
        bad = re.compile(r"\b(forge|foreman|lane|seat|run|job|runner|order)s?\b", re.I)
        assert bad.search("Two jobs run at the Foreman.")
        for code, other in [*((c, False) for c in rule._WORDS), (rule.AGENT_MISSING, True)]:
            left = rule.words(code, "aroh-dev-1", cli="codex", since="29 Dec", other=other)
            for text in (left["text"], left["step"] or ""):
                assert not bad.search(text) and "{" not in text and "None" not in text, code

    def test_the_words_of_the_spec(self) -> None:
        """§21.2, the whole table."""
        spec = (Path(__file__).resolve().parents[2]
                / "project-docs/specs/metorite_forge.md").read_text(encoding="utf-8")
        part = spec.split("### 21.2 ")[1].split("### 21.3 ")[0]
        rows = re.findall(r'^\| `(\w+)`(, [^|]+)? \| "([^"]+)" \| "([^"]+)" \|$', part, re.M)
        assert sorted((code, bool(when)) for code, when, *_ in rows) == sorted(
            [*((c, False) for c in rule._WORDS if c != rule.ARCHIVED), (rule.AGENT_MISSING, True)])
        for code, when, sentence, step in rows:
            assert rule.words(code, "aroh-dev-1", cli="codex", since="29 Dec",
                              other=bool(when)) == {
                "code": code, "text": sentence, "step": step}

    def test_a_cli_with_no_display_name_shows_its_key(self) -> None:
        assert rule.words("signed_out", "pc", cli="custom:x")["text"] == (
            "custom:x is signed out on pc.")

    def test_a_name_is_data_and_never_a_template(self) -> None:
        assert rule.words("room", "{cli} {0}")["text"] == "{cli} {0} is full."

    def test_the_codes_that_have_another_home_agree(self) -> None:
        assert rule.words("not_your_machine", "x")["text"] == forge_checks.NOT_YOUR_MACHINE_TEXT
        assert forge_checks.NOT_YOUR_MACHINE == rule.NOT_YOUR_MACHINE
        assert agent_run_starts.NO_FOREMAN == rule.NO_FOREMAN
        assert agent_run_starts.pick_agent is rule.pick_agent
        # Each code that a take can store fits the CHECK of migration 705.
        assert all(re.fullmatch(r"[a-z][a-z_]{0,39}", code) for code in rule._WORDS)
        blocked = foreman_sync.ForemanAgentIn.model_fields["blocked"].annotation
        words = next(a for a in get_args(blocked) if get_args(a))
        assert get_args(words) == rule.BLOCKED_WORDS


GOOD = (cli(),)


def seat(**over: Any) -> ap.SeatUse:
    return ap.SeatUse(**{"seen": ago(minutes=1), "projects": (P1,), "silent": False,
                         "clis": GOOD, **over})


def places(rows: list[Row], seats: dict[str, ap.SeatUse], target: Target | None = None,
           grouped: bool = True, uses: Any = None) -> dict[str, dict[str, Any]]:
    return ap.make_places(rows, uses or {}, NOW, grouped=grouped, seats=seats,
                          ready=target or Target((P1,)))


def left(place: dict[str, Any]) -> str | None:
    assert place["ready"] is ("left" not in place)
    return place["left"]["code"] if "left" in place else None


class TestTheList:
    """§21.5 and §21.6, the pure half."""

    def test_each_kind_of_connection(self) -> None:
        rows = [box("s", "vj-pc", ago(minutes=1), scopes=RUNNER), Row("e", last_used_at=ago(days=1)),
                box("b", "vps", ago(minutes=1)), box("q", "quiet", ago(minutes=1), scopes=RUNNER)]
        got = places(rows, {"s": seat(), "q": seat(silent=True, seen=ago(days=1))})
        assert {i: (left(p), p["state"], p["starts_text"]) for i, p in got.items()} == {
            "s": (None, "ready", "Starts right away"),
            "e": ("not_a_place", "not_ready", "Metorite cannot start an agent in this sign-in."),
            "b": ("no_foreman", "not_ready", "vps is not set up to start agents."),
            "q": ("offline", "asleep", "quiet does not answer since 9 Dec."),
        }

    def test_the_other_values_stay(self) -> None:
        rows = [box("s", "vj-pc", ago(minutes=1), scopes=RUNNER), Row("e", last_used_at=ago(days=1))]
        uses = {"e": [ap.RunUse("Mac", None, ago(days=1))]}
        off = ap.make_places(rows, uses, NOW, grouped=True, seats={"s": seat(clis=())})
        on = places(rows, {"s": seat(clis=())}, uses=uses)
        new = {"ready", "left", "state", "starts_text"}
        for i, place in off.items():
            assert "ready" not in place and "left" not in place
            assert {k: v for k, v in on[i].items() if k not in new} == {
                k: v for k, v in place.items() if k not in new}

    def test_state_needs_the_grouped_picker(self) -> None:
        got = places([box("s", "vj-pc", ago(minutes=1), scopes=RUNNER)], {"s": seat()},
                     grouped=False)["s"]
        assert "state" not in got and got["ready"] is True

    def test_with_no_work_named_the_folder_is_not_tested(self) -> None:
        rows = [box("s", "vj-pc", ago(minutes=1), scopes=RUNNER)]
        assert left(places(rows, {"s": seat(projects=())}, Target())["s"]) is None
        assert left(places(rows, {"s": seat(projects=())})["s"]) == "no_folder"

    def test_an_archived_project_goes_first(self) -> None:
        rows = [box("s", "vj-pc", ago(minutes=1), scopes=RUNNER), Row("e")]
        got = places(rows, {"s": seat()}, Target((P1,), archived=True))
        assert [left(p) for p in got.values()] == ["archived"] * 2
        assert got["s"]["left"]["step"] is None

    def test_a_token_that_stands_for_a_gone_machine_reads_as_that_machine(self) -> None:
        """§21.5. The day is the last sync of the machine, not of the token."""
        rows = [box("a", "vj-pc", ago(minutes=1)), box("s", "vj-pc", ago(days=3), scopes=RUNNER),
                box("x", "vps", ago(minutes=1))]
        got = places(rows, {"s": seat(seen=ago(days=3), silent=True)})
        assert got["a"]["offer"] is True and got["s"]["same_as"] == "a"
        assert (left(got["a"]), got["a"]["state"]) == ("offline", "asleep")
        assert got["a"]["left"]["text"] == "vj-pc does not answer since 7 Dec."
        assert left(got["x"]) == "no_foreman"

    @pytest.mark.parametrize("pair", ["name", "claim"])
    def test_the_token_of_a_machine_that_works_is_no_place(self, pair) -> None:
        """§21.5. The machine is set up, so the token never reads
        ``no_foreman``. A token that two machines share is the same."""
        name = "vj-pc" if pair == "name" else "my agents"
        rows = [box("a", name, ago(minutes=1)), box("s", "vj-pc", ago(minutes=1), scopes=RUNNER)]
        one = seat(agents=frozenset({"a"} if pair == "claim" else ()))
        got = places(rows, {"s": one})
        assert (got["a"]["same_as"], got["a"]["offer"]) == ("s", False)
        assert (left(got["a"]), got["a"]["state"], left(got["s"])) == (
            "not_a_place", "not_ready", None)
        if pair == "claim":
            rows.append(box("t", "vps", ago(minutes=1), scopes=RUNNER))
            got = places(rows, {"s": one, "t": one})
            assert "same_as" not in got["a"] and left(got["a"]) == "not_a_place"

    def test_a_token_that_was_never_used_reads_as_its_machine(self) -> None:
        """Task 7417. A machine gets its two tokens at once, and the agent token
        has no use before the first agent. Another machine still reads as before."""
        rows = [box("a", "VJ-pc", None), box("s", "vj-pc", ago(minutes=1), scopes=RUNNER),
                box("b", "vps", None)]
        got = places(rows, {"s": seat()})
        assert {i: left(p) for i, p in got.items()} == {
            "s": None, "a": "not_a_place", "b": "no_foreman"}
        assert [i for i, p in got.items() if p["offer"]] == ["s"]
        assert "same_as" not in got["a"]

    def test_a_failed_read_blames_no_machine(self) -> None:
        """§21.5. What nobody read is not "not set up". A known fact stays."""
        rows = [box("s", "vj-pc", ago(minutes=1), scopes=RUNNER), box("a", "vj-pc", ago(minutes=1)),
                box("b", "vps", ago(minutes=1)), Row("e")]
        def codes(seats: dict[str, ap.SeatUse], target: Target) -> dict[str, Any]:
            got = ap.make_places(rows, {}, NOW, grouped=True, seats=seats, ready=target,
                                 checked=False)
            assert got["b"]["state"] == "not_ready"
            return {i: left(p) for i, p in got.items()}

        assert codes({}, Target((P1,))) == {
            "s": "not_checked", "a": "not_checked", "b": "not_checked", "e": "not_a_place"}
        assert codes({"s": seat()}, Target((P1,))) == {
            "s": None, "a": "not_a_place", "b": "not_checked", "e": "not_a_place"}
        assert set(codes({}, Target((P1,), archived=True)).values()) == {"archived"}
        # With the flag off, the failed read changes no key and no word.
        off = {"grouped": True, "seats": {}}
        assert ap.make_places(rows, {}, NOW, checked=False, **off) == (
            ap.make_places(rows, {}, NOW, **off))

    @pytest.mark.parametrize("other", ["editor", "machine"])
    def test_a_ready_machine_is_never_behind_a_row_with_its_name(self, other) -> None:
        """The newest use wins only between two rows that are both ready, or
        both not ready."""
        name = "Claude Code on vj-pc"
        rows = [box("s", name, ago(minutes=2), scopes=RUNNER)]
        seats, uses = {"s": seat(seen=ago(minutes=2))}, {}
        if other == "editor":
            rows.append(Row("n", last_used_at=ago(seconds=5)))
            uses = {"n": [ap.RunUse("vj-pc", "computer", ago(seconds=5))]}
        else:
            rows.append(box("n", name, ago(seconds=5), scopes=RUNNER))
            seats["n"] = seat(seen=ago(seconds=5), clis=())
        got = places(rows, seats, uses=uses)
        assert (got["s"]["offer"], got["n"]["offer"]) == (True, False)
        before = ap.make_places(rows, uses, NOW, seats=seats)
        assert (before["s"]["offer"], before["n"]["offer"]) == (False, True)

    def test_no_fact_reads_as_not_ready(self) -> None:
        rows = [box("s", "vj-pc", ago(minutes=1), scopes=RUNNER)]
        assert left(places(rows, {"s": ap.SeatUse(ago(minutes=1))})["s"]) == "offline"
        # A read of the machines that failed gives no machine.
        assert left(places(rows, {})["s"]) == "no_foreman"


def test_the_flag_needs_both_lists_and_is_off_by_default(monkeypatch) -> None:
    settings = get_settings()
    assert type(settings).model_fields["forge_ready_orgs"].default == ""
    for forge, ready, open_ in (("*", "", False), ("", "*", False), ("org-b", "org-a", False),
                                ("org-a", "ORG-A", True), ("*", "*", True)):
        monkeypatch.setattr(settings, "forge_orgs", forge)
        monkeypatch.setattr(settings, "forge_ready_orgs", ready)
        assert forge_checks.forge_ready_allowed("org-a") is open_, (forge, ready)
    assert not forge_checks.forge_ready_allowed(None)


def test_the_list_carries_the_two_keys_only_when_the_report_has_them() -> None:
    """§21.3. A stored value of another type is no value."""
    read = box_health._agent_sign_ins([
        {"agent": "a", "signed_in": "yes", "version": "1"},
        {"agent": "b", "takes_tasks": True, "blocked": "room"},
        {"agent": "c", "takes_tasks": "yes", "blocked": "soon"}])
    assert read == ({"agent": "a", "signed_in": "yes"},
                    {"agent": "b", "signed_in": "unknown", "takes_tasks": True, "blocked": "room"},
                    {"agent": "c", "signed_in": "unknown"})
    # No other reader of a stored report gives the two keys away.
    assert box_health._clis_out([{"agent": "b", "version": "1.2", "takes_tasks": True,
                                  "blocked": "room"}]) == [{"agent": "b", "version": "1.2"}]


def test_the_silence_of_a_machine_is_of_the_database_clock() -> None:
    """§21.2 "One clock". The list and the press read one statement."""
    assert "foreman_seen_at < now()" in box_health._SEAT_FACTS_SQL
    late = datetime.now(UTC) + timedelta(days=400)
    rows = [box("s", "vj-pc", late, scopes=RUNNER)]
    got = ap.make_places(rows, {}, late, seats={"s": seat(seen=NOW)}, ready=Target((P1,)))
    assert got["s"]["ready"] is True, "the clock of the caller decides nothing"
