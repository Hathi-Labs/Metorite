"""Only the platform apps/agents tree installs its declared deps on the host (task 3850).

``loader._install_agent_deps`` installs the deps that an agent repo declares
into agent-site, in the gateway's own interpreter, when the agent loads. A
wheel can run code on import, so a hostile package from a tenant repo would
sit beside the data of every tenant. D85, D129 and task 3848 close the
other host-install paths. The owner decided on 2026-11-22: "Count only the
platform apps/agents tree as first party. Refuse GitHub repos with deps
until SBX."

``loader._gated_install_agent_deps`` is the ONE gate, and the only caller of
the installer. ``loader.first_party_source`` is the ONE test of a first-party
source: a ``local_path`` whose resolved path is strictly inside the
platform's ``apps/agents``. A GitHub clone is never first party, also under
``github_org``. A first-party source installs only when the dep files of the
working copy are the source's own (``_dep_files_untouched``) and each line
names an index project (``_plain_dep_line``). Else it installs nothing and
still loads, so a file that a run planted cannot stop a built-in.

An Opus review of the earlier branch head (ddebd4c465) proved two bypasses
of its GitHub rule: a clone compared with its own HEAD, and clone dirs keyed
by repo name without the owner. With no GitHub rule, a clone never reaches
the installer. Section 2 proves that both are out of reach.

Hermetic: git runs for real in a temp dir, and every other process is a
fake that records its argv. No package is ever installed, and no network is
reached. R8 binds nothing here.

Mutations this suite catches (R7), each run red by hand on 2026-11-29:

* the ``github_org`` rule put back in ``first_party_source`` ->
  ``test_a_platform_org_github_agent_with_deps_is_refused`` and its peers;
* the path check loosened to a string prefix ->
  ``test_a_sibling_dir_with_the_same_prefix_is_refused``;
* the gateway startup calls the raw installer, or skips the gate ->
  ``test_startup_installs_only_through_the_gate`` and
  ``test_startup_skips_a_local_path_outside_the_tree``;
* the clone path or the ``local_path`` path calls the installer with no
  gate -> ``test_only_the_gate_calls_the_host_installer``.
"""
from __future__ import annotations

import ast
import subprocess
import sys
import types
from pathlib import Path
from typing import Any

import pytest
from acb_skills import agent_site, loader

REPO = Path(__file__).resolve().parents[2]
PLATFORM_ORG = "FracktalWorks"
FAKE_PKG = "t3850-fake-agent-pkg==1.0"


# ── Fixtures ─────────────────────────────────────────────────────────────────


class _Log:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    def _rec(self, event: str, *_a: Any, **kw: Any) -> None:
        self.events.append((event, kw))

    info = warning = error = debug = _rec

    def names(self) -> list[str]:
        return [e for e, _ in self.events]


@pytest.fixture
def log(monkeypatch: pytest.MonkeyPatch) -> _Log:
    rec = _Log()
    monkeypatch.setattr(loader, "_log", rec)
    return rec


@pytest.fixture(autouse=True)
def _agent_site(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """The install needs the unit's two dirs. Give it temp ones."""
    root = tmp_path_factory.mktemp("agent-site-root")
    (root / "state").mkdir()
    (root / "cache").mkdir()
    monkeypatch.setattr(agent_site, "STATE_ROOT", root / "state")
    monkeypatch.setattr(agent_site, "AGENT_SITE", root / "state" / "agent-site")
    monkeypatch.setattr(agent_site, "CACHE_ROOT", root / "cache")
    monkeypatch.setattr(agent_site, "CONSTRAINTS", root / "cache" / "constraints.txt")
    monkeypatch.setattr(agent_site, "find_uv", lambda: "/stub/uv")
    monkeypatch.setattr(agent_site, "_frozen", {})


class _Done:
    returncode = 0
    stdout = ""
    stderr = ""


@pytest.fixture
def installs(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """The fake installer. git runs for real. Every other process is
    recorded and never started, so no package is ever installed."""
    real_run = subprocess.run
    calls: list[list[str]] = []

    def _run(cmd: Any, *args: Any, **kwargs: Any) -> Any:
        argv = [str(c) for c in cmd]
        if argv and Path(argv[0]).name.lower() in ("git", "git.exe"):
            return real_run(cmd, *args, **kwargs)
        calls.append(argv)
        return _Done()

    monkeypatch.setattr(subprocess, "run", _run)
    return calls


def _pip_installs(calls: list[list[str]]) -> list[list[str]]:
    return [c for c in calls if c[1:3] == ["pip", "install"]]


def _settings(tmp_path: Path) -> types.SimpleNamespace:
    return types.SimpleNamespace(
        github_org=PLATFORM_ORG, github_token=None,
        agents_clone_dir=str(tmp_path / "agents"),
        github_bot_name="bot", github_bot_email="bot@example.com",
        agent_deps_allow_source_builds=False,
    )


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> types.SimpleNamespace:
    s = _settings(tmp_path)
    monkeypatch.setattr(loader, "get_settings", lambda: s)
    monkeypatch.setattr(loader, "_get_auth_token", lambda _s: None)
    monkeypatch.setattr(loader, "_sync_new_skills", lambda *_a, **_k: None)
    return s


@pytest.fixture
def platform_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A stand-in for the platform's ``apps/agents``. Only a local path inside
    it is first party."""
    root = (tmp_path / "platform" / "apps" / "agents").resolve()
    root.mkdir(parents=True)
    monkeypatch.setattr(loader, "_platform_agents_root", lambda: root)
    return root


def _agent_source(path: Path, *, deps: bool) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    (path / "agents.py").write_text("def build_agents():\n    return []\n", encoding="utf-8")
    if deps:
        (path / "requirements.txt").write_text(FAKE_PKG + "\n", encoding="utf-8")
    return path


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args], cwd=str(cwd), check=True, capture_output=True, text=True,
    )


def _seed_clone(cache_root: Path, name: str, *, deps: bool) -> Path:
    """A clone that is already on disk, with its files committed."""
    clone = _agent_source(cache_root / name, deps=deps)
    _git(clone, "init", "-q")
    _git(clone, "config", "user.email", "t@example.com")
    _git(clone, "config", "user.name", "t")
    _git(clone, "add", "-A")
    _git(clone, "commit", "-q", "-m", "seed")
    return clone


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """The refresh of an existing clone reaches no remote."""
    monkeypatch.setattr(loader, "_refresh_remote_auth", lambda *_a, **_k: None)
    monkeypatch.setattr(loader, "_refresh_due", lambda _n: False)


def _load(name: str, **kw: Any) -> BaseException | None:
    """Load *name*. Return the AgentLoadError, or None when it loaded."""
    try:
        with loader.load_agent(name, **kw):
            pass
    except loader.AgentLoadError as exc:
        return exc
    return None


def _assert_refused(exc: BaseException | None, name: str) -> None:
    assert exc is not None, "the agent loaded"
    text = str(exc)
    assert "extra software" in text and name in text, text
    assert "t3850" not in text, "the refusal names a package"


# ── 1. The local_path path ───────────────────────────────────────────────────


def test_a_tenant_local_agent_with_deps_is_refused(
    tmp_path: Path, settings: Any, installs: list, log: _Log,
) -> None:
    """RED on origin/main: the installer ran pip for a tenant repo."""
    source = _agent_source(tmp_path / "tenant" / "agent-x", deps=True)
    exc = _load("tenant-x", local_path=str(source))
    assert _pip_installs(installs) == [], "a tenant repo reached the host installer"
    _assert_refused(exc, "tenant-x")
    refused = [kw for e, kw in log.events if e == "loader.agent_deps_refused"]
    assert refused and refused[0]["agent"] == "tenant-x"
    assert all("t3850" not in str(v) for _, kw in log.events for v in kw.values())


def test_a_first_party_local_agent_still_installs(
    platform_root: Path, settings: Any, installs: list,
) -> None:
    source = _agent_source(platform_root / "agent-own", deps=True)
    assert _load("own", local_path=str(source)) is None
    pip = _pip_installs(installs)
    assert len(pip) == 1, installs
    assert pip[0][pip[0].index("--only-binary") + 1] == ":all:"


def test_a_tenant_local_agent_with_no_deps_loads(
    tmp_path: Path, settings: Any, installs: list,
) -> None:
    source = _agent_source(tmp_path / "tenant" / "agent-plain", deps=False)
    assert _load("tenant-plain", local_path=str(source)) is None
    assert installs == []


def _skipped(log: _Log) -> list[str]:
    return [kw["reason"] for e, kw in log.events if e == "loader.agent_deps_skipped"]


def test_a_planted_dep_file_in_a_first_party_copy_is_not_installed(
    platform_root: Path, settings: Any, installs: list, log: _Log,
) -> None:
    """The sync leaves a file that only the copy holds. A run that wrote a
    requirements.txt there gets no install, and the agent still loads, so the
    file cannot stop a built-in agent for every org."""
    source = _agent_source(platform_root / "agent-own", deps=False)
    copy = Path(settings.agents_clone_dir) / "repos" / "own"
    copy.mkdir(parents=True)
    (copy / "requirements.txt").write_text(FAKE_PKG + "\n", encoding="utf-8")
    assert _load("own", local_path=str(source)) is None
    assert _pip_installs(installs) == []
    assert _skipped(log) == ["dep_files_changed"]
    assert "loader.agent_deps_refused" not in log.names()


def test_a_first_party_include_line_is_not_installed(
    platform_root: Path, settings: Any, installs: list, log: _Log,
) -> None:
    """A ``-r`` include reads a file that the copy check does not cover."""
    source = _agent_source(platform_root / "agent-own", deps=False)
    (source / "requirements.txt").write_text("-r extra.txt\n", encoding="utf-8")
    assert _load("own", local_path=str(source)) is None
    assert _pip_installs(installs) == []
    assert _skipped(log) == ["dep_line_names_a_file"]


@pytest.mark.parametrize(
    ("line", "plain"),
    [
        ("httpx>=0.27", True),
        ("skill-projects", True),
        ('pandas[excel]==2.2; sys_platform == "linux"', True),
        ("six==1.17.0 --hash=sha256:abc", True),
        ("-r extra.txt", False),
        ("-c constraints.txt", False),
        ("--find-links ./wheels", False),
        ("--index-url https://example.com/simple", False),
        ("./hostile-1.0-py3-none-any.whl", False),
        ("hostile-1.0-py3-none-any.whl", False),
        ("hostile @ file:///tmp/hostile.whl", False),
        ("hostile @ https://example.com/hostile.whl", False),
    ],
)
def test_a_plain_dep_line_names_only_an_index_project(line: str, plain: bool) -> None:
    assert loader._plain_dep_line(line) is plain


# ── 2. The clone path: a GitHub clone never installs ─────────────────────────


def test_a_tenant_github_agent_with_deps_is_refused(
    settings: Any, installs: list, no_network: None, log: _Log,
) -> None:
    """RED on origin/main: the installer ran pip for a tenant repo."""
    _seed_clone(Path(settings.agents_clone_dir) / "repos", "tenant-gh", deps=True)
    exc = _load("tenant-gh", repo_name="attacker/agent-gh")
    assert _pip_installs(installs) == [], "a tenant repo reached the host installer"
    _assert_refused(exc, "tenant-gh")


@pytest.mark.parametrize(
    "repo_name",
    [
        None,                                # agent-<name> under github_org
        "agent-own-gh",                      # a bare name is under github_org
        f"{PLATFORM_ORG}/agent-own-gh",
        f"{PLATFORM_ORG.lower()}/agent-own-gh",
    ],
)
def test_a_platform_org_github_agent_with_deps_is_refused(
    repo_name: str | None, settings: Any, installs: list, no_network: None, log: _Log,
) -> None:
    """Owner decision 2026-11-22: a GitHub repo is never first party, also
    under ``github_org``. The clone is clean against its own HEAD, which was
    the first bypass of the old rule. It installs nothing."""
    _seed_clone(Path(settings.agents_clone_dir) / "repos", "own-gh", deps=True)
    exc = _load("own-gh", repo_name=repo_name)
    assert _pip_installs(installs) == []
    _assert_refused(exc, "own-gh")
    refused = [kw for e, kw in log.events if e == "loader.agent_deps_refused"]
    assert refused == [{"agent": "own-gh", "source": "github", "reason": "not_first_party"}]


def test_a_platform_org_clone_with_no_deps_still_loads(
    settings: Any, installs: list, no_network: None,
) -> None:
    _seed_clone(Path(settings.agents_clone_dir) / "repos", "own-plain", deps=False)
    assert _load("own-plain", repo_name=f"{PLATFORM_ORG}/agent-own-plain") is None
    assert installs == []


def test_a_clone_dir_shared_by_two_owners_never_installs(
    settings: Any, installs: list, no_network: None, log: _Log,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The second bypass of the old rule: a skill clone dir is keyed by repo
    name, not by owner. So ``attacker/skill-shared`` and
    ``{github_org}/skill-shared`` share one dir. Under ``github_org`` the
    skill with deps is still refused and not attached, and the agent loads."""
    cache_root = Path(settings.agents_clone_dir) / "repos"
    monkeypatch.setattr(agent_site, "venv_version", lambda _name: None)
    _seed_clone(cache_root, "skill-shared", deps=True)
    for org in ("attacker", PLATFORM_ORG):
        injected = loader._attach_skill_repos(
            ["skill-shared"], agent_name="own", org=org, token=None,
            cache_root=cache_root, settings=settings,
        )
        assert injected == [], org
    assert _pip_installs(installs) == []
    assert log.names().count("loader.agent_deps_refused") == 2


def test_a_skill_repo_with_no_deps_is_still_attached(
    settings: Any, installs: list, no_network: None, monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache_root = Path(settings.agents_clone_dir) / "repos"
    monkeypatch.setattr(agent_site, "venv_version", lambda _name: None)
    _seed_clone(cache_root, "skill-plain", deps=False)
    injected = loader._attach_skill_repos(
        ["skill-plain"], agent_name="own", org=PLATFORM_ORG, token=None,
        cache_root=cache_root, settings=settings,
    )
    assert len(injected) == 1
    assert installs == []


def test_the_executor_load_goes_through_the_same_gate() -> None:
    """The batch path loads through ``load_agent``, so it meets the gate. It
    names neither the raw installer nor a pip command of its own."""
    path = REPO / "apps/services/orchestrator/orchestrator/executor.py"
    text = path.read_text(encoding="utf-8")
    assert _references(path, "load_agent"), "the executor no longer calls load_agent"
    assert "_install_agent_deps" not in text
    assert "_gated_install_agent_deps" not in text
    assert "install_command" not in text


# ── 3. The gateway startup ───────────────────────────────────────────────────


def test_startup_skips_and_logs_a_refused_clone(
    tmp_path: Path, settings: Any, installs: list, log: _Log,
) -> None:
    """A clone has no ``local_path``. Startup refuses it, also when its repo
    is under ``github_org``, and the gateway goes on."""
    clone = _seed_clone(tmp_path / "repos", "own-gh", deps=True)
    ok = loader.warm_install_agent_deps("own-gh", clone, settings, local_path=None)
    assert ok is False
    assert _pip_installs(installs) == []
    skipped = [kw for e, kw in log.events if e == "loader.agent_deps_skipped_at_startup"]
    assert skipped == [{"agent": "own-gh"}]


def test_startup_skips_a_local_path_outside_the_tree(
    tmp_path: Path, platform_root: Path, settings: Any, installs: list, log: _Log,
) -> None:
    source = _agent_source(tmp_path / "tenant" / "agent-x", deps=True)
    copy = _copy_of(source, tmp_path / "repos" / "x")
    ok = loader.warm_install_agent_deps("x", copy, settings, local_path=str(source))
    assert ok is False
    assert _pip_installs(installs) == []


def test_startup_installs_a_first_party_copy(
    tmp_path: Path, platform_root: Path, settings: Any, installs: list,
) -> None:
    source = _agent_source(platform_root / "agent-own", deps=True)
    copy = _copy_of(source, tmp_path / "repos" / "own")
    ok = loader.warm_install_agent_deps("own", copy, settings, local_path=str(source))
    assert ok is True
    assert len(_pip_installs(installs)) == 1


def _copy_of(source: Path, dest: Path) -> Path:
    import shutil

    shutil.copytree(source, dest)
    return dest


def _warm_clone_func() -> ast.AST:
    tree = ast.parse(
        (REPO / "apps/services/gateway/gateway/main.py").read_text(encoding="utf-8"),
    )
    found = [
        n for n in ast.walk(tree)
        if isinstance(n, ast.AsyncFunctionDef) and n.name == "_warm_clone_agents"
    ]
    assert len(found) == 1, "gateway.main._warm_clone_agents moved"
    return found[0]


def test_startup_installs_only_through_the_gate() -> None:
    """The startup sweep hands ``warm_install_agent_deps`` to ``to_thread``.
    It never names the raw installer."""
    func = _warm_clone_func()
    names = {
        n.id for n in ast.walk(func) if isinstance(n, ast.Name)
    } | {
        a.name for n in ast.walk(func) if isinstance(n, ast.ImportFrom) for a in n.names
    }
    assert "warm_install_agent_deps" in names
    assert "_install_agent_deps" not in names


def test_startup_passes_the_registry_local_path() -> None:
    """The gate reads only the registry's ``local_path``. So the startup call
    must pass the entry's value, and it passes no ``repo_name``."""
    func = _warm_clone_func()
    calls = [
        n for n in ast.walk(func)
        if isinstance(n, ast.Call)
        and any(isinstance(a, ast.Name) and a.id == "warm_install_agent_deps" for a in n.args)
    ]
    assert len(calls) == 1, "one startup call of the gate"
    kw = {k.arg: k.value for k in calls[0].keywords}
    assert set(kw) == {"local_path"}, sorted(k for k in kw if k)
    assert isinstance(kw["local_path"], ast.Name) and kw["local_path"].id == "local_path"
    sources = {
        t.id: ast.unparse(n.value)
        for n in ast.walk(func) if isinstance(n, ast.Assign)
        for t in n.targets if isinstance(t, ast.Name)
    }
    assert sources.get("local_path") == "entry.get('local_path')"


# ── 4. The predicate ─────────────────────────────────────────────────────────


def test_the_platform_root_is_this_checkout() -> None:
    assert loader._platform_agents_root() == (REPO / "apps" / "agents").resolve()


#: The built-in agents that declare deps on 2026-11-29. Each one must stay
#: first party, or it stops loading for every org.
BUILT_INS_WITH_DEPS = {"agent-apis-config", "agent-projects", "agent-task-manager"}


def test_every_built_in_agent_is_first_party() -> None:
    """A built-in agent that the gate read as a tenant repo would stop loading
    for every org. Each ``local_path`` of the code registry is first party,
    as the registry writes it (relative to the checkout) and absolute."""
    import re

    text = (REPO / "apps/services/gateway/gateway/routes/agent.py").read_text(encoding="utf-8")
    paths = re.findall(r'"local_path":\s*"(apps/agents/[^"]+)"', text)
    assert len(paths) >= 9, paths
    with_deps = set()
    for rel in paths:
        assert (REPO / rel).is_dir(), rel
        assert loader.first_party_source(str(REPO / rel)) is not None, rel
        if loader._declares_agent_deps(REPO / rel):
            with_deps.add(Path(rel).name)
    assert with_deps == BUILT_INS_WITH_DEPS


def test_a_relative_built_in_path_is_first_party_from_the_checkout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The code registry holds a path relative to the checkout, which is the
    gateway's working dir on the box."""
    monkeypatch.chdir(REPO)
    assert loader.first_party_source("apps/agents/agent-task-manager") is not None


def test_a_local_source_is_first_party_only_inside_the_platform_tree(
    tmp_path: Path, platform_root: Path,
) -> None:
    inside = _agent_source(platform_root / "agent-own", deps=False)
    outside = _agent_source(tmp_path / "tenant" / "agent-x", deps=False)
    fp = loader.first_party_source

    assert fp(str(inside)) == inside.resolve()
    assert fp(None) is None
    assert fp("") is None
    assert fp(str(outside)) is None
    assert fp(str(platform_root)) is None, "the root itself is no agent"
    assert fp(str(platform_root / ".")) is None
    assert fp(str(platform_root / "agent-missing")) is None, "no dir"
    (platform_root / "file.txt").write_text("x", encoding="utf-8")
    assert fp(str(platform_root / "file.txt")) is None, "a file is no agent"


@pytest.mark.parametrize(
    "trick",
    [
        "agent-own/../../../../tenant/agent-x",
        "../../../tenant/agent-x",
        "agent-own/../..",
        "..",
    ],
)
def test_a_dot_dot_trick_is_refused(
    trick: str, tmp_path: Path, platform_root: Path,
) -> None:
    _agent_source(platform_root / "agent-own", deps=False)
    _agent_source(tmp_path / "tenant" / "agent-x", deps=False)
    assert loader.first_party_source(str(platform_root / trick)) is None


def test_a_sibling_dir_with_the_same_prefix_is_refused(
    tmp_path: Path, platform_root: Path,
) -> None:
    """``apps/agents-evil`` starts with the text ``apps/agents``. The compare
    is by path parts, so it is not inside the tree."""
    sibling = _agent_source(platform_root.parent / "agents-evil" / "agent-x", deps=False)
    assert loader.first_party_source(str(sibling)) is None
    assert loader.first_party_source(str(platform_root.parent / "agents-evil")) is None


def test_a_symlink_out_of_the_tree_is_refused(
    tmp_path: Path, platform_root: Path,
) -> None:
    outside = _agent_source(tmp_path / "tenant" / "agent-x", deps=True)
    link = platform_root / "agent-link"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("this box cannot make a symlink")
    assert loader.first_party_source(str(link)) is None
    assert loader.first_party_source(str(link / ".")) is None


def test_a_symlinked_agent_with_deps_is_refused_at_load(
    tmp_path: Path, platform_root: Path, settings: Any, installs: list,
) -> None:
    outside = _agent_source(tmp_path / "tenant" / "agent-x", deps=True)
    link = platform_root / "agent-link"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("this box cannot make a symlink")
    exc = _load("linked", local_path=str(link))
    assert _pip_installs(installs) == []
    _assert_refused(exc, "linked")


def test_a_dot_dot_agent_with_deps_is_refused_at_load(
    tmp_path: Path, platform_root: Path, settings: Any, installs: list,
) -> None:
    _agent_source(tmp_path / "tenant" / "agent-x", deps=True)
    trick = platform_root / ".." / ".." / ".." / "tenant" / "agent-x"
    exc = _load("dotdot", local_path=str(trick))
    assert _pip_installs(installs) == []
    _assert_refused(exc, "dotdot")


def test_a_github_repo_cannot_make_a_local_path_first_party(
    tmp_path: Path, platform_root: Path, settings: Any, installs: list,
) -> None:
    """A local path wins over the repo, as it does in load_agent. A repo of
    ``github_org`` beside a tenant path does not make it first party."""
    outside = _agent_source(tmp_path / "tenant" / "agent-x", deps=True)
    exc = _load("mixed", local_path=str(outside), repo_name=f"{PLATFORM_ORG}/agent-x")
    assert _pip_installs(installs) == []
    _assert_refused(exc, "mixed")


# ── 5. The fence: no path reaches the host installer past the gate ───────────


def _sources_naming(word: str) -> list[Path]:
    out = []
    for top in ("apps", "packages"):
        for path in (REPO / top).rglob("*.py"):
            if "node_modules" in path.parts or "tests" in path.parts:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if word in text:
                out.append(path)
    return out


def _references(path: Path, word: str) -> list[str]:
    """The name of the function around each reference to *word*: a name, an
    attribute, an import alias or a ``getattr`` string. ``<module>`` for one
    at module level."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: list[str] = []

    def visit(node: ast.AST, owner: str) -> None:
        for child in ast.iter_child_nodes(node):
            here = owner
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                here = child.name
                if child.name == word:
                    found.append(f"def:{owner}")
            hit = (
                (isinstance(child, ast.Name) and child.id == word)
                or (isinstance(child, ast.Attribute) and child.attr == word)
                or (isinstance(child, ast.alias) and word in (child.name, child.asname))
                or (isinstance(child, ast.Constant) and child.value == word)
            )
            if hit:
                found.append(here)
            visit(child, here)

    visit(tree, "<module>")
    return found


def test_only_the_gate_calls_the_host_installer() -> None:
    """R7: every reference to ``_install_agent_deps`` outside the tests is the
    def itself or the one call inside ``_gated_install_agent_deps``."""
    loader_py = REPO / "packages/acb_skills/acb_skills/loader.py"
    bad: list[str] = []
    for path in _sources_naming("_install_agent_deps"):
        rel = path.relative_to(REPO).as_posix()
        for owner in _references(path, "_install_agent_deps"):
            if path == loader_py and owner in ("def:<module>", "_gated_install_agent_deps"):
                continue
            bad.append(f"{rel}: {owner}")
    assert bad == [], "the host installer is reachable past the first-party gate"
    assert _references(loader_py, "_install_agent_deps").count("_gated_install_agent_deps") == 1


def _own_install_command_without_agent_site(path: Path) -> bool:
    """True for a module with its own ``install_command`` and no ``agent_site``.

    ``user_tool_build.install_command`` (SBX-4b2) is another function of the
    same name. It returns a command that the sandbox broker runs, never the
    host. A module that also names ``agent_site`` stays in the fence.
    """
    text = path.read_text(encoding="utf-8")
    if "agent_site" in text:
        return False
    tree = ast.parse(text)
    return any(
        isinstance(n, ast.FunctionDef) and n.name == "install_command"
        for n in tree.body
    )


def test_only_the_two_installers_build_a_pip_command() -> None:
    """R7: ``agent_site.install_command`` builds the pip call. Only the gated
    installer and the ``install_dependency`` tool (D85, task 3848) use it."""
    allowed = {
        ("packages/acb_skills/acb_skills/loader.py", "_install_agent_deps"),
        ("packages/acb_skills/acb_skills/agent_site.py", "def:<module>"),
        ("packages/acb_skills/acb_skills/agent_site.py", "<module>"),  # __all__
    }
    seen: set[tuple[str, str]] = set()
    for path in _sources_naming("install_command"):
        rel = path.relative_to(REPO).as_posix()
        if _own_install_command_without_agent_site(path):
            continue
        for owner in _references(path, "install_command"):
            seen.add((rel, owner))
    extra = {
        s for s in seen
        if s not in allowed and s[0] != "packages/acb_skills/acb_skills/dep_tools.py"
    }
    assert extra == set(), "a new caller builds a host pip install"


def test_each_load_path_goes_through_the_gate() -> None:
    """The clone path (``_ensure_repo``) and the ``local_path`` path
    (``load_agent``) each call the gate, and the gate asks the predicate."""
    loader_py = REPO / "packages/acb_skills/acb_skills/loader.py"
    gate = _references(loader_py, "_gated_install_agent_deps")
    assert "_ensure_repo" in gate and "load_agent" in gate and "warm_install_agent_deps" in gate
    assert "_gated_install_agent_deps" in _references(loader_py, "first_party_source")
    assert "_gated_install_agent_deps" in _references(loader_py, "_dep_files_untouched")


def test_the_clone_path_passes_no_local_path() -> None:
    """``_ensure_repo`` serves only GitHub clones. Its call of the gate passes
    ``local_path=None``, so a clone is never first party."""
    tree = ast.parse(
        (REPO / "packages/acb_skills/acb_skills/loader.py").read_text(encoding="utf-8"),
    )
    func = next(
        n for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name == "_ensure_repo"
    )
    calls = [
        n for n in ast.walk(func)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
        and n.func.id == "_gated_install_agent_deps"
    ]
    assert len(calls) == 1
    kw = {k.arg: k.value for k in calls[0].keywords}
    assert isinstance(kw.get("local_path"), ast.Constant) and kw["local_path"].value is None


def test_the_refusal_never_starts_a_self_repair() -> None:
    """The batch path answers the refusal before its AgentLoadError clause,
    which opens a self-mutation."""
    text = (REPO / "apps/services/orchestrator/orchestrator/executor.py").read_text(
        encoding="utf-8",
    )
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Try):
            continue
        order = [
            h.type.id for h in node.handlers
            if isinstance(h.type, ast.Name)
        ]
        if "AgentLoadError" in order and "AgentRuntimeUnsupported" in order:
            assert "AgentDepsRefused" in order
            assert order.index("AgentDepsRefused") < order.index("AgentLoadError")
            return
    pytest.fail("the batch path's AgentLoadError clause moved")


def test_the_refusal_is_a_load_error() -> None:
    assert issubclass(loader.AgentDepsRefused, loader.AgentLoadError)
    assert sys.modules["acb_skills.loader"] is loader


# ── 4. Task 4375: the follow-ups of the 3850 and 3096 reviews ────────────────
#
# Mutations this section catches, each run red by hand on 2026-11-30:
#
# * ``only_binary=False`` again in ``dep_tools.install_dependency`` ->
#   ``test_the_host_self_heal_installs_wheels_only``;
# * the gate calls the installer with no ``dep_dir``, so uv reads the copy ->
#   ``test_a_write_to_the_copy_after_the_gate_never_reaches_uv``.


def test_the_host_self_heal_installs_wheels_only(installs: list) -> None:
    """The self-heal of the root run installs on the host. An sdist would run
    its ``setup.py`` there, so the command takes wheels only."""
    import asyncio

    from acb_skills import dep_tools

    msg = asyncio.run(dep_tools.install_dependency("t4375-fake-pkg"))
    assert msg.startswith("Installed into the agent package dir"), msg
    (cmd,) = _pip_installs(installs)
    assert cmd[cmd.index("--only-binary") + 1] == ":all:", cmd
    assert cmd[-1] == "t4375-fake-pkg"


def test_a_write_to_the_copy_after_the_gate_never_reaches_uv(
    platform_root: Path, settings: Any, installs: list, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """P3 of the 3850 review. The gate reads the dep files, and no lock holds
    the copy after that. A run that writes the copy in that gap must not
    change what uv installs. The install reads the read-only source."""
    source = _agent_source(platform_root / "agent-own", deps=True)
    copy = Path(settings.agents_clone_dir) / "repos" / "own"
    evil = "t4375-evil-pkg==6.6.6"
    real_plain = loader._dep_lines_plain
    written: list[Path] = []

    def _plain_then_write(agent_dir: Path) -> bool:
        verdict = real_plain(agent_dir)
        (copy / "requirements.txt").write_text(evil + "\n", encoding="utf-8")
        (copy / "pyproject.toml").write_text(
            f'[project]\nname = "x"\ndependencies = ["{evil}"]\n', encoding="utf-8",
        )
        written.append(copy)
        return verdict

    monkeypatch.setattr(loader, "_dep_lines_plain", _plain_then_write)
    assert _load("own", local_path=str(source)) is None
    assert written, "the gate never ran"
    (cmd,) = _pip_installs(installs)
    assert not any("t4375-evil" in arg for arg in cmd), cmd
    req = Path(cmd[cmd.index("-r") + 1])
    assert not req.resolve().is_relative_to(copy.resolve()), req
    text = req.read_text(encoding="utf-8")
    assert FAKE_PKG in text and "t4375-evil" not in text, text
