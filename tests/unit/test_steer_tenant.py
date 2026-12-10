"""Task 4348 slice 2a (MT-1e, R5): the steer store and the Stop mark carry the org.

``orchestrator/steer.py`` kept ``cc:steer:<thread>`` (a member's typed steer)
and ``cc:steer-stopped:<thread>`` (a member's Stop) on the raw client of
``stream_relay``. A key carried no org, so a second tenant shared the key
space. Slice 2a moved both onto the tenant wrapper:
``cc:<org>:steer:<thread>`` and ``cc:<org>:steer-stopped:<thread>``.

A fake raw client sits behind the REAL ``TenantRedis``, so each test sees the
wire keys that production sends. A fake that took any key could hide a lost
org, and this one cannot: the wrapper builds the key from the org.

Each test names the rule it holds (R7):

* with no org, a steer writes nothing, reads nothing, and never raises;
* two orgs with one thread id share no steer and no Stop mark;
* a run that ends with no bound tenant keeps its notes for ``end_of_run``,
  and logs it;
* the discard of a read note carries the org of the model call by value;
* the sweep of a dead run gives back under the org of the run's record.

Mutations that this suite catches: ``_steer_key`` drops the org (the
two-org tests fail), the ``_forget_durable`` callback drops its org (the
discard test fails), ``return_unconsumed`` pops the notes with no org (the
keep test fails), ``interrupt_run`` drops ``organization_id`` (the sweep test
fails).
"""
from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from acb_common.tenant_redis import KEY_ROOT, TenantRedis
from orchestrator import steer

ORG_A = "org-aaaaaaaa"
ORG_B = "org-bbbbbbbb"
THREAD = "thread-4348"


class _Raw:
    """The raw client behind the wrapper: lists and strings in dicts.

    ``calls`` holds each command and its wire key, so a test can prove that
    a call with no org sent nothing at all.
    """

    def __init__(self) -> None:
        self.lists: dict[str, list[str]] = {}
        self.kv: dict[str, str] = {}
        self.ttl: dict[str, int] = {}
        self.calls: list[tuple[str, str]] = []

    async def rpush(self, k: str, *vals: str) -> int:
        self.calls.append(("rpush", k))
        self.lists.setdefault(k, []).extend(vals)
        return len(self.lists[k])

    async def ltrim(self, k: str, start: int, end: int) -> bool:
        self.calls.append(("ltrim", k))
        items = self.lists.get(k, [])
        self.lists[k] = items[start:] if end == -1 else items[start:end + 1]
        return True

    async def expire(self, k: str, seconds: int) -> bool:
        self.calls.append(("expire", k))
        self.ttl[k] = seconds
        return True

    async def rename(self, src: str, dst: str) -> bool:
        self.calls.append(("rename", src))
        if src not in self.lists:
            raise RuntimeError("ERR no such key")
        self.lists[dst] = self.lists.pop(src)
        return True

    async def lrange(self, k: str, start: int, end: int) -> list[str]:
        self.calls.append(("lrange", k))
        items = list(self.lists.get(k, []))
        return items[start:] if end == -1 else items[start:end + 1]

    async def lrem(self, k: str, count: int, val: str) -> int:
        self.calls.append(("lrem", k))
        items = self.lists.get(k, [])
        if val in items:
            items.remove(val)
            return 1
        return 0

    async def delete(self, *keys: str) -> int:
        for k in keys:
            self.calls.append(("delete", k))
            self.lists.pop(k, None)
            self.kv.pop(k, None)
        return len(keys)

    async def set(self, k: str, val: Any, **kw: Any) -> bool:
        self.calls.append(("set", k))
        self.kv[k] = str(val)
        if kw.get("ex"):
            self.ttl[k] = int(kw["ex"])
        return True

    async def get(self, k: str) -> str | None:
        self.calls.append(("get", k))
        return self.kv.get(k)


@pytest.fixture
def raw(monkeypatch) -> _Raw:
    r = _Raw()
    monkeypatch.setattr(steer, "get_tenant_redis", lambda **_k: TenantRedis(r))
    steer._PENDING_GUIDANCE.clear()
    steer._SEEN_STEER_IDS.clear()
    steer._CLOSED.clear()
    yield r
    steer._PENDING_GUIDANCE.clear()
    steer._SEEN_STEER_IDS.clear()
    steer._CLOSED.clear()


def _steer_key(org: str, thread: str = THREAD) -> str:
    return f"{KEY_ROOT}:{org}:steer:{thread}"


def _stopped_key(org: str, thread: str = THREAD) -> str:
    return f"{KEY_ROOT}:{org}:steer-stopped:{thread}"


def _signal(text: str = "add a due date") -> dict[str, Any]:
    return steer.make_signal(thread_id=THREAD, author="alice@x.test", text=text)


# ---------------------------------------------------------------------------
# 1. The wire keys carry the org.
# ---------------------------------------------------------------------------


def test_a_steer_and_a_stop_are_written_under_the_org(raw) -> None:
    assert asyncio.run(steer.persist_signal(THREAD, _signal(), organization_id=ORG_A))
    asyncio.run(steer.mark_stopped(THREAD, organization_id=ORG_A))
    assert list(raw.lists) == [_steer_key(ORG_A)]
    assert list(raw.kv) == [_stopped_key(ORG_A)]
    assert raw.ttl[_steer_key(ORG_A)] == steer.STEER_TTL_SECONDS
    assert raw.ttl[_stopped_key(ORG_A)] == steer.STEER_TTL_SECONDS
    # No key of the old shape, and every command named a key of the org.
    assert all(k.startswith(f"{KEY_ROOT}:{ORG_A}:") for _cmd, k in raw.calls)


def test_the_take_renames_to_a_key_of_the_same_org(raw) -> None:
    asyncio.run(steer.persist_signal(THREAD, _signal(), organization_id=ORG_A))
    taken = asyncio.run(steer.take_pending_steers(THREAD, organization_id=ORG_A))
    assert [s["text"] for s in taken] == ["add a due date"]
    renames = [k for cmd, k in raw.calls if cmd == "rename"]
    assert renames == [_steer_key(ORG_A)]
    # The temporary list went with the read.
    assert raw.lists == {}
    deleted = [k for cmd, k in raw.calls if cmd == "delete"]
    assert len(deleted) == 1 and deleted[0].startswith(f"{_steer_key(ORG_A)}:taking:")


# ---------------------------------------------------------------------------
# 2. With no org, nothing is written or read, and nothing raises.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("org", [None, ""])
def test_with_no_org_a_steer_writes_nothing_and_never_raises(raw, monkeypatch, org) -> None:
    """The acceptance of task 4348: a steer with no org touches no key, and
    the call returns its empty answer. ``steer.no_org`` names each one."""
    logged: list[str] = []
    monkeypatch.setattr(
        steer._log, "warning", lambda event, **_k: logged.append(event),
    )

    async def _dispatch(_tid: str, _cmd: dict[str, Any], **_k) -> bool:
        return True

    from orchestrator import stream_relay

    monkeypatch.setattr(stream_relay, "dispatch_control", _dispatch)

    async def _all() -> dict[str, Any]:
        sent = await steer.send_steer(THREAD, "alice@x.test", "hi", organization_id=org)
        return {
            "sent": sent,
            "persist": await steer.persist_signal(THREAD, _signal(), organization_id=org),
            "take": await steer.take_pending_steers(THREAD, organization_id=org),
            "pending": await steer.has_pending_steers(THREAD, organization_id=org),
            "stopped": await steer.was_stopped(THREAD, organization_id=org),
            "mark": await steer.mark_stopped(THREAD, organization_id=org),
            "clear": await steer.clear_stopped(THREAD, organization_id=org),
            "discard": await steer.discard_signal(THREAD, "s-1", organization_id=org),
            "dropped": await steer.discard_pending(THREAD, organization_id=org),
            "given": await steer.give_back(THREAD, [_signal()], organization_id=org),
        }

    out = asyncio.run(_all())
    assert out["sent"]["stored"] is False
    assert out["sent"]["delivered"] is True, "the live run still hears the steer"
    assert out["persist"] is False
    assert out["take"] == [] and out["pending"] is False and out["stopped"] is False
    assert out["dropped"] == 0 and out["given"] == 0
    assert raw.calls == [], "a call with no org reached Redis"
    assert "steer.no_org" in logged


# ---------------------------------------------------------------------------
# 3. Two orgs with one thread id share nothing.
# ---------------------------------------------------------------------------


def test_another_orgs_steer_is_never_taken(raw) -> None:
    asyncio.run(steer.persist_signal(THREAD, _signal("B's words"), organization_id=ORG_B))
    assert asyncio.run(steer.has_pending_steers(THREAD, organization_id=ORG_A)) is False
    assert asyncio.run(steer.take_pending_steers(THREAD, organization_id=ORG_A)) == []
    taken = asyncio.run(steer.take_pending_steers(THREAD, organization_id=ORG_B))
    assert [s["text"] for s in taken] == ["B's words"]


def test_another_orgs_stop_is_never_read(raw) -> None:
    asyncio.run(steer.mark_stopped(THREAD, organization_id=ORG_B))
    assert asyncio.run(steer.was_stopped(THREAD, organization_id=ORG_A)) is False
    assert asyncio.run(steer.was_stopped(THREAD, organization_id=ORG_B)) is True
    asyncio.run(steer.clear_stopped(THREAD, organization_id=ORG_A))
    assert asyncio.run(steer.was_stopped(THREAD, organization_id=ORG_B)) is True


def test_an_org_cannot_discard_another_orgs_steer(raw) -> None:
    sig = _signal("A's words")
    asyncio.run(steer.persist_signal(THREAD, sig, organization_id=ORG_A))
    asyncio.run(steer.discard_signal(THREAD, sig["id"], organization_id=ORG_B))
    assert len(raw.lists[_steer_key(ORG_A)]) == 1
    asyncio.run(steer.discard_signal(THREAD, sig["id"], organization_id=ORG_A))
    assert raw.lists[_steer_key(ORG_A)] == []


# ---------------------------------------------------------------------------
# 4. The end of a run: no tenant bound never drops a note silently.
# ---------------------------------------------------------------------------


def test_a_terminal_event_with_no_org_keeps_the_notes_for_end_of_run(raw, monkeypatch) -> None:
    logged: list[str] = []
    monkeypatch.setattr(steer._log, "warning", lambda event, **_k: logged.append(event))
    assert steer.buffer_guidance(THREAD, "alice@x.test", "and the owner", signal_id="s-9")

    assert asyncio.run(steer.return_unconsumed(THREAD, organization_id=None)) == 0
    assert "steer.give_back_no_org" in logged
    assert raw.calls == []
    assert steer.buffer_guidance(THREAD, "bob@x.test", "too late") is False, "the run is closed"

    # The drain's finally has the run's own org, and gives the note back.
    assert asyncio.run(steer.end_of_run(THREAD, organization_id=ORG_A)) == 1
    stored = [json.loads(x) for x in raw.lists[_steer_key(ORG_A)]]
    assert [(s["id"], s["text"]) for s in stored] == [("s-9", "and the owner")]
    assert THREAD not in steer._CLOSED


def test_end_of_run_with_no_org_drops_the_notes_with_a_count(raw, monkeypatch) -> None:
    logged: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(
        steer._log, "warning", lambda event, **kw: logged.append((event, kw)),
    )
    steer.buffer_guidance(THREAD, "alice@x.test", "one", signal_id="s-1")
    steer.buffer_guidance(THREAD, "alice@x.test", "two", signal_id="s-2")
    assert asyncio.run(steer.end_of_run(THREAD, organization_id=None)) == 0
    assert raw.calls == []
    assert ("steer.give_back_dropped_no_org", {"thread_id": THREAD[:12], "dropped": 2}) in logged
    assert not steer.has_guidance(THREAD)


def test_the_discard_of_a_read_note_carries_the_org_by_value(raw, monkeypatch) -> None:
    """The model call reads the org on its own frame. The callback runs
    later on the owner's loop, where no tenant is bound, and still drops
    the durable copy of the org."""
    sig = _signal("check the invoice")
    # MT-1e slice 2b-2b: the resolver gets the thread of the run too.
    monkeypatch.setattr(steer, "_run_org", lambda tid=None: ORG_A if tid == THREAD else None)

    async def _go() -> int:
        from acb_common.db import current_tenant

        assert current_tenant() is None, "the loop has no tenant bound"
        await steer.persist_signal(THREAD, sig, organization_id=ORG_A)
        steer.buffer_guidance(THREAD, "alice@x.test", sig["text"], signal_id=sig["id"])
        notes = await asyncio.to_thread(steer.take_steer_turns, THREAD)
        assert notes and "check the invoice" in notes[0]
        for _ in range(20):
            await asyncio.sleep(0.01)
        return len(raw.lists.get(_steer_key(ORG_A), []))

    assert asyncio.run(_go()) == 0


def test_the_sweep_gives_back_under_the_org_of_the_run_record(monkeypatch) -> None:
    """``run_liveness.interrupt_run`` closes a dead run in a process with no
    tenant bound. Its terminal event names the org of the run's record."""
    from orchestrator import run_liveness, stream_relay

    pushed: list[tuple[str, str | None]] = []
    record = {"org": ORG_B, "tokens": []}

    class _LivenessRaw:
        async def get(self, _k: str) -> str:
            return "dead-process"

        async def hget(self, _k: str, _f: str) -> str:
            return json.dumps(record)

        async def hdel(self, *_a: Any) -> int:
            return 1

    async def _client() -> _LivenessRaw:
        return _LivenessRaw()

    async def _push(_tid: str, event: dict[str, Any], *, organization_id: str | None = None) -> str:
        pushed.append((str(event.get("type")), organization_id))
        return "1-0"

    async def _none(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(run_liveness, "_client", _client)
    monkeypatch.setattr(stream_relay, "push_event", _push)
    monkeypatch.setattr(stream_relay, "get_run_actor", _none)
    monkeypatch.setattr(stream_relay, "mark_inactive", _none)
    asyncio.run(run_liveness.interrupt_run(THREAD, organization_id=ORG_A))
    assert ("RUN_FINISHED", ORG_B) in pushed


def test_the_discard_of_a_read_steer_names_the_run_org_from_an_empty_context(monkeypatch) -> None:
    """MT-1e slice 2b-2b (task 4923), the sweep of the review: a model call
    can run with no ContextVar of its run. ``_forget_durable`` then reads the
    org from the run's own record of the thread (``executor._RUN_ORG``), and
    each discard callback gets that org by value. Red when the org comes
    from the empty context alone (None: the durable copy is never dropped,
    and the steer comes back as a duplicate)."""
    import contextvars

    from orchestrator import executor

    seen: list[Any] = []

    async def _discard(tid: str, sid: str, *, organization_id: Any) -> bool:
        seen.append((tid, sid, organization_id))
        return True

    monkeypatch.setattr(steer, "discard_signal", _discard)
    monkeypatch.setitem(executor._RUN_ORG, THREAD, ORG_A)

    async def _run() -> None:
        loop = asyncio.get_running_loop()
        contextvars.Context().run(
            steer._forget_durable, THREAD, [{"id": "sig-1", "loop": loop}],
        )
        for _ in range(20):
            await asyncio.sleep(0)

    asyncio.run(_run())
    assert seen == [(THREAD, "sig-1", ORG_A)], seen
