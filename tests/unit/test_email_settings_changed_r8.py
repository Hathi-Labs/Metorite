"""Two settings saves of a mailbox keep both changes (task 6954, R8).

Spec: ``project-docs/specs/email_app_master_plan.md`` §13.9.4a, D-EM-87. Each
save names its settings in ``changed``. The two PUTs here run on two real
connections as ``acb_app``. A save stops after its upsert and before its
commit, so the other one meets its lock or its new row.

⚠️ This suite SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not
a pass::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_settings_changed_r8.py -p no:xdist -rs -q
"""
from __future__ import annotations

import asyncio
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

pytest.importorskip("sqlalchemy")

from fastapi import HTTPException
from gateway.routes.email import signature_images
from gateway.routes.email.automation import assistant, rules
from sqlalchemy import text

from tests.unit.test_email_insights_job import (  # noqa: F401 — fixtures
    _DB_GATE,
    _as_app,
    _box,
    _purge,
    app_engine,
    promoted,
)


@asynccontextmanager
async def _mailbox(p):
    tag = uuid.uuid4().hex[:8]
    box = _box(p, p.org_a, tag)
    try:
        async with _as_app(p, p.org_a):
            yield box
    finally:
        _purge(p.admin_engine, tag)


def _stored(p, aid: str):
    with p.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT * FROM email_assistant_settings WHERE account_id = CAST(:a AS uuid)"),
            {"a": aid}).one_or_none()
    return None if row is None else dict(row._mapping)


def _store(p, aid: str, **cols) -> None:
    names = ", ".join(cols)
    binds = ", ".join(f":{c}" for c in cols)
    with p.admin_engine.begin() as c:
        c.execute(text(
            f"INSERT INTO email_assistant_settings (account_id, organization_id, {names}) "
            f"VALUES (CAST(:a AS uuid), CAST(:o AS uuid), {binds})"),
            {"a": aid, "o": p.org_a, **cols})


async def _read(box) -> dict:
    return await assistant.get_assistant_settings(
        account_id=box.aid, user=SimpleNamespace(email=box.owner))


async def _save(box, body: dict, changed: list[str] | None, **values) -> dict:
    """One save as a client sends it: the body that it read, the new values,
    and the names of those values."""
    sent = {**body, **values}
    if changed is not None:
        sent["changed"] = changed
    req = assistant.AssistantSettingsModel.model_validate(sent)
    return await assistant.put_assistant_settings(
        req=req, user=SimpleNamespace(email=box.owner))


def _hold_first(monkeypatch):
    """The first save stops after its upsert, before its commit."""
    real = rules.sync_draft_reply_action
    reached, release = asyncio.Event(), asyncio.Event()

    async def _sync(db, account_id, enabled):
        if not reached.is_set():
            reached.set()
            await asyncio.wait_for(release.wait(), 30)
        return await real(db, account_id, enabled)

    monkeypatch.setattr(rules, "sync_draft_reply_action", _sync)
    return reached, release


async def _overlap(monkeypatch, first, second) -> tuple[dict, dict]:
    """Run *second* while *first* holds its row and has not committed."""
    reached, release = _hold_first(monkeypatch)
    a = asyncio.create_task(first())
    await asyncio.wait_for(reached.wait(), 30)
    b = asyncio.create_task(second())
    done, _ = await asyncio.wait({b}, timeout=1.0)
    assert not done, "the second save did not meet the first one"
    release.set()
    return await asyncio.wait_for(a, 30), await asyncio.wait_for(b, 30)


_ABOUT = (["about"], {"about": "I run Acme."})
_BRIEF = (["morning_brief_enabled"], {"morning_brief_enabled": True})


@_DB_GATE
@pytest.mark.parametrize("row", [True, False], ids=["stored-row", "no-row"])
@pytest.mark.parametrize(("one", "two"), [(_ABOUT, _BRIEF), (_BRIEF, _ABOUT)],
                         ids=["text-first", "switch-first"])
async def test_r8_two_saves_keep_both(
    promoted, app_engine, monkeypatch, row, one, two,  # noqa: F811
) -> None:
    p = promoted
    async with _mailbox(p) as box:
        if row:
            _store(p, box.aid, writing_style="Short.", follow_up_needs_reply_days=4)
        body = await _read(box)
        _, second = await _overlap(
            monkeypatch,
            lambda: _save(box, body, one[0], **one[1]),
            lambda: _save(box, body, two[0], **two[1]))
        stored = _stored(p, box.aid)
        assert (stored["about"], stored["morning_brief_enabled"]) == ("I run Acme.", True)
        assert (second["about"], second["morning_brief_enabled"]) == ("I run Acme.", True)
        assert set(second) == set(await _read(box))
        if row:
            assert (stored["writing_style"], stored["follow_up_needs_reply_days"]) == ("Short.", 4)


@_DB_GATE
async def test_r8_a_body_without_changed_writes_each_setting(
    promoted, app_engine, monkeypatch,  # noqa: F811
) -> None:
    """The behaviour of an old client: the second body takes the first change
    away. So the test above has a real race."""
    p = promoted
    async with _mailbox(p) as box:
        _store(p, box.aid, about="")
        body = await _read(box)
        await _overlap(
            monkeypatch,
            lambda: _save(box, body, None, about="I run Acme."),
            lambda: _save(box, body, None, morning_brief_enabled=True))
        stored = _stored(p, box.aid)
        assert (stored["about"], stored["morning_brief_enabled"]) == ("", True)


@_DB_GATE
async def test_r8_a_slow_signature_save_and_a_switch_keep_both(
    promoted, app_engine, monkeypatch,  # noqa: F811
) -> None:
    p = promoted
    async with _mailbox(p) as box:
        _store(p, box.aid, signature="Old")
        body = await _read(box)
        real = signature_images.signature_for_save
        reached, release = asyncio.Event(), asyncio.Event()

        async def _slow(*args):
            reached.set()
            await asyncio.wait_for(release.wait(), 30)
            return await real(*args)

        monkeypatch.setattr(signature_images, "signature_for_save", _slow)
        slow = asyncio.create_task(_save(box, body, ["signature"], signature="New"))
        await asyncio.wait_for(reached.wait(), 30)
        # The switch does not clean a signature, so it does not wait.
        await asyncio.wait_for(
            _save(box, body, ["multi_rule_execution"], multi_rule_execution=True), 30)
        release.set()
        answer = await asyncio.wait_for(slow, 30)
        stored = _stored(p, box.aid)
        assert (stored["signature"], stored["multi_rule_execution"]) == ("New", True)
        assert (answer["signature"], answer["multi_rule_execution"]) == ("New", True)


@_DB_GATE
async def test_r8_a_save_of_another_setting_keeps_the_signature_and_the_choices(
    promoted, app_engine,  # noqa: F811
) -> None:
    """A stale body holds another signature, another Insights value and both
    markers. Only the named setting is written."""
    p = promoted
    async with _mailbox(p) as box:
        _store(p, box.aid, signature="Mine", draft_replies=True)
        body = await _read(box)
        stale = {**body, "signature": "", "draft_replies": False, "insights_enabled": False,
                 "auto_run": True, "auto_run_choice": True, "insights_choice": True}
        answer = await _save(box, stale, ["about"], about="x")
        stored = _stored(p, box.aid)
        assert (stored["signature"], stored["draft_replies"], stored["about"]) == ("Mine", True, "x")
        assert stored["auto_run_chosen_at"] is None and stored["insights_chosen_at"] is None
        assert answer["insights_enabled"] is True and "changed" not in answer


@_DB_GATE
async def test_r8_a_named_choice_is_stored_and_stamped(
    promoted, app_engine,  # noqa: F811
) -> None:
    p = promoted
    async with _mailbox(p) as box:
        body = await _read(box)
        await _save(box, body, ["insights_enabled"],
                    insights_enabled=False, insights_choice=True)
        await _save(box, body, ["auto_run"], auto_run=True, auto_run_choice=True)
        stored = _stored(p, box.aid)
        assert (stored["insights_enabled"], stored["auto_run"]) == (False, True)
        assert stored["auto_run_chosen_at"] is not None
        assert stored["insights_chosen_at"] is not None


@_DB_GATE
async def test_r8_the_follow_up_wait_goes_off(promoted, app_engine) -> None:  # noqa: F811
    """The page sends the old alias with the old value. The named wait wins."""
    p = promoted
    async with _mailbox(p) as box:
        _store(p, box.aid, follow_up_awaiting_days=3, follow_up_days=3)
        body = await _read(box)
        assert body["follow_up_days"] == 3
        answer = await _save(box, body, ["follow_up_awaiting_days"], follow_up_awaiting_days=0)
        stored = _stored(p, box.aid)
        assert (stored["follow_up_awaiting_days"], stored["follow_up_days"]) == (0, 0)
        assert answer["follow_up_awaiting_days"] == 0
        # The alias alone writes both too.
        await _save(box, body, ["follow_up_days"], follow_up_days=5)
        stored = _stored(p, box.aid)
        assert (stored["follow_up_awaiting_days"], stored["follow_up_days"]) == (5, 5)


@_DB_GATE
async def test_r8_the_reply_rule_follows_the_stored_switch(
    promoted, app_engine,  # noqa: F811
) -> None:
    """A stale body says OFF. A save of another setting keeps the draft action."""
    p = promoted
    async with _mailbox(p) as box:
        with p.admin_engine.begin() as c:
            rid = c.execute(text(
                "INSERT INTO email_rules (account_id, organization_id, name, system_type) "
                "VALUES (CAST(:a AS uuid), CAST(:o AS uuid), 'Reply', 'TO_REPLY') "
                "RETURNING id"), {"a": box.aid, "o": p.org_a}).scalar_one()
        body = await _read(box)

        def _drafts() -> int:
            with p.admin_engine.connect() as c:
                return c.execute(text(
                    "SELECT count(*) FROM email_actions WHERE rule_id = :r "
                    "AND type = 'DRAFT_EMAIL'"), {"r": rid}).scalar_one()

        await _save(box, body, ["draft_replies"], draft_replies=True)
        assert _drafts() == 1
        await _save(box, body, ["about"], about="x")
        assert _drafts() == 1
        assert _stored(p, box.aid)["draft_replies"] is True
        # The rule follows the STORED switch, and not the rule of now: a lost
        # action comes back, as with a body that the client read.
        with p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM email_actions WHERE rule_id = :r"), {"r": rid})
        await _save(box, body, ["about"], about="y")
        assert _drafts() == 1


@_DB_GATE
@pytest.mark.parametrize("who", ["other-member", "other-organization"])
async def test_r8_no_right_changes_nothing(
    promoted, app_engine, who,  # noqa: F811
) -> None:
    p = promoted
    async with _mailbox(p) as box:
        _store(p, box.aid, about="mine")
        body = await _read(box)
        before = _stored(p, box.aid)
        stranger = SimpleNamespace(
            aid=box.aid,
            owner=box.owner if who == "other-organization" else "nobody@t14b2.test")
        org = p.org_b if who == "other-organization" else p.org_a
        async with _as_app(p, org):
            with pytest.raises(HTTPException) as refused:
                await _save(stranger, body, ["about"], about="theirs")
        assert refused.value.status_code == 404
        assert _stored(p, box.aid) == before


@_DB_GATE
async def test_r8_a_first_save_stores_the_defaults_of_the_get(
    promoted, app_engine,  # noqa: F811
) -> None:
    """With no row, a save stores the named setting and what the GET answered.
    The reply rule drafts here, so the GET answers ``draft_replies`` ON."""
    p = promoted
    async with _mailbox(p) as box:
        with p.admin_engine.begin() as c:
            rid = c.execute(text(
                "INSERT INTO email_rules (account_id, organization_id, name, system_type) "
                "VALUES (CAST(:a AS uuid), CAST(:o AS uuid), 'Reply', 'TO_REPLY') "
                "RETURNING id"), {"a": box.aid, "o": p.org_a}).scalar_one()
            c.execute(text(
                "INSERT INTO email_actions (rule_id, organization_id, type) "
                "VALUES (:r, CAST(:o AS uuid), 'DRAFT_EMAIL')"), {"r": rid, "o": p.org_a})
        body = await _read(box)
        assert body["draft_replies"] is True
        answer = await _save(box, body, ["about"], about="x")
        # A row with Auto-run ON reads as chosen (``auto_run_chosen``), as after
        # a save without ``changed``. No other value differs.
        assert answer == {**body, "about": "x", "auto_run_chosen": body["auto_run"]}
        stored = _stored(p, box.aid)
        assert stored["draft_replies"] is True
        assert [stored[c] for c in ("signature", "writing_style", "personal_instructions")] == ["", "", ""]


@_DB_GATE
@pytest.mark.parametrize("changed", [["about"], None], ids=["changed", "whole-body"])
async def test_r8_a_failed_rule_sync_keeps_the_settings(
    promoted, app_engine, monkeypatch, changed,  # noqa: F811
) -> None:
    """A failed SQL statement aborts its transaction. The savepoint keeps the
    upsert, so the answer never says "saved" over a rollback."""
    p = promoted
    ran = []

    async def _fails(db, account_id, enabled):
        ran.append(account_id)
        await db.execute(text("SELECT 1 / 0"))

    async with _mailbox(p) as box:
        _store(p, box.aid, about="old")
        body = await _read(box)
        monkeypatch.setattr(rules, "sync_draft_reply_action", _fails)
        answer = await _save(box, body, changed, about="new")
        assert ran == [box.aid]
        assert _stored(p, box.aid)["about"] == "new"
        assert answer["about"] == "new"
