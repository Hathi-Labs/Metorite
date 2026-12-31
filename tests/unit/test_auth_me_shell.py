"""``GET`` and ``PUT /auth/me/shell`` — the hermetic half (WS-44 NS-7).

The R8 half, against a real Postgres, is ``test_auth_me_shell_r8.py``. This
file holds what a fake can prove honestly:

- the validation of a layout (unknown names, unknown keys, the caps);
- that a ``PUT`` of null resets and writes no row;
- that the routes take the member from the session and never from the body;
- that a guest with no feature reaches both routes (done-when 2);
- that a failed read is a 503, never the "never asked" layout;
- and that the gateway's names agree with the workbench's (``TestOneVocabulary``).
"""
from __future__ import annotations

import json
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common.app_manifests.shell_manifest import load_vocabulary
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.routes.admin import me
from gateway.routes.shell.intent import JOBS

ROOT = Path(__file__).resolve().parents[2]
NAV = ROOT / "workbench" / "control_plane" / "src" / "lib" / "nav.ts"
PRESETS = ROOT / "workbench" / "control_plane" / "src" / "lib" / "shell" / "presets.ts"
REGISTRY = ROOT / "workbench" / "control_plane" / "src" / "lib" / "shell" / "jobs.generated.ts"


class _Result:
    def __init__(self, row: Any) -> None:
        self._row = row

    def first(self) -> Any:
        return self._row


class _FakeDB:
    """Records each statement. ``stored`` is the member's row, if any."""

    def __init__(self, stored: Any = None, fail: bool = False) -> None:
        self.stored = stored
        self.fail = fail
        self.sql: list[tuple[str, dict[str, Any]]] = []

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> _Result:
        if self.fail:
            raise RuntimeError("database away")
        self.sql.append((str(stmt), dict(params or {})))
        if str(stmt).startswith("SELECT shell_prefs"):
            return _Result(None if self.stored is None else (self.stored,))
        return _Result(None)


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> _FakeDB:
    db = _FakeDB()

    @asynccontextmanager
    async def _session(organization_id: Any = None):
        yield db

    monkeypatch.setattr(me, "_tenant_session", _session)

    async def _seed(_db: Any, _uid: str) -> dict[str, int]:
        return {"day_start_hour": 8, "day_end_hour": 19}

    import gateway.routes.tasks.settings as settings

    monkeypatch.setattr(settings, "_seed_from_work_schedule", _seed)
    return db


def _user(email: str = "ana@alpha.example", roles: list[str] | None = None,
          perms: list[str] | None = None) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(perms or [], roles=roles or ["member"]))


def _client(user: UserContext) -> TestClient:
    app = FastAPI()
    app.include_router(me.me_router)
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app)


def _writes(db: _FakeDB) -> list[tuple[str, dict[str, Any]]]:
    return [(s, p) for s, p in db.sql if not s.startswith("SELECT")]


# ── Validation ──────────────────────────────────────────────────────────────


class TestValidation:
    @pytest.mark.parametrize("body", [
        {"preset": "ceo"},
        {"pins": ["/nowhere"]},
        {"pins": ["/"]},
        {"cardOrder": ["weather"]},
        {"newOrder": ["launch-rocket"]},
        {"answered": "maybe"},
        {"answered": "answered"},
        {"pins": ["/tasks"] * (me.MAX_PINS + 1)},
        # `known` takes the same names and the same cap as `pins`.
        {"known": ["/nowhere"]},
        {"known": ["/"]},
        {"known": ["/tasks"] * (me.MAX_PINS + 1)},
        {"known": "/tasks"},
        # The body never names the member or the tenant (R5, R11).
        {"pins": [], "user_id": "someone@else.example"},
        {"pins": [], "organization_id": "00000000-0000-0000-0000-000000000001"},
        # The nudge mark is an ISO timestamp, or null (CF-2).
        {"chat_first_message_at": "yesterday"},
        {"chat_first_message_at": 1_700_000_000},
        {"chat_first_message_at": "2026-10-21T09:00:00.000Z" + "0" * 20},
        # The tour mark takes the same rule (WS-OB GD-5a).
        {"tour_seen_at": "yesterday"},
        {"tour_seen_at": 1_700_000_000},
    ])
    def test_a_bad_layout_is_refused_and_writes_nothing(self, fake: _FakeDB, body: dict) -> None:
        res = _client(_user()).put("/auth/me/shell", json=body)
        assert res.status_code == 422, res.text
        assert fake.sql == []

    def test_a_tab_on_the_old_bundle_saves_with_the_answer_s_guide(self, fake: _FakeDB) -> None:
        """`guide` is the server's fact. An old tab spreads the whole answer
        back into its save, so the PUT drops `guide` and saves the rest. It
        is never stored. Without this every sidebar save of that tab was a
        422 until a reload."""
        for guide in (True, False):
            fake.sql.clear()
            body = {"preset": "engineer", "answered": "answered", "pins": ["/tasks"], "guide": guide}
            res = _client(_user()).put("/auth/me/shell", json=body)
            assert res.status_code == 200, res.text
            [(_, params)] = _writes(fake)
            stored = json.loads(params["shell_prefs"])
            assert "guide" not in stored
            assert stored["pins"] == ["/tasks"]

    def test_a_good_layout_is_stored_with_its_names(self, fake: _FakeDB) -> None:
        body = {"preset": "engineer", "answered": "answered",
                "pins": ["/tasks", "/tasks", "/crm"], "cardOrder": ["next"],
                "newOrder": ["capture"]}
        res = _client(_user()).put("/auth/me/shell", json=body)
        assert res.status_code == 200, res.text
        # A repeated pin is kept once. A preview pane may be stored.
        assert res.json()["pins"] == ["/tasks", "/crm"]
        [(sql, params)] = _writes(fake)
        assert "INSERT INTO user_settings" in sql
        assert json.loads(params["shell_prefs"])["preset"] == "engineer"

    def test_known_is_stored_beside_the_stars(self, fake: _FakeDB) -> None:
        body = {"preset": "engineer", "answered": "answered", "pins": ["/projects"],
                "known": ["/projects", "/chat", "/chat", "/tasks"]}
        res = _client(_user()).put("/auth/me/shell", json=body)
        assert res.status_code == 200, res.text
        assert res.json()["known"] == ["/projects", "/chat", "/tasks"]
        [(_, params)] = _writes(fake)
        assert json.loads(params["shell_prefs"])["known"] == ["/projects", "/chat", "/tasks"]

    def test_skip_is_a_stored_choice(self, fake: _FakeDB) -> None:
        res = _client(_user()).put("/auth/me/shell", json={"answered": "skipped"})
        assert res.status_code == 200
        assert res.json()["answered"] == "skipped"
        [(_, params)] = _writes(fake)
        assert json.loads(params["shell_prefs"])["answered"] == "skipped"


    def test_the_cap_of_pins_and_known_is_64(self, fake: _FakeDB) -> None:
        """PKG-Q24: install panes join the list, so the cap went from 24 to 64."""
        assert me.MAX_PINS == 64
        for key in ("pins", "known"):
            fake.sql.clear()
            res = _client(_user()).put("/auth/me/shell", json={key: ["/tasks"] * 64})
            assert res.status_code == 200, res.text
            res = _client(_user()).put("/auth/me/shell", json={key: ["/tasks"] * 65})
            assert res.status_code == 422, res.text


# ── The nudge mark (WS-62 CF-2, `chat_first_surface.md` §4.7, D-CF-7) ──────


STAMP = "2026-10-21T09:00:00.000Z"


class TestTheNudgeMark:
    def test_the_first_message_time_is_stored_and_read_back(self, fake: _FakeDB) -> None:
        fake.stored = json.dumps({"answered": "skipped"})
        body = {"answered": "skipped", "chat_first_message_at": STAMP}
        res = _client(_user()).put("/auth/me/shell", json=body)
        assert res.status_code == 200, res.text
        assert res.json()["chat_first_message_at"] == STAMP
        [(_, params)] = _writes(fake)
        assert json.loads(params["shell_prefs"])["chat_first_message_at"] == STAMP
        fake.stored = params["shell_prefs"]
        assert _client(_user()).get("/auth/me/shell").json()["chat_first_message_at"] == STAMP

    def test_a_layout_save_that_omits_the_mark_keeps_it_in_sql(self, fake: _FakeDB) -> None:
        """The welcome dialog's one write names the layout only. It must
        not bring the nudge back on every device (§4.7). The keep is ONE
        statement, so no read-then-write can race a stamp (review of #1206).
        The R8 twin proves the value against Postgres."""
        fake.stored = json.dumps({"answered": "skipped", "chat_first_message_at": STAMP})
        body = {"preset": "engineer", "answered": "answered", "pins": ["/tasks"]}
        res = _client(_user()).put("/auth/me/shell", json=body)
        assert res.status_code == 200, res.text
        [(sql, params)] = _writes(fake)
        assert ("DO UPDATE SET shell_prefs = jsonb_set(jsonb_set(jsonb_set(jsonb_set(jsonb_set(EXCLUDED.shell_prefs, "
                "ARRAY['chat_first_message_at'], "
                "COALESCE(user_settings.shell_prefs->'chat_first_message_at', "
                "CAST('null' AS jsonb)), true), ARRAY['tour_seen_at'], "
                "COALESCE(user_settings.shell_prefs->'tour_seen_at', "
                "CAST('null' AS jsonb)), true), ARRAY['buddy_hello_at'], "
                "COALESCE(user_settings.shell_prefs->'buddy_hello_at', "
                "CAST('null' AS jsonb)), true), ARRAY['crm_start_closed_at'], "
                "COALESCE(user_settings.shell_prefs->'crm_start_closed_at', "
                "CAST('null' AS jsonb)), true)") in sql
        assert sql.endswith("RETURNING shell_prefs")
        assert json.loads(params["shell_prefs"])["preset"] == "engineer"

    def test_the_mark_alone_merges_into_the_stored_layout(self, fake: _FakeDB) -> None:
        """`markChatFirstMessage` sends the key alone, so a star another
        device saved is never written over (review of #1206)."""
        fake.stored = json.dumps({"answered": "skipped", "pins": ["/tasks"]})
        res = _client(_user()).put("/auth/me/shell", json={"chat_first_message_at": STAMP})
        assert res.status_code == 200, res.text
        [(sql, params)] = _writes(fake)
        assert json.loads(params["shell_prefs"]) == {"chat_first_message_at": STAMP}
        assert ("DO UPDATE SET shell_prefs = CASE WHEN "
                "jsonb_typeof(user_settings.shell_prefs) = 'object' "
                "THEN user_settings.shell_prefs ELSE CAST('{}' AS jsonb) END "
                "|| EXCLUDED.shell_prefs") in sql
        # A member with no row yet gets one, with the calendar seed.
        assert "day_start_hour" not in params

    def test_an_explicit_null_clears_the_mark(self, fake: _FakeDB) -> None:
        fake.stored = json.dumps({"answered": "skipped", "chat_first_message_at": STAMP})
        body = {"answered": "skipped", "chat_first_message_at": None}
        res = _client(_user()).put("/auth/me/shell", json=body)
        assert res.status_code == 200, res.text
        assert res.json()["chat_first_message_at"] is None
        [(sql, params)] = _writes(fake)
        # The nudge mark is written as named. Only the omitted tour mark is
        # kept (WS-OB GD-5a).
        assert "ARRAY['chat_first_message_at']" not in sql
        assert "DO UPDATE SET shell_prefs = jsonb_set(jsonb_set(jsonb_set(jsonb_set(EXCLUDED.shell_prefs, ARRAY['tour_seen_at']" in sql
        assert json.loads(params["shell_prefs"])["chat_first_message_at"] is None

    def test_a_member_with_no_row_reads_null(self, fake: _FakeDB) -> None:
        assert _client(_user()).get("/auth/me/shell").json()["chat_first_message_at"] is None

    def test_a_stored_value_that_is_not_a_time_reads_null(self, fake: _FakeDB) -> None:
        fake.stored = json.dumps({"answered": "skipped", "chat_first_message_at": "soon"})
        assert _client(_user()).get("/auth/me/shell").json()["chat_first_message_at"] is None


# ── The tour mark (WS-OB GD-5a, `assistant_guide.md` §5.3) ─────────────────


class TestTheTourMark:
    def test_the_mark_alone_merges_and_stores_the_server_s_time(self, fake: _FakeDB) -> None:
        """`markTourSeen` sends the key alone. The server merges it, as it
        merges the nudge mark, and writes its OWN time, not the device's."""
        fake.stored = json.dumps({"answered": "skipped", "pins": ["/tasks"]})
        sent = "2001-01-01T00:00:00.000Z"
        res = _client(_user()).put("/auth/me/shell", json={"tour_seen_at": sent})
        assert res.status_code == 200, res.text
        [(sql, params)] = _writes(fake)
        written = json.loads(params["shell_prefs"])
        assert list(written) == ["tour_seen_at"]
        assert written["tour_seen_at"] != sent
        assert me._stamp(written["tour_seen_at"]) == written["tour_seen_at"]
        assert written["tour_seen_at"] > "2026-01-01"
        assert "|| EXCLUDED.shell_prefs" in sql

    def test_the_tour_mark_keeps_a_stored_time_in_sql(self, fake: _FakeDB) -> None:
        """The first start stays on the server. The R8 twin proves the value."""
        res = _client(_user()).put("/auth/me/shell", json={"tour_seen_at": STAMP})
        assert res.status_code == 200, res.text
        [(sql, _)] = _writes(fake)
        assert ("ARRAY['tour_seen_at'], COALESCE(NULLIF(user_settings.shell_prefs->'tour_seen_at', "
                "CAST('null' AS jsonb)), EXCLUDED.shell_prefs->'tour_seen_at', "
                "CAST('null' AS jsonb)), true)") in sql

    def test_the_nudge_mark_alone_still_takes_the_new_time(self, fake: _FakeDB) -> None:
        res = _client(_user()).put("/auth/me/shell", json={"chat_first_message_at": STAMP})
        assert res.status_code == 200, res.text
        [(sql, _)] = _writes(fake)
        assert "tour_seen_at" not in sql

    def test_both_marks_alone_are_one_stamp(self, fake: _FakeDB) -> None:
        body = {"chat_first_message_at": STAMP, "tour_seen_at": STAMP}
        res = _client(_user()).put("/auth/me/shell", json=body)
        assert res.status_code == 200, res.text
        [(sql, params)] = _writes(fake)
        stored = json.loads(params["shell_prefs"])
        assert set(stored) == {"chat_first_message_at", "tour_seen_at"}
        assert stored["chat_first_message_at"] == STAMP
        assert "|| EXCLUDED.shell_prefs" in sql

    def test_a_layout_save_that_names_the_tour_mark_still_keeps_the_stored_one(self, fake: _FakeDB) -> None:
        """An old tab copies the whole answer back. A layout save never writes
        ``tour_seen_at``, whether the body says null or a time."""
        for sent in (None, STAMP):
            fake.stored = json.dumps({"answered": "skipped", "tour_seen_at": STAMP})
            body = {"answered": "skipped", "chat_first_message_at": None, "tour_seen_at": sent}
            res = _client(_user()).put("/auth/me/shell", json=body)
            assert res.status_code == 200, res.text
            [(sql, params)] = _writes(fake)[-1:]
            assert "ARRAY['tour_seen_at'], COALESCE(user_settings.shell_prefs->'tour_seen_at'" in sql
            assert json.loads(params["shell_prefs"])["tour_seen_at"] is None

    def test_a_layout_save_keeps_only_the_marks_it_omits(self, fake: _FakeDB) -> None:
        """A body that names the nudge mark keeps the tour mark alone, so an
        explicit null still clears the nudge mark (CF-2)."""
        fake.stored = json.dumps({"answered": "skipped", "tour_seen_at": STAMP})
        body = {"answered": "skipped", "chat_first_message_at": None}
        res = _client(_user()).put("/auth/me/shell", json=body)
        assert res.status_code == 200, res.text
        [(sql, _)] = _writes(fake)
        assert ("DO UPDATE SET shell_prefs = jsonb_set(jsonb_set(jsonb_set(jsonb_set(EXCLUDED.shell_prefs, "
                "ARRAY['tour_seen_at'], ") in sql
        assert "ARRAY['chat_first_message_at']" not in sql

    def test_the_crm_start_mark_is_a_first_mark_of_the_server_time(self, fake: _FakeDB) -> None:
        """CRM-SET SET-2 (task 6265): "I'll set it up myself" sends the key alone.
        The server stamps its own time, and the first write wins."""
        res = _client(_user()).put("/auth/me/shell", json={"crm_start_closed_at": "2001-01-01T00:00:00Z"})
        assert res.status_code == 200, res.text
        [(sql, params)] = _writes(fake)
        stored = json.loads(params["shell_prefs"])
        assert set(stored) == {"crm_start_closed_at"}
        assert stored["crm_start_closed_at"] != "2001-01-01T00:00:00Z"
        assert "COALESCE(NULLIF(user_settings.shell_prefs->'crm_start_closed_at'" in sql

    def test_a_layout_save_never_writes_the_crm_start_mark(self, fake: _FakeDB) -> None:
        fake.stored = json.dumps({"answered": "skipped", "crm_start_closed_at": STAMP})
        body = {"answered": "skipped", "crm_start_closed_at": None}
        res = _client(_user()).put("/auth/me/shell", json=body)
        assert res.status_code == 200, res.text
        [(sql, params)] = _writes(fake)[-1:]
        assert "ARRAY['crm_start_closed_at'], COALESCE(user_settings.shell_prefs->'crm_start_closed_at'" in sql
        assert json.loads(params["shell_prefs"])["crm_start_closed_at"] is None

    def test_a_client_put_never_writes_the_hello_mark(self, fake: _FakeDB) -> None:
        """BUD-1: the hello route is the ONLY writer of ``buddy_hello_at``.
        A body of the mark alone writes nothing, so it cannot block the hello
        and cannot wipe the layout."""
        fake.stored = json.dumps({"answered": "skipped", "pins": ["/tasks"]})
        res = _client(_user()).put("/auth/me/shell", json={"buddy_hello_at": STAMP})
        assert res.status_code == 200, res.text
        assert _writes(fake) == []
        assert res.json()["buddy_hello_at"] is None
        assert res.json()["pins"] == ["/tasks"]

    def test_a_layout_save_never_writes_the_hello_mark(self, fake: _FakeDB) -> None:
        for sent in (None, STAMP):
            fake.stored = json.dumps({"answered": "skipped", "buddy_hello_at": STAMP})
            body = {"answered": "skipped", "chat_first_message_at": None, "buddy_hello_at": sent}
            res = _client(_user()).put("/auth/me/shell", json=body)
            assert res.status_code == 200, res.text
            [(sql, params)] = _writes(fake)[-1:]
            assert "ARRAY['buddy_hello_at'], COALESCE(user_settings.shell_prefs->'buddy_hello_at'" in sql
            assert json.loads(params["shell_prefs"])["buddy_hello_at"] is None

    def test_a_mark_beside_another_mark_leaves_the_hello_alone(self, fake: _FakeDB) -> None:
        res = _client(_user()).put(
            "/auth/me/shell", json={"tour_seen_at": STAMP, "buddy_hello_at": STAMP})
        assert res.status_code == 200, res.text
        [(_, params)] = _writes(fake)
        assert list(json.loads(params["shell_prefs"])) == ["tour_seen_at"]

    def test_the_read_carries_the_mark_and_drops_a_bad_one(self, fake: _FakeDB) -> None:
        fake.stored = json.dumps({"answered": "skipped", "tour_seen_at": STAMP})
        assert _client(_user()).get("/auth/me/shell").json()["tour_seen_at"] == STAMP
        fake.stored = json.dumps({"answered": "skipped", "tour_seen_at": "soon"})
        assert _client(_user()).get("/auth/me/shell").json()["tour_seen_at"] is None

    def test_the_keep_names_marks_only(self) -> None:
        with pytest.raises(ValueError):
            me._set_layout_keep(("preset",))


# ── The guide flag (WS-OB GD-5a, `assistant_guide.md` §7) ──────────────────


def _guide_orgs(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    from types import SimpleNamespace

    import acb_common.guide_flags as flags

    monkeypatch.setattr(flags, "get_settings", lambda: SimpleNamespace(guide_orgs=raw))


def _in_org(org: str | None) -> UserContext:
    return UserContext(email="ana@alpha.example", role=UserRole.EMPLOYEE,
                       organization_id=org, access=build_access([], roles=["member"]))


class TestTheGuideFlag:
    @pytest.mark.parametrize(("raw", "org", "on"), [
        ("*", "org-a", True),
        ("org-b, ORG-A", "org-a", True),
        ("org-b", "org-a", False),
        ("", "org-a", False),
        ("*", None, False),
    ])
    def test_the_read_says_guide_for_the_session_s_org(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
        raw: str, org: str | None, on: bool,
    ) -> None:
        _guide_orgs(monkeypatch, raw)
        assert _client(_in_org(org)).get("/auth/me/shell").json()["guide"] is on

    def test_the_org_comes_from_the_session_never_the_request(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _guide_orgs(monkeypatch, "org-b")
        client = _client(_in_org("org-a"))
        res = client.get("/auth/me/shell?organization_id=org-b",
                         headers={"X-Organization-Id": "org-b"})
        assert res.json()["guide"] is False

    def test_a_save_answers_with_the_flag_and_never_stores_it(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _guide_orgs(monkeypatch, "*")
        res = _client(_in_org("org-a")).put("/auth/me/shell", json={"pins": ["/tasks"]})
        assert res.status_code == 200, res.text
        assert res.json()["guide"] is True
        [(_, params)] = _writes(fake)
        assert "guide" not in json.loads(params["shell_prefs"])


# ── An install pane (WS-PKG PKG-6c-1, `package_host.md` §10) ─────────────


APP = "/apps/0f8a3c1e-field-visits"
OTHER = "/apps/77aa-not-mine"


def _host_orgs(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "package_host_orgs", raw)


def _nav(href: str, *, install_id: str | None = "i-1", source: str = "org") -> dict[str, Any]:
    return {"key": href, "source": source, "install_id": install_id,
            "needs_setup": False, "href": href, "label": "Field visits"}


class _Resolve:
    """A stand-in for ``resolve.resolve_for``. It records each call."""

    def __init__(self, nav: list[dict[str, Any]] | None = None, fail: bool = False) -> None:
        self.nav = nav if nav is not None else [_nav(APP)]
        self.fail = fail
        self.calls: list[dict[str, Any]] = []

    async def __call__(self, db: Any, *, viewer: str, can_use: Any) -> dict[str, Any]:
        self.calls.append({"db": db, "viewer": viewer, "can_use": can_use})
        if self.fail:
            raise RuntimeError("resolve away")
        return {"version": "v", "contributions": {"nav": self.nav}}


@pytest.fixture
def resolver(monkeypatch: pytest.MonkeyPatch) -> _Resolve:
    from gateway.package_host import resolve

    r = _Resolve()
    monkeypatch.setattr(resolve, "resolve_for", r)
    return r


ORG = "11111111-1111-1111-1111-111111111111"


class TestAnInstallPane:
    def test_flag_off_an_install_href_is_422_and_runs_no_sql(
        self, fake: _FakeDB, resolver: _Resolve, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _host_orgs(monkeypatch, "")
        for key in ("pins", "known"):
            res = _client(_in_org(ORG)).put("/auth/me/shell", json={key: ["/tasks", APP]})
            assert res.status_code == 422, res.text
            # The answer is the one of the system list, as before PKG-6c-1.
            [err] = res.json()["detail"]
            assert err["loc"] == [key] and err["msg"] == f"Value error, unknown pane: {APP}"
        assert fake.sql == [] and resolver.calls == []

    def test_flag_on_for_another_org_only_is_still_422(
        self, fake: _FakeDB, resolver: _Resolve, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _host_orgs(monkeypatch, "22222222-2222-2222-2222-222222222222")
        res = _client(_in_org(ORG)).put("/auth/me/shell", json={"pins": [APP]})
        assert res.status_code == 422, res.text
        assert fake.sql == [] and resolver.calls == []

    @pytest.mark.parametrize("bad", [
        "apps/x", "//evil.example/x", "/apps//x", "/apps\\x", "/\\evil",
        "/apps/x\n", "/apps/\x00x", "/apps/\x7f", "/" + "a" * 200, "", "https://evil.example",
    ])
    @pytest.mark.parametrize("raw", ["", "*"])
    def test_an_unsafe_href_is_422_in_each_mode(
        self, fake: _FakeDB, resolver: _Resolve, monkeypatch: pytest.MonkeyPatch,
        bad: str, raw: str,
    ) -> None:
        _host_orgs(monkeypatch, raw)
        for key in ("pins", "known"):
            res = _client(_in_org(ORG)).put("/auth/me/shell", json={key: [bad]})
            assert res.status_code == 422, (key, bad, res.text)
        assert fake.sql == [] and resolver.calls == []

    def test_flag_on_a_held_install_href_is_stored_and_reads_back(
        self, fake: _FakeDB, resolver: _Resolve, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _host_orgs(monkeypatch, ORG)
        body = {"pins": ["/tasks", APP, APP], "known": ["/tasks", APP]}
        res = _client(_in_org(ORG)).put("/auth/me/shell", json=body)
        assert res.status_code == 200, res.text
        assert res.json()["pins"] == ["/tasks", APP]
        assert res.json()["known"] == ["/tasks", APP]
        [(_, params)] = _writes(fake)
        stored = json.loads(params["shell_prefs"])
        assert stored["pins"] == ["/tasks", APP] and stored["known"] == ["/tasks", APP]
        fake.stored = params["shell_prefs"]
        got = _client(_in_org(ORG)).get("/auth/me/shell").json()
        assert got["pins"] == ["/tasks", APP] and got["known"] == ["/tasks", APP]

    def test_the_resolve_reads_the_session_s_viewer_and_tenant(
        self, fake: _FakeDB, resolver: _Resolve, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """R5: the request names no org and no viewer. The resolve runs in
        the session of the write, with ``user.email`` and its entitlements."""
        _host_orgs(monkeypatch, ORG)
        user = _in_org(ORG)
        res = _client(user).put(
            "/auth/me/shell?organization_id=other&viewer=x@evil.example",
            json={"pins": [APP]},
            headers={"X-Organization-Id": "other", "X-User-Email": "x@evil.example"})
        assert res.status_code == 200, res.text
        [call] = resolver.calls
        assert call["viewer"] == "ana@alpha.example"
        assert call["db"] is fake
        assert call["can_use"] == user.can_use_feature
        # The body cannot name them either.
        for extra in ({"viewer": "x@evil.example"}, {"organization_id": "other"}):
            res = _client(user).put("/auth/me/shell", json={"pins": [APP], **extra})
            assert res.status_code == 422, res.text

    def test_a_href_the_resolve_does_not_hold_drops_in_silence(
        self, fake: _FakeDB, resolver: _Resolve, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _host_orgs(monkeypatch, "*")
        body = {"preset": "engineer", "answered": "answered",
                "pins": [OTHER, "/tasks", APP], "known": [OTHER, "/projects"]}
        res = _client(_in_org(ORG)).put("/auth/me/shell", json=body)
        assert res.status_code == 200, res.text
        [(_, params)] = _writes(fake)
        stored = json.loads(params["shell_prefs"])
        assert stored["pins"] == ["/tasks", APP]
        assert stored["known"] == ["/projects"]
        # The rest of the save lands.
        assert stored["preset"] == "engineer"

    @pytest.mark.parametrize(("entry", "pinned"), [
        (_nav(OTHER, install_id=None), OTHER),
        (_nav(OTHER, source="system"), OTHER),
        # A system pane owns a child path, so no install takes it.
        (_nav("/tasks/field-visits"), "/tasks/field-visits"),
        (_nav("/apps//x"), OTHER),
        ({"key": OTHER, "source": "org", "install_id": "i-2"}, OTHER),
    ])
    def test_only_a_nav_entry_of_an_install_counts(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
        entry: dict[str, Any], pinned: str,
    ) -> None:
        from gateway.package_host import resolve

        _host_orgs(monkeypatch, "*")
        monkeypatch.setattr(resolve, "resolve_for", _Resolve(nav=[entry]))
        res = _client(_in_org(ORG)).put("/auth/me/shell", json={"pins": [pinned]})
        assert res.status_code == 200, res.text
        [(_, params)] = _writes(fake)
        assert json.loads(params["shell_prefs"])["pins"] == []

    def test_a_fault_in_the_resolve_is_503_and_writes_nothing(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from gateway.package_host import resolve

        _host_orgs(monkeypatch, "*")
        monkeypatch.setattr(resolve, "resolve_for", _Resolve(fail=True))
        res = _client(_in_org(ORG)).put("/auth/me/shell", json={"pins": ["/tasks", APP]})
        assert res.status_code == 503, res.text
        assert _writes(fake) == []

    def test_a_save_of_system_panes_only_needs_no_resolve(
        self, fake: _FakeDB, resolver: _Resolve, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _host_orgs(monkeypatch, "*")
        res = _client(_in_org(ORG)).put("/auth/me/shell", json={"pins": ["/tasks"]})
        assert res.status_code == 200, res.text
        assert resolver.calls == []

    def test_the_read_keeps_an_install_href_only_while_the_flag_is_on(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        fake.stored = json.dumps({"pins": ["/tasks", APP, "/tasks/sub", "//x", 7],
                                  "known": [APP, "/projects"]})
        _host_orgs(monkeypatch, ORG)
        on = _client(_in_org(ORG)).get("/auth/me/shell").json()
        assert on["pins"] == ["/tasks", APP] and on["known"] == [APP, "/projects"]
        _host_orgs(monkeypatch, "")
        off = _client(_in_org(ORG)).get("/auth/me/shell").json()
        assert off["pins"] == ["/tasks"] and off["known"] == ["/projects"]
        # With no flag named, the pure read is the system list only.
        assert me.stored_shell(fake.stored)["pins"] == ["/tasks"]

    def test_with_no_context_the_model_takes_system_panes_only(self) -> None:
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            me.ShellPrefs.model_validate({"pins": [APP]})
        got = me.ShellPrefs.model_validate({"pins": [APP, APP]}, context={"install_hrefs": True})
        assert got.pins == [APP]


class TestTheHrefRules:
    """The pure part, ``gateway/package_host/shell_pins.py``."""

    def test_safe_href_mirrors_the_client(self) -> None:
        from gateway.package_host.shell_pins import MAX_HREF, safe_href

        assert safe_href(APP) == APP
        assert safe_href("/" + "a" * (MAX_HREF - 1)) is not None
        for bad in (None, 7, "", "x", "//x", "/a//b", "/\\x", "/a\\b", "/a\tb", "/a\x7f",
                    "/" + "a" * MAX_HREF):
            assert safe_href(bad) is None, bad

    def test_system_owns_a_pane_and_its_child_paths(self) -> None:
        from gateway.package_host.shell_pins import system_owns

        assert system_owns("/tasks") and system_owns("/tasks/x") and system_owns("/tasks?a=1")
        assert system_owns("/people/me/x")
        assert not system_owns("/tasksx") and not system_owns(APP) and not system_owns("/")

    def test_install_nav_hrefs_reads_a_bad_shape_as_none(self) -> None:
        from gateway.package_host.shell_pins import install_nav_hrefs

        for body in (None, [], {}, {"contributions": []}, {"contributions": {"nav": {}}},
                     {"contributions": {"nav": [None, "x"]}}):
            assert install_nav_hrefs(body) == frozenset()
        body = {"contributions": {"nav": [_nav(APP), _nav(OTHER, install_id=None)],
                                  "jobs": [_nav("/apps/job")]}}
        assert install_nav_hrefs(body) == frozenset({APP})


# ── The module runs flag (WS-STU STU-Q15a, `ai_studio.md` §14) ──────────────


def _module_run_orgs(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "module_run_orgs", raw, raising=False)


class TestTheModuleRunsFlag:
    """`/studio` shows the Module Studio tab only when the read says
    `module_runs: true`. `gateway.module_runs.module_runs_allowed` is the one
    reader, and the org is the session's."""

    @pytest.mark.parametrize(("raw", "org", "on"), [
        ("*", "org-a", True),
        ("org-b, ORG-A", "org-a", True),
        ("org-b", "org-a", False),
        ("", "org-a", False),
        ("*", None, False),
    ])
    def test_the_read_says_module_runs_for_the_session_s_org(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
        raw: str, org: str | None, on: bool,
    ) -> None:
        _module_run_orgs(monkeypatch, raw)
        assert _client(_in_org(org)).get("/auth/me/shell").json()["module_runs"] is on

    def test_the_org_comes_from_the_session_never_the_request(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _module_run_orgs(monkeypatch, "org-b")
        res = _client(_in_org("org-a")).get(
            "/auth/me/shell?organization_id=org-b", headers={"X-Organization-Id": "org-b"},
        )
        assert res.json()["module_runs"] is False

    def test_a_save_answers_with_the_flag_and_never_stores_it(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _module_run_orgs(monkeypatch, "*")
        body = {"pins": ["/tasks"], "module_runs": False}
        res = _client(_in_org("org-a")).put("/auth/me/shell", json=body)
        assert res.status_code == 200, res.text
        assert res.json()["module_runs"] is True
        [(_, params)] = _writes(fake)
        assert "module_runs" not in json.loads(params["shell_prefs"])


class TestTheSkillOfferFlag:
    """The chat draws the skill offer only when the read says `skill_offer: true`
    (WS-TOF TOF-1d). `gateway.routes.studio.flags.skill_offer_allowed` is the one
    reader, STUDIO_ORGS must hold the org too, and the org is the session's."""

    @staticmethod
    def _orgs(monkeypatch: pytest.MonkeyPatch, offer: str, studio: str) -> None:
        from acb_common import get_settings

        monkeypatch.setattr(get_settings(), "studio_skill_offer_orgs", offer, raising=False)
        monkeypatch.setattr(get_settings(), "studio_orgs", studio, raising=False)

    @pytest.mark.parametrize(("offer", "studio", "org", "on"), [
        ("*", "*", "org-a", True),
        ("org-b, ORG-A", "org-a", "org-a", True),
        ("org-b", "*", "org-a", False),
        ("", "*", "org-a", False),
        ("*", "", "org-a", False),
        ("*", "*", None, False),
    ])
    def test_the_read_says_skill_offer_for_the_session_s_org(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
        offer: str, studio: str, org: str | None, on: bool,
    ) -> None:
        self._orgs(monkeypatch, offer, studio)
        assert _client(_in_org(org)).get("/auth/me/shell").json()["skill_offer"] is on

    def test_the_org_comes_from_the_session_never_the_request(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        self._orgs(monkeypatch, "org-b", "*")
        res = _client(_in_org("org-a")).get(
            "/auth/me/shell?organization_id=org-b", headers={"X-Organization-Id": "org-b"},
        )
        assert res.json()["skill_offer"] is False

    def test_a_save_answers_with_the_flag_and_never_stores_it(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        self._orgs(monkeypatch, "*", "*")
        body = {"pins": ["/tasks"], "skill_offer": False}
        res = _client(_in_org("org-a")).put("/auth/me/shell", json=body)
        assert res.status_code == 200, res.text
        assert res.json()["skill_offer"] is True
        [(_, params)] = _writes(fake)
        assert "skill_offer" not in json.loads(params["shell_prefs"])


# ── The chat pin flag (WS-CO CO-11, `chat_organization.md` §18) ─────────────


def _chat_pin_orgs(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "chat_pin_orgs", raw, raising=False)


class TestTheChatPinFlag:
    """The chat list shows Pin and the Pinned group only when the read says
    `chat_pin: true`. `gateway.chat_session_member.pin_allowed` is the one
    reader, and the org is the session's."""

    @pytest.mark.parametrize(("raw", "org", "on"), [
        ("*", "org-a", True),
        ("org-b, ORG-A", "org-a", True),
        ("org-b", "org-a", False),
        ("", "org-a", False),
        ("*", None, False),
    ])
    def test_the_read_says_chat_pin_for_the_session_s_org(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
        raw: str, org: str | None, on: bool,
    ) -> None:
        _chat_pin_orgs(monkeypatch, raw)
        assert _client(_in_org(org)).get("/auth/me/shell").json()["chat_pin"] is on

    def test_the_org_comes_from_the_session_never_the_request(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _chat_pin_orgs(monkeypatch, "org-b")
        res = _client(_in_org("org-a")).get(
            "/auth/me/shell?organization_id=org-b", headers={"X-Organization-Id": "org-b"},
        )
        assert res.json()["chat_pin"] is False

    def test_a_save_answers_with_the_flag_and_never_stores_it(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _chat_pin_orgs(monkeypatch, "*")
        body = {"pins": ["/tasks"], "chat_pin": False}
        res = _client(_in_org("org-a")).put("/auth/me/shell", json=body)
        assert res.status_code == 200, res.text
        assert res.json()["chat_pin"] is True
        [(_, params)] = _writes(fake)
        assert "chat_pin" not in json.loads(params["shell_prefs"])


# ── The chat move flag (WS-CO CO-19a, `chat_organization.md` §7.4) ──────────


def _chat_move_orgs(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "chat_move_orgs", raw, raising=False)


class TestTheChatMoveFlag:
    """The chat offers the move to a new chat only when the read says
    `chat_move: true`. `acb_common.chat_continue_flag.move_allowed` is the one
    reader, and the org is the session's. Mutation: send
    `continue_allowed(bound)` or `pin_allowed(bound)` as `chat_move` -> red."""

    @pytest.mark.parametrize(("raw", "org", "on"), [
        ("*", "org-a", True),
        ("org-b, ORG-A", "org-a", True),
        ("org-b", "org-a", False),
        ("", "org-a", False),
        ("*", None, False),
    ])
    def test_the_read_says_chat_move_for_the_session_s_org(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
        raw: str, org: str | None, on: bool,
    ) -> None:
        from acb_common import get_settings

        _chat_move_orgs(monkeypatch, raw)
        _chat_pin_orgs(monkeypatch, "")
        monkeypatch.setattr(get_settings(), "chat_continue_orgs", "", raising=False)
        assert _client(_in_org(org)).get("/auth/me/shell").json()["chat_move"] is on

    def test_the_org_comes_from_the_session_never_the_request(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _chat_move_orgs(monkeypatch, "org-b")
        res = _client(_in_org("org-a")).get(
            "/auth/me/shell?organization_id=org-b", headers={"X-Organization-Id": "org-b"},
        )
        assert res.json()["chat_move"] is False

    def test_a_save_answers_with_the_flag_and_never_stores_it(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _chat_move_orgs(monkeypatch, "*")
        body = {"pins": ["/tasks"], "chat_move": False}
        res = _client(_in_org("org-a")).put("/auth/me/shell", json=body)
        assert res.status_code == 200, res.text
        assert res.json()["chat_move"] is True
        [(_, params)] = _writes(fake)
        assert "chat_move" not in json.loads(params["shell_prefs"])


# ── The offer line of a new request (WS-CO CO-19b, `chat_organization.md` §7.4) ─


class TestTheChatMoveOfferFlag:
    """The chat shows the offer line only when the read says
    `chat_move_offer: true`. The line uses the move, so the read needs
    `CHAT_MOVE_OFFER_ORGS` AND `CHAT_MOVE_ORGS`. Mutation: send
    `move_offer_allowed(bound)` alone -> red. Send `move_allowed(bound)` alone
    -> red."""

    @pytest.mark.parametrize(("offer", "move", "org", "on"), [
        ("*", "*", "org-a", True),
        ("org-a", "org-a", "org-a", True),
        ("*", "", "org-a", False),
        ("", "*", "org-a", False),
        ("org-b", "*", "org-a", False),
        ("*", "*", None, False),
    ])
    def test_the_read_needs_both_lists(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
        offer: str, move: str, org: str | None, on: bool,
    ) -> None:
        from acb_common import get_settings

        _chat_move_orgs(monkeypatch, move)
        monkeypatch.setattr(get_settings(), "chat_move_offer_orgs", offer, raising=False)
        body = _client(_in_org(org)).get("/auth/me/shell").json()
        assert body["chat_move_offer"] is on

    def test_a_save_answers_with_the_flag_and_never_stores_it(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from acb_common import get_settings

        _chat_move_orgs(monkeypatch, "*")
        monkeypatch.setattr(get_settings(), "chat_move_offer_orgs", "*", raising=False)
        body = {"pins": ["/tasks"], "chat_move_offer": False}
        res = _client(_in_org("org-a")).put("/auth/me/shell", json=body)
        assert res.status_code == 200, res.text
        assert res.json()["chat_move_offer"] is True
        [(_, params)] = _writes(fake)
        assert "chat_move_offer" not in json.loads(params["shell_prefs"])


# ── Open items in a new chat (NDG-1, `proactive_reach.md` §19.2) ────────────


class TestTheNewChatItemsFlag:
    """The new chat lists the open items only when the read says
    `new_chat_items: true`. The org is the session's. Mutation: send
    `move_allowed(bound)` as `new_chat_items` -> red."""

    @pytest.mark.parametrize(("raw", "org", "on"), [
        ("*", "org-a", True),
        ("org-b, ORG-A", "org-a", True),
        ("org-b", "org-a", False),
        ("", "org-a", False),
        ("*", None, False),
    ])
    def test_the_read_says_the_flag(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
        raw: str, org: str | None, on: bool,
    ) -> None:
        from acb_common import get_settings

        monkeypatch.setattr(get_settings(), "new_chat_items_orgs", raw, raising=False)
        body = _client(_in_org(org)).get("/auth/me/shell").json()
        assert body["new_chat_items"] is on

    def test_a_save_never_stores_it(self, fake: _FakeDB) -> None:
        body = {"pins": ["/tasks"], "new_chat_items": True}
        res = _client(_in_org("org-a")).put("/auth/me/shell", json=body)
        assert res.status_code == 200, res.text
        [(_, params)] = _writes(fake)
        assert "new_chat_items" not in json.loads(params["shell_prefs"])


# ── The chat topics flag (WS-CO CO-2b, `chat_organization.md` §6) ───────────


def _chat_topics_orgs(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "chat_topics_orgs", raw, raising=False)


class TestTheChatTopicsFlag:
    """The chat list shows the topic groups and the chat shows the topic chip
    only when the read says `chat_topics: true`. `gateway.chat_topic.
    topics_allowed` is the one reader, and the org is the session's.
    Mutation: send `pin_allowed(bound)` as `chat_topics` -> red."""

    @pytest.mark.parametrize(("raw", "org", "on"), [
        ("*", "org-a", True),
        ("org-b, ORG-A", "org-a", True),
        ("org-b", "org-a", False),
        ("", "org-a", False),
        ("*", None, False),
    ])
    def test_the_read_says_chat_topics_for_the_session_s_org(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
        raw: str, org: str | None, on: bool,
    ) -> None:
        _chat_topics_orgs(monkeypatch, raw)
        _chat_pin_orgs(monkeypatch, "")
        assert _client(_in_org(org)).get("/auth/me/shell").json()["chat_topics"] is on

    def test_the_org_comes_from_the_session_never_the_request(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _chat_topics_orgs(monkeypatch, "org-b")
        res = _client(_in_org("org-a")).get(
            "/auth/me/shell?organization_id=org-b", headers={"X-Organization-Id": "org-b"},
        )
        assert res.json()["chat_topics"] is False

    def test_a_save_answers_with_the_flag_and_never_stores_it(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _chat_topics_orgs(monkeypatch, "*")
        body = {"pins": ["/tasks"], "chat_topics": False}
        res = _client(_in_org("org-a")).put("/auth/me/shell", json=body)
        assert res.status_code == 200, res.text
        assert res.json()["chat_topics"] is True
        [(_, params)] = _writes(fake)
        assert "chat_topics" not in json.loads(params["shell_prefs"])


# ── The Agents lenses flag (WS-MCP AMR-1, `agent_coordination.md` §5.12) ────


def _agent_lenses_orgs(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "agent_lenses_orgs", raw, raising=False)


class TestTheAgentLensesFlag:
    """The Agents view draws its new lenses only when the read says
    `agent_lenses: true`. `gateway.agent_lenses_flag.agent_lenses_allowed` is
    the one reader, and the org is the session's. Mutation: send
    `topics_allowed(bound)` as `agent_lenses` -> red."""

    @pytest.mark.parametrize(("raw", "org", "on"), [
        ("*", "org-a", True),
        ("org-b, ORG-A", "org-a", True),
        ("org-b", "org-a", False),
        ("", "org-a", False),
        ("*", None, False),
    ])
    def test_the_read_says_agent_lenses_for_the_session_s_org(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
        raw: str, org: str | None, on: bool,
    ) -> None:
        _agent_lenses_orgs(monkeypatch, raw)
        _chat_topics_orgs(monkeypatch, "")
        assert _client(_in_org(org)).get("/auth/me/shell").json()["agent_lenses"] is on

    def test_the_org_comes_from_the_session_never_the_request(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _agent_lenses_orgs(monkeypatch, "org-b")
        res = _client(_in_org("org-a")).get(
            "/auth/me/shell?organization_id=org-b", headers={"X-Organization-Id": "org-b"},
        )
        assert res.json()["agent_lenses"] is False

    def test_a_save_answers_with_the_flag_and_never_stores_it(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _agent_lenses_orgs(monkeypatch, "*")
        body = {"pins": ["/tasks"], "agent_lenses": False}
        res = _client(_in_org("org-a")).put("/auth/me/shell", json=body)
        assert res.status_code == 200, res.text
        assert res.json()["agent_lenses"] is True
        [(_, params)] = _writes(fake)
        assert "agent_lenses" not in json.loads(params["shell_prefs"])


# ── The integrations catalog flag (task 4701) ──────────────────────────────


def _integrations_catalog_orgs(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "integrations_catalog_orgs", raw, raising=False)


class TestTheIntegrationsCatalogFlag:
    """The console draws the new integrations catalog only when the read says
    `integrations_catalog: true`.
    `gateway.integrations_catalog_flag.integrations_catalog_allowed` is the one
    reader, and the org is the session's. Mutation: send
    `agent_lenses_allowed(bound)` as `integrations_catalog` -> red."""

    def test_the_flag_is_off_by_default(self, fake: _FakeDB) -> None:
        from acb_common import env_guard
        from acb_common.settings import Settings

        assert Settings.model_fields["integrations_catalog_orgs"].default == ""
        assert env_guard.is_platform_env("INTEGRATIONS_CATALOG_ORGS")
        body = _client(_in_org("org-a")).get("/auth/me/shell").json()
        assert body["integrations_catalog"] is False

    @pytest.mark.parametrize(("raw", "org", "on"), [
        ("*", "org-a", True),
        ("org-b, ORG-A", "org-a", True),
        ("org-a", "ORG-A ", True),
        ("org-b", "org-a", False),
        ("", "org-a", False),
        (" , ", "org-a", False),
        ("*", None, False),
    ])
    def test_the_read_says_integrations_catalog_for_the_session_s_org(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
        raw: str, org: str | None, on: bool,
    ) -> None:
        _integrations_catalog_orgs(monkeypatch, raw)
        _agent_lenses_orgs(monkeypatch, "")
        body = _client(_in_org(org)).get("/auth/me/shell").json()
        assert body["integrations_catalog"] is on

    def test_a_fault_reads_as_off(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from gateway import integrations_catalog_flag as flag

        _integrations_catalog_orgs(monkeypatch, "*")
        assert flag.integrations_catalog_allowed("org-a") is True

        def _broken() -> None:
            raise RuntimeError("no settings")

        monkeypatch.setattr(flag, "get_settings", _broken)
        assert flag.integrations_catalog_allowed("org-a") is False

    def test_the_org_comes_from_the_session_never_the_request(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _integrations_catalog_orgs(monkeypatch, "org-b")
        res = _client(_in_org("org-a")).get(
            "/auth/me/shell?organization_id=org-b", headers={"X-Organization-Id": "org-b"},
        )
        assert res.json()["integrations_catalog"] is False

    def test_the_layout_model_refuses_the_key(self) -> None:
        from pydantic import ValidationError

        assert "integrations_catalog" in me.READ_ONLY_ANSWER_KEYS
        with pytest.raises(ValidationError, match="integrations_catalog"):
            me.ShellPrefs.model_validate({"integrations_catalog": True})

    @pytest.mark.parametrize(("raw", "sent", "on"), [
        ("*", False, True),
        ("", True, False),
    ])
    def test_a_save_answers_with_the_flag_and_never_stores_it(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
        raw: str, sent: bool, on: bool,
    ) -> None:
        _integrations_catalog_orgs(monkeypatch, raw)
        body = {"pins": ["/tasks"], "integrations_catalog": sent}
        res = _client(_in_org("org-a")).put("/auth/me/shell", json=body)
        assert res.status_code == 200, res.text
        assert res.json()["integrations_catalog"] is on
        [(_, params)] = _writes(fake)
        assert "integrations_catalog" not in json.loads(params["shell_prefs"])


# ── App Home (AH-1, task 5128, `navigation_shell.md` §4.6) ─────────────────


def _app_home_orgs(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "app_home_orgs", raw, raising=False)


class TestTheAppHomeFlag:
    """The sidebar opens an app on its Home only when the read says
    `app_home: true`. `gateway.app_home_flag.app_home_allowed` is the one
    reader, and the org is the session's. Mutation: answer `app_home: True`
    always, or read `integrations_catalog_allowed` -> red."""

    def test_the_flag_is_off_by_default(self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch) -> None:
        from acb_common import env_guard
        from acb_common.flag_registry import OWNER_ONLY_FLAGS
        from acb_common.settings import Settings

        assert Settings.model_fields["app_home_orgs"].default == ""
        assert env_guard.is_platform_env("APP_HOME_ORGS")
        assert "app_home_orgs" in OWNER_ONLY_FLAGS
        _app_home_orgs(monkeypatch, "")
        _integrations_catalog_orgs(monkeypatch, "*")
        body = _client(_in_org("org-a")).get("/auth/me/shell").json()
        assert body["app_home"] is False

    @pytest.mark.parametrize(("raw", "org", "on"), [
        ("*", "org-a", True),
        ("org-b, ORG-A", "org-a", True),
        ("org-a", "ORG-A ", True),
        ("org-b", "org-a", False),
        ("", "org-a", False),
        (" , ", "org-a", False),
        ("*", None, False),
    ])
    def test_the_read_says_app_home_for_the_session_s_org(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
        raw: str, org: str | None, on: bool,
    ) -> None:
        _app_home_orgs(monkeypatch, raw)
        body = _client(_in_org(org)).get("/auth/me/shell").json()
        assert body["app_home"] is on

    def test_a_fault_reads_as_off(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from gateway import app_home_flag as flag

        _app_home_orgs(monkeypatch, "*")
        assert flag.app_home_allowed("org-a") is True

        def _broken() -> None:
            raise RuntimeError("no settings")

        monkeypatch.setattr(flag, "get_settings", _broken)
        assert flag.app_home_allowed("org-a") is False

    def test_the_org_comes_from_the_session_never_the_request(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _app_home_orgs(monkeypatch, "org-b")
        res = _client(_in_org("org-a")).get(
            "/auth/me/shell?organization_id=org-b", headers={"X-Organization-Id": "org-b"},
        )
        assert res.json()["app_home"] is False

    def test_the_layout_model_refuses_the_key(self) -> None:
        from pydantic import ValidationError

        assert "app_home" in me.READ_ONLY_ANSWER_KEYS
        with pytest.raises(ValidationError, match="app_home"):
            me.ShellPrefs.model_validate({"app_home": True})

    @pytest.mark.parametrize(("raw", "sent", "on"), [("*", False, True), ("", True, False)])
    def test_a_save_answers_with_the_flag_and_never_stores_it(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
        raw: str, sent: bool, on: bool,
    ) -> None:
        _app_home_orgs(monkeypatch, raw)
        body = {"pins": ["/tasks"], "app_home": sent}
        res = _client(_in_org("org-a")).put("/auth/me/shell", json=body)
        assert res.status_code == 200, res.text
        assert res.json()["app_home"] is on
        [(_, params)] = _writes(fake)
        assert "app_home" not in json.loads(params["shell_prefs"])


class TestOpenOn:
    """"Open on" for each app (`navigation_shell.md` §4.6.5). It lives in
    `shell_prefs`, with no table. Mutation: drop the `_open_on` validator, or
    drop `KEPT_LAYOUT_KEYS` from the keep -> red."""

    def test_a_put_of_open_on_with_an_unknown_app_is_refused_and_not_stored(
        self, fake: _FakeDB,
    ) -> None:
        for body in ({"openOn": {"/no-such-app": "last"}},
                     {"pins": ["/tasks"], "openOn": {"/tasks": "last", "/gone": "home"}}):
            res = _client(_user()).put("/auth/me/shell", json=body)
            assert res.status_code == 422, res.text
        assert _writes(fake) == []

    def test_a_put_of_open_on_with_an_unknown_choice_is_refused(self, fake: _FakeDB) -> None:
        res = _client(_user()).put("/auth/me/shell", json={"openOn": {"/projects": "elsewhere"}})
        assert res.status_code == 422, res.text
        assert _writes(fake) == []

    def test_open_on_alone_merges_into_the_stored_layout(self, fake: _FakeDB) -> None:
        fake.stored = json.dumps({"answered": "skipped", "pins": ["/tasks"]})
        res = _client(_user()).put("/auth/me/shell", json={"openOn": {"/projects": "last"}})
        assert res.status_code == 200, res.text
        [(sql, params)] = _writes(fake)
        assert json.loads(params["shell_prefs"]) == {"openOn": {"/projects": "last"}}
        assert "|| EXCLUDED.shell_prefs" in sql

    def test_open_on_alone_merges_entry_by_entry(self, fake: _FakeDB) -> None:
        """A save names one app. The stored map keeps the other apps, in the
        one statement. Mutation: send the plain ``stamp`` -> red. The R8 twin
        proves the value against Postgres."""
        fake.stored = json.dumps({"answered": "skipped", "openOn": {"/crm": "last"}})
        res = _client(_user()).put("/auth/me/shell", json={"openOn": {"/projects": "last"}})
        assert res.status_code == 200, res.text
        [(sql, _)] = _writes(fake)
        assert ("ARRAY['openOn'], CASE WHEN jsonb_typeof(user_settings.shell_prefs->'openOn') "
                "= 'object' THEN user_settings.shell_prefs->'openOn' ELSE CAST('{}' AS jsonb) END "
                "|| (EXCLUDED.shell_prefs->'openOn'), true)") in sql

    def test_open_on_with_the_tour_mark_keeps_the_first_time(self, fake: _FakeDB) -> None:
        body = {"openOn": {"/projects": "last"}, "tour_seen_at": "2026-01-01T00:00:00Z"}
        res = _client(_user()).put("/auth/me/shell", json=body)
        assert res.status_code == 200, res.text
        [(sql, _)] = _writes(fake)
        assert "ARRAY['openOn']" not in sql
        assert "ARRAY['tour_seen_at']" in sql

    def test_open_on_null_alone_clears_every_choice(self, fake: _FakeDB) -> None:
        res = _client(_user()).put("/auth/me/shell", json={"openOn": None})
        assert res.status_code == 200, res.text
        [(sql, params)] = _writes(fake)
        assert json.loads(params["shell_prefs"]) == {"openOn": None}
        assert "ARRAY['openOn']" not in sql

    def test_a_layout_save_that_omits_open_on_keeps_it_in_sql(self, fake: _FakeDB) -> None:
        """An older bundle knows no `openOn`, so its layout save omits it.
        The stored choice survives, in the one statement. The R8 twin proves
        the value against Postgres."""
        fake.stored = json.dumps({"answered": "skipped", "openOn": {"/projects": "last"}})
        res = _client(_user()).put("/auth/me/shell", json={"answered": "skipped", "pins": ["/tasks"]})
        assert res.status_code == 200, res.text
        [(sql, _)] = _writes(fake)
        assert ("ARRAY['openOn'], COALESCE(user_settings.shell_prefs->'openOn', "
                "CAST('null' AS jsonb)), true)") in sql

    def test_a_layout_save_that_names_open_on_writes_it(self, fake: _FakeDB) -> None:
        body = {"answered": "skipped", "pins": ["/tasks"], "openOn": {"/projects": "home"}}
        res = _client(_user()).put("/auth/me/shell", json=body)
        assert res.status_code == 200, res.text
        [(sql, params)] = _writes(fake)
        assert "ARRAY['openOn']" not in sql
        assert json.loads(params["shell_prefs"])["openOn"] == {"/projects": "home"}

    def test_the_read_drops_an_unknown_app_and_an_unknown_choice(self, fake: _FakeDB) -> None:
        fake.stored = json.dumps({"answered": "skipped", "openOn": {
            "/projects": "last", "/gone": "last", "/tasks": "elsewhere", "/crm": "home"}})
        body = _client(_user()).get("/auth/me/shell").json()
        assert body["openOn"] == {"/projects": "last", "/crm": "home"}

    def test_a_stored_value_that_is_not_a_map_reads_null(self, fake: _FakeDB) -> None:
        fake.stored = json.dumps({"answered": "skipped", "openOn": ["/projects"]})
        assert _client(_user()).get("/auth/me/shell").json()["openOn"] is None


# ── The write ──────────────────────────────────────────────────────────────


class TestTheWrite:
    def test_a_put_of_null_resets_and_inserts_nothing(self, fake: _FakeDB) -> None:
        res = _client(_user()).put("/auth/me/shell", content="null",
                                   headers={"Content-Type": "application/json"})
        assert res.status_code == 200
        assert res.json() == {**me.EMPTY_SHELL, "guide": False, "module_runs": False,
                              "skill_offer": False, "chat_pin": False,
                              "chat_topics": False, "chat_move": False,
                              "chat_move_offer": False, "new_chat_items": False,
                              "agent_lenses": False,
                              "integrations_catalog": False,
                              "app_home": False, "studio_code_first": False,
                              "studio_logo": False, "studio_file_upload": False,
                              "studio_screen_click_writes": False,
                              "chat_files_stay": False, "studio_maps": False,
                              "studio_maps_route": False, "studio_maps_place": False, "studio_art": False}
        [(sql, params)] = _writes(fake)
        assert sql.startswith("UPDATE user_settings SET shell_prefs = NULL")
        assert params == {"uid": "ana@alpha.example"}

    def test_the_member_is_the_session_s(self, fake: _FakeDB) -> None:
        _client(_user("ben@beta.example")).put("/auth/me/shell", json={"pins": []})
        assert {p["uid"] for _, p in fake.sql} == {"ben@beta.example"}

    def test_every_statement_names_the_bound_tenant(self, fake: _FakeDB) -> None:
        _client(_user()).put("/auth/me/shell", json={"pins": ["/tasks"]})
        for sql, _ in fake.sql:
            assert "current_setting('app.tenant_id', true)" in sql, sql

    def test_a_new_row_carries_the_calendar_seed(self, fake: _FakeDB) -> None:
        _client(_user()).put("/auth/me/shell", json={"pins": ["/tasks"]})
        [(sql, params)] = _writes(fake)
        assert params["day_start_hour"] == 8 and params["day_end_hour"] == 19
        # An existing row takes the layout only, never the seed. The body
        # omits the nudge mark, so the stored one is kept in SQL (CF-2).
        assert "DO UPDATE SET shell_prefs = jsonb_set(jsonb_set(jsonb_set(jsonb_set(jsonb_set(EXCLUDED.shell_prefs" in sql
        assert sql.endswith("updated_at = now() RETURNING shell_prefs")
        assert "day_start_hour = EXCLUDED" not in sql

    def test_an_existing_row_gets_no_seed(self, fake: _FakeDB) -> None:
        fake.stored = {"pins": []}
        _client(_user()).put("/auth/me/shell", json={"pins": ["/tasks"]})
        [(_, params)] = _writes(fake)
        assert "day_start_hour" not in params

    def test_a_caller_with_no_address_cannot_save(self, fake: _FakeDB) -> None:
        res = _client(_user(email="")).put("/auth/me/shell", json={"pins": []})
        assert res.status_code == 403
        assert fake.sql == []


# ── The read ───────────────────────────────────────────────────────────────


class TestTheFilesOfADeletedChat:
    """WS-60 AM-10. `chat_files_stay` is the artifact registry's own switch, so
    the delete question of a chat never says a thing that the delete does not
    do. Mutation: answer a constant -> red."""

    @pytest.mark.parametrize("on", [True, False])
    def test_the_read_says_what_a_chat_delete_does(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch, on: bool,
    ) -> None:
        from acb_common import get_settings

        monkeypatch.setattr(get_settings(), "artifact_registry_enabled", on)
        assert _client(_user()).get("/auth/me/shell").json()["chat_files_stay"] is on
        body = {"pins": ["/tasks"], "chat_files_stay": not on}
        res = _client(_user()).put("/auth/me/shell", json=body)
        assert res.status_code == 200 and res.json()["chat_files_stay"] is on


class TestTheRead:
    def test_no_row_is_never_asked(self, fake: _FakeDB) -> None:
        res = _client(_user()).get("/auth/me/shell")
        assert res.status_code == 200
        assert res.json() == {**me.EMPTY_SHELL, "guide": False, "module_runs": False,
                              "skill_offer": False, "chat_pin": False,
                              "chat_topics": False, "chat_move": False,
                              "chat_move_offer": False, "new_chat_items": False,
                              "agent_lenses": False,
                              "integrations_catalog": False,
                              "app_home": False, "studio_code_first": False,
                              "studio_logo": False, "studio_file_upload": False,
                              "studio_screen_click_writes": False,
                              "chat_files_stay": False, "studio_maps": False,
                              "studio_maps_route": False, "studio_maps_place": False, "studio_art": False}

    def test_a_failed_read_is_503_never_the_empty_layout(self, fake: _FakeDB) -> None:
        fake.fail = True
        res = _client(_user()).get("/auth/me/shell")
        assert res.status_code == 503

    def test_a_stale_name_is_dropped_not_refused(self, fake: _FakeDB) -> None:
        fake.stored = json.dumps({"preset": "retired-preset", "answered": "skipped",
                                  "pins": ["/tasks", "/gone"], "newOrder": ["capture", "x"]})
        body = _client(_user()).get("/auth/me/shell").json()
        assert body == {"preset": None, "answered": "skipped", "pins": ["/tasks"],
                        "known": None, "cardOrder": None, "newOrder": ["capture"],
                        "chat_first_message_at": None, "tour_seen_at": None,
                        "buddy_hello_at": None, "crm_start_closed_at": None,
                        "openOn": None, "guide": False,
                        "module_runs": False,
                        "skill_offer": False, "chat_pin": False,
                        "chat_topics": False, "chat_move": False,
                        "chat_move_offer": False, "new_chat_items": False,
                              "agent_lenses": False,
                              "integrations_catalog": False,
                              "app_home": False, "studio_code_first": False,
                              "studio_logo": False, "studio_file_upload": False,
                              "studio_screen_click_writes": False,
                              "chat_files_stay": False, "studio_maps": False,
                              "studio_maps_route": False, "studio_maps_place": False, "studio_art": False}

    def test_a_stale_known_entry_is_dropped_not_refused(self, fake: _FakeDB) -> None:
        fake.stored = json.dumps({"answered": "answered", "preset": "engineer",
                                  "pins": ["/projects"], "known": ["/projects", "/gone", 7]})
        body = _client(_user()).get("/auth/me/shell").json()
        assert body["known"] == ["/projects"]

    def test_an_ns7_row_reads_known_as_null(self, fake: _FakeDB) -> None:
        """A row saved before `known` existed. The client reads null as
        "every app not in pins is known" (`starredHrefs`)."""
        fake.stored = json.dumps({"answered": "answered", "preset": "engineer",
                                  "pins": ["/tasks", "/projects"]})
        body = _client(_user()).get("/auth/me/shell").json()
        assert body["pins"] == ["/tasks", "/projects"]
        assert body["known"] is None


# ── A guest (done-when 2) ──────────────────────────────────────────────────


class TestAGuest:
    def test_a_guest_with_no_feature_saves_and_reads_a_pin(self, fake: _FakeDB) -> None:
        guest = _user("guest@alpha.example", roles=["guest"], perms=[])
        assert not guest.access.has("feature:tasks")
        client = _client(guest)
        assert client.put("/auth/me/shell", json={"pins": ["/chat"]}).status_code == 200
        assert client.get("/auth/me/shell").status_code == 200

    def test_neither_route_carries_a_feature_gate(self) -> None:
        routes = [r for r in me.me_router.routes if getattr(r, "path", "") == "/auth/me/shell"]
        assert {m for r in routes for m in r.methods} == {"GET", "PUT"}
        for r in routes:
            assert not r.dependencies, f"{r.path} carries a router gate"


# ── One vocabulary, in two languages ───────────────────────────────────────


def _ts_list(source: str, name: str) -> set[str]:
    match = re.search(rf"export const {name}[^=]*=\s*\[(.*?)\];", source, re.S)
    assert match, f"{name} not found in presets.ts"
    return set(re.findall(r'"([^"]+)"', match.group(1)))


class TestOneVocabulary:
    """The gateway checks names; the workbench owns what they mean. A name in
    one list and not the other is a layout one side refuses."""

    def test_the_panes_are_nav_ts_s(self) -> None:
        source = NAV.read_text(encoding="utf-8")
        panes = set(re.findall(r'href: "(/[^"]*)"', source))
        assert panes == me.SHELL_PANES == set(load_vocabulary().panes)

    def test_the_presets_are_presets_ts_s(self) -> None:
        source = PRESETS.read_text(encoding="utf-8")
        ids = set(re.findall(r'^\s+id: "([a-z-]+)",$', source, re.M))
        assert ids == me.SHELL_PRESETS == set(load_vocabulary().presets)
        assert len(ids) == 8

    def test_the_cards_are_presets_ts_s(self) -> None:
        source = PRESETS.read_text(encoding="utf-8")
        cards = _ts_list(source, "CARD_KEYS")
        assert cards == me.SHELL_CARDS == set(load_vocabulary().cards)

    def test_the_gateway_sets_derive_from_the_manifest(self) -> None:
        vocab = load_vocabulary()
        for got, want in (
            (me.SHELL_PANES, vocab.panes),
            (me.SHELL_PRESETS, vocab.presets),
            (me.SHELL_CARDS, vocab.cards),
        ):
            assert isinstance(got, frozenset)
            assert got == frozenset(want)

    def test_the_jobs_are_the_command_bar_s(self) -> None:
        """The PUT checks job ids against the gateway's list (`intent.py`).
        The presets name the jobs of the workbench's list (`registry.ts`).
        So this reads the TypeScript, as `TestOneJobList` does, and it fails
        when the two lists drift."""
        source = REGISTRY.read_text(encoding="utf-8")
        match = re.search(r"export const GENERATED_JOBS[^=]*=\s*\[(.*?)\n\];", source, re.S)
        assert match, "GENERATED_JOBS not found in jobs.generated.ts"
        ts_ids = set(re.findall(r'^\s+id: "([a-z-]+)",$', match.group(1), re.M))
        assert len(ts_ids) >= 10
        assert me._job_ids() == ts_ids
        assert {j.id for j in JOBS} == ts_ids


def _code_first_orgs(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", raw, raising=False)


class TestTheStudioCodeFirstFact:
    """STU-LAND (task 5554): the shell read says `studio_code_first: true` only for an org on
    STUDIO_CODE_FIRST_ORGS. The Studio screens, the frame of a screen and the Studio cards read it, and
    each is main's while it is false. `acb_common.studio_flags.code_first_on` is the one reader, and the
    org is the session's. Mutation: answer True always, or read another flag -> red."""

    @pytest.mark.parametrize(("raw", "org", "on"), [
        ("*", "org-a", True),
        ("org-b, ORG-A", "org-a", True),
        ("org-b", "org-a", False),
        ("", "org-a", False),
        ("*", None, False),
    ])
    def test_the_read_says_code_first_for_the_session_s_org(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch, raw: str, org: str | None, on: bool,
    ) -> None:
        _code_first_orgs(monkeypatch, raw)
        _app_home_orgs(monkeypatch, "*")
        body = _client(_in_org(org)).get("/auth/me/shell").json()
        assert body["studio_code_first"] is on

    def test_the_org_comes_from_the_session_never_the_request(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _code_first_orgs(monkeypatch, "org-b")
        res = _client(_in_org("org-a")).get(
            "/auth/me/shell?organization_id=org-b", headers={"X-Organization-Id": "org-b"},
        )
        assert res.json()["studio_code_first"] is False

    def test_the_layout_model_refuses_the_key(self) -> None:
        from pydantic import ValidationError

        assert "studio_code_first" in me.READ_ONLY_ANSWER_KEYS
        with pytest.raises(ValidationError, match="studio_code_first"):
            me.ShellPrefs.model_validate({"studio_code_first": True})


def _logo_orgs(monkeypatch: pytest.MonkeyPatch, studio: str, logo: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "studio_orgs", studio, raising=False)
    monkeypatch.setattr(get_settings(), "studio_logo_orgs", logo, raising=False)


class TestTheStudioLogoFact:
    """STU-LOGO (task 5588, dark by STU-LAND task 5554): the shell read says `studio_logo: true` only
    for an org on STUDIO_LOGO_ORGS and STUDIO_ORGS. The bar of the Studio IDE shows the logo menu only
    then, so an org off the flag never sees Generate. `gateway.routes.studio.flags.logo_allowed` is the
    one reader, and the org is the session's. Mutation: answer True always, or drop the STUDIO_ORGS
    check -> red."""

    @pytest.mark.parametrize(("studio", "logo", "org", "on"), [
        ("*", "*", "org-a", True),
        ("org-a", "org-b, ORG-A", "org-a", True),
        ("*", "org-b", "org-a", False),
        ("*", "", "org-a", False),
        ("", "*", "org-a", False),
        ("*", "*", None, False),
    ])
    def test_the_read_says_logo_for_the_session_s_org(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch, studio: str, logo: str, org: str | None, on: bool,
    ) -> None:
        _logo_orgs(monkeypatch, studio, logo)
        body = _client(_in_org(org)).get("/auth/me/shell").json()
        assert body["studio_logo"] is on

    def test_the_org_comes_from_the_session_never_the_request(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _logo_orgs(monkeypatch, "*", "org-b")
        res = _client(_in_org("org-a")).get(
            "/auth/me/shell?organization_id=org-b", headers={"X-Organization-Id": "org-b"},
        )
        assert res.json()["studio_logo"] is False

    def test_the_layout_model_refuses_the_key(self) -> None:
        from pydantic import ValidationError

        assert "studio_logo" in me.READ_ONLY_ANSWER_KEYS
        with pytest.raises(ValidationError, match="studio_logo"):
            me.ShellPrefs.model_validate({"studio_logo": True})


class TestTheStudioFileUploadFact:
    """STU-FILE Q10: the shell read says `studio_file_upload: true` only for an org on
    STUDIO_FILE_UPLOAD_ORGS and on STUDIO_CODE_FIRST_ORGS. Mutation (2026-12-10): drop the
    code-first test of `acb_common.studio_flags.file_upload_on`, or answer True always -> red."""

    @pytest.mark.parametrize(("raw", "first", "org", "on"), [
        ("*", "*", "org-a", True),
        ("org-b, ORG-A", "org-a", "org-a", True),
        ("org-b", "*", "org-a", False),
        ("", "*", "org-a", False),
        ("*", "", "org-a", False),
        ("*", "*", None, False),
    ])
    def test_the_read_needs_both_flags(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch, raw: str, first: str,
        org: str | None, on: bool,
    ) -> None:
        from acb_common import get_settings

        _code_first_orgs(monkeypatch, first)
        # ``__dict__``, so the case runs also before slice 2 registers the setting.
        monkeypatch.setitem(get_settings().__dict__, "studio_file_upload_orgs", raw)
        body = _client(_in_org(org)).get("/auth/me/shell").json()
        assert body["studio_file_upload"] is on

    def test_the_layout_model_refuses_the_key(self) -> None:
        from pydantic import ValidationError

        assert "studio_file_upload" in me.READ_ONLY_ANSWER_KEYS
        with pytest.raises(ValidationError, match="studio_file_upload"):
            me.ShellPrefs.model_validate({"studio_file_upload": True})


class TestTheStudioMapsFact:
    """STU-MAPS MAPS-1a D1 (task 6249): the shell read says `studio_maps: true` only for
    an org on MAPS_ORGS and on STUDIO_CODE_FIRST_ORGS. CRM_MAP_ORGS opens the tile routes,
    and never the fact. Mutation (2026-12-13): drop `code_first_on(bound)` from the fact
    in `me._answer`, and the case with code first off turns red."""

    @pytest.mark.parametrize(("maps", "crm", "first", "org", "on"), [
        ("*", "", "*", "org-a", True),
        ("org-b, ORG-A", "", "org-a", "org-a", True),
        ("org-b", "", "*", "org-a", False),
        ("", "", "*", "org-a", False),
        ("", "*", "*", "org-a", False),
        ("*", "", "", "org-a", False),
        ("*", "", "*", None, False),
    ])
    def test_the_read_needs_both_flags(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch, maps: str, crm: str,
        first: str, org: str | None, on: bool,
    ) -> None:
        from acb_common import get_settings

        _code_first_orgs(monkeypatch, first)
        monkeypatch.setattr(get_settings(), "maps_orgs", maps, raising=False)
        monkeypatch.setattr(get_settings(), "crm_map_orgs", crm, raising=False)
        body = _client(_in_org(org)).get("/auth/me/shell").json()
        assert body["studio_maps"] is on

    def test_the_layout_model_refuses_the_key(self) -> None:
        from pydantic import ValidationError

        assert "studio_maps" in me.READ_ONLY_ANSWER_KEYS
        with pytest.raises(ValidationError, match="studio_maps"):
            me.ShellPrefs.model_validate({"studio_maps": True})


class TestTheStudioMapsRouteFact:
    """STU-MAPS MAPS-2 D1 (task 6250): the shell read says `studio_maps_route: true` only for
    an org on MAPS_ROUTE_ORGS, MAPS_ORGS and STUDIO_CODE_FIRST_ORGS. The SDK of a screen has
    `cc.maps.route` only then. CRM_MAP_ORGS opens the tiles of `route_on`, but never
    `studio_maps`, so it never opens the fact. Mutation (2026-12-13): drop `maps_on(bound)`
    from the fact -> the `crm` case turns red."""

    @pytest.mark.parametrize(("route", "maps", "crm", "first", "org", "on"), [
        ("*", "*", "", "*", "org-a", True),
        ("org-b, ORG-A", "org-a", "", "org-a", "org-a", True),
        ("", "*", "", "*", "org-a", False),
        ("org-b", "*", "", "*", "org-a", False),
        ("*", "", "", "*", "org-a", False),
        ("*", "", "*", "*", "org-a", False),
        ("*", "*", "", "", "org-a", False),
        ("*", "*", "", "*", None, False),
    ])
    def test_the_read_needs_three_flags(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch, route: str, maps: str, crm: str,
        first: str, org: str | None, on: bool,
    ) -> None:
        from acb_common import get_settings

        _code_first_orgs(monkeypatch, first)
        monkeypatch.setattr(get_settings(), "maps_route_orgs", route, raising=False)
        monkeypatch.setattr(get_settings(), "maps_orgs", maps, raising=False)
        monkeypatch.setattr(get_settings(), "crm_map_orgs", crm, raising=False)
        body = _client(_in_org(org)).get("/auth/me/shell").json()
        assert body["studio_maps_route"] is on

    def test_the_layout_model_refuses_the_key(self) -> None:
        from pydantic import ValidationError

        assert "studio_maps_route" in me.READ_ONLY_ANSWER_KEYS
        with pytest.raises(ValidationError, match="studio_maps_route"):
            me.ShellPrefs.model_validate({"studio_maps_route": True})


class TestTheStudioMapsPlaceFact:
    """STU-MAPS MAPS-3b D1 (task 6452): the shell read says `studio_maps_place: true` only for
    an org on MAPS_PLACE_ORGS, MAPS_ORGS and STUDIO_CODE_FIRST_ORGS. It never needs
    MAPS_ROUTE_ORGS. Mutations (2026-12-22): add `route_on(bound)` to the fact, drop
    `maps_on(bound)` or drop `code_first_on(bound)` -> a named case turns red."""

    @pytest.mark.parametrize(("place", "maps", "crm", "first", "route", "org", "on"), [
        ("*", "*", "", "*", "", "org-a", True),
        ("org-b, ORG-A", "org-a", "", "org-a", "", "org-a", True),
        ("", "*", "", "*", "*", "org-a", False),
        ("org-b", "*", "", "*", "*", "org-a", False),
        ("*", "", "", "*", "", "org-a", False),
        ("*", "", "*", "*", "", "org-a", False),
        ("*", "*", "", "", "", "org-a", False),
        ("*", "*", "", "*", "", None, False),
    ])
    def test_the_read_needs_three_flags_and_not_the_routes(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch, place: str, maps: str, crm: str,
        first: str, route: str, org: str | None, on: bool,
    ) -> None:
        from acb_common import get_settings

        _code_first_orgs(monkeypatch, first)
        for name, value in (("maps_place_orgs", place), ("maps_orgs", maps),
                            ("crm_map_orgs", crm), ("maps_route_orgs", route)):
            monkeypatch.setattr(get_settings(), name, value, raising=False)
        body = _client(_in_org(org)).get("/auth/me/shell").json()
        assert body["studio_maps_place"] is on

    def test_the_layout_model_refuses_the_key(self) -> None:
        from pydantic import ValidationError

        assert "studio_maps_place" in me.READ_ONLY_ANSWER_KEYS
        with pytest.raises(ValidationError, match="studio_maps_place"):
            me.ShellPrefs.model_validate({"studio_maps_place": True})


def _click_orgs(monkeypatch: pytest.MonkeyPatch, studio: str, click: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "studio_orgs", studio, raising=False)
    monkeypatch.setattr(get_settings(), "studio_screen_click_writes_orgs", click, raising=False)


class TestTheScreenClickWritesFact:
    """STU-L1e (task 6191): the shell read says `studio_screen_click_writes: true` only for an
    org on STUDIO_SCREEN_CLICK_WRITES_ORGS and STUDIO_ORGS. The parent sends a click write of a
    custom screen only then. `gateway.routes.studio.flags.screen_click_writes_allowed` is the one
    reader, and the org is the session's. Mutation: answer True always, or drop the STUDIO_ORGS
    check -> red."""

    @pytest.mark.parametrize(("studio", "click", "org", "on"), [
        ("*", "*", "org-a", True),
        ("org-a", "org-b, ORG-A", "org-a", True),
        ("*", "org-b", "org-a", False),
        ("*", "", "org-a", False),
        ("", "*", "org-a", False),
        ("*", "*", None, False),
    ])
    def test_the_read_says_click_writes_for_the_session_s_org(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch, studio: str, click: str,
        org: str | None, on: bool,
    ) -> None:
        _click_orgs(monkeypatch, studio, click)
        body = _client(_in_org(org)).get("/auth/me/shell").json()
        assert body["studio_screen_click_writes"] is on

    def test_the_org_comes_from_the_session_never_the_request(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _click_orgs(monkeypatch, "*", "org-b")
        res = _client(_in_org("org-a")).get(
            "/auth/me/shell?organization_id=org-b", headers={"X-Organization-Id": "org-b"},
        )
        assert res.json()["studio_screen_click_writes"] is False

    def test_the_layout_model_refuses_the_key(self) -> None:
        from pydantic import ValidationError

        assert "studio_screen_click_writes" in me.READ_ONLY_ANSWER_KEYS
        with pytest.raises(ValidationError, match="studio_screen_click_writes"):
            me.ShellPrefs.model_validate({"studio_screen_click_writes": True})
