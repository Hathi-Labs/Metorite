"""Task 691 (HANDOFF H-281): no tool wrapper passes the whole environment.

The loader writes a tool wrapper into an agent repo's ``agents.py`` for each
new skill script (``acb_skills.loader._sync_new_skills``). Before WS-49 BH-1
the template gave the script the whole gateway env. A clone keeps such a
wrapper until it changes. The loader now upgrades it on each load, and the
import refuses a generated wrapper that it cannot upgrade.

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
from acb_skills import loader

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

# A generated wrapper that no known shape fits.
ODD = OLD_A.replace(
    '_env = {**_os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}',
    "_env = dict(_os.environ)",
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
def test_the_sync_upgrades_the_wrapper_and_keeps_every_other_byte(
    tmp_path: Path, git_calls: list[list[str]], newline: str
) -> None:
    agent_dir = _clone(tmp_path, OLD_A, newline=newline)
    before = (agent_dir / "agents.py").read_bytes()
    loader._sync_new_skills(agent_dir, SimpleNamespace())
    after = (agent_dir / "agents.py").read_bytes()

    old_line = b'    _env = {**_os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}'
    nl = newline.encode()
    new_lines = (
        b"    from acb_common.child_env import child_env as _child_env" + nl
        + b'    _env = _child_env(extra={"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})'
    )
    assert before.count(old_line) == 1
    assert after == before.replace(old_line, new_lines)
    assert not WHOLE_ENV.search(after.decode("utf-8").split("# ──")[1])
    # The hand-written function still reads os.environ: nobody touched it.
    assert b'return os.environ.get("HOME", "")' in after
    assert ["add", "agents.py"] in git_calls
    commit = next(c for c in git_calls if c[0] == "commit")
    assert "child_env" in commit[2]


def test_the_upgrade_keeps_the_wrappers_own_extra_values() -> None:
    text = HEAD + OLD_A.replace('"PYTHONIOENCODING": "utf-8"', '"MY_FLAG": "on"') + TAIL
    new, upgraded, refused = loader.upgrade_old_wrappers(text)
    assert upgraded == [("env_dump", "probe")] and refused == []
    assert '_env = _child_env(extra={"PYTHONUTF8": "1", "MY_FLAG": "on"})' in new


@pytest.mark.parametrize("wrapper", [OLD_B, OLD_B_FIRST], ids=["ea496f3a4", "ae2f1ece7"])
def test_the_upgrade_adds_env_to_a_run_with_none(wrapper: str) -> None:
    new, upgraded, refused = loader.upgrade_old_wrappers(HEAD + wrapper + TAIL)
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
    assert loader.upgrade_old_wrappers(synced.decode("utf-8")) == (synced.decode("utf-8"), [], [])


def test_the_upgrade_logs_the_agent_and_the_skill_and_no_value(
    tmp_path: Path, git_calls: list[list[str]], monkeypatch: pytest.MonkeyPatch, secret: None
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
    loader._sync_new_skills(agent_dir, SimpleNamespace())
    upgraded = [k for e, k in lines if e == "loader.wrapper_env_upgraded"]
    assert upgraded == [{"agent": agent_dir.name, "skill": "probe", "tool": "env_dump", "where": "clone"}]
    assert "fake-master-key-691" not in repr(lines)


# ── fail closed ─────────────────────────────────────────────────────────────


def test_a_failed_commit_still_starts_no_child_with_the_whole_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, secret: None
) -> None:
    """The commit fails, and the loader restores the old file. The import
    upgrades the wrapper in memory, so the child still gets child_env."""
    agent_dir = _clone(tmp_path, OLD_A)
    original = (agent_dir / "agents.py").read_bytes()

    def fake(args: list[str], **_kw: object) -> SimpleNamespace:
        if args[:2] == ["checkout", "--"]:
            (agent_dir / "agents.py").write_bytes(original)
        return SimpleNamespace(returncode=1 if args[0] == "commit" else 0, stdout="", stderr="")

    monkeypatch.setattr(loader, "_run_git", fake)
    loader._sync_new_skills(agent_dir, SimpleNamespace())
    assert (agent_dir / "agents.py").read_bytes() == original
    names = asyncio.run(_load_tools(agent_dir, "t691c")["env_dump"]()).split()
    assert SECRET not in names and "PATH" in names


def test_a_wrapper_no_shape_fits_is_refused_and_starts_nothing(
    tmp_path: Path, git_calls: list[list[str]], monkeypatch: pytest.MonkeyPatch, secret: None
) -> None:
    agent_dir = _clone(tmp_path, ODD)
    before = (agent_dir / "agents.py").read_bytes()
    loader._sync_new_skills(agent_dir, SimpleNamespace())
    # The disk keeps it: a person may have edited it.
    assert (agent_dir / "agents.py").read_bytes() == before
    assert git_calls == []

    started: list[object] = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: started.append(a))
    tools = _load_tools(agent_dir, "t691d")
    with pytest.raises(RuntimeError, match="This tool is off"):
        asyncio.run(tools["env_dump"]())
    assert started == []
    # The hand-written tool still loads and works.
    assert tools["hand_written"]() == __import__("os").environ.get("HOME", "")


def test_an_edited_docstring_does_not_hide_an_old_wrapper() -> None:
    """The docstring is the tool description, so a person may edit it. The
    signature and the alias import still mark the wrapper as generated."""
    edited = OLD_A.replace(
        '"""Run env_dump (probe). Pass CLI args as strings."""', '"""Dump the env names."""'
    )
    new, upgraded, refused = loader.upgrade_old_wrappers(HEAD + edited + TAIL)
    assert upgraded == [("env_dump", "?")] and refused == []
    assert "{**_os.environ" not in new


def test_the_banner_alone_does_not_make_a_wrapper_generated() -> None:
    """A person's function under the banner, with no ``asyncio as _a`` alias
    import, is not a generated wrapper."""
    own = OLD_A.replace(
        "    import asyncio as _a, os as _os, subprocess as _s, sys as _sys\n",
        "    import asyncio, os as _os, subprocess as _s, sys as _sys\n    _a = asyncio\n",
    )
    text = HEAD + own + TAIL
    assert loader.upgrade_old_wrappers(text) == (text, [], [])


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
    upgraded, ups, refused = loader.upgrade_old_wrappers(HEAD + wrapper + TAIL)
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
    new, upgraded, refused = loader.upgrade_old_wrappers(text)
    assert [t for t, _s in upgraded] == ["env_dump"] and refused == []
    # Only the wrapper changed: the rest of the file is byte for byte the same.
    assert new.startswith(HEAD) and new.endswith(TAIL)
    agent_dir = _clone(tmp_path, wrapper)
    loader._sync_new_skills(agent_dir, SimpleNamespace())
    assert any(c[0] == "commit" for c in git_calls)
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
    import ast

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
        fns = loader._generated_wrappers(ast.parse(HEAD + wrapper + TAIL))
        assert len(fns) == 1
        assert not loader._wrapper_is_safe(fns[0][0]), spawn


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


def test_a_failed_write_leaves_the_file_whole_and_no_stray_file(
    tmp_path: Path, git_calls: list[list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The disk write is atomic. A failure in the middle keeps the old bytes."""
    (tmp_path / "clone").mkdir()
    agent_dir = _clone(tmp_path / "clone", OLD_A)
    before = (agent_dir / "agents.py").read_bytes()

    def boom(_fd: int) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(loader.os, "fsync", boom)
    loader._sync_new_skills(agent_dir, SimpleNamespace())
    assert (agent_dir / "agents.py").read_bytes() == before
    assert not any(c[0] == "commit" for c in git_calls)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["clone"]
    assert sorted(p.name for p in agent_dir.iterdir()) == ["agents.py", "skills"]


def test_a_successful_write_keeps_the_file_mode(
    tmp_path: Path, git_calls: list[list[str]]
) -> None:
    agent_dir = _clone(tmp_path, OLD_A)
    path = agent_dir / "agents.py"
    path.chmod(0o640)
    loader._sync_new_skills(agent_dir, SimpleNamespace())
    assert b"_child_env(extra=" in path.read_bytes()
    assert path.stat().st_mode & 0o777 == 0o640


def test_a_symlinked_agents_file_is_never_written_through(
    tmp_path: Path, git_calls: list[list[str]], secret: None
) -> None:
    """A hostile repo can make ``agents.py`` a link to a file outside the
    clone. The disk upgrade must not write there. The gate still covers the
    import."""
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
    """``agents.py`` holds a change that nobody committed. The upgrade must
    not sweep it into a bot commit, and a failed commit must not discard it
    with ``git checkout``. The gate still covers the import."""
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
    monkeypatch.setattr(loader, "_refused_segment", lambda segment, *_a: segment)
    with pytest.raises(loader.AgentLoadError, match="child_env"):
        loader._safe_agents_source("probe", agent_dir / "agents.py")


_SAFE_A = OLD_A.replace(
    _A_ENV,
    "    from acb_common.child_env import child_env as _child_env\n    _env = _child_env()\n",
)
#: A generated wrapper that looks safe, or that no edit can fix. The check
#: must not trust it, so the tool is off at the import.
UNTRUSTED = {
    "an _env from the module": (
        "_env = dict(os.environ)\n" + _SAFE_A.replace("    _env = _child_env()\n", "")
    ),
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
def test_a_wrapper_the_check_cannot_trust_is_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    agent_dir = _clone(tmp_path, UNTRUSTED[case])
    started: list[object] = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: started.append(a))
    tools = _load_tools(agent_dir, "t691l")
    with pytest.raises(RuntimeError, match="This tool is off"):
        asyncio.run(tools["env_dump"]())
    assert started == []


def test_a_wrapper_in_a_module_level_block_is_upgraded(
    tmp_path: Path, secret: None
) -> None:
    """A person can put a wrapper under an ``if`` or a ``try``."""
    indented = "".join(f"    {line}\n" if line else "\n" for line in OLD_A.splitlines())
    wrapper = "\nif True:\n" + indented
    new, upgraded, refused = loader.upgrade_old_wrappers(HEAD + wrapper + TAIL)
    assert upgraded == [("env_dump", "probe")] and refused == []
    assert "        from acb_common.child_env import child_env as _child_env\n" in new
    names = asyncio.run(_load_tools(_clone(tmp_path, wrapper), "t691m")["env_dump"]()).split()
    assert SECRET not in names and "PATH" in names


def test_a_file_with_cr_line_breaks_is_upgraded_in_place() -> None:
    """Python breaks lines at a lone CR too, and so must the edit."""
    text = (HEAD + OLD_A + TAIL).replace("\n", "\r")
    new, upgraded, _refused = loader.upgrade_old_wrappers(text)
    assert upgraded == [("env_dump", "probe")]
    assert "\n" not in new and "\r    _env = _child_env(extra=" in new


@pytest.mark.parametrize(
    "text",
    ["x = 1\x00\nimport asyncio\n", "import asyncio\n" + "(" * 300 + ")" * 300 + "\n"],
    ids=["a null byte", "deep nesting"],
)
def test_a_file_the_parser_refuses_raises_no_new_error(text: str) -> None:
    """The upgrade never raises on bad source. The import fails on its own."""
    assert loader.upgrade_old_wrappers(text) == (text, [], [])


def test_a_bom_file_is_upgraded_and_keeps_its_bom(
    tmp_path: Path, git_calls: list[list[str]], secret: None
) -> None:
    """The importer strips a UTF-8 BOM, so the gate must too."""
    agent_dir = _clone(tmp_path, OLD_A)
    path = agent_dir / "agents.py"
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
    # The gate alone, before any sync: the child still gets child_env.
    names = asyncio.run(_load_tools(agent_dir, "t691e")["env_dump"]()).split()
    assert SECRET not in names and "PATH" in names
    loader._sync_new_skills(agent_dir, SimpleNamespace())
    after = path.read_bytes()
    assert after.startswith(b"\xef\xbb\xbf")
    assert b"{**_os.environ" not in after and b"_child_env(extra=" in after


# ── the fence (R7) ──────────────────────────────────────────────────────────


def test_the_template_passes_only_the_one_env(tmp_path: Path, git_calls: list[list[str]]) -> None:
    """Fails when the template goes back to an old line, or when its
    docstring changes so the upgrade can no longer see a generated wrapper."""
    agent_dir = _clone(tmp_path, "", tail=TAIL_NEW)
    loader._sync_new_skills(agent_dir, SimpleNamespace())
    text = (agent_dir / "agents.py").read_text(encoding="utf-8")
    block = text.split("# ── Auto-synced tools")[1]
    assert not WHOLE_ENV.search(block), "the wrapper template passes the whole env"
    import ast

    wrappers = loader._generated_wrappers(ast.parse(text))
    assert [(fn.name, skill) for fn, skill, _ in wrappers] == [("env_dump", "probe")]
    assert loader._wrapper_is_safe(wrappers[0][0])


def test_no_agent_dir_in_the_repo_holds_a_whole_env_wrapper() -> None:
    import ast

    files = sorted((REPO / "apps" / "agents").glob("**/agents.py"))
    assert files, "the scan sees no agents.py"
    bad: list[str] = []
    for path in files:
        text = path.read_text(encoding="utf-8")
        for fn, _skill, _first in loader._generated_wrappers(ast.parse(text)):
            segment = ast.get_source_segment(text, fn) or ""
            if WHOLE_ENV.search(segment) or not loader._wrapper_is_safe(fn):
                bad.append(f"{path.relative_to(REPO).as_posix()}:{fn.lineno} {fn.name}")
    assert not bad, bad
