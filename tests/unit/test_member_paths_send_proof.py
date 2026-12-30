"""Each path that calls the AI Router is on a list, and it can carry a proof.

Spec: ``seat_plans.md`` §4 rule 9 and §11.1 (slice PLN-6a, Metorite task 1285).

A seat allowance will draw on a PROVEN member only. A path that names nobody,
or names a member with no proof, would let a member use AI outside the
allowance. So this file scans the source and finds each door to the Router:

* a call of a Console client of ``acb_auth.console_resolve``. It must pass
  ``member_proven``, by name or in the attribution that it splats;
* a client that dials the gateway's ``/v1`` with the box key. It must be
  ``attributed_openai`` or its sync twin, which stamp the signed proof on each
  request;
* a config of Mem0 that names an address, or that holds a key. Only the
  placeholder ``_NO_KEY`` passes;
* a ``Graphiti(...)`` that leaves out its chat client, its embedder or its
  reranker. It then builds its own OpenAI client, outside the Router;
* a provider dict of the Copilot SDK, which ``_copilot_session`` stamps;
* a direct call of a vendor library, and each OpenAI client;
* a raw post to one of the six doors, in Python. In the web app it reads the
  chat and embeddings doors.

A literal ``True`` for ``member_proven`` is on a list too: in a call, in a dict, or
set on a dict.

⚠️ **A new door that nobody listed fails.** Do not add a row to make this
green. Use a seam that stamps the member. A row in ``KNOWN_GAPS`` needs a task.

⚠️ **What this cannot see.** The seams take the member from the run context. A
background job that binds nobody still goes through the right seam, and its
usage row says ``member_proven = false``. Task 6802 reads that column. Raw HTTP
to a vendor, with no name of ours in it, is also invisible here. So is a raw
``httpx`` post with the box key when another line builds the end of its URL.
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

#: A path to the Router that names no member today: how many calls the file
#: holds, and the task that closes it.
KNOWN_GAPS: dict[tuple[str, str], tuple[int, int]] = {
    (f"{WEB}/app/api/agent/chat/route.ts", "web"): (1, 6800),
    (f"{WEB}/app/api/chat/suggestions/route.ts", "web"): (1, 6800),
    (f"{WEB}/app/api/chat/sessions/[sessionId]/compact/route.ts", "web"): (1, 6800),
}

#: AI outside the Router: a vendor gets the call, and no usage row exists. Task
#: 517 owns these. The scan finds the first one. The others are raw HTTP to a
#: vendor, which no name gives away, so a person listed them by hand.
OUTSIDE_THE_ROUTER = {("packages/acb_stt/acb_stt/litellm_provider.py", "atranscription"): 1}
RAW_VENDOR_HTTP = {
    "packages/acb_stt/acb_stt/assemblyai_provider.py": "assemblyai",
    f"{_GW}/routes/notes/live.py": "deepgram",
    f"{_GW}/routes/observability.py": "pixellab",
}

#: Each call of a Console AI client. The value is how many calls the file holds.
CONSOLE_CALLS: dict[tuple[str, str], int] = {
    (f"{_GW}/routes/v1_compat.py", "stream_completion_on_console"): 1,
    (f"{_GW}/routes/v1_compat.py", "chat_completion_on_console"): 1,
    (f"{_GW}/routes/chat_transcribe.py", "transcribe_on_console"): 1,
    (f"{_GW}/voice_words.py", "transcribe_on_console"): 1,
    (f"{_GW}/kb_index/embed.py", "embeddings_on_console"): 2,
    ("packages/acb_llm/acb_llm/routed.py", "stream_completion_on_console"): 1,
    ("packages/acb_llm/acb_llm/routed.py", "chat_completion_on_console"): 1,
    ("packages/acb_llm/acb_llm/routed.py", "images_on_console"): 1,
    # The embeddings of Mem0 and Graphiti, in process (PLN-6c).
    ("packages/acb_llm/acb_llm/routed.py", "embeddings_on_console"): 1,
    ("packages/acb_llm/acb_llm/decide.py", "decide_on_console"): 1,
    # A yes-or-no question. It spends nothing, and it names the member that pays.
    ("packages/acb_stt/acb_stt/gate.py", "ai_allowed_on_console"): 1,
    # `acb_llm.decide`, the function over that client.
    (f"{_GW}/routes/shell/intent.py", "decide"): 1,
    (f"{_GW}/decide_features.py", "decide"): 1,
    ("packages/acb_skills/acb_skills/decide_tools.py", "decide"): 2,
    ("packages/acb_skills/acb_skills/narrowing.py", "decide"): 1,
    ("packages/acb_skills/acb_skills/sandbox_meter.py", "sandbox_admit_on_console"): 1,
    ("packages/acb_skills/acb_skills/sandbox_meter.py", "sandbox_record_on_console"): 1,
}

#: The functions whose result a Console call may splat. Each holds the proof:
#: `_router_call` returns the dict of `run_attribution` beside its payload.
#: `_attribution` is not here: two files use that name, and only one adds a proof.
ATTRIBUTION = {"run_attribution", "_router_call"}

#: A call that splats a dict which its own caller built, with the proof in it.
#: The scan does not follow a parameter, so a person checked each row.
SPLATS_A_PARAMETER: dict[tuple[str, str], int] = {
    (f"{_GW}/kb_index/embed.py", "embeddings_on_console with a parameter"): 1,
    (f"{_GW}/decide_features.py", "decide with a parameter"): 1,
    ("packages/acb_skills/acb_skills/decide_tools.py", "decide with a parameter"): 1,
    ("packages/acb_skills/acb_skills/narrowing.py", "decide with a parameter"): 1,
}

#: A place that looks like a door and needs no proof: how many calls the file
#: holds, and the reason.
NOT_A_MEMBER_PATH: dict[tuple[str, str], tuple[int, str]] = {
    ("packages/acb_llm/acb_llm/attribution.py", "AsyncOpenAI"): (1, "the body of attributed_openai itself"),
    ("packages/acb_llm/acb_llm/attribution.py", "OpenAI"): (1, "the body of attributed_openai_sync itself"),
    ("packages/acb_memory/acb_memory/graphiti_client.py", "LLMConfig"): (1, "its client is the attributed_openai that the same file builds"),
    (f"{_GW}/main.py", "acompletion"): (1, "the cache prewarm: operator spend, and no member asked"),
    (f"{_GW}/routes/v1_compat.py", "acompletion"): (2, "the direct arm that a box without the Router uses. It writes no usage row"),
    ("packages/acb_llm/acb_llm/client.py", "acompletion"): (2, "the direct arm that a box without the Router uses. It writes no usage row"),
    ("packages/acb_llm/acb_llm/context.py", "acompletion"): (2, "the direct arm that a box without the Router uses. It writes no usage row"),
    ("packages/acb_llm/acb_llm/routed.py", "raw post"): (2, "the picture arm and the embedding arm of a dev box without the Router"),
    (f"{_GW}/routes/settings.py", "raw post"): (1, "the health ping"),
    (f"{_GW}/routes/v1_compat.py", "raw post"): (2, "the route itself"),
    (f"{_GW}/main.py", "raw post"): (3, "the route itself"),
}

#: Each provider dict of the Copilot SDK. `_copilot_session` stamps the member
#: when the session starts. The mutation runner sets the headers that
#: `mutation.py` hands in. A person checked that each one goes that way.
COPILOT_PROVIDERS: dict[tuple[str, str], int] = {
    ("apps/agents/agent-apis-config/agents.py", "provider dict"): 1,
    ("apps/agents/agent-app-builder/agents.py", "provider dict"): 1,
    ("apps/agents/agent-crm/agents.py", "provider dict"): 1,
    ("apps/agents/agent-email-assistant/agents.py", "provider dict"): 1,
    ("apps/agents/agent-org-admin/agents.py", "provider dict"): 1,
    ("apps/agents/agent-projects/agents.py", "provider dict"): 1,
    ("apps/agents/agent-settings-keeper/agents.py", "provider dict"): 1,
    ("apps/agents/agent-studio-builder/agents.py", "provider dict"): 1,
    ("apps/agents/agent-task-manager/agents.py", "provider dict"): 1,
    ("apps/agents/agent-whatsapp-assistant/agents.py", "provider dict"): 1,
    ("apps/agents/agent-worker/agents.py", "provider dict"): 1,
    ("apps/services/orchestrator/mutation_runner.py", "provider dict"): 1,
    (f"{_ORCH}/_model_resolution.py", "provider dict"): 1,
    (f"{_ORCH}/code_session.py", "provider dict"): 1,
    (f"{_ORCH}/executor.py", "provider dict"): 2,
}

#: A call that says "proved" as a literal. Each has its own check before it.
SAYS_TRUE: dict[tuple[str, str], int] = {
    # Each caller names a person whom the server read from its own records: the
    # owner of a mailbox, or a signed-in member.
    (f"{_GW}/decide_features.py", "member_proven set to True"): 1,
    # The payer of a group, or the member of the link of a phone (FILES-5b). The
    # server read both from its own rows.
    (f"{_GW}/voice_words.py", "transcribe_on_console says True"): 1,
    # A step exists only for a member whose proof the meter read.
    ("packages/acb_skills/acb_skills/sandbox_meter.py", "sandbox_admit_on_console says True"): 1,
    ("packages/acb_skills/acb_skills/sandbox_meter.py", "sandbox_record_on_console says True"): 1,
}

_VENDOR_CALLS = {
    "acompletion", "completion", "aembedding", "embedding", "atranscription",
    "transcription", "aimage_generation", "image_generation", "aspeech",
}
_OPENAI_CLIENTS = {"AsyncOpenAI", "OpenAI"}
#: The two clients that stamp the proof themselves.
_STAMPED_CLIENTS = {"attributed_openai", "attributed_openai_sync"}
_DOOR = re.compile(
    r"/(?:chat/completions|embeddings|images/generations|audio/(?:transcriptions|speech)|v1/decide)$")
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


def _decide_names(tree: ast.AST) -> set[str]:
    """What the file calls ``acb_llm.decide``, as a function or as a module.

    Its ``member_proven`` defaults to False, so a caller must pass it. Many
    other functions are named ``decide``, so only an import of ours counts.
    """
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and (n.module or "").startswith("acb_llm"):
            out |= {a.asname or a.name for a in n.names if a.name == "decide"}
        elif isinstance(n, ast.Import):
            out |= {a.asname or "acb_llm" for a in n.names if a.name == "acb_llm.decide"}
    return out


def _calls_decide(func: ast.expr, names: set[str]) -> bool:
    if isinstance(func, ast.Name):
        return func.id in names
    root = func
    while isinstance(root, ast.Attribute):
        root = root.value
    return _name(func) == "decide" and isinstance(root, ast.Name) and root.id in names


def _aliases(tree: ast.AST, clients: set[str]) -> list[int]:
    """Each line that gives a Console client a second name, which hides a call."""
    called = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    return [
        n.lineno for n in ast.walk(tree)
        if isinstance(n, ast.Name | ast.Attribute) and _name(n) in clients
        and id(n) not in called
    ] + [
        n.lineno for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
        for a in n.names
        if a.name in clients and a.asname not in (None, a.name)
    ]


def _attribution_names(tree: ast.AST) -> set[str]:
    """Each variable under *tree* that holds the result of an attribution seam."""
    return {
        t.id for n in ast.walk(tree)
        if isinstance(n, ast.Assign) and _from_attribution(n.value)
        for target in n.targets for t in ast.walk(target) if isinstance(t, ast.Name)
    }


def _names_by_call(tree: ast.AST) -> dict[int, set[str]]:
    """For each call, the attribution variables of the functions around it.

    A variable of ANOTHER function never counts, because a parameter with the
    same name can hold anything.
    """
    out: dict[int, set[str]] = {}
    for f in ast.walk(tree):
        if isinstance(f, ast.FunctionDef | ast.AsyncFunctionDef | ast.Module):
            here = _attribution_names(f) if not isinstance(f, ast.Module) else {
                n for node in f.body if not isinstance(
                    node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
                for n in _attribution_names(node)}
            for n in ast.walk(f):
                if isinstance(n, ast.Call):
                    out.setdefault(id(n), set()).update(here)
    return out


def _splats_attribution(call: ast.Call, names: set[str]) -> bool:
    return any(
        k.arg is None and (_from_attribution(k.value) or _name(k.value) in names)
        for k in call.keywords
    )


def _literal_trues(tree: ast.AST) -> int:
    """How often a literal True becomes the ``member_proven`` of a dict."""
    pairs: list[tuple[ast.AST | None, ast.AST]] = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Dict):
            pairs += zip(n.keys, n.values, strict=True)
        elif isinstance(n, ast.Assign):
            pairs += [(t.slice, n.value) for t in n.targets if isinstance(t, ast.Subscript)]
    return sum(
        isinstance(k, ast.Constant) and k.value == "member_proven"
        and isinstance(v, ast.Constant) and v.value is True for k, v in pairs)


#: What Graphiti builds itself from OPENAI_API_KEY when a caller leaves it out.
_GRAPHITI_PARTS = {"llm_client", "embedder", "cross_encoder"}


def _uses_mem0(tree: ast.AST) -> bool:
    return any(
        (isinstance(n, ast.ImportFrom) and (n.module or "").split(".")[0] == "mem0")
        or (isinstance(n, ast.Import) and any(a.name.split(".")[0] == "mem0" for a in n.names))
        for n in ast.walk(tree))


def _holds_the_box_key(value: ast.expr | None) -> bool:
    """A dict whose ``api_key`` reads ``litellm_master_key`` itself. A provider
    dict of the Copilot SDK holds a variable, and its ``type`` names it."""
    return value is not None and any(
        _name(n) == "litellm_master_key" for n in ast.walk(value)
        if isinstance(n, ast.Name | ast.Attribute))


def _config_door(node: ast.Dict, mem0: bool) -> str | None:
    """The kind of client config that a dict is, or None for any other dict."""
    keys = {k.value: v for k, v in zip(node.keys, node.values, strict=True)
            if isinstance(k, ast.Constant)}
    kind, key = keys.get("type"), keys.get("api_key")
    if "openai_base_url" in keys or _holds_the_box_key(key) or (
            mem0 and key is not None and _name(key) != "_NO_KEY"):
        return "mem0 config"
    if ({"base_url", "api_key"} <= set(keys)
            and isinstance(kind, ast.Constant) and kind.value == "openai"):
        return "provider dict"
    return None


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
    docs, names = _docstrings(tree), None
    deciders, mem0 = _decide_names(tree), _uses_mem0(tree)
    doors += [(path, "member_proven set to True")] * _literal_trues(tree)
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            name, given = _name(n.func), {k.arg for k in n.keywords}
            if name in _STAMPED_CLIENTS:
                pass  # it stamps the proof itself
            elif name in clients or _calls_decide(n.func, deciders):
                name = name if name in clients else "decide"
                doors.append((path, name))
                if any(k.arg == "member_proven" and isinstance(k.value, ast.Constant)
                       and k.value.value is not True for k in n.keywords):
                    wrong.append(f"{path}:{n.lineno} {name} says that nobody is proved")
                elif any(k.arg == "member_proven" and isinstance(k.value, ast.Constant)
                         for k in n.keywords):
                    doors.append((path, f"{name} says True"))
                if names is None:
                    names = _names_by_call(tree)  # slow, so only when it is needed
                if "member_proven" in given or _splats_attribution(n, names[id(n)]):
                    pass
                elif None in given:
                    doors.append((path, f"{name} with a parameter"))
                else:
                    wrong.append(f"{path}:{n.lineno} {name} passes no member_proven")
            elif name == "Graphiti" and not given >= _GRAPHITI_PARTS:
                doors.append((path, "Graphiti with a client of its own"))
            elif name in _VENDOR_CALLS | _OPENAI_CLIENTS or (
                    given & {"base_url", "api_base"} and "api_key" in given):
                doors.append((path, name))
        elif isinstance(n, ast.Dict):
            if config := _config_door(n, mem0):
                doors.append((path, config))
        elif (isinstance(n, ast.Constant) and isinstance(n.value, str)
                and id(n) not in docs and _DOOR.search(n.value)):
            doors.append((path, "raw post"))
    wrong += [f"{path}:{line} gives a Console client a second name"
              for line in _aliases(tree, clients)]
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
        sorted(clients | _VENDOR_CALLS | _OPENAI_CLIENTS
               | {"base_url", "api_base", "completions", "generations", "transcriptions",
                  "Graphiti", "mem0"})))
    for p in _python_files():
        source = p.read_text(encoding="utf-8")
        if not (words.search(source) or "/embeddings" in source or "/v1/decide" in source
                or "/audio/speech" in source or "member_proven" in source
                or ("acb_llm" in source and "decide" in source)):
            continue
        found, bad = scan_python(p.relative_to(ROOT).as_posix(), source, clients)
        doors.update(found)
        wrong.extend(bad)
    return doors, wrong


def _web_doors() -> dict[tuple[str, str], int]:
    out = {}
    for p in (ROOT / WEB).rglob("*.ts*"):
        if ".test." in p.name:
            continue
        lines = [ln for ln in p.read_text(encoding="utf-8").splitlines()
                 if not ln.lstrip().startswith(("//", "*", "/*"))]
        if found := sum(len(_WEB_DOOR.findall(ln)) for ln in lines):
            out[(p.relative_to(ROOT).as_posix(), "web")] = found
    return out


def test_each_door_passes_the_proof_or_is_stamped(scanned):
    assert scanned[1] == []


def test_each_python_door_is_on_a_list_with_its_count(scanned):
    """A new door, a second door in a listed file, and a stale row all fail."""
    listed = {
        **CONSOLE_CALLS, **SPLATS_A_PARAMETER, **OUTSIDE_THE_ROUTER,
        **COPILOT_PROVIDERS, **SAYS_TRUE,
        **{k: n for k, (n, _) in NOT_A_MEMBER_PATH.items()},
        **{k: n for k, (n, _) in KNOWN_GAPS.items() if k[1] != "web"},
    }
    found = dict(scanned[0])
    wrong = {k: (found.get(k, 0), listed.get(k, 0))
             for k in found.keys() | listed.keys() if found.get(k, 0) != listed.get(k, 0)}
    assert not wrong, (
        f"paths to the AI Router that the lists do not match (found, listed): {wrong}. "
        "Use attributed_openai or a completion of acb_llm, which carry the signed "
        "member. Lower or remove a row when you close a gap")


def test_each_web_door_is_a_known_gap():
    """The browser app must call the gateway's own routes, which know the member."""
    assert _web_doors() == {k: n for k, (n, _) in KNOWN_GAPS.items() if k[1] == "web"}


@pytest.mark.parametrize(("path", "vendor"), RAW_VENDOR_HTTP.items())
def test_the_raw_vendor_calls_are_still_where_the_list_says(path, vendor):
    assert vendor in (ROOT / path).read_text(encoding="utf-8").lower()


def test_the_copilot_session_stamps_its_provider():
    source = (ROOT / _ORCH / "_copilot_session.py").read_text(encoding="utf-8")
    calls = {_name(n.func) for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call)}
    assert "attributed_copilot_provider" in calls


@pytest.mark.parametrize(("source", "door", "is_wrong"), [
    ("await chat_completion_on_console(p, member=m)", "chat_completion_on_console", True),
    ("await chat_completion_on_console(p, **run_attribution())",
     "chat_completion_on_console", False),
    ("p, who, n = _router_call(t)\nawait chat_completion_on_console(p, **who)",
     "chat_completion_on_console", False),
    ("await chat_completion_on_console(p, member=m, member_proven=False)",
     "chat_completion_on_console", True),
    ("from acb_llm.decide import decide\nawait decide(s, q, member=m)", "decide", True),
    ("from acb_llm import decide as d\nawait d.decide(s, q, member=m)", "decide", True),
    ("from .policy import decide\ndecide(s)", None, False),
    ("from acb_auth.console_resolve import images_on_console as c\nc(p)", None, True),
    ("fn = console_resolve.images_on_console\nfn(p)", None, True),
    ("AsyncOpenAI(base_url=b, api_key=k)", "AsyncOpenAI", False),
    ("await litellm.acompletion(model=m)", "acompletion", False),
    ("await http.post(f'{base}/v1/chat/completions', json=b)", "raw post", False),
    ("P = {'type': 'openai', 'base_url': b, 'api_key': k}", "provider dict", False),
    ("AsyncOpenAI(**kw)", "AsyncOpenAI", False),
    ("attributed_openai(base_url=b, api_key=k)", None, False),
    ("attributed_openai_sync(base_url=b, api_key=k)", None, False),
    ("C = {'model': m, 'api_key': k, 'openai_base_url': b}", "mem0 config", False),
    ("C = {'model': m, 'api_key': settings.litellm_master_key}", "mem0 config", False),
    ("import mem0\nC = {'model': m, 'api_key': k}", "mem0 config", False),
    ("from mem0 import Memory\nC = {'model': m, 'api_key': _NO_KEY}", None, False),
    ("Graphiti(u, n, p, llm_client=c, embedder=e)", "Graphiti with a client of its own", False),
    ("Graphiti(u, n, p, llm_client=c, embedder=e, cross_encoder=r)", None, False),
    ("OpenAIEmbedderConfig(api_key=k, base_url=b)", "OpenAIEmbedderConfig", False),
    ("await embeddings_on_console(p, timeout=t)", "embeddings_on_console", True),
    ("OpenAI(base_url=b)", "OpenAI", False),
    ("await http.post(f'{base}/v1/images/generations')", "raw post", False),
    ("await http.post(f'{base}/v1/audio/transcriptions')", "raw post", False),
    ("await http.post(f'{base}/v1/audio/speech')", "raw post", False),
    ("await http.post(f'{base}/v1/decide')", "raw post", False),
    ("who['member_proven'] = True", "member_proven set to True", False),
    ("who = {'member': m, 'member_proven': True}", "member_proven set to True", False),
    ("who['member_proven'] = proven", None, False),
])
def test_the_scan_sees_a_planted_door(source, door, is_wrong):
    """The control. Without it, a scan that finds nothing would read green."""
    doors, wrong = scan_python("apps/x/new.py", source, _console_clients())
    assert doors == ([("apps/x/new.py", door)] if door else [])
    assert bool(wrong) is is_wrong


def test_a_literal_true_needs_its_own_row():
    doors, wrong = scan_python(
        "x.py", "await images_on_console(p, member=m, member_proven=True)", _console_clients())
    assert ("x.py", "images_on_console says True") in doors and not wrong


def test_a_splat_of_an_unknown_dict_needs_its_own_row():
    doors, _ = scan_python(
        "x.py", "await images_on_console(p, **who)", _console_clients())
    assert ("x.py", "images_on_console with a parameter") in doors
    doors, _ = scan_python("x.py", (
        "def a():\n    who = run_attribution()\n"
        "async def b(who):\n    await images_on_console(p, **who)\n"
    ), _console_clients())
    assert ("x.py", "images_on_console with a parameter") in doors


def test_attribution_of_an_unverified_member_is_not_proven():
    from acb_common import bind_run_context, run_context_scope
    from acb_llm.routed import run_attribution

    with run_context_scope():
        bind_run_context(user="a@x.example")
        assert run_attribution()["member_proven"] is False
        bind_run_context(user="a@x.example", member_verified="1")
        assert run_attribution()["member_proven"] is True
