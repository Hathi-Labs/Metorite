"""FILES-1a (task 6748): a photo or a file of a linked WhatsApp group is kept.

Spec: ``project-docs/specs/team_chats.md`` §7.15. Code:
``gateway/team_channels/files.py``, ``gateway/routes/team_chats/group_files.py``
and ``gateway/routes/team_chats/wa_door.py``. Migration 860.

Each request goes through the REAL gateway app and a REAL Postgres, sealed and
signed by ``_wa_door_kit.py``. The object store is a fake in memory.

Mutation table (R7).

| # | Mutation | Test that fails |
|---|---|---|
| M1 | ``asked`` skips the flag | ``test_off_the_flag_nothing_is_asked_for_and_the_door_is_shut`` |
| M2 | ``asked`` skips the sender | ``test_a_file_with_the_id_of_another_person_is_not_asked_for`` |
| M3 | ``_record`` skips the link, the device or the flag | ``test_a_change_during_the_put_leaves_no_row_and_no_object`` |
| M16 | ``_record`` compares no link id | the same test, ``_relink`` |
| M17 | ``_record`` takes no shared lock on the device or the link | ``test_a_change_after_the_last_check_waits_and_takes_the_row`` |
| M4 | ``take`` keeps the object with no row | ``test_a_change_during_the_put_leaves_no_row_and_no_object`` |
| M5 | ``apply_change`` keeps the file | ``test_each_cause_takes_the_file`` |
| M6 | ``unlink_group`` or the Disconnect keeps the files | the same test |
| M7 | the trigger writes no key | ``test_the_sweep_deletes_the_object_of_each_removed_file`` |
| M8 | the brake counts the drops | the same test |
| M9 | the brake goes | ``test_the_sweep_keeps_many_orphans_and_a_young_one`` |
| M10 | the caps go | ``test_a_file_over_a_cap_has_a_state_and_no_bytes`` |
| M11 | the policy of the table goes | ``test_an_org_reads_no_file_of_another_org`` |
| M12 | ``lock_channel`` goes | ``test_an_unlink_takes_the_group_first`` |
| M15 | a Disconnect locks a group, or drops the files with the device row held | ``test_a_busy_group_stops_no_disconnect`` |
| M16 | a file locks the device before the link | ``test_a_file_takes_the_link_before_the_device`` |
| M13 | the guard of an org with no row goes | ``test_a_database_with_no_file_deletes_no_object`` |
| M14 | the purge has no deadline or runs first | ``test_a_store_that_hangs_holds_no_teardown_and_no_answer`` |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_chats_files_r8.py -v -rs

Without the database each R8 test SKIPS, and a skip is not a pass.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

import structlog
from acb_common import get_settings, object_store
from gateway.jobs import daily_cap
from gateway.routes.team_chats import group_files, sweep, wa_door
from gateway.team_channels import chat_admin, chat_read, files, store, wa_link
from sqlalchemy.exc import DBAPIError

from tests.unit import _r8_lists as r8_lists
from tests.unit import _wa_door_kit as kit
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

FILE = "/internal/team-chats/file"
TAG = uuid.uuid4().hex[:8]
PDF = b"%PDF-1.7 " + kit.SECRET_TEXT.encode()
JPG = b"\xff\xd8\xff\xe0 a photo"


def _email(key: str) -> str:
    return f"{key}.{TAG}@wa-files.test"


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_team_chats_files_r8.py" in r8_lists.must_run()


# ── The world ───────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 - a fixture
    p = promoted
    w = SimpleNamespace(p=p, a=p.org_a, b=p.org_b,
                        dsn=p.app_url.render_as_string(hide_password=False))
    for key, org in (("admin", w.a), ("asha", w.a), ("bea", w.b)):
        kit.person(p, org, _email(key))
    yield w
    for org in (w.a, w.b):
        kit.admin(p, org, "DELETE FROM app_user WHERE email LIKE :t", t=f"%.{TAG}@%")


class Bucket:
    """The object store in memory. ``during`` runs in the middle of a put."""

    def __init__(self) -> None:
        self.on = True
        self.objects: dict[str, tuple[bytes, datetime]] = {}
        self.during: Any = None
        #: `took_it`: the store takes the bytes, and then the put fails.
        self.put_fault = self.delete_fault = self.took_it = False
        self.tries = 0

    async def put(self, app: str, data: bytes, *, organization_id: str, key: str,
                  **_kw: Any) -> Any:
        assert self.on, "a put with the store off"
        if self.put_fault and not self.took_it:
            raise object_store.ObjectStoreError(kit.SECRET_TEXT)
        self.objects[key] = (data, datetime.now(UTC))
        if self.put_fault:
            raise object_store.ObjectStoreError(kit.SECRET_TEXT)
        if self.during is not None:
            await self.during()
        return SimpleNamespace(key=key)

    async def delete(self, key: str, *, organization_id: str) -> None:
        assert key.startswith(f"{organization_id}/team-chats/")
        self.tries += 1
        if self.delete_fault:
            raise object_store.ObjectStoreError(kit.SECRET_TEXT)
        self.objects.pop(key, None)

    async def list(self, app: str, *, organization_id: str, **_kw: Any) -> list[Any]:
        return [object_store.ListedKey(k, at) for k, (_, at) in self.objects.items()
                if k.startswith(f"{organization_id}/{app}/")]

    def orphan(self, org: str, age: timedelta) -> str:
        key = object_store.new_key("team-chats", organization_id=org)
        self.objects[key] = (b"x", datetime.now(UTC) - age)
        return key


@pytest.fixture
def ns(world, monkeypatch):
    kit.open_door(monkeypatch, world.a, world.b)
    s = get_settings()
    monkeypatch.setattr(s, "team_chats_files_orgs", f"{world.a},{world.b}", raising=False)
    world.bucket, world.used, world.count = Bucket(), [], 0
    monkeypatch.setattr(object_store, "enabled", lambda: world.bucket.on)
    monkeypatch.setattr(object_store, "put_bytes", world.bucket.put)
    monkeypatch.setattr(object_store, "delete", world.bucket.delete)
    monkeypatch.setattr(object_store, "list_keys", world.bucket.list)

    async def reserve(namespace: str, org: str, day: str, cap: int, **_kw: Any) -> bool:
        world.used.append((namespace, org, cap))
        return len(world.used) <= cap

    async def used(_namespace: str, _org: str, _day: str) -> int:
        return world.count

    monkeypatch.setattr(daily_cap, "reserve", reserve)
    monkeypatch.setattr(daily_cap, "used", used)
    for org, device in ((world.a, kit.DEVICE_A), (world.b, kit.DEVICE_B)):
        kit.admin(world.p, org, "INSERT INTO team_chat_wa_devices (organization_id, state, "
                                "device_jid) VALUES (CAST(:o AS uuid), 'connected', :d)", d=device)
    yield world
    for org in (world.a, world.b):
        for table in ("team_chat_wa_devices", "team_channels", "team_channel_file_drops"):
            kit.admin(world.p, org,
                      f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)")


async def _link(w: Any) -> str:
    async with kit.bound(w.dsn, w.a) as db:
        linked = await wa_link.link_group(
            db, _email("admin"), kit.GROUP, "Pune sales", [_email("asha")], notice_confirmed=True)
    return linked.channel_id


async def _say(w: Any, mid: str = "M1", **kw: Any) -> kit.Answer:
    """The ingest of one message, a document by default."""
    kw = {"kind": "media", "body": "", "media_name": "Offer.pdf", **kw}
    return await kit.send(w.dsn, kit.INGEST, w.a,
                          kit.batch(kit.DEVICE_A, kit.GROUP, kit.message(mid, **kw)))


async def _send(w: Any, mid: str = "M1", file: bytes = PDF, *, org: str | None = None,
                **kw: Any) -> kit.Answer:
    body = {"device": kit.DEVICE_A, "group_id": kit.GROUP, "id": mid, **kw}
    if "too_large" not in body:
        body.setdefault("data", base64.b64encode(file).decode())
    return await kit.send(w.dsn, FILE, org or w.a, body)


def _rows(w: Any) -> list[tuple[Any, ...]]:
    return [tuple(r) for r in kit.admin(
        w.p, w.a, "SELECT state, kind, mime, name, size_bytes, sha256, object_key, content "
                  "FROM team_channel_files WHERE organization_id = CAST(:o AS uuid) "
                  "ORDER BY created_at")]


def _states(w: Any) -> list[str]:
    return [r[0] for r in _rows(w)]


# ── The way in ──────────────────────────────────────────────────────────────

@_DB_GATE
@pytest.mark.parametrize("in_store", [True, False])
async def test_a_photo_and_a_pdf_are_kept(ns, in_store) -> None:
    ns.bucket.on = in_store
    await _link(ns)
    assert (await _say(ns)).body == {"stored": ["M1"], "files": ["M1"]}
    assert (await _say(ns, "M2", media_name="")).body == {"stored": ["M2"], "files": ["M2"]}
    for mid, data in (("M1", PDF), ("M2", JPG)):
        got = await _send(ns, mid, data)
        assert (got.status, got.signed, got.body) == (200, True, {})
    pdf, jpg = _rows(ns)
    assert pdf[:6] == ("stored", "document", "application/pdf", "Offer.pdf", len(PDF),
                       hashlib.sha256(PDF).hexdigest())
    assert jpg[:5] == ("stored", "image", "image/jpeg", None, len(JPG))
    for row, data in ((pdf, PDF), (jpg, JPG)):
        if in_store:
            assert ns.bucket.objects[row[6]][0] == data and row[7] is None
        else:
            assert row[6] is None and bytes(row[7]) == data
    # A repeat asks for nothing, and a second send changes nothing.
    assert (await _say(ns)).body == {"stored": ["M1"]}
    assert (await _send(ns, "M1", JPG)).body == {}
    assert _rows(ns) == [pdf, jpg] and len(ns.bucket.objects) == (2 if in_store else 0)


@_DB_GATE
async def test_only_a_media_message_is_asked_for(ns) -> None:
    await _link(ns)
    assert (await _say(ns, "T1", kind="text", body="hi", media_name="")).body == {"stored": ["T1"]}
    for mid in ("T1", "NONE"):
        assert (await _send(ns, mid)).body == {}
    assert _rows(ns) == [] and ns.bucket.objects == {} and ns.used == []


@_DB_GATE
async def test_a_file_with_the_id_of_another_person_is_not_asked_for(ns) -> None:
    await _link(ns)
    lid, phone = "777000111222333@lid", "15551110000"
    await _say(ns, sender_id=lid, phone=phone)
    other = {"sender_id": "888000111222333@lid", "phone": "15552220000"}
    assert (await _say(ns, **other)).body == {"stored": ["M1"]}
    assert (await _say(ns, **{**other, "phone": ""})).body == {"stored": ["M1"]}
    for same in ({"sender_id": lid, "phone": ""},
                 {"sender_id": f"{phone}@s.whatsapp.net", "phone": phone}):
        assert (await _say(ns, **same)).body == {"stored": ["M1"], "files": ["M1"]}


@_DB_GATE
async def test_off_the_flag_nothing_is_asked_for_and_the_door_is_shut(ns, monkeypatch) -> None:
    await _link(ns)
    s = get_settings()
    for flag in ("team_chats_files_orgs", "team_chats_connect_orgs"):
        old = getattr(s, flag)
        monkeypatch.setattr(s, flag, ns.b, raising=False)
        if flag == "team_chats_files_orgs":
            assert (await _say(ns)).body == {"stored": ["M1"]}
        got = await _send(ns)
        assert (got.status, got.signed, got.body) == (404, True, {})
        monkeypatch.setattr(s, flag, old, raising=False)
    assert _rows(ns) == [] and ns.bucket.objects == {}


@_DB_GATE
async def test_a_wrong_device_group_or_org_changes_nothing(ns) -> None:
    await _link(ns)
    await _say(ns)
    await _send(ns, device="15550000009:1@s.whatsapp.net")
    await _send(ns, group_id=kit.GROUP_2)
    await _send(ns, org=ns.b)
    await _send(ns, org=ns.b, device=kit.DEVICE_B)
    assert _rows(ns) == [] and ns.bucket.objects == {} and ns.used == []


@_DB_GATE
async def test_a_file_over_a_cap_has_a_state_and_no_bytes(ns, monkeypatch) -> None:
    await _link(ns)
    for mid in ("M1", "M2", "M3", "M4", "M5"):
        await _say(ns, mid)
    await _send(ns, "M1", too_large=True)
    await _send(ns, "M2", data="not base64!")
    monkeypatch.setattr(files, "ORG_BYTES_STORE", len(PDF) + 5)
    await _send(ns, "M3")
    await _send(ns, "M4")
    assert _states(ns) == ["too_large", "failed", "stored", "org_full"]
    # The gateway asks also when the org is full, so the page can say why.
    assert (await _say(ns, "M5")).body == {"stored": ["M5"], "files": ["M5"]}
    ns.bucket.on = False
    monkeypatch.setattr(files, "ORG_BYTES_POSTGRES", len(PDF) + 5)
    await _send(ns, "M5")
    assert _states(ns)[-1] == "org_full" and len(ns.bucket.objects) == 1
    assert all(r[6] is None and r[7] is None for r in _rows(ns) if r[0] != "stored")


@_DB_GATE
async def test_the_cap_of_the_day_asks_for_nothing_and_writes_no_row(ns, monkeypatch) -> None:
    await _link(ns)
    await _say(ns)
    monkeypatch.setattr(group_files, "FILES_A_DAY", 0)
    assert (await _send(ns)).body == {}
    assert ns.used == [("team_chats.files", ns.a, 0)] and _rows(ns) == []
    assert (await _say(ns)).body == {"stored": ["M1"]}

    async def down(*_a: Any, **_kw: Any) -> Any:
        raise ConnectionError("redis down")

    monkeypatch.setattr(group_files, "FILES_A_DAY", 300)
    monkeypatch.setattr(daily_cap, "reserve", down)
    assert (await _send(ns)).body == {}
    monkeypatch.setattr(daily_cap, "used", down)
    assert (await _say(ns)).body == {"stored": ["M1"]}
    assert _rows(ns) == [] and ns.bucket.objects == {}


@_DB_GATE
async def test_a_put_that_fails_is_failed(ns) -> None:
    await _link(ns)
    await _say(ns)
    ns.bucket.put_fault = True
    assert (await _send(ns)).status == 200
    assert _states(ns) == ["failed"]


@_DB_GATE
async def test_the_two_large_paths_share_their_slots(ns, monkeypatch) -> None:
    await _link(ns)
    await _say(ns)
    monkeypatch.setattr(wa_door, "_voice_busy", wa_door.VOICE_SLOTS)
    got = await _send(ns)
    assert (got.status, got.has_header) == (503, False)
    monkeypatch.setattr(wa_door, "_voice_busy", 0)
    assert (await _send(ns)).status == 200
    assert wa_door._voice_busy == 0 and _states(ns) == ["stored"]
    out = await kit.send(ns.dsn, FILE, ns.a, {}, peer="203.0.113.9")
    assert (out.status, out.has_header) == (404, False)
    both = await _send(ns, data="AAAA", too_large=True)
    assert (both.status, both.has_header) == (422, False)


@_DB_GATE
async def test_a_database_fault_is_a_signed_503(ns, monkeypatch) -> None:
    async def fault(*_a: Any, **_kw: Any) -> Any:
        raise RuntimeError(kit.SECRET_TEXT)

    await _link(ns)
    await _say(ns)
    monkeypatch.setattr(files, "wanted", fault)
    got = await _send(ns)
    assert (got.status, got.signed, got.body) == (503, True, {})


# ── The way out ─────────────────────────────────────────────────────────────

async def _delete_message(w: Any, mid: str = "M1") -> None:
    got = await kit.send(w.dsn, kit.INGEST, w.a, kit.batch(
        kit.DEVICE_A, kit.GROUP, kit.message("D-" + mid, op="delete", target=mid)))
    assert got.body == {"stored": ["D-" + mid]}


async def _unlink(w: Any) -> None:
    async with kit.bound(w.dsn, w.a) as db:
        assert await wa_link.unlink_group(db, kit.GROUP)


async def _disconnect(w: Any) -> None:
    """The route of the page, with a service that logs out."""
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.team_chats import whatsapp

    async def fine(*_a: Any) -> dict[str, Any]:
        return {}

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(whatsapp.wa_control, "logout", fine)
        patch.setattr(whatsapp, "_status", fine)
        patch.setattr(whatsapp, "record_admin_change", lambda *_a: None)
        async with tenant_engine_scope(w.dsn):
            token = bind_tenant(w.a)
            try:
                await whatsapp._disconnect(SimpleNamespace(email=_email("admin")))
            finally:
                release_tenant(token)


async def _archive(w: Any) -> None:
    async with kit.bound(w.dsn, w.a) as db:
        cid = await wa_link.linked_channel(db, kit.GROUP)
        assert await store.archive_channel(db, cid) is not None


async def _forget(w: Any) -> None:
    async with kit.bound(w.dsn, w.a) as db:
        channel = (await chat_read.readable_channels(db, _email("asha")))[0]
        assert await chat_admin.forget_sender(db, channel, "Asha", None) == 1


async def _too_old(w: Any) -> None:
    kit.admin(w.p, w.a, "UPDATE team_channel_messages SET sent_at = now() - interval '400 days' "
                        "WHERE organization_id = CAST(:o AS uuid)")
    kit.admin(w.p, w.a, "UPDATE team_channels SET keep_days = 365 "
                        "WHERE organization_id = CAST(:o AS uuid)")
    async with tenant_engine_scope(w.dsn):
        assert await sweep.sweep_org(w.a) == 1


async def _relink(w: Any) -> None:
    """The group is linked again, so a file of the old link may not come in."""
    await _unlink(w)
    await _link(w)


CAUSES = [_delete_message, _unlink, _disconnect, _archive, _forget, _too_old]


async def _sweep(w: Any, org: str | None = None) -> int:
    async with tenant_engine_scope(w.dsn):
        return await group_files.sweep_objects(org or w.a)


@_DB_GATE
@pytest.mark.parametrize("cause", CAUSES)
async def test_each_cause_takes_the_file(ns, cause) -> None:
    """§7.15.4. The row goes with its cause, and the next sweep takes the object."""
    await _link(ns)
    await _say(ns)
    await _send(ns)
    assert _states(ns) == ["stored"] and len(ns.bucket.objects) == 1
    await cause(ns)
    assert _rows(ns) == []
    assert await _sweep(ns) == 1 and ns.bucket.objects == {}
    assert kit.count(ns.p, ns.a, "team_channel_file_drops") == 0


@_DB_GATE
async def test_an_edit_keeps_the_file_and_a_new_link_brings_none(ns) -> None:
    await _link(ns)
    await _say(ns)
    await _send(ns)
    await kit.send(ns.dsn, kit.INGEST, ns.a, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message(
        "E1", op="edit", target="M1", kind="media", body="new words", media_name="Offer.pdf")))
    assert _states(ns) == ["stored"]
    await _unlink(ns)
    await _link(ns)
    assert _rows(ns) == []


@_DB_GATE
@pytest.mark.parametrize(("files_on", "tags_on"), [
    (True, True), (True, False), (False, True)], ids=["both", "files", "tags"])
async def test_a_photo_that_tags_mira_is_a_file_and_a_tag(
        ns, monkeypatch, files_on, tags_on) -> None:
    """FO-71b meets FILES-1. Each flag opens its own part, and a delete in the
    group takes both."""
    s = get_settings()
    monkeypatch.setattr(s, "team_chats_files_orgs", ns.a if files_on else "", raising=False)
    monkeypatch.setattr(s, "team_chats_reply_orgs", ns.a if tags_on else "", raising=False)
    await _link(ns)
    photo = kit.message("M1", kind="media", body="@1 what is this?", media_name="")
    photo["mentions_me"] = True
    got = await kit.send(ns.dsn, kit.INGEST, ns.a, kit.batch(kit.DEVICE_A, kit.GROUP, photo))
    assert got.body == {"stored": ["M1"], **({"files": ["M1"]} if files_on else {})}
    if files_on:
        await _send(ns)
    assert len(_rows(ns)) == files_on
    assert kit.count(ns.p, ns.a, "team_channel_tags") == tags_on
    await _delete_message(ns)
    assert _rows(ns) == [] and kit.count(ns.p, ns.a, "team_channel_tags") == 0


@_DB_GATE
@pytest.mark.parametrize("cause", [*CAUSES, _relink, "flag"])
async def test_a_change_during_the_put_leaves_no_row_and_no_object(ns, monkeypatch, cause) -> None:
    await _link(ns)
    await _say(ns)

    async def during() -> None:
        if cause == "flag":
            monkeypatch.setattr(get_settings(), "team_chats_files_orgs", ns.b, raising=False)
        else:
            await cause(ns)

    ns.bucket.during = during
    assert (await _send(ns)).body in ({}, None)
    assert _rows(ns) == [] and ns.bucket.objects == {}


@_DB_GATE
@pytest.mark.parametrize("cause", [_unlink, _disconnect])
async def test_a_change_after_the_last_check_waits_and_takes_the_row(ns, monkeypatch, cause) -> None:
    """The shared locks of ``_record`` on the device and the link. A change that
    starts between the last check and the write waits, and then sees the row.
    Without its lock it ends first, and the file stays."""
    await _link(ns)
    await _say(ns)
    put, tasks, early = files.put, [], []

    async def slow(*a: Any, **kw: Any) -> bool:
        tasks.append(asyncio.create_task(cause(ns)))
        # Long enough for a new connection and the whole change.
        done, _ = await asyncio.wait(tasks, timeout=2)
        early.extend(done)  # an assert in here would become a 503 of the door
        return await put(*a, **kw)

    monkeypatch.setattr(files, "put", slow)
    async with tenant_engine_scope(ns.dsn):
        await _send(ns)
        await asyncio.wait_for(asyncio.gather(*tasks), 10)
    assert len(tasks) == 1 and not early, "the change did not wait"
    assert _rows(ns) == []


# ── The sweep ───────────────────────────────────────────────────────────────

@_DB_GATE
async def test_the_sweep_deletes_the_object_of_each_removed_file(ns) -> None:
    """More removed files than the brake allows orphans: they all go at once."""
    await _link(ns)
    n = group_files.MAX_ORPHANS + 3
    for i in range(n):
        await _say(ns, f"M{i}")
        await _send(ns, f"M{i}")
    assert len(ns.bucket.objects) == n
    assert await _sweep(ns) == 0 and len(ns.bucket.objects) == n
    await _unlink(ns)
    ns.bucket.delete_fault = True
    assert await _sweep(ns) == 0
    assert kit.count(ns.p, ns.a, "team_channel_file_drops") == n
    ns.bucket.delete_fault = False
    ns.bucket.on = False
    assert await _sweep(ns) == 0, "with the store off the drops wait"
    ns.bucket.on = True
    assert await _sweep(ns) == n and ns.bucket.objects == {}


@_DB_GATE
async def test_the_sweep_keeps_many_orphans_and_a_young_one(ns) -> None:
    await _link(ns)
    await _say(ns)
    await _send(ns)
    (named,) = ns.bucket.objects
    ns.bucket.objects[named] = (PDF, datetime.now(UTC) - timedelta(days=9))
    young = ns.bucket.orphan(ns.a, timedelta(minutes=30))
    old = ns.bucket.orphan(ns.a, timedelta(hours=2))
    other = ns.bucket.orphan(ns.b, timedelta(hours=2))
    assert await _sweep(ns) == 1
    assert set(ns.bucket.objects) == {named, young, other} and old not in ns.bucket.objects
    many = {ns.bucket.orphan(ns.a, timedelta(hours=2)) for _ in range(group_files.MAX_ORPHANS + 1)}
    assert await _sweep(ns) == 0 and many <= set(ns.bucket.objects)


@_DB_GATE
async def test_a_database_with_no_file_deletes_no_object(ns) -> None:
    """A reduced copy, or a restore that lost the rows: one old object stays."""
    lone = ns.bucket.orphan(ns.a, timedelta(days=2))
    assert await _sweep(ns) == 0 and set(ns.bucket.objects) == {lone}


@_DB_GATE
async def test_an_unlink_takes_the_group_first(ns) -> None:
    """The order of the locks (§7.15.4). A removal of the group holds the group
    and a file, and then it needs the link. With another order the two deadlock."""
    from acb_common.db import tenant_session

    cid = await _link(ns)
    await _say(ns)
    await _send(ns)
    async with tenant_engine_scope(ns.dsn):
        async with tenant_session(ns.a) as db:
            await group_files.ingest.lock_open(db, cid)
            other = asyncio.create_task(_unlink(ns))
            await asyncio.sleep(0.4)
            assert not other.done()
            assert await files.drop_channel(db, cid) == 1
            assert await wa_link.open_link(db, kit.GROUP, lock=True) is not None
        await asyncio.wait_for(other, 10)
    assert _rows(ns) == []


@_DB_GATE
async def test_a_file_takes_the_link_before_the_device(ns) -> None:
    """The purge of a member holds the link, and then it needs the device
    (``wa_link.forget_member``). A file that holds the device deadlocks with it."""
    from acb_common.db import tenant_session
    from sqlalchemy import text

    cid = await _link(ns)
    body = {"device": kit.DEVICE_A, "group_id": kit.GROUP}

    async def record() -> Any:
        async with tenant_session(ns.a) as db:
            return await group_files._link(db, ns.a, body, lock=True)

    async with tenant_engine_scope(ns.dsn):
        async with tenant_session(ns.a) as db:
            await db.execute(text("SELECT 1 FROM team_chat_wa_links FOR UPDATE"))
            other = asyncio.create_task(record())
            await asyncio.sleep(0.4)
            assert not other.done()
            # NOWAIT: an error here is the lock that the file must not hold yet.
            await db.execute(text("SELECT 1 FROM team_chat_wa_devices FOR UPDATE NOWAIT"))
        link = await asyncio.wait_for(other, 10)
    assert link is not None and link[0] == cid


@_DB_GATE
async def test_a_busy_group_stops_no_disconnect(ns) -> None:
    """An import holds the group for minutes. An ingest holds a file, and then
    it needs the device row. The number is out already, so neither one may stop
    the Disconnect or deadlock with it."""
    from acb_common.db import tenant_session

    cid = await _link(ns)
    await _say(ns)
    await _send(ns)
    async with tenant_engine_scope(ns.dsn):
        async with tenant_session(ns.a) as db:
            await group_files.ingest.lock_open(db, cid)
            await asyncio.wait_for(_disconnect(ns), 4)
        assert _rows(ns) == []
    kit.admin(ns.p, ns.a, "UPDATE team_chat_wa_devices SET state = 'connected', device_jid = :d "
                          "WHERE organization_id = CAST(:o AS uuid)", d=kit.DEVICE_A)
    await _send(ns)
    async with tenant_engine_scope(ns.dsn):
        async with tenant_session(ns.a) as db:
            await group_files.ingest.lock_open(db, cid)
            assert await files.drop_channel(db, cid) == 1
            other = asyncio.create_task(_disconnect(ns))
            await asyncio.sleep(0.4)
            await asyncio.wait_for(wa_link.touch(db, kit.DEVICE_A), 1)
        await asyncio.wait_for(other, 10)
    assert _rows(ns) == []


@_DB_GATE
async def test_a_disconnect_ends_when_its_files_stay(ns, monkeypatch, capsys) -> None:
    """Three tries, one error line, and the number is out."""
    await _link(ns)
    await _say(ns)
    await _send(ns)
    tries: list[int] = []

    async def fault(_db: Any) -> int:
        tries.append(1)
        raise RuntimeError("SECRET")

    monkeypatch.setattr(files, "drop_all", fault)
    await _disconnect(ns)
    assert len(tries) == 3 and len(_rows(ns)) == 1
    async with kit.bound(ns.dsn, ns.a) as db:
        assert (await wa_link.status(db)).state == "disconnected"
    out = capsys.readouterr().out
    assert "files_kept_after_disconnect" in out and "SECRET" not in out


@_DB_GATE
async def test_the_loop_sweeps_the_files_also_when_one_org_fails(ns, monkeypatch) -> None:
    from gateway.routes.whatsapp import org_events

    async def orgs() -> list[str]:
        return [ns.b, ns.a]

    async def one(org: str) -> int:
        seen.append(org)
        if org == ns.b:
            raise object_store.ObjectStoreError("down")
        return 1

    async def messages(_org: str) -> int:
        seen.append("messages")
        return 0

    seen: list[str] = []
    monkeypatch.setattr(sweep, "sweep_org", messages)
    monkeypatch.setattr(org_events, "_organization_ids", orgs)
    monkeypatch.setattr(group_files, "sweep_objects", one)
    async with tenant_engine_scope(ns.dsn):
        await sweep.sweep_once()
    assert seen == ["messages", "messages", ns.b, ns.a]


@pytest.fixture
def loose(monkeypatch):
    """The bucket with no database."""
    bucket = Bucket()
    monkeypatch.setattr(object_store, "enabled", lambda: bucket.on)
    monkeypatch.setattr(object_store, "delete", bucket.delete)
    monkeypatch.setattr(object_store, "list_keys", bucket.list)
    return bucket


async def test_the_purge_of_an_org_takes_its_objects(loose) -> None:
    """No later sweep visits the org, so the purge door deletes them."""
    org, other = str(uuid.uuid4()), str(uuid.uuid4())
    for _ in range(30):
        loose.orphan(org, timedelta(0))
    kept = loose.orphan(other, timedelta(0))
    loose.delete_fault = True
    assert await group_files.purge_objects(org) == {"deleted": 0, "complete": False}
    assert loose.tries == group_files.MAX_PURGE_FAILURES
    loose.delete_fault = False
    assert await group_files.purge_objects(org) == {"deleted": 30, "complete": True}
    assert set(loose.objects) == {kept}
    loose.on = False
    assert await group_files.purge_objects(other) == {"deleted": 0, "complete": True}


@pytest.mark.parametrize(("plans", "expected"), [
    ([object()], ["mailboxes", "files"]), ([], ["files"])], ids=["mailboxes", "none"])
async def test_a_store_that_hangs_holds_no_teardown_and_no_answer(
    loose, monkeypatch, plans, expected,
) -> None:
    """The org row is gone, so the plans of the mailboxes live in memory only.
    The teardown runs first, and the door still answers."""
    from acb_auth import offboard
    from gateway.routes import operator

    order: list[str] = []

    async def hang(*_a: Any, **_kw: Any) -> Any:
        order.append("files")
        await asyncio.sleep(3600)

    async def purge(**_kw: Any) -> dict[str, Any]:
        return {"organization_id": str(uuid.uuid4()), "before_delete": plans}

    async def teardown(*_a: Any, **_kw: Any) -> Any:
        order.append("mailboxes")
        return operator.TeardownCounts()

    monkeypatch.setattr(operator, "_require_operator_token", lambda *_a: None)
    monkeypatch.setattr(offboard, "purge_tenant_organization", purge)
    monkeypatch.setattr(operator, "finish_teardowns", teardown)
    monkeypatch.setattr(object_store, "list_keys", hang)
    monkeypatch.setattr(group_files, "PURGE_WAIT_S", 0.05)
    receipt = await asyncio.wait_for(operator.purge_organization("acme", "acme", None), 10)
    assert receipt["files"] == {"deleted": 0, "complete": False}
    assert "mailboxes" in receipt and order == expected


# ── The tenant and the log ──────────────────────────────────────────────────

@_DB_GATE
async def test_an_org_reads_no_file_of_another_org(ns) -> None:
    cid = await _link(ns)
    await _say(ns)
    await _send(ns)
    from sqlalchemy import text

    async with kit.bound(ns.dsn, ns.b) as db:
        for table in ("team_channel_files", "team_channel_file_drops"):
            assert (await db.execute(text(f"SELECT count(*) FROM {table}"))).scalar_one() == 0
        assert await files.used_bytes(db) == 0
        assert await files.drop_channel(db, cid) == 0
    with pytest.raises(DBAPIError):
        async with kit.bound(ns.dsn, ns.b) as db:
            await db.execute(text(
                "INSERT INTO team_channel_file_drops (organization_id, object_key) "
                "VALUES (CAST(:o AS uuid), 'k')"), {"o": ns.a})
    assert _states(ns) == ["stored"]


@_DB_GATE
async def test_no_log_line_holds_a_name_a_group_or_a_key(ns, monkeypatch, caplog) -> None:
    await _link(ns)
    monkeypatch.setattr(group_files, "_log", structlog.get_logger(f"files-{TAG}"))
    with kit.captured(monkeypatch, caplog) as shown:
        await _say(ns, media_name="Quartz plan.pdf")
        await _send(ns)
        (key,) = ns.bucket.objects
        await _unlink(ns)
        ns.bucket.delete_fault = True
        await _sweep(ns)
        ns.bucket.delete_fault = False
        await _sweep(ns)
    out = shown()
    assert "file_stored" in out and "team_chats.files_delete_failed" in out
    assert kit.leaks(out, "Quartz plan", key, key.rsplit("/", 1)[1]) == []
