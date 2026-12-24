"""WS-STU I10b-1 on a REAL database: a revoke pauses a live trigger (R8).

Spec: ``project-docs/specs/ai_studio_rows/I10b.md``. Code: ``publish.pause_facts``
and ``publish.trigger_pause``, which apply the enable rule of I1b
(``publish._first_unmet_trigger``) to ``published_by`` of the live version, in
the org of the workflow row. The hermetic half is
``test_workflows_trigger_pause.py``.

The world is a dedicated copy of the promoted catalog, as a role that is NOT a
superuser, NOT the owner and has NO BYPASSRLS. Two orgs. The Studio package
of each owner and the timer come from the helpers of
``test_workflows_timer_r8.py``. A connection row is seeded by one INSERT, and
each change of its state goes through the real writer of
``connections/store.py``: ``disconnect``, ``set_status`` and
``mark_needs_reconnect``.

**Acceptance.**

a. A revoke (a ``disconnect`` of the member row of the publisher) pauses the
   schedule. The tick is claimed, and ``workflow_runs`` gains no row.
b. After a reconnect, the next tick runs, and no catch-up run starts.
c. A ``needs_reconnect`` row pauses the trigger.
d. An org need pauses with the same sentence, with and without a connected
   org row (I9b-1).
e. A row of org B never meets a need of org A.
f. The row of another member does not meet the need. The row of the
   publisher does: the met set is the set of ``published_by`` in the org.
g. Timer: a breach that falls due during the pause starts no run after the
   reconnect.

Run (a PRIVATE database, because the fixture drops ``<db>_wfpause``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_workflows_trigger_pause_r8.py -v -rs

Without the database each test SKIPS. A skip is not a pass.
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from tests.unit.r8_roles import alter_role

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from fastapi import HTTPException
from gateway.connections.labels import provider_label
from gateway.routes.workflows import publish, runs, scheduler, unattended
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit.test_workflows_timer_r8 import (
    _TRIVIAL,
    M2_A,
    OWNER_A,
    OWNER_B,
    _armed_at,
    _create,
    _db_iso,
    _drop_database,
    _list,
    _listen,
    _make_package,
    _on_app_role,
    _runs,
    _scan,
    _seed_member,
)

_SNAPSHOT = os.environ.get("_ACB_TENANT_LADDER_URL_AT_LAUNCH")
_URL = (
    _SNAPSHOT
    if _SNAPSHOT is not None
    else os.environ.get("TENANT_LADDER_DATABASE_URL", "")
).strip()

pytestmark = pytest.mark.skipif(
    not _URL,
    reason=(
        "TENANT_LADDER_DATABASE_URL unset — R8 requires a REAL Postgres with "
        "pgvector. A skip here is not a pass; CI must set it. Do NOT export "
        "it as DATABASE_URL."
    ),
)

_APP_ROLE = "acb_app_wfpause"
_APP_PW = "wfpause_scratch_pw"
_SUFFIX = "_wfpause"

TAG = uuid.uuid4().hex[:8]
#: A member need, and an org need (an MCP server is no connector of the list,
#: so a plain name is an org need).
MEMBER_NAME = f"mcp:i10bm-{TAG}"
MEMBER_NEED = {"name": MEMBER_NAME, "as": "member"}
ORG_NEED = f"mcp:i10bo-{TAG}"

#: name -> (the needs of the version, the trigger kind). Each is in org A, by
#: OWNER_A. "Listen A" keeps its name, so the timer helpers find it.
_WORKFLOWS: dict[str, tuple[list[Any], str]] = {
    "Tick A": ([MEMBER_NEED], "schedule"),
    "Manual A": ([MEMBER_NEED], "manual"),
    "Org manual A": ([ORG_NEED], "manual"),
    "Listen A": ([MEMBER_NEED], "event"),
}


def _graph(connections: list[Any]) -> dict[str, Any]:
    return {"nodes": [{"id": "start", "type": "trigger", "position": {"x": 0, "y": 0},
                       "data": {"label": "start", "config": {"connections": connections}}}],
            "edges": []}


def _grant_app_role(ded_admin_url: Any, dedicated: str) -> None:
    with create_engine(ded_admin_url, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE "
            f"rolname='{_APP_ROLE}') THEN CREATE ROLE {_APP_ROLE} LOGIN; "
            f"END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_APP_ROLE} WITH LOGIN PASSWORD '{_APP_PW}' "
            f"NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        c.execute(text(f'GRANT CONNECT ON DATABASE "{dedicated}" TO {_APP_ROLE}'))
        c.execute(text(f"GRANT USAGE ON SCHEMA public TO {_APP_ROLE}"))
        c.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                       f"IN SCHEMA public TO {_APP_ROLE}"))
        c.execute(text("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public "
                       f"TO {_APP_ROLE}"))


@pytest.fixture(scope="module")
def world():
    from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database

    admin_url = make_url(_URL)
    dedicated = f"{admin_url.database}{_SUFFIX}"
    _clone_promoted_database(admin_url, dedicated)
    ded_admin_url = admin_url.set(database=dedicated)
    eng = create_engine(ded_admin_url, future=True)
    _grant_app_role(ded_admin_url, dedicated)
    ns = SimpleNamespace(admin_engine=eng, wf={})
    ns.org = {"A": str(uuid.uuid4()), "B": str(uuid.uuid4())}
    ns.owner = {"A": OWNER_A, "B": OWNER_B}
    ns.app_dsn = admin_url.set(
        database=dedicated, username=_APP_ROLE, password=_APP_PW,
    ).render_as_string(hide_password=False)
    with eng.begin() as conn:
        for tag, oid in ns.org.items():
            conn.execute(text(
                "INSERT INTO organization (id, slug, display_name) VALUES (:id, :s, :s)"),
                {"id": oid, "s": f"wfpause-{tag.lower()}"})
        _seed_member(conn, ns.org["A"], OWNER_A)
        _seed_member(conn, ns.org["A"], M2_A)
        _seed_member(conn, ns.org["B"], OWNER_B)

    async def packages() -> None:
        ns.pkg = {"A": await _make_package(ns.org["A"], OWNER_A),
                  "B": await _make_package(ns.org["B"], OWNER_B)}

    _on_app_role(ns, packages)
    with eng.begin() as conn:
        for name, (needs, _kind) in _WORKFLOWS.items():
            wid = str(uuid.uuid4())
            conn.execute(text(
                "INSERT INTO workflows (id, name, description, owner_email, status, "
                "latest_version, organization_id) VALUES (:id, :n, '', :o, 'published', 1, "
                "CAST(:org AS uuid))"), {"id": wid, "n": name, "o": OWNER_A, "org": ns.org["A"]})
            conn.execute(text(
                "INSERT INTO workflow_versions (workflow_id, version, serialized, graph, "
                "published_by, organization_id) VALUES (:w, 1, CAST(:s AS jsonb), "
                "CAST(:g AS jsonb), :by, CAST(:org AS uuid))"),
                {"w": wid, "s": json.dumps(_TRIVIAL), "g": json.dumps(_graph(needs)),
                 "by": OWNER_A, "org": ns.org["A"]})
            ns.wf[name] = wid
    yield ns
    eng.dispose()
    _drop_database(admin_url, dedicated)


@pytest.fixture
def w(world, monkeypatch):
    """Both orgs on each list and on ``STUDIO_CONNECTION_GATE_ORGS``. No run,
    trigger or connection is left from the last test."""
    from gateway.package_host import flags as host_flags

    monkeypatch.delenv("WORKFLOW_SCHEDULER_ENABLED", raising=False)
    monkeypatch.delenv("IDENTITY_CUTOVER", raising=False)
    world.settings = get_settings()
    monkeypatch.setattr(world.settings, "studio_orgs", "")
    monkeypatch.setattr(world.settings, "studio_connection_gate_orgs",
                        f"{world.org['A']},{world.org['B']}")
    monkeypatch.setattr(host_flags, "package_host_orgs", lambda: frozenset())
    world.unattended_orgs = ""
    monkeypatch.setattr(unattended, "get_settings",
                        lambda: SimpleNamespace(workflow_unattended_orgs=world.unattended_orgs))
    _list(world)
    scheduler._timer_cursor.clear()
    scheduler._timer_warned.clear()
    with world.admin_engine.begin() as c:
        c.execute(text("DELETE FROM workflow_runs"))
        c.execute(text("DELETE FROM studio_records"))
        c.execute(text("DELETE FROM workflow_triggers WHERE workflow_id = ANY(CAST(:ids AS uuid[]))"),
                  {"ids": list(world.wf.values())})
        c.execute(text("DELETE FROM integration_attention"))
        c.execute(text("DELETE FROM integration_connections WHERE provider LIKE :p"),
                  {"p": f"%{TAG}%"})
    return world


# ── Helpers ─────────────────────────────────────────────────────────────────


def _connect(w: Any, provider: str, *, org: str = "A", member: str | None = OWNER_A) -> str:
    """One ``connected`` row, seeded. The tests change its state only through
    the real writers of ``connections/store.py``."""
    with w.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO integration_connections (organization_id, provider, owning_app, "
            "scope_kind, member_email, status) VALUES (CAST(:o AS uuid), :p, 'integrations', "
            ":k, :m, 'connected') RETURNING id"),
            {"o": w.org[org], "p": provider, "k": "member" if member else "org",
             "m": member}).scalar())


def _store(w: Any, op: str, cid: str, org: str = "A") -> None:
    """Run one real writer of the registry on the app role, in the org."""
    from gateway.connections import store
    from gateway.db import tenant_session

    async def body() -> None:
        async with tenant_session(w.org[org]) as db:
            if op == "disconnect":
                assert await store.disconnect(db, w.org[org], cid) is not None
            elif op == "reconnect":
                assert await store.set_status(db, w.org[org], cid, "connected", None) is not None
            elif op == "needs_reconnect":
                await store.mark_needs_reconnect(db, w.org[org], cid, "expired")

    _on_app_role(w, body)


def _status(w: Any, cid: str) -> str:
    with w.admin_engine.connect() as c:
        return str(c.execute(text(
            "SELECT status FROM integration_connections WHERE id = CAST(:i AS uuid)"),
            {"i": cid}).scalar_one())


def _arm_tick(w: Any, name: str = "Tick A") -> datetime:
    """An armed schedule of every minute, last fired ten minutes ago. Returns
    that time."""
    with w.admin_engine.begin() as c:
        return c.execute(text(
            "INSERT INTO workflow_triggers (workflow_id, kind, config, enabled, "
            "last_fired_at, organization_id) VALUES (CAST(:w AS uuid), 'schedule', "
            "CAST(:c AS jsonb), true, date_trunc('minute', now()) - interval '10 minutes', "
            "CAST(:o AS uuid)) RETURNING last_fired_at"),
            {"w": w.wf[name], "c": json.dumps({"cron": "* * * * *"}), "o": w.org["A"]}
        ).scalar_one()


def _last_fired(w: Any, name: str = "Tick A") -> datetime:
    with w.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT last_fired_at FROM workflow_triggers WHERE workflow_id = CAST(:w AS uuid)"),
            {"w": w.wf[name]}).scalar_one()


def _tick(w: Any, now: datetime) -> int:
    return _on_app_role(w, lambda: scheduler._scan_org(w.org["A"], now))


def _manual(w: Any, name: str) -> Any:
    member = SimpleNamespace(email=OWNER_A)

    async def go() -> Any:
        try:
            return await runs.run_workflow(w.wf[name], runs.RunRequest(), user=member)
        except HTTPException as exc:
            return exc

    return _on_app_role(w, go, ambient=w.org["A"])


def _paused(out: Any, sentence: str) -> bool:
    return (isinstance(out, HTTPException) and out.status_code == 409
            and out.detail == sentence + publish.NOTHING_RAN)


MEMBER_PAUSE = publish.PAUSED_TEXT.format(label=provider_label(MEMBER_NAME))
ORG_PAUSE = publish.PAUSED_TEXT.format(label=provider_label(ORG_NEED))


# ── a, b. A revoke pauses the schedule, and a reconnect runs it again ───────


def test_a_revoke_pauses_the_schedule_and_a_reconnect_starts_no_catch_up(w) -> None:
    cid = _connect(w, MEMBER_NAME)
    last = _arm_tick(w)
    now = last + timedelta(minutes=10, seconds=5)
    assert _tick(w, now) == 1
    assert len(_runs(w, "Tick A")) == 1

    _store(w, "disconnect", cid)
    assert _status(w, cid) == "disconnected"
    paused_at = now + timedelta(minutes=1)
    assert _tick(w, paused_at) == 0
    assert _last_fired(w) > now - timedelta(minutes=1), "the paused tick was not claimed"
    assert len(_runs(w, "Tick A")) == 1, "a paused tick wrote a run row"

    _store(w, "reconnect", cid)
    later = paused_at + timedelta(minutes=4)  # four ticks passed
    assert _tick(w, later) == 1
    assert _tick(w, later) == 0
    assert len(_runs(w, "Tick A")) == 2, "a catch-up run started"


# ── c. needs_reconnect ──────────────────────────────────────────────────────


def test_a_row_that_needs_a_reconnect_pauses_the_trigger(w) -> None:
    cid = _connect(w, MEMBER_NAME)
    _store(w, "needs_reconnect", cid)
    assert _status(w, cid) == "needs_reconnect"
    last = _arm_tick(w)
    assert _tick(w, last + timedelta(minutes=10, seconds=5)) == 0
    assert _last_fired(w) > last
    assert _runs(w, "Tick A") == []
    assert _paused(_manual(w, "Manual A"), MEMBER_PAUSE)


# ── d. The org need and its privacy (I9b-1) ─────────────────────────────────


def test_an_org_need_pauses_with_one_sentence_with_or_without_an_org_row(w) -> None:
    without = _manual(w, "Org manual A")
    _connect(w, ORG_NEED, member=None)
    with_row = _manual(w, "Org manual A")
    assert _paused(without, ORG_PAUSE), getattr(without, "detail", without)
    assert _paused(with_row, ORG_PAUSE), getattr(with_row, "detail", with_row)
    assert _runs(w, "Org manual A") == []


# ── e, f. The met set is the set of published_by in the org ─────────────────


def test_a_row_of_org_b_never_meets_a_need_of_org_a(w) -> None:
    _connect(w, MEMBER_NAME, org="B", member=OWNER_A)
    _connect(w, MEMBER_NAME, org="B", member=None)
    assert _paused(_manual(w, "Manual A"), MEMBER_PAUSE)
    assert _runs(w, "Manual A") == []


def test_only_the_row_of_the_publisher_meets_the_need(w) -> None:
    _connect(w, MEMBER_NAME, member=M2_A)
    _connect(w, MEMBER_NAME, member=None)  # an org row never meets a member need
    assert _paused(_manual(w, "Manual A"), MEMBER_PAUSE)
    _connect(w, MEMBER_NAME, member=OWNER_A)
    out = _manual(w, "Manual A")
    assert isinstance(out, dict) and out["status"] == "running", out
    assert len(_runs(w, "Manual A")) == 1


# ── g. The timer ────────────────────────────────────────────────────────────


def test_a_breach_during_the_pause_starts_no_run_after_the_reconnect(w) -> None:
    cid = _connect(w, MEMBER_NAME)
    _listen(w, "Listen A")
    _store(w, "disconnect", cid)
    _scan(w)
    assert _armed_at(w, "Listen A") is None, "a paused timer kept its arm"
    _create(w, "A", due=_db_iso(w, "0 seconds"))
    _scan(w)
    assert _armed_at(w, "Listen A") is None, "a paused timer was armed again"
    assert _runs(w, "Listen A") == []

    _store(w, "reconnect", cid)
    _scan(w)
    assert _armed_at(w, "Listen A") is not None
    _scan(w)
    assert _runs(w, "Listen A") == [], "a breach of the pause started a run"
    # A breach after the new arm runs, so the trigger is live again.
    rid = _create(w, "A", due=_db_iso(w, "0 seconds"))
    _scan(w)
    runs_ = _runs(w, "Listen A")
    assert len(runs_) == 1
    payload = runs_[0].trigger_payload
    payload = payload if isinstance(payload, dict) else json.loads(payload)
    assert payload["record_id"] == rid


# ── h. I10b-2: the read and the arm answer the pause ────────────────────────


def _read(w: Any, name: str) -> Any:
    from gateway.routes.workflows import crud

    member = SimpleNamespace(email=OWNER_A)

    async def go() -> Any:
        return await crud.get_workflow(w.wf[name], user=member)

    return _on_app_role(w, go, ambient=w.org["A"])


def _arm(w: Any, name: str) -> Any:
    """Turn on the one schedule trigger of *name* through the route."""
    member = SimpleNamespace(email=OWNER_A)

    async def go() -> Any:
        return await publish.set_trigger_state(
            w.wf[name], "schedule", publish.TriggerState(enabled=True), user=member)

    return _on_app_role(w, go, ambient=w.org["A"])


def _off_tick(w: Any, name: str = "Tick A") -> None:
    with w.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO workflow_triggers (workflow_id, kind, config, enabled, "
            "organization_id) VALUES (CAST(:w AS uuid), 'schedule', "
            "CAST(:c AS jsonb), false, CAST(:o AS uuid))"),
            {"w": w.wf[name], "c": json.dumps({"cron": "* * * * *"}), "o": w.org["A"]})


def test_the_read_says_paused_until_the_connection_is_written(w) -> None:
    """I10b-2 R1: ``GET /workflows/{id}`` answers the sentence, with no suffix,
    and null once the real writer has stored the connection."""
    assert _read(w, "Manual A")["paused"] == MEMBER_PAUSE
    cid = _connect(w, MEMBER_NAME)
    assert _read(w, "Manual A")["paused"] is None
    _store(w, "disconnect", cid)
    assert _read(w, "Manual A")["paused"] == MEMBER_PAUSE
    _store(w, "reconnect", cid)
    assert _read(w, "Manual A")["paused"] is None


def test_the_arm_answers_the_pause_and_keeps_the_flag(w) -> None:
    """I10b-2 R2: an arm of a paused workflow writes the flag and says
    ``live: false`` with the sentence. After a connect it says ``live: true``."""
    _off_tick(w)
    out = _arm(w, "Tick A")
    assert out["enabled"] is True and out["live"] is False
    assert out["note"] == MEMBER_PAUSE
    _connect(w, MEMBER_NAME)
    again = _arm(w, "Tick A")
    assert again["live"] is True and again["note"] != MEMBER_PAUSE


def test_an_org_need_reads_the_same_sentence_with_or_without_an_org_row(w) -> None:
    """I10b-2 R3 (I9b-1, D5): the read leaks nothing about the org account."""
    without = _read(w, "Org manual A")["paused"]
    _connect(w, ORG_NEED, member=None)
    with_row = _read(w, "Org manual A")["paused"]
    assert without == with_row == ORG_PAUSE


def test_the_suite_is_named_in_the_r8_list() -> None:
    from pathlib import Path

    fences = json.loads((Path(__file__).resolve().parents[2] / "tests" / "fences.json")
                        .read_text(encoding="utf-8"))
    assert "tests/unit/test_workflows_trigger_pause_r8.py" in fences["r8"]["must_run"]

