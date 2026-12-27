"""MT-1g-1 — the object store seam (D108).

Spec: ``project-docs/specs/saas_multitenancy.md`` MT-1g. Seam:
``packages/acb_common/acb_common/object_store.py``.

Two halves.

**Hermetic** (no store). The key rules, the tenant check that IS the store's
isolation, the flag, the refusal of a project-wide key on a Supabase
endpoint, the JWT cache, the caps, and the fence that no other module talks
to S3.

**Round trip** (a real S3 server). Set ``OBJECT_STORE_TEST_ENDPOINT``, for
example to a local MinIO or ``moto_server`` at ``http://127.0.0.1:19000``.
Without it the class skips, as the R8 suites skip without a database. It
proves put, get, head, a ranged stream, a large file in parts, the get cap,
a missing key and delete against the real protocol.
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import io
import json
import os
import re
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings
from acb_common import object_store as store
from acb_common.db import TenantUnbound, bind_tenant, release_tenant

_REPO = Path(__file__).resolve().parents[2]
_SEAM = _REPO / "packages" / "acb_common" / "acb_common" / "object_store.py"

ORG_A = "5150aaaa-0000-4000-8000-0000000000a1"
ORG_B = "5150bbbb-0000-4000-8000-0000000000b2"


@pytest.fixture
def cfg(monkeypatch: pytest.MonkeyPatch):
    """Store settings for a plain-key endpoint, and a fresh credential cache."""
    s = get_settings()
    for name, value in {
        "object_store_enabled": True,
        "object_store_endpoint": os.environ.get("OBJECT_STORE_TEST_ENDPOINT", "http://127.0.0.1:1"),
        "object_store_region": "us-east-1",
        "object_store_bucket": "metorite-files-test",
        "object_store_access_key_id": "testaccess",
        "object_store_secret_access_key": "testsecret",
        "object_store_supabase_url": "",
        "object_store_auth_email": "",
        "object_store_auth_password": "",
        "object_store_max_object_mb": 512,
    }.items():
        monkeypatch.setattr(s, name, value)
    monkeypatch.setattr(store, "_CREDS", store._Credentials())
    return s


@pytest.fixture
def org_a():
    token = bind_tenant(ORG_A)
    try:
        yield ORG_A
    finally:
        release_tenant(token)


# ── Keys and the tenant check ───────────────────────────────────────────────


def test_a_new_key_carries_the_bound_tenant_and_a_random_id(org_a) -> None:
    key = store.new_key("tasks", suffix=".pdf")
    assert re.fullmatch(rf"{ORG_A}/tasks/[0-9a-f]{{32}}\.pdf", key)
    assert store.new_key("tasks") != store.new_key("tasks")
    # A bound tenant wins, and an explicit organization that differs is refused.
    with pytest.raises(store.ObjectKeyRefused, match="differs"):
        store.new_key("notes", organization_id=ORG_B)
    assert store.new_key("notes", organization_id=ORG_A).startswith(f"{ORG_A}/notes/")


def test_a_job_with_no_bound_tenant_names_its_organization() -> None:
    assert store.new_key("notes", organization_id=ORG_B).startswith(f"{ORG_B}/notes/")
    theirs = f"{ORG_B}/notes/{uuid.uuid4().hex}"
    assert store.check_key(theirs, organization_id=ORG_B) == theirs
    with pytest.raises(store.ObjectKeyRefused, match="another organization"):
        store.check_key(theirs, organization_id=ORG_A)


def test_a_key_needs_a_tenant() -> None:
    with pytest.raises(TenantUnbound):
        store.new_key("tasks")
    with pytest.raises(TenantUnbound):
        store.check_key(f"{ORG_A}/tasks/{uuid.uuid4().hex}")


@pytest.mark.parametrize("app", ["", "T", "Tasks", "tasks/x", "../x", "a" * 40, "1tasks", "tasks\n"])
def test_a_bad_app_slug_is_refused(org_a, app: str) -> None:
    with pytest.raises(store.ObjectKeyRefused):
        store.new_key(app)


@pytest.mark.parametrize("suffix", ["pdf", ".PDF", "./x", ".a/b", "." + "x" * 13, ".pdf\n"])
def test_a_bad_suffix_is_refused(org_a, suffix: str) -> None:
    with pytest.raises(store.ObjectKeyRefused):
        store.new_key("tasks", suffix=suffix)


def test_a_key_of_another_organization_is_refused(org_a) -> None:
    mine = store.new_key("tasks")
    assert store.check_key(mine) == mine
    theirs = f"{ORG_B}/tasks/{uuid.uuid4().hex}"
    with pytest.raises(store.ObjectKeyRefused, match="another organization"):
        store.check_key(theirs)
    # A caller cannot widen the bound tenant by naming the key's organization.
    with pytest.raises(store.ObjectKeyRefused, match="differs"):
        store.check_key(theirs, organization_id=ORG_B)
    with pytest.raises(store.ObjectKeyRefused, match="differs"):
        store.check_key(mine, organization_id=ORG_B)


@pytest.mark.parametrize(
    "key",
    [
        "",
        f"{ORG_A}/tasks",
        f"{ORG_A}/tasks/../{ORG_B}/tasks/" + "a" * 32,
        f"{ORG_A}/tasks/" + "a" * 31,
        f"{ORG_A}/tasks/" + "A" * 32,
        f"{ORG_A}/tasks/" + "a" * 32 + "/x",
        f"/{ORG_A}/tasks/" + "a" * 32,
        f"{ORG_A.upper()}/tasks/" + "a" * 32,
        f"{ORG_A}/tasks/" + "a" * 32 + ".PDF",
        f"{ORG_A}/tasks/" + "a" * 32 + "\n",
        f"{ORG_A}/tasks\n/" + "a" * 32,
    ],
)
def test_a_malformed_key_is_refused(org_a, key: str) -> None:
    with pytest.raises(store.ObjectKeyRefused):
        store.check_key(key)


async def test_a_put_keeps_the_key_of_its_caller(cfg, org_a, monkeypatch) -> None:
    """A caller that must delete after a failed put makes the key first. The
    key then gets the same check as each other key."""
    puts: list[str] = []

    def put(key: str, data: bytes, content_type: str) -> store.StoredObject:
        puts.append(key)
        return store.StoredObject(key, len(data), content_type, "")

    monkeypatch.setattr(store, "_sync_put_bytes", put)
    mine = store.new_key("tasks")
    assert (await store.put_bytes("tasks", b"x", key=mine)).key == mine and puts == [mine]
    other_org = store.new_key("tasks").replace(ORG_A, ORG_B)
    for bad in (other_org, store.new_key("notes"), "x", ""):
        with pytest.raises(store.ObjectKeyRefused):
            await store.put_bytes("tasks", b"x", key=bad)
    assert puts == [mine]


async def test_every_read_checks_the_tenant_before_any_call(cfg, org_a, monkeypatch) -> None:
    """A foreign key fails before the store is asked, so nothing leaks."""
    called: list[str] = []
    monkeypatch.setattr(store._CREDS, "client", lambda: called.append("client"))
    theirs = f"{ORG_B}/tasks/{uuid.uuid4().hex}"
    with pytest.raises(store.ObjectKeyRefused):
        await store.get_bytes(theirs)
    with pytest.raises(store.ObjectKeyRefused):
        await store.head(theirs)
    with pytest.raises(store.ObjectKeyRefused):
        await store.delete(theirs)
    with pytest.raises(store.ObjectKeyRefused):
        await store.iter_chunks(theirs)  # refused at the call, before any status
    assert called == []


class _Body:
    """A stand-in for the open body of the store: it reads and counts closes."""

    def __init__(self, data: bytes = b"abcdef", fail: bool = False) -> None:
        self._data, self._fail, self.closes = io.BytesIO(data), fail, 0

    def read(self, n: int) -> bytes:
        if self._fail:
            raise OSError("the store hung up")
        return self._data.read(n)

    def close(self) -> None:
        self.closes += 1


@pytest.fixture
def opened(cfg, org_a, monkeypatch) -> list[_Body]:
    """Each body that ``iter_chunks`` opens, with no store."""
    bodies: list[_Body] = []

    def _open(key: str, byte_range: Any) -> _Body:
        bodies.append(_Body(fail=getattr(_open, "fail", False)))
        return bodies[-1]

    monkeypatch.setattr(store, "_sync_open", _open)
    return bodies


async def test_the_chunks_close_the_body_when_closed_before_the_first_read(opened) -> None:
    """STU-FILE slice 4 review. An async generator that never starts never runs
    its ``finally``, so an answer dropped before its first chunk left the body
    of the store open. ``Chunks.aclose`` closes it before any read, once.
    Mutation: make ``iter_chunks`` return an async generator again, and this
    goes red."""
    chunks = await store.iter_chunks(store.new_key("studio-files"))
    assert isinstance(chunks, store.Chunks) and opened[0].closes == 0
    await chunks.aclose()
    await chunks.aclose()
    assert opened[0].closes == 1 and chunks.closed
    assert [c async for c in chunks] == []


async def test_the_chunks_close_the_body_at_the_end_and_at_a_fault(opened) -> None:
    chunks = await store.iter_chunks(store.new_key("studio-files"), chunk_size=4)
    assert [c async for c in chunks] == [b"abcd", b"ef"]
    assert opened[0].closes == 1
    _open = store._sync_open
    _open.fail = True  # type: ignore[attr-defined]
    broken = await store.iter_chunks(store.new_key("studio-files"))
    with pytest.raises(OSError):
        await broken.__anext__()
    assert opened[1].closes == 1 and broken.closed


async def test_a_close_that_raises_is_logged_once_and_never_fails_the_stream(
        opened, monkeypatch) -> None:
    """A fault of the close at the end of a stream is logged and not raised, so
    the iteration ends normally. The body closes once: no second close comes
    from ``aclose`` or from the finalizer. Mutation: let the fault raise, or
    close again on it, and this goes red."""
    import gc

    logged: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(store._log, "warning", lambda event, **kw: logged.append((event, kw)))
    chunks = await store.iter_chunks(store.new_key("studio-files"), chunk_size=4)

    def _fail_close() -> None:
        opened[0].closes += 1
        raise OSError("the socket is gone")

    opened[0].close = _fail_close  # type: ignore[method-assign]
    assert [c async for c in chunks] == [b"abcd", b"ef"]
    await chunks.aclose()
    del chunks
    gc.collect()
    assert opened[0].closes == 1
    assert logged == [("object_store.close_failed", {"code": "OSError"})]


async def test_a_cancel_during_a_slow_read_never_stops_the_event_loop(opened) -> None:
    """The review of PR 4219. A close waits for the lock that a read in flight
    holds. A client that leaves cancels the read, and the close must not run
    on the event loop, because the gateway has one worker and each org would
    wait. Mutation: call the close, or the finalizer, in ``aclose`` on a
    cancel, and this goes red."""
    import threading
    import time

    lock, reading, go_on = threading.Lock(), threading.Event(), threading.Event()
    chunks = await store.iter_chunks(store.new_key("studio-files"))
    body = opened[0]
    on_loop = threading.get_ident()
    closed_by: list[int] = []

    def _read(n: int) -> bytes:
        with lock:
            reading.set()
            go_on.wait(5)
        return b""

    def _close() -> None:
        with lock:
            closed_by.append(threading.get_ident())

    body.read, body.close = _read, _close  # type: ignore[method-assign]
    task = asyncio.create_task(chunks.__anext__())
    while not reading.is_set():
        await asyncio.sleep(0.01)
    # A cancel, and a second one, as anyio repeats it.
    began = time.monotonic()
    task.cancel()
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert time.monotonic() - began < 1.0
    assert chunks.closed and closed_by == []
    assert chunks.closing is not None and not chunks.closing.done()
    go_on.set()
    await asyncio.wait_for(chunks.closing, timeout=5)
    assert len(closed_by) == 1 and closed_by[0] != on_loop


class _Stall:
    """A store that does not answer: each call waits until :meth:`free`."""

    def __init__(self) -> None:
        import threading

        self._go_on, self._lock, self.started = threading.Event(), threading.Lock(), 0

    def __call__(self, *_args: Any) -> Any:
        with self._lock:
            self.started += 1
        self._go_on.wait(10)
        return b""

    def free(self) -> None:
        self._go_on.set()


def _no_answer(kind: str) -> Exception:
    """What botocore raises when a store stops. The first three hold a
    ``response`` of None, and the text can hold the URL with the key."""
    from botocore import exceptions as boto

    url = f"https://store.example/{ORG_A}/studio-files/the-key"
    return {"timeout": lambda: boto.ReadTimeoutError(endpoint_url=url),
            "broken": lambda: boto.ResponseStreamingError(error=url),
            "closed": lambda: boto.ConnectionClosedError(endpoint_url=url),
            "refused": lambda: boto.EndpointConnectionError(endpoint_url=url, error=url)}[kind]()


@pytest.mark.parametrize("kind", ["timeout", "broken", "closed", "refused"])
@pytest.mark.parametrize("op", ["get", "body", "put", "head", "delete", "open"])
async def test_a_store_that_stops_is_a_store_error_with_no_key(
        cfg, org_a, monkeypatch, op, kind) -> None:
    """FILES-2 (task 6748). Mutation: read ``exc.response`` with no test for
    None. Each case but ``refused`` is then an AttributeError, and its
    traceback can hold the key."""
    import traceback

    def stops(*_a: Any, **_kw: Any) -> Any:
        raise _no_answer(kind)

    body = {"ContentLength": 3, "Body": SimpleNamespace(read=stops, close=lambda: None)}
    client = SimpleNamespace(
        get_object=(lambda **_kw: body) if op == "body" else stops,
        put_object=stops, head_object=stops, delete_object=stops)
    monkeypatch.setattr(store, "_CREDS", SimpleNamespace(client=lambda: client))
    key = f"{ORG_A}/studio-files/{uuid.uuid4().hex}"
    calls = {"put": lambda: store.put_bytes("studio-files", b"x"), "head": lambda: store.head(key),
             "delete": lambda: store.delete(key), "open": lambda: store.iter_chunks(key)}
    with pytest.raises(store.ObjectStoreError) as got:
        await calls.get(op, lambda: store.get_bytes(key))()
    assert type(got.value) is store.ObjectStoreError
    assert "the-key" not in "".join(traceback.format_exception(got.value))


def _stalled_call(op: str, stall: _Stall, monkeypatch) -> Any:
    """One coroutine of the seam that waits for a store that stalls."""
    key = f"{ORG_A}/studio-files/{uuid.uuid4().hex}"
    body = _Body()
    body.read = stall  # type: ignore[method-assign]
    if op == "close":
        body.close = stall  # type: ignore[method-assign]
    chunks = store.Chunks(body, 4)
    for name in ("open", "put_bytes", "get", "head", "delete"):
        monkeypatch.setattr(store, f"_sync_{name}", stall)
    return {"open": lambda: store.iter_chunks(key), "read": chunks.__anext__,
            "close": chunks.aclose, "put": lambda: store.put_bytes("studio-files", b"x"),
            "get": lambda: store.get_bytes(key), "head": lambda: store.head(key),
            "delete": lambda: store.delete(key)}[op]()


@pytest.mark.parametrize("op", ["open", "read", "close", "put", "get", "head", "delete"])
async def test_a_stalled_store_never_holds_the_default_thread_pool(
        cfg, org_a, monkeypatch, op) -> None:
    """STU-FILE slice 2, from the review of PR 4219. A store that does not
    answer holds a thread for up to 60 s. In the default pool of asyncio (6
    threads on the production box), a few such calls stop each other
    ``to_thread`` call of the gateway. The default pool of this test holds 2
    threads, and 3 calls stall. Mutation: run the calls of the seam in the
    default pool again, and each case goes red."""
    from concurrent.futures import ThreadPoolExecutor

    default = ThreadPoolExecutor(max_workers=2)
    asyncio.get_running_loop().set_default_executor(default)
    stall = _Stall()
    calls = [asyncio.ensure_future(_stalled_call(op, stall, monkeypatch)) for _ in range(3)]
    try:
        while stall.started < 2:
            await asyncio.sleep(0.01)
        assert await asyncio.wait_for(asyncio.to_thread(len, "abc"), timeout=2) == 3
        # The clients leave. Each close of a stream waits in a thread too.
        for call in calls:
            call.cancel()
        await asyncio.sleep(0)
        assert await asyncio.wait_for(asyncio.to_thread(len, "abcd"), timeout=2) == 4
    finally:
        stall.free()
        await asyncio.gather(*calls, return_exceptions=True)
        default.shutdown(wait=False)


def test_the_seam_uses_its_own_thread_pool_only() -> None:
    """Each thread of the seam comes from ``_POOL``, and that pool is bounded.
    Mutation: one ``asyncio.to_thread`` in the seam, or ``run_in_executor``
    with None, and this goes red."""
    import ast

    tree = ast.parse(_SEAM.read_text(encoding="utf-8"))
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute)]
    assert [n for n in calls if n.func.attr == "to_thread"] == []
    pools = [ast.unparse(n.args[0]) for n in calls if n.func.attr == "run_in_executor"]
    assert pools == ["_POOL"]
    assert store._POOL._max_workers == store.POOL_THREADS == 12


async def test_a_call_of_the_seam_keeps_the_context_of_its_caller(cfg, org_a, monkeypatch) -> None:
    """``run_in_executor`` copies no context, and ``asyncio.to_thread`` did. So
    a log line of a store fault keeps the ids that the request bound."""
    import contextvars

    mark: contextvars.ContextVar[str] = contextvars.ContextVar("mark", default="")
    mark.set("request 7")
    monkeypatch.setattr(store, "_sync_head", lambda key: mark.get())
    assert await store.head(store.new_key("studio-files")) == "request 7"


async def test_the_chunks_close_the_body_when_dropped_unread(opened) -> None:
    import gc

    chunks = await store.iter_chunks(store.new_key("studio-files"))
    del chunks
    gc.collect()
    assert opened[0].closes == 1


# ── The list of the keys (STU-FILE slice 5) ────────────────────────────────


class _Lister:
    """A client whose ``list_objects_v2`` serves *pages* in order. A page is a
    list of ``(key, time)``, or an exception. It keeps each call."""

    def __init__(self, *pages: Any) -> None:
        self.pages, self.calls = list(pages), []

    def list_objects_v2(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(kwargs)
        page = self.pages[len(self.calls) - 1]
        if isinstance(page, Exception):
            raise page
        more = len(self.calls) < len(self.pages)
        return {"Contents": [{"Key": k, "LastModified": t} for k, t in page],
                "IsTruncated": more, **({"NextContinuationToken": f"t{len(self.calls)}"}
                                        if more else {})}


def _listed(monkeypatch, *pages: Any) -> _Lister:
    lister = _Lister(*pages)
    monkeypatch.setattr(store._CREDS, "client", lambda: lister)
    return lister


def _file_key(org: str = ORG_A, app: str = "studio-files") -> str:
    return f"{org}/{app}/{uuid.uuid4().hex}"


async def test_the_list_prefix_comes_from_the_tenant_and_never_from_the_caller(
        cfg, org_a, monkeypatch) -> None:
    """STU-FILE Q9. A caller gives a slug, and no text of it can leave the
    prefix of its own organization. Mutation: build the prefix from
    *organization_id* alone, and the bound tenant case goes red."""
    lister = _listed(monkeypatch, [])
    assert await store.list_keys("studio-files") == []
    assert [c["Prefix"] for c in lister.calls] == [f"{ORG_A}/studio-files/"]
    for slug in ("", "../" + ORG_B, f"x/../../{ORG_B}/tasks", "studio-files/", "Studio", "a b"):
        with pytest.raises(store.ObjectKeyRefused):
            await store.list_keys(slug)
    # A bound tenant wins, and another organization is refused.
    with pytest.raises(store.ObjectKeyRefused, match="differs"):
        await store.list_keys("studio-files", organization_id=ORG_B)
    assert len(lister.calls) == 1


async def test_a_job_lists_the_organization_that_it_names(cfg, monkeypatch) -> None:
    lister = _listed(monkeypatch, [])
    assert await store.list_keys("studio-files", organization_id=ORG_B) == []
    assert lister.calls[0]["Prefix"] == f"{ORG_B}/studio-files/"
    with pytest.raises(TenantUnbound):
        await store.list_keys("studio-files")
    with pytest.raises(store.ObjectKeyRefused):
        await store.list_keys("studio-files", organization_id=f"{ORG_B}/../{ORG_A}")
    assert len(lister.calls) == 1


async def test_the_list_drops_a_key_of_another_org_app_or_shape(cfg, org_a, monkeypatch) -> None:
    """The store answers what it likes. The seam gives the caller only a key
    that ``check_key`` of this tenant takes. Mutation: drop the check of the
    org, and the key of org B reaches the sweep."""
    from datetime import UTC, datetime

    when = datetime(2026, 12, 1, tzinfo=UTC)
    mine = _file_key()
    _listed(monkeypatch, [(mine, when), (_file_key(ORG_B), when), (_file_key(app="tasks"), when),
                          (f"{ORG_A}/studio-files/", when), (mine + "/x", when), ("", when)])
    assert await store.list_keys("studio-files") == [store.ListedKey(mine, when)]


async def test_the_list_reads_each_page(cfg, org_a, monkeypatch) -> None:
    from datetime import UTC, datetime

    when = datetime(2026, 12, 1, tzinfo=UTC)
    keys = [_file_key() for _ in range(3)]
    lister = _listed(monkeypatch, [(keys[0], when)], [(keys[1], when)], [(keys[2], when)])
    assert [k.key for k in await store.list_keys("studio-files")] == keys
    assert [c.get("ContinuationToken") for c in lister.calls] == [None, "t1", "t2"]


async def test_a_list_that_stops_in_the_middle_is_a_failed_list(cfg, org_a, monkeypatch) -> None:
    """STU-FILE Q9. A caller that deletes each key that it does not know must
    never take a part of a list for the whole list. Mutation: answer the pages
    so far on a fault, and this goes red."""
    from datetime import UTC, datetime

    when = datetime(2026, 12, 1, tzinfo=UTC)
    _listed(monkeypatch, [(_file_key(), when)], OSError("the store hung up"))
    with pytest.raises(store.ObjectStoreError, match="refused list"):
        await store.list_keys("studio-files")

    class _NoToken:
        def list_objects_v2(self, **kwargs: Any) -> dict[str, Any]:
            return {"Contents": [], "IsTruncated": True}

    monkeypatch.setattr(store._CREDS, "client", lambda: _NoToken())
    with pytest.raises(store.ObjectStoreError, match="before its end"):
        await store.list_keys("studio-files")
    _listed(monkeypatch, [(_file_key(), None)])
    with pytest.raises(store.ObjectStoreError, match="no time"):
        await store.list_keys("studio-files")


async def test_a_list_asks_the_stop_before_each_page(cfg, org_a, monkeypatch) -> None:
    """The process stops while a long list runs. The list ends at the next page,
    and it never answers the pages so far. Mutation: drop the check, and the
    list reads all three pages."""
    from datetime import UTC, datetime

    when = datetime(2026, 12, 1, tzinfo=UTC)
    lister = _listed(monkeypatch, *([(_file_key(), when)] for _ in range(3)))
    with pytest.raises(store.ObjectListStopped):
        await store.list_keys("studio-files", stop=lambda: len(lister.calls) == 2)
    assert len(lister.calls) == 2
    assert issubclass(store.ObjectListStopped, store.ObjectStoreError)


async def test_a_list_with_the_flag_off_is_refused(cfg, org_a, monkeypatch) -> None:
    monkeypatch.setattr(cfg, "object_store_enabled", False)
    with pytest.raises(store.ObjectStoreDisabled):
        await store.list_keys("studio-files")


# ── The flag and the sign-in rules ─────────────────────────────────────────


async def test_every_call_is_refused_with_the_flag_off(cfg, org_a, monkeypatch) -> None:
    monkeypatch.setattr(cfg, "object_store_enabled", False)
    assert store.enabled() is False
    key = store.new_key("tasks")
    with pytest.raises(store.ObjectStoreDisabled):
        await store.put_bytes("tasks", b"x")
    with pytest.raises(store.ObjectStoreDisabled):
        await store.get_bytes(key)
    with pytest.raises(store.ObjectStoreDisabled):
        await store.head(key)
    with pytest.raises(store.ObjectStoreDisabled):
        await store.delete(key)
    with pytest.raises(store.ObjectStoreDisabled):
        await store.iter_chunks(key)
    with pytest.raises(store.ObjectStoreDisabled):
        await store.put_file("tasks", Path(__file__))


def test_the_store_is_off_without_an_endpoint_or_a_bucket(cfg, monkeypatch) -> None:
    assert store.enabled() is True
    monkeypatch.setattr(cfg, "object_store_bucket", "")
    assert store.enabled() is False
    monkeypatch.setattr(cfg, "object_store_bucket", "b")
    monkeypatch.setattr(cfg, "object_store_endpoint", "")
    assert store.enabled() is False


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://abcd.storage.supabase.co/storage/v1/s3",
        "https://ABCD.STORAGE.SUPABASE.CO/storage/v1/s3",
        "https://abcd.storage.supabase.co./storage/v1/s3",
        "https://abcd.supabase.in/storage/v1/s3",
    ],
)
def test_a_supabase_endpoint_refuses_a_plain_key_pair(cfg, monkeypatch, endpoint: str) -> None:
    """D108 part 3: a Supabase S3 key opens every bucket, the backups too."""
    monkeypatch.setattr(cfg, "object_store_endpoint", endpoint)
    with pytest.raises(store.ObjectStoreDisabled, match="files user"):
        store._CREDS.client()


def test_a_supabase_url_without_the_files_user_refuses_a_key_pair(cfg, monkeypatch) -> None:
    """A custom domain hides the Supabase host, so the URL setting decides too."""
    monkeypatch.setattr(cfg, "object_store_endpoint", "https://files.example.com/s3")
    monkeypatch.setattr(cfg, "object_store_supabase_url", "https://abcd.supabase.co")
    with pytest.raises(store.ObjectStoreDisabled, match="files user"):
        store._CREDS.client()


class _FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _supabase(cfg, monkeypatch, *, expires_in: int = 3600):
    monkeypatch.setattr(cfg, "object_store_endpoint", "https://abcd.storage.supabase.co/storage/v1/s3")
    monkeypatch.setattr(cfg, "object_store_supabase_url", "https://abcd.supabase.co")
    monkeypatch.setattr(cfg, "object_store_auth_email", "files@metorite.test")
    monkeypatch.setattr(cfg, "object_store_auth_password", "p@ss-not-in-any-log")
    monkeypatch.setattr(cfg, "object_store_access_key_id", "abcd")
    monkeypatch.setattr(cfg, "object_store_secret_access_key", "anon-key")
    calls: list[dict] = []

    def fake_urlopen(req, timeout=0):
        calls.append({"url": req.full_url, "apikey": req.get_header("Apikey"), "body": json.loads(req.data)})
        return _FakeResp(json.dumps({"access_token": f"jwt-{len(calls)}", "expires_in": expires_in}).encode())

    monkeypatch.setattr(store.urllib.request, "urlopen", fake_urlopen)
    return calls


def test_the_files_user_signs_in_once_and_the_jwt_is_the_session_token(cfg, monkeypatch) -> None:
    calls = _supabase(cfg, monkeypatch)
    client = store._CREDS.client()
    assert store._CREDS.client() is client, "a cached JWT reuses the client"
    assert len(calls) == 1
    assert calls[0]["url"] == "https://abcd.supabase.co/auth/v1/token?grant_type=password"
    assert calls[0]["apikey"] == "anon-key"
    assert calls[0]["body"] == {"email": "files@metorite.test", "password": "p@ss-not-in-any-log"}
    creds = client._request_signer._credentials.get_frozen_credentials()
    assert creds.token == "jwt-1" and creds.access_key == "abcd"


def test_the_jwt_is_renewed_before_it_expires(cfg, monkeypatch) -> None:
    calls = _supabase(cfg, monkeypatch, expires_in=3600)
    first = store._CREDS.client()
    store._CREDS._token_until = 0.0  # the margin has passed
    second = store._CREDS.client()
    assert len(calls) == 2 and second is not first
    assert second._request_signer._credentials.get_frozen_credentials().token == "jwt-2"


@pytest.mark.parametrize(("ttl", "kept"), [(3600, 2700), (600, 300), (60, 30)])
def test_a_jwt_is_kept_for_at_most_its_life_less_the_margin(cfg, monkeypatch, ttl: int, kept: int) -> None:
    """A long part upload must not outlive its token (review, 2026-10-20)."""
    _supabase(cfg, monkeypatch, expires_in=ttl)
    clock = [1000.0]
    monkeypatch.setattr(store.time, "monotonic", lambda: clock[0])
    store._CREDS.client()
    assert store._CREDS._token_until == pytest.approx(1000.0 + kept)


def test_a_failed_sign_in_names_no_secret(cfg, monkeypatch) -> None:
    _supabase(cfg, monkeypatch)

    def boom(req, timeout=0):
        raise OSError(f"refused {req.full_url} p@ss-not-in-any-log")

    monkeypatch.setattr(store.urllib.request, "urlopen", boom)
    with pytest.raises(store.ObjectStoreError) as err:
        store._CREDS.client()
    assert "p@ss" not in str(err.value) and "OSError" in str(err.value)


async def test_a_put_over_the_cap_is_refused(cfg, org_a, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(cfg, "object_store_max_object_mb", 1)
    with pytest.raises(store.ObjectTooLarge):
        await store.put_bytes("tasks", b"x" * (1024 * 1024 + 1))
    with pytest.raises(store.ObjectTooLarge):
        await store.put_bytes("tasks", b"x" * 11, max_bytes=10)
    big = tmp_path / "big.bin"
    big.write_bytes(b"x" * (1024 * 1024 + 1))
    with pytest.raises(store.ObjectTooLarge):
        await store.put_file("tasks", big)
    link = tmp_path / "link.bin"
    link.symlink_to(big)
    with pytest.raises(store.ObjectStoreError, match="regular file"):
        await store.put_file("tasks", link)


# ── The fence: one seam ─────────────────────────────────────────────────────

_S3_MODULES = {"boto3", "botocore", "aioboto3", "aiobotocore", "minio", "s3fs", "smart_open"}
_S3_PACKAGES = re.compile(r'"(@aws-sdk/client-s3|@aws-sdk/lib-storage|@supabase/storage-js|minio|aws-sdk)"\s*:')
_SKIP_PARTS = {"node_modules", ".venv", "__pycache__", ".next", "tests"}


def _s3_imports(source: str) -> list[str]:
    """Every way a module can load an S3 client: import, from-import,
    ``__import__("x")`` and ``importlib.import_module("x")``."""
    import ast

    found: list[str] = []
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return found
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names = [node.module]
        elif isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant):
            fn = node.func
            called = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else ""
            if called in ("__import__", "import_module") and isinstance(node.args[0].value, str):
                names = [node.args[0].value]
        found += [n for n in names if n.split(".")[0] in _S3_MODULES]
    return found


def test_the_fence_sees_every_import_form() -> None:
    for src in (
        "import os, boto3",
        "import json; import boto3",
        "def f():\n    import botocore.config",
        "from boto3.session import Session",
        "__import__('boto3')",
        "import importlib\nimportlib.import_module('aiobotocore.session')",
    ):
        assert _s3_imports(src), src
    assert _s3_imports("import json\nfrom acb_common import object_store") == []


def _tracked(*patterns: str) -> list[Path]:
    """The tracked files that match, from git. A walk of the tree would
    descend into every ``node_modules`` first, and took 60 s."""
    import subprocess

    out = subprocess.run(
        ["git", "ls-files", "-z", "--", *patterns], cwd=_REPO, check=True, capture_output=True,
    ).stdout.decode("utf-8")
    return [_REPO / name for name in out.split("\0") if name]


def test_no_module_but_the_seam_imports_an_s3_client() -> None:
    """D108 part 2. A second S3 client is a second seam, and it would skip
    the tenant check. Tests may use one to set up a bucket."""
    offenders: list[str] = []
    for py in _tracked("*.py"):
        rel = py.relative_to(_REPO)
        if py == _SEAM or _SKIP_PARTS.intersection(rel.parts) or not py.is_file():
            continue
        if _s3_imports(py.read_text(encoding="utf-8", errors="ignore")):
            offenders.append(str(rel))
    for pkg in _tracked("package.json", "*/package.json"):
        rel = pkg.relative_to(_REPO)
        if _SKIP_PARTS.intersection(rel.parts) or not pkg.is_file():
            continue
        if _S3_PACKAGES.search(pkg.read_text(encoding="utf-8", errors="ignore")):
            offenders.append(str(rel))
    assert len(_tracked("*.py")) > 500, "git ls-files found too few files to trust"
    assert offenders == []


# ── Round trip against a real S3 server ─────────────────────────────────────

_ENDPOINT = os.environ.get("OBJECT_STORE_TEST_ENDPOINT", "")


@pytest.mark.skipif(not _ENDPOINT, reason="set OBJECT_STORE_TEST_ENDPOINT to a MinIO or moto_server")
class TestRoundTrip:
    @pytest.fixture(autouse=True)
    def _bucket(self, cfg):
        import boto3

        s3 = boto3.client(
            "s3", endpoint_url=_ENDPOINT, region_name="us-east-1",
            aws_access_key_id=cfg.object_store_access_key_id,
            aws_secret_access_key=cfg.object_store_secret_access_key,
        )
        with contextlib.suppress(s3.exceptions.BucketAlreadyOwnedByYou):
            s3.create_bucket(Bucket=cfg.object_store_bucket)

    async def test_put_get_head_delete(self, org_a) -> None:
        put = await store.put_bytes("tasks", b"hello object store", content_type="text/plain", suffix=".txt")
        assert put.key.startswith(f"{ORG_A}/tasks/") and put.size == 18
        assert await store.get_bytes(put.key) == b"hello object store"
        meta = await store.head(put.key)
        assert meta is not None and meta.size == 18 and meta.content_type == "text/plain"
        await store.delete(put.key)
        assert await store.head(put.key) is None
        with pytest.raises(store.ObjectNotFound):
            await store.get_bytes(put.key)
        with pytest.raises(store.ObjectNotFound):
            await store.iter_chunks(put.key)  # a 404 at the call, before any status
        await store.delete(put.key)  # a second delete is not an error

    async def test_a_ranged_stream_and_the_get_cap(self, org_a) -> None:
        data = bytes(range(256)) * 4096  # 1 MiB
        put = await store.put_bytes("notes", data, suffix=".bin")
        chunks = [c async for c in await store.iter_chunks(put.key, chunk_size=64 * 1024)]
        assert b"".join(chunks) == data and len(chunks) == 16
        part = b"".join([c async for c in await store.iter_chunks(put.key, byte_range=(10, 19))])
        assert part == data[10:20]
        with pytest.raises(store.ObjectTooLarge):
            await store.get_bytes(put.key, max_bytes=1000)
        await store.delete(put.key)

    async def test_a_large_file_goes_up_in_parts(self, org_a, tmp_path) -> None:
        big = tmp_path / "audio.webm"
        big.write_bytes(os.urandom(9 * 1024 * 1024))  # over boto3's 8 MiB part threshold
        put = await store.put_file("notes", big, content_type="audio/webm", suffix=".webm")
        assert put.size == big.stat().st_size
        got = b"".join([c async for c in await store.iter_chunks(put.key)])
        assert got == big.read_bytes()
        await store.delete(put.key)

    async def test_a_studio_upload_round_trips_with_its_digest(self, org_a) -> None:
        """STU-FILE Q1 and Q7. An upload puts under the slug ``studio-files``,
        with the key shape that the CHECK of migration 673 holds, and the serve
        route streams it back in chunks, byte for byte."""
        data = os.urandom(300 * 1024)
        put = await store.put_bytes("studio-files", data, content_type="image/png")
        assert re.fullmatch(rf"{ORG_A}/studio-files/[0-9a-f]{{32}}", put.key)
        assert put.sha256 == hashlib.sha256(data).hexdigest()
        chunks = [c async for c in await store.iter_chunks(put.key, organization_id=ORG_A,
                                                           chunk_size=64 * 1024)]
        assert b"".join(chunks) == data and len(chunks) == 5
        meta = await store.head(put.key)
        assert meta is not None and meta.content_type == "image/png" and meta.size == len(data)
        await store.delete(put.key)

    async def test_a_list_holds_the_keys_of_one_tenant_and_one_app(self, org_a) -> None:
        """STU-FILE Q9, on a real server: the list of one org and one slug."""
        from datetime import UTC, datetime, timedelta

        mine = [(await store.put_bytes("studio-files", b"mine")).key for _ in range(3)]
        other = (await store.put_bytes("tasks", b"another app")).key
        token = bind_tenant(ORG_B)
        try:
            theirs = (await store.put_bytes("studio-files", b"theirs")).key
        finally:
            release_tenant(token)
        listed = {k.key: k.modified for k in await store.list_keys("studio-files")}
        assert set(mine) <= set(listed) and not {other, theirs} & set(listed)
        now = datetime.now(UTC)
        assert all(abs(now - listed[k]) < timedelta(minutes=5) for k in mine)
        assert [k.key for k in await store.list_keys("tasks")] == [other]
        for key in (*mine, other):
            await store.delete(key)
        assert not set(mine) & {k.key for k in await store.list_keys("studio-files")}
        token = bind_tenant(ORG_B)
        try:
            await store.delete(theirs)
        finally:
            release_tenant(token)

    async def test_another_tenant_cannot_read_a_key(self, org_a) -> None:
        put = await store.put_bytes("tasks", b"org a only")
        token = bind_tenant(ORG_B)
        try:
            with pytest.raises(store.ObjectKeyRefused):
                await store.get_bytes(put.key)
            with pytest.raises(store.ObjectKeyRefused):
                await store.iter_chunks(put.key)
        finally:
            release_tenant(token)
        await store.delete(put.key)
