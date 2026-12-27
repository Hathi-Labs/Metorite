"""BRAIN-10b (task 6772): the sweep of the vectors of the Studio records (hermetic).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-10.md``. The R8 half is
``test_studio_vector_sweep_r8.py``.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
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


def test_the_bounds_fit_each_other() -> None:
    """The lease outlives the last request and its writes. An outage stays below the day cap. One
    bad text of a full request is found in one tick. Mutation: ``LEASE_S = 100`` -> red."""
    writes = embed_door.BATCH * 0.5 + 2 * store.ORG_LOCK_WAIT_MS / 1000
    assert sweep.ORG_SEND_S + embed_door.TIMEOUT_S + writes < sweep.LEASE_S
    assert 2 * 86_400 / sweep.OUTAGE_WAIT_S < sweep.DAILY_REQUESTS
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


def test_the_gateway_starts_and_stops_the_loop() -> None:
    """Mutation: drop one of the two calls of ``main.py`` -> red."""
    main = (Path(sweep.__file__).parents[1] / "main.py").read_text(encoding="utf-8")
    assert "await start_record_vectors()" in main and "await stop_record_vectors()" in main
