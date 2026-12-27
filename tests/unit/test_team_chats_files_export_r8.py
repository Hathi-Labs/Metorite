"""The files that an export of a WhatsApp group brings (FILES-6a, task 6839), on
a real database.

Spec: ``project-docs/specs/team_chats.md`` §7.15.9. Each export goes through the
real parser and the import route, and each file through its door.

| # | Mutation | Test that fails |
|---|---|---|
| X1 | the door trusts the message and not its name | ``test_only_the_right_file_on_the_right_message`` |
| X2 | the door skips ``readable`` or the right | ``test_who_may_bring_a_file`` |
| X3 | the list goes to an admin who is no reader | ``test_who_may_bring_a_file`` |
| X4 | a name of two messages is in the list | ``test_a_name_of_two_messages_places_no_file`` |
| X5 | the live number is not asked | ``test_the_live_number_goes_first`` |
| X6 | the key alone, or the name alone, places a file | ``test_a_key_that_moved_places_no_file`` |
| X7 | an object stays after a lock that did not come | ``test_a_group_that_an_import_holds_is_busy`` |
| X8 | the record skips the second check | ``test_a_change_during_the_put_leaves_nothing`` |
| X9 | a place does not go back | ``test_one_file_at_a_time_for_each_org`` |
| X10 | the id of the request goes to the row | ``test_each_way_to_write_an_id`` |
| X11 | an object stays after a fault | ``test_a_fault_leaves_no_orphan`` |
| X12 | nothing says who brought a file | ``test_the_audit_names_the_admin`` |
| X13 | an unlink or a disconnect takes the file of an export | ``test_the_end_of_the_number_takes_its_own_files_only`` |
| X14 | an unlink or a disconnect leaves the file of the live number | the same test |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_chats_files_export_r8.py -v -rs

Without the database each R8 test SKIPS, and a skip is not a pass.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

import structlog
from acb_common import get_settings
from gateway.jobs import daily_cap
from gateway.routes.team_chats import core, export_files, group_files, sweep, upload
from gateway.team_channels import files
from gateway.team_channels.store import _BOUND_ORG, TeamStoreError
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit import _wa_door_kit as kit
from tests.unit import test_team_chats_files_r8 as intake
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_team_chats_files_read_r8 import _files, _open, wa  # noqa: F401 - a fixture
from tests.unit.test_team_chats_routes_r8 import (  # noqa: F401 - the fixtures too
    _admin,
    _as,
    _code,
    _count,
    _email,
    _export,
    _form,
    _group,
    _http,
    _later,
    _noon,
    ns,
    world,
)

PDF, JPG = intake.PDF, intake.JPG
MISSING = str(uuid.uuid4())
PHOTO, OFFER = "IMG-20261201-WA0001.jpg", "Offer.pdf"


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_team_chats_files_export_r8.py" in r8_lists.must_run()


def test_the_two_forms_of_the_statement_share_each_condition() -> None:
    """The door takes no file that the list leaves out."""
    listed, one = (files.export_wanted_sql(listed=x) for x in (True, False))
    assert listed.partition("   AND m.same_name = 1")[2] == one.partition(
        "   AND m.same_name = 1")[2] != ""
    assert listed.count(_BOUND_ORG) == one.count(_BOUND_ORG) == 5, "each table names the org"


# ── The world ───────────────────────────────────────────────────────────────

def _attached(name: str, caption: str = "") -> str:
    return f"{name} (file attached)" + (f"\n{caption}" if caption else "")


#: One photo and one PDF, each in a minute of its own.
def _two(at: datetime | None = None) -> bytes:
    t = at or _noon()
    return _export((t, "Arun", _attached(PHOTO, "The gate")),
                   (t + timedelta(minutes=1), "Meena", _attached(OFFER)),
                   (t + timedelta(minutes=2), "Arun", "Thanks"))


@pytest.fixture
def ex(wa, monkeypatch):  # noqa: F811 - a fixture
    monkeypatch.setattr(export_files, "_in", set())
    monkeypatch.setattr(export_files, "PLACE_WAIT_S", 0.2)
    # A right that the suite of the routes gives to the admin. Here the admin
    # also reads the group, as in the demo.
    return wa


async def _chat(w: Any, **over: Any) -> str:
    return await _group(w, "admin", "asha", **over)


async def _bring(w: Any, chat: str, file: bytes, who: str = "admin") -> dict[str, str]:
    """An import of *file*. Gives the message of each name that it wants."""
    r = await _later(w, chat, file, who=who, tz="UTC")
    assert r.status_code == 200, r.text
    assert r.json()["files_more"] is False
    return {f["name"]: f["message_id"] for f in r.json()["files"]}


async def _send(w: Any, chat: str, mid: str, name: str, data: bytes = PDF,
                who: str = "admin", **kw: Any) -> Any:
    return await _http(w, who, "POST", f"/team-chats/{chat}/files/{mid}",
                       data={"name": name}, files={"file": ("x", data)}, **kw)


def _kept(w: Any, org: str | None = None) -> int:
    return _count(w, "team_channel_files", org)


def _ids(w: Any, where: str = "true") -> list[str]:
    return [str(r[0]) for r in kit.admin(
        w.p, w.a, "SELECT id FROM team_channel_messages "
                  f"WHERE organization_id = CAST(:o AS uuid) AND {where} ORDER BY sent_at, seq")]


# ── Item 1: the way in ──────────────────────────────────────────────────────

@_DB_GATE
@pytest.mark.parametrize("in_store", [True, False])
async def test_an_export_brings_its_photo_and_its_pdf(ex, in_store) -> None:
    ex.bucket.on = in_store
    chat = await _chat(ex)
    wanted = await _bring(ex, chat, _two())
    assert list(wanted) == [OFFER, PHOTO], "the newest first"
    for name, data in ((PHOTO, JPG), (OFFER, PDF)):
        r = await _send(ex, chat, wanted[name], name, data)
        assert (r.status_code, r.json()) == (201, {"stored": True})

    listed = (await _files(ex, chat)).json()["files"]
    assert [(f["name"], f["message_id"], f["mime"]) for f in listed] == [
        (OFFER, wanted[OFFER], "application/pdf"), (PHOTO, wanted[PHOTO], "image/jpeg")]
    assert [(await _open(ex, chat, f["id"])).content for f in listed] == [PDF, JPG]
    assert len(ex.bucket.objects) == (2 if in_store else 0)

    # The same export again: no message, no wanted file, and no second row.
    assert await _bring(ex, chat, _two()) == {}
    assert _code(await _send(ex, chat, wanted[PHOTO], PHOTO, JPG)) == "no_file"
    assert _kept(ex) == 2


@_DB_GATE
async def test_a_new_group_wants_its_files_when_the_admin_reads_it(ex) -> None:
    async def add(title: str, *readers: str) -> dict[str, Any]:
        r = await _http(ex, "admin", "POST", "/team-chats",
                        **_form(_two(), title=title, readers=[_email(k) for k in readers]))
        assert r.status_code == 201, r.text
        return r.json()

    made = await add("Pune sales", "admin", "asha")
    assert {f["name"] for f in made["files"]} == {PHOTO, OFFER}
    mid = made["files"][0]["message_id"]
    assert (await _send(ex, made["chat"]["id"], mid, OFFER)).status_code == 201
    other = await add("Goa sales", "asha")
    assert "files" not in other and "files_more" not in other


# ── Item 2: who, and which message ──────────────────────────────────────────

@_DB_GATE
async def test_who_may_bring_a_file(ex) -> None:
    """The right of an import AND the right to read the group."""
    chat = await _chat(ex)
    mid = (await _bring(ex, chat, _two()))[OFFER]
    reader = await _send(ex, chat, mid, OFFER, who="asha")
    assert (reader.status_code, _code(reader)) == (403, "not_allowed")
    owner = await _send(ex, chat, mid, OFFER, who="owner")
    assert (owner.status_code, _code(owner)) == (404, "no_chat"), "an admin who is no reader"
    r = await _later(ex, chat, _two(), who="owner", tz="UTC")
    assert r.status_code == 200 and set(r.json()) == {"counts"}, "no list for that admin"
    outside = await _send(ex, chat, mid, OFFER, who="bea")
    assert (outside.status_code, _code(outside)) == (404, "no_chat")
    assert _kept(ex) == _kept(ex, ex.b) == 0


@_DB_GATE
async def test_only_the_right_file_on_the_right_message(ex) -> None:
    chat = await _chat(ex)
    wanted = await _bring(ex, chat, _two())
    other = await _group(ex, "admin", title="Goa sales")
    await _bring(ex, other, _two())
    foreign = next(i for i in _ids(ex, "kind = 'media' AND media_name = 'Offer.pdf'")
                   if i != wanted[OFFER])
    said = _ids(ex, "kind = 'text'")[0]
    assert (await _send(ex, chat, wanted[PHOTO], PHOTO, JPG)).status_code == 201
    asked = {
        "another name": (wanted[OFFER], PHOTO), "no name": (wanted[OFFER], ""),
        "a path": (wanted[OFFER], f"../{OFFER}"), "a text": (said, OFFER),
        "another group": (foreign, OFFER), "it has a file": (wanted[PHOTO], PHOTO),
        "unknown": (MISSING, OFFER), "no id": ("x", OFFER),
    }
    answers = {what: await _send(ex, chat, mid, name) for what, (mid, name) in asked.items()}
    assert {_code(r) for r in answers.values()} == {"no_file"}
    assert len({(r.status_code, r.content) for r in answers.values()}) == 1, "one equal refusal"
    assert _kept(ex) == 1 and len(ex.bucket.objects) == 1


@_DB_GATE
async def test_the_message_is_checked_before_the_body_is_read(ex, monkeypatch) -> None:
    async def read(*_a: Any, **_kw: Any) -> Any:
        raise AssertionError("the body was read")

    chat = await _chat(ex)
    await _bring(ex, chat, _two())
    monkeypatch.setattr(export_files, "read_form", read)
    assert _code(await _send(ex, chat, MISSING, OFFER)) == "no_file"


@_DB_GATE
async def test_a_name_of_two_messages_places_no_file(ex) -> None:
    t = _noon()
    chat = await _chat(ex)
    twice = _export((t, "Arun", _attached(OFFER)), (t + timedelta(hours=1), "Arun", _attached(OFFER)),
                    (t + timedelta(hours=2), "Arun", _attached("Rates.xlsx")))
    assert list(await _bring(ex, chat, twice)) == ["Rates.xlsx"]
    for mid in _ids(ex, "media_name = 'Offer.pdf'"):
        assert _code(await _send(ex, chat, mid, OFFER)) == "no_file"


@_DB_GATE
async def test_a_name_that_comes_two_times_in_the_export_places_no_file(ex) -> None:
    """The store holds one of the two messages. The zip has one entry of that
    name, and nobody knows of which message it is."""
    chat = await _chat(ex, keep_days=30)
    file = _export((_noon(40), "Arun", _attached(OFFER)), (_noon(), "Arun", _attached(OFFER)))
    assert await _bring(ex, chat, file) == {}
    assert len(_ids(ex)) == 1


@_DB_GATE
async def test_a_message_past_its_period_waits_for_the_delete(ex) -> None:
    chat = await _chat(ex, keep_days=30)
    wanted = await _bring(ex, chat, _two())
    _admin(ex.p, ex.a, "UPDATE team_channel_messages SET sent_at = sent_at - interval '31 days' "
                       "WHERE organization_id = CAST(:o AS uuid) AND media_name = 'Offer.pdf'")
    assert _code(await _send(ex, chat, wanted[OFFER], OFFER)) == "no_file"
    assert (await _send(ex, chat, wanted[PHOTO], PHOTO, JPG)).status_code == 201


@_DB_GATE
async def test_a_sticker_a_voice_note_and_a_contact_do_not_come(ex) -> None:
    t = _noon()
    names = ["STK-1.webp", "PTT-1.OPUS", "Arun.vcf", "Film.mp4"]
    chat = await _chat(ex)
    file = _export(*((t + timedelta(minutes=i), "Arun", _attached(n)) for i, n in enumerate(names)))
    assert list(await _bring(ex, chat, file)) == ["Film.mp4"]
    for mid, name in zip(_ids(ex), names[:3], strict=False):
        assert _code(await _send(ex, chat, mid, name)) == "no_file"


@_DB_GATE
async def test_the_list_has_an_end(ex, monkeypatch) -> None:
    monkeypatch.setattr(files, "EXPORT_PAGE", 1)
    chat = await _chat(ex)
    r = (await _later(ex, chat, _two(), tz="UTC")).json()
    assert ([f["name"] for f in r["files"]], r["files_more"]) == ([OFFER], True)
    assert (await _send(ex, chat, r["files"][0]["message_id"], OFFER)).status_code == 201
    r = (await _later(ex, chat, _two(), tz="UTC")).json()
    assert ([f["name"] for f in r["files"]], r["files_more"]) == ([PHOTO], False)


# ── Item 3: the flag ────────────────────────────────────────────────────────

@_DB_GATE
async def test_off_the_flag_nothing_changes(ex, monkeypatch) -> None:
    chat = await _chat(ex)
    mid = (await _bring(ex, chat, _two()))[OFFER]
    monkeypatch.setattr(get_settings(), "team_chats_files_orgs", ex.b, raising=False)
    assert _code(await _send(ex, chat, mid, OFFER)) == "no_file"
    r = await _later(ex, chat, _two(), tz="UTC")
    assert r.status_code == 200 and set(r.json()) == {"counts"}
    assert _kept(ex) == 0


# ── Items 4 and 5: the caps, the places and a second try ────────────────────

@_DB_GATE
async def test_each_cap_has_its_code_and_the_same_file_comes_later(ex, monkeypatch) -> None:
    chat = await _chat(ex)
    mid = (await _bring(ex, chat, _two()))[OFFER]

    async def full(*_a: Any, **_kw: Any) -> bool:
        return False

    async def no_count(*_a: Any, **_kw: Any) -> bool:
        raise ConnectionError(kit.SECRET_TEXT)

    with monkeypatch.context() as m:
        m.setattr(files, "MAX_BYTES", 8)
        r = await _send(ex, chat, mid, OFFER)
        assert (r.status_code, _code(r)) == (413, "too_large")
        m.setattr(upload, "FRAMING_BYTES", 0)
        assert _code(await _send(ex, chat, mid, OFFER)) == "too_large", "before the whole body"
    for in_store, cap in ((True, "ORG_BYTES_STORE"), (False, "EXPORT_BYTES_POSTGRES")):
        ex.bucket.on = in_store
        with monkeypatch.context() as m:
            m.setattr(files, cap, len(PDF) - 1)
            r = await _send(ex, chat, mid, OFFER)
            assert (r.status_code, _code(r)) == (409, "org_full"), cap
    ex.bucket.on = True
    for reserve, status, code in ((full, 429, "daily_cap"), (no_count, 503, "store_failed")):
        with monkeypatch.context() as m:
            m.setattr(daily_cap, "reserve", reserve)
            r = await _send(ex, chat, mid, OFFER)
            assert (r.status_code, _code(r)) == (status, code)
    ex.bucket.put_fault = True
    r = await _send(ex, chat, mid, OFFER)
    assert (r.status_code, _code(r)) == (503, "store_failed")
    ex.bucket.put_fault = False
    assert (_kept(ex), ex.bucket.objects) == (0, {})
    assert (await _bring(ex, chat, _two()))[OFFER] == mid
    assert (await _send(ex, chat, mid, OFFER)).status_code == 201


@_DB_GATE
@pytest.mark.parametrize("form", ["{%s}", "urn:uuid:%s", "upper"])
async def test_each_way_to_write_an_id(ex, form) -> None:
    """A UUID has more than one text form. The row gets the one of the message."""
    chat = await _chat(ex)
    mid = (await _bring(ex, chat, _two()))[OFFER]
    said = mid.upper() if form == "upper" else form % mid
    assert (await _send(ex, chat, said, OFFER)).status_code == 201
    listed = (await _files(ex, chat)).json()["files"]
    assert [f["message_id"] for f in listed] == [mid] and len(ex.bucket.objects) == 1


@_DB_GATE
async def test_a_fault_leaves_no_orphan(ex, monkeypatch) -> None:
    """Many tries of a page must not stop the sweep at its brake."""
    chat = await _chat(ex)
    mid = (await _bring(ex, chat, _two()))[OFFER]

    async def broken(*_a: Any, **_kw: Any) -> bool:
        raise TeamStoreError("store_failed", "the database refused the statement")

    with monkeypatch.context() as m:
        m.setattr(files, "put", broken)
        assert _code(await _send(ex, chat, mid, OFFER)) == "store_failed"
    assert ex.bucket.objects == {}
    # The store took the bytes, and then the answer did not come.
    ex.bucket.put_fault = ex.bucket.took_it = True
    assert _code(await _send(ex, chat, mid, OFFER)) == "store_failed"
    ex.bucket.put_fault = False
    assert (len(ex.bucket.objects), _kept(ex)) == (1, 0)
    async with tenant_engine_scope(ex.dsn):
        assert await group_files._sweep_drops(ex.a) == 1
    assert ex.bucket.objects == {} and _count(ex, "team_channel_file_drops") == 0


@_DB_GATE
async def test_the_room_is_read_after_the_body(ex, monkeypatch) -> None:
    chat = await _chat(ex)
    mid = (await _bring(ex, chat, _two()))[OFFER]
    real = export_files.read_form

    async def slow(*a: Any, **kw: Any) -> Any:
        """The live number fills the org while the body comes in."""
        form = await real(*a, **kw)

        async def full(_db: Any) -> int:
            return files.ORG_BYTES_STORE

        monkeypatch.setattr(files, "used_bytes", full)
        return form

    monkeypatch.setattr(export_files, "read_form", slow)
    assert _code(await _send(ex, chat, mid, OFFER)) == "org_full"


@_DB_GATE
async def test_the_audit_names_the_admin(ex) -> None:
    chat = await _chat(ex)
    mid = (await _bring(ex, chat, _two()))[OFFER]
    assert (await _send(ex, chat, mid, OFFER)).status_code == 201
    assert _code(await _send(ex, chat, mid, OFFER)) == "no_file"
    (row,) = [e for e in ex.audit if e.action == "org.team_chat_file_added"]
    assert _email("admin") in repr(row) and chat in repr(row) and OFFER not in repr(row)


def test_an_export_leaves_room_for_the_live_number() -> None:
    assert files.ORG_BYTES_POSTGRES - files.EXPORT_BYTES_POSTGRES == 100 * 1024 * 1024
    assert export_files.CAP != "team_chats.files" and export_files.FILES_A_DAY == 1000


@_DB_GATE
async def test_one_file_at_a_time_for_each_org(ex) -> None:
    chat = await _chat(ex)
    wanted = await _bring(ex, chat, _two())
    codes: list[str] = []

    async def second() -> None:
        ex.bucket.during = None
        codes.append(_code(await _send(ex, chat, wanted[PHOTO], PHOTO, JPG)))

    ex.bucket.during = second
    assert (await _send(ex, chat, wanted[OFFER], OFFER)).status_code == 201
    assert (codes, export_files._in) == (["busy"], set())
    assert (await _send(ex, chat, wanted[PHOTO], PHOTO, JPG)).status_code == 201


async def test_two_orgs_fill_the_process(monkeypatch) -> None:
    monkeypatch.setattr(export_files, "_in", {"a", "b"})
    monkeypatch.setattr(export_files, "PLACE_WAIT_S", 0.1)
    with pytest.raises(Exception, match="busy"):
        async with export_files._place("c"):
            pass
    assert export_files._in == {"a", "b"}


async def test_a_body_that_stops_ends(monkeypatch) -> None:
    from fastapi import Request

    async def receive() -> dict[str, Any]:
        await asyncio.Event().wait()
        return {}

    monkeypatch.setattr(export_files, "BODY_S", 0.05)
    request = Request({"type": "http", "method": "POST", "headers": [
        (b"content-type", b"multipart/form-data; boundary=x")]}, receive)
    with pytest.raises(Exception, match="bad_form"):
        await export_files._form(request)


@_DB_GATE
async def test_a_group_that_an_import_holds_is_busy(ex, monkeypatch) -> None:
    monkeypatch.setattr(core, "LOCK_MS", 200)
    chat = await _chat(ex)
    mid = (await _bring(ex, chat, _two()))[OFFER]
    async with _as(ex) as db:
        await db.execute(text("SELECT 1 FROM team_channels WHERE id = CAST(:c AS uuid) "
                              "FOR UPDATE"), {"c": chat})
        r = await _send(ex, chat, mid, OFFER)
    assert (r.status_code, _code(r)) == (409, "busy")
    assert (_kept(ex), ex.bucket.objects, ex.bucket.tries) == (0, {}, 1)
    assert (await _send(ex, chat, mid, OFFER)).status_code == 201


# ── Items 6 and 7: the messages that get no file ────────────────────────────

@_DB_GATE
async def test_a_forgotten_sender_and_an_old_message_are_not_wanted(ex) -> None:
    chat = await _chat(ex, keep_days=30)
    t = _noon()
    file = _export((_noon(40), "Meena", _attached("Old.pdf")), (t, "Arun", _attached(PHOTO)),
                   (t + timedelta(minutes=1), "Meena", _attached(OFFER)))
    assert list(await _bring(ex, chat, file)) == [OFFER, PHOTO]
    await _forget(ex, chat, "Arun")
    assert list(await _bring(ex, chat, file)) == [OFFER]


async def _forget(w: Any, chat: str, label: str) -> None:
    r = await _http(w, "admin", "POST", f"/team-chats/{chat}/forget-sender",
                    json={"sender": label})
    assert r.status_code == 200, r.text


@_DB_GATE
@pytest.mark.parametrize("live", ["stored", "deleted", "too_large", "no file"])
async def test_the_live_number_goes_first(ex, live) -> None:
    """The live number and the export hold the same photo of one minute."""
    chat = await intake._link(ex)
    await _readers(ex, chat, "admin", "asha")
    at = _noon()
    assert (await intake._say(ex, "M1")).body == {"stored": ["M1"], "files": ["M1"]}
    if live != "no file":
        kw = {"too_large": True} if live == "too_large" else {}
        assert (await intake._send(ex, "M1", **kw)).body == {}
    #: The live number holds no bytes, so the export brings them.
    comes = live in ("too_large", "no file")
    if live == "deleted":
        await intake._delete_message(ex)
    # The door takes no message from before the link, so its time moves here.
    _admin(ex.p, ex.a, "UPDATE team_channel_messages SET sent_at = :at "
                       "WHERE organization_id = CAST(:o AS uuid) AND source = 'trial'",
           at=at + timedelta(seconds=40))
    wanted = await _bring(ex, chat, _two(at))
    assert set(wanted) == ({OFFER, PHOTO} if comes else {OFFER})
    mid = _ids(ex, f"media_name = '{PHOTO}'")[0]
    r = await _send(ex, chat, mid, PHOTO, JPG)
    assert r.status_code == (201 if comes else 404)


async def _readers(w: Any, chat: str, *who: str) -> None:
    from gateway.team_channels.store import set_readers

    async with _as(w) as db:
        await set_readers(db, chat, [_email(k) for k in who], changed_by=_email("owner"))


@_DB_GATE
async def test_a_key_that_moved_places_no_file(ex) -> None:
    """Three photos of one minute have one text, so only the repeat number tells
    them apart. An export with a photo less moves each number after it."""
    t = _noon()

    def photos(*numbers: int) -> bytes:
        return _export(*((t, "Arun", _attached(f"IMG-{n}.jpg")) for n in numbers))

    chat = await _chat(ex)
    first = await _bring(ex, chat, photos(1, 2, 3))
    assert set(first) == {"IMG-1.jpg", "IMG-2.jpg", "IMG-3.jpg"}
    # The key of the second photo is now the one of the first, and its name is
    # on another message. Neither of the two is enough alone.
    assert await _bring(ex, chat, photos(2, 3)) == {}
    assert await _bring(ex, chat, photos(1, 2, 3)) == first


# ── Item 8, and a change in the middle ──────────────────────────────────────

async def _archive(w: Any, chat: str) -> None:
    assert (await _http(w, "admin", "DELETE", f"/team-chats/{chat}")).status_code == 200


async def _too_old(w: Any, chat: str) -> None:
    _admin(w.p, w.a, "UPDATE team_channel_messages SET sent_at = now() - interval '400 days' "
                     "WHERE organization_id = CAST(:o AS uuid)")
    _admin(w.p, w.a, "UPDATE team_channels SET keep_days = 365 "
                     "WHERE organization_id = CAST(:o AS uuid)")
    async with tenant_engine_scope(w.dsn):
        assert await sweep.sweep_org(w.a) == 3


async def _forget_both(w: Any, chat: str) -> None:
    await _forget(w, chat, "Arun")
    await _forget(w, chat, "Meena")


GOES = {"removed": _archive, "too old": _too_old, "forgotten": _forget_both}


@_DB_GATE
@pytest.mark.parametrize("cause", list(GOES))
async def test_each_cause_takes_the_file_and_its_object(ex, cause) -> None:
    chat = await _chat(ex)
    for name, mid in (await _bring(ex, chat, _two())).items():
        assert (await _send(ex, chat, mid, name)).status_code == 201
    keys = set(ex.bucket.objects)
    await GOES[cause](ex, chat)
    assert (_kept(ex), len(keys)) == (0, 2)
    dropped = {r[0] for r in kit.admin(
        ex.p, ex.a, "SELECT object_key FROM team_channel_file_drops "
                    "WHERE organization_id = CAST(:o AS uuid)")}
    assert dropped == keys, "the hourly pass deletes each object"


@_DB_GATE
@pytest.mark.parametrize("end", [intake._unlink, intake._disconnect], ids=["unlink", "disconnect"])
async def test_the_end_of_the_number_takes_its_own_files_only(ex, end) -> None:
    """D275 point 2. The group holds two rows of the live number, one of them with
    no bytes, and two files of an export. The end of the number takes its own two."""
    chat = await intake._link(ex)
    await _readers(ex, chat, "admin", "asha")
    await intake._say(ex, "M1")
    assert (await intake._send(ex, "M1")).body == {}
    (live,) = ex.bucket.objects
    await intake._say(ex, "M2")
    assert (await intake._send(ex, "M2", too_large=True)).body == {}
    # An hour before the message of the live number, so both photos come.
    wanted = await _bring(ex, chat, _two(_noon() - timedelta(hours=1)))
    assert set(wanted) == {PHOTO, OFFER}
    for name, mid in wanted.items():
        assert (await _send(ex, chat, mid, name)).status_code == 201
    assert _kept(ex) == 4

    await end(ex)
    listed = (await _files(ex, chat)).json()["files"]
    assert {f["message_id"] for f in listed} == set(wanted.values()) and _kept(ex) == 2
    assert [(await _open(ex, chat, f["id"])).content for f in listed] == [PDF, PDF]
    dropped = [r[0] for r in kit.admin(
        ex.p, ex.a, "SELECT object_key FROM team_channel_file_drops "
                    "WHERE organization_id = CAST(:o AS uuid)")]
    assert dropped == [live]


async def _loses(w: Any, chat: str) -> None:
    await _readers(w, chat, "asha")


@_DB_GATE
@pytest.mark.parametrize("change", [*GOES.values(), _loses], ids=[*GOES, "no reader"])
async def test_a_change_during_the_put_leaves_nothing(ex, change) -> None:
    chat = await _chat(ex)
    mid = (await _bring(ex, chat, _two()))[OFFER]
    ex.bucket.during = lambda: change(ex, chat)
    assert _code(await _send(ex, chat, mid, OFFER)) == "no_file"
    assert (_kept(ex), ex.bucket.objects) == (0, {})


# ── The logs and the plan ───────────────────────────────────────────────────

@_DB_GATE
async def test_no_log_line_holds_a_name_a_group_or_a_message(ex) -> None:
    with structlog.testing.capture_logs() as lines:
        chat = await _chat(ex)
        mid = (await _bring(ex, chat, _two()))[OFFER]
        assert (await _send(ex, chat, mid, OFFER)).status_code == 201
        assert _code(await _send(ex, chat, mid, OFFER)) == "no_file"
    said = [line for line in lines if "file" in line["event"]]
    assert [line["event"] for line in said] == ["team_chats.export_file_stored"]
    assert set(said[0]) == {"event", "log_level", "organization_id", "bytes"}
    whole = repr(lines)
    assert not any(word in whole for word in _secret([mid, OFFER, PHOTO, "Meena", "The gate"]))


def _secret(words: Iterable[str]) -> list[str]:
    return [w for w in words if w]


@_DB_GATE
async def test_a_large_group_gets_its_list_in_time(ex) -> None:
    """40,000 messages and 8,000 photos. The import holds its turn meanwhile."""
    chat = await _chat(ex)
    _admin(ex.p, ex.a, """
        INSERT INTO team_channel_messages
               (organization_id, channel_id, source, source_key, sent_at, kind, sender_label,
                body, media_name)
        SELECT CAST(:o AS uuid), CAST(:c AS uuid), CASE WHEN n % 2 = 0 THEN 'export' ELSE 'trial'
               END, 'k' || n, now() - n * interval '1 minute',
               CASE WHEN n % 5 = 0 THEN 'media' ELSE 'text' END, 'Arun', 'x',
               CASE WHEN n % 5 = 0 THEN 'IMG-' || n || '.jpg' END
          FROM generate_series(1, 40000) AS n""", c=chat)
    from gateway.team_channels.chat_read import readable_channels

    media = [(f"k{n}", f"IMG-{n}.jpg") for n in range(10, 40001, 10)]
    async with _as(ex) as db:
        (channel,) = await readable_channels(db, _email("admin"))
        # The plan of a connection that ran it many times knows no value.
        for mode in ("force_custom_plan", "force_generic_plan"):
            await db.execute(text("SELECT set_config('plan_cache_mode', :m, true)"), {"m": mode})
            await db.execute(text("SET LOCAL statement_timeout = '5s'"))
            found, more = await files.wanted_of_export(db, channel, media)
            assert (len(found), more, found[0][1]) == (1000, True, "IMG-10.jpg")
            plan = "\n".join((await db.execute(
                text("EXPLAIN " + files.export_wanted_sql(listed=True)),
                {"cid": channel.id, "media": ["a\nb"], "n": 1})).scalars())
            assert (plan.count("hashed SubPlan"), "ANY (" in plan) == (4, False), plan
        assert await files.export_target(db, channel, found[0][0].upper()) == found[0]
