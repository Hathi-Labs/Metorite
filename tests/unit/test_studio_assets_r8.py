"""WS-STU STU-ART (task 6523) — the graphics of an app, on a real database (R8).

Spec: ``project-docs/specs/ai_studio.md`` §14 Group ART. Code:
``gateway/routes/studio/art.py``, ``gateway/studio/assets_store.py``, the
``assets`` rules of ``packages_store.py`` and the migration that adds
``studio_app_assets`` (809), found by its CONTENT (R1).

The people and the route helpers come from ``test_studio_publish_files_r8.py``.
Each statement runs on a phase-4 promoted scratch database as the
non-privileged app role, so FORCE RLS binds. The picture call is the one stub:
no model runs.

Run (a PRIVATE ladder database)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_assets_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

import io
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.studio_manifest import manifest_hash
from fastapi import HTTPException
from gateway.routes.studio import art, logo, packages
from gateway.studio import assets_store
from PIL import Image
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_code_screen_r8 import (  # noqa: F401 - fixtures
    _approved_and_installed,
    flags_on,
)
from tests.unit.test_studio_publish_files_r8 import (  # noqa: F401 - fixtures
    _assert_non_priv,
    _call,
    _each,
    _publish,
    _Request,
    _run,
    _user,
    world,
)

pytestmark = _DB_GATE


def _picture(color: tuple[int, int, int]) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (1024, 1024), color).save(out, format="PNG")
    return out.getvalue()


class _Raw(_Request):
    """A request whose body is bytes, for an upload."""

    def __init__(self, raw: bytes) -> None:
        super().__init__()
        self._raw = raw


@pytest.fixture(autouse=True)
def _art_on(world: Any, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:  # noqa: F811
    monkeypatch.setattr(get_settings(), "studio_art_orgs", "*")
    made = SimpleNamespace(calls=[], colors=[(200, 40, 40), (10, 20, 200), (20, 160, 60)])
    logo._last.clear()

    async def _fake(prompt: str, *, source: str | None = None) -> bytes:
        made.calls.append(prompt)
        return _picture(made.colors[(len(made.calls) - 1) % len(made.colors)])

    from acb_llm import routed

    monkeypatch.setattr(routed, "image_on_router", _fake)
    yield made
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM studio_app_assets"))
        c.execute(text("DELETE FROM app_audit WHERE detail->>'op' = 'package.logo.generate'"))


def _who(world: Any) -> SimpleNamespace:  # noqa: F811
    return SimpleNamespace(
        ana=_user("ana", world.a, publish_right=True),
        admin=_user("admin", world.a, publish_right=True),
        bob=_user("bob", world.a),
        other=_user("ana", world.b, publish_right=True))


async def _new_app(ana: Any) -> str:
    mid = f"art{uuid.uuid4().hex[:8]}"
    made = await _call(ana, packages.create_package, request=_Request(
        {"studio": 1, "id": mid, "name": "Kiosk", "purpose": "Log site visits."}))
    assert not isinstance(made, HTTPException), made.detail
    return str(made["package"]["id"])


async def _generate(user: Any, pid: str, name: str, **body: Any) -> Any:
    logo._last.clear()
    return await _call(user, art.generate_asset, package_id=pid, name=name,
                       request=_Request(body or {"kind": "icon"}))


async def _map(user: Any, pid: str, view: str | None = None) -> Any:
    return await _call(user, art.list_assets, package_id=pid, view=view)


async def _read(user: Any, pid: str, name: str, view: str | None = None) -> Any:
    return await _call(user, art.get_asset, package_id=pid, name=name, request=_Request(), view=view)


def _rows(world: Any, sql: str, **params: Any) -> list[Any]:  # noqa: F811
    with world.p.admin_engine.begin() as c:
        return c.execute(text(sql), params).all()


def test_r8_the_table_forces_rls(world: Any, app_engine: Any) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    got = _rows(world, "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                       "WHERE oid = 'studio_app_assets'::regclass")
    assert tuple(got[0]) == (True, True)


def test_r8_a_generate_stores_a_webp_names_it_and_keeps_the_hash(
        world: Any, _art_on: Any) -> None:  # noqa: F811
    who = _who(world)

    async def go() -> dict[str, Any]:
        pid = await _new_app(who.ana)
        before = await _call(who.ana, packages.get_package, package_id=pid)
        made = await _generate(who.ana, pid, "urgent", kind="icon", subject="a red flag")
        return {"pid": pid, "before": before, "made": made,
                "after": await _call(who.ana, packages.get_package, package_id=pid),
                "map": await _map(who.ana, pid),
                "read": await _read(who.ana, pid, "urgent")}

    got = _run(world, go)
    assert not isinstance(got["made"], HTTPException), got["made"].detail
    assert got["map"]["assets"]["urgent"] == {"stamp": got["made"]["stamp"], "kind": "icon"}
    assert got["read"].media_type == "image/webp"
    assert Image.open(io.BytesIO(got["read"].body)).size == (256, 256)
    assert "a red flag" in _art_on.calls[0]
    before, after = got["before"]["package"], got["after"]["package"]
    assert after["manifest_hash"] == before["manifest_hash"] == manifest_hash(after["manifest"])
    rows = _rows(world, "SELECT kind, source, organization_id::text FROM studio_app_assets "
                        "WHERE package_id = CAST(:p AS uuid)", p=got["pid"])
    assert [tuple(r) for r in rows] == [("icon", "generated", world.a)]


def test_r8_a_generate_holds_the_busy_slot_until_the_picture_is_stored(
        world: Any, _art_on: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    # Mutation: move ``_keep`` after the ``finally`` of ``generate_asset`` -> red.
    who = _who(world)
    seen: list[bool] = []
    real = art._keep

    async def watched(user: Any, pid: str, *args: Any) -> Any:
        seen.append((user.organization_id, pid) in logo._busy)
        if len(seen) == 2:
            raise HTTPException(status_code=422, detail="full")
        return await real(user, pid, *args)

    monkeypatch.setattr(art, "_keep", watched)

    async def go() -> tuple[str, Any]:
        pid = await _new_app(who.ana)
        await _generate(who.ana, pid, "one")
        assert (who.ana.organization_id, pid) not in logo._busy
        return pid, await _generate(who.ana, pid, "two")

    pid, refused = _run(world, go)
    assert seen == [True, True] and isinstance(refused, HTTPException)
    assert (who.ana.organization_id, pid) not in logo._busy


def test_r8_another_org_and_another_member_get_404_and_cost_no_picture(
        world: Any, _art_on: Any) -> None:  # noqa: F811
    who = _who(world)

    async def go() -> list[Any]:
        pid = await _new_app(who.ana)
        got = [await _generate(who.other, pid, "x"), await _generate(who.bob, pid, "x")]
        assert _art_on.calls == []
        await _generate(who.ana, pid, "x")
        got += [await _map(who.other, pid), await _read(who.bob, pid, "x"),
                await _call(who.bob, art.delete_asset, package_id=pid, name="x")]
        return got

    for got in _run(world, go):
        assert isinstance(got, HTTPException) and got.status_code == 404, got


def test_r8_a_viewer_reads_the_live_map_only(
        world: Any, app_engine: Any, flags_on: Any) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    who = _who(world)

    async def go() -> dict[str, Any]:
        pid = await _new_app(who.ana)
        await _generate(who.ana, pid, "one")
        done = await _publish(who.ana, pid)
        assert not isinstance(done, HTTPException), done.detail
        await _approved_and_installed(who.ana, who.admin, pid)
        await _generate(who.ana, pid, "two")
        return {"bob": await _map(who.bob, pid), "bob_one": await _read(who.bob, pid, "one"),
                "bob_two": await _read(who.bob, pid, "two"),
                "bob_draft": await _map(who.bob, pid, "draft"),
                "ana": await _map(who.ana, pid), "ana_live": await _map(who.ana, pid, "live")}

    got = _run(world, go)
    assert set(got["bob"]["assets"]) == {"one"}
    assert got["bob_one"].media_type == "image/webp"
    assert got["bob_two"].status_code == 404 and got["bob_draft"].status_code == 404
    assert set(got["ana"]["assets"]) == {"one", "two"}
    assert set(got["ana_live"]["assets"]) == {"one"}


def test_r8_a_revert_brings_the_old_picture_back(
        world: Any, _art_on: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    monkeypatch.setattr(get_settings(), "studio_revisions_orgs", "*")
    who = _who(world)

    async def go() -> dict[str, Any]:
        pid = await _new_app(who.ana)
        first = await _generate(who.ana, pid, "flag")
        listed = await _call(who.ana, packages.list_draft_revisions, package_id=pid)
        seq = max(r["seq"] for r in listed["revisions"])
        second = await _generate(who.ana, pid, "flag")
        current = await _call(who.ana, packages.get_package, package_id=pid)
        reverted = await _call(who.ana, packages.revert_draft_revision, package_id=pid, seq=str(seq),
                               based_on=current["package"]["manifest_hash"])
        return {"first": first, "second": second, "reverted": reverted,
                "map": await _map(who.ana, pid)}

    got = _run(world, go)
    assert got["first"]["stamp"] != got["second"]["stamp"]
    assert not isinstance(got["reverted"], HTTPException), got["reverted"].detail  # not "same"
    assert got["map"]["assets"]["flag"]["stamp"] == got["first"]["stamp"]


def test_r8_a_save_keeps_the_stored_map_and_a_stale_save_drops_no_graphic(world: Any) -> None:  # noqa: F811
    """``manifest_hash`` leaves ``assets`` out, so the ``based_on`` of a save cannot see a
    graphic that was made or deleted after the member read the draft."""
    who = _who(world)

    async def go() -> dict[str, Any]:
        pid = await _new_app(who.ana)
        await _generate(who.ana, pid, "a")
        read = (await _call(who.ana, packages.get_package, package_id=pid))["package"]
        await _generate(who.ana, pid, "b")

        async def save(manifest: dict[str, Any]) -> Any:
            return await _call(who.ana, packages.save_draft, package_id=pid,
                               request=_Request(manifest), based_on=read["manifest_hash"])

        stale = await save(read["manifest"])
        forged = await save({**read["manifest"],
                             "assets": {"a": {"stamp": "a" * 64, "kind": "icon"}}})
        await _call(who.ana, art.delete_asset, package_id=pid, name="a")
        undeleted = await save(read["manifest"])
        return {"stale": stale, "forged": forged, "undeleted": undeleted,
                "map": await _map(who.ana, pid),
                "rows": _rows(world, "SELECT count(*) FROM studio_app_assets "
                                     "WHERE package_id = CAST(:p AS uuid)", p=pid)}

    got = _run(world, go)
    assert set(got["stale"]["package"]["manifest"]["assets"]) == {"a", "b"}
    assert set(got["forged"]["package"]["manifest"]["assets"]) == {"a", "b"}
    assert got["forged"]["package"]["manifest"]["assets"]["a"]["stamp"] != "a" * 64
    assert set(got["undeleted"]["package"]["manifest"]["assets"]) == {"b"}
    assert set(got["map"]["assets"]) == {"b"}
    assert got["rows"][0][0] == 2  # the pictures stay for the revisions that name them


def test_r8_the_cap_prunes_old_pictures_and_a_revert_drops_a_pruned_name(
        world: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    monkeypatch.setattr(get_settings(), "studio_revisions_orgs", "*")
    monkeypatch.setattr(assets_store, "MAX_IMAGES_PER_PACKAGE", 3)
    monkeypatch.setattr(assets_store, "_PRUNE_SQL", assets_store._PRUNE_SQL.replace(
        f"LIMIT {assets_store.KEPT_REVISIONS})", "LIMIT 2)"))
    who = _who(world)

    async def go() -> dict[str, Any]:
        pid = await _new_app(who.ana)
        colour = 0

        async def upload(name: str) -> Any:
            nonlocal colour
            colour += 40
            return await _call(who.ana, art.upload_asset, package_id=pid, name=name,
                               kind="icon", request=_Raw(_picture((colour, 9, 9))))

        first = await upload("flag")
        listed = await _call(who.ana, packages.list_draft_revisions, package_id=pid)
        seq = max(r["seq"] for r in listed["revisions"])
        made = [await upload("flag") for _ in range(5)]
        current = (await _call(who.ana, packages.get_package, package_id=pid))["package"]
        reverted = await _call(who.ana, packages.revert_draft_revision, package_id=pid,
                               seq=str(seq), based_on=current["manifest_hash"])
        return {"first": first, "made": made, "reverted": reverted,
                "map": await _map(who.ana, pid),
                "rows": _rows(world, "SELECT stamp FROM studio_app_assets "
                                     "WHERE package_id = CAST(:p AS uuid)", p=pid)}

    got = _run(world, go)
    stamps = {r[0] for r in got["rows"]}
    assert all(not isinstance(m, HTTPException) for m in got["made"]), got["made"]
    assert len(stamps) <= 3 and got["first"]["stamp"] not in stamps
    assert not isinstance(got["reverted"], HTTPException), got["reverted"].detail
    assert got["map"]["assets"] == {}


def test_r8_an_upload_counts_no_generate_and_the_daily_cap_stops_a_generate(
        world: Any, _art_on: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    who = _who(world)
    monkeypatch.setattr(logo, "DAILY_GENERATE_CAP", 2)

    async def go() -> dict[str, Any]:
        pid = await _new_app(who.ana)
        up = await _call(who.ana, art.upload_asset, package_id=pid, name="mine", kind="cover",
                         request=_Raw(_picture((1, 2, 3))))
        a = await _generate(who.ana, pid, "a")
        b = await _generate(who.ana, pid, "b")
        c = await _generate(who.ana, pid, "c")
        return {"up": up, "a": a, "b": b, "c": c}

    got = _run(world, go)
    assert got["up"]["kind"] == "cover" and not isinstance(got["b"], HTTPException)
    assert got["c"].status_code == 429 and got["c"].detail["code"] == "logo_daily_cap"
    assert len(_art_on.calls) == 2


def test_r8_off_the_flag_each_route_is_404_and_a_save_adds_no_map(
        world: Any, _art_on: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    who = _who(world)

    async def go() -> dict[str, Any]:
        pid = await _new_app(who.ana)
        monkeypatch.setattr(get_settings(), "studio_art_orgs", "")
        held = (await _call(who.ana, packages.get_package, package_id=pid))["package"]
        add = await _call(who.ana, packages.save_draft, package_id=pid, based_on=held["manifest_hash"],
                          request=_Request({**held["manifest"], "assets": {}}))
        return {"add": add, "gen": await _generate(who.ana, pid, "x"), "map": await _map(who.ana, pid)}

    got = _run(world, go)
    assert got["gen"].status_code == 404 and got["map"].status_code == 404
    assert got["add"].status_code == 422
    assert _art_on.calls == []
