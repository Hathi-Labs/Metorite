"""STU-CF-R3 A2 on a real database: the direct writes of a custom screen (task 5549, R8).

Spec: ``project-docs/specs/ai_studio.md`` §14 Group R3, row R3-A2 and choice 3.
Code: ``gateway/routes/studio/screen_writes.py`` over
``gateway/studio/objects_store.apply_writes``. The hermetic half is
``test_studio_screen_writes.py``.

The real route runs on a phase-4 promoted scratch database, as the
non-privileged app role, so FORCE RLS binds. Each call binds its org as the
auth layer does. The packages, objects and records come from the world of
``test_studio_action_door_r8.py`` (org A and org B), and the install viewer
comes from the world of ``test_studio_package_viewer_r8.py`` (J2a).

Run (one R8 suite at a time, because the ``promoted`` fixture drops
``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_screen_writes_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Acceptance (R3-A2).**

a. A batch of 20 updates commits 20 records and 20 ``app_audit`` rows with
   ``surface: screen``, in the bound org.
b. A batch with one op on a record of org B writes NOTHING. The answer is
   404 with the index of that op, and no audit row says ``ran``.
c. A batch with one undeclared op writes NOTHING, and the answer is 403
   ``not_declared`` with its index.
d. 51 ops are 422 ``too_many_writes``, and nothing is written.
e. An install viewer (J2a) gets 403 ``read_only``, and nothing is written.
f. With ``STUDIO_SCREEN_SDK_ORGS`` off, the route is 404 and writes nothing.
   With no proof of the BFF, the route is 403 and writes nothing.
g. A create, an update and a remove in one batch commit together.

**The mutations (R7).** See the hermetic half. W1 (no 50 cap) turns d red.
W2 (one ``apply_writes`` for each op) turns b red. W4 (no flag check) turns f
red. W3 (a viewer let through) leaves e green, because ``_second_check``
refuses a package that is not a ``Package`` as a third line.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import direct_proof
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from fastapi import HTTPException
from gateway.routes.studio import invoke, screen_writes
from gateway.studio import objects_store
from sqlalchemy import text

from tests.unit import test_studio_package_viewer_r8 as j2a
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_action_door_r8 import (  # noqa: F401
    _DATA,
    _VIEWER,
    ANA,
    _audits,
    _record_count,
    _record_row,
    _Request,
    _run,
    _user,
    world,
)

pytestmark = _DB_GATE

DIRECT_KEY = "r8-screen-writes-key-" + "k" * 30

j2a_world = j2a.world


def _path(pid: str) -> str:
    return f"/studio/apps/{pid}/screen/writes"


async def _write(org: str, email: str, pid: str, ops: Any, *, signed: bool = True,
                 user: Any = None) -> tuple[int, Any]:
    """The real route, with a request that carries the proof of the BFF for
    *email* on the path of the route."""
    headers = {direct_proof.HEADER: direct_proof.sign(DIRECT_KEY, email, "POST", _path(pid))
               } if signed else {}
    request = _Request({"ops": ops}, headers=headers, path=_path(pid))
    token = bind_tenant(org)
    try:
        got = await screen_writes.screen_writes(pid, request=request,
                                                user=user or _user(org, email))
        return 200, got
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


@pytest.fixture
def sworld(world, monkeypatch):  # noqa: F811
    """The world of the door, with the screen SDK on, a direct key and 20 more
    records of the object ``visit`` of Ana's package in org A."""
    w = world
    monkeypatch.setattr(get_settings(), "studio_direct_key", DIRECT_KEY)
    monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", "*")
    invoke._IN_FLIGHT.clear()

    async def seed() -> list[str]:
        ids = []
        async with tenant_session(w.a) as db:
            for i in range(20):
                rec = await objects_store.create_record(
                    db, ANA, w.obj, {**_DATA, "site": f"Site {i}"}, package_id=w.pkg,
                    viewer=_VIEWER)
                assert rec is not None
                ids.append(rec.id)
        return ids

    w.recs = _run(w, seed)
    yield w
    invoke._IN_FLIGHT.clear()


def _data(w: Any, rid: str) -> dict[str, Any]:
    row = _record_row(w, rid)
    assert row is not None
    return row[0] if isinstance(row[0], dict) else json.loads(row[0])


def _updates(ids: list[str], note: str = "Approved") -> list[dict[str, Any]]:
    return [{"action": "change", "id": rid, "data": {"notes": note}} for rid in ids]


def test_r8_a_batch_of_20_commits_20_records_and_20_screen_audit_rows(sworld) -> None:
    """The demo of R3-A2: an approvals screen updates 20 rows in one batch, with no card."""
    w = sworld
    status, got = _run(w, lambda: _write(w.a, ANA, w.pkg, _updates(w.recs)))
    assert status == 200, got
    assert got == {"writes": [{"object": "visit", "op": "update", "id": rid} for rid in w.recs]}
    assert all(_data(w, rid)["notes"] == "Approved" for rid in w.recs)
    rows = _audits(w, w.pkg)
    assert len(rows) == 20
    assert {(r[0], r[1], r[2]) for r in rows} == {(w.a, ANA, "action")}
    assert [r[3]["record_id"] for r in rows] == w.recs
    assert [r[3]["index"] for r in rows] == list(range(20))
    assert {(r[3]["surface"], r[3]["outcome"], r[3]["writes"], r[3]["action"], r[3]["class"])
            for r in rows} == {("screen", "ran", 20, "change", "B")}
    assert "Approved" not in json.dumps([r[3] for r in rows])


def test_r8_a_record_of_org_b_in_a_batch_writes_nothing(sworld) -> None:
    w = sworld
    before = {rid: _data(w, rid) for rid in [*w.recs, w.rec_b]}
    ops = _updates(w.recs[:5]) + _updates([w.rec_b], "Taken") + _updates(w.recs[5:10])
    status, got = _run(w, lambda: _write(w.a, ANA, w.pkg, ops))
    assert status == 404, got
    assert got["index"] == 5
    assert {rid: _data(w, rid) for rid in before} == before
    rows = _audits(w, w.pkg)
    assert [r[3]["outcome"] for r in rows] == ["not_found"]
    assert rows[0][3]["index"] == 5 and rows[0][3]["surface"] == "screen"
    assert not any(r[3]["outcome"] == "ran" for r in rows)
    assert _audits(w, w.pkg_b) == []


def test_r8_an_undeclared_op_in_a_batch_writes_nothing(sworld) -> None:
    w = sworld
    before = {rid: _data(w, rid) for rid in w.recs}
    ops = [*_updates(w.recs[:3]), {"action": "nope", "id": w.recs[3], "data": {"notes": "x"}},
           *_updates(w.recs[4:])]
    status, got = _run(w, lambda: _write(w.a, ANA, w.pkg, ops))
    assert status == 403 and (got["code"], got["index"]) == ("not_declared", 3)
    assert {rid: _data(w, rid) for rid in w.recs} == before
    assert [r[3]["outcome"] for r in _audits(w, w.pkg)] == ["refused"]


def test_r8_a_read_op_in_a_batch_writes_nothing(sworld) -> None:
    w = sworld
    before = {rid: _data(w, rid) for rid in w.recs}
    ops = [*_updates(w.recs[:2]), {"action": "peek", "id": w.recs[2]}]
    status, got = _run(w, lambda: _write(w.a, ANA, w.pkg, ops))
    assert status == 403 and (got["code"], got["index"]) == ("source_not_open", 2)
    assert {rid: _data(w, rid) for rid in w.recs} == before


def test_r8_51_ops_are_refused_and_nothing_is_written(sworld) -> None:
    w = sworld
    before = {rid: _data(w, rid) for rid in w.recs}
    ops = (_updates(w.recs) * 3)[:51]
    status, got = _run(w, lambda: _write(w.a, ANA, w.pkg, ops))
    assert status == 422 and got["code"] == "too_many_writes"
    assert got["message"] == screen_writes.TOO_MANY_TEXT
    assert {rid: _data(w, rid) for rid in w.recs} == before
    assert [r[3]["reason"] for r in _audits(w, w.pkg)] == ["too_many_writes"]


def test_r8_a_create_an_update_and_a_remove_commit_together(sworld) -> None:
    w = sworld
    count = _record_count(w, w.obj)
    ops = [{"action": "add", "data": {**_DATA, "site": "New site"}},
           {"action": "change", "id": w.recs[0], "data": {"notes": "Moved"}},
           {"action": "remove", "id": w.recs[1]}]
    status, got = _run(w, lambda: _write(w.a, ANA, w.pkg, ops))
    assert status == 200, got
    made = got["writes"][0]["id"]
    assert [x["op"] for x in got["writes"]] == ["create", "update", "delete"]
    assert _data(w, made)["site"] == "New site"
    assert _data(w, w.recs[0])["notes"] == "Moved"
    assert _record_row(w, w.recs[1]) is None
    assert _record_count(w, w.obj) == count
    rows = _audits(w, w.pkg)
    assert [(r[3]["action"], r[3]["class"], r[3]["record_id"]) for r in rows] == [
        ("add", "B", made), ("change", "B", w.recs[0]), ("remove", "C", w.recs[1])]


def test_r8_the_flag_off_and_no_proof_write_nothing(sworld, monkeypatch) -> None:
    w = sworld
    before = {rid: _data(w, rid) for rid in w.recs}
    status, got = _run(w, lambda: _write(w.a, ANA, w.pkg, _updates(w.recs), signed=False))
    assert status == 403 and got["code"] == "approval_required"
    monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", w.b)
    status, got = _run(w, lambda: _write(w.a, ANA, w.pkg, _updates(w.recs)))
    assert (status, got) == (404, "Not found")
    monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", "")
    status, got = _run(w, lambda: _write(w.a, ANA, w.pkg, _updates(w.recs)))
    assert (status, got) == (404, "Not found")
    assert {rid: _data(w, rid) for rid in w.recs} == before
    assert _audits(w, w.pkg) == []


def test_r8_org_b_with_the_same_email_gets_404(sworld) -> None:
    w = sworld
    before = {rid: _data(w, rid) for rid in w.recs}
    status, _got = _run(w, lambda: _write(w.b, ANA, w.pkg, _updates(w.recs)))
    assert status == 404
    assert {rid: _data(w, rid) for rid in w.recs} == before


def test_r8_an_install_viewer_is_read_only_and_writes_nothing(j2a_world, monkeypatch) -> None:
    """J2a. Ana reads Owen's app through the group install, and each write of
    her screen is 403 ``read_only``."""
    w = j2a_world
    monkeypatch.setattr(get_settings(), "studio_direct_key", DIRECT_KEY)
    monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", "*")
    before = j2a._record_data(w, w.rec)
    ops = [{"action": "change", "id": w.rec, "data": {"site": "Moved"}},
           {"action": "add", "data": {"site": "New"}}]

    async def go() -> tuple[int, Any]:
        return await _write(w.a, j2a.ANA, w.pid, ops, user=j2a._user(w.a, j2a.ANA))

    status, got = j2a._run(w, go)
    assert status == 403 and got["code"] == "read_only"
    assert j2a._record_data(w, w.rec) == before
    assert j2a._records(w, w.pid) == 1
    with w.p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT detail FROM app_audit WHERE app_id = CAST(:p AS uuid) "
            "AND lower(user_email) = :e"), {"p": w.pid, "e": j2a.ANA_LOW}).scalars().all()
    details = [r if isinstance(r, dict) else json.loads(r) for r in rows]
    assert [(d["reason"], d["viewer"], d["surface"]) for d in details] == [
        ("read_only", True, "screen")]
    # The owner of the app writes through the same route.
    status, got = j2a._run(w, lambda: _write(w.a, j2a.OWEN, w.pid, ops[:1],
                                             user=j2a._user(w.a, j2a.OWEN)))
    assert status == 200, got
    assert uuid.UUID(got["writes"][0]["id"]) and j2a._record_data(w, w.rec) != before
