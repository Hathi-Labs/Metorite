"""WS43-F1 — one module starts ``docker``: the sandbox broker.

Spec ``project-docs/specs/maf_coding_engine.md`` §10, WS43-F1, and §9 WS43-S2.
The Docker socket is root on the host, so the code that may start a ``docker``
process must stay in one place that a reviewer can read.

What breaks this fence: a module under ``apps/``, ``packages/`` or ``evals/``,
outside ``orchestrator/sandbox_broker.py``, that starts a ``docker`` process.
The legacy list below may only shrink. WS-43j leaves ``mutation.py`` alone on
it.

It also pins §7.1 rule 14 at the source: the broker starts no process that is
not ``docker``, so it cannot fall back to the host.
"""
from __future__ import annotations

import ast
import re
from functools import cache
from pathlib import Path

import pytest

from tests.unit._word_check import may_hold

REPO = Path(__file__).resolve().parents[2]
SEAM = "apps/services/orchestrator/orchestrator/sandbox_broker.py"

#: The legacy docker callers, and why each one may stay for now.
LEGACY: dict[str, str] = {
    "apps/services/orchestrator/orchestrator/copilot_sandbox.py":
        "the Copilot CLI sandbox, OFF behind copilot_sandbox_scope. WS-43j removes it.",
    "apps/services/orchestrator/orchestrator/mutation.py":
        "the self-mutation sandbox. It stays after WS-43j.",
    # ``evals/coding_engine/`` left the list with WS-43v (D86). Its runner
    # drives the real executor, so a command runs in the broker. It starts no
    # docker process of its own, and this fence now holds it to that.
}

#: The most the legacy list may ever hold (spec §10 WS43-F1). The list only
#: shrinks: a new entry fails here, and so does an entry that no longer starts
#: docker.
LEGACY_CEILING = frozenset(LEGACY)

_PROCESS_STARTERS = frozenset({
    "run", "call", "check_call", "check_output", "Popen", "getoutput",
    "getstatusoutput", "system", "popen", "create_subprocess_exec",
    "create_subprocess_shell", "execl", "execlp", "execv", "execvp", "execvpe",
    "spawnl", "spawnlp", "spawnv", "spawnvp", "posix_spawn", "posix_spawnp",
})
_SHELL_DOCKER = re.compile(r"^\s*(sudo\s+)?docker(\.exe)?\s+\S")


def _is_docker_word(node: ast.AST) -> bool:
    """The constant ``"docker"`` (or ``docker.exe``) as one argv word."""
    return (
        isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and node.value.strip() in {"docker", "docker.exe"}
    )


def _is_docker_shell(node: ast.AST) -> bool:
    """A shell string or f-string that starts with ``docker <verb>``."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return bool(_SHELL_DOCKER.match(node.value))
    if isinstance(node, ast.JoinedStr) and node.values:
        first = node.values[0]
        return (
            isinstance(first, ast.Constant)
            and isinstance(first.value, str)
            and bool(_SHELL_DOCKER.match(first.value + "x"))
        )
    return False


def _call_name(func: ast.AST) -> str:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ""


def docker_sites(source: str) -> list[int]:
    """The line of each place in *source* that starts, or finds, ``docker``.

    - an argv list or tuple whose first word is ``docker``;
    - a call whose first argument is the word ``docker``, which covers a
      wrapper such as ``_run("docker", ...)`` and ``shutil.which("docker")``;
    - a process-starting call with a ``docker <verb>`` shell string;
    - the Docker SDK (``import docker``) and MAF's ``DockerShellTool``.
    """
    sites: list[int] = []
    if not may_hold(source, ("docker", "DockerShellTool")):
        return sites
    for node in ast.walk(ast.parse(source)):
        line = getattr(node, "lineno", 0)
        if isinstance(node, ast.List | ast.Tuple) and node.elts and _is_docker_word(node.elts[0]):
            sites.append(line)
        elif isinstance(node, ast.Call) and node.args:
            first = node.args[0]
            if _is_docker_word(first) or (
                _call_name(node.func) in _PROCESS_STARTERS and _is_docker_shell(first)
            ):
                sites.append(line)
        elif isinstance(node, ast.Import):
            if any(a.name == "docker" or a.name.startswith("docker.") for a in node.names):
                sites.append(line)
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] == "docker" or any(
                a.name == "DockerShellTool" for a in node.names
            ):
                sites.append(line)
        elif isinstance(node, ast.Name | ast.Attribute) and _call_name(node) == "DockerShellTool":
            sites.append(line)
    return sites


def _python_files() -> list[Path]:
    out: list[Path] = []
    for root in ("apps", "packages", "evals"):
        base = REPO / root
        if base.is_dir():
            out.extend(
                p for p in base.rglob("*.py")
                if "__pycache__" not in p.parts and ".venv" not in p.parts
                and "node_modules" not in p.parts
            )
    return out


def _rel(path: Path) -> str:
    return path.relative_to(REPO).as_posix()


def _is_legacy(rel: str) -> bool:
    return any(rel == entry or (entry.endswith("/") and rel.startswith(entry)) for entry in LEGACY)


@cache
def _all_sites() -> dict[str, list[int]]:
    found: dict[str, list[int]] = {}
    for path in _python_files():
        sites = docker_sites(path.read_text(encoding="utf-8-sig"))
        if sites:
            found[_rel(path)] = sites
    return found


# ── the fence ────────────────────────────────────────────────────────────────


def test_only_the_broker_and_the_legacy_list_start_docker() -> None:
    offenders = {
        rel: lines for rel, lines in _all_sites().items()
        if rel != SEAM and not _is_legacy(rel)
    }
    assert not offenders, (
        "These modules start a docker process outside the sandbox broker "
        f"(WS43-F1): {offenders}. Ask the broker for a container and an exec "
        "instead (orchestrator/sandbox_broker.py)."
    )


def test_the_legacy_list_only_shrinks() -> None:
    assert frozenset(LEGACY) <= LEGACY_CEILING
    sites = _all_sites()
    for entry in LEGACY:
        path = REPO / entry
        if not path.exists():
            continue
        still = [rel for rel in sites if rel == entry or rel.startswith(entry.rstrip("/") + "/")]
        assert still, (
            f"{entry} no longer starts docker. Remove it from the legacy list, "
            "so the list shrinks (WS43-F1)."
        )


def test_the_detector_finds_the_seam_itself() -> None:
    """A detector that finds nothing would pass the fence by finding nothing."""
    assert SEAM in _all_sites(), "the detector cannot see the broker's own docker site"


def test_the_detector_sees_each_shape_of_a_docker_start() -> None:
    hits = [
        'subprocess.run(["docker", "run", "x"])',
        'asyncio.create_subprocess_exec("docker", "exec", name)',
        'cmd = ("docker", "ps")',
        'os.system("docker rm -f x")',
        'subprocess.check_output(f"docker exec {name} ls", shell=True)',
        'shutil.which("docker")',
        "import docker",
        "from docker import from_env",
        "from agent_framework_tools import DockerShellTool",
    ]
    for source in hits:
        assert docker_sites(source), source
    misses = [
        'SKILLS = {"aws", "docker", "kubernetes"}',
        '_log.warning("docker is down")',
        'x = ["python", "docker"]',
    ]
    for source in misses:
        assert not docker_sites(source), source


# ── §7.1 rule 14 at the source: no host fallback ────────────────────────────


def _seam_tree() -> ast.Module:
    return ast.parse((REPO / SEAM).read_text(encoding="utf-8"))


def test_the_broker_starts_no_process_but_docker() -> None:
    """Every process the broker starts is ``docker``. No other way exists.

    It imports no ``subprocess`` and never calls a shell. Each
    ``create_subprocess_exec`` lives in ``DockerCLI`` and passes the docker
    binary first, so no code path can run a command on the host.
    """
    tree = _seam_tree()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(a.name not in {"subprocess", "pty"} for a in node.names)
        if isinstance(node, ast.ImportFrom):
            assert node.module not in {"subprocess", "pty"}
        if isinstance(node, ast.Call):
            assert _call_name(node.func) not in {
                "create_subprocess_shell", "system", "popen", "Popen", "spawnv",
                "execv", "execvp", "check_output", "getoutput",
            }, ast.unparse(node)
    docker_cli = next(
        n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "DockerCLI"
    )
    inside = {
        id(n) for n in ast.walk(docker_cli)
        if isinstance(n, ast.Call) and _call_name(n.func) == "create_subprocess_exec"
    }
    everywhere = [
        n for n in ast.walk(tree)
        if isinstance(n, ast.Call) and _call_name(n.func) == "create_subprocess_exec"
    ]
    assert everywhere, "the broker must start docker somewhere"
    assert {id(n) for n in everywhere} == inside, "a process starts outside DockerCLI"
    for call in everywhere:
        first = ast.unparse(call.args[0])
        assert first == "self._binary()", f"argv[0] is {first}, not the docker binary"
    binary = next(
        n for n in docker_cli.body if isinstance(n, ast.FunctionDef) and n.name == "_binary"
    )
    assert 'which("docker")' in ast.unparse(binary).replace("'", '"')


#: BH-3a: the broker socket. Neither end starts a process of its own. The
#: server wraps the broker, and only ``DockerCLI`` there starts ``docker``.
SOCKET_MODULES = (
    "apps/services/orchestrator/orchestrator/sandbox_broker_server.py",
    "apps/services/orchestrator/orchestrator/sandbox_broker_client.py",
)
_ANY_STARTER = _PROCESS_STARTERS - {"run", "call"}


@pytest.mark.parametrize("rel", SOCKET_MODULES)
def test_the_broker_socket_modules_start_no_process(rel: str) -> None:
    """BH-3a (``box_hardening.md`` §5 BH-3). Mutation: import ``subprocess``
    in the client or the server, or call ``create_subprocess_exec`` there -> red."""
    tree = ast.parse((REPO / rel).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(
                a.name.split(".")[0] not in {"subprocess", "pty", "docker"} for a in node.names
            ), f"{rel}: {ast.unparse(node)}"
        if isinstance(node, ast.ImportFrom):
            assert (node.module or "").split(".")[0] not in {"subprocess", "pty", "docker"}, (
                f"{rel}: {ast.unparse(node)}"
            )
        if isinstance(node, ast.Call):
            assert _call_name(node.func) not in _ANY_STARTER, f"{rel}: {ast.unparse(node)}"
    assert not docker_sites((REPO / rel).read_text(encoding="utf-8")), rel


#: BH-3b: the names of the broker that run Docker. The client sends verbs,
#: never a Docker argument, so it reads none of them.
_DOCKER_SIDE = frozenset({
    "_docker", "DockerCLI", "build_run_argv", "build_proxy_argv", "_exec_argv",
    "_start", "_restart", "_remove", "_remove_all", "sweep", "startup", "reap_once",
    "_ensure_reaper", "_push", "_pull", "_push_wire", "_pull_wire",
})


def test_the_broker_client_reaches_no_docker_side_of_the_broker() -> None:
    """BH-3b (``box_hardening.md`` §5 BH-3). The gateway half of the tools
    verbs builds and applies the archives, and sends verbs. It never names a
    part of the broker that runs Docker, starts, sweeps or reaps. Mutation:
    call ``broker._docker.transfer`` or ``broker._restart`` in
    ``sandbox_broker_client.py`` -> red."""
    rel = SOCKET_MODULES[1]
    tree = ast.parse((REPO / rel).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            assert node.attr not in _DOCKER_SIDE, f"{rel}: {ast.unparse(node)}"
        if isinstance(node, ast.Name):
            assert node.id not in _DOCKER_SIDE, f"{rel}: {ast.unparse(node)}"
        if isinstance(node, ast.alias):
            assert node.name not in _DOCKER_SIDE, f"{rel}: import {node.name}"


async def test_the_tools_target_never_falls_back_to_the_host(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """SBX-F11, extended by SBX-4a: with ``tools:*`` in the scope, a start of
    the ``tools`` target is refused, and no process of any kind starts, so
    nothing runs on the host."""
    import asyncio

    from orchestrator import sandbox_broker as sb

    from tests.unit._sandbox_broker_fakes import bound_run, configure_env

    values = configure_env(monkeypatch, tmp_path)
    monkeypatch.setattr(values["settings"], "maf_coding_scope", "tools:*")
    spawned: list[tuple[object, ...]] = []

    async def no_process(*args: object, **kw: object) -> None:
        spawned.append(args)
        raise AssertionError("a tools start must start no process")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", no_process)
    monkeypatch.setattr(asyncio, "create_subprocess_shell", no_process)
    broker = sb.SandboxBroker()
    with bound_run("aaaaaaaa-0000-0000-0000-0000000000f1", agent=sb.USER_TOOL_AGENT), \
            pytest.raises(sb.SandboxRefused):
        await broker.acquire()
    assert spawned == []


# ── review round 3: the unit suite never reaches the daemon ─────────────────


def test_the_unit_suite_never_reaches_the_docker_daemon() -> None:
    """tests/conftest.py refuses the real binary outside the sandbox_docker marker.

    Every test that runs the real gateway lifespan starts the startup sweep.
    Without the refusal, that sweep removed every labelled container on a dev
    box's daemon, other sessions' included.
    """
    from orchestrator import sandbox_broker

    with pytest.raises(sandbox_broker.SandboxUnavailable, match="Unit tests never reach"):
        sandbox_broker.DockerCLI()._binary()


async def test_the_real_startup_sweep_spawns_no_process_in_a_unit_test(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    from orchestrator import sandbox_broker

    spawned: list[tuple[object, ...]] = []

    async def record(*args: object, **kwargs: object) -> None:
        spawned.append(args)
        raise AssertionError("a unit test started a process")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", record)
    await sandbox_broker.SandboxBroker().startup()  # the lifespan's sweep
    assert spawned == [], "the startup sweep reached the docker daemon"


# ── SBX-4b1 (§12.4 decision 1, done-when 26): one way in to ``tools`` ───────

_ENGINE = "packages/acb_skills/acb_skills/user_tool_build.py"


def _acquire_tool_callers(root: Path = REPO) -> list[str]:
    """Each module under ``apps``, ``packages``, ``scripts``, ``evals`` or
    ``deploy`` that reaches ``.acquire_tool``, other than the step engine."""
    found: list[str] = []
    for top in ("apps", "packages", "scripts", "evals", "deploy"):
        base = root / top
        if not base.is_dir():
            continue
        for path in base.rglob("*.py"):
            if {"node_modules", ".venv", "__pycache__"} & set(path.parts):
                continue
            rel = _rel(path) if root == REPO else path.relative_to(root).as_posix()
            text = path.read_text(encoding="utf-8-sig", errors="ignore")
            if rel == _ENGINE or "acquire_tool" not in text:
                continue
            for node in ast.walk(ast.parse(text)):
                if (isinstance(node, ast.Attribute) and node.attr == "acquire_tool") or (
                    isinstance(node, ast.Name) and node.id == "acquire_tool"
                ) or (
                    isinstance(node, ast.ImportFrom)
                    and any(a.name == "acquire_tool" for a in node.names)
                ):
                    found.append(rel)
                    break
    return sorted(found)


async def test_only_the_step_engine_starts_a_tool_container(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """Done-when 26 (SBX-F11). ``acquire()`` still refuses ``tools``, with no
    process, and a source scan finds no caller of ``acquire_tool`` outside
    the step engine. Mutation: call ``acquire_tool`` from another module, or
    let ``acquire()`` start ``tools`` -> red."""
    await test_the_tools_target_never_falls_back_to_the_host(monkeypatch, tmp_path)
    assert _acquire_tool_callers() == []
    engine = (REPO / _ENGINE).read_text(encoding="utf-8")
    assert ".acquire_tool()" in engine, "the scan must see the one real caller"
    fake = tmp_path / "scan" / "apps" / "x"
    fake.mkdir(parents=True)
    (fake / "a.py").write_text("async def go(b):\n    await b.acquire_tool()\n",
                               encoding="utf-8")
    (fake / "b.py").write_text("x = 'acquire_tool'\n", encoding="utf-8")
    assert _acquire_tool_callers(tmp_path / "scan") == ["apps/x/a.py"]
