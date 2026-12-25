"""WS-STU SHARE-3a-3: ``can_save`` and ``can_delete`` of the card are what the real door does (R8).

Spec: ``project-docs/specs/ai_studio_rows/SHARE-3a-3.md`` (task 6701). Code:
``gateway/package_host/share_check.py``.

Each turn publishes a random app with a random role map on the private install
and on the team install. The owner checks, shares with Ana, and Ana creates,
updates and deletes through the real door. The same runs for the unshare. The test copies no
rule: it only calls the door.

Mutations: ``DELETES`` with the verb ``update``, or ``can_delete`` as
``can_save``. Each one makes the test red.

Without the database every test here SKIPS. A skip is not a pass::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:<port>/<private db>
    uv run pytest tests/unit/test_studio_share_can_save_r8.py -v -rs
"""

from __future__ import annotations

import random
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import bind_tenant, release_tenant
from acb_common.studio_access import EDITOR
from fastapi import HTTPException
from gateway.routes.studio import packages

from tests.unit import test_studio_package_viewer_r8 as vr
from tests.unit.test_studio_package_viewer_r8 import (  # noqa: F401
    _DB_GATE,
    cworld,
    promoted,
    world,
)

pytestmark = _DB_GATE

#: The objects that must stand in one app, because they name each other.
_SETS = (("note",), ("slip",), ("log",), ("ledger",), ("books",), ("site_total", "part"),
         ("ticket",), ("own",), ("job",), ("quote",), ("crate", "bin", "shelf"))
_ROLES = ("clerk", "reader", "worker", "chief", "carder", EDITOR)
#: The apps where the roles alone say yes, and the door saves nothing.
_FIXED = (
    ({"ledger": ("list", "create", "update")}, [EDITOR], False),
    ({"note": ("list", "get", "delete")}, [EDITOR], False),
    ({"log": ("list", "update")}, [EDITOR], False),
    ({"log": ("list", "create")}, [EDITOR], True),
    ({"note": ("update",)}, [EDITOR], True),
    ({"ticket": ("create",)}, ["clerk"], False),
)


def _app(verbs: dict[str, tuple[str, ...]], *, core: bool = False) -> dict[str, Any]:
    """The app of the ``can`` cases with the objects and the actions of *verbs*."""
    doc = vr._can_manifest(vr._mid(), core=core)
    doc["objects"] = [o for o in doc["objects"] if o["name"] in verbs]
    logic = [a for a in doc["actions"] if "object:" not in a["uses"]
             and (core or a["uses"].startswith("logic:"))]
    doc["actions"] = [*logic, *({"id": f"{o}_{v}", "uses": f"object:{o}.{v}"}
                                for o, found in verbs.items() for v in found)]
    return doc


async def _route(w: Any, route: str, pid: str, payload: Any = None, **more: Any) -> Any:
    kwargs = {"package_id": pid, "user": vr._user(w.a, vr.OWEN, vr.PUBLISHER), **more}
    if payload is not None:
        kwargs["request"] = vr._Request(payload)
    token = bind_tenant(w.a)
    try:
        return await getattr(packages, route)(**kwargs)
    except HTTPException as exc:
        raise AssertionError((route, exc.status_code, exc.detail)) from exc
    finally:
        release_tenant(token)


async def _saves(w: Any, pid: str, verbs: dict[str, tuple[str, ...]]) -> bool:
    """True when the real door takes one create or one update of Ana."""
    for name in verbs:
        rid = await vr._seed(w, pid, name)
        tries = [("update", {"id": rid, "data": {"text": "y"}}),
                 *(("create", b) for b in vr._creates(name, {"text": "x"}))]
        for verb, body in tries:
            if (await vr._write_door(w.a, vr.ANA, pid, f"{name}_{verb}", body))[0] == 200:
                return True
    return False


async def _deletes(w: Any, pid: str, verbs: dict[str, tuple[str, ...]]) -> bool:
    """True when the real door takes one delete of Ana."""
    for name in verbs:
        rid = await vr._seed(w, pid, name)
        if (await vr._write_door(w.a, vr.ANA, pid, f"{name}_delete", {"id": rid}))[0] == 200:
            return True
    return False


def _turns() -> list[tuple[dict[str, tuple[str, ...]], list[str], list[str] | None, bool]]:
    """The objects with their verbs, the roles by the share, the roles by the team
    or None for no team install, and if the app reads CRM records."""
    rng = random.Random(6701)
    out: list[Any] = [(v, roles, None, False) for v, roles, _want in _FIXED]
    out.append(({"note": ("create",)}, [EDITOR], None, True))
    out.append(({"note": ("create",)}, [], [EDITOR], False))
    for _ in range(24):
        verbs = {name: tuple(rng.sample(vr._VERBS, rng.randint(1, 5)))
                 for some in rng.sample(_SETS, rng.randint(1, 2)) for name in some}
        roles = [rng.sample(_ROLES, rng.randint(0, 2)) for _i in range(2)]
        out.append((verbs, roles[0], roles[1] if rng.random() < 0.5 else None,
                    rng.random() < 0.1))
    return out


def test_r8_can_save_and_can_delete_are_what_the_door_does(cworld) -> None:  # noqa: F811
    w = cworld
    seen: set[tuple[str, bool, bool]] = set()

    async def turn(verbs: Any, private: list[str], team: list[str] | None, core: bool) -> bool:
        status, got = await vr._call("create_package", w.a, vr.OWEN, payload=_app(verbs, core=core))
        assert status == 200, got
        pid = str(got["package"]["id"])
        status, got = await vr._call("publish", w.a, vr.OWEN, pid, payload={})
        assert status == 200, got
        for scope, roles in (("private", private), (vr.OPS, team)):
            if roles is None:
                continue
            if scope != "private":
                status, got = await vr._call(
                    "install_package", w.a, vr.OWEN, pid, payload={"scope": scope},
                    grants=vr.PUBLISHER)
                assert status == 201, got
            # A map names only the roles that the version declares, and ``+editor``.
            await _route(w, "set_install_roles", pid, {
                "scope": scope, "role_map": {r: [vr.ANA_LOW] for r in roles}})
        out = []
        for act in ("share", "unshare"):
            card = await _route(w, "check_share", pid, {"people": [vr.ANA], "act": act})
            if act == "share":
                await _route(w, "share_package", pid, {
                    "people": [vr.ANA_LOW], "version": card["version"],
                    "share_hash": card["share_hash"]})
            else:
                await _route(w, "unshare_package", pid, email=vr.ANA)
            [person] = card["people"]
            said, real = person["can_save"], await _saves(w, pid, verbs)
            assert said is real, (act, verbs, private, team, core)
            assert person["can_delete"] is await _deletes(w, pid, verbs), (
                act, verbs, private, team, core)
            seen.add((act, said, person["can_delete"]))
            out.append(said)
        return out[0]

    async def go() -> list[bool]:
        return [await turn(*one) for one in _turns()]

    got = vr._run(w, go)
    assert got[:len(_FIXED)] == [want for *_x, want in _FIXED]
    assert got[len(_FIXED):len(_FIXED) + 2] == [False, True]
    # Each right stands alone: one says yes while the other says no, in both ways.
    assert {(s, d) for a, s, d in seen if a == "share"} == {
        (s, d) for s in (True, False) for d in (True, False)}
    assert {(a, d) for a, _s, d in seen} == {
        (a, d) for a in ("share", "unshare") for d in (True, False)}
