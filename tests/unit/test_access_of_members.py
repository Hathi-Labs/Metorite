"""``acb_auth.access.members_with_feature`` with no database (SHARE-3a-1).

It is the batch form of ``resolve_access_in_org``. The R8 twin,
``test_access_of_members_r8.py``, compares the two on real rows. This file holds
the text of the statement, because a second copy of ``_ACCESS_SQL`` drifts.
"""

from __future__ import annotations

import inspect
from typing import Any

import acb_auth.access as access
import pytest
from gateway.package_host import store

from tests.unit import _r8_lists as r8_lists

ORG = "\n       AND u.organization_id = CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"


class _Db:
    """Answers *rows*, and records each statement."""

    def __init__(self, *rows: dict[str, Any]) -> None:
        self.rows, self.calls = rows, []

    async def execute(self, sql: Any, params: dict[str, Any]) -> _Db:
        self.calls.append((str(sql), params))
        return self

    def mappings(self) -> _Db:
        return self

    def all(self) -> tuple[dict[str, Any], ...]:
        return self.rows


def _row(email: str, *perms: str, status: str = "active", **more: Any) -> dict[str, Any]:
    return {
        "email": email,
        "status": status,
        "role_permissions": list(perms),
        "overrides": [],
        "roles": ["x"],
        **more,
    }


def test_the_batch_is_the_access_read_with_three_changes() -> None:
    """Undo the address column, the list and the org. The rest is ``_ACCESS_SQL``."""
    sql = access._ACCESS_OF_MEMBERS_SQL
    assert sql.count(ORG) == 1
    back = sql.replace(ORG, "").replace("lower(u.email) AS email,\n           ", "")
    back = back.replace("= ANY(CAST(:emails AS text[]))", "= :email\n     LIMIT 1")
    assert back == access._ACCESS_SQL
    assert ":org" not in sql


def test_a_changed_access_read_stops_the_import(monkeypatch: pytest.MonkeyPatch) -> None:
    for old, new in (("LIMIT 1", "LIMIT 2"), ("SELECT u.id::text ", "SELECT u.id ")):
        with monkeypatch.context() as m:
            m.setattr(access, "_ACCESS_SQL", access._ACCESS_SQL.replace(old, new))
            with pytest.raises(RuntimeError, match="changed shape"):
                access._access_of_members_sql()


async def test_one_statement_and_the_matcher_of_the_product() -> None:
    db = _Db(
        _row("a@x.test", "feature:studio"),
        _row("b@x.test", "feature:*", overrides=["feature:studio=deny"]),
        _row("c@x.test", overrides=["feature:studio=allow"]),
        _row("d@x.test", "feature:studio", status="suspended"),
        _row("e@x.test", "feature:chat", overrides=["feature:studio=maybe", "=allow"]),
    )
    asked = [" A@x.test ", "a@x.test", "b@x.test", "c@x.test", "d@x.test", "e@x.test", ""]
    assert await access.members_with_feature(db, asked, "studio") == {"a@x.test", "c@x.test"}
    [(_, params)] = db.calls
    assert params == {"emails": [f"{k}@x.test" for k in "abcde"]}
    assert "build_access(" in inspect.getsource(access.members_with_feature)


async def test_no_member_reads_nothing_and_a_long_list_is_refused() -> None:
    db = _Db()
    assert await access.members_with_feature(db, ["", " "], "studio") == frozenset()
    many = [f"p{i}@x.test" for i in range(access.MAX_MEMBERS_AT_ONCE + 1)]
    with pytest.raises(ValueError, match="at most 50"):
        await access.members_with_feature(db, many, "studio")
    assert db.calls == []
    # One page of the audience must fit.
    assert store.AUDIENCE_PAGE <= access.MAX_MEMBERS_AT_ONCE


async def test_a_failed_read_is_never_no_access() -> None:
    class _Broken(_Db):
        async def execute(self, sql: Any, params: dict[str, Any]) -> _Db:
            raise RuntimeError("gone")

    with pytest.raises(RuntimeError, match="gone"):
        await access.members_with_feature(_Broken(), ["a@x.test"], "studio")


def test_the_r8_twin_is_in_the_must_run_list() -> None:
    assert "tests/unit/test_access_of_members_r8.py" in r8_lists.must_run()
