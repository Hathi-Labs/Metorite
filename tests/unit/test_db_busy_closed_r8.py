"""A connection that closed before the write is "busy", on a real database (task 6737).

asyncpg raises `InterfaceError` for a closed connection AND for a mistake in our
code. `test_db_busy.py` builds its errors by hand, so it cannot see which of the
two the driver raises. This file closes a real connection, and it makes the
mistake on a real connection.

Mutations that these tests catch (R7): drop the `InterfaceError` branch of
`db_busy.is_db_unavailable`. Accept each `InterfaceError`. Read a fragment such
as "connection" in place of the whole text.
"""

from __future__ import annotations

import asyncio
import os

import asyncpg
import pytest
from acb_common import db_busy
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

_DSN = os.environ.get("TENANT_LADDER_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not _DSN, reason="needs TENANT_LADDER_DATABASE_URL")


@pytest.fixture(autouse=True)
def _clean():
    db_busy.reset()
    yield
    db_busy.reset()


def _url() -> str:
    url = make_url(_DSN).set(drivername="postgresql+asyncpg", query={})
    return url.render_as_string(hide_password=False)


async def _raised(work) -> BaseException:
    engine = create_async_engine(_url(), poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
            driver = (await conn.get_raw_connection()).driver_connection
            with pytest.raises(Exception) as caught:
                await work(conn, driver)
            if driver.is_closed():
                await conn.invalidate()  # The rollback of a closed connection raises too.
            return caught.value
    finally:
        await engine.dispose()


async def _closed_then_write(conn, driver) -> None:
    driver.terminate()
    assert driver.is_closed()
    await conn.execute(text("CREATE TEMP TABLE never_made (n int)"))


async def _closed_under_a_statement(conn, driver) -> None:
    statement = await driver.prepare("SELECT 1")
    driver.terminate()
    await statement.fetch()


async def _two_at_once(conn, driver) -> None:
    first = asyncio.ensure_future(driver.execute("SELECT pg_sleep(0.3)"))
    await asyncio.sleep(0.05)
    try:
        await driver.execute("SELECT 1")
    finally:
        await first


def _driver_error(exc: BaseException) -> BaseException:
    return next(e for e in db_busy._chain(exc) if type(e).__module__.startswith("asyncpg"))


@pytest.mark.parametrize("work", [_closed_then_write, _closed_under_a_statement])
def test_a_closed_connection_is_busy(work) -> None:
    exc = asyncio.run(_raised(work))
    assert type(_driver_error(exc)) is asyncpg.exceptions.InterfaceError
    assert db_busy.is_db_unavailable(exc)


def test_two_queries_at_once_stay_a_mistake_of_our_code() -> None:
    exc = asyncio.run(_raised(_two_at_once))
    assert type(_driver_error(exc)) is asyncpg.exceptions.InterfaceError
    assert "another operation is in progress" in str(exc)
    assert not db_busy.is_db_unavailable(exc)


@pytest.mark.parametrize("work, status", [(_closed_then_write, 503), (_two_at_once, 500)])
def test_the_gateway_answers_each_one(work, status) -> None:
    from gateway.main import _db_unavailable

    app = FastAPI()
    app.add_exception_handler(Exception, _db_unavailable)

    @app.get("/write")
    async def _write() -> None:
        raise await _raised(work)

    answer = TestClient(app, raise_server_exceptions=False).get("/write")
    assert answer.status_code == status
