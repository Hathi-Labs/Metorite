"""WS-STU STU-LOGO (task 5588) — the logo store and its three routes, on a real database (R8).

Code: ``gateway/routes/studio/logo.py``, ``gateway/studio/logo_store.py`` and the
migration that adds ``studio_package_logos`` (672), found by its CONTENT
(R1). The hermetic twin is ``tests/unit/test_studio_logo.py``.

The real routes run on a phase-4 promoted scratch database, as the
non-privileged app role, so FORCE RLS binds each statement. Org A has Owen (the
owner of a package) and Ana. Org B has Zed. The picture call is the one stub:
no model runs.

Run (a PRIVATE ladder database, one R8 suite at a time)::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:<port>/<private db>
    uv run pytest tests/unit/test_studio_logo_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

import asyncio
import io
import json
import uuid
from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_common.studio_manifest import manifest_hash
from fastapi import HTTPException
from gateway.routes.studio import logo, packages
from gateway.studio import logo_store
from PIL import Image
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
OWEN = f"owen.{TAG}@logo.test"
ANA = f"ana.{TAG}@logo.test"
ZED = f"zed.{TAG}@logo.test"
_EMAIL_LIKE = f"%.{TAG}@logo.test"
_SLUG_LIKE = f"logo{TAG}-%"
STUDIO = ("feature:studio",)
NOT_FOUND = "Not found"


def _picture(color: tuple[int, int, int] = (200, 40, 40)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (512, 512), color).save(out, format="PNG")
    return out.getvalue()


def _user(org: str, email: str) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(list(STUDIO)), organization_id=org)


class _Request:
    def __init__(self, raw: bytes = b"") -> None:
        self._raw = raw
        self.headers: dict[str, str] = {}

    async def stream(self) -> Any:
        yield self._raw


def _manifest(mid: str) -> dict[str, Any]:
    return {"studio": 1, "id": mid, "name": "Purchase tracker",
            "purpose": "Track purchase requests."}


async def _as(org: str, fn: Callable[[], Awaitable[Any]]) -> tuple[int, Any]:
    token = bind_tenant(org)
    try:
        return 200, await fn()
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


def _run(world: Any, fn: Callable[[], Awaitable[Any]]) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope(world.p.app_url.render_as_string(hide_password=False)):
            return await fn()
    return asyncio.run(go())


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811
    p = promoted
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_logo_orgs", "*")  # STU-LAND (task 5554)
    with p.admin_engine.begin() as c:
        for email, org in ((OWEN, p.org_a), (ANA, p.org_a), (ZED, p.org_b)):
            c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', 'active', :org)"), {"e": email, "org": org})
    w = SimpleNamespace(p=p, a=p.org_a, b=p.org_b, calls=0)
    logo._last.clear()

    async def _fake(prompt: str, *, source: str | None = None) -> bytes:
        w.calls += 1
        w.prompt = prompt
        return _picture()

    from acb_llm import routed

    monkeypatch.setattr(routed, "image_on_router", _fake)

    async def setup() -> None:
        status, got = await _as(w.a, lambda: packages.create_package(
            request=_Request(json.dumps(_manifest(f"logo{TAG}-one")).encode()),
            user=_user(w.a, OWEN)))
        assert status == 200, got
        w.pid = str(got["package"]["id"])

    _run(w, setup)
    yield w
    with p.admin_engine.begin() as c:
        ids = [str(r[0]) for r in c.execute(text(
            "SELECT id FROM apps WHERE slug LIKE :t"), {"t": _SLUG_LIKE}).all()]
        c.execute(text("DELETE FROM studio_package_logos WHERE package_id = ANY(CAST(:ids AS uuid[]))"),
                  {"ids": ids})
        c.execute(text("DELETE FROM app_audit WHERE app_id = ANY(CAST(:ids AS uuid[]))"), {"ids": ids})
        # The daily cap counts the rows of the member, also of a package that a test deleted.
        c.execute(text("DELETE FROM app_audit WHERE user_email LIKE :e"), {"e": _EMAIL_LIKE})
        c.execute(text("DELETE FROM apps WHERE slug LIKE :t"), {"t": _SLUG_LIKE})
        c.execute(text("DELETE FROM app_user WHERE email LIKE :e"), {"e": _EMAIL_LIKE})


def _admin(world: Any, sql: str, **params: Any) -> Any:
    with world.p.admin_engine.begin() as c:
        res = c.execute(text(sql), params)
        return res.all() if res.returns_rows else []


def _generate(w: Any, org: str, email: str, pid: str) -> tuple[int, Any]:
    return _run(w, lambda: _as(org, lambda: logo.generate_logo(
        pid, _Request(b'{"hint": "a basket"}'), user=_user(org, email))))


def _read(w: Any, org: str, email: str, pid: str, size: str = "256") -> tuple[int, Any]:
    return _run(w, lambda: _as(org, lambda: logo.get_logo(
        pid, _Request(), size=size, user=_user(org, email))))


def test_r8_the_table_forces_rls(world) -> None:
    rows = _admin(world, "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                         "WHERE oid = 'studio_package_logos'::regclass")
    assert tuple(rows[0]) == (True, True)


def test_r8_a_generate_stores_two_sizes_and_the_stamp_in_the_draft(world) -> None:
    status, got = _generate(world, world.a, OWEN, world.pid)
    assert status == 200, got
    stamp = got["logo"]
    assert world.calls == 1 and "a basket" in world.prompt
    rows = _admin(world, "SELECT stamp, source, octet_length(png_256) > 0, octet_length(png_64) > 0, "
                         "organization_id::text FROM studio_package_logos WHERE package_id = CAST(:p AS uuid)",
                  p=world.pid)
    assert [tuple(r) for r in rows] == [(stamp, "generated", True, True, world.a)]
    manifest = _admin(world, "SELECT manifest->>'logo' FROM apps WHERE id = CAST(:p AS uuid)", p=world.pid)
    assert manifest[0][0] == stamp
    status, resp = _read(world, world.a, OWEN, world.pid, "64")
    assert status == 200 and resp.media_type == "image/png"
    assert Image.open(io.BytesIO(resp.body)).size == (64, 64)
    assert Image.open(io.BytesIO(_read(world, world.a, OWEN, world.pid)[1].body)).size == (256, 256)


def test_r8_a_logo_keeps_the_hash_and_a_save_with_no_logo_keeps_the_stamp(world) -> None:
    before = manifest_hash(_manifest(f"logo{TAG}-one"))
    status, got = _generate(world, world.a, OWEN, world.pid)
    assert status == 200 and got["manifest_hash"] == before
    stamp = got["logo"]

    async def save() -> Any:
        return await _as(world.a, lambda: packages.save_draft(
            world.pid, _Request(json.dumps(_manifest(f"logo{TAG}-one")).encode()),
            user=_user(world.a, OWEN), based_on=before))

    status, saved = _run(world, save)
    assert status == 200, saved
    assert saved["package"]["manifest"]["logo"] == stamp
    assert saved["package"]["manifest_hash"] == before
    rows = _admin(world, "SELECT manifest->>'logo' FROM apps WHERE id = CAST(:p AS uuid)", p=world.pid)
    assert rows[0][0] == stamp


def test_r8_the_list_of_packages_carries_the_stamp(world) -> None:
    stamp = _generate(world, world.a, OWEN, world.pid)[1]["logo"]

    async def go() -> Any:
        async with tenant_session(world.a) as db:
            return await packages.store.list_summaries(db, OWEN)

    found = _run(world, go)
    assert [s.logo for s in found if s.id == world.pid] == [stamp]


def test_r8_another_org_and_a_non_owner_get_404_and_cost_no_picture(world) -> None:
    assert _generate(world, world.b, ZED, world.pid) == (404, NOT_FOUND)
    assert _generate(world, world.a, ANA, world.pid) == (404, NOT_FOUND)
    assert world.calls == 0
    assert _generate(world, world.a, OWEN, world.pid)[0] == 200
    assert _read(world, world.b, ZED, world.pid) == (404, NOT_FOUND)
    assert _read(world, world.a, ANA, world.pid) == (404, NOT_FOUND)


def test_r8_a_second_logo_replaces_the_first(world) -> None:
    first = _generate(world, world.a, OWEN, world.pid)[1]["logo"]
    logo._last.clear()

    async def blue() -> Any:
        return await _as(world.a, lambda: logo.upload_logo(
            world.pid, _Request(_picture((10, 20, 200))), user=_user(world.a, OWEN)))

    status, got = _run(world, blue)
    assert status == 200 and got["source"] == "uploaded" and got["logo"] != first
    rows = _admin(world, "SELECT stamp, source FROM studio_package_logos")
    assert [tuple(r) for r in rows] == [(got["logo"], "uploaded")]


def test_r8_org_b_cannot_write_a_row_for_a_package_of_org_a(world) -> None:
    async def go() -> None:
        async with tenant_session(world.b) as db:
            await logo_store.put_logo(db, ZED, package_id=world.pid, stamp="0123456789ab",
                                      png_256=b"x", png_64=b"x", source="generated")

    with pytest.raises(SQLAlchemyError):  # the composite key names org B and a package of org A
        _run(world, go)
    assert _admin(world, "SELECT count(*) FROM studio_package_logos")[0][0] == 0


def test_r8_a_deleted_package_takes_its_logo(world) -> None:
    _generate(world, world.a, OWEN, world.pid)
    assert _admin(world, "SELECT count(*) FROM studio_package_logos")[0][0] == 1
    _admin(world, "DELETE FROM app_audit WHERE app_id = CAST(:p AS uuid)", p=world.pid)
    _admin(world, "DELETE FROM apps WHERE id = CAST(:p AS uuid)", p=world.pid)
    assert _admin(world, "SELECT count(*) FROM studio_package_logos")[0][0] == 0


# ── PR 4187 review: the stamp survives each save, and the daily cap ────────


def _stamp_of(world: Any) -> Any:
    return _admin(world, "SELECT manifest->>'logo', manifest->>'purpose' FROM apps "
                         "WHERE id = CAST(:p AS uuid)", p=world.pid)[0]


def test_r8_a_folder_save_that_names_no_logo_keeps_the_stamp(world, monkeypatch) -> None:
    """P2-1. A logo, then a folder save whose app.json names no logo and changes the purpose.
    The purpose moves and the stamp stays. Mutation: drop the keep block of
    ``save_draft_tree`` -> the stamp is gone -> red."""
    monkeypatch.setattr(get_settings(), "studio_folder_orgs", "*")
    stamp = _generate(world, world.a, OWEN, world.pid)[1]["logo"]
    user = _user(world.a, OWEN)

    async def go() -> Any:
        status, read = await _as(world.a, lambda: packages.get_draft_tree(world.pid, user=user))
        assert status == 200, read
        app = json.loads(next(f["text"] for f in read["files"] if f["path"] == "app.json"))
        app.pop("logo", None)
        app["purpose"] = "Track each purchase request to the end."
        body = {"base": read["tree_sha"], "files": {"app.json": json.dumps(app, indent=2) + "\n"}}
        return await _as(world.a, lambda: packages.save_draft_tree(
            world.pid, _Request(json.dumps(body).encode()), user=user))

    status, saved = _run(world, go)
    assert status == 200, saved
    assert tuple(_stamp_of(world)) == (stamp, "Track each purchase request to the end.")


def test_r8_a_revert_to_a_revision_before_the_logo_keeps_the_stamp(world) -> None:
    """P2-1. Save A, make a logo, save B, then revert to A. The draft reads A, with the stamp
    of the logo that the store holds. Mutation: copy the revision as it is -> red."""
    user = _user(world.a, OWEN)

    def save(purpose: str) -> None:
        async def go() -> Any:
            return await _as(world.a, lambda: packages.save_draft(
                world.pid, _Request(json.dumps({**_manifest(f"logo{TAG}-one"),
                                                "purpose": purpose}).encode()), user=user))
        status, got = _run(world, go)
        assert status == 200, got

    save("Purpose A.")
    seq_a = _admin(world, "SELECT max(seq) FROM studio_draft_revisions "
                          "WHERE app_id = CAST(:p AS uuid)", p=world.pid)[0][0]
    stamp = _generate(world, world.a, OWEN, world.pid)[1]["logo"]
    save("Purpose B.")
    assert tuple(_stamp_of(world)) == (stamp, "Purpose B.")

    async def revert() -> Any:
        async with tenant_session(world.a) as db:
            return await packages.store.revert_to_revision(
                db, OWEN, world.pid, int(seq_a), author=packages._draft_author(user))

    assert _run(world, revert) is not None
    assert tuple(_stamp_of(world)) == (stamp, "Purpose A.")


def test_r8_the_daily_cap_counts_the_audit_rows_of_the_member(world, monkeypatch) -> None:
    """P2-2. Each generate writes one app_audit row before the picture call, and the cap
    counts them for the member in the last 24 h. Over the cap: 429 and no picture. Ana's
    count is her own."""
    monkeypatch.setattr(logo, "DAILY_GENERATE_CAP", 2)
    for _ in range(2):
        logo._last.clear()
        assert _generate(world, world.a, OWEN, world.pid)[0] == 200
    logo._last.clear()
    status, detail = _generate(world, world.a, OWEN, world.pid)
    assert status == 429 and detail["code"] == "logo_daily_cap", detail
    assert world.calls == 2
    rows = _admin(world, "SELECT user_email, kind, organization_id::text FROM app_audit "
                         "WHERE app_id = CAST(:p AS uuid) AND detail->>'op' = :op",
                  p=world.pid, op=logo.GENERATE_OP)
    assert [tuple(r) for r in rows] == [(OWEN, "action", world.a)] * 2

    async def ana_count() -> Any:
        async with tenant_session(world.a) as db:
            return await logo_store.generates_today(db, ANA)

    assert _run(world, ana_count) == 0


def _new_package(world: Any, suffix: str) -> str:
    async def go() -> Any:
        return await _as(world.a, lambda: packages.create_package(
            request=_Request(json.dumps(_manifest(f"logo{TAG}-{suffix}")).encode()),
            user=_user(world.a, OWEN)))

    status, got = _run(world, go)
    assert status == 200, got
    return str(got["package"]["id"])


def test_r8_a_delete_and_a_new_package_do_not_start_the_cap_again(world, monkeypatch) -> None:
    """PR 4187 re-review P2-1, as the re-review measured it: with a cap of 2, one logo, a delete
    of the package, a new package and two more generates gave 3 pictures. The count now names no
    package, so the third generate is 429. Mutation: count only the packages of the member -> 200
    -> red."""
    monkeypatch.setattr(logo, "DAILY_GENERATE_CAP", 2)
    assert _generate(world, world.a, OWEN, world.pid)[0] == 200
    _admin(world, "DELETE FROM apps WHERE id = CAST(:p AS uuid)", p=world.pid)
    fresh = _new_package(world, "two")
    logo._last.clear()
    assert _generate(world, world.a, OWEN, fresh)[0] == 200
    logo._last.clear()
    status, detail = _generate(world, world.a, OWEN, fresh)
    assert status == 429 and detail["code"] == "logo_daily_cap", detail
    assert world.calls == 2


def test_r8_a_parallel_burst_over_four_packages_passes_the_cap_only_twice(world, monkeypatch) -> None:
    """PR 4187 re-review P2-2, as the re-review measured it: four generates at once over four
    packages, with a cap of 2, all got 200. The lock of the member now comes before the count, in
    the transaction of the insert, so exactly 2 get 200 and 2 get the cap. Mutation: drop
    ``lock_generates`` -> 4 x 200 -> red."""
    monkeypatch.setattr(logo, "DAILY_GENERATE_CAP", 2)
    pids = [world.pid] + [_new_package(world, f"burst{i}") for i in range(3)]
    real_count = logo_store.generates_today

    async def slow_count(db: Any, member: str) -> int:
        made = await real_count(db, member)
        await asyncio.sleep(0.05)  # hold the gap between the count and the insert open
        return made

    monkeypatch.setattr(logo_store, "generates_today", slow_count)

    async def burst() -> list[tuple[int, Any]]:
        async def one(pid: str) -> tuple[int, Any]:
            return await _as(world.a, lambda: logo.generate_logo(
                pid, _Request(b'{"hint": "a basket"}'), user=_user(world.a, OWEN)))
        return list(await asyncio.gather(*(one(pid) for pid in pids)))

    got = _run(world, burst)
    statuses = sorted(status for status, _ in got)
    assert statuses == [200, 200, 429, 429], got
    assert {d["code"] for status, d in got if status == 429} == {"logo_daily_cap"}
    assert world.calls == 2
    rows = _admin(world, "SELECT count(*) FROM app_audit WHERE lower(user_email) = :e "
                         "AND detail->>'op' = :op", e=OWEN, op=logo.GENERATE_OP)
    assert rows[0][0] == 2


def test_r8_the_partial_index_of_the_daily_cap_is_on_the_ladder(world) -> None:
    """PR 4187 re-review P2-1. Migration 672 adds ``app_audit_logo_generates``, so the count reads
    the generate rows only, and not each audit row of the org."""
    rows = _admin(world, "SELECT indexdef FROM pg_indexes WHERE tablename = 'app_audit' "
                         "AND indexname = 'app_audit_logo_generates'")
    assert len(rows) == 1, rows
    assert "(at)" in rows[0][0] and "package.logo.generate" in rows[0][0]
