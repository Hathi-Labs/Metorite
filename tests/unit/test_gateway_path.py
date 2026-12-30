"""The path of a gateway call of a chat tool (``acb_common.gateway_path``).

Each client passes its route through ``gateway_path``, and the tasks, WhatsApp
and email tools pass each id of a route through ``path_id``.
"""
from __future__ import annotations

import ast
import contextlib
import importlib
import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType

import httpx
import pytest
from acb_common.gateway_path import gateway_path, path_id
from acb_common.tool_refusals import GatewayRefusal

ROOT = Path(__file__).resolve().parents[2]
SHARED = ROOT / "packages/acb_skills/acb_skills"
TASKS = ROOT / "apps/skills/skill-my-tasks/skill_my_tasks/core.py"
WHATSAPP = ROOT / "apps/agents/agent-whatsapp-assistant/agents.py"
EMAIL = ROOT / "apps/agents/agent-email-assistant/agents.py"
CLIENTS = [
    TASKS, WHATSAPP, EMAIL,
    ROOT / "apps/agents/agent-crm/agents.py",
    ROOT / "apps/skills/skill-projects/skill_projects/client.py",
    *sorted(SHARED.glob("*.py")),
]
GOOD = "0f8fad5b-d9cb-469f-a165-70867728950e"

#: Values that are not an id.
BAD_IDS = [
    "", " ", ".", "..", "../x", "../../x#", "a/b", "a/../b", "/x", "a?b=1", "a#",
    "%2e%2e", "%2E%2E/x", ".%2e", "%252e%252e", "a%2fb", "a%252fb", "..\\x", "a\\b", "a%5cb",
    "a\nb", "a\x00b", "a\x7f", "a\u0085b", "a b", "a;b", "\uff0e\uff0e", "a\uff0fb", "a\u2215b",
    "\u2025", "a\u200bb", "x" * 201,
]


@pytest.mark.parametrize("bad", BAD_IDS)
def test_path_id_refuses_what_is_not_an_id(bad: str) -> None:
    with pytest.raises(GatewayRefusal) as caught:
        path_id(bad)
    assert caught.value.status is None


@pytest.mark.parametrize("good", [
    GOOD, 7, "f1a2b3c4d5e6", "919845012345@s.whatsapp.net", "120363-1599@g.us", "_a",
    "key:Invoices:amount", "AAMkAGI2=", "a+b@example.com",
])
def test_path_id_keeps_an_id(good: object) -> None:
    assert path_id(good) == str(good)
    assert path_id(f" {good} ") == str(good)


@pytest.mark.parametrize("path", [
    "/tasks/items/../../x", "/tasks/items/..", "/tasks/./x", "/tasks//x", "/tasks/x//", "tasks/x",
    "",
    "//example.com/x", "/tasks/x#", "/tasks/x?a=1#b", "/tasks/%2e%2e/x", "/tasks/.%2E/x",
    "/tasks/%252e%252e/x", "/tasks/a\\b", "/tasks/a\nb", "/tasks/a?b=\r\nX: 1", "http://example.com/x",
])
def test_gateway_path_refuses_another_route(path: str) -> None:
    with pytest.raises(GatewayRefusal):
        gateway_path(path)


@pytest.mark.parametrize("path", [
    "/tasks/items", f"/tasks/items/{GOOD}/clarify", "/a/b?x=1&y=../z", "/a/b.c/v1.2", "/people/",
    "/people/?q=a",
    "/chat/sessions/room%3Aa%2Fb/pin", "/crm/modules/Invoices/records",
])
def test_gateway_path_keeps_a_route(path: str) -> None:
    assert gateway_path(path) == path


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Each request that leaves a tool. The list must stay empty."""
    out: list[str] = []

    async def handle(_self: object, request: httpx.Request) -> httpx.Response:
        out.append(f"{request.method} {request.url}")
        return httpx.Response(200, json={}, request=request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", handle)
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "test-token")
    from acb_skills import memory_tools

    token = memory_tools._memory_user_id.set("member@example.com")
    yield out
    memory_tools._memory_user_id.reset(token)


TOOLS = [
    (TASKS, "my_tasks_enrich"), (TASKS, "my_tasks_clarify"), (TASKS, "my_tasks_suggest_title"),
    (TASKS, "my_tasks_complete"), (TASKS, "my_tasks_detail"), (TASKS, "my_tasks_archive"),
    (TASKS, "my_tasks_unschedule"), (TASKS, "my_tasks_set_stage", "Done"),
    (TASKS, "my_tasks_move", "someday"), (TASKS, "my_tasks_add_subtasks", "One step"),
    (TASKS, "my_tasks_update", "New title"), (TASKS, "my_tasks_organize", "next"),
    (TASKS, "my_tasks_delegate", "Bob", "bob@example.com"),
    (WHATSAPP, "read_whatsapp_chat"), (WHATSAPP, "whatsapp_chat_context"),
    (WHATSAPP, "summarize_whatsapp_group"), (WHATSAPP, "transcribe_whatsapp_voice_note"),
    (WHATSAPP, "draft_whatsapp_reply"), (WHATSAPP, "draft_waiting_on_nudge"),
    (EMAIL, "read_email"),
]


@pytest.fixture(scope="module")
def modules() -> dict[Path, ModuleType]:
    return {p: _load(f"gateway_path_{i}", p) for i, p in enumerate((TASKS, WHATSAPP, EMAIL))}


@pytest.mark.parametrize("case", TOOLS, ids=[c[1] for c in TOOLS])
@pytest.mark.parametrize("bad", ["../../x#", "a/b", "a?b=1", "..", "%2e%2e/x", "a\\b"])
async def test_no_request_leaves_for_a_bad_id(
    modules: dict[Path, ModuleType], sent: list[str], case: tuple, bad: str,
) -> None:
    path, tool, *rest = case
    with contextlib.suppress(GatewayRefusal):
        await getattr(modules[path], tool)(bad, *rest)
    assert sent == []


async def test_the_hand_over_reads_the_same_ids_as_its_write(
    modules: dict[Path, ModuleType], sent: list[str],
) -> None:
    for project, item in (("a/b", GOOD), (GOOD, "a?b=1")):
        with pytest.raises(GatewayRefusal):
            await modules[TASKS]._join_gate(project, item, "bob@example.com")
    assert all(line.endswith(f"/projects/tasks/{GOOD}") for line in sent)


async def test_one_bad_id_stops_a_batch_before_its_card(
    modules: dict[Path, ModuleType], sent: list[str],
) -> None:
    with pytest.raises(GatewayRefusal):
        await modules[EMAIL].manage_inbox("move", [GOOD, "a/b"], folder="X")
    assert sent == []


@pytest.mark.parametrize(("chat", "calls"), [
    ("chat-1", 2), ("task-manager:" + GOOD, 2), ("a/b", 0), ("..", 0), ("a?b=1", 0),
])
async def test_the_file_note_names_one_chat(sent: list[str], chat: str, calls: int) -> None:
    # The package exports a function of the same name over the module.
    module = importlib.import_module("acb_skills.write_artifact")
    await module._notify(
        session_id=chat, workspace_root="/tmp/x", artifact={"path": "a.md"},
        gateway_url="http://gateway.test", gateway_token="t")
    assert len(sent) == calls


async def test_a_good_id_still_leaves(modules: dict[Path, ModuleType], sent: list[str]) -> None:
    await modules[TASKS].my_tasks_clarify(GOOD)
    assert len(sent) == 1 and sent[0].endswith(f"/tasks/items/{GOOD}/clarify")


def _name(path: Path) -> str:
    return path.parent.name + "/" + path.name


@pytest.mark.parametrize("path", CLIENTS, ids=_name)
def test_each_client_checks_its_path(path: Path) -> None:
    """A client that joins the gateway address and a path calls the check.
    Mutation: put ``{path}`` back in one client, and it is red."""
    code = path.read_text(encoding="utf-8")
    assert not re.search(r"gateway_url\(\)\}(\{\w+\})?\{path\}", code)
    if "base_url=_gateway_url()" in code:
        assert not re.search(r"client\.\w+\([^)]*?(?<![(\w])path\b(?!=)", code)
        assert "gateway_path(path)" in code


def _route_text(node: ast.expr, constants: dict[str, str]) -> str | None:
    """The fixed text of a part of an f-string: a literal, or a route constant."""
    if isinstance(node, ast.Constant):
        return str(node.value)
    if isinstance(node, ast.FormattedValue) and isinstance(node.value, ast.Name):
        return constants.get(node.value.id)
    return None


def _raw_values(code: str) -> list[str]:
    """Each value that a route of *code* takes with no check: in an f-string
    after a ``/``, also behind a route constant, or in ``CONSTANT.format``."""
    tree = ast.parse(code)
    constants = {
        t.id: n.value.value for n in tree.body if isinstance(n, ast.Assign)
        for t in n.targets
        if isinstance(t, ast.Name) and isinstance(n.value, ast.Constant)
        and isinstance(n.value.value, str) and n.value.value.startswith("/")
    }
    raw = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "format" and isinstance(node.func.value, ast.Name)
                and node.func.value.id in constants):
            raw += [ast.unparse(node) for v in [*node.args, *(k.value for k in node.keywords)]
                    if not ast.unparse(v).startswith("path_id(")]
        if not isinstance(node, ast.JoinedStr) or not node.values:
            continue
        done = _route_text(node.values[0], constants)
        if done is None or not re.match(r"/(email|whatsapp|tasks|projects|crm)\b", done):
            continue
        for value in node.values[1:]:
            text = _route_text(value, constants)
            if text is None and "?" not in done and isinstance(value, ast.FormattedValue):
                shown = ast.unparse(value.value)
                if (not shown.startswith(("path_id(", "_acct_hint("))
                        and not isinstance(value.value, ast.IfExp)):
                    raw.append(ast.unparse(node))
                text = "id"
            done += text or ""
    return raw


@pytest.mark.parametrize("path", [TASKS, WHATSAPP, EMAIL], ids=_name)
def test_each_id_in_a_path_is_checked(path: Path) -> None:
    """In these three files each value in a route is ``path_id(...)``. A choice
    between two fixed words is not a value, and ``_acct_hint`` is a query."""
    assert _raw_values(path.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("path", [WHATSAPP, EMAIL], ids=_name)
def test_a_mailbox_in_a_query_is_checked(path: Path) -> None:
    code = path.read_text(encoding="utf-8")
    assert "account_id={path_id(account_id)}" in code
    assert "account_id={account_id}" not in code


@pytest.mark.parametrize("line", [
    'f"/tasks/items/{x}"', 'f"{_T}/{x}/done"', '_L.format(id=x)', 'f"/tasks/a-{x}/b"',
])
def test_the_finder_sees_each_way_to_write_a_route(line: str) -> None:
    head = '_T = "/projects/tasks"\n_L = "/projects/tasks/{id}/lanes"\n'
    assert _raw_values(f"{head}y = {line}")
    good = line.replace("{x}", "{path_id(x)}").replace("=x", "=path_id(x)")
    assert not _raw_values(f"{head}y = {good}")
