"""R8: the chat deletes of the assistant profile (PAR-14, task 5117).

Spec: ``project-docs/specs/chat_parity.md`` §6.2. Routes:
``gateway/routes/admin/assistant_profile.py``. The unit half is
``test_profile_chat_delete.py``.

What this proves against a REAL Postgres (R8), as the NON-privileged role of
the phase-4 rehearsal, on a database with the whole ladder and two orgs:

- with ``ASSISTANT_PROFILE_CHAT_DELETES_ORGS`` on and the yes of the card, a
  chat call of each of the five DELETE routes deletes what Settings deletes,
  for the member only. A row of another member and of another org stays;
- with no card, or with the flag off, each chat call is a 422, and the rows
  stay as they were.
"""
# ruff: noqa: F811 — the imported fixture `db` is the argument of each test
from __future__ import annotations

import contextlib
import json
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from fastapi import HTTPException
from gateway import assistant_summaries as summaries
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_chat_summary_r8 import (  # noqa: F401 — fixtures and seeds
    ALICE,
    ANSWER,
    BOB,
    _app_dsn,
    _chat,
    _in,
    _message,
    _summarise,
    db,
    world,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

# ⚠️ Every test here needs the real database (see the gate in the other R8 files).
pytestmark = _DB_GATE

_CHAT = {"x_profile_via": "chat", "x_profile_offer": "1"}


@contextlib.contextmanager
def _tenant(org: str):
    token = bind_tenant(org)
    try:
        yield
    finally:
        release_tenant(token)


def _user(email: str, org: str) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access(["feature:tasks"], roles=["member"]))


@pytest.fixture(autouse=True)
def _rows(db, monkeypatch):
    """The flag on for org A only. Remove the settings rows after."""
    monkeypatch.setattr(get_settings(), "assistant_profile_chat_deletes_orgs", db.org_a,
                        raising=False)
    yield
    with db.admin_engine.begin() as c:
        c.execute(text("DELETE FROM user_settings WHERE user_id IN (:a, :b)"),
                  {"a": ALICE, "b": BOB})


async def _seed(db, *, user: str = ALICE, org: str | None = None, mid: str = "m1") -> str:
    org = org or db.org_a
    sid = _chat(db, org=org, user_id=user, subjects=(user,))
    _message(db, org=org, sid=sid, mid=mid, ts=100)
    async with tenant_engine_scope(_app_dsn(db)):
        await _summarise(org, sid, through=mid)
    return sid


async def _profile(db, who: str, org: str) -> None:
    """A fact, a name and two interview areas for *who* in *org*, as Settings
    writes them."""
    from gateway.routes.admin import assistant_profile as ap

    user = _user(who, org)
    with _tenant(org):
        await ap.add_fact(body={"text": "Ships Q4", "kind": "work"}, user=user)
        await ap.mark_assistant_interview("role", body={"state": "skipped"}, user=user)
        await ap.mark_assistant_interview("goals", body={"state": "never"}, user=user)


def _stored(db, who: str, org: str) -> dict[str, Any] | None:
    with db.admin_engine.connect() as c:
        raw = c.execute(text(
            "SELECT assistant_profile FROM user_settings WHERE user_id = :u "
            "AND organization_id = CAST(:o AS uuid)"), {"u": who, "o": org}).scalar()
    return json.loads(raw) if isinstance(raw, str) else raw


async def _read(org: str, sid: str):
    return await _in(org, summaries.read, sid)


async def test_a_chat_delete_with_the_card_deletes_for_the_member_only(db) -> None:
    from gateway.routes.admin import assistant_profile as ap

    one, two = await _seed(db), await _seed(db)
    bobs = await _seed(db, user=BOB)
    elsewhere = await _seed(db, org=db.org_b)
    alice = _user(ALICE, db.org_a)
    async with tenant_engine_scope(_app_dsn(db)):
        await _profile(db, ALICE, db.org_a)
        await _profile(db, BOB, db.org_a)
        with _tenant(db.org_a):
            # One summary, then the rest.
            assert (await ap.delete_chat_summary(session_id=one, user=alice, **_CHAT)
                    ).status_code == 204
            assert (await _read(db.org_a, one)).text == ""
            assert (await _read(db.org_a, two)).text == ANSWER.text
            assert (await ap.delete_chat_summaries(user=alice, **_CHAT)).status_code == 204
            assert (await _read(db.org_a, two)).text == ""
            # One interview area, then the whole interview.
            assert (await ap.reset_assistant_interview_area("role", user=alice, **_CHAT)
                    ).status_code == 204
            assert set(_stored(db, ALICE, db.org_a)["interview"]["areas"]) == {"goals"}
            assert (await ap.reset_assistant_interview(user=alice, **_CHAT)).status_code == 204
            stored = _stored(db, ALICE, db.org_a)
            assert "interview" not in stored and [f["text"] for f in stored["facts"]] == [
                "Ships Q4"]
            # Forget everything.
            assert (await ap.delete_assistant_profile(user=alice, **_CHAT)).status_code == 204
        assert not (_stored(db, ALICE, db.org_a) or {}).get("facts")
        bob = _stored(db, BOB, db.org_a)
        assert [f["text"] for f in bob["facts"]] == ["Ships Q4"]
        assert set(bob["interview"]["areas"]) == {"role", "goals"}
        assert (await _read(db.org_a, bobs)).text == ANSWER.text
        assert (await _read(db.org_b, elsewhere)).text == ANSWER.text


@pytest.mark.parametrize("case", ["no_card", "flag_off", "whatsapp"])
async def test_a_chat_delete_without_the_card_or_the_flag_is_a_422_and_keeps_the_rows(
        db, monkeypatch, case: str) -> None:
    from gateway.routes.admin import assistant_profile as ap

    sid = await _seed(db)
    headers = {"x_profile_via": "chat", "x_profile_offer": "1"}
    if case == "no_card":
        headers = {"x_profile_via": "chat"}
    elif case == "whatsapp":
        headers = {"x_profile_via": "whatsapp", "x_profile_offer": "1"}
    else:
        monkeypatch.setattr(get_settings(), "assistant_profile_chat_deletes_orgs", "",
                            raising=False)
    alice = _user(ALICE, db.org_a)
    async with tenant_engine_scope(_app_dsn(db)):
        await _profile(db, ALICE, db.org_a)
        before = _stored(db, ALICE, db.org_a)
        with _tenant(db.org_a):
            for call in (
                lambda: ap.delete_chat_summary(session_id=sid, user=alice, **headers),
                lambda: ap.delete_chat_summaries(user=alice, **headers),
                lambda: ap.reset_assistant_interview_area("role", user=alice, **headers),
                lambda: ap.reset_assistant_interview(user=alice, **headers),
                lambda: ap.delete_assistant_profile(user=alice, **headers),
            ):
                with pytest.raises(HTTPException) as err:
                    await call()
                assert err.value.status_code == 422
        assert _stored(db, ALICE, db.org_a) == before
        assert (await _read(db.org_a, sid)).text == ANSWER.text


async def test_the_flag_of_another_org_does_not_open_org_b(db) -> None:
    """R5: the org is the session's. The flag names org A, so a member of org B
    with the card is a 422."""
    from gateway.routes.admin import assistant_profile as ap

    sid = await _seed(db, org=db.org_b)
    async with tenant_engine_scope(_app_dsn(db)):
        with _tenant(db.org_b), pytest.raises(HTTPException) as err:
            await ap.delete_chat_summary(session_id=sid, user=_user(ALICE, db.org_b), **_CHAT)
        assert err.value.status_code == 422
        assert (await _read(db.org_b, sid)).text == ANSWER.text
