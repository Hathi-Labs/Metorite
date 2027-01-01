"""BRAIN-10b (task 6772): the sweep of the vectors of the Studio records (hermetic).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-10.md``. The R8 half is
``test_studio_vector_sweep_r8.py``.
"""
from __future__ import annotations

import asyncio
import contextlib
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from gateway.kb_index import embed as embed_door
from gateway.studio import objects_store as store
from gateway.studio import record_vectors as sweep

NOTE = {"name": "note", "search": {"fields": ["title", "body"], "semantic": True}}


@pytest.mark.parametrize(("manifest", "found"), [
    ({"shell": {"search": ["note"]}, "objects": [NOTE]}, {"note": ("title", "body")}),
    ({"shell": {"search": ["other"]}, "objects": [NOTE]}, {}),
    ({"shell": {"search": None}, "objects": [NOTE]}, {}),
    ({"objects": [NOTE]}, {}),
    ({"shell": {"search": ["note"]}, "objects": [{"name": "note"}]}, {}),
    ({"shell": {"search": ["note"]}, "objects": [
        {"name": "note", "search": {"fields": ["title"], "semantic": 1}}]}, {}),
    ({"shell": {"search": ["note"]}, "objects": [
        {"name": "note", "search": {"fields": "title", "semantic": True}}]}, {"note": ()}),
    (None, {}), ({"shell": {"search": ["note"]}, "objects": "note"}, {}),
])
def test_only_a_clear_yes_of_the_author_opts_an_object_in(manifest: Any, found: Any) -> None:
    """Mutation: test the truth of ``semantic`` in place of ``is not True`` -> red."""
    assert sweep.opted_in(manifest) == found


def _sends(**objects: list[str]) -> dict[str, Any]:
    return {"shell": {"search": list(objects)}, "objects": [
        {"name": n, "search": {"fields": keys, "semantic": True}} for n, keys in objects.items()]}


@pytest.mark.parametrize(("live", "after", "rows"), [
    (None, _sends(note=["title", "body"]), [["note", "body"], ["note", "title"]]),
    (_sends(note=["title"]), _sends(note=["title", "body"]), [["note", "body"]]),
    (_sends(note=["title"]), _sends(note=["title"], case=["title"]), [["case", "title"]]),
    (_sends(note=["title", "body"]), _sends(note=["title"]), None),
    (_sends(note=["title"]), {}, None),
    # The live version names the object and the yes, but `shell.search` does not: nothing went out before.
    ({**_sends(note=["title"]), "shell": {}}, _sends(note=["title"]), [["note", "title"]]),
])
def test_a_version_names_only_the_text_that_starts_to_go_out(live: Any, after: Any, rows: Any) -> None:
    """BRAIN-10g. Mutation: ``newly_sent`` reads no live version, or reads ``objects`` and not
    ``opted_in`` -> red."""
    assert sweep.newly_sent(live, after) == ({} if rows is None else {"sent": rows})


def test_the_bounds_fit_each_other() -> None:
    """The lease outlives the last request and its writes. An outage stays below the day cap. One
    bad text of a full request is found in one tick. Mutation: ``LEASE_S = 100`` -> red. Mutation:
    ``STALE_PAGE = 20_000`` -> red."""
    writes = embed_door.BATCH * 0.5 + 2 * store.ORG_LOCK_WAIT_MS / 1000
    assert sweep.ORG_SEND_S + embed_door.TIMEOUT_S + writes < sweep.LEASE_S
    # An owner with no answer costs two requests, and the last of these owners makes the org wait.
    assert 2 * sweep.MAX_SILENT_IN_A_ROW * 86_400 / sweep.OUTAGE_WAIT_S < sweep.DAILY_REQUESTS
    # Two busy owners stay below the day cap.
    assert 2 * 86_400 / sweep.SMALL_WAIT_S < sweep.DAILY_REQUESTS
    # A member waits for one statement of the sweep at most, and the sweep still ends its tick.
    assert store.VECTOR_DELETE_MS < store.ORG_LOCK_WAIT_MS and sweep.STALE_PAGE <= 5_000
    # A stop meets two late commands of Redis at most: one, and the end of the lease.
    assert 2 * sweep.REDIS_TIMEOUT_S < sweep.STOP_GRACE_SECONDS / 4
    assert sweep.TICK_REQUESTS >= 2 * 6 + 3 and embed_door.BATCH == 2 ** 6
    assert sweep.TICK_TEXTS <= sweep.TICK_REQUESTS * embed_door.BATCH
    assert sweep.STOP_GRACE_SECONDS > embed_door.TIMEOUT_S
    assert sweep.COUNTER_TTL_S > 86_400


def test_the_sweep_holds_no_sql_and_no_second_door() -> None:
    """The SQL of the tables of the Studio is in ``objects_store.py``. Mutation: import ``text`` of
    SQLAlchemy in the sweep -> red."""
    source = Path(sweep.__file__).read_text(encoding="utf-8")
    assert "sqlalchemy" not in source and "get_db" not in source
    assert "httpx" not in source and "embeddings_on_console" not in source


def test_the_loop_runs_one_tick_at_a_time_and_a_fault_does_not_end_it(monkeypatch) -> None:
    """Mutation: start each tick in a task of its own -> red. Mutation: drop the ``except`` of
    ``_loop`` -> red. Mutation: make ``start_record_vectors`` start a second task -> red."""
    seen = {"now": 0, "most": 0, "ticks": 0}

    async def tick() -> None:
        seen["now"] += 1
        seen["most"] = max(seen["most"], seen["now"])
        seen["ticks"] += 1
        await asyncio.sleep(0.02)
        seen["now"] -= 1
        raise RuntimeError("one bad tick")

    monkeypatch.setattr(sweep, "run_tick", tick)
    monkeypatch.setattr(sweep, "TICK_SECONDS", 0.001)

    async def go() -> None:
        assert await sweep.start_record_vectors() and await sweep.start_record_vectors()
        await asyncio.sleep(0.15)
        await sweep.stop_record_vectors()

    asyncio.run(go())
    assert seen["ticks"] >= 2 and seen["most"] == 1 and seen["now"] == 0


def test_a_late_step_takes_a_quarter_and_grows_again(monkeypatch) -> None:
    """Mutation: never grow -> red. Mutation: grow after each good step -> red. Mutation: start again
    at the full size in the next call -> red."""
    @contextlib.asynccontextmanager
    async def session(_org: str, *, delete: bool = False) -> Any:
        yield None

    monkeypatch.setattr(sweep, "_timed_session", session)
    monkeypatch.setattr(sweep, "_sizes", {})
    seen: list[int] = []
    most = {"size": 100}

    async def work(_db: Any, size: int) -> str:
        seen.append(size)
        if size > most["size"]:
            raise store.QueryError("query_timeout", "late")
        return "good"

    async def go() -> None:
        result = sweep.TickResult()

        async def step() -> Any:
            return await sweep._sized(("org", "x"), 5_000, result, work)

        assert await step() is None and seen == [5_000, 1_250, 312]
        for _ in range(sweep.GROW_AFTER):
            assert await step() == (78, "good")
        assert seen[3:] == [78] * sweep.GROW_AFTER
        seen.clear()
        assert await step() == (78, "good") and seen == [312, 78]
        most["size"] = 9_999
        for _ in range(4 * sweep.GROW_AFTER):
            await step()
        assert seen[-1] == 5_000 and sweep._sizes == {} and result.stops == {"x_late": 4}

    asyncio.run(go())


def test_the_loop_is_background_work(monkeypatch) -> None:
    """Its sessions wait for a background slot, and take no connection of a member. Mutation: drop
    ``mark_background`` of ``_loop`` -> red."""
    from acb_common import db

    seen: list[bool] = []

    async def tick() -> None:
        seen.append(db._BACKGROUND.get())

    monkeypatch.setattr(sweep, "run_tick", tick)
    monkeypatch.setattr(sweep, "TICK_SECONDS", 0.001)

    async def go() -> bool:
        await sweep.start_record_vectors()
        await asyncio.sleep(0.05)
        await sweep.stop_record_vectors()
        return db._BACKGROUND.get()

    assert asyncio.run(go()) is False, "the mark stays in the task of the loop"
    assert seen and all(seen)


# --- a Redis that takes each command and never answers ------------------------

ORG, OFF = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"


class Stalled:
    """A server that reads each command and answers only the ones in *answers*."""

    def __init__(self) -> None:
        self.names: list[str] = []
        self.answers: dict[str, bytes] = {}

    async def __call__(self, reader: Any, writer: Any) -> None:
        with contextlib.suppress(Exception):
            while line := await reader.readline():
                parts = []
                for _ in range(int(line[1:])):
                    size = int((await reader.readline())[1:])
                    parts.append((await reader.readexactly(size + 2))[:-2])
                name = parts[0].decode().upper()
                if name in ("CLIENT", "HELLO", "SELECT"):
                    writer.write(b"+OK\r\n")
                    continue
                self.names.append(name)
                if name in self.answers:
                    writer.write(self.answers[name])


@pytest.fixture()
def stalled(monkeypatch):
    """The real pool of ``tenant_redis`` on a real socket, one org on the flag with a stale row, and
    one org off it. The door refuses the test."""
    import redis.asyncio as aioredis
    from acb_common import tenant_redis

    server, erased, sent = Stalled(), [], []

    @contextlib.asynccontextmanager
    async def session(org: str) -> Any:
        yield org

    @contextlib.asynccontextmanager
    async def limit(_db: Any, _ms: int) -> Any:
        yield

    async def nothing(*_a: Any, **_k: Any) -> Any:
        return [sweep.Unit("o", ("title",), 1, "a@x.test")], [("o", "title")]

    async def others(org: str, keep: Any, *, limit: int) -> int:
        erased.append((org, "others", len(keep)))
        return 0

    async def stale(org: str, _after: Any, *, page: int) -> Any:
        erased.append((org, "stale", 1))
        return 1, None

    async def count(org: str) -> int:
        return int(org == ORG)

    async def orgs() -> list[str]:
        return [ORG, OFF]

    async def embed(texts: Any, **_: Any) -> Any:
        sent.append(texts)
        return [None]

    async def waiting(_db: Any, _oid: str, _keys: Any, version: int, _after: Any, **_: Any) -> Any:
        return [store.VectorText("o", "r", "title", version)], None, 1

    async def yes(*_a: Any) -> bool:
        return True

    from gateway.studio import backups_loop

    monkeypatch.setattr(sweep, "tenant_session", session)
    monkeypatch.setattr(sweep, "_units", nothing)
    monkeypatch.setattr(sweep, "_may_pay", yes)
    monkeypatch.setattr(sweep, "search_meaning_on", lambda org: org == ORG)
    monkeypatch.setattr(store, "vector_limit", limit)
    monkeypatch.setattr(store, "drop_other_vectors", others)
    monkeypatch.setattr(store, "drop_stale_vectors", stale)
    monkeypatch.setattr(store, "count_vectors", count)
    monkeypatch.setattr(store, "waiting_texts", waiting)
    monkeypatch.setattr(backups_loop, "_organization_ids", orgs)
    monkeypatch.setattr(embed_door, "embed", embed)
    monkeypatch.setattr(sweep, "REDIS_TIMEOUT_S", 0.3)
    for name in ("_off_since", "_stale_after", "_scan_after", "_turn", "_outage_until",
                 "_small_until", "_capped_on", "_sizes"):
        monkeypatch.setattr(sweep, name, {})
    sweep._off_since[OFF] = sweep._clock() - sweep.OFF_WAIT_S - 1

    def run(work: Any) -> Any:
        async def go() -> Any:
            listener = await asyncio.start_server(server, "127.0.0.1", 0)
            port = listener.sockets[0].getsockname()[1]
            pool = aioredis.from_url(f"redis://127.0.0.1:{port}/0", decode_responses=True)
            monkeypatch.setattr(tenant_redis, "get_tenant_redis",
                                lambda **_: tenant_redis.TenantRedis(pool))
            try:
                return await asyncio.wait_for(work(), 10)
            finally:
                await pool.aclose()
                listener.close()

        return asyncio.run(go())

    return SimpleNamespace(run=run, server=server, erased=erased, sent=sent)


OK, ONE = b"+OK\r\n", b":1\r\n"


@pytest.mark.parametrize(("answers", "commands"), [
    ({}, ["SET"]),
    ({"SET": OK}, ["SET", "SET", "INCRBY", "EVAL"]),
    ({"SET": OK, "INCRBY": ONE}, ["SET", "SET", "INCRBY", "EVAL"]),
], ids=["the lease", "the count", "the end of the lease"])
def test_a_redis_that_never_answers_ends_the_tick_and_the_erase_goes_on(
        stalled, answers: Any, commands: Any) -> None:
    """The stale row of the org on the flag goes, and so do the rows of the org off it. Nothing goes
    to the vendor. A count that Redis did and did not answer is one too high. Mutation: drop
    ``asyncio.timeout`` of ``_redis`` -> red in each case. Mutation: go on after the timeout -> red."""
    stalled.server.answers = answers

    async def none(*_a: Any, **_k: Any) -> list[Any]:
        return []

    store_read, store.read_vector_texts = store.read_vector_texts, none  # type: ignore[assignment]
    try:
        at = time.monotonic()
        done = stalled.run(sweep.run_tick)
    finally:
        store.read_vector_texts = store_read  # type: ignore[assignment]
    assert time.monotonic() - at < 3 and stalled.sent == []
    assert stalled.server.names == commands
    assert done.stops == ({} if "INCRBY" in answers else {"no_redis": 1})
    assert done.dropped == 1 and done.failed == 0
    assert (ORG, "stale", 1) in stalled.erased and (OFF, "others", 0) in stalled.erased


def test_the_loop_stops_at_once_with_a_redis_that_never_answers(stalled, monkeypatch) -> None:
    """Mutation: drop ``asyncio.timeout`` of ``_redis`` -> red, because the stop waits for the whole
    grace time."""
    monkeypatch.setattr(sweep, "TICK_SECONDS", 0.001)
    stalled.server.answers = {"SET": OK}

    async def go() -> float:
        await sweep.start_record_vectors()
        while "INCRBY" not in stalled.server.names:
            await asyncio.sleep(0.01)
        at = time.monotonic()
        await sweep.stop_record_vectors()
        return time.monotonic() - at

    assert stalled.run(go) < 2 * 0.3 + 0.5


def test_the_gateway_starts_and_stops_the_loop() -> None:
    """Mutation: drop one of the two calls of ``main.py`` -> red."""
    main = (Path(sweep.__file__).parents[1] / "main.py").read_text(encoding="utf-8")
    assert "await start_record_vectors()" in main and "await stop_record_vectors()" in main
