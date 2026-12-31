"""The draft files of a Studio package on a real database (WS-STU G8a, R8).

Spec: ``project-docs/specs/ai_studio_rows/G8.md``, section G8a (task 4857).
Code: ``gateway/studio/packages_store.py`` (``get_draft_files`` and
``save_draft_files``) and the two routes of ``gateway/routes/studio/packages.py``.
Migration: the file that adds ``apps.draft_files`` (592 at build). This suite
finds it by CONTENT, never by number (R1). The hermetic half is
``test_studio_draft_files.py``.

Each member holds a REAL system role of org A, seeded by the real
``provision_org_roles``. The routes ask the real resolver
(``studio/access.members_holding_studio``), and the store calls the real gate
(``code_right.code_refusal``). Each statement runs on a phase-4 promoted
scratch database as the non-privileged app role, so FORCE RLS binds.

Run (a PRIVATE ladder database, one R8 suite at a time, because the
``promoted`` fixture drops ``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_draft_files_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass. ``tests/fences.json`` names this file in ``must_run``.

**Acceptance (G8a).**

1. A writer PUTs ``{"screens/App.tsx": ...}``. GET answers the same map and
   hash. A manifest save does not touch the files.
2. A member without the code right gets 403 ``code_off``, and nothing is
   written. With the org switch on, a listed member gets 403 ``code_paused``.
   GET answers ``writable: false`` with that code. A manifest save still
   works for that member, and so does a publish of a draft with no files. A
   publish of a draft with files asks the gate again (G8b).
3. Each bad path gives 422, and nothing is written.
4. 2,001 files, or jsonb text over 5242880 bytes, gives 422 ``limit_exceeded``.
   The CHECK refuses a direct write over the cap.
5. A body with a key shape gives 422, and the answer holds no file text.
   Ordinary code with a word such as ``token`` saves (the key-shaped subset).
6. A stale ``based_on`` gives 409 ``draft_changed``. Two saves on one hash
   write once.
7. Two orgs under FORCE RLS: only the owner reads or writes the draft files.
   Each other caller gets the one 404 body of today.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from fastapi import HTTPException
from gateway.routes.studio import packages
from gateway.routes.studio.actions import NOT_FOUND
from gateway.studio import code_right
from gateway.studio import packages_store as store
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit._tenant_ladder import _exec_file, tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = next(
    p for p in (_ROOT / "infra" / "postgres").glob("*.sql")
    if "COMMENT ON COLUMN apps.draft_files IS" in p.read_text(encoding="utf-8"))

TAG = uuid.uuid4().hex[:8]

#: The people of org A: a key and the system role. Each is active.
PEOPLE = {"admin": "admin", "ana": "member", "bob": "member", "out": "member"}


def _email(key: str) -> str:
    return f"{key}.{TAG}@stug8a.test"


def _sha(files: dict[str, str]) -> str:
    canon = json.dumps(files, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 — a fixture
    p = promoted
    a, b = p.org_a, p.org_b
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": a})
        c.execute(text("SELECT provision_org_roles(:o)"), {"o": a})
        roles = {str(slug): str(rid) for slug, rid in c.execute(text(
            "SELECT slug, id FROM org_role WHERE organization_id = CAST(:o AS uuid)"),
            {"o": a}).all()}
        for key, role in PEOPLE.items():
            uid = c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) RETURNING id"),
                {"e": _email(key), "o": a}).scalar()
            c.execute(text(
                "INSERT INTO user_role (user_id, role_id, organization_id) "
                "VALUES (:u, CAST(:r AS uuid), CAST(:o AS uuid))"),
                {"u": uid, "r": roles[role], "o": a})
    yield SimpleNamespace(p=p, a=a, b=b)
    with p.admin_engine.begin() as c:
        ids = [str(r[0]) for r in c.execute(text(
            "SELECT id FROM apps WHERE owner_email LIKE :t"), {"t": f"%.{TAG}@stug8a.test"}).all()]
        for table, col in (("app_audit", "app_id"), ("studio_objects", "package_id"),
                           ("app_versions", "app_id")):
            c.execute(text(f"DELETE FROM {table} WHERE {col} = ANY(CAST(:ids AS uuid[]))"),
                      {"ids": ids})
        c.execute(text("DELETE FROM apps WHERE owner_email LIKE :t"),
                  {"t": f"%.{TAG}@stug8a.test"})
        c.execute(text("DELETE FROM org_settings WHERE key = :k AND organization_id = ANY("
                       "CAST(:orgs AS uuid[]))"), {"k": code_right.SETTING_KEY, "orgs": [a, b]})
        c.execute(text("DELETE FROM app_user WHERE email LIKE :t"), {"t": f"%.{TAG}@stug8a.test"})


@pytest.fixture(autouse=True)
def _each(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """The resolver reads ``app_user`` on a bound session, and the code
    setting starts with ana as the one writer, not paused."""
    import acb_auth.access as access_mod

    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.delenv("ACCESS_LEGACY_FALLBACK", raising=False)
    monkeypatch.setattr(access_mod, "_tables_missing", False)
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    access_mod.invalidate()
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM org_settings WHERE key = :k AND organization_id = ANY("
                       "CAST(:orgs AS uuid[]))"),
                  {"k": code_right.SETTING_KEY, "orgs": [world.a, world.b]})

    async def writers() -> None:
        async with tenant_session(world.a) as db:
            await code_right.save_writers(db, writers=[_email("ana"), _email("bob")],
                                          by=_email("admin"))

    _run(world, writers)


def _run(world: Any, fn: Callable[[], Awaitable[Any]]) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope(world.p.app_url.render_as_string(hide_password=False)):
            return await fn()
    return asyncio.run(go())


def _assert_non_priv(app_eng: Any) -> None:
    with app_eng.connect() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")).first()
    assert role is not None and not role[0] and not role[1], "RLS is bypassed"


class _Request:
    """The parts of a request that a body handler reads."""

    def __init__(self, payload: Any = None, raw: bytes | None = None) -> None:
        self._raw = raw if raw is not None else (
            b"" if payload is None else json.dumps(payload).encode("utf-8"))
        self.method, self.headers = "PUT", {}
        self.query_params: dict[str, str] = {}
        self.url = SimpleNamespace(path="/studio/packages")

    async def stream(self) -> Any:
        yield self._raw


def _user(key: str, org: str, email: str | None = None) -> UserContext:
    return UserContext(email=email or _email(key), role=UserRole.EMPLOYEE,
                       access=build_access(["feature:studio"]), organization_id=org)


def _manifest(mid: str) -> dict[str, Any]:
    return {
        "studio": 1, "id": mid, "name": "Visits", "purpose": "Track install visits.",
        "objects": [{"name": "visit", "fields": [{"key": "site", "type": "text"}]}],
        "actions": [{"id": "find", "uses": "object:visit.list"},
                    *({"id": f"visit_{v}", "uses": f"object:visit.{v}"}
                      for v in ("get", "create", "update", "delete"))],
    }


async def _call(user: UserContext, fn: Callable[..., Awaitable[Any]], **kwargs: Any) -> Any:
    """Call a real handler with the org of *user* bound, as the auth layer does.
    Answers the result, or the HTTPException."""
    token = bind_tenant(user.organization_id)
    try:
        return await fn(user=user, **kwargs)
    except HTTPException as exc:
        return exc
    finally:
        release_tenant(token)


async def _create(user: UserContext) -> str:
    mid = f"g8a{TAG}-{uuid.uuid4().hex[:6]}"
    made = await _call(user, packages.create_package, request=_Request(_manifest(mid)))
    assert not isinstance(made, HTTPException), made.detail
    return str(made["package"]["id"])


async def _put(user: UserContext, pid: str, files: Any, based_on: str | None = None) -> Any:
    return await _call(user, packages.save_draft_files, package_id=pid,
                       request=_Request(files), based_on=based_on)


async def _get(user: UserContext, pid: str) -> Any:
    return await _call(user, packages.get_draft_files, package_id=pid)


def _stored(world: Any, pid: str) -> tuple[Any, Any]:
    with world.p.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT draft_files, draft_files_sha256 FROM apps WHERE id = CAST(:p AS uuid)"),
            {"p": pid}).one()
    return row[0], row[1]


APP = {"screens/App.tsx": "export default function App() { return null }\n"}


# ── 1. A writer saves and reads ────────────────────────────────────────────


def test_r8_a_writer_saves_and_reads_the_files(world, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        before = await _get(ana, pid)
        saved = await _put(ana, pid, APP)
        read = await _get(ana, pid)
        # A manifest save never touches the files.
        mid = (await _call(ana, packages.get_package, package_id=pid))["package"]["manifest"]["id"]
        draft = _manifest(mid)
        draft["name"] = "Visits two"
        manifest_saved = await _call(ana, packages.save_draft, package_id=pid,
                                     request=_Request(draft))
        return pid, before, saved, read, manifest_saved

    pid, before, saved, read, manifest_saved = _run(world, go)
    assert before == {"files": {}, "draft_files_sha256": None, "writable": True,
                      "refusal": None}
    assert saved == read == {"files": APP, "draft_files_sha256": _sha(APP), "writable": True,
                             "refusal": None}
    assert not isinstance(manifest_saved, HTTPException)
    assert "draft_files" not in json.dumps(manifest_saved, default=str)
    assert _stored(world, pid) == (APP, _sha(APP))


# ── 2. The gate ────────────────────────────────────────────────────────────


def test_a_member_without_the_code_right_cannot_save_a_file(world) -> None:
    out = _user("out", world.a)

    async def go() -> Any:
        pid = await _create(out)
        refused = await _put(out, pid, APP)
        read = await _get(out, pid)
        mid = (await _call(out, packages.get_package, package_id=pid))["package"]["manifest"]["id"]
        draft = _manifest(mid)
        draft["name"] = "Visits two"
        manifest_saved = await _call(out, packages.save_draft, package_id=pid,
                                     request=_Request(draft))
        published = await _call(out, packages.publish, package_id=pid,
                                request=_Request({"notes": ""}))
        return pid, refused, read, manifest_saved, published

    pid, refused, read, manifest_saved, published = _run(world, go)
    assert isinstance(refused, HTTPException) and refused.status_code == 403
    assert refused.detail["code"] == "code_off"
    assert read == {"files": {}, "draft_files_sha256": None, "writable": False,
                    "refusal": "code_off"}
    assert _stored(world, pid) == (None, None)
    assert not isinstance(manifest_saved, HTTPException), manifest_saved.detail
    assert not isinstance(published, HTTPException), published.detail


def test_a_paused_org_refuses_a_file_save(world) -> None:
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        first = await _put(ana, pid, APP)
        async with tenant_session(world.a) as db:
            await code_right.pause_code(db, by=_email("admin"))
        refused = await _put(ana, pid, {"screens/App.tsx": "changed"},
                             based_on=first["draft_files_sha256"])
        read = await _get(ana, pid)
        mid = (await _call(ana, packages.get_package, package_id=pid))["package"]["manifest"]["id"]
        manifest_saved = await _call(ana, packages.save_draft, package_id=pid,
                                     request=_Request(_manifest(mid)))
        published = await _call(ana, packages.publish, package_id=pid, request=_Request(
            {"notes": "", "files_based_on": first["draft_files_sha256"]}))
        return pid, refused, read, manifest_saved, published

    pid, refused, read, manifest_saved, published = _run(world, go)
    assert isinstance(refused, HTTPException) and refused.status_code == 403
    assert refused.detail["code"] == "code_paused"
    assert read["writable"] is False and read["refusal"] == "code_paused"
    assert read["files"] == APP
    assert _stored(world, pid) == (APP, _sha(APP))
    assert not isinstance(manifest_saved, HTTPException), manifest_saved.detail
    # G8b (task 4858): the publish names the draft files, so it asks the gate again.
    assert isinstance(published, HTTPException) and published.status_code == 403
    assert published.detail["code"] == "code_paused"


# ── 3, 4 and 5. The checks write nothing ───────────────────────────────────


def test_r8_each_refused_body_writes_nothing(world) -> None:
    ana = _user("ana", world.a)
    key = "sk-" + "A1b2C3d4E5f6G7h8J9k0"
    big = {"a.ts": "x" * (store.MAX_FILES_BYTES - 11)}  # {"a.ts": ""} is 12 bytes
    cases = {
        "path": {"../App.tsx": "x"},
        "case": {"App.tsx": "x", "app.tsx": "y"},
        "ext": {"App.js": "x"},
        "many": {f"f{i}.ts": "x" for i in range(2001)},
        "big": big,
        "secret": {"lib/door.ts": f"const k = '{key}'\n"},
        "not_text": {"App.tsx": 5},
    }

    async def go() -> Any:
        pid = await _create(ana)
        first = await _put(ana, pid, APP)
        got = {name: await _put(ana, pid, body, based_on=first["draft_files_sha256"])
               for name, body in cases.items()}
        return pid, got

    pid, got = _run(world, go)
    for name, exc in got.items():
        assert isinstance(exc, HTTPException) and exc.status_code == 422, name
    assert got["many"].detail["code"] == got["big"].detail["code"] == "limit_exceeded"
    secret_text = json.dumps(got["secret"].detail)
    assert key not in secret_text and "const k" not in secret_text and "door" not in secret_text
    assert _stored(world, pid) == (APP, _sha(APP))


#: Ordinary TypeScript with a secret word. The file scan saves it (G8a fix round).
ORDINARY = {
    "screens/Login.tsx": "type Props = { password: string }\n",
    "lib/session.ts": "interface Session { token: string }\nconst token = useToken();\n",
    "lib/keys.ts": "const apiKey = props.apiKey;\n",
}
#: Real key shapes, from the samples of ``test_secret_shapes_one_list.py``.
KEYS = {
    "sk": "sk-" + "a" * 20,
    "aws": "AKIA" + "A" * 16,
    "jwt": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9P",
    "pem": "-----BEGIN RSA PRIVATE KEY-----\nMIIEow\n-----END RSA PRIVATE KEY-----",
}


def test_r8_ordinary_code_saves_and_a_real_key_is_refused(world) -> None:
    """Acceptance 5 on the database. Code with ``{ token: string }`` and its
    kin saves. A real key shape in a body or in a path is 422 with the one
    sentence, and the answer holds no key, no path and no file text."""
    ana = _user("ana", world.a)
    cases = {name: {"lib/conf.ts": f"export const k = `{key}`\n"} for name, key in KEYS.items()}
    cases["path"] = {f"lib/{KEYS['sk']}.ts": "export {}\n"}

    async def go() -> Any:
        pid = await _create(ana)
        saved = await _put(ana, pid, ORDINARY)
        based_on = None if isinstance(saved, HTTPException) else saved["draft_files_sha256"]
        got = {name: await _put(ana, pid, body, based_on=based_on)
               for name, body in cases.items()}
        return pid, saved, got

    pid, saved, got = _run(world, go)
    assert not isinstance(saved, HTTPException), saved.detail
    assert saved["files"] == ORDINARY
    for name, exc in got.items():
        assert isinstance(exc, HTTPException) and exc.status_code == 422, name
        detail = json.dumps(exc.detail)
        assert store.FILE_SECRET_TEXT in detail, name
        assert "conf" not in detail and "export" not in detail, name
        assert all(key[:12] not in detail for key in KEYS.values()), name
    assert _stored(world, pid) == (ORDINARY, _sha(ORDINARY))


def test_r8_a_hidden_character_is_refused_and_nothing_is_stored(world) -> None:
    """R2 of the G16a review, on the real route and the database. A bidi
    control, a zero-width space or a TAG character in a file is 422 with the
    one sentence. The answer holds no path and no file text, and the stored
    files stay."""
    ana = _user("ana", world.a)
    cases = {name: {"lib/conf.ts": f"export const k = 1 {ch}// admin\n"}
             for name, ch in (("rlo", "\u202e"), ("zwsp", "\u200b"), ("tag", "\U000e0041"))}

    async def go() -> Any:
        pid = await _create(ana)
        saved = await _put(ana, pid, ORDINARY)
        based_on = None if isinstance(saved, HTTPException) else saved["draft_files_sha256"]
        got = {name: await _put(ana, pid, body, based_on=based_on)
               for name, body in cases.items()}
        return pid, saved, got

    pid, saved, got = _run(world, go)
    assert not isinstance(saved, HTTPException), saved.detail
    for name, exc in got.items():
        assert isinstance(exc, HTTPException) and exc.status_code == 422, name
        detail = json.dumps(exc.detail)
        assert store.FILE_HIDDEN_TEXT in detail, name
        assert "conf" not in detail and "admin" not in detail, name
    assert _stored(world, pid) == (ORDINARY, _sha(ORDINARY))


def test_r8_the_check_refuses_a_direct_write_over_the_cap(world, app_engine) -> None:  # noqa: F811
    """Acceptance 4 on the database: the CHECK ``apps_draft_files`` holds the
    size, the shape, the hash and the pairing for the app role."""
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a)
    limit = store.MAX_FILES_BYTES
    good = _sha(APP)

    def of_size(size: int) -> str:
        return json.dumps({"a": "x" * (size - 9)})  # {"a": "…"} is 9 bytes

    async def go() -> Any:
        pid = await _create(ana)
        sql = ("UPDATE apps SET draft_files = CAST(:f AS jsonb), draft_files_sha256 = :s "
               "WHERE id = CAST(:p AS uuid)")
        out: dict[str, Any] = {}
        bad = {"over": (of_size(limit + 1), good), "array": (json.dumps(["a"]), good),
               "upper": (json.dumps(APP), good.upper()), "no_hash": (json.dumps(APP), None),
               "hash_no_files": (None, good), "short": (json.dumps(APP), good[:63])}
        for name, (f, s) in bad.items():
            try:
                async with tenant_session(world.a) as db:
                    await db.execute(text(sql), {"f": f, "s": s, "p": pid})
                out[name] = "wrote"
            except DBAPIError as exc:
                out[name] = str(getattr(exc.orig, "sqlstate", "") or "")
        async with tenant_session(world.a) as db:
            out["at_limit"] = (await db.execute(text(sql), {
                "f": of_size(limit), "s": good, "p": pid})).rowcount
            out["size"] = (await db.execute(text(
                "SELECT octet_length(draft_files::text) FROM apps WHERE id = CAST(:p AS uuid)"),
                {"p": pid})).scalar()
        return out

    out = _run(world, go)
    for name in ("over", "array", "upper", "no_hash", "hash_no_files", "short"):
        assert out[name] == "23514", (name, out[name])
    assert out["at_limit"] == 1 and out["size"] == limit


# ── 6. The hash ────────────────────────────────────────────────────────────


def test_r8_a_stale_based_on_is_409_and_writes_nothing(world) -> None:
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        first = await _put(ana, pid, APP)
        second = await _put(ana, pid, {"App.tsx": "two"}, based_on=first["draft_files_sha256"])
        stale = await _put(ana, pid, {"App.tsx": "three"},
                           based_on=first["draft_files_sha256"])
        blind = await _put(ana, pid, {"App.tsx": "four"})
        return pid, second, stale, blind

    pid, second, stale, blind = _run(world, go)
    for exc in (stale, blind):
        assert isinstance(exc, HTTPException) and exc.status_code == 409
        assert exc.detail["code"] == "draft_changed"
    assert _stored(world, pid) == ({"App.tsx": "two"}, second["draft_files_sha256"])


def test_r8_two_file_saves_of_one_hash_write_once(world) -> None:
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        first = await _put(ana, pid, APP)
        base = first["draft_files_sha256"]
        both = await asyncio.gather(
            _put(ana, pid, {"App.tsx": "left"}, based_on=base),
            _put(ana, pid, {"App.tsx": "right"}, based_on=base))
        return pid, both

    pid, both = _run(world, go)
    wins = [r for r in both if not isinstance(r, HTTPException)]
    losses = [r for r in both if isinstance(r, HTTPException)]
    assert len(wins) == 1 and len(losses) == 1
    assert losses[0].status_code == 409 and losses[0].detail["code"] == "draft_changed"
    assert _stored(world, pid) == (wins[0]["files"], wins[0]["draft_files_sha256"])


def test_r8_a_save_waits_for_the_row_lock_and_then_sees_the_new_hash(world) -> None:
    """The race of acceptance 6, made certain. One save holds the row lock in
    an open transaction. A second save of the same hash waits for it, and
    after the commit it reads the new hash and writes nothing. Without
    ``FOR UPDATE`` the second save reads the old hash and writes too."""
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        first = await _put(ana, pid, APP)
        base = first["draft_files_sha256"]
        async with tenant_session(world.a) as one:
            await store.save_draft_files(one, ana.email, pid, {"App.tsx": "left"},
                                         author=store.member_author(ana.email),
                                         expected_hash=base, studio_held=True)
            second = asyncio.create_task(_put(ana, pid, {"App.tsx": "right"}, based_on=base))
            await asyncio.sleep(1.0)
            waited = not second.done()
        return pid, waited, await second

    pid, waited, second = _run(world, go)
    assert waited, "the second save did not wait for the row lock"
    assert isinstance(second, HTTPException) and second.status_code == 409, second
    assert second.detail["code"] == "draft_changed"
    assert _stored(world, pid) == ({"App.tsx": "left"}, _sha({"App.tsx": "left"}))


# ── 7. Only the owner ──────────────────────────────────────────────────────


def test_r8_only_the_owner_reads_draft_files(world, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana, bob = _user("ana", world.a), _user("bob", world.a)
    ana_in_b = _user("ana", world.b)

    async def go() -> Any:
        pid = await _create(ana)
        await _put(ana, pid, APP)
        unknown = str(uuid.uuid4())
        out = {
            "unknown_get": await _get(ana, unknown),
            "unknown_put": await _put(ana, unknown, APP),
            "bob_get": await _get(bob, pid),
            "bob_put": await _put(bob, pid, {"App.tsx": "bob"}, based_on=_sha(APP)),
            "b_get": await _get(ana_in_b, pid),
            "b_put": await _put(ana_in_b, pid, {"App.tsx": "b"}, based_on=_sha(APP)),
        }
        async with tenant_session(world.b) as db:
            out["b_select"] = (await db.execute(text(
                "SELECT draft_files FROM apps WHERE id = CAST(:p AS uuid)"), {"p": pid})).all()
            out["b_update"] = (await db.execute(text(
                "UPDATE apps SET draft_files = NULL, draft_files_sha256 = NULL "
                "WHERE id = CAST(:p AS uuid)"), {"p": pid})).rowcount
        return pid, out

    pid, out = _run(world, go)
    for name in ("unknown_get", "unknown_put", "bob_get", "bob_put", "b_get", "b_put"):
        exc = out[name]
        assert isinstance(exc, HTTPException) and exc.status_code == 404, name
        assert exc.detail == NOT_FOUND, name
    assert out["b_select"] == [] and out["b_update"] == 0
    assert _stored(world, pid) == (APP, _sha(APP))


# ── The migration ──────────────────────────────────────────────────────────


def test_r8_the_migration_adds_two_columns_and_runs_twice(world) -> None:
    eng = world.p.admin_engine

    def shape() -> Any:
        with eng.connect() as c:
            cols = [tuple(r) for r in c.execute(text(
                "SELECT column_name, data_type, is_nullable, column_default "
                "FROM information_schema.columns WHERE table_name = 'apps' "
                "AND column_name IN ('draft_files', 'draft_files_sha256') "
                "ORDER BY column_name")).all()]
            checks = c.execute(text(
                "SELECT count(*) FROM pg_constraint WHERE conrelid = 'apps'::regclass "
                "AND conname = 'apps_draft_files'")).scalar()
            rls = tuple(c.execute(text(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                "WHERE oid = 'apps'::regclass")).one())
        return cols, checks, rls

    before = shape()
    assert before == ([("draft_files", "jsonb", "YES", None),
                       ("draft_files_sha256", "text", "YES", None)], 1, (True, True))
    with eng.begin() as c:
        _exec_file(c, str(_MIGRATION))
    assert shape() == before
