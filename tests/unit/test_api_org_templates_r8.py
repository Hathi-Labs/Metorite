"""R8: the org templates of API-8a S3b against a real Postgres (task 4833).

Spec: ``project-docs/specs/api_connections.md`` §2.14. The hermetic twin is
``test_api_org_templates.py``. This file runs the real SQL of
``gateway/connections/api_org_templates.py`` and of the store, under FORCE
ROW LEVEL SECURITY, as the NON-privileged role of the phase-4 rehearsal (no
superuser, no BYPASSRLS), through the real routers. Only the wire
(``outbound_guard.send`` and the DNS lookup) and Redis are fakes. The key is a
sentinel, and no request leaves the box.

What it proves, with the database:

- OT1: the table holds FORCE row level security, and its migration is found
  by its content, never by its number (R1);
- C5: a connect, then ``api_read``, for ``none`` and for ``key_header``. The
  sealed ``provider_meta.api_domain`` equals the plain column;
- OT10: a failed test read writes no row and keeps an older row as it was;
- OT11: org B cannot load, call, list or see the template of org A;
- OT25: after the console disconnect, ``fresh_credential`` gives None, the
  route answers 404, and nothing goes out. The template row is gone;
- C1 and OT29: a body that another writer changed does not load;
- OT22: the 26th template of an org is refused, with the real count. Two
  connects of two ids at 24 rows end with 25 rows and one 409, because the
  count runs under the org lock (review P2-2);
- review P2-1: no draft that the plan accepts can break a CHECK of the table.

Mutation table. Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| R1 | ``_READ_SQL`` drops the org predicate and the policy is off | ``test_ot11_org_b_cannot_load_call_or_see_the_template_of_org_a`` |
| R2 | ``disconnect_org_template`` skips ``api_org_templates.delete`` | ``test_ot25_the_console_disconnect_drops_the_row_and_the_key`` |
| R3 | the route saves before the test read | ``test_ot10_a_failed_test_read_keeps_the_older_row`` |
| R4 | ``from_stored`` skips the ``body_hash`` check | ``test_c1_a_changed_body_in_the_database_does_not_load`` |
| R5 | ``_SAVE_SQL`` keeps the version at 1 | ``test_c5_a_connect_then_api_read`` |
| R6 | ``_source_url`` takes an upper-case scheme or a space (review P2-1) | ``test_p2_1_nothing_the_plan_accepts_breaks_a_check_of_the_table`` |
| R7 | the connect skips the org lock (review P2-2) | ``test_p2_2_two_connects_at_24_rows_end_with_25_and_one_409`` |
| R8 | ``_IDS_SQL`` keeps ``LIMIT 25`` (review P2-2) | ``test_p2_2_a_row_past_the_cap_still_lists`` |
| R9 | ``MAX_BODY_BYTES`` moves by one, or ``stored_size`` counts one byte too few or too many (S3c) | ``test_s3c_the_stored_size_edge_65536_is_saved_and_65537_is_refused`` |
| R10 | ``load_many`` skips the flag test or the hash test (S3c). The org predicate of ``_READ_MANY_SQL`` is defence in depth: RLS alone hides the row of another org, so no test can fail without it | ``test_s3c_the_batched_read_gives_the_rows_and_the_nones_of_the_one_by_one_read`` |
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.integrations_api_connect", reason="gateway not installed")

from gateway import outbound_guard
from sqlalchemy import text

from tests.unit import _api_call_fakes as f
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_MIGRATIONS = Path(__file__).resolve().parents[2] / "infra" / "postgres"

TID = "jsonplaceholder"
PROVIDER = f"api:{TID}"
READ = f"/connections/api/{TID}/read"
ADMIN_A = "admin-a@api8a-r8.test"
ADMIN_B = "admin-b@api8a-r8.test"


def _app_dsn(ns: Any) -> str:
    return ns.app_url.render_as_string(hide_password=False)


def _assert_non_priv(app_eng: Any) -> None:
    with app_eng.connect() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")).first()
    assert role is not None and not role[0] and not role[1]


def _admin(email: str, org: str) -> Any:
    return f.user(email=email, org=org, perms=f.CONNECT_PERMS)


@pytest.fixture
def ns(promoted, monkeypatch):  # noqa: F811 - a fixture
    """The promoted catalog, both flags on, the master key set, a fake wire
    and a fake Redis. The rows go after each test."""
    import acb_llm.key_store as key_store
    from acb_common import get_settings
    from gateway.routes import integrations_api_connect as connect_routes

    monkeypatch.setattr(get_settings(), "acb_master_key", "api8a-r8-master-key-for-the-blob",
                        raising=False)
    monkeypatch.setattr(key_store, "_store", None)
    f.flag(monkeypatch)
    f.discovery_flag(monkeypatch)
    f.use_redis(monkeypatch, f.FakeRedis())
    monkeypatch.setattr(connect_routes, "audit_integration_api", lambda *a, **k: None)
    promoted.wire = f.use_wire(monkeypatch, f.Wire(answer=outbound_guard.Answer(
        status_code=200, body=b'[{"id": 1, "title": "one"}]')))
    yield promoted
    with promoted.admin_engine.begin() as c:
        for org in (promoted.org_a, promoted.org_b):
            for table in ("api_org_templates", "integration_connections"):
                c.execute(text(f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)"),
                          {"o": org})


async def _connect(ns: Any, org: str, email: str, body: dict[str, Any]) -> Any:
    async with tenant_engine_scope(_app_dsn(ns)):
        return await f.call_connect(_admin(email, org), body)


async def _read(ns: Any, org: str, email: str) -> Any:
    async with tenant_engine_scope(_app_dsn(ns)):
        return await f.call(_admin(email, org), "POST", READ,
                            body={"op": "list_posts", "args": {"limit": "1"}})


def _template_rows(ns: Any, org: str) -> list[Any]:
    with ns.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT template_id, version, body, ops_hash, body_hash, source, host, "
            "approved_by, updated_at FROM api_org_templates "
            "WHERE organization_id = CAST(:o AS uuid)"), {"o": org}).all()


def _connection_rows(ns: Any, org: str) -> list[Any]:
    with ns.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT id::text, status, provider_meta, credentials_encrypted, updated_at "
            "FROM integration_connections WHERE organization_id = CAST(:o AS uuid) "
            "AND provider = :p"), {"o": org, "p": PROVIDER}).all()


def test_ot1_the_migration_is_found_by_content_and_forces_rls(promoted) -> None:  # noqa: F811
    found = [p for p in sorted(_MIGRATIONS.glob("[0-9]*_*.sql"))
             if "CREATE TABLE IF NOT EXISTS api_org_templates" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    with promoted.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE oid = to_regclass('api_org_templates')")).first()
    assert row is not None and row[0] and row[1]


@pytest.mark.parametrize(("kind", "key"), [("none", None), ("key_header", f.S_KEY)])
async def test_c5_a_connect_then_api_read(ns, app_engine, kind, key) -> None:  # noqa: F811
    """C5: the real store seals the key and the host. The sealed
    ``api_domain`` equals the plain column, and the read route sends the
    one request with the right sign-in."""
    from acb_common.db import tenant_session
    from gateway.connections import store

    _assert_non_priv(app_engine)
    body = f.connect_body(f.org_draft(kind), **({} if key is None else {"key": key}))
    r = await _connect(ns, ns.org_a, ADMIN_A, body)
    assert r.status_code == 200, r.text
    assert r.json()["version"] == 1
    (tpl,) = _template_rows(ns, ns.org_a)
    assert (tpl.template_id, tpl.version, tpl.source, tpl.host, tpl.approved_by) == (
        TID, 1, "ai", f.ORG_HOST_BARE, ADMIN_A)
    (conn,) = _connection_rows(ns, ns.org_a)
    assert conn.status == "connected" and conn.credentials_encrypted
    assert conn.provider_meta == {"api_domain": f.ORG_HOST, "template_version": "1",
                                  "ops_hash": tpl.ops_hash, "grant": "admin"}
    async with tenant_engine_scope(_app_dsn(ns)), tenant_session(ns.org_a) as db:
        sealed = await store.load_credential(db, ns.org_a, PROVIDER, "integrations")
    assert sealed is not None
    assert sealed.provider_meta["api_domain"] == conn.provider_meta["api_domain"]
    assert sealed.access_token == (key or "")
    for blob in (json.dumps(tpl.body), json.dumps(conn.provider_meta), conn.credentials_encrypted):
        assert f.S_KEY not in blob
    ns.wire.sent.clear()
    read = await _read(ns, ns.org_a, ADMIN_A)
    assert read.status_code == 200, read.text
    assert read.json()["data"] == [{"id": 1, "title": "one"}]
    (sent,) = ns.wire.sent
    assert sent.url == f"{f.ORG_HOST}/posts?limit=1"
    assert sent.headers.get("Authorization") == (None if key is None else f"Bearer {key}")
    assert f.S_KEY not in read.text
    # A reconnect updates the one template row, and the version goes up.
    again = await _connect(ns, ns.org_a, ADMIN_A, body)
    assert again.status_code == 200 and again.json()["version"] == 2
    (tpl2,) = _template_rows(ns, ns.org_a)
    assert tpl2.version == 2
    (conn2,) = _connection_rows(ns, ns.org_a)
    assert conn2.id == conn.id and conn2.provider_meta["template_version"] == "2"


async def test_ot10_a_failed_test_read_keeps_the_older_row(ns) -> None:
    first = await _connect(ns, ns.org_a, ADMIN_A, f.connect_body())
    assert first.status_code == 200, first.text
    (tpl,) = _template_rows(ns, ns.org_a)
    (conn,) = _connection_rows(ns, ns.org_a)
    ns.wire.answer = outbound_guard.Answer(status_code=500, body=b'{"message": "down"}')
    failed = await _connect(ns, ns.org_a, ADMIN_A, f.connect_body(approved=["list_posts"]))
    assert failed.status_code == 502
    assert failed.json()["detail"] == {"code": "test_read_failed", "status": 500}
    assert _template_rows(ns, ns.org_a) == [tpl]
    assert _connection_rows(ns, ns.org_a) == [conn]
    # A first connect that fails writes nothing at all.
    nothing = await _connect(ns, ns.org_b, ADMIN_B, f.connect_body())
    assert nothing.status_code == 502
    assert _template_rows(ns, ns.org_b) == [] and _connection_rows(ns, ns.org_b) == []


async def test_ot11_org_b_cannot_load_call_or_see_the_template_of_org_a(ns) -> None:
    from acb_common.db import tenant_session
    from gateway.connections import api_org_templates as aot
    from gateway.routes import api_connections as routes

    assert (await _connect(ns, ns.org_a, ADMIN_A, f.connect_body())).status_code == 200
    async with tenant_engine_scope(_app_dsn(ns)):
        async with tenant_session(ns.org_b) as db:
            loaded_b = await aot.load(db, ns.org_b, TID)
            ids_b = await aot.org_ids(db, ns.org_b)
            # The session of org B, asked for org A by name: the policy hides it.
            foreign = await aot._read(db, ns.org_a, TID)
            counted = (await db.execute(text("SELECT count(*) FROM api_org_templates"))).scalar()
        async with tenant_session(ns.org_a) as db:
            loaded_a = await aot.load(db, ns.org_a, TID)
        listed_b = await routes.chat_connections(_admin(ADMIN_B, ns.org_b))
    assert loaded_b is None and ids_b == [] and foreign is None and counted == 0
    assert loaded_a is not None and loaded_a.id == TID
    assert TID not in {c.name for c in listed_b}
    ns.wire.sent.clear()
    read_b = await _read(ns, ns.org_b, ADMIN_B)
    assert read_b.status_code == 404 and read_b.json()["detail"] == routes.NOT_FOUND
    assert ns.wire.sent == []


async def test_ot25_the_console_disconnect_drops_the_row_and_the_key(ns) -> None:
    import httpx
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from fastapi import FastAPI
    from gateway.connections import api_egress, shared_token
    from gateway.crm_sources.zoho import auth
    from gateway.routes import integrations_connections

    body = f.connect_body(f.org_draft("key_header"), key=f.S_KEY)
    assert (await _connect(ns, ns.org_a, ADMIN_A, body)).status_code == 200
    (conn,) = _connection_rows(ns, ns.org_a)
    row_id = f"{PROVIDER}:{conn.id}"

    async def _console(user: Any) -> Any:
        async def _caller() -> Any:
            bind_tenant(user.organization_id)
            return user

        app = FastAPI()
        app.include_router(integrations_connections.router)
        app.dependency_overrides[get_current_user] = _caller
        scope = clear_tenant()
        try:
            async with tenant_engine_scope(_app_dsn(ns)), httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://gateway.test",
            ) as client:
                return await client.post(f"/integrations/connections/{row_id}/disconnect")
        finally:
            release_tenant(scope)

    foreign = await _console(_admin(ADMIN_B, ns.org_b))
    assert foreign.status_code == 404, foreign.text
    assert len(_template_rows(ns, ns.org_a)) == 1
    gone = await _console(_admin(ADMIN_A, ns.org_a))
    assert gone.status_code == 200, gone.text
    assert gone.json()["status"] == "disconnected"
    assert _template_rows(ns, ns.org_a) == []
    (after,) = _connection_rows(ns, ns.org_a)
    assert after.status == "disconnected" and after.credentials_encrypted is None
    async with tenant_engine_scope(_app_dsn(ns)):
        fresh = await shared_token.fresh_credential(
            ns.org_a, provider=PROVIDER, owning_app=api_egress.OWNING_APP,
            refresh=lambda c: c, needs_refresh=lambda *_: False, now=auth.utcnow)
    assert fresh is None
    ns.wire.sent.clear()
    read = await _read(ns, ns.org_a, ADMIN_A)
    assert read.status_code == 404
    assert ns.wire.sent == []


async def test_c1_a_changed_body_in_the_database_does_not_load(ns) -> None:
    body = f.connect_body(f.org_draft("key_header"), key=f.S_KEY)
    assert (await _connect(ns, ns.org_a, ADMIN_A, body)).status_code == 200
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE api_org_templates SET body = jsonb_set(body, '{sign_in,header}', "
            "'\"X-API-Key\"') WHERE organization_id = CAST(:o AS uuid)"), {"o": ns.org_a})
    ns.wire.sent.clear()
    read = await _read(ns, ns.org_a, ADMIN_A)
    assert read.status_code == 404
    assert ns.wire.sent == []
    # A connect writes a body that loads again.
    assert (await _connect(ns, ns.org_a, ADMIN_A, body)).status_code == 200
    assert (await _read(ns, ns.org_a, ADMIN_A)).status_code == 200


async def test_ot22_the_26th_template_is_refused_by_the_real_count(ns) -> None:
    from gateway.connections import api_org_templates as aot

    with ns.admin_engine.begin() as c:
        for i in range(aot.MAX_ORG_TEMPLATES):
            c.execute(text(
                "INSERT INTO api_org_templates (organization_id, template_id, body, ops_hash, "
                "body_hash, source, host) VALUES (CAST(:o AS uuid), :t, '{}'::jsonb, 'x', "
                "'y', 'ai', 'api.example.com')"), {"o": ns.org_a, "t": f"held_{i}"})
    r = await _connect(ns, ns.org_a, ADMIN_A, f.connect_body())
    assert r.status_code == 409 and r.json()["detail"] == {"code": "too_many_templates"}
    assert ns.wire.sent == []
    # Org B holds none, so it may connect.
    assert (await _connect(ns, ns.org_b, ADMIN_B, f.connect_body())).status_code == 200


# ── Review P2-1 and P2-2 (2026-12-02) ────────────────────────────────────────


def _hostile_drafts() -> list[tuple[str, dict[str, Any], str]]:
    """Drafts and members at the edge of each CHECK of migration 591."""
    long_host = ".".join(["a" * 63, "b" * 63, "c" * 63]) + ".com"
    ops = [{"name": f"list_{i}", "path": f"/items/p{i}", "title": "List the items of one kind. " * 7,
            "query_keys": {f"filter_key_number_{k:02d}": "word" for k in range(10)}}
           for i in range(50)]
    return [
        ("upper_scheme", f.org_draft(source_url="HTTPS://example.com/o.json"), ADMIN_A),
        ("lead_space", f.org_draft(source_url=" https://example.com/o.json"), ADMIN_A),
        ("trail_space", f.org_draft(source_url="https://example.com/o.json "), ADMIN_A),
        ("nbsp", f.org_draft(source_url="https://example.com/\u00a0o.json"), ADMIN_A),
        ("longest_url", f.org_draft(source_url="https://a.example/" + "x" * 482), ADMIN_A),
        ("long_id", f.org_draft(service_id="A" * 40), ADMIN_A),
        ("id_dashes", f.org_draft(service_id="Zz-9 api!"), ADMIN_A),
        ("unicode_id", f.org_draft(service_id="\u00c9clair"), ADMIN_A),
        ("short_host", f.org_draft(host="a.co"), ADMIN_A),
        ("long_host", f.org_draft(host=long_host), ADMIN_A),
        ("unicode_text", f.org_draft(label="Caf\u00e9 \u00fcber", summary="Posts, \u00e9t\u00e9."),
         ADMIN_A),
        ("mixed_member", f.org_draft(), "MiXeD.Case@Example.TEST"),
        ("unicode_member", f.org_draft(), "\u0130stanbul.\u00df@example.test"),
        ("big_body", f.org_draft(operations=ops), ADMIN_A),
    ]


async def test_p2_1_nothing_the_plan_accepts_breaks_a_check_of_the_table(ns) -> None:
    """P2-1: each draft that ``plan_connect`` accepts saves in the real table
    with no IntegrityError and no DataError. A refused draft is fine. The
    size rule of the code is the size that Postgres measures."""
    from acb_common.db import tenant_session
    from gateway.connections import api_org_templates as aot

    accepted, refused = [], []
    for name, draft, member in _hostile_drafts():
        approved = [op["name"] for op in draft["operations"]]
        test_op = next(op["name"] for op in draft["operations"] if not op.get("path_keys"))
        raw = json.dumps(f.connect_body(draft, approved=approved, test_op=test_op)).encode()
        try:
            plan = aot.plan_connect(raw)
        except aot.Refused:
            refused.append(name)
            continue
        async with tenant_engine_scope(_app_dsn(ns)), tenant_session(ns.org_a) as db:
            await aot.save(db, ns.org_a, plan, approved_by=member)
            size = (await db.execute(text(
                "SELECT octet_length(body::text) FROM api_org_templates "
                "WHERE template_id = :t"), {"t": plan.template.id})).scalar()
        assert size == aot.stored_size(plan.body), name
        accepted.append(name)
    assert {"upper_scheme", "lead_space", "trail_space", "nbsp", "unicode_id"} <= set(refused)
    assert {"longest_url", "long_host", "short_host", "unicode_text", "mixed_member",
            "unicode_member", "big_body"} <= set(accepted), (accepted, refused)
    with ns.admin_engine.connect() as c:
        members = {r[0] for r in c.execute(text(
            "SELECT approved_by FROM api_org_templates WHERE organization_id = CAST(:o AS uuid)"),
            {"o": ns.org_a})}
    assert all(m == m.lower() for m in members if m)


async def test_p2_2_two_connects_at_24_rows_end_with_25_and_one_409(ns, monkeypatch) -> None:
    """P2-2: two connects of two ids run at once at 24 rows. Each one waits
    0.5 s after its count, so with no org lock both counts see 24 and the org
    ends with 26. The org lock makes the second count wait for the first
    commit: 25 rows and one 409 ``too_many_templates``."""
    import asyncio

    from gateway.connections import api_org_templates as aot

    held = aot.MAX_ORG_TEMPLATES - 1
    with ns.admin_engine.begin() as c:
        for i in range(held):
            c.execute(text(
                "INSERT INTO api_org_templates (organization_id, template_id, body, ops_hash, "
                "body_hash, source, host) VALUES (CAST(:o AS uuid), :t, '{}'::jsonb, 'x', "
                "'y', 'ai', 'api.example.com')"), {"o": ns.org_a, "t": f"held_{i:02d}"})
    real = aot.has_room

    async def _slow(db: Any, org: str, template_id: str) -> bool:
        room = await real(db, org, template_id)
        await asyncio.sleep(0.5)
        return room

    monkeypatch.setattr(aot, "has_room", _slow)
    user = _admin(ADMIN_A, ns.org_a)
    async with tenant_engine_scope(_app_dsn(ns)):
        answers = await asyncio.gather(
            f.call_connect(user, f.connect_body(f.org_draft(service_id="Alpha API"))),
            f.call_connect(user, f.connect_body(f.org_draft(service_id="Beta API"))))
    with ns.admin_engine.connect() as c:
        count = c.execute(text(
            "SELECT count(*) FROM api_org_templates WHERE organization_id = CAST(:o AS uuid)"),
            {"o": ns.org_a}).scalar()
    statuses = sorted(a.status_code for a in answers)
    assert count == aot.MAX_ORG_TEMPLATES, (statuses, count)
    assert statuses == [200, 409], [a.text for a in answers]
    (refused,) = [a for a in answers if a.status_code == 409]
    assert refused.json()["detail"] == {"code": "too_many_templates"}


async def test_p2_2_a_row_past_the_cap_still_lists(ns) -> None:
    """P2-2: a row past the cap (an older race) still lists in ``org_ids``,
    so ``closed_list`` keeps it and an access rule on it can be written."""
    from acb_common.db import tenant_session
    from gateway.connections import api_org_templates as aot

    names = [f"held_{i:02d}" for i in range(aot.MAX_ORG_TEMPLATES + 2)]
    with ns.admin_engine.begin() as c:
        for name in names:
            c.execute(text(
                "INSERT INTO api_org_templates (organization_id, template_id, body, ops_hash, "
                "body_hash, source, host) VALUES (CAST(:o AS uuid), :t, '{}'::jsonb, 'x', "
                "'y', 'ai', 'api.example.com')"), {"o": ns.org_a, "t": name})
    async with tenant_engine_scope(_app_dsn(ns)), tenant_session(ns.org_a) as db:
        listed = await aot.org_ids(db, ns.org_a)
    assert listed == names


# ── S3c (task 4876): the stored-size edge and the batched read ───────────────


def _edge_draft(target: int) -> dict[str, Any]:
    """A draft of 50 ops whose stored body is exactly *target* bytes. Each op
    holds a path of 200 characters with 0 to 3 path keys of 30 to 31
    characters, and 10 query keys of 64 characters. Text only: one title
    takes the odd bytes."""
    words = ("abc " * 100)[:199] + "e"

    def build(first_title: int) -> dict[str, Any]:
        ops = []
        for i in range(50):
            keys = {"p" * 30 + (str(j) if j else ""): "id" for j in range(i % 4)}
            path = "/a" + "".join(f"/{{{k}}}" for k in keys)
            while 200 - len(path) > 24:
                path += "/item"
            path += "/" + "x" * (200 - len(path) - 1)
            n = first_title if i == 0 else 190
            ops.append({"name": f"op_{i:02d}", "path": path, "title": words[:n - 1] + "e",
                        "path_keys": keys,
                        "query_keys": {"q" * 63 + chr(97 + k): "number" for k in range(10)}})
        return f.org_draft(label=words, summary=words, operations=ops)

    def size(draft: dict[str, Any]) -> int:
        from gateway.connections import api_org_templates as aot

        return aot.stored_size({k: draft[k] for k in ("label", "summary", "sign_in", "operations")})

    first = 190 + target - size(build(190))
    assert 1 <= first <= 200, first
    draft = build(first)
    assert size(draft) == target
    return draft


@pytest.mark.parametrize(("target", "status"), [(65536, 200), (65537, 400)])
async def test_s3c_the_stored_size_edge_65536_is_saved_and_65537_is_refused(
        ns, target, status) -> None:
    """The cap is on the bytes that Postgres writes for ``body::text``. A body
    of exactly 65536 saves, and ``octet_length`` in the real table says 65536.
    A body of 65537 is 400 ``bad_template`` ``over_cap`` and writes nothing.
    The request itself stays under the 65536 bytes of the raw cap, so the 413
    never comes first. Mutation R9: move the limit by one, or change
    ``stored_size`` by one byte, and a case here fails."""
    draft = _edge_draft(target)
    names = [op["name"] for op in draft["operations"]]
    raw = json.dumps(f.connect_body(draft, approved=names, test_op=names[0]),
                     separators=(",", ":")).encode()
    assert len(raw) <= 65536, len(raw)
    async with tenant_engine_scope(_app_dsn(ns)):
        r = await f.call_connect(_admin(ADMIN_A, ns.org_a), content=raw)
    rows = _template_rows(ns, ns.org_a)
    if status == 200:
        assert r.status_code == 200, r.text
        with ns.admin_engine.connect() as c:
            size = c.execute(text(
                "SELECT octet_length(body::text) FROM api_org_templates "
                "WHERE organization_id = CAST(:o AS uuid)"), {"o": ns.org_a}).scalar()
        assert size == target and len(rows) == 1
    else:
        assert r.status_code == 400, r.text
        assert r.json()["detail"] == {"code": "bad_template", "rule": "over_cap"}
        assert rows == [] and ns.wire.sent == []


async def test_s3c_the_batched_read_gives_the_rows_and_the_nones_of_the_one_by_one_read(
        ns, monkeypatch) -> None:
    """``load_many`` and ``store.get_many`` give what ``load`` and
    ``store.get`` give for each name, on the real tables under RLS: a row of
    org A, a row with a bad ``ops_hash``, an unknown id, a T1 id and the row
    of org B (that org A must not see). With the flag off, no org row loads.
    Mutation R10: skip the flag test or the hash test (the org predicate is defence in depth under RLS)."""
    from acb_common.db import tenant_session
    from gateway.connections import api_org_templates as aot
    from gateway.connections import store
    from gateway.routes import api_connections as routes

    for draft, org, who in ((f.org_draft(), ns.org_a, ADMIN_A),
                            (f.org_draft(service_id="Alpha"), ns.org_a, ADMIN_A),
                            (f.org_draft(service_id="Broken"), ns.org_a, ADMIN_A),
                            (f.org_draft(service_id="Beta"), ns.org_b, ADMIN_B)):
        assert (await _connect(ns, org, who, f.connect_body(draft))).status_code == 200
    with ns.admin_engine.begin() as c:
        c.execute(text("UPDATE api_org_templates SET ops_hash = 'sha256:other' "
                       "WHERE template_id = 'broken'"))
    names = [TID, "alpha", "broken", "beta", "no_such_id", "zoho_books"]
    async with tenant_engine_scope(_app_dsn(ns)):
        async with tenant_session(ns.org_a) as db:
            many = await aot.load_many(db, ns.org_a, names)
            one = {n: await aot.load(db, ns.org_a, n) for n in names}
            conns = await store.get_many(db, ns.org_a, [f"api:{n}" for n in names],
                                         routes.OWNING_APP)
            ones = {n: await routes.read_row(db, ns.org_a, n) for n in names}
            listed = await routes.chat_connections(_admin(ADMIN_A, ns.org_a))
        f.discovery_flag(monkeypatch, "")
        async with tenant_session(ns.org_a) as db:
            off_many = await aot.load_many(db, ns.org_a, names)
            off_one = {n: await aot.load(db, ns.org_a, n) for n in names}
    assert set(many) == set(names)
    assert {n: t.id if t else None for n, t in many.items()} == {
        n: t.id if t else None for n, t in one.items()}
    assert many[TID] is not None and many["alpha"] is not None
    assert many["broken"] is None and many["beta"] is None and many["no_such_id"] is None
    assert many["zoho_books"] is not None
    assert {f"api:{n}" for n in names if ones[n] is not None} == set(conns)
    assert all(conns[f"api:{n}"] == ones[n] for n in names if ones[n] is not None)
    assert "api:beta" not in conns and "api:no_such_id" not in conns
    assert {c.name for c in listed} >= {TID, "alpha"} and "beta" not in {c.name for c in listed}
    assert "broken" not in {c.name for c in listed if c.usable}
    assert {n: t is None for n, t in off_many.items()} == {n: t is None for n, t in off_one.items()}
    assert off_many[TID] is None and off_many["alpha"] is None and off_many["zoho_books"] is not None
