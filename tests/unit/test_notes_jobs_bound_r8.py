"""Task 4778 slice B1 (Rung 0): the spawned notes jobs bind the meeting's tenant (R8).

The bug: ``run_transcription``, ``generate_notes`` and the meeting-bot poller
opened the unbound ``get_db()``. Under FORCE RLS, as the app role, each read
saw no row. So a recording never became a transcript, and a transcript never
became notes.

The fix: each job resolves the org of its meeting through the SECURITY
DEFINER ``notes_meeting_org`` (``live._meeting_org``), binds it at its entry,
and opens ``_tenant_session()``. A job whose meeting does not resolve writes
nothing. A job whose ambient tenant differs from the meeting's org refuses.

The suite runs the REAL job functions on the phase-4 promoted two-org scratch
database, as the non-privileged app role, so FORCE RLS binds. NO tenant is
bound in the test context unless a case binds one on purpose. Only the STT
provider, the model, the bot provider, the mailbox and the blob store are
fakes. No model, mailbox or provider call leaves the process.

Fences (R7):

* ``notes-jobs-bound-write`` (B1-1): transcription then notes write the
  segments, the summary, the note, the action items and both runs, all in org
  B. RED on main.
* ``notes-jobs-unresolved-nothing`` (B1-2): a meeting that does not resolve
  writes nothing and raises nothing.
* ``notes-jobs-ambient-mismatch`` (B1-3): an ambient org A with an org B
  meeting refuses and writes nothing.
* ``notes-jobs-bot-refresh`` (B1-4): ``_refresh_bot(bound=False)`` with a
  provider that answers done inserts the recording and the run in org B.
  RED on main.
* ``notes-jobs-dispatch-dark`` (B1-5): ``auto_dispatch`` still makes no
  pm_task, no document and no mailbox call (slice B2 owns it).
* ``notes-jobs-failure-bound``: a failed transcription writes the failed
  state in org B. RED on main.

Run (a PRIVATE ladder database)::

    ~/lanes/r8run timeout 540 uv run pytest \\
        tests/unit/test_notes_jobs_bound_r8.py -q -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import bind_tenant, current_tenant, release_tenant
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope

# ``promoted`` is a fixture, used by name.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _APP_ROLE,
    _DB_GATE,
    promoted,
)

pytestmark = _DB_GATE

OWNER_B = "owner-b@notes-jobs-r8.test"
OWNER_A = "owner-a@notes-jobs-r8.test"
#: The tenant resolver. Production grants it to ``acb_app`` only. The
#: rehearsal role has a suite-private name, so the fixture grants it the same.
_FN = "public.notes_meeting_org(uuid)"
PEOPLE = (OWNER_B, OWNER_A)


# ── The world ──────────────────────────────────────────────────────────────


def _seed(c: Any, org: str, owner: str, media: Any) -> dict[str, str]:
    """One meeting with a recording on disk, a queued transcribe run, a live
    session and an active bot."""
    mid, rid, bot = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    rel = f"{mid}/{rid}.webm"
    (media / mid).mkdir(parents=True, exist_ok=True)
    (media / rel).write_bytes(b"fake-audio")
    c.execute(text(
        "INSERT INTO meeting (id, organization_id, platform, start_at, title, "
        "status, owner_email, attendees) VALUES (CAST(:m AS uuid), "
        "CAST(:o AS uuid), 'meet', now(), 'Pricing', 'processing', :own, "
        "CAST(:att AS jsonb))"),
        {"m": mid, "o": org, "own": owner,
         "att": json.dumps([{"name": "Dev", "email": "dev@acme-4778.test"}])})
    c.execute(text(
        "INSERT INTO meeting_recording (id, meeting_id, organization_id, channel, "
        "artifact_path, mime, byte_size) VALUES (CAST(:r AS uuid), "
        "CAST(:m AS uuid), CAST(:o AS uuid), 'mixed', :p, 'audio/webm', 10)"),
        {"r": rid, "m": mid, "o": org, "p": rel})
    run = str(c.execute(text(
        "INSERT INTO summary_run (meeting_id, organization_id, kind, status, stage) "
        "VALUES (CAST(:m AS uuid), CAST(:o AS uuid), 'transcribe', 'queued', "
        "'queued') RETURNING id"), {"m": mid, "o": org}).scalar_one())
    c.execute(text(
        "INSERT INTO live_session (meeting_id, organization_id, source, owner_email, "
        "status) VALUES (CAST(:m AS uuid), CAST(:o AS uuid), 'bot', :own, 'live')"),
        {"m": mid, "o": org, "own": owner})
    c.execute(text(
        "INSERT INTO meeting_bot (id, meeting_id, organization_id, provider, "
        "provider_bot_id, meeting_url, status, requested_by) VALUES "
        "(CAST(:b AS uuid), CAST(:m AS uuid), CAST(:o AS uuid), 'selfhosted', "
        ":pb, 'https://meet.google.com/abc-defg-hij', 'in_call', :own)"),
        {"b": bot, "m": mid, "o": org, "pb": f"pb-{bot[:8]}", "own": owner})
    return {"meeting": mid, "recording": rid, "run": run, "bot": bot}


class _Stt:
    """A fake STT provider that records each call."""

    def __init__(self) -> None:
        self.calls: list[Any] = []
        self.fail = False

    async def transcribe(self, audio: Any, opts: Any) -> Any:
        from acb_stt.types import TranscriptResult, TranscriptSegmentData

        self.calls.append(audio)
        if self.fail:
            raise RuntimeError("stt is down")
        return TranscriptResult(
            text="Hi, I'm Priya. I'm Dev, I will send the quote.",
            segments=[
                TranscriptSegmentData(idx=0, start_s=0.0, end_s=1.0,
                                      text="Hi, I'm Priya.", speaker_label="S1"),
                TranscriptSegmentData(idx=1, start_s=1.0, end_s=2.0,
                                      text="I'm Dev, I will send the quote.",
                                      speaker_label="S2"),
            ],
            provider="fake", model="fake/stt", language="en", duration_s=2.0,
            diarized=True,
        )


_NOTES = {
    "title": "Pricing call",
    "overview": "We priced the pilot.",
    "decisions": [{"text": "Pilot at 40k", "refs": [0]}],
    "action_items": [
        {"description": "Send the quote", "confidence": 0.95, "kind": "task",
         "refs": [1]},
        {"description": "Email the price list", "confidence": 0.95,
         "kind": "email", "email_to": "dev@acme-4778.test", "refs": [1]},
        {"description": "Write the proposal", "confidence": 0.95,
         "kind": "document", "refs": [0]},
    ],
}


@pytest.fixture
def world(promoted, monkeypatch, tmp_path):  # noqa: F811
    """A meeting in org B and one in org A. Every outward act is a fake."""
    import acb_stt
    import gateway.routes.email.core as email_core
    from acb_memory import blob_store
    from gateway.routes.notes import dispatch, meeting_bot, speaker_id, summaries

    p = promoted
    monkeypatch.setenv("NOTES_MEDIA_DIR", str(tmp_path))
    with p.admin_engine.begin() as c:
        c.execute(text(f"GRANT EXECUTE ON FUNCTION {_FN} TO {_APP_ROLE}"))
        for email, org in ((OWNER_B, p.org_b), (OWNER_A, p.org_a)):
            c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, "
                "organization_id) SELECT :e, :e, 'employee', 'active', "
                "CAST(:o AS uuid) WHERE NOT EXISTS "
                "(SELECT 1 FROM app_user WHERE lower(email) = :e)"),
                {"e": email, "o": org})
        b = _seed(c, p.org_b, OWNER_B, tmp_path)
        a = _seed(c, p.org_a, OWNER_A, tmp_path)
        # Slice B2 is dark: if auto_dispatch woke, each kind would act. The
        # settings say yes to every kind, and the owner has a mailbox.
        c.execute(text(
            "INSERT INTO copilot_config (organization_id, owner_email, "
            "auto_dispatch_tasks, auto_dispatch_emails, auto_dispatch_docs) "
            "VALUES (CAST(:o AS uuid), :e, true, true, true)"),
            {"o": p.org_b, "e": OWNER_B})
        c.execute(text(
            "INSERT INTO email_accounts (user_id, provider, email_address, "
            "credentials_encrypted, is_default, organization_id) VALUES "
            "(:u, 'gmail', 'box-4778@notes-jobs-r8.test', 'blob-r8', true, "
            "CAST(:o AS uuid))"), {"u": OWNER_B, "o": p.org_b})

    stt = _Stt()
    calls: dict[str, list[Any]] = {
        "notes": [], "speakers": [], "summary_spawn": [], "bot_spawn": [],
        "mailbox": [], "draft_email": [], "blob": [], "doc_llm": [],
        "auto_dispatch": [], "status": [], "download": [],
    }

    async def resolve(*_a: Any, **_kw: Any) -> _Stt:
        return stt

    async def diarize(_audio: Any, _mime: Any, result: Any) -> Any:
        return result

    async def single_pass(segs: Any, *_a: Any, **_kw: Any) -> dict:
        calls["notes"].append(current_tenant())
        return json.loads(json.dumps(_NOTES))

    async def name_speakers(sample: str, labels: list[str]) -> dict[str, str]:
        calls["speakers"].append(current_tenant())
        return {"S1": "Priya", "S2": "Dev"}

    def spawn_summary(coro: Any) -> None:
        calls["summary_spawn"].append(coro)

    def spawn_bot(coro: Any) -> None:
        calls["bot_spawn"].append(coro)

    @asynccontextmanager
    async def mailbox(*a: Any, **kw: Any) -> AsyncIterator[Any]:
        calls["mailbox"].append(kw)
        yield SimpleNamespace(provider=None)

    async def draft_email(*a: Any, **_kw: Any) -> dict:
        calls["draft_email"].append(a)
        return {"subject": "s", "body": "b"}

    async def put_file(*a: Any, **_kw: Any) -> Any:
        calls["blob"].append(a)
        return None

    async def doc_llm(*a: Any, **_kw: Any) -> dict:
        calls["doc_llm"].append(a)
        return {}

    real_auto = dispatch.auto_dispatch

    async def auto(meeting_id: str, triggered_by: str) -> dict:
        try:
            got = await real_auto(meeting_id, triggered_by)
        except Exception as exc:
            calls["auto_dispatch"].append(("raised", type(exc).__name__))
            raise
        calls["auto_dispatch"].append(("returned", got))
        return got

    monkeypatch.setattr(acb_stt, "resolve_stt_provider", resolve)
    monkeypatch.setattr(acb_stt, "maybe_local_diarize", diarize)
    monkeypatch.setattr(summaries, "_single_pass", single_pass)
    monkeypatch.setattr(summaries, "_spawn", spawn_summary)
    monkeypatch.setattr(summaries, "_llm_json", doc_llm)
    monkeypatch.setattr(speaker_id, "_call_llm", name_speakers)
    monkeypatch.setattr(meeting_bot, "_spawn", spawn_bot)
    monkeypatch.setattr(email_core, "provider_session", mailbox)
    monkeypatch.setattr(dispatch, "_draft_email", draft_email)
    monkeypatch.setattr(dispatch, "auto_dispatch", auto)
    monkeypatch.setattr(dispatch, "record", lambda _ev: None, raising=False)
    monkeypatch.setattr(blob_store, "put_file", put_file)

    yield SimpleNamespace(p=p, org_b=p.org_b, org_a=p.org_a, b=b, a=a, stt=stt,
                          calls=calls)

    for coro in calls["summary_spawn"] + calls["bot_spawn"]:
        coro.close()
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_tasks WHERE lower(created_by) = ANY(:e)"),
                  {"e": list(PEOPLE)})
        c.execute(text("DELETE FROM pm_projects WHERE lower(personal_owner) = ANY(:e)"),
                  {"e": list(PEOPLE)})
        c.execute(text("DELETE FROM meeting WHERE id = ANY(CAST(:ids AS uuid[]))"),
                  {"ids": [b["meeting"], a["meeting"]]})
        c.execute(text("DELETE FROM copilot_config WHERE owner_email = ANY(:e)"),
                  {"e": list(PEOPLE)})
        c.execute(text("DELETE FROM email_accounts WHERE user_id = ANY(:e)"),
                  {"e": list(PEOPLE)})
        c.execute(text("DELETE FROM app_user WHERE email = ANY(:e)"),
                  {"e": list(PEOPLE)})


@asynccontextmanager
async def _app_role(world: Any) -> AsyncIterator[None]:
    """Point the shared engine at the app role. Binds NO tenant."""
    url = world.p.app_url.render_as_string(hide_password=False)
    async with tenant_engine_scope(url):
        assert current_tenant() is None
        yield


def _state(world: Any, mid: str) -> dict[str, Any]:
    """The rows of one meeting, as the superuser sees them past RLS."""
    with world.p.admin_engine.connect() as c:
        def rows(sql: str) -> list[dict]:
            return [dict(r._mapping) for r in c.execute(text(sql), {"m": mid})]

        return {
            "meeting": rows(
                "SELECT status, summary_md, transcript, speaker_names, "
                "organization_id::text AS org FROM meeting "
                "WHERE id = CAST(:m AS uuid)"),
            "segments": rows(
                "SELECT idx, text, organization_id::text AS org "
                "FROM transcript_segment WHERE meeting_id = CAST(:m AS uuid) "
                "ORDER BY idx"),
            "note": rows(
                "SELECT notes_md, organization_id::text AS org FROM meeting_note "
                "WHERE meeting_id = CAST(:m AS uuid)"),
            "actions": rows(
                "SELECT description, kind, status, dispatch_ref, dispatch_error, "
                "organization_id::text AS org FROM action_item "
                "WHERE meeting_id = CAST(:m AS uuid) ORDER BY description"),
            "runs": rows(
                "SELECT kind, status, stage, error, organization_id::text AS org "
                "FROM summary_run WHERE meeting_id = CAST(:m AS uuid) "
                "ORDER BY created_at, kind"),
            "recordings": rows(
                "SELECT id::text AS id, organization_id::text AS org "
                "FROM meeting_recording WHERE meeting_id = CAST(:m AS uuid)"),
            "live": rows(
                "SELECT status FROM live_session WHERE meeting_id = CAST(:m AS uuid)"),
            "bot": rows(
                "SELECT status FROM meeting_bot WHERE meeting_id = CAST(:m AS uuid)"),
        }


def _pm_tasks(world: Any) -> int:
    with world.p.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT count(*) FROM pm_tasks WHERE lower(created_by) = ANY(:e)"),
            {"e": list(PEOPLE)}).scalar_one()


async def _transcribe(world: Any, ids: dict[str, str]) -> None:
    from gateway.routes.notes.pipeline import run_transcription

    await run_transcription(ids["meeting"], ids["recording"], ids["run"], OWNER_B)


async def _summarize(world: Any) -> None:
    """Run the generate_notes job that the transcription spawned. It runs in
    the test context, where no tenant is bound, so it must bind its own."""
    [coro] = world.calls["summary_spawn"]
    world.calls["summary_spawn"].clear()
    assert current_tenant() is None
    await coro


# ── B1-1: transcription, then notes, all in org B ──────────────────────────


async def test_r8_transcription_then_notes_write_in_the_meetings_org(world) -> None:
    mid = world.b["meeting"]
    org_a_before = _state(world, world.a["meeting"])
    async with _app_role(world):
        await _transcribe(world, world.b)
        await _summarize(world)
        assert current_tenant() is None, "a job leaked its binding"
    s = _state(world, mid)
    b = world.org_b

    assert len(world.stt.calls) == 1
    assert [(r["idx"], r["org"]) for r in s["segments"]] == [(0, b), (1, b)]
    [meeting] = s["meeting"]
    assert meeting["org"] == b
    assert meeting["transcript"].startswith("Hi, I'm Priya")
    assert meeting["summary_md"] and "Pricing call" in meeting["summary_md"]
    # The speaker pass read and wrote in the bound tenant too.
    assert meeting["speaker_names"] == {"S1": "Priya", "S2": "Dev"}
    assert world.calls["speakers"] == [b]
    assert world.calls["notes"] == [b]
    [note] = s["note"]
    assert note["org"] == b and "Pricing call" in note["notes_md"]
    assert sorted((a["description"], a["org"]) for a in s["actions"]) == [
        ("Email the price list", b), ("Send the quote", b),
        ("Write the proposal", b)]
    assert [(r["kind"], r["status"], r["org"]) for r in s["runs"]] == [
        ("transcribe", "done", b), ("summary", "done", b)]
    # The pipeline ended the live session in the bound tenant.
    assert s["live"] == [{"status": "ended"}]
    # Org A did not move.
    assert _state(world, world.a["meeting"]) == org_a_before


# ── B1-2: a meeting that does not resolve writes nothing ───────────────────


@pytest.mark.parametrize("meeting_id", ["missing", "not-a-uuid"])
async def test_r8_an_unresolved_meeting_writes_nothing(world, meeting_id) -> None:
    from gateway.routes.notes.summaries import generate_notes

    mid = str(uuid.uuid4()) if meeting_id == "missing" else meeting_id
    before_b = _state(world, world.b["meeting"])
    before_a = _state(world, world.a["meeting"])
    async with _app_role(world):
        # Neither job raises.
        from gateway.routes.notes.pipeline import run_transcription

        await run_transcription(mid, world.b["recording"], world.b["run"], OWNER_B)
        await generate_notes(mid, world.b["run"], OWNER_B)
    assert world.stt.calls == [], "the STT ran for a meeting with no org"
    assert world.calls["notes"] == [], "the model ran for a meeting with no org"
    assert world.calls["summary_spawn"] == []
    assert _state(world, world.b["meeting"]) == before_b
    assert _state(world, world.a["meeting"]) == before_a


# ── B1-3: an ambient tenant that is not the meeting's org refuses ──────────


async def test_r8_an_ambient_tenant_of_another_org_refuses(world) -> None:
    from gateway.routes.notes.pipeline import run_transcription
    from gateway.routes.notes.summaries import generate_notes

    ids = world.b
    before_b = _state(world, ids["meeting"])
    before_a = _state(world, world.a["meeting"])
    async with _app_role(world):
        token = bind_tenant(world.org_a)
        try:
            await run_transcription(ids["meeting"], ids["recording"], ids["run"],
                                    OWNER_B)
            await generate_notes(ids["meeting"], ids["run"], OWNER_B)
            assert current_tenant() == world.org_a
        finally:
            release_tenant(token)
    assert world.stt.calls == []
    assert world.calls["notes"] == []
    assert world.calls["summary_spawn"] == []
    assert _state(world, ids["meeting"]) == before_b
    assert _state(world, world.a["meeting"]) == before_a


# ── The failed state lands in the meeting's org ────────────────────────────


async def test_r8_a_failed_transcription_writes_the_failed_state_in_org_b(world) -> None:
    world.stt.fail = True
    async with _app_role(world):
        await _transcribe(world, world.b)
    s = _state(world, world.b["meeting"])
    assert s["meeting"][0]["status"] == "failed"
    [run] = s["runs"]
    assert (run["kind"], run["status"], run["org"]) == (
        "transcribe", "failed", world.org_b)
    assert "stt is down" in (run["error"] or "")
    assert s["segments"] == []
    assert s["live"] == [{"status": "ended"}]
    assert world.calls["summary_spawn"] == []


# ── B1-4: the bot poller ingests in org B ──────────────────────────────────


def _fake_bot_provider(world: Any, monkeypatch: Any, answer: str = "done") -> None:
    from gateway.routes.notes import meeting_bot

    class _Provider:
        async def status(self, bot_id: str) -> tuple:
            world.calls["status"].append(bot_id)
            return answer, "https://worker.test/rec.webm", None

        async def download(self, url: str) -> tuple[bytes, str]:
            world.calls["download"].append(url)
            return b"bot-audio", "audio/webm"

    monkeypatch.setattr(meeting_bot, "resolve_bot_provider", lambda: _Provider())


async def test_r8_the_unbound_bot_refresh_ingests_in_the_meetings_org(
    world, monkeypatch,
) -> None:
    from gateway.routes.notes import meeting_bot

    _fake_bot_provider(world, monkeypatch)
    ids = world.b
    before_a = _state(world, world.a["meeting"])
    async with _app_role(world):
        await meeting_bot._refresh_bot(ids["bot"], bound=False,
                                       meeting_id=ids["meeting"])
        assert current_tenant() is None
    s = _state(world, ids["meeting"])
    assert world.calls["status"] == [f"pb-{ids['bot'][:8]}"]
    assert s["bot"] == [{"status": "done"}]
    assert s["meeting"][0]["status"] == "processing"
    new = [r for r in s["recordings"] if r["id"] != ids["recording"]]
    assert [r["org"] for r in new] == [world.org_b]
    assert [(r["kind"], r["status"], r["org"]) for r in s["runs"]] == [
        ("transcribe", "queued", world.org_b), ("transcribe", "queued", world.org_b)]
    assert len(world.calls["bot_spawn"]) == 1
    assert _state(world, world.a["meeting"]) == before_a


async def test_r8_the_poller_binds_and_stops_when_the_bot_is_done(
    world, monkeypatch,
) -> None:
    from gateway.routes.notes import meeting_bot

    _fake_bot_provider(world, monkeypatch)
    ids = world.b
    async with _app_role(world):
        await meeting_bot._poll_bot(ids["bot"], meeting_id=ids["meeting"])
        assert current_tenant() is None
    s = _state(world, ids["meeting"])
    assert s["bot"] == [{"status": "done"}]
    assert len([r for r in s["recordings"] if r["id"] != ids["recording"]]) == 1
    assert len(world.calls["status"]) == 1


async def test_r8_a_bot_refresh_with_no_meeting_or_a_wrong_one_does_nothing(
    world, monkeypatch,
) -> None:
    """With no meeting id there is no org to bind. With the meeting of another
    org, the bound read of the bot row finds nothing."""
    from gateway.routes.notes import meeting_bot

    _fake_bot_provider(world, monkeypatch)
    ids = world.b
    before_b = _state(world, ids["meeting"])
    before_a = _state(world, world.a["meeting"])
    async with _app_role(world):
        await meeting_bot._refresh_bot(ids["bot"], bound=False)
        await meeting_bot._refresh_bot(ids["bot"], bound=False,
                                       meeting_id=world.a["meeting"])
    assert world.calls["status"] == []
    assert _state(world, ids["meeting"]) == before_b
    assert _state(world, world.a["meeting"]) == before_a


# ── B1-5: auto_dispatch stays dark until slice B2 ──────────────────────────


async def test_r8_auto_dispatch_still_makes_no_task_document_or_mail(world) -> None:
    """``generate_notes`` now binds the tenant, and ``auto_dispatch`` runs
    inside it. Its sessions are still the unbound ``get_db()``, which never
    reads the ambient binding, so under FORCE RLS it finds no meeting and
    acts on nothing. Slice B2 owns the wake-up.

    The unbound read ends one of two ways, and both act on nothing. On a
    fresh connection ``app.tenant_id`` is unset, so it sees no row and
    returns ``{"dispatched": 0}``. On a pooled connection that a bound
    session used before, the setting is the empty text, and the cast of the
    policy raises. ``generate_notes`` logs that and goes on."""
    tasks_before = _pm_tasks(world)
    async with _app_role(world):
        await _transcribe(world, world.b)
        await _summarize(world)
    [(how, got)] = world.calls["auto_dispatch"]
    assert (how, got) in (("returned", {"dispatched": 0}), ("raised", "DBAPIError")), (
        how, got)
    assert _pm_tasks(world) == tasks_before
    assert world.calls["mailbox"] == []
    assert world.calls["draft_email"] == []
    assert world.calls["blob"] == []
    assert world.calls["doc_llm"] == []
    actions = _state(world, world.b["meeting"])["actions"]
    assert len(actions) == 3
    assert all(a["status"] == "draft" and a["dispatch_ref"] is None
               and a["dispatch_error"] is None for a in actions), actions


def test_this_suite_is_in_the_r8_must_run_list() -> None:
    assert "tests/unit/test_notes_jobs_bound_r8.py" in r8_lists.must_run()
