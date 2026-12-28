"""Task 6836 slices 2a and 3: a closed organization does not spend on its meetings (R8).

Spec: ``project-docs/specs/customer_console.md`` §6A.10d. The real job and the
real route run on the two-org scratch database, as the app role. Only the answer
of the Console, the vendor and the model are fakes.

* ``notes-stt-off``: with the flag off, nothing asks and nothing changes.
* ``notes-stt-closed``: no vendor call, the run says why, the file and its row
  stay, and a later run gives a transcript.
* ``notes-stt-unknown``: three asks, then a failure that does not say "closed".
* ``notes-stt-payer``: the owner of the meeting pays for the question. A payer who
  left the org asks nothing. The scope ends with the question.
* ``notes-stt-captions``: 403 only on a clear "closed", after the owner check.
* ``notes-stt-bot``: the bot gets ``wanted: false`` only on a clear "closed" for an
  active owner. Each other answer, and each failure, keeps the answer of the setting.

R8, on ``TENANT_LADDER_DATABASE_URL``. The imported ``pytestmark`` skips without it.
⚠️ Keep the name here: ``affected_tests.py --r8`` reads the text of this file, and it
puts only a file that names it into the release gate (task 6877).
"""
from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import acb_stt
from acb_common import get_run_context, get_settings
from acb_common.db import bind_tenant, current_tenant, release_tenant
from acb_stt import SttAccess
from fastapi import HTTPException
from gateway.routes.notes import live, stt_gate
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists

# ``promoted`` and ``world`` are fixtures used by name.
from tests.unit.test_notes_jobs_bound_r8 import (  # noqa: F401
    OWNER_A,
    OWNER_B,
    _app_role,
    _state,
    _transcribe,
    promoted,
    pytestmark,
    world,
)

OPEN, CLOSED, UNKNOWN = SttAccess.OPEN, SttAccess.CLOSED, SttAccess.UNKNOWN


@pytest.fixture
def gate(world, monkeypatch):  # noqa: F811
    """The flag on for org B, and the answers of the Console in order. The last
    answer repeats. ``asked`` holds who asked, and in which tenant."""

    class Gate:
        def __init__(self) -> None:
            self.answers = [OPEN]
            self.asked: list[tuple] = []
            self.vendor_saw: list[Any] = []

    g = Gate()

    async def access() -> SttAccess:
        ctx = get_run_context()
        g.asked.append((ctx.get("user"), ctx.get("member_verified"), ctx.get("app"),
                        current_tenant(), len(world.stt.calls)))
        return g.answers.pop(0) if len(g.answers) > 1 else g.answers[0]

    async def resolve(*_a: Any, **_kw: Any) -> Any:
        g.vendor_saw.append(get_run_context().get("user"))
        return world.stt

    monkeypatch.setattr(acb_stt, "stt_access", access)
    monkeypatch.setattr(acb_stt, "resolve_stt_provider", resolve)
    monkeypatch.setattr(stt_gate, "_ASK_AFTER", (0, 0, 0))
    monkeypatch.setattr(get_settings(), "stt_lifecycle_orgs", world.org_b)
    # As on production: the identity comes from the shadow tables.
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    for email, org in ((OWNER_B, world.org_b), (OWNER_A, world.org_a)):
        _admin(world, "INSERT INTO user_identity (email, display_name) VALUES (:e, :e) "
               "ON CONFLICT (lower(email)) DO UPDATE SET updated_at = now()", e=email)
        _admin(world, "INSERT INTO org_membership (organization_id, user_id, status, joined_at) "
               "SELECT CAST(:o AS uuid), id, 'active', now() FROM user_identity "
               "WHERE lower(email) = :e ON CONFLICT (organization_id, user_id) "
               "DO UPDATE SET status = 'active'", o=org, e=email)
    yield g
    _admin(world, "DELETE FROM org_membership WHERE user_id IN "
           "(SELECT id FROM user_identity WHERE lower(email) = ANY(:e))", e=[OWNER_A, OWNER_B])
    _admin(world, "DELETE FROM user_identity WHERE lower(email) = ANY(:e)", e=[OWNER_A, OWNER_B])


def _admin(world: Any, sql: str, **params: Any) -> None:  # noqa: F811
    with world.p.admin_engine.begin() as c:
        c.execute(text(sql), params)


async def _run(world: Any) -> tuple[str, str | None, str]:  # noqa: F811
    """The job of org B's meeting: the run status, its error, the meeting status."""
    async with _app_role(world):
        await _transcribe(world, world.b)
    s = _state(world, world.b["meeting"])
    [run] = [r for r in s["runs"] if r["kind"] == "transcribe"]
    return run["status"], run["error"], s["meeting"][0]["status"]


@pytest.mark.parametrize("flag", ["", "org_a", "not-an-org"])
async def test_off_asks_nothing_and_transcribes(world, gate, monkeypatch, flag):  # noqa: F811
    monkeypatch.setattr(get_settings(), "stt_lifecycle_orgs", getattr(world, flag, flag) if flag else "")
    gate.answers = [CLOSED]
    assert (await _run(world))[0] == "done"
    assert gate.asked == [] and len(world.stt.calls) == 1


async def test_open_asks_once_as_the_owner_and_before_the_vendor(world, gate):  # noqa: F811
    assert (await _run(world))[0] == "done"
    assert gate.asked == [(OWNER_B, "1", "notes", world.org_b, 0)]
    # The scope ended with the question, so the job bills as before.
    assert gate.vendor_saw == [None]


async def test_closed_spends_nothing_and_a_later_run_works(world, gate, tmp_path):  # noqa: F811
    gate.answers = [CLOSED]
    assert await _run(world) == ("failed", stt_gate.WORDS_CLOSED, "failed")
    assert world.stt.calls == [] and gate.vendor_saw == [] and len(gate.asked) == 1
    s = _state(world, world.b["meeting"])
    assert s["live"] == [{"status": "ended"}] and len(s["recordings"]) == 1
    audio = tmp_path / world.b["meeting"] / f"{world.b['recording']}.webm"
    assert audio.read_bytes() == b"fake-audio"

    gate.answers = [OPEN]
    assert (await _run(world))[0] == "done"
    assert len(_state(world, world.b["meeting"])["segments"]) == 2


async def test_unknown_asks_three_times_and_does_not_say_closed(world, gate):  # noqa: F811
    gate.answers = [UNKNOWN]
    assert await _run(world) == ("failed", stt_gate.WORDS_NOT_CHECKED, "failed")
    assert len(gate.asked) == 3 and world.stt.calls == []
    assert "suspended" not in stt_gate.WORDS_NOT_CHECKED
    assert "closed" not in stt_gate.WORDS_NOT_CHECKED


async def test_a_short_outage_does_not_lose_the_transcript(world, gate):  # noqa: F811
    gate.answers = [UNKNOWN, OPEN]
    assert (await _run(world))[0] == "done"
    assert len(gate.asked) == 2


async def test_an_owner_in_another_org_asks_nothing(world, gate):  # noqa: F811
    _admin(world, "UPDATE meeting SET owner_email = :e WHERE id = CAST(:m AS uuid)",
           e=OWNER_A, m=world.b["meeting"])
    assert await _run(world) == ("failed", stt_gate.WORDS_NOT_CHECKED, "failed")
    assert gate.asked == [] and world.stt.calls == []


async def test_a_failed_membership_read_is_not_a_yes(world, gate, monkeypatch):  # noqa: F811
    async def down(*_a: Any) -> None:
        raise RuntimeError("the pool is full")

    monkeypatch.setattr("gateway.my_day_loop.departed", down)
    assert await _run(world) == ("failed", stt_gate.WORDS_NOT_CHECKED, "failed")
    assert gate.asked == [] and world.stt.calls == []


async def test_an_owner_who_left_asks_nothing(world, gate):  # noqa: F811
    _admin(world, "UPDATE app_user SET status = 'suspended' WHERE email = :e", e=OWNER_B)
    assert await _run(world) == ("failed", stt_gate.WORDS_NOT_CHECKED, "failed")
    assert gate.asked == [] and world.stt.calls == []


async def test_an_old_meeting_with_no_owner_takes_who_started_it(world, gate):  # noqa: F811
    _admin(world, "UPDATE meeting SET owner_email = NULL WHERE id = CAST(:m AS uuid)",
           m=world.b["meeting"])
    assert (await _run(world))[0] == "done"
    assert [a[0] for a in gate.asked] == [OWNER_B]


# ── The browser captions ───────────────────────────────────────────────────


def _user(email: str, org: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email=email, role=UserRole.EMPLOYEE, access=build_access([]),
                       organization_id=org)


async def _token(world: Any, monkeypatch: Any, email: str = OWNER_B,  # noqa: F811
                 meeting: str | None = None) -> tuple[Any, int]:
    """The answer of the route, or its status, and how many tokens it minted."""
    minted: list[int] = []

    async def mint() -> str:
        minted.append(1)
        return "token"

    monkeypatch.setattr(live, "_issue_live_token", mint)
    async with _app_role(world):
        bound = bind_tenant(world.org_b)
        try:
            got: Any = await live.live_token(meeting, user=_user(email, world.org_b))
        except HTTPException as exc:
            got = (exc.status_code, exc.detail)
        finally:
            release_tenant(bound)
    return got, len(minted)


async def test_captions_stop_only_on_a_clear_closed(world, gate, monkeypatch):  # noqa: F811
    for answer in (OPEN, UNKNOWN):
        gate.answers = [answer]
        assert await _token(world, monkeypatch) == ("token", 1)
    gate.answers = [CLOSED]
    assert await _token(world, monkeypatch) == ((403, stt_gate.WORDS_NO_CAPTIONS), 0)
    assert {a[:4] for a in gate.asked} == {(OWNER_B, "1", "notes", world.org_b)}
    assert len(gate.asked) == 3


async def test_captions_with_the_flag_off_ask_nothing(world, gate, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "stt_lifecycle_orgs", "")
    gate.answers = [CLOSED]
    assert await _token(world, monkeypatch) == ("token", 1) and gate.asked == []


async def test_the_owner_check_comes_before_the_question(world, gate, monkeypatch):  # noqa: F811
    gate.answers = [CLOSED]
    got, minted = await _token(world, monkeypatch, "mallory@acme-4778.test", world.b["meeting"])
    assert (got[0], minted, gate.asked) == (404, 0, [])


# ── The captions of the meeting bot (slice 3) ──────────────────────────────

WANTED = {"wanted": True, "reason": "wanted"}
NO_CAPTIONS = {"wanted": False, "reason": stt_gate.WORDS_NO_CAPTIONS}


async def _wanted(world: Any, monkeypatch: Any, mode: str = "always") -> dict:  # noqa: F811
    """What the real app answers to the worker for the meeting of org B. No tenant
    and no member is bound, as for the worker."""
    import httpx
    from gateway.main import app

    monkeypatch.setenv("MEETING_BOT_TOKEN", "bot-token-6836")
    _admin(world, "UPDATE copilot_config SET live_transcription = :mode "
           "WHERE owner_email = :e", mode=mode, e=OWNER_B)
    async with _app_role(world), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://gateway.test") as c:
        r = await c.get(f"/notes/meetings/{world.b['meeting']}/live/wanted",
                        headers={"Authorization": "Bearer bot-token-6836"})
    assert r.status_code == 200, r.text
    return r.json()


async def test_the_bot_gets_no_captions_for_a_closed_org(world, gate, monkeypatch):  # noqa: F811
    open_sessions: list[int] = []
    real = live._tenant_session

    def counted(org: str) -> Any:
        from contextlib import asynccontextmanager

        @asynccontextmanager
        async def session() -> Any:
            open_sessions.append(1)
            try:
                async with real(org) as db:
                    yield db
            finally:
                open_sessions.pop()
        return session()

    during: list[int] = []
    fake = acb_stt.stt_access

    async def access() -> SttAccess:
        during.append(len(open_sessions))
        return await fake()

    monkeypatch.setattr(live, "_tenant_session", counted)
    monkeypatch.setattr(acb_stt, "stt_access", access)
    gate.answers = [CLOSED]
    assert await _wanted(world, monkeypatch) == NO_CAPTIONS
    # One question, for the proven owner, and no session of the route is open.
    assert [a[:3] for a in gate.asked] == [(OWNER_B, "1", "notes")]
    assert during == [0]


@pytest.mark.parametrize("answer", [OPEN, UNKNOWN])
async def test_the_bot_streams_on_each_other_answer(world, gate, monkeypatch, answer):  # noqa: F811
    gate.answers = [answer]
    assert await _wanted(world, monkeypatch) == WANTED
    assert len(gate.asked) == 1


@pytest.mark.parametrize("flag", ["", "org_a"])
async def test_the_bot_route_asks_nothing_with_the_flag_off(world, gate, monkeypatch, flag):  # noqa: F811
    monkeypatch.setattr(get_settings(), "stt_lifecycle_orgs", getattr(world, flag) if flag else "")
    gate.answers = [CLOSED]
    assert await _wanted(world, monkeypatch) == WANTED and gate.asked == []


async def test_the_setting_answers_first(world, gate, monkeypatch):  # noqa: F811
    gate.answers = [CLOSED]
    got = await _wanted(world, monkeypatch, mode="never")
    assert got["wanted"] is False and "switched off" in got["reason"]
    assert gate.asked == []


@pytest.mark.parametrize("change", [
    "UPDATE app_user SET status = 'suspended' WHERE email = :e",
    "UPDATE meeting SET owner_email = :other WHERE id = CAST(:m AS uuid)",
    "WITH gone AS (DELETE FROM meeting_bot WHERE meeting_id = CAST(:m AS uuid)) "
    "UPDATE meeting SET owner_email = NULL WHERE id = CAST(:m AS uuid)",
    "WITH other AS (UPDATE meeting_bot SET requested_by = :other "
    "WHERE meeting_id = CAST(:m AS uuid)) "
    "UPDATE meeting SET owner_email = NULL WHERE id = CAST(:m AS uuid)",
], ids=["left", "other-org", "no-owner-no-bot", "sender-of-other-org"])
async def test_no_payer_asks_nothing_and_streams(world, gate, monkeypatch, change):  # noqa: F811
    # The setting belongs to the owner, so each other owner gets it here too.
    async def on(*_a: Any) -> tuple[bool, str]:
        return True, "wanted"

    monkeypatch.setattr(live, "live_wanted", on)
    params = {"e": OWNER_B, "other": OWNER_A, "m": world.b["meeting"]}
    _admin(world, change, **{k: v for k, v in params.items() if f":{k}" in change})
    gate.answers = [CLOSED]
    assert await _wanted(world, monkeypatch) == WANTED and gate.asked == []


@pytest.mark.parametrize("owner", ["NULL", "''", "' '"])
async def test_an_old_meeting_takes_who_sent_the_bot(world, gate, monkeypatch, owner):  # noqa: F811
    async def on(*_a: Any) -> tuple[bool, str]:
        return True, "wanted"

    monkeypatch.setattr(live, "live_wanted", on)
    m = world.b["meeting"]
    _admin(world, f"UPDATE meeting SET owner_email = {owner} WHERE id = CAST(:m AS uuid)", m=m)
    _admin(world, "INSERT INTO meeting_bot (meeting_id, organization_id, provider, meeting_url, "
           "status, requested_by, created_at) SELECT id, organization_id, 'selfhosted', "
           "'https://meet.google.com/abc-defg-hij', 'done', :a, now() - interval '1 day' "
           "FROM meeting WHERE id = CAST(:m AS uuid)", m=m, a=OWNER_A)
    gate.answers = [CLOSED]
    assert await _wanted(world, monkeypatch) == NO_CAPTIONS
    assert [a[0] for a in gate.asked] == [OWNER_B]


async def test_a_failure_in_the_check_streams(world, gate, monkeypatch):  # noqa: F811
    async def down(*_a: Any) -> None:
        raise RuntimeError("the pool is full")

    gate.answers = [CLOSED]
    with monkeypatch.context() as m:
        m.setattr("gateway.my_day_loop.departed", down)
        assert await _wanted(world, m) == WANTED and gate.asked == []
    monkeypatch.setattr(stt_gate, "_ask", down)
    assert (await _wanted(world, monkeypatch))["wanted"] is True


def test_the_flag_holds_ids_or_a_star(monkeypatch):
    for value, org, want in (("", "a", False), ("a, B", "b", True), ("*", "b", True),
                             ("*", None, False), ("a", "b", False)):
        monkeypatch.setattr(get_settings(), "stt_lifecycle_orgs", value)
        assert stt_gate.lifecycle_gate_on(org) is want


def test_the_r8_suites_of_task_6836_are_in_the_must_run_list():
    assert {"tests/unit/test_notes_stt_gate_r8.py", "tests/unit/test_stt_lifecycle_gate_r8.py",
            "tests/unit/test_customer_console_ai_allowed.py"} <= set(r8_lists.must_run())
