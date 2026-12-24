"""``/auth/me/assistant-profile`` — the hermetic half (WS-63 PZ-1).

Spec: ``project-docs/specs/personalization.md`` §4. The R8 half, against a
real Postgres, is ``test_assistant_profile_r8.py``. It proves the merge, the
per-item edits, the seed, the concurrency and the tenant wall. This file
holds what a fake can prove honestly:

- every cap of §4.2 is a 422 that names the cap, and a refused body writes
  nothing;
- each body forbids an extra field, so a body cannot name a member, an org,
  an ``id``, a ``source`` or an ``at``;
- a lone surrogate or a control character is a 422, never a 503;
- the write is strict and the read is lenient;
- the SQL takes the tenant from the bound session, and no parameter carries
  an org;
- a per-item edit or delete is ONE ``UPDATE`` statement, never a read and a
  second write;
- a missing session address is a 401, and a failed read or write is a 503;
- an alias address outside the org is a 422 and writes nothing (PZ-5). The
  check is ONE statement in the write's session, and it runs for a member
  with no feature at all;
- a concern (PZ-54, §20.1) is kept only from the offer card of the chat,
  only while ``ASSISTANT_PROFILE_CONCERNS_ORGS`` names the org. Off, it is
  refused as before PZ-54, byte for byte. A PATCH never changes one, an undo
  never brings one back, the block drops it, and it counts in the 40 facts.
"""
from __future__ import annotations

import copy
import json
from contextlib import asynccontextmanager
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common.assistant_profile import APP_PREFERENCES
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.routes.admin import assistant_profile as ap
from gateway.routes.admin.me import me_router

_NO_ROW = object()
_URL = "/auth/me/assistant-profile"


class _Result:
    def __init__(self, row: Any) -> None:
        self._row = row

    def first(self) -> Any:
        return self._row

    def fetchall(self) -> list[Any]:
        return []


class _FakeDB:
    """Records each statement. ``row`` is the member's stored column, or
    ``_NO_ROW`` when the member has no settings row. Postgres does the merge
    in the real route. The fake only answers a value of the right shape, so
    the route's checks on the stored value can be read."""

    def __init__(self, row: Any) -> None:
        self.row = row
        self.fail = False
        self.sql: list[tuple[str, dict[str, Any]]] = []
        self.rolled_back = 0
        #: The addresses in the org, for the alias check (PZ-5). ``None``
        #: answers yes for every address.
        self.in_org: set[str] | None = None
        #: The row of ``ADDRESS_SQL`` (PZ-4): preferred name, zone, display.
        self.address: Any = None

    def _base(self) -> dict[str, Any]:
        return copy.deepcopy(self.row) if isinstance(self.row, dict) else {}

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> _Result:
        if self.fail:
            raise RuntimeError("database away")
        sql, p = str(stmt), dict(params or {})
        self.sql.append((sql, p))
        if "chat_session" in sql:
            # PZ-35: Forget also clears the chat summaries. The SQL is proved
            # in ``test_chat_summary_routes_r8.py`` (R8).
            return _Result(None)
        if sql.startswith("SELECT 1 WHERE EXISTS"):
            # The alias check of PZ-5 (`email_in_org`).
            ok = self.in_org is None or p["email"] in self.in_org
            return _Result((1,) if ok else None)
        if "FROM app_user u LEFT JOIN people p" in sql:
            return _Result(self.address)
        if sql.startswith("SELECT user_id, assistant_profile -> 'apps'"):
            # The row rule of the app settings (BR-2a-1 repair round 2): the
            # fake holds one row, under the session's address.
            if self.row is _NO_ROW:
                return _Result(None)
            apps = self.row.get("apps") if isinstance(self.row, dict) else None
            return _Result((p["m"], apps.get(p["app"]) if isinstance(apps, dict) else None))
        if sql.startswith("SELECT assistant_profile"):
            return _Result(None if self.row is _NO_ROW else (self.row,))
        if sql.startswith("INSERT INTO user_settings"):
            base = self._base()
            base["v"] = 1
            if "pkey" in p:
                base[p["pkey"]] = json.loads(p["pval"])
            else:
                items = base.get(p["lkey"])
                base[p["lkey"]] = [*(items if isinstance(items, list) else []),
                                   json.loads(p["item"])]
            self.row = base
            return _Result((base,))
        if "assistant_profile = NULL" in sql:
            if self.row is not _NO_ROW:
                self.row = None
            return _Result(None)
        if sql.startswith("UPDATE user_settings SET assistant_profile = CASE WHEN "
                          "jsonb_typeof(assistant_profile -> 'apps')"):
            # Forget-all (BR-2a-1): the app settings stay, the words go.
            if self.row is not _NO_ROW:
                apps = self.row.get("apps") if isinstance(self.row, dict) else None
                self.row = {"v": 1, "apps": apps} if isinstance(apps, dict) else None
            return _Result(None)
        # A per-item UPDATE.
        base = self._base()
        items = base.get(p["lkey"])
        if not isinstance(items, list) or not any(
                isinstance(i, dict) and i.get("id") == p["iid"] for i in items):
            return _Result(None)
        if _guards_a_concern(sql, p, items):
            return _Result(None)
        if "patch" in p:
            patch = json.loads(p["patch"])
            base[p["lkey"]] = [{**i, **patch} if i.get("id") == p["iid"] else i
                               for i in items]
        else:
            base[p["lkey"]] = [i for i in items if i.get("id") != p["iid"]]
        self.row = base
        return _Result((base,))


def _guards_a_concern(sql: str, p: dict[str, Any], items: list[Any]) -> bool:
    """PZ-54: the guard of a fact PATCH. A concern changes no row."""
    return "c.e ->> 'kind' = 'concern'" in sql and any(
        i.get("id") == p["iid"] and i.get("kind") == "concern" for i in items)


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> _FakeDB:
    db = _FakeDB({"v": 1, "learning": True, "address": {"name": "VJ"},
                  "facts": [{"id": "f1", "text": "Travels every Friday",
                             "kind": "routine", "source": "chat",
                             "at": "2026-10-23T11:00:00Z"}],
                  "aliases": [{"id": "a1", "alias": "Raj", "email": "raj@fracktal.in"}]})

    @asynccontextmanager
    async def _session(organization_id: Any = None):
        # As `tenant_session`: an exception inside the block rolls back.
        saved = copy.deepcopy(db.row) if db.row is not _NO_ROW else _NO_ROW
        try:
            yield db
        except Exception:
            db.row = saved
            db.rolled_back += 1
            raise

    monkeypatch.setattr(ap, "_tenant_session", _session)
    db.seeded = []

    async def _seed(_db: Any, uid: str) -> dict[str, int]:
        db.seeded.append(uid)
        return {"day_start_hour": 8, "day_end_hour": 19}

    import gateway.routes.tasks.settings as settings

    monkeypatch.setattr(settings, "_seed_from_work_schedule", _seed)
    return db


#: The org of the session (PZ-25). The routes read it from the UserContext.
_ORG = "11111111-1111-4111-8111-111111111111"


def _user(email: str = "ana@alpha.example", org: str | None = _ORG) -> UserContext:
    # No feature at all: the routes need none, as `/auth/me/shell` needs none.
    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access([], roles=["member"]))


def _stored(res: Any) -> dict[str, Any]:
    """The GET body without ``enabled`` (PZ-25) and ``apps`` (BR-2a-1),
    which the read adds."""
    body = res.json()
    assert isinstance(body.pop("enabled"), bool)
    assert isinstance(body.pop("summaries_enabled"), bool)
    assert set(body.pop("apps")) == set(APP_PREFERENCES)
    return body


def _profile_on(monkeypatch: pytest.MonkeyPatch, orgs: str = "") -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "assistant_profile_enabled", True, raising=False)
    monkeypatch.setattr(get_settings(), "assistant_profile_orgs", orgs, raising=False)


def _client(user: UserContext | None = None) -> TestClient:
    app = FastAPI()
    app.include_router(me_router)
    app.dependency_overrides[get_current_user] = lambda: user or _user()
    return TestClient(app)


def _writes(db: _FakeDB) -> list[tuple[str, dict[str, Any]]]:
    return [(s, p) for s, p in db.sql if not s.startswith("SELECT")]


def _put(body: Any, user: UserContext | None = None):
    return _client(user).put(_URL, json=body)


def _detail(res: Any) -> str:
    return json.dumps(res.json().get("detail"))


# ── PUT: the allowlist and the caps ────────────────────────────────────────


class TestThePut:
    @pytest.mark.parametrize("body", [
        {"key": "facts", "value": []},          # a list has its own routes
        {"key": "aliases", "value": []},
        {"key": "v", "value": 2},
        {"key": "Learning", "value": True},
        {"key": "learning"},
        {"value": True},
        {"key": "learning", "value": True, "extra": 1},
        # The body never names the member or the tenant (R5, R11).
        {"key": "learning", "value": True, "user_id": "someone@else.example"},
        {"key": "learning", "value": True,
         "organization_id": "00000000-0000-0000-0000-000000000001"},
        None, [], "learning",
    ])
    def test_a_body_outside_the_allowlist_is_refused(self, fake: _FakeDB, body: Any) -> None:
        res = _put(body)
        assert res.status_code == 422, res.text
        assert fake.sql == []

    @pytest.mark.parametrize(("key", "value", "names"), [
        ("learning", "yes", "true or false"),
        ("learning", 1, "true or false"),
        ("address", "VJ", "an object"),
        ("address", {"name": "x" * (ap.NAME_MAX + 1)}, "40 characters"),
        ("address", {"name": ""}, "empty"),
        ("address", {"formality": "posh"}, "casual, neutral, formal"),
        ("address", {"greeting": "loud"}, "none, brief, warm"),
        ("address", {"nickname": "VJ"}, "unknown key"),
        ("style", {"length": "huge"}, "short, default, detailed"),
        ("style", {"language": "x" * (ap.LANGUAGE_MAX + 1)}, "16 characters"),
        ("style", {"language": "english please"}, "BCP 47"),
        ("style", {"notes": "one"}, "a list"),
        ("style", {"notes": ["a"] * (ap.NOTES_MAX + 1)}, "at most 5"),
        ("style", {"notes": ["x" * (ap.NOTE_MAX + 1)]}, "200 characters"),
        ("style", {"notes": ["a line\nwith a break"]}, "control character"),
        ("style", {"tone": "dry"}, "unknown key"),
    ])
    def test_each_cap_is_a_422_that_names_it(
        self, fake: _FakeDB, key: str, value: Any, names: str,
    ) -> None:
        res = _put({"key": key, "value": value})
        assert res.status_code == 422, res.text
        assert names in _detail(res)
        assert fake.sql == []

    def test_each_cap_admits_its_own_edge(self, fake: _FakeDB) -> None:
        assert _put({"key": "address", "value": {
            "name": "x" * ap.NAME_MAX, "formality": "formal", "greeting": "warm"},
        }).status_code == 200
        assert _put({"key": "style", "value": {
            "length": "detailed", "language": "en-IN",
            "notes": ["x" * ap.NOTE_MAX] * ap.NOTES_MAX}}).status_code == 200
        assert _put({"key": "learning", "value": False}).status_code == 200

    @pytest.mark.parametrize(("value", "names"), [
        ({"brief": {"brief_time": "24:00"}}, "00:00 to 23:59"),
        ({"brief": {"brief_time": "7:30"}}, "HH:MM"),
        ({"brief": {"closeout_time": "18:30:00"}}, "HH:MM"),
        ({"brief": {"brief_time": 730}}, "HH:MM"),
        ({"brief": {"enabled": "no"}}, "true or false"),
        ({"brief": {"enabled": 0}}, "true or false"),
        ({"brief": {"colour": "red"}}, "enabled, brief_time, closeout_time"),
        ({"brief": {}}, "at least one preference"),
        ({"chat": {"follow_up_suggestions": "off"}}, "true or false"),
        ({"nobody": {"enabled": True}}, "the app is one of brief, chat"),
        ({"brief": {"enabled": True}, "other": {}}, "exactly one app"),
        ("brief", "exactly one app"),
    ])
    def test_an_app_setting_is_strict(self, fake: _FakeDB, value: Any, names: str) -> None:
        """BR-2a-1 repair round 1, P1-3: the brief's keys, and nothing else."""
        res = _put({"key": "apps", "value": value})
        assert res.status_code == 422, res.text
        assert names in _detail(res)
        assert fake.sql == []

    def test_an_app_setting_merges_into_its_app(self, fake: _FakeDB) -> None:
        res = _put({"key": "apps", "value": {"brief": {"enabled": False, "brief_time": "06:45"}}})
        assert res.status_code == 200, res.text
        [(sql, params)] = _writes(fake)
        assert params["app"] == "brief"
        assert json.loads(params["pval"]) == {"brief": {"enabled": False, "brief_time": "06:45"}}
        update = sql.split("DO UPDATE SET", 1)[1]
        assert "ARRAY['apps']" in update and "CAST(:app AS text)" in update
        assert "EXCLUDED.assistant_profile" not in update
        assert res.json()["apps"]["brief"] == {
            "enabled": False, "brief_time": "06:45", "closeout_time": "18:30"}
        assert res.json()["address"] == {"name": "VJ"}  # the other keys stay
        for edge in ("00:00", "23:59"):
            assert _put({"key": "apps", "value": {"brief": {"closeout_time": edge}}}
                        ).status_code == 200

    def test_a_chat_write_cannot_set_an_app_setting(self, fake: _FakeDB) -> None:
        res = _client().put(_URL, json={"key": "apps", "value": {"brief": {"enabled": False}}},
                            headers={"X-Profile-Via": "chat"})
        assert res.status_code == 422 and "Settings" in _detail(res)
        assert fake.sql == []

    def test_the_write_merges_one_key_with_jsonb_set(self, fake: _FakeDB) -> None:
        res = _put({"key": "style", "value": {"length": "short"}})
        assert res.status_code == 200, res.text
        [(sql, params)] = _writes(fake)
        assert (params["pkey"], json.loads(params["pval"])) == ("style", {"length": "short"})
        update = sql.split("DO UPDATE SET", 1)[1]
        assert update.lstrip().startswith("assistant_profile = jsonb_set(")
        assert "user_settings.assistant_profile" in update
        assert "EXCLUDED.assistant_profile" not in update
        # An existing row changes in `assistant_profile` only.
        assert "shell_prefs" not in sql and "my_day_prefs" not in sql
        assert "day_start_hour" not in update
        # The first write sets the version.
        assert "ARRAY['v']" in update
        assert "current_setting('app.tenant_id', true)" in sql
        assert "ON CONFLICT (organization_id, user_id)" in sql

    def test_the_answer_is_the_whole_profile(self, fake: _FakeDB) -> None:
        res = _put({"key": "learning", "value": False})
        body = res.json()
        assert body["learning"] is False
        assert body["address"] == {"name": "VJ"}
        assert [f["id"] for f in body["facts"]] == ["f1"]
        assert body["v"] == 1

    def test_a_name_is_stored_trimmed(self, fake: _FakeDB) -> None:
        _put({"key": "address", "value": {"name": "  VJ  "}})
        [(_, params)] = _writes(fake)
        assert json.loads(params["pval"]) == {"name": "VJ"}

    def test_a_member_with_no_row_gets_the_calendar_seed(self, fake: _FakeDB) -> None:
        fake.row = _NO_ROW
        res = _put({"key": "learning", "value": False})
        assert res.status_code == 200, res.text
        [(sql, params)] = _writes(fake)
        assert fake.seeded == ["ana@alpha.example"]
        assert (params["day_start_hour"], params["day_end_hour"]) == (8, 19)
        insert = sql.split("ON CONFLICT", 1)[0]
        assert "day_start_hour" in insert and "jsonb_build_object('v', 1" in insert

    def test_a_member_with_a_row_gets_no_seed(self, fake: _FakeDB) -> None:
        _put({"key": "learning", "value": False})
        assert fake.seeded == []

    def test_the_whole_profile_cap_rolls_the_write_back(self, fake: _FakeDB) -> None:
        fake.row = {"facts": [{"id": f"f{i}", "text": "x" * 300, "kind": "about"}
                              for i in range(20)]}
        before = copy.deepcopy(fake.row)
        res = _put({"key": "learning", "value": False})
        assert res.status_code == 422
        assert res.json()["detail"] == "profile exceeds 6000 characters"
        assert fake.rolled_back == 1
        assert fake.row == before


class TestTheText:
    @pytest.mark.parametrize(("url", "raw"), [
        (f"{_URL}/facts", b'{"text": "half an emoji \\ud83d", "kind": "about"}'),
        (f"{_URL}/aliases", b'{"alias": "R\\udc00j", "email": "raj@fracktal.in"}'),
    ])
    def test_a_lone_surrogate_is_refused_before_postgres(
        self, fake: _FakeDB, url: str, raw: bytes,
    ) -> None:
        """jsonb refuses a lone surrogate, so the route must refuse it first,
        or it answers 503 and not 422. The body is raw bytes, because httpx
        cannot encode it."""
        res = _client().post(url, content=raw, headers={"Content-Type": "application/json"})
        assert res.status_code == 422, res.text
        assert fake.sql == []

    def test_a_lone_surrogate_in_a_put_is_refused(self, fake: _FakeDB) -> None:
        raw = b'{"key": "address", "value": {"name": "V\\ud83dJ"}}'
        res = _client().put(_URL, content=raw, headers={"Content-Type": "application/json"})
        assert res.status_code == 422, res.text
        assert fake.sql == []

    @pytest.mark.parametrize("key", ["address", "style"])
    def test_a_lone_surrogate_in_a_key_is_a_422_not_a_500(self, fake: _FakeDB, key: str) -> None:
        # PZ-1 review, P2: the 422 message named the member's key, and a
        # lone surrogate could not be encoded, so the answer was a 500.
        raw = b'{"key": "%s", "value": {"\\ud800": 1}}' % key.encode()
        res = _client().put(_URL, content=raw, headers={"Content-Type": "application/json"})
        assert res.status_code == 422, res.text
        assert fake.sql == []

    def test_a_nul_is_refused(self, fake: _FakeDB) -> None:
        res = _client().post(f"{_URL}/facts", json={"text": "a \x00 here", "kind": "about"})
        assert res.status_code == 422
        assert fake.sql == []

    def test_the_422_does_not_echo_the_input(self, fake: _FakeDB) -> None:
        res = _client().post(f"{_URL}/facts", json={"text": "secret " * 60, "kind": "about"})
        assert res.status_code == 422
        assert "secret" not in res.text
        assert "300 characters" in res.text


# ── Facts ──────────────────────────────────────────────────────────────────


class TestTheFacts:
    def test_an_add_is_201_and_the_server_sets_id_source_and_at(self, fake: _FakeDB) -> None:
        res = _client().post(f"{_URL}/facts", json={"text": "Lunch at 13:00", "kind": "routine"})
        assert res.status_code == 201, res.text
        fact = res.json()
        assert fact["id"].startswith("f") and fact["id"] != "f1"
        assert (fact["text"], fact["kind"], fact["source"]) == (
            "Lunch at 13:00", "routine", "settings")
        assert fact["at"].endswith("Z") and fact["at"][4] == "-"
        [(sql, params)] = _writes(fake)
        assert params["lkey"] == "facts"
        assert "jsonb_build_array(CAST(:item AS jsonb))" in sql

    @pytest.mark.parametrize("body", [
        {"text": "x", "kind": "secret"},
        {"text": "x"},
        {"kind": "about"},
        {"text": "x" * (ap.FACT_MAX + 1), "kind": "about"},
        {"text": "   ", "kind": "about"},
        # The server sets these, never the body.
        {"text": "x", "kind": "about", "source": "chat"},
        {"text": "x", "kind": "about", "id": "f1"},
        {"text": "x", "kind": "about", "at": "2020-01-01T00:00:00Z"},
        {"text": "x", "kind": "about", "organization_id": "x"},
        {"text": "x", "kind": "about", "user_id": "someone@else.example"},
        None,
    ])
    def test_a_bad_fact_is_refused(self, fake: _FakeDB, body: Any) -> None:
        res = _client().post(f"{_URL}/facts", json=body)
        assert res.status_code == 422, res.text
        assert fake.sql == []

    def test_the_41st_fact_is_refused_and_rolled_back(self, fake: _FakeDB) -> None:
        fake.row = {"facts": [{"id": f"f{i}", "text": "x", "kind": "about"}
                              for i in range(ap.FACTS_MAX)]}
        res = _client().post(f"{_URL}/facts", json={"text": "one more", "kind": "about"})
        assert res.status_code == 422
        assert res.json()["detail"] == "at most 40 facts"
        assert fake.rolled_back == 1
        assert len(fake.row["facts"]) == ap.FACTS_MAX

    def test_an_edit_is_one_update_statement(self, fake: _FakeDB) -> None:
        res = _client().patch(f"{_URL}/facts/f1", json={"kind": "work"})
        assert res.status_code == 200, res.text
        assert res.json()["kind"] == "work"
        assert res.json()["text"] == "Travels every Friday"
        [(sql, params)] = fake.sql
        assert sql.startswith("UPDATE user_settings SET assistant_profile = jsonb_set(")
        assert "jsonb_agg(" in sql and "WITH ORDINALITY" in sql
        assert "current_setting('app.tenant_id', true)" in sql
        assert (params["iid"], json.loads(params["patch"])) == ("f1", {"kind": "work"})

    @pytest.mark.parametrize("body", [
        {}, {"text": None}, {"kind": "secret"}, {"text": "x", "source": "chat"},
        {"text": "x" * (ap.FACT_MAX + 1)},
    ])
    def test_a_bad_edit_is_refused(self, fake: _FakeDB, body: Any) -> None:
        res = _client().patch(f"{_URL}/facts/f1", json=body)
        assert res.status_code == 422, res.text
        assert fake.sql == []

    def test_an_edit_of_an_absent_fact_is_404(self, fake: _FakeDB) -> None:
        assert _client().patch(f"{_URL}/facts/f9", json={"text": "x"}).status_code == 404
        fake.row = _NO_ROW
        assert _client().patch(f"{_URL}/facts/f1", json={"text": "x"}).status_code == 404

    def test_a_delete_is_204_and_one_statement(self, fake: _FakeDB) -> None:
        res = _client().delete(f"{_URL}/facts/f1")
        assert res.status_code == 204
        assert res.content == b""
        [(sql, _)] = fake.sql
        assert sql.startswith("UPDATE user_settings")
        assert "IS DISTINCT FROM" in sql
        assert fake.row["facts"] == []

    def test_a_delete_of_an_absent_fact_is_404(self, fake: _FakeDB) -> None:
        assert _client().delete(f"{_URL}/facts/f9").status_code == 404
        # An alias id is not a fact id.
        assert _client().delete(f"{_URL}/facts/a1").status_code == 404


# ── Aliases ────────────────────────────────────────────────────────────────


class TestTheAliases:
    def test_an_add_is_201(self, fake: _FakeDB) -> None:
        res = _client().post(f"{_URL}/aliases", json={"alias": "Mo", "email": "mo@alpha.example"})
        assert res.status_code == 201, res.text
        assert res.json()["id"].startswith("a")
        assert (res.json()["alias"], res.json()["email"]) == ("Mo", "mo@alpha.example")

    @pytest.mark.parametrize("body", [
        {"alias": "Mo", "email": "not an address"},
        {"alias": "Mo", "email": "mo@nodot"},
        {"alias": "Mo"},
        {"alias": "x" * (ap.ALIAS_MAX + 1), "email": "mo@alpha.example"},
        {"alias": "Mo", "email": "mo@alpha.example", "id": "a1"},
        {"alias": "Mo", "email": "mo@alpha.example", "organization_id": "x"},
    ])
    def test_a_bad_alias_is_refused(self, fake: _FakeDB, body: Any) -> None:
        res = _client().post(f"{_URL}/aliases", json=body)
        assert res.status_code == 422, res.text
        assert fake.sql == []

    def test_the_51st_alias_is_refused(self, fake: _FakeDB) -> None:
        fake.row = {"aliases": [{"id": f"a{i}", "alias": "x", "email": "x@y.z"}
                                for i in range(ap.ALIASES_MAX)]}
        res = _client().post(f"{_URL}/aliases", json={"alias": "Mo", "email": "mo@a.b"})
        assert res.status_code == 422
        assert res.json()["detail"] == "at most 50 aliases"
        assert fake.rolled_back == 1

    def test_an_edit_and_a_delete(self, fake: _FakeDB) -> None:
        res = _client().patch(f"{_URL}/aliases/a1", json={"email": "raj@other.in"})
        assert res.status_code == 200, res.text
        assert res.json() == {"id": "a1", "alias": "Raj", "email": "raj@other.in"}
        assert _client().patch(f"{_URL}/aliases/a9", json={"alias": "R"}).status_code == 404
        assert _client().delete(f"{_URL}/aliases/a9").status_code == 404
        assert _client().delete(f"{_URL}/aliases/a1").status_code == 204
        assert fake.row["aliases"] == []

    def test_an_address_outside_the_org_is_refused_and_writes_nothing(
            self, fake: _FakeDB) -> None:
        """PZ-5: the add and the email of an edit need an address in the org."""
        fake.in_org = {"mo@alpha.example"}
        before = copy.deepcopy(fake.row)
        res = _client().post(f"{_URL}/aliases", json={"alias": "Ed", "email": "Ed@Beta.example"})
        assert res.status_code == 422
        assert res.json()["detail"] == ap.OUTSIDE_ORG
        res = _client().patch(f"{_URL}/aliases/a1", json={"email": "ed@beta.example"})
        assert res.status_code == 422
        assert res.json()["detail"] == ap.OUTSIDE_ORG
        assert fake.row == before
        assert _writes(fake) == []
        # The check reads the address in lower case, in one statement.
        checks = [p for sql, p in fake.sql if sql.startswith("SELECT 1 WHERE EXISTS")]
        assert checks == [{"email": "ed@beta.example"}, {"email": "ed@beta.example"}]
        # An address in the org passes, and a patch of the alias alone needs no check.
        assert _client().post(f"{_URL}/aliases",
                              json={"alias": "Mo", "email": "mo@alpha.example"}).status_code == 201
        assert _client().patch(f"{_URL}/aliases/a1", json={"alias": "R"}).status_code == 200
        assert len([s for s, _ in fake.sql if s.startswith("SELECT 1 WHERE EXISTS")]) == 3

    def test_the_check_names_the_bound_tenant_in_both_tables(self) -> None:
        from gateway.routes.admin import assistant_profile_people as app_

        sql = app_.EMAIL_IN_ORG_SQL
        assert sql.count("current_setting('app.tenant_id', true)") == 2
        assert "FROM people" in sql and "FROM app_user" in sql


# ── Forget everything ──────────────────────────────────────────────────────


class TestTheForget:
    def test_delete_sets_the_column_null(self, fake: _FakeDB) -> None:
        res = _client().delete(_URL)
        assert res.status_code == 204
        [(sql, params), (clear, clear_params)] = fake.sql
        # PZ-35: Forget also clears the chat summaries, by the session's member.
        assert "UPDATE chat_session AS s" in clear
        assert clear_params == {"member": "ana@alpha.example"}
        assert sql.startswith("UPDATE user_settings SET assistant_profile = CASE WHEN")
        assert "ELSE NULL END" in sql
        assert "current_setting('app.tenant_id', true)" in sql
        assert params == {"uid": "ana@alpha.example"}
        assert fake.row is None
        assert _stored(_client().get(_URL)) == ap.empty_profile()

    def test_delete_keeps_the_app_settings(self, fake: _FakeDB) -> None:
        """BR-2a-1 repair round 1, P1-3. An opt-out of the brief is a
        setting, not the member's words. A forget keeps it, so the brief
        does not turn back on."""
        fake.row = {**fake.row, "apps": {"brief": {"enabled": False}}}
        assert _client().delete(_URL).status_code == 204
        assert fake.row == {"v": 1, "apps": {"brief": {"enabled": False}}}
        body = _client().get(_URL).json()
        assert body["apps"]["brief"]["enabled"] is False
        assert body["facts"] == [] and body["address"] == {}


# ── The read ───────────────────────────────────────────────────────────────


class TestTheRead:
    def test_no_row_and_null_read_as_the_empty_profile(self, fake: _FakeDB) -> None:
        empty = {"v": 1, "learning": True, "address": {}, "style": {},
                 "aliases": [], "facts": []}
        fake.row = _NO_ROW
        assert _stored(_client().get(_URL)) == empty
        fake.row = None
        assert _stored(_client().get(_URL)) == empty

    def test_the_read_drops_what_it_does_not_know(self, fake: _FakeDB) -> None:
        fake.row = {
            "v": 1, "learning": "yes", "theme": "dark",
            "address": {"name": "VJ", "formality": "posh", "nickname": "x"},
            "style": {"length": "short", "language": "not a tag", "notes": "x"},
            "facts": [{"id": "f1", "text": "ok", "kind": "about", "source": "fax"},
                      {"id": "f2", "text": "bad kind", "kind": "secret"},
                      {"text": "no id", "kind": "about"}, 7],
            "aliases": [{"id": "a1", "alias": "Raj", "email": "bad"},
                        {"id": "a2", "alias": "Mo", "email": "mo@a.b"}],
        }
        assert _stored(_client().get(_URL)) == {
            "v": 1, "learning": True,
            "address": {"name": "VJ"}, "style": {"length": "short"},
            "facts": [{"id": "f1", "text": "ok", "kind": "about"},
                      {"id": "f2", "text": "bad kind", "kind": "about"}],
            "aliases": [{"id": "a2", "alias": "Mo", "email": "mo@a.b"}],
        }

    def test_an_edit_of_an_item_the_read_drops_is_not_a_503(self, fake: _FakeDB) -> None:
        # PZ-1 verify, finding 2: the write commits, so the answer is a 200.
        fake.row = {"aliases": [{"id": "a1", "alias": "Raj", "email": "bad"}]}
        res = _client().patch(f"{_URL}/aliases/a1", json={"alias": "R"})
        assert res.status_code == 200, res.text
        assert res.json()["id"] == "a1"

    def test_a_json_string_column_reads_too(self, fake: _FakeDB) -> None:
        fake.row = json.dumps({"learning": False})
        assert _client().get(_URL).json()["learning"] is False

    def test_a_failed_read_is_a_503_never_empty(self, fake: _FakeDB) -> None:
        fake.fail = True
        res = _client().get(_URL)
        assert res.status_code == 503
        assert res.json() == {"detail": "unavailable"}


# ── The member and the tenant ──────────────────────────────────────────────


_CALLS = [
    ("get", _URL, None), ("put", _URL, {"key": "learning", "value": True}),
    ("delete", _URL, None),
    ("post", f"{_URL}/facts", {"text": "x", "kind": "about"}),
    ("patch", f"{_URL}/facts/f1", {"text": "x"}), ("delete", f"{_URL}/facts/f1", None),
    ("post", f"{_URL}/aliases", {"alias": "x", "email": "x@y.z"}),
    ("patch", f"{_URL}/aliases/a1", {"alias": "x"}), ("delete", f"{_URL}/aliases/a1", None),
]


def _call(user: UserContext, method: str, url: str, body: Any):
    client = _client(user)
    if body is None:
        return getattr(client, method)(url)
    return client.request(method.upper(), url, json=body)


class TestTheMember:
    @pytest.mark.parametrize(("method", "url", "body"), _CALLS)
    def test_no_session_address_is_a_401(
        self, fake: _FakeDB, method: str, url: str, body: Any,
    ) -> None:
        assert _call(_user(""), method, url, body).status_code == 401
        assert fake.sql == []

    @pytest.mark.parametrize(("method", "url", "body"), _CALLS)
    def test_the_member_is_the_session_s_and_no_org_is_a_parameter(
        self, fake: _FakeDB, method: str, url: str, body: Any,
    ) -> None:
        _call(_user("bo@alpha.example"), method, url, body)
        assert fake.sql
        for sql, params in fake.sql:
            # The alias check of PZ-5 takes the typed address, never a member.
            if sql.startswith("SELECT 1 WHERE EXISTS"):
                assert set(params) == {"email"}
            elif sql.startswith("SELECT user_id, assistant_profile -> 'apps'"):
                # The row rule of the app settings (BR-2a-1 repair round 2)
                # binds the member as ``:m``, as the brief's reader does.
                assert params["m"] == "bo@alpha.example"
            elif "chat_session" in sql:
                # PZ-35: Forget clears the summaries of the session's member.
                assert params == {"member": "bo@alpha.example"}
            else:
                assert params["uid"] == "bo@alpha.example"
            assert not any("org" in k for k in params), params
            assert "current_setting('app.tenant_id', true)" in sql

    @pytest.mark.parametrize(("method", "url", "body"), _CALLS[1:])
    def test_a_failed_write_is_a_503(
        self, fake: _FakeDB, method: str, url: str, body: Any,
    ) -> None:
        fake.fail = True
        res = _call(_user(), method, url, body)
        assert res.status_code == 503
        assert res.json() == {"detail": "unavailable"}


# ── The change count (PZ-2) ────────────────────────────────────────────────


def _gen(member: str = "ana@alpha.example") -> int:
    from acb_common import assistant_profile as shared

    return shared.generation(member)


class TestTheChangeCount:
    """Each committed write moves the member's change count, so the
    executor's cached block is read again on the next turn (§5.1). A
    refused or failed write moves nothing."""

    @pytest.mark.parametrize(("method", "url", "body"), _CALLS[1:])
    def test_a_committed_write_moves_the_count(
        self, fake: _FakeDB, method: str, url: str, body: Any,
    ) -> None:
        before = _gen("ANA@alpha.example")
        res = _call(_user(), method, url, body)
        assert res.status_code < 300, res.text
        assert _gen() == before + 1

    @pytest.mark.parametrize(("method", "url", "body", "code"), [
        ("put", _URL, {"key": "learning", "value": "yes"}, 422),
        ("post", f"{_URL}/facts", {"text": "", "kind": "about"}, 422),
        ("patch", f"{_URL}/facts/f9", {"text": "x"}, 404),
        ("delete", f"{_URL}/facts/f9", None, 404),
        ("patch", f"{_URL}/aliases/a9", {"alias": "x"}, 404),
        ("delete", f"{_URL}/aliases/a9", None, 404),
        ("get", _URL, None, 200),
    ])
    def test_a_refused_write_or_a_read_moves_nothing(
        self, fake: _FakeDB, method: str, url: str, body: Any, code: int,
    ) -> None:
        before = _gen()
        assert _call(_user(), method, url, body).status_code == code
        assert _gen() == before

    def test_a_cap_that_rolls_back_moves_nothing(self, fake: _FakeDB) -> None:
        fake.row = {"v": 1, "facts": [
            {"id": f"f{i}", "text": "x", "kind": "about"} for i in range(40)]}
        before = _gen()
        res = _call(_user(), "post", f"{_URL}/facts", {"text": "y", "kind": "about"})
        assert res.status_code == 422
        assert _gen() == before

    def test_a_failed_write_moves_nothing(self, fake: _FakeDB) -> None:
        fake.fail = True
        before = _gen()
        assert _call(_user(), "delete", _URL, None).status_code == 503
        assert _gen() == before

    def test_forget_all_then_a_turn_gives_no_block(
        self, fake: _FakeDB, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The cache holds the block for a minute. A forget-all in this
        process ends it, so the next turn carries no block."""
        from acb_common import get_settings
        from orchestrator import executor as ex

        monkeypatch.setattr(get_settings(), "assistant_profile_enabled", True,
                            raising=False)
        monkeypatch.setattr(ex, "_current_run_org",
                            lambda: "11111111-1111-4111-8111-111111111111")
        monkeypatch.setattr(ex, "_verified_run_member", lambda: "ana@alpha.example")
        monkeypatch.setattr(ex, "_read_member_profile",
                            lambda org, m: (fake.row if fake.row is not _NO_ROW else None,
                                            "", "", ""))
        ex._PROFILE_CACHE.clear()
        token = ex._RUN_SOLO_ROOM.set(True)
        try:
            assert "Travels every Friday" in ex._member_profile_block("orchestrator")
            assert _call(_user(), "delete", _URL, None).status_code == 204
            assert ex._member_profile_block("orchestrator") == ""
        finally:
            ex._RUN_SOLO_ROOM.reset(token)
            ex._PROFILE_CACHE.clear()


# ── GET /address, the form of address (PZ-4) ───────────────────────────────


class TestTheAddress:
    """``GET /auth/me/assistant-profile/address`` follows §5.2, D-PZ-5."""

    URL = f"{_URL}/address"

    @pytest.fixture(autouse=True)
    def _on(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # PZ-25: the route answers a name only with the profile on for the org.
        _profile_on(monkeypatch)

    @pytest.mark.parametrize(("stored", "row", "name"), [
        ({"address": {"name": "VJ"}}, ("Viju", "Asia/Kolkata", "Vijay Varada"), "VJ"),
        ({"address": {}}, ("Viju", None, "Vijay Varada"), "Viju"),
        (None, (None, None, "Vijay Varada"), "Vijay"),
        (_NO_ROW, (None, None, "Vijay Varada"), "Vijay"),
        (_NO_ROW, (None, None, "vijay@hathilabs.com"), ""),
        (_NO_ROW, None, ""),
    ])
    def test_the_name_follows_the_order(self, fake: _FakeDB, stored: Any, row: Any,
                                        name: str) -> None:
        fake.row = stored
        fake.address = row
        res = _client().get(self.URL)
        assert res.status_code == 200
        assert res.json() == {"name": name}

    def test_the_member_is_the_session_s_and_the_org_is_the_bound_one(
        self, fake: _FakeDB,
    ) -> None:
        _client(_user("bo@alpha.example")).get(self.URL)
        (read, (sql, params)) = fake.sql
        assert read[1] == {"uid": "bo@alpha.example"}
        assert params == {"m": "bo@alpha.example"}
        assert "current_setting('app.tenant_id', true)" in sql
        assert "{org}" not in sql and ":org" not in sql

    def test_no_session_address_is_a_401(self, fake: _FakeDB) -> None:
        assert _client(_user("")).get(self.URL).status_code == 401
        assert fake.sql == []

    def test_a_fault_is_a_503_never_a_name(self, fake: _FakeDB) -> None:
        fake.fail = True
        res = _client().get(self.URL)
        assert res.status_code == 503
        assert res.json() == {"detail": "unavailable"}

    def test_the_profile_get_is_unchanged(self, fake: _FakeDB) -> None:
        fake.address = ("Viju", "Asia/Kolkata", "Vijay Varada")
        body = _client().get(_URL).json()
        # ``apps`` is the app settings of BR-2a-1, and never a name.
        assert set(body) == {"v", "learning", "address", "style", "aliases", "facts",
                             "enabled", "summaries_enabled", "apps"}
        assert body["address"] == {"name": "VJ"}
        # The profile and the app settings (the row rule), and no name read.
        reads = ("SELECT assistant_profile", "SELECT user_id, assistant_profile -> 'apps'")
        assert [s for s, _ in fake.sql] == [s for s, _ in fake.sql if s.startswith(reads)]


def test_the_count_is_by_lower_case_member_and_bounded(monkeypatch) -> None:
    from acb_common import assistant_profile as shared

    monkeypatch.setattr(shared, "_GENERATIONS", {})
    monkeypatch.setattr(shared, "GENERATIONS_MAX", 3)
    shared.mark_changed(" Ana@Alpha.example ")
    assert shared.generation("ana@alpha.example") == 1
    shared.mark_changed("")
    assert shared._GENERATIONS == {"ana@alpha.example": 1}
    for m in ("b@x.y", "c@x.y", "d@x.y"):
        shared.mark_changed(m)
    assert list(shared._GENERATIONS) == ["b@x.y", "c@x.y", "d@x.y"]
    assert shared.generation("ana@alpha.example") == 0


def test_no_jsonb_cast_sits_beside_a_bind_name() -> None:
    """``:name::jsonb`` reads as a bind called ``name::jsonb`` to SQLAlchemy.
    Every cast here is ``CAST(... AS ...)``."""
    checked = []
    for name in dir(ap):
        value = getattr(ap, name)
        if name.startswith("__") or not name.startswith("_") or not isinstance(value, str):
            continue
        checked.append(name)
        assert "::" not in value, name
    assert {"_READ_SQL", "_PATCH_ITEM_SQL", "_DELETE_ITEM_SQL", "_MERGE_KEY",
            "_APPEND_ITEM", "_FORGET_SQL"} <= set(checked)


# ── PZ-25: the switch per organization (§14.2, D113) ───────────────────────


_IN = "AAAAAAAA-1111-4111-8111-111111111111"
_OUT = "bbbbbbbb-2222-4222-8222-222222222222"


@pytest.mark.parametrize(("master", "orgs", "org", "want"), [
    # The master switch off wins over each list.
    (False, "", _ORG, False),
    (False, _IN, _IN, False),
    (False, "", None, False),
    # On, with an empty list: each organization, but never no organization.
    (True, "", _ORG, True),
    (True, "", _OUT, True),
    (True, "", None, False),
    (True, "", "", False),
    (True, "", "   ", False),
    # On, with a list: only the listed organizations.
    (True, _IN, _IN, True),
    (True, _IN, _OUT, False),
    (True, _IN, None, False),
    # Case and spaces do not matter, on either side.
    (True, f"  {_IN.lower()} ", _IN, True),
    (True, _IN, f" {_IN.lower()}  ", True),
    # An empty entry drops, and the rest still counts.
    (True, f" , ,{_IN},,", _IN, True),
    (True, f" , ,{_IN},,", _OUT, False),
    # A list of only empty entries is the empty list.
    (True, " , , ", _OUT, True),
    # Two organizations.
    (True, f"{_OUT},{_IN}", _OUT, True),
])
def test_enabled_for_follows_the_rule(monkeypatch: pytest.MonkeyPatch, master: bool,
                                      orgs: str, org: str | None, want: bool) -> None:
    from acb_common import assistant_profile as shared
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "assistant_profile_enabled", master, raising=False)
    monkeypatch.setattr(get_settings(), "assistant_profile_orgs", orgs, raising=False)
    assert shared.enabled_for(org) is want


def test_enabled_for_fails_closed_on_a_settings_fault(monkeypatch: pytest.MonkeyPatch) -> None:
    import acb_common
    from acb_common import assistant_profile as shared

    def boom() -> Any:
        raise RuntimeError("no settings")

    monkeypatch.setattr(acb_common, "get_settings", boom)
    assert shared.enabled_for(_ORG) is False


class TestTheRoutesPerOrg:
    """PZ-25: ``enabled`` on the GET, and no name outside the list."""

    def test_the_get_says_enabled_by_the_session_s_org(self, fake: _FakeDB,
                                                       monkeypatch) -> None:
        _profile_on(monkeypatch, orgs=_IN)
        assert _client(_user(org=_IN)).get(_URL).json()["enabled"] is True
        assert _client(_user(org=_OUT)).get(_URL).json()["enabled"] is False
        assert _client(_user(org=None)).get(_URL).json()["enabled"] is False

    def test_the_get_says_disabled_with_the_master_off(self, fake: _FakeDB,
                                                       monkeypatch) -> None:
        _profile_on(monkeypatch, orgs="")
        assert _client(_user(org=_OUT)).get(_URL).json()["enabled"] is True
        from acb_common import get_settings

        monkeypatch.setattr(get_settings(), "assistant_profile_enabled", False)
        assert _client(_user(org=_OUT)).get(_URL).json()["enabled"] is False

    def test_the_address_is_empty_outside_the_list_and_reads_nothing(
        self, fake: _FakeDB, monkeypatch,
    ) -> None:
        _profile_on(monkeypatch, orgs=_IN)
        fake.row = {"address": {"name": "VJ"}}
        fake.address = ("Viju", "Asia/Kolkata", "Vijay Varada")
        res = _client(_user(org=_OUT)).get(f"{_URL}/address")
        assert res.status_code == 200
        assert res.json() == {"name": ""}
        assert fake.sql == []
        assert _client(_user(org=_IN)).get(f"{_URL}/address").json() == {"name": "VJ"}

    def test_a_write_does_not_take_enabled(self, fake: _FakeDB) -> None:
        """``enabled`` is an answer, never a stored key."""
        res = _put({"key": "enabled", "value": True})
        assert res.status_code == 422
        assert _writes(fake) == []


def test_an_entry_that_is_not_a_uuid_warns_once(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
) -> None:
    import logging

    from acb_common import assistant_profile as shared
    from acb_common import get_settings

    shared._parse_orgs.cache_clear()
    raw = f"{_IN}, hathi-labs ,"
    monkeypatch.setattr(get_settings(), "assistant_profile_enabled", True, raising=False)
    monkeypatch.setattr(get_settings(), "assistant_profile_orgs", raw, raising=False)
    with caplog.at_level(logging.WARNING, logger=shared.__name__):
        assert shared.enabled_for(_IN) is True
        assert shared.enabled_for(_OUT) is False
    warned = [r for r in caplog.records if r.getMessage() == "assistant_profile.orgs.not_a_uuid"]
    assert [getattr(r, "entry", None) for r in warned] == ["hathi-labs"]
    shared._parse_orgs.cache_clear()


# ── A concern (PZ-54, personalization.md §20.1) ────────────────────────────

_CONCERN = {"text": "overdue invoices", "kind": "concern"}
_OFFER = {"X-Profile-Via": "chat", "X-Profile-Offer": "1"}
_STORED_CONCERN = {"id": "fc1", "text": "overdue invoices", "kind": "concern",
                   "source": "chat", "at": "2026-11-28T09:00:00Z"}


def _concerns(monkeypatch: pytest.MonkeyPatch, orgs: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "assistant_profile_concerns_orgs", orgs,
                        raising=False)


def _with_concern(fake: _FakeDB) -> None:
    fake.row["facts"].append(dict(_STORED_CONCERN))


def _detail_of_fact_in(body: Any) -> Any:
    """The 422 detail that :class:`FactIn` gives *body*: the answer before PZ-54."""
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        ap._validate(ap.FactIn, body)
    return json.loads(json.dumps(exc.value.detail))


class TestTheConcern:
    def test_the_kind_is_in_the_parser_and_not_in_a_plain_save(self) -> None:
        from typing import get_args

        from acb_common import assistant_profile as shared

        assert shared.CONCERN == "concern"
        assert (*shared.PLAIN_FACT_KINDS, "concern") == shared.FACT_KINDS
        assert "concern" not in shared.PLAIN_FACT_KINDS
        # The plain fact model keeps its five kinds, so its 422 is as before.
        assert get_args(ap.FactKind) == shared.PLAIN_FACT_KINDS

    def test_a_stored_concern_round_trips(self) -> None:
        from acb_common import assistant_profile as shared

        raw = {"v": 1, "facts": [dict(_STORED_CONCERN)]}
        assert shared.stored_profile(raw)["facts"] == [_STORED_CONCERN]
        assert shared.stored_profile(json.dumps(raw))["facts"] == [_STORED_CONCERN]

    def test_a_concern_counts_in_the_40_facts(self, fake: _FakeDB, monkeypatch) -> None:
        from acb_common import assistant_profile as shared

        _concerns(monkeypatch, _ORG)
        plain = [{"id": f"f{i}", "text": "x", "kind": "about"}
                 for i in range(ap.FACTS_MAX - 1)]
        # The read keeps 40 items at most, a concern among them.
        raw = {"facts": [*plain, dict(_STORED_CONCERN), {"id": "fz", "text": "y",
                                                         "kind": "about"}]}
        read = shared.stored_profile(raw)["facts"]
        assert len(read) == ap.FACTS_MAX and read[-1]["kind"] == "concern"
        # With a concern as the 40th fact, a plain add is the 41st.
        fake.row = {"facts": [*plain, dict(_STORED_CONCERN)]}
        res = _client().post(f"{_URL}/facts", json={"text": "one more", "kind": "about"})
        assert res.status_code == 422 and res.json()["detail"] == "at most 40 facts"
        # And a concern on 40 plain facts is the 41st too.
        fake.row = {"facts": [*plain, {"id": "fy", "text": "y", "kind": "about"}]}
        res = _client().post(f"{_URL}/facts", json=_CONCERN, headers=_OFFER)
        assert res.status_code == 422 and res.json()["detail"] == "at most 40 facts"
        assert len(fake.row["facts"]) == ap.FACTS_MAX

    def test_the_offer_card_keeps_a_concern(self, fake: _FakeDB, monkeypatch) -> None:
        _concerns(monkeypatch, _ORG)
        res = _client().post(f"{_URL}/facts", json=_CONCERN, headers=_OFFER)
        assert res.status_code == 201, res.text
        fact = res.json()
        assert (fact["text"], fact["kind"], fact["source"]) == (
            "overdue invoices", "concern", "chat")
        # The member reads their own concern.
        assert any(f["kind"] == "concern" for f in _client().get(_URL).json()["facts"])

    @pytest.mark.parametrize("headers", [
        {},                                                   # Settings
        {"X-Profile-Via": "chat"},                            # a save with no card
        {"X-Profile-Via": "whatsapp", "X-Profile-Offer": "1"},
        {"X-Profile-Via": "chat", "X-Profile-Offer": "yes"},
        {"X-Profile-Offer": "1"},                             # Settings, with the header
    ])
    def test_no_other_path_keeps_a_concern(self, fake: _FakeDB, monkeypatch,
                                           headers: dict[str, str]) -> None:
        _concerns(monkeypatch, _ORG)
        res = _client().post(f"{_URL}/facts", json=_CONCERN, headers=headers)
        assert res.status_code == 422
        assert res.json()["detail"] == ap.CONCERN_OFFER_ONLY
        assert fake.sql == []

    @pytest.mark.parametrize("body", [
        {**_CONCERN, "area": "goals"}, {**_CONCERN, "source": "settings"},
        {"text": "", "kind": "concern"}, {"text": "x" * (ap.FACT_MAX + 1), "kind": "concern"},
    ])
    def test_a_bad_concern_is_refused(self, fake: _FakeDB, monkeypatch, body: Any) -> None:
        _concerns(monkeypatch, _ORG)
        assert _client().post(f"{_URL}/facts", json=body, headers=_OFFER).status_code == 422
        assert fake.sql == []

    @pytest.mark.parametrize("headers", [{}, _OFFER])
    def test_flag_off_a_concern_is_refused_as_before(self, fake: _FakeDB, monkeypatch,
                                                     headers: dict[str, str]) -> None:
        """Off for the org, the answer is the 422 of :class:`FactIn`, byte for byte."""
        _concerns(monkeypatch, "")
        res = _client().post(f"{_URL}/facts", json=_CONCERN, headers=headers)
        assert res.status_code == 422
        assert res.json()["detail"] == _detail_of_fact_in(_CONCERN)
        assert fake.sql == []
        # Another org on the list does not open it for this one.
        _concerns(monkeypatch, _OUT)
        res = _client().post(f"{_URL}/facts", json=_CONCERN, headers=headers)
        assert res.json()["detail"] == _detail_of_fact_in(_CONCERN)
        assert fake.sql == []

    def test_a_patch_never_makes_a_concern(self, fake: _FakeDB, monkeypatch) -> None:
        _concerns(monkeypatch, "")
        off = _client().patch(f"{_URL}/facts/f1", json={"kind": "concern"})
        assert off.status_code == 422 and ap.CONCERN_OFFER_ONLY not in off.text
        _concerns(monkeypatch, _ORG)
        for headers in ({}, {"X-Profile-Via": "chat"}, _OFFER):
            on = _client().patch(f"{_URL}/facts/f1", json={"kind": "concern"},
                                 headers=headers)
            assert on.status_code == 422 and on.json()["detail"] == ap.CONCERN_OFFER_ONLY
        assert fake.sql == []
        assert fake.row["facts"][0]["kind"] == "routine"

    @pytest.mark.parametrize("headers", [{}, {"X-Profile-Via": "chat"}])
    @pytest.mark.parametrize("body", [{"text": "late invoices"}, {"kind": "work"}])
    def test_a_patch_never_changes_a_concern(self, fake: _FakeDB, headers, body) -> None:
        _with_concern(fake)
        res = _client().patch(f"{_URL}/facts/fc1", json=body, headers=headers)
        assert res.status_code == 422 and res.json()["detail"] == ap.CONCERN_OFFER_ONLY
        assert fake.row["facts"][-1] == _STORED_CONCERN
        # The guard is in the one UPDATE: the read comes only after no row changed.
        update, read = fake.sql[-2], fake.sql[-1]
        assert "c.e ->> 'kind' = 'concern'" in update[0]
        assert read[0].startswith("SELECT assistant_profile")
        # An absent fact is still a 404.
        assert _client().patch(f"{_URL}/facts/f9", json=body).status_code == 404

    # ── "What I watch" (PZ-55, §20.1 item 4) ──

    def test_the_member_edits_the_text_of_a_concern_in_settings(
            self, fake: _FakeDB, monkeypatch) -> None:
        _concerns(monkeypatch, _ORG)
        _with_concern(fake)
        res = _client().patch(f"{_URL}/facts/fc1", json={"text": "late invoices"})
        assert res.status_code == 200, res.text
        assert (res.json()["kind"], res.json()["text"]) == ("concern", "late invoices")
        assert fake.row["facts"][-1] == {**_STORED_CONCERN, "text": "late invoices"}
        # The one UPDATE holds the text guard, and no concern guard.
        [(sql, params)] = _writes(fake)
        assert "(CAST(:patch AS jsonb) - 'text') = CAST('{}' AS jsonb)" in sql
        assert "c.e ->> 'kind' = 'concern'" not in sql
        assert json.loads(params["patch"]) == {"text": "late invoices"}
        # A Settings write records no last change.
        assert ap.LAST_CHANGE not in fake.row

    def test_the_text_guard_is_in_the_sql(self) -> None:
        assert "(CAST(:patch AS jsonb) - 'text')" in ap._PATCH_FACT_TEXT_SQL
        # The chat PATCH keeps the concern guard (PZ-54).
        assert "c.e ->> 'kind' = 'concern'" in ap._PATCH_FACT_CHAT_SQL
        assert "c.e ->> 'kind' = 'concern'" in ap._PATCH_FACT_SQL

    @pytest.mark.parametrize("headers", [{"X-Profile-Via": "chat"}, _OFFER,
                                         {"X-Profile-Via": "whatsapp"}])
    def test_the_chat_never_edits_a_concern(self, fake: _FakeDB, monkeypatch,
                                            headers) -> None:
        _concerns(monkeypatch, _ORG)
        _with_concern(fake)
        res = _client().patch(f"{_URL}/facts/fc1", json={"text": "late invoices"},
                              headers=headers)
        assert res.status_code == 422 and res.json()["detail"] == ap.CONCERN_OFFER_ONLY
        assert fake.row["facts"][-1] == _STORED_CONCERN
        assert "c.e ->> 'kind' = 'concern'" in _writes(fake)[-1][0]

    @pytest.mark.parametrize("field", ["agent", "sandbox", "run_agent"])
    def test_an_agent_session_never_edits_a_concern(self, fake: _FakeDB, monkeypatch,
                                                    field: str) -> None:
        import dataclasses

        _concerns(monkeypatch, _ORG)
        _with_concern(fake)
        user = dataclasses.replace(_user(), **{field: "orchestrator" if field == "run_agent"
                                               else object()})
        res = _client(user).patch(f"{_URL}/facts/fc1", json={"text": "late invoices"})
        assert res.status_code == 422 and res.json()["detail"] == ap.CONCERN_OFFER_ONLY
        assert fake.row["facts"][-1] == _STORED_CONCERN

    @pytest.mark.parametrize("body", [{"kind": "work"}, {"text": "x", "kind": "about"},
                                      {"text": "x", "area": "goals"}])
    def test_settings_changes_only_the_text_of_a_concern(self, fake: _FakeDB, monkeypatch,
                                                         body) -> None:
        _concerns(monkeypatch, _ORG)
        _with_concern(fake)
        res = _client().patch(f"{_URL}/facts/fc1", json=body)
        assert res.status_code == 422 and res.json()["detail"] == ap.CONCERN_OFFER_ONLY
        assert fake.row["facts"][-1] == _STORED_CONCERN

    def test_flag_off_settings_never_edits_a_concern(self, fake: _FakeDB,
                                                     monkeypatch) -> None:
        _concerns(monkeypatch, _OUT)
        _with_concern(fake)
        res = _client().patch(f"{_URL}/facts/fc1", json={"text": "late invoices"})
        assert res.status_code == 422 and res.json()["detail"] == ap.CONCERN_OFFER_ONLY
        assert "c.e ->> 'kind' = 'concern'" in _writes(fake)[-1][0]

    def test_the_edit_names_the_session_member(self, fake: _FakeDB, monkeypatch) -> None:
        """The fake holds one row, so it cannot show the refusal of member B.
        It shows that the UPDATE names the member of the session, never of
        the body. ``test_assistant_profile_concern_r8.py`` C6 proves the 404."""
        _concerns(monkeypatch, _ORG)
        _with_concern(fake)
        _client(_user("bo@alpha.example")).patch(
            f"{_URL}/facts/fc1", json={"text": "late invoices"})
        assert [p["uid"] for _s, p in _writes(fake)] == ["bo@alpha.example"]

    def test_the_read_says_when_the_concerns_are_on(self, fake: _FakeDB,
                                                    monkeypatch) -> None:
        _concerns(monkeypatch, "")
        assert "concerns_enabled" not in _client().get(_URL).json()
        _concerns(monkeypatch, _OUT)
        assert "concerns_enabled" not in _client().get(_URL).json()
        _concerns(monkeypatch, _ORG)
        assert _client().get(_URL).json()["concerns_enabled"] is True

    def test_a_delete_forgets_a_concern(self, fake: _FakeDB) -> None:
        _with_concern(fake)
        assert _client().delete(f"{_URL}/facts/fc1").status_code == 204
        assert [f["id"] for f in fake.row["facts"]] == ["f1"]

    def test_an_undo_never_brings_a_concern_back(self) -> None:
        import time

        now = time.time()
        gone = {"facts": [], ap.LAST_CHANGE: {
            "op": "delete", "list": "facts", "id": "fc1", "at": now,
            "prior": dict(_STORED_CONCERN)}}
        assert ap.undo_last_change(gone, now) == (None, ap.UNDO_CONCERN)
        was = {**_STORED_CONCERN, "kind": "work"}
        changed = {"facts": [was], ap.LAST_CHANGE: {
            "op": "patch", "list": "facts", "id": "fc1", "at": now,
            "prior": dict(_STORED_CONCERN), "after": was}}
        assert ap.undo_last_change(changed, now) == (None, ap.UNDO_CONCERN)
        # The undo of a concern that the chat added removes it.
        added = {"facts": [dict(_STORED_CONCERN)], ap.LAST_CHANGE: {
            "op": "post", "list": "facts", "id": "fc1", "at": now,
            "after": dict(_STORED_CONCERN)}}
        out, why = ap.undo_last_change(added, now)
        assert why == "" and out["facts"] == []

    def test_the_block_drops_a_concern_and_the_export_keeps_it(self) -> None:
        from acb_common import assistant_profile as shared

        plain = {"id": "f1", "text": "Travels every Friday", "kind": "routine"}
        raw = {"v": 1, "facts": [plain, dict(_STORED_CONCERN)]}
        before = shared.render_block({"v": 1, "facts": [plain]}, "Ana")
        assert shared.render_block(raw, "Ana") == before
        assert "overdue invoices" not in shared.member_block(raw, "Ana", "Ana Rao")
        assert shared.render_block({"v": 1, "facts": [dict(_STORED_CONCERN)]}) == ""
        assert shared.has_stored_content({"v": 1, "facts": [dict(_STORED_CONCERN)]}) is False
        assert "overdue invoices (concern" in shared.render_export(raw)

    def test_without_concerns_is_pure(self) -> None:
        from acb_common import assistant_profile as shared

        profile = shared.stored_profile({"facts": [dict(_STORED_CONCERN)]})
        assert shared.without_concerns(profile)["facts"] == []
        assert profile["facts"] == [_STORED_CONCERN]
        assert shared.without_concerns({"address": {}}) == {"address": {}}

    @pytest.mark.parametrize(("orgs", "org", "want"), [
        ("", _ORG, False), (_ORG, _ORG, True), (_ORG.upper(), _ORG, True),
        (f"{_OUT},{_ORG}", _ORG, True), (_OUT, _ORG, False), ("*", _ORG, True),
        ("*", None, False), (_ORG, "", False),
    ])
    def test_concerns_for_follows_the_rule(self, monkeypatch, orgs, org, want) -> None:
        from acb_common import assistant_profile as shared

        _concerns(monkeypatch, orgs)
        assert shared.concerns_for(org) is want

    def test_concerns_for_fails_closed_on_a_settings_fault(self, monkeypatch) -> None:
        import acb_common
        from acb_common import assistant_profile as shared

        def _broken() -> Any:
            raise RuntimeError("settings away")

        monkeypatch.setattr(acb_common, "get_settings", _broken)
        assert shared.concerns_for(_ORG) is False

    def test_no_outside_agent_reaches_the_profile(self) -> None:
        """§20.1 item 1: the MCP gives a concern to the member's own agents
        only. The edge allowlist holds no route of the profile, so an outside
        agent reads no fact at all."""
        from acb_auth.agent_oauth import MCP_ROUTES

        assert not [pair for pair in MCP_ROUTES if "assistant-profile" in pair[1]]
