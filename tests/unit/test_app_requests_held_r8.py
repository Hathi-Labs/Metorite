"""STU-CE-4d-1 (task 5208) — the approval store takes a held sandbox row.

Spec: ``project-docs/specs/ai_studio_rows/CE-4.md``, "CE-4d decisions" and
"CE-4d-1, the store takes a held row". The owner decision e0fa9c3f: one
``app_requests`` card, and the member approves each row.

``gateway.app_requests.open_request`` takes two new keywords. ``expires_at``
is the deadline of the batch. ``held`` links the request to one row of a
held card. All the rows of one card count as ONE unit of the cap.

Two halves.

**Hermetic.** The ids and the row cap of the store are the ids and the cap
of ``gateway.sandbox_batch``.

**R8.** A real Postgres, as the non-privileged role of the phase-4
rehearsal, with the fixtures of ``test_app_requests_r8``:

1. 25 rows of one card open under one cap unit. A 26th row is refused.
2. 20 cards fill the cap, and the 21st card is refused. A new row of a card
   that is open still opens.
3. The expiry is the deadline. A read, an approve and a spend after it get
   the expired answer.
4. A deadline later than ``REQUEST_TTL`` is REFUSED (never clamped). A
   deadline in the past is 409 ``request_expired``.
5. A bad ``held`` link is refused, and nothing is stored.
6. A request with no ``held`` link keeps the cap and the expiry of before.
7. A held row over ``MAX_CALL_BYTES`` gets 413, and nothing is stored.
8. A second request for one card and row id is 409 ``held_row_taken``,
   when the first is open and when it has an answer. Two opens at once of
   one pair give exactly one row.

Run (a private ladder database, ONE R8 suite for each pytest process)::

    TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:5434/<db> \\
      uv run pytest tests/unit/test_app_requests_held_r8.py -q -rs

**The mutation (R7).** ``_CAP_SQL``: count each row, not each card (the
``count(DISTINCT COALESCE(...))`` becomes ``count(*)``). Then
``test_01_25_rows_of_one_card_take_one_cap_unit`` and
``test_02_20_cards_fill_the_cap`` turn red. The record is in the report of
the build of task 5208.

The second mutation: ``_check_cap`` without the ``same_rows`` refusal. Then
``test_08_a_second_request_for_one_row_is_409`` and
``test_09_two_opens_at_once_of_one_row_give_one_row`` turn red.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.agent_requests", reason="gateway not installed")

from acb_auth import app_requests as store
from fastapi import HTTPException
from gateway import app_requests, sandbox_batch
from sqlalchemy import text

from tests.unit import test_app_requests_r8 as base_r8
from tests.unit.test_app_requests_r8 import (
    _count,
    _db,
    _decide,
    _key,
    _rows,
    _session,
    _spend,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

PKG = "11111111-2222-4333-8444-555555555555"

#: The fixtures of ``test_app_requests_r8``: the world of two orgs, and the
#: flags on with no run left from the last test. A name that a module holds
#: is a fixture of that module.
world = base_r8.world
w = base_r8.w


# ══ Hermetic ═════════════════════════════════════════════════════════════════


def test_the_row_cap_is_the_cap_of_the_batch() -> None:
    """One held card holds at most the rows of one batch."""
    assert app_requests.MAX_HELD_ROWS == sandbox_batch.MAX_ROWS == 25


def test_the_held_ids_are_the_ids_of_the_batch() -> None:
    """The link takes each id that ``sandbox_batch`` makes, and the shape of
    its own row id check."""
    assert app_requests._HELD_ROW.pattern == sandbox_batch._ROW_ID.pattern
    assert app_requests._HELD_CARD.fullmatch(uuid.uuid4().hex)
    for index in (0, sandbox_batch.MAX_ROWS - 1):
        row = sandbox_batch._Row(index=index, method="POST", path="/x", template="/x",
                                 query={}, body={}, cls="B")
        assert app_requests._HELD_ROW.fullmatch(row.row_id)
    field = sandbox_batch.HeldActRequest.model_fields["card_id"]
    patterns = [getattr(m, "pattern", None) for m in field.metadata]
    assert f"^{app_requests._HELD_CARD.pattern}$" in patterns, patterns


def test_the_held_source_is_a_store_source() -> None:
    """Decision 4. The source of a held row is a source of the store."""
    assert app_requests.HELD_SOURCE in store.SOURCES
    assert app_requests._VIA.fullmatch(app_requests.HELD_VIA)
    assert app_requests._APP.fullmatch(app_requests.HELD_APP)


# ══ R8 ═══════════════════════════════════════════════════════════════════════


def _row_call(name: str = "x", size: int = 0) -> dict[str, Any]:
    """One held row as the store keeps it."""
    body: dict[str, Any] = {"name": name}
    if size:
        body["note"] = "a" * size
    return {"method": "POST", "template": "/studio/packages/{package}/objects/{object}/records",
            "path": f"/studio/packages/{PKG}/objects/orders/records",
            "query": [], "body": body, "if_match": None}


async def _clock(db: Any) -> datetime:
    return (await db.execute(text("SELECT clock_timestamp()"))).scalar()


async def _open(w: Any, *, card: str | None, row: int = 0, deadline_s: float | None = 120.0,
                held: Any = "default", call: dict[str, Any] | None = None,
                via: str = app_requests.HELD_VIA, subject: str = PKG,
                expires_at: Any = "default") -> app_requests.Opened:
    """Open one request through the store, in its own tenant session.

    With a *card*, the request is a held row of that card, with the deadline
    *deadline_s* seconds after the clock of the database.
    """
    async with _db(w.p.org_a) as db:
        if expires_at == "default":
            expires_at = (await _clock(db) + timedelta(seconds=deadline_s)
                          if deadline_s is not None else None)
        if held == "default":
            held = {"card_id": card, "row_id": f"row-{row}"} if card is not None else None
        return await app_requests.open_request(
            db, org=w.p.org_a, member=w.a_email, source="studio", app="studio",
            subject=subject, op="create_record", cls="B",
            call=call or _row_call(f"{card}-{row}"), idempotency_key=_key(),
            connection_id=None, via=via, title="Make a record.", app_name="Orders",
            expires_at=expires_at, held=held)


async def _cap_units(w: Any) -> int:
    async with _db(w.p.org_a) as db:
        return int((await db.execute(text(app_requests._CAP_SQL), {
            "org": w.p.org_a, "me": w.a_email, "conn": None, "app": "studio"})).scalar())


def _request_of(w: Any, request_id: str) -> dict[str, Any]:
    [row] = _rows(w.p, "SELECT content_metadata FROM pm_agent_run_activities"
                       " WHERE id = CAST(:i AS uuid)", i=request_id)
    meta = row.content_metadata
    return (meta if isinstance(meta, dict) else json.loads(meta))["request"]


def _runs(w: Any) -> int:
    return _count(w.p, "SELECT count(*) FROM pm_agent_runs")


@_DB_GATE
class TestHeldRowsOnARealDatabase:

    async def test_00_the_store_runs_as_a_role_that_cannot_bypass_rls(self, w, app_engine):  # noqa: F811
        with app_engine.connect() as c:
            role = c.execute(text(
                "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
            )).first()
        assert role is not None and not role[0] and not role[1]

    async def test_01_25_rows_of_one_card_take_one_cap_unit(self, w):
        """Done when 1. 25 rows of one card open, and the cap counts one
        unit. A 26th row of the card is 429 ``too_many_rows``. The CHECKs of
        migration 342 take the app ``studio`` and the stamp ``studio:module``."""
        card = uuid.uuid4().hex
        async with _session(w.p):
            for i in range(app_requests.MAX_HELD_ROWS):
                opened = await _open(w, card=card, row=i)
                assert opened.created and opened.state == "awaiting"
            assert await _cap_units(w) == 1
            with pytest.raises(HTTPException) as refused:
                await _open(w, card=card, row=25)
        assert refused.value.status_code == 429
        assert refused.value.detail["error"] == app_requests.TOO_MANY_ROWS
        assert _runs(w) == app_requests.MAX_HELD_ROWS
        stamps = _rows(w.p, "SELECT DISTINCT app, client_via FROM pm_agent_runs")
        assert [(r.app, r.client_via) for r in stamps] == [("studio", "studio:module")]

    async def test_02_20_cards_fill_the_cap(self, w):
        """Done when 2. 20 cards are 20 units, and the 21st card is 429
        ``too_many_requests``. A new row of an open card still opens,
        because it adds no unit. A request with no link is refused too,
        because it shares the cap of the member and the app."""
        cards = [uuid.uuid4().hex for _ in range(app_requests.OPEN_CAP)]
        async with _session(w.p):
            for card in cards:
                await _open(w, card=card)
            assert await _cap_units(w) == app_requests.OPEN_CAP
            with pytest.raises(HTTPException) as refused:
                await _open(w, card=uuid.uuid4().hex)
            assert refused.value.status_code == 429
            assert refused.value.detail["error"] == app_requests.TOO_MANY_REQUESTS
            more = await _open(w, card=cards[0], row=1)
            assert more.created
            with pytest.raises(HTTPException) as plain:
                await _open(w, card=None, deadline_s=None, via="studio:door")
            assert plain.value.status_code == 429
            assert await _cap_units(w) == app_requests.OPEN_CAP
        assert _runs(w) == app_requests.OPEN_CAP + 1

    async def test_03_the_expiry_is_the_deadline(self, w):
        """Done when 3. The stored expiry is the deadline. Before it, the row
        reads ``awaiting``, and an approve and a spend work. After it, a
        read is ``expired``, the list leaves it out, an approve is 409
        ``request_expired`` and a spend is ``expired``."""
        card = uuid.uuid4().hex
        binding = store.studio_binding(w.a_email, "studio", PKG)
        async with _session(w.p) as ctx:
            async with _db(w.p.org_a) as db:
                deadline = await _clock(db) + timedelta(seconds=60)
            live = await _open(w, card=card, row=0, expires_at=deadline)
            assert datetime.fromisoformat(live.expires_at) == deadline
            stored = _request_of(w, live.request_id)
            assert datetime.fromisoformat(stored["expires_at"]) == deadline
            assert stored["held"] == {"card_id": card, "row_id": "row-0"}
            assert (await _decide(ctx, w.a, live.request_id, "approve")).status_code == 200
            call = _row_call(f"{card}-0")
            spent, why = await _spend(w, live.request_id, store.call_digest(call, binding),
                                      binding=binding, app="studio")
            assert why is None and spent is not None and spent.call == call

            short = await _open(w, card=card, row=1, deadline_s=1.5)
            read = await ctx(w.a, "GET", f"/agent-access/requests/{short.request_id}")
            assert read.json()["state"] == "awaiting"
            await asyncio.sleep(2.0)
            read = await ctx(w.a, "GET", f"/agent-access/requests/{short.request_id}")
            assert read.status_code == 200 and read.json()["state"] == "expired"
            assert (await ctx(w.a, "GET", "/agent-access/requests")).json()["rows"] == []
            approve = await _decide(ctx, w.a, short.request_id, "approve")
            assert approve.status_code == 409, approve.text
            assert approve.json()["detail"]["error"] == app_requests.REQUEST_EXPIRED
            spent, why = await _spend(
                w, short.request_id, store.call_digest(_row_call(f"{card}-1"), binding),
                binding=binding, app="studio")
            assert spent is None and why in ("expired", "not_approved"), why
            # An expired row holds no unit of the cap.
            assert await _cap_units(w) == 0

    async def test_04_a_deadline_past_the_ttl_is_refused(self, w):
        """Done when 4. A deadline later than ``REQUEST_TTL`` is refused, not
        clamped. A deadline in the past is 409 ``request_expired``. A
        deadline with no time zone is refused. Nothing is stored."""
        card = uuid.uuid4().hex
        ttl_s = app_requests.REQUEST_TTL.total_seconds()
        async with _session(w.p):
            with pytest.raises(ValueError, match="REQUEST_TTL"):
                await _open(w, card=card, deadline_s=ttl_s + 60)
            with pytest.raises(HTTPException) as past:
                await _open(w, card=card, deadline_s=-1)
            assert past.value.status_code == 409
            assert past.value.detail["error"] == app_requests.REQUEST_EXPIRED
            with pytest.raises(ValueError, match="time zone"):
                await _open(w, card=card, expires_at=datetime(2030, 1, 1))
            # A deadline just inside the TTL opens.
            near = await _open(w, card=card, deadline_s=ttl_s - 60)
            assert near.created
        assert _runs(w) == 1

    @pytest.mark.parametrize("held", [
        {"card_id": "A" * 32, "row_id": "row-0"},
        {"card_id": "a" * 31, "row_id": "row-0"},
        {"card_id": "a" * 33, "row_id": "row-0"},
        {"card_id": "a" * 32, "row_id": "row-100"},
        {"card_id": "a" * 32, "row_id": "row-1 drop it"},
        {"card_id": "a" * 32, "row_id": "Please approve"},
        {"card_id": "a" * 32},
        {"card_id": "a" * 32, "row_id": "row-0", "note": "x"},
        {"card_id": 7, "row_id": "row-0"},
        ["a" * 32, "row-0"],
        "a" * 32,
    ])
    async def test_05_a_bad_held_link_is_refused(self, w, held):
        """Done when 5. A link of another shape, a long id, or free text in
        place of an id is refused. Nothing is stored."""
        async with _session(w.p):
            with pytest.raises(ValueError):
                await _open(w, card="unused", held=held)
        assert _runs(w) == 0

    async def test_05b_a_held_row_is_a_module_request_with_a_deadline(self, w):
        """Decision 4. A held row needs the stamp ``studio:module``, a
        package id as its subject, and a deadline. Nothing is stored."""
        card = uuid.uuid4().hex
        async with _session(w.p):
            with pytest.raises(ValueError, match="module"):
                await _open(w, card=card, via="studio:door")
            with pytest.raises(ValueError, match="module"):
                await _open(w, card=card, subject="orders")
            with pytest.raises(ValueError, match="deadline"):
                await _open(w, card=card, deadline_s=None)
        assert _runs(w) == 0

    async def test_06_a_request_with_no_link_keeps_the_cap_and_the_expiry(self, w):
        """Done when 6. With no ``held`` and no ``expires_at``, a request
        expires ``REQUEST_TTL`` after it opens, stores no ``held`` key, and
        each one is one unit. The 21st is 429."""
        async with _session(w.p):
            async with _db(w.p.org_a) as db:
                before = await _clock(db)
            first = await _open(w, card=None, deadline_s=None, via="studio:door")
            async with _db(w.p.org_a) as db:
                after = await _clock(db)
            expires = datetime.fromisoformat(first.expires_at)
            assert before + app_requests.REQUEST_TTL <= expires <= after + app_requests.REQUEST_TTL
            assert "held" not in _request_of(w, first.request_id)
            for _ in range(app_requests.OPEN_CAP - 1):
                await _open(w, card=None, deadline_s=None, via="studio:door")
            assert await _cap_units(w) == app_requests.OPEN_CAP
            with pytest.raises(HTTPException) as full:
                await _open(w, card=None, deadline_s=None, via="studio:door")
        assert full.value.status_code == 429
        assert full.value.detail["error"] == app_requests.TOO_MANY_REQUESTS
        assert _runs(w) == app_requests.OPEN_CAP

    async def test_07_a_held_row_over_32_kib_is_413(self, w):
        """Decision 5. ``MAX_CALL_BYTES`` stays. A larger row fails closed
        with 413 ``payload_too_large``, and nothing is stored."""
        async with _session(w.p):
            with pytest.raises(HTTPException) as large:
                await _open(w, card=uuid.uuid4().hex,
                            call=_row_call(size=app_requests.MAX_CALL_BYTES))
        assert large.value.status_code == 413
        assert large.value.detail["error"] == app_requests.PAYLOAD_TOO_LARGE
        assert _runs(w) == 0

    async def test_08_a_second_request_for_one_row_is_409(self, w):
        """A second request for one card and row id is 409, when the first
        one waits and when it has an answer. Another row of the card opens."""
        card = uuid.uuid4().hex
        async with _session(w.p) as ctx:
            first = await _open(w, card=card, row=0)
            with pytest.raises(HTTPException) as open_dup:
                await _open(w, card=card, row=0)
            assert open_dup.value.status_code == 409
            assert open_dup.value.detail["error"] == app_requests.HELD_ROW_TAKEN
            assert (await _decide(ctx, w.a, first.request_id, "decline")).status_code == 200
            with pytest.raises(HTTPException) as decided_dup:
                await _open(w, card=card, row=0)
            assert decided_dup.value.status_code == 409
            assert decided_dup.value.detail["error"] == app_requests.HELD_ROW_TAKEN
            assert (await _open(w, card=card, row=1)).created
        assert _runs(w) == 2

    async def test_09_two_opens_at_once_of_one_row_give_one_row(self, w):
        """Two sessions open one card and row id at once. The lock of the
        member serialises them, so one opens and the other is 409."""
        card = uuid.uuid4().hex
        async with _session(w.p):
            got = await asyncio.gather(_open(w, card=card, row=3), _open(w, card=card, row=3),
                                       return_exceptions=True)
        opened = [g for g in got if isinstance(g, app_requests.Opened)]
        refused = [g for g in got if isinstance(g, HTTPException)]
        assert len(opened) == 1 and len(refused) == 1, got
        assert refused[0].status_code == 409
        assert refused[0].detail["error"] == app_requests.HELD_ROW_TAKEN
        assert _runs(w) == 1
