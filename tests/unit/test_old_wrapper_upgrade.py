"""Task 691 (HANDOFF H-281): no tool wrapper passes the whole environment.

The loader writes a tool wrapper into an agent repo's ``agents.py`` for each
new skill script (``acb_skills.loader._sync_new_skills``). Before WS-49 BH-1
the template gave the script the whole gateway env. A clone keeps such a
wrapper until a person edits it. Nothing rewrites the clone (owner decision,
2026-11-29). The import gate (``loader._safe_agents_source`` and
``wrapper_env``) gives each spawn the ``child_env`` env in memory, or it turns
off the function that holds the spawn.

A test that runs a refused shape traps every spawn and exec of the test
process (``spawn_trap``). A broken gate then fails the test, and it never
replaces or leaves the pytest process.

The old shapes come from the git history of the template:

* Shape A (``b97ed0c5a`` to ``980c04a49^``):
  ``_env = {**_os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}``.
* Shape B (``ae2f1ece7``, ``ea496f3a4``): ``_s.run`` with no ``env=``, so the
  child inherits the whole env.

The fence (R7) at the end fails when the template, or a generated wrapper in
``apps/agents/**/agents.py``, passes ``os.environ`` whole.
"""
from __future__ import annotations

import asyncio
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from acb_skills import loader, wrapper_env

REPO = Path(__file__).resolve().parents[2]
SECRET = "ACB_MASTER_KEY"

# The hand-written part of the clone. It uses os.environ on purpose: the
# upgrade must never touch code that the generator did not write.
HEAD = '''"""A probe agent."""
import os


def hand_written(*args: str) -> str:
    """Run nothing (by hand). Pass CLI args as strings."""
    return os.environ.get("HOME", "")

'''
TAIL = '''

def build_agents():
    return [dict(tools=[hand_written, env_dump])]
'''
# The clone before the first sync: no wrapper, and no name of the script.
TAIL_NEW = TAIL.replace(", env_dump]", "]")

# Shape A, byte for byte as the template wrote it (b97ed0c5a .. 980c04a49^).
OLD_A = '''
# ── Auto-synced tools (added by CommandCenter) ──────────────────────────

async def env_dump(*args: str) -> str:
    """Run env_dump (probe). Pass CLI args as strings."""
    import asyncio as _a, os as _os, subprocess as _s, sys as _sys
    from pathlib import Path as _P
    _d = _P(__file__).parent.resolve()
    _cmd = [_sys.executable, "-X", "utf8", str(_d / "skills/probe/scripts/env_dump.py")] + list(args)
    _env = {**_os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    _r = await _a.to_thread(
        _s.run, _cmd, capture_output=True, encoding="utf-8", errors="replace",
        cwd=str(_d), env=_env,
    )
    if _r.returncode != 0:
        raise RuntimeError(_r.stderr[:500] or "Script exited non-zero")
    return _r.stdout or "(no output)"
'''

# Shape B, as ea496f3a4 wrote it. ae2f1ece7 differs only in ``_cmd``.
OLD_B = '''
async def env_dump(*args: str) -> str:
    """Run env_dump (probe). Pass CLI args as strings."""
    import asyncio as _a, subprocess as _s, sys as _sys
    from pathlib import Path as _P
    _d = _P(__file__).parent.resolve()
    _cmd = [_sys.executable, str(_d / "skills/probe/scripts/env_dump.py")] + list(args)
    _r = await _a.to_thread(_s.run, _cmd, capture_output=True, text=True, cwd=str(_d))
    if _r.returncode != 0:
        raise RuntimeError(_r.stderr[:500] or "Script exited non-zero")
    return _r.stdout or "(no output)"
'''
OLD_B_FIRST = OLD_B.replace(
    "import asyncio as _a, subprocess as _s, sys as _sys",
    "import asyncio as _a, subprocess as _s",
).replace('[_sys.executable, str(', '["python", str(')

# A generated wrapper whose env the check cannot prove: it comes from a call
# that the check cannot read.
ODD = OLD_A.replace(
    '_env = {**_os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}',
    "_env = _base_env()",
)

#: The literal ways to pass the whole env (task 691 fence).
WHOLE_ENV = re.compile(
    r"\{\*\*os\.environ|\{\*\*_os\.environ|env=os\.environ\b|env=_os\.environ\b"
    r"|os\.environ\.copy\(\)"
)


def _clone(tmp_path: Path, wrapper: str, *, newline: str = "\n", tail: str = TAIL) -> Path:
    scripts = tmp_path / "skills" / "probe" / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "env_dump.py").write_text(
        "import os\nprint(' '.join(sorted(os.environ)))\n", encoding="utf-8"
    )
    text = (HEAD + wrapper + tail).replace("\n", newline)
    (tmp_path / "agents.py").write_bytes(text.encode("utf-8"))
    return tmp_path


def _load_tools(agent_dir: Path, run_id: str) -> dict[str, object]:
    agent = loader.LoadedAgent(
        agent_name="probe", run_id=run_id, agent_dir=agent_dir,
        graph_module=None, injected_paths=[], module_name=f"_m_{run_id}",
    )
    try:
        built = agent.build_agents()
    finally:
        agent.cleanup()
        import sys

        sys.modules.pop(f"_agent_{run_id}_agents", None)
    return {t.__name__: t for t in built[0]["tools"]}


@pytest.fixture
def secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(SECRET, "fake-master-key-691")
    monkeypatch.setenv("BH1_CANARY_SECRET", "bh1canary")


#: Each call that can start, or become, another process. ``spawn_trap`` stubs
#: all of them for a test that runs a shape the gate must refuse.
_TRAPPED = {
    "os": ["system", "popen", "startfile", "posix_spawn", "posix_spawnp",
           "execl", "execle", "execlp", "execlpe", "execv", "execve", "execvp", "execvpe",
           "spawnl", "spawnle", "spawnlp", "spawnlpe", "spawnv", "spawnve", "spawnvp",
           "spawnvpe", "fork", "forkpty"],
    "subprocess": ["run", "Popen", "call", "check_call", "check_output", "getoutput",
                   "getstatusoutput"],
    "asyncio": ["create_subprocess_exec", "create_subprocess_shell"],
    "pty": ["spawn", "fork"],
}


class TrappedSpawn(Exception):
    """A refused shape reached a spawn: the gate is broken."""


@pytest.fixture(autouse=True)
def gate_mode(monkeypatch: pytest.MonkeyPatch) -> str:
    """The corpus runs in ``enforce`` mode. A shadow test sets ``shadow``."""
    monkeypatch.setattr(loader, "agent_env_gate_mode", lambda: "enforce", raising=False)
    return "enforce"


@pytest.fixture
def spawn_trap(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Stub each spawn and exec. A call records its name and raises, so the
    test fails, and the test process stays as it is."""
    import importlib

    started: list[str] = []
    for module_name, names in _TRAPPED.items():
        module = importlib.import_module(module_name)
        for name in names:
            if not hasattr(module, name):
                continue

            def trap(*_a: object, _n: str = f"{module_name}.{name}", **_k: object) -> None:
                started.append(_n)
                raise TrappedSpawn(_n)

            monkeypatch.setattr(module, name, trap)
    return started


@pytest.fixture
def git_calls(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    calls: list[list[str]] = []

    def fake(args: list[str], **_kw: object) -> SimpleNamespace:
        calls.append(list(args))
        # A clean work tree: ``git status --porcelain`` prints nothing.
        out = "" if args[0] == "status" else "abc123\n"
        return SimpleNamespace(returncode=0, stdout=out, stderr="")

    monkeypatch.setattr(loader, "_run_git", fake)
    monkeypatch.setattr(loader, "_register_sync_commit_async", lambda **_k: None)
    return calls


# ── the child gets only child_env's set ─────────────────────────────────────


def test_an_old_wrapper_in_a_clone_no_longer_leaks_the_env(tmp_path: Path, secret: None) -> None:
    """Red before task 691: the shape A wrapper gave the script every secret."""
    agent_dir = _clone(tmp_path, OLD_A)
    tools = _load_tools(agent_dir, "t691a")
    names = asyncio.run(tools["env_dump"]()).split()
    assert SECRET not in names
    assert "BH1_CANARY_SECRET" not in names
    assert "PATH" in names and "PYTHONUTF8" in names


def test_a_shape_b_wrapper_no_longer_leaks_the_env(tmp_path: Path, secret: None) -> None:
    agent_dir = _clone(tmp_path, OLD_B)
    names = asyncio.run(_load_tools(agent_dir, "t691b")["env_dump"]()).split()
    assert SECRET not in names
    assert "PATH" in names


# ── the upgrade on disk ─────────────────────────────────────────────────────


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_the_gate_upgrades_in_memory_and_keeps_every_other_byte(
    tmp_path: Path, git_calls: list[list[str]], newline: str
) -> None:
    agent_dir = _clone(tmp_path, OLD_A, newline=newline)
    before = (agent_dir / "agents.py").read_bytes()
    loader._sync_new_skills(agent_dir, SimpleNamespace())
    # The clone is never rewritten, and no bot commit runs.
    assert (agent_dir / "agents.py").read_bytes() == before
    assert git_calls == []
    after = loader._safe_agents_source("probe", agent_dir / "agents.py").encode("utf-8")

    old_line = b'    _env = {**_os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}'
    new_lines = (
        b"    from acb_common.child_env import child_env as _child_env\n"
        + b'    _env = _child_env(extra={"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})'
    )
    # The importer's decode turns each line break into LF.
    assert after == before.replace(b"\r\n", b"\n").replace(old_line, new_lines)
    assert not WHOLE_ENV.search(after.decode("utf-8").split("# ──")[1])
    # The hand-written function still reads os.environ: nobody touched it.
    assert b'return os.environ.get("HOME", "")' in after


def test_the_upgrade_keeps_the_wrappers_own_extra_values() -> None:
    text = HEAD + OLD_A.replace('"PYTHONIOENCODING": "utf-8"', '"MY_FLAG": "on"') + TAIL
    new, upgraded, refused = wrapper_env.upgrade_old_wrappers(text)
    assert upgraded == [("env_dump", "probe")] and refused == []
    assert '_env = _child_env(extra={"PYTHONUTF8": "1", "MY_FLAG": "on"})' in new


@pytest.mark.parametrize("wrapper", [OLD_B, OLD_B_FIRST], ids=["ea496f3a4", "ae2f1ece7"])
def test_the_upgrade_adds_env_to_a_run_with_none(wrapper: str) -> None:
    new, upgraded, refused = wrapper_env.upgrade_old_wrappers(HEAD + wrapper + TAIL)
    assert upgraded == [("env_dump", "probe")] and refused == []
    assert "cwd=str(_d), env=_child_env())" in new
    assert new.replace(
        "    from acb_common.child_env import child_env as _child_env\n", ""
    ).replace(", env=_child_env())", ")") == HEAD + wrapper + TAIL


def test_a_current_wrapper_and_hand_written_code_stay_the_same(
    tmp_path: Path, git_calls: list[list[str]]
) -> None:
    """A fresh sync writes the current template, and a second load changes nothing."""
    agent_dir = _clone(tmp_path, "", tail=TAIL_NEW)
    loader._sync_new_skills(agent_dir, SimpleNamespace())
    synced = (agent_dir / "agents.py").read_bytes()
    git_calls.clear()
    loader._sync_new_skills(agent_dir, SimpleNamespace())
    assert (agent_dir / "agents.py").read_bytes() == synced
    assert git_calls == []
    assert wrapper_env.upgrade_old_wrappers(synced.decode("utf-8")) == (synced.decode("utf-8"), [], [])


def test_the_upgrade_logs_the_agent_and_the_skill_and_no_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, secret: None
) -> None:
    lines: list[tuple[str, dict[str, object]]] = []
    monkeypatch.setattr(
        loader, "_log",
        SimpleNamespace(
            info=lambda e, **k: lines.append((e, k)),
            warning=lambda e, **k: lines.append((e, k)),
        ),
    )
    agent_dir = _clone(tmp_path, OLD_A)
    loader._safe_agents_source("probe", agent_dir / "agents.py")
    upgraded = [k for e, k in lines if e == "loader.wrapper_env_upgraded"]
    assert upgraded == [{"agent": "probe", "path": str(agent_dir / "agents.py"), "skill": "probe",
                         "tool": "env_dump", "where": "import"}]
    assert "fake-master-key-691" not in repr(lines)


# ── fail closed ─────────────────────────────────────────────────────────────


def test_the_sync_never_writes_or_commits_an_old_wrapper(
    tmp_path: Path, git_calls: list[list[str]], secret: None
) -> None:
    """Owner decision, 2026-11-29: the clone keeps its bytes. The gate alone
    gives the child the child_env set, on each load."""
    agent_dir = _clone(tmp_path, OLD_A)
    original = (agent_dir / "agents.py").read_bytes()
    for _ in range(2):
        loader._sync_new_skills(agent_dir, SimpleNamespace())
    assert (agent_dir / "agents.py").read_bytes() == original
    assert git_calls == []
    names = asyncio.run(_load_tools(agent_dir, "t691c")["env_dump"]()).split()
    assert SECRET not in names and "PATH" in names


def test_a_wrapper_no_shape_fits_is_refused_and_starts_nothing(
    tmp_path: Path, git_calls: list[list[str]], spawn_trap: list[str], secret: None
) -> None:
    agent_dir = _clone(tmp_path, ODD)
    before = (agent_dir / "agents.py").read_bytes()
    loader._sync_new_skills(agent_dir, SimpleNamespace())
    # The disk keeps it: a person may have edited it.
    assert (agent_dir / "agents.py").read_bytes() == before
    assert git_calls == []

    tools = _load_tools(agent_dir, "t691d")
    with pytest.raises(RuntimeError, match="This tool is off"):
        asyncio.run(tools["env_dump"]())
    assert spawn_trap == []
    # The hand-written tool still loads and works.
    assert tools["hand_written"]() == __import__("os").environ.get("HOME", "")


def test_an_edited_docstring_does_not_hide_an_old_wrapper() -> None:
    """The docstring is the tool description, so a person may edit it. The
    signature and the alias import still mark the wrapper as generated."""
    edited = OLD_A.replace(
        '"""Run env_dump (probe). Pass CLI args as strings."""', '"""Dump the env names."""'
    )
    new, upgraded, refused = wrapper_env.upgrade_old_wrappers(HEAD + edited + TAIL)
    assert upgraded == [("env_dump", "?")] and refused == []
    assert "{**_os.environ" not in new


def test_a_function_with_no_spawn_is_never_changed() -> None:
    """The alias import and ``os.environ`` alone do not make a wrapper. With
    no spawn, the function stays byte for byte, and it is never refused."""
    own = (
        "\nasync def env_probe(*args: str) -> str:\n"
        '    """Run env_probe (probe). Pass CLI args as strings."""\n'
        "    import asyncio as _a, os as _os\n"
        "    await _a.sleep(0)\n"
        '    return _os.environ.get("HOME", "") + str(dict(_os.environ))\n'
    )
    text = HEAD + own + TAIL
    assert wrapper_env.upgrade_old_wrappers(text, refuse=True) == (text, [], [])


# ── defects of the first two rounds (verifier, 2026-11-29) ──────────────────

#: An edit that a person or a mutation run can make to an old wrapper. Each
#: one hid the wrapper from the recogniser, and the script got the whole env.
EDITS_THAT_HID_A_WRAPPER = {
    "a statement before the alias import": (
        "    import asyncio as _a,",
        "    _log = None  # added by a person\n    import asyncio as _a,",
    ),
    "the imports split and reordered": (
        "    import asyncio as _a, os as _os, subprocess as _s, sys as _sys\n",
        "    import os as _os\n    import subprocess as _s\n    import sys as _sys\n"
        "    import asyncio as _a\n",
    ),
    "an edited return annotation": ("-> str:", '-> "str":'),
    "an added keyword parameter": ("(*args: str)", "(*args: str, **kw: str)"),
    "no docstring": ('    """Run env_dump (probe). Pass CLI args as strings."""\n', ""),
}


@pytest.mark.parametrize("edit", list(EDITS_THAT_HID_A_WRAPPER), ids=list(EDITS_THAT_HID_A_WRAPPER))
def test_an_edited_old_wrapper_is_still_seen(
    tmp_path: Path, secret: None, edit: str
) -> None:
    old, new = EDITS_THAT_HID_A_WRAPPER[edit]
    wrapper = OLD_A.replace(old, new)
    assert wrapper != OLD_A
    upgraded, ups, refused = wrapper_env.upgrade_old_wrappers(HEAD + wrapper + TAIL)
    assert [t for t, _s in ups] == ["env_dump"] and refused == []
    assert "{**_os.environ" not in upgraded
    names = asyncio.run(_load_tools(_clone(tmp_path, wrapper), "t691f")["env_dump"]()).split()
    assert SECRET not in names and "PATH" in names


#: A change of layout only: a formatter, a comment or tabs. Each one made the
#: line match fail, so the tool was off where an upgrade was safe.
_BLACK_ENV = (
    "    _env = {\n"
    "        **_os.environ,\n"
    '        "PYTHONUTF8": "1",\n'
    '        "PYTHONIOENCODING": "utf-8",\n'
    "    }\n"
)
_A_ENV = '    _env = {**_os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}\n'
_B_RUN = "    _r = await _a.to_thread(_s.run, _cmd, capture_output=True, text=True, cwd=str(_d))\n"
LAYOUTS = {
    "A over five lines": OLD_A.replace(_A_ENV, _BLACK_ENV),
    "A with a comment": OLD_A.replace(_A_ENV, _A_ENV.replace("}\n", "}  # keep UTF-8\n")),
    "A in single quotes": OLD_A.replace(_A_ENV, _A_ENV.replace('"', "'")),
    "A with tabs": OLD_A.replace("    ", "\t"),
    "B over three lines": OLD_B.replace(
        _B_RUN,
        "    _r = await _a.to_thread(\n"
        "        _s.run, _cmd, capture_output=True, text=True, cwd=str(_d),\n"
        "    )\n",
    ),
    "B with a comment": OLD_B.replace(_B_RUN, _B_RUN.replace("))\n", "))  # run it\n")),
    "B with a decorator": "\ndef deco(f):\n    return f\n\n@deco" + OLD_B,
}


@pytest.mark.parametrize("layout", list(LAYOUTS), ids=list(LAYOUTS))
def test_a_new_layout_of_an_old_wrapper_is_upgraded_not_refused(
    tmp_path: Path, git_calls: list[list[str]], secret: None, layout: str
) -> None:
    wrapper = LAYOUTS[layout]
    assert wrapper not in {OLD_A, OLD_B}
    text = HEAD + wrapper + TAIL
    new, upgraded, refused = wrapper_env.upgrade_old_wrappers(text)
    assert [t for t, _s in upgraded] == ["env_dump"] and refused == []
    # Only the wrapper changed: the rest of the file is byte for byte the same.
    assert new.startswith(HEAD) and new.endswith(TAIL)
    agent_dir = _clone(tmp_path, wrapper)
    loader._sync_new_skills(agent_dir, SimpleNamespace())
    assert git_calls == []  # the gate upgrades in memory, and the disk keeps its bytes
    # A refused tool raises here. An upgraded one runs with child_env.
    names = asyncio.run(_load_tools(agent_dir, "t691g")["env_dump"]()).split()
    assert SECRET not in names and "PATH" in names


def test_three_wrappers_in_one_file_each_get_their_own_outcome(
    tmp_path: Path, git_calls: list[list[str]], secret: None
) -> None:
    """Shape A and shape B are upgraded. The odd one is off at the import,
    and the hand-written tool still works."""
    wrappers = (
        OLD_A + OLD_B.replace("env_dump(", "env_b(")
        + ODD.replace("env_dump(", "env_odd(")
    )
    tail = TAIL.replace(", env_dump]", ", env_dump, env_b, env_odd]")
    agent_dir = _clone(tmp_path, wrappers, tail=tail)
    loader._sync_new_skills(agent_dir, SimpleNamespace())
    tools = _load_tools(agent_dir, "t691h")
    for name in ("env_dump", "env_b"):
        names = asyncio.run(tools[name]()).split()
        assert SECRET not in names and "PATH" in names
    with pytest.raises(RuntimeError, match="This tool is off"):
        asyncio.run(tools["env_odd"]())
    assert tools["hand_written"]() == __import__("os").environ.get("HOME", "")


def test_a_spawn_with_no_env_beside_a_safe_one_is_not_safe() -> None:
    """One safe ``_s.run`` must not hide a second spawn that inherits the env."""
    for spawn in (
        "    await _a.create_subprocess_exec(*_cmd)\n",
        "    _sys.modules['os'].system('env')\n",
        "    await _a.to_thread(_s.check_output, _cmd)\n",
    ):
        wrapper = OLD_A.replace(
            _A_ENV,
            "    from acb_common.child_env import child_env as _child_env\n"
            "    _env = _child_env()\n" + spawn,
        )
        text = HEAD + wrapper + TAIL
        assert [t for t, _r in wrapper_env.unsafe_spawns(text)] == ["env_dump"], spawn


def test_the_gate_keeps_the_files_own_future_flags(tmp_path: Path) -> None:
    """The import of the gate's text must not take the loader's own
    ``from __future__ import annotations``. A tool framework reads the
    annotations, and a string in place of a type breaks it."""
    tail = TAIL + "\n\ndef annotated(x: int) -> int:\n    return x\n"
    agent_dir = _clone(tmp_path, OLD_A, tail=tail)
    source = loader._safe_agents_source("probe", agent_dir / "agents.py")
    module = loader._import_module_file(
        agent_dir, "agents.py", module_name="_m_t691_future", source=source
    )
    import sys

    sys.modules.pop("_m_t691_future", None)
    assert module.annotated.__annotations__ == {"x": int, "return": int}


def test_the_import_runs_the_text_that_the_gate_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, secret: None
) -> None:
    """The file can change between the gate's read and the import, for
    example by an inbox reject. The import must run the text the gate checked."""
    agent_dir = _clone(tmp_path, "", tail=TAIL_NEW)
    real = loader._safe_agents_source
    swapped = (HEAD + OLD_A + TAIL).encode("utf-8")

    def gate_then_swap(name: str, path: Path) -> str | None:
        out = real(name, path)
        path.write_bytes(swapped)  # the old wrapper comes back after the check
        return out

    monkeypatch.setattr(loader, "_safe_agents_source", gate_then_swap)
    tools = _load_tools(agent_dir, "t691i")
    assert "env_dump" not in tools  # the checked text had no such tool


def test_a_symlinked_agents_file_is_never_written_through(
    tmp_path: Path, git_calls: list[list[str]], secret: None
) -> None:
    """A hostile repo can make ``agents.py`` a link to a file outside the
    clone. The sync of an old wrapper writes nothing there. The gate covers
    the import."""
    import os

    outside = tmp_path / "outside.py"
    outside.write_text(HEAD + OLD_A + TAIL, encoding="utf-8")
    agent_dir = tmp_path / "clone"
    agent_dir.mkdir()
    _clone(agent_dir, OLD_A)
    (agent_dir / "agents.py").unlink()
    os.symlink(outside, agent_dir / "agents.py")
    before = outside.read_bytes()
    loader._sync_new_skills(agent_dir, SimpleNamespace())
    assert outside.read_bytes() == before
    assert (agent_dir / "agents.py").is_symlink()
    assert not any(c[0] == "commit" for c in git_calls)
    names = asyncio.run(_load_tools(agent_dir, "t691j")["env_dump"]()).split()
    assert SECRET not in names and "PATH" in names


def test_an_uncommitted_edit_is_never_committed_or_discarded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, secret: None
) -> None:
    """``agents.py`` holds a change that nobody committed. The sync of an old
    wrapper runs no git, so it can neither commit nor discard that change.
    The gate covers the import."""
    calls: list[list[str]] = []

    def fake(args: list[str], **_kw: object) -> SimpleNamespace:
        calls.append(list(args))
        out = " M agents.py\n" if args[0] == "status" else ""
        return SimpleNamespace(returncode=0, stdout=out, stderr="")

    monkeypatch.setattr(loader, "_run_git", fake)
    monkeypatch.setattr(loader, "_register_sync_commit_async", lambda **_k: None)
    agent_dir = _clone(tmp_path, OLD_A)
    before = (agent_dir / "agents.py").read_bytes()
    loader._sync_new_skills(agent_dir, SimpleNamespace())
    assert (agent_dir / "agents.py").read_bytes() == before
    assert not any(c[0] in {"add", "commit", "checkout"} for c in calls)
    names = asyncio.run(_load_tools(agent_dir, "t691k")["env_dump"]()).split()
    assert SECRET not in names and "PATH" in names


def test_the_gate_refuses_the_agent_when_a_refusal_does_not_hold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The gate checks its own output. When an unsafe generated wrapper is
    still in the text, the whole agent fails to load, and nothing runs."""
    agent_dir = _clone(tmp_path, ODD)
    monkeypatch.setattr(wrapper_env, "_refused_segment", lambda segment, *_a: segment)
    with pytest.raises(loader.AgentLoadError, match="child_env"):
        loader._safe_agents_source("probe", agent_dir / "agents.py")


_SAFE_A = OLD_A.replace(
    _A_ENV,
    "    from acb_common.child_env import child_env as _child_env\n    _env = _child_env()\n",
)
#: A generated wrapper that looks safe, or that no edit can fix. The check
#: must not trust it, so the tool is off at the import.
UNTRUSTED = {
    "an _env from a call the check cannot read": ODD,
    "a rebound _child_env": _SAFE_A.replace(
        "    _env = _child_env()\n", "    _child_env = dict\n    _env = _child_env()\n"
    ),
    "a spawn with **kwargs": OLD_B.replace("cwd=str(_d))", "cwd=str(_d), **{})"),
    "a generator as the only argument": (
        "\nasync def env_dump(*args):\n    import asyncio as _a, subprocess as _s\n"
        "    _s.run(x for x in args)\n"
    ),
    "a one-line wrapper": (
        "\nasync def env_dump(*args: str) -> str: import asyncio as _a, os as _os, "
        "subprocess as _s; return _s.run(['env'], env=dict(_os.environ))\n"
    ),
}


@pytest.mark.parametrize("case", list(UNTRUSTED), ids=list(UNTRUSTED))
def test_a_wrapper_the_check_cannot_trust_is_refused(
    tmp_path: Path, spawn_trap: list[str], case: str
) -> None:
    agent_dir = _clone(tmp_path, UNTRUSTED[case])
    tools = _load_tools(agent_dir, "t691l")
    with pytest.raises(RuntimeError, match="This tool is off"):
        asyncio.run(tools["env_dump"]())
    assert spawn_trap == []


def test_a_wrapper_in_a_module_level_block_is_upgraded(
    tmp_path: Path, secret: None
) -> None:
    """A person can put a wrapper under an ``if`` or a ``try``."""
    indented = "".join(f"    {line}\n" if line else "\n" for line in OLD_A.splitlines())
    wrapper = "\nif True:\n" + indented
    new, upgraded, refused = wrapper_env.upgrade_old_wrappers(HEAD + wrapper + TAIL)
    assert upgraded == [("env_dump", "probe")] and refused == []
    assert "        from acb_common.child_env import child_env as _child_env\n" in new
    names = asyncio.run(_load_tools(_clone(tmp_path, wrapper), "t691m")["env_dump"]()).split()
    assert SECRET not in names and "PATH" in names


def test_a_file_with_cr_line_breaks_is_upgraded_in_place() -> None:
    """Python breaks lines at a lone CR too, and so must the edit."""
    text = (HEAD + OLD_A + TAIL).replace("\n", "\r")
    new, upgraded, _refused = wrapper_env.upgrade_old_wrappers(text)
    assert upgraded == [("env_dump", "probe")]
    assert "\n" not in new and "\r    _env = _child_env(extra=" in new


@pytest.mark.parametrize(
    "text",
    ["x = 1\x00\nimport asyncio\n", "import asyncio\n" + "(" * 300 + ")" * 300 + "\n"],
    ids=["a null byte", "deep nesting"],
)
def test_a_file_the_parser_refuses_raises_no_new_error(text: str) -> None:
    """The upgrade never raises on bad source. The import fails on its own."""
    assert wrapper_env.upgrade_old_wrappers(text) == (text, [], [])


def test_a_bom_file_is_upgraded_in_memory(
    tmp_path: Path, git_calls: list[list[str]], secret: None
) -> None:
    """The importer strips a UTF-8 BOM, so the gate must too."""
    agent_dir = _clone(tmp_path, OLD_A)
    path = agent_dir / "agents.py"
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
    before = path.read_bytes()
    names = asyncio.run(_load_tools(agent_dir, "t691e")["env_dump"]()).split()
    assert SECRET not in names and "PATH" in names
    loader._sync_new_skills(agent_dir, SimpleNamespace())
    assert path.read_bytes() == before


# ── round 4: the verifier's hidden shapes and the reviewer's false spawns ───

_A_IMPORT = "    import asyncio as _a, os as _os, subprocess as _s, sys as _sys\n"
_FN_A = OLD_A[OLD_A.index("async def"):]
_CLASS_A = "\nclass Probe:\n    @staticmethod\n" + "".join(
    f"    {line}\n" if line else "\n" for line in _FN_A.splitlines()
)

#: An old wrapper that the alias rule of round 3 did not see. Each one gave
#: the script the whole env on ``bceb3eb15``.
HIDDEN = {
    "import asyncio with no alias": OLD_A.replace(
        _A_IMPORT, "    import asyncio, os as _os, subprocess as _s, sys as _sys\n"
    ).replace("_a.to_thread", "asyncio.to_thread"),
    "asyncio as aio": OLD_A.replace("asyncio as _a", "asyncio as aio").replace(
        "_a.to_thread", "aio.to_thread"
    ),
    "from asyncio import to_thread": OLD_A.replace(
        _A_IMPORT, "    from asyncio import to_thread\n    import os as _os, subprocess as _s, sys as _sys\n"
    ).replace("await _a.to_thread", "await to_thread"),
    "the imports hoisted to module level": "\n" + _A_IMPORT.strip() + "\n" + OLD_A.replace(_A_IMPORT, ""),
    "a class staticmethod": _CLASS_A,
    "an alias of environ": OLD_A.replace(
        _A_IMPORT, _A_IMPORT + "    from os import environ as _E\n"
    ).replace("{**_os.environ,", "{**_E,"),
    "a copy of environ": OLD_A.replace(_A_ENV, "    _env = _os.environ.copy()\n"),
    "a module-level name bound from environ": (
        '\nimport os as _mos\nENV = {**_mos.environ, "PYTHONUTF8": "1"}\n'
        + OLD_A.replace(_A_ENV, "").replace("env=_env", "env=ENV")
    ),
    "env=None": OLD_A.replace(_A_ENV, "").replace("env=_env", "env=None"),
    "a hand-written sync spawn": (
        "\ndef env_dump(*args: str) -> str:\n"
        "    import os, subprocess, sys\n"
        "    from pathlib import Path\n"
        "    d = Path(__file__).parent.resolve()\n"
        "    script = str(d / 'skills/probe/scripts/env_dump.py')\n"
        "    return subprocess.run([sys.executable, script], capture_output=True,\n"
        "                          text=True, env=os.environ).stdout\n"
    ),
    "functools.partial with no env": OLD_B.replace(
        _B_RUN,
        "    import functools as _ft\n"
        "    _r = await _a.to_thread(_ft.partial(_s.run, _cmd, capture_output=True, text=True,"
        " cwd=str(_d)))\n",
    ),
}


def _env_names(tool: object) -> list[str]:
    out = tool()  # type: ignore[operator]
    if asyncio.iscoroutine(out):
        out = asyncio.run(out)
    return str(out).split()


@pytest.mark.parametrize("shape", list(HIDDEN), ids=list(HIDDEN))
def test_a_hidden_old_wrapper_gives_the_script_no_secret(
    tmp_path: Path, git_calls: list[list[str]], secret: None, shape: str
) -> None:
    """At the import the child gets only the child_env set. The sync never
    writes the clone."""
    tail = TAIL.replace(", env_dump]", ", Probe.env_dump]") if "class" in shape else TAIL
    wrapper = HIDDEN[shape]
    # The gate alone, before any disk upgrade.
    names = _env_names(_load_tools(_clone(tmp_path / "gate", wrapper, tail=tail), "t691n")["env_dump"])
    assert SECRET not in names and "BH1_CANARY_SECRET" not in names and "PATH" in names
    # The sync keeps the disk as it is. The gate's text has no unsafe spawn.
    agent_dir = _clone(tmp_path / "disk", wrapper, tail=tail)
    before = (agent_dir / "agents.py").read_bytes()
    loader._sync_new_skills(agent_dir, SimpleNamespace())
    assert (agent_dir / "agents.py").read_bytes() == before and git_calls == []
    text = loader._safe_agents_source("probe", agent_dir / "agents.py")
    assert wrapper_env.unsafe_spawns(text) == []
    assert "def hand_written" in text and 'return os.environ.get("HOME", "")' in text


#: A call that only looks like a spawn by its last name. None of them starts
#: a process, so the upgrade must add no ``env=``.
NOT_SPAWNS = {
    "a method run of another object": "    await other_agent.run(_cmd)\n",
    "a method call of a client": "    client.call(_cmd)\n",
    "an isinstance with _s.TimeoutExpired": "    isinstance(_r, _s.TimeoutExpired)\n",
    "the run of asyncio": "    _a.run(_d)\n",
    "to_thread of another run": "    await _a.to_thread(other_agent.run, _cmd)\n",
    "a partial of another call": "    _ft.partial(client.call, _cmd)\n",
}


@pytest.mark.parametrize("shape", list(NOT_SPAWNS), ids=list(NOT_SPAWNS))
def test_a_call_that_is_not_a_spawn_gets_no_env(shape: str) -> None:
    wrapper = _SAFE_A.replace(
        "    if _r.returncode", "    import functools as _ft\n" + NOT_SPAWNS[shape] + "    if _r.returncode"
    )
    text = HEAD + wrapper + TAIL
    assert wrapper_env.upgrade_old_wrappers(text, refuse=True) == (text, [], [])
    assert wrapper_env.unsafe_spawns(text) == []


#: A spawn that takes no ``env=``. An edit cannot fix it, so the function is
#: off, and the disk keeps it as it is.
NO_ENV_SPAWNS = {
    "os.system": "    _os.system('env')\n",
    "os.popen": "    _os.popen('env').read()\n",
    "subprocess.getoutput": "    _s.getoutput('env')\n",
    "os.execv": "    _os.execv(_sys.executable, [_sys.executable])\n",
    "os.spawnv": "    _os.spawnv(_os.P_WAIT, _sys.executable, [_sys.executable])\n",
    "run_in_executor of a run": "    await _a.get_running_loop().run_in_executor(None, _s.run, _cmd)\n",
    "a run kept in a list": "    _runners = [_s.run]\n",
    "an env that takes environ later": "    _env.update(_os.environ)\n",
}


@pytest.mark.parametrize("shape", list(NO_ENV_SPAWNS), ids=list(NO_ENV_SPAWNS))
def test_a_spawn_with_no_env_keyword_is_refused_not_rewritten(
    tmp_path: Path, git_calls: list[list[str]], spawn_trap: list[str], shape: str
) -> None:
    wrapper = _SAFE_A.replace("    _r = await", NO_ENV_SPAWNS[shape] + "    _r = await")
    text = HEAD + wrapper + TAIL
    new, upgraded, refused = wrapper_env.upgrade_old_wrappers(text)
    assert new == text and upgraded == [] and refused == [("env_dump", "probe")]
    agent_dir = _clone(tmp_path, wrapper)
    loader._sync_new_skills(agent_dir, SimpleNamespace())
    assert (agent_dir / "agents.py").read_text(encoding="utf-8") == text
    with pytest.raises(RuntimeError, match="This tool is off"):
        asyncio.run(_load_tools(agent_dir, "t691p")["env_dump"]())
    assert spawn_trap == []


def test_a_module_level_spawn_is_upgraded_or_the_agent_is_refused(tmp_path: Path) -> None:
    """Code at module level cannot take a stub. An upgrade fixes it, and a
    spawn with no env= keyword fails the whole load."""
    text = HEAD + "\nimport subprocess\nsubprocess.run(['true'])\n" + TAIL_NEW
    new, upgraded, refused = wrapper_env.upgrade_old_wrappers(text)
    assert upgraded == [("<module>", "?")] and refused == []
    assert "subprocess.run(['true'], env=_child_env())" in new
    assert wrapper_env.unsafe_spawns(new) == []
    agent_dir = _clone(tmp_path, "\nos.system('true')\n", tail=TAIL_NEW)
    with pytest.raises(loader.AgentLoadError, match="child_env"):
        loader._safe_agents_source("probe", agent_dir / "agents.py")


def test_the_gate_checks_each_set_of_bytes_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The checked text is kept by the SHA-256 of the bytes. New bytes are
    checked again, and the import still runs the checked text."""
    calls: list[str] = []
    real = wrapper_env.check

    def counting(text: str, **kw: bool) -> wrapper_env.GateResult:
        calls.append(text)
        return real(text, **kw)

    monkeypatch.setattr(wrapper_env, "check", counting)
    path = _clone(tmp_path, OLD_A) / "agents.py"
    first = loader._safe_agents_source("probe", path)
    assert loader._safe_agents_source("probe", path) == first
    assert len(calls) == 1 and "{**_os.environ" not in first
    path.write_bytes(path.read_bytes() + b"\n# changed\n")
    assert loader._safe_agents_source("probe", path).endswith("# changed\n")
    assert len(calls) == 2


# ── round 5: a partial of a spawn, loop spawns, and the loud fence ──────────

_PARTIAL_HEAD = (
    "\nimport asyncio as _asyncio, functools as _ft, os as _os2, subprocess as _sp, sys as _sys2\n"
    "from pathlib import Path as _Path\n"
    '_SCRIPT = str(_Path(__file__).parent.resolve() / "skills/probe/scripts/env_dump.py")\n'
    "P = _ft.partial(_sp.run, [_sys2.executable, _SCRIPT], capture_output=True, text=True)\n"
)
_FN_PARTIAL = (
    "\ndef env_dump(*args: str) -> str:\n"
    "    import functools, os, subprocess, sys\n"
    "    from pathlib import Path\n"
    "    script = str(Path(__file__).parent.resolve() / 'skills/probe/scripts/env_dump.py')\n"
    "    p = functools.partial(subprocess.run, [sys.executable, script],\n"
    "                          capture_output=True, text=True)\n"
    "    return p(env=os.environ).stdout\n"
)
#: A name bound to a partial of a spawn, then called with the whole env. On
#: ``6fc063204`` the call was no spawn, so the env passed, and the log still
#: said that the module was upgraded.
PARTIALS = {
    "module partial, env=os.environ": _PARTIAL_HEAD
    + "\ndef env_dump(*args: str) -> str:\n    return P(env=_os2.environ).stdout\n",
    "module partial, env=None": _PARTIAL_HEAD
    + "\ndef env_dump(*args: str) -> str:\n    return P(env=None).stdout\n",
    "module partial, through to_thread": _PARTIAL_HEAD
    + "\nasync def env_dump(*args: str) -> str:\n    return (await _asyncio.to_thread(P)).stdout\n",
    "function partial, env=os.environ": _FN_PARTIAL,
}


@pytest.mark.parametrize("shape", list(PARTIALS), ids=list(PARTIALS))
def test_a_call_of_a_partial_of_a_spawn_gets_child_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, secret: None, shape: str
) -> None:
    lines: list[tuple[str, dict[str, object]]] = []
    monkeypatch.setattr(
        loader, "_log",
        SimpleNamespace(info=lambda e, **k: lines.append((e, k)),
                        warning=lambda e, **k: lines.append((e, k))),
    )
    agent_dir = _clone(tmp_path, PARTIALS[shape])
    names = _env_names(_load_tools(agent_dir, "t691q")["env_dump"])
    assert SECRET not in names and "BH1_CANARY_SECRET" not in names and "PATH" in names
    # A unit that the log calls upgraded holds no unsafe spawn after the gate.
    text = loader._safe_agents_source("probe", agent_dir / "agents.py")
    assert wrapper_env.unsafe_spawns(text) == []
    assert any(e == "loader.wrapper_env_upgraded" and k["tool"] == "env_dump" for e, k in lines)


#: A spawn that the receiver rule of round 4 did not see, or a spawn module
#: that went where the check cannot follow.
ROUND5_REFUSED = {
    "loop.subprocess_exec": (
        "\nimport asyncio\n\nasync def go():\n    loop = asyncio.get_running_loop()\n"
        "    return await loop.subprocess_exec(lambda: None, 'env')\n"
    ),
    "loop.subprocess_shell": (
        "\nimport asyncio\n\nasync def go(loop):\n    return await loop.subprocess_shell(lambda: None, 'env')\n"
    ),
    "asyncio passed as a value": "\nimport asyncio\n\ndef go(f):\n    return f(asyncio)\n",
    "sys passed as a value": "\nimport sys\n\ndef go(f):\n    return f(sys)\n",
    "sys.modules.get of os": "\nimport sys\n\ndef go():\n    return sys.modules.get('os').system('env')\n",
    "a partial of os.system": "\nimport functools, os\n\ndef go():\n    p = functools.partial(os.system, 'env')\n    return p()\n",
}


@pytest.mark.parametrize("shape", list(ROUND5_REFUSED), ids=list(ROUND5_REFUSED))
def test_a_round5_spawn_shape_is_refused(shape: str) -> None:
    text = ROUND5_REFUSED[shape]
    new, upgraded, refused = wrapper_env.upgrade_old_wrappers(text, refuse=True)
    assert upgraded == [] and refused == [("go", "?")]
    assert WRAPPER_OFF in new and wrapper_env.unsafe_spawns(new) == []


WRAPPER_OFF = "This tool is off"

_GATE_OFF_PLUGIN = '''
import importlib.util
import os

import pytest

os.environ["T691_GATE_OFF"] = "1"


@pytest.fixture(autouse=True)
def _gate_off(monkeypatch):
    from acb_skills import loader

    monkeypatch.setattr(
        loader, "_safe_agents_source",
        lambda _name, path: importlib.util.decode_source(path.read_bytes()),
    )
'''


def test_a_broken_gate_fails_this_file_loudly(tmp_path: Path) -> None:
    """With the gate off, this file must end with a nonzero exit and a
    summary line. A refused shape that execs or spawns hits ``spawn_trap``,
    so it can never replace or leave the pytest process."""
    import os
    import sys

    if os.environ.get("T691_GATE_OFF"):
        pytest.skip("this is the child run")
    (tmp_path / "gate_off_691.py").write_text(_GATE_OFF_PLUGIN, encoding="utf-8")
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(tmp_path), env.get("PYTHONPATH")]))
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", str(Path(__file__)), "-q", "-p", "no:cacheprovider",
         "-p", "gate_off_691", "--basetemp", str(tmp_path / "bt")],
        cwd=REPO, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
        timeout=300, check=False,
    )
    out = proc.stdout + proc.stderr
    summary = [line for line in out.splitlines() if re.search(r"\d+ (failed|passed)", line)]
    assert proc.returncode == 1, out[-3000:]
    assert summary and re.search(r"\b\d+ failed\b", summary[-1]), out[-3000:]
    # The exec shapes reached the trap, and the run went on to its summary.
    assert "TrappedSpawn: os.execv" in out and "TrappedSpawn: os.spawnv" in out
    assert "test_a_spawn_with_no_env_keyword_is_refused_not_rewritten[os.execv]" in out


# ── round 6: an env name that takes the whole env after its binding ─────────

_ENV_TOOL_HEAD = (
    "\ndef env_dump(*args: str) -> str:\n"
    "    import os, subprocess, sys\n"
    "    from pathlib import Path\n"
    "    from acb_common.child_env import child_env\n"
    "    script = str(Path(__file__).parent.resolve() / 'skills/probe/scripts/env_dump.py')\n"
)
_ENV_TOOL_RUN = (
    "    return subprocess.run([sys.executable, script], capture_output=True, text=True,\n"
    "                          env=e).stdout\n"
)


def _env_tool(prep: str, env: str = "e") -> str:
    return _ENV_TOOL_HEAD + prep + _ENV_TOOL_RUN.replace("env=e)", f"env={env})")


#: A name bound to a safe value that takes the whole env later. On
#: ``aeb0d8fd2`` each one passed as safe, and the real child got every secret.
FILLED_LATER = {
    "a copy loop of items": _env_tool(
        "    e = {}\n    for k, v in os.environ.items():\n        e[k] = v\n"
    ),
    "a copy loop of names": _env_tool(
        "    e = {}\n    for k in os.environ:\n        e[k] = os.environ[k]\n"
    ),
    "setdefault in a loop": _env_tool(
        "    e = {}\n    for k, v in os.environ.items():\n        e.setdefault(k, v)\n"
    ),
    "__setitem__ in a loop": _env_tool(
        "    e = child_env()\n    for k, v in os.environ.items():\n        e.__setitem__(k, v)\n"
    ),
    "an update from a helper that copies environ": _env_tool(
        "    def base():\n        return dict(os.environ)\n    e = {}\n    e.update(base())\n"
    ),
    "a module dict that another function fills": (
        "\nE = {}\n\n\ndef _fill():\n    import os\n    E.update(os.environ)\n"
        + _ENV_TOOL_HEAD + "    _fill()\n    e = E\n" + _ENV_TOOL_RUN
    ),
    "an alias that takes environ": _env_tool(
        "    e = child_env()\n    f = e\n    f.update(os.environ)\n"
    ),
    "a bound update method": _env_tool("    e = child_env()\n    u = e.update\n    u(os.environ)\n"),
    "a helper that fills it": _env_tool(
        "    def fill(d):\n        d.update(os.environ)\n    e = {}\n    fill(e)\n"
    ),
    "an |= of environ": _env_tool("    e = child_env()\n    e |= os.environ\n"),
}


@pytest.mark.parametrize("shape", list(FILLED_LATER), ids=list(FILLED_LATER))
def test_an_env_that_takes_the_whole_env_later_is_refused(
    tmp_path: Path, secret: None, shape: str
) -> None:
    """A real load and a real call. Before the fix the real child printed the
    secret names. Now the tool is off, and no child starts."""
    wrapper = FILLED_LATER[shape]
    _new, upgraded, refused = wrapper_env.upgrade_old_wrappers(HEAD + wrapper + TAIL, refuse=True)
    assert upgraded == [] and refused == [("env_dump", "?")]
    tool = _load_tools(_clone(tmp_path, wrapper), "t691r")["env_dump"]
    try:
        out = str(tool())  # type: ignore[operator]
    except RuntimeError as exc:
        assert WRAPPER_OFF in str(exc)
        out = ""
    assert SECRET not in out and "BH1_CANARY_SECRET" not in out
    with pytest.raises(RuntimeError, match=WRAPPER_OFF):
        tool()  # type: ignore[operator]


#: Code that the round 6 analysis proved safe. The allowlist turns it off by
#: design (owner decision, 2026-11-29): a child_env name may be set once and
#: used for nothing but env=. This is the cost of the allowlist, and a
#: hand-written helper can be off for it.
REFUSED_BY_DESIGN = {
    "a constant item": _env_tool("    e = child_env()\n    e['PYTHONUTF8'] = '1'\n"),
    "an update of a literal": _env_tool("    e = child_env()\n    e.update({'A691': '1'})\n"),
    "an update by keyword": _env_tool("    e = child_env()\n    e.update(C691='1')\n"),
    "one read of PATH": _env_tool("    e = child_env()\n    e['PATH'] = os.environ['PATH']\n"),
    "a setdefault of a constant": _env_tool("    e = child_env()\n    e.setdefault('B691', '1')\n"),
    "a pop": _env_tool("    e = child_env()\n    e.pop('LANG', None)\n"),
    "a literal env": _env_tool("", env="{'PATH': os.environ['PATH']}"),
    "docker_env": _env_tool("    from acb_common.child_env import docker_env\n", env="docker_env()"),
    "an f-string extra": _env_tool("", env="child_env(extra={'X': f'{os.sep}x'})"),
    "a variable extra": _env_tool("    x = {'A691': '1'}\n", env="child_env(extra=x)"),
    "a **kw extra": _env_tool("    kw = {'extra': {'A691': '1'}}\n", env="child_env(**kw)"),
    "a name set twice": _env_tool("    e = child_env()\n    if args:\n        e = child_env()\n"),
    "a name that is also returned": (
        _env_tool("    e = child_env()\n").replace(".stdout\n", ".stdout + str(len(e))\n")
    ),
    "a name of the module": "\nfrom acb_common.child_env import child_env as _ce\n_E = _ce()\n"
    + _env_tool("", env="_E"),
}


@pytest.mark.parametrize("shape", list(REFUSED_BY_DESIGN), ids=list(REFUSED_BY_DESIGN))
def test_a_shape_off_the_allowlist_is_refused_by_design(
    tmp_path: Path, secret: None, shape: str
) -> None:
    wrapper = REFUSED_BY_DESIGN[shape]
    assert wrapper_env.upgrade_old_wrappers(HEAD + wrapper + TAIL, refuse=True)[1:] == (
        [], [("env_dump", "?")]
    )
    with pytest.raises(RuntimeError, match=WRAPPER_OFF):
        _load_tools(_clone(tmp_path, wrapper), "t691u")["env_dump"]()  # type: ignore[operator]


#: A spawn on the allowlist. It stays byte for byte, and its child gets only
#: the change that it asks for.
ALLOWED = {
    "child_env() at the spawn": (_env_tool("", env="child_env()"), "PATH"),
    "child_env(extra=...) at the spawn": (
        _env_tool("", env="child_env(extra={'A691': '1'})"), "A691"
    ),
    "one read of PATH in extra": (
        _env_tool("    e = child_env(extra={'PATH': os.environ['PATH']})\n"), "PATH"
    ),
    "os.getenv and get in extra": (
        _env_tool("", env="child_env(extra={'B691': os.getenv('HOME', ''), "
                  "'C691': os.environ.get('HOME', '')})"),
        "C691",
    ),
    "an alias of child_env": (
        _env_tool("    from acb_common.child_env import child_env as _ce\n", env="_ce()"), "PATH"
    ),
    "one name for two spawns": (
        _env_tool("    e = child_env(extra={'D691': '1'})\n"
                  "    subprocess.run([sys.executable, '-c', ''], env=e)\n"),
        "D691",
    ),
}


@pytest.mark.parametrize("shape", list(ALLOWED), ids=list(ALLOWED))
def test_a_spawn_on_the_allowlist_runs_with_only_its_change(
    tmp_path: Path, secret: None, shape: str
) -> None:
    wrapper, marker = ALLOWED[shape]
    text = HEAD + wrapper + TAIL
    assert wrapper_env.upgrade_old_wrappers(text, refuse=True) == (text, [], [])
    names = str(_load_tools(_clone(tmp_path, wrapper), "t691v")["env_dump"]()).split()  # type: ignore[operator]
    assert marker in names and SECRET not in names and "BH1_CANARY_SECRET" not in names


#: The verifier's shapes against round 6. Each one passed as safe there, and
#: the real child got every secret.
VERIFIER_ROUND6 = {
    "a name passed as env= to a helper": (
        "\ndef _fill(env):\n    import os\n    env.update(os.environ)\n"
        + _env_tool("    e = child_env()\n    _fill(env=e)\n")
    ),
    "a loop-filled extra": _env_tool(
        "    x = {}\n    for k, v in os.environ.items():\n        x[k] = v\n",
        env="child_env(extra=x)",
    ),
    "a getter as extra": (
        "\ndef _extra():\n    import os\n    return dict(os.environ)\n"
        + _env_tool("", env="child_env(extra=_extra())")
    ),
    "two star imports": (
        "\nfrom os import *\nfrom subprocess import *\n"
        "\ndef env_dump(*args: str) -> str:\n"
        "    import sys\n"
        "    from pathlib import Path\n"
        "    script = str(Path(__file__).parent.resolve() / 'skills/probe/scripts/env_dump.py')\n"
        "    return run([sys.executable, script], capture_output=True, text=True).stdout\n"
    ),
}


@pytest.mark.parametrize("shape", list(VERIFIER_ROUND6), ids=list(VERIFIER_ROUND6))
def test_a_verifier_round6_shape_is_refused(tmp_path: Path, secret: None, shape: str) -> None:
    """A real load and a real call: the tool is off, and no child got a secret."""
    wrapper = VERIFIER_ROUND6[shape]
    assert wrapper_env.upgrade_old_wrappers(HEAD + wrapper + TAIL, refuse=True)[1:] == (
        [], [("env_dump", "?")]
    )
    tool = _load_tools(_clone(tmp_path, wrapper), "t691w")["env_dump"]
    try:
        out = str(tool())  # type: ignore[operator]
    except RuntimeError as exc:
        assert WRAPPER_OFF in str(exc)
        out = ""
    assert SECRET not in out and "BH1_CANARY_SECRET" not in out
    with pytest.raises(RuntimeError, match=WRAPPER_OFF):
        tool()  # type: ignore[operator]


def test_exec_or_eval_with_no_spawn_is_never_changed() -> None:
    """The reviewer: exec and eval alone reach no spawn with the function's
    own text, so the function stays. Beside a spawn, the function is off."""
    text = "\nimport os\n\ndef calc(expr):\n    return eval(expr)\n\nHOME = os.sep\n"
    assert wrapper_env.upgrade_old_wrappers(text, refuse=True) == (text, [], [])
    # A function whose own text reaches a spawn module is off with exec.
    reach = "\nimport os\n\ndef calc(expr):\n    return eval(expr) + len(os.sep)\n"
    assert wrapper_env.upgrade_old_wrappers(reach, refuse=True)[2] == [("calc", "?")]
    beside = "\nimport subprocess\n\ndef go(code):\n    exec(code)\n    subprocess.run(['true'])\n"
    assert wrapper_env.upgrade_old_wrappers(beside, refuse=True)[2] == [("go", "?")]


def test_the_eleven_in_repo_agents_stay_byte_for_byte() -> None:
    files = sorted((REPO / "apps" / "agents").glob("**/agents.py"))
    assert len(files) >= 11
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert wrapper_env.upgrade_old_wrappers(text, refuse=True) == (text, [], []), path


# ── round 8: shadow first, enforce later (owner decision, 2026-11-30) ───────


def test_the_gate_mode_has_one_reader_and_shadow_is_the_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from acb_common import settings as acb_settings

    assert acb_settings.Settings.model_fields["agent_env_gate"].default == "shadow"
    read = acb_settings.agent_env_gate_mode
    assert read(SimpleNamespace(agent_env_gate="shadow")) == "shadow"  # type: ignore[arg-type]
    assert read(SimpleNamespace(agent_env_gate=" ENFORCE ")) == "enforce"  # type: ignore[arg-type]
    warned: list[dict[str, object]] = []
    import acb_common

    monkeypatch.setattr(acb_common, "get_logger", lambda _n: SimpleNamespace(
        warning=lambda e, **k: warned.append({"event": e, **k})))
    monkeypatch.setattr(acb_settings, "_agent_env_gate_warned", set())
    for _ in range(2):
        assert read(SimpleNamespace(agent_env_gate="enforec")) == "shadow"  # type: ignore[arg-type]
    assert [w["event"] for w in warned] == ["settings.agent_env_gate_unknown"]

    class Broken:
        @property
        def agent_env_gate(self) -> str:
            raise RuntimeError("no settings")

    assert read(Broken()) == "shadow"  # type: ignore[arg-type]
    # The env var reaches the reader through Settings.
    monkeypatch.setenv("AGENT_ENV_GATE", "enforce")
    assert read(acb_settings.Settings()) == "enforce"


@pytest.fixture
def shadow(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict[str, object]]]:
    """Shadow mode, with the log lines of the gate."""
    monkeypatch.setattr(loader, "agent_env_gate_mode", lambda: "shadow", raising=False)
    lines: list[tuple[str, dict[str, object]]] = []
    monkeypatch.setattr(loader, "_log", SimpleNamespace(
        info=lambda e, **k: lines.append((e, k)), warning=lambda e, **k: lines.append((e, k))))
    return lines


#: Each shape that enforce mode turns off. Shadow leaves each one as it is.
OFF_THE_ALLOWLIST = {
    **{f"by design: {k}": v for k, v in REFUSED_BY_DESIGN.items()},
    **{f"verifier: {k}": v for k, v in VERIFIER_ROUND6.items()},
    **{f"filled later: {k}": v for k, v in FILLED_LATER.items()},
    "no shape fits": ODD,
    "os.system": _SAFE_A.replace("    _r = await", "    _os.system('env')\n    _r = await"),
}


@pytest.mark.parametrize("shape", list(OFF_THE_ALLOWLIST), ids=list(OFF_THE_ALLOWLIST))
def test_shadow_keeps_a_shape_off_the_allowlist_byte_for_byte_and_logs_it(
    tmp_path: Path, shadow: list[tuple[str, dict[str, object]]], shape: str
) -> None:
    path = _clone(tmp_path, OFF_THE_ALLOWLIST[shape]) / "agents.py"
    assert loader._safe_agents_source("probe", path) == path.read_text(encoding="utf-8")
    would = [k for e, k in shadow if e == "loader.wrapper_would_refuse"]
    assert len(would) == 1 and not any(e == "loader.wrapper_refused" for e, _k in shadow)
    line = path.read_text(encoding="utf-8").splitlines()[int(would[0]["line"]) - 1]  # type: ignore[call-overload]
    assert would[0]["tool"] == "env_dump" and would[0]["path"] == str(path)
    assert line.lstrip().startswith(("def env_dump", "async def env_dump")) and would[0]["reason"]


def test_shadow_never_refuses_the_whole_agent(
    tmp_path: Path, shadow: list[tuple[str, dict[str, object]]]
) -> None:
    path = _clone(tmp_path, "\nos.system('true')\n", tail=TAIL_NEW) / "agents.py"
    text = path.read_text(encoding="utf-8")
    assert loader._safe_agents_source("probe", path) == text
    would = [k for e, k in shadow if e == "loader.wrapper_would_refuse"]
    assert [(k["tool"], k["line"]) for k in would] == [
        ("<module>", text.splitlines().index("os.system('true')") + 1)
    ]


#: The old template shapes and the known whole-env forms: shadow upgrades them.
SHADOW_UPGRADES = {
    "shape A": OLD_A, "shape B": OLD_B,
    **{f"hidden: {k}": v for k, v in HIDDEN.items() if k != "a hand-written sync spawn"},
}


@pytest.mark.parametrize("shape", list(SHADOW_UPGRADES), ids=list(SHADOW_UPGRADES))
def test_shadow_still_upgrades_an_old_wrapper_and_the_child_gets_no_secret(
    tmp_path: Path, shadow: list[tuple[str, dict[str, object]]], secret: None, shape: str
) -> None:
    tail = TAIL.replace(", env_dump]", ", Probe.env_dump]") if "class" in shape else TAIL
    agent_dir = _clone(tmp_path, SHADOW_UPGRADES[shape], tail=tail)
    names = _env_names(_load_tools(agent_dir, "t691x")["env_dump"])
    assert SECRET not in names and "BH1_CANARY_SECRET" not in names and "PATH" in names
    assert any(e == "loader.wrapper_env_upgraded" for e, _k in shadow)
    assert not any(e == "loader.wrapper_would_refuse" for e, _k in shadow)


def test_shadow_runs_a_refused_by_design_tool_as_it_is(
    tmp_path: Path, shadow: list[tuple[str, dict[str, object]]], secret: None
) -> None:
    """A safe tool that the allowlist turns off keeps working in shadow."""
    agent_dir = _clone(tmp_path, REFUSED_BY_DESIGN["a constant item"])
    names = str(_load_tools(agent_dir, "t691y")["env_dump"]()).split()  # type: ignore[operator]
    assert "PYTHONUTF8" in names and SECRET not in names


def test_the_cache_keys_on_the_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = _clone(tmp_path, ODD) / "agents.py"
    monkeypatch.setattr(loader, "agent_env_gate_mode", lambda: "shadow")
    assert loader._safe_agents_source("probe", path) == path.read_text(encoding="utf-8")
    monkeypatch.setattr(loader, "agent_env_gate_mode", lambda: "enforce")
    assert WRAPPER_OFF in loader._safe_agents_source("probe", path)
    monkeypatch.setattr(loader, "agent_env_gate_mode", lambda: "shadow")
    assert WRAPPER_OFF not in loader._safe_agents_source("probe", path)


#: F2: anyio and pexpect start a process, and each one takes env=.
OTHER_SPAWNS = {
    "anyio.run_process": "import anyio\n\nasync def go(c):\n    return await anyio.run_process(c{env})\n",
    "anyio.open_process": (
        "from anyio import open_process\n\nasync def go(c):\n    return await open_process(c{env})\n"
    ),
    "pexpect.run": "import pexpect\n\ndef go(c):\n    return pexpect.run(c{env})\n",
    "pexpect.spawn": "import pexpect as px\n\ndef go(c):\n    return px.spawn(c{env})\n",
}


@pytest.mark.parametrize("spawn", list(OTHER_SPAWNS), ids=list(OTHER_SPAWNS))
def test_anyio_and_pexpect_spawns_get_child_env(spawn: str) -> None:
    head = "import os\nfrom acb_common.child_env import child_env\n"
    bare = head + OTHER_SPAWNS[spawn].format(env="")
    new, upgraded, refused = wrapper_env.upgrade_old_wrappers(bare, refuse=True)
    assert upgraded == [("go", "?")] and refused == [] and "c, env=_child_env())" in new
    whole = head + OTHER_SPAWNS[spawn].format(env=", env=os.environ")
    assert wrapper_env.upgrade_old_wrappers(whole, refuse=True)[1] == [("go", "?")]
    allowed = head + OTHER_SPAWNS[spawn].format(env=", env=child_env()")
    assert wrapper_env.upgrade_old_wrappers(allowed, refuse=True) == (allowed, [], [])


def test_the_canonical_template_passes_the_gate_in_enforce_mode() -> None:
    """``agent_repo_compatibility.md`` §3 is what a person copies. Its Python
    block must pass the allowlist, and the check must see its spawn."""
    guide = (REPO / "project-docs" / "agent_repo_compatibility.md").read_text(encoding="utf-8")
    section = guide.split("## 3. `agents.py` — Canonical Template", 1)[1]
    block = section.split("```python\n", 1)[1].split("\n```", 1)[0] + "\n"
    assert "env=child_env()" in block and "os.environ.copy()" not in block
    assert wrapper_env.check(block, refuse=True) == wrapper_env.GateResult(block, [], [])
    assert [t for t, _r in wrapper_env.unsafe_spawns(block.replace("env=child_env()", "env=None"))] == ["_run"]


# ── round 9: shadow rewrites only the auto-sync wrappers ────────────────────

#: An auto-sync wrapper with a hand edit. One mark of the template is enough,
#: so both modes still upgrade it.
AUTO_SYNC = {
    "shape A": OLD_A,
    "shape B": OLD_B,
    "an edited docstring, the alias kept": OLD_A.replace(
        '"""Run env_dump (probe). Pass CLI args as strings."""', '"""Dump the env names."""'
    ),
    "an edited alias, the docstring kept": HIDDEN["asyncio as aio"],
    "a class staticmethod": HIDDEN["a class staticmethod"],
}


@pytest.mark.parametrize("mode", ["shadow", "enforce"])
@pytest.mark.parametrize("shape", list(AUTO_SYNC), ids=list(AUTO_SYNC))
def test_an_auto_sync_wrapper_is_upgraded_in_both_modes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, secret: None, shape: str, mode: str
) -> None:
    monkeypatch.setattr(loader, "agent_env_gate_mode", lambda: mode, raising=False)
    tail = TAIL.replace(", env_dump]", ", Probe.env_dump]") if "class" in shape else TAIL
    agent_dir = _clone(tmp_path, AUTO_SYNC[shape], tail=tail)
    text = loader._safe_agents_source("probe", agent_dir / "agents.py")
    assert wrapper_env.unsafe_spawns(text) == []
    names = _env_names(_load_tools(agent_dir, f"t691z{mode}")["env_dump"])
    assert SECRET not in names and "BH1_CANARY_SECRET" not in names and "PATH" in names


#: The verifier's shapes for round 8: a name that takes a key after its copy.
#: An upgrade to child_env would lose that key, so enforce refuses them.
LATER_KEY = {
    "a copy with a later key": _env_tool(
        "    e = os.environ.copy()\n    e['PYTHONPATH'] = '/x691'\n"
    ),
    "a copy and an update": _env_tool("    e = os.environ.copy()\n    e.update({'A691': '1'})\n"),
    "a module ENV with a later key": (
        "\nimport os as _o2\nENV = dict(_o2.environ)\nENV['A691'] = '1'\n" + _env_tool("", env="ENV")
    ),
    "an auto-sync wrapper with a later key": OLD_A.replace(
        "    _r = await", "    _env['PYTHONPATH'] = '/x691'\n    _r = await"
    ),
}


@pytest.mark.parametrize("shape", list(LATER_KEY), ids=list(LATER_KEY))
def test_enforce_refuses_a_name_with_a_later_key(
    tmp_path: Path, secret: None, shape: str
) -> None:
    wrapper = LATER_KEY[shape]
    assert wrapper_env.upgrade_old_wrappers(HEAD + wrapper + TAIL, refuse=True)[1:] == (
        [], [("env_dump", wrapper_env.check(HEAD + wrapper + TAIL).refused[0].skill)]
    )
    with pytest.raises(RuntimeError, match=WRAPPER_OFF):
        _env_names(_load_tools(_clone(tmp_path, wrapper), "t691aa")["env_dump"])


#: Each shape that shadow leaves byte for byte. It is not an auto-sync
#: wrapper, or no upgrade fits it. The real child runs as it does today.
SHADOW_UNCHANGED = {
    **{f"later key: {k}": v for k, v in LATER_KEY.items()},
    "a hand-written spawn with env=os.environ": HIDDEN["a hand-written sync spawn"],
    "a hand-written spawn with no env=": _env_tool("", env="None").replace(",\n                          env=None)", ")"),
    "a hand-written spawn with env=None": _env_tool("", env="None"),
    "a hand-written copy of os.environ": _env_tool("", env="os.environ.copy()"),
    "a module partial with env=os.environ": PARTIALS["module partial, env=os.environ"],
    "an auto-sync wrapper with both marks gone": OLD_A.replace(
        '"""Run env_dump (probe). Pass CLI args as strings."""', '"""Dump the env names."""'
    ).replace("asyncio as _a", "asyncio as aio").replace("_a.to_thread", "aio.to_thread"),
}


@pytest.mark.parametrize("shape", list(SHADOW_UNCHANGED), ids=list(SHADOW_UNCHANGED))
def test_shadow_leaves_a_shape_as_it_is_and_logs_it(
    tmp_path: Path, shadow: list[tuple[str, dict[str, object]]], secret: None, shape: str
) -> None:
    """A real load and a real call in shadow. The text is byte for byte, the
    gate logs one would-refuse line, and the child runs as it does today."""
    agent_dir = _clone(tmp_path, SHADOW_UNCHANGED[shape])
    path = agent_dir / "agents.py"
    assert loader._safe_agents_source("probe", path) == path.read_text(encoding="utf-8")
    would = [k for e, k in shadow if e == "loader.wrapper_would_refuse"]
    # One line for each function with an issue: the tool, and the module
    # code of a partial when there is one.
    assert ("env_dump", str(path)) in [(k["tool"], k["path"]) for k in would]
    assert {k["tool"] for k in would} <= {"env_dump", "<module>"}
    assert not any(e == "loader.wrapper_env_upgraded" for e, _k in shadow)
    # The function runs as it is: the child gets the env that the code gives.
    names = _env_names(_load_tools(agent_dir, "t691ab")["env_dump"])
    assert "PATH" in names and SECRET in names


# ── the fence (R7) ──────────────────────────────────────────────────────────


def test_the_template_passes_only_the_one_env(tmp_path: Path, git_calls: list[list[str]]) -> None:
    """Fails when the template goes back to an old line, or when it starts a
    process that the check cannot see."""
    agent_dir = _clone(tmp_path, "", tail=TAIL_NEW)
    loader._sync_new_skills(agent_dir, SimpleNamespace())
    text = (agent_dir / "agents.py").read_text(encoding="utf-8")
    block = text.split("# ── Auto-synced tools")[1]
    assert not WHOLE_ENV.search(block), "the wrapper template passes the whole env"
    assert wrapper_env.unsafe_spawns(text) == []
    # The check sees the spawn: with no env, the same text is unsafe.
    assert [t for t, _r in wrapper_env.unsafe_spawns(text.replace("env=_env", "env=None"))] == [
        "env_dump"
    ]


def test_no_agent_dir_in_the_repo_holds_a_whole_env_wrapper() -> None:
    files = sorted((REPO / "apps" / "agents").glob("**/agents.py"))
    assert files, "the scan sees no agents.py"
    bad: list[str] = []
    for path in files:
        text = path.read_text(encoding="utf-8")
        for tool, reason in wrapper_env.unsafe_spawns(text):
            bad.append(f"{path.relative_to(REPO).as_posix()} {tool}: {reason}")
    assert not bad, bad


#: A form of the whole env that a hand-written spawn can use. Each one must
#: keep its own extras after the upgrade.
WHOLE_ENV_FORMS = {
    "dict(os.environ, X=)": ("dict(os.environ, X='1')", "_child_env(extra={'X': '1'})"),
    "os.environ | {}": ("os.environ | {'X': '1'}", "_child_env(extra={'X': '1'})"),
    "{**os.environ}": ("{**os.environ, 'X': '1'}", "_child_env(extra={'X': '1'})"),
    "os.environ.copy()": ("os.environ.copy()", "_child_env()"),
}


@pytest.mark.parametrize("form", list(WHOLE_ENV_FORMS), ids=list(WHOLE_ENV_FORMS))
def test_a_whole_env_form_keeps_its_extras(form: str) -> None:
    old, new = WHOLE_ENV_FORMS[form]
    text = f"\nimport os, subprocess\n\ndef go(c):\n    return subprocess.run(c, env={old})\n"
    out, upgraded, refused = wrapper_env.upgrade_old_wrappers(text)
    assert upgraded == [("go", "?")] and refused == []
    assert f"subprocess.run(c, env={new})" in out


def test_a_class_attribute_alias_of_a_spawn_is_refused() -> None:
    """``self.<name>`` is out of the resolver's reach, so the alias in a class
    body fails closed. Code at module level fails the whole load."""
    text = (
        "\nimport subprocess\n\nclass T:\n    r = subprocess.run\n\n"
        "    def go(self, c):\n        return self.r(c)\n"
    )
    assert wrapper_env.upgrade_old_wrappers(text, refuse=True)[2] == [("<module>", "?")]
    assert wrapper_env.unsafe_spawns(text)


@pytest.mark.parametrize(
    "prep",
    [
        "    e = child_env()\n    (f := e).update(os.environ)\n",
        "    e = child_env()\n    exec('e.update(os.environ)')\n",
        "    e = child_env()\n    eval('e.update(os.environ)')\n",
    ],
    ids=["a walrus alias", "exec of a string", "eval of a string"],
)
def test_a_walrus_or_code_in_a_string_is_refused(
    tmp_path: Path, secret: None, prep: str
) -> None:
    wrapper = _env_tool(prep)
    assert wrapper_env.upgrade_old_wrappers(HEAD + wrapper + TAIL, refuse=True)[2] == [("env_dump", "?")]
    with pytest.raises(RuntimeError, match=WRAPPER_OFF):
        _load_tools(_clone(tmp_path, wrapper), "t691t")["env_dump"]()  # type: ignore[operator]
