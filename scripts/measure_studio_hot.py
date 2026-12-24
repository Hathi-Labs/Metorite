"""STU-C10c (task 3094): measure the write cost of a hot field of the Studio store.

A measure, not a test. It runs on a scratch database only. Run it as pytest, so
it can reuse the fixture of the RLS rehearsal (a private database, FORCE RLS,
the ``acb_app`` role)::

    eval "$(bash scripts/dev_db.sh --export)"
    MEASURE_MODE=object uv run pytest scripts/measure_studio_hot.py -q -s

``object``: one object with 8, 16 and 32 hot fields and 100,000 records, with
and without the f8 copy trigger of migration 433.
``org``: 24, 48 and 96 hot fields in one org, as objects of 8 hot fields with
80,000 records each (96 hot fields give 960,000 records, under the org cap).

The timed writes go through ``objects_store.create_record`` and
``update_record``, one transaction each, so a number holds the org lock, the
checks, the record, its hot rows, the history row and the commit. The seed rows
go in with SQL as the superuser. To pass the caps, the script raises the two
constants and replaces the budget trigger in the PRIVATE database only.
"""

# ruff: noqa: F811 - `world` is a pytest fixture, imported and then taken as an argument.
from __future__ import annotations

import json
import os
import random
import statistics
import time
from pathlib import Path
from typing import Any

from acb_common import studio_fields as sf
from acb_common.db import tenant_session
from gateway.studio import objects_store as store
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import promoted  # noqa: F401
from tests.unit.test_studio_objects_r8 import _VIEWER, ANA, _go, world  # noqa: F401

_REPO = Path(__file__).resolve().parents[1]
SAMPLES = int(os.environ.get("MEASURE_SAMPLES", "600"))
OUT = Path(os.environ.get("MEASURE_OUT", "/tmp/studio_hot.jsonl"))
_TYPES = ("text", "number", "number", "datetime", "text", "number", "checkbox", "text")


def _raise_budget(world: Any, per_object: int, per_org: int, monkeypatch: Any) -> None:
    """The budget of the private database and of the store, raised for the measure."""
    sql = (_REPO / "infra/postgres/323_studio_objects.sql").read_text(encoding="utf-8")
    body = sql.split("CREATE OR REPLACE FUNCTION studio_object_fields_hot_budget()", 1)[1]
    body = body.split("$fn$;", 1)[0]
    body = body.replace("org_count >= 24", f"org_count >= {per_org}")
    body = body.replace("object_count >= 8", f"object_count >= {per_object}")
    with world.p.admin_engine.begin() as c:
        c.exec_driver_sql(
            "CREATE OR REPLACE FUNCTION studio_object_fields_hot_budget()" + body + "$fn$"
        )
    monkeypatch.setattr(sf, "MAX_HOT_PER_OBJECT", per_object)
    monkeypatch.setattr(sf, "MAX_HOT_PER_ORG", per_org)
    monkeypatch.setattr(store, "MAX_HOT_PER_OBJECT", per_object)
    monkeypatch.setattr(store, "MAX_HOT_PER_ORG", per_org)


def _fields(hot: int) -> list[dict[str, Any]]:
    return [{"key": f"f{i}", "type": _TYPES[i % len(_TYPES)], "hot": True} for i in range(hot)]


def _value(kind: str, rng: random.Random) -> Any:
    if kind == "text":
        return f"value {rng.randrange(10**9)} " + "x" * 24
    if kind == "number":
        return rng.randrange(10**9) / 100
    if kind == "datetime":
        return f"2026-{rng.randrange(1, 13):02d}-{rng.randrange(1, 28):02d}T10:30:00Z"
    return bool(rng.randrange(2))


def _record(hot: int, rng: random.Random) -> dict[str, Any]:
    return {f"f{i}": _value(_TYPES[i % len(_TYPES)], rng) for i in range(hot)}


def _define(world: Any, package: str, name: str, hot: int) -> Any:
    async def go() -> Any:
        async with tenant_session(world.a) as db:
            made = await store.define_object(
                db, ANA, package_id=package, name=name, fields=_fields(hot)
            )
        assert made is not None
        return made

    return _go(world, go)


_VALUE_SQL = {
    "text": "'value ' || (g::bigint * 7919 + {i}) % 1000000007 || ' ' || repeat('x', 24)",
    "number": "round(((g::bigint * 104729 + {i}) % 1000000007) / 100.0, 2)",
    "datetime": "timestamptz '2026-01-01' + ((g * 37 + {i}) % 500000) * interval '1 minute'",
    "checkbox": "((g + {i}) % 2 = 0)",
}
_COLUMN = {"text": "v_text", "number": "v_num", "datetime": "v_ts", "checkbox": "v_bool"}


def _seed(world: Any, obj: Any, hot: int, records: int) -> float:
    """*records* records and their hot rows, with set-based SQL as the superuser.
    Answers the seconds of the hot-row insert."""
    keys = [(f"f{i}", _TYPES[i % len(_TYPES)], i) for i in range(hot)]
    # jsonb_build_object takes at most 100 arguments, so it goes in blocks.
    blocks = []
    for start in range(0, hot, 16):
        chunk = [
            f"'f{i}', {_VALUE_SQL[_TYPES[i % len(_TYPES)]].format(i=i)}"
            for i in range(start, min(start + 16, hot))
        ]
        blocks.append("jsonb_build_object(" + ", ".join(chunk) + ")")
    with world.p.admin_engine.begin() as c:
        c.exec_driver_sql(
            "INSERT INTO studio_records (organization_id, object_id, data, created_by, updated_by) "
            f"SELECT '{world.a}', '{obj.id}', {' || '.join(blocks)}, '{ANA}', '{ANA}' "
            f"FROM generate_series(1, {records}) g".replace("%", "%%")
        )
    started = time.perf_counter()
    for key, kind, _ in keys:
        with world.p.admin_engine.begin() as c:
            cast = {
                "text": "(r.data ->> '{k}')",
                "number": "(r.data ->> '{k}')::numeric",
                "datetime": "(r.data ->> '{k}')::timestamptz",
                "checkbox": "(r.data ->> '{k}')::boolean",
            }[kind].format(k=key)
            c.exec_driver_sql(
                "INSERT INTO studio_record_hot "
                f"(organization_id, object_id, record_id, field_key, {_COLUMN[kind]}) "
                f"SELECT r.organization_id, r.object_id, r.id, '{key}', {cast} "
                f"FROM studio_records r WHERE r.object_id = '{obj.id}'"
            )
    return time.perf_counter() - started


def _analyze(world: Any) -> None:
    engine = world.p.admin_engine.execution_options(isolation_level="AUTOCOMMIT")
    with engine.connect() as c:
        c.exec_driver_sql("VACUUM (ANALYZE, PARALLEL 0) studio_records")
        c.exec_driver_sql("VACUUM (ANALYZE, PARALLEL 0) studio_record_hot")
        c.exec_driver_sql("CHECKPOINT")


def _sizes(world: Any) -> dict[str, float]:
    with world.p.admin_engine.connect() as c:
        row = c.execute(
            text(
                "SELECT pg_relation_size('studio_record_hot'), pg_indexes_size('studio_record_hot'),"
                " pg_total_relation_size('studio_records'),"
                " (SELECT count(*) FROM studio_record_hot)"
            )
        ).one()
    mb = 1024 * 1024
    return {
        "hot_table_mb": round(row[0] / mb),
        "hot_index_mb": round(row[1] / mb),
        "records_total_mb": round(row[2] / mb),
        "hot_rows": int(row[3]),
    }


def _stats(times: list[float]) -> dict[str, float]:
    ordered = sorted(times)
    return {
        "p50_ms": round(statistics.median(ordered) * 1000, 1),
        "p95_ms": round(ordered[int(len(ordered) * 0.95) - 1] * 1000, 1),
        "per_s": round(len(ordered) / sum(ordered)),
    }


def _writes(world: Any, obj: Any, hot: int) -> dict[str, Any]:
    """*SAMPLES* creates, then updates of every hot value, then of one value."""
    rng = random.Random(hot)

    async def go() -> dict[str, Any]:
        made: list[str] = []
        create, update_all, update_one = [], [], []
        for warm in range(SAMPLES + 20):
            data = _record(hot, rng)
            t0 = time.perf_counter()
            async with tenant_session(world.a) as db:
                rec = await store.create_record(
                    db, ANA, obj.id, data, package_id=obj.package_id, viewer=_VIEWER
                )
            if warm >= 20:
                create.append(time.perf_counter() - t0)
                made.append(rec.id)
        for rid in made:
            changes = _record(hot, rng)
            t0 = time.perf_counter()
            async with tenant_session(world.a) as db:
                await store.update_record(
                    db, ANA, obj.id, rid, changes, package_id=obj.package_id, viewer=_VIEWER
                )
            update_all.append(time.perf_counter() - t0)
        for rid in made:
            changes = {"f1": _value("number", rng)}
            t0 = time.perf_counter()
            async with tenant_session(world.a) as db:
                await store.update_record(
                    db, ANA, obj.id, rid, changes, package_id=obj.package_id, viewer=_VIEWER
                )
            update_one.append(time.perf_counter() - t0)
        return {
            "insert": _stats(create),
            "update_all": _stats(update_all),
            "update_one": _stats(update_one),
        }

    return _go(world, go)


def _emit(row: dict[str, Any]) -> None:
    line = json.dumps(row)
    print("MEASURE " + line, flush=True)
    with OUT.open("a", encoding="utf-8") as out:
        out.write(line + "\n")


def _clear(world: Any) -> None:
    with world.p.admin_engine.begin() as c:
        c.exec_driver_sql("TRUNCATE studio_record_hot, studio_records CASCADE")
        c.execute(text("DELETE FROM studio_objects"))
    _analyze(world)


def test_measure(world: Any, monkeypatch: Any) -> None:
    mode = os.environ.get("MEASURE_MODE", "object")
    _raise_budget(world, 32, 96, monkeypatch)
    if mode == "object":
        for hot in [int(x) for x in os.environ.get("MEASURE_HOTS", "8,16,32").split(",")]:
            _clear(world)
            obj = _define(world, world.pkg_a, f"m{hot}", hot)
            seed_s = _seed(world, obj, hot, 100_000)
            _analyze(world)
            sizes = _sizes(world)
            for f8 in (True, False):
                with world.p.admin_engine.begin() as c:
                    c.exec_driver_sql(
                        f"ALTER TABLE studio_record_hot {'ENABLE' if f8 else 'DISABLE'} "
                        "TRIGGER studio_record_hot_num_f8_fill"
                    )
                _analyze(world)
                _emit(
                    {
                        "mode": mode,
                        "hot_per_object": hot,
                        "records": 100_000,
                        "f8_trigger": f8,
                        "bulk_hot_rows_per_s": round(sizes["hot_rows"] / seed_s),
                        **sizes,
                        **_writes(world, obj, hot),
                    }
                )
            with world.p.admin_engine.begin() as c:
                c.exec_driver_sql(
                    "ALTER TABLE studio_record_hot ENABLE TRIGGER studio_record_hot_num_f8_fill"
                )
    else:
        _clear(world)
        first = None
        have = 0
        for total in [int(x) for x in os.environ.get("MEASURE_ORGS", "24,48,96").split(",")]:
            while have < total:
                obj = _define(world, world.pkg_a, f"o{have // 8}", 8)
                _seed(world, obj, 8, 80_000)
                first = first or obj
                have += 8
            _analyze(world)
            _emit(
                {
                    "mode": mode,
                    "hot_per_org": total,
                    "hot_per_object": 8,
                    "records": 80_000 * (total // 8),
                    "f8_trigger": True,
                    **_sizes(world),
                    **_writes(world, first, 8),
                }
            )
