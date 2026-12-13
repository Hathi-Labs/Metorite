"""AROH-DEMO S9 (task 6295): the Studio apps of the Kaveri demo.

Code: ``scripts/demo_seed/aroh_mfg/studio.py``.

Two halves:

* **Hermetic.** The pure builder: 3 to 5 apps, each on a storyline of
  ``world.STORYLINES``, the same output on each call, no repeated id, each
  manifest valid by ``validate_manifest``, no key that reaches outside the
  draft, and no URL or real address. A recording Api proves that ``seed`` and
  ``reset`` call only the four package routes, and never a publish, an
  install or a share.
* **R8.** The seed runs against the REAL route handlers of
  ``gateway/routes/studio/packages.py`` on a phase-4-promoted database, as the
  app role under FORCE RLS. ``seed`` -> ``verify`` -> ``seed`` -> ``verify``
  -> ``reset`` -> ``verify``. Another package of the OWNER, and a row of
  another org with the same manifest id, stay after the reset. It skips with
  no ``TENANT_LADDER_DATABASE_URL``.

Run::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_aroh_mfg_studio.py -v -rs
"""

from __future__ import annotations

import json
import re
from contextlib import contextmanager
from datetime import date
from typing import Any

import pytest

world = pytest.importorskip(
    "scripts.demo_seed.aroh_mfg.world",
    reason="scripts/demo_seed/aroh_mfg/world.py is absent (slice S0 has not landed)")

from scripts.demo_seed.aroh_mfg import run, studio  # noqa: E402
from scripts.demo_seed.aroh_mfg.ctx import Ctx, monday_of  # noqa: E402

TODAY = date(2026, 12, 16)
ORG = str(world.ORG_ID)
LINK = re.compile(r"https?://|www\.|://", re.IGNORECASE)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
#: The keys that could reach outside a private draft.
OUTSIDE_KEYS = ("connections", "workflows", "skill", "shell", "runtime", "contributes",
                "logo", "pages", "nav", "roles", "extends", "slots", "needs", "overrides")


# ==========================================================================
# Hermetic: the builder
# ==========================================================================

def test_three_to_five_apps_each_on_a_storyline() -> None:
    items = studio.build_items()
    assert 3 <= len(items) <= 5
    stories = {s.key for s in world.STORYLINES}
    assert {i.storyline for i in items} <= stories
    # Every storyline has an app.
    assert {i.storyline for i in items} == stories


def test_the_builder_is_deterministic() -> None:
    assert studio.build_items() == studio.build_items()
    assert json.dumps([i.manifest for i in studio.build_items()], sort_keys=True) == \
        json.dumps([i.manifest for i in studio.build_items()], sort_keys=True)


def test_no_duplicate_ids() -> None:
    items = studio.build_items()
    keys = [i.key for i in items]
    mids = [i.manifest["id"] for i in items]
    assert len(set(keys)) == len(keys)
    assert len(set(mids)) == len(mids)
    assert tuple(mids) == studio.MANIFEST_IDS
    assert all(m.startswith("kaveri-") for m in mids)
    for i in items:
        views = [v["id"] for v in i.manifest["views"]]
        actions = [a["id"] for a in i.manifest["actions"]]
        assert len(set(views)) == len(views) and len(set(actions)) == len(actions)


def test_each_manifest_is_valid_for_the_store() -> None:
    from acb_common.studio_manifest import validate_manifest

    for i in studio.build_items():
        assert validate_manifest(i.manifest) == [], i.key


def test_each_manifest_holds_only_the_draft_keys() -> None:
    for i in studio.build_items():
        m = i.manifest
        assert set(m) <= studio.ALLOWED_KEYS, i.key
        for k in OUTSIDE_KEYS:
            assert k not in m, (i.key, k)
        for obj in m["objects"]:
            assert "samples" not in obj
            for f in obj["fields"]:
                assert f["type"] not in ("url", "email", "phone", "relation"), (i.key, f)
        for a in m["actions"]:
            assert a["uses"].startswith(f"object:{m['objects'][0]['name']}."), a
            assert "set" not in a


def test_each_form_and_board_names_a_field_of_its_object() -> None:
    for i in studio.build_items():
        obj = i.manifest["objects"][0]
        keys = {f["key"] for f in obj["fields"]}
        ids = {a["id"] for a in i.manifest["actions"]}
        for v in i.manifest["views"]:
            if v["block"] == "form":
                assert set(v["fields"]) <= keys and v["submit"] in ids
            if v["block"] == "board":
                assert v["group_by"] in keys and v["card"]["title"] in keys
            if v["block"] == "table":
                assert set(v["columns"]) <= keys


def test_no_url_and_no_real_address_in_the_text() -> None:
    text = json.dumps([i.manifest for i in studio.build_items()])
    assert not LINK.search(text)
    for e in EMAIL.findall(text):
        assert e.lower().endswith(".example"), e


def test_the_ages_are_in_the_past() -> None:
    ages = [i.days_ago for i in studio.build_items()]
    assert all(1 <= a <= 30 for a in ages)


def test_run_lists_studio_last() -> None:
    assert run.MODULES[-1] == "studio"
    assert run.MODULES.count("studio") == 1


# ==========================================================================
# Hermetic: the calls (a recording Api)
# ==========================================================================

class _Result:
    def __init__(self, row: Any) -> None:
        self.row = row

    def fetchone(self) -> Any:
        return self.row


class _Conn:
    def __init__(self, slug: str = "kaveri-demo", bound: str = ORG) -> None:
        self.slug, self.bound, self.sql = slug, bound, []

    def execute(self, sql: str, params: Any = None) -> _Result:
        self.sql.append((sql, params))
        if "current_setting" in sql:
            return _Result((self.bound,))
        if "FROM organization" in sql:
            return _Result((self.slug,))
        return _Result(None)

    @contextmanager
    def transaction(self):
        yield


class _Api:
    """The gateway as the seed sees it. It holds packages in a dict."""

    def __init__(self, others: list[dict[str, Any]] | None = None, off: bool = False) -> None:
        self.calls: list[tuple[str, str, Any]] = []
        self.packages: dict[str, dict[str, Any]] = {p["id"]: p for p in (others or [])}
        self.n = 0
        self.off = off

    def call(self, method: str, path: str, as_: str = world.OWNER.email, **kw: Any) -> Any:
        self.calls.append((method, path, kw.get("json")))
        assert as_ == world.OWNER.email
        if self.off:
            raise RuntimeError(f"{method} {path} -> 404: Not found")
        if (method, path) == ("POST", "/studio/packages"):
            self.n += 1
            pid = f"p{self.n}"
            self.packages[pid] = {"id": pid, "manifest_id": kw["json"]["id"]}
            return {"package": {"id": pid}}
        if (method, path) == ("GET", "/studio/packages"):
            return {"packages": list(self.packages.values())}
        m = re.fullmatch(r"/studio/packages/([^/]+)/delete-preview", path)
        if method == "GET" and m:
            return {"confirm": "c" * 64}
        m = re.fullmatch(r"/studio/packages/([^/]+)", path)
        if method == "DELETE" and m:
            assert kw["json"] == {"confirm": "c" * 64}
            del self.packages[m.group(1)]
            return {"deleted": True}
        raise AssertionError(f"a call outside the four routes: {method} {path}")


def _route(method: str, path: str) -> tuple[str, str]:
    return method, re.sub(r"^/studio/packages/[^/]+", "/studio/packages/{id}", path) \
        if path != "/studio/packages" else path


def _ctx(api: _Api, conn: _Conn | None = None) -> Ctx:
    return Ctx(conn=conn or _Conn(), api=api, org_id=ORG, anchor=monday_of(TODAY),
               today=TODAY)


def test_seed_calls_only_the_four_routes_and_makes_each_app_once() -> None:
    api = _Api()
    ctx = _ctx(api)
    studio.seed(ctx)
    studio.seed(ctx)
    assert {_route(m, p) for m, p, _ in api.calls} <= set(studio.ROUTES)
    for _m, p, _ in api.calls:
        for word in ("versions", "install", "share", "template", "keep", "approval",
                     "actions", "chat", "assistant", "logo"):
            assert word not in p, p
    mids = sorted(p["manifest_id"] for p in api.packages.values())
    assert mids == sorted(studio.MANIFEST_IDS)


def test_reset_deletes_only_the_seeded_manifest_ids() -> None:
    mine = {"id": "keep-1", "manifest_id": "owner-own-app"}
    api = _Api(others=[mine])
    ctx = _ctx(api)
    studio.seed(ctx)
    studio.reset(ctx)
    assert list(api.packages.values()) == [mine]
    deleted = [p for m, p, _ in api.calls if m == "DELETE"]
    assert "/studio/packages/keep-1" not in deleted


def test_seed_dates_each_draft_before_the_run_day() -> None:
    api, conn = _Api(), _Conn()
    studio.seed(_ctx(api, conn))
    stamps = [params for sql, params in conn.sql if sql.startswith("UPDATE apps")]
    assert len(stamps) == len(studio.build_items())
    for params, item in zip(stamps, studio.build_items(), strict=True):
        assert params[0].date() == date.fromordinal(TODAY.toordinal() - item.days_ago)
        assert params[3] == ORG and params[5] == item.manifest["id"]


def test_a_dark_gateway_names_the_flag() -> None:
    with pytest.raises(RuntimeError, match="STUDIO_ORGS"):
        studio.seed(_ctx(_Api(off=True)))


@pytest.mark.parametrize("slug", ["default", "northwind-demo"])
def test_the_guard_refuses_kite_and_northwind(slug: str) -> None:
    api = _Api()
    with pytest.raises(RuntimeError, match="not ours"):
        studio.seed(_ctx(api, _Conn(slug=slug)))
    assert api.calls == []


def test_the_guard_refuses_another_bound_tenant() -> None:
    api = _Api()
    with pytest.raises(RuntimeError, match="bound tenant"):
        studio.reset(_ctx(api, _Conn(bound="00000000-0000-0000-0000-000000000000")))
    assert api.calls == []


# ==========================================================================
# R8: the real route handlers on a real database, under FORCE RLS
# ==========================================================================

from tests.unit.test_h3_rls_promotion_rehearsal import _DB_GATE, promoted  # noqa: E402,F401


class _Request:
    """The parts of a request that a package handler reads."""

    def __init__(self, payload: Any = None) -> None:
        self._raw = b"" if payload is None else json.dumps(payload).encode("utf-8")
        self.method, self.headers = "POST", {}
        self.query_params: dict[str, str] = {}

    async def stream(self) -> Any:
        yield self._raw


class _HandlerApi:
    """``ctx.api`` over the REAL handlers, with the org bound as the auth layer
    binds it. Each call runs on the app role's engine."""

    def __init__(self, app_url: str, org: str) -> None:
        self.app_url, self.org = app_url, org
        self.paths: list[tuple[str, str]] = []

    def call(self, method: str, path: str, as_: str = world.OWNER.email, **kw: Any) -> Any:
        import asyncio

        from acb_auth import UserContext, UserRole, build_access
        from acb_common.db import bind_tenant, release_tenant
        from fastapi import HTTPException, Response
        from gateway.routes.studio import packages

        from tests.unit._tenant_ladder import tenant_engine_scope

        self.paths.append((method, path))
        user = UserContext(email=as_, role=UserRole.EXECUTIVE,
                           access=build_access(["feature:studio"]), organization_id=self.org)
        pid = None
        m = re.fullmatch(r"/studio/packages/([^/]+)(/delete-preview)?", path)
        if (method, path) == ("POST", "/studio/packages"):
            handler, kwargs = packages.create_package, {"request": _Request(kw.get("json"))}
        elif (method, path) == ("GET", "/studio/packages"):
            handler, kwargs = packages.list_packages, {"scope": None}
        elif method == "GET" and m and m.group(2):
            pid = m.group(1)
            handler, kwargs = packages.delete_preview, {}
        elif method == "DELETE" and m and not m.group(2):
            pid = m.group(1)
            handler, kwargs = packages.delete_package, {
                "request": _Request(kw.get("json")), "response": Response()}
        else:
            raise AssertionError(f"a call outside the four routes: {method} {path}")
        if pid is not None:
            kwargs["package_id"] = pid

        async def go() -> Any:
            async with tenant_engine_scope(self.app_url):
                token = bind_tenant(self.org)
                try:
                    return await handler(user=user, **kwargs)
                finally:
                    release_tenant(token)

        try:
            return asyncio.run(go())
        except HTTPException as exc:
            raise RuntimeError(f"{method} {path} -> {exc.status_code}: {exc.detail}") from None


@pytest.fixture(scope="module")
def kaveri(promoted):  # noqa: F811
    """The Kaveri org and its OWNER in the promoted database, and a psycopg
    connection as the app role, bound to Kaveri."""
    import psycopg
    from sqlalchemy import text

    with promoted.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": ORG})
        c.execute(text("INSERT INTO organization (id, slug, display_name, domain) "
                       "VALUES (:id, 'kaveri-demo', :n, :d) ON CONFLICT (id) DO NOTHING"),
                  {"id": ORG, "n": world.COMPANY.name, "d": world.COMPANY.domain})
        c.execute(text("INSERT INTO app_user (email, display_name, role, status, "
                       "organization_id) VALUES (:e, :n, 'executive', 'active', :o) "
                       "ON CONFLICT DO NOTHING"),
                  {"e": world.OWNER.email.lower(), "n": world.OWNER.name, "o": ORG})
    app_url = promoted.app_url.render_as_string(hide_password=False)
    dsn = promoted.app_url.set(drivername="postgresql").render_as_string(hide_password=False)
    conn = psycopg.connect(dsn, autocommit=True)
    ctx = Ctx(conn=conn, api=_HandlerApi(app_url, ORG), org_id=ORG,
              anchor=monday_of(TODAY), today=TODAY)
    ctx.bind()
    try:
        yield ctx
    finally:
        conn.close()
        with promoted.admin_engine.begin() as c:
            ids = [r[0] for r in c.execute(text(
                "SELECT id FROM apps WHERE lower(owner_email) = lower(:e)"),
                {"e": world.OWNER.email}).all()]
            for table in ("studio_draft_revisions", "app_audit"):
                c.execute(text(f"DELETE FROM {table} WHERE app_id = ANY(:i)"), {"i": ids})
            c.execute(text("DELETE FROM apps WHERE id = ANY(:i)"), {"i": ids})


def _other_org_row(promoted, mid: str) -> str:  # noqa: F811
    """An apps row of the OWNER's address in org B, with a seeded manifest id."""
    from sqlalchemy import text

    manifest = json.dumps({"studio": 1, "id": mid, "name": "Org B app",
                           "purpose": "Not Kaveri's."})
    with promoted.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO apps (slug, name, description, owner_email, visibility, status, "
            "manifest, workspace_path, format, organization_id) VALUES (:s, 'Org B app', '', "
            ":e, 'private', 'draft', CAST(:m AS jsonb), '', 'manifest', CAST(:o AS uuid)) "
            "RETURNING id"),
            {"s": f"{mid}-orgb", "e": world.OWNER.email.lower(), "m": manifest,
             "o": promoted.org_b}).scalar_one())


def _exists(promoted, pid: str) -> bool:  # noqa: F811
    from sqlalchemy import text

    with promoted.admin_engine.connect() as c:
        return c.execute(text("SELECT count(*) FROM apps WHERE id = CAST(:p AS uuid)"),
                         {"p": pid}).scalar_one() == 1


@_DB_GATE
def test_r8_seed_twice_then_reset(kaveri, promoted, monkeypatch) -> None:  # noqa: F811
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "studio_orgs", ORG)
    n = len(studio.build_items())

    # Another package of the OWNER, through the same route, before the seed.
    own = kaveri.api.call("POST", "/studio/packages", json={
        "studio": 1, "id": "owner-own-app", "name": "Own app", "purpose": "Mine.",
        "objects": [{"name": "row", "fields": [{"key": "title", "type": "text"}]}]})
    own_id = own["package"]["id"]
    org_b_id = _other_org_row(promoted, studio.MANIFEST_IDS[0])

    studio.seed(kaveri)
    first = studio.verify(kaveri)
    print(f"\nverify after seed: {first}")
    assert first == {"studio_packages": n, "studio_private_drafts": n,
                     "studio_revisions": n, "studio_versions": 0, "studio_installs": 0,
                     "studio_grants": 0}

    # The OWNER's list, as /studio reads it, holds the five apps and his own app.
    listed = kaveri.api.call("GET", "/studio/packages")["packages"]
    names = {p["manifest_id"]: p for p in listed}
    assert set(studio.MANIFEST_IDS) | {"owner-own-app"} == set(names)
    for item in studio.build_items():
        p = names[item.manifest["id"]]
        assert p["name"] == item.manifest["name"] and p["live_version"] is None
        assert p["status"] == "draft"
        assert p["updated_at"].date() == date.fromordinal(TODAY.toordinal() - item.days_ago)

    studio.seed(kaveri)
    second = studio.verify(kaveri)
    print(f"verify after re-seed: {second}")
    assert second == first

    # Another org sees none of the rows (FORCE RLS), though it holds one of the ids.
    kaveri.conn.execute("SELECT set_config('app.tenant_id', %s, false)", (promoted.org_b,))
    try:
        assert kaveri.conn.execute(
            "SELECT count(*) FROM apps WHERE manifest->>'id' = ANY(%s)",
            (list(studio.MANIFEST_IDS),)).fetchone()[0] == 1
        assert set(studio.verify(kaveri).values()) == {0}
    finally:
        kaveri.bind()

    studio.reset(kaveri)
    after = studio.verify(kaveri)
    print(f"verify after reset: {after}")
    assert set(after.values()) == {0}
    assert _exists(promoted, own_id) and _exists(promoted, org_b_id)
    assert {_route(m, p) for m, p in kaveri.api.paths} <= set(studio.ROUTES)
