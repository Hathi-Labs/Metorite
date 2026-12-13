"""AROH-DEMO S9 (task 6295) and S9b (task 6302): the Studio apps of the Kaveri demo.

Code: ``scripts/demo_seed/aroh_mfg/studio.py``.

Two halves:

* **Hermetic.** The pure builders: 3 to 5 apps, each on a storyline of
  ``world.STORYLINES``, the same output on each call, no repeated id, each
  manifest valid by ``validate_manifest``, no key that reaches outside the
  app, and no URL or real address. 10 to 30 records for each app, each valid
  for its object, each on the storyline of its app. A recording Api proves
  that ``seed`` and ``reset`` call only the five routes of ``studio.ROUTES``,
  publish each app once, and never call an install, a share or the door.
* **R8.** The seed runs against the REAL route handlers of
  ``gateway/routes/studio/packages.py`` on a phase-4-promoted database, as the
  app role under FORCE RLS. ``seed`` -> ``verify`` -> ``seed`` -> ``verify``
  -> ``reset`` -> ``verify``. The real action door lists the records of each
  app for the OWNER. Another package of the OWNER, and a row of another org
  with the same manifest id, stay after the reset. It skips with no
  ``TENANT_LADDER_DATABASE_URL``.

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
# Hermetic: the records
# ==========================================================================

def _manifest_fields(item: Any) -> list[Any]:
    from acb_common.studio_fields import parse_field_spec

    return [parse_field_spec(f) for f in item.manifest["objects"][0]["fields"]]


def test_each_app_holds_10_to_30_records_and_the_counts_differ() -> None:
    records = studio.build_records(TODAY)
    assert set(records) == {i.key for i in studio.build_items()}
    counts = [len(r) for r in records.values()]
    assert all(12 <= n <= 26 for n in counts), counts
    assert len(set(counts)) == len(counts), counts


def test_the_records_are_deterministic_and_their_ids_unique() -> None:
    assert studio.build_records(TODAY) == studio.build_records(TODAY)
    keys = [r.key for recs in studio.build_records(TODAY).values() for r in recs]
    assert len(set(keys)) == len(keys)
    ids = {studio.sid("studio-record", k) for k in keys}
    assert len(ids) == len(keys)
    for item in studio.build_items():
        for r in studio.build_records(TODAY)[item.key]:
            assert r.key.startswith(item.manifest["id"] + ":")


def test_each_record_fits_the_fields_of_its_object() -> None:
    from acb_common.studio_fields import validate_record

    for item in studio.build_items():
        fields = _manifest_fields(item)
        for r in studio.build_records(TODAY)[item.key]:
            assert validate_record(fields, r.data), r.key
            # The encoder of the seed takes the same record.
            data, hot, changes = studio.encode(fields, r.data)
            assert json.loads(data) == validate_record(fields, r.data)
            assert set(json.loads(changes)) == set(json.loads(data))
            assert json.loads(hot) == []  # no manifest field is hot


def test_a_record_that_misses_a_required_field_is_refused() -> None:
    from acb_common.studio_fields import FieldError

    item = studio.build_items()[0]
    data = dict(studio.build_records(TODAY)[item.key][0].data)
    del data["customer"]
    with pytest.raises(FieldError):
        studio.encode(_manifest_fields(item), data)


def test_each_record_is_on_the_storyline_of_its_app() -> None:
    stories = {s.key for s in world.STORYLINES}
    for item in studio.build_items():
        recs = studio.build_records(TODAY)[item.key]
        assert {r.storyline for r in recs} <= stories
        assert any(r.storyline == item.storyline and r.hero for r in recs), item.key
        for r in recs:
            assert r.author == "owner" or world.person(r.author)


def test_the_hero_records_name_the_facts_of_the_other_slices() -> None:
    recs = studio.build_records(TODAY)
    text = {k: json.dumps([r.data for r in v if r.hero], ensure_ascii=False)
            for k, v in recs.items()}
    raghav = world.customer("nilgiri").contacts[0].name
    assert raghav in text["rfq-intake"] and "Q-2431" in text["rfq-intake"]
    assert "S-0412" in text["ncr-tracker"] and "deburring" in text["ncr-tracker"]
    assert "PO-7731" in text["dispatch-checklist"]
    assert world.supplier("orbit-bearings").name in text["dispatch-checklist"]
    assert "Spindle 4" in text["spindle-pilot"] and "belt" in text["spindle-pilot"]
    dl44 = world.deal("DL-2044")
    assert dl44.value_inr == 13_92_000
    tbw = [r.data for r in recs["po-followup"] if r.hero]
    assert tbw[0]["deal_ref"] == "DL-2044"
    assert tbw[0]["po_value"] == {"minor": 13_92_000 * 100, "currency": "INR"}
    assert tbw[0]["credit_days"] == 60
    # 12 machines in the Sahyadri pilot, one record each.
    assert len(recs["spindle-pilot"]) == 12


def test_the_record_dates_are_relative_to_the_run_day() -> None:
    later = date.fromordinal(TODAY.toordinal() + 7)
    a, b = studio.build_records(TODAY), studio.build_records(later)
    for key in a:
        for x, y in zip(a[key], b[key], strict=True):
            for k, v in x.data.items():
                if isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
                    assert date.fromisoformat(y.data[k]).toordinal() - \
                        date.fromisoformat(v).toordinal() == 7, (x.key, k)


def test_no_url_and_no_real_address_in_the_records() -> None:
    text = json.dumps({k: [r.data for r in v]
                       for k, v in studio.build_records(TODAY).items()}, ensure_ascii=False)
    assert not LINK.search(text)
    assert not EMAIL.findall(text)
    for host in ("aroh.si", "metorite.com", "dewin.in", "fracktal.in", "hathilabs"):
        assert host not in text.lower()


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
            self.packages[pid] = {"id": pid, "manifest_id": kw["json"]["id"],
                                  "live_version": None}
            return {"package": {"id": pid}}
        if (method, path) == ("GET", "/studio/packages"):
            return {"packages": list(self.packages.values())}
        m = re.fullmatch(r"/studio/packages/([^/]+)/versions", path)
        if method == "POST" and m:
            assert kw["json"] == {"notes": studio.RELEASE_NOTES}
            p = self.packages[m.group(1)]
            p["live_version"] = (p["live_version"] or 0) + 1
            return {"version": {"version": p["live_version"]}}
        m = re.fullmatch(r"/studio/packages/([^/]+)/delete-preview", path)
        if method == "GET" and m:
            return {"confirm": "c" * 64}
        m = re.fullmatch(r"/studio/packages/([^/]+)", path)
        if method == "DELETE" and m:
            assert kw["json"] == {"confirm": "c" * 64}
            del self.packages[m.group(1)]
            return {"deleted": True}
        raise AssertionError(f"a call outside the five routes: {method} {path}")


def _route(method: str, path: str) -> tuple[str, str]:
    return method, re.sub(r"^/studio/packages/[^/]+", "/studio/packages/{id}", path) \
        if path != "/studio/packages" else path


def _ctx(api: _Api, conn: _Conn | None = None) -> Ctx:
    return Ctx(conn=conn or _Conn(), api=api, org_id=ORG, anchor=monday_of(TODAY),
               today=TODAY)


@pytest.fixture(autouse=True)
def _stored_fields_of_the_manifest(request, monkeypatch) -> None:
    """Hermetic: the stored object is the object of the manifest. The R8 test
    reads the real ``studio_object_fields`` rows."""
    if "r8" in request.node.name:
        return
    by_name = {i.manifest["objects"][0]["name"]: i for i in studio.build_items()}
    monkeypatch.setattr(studio, "stored_object",
                        lambda ctx, pid, name: (f"o-{pid}", _manifest_fields(by_name[name])))


def test_seed_calls_only_the_five_routes_and_makes_each_app_once() -> None:
    api = _Api()
    ctx = _ctx(api)
    studio.seed(ctx)
    studio.seed(ctx)
    assert {_route(m, p) for m, p, _ in api.calls} <= set(studio.ROUTES)
    for _m, p, _ in api.calls:
        for word in ("install", "share", "template", "keep", "approval", "rollback",
                     "actions", "import", "chat", "assistant", "logo", "pin"):
            assert word not in p, p
    mids = sorted(p["manifest_id"] for p in api.packages.values())
    assert mids == sorted(studio.MANIFEST_IDS)


def test_seed_publishes_each_app_once() -> None:
    api = _Api()
    studio.seed(_ctx(api))
    published = [p for m, p, _ in api.calls if m == "POST" and p.endswith("/versions")]
    assert sorted(published) == sorted(f"/studio/packages/{pid}/versions"
                                       for pid in api.packages)
    assert {p["live_version"] for p in api.packages.values()} == {1}


def test_a_publish_that_is_not_version_1_stops_the_seed() -> None:
    class _Twice(_Api):
        def call(self, method: str, path: str, **kw: Any) -> Any:
            out = super().call(method, path, **kw)
            return {"version": {"version": 2}} if path.endswith("/versions") else out

    with pytest.raises(RuntimeError, match="not 1"):
        studio.seed(_ctx(_Twice()))


def test_seed_writes_each_record_once_under_the_org_lock() -> None:
    api, conn = _Api(), _Conn()
    studio.seed(_ctx(api, conn))
    sqls = [(s, p) for s, p in conn.sql if "studio_" in s or "pg_advisory" in s]
    inserts = [p for s, p in sqls if s.startswith("WITH r AS (INSERT INTO studio_records")]
    want = [r for recs in studio.build_records(TODAY).values() for r in recs]
    assert [p["id"] for p in inserts] == [str(studio.sid("studio-record", r.key)) for r in want]
    # One lock for each app, before the records of that app.
    locks = [i for i, (s, _) in enumerate(sqls) if "pg_advisory_xact_lock" in s]
    assert len(locks) == len(studio.build_items())
    first = next(i for i, (s, _) in enumerate(sqls) if s.startswith("WITH r AS"))
    assert locks[0] < first
    for p in inserts:
        assert p["who"] == p["who"].lower() and p["who"].endswith(
            ("@kaveri.example", world.OWNER.email.lower()))
        assert p["at"].date() < TODAY
    # A record never comes before its app.
    ages = {i.manifest["id"]: i.days_ago for i in studio.build_items()}
    for p, r in zip(inserts, want, strict=True):
        made = date.fromordinal(TODAY.toordinal() - ages[r.key.split(":")[0]])
        assert p["at"].date() >= made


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
    versions = [params for sql, params in conn.sql if sql.startswith("UPDATE app_versions")]
    assert len(versions) == len(studio.build_items())
    for params, item in zip(versions, studio.build_items(), strict=True):
        assert params[0].date() == date.fromordinal(TODAY.toordinal() - item.days_ago)
        assert params[2] == ORG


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
        m = re.fullmatch(r"/studio/packages/([^/]+)(/delete-preview|/versions)?", path)
        if (method, path) == ("POST", "/studio/packages"):
            handler, kwargs = packages.create_package, {"request": _Request(kw.get("json"))}
        elif (method, path) == ("GET", "/studio/packages"):
            handler, kwargs = packages.list_packages, {"scope": None}
        elif method == "POST" and m and m.group(2) == "/versions":
            pid = m.group(1)
            handler, kwargs = packages.publish, {"request": _Request(kw.get("json"))}
        elif method == "GET" and m and m.group(2) == "/delete-preview":
            pid = m.group(1)
            handler, kwargs = packages.delete_preview, {}
        elif method == "DELETE" and m and not m.group(2):
            pid = m.group(1)
            handler, kwargs = packages.delete_package, {
                "request": _Request(kw.get("json")), "response": Response()}
        else:
            raise AssertionError(f"a call outside the five routes: {method} {path}")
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

    def door_list(self, pid: str, as_: str = world.OWNER.email) -> Any:
        """The records of the app *pid*, as its page reads them: the action
        ``find`` (``object:<name>.list``) of the REAL action door, with no proof."""
        import asyncio
        from types import SimpleNamespace

        from acb_auth import UserContext, UserRole, build_access
        from acb_common.db import bind_tenant, release_tenant
        from fastapi import HTTPException
        from gateway.routes.studio import invoke

        from tests.unit._tenant_ladder import tenant_engine_scope

        user = UserContext(email=as_, role=UserRole.EXECUTIVE,
                           access=build_access(["feature:studio"]), organization_id=self.org)
        request = _Request({"limit": 100})
        request.url = SimpleNamespace(path=f"/studio/apps/{pid}/actions/find")

        async def go() -> Any:
            async with tenant_engine_scope(self.app_url):
                token = bind_tenant(self.org)
                try:
                    return await invoke.invoke_action(pid, "find", request=request, user=user)
                finally:
                    release_tenant(token)

        try:
            return asyncio.run(go())
        except HTTPException as exc:
            return {"status": exc.status_code, "detail": exc.detail}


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


def _expected(n: int, records: int, installs: int) -> dict[str, int]:
    return {"studio_packages": n, "studio_live_private": n, "studio_public_outside": 0,
            "studio_revisions": n, "studio_versions": n, "studio_grants": 0,
            "studio_installs": installs, "studio_installs_outside": 0,
            "studio_records": records, "studio_record_history": records,
            "studio_records_by_sid": records}


@_DB_GATE
def test_r8_seed_twice_then_reset(kaveri, promoted, monkeypatch) -> None:  # noqa: F811
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "studio_orgs", ORG)
    # The private install of the OWNER follows each publish while this flag holds the org.
    monkeypatch.setattr(get_settings(), "package_host_orgs", ORG)
    n = len(studio.build_items())
    want = studio.build_records(TODAY)
    total = sum(len(v) for v in want.values())

    # Another package of the OWNER, through the same route, before the seed.
    own = kaveri.api.call("POST", "/studio/packages", json={
        "studio": 1, "id": "owner-own-app", "name": "Own app", "purpose": "Mine.",
        "objects": [{"name": "row", "fields": [{"key": "title", "type": "text"}]}]})
    own_id = own["package"]["id"]
    org_b_id = _other_org_row(promoted, studio.MANIFEST_IDS[0])

    studio.seed(kaveri)
    first = studio.verify(kaveri)
    print(f"\nverify after seed: {first}")
    assert first == _expected(n, total, n)

    # The OWNER's list, as /studio reads it, holds the five apps and his own app.
    listed = kaveri.api.call("GET", "/studio/packages")["packages"]
    names = {p["manifest_id"]: p for p in listed}
    assert set(studio.MANIFEST_IDS) | {"owner-own-app"} == set(names)
    for item in studio.build_items():
        p = names[item.manifest["id"]]
        assert p["name"] == item.manifest["name"] and p["live_version"] == 1
        assert p["status"] == "live"
        assert p["updated_at"].date() == date.fromordinal(TODAY.toordinal() - item.days_ago)
        # The page of the app reads its records through the real door, as the OWNER.
        got = kaveri.api.door_list(p["id"])
        rows = got.get("records")
        assert rows is not None, got
        assert len(rows) == len(want[item.key]), item.key
        assert {r["id"] for r in rows} == {
            str(studio.sid("studio-record", r.key)) for r in want[item.key]}
        by_id = {str(studio.sid("studio-record", r.key)): r for r in want[item.key]}
        for row in rows:
            assert {k: v for k, v in row["data"].items()} == by_id[row["id"]].data
        # Another member of Kaveri does not own the app, and no share or install
        # names them, so the door answers 404.
        other = kaveri.api.door_list(p["id"], as_=world.person("kavya").email)
        assert other.get("status") == 404, other

    # The OWNER's own package stays a draft.
    assert names["owner-own-app"]["live_version"] is None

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
