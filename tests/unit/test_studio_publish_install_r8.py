"""WS-PKG PKG-8a — a publish keeps the owner's private install, on a real
database (R8).

Spec: ``project-docs/specs/package_host.md``, the PKG-8a row of §10. Code:
``gateway/routes/studio/packages.py`` (``publish`` and ``_keep_install``),
``gateway/package_host/studio_app.py`` and ``store.set_version``. The
hermetic twin is ``tests/unit/test_studio_publish_install.py``.

The real publish handler and the real ``GET /shell/manifest`` handler run on
a phase-4 promoted scratch database, as the non-privileged app role, so FORCE
RLS binds each statement. Each call binds its org as the auth layer does.

Run (a PRIVATE ladder database, one R8 suite at a time, because the
``promoted`` fixture drops ``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    export TENANT_LADDER_DATABASE_URL="${TENANT_LADDER_DATABASE_URL%/*}/<private db>"
    uv run pytest tests/unit/test_studio_publish_install_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Acceptance (PKG-8a).**

1. With ``PACKAGE_HOST_ORGS`` on for the org, a publish writes one private
   install for the owner at the published version, with no end date, and one
   ``nav`` claim keyed by its href. With the switch off, it writes no row,
   and the answer has the same keys.
2. A second publish moves that install to the new version and rewrites its
   claim. It writes no second row and is not 409. Two publishes at once
   leave one install at the newest version. A paused install stays paused.
3. A refused install rolls the publish back. A 409 or a 422 of the store is
   its ``detail_for`` of the member.
4. ``GET /shell/manifest`` shows the entry to the owner, and to no other
   member of the org or of another org.

**Acceptance (PKG-12, §6.2 step 1).**

5. A first publish with ``origin`` = ``chat`` writes the private install with
   ``ends_at`` 30 days after the publish. A publish from the IDE (no origin,
   or ``ide``) writes NULL. A second publish, from chat or from the IDE,
   keeps the date that the install holds. A bad origin is 422 and writes
   nothing. ``GET /shell/manifest`` shows the install to its owner after the
   publish, so ``/apps/<package id>`` opens with no chat run.

**R7: red first, then mutate.** Each mutation ran on 2026-11-07, and the
build report holds the counts.

* M1. ``packages._keep_install``: return at once. 7 of the 8 tests go red.
  Only the test of the switch off stays green.
* M2. ``studio_app.keep_private_install``: skip ``set_version`` and always
  call ``install``. 3 tests go red with 409 ``already_installed``: the
  second publish, two publishes at once, and the paused install.
* M3 (PKG-12). ``packages._keep_install``: give no end date for chat. The
  chat tests of section 7 go red.
* M4 (PKG-12). ``studio_app.keep_private_install``: pass *ends_at* to
  ``set_version`` as a new end date. The tests of a second publish go red.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from acb_common.app_manifests.shell_manifest import SystemContribution
from acb_common.db import bind_tenant, release_tenant, tenant_session
from fastapi import HTTPException
from gateway.package_host import store, studio_app
from gateway.routes.shell import manifest as shell_manifest
from gateway.routes.studio import packages
from sqlalchemy import text
from starlette.requests import Request

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
ANA = f"Ana.{TAG}@pkg8a.test"
ANA_LOW = ANA.lower()
BEN = f"ben.{TAG}@pkg8a.test"
ZED = f"zed.{TAG}@pkg8a.test"
_COUNTER = iter(range(10_000))
_ANSWER_KEYS = {"version", "objects", "sync"}


def _manifest(mid: str, name: str = "Field visits",
              jobs: list[dict[str, str]] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "studio": 1, "id": mid, "name": name, "purpose": "Track install visits.",
        "objects": [{"name": "visit", "fields": [{"key": "site", "type": "text"}]}],
        "actions": [{"id": "find", "uses": "object:visit.list"}],
    }
    if jobs is not None:
        out["views"] = [{"id": j["view"], "block": "markdown", "text": "x"} for j in jobs]
        out["shell"] = {"jobs": jobs}
    return out


def _mid() -> str:
    return f"p8{TAG}-app{next(_COUNTER)}"


def _user(org: str, email: str, features: tuple[str, ...] = ("feature:studio",)) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(list(features)), organization_id=org)


class _Request:
    """The body stream that a package handler reads."""

    def __init__(self, payload: Any = None) -> None:
        self._raw = b"" if payload is None else json.dumps(payload).encode("utf-8")

    async def stream(self) -> Any:
        yield self._raw


async def _call(route: str, org: str, email: str, pid: str | None = None,
                payload: Any = None) -> tuple[int, Any]:
    """Call the real package handler *route* with *org* bound. Answers (200,
    answer) or the status and the detail of a refusal."""
    handler = getattr(packages, route)
    kwargs: dict[str, Any] = {"user": _user(org, email)}
    if pid is not None:
        kwargs["package_id"] = pid
    if route in ("create_package", "save_draft", "publish"):
        kwargs["request"] = _Request(payload)
    token = bind_tenant(org)
    try:
        return 200, await handler(**kwargs)
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


async def _new(org: str, email: str, manifest: dict[str, Any]) -> str:
    status, got = await _call("create_package", org, email, payload=manifest)
    assert status == 200, got
    return str(got["package"]["id"])


async def _publish(org: str, email: str, pid: str,
                   origin: str | None = None) -> tuple[int, Any]:
    payload: dict[str, Any] = {} if origin is None else {"origin": origin}
    return await _call("publish", org, email, pid, payload=payload)


def _run(world: Any, fn: Callable[[], Awaitable[Any]]) -> Any:
    """Run ``fn()`` in a new event loop, on the app role's engine."""
    async def go() -> Any:
        async with tenant_engine_scope(world.p.app_url.render_as_string(hide_password=False)):
            return await fn()
    return asyncio.run(go())


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811
    """Org A and org B, with Studio on for both and the package host on for
    org A only. Every package that a test makes has a slug that starts with
    ``p8<tag>``, and the teardown removes it. The installs and the claims go
    by cascade."""
    p = promoted
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "package_host_orgs", p.org_a)
    # STU-LAND (task 5554): org A is on STUDIO_CODE_FIRST_ORGS, so its nav claim carries the purpose
    # (STORE-1). test_r8_off_the_code_first_flag_the_nav_claim_is_mains holds the other arm.
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", p.org_a)
    yield SimpleNamespace(p=p, a=p.org_a, b=p.org_b)
    with p.admin_engine.begin() as c:
        ids = [str(r[0]) for r in c.execute(text(
            "SELECT id FROM apps WHERE slug LIKE :t"), {"t": f"p8{TAG}-%"}).all()]
        c.execute(text("DELETE FROM app_audit WHERE app_id = ANY(CAST(:ids AS uuid[]))"),
                  {"ids": ids})
        c.execute(text("DELETE FROM studio_objects WHERE package_id = ANY(CAST(:ids AS uuid[]))"),
                  {"ids": ids})
        c.execute(text("DELETE FROM app_versions WHERE app_id = ANY(CAST(:ids AS uuid[]))"),
                  {"ids": ids})
        c.execute(text("DELETE FROM apps WHERE slug LIKE :t"), {"t": f"p8{TAG}-%"})


# ── Readers (as the superuser, so RLS hides nothing) ───────────────────────


def _installs(world: Any, pid: str) -> list[dict[str, Any]]:
    with world.p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT id::text, organization_id::text, version, scope_kind, scope_subject, "
            "installed_by, ends_at, state FROM package_install "
            "WHERE app_id = CAST(:p AS uuid) ORDER BY created_at"), {"p": pid}).all()
    keys = ("id", "org", "version", "kind", "subject", "by", "ends_at", "state")
    return [dict(zip(keys, r, strict=True)) for r in rows]


def _claims(world: Any, install_id: str) -> list[tuple[str, str, Any, int]]:
    with world.p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT point, key, payload, position FROM package_contribution "
            "WHERE install_id = CAST(:i AS uuid) ORDER BY point, key"), {"i": install_id}).all()
    return [(r[0], r[1], r[2] if not isinstance(r[2], str) else json.loads(r[2]), r[3])
            for r in rows]


def _versions(world: Any, pid: str) -> list[int]:
    with world.p.admin_engine.connect() as c:
        return [int(r[0]) for r in c.execute(text(
            "SELECT version FROM app_versions WHERE app_id = CAST(:p AS uuid) ORDER BY version"),
            {"p": pid}).all()]


def _app(world: Any, pid: str) -> tuple[Any, ...]:
    with world.p.admin_engine.connect() as c:
        return tuple(c.execute(text(
            "SELECT status, live_version FROM apps WHERE id = CAST(:p AS uuid)"),
            {"p": pid}).one())


def _view(world: Any, who: str, org: str,
          features: tuple[str, ...] = ("feature:studio",)) -> Any:
    """Call the real ``GET /shell/manifest`` as *who* in *org*. Answers the
    status and the nav entries of installs, by key."""
    user = _user(org, who, features)
    req = Request({"type": "http", "method": "GET", "path": "/shell/manifest", "headers": []})

    async def go() -> Any:
        token = bind_tenant(org)
        try:
            return await shell_manifest.shell_manifest(req, user)
        except HTTPException as exc:
            return SimpleNamespace(status_code=exc.status_code, body=b"")
        finally:
            release_tenant(token)

    resp = _run(world, go)
    if resp.status_code != 200:
        return SimpleNamespace(status=resp.status_code, nav={}, jobs={})
    body = json.loads(resp.body)
    nav = {e["key"]: e for e in body["contributions"].get("nav", [])
           if e["install_id"] is not None}
    jobs = {e["key"]: e for e in body["contributions"].get("jobs", [])
            if e["install_id"] is not None}
    return SimpleNamespace(status=200, nav=nav, jobs=jobs)


def _expected_payload(pid: str, label: str = "Field visits") -> dict[str, Any]:
    href = f"/apps/{pid}"
    # STORE-1 (task 5573): the purpose of the manifest goes in the claim as ``description``.
    return {"href": href, "label": label, "icon": "Boxes", "feature": "studio",
            "description": "Track install visits."}


# ── 1. One private install, and nothing with the switch off ───────────────


def test_r8_with_the_switch_off_a_publish_writes_no_install(world, monkeypatch) -> None:
    for value in ("", world.b):
        monkeypatch.setattr(get_settings(), "package_host_orgs", value)

        async def go() -> tuple[str, tuple[int, Any]]:
            pid = await _new(world.a, ANA, _manifest(_mid()))
            return pid, await _publish(world.a, ANA, pid)

        pid, (status, got) = _run(world, go)
        assert status == 200, got
        assert set(got) == _ANSWER_KEYS
        assert _versions(world, pid) == [1]
        assert _installs(world, pid) == [], value


def test_r8_a_publish_writes_one_private_install_and_one_nav_claim(world) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        pid = await _new(world.a, ANA, _manifest(_mid()))
        return pid, await _publish(world.a, ANA, pid)

    pid, (status, got) = _run(world, go)
    assert status == 200, got
    assert set(got) == _ANSWER_KEYS          # the answer is the answer of the switch off
    [row] = _installs(world, pid)
    assert {k: row[k] for k in ("org", "version", "kind", "subject", "by", "ends_at",
                                "state")} == {
        "org": world.a, "version": 1, "kind": "private", "subject": ANA_LOW, "by": ANA_LOW,
        "ends_at": None, "state": "active"}
    assert _claims(world, row["id"]) == [("nav", f"/apps/{pid}", _expected_payload(pid), 0)]


def test_r8_off_the_code_first_flag_the_nav_claim_is_mains(world, monkeypatch) -> None:
    """STU-LAND (task 5554), item 2 of the verifier: org A off STUDIO_CODE_FIRST_ORGS writes main's nav
    payload, with no description, on the real store."""
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", "")

    async def go() -> tuple[str, tuple[int, Any]]:
        pid = await _new(world.a, ANA, _manifest(_mid()))
        return pid, await _publish(world.a, ANA, pid)

    pid, (status, got) = _run(world, go)
    assert status == 200, got
    [row] = _installs(world, pid)
    payload = {k: v for k, v in _expected_payload(pid).items() if k != "description"}
    assert _claims(world, row["id"]) == [("nav", f"/apps/{pid}", payload, 0)]



def test_r8_off_code_first_a_save_may_not_add_samples(world, monkeypatch) -> None:
    """STU-LAND (task 5554), item 7 of the verifier, on the real store: off STUDIO_CODE_FIRST_ORGS a create that
    adds ``samples`` gets main's refusal of an unknown key and writes nothing. On the flag it passes."""
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", "")
    plain = _manifest(_mid())
    samples = {**plain, "id": _mid(),
               "objects": [{**plain["objects"][0], "samples": [{"site": "North gate"}]}]}

    async def off() -> Any:
        return await _call("create_package", world.a, ANA, payload=samples)

    a = _run(world, off)
    assert a[0] == 422 and a[1]["errors"] == [
        {"path": "$.objects[0].samples", "message": "`samples` is not a v1 manifest key. Remove it."}], a
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", world.a)

    async def on() -> Any:
        return await _call("create_package", world.a, ANA, payload={**samples, "id": _mid()})

    status, got = _run(world, on)
    assert status == 200, got


def test_r8_off_the_logo_flag_a_save_may_not_add_a_logo(world, monkeypatch) -> None:
    """STU-LAND (task 5554), item 7 of the verifier, on the real store: off STUDIO_LOGO_ORGS a create or a save
    that adds ``logo`` gets main's refusal of an unknown key and writes nothing."""
    monkeypatch.setattr(get_settings(), "studio_logo_orgs", "")
    plain = _manifest(_mid())
    logo = {**plain, "id": _mid(), "logo": "abcdefabcdef"}

    async def off() -> tuple[Any, Any]:
        b = await _call("create_package", world.a, ANA, payload=logo)
        pid = await _new(world.a, ANA, plain)
        c = await _call("save_draft", world.a, ANA, pid, payload={**plain, "logo": "abcdefabcdef"})
        return b, c

    b, c = _run(world, off)
    assert b[0] == 422 and b[1]["errors"] == [
        {"path": "$.logo", "message": "`logo` is not a v1 manifest key. Remove it."}], b
    assert c[0] == 422 and [e["path"] for e in c[1]["errors"]] == ["$.logo"], c

# ── 2. A later publish moves the same install ──────────────────────────────


def test_r8_a_second_publish_moves_the_install_and_rewrites_its_claim(world) -> None:
    mid = _mid()

    async def go() -> tuple[str, list[tuple[int, Any]]]:
        pid = await _new(world.a, ANA, _manifest(mid))
        first = await _publish(world.a, ANA, pid)
        saved = await _call("save_draft", world.a, ANA, pid, payload=_manifest(mid, "Site visits"))
        assert saved[0] == 200, saved
        return pid, [first, await _publish(world.a, ANA, pid)]

    pid, got = _run(world, go)
    assert [s for s, _ in got] == [200, 200], got
    assert got[1][1]["version"]["version"] == 2
    [row] = _installs(world, pid)
    assert row["version"] == 2 and row["state"] == "active"
    assert _claims(world, row["id"]) == [
        ("nav", f"/apps/{pid}", _expected_payload(pid, "Site visits"), 0)]


def test_r8_two_publishes_at_once_leave_one_install_at_the_newest_version(world) -> None:
    async def go() -> tuple[str, list[tuple[int, Any]]]:
        pid = await _new(world.a, ANA, _manifest(_mid()))
        return pid, list(await asyncio.gather(_publish(world.a, ANA, pid),
                                              _publish(world.a, ANA, pid)))

    pid, got = _run(world, go)
    assert [s for s, _ in got] == [200, 200], got
    assert _versions(world, pid) == [1, 2]
    [row] = _installs(world, pid)
    assert row["version"] == 2
    assert len(_claims(world, row["id"])) == 1


def test_r8_a_paused_install_stays_paused_at_the_new_version(world) -> None:
    async def first() -> str:
        pid = await _new(world.a, ANA, _manifest(_mid()))
        assert (await _publish(world.a, ANA, pid))[0] == 200
        return pid

    pid = _run(world, first)
    with world.p.admin_engine.begin() as c:
        c.execute(text("UPDATE package_install SET state = 'paused' "
                       "WHERE app_id = CAST(:p AS uuid)"), {"p": pid})
    status, got = _run(world, lambda: _publish(world.a, ANA, pid))
    assert status == 200, got
    [row] = _installs(world, pid)
    assert (row["version"], row["state"]) == (2, "paused")


# ── 3. A refused install rolls the publish back ────────────────────────────


def test_r8_a_taken_key_is_409_with_the_detail_for_the_member_and_no_version(world) -> None:
    """Ana's private install of another app holds the key of the new app.
    The claims of one member overlap, so the store refuses, and the publish
    goes back with it."""
    async def setup() -> tuple[str, str, str]:
        pid = await _new(world.a, ANA, _manifest(_mid()))
        other = await _new(world.a, ANA, _manifest(_mid()))
        async with tenant_session(world.a) as db:
            held = await store.install(
                db, app_id=other, version=None, scope_subject=ANA, scope_kind="private",
                installed_by=ANA, ends_at=None,
                contributions=[store.Contribution(point="nav", key=f"/apps/{pid}")])
        return pid, other, held.id

    pid, other, held = _run(world, setup)
    status, got = _run(world, lambda: _publish(world.a, ANA, pid))
    assert status == 409, got
    assert got == {
        "code": "claim_taken", "point": "nav", "key": f"/apps/{pid}",
        "message": f"The nav key '/apps/{pid}' is taken by a private install.",
        "holder": {"source": "private", "package": other, "install_id": held,
                   "scope_subject": ANA_LOW}}
    assert _versions(world, pid) == []
    assert _app(world, pid) == ("draft", None)
    assert _installs(world, pid) == []
    [kept] = _installs(world, other)
    assert kept["id"] == held


def test_r8_a_refused_claim_is_422_with_the_detail_and_no_version(world, monkeypatch) -> None:
    def too_long(app_id: str, manifest: Any, **kw: Any) -> list[store.Contribution]:
        return [store.Contribution(point="nav", key="k" * (store.MAX_KEY_BYTES + 1))]

    monkeypatch.setattr(studio_app, "claims_of", too_long)

    async def go() -> tuple[str, tuple[int, Any]]:
        pid = await _new(world.a, ANA, _manifest(_mid()))
        return pid, await _publish(world.a, ANA, pid)

    pid, (status, got) = _run(world, go)
    assert status == 422, got
    assert set(got) == {"code", "message"} and got["code"] == "bad_key"
    assert _versions(world, pid) == [] and _installs(world, pid) == []


# ── 4. The resolve shows the entry to the owner only ───────────────────────


def test_r8_the_shell_manifest_shows_the_entry_to_the_owner_only(world, monkeypatch) -> None:
    async def go() -> str:
        pid = await _new(world.a, ANA, _manifest(_mid()))
        assert (await _publish(world.a, ANA, pid))[0] == 200
        return pid

    pid = _run(world, go)
    href = f"/apps/{pid}"
    mine = _view(world, ANA, world.a)
    assert mine.status == 200
    assert mine.nav[href] == {**_expected_payload(pid), "key": href, "source": "private",
                              "install_id": _installs(world, pid)[0]["id"],
                              "needs_setup": False}
    assert href not in _view(world, BEN, world.a).nav
    # Org B is off: the route answers 404 there.
    assert _view(world, ZED, world.b).status == 404
    monkeypatch.setattr(get_settings(), "package_host_orgs", f"{world.a},{world.b}")
    for who in (ZED, ANA):
        other = _view(world, who, world.b)
        assert other.status == 200 and href not in other.nav, who
    # A member who lacks the feature of the app page does not see the entry.
    assert href not in _view(world, ANA, world.a, ("feature:projects",)).nav


# ── 5. The delete dialog counts the owner's entry (fix round 2) ────────────


def test_r8_the_delete_preview_counts_the_owners_active_entry_only(world) -> None:
    """The dialog says "Its entry in your sidebar goes too." only for an active
    private install of the owner. A paused or an archived install is no entry,
    and it still counts in ``installs``."""
    async def go() -> str:
        pid = await _new(world.a, ANA, _manifest(_mid()))
        assert (await _publish(world.a, ANA, pid))[0] == 200
        return pid

    pid = _run(world, go)

    def totals() -> dict[str, Any]:
        status, got = _run(world, lambda: _call("delete_preview", world.a, ANA, pid))
        assert status == 200, got
        return got["totals"]

    first = totals()
    assert (first["installs"], first["other_member_installs"], first["own_entries"]) == (1, 0, 1)
    for state, extra in (("paused", ""), ("archived", ", archived_at = now()")):
        with world.p.admin_engine.begin() as c:
            c.execute(text(f"UPDATE package_install SET state = :s{extra} "
                           "WHERE app_id = CAST(:p AS uuid)"), {"s": state, "p": pid})
        got = totals()
        assert (got["installs"], got["own_entries"]) == (1, 0), state


# ── 6. The jobs of the manifest (PKG-8c) ───────────────────────────────────

_JOBS = [{"verb": "Log a visit", "view": "visits"}, {"verb": "Plan a round", "view": "rounds"}]


def test_r8_the_jobs_show_to_the_owner_only(world, monkeypatch) -> None:
    async def go() -> str:
        pid = await _new(world.a, ANA, _manifest(_mid(), jobs=_JOBS))
        assert (await _publish(world.a, ANA, pid))[0] == 200
        return pid

    pid = _run(world, go)
    [row] = _installs(world, pid)
    claims = _claims(world, row["id"])
    assert [(c[0], c[1]) for c in claims] == [
        ("jobs", f"{pid}:rounds"), ("jobs", f"{pid}:visits"), ("nav", f"/apps/{pid}")]
    mine = _view(world, ANA, world.a)
    assert set(mine.jobs) == {f"{pid}:visits", f"{pid}:rounds"}
    entry = mine.jobs[f"{pid}:visits"]
    assert (entry["label"], entry["href"], entry["feature"], entry["source"]) == (
        "Log a visit", f"/apps/{pid}", "studio", "private")
    assert _view(world, BEN, world.a).jobs == {}
    monkeypatch.setattr(get_settings(), "package_host_orgs", f"{world.a},{world.b}")
    for who in (ZED, ANA):
        assert _view(world, who, world.b).jobs == {}, who
    assert _view(world, ANA, world.a, ("feature:projects",)).jobs == {}


def test_r8_a_second_publish_that_drops_a_job_removes_its_claim(world) -> None:
    mid = _mid()

    async def go() -> str:
        pid = await _new(world.a, ANA, _manifest(mid, jobs=_JOBS))
        assert (await _publish(world.a, ANA, pid))[0] == 200
        saved = await _call("save_draft", world.a, ANA, pid,
                            payload=_manifest(mid, jobs=_JOBS[:1]))
        assert saved[0] == 200, saved
        assert (await _publish(world.a, ANA, pid))[0] == 200
        return pid

    pid = _run(world, go)
    [row] = _installs(world, pid)
    assert [(c[0], c[1]) for c in _claims(world, row["id"])] == [
        ("jobs", f"{pid}:visits"), ("nav", f"/apps/{pid}")]


def test_r8_a_job_that_a_system_job_holds_refuses_the_publish_and_writes_nothing(
        world, monkeypatch) -> None:
    mid = _mid()

    async def first() -> str:
        pid = await _new(world.a, ANA, _manifest(mid))
        assert (await _publish(world.a, ANA, pid))[0] == 200
        saved = await _call("save_draft", world.a, ANA, pid,
                            payload=_manifest(mid, jobs=_JOBS[:1]))
        assert saved[0] == 200, saved
        return pid

    pid = _run(world, first)
    [before] = _installs(world, pid)
    claims_before = _claims(world, before["id"])
    held = SystemContribution(point="jobs", key=f"{pid}:visits", package="zz-system")
    monkeypatch.setattr(store, "_system_keys", lambda: {("jobs", held.key): held})
    status, got = _run(world, lambda: _publish(world.a, ANA, pid))
    assert status == 409, got
    assert got["code"] == "claim_taken" and (got["point"], got["key"]) == ("jobs", held.key)
    assert got["holder"]["source"] == "system" and got["holder"]["package"] == "zz-system"
    assert _versions(world, pid) == [1]
    assert _installs(world, pid) == [before]
    assert _claims(world, before["id"]) == claims_before


# ── 7. The end date of an app made in chat (PKG-12) ────────────────────────

#: The slack of "about 30 days": the time of one publish call and the clock.
_SLACK = timedelta(minutes=5)


def _about_30_days(ends_at: Any, before: datetime, after: datetime) -> bool:
    return (ends_at is not None
            and before + store.CHAT_ENDS - _SLACK <= ends_at <= after + store.CHAT_ENDS + _SLACK)


def test_r8_a_chat_publish_writes_an_end_date_30_days_out(world) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        pid = await _new(world.a, ANA, _manifest(_mid()))
        return pid, await _publish(world.a, ANA, pid, "chat")

    before = datetime.now(UTC)
    pid, (status, got) = _run(world, go)
    after = datetime.now(UTC)
    assert status == 200, got
    assert set(got) == _ANSWER_KEYS
    [row] = _installs(world, pid)
    assert (row["kind"], row["subject"], row["by"], row["state"]) == (
        "private", ANA_LOW, ANA_LOW, "active")
    assert _about_30_days(row["ends_at"], before, after), row["ends_at"]
    # The owner sees the entry after the chat run ends: the resolve reads the row.
    mine = _view(world, ANA, world.a)
    assert f"/apps/{pid}" in mine.nav
    assert f"/apps/{pid}" not in _view(world, BEN, world.a).nav


def test_r8_an_ide_publish_writes_no_end_date(world) -> None:
    for origin in (None, "ide"):
        async def go(origin: str | None = origin) -> tuple[str, tuple[int, Any]]:
            pid = await _new(world.a, ANA, _manifest(_mid()))
            return pid, await _publish(world.a, ANA, pid, origin)

        pid, (status, got) = _run(world, go)
        assert status == 200, got
        [row] = _installs(world, pid)
        assert row["ends_at"] is None, origin


def test_r8_a_second_publish_keeps_the_end_date_of_the_install(world) -> None:
    """A chat app keeps its first date after a later chat or IDE publish. An
    IDE app keeps NULL after a later chat publish."""
    mid, ide_mid = _mid(), _mid()

    async def go() -> tuple[str, str, list[tuple[int, Any]]]:
        pid = await _new(world.a, ANA, _manifest(mid))
        first = await _publish(world.a, ANA, pid, "chat")
        ide = await _new(world.a, ANA, _manifest(ide_mid))
        return pid, ide, [first, await _publish(world.a, ANA, ide)]

    pid, ide, got = _run(world, go)
    assert [s for s, _ in got] == [200, 200], got
    [row] = _installs(world, pid)
    first_end = row["ends_at"]
    assert first_end is not None
    for origin in ("chat", None, "chat"):
        status, out = _run(world, lambda o=origin: _publish(world.a, ANA, pid, o))
        assert status == 200, out
        status, out = _run(world, lambda o=origin: _publish(world.a, ANA, ide, o))
        assert status == 200, out
    [row] = _installs(world, pid)
    assert (row["version"], row["ends_at"]) == (4, first_end)
    [ide_row] = _installs(world, ide)
    assert (ide_row["version"], ide_row["ends_at"]) == (4, None)


def test_r8_a_bad_origin_is_422_and_writes_nothing(world) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        pid = await _new(world.a, ANA, _manifest(_mid()))
        return pid, await _call("publish", world.a, ANA, pid,
                                payload={"origin": "mcp", "ends_at": "2099-01-01T00:00:00Z"})

    pid, (status, got) = _run(world, go)
    assert status == 422, got
    assert got["errors"] == [{"path": "$.origin", "message": packages.BAD_ORIGIN}]
    assert _versions(world, pid) == [] and _installs(world, pid) == []


def test_r8_a_date_in_the_body_changes_nothing(world) -> None:
    """R5: the route reads no ``ends_at``, org or member from the body."""
    async def go() -> tuple[str, tuple[int, Any]]:
        pid = await _new(world.a, ANA, _manifest(_mid()))
        return pid, await _call("publish", world.a, ANA, pid, payload={
            "origin": "ide", "ends_at": "2026-11-12T00:00:00Z", "owner_email": BEN,
            "organization_id": world.b})

    pid, (status, got) = _run(world, go)
    assert status == 200, got
    [row] = _installs(world, pid)
    assert (row["org"], row["by"], row["ends_at"]) == (world.a, ANA_LOW, None)
