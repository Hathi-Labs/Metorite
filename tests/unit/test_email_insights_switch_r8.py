"""The Insights switch of a mailbox, on a real database (task 6933, R8).

Spec: ``project-docs/specs/email_app_master_plan.md`` §13.9.4, EM-T14d-2a.
The bodies here are the bodies of the page (``lib/assistantSettings.ts``): the
switch sends the settings with ``insights_choice``, and each other save sends
them with no marker. The job is the real ``extract_insights``.

⚠️ This suite SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not
a pass::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_insights_switch_r8.py -p no:xdist -rs -q
"""
from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

pytest.importorskip("sqlalchemy")

from fastapi import HTTPException
from gateway.routes.email.automation import assistant
from gateway.routes.email.automation import insights_job as job
from sqlalchemy import text

from tests.unit.test_email_insights_job import (  # noqa: F401 — fixtures
    _DB_GATE,
    Model,
    _as_app,
    _box,
    _busy_since,
    _facts,
    _message,
    _purge,
    _row,
    app_engine,
    promoted,
    ready,
)


def _stored(admin, aid: str):
    with admin.connect() as c:
        return c.execute(text(
            "SELECT insights_enabled, insights_chosen_at, about "
            "FROM email_assistant_settings WHERE account_id = CAST(:a AS uuid)"),
            {"a": aid}).one_or_none()


async def _read(box) -> dict:
    return await assistant.get_assistant_settings(
        account_id=box.aid, user=SimpleNamespace(email=box.owner))


async def _save(box, body: dict, **change) -> dict:
    req = assistant.AssistantSettingsModel.model_validate({**body, **change})
    return await assistant.put_assistant_settings(
        req=req, user=SimpleNamespace(email=box.owner))


@_DB_GATE
async def test_r8_an_ordinary_save_is_no_choice(
    promoted, app_engine, ready, monkeypatch,  # noqa: F811
) -> None:
    p, tag = promoted, uuid.uuid4().hex[:8]
    box = _box(p, p.org_a, tag)
    try:
        async with _as_app(p, p.org_a):
            body = await _read(box)
            assert body["insights_available"] is True
            assert body["insights_enabled"] is True
            # The first save makes the row, and a second one updates it.
            await _save(box, await _save(box, body, about="one"), about="two")
            row = _stored(p.admin_engine, box.aid)
            assert (row.insights_chosen_at, row.about) == (None, "two")
            assert (await _read(box))["insights_enabled"] is True
    finally:
        _purge(p.admin_engine, tag)


@_DB_GATE
async def test_r8_off_stops_the_job_and_no_other_save_moves_it(
    promoted, app_engine, ready, monkeypatch,  # noqa: F811
) -> None:
    p, tag = promoted, uuid.uuid4().hex[:8]
    box = _box(p, p.org_a, tag)
    model = Model(monkeypatch)
    _message(p.admin_engine, org=p.org_a, aid=box.aid)
    try:
        async with _as_app(p, p.org_a):
            off = await _save(box, await _read(box),
                              insights_enabled=False, insights_choice=True)
            assert off["insights_enabled"] is False
            chosen = _stored(p.admin_engine, box.aid)
            assert chosen.insights_enabled is False and chosen.insights_chosen_at

            stats = await job.extract_insights(box.aid)
            assert stats.stopped == "opted_out"
            assert model.screens == [] and model.calls == []
            assert _facts(p.admin_engine, box.aid) == []

            # The page keeps the answer and sends it with the next change. A
            # stale tab still says ON. Neither one moves the choice.
            await _save(box, off, about="one")
            await _save(box, off, about="two", insights_enabled=True)
            kept = _stored(p.admin_engine, box.aid)
            assert (kept.insights_enabled, kept.insights_chosen_at, kept.about) == (
                False, chosen.insights_chosen_at, "two")
            assert (await job.extract_insights(box.aid)).stopped == "opted_out"

            # The member turns it on again, and the job reads the mail.
            on = await _save(box, await _read(box),
                             insights_enabled=True, insights_choice=True)
            assert on["insights_enabled"] is True
            await job.extract_insights(box.aid)
            assert len(_facts(p.admin_engine, box.aid)) == 1

            # A stored ON stays ON through an ordinary save. The upsert binds
            # false for a body with no marker, so this is where it could leak.
            stamp = _stored(p.admin_engine, box.aid).insights_chosen_at
            await _save(box, on, about="three")
            kept = _stored(p.admin_engine, box.aid)
            assert (kept.insights_enabled, kept.insights_chosen_at, kept.about) == (
                True, stamp, "three")
            assert (await _read(box))["insights_enabled"] is True
    finally:
        _purge(p.admin_engine, tag)


@_DB_GATE
async def test_r8_off_during_a_batch_stops_the_model_calls(
    promoted, app_engine, ready, monkeypatch,  # noqa: F811
) -> None:
    """The screen says no domain here, so no write reads the choice. Only the
    read before each mail can stop the batch."""
    p, tag = promoted, uuid.uuid4().hex[:8]
    box = _box(p, p.org_a, tag)
    model = Model(monkeypatch, screen=frozenset())
    mails = [_message(p.admin_engine, org=p.org_a, aid=box.aid) for _ in range(3)]
    real = job.insights_screen.screen
    body: dict = {}

    async def _off_during_the_first(*a, **k):
        answer = await real(*a, **k)
        if len(model.screens) == 1:
            await _save(box, body, insights_enabled=False, insights_choice=True)
        return answer

    monkeypatch.setattr(job.insights_screen, "screen", _off_during_the_first)
    try:
        async with _as_app(p, p.org_a):
            body = await _read(box)
            stats = await job.extract_insights(box.aid)
            assert (stats.stopped, stats.calls, len(model.screens)) == ("opted_out", 1, 1)
            assert model.calls == []
            read = model.screens[0]["message_id"]
            rest = [m for m in mails if m != read]
            assert _row(p.admin_engine, read).insights_at is not None
            for mid in rest:
                row = _row(p.admin_engine, mid)
                assert (row.insights_at, row.insights_tries) == (None, 0)
                assert _busy_since(p.admin_engine, mid) is None

            await _save(box, await _read(box),
                        insights_enabled=True, insights_choice=True)
            await job.extract_insights(box.aid)
            await job.extract_insights(box.aid)
            seen = [s["message_id"] for s in model.screens[1:]]
            assert sorted(seen) == sorted(rest)
    finally:
        _purge(p.admin_engine, tag)


@_DB_GATE
async def test_r8_off_leaves_a_late_second_read_waiting(
    promoted, app_engine, ready, monkeypatch,  # noqa: F811
) -> None:
    """A mail that the job read gets a late file. OFF comes during the batch
    before that read, and ON reads it one time."""
    p, tag = promoted, uuid.uuid4().hex[:8]
    box = _box(p, p.org_a, tag)
    model = Model(monkeypatch, screen=frozenset())
    opened: list[str] = []

    async def _text_of(_aid, att, _stats=None):
        opened.append(str(att.id))
        return job._FileText(str(att.id), str(att.filename), "Invoice INV-9", cut=False)

    monkeypatch.setattr(job, "_read_file", _text_of)
    real = job.insights_screen.screen
    body: dict = {}
    off_at: list[int] = []

    async def _screen(*a, **k):
        answer = await real(*a, **k)
        if len(model.screens) in off_at:
            await _save(box, body, insights_enabled=False, insights_choice=True)
        return answer

    monkeypatch.setattr(job.insights_screen, "screen", _screen)
    late = _message(p.admin_engine, org=p.org_a, aid=box.aid)
    try:
        async with _as_app(p, p.org_a):
            body = await _read(box)
            await job.extract_insights(box.aid)
            mark = _row(p.admin_engine, late).insights_at
            assert mark is not None
            with p.admin_engine.begin() as c:
                fid = str(c.execute(text(
                    "INSERT INTO email_attachments (message_id, filename, size_bytes, "
                    "organization_id) VALUES (CAST(:m AS uuid), 'inv.txt', 100, "
                    "CAST(:o AS uuid)) RETURNING id"),
                    {"m": late, "o": p.org_a}).scalar_one())
            new = _message(p.admin_engine, org=p.org_a, aid=box.aid)

            # New mail goes first, so OFF comes before the late read.
            off_at.append(2)
            stats = await job.extract_insights(box.aid)
            assert stats.stopped == "opted_out"
            assert [s["message_id"] for s in model.screens] == [late, new]
            assert opened == []
            row = _row(p.admin_engine, late)
            assert (row.insights_at, row.insights_tries) == (mark, 0)

            await _save(box, await _read(box),
                        insights_enabled=True, insights_choice=True)
            stats = await job.extract_insights(box.aid)
            assert (stats.read, stats.late) == (1, 1)
            assert (await job.extract_insights(box.aid)).read == 0
            assert opened == [fid]
            assert [s["message_id"] for s in model.screens] == [late, new, late]
            assert _row(p.admin_engine, late).insights_at > mark
    finally:
        _purge(p.admin_engine, tag)


@_DB_GATE
async def test_r8_a_member_with_no_right_changes_no_choice(
    promoted, app_engine, ready,  # noqa: F811
) -> None:
    p, tag = promoted, uuid.uuid4().hex[:8]
    box = _box(p, p.org_a, tag)
    other = SimpleNamespace(aid=box.aid, owner=f"other-{tag}@t14b2.test")
    try:
        async with _as_app(p, p.org_a):
            body = await _read(box)
            with pytest.raises(HTTPException) as refused:
                await _save(other, body, insights_enabled=False, insights_choice=True)
            assert refused.value.status_code == 404
            assert _stored(p.admin_engine, box.aid) is None
    finally:
        _purge(p.admin_engine, tag)
