"""Task 1856: CI runs the suites that need a real Redis, each worker on its own store.

CI starts one Redis 7 and sets R8_REDIS_URL. ``tests/conftest.py`` points each
variable of R8_REDIS_VARS at one numbered store of that server. The suites run
FLUSHDB, so a shared store would lose the keys of another worker.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tests import conftest as conf

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
import affected_tests  # noqa: E402
import ci_unit_guard as guard  # noqa: E402

_BASE = "redis://127.0.0.1:6380/1"
#: Joined, so that this file names no variable and stays out of the R8 list.
_LINK = "LINK_R8" + "_REDIS_URL"


def _point(**env: str) -> dict[str, str]:
    conf.point_the_redis_suites_at_their_own_store(env)
    return env


def test_with_no_server_nothing_changes() -> None:
    by_hand = {conf.R8_REDIS_VARS[0]: "redis://127.0.0.1:7000/3", "PYTEST_XDIST_WORKER": "gw1"}
    assert _point(**by_hand) == by_hand


def test_a_serial_run_takes_the_store_of_the_url() -> None:
    env = _point(R8_REDIS_URL=_BASE)
    assert {env[v] for v in conf.R8_REDIS_VARS} == {_BASE}
    assert _LINK not in env


def test_each_worker_takes_its_own_store_and_no_worker_takes_store_0() -> None:
    urls = [_point(R8_REDIS_URL=_BASE, PYTEST_XDIST_WORKER=f"gw{n}")[conf.R8_REDIS_VARS[0]]
            for n in range(14)]
    assert urls == [f"redis://127.0.0.1:6380/{n}" for n in range(2, 16)]


def test_a_worker_does_not_keep_the_store_of_its_controller() -> None:
    controller = _point(R8_REDIS_URL=_BASE)
    env = _point(**controller, PYTEST_XDIST_WORKER="gw0")
    assert {env[v] for v in conf.R8_REDIS_VARS} == {"redis://127.0.0.1:6380/2"}
    assert _point(**env) == env, "a pytest that a test starts must keep the store of the worker"


@pytest.mark.parametrize("env", [
    {"R8_REDIS_URL": "redis://127.0.0.1:6380/0"},
    {"R8_REDIS_URL": "redis://127.0.0.1:6380"},
    {"R8_REDIS_URL": "127.0.0.1:6380/1"},
    {"R8_REDIS_URL": _BASE, "PYTEST_XDIST_WORKER": "gw14"},
    {"R8_REDIS_URL": _BASE, "PYTEST_XDIST_WORKER": "main"},
], ids=["store-0", "no-store", "no-scheme", "past-the-last-store", "bad-worker"])
def test_a_store_that_another_run_could_clear_is_refused(env: dict[str, str]) -> None:
    before = dict(env)
    with pytest.raises(RuntimeError):
        conf.point_the_redis_suites_at_their_own_store(env)
    assert env == before


def test_conftest_points_the_suites_when_pytest_loads_it() -> None:
    env = {k: v for k, v in os.environ.items()
           if k not in {*affected_tests.R8_VARS, *conf.R8_REDIS_VARS, conf.XDIST_DONE}}
    env |= {"R8_REDIS_URL": _BASE, "PYTEST_XDIST_WORKER": "gw3"}
    code = f"import os, tests.conftest; print(os.environ[{conf.R8_REDIS_VARS[0]!r}])"
    out = subprocess.run([sys.executable, "-c", code], cwd=_ROOT, env=env, timeout=120,
                         capture_output=True, text=True, encoding="utf-8", check=True).stdout
    assert out.split()[-1] == "redis://127.0.0.1:6380/5"


def test_every_redis_variable_of_the_suites_is_in_each_list() -> None:
    """A new variable that a list misses gives a suite that CI skips in silence."""
    found: set[str] = set()
    for p in (_ROOT / "tests" / "unit").glob("*.py"):
        found |= set(re.findall(r"\b[A-Z][A-Z0-9_]*_REDIS_URL\b", p.read_text(encoding="utf-8")))
    found.discard("R8_REDIS_URL")  # the server itself, not a suite
    assert found == set(affected_tests.R8_REDIS_VARS)
    assert {*conf.R8_REDIS_VARS, _LINK} == found
    assert set(guard.R8_VARS) == {*affected_tests.R8_VARS, *found}
    disarmed = json.loads((_ROOT / "tests" / "fences.json").read_text(encoding="utf-8"))["r8"]["disarmed"]
    assert set(guard.DISARMED) == set(disarmed)
    for var in found:
        assert f"{var} unset" in disarmed, var
