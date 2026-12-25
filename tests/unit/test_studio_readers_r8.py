"""SHARE-2c-2 (task 6587): ``studio_sensitivity.readers`` equals the door, on a real database (R8).

Each round publishes a random package over the last one: other levels, grants, formulas, a
roll-up and a lookup. The door (``objects_store.query_hidden_keys``) says what a member with each
role reads, and the publish answer must name each right that is new, and no other. Mutations:
drop ``with_formulas``, ``rollup_hidden`` or the ``hide`` in ``_seen`` -> red.

SHARE-2c-2c (task 6729) asks the door three more things in each round: what each role reads in the app
and in the chat (``reach``, the card of a restore), what a member with both roles reads and no role alone
(``joined``), and the levels that the store holds against the levels of the versions (``levels_over``).

``case(seed)`` also made ``tests/fixtures/studio_readers_cases.json``, which the TS twin reads. Without
the database the R8 test SKIPS, and a skip is not a pass.
"""
from __future__ import annotations

import random
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import tenant_session
from acb_common.studio_access import Viewer
from acb_common.studio_sensitivity import (
    levels_over,
    rank,
    raw_joined,
    raw_levels,
    raw_reach,
    with_levels,
)
from gateway.studio import objects_store as store
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import _DB_GATE, app_engine, promoted  # noqa: F401
from tests.unit.test_studio_row_rules_r8 import _run
from tests.unit.test_studio_sensitivity_r8 import _sync, w  # noqa: F401

pytestmark = _DB_GATE
ROLES = ("hr", "boss")


def _f(key: str, level: str | None, kind: str = "number", **more: Any) -> dict[str, Any]:
    return {"key": key, "type": kind, **({"sensitivity": level} if level else {}), **more}


def _sum(target: str, a: str, b: str) -> dict[str, Any]:
    return {"name": f"f_{target}", "kind": "formula", "target": target, "rounding": "half_up",
            "expr": {"fn": "add", "args": [{"ref": a}, {"ref": b}]}}


def case(rng: random.Random) -> list[dict[str, Any]]:
    """The ``objects`` of one random manifest. ``part`` rolls up into ``stock``, and ``rate`` is the
    table of a lookup. Some manifests are refused, and the caller goes on."""
    def level() -> str | None:
        return rng.choice((None, None, "personal", "personal", "restricted"))

    def some(keys: tuple[str, ...], share: float) -> list[str]:
        return [k for k in keys if rng.random() < share]

    def access(keys: tuple[str, ...]) -> dict[str, Any]:
        if rng.random() < 0.3:
            return {}
        return {"access": [{
            "role": r, "read": "all" if rng.random() < 0.8 else {"where": "who = $me"},
            "reveal": some(keys, 0.7), "hide": some(keys, 0.15)}
            for r in some(ROLES, 0.85) or ["hr"]]}

    who = _f("who", None, "person", hot=True)
    part = {"name": "part", "fields": [
        # A roll-up reads a hot field, and a restricted field is never hot.
        who, _f("a", rng.choice((None, "personal")), hot=True), _f("b", rng.choice((None, "personal"))),
        _f("sum", None, hot=True),
        _f("up", None, "relation", to="stock", hot=True)], "rules": [_sum("sum", "a", "b")]}
    rate = {"name": "rate", "fields": [who, _f("sku", None, "text", hot=True), _f("price", level())]}
    stock = {"name": "stock", "fields": [
        who, _f("sku", None, "text", hot=True), _f("cost", None), _f("price", None), _f("plus", level()),
        _f("total", None), _f("more", None)], "rules": [r for r in (
            {"name": "cost", "kind": "rollup", "target": "cost", "source": "part", "via": "up", "agg": "sum",
             "field": rng.choice(("a", "sum"))},
            {"name": "find", "kind": "lookup", "target": "price", "source": "rate", "field": "price",
             "match": [{"field": "sku", "ref": "sku"}]},
            _sum("total", "cost", "plus"), _sum("more", "total", "price")) if rng.random() < 0.85]}
    out = [{**part, **access(("a", "b", "sum"))}, {**rate, **access(("price",))},
           {**stock, **access(("cost", "price", "plus", "total", "more"))}]
    for f in (f for o in out if "access" not in o for f in o["fields"]):
        if f.get("sensitivity") == "restricted":
            f["sensitivity"] = "personal"  # an open object holds no restricted field
    return out


def test_r8_the_readers_of_random_publishes_equal_the_door(w) -> None:  # noqa: F811
    rng, went, opened, computed = random.Random(6587), 0, 0, 0
    before: set[tuple[str, str, str]] = set()

    def door() -> set[tuple[str, str, str]]:
        async def go() -> Any:
            out = set()
            async with tenant_session(w.a) as db:
                for obj in await store.list_objects(db, w.pkg[w.a]):
                    levels = {f.key for f in obj.fields if f.level != "normal"}
                    for role in ("*", *ROLES):
                        who = Viewer("ana@readers.test", frozenset(() if role == "*" else (role,)), surface="app")
                        hidden = await store.query_hidden_keys(
                            db, package_id=w.pkg[w.a], object_id=obj.id, viewer=who)
                        out |= {(obj.name, role, k) for k in levels - hidden}
            return out
        got = _run(w.p, go)
        return {(o, r, k) for o, r, k in got if r == "*" or (o, "*", k) not in got}

    def on_a_record(stored: dict[str, dict[str, str]]) -> dict[tuple[str, tuple[str, ...], str], set[str]]:
        """What the door shows of a record that names the viewer, by object, roles and surface."""
        async def go() -> Any:
            out = {}
            async with tenant_session(w.a) as db:
                for obj in await store.list_objects(db, w.pkg[w.a]):
                    stored[obj.name] = {f.key: f.level for f in obj.fields}
                    for roles in ((), *((r,) for r in ROLES), ROLES):
                        for surface in ("app", "chat"):
                            who = Viewer("ana@readers.test", frozenset(roles), surface=surface)
                            view = await store._view(db, obj.id, w.pkg[w.a], who)
                            hidden = view.hidden({"who": who.email}) if view.scope.reads else set(stored[obj.name])
                            out[obj.name, roles, surface] = set(stored[obj.name]) - hidden
            return out
        return _run(w.p, go)

    history: list[dict[str, Any]] = []
    two, exact = 0, 0
    for n in range(200):
        if n % 5 == 0:
            history = []
            # A stored level stays, so the levels only go up. A new app gives more shapes.
            with w.p.admin_engine.begin() as c:
                c.execute(text("DELETE FROM studio_objects WHERE package_id = CAST(:p AS uuid)"), {"p": w.pkg[w.a]})
            before = set()
        objects = case(rng)
        try:
            said = set(_sync(w, *objects).revealed)
        except store.ObjectsOutOfSync:
            continue
        after = door()
        stored: dict[str, dict[str, str]] = {}
        door_shows = on_a_record(stored)
        doc = with_levels({"objects": objects}, stored)
        assert raw_levels(doc) == stored
        # The card of a restore: each role that has a row reads what the door shows.
        for name, by_role in raw_reach(doc).items():
            is_open = next(o for o in objects if o["name"] == name).get("access") is None
            for role in ("", *ROLES):
                key = (name, (role,) if role else ())
                app, chat = (door_shows[*key, s] for s in ("app", "chat"))
                row = by_role.get(role, by_role.get("", {}) if is_open else {})
                assert row == {k: 2 if k in chat else 1 for k in app}, (n, name, role, objects)
        # A member with both roles reads these fields, and no role alone does.
        gap = {(o, k) for o in stored for k in door_shows[o, ROLES, "app"] - set().union(
            *(door_shows[o, r, "app"] for r in ((), *((x,) for x in ROLES))))}
        assert {(o, k) for o, k, _i, _r in raw_joined(doc)} == {x for x in gap if stored[x[0]][x[1]] != "normal"}
        two += len(gap)
        # The levels of the versions. No object holds a record here, so the store can be lower after a
        # dropped rule, and never higher.
        history.append({"objects": objects})
        told = levels_over(history)
        assert all(rank(told[o][k]) >= rank(level) for o, own in stored.items() for k, level in own.items())
        exact += told == stored
        new = {(o, r, k) for o, r, k in after - before if (o, "*", k) not in before}
        assert said == new, (n, objects)
        went, opened, before = went + 1, opened + len(new), after
        computed += sum(k in ("sum", "cost", "total", "more", "price") for _, _, k in new)
    # The rounds test something.
    assert went > 80 and opened > 150 and computed > 80, (went, opened, computed)
    assert two > 5 and exact > went * 0.7, (two, exact, went)
