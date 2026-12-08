"""Local first (task 5594, DEVX-LOCAL): the model router, the profiles, the
fast restart and the proof robot of ``scripts/dev_up.sh``.

R7 fences:

* **The key never goes on argv or into a log.** ``dev_up.sh`` passes only the
  PATH of the key file. ``run_model_router.py`` reads the key, puts it in its
  own environment, gives LiteLLM an argv with no key, and masks the key in
  each line it prints. A mutation that puts the key on argv, in the env of the
  launch, or in a log line → red.
* **A profile turns on only local switches.** A held (outbound) name, a secret
  name and any shape other than ``*_ORGS=*``, ``TOOL_PACKS`` and
  ``NEXT_PUBLIC_*=1`` is refused. Each name of the studio profile is a real
  setting, so a typo is red.
* **Windows starts the gateway with no reload**, because uvicorn's reload hangs
  there. Elsewhere the reload has a shutdown limit.

Hermetic: no Docker, no database, no LiteLLM and no network.
"""
from __future__ import annotations

import importlib.util
import io
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "dev_up.sh"
BODY = SCRIPT.read_text(encoding="utf-8")
RUNNER = ROOT / "scripts" / "dev_up" / "run_model_router.py"
PROFILES = ROOT / "scripts" / "dev_up" / "profiles"
REGISTRY = (ROOT / "packages/acb_common/acb_common/flag_registry.py").read_text(encoding="utf-8")
SETTINGS = (ROOT / "packages/acb_common/acb_common/settings.py").read_text(encoding="utf-8")
PROOF = ROOT / "scripts" / "local_proof" / "proof.cjs"
WEB_SRC = ROOT / "workbench" / "control_plane" / "src"

KEY = "fake-test-key-5594-never-print-me"


def _bash() -> str | None:
    if os.name == "nt":
        git_bash = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Git/bin/bash.exe"
        return str(git_bash) if git_bash.is_file() else None
    return shutil.which("bash")


_BASH = _bash()
needs_bash = pytest.mark.skipif(_BASH is None, reason="needs bash")


def _function(name: str) -> str:
    start = BODY.index(f"\n{name}() {{") + 1
    return BODY[start:BODY.index("\n}\n", start) + 3]


def _line_function(name: str) -> str:
    match = re.search(rf"^{name}\(\)\s+\{{.*\}}$", BODY, re.MULTILINE)
    return match.group(0) if match else _function(name)


def _key_file(tmp_path: Path, text: str | None = None) -> Path:
    f = tmp_path / "llm.env"
    f.write_text(text if text is not None else f"# my key\nexport GEMINI_API_KEY='{KEY}'\n",
                 encoding="utf-8")
    f.chmod(0o600)
    return f


def _run(repo: Path, *args: str, extra: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    env = {**os.environ, "DEV_UP_REPO": repo.as_posix(),
           "PROD_COPY_DIR": (repo / "no-copies").as_posix()}
    for name in ("DEV_UP_FLAGS_HOST", "DEV_UP_TOOL_PACKS", "DEV_UP_TOOL_BUILD",
                 "DEV_UP_PROFILE_DIR", "DEV_MODEL_KEY_FILE", "GEMINI_API_KEY",
                 "ANTHROPIC_API_KEY"):
        env.pop(name, None)
    env.update(extra or {})
    return subprocess.run([_BASH, SCRIPT.as_posix(), *args], capture_output=True, text=True,
                          encoding="utf-8", timeout=60, env=env)


def _sections(stdout: str) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    section = ""
    for line in stdout.splitlines():
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            out[section] = {}
        elif "=" in line and section:
            name, value = line.split("=", 1)
            out[section][name] = value
    return out


def _runner():
    spec = importlib.util.spec_from_file_location("dev_model_runner_5594", RUNNER)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ── The key ─────────────────────────────────────────────────────────────────

class TestKeyFile:
    def test_only_the_two_key_names_are_read(self, tmp_path):
        runner = _runner()
        f = _key_file(tmp_path, "GEMINI_API_KEY=\"g-1234567890\"\nexport ANTHROPIC_API_KEY=a-1234567890\n"
                                "OPENAI_API_KEY=o-1234567890\nPATH=/evil\n# GEMINI_API_KEY=x\n")
        assert runner.read_keys(f) == {"GEMINI_API_KEY": "g-1234567890",
                                       "ANTHROPIC_API_KEY": "a-1234567890"}
        assert runner.provider_for(runner.read_keys(f)) == "gemini"
        assert runner.provider_for({"ANTHROPIC_API_KEY": "a"}) == "anthropic"
        assert runner.read_keys(tmp_path / "missing.env") == {}

    def test_the_redacted_stream_masks_each_key(self):
        runner = _runner()
        buf = io.StringIO()
        out = runner.Redacted(buf, [KEY, "short"])
        out.write(f"POST with key={KEY} ok short")
        assert KEY not in buf.getvalue()
        assert "key=*** ok" in buf.getvalue()

    def test_the_router_argv_holds_no_key(self):
        """Mutation: add the key to ``router_argv`` → red."""
        args = _runner().router_argv(Path("model_router.yaml"), "8450")
        assert args == ["litellm", "--config", "model_router.yaml", "--host", "127.0.0.1",
                        "--port", "8450"]

    def test_a_full_start_keeps_the_key_out_of_argv_and_out_of_the_log(self, tmp_path):
        """The runner with a fake LiteLLM that prints its argv and the key (a
        leaky log line). The key reaches LiteLLM's environment, and no output
        shows it. Mutation: drop the Redacted wrap, or put the key on argv → red."""
        fake = tmp_path / "fake"
        (fake / "litellm" / "proxy").mkdir(parents=True)
        (fake / "litellm" / "__init__.py").write_text("", encoding="utf-8")
        (fake / "litellm" / "proxy" / "__init__.py").write_text("", encoding="utf-8")
        (fake / "litellm" / "proxy" / "proxy_cli.py").write_text(
            "import os, sys\n"
            "def run_server():\n"
            "    print('ARGV', sys.argv)\n"
            "    print('ENV-HAS-KEY', os.environ.get('GEMINI_API_KEY') is not None)\n"
            "    print('leaky log line', os.environ.get('GEMINI_API_KEY'), file=sys.stderr)\n",
            encoding="utf-8")
        env = {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": fake.as_posix(),
               "DEV_MODEL_KEY_FILE": _key_file(tmp_path).as_posix(), "DEV_MODEL_PORT": "8471",
               "HOME": tmp_path.as_posix(), "PYTHONUTF8": "1"}
        res = subprocess.run([sys.executable, RUNNER.as_posix()], capture_output=True, text=True,
                             encoding="utf-8", timeout=60, env=env)
        assert res.returncode == 0, res.stderr
        assert "ENV-HAS-KEY True" in res.stdout
        assert "'--port', '8471'" in res.stdout
        assert "leaky log line ***" in res.stderr
        assert KEY not in res.stdout + res.stderr
        # The patch of task 5552 fails open when LiteLLM has no Gemini class.
        assert "the Gemini 4 patch: unavailable" in res.stdout

    def test_no_key_file_is_a_clear_refusal(self, tmp_path):
        env = {"PATH": os.environ.get("PATH", ""), "HOME": tmp_path.as_posix(),
               "DEV_MODEL_KEY_FILE": (tmp_path / "none.env").as_posix()}
        res = subprocess.run([sys.executable, RUNNER.as_posix(), "--dry-run"], capture_output=True,
                             text=True, encoding="utf-8", timeout=60, env=env)
        assert res.returncode == 2
        assert "GEMINI_API_KEY=<your key>" in res.stderr

    def test_the_runner_reuses_the_one_gemini4_patch(self):
        """The runner loads customer_console/litellm_gemini4.py, the one copy
        (task 5552). A second copy of the regex here is a second seam → red."""
        text = RUNNER.read_text(encoding="utf-8")
        assert "customer_console/litellm_gemini4.py" in text
        assert "_is_gemini_3_or_newer" not in text
        assert _runner().PATCH.is_file()


@needs_bash
class TestDevUpModel:
    def test_print_env_names_the_key_file_and_never_the_key(self, tmp_path):
        f = _key_file(tmp_path)
        res = _run(tmp_path / "repo", "--print-env", "--model",
                   extra={"DEV_MODEL_KEY_FILE": f.as_posix()})
        assert res.returncode == 0, res.stderr
        env = _sections(res.stdout)
        assert env["gateway"]["LITELLM_BASE_URL"] == "http://127.0.0.1:8450"
        assert env["model"]["DEV_MODEL_KEY_FILE"] == f.as_posix()
        assert env["model"]["DEV_MODEL_PORT"] == "8450"
        assert KEY not in res.stdout + res.stderr

    def test_without_model_the_gateway_gets_no_router_url(self, tmp_path):
        res = _run(tmp_path / "repo", "--print-env")
        assert res.returncode == 0, res.stderr
        assert "LITELLM_BASE_URL" not in _sections(res.stdout)["gateway"]

    def test_model_with_no_key_file_stops_before_anything_starts(self, tmp_path):
        repo = tmp_path / "repo"
        repo.mkdir()
        res = _run(repo, "--model", extra={"DEV_MODEL_KEY_FILE": (tmp_path / "no.env").as_posix()})
        assert res.returncode != 0
        assert "--model needs your key file" in res.stderr
        assert not (repo / ".dev_up").exists()

    def test_the_launch_of_the_router_never_carries_the_key(self, tmp_path):
        """start_model with a fake ``uv`` that records its argv and its env.
        Mutation: pass the key in model_env, or on the uv line → red."""
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        dump = tmp_path / "dump"
        uv = bin_dir / "uv"
        uv.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$@\" > '{dump}.argv'\nenv > '{dump}.env'\n"
                      f"touch '{dump}.done'\n", encoding="utf-8")
        uv.chmod(0o755)
        state = tmp_path / "state"
        state.mkdir()
        f = _key_file(tmp_path)
        harness = "\n".join([
            "set -euo pipefail",
            "WIN=0",
            f"STATE_DIR='{state.as_posix()}'",
            f"REPO='{tmp_path.as_posix()}'",
            "MODEL_PORT=8471",
            'MODEL_PYTHON="3.12"',
            'LITELLM_VERSION="1.103.0"',
            _line_function("say"),
            _line_function("fail"),
            _function("base_env"),
            _line_function("key_file"),
            _function("check_model_key"),
            _function("model_env"),
            _function("launch"),
            _function("start_model"),
            "port_busy() { return 1; }",
            f"wait_http() {{ [ \"$2\" = 0 ] && return 1; for i in $(seq 100); do "
            f"[ -f '{dump}.done' ] && return 0; sleep 0.1; done; return 1; }}",
            "start_model",
            "wait",
        ])
        env = {**os.environ, "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
               "DEV_MODEL_KEY_FILE": f.as_posix(), "GEMINI_API_KEY": "from-the-shell-0000"}
        res = subprocess.run([_BASH, "-c", harness], capture_output=True, text=True,
                             encoding="utf-8", timeout=60, env=env)
        assert res.returncode == 0, res.stderr
        argv = Path(f"{dump}.argv").read_text(encoding="utf-8")
        child_env = Path(f"{dump}.env").read_text(encoding="utf-8")
        assert "litellm[proxy]==1.103.0" in argv and "scripts/dev_up/run_model_router.py" in argv
        assert f"DEV_MODEL_KEY_FILE={f.as_posix()}" in child_env
        for secret in (KEY, "from-the-shell-0000"):
            assert secret not in argv
            assert secret not in child_env  # env -i: a key in the shell never reaches it
            assert secret not in res.stdout + res.stderr

    def test_the_router_stops_with_the_stack(self):
        for fn in ("cmd_stop", "cmd_down"):
            assert 'stop_one model "$MODEL_PORT"' in _function(fn), fn


# ── The profiles ────────────────────────────────────────────────────────────

def _profile_lines(name: str) -> list[tuple[str, str, str]]:
    out = []
    for raw in (PROFILES / f"{name}.env").read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        scope, rest = line.split(":", 1)
        key, value = rest.split("=", 1)
        out.append((scope, key, value))
    return out


@needs_bash
class TestProfiles:
    def test_the_studio_profile_turns_on_studio_and_the_code_right(self, tmp_path):
        res = _run(tmp_path / "repo", "--print-env", "--profile", "studio")
        assert res.returncode == 0, res.stderr
        assert "skips" not in res.stderr, res.stderr
        env = _sections(res.stdout)
        gw, web = env["gateway"], env["web"]
        assert gw["STUDIO_ORGS"] == "*"
        assert gw["STUDIO_CODE_OPEN_ORGS"] == "*"
        assert gw["TOOL_PACKS"] == "studio" and gw["TOOL_PACKS_ORGS"] == "*"
        assert web["NEXT_PUBLIC_STUDIO_ONE_IDE"] == "1"
        # Every line of the file reached its process.
        for scope, key, value in _profile_lines("studio"):
            assert (gw if scope == "root" else web).get(key) == value, key

    def test_no_profile_gives_none_of_its_switches(self, tmp_path):
        res = _run(tmp_path / "repo", "--print-env")
        assert "STUDIO_CODE_OPEN_ORGS" not in _sections(res.stdout)["gateway"]

    def test_a_profile_refuses_held_secret_and_other_shapes(self, tmp_path):
        """Mutation: drop the HELD test, or take any NAME=value → red."""
        d = tmp_path / "profiles"
        d.mkdir()
        (d / "bad.env").write_text(
            "root:EMAIL_SEND_ORGS=*\nroot:WHATSAPP_REPLY_ORGS=*\nroot:SOME_TOKEN_ORGS=*\n"
            "root:CRM_FOO_ENABLED=true\nroot:FOO_ORGS=org-1\nworkbench:NEXT_PUBLIC_X=2\n"
            "workbench:STUDIO_X_ORGS=*\nroot:TOOL_PACKS=$(id)\nroot:GOOD_ORGS=*\n",
            encoding="utf-8")
        res = _run(tmp_path / "repo", "--print-env", "--profile", "bad",
                   extra={"DEV_UP_PROFILE_DIR": d.as_posix()})
        assert res.returncode == 0, res.stderr
        env = _sections(res.stdout)
        assert env["gateway"]["GOOD_ORGS"] == "*"
        for name in ("EMAIL_SEND_ORGS", "WHATSAPP_REPLY_ORGS", "SOME_TOKEN_ORGS",
                     "CRM_FOO_ENABLED", "FOO_ORGS"):
            assert name not in env["gateway"], name
        assert env["gateway"].get("TOOL_PACKS") != "$(id)"
        assert "NEXT_PUBLIC_X" not in env["web"] and "STUDIO_X_ORGS" not in env["web"]
        assert res.stderr.count("skips") == 8, res.stderr

    def test_an_unknown_profile_is_refused(self, tmp_path):
        res = _run(tmp_path / "repo", "--print-env", "--profile", "nope")
        assert res.returncode != 0 and "no profile 'nope'" in res.stderr
        res = _run(tmp_path / "repo", "--print-env", "--profile", "../etc")
        assert res.returncode != 0 and "--profile takes a name" in res.stderr


def test_each_studio_profile_name_is_a_real_switch():
    """A typo in the profile turns on nothing and says nothing → red here."""
    for scope, key, _ in _profile_lines("studio"):
        if scope == "root":
            field = f"    {key.lower()}: str"
            assert field in REGISTRY or field in SETTINGS, key
        else:
            hits = [p for p in WEB_SRC.rglob("*.ts*") if key in p.read_text(encoding="utf-8")]
            assert hits, f"no web code reads {key}"


# ── The gateway reload ──────────────────────────────────────────────────────

@needs_bash
@pytest.mark.parametrize(("win", "reload", "want"), [
    ("1", "", ""),
    ("1", "1", "--reload"),
    ("0", "", "--reload"),
])
def test_the_gateway_reload_by_platform(win, reload, want):
    """Windows: no reload (uvicorn's reload hangs on CTRL_C_EVENT). Elsewhere:
    the reload, with a shutdown limit so an open stream cannot hold it."""
    harness = "\n".join([f"WIN={win}", _function("gateway_reload_args"), "gateway_reload_args"])
    env = {**os.environ, "DEV_UP_RELOAD": reload}
    res = subprocess.run([_BASH, "-c", harness], capture_output=True, text=True, timeout=30, env=env)
    args = res.stdout.split()
    if want:
        assert "--reload" in args and "--timeout-graceful-shutdown" in args
    else:
        assert args == []


def test_restart_takes_the_three_processes():
    body = _function("cmd_restart")
    for which in ("gateway)", "web)", "model)"):
        assert which in body
    assert '--restart|restart) cmd_restart "$RESTART_WHICH"' in BODY


# ── The proof robot ─────────────────────────────────────────────────────────

_NODE = shutil.which("node")


@pytest.mark.skipif(_NODE is None, reason="needs node")
class TestProofRobot:
    def _parse(self, *args: str, url: str = "") -> dict:
        import json
        code = ("const m=require(process.argv[1]);"
                "console.log(JSON.stringify(m.parseArgs(JSON.parse(process.argv[2]),"
                "{DEV_UP_APP_URL: process.argv[3]})))")
        res = subprocess.run([_NODE, "-e", code, PROOF.as_posix(), json.dumps(list(args)), url],
                             capture_output=True, text=True, encoding="utf-8", timeout=30)
        assert res.returncode == 0, res.stderr
        return json.loads(res.stdout)

    def test_the_defaults_and_the_localhost_origin(self):
        o = self._parse("--request", "a CRM", "--out", "o", url="http://127.0.0.1:3405/")
        assert o["url"] == "http://localhost:3405"
        assert o["answers"] == "recommended" and o["path"] == "/studio" and o["minutes"] == 14

    @pytest.mark.parametrize("args", [
        ("--out", "o"), ("--request", "x"), ("--request", "x", "--out", "o", "--answers", "all"),
        ("--request", "x", "--out", "o", "--minutes", "0"), ("--request", "x", "--out", "o", "--bad"),
    ])
    def test_a_bad_argument_is_an_error(self, args):
        assert "error" in self._parse(*args, url="http://localhost:1")

    def test_no_url_names_the_env_command(self):
        assert "dev_up.sh --env" in self._parse("--request", "x", "--out", "o")["error"]
