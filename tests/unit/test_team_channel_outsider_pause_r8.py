"""FO-43c rule 7: the tag rule and the pause, at the seam (task 5513).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, the FO-43c
block (done-whens 5 and 6), and ``front_office_apps.md`` §2.7 rule 7. Code:
``gateway/team_channels/run_tools.open_tag_run``, ``audience.ChannelAudience.member_of``
and ``handoff.py``. The spec named this file ``test_team_channel_outsider_pause.py``.
It runs against a database, so it takes the ``_r8`` name.

* **R8** (a REAL Postgres): the phase-4 catalog of
  ``test_h3_rls_promotion_rehearsal``, as its NOSUPERUSER NOBYPASSRLS role,
  through ``tenant_session`` under FORCE RLS. Org A holds Asha and Ben, two
  linked members of the bound group, and Carl, a linked member who is in no
  channel. Dan has a revoked link, and Sue is suspended with an active link.
  Bob is a member of org B with a link in org B.

| Done-when | Test |
|---|---|
| 5. A tag from a participant who maps to no member gets no answer | ``test_dw5_a_tag_gets_no_run`` (each case), ``test_dw5_a_tag_from_org_b_finds_no_channel``, ``test_dw5_the_org_check_holds_when_the_map_names_another_org`` |
| 5. A linked, active participant gets a run as that member | ``test_dw5_a_linked_participant_gets_a_run_as_that_member`` |
| 6. A paused channel sends nothing, and the group gets none | ``test_dw6_a_paused_channel_sends_nothing_to_the_adapter`` |
| 6. The hand-off of a paused run is empty | ``test_dw6_a_paused_run_gets_an_empty_handoff`` |

The notice to the admin in the app is FO-77. It is not in this slice.

The fix round (2026-12-11, F1). ``app_user`` has no RLS on a migrated
ladder. Only the phase-4 catalog of these suites forces it. So the org
clause on ``app_user`` in ``_AUDIENCE_SQL`` is the only tenant guard of that
row on a migrated database. ``test_fix_f1_each_org_clause_of_the_map_holds_without_rls``
reads the map on the admin engine, which RLS does not filter. Each org
clause then has its own red mutant. That test passes on a34a5ee8bd, and the
mutants T3a to T3c fail it.

Mutation table (R7). Each row names a mutation and a test that it breaks.

| # | Mutation | Test that fails | Run |
|---|---|---|---|
| T1 | ``open_tag_run`` takes an email address as the member when no participant maps | ``test_dw5_a_tag_gets_no_run[not_a_participant_by_email]`` | yes, 2026-12-10 |
| T2 | ``open_tag_run`` skips the pause | ``test_dw5_a_tag_gets_no_run[paused_by_an_outsider]``, ``[archived]``, ``test_dw6_a_paused_channel_sends_nothing_to_the_adapter`` | yes, 2026-12-10 |
| T3a | ``_AUDIENCE_SQL`` drops the org clause on ``app_user`` | ``test_fix_f1_each_org_clause_of_the_map_holds_without_rls`` | yes, 2026-12-11 |
| T3b | ``_AUDIENCE_SQL`` drops the org clause on ``whatsapp_member_links`` | ``test_fix_f1_each_org_clause_of_the_map_holds_without_rls`` | yes, 2026-12-11 |
| T3c | ``_AUDIENCE_SQL`` drops both org clauses | ``test_fix_f1_each_org_clause_of_the_map_holds_without_rls`` | yes, 2026-12-11 |
| T4 | ``open_tag_run`` drops its org check of the member (``resolve_organization_id``) | ``test_dw5_the_org_check_holds_when_the_map_names_another_org`` | yes, 2026-12-10 |
| T5 | ``handoff`` skips the pause | ``test_dw6_a_paused_run_gets_an_empty_handoff`` | yes, 2026-12-10 |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_channel_outsider_pause_r8.py -v -rs

Without the database each R8 test SKIPS, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

import dataclasses
import json
import random
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.team_channels", reason="gateway not installed")

from gateway.team_channels import adapters
from gateway.team_channels.audience import channel_audience
from gateway.team_channels.handoff import asker_handoff
from gateway.team_channels.run_tools import ChannelPin, open_tag_run
from gateway.team_channels.send_check import CheckedMessage, TypedRef, send_check
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

TAG = uuid.uuid4().hex[:8]
SALES = f"op{TAG}"
MAKER = "maker@outsider-pause-r8.test"


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    """An R8 suite that CI does not list still skips in silence (CIV-33c-2)."""
    assert "tests/unit/test_team_channel_outsider_pause_r8.py" in r8_lists.must_run()


# ── R8: the fixtures ────────────────────────────────────────────────────────

def _admin_sql(p: Any, org: str, sql: str, **params: Any) -> Any:
    """A seed write as the owner, bound to *org* first."""
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        result = c.execute(text(sql), {"o": org, **params})
        return result.first() if result.returns_rows else None


def _email(key: str) -> str:
    return f"{key}.{TAG}@outsider-pause-r8.test"


def _phone() -> str:
    return "91" + "".join(random.choice("0123456789") for _ in range(10))


def _person(p: Any, org: str, key: str, status: str = "active") -> str:
    return _admin_sql(p, org,
                      "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                      "VALUES (:e, :e, 'employee', :s, CAST(:o AS uuid)) RETURNING id::text",
                      e=_email(key), s=status)[0]


def _link(p: Any, org: str, key: str, status: str = "active") -> str:
    phone = _phone()
    _admin_sql(p, org,
               "INSERT INTO whatsapp_member_links (organization_id, member_email, wa_id, status, "
               "linked_at, revoked_at) VALUES (CAST(:o AS uuid), :e, :w, :s, now(), "
               "CASE WHEN :s = 'revoked' THEN now() END)", e=_email(key), w=phone, s=status)
    return phone


def _group(p: Any, org: str, slug: str, members: list[str]) -> None:
    gid = _admin_sql(p, org,
                     "INSERT INTO org_group (organization_id, slug, display_name, created_by) "
                     "VALUES (CAST(:o AS uuid), :s, :s, 'seed') RETURNING id::text", s=slug)[0]
    for uid in members:
        _admin_sql(p, org,
                   "INSERT INTO org_group_member (group_id, user_id, role, added_by, "
                   "organization_id) VALUES (CAST(:g AS uuid), CAST(:u AS uuid), 'member', "
                   "'seed', CAST(:o AS uuid))", g=gid, u=uid)


def _channel(p: Any, org: str, parts: list[tuple[str, str]], *, kind: str = "whatsapp_group",
             state: str = "active") -> str:
    provider = None if kind == "email" else f"grp-{uuid.uuid4().hex}"
    cid = _admin_sql(p, org,
                     "INSERT INTO team_channels (organization_id, kind, provider_id, title, "
                     "created_by, state, archived_at) VALUES (CAST(:o AS uuid), :k, :g, 'Team', "
                     ":m, :st, CASE WHEN :st = 'archived' THEN now() END) RETURNING id::text",
                     k=kind, g=provider, m=MAKER, st=state)[0]
    for address_kind, address in parts:
        _admin_sql(p, org,
                   "INSERT INTO team_channel_participants (organization_id, channel_id, "
                   "address_kind, address, source) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), "
                   ":k, :a, 'maker')", c=cid, k=address_kind, a=address)
    return cid


def _policy(p: Any, org: str, channel: str) -> None:
    _admin_sql(p, org,
               "INSERT INTO team_channel_policies (organization_id, channel_id, group_subject, "
               "scope, updated_by) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), :s, "
               "CAST(:sc AS jsonb), :m)", c=channel, s=f"group:{SALES}",
               sc=json.dumps({"apps": ["projects"], "projects": []}), m=MAKER)


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 - a fixture
    """The members and links of the module docstring."""
    p = promoted
    a, b = p.org_a, p.org_b
    asha = _person(p, a, "asha")
    ben = _person(p, a, "ben")
    _person(p, a, "carl")
    _person(p, a, "dan")
    _person(p, a, "sue", status="suspended")
    _person(p, b, "bob")
    _group(p, a, SALES, [asha, ben])
    w = SimpleNamespace(p=p, a=a, b=b, dsn=p.app_url.render_as_string(hide_password=False))
    w.wa = {
        "asha": _link(p, a, "asha"),
        "ben": _link(p, a, "ben"),
        "carl": _link(p, a, "carl"),
        "dan": _link(p, a, "dan", status="revoked"),
        "sue": _link(p, a, "sue"),
        "bob": _link(p, b, "bob"),
        "nobody": _phone(),
    }
    yield w
    for org in (a, b):
        with p.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            c.execute(text("DELETE FROM team_channels WHERE created_by = :m"), {"m": MAKER})
            c.execute(text("DELETE FROM whatsapp_member_links WHERE member_email LIKE :t"),
                      {"t": f"%.{TAG}@%"})
            c.execute(text("DELETE FROM org_group WHERE slug LIKE :t"), {"t": f"%{TAG}"})
            c.execute(text("DELETE FROM app_user WHERE email LIKE :t"), {"t": f"%.{TAG}@%"})


class _FakeAdapter:
    """A planted adapter for the kind ``whatsapp_group``."""

    kind = "whatsapp_group"

    def __init__(self) -> None:
        self.sent: list[str] = []

    async def deliver_checked(
        self, channel: Any, message: CheckedMessage, sender: str, *, db: Any,
    ) -> None:
        assert isinstance(message, CheckedMessage)
        self.sent.append(message.text)


@pytest.fixture
def ns(world, monkeypatch):
    """The flag on for org A, and one fake adapter."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "team_channels_orgs", world.a, raising=False)
    fake = _FakeAdapter()
    adapters.register_adapter(fake)
    world.fake = fake
    yield world
    adapters.unregister_adapter(fake.kind)


async def _in(w: Any, org: str, fn: Any) -> Any:
    """Run *fn(db)* in one ``tenant_session`` of *org*, as the app role."""
    from acb_common.db import tenant_session

    async with tenant_engine_scope(w.dsn), tenant_session(org) as db:
        return await fn(db)


def _wa(w: Any, key: str) -> tuple[str, str]:
    return ("wa_id", w.wa[key])


# Each case: the participants of the channel, the tagger, the state of the
# channel, and whether the tagger maps to a member of the audience.
_CASES: dict[str, tuple[list[str], tuple[str, str], str, bool]] = {
    "unlinked_wa_id": (["asha", "nobody"], ("wa", "nobody"), "active", False),
    "revoked_link": (["asha", "dan"], ("wa", "dan"), "active", False),
    "suspended_member": (["asha", "sue"], ("wa", "sue"), "active", False),
    "member_of_another_org": (["asha", "bob"], ("wa", "bob"), "active", False),
    "not_a_participant": (["asha", "ben"], ("wa", "carl"), "active", False),
    "not_a_participant_by_email": (["asha", "ben"], ("email", "carl"), "active", False),
    "paused_by_an_outsider": (["asha", "nobody"], ("wa", "asha"), "active", True),
    "archived": (["asha", "ben"], ("wa", "asha"), "archived", True),
}


def _address(w: Any, how: str, key: str) -> tuple[str, str]:
    return _wa(w, key) if how == "wa" else ("email", _email(key))


@_DB_GATE
@pytest.mark.parametrize("case", sorted(_CASES))
async def test_dw5_a_tag_gets_no_run(ns, case: str) -> None:
    """Done-when 5 and Q6: each case opens no run, so the tag gets no
    answer. The map of the audience says why."""
    keys, (how, who), state, maps = _CASES[case]
    channel = _channel(ns.p, ns.a, [_wa(ns, k) for k in keys], state=state)
    _policy(ns.p, ns.a, channel)
    kind, address = _address(ns, how, who)

    async def _both(db: Any) -> tuple[Any, Any]:
        return (await channel_audience(db, channel),
                await open_tag_run(db, channel, kind, address))

    audience, run = await _in(ns, ns.a, _both)
    assert run is None, case
    assert (audience.member_of(kind, address) == _email(who)) is maps, case
    if maps:
        assert audience.paused


@_DB_GATE
async def test_dw5_a_linked_participant_gets_a_run_as_that_member(ns) -> None:
    """Done-when 5: a linked, active participant gets a run as that member,
    with the asker set. The address may carry the marks of a phone number."""
    channel = _channel(ns.p, ns.a, [_wa(ns, "asha"), _wa(ns, "ben")])
    phone = ns.wa["asha"]
    shown = f"+{phone[:2]} {phone[2:7]} {phone[7:]}"
    run = await _in(ns, ns.a, lambda db: open_tag_run(db, channel, "wa_id", shown))
    assert run is not None
    assert run.reader == run.asker == _email("asha")
    assert run.channel_id == channel and run.organization_id == ns.a
    by_email = _channel(ns.p, ns.a, [("email", _email("ben"))], kind="email")
    ben = await _in(ns, ns.a, lambda db: open_tag_run(db, by_email, "email", _email("BEN")))
    assert ben is not None and ben.asker == _email("ben")


@_DB_GATE
async def test_dw5_the_flag_off_and_a_bad_address_open_no_run(ns, monkeypatch) -> None:
    from acb_common import get_settings

    channel = _channel(ns.p, ns.a, [_wa(ns, "asha"), _wa(ns, "ben")])
    assert await _in(ns, ns.a, lambda db: open_tag_run(db, channel, "wa_id", "not a phone")) is None
    assert await _in(ns, ns.a, lambda db: open_tag_run(db, channel, "fax", "1")) is None
    monkeypatch.setattr(get_settings(), "team_channels_orgs", "", raising=False)
    assert await _in(ns, ns.a, lambda db: open_tag_run(db, channel, *_wa(ns, "asha"))) is None


@_DB_GATE
async def test_dw5_a_tag_from_org_b_finds_no_channel(ns, monkeypatch) -> None:
    """A session of org B does not resolve a channel of org A, also with the
    flag on for both orgs."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "team_channels_orgs", "*", raising=False)
    channel = _channel(ns.p, ns.a, [_wa(ns, "asha")])
    assert await _in(ns, ns.b, lambda db: open_tag_run(db, channel, *_wa(ns, "asha"))) is None
    assert await _in(ns, ns.b, lambda db: open_tag_run(db, channel, *_wa(ns, "bob"))) is None


@_DB_GATE
async def test_dw5_the_org_check_holds_when_the_map_names_another_org(ns, monkeypatch) -> None:
    """Done-when 5, the second guard: a map that names a member of org B
    (a fault of the map) still opens no run. The org check of
    ``open_tag_run`` finds that Bob is no active member of org A. The
    channel has no policy: on 6f2bb3940c the check read ``NO_READER`` of
    the scope, which a missing policy hides, and the run opened."""
    from gateway.team_channels import run_tools

    real = run_tools.channel_audience

    async def _wrong(db: Any, channel_id: Any) -> Any:
        audience = await real(db, channel_id)
        return dataclasses.replace(audience, mapped=(("wa_id", ns.wa["asha"], _email("bob")),))

    monkeypatch.setattr(run_tools, "channel_audience", _wrong)
    channel = _channel(ns.p, ns.a, [_wa(ns, "asha")])
    assert await _in(ns, ns.a, lambda db: open_tag_run(db, channel, *_wa(ns, "asha"))) is None


@_DB_GATE
async def test_dw6_a_paused_channel_sends_nothing_to_the_adapter(ns) -> None:
    """Done-when 6, the group half: a stranger joins during the run. The
    post goes to no adapter, and the hand-off is empty."""
    from gateway.team_channels.store import add_participant

    channel = _channel(ns.p, ns.a, [_wa(ns, "asha"), _wa(ns, "ben")])
    _policy(ns.p, ns.a, channel)
    run = await _in(ns, ns.a, lambda db: open_tag_run(db, channel, *_wa(ns, "asha")))
    assert run is not None
    first = await _in(ns, ns.a, lambda db: adapters.send_to_channel(db, run, "Hello team"))
    assert first.sent and ns.fake.sent == ["Hello team"]
    await _in(ns, ns.a, lambda db: add_participant(
        db, channel, address_kind="wa_id", address=ns.wa["nobody"], source="event"))
    result = await _in(ns, ns.a, lambda db: adapters.send_to_channel(db, run, "Hello again"))
    assert not result.sent and result.reason == "paused:outsider"
    assert ns.fake.sent == ["Hello team"]

    async def _verdict_and_handoff(db: Any) -> tuple[Any, Any]:
        verdict = await send_check(db, run, f"Look: /projects?task={uuid.uuid4()}")
        return verdict, await asker_handoff(db, run, verdict.removed)

    verdict, out = await _in(ns, ns.a, _verdict_and_handoff)
    assert verdict.paused and verdict.message is None and verdict.removed == ()
    assert out.empty
    assert await _in(ns, ns.a, lambda db: open_tag_run(db, channel, *_wa(ns, "asha"))) is None


@_DB_GATE
async def test_dw6_a_paused_run_gets_an_empty_handoff(ns) -> None:
    """Done-when 6: a run whose scope is paused gets no hand-off, also for
    a removed record that the asker could open."""
    channel = _channel(ns.p, ns.a, [_wa(ns, "asha")])
    _policy(ns.p, ns.a, channel)
    run = await _in(ns, ns.a, lambda db: open_tag_run(db, channel, *_wa(ns, "asha")))
    assert run is not None
    paused = dataclasses.replace(
        run, pin=ChannelPin(scope=dataclasses.replace(run.scope, reason="paused:outsider")))
    assert paused.scope.paused and paused.asker == _email("asha")
    ref = TypedRef("task", str(uuid.uuid4()))
    out = await _in(ns, ns.a, lambda db: asker_handoff(db, paused, (ref,)))
    assert out.empty


class _SyncDb:
    """An awaitable ``execute`` over one sync connection, for the call of
    an async read on the admin engine."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    async def execute(self, statement: Any, params: Any = None) -> Any:
        return self.conn.execute(statement, params or {})


@_DB_GATE
async def test_fix_f1_each_org_clause_of_the_map_holds_without_rls(ns) -> None:
    """F1: the map reads with no RLS, bound to org A. Two participants of
    org A channels may each map only through an org clause:

    * the email of Bob, an active member of org B (the ``app_user`` clause);
    * a ``wa_id`` whose only active link is in org B, and names Asha, an
      active member of org A (the ``whatsapp_member_links`` clause).

    Each is an outsider, so each channel pauses, and neither maps."""
    phone = _phone()
    _admin_sql(ns.p, ns.b,
               "INSERT INTO whatsapp_member_links (organization_id, member_email, wa_id, status, "
               "linked_at) VALUES (CAST(:o AS uuid), :e, :w, 'active', now())",
               e=_email("asha"), w=phone)
    by_email = _channel(ns.p, ns.a, [("email", _email("asha")), ("email", _email("bob"))],
                        kind="email")
    by_link = _channel(ns.p, ns.a, [_wa(ns, "asha"), ("wa_id", phone)])
    control = _channel(ns.p, ns.a, [("email", _email("asha")), ("email", _email("ben"))],
                       kind="email")
    with ns.p.admin_engine.begin() as c:
        bypass = c.execute(text(
            "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user"
        )).scalar()
        assert bypass, "this test needs a connection that RLS does not filter"
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": ns.a})
        db = _SyncDb(c)
        email_map = await channel_audience(db, by_email)
        link_map = await channel_audience(db, by_link)
        ok = await channel_audience(db, control)
    assert not ok.paused and ok.members == tuple(sorted([_email("asha"), _email("ben")]))
    assert email_map.paused and email_map.reason == "outsider"
    assert email_map.members == (_email("asha"),) and email_map.allowed == ()
    assert email_map.member_of("email", _email("bob")) is None
    assert [o.address for o in email_map.outsiders] == [_email("bob")]
    assert link_map.paused and link_map.reason == "outsider"
    assert link_map.member_of("wa_id", phone) is None
    assert [o.address for o in link_map.outsiders] == [phone]
