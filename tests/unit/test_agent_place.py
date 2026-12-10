"""FORGE-W3 (task 5992): the place of each agent connection.

Spec ``project-docs/specs/metorite_forge.md`` §11.4. The pure function reads no
database and no clock, so each rule runs with an exact *now*. A second class
holds the label of a session that a member starts.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from gateway import agent_places as ap
from gateway.routes import agent_access
from gateway.routes.projects import agent_runs

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
WRITE = ("projects:read", "projects:write")


@dataclass
class Row:
    id: str
    client_name: str = "Claude Code (claude.ai)"
    credential: str = "oauth"
    scopes: tuple[str, ...] = WRITE
    created_at: datetime = field(default_factory=lambda: datetime(2026, 11, 21, 9, 0, tzinfo=UTC))
    last_used_at: datetime | None = None


def ago(**kw) -> datetime:
    return NOW - timedelta(**kw)


def box(i: str, name: str, used: datetime | None, **kw) -> Row:
    return Row(i, client_name=name, credential="box", last_used_at=used, **kw)


def places(rows, uses=None):
    return ap.make_places(rows, uses or {}, NOW)


def test_a_box_that_called_in_three_minutes_starts_now():
    p = places([box("a", "metorite-home", ago(minutes=3)), box("b", "vj-pc", ago(minutes=3, seconds=1))])
    assert (p["a"]["starts"], p["a"]["starts_text"]) == ("now", "Starts right away")
    assert p["b"]["starts"] == "offline"
    assert p["b"]["starts_text"] == "Not connected since 10 Dec"
    assert p["a"]["name"] == "metorite-home" and p["a"]["detail"] == "Server"


def test_the_stamp_of_a_box_lags_by_less_than_the_window():
    """``_TOUCH_BOX_SQL`` stamps at most once a minute, so a live box shows a
    stamp at most about a minute old. The window is three times that."""
    assert timedelta(seconds=60) * 3 <= ap.NOW_WINDOW


def test_a_box_that_never_called_is_not_offered_and_a_read_only_one_neither():
    p = places([box("a", "new-box", None), box("b", "ro", ago(minutes=1), scopes=("projects:read",))])
    assert p["a"]["offer"] is False and p["a"]["starts_text"] == "Not connected yet"
    assert p["b"]["offer"] is False


def test_an_editor_with_no_run_is_named_by_its_sign_in_date():
    p = places([Row("e", last_used_at=ago(days=1))])["e"]
    assert p["name"] == "Claude Code, signed in 21 Nov 2026"
    assert p["starts"] == "when_open" and p["starts_text"] == "Starts when you open it"
    assert p["detail"] == "Claude Code" and p["offer"] is True


def test_an_editor_with_runs_on_one_machine_is_named_by_it():
    uses = {"e": [ap.RunUse("Ingenuity", "computer", ago(days=2)),
                  ap.RunUse("ingenuity", "computer", ago(days=1)),
                  ap.RunUse(None, None, ago(days=1))]}
    p = places([Row("e", last_used_at=ago(days=20))], uses)["e"]
    assert p["name"] == "Claude Code on Ingenuity"
    assert p["detail"] == "Computer, Claude Code"
    assert p["offer"] is True, "a run counts as a use, not only the token refresh"


def test_two_machines_fall_back_to_the_date():
    uses = {"e": [ap.RunUse("A", None, ago(days=1)), ap.RunUse("B", None, ago(days=1))]}
    assert places([Row("e", last_used_at=ago(days=1))], uses)["e"]["name"].endswith("signed in 21 Nov 2026")


def test_an_editor_idle_for_14_days_is_not_offered():
    p = places([Row("e", last_used_at=ago(days=14, seconds=1)), Row("f", last_used_at=ago(days=14))])
    assert p["e"]["offer"] is False and p["f"]["offer"] is True


def test_a_sign_in_without_the_write_scope_is_not_offered():
    assert places([Row("e", scopes=("projects:read",), last_used_at=ago(days=1))])["e"]["offer"] is False


def test_the_older_of_two_rows_with_one_name_is_not_offered():
    p = places([Row("old", last_used_at=ago(days=3)), Row("new", last_used_at=ago(days=1))])
    assert (p["old"]["offer"], p["new"]["offer"]) == (False, True)


def test_the_order_is_now_then_when_open_then_offline_newest_first():
    rows = [
        box("off1", "offline-old", ago(days=3)), box("off2", "offline-new", ago(hours=1)),
        Row("ed", client_name="Cursor", last_used_at=ago(days=1)),
        box("live", "live-box", ago(seconds=10)),
    ]
    p = places(rows)
    ranked = sorted((k for k in p if p[k]["offer"]), key=lambda k: p[k]["order"])
    assert ranked == ["live", "ed", "off2", "off1"]


def test_a_name_is_cut_to_60_at_a_word_and_has_no_control_character():
    p = places([box("a", "metorite \x00home " + "word " * 30, ago(seconds=5))])["a"]
    assert len(p["name"]) <= 60 and "\x00" not in p["name"] and not p["name"].endswith(" ")
    long_host = {"e": [ap.RunUse("h" * 60, None, ago(days=1))]}
    assert len(places([Row("e", last_used_at=ago(days=1))], long_host)["e"]["name"]) <= 60


def test_the_clock_is_a_parameter():
    row = [box("a", "b", datetime(2026, 1, 1, tzinfo=UTC))]
    assert ap.make_places(row, {}, datetime(2026, 1, 1, 0, 2, tzinfo=UTC))["a"]["starts"] == "now"
    assert ap.make_places(row, {}, datetime(2026, 1, 1, 0, 4, tzinfo=UTC))["a"]["starts"] == "offline"


def test_the_uses_read_is_one_query_in_the_tenant_session():
    sql = agent_access._PLACE_USES_SQL
    assert "ANY(CAST(:ids AS uuid[]))" in sql and "r.member_email = :me" in sql
    assert "r.organization_id = " in sql and "r.created_at >= :since" in sql
    assert "GROUP BY" in sql


class TestTheLabelOfAStartByAMember:
    def test_it_is_the_number_and_the_title(self):
        assert agent_runs.task_session_label(5990, "Fix the invoice total") == "#5990 Fix the invoice total"

    def test_it_is_cut_at_a_word_to_the_cap(self):
        label = agent_runs.task_session_label(5990, "Fix the invoice total for every customer of the north")
        assert len(label) <= agent_runs.AGENT_LABEL_MAX
        assert label == "#5990 Fix the invoice total for every"

    def test_it_is_cleaned(self):
        assert agent_runs.task_session_label(7, "a\x00b\n\tc​") == "#7 ab c"

    def test_one_long_word_is_cut_hard(self):
        assert len(agent_runs.task_session_label(1, "x" * 100)) == agent_runs.AGENT_LABEL_MAX

    def test_nothing_known_gives_none(self):
        assert agent_runs.task_session_label(None, "  ") is None
