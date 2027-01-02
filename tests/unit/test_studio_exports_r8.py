"""STU BRAIN-9a (task 6542), R8: one Studio app reads what another Studio app exports.

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-9.md``. Code:
``gateway/studio/app_exports.py`` and the door (``routes/studio/invoke.py``). The
seeder is the one of ``test_studio_package_viewer_r8.py``: the REAL handlers on a
promoted scratch database, as the app role, so FORCE RLS binds each statement.

Owen owns the app A (``stock``) and installs it for ``ops``. Ben, in ``ops``, owns the
app B (``report``), which reads A, and installs it for ``ops`` too. Ana reads both. Cat
is in no group that has A. Zed is in the org B.

Run (one R8 suite at a time)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_exports_r8.py -v -rs

Without the database every test SKIPS. A skip is not a pass.

**R7: red first, then mutate.** Each mutation ran on 2026-12-23, on this file.

* M1, the export check. ``app_exports.reach``: read the fields of the object when no
  export names it. ``test_r8_with_no_export_b_reads_nothing`` goes red.
* M2, the field filter. ``app_exports.list_page``: drop the ``parse_query``.
  ``test_r8_a_filter_on_a_field_that_is_not_exported_gives_no_hint`` goes red.
* M3, a role does not travel. ``app_exports.reach``: add each declared role of A to the
  viewer. ``test_r8_a_role_of_b_gives_no_right_in_a`` goes red.
* M4, the no-save rule. ``studio_manifest.outside_reads``: give no exports.
  ``test_r8_a_viewer_saves_nothing_in_an_app_that_reads_another_app`` goes red.
* M5, the published version. ``app_exports.reach``: read the draft of the owner in place
  of ``live_package``.
  ``test_r8_the_owner_of_a_reads_the_published_version_and_not_the_draft`` goes red.
* M6, the level of now. ``app_exports._normal``: answer *fields*.
  ``test_r8_a_level_that_comes_later_closes_the_field_for_an_older_install`` goes red.
* M7, the rules of the installed version. ``app_exports._levels_now``: drop ``was``.
  ``test_r8_a_rule_that_a_later_version_dropped_still_hides_its_values`` goes red.
* M8, the stored level at the publish. The publish route: drop ``exports`` of the call of
  ``sync_objects``. ``test_r8_a_level_that_comes_later_closes_the_field_for_an_older_install``
  goes red.
* M9, the app of each object. ``objects_store.list_objects_of``: give each object to the
  first package. M10, a field with no stored row: ``app_exports._normal`` reads it as normal.
  ``test_r8_the_catalog_reads_the_levels_of_each_app_in_two_statements`` goes red for each.
* M11, the export of the first check. ``invoke._run_executor``: ``export_of = org``. Each case
  of ``test_r8_an_export_that_appears_or_changes_during_the_body_read_never_runs`` goes red.
* C1 to C23 are the mutations of BRAIN-9c, of 2026-12-26. Each test of that part names its own.
* M12, the connection need of A. ``invoke._run_export``: drop the call of ``_needs_connection``.
  ``test_r8_an_app_that_waits_for_a_connection_of_the_member_gives_nothing`` goes red.
* M13 (BRAIN-9d), the live version. ``packages._newly_given``: always read ``before`` as None.
  ``test_r8_a_publish_names_each_field_that_other_apps_read_now`` goes red.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_common.studio_access import Viewer
from gateway.package_host import store as host_store
from gateway.routes.studio import actions, invoke
from gateway.studio import app_exports, objects_store

from tests.unit._tenant_ladder import triggers_off
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_package_viewer_r8 import (  # noqa: F401
    ANA,
    ANA_LOW,
    BEN,
    CAT,
    DIRECT_KEY,
    ENG,
    NOT_FOUND,
    OPS,
    OWEN,
    PUBLISHER,
    ZED,
    _admin,
    _audits,
    _call,
    _codes,
    _door,
    _mid,
    _run,
    _user,
    _write_door,
    world,
)

pytestmark = _DB_GATE

GIVEN = ["title", "qty", "margin"]
MISS = (404, NOT_FOUND)


def _stock(mid: str, exports: list[dict[str, Any]] | None) -> dict[str, Any]:
    """App A. A clerk reads each item and sees no margin. A worker reads the own items."""
    doc: dict[str, Any] = {
        "studio": 1, "id": mid, "name": "Stock", "purpose": "Count the items.",
        "roles": ["clerk", "worker"],
        "objects": [
            {"name": "item", "fields": [
                {"key": "title", "type": "text"}, {"key": "qty", "type": "number", "hot": True},
                {"key": "margin", "type": "number"}, {"key": "cost", "type": "number"},
                {"key": "who", "type": "person", "hot": True}],
             "access": [{"role": "clerk", "read": "all", "hide": ["margin"]},
                        {"role": "worker", "read": {"where": "who = $me"}}]},
            {"name": "bin", "fields": [{"key": "code", "type": "text"}]}],
        "actions": [{"id": "find", "uses": "object:item.list"}],
    }
    if exports is not None:
        doc["exports"] = exports
    return doc


def _report(mid: str, app: str, obj: str = "item") -> dict[str, Any]:
    """App B. It has a role ``clerk`` of its own, and one open object of its own."""
    return {
        "studio": 1, "id": mid, "name": "Report", "purpose": "Show the stock.",
        "roles": ["clerk"],
        "objects": [{"name": "note", "fields": [{"key": "text", "type": "text"}]}],
        "actions": [{"id": "stock", "uses": f"app:{app}.{obj}.list"},
                    {"id": "one", "uses": f"app:{app}.{obj}.get"},
                    {"id": "note_create", "uses": "object:note.create"}],
    }


async def _app(w: Any, owner: str, doc: dict[str, Any], *, scope: str | None = OPS) -> str:
    status, got = await _call("create_package", w.a, owner, payload=doc)
    assert status == 200, got
    pid = str(got["package"]["id"])
    status, got = await _call("publish", w.a, owner, pid, payload={})
    assert status == 200, got
    if scope is not None:
        await _install(w, owner, pid, scope)
    return pid


async def _install(w: Any, owner: str, pid: str, scope: str = OPS) -> None:
    status, got = await _call("install_package", w.a, owner, pid, payload={"scope": scope},
                              grants=PUBLISHER)
    assert status in (200, 201), got


async def _publish(w: Any, owner: str, pid: str, doc: dict[str, Any]) -> tuple[int, Any]:
    status, got = await _call("save_draft", w.a, owner, pid, payload=doc)
    assert status == 200, got
    return await _call("publish", w.a, owner, pid, payload={})


async def _roles(w: Any, pid: str, role_map: dict[str, list[str]]) -> None:
    async with tenant_session(w.a) as db:
        found = await host_store.install_at_scope(
            db, app_id=pid, scope_kind="group", scope_subject=OPS)
        assert found is not None
        await host_store.set_role_map(db, install_id=found.id, role_map=role_map)


async def _item(w: Any, pid: str, name: str = "item", **data: Any) -> str:
    async with tenant_session(w.a) as db:
        obj = await objects_store.get_object_by_name(db, name, package_id=pid)
        assert obj is not None
        rec = await objects_store.create_record(db, OWEN, obj.id, data, package_id=pid,
                                                viewer=Viewer(OWEN))
    assert rec is not None
    return rec.id


@pytest.fixture
def apps(world, monkeypatch):  # noqa: F811
    """A with one export, B that reads it, each installed for ``ops``, and two items."""
    w = world
    for flag, value in (("studio_app_roles_orgs", w.a), ("studio_direct_key", DIRECT_KEY),
                        ("studio_app_exports_orgs", f"{w.a},{w.b}")):
        monkeypatch.setattr(get_settings(), flag, value)
    invoke._IN_FLIGHT.clear()
    w.stock_id, w.report_id = _mid(), _mid()
    w.exports = [{"object": "item", "fields": GIVEN}]

    async def setup() -> None:
        w.stock = await _app(w, OWEN, _stock(w.stock_id, w.exports))
        await _roles(w, w.stock, {"clerk": [ANA, BEN]})
        w.mine = await _item(w, w.stock, title="Bolt", qty=5, margin=40, cost=7000000000013, who=ANA_LOW)
        w.other = await _item(w, w.stock, title="Nut", qty=9, margin=60, cost=800, who=BEN)
        w.report = await _app(w, BEN, _report(w.report_id, w.stock))

    _run(w, setup)
    yield w
    invoke._IN_FLIGHT.clear()


async def _list(w: Any, email: str, body: Any = None, *, org: str | None = None,
                app: str | None = None, on_read: Callable[[], Awaitable[None]] | None = None,
                ) -> tuple[int, Any]:
    if on_read is None:
        return await _door(org or w.a, email, app or w.report, "stock", body or {})
    return await _write_door(org or w.a, email, app or w.report, "stock", body or {},
                             on_read=on_read, direct=False)


def _titles(answer: tuple[int, Any]) -> list[str]:
    assert answer[0] == 200, answer
    return sorted(r["data"]["title"] for r in answer[1]["records"])


def test_r8_a_publish_names_each_field_that_other_apps_read_now(apps) -> None:
    """BRAIN-9d. The answer of a publish names what is new against the live version: all
    of it for a first version, one field for one more, and nothing for no change."""
    w = apps

    def given(*fields: str) -> list[dict[str, Any]]:
        return [{"object": "item", "fields": list(fields)}]

    async def go() -> list[Any]:
        mid = _mid()
        status, made = await _call("create_package", w.a, OWEN, payload=_stock(mid, given("title")))
        assert status == 200, made
        pid = str(made["package"]["id"])
        said = []
        for fields in (("title",), ("title", "qty"), ("title", "qty"), ("qty",), ("qty", "title")):
            status, got = await _publish(w, OWEN, pid, _stock(mid, given(*fields)))
            assert status == 200, got
            said.append(got["sync"].get("exported"))
        status, got = await _publish(w, OWEN, pid, _stock(mid, None))
        assert status == 200, got
        return [*said, got["sync"].get("exported")]

    assert _run(w, go) == [[["item", "title"]], [["item", "qty"]], None, None,
                           [["item", "title"]], None]


def test_r8_a_publish_names_each_field_that_other_apps_can_copy_now(apps) -> None:
    """BRAIN-9c. A new mark, and a wider marked entry. The same entry says nothing again.
    An entry that leaves out a field of an older version copies nothing, so the answer names nothing,
    and the way back names both. Mutation: ``newly_open`` reads the mark and not the history."""
    w = apps

    async def go() -> list[Any]:
        mid = _mid()

        def doc(copy: bool, *fields: str) -> dict[str, Any]:
            return _stock(mid, [{"object": "item", "fields": list(fields), **({"copy": True} if copy else {})}])
        status, made = await _call("create_package", w.a, OWEN, payload=doc(False, "title"))
        assert status == 200, made
        pid = str(made["package"]["id"])
        said = []
        for args in ((False, "title"), (True, "title"), (True, "title"), (True, "title", "qty"), (False, "title", "qty"),
                     (True, "title"), (True, "title", "qty")):
            status, got = await _publish(w, OWEN, pid, doc(*args))
            assert status == 200, got
            said.append((got["sync"].get("exported"), got["sync"].get("copied")))
        return said

    title, qty = ["item", "title"], ["item", "qty"]
    assert _run(w, go) == [([title], None), (None, [title]), (None, None), ([qty], [qty]), (None, None),
                           (None, None), ([qty], [qty, title])]


def test_r8_a_mark_that_gives_no_copy_says_why(apps, monkeypatch) -> None:
    """BRAIN-9e. A marked entry copies nothing while it leaves out a field of another version, or
    while such a field holds a level. The publish and the install consent name the field and the
    cause, and the door (``CopyTerms.allows``) agrees each time. Mutations, each red: ``blocks``
    leaves out the levels, ``effect`` always says ``waits``, no ``copy_blocked`` in the consent,
    ``_land`` reads the levels of before only after the sync."""
    from gateway.routes.studio import packages
    from gateway.studio import packages_store

    w = apps
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", w.a)

    async def go() -> list[Any]:
        mid = _mid()

        def doc(*fields: str, copy: bool = True, level: str | None = None) -> dict[str, Any]:
            out = _stock(mid, [{"object": "item", "fields": list(fields), **({"copy": True} if copy else {})}])
            if level:
                next(f for f in out["objects"][0]["fields"] if f["key"] == "qty")["sensitivity"] = level
            return out
        status, made = await _call("create_package", w.a, OWEN, payload=doc("title", "qty", copy=False))
        assert status == 200, made
        pid = str(made["package"]["id"])
        said = []
        for d in (doc("title", "qty", copy=False), doc("title"), doc("title", "qty"), doc("title"),
                  doc("title", "qty"), doc("title", level="personal"), doc("title", level="personal")):
            status, got = await _publish(w, OWEN, pid, d)
            assert status == 200, got
            token = bind_tenant(w.a)
            try:
                card = await packages.install_consent(pid, scope="org", user=_user(w.a, OWEN, PUBLISHER))
                async with tenant_session(w.a) as db:
                    terms = (await packages_store.copy_terms(db, {pid}))[pid]
            finally:
                release_tenant(token)
            blocked = got["sync"].get("copy_blocked")
            assert [r[:3] for r in card["copy_blocked"]] == [r[:3] for r in blocked or []]
            said.append((blocked, terms.allows(terms.live, "item")))
        return said

    assert _run(w, go) == [
        (None, False),
        ([["item", "qty", "older", "waits"]], False),
        (None, True),
        ([["item", "qty", "older", "stops"]], False),
        (None, True),
        ([["item", "qty", "level", "stops"]], False),
        ([["item", "qty", "level", "waits"]], False)]


# ── Points 1 to 5: what a read gives ────────────────────────────────────────


def test_r8_with_an_export_b_gets_the_exported_fields_only(apps) -> None:
    """Points 2 and 13. The answer holds no cost, no writer and no time, and one audit row
    names both apps and no record data."""
    w = apps

    async def go() -> list[tuple[int, Any]]:
        return [await _list(w, ANA),
                await _door(w.a, ANA, w.report, "one", {"id": w.mine}),
                await _list(w, OWEN), await _list(w, BEN),
                await _door(w.a, ANA, w.report, "one", {"id": str(uuid.uuid4())})]

    page, one, owner, author, gone = _run(w, go)
    assert page[0] == one[0] == 200, (page, one)
    assert set(page[1]) == {"records", "total", "total_at_least", "offset", "limit", "line"}
    # Ana is a clerk of A, and A hides the margin from a clerk.
    assert sorted(page[1]["records"], key=lambda r: r["data"]["qty"]) == [
        {"id": w.mine, "data": {"title": "Bolt", "qty": 5}},
        {"id": w.other, "data": {"title": "Nut", "qty": 9}}]
    assert one[1] == {"record": {"id": w.mine, "data": {"title": "Bolt", "qty": 5}}}
    # The owner of A reads each EXPORTED field, and the cost is not one of them.
    assert {tuple(sorted(r["data"])) for r in owner[1]["records"]} == {tuple(sorted(GIVEN))}
    assert _titles(author) == ["Bolt", "Nut"]
    assert gone == MISS
    rows = _audits(w, w.report, ANA)
    assert [(r["action"], r["outcome"], r["uses"], r["from_app"], r["from_version"], r["viewer"],
             r["version"]) for r in rows[:2]] == [
        ("stock", "ran", f"app:{w.stock}.item.list", w.stock, 1, True, 1),
        ("one", "ran", f"app:{w.stock}.item.get", w.stock, 1, True, 1)]
    assert rows[2]["outcome"] == "not_found" and "reason" not in rows[2]
    text = json.dumps(rows)
    # 13 digits: a random id of an audit row can hold "700", and it cannot hold this.
    for secret in ("Bolt", "Nut", "7000000000013", w.mine):
        assert secret not in text
    assert not _audits(w, w.stock, ANA)


def test_r8_with_no_export_b_reads_nothing(apps) -> None:
    """Point 1, and "the owner of A withdraws the export". Mutation M1. The owner of A
    gets nothing too, because the version that they read exports nothing."""
    w = apps

    async def go() -> list[tuple[int, Any]]:
        out = [await _list(w, OWEN)]
        status, got = await _publish(w, OWEN, w.stock, _stock(w.stock_id, None))
        assert status == 200, got
        out.append(await _list(w, OWEN))
        out.append(await _list(w, ANA))  # still at the version 1 of the group install
        await _install(w, OWEN, w.stock)
        out += [await _list(w, ANA), await _door(w.a, ANA, w.report, "one", {"id": w.mine})]
        return out

    before, owner, old, listed, one = _run(w, go)
    assert _titles(before) == _titles(old) == ["Bolt", "Nut"]
    assert owner == listed == one == MISS


def test_r8_the_owner_of_a_reads_the_published_version_and_not_the_draft(apps) -> None:
    """Point 6. Mutation M5. Owen saves a draft of A that exports the cost, and then one
    that exports nothing. Neither changes what his read through B gives."""
    w = apps

    async def go() -> list[tuple[int, Any]]:
        out = []
        for exports in ([{"object": "item", "fields": ["title", "cost"]}], None):
            status, got = await _call("save_draft", w.a, OWEN, w.stock,
                                      payload=_stock(w.stock_id, exports))
            assert status == 200, got
            out.append(await _list(w, OWEN))
        return out

    for answer in _run(w, go):
        assert _titles(answer) == ["Bolt", "Nut"]
        assert {tuple(sorted(r["data"])) for r in answer[1]["records"]} == {tuple(sorted(GIVEN))}


def test_r8_a_filter_on_a_field_that_is_not_exported_gives_no_hint(apps) -> None:
    """Point 3. Mutation M2. A field that A declares and does not export, a field that A
    hides from the member, and a field that does not exist give the same refusal."""
    w = apps

    async def go() -> dict[str, list[tuple[int, Any]]]:
        return {key: [
            await _list(w, ANA, {"filter": [{"field": key, "op": "gt", "value": 1}]}),
            await _list(w, ANA, {"sort": {"field": key, "dir": "asc"}}),
            await _list(w, OWEN, {"filter": [{"field": key, "op": "gt", "value": 1}]}),
        ] for key in ("cost", "margin", "nope", "qty")} | {"other": [
            await _list(w, ANA, {"search": "Bolt"}), await _list(w, ANA, {"group": "qty"}),
            await _list(w, ANA, {"filter": [{"field": "cost", "op": "bad", "value": 1}]}),
            await _list(w, ANA, {"filter": [{"field": "nope", "op": "bad", "value": 1}]})]}

    got = _run(w, go)

    def words(key: str, n: int) -> tuple[int, str]:
        status, detail = got[key][n]
        return status, json.dumps(detail).replace(key, "KEY")

    for n in (0, 1):
        assert words("cost", n) == words("margin", n) == words("nope", n), n
        assert got["nope"][n][0] == 422 and got["nope"][n][1]["code"] == "query_field_unknown"
    assert words("cost", 2) == words("nope", 2)
    assert got["margin"][2][0] == 200  # the owner of A sees the margin
    assert [_titles(got["qty"][n]) for n in (0, 1)] == [["Bolt", "Nut"]] * 2
    search, group, bad_known, bad_unknown = got["other"]
    assert [search[0], group[0]] == [422, 422]
    assert json.dumps(bad_known).replace("cost", "K") == json.dumps(bad_unknown).replace("nope", "K")


def test_r8_the_row_rules_of_a_bind(apps) -> None:
    """Point 4. Ana is a worker of A and reads her own item only, with its total. Ben is a
    clerk and reads each item. A record that a rule hides is the one 404."""
    w = apps

    async def go() -> list[tuple[int, Any]]:
        await _roles(w, w.stock, {"worker": [ANA], "clerk": [BEN]})
        return [await _list(w, ANA), await _list(w, BEN),
                await _door(w.a, ANA, w.report, "one", {"id": w.mine}),
                await _door(w.a, ANA, w.report, "one", {"id": w.other})]

    ana, ben, mine, other = _run(w, go)
    assert _titles(ana) == ["Bolt"] and ana[1]["total"] == 1 and "2" not in str(ana[1]["line"])
    assert _titles(ben) == ["Bolt", "Nut"]
    assert mine[0] == 200 and mine[1]["record"]["data"]["margin"] == 40
    assert other == MISS


def test_r8_a_role_of_b_gives_no_right_in_a(apps) -> None:
    """Point 5. Mutation M3. Both apps declare the role ``clerk``. Ana is a clerk of B and
    has no role in A, so she reads no item."""
    w = apps

    async def go() -> list[tuple[int, Any]]:
        await _roles(w, w.stock, {"clerk": [BEN]})
        await _roles(w, w.report, {"clerk": [ANA], "+editor": [ANA]})
        return [await _list(w, ANA), await _door(w.a, ANA, w.report, "one", {"id": w.mine})]

    page, one = _run(w, go)
    assert page[0] == 200 and (page[1]["records"], page[1]["total"]) == ([], 0)
    assert one == MISS


# ── Points 6 and 7: each miss is the one 404 ────────────────────────────────


def test_r8_each_miss_is_the_one_404(apps) -> None:
    """Point 6. No install of A, a paused, an archived and a draft A, another org, and an
    object that A does not export. The answers do not differ, for the owner of A too."""
    w = apps
    out: dict[str, tuple[int, Any]] = {}

    async def reads(tag: str) -> None:
        out[f"{tag} ana"] = await _list(w, ANA)
        out[f"{tag} owner"] = await _list(w, OWEN)

    async def go() -> None:
        await _install(w, BEN, w.report, ENG)
        out["no install"] = await _list(w, CAT)
        for column, value in (("paused_at", "now()"), ("status", "'archived'")):
            old = "NULL" if column == "paused_at" else "'published'"
            row = _one(w, f"SELECT {column} FROM apps WHERE id = CAST(:p AS uuid)", p=w.stock)
            _admin(w, f"UPDATE apps SET {column} = {value} WHERE id = CAST(:p AS uuid)", p=w.stock)
            await reads(column)
            if column == "status":
                _admin(w, "UPDATE apps SET status = :s WHERE id = CAST(:p AS uuid)",
                       s=row, p=w.stock)
            else:
                _admin(w, f"UPDATE apps SET {column} = {old} WHERE id = CAST(:p AS uuid)",
                       p=w.stock)
        out["back"] = await _list(w, ANA)
        # An app that nobody published: Owen owns the draft.
        doc = _stock(_mid(), w.exports)
        status, got = await _call("create_package", w.a, OWEN, payload=doc)
        assert status == 200, got
        draft = str(got["package"]["id"])
        ghost = str(uuid.uuid4())
        for tag, app, obj in (("draft", draft, "item"), ("ghost", ghost, "item"),
                              ("not exported", w.stock, "bin"), ("no object", w.stock, "nope")):
            _swap(w, w.report, _report(w.report_id, app, obj))
            await reads(tag)

    _run(w, go)
    assert _titles(out.pop("back")) == ["Bolt", "Nut"]
    assert len(out) == 13 and {k: v for k, v in out.items() if v != MISS} == {}
    for row in _audits(w, w.report, ANA):
        assert "reason" not in row


def _one(w: Any, sql: str, **params: Any) -> Any:
    from sqlalchemy import text

    with w.p.admin_engine.connect() as c:
        return c.execute(text(sql), params).scalar_one()


def _swap(w: Any, pid: str, doc: dict[str, Any]) -> None:
    """Put *doc* in each stored version of *pid*, as an old version that no publish check
    of today saw."""
    _admin(w, "UPDATE app_versions SET manifest = CAST(:d AS jsonb) WHERE app_id = "
              "CAST(:p AS uuid)", d=json.dumps(doc), p=pid)


def test_r8_an_app_of_another_org_is_the_one_404(apps) -> None:
    """A true UUID of the org A, asked from an app of the org B. Zed is in the org B."""
    w = apps

    async def go() -> tuple[int, Any]:
        token = w.b
        status, got = await _call("create_package", token, ZED,
                                  payload={**_report(_mid(), w.stock), "actions": []})
        assert status == 200, got
        pid = str(got["package"]["id"])
        status, got = await _call("publish", w.b, ZED, pid, payload={})
        assert status == 200, got
        w.zed_app = pid
        _swap(w, pid, _report(_mid(), w.stock))
        return await _list(w, ZED, org=w.b, app=pid)

    assert _run(w, go) == MISS
    (row,) = _audits(w, w.zed_app, ZED)
    assert (row["outcome"], row["org"]) == ("not_found", w.b)


def test_r8_an_older_installed_version_with_no_export_gives_nothing(apps) -> None:
    """Point 7. The install of Ana is at the version of A that exports nothing, and the
    published version exports the item."""
    w = apps

    async def go() -> list[tuple[int, Any]]:
        mid = _mid()
        pid = await _app(w, OWEN, _stock(mid, None))
        await _roles(w, pid, {"clerk": [ANA, BEN]})
        await _item(w, pid, title="Screw", qty=1)
        status, got = await _publish(w, OWEN, pid, _stock(mid, w.exports))
        assert status == 200, got
        _swap(w, w.report, _report(w.report_id, pid))
        out = [await _list(w, ANA), await _list(w, OWEN)]
        await _install(w, OWEN, pid)
        return [*out, await _list(w, ANA)]

    old, owner, moved = _run(w, go)
    assert old == MISS
    assert _titles(owner) == _titles(moved) == ["Screw"]


def test_r8_a_member_who_leaves_the_group_reads_nothing_at_the_next_call(apps) -> None:
    """The leave can also come while the door reads the body. Ana keeps B through its
    install for another group, so only the app A goes."""
    w = apps

    def leave() -> None:
        _admin(w, "DELETE FROM org_group_member m USING org_group g, app_user u WHERE "
                  "m.group_id = g.id AND m.user_id = u.id AND g.slug = :s AND u.email = :e",
               s=OPS.removeprefix("group:"), e=ANA)

    async def on_read() -> None:
        leave()

    async def go() -> list[tuple[int, Any]]:
        _admin(w, "INSERT INTO org_group_member (group_id, user_id, organization_id) SELECT "
                  "g.id, u.id, g.organization_id FROM org_group g, app_user u "
                  "WHERE g.slug = :s AND u.email = :e", s=ENG.removeprefix("group:"), e=ANA)
        await _install(w, BEN, w.report, ENG)
        return [await _list(w, ANA), await _list(w, ANA, on_read=on_read), await _list(w, ANA)]

    before, during, after = _run(w, go)
    assert _titles(before) == ["Bolt", "Nut"]
    assert during == after == MISS


@pytest.mark.parametrize("first", ["object", "export"])
def test_r8_an_export_that_appears_or_changes_during_the_body_read_never_runs(apps, first) -> None:
    """The first check names a read of an object of B, or the export of another app. The
    manifest changes while the door reads the body, and the second check then names an export
    that Ana can read. The call gets the refusal and no record. Mutation M11."""
    w = apps
    out: dict[str, Any] = {}

    async def go() -> None:
        mid = _mid()
        other = await _app(w, OWEN, _stock(mid, w.exports))
        await _roles(w, other, {"clerk": [ANA]})
        await _item(w, other, title="Screw", qty=1)
        old, new = _report(w.report_id, w.stock), _report(w.report_id, other)
        if first == "object":
            old["actions"][0]["uses"] = "object:note.list"
        _swap(w, w.report, old)

        async def on_read() -> None:
            _swap(w, w.report, new)

        out["first"] = await _list(w, ANA)
        out["changed"] = await _list(w, ANA, on_read=on_read)
        out["next"] = await _list(w, ANA)

    _run(w, go)
    assert out["first"][0] == 200, out["first"]
    assert _codes([out["changed"]]) == [(403, invoke.SOURCE_NOT_OPEN)]
    assert "Screw" not in json.dumps(out["changed"], default=str)
    assert _titles(out["next"]) == ["Screw"]  # the export itself is readable


#: A provider of the registry that no other suite names.
TALLY = f"mcp:tally-{uuid.uuid4().hex[:8]}"


def test_r8_an_app_that_waits_for_a_connection_of_the_member_gives_nothing(
        apps, monkeypatch) -> None:
    """App A needs a connection of the member. Ana and the owner of A have none, so B gets the
    one 404. The connection of Ana opens the read for Ana only. Mutation M12."""
    w = apps
    out: dict[str, Any] = {}

    async def reads(tag: str) -> None:
        out[tag] = [await _list(w, ANA),
                    await _door(w.a, ANA, w.report, "one", {"id": w.mine}), await _list(w, OWEN)]

    async def go() -> None:
        _swap(w, w.stock, {**_stock(w.stock_id, w.exports),
                           "connections": [{"name": TALLY, "as": "member"}]})
        monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", w.b)
        await reads("gate off")
        monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", w.a)
        await reads("unmet")
        _admin(w, "INSERT INTO integration_connections (organization_id, provider, owning_app, "
                  "scope_kind, member_email, status) VALUES (CAST(:o AS uuid), :p, "
                  "'integrations', 'member', :m, 'connected')", o=w.a, p=TALLY, m=ANA_LOW)
        await reads("met")

    try:
        _run(w, go)
    finally:
        _admin(w, "DELETE FROM integration_connections WHERE provider = :p", p=TALLY)
    assert [a[0] for a in out["gate off"]] == [200] * 3, out["gate off"]
    assert out["unmet"] == [MISS] * 3
    assert _titles(out["met"][0]) == ["Bolt", "Nut"] and out["met"][1][0] == 200
    assert out["met"][2] == MISS


SUM = {"name": "sum", "kind": "formula", "target": "total", "rounding": "half_up",
       "expr": {"fn": "add", "args": [{"ref": "salary"}, {"ref": "qty"}]}}


def _staff(mid: str, gives: list[str], *, level: str | None = None,
           rules: tuple[dict[str, Any], ...] = (SUM,)) -> dict[str, Any]:
    """App A with a salary and a total that is computed from it. *level* is the level of the
    salary, and *gives* the fields that the version exports."""
    salary = {"key": "salary", "type": "number", **({} if level is None else {"sensitivity": level})}
    return {"studio": 1, "id": mid, "name": "Staff", "purpose": "List the staff.",
            "objects": [{"name": "item", "rules": list(rules), "fields": [
                {"key": "title", "type": "text"}, {"key": "qty", "type": "number"}, salary,
                {"key": "total", "type": "number"}]}],
            "actions": [{"id": "find", "uses": "object:item.list"}],
            "exports": [{"object": "item", "fields": gives}] if gives else []}


async def _staff_app(w: Any, gives: list[str]) -> tuple[str, str]:
    """Version 1 with no level, installed for ``ops``, one record, and B reads it."""
    mid = _mid()
    pid = await _app(w, OWEN, _staff(mid, gives))
    w.person = await _item(w, pid, title="Kim", qty=1, salary=7100000000013)
    _swap(w, w.report, _report(w.report_id, pid))
    return mid, pid


@pytest.fixture
def levels_on(apps, monkeypatch):
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", apps.a)


def test_r8_a_level_that_comes_later_closes_the_field_for_an_older_install(apps, levels_on) -> None:
    """SHARE-2a. Ana reads through the install of version 1, which exports the salary. The
    level is stored by version 2. The owner reads a live version that exports it too, as a
    version of before the check. Mutation M6."""
    w = apps
    gives = ["title", "salary", "total"]

    async def go() -> dict[str, Any]:
        mid, pid = await _staff_app(w, gives)
        out: dict[str, Any] = {"before": await _list(w, ANA)}
        status, got = await _call("save_draft", w.a, OWEN, pid,
                                  payload=_staff(mid, gives, level="personal"))
        out["refused"] = (status, json.dumps(got))
        status, got = await _publish(w, OWEN, pid, _staff(mid, ["title"], level="personal"))
        assert status == 200, got
        # The stored level binds a manifest that leaves it out. Mutation M8.
        status, got = await _publish(w, OWEN, pid, _staff(mid, gives))
        out["stored"] = (status, json.dumps(got))
        _swap(w, pid, _staff(mid, gives))
        for who in (ANA, OWEN):
            out[who] = [await _list(w, who), await _door(w.a, who, w.report, "one", {"id": w.person})]
            for key in ("salary", "total", "nope"):
                bad = [await _list(w, who, {"filter": [{"field": key, "op": "gt", "value": 1}]}),
                       await _list(w, who, {"sort": {"field": key, "dir": "asc"}})]
                out[who, key] = json.dumps(bad).replace(key, "KEY")
        return out

    got = _run(w, go)
    data = {"title": "Kim", "salary": 7100000000013, "total": 7100000000014}
    assert [r["data"] for r in got["before"][1]["records"]] == [data]
    status, text = got["refused"]
    assert status == 422 and "is personal, so no export gives it" in text, text
    status, text = got["stored"]
    assert status == 409 and "Field `salary` of `item` is personal, so no export" in text, text
    assert "Field `total` of `item` is personal" in text
    for who in (ANA, OWEN):
        page, one = got[who]
        assert [r["data"] for r in page[1]["records"]] == [{"title": "Kim"}], who
        assert one[1]["record"]["data"] == {"title": "Kim"}, who
        assert got[who, "salary"] == got[who, "total"] == got[who, "nope"], who
        assert "[422, " in got[who, "nope"] and "query_field_unknown" in got[who, "nope"]


def test_r8_an_export_with_no_field_left_is_the_one_404(apps, levels_on) -> None:
    """SHARE-2a. The version 1 exports the salary only. The catalog drops the row too."""
    w = apps

    async def rows(pid: str) -> list[str]:
        async with tenant_session(w.a) as db:
            found = await app_exports.export_rows(db, member=ANA, org=str(w.a))
        return [r["id"] for r in found if pid in r["id"]]

    async def go() -> list[Any]:
        mid, pid = await _staff_app(w, ["salary"])
        out: list[Any] = [await _list(w, ANA), await rows(pid)]
        status, got = await _publish(w, OWEN, pid, _staff(mid, [], level="personal"))
        assert status == 200, got
        return [*out, await _list(w, ANA), await rows(pid),
                await _door(w.a, ANA, w.report, "one", {"id": w.person}),
                await _list(w, ANA, {"filter": [{"field": "salary", "op": "gt", "value": 1}]})]

    before, listed, after, gone, one, asked = _run(w, go)
    assert before[1]["records"][0]["data"] == {"salary": 7100000000013} and len(listed) == 2
    assert after == one == asked == MISS and gone == []


class _Counted:
    """The session with a log of each statement."""

    def __init__(self, db: Any) -> None:
        self.db, self.sql = db, []

    async def execute(self, statement: Any, *args: Any, **kw: Any) -> Any:
        self.sql.append(str(statement))
        return await self.db.execute(statement, *args, **kw)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.db, name)


def test_r8_the_catalog_reads_the_levels_of_each_app_in_two_statements(apps, levels_on) -> None:
    """Three apps hold an object ``item`` each, with other levels, and none gets the level of
    its neighbour. The catalog costs the same statements for 1 app and for 3. A field with
    no stored row counts as restricted. Mutations M9 and M10."""
    w = apps

    async def rows() -> tuple[set[str], int, int]:
        async with tenant_session(w.a) as real:
            db = _Counted(real)
            found = await app_exports.export_rows(db, member=ANA, org=str(w.a))
        fields = sum("FROM studio_object_fields" in q for q in db.sql)
        return {r["id"].split(":")[1].split(".")[0] for r in found}, len(db.sql), fields

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {"one": await rows()}
        for name in ("marked", "open"):
            mid = _mid()
            pid = await _app(w, OWEN, _staff(mid, ["salary"]))
            out[name] = pid
            if name == "marked":
                status, got = await _publish(w, OWEN, pid, _staff(mid, [], level="personal"))
                assert status == 200, got
        out["three"] = await rows()
        _admin(w, "DELETE FROM studio_object_fields f USING studio_objects o WHERE o.id = "
                  "f.object_id AND f.key = 'salary' AND o.package_id = CAST(:p AS uuid)",
               p=out["open"])
        out["gone"] = await rows()
        return out

    got = _run(w, go)
    (one, total, fields), (three, total3, fields3) = got["one"], got["three"]
    assert one == {w.stock} and three == {w.stock, got["open"]}
    assert got["gone"][0] == {w.stock}
    assert (total, fields) == (total3, fields3) and fields == 1


def test_r8_a_rule_that_a_later_version_dropped_still_hides_its_values(apps, levels_on) -> None:
    """SHARE-2a. Version 2 drops the formula, and version 3 marks the salary. The store then
    holds no link from the total to the salary, and the version 1 of Ana does. Mutation M7."""
    w = apps

    async def go() -> tuple[int, Any]:
        mid, pid = await _staff_app(w, ["title", "total"])
        for level in (None, "personal"):
            status, got = await _publish(w, OWEN, pid, _staff(mid, ["title"], level=level, rules=()))
            assert status == 200, got
        return await _list(w, ANA)

    assert [r["data"] for r in _run(w, go)[1]["records"]] == [{"title": "Kim"}]


@pytest.mark.parametrize("level", ["personal", "restricted"])
def test_r8_a_reveal_in_a_gives_no_sensitive_field_through_b(apps, levels_on, level) -> None:
    """Point 15 with SHARE-2b. Ana has a role in A that reveals the salary, so A shows it to her.
    App B still gets no salary and no total, for Ana, for Ben and for the owner of A. A filter or a
    sort on such a field gives the text of a field that does not exist. A screen of B with the direct
    proof (SHARE-2c) gets no more than a chat."""
    w = apps

    def doc(mid: str, gives: list[str], *, said: bool = True) -> dict[str, Any]:
        d = _staff(mid, gives, level=level)
        d["roles"] = ["hr", "plain"]
        d["objects"][0]["access"] = [{"role": "hr", "read": "all", "reveal": ["salary", "total"]},
                                     {"role": "plain", "read": "all"}]
        if not said:
            for f in d["objects"][0]["fields"]:
                f.pop("sensitivity", None)
        return d

    async def go() -> dict[str, Any]:
        mid = _mid()
        pid = await _app(w, OWEN, doc(mid, ["title"]))
        await _roles(w, pid, {"hr": [ANA], "plain": [BEN]})
        rid = await _item(w, pid, title="Kim", qty=1, salary=7100000000013)
        out: dict[str, Any] = {"own": await _write_door(w.a, ANA, pid, "find", {})}
        # A version that exports the two fields all the same, with its levels and with none.
        for said in (True, False):
            _swap(w, pid, doc(mid, ["title", "salary", "total"], said=said))
            _swap(w, w.report, _report(w.report_id, pid))
            for who in (ANA, BEN, OWEN):
                out[f"{said} {who}"] = [
                    await _list(w, who), await _door(w.a, who, w.report, "one", {"id": rid}),
                    await _write_door(w.a, who, w.report, "stock", {}),
                    await _write_door(w.a, who, w.report, "one", {"id": rid})]
                out[f"hint {said} {who}"] = [json.dumps([
                    await _list(w, who, {"filter": [{"field": key, "op": "gt", "value": 1}]}),
                    await _list(w, who, {"sort": {"field": key, "dir": "asc"}}),
                ]).replace(key, "KEY") for key in ("salary", "total", "nope")]
        return out

    got = _run(w, go)
    assert "7100000000013" in json.dumps(got.pop("own"), default=str)
    for key, answers in got.items():
        if key.startswith("hint"):
            assert len(set(answers)) == 1, (key, answers)
            continue
        assert [a[0] for a in answers] == [200] * 4, (key, answers)
        body = json.dumps(answers, default=str)
        assert "Kim" in body and "7100000000013" not in body and "7100000000014" not in body, (key, body)


def test_r8_an_app_reads_nothing_of_a_through_b(apps) -> None:
    """No chain. B has no object ``item`` and cannot export what it reads. An app C that
    names B gets the one 404, and C cannot publish it."""
    w = apps

    async def go() -> list[tuple[int, Any]]:
        chained = {**_report(w.report_id, w.stock),
                   "exports": [{"object": "item", "fields": ["title"]}]}
        refused = await _call("save_draft", w.a, BEN, w.report, payload=chained)
        cid = await _app(w, BEN, {**_report(_mid(), w.stock), "actions": []})
        c_doc = _report(_mid(), w.report)
        _swap(w, w.report, chained)
        _swap(w, cid, c_doc)
        return [refused, await _list(w, ANA, app=cid), await _list(w, BEN, app=cid)]

    refused, ana, ben = _run(w, go)
    assert refused[0] == 422, refused
    assert ana == ben == MISS


# ── Point 10: no save ───────────────────────────────────────────────────────


def test_r8_a_viewer_saves_nothing_in_an_app_that_reads_another_app(apps) -> None:
    """Point 10. Mutation M4. Ana is an editor of B. The next version of B drops the read,
    and the refusal stays, because an old tab can hold what the old version read. The owner
    of B saves."""
    w = apps
    body = {"data": {"text": "copy"}}
    plain = {**_report(w.report_id, w.stock),
             "actions": [{"id": "note_create", "uses": "object:note.create"}]}

    async def go() -> list[tuple[int, Any]]:
        await _roles(w, w.report, {"+editor": [ANA]})
        other = await _app(w, BEN, {**plain, "id": _mid()})
        await _roles(w, other, {"+editor": [ANA]})
        out = [await _write_door(w.a, ANA, other, "note_create", body),
               await _write_door(w.a, ANA, w.report, "note_create", body)]
        status, got = await _publish(w, BEN, w.report, plain)
        assert status == 200, got
        await _install(w, BEN, w.report)
        out.append(await _write_door(w.a, ANA, w.report, "note_create", body))
        out.append(await _write_door(w.a, BEN, w.report, "note_create", body))
        return out

    free, reads, after, owner = _run(w, go)
    assert free[0] == owner[0] == 200, (free, owner)
    assert _codes([reads, after]) == [(403, invoke.READ_ONLY)] * 2


# ── Point 12: the flag, the catalog and the publish ─────────────────────────


def test_r8_the_catalog_and_the_publish_follow_the_flag_and_the_author(apps, monkeypatch) -> None:
    """Point 12. The catalog holds an export for a member who reads A now, and a publish
    needs that row. With the flag off, the catalog holds none and the door refuses."""
    w = apps

    async def ids(email: str) -> set[str]:
        token = bind_tenant(w.a)
        try:
            rows = (await actions.list_actions(user=_user(w.a, email), app=None, modules=False,
                                               names=None))["actions"]
        finally:
            release_tenant(token)
        assert all(r["class"] == "A" for r in rows if r["source"] == "app_export")
        return {r["id"] for r in rows if r["source"] == "app_export"}

    async def go() -> dict[str, Any]:
        doc = _report(w.report_id, w.stock)
        out: dict[str, Any] = {"ana": await ids(ANA), "owen": await ids(OWEN),
                               "cat": await ids(CAT)}
        out["bin"] = await _publish(w, BEN, w.report, _report(w.report_id, w.stock, "bin"))
        status, got = await _call("create_package", w.a, CAT,
                                  payload={**doc, "id": _mid()})
        assert status == 200, got  # a draft may name it, and the publish decides
        out["cat publish"] = await _call("publish", w.a, CAT, str(got["package"]["id"]), payload={})
        out["self"] = await _call("save_draft", w.a, BEN, w.report,
                                  payload=_report(w.report_id, w.report, "note"))
        monkeypatch.setattr(get_settings(), "studio_app_exports_orgs", w.b)
        out["off"] = await ids(ANA)
        out["off door"] = [await _list(w, ANA), await _list(w, BEN)]
        out["off publish"] = await _publish(w, BEN, w.report, doc)
        return out

    got = _run(w, go)
    want = {f"app:{w.stock}.item.list", f"app:{w.stock}.item.get"}
    assert got["ana"] == got["owen"] == want and got["cat"] == got["off"] == set()
    for key in ("bin", "cat publish", "self", "off publish"):
        assert got[key][0] == 422, (key, got[key])
    assert "through an export" in json.dumps(got["self"][1])
    assert _codes(got["off door"]) == [(403, invoke.NOT_IN_CATALOG)] * 2


def test_r8_the_install_card_names_the_other_app_and_its_owner(apps) -> None:
    """Point 9. Ben can open A, so the consent answer names it with its owner. When he
    cannot, the answer holds no name, and the hash does not move."""
    w = apps

    async def read(email: str, pid: str) -> dict[str, Any]:
        from gateway.routes.studio import packages

        token = bind_tenant(w.a)
        try:
            return await packages.install_consent(pid, scope=OPS, user=_user(w.a, email, PUBLISHER))
        finally:
            release_tenant(token)

    async def go() -> list[dict[str, Any]]:
        out = [await read(BEN, w.report), await read(OWEN, w.stock)]
        _admin(w, "UPDATE apps SET paused_at = now() WHERE id = CAST(:p AS uuid)", p=w.stock)
        return [*out, await read(BEN, w.report)]

    b, a, paused = _run(w, go)
    assert b["consent"]["app_reads"] == [{"app": w.stock, "object": "item", "ops": ["get", "list"]}]
    assert b["apps"] == {w.stock: {"name": "Stock", "owner": OWEN}}
    assert a["consent"]["exports"] == [{"object": "item", "fields": sorted(GIVEN)}]
    assert a["apps"] == paused["apps"] == {}
    assert paused["consent_hash"] == b["consent_hash"]


# ── BRAIN-9c: the owner of A allows a copy ──────────────────────────────────

READ_ONLY = (403, invoke.READ_ONLY)


def _give(*fields: str, obj: str = "item", copy: bool = True) -> dict[str, Any]:
    """One entry of ``exports``, with the mark or with none."""
    return {"object": obj, "fields": list(fields or GIVEN), **({"copy": True} if copy else {})}


def _keeper(mid: str, *reads: tuple[str, str], core: str | None = None) -> dict[str, Any]:
    """App B: one object with a file field, and a list of each object of *reads*."""
    doc = _report(mid, reads[0][0] if reads else "", "item")
    doc["objects"][0]["fields"].append({"key": "scan", "type": "file"})
    doc["actions"] = [{"id": "note_create", "uses": "object:note.create"}, *(
        {"id": f"read{n}", "uses": f"app:{app}.{obj}.list"} for n, (app, obj) in enumerate(reads))]
    if core is not None:
        doc["actions"].append({"id": "core", "uses": core})
    return doc


def _version(w: Any, pid: str, version: int, doc: dict[str, Any]) -> None:
    """Put *doc* in one stored version of *pid*."""
    _admin(w, "UPDATE app_versions SET manifest = CAST(:d AS jsonb) WHERE version = :v AND "
              "app_id = CAST(:p AS uuid)", d=json.dumps(doc), p=pid, v=version)


async def _next(w: Any, owner: str, pid: str, doc: dict[str, Any], *, install: bool = False,
                scope: str = OPS) -> None:
    """One more version of *pid*, and the upgrade of the group install when *install*."""
    status, got = await _publish(w, owner, pid, doc)
    assert status == 200, got
    if install:
        await _install(w, owner, pid, scope)


async def _save(w: Any, email: str = ANA, pid: str = "") -> tuple[int, Any]:
    """One save in B at the real door. ``package.can`` and the check of an upload must say
    the same, because the three ask ``viewer.core_app``."""
    from gateway.routes.studio import files

    pid = pid or w.report
    status, got = await _write_door(w.a, email, pid, "note_create", {"data": {"text": "copy"}})
    seen, read = await _call("get_package", w.a, email, pid)
    assert seen == 200, read
    assert ("create" in read["package"]["can"]["note"]["verbs"]) is (status == 200), (status, read)
    token = bind_tenant(w.a)
    try:
        async with tenant_session(w.a) as db:
            fail, target = await files._may_upload(db, _user(w.a, email), files._Upload(
                org=str(w.a), member=email, package_id=pid, object_name="note", field="scan", name="a.png"))
    finally:
        release_tenant(token)
    assert (target is not None) is (status == 200), fail
    assert fail is None or (fail.outcome, fail.reason) == ("refused", invoke.READ_ONLY)
    return status, 200 if status == 200 else got["code"]


SAVED = (200, 200)


@pytest.fixture
def copies(apps, monkeypatch):
    """BRAIN-9c. Ana is an editor of B, which has a file field and reads the item of A. A
    exports the item with no mark, and the install of A has that version."""
    w = apps
    monkeypatch.setattr(get_settings(), "studio_file_upload_orgs", w.a)
    monkeypatch.setattr(get_settings(), "studio_core_reads_orgs", w.a)

    async def setup() -> None:
        await _next(w, BEN, w.report, _keeper(w.report_id, (w.stock, "item")), install=True)
        await _roles(w, w.report, {"+editor": [ANA, OWEN]})

    _run(w, setup)
    return w


async def _mark(w: Any, *entries: dict[str, Any], install: bool = True) -> None:
    """A publishes *entries*, and the group install takes the version."""
    await _next(w, OWEN, w.stock, _stock(w.stock_id, list(entries) or [_give()]), install=install)


def test_r8_a_member_saves_with_the_mark_and_not_with_none(copies) -> None:
    """Points 1 and 2. The door, ``package.can`` and the upload agree. Mutation C1:
    ``core_app`` answers True for each export."""
    w = copies

    async def go() -> list[Any]:
        none = await _save(w)
        await _mark(w)
        return [none, await _save(w), await _save(w, OWEN)]

    none, marked, owner_of_a = _run(w, go)
    assert none == READ_ONLY
    assert marked == owner_of_a == SAVED


def test_r8_a_version_with_no_mark_stops_the_next_save(copies) -> None:
    """Point 3. The install of A keeps the version with the mark. Mutation C2:
    ``core_app`` does not ask the live version."""
    w = copies

    async def go() -> list[Any]:
        await _mark(w)
        before = await _save(w)
        await _mark(w, _give(copy=False), install=False)
        after = await _save(w)
        await _mark(w, install=False)
        return [before, after, await _save(w)]

    assert _run(w, go) == [SAVED, READ_ONLY, SAVED]


def test_r8_one_unmarked_export_stops_the_save(copies) -> None:
    """Point 4. B reads two objects of A, and one entry has no mark. The owner of A
    follows the live version alone, so the test asks that person too. Mutation C3: ``any`` in
    place of ``all`` over the reads of ``copy_rule``."""
    w = copies

    async def go() -> list[Any]:
        await _mark(w, _give(), _give("code", obj="bin", copy=False))
        await _next(w, BEN, w.report, _keeper(w.report_id, (w.stock, "item"), (w.stock, "bin")),
                    install=True)
        one, owner = await _save(w), await _save(w, OWEN)
        await _mark(w, _give(), _give("code", obj="bin"))
        return [one, owner, await _save(w), await _save(w, OWEN)]

    assert _run(w, go) == [READ_ONLY, READ_ONLY, SAVED, SAVED]


def test_r8_an_old_version_of_b_that_read_an_unmarked_export_stops_the_save(copies) -> None:
    """Point 5. Version 2 of B read the bin. The live and installed version does not.
    Mutation C4: ``viewer.reads_outside`` asks the installed version only."""
    w = copies

    async def go() -> list[Any]:
        await _mark(w, _give(), _give("code", obj="bin", copy=False))
        await _next(w, BEN, w.report, _keeper(w.report_id, (w.stock, "item"), (w.stock, "bin")))
        await _next(w, BEN, w.report, _keeper(w.report_id, (w.stock, "item")), install=True)
        old = await _save(w)
        await _mark(w, _give(), _give("code", obj="bin"))
        return [old, await _save(w)]

    assert _run(w, go) == [READ_ONLY, SAVED]


def test_r8_a_field_that_an_old_version_exported_must_be_in_the_marked_entry(copies) -> None:
    """Point 6. Version 2 of A exported the cost. The marked entry leaves it out, and an old
    tab can hold it. The version of the member has the same field rule. Mutations C5 (drop the
    fields of the old versions) and C6 (drop the field rule of the install)."""
    w = copies

    async def go() -> list[Any]:
        await _mark(w, _give("title", "cost", copy=False))
        await _mark(w, _give("title", "qty", "margin"))
        left_out = await _save(w)
        await _mark(w, _give(*GIVEN, "cost"), install=False)
        # The live version holds each field now. The install does not.
        narrow = await _save(w)
        await _install(w, OWEN, w.stock)
        return [left_out, narrow, await _save(w)]

    assert _run(w, go) == [READ_ONLY, READ_ONLY, SAVED]


def test_r8_a_prepared_version_of_a_counts_from_the_press_on(copies) -> None:
    """STU-MCP S3d. A version of A that waits for a press gives one more field. No tab ran it,
    so it stops no save. From the press on, it does. Mutation: ``_COPY_TERMS_SQL`` reads each
    version -> red."""
    w = copies

    async def go() -> list[Any]:
        await _mark(w)
        _admin(w, "INSERT INTO app_versions SELECT (jsonb_populate_record(v, jsonb_build_object("
                  "'version', 99, 'prepared', true, 'manifest', CAST(:d AS jsonb)) || CASE WHEN to_jsonb(v) ? 'id' "
                  "THEN jsonb_build_object('id', gen_random_uuid()) ELSE '{}'::jsonb END)).* FROM app_versions v "
                  "WHERE v.app_id = CAST(:p AS uuid) AND v.version = 1",
               p=w.stock, d=json.dumps(_stock(w.stock_id, [_give(*GIVEN, "cost", copy=False)])))
        waits = await _save(w)
        _admin(w, "UPDATE app_versions SET prepared = false WHERE app_id = CAST(:p AS uuid) AND version = 99",
               p=w.stock)
        return [waits, await _save(w)]

    assert _run(w, go) == [SAVED, READ_ONLY]


def test_r8_a_rollback_of_a_follows_the_rule_of_its_version(copies) -> None:
    """BRAIN-9f. A goes back to an old version, as a restore does. The mark of the old version counts
    again, also for a member whose install follows. A field that a version between exported still
    stops the save. Mutation: ``rollback`` leaves the new version out of ``live_version`` -> red."""
    from gateway.studio import packages_store as store

    w = copies

    async def back(to: int) -> None:
        token = bind_tenant(w.a)
        try:
            async with tenant_session(w.a) as db:
                assert await store.rollback(db, OWEN, w.stock, to, catalog={}, author=store.NO_HISTORY)
        finally:
            release_tenant(token)
        await _install(w, OWEN, w.stock, OPS)

    async def go() -> list[Any]:
        said = [await _save(w)]  # Version 1 exports with no mark.
        await _mark(w)
        said.append(await _save(w))
        await back(1)
        said.append(await _save(w))
        await back(2)
        said.append(await _save(w))
        await _mark(w, _give(*GIVEN, "cost"))
        said.append(await _save(w))
        await back(2)
        said.append(await _save(w))
        return said

    assert _run(w, go) == [READ_ONLY, SAVED, READ_ONLY, SAVED, SAVED, READ_ONLY]


@pytest.mark.parametrize("core", ["crm.list_deals", "projects.list_tasks"])
@pytest.mark.parametrize("old", [False, True], ids=["now", "old version"])
def test_r8_a_mark_opens_no_app_that_reads_the_core(copies, core, old) -> None:
    """Point 7. Each export has the mark, and B reads the CRM or the tasks too, in the
    installed version or in an old one. Mutation C7: ``core_app`` does not ask ``reads.core``."""
    w = copies
    mine = (w.stock, "item")

    async def go() -> list[Any]:
        await _mark(w)
        before = await _save(w)
        await _next(w, BEN, w.report, _keeper(w.report_id, mine))
        _version(w, w.report, 3 if old else 2, _keeper(w.report_id, mine, core=core))
        return [before, await _save(w)]

    assert _run(w, go) == [SAVED, READ_ONLY]


def _apps(w: Any, change: str, **params: Any) -> None:
    """Change the row of A, also a column that a trigger holds."""
    from sqlalchemy import text

    with w.p.admin_engine.begin() as c, triggers_off(c, "apps"):
        c.execute(text(f"UPDATE apps SET {change} WHERE id = CAST(:p AS uuid)"), {"p": w.stock, **params})


def test_r8_an_app_a_that_does_not_run_stops_the_save(copies) -> None:
    """Point 8. A is paused, archived, has no live version, is no manifest app, is of another
    org or is deleted. The pause and the archive hide the install, so only the live read can
    refuse. Mutations: C8 drops the pause of the statement, C9 the archive and C10b the format.
    C10 takes the newest version when none is live. C12 counts an app with no row as open."""
    w = copies

    async def go() -> dict[str, Any]:
        await _mark(w)
        out: dict[str, Any] = {"first": await _save(w)}
        for tag, column, off in (("paused", "paused_at", "now()"), ("archived", "status", "'archived'"),
                                 ("no live version", "live_version", "NULL"),
                                 ("no manifest app", "format", "'code'")):
            old = _one(w, f"SELECT {column} FROM apps WHERE id = CAST(:p AS uuid)", p=w.stock)
            _apps(w, f"{column} = {off}")
            out[tag] = await _save(w)
            _apps(w, f"{column} = :old", old=old)
            out[f"{tag}, back"] = await _save(w)
        # The same marked export, in the org B.
        status, got = await _call("create_package", w.b, ZED, payload=_stock(_mid(), [_give()]))
        assert status == 200, got
        theirs = str(got["package"]["id"])
        assert (await _call("publish", w.b, ZED, theirs, payload={}))[0] == 200
        for tag, pid in (("another org", theirs), ("ghost", str(uuid.uuid4()))):
            _swap(w, w.report, _keeper(w.report_id, (pid, "item")))
            out[tag] = await _save(w)
        _swap(w, w.report, _keeper(w.report_id, (w.stock, "item")))
        out["last"] = await _save(w)
        _admin(w, "DELETE FROM apps WHERE id = CAST(:p AS uuid)", p=w.stock)
        out["deleted"] = await _save(w)
        return out

    got = _run(w, go)
    open_ = {"first", "last", *(k for k in got if k.endswith(", back"))}
    assert len(open_) == 6
    assert {k for k, v in got.items() if v == SAVED} == open_, got
    assert {v for k, v in got.items() if k not in open_} == {READ_ONLY}


def test_r8_the_statement_of_the_versions_names_the_bound_org(copies) -> None:
    """R5. As the superuser, so only the org in the statement keeps the app of org B out."""
    from types import SimpleNamespace

    from gateway.studio import packages_store

    w = copies

    async def setup() -> str:
        await _mark(w)
        status, got = await _call("create_package", w.b, ZED, payload=_stock(_mid(), [_give()]))
        assert status == 200, got
        assert (await _call("publish", w.b, ZED, str(got["package"]["id"]), payload={}))[0] == 200
        return str(got["package"]["id"])

    theirs = _run(w, setup)
    top = SimpleNamespace(p=SimpleNamespace(admin_engine=w.p.admin_engine, app_url=w.p.admin_engine.url))

    async def go() -> set[str]:
        async with tenant_session(w.a) as db:
            return set(await packages_store.copy_terms(db, {w.stock, theirs}))

    assert _run(top, go) == {w.stock}


def test_r8_with_the_flag_off_the_strict_rule_holds(copies, monkeypatch) -> None:
    """Point 9. Mutation C13: ``core_app`` does not ask the flag."""
    w = copies

    async def go() -> list[Any]:
        await _mark(w)
        out = [await _save(w)]
        for value in ("", w.b, "*"):
            monkeypatch.setattr(get_settings(), "studio_app_exports_orgs", value)
            out.append(await _save(w))
        return out

    assert _run(w, go) == [SAVED, READ_ONLY, READ_ONLY, SAVED]


def test_r8_the_mark_waits_for_the_approval_of_the_install(copies) -> None:
    """Point 12. The live version has the mark. The install of the member does not, until its
    upgrade. The owner of A reads the live version and needs no install. Mutation C14:
    ``core_app`` does not ask the install. Mutation C15: it asks the install of the owner too."""
    w = copies

    async def go() -> list[Any]:
        await _mark(w, install=False)
        old, owner = await _save(w), await _save(w, OWEN)
        await _install(w, OWEN, w.stock)
        return [old, owner, await _save(w)]

    assert _run(w, go) == [READ_ONLY, SAVED, SAVED]


def test_r8_a_member_with_no_install_of_a_follows_the_live_version(copies) -> None:
    """Point 13. Cat is in a group with B and with no A. Mutation C16: an app with no install
    of the member counts as closed."""
    w = copies

    async def go() -> list[Any]:
        await _install(w, BEN, w.report, ENG)
        async with tenant_session(w.a) as db:
            found = await host_store.install_at_scope(
                db, app_id=w.report, scope_kind="group", scope_subject=ENG)
            await host_store.set_role_map(db, install_id=found.id, role_map={"+editor": [CAT]})
        none = await _save(w, CAT)
        await _mark(w, install=False)
        marked = await _save(w, CAT)
        await _mark(w, _give(copy=False), install=False)
        return [none, marked, await _save(w, CAT)]

    assert _run(w, go) == [READ_ONLY, SAVED, READ_ONLY]


@pytest.mark.parametrize("stored", [False, True], ids=["left out", "still in the entry"])
def test_r8_a_field_that_holds_a_level_now_stops_the_save(copies, levels_on, stored) -> None:
    """Point 14. Version 1 of A exported the salary and the total. A later version marks the
    salary, so the entry cannot hold the two, and an old tab can. *stored*: a version that still
    exports them, as one of before the check, is closed by the stored level. Mutation C17:
    ``copy_terms`` gives no level."""
    w = copies
    gives = ["title", "salary", "total"]

    async def go() -> list[Any]:
        mid = _mid()
        pid = await _app(w, OWEN, {**_staff(mid, gives), "exports": [_give(*gives)]})
        _swap(w, w.report, _keeper(w.report_id, (pid, "item")))
        before = await _save(w)
        doc = {**_staff(mid, ["title"], level="personal"), "exports": [_give("title")]}
        await _next(w, OWEN, pid, doc, install=True)
        if stored:
            _swap(w, pid, {**_staff(mid, gives), "exports": [_give(*gives)]})
        return [before, await _save(w)]

    assert _run(w, go) == [SAVED, READ_ONLY]


def test_r8_three_apps_are_one_statement(copies) -> None:
    """Point 16. The check costs the same for one app and for three, and one statement reads
    the versions of the three. A viewer with no role that writes costs none. Mutations C18 (one
    call for each app) and C19 (the package read does not ask the roles first)."""
    from gateway.package_host import viewer

    w = copies

    async def check() -> tuple[bool, int, int]:
        token = bind_tenant(w.a)
        try:
            async with tenant_session(w.a) as real:
                app = await viewer.installed_app(real, viewer=ANA, app_id=w.report)
                assert app is not None
                db = _Counted(real)
                core = await viewer.core_app(db, app, ANA)
        finally:
            release_tenant(token)
        return core, len(db.sql), sum("copy_terms" in q for q in db.sql)

    async def go() -> list[Any]:
        await _mark(w)
        one = await check()
        mids = [_mid(), _mid()]
        more = [await _app(w, OWEN, _stock(mid, [_give()])) for mid in mids]
        reads = [(pid, "item") for pid in (w.stock, *more)]
        await _next(w, BEN, w.report, _keeper(w.report_id, *reads), install=True)
        three = await check()
        await _next(w, OWEN, more[1], _stock(mids[1], [_give(copy=False)]))
        return [one, three, await check()]

    one, three, closed = _run(w, go)
    assert one == three and one[0] is False and one[2] == 1
    assert closed[0] is True and closed[2] == 1 and closed[1] < three[1]


def test_r8_a_viewer_who_writes_nothing_costs_no_read_of_a(copies, monkeypatch) -> None:
    """The trap of the row. Mutation C19: ``get_package`` asks ``core_app`` for each viewer."""
    from gateway.package_host import viewer

    w = copies
    asked: list[Any] = []
    real = viewer.core_app

    async def spy(db: Any, app: Any, member: Any) -> bool:
        asked.append(member)
        return await real(db, app, member)

    monkeypatch.setattr(viewer, "core_app", spy)

    async def go() -> list[Any]:
        await _mark(w)
        await _roles(w, w.report, {"clerk": [ANA], "+editor": [OWEN]})
        out = [await _save(w), list(asked)]
        await _save(w, OWEN)
        return out

    refused, none = _run(w, go)
    assert refused == READ_ONLY and none == []
    assert set(asked) == {OWEN}


def test_r8_the_answer_to_the_viewer_names_nothing_of_a(copies) -> None:
    """The refusal and the answer of the package read hold no id, name or field of A beside the
    ``uses`` of the manifest of B, and a refusal is the same text for each reason."""
    w = copies

    async def go() -> list[Any]:
        out = []
        for entry in (_give(copy=False), _give("title")):
            await _mark(w, entry)
            out.append(await _write_door(w.a, ANA, w.report, "note_create", {"data": {"text": "x"}}))
        _admin(w, "UPDATE apps SET paused_at = now() WHERE id = CAST(:p AS uuid)", p=w.stock)
        out.append(await _write_door(w.a, ANA, w.report, "note_create", {"data": {"text": "x"}}))
        return out

    answers = _run(w, go)
    assert answers[0] == answers[1] == answers[2] and answers[0][0] == 403
    text = json.dumps(answers)
    for secret in (w.stock, "Stock", "item", *GIVEN):
        assert secret not in text


def test_r8_the_role_check_says_for_each_person_what_the_door_says(copies) -> None:
    """SHARE-1c-3a. Ana and Cat get the same role on one card. Ana holds an older version of A,
    and Cat holds none. So ``core`` is true for Ana only, and the top ``core`` knows no person.
    The upgrade of A opens the app for Ana, and it moves the hash. A team and everyone have no
    ``core``. Mutation: the row takes the ``core`` of ``role_facts``."""
    from gateway.routes.studio import packages

    from tests.unit.test_studio_package_viewer_r8 import _Request

    w = copies

    async def route(name: str, body: dict[str, Any]) -> dict[str, Any]:
        token = bind_tenant(w.a)
        try:
            return await getattr(packages, name)(
                w.solo, request=_Request(body), user=_user(w.a, BEN, PUBLISHER))
        finally:
            release_tenant(token)

    async def check(*people: str) -> dict[str, Any]:
        got = await route("check_install_roles", {
            "scope": "private", "act": "give", "role": "+editor", "people": list(people)})
        assert w.stock not in json.dumps(got)
        return got

    async def go() -> list[Any]:
        w.solo = await _app(w, BEN, _keeper(_mid(), (w.stock, "item")), scope=None)
        await _mark(w, install=False)
        await route("share_package", {"people": [ANA, CAT]})
        first = await check(ANA, CAT)
        await route("set_install_roles", {"scope": "private", "role_map": first["role_map"],
                                          "based_on": first["map_hash"]})
        doors = [await _save(w, ANA, w.solo), await _save(w, CAT, w.solo)]
        wide, old = await check(OPS, "org"), await check(ANA, CAT)
        await _install(w, OWEN, w.stock)
        return [first, wide, old, await check(ANA, CAT), doors, await _save(w, ANA, w.solo)]

    first, wide, old, new, doors, after = _run(w, go)
    assert {p["subject"]: p["core"] for p in first["people"]} == {ANA_LOW: True, CAT: False}
    assert first["core"] is False and all(p["in_scope"] for p in first["people"])
    # SHARE-1c-3b: the card of a team or of everyone then says that a member can still be refused.
    assert first["reads_apps"] is True and wide["reads_apps"] is True
    assert doors == [READ_ONLY, SAVED]
    assert [p["core"] for p in wide["people"]] == [None, None]
    assert {p["subject"]: p["core"] for p in new["people"]} == {ANA_LOW: False, CAT: False}
    assert new["map_hash"] == old["map_hash"] and new["roles_hash"] != old["roles_hash"]
    assert after == SAVED


def test_r8_the_share_check_and_the_role_facts_say_what_the_door_says(copies, monkeypatch) -> None:
    """The card of a share says that a person saves, for each person apart: Ana holds an older
    version of A, and Cat holds none. The facts of the roles name no person, so the live version
    alone decides. Mutation C20: ``share_check`` asks for one person and uses it for the next.
    Mutation C21: ``role_facts`` gives the strict rule. The check starts no type lookup of
    asyncpg, as ``test_studio_share_check_r8.py`` says. Mutation C22: ``uuid[]`` in the
    statement of ``copy_terms``."""
    asyncpg = pytest.importorskip("asyncpg")
    from gateway.routes.studio import packages

    from tests.unit.test_studio_package_viewer_r8 import _Request

    w = copies
    lookups: list[Any] = []
    real = asyncpg.Connection._introspect_types

    async def spy(self: Any, typeoids: Any, timeout: Any) -> Any:
        lookups.append(typeoids)
        return await real(self, typeoids, timeout)

    async def said() -> tuple[dict[str, bool], bool, list[str]]:
        token = bind_tenant(w.a)
        try:
            card = await packages.check_share(w.solo, request=_Request(
                {"people": [ANA, CAT], "act": "share"}), user=_user(w.a, BEN, PUBLISHER))
            facts = await packages.read_install_roles(package_id=w.solo, scope="private",
                                                      user=_user(w.a, BEN, PUBLISHER))
        finally:
            release_tenant(token)
        # SHARE-3a-2b: no role helps exactly the person who cannot save here, and the card names
        # that the app reads another app, with no name of it.
        assert {p["email"]: p["core"] for p in card["people"]} == {
            p["email"]: not p["can_save"] for p in card["people"]}
        assert card["reads_apps"] is True and w.stock not in json.dumps(card)
        return ({p["email"]: p["can_save"] for p in card["people"]}, facts["core"],
                facts["can"]["+editor"]["note"]["verbs"])

    async def go() -> list[Any]:
        w.solo = await _app(w, BEN, _keeper(_mid(), (w.stock, "item")), scope=None)
        async with tenant_session(w.a) as db:
            found = await host_store.install_at_scope(
                db, app_id=w.solo, scope_kind="private", scope_subject=BEN)
            assert found is not None
            await host_store.set_role_map(db, install_id=found.id, role_map={"+editor": ["org"]})
        out = [await said()]
        await _mark(w, install=False)
        out.append(await said())
        await _install(w, OWEN, w.stock)
        out.append(await said())
        token = bind_tenant(w.a)
        try:
            await packages.share_package(w.solo, request=_Request({"people": [ANA, CAT]}),
                                         user=_user(w.a, BEN, PUBLISHER))
        finally:
            release_tenant(token)
        return [*out, await _save(w, ANA, w.solo), await _save(w, CAT, w.solo)]

    none, live, both, ana, cat = _run(w, go)
    # New connections, because one that did the lookup before does not do it again.
    monkeypatch.setattr(asyncpg.Connection, "_introspect_types", spy)
    assert _run(w, said) == both
    assert none == ({ANA_LOW: False, CAT: False}, True, [])
    assert live == ({ANA_LOW: False, CAT: True}, False, ["create"])
    assert both == ({ANA_LOW: True, CAT: True}, False, ["create"])
    assert ana == cat == SAVED
    assert lookups == []
