"""``GET`` and ``PUT /shell/feed/prefs`` — the hermetic half (WS-58 MD-2d).

Spec: ``project-docs/specs/my_day_feed.md`` §13.3 and §16 MD-2d. The R8 half,
against a real Postgres, is ``test_my_day_prefs_r8.py``. It proves the merge,
the seed and the tenant wall. This file holds what a fake can prove honestly:

- the allowlist of three keys, and a 422 for any other key or field;
- the limits of each key (20 kinds, and 10 lines of 300 characters with
  1,500 in all);
- that a refused body writes nothing;
- that the write merges ONE key with ``jsonb_set`` and changes no other
  column of an existing row;
- that a member with no row gets the calendar seed, and a member with a row
  does not;
- that the member comes from the session, never from the body;
- that a failed read or write is a 503, never an empty answer.
"""
from __future__ import annotations

import dataclasses
import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access, get_current_user
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.routes.shell import prefs
from gateway.routes.shell.search import router


class _Result:
    def __init__(self, row: Any) -> None:
        self._row = row

    def first(self) -> Any:
        return self._row


class _FakeDB:
    """Records each statement. ``row`` is the member's stored column, or
    ``_NO_ROW`` when the member has no settings row."""

    def __init__(self, row: Any) -> None:
        self.row = row
        self.fail = False
        self.sql: list[tuple[str, dict[str, Any]]] = []
        self.spellings: list[tuple[str, Any]] = []

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> _Result:
        if self.fail:
            raise RuntimeError("database away")
        sql, p = str(stmt), dict(params or {})
        self.sql.append((sql, p))
        if sql.startswith("SELECT lower(user_id)"):
            # The digest read of each spelling, in an org with team standups.
            return _Rows(self.spellings)
        if sql.startswith("SELECT my_day_prefs"):
            return _Result(None if self.row is _NO_ROW else (self.row,))
        if sql.startswith("UPDATE user_settings"):
            # The hide switch under the other spellings (task 1209).
            return _Result(None)
        # The write. Postgres does the merge; the fake only answers a value
        # of the right shape, so the route's answer can be read.
        base = self.row if isinstance(self.row, dict) else {}
        if "pkey" not in p:
            return _Result((base,))  # one change of `setup` (SH-12a)
        return _Result(({**base, p["pkey"]: json.loads(p["pval"])},))


_NO_ROW = object()


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> _FakeDB:
    db = _FakeDB({"corrections": ["Acme mail never needs me"]})

    @asynccontextmanager
    async def _session(organization_id: Any = None):
        yield db

    monkeypatch.setattr(prefs, "_tenant_session", _session)
    db.seeded = []

    async def _seed(_db: Any, uid: str) -> dict[str, int]:
        db.seeded.append(uid)
        return {"day_start_hour": 8, "day_end_hour": 19}

    import gateway.routes.tasks.settings as settings

    monkeypatch.setattr(settings, "_seed_from_work_schedule", _seed)
    return db


def _user(email: str = "ana@alpha.example") -> UserContext:
    # No feature at all: the routes need none, as `/auth/me/shell` needs none.
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access([], roles=["member"]))


def _client(user: UserContext) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app)


def _writes(db: _FakeDB) -> list[tuple[str, dict[str, Any]]]:
    return [(s, p) for s, p in db.sql if not s.startswith("SELECT")]


def _put(body: Any, user: UserContext | None = None):
    return _client(user or _user()).put("/shell/feed/prefs", json=body)


# ── The allowlist and the limits ───────────────────────────────────────────


class TestTheAllowlist:
    def test_the_keys_are_the_spec_s(self) -> None:
        assert prefs.PREF_KEYS == ("mutes", "open_in_app", "corrections",
                                   "hide_push_details", "push_prompt", "rule_mutes",
                                   "block_notify", "setup", "calendar_offer_later",
                                   "team_digest_line_off")
        assert set(prefs._CLEAN) == set(prefs.PREF_KEYS)

    @pytest.mark.parametrize("body", [
        # Any other key is a 422 (§16 MD-2d).
        {"key": "theme", "value": []},
        {"key": "shell_prefs", "value": []},
        {"key": "Mutes", "value": []},
        {"key": 5, "value": []},
        # The body is exactly {key, value}.
        {"key": "mutes"},
        {"value": ["overdue"]},
        {"key": "mutes", "value": [], "extra": 1},
        # The body never names the member or the tenant (R5, R11).
        {"key": "mutes", "value": [], "user_id": "someone@else.example"},
        {"key": "mutes", "value": [],
         "organization_id": "00000000-0000-0000-0000-000000000001"},
        # Not an object at all.
        None,
        [],
        ["mutes", []],
        "mutes",
    ])
    def test_a_body_outside_the_allowlist_is_refused(self, fake: _FakeDB, body: Any) -> None:
        res = _put(body)
        assert res.status_code == 422, res.text
        assert fake.sql == []


_LINE = "x" * prefs.CORRECTION_MAX


class TestTheLimits:
    @pytest.mark.parametrize("key", ["mutes", "open_in_app"])
    @pytest.mark.parametrize("value", [
        "overdue",                       # a kind, not a list of kinds
        None,
        [1],
        ["overdue", None],
        ["weather"],                     # not a kind of the registry
        ["overdue", "OVERDUE"],
        ["overdue"] * (prefs.MAX_KINDS + 1),
    ])
    def test_a_bad_list_of_kinds_is_refused(self, fake: _FakeDB, key: str, value: Any) -> None:
        res = _put({"key": key, "value": value})
        assert res.status_code == 422, res.text
        assert fake.sql == []

    @pytest.mark.parametrize("value", [
        "one line",                      # a line, not a list of lines
        None,
        [3],
        [""],
        ["   "],
        ["x" * (prefs.CORRECTION_MAX + 1)],
        ["a"] * (prefs.MAX_CORRECTIONS + 1),
        # Six lines of 300 hold 1,800 characters, more than the 1,500 cap.
        [_LINE] * 6,
        ["a line\nwith a break"],
        ["a NUL \x00 here"],
    ])
    def test_bad_corrections_are_refused(self, fake: _FakeDB, value: Any) -> None:
        res = _put({"key": "corrections", "value": value})
        assert res.status_code == 422, res.text
        assert fake.sql == []

    def test_a_lone_surrogate_is_refused_before_postgres(self, fake: _FakeDB) -> None:
        """A JS ``slice()`` through an emoji leaves half of it. jsonb refuses
        a lone surrogate, so the route must refuse it first, or it answers 503
        and not 422. The body is raw bytes, because httpx cannot encode it."""
        raw = b'{"key": "corrections", "value": ["half an emoji \\ud83d"]}'
        res = _client(_user()).put("/shell/feed/prefs", content=raw,
                                   headers={"Content-Type": "application/json"})
        assert res.status_code == 422, res.text
        assert fake.sql == []

    def test_each_limit_admits_its_own_edge(self, fake: _FakeDB) -> None:
        kinds = sorted(prefs.feed_kinds())
        many = (kinds * prefs.MAX_KINDS)[:prefs.MAX_KINDS]
        assert _put({"key": "mutes", "value": many}).status_code == 200
        assert _put({"key": "open_in_app", "value": many}).status_code == 200
        five = [_LINE] * (prefs.CORRECTIONS_CLIP // prefs.CORRECTION_MAX)
        assert sum(map(len, five)) == prefs.CORRECTIONS_CLIP
        assert _put({"key": "corrections", "value": five}).status_code == 200
        ten = ["a"] * prefs.MAX_CORRECTIONS
        assert _put({"key": "corrections", "value": ten}).status_code == 200
        assert _put({"key": "mutes", "value": []}).status_code == 200

    def test_the_kinds_are_the_base_table_s(self) -> None:
        # MD-3c: the kinds are the rows of `feed_rank.BASE`, so a member may
        # mute an MD-3 kind while its provider is dark or not built yet.
        from gateway.routes.shell import feed_rank, needs

        every = set().union(*(p.kinds for p in needs.REGISTRY.values()))
        assert every <= prefs.feed_kinds() == set(feed_rank.BASE)
        # The Calendar kinds are feed-only, and a member may mute them too.
        assert {"block_soon", "overdue", "colleague_out", "agent_asks"} <= prefs.feed_kinds()
        # §5.9 item 10.6: the table holds exactly the cap. 20 after MD-3,
        # 21 since WS-53 CRM-Q28 added `digest_ready`, 22 since WS-53
        # CRM-Q32-4 added `crm_open_questions`, 23 since WS-61 KB-9a
        # added `kb_gap`, 25 since WS-61 KB-9b added `doc_needs_review`
        # 26 after KB-9b slice 2, and 29 since WS-66 RM-2 added the three
        # reminder kinds (§5.9 item 10.6: a ticket that adds a kind raises the cap).
        # 32 since AO-2 added `provider_alert`, 33 since WS-STU I8b-1b added
        # `connection_ask`, and 34 since IDLE-6d added `idle_work`.
        # 35 since STU-E9c-1 added `timer_soon`, 36 since WS-STU I10a-2b
        # added `connection_broken`, and 37 since CRM-FORMS S8 added `form_record`.
        # 38 since LCJ-5 added `connection_attention`, 39 since PW-1 added
        # `followup_offer`, 40 since CRM-M7 added `deals_waiting`, 41
        # since CSY-12 added `server_down`, 42 since ORG-USAGE-4a added `usage_week`,
        # 43 since BRAIN-11 added `record_late`, 44 since WN-5 added `email_notify`,
        # 45 since NDG-2 added `agent_ask_expired`, and 46 since WN-6 added
        # `whatsapp_invite`.
        assert prefs.MAX_KINDS == 46 == len(prefs.feed_kinds())

    def test_a_list_keeps_its_order_and_loses_its_repeats(self, fake: _FakeDB) -> None:
        res = _put({"key": "mutes", "value": ["block_soon", "overdue", "block_soon"]})
        assert res.status_code == 200
        [(_, params)] = _writes(fake)
        assert json.loads(params["pval"]) == ["block_soon", "overdue"]

    def test_a_correction_is_stored_trimmed(self, fake: _FakeDB) -> None:
        _put({"key": "corrections", "value": ["  Acme mail never needs me  "]})
        [(_, params)] = _writes(fake)
        assert json.loads(params["pval"]) == ["Acme mail never needs me"]


# ── The write merges one key ───────────────────────────────────────────────


class TestTheMerge:
    def test_the_write_merges_one_key_with_jsonb_set(self, fake: _FakeDB) -> None:
        res = _put({"key": "mutes", "value": ["overdue"]})
        assert res.status_code == 200, res.text
        [(sql, params)] = _writes(fake)
        assert (params["pkey"], json.loads(params["pval"])) == ("mutes", ["overdue"])
        update = sql.split("DO UPDATE SET", 1)[1]
        # The existing column is the base of the merge, never replaced.
        assert update.lstrip().startswith("my_day_prefs = jsonb_set(")
        assert "user_settings.my_day_prefs" in update
        assert "EXCLUDED.my_day_prefs" not in update
        # An existing row changes in `my_day_prefs` only.
        assert "shell_prefs" not in sql
        assert "day_start_hour" not in update
        # The tenant is the bound one, and the conflict key is 239's.
        assert "current_setting('app.tenant_id', true)" in sql
        assert "ON CONFLICT (organization_id, user_id)" in sql

    def test_the_answer_keeps_the_other_keys(self, fake: _FakeDB) -> None:
        res = _put({"key": "mutes", "value": ["overdue"]})
        assert res.json() == {"corrections": ["Acme mail never needs me"],
                              "mutes": ["overdue"]}

    def test_a_member_with_a_row_gets_no_seed(self, fake: _FakeDB) -> None:
        _put({"key": "mutes", "value": ["overdue"]})
        [(_, params)] = _writes(fake)
        assert fake.seeded == []
        assert "day_start_hour" not in params

    def test_a_member_with_no_row_gets_the_calendar_seed(self, fake: _FakeDB) -> None:
        fake.row = _NO_ROW
        res = _put({"key": "open_in_app", "value": ["needs_reply"]})
        assert res.status_code == 200, res.text
        [(sql, params)] = _writes(fake)
        assert fake.seeded == ["ana@alpha.example"]
        assert (params["day_start_hour"], params["day_end_hour"]) == (8, 19)
        insert = sql.split("ON CONFLICT", 1)[0]
        assert "day_start_hour" in insert and "my_day_prefs" in insert
        assert "jsonb_build_object(" in insert
        assert res.json() == {"open_in_app": ["needs_reply"]}

    def test_a_null_column_merges_as_an_empty_object(self, fake: _FakeDB) -> None:
        fake.row = None
        res = _put({"key": "corrections", "value": ["Newsletters never need me"]})
        assert res.status_code == 200
        assert fake.seeded == []
        assert res.json() == {"corrections": ["Newsletters never need me"]}


# ── The member and the failures ────────────────────────────────────────────


class TestTheMember:
    def test_the_member_is_the_session_s(self, fake: _FakeDB) -> None:
        _put({"key": "mutes", "value": []}, _user("bo@alpha.example"))
        assert {p["uid"] for _, p in fake.sql} == {"bo@alpha.example"}

    def test_no_session_address_is_a_401(self, fake: _FakeDB) -> None:
        assert _put({"key": "mutes", "value": []}, _user("")).status_code == 401
        res = _client(_user("")).get("/shell/feed/prefs")
        assert res.status_code == 401
        assert fake.sql == []

    def test_a_failed_write_is_a_503(self, fake: _FakeDB) -> None:
        fake.fail = True
        assert _put({"key": "mutes", "value": ["overdue"]}).status_code == 503


class TestTheRead:
    def test_no_row_reads_as_an_empty_object(self, fake: _FakeDB) -> None:
        fake.row = _NO_ROW
        assert _client(_user()).get("/shell/feed/prefs").json() == {}

    def test_a_null_column_reads_as_an_empty_object(self, fake: _FakeDB) -> None:
        fake.row = None
        assert _client(_user()).get("/shell/feed/prefs").json() == {}

    def test_an_absent_key_stays_absent(self, fake: _FakeDB) -> None:
        res = _client(_user()).get("/shell/feed/prefs")
        assert res.status_code == 200
        assert res.json() == {"corrections": ["Acme mail never needs me"]}

    def test_the_read_drops_what_it_does_not_know(self, fake: _FakeDB) -> None:
        fake.row = {"mutes": ["overdue", "gone_kind", 7], "open_in_app": "x",
                    "corrections": ["one", 2], "theme": "dark"}
        assert _client(_user()).get("/shell/feed/prefs").json() == {
            "mutes": ["overdue"], "corrections": ["one"]}

    def test_a_json_string_column_reads_too(self, fake: _FakeDB) -> None:
        fake.row = json.dumps({"mutes": ["block_soon"]})
        assert _client(_user()).get("/shell/feed/prefs").json() == {"mutes": ["block_soon"]}

    def test_a_failed_read_is_a_503_never_empty(self, fake: _FakeDB) -> None:
        fake.fail = True
        res = _client(_user()).get("/shell/feed/prefs")
        assert res.status_code == 503


class TestRuleMutes:
    """BR-5: ``rule_mutes`` is a list of exception rule ids."""

    def test_a_list_of_rules_is_written_deduplicated(self, fake: _FakeDB) -> None:
        res = _put({"key": "rule_mutes", "value": ["agent_asks", "agent_asks"]})
        assert res.status_code == 200, res.text
        [(_, params)] = _writes(fake)
        assert json.loads(params["pval"]) == ["agent_asks"]

    @pytest.mark.parametrize("value", [["nope"], "agent_asks", [1], None, {"a": 1},
                                       ["agent_asks", "agent_asks", "approval_waiting",
                                        "block_soon_asked", "source_sync_failed", "x"]])
    def test_a_bad_value_is_422(self, fake: _FakeDB, value: Any) -> None:
        assert _put({"key": "rule_mutes", "value": value}).status_code == 422

    def test_the_read_drops_an_unknown_rule(self) -> None:
        got = prefs.stored_prefs({"rule_mutes": ["agent_asks", "gone", 3]})
        assert got == {"rule_mutes": ["agent_asks"]}


class TestHidePushDetails:
    """WS-66 RE-9a: ``hide_push_details`` is a boolean, written and read back."""

    @pytest.mark.parametrize("value", [True, False])
    def test_the_flag_is_written_and_read_back(self, fake: _FakeDB, value: bool) -> None:
        res = _put({"key": "hide_push_details", "value": value})
        assert res.status_code == 200, res.text
        assert res.json()["hide_push_details"] is value
        [(_, params)] = [w for w in _writes(fake) if "pkey" in w[1]]
        assert (params["pkey"], json.loads(params["pval"])) == ("hide_push_details", value)
        # The same value goes to every other spelling of the address (1209).
        [(other_sql, other)] = [w for w in _writes(fake) if "pkey" not in w[1]]
        assert "lower(user_id) = lower(:uid)" in other_sql and "user_id <> :uid" in other_sql
        assert json.loads(other["pval"]) is value
        assert other["okey"] == "hide_push_details"
        # The other keys stay in the answer.
        assert res.json()["corrections"] == ["Acme mail never needs me"]
        fake.row = {"hide_push_details": value}
        assert _client(_user()).get("/shell/feed/prefs").json() == {"hide_push_details": value}

    @pytest.mark.parametrize("value", [1, 0, "true", "false", None, [], ["x"], {}])
    def test_a_value_that_is_not_a_boolean_is_refused(self, fake: _FakeDB, value: Any) -> None:
        res = _put({"key": "hide_push_details", "value": value})
        assert res.status_code == 422, res.text
        assert fake.sql == []

    def test_a_stored_value_of_the_wrong_shape_drops_from_the_read(self, fake: _FakeDB) -> None:
        fake.row = {"hide_push_details": "yes"}
        assert _client(_user()).get("/shell/feed/prefs").json() == {}


class TestPushPrompt:
    """WS-OB OB-8: ``push_prompt`` is an object of three times and ``never``."""

    _NOW = "2026-10-30T09:00:00+05:30"

    def test_the_object_is_written_and_read_back(self, fake: _FakeDB) -> None:
        value = {"snoozed_until": "2027-01-01T00:00:00Z", "last_shown_at": self._NOW,
                 "denied_seen_at": self._NOW, "never": True}
        res = _put({"key": "push_prompt", "value": value})
        assert res.status_code == 200, res.text
        [(_, params)] = _writes(fake)
        assert (params["pkey"], json.loads(params["pval"])) == ("push_prompt", value)
        fake.row = {"push_prompt": value}
        assert _client(_user()).get("/shell/feed/prefs").json() == {"push_prompt": value}

    def test_an_unknown_field_drops(self, fake: _FakeDB) -> None:
        res = _put({"key": "push_prompt",
                    "value": {"never": False, "evil": "x", "last_shown_at": self._NOW}})
        assert res.status_code == 200, res.text
        [(_, params)] = _writes(fake)
        assert json.loads(params["pval"]) == {"never": False, "last_shown_at": self._NOW}

    @pytest.mark.parametrize("value", [
        None, [], "x", 1, True,
        {"last_shown_at": "2026-10-30T09:00:00"},     # no offset
        {"snoozed_until": "2026-10-30"},               # no offset
        {"denied_seen_at": "not a time"},
        {"snoozed_until": 5},
        {"never": 1}, {"never": "true"}, {"never": None},
    ])
    def test_a_bad_value_is_refused(self, fake: _FakeDB, value: Any) -> None:
        res = _put({"key": "push_prompt", "value": value})
        assert res.status_code == 422, res.text
        assert fake.sql == []

    def test_a_snooze_over_366_days_ahead_is_refused(self, fake: _FakeDB) -> None:
        from datetime import UTC, datetime, timedelta

        far = (datetime.now(UTC) + timedelta(days=367)).isoformat()
        near = (datetime.now(UTC) + timedelta(days=365)).isoformat()
        assert _put({"key": "push_prompt", "value": {"snoozed_until": far}}).status_code == 422
        assert _put({"key": "push_prompt", "value": {"snoozed_until": near}}).status_code == 200

    def test_a_stored_value_of_the_wrong_shape_drops_from_the_read(self, fake: _FakeDB) -> None:
        for bad in ("yes", {"never": "yes"}, {"last_shown_at": "2026-10-30T09:00:00"}):
            fake.row = {"push_prompt": bad}
            assert _client(_user()).get("/shell/feed/prefs").json() == {}


class TestSetup:
    """WS-OB OB-1b: ``setup`` is the state of the Get started card."""

    _AT = "2026-11-02T10:00:00Z"

    def test_the_object_is_written_and_read_back(self, fake: _FakeDB) -> None:
        value = {"hidden_at": self._AT, "done_seen_at": None,
                 "skipped": {"first_project": self._AT}}
        res = _put({"key": "setup", "value": value})
        assert res.status_code == 200, res.text
        [(_, params)] = _writes(fake)
        assert (params["pkey"], json.loads(params["pval"])) == ("setup", value)
        fake.row = {"setup": value}
        assert _client(_user()).get("/shell/feed/prefs").json() == {"setup": value}

    def test_a_missing_field_is_null_and_the_marks_are_empty(self, fake: _FakeDB) -> None:
        assert _put({"key": "setup", "value": {}}).status_code == 200
        [(_, params)] = _writes(fake)
        assert json.loads(params["pval"]) == {"hidden_at": None, "done_seen_at": None, "skipped": {}}

    def test_every_step_of_the_registry_may_be_skipped(self, fake: _FakeDB) -> None:
        from gateway.setup_status import START, rows_of

        marks = {s.id: self._AT for s in rows_of(START)}
        assert _put({"key": "setup", "value": {"skipped": marks}}).status_code == 200

    @pytest.mark.parametrize("value", [
        None, [], "x", 1, True,
        {"evil": 1},                                    # an unknown field
        {"hidden_at": "2026-11-02T10:00:00"},           # no offset
        {"hidden_at": 5},
        {"done_seen_at": "not a time"},
        {"skipped": []},
        {"skipped": {"no_such_step": "2026-11-02T10:00:00Z"}},
        {"skipped": {"first_project": None}},
        {"skipped": {"first_project": "2026-11-02T10:00:00"}},
    ])
    def test_a_bad_value_is_refused(self, fake: _FakeDB, value: Any) -> None:
        res = _put({"key": "setup", "value": value})
        assert res.status_code == 422, res.text
        assert fake.sql == []

    def test_the_marks_are_bounded(self, fake: _FakeDB) -> None:
        marks = {f"s{i}": self._AT for i in range(prefs.SETUP_MAX_SKIPPED + 1)}
        assert _put({"key": "setup", "value": {"skipped": marks}}).status_code == 422

    def test_a_stored_value_of_the_wrong_shape_drops_from_the_read(self, fake: _FakeDB) -> None:
        for bad in ("yes", {"hidden_at": "2026-11-02T10:00:00"}):
            fake.row = {"setup": bad}
            assert _client(_user()).get("/shell/feed/prefs").json() == {}

    def test_a_stored_step_that_left_the_registry_drops_alone(self, fake: _FakeDB) -> None:
        fake.row = {"setup": {"hidden_at": None, "done_seen_at": None,
                              "skipped": {"gone": self._AT, "first_project": self._AT}}}
        got = _client(_user()).get("/shell/feed/prefs").json()
        assert got == {"setup": {"hidden_at": None, "done_seen_at": None,
                                 "skipped": {"first_project": self._AT}}}

    def test_the_read_drops_an_unknown_field_and_keeps_the_known_ones(self, fake: _FakeDB) -> None:
        fake.row = {"setup": {"hidden_at": self._AT, "done_seen_at": None,
                              "skipped": {"first_project": self._AT}, "later_field": 1}}
        got = _client(_user()).get("/shell/feed/prefs").json()
        assert got == {"setup": {"hidden_at": self._AT, "done_seen_at": None,
                                 "skipped": {"first_project": self._AT}}}

    def test_the_write_stays_strict_on_an_unknown_field(self, fake: _FakeDB) -> None:
        res = _put({"key": "setup", "value": {"hidden_at": self._AT, "later_field": 1}})
        assert res.status_code == 422, res.text
        assert fake.sql == []



# ── CE-10h (task 5908): the calendar offers put off with "Later" ────────────


class TestCalendarOfferLater:
    def test_a_list_of_offers_is_stored_in_lower_case_once(self, fake: _FakeDB) -> None:
        res = _put({"key": "calendar_offer_later",
                    "value": ["Google:Jane@Acme.test", "outlook:jane@acme.test",
                              "google:jane@acme.test"]})
        assert res.status_code == 200, res.text
        (_sql, params), = _writes(fake)
        assert json.loads(params["pval"]) == ["google:jane@acme.test", "outlook:jane@acme.test"]

    @pytest.mark.parametrize("value", [
        "google:jane@acme.test",            # not a list
        [5],
        ["jane@acme.test"],                 # no provider
        ["imap:jane@acme.test"],            # not a calendar provider
        ["google:jane"],                    # not an address
        ["google:jane @acme.test"],
        ["google:a@b@c.test"],
        ["google:x@y.test"] * (prefs.OFFER_LATER_MAX + 1),
    ])
    def test_a_bad_list_is_refused(self, fake: _FakeDB, value: Any) -> None:
        res = _put({"key": "calendar_offer_later", "value": value})
        assert res.status_code == 422, res.text
        assert fake.sql == []

    def test_the_read_drops_a_bad_entry_and_keeps_the_rest(self) -> None:
        out = prefs.stored_prefs({"calendar_offer_later": ["google:a@b.test", "bad", 3,
                                                            "OUTLOOK:A@B.TEST"]})
        assert out["calendar_offer_later"] == ["google:a@b.test", "outlook:a@b.test"]


# ── CH-TEAM-3a (task 6434): the digest line of a member ─────────────────────


class _Rows:
    def __init__(self, rows: list[tuple[str, Any]]) -> None:
        self._rows = rows

    def all(self) -> list[tuple[str, Any]]:
        return self._rows


class _PrefsRowsDB:
    """Answers the read of ``digest_lines_off`` with fixed rows."""

    def __init__(self, rows: list[tuple[str, Any]], fail: bool = False) -> None:
        self.rows = rows
        self.fail = fail
        self.sql: list[tuple[str, dict[str, Any]]] = []

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> _Rows:
        if self.fail:
            raise RuntimeError("database away")
        self.sql.append((str(stmt), dict(params or {})))
        return _Rows(self.rows)


class TestTeamDigestLineOff:
    """CH-TEAM-3a: ``team_digest_line_off`` is a strict boolean on write, and
    the digest reader fails closed."""

    @pytest.mark.parametrize("value", [True, False])
    def test_the_route_takes_the_key_and_reads_it_back(self, fake: _FakeDB,
                                                       value: bool) -> None:
        res = _put({"key": "team_digest_line_off", "value": value})
        assert res.status_code == 200, res.text
        assert res.json()["team_digest_line_off"] is value
        [(_, params)] = [w for w in _writes(fake) if "pkey" in w[1]]
        assert (params["pkey"], json.loads(params["pval"])) == ("team_digest_line_off", value)
        assert res.json()["corrections"] == ["Acme mail never needs me"]
        fake.row = {"team_digest_line_off": value}
        assert _client(_user()).get("/shell/feed/prefs").json() == {
            "team_digest_line_off": value}

    @pytest.mark.parametrize("value", [True, False])
    def test_the_write_goes_to_each_other_spelling(self, fake: _FakeDB, value: bool) -> None:
        """Review P2-1: the read takes the union of every spelling, so a
        ``true`` under ``Ana@`` outvotes a ``false`` under ``ana@``. The write
        puts the value under each other spelling first, in the bound org."""
        res = _put({"key": "team_digest_line_off", "value": value},
                   _user("Ana@Alpha.example"))
        assert res.status_code == 200, res.text
        writes = _writes(fake)
        [(other_sql, other)] = [w for w in writes if "pkey" not in w[1]]
        assert other_sql.startswith("UPDATE user_settings")
        assert "lower(user_id) = lower(:uid)" in other_sql and "user_id <> :uid" in other_sql
        assert "ARRAY[CAST(:okey AS text)]" in other_sql
        assert "organization_id = CAST(NULLIF(current_setting('app.tenant_id'" in other_sql
        assert other == {"uid": "Ana@Alpha.example", "okey": "team_digest_line_off",
                         "pval": json.dumps(value)}
        # The other spellings go first, so two PUTs cannot deadlock.
        assert writes.index((other_sql, other)) == 0

    @pytest.mark.parametrize("key, value", [("mutes", ["overdue"]), ("block_notify", True)])
    def test_another_key_writes_one_row_only(self, fake: _FakeDB, key: str,
                                             value: Any) -> None:
        assert _put({"key": key, "value": value}).status_code == 200
        assert not [w for w in _writes(fake) if w[0].startswith("UPDATE")]

    @pytest.mark.parametrize("value", [1, 0, "true", "false", None, [], {}])
    def test_the_write_takes_a_strict_boolean(self, fake: _FakeDB, value: Any) -> None:
        res = _put({"key": "team_digest_line_off", "value": value})
        assert res.status_code == 422, res.text
        assert fake.sql == []

    @pytest.mark.parametrize("value", [True, "true", "TRUE ", "1", 1, 1.0, 2, "yes", "on"])
    def test_each_truthy_spelling_hides_the_line(self, value: Any) -> None:
        assert prefs.digest_line_off({"team_digest_line_off": value}) is True
        assert prefs.digest_line_off(json.dumps({"team_digest_line_off": value})) is True

    @pytest.mark.parametrize("raw", [
        None, "", "not json", [], 5, {}, {"team_digest_line_off": False},
        {"team_digest_line_off": 0}, {"team_digest_line_off": "false"},
        {"team_digest_line_off": None}, {"team_digest_line_off": ["true"]},
        {"other": True},
    ])
    def test_no_explicit_true_keeps_the_line(self, raw: Any) -> None:
        assert prefs.digest_line_off(raw) is False

    async def test_one_true_under_any_spelling_hides_the_line(self) -> None:
        db = _PrefsRowsDB([("ana@alpha.example", {"team_digest_line_off": False}),
                           ("ana@alpha.example", {"team_digest_line_off": "true"}),
                           ("ben@alpha.example", {"team_digest_line_off": False}),
                           ("cy@alpha.example", "not json")])
        off = await prefs.digest_lines_off(
            db, ["Ana@Alpha.example", "ben@alpha.example", "cy@alpha.example"])
        assert off == frozenset({"ana@alpha.example"})
        [(sql, params)] = db.sql
        assert "organization_id = " in sql and "lower(user_id) = ANY" in sql
        assert params == {"uids": ["ana@alpha.example", "ben@alpha.example",
                                   "cy@alpha.example"]}

    async def test_a_read_error_raises_so_the_digest_hides_each_line(self) -> None:
        with pytest.raises(RuntimeError):
            await prefs.digest_lines_off(_PrefsRowsDB([], fail=True), ["ana@alpha.example"])

    async def test_no_member_reads_nothing(self) -> None:
        db = _PrefsRowsDB([])
        assert await prefs.digest_lines_off(db, ["", "  "]) == frozenset()
        assert db.sql == []


#: The three lists that the gate of a team standup reads.
_GATE_FLAGS = ("team_channels_orgs", "decisions_orgs", "workflow_unattended_orgs")
_ORG_ON = "11111111-1111-1111-1111-111111111111"
_ORG_OFF = "22222222-2222-2222-2222-222222222222"


def _open_orgs(monkeypatch: pytest.MonkeyPatch, **lists: str) -> None:
    from acb_common import get_settings

    for name in _GATE_FLAGS:
        monkeypatch.setattr(get_settings(), name, lists.get(name, _ORG_ON), raising=False)


def _read_as(org: str | None, email: str = "ana@alpha.example", query: str = ""):
    user = dataclasses.replace(_user(email), organization_id=org)
    return _client(user).get(f"/shell/feed/prefs{query}")


class TestTeamDigestOpen:
    """CH-TEAM-3c-1: the GET says when My Profile may draw the switch."""

    def test_an_open_org_reads_true_beside_the_stored_keys(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _open_orgs(monkeypatch)
        fake.row = {"team_digest_line_off": False}
        assert _read_as(_ORG_ON).json() == {
            "team_digest_line_off": False, "team_digest_open": True}
        assert _writes(fake) == []

    def test_a_member_with_no_row_reads_true_too(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _open_orgs(monkeypatch)
        fake.row = _NO_ROW
        assert _read_as(_ORG_ON).json() == {"team_digest_open": True}

    def test_another_spelling_that_hides_the_line_reads_as_off(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The digest takes each spelling, so the switch must not say "shown"."""
        _open_orgs(monkeypatch)
        fake.row = {}
        fake.spellings = [("ana@alpha.example", {"team_digest_line_off": "true"})]
        assert _read_as(_ORG_ON, "Ana@Alpha.example").json() == {
            "team_digest_open": True, "team_digest_line_off": True}
        [params] = [p for s, p in fake.sql if s.startswith("SELECT lower(user_id)")]
        assert params == {"uids": ["ana@alpha.example"]}

    def test_an_org_that_is_off_gets_no_key(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The answer of an off org does not change, and no more SQL runs. The
        query names an open org, and the route does not read it (R5)."""
        _open_orgs(monkeypatch)
        fake.row = {"team_digest_line_off": True}
        for org in (_ORG_OFF, None, ""):
            fake.sql.clear()
            res = _read_as(org, query=f"?organization_id={_ORG_ON}")
            assert res.json() == {"team_digest_line_off": True}
            assert [s for s, _ in fake.sql if s.startswith("SELECT lower(user_id)")] == []
        assert prefs.team_digest_open(_ORG_OFF) is False

    @pytest.mark.parametrize("flag", _GATE_FLAGS)
    def test_each_of_the_three_lists_must_hold_the_org(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch, flag: str,
    ) -> None:
        _open_orgs(monkeypatch, **{flag: ""})
        assert prefs.team_digest_open(_ORG_ON) is False
        assert "team_digest_open" not in _read_as(_ORG_ON).json()

    def test_a_fault_of_the_gate_reads_as_off(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from gateway.routes.workflows import channel_post

        def _broken(_org: Any) -> bool:
            raise RuntimeError("no settings")

        monkeypatch.setattr(channel_post, "org_allowed", _broken)
        res = _read_as(_ORG_ON)
        assert res.status_code == 200
        assert "team_digest_open" not in res.json()

    def test_the_put_never_takes_the_key(self, fake: _FakeDB) -> None:
        assert _put({"key": "team_digest_open", "value": True}).status_code == 422
        assert fake.sql == []


class TestSetupOneChange:
    """SH-12a: ``{key: "setup", change}`` merges one item. The R8 half proves
    the merge. This half proves what the route refuses and what it sends."""

    _AT = "2026-11-02T10:00:00Z"

    def _change(self, **change: Any):
        return _put({"key": "setup", "change": change})

    @staticmethod
    def _ahead(**delta: int) -> str:
        return (datetime.now(UTC) + timedelta(**delta)).isoformat()

    @pytest.mark.parametrize(("field", "item"), [
        ("hidden_at", None), ("done_seen_at", None),
        ("skipped", "first_project"), ("snoozed_until", "first_project"),
    ])
    @pytest.mark.parametrize("clear", [False, True])
    def test_one_statement_writes_one_field(
        self, fake: _FakeDB, field: str, item: str | None, clear: bool,
    ) -> None:
        value = None if clear else self._ahead(days=7)
        change = {"field": field, "value": value} | ({"item": item} if item else {})
        res = self._change(**change)
        assert res.status_code == 200, res.text
        inserts = [(s, p) for s, p in _writes(fake) if s.startswith("INSERT")]
        [(sql, params)] = inserts
        assert "ON CONFLICT (organization_id, user_id) DO UPDATE" in sql
        assert "EXCLUDED" not in sql
        assert (params["field"], json.loads(params["val"])) == (field, value)
        assert params["uid"] == "ana@alpha.example"
        assert params.get("item") == item
        # A clear of an item, and each snooze, reach the other spellings of the address.
        others = [s for s, _ in _writes(fake) if s.startswith("UPDATE")]
        assert len(others) == (1 if item and (clear or field == "snoozed_until") else 0)

    @pytest.mark.parametrize("change", [
        {},
        {"field": "hidden_at"},                              # no value
        {"field": "skipped", "item": "first_project"},       # no value
        {"field": "other", "value": None},
        {"field": "hidden_at", "item": "first_project", "value": None},
        {"field": "skipped", "value": None},                 # no item
        {"field": "skipped", "item": "no_such_step", "value": None},
        {"field": "snoozed_until", "item": "no_such_step", "value": None},
        {"field": "skipped", "item": "first_project", "value": "2026-11-02T10:00:00"},
        {"field": "hidden_at", "value": 5},
        {"field": "hidden_at", "value": None, "extra": 1},
        {"field": "snoozed_until", "item": "first_project", "value": "2020-01-01T00:00:00Z"},
        # Python reads this as a time, and jsonb refuses it.
        {"field": "hidden_at", "value": "2027-01-05\x0010:00:00+00:00"},
        "hide",
    ])
    def test_a_bad_change_is_refused(self, fake: _FakeDB, change: Any) -> None:
        res = _put({"key": "setup", "change": change})
        assert res.status_code == 422, res.text
        assert fake.sql == []

    def test_a_snooze_reaches_366_days_and_no_further(self, fake: _FakeDB) -> None:
        near = self._ahead(days=365, hours=23)
        far = self._ahead(days=366, hours=1)
        assert self._change(field="snoozed_until", item="know_me", value=far).status_code == 422
        assert fake.sql == []
        assert self._change(field="snoozed_until", item="know_me", value=near).status_code == 200

    @pytest.mark.parametrize("body", [
        {"key": "mutes", "change": {"field": "hidden_at", "value": None}},
        {"key": "setup", "value": {}, "change": {"field": "hidden_at", "value": None}},
        {"key": "setup", "change": {"field": "hidden_at", "value": None},
         "user_id": "someone@else.example"},
    ])
    def test_the_body_is_key_and_change_only(self, fake: _FakeDB, body: Any) -> None:
        assert _put(body).status_code == 422
        assert fake.sql == []

    def test_a_failed_write_is_503(self, fake: _FakeDB) -> None:
        fake.fail = True
        assert self._change(field="hidden_at", value=self._AT).status_code == 503

    def test_the_read_shows_the_snoozes_of_known_steps(self, fake: _FakeDB) -> None:
        fake.row = {"setup": {"snoozed_until": {
            "first_project": self._AT, "gone": self._AT, "know_me": "soon"}}}
        got = _client(_user()).get("/shell/feed/prefs").json()
        assert got["setup"]["snoozed_until"] == {"first_project": self._AT}
