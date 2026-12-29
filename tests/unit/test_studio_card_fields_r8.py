"""R8: what the server says of the fields of a Studio approval card (task 6775).

Spec: ``project-docs/specs/external_agent_access.md`` §19.5 ("The card").

The store keeps a percent in basis points and a duration in seconds. The stored
call holds that number, so ``card.fields`` holds the type of each field. These
tests run the real door on a real Postgres (``TENANT_LADDER_DATABASE_URL``).

Mutations, each one red here:

* read a type from the body in ``_place_types``: the first test fails;
* drop ``_types_unmoved`` of ``_run_spend``: the spend of the moved type writes;
* drop the ``types`` of ``open_studio_request``: the second ask gives the old card;
* drop the ``lock_package`` of ``_types_unmoved``: the type moves under the wait, and it writes;
* drop the sort of ``clean_fields``: a field that only moves refuses the spend;
* drop the ``MAX_CARD_LINKS`` test: 51 links give 51 names;
* read the names as the owner: a member who may not read the customer gets its name;
* call ``_relation_names`` once for all targets: a vendor shows the name of a customer;
* leave the lines, or the bounds of a rating, out of the comparison: the spend writes;
* give each title in ``_link_name``: the id of the record with no title shows.

The sensitive name stays out in ``objects_store.record_titles``, for each viewer. That
rule is not of this task. The test here holds that the card adds no way around it.
"""

from __future__ import annotations

import asyncio
import copy
import json
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from acb_common.studio_access import Viewer
from gateway import app_requests
from gateway.routes.studio import invoke
from gateway.studio import objects_store, packages_store
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_file_upload_r8 import (  # noqa: F401
    ANA,
    OWEN,
    TAG,
    _admin,
    _approve,
    _delegated,
    _oid,
    _record,
    _route,
    _run,
    cards,
    world,
)

pytestmark = _DB_GATE

MANIFEST: dict[str, Any] = {
    "studio": 1, "id": f"stufile{TAG}-quote", "name": "Quotes", "purpose": "Send quotes.",
    "objects": [
        {"name": "customer", "fields": [{"key": "name", "type": "text"}]},
        {"name": "quote", "fields": [
            {"key": "title", "type": "text"},
            {"key": "discount", "type": "percent"},
            {"key": "effort", "type": "duration"},
            {"key": "score", "type": "rating", "min": 0, "max": 10},
            {"key": "stars", "type": "rating"},
            {"key": "email", "type": "email"},
            {"key": "note", "type": "text"},
            {"key": "customer", "type": "relation", "to": "customer"},
            {"key": "others", "type": "relation", "to": "customer", "many": True},
            {"key": "items", "type": "relation", "to": "quote_line", "lines": "quote"}]},
        {"name": "quote_line", "fields": [
            {"key": "quote", "type": "relation", "to": "quote", "hot": True},
            {"key": "what", "type": "text"}, {"key": "email", "type": "email"},
            {"key": "tax", "type": "percent"},
            {"key": "maker", "type": "relation", "to": "customer"}]},
    ],
    "actions": [{"id": "customers", "uses": "object:customer.list"},
                {"id": "add", "uses": "object:quote.create"},
                {"id": "change", "uses": "object:quote.update"},
                {"id": "remove", "uses": "object:quote.delete"}],
}


async def _quotes(w: Any, manifest: Any = MANIFEST) -> str:
    status, got = await _route("create_package", w.a, OWEN, payload=manifest)
    assert status == 200, got
    pid = str(got["package"]["id"])
    status, got = await _route("publish", w.a, OWEN, pid, payload={})
    assert status == 200, got
    w.pid = pid
    return pid


async def _ask(w: Any, action: str, payload: Any) -> tuple[str, dict[str, Any]]:
    """Ask, and read the card back as the member's browser does."""
    invoke._IN_FLIGHT.clear()
    status, asked = await _delegated(w, OWEN, action, payload)
    assert status == 202, asked
    rid = str(asked["request_id"])
    async with tenant_session(w.a) as db:
        seen = await app_requests.read_request(db, org=w.a, member=OWEN, request_id=rid)
    assert seen is not None
    return rid, seen["card"]


async def _data_of(w: Any, rid: str) -> dict[str, Any]:
    async with tenant_session(w.a) as db:
        rec = await objects_store.get_record(db, await _oid(w.a, w.pid, "quote"), rid,
                                             package_id=w.pid, viewer=Viewer(OWEN))
    assert rec is not None
    return rec.data


def _retype(w: Any, key: str, kind: str) -> None:
    """Give a stored field another type, as an object that went and came back."""
    _admin(w, "UPDATE studio_object_fields SET type = :t WHERE key = :k AND object_id IN "
              "(SELECT id FROM studio_objects WHERE package_id = CAST(:p AS uuid) AND name = 'quote')",
           t=kind, k=key, p=w.pid)


def test_r8_the_card_holds_the_stored_type_of_each_field_and_no_word_of_the_caller(
        world, cards) -> None:  # noqa: F811
    """The types are those of the stored object, once for each lines field. A
    ``type`` that the caller sends is only a key that the object does not hold."""
    async def go() -> Any:
        await _quotes(world)
        return await _ask(world, "add", {"data": {
            "discount": 10, "effort": 5400, "score": 7, "stars": 4, "type": "number",
            "items": [{"data": {"what": "Oven", "tax": 1800}}, {"data": {"tax": 500}}]}})

    _, card = _run(world, go)
    assert card["fields"] == {"types": [
        {"field": "discount", "type": "percent"}, {"field": "effort", "type": "duration"},
        {"field": "score", "type": "rating", "min": 0, "max": 10},
        {"field": "stars", "type": "rating", "min": 1, "max": 5},
        {"field": "tax", "type": "percent", "list": "items"},
        {"field": "what", "type": "text", "list": "items"}]}


def test_r8_the_card_names_each_linked_record_and_holds_no_id(world, cards) -> None:  # noqa: F811
    """A record of the same app gives its name, on one line and with no hidden
    character. A record with no title and a record that is not there give None."""
    async def go() -> Any:
        pid = await _quotes(world)
        one = await _record(world.a, OWEN, pid, "customer", {"name": "Lotus\nPackaging\u202e"})
        two = await _record(world.a, OWEN, pid, "customer", {"name": "Sai Bearings"})
        bare = await _record(world.a, OWEN, pid, "customer", {})
        gone = str(uuid.uuid4())
        _, card = await _ask(world, "add", {"data": {
            "customer": {"id": one}, "others": [{"id": two}, {"id": bare}, {"id": gone}],
            "items": [{"data": {"what": "A"}}, {"data": {"maker": {"id": two.upper()}}}]}})
        _, alone = await _ask(world, "add", {"data": {"customer": {"id": gone}}})
        return card, alone, (one, two, bare, gone)

    card, alone, ids = _run(world, go)
    assert card["fields"]["names"] == [
        {"field": "customer", "names": ["Lotus Packaging\ufffd"]},
        {"field": "others", "names": ["Sai Bearings", None, None]},
        {"field": "maker", "list": "items", "line": 2, "names": ["Sai Bearings"]}]
    assert "names" not in alone["fields"]
    for one in ids:
        assert one not in json.dumps([card, alone]).lower()


def test_r8_a_sensitive_name_of_a_linked_record_stays_off_the_card(
        world, cards, monkeypatch) -> None:  # noqa: F811
    """The store gives no sensitive title (SHARE-2b), so the card holds no name and no id."""
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", "*")
    manifest = copy.deepcopy(MANIFEST)
    manifest["objects"].insert(0, {"name": "patient", "fields": [
        {"key": "name", "type": "text", "sensitivity": "personal"}]})
    manifest["objects"][2]["fields"].append({"key": "patient", "type": "relation", "to": "patient"})
    manifest["actions"].append({"id": "patients", "uses": "object:patient.list"})

    async def go() -> Any:
        pid = await _quotes(world, manifest)
        who = await _record(world.a, OWEN, pid, "patient", {"name": "Secret Patient"})
        one = await _record(world.a, OWEN, pid, "customer", {"name": "Lotus"})
        _, card = await _ask(world, "add", {"data": {"patient": {"id": who}, "customer": {"id": one}}})
        return card, who

    card, who = _run(world, go)
    assert card["fields"]["names"] == [{"field": "customer", "names": ["Lotus"]}]
    assert "Secret" not in json.dumps(card) and who not in json.dumps(card)


def test_r8_a_blank_that_the_store_drops_is_named_and_stays_unwritten(world, cards) -> None:  # noqa: F811
    """An update resends "" for an email. The store keeps the old value, and the
    card says so. A blank text field is a change, and a new line drops nothing."""
    async def go() -> Any:
        pid = await _quotes(world)
        rid = await _record(world.a, OWEN, pid, "quote", {"email": "a@example.in", "note": "Old"})
        lid = await _record(world.a, OWEN, pid, "quote_line", {
            "quote": {"id": rid}, "email": "b@example.in"})
        ask, card = await _ask(world, "change", {"id": rid, "data": {
            "email": "", "note": "", "items": [
                {"id": lid, "data": {"email": " "}}, {"data": {"email": "", "what": "New"}}]}})
        await _approve(world, OWEN, ask)
        spent = await _delegated(world, OWEN, "change", None, ask)
        _, made = await _ask(world, "add", {"data": {"email": "", "title": "New"}})
        return card, made, spent, await _data_of(world, rid)

    card, made, (status, answer), data = _run(world, go)
    assert card["fields"]["blanks"] == [
        {"field": "email"}, {"field": "email", "list": "items", "line": 1}]
    assert "blanks" not in made["fields"]
    assert status == 200, answer
    assert data["email"] == "a@example.in" and data["note"] == ""


def test_r8_a_type_that_moved_after_the_ask_writes_nothing_and_a_new_ask_gives_a_new_card(
        world, cards) -> None:  # noqa: F811
    """The card says "0.1%" for 10. Then the field is a plain number. The same ask
    opens a card with the new type, and the spend of the first one is 409. The
    second one runs. A card with no types (older than this task) runs as before."""
    async def go() -> Any:
        pid = await _quotes(world)
        rid = await _record(world.a, OWEN, pid, "quote", {"title": "One", "discount": 5})
        body = {"id": rid, "data": {"discount": 10}}
        first, _ = await _ask(world, "change", body)
        again, _ = await _ask(world, "change", body)
        await _approve(world, OWEN, first)
        _retype(world, "discount", "number")
        second, card = await _ask(world, "change", body)
        refused = await _delegated(world, OWEN, "change", None, first)
        kept = await _data_of(world, rid)
        await _approve(world, OWEN, second)
        ran = await _delegated(world, OWEN, "change", None, second)
        old, _ = await _ask(world, "change", {"id": rid, "data": {"discount": 20}})
        _admin(world, "UPDATE pm_agent_run_activities SET content_metadata = "
                      "content_metadata #- '{request,card,fields}' WHERE id = CAST(:r AS uuid)", r=old)
        found, _ = await _ask(world, "change", {"id": rid, "data": {"discount": 20}})
        assert found == old  # an open card with no types still answers
        _retype(world, "discount", "percent")
        await _approve(world, OWEN, old)
        old_ran = await _delegated(world, OWEN, "change", None, old)
        return first, again, second, card, refused, kept, ran, old_ran

    first, again, second, card, refused, kept, ran, old_ran = _run(world, go)
    assert first == again != second
    assert card["fields"]["types"] == [{"field": "discount", "type": "number"}]
    assert refused[0] == 409 and refused[1]["code"] == "record_changed", refused
    assert refused[1]["message"] == invoke.FIELDS_MOVED_TEXT
    assert kept["discount"] == 5
    assert ran[0] == 200, ran
    assert old_ran[0] == 200, old_ran


def test_r8_a_type_that_moves_while_the_spend_waits_for_the_lock_writes_nothing(
        world, cards) -> None:  # noqa: F811
    """A publish that moves the data holds the org lock and has not committed. The
    spend waits, and it reads the types only when it holds the lock."""
    async def go() -> Any:
        pid = await _quotes(world)
        rid = await _record(world.a, OWEN, pid, "quote", {"title": "One", "discount": 5})
        ask, _ = await _ask(world, "change", {"id": rid, "data": {"discount": 10}})
        await _approve(world, OWEN, ask)
        async with tenant_session(world.a) as holder:
            await objects_store.lock_org(holder)
            await holder.execute(text(
                "UPDATE studio_object_fields SET type = 'number' WHERE key = 'discount' "
                "AND object_id = CAST(:o AS uuid)"), {"o": await _oid(world.a, pid, "quote")})
            spend = asyncio.create_task(_delegated(world, OWEN, "change", None, ask))
            await asyncio.sleep(0.5)
            waited = not spend.done()
        return waited, await spend, await _data_of(world, rid)

    waited, (status, answer), data = _run(world, go)
    assert waited
    assert status == 409 and answer["message"] == invoke.FIELDS_MOVED_TEXT, answer
    assert data["discount"] == 5


def test_r8_a_field_that_only_moves_keeps_the_card_and_the_spend(world, cards) -> None:  # noqa: F811
    async def go() -> Any:
        pid = await _quotes(world)
        rid = await _record(world.a, OWEN, pid, "quote", {"title": "One"})
        body = {"id": rid, "data": {"discount": 10, "effort": 60}}
        first, _ = await _ask(world, "change", body)
        _admin(world, "UPDATE studio_object_fields SET position = 90 WHERE key = 'discount' "
                      "AND object_id = CAST(:o AS uuid)", o=await _oid(world.a, pid, "quote"))
        again, _ = await _ask(world, "change", body)
        await _approve(world, OWEN, first)
        return first, again, await _delegated(world, OWEN, "change", None, first)

    first, again, (status, answer) = _run(world, go)
    assert first == again
    assert status == 200, answer


def test_r8_a_link_to_a_record_of_another_object_gets_no_name(world, cards) -> None:  # noqa: F811
    """The same id in a customer field and in a quote field names the customer only."""
    manifest = copy.deepcopy(MANIFEST)
    manifest["objects"][1]["fields"].append({"key": "before", "type": "relation", "to": "quote"})
    manifest["actions"].append({"id": "quotes", "uses": "object:quote.list"})

    async def go() -> Any:
        pid = await _quotes(world, manifest)
        one = {"id": await _record(world.a, OWEN, pid, "customer", {"name": "Lotus"})}
        old = {"id": await _record(world.a, OWEN, pid, "quote", {"title": "Oven line"})}
        _, wrong = await _ask(world, "add", {"data": {"customer": one, "before": one}})
        _, right = await _ask(world, "add", {"data": {"customer": one, "before": old}})
        return wrong, right

    wrong, right = _run(world, go)
    assert wrong["fields"]["names"] == [{"field": "customer", "names": ["Lotus"]}]
    assert right["fields"]["names"] == [{"field": "customer", "names": ["Lotus"]},
                                        {"field": "before", "names": ["Oven line"]}]


def test_r8_the_names_are_read_as_the_member_and_not_as_the_owner(world, cards) -> None:  # noqa: F811
    """Only HR reads a customer here, and the owner. ANA has no role, so she gets no name."""
    manifest = copy.deepcopy(MANIFEST)
    manifest["roles"] = ["hr"]
    manifest["objects"][0]["access"] = [{"role": "hr", "read": "all"}]

    async def go() -> Any:
        pid = await _quotes(world, manifest)
        data = {"customer": {"id": await _record(world.a, OWEN, pid, "customer", {"name": "Lotus"})}}
        got = {}
        async with tenant_session(world.a) as db:
            package = await packages_store.get_package(db, OWEN, pid)
            obj = await objects_store.get_object_by_name(db, "quote", package_id=pid)
            for who in (OWEN, ANA):
                got[who] = (await invoke._ask_fields(
                    db, world.a, who, package, obj, {"data": data}, (data, [])))["names"]
        return got

    got = _run(world, go)
    assert got == {OWEN: [{"field": "customer", "names": ["Lotus"]}], ANA: []}


@pytest.mark.parametrize(("data", "sql"), [
    ({"items": [{"data": {"tax": 500}}]},
     "UPDATE studio_object_fields SET type = 'number' WHERE key = 'tax'"),
    ({"score": 7},
     "UPDATE studio_object_fields SET spec = jsonb_set(spec, '{max}', '100') WHERE key = 'score'"),
])
def test_r8_a_line_type_or_a_rating_bound_that_moved_writes_nothing(
        world, cards, data, sql) -> None:  # noqa: F811
    async def go() -> Any:
        pid = await _quotes(world)
        rid = await _record(world.a, OWEN, pid, "quote", {"title": "One"})
        ask, _ = await _ask(world, "change", {"id": rid, "data": data})
        await _approve(world, OWEN, ask)
        _admin(world, sql + " AND object_id IN (SELECT id FROM studio_objects "
                            "WHERE package_id = CAST(:p AS uuid))", p=pid)
        return await _delegated(world, OWEN, "change", None, ask)

    status, answer = _run(world, go)
    assert status == 409 and answer["message"] == invoke.FIELDS_MOVED_TEXT, answer


def test_r8_a_long_list_of_links_gets_no_names(world, cards) -> None:  # noqa: F811
    """The card draws 50 names of a value at most, so the store keeps no more."""
    async def go() -> Any:
        pid = await _quotes(world)
        one = {"id": await _record(world.a, OWEN, pid, "customer", {"name": "Lotus"})}
        _, most = await _ask(world, "add", {"data": {"others": [one] * 50}})
        _, over = await _ask(world, "add", {"data": {"others": [one] * 51, "customer": one}})
        _, five = await _ask(world, "add", {"data": {"items": [
            {"data": {"what": str(n), "maker": one}} for n in range(5)], "others": [one] * 50}})
        return most, over, five

    most, over, five = _run(world, go)
    assert most["fields"]["names"] == [{"field": "others", "names": ["Lotus"] * 50}]
    assert over["fields"]["names"] == [{"field": "customer", "names": ["Lotus"]}]
    assert len(five["fields"]["names"]) == 6


def test_r8_a_delete_says_nothing_of_a_field(world, cards) -> None:  # noqa: F811
    async def go() -> Any:
        pid = await _quotes(world)
        rid = await _record(world.a, OWEN, pid, "quote", {"title": "One"})
        ask, card = await _ask(world, "remove", {"id": rid})
        await _approve(world, OWEN, ask)
        return card, await _delegated(world, OWEN, "remove", None, ask)

    card, (status, answer) = _run(world, go)
    assert "fields" not in card
    assert status == 200, answer
