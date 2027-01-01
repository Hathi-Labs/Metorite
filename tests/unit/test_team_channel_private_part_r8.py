"""FO-43c rule 3b: the hand-off of a private part to the asker (task 5513).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, the FO-43c
block and item 1h of the CH-TEAM-1 list, §19.1b (D-CHT-2, D-CHT-5), and
``front_office_apps.md`` §2.7 rule 3b. Code:
``gateway/team_channels/handoff.py`` and ``read_scope.asker_opens_record``.

The seam form of item 1h (done-when 3 of the FO-43c block). Nothing delivers
the hand-off, and nothing starts a 1:1 turn.

* **Hermetic**: the builder, with a run of no database.
* **R8** (a REAL Postgres): the phase-4 catalog of
  ``test_h3_rls_promotion_rehearsal``, as its NOSUPERUSER NOBYPASSRLS role,
  through ``tenant_session`` under FORCE RLS. Org A holds Asha (``feature:crm``
  and a member of the bound group), Ben (a member of the group with no
  ``feature:crm``) and Cleo (a member of the group with no feature at all).
  Asha and Ben hold ``feature:projects``. Atlas is a deal of org A. The
  policy of the channel leaves out deals, so the send check removes Atlas.
  Org B is the second org.

| Item | Test |
|---|---|
| (a) Asha opens Atlas: a bare link | ``test_a_asha_gets_the_bare_link_of_atlas_and_no_title`` |
| (b) Ben cannot: a "cannot share" line | ``test_b_ben_gets_a_line_that_names_no_record`` |
| (c) A workflow post: empty | ``test_c_a_workflow_post_gets_an_empty_handoff``, ``test_c_no_asker_gets_nothing`` |
| (d) No 1:1 turn and no send | ``test_fo43c_the_handoff_sends_nothing_and_starts_no_turn`` in ``test_team_channel_structure.py`` |
| (e) No ``resolve_session_access`` | ``test_e_the_asker_check_runs_with_resolve_session_access_broken`` |
| (f) No record of org B | ``test_f_a_record_of_org_b_never_reaches_the_handoff`` |

Mutation table (R7). Each row names a mutation and a test that it breaks.

| # | Mutation | Test that fails | Run |
|---|---|---|---|
| P1 | ``asker_opens_record`` reads through ``channel_read_scope`` (the policy cut) | ``test_a_asha_gets_the_bare_link_of_atlas_and_no_title`` | yes, 2026-12-10 |
| P2 | ``asker_handoff`` puts the title of a deal beside its link | ``test_a_asha_gets_the_bare_link_of_atlas_and_no_title`` | yes, 2026-12-10 |
| P3 | ``asker_opens_record`` skips the check of ``feature:projects`` for a task | ``test_fix_p2_a_task_needs_feature_projects`` | yes, 2026-12-11 |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_channel_private_part_r8.py -v -rs

Without the database each R8 test SKIPS, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

import json
import re
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.team_channels", reason="gateway not installed")

from gateway.retrieval.sources import crm_href
from gateway.team_channels.handoff import (
    CANNOT_SHARE,
    Handoff,
    asker_handoff,
    build_handoff,
    record_link,
)
from gateway.team_channels.read_scope import TASK_KIND, asker_opens_record
from gateway.team_channels.run_tools import ChannelRun, open_channel_run, open_tag_run
from gateway.team_channels.send_check import UNKNOWN_KIND, TypedRef, send_check
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

TAG = uuid.uuid4().hex[:8]
SALES = f"pp{TAG}"
MAKER = "maker@private-part-r8.test"
_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


# ── Hermetic: the builder ───────────────────────────────────────────────────

def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    """An R8 suite that CI does not list still skips in silence (CIV-33c-2)."""
    assert "tests/unit/test_team_channel_private_part_r8.py" in r8_lists.must_run()


def _fake_run(asker: str | None, *, paused: bool = False) -> Any:
    return SimpleNamespace(asker=asker, channel_id="chan",
                           scope=SimpleNamespace(paused=paused))


def test_cannot_share_names_no_record() -> None:
    assert not _UUID.search(CANNOT_SHARE)
    assert "/" not in CANNOT_SHARE


def test_the_builder_links_what_the_asker_opens_and_names_nothing_else() -> None:
    deal, task, mail = (str(uuid.uuid4()) for _ in range(3))
    removed = (TypedRef("deals", deal), TypedRef(TASK_KIND, task), TypedRef(UNKNOWN_KIND, mail))
    opens = {TypedRef("deals", deal): True, TypedRef(TASK_KIND, task): False}
    out = build_handoff(_fake_run("asha@x.test"), removed, opens)
    assert out.lines == (crm_href("deal", deal), CANNOT_SHARE)
    assert out.asker == "asha@x.test" and not out.empty
    assert task not in out.text and mail not in out.text


def test_c_no_asker_gets_nothing() -> None:
    """(c), hermetic: a run with no asker gets an empty hand-off."""
    ref = TypedRef("deals", str(uuid.uuid4()))
    assert build_handoff(_fake_run(None), (ref,), {ref: True}).empty


def test_a_paused_run_gets_nothing() -> None:
    ref = TypedRef("deals", str(uuid.uuid4()))
    assert build_handoff(_fake_run("asha@x.test", paused=True), (ref,), {ref: True}).empty


def test_a_reference_with_no_answer_is_a_cannot_share_line() -> None:
    ref = TypedRef("contacts", str(uuid.uuid4()))
    assert build_handoff(_fake_run("asha@x.test"), (ref,), {}).lines == (CANNOT_SHARE,)


def test_the_links_are_the_links_that_the_send_check_types() -> None:
    rid = str(uuid.uuid4())
    assert record_link("deals", rid) == crm_href("deal", rid)
    assert record_link("organizations", rid) == crm_href("company", rid)
    assert record_link(TASK_KIND, rid) == f"/projects?task={rid}"
    assert record_link(UNKNOWN_KIND, rid) is None
    assert record_link("deals", "not-a-uuid") is None


# ── R8: the fixtures ────────────────────────────────────────────────────────

def _admin_sql(p: Any, org: str, sql: str, **params: Any) -> Any:
    """A seed write as the owner, bound to *org* first."""
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        result = c.execute(text(sql), {"o": org, **params})
        return result.first() if result.returns_rows else None


def _email(key: str) -> str:
    return f"{key}.{TAG}@private-part-r8.test"


def _person(p: Any, org: str, key: str, permissions: tuple[str, ...]) -> str:
    row = _admin_sql(p, org,
                     "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                     "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) RETURNING id::text",
                     e=_email(key))
    for permission in permissions:
        _admin_sql(p, org,
                   "INSERT INTO user_permission_override (user_id, permission, effect, reason, "
                   "set_by, organization_id) VALUES (CAST(:u AS uuid), :perm, 'allow', "
                   "'FO-43c R8', 'seed@private-part-r8.test', CAST(:o AS uuid))",
                   u=row[0], perm=permission)
    return row[0]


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


def _deal(p: Any, org: str, name: str) -> str:
    status = _admin_sql(p, org,
                        "INSERT INTO crm_deal_statuses (organization_id, name, position, type) "
                        "VALUES (CAST(:o AS uuid), :n, 1, 'open') RETURNING id::text",
                        n=f"Open {name} {TAG}")[0]
    return _admin_sql(p, org,
                      "INSERT INTO crm_deals (organization_id, name, status_id, amount) "
                      "VALUES (CAST(:o AS uuid), :n, CAST(:s AS uuid), 7300) RETURNING id::text",
                      n=name, s=status)[0]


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


def _policy(p: Any, org: str, channel: str, scope: dict[str, Any]) -> None:
    _admin_sql(p, org,
               "INSERT INTO team_channel_policies (organization_id, channel_id, group_subject, "
               "scope, updated_by) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), :s, "
               "CAST(:sc AS jsonb), :m)", c=channel, s=f"group:{SALES}",
               sc=json.dumps(scope), m=MAKER)


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 - a fixture
    """The two orgs of the module docstring."""
    p = promoted
    a, b = p.org_a, p.org_b
    asha = _person(p, a, "asha", ("feature:crm", "feature:projects"))
    ben = _person(p, a, "ben", ("feature:projects",))
    cleo = _person(p, a, "cleo", ())
    _person(p, b, "bob", ("feature:crm", "feature:projects"))
    _group(p, a, SALES, [asha, ben, cleo])
    w = SimpleNamespace(p=p, a=a, b=b, dsn=p.app_url.render_as_string(hide_password=False))
    w.p1 = _project(p, a, f"group:{SALES}")
    w.p_asha = _project(p, a, _email("asha"))
    w.t1 = _task(p, a, w.p1, "Ship the brochure")
    w.t_asha = _task(p, a, w.p_asha, "Asha alone")
    # The group reads P2, and the policy leaves it out.
    w.p2 = _project(p, a, f"group:{SALES}")
    w.t2 = _task(p, a, w.p2, "Group work out of the policy")
    w.p_b = _project(p, b, "org")
    w.t_b = _task(p, b, w.p_b, "Org B work")
    w.atlas = _deal(p, a, "Atlas")
    w.deal_b = _deal(p, b, "Borealis of B")
    _admin_sql(p, a,
               "INSERT INTO crm_settings (organization_id, access, access_groups) "
               "VALUES (CAST(:o AS uuid), 'groups', CAST(:g AS text[])) "
               "ON CONFLICT (organization_id) DO UPDATE SET access = EXCLUDED.access, "
               "access_groups = EXCLUDED.access_groups", g=[f"group:{SALES}"])
    w.ch = _channel(p, a, "Sales floor", [_email("asha"), _email("ben"), _email("cleo")])
    # The policy leaves out deals and the project of Asha alone.
    _policy(p, a, w.ch, {"apps": ["projects", "crm"], "projects": [w.p1],
                         "crm_kinds": ["contacts"]})
    yield w
    for org in (a, b):
        with p.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            c.execute(text("DELETE FROM team_channels WHERE created_by = :m"), {"m": MAKER})
            c.execute(text("DELETE FROM pm_projects WHERE created_by = :m"), {"m": MAKER})
            c.execute(text("DELETE FROM crm_deals WHERE organization_id = CAST(:o AS uuid)"),
                      {"o": org})
            c.execute(text("DELETE FROM crm_settings WHERE organization_id = CAST(:o AS uuid)"),
                      {"o": org})
            c.execute(text("DELETE FROM org_group WHERE slug LIKE :t"), {"t": f"%{TAG}"})
            c.execute(text("DELETE FROM app_user WHERE email LIKE :t"), {"t": f"%.{TAG}@%"})


@pytest.fixture
def ns(world, monkeypatch):
    """The flag on for org A."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "team_channels_orgs", world.a, raising=False)
    return world


async def _in(w: Any, org: str, fn: Any) -> Any:
    """Run *fn(db)* in one ``tenant_session`` of *org*, as the app role."""
    from acb_common.db import tenant_session

    async with tenant_engine_scope(w.dsn), tenant_session(org) as db:
        return await fn(db)


async def _tag(w: Any, who: str) -> ChannelRun:
    run = await _in(w, w.a, lambda db: open_tag_run(db, w.ch, "email", _email(who)))
    assert run is not None and run.asker == _email(who)
    return run


async def _handoff(w: Any, run: ChannelRun, body: str) -> tuple[Any, Handoff]:
    async def _both(db: Any) -> tuple[Any, Handoff]:
        verdict = await send_check(db, run, body)
        return verdict, await asker_handoff(db, run, verdict.removed)

    return await _in(w, w.a, _both)


def _body(w: Any) -> str:
    return (f"Atlas is close: {crm_href('deal', w.atlas)}\n"
            f"Asha's own work: /projects?task={w.t_asha}\n"
            f"The brochure: /projects?task={w.t1}")


# ── R8: the hand-off ────────────────────────────────────────────────────────

@_DB_GATE
async def test_a_asha_gets_the_bare_link_of_atlas_and_no_title(ns) -> None:
    """(a) Item 1h: the policy leaves out Atlas and the project of Asha
    alone. Asha can open both alone, so she gets two bare links, with no
    title and no field value. The post keeps the brochure line."""
    run = await _tag(ns, "asha")
    verdict, out = await _handoff(ns, run, _body(ns))
    assert verdict.message is not None
    assert verdict.message.text == f"The brochure: /projects?task={ns.t1}"
    assert set(verdict.removed) == {TypedRef("deals", ns.atlas), TypedRef(TASK_KIND, ns.t_asha)}
    assert out.asker == _email("asha")
    assert out.lines == (crm_href("deal", ns.atlas), f"/projects?task={ns.t_asha}")
    # A random id can hold "7300", so the ids leave the text first.
    said = out.text.replace(ns.atlas, "").replace(ns.t_asha, "")
    for word in ("Atlas", "7300", "Asha alone", "close", "own work"):
        assert word not in said, word


@_DB_GATE
async def test_b_ben_gets_a_line_that_names_no_record(ns) -> None:
    """(b) Ben has no ``feature:crm``, and the project of Asha alone is not
    his. He gets one "cannot share" line for each, with no id and no title."""
    run = await _tag(ns, "ben")
    verdict, out = await _handoff(ns, run, _body(ns))
    assert len(verdict.removed) == 2
    assert out.lines == (CANNOT_SHARE, CANNOT_SHARE)
    for word in (ns.atlas, ns.t_asha, "Atlas", "Asha alone", "/crm", "/projects"):
        assert word not in out.text, word


@_DB_GATE
async def test_c_a_workflow_post_gets_an_empty_handoff(ns) -> None:
    """(c) A workflow post has no asker. The send check removes the same
    parts, and the hand-off is empty."""
    run = await _in(ns, ns.a, lambda db: open_channel_run(db, ns.ch, _email("asha")))
    assert run is not None and run.asker is None
    verdict, out = await _handoff(ns, run, _body(ns))
    assert len(verdict.removed) == 2
    assert out.empty and out.asker is None


@_DB_GATE
async def test_e_the_asker_check_runs_with_resolve_session_access_broken(
        ns, monkeypatch) -> None:
    """(e) D-CHT-2: the asker check gives the same answer while
    ``resolve_session_access`` raises."""
    import acb_auth.access as access

    async def _boom(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the asker check called resolve_session_access")

    monkeypatch.setattr(access, "resolve_session_access", _boom)
    run = await _tag(ns, "asha")
    _verdict, out = await _handoff(ns, run, _body(ns))
    assert out.lines == (crm_href("deal", ns.atlas), f"/projects?task={ns.t_asha}")


@_DB_GATE
async def test_f_a_record_of_org_b_never_reaches_the_handoff(ns) -> None:
    """(f) A link to a deal of org B comes out of the post. Asha cannot open
    it from org A, so its line names no record."""
    run = await _tag(ns, "asha")
    body = f"From B: {crm_href('deal', ns.deal_b)}\nHello team"
    verdict, out = await _handoff(ns, run, body)
    assert verdict.removed == (TypedRef("deals", ns.deal_b),)
    assert out.lines == (CANNOT_SHARE,)
    assert ns.deal_b not in out.text and "Borealis" not in out.text
    assert not await _in(ns, ns.a, lambda db: asker_opens_record(
        db, _email("asha"), "deals", ns.deal_b))
    assert not await _in(ns, ns.b, lambda db: asker_opens_record(
        db, _email("asha"), "deals", ns.atlas))


@_DB_GATE
async def test_the_asker_check_reads_no_cut(ns) -> None:
    """The asker check reads only the asker's own read: no policy cut and
    no group cut. A record of no known kind and a bad id fail."""
    async def _checks(db: Any) -> list[bool]:
        return [
            await asker_opens_record(db, _email("asha"), "deals", ns.atlas),
            await asker_opens_record(db, _email("asha"), TASK_KIND, ns.t_asha),
            await asker_opens_record(db, _email("ben"), "deals", ns.atlas),
            await asker_opens_record(db, _email("ben"), TASK_KIND, ns.t_asha),
            await asker_opens_record(db, _email("ben"), TASK_KIND, ns.t1),
            await asker_opens_record(db, _email("asha"), UNKNOWN_KIND, ns.atlas),
            await asker_opens_record(db, _email("asha"), "deals", "not-a-uuid"),
            await asker_opens_record(db, "", "deals", ns.atlas),
        ]

    assert await _in(ns, ns.a, _checks) == [True, True, False, False, True,
                                            False, False, False]


@_DB_GATE
async def test_a_reference_of_no_known_kind_gets_no_line(ns) -> None:
    """A mail id in the post comes out, and the hand-off says nothing of it."""
    run = await _tag(ns, "asha")
    mail = str(uuid.uuid4())
    verdict, out = await _handoff(ns, run, f"Mail /email?email={mail}\nHello")
    assert verdict.removed == (TypedRef(UNKNOWN_KIND, mail),)
    assert out.empty


class _SyncDb:
    """An awaitable ``execute`` over one sync connection, for the call of
    an async read on the admin engine."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    async def execute(self, statement: Any, params: Any = None) -> Any:
        return self.conn.execute(statement, params or {})


@_DB_GATE
async def test_fix_f1_the_asker_check_names_the_bound_org_without_rls(ns) -> None:
    """F1 (the optional gap): on a migrated ladder ``pm_tasks`` and
    ``app_user`` have no RLS. The check runs on the admin engine, which RLS
    does not filter, bound to org A. A deal and a task of org B fail. The
    records of org A pass, as the control.

    The task case does not isolate the org clause of ``_TASK_PROJECT_SQL``.
    ``_VISIBLE_PROJECTS_SQL`` names the org of the asker too, so either
    clause stops the task of org B. No test fences that clause alone."""
    with ns.p.admin_engine.begin() as c:
        bypass = c.execute(text(
            "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user"
        )).scalar()
        assert bypass, "this test needs a connection that RLS does not filter"
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": ns.a})
        db = _SyncDb(c)
        got = [
            await asker_opens_record(db, _email("asha"), "deals", ns.atlas),
            await asker_opens_record(db, _email("asha"), TASK_KIND, ns.t_asha),
            await asker_opens_record(db, _email("asha"), "deals", ns.deal_b),
            await asker_opens_record(db, _email("asha"), TASK_KIND, ns.t_b),
            await asker_opens_record(db, _email("bob"), TASK_KIND, ns.t_b),
        ]
    assert got == [True, True, False, False, False]


@_DB_GATE
async def test_fix_p2_a_task_needs_feature_projects(ns) -> None:
    """Review P2: the Projects router needs ``feature:projects``. Cleo reads
    P2 through the group, and she has no ``feature:projects``, so she could
    not open the link. She gets "cannot share". Asha holds the feature and
    gets the bare link, as the control."""
    body = f"Group work: /projects?task={ns.t2}\nHello team"
    asha = await _tag(ns, "asha")
    _verdict, mine = await _handoff(ns, asha, body)
    assert mine.lines == (f"/projects?task={ns.t2}",)
    cleo = await _tag(ns, "cleo")
    verdict, hers = await _handoff(ns, cleo, body)
    assert verdict.removed == (TypedRef(TASK_KIND, ns.t2),)
    assert hers.lines == (CANNOT_SHARE,)
    assert ns.t2 not in hers.text
