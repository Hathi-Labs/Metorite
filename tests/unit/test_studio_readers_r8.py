"""SHARE-2c-2 (task 6587): ``studio_sensitivity.readers`` equals the door, on a real database (R8).

Each round publishes a random package over the last one: other levels, grants, formulas, a
roll-up and a lookup. The door (``objects_store.query_hidden_keys``) says what a member with each
role reads, and the publish answer must name each right that is new, and no other. Mutations:
drop the inputs, the roll-up need or the ``hide`` in ``_needs`` -> red.

SHARE-2c-2c (task 6729) asks the door three more things in each round: what each role reads in the app
and in the chat (``reach``, the card of a restore), what each SET of the four roles reads that no line names
(``more_roles``, the sentence of two roles), and the levels that the store holds against the levels of the versions (``levels_over``).

``case(seed)`` also made ``tests/fixtures/studio_readers_cases.json``, which the TS twin reads. Without
the database the R8 test SKIPS, and a skip is not a pass.
"""
from __future__ import annotations

import copy
import itertools
import random
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import tenant_session
from acb_common.studio_access import SURFACES, Viewer
from acb_common.studio_manifest import validate_manifest
from acb_common.studio_query import QueryError
from acb_common.studio_sensitivity import (
    levels_over,
    rank,
    raw_chat_opened,
    raw_levels,
    raw_more_roles,
    raw_reach,
    raw_readers,
    with_levels,
)
from gateway.studio import objects_store as store
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import _DB_GATE, app_engine, promoted  # noqa: F401
from tests.unit.test_studio_row_rules_r8 import _run
from tests.unit.test_studio_sensitivity_r8 import AS_OWNER, OWNER, _sync, w  # noqa: F401

pytestmark = _DB_GATE
ROLES = ("hr", "boss", "lead", "clerk")
#: Each set of roles that a member can hold.
SETS = [c for n in range(len(ROLES) + 1) for c in itertools.combinations(ROLES, n)]


def _f(key: str, level: str | None, kind: str = "number", **more: Any) -> dict[str, Any]:
    return {"key": key, "type": kind, **({"sensitivity": level} if level else {}), **more}


def _sum(target: str, *keys: str) -> dict[str, Any]:
    return {"name": f"f_{target}", "kind": "formula", "target": target, "rounding": "half_up",
            "expr": {"fn": "add", "args": [{"ref": k} for k in keys]}}


def step(rng: random.Random, objects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """*objects* after ONE small change: a grant gets or loses a right, a role goes, or a formula reads one
    input less or more. A whole new manifest changes too much to find the case where one role hides another."""
    out = copy.deepcopy(objects)
    grants = [(o, g) for o in out for g in o.get("access", ())]
    formulas = [(o, r) for o in out for r in o.get("rules", ()) if r["kind"] == "formula"]
    if formulas and (not grants or rng.random() < 0.35):
        obj, rule = rng.choice(formulas)
        args = rule["expr"]["args"]
        if len(args) > 2:
            args.pop(rng.randrange(len(args)))
        elif spare := [k for k in ("cost", "price", "plus") if obj["name"] == "stock" and {"ref": k} not in args]:
            args.append({"ref": rng.choice(spare)})
    elif grants:
        obj, grant = rng.choice(grants)
        if rng.random() < 0.1 and len(obj["access"]) > 1:
            obj["access"].remove(grant)
        else:
            keys = [f["key"] for f in obj["fields"] if f["type"] == "number"]
            key, part = rng.choice(keys), "reveal" if rng.random() < 0.8 else "hide"
            grant[part] = [k for k in grant[part] if k != key] if key in grant[part] else [*grant[part], key]
    return out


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
            "reveal": some(keys, 0.6), "hide": some(keys, 0.1)}
            for r in some(ROLES, 0.7) or ["hr"]]}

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
            _sum("total", "cost", "plus", *(["price"] if rng.random() < 0.5 else [])), _sum("more", "total", "price")) if rng.random() < 0.85]}
    out = [{**part, **access(("a", "b", "sum"))}, {**rate, **access(("price",))},
           {**stock, **access(("cost", "price", "plus", "total", "more"))}]
    for f in (f for o in out if "access" not in o for f in o["fields"]):
        if f.get("sensitivity") == "restricted":
            f["sensitivity"] = "personal"  # an open object holds no restricted field
    return out


def new_for_a_set(before: dict[Any, set[str]], after: dict[Any, set[str]], stored: dict[str, dict[str, str]],
                  chat: bool = False) -> set[tuple[str, str]]:
    """The sensitive fields that some set of roles reads at the door now and not before, when no role of the
    set, and no member with no role, got the right alone. So no other line of the card names it. With *chat*, the
    AI chat of a set that read the field in the app before."""
    out, surface = set(), "chat" if chat else "app"
    for obj, levels in stored.items():
        for key in (k for k, level in levels.items() if level != "normal"):
            def got(roles: tuple[str, ...], obj: str = obj, key: str = key) -> bool:
                return key in after[obj, roles, surface] and key not in before.get((obj, roles, surface), ())
            if any(got(s) and (not chat or key in before.get((obj, s, "app"), ())) and not got(()) and not any(got((r,)) for r in s) for s in SETS):
                out.add((obj, key))
    return out


def test_r8_the_readers_of_random_publishes_equal_the_door(w) -> None:  # noqa: F811
    rng, went, opened, computed = random.Random(6587), 0, 0, 0

    def door(stored: dict[str, dict[str, str]]) -> dict[tuple[str, tuple[str, ...], str], set[str]]:
        """What the door shows of a record that names the viewer, by object, roles and surface."""
        async def go() -> Any:
            out = {}
            async with tenant_session(w.a) as db:
                for obj in await store.list_objects(db, w.pkg[w.a]):
                    stored[obj.name] = {f.key: f.level for f in obj.fields}
                    for roles in SETS:
                        for surface in ("app", "chat"):
                            who = Viewer("ana@readers.test", frozenset(roles), surface=surface)
                            view = await store._view(db, obj.id, w.pkg[w.a], who)
                            hidden = view.hidden({"who": who.email}) if view.scope.reads else set(stored[obj.name])
                            out[obj.name, roles, surface] = set(stored[obj.name]) - hidden
            return out
        return _run(w.p, go)

    history: list[dict[str, Any]] = []
    more, hidden_by_one, exact = 0, 0, 0
    chat_alone, chat_sets = 0, 0
    chat_rights: set[tuple[str, str, str]] = set()
    before: dict[Any, set[str]] = {}
    rights: set[tuple[str, str, str]] = set()
    old: Any = None
    objects: list[dict[str, Any]] = []
    for n in range(180):
        if n % 9 == 0:
            history, before, rights, old = [], {}, set(), None
            chat_rights = set()
            # A stored level stays, so the levels only go up. A new app gives more shapes.
            with w.p.admin_engine.begin() as c:
                c.execute(text("DELETE FROM studio_objects WHERE package_id = CAST(:p AS uuid)"), {"p": w.pkg[w.a]})
        was = objects
        objects = case(rng) if old is None or rng.random() < 0.2 else step(rng, objects)
        try:
            synced = _sync(w, *objects)
            said = set(synced.revealed)
        except store.ObjectsOutOfSync:
            objects = was if old is not None else objects
            continue
        stored: dict[str, dict[str, str]] = {}
        shows = door(stored)
        doc = with_levels({"objects": objects}, stored)
        assert raw_levels(doc) == stored
        after = {(o, r, k) for o, levels in stored.items() for r in ("*", *ROLES) for k in levels
                 if levels[k] != "normal" and k in shows[o, () if r == "*" else (r,), "app"]
                 and (r == "*" or k not in shows[o, (), "app"])}
        assert set(raw_readers(doc)) == after, (n, objects)
        # The card of a restore: each role that has a row reads what the door shows.
        for name, by_role in raw_reach(doc).items():
            is_open = next(o for o in objects if o["name"] == name).get("access") is None
            for role in ("", *ROLES):
                key = (name, (role,) if role else ())
                app, chat = (shows[*key, s] for s in ("app", "chat"))
                row = by_role.get(role, by_role.get("", {}) if is_open else {})
                assert row == {k: 2 if k in chat else 1 for k in app}, (n, name, role, objects)
        # The sentence of two roles, against each set of the roles at the door. Never false, and never absent.
        found = new_for_a_set(before, shows, stored)
        assert raw_more_roles(old, doc) == found, (n, objects)
        assert raw_more_roles(doc, doc) == set()
        more += len(found)
        hidden_by_one += sum(any(k in shows[o, (r,), "app"] for r in ROLES) for o, k in found)
        # The levels of the versions. No object holds a record here, so the store can be lower after a
        # dropped rule, and never higher.
        history.append({"objects": objects})
        told = levels_over(history)
        assert all(rank(told[o][k]) >= rank(level) for o, own in stored.items() for k, level in own.items())
        exact += told == stored
        new = {(o, r, k) for o, r, k in after - rights if (o, "*", k) not in rights}
        assert said == new, (n, objects)
        # Task 6886. The right of the AI chat alone, against the door: a line for each one, and no other line.
        in_chat = {(o, r, k) for o, levels in stored.items() for r in ("*", *ROLES) for k in levels
                   if levels[k] != "normal" and k in shows[o, () if r == "*" else (r,), "chat"]}
        assert not any(r == "*" for _, r, _ in in_chat)  # an open object gives the chat no sensitive value
        alone = {(o, r, k) for o, r, k in in_chat - chat_rights if (o, r, k) not in new and (o, "*", k) not in new}
        alone |= {(o, "+", k) for o, k in new_for_a_set(before, shows, stored, chat=True)}
        assert set(raw_chat_opened(old, doc)) == alone, (n, objects)
        if old is not None:
            assert set(synced.chat_readers) == alone, (n, objects)
        chat_rights = in_chat
        chat_alone += sum(r != "+" for _, r, _ in alone)
        chat_sets += sum(r == "+" for _, r, _ in alone)
        went, opened, before, rights, old = went + 1, opened + len(new), shows, after, doc
        computed += sum(k in ("sum", "cost", "total", "more", "price") for _, _, k in new)
    # The rounds test something. *hidden_by_one*: another role reads the field alone, and two others get it now.
    assert went > 120 and opened > 150 and computed > 80, (went, opened, computed)
    assert more > 40 and hidden_by_one > 5 and exact > went * 0.6, (more, hidden_by_one, exact, went)
    assert chat_alone > 10 and chat_sets > 0, (chat_alone, chat_sets)


def test_r8_a_separate_object_keeps_the_open_list_open_and_closes_the_salary(w) -> None:  # noqa: F811
    """SHARE-2c-2c, round 2. The way that ``studio_sensitive_rules`` recommends for an open list: a person with
    no role still reads the list, only the named role reads the salary, and a link says whose it is. The other
    way takes the whole list from that person. Mutation: give ``staff`` the ``access`` in the first way -> red."""
    staff = {"name": "staff", "label": "Staff", "fields": [
        _f("name", None, "text", required=True), _f("team", None, "text")]}
    pay = {"name": "staff_pay", "label": "Staff pay", "fields": [
        _f("person", None, "relation", to="staff", required=True, hot=True), _f("salary", "restricted")],
        # A person has one pay record, as the words say.
        "rules": [{"name": "one_pay", "kind": "unique", "fields": ["person"]}],
        "access": [{"role": "hr", "read": "all", "write": "all", "reveal": ["salary"]}]}
    doc = {"studio": 1, "id": "staff", "name": "Staff", "purpose": "Keep the staff list.", "roles": ["hr", "boss"],
           "objects": [staff, pay]}
    assert validate_manifest(doc) == []

    def reads(name: str, *roles: str) -> set[str]:
        async def go() -> Any:
            async with tenant_session(w.a) as db:
                obj = await store.get_object_by_name(db, name, package_id=w.pkg[w.a])
                view = await store._view(db, obj.id, w.pkg[w.a], Viewer("ana@readers.test", frozenset(roles), surface="app"))
                return {f.key for f in obj.fields} - view.hidden({}) if view.scope.reads else set()
        return _run(w.p, go)

    _sync(w, staff)
    assert _sync(w, staff, pay).revealed == (("staff_pay", "hr", "salary"),)
    assert reads("staff") == {"name", "team"} and reads("staff_pay") == reads("staff_pay", "boss") == set()
    assert reads("staff_pay", "hr") == {"person", "salary"}

    async def pay_twice() -> None:
        async with tenant_session(w.a) as db:
            async def add(name: str, /, **data: Any) -> str:
                obj = await store.get_object_by_name(db, name, package_id=w.pkg[w.a])
                [made] = await store.apply_writes(db, OWNER, package_id=w.pkg[w.a], viewer=AS_OWNER, writes=[
                    store.Write("create", obj.id, data=data)])
                return made.id
            ana = await add("staff", name="Ana")
            await add("staff_pay", person={"id": ana}, salary=1)
            with pytest.raises(store.BatchError, match="one_pay"):
                await add("staff_pay", person={"id": ana}, salary=2)
    _run(w.p, pay_twice)
    _sync(w, {**staff, "access": [{"role": "hr", "read": "all"}]}, pay)
    assert reads("staff") == set() and reads("staff", "hr") == {"name", "team"}


def test_r8_a_separate_object_hides_no_value_that_the_open_list_already_holds(w) -> None:  # noqa: F811
    """SHARE-2c-2c, round 3. ``staff.salary`` is normal and holds a value. A new ``staff_pay`` leaves it open, and
    a publish cannot drop it. The close hides it on each surface, in the record, the list, a filter and the
    history. Mutation: keep ``salary`` normal in ``closed`` -> red."""
    secret = 918273645
    pay_was = _f("salary", None, hot=True)
    staff = {"name": "staff", "fields": [_f("name", None, "text", required=True), pay_was]}
    pay = {"name": "staff_pay", "fields": [
        _f("person", None, "relation", to="staff", required=True, hot=True), _f("salary", "restricted")],
        "rules": [{"name": "one_pay", "kind": "unique", "fields": ["person"]}],
        "access": [{"role": "hr", "read": "all", "write": "all", "reveal": ["salary"]}]}
    closed = {"name": "staff", "fields": [staff["fields"][0], _f("salary", "restricted")],
              "access": [{"role": "hr", "read": "all", "reveal": ["salary"]}, {"role": "lead", "read": "all"}]}
    pid = w.pkg[w.a]
    ids: dict[str, str] = {}

    def at(act: Any) -> Any:
        async def go() -> Any:
            async with tenant_session(w.a) as db:
                return await act(db)
        return _run(w.p, go)

    async def fill(db: Any) -> None:
        ids["o"] = (await store.get_object_by_name(db, "staff", package_id=pid)).id
        [made] = await store.apply_writes(db, OWNER, package_id=pid, viewer=AS_OWNER, writes=[
            store.Write("create", ids["o"], data={"name": "Ana", "salary": secret})])
        ids["r"] = made.id

    def answers(surface: str, *roles: str) -> dict[str, str]:
        who = Viewer("ana@readers.test", frozenset(roles), surface=surface)

        async def go(db: Any) -> dict[str, str]:
            read = {"package_id": pid, "viewer": who}
            out = {"get": repr(await store.get_record(db, ids["o"], ids["r"], **read)),
                   "list": repr(await store.query_records(db, object_id=ids["o"], **read)),
                   "history": repr(await store.list_record_changes(db, ids["o"], ids["r"], **read))}
            try:
                out["filter"] = repr(await store.query_records(db, object_id=ids["o"], filter=[
                    {"field": "salary", "op": "eq", "value": secret}], **read))
            except (store.ObjectStoreError, QueryError) as exc:
                out["filter"] = repr(exc)
            return out
        return at(go)

    _sync(w, staff)
    at(fill)
    _sync(w, staff, pay)
    # The new object hides nothing of the old field, and a publish cannot take the field away.
    for surface in SURFACES:
        assert all(str(secret) in said for said in answers(surface).values()), surface
    with pytest.raises(store.ObjectsOutOfSync):
        _sync(w, {**staff, "fields": staff["fields"][:1]}, pay)
    _sync(w, closed, pay)
    for surface in SURFACES:
        assert not [k for k, said in answers(surface).items() if str(secret) in said or "Ana" in said], surface
        # A role that reads the list and has no `reveal` gets the name and not the salary.
        lead = answers(surface, "lead")
        assert "Ana" in lead["get"] and not [k for k, said in lead.items() if str(secret) in said], surface
        hr = answers(surface, "hr")
        assert (str(secret) in hr["get"]) is (str(secret) in hr["history"]) is (surface == "app"), surface
    with w.p.admin_engine.connect() as c:
        left = c.execute(text("SELECT count(*) FROM studio_record_hot WHERE object_id = CAST(:o AS uuid) "
                              "AND field_key = 'salary'"), {"o": ids["o"]}).scalar_one()
    assert left == 0
