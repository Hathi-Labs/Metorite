"""Who opens the files of a team chat (FILES-2, task 6748), on a real database.

Spec: ``project-docs/specs/team_chats.md`` §7.15.6. The files come in through
the signed door, and each read goes through the gateway app as a member.

| # | Mutation | Test that fails |
|---|---|---|
| F1 | a route skips ``readable`` | ``test_only_a_named_reader_gets_a_file`` |
| F2 | ``open_file`` skips the group | ``test_a_file_of_another_group_is_not_here`` |
| F3 | a page misses or repeats a file | ``test_the_list_gives_each_file_once`` |
| F4 | ``_first`` hides a media message | ``test_a_media_message_is_never_a_double`` |
| F5 | the bucket is read inside the session | ``test_a_slow_bucket_holds_no_session`` |
| F6 | a place does not go back, or a cap is gone | ``test_the_places``, ``test_the_caps`` |
| F9 | the body is the last message of the answer | ``test_a_slow_reader_holds_its_place`` |
| F7 | a type that a browser runs shows in the page | ``test_the_headers_of_each_type`` |
| F8 | the list reads no index | ``test_the_list_uses_its_index`` |
| F10 | the save keeps bytes of a file that went | ``test_mira_saves_no_file_that_went`` |
| F11 | a copy opens for another member | ``test_a_saved_copy_stays_for_its_member_only`` |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_chats_files_read_r8.py -v -rs

Without the database each R8 test SKIPS, and a skip is not a pass.
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

import structlog
from acb_common import get_settings, object_store
from acb_skills import team_chat_tools as tc
from gateway.jobs import daily_cap
from gateway.routes.team_chats import file_reads
from gateway.team_channels import chat_messages, files
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit import _wa_door_kit as kit
from tests.unit import test_team_chats_files_r8 as intake
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_team_chats_pack_r8 import _ask, _used, gateway  # noqa: F401 - a fixture
from tests.unit.test_team_chats_pack_r8 import _chat as _own
from tests.unit.test_team_chats_pack_r8 import _run as _run_as
from tests.unit.test_team_chats_routes_r8 import (  # noqa: F401 - the fixtures too
    _admin,
    _as,
    _code,
    _email,
    _fill,
    _group,
    _http,
    _later,
    _msg,
    _nodes,
    _rows,
    ns,
    world,
)

PDF, JPG = intake.PDF, intake.JPG
MISSING = str(uuid.uuid4())


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_team_chats_files_read_r8.py" in r8_lists.must_run()


@pytest.mark.parametrize(("mime", "name", "how", "sandbox"), [
    ("application/pdf", "Offer.pdf", "inline", False),
    ("image/jpeg", None, "inline", True),
    ("video/mp4", None, "inline", True),
    ("audio/ogg", None, "inline", True),
    ("image/heic", None, "attachment", True),
    ("image/svg+xml", "a.svg", "attachment", True),
    ("text/html", "a.html", "attachment", True),
    ("text/plain", "a.txt", "attachment", True),
    (files.OCTETS, None, "attachment", True),
])
def test_the_headers_of_each_type(mime, name, how, sandbox) -> None:
    got = file_reads.headers_of(mime, name)
    assert got["Content-Disposition"].startswith(f"{how}; filename=")
    assert (got["X-Content-Type-Options"], got["Cache-Control"]) == (
        "nosniff", "private, no-store")
    assert ("Content-Security-Policy" in got) is sandbox
    if mime == "image/jpeg":
        assert 'filename="file.jpg"' in got["Content-Disposition"]


@pytest.fixture
def places(monkeypatch) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    monkeypatch.setattr(file_reads, "_out", out)
    monkeypatch.setattr(file_reads, "PLACE_WAIT_S", 0.1)
    return out


async def _refused(org: str, member: str) -> bool:
    try:
        (await file_reads._place(org, member)).free()
    except Exception as exc:
        assert exc.detail["code"] == "busy"
        return True
    return False


async def test_the_caps(places) -> None:
    """2 for a member, 4 for an org and 8 for the process."""
    held = [await file_reads._place("a", "x") for _ in range(2)]
    assert (await _refused("a", "x"), await _refused("a", "y")) == (True, False)
    held += [await file_reads._place("a", "y") for _ in range(2)]
    assert (await _refused("a", "z"), await _refused("b", "x")) == (True, False)
    held += [await file_reads._place("b", m) for m in ("x", "x", "y", "y")]
    assert await _refused("c", "x"), "the ninth place"
    held.pop().free()
    assert not await _refused("c", "x")
    held.clear()
    assert places == [], "a place that nobody frees goes back with its object"


async def _held_answer(size: int = 16 * 1024 * 1024) -> Any:
    answer = file_reads._FileResponse(b"x" * size)
    answer.place = await file_reads._place("a", "x")
    return answer


async def _until(done: Any) -> None:
    async with asyncio.timeout(10):
        while not done():
            await asyncio.sleep(0.02)


@pytest.mark.parametrize("stops", [False, True])
async def test_a_slow_reader_holds_its_place(places, stops) -> None:
    """Through the real server and a real socket. The server takes a last
    message at once, and then 16 MB waits in memory with no place."""
    import uvicorn

    answer = await _held_answer()
    server = uvicorn.Server(uvicorn.Config(
        answer, host="127.0.0.1", port=0, lifespan="off", log_config=None))
    serving = asyncio.create_task(server.serve())
    try:
        await _until(lambda: server.started)
        port = server.servers[0].sockets[0].getsockname()[1]
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"GET / HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
        head = await reader.readuntil(b"\r\n\r\n")
        assert b"content-length: 16777216" in head.lower()
        await asyncio.sleep(0.5)
        assert places == [("a", "x")], "the file still waits in memory"
        if stops:
            writer.transport.abort()
        else:
            assert len(await reader.read(-1)) == 16 * 1024 * 1024
            writer.close()
        await _until(lambda: places == [])
    finally:
        server.should_exit = True
        await asyncio.wait_for(serving, 10)


async def test_an_answer_ends_after_its_time(places, monkeypatch) -> None:
    monkeypatch.setattr(file_reads, "SEND_S", 0.1)
    sent: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)
        if len(sent) == 3:
            await asyncio.Event().wait()

    await (await _held_answer())({"type": "http"}, None, send)
    assert places == [] and sent[-1]["more_body"] is True, "no end that looks whole"

    async def gone(_message: Any) -> None:
        raise OSError("the reader went away")

    with pytest.raises(OSError):
        await (await _held_answer(1))({"type": "http"}, None, gone)
    assert places == []


def test_each_statement_of_the_list_has_the_whole_order() -> None:
    """The index gives this order by chance, so no page shows a missing part."""
    for form in ({}, {"place": True}, {"kind": True, "after": True, "before": True}):
        sql = files.list_sql(**form)
        whole = "ORDER BY f.sent_at DESC NULLS FIRST, f.id DESC NULLS FIRST"
        assert (sql.count("ORDER BY"), sql.count(whole)) == (2, 2)


def test_the_search_for_files_asks_only_media_messages() -> None:
    """A row that is no media message costs no read of the table of the files."""
    for files_ in (chat_messages.FILE_ANY, "image"):
        assert "AND n.kind = 'media' AND EXISTS (" in chat_messages.found_sql(files=files_)
    assert "team_channel_files f\n          WHERE" not in chat_messages.found_sql()


# ── The world ───────────────────────────────────────────────────────────────

class Bucket(intake.Bucket):
    """The store of the intake suite, with a read."""

    def __init__(self) -> None:
        super().__init__()
        self.get_fault: Exception | None = None
        self.reading: Any = None

    async def get(self, key: str, *, organization_id: str, max_bytes: int) -> bytes:
        assert key.startswith(f"{organization_id}/team-chats/") and max_bytes == files.MAX_BYTES
        if not self.on:
            raise object_store.ObjectStoreDisabled(kit.SECRET_TEXT)
        if self.reading is not None:
            await self.reading()
        if self.get_fault is not None:
            raise self.get_fault
        if key not in self.objects:
            raise object_store.ObjectNotFound(kit.SECRET_TEXT)
        return self.objects[key][0]


@pytest.fixture
def wa(ns, monkeypatch):  # noqa: F811 - a fixture
    """Org A with a linked number, the door open, and the bucket in memory."""
    kit.open_door(monkeypatch, ns.a, ns.b)
    monkeypatch.setattr(get_settings(), "team_chats_files_orgs", f"{ns.a},{ns.b}", raising=False)
    # The helpers of the intake suite then name the members of this one.
    monkeypatch.setattr(intake, "_email", _email)
    ns.bucket = Bucket()
    monkeypatch.setattr(object_store, "enabled", lambda: ns.bucket.on)
    for name, call in (("put_bytes", ns.bucket.put), ("get_bytes", ns.bucket.get),
                       ("delete", ns.bucket.delete)):
        monkeypatch.setattr(object_store, name, call)

    async def reserve(*_a: Any, **_kw: Any) -> bool:
        return True

    async def used(*_a: Any) -> int:
        return 0

    monkeypatch.setattr(daily_cap, "reserve", reserve)
    monkeypatch.setattr(daily_cap, "used", used)
    monkeypatch.setattr(file_reads, "_out", [])
    _admin(ns.p, ns.a, "INSERT INTO team_chat_wa_devices (organization_id, state, device_jid) "
                       "VALUES (CAST(:o AS uuid), 'connected', :d)", d=kit.DEVICE_A)
    yield ns
    for table in ("team_chat_wa_devices", "team_channels", "team_channel_file_drops"):
        _admin(ns.p, ns.a, f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)")


async def _share(w: Any, mid: str, data: bytes, **message: Any) -> None:
    """One file, from the group to its row."""
    assert (await intake._say(w, mid, **message)).body == {"stored": [mid], "files": [mid]}
    assert (await intake._send(w, mid, data)).body == {}


async def _files(w: Any, chat: str, who: str = "asha", query: str = "") -> Any:
    return await _http(w, who, "GET", f"/team-chats/{chat}/files{query}")


async def _open(w: Any, chat: str, fid: str, who: str = "asha") -> Any:
    return await _http(w, who, "GET", f"/team-chats/{chat}/files/{fid}/content")


# ── The read ────────────────────────────────────────────────────────────────

@_DB_GATE
@pytest.mark.parametrize("in_store", [True, False])
async def test_a_reader_lists_and_opens_a_photo_and_a_pdf(wa, in_store) -> None:
    wa.bucket.on = in_store
    chat = await intake._link(wa)
    await _share(wa, "M1", PDF, sent_at="2026-12-01T10:00:00Z")
    await _share(wa, "M2", JPG, media_name="", sent_at="2026-12-02T10:00:00Z")
    got = await _files(wa, chat)
    assert got.status_code == 200, got.text
    jpg, pdf = got.json()["files"]
    assert got.json()["more"] is False
    assert {k: v for k, v in pdf.items() if k not in ("id", "message_id")} == {
        "sent_at": "2026-12-01T10:00:00Z", "sender": "Asha", "state": "stored",
        "kind": "document", "mime": "application/pdf", "name": "Offer.pdf", "size": len(PDF)}
    assert (jpg["kind"], jpg["name"]) == ("image", None)
    for row, data, how in ((pdf, PDF, "Offer.pdf"), (jpg, JPG, "file.jpg")):
        r = await _open(wa, chat, row["id"])
        assert (r.status_code, r.content) == (200, data)
        assert r.headers["content-type"] == row["mime"]
        assert r.headers["content-length"] == str(len(data))
        assert r.headers["content-disposition"].startswith(f'inline; filename="{how}"')
        assert ("content-security-policy" in r.headers) is (row is jpg)
    # The message says it too, in the page, the search and the day.
    page = (await _http(wa, "asha", "GET", f"/team-chats/{chat}/messages")).json()["messages"]
    want = {k: pdf[k] for k in ("id", "state", "kind", "mime", "size")}
    assert [m["file"]["id"] for m in page] == [pdf["id"], jpg["id"]] and page[0]["file"] == want
    found = await _http(wa, "asha", "POST", "/team-chats/search", json={"q": "offer"})
    assert [m["file"] for m in found.json()["messages"]] == [want]
    window = "?start=2026-12-01T00:00:00Z&end=2026-12-02T00:00:00Z"
    day = await _http(wa, "asha", "GET", f"/team-chats/day{window}&messages=true")
    assert [m["file"] for m in day.json()["chats"][0]["messages"]] == [want]
    assert "file" not in (await _http(wa, "asha", "GET", f"/team-chats/day{window}")).text


@_DB_GATE
async def test_only_a_named_reader_gets_a_file(wa) -> None:
    """One answer for a person who is no reader and for a group that is not
    there, so nobody learns that the group or the file exists."""
    chat = await intake._link(wa)
    await _share(wa, "M1", PDF)
    fid = (await _files(wa, chat)).json()["files"][0]["id"]
    for who in ("admin", "owner", "ben", "bob", "bea"):
        for made, absent in (
            (await _files(wa, chat, who), await _files(wa, MISSING, who)),
            (await _open(wa, chat, fid, who), await _open(wa, MISSING, fid, who)),
        ):
            assert (made.status_code, _code(made)) == (404, "no_chat"), who
            assert made.json() == absent.json()
    assert (await _files(wa, chat, "nochat")).status_code == 403
    _admin(wa.p, wa.a, "DELETE FROM team_channel_readers WHERE organization_id = CAST(:o AS uuid)")
    assert _code(await _files(wa, chat)) == "no_chat", "a former reader"
    assert _code(await _open(wa, chat, fid)) == "no_chat"
    assert file_reads._out == []


@_DB_GATE
async def test_a_file_of_another_group_is_not_here(wa) -> None:
    chat = await intake._link(wa)
    await _share(wa, "M1", PDF)
    fid = (await _files(wa, chat)).json()["files"][0]["id"]
    other = await _group(wa, "asha", title="Nashik")
    for got in (await _open(wa, other, fid), await _open(wa, chat, MISSING),
                await _open(wa, chat, "x"), await _files(wa, other, query=f"?before_id={fid}"),
                await _files(wa, chat, query="?before_id=x")):
        assert (got.status_code, _code(got)) == (404, "no_file")
    assert (await _files(wa, other)).json() == {"files": [], "more": False}


@_DB_GATE
@pytest.mark.parametrize("cause", intake.CAUSES)
async def test_a_file_that_went_is_not_here(wa, cause) -> None:
    chat = await intake._link(wa)
    await _share(wa, "M1", PDF)
    fid = (await _files(wa, chat)).json()["files"][0]["id"]
    await cause(wa)
    listed, opened = await _files(wa, chat), await _open(wa, chat, fid)
    assert listed.status_code == 404 or listed.json() == {"files": [], "more": False}
    assert opened.status_code == 404
    page = await _http(wa, "asha", "GET", f"/team-chats/{chat}/messages")
    assert fid not in page.text


@_DB_GATE
async def test_a_file_that_a_browser_runs_is_a_download(wa) -> None:
    chat = await intake._link(wa)
    for mid, name, data in (("M1", "a.html", b"<html><script>alert(1)</script>"),
                            ("M2", "a.svg", b"<svg xmlns='http://www.w3.org/2000/svg'/>")):
        await _share(wa, mid, data, media_name=name)
    for row in (await _files(wa, chat)).json()["files"]:
        r = await _open(wa, chat, row["id"])
        assert r.headers["content-type"] == "application/octet-stream"
        assert r.headers["content-disposition"].startswith("attachment;")
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["cache-control"] == "private, no-store"
        assert r.headers["content-security-policy"] == "default-src 'none'; sandbox"


@_DB_GATE
async def test_a_file_with_no_bytes_and_a_bucket_that_fails(wa) -> None:
    chat = await intake._link(wa)
    await intake._say(wa, "M1")
    await intake._send(wa, "M1", too_large=True)
    await _share(wa, "M2", PDF)
    rows = {r["state"]: r for r in (await _files(wa, chat)).json()["files"]}
    got = await _open(wa, chat, rows["too_large"]["id"])
    detail = got.json()["detail"]
    assert (got.status_code, detail["code"], detail["state"]) == (409, "no_bytes", "too_large")
    for state in ("org_full", "failed"):
        _admin(wa.p, wa.a, "UPDATE team_channel_files SET state = :s WHERE id = CAST(:f AS uuid)",
               s=state, f=rows["too_large"]["id"])
        got = await _open(wa, chat, rows["too_large"]["id"])
        assert (got.status_code, got.json()["detail"]["state"]) == (409, state)
    kept = [r["id"] for r in (await _files(wa, chat, query="?kind=document")).json()["files"]]
    assert kept == [rows["stored"]["id"]]
    with structlog.testing.capture_logs() as logs:
        for fault, status, code in (
            (object_store.ObjectStoreError(kit.SECRET_TEXT), 503, "store_failed"),
            (object_store.ObjectNotFound(kit.SECRET_TEXT), 404, "no_file"),
        ):
            wa.bucket.get_fault = fault
            got = await _open(wa, chat, kept[0])
            assert (got.status_code, _code(got)) == (status, code)
        wa.bucket.get_fault, wa.bucket.on = None, False
        assert (await _open(wa, chat, kept[0])).status_code == 503
    key = next(iter(wa.bucket.objects))
    for secret in (kit.SECRET_TEXT, key, chat, "Offer.pdf", "Asha"):
        assert secret not in json.dumps(logs, default=str)
    assert file_reads._out == []


# ── The list ────────────────────────────────────────────────────────────────

@_DB_GATE
async def test_the_list_gives_each_file_once(wa, monkeypatch) -> None:
    """Three pages, with the end of each one inside files of ONE time."""
    monkeypatch.setattr(files, "PAGE", 3)
    chat = await intake._link(wa)
    for i in range(8):
        day = "02" if i < 6 else "01"
        await _share(wa, f"M{i}", PDF if i % 2 else JPG, sent_at=f"2026-12-{day}T10:00:00Z")
    seen: list[str] = []
    query, more = "", True
    while more:
        got = (await _files(wa, chat, query=query)).json()
        seen += [f["id"] for f in got["files"]]
        query, more = f"?before_id={seen[-1]}", got["more"]
    assert len(seen) == len(set(seen)) == 8
    old = await _files(wa, chat, query="?before=2026-12-02T00:00:00Z")
    new = await _files(wa, chat, query="?after=2026-12-02T00:00:00Z&kind=image")
    assert [f["id"] for f in old.json()["files"]] == seen[6:]
    assert len(new.json()["files"]) == 3 and new.json()["more"] is False
    for bad in ("?kind=x", "?after=2026-12-02", "?before_id=" + "x" * 65):
        assert (await _files(wa, chat, query=bad)).status_code == 422
    assert "sender" not in {p.name for r in file_reads.router.routes
                            if r.path.endswith("/files") for p in r.dependant.query_params}


@_DB_GATE
async def test_a_media_message_is_never_a_double(wa) -> None:
    """The export and the live number give one photo. Each shows, and only the
    live one holds the file. Two photos of one minute each hold their own."""
    chat = await intake._link(wa)
    at = datetime.now(UTC).replace(second=0, microsecond=0) - timedelta(hours=2)
    line = f"{at:%d/%m/%y, %H:%M} - Asha: <Media omitted>\n".encode() * 2
    got = await _later(wa, chat, line + f"{at:%d/%m/%y, %H:%M} - Asha: hello\n".encode(), tz="UTC")
    assert got.status_code == 200, got.text
    when = f"{at:%Y-%m-%dT%H:%M}"
    await _share(wa, "P1", JPG, media_name="", sent_at=f"{when}:10Z")
    await _share(wa, "P2", JPG + b"2", media_name="", sent_at=f"{when}:20Z")
    await _share(wa, "P3", JPG + b"3", media_name="", body="<Media omitted>",
                 sent_at=f"{when}:30Z")
    page = (await _http(wa, "asha", "GET", f"/team-chats/{chat}/messages")).json()["messages"]
    held = [m["file"]["id"] for m in page if m["file"]]
    assert len(held) == len(set(held)) == 3
    assert sum(m["kind"] == "media" and m["file"] is None for m in page) >= 1
    opened = [(await _open(wa, chat, fid)).content for fid in held]
    assert sorted(opened) == sorted([JPG, JPG + b"2", JPG + b"3"])


# ── The bytes ───────────────────────────────────────────────────────────────

@_DB_GATE
async def test_a_slow_bucket_holds_no_session(wa, monkeypatch) -> None:
    from acb_common import db as common_db

    chat = await intake._link(wa)
    await _share(wa, "M1", PDF)
    fid = (await _files(wa, chat)).json()["files"][0]["id"]
    out: list[int] = []

    async def reading() -> None:
        out.append(common_db.get_engine().pool.checkedout())

    wa.bucket.reading = reading
    assert (await _open(wa, chat, fid)).status_code == 200
    assert out == [0]


@_DB_GATE
async def test_the_places(wa, monkeypatch) -> None:
    """Four files of one org at one time. The next one waits, and then it is a
    503."""
    monkeypatch.setattr(file_reads, "PLACE_WAIT_S", 0.3)
    chat = await intake._link(wa)
    await _share(wa, "M1", PDF)
    fid = (await _files(wa, chat)).json()["files"][0]["id"]
    held = [await file_reads._place(wa.a, m) for m in ("x", "x", "y", "y")]
    got = await _open(wa, chat, fid)
    assert (got.status_code, _code(got), got.headers["retry-after"]) == (503, "busy", "5")
    held.pop().free()
    assert (await _open(wa, chat, fid)).status_code == 200
    held.clear()
    assert file_reads._out == []


@_DB_GATE
async def test_the_list_uses_its_index(wa, app_engine) -> None:  # noqa: F811
    """As the app role under FORCE RLS, with 200,000 messages and 25,000
    files of one group."""
    chat = await _group(wa, "asha")
    _admin(wa.p, wa.a,
           "WITH m AS (INSERT INTO team_channel_messages (organization_id, channel_id, source, "
           "source_key, sent_at, kind, sender_label, body) SELECT CAST(:o AS uuid), "
           "CAST(:c AS uuid), 'trial', 'k' || i, now() - i * interval '1 minute', 'media', "
           "'Asha', '' FROM generate_series(1, 200000) i "
           "RETURNING organization_id, channel_id, id, sent_at) "
           "INSERT INTO team_channel_files (organization_id, channel_id, message_id, state, "
           "sent_at) SELECT organization_id, channel_id, id, 'failed', sent_at FROM m "
           "ORDER BY sent_at LIMIT 25000", c=chat)
    _admin(wa.p, wa.a, "ANALYZE team_channel_files")
    _admin(wa.p, wa.a, "ANALYZE team_channel_messages")
    now = datetime.now(UTC)
    base = {"cid": chat, "n": files.PAGE + 1}
    for name, sql, more in (
        ("newest", files.list_sql(), {}),
        ("place", files.list_sql(place=True), {"at": now - timedelta(days=130), "fid": MISSING}),
        ("dates", files.list_sql(after=True, before=True),
         {"after": now - timedelta(days=130), "before": now - timedelta(days=125)}),
    ):
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": wa.a})
            c.execute(text("SET LOCAL random_page_cost = 1.1"))
            got = c.execute(text(f"EXPLAIN (ANALYZE, FORMAT JSON) {sql}"),
                            {**base, **more}).scalar_one()
        plan = (got if isinstance(got, list) else json.loads(got))[0]
        scan = [n for n in _nodes(plan["Plan"])
                if n.get("Relation Name") == "team_channel_files"]
        assert [n.get("Index Name") for n in scan] == ["ix_team_channel_files_sent_at"], (name, plan)
        assert scan[0]["Actual Rows"] <= files.PAGE + 1, (name, plan)
        read = [n for n in _nodes(plan["Plan"])
                if n.get("Relation Name") == "team_channel_messages"]
        assert all(n["Actual Rows"] <= 1 for n in read), (name, plan)
        print(f"EXPLAIN {name}: {plan['Execution Time']:.1f} ms")


# ── The search for files (FILES-3a, §7.15.7) ────────────────────────────────

async def _find(w: Any, who: str = "asha", **body: Any) -> Any:
    return await _http(w, who, "POST", "/team-chats/search", json=body)


@_DB_GATE
async def test_a_search_finds_files_by_kind_person_day_and_group(wa) -> None:
    await intake._link(wa)
    await _share(wa, "M1", PDF, sent_at="2026-12-01T10:00:00Z")
    await _share(wa, "M2", JPG, media_name="", sent_at="2026-12-02T10:00:00Z")
    await intake._say(wa, "M3", sent_at="2026-12-03T10:00:00Z")
    await intake._send(wa, "M3", too_large=True)
    other = await _group(wa, "asha", title="Nashik")
    at = datetime(2026, 12, 4, 10, tzinfo=UTC)
    await _fill(wa, other, [_msg("a", at, kind="media", body="", media_name="Plan.jpg"),
                            _msg("b", at, "a text"), _msg("c", at, kind="media", body="", media_name="x")])
    _admin(wa.p, wa.a,
           "INSERT INTO team_channel_files (organization_id, channel_id, message_id, state, kind, "
           "mime, size_bytes, sha256, content, sent_at) SELECT organization_id, channel_id, id, "
           "'stored', 'image', 'image/jpeg', 1, repeat('a', 64), '\\x00'::bytea, sent_at "
           "FROM team_channel_messages WHERE channel_id = CAST(:c AS uuid) AND source_key = 'a' "
           "AND organization_id = CAST(:o AS uuid)", c=other)

    async def days(**body: Any) -> list[int]:
        got = await _find(wa, **body)
        assert got.status_code == 200, got.text
        assert all(m["file"] for m in got.json()["messages"])
        return [int(m["sent_at"][8:10]) for m in got.json()["messages"]]

    assert await days(files="any") == [4, 3, 2, 1], "a media message with no file row is out"
    assert await days(files="image") == [4, 2]
    assert await days(files="document") == [1], "a file with no bytes has no kind"
    assert await days(files="video") == await days(files="audio") == []
    assert await days(files="image", sender="asha") == [2]
    assert await days(files="image", chat=other) == [4]
    assert await days(files="any", q="offer", before="2026-12-02T00:00:00Z") == [1]
    assert await days(files="any", after="2026-12-02T00:00:00Z",
                      before="2026-12-03T00:00:00Z") == [2]
    first = (await _find(wa, files="any")).json()["messages"][1]["id"]
    assert await days(files="any", before_id=first) == [2, 1]
    for bad in ({"files": "zip"}, {"files": "image\x00"}, {"files": ["image"]}):
        assert (await _find(wa, **bad)).status_code == 422
    assert _code(await _find(wa)) == _code(await _find(wa, files=None)) == "no_words"


@_DB_GATE
async def test_a_search_for_files_reads_only_the_groups_of_the_member(wa) -> None:
    chat = await intake._link(wa)
    await _share(wa, "M1", PDF)
    assert len((await _find(wa, files="any")).json()["messages"]) == 1
    for who in ("admin", "owner", "ben", "bob", "bea"):
        assert (await _find(wa, who, files="any")).json()["messages"] == [], who
        made = await _find(wa, who, files="any", chat=chat)
        absent = await _find(wa, who, files="any", chat=MISSING)
        assert (made.status_code, made.json()) == (absent.status_code, absent.json())
        assert _code(made) == "no_chat"


@_DB_GATE
async def test_a_search_for_files_ends_in_its_time(wa, app_engine) -> None:  # noqa: F811
    """As the app role under FORCE RLS, with four groups of 50,000 messages.
    One message of ten is media, and 25,000 files are older than each scan.
    So the search finds none, and it reads all of its 80,000 rows."""
    chats = [await _group(wa, "asha", title=f"G{i}") for i in range(4)]
    _admin(wa.p, wa.a,
           "WITH m AS (INSERT INTO team_channel_messages (organization_id, channel_id, source, "
           "source_key, sent_at, kind, sender_label, body) SELECT CAST(:o AS uuid), "
           "g.c, 'trial', 'k' || i, now() - i * interval '1 minute', "
           "CASE WHEN i % 10 = 0 OR i > 43750 THEN 'media' ELSE 'text' END, 'Asha', 'k' || i "
           "FROM generate_series(1, 50000) i, unnest(CAST(:c AS uuid[])) g (c) "
           "RETURNING organization_id, channel_id, id, sent_at) "
           "INSERT INTO team_channel_files (organization_id, channel_id, message_id, state, "
           "sent_at) SELECT organization_id, channel_id, id, 'failed', sent_at FROM m "
           "ORDER BY sent_at LIMIT 25000", c=chats)
    _admin(wa.p, wa.a, "ANALYZE team_channel_files")
    _admin(wa.p, wa.a, "ANALYZE team_channel_messages")
    for kind in (chat_messages.FILE_ANY, "image"):
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": wa.a})
            c.execute(text("SELECT set_config('statement_timeout', :ms, true)"),
                      {"ms": str(chat_messages.SEARCH_TIMEOUT_MS)})
            got = c.execute(text("EXPLAIN (ANALYZE, FORMAT JSON) "
                                 + chat_messages.found_sql(files=kind)),
                            {"ids": chats, "scan": chat_messages.SEARCH_SCAN,
                             "matches": 500, "n": 51, "words": ["%"], "sender": None,
                             **({} if kind == chat_messages.FILE_ANY else {"file_kind": kind})},
                            ).scalar_one()
        plan = (got if isinstance(got, list) else json.loads(got))[0]
        print(f"EXPLAIN {kind}: {plan['Execution Time']:.1f} ms")
        assert plan["Execution Time"] < chat_messages.SEARCH_TIMEOUT_MS / 2, plan


# ── Mira opens a file (FILES-3b, task 6784) ─────────────────────────────────

def _link_of(w: Any, chat: str, key: str = "M1") -> str:
    mid = _admin(w.p, w.a, "SELECT id FROM team_channel_messages WHERE organization_id = "
                           "CAST(:o AS uuid) AND source_key = :k", k=key)[0]
    return f"/team-chats/{chat}?message={mid}"


@_DB_GATE
async def test_mira_opens_a_file_for_a_reader_only(wa, gateway) -> None:  # noqa: F811
    chat = await intake._link(wa)
    await _share(wa, "M1", b"the price is 4200", media_name="offer.txt")
    link, sid = _link_of(wa, chat), _own(wa, "asha")
    text = await _ask(wa, "asha", "open_team_chat_file", sid, message=link)
    assert "  | the price is 4200" in text and link in text
    assert _used(wa, sid), "the chat holds the mark"
    assert gateway.paths[-1].endswith("/content")
    # An admin who is not named, and a member of another org, get the answer
    # of a person who asks for a group that is not there.
    absent = link.replace(chat, MISSING)
    for who, org in (("admin", None), ("owner", None), ("ben", None), ("bob", wa.b)):
        gateway.paths.clear()
        made = await _ask(wa, who, "open_team_chat_file", org=org, message=link)
        assert made == await _ask(wa, who, "open_team_chat_file", org=org, message=absent), who
        assert "4200" not in made and not any(p.endswith("/content") for p in gateway.paths)
    # A reader who is taken off the list hears the same words, at once.
    r = await _http(wa, "admin", "PATCH", f"/team-chats/{chat}",
                    json={"remove_readers": [_email("asha")]})
    assert r.status_code == 200, r.text
    gateway.paths.clear()
    former = await _ask(wa, "asha", "open_team_chat_file", message=link)
    assert former == await _ask(wa, "asha", "open_team_chat_file", message=absent)
    assert not any(p.endswith("/content") for p in gateway.paths)
    # No table holds the text. The bytes of the file read as hex here.
    tables = [t for t, in _rows(wa.p, wa.a, "SELECT quote_ident(relname) FROM pg_class WHERE "
                                "relkind = 'r' AND relnamespace = 'public'::regnamespace")]

    def holders(words: str) -> list[str]:
        each = " UNION ALL ".join(
            f"SELECT '{t}' AS name WHERE EXISTS (SELECT 1 FROM public.{t} r "
            "WHERE strpos(r::text, :w) > 0)" for t in tables)
        return [name for name, in _rows(wa.p, wa.a, each, w=words)]

    assert "team_channel_messages" in holders("offer.txt"), "non-vacuity"
    assert holders("price is 4200") == []


@_DB_GATE
@pytest.mark.parametrize(("cause", "code"), list(zip(intake.CAUSES, (
    "no_file", "no_file", "no_file", "no_group", "no_message", "no_message"), strict=True)))
async def test_mira_opens_no_file_that_went(wa, gateway, cause, code) -> None:  # noqa: F811
    chat = await intake._link(wa)
    await _share(wa, "M1", b"the price is 4200", media_name="offer.txt")
    link = _link_of(wa, chat)
    await cause(wa)
    text = await _ask(wa, "asha", "open_team_chat_file", message=link)
    assert text == tc.refusal(code)
    assert not any(p.endswith("/content") for p in gateway.paths)


# ── Mira saves a file (FILES-3c, task 6785) ─────────────────────────────────

@pytest.fixture
def saves(wa, gateway, tmp_path, monkeypatch) -> Any:  # noqa: F811 - the fixtures
    """The working dir of the assistant in each org, as a run and the workspace
    route find it. ``ask`` is one call of the save, and ``files`` the disk."""
    from importlib import import_module

    from acb_graph import db as graph_db
    from acb_skills.agent_paths import agent_state_dir, tenant_instance, thread_slug
    from gateway.routes import agent as agent_routes
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import NullPool

    write = import_module("acb_skills.write_artifact")
    monkeypatch.setattr(get_settings(), "agents_clone_dir", str(tmp_path / "agents"))
    clone = tmp_path / "agents" / "repos" / "orchestrator"
    clone.mkdir(parents=True)
    (clone / "config.json").write_text('{"name": "x"}', encoding="utf-8")
    monkeypatch.setattr(agent_routes, "_AGENT_REGISTRY", [{"name": "orchestrator"}])
    monkeypatch.setattr(agent_routes, "_load_dynamic_agents", lambda: [])
    eng = create_engine(wa.p.app_url, poolclass=NullPool, future=True)
    factory = sessionmaker(bind=eng, expire_on_commit=False, future=True)
    monkeypatch.setattr(graph_db, "_session_factory", lambda: factory)

    async def nothing(*_a: Any, **_kw: Any) -> None:
        return None

    monkeypatch.setattr(write, "_notify", nothing)

    def root(org: str) -> Any:
        made = agent_state_dir("orchestrator", tenant_instance(org))
        made.mkdir(parents=True, exist_ok=True)
        return made

    async def ask(who: str, sid: str, *links: str, org: str | None = None) -> str:
        async with _run_as(wa, who, sid, org=org, workspace_root=str(root(org or wa.a)),
                           instance=tenant_instance(org or wa.a)):
            return await tc.save_team_chat_files("\n".join(links))

    def on_disk(org: str | None = None) -> dict[str, bytes]:
        top = root(org or wa.a)
        return {p.relative_to(top).as_posix(): p.read_bytes()
                for p in sorted((top / "inputs").rglob("*")) if p.is_file()}

    wa.ask, wa.on_disk, wa.gateway = ask, on_disk, gateway
    wa.folder = lambda sid: f"inputs/{thread_slug(sid)}"
    yield wa
    eng.dispose()


def _content(w: Any) -> int:
    return sum(p.endswith("/content") for p in w.gateway.paths)


def _token(text: str) -> str:
    return re.sub(r"\b[0-9a-f]{16}\b", "TOKEN", text)


@_DB_GATE
async def test_mira_saves_a_photo_and_a_pdf_for_a_reader_only(saves) -> None:
    chat = await intake._link(saves)
    await _share(saves, "M1", PDF)
    await _share(saves, "M2", JPG, media_name="")
    links = [_link_of(saves, chat, mid) for mid in ("M1", "M2")]
    sid = _own(saves, "asha")
    text = await saves.ask("asha", sid, *links)
    assert "Saved 2 of 2 files" in text and _used(saves, sid)
    folder = saves.folder(sid)
    assert saves.on_disk() == {f"{folder}/Offer.pdf": PDF, f"{folder}/file.jpg": JPG}
    # A person who is no reader, and one of another org, hear the words of a
    # group that is not there.
    absent = links[0].replace(chat, MISSING)
    for who, org in (("admin", None), ("owner", None), ("ben", None), ("bob", saves.b)):
        saves.gateway.paths.clear()
        own = _own(saves, who, org=org)
        made = await saves.ask(who, own, links[0], org=org)
        assert made == await saves.ask(who, own, absent, org=org) == tc.refusal("no_group"), who
        assert _content(saves) == 0
    # So does a former reader, at once.
    r = await _http(saves, "admin", "PATCH", f"/team-chats/{chat}",
                    json={"remove_readers": [_email("asha")]})
    assert r.status_code == 200, r.text
    saves.gateway.paths.clear()
    assert _token(await saves.ask("asha", sid, links[0])) == _token(
        await saves.ask("asha", sid, absent))
    assert _content(saves) == 0
    assert len(saves.on_disk()) == 2 and saves.on_disk(saves.b) == {}


@_DB_GATE
@pytest.mark.parametrize(("cause", "code"), list(zip(intake.CAUSES, (
    "no_file", "no_file", "no_file", "no_group", "no_message", "no_message"), strict=True)))
async def test_mira_saves_no_file_that_went(saves, cause, code) -> None:
    chat = await intake._link(saves)
    await _share(saves, "M1", PDF)
    link = _link_of(saves, chat)
    await cause(saves)
    assert await saves.ask("asha", _own(saves, "asha"), link) == tc.refusal(code)
    assert saves.on_disk() == {} and _content(saves) == 0


@_DB_GATE
async def test_a_delete_after_the_row_is_read_saves_no_byte(saves, monkeypatch) -> None:
    """The row was there, and the file goes before its bytes are asked for."""
    chat = await intake._link(saves)
    await _share(saves, "M1", PDF)
    real = tc._file_bytes

    async def late(path: str, member: str) -> bytes:
        await intake._delete_message(saves)
        return await real(path, member)

    monkeypatch.setattr(tc, "_file_bytes", late)
    text = await saves.ask("asha", _own(saves, "asha"), _link_of(saves, chat))
    assert text == tc.refusal("no_file") and _content(saves) == 1
    assert saves.on_disk() == {}


@_DB_GATE
@pytest.mark.parametrize("cause", intake.CAUSES)
async def test_a_saved_copy_stays_for_its_member_only(saves, cause) -> None:
    """D275 point 3. The copy outlives each cause, and it opens in the chat of
    its member. Another member gets a 404, through that chat and through a chat
    of their own."""
    chat = await intake._link(saves)
    await _share(saves, "M1", PDF)
    sid, theirs = _own(saves, "asha"), _own(saves, "ben")
    await saves.ask("asha", sid, _link_of(saves, chat))
    await cause(saves)
    path = f"{saves.folder(sid)}/Offer.pdf"

    async def opened(who: str, session: str) -> Any:
        return await _http(saves, who, "GET", f"/agent/workspace/{session}/file",
                           params={"path": path})

    mine = await opened("asha", sid)
    assert (mine.status_code, mine.content) == (200, PDF)
    assert mine.headers["content-type"] == "application/pdf"
    for session in (sid, theirs):
        got = await opened("ben", session)
        assert got.status_code == 404 and PDF not in got.content, session
