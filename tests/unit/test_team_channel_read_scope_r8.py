"""CH-TEAM-1b — the read rule, the tool list and the send check (task 5124).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, the
CH-TEAM-1 block (done-when list) and the CH-TEAM-1b block, §19.1b (D-CHT-1 to
D-CHT-4), and ``front_office_apps.md`` §2.7 rules 3 and 4a. Code:
``gateway/team_channels/read_scope.py``, ``run_tools.py``,
``send_check.py``, ``adapters.py``, ``acb_skills/team_channel.py``, the
channel branches of ``acb_skills/crm_tools.py`` and of ``list_tasks`` in
``skill_projects/reads.py``, and ``routes/crm/access.crm_access_for``.

Two halves.

* **Hermetic** (no database): the tool list, the guard pair, the structure
  of the package, the seal of a checked message and the parse of typed
  references.
* **R8** (a REAL Postgres): the phase-4 catalog of
  ``test_h3_rls_promotion_rehearsal``, as its NOSUPERUSER NOBYPASSRLS role,
  through ``tenant_session`` under FORCE RLS. Org A holds two members of the
  bound group (Asha, Ben), a group member with ``data:org:read`` (Dora), a
  member of a second group (Carl), an admin outside the group (Erin) and an
  outsider address. Org B is the second org, with a group of the same slug.

Done-when of the CH-TEAM-1 list → test (the CH-TEAM-1b items):

| # | Test |
|---|---|
| 1 | ``test_dw1_a_policy_that_leaves_out_atlas_never_reads_or_sends_it`` |
| 2 | ``test_dw2_a_channel_with_an_outsider_reads_no_record`` |
| 3 | ``test_dw3_the_guard_withholds_and_refuses_each_mail_tool``, ``test_dw3_dw10_the_guard_withholds_each_family_tool_off_the_list``, ``test_dw3_a_mail_thread_never_reaches_a_channel`` |
| 4 | ``test_dw4_a_record_outside_the_policy_never_passes``, ``test_dw4_a_record_that_the_group_cannot_read_never_passes``, ``test_dw4_a_record_that_the_reader_cannot_open_never_passes``, ``test_dw4_each_crm_tool_result_holds_only_rows_that_pass``, ``test_dw4_list_tasks_holds_only_rows_that_pass`` |
| 6 | ``test_dw6_a_fake_adapter_sends_only_through_the_send_check``, ``test_dw6_only_the_send_check_makes_a_checked_message``, ``test_dw6_no_code_calls_deliver_but_send_to_channel`` |
| 7 | ``test_dw7_aggregate_and_note_search_return_the_channel_error``, ``test_dw7_the_guard_refuses_aggregate_and_note_search`` |
| 8 | ``test_dw8_each_listed_tool_has_a_filter_and_a_filter_test`` and the five ``test_filter_*`` tests that ``TESTED_FILTERS`` names |
| 9 | ``test_dw9_a_new_outsider_during_the_run_pauses_the_post``, ``test_dw9_a_new_member_during_the_run_is_seen_and_the_post_goes`` |
| 10 | ``test_dw10_a_channel_run_holds_no_line_of_the_askers_one_to_one_thread``, ``test_dw10_the_run_module_reads_no_thread_memory_or_mail``, ``test_dw3_dw10_the_guard_withholds_each_family_tool_off_the_list`` |
| 11 | ``test_dw11_crm_list_records_prints_no_total``, ``test_dw11_list_tasks_prints_no_total`` |
| 12 | ``test_dw12_a_channel_with_no_policy_reads_no_record``, ``test_dw12_a_run_with_no_policy_sends_no_tool_read`` |
| 13 | ``test_dw13_the_package_never_names_resolve_session_access``, ``test_dw13_the_read_runs_with_resolve_session_access_broken`` |
| 14 | ``test_dw14_data_org_read_does_not_widen_the_read_of_the_group`` |

The fix round of the review (2026-12-10). Each test fails on a8cef13b92:

| Fix | Test |
|---|---|
| 1. The send check stops on any reason of the scope | ``test_fix1_a_policy_deleted_during_the_run_stops_the_send``, ``test_fix1_a_group_deleted_during_the_run_stops_the_send``, ``test_fix1_a_reader_suspended_during_the_run_stops_the_send`` |
| 2. A CRM filter reads only a named field | ``test_fix2_a_crm_filter_on_a_hidden_field_gets_the_channel_error``, ``test_fix2_a_filter_on_a_named_field_passes_in_title_order`` |
| 3. A task filter on a hidden part is refused | ``test_fix3_a_task_filter_on_a_hidden_part_gets_the_channel_error`` |
| 4. ``list_tasks`` reads each scope project alone | ``test_fix4_list_tasks_reads_the_scope_projects_past_the_portfolio``, ``test_fix4_list_tasks_pages_a_large_scope_project`` |
| 5. ``crm_deal_contacts`` prints in title order | ``test_fix5_deal_contacts_print_in_title_order_not_primary_first`` |
| 6. A scope over the project cap is refused | ``test_fix6_a_scope_over_the_project_cap_gets_the_channel_error`` |

The second round (2026-12-10) adds the empty-value cases of fix 2 (``custom`` with an empty value, and ``q=""``), and fixes 5 and 6. The new cases of fixes 2 and 5 fail on bf03afb350. Fix 6 fails when a mutation raises ``CHANNEL_PROJECT_CAP``.

Done-when 5 stays with CH-TEAM-1a (``test_a1_a_channel_of_another_org_never_resolves``).
This file adds ``test_r8_a_channel_and_a_record_of_org_b_never_pass``.

Mutation table (R7). Each row names a mutation and a test that it breaks.
The column "Run" says if the build ran the mutation (2026-12-07, or the date in the row).

| # | Mutation | Test that fails | Run |
|---|---|---|---|
| M1 | ``send_to_channel`` calls ``deliver_checked`` with no ``send_check`` | ``test_dw6_a_fake_adapter_sends_only_through_the_send_check``, ``test_dw6_no_code_calls_deliver_but_send_to_channel`` | yes |
| M2 | ``channel_read_scope`` skips the pause | ``test_dw2_a_channel_with_an_outsider_reads_no_record``, ``test_dw9_a_new_outsider_during_the_run_pauses_the_post`` | yes |
| M3 | ``channel_read_scope`` skips the read of the group | ``test_dw4_a_record_that_the_group_cannot_read_never_passes``, ``test_dw14_data_org_read_does_not_widen_the_read_of_the_group`` | yes |
| M4 | ``ChannelReadScope.crm_row`` keeps every field | ``test_dw4_each_crm_tool_result_holds_only_rows_that_pass`` | yes |
| M5 | ``_channel_list`` prints the total of the route | ``test_dw11_crm_list_records_prints_no_total`` | yes |
| M6 | ``send_check`` keeps a line with a uuid of no known kind | ``test_dw3_a_mail_thread_never_reaches_a_channel`` | yes |
| M7 | ``_channel_list`` reads a kind that the pin does not read | ``test_dw1_a_policy_that_leaves_out_atlas_never_reads_or_sends_it``, ``test_dw12_a_run_with_no_policy_sends_no_tool_read`` | yes, 2026-12-10 |
| M8 | ``channel_read_scope`` cuts the projects by the reader only | ``test_dw4_a_record_that_the_group_cannot_read_never_passes`` | yes, 2026-12-10 |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_channel_read_scope_r8.py -v -rs

Without the database each R8 test SKIPS, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

import ast
import json
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.team_channels", reason="gateway not installed")

from acb_skills import crm_tools
from acb_skills.team_channel import CHANNEL_REFUSAL, channel_pin
from acb_skills.tool_guard import RefuseTools, WithholdTools
from gateway.team_channels import adapters
from gateway.team_channels.read_scope import (
    NO_CHANNEL,
    NO_POLICY,
    NO_READER,
    TASK_KIND,
    ChannelReadScope,
    channel_read_scope,
    reads_record,
)
from gateway.team_channels.run_tools import (
    CHANNEL_RUN_TOOLS,
    NEVER_CHANNEL_TOOLS,
    ROW_FILTERS,
    ChannelPin,
    ChannelRun,
    channel_thread_id,
    channel_tool_guard,
    open_channel_run,
)
from gateway.team_channels.send_check import (
    UNKNOWN_KIND,
    CheckedMessage,
    SendRefused,
    TypedRef,
    send_check,
    typed_references,
)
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
_PACKAGE = _GATEWAY / "team_channels"
TAG = uuid.uuid4().hex[:8]
SALES = f"sales{TAG}"
OPS = f"ops{TAG}"
MAKER = "maker@scope-r8.test"
OUTSIDER = f"stranger.{TAG}@elsewhere.test"

#: Each listed tool → the test of its filter for each row (done-when 8). A
#: tool that joins ``CHANNEL_RUN_TOOLS`` with no entry here fails
#: ``test_dw8_each_listed_tool_has_a_filter_and_a_filter_test``.
TESTED_FILTERS: dict[str, str] = {
    "crm_get_record": "test_filter_crm_get_record",
    "crm_list_records": "test_filter_crm_list_records",
    "crm_deal_contacts": "test_filter_crm_deal_contacts",
    "list_tasks": "test_filter_list_tasks",
    "read_earlier_group_messages": "test_filter_read_earlier_group_messages",
}


# ── Hermetic: the list, the guard and the package ───────────────────────────

def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    """An R8 suite that CI does not list still skips in silence (CIV-33c-2)."""
    assert "tests/unit/test_team_channel_read_scope_r8.py" in r8_lists.must_run()


def test_dw8_each_listed_tool_has_a_filter_and_a_filter_test() -> None:
    """Done-when 8: a tool joins the list only with a filter and its test."""
    assert set(CHANNEL_RUN_TOOLS) == set(ROW_FILTERS)
    assert set(CHANNEL_RUN_TOOLS) == set(TESTED_FILTERS)
    for tool, test_name in TESTED_FILTERS.items():
        assert callable(globals().get(test_name)), f"{tool}: no test {test_name}"
    assert not set(CHANNEL_RUN_TOOLS) & set(NEVER_CHANNEL_TOOLS)
    assert set(ROW_FILTERS.values()) <= {"crm_row", "task_row", "own_group"}


def _tool(name: str) -> Any:
    return SimpleNamespace(name=name)


_MAIL_TOOLS = ("read_thread", "read_email", "search_emails", "query_inbox")
_MEMORY_TOOLS = ("recall_memory", "remember", "search_past_chats")


async def test_dw3_the_guard_withholds_and_refuses_each_mail_tool() -> None:
    """Done-when 3 (read side): no mail tool reaches a channel run. The
    pair of ``tool_guard`` takes each tool off the list out of the request,
    and answers a call with the channel error."""
    withhold, refuse = channel_tool_guard()
    assert isinstance(withhold, WithholdTools) and isinstance(refuse, RefuseTools)
    names = [*CHANNEL_RUN_TOOLS, *_MAIL_TOOLS, *_MEMORY_TOOLS, *NEVER_CHANNEL_TOOLS]
    ctx = SimpleNamespace(options={"tools": [_tool(n) for n in names]})
    nexts: list[str] = []

    async def _next() -> None:
        nexts.append("next")

    await withhold.process(ctx, _next)
    assert [t.name for t in ctx.options["tools"]] == list(CHANNEL_RUN_TOOLS)
    for name in (*_MAIL_TOOLS, *_MEMORY_TOOLS):
        call = SimpleNamespace(function=_tool(name), result=None)
        await refuse.process(call, _next)
        assert call.result.startswith(CHANNEL_REFUSAL)
    assert nexts == ["next"]  # only the request went on, no refused call ran


async def test_dw3_dw10_the_guard_withholds_each_family_tool_off_the_list() -> None:
    """Done-when 3 and 10 (read side): the guard takes out each tool of each
    family of ``skill_families.SKILL_FAMILIES`` that is not on the list. That
    holds the mail packs, memory, history and the chat threads. The names
    come from the registry, so a new mail or memory tool is in this test."""
    from acb_skills.skill_families import SKILL_FAMILIES

    every = sorted({str(t) for fam in SKILL_FAMILIES.values() for t in fam.get("tools") or ()})
    for family in ("email", "email-setup", "memory", "history", "chat-threads"):
        assert SKILL_FAMILIES[family]["tools"], family
    off = [n for n in every if n not in CHANNEL_RUN_TOOLS]
    assert {"read_thread", "read_email", "query_inbox"} <= set(off)
    withhold, refuse = channel_tool_guard()
    ctx = SimpleNamespace(options={"tools": [_tool(n) for n in every]})

    async def _next() -> None:
        return None

    await withhold.process(ctx, _next)
    assert {t.name for t in ctx.options["tools"]} <= set(CHANNEL_RUN_TOOLS)

    async def _never() -> None:
        raise AssertionError("a refused tool ran")

    for name in off:
        call = SimpleNamespace(function=_tool(name), result=None)
        await refuse.process(call, _never)
        assert call.result == f"{CHANNEL_REFUSAL} Tool: {name}.", name


async def test_dw7_the_guard_refuses_aggregate_and_note_search() -> None:
    """Done-when 7 (the guard): a call of either one gets the channel error,
    and the tool never runs."""
    _withhold, refuse = channel_tool_guard()
    for name in ("crm_aggregate", "crm_search_notes"):
        call = SimpleNamespace(function=_tool(name), result=None)

        async def _never() -> None:
            raise AssertionError("a refused tool ran")

        await refuse.process(call, _never)
        assert call.result == f"{CHANNEL_REFUSAL} Tool: {name}."


def _names(path: Path) -> set[str]:
    """Each name that the code of *path* uses: names, attributes, imports
    and string constants that are not docstrings."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = {
        id(node.body[0].value) for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        and node.body and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            out.add(node.id)
        elif isinstance(node, ast.Attribute):
            out.add(node.attr)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            out.update(a.name.rsplit(".", 1)[-1] for a in node.names)
            if isinstance(node, ast.ImportFrom) and node.module:
                out.add(node.module)
        elif (isinstance(node, ast.Constant) and isinstance(node.value, str)
              and id(node) not in docs):
            out.add(node.value)
    return out


def test_dw13_the_package_never_names_resolve_session_access() -> None:
    """Done-when 13 (D-CHT-2): no module of ``gateway/team_channels/``
    names ``resolve_session_access`` in code."""
    files = sorted(_PACKAGE.glob("*.py"))
    assert {p.name for p in files} >= {"read_scope.py", "run_tools.py", "send_check.py",
                                       "adapters.py", "group_read.py"}
    for path in files:
        assert "resolve_session_access" not in _names(path), path.name


def test_dw10_the_run_module_reads_no_thread_memory_or_mail() -> None:
    """Done-when 10 (structure): the run module and the read rule import no
    chat store, no memory and no mail, and name no chat table."""
    for name in ("run_tools.py", "read_scope.py", "send_check.py", "adapters.py"):
        used = _names(_PACKAGE / name)
        for word in ("gateway.routes.chat", "gateway.chat_fold", "bot_run",
                     "acb_memory", "memory_tools", "email_chat_context"):
            assert word not in used, (name, word)
        src = (_PACKAGE / name).read_text(encoding="utf-8").lower()
        assert "chat_messages" not in src and "chat_sessions" not in src


def test_dw6_no_code_calls_deliver_but_send_to_channel() -> None:
    """Done-when 6 (structure): the one call of ``deliver_checked`` in the gateway
    is in ``send_to_channel``, after its call of ``send_check``. Only
    ``send_check.py`` names the seal."""
    calls: list[tuple[str, str]] = []
    for path in sorted(_GATEWAY.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for node in ast.walk(fn):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "deliver_checked"):
                    calls.append((path.relative_to(_GATEWAY).as_posix(), fn.name))
        if path.name != "send_check.py":
            assert "_SEAL" not in _names(path), path
    assert calls == [("team_channels/adapters.py", "send_to_channel")]
    tree = ast.parse((_PACKAGE / "adapters.py").read_text(encoding="utf-8"))
    fn = next(n for n in ast.walk(tree)
              if isinstance(n, ast.AsyncFunctionDef) and n.name == "send_to_channel")
    lines = {}
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
            lines.setdefault(name, node.lineno)
    assert lines["send_check"] < lines["deliver_checked"]


def test_dw6_only_the_send_check_makes_a_checked_message() -> None:
    """Done-when 6: a forged message has no seal, so no adapter gets one."""
    with pytest.raises(SendRefused):
        CheckedMessage(seal=object(), channel_id="c", text="hi", removed=(),
                       participants_version=1, changed=False)


def test_typed_references_type_urls_and_returned_ids() -> None:
    deal, task, other = (str(uuid.uuid4()) for _ in range(3))
    returned = {deal: "deals"}
    body = (f"Deal {deal.upper()}\n"
            f"Open /crm?tab=contacts&contact={other}\n"
            f"Task /projects?task={task}\n"
            f"Mail /email?email={other}")
    refs = typed_references(body, returned)
    assert refs == [
        (0, TypedRef("deals", deal)),
        (1, TypedRef("contacts", other)),
        (2, TypedRef(TASK_KIND, task)),
        (3, TypedRef(UNKNOWN_KIND, other)),
    ]


def test_filter_read_earlier_group_messages() -> None:
    """The filter of ``read_earlier_group_messages`` (``own_group``): each
    message is of the one org and the one group of the run (FO-74,
    ``readback._own``). A message of another group or org comes out."""
    from gateway.routes.whatsapp_channel.readback import GroupMessage, GroupScope, _own

    assert ROW_FILTERS["read_earlier_group_messages"] == "own_group"
    org, other_org = str(uuid.uuid4()), str(uuid.uuid4())
    scope = GroupScope(organization_id=org, chat_id="grp-1")

    def _m(mid: str, o: str, chat: str) -> GroupMessage:
        return GroupMessage(message_id=mid, organization_id=o, chat_id=chat,
                            account_id="a", direction="in", kind="text",
                            sender_name="s", text=mid, at=datetime.now(UTC))

    kept, dropped = _own(scope, [_m("mine", org, "GRP-1"), _m("other", org, "grp-2"),
                                 _m("foreign", other_org, "grp-1")])
    assert [m.message_id for m in kept] == ["mine"] and dropped == 2


def test_a_scope_that_reads_nothing_passes_no_row() -> None:
    nothing = ChannelReadScope(channel_id="c", reader="r", participants_version=1,
                               reason=NO_POLICY, crm_kinds=frozenset({"deals"}),
                               projects=frozenset({str(uuid.uuid4())}))
    assert nothing.reads_nothing
    assert nothing.crm_row("deals", {"id": str(uuid.uuid4()), "name": "x"}) is None
    pid = next(iter(nothing.projects))
    assert nothing.task_row({"id": str(uuid.uuid4()), "project_id": pid}) is None


# ── R8: the fixtures ────────────────────────────────────────────────────────

def _admin_sql(p: Any, org: str, sql: str, **params: Any) -> Any:
    """A seed write as the owner, bound to *org* first."""
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        result = c.execute(text(sql), {"o": org, **params})
        return result.first() if result.returns_rows else None


def _email(key: str) -> str:
    return f"{key}.{TAG}@scope-r8.test"


def _person(p: Any, org: str, key: str, permissions: tuple[str, ...]) -> str:
    row = _admin_sql(p, org,
                     "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                     "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) RETURNING id::text",
                     e=_email(key))
    for permission in permissions:
        _admin_sql(p, org,
                   "INSERT INTO user_permission_override (user_id, permission, effect, reason, "
                   "set_by, organization_id) VALUES (CAST(:u AS uuid), :perm, 'allow', "
                   "'CH-TEAM-1b R8', 'seed@scope-r8.test', CAST(:o AS uuid))",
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


def _project(p: Any, org: str, grant: str | None) -> str:
    pid = str(uuid.uuid4())
    _admin_sql(p, org,
               "INSERT INTO pm_projects (id, organization_id, name, created_by, owns_statuses) "
               "VALUES (CAST(:id AS uuid), CAST(:o AS uuid), 'board', :e, true)",
               id=pid, e=MAKER)
    if grant is not None:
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
                      "VALUES (CAST(:o AS uuid), :n, CAST(:s AS uuid), 5000) RETURNING id::text",
                      n=name, s=status)[0]


def _contact(p: Any, org: str, first: str) -> str:
    return _admin_sql(p, org,
                      "INSERT INTO crm_contacts (organization_id, first_name, last_name) "
                      "VALUES (CAST(:o AS uuid), :f, 'Doe') RETURNING id::text", f=first)[0]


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
    """A policy row in SQL. A row can name a project that the group can no
    longer read: rule 2 says that such a part comes out at read time."""
    _admin_sql(p, org,
               "INSERT INTO team_channel_policies (organization_id, channel_id, group_subject, "
               "scope, updated_by) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), :s, "
               "CAST(:sc AS jsonb), :m)", c=channel, s=subject, sc=json.dumps(scope), m=MAKER)


def _crm_access(p: Any, org: str, access: str, groups: tuple[str, ...] = ()) -> None:
    _admin_sql(p, org,
               "INSERT INTO crm_settings (organization_id, access, access_groups) "
               "VALUES (CAST(:o AS uuid), :a, CAST(:g AS text[])) "
               "ON CONFLICT (organization_id) DO UPDATE SET access = EXCLUDED.access, "
               "access_groups = EXCLUDED.access_groups", a=access, g=list(groups))


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 - a fixture
    """The two orgs of the module docstring, their projects, tasks, CRM
    records and channels."""
    p = promoted
    a, b = p.org_a, p.org_b
    crm = ("feature:crm",)
    asha = _person(p, a, "asha", crm)
    ben = _person(p, a, "ben", crm)
    dora = _person(p, a, "dora", ("data:org:read", *crm))
    carl = _person(p, a, "carl", crm)
    _person(p, a, "erin", ("admin:access:manage",))
    fay = _person(p, a, "fay", crm)
    bob = _person(p, b, "bob", crm)
    _group(p, a, SALES, [asha, ben, dora, fay])
    _group(p, a, OPS, [carl])
    _group(p, b, SALES, [bob])
    w = SimpleNamespace(p=p, a=a, b=b, dsn=p.app_url.render_as_string(hide_password=False))
    # P1 and P2: the group reads both. The policy names P1, not P2.
    w.p1 = _project(p, a, f"group:{SALES}")
    w.p2 = _project(p, a, f"group:{SALES}")
    # Only Asha reads P_ASHA, only the other group reads P_OPS, and only
    # data:org:read reads P_NONE. The policy names all three in SQL.
    w.p_asha = _project(p, a, _email("asha"))
    w.p_ops = _project(p, a, f"group:{OPS}")
    w.p_none = _project(p, a, None)
    w.p_b = _project(p, b, f"group:{SALES}")
    w.t1 = _task(p, a, w.p1, "Ship the brochure")
    w.t2 = _task(p, a, w.p2, "Unnamed board work")
    w.t_asha = _task(p, a, w.p_asha, "Asha alone")
    w.t_ops = _task(p, a, w.p_ops, "Ops work")
    w.t_none = _task(p, a, w.p_none, "Nobody's work")
    w.t_b = _task(p, b, w.p_b, "Org B work")
    w.atlas = _deal(p, a, "Atlas")
    w.borealis = _deal(p, a, "Borealis")
    w.cora = _contact(p, a, "Cora")
    w.deal_b = _deal(p, b, "B deal")
    full = {"apps": ["projects", "crm"],
            "projects": [w.p1, w.p_asha, w.p_ops, w.p_none],
            "crm_kinds": ["deals", "contacts"], "fields": {"deals": ["amount"]}}
    members = [_email("asha"), _email("ben")]
    w.ch_main = _channel(p, a, "Sales floor", members)
    _policy(p, a, w.ch_main, f"group:{SALES}", full)
    w.ch_noatlas = _channel(p, a, "Contacts only", members)
    _policy(p, a, w.ch_noatlas, f"group:{SALES}", {"apps": ["crm"], "crm_kinds": ["contacts"]})
    w.ch_nopolicy = _channel(p, a, "No policy", members)
    w.ch_fields = _channel(p, a, "Owners and close dates", members)
    _policy(p, a, w.ch_fields, f"group:{SALES}", {
        "apps": ["crm"], "crm_kinds": ["deals"],
        "fields": {"deals": ["owner_email", "expected_close_date"]}})
    w.ch_out = _channel(p, a, "With a stranger", [*members, OUTSIDER])
    _policy(p, a, w.ch_out, f"group:{SALES}", full)
    w.ch_b = _channel(p, b, "B floor", [_email("bob")])
    _policy(p, b, w.ch_b, f"group:{SALES}", {"apps": ["projects", "crm"], "projects": [w.p_b],
                                            "crm_kinds": ["deals"]})
    _crm_access(p, b, "groups", (f"group:{SALES}",))
    yield w
    for org in (a, b):
        with p.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            c.execute(text("DELETE FROM team_channels WHERE created_by = :m"), {"m": MAKER})
            c.execute(text("DELETE FROM pm_projects WHERE created_by = :m"), {"m": MAKER})
            c.execute(text("DELETE FROM crm_deals WHERE organization_id = CAST(:o AS uuid)"),
                      {"o": org})
            c.execute(text("DELETE FROM crm_contacts WHERE organization_id = CAST(:o AS uuid)"),
                      {"o": org})
            c.execute(text("DELETE FROM crm_settings WHERE organization_id = CAST(:o AS uuid)"),
                      {"o": org})
            c.execute(text("DELETE FROM org_group WHERE slug LIKE :t"), {"t": f"%{TAG}"})
            c.execute(text("DELETE FROM app_user WHERE email LIKE :t"), {"t": f"%.{TAG}@%"})


@pytest.fixture
def ns(world, monkeypatch):
    """The flag on for org A, the CRM open to the bound group, and one fake
    adapter for the kind ``email``, the kind of each channel of this file."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "team_channels_orgs", world.a, raising=False)
    _crm_access(world.p, world.a, "groups", (f"group:{SALES}",))
    fake = _FakeAdapter()
    adapters.register_adapter(fake)
    world.fake = fake
    yield world
    adapters.unregister_adapter(fake.kind)
    _admin_sql(world.p, world.a,
               "UPDATE team_channel_participants SET left_at = now() "
               "WHERE channel_id = CAST(:c AS uuid) AND address = :x AND left_at IS NULL",
               c=world.ch_main, x=OUTSIDER)


class _FakeAdapter:
    """A planted adapter. It takes only a checked message."""

    kind = "email"

    def __init__(self) -> None:
        self.sent: list[str] = []
        self.log: list[str] = []

    async def deliver_checked(self, channel: Any, message: CheckedMessage) -> None:
        assert isinstance(message, CheckedMessage), "a send skipped the send check"
        self.log.append("deliver")
        self.sent.append(message.text)


async def _in(w: Any, org: str, fn: Any) -> Any:
    """Run *fn(db)* in one ``tenant_session`` of *org*, as the app role."""
    from acb_common.db import tenant_session

    async with tenant_engine_scope(w.dsn), tenant_session(org) as db:
        return await fn(db)


async def _scope(w: Any, channel: str, who: str, org: str | None = None) -> ChannelReadScope:
    return await _in(w, org or w.a,
                     lambda db: channel_read_scope(db, channel, _email(who)))


async def _run(w: Any, channel: str, who: str) -> ChannelRun:
    run = await _in(w, w.a, lambda db: open_channel_run(db, channel, _email(who)))
    assert run is not None
    return run


def _deal_row(rid: str, name: str) -> dict[str, Any]:
    return {"id": rid, "name": name, "amount": 5000, "owner_email": "owner@x.test",
            "status_name": "Negotiation", "organization_name": "Acme",
            "custom": {"margin": "secret-margin"}}


def _fake_crm(monkeypatch: Any, routes: dict[str, Any]) -> list[str]:
    """``crm_tools._get`` answers from *routes*, and records each path."""
    calls: list[str] = []

    async def _get(path: str, params: dict[str, Any] | None = None,
                   timeout: float = 30.0) -> Any:
        calls.append(path)
        if path not in routes:
            raise AssertionError(f"no fake route {path}")
        return routes[path]

    monkeypatch.setattr(crm_tools, "_get", _get)
    return calls


def _fake_tasks(monkeypatch: Any, by_project: dict[str, list[dict[str, Any]]],
                portfolio: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """``/projects/tasks`` as the route answers it: one project with
    ``project_id``, else one page of the member's whole portfolio. The
    portfolio is every row of *by_project*, or *portfolio*. It records the
    params of each GET."""
    from skill_projects import reads

    calls: list[dict[str, Any]] = []
    every = portfolio if portfolio is not None else [
        r for rows in by_project.values() for r in rows]

    async def _get(path: str, params: dict[str, Any] | None = None) -> Any:
        assert path == "/projects/tasks"
        params = dict(params or {})
        calls.append(params)
        rows = by_project.get(str(params["project_id"]), []) if "project_id" in params else every
        size, page = int(params.get("page_size", 25)), int(params.get("page", 1))
        return {"rows": rows[(page - 1) * size:page * size], "total": len(rows)}

    async def _names(_ids: Any) -> dict[str, str]:
        return {}

    monkeypatch.setattr(reads, "get", _get)
    monkeypatch.setattr(reads, "_status_names", _names)
    return calls


def _task_row(rid: str, project: str, title: str) -> dict[str, Any]:
    return {"id": rid, "project_id": project, "root_project_id": project, "title": title,
            "number": 1}


# ── R8: the read rule ───────────────────────────────────────────────────────

@_DB_GATE
async def test_r8_the_scope_of_a_group_member(ns) -> None:
    """Asha reads P1 only: P2 is not in the policy, P_ASHA and P_NONE are
    out of the group's read, P_OPS is out of both. The CRM kinds pass."""
    scope = await _scope(ns, ns.ch_main, "asha")
    assert scope.reason is None
    assert scope.projects == frozenset({ns.p1})
    assert scope.crm_kinds == frozenset({"deals", "contacts"})
    assert scope.fields == {"deals": frozenset({"amount"}), "contacts": frozenset()}


@_DB_GATE
async def test_dw2_a_channel_with_an_outsider_reads_no_record(ns) -> None:
    """Done-when 2: the outsider pauses the channel, and the scope is empty."""
    scope = await _scope(ns, ns.ch_out, "asha")
    assert scope.paused and scope.reason == "paused:outsider"
    assert scope.reads_nothing and not scope.projects and not scope.crm_kinds
    assert scope.crm_row("deals", _deal_row(ns.atlas, "Atlas")) is None
    assert not await _in(ns, ns.a, lambda db: reads_record(db, scope, "deals", ns.atlas))


@_DB_GATE
async def test_dw12_a_channel_with_no_policy_reads_no_record(ns) -> None:
    """Done-when 12 (D-CHT-1): no policy row, no record."""
    scope = await _scope(ns, ns.ch_nopolicy, "asha")
    assert scope.reason == NO_POLICY and scope.reads_nothing
    assert not await _in(ns, ns.a, lambda db: reads_record(db, scope, TASK_KIND, ns.t1))


@_DB_GATE
async def test_dw12_a_run_with_no_policy_sends_no_tool_read(ns, monkeypatch) -> None:
    """Done-when 12 (the tools): in a run of a channel with no policy row,
    each listed tool answers with no row and sends no request."""
    from skill_projects import reads

    calls = _fake_crm(monkeypatch, {})

    async def _no_get(path: str, params: Any = None) -> Any:
        raise AssertionError(f"list_tasks read {path}")

    monkeypatch.setattr(reads, "get", _no_get)
    run = await _run(ns, ns.ch_nopolicy, "asha")
    with run.pinned():
        tasks = await reads.list_tasks()
        deals = await crm_tools.crm_list_records("deals")
        atlas = await crm_tools.crm_get_record("deals", ns.atlas)
        contacts = await crm_tools.crm_deal_contacts(ns.atlas)
    assert tasks.startswith("No task that this team channel shares")
    for answer, tool in ((deals, "crm_list_records"), (atlas, "crm_get_record"),
                         (contacts, "crm_deal_contacts")):
        assert answer == f"{CHANNEL_REFUSAL} Tool: {tool}."
    assert calls == [] and run.pin.returned == {}


@_DB_GATE
async def test_dw4_a_record_outside_the_policy_never_passes(ns) -> None:
    """Done-when 4: a task of a project that the policy does not name, a
    kind that it does not name, and a field that it does not name."""
    scope = await _scope(ns, ns.ch_main, "asha")
    assert scope.task_row(_task_row(ns.t2, ns.p2, "x")) is None
    assert not await _in(ns, ns.a, lambda db: reads_record(db, scope, TASK_KIND, ns.t2))
    assert scope.crm_row("leads", {"id": str(uuid.uuid4()), "lead_name": "L"}) is None
    cut = scope.crm_row("deals", _deal_row(ns.atlas, "Atlas"))
    assert cut == {"id": ns.atlas, "name": "Atlas", "amount": 5000}
    assert await _in(ns, ns.a, lambda db: reads_record(db, scope, "deals", ns.atlas))
    assert await _in(ns, ns.a, lambda db: reads_record(db, scope, TASK_KIND, ns.t1))


@_DB_GATE
async def test_dw4_a_record_that_the_group_cannot_read_never_passes(ns) -> None:
    """Done-when 4: Asha reads P_ASHA alone, so the channel does not. With
    the CRM setting ``admins``, an admin reader gets no CRM kind, because
    the group cannot read the CRM."""
    scope = await _scope(ns, ns.ch_main, "asha")
    assert ns.p_asha not in scope.projects
    assert scope.task_row(_task_row(ns.t_asha, ns.p_asha, "x")) is None
    _crm_access(ns.p, ns.a, "admins")
    erin = await _scope(ns, ns.ch_main, "erin")
    assert erin.reason is None and erin.crm_kinds == frozenset()
    assert not await _in(ns, ns.a, lambda db: reads_record(db, erin, "deals", ns.atlas))


@_DB_GATE
async def test_dw4_a_record_that_the_reader_cannot_open_never_passes(ns) -> None:
    """Done-when 4: Carl is a member of the org and not of the bound group.
    He cannot open P1, and the CRM rule (``groups``) does not admit him."""
    carl = await _scope(ns, ns.ch_main, "carl")
    assert carl.reason is None
    assert carl.projects == frozenset() and carl.crm_kinds == frozenset()
    assert not await _in(ns, ns.a, lambda db: reads_record(db, carl, TASK_KIND, ns.t1))
    stranger = await _in(ns, ns.a, lambda db: channel_read_scope(db, ns.ch_main, OUTSIDER))
    assert stranger.reason == NO_READER and stranger.reads_nothing


@_DB_GATE
async def test_dw14_data_org_read_does_not_widen_the_read_of_the_group(ns) -> None:
    """Done-when 14: Dora holds ``data:org:read`` and reads P_NONE alone.
    The channel still reads only what the group reads."""
    dora = await _scope(ns, ns.ch_main, "dora")
    assert dora.projects == frozenset({ns.p1})
    assert dora.task_row(_task_row(ns.t_none, ns.p_none, "x")) is None
    assert not await _in(ns, ns.a, lambda db: reads_record(db, dora, TASK_KIND, ns.t_none))


@_DB_GATE
async def test_r8_a_channel_and_a_record_of_org_b_never_pass(ns) -> None:
    """R5 and R8: org A's session does not see org B's channel, and a
    reader of org A gets nothing in org B."""
    assert (await _scope(ns, ns.ch_b, "asha")).reason == NO_CHANNEL
    scope = await _scope(ns, ns.ch_main, "asha")
    assert not await _in(ns, ns.a, lambda db: reads_record(db, scope, "deals", ns.deal_b))
    assert not await _in(ns, ns.a, lambda db: reads_record(db, scope, TASK_KIND, ns.t_b))
    in_b = await _scope(ns, ns.ch_b, "asha", org=ns.b)
    assert in_b.reason == NO_READER
    bob = await _in(ns, ns.b, lambda db: channel_read_scope(db, ns.ch_b, _email("bob")))
    assert bob.projects == frozenset({ns.p_b}) and bob.crm_kinds == frozenset({"deals"})


@_DB_GATE
async def test_dw13_the_read_runs_with_resolve_session_access_broken(ns, monkeypatch) -> None:
    """Done-when 13 (run time): the read gives the same scope while
    ``resolve_session_access`` raises."""
    import acb_auth.access as access

    async def _boom(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("a channel read called resolve_session_access")

    monkeypatch.setattr(access, "resolve_session_access", _boom)
    scope = await _scope(ns, ns.ch_main, "asha")
    assert scope.projects == frozenset({ns.p1})


@_DB_GATE
async def test_r8_the_run_stays_dark_while_the_flag_is_off(ns, monkeypatch) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "team_channels_orgs", "", raising=False)
    assert await _in(ns, ns.a, lambda db: open_channel_run(db, ns.ch_main, _email("asha"))) is None


# ── R8: the tools in a channel run ──────────────────────────────────────────

@_DB_GATE
async def test_filter_crm_list_records(ns, monkeypatch) -> None:
    """The filter of ``crm_list_records`` (``crm_row``)."""
    await test_dw4_each_crm_tool_result_holds_only_rows_that_pass(ns, monkeypatch)


@_DB_GATE
async def test_dw4_each_crm_tool_result_holds_only_rows_that_pass(ns, monkeypatch) -> None:
    """Done-when 4: the list keeps only the named fields of a deal, and a
    lead (a kind that the policy does not name) gives no row."""
    run = await _run(ns, ns.ch_main, "asha")
    lead = str(uuid.uuid4())
    _fake_crm(monkeypatch, {
        "/crm/deals": {"rows": [_deal_row(ns.atlas, "Atlas"), _deal_row(ns.borealis, "Borealis")],
                       "total": 2},
        "/crm/leads": {"rows": [{"id": lead, "lead_name": "Lead L"}], "total": 1},
    })
    with run.pinned():
        deals = await crm_tools.crm_list_records("deals")
        leads = await crm_tools.crm_list_records("leads")
    assert "Atlas" in deals and "Borealis" in deals and "5000" in deals
    for word in ("owner@x.test", "Negotiation", "Acme", "secret-margin"):
        assert word not in deals
    assert "Lead L" not in leads and lead not in leads
    assert run.pin.returned == {ns.atlas: "deals", ns.borealis: "deals"}


@_DB_GATE
async def test_filter_crm_get_record(ns, monkeypatch) -> None:
    """The filter of ``crm_get_record`` (``crm_row``): a record that does
    not pass and a record that does not exist get the same answer."""
    run = await _run(ns, ns.ch_noatlas, "asha")
    missing = str(uuid.uuid4())

    async def _get(path: str, params: Any = None, timeout: float = 30.0) -> Any:
        if path == f"/crm/deals/{ns.atlas}":
            return _deal_row(ns.atlas, "Atlas")
        if path == f"/crm/contacts/{ns.cora}":
            return {"id": ns.cora, "first_name": "Cora", "last_name": "Doe",
                    "email": "cora@acme.test"}
        raise crm_tools._GatewayError("not found", status=404, detail="Contact not found")

    monkeypatch.setattr(crm_tools, "_get", _get)
    with run.pinned():
        atlas = await crm_tools.crm_get_record("deals", ns.atlas)
        gone = await crm_tools.crm_get_record("contacts", missing)
        cora = await crm_tools.crm_get_record("contacts", ns.cora)
    assert atlas == gone == f"{CHANNEL_REFUSAL} Tool: crm_get_record."
    assert "Cora Doe" in cora and "cora@acme.test" not in cora
    assert run.pin.returned == {ns.cora: "contacts"}


@_DB_GATE
async def test_filter_crm_deal_contacts(ns, monkeypatch) -> None:
    """The filter of ``crm_deal_contacts`` (``crm_row``): the deal passes
    first, then each contact. A deal outside the policy gives no contact."""
    other = str(uuid.uuid4())
    routes = {
        f"/crm/deals/{ns.atlas}": _deal_row(ns.atlas, "Atlas"),
        f"/crm/deals/{ns.atlas}/contacts": {"rows": [
            {"role": "buyer", "is_primary": True,
             "contact": {"id": ns.cora, "first_name": "Cora", "last_name": "Doe",
                         "phone": "+91 99999 00000"}},
            {"role": "x", "contact": {"id": "not-a-uuid", "first_name": "Ghost"}},
            {"contact": {"id": other, "first_name": "Otto", "last_name": "Doe"}},
        ]},
    }
    _fake_crm(monkeypatch, routes)
    main = await _run(ns, ns.ch_main, "asha")
    with main.pinned():
        shown = await crm_tools.crm_deal_contacts(ns.atlas)
    assert "Cora Doe" in shown and "Otto Doe" in shown
    for word in ("Ghost", "+91", "buyer", "primary"):
        assert word not in shown
    noatlas = await _run(ns, ns.ch_noatlas, "asha")
    with noatlas.pinned():
        refused = await crm_tools.crm_deal_contacts(ns.atlas)
    assert refused == f"{CHANNEL_REFUSAL} Tool: crm_deal_contacts."
    assert noatlas.pin.returned == {}


@_DB_GATE
async def test_filter_list_tasks(ns, monkeypatch) -> None:
    """The filter of ``list_tasks`` (``task_row``)."""
    await test_dw4_list_tasks_holds_only_rows_that_pass(ns, monkeypatch)


@_DB_GATE
async def test_dw4_list_tasks_holds_only_rows_that_pass(ns, monkeypatch) -> None:
    """Done-when 4: of five tasks, only the task of P1 passes."""
    from skill_projects.reads import list_tasks

    rows = [_task_row(ns.t1, ns.p1, "Ship the brochure"),
            _task_row(ns.t2, ns.p2, "Unnamed board work"),
            _task_row(ns.t_asha, ns.p_asha, "Asha alone"),
            _task_row(ns.t_ops, ns.p_ops, "Ops work"),
            _task_row(ns.t_none, ns.p_none, "Nobody's work")]
    by_project: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_project.setdefault(row["project_id"], []).append(row)
    calls = _fake_tasks(monkeypatch, by_project)
    run = await _run(ns, ns.ch_main, "asha")
    with run.pinned():
        shown = await list_tasks()
    assert "Ship the brochure" in shown and ns.t1 in shown
    for title in ("Unnamed board work", "Asha alone", "Ops work", "Nobody's work"):
        assert title not in shown
    assert run.pin.returned == {ns.t1: TASK_KIND}
    assert {c["project_id"] for c in calls} == {ns.p1}
    assert all(c["include_subtree"] is False for c in calls)


@_DB_GATE
async def test_dw11_crm_list_records_prints_no_total(ns, monkeypatch) -> None:
    """Done-when 11 (D-CHT-4): the route says 97 match, and the answer
    holds no total and no paging line."""
    _fake_crm(monkeypatch, {"/crm/deals": {"rows": [_deal_row(ns.atlas, "Atlas")],
                                           "total": 97}})
    run = await _run(ns, ns.ch_main, "asha")
    with run.pinned():
        shown = await crm_tools.crm_list_records("deals", page=1, page_size=1)
    assert "Atlas" in shown
    assert not re.search(r"\b97\b", shown)
    for word in ("match,", "More", "page=2", "total"):
        assert word not in shown


@_DB_GATE
async def test_dw11_list_tasks_prints_no_total(ns, monkeypatch) -> None:
    """Done-when 11 (D-CHT-4): the route says 41 in total, and the answer
    holds no total. A full page names the next page with no number."""
    from skill_projects.reads import list_tasks

    rows = [_task_row(ns.t1, ns.p1, "Ship the brochure")]
    rows += [_task_row(str(uuid.uuid4()), ns.p1, f"Board item {i}") for i in range(40)]
    _fake_tasks(monkeypatch, {ns.p1: rows})
    run = await _run(ns, ns.ch_main, "asha")
    with run.pinned():
        shown = await list_tasks(page_size=2)
    assert "Ship the brochure" in shown
    assert not re.search(r"\b41\b", shown)
    for word in ("total", "showing 2"):
        assert word not in shown
    assert shown.endswith("More may exist: call again with page=2.")


@_DB_GATE
async def test_dw7_aggregate_and_note_search_return_the_channel_error(ns, monkeypatch) -> None:
    """Done-when 7: inside the tool too, each one answers the channel error
    and sends no request."""
    calls = _fake_crm(monkeypatch, {})
    run = await _run(ns, ns.ch_main, "asha")
    with run.pinned():
        total = await crm_tools.crm_aggregate("deals")
        notes = await crm_tools.crm_search_notes("pricing")
    assert total == f"{CHANNEL_REFUSAL} Tool: crm_aggregate."
    assert notes == f"{CHANNEL_REFUSAL} Tool: crm_search_notes."
    assert calls == [] and channel_pin() is None


# ── R8: the send check and the adapters ─────────────────────────────────────

async def _send(w: Any, run: ChannelRun, body: str) -> adapters.SendResult:
    return await _in(w, w.a, lambda db: adapters.send_to_channel(db, run, body))


@_DB_GATE
async def test_dw1_a_policy_that_leaves_out_atlas_never_reads_or_sends_it(ns, monkeypatch) -> None:
    """Done-when 1: the channel's policy leaves out deals, so Atlas. Asha's
    run names Atlas. The run never reads Atlas, and the message goes out
    without the line that names it."""
    calls = _fake_crm(monkeypatch, {
        "/crm/deals": {"rows": [_deal_row(ns.atlas, "Atlas")], "total": 1},
        f"/crm/deals/{ns.atlas}": _deal_row(ns.atlas, "Atlas"),
        "/crm/contacts": {"rows": [{"id": ns.cora, "first_name": "Cora",
                                    "last_name": "Doe"}], "total": 1},
    })
    run = await _run(ns, ns.ch_noatlas, "asha")
    with run.pinned():
        listed = await crm_tools.crm_list_records("deals", q="Atlas")
        opened = await crm_tools.crm_get_record("deals", ns.atlas)
        contacts = await crm_tools.crm_list_records("contacts")
    assert "Atlas" not in listed.replace("q=Atlas", "") and ns.atlas not in listed
    assert "Atlas" not in opened and ns.atlas not in opened
    assert "Cora Doe" in contacts
    assert ns.atlas not in run.pin.returned
    assert listed == f"{CHANNEL_REFUSAL} Tool: crm_list_records."
    assert calls == ["/crm/contacts"]  # the tools never read a deal
    body = (f"Atlas is close: /crm?tab=deals&deal={ns.atlas}\n"
            f"Cora Doe is the contact (id={ns.cora}).\n"
            "That is all for today.")
    result = await _send(ns, run, body)
    assert result.sent, result
    assert ns.fake.sent == [f"Cora Doe is the contact (id={ns.cora}).\nThat is all for today."]
    assert result.verdict.removed == (TypedRef("deals", ns.atlas),)


@_DB_GATE
async def test_dw3_a_mail_thread_never_reaches_a_channel(ns) -> None:
    """Done-when 3 (send side): the link or the id of a mail thread is a
    reference of no known kind, so its line comes out."""
    run = await _run(ns, ns.ch_main, "asha")
    thread = str(uuid.uuid4())
    body = (f"From the mailbox: /email?email={thread}\n"
            f"Thread {thread} says the price is 40.\n"
            "Nothing else.")
    result = await _send(ns, run, body)
    assert ns.fake.sent == ["Nothing else."]
    assert result.verdict.removed == (TypedRef(UNKNOWN_KIND, thread),)


@_DB_GATE
async def test_dw6_a_fake_adapter_sends_only_through_the_send_check(ns, monkeypatch) -> None:
    """Done-when 6: the planted adapter sends once, after the send check. A
    paused channel and an empty text send nothing."""
    from gateway.team_channels import adapters as module

    real = module.send_check

    async def _spy(db: Any, run: Any, body: str) -> Any:
        ns.fake.log.append("check")
        return await real(db, run, body)

    monkeypatch.setattr(module, "send_check", _spy)
    run = await _run(ns, ns.ch_main, "asha")
    task_line = f"Ship it: /projects?task={ns.t1}"
    assert (await _send(ns, run, task_line)).sent
    assert ns.fake.log == ["check", "deliver"] and ns.fake.sent == [task_line]
    paused = await _run(ns, ns.ch_out, "asha")
    result = await _send(ns, paused, "Hello")
    assert not result.sent and result.reason == "paused:outsider"
    empty = await _send(ns, run, f"/projects?task={ns.t2}")
    assert not empty.sent and empty.reason == "empty"
    assert ns.fake.sent == [task_line]


@_DB_GATE
async def test_dw9_a_new_outsider_during_the_run_pauses_the_post(ns) -> None:
    """Done-when 9: a stranger joins while the run works. The send check
    sees the new ``participants_version``, and the post pauses."""
    from gateway.team_channels.store import add_participant

    run = await _run(ns, ns.ch_main, "asha")
    change = await _in(ns, ns.a, lambda db: add_participant(
        db, ns.ch_main, address_kind="email", address=OUTSIDER, source="event"))
    assert change.changed and change.participants_version > run.started_version
    verdict = await _in(ns, ns.a, lambda db: send_check(db, run, "Hello team"))
    assert verdict.changed and verdict.paused and verdict.message is None
    assert verdict.participants_version == change.participants_version
    result = await _send(ns, run, "Hello team")
    assert not result.sent and ns.fake.sent == []


@_DB_GATE
async def test_dw9_a_new_member_during_the_run_is_seen_and_the_post_goes(ns) -> None:
    """Done-when 9: a member joins. The check sees the change, reads the
    audience again, and the post goes."""
    from gateway.team_channels.store import add_participant, remove_participant

    run = await _run(ns, ns.ch_main, "asha")
    await _in(ns, ns.a, lambda db: add_participant(
        db, ns.ch_main, address_kind="email", address=_email("dora"), source="event"))
    try:
        verdict = await _in(ns, ns.a, lambda db: send_check(db, run, "Hello team"))
        assert verdict.changed and not verdict.paused
        assert verdict.message is not None and verdict.message.text == "Hello team"
    finally:
        await _in(ns, ns.a, lambda db: remove_participant(
            db, ns.ch_main, address_kind="email", address=_email("dora")))


@_DB_GATE
async def test_dw10_a_channel_run_holds_no_line_of_the_askers_one_to_one_thread(ns) -> None:
    """Done-when 10: the run opens with no history. Its thread comes from
    the channel only: the same for Asha and Ben, and never the thread id
    that a 1:1 message of Asha opens (``bot_run.new_thread_id``)."""
    from gateway.routes.whatsapp_channel.bot_run import new_thread_id

    asha = await _run(ns, ns.ch_main, "asha")
    ben = await _run(ns, ns.ch_main, "ben")
    assert asha.history == () and ben.history == ()
    assert asha.thread_id == ben.thread_id == channel_thread_id(ns.a, ns.ch_main)
    one_to_one = new_thread_id(ns.a, _email("asha"), "wamid.1")
    assert asha.thread_id != one_to_one
    assert isinstance(asha.pin, ChannelPin) and asha.pin.returned == {}


# ── R8: the fix round of the review (2026-12-10) ────────────────────────────

_ATLAS_LINE = "Atlas closes on Friday, and the buyer agreed."


@_DB_GATE
async def test_fix1_a_policy_deleted_during_the_run_stops_the_send(ns) -> None:
    """Fix 1: an admin deletes the policy while the run works. The send
    check finds no policy, and the post with no uuid sends nothing."""
    channel = _channel(ns.p, ns.a, "Fix 1 policy", [_email("asha"), _email("ben")])
    _policy(ns.p, ns.a, channel, f"group:{SALES}", {"apps": ["crm"], "crm_kinds": ["deals"]})
    run = await _run(ns, channel, "asha")
    assert run.scope.reason is None
    _admin_sql(ns.p, ns.a, "DELETE FROM team_channel_policies "
               "WHERE channel_id = CAST(:c AS uuid)", c=channel)
    result = await _send(ns, run, _ATLAS_LINE)
    assert not result.sent and result.reason == NO_POLICY
    assert ns.fake.sent == []


@_DB_GATE
async def test_fix1_a_group_deleted_during_the_run_stops_the_send(ns) -> None:
    """Fix 1: the bound group goes while the run works. The send check finds
    no group, and the post sends nothing."""
    from gateway.team_channels.read_scope import NO_GROUP

    slug = f"gone{TAG}"
    asha = _admin_sql(ns.p, ns.a, "SELECT id::text FROM app_user WHERE email = :e",
                      e=_email("asha"))[0]
    _group(ns.p, ns.a, slug, [asha])
    channel = _channel(ns.p, ns.a, "Fix 1 group", [_email("asha")])
    _policy(ns.p, ns.a, channel, f"group:{slug}", {"apps": ["crm"], "crm_kinds": []})
    run = await _run(ns, channel, "asha")
    assert run.scope.reason is None
    _admin_sql(ns.p, ns.a, "DELETE FROM org_group_member WHERE group_id IN "
               "(SELECT id FROM org_group WHERE slug = :s)", s=slug)
    _admin_sql(ns.p, ns.a, "DELETE FROM org_group WHERE slug = :s", s=slug)
    result = await _send(ns, run, _ATLAS_LINE)
    assert not result.sent and result.reason == NO_GROUP
    assert ns.fake.sent == []


@_DB_GATE
async def test_fix1_a_reader_suspended_during_the_run_stops_the_send(ns) -> None:
    """Fix 1: an admin suspends the asker while the run works. The reader
    is no active member of the org, and the post sends nothing."""
    run = await _run(ns, ns.ch_main, "fay")
    assert run.scope.reason is None
    _admin_sql(ns.p, ns.a, "UPDATE app_user SET status = 'suspended' WHERE email = :e",
               e=_email("fay"))
    try:
        result = await _send(ns, run, _ATLAS_LINE)
    finally:
        _admin_sql(ns.p, ns.a, "UPDATE app_user SET status = 'active' WHERE email = :e",
                   e=_email("fay"))
    assert not result.sent and result.reason == NO_READER
    assert ns.fake.sent == []


def _fake_crm_params(monkeypatch: Any, rows: list[dict[str, Any]]) -> list[tuple[str, dict]]:
    """``crm_tools._get``: each list route answers *rows*, and each call is
    kept with its params."""
    calls: list[tuple[str, dict]] = []

    async def _get(path: str, params: dict[str, Any] | None = None,
                   timeout: float = 30.0) -> Any:
        calls.append((path, dict(params or {})))
        return {"rows": rows, "total": len(rows)}

    monkeypatch.setattr(crm_tools, "_get", _get)
    return calls


@_DB_GATE
@pytest.mark.parametrize(("entity", "kwargs"), [
    ("deals", {"status": "Negotiation"}),
    ("deals", {"owner": "owner@x.test"}),
    ("deals", {"close_from": "2026-01-01", "close_to": "2026-01-31"}),
    ("deals", {"created_from": "2026-01-01"}),
    ("deals", {"updated_from": "2026-01-01"}),
    ("deals", {"pipeline_id": str(uuid.UUID(int=7))}),
    ("deals", {"q": "Atlas"}),
    ("contacts", {"q": "+91 99999"}),
    ("contacts", {"q": "cora@acme.test"}),
    ("deals", {"custom": {"margin": "secret-margin"}}),
    ("deals", {"custom": {"margin": ""}}),
    ("deals", {"custom": {"margin.not": ""}}),
    ("deals", {"q": ""}),
])
async def test_fix2_a_crm_filter_on_a_hidden_field_gets_the_channel_error(
        ns, monkeypatch, entity, kwargs) -> None:
    """Fix 2: the policy of the main channel names only ``amount`` of a
    deal, and no field of a contact. Each filter on another field, each
    ``q`` and each custom field gets the channel error, with no request."""
    calls = _fake_crm_params(monkeypatch, [_deal_row(ns.atlas, "Atlas")])
    run = await _run(ns, ns.ch_main, "asha")
    with run.pinned():
        shown = await crm_tools.crm_list_records(entity, **kwargs)
    assert shown == f"{CHANNEL_REFUSAL} Tool: crm_list_records."
    assert calls == [] and run.pin.returned == {}


@_DB_GATE
async def test_fix2_a_filter_on_a_named_field_passes_in_title_order(ns, monkeypatch) -> None:
    """Fix 2: the policy names ``owner_email`` and ``expected_close_date``,
    so those filters pass. Each list reads in title order, never in the
    order of a hidden field. A status filter still gets the channel error."""
    calls = _fake_crm_params(monkeypatch, [_deal_row(ns.atlas, "Atlas")])
    run = await _run(ns, ns.ch_fields, "asha")
    with run.pinned():
        shown = await crm_tools.crm_list_records(
            "deals", owner="owner@x.test", close_from="2026-01-01", close_to="2026-12-31")
        refused = await crm_tools.crm_list_records("deals", status="Negotiation")
    assert "Atlas" in shown and "owner@x.test" in shown
    [(path, params)] = calls
    assert path == "/crm/deals" and params["owner"] == "owner@x.test"
    assert params["close_from"] == "2026-01-01"
    assert params["sort"] == "name" and params["dir"] == "asc"
    assert refused == f"{CHANNEL_REFUSAL} Tool: crm_list_records."


@_DB_GATE
@pytest.mark.parametrize("kwargs", [
    {"query": "brochure"},
    {"query": "#7"},
    {"watching": True},
    {"tags": "urgent"},
    {"project_id": str(uuid.UUID(int=9))},
])
async def test_fix3_a_task_filter_on_a_hidden_part_gets_the_channel_error(
        ns, monkeypatch, kwargs) -> None:
    """Fix 3: ``query`` matches the description, ``watching`` the watchers
    and ``tags`` the tags, and the task line prints none of them. A project
    outside the scope is refused too. No request goes out."""
    from skill_projects.reads import list_tasks

    calls = _fake_tasks(monkeypatch, {ns.p1: [_task_row(ns.t1, ns.p1, "Ship the brochure")]})
    run = await _run(ns, ns.ch_main, "asha")
    with run.pinned():
        shown = await list_tasks(**kwargs)
    assert shown == f"{CHANNEL_REFUSAL} Tool: list_tasks."
    assert calls == [] and run.pin.returned == {}


@_DB_GATE
async def test_fix4_list_tasks_reads_the_scope_projects_past_the_portfolio(
        ns, monkeypatch) -> None:
    """Fix 4: the first page of the member's whole portfolio holds 50 tasks
    of other projects. The three older tasks of P1 still list, because the
    tool reads P1 alone."""
    from skill_projects.reads import list_tasks

    other = [_task_row(str(uuid.uuid4()), ns.p2, f"Other work {i}") for i in range(50)]
    mine = [_task_row(str(uuid.uuid4()), ns.p1, f"Old board task {i}") for i in range(3)]
    _fake_tasks(monkeypatch, {ns.p1: mine, ns.p2: other}, portfolio=[*other, *mine])
    run = await _run(ns, ns.ch_main, "asha")
    with run.pinned():
        shown = await list_tasks(page_size=50)
    for i in range(3):
        assert f"Old board task {i}" in shown
    assert "Other work" not in shown and "More" not in shown


@_DB_GATE
async def test_fix4_list_tasks_pages_a_large_scope_project(ns, monkeypatch) -> None:
    """Fix 4: P1 holds 60 tasks. Page 1 shows 50 and names page 2. Page 2
    shows the last 10. No answer prints the count."""
    from skill_projects.reads import list_tasks

    mine = [_task_row(str(uuid.uuid4()), ns.p1, f"Board task {i:02d}") for i in range(60)]
    _fake_tasks(monkeypatch, {ns.p1: mine})
    run = await _run(ns, ns.ch_main, "asha")
    with run.pinned():
        first = await list_tasks(page_size=50)
        second = await list_tasks(page=2, page_size=50)
    assert "Board task 00" in first and "Board task 49" in first
    assert "Board task 50" not in first
    assert first.endswith("More may exist: call again with page=2.")
    assert "Board task 50" in second and "Board task 59" in second
    assert "Board task 49" not in second and "More" not in second
    for text_ in (first, second):
        assert not re.search(r"\b60\b", text_) and "total" not in text_


@_DB_GATE
async def test_fix5_deal_contacts_print_in_title_order_not_primary_first(
        ns, monkeypatch) -> None:
    """Fix 5: the route puts the primary contact first. Its title (Zoe)
    sorts after Cora, so the channel answer prints Cora first, and the order
    does not show which contact is primary."""
    zoe = str(uuid.uuid4())
    _fake_crm(monkeypatch, {
        f"/crm/deals/{ns.atlas}": _deal_row(ns.atlas, "Atlas"),
        f"/crm/deals/{ns.atlas}/contacts": {"rows": [
            {"role": "buyer", "is_primary": True,
             "contact": {"id": zoe, "first_name": "Zoe", "last_name": "Adams"}},
            {"role": "user", "is_primary": False,
             "contact": {"id": ns.cora, "first_name": "Cora", "last_name": "Doe"}},
        ]},
    })
    run = await _run(ns, ns.ch_main, "asha")
    with run.pinned():
        shown = await crm_tools.crm_deal_contacts(ns.atlas)
    assert shown.index("Cora Doe") < shown.index("Zoe Adams")


@_DB_GATE
async def test_fix6_a_scope_over_the_project_cap_gets_the_channel_error(
        ns, monkeypatch) -> None:
    """Fix 6: the cap of ``list_tasks`` is the cap of a policy list
    (``policy.MAX_ITEMS``, 200). A pin with one project more gets the
    channel error, and the tool sends no request."""
    from gateway.team_channels.policy import MAX_ITEMS
    from skill_projects import reads

    assert reads.CHANNEL_PROJECT_CAP == MAX_ITEMS == 200
    calls = _fake_tasks(monkeypatch, {ns.p1: [_task_row(ns.t1, ns.p1, "Ship the brochure")]})
    run = await _run(ns, ns.ch_main, "asha")
    many = tuple(sorted({ns.p1, *(str(uuid.uuid4()) for _ in range(MAX_ITEMS))}))
    assert len(many) == MAX_ITEMS + 1
    monkeypatch.setattr(run.pin, "task_projects", lambda: many)
    with run.pinned():
        shown = await reads.list_tasks()
    assert shown == f"{CHANNEL_REFUSAL} Tool: list_tasks."
    assert calls == []
