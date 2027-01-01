"""BRAIN-12c (task 7257): the command that repairs the app links of older CRM merges, on a
real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-12.md``, "12c, the design". The merge of
today is ``test_crm_merge_studio_links_r8.py``. The databases come from ``scripts/dev_db.sh
--export``: ``CUSTOMER_CONSOLE_DATABASE_URL`` and ``TENANT_LADDER_DATABASE_URL``. Without
them each test here SKIPS, and a skip is not a pass.

⚠️ No test binds a tenant around the command. A command has none in its context.
"""

from __future__ import annotations

import contextlib
import importlib.util
import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from gateway.routes.crm import merge_links_repair as job
from gateway.routes.crm import recycle
from gateway.studio import objects_store
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_merge_r8 import _merge, _undo, ms  # noqa: F401
from tests.unit.test_crm_merge_studio_links_r8 import (
    FIELD,
    TABLE,
    _app,
    _co,
    _data,
    _history,
    _hot,
    _name,
    _one,
    _put,
    apps,  # noqa: F401
)
from tests.unit.test_crm_product_r8 import _app_dsn
from tests.unit.test_crm_recycle_r8 import _bin, _clean, _make, _run, ns  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = _ROOT / "scripts" / "crm_merge_links_repair.py"
CO = "organizations"


def _script() -> Any:
    spec = importlib.util.spec_from_file_location("crm_merge_links_repair", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def flag(monkeypatch):
    def put(value: str) -> None:
        monkeypatch.setattr(get_settings(), "crm_merge_app_links_orgs", value, raising=False)

    return put


@pytest.fixture
def old(apps, flag):  # noqa: F811
    """The CRM of two orgs with the flag off, as before the flip."""
    flag("")
    return apps


async def _repair(p: Any, org: str, *, apply: bool = True) -> job.Report:
    async with tenant_engine_scope(_app_dsn(p)):
        return await job.run(org, apply=apply, pause_s=0)


async def _old_merge(p: Any, flag: Any, org: str, slug: str, kept: str, gone: str) -> str:
    """A merge of before the flip. The flag is on after it. It gives the id for the Undo."""
    flag("")
    done = await _merge(p, org, slug, kept, gone)
    flag("*")
    return done["change_id"]


def _everything(p: Any) -> dict[str, Any]:
    """Each row that the command can change, with its times."""
    return {t: _run(p, f"SELECT to_jsonb(t)::text FROM {t} t ORDER BY 1") for t in (
        "studio_records", "studio_record_hot", "studio_record_changes", "crm_deleted_records",
        "crm_merged_ids", "crm_change_log")}


def _moved(p: Any, org: str, gone: str) -> list[dict[str, Any]]:
    """The app part of the trace of the merge that took *gone* away."""
    [[merged]] = _run(p, "SELECT merged FROM crm_deleted_records WHERE organization_id = "
                         "CAST(:o AS uuid) AND record_id = CAST(:g AS uuid)", o=org, g=gone)
    return [m for m in merged["moved"] if m["t"] == "studio_records"]


def _age(p: Any, org: str, gone: str) -> None:
    _run(p, "UPDATE crm_deleted_records SET deleted_at = now() - interval '40 days' WHERE "
            "organization_id = CAST(:o AS uuid) AND record_id = CAST(:g AS uuid)", o=org, g=gone)


async def _ok_undo(p: Any, org: str, change: str) -> None:
    r = await _undo(p, org, change)
    assert r.status_code == 200, r.text


# ── Static ──────────────────────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_merge_links_repair_r8.py" in r8_lists.must_run()


def test_the_script_opens_no_session_and_names_no_table() -> None:
    src = _SCRIPT.read_text(encoding="utf-8")
    for word in ("crm_deleted_records", "crm_merged_ids", "studio_records", "create_engine",
                 "tenant_session", "asyncpg", "text("):
        assert word not in src, word


def test_a_chain_runs_from_its_first_merge() -> None:
    """The time can say the opposite, also with a mix of the two sources. Mutations: sort by
    the time only; the later merge first."""
    day = datetime(2026, 12, 1, tzinfo=UTC)

    def m(gone: str, kept: str, days: int) -> recycle.OldMerge:
        return recycle.OldMerge(CO, gone, kept, day + timedelta(days=days))

    ab, bc, xc, yc, dead = m("a", "b", 9), m("b", "c", 1), m("x", "c", 5), m("y", "c", 3), \
        m("p", "q", 0)
    live = {(CO, g): "c" for g in "abxy"}
    assert job.in_order([xc, bc, dead, yc, ab], live) == [ab, bc, yc, xc]


def test_the_time_of_a_merge() -> None:
    took = datetime(2026, 12, 1, tzinfo=UTC)
    said = took + timedelta(hours=1)
    assert recycle._made_at(said.isoformat(), took) == said
    for odd in (None, "", "yesterday", "2026-12-01T10:00:00"):
        assert recycle._made_at(odd, took) == took


def test_the_options(monkeypatch, capsys) -> None:
    script, seen = _script(), []

    async def run(org: str, **kw: Any) -> int:
        seen.append((org, kw["apply"]))
        return 0

    async def count_all() -> int:
        seen.append("all")
        return 0

    monkeypatch.setattr(script, "run", run)
    monkeypatch.setattr(script, "count_all", count_all)
    org = str(uuid.uuid4())
    for bad in ([], ["--org", org, "--list"], ["--org", org, "--all"]):
        with pytest.raises(SystemExit):
            script.main(bad)
    for refused in (["--all", "--apply"], ["--list", "--apply"], ["--org", "not-a-uuid"],
                    ["--org", org, "--pause", "-1"]):
        assert script.main(refused) == 2
    assert seen == []
    assert [script.main(a) for a in (["--org", org], ["--org", org, "--apply"], ["--all"])] == [0] * 3
    assert seen == [(org, False), (org, True), "all"]


# ── The repair and the Undo ─────────────────────────────────────────────────


@_DB_GATE
@pytest.mark.parametrize("slug", ["leads", "contacts", "organizations"])
async def test_r8_an_old_merge_is_repaired_and_its_undo_works(old, flag, slug) -> None:
    """Also a second run, which changes nothing. Mutations: no trace; the reads of `recycle`
    take the org of the context."""
    o, key = old.org_a, FIELD[slug]
    app = await _app(old, o, _name())
    kept, gone = _make(old, o, TABLE[slug]), _make(old, o, TABLE[slug])
    rid = await _put(app, **{key: _one(gone)})
    change = await _old_merge(old, flag, o, slug, kept, gone)
    assert _data(old, rid)[key] == _one(gone), "the fault"
    told = await _repair(old, o)
    assert (told.total, told.touched, dict(told.records), told.whole) == (1, 1, {slug: 1}, True)
    assert _data(old, rid)[key] == _one(kept)
    op, actor, changes, via = _history(old, rid)[-1]
    assert (op, actor, via) == ("update", job.ACTOR, None)
    assert changes == {key: {"old": _one(gone), "new": _one(kept)}}
    was = _everything(old)
    assert (await _repair(old, o)).total == 0
    assert _everything(old) == was
    await _ok_undo(old, o, change)
    assert _data(old, rid)[key] == _one(gone) and _bin(old, o) == 0


@_DB_GATE
async def test_r8_a_list_the_alias_and_a_hot_field(old, flag) -> None:
    """A list with the record two times is one app record in the count and in the apply."""
    o = old.org_a
    app, kept, gone, third = await _app(old, o, _name()), *(_co(old, o) for _ in range(3))
    rid = await _put(app, customer=_one(gone), payer=_one(gone),
                     parties=[_one(gone), _one(third), _one(gone)])
    was = _data(old, rid)
    change = await _old_merge(old, flag, o, CO, kept, gone)
    counted = await _repair(old, o, apply=False)
    told = await _repair(old, o)
    assert counted.total == told.total == 1 and told.no_room == 0
    now = _one(kept)
    assert _data(old, rid) == {"title": "C", "customer": now, "payer": now,
                               "parties": [now, _one(third), now]}
    assert _hot(old, rid) == [kept]
    await _ok_undo(old, o, change)
    assert _data(old, rid) == was and _hot(old, rid) == [gone]


@_DB_GATE
async def test_r8_a_count_writes_nothing_and_needs_no_flag(old, flag, capsys, monkeypatch) -> None:
    """Mutations: no READ ONLY; `count_all` asks for the flag; an id in the output."""
    o = old.org_a
    app, kept, gone = await _app(old, o, _name()), _co(old, o, "Keepworthy"), _co(old, o, "Gonewell")
    rid = await _put(app, customer=_one(gone))
    await _old_merge(old, flag, o, CO, kept, gone)
    flag("")
    was, modes = _everything(old), []
    count = objects_store.count_core_links

    async def seen(db: Any, *args: Any) -> Any:
        modes.append((await db.execute(text("SHOW transaction_read_only"))).scalar())
        return await count(db, *args)

    monkeypatch.setattr(objects_store, "count_core_links", seen)
    script = _script()
    capsys.readouterr()  # the log lines of the merge
    async with tenant_engine_scope(_app_dsn(old)):
        assert await script.run(o, apply=False, pause_s=0) == 0
        one = capsys.readouterr().out
        assert await script.count_all() == 0
        each = capsys.readouterr().out
        assert await script.list_organizations() == 0
        assert o in capsys.readouterr().out
    assert _everything(old) == was and set(modes) == {"on"}
    assert "App records to move: 1, from 1 merges" in one and "Nothing changed" in one
    assert o in each and old.org_b not in each and "app records to move: 1." in each
    flag("*")
    async with tenant_engine_scope(_app_dsn(old)):
        assert await script.run(o, apply=True, pause_s=0) == 0
    done = capsys.readouterr().out
    assert "App records moved: 1" in done and "Nothing changed" not in done
    for out in (one, each, done):
        assert [w for w in (kept, gone, rid, "Keepworthy", "Gonewell") if w in out] == [], out


@_DB_GATE
@pytest.mark.parametrize("second_is_new", [False, True])
async def test_r8_a_chain_and_both_undos(old, flag, second_is_new) -> None:
    """A into B, then B into C. With *second_is_new* the second merge is after the flip, so
    it has no link of its own before the first one is repaired. Mutation: count all merges
    before the first one moves."""
    o = old.org_a
    app, a, b, c = await _app(old, o, _name()), *(_co(old, o) for _ in range(3))
    ra, rb = await _put(app, customer=_one(a)), await _put(app, customer=_one(b))
    first = await _old_merge(old, flag, o, CO, b, a)
    if second_is_new:
        second = (await _merge(old, o, CO, c, b))["change_id"]
    else:
        second = await _old_merge(old, flag, o, CO, c, b)
    # The time of the row can say the opposite: it is the start of the transaction.
    _run(old, "UPDATE crm_deleted_records SET deleted_at = now() WHERE record_id = "
              "CAST(:a AS uuid)", a=a)
    assert (await _repair(old, o)).whole
    assert _data(old, ra)["customer"] == _data(old, rb)["customer"] == _one(c)
    await _ok_undo(old, o, second)
    assert _data(old, ra)["customer"] == _data(old, rb)["customer"] == _one(b)
    await _ok_undo(old, o, first)
    assert (_data(old, ra)["customer"], _data(old, rb)["customer"]) == (_one(a), _one(b))


@_DB_GATE
@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
@pytest.mark.parametrize("second_is_new", [False, True])
async def test_r8_two_merges_into_one_record(old, flag, second_is_new, order) -> None:
    """A and B into K, the second one before or after the flip, and the Undos in each order."""
    o = old.org_a
    app, k, a, b = await _app(old, o, _name()), *(_co(old, o) for _ in range(3))
    ra, rb = await _put(app, customer=_one(a)), await _put(app, customer=_one(b))
    both = await _put(app, parties=[_one(a), _one(b), _one(k)])
    changes = [await _old_merge(old, flag, o, CO, k, a)]
    if second_is_new:
        changes.append((await _merge(old, o, CO, k, b))["change_id"])
    else:
        changes.append(await _old_merge(old, flag, o, CO, k, b))
    assert (await _repair(old, o)).whole
    assert [v["id"] for v in _data(old, both)["parties"]] == [k, k, k]
    for n in order:
        await _ok_undo(old, o, changes[n])
    assert (_data(old, ra)["customer"], _data(old, rb)["customer"]) == (_one(a), _one(b))
    assert sorted(v["id"] for v in _data(old, both)["parties"]) == sorted([a, b, k])


@_DB_GATE
async def test_r8_a_second_repair_adds_to_the_same_entry(old, flag) -> None:
    """A link to the record that is gone can come after the first repair, by an old backup.
    Two entries of one field would give the Undo two rows. Mutation: append the item."""
    o = old.org_a
    app, kept, gone = await _app(old, o, _name()), _co(old, o), _co(old, o)
    one, two = await _put(app, customer=_one(gone)), await _put(app, customer=_one(kept))
    change = await _old_merge(old, flag, o, CO, kept, gone)
    assert (await _repair(old, o)).total == 1
    _run(old, "UPDATE studio_records SET data = data || CAST(:d AS jsonb) WHERE id = "
              "CAST(:r AS uuid)", d=json.dumps({"customer": _one(gone)}), r=two)
    assert (await _repair(old, o)).total == 1
    [entry] = _moved(old, o, gone)
    assert sorted(entry["ids"]) == sorted([one, two]) and entry["c"] == "customer"
    await _ok_undo(old, o, change)
    assert _data(old, one)["customer"] == _data(old, two)["customer"] == _one(gone)


@_DB_GATE
async def test_r8_a_merge_that_only_the_pair_holds(old, flag) -> None:
    """The cleanup took the row of A into B. B into C is still in the bin, and older than 30
    days. Mutations: no read of the pairs; the read asks for 30 days."""
    o = old.org_a
    app, a, b, c = await _app(old, o, _name()), *(_co(old, o) for _ in range(3))
    rid = await _put(app, customer=_one(a))
    await _old_merge(old, flag, o, CO, b, a)
    _age(old, o, a)
    await _clean(old, o)
    assert _bin(old, o) == 0
    await _old_merge(old, flag, o, CO, c, b)
    _age(old, o, b)
    assert (await _repair(old, o)).whole
    assert _data(old, rid)["customer"] == _one(c)
    [entry] = _moved(old, o, b)
    assert entry["ids"] == [rid], "the part of the second merge"
    assert _run(old, "SELECT gone_id::text, kept_id::text FROM crm_merged_ids WHERE "
                     "organization_id = CAST(:o AS uuid)", o=o) == [(a, b)]


# ── What stays ──────────────────────────────────────────────────────────────


@_DB_GATE
async def test_r8_what_the_command_leaves(old, flag) -> None:
    """A chain with no live end, a record that is live again, an append-only record, a record
    with no room, and the other org. None of them is a fault."""
    o, other = old.org_a, old.org_b
    app, far = await _app(old, o, _name()), await _app(old, other, _name())
    k1, dead, k2, back, k3, gone = (_co(old, o) for _ in range(6))
    fk, fg = _co(old, other), _co(old, other)
    to_dead, to_back = await _put(app, customer=_one(dead)), await _put(app, customer=_one(back))
    fixed = await _put(app, "ledger", customer=_one(gone))
    full, there = await _put(app, customer=_one(gone)), await _put(far, customer=_one(fg))
    await _old_merge(old, flag, o, CO, k1, dead)
    await _old_merge(old, flag, o, CO, k2, back)
    await _old_merge(old, flag, o, CO, k3, gone)
    await _old_merge(old, flag, other, CO, fk, fg)
    _run(old, "DELETE FROM crm_companies WHERE id = CAST(:k AS uuid)", k=k1)
    _run(old, "INSERT INTO crm_companies (id, organization_id, name) VALUES (CAST(:b AS uuid), "
              "CAST(:o AS uuid), 'Back')", b=back, o=o)
    # The id with no dashes is shorter, so the full spelling has no room.
    room = objects_store.MAX_RECORD_BYTES
    _run(old, "UPDATE studio_records SET data = jsonb_build_object('customer', "
              "jsonb_build_object('id', CAST(:h AS text)), 'title', '') WHERE id = "
              "CAST(:r AS uuid)", h=uuid.UUID(gone).hex, r=full)
    _run(old, "UPDATE studio_records SET data = data || jsonb_build_object('title', "
              "repeat('x', :n - octet_length(data::text))) WHERE id = CAST(:r AS uuid)",
         n=room, r=full)
    was = _everything(old)
    told = await _repair(old, o)
    assert _everything(old) == was
    assert (told.merges, told.no_end, told.fixed, told.no_room, told.total) == (3, 2, 1, 1, 0)
    assert told.whole
    assert _data(old, to_dead)["customer"] == _one(dead)
    assert _data(old, to_back)["customer"] == _one(back)
    assert _data(old, fixed)["customer"] == _one(gone)
    assert _data(old, there)["customer"] == _one(fg), "the other org"


@_DB_GATE
async def test_r8_the_gates(old, flag, capsys) -> None:
    """Mutations: drop the flag check, or the mode check."""
    o = old.org_a
    app, kept, gone = await _app(old, o, _name()), _co(old, o), _co(old, o)
    await _put(app, customer=_one(gone))
    await _old_merge(old, flag, o, CO, kept, gone)
    was, run = _everything(old), _script().run
    async with tenant_engine_scope(_app_dsn(old)):
        flag(old.org_a)
        assert await run(old.org_b, apply=True, pause_s=0) == 2, "also with no link to move"
        assert "CRM_MERGE_APP_LINKS_ORGS" in capsys.readouterr().err
        flag(old.org_b)
        assert await run(o, apply=True, pause_s=0) == 2
        assert "CRM_MERGE_APP_LINKS_ORGS" in capsys.readouterr().err
        flag("*")
        assert await run(str(uuid.uuid4()), apply=True, pause_s=0) == 2
        assert "No organization" in capsys.readouterr().err
        _run(old, "UPDATE crm_settings SET mode = 'mirror' WHERE organization_id = "
                  "CAST(:o AS uuid)", o=o)
        try:
            assert await run(o, apply=True, pause_s=0) == 2
            assert "mirror" in capsys.readouterr().err
        finally:
            _run(old, "UPDATE crm_settings SET mode = 'native' WHERE organization_id = "
                      "CAST(:o AS uuid)", o=o)
    assert _everything(old) == was


# ── Beside live use ─────────────────────────────────────────────────────────


def _before_move(monkeypatch: Any, act: Any) -> None:
    """Run *act* one time, after the count and before the transaction that writes."""
    move, done = job._move, []

    async def late(*args: Any) -> Any:
        if not done:
            done.append(1)
            await act()
        return await move(*args)

    monkeypatch.setattr(job, "_move", late)


@_DB_GATE
async def test_r8_a_merge_of_the_kept_record_during_the_run(old, flag, monkeypatch) -> None:
    """A into K is in the list, and then a person merges K into Z. That merge is not in the
    list, so a move of A would end on K, which is gone. Mutation: no test of the end."""
    o = old.org_a
    app, a, k, z = await _app(old, o, _name()), *(_co(old, o) for _ in range(3))
    rid = await _put(app, customer=_one(a))
    first, second = await _old_merge(old, flag, o, CO, k, a), []

    async def act() -> None:
        second.append((await _merge(old, o, CO, z, k))["change_id"])

    with monkeypatch.context() as mp:
        _before_move(mp, act)
        told = await _repair(old, o)
    assert dict(told.left) == {job.MERGED_ON: 1} and not told.whole and told.total == 0
    assert _data(old, rid)["customer"] == _one(a)
    assert (await _repair(old, o)).whole
    assert _data(old, rid)["customer"] == _one(z)
    await _ok_undo(old, o, second[0])
    await _ok_undo(old, o, first)
    assert _data(old, rid)["customer"] == _one(a)


@_DB_GATE
async def test_r8_a_new_way_to_the_same_end_during_the_run(old, flag, monkeypatch) -> None:
    """The list holds A, K, Z. A person undoes K into Z, and then merges K into Y and Y into
    Z. The end is the same, but the list does not hold Y. Mutation: count the step of K as a
    merge that needs nothing."""
    o = old.org_a
    app, a, k, y, z = await _app(old, o, _name()), *(_co(old, o) for _ in range(4))
    rid = await _put(app, customer=_one(a))
    await _old_merge(old, flag, o, CO, k, a)
    second = await _old_merge(old, flag, o, CO, z, k)

    async def act() -> None:
        await _ok_undo(old, o, second)
        await _merge(old, o, CO, y, k)
        await _merge(old, o, CO, z, y)

    with monkeypatch.context() as mp:
        _before_move(mp, act)
        told = await _repair(old, o)
    assert dict(told.left) == {job.MERGED_ON: 1} and not told.whole
    assert (await _repair(old, o)).whole
    assert _data(old, rid)["customer"] == _one(z)


@_DB_GATE
async def test_r8_all_counts_each_company(old, flag, capsys) -> None:
    """Mutation: `--all` stops after the first company with links."""
    for org in (old.org_a, old.org_b):
        app, kept, gone = await _app(old, org, _name()), _co(old, org), _co(old, org)
        await _put(app, customer=_one(gone))
        await _old_merge(old, flag, org, CO, kept, gone)
    flag("")
    capsys.readouterr()
    async with tenant_engine_scope(_app_dsn(old)):
        assert await _script().count_all() == 0
    out = capsys.readouterr().out
    assert old.org_a in out and old.org_b in out and "app records to move: 2." in out


@_DB_GATE
async def test_r8_the_count_sees_a_merge_that_is_too_large(old, flag, monkeypatch, capsys) -> None:
    """The trace holds two rows already, so the count and the apply give the same answer.
    `--all` goes on after an organization that went away. Mutation: the count tests only the
    links."""
    o = old.org_a
    app, kept, gone = await _app(old, o, _name()), _co(old, o), _co(old, o)
    rid = await _put(app, customer=_one(gone))
    for _ in range(2):
        _make(old, o, "crm_contacts", company_id=gone)
    await _old_merge(old, flag, o, CO, kept, gone)
    monkeypatch.setattr(job, "MAX_MOVES", 2)
    for apply in (False, True):
        told = await _repair(old, o, apply=apply)
        assert (told.too_large, told.total, told.whole) == (1, 0, False), apply
    assert _data(old, rid)["customer"] == _one(gone)
    listed = job.organizations

    async def with_a_ghost() -> list[Any]:
        rows = list(await listed())
        return [type("Row", (), {"id": uuid.uuid4()})(), *rows]

    monkeypatch.setattr(job, "organizations", with_a_ghost)
    capsys.readouterr()
    async with tenant_engine_scope(_app_dsn(old)):
        assert await _script().count_all() == 1
    assert o in capsys.readouterr().out


@_DB_GATE
@pytest.mark.parametrize("what", ["undo", "erase", "cleanup"])
async def test_r8_the_merge_changes_between_the_count_and_the_move(
    old, flag, monkeypatch, what,
) -> None:
    """Mutation: no second read under the lock."""
    o = old.org_a
    app, kept, gone = await _app(old, o, _name()), _co(old, o), _co(old, o)
    rid = await _put(app, customer=_one(gone))
    change = await _old_merge(old, flag, o, CO, kept, gone)

    async def act() -> None:
        if what == "undo":
            await _ok_undo(old, o, change)
        elif what == "erase":
            _run(old, "DELETE FROM crm_deleted_records WHERE organization_id = "
                      "CAST(:o AS uuid)", o=o)
        else:
            _age(old, o, gone)
            await _clean(old, o)

    _before_move(monkeypatch, act)
    told = await _repair(old, o)
    assert told.whole and told.changed == (what != "cleanup")
    assert _data(old, rid)["customer"] == _one(kept if what == "cleanup" else gone)
    assert len(_history(old, rid)) == (2 if what == "cleanup" else 1)


@contextlib.contextmanager
def _holding(p: Any, org: str, sql: str, **args: Any) -> Any:
    with p.admin_engine.connect() as c:
        tx = c.begin()
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        c.execute(text(sql), args)
        try:
            yield
        finally:
            tx.rollback()


@_DB_GATE
@pytest.mark.parametrize("what", ["org lock", "turn lock", "bin row", "slow", "too large"])
async def test_r8_one_merge_stays_and_the_next_one_goes_on(
    old, flag, monkeypatch, capsys, what,
) -> None:
    """The first merge meets the fault, and the second one is repaired. The exit code is 1,
    and the next run does the rest. Mutation: the fault stops the run."""
    o = old.org_a
    app, k, a, b = await _app(old, o, _name()), *(_co(old, o) for _ in range(3))
    ra, rb = await _put(app, customer=_one(a)), await _put(app, customer=_one(b))
    await _old_merge(old, flag, o, CO, k, a)
    await _old_merge(old, flag, o, CO, k, b)
    monkeypatch.setattr(job, "LOCK_TIMEOUT", "300ms")
    move = job._move

    async def first(org: str, m: Any, *rest: Any) -> Any:
        if m.gone != a:
            return await move(org, m, *rest)
        if what == "slow":
            with monkeypatch.context() as mp:
                mp.setattr(objects_store, "CORE_LINK_BUDGET_S", 0.0)
                return await move(org, m, *rest)
        if what == "too large":
            with monkeypatch.context() as mp:
                mp.setattr(job, "MAX_MOVES", 0)
                return await move(org, m, *rest)
        sql, args = {
            "org lock": (objects_store._ORG_LOCK_SQL, {}),
            "turn lock": (job.imports._TURN_SQL, {"key": f"crm:import:{o}"}),
            "bin row": ("SELECT 1 FROM crm_deleted_records WHERE record_id = CAST(:a AS uuid) "
                        "FOR UPDATE", {"a": a}),
        }[what]
        with _holding(old, o, sql, **args):
            return await move(org, m, *rest)

    with monkeypatch.context() as mp:
        mp.setattr(job, "_move", first)
        async with tenant_engine_scope(_app_dsn(old)):
            assert await _script().run(o, apply=True, pause_s=0) == 1
    out = capsys.readouterr().out
    word = {"slow": job.SLOW, "too large": "A new run does not help"}.get(what, job.BUSY)
    assert word in out and "App records moved: 1," in out
    assert (_data(old, ra)["customer"], _data(old, rb)["customer"]) == (_one(a), _one(k))
    assert _moved(old, o, a) == [] and len(_history(old, ra)) == 1
    assert (await _repair(old, o)).whole
    assert _data(old, ra)["customer"] == _one(k)


@_DB_GATE
async def test_r8_a_trace_that_is_not_saved_rolls_the_links_back(
    old, flag, monkeypatch, capsys,
) -> None:
    """The entry id names no row, so the UPDATE changes 0 rows. Mutation: no test of the
    number of rows, and the links move with no way back. The output holds no text of the
    fault."""
    o = old.org_a
    app, kept, gone = await _app(old, o, _name()), _co(old, o), _co(old, o)
    await _put(app, customer=_one(gone))
    await _old_merge(old, flag, o, CO, kept, gone)
    was, add = _everything(old), recycle.add_moved

    async def lost(db: Any, org: str, held: Any, items: Any) -> None:
        await add(db, org, recycle.HeldMerge(str(uuid.uuid4()), held.kept, held.merged), items)

    monkeypatch.setattr(recycle, "add_moved", lost)
    async with tenant_engine_scope(_app_dsn(old)):
        assert await _script().run(o, apply=True, pause_s=0) == 1
    assert _everything(old) == was
    err = capsys.readouterr().err
    assert "stopped by a fault (RuntimeError)" in err and "trace" not in err


@_DB_GATE
async def test_r8_a_stop_in_a_chain_leaves_links_that_can_be_followed(
    old, flag, monkeypatch,
) -> None:
    o = old.org_a
    app, a, b, c = await _app(old, o, _name()), *(_co(old, o) for _ in range(3))
    rid = await _put(app, customer=_one(a))
    await _old_merge(old, flag, o, CO, b, a)
    await _old_merge(old, flag, o, CO, c, b)
    move = job._move

    async def stop(org: str, m: Any, *rest: Any) -> Any:
        if m.gone == b:
            raise RuntimeError("the box stopped")
        return await move(org, m, *rest)

    with monkeypatch.context() as mp:
        mp.setattr(job, "_move", stop)
        with pytest.raises(RuntimeError):
            await _repair(old, o)
    assert _data(old, rid)["customer"] == _one(b)
    async with tenant_engine_scope(_app_dsn(old)), job._session(o) as db:
        assert await recycle.kept_records(db, o, [(CO, b)]) == {(CO, b): c}
    assert (await _repair(old, o)).whole
    assert _data(old, rid)["customer"] == _one(c)
