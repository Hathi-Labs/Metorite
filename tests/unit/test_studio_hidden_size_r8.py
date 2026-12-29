"""WS-STU SHARE-1h: a hidden long text no longer stops a member, on a real database (R8).

Row: ``project-docs/specs/ai_studio_rows/SHARE-1h.md`` (task 6780). Code:
``gateway/studio/objects_store.py`` (``_record_text``) and
``acb_common/studio_fields.py`` (``_max_value_bytes``). The pure half, with the model
over a grid of sizes, is ``test_studio_row_rules.py``.

Each save goes through the REAL door (``invoke_action``) on a phase-4 promoted scratch
database, as the app role with no BYPASSRLS. Org A and org B each hold one app, its owner
and two members. One has the role ``clerk``, which hides ``secret``. The other has the role
``guest``, which hides one key more, for the attack of two members.

A "same answer" case compares the status and the full body, for each visible length around
each edge. Only the time of the save leaves the body, because it moves with the clock.

Run (a PRIVATE ladder database, one R8 suite at a time, because the ``promoted`` fixture
drops ``<db>_h3rls``)::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:<port>/<private db>
    uv run pytest tests/unit/test_studio_hidden_size_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip is not a pass.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import direct_proof
from acb_common import get_settings
from acb_common import studio_fields as sf
from acb_common.db import tenant_session
from acb_common.studio_access import Viewer
from gateway.package_host import store as host_store
from gateway.routes.studio import invoke
from gateway.studio import objects_store as store
from gateway.studio.objects_store import Write
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_package_viewer_r8 import PUBLISHER, _call, _door, _Request

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
KEY = "share-1h-direct-key-share-1h-direct-key"
CAP = sf.MAX_RECORD_BYTES
HALF = CAP // 2

#: One field and one value for each type. A member's role hides the field.
_TYPES: dict[str, tuple[dict[str, Any], Any]] = {
    "text": ({}, "t" * 400), "longText": ({}, "l" * 20_000), "number": ({}, 123456789012345),
    "money": ({}, {"minor": 5_000_000, "currency": "INR"}), "date": ({}, "2026-12-31"),
    "datetime": ({}, "2026-12-31T23:59:59Z"), "checkbox": ({}, True),
    "select": ({"options": ["one", "two"]}, "two"),
    "multiSelect": ({"options": ["one", "two"]}, ["one", "two"]),
    "person": ({}, "zq@x.test"), "relation": ({"to": "paper"}, {"id": "p-1"}),
    "file": ({}, {"id": str(uuid.UUID(int=7))}), "url": ({}, "https://x.test/" + "u" * 1_000),
    "email": ({}, "zq@x.test"), "phone": ({}, "+911234567890"),
    "geo": ({}, {"lat": 12.97, "lng": 77.59}), "richText": ({}, "# r" * 6_000),
    "rating": ({"min": 0, "max": 100}, 100), "duration": ({}, 5_400),
    "quantity": ({"units": ["kg", "g"]}, {"value": "12.5", "unit": "kg"}), "percent": ({}, 1_500),
    "barcode": ({"format": "qr"}, "q" * 2_000), "autonumber": ({"prefix": "HID-"}, "HID-0001"),
    "coded": ({"system": "HSN"}, {"system": "HSN", "code": "9983"}),
}


def _name(kind: str) -> str:
    return "a_" + kind.lower()


_CLERK = {"role": "clerk", "read": "all", "write": "all"}


#: The object of two members. Both roles hide `_SHUT`, and only the guest hides `b`.
_DUO: list[dict[str, Any]] = [
    {"key": "b", "type": "longText"}, {"key": "a", "type": "longText"},
    {"key": "pay", "type": "number"}, {"key": "flag", "type": "checkbox"},
    {"key": "day", "type": "date"}, {"key": "pick", "type": "select", "options": ["no", "yes" * 9]}]
_SHUT = ("a", "pay", "flag", "day", "pick")
#: Three hidden choices of a vault. They take 1,002 bytes, so the digits of `total` cross a step.
_FILL = ("fill_a", "fill_b", "fill_c")
_WIDE = "\U0001f600" * 80


def _object(name: str, fields: list[dict[str, Any]], *hide: str,
            guest: tuple[str, ...] = ()) -> dict[str, Any]:
    return {"name": name, "fields": [{"key": "note", "type": "longText"}, *fields],
            "access": [{**_CLERK, "hide": list(hide)},
                       *([{**_CLERK, "role": "guest", "hide": list(guest)}] if guest else [])]}


def _manifest(mid: str) -> dict[str, Any]:
    six = [f"s{n}" for n in range(6)]
    objects = [
        *(_object(_name(k), [{"key": "secret", "type": k, **extra}], "secret")
          for k, (extra, _v) in _TYPES.items()),
        _object("tags", [{"key": "secret", "type": "text", "many": True}], "secret"),
        _object("six", [{"key": k, "type": "text"} for k in six], *six),
        {"name": "paper", "fields": [{"key": "note", "type": "text"}]},
        {**_object("folder", [{"key": "secret", "type": "longText"},
                              {"key": "total", "type": "number"}], "secret"),
         "rules": [{"name": "sum_of", "kind": "rollup", "target": "total", "source": "item",
                    "via": "folder", "agg": "sum", "field": "amount"}]},
        _object("duo", _DUO, *_SHUT, guest=(*_SHUT, "b")),
        {**_object("vault", [{"key": "secret", "type": "longText"}, {"key": "total", "type": "number"},
                             *({"key": k, "type": "select", "options": [_WIDE]} for k in _FILL)],
                   "secret", "total", *_FILL),
         "rules": [{"name": "coins", "kind": "rollup", "target": "total", "source": "coin",
                    "via": "vault", "agg": "sum", "field": "amount"}]},
        {"name": "coin", "fields": [
            {"key": "vault", "type": "relation", "to": "vault", "hot": True},
            {"key": "amount", "type": "number", "hot": True}], "access": [_CLERK]},
        {"name": "item", "fields": [
            {"key": "folder", "type": "relation", "to": "folder", "hot": True},
            {"key": "amount", "type": "number", "hot": True}], "access": [_CLERK]},
    ]
    return {"studio": 1, "id": mid, "name": "Hidden sizes", "purpose": "The SHARE-1h suite.",
            "roles": ["clerk", "guest"], "objects": objects,
            "actions": [{"id": f"{o['name']}_{v}", "uses": f"object:{o['name']}.{v}"}
                        for o in objects for v in ("create", "update", "delete")]}


def _run(w: Any, fn: Any) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)):
            return await fn()
    return asyncio.run(go())


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    """One app in org A and one in org B, each with an owner, a clerk and a guest in one group."""
    p = promoted
    patch = pytest.MonkeyPatch()
    orgs = f"{p.org_a},{p.org_b}"
    for name, value in (("studio_orgs", "*"), ("package_host_orgs", orgs),
                        ("studio_app_roles_orgs", orgs), ("studio_direct_key", KEY)):
        patch.setattr(get_settings(), name, value)

    async def _event(*_a: Any, **_kw: Any) -> None:
        return None

    patch.setattr(invoke, "emit_record_event", _event)
    w = SimpleNamespace(p=p, orgs={})
    with p.admin_engine.begin() as c:
        for side, org in (("a", p.org_a), ("b", p.org_b)):
            at = SimpleNamespace(org=org, owner=f"own{side}.{TAG}@s1h.test",
                                 clerk=f"clerk{side}.{TAG}@s1h.test",
                                 guest=f"guest{side}.{TAG}@s1h.test", group=f"s1h{side}{TAG}",
                                 slug=f"s1h{TAG}-{side}")
            gid = c.execute(text("INSERT INTO org_group (organization_id, slug, display_name) "
                                 "VALUES (:org, :s, :s) RETURNING id"),
                            {"org": org, "s": at.group}).scalar_one()
            for email in (at.owner, at.clerk, at.guest):
                uid = c.execute(text(
                    "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                    "VALUES (:e, :e, 'employee', 'active', :org) RETURNING id"),
                    {"e": email, "org": org}).scalar_one()
                c.execute(text("INSERT INTO org_group_member (group_id, user_id, organization_id) "
                               "VALUES (:g, :u, :org)"), {"g": gid, "u": uid, "org": org})
            w.orgs[side] = at

    async def setup() -> None:
        for at in w.orgs.values():
            status, got = await _call("create_package", at.org, at.owner, payload=_manifest(at.slug))
            assert status == 200, got
            at.pid = str(got["package"]["id"])
            status, got = await _call("publish", at.org, at.owner, at.pid, payload={})
            assert status == 200, got
            scope = f"group:{at.group}"
            status, got = await _call("install_package", at.org, at.owner, at.pid,
                                      payload={"scope": scope}, grants=PUBLISHER)
            assert status == 201, got
            async with tenant_session(at.org) as db:
                found = await host_store.install_at_scope(
                    db, app_id=at.pid, scope_kind="group", scope_subject=scope)
                await host_store.set_role_map(db, install_id=found.id, role_map={
                    "clerk": [at.clerk], "guest": [at.guest]})
                at.ids, at.oids = {}, {o.name: o.id for o in await store.list_objects(db, at.pid)}
                for name, oid in at.oids.items():
                    if name not in ("item", "coin"):
                        [rec] = await store.apply_writes(
                            db, at.owner, package_id=at.pid, viewer=Viewer(at.owner),
                            writes=[Write("create", oid, data={"note": "n"})])
                        at.ids[name] = rec.id

    _run(w, setup)
    yield w
    patch.undo()
    invoke._IN_FLIGHT.clear()
    with p.admin_engine.begin() as c:
        pids = [at.pid for at in w.orgs.values() if hasattr(at, "pid")]
        for table, col in (("package_install", "app_id"), ("app_audit", "app_id"),
                           ("studio_objects", "package_id"), ("app_versions", "app_id"),
                           ("apps", "id")):
            c.execute(text(f"DELETE FROM {table} WHERE {col} = ANY(CAST(:i AS uuid[]))"), {"i": pids})
        c.execute(text("DELETE FROM org_group WHERE slug LIKE :s"), {"s": f"s1h%{TAG}"})
        c.execute(text("DELETE FROM app_user WHERE email LIKE :e"), {"e": f"%.{TAG}@s1h.test"})


@pytest.fixture(params=["a", "b"])
def at(world, request) -> Any:
    return world.orgs[request.param]


@pytest.fixture(autouse=True)
def real_cap(monkeypatch) -> list[int]:
    """Each size that the REAL cap refused in the test. For a clerk this stays empty."""
    hits: list[int] = []
    real = store.record_json

    def spy(data: Any) -> str:
        try:
            return real(data)
        except sf.RecordError:
            hits.append(sum(sf.entry_bytes(k, v) for k, v in data.items()))
            raise
    monkeypatch.setattr(store, "record_json", spy)
    return hits


def _sized(key: str, size: int) -> str:
    """The text of *key* whose entry takes *size* bytes of the record. A long text holds
    20,000 characters, so each `\\x01` of it counts 6 bytes."""
    six, one = divmod(size - sf.entry_bytes(key, ""), 6)
    return "\x01" * six + "a" * one


def _plant(w: Any, rid: str, data: dict[str, Any]) -> None:
    """The stored record *rid* is *data*. The CHECK of the table and its triggers bind."""
    with w.p.admin_engine.begin() as c:
        done = c.execute(text("UPDATE studio_records SET data = CAST(:d AS jsonb) "
                              "WHERE id = CAST(:r AS uuid)"), {"d": json.dumps(data), "r": rid})
        assert done.rowcount == 1


def _stored(w: Any, rid: str) -> tuple[dict[str, Any], int]:
    with w.p.admin_engine.connect() as c:
        row = c.execute(text("SELECT data, octet_length(data::text) FROM studio_records "
                             "WHERE id = CAST(:r AS uuid)"), {"r": rid}).one()
    assert row[1] <= CAP
    return row[0], row[1]


async def _send(at: Any, email: str, action: str, payload: dict[str, Any]) -> tuple[int, Any]:
    """One call of the real door, with the proof of a click of *email*."""
    path = f"/studio/apps/{at.pid}/actions/{action}"
    request = _Request(payload)
    request.url = SimpleNamespace(path=path)
    request.headers = {direct_proof.HEADER: direct_proof.sign(KEY, email, "POST", path)}
    return await _door(at.org, email, at.pid, action, request=request)


def _save(w: Any, at: Any, name: str, data: dict[str, Any], *, who: str | None = None,
          ) -> tuple[int, Any]:
    return _run(w, lambda: _send(at, who or at.clerk, f"{name}_update",
                                 {"id": at.ids[name], "data": data}))


def _full(answer: tuple[int, Any]) -> str:
    """The status and the full body, with the time of the save left out."""
    status, body = answer
    body = json.loads(json.dumps(body, default=str))
    if status == 200:
        assert body["record"].pop("updated_at")
    return json.dumps([status, body], sort_keys=True)


def _grid(w: Any, at: Any, name: str, stored: list[dict[str, Any]], lengths: list[int],
          ) -> dict[int, tuple[int, set[str]]]:
    """For each length of `note`, the status and each different answer over the records
    *stored*. Each save starts from the planted record."""
    out: dict[int, tuple[int, set[str]]] = {}
    for size in lengths:
        note, said, codes = _sized("note", size), set(), set()
        for data in stored:
            _plant(w, at.ids[name], data)
            answer = _save(w, at, name, {"note": note})
            codes.add(answer[0])
            said.add(_full(answer))
            now, _ = _stored(w, at.ids[name])
            assert now == ({**data, "note": note} if answer[0] == 200 else data)
        out[size] = (max(codes), said)
    return out


def _around(*edges: int) -> list[int]:
    return sorted({e + d for e in edges for d in (-2, -1, 0, 1, 2) if 12 <= e + d <= CAP + 2})


# ── A longer visible text ───────────────────────────────────────────────────


@pytest.mark.parametrize("name", [*_TYPES, "tags", "six"])
def test_r8_a_member_makes_a_visible_text_longer_beside_each_hidden_type(
        world, at, real_cap, name) -> None:
    """One hidden field of each type, a `many` text, and six text fields.
    Mutation: drop the half of ``_record_text``, or a bound of ``_max_value_bytes``."""
    if name == "six":
        obj, hidden = "six", {f"s{n}": "x" * 1_500 for n in range(6)}
    elif name == "tags":
        obj, hidden = "tags", {"secret": ["red", "blue"]}
    else:
        obj, hidden = _name(name), {"secret": _TYPES[name][1]}
    _plant(world, at.ids[obj], {"note": "hi", **hidden})
    for size in (13, 1_000, HALF):
        note = _sized("note", size)
        status, got = _save(world, at, obj, {"note": note})
        assert status == 200, (name, size, got)
        assert got["record"]["data"] == {"note": note}
        assert _stored(world, at.ids[obj])[0] == {"note": note, **hidden}
    assert real_cap == []


def test_r8_a_small_hidden_field_leaves_more_than_the_half(world, at) -> None:
    """The bound of each small type is its own. So the visible data can pass the half."""
    for kind in ("rating", "duration", "percent", "quantity", "barcode"):
        _plant(world, at.ids[_name(kind)], {"note": "hi", "secret": _TYPES[kind][1]})
        most = CAP - sf.max_entry_bytes(sf.parse_field_spec(
            {"key": "secret", "type": kind, **_TYPES[kind][0]}))
        assert most > 50_000, kind
        assert _save(world, at, _name(kind), {"note": _sized("note", most + 1)})[0] == 422, kind
        assert _save(world, at, _name(kind), {"note": _sized("note", most)})[0] == 200, kind


# ── The same answer for each hidden size ────────────────────────────────────


def _doc(note: int, hidden: int) -> dict[str, Any]:
    return {"note": _sized("note", note), "secret": _sized("secret", hidden)}


def test_r8_up_to_the_half_the_hidden_size_changes_no_answer(world, at, real_cap) -> None:
    """Hidden 20, 20,000 and 32,768 bytes, the entry with its key. The edges are the start,
    the half, and the place where the REAL cap would decide for each size.
    Mutation: ``min(room, _HIDDEN_ROOM)`` to the room of before, or ``<=`` to ``<``."""
    sizes, start = (20, 20_000, HALF), 5_000
    got = _grid(world, at, "a_longtext", [_doc(start, n) for n in sizes],
                [20, 1_000, 20_000, 60_000, *_around(start, HALF, *(CAP - n for n in sizes))])
    for size, (status, said) in got.items():
        assert len(said) == 1, (size, said)
        assert status == (200 if size <= HALF else 422), size
    assert real_cap == []


def test_r8_over_the_half_the_hidden_size_changes_no_answer(world, at, real_cap) -> None:
    """Hidden 32,769 and 60,000 bytes. A shorter and an equal text save, and a longer one
    does not. Mutation: hold the half for each size. The real cap then decides."""
    sizes, start = (HALF + 1, 60_000), 5_000
    got = _grid(world, at, "a_longtext", [_doc(start, n) for n in sizes],
                [20, 1_000, 20_000, *_around(start, HALF, *(CAP - n for n in sizes))])
    for size, (status, said) in got.items():
        assert len(said) == 1, (size, said)
        assert status == (200 if size <= start else 422), size
    assert real_cap == []


def test_r8_a_refusal_names_no_hidden_value_and_says_what_helps(world, at) -> None:
    said = set()
    for hidden, size in ((20, HALF + 1), (HALF, HALF + 1), (HALF + 1, 5_001), (60_000, 5_001)):
        _plant(world, at.ids["a_longtext"], _doc(5_000, hidden))
        said.add(_full(_save(world, at, "a_longtext", {"note": _sized("note", size)})))
    assert len(said) == 1
    status, body = json.loads(said.pop())
    assert status == 422 and body["message"] == store._SIZE_TEXT and "secret" not in json.dumps(body)


def test_r8_a_large_visible_text_of_before_still_saves(world, at, real_cap) -> None:
    """The visible data is over the half already. An equal and a shorter text save."""
    start = 45_000
    got = _grid(world, at, "a_longtext", [_doc(start, n) for n in (20, 10_000, CAP - start)],
                [1_000, *_around(HALF, start)])
    for size, (status, said) in got.items():
        assert len(said) == 1 and status == (200 if size <= start else 422), (size, said)
    assert real_cap == []


def test_r8_no_grid_of_two_hidden_fields_lets_the_real_cap_decide(world, at, real_cap) -> None:
    """The half is for the SUM of the hidden values, and not for each one. Each text counts
    whole steps of 1,024 bytes. So six texts of 5,120 bytes each leave the half, and six of
    5,121 do not. A text of 2,000 plain letters takes 2,008 bytes here, so six always do."""
    keys = [f"s{n}" for n in range(6)]
    want = {}
    for each in (15, 2_008, 5_120, 5_121, 10_000):
        _plant(world, at.ids["six"], {"note": "hi", **{k: _sized(k, each) for k in keys}})
        want[each] = [_save(world, at, "six", {"note": _sized("note", n)})[0]
                      for n in (12, HALF, HALF + 1)]
        _stored(world, at.ids["six"])
    assert want[15] == want[2_008] == want[5_120] == [200, 200, 422]
    assert want[5_121] == want[10_000] == [200, 422, 422]
    assert real_cap == []


# ── A child that moves its parent ───────────────────────────────────────────


@pytest.mark.parametrize("hidden", [20, 20_000, HALF])
def test_r8_a_child_write_moves_a_parent_with_a_hidden_long_text(
        world, at, real_cap, hidden) -> None:
    """`total` of the parent grows by digits with each child. Before, each such save failed.
    Mutation: the bound of before in ``_record_text``."""
    folder, secret = at.ids["folder"], _sized("secret", hidden)
    _plant(world, folder, {"note": "hi", "secret": secret, "total": 0})

    async def go() -> list[tuple[int, Any]]:
        made = await _send(at, at.clerk, "item_create", {
            "data": {"folder": {"id": folder}, "amount": 7}})
        assert made[0] == 200, made
        rid = made[1]["record"]["id"]
        out = [made, await _send(at, at.clerk, "item_update", {
            "id": rid, "data": {"amount": 1_234_567}})]
        assert _stored(world, folder)[0]["total"] == 1_234_567
        async with tenant_session(at.org) as db:
            await store.apply_writes(db, at.owner, package_id=at.pid, viewer=Viewer(at.owner),
                                     writes=[Write("delete", at.oids["item"], rid)])
        return out

    made, moved = _run(world, go)
    assert (made[0], moved[0]) == (200, 200), (made, moved)
    assert _stored(world, folder)[0] == {"note": "hi", "secret": secret, "total": 0}
    assert real_cap == []


def test_r8_over_the_half_a_child_never_tells_the_size(world, at, real_cap) -> None:
    """A parent with more than the half hidden takes no longer number. The answer is one for
    each size, and the parent keeps its value."""
    folder, said = at.ids["folder"], {5: set(), 50: set()}
    for hidden in (HALF + 1, 60_000, CAP - 40):
        for amount, answers in said.items():
            data = {"note": "hi", "secret": _sized("secret", hidden), "total": 7}
            _plant(world, folder, data)
            status, got = _run(world, lambda n=amount: _send(at, at.clerk, "item_create", {
                "data": {"folder": {"id": folder}, "amount": n}}))
            if status == 200:
                rid = got["record"].pop("id")
                with world.p.admin_engine.begin() as c:
                    c.execute(text("DELETE FROM studio_records WHERE id = CAST(:r AS uuid)"), {"r": rid})
                got = {"data": got["record"]["data"]}
            else:
                assert _stored(world, folder)[0] == data
            answers.add(json.dumps([status, got], sort_keys=True, default=str))
    assert [len(a) for a in said.values()] == [1, 1], said
    assert '[200' in next(iter(said[5])) and '[422' in next(iter(said[50]))
    assert real_cap == []


# ── Two members, and a hidden roll-up ───────────────────────────────────────


#: The stored hidden values that nobody may tell apart. ``a`` is a long text, so it holds
#: sizes of ONE step (4,097 to 5,120 bytes, or up to 1,024). Its size 0 is no value.
_LONG = 5_000
_SECRETS: dict[str, list[dict[str, Any]]] = {
    "the checkbox": [{"flag": True}, {"flag": False}, {}],
    "the salary": [{}, *({"pay": int("9" * n)} for n in range(1, 16))],
    "the date": [{"day": "2026-01-01"}, {"day": "1999-12-31"}, {}],
    "the option": [{"pick": "no"}, {"pick": "yes" * 9}, {}],
    "a long text in one step": [{"a": 4_097}, {"a": 5_120}],
    "an empty long text": [{"a": 0}, {"a": 12}, {"a": 1_024}],
}


def _duo(w: Any, at: Any, hidden: dict[str, Any]) -> tuple[int, list[str]]:
    """The attack. The clerk moves the length of `b`, and after each save the guest makes
    `note` longer. Answers the last length of `b` that the guest saves beside, and each answer
    of both members. A binary search gets the edge to the byte."""
    data = {"note": "n", **hidden}
    if size := data.pop("a", _LONG):
        data["a"] = _sized("a", size)
    _plant(w, at.ids["duo"], data)

    async def go() -> tuple[int, list[str]]:
        said: list[str] = []
        lo, hi, turn = 12, HALF, 0
        while lo < hi:
            mid, turn = (lo + hi + 1) // 2, turn + 1
            answers = [await _send(at, who, "duo_update", {"id": at.ids["duo"], "data": change})
                       for who, change in ((at.clerk, {"b": _sized("b", mid)}),
                                           (at.guest, {"note": "n" * (100 + turn)}))]
            said += [_full(one) for one in answers]
            lo, hi = (mid, hi) if [a[0] for a in answers] == [200, 200] else (lo, mid - 1)
        return lo, said

    return _run(w, go)


@pytest.mark.parametrize("what", list(_SECRETS))
def test_r8_two_members_together_read_no_exact_hidden_value(world, at, real_cap, what) -> None:
    """Before, 45 saves gave the exact size of the rest: a checkbox, the digits of a salary.
    Mutation: ``return real, bound`` in ``_kept_bytes``, for a small field or for a large one."""
    got = [_duo(world, at, hidden) for hidden in _SECRETS[what]]
    want = 30_720 if what == "an empty long text" else 26_624
    assert {edge for edge, _ in got} == {want}, [edge for edge, _ in got]
    assert len({json.dumps(said) for _, said in got}) == 1
    assert any('[422' in one for one in got[0][1]) and real_cap == []


def test_r8_two_members_learn_a_hidden_long_text_to_a_step_of_1_kb(world, at) -> None:
    """THE LIMIT that stays, and the row says it. The edge moves with the size of the hidden
    long text, by whole steps only."""
    edges = [_duo(world, at, {"a": size})[0] for size in (1_024, 1_025, 10_240, 20_000)]
    assert edges == [30_720, 29_696, 21_504, 11_264]
    assert all(edge % 1_024 == 0 for edge in edges)


def test_r8_a_hidden_roll_up_that_the_member_moves_tells_no_size(world, at, real_cap) -> None:
    """The member sets the digits of the hidden `total` through a child. Then the member saves
    the parent, where `total` is a kept value. The answer follows no digit. With the three
    choices, an exact size of `total` would pass the half between 1 and 15 digits.
    Mutation: ``return real, bound`` for a small field in ``_kept_bytes``."""
    vault, by_size = at.ids["vault"], {}

    async def go() -> list[int]:
        out, rid = [], None
        for turn, amount in enumerate((1, 10**5, 10**9, 10**14, 999_999_999_999_999)):
            if rid is None:
                made = await _send(at, at.clerk, "coin_create",
                                   {"data": {"vault": {"id": vault}, "amount": amount}})
                assert made[0] == 200, made
                rid = made[1]["record"]["id"]
            else:
                assert (await _send(at, at.clerk, "coin_update",
                                    {"id": rid, "data": {"amount": amount}}))[0] == 200
            assert _stored(world, vault)[0]["total"] == amount
            out.append((await _send(at, at.clerk, "vault_update", {
                "id": vault, "data": {"note": "n" * (3 + turn)}}))[0])
        assert (await _send(at, at.clerk, "coin_delete", {"id": rid}))[0] == 200
        return out

    # A size that leaves the room, one that does not, and the old window.
    # Over the half no child moves the vault, so the last three start with no coin.
    fill = dict.fromkeys(_FILL, _WIDE)
    assert sum(sf.entry_bytes(k, v) for k, v in fill.items()) == 1_002
    for hidden, more in ((HALF - 2_048, {}), (HALF - 2_048, fill), (HALF - 1_024, fill)):
        _plant(world, vault, {"note": "n", "secret": _sized("secret", hidden), "total": 0, **more})
        by_size[hidden, bool(more)] = _run(world, go)
    # A choice counts at its bound, also when it is empty. So one step less leaves the room, and
    # the next step does not, for each number of digits.
    assert list(by_size.values()) == [[200] * 5, [200] * 5, [422] * 5], by_size
    for hidden in (HALF - 1_023, HALF - 30, HALF - 12):
        said = set()
        for total in (1, 10**9, 999_999_999_999_999):
            _plant(world, vault, {"note": "n", "secret": _sized("secret", hidden), "total": total})
            said.add(_full(_save(world, at, "vault", {"note": "nn"})))
        assert len(said) == 1 and '[422' in said.pop(), hidden
    assert real_cap == []


# ── An older version of the hidden field ────────────────────────────────────


_OLDER = {
    "rating": ({"min": 1, "max": 5}, (100, 5)),
    "quantity": ({"units": ["g"]}, ({"value": "-999999999999999.999999", "unit": "kg"},
                                    {"value": "1", "unit": "g"})),
    "barcode": ({"format": "ean13"}, ("q" * 2_000, "4006381333931")),
    "select": ({"options": ["one"]}, ("two" * 20, "one")),
    "multiSelect": ({"options": ["one"]}, (["one", "two" * 20], ["one"])),
}


@pytest.mark.parametrize("kind", list(_OLDER))
def test_r8_a_value_of_an_older_spec_never_lets_the_real_cap_decide(
        world, at, real_cap, kind) -> None:
    """The field row has a narrower spec than the stored value. ⚠️ What this proves: the VALUE
    check refuses each save of such a record, with one answer for each length, and no save gets
    to the record cap. So the gap of ``select`` and ``multiSelect`` reaches no save. It does NOT
    prove the rule of ``_record_text`` for such a value. The pure test
    ``test_random_hidden_fields_never_let_the_real_cap_decide`` proves that one. A value of the
    new spec saves."""
    narrow, (old, new) = _OLDER[kind]
    name = _name(kind)
    with world.p.admin_engine.begin() as c:
        was = c.execute(text("SELECT spec FROM studio_object_fields WHERE object_id = "
                             "CAST(:o AS uuid) AND key = 'secret'"), {"o": at.oids[name]}).scalar_one()
    try:
        _respec(world, at, name, {**was, **narrow})
        answers = set()
        for size in (13, 1_000, HALF, HALF + 1, CAP - 2_100, CAP - 100, CAP, CAP + 1):
            _plant(world, at.ids[name], {"note": "hi", "secret": old})
            answers.add(_full(_save(world, at, name, {"note": _sized("note", size)})))
        assert len(answers) == 1, answers
        assert json.loads(answers.pop())[0] == 422
        _plant(world, at.ids[name], {"note": "hi", "secret": new})
        assert _save(world, at, name, {"note": _sized("note", HALF)})[0] == 200
        assert real_cap == []
    finally:
        _respec(world, at, name, was)


def _respec(w: Any, at: Any, name: str, spec: dict[str, Any]) -> None:
    with w.p.admin_engine.begin() as c:
        assert c.execute(text(
            "UPDATE studio_object_fields SET spec = CAST(:s AS jsonb) WHERE object_id = "
            "CAST(:o AS uuid) AND key = 'secret'"),
            {"s": json.dumps(spec), "o": at.oids[name]}).rowcount == 1


# ── The owner ───────────────────────────────────────────────────────────────


def test_r8_the_owner_still_has_the_full_cap(world, at, real_cap) -> None:
    for hidden in (20, 20_000, 60_000):
        _plant(world, at.ids["a_longtext"], _doc(12, hidden))
        status, got = _save(world, at, "a_longtext", {"note": _sized("note", CAP - hidden + 1)},
                            who=at.owner)
        assert status == 422 and got["message"].endswith("Shorten a long value."), got
        status, got = _save(world, at, "a_longtext", {"note": _sized("note", CAP - hidden)},
                            who=at.owner)
        assert status == 200, got
        assert _stored(world, at.ids["a_longtext"])[1] == CAP
    assert real_cap == [CAP + 1] * 3


def test_r8_no_record_of_the_suite_passed_the_cap(world) -> None:
    """The last look. A write over the CHECK would be a 500, and no test saw one."""
    with world.p.admin_engine.connect() as c:
        most = c.execute(text("SELECT max(octet_length(data::text)) FROM studio_records r JOIN "
                              "studio_objects o ON o.id = r.object_id WHERE o.package_id = "
                              "ANY(CAST(:p AS uuid[]))"),
                         {"p": [at.pid for at in world.orgs.values()]}).scalar_one()
    assert most <= CAP
