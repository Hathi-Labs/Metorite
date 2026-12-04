"""The skill routes of AI Studio — the hermetic half (STU-F2a).

Spec: ``project-docs/specs/ai_studio.md`` §7 and §14 F2a. Code:
``gateway/routes/studio/skills.py``. The R8 half, on a real Postgres, is
``test_studio_skills_routes_r8.py``. It proves the walls of the org and of
the member, and two writers at once.

Here the real store runs on a fake session. The fake keeps the two tables
of F1 in memory, filters each statement on the bound org and the member, and
rolls a failed request back. It is patched at ``skills._tenant_session``. The
catalog session is patched at ``actions._tenant_session``.

This file proves:

- the switch: a not-listed org gets 404 on each of the six routes, and a
  listed org and ``*`` get 200 or 201;
- the org and the member come from the session, never from the request;
- the three body checks, in order, before the store session opens;
- WS-STU I1c: a ``connections`` out of the grammar of I1a is 422, on each
  writer of a version, and the store writes nothing;
- the slug rule and the 409 of a slug that the member holds;
- a slug, a name or a description that Postgres refuses is 422, and the
  store writes nothing;
- the state table, each legal and each illegal move, and the return to
  ``draft`` of a published skill that gets a new version;
- a move reads the skill ``FOR UPDATE``. The R8 suite runs two moves at once.

**The mutations (R7).**

* In ``skills._check_body``, comment out the catalog check (the
  ``_catalog_check`` call). ``test_an_unknown_action_is_422_with_its_path``
  goes red, and so does the R8 test of an unknown action.
* In ``skills.set_skill_state``, drop ``for_update=True``.
  ``test_a_move_reads_the_skill_with_its_row_lock`` goes red, and so does the
  R8 test of two moves at once.
"""

from __future__ import annotations

import copy
import json
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from gateway.routes.studio import actions, skills
from gateway.studio import skills_store as store

ORG = str(uuid.uuid4())
OTHER = str(uuid.uuid4())
ANA = "ana@example.test"
BEN = "ben@example.test"
NOT_FOUND = {"detail": "Not found"}


# ── The fake session ───────────────────────────────────────────────────────


class _Result:
    def __init__(self, rows: list[Any] | None = None, rowcount: int = 0) -> None:
        self._rows = list(rows or [])
        self.rowcount = rowcount

    def first(self) -> Any:
        return self._rows[0] if self._rows else None

    def all(self) -> list[Any]:
        return list(self._rows)

    def fetchall(self) -> list[Any]:
        return list(self._rows)


class _Tables:
    """``studio_skills`` and ``studio_skill_versions`` of every org."""

    def __init__(self) -> None:
        self.skills: dict[str, dict[str, Any]] = {}
        self.versions: list[dict[str, Any]] = []
        #: The skill ids that a read took ``FOR UPDATE``, in order.
        self.locks: list[str] = []
        self.clock = datetime(2026, 11, 1, tzinfo=UTC)

    def tick(self) -> datetime:
        self.clock += timedelta(seconds=1)
        return self.clock


def _skill_row(r: dict[str, Any]) -> tuple[Any, ...]:
    return (r["id"], r["name"], r["slug"], r["description"], r["owner_email"],
            r["visibility"], r["state"], r["current_version"], r["created_at"],
            r["updated_at"])


def _version_row(v: dict[str, Any]) -> tuple[Any, ...]:
    return (v["skill_id"], v["version"], v["body"], v["content_hash"], v["created_by"],
            v["created_at"])


class _FakeDB:
    """One session bound to *org*. It runs the six statements of the store,
    and each one filters on the bound org, as RLS does."""

    def __init__(self, tables: _Tables, org: str | None) -> None:
        assert org, "a store session opened with no bound org"
        self.t = tables
        self.org = org

    def _mine(self, member: str, sid: str) -> dict[str, Any] | None:
        row = self.t.skills.get(sid)
        if row and row["org"] == self.org and row["owner_email"] == member:
            return row
        return None

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> _Result:
        sql, p, t = str(stmt), dict(params or {}), self.t
        if sql == store._CREATE_SQL:
            key = (self.org, p["m"], p["slug"])
            if any((r["org"], r["owner_email"], r["slug"]) == key for r in t.skills.values()):
                return _Result()
            now = t.tick()
            row = {"id": str(uuid.uuid4()), "org": self.org, "name": p["name"],
                   "slug": p["slug"], "description": p["desc"], "owner_email": p["m"],
                   "visibility": "private", "state": "draft", "current_version": None,
                   "created_at": now, "updated_at": now}
            t.skills[row["id"]] = row
            return _Result([_skill_row(row)])
        if sql in (store._GET_SQL, store._GET_SQL + " FOR UPDATE"):
            if sql.endswith(" FOR UPDATE"):
                t.locks.append(p["id"])
            row = self._mine(p["m"], p["id"])
            return _Result([_skill_row(row)] if row else [])
        if sql == store._LIST_SQL:
            rows = [r for r in t.skills.values()
                    if r["org"] == self.org and r["owner_email"] == p["m"]]
            rows.sort(key=lambda r: r["updated_at"], reverse=True)
            return _Result([_skill_row(r) for r in rows])
        if sql == store._SET_STATE_SQL:
            row = self._mine(p["m"], p["id"])
            if row:
                row["state"] = p["st"]
                row["updated_at"] = t.tick()
            return _Result(rowcount=1 if row else 0)
        if sql == store._ADD_VERSION_SQL:
            row = self._mine(p["m"], p["id"])
            if row is None:
                return _Result()
            row["current_version"] = (row["current_version"] or 0) + 1
            row["updated_at"] = t.tick()
            v = {"org": self.org, "skill_id": row["id"], "version": row["current_version"],
                 "body": json.loads(p["body"]), "content_hash": p["hash"],
                 "created_by": p["m"], "created_at": row["updated_at"]}
            t.versions.append(v)
            return _Result([_version_row(v)])
        if sql == store._GET_VERSION_SQL:
            row = self._mine(p["m"], p["id"])
            want = None if row is None else (p["v"] or row["current_version"])
            for v in t.versions:
                if row and v["org"] == self.org and v["skill_id"] == row["id"] \
                        and v["version"] == want:
                    return _Result([_version_row(v)])
            return _Result()
        if sql == store._LIST_VERSIONS_SQL:
            row = self._mine(p["m"], p["id"])
            found = [v for v in t.versions
                     if row and v["org"] == self.org and v["skill_id"] == row["id"]]
            found.sort(key=lambda v: v["version"], reverse=True)
            return _Result([(v["skill_id"], v["version"], v["content_hash"], v["created_by"],
                             v["created_at"]) for v in found])
        raise AssertionError(f"an unexpected statement: {sql[:80]}")


class _CatalogDB:
    def __init__(self, world: Any) -> None:
        self.world = world

    async def execute(self, stmt: Any, params: Any = None) -> _Result:
        return _Result(self.world.workflows)


@pytest.fixture
def world(monkeypatch):
    w = SimpleNamespace(tables=_Tables(), org=None, workflows=[], log=[], store_calls=[])

    @asynccontextmanager
    async def _store_session(*args: Any):
        w.store_calls.append(args)
        w.log.append("store-open")
        snapshot = copy.deepcopy((w.tables.skills, w.tables.versions))
        try:
            yield _FakeDB(w.tables, w.org)
        except BaseException:
            w.tables.skills, w.tables.versions = snapshot
            raise
        finally:
            w.log.append("store-close")

    @asynccontextmanager
    async def _catalog_session(*args: Any):
        w.log.append("catalog-open")
        try:
            yield _CatalogDB(w)
        finally:
            w.log.append("catalog-close")

    monkeypatch.setattr(skills, "_tenant_session", _store_session)
    monkeypatch.setattr(actions, "_tenant_session", _catalog_session)
    _open(monkeypatch, "*")
    return w


def _open(monkeypatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "studio_orgs", value)


def _client(world: Any, org: str | None = ORG, email: str = ANA) -> TestClient:
    app = FastAPI()
    app.include_router(actions.router)

    def _user() -> UserContext:
        # The auth layer binds the session's org. The fake session reads it.
        world.org = org
        return UserContext(email=email, role=UserRole.EMPLOYEE,
                           access=build_access(["feature:studio"]), organization_id=org)

    app.dependency_overrides[get_current_user] = _user
    return TestClient(app)


#: Two door ops of the real catalog.
_DOORS = sorted(r["id"] for r in actions._manifest_rows())
A1, A2 = _DOORS[0], _DOORS[1]


def _body(actions_: list[str] | None = None, **extra: Any) -> dict[str, Any]:
    return {"description": "Use this when someone asks for a quote.",
            "instructions": "Read the price list, then fill the template.",
            "actions": [A1, A2] if actions_ is None else actions_, **extra}


def _create(c: TestClient, name: str = "Quotes", body: dict[str, Any] | None = None,
            **kw: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {"name": name, **kw}
    if body is not None:
        payload["body"] = body
    r = c.post("/studio/skills", json=payload)
    assert r.status_code == 201, r.text
    return r.json()


def _deep(n: int) -> str:
    """JSON text of *n* nested lists, built by hand: ``json.dumps`` of such a
    value would overflow first."""
    return "[" * n + "]" * n


def _deep_payload(n: int, *, envelope: bool = True) -> str:
    body = ('{"description": "d", "instructions": "i", "actions": [], '
            f'"cards": {_deep(n)}}}')
    return f'{{"name": "Deep", "body": {body}}}' if envelope else f'{{"body": {body}}}'


def _six(c: TestClient, sid: str) -> list[Any]:
    """One call of each route."""
    return [
        c.get("/studio/skills"),
        c.post("/studio/skills", json={"name": "Other", "body": _body()}),
        c.get(f"/studio/skills/{sid}"),
        c.get(f"/studio/skills/{sid}/versions/1"),
        c.post(f"/studio/skills/{sid}/versions", json={"body": _body()}),
        c.patch(f"/studio/skills/{sid}/state", json={"state": "published"}),
    ]


def _eight(c: TestClient, sid: str) -> list[Any]:
    """The six routes, the history and the undo of F7a, and the test run of
    F4b (``test_studio_skill_tests_route.py`` holds the rest of its cases)."""
    return [
        *_six(c, sid),
        c.get(f"/studio/skills/{sid}/versions"),
        c.post(f"/studio/skills/{sid}/undo", json={"expected_version": 1}),
        c.post(f"/studio/skills/{sid}/tests/run", json={}),
    ]


# ── The switch ─────────────────────────────────────────────────────────────


class TestTheSwitch:
    def test_a_not_listed_org_gets_404_on_each_route(self, monkeypatch, world):
        sid = _create(_client(world), body=_body())["skill"]["id"]
        world.log.clear()
        world.store_calls.clear()
        _open(monkeypatch, OTHER)
        answers = _eight(_client(world), sid)
        assert [r.status_code for r in answers] == [404] * 9
        assert all(r.json() == NOT_FOUND for r in answers)
        # The switch runs first: no session, no catalog read.
        assert world.log == [] and world.store_calls == []

    def test_empty_opens_no_org(self, monkeypatch, world):
        _open(monkeypatch, "")
        assert _client(world).get("/studio/skills").status_code == 404

    def test_no_org_gets_404_even_with_star(self, world):
        assert _client(world, org=None).get("/studio/skills").status_code == 404

    @pytest.mark.parametrize("listed", ["*", f"{OTHER}, {ORG.upper()}"], ids=["star", "two-orgs"])
    def test_a_listed_org_and_star_get_200_or_201(self, monkeypatch, world, listed):
        _open(monkeypatch, listed)
        c = _client(world)
        sid = _create(c, body=_body())["skill"]["id"]
        assert [r.status_code for r in _six(c, sid)] == [200, 201, 200, 200, 201, 200]

    def test_the_routes_join_the_one_studio_router(self):
        paths = {(m, r.path) for r in actions.router.routes for m in r.methods}
        assert {("GET", "/studio/skills"), ("POST", "/studio/skills"),
                ("GET", "/studio/skills/{skill_id}"),
                ("GET", "/studio/skills/{skill_id}/versions/{version}"),
                ("POST", "/studio/skills/{skill_id}/versions"),
                ("PATCH", "/studio/skills/{skill_id}/state"),
                ("GET", "/studio/skills/{skill_id}/versions"),
                ("POST", "/studio/skills/{skill_id}/undo"),
                ("POST", "/studio/skills/{skill_id}/tests/run")} <= paths
        assert skills.router is actions.router
        from pathlib import Path

        main = Path(actions.__file__).resolve().parents[2] / "main.py"
        assert main.read_text(encoding="utf-8").count("gateway.routes.studio") == 1


# ── The org and the member ─────────────────────────────────────────────────


class TestTheOrgAndTheMember:
    def test_the_session_takes_no_org_from_the_route(self, world):
        c = _client(world)
        sid = _create(c, body=_body())["skill"]["id"]
        _six(c, sid)
        assert world.store_calls and all(args == () for args in world.store_calls)

    def test_a_body_that_names_an_org_or_an_owner_changes_nothing(self, world):
        c = _client(world)
        got = _create(c, body={**_body(), "owner_email": BEN, "organization_id": OTHER},
                      organization_id=OTHER, owner_email=BEN, visibility="org",
                      state="published")
        row = world.tables.skills[got["skill"]["id"]]
        assert (row["org"], row["owner_email"]) == (ORG, ANA)
        assert (row["visibility"], row["state"]) == ("private", "draft")
        assert world.tables.versions[0]["created_by"] == ANA
        r = c.post(f"/studio/skills/{row['id']}/versions",
                   json={"body": _body(), "owner_email": BEN, "organization_id": OTHER})
        assert r.status_code == 201
        assert world.tables.versions[-1]["created_by"] == ANA

    def test_a_query_that_names_an_org_or_an_owner_changes_nothing(self, world):
        _create(_client(world, email=BEN), name="Bens")
        mine = _create(_client(world), name="Mine")["skill"]["id"]
        r = _client(world).get("/studio/skills",
                               params={"organization_id": OTHER, "owner_email": BEN})
        assert [s["id"] for s in r.json()["skills"]] == [mine]

    @pytest.mark.parametrize("org,email", [(ORG, BEN), (OTHER, ANA)],
                             ids=["same-org-other-member", "other-org"])
    def test_a_skill_of_another_member_or_org_is_not_found(self, world, org, email):
        theirs = _create(_client(world, org=org, email=email), body=_body())["skill"]["id"]
        before = copy.deepcopy(world.tables.skills[theirs])
        c = _client(world)
        answers = [
            c.get(f"/studio/skills/{theirs}"),
            c.get(f"/studio/skills/{theirs}/versions/1"),
            c.post(f"/studio/skills/{theirs}/versions", json={"body": _body()}),
            c.patch(f"/studio/skills/{theirs}/state", json={"state": "archived"}),
            c.get(f"/studio/skills/{theirs}/versions"),
            c.post(f"/studio/skills/{theirs}/undo", json={"expected_version": 1}),
        ]
        assert [r.status_code for r in answers] == [404] * 6
        assert all(r.json() == NOT_FOUND for r in answers)
        assert c.get("/studio/skills").json()["skills"] == []
        assert world.tables.skills[theirs] == before
        assert len(world.tables.versions) == 1

    def test_an_answer_names_no_owner(self, world):
        c = _client(world)
        sid = _create(c, body=_body())["skill"]["id"]
        for r in _six(c, sid):
            text = r.text
            assert "owner_email" not in text and "created_by" not in text
            assert ANA not in text


# ── The body checks ────────────────────────────────────────────────────────


class TestTheBodyChecks:
    def test_a_body_1500_levels_deep_is_422_on_create(self, world):
        r = _client(world).post("/studio/skills", content=_deep_payload(1500),
                                headers={"content-type": "application/json"})
        assert r.status_code == 422, r.text
        assert "deeper than 20" in r.json()["detail"]
        assert world.tables.skills == {}

    def test_a_body_1500_levels_deep_is_422_on_a_new_version(self, world):
        c = _client(world)
        sid = _create(c)["skill"]["id"]
        r = c.post(f"/studio/skills/{sid}/versions", content=_deep_payload(1500, envelope=False),
                   headers={"content-type": "application/json"})
        assert r.status_code == 422, r.text
        assert world.tables.versions == []

    def test_a_deep_body_with_a_bad_envelope_is_422_not_500(self, world):
        # No name: a model error must not echo the deep input back.
        r = _client(world).post(
            "/studio/skills", content='{"body": {"cards": ' + _deep(1500) + "}}",
            headers={"content-type": "application/json"})
        assert r.status_code == 422, r.text

    def test_a_body_too_deep_to_parse_is_never_500(self, world):
        r = _client(world).post("/studio/skills", content=_deep_payload(20000),
                                headers={"content-type": "application/json"})
        assert r.status_code in (400, 422), r.text

    def test_the_depth_cap_is_20(self, world):
        c = _client(world)

        def nest(n: int) -> Any:
            value: Any = []
            for _ in range(n - 1):
                value = [value]
            return value

        assert c.post("/studio/skills", json={"name": "Twenty", "body": {
            **_body(), "cards": nest(20)}}).status_code == 201
        r = c.post("/studio/skills", json={"name": "Deeper", "body": {
            **_body(), "cards": nest(21)}})
        assert r.status_code == 422 and "deeper than 20" in r.json()["detail"]

    def test_an_unknown_action_is_422_with_its_path(self, world):
        c = _client(world)
        r = c.post("/studio/skills", json={"name": "Quotes",
                                           "body": _body([A1, "crm.no_such_op"])})
        assert r.status_code == 422
        assert r.json()["detail"].startswith("$.actions[1]:")
        assert "crm.no_such_op" in r.json()["detail"]
        assert world.tables.skills == {}
        sid = _create(c, name="Other")["skill"]["id"]
        r = c.post(f"/studio/skills/{sid}/versions", json={"body": _body(["nope.op"])})
        assert r.status_code == 422 and r.json()["detail"].startswith("$.actions[0]:")
        assert world.tables.versions == []

    def test_a_connection_out_of_the_grammar_is_422_and_writes_nothing(self, world):
        """WS-STU I1c. The route refuses a ``connections`` that breaks the
        grammar of I1a, on create and on a new version, and no row lands."""
        c = _client(world)
        r = c.post("/studio/skills", json={"name": "Quotes",
                                           "body": _body(connections=["no space ok"])})
        assert r.status_code == 422
        assert r.json()["detail"].startswith("body.connections: connection 1 of the skill")
        assert world.tables.skills == {}
        sid = _create(c, name="Other")["skill"]["id"]
        r = c.post(f"/studio/skills/{sid}/versions",
                   json={"body": _body(connections=["zoho", "zoho"])})
        assert r.status_code == 422 and "twice" in r.json()["detail"]
        assert world.tables.versions == []
        ok = c.post(f"/studio/skills/{sid}/versions", json={"body": _body(
            connections=["zoho", {"name": "mcp:crm", "as": "member", "scopes": ["read"]}])})
        assert ok.status_code == 201

    def test_a_duplicate_action_is_422_with_its_path(self, world):
        r = _client(world).post("/studio/skills", json={"name": "Quotes",
                                                        "body": _body([A1, A2, A1])})
        assert r.status_code == 422
        assert r.json()["detail"].startswith("$.actions[2]:")
        assert "twice" in r.json()["detail"]

    def test_more_than_35_actions_is_422(self, world):
        many = [f"workflow:{uuid.uuid4()}" for _ in range(36)]
        world.workflows = [SimpleNamespace(id=a.removeprefix("workflow:"), name=a) for a in many]
        r = _client(world).post("/studio/skills", json={"name": "Many", "body": _body(many)})
        assert r.status_code == 422 and "at most 35" in r.json()["detail"]
        assert _client(world).post("/studio/skills", json={
            "name": "Enough", "body": _body(many[:35])}).status_code == 201

    def test_a_class_b_or_c_action_is_legal_in_a_draft(self, world):
        writes = [r["id"] for r in actions._manifest_rows() if r["class"] in ("B", "C")]
        assert writes
        assert _client(world).post("/studio/skills", json={
            "name": "Writes", "body": _body(writes[:3])}).status_code == 201

    def test_a_published_workflow_of_the_org_is_an_action(self, world):
        wid = uuid.uuid4()
        world.workflows = [SimpleNamespace(id=wid, name="Flow")]
        assert _client(world).post("/studio/skills", json={
            "name": "Flow", "body": _body([f"workflow:{wid}"])}).status_code == 201

    def test_an_oversized_body_is_422(self, world):
        big = _body(instructions="x" * (store.MAX_BODY_BYTES + 1))
        r = _client(world).post("/studio/skills", json={"name": "Big", "body": big})
        assert r.status_code == 422 and "bytes" in r.json()["detail"]
        assert world.tables.skills == {}

    @pytest.mark.parametrize("body", [
        {"instructions": "i"},
        {"description": "d", "instructions": " "},
        {"description": "d", "instructions": "i", "actions": "crm.read"},
        {"description": "d", "instructions": "i", "actions": [""]},
        {"description": "d", "instructions": "i", "n": 1e300},
    ])
    def test_the_store_check_refuses_a_bad_body(self, world, body):
        r = _client(world).post("/studio/skills", json={"name": "Bad", "body": body})
        assert r.status_code == 422
        assert world.tables.skills == {}

    @pytest.mark.parametrize("payload", [None, [], "x", {"name": 5}, {"body": {}},
                                         {"name": "x", "body": [1]}])
    def test_a_bad_envelope_is_422(self, world, payload):
        r = _client(world).post("/studio/skills", json=payload)
        assert r.status_code == 422
        assert world.store_calls == []

    def test_the_checks_run_before_the_store_session(self, world):
        _client(world).post("/studio/skills", json={"name": "Quotes", "body": _body()})
        assert world.log == ["catalog-open", "catalog-close", "store-open", "store-close"]

    def test_no_actions_reads_no_catalog(self, world):
        _client(world).post("/studio/skills", json={"name": "Q", "body": _body([])})
        assert world.log == ["store-open", "store-close"]

    def test_the_counts_are_checked_before_the_catalog(self, world):
        _client(world).post("/studio/skills", json={"name": "Q", "body": _body([A1, A1])})
        assert world.log == []

    @pytest.mark.parametrize("bad", ["nope", "123", "' OR 1=1 --"])
    def test_a_bad_skill_id_is_422(self, world, bad):
        c = _client(world)
        answers = [
            c.get(f"/studio/skills/{bad}"),
            c.get(f"/studio/skills/{bad}/versions/1"),
            c.post(f"/studio/skills/{bad}/versions", json={"body": _body()}),
            c.patch(f"/studio/skills/{bad}/state", json={"state": "archived"}),
        ]
        assert [r.status_code for r in answers] == [422] * 4
        assert world.store_calls == []

    @pytest.mark.parametrize("bad", ["0", "-1", "abc", "1.5", "9999999999"])
    def test_a_bad_version_number_is_422(self, world, bad):
        sid = _create(_client(world), body=_body())["skill"]["id"]
        assert _client(world).get(f"/studio/skills/{sid}/versions/{bad}").status_code == 422

    def test_a_missing_version_is_404(self, world):
        sid = _create(_client(world), body=_body())["skill"]["id"]
        r = _client(world).get(f"/studio/skills/{sid}/versions/2")
        assert r.status_code == 404 and r.json() == NOT_FOUND
        assert _client(world).get(f"/studio/skills/{uuid.uuid4()}").json() == NOT_FOUND


# ── The slug ───────────────────────────────────────────────────────────────


class TestTheSlug:
    @pytest.mark.parametrize("name,slug", [
        ("Quotes", "quotes"),
        ("  Layoff Plan!! ", "layoff-plan"),
        ("Café quotes", "cafe-quotes"),
        ("--a--b--", "a-b"),
        ("x" * 63 + " y", "x" * 63),
        ("a" * 200, "a" * 64),
    ])
    def test_the_slug_comes_from_the_name(self, name, slug):
        assert skills.slug_from_name(name) == slug

    def test_an_absent_slug_comes_from_the_name(self, world):
        assert _create(_client(world), name="Price Quotes")["skill"]["slug"] == "price-quotes"

    def test_a_given_slug_is_kept(self, world):
        assert _create(_client(world), name="Quotes", slug="q-1")["skill"]["slug"] == "q-1"

    def test_a_name_with_no_slug_is_422(self, world):
        r = _client(world).post("/studio/skills", json={"name": "日本語"})
        assert r.status_code == 422 and world.store_calls == []

    def test_a_bad_slug_is_422(self, world):
        assert _client(world).post("/studio/skills", json={
            "name": "Q", "slug": "Not A Slug"}).status_code == 422

    def test_a_slug_that_the_member_holds_is_409_and_names_no_slug(self, world):
        c = _client(world)
        _create(c, name="Quotes", slug="secret-layoff-plan")
        r = c.post("/studio/skills", json={"name": "Again", "slug": "secret-layoff-plan",
                                           "body": _body()})
        assert r.status_code == 409
        assert r.json() == {
            "detail": "You already have a skill with this name. Choose another name."}
        assert "secret" not in r.text and "layoff" not in r.text
        assert len(world.tables.skills) == 1 and world.tables.versions == []

    @pytest.mark.parametrize(("field", "value"), [
        ("slug", "quotes\n"),
        ("name", "Quotes\x00"),
        ("description", "Prices\x00 and terms"),
        ("name", "Quotes \ud83d"),
        ("description", "Half \ud83d of a pair"),
    ], ids=["slug_final_newline", "name_nul", "description_nul", "name_lone_surrogate",
            "description_lone_surrogate"])
    def test_text_that_postgres_refuses_is_422_and_writes_nothing(self, world, field, value):
        """The fake session runs no CHECK, so only the store's own refusal
        makes this 422. The R8 suite proves the 500 that it prevents."""
        payload = {"name": "Quotes", "slug": "quotes", "description": "", field: value}
        # json.dumps escapes the NUL and the surrogate, as a browser does.
        r = _client(world).post("/studio/skills", content=json.dumps(payload),
                                headers={"content-type": "application/json"})
        assert r.status_code == 422, r.text
        assert field in r.json()["detail"]
        assert "Quotes" not in r.text and "Prices" not in r.text and "Half" not in r.text
        assert world.tables.skills == {} and world.tables.versions == []

    def test_another_member_may_hold_the_same_slug(self, world):
        _create(_client(world), name="Quotes")
        assert _create(_client(world, email=BEN), name="Quotes")["skill"]["slug"] == "quotes"


# ── The states ─────────────────────────────────────────────────────────────


_STATES = ("draft", "published", "paused", "archived")
_LEGAL = {
    ("draft", "published"), ("draft", "archived"),
    ("published", "paused"), ("published", "archived"),
    ("paused", "published"), ("paused", "archived"),
    ("archived", "draft"),
}


def test_state_machine_table():
    """The table of §7. A change to it changes this test on purpose."""
    assert set(skills.TRANSITIONS) == set(store.STATES) == set(_STATES)
    assert {(a, b) for a, targets in skills.TRANSITIONS.items() for b in targets} == _LEGAL


class TestTheStates:
    @pytest.mark.parametrize("start", _STATES)
    @pytest.mark.parametrize("target", _STATES)
    def test_each_move(self, world, start, target):
        c = _client(world)
        sid = _create(c, body=_body())["skill"]["id"]
        world.tables.skills[sid]["state"] = start
        r = c.patch(f"/studio/skills/{sid}/state", json={"state": target})
        if start == target or (start, target) in _LEGAL:
            assert r.status_code == 200, r.text
            assert r.json()["skill"]["state"] == target
            assert world.tables.skills[sid]["state"] == target
        else:
            assert r.status_code == 409, r.text
            assert world.tables.skills[sid]["state"] == start
        assert world.tables.skills[sid]["visibility"] == "private"

    @pytest.mark.parametrize(("start", "target", "detail"), [
        ("archived", "published", "The skill is archived. It cannot move to published."),
        ("draft", "paused", "The skill is a draft. It cannot move to paused."),
        ("published", "draft", "The skill is published. It cannot move to draft."),
    ])
    def test_an_illegal_move_names_the_state(self, world, start, target, detail):
        c = _client(world)
        sid = _create(c, body=_body())["skill"]["id"]
        world.tables.skills[sid]["state"] = start
        r = c.patch(f"/studio/skills/{sid}/state", json={"state": target})
        assert r.status_code == 409 and r.json() == {"detail": detail}

    def test_a_move_reads_the_skill_with_its_row_lock(self, world):
        """The first read of a move takes the row ``FOR UPDATE``. So a second
        move waits, then reads the state that the first move wrote. The R8
        suite runs the two moves at once."""
        c = _client(world)
        sid = _create(c, body=_body())["skill"]["id"]
        assert world.tables.locks == []
        r = c.patch(f"/studio/skills/{sid}/state", json={"state": "published"})
        assert r.status_code == 200, r.text
        assert world.tables.locks == [sid]

    def test_the_same_state_is_a_no_op(self, world):
        c = _client(world)
        sid = _create(c, body=_body())["skill"]["id"]
        before = copy.deepcopy(world.tables.skills[sid])
        assert c.patch(f"/studio/skills/{sid}/state", json={"state": "draft"}).status_code == 200
        assert world.tables.skills[sid] == before

    def test_a_publish_with_no_version_is_409(self, world):
        c = _client(world)
        sid = _create(c)["skill"]["id"]
        r = c.patch(f"/studio/skills/{sid}/state", json={"state": "published"})
        assert r.status_code == 409 and r.json()["detail"] == "Add a version first"
        assert world.tables.skills[sid]["state"] == "draft"

    def test_a_publish_checks_the_catalog_again(self, world):
        wid = uuid.uuid4()
        world.workflows = [SimpleNamespace(id=wid, name="Flow")]
        c = _client(world)
        sid = _create(c, body=_body([A1, f"workflow:{wid}"]))["skill"]["id"]
        world.workflows = []  # the workflow is no longer published
        r = c.patch(f"/studio/skills/{sid}/state", json={"state": "published"})
        assert r.status_code == 422 and r.json()["detail"].startswith("$.actions[1]:")
        assert world.tables.skills[sid]["state"] == "draft"

    def test_an_unknown_state_is_422(self, world):
        c = _client(world)
        sid = _create(c, body=_body())["skill"]["id"]
        assert c.patch(f"/studio/skills/{sid}/state",
                       json={"state": "deleted"}).status_code == 422

    def test_a_new_version_of_a_published_skill_returns_it_to_draft(self, world):
        c = _client(world)
        sid = _create(c, body=_body())["skill"]["id"]
        assert c.patch(f"/studio/skills/{sid}/state",
                       json={"state": "published"}).json()["skill"]["state"] == "published"
        r = c.post(f"/studio/skills/{sid}/versions", json={"body": _body([A2])})
        assert r.status_code == 201
        assert r.json()["skill"]["state"] == "draft"
        assert r.json()["skill"]["current_version"] == r.json()["version"]["version"] == 2
        assert world.tables.skills[sid]["state"] == "draft"
        got = c.get(f"/studio/skills/{sid}").json()
        assert got["skill"]["state"] == "draft" and got["version"]["body"]["actions"] == [A2]

    def test_a_version_that_comes_in_during_a_move_is_409(self, world, monkeypatch):
        c = _client(world)
        sid = _create(c, body=_body())["skill"]["id"]
        real = store.set_state

        async def late_version(db, member, skill_id, state):
            # Another request stores version 2 before this move takes the row.
            world.tables.skills[skill_id]["current_version"] = 2
            return await real(db, member, skill_id, state)

        monkeypatch.setattr(store, "set_state", late_version)
        r = c.patch(f"/studio/skills/{sid}/state", json={"state": "published"})
        assert r.status_code == 409 and r.json()["detail"] == skills.CHANGED
        assert world.tables.skills[sid]["state"] == "draft"

    def test_create_with_a_body_gives_version_1(self, world):
        got = _create(_client(world), body=_body())
        assert got["skill"]["current_version"] == got["version"]["version"] == 1
        assert got["skill"]["state"] == "draft" and got["skill"]["visibility"] == "private"
        assert _create(_client(world), name="Bare")["version"] is None


# ── Hidden characters (WS-STU F1b) ─────────────────────────────────────────

_ZWSP, _TAG_A, _RLO, _BOM = chr(0x200B), chr(0xE0041), chr(0x202E), chr(0xFEFF)
#: The kept texts of the shared cases, by id.
_KEPT = {c["id"]: c["text"] for c in json.loads(
    (Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "hidden_text_cases.json")
    .read_text(encoding="utf-8"))["kept"]}


def _hidden(path: str, at: int, ch: str) -> str:
    return (f"{path}: This text holds a hidden character at position {at} "
            f"(U+{ord(ch):04X}). Remove it.")


class TestTheHiddenCharacters:
    """The store refuses a character that no person sees (F1b). The route
    gives the sentence of the store as 422 and writes nothing. A body check
    runs before the store session opens. A publish or a resume of a stored
    body with such a character is 422 too.

    Mutation: drop the ``body_hidden_problem`` term in ``set_skill_state``.
    ``test_a_publish_or_a_resume_of_a_stored_hidden_character_is_422`` goes red.
    """

    @pytest.mark.parametrize(("payload", "detail"), [
        ({"name": "Quotes" + _ZWSP}, _hidden("name", 7, _ZWSP)),
        ({"name": "Quotes", "description": "Prices" + _TAG_A},
         _hidden("description", 7, _TAG_A)),
        ({"name": "Quotes", "body": _body(description="Use" + _ZWSP)},
         _hidden("body.description", 4, _ZWSP)),
        ({"name": "Quotes", "body": _body(instructions=_RLO + "Read")},
         _hidden("body.instructions", 1, _RLO)),
        ({"name": "Quotes", "body": _body(cards=[{"title": "T" + _TAG_A}])},
         _hidden("body.cards[0].title", 2, _TAG_A)),
        ({"name": "Quotes", "body": _body(**{"note" + _BOM: 1})},
         _hidden("body key 4", 5, _BOM)),
    ], ids=["name", "description", "body_description", "body_instructions",
            "nested_string", "body_key"])
    def test_a_create_with_a_hidden_character_is_422_and_writes_nothing(
            self, world, payload, detail):
        r = _client(world).post("/studio/skills", json=payload)
        assert r.status_code == 422, r.text
        assert r.json() == {"detail": detail}
        assert "Prices" not in r.text and "note" not in r.text
        assert world.tables.skills == {} and world.tables.versions == []
        if "body" in payload:
            assert "store-open" not in world.log  # the body check runs first

    @pytest.mark.parametrize(("body", "detail"), [
        (_body(instructions="Read" + _ZWSP), _hidden("body.instructions", 5, _ZWSP)),
        (_body(tests=[{"q": "x", "k" + _RLO: "y"}]), _hidden("body.tests[0] key 2", 2, _RLO)),
    ], ids=["instructions", "nested_key"])
    def test_a_new_version_with_a_hidden_character_is_422_and_writes_nothing(
            self, world, body, detail):
        c = _client(world)
        sid = _create(c, body=_body())["skill"]["id"]
        world.log.clear()
        r = c.post(f"/studio/skills/{sid}/versions", json={"body": body})
        assert r.status_code == 422 and r.json() == {"detail": detail}
        assert len(world.tables.versions) == 1
        assert world.tables.skills[sid]["current_version"] == 1
        assert "store-open" not in world.log

    @pytest.mark.parametrize("start", ["draft", "paused"])
    def test_a_publish_or_a_resume_of_a_stored_hidden_character_is_422(self, world, start):
        c = _client(world)
        sid = _create(c, body=_body())["skill"]["id"]
        # A row that a store before F1b kept. The fake session runs no check.
        world.tables.versions[0]["body"]["instructions"] = "Read" + _TAG_A + " the list."
        world.tables.skills[sid]["state"] = start
        r = c.patch(f"/studio/skills/{sid}/state", json={"state": "published"})
        assert r.status_code == 422, r.text
        assert r.json() == {"detail": _hidden("body.instructions", 5, _TAG_A)}
        assert world.tables.skills[sid]["state"] == start

    @pytest.mark.parametrize(("field", "value", "detail"), [
        ("name", "Quotes" + _ZWSP, _hidden("name", 7, _ZWSP)),
        ("description", "Use" + _TAG_A, _hidden("description", 4, _TAG_A)),
    ], ids=["name", "description"])
    def test_a_publish_of_a_stored_hidden_name_or_description_is_422(
            self, world, field, value, detail):
        """A store before F1b kept a hidden character in a column too. The
        publish gate reads both columns, after the body.
        Mutation: drop the column terms of the gate -> red."""
        c = _client(world)
        sid = _create(c, body=_body())["skill"]["id"]
        world.tables.skills[sid][field] = value
        r = c.patch(f"/studio/skills/{sid}/state", json={"state": "published"})
        assert r.status_code == 422, r.text
        assert r.json() == {"detail": detail}
        assert world.tables.skills[sid]["state"] == "draft"

    def test_a_live_skill_with_a_stored_hidden_character_can_still_pause(self, world):
        """A member must be able to stop a skill that an older store kept."""
        c = _client(world)
        sid = _create(c, body=_body())["skill"]["id"]
        world.tables.versions[0]["body"]["instructions"] = "Read" + _ZWSP
        world.tables.skills[sid]["state"] = "published"
        r = c.patch(f"/studio/skills/{sid}/state", json={"state": "paused"})
        assert r.status_code == 200 and world.tables.skills[sid]["state"] == "paused"
        r = c.patch(f"/studio/skills/{sid}/state", json={"state": "archived"})
        assert r.status_code == 200

    def test_the_kept_scripts_save_publish_and_read_back_byte_equal(self, world):
        c = _client(world)
        name = "Plan " + _KEPT["persian_zwnj"] + " " + _KEPT["heart_vs16"]
        body = _body(description=_KEPT["hindi_zwj"] + " " + _KEPT["bengali_zwj"],
                     instructions=_KEPT["family_emoji"] + "\n" + _KEPT["keycap_one"])
        sid = _create(c, name=name, body=body)["skill"]["id"]
        assert c.patch(f"/studio/skills/{sid}/state",
                       json={"state": "published"}).status_code == 200
        read = c.get(f"/studio/skills/{sid}").json()
        assert read["skill"]["name"] == name and read["version"]["body"] == body


# ── History and one-step undo (STU-F7a) ────────────────────────────────────
#
# **The mutations (R7).**
#
# * F1. In ``skills.undo_skill_version``,
#   drop ``for_update=True`` from the first read.
#   ``test_an_undo_reads_the_skill_with_its_row_lock`` goes red, and so does
#   the R8 test of two undos at once.
# * F2. In ``skills.undo_skill_version``, drop the ``_precheck`` call or the
#   ``_catalog_check`` call. ``test_an_undo_to_a_refused_version_is_422_and_writes_nothing``
#   goes red.
# * F3. In ``skills.undo_skill_version``, write the row by any other path than
#   ``store.add_version``. ``test_the_undo_route_writes_only_through_add_version``
#   goes red.
# * F4. In ``skills._history_out``, add ``body``.
#   ``test_the_history_holds_no_body`` goes red.


def _two(c: TestClient) -> str:
    sid = _create(c, body=_body([A1]))["skill"]["id"]
    assert c.post(f"/studio/skills/{sid}/versions", json={"body": _body([A2])}).status_code == 201
    return sid


class TestTheTestsCarryForward:
    """F4a. The route of a new version keeps the ``tests`` of the newest
    version when the new body omits the key. The undo copies exactly.

    Mutation: remove the ``store.carry_tests`` call in
    ``skills.add_skill_version``. ``test_a_body_with_no_tests_keeps_them`` goes red.
    """

    TESTS = [{"id": "t1", "input": "Quote for Acme",
              "expect": [{"action": "tool:create_lead", "fields": {"company": "Acme"}}]}]

    def _versions(self, world, sid):
        return [v["body"] for v in world.tables.versions if str(v["skill_id"]) == sid]

    def test_a_body_with_no_tests_keeps_them(self, world):
        c = _client(world)
        sid = _create(c, body=_body([A1], tests=self.TESTS))["skill"]["id"]
        r = c.post(f"/studio/skills/{sid}/versions", json={"body": _body([A2])})
        assert r.status_code == 201, r.text
        assert r.json()["version"]["body"]["tests"] == self.TESTS
        assert self._versions(world, sid)[-1]["tests"] == self.TESTS

    def test_an_explicit_empty_list_clears_them(self, world):
        c = _client(world)
        sid = _create(c, body=_body([A1], tests=self.TESTS))["skill"]["id"]
        assert c.post(f"/studio/skills/{sid}/versions",
                      json={"body": _body([A2], tests=[])}).status_code == 201
        assert self._versions(world, sid)[-1]["tests"] == []
        # A later save with no key carries the empty list, so none come back.
        assert c.post(f"/studio/skills/{sid}/versions",
                      json={"body": _body([A1])}).status_code == 201
        assert "tests" not in self._versions(world, sid)[-1]

    def test_a_new_list_replaces_them(self, world):
        c = _client(world)
        sid = _create(c, body=_body([A1], tests=self.TESTS))["skill"]["id"]
        new = [{"id": "z", "input": "Hi", "expect": []}]
        assert c.post(f"/studio/skills/{sid}/versions",
                      json={"body": _body([A2], tests=new)}).status_code == 201
        assert self._versions(world, sid)[-1]["tests"] == new

    def test_a_skill_with_no_tests_gains_none(self, world):
        c = _client(world)
        sid = _create(c, body=_body([A1]))["skill"]["id"]
        assert c.post(f"/studio/skills/{sid}/versions",
                      json={"body": _body([A2])}).status_code == 201
        assert "tests" not in self._versions(world, sid)[-1]

    def test_an_undo_copies_the_old_body_exactly(self, world):
        c = _client(world)
        sid = _create(c, body=_body([A1]))["skill"]["id"]  # version 1: no tests
        assert c.post(f"/studio/skills/{sid}/versions",
                      json={"body": _body([A2], tests=self.TESTS)}).status_code == 201
        r = c.post(f"/studio/skills/{sid}/undo", json={"expected_version": 2})
        assert r.status_code == 201, r.text
        assert self._versions(world, sid)[-1] == self._versions(world, sid)[0]
        assert "tests" not in self._versions(world, sid)[-1]

    def test_carried_tests_that_pass_the_size_limit_are_the_normal_422(self, world):
        """The route's own check counts the sent body. The carried tests grow
        it, so the store check after the carry refuses it. The member gets
        the same 422 text as for any body that is too large, and no version
        is written."""
        c = _client(world)
        # F4b caps an input at 2000 characters.
        fat = [{"id": f"t{i}", "input": "x" * 2_000, "expect": []} for i in range(20)]
        sid = _create(c, body=_body([A1], tests=fat))["skill"]["id"]
        room = store.MAX_BODY_BYTES - len(json.dumps(_body([A2]))) - 100
        body = _body([A2], instructions="x" * room)
        assert len(json.dumps(body)) < store.MAX_BODY_BYTES
        before = len(world.tables.versions)
        r = c.post(f"/studio/skills/{sid}/versions", json={"body": body})
        assert r.status_code == 422 and "bytes" in r.json()["detail"], r.text
        assert len(world.tables.versions) == before


class TestHistoryAndUndo:
    def test_the_history_lists_newest_first_with_no_body(self, world):
        c = _client(world)
        sid = _two(c)
        r = c.get(f"/studio/skills/{sid}/versions")
        assert r.status_code == 200
        rows = r.json()["versions"]
        assert [v["version"] for v in rows] == [2, 1]
        assert all(set(v) == {"version", "created_by", "created_at", "content_hash"}
                   for v in rows)
        assert [v["created_by"] for v in rows] == [ANA, ANA]

    def test_the_history_holds_no_body(self):
        src = Path(skills.__file__).read_text(encoding="utf-8")
        start = src.index("def _history_out")
        assert "body" not in src[start: src.index("def _version_out")].split('"""')[2]

    def test_an_undo_writes_a_copy_of_the_version_before(self, world):
        c = _client(world)
        sid = _two(c)
        r = c.post(f"/studio/skills/{sid}/undo", json={"expected_version": 2})
        assert r.status_code == 201, r.text
        got = r.json()
        assert got["skill"]["current_version"] == 3 and got["version"]["version"] == 3
        v = {x["version"]: x for x in world.tables.versions}
        assert v[3]["body"] == v[1]["body"] and v[3]["content_hash"] == v[1]["content_hash"]
        assert v[2]["body"]["actions"] == [A2] and v[1]["body"]["actions"] == [A1]
        # A second undo is a plain undo of the newest version: back to v2.
        r = c.post(f"/studio/skills/{sid}/undo", json={"expected_version": 3})
        assert r.status_code == 201 and r.json()["version"]["version"] == 4
        assert {x["version"]: x for x in world.tables.versions}[4]["body"]["actions"] == [A2]

    def test_a_stale_expected_version_is_409_and_writes_nothing(self, world):
        c = _client(world)
        sid = _two(c)
        r = c.post(f"/studio/skills/{sid}/undo", json={"expected_version": 1})
        assert r.status_code == 409 and r.json() == {"detail": skills.CHANGED}
        assert len(world.tables.versions) == 2

    @pytest.mark.parametrize("make", ["none", "one"])
    def test_nothing_to_undo_is_409(self, world, make):
        c = _client(world)
        if make == "none":
            sid = _create(c)["skill"]["id"]
            want = {"expected_version": 0}
        else:
            sid = _create(c, body=_body())["skill"]["id"]
            want = {"expected_version": 1}
        r = c.post(f"/studio/skills/{sid}/undo", json=want)
        assert r.status_code == 409 and r.json() == {"detail": "Nothing to undo"}

    def test_an_undo_of_a_published_skill_leaves_it_a_draft(self, world):
        c = _client(world)
        sid = _two(c)
        assert c.patch(f"/studio/skills/{sid}/state",
                       json={"state": "published"}).status_code == 200
        r = c.post(f"/studio/skills/{sid}/undo", json={"expected_version": 2})
        assert r.status_code == 201 and r.json()["skill"]["state"] == "draft"

    def test_an_undo_to_a_refused_version_is_422_and_writes_nothing(self, world):
        c = _client(world)
        sid = _two(c)
        world.tables.versions[0]["body"]["actions"] = ["nope.op"]
        r = c.post(f"/studio/skills/{sid}/undo", json={"expected_version": 2})
        assert r.status_code == 422
        assert len(world.tables.versions) == 2
        assert world.tables.skills[sid]["current_version"] == 2

    def test_an_undo_reads_the_skill_with_its_row_lock(self, world):
        c = _client(world)
        sid = _two(c)
        world.tables.locks.clear()
        c.post(f"/studio/skills/{sid}/undo", json={"expected_version": 2})
        assert world.tables.locks == [sid]

    def test_an_undo_names_the_caller_as_the_maker(self, world):
        c = _client(world)
        sid = _two(c)
        c.post(f"/studio/skills/{sid}/undo",
               json={"expected_version": 2, "created_by": BEN, "organization_id": OTHER})
        assert world.tables.versions[-1]["created_by"] == ANA
        assert world.tables.versions[-1]["org"] == ORG

    def test_the_undo_route_writes_only_through_add_version(self):
        src = Path(skills.__file__).read_text(encoding="utf-8")
        start = src.index("async def undo_skill_version")
        body = src[start: src.index('@router.patch("/skills/{skill_id}/state")')]
        assert "store.add_version(" in body
        for banned in ("INSERT", "UPDATE", "text(", "execute(", "create_skill"):
            assert banned not in body


# ── WS-STU I1c: the grammar of ``connections`` in a skill body ─────────────


def _with_connections(value: Any) -> dict[str, Any]:
    return _body(connections=value)


@pytest.mark.parametrize("value, words", [
    ("zoho", "must be a list"),
    ({"name": "zoho"}, "must be a list"),
    ([""], "connection 1 of the skill is not mcp:<server> or a provider id"),
    (["zoho", "has space"], "connection 2 of the skill is not mcp:<server>"),
    ([7], "connection 1 of the skill is not mcp:<server>"),
    ([{"as": "org"}], "connection 1 of the skill is not mcp:<server>"),
    ([{"name": "zoho", "token": "x"}], "has a key that is not name, as or scopes"),
    ([{"name": "zoho", "as": "admin"}], "the as of connection 1 of the skill"),
    ([{"name": "zoho", "scopes": "read"}], "the scopes of connection 1 of the skill"),
    ([{"name": "zoho", "scopes": ["re ad"]}], "the scopes of connection 1 of the skill"),
    ([{"name": "zoho", "scopes": ["read", "read"]}], "the scopes of connection 1"),
    (["zoho", {"name": "zoho", "as": "org"}], "names a connection twice"),
    ([f"mcp:s{i}" for i in range(33)], "at most 32 connections"),
], ids=["text", "object", "empty", "space", "number", "no_name", "extra_key", "bad_as",
        "scopes_text", "scope_space", "scope_twice", "twice", "too_many"])
def test_precheck_refuses_connections_out_of_the_grammar(value: Any, words: str) -> None:
    """WS-STU I1c. ``skills._precheck`` refuses each break of the grammar of
    I1a with a 422 and the sentence of ``graph.trigger_connection_issues``.
    The refusal says "skill", never "trigger", and never echoes a value.
    Mutation: drop the ``_connections_problem`` call of ``_precheck``. Each
    case goes red."""
    with pytest.raises(HTTPException) as refused:
        skills._precheck(_with_connections(value))
    assert refused.value.status_code == 422
    text_ = str(refused.value.detail)
    assert text_.startswith("body.connections: ") and words in text_
    assert "trigger" not in text_ and "has space" not in text_ and "token" not in text_


@pytest.mark.parametrize("value", [
    [], ["zoho"], ["mcp:crm", "api:tally"],
    [{"name": "zoho", "as": "org"}, {"name": "mcp:crm", "as": "member", "scopes": ["read"]}],
    [f"mcp:s{i}" for i in range(32)],
], ids=["empty", "one", "two", "objects", "thirty_two"])
def test_precheck_takes_connections_in_the_grammar(value: Any) -> None:
    """WS-STU I1c. A body in the grammar passes, and its value stays."""
    body = _with_connections(value)
    skills._precheck(body)
    assert body["connections"] == value
