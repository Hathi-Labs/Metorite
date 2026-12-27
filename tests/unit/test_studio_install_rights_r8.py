"""WS-STU SHARE-1g-1: ``can`` of each role is what the real action door does (R8).

Spec: ``project-docs/specs/ai_studio_rows/SHARE-1g-1.md`` (task 6601). Code:
``package_host/role_facts.py``. The other cases of the slice are in
``test_studio_install_roles_r8.py``.

The world is the one of ``test_studio_package_viewer_r8.py``: Owen installs an app for
the team ``ops``, and Ana is in it. Ana holds one role at a time and calls the real
door. The test copies no rule.

Without the database every test here SKIPS. A skip is not a pass::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:<port>/<private db>
    uv run pytest tests/unit/test_studio_install_rights_r8.py -v -rs
"""

from __future__ import annotations

import json
import random
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.studio_access import EDITOR

from tests.unit import test_studio_package_viewer_r8 as vr
from tests.unit.test_studio_install_roles_r8 import _get, _put
from tests.unit.test_studio_package_viewer_r8 import (  # noqa: F401
    _DB_GATE,
    app_engine,
    cworld,
    promoted,
    world,
)
from tests.unit.test_studio_share_can_save_r8 import _SETS, _app

pytestmark = _DB_GATE


async def _new_app(doc: dict[str, Any], w: Any) -> str:
    status, got = await vr._call("create_package", w.a, vr.OWEN, payload=doc)
    assert status == 200, got
    pid = str(got["package"]["id"])
    status, got = await vr._call("publish", w.a, vr.OWEN, pid, payload={})
    assert status == 200, got
    status, got = await vr._call("install_package", w.a, vr.OWEN, pid,
                                 payload={"scope": vr.OPS}, grants=vr.PUBLISHER)
    assert status == 201, got
    return pid


def _wheres(doc: dict[str, Any], role: str) -> dict[str, str | None]:
    """The person field of the row rule of *role*, from the manifest alone."""
    out: dict[str, str | None] = {}
    for o in doc["objects"]:
        reads = [g["read"] for g in o.get("access", []) if g["role"] == role]
        out[o["name"]] = (reads[0]["where"].split("=")[0].strip()
                          if reads and isinstance(reads[0], dict) else None)
    return out


def test_r8_can_of_each_role_is_what_the_door_does(cworld) -> None:  # noqa: F811
    """Random apps. Ana holds one role at a time, and she calls the real door for each
    verb of each object. The kinds are the ones of ``_can_manifest``: a row rule, a
    hidden key, an append-only object, a logic writer, roll-ups and formulas."""
    w = cworld
    rng = random.Random(6601)
    turns = [(({"slip": vr._VERBS, "log": vr._VERBS}), False),
             (({"slip": vr._VERBS, "note": vr._VERBS}), True)]
    for _ in range(5):
        verbs = {n: tuple(rng.sample(vr._VERBS, rng.randint(1, 5)))
                 for some in rng.sample(_SETS, 2) for n in some}
        turns.append((verbs, rng.random() < 0.2))
    seen: set[tuple[str, bool]] = set()

    async def turn(verbs: Any, core: bool) -> None:
        doc = _app(verbs, core=core)
        pid = await _new_app(doc, w)
        said = await _get(w, pid, vr.OPS, email=vr.OWEN)
        assert said["roles"] == [*doc["roles"], EDITOR] and set(said["can"]) == set(said["roles"])
        assert said["core"] is core and said["changed"] == [] and said["gone"] == []
        for role, can in said["can"].items():
            await vr._map(w, pid, {role: [vr.ANA]})
            assert {n: one.pop("where") for n, one in can.items()} == _wheres(doc, role)
            # The same answer as the one that Ana reads, and the door agrees.
            assert can == await vr._can(w, pid)
            for name in verbs:
                door = [v for v in await vr._verbs_of_the_door(w, pid, vr.ANA, name)
                        if v in verbs[name]]
                assert can[name]["verbs"] == door, (role, name, verbs, core)
                seen.update((v, core) for v in door)
            if "slip" in verbs and set(verbs["slip"]) >= {"create", "update"} \
                    and {"create", "update"} & set(can["slip"]["verbs"]):
                assert can["slip"]["closed"] == await vr._closed_of_the_door(w, pid, vr.ANA)
                seen.add(("closed", core))

    async def go() -> None:
        for one in turns:
            await turn(*one)

    vr._run(w, go)
    # The world is not empty: each verb ran, and an app that reads CRM records writes none.
    assert {v for v, core in seen if not core} == {*vr._VERBS, "closed"}
    assert {v for v, core in seen if core} == {"list", "get"}


def test_r8_a_role_with_a_where_and_a_hidden_field_reads_as_the_door(cworld) -> None:  # noqa: F811
    """The rows that the ``where`` role reads name Ana in that field. The door hides the
    keys of ``unread`` and refuses a write of a key of ``closed``."""
    w = cworld

    async def go() -> Any:
        pid = await _new_app(_app({"slip": vr._VERBS}), w)
        for who in (vr.ANA_LOW, vr.BEN):
            await vr._own(w, pid, "slip", {"text": "a", "who": who, "boss": vr.BEN, "salary": 7})
        can = (await _get(w, pid, vr.OPS, email=vr.OWEN))["can"]
        rows = {}
        for role in ("worker", "clerk"):
            await vr._map(w, pid, {role: [vr.ANA]})
            status, got = await vr._write_door(w.a, vr.ANA, pid, "slip_list", {})
            assert status == 200, got
            rows[role] = [r["data"] for r in got["records"]]
        status, _no = await vr._write_door(w.a, vr.ANA, pid, "slip_create", {"data": {"salary": 9}})
        return can, rows, status

    can, rows, status = vr._run(w, go)
    assert (can["worker"]["slip"]["where"], can["clerk"]["slip"]["where"]) == ("who", None)
    assert [r["who"] for r in rows["worker"]] == [vr.ANA_LOW] and len(rows["clerk"]) == 2
    assert "salary" in can["clerk"]["slip"]["unread"] and "salary" in can["clerk"]["slip"]["closed"]
    assert all(r.get("salary") is None for r in rows["clerk"]) and status in (403, 422)
    assert rows["worker"][0]["salary"] == 7 and "salary" not in can["worker"]["slip"]["unread"]


def test_r8_an_older_install_says_its_own_roles_and_the_changed_object(cworld) -> None:  # noqa: F811
    """Version 2 changes the roles of ``slip``, adds an object and drops ``worker``. The
    team stays on version 1. The door answers ``app_changed`` there, so no role opens
    ``slip``. After the upgrade, ``worker`` is in ``gone`` and the save leaves it out."""
    w = cworld

    async def go() -> Any:
        doc = _app({"slip": vr._VERBS, "note": vr._VERBS})
        pid = await _new_app(doc, w)
        assert (await _put(w, pid, {"worker": [vr.ANA], "clerk": [vr.ANA, vr.BEN]}, vr.OPS,
                           email=vr.OWEN))[0] == 200
        newer = json.loads(json.dumps(doc))
        [slip] = [o for o in newer["objects"] if o["name"] == "slip"]
        slip["access"] = [g for g in slip["access"] if g["role"] != "worker"]
        newer["roles"] = [r for r in newer["roles"] if r != "worker"]
        newer["objects"].append({"name": "extra", "fields": [{"key": "text", "type": "text"}]})
        status, got = await vr._call("save_draft", w.a, vr.OWEN, pid, payload=newer)
        assert status == 200, got
        status, got = await vr._call("publish", w.a, vr.OWEN, pid, payload={})
        assert status == 200, got
        old = await _get(w, pid, vr.OPS, email=vr.OWEN)
        door = await vr._write_door(w.a, vr.ANA, pid, "slip_list", {})
        status, got = await vr._call("install_package", w.a, vr.OWEN, pid,
                                     payload={"scope": vr.OPS}, grants=vr.PUBLISHER)
        assert status == 200, got
        new = await _get(w, pid, vr.OPS, email=vr.OWEN)
        kept = await _put(w, pid, new["role_map"], vr.OPS, email=vr.OWEN, based_on=new["map_hash"])
        left = {r: s for r, s in new["role_map"].items() if r not in new["gone"]}
        return old, door, new, kept, await _put(
            w, pid, left, vr.OPS, email=vr.OWEN, based_on=new["map_hash"]), await vr._write_door(
                w.a, vr.ANA, pid, "slip_list", {})

    old, door, new, kept, saved, after = vr._run(w, go)
    assert (old["version"], old["changed"], old["gone"]) == (1, ["slip"], [])
    assert door[0] == 409 and door[1]["code"] == "app_changed", door
    for role in old["roles"]:
        assert old["can"][role]["slip"]["verbs"] == [] and "extra" not in old["can"][role]
    assert old["can"][EDITOR]["note"]["verbs"] == ["list", "get", "create", "update", "delete"]
    assert (new["version"], new["changed"], new["gone"]) == (2, [], ["worker"])
    assert "worker" not in new["can"] and "extra" in new["can"]["clerk"]
    assert new["map_hash"] != old["map_hash"] and "worker" in new["role_map"]
    assert kept[0] == 422 and kept[1]["code"] == "unknown_role"
    assert saved[0] == 200 and saved[1]["gone"] == [] and set(saved[1]["role_map"]) == {"clerk"}
    assert after[0] == 200
