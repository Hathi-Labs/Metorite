"""Each path that calls the AI Router is on a list, and it can carry a proof.

Spec: ``seat_plans.md`` §4 rule 9 and §11.1 (slice PLN-6a, Metorite task 1285).

A seat allowance will draw on a PROVEN member only. A path that names nobody,
or names a member with no proof, would let a member use AI outside the
allowance. So this file scans the source and finds each door to the Router:

* a call of a Console client of ``acb_auth.console_resolve``. It must pass
  ``member_proven``, by name or in the attribution that it splats;
* a client that dials the gateway's ``/v1`` with the box key. It must be
  ``attributed_openai``, which stamps the signed proof on each request;
* a provider dict of the Copilot SDK, which ``_copilot_session`` stamps;
* a direct call of a vendor library;
* a raw post to the chat or embeddings door, in Python or in the web app.

⚠️ **A new door that nobody listed fails.** Do not add a row to make this
green. Use a seam that stamps the member. A row in ``KNOWN_GAPS`` needs a task.

⚠️ **What this cannot see.** The seams take the member from the run context. A
background job that binds nobody still goes through the right seam, and its
usage row says ``member_proven = false``. Task 6802 reads that column.
"""
from __future__ import annotations

import ast
import re
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CONSOLE_CLIENT = "packages/acb_auth/acb_auth/console_resolve.py"
#: The Console IS the Router. Its calls to a vendor are the served call.
ROUTER = "apps/services/customer_console/"
WEB = "workbench/control_plane/src"

_GW = "apps/services/gateway/gateway"
_ORCH = "apps/services/orchestrator/orchestrator"

#: A path that names no member today, with the task that closes it.
KNOWN_GAPS: dict[tuple[str, str], int] = {
    (f"{WEB}/app/api/agent/chat/route.ts", "web"): 6800,
    (f"{WEB}/app/api/chat/suggestions/route.ts", "web"): 6800,
    (f"{WEB}/app/api/chat/sessions/[sessionId]/compact/route.ts", "web"): 6800,
    ("packages/acb_memory/acb_memory/mem0_client.py", "mem0 config"): 6801,
    ("packages/acb_memory/acb_memory/graphiti_client.py", "OpenAIEmbedderConfig"): 6801,
    (f"{_GW}/routes/tasks/capability.py", "aembedding"): 6801,
    # Speech to text outside the Router. It writes no usage row at all.
    ("packages/acb_stt/acb_stt/litellm_provider.py", "atranscription"): 517,
}

#: Each call of a Console AI client. The value is how many calls the file holds.
CONSOLE_CALLS: dict[tuple[str, str], int] = {
    (f"{_GW}/routes/v1_compat.py", "stream_completion_on_console"): 1,
    (f"{_GW}/routes/v1_compat.py", "chat_completion_on_console"): 1,
    (f"{_GW}/routes/chat_transcribe.py", "transcribe_on_console"): 1,
    (f"{_GW}/routes/team_chats/voice.py", "transcribe_on_console"): 1,
    (f"{_GW}/kb_index/embed.py", "embeddings_on_console"): 2,
    ("packages/acb_llm/acb_llm/routed.py", "stream_completion_on_console"): 1,
    ("packages/acb_llm/acb_llm/routed.py", "chat_completion_on_console"): 1,
    ("packages/acb_llm/acb_llm/routed.py", "images_on_console"): 1,
    ("packages/acb_llm/acb_llm/decide.py", "decide_on_console"): 1,
    ("packages/acb_skills/acb_skills/sandbox_meter.py", "sandbox_admit_on_console"): 1,
    ("packages/acb_skills/acb_skills/sandbox_meter.py", "sandbox_record_on_console"): 1,
}

#: The functions whose result a Console call may splat. Each holds the proof:
#: `_router_call` returns the dict of `run_attribution` beside its payload.
ATTRIBUTION = {"_attribution", "run_attribution", "_router_call"}

#: A place that looks like a door and needs no proof, with the reason.
NOT_A_MEMBER_PATH: dict[tuple[str, str], str] = {
    ("packages/acb_llm/acb_llm/attribution.py", "AsyncOpenAI"):
        "the body of attributed_openai itself",
    ("packages/acb_memory/acb_memory/graphiti_client.py", "LLMConfig"):
        "its client is the attributed_openai that the same file builds",
    (f"{_GW}/main.py", "acompletion"):
        "the cache prewarm: operator spend, and no member asked",
    (f"{_GW}/routes/v1_compat.py", "acompletion"):
        "the direct arm that a box without the Router uses. It writes no usage row",
    ("packages/acb_llm/acb_llm/client.py", "acompletion"):
        "the direct arm that a box without the Router uses. It writes no usage row",
    ("packages/acb_llm/acb_llm/context.py", "acompletion"):
        "the direct arm that a box without the Router uses. It writes no usage row",
    (f"{_GW}/routes/settings.py", "raw post"): "the health ping",
    (f"{_GW}/routes/v1_compat.py", "raw post"): "the route itself",
    (f"{_GW}/main.py", "raw post"): "the route itself",
}

#: A file that builds a Copilot SDK provider dict. `_copilot_session` stamps it.
#: The mutation runner sets the headers that `mutation.py` hands in.
COPILOT_PROVIDERS = {
    "apps/agents/agent-app-builder/agents.py",
    "apps/agents/agent-task-manager/agents.py",
    f"{_ORCH}/_model_resolution.py",
    f"{_ORCH}/executor.py",
    "apps/services/orchestrator/mutation_runner.py",
}

_VENDOR_CALLS = {
    "acompletion", "completion", "aembedding", "embedding", "atranscription",
    "transcription", "aimage_generation", "image_generation", "aspeech",
}
_DOOR = re.compile(r"/(?:chat/completions|embeddings)$")
_WEB_DOOR = re.compile(r"/(?:chat/completions|v1/embeddings)[`\"']")


def _console_clients() -> set[str]:
    """Each public Console client that takes a member and its proof."""
    tree = ast.parse((ROOT / CONSOLE_CLIENT).read_text(encoding="utf-8"))
    return {
        n.name for n in tree.body
        if isinstance(n, ast.AsyncFunctionDef | ast.FunctionDef)
        and not n.name.startswith("_")
        and "member_proven" in {a.arg for a in n.args.args + n.args.kwonlyargs}
    }


def _name(func: ast.expr) -> str:
    return getattr(func, "attr", None) or getattr(func, "id", None) or ""


def _from_attribution(value: ast.expr | None) -> bool:
    return isinstance(value, ast.Call) and _name(value.func) in ATTRIBUTION


def _attribution_names(tree: ast.AST) -> set[str]:
    """Each variable of the file that holds the result of an attribution seam."""
    return {
        t.id for n in ast.walk(tree)
        if isinstance(n, ast.Assign) and _from_attribution(n.value)
        for target in n.targets for t in ast.walk(target) if isinstance(t, ast.Name)
    }


def _splats_attribution(call: ast.Call, names: set[str]) -> bool:
    return any(
        k.arg is None and (_from_attribution(k.value) or _name(k.value) in names)
        for k in call.keywords
    )


def _docstrings(tree: ast.AST) -> set[int]:
    return {
        id(n.value) for n in ast.walk(tree)
        if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)
    }


def scan_python(path: str, source: str, clients: set[str]) -> tuple[
        list[tuple[str, str]], list[str]]:
    """The doors of one file, and what is wrong with a door on its own."""
    tree = ast.parse(source.removeprefix("\ufeff"))
    doors: list[tuple[str, str]] = []
    wrong: list[str] = []
    attributed = False
    providers: list[int] = []
    docs, names = _docstrings(tree), _attribution_names(tree)
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            name, given = _name(n.func), {k.arg for k in n.keywords}
            if name == "attributed_openai":
                attributed = True
            elif name in clients:
                doors.append((path, name))
                if "member_proven" not in given and not _splats_attribution(n, names):
                    wrong.append(f"{path}:{n.lineno} {name} passes no member_proven")
            elif name in _VENDOR_CALLS or (
                    given & {"base_url", "api_base"} and "api_key" in given):
                doors.append((path, name))
        elif isinstance(n, ast.Dict):
            keys = {k.value: v for k, v in zip(n.keys, n.values, strict=True)
                    if isinstance(k, ast.Constant)}
            kind = keys.get("type")
            if "openai_base_url" in keys:
                doors.append((path, "mem0 config"))
            elif ({"base_url", "api_key"} <= set(keys)
                    and isinstance(kind, ast.Constant) and kind.value == "openai"):
                providers.append(n.lineno)
        elif (isinstance(n, ast.Constant) and isinstance(n.value, str)
                and id(n) not in docs and _DOOR.search(n.value)):
            doors.append((path, "raw post"))
    if providers and not attributed and path not in COPILOT_PROVIDERS:
        wrong.append(f"{path}:{providers[0]} builds a provider that nothing stamps")
    return doors, wrong


def _python_files() -> list[Path]:
    skip = {".venv", "node_modules", "tests", "__pycache__"}
    return [
        p for base in ("apps", "packages") for p in (ROOT / base).rglob("*.py")
        if not skip & set(p.relative_to(ROOT).parts)
        and p.relative_to(ROOT).as_posix() != CONSOLE_CLIENT
        and not p.relative_to(ROOT).as_posix().startswith(ROUTER)
    ]


@pytest.fixture(scope="module")
def scanned() -> tuple[Counter, list[str]]:
    clients, doors, wrong = _console_clients(), Counter(), []
    # A file with none of these words holds no door. Most files hold none, and
    # the parse is the slow part.
    words = re.compile("|".join(
        sorted(clients | _VENDOR_CALLS | {"base_url", "api_base", "completions"})))
    for p in _python_files():
        source = p.read_text(encoding="utf-8")
        if not words.search(source) and "/embeddings" not in source:
            continue
        found, bad = scan_python(p.relative_to(ROOT).as_posix(), source, clients)
        doors.update(found)
        wrong.extend(bad)
    return doors, wrong


def _web_doors() -> set[tuple[str, str]]:
    out = set()
    for p in (ROOT / WEB).rglob("*.ts*"):
        if ".test." in p.name:
            continue
        lines = [ln for ln in p.read_text(encoding="utf-8").splitlines()
                 if not ln.lstrip().startswith(("//", "*", "/*"))]
        if any(_WEB_DOOR.search(ln) for ln in lines):
            out.add((p.relative_to(ROOT).as_posix(), "web"))
    return out


def test_each_door_passes_the_proof_or_is_stamped(scanned):
    assert scanned[1] == []


def test_each_python_door_is_on_a_list(scanned):
    doors, listed = scanned[0], {**CONSOLE_CALLS, **NOT_A_MEMBER_PATH, **KNOWN_GAPS}
    new = sorted(set(doors) - set(listed))
    assert not new, (
        f"new paths to the AI Router: {new}. Use attributed_openai or a "
        "completion of acb_llm, which carry the signed member")


def test_a_console_client_gets_no_second_call_unseen(scanned):
    clients = _console_clients()
    assert {k: n for k, n in scanned[0].items() if k[1] in clients} == CONSOLE_CALLS


def test_each_web_door_is_a_known_gap():
    """The browser app must call the gateway's own routes, which know the member."""
    assert _web_doors() == {k for k in KNOWN_GAPS if k[1] == "web"}


def test_no_row_of_the_lists_is_stale(scanned):
    """A gap that somebody closed must leave the list, or it hides the next one."""
    listed = {**NOT_A_MEMBER_PATH, **{k: v for k, v in KNOWN_GAPS.items() if k[1] != "web"}}
    assert set(listed) <= set(scanned[0]), set(listed) - set(scanned[0])


def test_the_copilot_session_stamps_its_provider():
    source = (ROOT / _ORCH / "_copilot_session.py").read_text(encoding="utf-8")
    calls = {_name(n.func) for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call)}
    assert "attributed_copilot_provider" in calls


@pytest.mark.parametrize(("source", "door", "is_wrong"), [
    ("await chat_completion_on_console(p, member=m)", "chat_completion_on_console", True),
    ("await chat_completion_on_console(p, **who)", "chat_completion_on_console", True),
    ("await chat_completion_on_console(p, **run_attribution())",
     "chat_completion_on_console", False),
    ("p, who, n = _router_call(t)\nawait chat_completion_on_console(p, **who)",
     "chat_completion_on_console", False),
    ("AsyncOpenAI(base_url=b, api_key=k)", "AsyncOpenAI", False),
    ("await litellm.acompletion(model=m)", "acompletion", False),
    ("await http.post(f'{base}/v1/chat/completions', json=b)", "raw post", False),
    ("P = {'type': 'openai', 'base_url': b, 'api_key': k}", None, True),
])
def test_the_scan_sees_a_planted_door(source, door, is_wrong):
    """The control. Without it, a scan that finds nothing would read green."""
    doors, wrong = scan_python("apps/x/new.py", source, _console_clients())
    assert doors == ([("apps/x/new.py", door)] if door else [])
    assert bool(wrong) is is_wrong


def test_attribution_of_an_unverified_member_is_not_proven():
    from acb_common import bind_run_context, run_context_scope
    from acb_llm.routed import run_attribution

    with run_context_scope():
        bind_run_context(user="a@x.example")
        assert run_attribution()["member_proven"] is False
        bind_run_context(user="a@x.example", member_verified="1")
        assert run_attribution()["member_proven"] is True
