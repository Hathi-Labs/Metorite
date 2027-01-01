"""The structure of Team chats: one writer for each table, and each door that
changes the status of a member (TC-2a, task 6036).

Spec: ``project-docs/specs/team_chats.md`` §3 and §4. Hermetic: it reads the
source and runs no SQL.

These tests list the Python files of the platform, so any change of a Python
file selects them. That is why they are not in the R8 file
``test_team_chats_r8.py``: a scan there makes each change run a slow database
suite (``test_affected_tests.py`` holds the cap, CIV-3d).
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_PACKAGE = _ROOT / "apps" / "services" / "gateway" / "gateway" / "team_channels"


def _sources() -> Iterator[tuple[Path, str]]:
    for base in ("apps", "packages"):
        for path in sorted((_ROOT / base).rglob("*.py")):
            yield path, path.read_text(encoding="utf-8-sig", errors="replace")


@pytest.mark.parametrize(("table", "writer"), [
    ("team_channels", "store.py"), ("team_channel_readers", "store.py"),
    ("team_channel_messages", "ingest.py"), ("team_channel_imports", "ingest.py"),
    ("team_channel_insights", "insights.py"), ("team_channel_insight_marks", "my_day.py"),
    ("team_channel_forgotten_senders", "chat_admin.py"),
    # TC-WA-1 (task 4485, §7.12.1): the device, the links and the holes.
    ("team_chat_wa_devices", "wa_link.py"), ("team_chat_wa_links", "wa_link.py"),
    ("team_channel_gaps", "ingest.py"),
    # FILES-1a (task 6748, §7.15): a trigger writes `team_channel_file_drops`.
    ("team_channel_files", "files.py"),
    # FO-71b (task 6168): who tagged Mira.
    ("team_channel_tags", "tags.py"), ("team_channel_answers", "answers.py"),
    # FO-77 (task 5110): the people of a linked group.
    ("team_channel_participants", "store.py"), ("team_chat_member_matches", "people.py")])
def test_each_table_has_one_writer(table: str, writer: str) -> None:
    """One module adds a row. A second one is a second seam."""
    pattern = re.compile(rf"INSERT\s+INTO\s+{table}\b", re.I)
    assert {p for p, src in _sources() if pattern.search(src)} == {_PACKAGE / writer}


def test_one_module_changes_a_mark() -> None:
    """TC-6 (§6.3). A mark of one member must never move by another door."""
    pattern = re.compile(r"(INSERT\s+INTO|UPDATE)\s+team_channel_insight_marks\b", re.I)
    assert {p for p, src in _sources() if pattern.search(src)} == {_PACKAGE / "my_day.py"}


def _imports(path: Path) -> set[str]:
    out: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
        if isinstance(node, ast.ImportFrom):
            out |= {f"{node.module}.{a.name}" for a in node.names} | {str(node.module)}
        elif isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
    return out


def test_each_join_of_the_payer_names_the_org_of_the_group() -> None:
    """TC-9a (§7.13.1 item 4, R5). ``linked_by`` names a member by id, and its
    foreign key holds no org. So each join of the payer names the org of the
    group, beside RLS. The R8 test cannot see a missing predicate, because RLS
    on ``app_user`` hides the member of another org there."""
    from gateway.team_channels import payer
    from gateway.team_channels.store import _BOUND_ORG

    sql = " ".join(payer.GROUP.split())
    for alias in ("i", "p", "l", "lu", "r"):
        assert f"{alias}.organization_id = c.organization_id" in sql, alias
    assert "a.organization_id = r.organization_id" in sql
    assert "u.organization_id = p.organization_id" in sql
    assert f"c.organization_id = {_BOUND_ORG}" in sql


#: The modules that read an insight. A second reader is a second place where a
#: person whom no admin named can see one.
_READS = ("insights", "insight_batch", "my_day")


def test_no_module_of_the_shell_the_reach_or_the_brief_reads_an_insight() -> None:
    """D-TCH-10 (§7.8 item 7). A card of the feed also reaches WhatsApp, the
    stored brief, a second model and a copy in Redis."""
    gateway = _PACKAGE.parent
    files = [f for tree in ("routes/shell", "reach", "brief")
             for f in sorted((gateway / tree).rglob("*.py"))]
    files += [gateway / "routes" / f"{name}.py" for name in ("brief_today", "chat_brief")]
    assert len(files) > 20, "the scan finds the modules"
    for path in files:
        named = {n for n in _imports(path) if "team_channels" in n or "team_chats" in n}
        assert not {n for n in named if n.rsplit(".", 1)[-1] in _READS}, path
        # And no SQL of their own on the two tables.
        assert "team_channel_insight" not in path.read_text(encoding="utf-8-sig"), path
    # The one door for the morning push (TC-9d, D-TCH-13) gives integers only.
    counts = next(n for n in ast.parse(
        (_PACKAGE / "day_counts.py").read_text(encoding="utf-8")).body
        if isinstance(n, ast.ClassDef) and n.name == "Counts")
    assert [ast.unparse(f.annotation) for f in counts.body
            if isinstance(f, ast.AnnAssign)] == ["int", "int", "int"]
    push = {n for n in _imports(gateway / "reach" / "groups_push.py") if "team_channels" in n}
    assert {n.split(".")[2] for n in push if n.count(".") > 1} == {"day_counts", "flags"}
    assert {p.name for p, src in _sources() if "day_counts" in src} == {
        "groups_push.py", "my_day.py"}
    # And of the whole platform, two routes and the job read one.
    users = {p for p, src in _sources() if p.parent != _PACKAGE and "team_channels" in src and any(
        n in ("gateway.team_channels.insights", "gateway.team_channels.my_day")
        for n in _imports(p))}
    assert users == {gateway / "routes" / "team_chats" / "reads.py",
                     gateway / "routes" / "team_chats" / "my_day.py",
                     gateway / "team_chat_insights_job.py"}


#: A name that leads to the text, the items, the files or the day of a group: the
#: tables, the modules that read them, the chat tools and the routes.
_GROUP_DATA = re.compile(
    r"team_channel_(?:messages|insights?|files)\b"
    r"|team_channels(?:\.|\s+import\s+\(?[\w\s,]*?\b)(?:chat_messages|insights|my_day|files)\b"
    r"|routes\.team_chats(?:\.|\s+import\s+\(?[\w\s,]*?\b)(?:reads|my_day|file_reads"
    r"|group_files)\b"
    r"|team_chats_day\b|team_chat_(?:tools|rows)\b|/team-chats\b")

#: Every module that may name them, beside the package and the routes of Team
#: chats. None of them writes memory, the graph, Knowledge or a profile. Add a
#: module here only when that stays true for it (D251).
_MAY_NAME_GROUP_DATA = {
    # The chat tools, and the lists that name a tool, a route or a page.
    "apps/agents/agent-org-admin/agents.py",
    "apps/services/orchestrator/orchestrator/agents.py",
    "apps/services/orchestrator/orchestrator/executor.py",
    "apps/services/orchestrator/orchestrator/in_app_path.py",
    *(f"packages/acb_skills/acb_skills/{name}.py" for name in (
        "chat_parity", "company_search_tools", "skill_families", "subagent_contract",
        "team_chat_rows", "team_chat_tools", "tool_packs", "whatsapp_answer_tools",
        "whatsapp_group_tools")),
    *(f"apps/services/gateway/gateway/{name}.py" for name in (
        "main", "reach/push_message", "routes/shell/intent", "team_chat_insights_job",
        "team_chat_words")),
    # The purge of an org deletes its files.
    "apps/services/gateway/gateway/routes/operator.py",
    # The settings and the flags.
    "packages/acb_auth/acb_auth/secret_check.py",
    "packages/acb_common/acb_common/flag_registry.py",
    "packages/acb_common/acb_common/settings.py",
}


def test_no_writer_of_memory_knowledge_or_a_profile_reads_a_group() -> None:
    """D251 and done-when 7 of CH-TEAM-4 (FO-75, task 5108). A summary of a
    group stays in the chat of the member. The list is closed: a new module
    that names the data of a group fails here, and so does each writer."""
    routes = _PACKAGE.parent / "routes" / "team_chats"
    found = {p.relative_to(_ROOT).as_posix() for p, src in _sources()
             if _PACKAGE not in p.parents and routes not in p.parents
             and _GROUP_DATA.search(src)}
    assert found == _MAY_NAME_GROUP_DATA
    # Each writer that we know is a real file, and it is not on the list.
    for name in ("packages/acb_skills/acb_skills/knowledge_tools.py",
                 "packages/acb_skills/acb_skills/memory_tools.py",
                 "packages/acb_skills/acb_skills/profile_tools.py",
                 "packages/acb_memory/acb_memory/mem0_client.py",
                 "packages/acb_memory/acb_memory/graphiti_client.py",
                 "apps/services/gateway/gateway/person_skills.py",
                 "apps/services/gateway/gateway/routes/memory.py",
                 "apps/services/gateway/gateway/routes/knowledge/pages.py",
                 "apps/services/gateway/gateway/routes/people/profile.py"):
        assert (_ROOT / name).is_file() and name not in found, name


@pytest.mark.parametrize("line", [
    "SELECT body FROM team_channel_messages", "from gateway.team_channels import insights",
    "from gateway.team_channels import (\n    flags,\n    chat_messages,\n)",
    "import gateway.team_channels.my_day",
    "SELECT content FROM team_channel_files", "from gateway.team_channels import files, flags",
    "from gateway.routes.team_chats import file_reads",
    "from gateway.routes.team_chats.group_files import purge_objects",
    "from gateway.routes.team_chats.reads import read_team_chat",
    "from gateway.routes.team_chats import reads", 'client.get("/team-chats/day")',
    "from acb_skills.team_chat_tools import team_chats_day"])
def test_the_pattern_finds_each_way_to_a_group(line: str) -> None:
    assert _GROUP_DATA.search(line)
    assert not _GROUP_DATA.search("from gateway.team_channels.flags import team_chats_allowed")


def test_no_kind_of_the_feed_is_a_team_chat() -> None:
    from gateway.routes.shell import feed_rank

    assert len(feed_rank.BASE) > 10
    assert not [k for k in feed_rank.BASE if "team" in str(k).lower() and "chat" in str(k).lower()]


def test_only_the_job_imports_the_read_of_the_job() -> None:
    """TC-5a (§6.2). ``insight_batch`` reads a group with no member, so a route
    that imports it shows a group to a person whom no admin named. The prompt
    takes its ``Batch`` type."""
    users = set()
    for path, src in _sources():
        if "insight_batch" not in src or path.name == "insight_batch.py":
            continue
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.ImportFrom):
                names = {f"{node.module}.{a.name}" for a in node.names} | {str(node.module)}
            elif isinstance(node, ast.Import):
                names = {a.name for a in node.names}
            else:
                continue
            if any(n.endswith("team_channels.insight_batch") for n in names):
                users.add(path)
    assert users == {_PACKAGE.parent / "team_chat_insights_job.py", _PACKAGE / "insight_prompt.py"}
    # The prompt runs nothing of it.
    prompt = (_PACKAGE / "insight_prompt.py").read_text(encoding="utf-8")
    assert "from gateway.team_channels.insight_batch import Batch\n" in prompt


def test_only_the_chat_tool_looks_in_the_groups() -> None:
    """TC-7 (§7.9, item 6). The search route, the MCP door and the palette read
    no name of the look in the groups."""
    from acb_skills import company_search_tools as cs
    from agent_edge import tools as edge
    from gateway.retrieval import sources
    from gateway.routes.shell import search

    assert "team_chat_rows" in Path(cs.__file__).read_text("utf-8")
    read = [Path(edge.__file__), *Path(sources.__file__).parent.glob("*.py"),
            *Path(search.__file__).parent.glob("*.py")]
    assert len(read) > 10, "non-vacuity"
    for path in read:
        text = path.read_text("utf-8")
        assert "team_chat_rows" not in text, path
        # The command bar may open the page of the groups, so it may hold the link.
        assert path.name == "intent.py" or "team-chats" not in text, path


#: A status write that can leave a member not active. ``'active'`` is the one
#: value that cannot. The column may stand anywhere in the SET list.
_STATUS_WRITE = re.compile(
    r"UPDATE\s+(?:public\.)?app_user\b(?:(?!\bWHERE\b).)*?"
    r"(?:\bSET\b|,)\s*status\s*=(?!\s*'active')", re.I | re.S)


@pytest.mark.parametrize(("sql", "found"), [
    ("UPDATE app_user SET status = 'suspended' WHERE id = :u", True),
    ("UPDATE app_user SET updated_at = now(), status = 'suspended'", True),
    ("UPDATE app_user SET a = 1, b = 2,\n  status = :status, c = 3 WHERE id = :u", True),
    ("update public.app_user as u set role = 'x' , status=:s where u.id = :u", True),
    ("UPDATE app_user SET updated_at = now(), status = 'active' WHERE id = :u", False),
    ("UPDATE app_user SET updated_at = now() WHERE status = 'suspended'", False),
    ("UPDATE app_user SET a = 1 WHERE x IN (1, 2) AND status = 'removed'", False),
    ("UPDATE app_user SET joined_at = CASE WHEN :status = 'x' THEN now() END", False),
    ("UPDATE app_user_old SET status = 'removed'", False),
])
def test_the_pattern_finds_a_status_write_anywhere_in_the_set_list(
        sql: str, found: bool) -> None:
    assert bool(_STATUS_WRITE.search(sql)) is found


def _strings(node: ast.AST) -> Iterator[tuple[int, int, str]]:
    """``(id, line, text)`` of each string of *node*. The parts of one f-string
    are one text."""
    parts = {id(v) for n in ast.walk(node) if isinstance(n, ast.JoinedStr) for v in n.values}
    for n in ast.walk(node):
        if isinstance(n, ast.JoinedStr):
            yield id(n), n.lineno, "".join(
                str(v.value) if isinstance(v, ast.Constant) else "{}" for v in n.values)
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in parts:
            yield id(n), n.lineno, n.value


def test_each_change_of_a_member_status_ends_the_naming() -> None:
    """D271. Each function that can take a member out of ``active`` calls
    ``members.drop_team_chat_reads`` after the write, in its transaction.
    A third door fails here. The two upserts (``_PROVISION_MEMBER_SQL`` and
    the owner bootstrap) never take a member out of ``active``."""
    doors: dict[str, tuple[int, ast.AST]] = {}
    loose: list[str] = []
    for path, src in _sources():
        if "app_user" not in src:
            continue
        tree = ast.parse(src)
        held: set[int] = set()
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for key, line, value in _strings(fn):
                if _STATUS_WRITE.search(value):
                    held.add(key)
                    doors[f"{path.name}::{fn.name}"] = (line, fn)
        loose += [f"{path.name}:{line}" for key, line, value in _strings(tree)
                  if key not in held and _STATUS_WRITE.search(value)]
    assert not loose, f"a status write outside a function hides its caller: {loose}"
    assert set(doors) == {"members.py::update_member", "members.py::remove_member_rows"}
    for name, (line, fn) in doors.items():
        drops = [n.lineno for n in ast.walk(fn) if isinstance(n, ast.Call)
                 and getattr(n.func, "id", "") == "drop_team_chat_reads"]
        assert drops and drops[0] > line, f"{name} drops no naming after its status write"
