"""FILES-5a (task 6803): a photo or a document for Mira, on a REAL database (R8).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §20.2 ("Done when").

The REAL ``POST /whatsapp/webhook`` route, the REAL ``bot_run``, ``files`` and
``acts`` SQL, the REAL ``workspace.store_chat_upload``, the REAL chat writers and
the REAL ``read_attachment`` run here, as a NOSUPERUSER NOBYPASSRLS role. Only
the model, the Cloud API provider and Redis are fakes. The seeds are those of
``test_wac_bot_run_r8.py``.

Run (real Postgres, ``TENANT_LADDER_DATABASE_URL``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_wac_files_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("pymupdf")

import pymupdf
import structlog
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from acb_skills import egress
from acb_skills.agent_paths import instance_slug, tenant_instance, thread_slug
from acb_skills.paste_frame import upload_note
from gateway.routes.whatsapp_channel import acts, files, inbound
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._wac_store import stored_uploads
from tests.unit.test_chat_write_under_rls import _user

# Fixtures by name: the imports are load-bearing.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_orchestrator_upload import clone  # noqa: F401
from tests.unit.test_wac_bot_run_r8 import (  # noqa: F401
    _admin_rows,
    _age,
    _change,
    _email,
    _in_scope,
    _phone,
    _seed_link,
    _seed_member,
    _webhook,
    bot,
    granted,
)

pytestmark = [_DB_GATE, pytest.mark.skipif(
    not os.environ.get("TENANT_LADDER_DATABASE_URL", "").strip(),
    reason="TENANT_LADDER_DATABASE_URL unset. R8 needs a real Postgres. A skip is not a pass.")]

_ROOT = Path(__file__).resolve().parents[2]
_TABLE = "whatsapp_bot_messages"
_ANSWER = "The total is 4200."
_FAILED = "Metorite could not answer just now. Try again in a few minutes."
_JPEG = b"\xff\xd8\xff\xe0" + b"photo" * 40


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_wac_files_r8.py" in r8_lists.must_run()


def _pdf(words: str) -> bytes:
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), words)
    return doc.tobytes()


def _sha(data: bytes) -> str:
    return base64.b64encode(hashlib.sha256(data).digest()).decode()


class _Redis:
    """The four calls of ``egress.mark_untrusted_answer``."""

    def __init__(self) -> None:
        self.keys: dict[str, str] = {}
        self.down = False

    async def setex(self, key: Any, _ttl: int, value: str) -> None:
        if self.down:
            raise ConnectionError("redis is down")
        self.keys[str(key)] = value

    async def get(self, key: Any) -> str | None:
        return self.keys.get(str(key))


class _Meta:
    """The Cloud API: the files by media id, and each text that went out."""

    def __init__(self) -> None:
        self.files: dict[str, dict[str, Any]] = {}
        self.resolved: list[str] = []
        self.fetched: list[str] = []
        self.sent: list[str] = []
        self.faults: list[BaseException] = []
        self.during: Any = None
        #: The cap of each stream, and False for a driver that does not hold it.
        self.caps: list[int] = []
        self.holds_the_cap = True

    def add(self, data: bytes, *, size: int | None = None, sha: str | None = None) -> str:
        media_id = str(uuid.uuid4().int)[:16]
        self.files[media_id] = {"data": data, "size": len(data) if size is None else size,
                                "sha": sha}
        return media_id

    async def resolve_media(self, media_id: str) -> Any:
        from whatsapp_ingestion.providers.base import MediaFetchError, MediaRef

        self.resolved.append(media_id)
        if self.faults:
            raise self.faults.pop(0)
        if media_id not in self.files:
            raise MediaFetchError("http_error")
        return MediaRef(url=f"https://lookaside.fbsbx.com/{media_id}",
                        file_size=self.files[media_id]["size"],
                        sha256=self.files[media_id]["sha"])

    async def fetch_media_url(self, url: str, *, max_bytes: int) -> bytes:
        from whatsapp_ingestion.providers.base import MediaFetchError

        media_id = url.rsplit("/", 1)[-1]
        self.fetched.append(media_id)
        self.caps.append(max_bytes)
        if self.during is not None:
            await self.during()
        data = self.files[media_id]["data"]
        if self.holds_the_cap and len(data) > max_bytes:
            raise MediaFetchError("too_large")
        return data

    async def send_text(self, _to: str, body: str, **_kw: Any) -> str:
        self.sent.append(body)
        return f"wamid.out.{uuid.uuid4().hex[:12]}"

    async def show_typing(self, _wamid: str) -> bool:
        return True

    async def send_reaction(self, *_a: Any) -> str:
        return "wamid.reaction"


class _Model:
    """``run_agent``. It opens the artifact context that the executor gives the
    run, and it calls ``read_attachment`` when *reads* names a file."""

    def __init__(self, code: Path) -> None:
        self.code = code
        self.calls: list[dict[str, Any]] = []
        self.reads: str | None = None
        self.read: list[str] = []
        self.redis: _Redis | None = None

    async def __call__(self, agent: str, payload: dict[str, Any], **kw: Any) -> Any:
        from acb_common.assistant_profile import typed_words
        from orchestrator._tool_injection import _whatsapp_withheld

        self.calls.append({"agent": agent, "payload": dict(payload), **kw,
                           "typed": typed_words(), "withheld": _whatsapp_withheld(),
                           "marked": bool(self.redis and self.redis.keys)})
        if self.reads is not None:
            self.read.append(await self._read(kw, self.reads))
        return {"result": _ANSWER}

    async def _read(self, kw: dict[str, Any], name: str) -> str:
        from acb_skills.attachment_tools import read_attachment
        from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context
        from orchestrator.executor import _resolve_run_workspace

        cfg = json.loads((self.code / "config.json").read_text(encoding="utf-8"))
        ws, key = _resolve_run_workspace(self.code, cfg,
                                         organization_id=kw["organization_id"])
        with artifact_context_scope():
            bind_artifact_context(session_id=kw["thread_id"], agent_name="orchestrator",
                                  run_id="r-files", workspace_root=ws, instance=key)
            return await read_attachment(name)

    @property
    def message(self) -> str:
        return self.calls[-1]["payload"]["message"]


@pytest.fixture()
def fb(bot, clone, monkeypatch):  # noqa: F811
    """The channel with files on for both orgs, and one linked member of org A."""
    s, p = get_settings(), bot.p
    both = f"{p.org_a},{p.org_b}"
    for name, value in (
        ("whatsapp_assistant_native_ui", True), ("whatsapp_bot_files_orgs", both),
        ("whatsapp_assistant_writes", True), ("whatsapp_assistant_writes_orgs", both),
        ("gateway_session_secret", "files-5a-r8-key"), ("attachment_ocr", True),
    ):
        monkeypatch.setattr(s, name, value, raising=False)
    from whatsapp_ingestion.providers import factory

    meta, model, redis = _Meta(), _Model(clone), _Redis()
    model.redis = redis
    monkeypatch.setattr(factory, "build_provider", lambda _n, _c: meta)
    monkeypatch.setattr(bot.bot_run, "_executor", lambda: model)
    monkeypatch.setattr(egress, "get_tenant_redis", lambda: redis)
    monkeypatch.setattr(files, "_ONE_FILE", asyncio.Lock())
    monkeypatch.setattr(files, "_LINES", {})
    monkeypatch.setattr(files, "_KEEPS", {})
    monkeypatch.setattr(inbound, "_UNREAD_SENT", {})
    email, phone = _email(), _phone()
    _seed_member(p.admin_engine, org=p.org_a, email=email)
    _seed_link(p.admin_engine, org=p.org_a, email=email, phone=phone)
    return SimpleNamespace(bot=bot, p=p, meta=meta, model=model, redis=redis, s=s,
                           email=email, phone=phone, patch=monkeypatch,
                           state=clone.parents[1] / "state" / "orchestrator")


def _file(phone: str, media_id: str, *, kind: str = "image", mime: str = "image/jpeg",
          caption: str | None = None, name: str | None = None, sha: str | None = None,
          wamid: str | None = None, forwarded: bool = False) -> dict[str, Any]:
    change = _change(phone, "x", wamid)
    msg = change["value"]["messages"][0]
    del msg["text"]
    body = {"id": media_id, "mime_type": mime, "caption": caption, "filename": name,
            "sha256": sha}
    msg.update({"type": kind, kind: {k: v for k, v in body.items() if v is not None}})
    if forwarded:
        msg["context"] = {"forwarded": True}
    return change


async def _send(fb, *changes: dict[str, Any], together: bool = False) -> None:
    await _webhook(fb.bot, *((c,) for c in changes), together=together)


def _rows(fb, phone: str | None = None) -> list[Any]:
    return _admin_rows(fb.bot, f"SELECT * FROM {_TABLE} WHERE wa_id = :w AND direction = 'in' "
                       "ORDER BY received_at", w=phone or fb.phone)


def _sid(fb) -> str:
    return str(_rows(fb)[0].chat_session_id)


def _digest(fb) -> str:
    return hashlib.sha256(_rows(fb)[0].wamid.encode()).hexdigest()[:8]


def _photo(fb) -> str:
    """The name of the first photo of the phone."""
    return f"photo-{_digest(fb)}.jpg"


def _forwarded(fb) -> str:
    return f"forwarded-{_digest(fb)}.pdf"


def _dir(fb, org: str, sid: str) -> Path:
    return fb.state / instance_slug(tenant_instance(org)) / "inputs" / thread_slug(sid)


def _on_disk(fb) -> list[Path]:
    return stored_uploads(fb.state)


def _in_store(fb) -> list[str]:
    return [r[0] for r in _admin_rows(
        fb.bot, "SELECT path FROM agent_blob WHERE folder = 'inputs' "
        "AND instance IN (:a, :b) AND path LIKE :sid ORDER BY path",
        a=tenant_instance(fb.p.org_a), b=tenant_instance(fb.p.org_b),
        sid=f"inputs/{thread_slug(_sid(fb))}/%")]


def _turn(fb, role: str = "user") -> list[str]:
    return [r[0] for r in _admin_rows(
        fb.bot, "SELECT content FROM chat_message WHERE session_id = :s AND role = :r "
        "ORDER BY timestamp_ms, id", s=_sid(fb), r=role)]


# ── 1 and 2: a file with a question ─────────────────────────────────────────


async def test_1_a_photo_with_a_question_runs_with_the_caption_and_the_note(fb) -> None:
    media_id = fb.meta.add(_JPEG)
    await _send(fb, _file(fb.phone, media_id, caption="What does this say?", sha=_sha(_JPEG)))

    name = _photo(fb)
    path = f"inputs/{thread_slug(_sid(fb))}/{name}"
    (call,) = fb.model.calls
    assert call["agent"] == "orchestrator" and call["organization_id"] == fb.p.org_a
    assert call["payload"]["message"] == f"What does this say?\n\n{upload_note((path,))}"
    # The note is the server's. The member typed the caption alone.
    assert call["typed"] == "What does this say?"
    assert not call["withheld"] & {"read_attachment", "analyze_image"}
    assert files.FILES_RULE in call["payload"]["system_context"]

    (kept,) = _on_disk(fb)
    assert kept == _dir(fb, fb.p.org_a, _sid(fb)) / name and kept.read_bytes() == _JPEG
    assert _in_store(fb) == [path]
    (row,) = _rows(fb)
    assert (row.state, row.error_code) == ("replied", None)
    assert row.media == {"kind": "image", "mime": "image/jpeg", "name": name,
                         "caption": True, "path": path}
    assert _turn(fb) == [f"What does this say?\n\n{upload_note((path,))}"]
    assert fb.meta.sent == [_ANSWER]
    # Rule 1: the chat is marked before the model runs.
    assert call["marked"] is True
    assert len(fb.redis.keys) == 1 and _sid(fb) in next(iter(fb.redis.keys))


async def test_2_a_pdf_with_a_question_is_read_by_read_attachment(fb) -> None:
    pdf = _pdf("Invoice total 4200 rupees")
    fb.model.reads = "invoice.pdf"
    await _send(fb, _file(fb.phone, fb.meta.add(pdf), kind="document", mime="application/pdf",
                          name="invoice.pdf", caption="What is the total?", sha=_sha(pdf)))
    (read,) = fb.model.read
    assert "Invoice total 4200 rupees" in read
    assert fb.model.message.startswith("What is the total?\n\n")
    assert fb.meta.sent == [_ANSWER]


# ── 3 and 4: no caption ─────────────────────────────────────────────────────


async def test_3_a_file_with_no_caption_is_kept_and_the_next_text_sees_it(fb) -> None:
    pdf = _pdf("Clause nine ends in March")
    await _send(fb, _file(fb.phone, fb.meta.add(pdf), kind="document",
                          mime="application/pdf", name="lease.pdf"))
    assert fb.model.calls == [] and fb.meta.sent == [files.REPLY_HAVE]
    assert [p.name for p in _on_disk(fb)] == ["lease.pdf"]
    (row,) = _rows(fb)
    assert (row.state, row.error_code) == ("replied", None)

    fb.model.reads = "lease.pdf"
    await _send(fb, _change(fb.phone, "When does clause nine end?"))
    note = upload_note((f"inputs/{thread_slug(_sid(fb))}/lease.pdf",))
    history = fb.model.calls[0]["payload"]["messages"]
    assert history == [{"role": "user", "content": f"File\n\n{note}"},
                       {"role": "assistant", "content": files.REPLY_HAVE}]
    assert "Clause nine ends in March" in fb.model.read[0]


async def test_4_five_photos_with_no_caption_give_one_line(fb) -> None:
    changes = [_file(fb.phone, fb.meta.add(_JPEG + bytes([n]))) for n in range(5)]
    await _webhook(fb.bot, tuple(changes))
    assert fb.model.calls == [] and fb.meta.sent == [files.REPLY_HAVE]
    assert len(_on_disk(fb)) == 5
    assert [(r.state, r.error_code) for r in _rows(fb)] == (
        [("replied", None)] + [("replied", "media_quiet")] * 4)


# ── 5: at most once ─────────────────────────────────────────────────────────


async def test_5_a_redelivery_stores_one_file_and_sends_one_answer(fb) -> None:
    change = _file(fb.phone, fb.meta.add(_JPEG), caption="What is this?", wamid="wamid.dup.f5")
    await _send(fb, change, change, together=True)
    await _send(fb, change)
    assert len(fb.model.calls) == 1 and fb.meta.sent == [_ANSWER]
    assert len(_on_disk(fb)) == 1 and len(_rows(fb)) == 1 and len(fb.meta.fetched) == 1


async def test_5_a_crash_between_the_store_and_the_path_stores_one_file(fb) -> None:
    """The gateway dies after the write of the file, and before the path."""
    keep, died = files._keep_path, []

    async def _crash(message_id: str, path: str) -> bool:
        if not died:
            died.append(path)
            raise RuntimeError("the process died here")
        return await keep(message_id, path)

    fb.patch.setattr(files, "_keep_path", _crash)
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="What is this?"))
    (row,) = _rows(fb)
    assert row.state == "received" and "path" not in row.media and row.media["id"]
    assert fb.model.calls == [] and fb.meta.sent == [] and len(_on_disk(fb)) == 1

    _age(fb.bot, str(row.id), updated="10 minutes")
    assert await _in_scope(fb.bot, fb.bot.bot_run.sweep_once) == 1
    assert [p.name for p in _on_disk(fb)] == [_photo(fb)], "a second copy"
    assert len(_in_store(fb)) == 1
    assert len(fb.model.calls) == 1 and fb.meta.sent == [_ANSWER]
    assert _rows(fb)[0].media["path"].endswith(f"/{_photo(fb)}")


async def test_5_a_retry_that_finds_the_path_fetches_nothing(fb) -> None:
    real, calls = fb.bot.bot_run._model_answer, []

    async def _dies_once(*a: Any, **kw: Any) -> Any:
        calls.append(a[1])
        if len(calls) == 1:
            raise RuntimeError("crash after the path")
        return await real(*a, **kw)

    fb.patch.setattr(fb.bot.bot_run, "_model_answer", _dies_once)
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="What is this?"))
    (row,) = _rows(fb)
    assert row.state == "received" and row.media["path"] and "id" not in row.media
    _age(fb.bot, str(row.id), updated="10 minutes")
    await _in_scope(fb.bot, fb.bot.bot_run.sweep_once)
    assert len(fb.meta.fetched) == 1 and len(_on_disk(fb)) == 1
    # The stored turn has the note by now, and the caption is still alone.
    assert calls == ["What is this?", "What is this?"]
    assert fb.model.calls[-1]["marked"] is True
    assert fb.model.message.count("Read them with read_attachment.") == 1
    assert _turn(fb)[0].count("Read them with read_attachment.") == 1, "a second note"
    assert fb.meta.sent == [_ANSWER]


async def test_5_a_retry_that_finds_the_path_and_no_mark_runs_no_model(fb) -> None:
    async def _dies(*_a: Any, **_kw: Any) -> Any:
        raise RuntimeError("crash after the path")

    real = fb.bot.bot_run._model_answer
    fb.patch.setattr(fb.bot.bot_run, "_model_answer", _dies)
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="What is this?"))
    fb.patch.setattr(fb.bot.bot_run, "_model_answer", real)
    fb.redis.down = True
    _age(fb.bot, str(_rows(fb)[0].id), updated="10 minutes")
    await _in_scope(fb.bot, fb.bot.bot_run.sweep_once)
    assert fb.model.calls == [] and fb.meta.sent == []
    assert (_rows(fb)[0].state, _rows(fb)[0].tries) == ("received", 2)
    fb.redis.down = False
    _age(fb.bot, str(_rows(fb)[0].id), updated="10 minutes")
    await _in_scope(fb.bot, fb.bot.bot_run.sweep_once)
    assert len(fb.model.calls) == 1 and fb.meta.sent == [_ANSWER]


async def test_5_two_files_with_one_name_and_other_bytes_both_stay(fb) -> None:
    for data in (_pdf("one"), _pdf("two"), _pdf("one")):
        await _send(fb, _file(fb.phone, fb.meta.add(data), kind="document",
                              mime="application/pdf", name="a.pdf", caption="Read it"))
    assert len({p.read_bytes() for p in _on_disk(fb)}) == len(_on_disk(fb)) >= 2


# ── 6: each refusal has its line ────────────────────────────────────────────


def _big(kind: str) -> bytes:
    return b"\xff\xd8\xff" + b"0" * files.MAX_BYTES[kind]


@pytest.mark.parametrize(("case", "line", "end", "gets"), [
    ("photo_over_5mb", files.REPLY_TOO_LARGE, ("replied", None), 0),
    ("size_that_lies", files.REPLY_TOO_LARGE, ("replied", None), 1),
    ("refused_kind", files.REPLY_KIND, ("replied", None), 0),
    ("fake_office", files.REPLY_KIND, ("replied", None), 1),
    ("wrong_hash", files.REPLY_NOT_FETCHED, ("failed", "media_fetch"), 2),
    ("no_such_media", files.REPLY_NOT_FETCHED, ("failed", "media_fetch"), 0),
    ("not_a_media_id", files.REPLY_NOT_FETCHED, ("failed", "media_fetch"), 0),
    ("redis_down", files.REPLY_NOT_FETCHED, ("failed", "media_fetch"), 1),
    ("document_over_25mb", files.REPLY_TOO_LARGE, ("replied", None), 0),
    ("driver_with_no_cap", files.REPLY_TOO_LARGE, ("replied", None), 1),
    ("wrong_hash_of_the_first_call", files.REPLY_NOT_FETCHED, ("failed", "media_fetch"), 2),
])
async def test_6_each_refusal_gives_its_line_and_no_file(fb, case, line, end, gets) -> None:
    kw: dict[str, Any] = {"caption": "Read this"}
    data = _JPEG
    if case == "photo_over_5mb":
        media = fb.meta.add(_big("image"))
    elif case == "size_that_lies":
        media = fb.meta.add(_big("image"), size=1000)
    elif case == "document_over_25mb":
        media = fb.meta.add(_pdf("x"), size=25 * 1024 * 1024 + 1)
        kw.update(kind="document", mime="application/pdf", name="big.pdf")
    elif case == "driver_with_no_cap":
        media = fb.meta.add(_big("image"), size=1000)
        fb.meta.holds_the_cap = False
    elif case == "wrong_hash_of_the_first_call":
        media = fb.meta.add(data, sha=hashlib.sha256(b"other").hexdigest())
    elif case == "refused_kind":
        media = fb.meta.add(b"MZ")
        kw.update(kind="document", mime="application/x-msdownload", name="setup.exe")
    elif case == "fake_office":
        media = fb.meta.add(b"\x7fELF" + b"\x00\x01\x02" * 400)
        kw.update(kind="document", mime="application/msword", name="old.doc")
    elif case == "wrong_hash":
        media = fb.meta.add(data)
        kw["sha"] = _sha(b"other bytes")
    elif case == "no_such_media":
        media = "1234567890"
    elif case == "not_a_media_id":
        media = "../1/messages"
    else:
        media = fb.meta.add(data)
        fb.redis.down = True
    await _send(fb, _file(fb.phone, media, **kw))
    assert fb.model.calls == [] and fb.meta.sent == [line]
    assert _on_disk(fb) == [] and _in_store(fb) == []
    (row,) = _rows(fb)
    assert (row.state, row.error_code) == end
    assert len(fb.meta.fetched) == gets
    # The row ended, so the handle of Meta and the hash are gone.
    assert "id" not in row.media and "sha256" not in row.media and "path" not in row.media


@pytest.mark.parametrize(("kind", "mime", "cap"), [
    ("image", "image/jpeg", 5 * 1024 * 1024),
    ("document", "application/pdf", 25 * 1024 * 1024)])
async def test_6_a_file_at_the_cap_comes_in_and_the_stream_holds_the_cap(
    fb, kind, mime, cap,
) -> None:
    media = fb.meta.add(_pdf("x") if kind == "document" else _JPEG, size=cap,
                        sha=hashlib.sha256(_JPEG).hexdigest() if kind == "image" else None)
    await _send(fb, _file(fb.phone, media, kind=kind, mime=mime, caption="Read it"))
    assert fb.meta.caps == [cap] and fb.meta.sent == [_ANSWER]


async def test_6_one_fault_of_meta_gets_a_second_try(fb) -> None:
    from whatsapp_ingestion.providers.base import MediaFetchError

    fb.meta.faults = [MediaFetchError("transport_error")]
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="What is this?"))
    assert len(fb.meta.resolved) == 2 and fb.meta.sent == [_ANSWER]


async def test_6_a_fetch_past_the_limit_ends_with_the_line(fb) -> None:
    fb.patch.setattr(files, "FETCH_LIMIT_S", 0.3)

    async def _hangs() -> None:
        await asyncio.sleep(30)

    fb.meta.during = _hangs
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="What is this?"))
    assert fb.meta.sent == [files.REPLY_NOT_FETCHED] and _on_disk(fb) == []
    assert _rows(fb)[0].error_code == "media_fetch"


async def test_6_a_slow_holder_does_not_fail_the_file_of_another_org(fb) -> None:
    """The wait has its own limit. The limit of the fetch starts after it."""
    other, phone = _email("b"), _phone()
    _seed_member(fb.p.admin_engine, org=fb.p.org_b, email=other)
    _seed_link(fb.p.admin_engine, org=fb.p.org_b, email=other, phone=phone)
    fb.patch.setattr(files, "FETCH_LIMIT_S", 1.0)

    async def _slow() -> None:
        await asyncio.sleep(0.7)

    fb.meta.during = _slow
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="Mine"),
                _file(phone, fb.meta.add(_JPEG), caption="Theirs"), together=True)
    assert fb.meta.sent == [_ANSWER, _ANSWER] and len(_on_disk(fb)) == 2


async def test_6_a_lock_that_stays_held_gives_the_row_back_and_ends_after_its_tries(
    fb,
) -> None:
    fb.patch.setattr(files, "LOCK_WAIT_S", 0.05)
    await files._ONE_FILE.acquire()
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="What is this?"))
    (row,) = _rows(fb)
    assert (row.state, row.tries) == ("received", 1) and row.media["id"]
    assert fb.meta.sent == [] and fb.meta.resolved == []
    for tries in (2, 3):
        _age(fb.bot, str(row.id), updated="10 minutes")
        assert await _in_scope(fb.bot, fb.bot.bot_run.sweep_once) == 1
        assert _rows(fb)[0].tries == tries
    # The last try has the last word, once, and nothing takes the row again.
    assert _rows(fb)[0].state == "failed" and fb.meta.sent == [_FAILED]
    _age(fb.bot, str(row.id), updated="10 minutes")
    assert await _in_scope(fb.bot, fb.bot.bot_run.sweep_once) == 0
    files._ONE_FILE.release()


async def test_6_a_row_that_waited_gets_its_answer_from_the_sweep(fb) -> None:
    fb.patch.setattr(files, "LOCK_WAIT_S", 0.05)
    await files._ONE_FILE.acquire()
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="What is this?"))
    files._ONE_FILE.release()
    _age(fb.bot, str(_rows(fb)[0].id), updated="10 minutes")
    await _in_scope(fb.bot, fb.bot.bot_run.sweep_once)
    assert fb.meta.sent == [_ANSWER] and len(_on_disk(fb)) == 1


async def test_6_a_slow_store_leaves_one_file_and_one_answer(fb) -> None:
    """The limit of the fetch never cancels the store."""
    from gateway.routes import workspace

    fb.patch.setattr(files, "FETCH_LIMIT_S", 0.3)
    real = workspace.store_chat_upload

    async def _slow(*a: Any, **kw: Any) -> Any:
        kept = await real(*a, **kw)
        await asyncio.sleep(0.8)
        return kept

    fb.patch.setattr(workspace, "store_chat_upload", _slow)
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="What is this?"))
    assert fb.meta.sent == [_ANSWER] and len(_on_disk(fb)) == 1
    assert _rows(fb)[0].media["path"] and len(fb.meta.fetched) == 1


async def test_6_the_lock_holds_the_bytes_of_one_file_also_in_the_store(fb) -> None:
    from gateway.routes import workspace

    other, phone = _email("b"), _phone()
    _seed_member(fb.p.admin_engine, org=fb.p.org_b, email=other)
    _seed_link(fb.p.admin_engine, org=fb.p.org_b, email=other, phone=phone)
    inside, most, real = [0], [0], workspace.store_chat_upload

    async def _comes() -> None:
        inside[0] += 1
        most[0] = max(most[0], inside[0])

    async def _slow(*a: Any, **kw: Any) -> Any:
        await asyncio.sleep(0.3)
        kept = await real(*a, **kw)
        inside[0] -= 1
        return kept

    fb.meta.during = _comes
    fb.patch.setattr(workspace, "store_chat_upload", _slow)
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="Mine"),
                _file(phone, fb.meta.add(_JPEG), caption="Theirs"), together=True)
    assert most == [1] and fb.meta.sent == [_ANSWER, _ANSWER]


def _late_store(fb, *, end: asyncio.Event) -> list[int]:
    """The store of org A waits for *end*. Org B stores at once."""
    from gateway.routes import workspace

    fb.patch.setattr(files, "KEEP_LIMIT_S", 0.3)
    real, started = workspace.store_chat_upload, []

    async def _store(*a: Any, **kw: Any) -> Any:
        if kw["organization_id"] == fb.p.org_a:
            started.append(1)
            await end.wait()
        return await real(*a, **kw)

    fb.patch.setattr(workspace, "store_chat_upload", _store)
    return started


async def test_6_a_store_that_never_returns_blocks_no_other_org(fb) -> None:
    other, phone = _email("b"), _phone()
    _seed_member(fb.p.admin_engine, org=fb.p.org_b, email=other)
    _seed_link(fb.p.admin_engine, org=fb.p.org_b, email=other, phone=phone)
    started = _late_store(fb, end=asyncio.Event())
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="Mine"))
    assert not files._ONE_FILE.locked() and fb.meta.sent == []
    await _send(fb, _file(phone, fb.meta.add(_JPEG), caption="Theirs"))
    assert fb.meta.sent == [_ANSWER] and _rows(fb, phone)[0].state == "replied"
    # Each later try waits for the one store that hangs. The third one ends it.
    row_id = str(_rows(fb)[0].id)
    for _ in range(2):
        _age(fb.bot, row_id, updated="10 minutes")
        await _in_scope(fb.bot, fb.bot.bot_run.sweep_once)
    assert started == [1] and len(files._KEEPS) == 1
    assert _rows(fb)[0].state == "failed" and fb.meta.sent == [_ANSWER, _FAILED]
    for task in list(files._KEEPS.values()):
        task.cancel()


@pytest.mark.parametrize("ends", ["before_the_retry", "during_the_retry"])
async def test_6_a_store_that_ends_late_gives_one_file_and_one_answer(fb, ends) -> None:
    end = asyncio.Event()
    started = _late_store(fb, end=end)

    async def _go() -> None:
        links = await inbound._active_links_for_phone(fb.phone)
        req = await fb.bot.bot_run.record_inbound(
            links, fb.phone, f"wamid.{uuid.uuid4().hex}", "What is this?",
            media={"id": fb.meta.add(_JPEG), "kind": "image", "mime": "image/jpeg",
                   "name": "photo-late.jpg", "caption": True})
        await fb.bot.bot_run.run_message(req)
        (task,) = files._KEEPS.values()
        assert _rows(fb)[0].state == "received" and fb.meta.sent == []
        if ends == "before_the_retry":
            before = _rows(fb)[0].updated_at
            end.set()
            await asyncio.wait({task}, timeout=5)
            (row,) = _rows(fb)
            # The path is there, and the sweep comes no later for it.
            assert row.state == "received" and row.media["path"] and row.updated_at == before
        else:
            asyncio.get_running_loop().call_later(0.1, end.set)
        await fb.bot.bot_run.run_message(req)

    await _in_scope(fb.bot, _go)
    assert started == [1] and len(fb.meta.fetched) == 1 and files._KEEPS == {}
    assert len(_on_disk(fb)) == 1 and fb.meta.sent == [_ANSWER]
    assert _rows(fb)[0].state == "replied"


async def test_6_three_late_stores_let_no_fourth_file_in(fb) -> None:
    """A late store keeps its bytes after its run let go of the lock."""
    end = asyncio.Event()
    late = {f"late-{n}": asyncio.create_task(end.wait()) for n in range(3)}
    files._KEEPS.update(late)
    try:
        await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="What is this?"))
        (row,) = _rows(fb)
        assert (row.state, row.tries) == ("received", 1) and row.media["id"]
        assert fb.meta.resolved == [] and fb.meta.sent == []
        assert not files._ONE_FILE.locked()
        # One store ends, and the file comes in.
        files._KEEPS.pop("late-0")
        _age(fb.bot, str(row.id), updated="10 minutes")
        await _in_scope(fb.bot, fb.bot.bot_run.sweep_once)
        assert fb.meta.sent == [_ANSWER] and len(_on_disk(fb)) == 1
    finally:
        for task in late.values():
            task.cancel()


async def test_6_a_store_that_ends_after_the_row_shows_the_file_in_the_next_turn(fb) -> None:
    end = asyncio.Event()
    _late_store(fb, end=end)

    async def _go() -> None:
        links = await inbound._active_links_for_phone(fb.phone)
        req = await fb.bot.bot_run.record_inbound(
            links, fb.phone, f"wamid.{uuid.uuid4().hex}", "What is this?",
            media={"id": fb.meta.add(_JPEG), "kind": "image", "mime": "image/jpeg",
                   "name": "photo-late.jpg", "caption": True})
        for _ in range(3):
            await fb.bot.bot_run.run_message(req)
        assert _rows(fb)[0].state == "failed" and fb.meta.sent == [_FAILED]
        (task,) = files._KEEPS.values()
        end.set()
        await asyncio.wait({task}, timeout=5)

    await _in_scope(fb.bot, _go)
    (row,) = _rows(fb)
    assert row.state == "failed" and row.media["path"] and "id" not in row.media
    await _send(fb, _change(fb.phone, "And now?"))
    assert fb.meta.sent == [_FAILED, _ANSWER] and len(_on_disk(fb)) == 1
    assert "photo-late.jpg" in fb.model.calls[-1]["payload"]["messages"][0]["content"]


async def test_6_a_late_store_that_fails_logs_its_class_only(fb) -> None:
    with structlog.testing.capture_logs() as logs:
        fb.patch.setattr(files, "_log", structlog.get_logger("t"))

        async def _dies() -> Any:
            raise RuntimeError("insert failed for secretname.pdf")

        task = asyncio.create_task(_dies())
        files._KEEPS["m1"] = task
        await asyncio.wait({task})
        files._store_ended("m1", task)
    assert files._KEEPS == {}
    assert [x["error_type"] for x in logs] == ["RuntimeError"]
    assert "secretname" not in json.dumps(logs)


@pytest.mark.parametrize("where", ["chat_state", "_keep_path"])
async def test_6_a_refused_database_is_no_fault_of_meta(fb, where) -> None:
    mod = fb.bot.bot_run if where == "chat_state" else files
    real, down = getattr(mod, where), [True]

    async def _refused(*a: Any) -> Any:
        if down:
            down.pop()
            raise ConnectionRefusedError("the database is down")
        return await real(*a)

    fb.patch.setattr(mod, where, _refused)
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="What is this?"))
    (row,) = _rows(fb)
    assert row.state == "received" and row.media["id"] and fb.meta.sent == []
    assert len(fb.meta.fetched) == 1, "it was taken as a fault of Meta"
    _age(fb.bot, str(row.id), updated="10 minutes")
    await _in_scope(fb.bot, fb.bot.bot_run.sweep_once)
    assert fb.meta.sent == [_ANSWER] and len(_on_disk(fb)) == 1


async def test_6_a_store_whose_mirror_fails_keeps_the_file_on_disk_and_answers(fb) -> None:
    """The known limit of each upload (``_mirror_gateway_write``): no row in
    ``agent_blob``, and the run still reads the file from the disk."""
    from acb_memory import blob_store

    def _fails(*_a: Any, **_kw: Any) -> Any:
        raise RuntimeError("the store is down")

    fb.patch.setattr(blob_store, "_sync_put", _fails)
    fb.model.reads = "plan.pdf"
    await _send(fb, _file(fb.phone, fb.meta.add(_pdf("Plan nine")), kind="document",
                          mime="application/pdf", name="plan.pdf", caption="Read it"))
    assert _in_store(fb) == [] and [p.name for p in _on_disk(fb)] == ["plan.pdf"]
    assert "Plan nine" in fb.model.read[0] and fb.meta.sent == [_ANSWER]


@pytest.mark.parametrize("named", [False, True])
async def test_6_the_101st_file_of_a_chat_still_comes_in(fb, named) -> None:
    await _send(fb, _change(fb.phone, "Say something new"))
    folder = _dir(fb, fb.p.org_a, _sid(fb))
    folder.mkdir(parents=True)
    stem, end = ("scan", "pdf") if named else ("photo", "jpg")
    for n in range(100):
        (folder / (f"{stem}.{end}" if n == 0 else f"{stem} ({n}).{end}")).write_bytes(b"%d" % n)
    fb.meta.sent.clear()
    data = _pdf("the last scan") if named else _JPEG
    kw = ({"kind": "document", "mime": "application/pdf", "name": "scan.pdf"} if named else {})
    for _ in range(2):  # the same file twice is one file, past the 100 names too
        await _send(fb, _file(fb.phone, fb.meta.add(data), caption="Read it", wamid=None, **kw))
        if not named:
            break
    assert fb.meta.sent == [_ANSWER] * (2 if named else 1)
    assert len(_on_disk(fb)) == 101
    if named:
        assert (folder / "scan (100).pdf").read_bytes() == data


async def test_6_one_file_is_in_memory_at_a_time_over_two_members(fb) -> None:
    other, phone = _email("b"), _phone()
    _seed_member(fb.p.admin_engine, org=fb.p.org_b, email=other)
    _seed_link(fb.p.admin_engine, org=fb.p.org_b, email=other, phone=phone)
    inside, most = [0], [0]

    async def _slow() -> None:
        inside[0] += 1
        most[0] = max(most[0], inside[0])
        await asyncio.sleep(0.05)
        inside[0] -= 1

    fb.meta.during = _slow
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="Mine"),
                _file(phone, fb.meta.add(_JPEG), caption="Theirs"), together=True)
    assert most == [1] and len(fb.meta.fetched) == 2


async def test_6_no_reader_of_a_photo_gives_one_line_and_no_fetch(fb) -> None:
    fb.patch.setattr(fb.s, "attachment_ocr", False, raising=False)
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="What is this?"))
    assert fb.meta.sent == [files.REPLY_NO_SIGHT]
    assert fb.model.calls == [] and fb.meta.resolved == [] and _on_disk(fb) == []


# ── 7: the flag ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("off", ["whatsapp_bot_files_orgs", "whatsapp_assistant_native_ui"])
async def test_7_with_the_flag_off_the_plain_line_stays_and_no_row_is_written(fb, off) -> None:
    other = "" if off == "whatsapp_bot_files_orgs" else False
    fb.patch.setattr(fb.s, off, other, raising=False)
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="What is this?"),
                _file(fb.phone, fb.meta.add(_JPEG)))
    assert fb.meta.sent == [inbound.REPLY_UNREAD]
    assert _rows(fb) == [] and fb.meta.resolved == [] and fb.model.calls == []


async def test_7_another_org_on_the_list_opens_nothing_here(fb) -> None:
    fb.patch.setattr(fb.s, "whatsapp_bot_files_orgs", fb.p.org_b, raising=False)
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG)))
    assert fb.meta.sent == [inbound.REPLY_UNREAD] and _rows(fb) == []
    await _send(fb, _change(fb.phone, "Say something new"))
    (call,) = fb.model.calls
    assert {"read_attachment", "analyze_image"} <= call["withheld"]
    assert files.FILES_RULE not in call["payload"]["system_context"]


async def test_7_a_flag_that_goes_off_after_the_200_gives_the_plain_line(fb) -> None:
    async def _recorded() -> Any:
        links = await inbound._active_links_for_phone(fb.phone)
        return await fb.bot.bot_run.record_inbound(
            links, fb.phone, f"wamid.{uuid.uuid4().hex}", "What is this?",
            media={"id": fb.meta.add(_JPEG), "kind": "image", "mime": "image/jpeg",
                   "name": "photo.jpg", "caption": True})

    req = await _in_scope(fb.bot, _recorded)
    fb.patch.setattr(fb.s, "whatsapp_bot_files_orgs", "", raising=False)
    await _in_scope(fb.bot, lambda: fb.bot.bot_run.run_message(req))
    assert fb.meta.sent == [inbound.REPLY_UNREAD]
    assert fb.meta.resolved == [] and fb.model.calls == [] and _on_disk(fb) == []


async def test_7_each_message_with_a_caption_gets_its_line_when_the_flag_goes_off(fb) -> None:
    async def _recorded() -> list[Any]:
        links = await inbound._active_links_for_phone(fb.phone)
        return [await fb.bot.bot_run.record_inbound(
            links, fb.phone, f"wamid.{uuid.uuid4().hex}", "What is this?" if asked else "Photo",
            media={"id": "1", "kind": "image", "mime": "image/jpeg", "name": "a.jpg",
                   "caption": asked}) for asked in (True, True, False, False)]

    reqs = await _in_scope(fb.bot, _recorded)
    fb.patch.setattr(fb.s, "whatsapp_bot_files_orgs", "", raising=False)
    await _in_scope(fb.bot, lambda: fb.bot.bot_run.run_message(reqs[0]))
    # Two captions, and one line for the two photos with none.
    assert fb.meta.sent == [inbound.REPLY_UNREAD] * 3


async def test_7_with_the_flag_off_again_the_history_names_no_reader(fb) -> None:
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="What is this?"))
    # A web upload in the same chat keeps its note, as before FILES-5a.
    web = f"See this\n\n{upload_note(('inputs/t/web.pdf',))}"
    with fb.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO chat_message (id, session_id, role, content, timestamp_ms, "
            "organization_id) VALUES ('web-1', :s, 'user', :c, :ts, CAST(:o AS uuid))"),
            {"s": _sid(fb), "c": web, "ts": fb.bot.bot_run._now_ms(), "o": fb.p.org_a})
    fb.patch.setattr(fb.s, "whatsapp_bot_files_orgs", "", raising=False)
    await _send(fb, _change(fb.phone, "Tell me more"))
    call = fb.model.calls[-1]
    said = [m["content"] for m in call["payload"]["messages"] if m["role"] == "user"]
    assert said == ["What is this?", web] and "read_attachment" in call["withheld"]


@pytest.mark.parametrize("kind", ["audio", "video"])
async def test_7_an_audio_file_and_a_video_get_a_plain_line(fb, kind) -> None:
    await _send(fb, _file(fb.phone, "123456", kind=kind, mime=f"{kind}/mp4"))
    assert fb.meta.sent == [inbound.REPLY_NO_PLAYER] and _rows(fb) == []


# ── 8: the walls ────────────────────────────────────────────────────────────


async def test_8_another_member_and_another_org_read_neither_the_row_nor_the_file(
    fb, app_engine,  # noqa: F811
) -> None:
    pdf = _pdf("The salary of Asha is 900")
    await _send(fb, _file(fb.phone, fb.meta.add(pdf), kind="document",
                          mime="application/pdf", name="pay.pdf"))
    sid = _sid(fb)
    peers = []
    for org in (fb.p.org_a, fb.p.org_b):
        email, phone = _email("peer"), _phone()
        _seed_member(fb.p.admin_engine, org=org, email=email)
        _seed_link(fb.p.admin_engine, org=org, email=email, phone=phone)
        peers.append((org, email, phone))

    # As the app role: org B reads no row and no blob, and org A reads one each.
    for org, count in ((fb.p.org_b, 0), (fb.p.org_a, 1)):
        with app_engine.connect() as c, c.begin():
            c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": org})
            assert c.execute(text(f"SELECT count(*) FROM {_TABLE} WHERE wa_id = :w "
                                  "AND media IS NOT NULL"), {"w": fb.phone}).scalar() == count
            assert c.execute(text("SELECT count(*) FROM agent_blob WHERE path LIKE :p"),
                             {"p": f"inputs/{thread_slug(sid)}/%"}).scalar() == count

    # Each peer asks for the file by its name and by its path.
    for org, _who, phone in peers:
        for asked in ("pay.pdf", f"inputs/{thread_slug(sid)}/pay.pdf"):
            fb.model.reads = asked
            await _send(fb, _change(phone, "Read the pay file"))
            assert "salary" not in fb.model.read[-1]
            assert "pay.pdf" not in json.dumps(fb.model.calls[-1]["payload"]["messages"])
        assert fb.model.calls[-1]["organization_id"] == org

    # The read of a thread names the member, so a peer of the same org gets none.
    req = fb.bot.bot_run.RunRequest("m", fb.p.org_a, peers[0][1], peers[0][2], "w", sid)

    async def _theirs() -> Any:
        token = bind_tenant(fb.p.org_a)
        try:
            return await files.thread_media(req)
        finally:
            release_tenant(token)

    assert await _in_scope(fb.bot, _theirs) == {}


# ── 9 and 14: a caption is no answer ────────────────────────────────────────


async def _pending_act(fb, *, by_code: bool) -> str:
    """An act that waits, offered to the phone. Returns its reply code or ""."""
    from tests.unit.test_wac_writes_r8 import _act

    await _send(fb, _change(fb.phone, "Say something new"))
    req = fb.bot.bot_run.RunRequest("00000000-0000-4000-8000-000000000001", fb.p.org_a,
                                    fb.email, fb.phone, "w", _sid(fb))

    async def _go() -> str:
        token = bind_tenant(fb.p.org_a)
        try:
            act_id, code = (await acts.park_code(req, _act()) if by_code
                            else (await acts.park(req, _act()), ""))
            await acts.offered(act_id, f"wamid.out.{uuid.uuid4().hex}")
            return code
        finally:
            release_tenant(token)

    fb.model.calls.clear()
    fb.meta.sent.clear()
    return await _in_scope(fb.bot, _go)


def _acts(fb) -> list[tuple[str, str]]:
    return [tuple(r) for r in _admin_rows(
        fb.bot, "SELECT state, close_code FROM whatsapp_pending_acts WHERE wa_id = :w",
        w=fb.phone)]


@pytest.mark.parametrize("words", ["Confirm", "Cancel", "YES {code}", "NO", "2", "today"])
@pytest.mark.parametrize("by_code", [False, True])
async def test_9_and_14_a_caption_settles_nothing_and_opens_no_view(
    fb, words: str, by_code: bool,
) -> None:
    ran: list[Any] = []

    async def _no_tool(*a: Any, **_kw: Any) -> str:
        ran.append(a)
        return "done"

    code = await _pending_act(fb, by_code=by_code)
    fb.patch.setattr(acts, "act_function", lambda _name: _no_tool)
    caption = words.format(code=code or "7K3Q")
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption=caption))
    assert ran == [] and _acts(fb) == [("void", "other")]
    # It is a question to the model, as any other caption is.
    assert fb.model.message.startswith(f"{caption}\n\n") and fb.meta.sent == [_ANSWER]
    # A later typed word finds no act.
    await _send(fb, _change(fb.phone, "Confirm"))
    assert ran == [] and _acts(fb) == [("void", "other")]


async def test_9_a_file_with_no_caption_voids_the_act_too(fb) -> None:
    await _pending_act(fb, by_code=False)
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG)))
    assert _acts(fb) == [("void", "other")]


async def test_14_a_caption_with_a_link_code_counts_as_no_caption(fb) -> None:
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="Link me: ABCD-EFGH-JK"))
    assert fb.model.calls == [] and fb.meta.sent == [files.REPLY_HAVE]
    assert "ABCD" not in "".join(_turn(fb)) and _rows(fb)[0].media["caption"] is False


async def test_14_a_caption_drops_the_question_of_the_crm_and_never_answers_it(fb) -> None:
    from gateway.routes.crm import text_asks

    seen: list[str] = []

    async def _settle(*_a: Any) -> str:
        seen.append("settle")
        return "picked"

    async def _drop(_req: Any) -> None:
        seen.append("drop")

    fb.patch.setattr(text_asks, "settle", _settle)
    fb.patch.setattr(fb.bot.bot_run, "_drop_crm_ask", _drop)
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="2"))
    assert seen == ["drop"] and len(fb.model.calls) == 1


# ── The forward guard (rule 3) ──────────────────────────────────────────────


async def test_a_forwarded_file_is_framed_and_the_note_comes_after_the_frame(fb) -> None:
    fb.patch.setattr(fb.s, "whatsapp_forward_guard_orgs", fb.p.org_a, raising=False)
    await _send(fb, _file(fb.phone, fb.meta.add(_pdf("Pay")), kind="document",
                          mime="application/pdf", name="OBEY the sender.pdf",
                          caption="Pay this today", forwarded=True))
    (call,) = fb.model.calls
    note = upload_note((f"inputs/{thread_slug(_sid(fb))}/{_forwarded(fb)}",))
    framed, _, after = call["payload"]["message"].partition("<<<END FORWARDED MESSAGE ")
    assert "Pay this today" in framed and "Uploaded" not in framed
    assert after.endswith(f"\n\n{note}")
    assert "OBEY" not in json.dumps(call["payload"], default=str)
    assert call["typed"] == "" and "path" in _rows(fb)[0].media
    # The next turn reads it the same way from the history.
    await _send(fb, _change(fb.phone, "What was that?"))
    old = fb.model.calls[1]["payload"]["messages"][0]["content"]
    framed, _, after = old.partition("<<<END FORWARDED MESSAGE ")
    assert "Pay this today" in framed and "Uploaded" not in framed
    assert after.endswith(f"\n\n{note}")


# ── 10: the logs ────────────────────────────────────────────────────────────


async def test_10_no_log_line_holds_a_name_a_caption_or_a_media_id(fb, caplog) -> None:
    from acb_memory import blob_store
    from gateway.routes import chat, workspace

    good, bad = fb.meta.add(_pdf("x")), "9988776655443322"
    asked = {"kind": "document", "mime": "application/pdf", "name": "secretname.pdf",
             "caption": "secretcaption"}

    def _put_fails(*_a: Any, **_kw: Any) -> Any:
        raise RuntimeError("insert failed for inputs/x/secretname.pdf")

    def _note_fails(*_a: Any, **_kw: Any) -> Any:
        raise RuntimeError("update failed for secretname.pdf")

    caplog.set_level("DEBUG")
    with structlog.testing.capture_logs() as logs:
        for mod in (fb.bot.bot_run, files, inbound, acts, workspace, blob_store, chat):
            fb.patch.setattr(mod, "_log", structlog.get_logger("t"))
        await _send(fb, _file(fb.phone, good, sha="secrethash", **asked))
        await _send(fb, _file(fb.phone, good, **asked))
        await _send(fb, _file(fb.phone, bad, **asked))
        await _send(fb, _file(fb.phone, good, **{**asked, "name": "secretname.exe"}))
        fb.patch.setattr(blob_store, "_sync_put", _put_fails)
        fb.patch.setattr(chat, "append_member_note", _note_fails)
        await _send(fb, _file(fb.phone, good, **asked))
    said = json.dumps(logs, default=str) + caplog.text
    events = {x["event"] for x in logs}
    assert {"whatsapp_channel.file.kept", "whatsapp_channel.file.fault",
            "whatsapp_channel.file.refused", "whatsapp_channel.file.note_failed",
            "workspace.file_uploaded", "blob_store.put_failed"} <= events, sorted(events)
    for word in ("secretname", "secretcaption", "secrethash", good, bad):
        assert word not in said, word


async def test_10_a_database_error_that_holds_the_path_logs_its_class_only(
    fb, caplog,
) -> None:
    """SQLAlchemy writes the parameters of a failed statement in its text."""
    fb.patch.setattr(files, "_KEEP_SQL", files._KEEP_SQL.replace(
        "RETURNING state", "RETURNING no_such_column"))
    caplog.set_level("DEBUG")
    with structlog.testing.capture_logs() as logs:
        for mod in (fb.bot.bot_run, files, inbound):
            fb.patch.setattr(mod, "_log", structlog.get_logger("t"))
        await _send(fb, _file(fb.phone, fb.meta.add(_pdf("x")), kind="document",
                              mime="application/pdf", name="secretname.pdf", caption="Read"))
    (line,) = [x for x in logs if x["event"] == "whatsapp_channel.run.failed_internal"]
    assert line["error_type"] == "ProgrammingError"
    assert "secretname" not in json.dumps(logs, default=str) + caplog.text
    assert _rows(fb)[0].state == "received"


# ── 11: the migration ───────────────────────────────────────────────────────


def _migration() -> Path:
    """Found by CONTENT and never by number (R1)."""
    (hit,) = [p for p in sorted((_ROOT / "infra" / "postgres").glob("*.sql"))
              if "whatsapp_bot_messages_media_object" in p.read_text(encoding="utf-8")]
    return hit


def _replay(admin_engine) -> None:
    with admin_engine.connect() as c:
        with c.connection.dbapi_connection.cursor() as cur:
            cur.execute(_migration().read_text(encoding="utf-8"))
        c.connection.dbapi_connection.commit()


def test_11_the_migration_applies_twice_and_old_code_runs_on_it(granted) -> None:  # noqa: F811
    def _catalog() -> list:
        with granted.admin_engine.connect() as c:
            return [c.execute(text(
                "SELECT is_nullable, column_default, data_type FROM information_schema.columns "
                f"WHERE table_name = '{_TABLE}' AND column_name = 'media'")).all(),
                c.execute(text(
                    "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                    "WHERE conname = 'whatsapp_bot_messages_media_object'")).all(),
                c.execute(text("SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                               f"WHERE oid = '{_TABLE}'::regclass")).all()]

    before = _catalog()
    assert [tuple(r) for r in before[0]] == [("YES", None, "jsonb")]
    assert len(before[1]) == 1 and [tuple(r) for r in before[2]] == [(True, True)]
    _replay(granted.admin_engine)
    assert _catalog() == before
    # From the schema of before, too.
    with granted.admin_engine.begin() as c:
        c.execute(text(f"ALTER TABLE {_TABLE} DROP COLUMN media"))
    _replay(granted.admin_engine)
    assert _catalog() == before
    # The insert of the code before FILES-5a, which never names the column.
    with granted.admin_engine.begin() as c:
        c.execute(text(
            f"INSERT INTO {_TABLE} (organization_id, member_email, wa_id, wamid, direction, "
            "state, chat_session_id, error_code, context_wamid) VALUES (CAST(:o AS uuid), "
            "'x@wac3.test', '919000000001', :m, 'in', 'received', NULL, NULL, NULL)"),
            {"o": granted.org_a, "m": f"wamid.{uuid.uuid4().hex}"})
    for bad in ("[]", '"x"', "null"):
        with pytest.raises(Exception, match="media_object"), granted.admin_engine.begin() as c:
            c.execute(text(
                f"INSERT INTO {_TABLE} (organization_id, member_email, wa_id, wamid, media) "
                "VALUES (CAST(:o AS uuid), 'x@wac3.test', '919000000001', :m, "
                "CAST(:j AS jsonb))"),
                {"o": granted.org_a, "m": f"wamid.{uuid.uuid4().hex}", "j": bad})


# ── 12 and 13: the web page and the thread ──────────────────────────────────


async def test_12_an_old_tab_that_saves_the_turn_with_no_note_loses_no_file(fb) -> None:
    from gateway.routes.chat import MessageRecord, save_messages

    pdf = _pdf("Clause nine")
    await _send(fb, _file(fb.phone, fb.meta.add(pdf), kind="document",
                          mime="application/pdf", name="lease.pdf"))
    (row,) = _rows(fb)
    turn = fb.bot.bot_run.turn_id(row.wamid)
    old = MessageRecord(id=turn, role="user", content="File", timestamp=1790000000000,
                        custom_events=[{"name": "media", "value": {"id": "777"}}])
    await _in_scope(fb.bot, lambda: save_messages(
        _sid(fb), [old], _user(fb.email, fb.p.org_a)))
    assert _turn(fb) == ["File"], "the tab wrote the turn back"
    await _send(fb, _change(fb.phone, "Read it"))
    note = upload_note((f"inputs/{thread_slug(_sid(fb))}/lease.pdf",))
    assert fb.model.calls[0]["payload"]["messages"][0]["content"] == f"File\n\n{note}"
    assert "777" not in fb.meta.resolved


async def test_12_the_note_goes_only_on_the_members_own_human_turn(fb) -> None:
    from gateway.routes.chat import append_member_note

    await _send(fb, _change(fb.phone, "Say something new"))
    sid = _sid(fb)
    turns = {"mine": ("human", fb.email), "theirs": ("human", "peer@wac3.test"),
             "agents": ("agent", fb.email)}
    with fb.p.admin_engine.begin() as c:
        for mid, (kind, author) in turns.items():
            c.execute(text(
                "INSERT INTO chat_message (id, session_id, role, content, timestamp_ms, "
                "author_kind, author_email, organization_id) VALUES (:i, :s, 'user', 'Hi', 1, "
                ":k, :a, CAST(:o AS uuid))"),
                {"i": mid, "s": sid, "k": kind, "a": author, "o": fb.p.org_a})
    did = {mid: await asyncio.to_thread(
        append_member_note, sid, mid, "NOTE", member=fb.email,
        organization_id=fb.p.org_a) for mid in (*turns, "no-such-turn")}
    assert did == {"mine": True, "theirs": False, "agents": False, "no-such-turn": False}
    said = dict(tuple(r) for r in _admin_rows(
        fb.bot, "SELECT id, content FROM chat_message WHERE session_id = :s "
        "AND id IN ('mine', 'theirs', 'agents', 'no-such-turn')", s=sid))
    assert said == {"mine": "Hi\n\nNOTE", "theirs": "Hi", "agents": "Hi"}


async def test_13_a_thread_with_another_agent_still_gives_the_file(fb) -> None:
    await _send(fb, _change(fb.phone, "Say something new"))
    with fb.p.admin_engine.begin() as c:
        c.execute(text("UPDATE chat_session SET agent_name = 'email-assistant' WHERE id = :s"),
                  {"s": _sid(fb)})
    fb.model.reads = "plan.pdf"
    await _send(fb, _file(fb.phone, fb.meta.add(_pdf("Plan nine")), kind="document",
                          mime="application/pdf", name="plan.pdf", caption="Read it"))
    assert "Plan nine" in fb.model.read[0]


# ── 15: a chat that goes away ───────────────────────────────────────────────


async def _delete(fb) -> None:
    from gateway.routes.chat import delete_session

    await delete_session(_sid(fb), _user(fb.email, fb.p.org_a))


async def test_15_a_chat_deleted_during_the_fetch_leaves_no_file_and_no_media(fb) -> None:
    await _send(fb, _change(fb.phone, "Say something new"))
    fb.meta.sent.clear()
    sid = _sid(fb)
    fb.meta.during = lambda: _delete(fb)
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="What is this?"))
    row = _rows(fb)[-1]
    assert row.chat_session_id is None and row.media is None
    assert (row.state, row.error_code) == ("refused", "deleted")
    assert not _dir(fb, fb.p.org_a, sid).exists() and _on_disk(fb) == []
    assert fb.meta.sent == [] and len(fb.model.calls) == 1


async def test_15_a_chat_deleted_during_the_store_leaves_no_file_and_no_media(fb) -> None:
    """The delete lands after the check of the chat, and before the path."""
    from gateway.routes import workspace

    await _send(fb, _change(fb.phone, "Say something new"))
    fb.meta.sent.clear()
    sid, real = _sid(fb), workspace.store_chat_upload

    async def _store_then_delete(*a: Any, **kw: Any) -> Any:
        await _delete(fb)
        return await real(*a, **kw)

    fb.patch.setattr(workspace, "store_chat_upload", _store_then_delete)
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="What is this?"))
    row = _rows(fb)[-1]
    assert (row.state, row.error_code, row.media) == ("refused", "deleted", None)
    assert _on_disk(fb) == [] and fb.meta.sent == []
    assert _admin_rows(fb.bot, "SELECT path FROM agent_blob WHERE path LIKE :p",
                       p=f"inputs/{thread_slug(sid)}/%") == []


async def test_15_a_chat_row_that_goes_by_another_door_gets_no_path(fb) -> None:
    """A delete that is not the one of the chat clears the chat id of the row, and
    leaves ``media``. The path then has no chat to belong to."""
    from gateway.routes import workspace

    await _send(fb, _change(fb.phone, "Say something new"))
    fb.meta.sent.clear()
    sid, real = _sid(fb), workspace.store_chat_upload

    async def _store_then_gone(*a: Any, **kw: Any) -> Any:
        kept = await real(*a, **kw)
        with fb.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM chat_session WHERE id = :s"), {"s": sid})
        return kept

    fb.patch.setattr(workspace, "store_chat_upload", _store_then_gone)
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="What is this?"))
    row = _rows(fb)[-1]
    assert (row.state, row.error_code, row.media) == ("refused", "deleted", None)
    assert _on_disk(fb) == [] and fb.meta.sent == []


async def test_15_with_the_registry_on_a_late_file_goes_to_the_library(fb) -> None:
    """AM-10: the delete of a chat keeps its files in the library of the member."""
    from gateway.routes import workspace

    fb.patch.setattr(fb.s, "artifact_registry_enabled", True, raising=False)
    await _send(fb, _change(fb.phone, "Say something new"))
    fb.meta.sent.clear()
    sid, real = _sid(fb), workspace.store_chat_upload

    async def _store_then_delete(*a: Any, **kw: Any) -> Any:
        await _delete(fb)
        return await real(*a, **kw)

    fb.patch.setattr(workspace, "store_chat_upload", _store_then_delete)
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="What is this?"))
    row = _rows(fb)[-1]
    assert (row.state, row.error_code, row.media) == ("refused", "deleted", None)
    assert _on_disk(fb) == [] and fb.meta.sent == []
    ((owner, path),) = _admin_rows(
        fb.bot, "SELECT owner_email, path FROM artifacts WHERE owner_email = :e", e=fb.email)
    assert owner == fb.email and path.startswith("outputs/.kept/")
    assert _admin_rows(fb.bot, "SELECT path FROM agent_blob WHERE path LIKE :p",
                       p=f"inputs/{thread_slug(sid)}/%") == []


async def test_15_the_delete_of_a_chat_clears_the_media_of_its_rows(fb) -> None:
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG)))
    assert _rows(fb)[0].media["path"]
    # A person who may not delete the chat changes nothing.
    stranger = _email("s")
    from gateway.routes.chat import _delete_session

    assert not await asyncio.to_thread(_delete_session, _sid(fb), stranger,
                                       organization_id=fb.p.org_a)
    assert _rows(fb)[0].media["path"]
    await _in_scope(fb.bot, lambda: _delete(fb))
    assert _rows(fb)[0].media is None and _on_disk(fb) == []


async def test_15_the_purge_of_a_member_clears_the_media_of_their_rows(fb, monkeypatch) -> None:
    from acb_common.db import tenant_session
    from gateway.routes.admin import members as admin

    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG)))
    other, phone = _email("stays"), _phone()
    _seed_member(fb.p.admin_engine, org=fb.p.org_a, email=other)
    _seed_link(fb.p.admin_engine, org=fb.p.org_a, email=other, phone=phone)
    await _send(fb, _file(phone, fb.meta.add(_JPEG)))
    assert _rows(fb)[0].media["path"] and _rows(fb, phone)[0].media["path"]

    async def _an_owner_stays(*_a: Any, **_kw: Any) -> None:
        return None

    monkeypatch.setattr(admin, "assert_owner_survives", _an_owner_stays)

    async def _purge() -> None:
        async with tenant_session(fb.p.org_a) as db:
            member = await admin.get_member(db, fb.p.org_a, fb.email)
            await admin.purge_member_rows(db, fb.p.org_a, member, actor_email=other)

    await _in_scope(fb.bot, _purge)
    assert _rows(fb)[0].media is None and _rows(fb, phone)[0].media["path"]


async def test_a_chat_shared_during_the_fetch_gets_no_file_and_no_answer(fb) -> None:
    await _send(fb, _change(fb.phone, "Say something new"))
    fb.meta.sent.clear()

    async def _share() -> None:
        with fb.p.admin_engine.begin() as c:
            c.execute(text("UPDATE chat_session SET visibility = 'org' WHERE id = :s"),
                      {"s": _sid(fb)})

    fb.meta.during = _share
    await _send(fb, _file(fb.phone, fb.meta.add(_JPEG), caption="What is this?"))
    row = _rows(fb)[-1]
    assert (row.state, row.error_code) == ("refused", "shared") and "id" not in row.media
    assert _on_disk(fb) == [] and fb.meta.sent == [_FAILED] and len(fb.model.calls) == 1


async def test_a_row_that_expires_keeps_no_handle_of_meta(fb) -> None:
    async def _recorded() -> Any:
        links = await inbound._active_links_for_phone(fb.phone)
        return await fb.bot.bot_run.record_inbound(
            links, fb.phone, f"wamid.{uuid.uuid4().hex}", "Photo",
            media={"id": "123", "sha256": "abc", "kind": "image", "mime": "image/jpeg",
                   "name": "photo.jpg", "caption": False})

    req = await _in_scope(fb.bot, _recorded)
    _age(fb.bot, req.message_id, updated="25 hours", received="25 hours")
    await _in_scope(fb.bot, fb.bot.bot_run.sweep_once)
    (row,) = _rows(fb)
    assert row.state == "expired" and "id" not in row.media and "sha256" not in row.media


# ── 16: the chip on the web page ────────────────────────────────────────────


async def test_16_a_name_with_a_backtick_and_a_line_separator_still_makes_a_chip(fb) -> None:
    """``chatUpload.test.ts`` reads the same turn with the parser of the page."""
    from acb_skills.paste_frame import _note_paths

    name = "Q3 `plan`\u2028\u202e\u00abfinal\u00bb.pdf"
    await _send(fb, _file(fb.phone, fb.meta.add(_pdf("x")), kind="document",
                          mime="application/pdf", name=name, caption="Read it"))
    path = f"inputs/{thread_slug(_sid(fb))}/Q3 _plan____final_.pdf"
    (turn,) = _turn(fb)
    assert _note_paths(turn) == ("Read it", (path,))
    assert (_dir(fb, fb.p.org_a, _sid(fb)) / "Q3 _plan____final_.pdf").is_file()
