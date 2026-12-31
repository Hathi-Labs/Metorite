"""STU-CAP-2 slice B1 — a whole app through the upload door, on a real database (R8).

Spec: ``project-docs/specs/ai_studio.md`` §6.9, "STU-CAP-2: a large app over the
MCP" (task 7360). The database-free half is
``test_mcp_edge_studio_app_upload.py``.

**R8.** The real edge app takes a real token from the real store. The tool
gives a link, the door spends it, and the door signs ONE write. Branch 0 of the
REAL gateway app admits it as the member. The Studio routes run as a
NON-privileged role on a promoted catalog of its own, so FORCE RLS binds.

**Done when (the spec).**

1. An app at the code cap and near the manifest cap is checked, then pushed
   with one save and one revision.
2. A repeat of the key saves nothing.
3. A stale ``base`` saves nothing.
4. Organization B opens nothing of organization A, and a member who is not the
   owner opens nothing either.
5. A revoked connection, and a connection that lost ``studio:write``, save
   nothing.
6. A stored file in a folder that the zip command leaves out stops the push. Each
   of the three next steps of the refusal then works.

The gate is ``TENANT_LADDER_DATABASE_URL``. A skip is not a pass. Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_app_upload_r8.py -v -rs

**The mutations (R7).** ``T`` is ``agent_edge/tools.py``.

* R1. ``T`` ``studio_zip_sent``: drop the claim.
  ``test_r8_one_key_makes_one_revision``.
* R2. The gateway: drop the compare of ``base`` in ``save_draft_tree`` of
  ``packages_store.py`` and in ``routes/studio/packages.py``.
  ``test_r8_a_stale_base_saves_nothing``.
* R4. ``T`` ``studio_zip_sent``: drop ``_zip_loses``. ``test_r8_a_stored_file_*``.
* R3. ``studio_app_upload._serve``: make the caller from the record alone, with
  no read of the connection. This file stays green, because branch 0 refuses a
  revoked connection and a lost scope too. That is the point: the gateway is the
  wall, and Z5 of the database-free half holds the read of the door.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import uuid
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from tests.unit.r8_roles import alter_role

pytest.importorskip("sqlalchemy")

from acb_auth.access import invalidate as invalidate_access
from acb_common import get_settings
from acb_common.studio_folder import split_folder
from acb_common.studio_limits import LIMITS
from acb_common.studio_paths import MAX_FILES_BYTES, MAX_MANIFEST_BYTES
from agent_edge import app as edge_app_module
from agent_edge import studio_app_upload, tools
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit import test_mcp_edge_task_writes as tw
from tests.unit import test_mcp_edge_writes as w
from tests.unit import test_mcp_upload_image_tenant_r8 as tenant
from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database
from tests.unit.test_mcp_edge_file_upload import _Redis
from tests.unit.test_mcp_edge_studio_app_upload import LINK_RE, _named, _zip
from tests.unit.test_studio_draft_files_r8 import _manifest

pytestmark = w._DB_GATE

_APP_ROLE = "acb_app_stucap2"
_APP_PW = "stucap2_scratch_pw"
SCOPES = ("projects:read", "studio:write")

live_app = tenant.live_app


@pytest.fixture
def redis_fake(monkeypatch) -> _Redis:
    from acb_common import tenant_redis
    from acb_common.tenant_redis import TenantRedis

    fake = _Redis()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(fake))
    return fake


@pytest.fixture(scope="module")
def world():
    """A private promoted catalog, two tenants, and two members in the first."""
    if not w._URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(w._URL)
    dedicated = f"{admin_url.database}_stucap2"
    _clone_promoted_database(admin_url, dedicated)
    eng = create_engine(admin_url.set(database=dedicated), future=True)
    with create_engine(admin_url.set(database=dedicated),
                       isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='{_APP_ROLE}')"
            f" THEN CREATE ROLE {_APP_ROLE} LOGIN; END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_APP_ROLE} WITH LOGIN PASSWORD '{_APP_PW}' "
                       "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        c.execute(text(f'GRANT CONNECT ON DATABASE "{dedicated}" TO {_APP_ROLE}'))
        c.execute(text(f"GRANT USAGE ON SCHEMA public TO {_APP_ROLE}"))
        c.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                       f"IN SCHEMA public TO {_APP_ROLE}"))
        c.execute(text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {_APP_ROLE}"))

    org, org_b = str(uuid.uuid4()), str(uuid.uuid4())
    with eng.begin() as c:
        for oid, slug in ((org, "stucap2"), (org_b, "stucap2-other")):
            c.execute(text("INSERT INTO organization (id, slug, display_name) "
                           "VALUES (:id, :s, :s)"), {"id": oid, "s": slug})
    store = tempfile.mkdtemp(prefix="stucap2-store-")
    a, b = w._Seeder(eng, org), w._Seeder(eng, org_b)
    a.member(w.MEMBER, ["feature:studio"])
    a.member("colleague@mcpwrites.test", ["feature:studio"])
    b.member(tenant.MEMBER_B, ["feature:studio"])
    made = SimpleNamespace(admin=eng, org=org, org_b=org_b, c={}, tok={}, store=store)
    made.c["write"], made.tok["write"] = a.connection(scopes=SCOPES)
    made.c["gone"], made.tok["gone"] = a.connection(scopes=SCOPES)
    made.c["narrow"], made.tok["narrow"] = a.connection(scopes=SCOPES)
    made.c["colleague"], made.tok["colleague"] = _connection(a, "colleague@mcpwrites.test")
    made.c["b"], made.tok["b"] = _connection(b, tenant.MEMBER_B)
    made.app_dsn = admin_url.set(
        database=dedicated, username=_APP_ROLE, password=_APP_PW,
    ).render_as_string(hide_password=False)
    yield made

    eng.dispose()
    w._drop_database(admin_url, dedicated)
    shutil.rmtree(store, ignore_errors=True)


def _connection(seeder: Any, email: str) -> tuple[str, str]:
    """A live Studio connection of *email*, and its token."""
    cid, raw = seeder.connection(scopes=SCOPES)
    seeder.one("UPDATE agent_connection SET member_email = :m WHERE id = CAST(:c AS uuid)"
               " RETURNING id", m=email, c=cid)
    return cid, raw


@pytest.fixture
async def live(live_app, monkeypatch):
    """The real gateway with the Studio flags on, each member with the code right."""
    for name in ("studio_orgs", "studio_folder_orgs", "studio_mcp_publish_orgs",
                 "studio_large_push_orgs", "studio_code_open_orgs"):
        monkeypatch.setattr(get_settings(), name, "*")
    if not getattr(live_app, "warmed", False):
        await tw._send(live_app, "GET", "/studio/packages")
        live_app.warmed = True
    return live_app


def _files(mid: str, *, words: str = "one") -> dict[str, str]:
    return {**split_folder(_manifest(mid), {}), "AGENTS.md": f"# {words}\n"}


def _full(mid: str) -> dict[str, str]:
    """An app at the code cap, whose manifest is near its own cap."""
    fields = [{"key": f"f{j}", "type": "select", "label": f"Field number {j}",
               "options": [f"Option number {k}" for k in range(OPTIONS)]} for j in range(60)]
    base = _manifest(mid)
    objects = [{"name": f"o{i}", "label": f"Object {i}", "fields": fields} for i in range(49)]
    manifest = {**base, "objects": [*base["objects"], *objects]}
    compact = len(json.dumps(manifest, ensure_ascii=False).encode("utf-8"))
    assert 0.8 * MAX_MANIFEST_BYTES < compact <= MAX_MANIFEST_BYTES, compact
    stored = {"AGENTS.md": "# Rules\n"}
    room = MAX_FILES_BYTES - len(json.dumps(
        {**stored, "lib/big.ts": ""}, ensure_ascii=False).encode("utf-8"))
    line = "// " + "x" * 96 + "\n"
    body = (line * (room // 100 + 1)).replace("\n", " ")[:room]
    return split_folder(manifest, {**stored, "lib/big.ts": body})


#: The options of each field: they bring the manifest near its cap.
OPTIONS = 13


def _id() -> str:
    return f"cap2-{uuid.uuid4().hex[:8]}"


def _key() -> str:
    return f"cap2-{uuid.uuid4().hex[:16]}"


async def _link(world, who: str, tool: str, args: dict[str, Any]) -> str:
    made = await tw._mcp(world, who, tool, args)
    assert made["isError"] is False, made
    found = LINK_RE.search(made["structuredContent"]["upload"]["curl"])
    assert found
    return found.group(0)


async def _send(world, link: str, data: bytes) -> httpx.Response:
    async def go() -> httpx.Response:
        async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=edge_app_module.create_app()),
                base_url=w.ISSUER, timeout=120) as client:
            return await client.post(studio_app_upload.PATH, content=data,
                                     headers={"authorization": f"Bearer {link}"})
    return await tw._in_scope(world, go)


async def _run(world, who: str, tool: str, args: dict[str, Any],
               files: dict[str, str]) -> httpx.Response:
    data = _zip(files)
    return await _send(world, await _link(world, who, tool, {**args, "zip": _named(data)}), data)


async def _new(world, files: dict[str, str], who: str = "write") -> dict[str, Any]:
    r = await _run(world, who, "studio_push",
                   {"new_name": "Visits", "idempotency_key": _key()}, files)
    assert r.status_code == 200, r.text
    assert r.json()["created"] is True
    return r.json()


def _revisions(world, pid: str) -> int:
    with world.admin.connect() as c:
        return int(c.execute(text(
            "SELECT count(*) FROM studio_draft_revisions WHERE app_id = CAST(:p AS uuid)"),
            {"p": pid}).scalar())


def _apps(world) -> int:
    with world.admin.connect() as c:
        return int(c.execute(text("SELECT count(*) FROM apps")).scalar())


async def _pulled(world, pid: str, who: str = "write") -> dict[str, Any]:
    out = await tw._mcp(world, who, "studio_pull", {"package_id": pid})
    assert out["isError"] is False, out
    return out["structuredContent"]


# ── 1 and 2. A full app, one save, one revision ─────────────────────────────


async def test_r8_a_full_app_is_checked_then_pushed_with_one_save(live):
    mid = _id()
    first = await _new(live, _files(mid))
    pid, before = first["package_id"], _revisions(live, first["package_id"])
    whole = _full(mid)
    assert sum(len(t.encode()) for t in whole.values()) > LIMITS["browser"]["source_bytes"]

    checked = await _run(live, "write", "studio_check",
                         {"package_id": pid, "replace": True}, whole)
    assert checked.status_code == 200, checked.text
    assert checked.json()["ok"] is True, checked.text[:2000]
    assert _revisions(live, pid) == before, "a check made a revision"

    saved = await _run(live, "write", "studio_push", {
        "package_id": pid, "base": first["tree_sha"], "replace": True,
        "idempotency_key": _key()}, whole)
    assert saved.status_code == 200, saved.text
    assert saved.json()["created"] is True and saved.json()["package_id"] == pid
    assert saved.json()["tree_sha"] != first["tree_sha"]
    assert _revisions(live, pid) == before + 1, "a large push made more than one revision"

    # One code byte more is over the cap: nothing is saved.
    over = await _run(live, "write", "studio_push", {
        "package_id": pid, "base": saved.json()["tree_sha"], "replace": True,
        "idempotency_key": _key()}, {**whole, "lib/more.ts": "x\n"})
    assert over.status_code == 400 and "limit_exceeded" in over.json()["error"], over.text
    assert _revisions(live, pid) == before + 1


async def test_r8_one_key_makes_one_revision(live):
    mid = _id()
    first = await _new(live, _files(mid))
    pid, before = first["package_id"], _revisions(live, first["package_id"])
    data = _zip(_files(mid, words="two"))
    args = {"package_id": pid, "base": first["tree_sha"], "replace": True,
            "idempotency_key": _key(), "zip": _named(data)}
    one, two = (await _link(live, "write", "studio_push", args),
                await _link(live, "write", "studio_push", args))
    assert (await _send(live, one, data)).json()["created"] is True
    again = await _send(live, two, data)
    assert again.status_code == 200 and again.json()["created"] is False, again.text
    made = await tw._mcp(live, "write", "studio_push", args)
    assert made["structuredContent"]["created"] is False
    assert "upload" not in made["structuredContent"]
    assert _revisions(live, pid) == before + 1


async def test_r8_a_repeat_of_a_new_name_makes_one_app(live):
    data = _zip(_files(_id()))
    args = {"new_name": "Once", "idempotency_key": _key(), "zip": _named(data)}
    before = _apps(live)
    one, two = (await _link(live, "write", "studio_push", args),
                await _link(live, "write", "studio_push", args))
    first, again = await _send(live, one, data), await _send(live, two, data)
    assert first.json()["created"] is True and again.json()["created"] is False
    assert again.json()["package_id"] == first.json()["package_id"]
    assert _apps(live) == before + 1


# ── 3. A stale base ─────────────────────────────────────────────────────────


async def test_r8_a_stale_base_saves_nothing(live):
    mid = _id()
    first = await _new(live, _files(mid))
    pid = first["package_id"]

    def args(base: str) -> dict[str, Any]:
        return {"package_id": pid, "base": base, "replace": True, "idempotency_key": _key()}

    second = await _run(live, "write", "studio_push", args(first["tree_sha"]),
                        _files(mid, words="two"))
    assert second.status_code == 200, second.text
    before = _revisions(live, pid)
    stale = await _run(live, "write", "studio_push", args(first["tree_sha"]),
                       _files(mid, words="three"))
    assert (stale.status_code, stale.json()) == (400, {"error": tools.TEXT_STUDIO_STALE})
    assert _revisions(live, pid) == before
    assert (await _pulled(live, pid))["tree_sha"] == second.json()["tree_sha"]


# ── 4. Another organization, and another member ─────────────────────────────


@pytest.mark.parametrize("who", ["b", "colleague"])
async def test_r8_nobody_else_opens_the_draft(live, who):
    """The link of organization B names the draft of organization A. The
    gateway answers not found for a check and for a push. So it does for a
    member of A who is not the owner."""
    mid = _id()
    first = await _new(live, _files(mid))
    pid, before = first["package_id"], _revisions(live, first["package_id"])
    files = _files(mid, words="theirs")
    checked = await _run(live, who, "studio_check", {"package_id": pid, "replace": True}, files)
    pushed = await _run(live, who, "studio_push", {
        "package_id": pid, "base": first["tree_sha"], "replace": True,
        "idempotency_key": _key()}, files)
    for r in (checked, pushed):
        assert (r.status_code, r.json()) == (400, {"error": tools.TEXT_STUDIO_NOT_FOUND}), r.text
    assert _revisions(live, pid) == before
    assert (await _pulled(live, pid))["tree_sha"] == first["tree_sha"]


async def test_r8_a_new_app_lands_in_the_org_of_the_link(live):
    made = await _new(live, _files(_id()), who="b")
    with live.admin.connect() as c:
        row = c.execute(text("SELECT organization_id::text, owner_email FROM apps"
                             " WHERE id = CAST(:p AS uuid)"), {"p": made["package_id"]}).one()
    assert tuple(row) == (live.org_b, tenant.MEMBER_B)


# ── 5. The connection as it is now ──────────────────────────────────────────


async def _after(live, who: str, sql: str) -> tuple[httpx.Response, int, int]:
    """A push of *who*, whose connection changes after the link."""
    data = _zip(_files(_id()))
    link = await _link(live, who, "studio_push", {
        "new_name": "Late", "idempotency_key": _key(), "zip": _named(data)})
    with live.admin.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": live.org})
        done = c.execute(text(sql), {"c": live.c[who]})
        assert done.rowcount == 1
    invalidate_access()
    before = _apps(live)
    return await _send(live, link, data), before, _apps(live)


async def test_r8_a_revoke_after_the_link_saves_nothing(live):
    r, before, after = await _after(
        live, "gone", "UPDATE agent_connection SET revoked_at = now()"
                      " WHERE id = CAST(:c AS uuid)")
    assert (r.status_code, r.json()) == (
        403, {"error": studio_app_upload.TEXT_CONNECTION_OFF})
    assert before == after


async def test_r8_a_lost_scope_after_the_link_saves_nothing(live):
    r, before, after = await _after(
        live, "narrow", "UPDATE agent_connection SET scopes = ARRAY['projects:read']"
                        " WHERE id = CAST(:c AS uuid)")
    assert r.status_code == 403, r.text
    assert before == after


async def test_r8_a_wrong_sha256_makes_no_app(live):
    data = _zip(_files(_id()))
    named = {**_named(data), "sha256": hashlib.sha256(b"other").hexdigest()}
    link = await _link(live, "write", "studio_push", {
        "new_name": "Wrong", "idempotency_key": _key(), "zip": named})
    before = _apps(live)
    r = await _send(live, link, data)
    assert (r.status_code, r.json()) == (400, {"error": studio_app_upload.TEXT_ZIP_SHA256})
    assert _apps(live) == before


# ── 6. A stored file that the zip command leaves out ────────────────────────


@pytest.mark.parametrize("step", ["delete", "move", "zip"])
async def test_r8_a_stored_file_in_a_kit_folder_is_never_lost_in_silence(live, step):
    """The draft holds ``types/visit.ts`` and ``mock/data.ts``. A push of a zip
    without them saves nothing, a check names it, and each step works."""
    mid = _id()
    kit = {"types/visit.ts": "export type A = 1\n", "mock/data.ts": "export const a = 1\n"}
    first = await _new(live, {**_files(mid), **kit, "lib/old.ts": "export const b = 1\n"})
    pid, sha = first["package_id"], first["tree_sha"]
    before = _revisions(live, pid)
    new = _files(mid, words="two")

    async def push(base: str, files: dict[str, str]) -> httpx.Response:
        return await _run(live, "write", "studio_push", {
            "package_id": pid, "base": base, "replace": True, "idempotency_key": _key()}, files)

    checked = await _run(live, "write", "studio_check", {"package_id": pid, "replace": True}, new)
    assert checked.json()["ok"] is False, checked.text
    assert checked.json()["problems"][0]["code"] == tools.ZIP_LOSES_FILE
    refused = await push(sha, new)
    assert refused.status_code == 400, refused.text
    assert "mock/data.ts, types/visit.ts" in refused.json()["error"]
    assert _revisions(live, pid) == before
    held = (await _pulled(live, pid))["files"]
    assert kit.keys() <= held.keys() and "lib/old.ts" in held

    if step == "zip":
        done = await push(sha, {**new, **kit})
        left = set(kit)
    else:
        files: dict[str, str | None] = dict.fromkeys(kit)
        moved = {f"lib/{path.replace('/', '-')}": text for path, text in kit.items()}
        if step == "move":
            files.update(moved)
        out = await tw._mcp(live, "write", "studio_push", {
            "package_id": pid, "base": sha, "files": files, "idempotency_key": _key()})
        assert out["isError"] is False, out
        done = await push(out["structuredContent"]["tree_sha"],
                          {**new, **(moved if step == "move" else {})})
        left = set(moved) if step == "move" else set()
    assert done.status_code == 200, done.text
    held = (await _pulled(live, pid))["files"]
    # A file that the command takes and the zip does not hold goes, as before.
    assert {p for p in held if p.endswith(".ts")} == left
