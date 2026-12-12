"""R8 — the tags of CRM records (CRX rung 6e, task 6132).

Spec: ``project-docs/specs/crm_complete.md`` §12 6e. Code: ``routes/crm/tags.py``,
and the one list builder (``core.extra_filters``).

What this proves against a REAL Postgres, as the NON-privileged role, through the
real ``/crm`` router, with two organizations:

1. The migration runs again.
2. Dark: 404 on each path, and a list refuses the filter. Mirror reads, and each
   write is 409. A member tags, and only a CRM admin renames or deletes a tag.
3. Org A reaches no tag and no tagged record of org B.
4. Two names that differ by case or spaces are one tag. The bounds hold.
5. The list, the board, the export, the total and the bulk edit count the same.
6. A saved view keeps its tag through a rename, and reads nothing after a delete.
7. An import tags each record, and a bulk edit adds or takes off a tag. Undo.
8. A deleted record counts nowhere. A merge and a final delete have their calls.
9. A tag changes no column of a record, and sends nothing.

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
import csv
import io
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from gateway.routes.crm import tags
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_bulk_edit_r8 import BEN, _bulk, _draft, _seed, bk  # noqa: F401
from tests.unit.test_crm_imports_r8 import (  # noqa: F401
    CSV,
    _app_dsn,
    _import,
    _ok,
    _rows,
    _upload,
    _write,
    ns,
)
from tests.unit.test_crm_product_r8 import _admin, _call, _member, _scalar
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

PATH = "/crm/tags"
KEY = "custom.~tag"
TABLES = {"leads": ("crm_leads", "lead_name"), "deals": ("crm_deals", "name"),
          "contacts": ("crm_contacts", "first_name"),
          "organizations": ("crm_companies", "name")}
_REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def tg(bk, monkeypatch):
    """Two Native orgs with the tags, the bulk edit and the import on."""
    monkeypatch.setattr(get_settings(), "crm_tags_orgs", "*", raising=False)

    def wipe(c: Any) -> None:
        for org in (bk.org_a, bk.org_b):
            for table in ("crm_tags", "crm_views", "crm_deleted_records"):
                c.execute(text(f"DELETE FROM {table} WHERE organization_id = "
                               "CAST(:o AS uuid)"), {"o": org})
    with bk.admin_engine.begin() as c:
        wipe(c)
    yield bk
    with bk.admin_engine.begin() as c:
        wipe(c)


def _records(p: Any, org: str, entity: str, count: int = 5) -> list[str]:
    table, name = TABLES[entity]
    return _seed(p, org, count, table=table, name=name, prefix=entity)


async def _tag(p: Any, org: str, entity: str, record: str, name: str, status: int = 200) -> Any:
    return await _ok(p, org, "POST", f"{PATH}/on/{entity}/{record}", {"name": name}, status=status)


async def _made(p: Any, org: str, name: str) -> str:
    return (await _ok(p, org, "POST", PATH, {"name": name}, status=201))["id"]


async def _total(p: Any, org: str, entity: str, query: str) -> int:
    return (await _ok(p, org, "GET", f"/crm/{entity}?{query}"))["total"]


def _set(p: Any, sql: str, **args: Any) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(sql), args)


# ── 1. The migration ────────────────────────────────────────────────────────


async def test_r8_the_migration_runs_again(tg, app_engine) -> None:
    lead = _records(tg, tg.org_a, "leads", 1)[0]
    await _tag(tg, tg.org_a, "leads", lead, "Expo 2026")
    found = [f for f in (_REPO / "infra/postgres").glob("*.sql")
             if "CREATE TABLE IF NOT EXISTS crm_record_tags" in f.read_text(encoding="utf-8")]
    assert len(found) == 1
    raw = tg.admin_engine.raw_connection()
    try:
        raw.autocommit = True
        with raw.cursor() as cur:
            cur.execute(found[0].read_text(encoding="utf-8"))
    finally:
        raw.close()
    assert len((await _ok(tg, tg.org_a, "GET", f"{PATH}/on/leads/{lead}"))["tags"]) == 1


# ── 2. The gates ────────────────────────────────────────────────────────────


def _paths(tag: str, lead: str) -> list[tuple[str, str, Any]]:
    return [("GET", PATH, None), ("POST", PATH, {"name": "X1"}),
            ("PATCH", f"{PATH}/{tag}", {"name": "X2"}),
            ("GET", f"{PATH}/on/leads/{lead}", None),
            ("POST", f"{PATH}/on/leads/{lead}", {"tag_id": tag}),
            ("DELETE", f"{PATH}/on/leads/{lead}/{tag}", None),
            ("DELETE", f"{PATH}/{tag}", None)]


async def test_r8_a_dark_org_gets_404_and_a_list_refuses_the_filter(
    tg, app_engine, monkeypatch,
) -> None:
    lead = _records(tg, tg.org_a, "leads", 1)[0]
    await _tag(tg, tg.org_a, "leads", lead, "Expo")
    tag = await _made(tg, tg.org_a, "Expo")
    view = await _ok(tg, tg.org_a, "POST", "/crm/views", {
        "entity": "leads", "name": "Expo list", "filters": {"custom": {"~tag": [tag]}}},
        status=201)
    assert (await _ok(tg, tg.org_a, "GET", "/crm/mode"))["tags"] is True
    monkeypatch.setattr(get_settings(), "crm_tags_orgs", tg.org_b, raising=False)
    for method, path, body in _paths(tag, lead):
        for who in (_admin(tg.org_a), _member(tg.org_a)):
            r = await _call(tg, who, method, path, body)
            assert r.status_code == 404, (method, path, r.status_code)
    assert "tags" not in await _ok(tg, tg.org_a, "GET", "/crm/mode")
    for path in ("/crm/leads", "/crm/pipeline", "/crm/export/leads.csv",
                 "/crm/aggregate"):
        query = f"?{KEY}.in={tag}&entity=leads&measure=count&group_by=owner"
        r = await _call(tg, _admin(tg.org_a), "GET", path + query)
        assert r.status_code == 422, (path, r.status_code, r.text)
    run = await _upload(tg, tg.org_a, CSV)
    assert run["tag_id"] is None
    r = await _call(tg, _admin(tg.org_a), "PATCH", f"/crm/imports/{run['id']}", {"tag_id": tag})
    assert r.status_code == 422
    fields = await _ok(tg, tg.org_a, "GET", "/crm/bulk/fields/leads")
    assert not [f for f in fields["fields"] if f["key"].startswith("~tag")]
    # The saved view still opens, without its tag, and says so.
    read = (await _ok(tg, tg.org_a, "GET", "/crm/views?entity=leads"))[0]
    assert read["id"] == view["id"]
    assert read["filters"]["custom"] == {} and read["skipped_filters"] == ["~tag"]


async def test_r8_a_member_tags_and_only_an_admin_renames_or_deletes(tg, app_engine) -> None:
    lead = _records(tg, tg.org_a, "leads", 1)[0]
    tag = await _made(tg, tg.org_a, "Expo")
    want = {"PATCH": 403}
    for method, path, body in _paths(tag, lead):
        r = await _call(tg, _member(tg.org_a), method, path, body)
        admin_only = method == "PATCH" or path == f"{PATH}/{tag}"
        assert (r.status_code == 403) is admin_only, (method, path, r.status_code, want)
    assert (await _ok(tg, tg.org_a, "GET", PATH))["can_edit"] is True
    r = await _call(tg, _member(tg.org_a), "GET", PATH)
    assert r.json()["can_edit"] is False


async def test_r8_a_mirror_reads_tags_and_takes_no_write(tg, app_engine) -> None:
    lead = _records(tg, tg.org_a, "leads", 1)[0]
    await _tag(tg, tg.org_a, "leads", lead, "Expo")
    tag = await _made(tg, tg.org_a, "Expo")
    _set(tg, "UPDATE crm_settings SET mode = 'mirror' WHERE organization_id = "
             "CAST(:o AS uuid)", o=tg.org_a)
    for method, path, body in _paths(tag, lead):
        r = await _call(tg, _admin(tg.org_a), method, path, body)
        assert r.status_code == (200 if method == "GET" else 409), (method, path, r.status_code)
    assert "tags" not in await _ok(tg, tg.org_a, "GET", "/crm/mode")


# ── 3. Two companies ────────────────────────────────────────────────────────


async def test_r8_org_a_reaches_no_tag_of_org_b(tg, app_engine) -> None:
    theirs, mine = _records(tg, tg.org_b, "leads", 1)[0], _records(tg, tg.org_a, "leads", 1)[0]
    await _tag(tg, tg.org_b, "leads", theirs, "Expo")
    tag = await _made(tg, tg.org_b, "Expo")
    assert (await _ok(tg, tg.org_a, "GET", PATH))["tags"] == []
    for method, path, body in [
            ("PATCH", f"{PATH}/{tag}", {"name": "Mine"}), ("DELETE", f"{PATH}/{tag}", None),
            ("GET", f"{PATH}/on/leads/{theirs}", None),
            ("POST", f"{PATH}/on/leads/{theirs}", {"name": "Mine"}),
            ("POST", f"{PATH}/on/leads/{mine}", {"tag_id": tag})]:
        r = await _call(tg, _admin(tg.org_a), method, path, body)
        assert r.status_code == 404, (method, path, r.status_code, r.text)
    # Their id is no tag here: it matches no record.
    await _tag(tg, tg.org_a, "leads", mine, "Expo")
    assert await _total(tg, tg.org_a, "leads", f"{KEY}.in={tag}") == 0
    r = await _call(tg, _admin(tg.org_a), "POST", "/crm/bulk?entity=leads",
                    {"field": "~tag.add", "value": tag})
    assert r.status_code == 422
    run = await _upload(tg, tg.org_a, CSV)
    r = await _call(tg, _admin(tg.org_a), "PATCH", f"/crm/imports/{run['id']}", {"tag_id": tag})
    assert r.status_code == 422
    assert await _total(tg, tg.org_b, "leads", f"{KEY}.in={tag}") == 1


async def test_r8_the_link_itself_holds_the_company(tg, app_engine) -> None:
    """A foreign key check skips RLS, so the key names the company too."""
    from sqlalchemy.exc import IntegrityError

    tag = await _made(tg, tg.org_b, "Expo")
    with pytest.raises(IntegrityError):
        _set(tg, "INSERT INTO crm_record_tags (organization_id, entity, tag_id, record_id) VALUES "
                 "(CAST(:o AS uuid), 'leads', CAST(:t AS uuid), gen_random_uuid())",
             o=tg.org_a, t=tag)


# ── 4. The name and the bounds ──────────────────────────────────────────────


async def test_r8_two_spellings_of_a_name_are_one_tag(tg, app_engine) -> None:
    ids = {await _made(tg, tg.org_a, n) for n in ("Expo 2026", "  expo   2026 ", "EXPO 2026")}
    assert len(ids) == 1
    other = await _made(tg, tg.org_a, "Expo 2027")
    r = await _call(tg, _admin(tg.org_a), "PATCH", f"{PATH}/{other}", {"name": "EXPO  2026"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "tag_taken"
    # Its own name in another case is a rename, and not a clash.
    kept = await _ok(tg, tg.org_a, "PATCH", f"{PATH}/{other}", {"name": "EXPO 2027"})
    assert kept["name"] == "EXPO 2027" and kept["id"] == other


@pytest.mark.parametrize("name", ["", "   ", "...", "a" * 41, "a,b", "a​b", "a\x00b"])
async def test_r8_a_bad_name_is_refused(tg, app_engine, name: str) -> None:
    assert (await _call(tg, _admin(tg.org_a), "POST", PATH, {"name": name})).status_code == 422


async def test_r8_the_bounds_of_a_company_and_of_a_record(tg, app_engine, monkeypatch) -> None:
    lead = _records(tg, tg.org_a, "leads", 1)[0]
    monkeypatch.setattr(tags, "MAX_TAGS", 3)
    monkeypatch.setattr(tags, "MAX_ON_RECORD", 2)
    for name in ("T1", "T2"):
        await _tag(tg, tg.org_a, "leads", lead, name)
    assert (await _tag(tg, tg.org_a, "leads", lead, "T3", 409))["detail"]["code"] == "too_many_tags"
    # The refusal rolled the new tag back too.
    assert len((await _ok(tg, tg.org_a, "GET", PATH))["tags"]) == 2
    await _made(tg, tg.org_a, "T3")
    r = await _call(tg, _admin(tg.org_a), "POST", PATH, {"name": "T4"})
    assert r.status_code == 409
    await _tag(tg, tg.org_a, "leads", lead, "t1")  # it has that one
    assert len({t["color"] for t in (await _ok(tg, tg.org_a, "GET", PATH))["tags"]}) == 3


async def test_r8_a_body_names_one_tag(tg, app_engine) -> None:
    lead = _records(tg, tg.org_a, "leads", 1)[0]
    for body in ({}, {"name": "A", "tag_id": str(uuid.uuid4())}, {"tag": "A"},
                 {"name": "A", "organization_id": tg.org_b}):
        r = await _call(tg, _admin(tg.org_a), "POST", f"{PATH}/on/leads/{lead}", body)
        assert r.status_code == 422, body
    for path in ("modules", "people"):
        r = await _call(tg, _admin(tg.org_a), "POST", f"{PATH}/on/{path}/{lead}", {"name": "A"})
        assert r.status_code == 422
    r = await _call(tg, _admin(tg.org_a), "GET", f"{PATH}/on/leads/not-an-id")
    assert r.status_code == 404


def test_the_colours_are_the_names_of_the_one_vocabulary() -> None:
    source = (_REPO / "workbench/control_plane/src/lib/statusAccent.ts").read_text(
        encoding="utf-8")
    listed = source.split("export const ACCENT_HUES = [", 1)[1].split("]", 1)[0]
    assert {h.strip().strip('"') for h in listed.split(",") if h.strip()} == set(tags.COLORS)


# ── 5. One filter ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("entity", list(TABLES))
async def test_r8_each_reader_counts_the_same(tg, app_engine, entity: str) -> None:
    ids = _records(tg, tg.org_a, entity, 7)
    # The same id under another entity is no match.
    other = "deals" if entity != "deals" else "leads"
    for i in ids[:3]:
        await _tag(tg, tg.org_a, entity, i, "Expo 2026")
    tag = await _made(tg, tg.org_a, "expo 2026")
    _set(tg, "INSERT INTO crm_record_tags (organization_id, entity, tag_id, record_id) VALUES "
             "(CAST(:o AS uuid), :e, CAST(:t AS uuid), CAST(:r AS uuid))",
         o=tg.org_a, e=other, t=tag, r=ids[5])
    for word in (f"{KEY}.in={tag}", f"{KEY}={tag}", f"{KEY}=EXPO%20%202026"):
        assert await _total(tg, tg.org_a, entity, word) == 3, word
    query = f"{KEY}.in={tag}"
    listed = await _ok(tg, tg.org_a, "GET", f"/crm/{entity}?{query}")
    assert {r["id"] for r in listed["rows"]} == set(ids[:3])
    document = await _ok(tg, tg.org_a, "GET", f"/crm/export/{entity}.csv?{query}")
    assert len(list(csv.reader(io.StringIO(document)))) - 1 == 3
    total = await _ok(tg, tg.org_a, "GET",
                      f"/crm/aggregate?entity={entity}&measure=count&group_by=owner&{query}")
    assert sum(g["value"] for g in total["groups"]) == 3
    run = await _draft(tg, tg.org_a, entity, {"field": "owner_email", "value": BEN},
                       query="&" + query)
    assert run["total"] == 3
    # With the search and the owner too, and near spellings.
    assert await _total(tg, tg.org_a, entity, f"{query}&owner={BEN}&q={entity}") == 3
    assert await _total(tg, tg.org_a, entity, f"{query}&q={entity}&near=also") == 3


async def test_r8_the_board_counts_what_the_list_counts(tg, app_engine) -> None:
    ids = _records(tg, tg.org_a, "deals", 6)
    for i in ids[:4]:
        await _tag(tg, tg.org_a, "deals", i, "Expo")
    query = f"{KEY}.in={await _made(tg, tg.org_a, 'Expo')}"
    board = await _ok(tg, tg.org_a, "GET", f"/crm/pipeline?{query}")
    assert sum(lane["count"] for lane in board["lanes"]) == 4
    assert sum(len(lane["rows"]) for lane in board["lanes"]) == 4


async def test_r8_two_tags_match_any_and_an_unknown_name_is_refused(tg, app_engine) -> None:
    ids = _records(tg, tg.org_a, "leads", 4)
    for i, name in ((0, "A1"), (1, "B1"), (1, "A1")):
        await _tag(tg, tg.org_a, "leads", ids[i], name)
    a, b = await _made(tg, tg.org_a, "A1"), await _made(tg, tg.org_a, "B1")
    assert await _total(tg, tg.org_a, "leads", f"{KEY}.in={a},{b}") == 2
    for word in (f"{KEY}=Nope", f"{KEY}=", f"{KEY}.in=,", f"{KEY}.in={a},Nope"):
        r = await _call(tg, _admin(tg.org_a), "GET", f"/crm/leads?{word}")
        assert r.status_code == 422, word
    r = await _call(tg, _admin(tg.org_a), "GET", f"/crm/leads?{KEY}=Nope")
    assert "Nope" in r.json()["detail"]["message"]
    # A total never counts all the records in silence, and a module refuses the key.
    r = await _call(tg, _admin(tg.org_a), "GET",
                    f"/crm/aggregate?entity=leads&measure=count&group_by=owner&{KEY}=Nope")
    assert r.status_code == 422
    # It works beside a custom field.
    assert await _total(tg, tg.org_a, "leads", f"{KEY}.in={a}&custom.score=9") == 0


async def test_r8_the_chat_reads_the_tag_filter_as_a_field(tg, app_engine, monkeypatch) -> None:
    assert await _ok(tg, tg.org_a, "GET", "/crm/fields/deals?groups=1") == []
    await _made(tg, tg.org_a, "Expo")
    for entity in TABLES:
        fields = await _ok(tg, tg.org_a, "GET", f"/crm/fields/{entity}?groups=1")
        assert [(f["key"], [o["label"] for o in f["options"]]) for f in fields
                if f["key"] == "~tag"] == [("~tag", ["Expo"])]
        plain = await _ok(tg, tg.org_a, "GET", f"/crm/fields/{entity}")
        assert "~tag" not in {f["key"] for f in plain}


# ── 6. The saved list, the rename and the delete ────────────────────────────


async def test_r8_a_saved_list_keeps_its_tag_through_a_rename_and_a_delete(tg, app_engine) -> None:
    ids = _records(tg, tg.org_a, "leads", 4)
    for i in ids[:2]:
        await _tag(tg, tg.org_a, "leads", i, "Expo")
    tag = await _made(tg, tg.org_a, "Expo")
    view = await _ok(tg, tg.org_a, "POST", "/crm/views", {
        "entity": "leads", "name": "Expo list", "filters": {"custom": {"~tag": ["EXPO"]}}},
        status=201)
    assert view["filters"]["custom"]["~tag"] == [tag]
    renamed = await _ok(tg, tg.org_a, "PATCH", f"{PATH}/{tag}", {"name": "Fair", "color": "red"})
    assert (renamed["id"], renamed["name"], renamed["color"]) == (tag, "Fair", "red")
    assert await _total(tg, tg.org_a, "leads", f"{KEY}.in={tag}") == 2
    listed = await _ok(tg, tg.org_a, "GET", f"{PATH}?counts=true")
    assert [(t["name"], t["records"]) for t in listed["tags"]] == [("Fair", 2)]
    await _ok(tg, tg.org_a, "DELETE", f"{PATH}/{tag}", status=204)
    assert await _total(tg, tg.org_a, "leads", "x=1") == 4, "no record goes"
    assert await _total(tg, tg.org_a, "leads", f"{KEY}.in={tag}") == 0
    assert _scalar(tg, "SELECT count(*) FROM crm_record_tags WHERE organization_id = "
                       "CAST(:o AS uuid)", o=tg.org_a) == 0
    assert (await _ok(tg, tg.org_a, "GET", "/crm/views?entity=leads"))[0]["filters"] == {
        "custom": {"~tag": [tag]}}


async def test_r8_the_history_has_a_rename_with_undo_and_a_delete_without(tg, app_engine) -> None:
    tag = await _made(tg, tg.org_a, "Expo")
    await _ok(tg, tg.org_a, "PATCH", f"{PATH}/{tag}", {"name": "Fair"})
    rows = (await _ok(tg, tg.org_a, "GET", "/crm/change-history?area=tag"))["rows"]
    assert len(rows) == 1 and "Expo" in rows[0]["summary"]
    undo = f"/crm/change-history/{rows[0]['id']}/undo"
    assert (await _call(tg, _member(tg.org_a), "POST", undo, {})).status_code in (403, 404)
    await _ok(tg, tg.org_a, "POST", undo, {})
    assert (await _ok(tg, tg.org_a, "GET", PATH))["tags"][0]["name"] == "Expo"
    await _ok(tg, tg.org_a, "DELETE", f"{PATH}/{tag}", status=204)
    last = (await _ok(tg, tg.org_a, "GET", "/crm/change-history?area=tag"))["rows"][0]
    assert "Deleted" in last["summary"] and last["reversible"] is False


# ── 7. The import and the bulk edit ─────────────────────────────────────────


async def _tagged(p: Any, org: str, tag: str) -> set[str]:
    return {str(r.record_id) for r in _rows(p, org, (
        "SELECT record_id FROM crm_record_tags WHERE organization_id = CAST(:o AS uuid) "
        f"AND tag_id = '{tag}'"))}


async def test_r8_an_import_tags_each_record_it_adds(tg, app_engine) -> None:
    tag = await _made(tg, tg.org_a, "Expo")
    run = await _import(tg, tg.org_a, CSV, patch={"tag_id": tag})
    assert run["tag_id"] == tag and run["counts"]["made"] == 3
    assert await _total(tg, tg.org_a, "leads", f"{KEY}.in={tag}") == 3
    back = await _ok(tg, tg.org_a, "POST", f"/crm/imports/{run['id']}/undo")
    assert back["counts"]["out"] == 3 and await _tagged(tg, tg.org_a, tag) == set()


async def test_r8_an_import_tags_a_record_that_was_here_only_when_it_updates(
    tg, app_engine,
) -> None:
    await _import(tg, tg.org_a, CSV)
    tag = await _made(tg, tg.org_a, "Expo")
    more = CSV + "Dev Nair,dev@x.test,,Gama\n"
    skip = await _import(tg, tg.org_a, more, patch={"tag_id": tag})
    assert skip["counts"]["made"] == 1 and len(await _tagged(tg, tg.org_a, tag)) == 1
    update = await _import(tg, tg.org_a, more + "Esha,e@x.test,,\n",
                           patch={"tag_id": tag, "on_match": "update"})
    assert update["counts"]["made"] == 1
    # The three others changed no value, and they have the tag now.
    assert update["counts"]["changed"] >= 2
    assert len(await _tagged(tg, tg.org_a, tag)) >= 4
    await _ok(tg, tg.org_a, "POST", f"/crm/imports/{update['id']}/undo")
    assert len(await _tagged(tg, tg.org_a, tag)) == 1, "the tag of the first import stays"


async def test_r8_the_undo_of_an_import_keeps_a_lead_that_a_person_tagged(tg, app_engine) -> None:
    tag = await _made(tg, tg.org_a, "Expo")
    run = await _import(tg, tg.org_a, CSV, patch={"tag_id": tag})
    lead = sorted(await _tagged(tg, tg.org_a, tag))[0]
    await _tag(tg, tg.org_a, "leads", lead, "VIP")
    back = await _ok(tg, tg.org_a, "POST", f"/crm/imports/{run['id']}/undo")
    assert (back["counts"]["out"], back["counts"]["kept"]) == (2, 1)


async def test_r8_a_tag_that_went_stops_the_start_and_loses_no_row(tg, app_engine) -> None:
    tag = await _made(tg, tg.org_a, "Expo")
    run = await _upload(tg, tg.org_a, CSV)
    path = f"/crm/imports/{run['id']}"
    await _ok(tg, tg.org_a, "PATCH", path, {"tag_id": tag})
    await _ok(tg, tg.org_a, "DELETE", f"{PATH}/{tag}", status=204)
    r = await _call(tg, _admin(tg.org_a), "POST", f"{path}/start")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "tag"
    cleared = await _ok(tg, tg.org_a, "PATCH", path, {"tag_id": ""})
    assert cleared["tag_id"] is None
    tag = await _made(tg, tg.org_a, "Expo")
    await _ok(tg, tg.org_a, "PATCH", path, {"tag_id": tag})
    await _ok(tg, tg.org_a, "POST", f"{path}/start")
    await _ok(tg, tg.org_a, "DELETE", f"{PATH}/{tag}", status=204)
    await _write(tg, tg.org_a, run["id"])
    assert (await _ok(tg, tg.org_a, "GET", path))["counts"]["made"] == 3


async def test_r8_a_bulk_edit_adds_a_tag_and_takes_it_back(tg, app_engine) -> None:
    ids = _records(tg, tg.org_a, "contacts", 5)
    tag = await _made(tg, tg.org_a, "Expo")
    await _tag(tg, tg.org_a, "contacts", ids[0], "Expo")
    fields = (await _ok(tg, tg.org_a, "GET", "/crm/bulk/fields/contacts"))["fields"]
    assert {f["key"] for f in fields} >= {"~tag.add", "~tag.drop"}
    add = {"field": "~tag.add", "value": tag}
    draft = await _draft(tg, tg.org_a, "contacts", add)
    assert draft["title"] == "Tag Expo added"
    assert draft["counts"] == {"change": 4, "same": 1, "gone": 0}
    done = await _bulk(tg, tg.org_a, "contacts", add)
    assert done["counts"]["changed"] == 4 and done["counts"]["skipped"] == 1
    assert await _tagged(tg, tg.org_a, tag) == set(ids)
    back = await _ok(tg, tg.org_a, "POST", f"/crm/bulk/{done['id']}/undo")
    assert back["counts"]["back"] == 4
    assert await _tagged(tg, tg.org_a, tag) == {ids[0]}, "a tag that was there before stays"


async def test_r8_a_bulk_edit_takes_a_tag_off_and_undo_puts_it_on(tg, app_engine) -> None:
    ids = _records(tg, tg.org_a, "deals", 4)
    tag = await _made(tg, tg.org_a, "Expo")
    await _bulk(tg, tg.org_a, "deals", {"field": "~tag.add", "value": tag, "ids": ids[:3]})
    drop = {"field": "~tag.drop", "value": tag}
    done = await _bulk(tg, tg.org_a, "deals", drop, query=f"&{KEY}.in={tag}")
    assert (done["total"], done["counts"]["changed"]) == (3, 3)
    assert await _tagged(tg, tg.org_a, tag) == set()
    _set(tg, "DELETE FROM crm_deals WHERE id = CAST(:i AS uuid)", i=ids[0])
    back = await _ok(tg, tg.org_a, "POST", f"/crm/bulk/{done['id']}/undo")
    assert (back["counts"]["back"], back["counts"]["kept"], back["counts"]["gone"]) == (2, 0, 1)
    assert await _tagged(tg, tg.org_a, tag) == set(ids[1:3])
    # A tag that was deleted since goes on none, and the Undo says it.
    again = await _bulk(tg, tg.org_a, "deals", drop)
    await _ok(tg, tg.org_a, "DELETE", f"{PATH}/{tag}", status=204)
    back = await _ok(tg, tg.org_a, "POST", f"/crm/bulk/{again['id']}/undo")
    assert (back["counts"]["back"], back["counts"]["kept"]) == (0, 2)


async def test_r8_a_tag_deleted_after_the_check_goes_on_no_record(tg, app_engine) -> None:
    _records(tg, tg.org_a, "leads", 3)
    tag = await _made(tg, tg.org_a, "Expo")
    run = await _draft(tg, tg.org_a, "leads", {"field": "~tag.add", "value": tag})
    await _ok(tg, tg.org_a, "DELETE", f"{PATH}/{tag}", status=204)
    await _ok(tg, tg.org_a, "POST", f"/crm/bulk/{run['id']}/start")
    await _write(tg, tg.org_a, run["id"])
    done = await _ok(tg, tg.org_a, "GET", f"/crm/bulk/{run['id']}")
    assert (done["state"], done["counts"].get("changed", 0), done["counts"]["bad"]) == ("done", 0, 3)
    assert done["left_out"][0]["why"] == "The tag was deleted."


async def test_r8_a_full_record_is_named_and_the_rest_go_on(tg, app_engine, monkeypatch) -> None:
    ids = _records(tg, tg.org_a, "leads", 3)
    monkeypatch.setattr(tags, "MAX_ON_RECORD", 1)
    await _tag(tg, tg.org_a, "leads", ids[0], "VIP")
    tag = await _made(tg, tg.org_a, "Expo")
    done = await _bulk(tg, tg.org_a, "leads", {"field": "~tag.add", "value": tag})
    assert (done["counts"]["changed"], done["counts"]["bad"]) == (2, 1)
    assert "which is the most" in done["left_out"][0]["why"]


# ── 8. A record that goes ───────────────────────────────────────────────────


def _links(p: Any, org: str) -> list[tuple[str, str]]:
    return [(r.entity, str(r.record_id)) for r in _rows(p, org, (
        "SELECT entity, record_id FROM crm_record_tags "
        "WHERE organization_id = CAST(:o AS uuid)"))]


async def _binned(p: Any, org: str, entity: str, record: str) -> str:
    """Tag the record, delete it, and give the id of its row in the bin."""
    await _tag(p, org, entity, record, "Expo")
    out = await _ok(p, org, "DELETE", f"/crm/{entity}/{record}")
    assert out["recycle_id"]
    return out["recycle_id"]


@pytest.mark.parametrize("entity", list(TABLES))
async def test_r8_a_restore_keeps_the_tags(tg, app_engine, monkeypatch, entity: str) -> None:
    monkeypatch.setattr(get_settings(), "crm_recycle_bin_orgs", "*", raising=False)
    ids = _records(tg, tg.org_a, entity, 2)
    await _tag(tg, tg.org_a, entity, ids[1], "Expo")
    entry = await _binned(tg, tg.org_a, entity, ids[0])
    tag = await _made(tg, tg.org_a, "Expo")
    assert (await _ok(tg, tg.org_a, "GET", f"{PATH}?counts=true"))["tags"][0]["records"] == 1
    assert await _total(tg, tg.org_a, entity, f"{KEY}.in={tag}") == 1
    await _ok(tg, tg.org_a, "POST", f"/crm/recycle/{entry}/restore")
    assert await _total(tg, tg.org_a, entity, f"{KEY}.in={tag}") == 2


async def test_r8_an_erase_leaves_no_link(tg, app_engine, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "crm_recycle_bin_orgs", "*", raising=False)
    ids = _records(tg, tg.org_a, "deals", 2)
    await _tag(tg, tg.org_a, "deals", ids[1], "Expo")
    entry = await _binned(tg, tg.org_a, "deals", ids[0])
    # Also after the flags went off: the erase is a request of a person.
    monkeypatch.setattr(get_settings(), "crm_recycle_bin_orgs", "", raising=False)
    monkeypatch.setattr(get_settings(), "crm_tags_orgs", "", raising=False)
    await _ok(tg, tg.org_a, "DELETE", f"/crm/recycle/{entry}", status=204)
    assert _links(tg, tg.org_a) == [("deals", ids[1])]


async def test_r8_the_daily_clean_up_leaves_no_link(tg, app_engine, monkeypatch) -> None:
    """The job binds each org. A row of 29 days, a record that is back with the same
    id, and the other org keep their tags."""
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.crm import recycle

    monkeypatch.setattr(get_settings(), "crm_recycle_bin_orgs", "*", raising=False)
    ids = _records(tg, tg.org_a, "leads", 4)
    theirs = _records(tg, tg.org_b, "leads", 1)[0]
    for i in ids[:3]:
        await _binned(tg, tg.org_a, "leads", i)
    await _binned(tg, tg.org_b, "leads", theirs)
    # The same id for another entity, and it is there.
    await _tag(tg, tg.org_a, "leads", ids[3], "Expo")
    _set(tg, "UPDATE crm_deleted_records SET deleted_at = now() - interval '31 days'")
    _set(tg, "UPDATE crm_deleted_records SET deleted_at = now() - interval '29 days' "
             "WHERE record_id = CAST(:r AS uuid)", r=ids[1])
    _set(tg, "INSERT INTO crm_leads (id, organization_id, lead_name, status_id) SELECT "
             "CAST(:r AS uuid), organization_id, 'Back', status_id FROM crm_leads "
             "WHERE id = CAST(:other AS uuid)", r=ids[2], other=ids[3])
    async with tenant_engine_scope(_app_dsn(tg)):
        token = bind_tenant(tg.org_a)
        try:
            await recycle.clean_up(tg.org_a)
        finally:
            release_tenant(token)
    assert sorted(_links(tg, tg.org_a)) == sorted(("leads", i) for i in ids[1:])
    assert _links(tg, tg.org_b) == [("leads", theirs)]


@pytest.mark.parametrize("entity", list(TABLES))
async def test_r8_a_delete_with_no_bin_leaves_no_link(
    tg, app_engine, monkeypatch, entity: str,
) -> None:
    monkeypatch.setattr(get_settings(), "crm_recycle_bin_orgs", "", raising=False)
    ids = _records(tg, tg.org_a, entity, 2)
    for i in ids:
        await _tag(tg, tg.org_a, entity, i, "Expo")
    await _ok(tg, tg.org_a, "DELETE", f"/crm/{entity}/{ids[0]}")
    assert _links(tg, tg.org_a) == [(entity, ids[1])]


@pytest.mark.parametrize("bin_orgs", ["", "*"])
async def test_r8_the_undo_of_an_import_leaves_no_link(
    tg, app_engine, monkeypatch, bin_orgs: str,
) -> None:
    monkeypatch.setattr(get_settings(), "crm_recycle_bin_orgs", bin_orgs, raising=False)
    tag = await _made(tg, tg.org_a, "Expo")
    run = await _import(tg, tg.org_a, CSV, patch={"tag_id": tag})
    assert len(_links(tg, tg.org_a)) == 3
    await _ok(tg, tg.org_a, "POST", f"/crm/imports/{run['id']}/undo")
    assert _links(tg, tg.org_a) == []


async def _on(p: Any, org: str, record: str, entity: str = "contacts") -> list[str]:
    got = await _ok(p, org, "GET", f"{PATH}/on/{entity}/{record}")
    return sorted(t["name"] for t in got["tags"])


async def _merged(p: Any, org: str, kept: str, gone: str, entity: str = "contacts") -> str:
    """Merge two records. It gives the id of the change, for the Undo."""
    seen = (await _ok(p, org, "GET", f"/crm/duplicates/{entity}/compare?keep={kept}"
                                     f"&other={gone}"))["seen"]
    return (await _ok(p, org, "POST", f"/crm/{entity}/{kept}/merge",
                      {"other": gone, "picks": [], "seen": seen}))["change_id"]


@pytest.fixture
def mg(tg, monkeypatch):
    for flag in ("crm_recycle_bin_orgs", "crm_merge_orgs"):
        monkeypatch.setattr(get_settings(), flag, "*", raising=False)
    return tg


@pytest.mark.parametrize("entity", ["leads", "contacts", "organizations"])
async def test_r8_a_merge_copies_the_tags_and_undo_takes_them_off(
    mg, app_engine, entity: str,
) -> None:
    """Mutations: no copy; a copy that names a tag that both had; a tag of a person goes."""
    kept, gone = _records(mg, mg.org_a, entity, 2)
    for record, name in ((kept, "Both"), (kept, "Mine"), (gone, "Both"), (gone, "Copied"),
                         (gone, "Off"), (gone, "Again")):
        await _tag(mg, mg.org_a, entity, record, name)
    change = await _merged(mg, mg.org_a, kept, gone, entity)
    assert await _on(mg, mg.org_a, kept, entity) == ["Again", "Both", "Copied", "Mine", "Off"]
    tag = await _made(mg, mg.org_a, "Copied")
    assert await _total(mg, mg.org_a, entity, f"{KEY}.in={tag}") == 1
    await _tag(mg, mg.org_a, entity, kept, "Later")
    off = await _made(mg, mg.org_a, "Off")
    await _ok(mg, mg.org_a, "DELETE", f"{PATH}/on/{entity}/{kept}/{off}")
    # A tag that an admin deletes since is gone from both.
    await _ok(mg, mg.org_a, "DELETE", f"{PATH}/{await _made(mg, mg.org_a, 'Again')}", status=204)
    await _ok(mg, mg.org_a, "POST", f"/crm/merges/{change}/undo")
    assert await _on(mg, mg.org_a, kept, entity) == ["Both", "Later", "Mine"]
    assert await _on(mg, mg.org_a, gone, entity) == ["Both", "Copied", "Off"]


async def _undo_merge(p: Any, change: str) -> None:
    await _ok(p, p.org_a, "POST", f"/crm/merges/{change}/undo")


@pytest.mark.parametrize("order", ["first_one_first", "last_one_first"])
async def test_r8_a_tag_that_a_later_merge_brought_too_stays(mg, app_engine, order) -> None:
    """Mutation: the Undo takes off each tag that it copied, and no merge after it."""
    o = mg.org_a
    kept, a, b = _records(mg, o, "contacts", 3)
    await _tag(mg, o, "contacts", a, "T")
    await _tag(mg, o, "contacts", a, "OnlyA")
    await _tag(mg, o, "contacts", b, "T")
    first = await _merged(mg, o, kept, a)
    second = await _merged(mg, o, kept, b)
    assert await _on(mg, o, kept) == ["OnlyA", "T"]
    if order == "first_one_first":
        await _undo_merge(mg, first)
        assert await _on(mg, o, kept) == ["T"], "B still is in the kept one, with its T"
        await _undo_merge(mg, second)
    else:
        await _undo_merge(mg, second)
        assert await _on(mg, o, kept) == ["OnlyA", "T"]
        await _undo_merge(mg, first)
    assert await _on(mg, o, kept) == []
    assert await _on(mg, o, a) == ["OnlyA", "T"] and await _on(mg, o, b) == ["T"]


async def test_r8_three_merges_hand_the_tag_on(mg, app_engine) -> None:
    o = mg.org_a
    kept, a, b, c = _records(mg, o, "contacts", 4)
    for record in (a, b, c):
        await _tag(mg, o, "contacts", record, "T")
    changes = [await _merged(mg, o, kept, r) for r in (a, b, c)]
    for n, change in enumerate(changes):
        await _undo_merge(mg, change)
        assert await _on(mg, o, kept) == ([] if n == 2 else ["T"]), n
    assert all([await _on(mg, o, r) == ["T"] for r in (a, b, c)])
    # The middle one first, then the first one: the last one still holds T.
    changes = [await _merged(mg, o, kept, r) for r in (a, b, c)]
    for change, left in ((changes[1], ["T"]), (changes[0], ["T"]), (changes[2], [])):
        await _undo_merge(mg, change)
        assert await _on(mg, o, kept) == left
    # The first one, then the last one: the middle one still holds T.
    changes = [await _merged(mg, o, kept, r) for r in (a, b, c)]
    for change, left in ((changes[0], ["T"]), (changes[2], ["T"]), (changes[1], [])):
        await _undo_merge(mg, change)
        assert await _on(mg, o, kept) == left


async def test_r8_an_erase_of_a_later_one_keeps_the_tag(mg, app_engine) -> None:
    """Mutation: no `_keep_tags` at the erase."""
    o = mg.org_a
    kept, a, b = _records(mg, o, "contacts", 3)
    await _tag(mg, o, "contacts", a, "T")
    await _tag(mg, o, "contacts", a, "OnlyA")
    await _tag(mg, o, "contacts", b, "T")
    first = await _merged(mg, o, kept, a)
    await _merged(mg, o, kept, b)
    rows = (await _ok(mg, o, "GET", "/crm/recycle"))["rows"]
    gone_b = next(r["id"] for r in rows if r["record_id"] == b)
    await _ok(mg, o, "DELETE", f"/crm/recycle/{gone_b}", status=204)
    await _undo_merge(mg, first)
    assert await _on(mg, o, kept) == ["T"]
    assert await _on(mg, o, a) == ["OnlyA", "T"]


async def test_r8_a_merge_holds_the_bound_of_a_record(mg, app_engine, monkeypatch) -> None:
    kept, gone = _records(mg, mg.org_a, "contacts", 2)
    monkeypatch.setattr(tags, "MAX_ON_RECORD", 3)
    for record, name in ((kept, "A"), (kept, "B"), (gone, "B"), (gone, "C"), (gone, "D")):
        await _tag(mg, mg.org_a, "contacts", record, name)
    seen = await _ok(mg, mg.org_a, "GET", f"/crm/duplicates/contacts/compare?keep={kept}"
                                          f"&other={gone}")
    assert seen["moves"] == ["1 tag"], "Compare counts the tag that the merge copies"
    change = await _merged(mg, mg.org_a, kept, gone)
    assert await _on(mg, mg.org_a, kept) == ["A", "B", "C"], "the oldest one comes first"
    await _ok(mg, mg.org_a, "POST", f"/crm/merges/{change}/undo")
    said = _rows(mg, mg.org_a, "SELECT summary FROM crm_change_log WHERE organization_id = "
                               "CAST(:o AS uuid) AND undoes_id IS NOT NULL")[0].summary
    assert "1 tag that it copied came off" in said and "0 rows" not in said, said
    assert await _on(mg, mg.org_a, kept) == ["A", "B"]
    assert await _on(mg, mg.org_a, gone) == ["B", "C", "D"]


async def test_r8_a_merge_while_an_admin_deletes_the_tag(mg, app_engine) -> None:
    """Mutation: a copy with no hold of the tag is a 500."""
    kept, gone = _records(mg, mg.org_a, "contacts", 2)
    await _tag(mg, mg.org_a, "contacts", gone, "Going")
    tag = await _made(mg, mg.org_a, "Going")
    with mg.admin_engine.connect() as held:
        held.execute(text("DELETE FROM crm_tags WHERE id = CAST(:t AS uuid)"), {"t": tag})
        task = asyncio.ensure_future(_merged(mg, mg.org_a, kept, gone))
        await asyncio.sleep(1.5)
        assert not task.done()
        held.commit()
        await task
    assert _links(mg, mg.org_a) == []


async def test_r8_an_erase_of_the_merged_one_keeps_the_tags_of_the_kept_one(
    mg, app_engine,
) -> None:
    kept, gone = _records(mg, mg.org_a, "contacts", 2)
    await _tag(mg, mg.org_a, "contacts", gone, "Copied")
    await _merged(mg, mg.org_a, kept, gone)
    entry = (await _ok(mg, mg.org_a, "GET", "/crm/recycle"))["rows"][0]["id"]
    await _ok(mg, mg.org_a, "DELETE", f"/crm/recycle/{entry}", status=204)
    assert _links(mg, mg.org_a) == [("contacts", kept)]


async def _waits_in_order(p: Any, first: dict, last: dict, doing: Any) -> None:
    """Hold the first link. *doing* waits for it, and it must not hold the last one."""
    sql = ("SELECT 1 FROM crm_record_tags WHERE tag_id = CAST(:t AS uuid) "
           "AND record_id = CAST(:r AS uuid) FOR UPDATE")
    with p.admin_engine.connect() as held, p.admin_engine.connect() as probe:
        held.execute(text(sql), first)
        task = asyncio.ensure_future(doing)
        try:
            await asyncio.sleep(1.5)
            assert not task.done(), "it must wait for the first link"
            assert probe.execute(text(sql + " NOWAIT"), last).fetchall()
        finally:
            probe.rollback()
            held.rollback()
            out = await task
    assert out.status_code in (200, 204), out.text


@pytest.mark.parametrize("what", ["tag", "record"])
async def test_r8_each_delete_takes_the_links_in_one_order(
    tg, app_engine, monkeypatch, what: str,
) -> None:
    """Mutation: a delete with no ORDER BY holds the last link first."""
    monkeypatch.setattr(get_settings(), "crm_recycle_bin_orgs", "", raising=False)
    records = sorted(_records(tg, tg.org_a, "leads", 2))
    ids = sorted([await _made(tg, tg.org_a, n) for n in ("A", "B")])
    pairs = ([(ids[0], r) for r in records] if what == "tag"
             else [(t, records[0]) for t in ids])
    for tag, record in reversed(pairs):  # the last one first, so a scan meets it first
        await _ok(tg, tg.org_a, "POST", f"{PATH}/on/leads/{record}", {"tag_id": tag})
    path = f"{PATH}/{ids[0]}" if what == "tag" else f"/crm/leads/{records[0]}"
    first, last = ({"t": t, "r": r} for t, r in pairs)
    await _waits_in_order(tg, first, last, _call(tg, _admin(tg.org_a), "DELETE", path))
    assert _links(tg, tg.org_a) == []


async def test_r8_a_draft_with_a_tag_starts_after_the_tags_go_off(
    tg, app_engine, monkeypatch,
) -> None:
    tag = await _made(tg, tg.org_a, "Expo")
    run = await _upload(tg, tg.org_a, CSV)
    await _ok(tg, tg.org_a, "PATCH", f"/crm/imports/{run['id']}", {"tag_id": tag})
    monkeypatch.setattr(get_settings(), "crm_tags_orgs", "", raising=False)
    r = await _call(tg, _admin(tg.org_a), "PATCH", f"/crm/imports/{run['id']}", {"tag_id": tag})
    assert r.json()["detail"]["message"] == "Your CRM has no tags now."
    started = await _ok(tg, tg.org_a, "POST", f"/crm/imports/{run['id']}/start")
    assert started["tag_id"] is None
    await _write(tg, tg.org_a, run["id"])
    assert (await _ok(tg, tg.org_a, "GET", f"/crm/imports/{run['id']}"))["counts"]["made"] == 3
    assert _links(tg, tg.org_a) == []


# ── 9. Quiet ────────────────────────────────────────────────────────────────


async def test_r8_a_tag_moves_no_time_and_sends_nothing(tg, app_engine, monkeypatch) -> None:
    from gateway.routes.crm import core

    def loud(*_a: Any, **_k: Any) -> None:
        raise AssertionError("a tag sends nothing")

    for name in ("emit", "emit_crm_event", "publish_event"):
        if hasattr(core, name):
            monkeypatch.setattr(core, name, loud)
    lead = _records(tg, tg.org_a, "leads", 1)[0]
    before = _rows(tg, tg.org_a, "SELECT * FROM crm_leads WHERE organization_id = "
                                 "CAST(:o AS uuid)")[0]
    await _tag(tg, tg.org_a, "leads", lead, "Expo")
    tag = await _made(tg, tg.org_a, "Expo")
    off = await _ok(tg, tg.org_a, "DELETE", f"{PATH}/on/leads/{lead}/{tag}")
    assert off["tags"] == []
    await _ok(tg, tg.org_a, "DELETE", f"{PATH}/on/leads/{lead}/{tag}")  # again: no error
    after = _rows(tg, tg.org_a, "SELECT * FROM crm_leads WHERE organization_id = "
                                "CAST(:o AS uuid)")[0]
    assert tuple(before) == tuple(after)
