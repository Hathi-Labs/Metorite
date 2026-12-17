"""SBX-2b-1: the member's own mail in the four CRM timelines, through the
sandbox door (Metorite task 6104).

Spec: ``project-docs/specs/agent_sandbox.md`` §12.2, the slice SBX-2b-1,
done-when 1 to 4, and the owner answer ``7fce21c2`` (Q1, Q2, Q3 and Q5).

**R8 (a real database, as a NOBYPASSRLS role, on a promoted catalog of its
own).** The real ``mint`` and ``lookup``, the real CRM router and the real
door (``SandboxDoorLimits``). Redis is the stand-in of the door kit.

* Done-when 1: member A of org A reads each of the four timelines through
  the door. The answer holds the mail of A's own mailbox only. It holds no
  thread of member A2 of the same org, and no row of org B. A capability of
  org B reads only the mail of org B.
* Done-when 2: a timeline read changes no ``email_messages.is_read`` and no
  row of ``email_thread_status``.
* Done-when 3: a tripwire on the model client and on the embed call sees no
  call during the four reads.
* Done-when 4: with ``SANDBOX_DOOR_ORGS`` empty, and with another org on the
  flag, the door answers 401 for each of the four, and counts no mail read.
* The door counts one mail read for each 200 of a timeline, under the key
  of the org of the row. A record row read adds nothing.

The gate is ``TENANT_LADDER_DATABASE_URL``. A skip is not a pass. Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_sandbox_door_timeline_mail_r8.py -v -rs
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from acb_auth import agent_tokens, sandbox_capabilities

from tests.unit import _branch_zero_tripwire as tripwire
from tests.unit import _sandbox_door_kit as kit
from tests.unit.r8_roles import alter_role
from tests.unit.test_sandbox_capability import _gateway, _scoped, _Seeder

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
        "pgvector. A skip here is not a pass; CI must set it."
    ),
)

_APP_ROLE = "acb_app_sbxmail"
_APP_PW = "sbxmail_scratch_pw"
#: A fresh suffix for each run, so a rerun never meets the rows of a first try.
_RUN = uuid.uuid4().hex[:8]
DOMAIN = "sbxmail.test"
M_A = f"a-{_RUN}@{DOMAIN}"
M_A2 = f"a2-{_RUN}@{DOMAIN}"
M_B = f"b-{_RUN}@{DOMAIN}"
#: The outside address that each of the four records holds.
X = f"x-{_RUN}@client.test"
KINDS = ("leads", "deals", "contacts", "organizations")


def _seed_records(s: _Seeder) -> dict[str, str]:
    """One record of each kind with the email X. The deal reaches X through
    its linked contact (``crm_deal_contacts``)."""
    s.one("INSERT INTO crm_settings (organization_id, access) VALUES"
          " (CAST(:o AS uuid), 'everyone') RETURNING organization_id", o=s.org)
    lead_status = s.one("INSERT INTO crm_lead_statuses (name, position, type, organization_id)"
                        " VALUES ('New', 0, 'open', CAST(:o AS uuid)) RETURNING id", o=s.org)
    deal_status = s.one("INSERT INTO crm_deal_statuses (name, position, type, organization_id)"
                        " VALUES ('Open', 0, 'open', CAST(:o AS uuid)) RETURNING id", o=s.org)
    lead = s.one("INSERT INTO crm_leads (organization_id, lead_name, email, status_id)"
                 " VALUES (CAST(:o AS uuid), 'Mail lead', :x, CAST(:s AS uuid)) RETURNING id",
                 o=s.org, x=X, s=str(lead_status))
    contact = s.one("INSERT INTO crm_contacts (organization_id, first_name, email)"
                    " VALUES (CAST(:o AS uuid), 'Mail', :x) RETURNING id", o=s.org, x=X)
    company = s.one("INSERT INTO crm_companies (organization_id, name, email)"
                    " VALUES (CAST(:o AS uuid), 'Mail Co', :x) RETURNING id", o=s.org, x=X)
    deal = s.one("INSERT INTO crm_deals (organization_id, name, status_id)"
                 " VALUES (CAST(:o AS uuid), 'Mail deal', CAST(:s AS uuid)) RETURNING id",
                 o=s.org, s=str(deal_status))
    s.one("INSERT INTO crm_deal_contacts (organization_id, deal_id, contact_id)"
          " VALUES (CAST(:o AS uuid), CAST(:d AS uuid), CAST(:c AS uuid)) RETURNING deal_id",
          o=s.org, d=str(deal), c=str(contact))
    return {"leads": str(lead), "deals": str(deal), "contacts": str(contact),
            "organizations": str(company)}


def _seed_mailbox(s: _Seeder, member: str, subject: str) -> str:
    """The mailbox of *member*: one unread message from X with *subject*.
    Gives the account id."""
    account = str(s.one(
        "INSERT INTO email_accounts (user_id, provider, email_address,"
        " credentials_encrypted, organization_id) VALUES (:u, 'microsoft', :u, 'x',"
        " CAST(:o AS uuid)) RETURNING id", u=member, o=s.org))
    s.one("INSERT INTO email_messages (account_id, provider_message_id, thread_id, folder,"
          " from_address, to_addresses, subject, snippet, is_read, received_at,"
          " organization_id) VALUES (CAST(:a AS uuid), :pm, :t, 'inbox', CAST(:f AS jsonb),"
          " CAST(:to AS jsonb), :s, :s, false, :r, CAST(:o AS uuid)) RETURNING id",
          a=account, pm=f"pm-{_RUN}-{member}", t=f"thread-{_RUN}-{member}",
          f=json.dumps({"email": X, "name": "X"}),
          to=json.dumps([{"email": member, "name": "M"}]), s=subject,
          r=datetime.now(UTC), o=s.org)
    return account


@pytest.fixture(scope="module")
def world():
    """A private promoted catalog, two tenants with the four records and
    three mailboxes, and a NOBYPASSRLS app role."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database

    admin_url = make_url(_URL)
    dedicated = f"{admin_url.database}_sbxmail"
    _clone_promoted_database(admin_url, dedicated)
    ded_admin_url = admin_url.set(database=dedicated)
    eng = create_engine(ded_admin_url, future=True)
    with create_engine(ded_admin_url, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE "
            f"rolname='{_APP_ROLE}') THEN CREATE ROLE {_APP_ROLE} LOGIN; END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_APP_ROLE} WITH LOGIN PASSWORD '{_APP_PW}' "
                   f"NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        c.execute(text(f'GRANT CONNECT ON DATABASE "{dedicated}" TO {_APP_ROLE}'))
        c.execute(text(f"GRANT USAGE ON SCHEMA public TO {_APP_ROLE}"))
        c.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                       f"IN SCHEMA public TO {_APP_ROLE}"))
        c.execute(text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {_APP_ROLE}"))

    org_a, org_b = str(uuid.uuid4()), str(uuid.uuid4())
    with eng.begin() as c:
        for oid, slug in ((org_a, f"sbxmail-a-{_RUN}"), (org_b, f"sbxmail-b-{_RUN}")):
            c.execute(text("INSERT INTO organization (id, slug, display_name) "
                           "VALUES (:id, :slug, :slug)"), {"id": oid, "slug": slug})
    a, b = _Seeder(eng, org_a), _Seeder(eng, org_b)
    a.member(M_A, ["feature:crm"])
    a.member(M_A2, ["feature:crm"])
    b.member(M_B, ["feature:crm"])
    w = SimpleNamespace(
        admin=eng, org_a=org_a, org_b=org_b,
        records_a=_seed_records(a), records_b=_seed_records(b),
        subject_a=f"SENT-A-{_RUN}", subject_a2=f"SENT-A2-{_RUN}", subject_b=f"SENT-B-{_RUN}",
        app_dsn=admin_url.set(database=dedicated, username=_APP_ROLE, password=_APP_PW)
        .render_as_string(hide_password=False),
    )
    w.account_a = _seed_mailbox(a, M_A, w.subject_a)
    w.account_a2 = _seed_mailbox(a, M_A2, w.subject_a2)
    w.account_b = _seed_mailbox(b, M_B, w.subject_b)
    a.one("INSERT INTO email_thread_status (account_id, thread_id, status)"
          " VALUES (CAST(:a AS uuid), :t, 'needs_reply') RETURNING account_id",
          a=w.account_a, t=f"thread-{_RUN}-{M_A}")
    yield w
    eng.dispose()
    maint = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with maint.connect() as c:
        c.execute(text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                       "WHERE datname = :d AND pid <> pg_backend_pid()"), {"d": dedicated})
        c.execute(text(f'DROP DATABASE IF EXISTS "{dedicated}"'))
    maint.dispose()


def _door_fixture(monkeypatch: pytest.MonkeyPatch, world: Any, orgs: str) -> Any:
    from acb_auth import access as access_module
    from acb_auth import deps
    from acb_auth.access import invalidate as invalidate_access
    from acb_common import get_settings, tenant_redis

    settings = get_settings()
    monkeypatch.setattr(settings, "sandbox_door_orgs", orgs)
    monkeypatch.setattr(settings, "self_serve_signup_enabled", "")
    monkeypatch.setattr(settings, "crm_enabled", True)
    monkeypatch.setattr(settings, "crm_orgs", "*")
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.setenv("ALLOWED_EMAIL_DOMAIN", DOMAIN)
    monkeypatch.setattr(access_module, "_tables_missing", False)
    invalidate_access()
    store = kit.FakeRedis()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: store)
    armed = tripwire.arm(monkeypatch, deps)
    return SimpleNamespace(world=world, redis=store, armed=armed)


@pytest.fixture
def door(monkeypatch: pytest.MonkeyPatch, world: Any):
    """The real door, with the flag on for every org."""
    from acb_auth.access import invalidate as invalidate_access

    try:
        yield _door_fixture(monkeypatch, world, "*")
    finally:
        invalidate_access()
    tripwire.assert_clean()


async def _get(door: Any, token: str, path: str) -> Any:
    import httpx

    async def go() -> Any:
        transport = httpx.ASGITransport(app=_gateway(door.armed))
        async with httpx.AsyncClient(transport=transport, base_url="http://gw") as client:
            return await client.get(path, headers={"X-Sandbox-Capability": token})

    return await _scoped(door.world, go)


async def _mint(world: Any, **over: Any) -> Any:
    args: dict[str, Any] = {
        "org": world.org_a, "member": M_A, "run_id": f"run-{_RUN}",
        "thread_id": f"thread-{_RUN}", "phase": "run", "read_scopes": ("crm:read",),
    }
    args.update(over)
    return await _scoped(world, lambda: sandbox_capabilities.mint(**args))


def _subjects(body: Any) -> set[str]:
    return {str(e["email_thread"]["subject"]) for e in body.get("entries", [])
            if e.get("kind") == "email_thread" and e.get("email_thread")}


def _mail_key(org: str, token: str) -> str:
    from acb_auth import sandbox_door_faults

    return (f"cc:{org}:{sandbox_door_faults.MAIL_READS_NAMESPACE}:"
            f"{agent_tokens.hash_token(token)}")


def _snapshot(world: Any) -> tuple[Any, Any]:
    from sqlalchemy import text

    with world.admin.connect() as c:
        messages = c.execute(text("SELECT id, is_read FROM email_messages ORDER BY id")).fetchall()
        status = c.execute(text(
            "SELECT account_id, thread_id, status, last_message_id, classified_at"
            " FROM email_thread_status ORDER BY account_id, thread_id")).fetchall()
    return [tuple(r) for r in messages], [tuple(r) for r in status]


def test_the_app_role_has_no_bypassrls(world: Any) -> None:
    """R8: the reads run as a role that RLS binds. Mutation: give the role
    BYPASSRLS -> red."""
    from sqlalchemy import create_engine, text

    eng = create_engine(world.app_dsn)
    try:
        with eng.connect() as c:
            row = c.execute(text("SELECT rolsuper, rolbypassrls FROM pg_roles "
                                 "WHERE rolname = current_user")).first()
    finally:
        eng.dispose()
    assert row is not None and not row[0] and not row[1]


async def test_each_timeline_holds_only_the_mail_of_the_member(door: Any) -> None:
    """Done-when 1 (Q1, Q5). Each of the four timelines of org A answers 200
    through the door with the thread of A's own mailbox. It holds no thread
    of A2 (same org, same sender) and no thread of org B. A capability of
    org B reads only the thread of org B, and a record of org B is 404 to a
    capability of org A.

    Mutation: drop the ``user_id = :uid`` scope of ``_email_account_scope``,
    or bind ``:uid`` to a value of the request -> red."""
    w = door.world
    minted = await _mint(w)
    for kind in KINDS:
        answer = await _get(door, minted.token, f"/crm/{kind}/{w.records_a[kind]}/timeline")
        assert answer.status_code == 200, (kind, answer.text)
        seen = _subjects(answer.json())
        assert w.subject_a in seen, (kind, seen)
        assert w.subject_a2 not in seen, (kind, "a thread of another member")
        assert w.subject_b not in seen, (kind, "a thread of org B")
        cross = await _get(door, minted.token, f"/crm/{kind}/{w.records_b[kind]}/timeline")
        assert cross.status_code == 404, (kind, "a record of org B", cross.status_code)
    minted_b = await _mint(w, org=w.org_b, member=M_B, run_id=f"run-b-{_RUN}")
    for kind in KINDS:
        answer = await _get(door, minted_b.token, f"/crm/{kind}/{w.records_b[kind]}/timeline")
        assert answer.status_code == 200, (kind, answer.text)
        seen = _subjects(answer.json())
        assert seen == {w.subject_b}, (kind, seen)


async def test_a_timeline_read_changes_no_mail_row(door: Any) -> None:
    """Done-when 2 (AD-11, the pin P-1 of §19.10a.2). The four reads change
    no ``is_read`` and no row of ``email_thread_status``.

    Mutation: mark the threads of the timeline read, or write a status in
    ``_email_entries`` -> red."""
    w = door.world
    before = _snapshot(w)
    assert any(not is_read for _id, is_read in before[0]), "an unread message to watch"
    assert before[1], "a thread status to watch"
    minted = await _mint(w, run_id=f"run-snap-{_RUN}")
    for kind in KINDS:
        answer = await _get(door, minted.token, f"/crm/{kind}/{w.records_a[kind]}/timeline")
        assert answer.status_code == 200, (kind, answer.text)
        assert w.subject_a in _subjects(answer.json())
    assert _snapshot(w) == before


async def test_no_model_or_embed_call_during_a_timeline_read(
        door: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Done-when 3 (AD-11, D-EA-7, the pin P-2 of §19.10a.2). A tripwire on
    the model client and on the embed call records no call during the four
    reads.

    Mutation: add a model call or an embed call to the timeline read -> red."""
    import litellm
    from gateway.kb_index import embed as kb_embed

    calls: list[str] = []

    def wire(name: str) -> Any:
        async def trip(*_a: Any, **_k: Any) -> Any:
            calls.append(name)
            raise AssertionError(f"the timeline read called {name}")
        return trip

    monkeypatch.setattr(litellm, "acompletion", wire("litellm.acompletion"))
    monkeypatch.setattr(litellm, "aembedding", wire("litellm.aembedding"))
    for name in ("embed", "relay", "_post"):
        monkeypatch.setattr(kb_embed, name, wire(f"kb_index.embed.{name}"))
    w = door.world
    minted = await _mint(w, run_id=f"run-trip-{_RUN}")
    for kind in KINDS:
        answer = await _get(door, minted.token, f"/crm/{kind}/{w.records_a[kind]}/timeline")
        assert answer.status_code == 200, (kind, answer.text)
    assert calls == []


async def test_the_door_counts_one_mail_read_per_timeline(door: Any) -> None:
    """SBX-2b-1 (Q3): each 200 of a timeline adds 1 to the mail-read count
    of the token, in the org of the row. A record row read adds nothing.

    Mutation: drop the call of ``_count_mail_read`` from the middleware, or
    key the count on an org other than the org of the row -> red."""
    w = door.world
    minted = await _mint(w, run_id=f"run-count-{_RUN}")
    key = _mail_key(w.org_a, minted.token)
    record = await _get(door, minted.token, f"/crm/leads/{w.records_a['leads']}")
    assert record.status_code == 200, record.text
    assert door.redis.counts.get(key, 0) == 0, "a record row holds no mail"
    for n, kind in enumerate(KINDS, start=1):
        answer = await _get(door, minted.token, f"/crm/{kind}/{w.records_a[kind]}/timeline")
        assert answer.status_code == 200, (kind, answer.text)
        assert door.redis.counts.get(key, 0) == n, kind
    assert door.redis.counts.get(_mail_key(w.org_b, minted.token), 0) == 0


@pytest.mark.parametrize("flag", ["empty", "other_org"])
async def test_a_dark_door_answers_401_for_each_timeline(
        monkeypatch: pytest.MonkeyPatch, world: Any, flag: str) -> None:
    """Done-when 4. With ``SANDBOX_DOOR_ORGS`` empty, and with only another
    org on the flag, each of the four timelines answers 401, and the door
    counts no mail read.

    Mutation: open the door with the flag empty, or for an org off the flag
    -> red."""
    from acb_auth.access import invalidate as invalidate_access
    from acb_auth.sandbox_door_faults import MAIL_READS_NAMESPACE

    minted = await _mint(world, run_id=f"run-dark-{flag}-{_RUN}")
    state = _door_fixture(monkeypatch, world, "" if flag == "empty" else world.org_b)
    try:
        for kind in KINDS:
            answer = await _get(state, minted.token,
                                f"/crm/{kind}/{world.records_a[kind]}/timeline")
            assert answer.status_code == 401, (kind, answer.status_code)
    finally:
        invalidate_access()
    assert not [k for k in state.redis.counts if MAIL_READS_NAMESPACE in k]
    tripwire.assert_clean()
