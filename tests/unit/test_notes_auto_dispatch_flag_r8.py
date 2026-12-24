"""Task 4778 slice B2 (HIGH: tenancy and real mail): ``auto_dispatch`` binds
the meeting's org, and it is dark behind ``NOTES_AUTO_DISPATCH_ORGS`` (R8).

Before this slice, ``auto_dispatch`` opened the unbound ``get_db()``. Under
FORCE RLS, as the app role, it read no row, so it acted on nothing. The
per-member settings ``auto_dispatch_tasks``, ``_emails`` and ``_docs`` default
to true. So a plain fix would wake the run for every member of every org at
once. The slice binds the tenant of the meeting and puts the run behind a
per-org flag, default off. ``dispatch.auto_dispatch_allowed`` is the one
reader.

The suite runs the REAL ``auto_dispatch``, ``generate_notes`` and
``dispatch_action`` on the phase-4 promoted two-org scratch database, as the
non-privileged app role, so FORCE RLS binds. Only the model, the mailbox, the
blob store and the audit sink are fakes. No mail leaves. Each fake records
the bound tenant of its call. The unbound ``dispatch._get_db`` raises in each
case, so a path that falls back to it fails the case.

Fences (R7):

* ``notes-auto-flag-off-dark``: the flag empty, or a list without the org,
  returns ``flag: off``. The run opens no session of the dispatch module,
  loads no settings, and makes no pm_task, no document and no mailbox call.
* ``notes-auto-flag-on-in-org``: the flag ``*`` or the org id. Through the
  real ``generate_notes``, a task item makes one pm_task in org B, a document
  item makes one document in org B, and an email item makes ONE provider
  draft and NO send. Org A does not move.
* ``notes-auto-settings-fail-closed``: a member turned every kind off, and
  the read of the settings fails (a bad row, a failed statement). The run
  acts on nothing. A missing row still gives the defaults, and a meeting
  with no owner reads the settings of ``triggered_by``. RED when
  ``auto_dispatch`` reads through ``settings.load``.
* ``notes-auto-flag-other-org``: the flag lists org A only. A meeting of org
  B acts on nothing.
* ``notes-auto-ambient-mismatch`` and ``notes-auto-unresolved``: nothing is
  written, and nothing is raised.
* ``notes-auto-4829-recheck``: after an email act to Dev, a regenerate holds
  the copy, and a new item to Priya makes its one draft. An item that an
  attendee edit points at Dev after the insert is held by the recheck of
  ``_claim``. A click after the background draft acts on nothing new. RED
  when the recheck in ``_claim`` is taken out.
* ``notes-auto-double-run-once``: two concurrent runs and a third run act on
  each item at most once (the claim of ``_claim``).
* ``notes-auto-flag-reload``: a change of the flag on the settings object
  changes the next run, with no restart.

Run (a PRIVATE ladder database)::

    ~/lanes/r8run timeout 540 uv run pytest \\
        tests/unit/test_notes_auto_dispatch_flag_r8.py -q -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole
from acb_common import get_settings
from acb_common.db import bind_tenant, current_tenant, release_tenant
from gateway.routes.notes import actions, dispatch, summaries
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

ATTENDEE = "dev@acme-b2.test"
PRIYA = "priya@acme-b2.test"
KUMAR = "dkumar@acme-b2.test"
#: The tenant resolver of a notes job. Production grants it to ``acb_app``
#: only, so the fixture grants it to the suite's app role.
_FN = "public.notes_meeting_org(uuid)"
_FLAG = "notes_auto_dispatch_orgs"
_OFF = {"dispatched": 0, "failed": 0, "skipped": 0, "flag": "off"}
_NOTHING = {"dispatched": 0, "failed": 0, "skipped": 0}


def _item(description: str, kind: str = "email", *, to: str | None = "Dev",
          refs: list[int] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"description": description, "kind": kind,
                           "confidence": 0.95, "refs": refs or [1]}
    if kind == "email" and to:
        out["email_to"] = to
    return out


EMAIL = _item("Send Dev the price list")
#: The same commitment in other words, to Dev by address.
REWORDED = _item("Email the updated price list to Dev", to=ATTENDEE, refs=[2])
TO_PRIYA = _item("Send Priya the price list", to="Priya")
TO_KUMAR = _item("Send Kumar the contract", to="Kumar", refs=[0])
TASK = _item("Book the venue for the pilot", "task", refs=[0])
DOC = _item("Write the pilot proposal", "document", refs=[2])


class _Mailbox:
    """A fake provider. It records each act and the bound tenant."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.drafts: list[dict[str, Any]] = []
        self.orgs: list[str | None] = []

    async def send_message(self, **kw: Any) -> str:
        self.sent.append(kw)
        return f"msg-{len(self.sent)}"

    async def create_draft(self, **kw: Any) -> str:
        self.drafts.append(kw)
        return f"draft-{len(self.drafts)}"


# ── The world ──────────────────────────────────────────────────────────────


def _seed_member(c: Any, org: str, owner: str, attendees: list[dict]) -> str:
    """One member with a mailbox, settings that want every kind, and one
    meeting with three segments. Returns the meeting id."""
    mid = str(uuid.uuid4())
    c.execute(text(
        "INSERT INTO app_user (email, display_name, role, status, "
        "organization_id) VALUES (:e, :e, 'employee', 'active', "
        "CAST(:o AS uuid))"), {"e": owner, "o": org})
    c.execute(text(
        "INSERT INTO meeting (id, organization_id, platform, start_at, title, "
        "status, owner_email, attendees) VALUES (CAST(:m AS uuid), "
        "CAST(:o AS uuid), 'meet', now(), 'Pricing', 'ready', :own, "
        "CAST(:att AS jsonb))"),
        {"m": mid, "o": org, "own": owner, "att": json.dumps(attendees)})
    for idx, words in enumerate((
        "Dev will book the venue.",
        "Dev, I will send you the price list today.",
        "I will write the proposal and mail it.",
    )):
        c.execute(text(
            "INSERT INTO transcript_segment (meeting_id, organization_id, idx, "
            "start_s, end_s, text, speaker_label) VALUES (CAST(:m AS uuid), "
            "CAST(:o AS uuid), :i, :s, :e, :t, 'S1')"),
            {"m": mid, "o": org, "i": idx, "s": float(idx),
             "e": float(idx + 1), "t": words})
    c.execute(text(
        "INSERT INTO copilot_config (organization_id, owner_email, "
        "auto_dispatch_tasks, auto_dispatch_emails, auto_dispatch_docs) "
        "VALUES (CAST(:o AS uuid), :e, true, true, true)"),
        {"o": org, "e": owner})
    c.execute(text(
        "INSERT INTO email_accounts (user_id, provider, email_address, "
        "credentials_encrypted, is_default, organization_id) VALUES "
        "(:u, 'microsoft', :e, 'blob-r8', true, CAST(:o AS uuid))"),
        {"u": owner, "e": f"box-{uuid.uuid4().hex[:8]}@b2.test", "o": org})
    return mid


def _draft_row(c: Any, org: str, mid: str, item: dict[str, Any]) -> str:
    """One confident draft, as a first generate inserts it."""
    aid = str(uuid.uuid4())
    payload: dict[str, Any] = {}
    if item["kind"] == "email":
        payload = {"email_to": item.get("email_to"), "regen": False}
    c.execute(text(
        "INSERT INTO action_item (id, meeting_id, organization_id, description, "
        "confidence, status, kind, payload) VALUES (CAST(:a AS uuid), "
        "CAST(:m AS uuid), CAST(:o AS uuid), :d, :conf, 'draft', :k, "
        "CAST(:p AS jsonb))"),
        {"a": aid, "m": mid, "o": org, "d": item["description"],
         "conf": item["confidence"], "k": item["kind"],
         "p": json.dumps(payload)})
    return aid


_PEOPLE = [{"name": "Dev", "email": ATTENDEE}, {"name": "Priya", "email": PRIYA}]


@pytest.fixture
def rig(promoted, monkeypatch):  # noqa: F811
    """Owner B with a meeting in org B, owner A with a meeting in org A.
    Org A has a confident task draft and email draft, so a leak would act."""
    import gateway.routes.email.core as email_core
    from acb_memory import blob_store
    from gateway.routes.notes import settings as notes_settings

    p = promoted
    tag = uuid.uuid4().hex[:8]
    owner_b, owner_a = f"owner-b-{tag}@b2.test", f"owner-a-{tag}@b2.test"
    with p.admin_engine.begin() as c:
        c.execute(text(f"GRANT EXECUTE ON FUNCTION {_FN} TO {_APP_ROLE}"))
        mid_b = _seed_member(c, p.org_b, owner_b, _PEOPLE)
        mid_a = _seed_member(c, p.org_a, owner_a, _PEOPLE)
        _draft_row(c, p.org_a, mid_a, TASK)
        _draft_row(c, p.org_a, mid_a, EMAIL)

    box = _Mailbox()
    calls: dict[str, list[Any]] = {
        "blob": [], "doc_llm": [], "load": [], "sessions": [], "unbound": [],
    }
    state: dict[str, Any] = {"notes": {}}

    @asynccontextmanager
    async def _session(_db, _user, *, account_id=None, **_kw):
        box.orgs.append(current_tenant())
        yield SimpleNamespace(provider=box)

    async def _draft(*_a):
        # Long enough that two racing runs both pass their first read.
        await asyncio.sleep(0.2)
        return {"subject": "Price list", "body": "Here is the price list."}

    async def _single_pass(*_a, **_kw):
        return json.loads(json.dumps(state["notes"]))

    async def _doc_llm(*_a, **_kw):
        calls["doc_llm"].append(current_tenant())
        return {"title": "Pilot proposal", "markdown": "# Pilot proposal\n"}

    async def _put_file(*a, **_kw):
        calls["blob"].append((current_tenant(), a[1]))
        return {"path": a[1]}

    real_session = dispatch._tenant_session
    real_load = notes_settings.load_strict

    @asynccontextmanager
    async def _counted_session(*a, **kw):
        calls["sessions"].append(current_tenant())
        async with real_session(*a, **kw) as db:
            yield db

    async def _counted_load(*a, **kw):
        calls["load"].append(current_tenant())
        return await real_load(*a, **kw)

    async def _no_unbound():
        calls["unbound"].append(current_tenant())
        raise AssertionError("auto_dispatch opened the unbound get_db()")

    monkeypatch.setattr(email_core, "provider_session", _session)
    monkeypatch.setattr(dispatch, "_draft_email", _draft)
    monkeypatch.setattr(dispatch, "record", lambda _ev: None, raising=False)
    monkeypatch.setattr(dispatch, "_tenant_session", _counted_session)
    monkeypatch.setattr(dispatch, "_get_db", _no_unbound)
    monkeypatch.setattr(notes_settings, "load_strict", _counted_load)
    monkeypatch.setattr(summaries, "_single_pass", _single_pass)
    monkeypatch.setattr(summaries, "_llm_json", _doc_llm)
    monkeypatch.setattr(blob_store, "put_file", _put_file)
    monkeypatch.setattr(get_settings(), _FLAG, "")

    yield SimpleNamespace(p=p, org_a=p.org_a, org_b=p.org_b, owner=owner_b,
                          owner_a=owner_a, meeting=mid_b, meeting_a=mid_a,
                          box=box, calls=calls, state=state)

    with p.admin_engine.begin() as c:
        for e in (owner_b, owner_a):
            c.execute(text("DELETE FROM pm_tasks WHERE lower(created_by) = :e"),
                      {"e": e})
            c.execute(text("DELETE FROM pm_projects WHERE lower(personal_owner) = :e"),
                      {"e": e})
            c.execute(text("DELETE FROM email_accounts WHERE user_id = :e"), {"e": e})
            c.execute(text("DELETE FROM copilot_config WHERE owner_email = :e"),
                      {"e": e})
        c.execute(text("DELETE FROM meeting WHERE id = ANY(CAST(:ids AS uuid[]))"),
                  {"ids": [mid_b, mid_a]})
        c.execute(text("DELETE FROM app_user WHERE email = ANY(:e)"),
                  {"e": [owner_b, owner_a]})


def _flag(value: str) -> None:
    """Change the flag on the live settings object, as a reload does."""
    setattr(get_settings(), _FLAG, value)


@asynccontextmanager
async def _app_role(rig: Any, org: str | None = None) -> AsyncIterator[None]:
    """Point the shared engine at the app role. Bind ``org`` when given."""
    token = bind_tenant(org) if org else None
    try:
        url = rig.p.app_url.render_as_string(hide_password=False)
        async with tenant_engine_scope(url):
            yield
    finally:
        release_tenant(token)


async def _auto(rig: Any, meeting_id: str | None = None, *,
                ambient: str | None = None) -> dict:
    async with _app_role(rig, ambient):
        got = await dispatch.auto_dispatch(meeting_id or rig.meeting, rig.owner)
        assert current_tenant() == ambient, "auto_dispatch leaked its binding"
    return got


async def _regenerate(rig: Any, items: list[dict[str, Any]]) -> None:
    """Run ``generate_notes`` as the job runs it: the app role, NO tenant
    bound. Its own call of ``auto_dispatch`` is the real one."""
    rig.state["notes"] = {"title": "Pricing", "overview": "We priced it.",
                          "action_items": items}
    with rig.p.admin_engine.begin() as c:
        run = str(c.execute(text(
            "INSERT INTO summary_run (meeting_id, organization_id, kind, "
            "status, stage) VALUES (CAST(:m AS uuid), CAST(:o AS uuid), "
            "'summary', 'queued', 'queued') RETURNING id"),
            {"m": rig.meeting, "o": rig.org_b}).scalar_one())
    async with _app_role(rig):
        await summaries.generate_notes(rig.meeting, run, rig.owner)
        assert current_tenant() is None
    with rig.p.admin_engine.connect() as c:
        status, error = c.execute(text(
            "SELECT status, error FROM summary_run WHERE id = CAST(:r AS uuid)"),
            {"r": run}).one()
    assert status == "done", error


def _rows(rig: Any, mid: str | None = None) -> list[Any]:
    with rig.p.admin_engine.connect() as c:
        return list(c.execute(text(
            "SELECT id::text AS id, description, kind, status, dispatch_ref, "
            "dispatch_error, organization_id::text AS org FROM action_item "
            "WHERE meeting_id = CAST(:m AS uuid) ORDER BY created_at, description"),
            {"m": mid or rig.meeting}))


def _only(rig: Any, description: str) -> str:
    [row] = [r for r in _rows(rig) if r.description == description]
    return row.id


def _held(rig: Any) -> list[str]:
    return sorted(r.description for r in _rows(rig)
                  if r.status == "draft" and r.dispatch_ref is None
                  and actions.is_held(r.dispatch_error))


def _tasks(rig: Any) -> list[tuple[str, str]]:
    """(owner, org) of each pm_task of the two owners."""
    with rig.p.admin_engine.connect() as c:
        return [tuple(r) for r in c.execute(text(
            "SELECT lower(created_by), organization_id::text FROM pm_tasks "
            "WHERE lower(created_by) = ANY(:e) ORDER BY created_at"),
            {"e": [rig.owner, rig.owner_a]})]


def _user(rig: Any) -> UserContext:
    return UserContext(email=rig.owner, role=UserRole.EMPLOYEE,
                       organization_id=rig.org_b)


def _acts(rig: Any) -> tuple[int, int, int, int]:
    """(sends, drafts, documents, tasks) so far."""
    return (len(rig.box.sent), len(rig.box.drafts), len(rig.calls["blob"]),
            len(_tasks(rig)))


def _seed_b(rig: Any, *items: dict[str, Any]) -> dict[str, str]:
    with rig.p.admin_engine.begin() as c:
        return {i["description"]: _draft_row(c, rig.org_b, rig.meeting, i)
                for i in items}


# ── notes-auto-flag-off-dark ─────────────────────────────────────────────────


@pytest.mark.parametrize("flag", ["", "other-org", "  "],
                         ids=["empty", "other-org", "blank"])
async def test_flag_off_is_dark(rig, flag) -> None:
    _seed_b(rig, TASK, EMAIL, DOC)
    before_b, before_a = _rows(rig), _rows(rig, rig.meeting_a)
    _flag(flag)
    got = await _auto(rig)
    assert got == _OFF
    assert _acts(rig) == (0, 0, 0, 0)
    assert rig.calls["sessions"] == [], "the run opened a session with the flag off"
    assert rig.calls["load"] == [], "the run loaded the settings with the flag off"
    assert rig.calls["doc_llm"] == [] and rig.calls["unbound"] == []
    assert _rows(rig) == before_b and _rows(rig, rig.meeting_a) == before_a


async def test_flag_off_through_generate_notes(rig) -> None:
    """The real job path: notes are written, and the run acts on nothing."""
    await _regenerate(rig, [TASK, EMAIL, DOC])
    assert _acts(rig) == (0, 0, 0, 0)
    assert all(r.status == "draft" and r.dispatch_ref is None for r in _rows(rig))
    assert len(_rows(rig)) == 3


# ── notes-auto-flag-on-in-org ────────────────────────────────────────────────


@pytest.mark.parametrize("which", ["star", "org-id"])
async def test_flag_on_dispatches_in_the_meetings_org(rig, which) -> None:
    before_a = _rows(rig, rig.meeting_a)
    _flag("*" if which == "star" else f"other, {rig.org_b.upper()}")
    await _regenerate(rig, [TASK, EMAIL, DOC])
    b = rig.org_b
    assert rig.box.sent == [], "a background run SENT mail"
    [draft] = rig.box.drafts
    assert draft["to"] == [ATTENDEE]
    assert rig.box.orgs == [b]
    assert _tasks(rig) == [(rig.owner, b)]
    # Task 6270: nobody clicked, so the task is no act by hand.
    with rig.p.admin_engine.connect() as c:
        assert c.execute(text(
            "SELECT source FROM pm_tasks WHERE lower(created_by) = :e"),
            {"e": rig.owner}).scalar_one() == "automation"
    assert [org for org, _ in rig.calls["blob"]] == [b]
    assert rig.calls["doc_llm"] == [b]
    assert rig.calls["load"] == [b], "the settings were not read in org B"
    assert set(rig.calls["sessions"]) == {b}
    assert rig.calls["unbound"] == []
    rows = {r.description: r for r in _rows(rig)}
    assert {d: (r.status, r.org) for d, r in rows.items()} == {
        TASK["description"]: ("created", b), EMAIL["description"]: ("created", b),
        DOC["description"]: ("created", b)}
    assert rows[EMAIL["description"]].dispatch_ref == "draft:draft-1"
    assert rows[DOC["description"]].dispatch_ref.startswith("artifact:")
    # Org A did not move.
    assert _rows(rig, rig.meeting_a) == before_a


async def test_flag_on_follows_the_members_settings(rig) -> None:
    """The settings are read in the bound session. An unbound read sees no
    row under RLS and gives the defaults, which say yes to every kind."""
    with rig.p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE copilot_config SET auto_dispatch_tasks = false, "
            "auto_dispatch_docs = false WHERE owner_email = :e"), {"e": rig.owner})
    _seed_b(rig, TASK, EMAIL, DOC)
    _flag("*")
    got = await _auto(rig)
    assert got == {"dispatched": 1, "failed": 0, "skipped": 2}
    assert _acts(rig) == (0, 1, 0, 0)


# ── notes-auto-settings-fail-closed ──────────────────────────────────────────


def _kinds_off(rig: Any) -> None:
    with rig.p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE copilot_config SET auto_dispatch_tasks = false, "
            "auto_dispatch_emails = false, auto_dispatch_docs = false "
            "WHERE owner_email = :e"), {"e": rig.owner})


@pytest.mark.parametrize("how", ["bad-row", "bad-statement"])
async def test_a_failed_settings_read_dispatches_nothing(
    rig, monkeypatch, how,
) -> None:
    """The member turned every kind off. The read of that row fails. The
    defaults say every kind is on, so a read that falls back to them would
    act against the member's choice. The run must act on nothing."""
    from gateway.routes.notes import settings as notes_settings

    _kinds_off(rig)
    if how == "bad-row":
        # A value that is not an object: the mapping of the row raises.
        with rig.p.admin_engine.begin() as c:
            c.execute(text(
                "UPDATE copilot_config SET template_instructions = "
                "CAST('[1]' AS jsonb) WHERE owner_email = :e"), {"e": rig.owner})
    else:
        # A statement that fails in the bound session.
        monkeypatch.setattr(notes_settings, "_SETTINGS_SQL",
                            "SELECT * FROM copilot_config_b2_missing "
                            "WHERE owner_email = :e")
    _seed_b(rig, TASK, EMAIL, DOC)
    _flag("*")
    got = await _auto(rig)
    assert got == _NOTHING, got
    assert _acts(rig) == (0, 0, 0, 0), (
        "a failed settings read turned the kinds on")
    assert rig.calls["doc_llm"] == []
    assert all(r.status == "draft" and r.dispatch_ref is None for r in _rows(rig))


async def test_a_working_read_with_every_kind_off_dispatches_nothing(rig) -> None:
    _kinds_off(rig)
    _seed_b(rig, TASK, EMAIL, DOC)
    _flag("*")
    assert await _auto(rig) == {"dispatched": 0, "failed": 0, "skipped": 3}
    assert _acts(rig) == (0, 0, 0, 0)


async def test_a_missing_settings_row_gives_the_defaults(rig) -> None:
    """No row is the shipped choice: every kind is on."""
    with rig.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM copilot_config WHERE owner_email = :e"),
                  {"e": rig.owner})
    _seed_b(rig, TASK, EMAIL, DOC)
    _flag("*")
    assert await _auto(rig) == {"dispatched": 3, "failed": 0, "skipped": 0}
    assert _acts(rig) == (0, 1, 1, 1)


async def test_a_meeting_with_no_owner_reads_the_settings_of_the_trigger(
    rig,
) -> None:
    with rig.p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE copilot_config SET auto_dispatch_tasks = false, "
            "auto_dispatch_docs = false WHERE owner_email = :e"), {"e": rig.owner})
        c.execute(text("UPDATE meeting SET owner_email = NULL "
                       "WHERE id = CAST(:m AS uuid)"), {"m": rig.meeting})
    _seed_b(rig, TASK, EMAIL, DOC)
    _flag("*")
    assert await _auto(rig) == {"dispatched": 1, "failed": 0, "skipped": 2}
    assert _acts(rig) == (0, 1, 0, 0)


# ── notes-auto-flag-other-org ────────────────────────────────────────────────


async def test_flag_on_for_another_org_only_acts_on_nothing(rig) -> None:
    _seed_b(rig, TASK, EMAIL, DOC)
    before_a = _rows(rig, rig.meeting_a)
    _flag(rig.org_a)
    assert await _auto(rig) == _OFF
    assert await _auto(rig, ambient=rig.org_b) == _OFF
    assert _acts(rig) == (0, 0, 0, 0)
    assert rig.calls["sessions"] == [] and rig.calls["load"] == []
    assert _rows(rig, rig.meeting_a) == before_a


# ── notes-auto-ambient-mismatch, notes-auto-unresolved ───────────────────────


async def test_an_ambient_tenant_of_another_org_acts_on_nothing(rig) -> None:
    _seed_b(rig, TASK, EMAIL, DOC)
    before_b, before_a = _rows(rig), _rows(rig, rig.meeting_a)
    _flag("*")
    got = await _auto(rig, ambient=rig.org_a)
    assert got == _NOTHING
    assert _acts(rig) == (0, 0, 0, 0)
    assert rig.calls["sessions"] == [] and rig.calls["load"] == []
    assert _rows(rig) == before_b and _rows(rig, rig.meeting_a) == before_a


@pytest.mark.parametrize("meeting_id", ["missing", "not-a-uuid", ""])
async def test_an_unresolved_meeting_acts_on_nothing(rig, meeting_id) -> None:
    _seed_b(rig, TASK, EMAIL)
    before_b, before_a = _rows(rig), _rows(rig, rig.meeting_a)
    _flag("*")
    mid = str(uuid.uuid4()) if meeting_id == "missing" else meeting_id
    async with _app_role(rig):
        got = await dispatch.auto_dispatch(mid, rig.owner)
    assert got == _NOTHING
    assert _acts(rig) == (0, 0, 0, 0)
    assert rig.calls["sessions"] == []
    assert _rows(rig) == before_b and _rows(rig, rig.meeting_a) == before_a


# ── notes-auto-4829-recheck ──────────────────────────────────────────────────


async def test_4829_a_regenerate_after_an_act_never_mails_twice(rig) -> None:
    """The key case. The flag is on for every step that acts."""
    _flag("*")
    # 1. The first generate: the background run drafts the email to Dev.
    #    A draft is an email act, so it stores acted_to = dev@.
    await _regenerate(rig, [EMAIL])
    assert (len(rig.box.sent), len(rig.box.drafts)) == (0, 1)
    assert rig.box.drafts[0]["to"] == [ATTENDEE]

    # 2. A regenerate: a reworded copy to Dev, and a new item to Priya. The
    #    copy is inserted HELD. The run drafts only the item to Priya.
    await _regenerate(rig, [REWORDED, TO_PRIYA])
    assert _held(rig) == [REWORDED["description"]]
    assert [d["to"] for d in rig.box.drafts] == [[ATTENDEE], [PRIYA]]
    assert rig.box.sent == []

    # 3. The recheck of the claim. "Kumar" is D. Kumar at the insert, so the
    #    item is a normal draft. The flag is off for that generate, so no run
    #    takes it. Then the member renames Dev to "Dev Kumar" and removes
    #    D. Kumar. Now "Kumar" is dev@, and dev@ got the first draft.
    with rig.p.admin_engine.begin() as c:
        c.execute(text("UPDATE meeting SET attendees = CAST(:a AS jsonb) "
                       "WHERE id = CAST(:m AS uuid)"),
                  {"a": json.dumps([*_PEOPLE, {"name": "D. Kumar", "email": KUMAR}]),
                   "m": rig.meeting})
    _flag("")
    await _regenerate(rig, [REWORDED, TO_PRIYA, TO_KUMAR])
    kumar = _only(rig, TO_KUMAR["description"])
    assert TO_KUMAR["description"] not in _held(rig), "the insert held it already"
    with rig.p.admin_engine.begin() as c:
        c.execute(text("UPDATE meeting SET attendees = CAST(:a AS jsonb) "
                       "WHERE id = CAST(:m AS uuid)"),
                  {"a": json.dumps([{"name": "Dev Kumar", "email": ATTENDEE},
                                    {"name": "Priya", "email": PRIYA}]),
                   "m": rig.meeting})
    _flag("*")
    await _auto(rig, ambient=rig.org_b)
    assert [d["to"] for d in rig.box.drafts] == [[ATTENDEE], [PRIYA]], (
        "the background run drafted a second email to dev@: the recheck of "
        "_claim did not hold it")
    assert TO_KUMAR["description"] in _held(rig), "the recheck did not mark it"

    # 4. A click after the background drafts goes through the same claim.
    async with _app_role(rig, rig.org_b):
        for row in _rows(rig):
            await dispatch.dispatch_action(row.id, user=_user(rig))
        again = await dispatch.dispatch_action(kumar, user=_user(rig))
    assert rig.box.sent == [], "a click sent a mail after the background draft"
    assert [d["to"] for d in rig.box.drafts] == [[ATTENDEE], [PRIYA]]
    assert (again.dispatch_ref, again.dispatch_error) == (None, actions.DUPLICATE_ITEM)
    # 5. One more background run acts on nothing.
    await _auto(rig)
    assert _acts(rig) == (0, 2, 0, 0)


# ── notes-auto-double-run-once ───────────────────────────────────────────────


async def test_two_racing_runs_and_a_retry_act_once(rig) -> None:
    ids = _seed_b(rig, TASK, EMAIL, DOC)
    _flag("*")
    async with _app_role(rig):
        first, second = await asyncio.gather(
            dispatch.auto_dispatch(rig.meeting, rig.owner),
            dispatch.auto_dispatch(rig.meeting, rig.owner))
    assert _acts(rig) == (0, 1, 1, 1), "two runs acted on one item twice"
    assert first["dispatched"] + second["dispatched"] == 3
    third = await _auto(rig)
    assert third == _NOTHING
    assert _acts(rig) == (0, 1, 1, 1)
    rows = {r.id: r for r in _rows(rig)}
    assert all(rows[a].status == "created" for a in ids.values())


# ── notes-auto-flag-reload ───────────────────────────────────────────────────


async def test_a_flag_change_applies_with_no_restart(rig, monkeypatch) -> None:
    _seed_b(rig, TASK)
    monkeypatch.setattr(get_settings(), _FLAG, "")
    assert await _auto(rig) == _OFF
    assert _acts(rig) == (0, 0, 0, 0)
    monkeypatch.setattr(get_settings(), _FLAG, rig.org_b)
    assert await _auto(rig) == {"dispatched": 1, "failed": 0, "skipped": 0}
    assert _tasks(rig) == [(rig.owner, rig.org_b)]
    monkeypatch.setattr(get_settings(), _FLAG, "")
    _seed_b(rig, _item("Order the badges", "task"))
    assert await _auto(rig) == _OFF
    assert len(_tasks(rig)) == 1


def test_this_suite_is_in_the_r8_must_run_list() -> None:
    assert "tests/unit/test_notes_auto_dispatch_flag_r8.py" in r8_lists.must_run()
