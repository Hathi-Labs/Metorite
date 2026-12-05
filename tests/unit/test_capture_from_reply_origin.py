"""Task 5144: the commitment routes show a mail detail to the mailbox owner only.

The R8 cases are in ``test_capture_from_reply_origin_r8.py``. This file holds
the rules that need no database:

* ``_item_for_viewer`` strips an email origin when the viewer owns no
  mailbox of it, and when the reveal read fails. It fails closed.
* The two routes return a task only through ``_item_for_viewer``.
* The lookup of an existing commitment names the mailbox of the request.
"""
from __future__ import annotations

import contextlib
import inspect
from types import SimpleNamespace
from typing import Any

import pytest
from gateway.routes.tasks import capture_email as ce
from gateway.routes.tasks import item_source as item_source_mod

FULL = {"kind": "email", "account_id": "box-1", "email_id": "m-1",
        "thread_id": "th-1", "subject": "Secret", "from_name": "Owen",
        "from_email": "owen@x.test", "commitment": True}


class _Db:
    """A session whose reveal read gives *rows*, or raises."""

    def __init__(self, rows: list[Any] | None = None, fail: bool = False) -> None:
        self.rows = rows or []
        self.fail = fail
        self.calls: list[dict[str, Any]] = []

    @contextlib.asynccontextmanager
    async def begin_nested(self) -> Any:
        yield self

    async def execute(self, _sql: Any, params: dict[str, Any]) -> Any:
        self.calls.append(params)
        if self.fail:
            raise RuntimeError("the read failed")
        return SimpleNamespace(fetchall=lambda: self.rows)


@pytest.fixture
def item(monkeypatch) -> None:
    def row_to_item(row: Any) -> Any:
        return ce.MyTaskModel.model_construct(id=row["id"], origin=row["origin"])

    monkeypatch.setattr(ce, "_row_to_item", row_to_item)


async def test_a_viewer_who_owns_no_mailbox_reads_the_kind_only(item) -> None:
    db = _Db(rows=[])
    out = await ce._item_for_viewer(db, "rita@x.test", {"id": "t1", "origin": dict(FULL)})
    assert out.origin == {"kind": "email"}
    assert db.calls and db.calls[0]["viewer"] == "rita@x.test"


async def test_a_failed_reveal_leaves_the_kind_only(item) -> None:
    out = await ce._item_for_viewer(
        _Db(fail=True), "owen@x.test", {"id": "t1", "origin": dict(FULL)})
    assert out.origin == {"kind": "email"}


async def test_the_owner_reads_the_full_origin(item) -> None:
    db = _Db(rows=[SimpleNamespace(id="t1", origin=dict(FULL))])
    out = await ce._item_for_viewer(db, "owen@x.test", {"id": "t1", "origin": dict(FULL)})
    assert out.origin == FULL


async def test_no_origin_makes_no_read(item) -> None:
    db = _Db()
    out = await ce._item_for_viewer(db, "rita@x.test", {"id": "t1", "origin": None})
    assert out.origin is None and db.calls == []


def test_the_two_routes_return_a_task_only_through_the_viewer_rule() -> None:
    """Mutation: put ``_row_to_item(existing)`` back in a route -> red."""
    for route in (ce.detect_commitment_from_reply, ce.create_commitment_from_reply):
        source = inspect.getsource(route)
        assert "_row_to_item(" not in source, route.__name__
        assert "_item_for_viewer(" in source, route.__name__
        assert "req.account_id, req.thread_id" in source, route.__name__


async def test_the_lookup_names_the_mailbox(monkeypatch) -> None:
    seen: list[dict[str, Any]] = []

    class Source:
        async def find_by_origin(self, db, uid, key, value, **kw):
            seen.append({"key": key, "value": value, **kw})
            return None

    monkeypatch.setattr(ce, "item_source", lambda: Source())
    await ce._find_existing_commitment(object(), "rita@x.test", "box-2", "th-1")
    assert seen == [{"key": "thread_id", "value": "th-1", "commitment": True,
                     "account_id": "box-2"}]
    # No mailbox means no lookup. It fails closed.
    assert await ce._find_existing_commitment(object(), "r@x", "", "th-1") is None
    assert len(seen) == 1


async def test_find_by_origin_passes_the_mailbox_to_the_arm() -> None:
    calls: list[dict[str, Any]] = []

    class Arm(item_source_mod.ItemSource):
        async def items_by_origin(self, db, uid, key, value, **kw):
            calls.append(kw)
            return []

    await Arm(name="t").find_by_origin(None, "u", "thread_id", "th", account_id="b")
    await Arm(name="t").find_by_origin(None, "u", "email_id", "m")
    # Another call of the seam keeps its exact arguments.
    assert calls[0]["account_id"] == "b" and "account_id" not in calls[1]
