"""STU-ISO-1 (task 7363): the largest app of one company does not hold another company.

Two companies share one event loop, as in production, where the gateway is one process.
Company A checks, saves and publishes an app of the maximum size, in three requests at a
time, again and again. Company B makes light requests all the time: it lists its apps, reads
one and saves a small draft. Each call is the real handler, on the promoted ladder with
FORCE RLS (R8).

a. Each answer of B is right, and its worst wait is far under the time of one check of A.
   ``-s`` prints the median, the p95 and the worst.
b. A LARGE app of B gets a slot at once while A holds its whole share.
c. A dies in its child, for memory and for a kill, and it saves nothing. B and the next
   save of A go on.
d. A write that waits for a lock stops at its bound, with a 503 that says what to do.

The mutations: raise ``CHILD_AT`` over the size of the app and (a) goes red. Set
``MAX_PER_ORG`` to ``MAX_CHILDREN`` and (b) goes red. Drop ``store.bound_writes`` from
``write_session`` and (d) goes red.
"""

from __future__ import annotations

import asyncio
import json
import os
import statistics
import sys
import time
from collections import Counter
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.studio_folder import split_folder
from acb_skills import child_confine, studio_child
from fastapi import HTTPException
from gateway.routes.studio import packages
from gateway.studio import packages_store as store
from sqlalchemy import text
from structlog.testing import capture_logs

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_draft_files_r8 import (  # noqa: F401 - fixtures
    _call,
    _create,
    _each,
    _manifest,
    _Request,
    _run,
    _stored,
    _user,
    world,
)

pytestmark = [_DB_GATE, pytest.mark.skipif(
    sys.platform == "linux" and child_confine.landlock_abi() < studio_child.LANDLOCK_ABI,
    reason="SKIPPED LOUDLY: this Linux has no Landlock, so no large app is checked")]

#: How long A works. B makes some hundred requests in this time. A longer time gives better
#: numbers for a report.
SECONDS = float(os.environ.get("STUDIO_ISO_SECONDS", "12"))
_LINE = "export const label = 'one line of a real screen of the app';\n"


def _large_manifest() -> dict[str, Any]:
    """A valid manifest of 0.94 MiB: 50 objects, 60 fields each, 18 options each."""
    doc = _manifest("large")
    doc["objects"] += [{
        "name": f"thing_{i}", "label": f"Thing {i}",
        "fields": [{"key": "code", "label": "Code", "type": "text"}, *(
            {"key": f"kind_{j}", "label": f"Kind {j}", "type": "select",
             "options": [f"choice {j} {k}" for k in range(18)]} for j in range(59))],
    } for i in range(49)]
    assert 0.9 * 2**20 < len(json.dumps(doc)) < store.MAX_MANIFEST_BYTES
    return doc


def _large_files(mark: str) -> dict[str, str]:
    """1,990 files and 4.7 MiB, near the two caps."""
    files = {f"lib/part{n}.ts": f"// {mark} {n}\n" + _LINE * 38 for n in range(1_990)}
    assert 4.5 * 2**20 < len(json.dumps(files)) < store.MAX_FILES_BYTES
    return files


@pytest.fixture(autouse=True)
def _folder_open(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_folder_orgs", "*")


LARGE, FILES = _large_manifest(), (_large_files("one"), _large_files("two"))


async def _draft(user: Any, pid: str, doc: dict[str, Any]) -> Any:
    return await _call(user, packages.save_draft, package_id=pid, request=_Request(doc))


async def _publish(user: Any, pid: str, notes: str, **based: Any) -> Any:
    return await _call(user, packages.publish, package_id=pid,
                       request=_Request({"release_notes": notes, **based}))


def _code(answer: Any) -> str:
    if not isinstance(answer, HTTPException):
        return "ok"
    detail = answer.detail
    return str(detail.get("code") or detail.get("message") if isinstance(detail, dict) else detail)


async def _own(user: Any, pid: str) -> dict[str, Any]:
    """:data:`LARGE` with the id of the package, because a save never changes it."""
    found = await _call(user, packages.get_package, package_id=pid)
    return {**LARGE, "id": found["package"]["manifest"]["id"]}


async def _busy_company(user: Any, pid: str, until: float, said: Counter[str]) -> None:
    """A: one worker saves and publishes, and two workers check the folder."""
    doc = await _own(user, pid)
    folder = split_folder(doc, FILES[0])

    async def ship() -> None:
        sha, turn = None, 0
        while time.monotonic() < until:
            turn += 1
            doc["purpose"] = f"Round {turn}."
            said[f"draft {_code(await _draft(user, pid, doc))}"] += 1
            put = await _call(user, packages.save_draft_files, package_id=pid,
                              request=_Request(FILES[turn % 2]), based_on=sha)
            said[f"files {_code(put)}"] += 1
            if not isinstance(put, HTTPException):
                sha = put["draft_files_sha256"]
            out = await _publish(user, pid, f"Round {turn}.", files_based_on=sha)
            said[f"publish {_code(out)}"] += 1

    async def check() -> None:
        while time.monotonic() < until:
            out = await _call(user, packages.check_folder, request=_Request({"files": folder}))
            said[f"check {_code(out)}"] += 1

    await asyncio.gather(ship(), check(), check())


async def _light_company(user: Any, pid: str, done: asyncio.Event) -> list[float]:
    """B: the milliseconds of each light request."""
    took: list[float] = []
    doc = (await _call(user, packages.get_package, package_id=pid))["package"]["manifest"]
    while not done.is_set():
        for turn in (
            lambda: _call(user, packages.list_packages),
            lambda: _call(user, packages.get_package, package_id=pid),
            lambda: _draft(user, pid, {**doc, "purpose": f"Visit round {len(took)}."}),
        ):
            began = time.perf_counter()
            answer = await turn()
            took.append(1000 * (time.perf_counter() - began))
            assert not isinstance(answer, HTTPException), answer.detail
            await asyncio.sleep(0.01)
    return took


def _numbers(name: str, took: list[float]) -> tuple[float, float, float]:
    took = sorted(took)
    out = statistics.median(took), took[int(0.95 * (len(took) - 1))], took[-1]
    print(f"\n{name}: {len(took)} requests, median {out[0]:.0f} ms, p95 {out[1]:.0f} ms, "
          f"worst {out[2]:.0f} ms")
    return out


async def _measure(world: Any, seconds: float) -> tuple[list[float], list[float], Counter[str]]:  # noqa: F811
    """The requests of B with no other company, then beside A."""
    ana, dan = _user("ana", world.a), _user("dan", world.b)
    big, small = await _create(ana), await _create(dan)
    await _call(ana, packages._catalog)  # its first read imports the tools, once for a process
    quiet = asyncio.Event()
    asyncio.get_running_loop().call_later(seconds / 4, quiet.set)
    alone = await _light_company(dan, small, quiet)
    said: Counter[str] = Counter()
    done = asyncio.Event()
    light = asyncio.create_task(_light_company(dan, small, done))
    try:
        await _busy_company(ana, big, time.monotonic() + seconds, said)
    finally:
        done.set()
    return alone, await light, said


def test_r8_a_the_largest_app_of_one_company_does_not_hold_another(world) -> None:  # noqa: F811
    with capture_logs() as logs:
        alone, beside, said = _run(world, lambda: _measure(world, SECONDS))
    _numbers("B alone", alone)
    median, p95, worst = _numbers("B beside A", beside)
    print("A:", dict(said))
    for e in logs:
        if e["event"].startswith("studio.app_check"):
            print({k: v for k, v in e.items() if k not in ("org", "log_level")})
    lines = [e for e in logs if e["event"] == "studio.app_check"]
    # A did real work, each check of it ran in a child, and one ran at a time.
    assert min(said[f"{step} ok"] for step in ("draft", "files", "publish", "check")) >= 1, said
    assert {e["step"] for e in lines} >= {"manifest", "files", "publishable", "join"}
    assert {e["org"] for e in lines} == {world.a}, "a small app of B starts no child"
    # The bounds are wide, because a CI box is slow. The report of the task has the numbers.
    assert len(beside) >= 20
    assert median < 500 and p95 < 1_500 and worst < 4_000, (median, p95, worst)


def test_r8_b_a_large_app_of_b_gets_a_slot_at_once(world) -> None:  # noqa: F811
    async def go() -> tuple[Any, Counter[str], list[Any]]:
        ana, dan = _user("ana", world.a), _user("dan", world.b)
        big, other = await _create(ana), await _create(dan)
        said: Counter[str] = Counter()
        doc = await _own(dan, other)
        busy = asyncio.create_task(_busy_company(ana, big, time.monotonic() + 6, said))
        while not studio_child._SLOTS.running.get(world.a):
            assert not busy.done(), said
            await asyncio.sleep(0.01)
        with capture_logs() as logs:
            answer = await _draft(dan, other, doc)
        await busy
        return answer, said, logs

    answer, said, logs = _run(world, go)
    assert not isinstance(answer, HTTPException), answer.detail
    lines = [e for e in logs if e["event"] == "studio.app_check" and e["org"] == world.b]
    assert {e["result"] for e in lines} == {"ok"}
    assert max(e["wait_ms"] for e in lines) < 500, lines
    assert said["draft ok"] >= 1


@pytest.mark.parametrize(("body", "code", "status"), [
    ("import sys; sys.exit(71)", "app_check_too_large", 422),
    ("import os; os._exit(9)", "app_check_stopped", 503),
])
def test_r8_c_a_dead_child_saves_nothing_and_the_gateway_goes_on(
        world, monkeypatch, body: str, code: str, status: int) -> None:  # noqa: F811
    real = studio_child._argv

    async def go() -> None:
        ana, dan = _user("ana", world.a), _user("dan", world.b)
        pid, small = await _create(ana), await _create(dan)
        doc = await _own(ana, pid)
        before = await _call(ana, packages.get_package, package_id=pid)
        monkeypatch.setattr(studio_child, "_argv", lambda _step: [sys.executable, "-c", body])
        for call in (lambda: _draft(ana, pid, doc),
                     lambda: _call(ana, packages.save_draft_files, package_id=pid,
                                   request=_Request(FILES[0]))):
            out = await call()
            assert isinstance(out, HTTPException) and out.status_code == status, out
            assert _code(out) == code and "nothing was saved" in str(out.detail), out.detail
            assert ("Retry-After" in (out.headers or {})) is (status == 503)
        assert _stored(world, pid) == (None, None)
        assert await _call(ana, packages.get_package, package_id=pid) == before
        assert not isinstance(await _call(dan, packages.get_package, package_id=small),
                              HTTPException)
        monkeypatch.setattr(studio_child, "_argv", real)
        assert _code(await _draft(ana, pid, doc)) == "ok"
        assert studio_child._SLOTS.running == {}

    _run(world, go)


def test_r8_d_a_write_that_waits_for_a_lock_stops(world, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(store, "WRITE_LOCK_WAIT_MS", 300)

    async def go() -> tuple[Any, Any, float]:
        ana = _user("ana", world.a)
        pid = await _create(ana)
        doc = (await _call(ana, packages.get_package, package_id=pid))["package"]["manifest"]
        with world.p.admin_engine.connect() as c, c.begin():
            c.execute(text("SELECT 1 FROM apps WHERE id = CAST(:i AS uuid) FOR UPDATE"), {"i": pid})
            began = time.monotonic()
            held = await asyncio.wait_for(_draft(ana, pid, {**doc, "purpose": "Later."}), 20)
            took = time.monotonic() - began
        return held, await _draft(ana, pid, {**doc, "purpose": "Now."}), took

    held, after, took = _run(world, go)
    assert isinstance(held, HTTPException) and held.status_code == 503, held
    assert _code(held) == "store_busy" and took < 10
    assert _code(after) == "ok"
