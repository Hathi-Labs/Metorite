"""CIV-4e-2 (task 4499): each pytest-xdist worker gets its own R8 databases.

pr-check runs each unit shard under ``-n 4 --dist loadfile``. The R8 suites
share the databases of TENANT_LADDER_DATABASE_URL and
CUSTOMER_CONSOLE_DATABASE_URL, file after file. ``tests/conftest.py`` points
each worker at ``<database>_<worker id>`` on the same server, before any test
module reads a DSN. This file fences that rewrite.

The last test is R8: it creates a worker database on a real server.
"""
from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest
import yaml

from tests import conftest as conf
from tests.unit import _r8_lists as r8_lists

_ROOT = Path(__file__).resolve().parents[2]
_TENANT = "postgresql+psycopg://acb:acb@127.0.0.1:5434/acb_tenant"
_CONSOLE = "postgresql+psycopg://cc:cc@127.0.0.1:5433/cc_platform"


class _Creates:
    """A fake CREATE that records each call, and can fail."""

    def __init__(self, fail_on: str | None = None) -> None:
        self.calls: list[tuple[str, str]] = []
        self.fail_on = fail_on

    def __call__(self, base: str, dsn: str) -> None:
        self.calls.append((base, dsn))
        if self.fail_on and self.fail_on in dsn:
            raise RuntimeError("the server said no")


def _env(**extra: str) -> dict[str, str]:
    return {"TENANT_LADDER_DATABASE_URL": _TENANT,
            "CUSTOMER_CONSOLE_DATABASE_URL": _CONSOLE,
            "_ACB_TENANT_LADDER_URL_AT_LAUNCH": _TENANT, **extra}


def test_outside_a_worker_nothing_changes() -> None:
    env = _env()
    create = _Creates()
    assert conf.point_the_worker_at_its_own_databases(env, create) == {}
    assert env == _env()
    assert create.calls == []


def test_a_worker_gets_its_own_pair_on_the_same_server() -> None:
    env = _env(PYTEST_XDIST_WORKER="gw2")
    create = _Creates()
    conf.point_the_worker_at_its_own_databases(env, create)
    tenant = "postgresql+psycopg://acb:acb@127.0.0.1:5434/acb_tenant_gw2"
    console = "postgresql+psycopg://cc:cc@127.0.0.1:5433/cc_platform_gw2"
    assert env["TENANT_LADDER_DATABASE_URL"] == tenant
    assert env["CUSTOMER_CONSOLE_DATABASE_URL"] == console
    # The launch snapshot that the gates read follows the worker too. The
    # controller's value of the shared database must not survive.
    assert env["_ACB_TENANT_LADDER_URL_AT_LAUNCH"] == tenant
    assert sorted(create.calls) == sorted([(_TENANT, tenant), (_CONSOLE, console)])


def test_a_second_import_adds_no_second_suffix() -> None:
    """A second import of the conftest, or a pytest that a test starts in a
    subprocess, inherits the worker id and the rewritten DSNs."""
    env = _env(PYTEST_XDIST_WORKER="gw0")
    conf.point_the_worker_at_its_own_databases(env, _Creates())
    after_first = dict(env)
    create = _Creates()
    assert conf.point_the_worker_at_its_own_databases(env, create) == {}
    assert env == after_first
    assert create.calls == []
    assert env[conf.XDIST_DONE] == "gw0"


def test_an_unset_dsn_stays_unset_so_its_suites_skip_as_before() -> None:
    env = {"PYTEST_XDIST_WORKER": "gw1", "CUSTOMER_CONSOLE_DATABASE_URL": _CONSOLE}
    create = _Creates()
    conf.point_the_worker_at_its_own_databases(env, create)
    assert "TENANT_LADDER_DATABASE_URL" not in env
    assert "_ACB_TENANT_LADDER_URL_AT_LAUNCH" not in env
    assert env["CUSTOMER_CONSOLE_DATABASE_URL"].endswith("/cc_platform_gw1")
    assert len(create.calls) == 1


def test_a_failed_create_leaves_the_environment_as_it_was() -> None:
    """A worker that quietly kept the shared pair would race the others."""
    env = _env(PYTEST_XDIST_WORKER="gw3")
    before = dict(env)
    with pytest.raises(RuntimeError, match="the server said no"):
        conf.point_the_worker_at_its_own_databases(env, _Creates(fail_on="cc_platform"))
    assert env == before


@pytest.mark.parametrize("worker", ["gw0; DROP", "main", "gw", 'gw1"'])
def test_a_worker_id_that_is_not_an_xdist_id_is_refused(worker: str) -> None:
    with pytest.raises(RuntimeError, match="not a pytest-xdist id"):
        conf.worker_database_urls(_env(PYTEST_XDIST_WORKER=worker))


def test_the_driver_and_the_password_stay() -> None:
    env = {"PYTEST_XDIST_WORKER": "gw0",
           "CUSTOMER_CONSOLE_DATABASE_URL": "postgresql+asyncpg://u:p%40ss@db:6000/cc"}
    got = conf.worker_database_urls(env)
    assert got == {"CUSTOMER_CONSOLE_DATABASE_URL": "postgresql+asyncpg://u:p%40ss@db:6000/cc_gw0"}


def test_the_rewrite_runs_before_the_launch_snapshots() -> None:
    """The snapshots copy the DSNs that the R8 gates read. The rewrite must
    come first, at import, and not in a hook that runs after collection."""
    src = (_ROOT / "tests" / "conftest.py").read_text(encoding="utf-8")
    call = src.index("\npoint_the_worker_at_its_own_databases()\n")
    assert call < src.index('os.environ.setdefault("_ACB_DATABASE_URL_AT_LAUNCH"')
    assert call < src.index('"_ACB_TENANT_LADDER_URL_AT_LAUNCH",\n')


def test_pr_check_runs_each_shard_under_xdist_by_file() -> None:
    """`loadfile` keeps a file on one worker. The per-worker pair is safe only
    with it: one file's tests share a schema, module state and an order."""
    wf = yaml.safe_load((_ROOT / ".github/workflows/pr-check.yml").read_text(encoding="utf-8"))
    run = next(s["run"] for s in wf["jobs"]["test"]["steps"]
               if s.get("name") == "Run unit tests (this shard)")
    assert "-n 4 --dist loadfile" in run


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_xdist_worker_databases.py" in r8_lists.must_run()


def test_a_worker_database_is_made_once_on_a_real_server() -> None:
    """R8. The CREATE runs on a real server, a second call is a no-op, and the
    worker database is empty. The test drops what it made."""
    base = os.environ.get("TENANT_LADDER_DATABASE_URL", "").strip()
    if not base:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset — R8 needs a real Postgres")
    from sqlalchemy import create_engine, text
    from sqlalchemy.pool import NullPool

    worker = f"gw{uuid.uuid4().int % 900 + 100}"
    dsn = conf.worker_database_urls({"PYTEST_XDIST_WORKER": worker,
                                     "TENANT_LADDER_DATABASE_URL": base})[
        "TENANT_LADDER_DATABASE_URL"]
    name = dsn.rsplit("/", 1)[1].split("?", 1)[0]
    admin = create_engine(base, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    try:
        conf.create_worker_database(base, dsn)
        conf.create_worker_database(base, dsn)
        with admin.connect() as c:
            assert c.execute(text("SELECT count(*) FROM pg_database WHERE datname = :d"),
                             {"d": name}).scalar_one() == 1
        made = create_engine(dsn, poolclass=NullPool)
        try:
            with made.connect() as c:
                assert c.execute(text(
                    "SELECT count(*) FROM information_schema.tables "
                    "WHERE table_schema = 'public'")).scalar_one() == 0
        finally:
            made.dispose()
    finally:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        admin.dispose()
