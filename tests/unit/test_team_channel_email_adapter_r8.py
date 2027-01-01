"""CH-TEAM-2a — the email adapter of a team channel, at the send seam (task 6007).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, the
CH-TEAM-2 block and ``CH-TEAM-2a``, and §19.1b (D-CHT-2, D-CHT-3). Code:
``gateway/team_channels/email_adapter.py``, ``adapters.send_to_channel``
and ``routes/email/transport/send.send_plain_to_many_as_owner``.

Two halves.

* **Hermetic** (no database): the shape of the send sibling. The scan of
  the gateway for the register call is in ``test_team_channel_structure.py``,
  so this R8 file is no scanner (CIV-3d).
* **R8** (a REAL Postgres): the phase-4 catalog of
  ``test_h3_rls_promotion_rehearsal``, as its NOSUPERUSER NOBYPASSRLS role,
  through ``tenant_session`` under FORCE RLS. The real
  ``_provider_for_account`` runs with its owner predicate. Only the decrypt and the provider are fakes,
  on the pattern of ``test_crm_thank_you_send_r8.py``, so no mail leaves the
  test. Each mailbox has its own ``credentials_encrypted``, so the fake knows
  which mailbox sent.

The world. Org A holds Asha, Ben and Dora, the three members of the email
channel and of the bound group, plus Carl (active, not in the channel or the
group, with one private mailbox) and Fay (suspended). Asha has one private mailbox and one shared mailbox. Ben has
only a shared mailbox. Dora has two private mailboxes. Org B holds Bob and
its own channel, and a mailbox for Asha's address.

Done-when → test:

| # | Test |
|---|---|
| 1 | ``test_dw1_one_mail_to_the_three_members_from_the_private_mailbox`` |
| 2 | ``test_dw2_a_ref_outside_the_policy_comes_out_of_the_mail`` |
| 3 | ``test_dw3_an_org_off_the_flag_sends_nothing``, ``test_dw3_the_flag_goes_off_after_the_run_opens``, ``test_dw3_the_adapter_reads_the_flag_again`` |
| 4 | ``test_dw4_a_reader_who_is_not_an_active_member_sends_nothing`` |
| 5 | ``test_dw5_no_private_mailbox_refuses``, ``test_dw5_two_private_mailboxes_refuse``, ``test_dw5_a_shared_mailbox_is_never_used`` |
| 6 | ``test_dw6_the_mailbox_of_org_b_is_never_used``, ``test_dw6_a_channel_of_org_b_never_resolves_from_org_a`` |
| 7 | ``test_dw7_an_outsider_between_the_check_and_the_send_pauses_the_post``, ``test_dw7_a_new_member_between_the_check_and_the_send_refuses`` |
| 8 | ``test_dw8_a_raise_after_the_send_starts_goes_up_once``, ``test_dw8_a_sign_in_failure_refuses_before_the_send`` |
| — | ``test_fix_f1_the_mailbox_read_names_the_bound_org_without_rls``, ``test_fix_f2_a_refused_address_is_no_plain_success``, ``test_fix_n3_a_reader_suspended_before_the_adapter_sends_nothing``, ``test_fix_a_the_reader_check_names_both_orgs_without_rls``, ``test_fix_a_a_reader_moved_to_org_b_before_the_adapter_sends_nothing`` (the fix rounds) |
| — | ``test_4d_*``: no session is open at the sign-in and at the send, and the send runs one time (EM-T4a-4 slice 4d) |
| — | ``test_a_channel_with_no_member_sends_nothing``, ``test_the_adapter_refuses_a_wrong_channel_or_no_sender`` (the other refusals of the adapter) |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_channel_email_adapter_r8.py -v -rs

Without the database each R8 test SKIPS, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

import ast
import asyncio
import json
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.team_channels", reason="gateway not installed")

from gateway.team_channels import adapters
from gateway.team_channels.read_scope import NO_CHANNEL, NO_READER
from gateway.team_channels.run_tools import ChannelPin, ChannelRun, open_channel_run
from gateway.team_channels.send_check import TypedRef
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"
_SEND = _GATEWAY / "routes" / "email" / "transport" / "send.py"

TAG = uuid.uuid4().hex[:8]
SALES = f"mailsales{TAG}"
MAKER = "maker@email-adapter-r8.test"
OUTSIDER = f"stranger.{TAG}@elsewhere.test"
TITLE = f"Sales floor {TAG}"


def _email(key: str) -> str:
    return f"{key}.{TAG}@email-adapter-r8.test"


# ── Hermetic: the send sibling and the module ───────────────────────────────

def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    """An R8 suite that CI does not list still skips in silence (CIV-33c-2)."""
    assert "tests/unit/test_team_channel_email_adapter_r8.py" in r8_lists.must_run()


def _func(path: Path, name: str) -> ast.AST:
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"{name} is not in {path}")


def _calls(node: ast.AST, name: str) -> list[ast.Call]:
    out = []
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            f = n.func
            if (f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)) == name:
                out.append(n)
    return out


def test_the_sibling_loads_the_mailbox_with_the_owner_and_sends_plain_text() -> None:
    """B1: the mailbox loads with the owner, never with None. One send, all
    addresses in ``to``, no HTML, and no Cc, Bcc or file."""
    fn = _func(_SEND, "send_plain_to_many_as_owner")
    assert "db" not in {a.arg for a in fn.args.args}, "the send takes no session"
    assert not _calls(fn, "provider_session") and not _calls(fn, "_provider_for_account")
    assert len(_calls(fn, "signed_in_provider")) == 1
    [call] = _calls(_func(_SEND, "load_plain_mailbox"), "_provider_for_account")
    user = call.args[2]
    assert isinstance(user, ast.Name) and user.id == "owner", ast.dump(user)
    assert not any(isinstance(a, ast.Constant) and a.value is None for a in call.args)
    [send] = _calls(fn, "send_message")
    kw = {k.arg: k.value for k in send.keywords}
    assert set(kw) == {"to", "subject", "body_text", "body_html"}, "no cc, bcc or file"
    assert isinstance(kw["body_html"], ast.Constant) and kw["body_html"].value is None
    assert not _calls(fn, "send_plain_as_owner"), "the sibling keeps its own body"


# ── R8: the fixtures ────────────────────────────────────────────────────────

def _admin_sql(p: Any, org: str, sql: str, **params: Any) -> Any:
    """A seed write as the owner, bound to *org* first."""
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        result = c.execute(text(sql), {"o": org, **params})
        return result.first() if result.returns_rows else None


def _person(p: Any, org: str, key: str, status: str = "active") -> str:
    """A member who opens the Projects app. Task 6073: a channel run reads a
    task only for a reader with ``feature:projects``."""
    uid = _admin_sql(p, org,
                     "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                     "VALUES (:e, :e, 'employee', :st, CAST(:o AS uuid)) RETURNING id::text",
                     e=_email(key), st=status)[0]
    _admin_sql(p, org,
               "INSERT INTO user_permission_override (user_id, permission, effect, reason, "
               "set_by, organization_id) VALUES (CAST(:u AS uuid), 'feature:projects', 'allow', "
               "'task 6073', 'seed@email-adapter-r8.test', CAST(:o AS uuid))", u=uid)
    return uid


def _group(p: Any, org: str, slug: str, members: list[str]) -> None:
    gid = _admin_sql(p, org,
                     "INSERT INTO org_group (organization_id, slug, display_name, created_by) "
                     "VALUES (CAST(:o AS uuid), :s, :s, 'seed') RETURNING id::text", s=slug)[0]
    for uid in members:
        _admin_sql(p, org,
                   "INSERT INTO org_group_member (group_id, user_id, role, added_by, "
                   "organization_id) VALUES (CAST(:g AS uuid), CAST(:u AS uuid), 'member', "
                   "'seed', CAST(:o AS uuid))", g=gid, u=uid)


def _project(p: Any, org: str, grant: str) -> str:
    pid = str(uuid.uuid4())
    _admin_sql(p, org,
               "INSERT INTO pm_projects (id, organization_id, name, created_by, owns_statuses) "
               "VALUES (CAST(:id AS uuid), CAST(:o AS uuid), 'board', :e, true)",
               id=pid, e=MAKER)
    _admin_sql(p, org,
               "INSERT INTO pm_project_grants (organization_id, project_id, subject, "
               "created_by) VALUES (CAST(:o AS uuid), CAST(:pid AS uuid), :s, :e)",
               pid=pid, s=grant, e=MAKER)
    return pid


def _task(p: Any, org: str, project: str, title: str) -> str:
    status = _admin_sql(p, org,
                        "INSERT INTO pm_task_statuses (organization_id, project_id, name, "
                        "category) VALUES (CAST(:o AS uuid), CAST(:pid AS uuid), 'Open', 'todo') "
                        "RETURNING id::text", pid=project)[0]
    return _admin_sql(p, org,
                      "INSERT INTO pm_tasks (title, project_id, root_project_id, status_id, "
                      "created_by, organization_id, task_number) VALUES (:t, CAST(:pid AS uuid), "
                      "CAST(:pid AS uuid), CAST(:s AS uuid), :e, CAST(:o AS uuid), 1) "
                      "RETURNING id::text", t=title, pid=project, s=status, e=MAKER)[0]


def _channel(p: Any, org: str, title: str, emails: list[str]) -> str:
    cid = _admin_sql(p, org,
                     "INSERT INTO team_channels (organization_id, kind, provider_id, title, "
                     "created_by, state) VALUES (CAST(:o AS uuid), 'email', NULL, :t, "
                     ":m, 'active') RETURNING id::text", t=title, m=MAKER)[0]
    for address in emails:
        _admin_sql(p, org,
                   "INSERT INTO team_channel_participants (organization_id, channel_id, "
                   "address_kind, address, source) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), "
                   "'email', :a, 'maker')", c=cid, a=address.lower())
    return cid


def _policy(p: Any, org: str, channel: str, subject: str, scope: dict[str, Any]) -> None:
    _admin_sql(p, org,
               "INSERT INTO team_channel_policies (organization_id, channel_id, group_subject, "
               "scope, updated_by) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), :s, "
               "CAST(:sc AS jsonb), :m)", c=channel, s=subject, sc=json.dumps(scope), m=MAKER)


def _mailbox(p: Any, org: str, owner: str, blob: str, *, shared: bool = False) -> str:
    """One mailbox of *owner* in *org*, with its own credential blob."""
    return str(_admin_sql(
        p, org,
        "INSERT INTO email_accounts (user_id, provider, email_address, credentials_encrypted, "
        "sync_enabled, organization_id, shared_since) VALUES (:u, 'microsoft', :a, :b, true, "
        "CAST(:o AS uuid), CASE WHEN :s THEN now() ELSE NULL END) RETURNING id",
        u=owner, a=f"{blob}@box.email-adapter-r8.test", b=blob, s=shared)[0])


def _blob(key: str) -> str:
    return f"box-{key}-{TAG}"


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 - a fixture
    """The two orgs of the module docstring."""
    p = promoted
    a, b = p.org_a, p.org_b
    asha = _person(p, a, "asha")
    ben = _person(p, a, "ben")
    dora = _person(p, a, "dora")
    _person(p, a, "carl")
    fay = _person(p, a, "fay", status="suspended")
    bob = _person(p, b, "bob")
    _group(p, a, SALES, [asha, ben, dora, fay])
    _group(p, b, SALES, [bob])
    w = SimpleNamespace(p=p, a=a, b=b, dsn=p.app_url.render_as_string(hide_password=False))
    # P1 is in the policy. P2 is readable by the group, but not in the policy.
    w.p1 = _project(p, a, f"group:{SALES}")
    w.p2 = _project(p, a, f"group:{SALES}")
    w.t1 = _task(p, a, w.p1, "Ship the brochure")
    w.t2 = _task(p, a, w.p2, "Price list draft")
    w.members = sorted(_email(k) for k in ("asha", "ben", "dora"))
    w.ch = _channel(p, a, TITLE, [_email("dora"), _email("asha"), _email("ben")])
    _policy(p, a, w.ch, f"group:{SALES}", {"apps": ["projects"], "projects": [w.p1]})
    w.p_b = _project(p, b, f"group:{SALES}")
    w.ch_b = _channel(p, b, "B floor", [_email("bob")])
    _policy(p, b, w.ch_b, f"group:{SALES}", {"apps": ["projects"], "projects": [w.p_b]})
    # The mailboxes. Each one has its own credential blob.
    w.box_asha = _mailbox(p, a, _email("asha"), _blob("asha-a"))
    _mailbox(p, a, _email("asha"), _blob("asha-shared"), shared=True)
    _mailbox(p, a, _email("ben"), _blob("ben-shared"), shared=True)
    _mailbox(p, a, _email("dora"), _blob("dora-1"))
    _mailbox(p, a, _email("dora"), _blob("dora-2"))
    _mailbox(p, a, _email("fay"), _blob("fay-a"))
    _mailbox(p, a, _email("carl"), _blob("carl-a"))
    _mailbox(p, b, _email("asha"), _blob("asha-b"))
    _mailbox(p, b, _email("bob"), _blob("bob-b"))
    yield w
    for org in (a, b):
        with p.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            c.execute(text("DELETE FROM team_channels WHERE created_by = :m"), {"m": MAKER})
            c.execute(text("DELETE FROM pm_projects WHERE created_by = :m"), {"m": MAKER})
            c.execute(text("DELETE FROM email_accounts WHERE credentials_encrypted LIKE :t"),
                      {"t": f"%-{TAG}"})
            c.execute(text("DELETE FROM org_group WHERE slug LIKE :t"), {"t": f"%{TAG}"})
            c.execute(text("DELETE FROM app_user WHERE email LIKE :t"), {"t": f"%.{TAG}@%"})


class _Provider:
    """A fake provider that records each send with the blob of its mailbox.
    No mail leaves the test."""

    def __init__(self, state: dict[str, Any], blob: str) -> None:
        self.state = state
        self.blob = blob

    def _look(self) -> None:
        """Keep the count of the connections that are out of the pool now."""
        from acb_common.db import get_engine

        self.state["open"].append(get_engine().sync_engine.pool.checkedout())

    async def authenticate(self) -> bool:
        self._look()
        return bool(self.state["auth"])

    def credentials_dirty(self) -> bool:
        return bool(self.state["dirty"])

    def export_credentials(self) -> dict[str, str]:
        self.state["dirty"] = False
        return {"refresh_token": "rotated"}

    async def send_message(self, **kw: Any) -> str:
        self._look()
        self.state["sends"].append((self.blob, kw))
        # A real send waits. Without this, two runs at one time run in turn.
        await asyncio.sleep(0.05)
        # The SMTP provider names the addresses that the server refused.
        self.last_refused = list(self.state["refused"])
        if self.state["raise"] is not None:
            raise self.state["raise"]
        return f"provider-{len(self.state['sends'])}"


class _Store:
    """The credential store of the fake. The tag keeps the clean-up of ``world``."""

    def encrypt(self, value: str) -> str:
        return f"{json.loads(value)['refresh_token']}-{TAG}"


@pytest.fixture
def ns(world, monkeypatch):
    """The flag on for org A, the real email adapter registered, and a fake
    decrypt and provider. ``EMAIL_SHARED_MAILBOX`` is ON, so a test proves
    that the adapter never takes a shared mailbox."""
    from acb_common import get_settings
    from gateway.routes.email import core
    from gateway.team_channels.email_adapter import (
        register_email_adapter,
        unregister_email_adapter,
    )

    state: dict[str, Any] = {"auth": True, "raise": None, "sends": [], "refused": [],
                             "open": [], "dirty": False}
    monkeypatch.setattr(get_settings(), "team_channels_orgs", world.a, raising=False)
    monkeypatch.setattr(get_settings(), "email_shared_mailbox", True, raising=False)
    monkeypatch.setattr(core, "_decrypt_credentials", lambda blob: ({"blob": blob}, _Store()))
    monkeypatch.setattr(core, "_instantiate_provider",
                        lambda name, creds: _Provider(state, creds["blob"]))
    register_email_adapter()
    world.state = state
    yield world
    unregister_email_adapter()
    for address in (OUTSIDER, _email("carl")):
        _admin_sql(world.p, world.a,
                   "UPDATE team_channel_participants SET left_at = now() "
                   "WHERE channel_id = CAST(:c AS uuid) AND address = :x AND left_at IS NULL",
                   c=world.ch, x=address)


async def _in(w: Any, org: str, fn: Any) -> Any:
    """Run *fn(db)* in one ``tenant_session`` of *org*, as the app role."""
    from acb_common.db import tenant_session

    async with tenant_engine_scope(w.dsn), tenant_session(org) as db:
        return await fn(db)


async def _run(w: Any, who: str, channel: str | None = None,
               org: str | None = None) -> ChannelRun | None:
    return await _in(w, org or w.a,
                     lambda db: open_channel_run(db, channel or w.ch, _email(who)))


async def _send(w: Any, run: ChannelRun, body: str, *, bound: str | None = "a") -> Any:
    """The two steps of ``channel_post._deliver``: the checks in one session
    of org A, then the send after that session closes. *bound* names the org
    that the caller bound, as ``run_post`` does, or None."""
    from acb_common.db import bind_tenant, clear_tenant, release_tenant, tenant_session

    token = bind_tenant(getattr(w, bound)) if bound else clear_tenant()
    try:
        async with tenant_engine_scope(w.dsn):
            async with tenant_session(w.a) as db:
                checked = await adapters.send_to_channel(db, run, body)
            return await adapters.finish_send(checked)
    finally:
        release_tenant(token)


def _between(monkeypatch: Any, act: Any) -> None:
    """Run *act(db)* after the send check and before the adapter, in the
    same session."""
    real = adapters.send_check

    async def _spy(db: Any, run: Any, body: str) -> Any:
        verdict = await real(db, run, body)
        await act(db)
        return verdict

    monkeypatch.setattr(adapters, "send_check", _spy)


_TASK_LINE = "Ship it: /projects?task={t}"


# ── R8: the send ────────────────────────────────────────────────────────────

@_DB_GATE
async def test_dw1_one_mail_to_the_three_members_from_the_private_mailbox(ns) -> None:
    """Done-when 1: one mail through ``send_to_channel``, to the three sorted
    member addresses, from Asha's private mailbox of org A. Plain text only.
    ``EMAIL_SHARED_MAILBOX`` is on, and the shared mailbox stays unused."""
    run = await _run(ns, "asha")
    assert run is not None and run.reader == _email("asha")
    body = _TASK_LINE.format(t=ns.t1) + "\nThat is all for today."
    result = await _send(ns, run, body)
    assert result.sent and result.reason is None, result
    [(blob, sent)] = ns.state["sends"]
    assert blob == _blob("asha-a")
    assert set(sent) == {"to", "subject", "body_text", "body_html"}
    assert sent["to"] == ns.members and len(sent["to"]) == 3
    assert sent["body_html"] is None
    assert sent["subject"] == TITLE
    assert sent["body_text"] == body


@_DB_GATE
async def test_dw2_a_ref_outside_the_policy_comes_out_of_the_mail(ns) -> None:
    """Done-when 2: T2 is in P2, which the policy leaves out. Its line comes
    out of the mail, and the verdict names it."""
    run = await _run(ns, "asha")
    t2_line = f"The price list: /projects?task={ns.t2}"
    body = f"{_TASK_LINE.format(t=ns.t1)}\n{t2_line}\nThat is all."
    result = await _send(ns, run, body)
    assert result.sent, result
    assert result.verdict.removed == (TypedRef("task", ns.t2),)
    [(_, sent)] = ns.state["sends"]
    assert ns.t2 not in sent["body_text"] and t2_line not in sent["body_text"]
    assert sent["body_text"] == f"{_TASK_LINE.format(t=ns.t1)}\nThat is all."


@_DB_GATE
async def test_dw3_an_org_off_the_flag_sends_nothing(ns, monkeypatch) -> None:
    """Done-when 3: the flag does not hold org A. No run opens, a send of a
    run gives ``flag_off``, and the provider gets no call."""
    from acb_common import get_settings

    run = await _run(ns, "asha")
    monkeypatch.setattr(get_settings(), "team_channels_orgs", ns.b, raising=False)
    assert await _run(ns, "asha") is None
    result = await _send(ns, run, "Hello team")
    assert not result.sent and result.reason == "flag_off"
    assert ns.state["sends"] == []


@_DB_GATE
async def test_dw3_the_flag_goes_off_after_the_run_opens(ns, monkeypatch) -> None:
    """Done-when 3: the run opens with the flag on. The flag goes off, and
    the send gives ``flag_off`` with no provider call."""
    from acb_common import get_settings

    run = await _run(ns, "asha")
    assert run is not None
    monkeypatch.setattr(get_settings(), "team_channels_orgs", "", raising=False)
    result = await _send(ns, run, "Hello team")
    assert not result.sent and result.reason == "flag_off"
    assert ns.state["sends"] == []


@_DB_GATE
async def test_dw3_the_adapter_reads_the_flag_again(ns, monkeypatch) -> None:
    """Done-when 3 (defence in depth): the flag goes off after the send
    check. The adapter reads it again and sends nothing."""
    from acb_common import get_settings

    async def _off(_db: Any) -> None:
        monkeypatch.setattr(get_settings(), "team_channels_orgs", "", raising=False)

    _between(monkeypatch, _off)
    run = await _run(ns, "asha")
    result = await _send(ns, run, "Hello team")
    assert not result.sent and result.reason == "flag_off"
    assert result.verdict is not None and result.verdict.message is not None
    assert ns.state["sends"] == []


@_DB_GATE
async def test_dw4_a_reader_who_is_not_an_active_member_sends_nothing(ns) -> None:
    """Done-when 4: Fay is suspended, and she has a private mailbox. An
    address with no member row is no member either. Neither one sends."""
    for who in ("fay", "nobody"):
        run = await _run(ns, who)
        assert run is not None
        result = await _send(ns, run, "Hello team")
        assert not result.sent and result.reason == NO_READER, (who, result)
    assert ns.state["sends"] == []


@_DB_GATE
async def test_dw5_no_private_mailbox_refuses(ns) -> None:
    """Done-when 5: Ben has only a shared mailbox, and the flag of shared
    mailboxes is on. The send refuses with ``no_mailbox``."""
    run = await _run(ns, "ben")
    result = await _send(ns, run, "Hello team")
    assert not result.sent and result.reason == "no_mailbox"
    assert ns.state["sends"] == []


@_DB_GATE
async def test_dw5_two_private_mailboxes_refuse(ns) -> None:
    """Done-when 5: Dora has two private mailboxes. The adapter does not
    choose one, and the send refuses with ``many_mailboxes``."""
    run = await _run(ns, "dora")
    result = await _send(ns, run, "Hello team")
    assert not result.sent and result.reason == "many_mailboxes"
    assert ns.state["sends"] == []


@_DB_GATE
async def test_dw5_a_shared_mailbox_is_never_used(ns) -> None:
    """Done-when 5: Asha connected a shared mailbox too. With the flag of
    shared mailboxes on, the mail still goes from her private mailbox."""
    from acb_common import get_settings

    assert get_settings().email_shared_mailbox is True
    result = await _send(ns, await _run(ns, "asha"), "Hello team")
    assert result.sent, result
    assert [blob for blob, _kw in ns.state["sends"]] == [_blob("asha-a")]


@_DB_GATE
async def test_dw6_the_mailbox_of_org_b_is_never_used(ns) -> None:
    """Done-when 6: org B has a mailbox for Asha's address. The send of org A
    uses her org A mailbox only."""
    rows = _admin_sql(ns.p, ns.b, "SELECT count(*) FROM email_accounts WHERE user_id = :u "
                      "AND organization_id = CAST(:o AS uuid)", u=_email("asha"))
    assert rows[0] == 1
    result = await _send(ns, await _run(ns, "asha"), "Hello team")
    assert result.sent, result
    assert [blob for blob, _kw in ns.state["sends"]] == [_blob("asha-a")]


@_DB_GATE
async def test_dw6_a_channel_of_org_b_never_resolves_from_org_a(ns, monkeypatch) -> None:
    """Done-when 6: an org A session opens no run of the org B channel. A
    run that names it anyway sends nothing, with the flag on for both."""
    from acb_common import get_settings
    from gateway.team_channels.read_scope import ChannelReadScope

    monkeypatch.setattr(get_settings(), "team_channels_orgs", f"{ns.a},{ns.b}",
                        raising=False)
    assert await _run(ns, "asha", channel=ns.ch_b) is None
    forged = ChannelRun(
        channel_id=ns.ch_b, organization_id=ns.a, reader=_email("asha"), thread_id="t",
        started_version=1,
        pin=ChannelPin(scope=ChannelReadScope(channel_id=ns.ch_b, reader=_email("asha"),
                                              participants_version=1, reason=None)))
    result = await _send(ns, forged, "Hello team")
    assert not result.sent and result.reason == NO_CHANNEL
    assert ns.state["sends"] == []


@_DB_GATE
async def test_dw7_an_outsider_between_the_check_and_the_send_pauses_the_post(
        ns, monkeypatch) -> None:
    """Done-when 7: a stranger joins after the send check and before the
    adapter. The adapter reads the audience again, and nothing goes."""
    from gateway.team_channels.store import add_participant

    async def _join(db: Any) -> None:
        change = await add_participant(db, ns.ch, address_kind="email", address=OUTSIDER,
                                       source="event")
        assert change.changed

    _between(monkeypatch, _join)
    result = await _send(ns, await _run(ns, "asha"), "Hello team")
    assert not result.sent and result.reason == "paused"
    assert ns.state["sends"] == []


@_DB_GATE
async def test_dw7_a_new_member_between_the_check_and_the_send_refuses(
        ns, monkeypatch) -> None:
    """Done-when 7: Carl, an active member, joins after the send check. The
    list is not the one that the check saw, so nothing goes."""
    from gateway.team_channels.store import add_participant

    async def _join(db: Any) -> None:
        change = await add_participant(db, ns.ch, address_kind="email",
                                       address=_email("carl"), source="event")
        assert change.changed

    _between(monkeypatch, _join)
    result = await _send(ns, await _run(ns, "asha"), "Hello team")
    assert not result.sent and result.reason == "audience_changed"
    assert ns.state["sends"] == []


@_DB_GATE
async def test_dw8_a_raise_after_the_send_starts_goes_up_once(ns) -> None:
    """Done-when 8 (B8): the provider raises inside the send call. The raise
    goes up as it is, and no code tries the send a second time."""
    boom = RuntimeError("the provider broke after it took the mail")
    ns.state["raise"] = boom
    run = await _run(ns, "asha")
    with pytest.raises(RuntimeError) as caught:
        await _send(ns, run, "Hello team")
    assert caught.value is boom
    assert len(ns.state["sends"]) == 1


@_DB_GATE
async def test_dw8_a_sign_in_failure_refuses_before_the_send(ns) -> None:
    """Done-when 8: the mailbox does not sign in. The send call never starts,
    and the refusal names the code of ``PlainSendNotStarted``."""
    ns.state["auth"] = False
    result = await _send(ns, await _run(ns, "asha"), "Hello team")
    assert not result.sent and result.reason == "send_not_started:sign_in_failed"
    assert ns.state["sends"] == []


@_DB_GATE
async def test_a_channel_with_no_member_sends_nothing(ns) -> None:
    """A channel with no live participant passes the send check, but it has
    no address. The adapter refuses with ``no_audience``."""
    empty = _channel(ns.p, ns.a, f"Empty {TAG}", [])
    _policy(ns.p, ns.a, empty, f"group:{SALES}", {"apps": ["projects"], "projects": [ns.p1]})
    run = await _run(ns, "asha", channel=empty)
    result = await _send(ns, run, "Hello team")
    assert not result.sent and result.reason == "no_audience"
    assert ns.state["sends"] == []


@_DB_GATE
async def test_the_adapter_refuses_a_wrong_channel_or_no_sender(ns) -> None:
    """Defence in depth: the adapter takes a checked message only for its
    own channel and kind, and only with a sender. Each case refuses before
    the send starts."""
    import dataclasses

    from gateway.team_channels.adapters import ChannelSendRefused
    from gateway.team_channels.email_adapter import EmailChannelAdapter
    from gateway.team_channels.send_check import send_check
    from gateway.team_channels.store import resolve_channel

    run = await _run(ns, "asha")
    adapter = EmailChannelAdapter()

    async def _cases(db: Any) -> list[str]:
        channel = await resolve_channel(db, ns.ch)
        message = (await send_check(db, run, "Hello team")).message
        assert message is not None
        codes = []
        for target, sender in (
            (dataclasses.replace(channel, id=str(uuid.uuid4())), run.reader),
            (dataclasses.replace(channel, kind="slack"), run.reader),
            (channel, "  "),
        ):
            with pytest.raises(ChannelSendRefused) as caught:
                await adapter.deliver_checked(target, message, sender, db=db)
            codes.append(caught.value.code)
        return codes

    assert await _in(ns, ns.a, _cases) == ["wrong_channel", "wrong_channel", "no_sender"]
    assert ns.state["sends"] == []


# ── R8: the fix round (2026-12-10) ──────────────────────────────────────────

class _SyncDb:
    """An awaitable ``execute`` over one sync connection, for the call of
    an async read on the admin engine."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    async def execute(self, statement: Any, params: Any = None) -> Any:
        return self.conn.execute(statement, params or {})


@_DB_GATE
async def test_fix_f1_the_mailbox_read_names_the_bound_org_without_rls(world) -> None:
    """F1: on a migrated database ``email_accounts`` has no FORCE RLS, so the
    clause of the bound org is the only tenant guard of the mailbox read.
    The admin engine bypasses RLS here. Asha has a private mailbox in org A
    and in org B. Bound to org A, the read gives the org A mailbox only."""
    from gateway.team_channels.email_adapter import private_mailbox_of

    with world.p.admin_engine.begin() as c:
        bypass = c.execute(text(
            "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user"
        )).scalar()
        assert bypass, "this test needs a connection that RLS does not filter"
        both = c.execute(text(
            "SELECT count(*) FROM email_accounts WHERE user_id = :u AND shared_since IS NULL"),
            {"u": _email("asha")}).scalar()
        assert both == 2, "Asha needs a private mailbox in each org"
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": world.a})
        got = await private_mailbox_of(_SyncDb(c), _email("asha"))
    assert got == world.box_asha


@_DB_GATE
async def test_fix_f2_a_refused_address_is_no_plain_success(ns) -> None:
    """F2: the mail server refuses one address after the send. The mail went
    to the others, so the result is not a plain success. It names the count,
    and nothing tries the send again (B8)."""
    ns.state["refused"] = [_email("ben")]
    result = await _send(ns, await _run(ns, "asha"), "Hello team")
    assert not result.sent and result.reason == "partial_refused:1"
    assert len(ns.state["sends"]) == 1


@_DB_GATE
async def test_fix_n3_a_reader_suspended_before_the_adapter_sends_nothing(
        ns, monkeypatch) -> None:
    """Reviewer nit 3: Carl reads the channel. An admin suspends him after
    the send check. The adapter checks the reader again before it reads the
    mailbox, and nothing goes from Carl's private mailbox."""

    async def _suspend(_db: Any) -> None:
        _admin_sql(ns.p, ns.a, "UPDATE app_user SET status = 'suspended' WHERE email = :e",
                   e=_email("carl"))

    _between(monkeypatch, _suspend)
    run = await _run(ns, "carl")
    assert run is not None and run.scope.reason is None
    try:
        result = await _send(ns, run, "Hello team")
    finally:
        _admin_sql(ns.p, ns.a, "UPDATE app_user SET status = 'active' WHERE email = :e",
                   e=_email("carl"))
    assert not result.sent and result.reason == NO_READER
    assert result.verdict is not None and result.verdict.message is not None
    assert ns.state["sends"] == []


@_DB_GATE
async def test_fix_a_the_reader_check_names_both_orgs_without_rls(world) -> None:
    """Fix A: ``app_user`` has no RLS on a migrated ladder, so the two org
    clauses of ``reader_is_active`` are its only tenant guard. The admin
    engine bypasses RLS here. ``app_user`` is unique on ``lower(email)``
    across all orgs, so Bob's one row is active in org B and nowhere else.
    Fay is suspended in org A. Each case but the control reads False."""
    from gateway.team_channels.email_adapter import reader_is_active

    async def _check(bound: str, org: str, who: str) -> bool:
        with world.p.admin_engine.begin() as c:
            bypass = c.execute(text(
                "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user"
            )).scalar()
            assert bypass, "this test needs a connection that RLS does not filter"
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": bound})
            return await reader_is_active(_SyncDb(c), org, _email(who))

    a, b = world.a, world.b
    assert await _check(b, b, "bob") is True  # the control
    assert await _check(a, a, "bob") is False  # both clauses
    assert await _check(b, a, "bob") is False  # the clause of the channel's org
    assert await _check(a, b, "bob") is False  # the clause of the bound org
    assert await _check(a, a, "fay") is False  # suspended in org A


@_DB_GATE
async def test_fix_a_a_reader_moved_to_org_b_before_the_adapter_sends_nothing(
        ns, monkeypatch) -> None:
    """Fix A, through the adapter: after the send check, Carl's one row
    moves to org B, where he is active. In org A he is no member, so the
    adapter refuses with ``reader_not_in_org``, and his org A mailbox stays
    unused."""

    async def _move(_db: Any) -> None:
        _admin_sql(ns.p, ns.a, "UPDATE app_user SET organization_id = CAST(:b AS uuid) "
                   "WHERE email = :e", b=ns.b, e=_email("carl"))

    _between(monkeypatch, _move)
    run = await _run(ns, "carl")
    assert run is not None and run.scope.reason is None
    try:
        result = await _send(ns, run, "Hello team")
    finally:
        _admin_sql(ns.p, ns.a, "UPDATE app_user SET organization_id = CAST(:o AS uuid) "
                   "WHERE email = :e", e=_email("carl"))
    assert not result.sent and result.reason == NO_READER
    assert ns.state["sends"] == []


# ── EM-T4a-4 slice 4d: no session is open while the mailbox sends ───────────

def _stored(w: Any) -> str:
    return _admin_sql(w.p, w.a, "SELECT credentials_encrypted FROM email_accounts "
                                "WHERE id = CAST(:i AS uuid)", i=w.box_asha)[0]


@_DB_GATE
async def test_4d_no_session_is_open_at_the_sign_in_and_at_the_send(ns) -> None:
    """The pool has zero connections out at each call of the provider."""
    result = await _send(ns, await _run(ns, "asha"), "Hello team")
    assert result.sent and result.ready is None, result
    assert result.verdict is not None and result.verdict.message is not None
    assert ns.state["open"] == [0, 0]


@_DB_GATE
async def test_4d_the_fence_can_fail(ns) -> None:
    """The companion: a send inside the session of the checks is seen."""
    from acb_common.db import bind_tenant, release_tenant

    run = await _run(ns, "asha")

    async def _inside(db: Any) -> Any:
        return await adapters.finish_send(await adapters.send_to_channel(db, run, "Hello"))

    token = bind_tenant(ns.a)
    try:
        result = await _in(ns, ns.a, _inside)
    finally:
        release_tenant(token)
    assert result.sent and ns.state["open"] == [1, 1]


@_DB_GATE
async def test_4d_a_caller_that_forgets_the_second_step_reports_no_send(ns) -> None:
    """The checks alone sign in nowhere, send nothing and never read as sent.
    The ledger reads the reason as a post that did not go."""
    from gateway.team_channels import posts

    run = await _run(ns, "asha")
    result = await _in(ns, ns.a, lambda db: adapters.send_to_channel(db, run, "Hello team"))
    assert not result.sent and result.reason == adapters.NOT_DELIVERED
    assert result.ready is not None
    assert ns.state["open"] == [] and ns.state["sends"] == []
    assert posts.settle_state(result.sent, result.reason) == posts.FAILED


@_DB_GATE
@pytest.mark.parametrize("first", ["good", "raised"])
async def test_4d_a_second_run_of_one_send_sends_nothing(ns, first) -> None:
    """B8: one checked send runs one time, also when the first run raised."""
    from acb_common.db import bind_tenant, release_tenant

    run = await _run(ns, "asha")
    checked = await _in(ns, ns.a, lambda db: adapters.send_to_channel(db, run, "Hello team"))
    if first == "raised":
        ns.state["raise"] = ConnectionError("the line dropped")
    token = bind_tenant(ns.a)
    try:
        async with tenant_engine_scope(ns.dsn):
            if first == "raised":
                with pytest.raises(ConnectionError):
                    await adapters.finish_send(checked)
            else:
                assert (await adapters.finish_send(checked)).sent
            with pytest.raises(RuntimeError, match="already ran"):
                await adapters.finish_send(checked)
    finally:
        release_tenant(token)
    assert len(ns.state["sends"]) == 1


@_DB_GATE
@pytest.mark.parametrize("case", ["good", "raised", "refused_sign_in"])
async def test_4d_a_rotated_token_is_stored(ns, case) -> None:
    """The token store has its own session of the run's org, and it runs
    after a good send, after a failed one and after a refused sign-in."""
    ns.state["dirty"] = True
    run = await _run(ns, "asha")
    try:
        if case == "raised":
            ns.state["raise"] = ConnectionError("the line dropped")
            with pytest.raises(ConnectionError):
                await _send(ns, run, "Hello team")
        else:
            ns.state["auth"] = case == "good"
            result = await _send(ns, run, "Hello team")
            assert result.sent is (case == "good"), result
        assert _stored(ns) == f"rotated-{TAG}"
        assert set(ns.state["open"]) == {0}
    finally:
        _admin_sql(ns.p, ns.a, "UPDATE email_accounts SET credentials_encrypted = :b "
                               "WHERE id = CAST(:i AS uuid)", b=_blob("asha-a"), i=ns.box_asha)


@_DB_GATE
async def test_4d_a_failed_token_store_changes_no_answer(ns, monkeypatch) -> None:
    """The mail went. A store that fails after it does not say otherwise."""
    from gateway.routes.email import core

    async def _broken(*_a: Any) -> None:
        raise ConnectionError("no connection")

    monkeypatch.setattr(core, "_persist_rotated_creds", _broken)
    ns.state["dirty"] = True
    result = await _send(ns, await _run(ns, "asha"), "Hello team")
    assert result.sent and len(ns.state["sends"]) == 1


@_DB_GATE
@pytest.mark.parametrize(("bound", "code"), [
    (None, adapters.WRONG_TENANT), ("b", adapters.WRONG_TENANT),
])
async def test_4d_the_send_needs_the_tenant_of_the_run(ns, bound, code) -> None:
    """R5: with no bound org, or with org B bound, nothing signs in and
    nothing goes."""
    result = await _send(ns, await _run(ns, "asha"), "Hello team", bound=bound)
    assert not result.sent and result.reason == code
    assert ns.state["open"] == [] and ns.state["sends"] == []


async def _between_steps(w: Any, act: Any) -> Any:
    """The checks, then *act* while no session is open, then the send."""
    from acb_common.db import bind_tenant, release_tenant

    run = await _run(w, "asha")
    checked = await _in(w, w.a, lambda db: adapters.send_to_channel(db, run, "Hello team"))
    assert checked.ready is not None, checked
    act()
    token = bind_tenant(w.a)
    try:
        async with tenant_engine_scope(w.dsn):
            return await adapters.finish_send(checked)
    finally:
        release_tenant(token)


@_DB_GATE
async def test_4d_the_flag_goes_off_between_the_two_steps(ns, monkeypatch) -> None:
    from acb_common import get_settings

    result = await _between_steps(ns, lambda: monkeypatch.setattr(
        get_settings(), "team_channels_orgs", "", raising=False))
    assert not result.sent and result.reason == "flag_off"
    assert result.verdict is not None
    assert ns.state["open"] == [] and ns.state["sends"] == []


@_DB_GATE
async def test_4d_no_later_read_chooses_the_mailbox(ns) -> None:
    """Asha's two mailboxes of org A swap between the steps: the private one
    becomes shared, and the shared one private. The mail goes from the one
    that was private at the check. No read after it takes another mailbox."""

    def _swap() -> None:
        _admin_sql(ns.p, ns.a, "UPDATE email_accounts SET shared_since = CASE WHEN "
                   "shared_since IS NULL THEN now() ELSE NULL END WHERE user_id = :u "
                   "AND organization_id = CAST(:o AS uuid)", u=_email("asha"))

    try:
        result = await _between_steps(ns, _swap)
    finally:
        _swap()
    assert result.sent, result
    assert [blob for blob, _kw in ns.state["sends"]] == [_blob("asha-a")]


@_DB_GATE
async def test_4d_two_runs_at_one_time_send_once(ns) -> None:
    """The send is spent before its first wait. The fake waits in its send."""
    from acb_common.db import bind_tenant, release_tenant

    run = await _run(ns, "asha")
    checked = await _in(ns, ns.a, lambda db: adapters.send_to_channel(db, run, "Hello team"))
    token = bind_tenant(ns.a)
    try:
        async with tenant_engine_scope(ns.dsn):
            got = await asyncio.gather(adapters.finish_send(checked),
                                       adapters.finish_send(checked), return_exceptions=True)
    finally:
        release_tenant(token)
    assert sorted(type(g).__name__ for g in got) == ["RuntimeError", "SendResult"]
    assert len(ns.state["sends"]) == 1


@_DB_GATE
@pytest.mark.parametrize("partly", [False, True])
async def test_4d_the_verdict_survives_the_second_step(ns, partly) -> None:
    """``run_post`` counts the removed references from the final result. A
    partial refusal keeps them too, and the ledger reads it as ``sent``."""
    from gateway.team_channels import posts

    ns.state["refused"] = [_email("ben")] if partly else []
    body = f"{_TASK_LINE.format(t=ns.t1)}\nOld: /projects?task={ns.t2}\nDone."
    result = await _send(ns, await _run(ns, "asha"), body)
    assert (result.sent, result.reason) == ((False, "partial_refused:1") if partly
                                            else (True, None))
    assert posts.settle_state(result.sent, result.reason or "") == posts.SENT
    assert result.verdict.removed == (TypedRef("task", ns.t2),)


async def test_4d_a_result_with_no_waiting_send_comes_back_as_it_is() -> None:
    """An adapter that sent at once, and a refusal, need no second step."""
    for result in (adapters.SendResult(True, None), adapters.SendResult(False, "paused")):
        assert await adapters.finish_send(result) is result
