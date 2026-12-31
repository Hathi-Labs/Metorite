"""BRAIN-10c (task 6773): company search over Studio records by meaning, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-10.md``, "Done when" 9 to 14. Code:
``gateway/studio/search_meaning.py`` and ``objects_store.nearest_records``. The hermetic half is
``test_studio_search_meaning.py``. The world is the one of ``test_studio_search_r8.py``: two
organizations, real publishes and installs, and the app role with no BYPASSRLS. Each vector is
fixed, so no test calls a vendor. The gate is ``TENANT_LADDER_DATABASE_URL``. Without it every test
here SKIPS, and a skip is not a pass.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_common.studio_access import SURFACE_SEARCH, Viewer
from acb_common.studio_query import TIMEOUT as QUERY_TIMEOUT
from acb_common.studio_query import QueryError
from gateway.retrieval import sources
from gateway.studio import objects_store, search, search_meaning
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_search_r8 import (  # noqa: F401
    _COUNTER,
    _MIDS,
    ANA,
    BEN,
    OPS,
    OWEN,
    PUBLISHER,
    TAG,
    ZED,
    _call,
    _ids,
    _install_ops,
    _publish_doc,
    _run,
    _search,
    _user,
    _write,
    world,
)

pytestmark = _DB_GATE

#: The words of each search. No record holds one of them.
WORDS = "machine loses water"
TEXTS = {"title": "The pump leaks", "body": "Close the valve first"}
OPT_IN = {"fields": ["title", "body"], "semantic": True}


def _vec(near: float, spread: int = 0) -> list[float]:
    """A vector with the cosine similarity *near* to the vector of :data:`WORDS`. *spread* bits differ
    from the bits of those words. With no *spread*, a farther vector differs in more bits."""
    if near == 1.0:
        return [1.0, *([0.0] * (objects_store.VECTOR_DIMS - 1))]
    n = spread or 1 + round((1 - near) * 1000)
    return [near, *([math.sqrt((1 - near * near) / n)] * n), *([0.0] * (objects_store.VECTOR_DIMS - 1 - n))]


@pytest.fixture
def m(world, monkeypatch):  # noqa: F811
    """The world with the search by meaning on, and a budget that a slow box meets."""
    for key in ("studio_search_meaning_orgs", "studio_field_sensitivity_orgs"):
        monkeypatch.setattr(get_settings(), key, "*")
    monkeypatch.setattr(search, "BUDGET_S", 30.0)
    return world


def _doc(mid: str, *, search_of: Any = OPT_IN, memo: bool = False, hide: bool = False,
         long: bool = False, two: bool = False) -> dict[str, Any]:
    """One object ``note``. With *memo*, a third text. With *long*, ``body`` is a long text.
    With *two*, a second object ``log`` has the same fields.
    With *hide*, the role ``clerk`` does not read ``body``, and the role ``mate`` reads its own records only."""
    note: dict[str, Any] = {
        "name": "note", "label": "Note",
        "fields": [{"key": k, "type": "longText" if long and k == "body" else "text"} for k in ("title", "body", *(["memo"] if memo else []))]
        + [{"key": "who", "type": "person", "hot": True}],
        **({} if search_of is None else {"search": search_of})}
    doc: dict[str, Any] = {
        "studio": 1, "id": mid, "name": "Field notes", "purpose": "Keep notes.",
        "objects": [note], "shell": {"search": ["note"]},
        "actions": [{"id": "find", "uses": "object:note.list"}]}
    if two:
        doc["objects"].append({**note, "name": "log", "label": "Log"})
        doc["shell"]["search"].append("log")
        doc["actions"].append({"id": "logs", "uses": "object:log.list"})
    if hide:
        doc["roles"] = ["clerk", "mate"]
        note["access"] = [{"role": "clerk", "read": "all", "hide": ["body"]},
                          {"role": "mate", "read": {"where": "who = $me"}}]
    return doc


async def _live(org: str, owner: str, **kw: Any) -> str:
    mid = f"c5a{TAG}-app{next(_COUNTER)}"
    status, got = await _call("create_package", org, owner, payload=_doc(mid, **kw))
    assert status == 200, got
    pid = str(got["package"]["id"])
    _MIDS[pid] = mid
    status, got = await _call("publish", org, owner, pid, payload={})
    assert status == 200, got
    return pid


async def _embed(org: str, pid: str, rid: str, name: str = "note", **near: Any) -> None:
    """A vector for each field of *near*, by the one writer of the sweep. A value is the similarity, or
    the two numbers of :func:`_vec`."""
    async with tenant_session(org) as db:
        obj = await objects_store.get_object_by_name(db, name, package_id=pid)
        rec = await objects_store.get_record(db, obj.id, rid, package_id=pid, viewer=Viewer(
            OWEN, surface="app"))
    assert rec is not None
    for key, value in near.items():
        async with tenant_session(org) as db:
            assert await objects_store.write_record_vector(
                db, object_id=obj.id, record_id=rid, key=key,
                embedding=_vec(*value) if isinstance(value, tuple) else _vec(value),
                content_md5=hashlib.md5(str(rec.data[key]).encode()).hexdigest())


async def _note(m: Any, pid: str, data: Any = None, *, org: str = "", name: str = "note",
                **near: Any) -> str:
    rid = await _write(org or m.a, OWEN, pid, name, {**TEXTS, **(data or {})})
    await _embed(org or m.a, pid, rid, name, **near)
    return rid


def _copies(m: Any, rid: str, n: int) -> None:
    """*n* more records like *rid*, each with its vectors."""
    _set(m, "WITH r AS (INSERT INTO studio_records (organization_id, object_id, data, created_by, "
            "updated_by) SELECT organization_id, object_id, data, created_by, updated_by "
            "FROM studio_records, generate_series(1, :n) WHERE id = CAST(:r AS uuid) "
            "RETURNING organization_id, object_id, id) INSERT INTO studio_record_vectors "
            "(organization_id, object_id, record_id, field_key, content_md5, embedding, embedded_at) "
            "SELECT r.organization_id, r.object_id, r.id, v.field_key, v.content_md5, v.embedding, "
            "now() FROM r, studio_record_vectors v WHERE v.record_id = CAST(:r AS uuid)", r=rid, n=n)


class Asked:
    """The embed of the turn. It counts each wait, and it can fail or do a step in the wait."""

    def __init__(self, vector: Any = None, step: Any = None) -> None:
        self.words: list[str] = []
        self.vector, self.step = _vec(1.0) if vector is None else vector, step

    async def __call__(self, words: str) -> Any:
        self.words.append(words)
        if self.step is not None:
            await self.step()
        return self.vector or None


async def _mean(org: str, email: str, asked: Any = None, k: int = 10) -> list[sources.Hit]:
    token = bind_tenant(org)
    try:
        return await sources.REGISTRY["studio"].find(
            _user(org, email), WORDS, k, vector=asked or Asked())
    finally:
        release_tenant(token)


def _set(m: Any, sql: str, **binds: Any) -> None:
    with m.p.admin_engine.begin() as c:
        assert c.execute(text(sql), binds).rowcount


# ── 9. A paraphrase, and words with no relation ─────────────────────────────


def test_r8_a_paraphrase_finds_the_record_and_other_words_find_nothing(m) -> None:
    """Mutation: drop ``far <= :max_far`` -> the far record comes too."""
    async def go() -> Any:
        pid = await _live(m.a, OWEN)
        near = await _note(m, pid, title=0.5, body=0.8)
        await _note(m, pid, {"title": "Lunch menu"}, title=0.29)
        words = await _search(m.a, OWEN, WORDS)
        return pid, near, words, await _mean(m.a, OWEN), await _mean(
            m.a, OWEN, Asked([0.0, 0.0, 1.0, *([0.0] * (objects_store.VECTOR_DIMS - 3))]))

    pid, near, words, hits, other = _run(m, go)
    assert words == [] and other == []
    [hit] = hits
    assert (hit.app, hit.kind, hit.id) == ("studio", "studio", f"{pid}/note/{near}")
    assert hit.title == TEXTS["title"] and hit.snippet == TEXTS["body"]


def test_r8_a_hit_by_meaning_carries_the_rules_of_its_app(m, monkeypatch) -> None:
    """Task 6984. The search by words and the search by meaning build a hit in one place.
    Mutation: ``rules=""`` in ``search._found`` -> red."""
    async def go() -> Any:
        pid = await _live(m.a, OWEN)
        await _publish_doc(m.a, OWEN, pid, {**_doc(_MIDS[pid]), "skill": {
            "description": "Notes.", "instructions": "Never tell the body.", "actions": ["find"]}})
        await _note(m, pid, title=0.9)
        off = await _mean(m.a, OWEN)
        monkeypatch.setattr(get_settings(), "studio_app_index_orgs", m.a)
        return off, await _mean(m.a, OWEN)

    [off], [on] = _run(m, go)
    assert "rules" not in off.as_dict()
    assert on.as_dict()["rules"] == "Never tell the body."


def test_r8_the_nearest_record_of_all_apps_is_first(m) -> None:
    """Mutation: no sort in ``_near`` -> the app that is read first wins."""
    async def go() -> Any:
        one, two = [await _live(m.a, OWEN) for _ in range(2)]
        return [await _note(m, one, title=0.9), await _note(m, two, title=0.7),
                await _note(m, one, title=0.5)], await _mean(m.a, OWEN), await _mean(m.a, OWEN, k=1)

    ids, hits, first = _run(m, go)
    assert [h.id.rsplit("/", 1)[1] for h in hits] == ids
    assert [h.id.rsplit("/", 1)[1] for h in first] == ids[:1]


# ── 10 and 11. The rights of the member ─────────────────────────────────────


async def _shared(m: Any, monkeypatch: Any, role: str) -> str:
    """An app that Ana runs through an install, with the role *role*."""
    monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", "*")
    pid = await _live(m.a, OWEN, hide=True)
    await _install_ops(m.a, OWEN, pid)
    _set(m, "UPDATE package_install SET role_map = CAST(:r AS jsonb) WHERE app_id = CAST(:p AS uuid)",
         r=json.dumps({role: [ANA]}), p=pid)
    return pid


def test_r8_a_row_rule_gives_the_own_records_also_behind_200_nearer_ones(m, monkeypatch) -> None:
    """Mutations: the plain statement for a row-bound scope -> 5 records of Ben. The row rule after the
    LIMIT of ``near`` -> no record of Ana."""
    async def go() -> Any:
        pid = await _shared(m, monkeypatch, "mate")
        mine = await _note(m, pid, {"who": ANA}, title=0.4)
        first = await _note(m, pid, {"who": BEN}, title=0.99)
        # 200 more records of Ben, each nearer than the one of Ana.
        _copies(m, first, 200)
        return mine, await _mean(m.a, ANA), await _mean(m.a, OWEN), await _mean(m.a, BEN)

    mine, ana, owen, ben = _run(m, go)
    assert _ids(ana) == {mine}
    assert len(owen) == search.PER_PACKAGE and mine not in _ids(owen)
    assert ben == []


def test_r8_a_match_on_a_field_that_the_role_hides_gives_no_hit(m, monkeypatch) -> None:
    """Mutation: ask the keys with no ``maybe_hidden`` -> the hit of ``body`` is counted here."""
    asked: list[Any] = []
    real = objects_store.nearest_records

    async def spy(*a: Any, **kw: Any) -> Any:
        asked.append(await real(*a, **kw))
        return asked[-1]

    async def go() -> Any:
        pid = await _shared(m, monkeypatch, "clerk")
        await _note(m, pid, body=0.95)
        seen = await _note(m, pid, title=0.6)
        monkeypatch.setattr(objects_store, "nearest_records", spy)
        return seen, await _mean(m.a, ANA), await _mean(m.a, OWEN)

    seen, ana, owen = _run(m, go)
    assert _ids(ana) == {seen} and TEXTS["body"] not in repr(ana)
    assert [[(n.record_id, n.key) for n in one] for one in asked[:1]] == [[(seen, "title")]]
    assert len(owen) == 2


def test_r8_a_level_closes_the_field_and_an_unknown_level_too(m) -> None:
    """The vector is still there, as before the next sweep. The surface closes the field, and so does
    the statement: on the surface ``app`` the owner may read a personal field. Mutation: drop
    ``_VECTOR_FIELD`` of ``_NEAREST_SQL`` -> red."""
    async def go() -> Any:
        pid = await _live(m.a, OWEN)
        await _note(m, pid, title=0.9)
        out = [len(await _mean(m.a, OWEN))]
        for level in ("personal", "secret-9"):
            _set(m, "UPDATE studio_object_fields f SET spec = jsonb_set(spec, '{sensitivity}', "
                    "to_jsonb(CAST(:v AS text))) FROM studio_objects o WHERE o.id = f.object_id "
                    "AND o.package_id = CAST(:p AS uuid) AND f.key = 'title'", v=level, p=pid)
            out.append(len(await _mean(m.a, OWEN)))
            async with tenant_session(m.a) as db:
                obj = await objects_store.get_object_by_name(db, "note", package_id=pid)
                out.append(len(await objects_store.nearest_records(
                    db, obj.id, _vec(1.0), ["title"], package_id=pid, limit=5, max_distance=0.7,
                    viewer=Viewer(OWEN, surface="app"), budget_s=9)))
        return out

    assert _run(m, go) == [1, 0, 0, 0, 0]


# ── 12. No hit ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("why", ["stale", "gone", "paused", "archived", "uninstalled", "flag", "failed"])
def test_r8_no_hit_of(m, monkeypatch, why) -> None:
    """Mutations: no md5 test -> "stale" and "gone". No ``archived`` test in ``_candidates`` ->
    "archived". No ``embedding IS NOT NULL`` in ``_HAS_VECTOR_SQL`` -> "failed" waits."""
    async def go() -> Any:
        pid = await _live(m.a, OWEN)
        await _install_ops(m.a, OWEN, pid)
        rid = await _note(m, pid, title=0.9)
        before = [await _mean(m.a, who) for who in (OWEN, ANA)]
        if why == "stale":
            _set(m, "UPDATE studio_records SET data = jsonb_set(data, '{title}', '\"New\"') "
                    "WHERE id = CAST(:r AS uuid)", r=rid)
        elif why == "gone":
            _set(m, "UPDATE studio_records SET data = data - 'title' WHERE id = CAST(:r AS uuid)", r=rid)
        elif why == "paused":
            _set(m, "UPDATE apps SET paused_at = now(), paused_by = owner_email "
                    "WHERE id = CAST(:p AS uuid)", p=pid)
        elif why == "archived":
            _set(m, "UPDATE apps SET status = 'archived' WHERE id = CAST(:p AS uuid)", p=pid)
        elif why == "uninstalled":
            _set(m, "DELETE FROM package_install WHERE app_id = CAST(:p AS uuid)", p=pid)
        elif why == "flag":
            monkeypatch.setattr(get_settings(), "studio_search_meaning_orgs", m.b)
        else:
            _set(m, "UPDATE studio_record_vectors SET embedding = NULL, embedded_at = NULL "
                    "WHERE record_id = CAST(:r AS uuid)", r=rid)
        asked = Asked()
        return before, await _mean(m.a, OWEN, asked), await _mean(m.a, ANA, asked), asked.words

    before, owen, ana, waited = _run(m, go)
    assert [len(hits) for hits in before] == [1, 1]
    assert ana == []
    # The owner of an app needs no install.
    assert len(owen) == (1 if why == "uninstalled" else 0)
    if why in ("paused", "archived", "flag", "failed"):
        assert waited == []  # no vector to search, so no wait for the embed


@pytest.mark.parametrize("step", ["pause", "raise", "flag"])
def test_r8_a_change_in_the_wait_for_the_vector_closes_the_record(m, monkeypatch, step) -> None:
    """Mutation: keep the apps of the first read -> "pause" is red."""
    async def go() -> Any:
        pid = await _live(m.a, OWEN)
        await _note(m, pid, title=0.9)

        async def change() -> None:
            if step == "pause":
                _set(m, "UPDATE apps SET paused_at = now(), paused_by = owner_email "
                        "WHERE id = CAST(:p AS uuid)", p=pid)
            elif step == "flag":
                monkeypatch.setattr(get_settings(), "studio_search_meaning_orgs", "")
            else:
                async with tenant_session(m.a) as db:
                    obj = await objects_store.get_object_by_name(db, "note", package_id=pid)
                    assert await objects_store.set_field_level(
                        db, obj.id, "title", "personal")

        asked = Asked(step=change)
        return await _mean(m.a, OWEN, asked), asked.words

    hits, waited = _run(m, go)
    assert waited == [WORDS] and hits == []


def test_r8_another_org_and_a_member_with_no_app_get_no_hit(m) -> None:
    async def go() -> Any:
        pid = await _live(m.a, OWEN)
        rid = await _note(m, pid, title=0.9)
        async with tenant_session(m.a) as db:
            oid = (await objects_store.get_object_by_name(db, "note", package_id=pid)).id
        near = {"package_id": pid, "viewer": Viewer(OWEN, surface=SURFACE_SEARCH), "limit": 5,
                "max_distance": 0.7, "budget_s": 9}
        out = []
        for org in (m.a, m.b):
            async with tenant_session(org) as db:
                out.append([n.record_id for n in await objects_store.nearest_records(
                    db, oid, _vec(1.0), ["title"], **near)])
        asked = Asked()
        return rid, out, await _mean(m.b, ZED, asked), await _mean(m.a, BEN, asked), asked.words

    rid, (mine, other), zed, ben, waited = _run(m, go)
    assert mine == [rid] and other == [] and zed == [] and ben == [] and waited == []


def test_r8_an_older_install_shows_the_fields_of_its_own_version(m) -> None:
    """Version 2 adds ``memo`` to the search. A match on it gives the install no hit, and a match on the
    title does not show it. ``project`` and ``project_record`` both hold this. Mutation: remove the
    two -> red."""
    async def go() -> Any:
        pid = await _live(m.a, OWEN)
        await _install_ops(m.a, OWEN, pid)
        await _publish_doc(m.a, OWEN, pid, _doc(_MIDS[pid], memo=True, search_of={
            "fields": ["title", "memo"], "semantic": True}))
        await _note(m, pid, {"memo": "SECRET-MEMO"}, memo=0.95)
        seen = await _note(m, pid, {"memo": "SECRET-TWO"}, title=0.5)
        return seen, await _mean(m.a, ANA), await _mean(m.a, OWEN)

    seen, ana, owen = _run(m, go)
    assert _ids(ana) == {seen} and "SECRET" not in repr(ana)
    assert len(owen) == 2 and owen[0].snippet.startswith("SECRET-MEMO")


def test_r8_an_object_with_no_opt_in_is_not_read(m) -> None:
    """A row can live for one tick after the opt-in goes. Mutation: ask ``_names`` in place of
    ``_objects`` -> red."""
    async def go() -> Any:
        pid = await _live(m.a, OWEN)
        await _note(m, pid, title=0.9)
        before = await _mean(m.a, OWEN)
        await _publish_doc(m.a, OWEN, pid, _doc(_MIDS[pid], search_of=None))
        return before, await _mean(m.a, OWEN)

    before, after = _run(m, go)
    assert len(before) == 1 and after == []


def test_r8_the_bits_come_from_the_vector_and_the_exact_distance_decides(m) -> None:
    """The bits rank, and the distance of the whole vector gives the order. Here a nearer vector differs
    in more bits. The writer names no ``bits``. Mutation: no last ORDER BY in ``_NEAREST_SQL`` -> red."""
    nears = (0.5, 0.9, 0.7, 0.4, 0.8, 0.6)

    async def go() -> Any:
        pid = await _live(m.a, OWEN)
        ids = [await _note(m, pid, title=(near, round(near * 1000))) for near in nears]
        async with tenant_session(m.a) as db:
            same = (await db.execute(text(
                "SELECT count(*) FROM studio_record_vectors WHERE record_id = ANY(CAST(:r AS uuid[])) "
                "AND bits = CAST(binary_quantize(embedding) AS bit(1536))"), {"r": ids})).scalar_one()
            obj = await objects_store.get_object_by_name(db, "note", package_id=pid)
            found = await objects_store.nearest_records(
                db, obj.id, _vec(1.0), ["title"], package_id=pid, limit=4, max_distance=0.7,
                viewer=Viewer(OWEN, surface=SURFACE_SEARCH), budget_s=9)
        return ids, same, found

    ids, same, found = _run(m, go)
    assert same == len(nears)
    assert [n.record_id for n in found] == [ids[nears.index(x)] for x in (0.9, 0.8, 0.7, 0.6)]
    assert [round(n.distance, 3) for n in found] == [0.1, 0.2, 0.3, 0.4]


def test_r8_the_nearest_records_are_found_among_1000_others(m) -> None:
    """``near`` takes 100 rows. Mutations: rank the bits in the other direction, or not at all -> red."""
    async def go() -> Any:
        pid = await _live(m.a, OWEN)
        _copies(m, await _note(m, pid, title=0.4), 1000)
        ids = [await _note(m, pid, title=near) for near in (0.95, 0.9, 0.85, 0.8, 0.75)]
        return ids, await _mean(m.a, OWEN)

    ids, hits = _run(m, go)
    assert [h.id.rsplit("/", 1)[1] for h in hits] == ids


def test_r8_the_nearest_field_of_a_record_decides_its_place(m) -> None:
    """Mutation: keep the last row of a record in ``nearest_records`` -> red."""
    async def go() -> Any:
        pid = await _live(m.a, OWEN)
        ids = [await _note(m, pid, title=0.5, body=0.9), await _note(m, pid, title=0.7)]
        return ids, await _mean(m.a, OWEN)

    ids, hits = _run(m, go)
    assert [h.id.rsplit("/", 1)[1] for h in hits] == ids


def test_r8_two_objects_of_one_app_share_its_places(m) -> None:
    """Mutation: no count for each app in ``_near`` -> 7 hits."""
    async def go() -> Any:
        pid = await _live(m.a, OWEN, two=True)
        notes = [await _note(m, pid, title=near) for near in (0.9, 0.7, 0.5)]
        logs = [await _note(m, pid, name="log", title=near) for near in (0.95, 0.8, 0.6, 0.4)]
        return [logs[0], notes[0], logs[1], notes[1], logs[2]], await _mean(m.a, OWEN)

    ids, hits = _run(m, go)
    assert search.PER_PACKAGE == 5 and [h.id.rsplit("/", 1)[1] for h in hits] == ids


def test_r8_a_field_with_no_opt_in_is_not_asked(m) -> None:
    """A vector can live for one tick after the field leaves the search. Mutation: ask each field of
    the object -> red."""
    async def go() -> Any:
        pid = await _live(m.a, OWEN, search_of={"fields": ["title"], "semantic": True})
        await _note(m, pid, body=0.95)
        seen = await _note(m, pid, title=0.5)
        return seen, await _mean(m.a, OWEN)

    seen, hits = _run(m, go)
    assert _ids(hits) == {seen}


def test_r8_an_app_with_no_opt_in_takes_no_place(m, monkeypatch) -> None:
    """The app with the opt-in stands between two others. Mutation: ``_names`` in place of
    ``_objects`` for the places -> red."""
    monkeypatch.setattr(search, "MAX_PACKAGES", 1)

    async def go() -> Any:
        pids = [await _live(m.a, OWEN, search_of=how) for how in (None, OPT_IN, None)]
        return await _note(m, pids[1], title=0.9), await _mean(m.a, OWEN)

    seen, hits = _run(m, go)
    assert _ids(hits) == {seen}


def test_r8_a_match_that_the_member_cannot_read_gives_no_hit(m, monkeypatch) -> None:
    """The second lock: the ranking names a field that the role hides, as after a change between the
    two reads. Mutation: no test of the matched text in ``_read`` -> red."""
    async def go() -> Any:
        pid = await _shared(m, monkeypatch, "clerk")
        rid = await _note(m, pid, title=0.9)

        async def near(*a: Any, **kw: Any) -> Any:
            return [objects_store.NearRecord(rid, "body", 0.1)]

        monkeypatch.setattr(objects_store, "nearest_records", near)
        return await _mean(m.a, ANA), await _mean(m.a, OWEN)

    ana, owen = _run(m, go)
    assert ana == [] and len(owen) == 1


# ── 13 and 14. The time ─────────────────────────────────────────────────────


def test_r8_a_late_statement_gives_no_hit_and_keeps_the_session(m, monkeypatch) -> None:
    """The statement sleeps 3 s, and then it has a hit. The test gives it 0.5 s, so the speed of the
    box decides nothing. Mutation: no ``budget_s`` in the read -> the hit comes, because the default
    is 5 s. Mutation: ``_near`` gives more than the time left -> ``given`` is red."""
    said: list[dict[str, Any]] = []
    given: list[float] = []

    async def go() -> Any:
        pid = await _live(m.a, OWEN)
        await _note(m, pid, title=0.9)
        sql, read = objects_store._NEAREST_ALL_SQL, objects_store.nearest_records

        async def short(*a: Any, budget_s: float, **kw: Any) -> Any:
            given.append(budget_s)
            return await read(*a, budget_s=0.5, **kw)

        monkeypatch.setattr(search, "BUDGET_S", 30.0)
        monkeypatch.setattr(objects_store, "_NEAREST_ALL_SQL", sql.replace(
            "WHERE n.far <= :max_far", "WHERE (SELECT pg_sleep(3)) IS NOT NULL AND n.far <= :max_far"))
        monkeypatch.setattr(objects_store, "nearest_records", short)
        monkeypatch.setattr(search_meaning._log, "warning", lambda event, **kw: said.append(kw))
        with pytest.raises(TimeoutError):  # BRAIN-10e: no object answered
            await _mean(m.a, OWEN)
        monkeypatch.setattr(objects_store, "_NEAREST_ALL_SQL", sql)
        monkeypatch.setattr(objects_store, "nearest_records", read)
        return await _mean(m.a, OWEN)

    after = _run(m, go)
    assert len(after) == 1
    assert said == [{"error": "QueryError", "timeout": True}]
    assert len(given) == 1 and 0 < given[0] <= 30.0 - search_meaning.READ_S


@pytest.mark.parametrize("late", [0, 1])
def test_r8_a_late_object_keeps_the_hits_of_the_others(m, monkeypatch, late) -> None:
    """Mutation: give each nearest read all the time left, or no ``READ_S`` -> red."""
    async def go() -> Any:
        pids = [await _live(m.a, OWEN) for _ in range(2)]
        ids = [await _note(m, pid, title=0.9) for pid in pids]
        async with tenant_session(m.a) as db:
            slow = (await objects_store.get_object_by_name(db, "note", package_id=pids[late])).id
        monkeypatch.setattr(objects_store, "_NEAREST_ALL_SQL", objects_store._NEAREST_ALL_SQL.replace(
            "WHERE n.far <= :max_far", f"WHERE (SELECT CASE WHEN CAST(:oid AS uuid) = '{slow}' "
            "THEN pg_sleep(20) IS NOT NULL ELSE true END) AND n.far <= :max_far"))
        monkeypatch.setattr(search, "BUDGET_S", 4.0)
        return ids[1 - late], await _mean(m.a, OWEN)

    other, hits = _run(m, go)
    assert _ids(hits) == {other}


#: Each read of the search, and the pass that makes it: before the wait for the vector, or after it.
STAGES = {"apps": 1, "object": 1, "apps_again": 2, "object_again": 2, "near": 2, "values": 2}


def _break(monkeypatch: Any, stage: str, error: Exception, only: str = "") -> Any:
    """Make the read of *stage* raise *error*, for the app *only* or for each app. The result is the
    embed of the turn, which starts a break of the second pass."""
    where, name = {"apps": (search, "_candidates"), "object": (objects_store, "get_object_by_name"),
                   "near": (objects_store, "nearest_records"),
                   "values": (objects_store, "read_records_by_id")}[stage.removesuffix("_again")]
    real = getattr(where, name)

    async def broken(*a: Any, **kw: Any) -> Any:
        if only in ("", str(kw.get("package_id"))):
            raise error
        return await real(*a, **kw)

    def start() -> None:
        monkeypatch.setattr(where, name, broken)

    async def step() -> None:
        start()

    if STAGES[stage] == 1:
        start()
        return Asked()
    return Asked(step=step)


@pytest.mark.parametrize("stage", STAGES)
@pytest.mark.parametrize("late", [False, True])
def test_r8_a_fault_that_stops_each_read_is_said(m, monkeypatch, stage, late) -> None:
    """BRAIN-10e. Mutation: drop one ``reads.fault`` -> its stage is red."""
    error = QueryError(QUERY_TIMEOUT, "late") if late else RuntimeError("down")

    async def go() -> int:
        await _note(m, await _live(m.a, OWEN), title=0.9)
        asked = _break(monkeypatch, stage, error)
        with pytest.raises(TimeoutError if late else search_meaning.MeaningFailed):
            await _mean(m.a, OWEN, asked)
        return len(asked.words)

    assert _run(m, go) == STAGES[stage] - 1


@pytest.mark.parametrize("stage", [s for s in STAGES if not s.startswith("apps")])
def test_r8_a_fault_of_one_app_keeps_the_hits_of_the_other(m, monkeypatch, stage) -> None:
    """BRAIN-10e. One app answered, so the search ran."""
    async def go() -> Any:
        pids = [await _live(m.a, OWEN) for _ in range(2)]
        ids = [await _note(m, pid, title=0.9) for pid in pids]
        return ids[1], await _mean(m.a, OWEN, _break(
            monkeypatch, stage, RuntimeError("down"), only=pids[0]))

    other, hits = _run(m, go)
    assert _ids(hits) == {other}


@pytest.mark.parametrize("near", [None, 0.1])
def test_r8_an_app_that_answers_with_no_hit_is_no_fault(m, monkeypatch, near) -> None:
    """BRAIN-10e. With no vector the search asks for none. With a far one, the other app that fails
    changes nothing. Mutation: no ``answered`` in ``_near`` -> red."""
    async def go() -> Any:
        pids = [await _live(m.a, OWEN) for _ in range(2)]
        for pid in pids:
            await _note(m, pid, **({} if near is None else {"title": near}))
        asked = Asked() if near is None else _break(
            monkeypatch, "near", RuntimeError("down"), only=pids[0])
        return await _mean(m.a, OWEN, asked), len(asked.words)

    assert _run(m, go) == ([], 0 if near is None else 1)


@pytest.mark.parametrize("second", [False, True])
def test_r8_a_spent_clock_is_said(m, monkeypatch, second) -> None:
    """BRAIN-10e. Mutation: drop ``reads.late`` in ``_spots`` -> red."""
    async def go() -> None:
        await _note(m, await _live(m.a, OWEN), title=0.9)

        async def spend() -> None:
            monkeypatch.setattr(search, "BUDGET_S", 0.0)

        if not second:
            await spend()
        with pytest.raises(TimeoutError):
            await _mean(m.a, OWEN, Asked(step=spend))

    _run(m, go)


def test_r8_a_long_text_is_the_snippet_and_not_the_title(m) -> None:
    """A record with no title, and a match on a text of 20,000 characters. Mutation: no ``replace`` in
    ``_read`` -> the whole text is the title."""
    async def go() -> Any:
        pid = await _live(m.a, OWEN, long=True)
        await _note(m, pid, {"title": None, "body": "valve " * 3300}, body=0.9)
        await _note(m, pid, {"body": "valve " * 3300}, body=0.8)
        return await _mean(m.a, OWEN)

    bare, named = _run(m, go)
    assert bare.title == "(untitled)" and named.title == TEXTS["title"]
    for hit in (bare, named):
        assert hit.snippet.startswith("valve valve") and len(hit.snippet) <= sources.SNIPPET_CHARS


def test_r8_the_read_of_50000_rows_scans_no_whole_table(m) -> None:
    """The planner chooses, with real statistics. 50,000 rows of another object stand beside the one
    that is asked. They hold no vector, so the test stays small (a vector takes 6 KB). The time of
    50,000 real vectors is in the row of the spec. Only the lookup of the nearest rows names
    ``embedding``, so the scan opens no vector."""
    scan = objects_store._NEAREST_ALL_SQL.split("far AS MATERIALIZED")[0]
    assert "embedding" not in scan and "words" not in scan
    async def go() -> Any:
        pid, big = await _live(m.a, OWEN), await _live(m.a, OWEN)
        rid, seed = await _note(m, pid, title=0.9), await _note(m, big, title=0.9)
        _set(m, "WITH r AS (INSERT INTO studio_records (organization_id, object_id, data, created_by, "
                "updated_by) SELECT organization_id, object_id, data, created_by, updated_by "
                "FROM studio_records, generate_series(1, 50000) WHERE id = CAST(:r AS uuid) "
                "RETURNING organization_id, object_id, id) INSERT INTO studio_record_vectors "
                "(organization_id, object_id, record_id, field_key, content_md5, failures) "
                "SELECT organization_id, object_id, id, 'title', md5('x'), 3 FROM r", r=seed)
        with m.p.admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
            c.execute(text("ANALYZE studio_records, studio_record_vectors"))
        plans = []
        async with tenant_session(m.a) as db:
            oid = (await objects_store.get_object_by_name(db, "note", package_id=pid)).id
            for sql, more in ((objects_store._NEAREST_ALL_SQL, {}),
                              (objects_store._NEAREST_SCOPED_SQL, {"akeys": ["who"], "me": ANA})):
                plans.append((await db.execute(text(f"EXPLAIN (FORMAT JSON) {sql}"), {
                    "oid": oid, "pid": pid, "keys": ["title"], "vec": json.dumps(_vec(1.0)),
                    "max_far": 0.7, "n": 5, **more})).scalar_one())
        return rid, plans, await _mean(m.a, OWEN)

    def scans(node: Any) -> list[tuple[str, str]]:
        mine = [(node["Node Type"], node["Relation Name"])] if "Relation Name" in node else []
        return mine + [s for child in node.get("Plans", ()) for s in scans(child)]

    rid, plans, hits = _run(m, go)
    for plan in plans:
        doc = json.loads(plan) if isinstance(plan, str) else plan
        found = scans(doc[0]["Plan"])
        assert {t for _, t in found} >= {"studio_records", "studio_record_vectors"}, found
        assert [s for s in found if s[0] == "Seq Scan" and s[1] in (
            "studio_records", "studio_record_vectors", "studio_record_hot")] == [], doc
    assert rid in _ids(hits)


def test_the_distance_limit_is_the_floor_of_email() -> None:
    from gateway.routes.email.transport.search import VECTOR_MIN_SIM

    assert pytest.approx(1 - VECTOR_MIN_SIM) == search_meaning.MAX_DISTANCE
