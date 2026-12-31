"""FORGE-W3 (task 5992): the place of each agent connection.

Spec ``project-docs/specs/metorite_forge.md`` §11.4. The pure function reads no
database and no clock, so each rule runs with an exact *now*. A second class
holds the label of a session that a member starts.
"""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from acb_auth import EffectiveAccess, UserContext, UserRole
from acb_common import get_settings
from gateway import agent_places as ap
from gateway.routes import agent_access
from gateway.routes.projects import agent_runs, forge_checks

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
    assert p["starts"] == "when_open" and p["starts_text"] == "Waits until you open it"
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


def test_an_editor_with_no_machine_is_hidden_when_another_row_is_offered():
    rows = [Row("a", last_used_at=ago(days=1)), Row("b", last_used_at=ago(days=2)),
            box("live", "metorite-home", ago(seconds=5))]
    p = places(rows)
    assert (p["a"]["offer"], p["b"]["offer"], p["live"]["offer"]) == (False, False, True)


def test_an_editor_with_a_machine_stays_beside_a_box():
    uses = {"a": [ap.RunUse("Ingenuity", "computer", ago(days=1))]}
    p = places([Row("a", last_used_at=ago(days=1)), box("live", "h", ago(seconds=5))], uses)
    assert p["a"]["offer"] is True


def test_editors_with_no_machine_stay_when_nothing_else_is_offered():
    p = places([Row("a", last_used_at=ago(days=1))])
    assert p["a"]["offer"] is True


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
    p = places(rows, {"ed": [ap.RunUse("Mac", None, ago(days=1))]})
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
    sql = agent_runs._PLACE_USES_SQL
    assert "ANY(CAST(:ids AS uuid[]))" in sql and "r.member_email = :me" in sql
    assert "r.organization_id = " in sql and "r.created_at >= :since" in sql
    assert "GROUP BY" in sql and "r.task_id IS NOT NULL" in sql


class TestTheSessionNameIsWorkedOutOnTheRead:
    def test_the_label_of_the_agent_comes_first(self):
        assert ap.session_name("backend-3", 5990, "Fix it") == "backend-3"

    def test_else_the_number_and_the_title(self):
        assert ap.session_name(None, 5990, "Fix the invoice total") == "#5990 Fix the invoice total"

    def test_it_is_cut_at_a_word_to_the_cap(self):
        name = ap.session_name(None, 5990, "Fix the invoice total for every customer of the north")
        assert name == "#5990 Fix the invoice total for every" and len(name) <= 40

    def test_it_is_cleaned_and_a_long_word_is_cut_hard(self):
        assert ap.session_name(" ", 7, "a\x00b\n\tc\u200b") == "#7 ab c"
        assert len(ap.session_name(None, 1, "x" * 100)) == 40

    def test_nothing_known_gives_none(self):
        assert ap.session_name(None, None, "  ") is None

    def test_a_start_by_a_member_stores_no_label(self):
        """The claim gate reads ``agent_label`` as a key, so a start never stores a name."""
        import inspect

        src = inspect.getsource(agent_runs.start_agent_run)
        assert "session_name" not in src and "task_session_label" not in src


RUNNER = ("box:runner",)


def seated(rows, seats, **kw):
    return ap.make_places(rows, {}, NOW, seats=seats, **kw)


def shown(got) -> list[str]:
    """The ids that a start screen shows, in the order of the server."""
    return sorted((i for i, p in got.items() if p["offer"]), key=lambda i: got[i]["order"])


class TestAMachineWithAForeman:
    """FORGE-8c (§11.4): a machine that runs the Foreman is one offered row."""

    def test_a_runner_token_with_a_foreman_is_offered(self) -> None:
        rows = [box("s", "vj-pc", ago(minutes=1), scopes=RUNNER)]
        assert places(rows)["s"]["offer"] is False, "with no seats, as before"
        got = seated(rows, {"s": ap.SeatUse(ago(minutes=1))})["s"]
        assert got["offer"] is True and got["name"] == "vj-pc"
        assert (got["starts"], got["starts_text"]) == ("now", "Starts right away")

    def test_a_machine_names_the_projects_with_a_folder_there(self) -> None:
        """FORGE-8f. ``[]`` says "no folder yet". A row with no Foreman has no key."""
        rows = [box("s", "vj-pc", ago(minutes=1), scopes=RUNNER), box("a", "vj-pc", ago(minutes=1))]
        got = seated(rows, {"s": ap.SeatUse(ago(minutes=1), projects=("p1", "p2"))})
        assert got["s"]["projects"] == ["p1", "p2"]
        assert "projects" not in got["a"]
        assert seated(rows, {"s": ap.SeatUse(ago(minutes=1))})["s"]["projects"] == []
        assert not any("projects" in p for p in places(rows).values()), "with no seats, as before"

    def test_a_machine_says_why_no_agent_can_start(self) -> None:
        """FORGE-8f. The key is there only with a reason, on the row of the seat."""
        rows = [box("s", "vj-pc", ago(minutes=1), scopes=RUNNER), box("a", "vj-pc", ago(minutes=1))]
        got = seated(rows, {"s": ap.SeatUse(ago(minutes=1), agent_left="signed_out")})
        assert got["s"]["agent_left"] == "signed_out"
        assert "agent_left" not in got["a"]
        assert "agent_left" not in seated(rows, {"s": ap.SeatUse(ago(minutes=1))})["s"]

    def test_the_sign_ins_of_a_report_are_read_with_care(self) -> None:
        """The report is of the machine. No list says nothing, and a row with no
        word reads ``unknown``, which refuses no start."""
        from gateway.routes.box_health import _agent_sign_ins
        from gateway.routes.projects.agent_run_starts import pick_agent

        def left(agents: object) -> str | None:
            read = _agent_sign_ins(agents)
            return None if read is None else pick_agent(None, read)[1]

        assert left(None) is None and left("odd") is None
        assert left([]) == "agent_missing" and left([7, {"signed_in": "yes"}]) == "agent_missing"
        assert left([{"agent": "claude", "signed_in": "no"}]) == "signed_out"
        assert left([{"agent": "claude"}]) == ""
        assert left([{"agent": "codex", "signed_in": "no"}, {"agent": "claude", "signed_in": "yes"}]) == ""

    def test_a_reporter_with_no_foreman_is_never_offered(self) -> None:
        rows = [box("r", "vj-pc", ago(minutes=1), scopes=RUNNER)]
        assert shown(seated(rows, {})) == []

    def test_only_a_box_with_the_runner_scope_is_a_seat(self) -> None:
        """A seat map that names another row opens nothing."""
        rows = [Row("e", scopes=RUNNER, last_used_at=ago(minutes=1)),
                box("b", "vj-pc", ago(minutes=1), scopes=("projects:read",))]
        seats = {"e": ap.SeatUse(ago(minutes=1)), "b": ap.SeatUse(ago(minutes=1))}
        assert shown(seated(rows, seats)) == []

    def test_the_foreman_decides_the_start_and_not_the_stamp(self) -> None:
        """The health reporter calls with the same token. It starts nothing."""
        rows = [box("s", "vj-pc", ago(seconds=10), scopes=RUNNER)]
        got = seated(rows, {"s": ap.SeatUse(ago(hours=3))})["s"]
        assert (got["starts"], got["starts_text"]) == ("offline", "Not connected since 10 Dec")
        assert got["offer"] is True

    @pytest.mark.parametrize("agent_name,agents", [
        ("VJ-PC", frozenset()),          # the member gave both one name
        ("my laptop", frozenset("a")),   # the token claimed an order of the seat
    ])
    def test_the_two_tokens_of_a_machine_are_one_row(self, agent_name, agents) -> None:
        """The seat stays, also when the agent token is the newer one, because a
        start on the agent token writes no start order."""
        rows = [box("a", agent_name, ago(seconds=5)),
                box("s", "vj-pc", ago(minutes=2), scopes=RUNNER),
                box("x", "other-box", ago(minutes=1))]
        got = seated(rows, {"s": ap.SeatUse(ago(minutes=2), agents)})
        assert shown(got) == ["x", "s"]
        assert shown(places(rows)) == ["a", "x"], "with no seats, as before"

    def test_a_foreman_that_is_off_for_a_moment_keeps_its_row(self) -> None:
        rows = [box("a", "vj-pc", ago(seconds=5)), box("s", "vj-pc", ago(hours=2), scopes=RUNNER)]
        assert shown(seated(rows, {"s": ap.SeatUse(ago(hours=2))})) == ["s"]

    def test_a_foreman_that_is_gone_gives_the_machine_back(self) -> None:
        """`foreman disconnect`, then `foreman connect` with no runner token."""
        rows = [box("a", "vj-pc", ago(seconds=5)), box("s", "vj-pc", ago(days=2), scopes=RUNNER)]
        assert shown(seated(rows, {"s": ap.SeatUse(ago(days=2))})) == ["a"]
        rows[0].last_used_at = ago(days=3)
        assert shown(seated(rows, {"s": ap.SeatUse(ago(days=2))})) == ["s"], "one row, always"

    @pytest.mark.parametrize("later", [timedelta(seconds=50), timedelta(hours=23)])
    def test_a_stamp_a_little_later_proves_no_use_after_the_foreman(self, later) -> None:
        """A PC that goes off stops both tokens at about one time. Each stamp
        moves about once a minute, so either one can be the later one."""
        rows = [box("a", "vj-pc", ago(days=2) + later),
                box("s", "vj-pc", ago(days=2), scopes=RUNNER)]
        assert shown(seated(rows, {"s": ap.SeatUse(ago(days=2))})) == ["s"]

    def test_each_agent_token_of_a_machine_goes(self) -> None:
        """An old agent token that nobody revoked is of the machine too. The one
        row also holds when the agent token stands for a gone Foreman."""
        rows = [box("a", "new agents", ago(seconds=5)), box("b", "old agents", ago(days=5)),
                box("s", "vj-pc", ago(days=2), scopes=RUNNER)]
        both = frozenset({"a", "b"})
        live = seated(rows, {"s": ap.SeatUse(ago(minutes=1), both)})
        assert shown(live) == ["s"]
        assert (live["a"]["same_as"], live["b"]["same_as"]) == ("s", "s")
        gone = seated(rows, {"s": ap.SeatUse(ago(days=2), both)})
        assert shown(gone) == ["a"]
        assert (gone["s"]["same_as"], gone["b"]["same_as"]) == ("a", "a")

    def test_only_a_hidden_token_of_a_known_machine_names_its_row(self) -> None:
        rows = [box("a", "vj-pc", ago(minutes=1)), box("s", "vj-pc", ago(minutes=1), scopes=RUNNER),
                box("x", "vps", ago(minutes=1))]
        got = seated(rows, {"s": ap.SeatUse(ago(minutes=1))})
        assert {i for i, p in got.items() if "same_as" in p} == {"a"}
        assert not any("same_as" in p for p in places(rows).values()), "with no seats, as before"

    def test_the_dialog_refuses_the_names_that_pair_here(self) -> None:
        """FORGE-8d-1. ``pairingName`` of ``runAgents.ts`` copies the rule of the
        name in ``make_places``. Both read these cases, so one that changes alone
        fails. Mutation: change ``NAME_MAX``, ``_plain`` or ``_cut``."""
        root = Path(__file__).resolve().parents[2]
        cases = json.loads((root / "workbench/control_plane/src/app/integrations/lib"
                            "/machineNames.json").read_text(encoding="utf-8"))
        assert len(cases) > 10
        for name, paired in cases:
            row = box("s", name, ago(minutes=1), scopes=RUNNER)
            assert places([row])["s"]["name"].lower() == paired, ascii(name)

    @pytest.mark.parametrize("agents", [frozenset(), frozenset("e")])
    def test_an_editor_sign_in_is_never_a_token_of_the_machine(self, agents) -> None:
        """FORGE-8d-1. An editor with the name of the seat, or with an id among
        the claims of the seat, stays offered and names no other row. Only a box
        token pairs. Mutation: drop ``d["box"]`` in ``_one_row_per_machine``."""
        editor = Row("e", client_name="Claude Code (claude.ai)", last_used_at=ago(minutes=1))
        uses = {"e": [ap.RunUse("vj-pc", "computer", ago(seconds=5))]}
        name = places([editor], uses)["e"]["name"]
        assert name == "Claude Code on vj-pc"
        rows = [editor, box("s", name if not agents else "vj-pc", ago(minutes=2), scopes=RUNNER)]
        got = ap.make_places(rows, uses, NOW, seats={"s": ap.SeatUse(ago(minutes=2), agents)})
        assert got["e"]["offer"] is True
        assert "same_as" not in got["e"]

    def test_an_old_seat_of_a_machine_goes_when_a_new_one_works(self) -> None:
        """A new runner token under another name, with the old one not revoked."""
        rows = [box("a", "my laptop", ago(days=9)),
                box("old", "vj-pc", ago(days=2), scopes=RUNNER),
                box("new", "vj-pc 2", ago(minutes=1), scopes=RUNNER)]
        both = frozenset("a")
        got = seated(rows, {"old": ap.SeatUse(ago(days=2), both),
                            "new": ap.SeatUse(ago(minutes=1), both)})
        assert shown(got) == ["new"]
        assert (got["old"]["same_as"], got["a"]["same_as"]) == ("new", "new")

    def test_two_live_machines_with_one_agent_token_both_stay(self) -> None:
        rows = [box("a", "agents", ago(minutes=1)),
                box("p", "vj-pc", ago(minutes=1), scopes=RUNNER),
                box("q", "vps", ago(minutes=2), scopes=RUNNER)]
        got = seated(rows, {"p": ap.SeatUse(ago(minutes=1), frozenset("a")),
                            "q": ap.SeatUse(ago(minutes=2), frozenset("a"))})
        assert shown(got) == ["p", "q"]
        assert "same_as" not in got["a"], "it is of two machines, so it names none"

    def test_the_chat_takes_the_machine(self) -> None:
        """The chat reads ``offer`` alone (``skill_projects.agent_starts``)."""
        chat = pytest.importorskip("skill_projects.agent_starts")
        rows = [box("a", "vj-pc", ago(minutes=1)), box("s", "vj-pc", ago(minutes=1), scopes=RUNNER)]

        def picked(got):
            return [p.id for r in rows if (p := chat._place_of({"id": r.id, "place": got[r.id]}))]

        assert picked(seated(rows, {"s": ap.SeatUse(ago(minutes=1))})) == ["s"]
        assert picked(places(rows)) == ["a"]


class TestTheGroups:
    """CLD-1 (§19.1): the group, the kind and the state of each place."""

    def rows(self):
        return [
            box("b1", "aroh-dev-1", ago(minutes=1)),
            box("b2", "old-box", datetime(2026, 12, 8, 9, 0, tzinfo=UTC)),
            Row("e1", last_used_at=ago(hours=1)),
            Row("e2", last_used_at=ago(hours=2)),
            Row("e3", last_used_at=ago(hours=3)),
        ]

    def uses(self):
        return {
            "e1": [ap.RunUse(host="Ingenuity", kind="computer", newest=ago(hours=1))],
            "e2": [ap.RunUse(host="vps-7", kind="server", newest=ago(hours=2))],
            "e3": [ap.RunUse(host="web", kind="cloud", newest=ago(hours=3))],
        }

    def grouped(self):
        return ap.make_places(self.rows(), self.uses(), NOW, grouped=True)

    def test_each_place_has_one_group_kind_and_state(self) -> None:
        got = {k: (p["group"], p["kind"], p["state"]) for k, p in self.grouped().items()}
        assert got == {
            "b1": ("machines", "server", "ready"),
            "b2": ("machines", "server", "asleep"),
            "e1": ("computers", "computer", "waits"),
            "e2": ("machines", "server", "waits"),
            "e3": ("cloud", "claude_cloud", "waits"),
        }

    def test_a_kind_with_no_host_still_picks_the_group(self) -> None:
        uses = {"e1": [ap.RunUse(host=None, kind="cloud", newest=ago(hours=1))]}
        got = ap.make_places([Row("e1", last_used_at=ago(hours=1))], uses, NOW, grouped=True)
        assert (got["e1"]["group"], got["e1"]["kind"]) == ("cloud", "claude_cloud")

    def test_an_editor_with_no_claim_is_a_computer(self) -> None:
        got = ap.make_places([Row("e1", last_used_at=ago(hours=1))], {}, NOW, grouped=True)
        assert (got["e1"]["group"], got["e1"]["price"]) == ("computers", None)

    def test_a_silent_box_reads_asleep(self) -> None:
        assert self.grouped()["b2"]["starts_text"] == "Asleep since 8 Dec"

    def test_off_the_place_is_as_before(self) -> None:
        plain = places(self.rows(), self.uses())
        assert plain["b2"]["starts_text"] == "Not connected since 8 Dec"
        for place in plain.values():
            assert set(place) == {"name", "detail", "starts", "starts_text", "offer", "order"}

    def test_the_flag_reader_is_per_org_and_off_by_default(self, monkeypatch) -> None:
        settings = get_settings()
        monkeypatch.setattr(settings, "forge_places_orgs", "")
        assert not forge_checks.places_allowed("org-a")
        monkeypatch.setattr(settings, "forge_places_orgs", "org-a")
        assert forge_checks.places_allowed("org-a")
        assert not forge_checks.places_allowed("org-b")
        assert not forge_checks.places_allowed(None)

    def test_a_box_that_never_connected_reads_asleep(self) -> None:
        got = ap.make_places([box("b9", "new-box", None)], {}, NOW, grouped=True)
        assert (got["b9"]["state"], got["b9"]["starts_text"]) == ("asleep", "Asleep")


@pytest.mark.asyncio
@pytest.mark.parametrize("on", [False, True])
class TestTheRoutes:
    """CLD-1: the list and the change answer with the same place, per the flag."""

    org = "11111111-1111-1111-1111-111111111111"

    def stub(self, monkeypatch, on: bool) -> UserContext:
        row = box("b1", "aroh-dev-1", ago(minutes=1))

        async def rows(*a, **kw):
            return [row]

        async def changed(*a, **kw):
            return SimpleNamespace(after=row, changed=False)

        async def nothing(*a, **kw):
            return None

        def out(r, place=None):
            return agent_access.AgentConnectionOut.model_construct(
                id=r.id,
                place=agent_access.AgentPlaceOut(**place) if place else None,
            )

        async def body(request):
            return SimpleNamespace(
                scopes=[], pinned_projects=[], left_out_projects=[], include_personal=False
            )

        monkeypatch.setattr(get_settings(), "forge_places_orgs", self.org if on else "")
        monkeypatch.setattr(agent_access, "current_tenant", lambda: self.org)
        monkeypatch.setattr(agent_access.agent_tokens, "list_connections", rows)
        monkeypatch.setattr(agent_access.agent_tokens, "update_connection_grant", changed)
        monkeypatch.setattr(agent_access, "audit_new_addresses", nothing)
        monkeypatch.setattr(agent_access, "connection_out", out)
        monkeypatch.setattr(agent_access, "_change_body", body)
        return UserContext(
            email="member@example.test",
            role=UserRole.EMPLOYEE,
            organization_id=self.org,
            access=EffectiveAccess(is_active=True),
        )

    def check(self, place: dict, on: bool) -> None:
        extra = {"group", "kind", "state", "price"}
        assert extra <= set(place) if on else not extra & set(place)

    async def places_of_both_routes(self, monkeypatch, on: bool) -> list[dict]:
        """The place of the list, and the place of the change."""
        user = self.stub(monkeypatch, on)

        class Body:
            def __init__(self, connections, **kw):
                self.connections = connections

            def model_dump(self):
                return {"connections": [{"place": c.place.model_dump()} for c in self.connections]}

        monkeypatch.setattr(agent_access, "AgentConnectionsOut", Body)
        listed = await agent_access.list_my_connections(user)
        changed = await agent_access.change_my_connection(uuid.uuid4(), None, user)
        return [json.loads(listed.body)["connections"][0]["place"],
                json.loads(changed.body)["place"]]

    async def test_the_list(self, monkeypatch, on: bool) -> None:
        self.check((await self.places_of_both_routes(monkeypatch, on))[0], on)

    @pytest.mark.parametrize("ready", ["", org])
    async def test_ready_is_there_only_with_both_flags(self, monkeypatch, on, ready) -> None:
        """FORGE-READY (§21.9), Y6. Off, a place has the keys of before."""
        monkeypatch.setattr(get_settings(), "forge_orgs", self.org)
        off = await self.places_of_both_routes(monkeypatch, on)
        assert not any({"ready", "left"} & set(p) for p in off)
        monkeypatch.setattr(get_settings(), "forge_ready_orgs", ready)
        now = await self.places_of_both_routes(monkeypatch, on)
        if not ready:
            assert now == off
            return
        for place in now:
            assert (place["ready"], place["left"]["code"]) == (False, "no_foreman")
            assert place.get("state") == ("not_ready" if on else None)
        monkeypatch.setattr(get_settings(), "forge_orgs", "")
        assert await self.places_of_both_routes(monkeypatch, on) == off

    async def test_the_change(self, monkeypatch, on: bool) -> None:
        user = self.stub(monkeypatch, on)
        answer = await agent_access.change_my_connection(uuid.uuid4(), None, user)
        place = json.loads(answer.body)["place"]
        self.check(place, on)
        assert place.get("group") == ("machines" if on else None)


class TestTheCloudPlace:
    """CLD-3a (§19.1): the row of a cloud place that has no connection."""

    def test_the_claude_cloud_row(self) -> None:
        assert ap.make_cloud_place("p-1", "claude_cloud") == {
            "cloud_place_id": "p-1", "name": "Claude cloud",
            "detail": "Your Claude plan, opens on claude.ai", "group": "cloud",
            "kind": "claude_cloud", "state": "hand_off", "starts": "when_open",
            "starts_text": "You press send", "price": None,
        }

    def test_a_kind_that_no_slice_draws_gives_no_row(self) -> None:
        """CLD-6 draws a codespace. Until then a row of that kind is left out."""
        assert ap.make_cloud_place("p-1", "codespace") is None

    def test_its_group_is_the_one_of_a_cloud_claim(self) -> None:
        row = ap.make_cloud_place("p-1", "claude_cloud")
        assert (row["group"], row["kind"]) == ap._GROUPS["cloud"]


def test_only_the_one_module_writes_the_cloud_place_table() -> None:
    """CLD-3a. The member purge builds its DELETE from ``_PersonRows``, so no
    statement text of it names the table. It sits here and not in the R8 suite,
    because a test that lists Python files is a scanner (``affected_tests.py``)."""
    write = re.compile(r"\b(INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+agent_cloud_places\b", re.I)
    root = Path(__file__).resolve().parents[2]
    found = [p.name for base in ("apps", "packages") for p in (root / base).rglob("*.py")
             if "node_modules" not in p.parts
             and write.search(p.read_text(encoding="utf-8", errors="replace"))]
    assert found == ["agent_cloud_places.py"]



class TestTheComputersOfASignIn:
    """Task 7328: one sign-in is not one computer, so the runs name them."""

    def test_one_entry_for_each_machine_by_lower_case_text_newest_first(self):
        got = ap.computers_of([
            ap.RunUse("Ingenuity", "computer", ago(days=2), live=0),
            ap.RunUse("aroh-dev-1", "server", ago(minutes=1), live=6),
            ap.RunUse("ingenuity", "computer", ago(hours=1), live=1),
        ])
        assert got == [
            {"name": "aroh-dev-1", "last_used_at": ago(minutes=1).isoformat(), "sessions": 6},
            {"name": "ingenuity", "last_used_at": ago(hours=1).isoformat(), "sessions": 1},
        ]

    def test_the_runs_with_no_machine_name_are_one_entry_with_none(self):
        got = ap.computers_of([ap.RunUse(None, None, ago(days=1)),
                               ap.RunUse(" \x00 ", None, ago(days=3), live=2)])
        assert got == [{"name": None, "last_used_at": ago(days=1).isoformat(), "sessions": 2}]

    def test_no_run_gives_no_computer(self):
        assert ap.computers_of([]) == []
