"""Local first (task 5594, DEVX-LOCAL): the model router, the profiles, the
fast restart and the proof robot of ``scripts/dev_up.sh``.

R7 fences:

* **The key never goes on argv, into an environment or into a log.**
  ``dev_up.sh`` passes only the PATH of the key file. ``run_model_router.py``
  reads the key, gives it to each model of a 0600 temp tier map (D58.2),
  deletes that file when the router answers, at exit and on SIGTERM, gives
  LiteLLM an argv with no key, and masks the key in each line it prints. A mutation that puts the key on argv, in the env of the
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
import json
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

    def test_a_full_start_keeps_the_key_out_of_argv_env_and_log(self, tmp_path):
        """The runner with a fake LiteLLM that prints its argv, whether the key
        is in its environment, and the key (a leaky log line). The key reaches
        LiteLLM only as the api_key of each model in a 0600 temp config, which
        is gone after the run. Mutations: drop the Redacted wrap, put the key on
        argv, or write it into os.environ (D58.2) → red."""
        fake = tmp_path / "fake"
        (fake / "litellm" / "proxy").mkdir(parents=True)
        (fake / "litellm" / "__init__.py").write_text("", encoding="utf-8")
        (fake / "litellm" / "proxy" / "__init__.py").write_text("", encoding="utf-8")
        (fake / "litellm" / "utils.py").write_text(
            "def _is_gemini_model(model, provider):\n    return 'gemini' in model\n", encoding="utf-8")
        (fake / "litellm" / "proxy" / "proxy_cli.py").write_text(
            "import os, stat, sys, yaml\n"
            "def run_server():\n"
            "    cfg = sys.argv[sys.argv.index('--config') + 1]\n"
            "    print('ARGV', sys.argv)\n"
            "    print('MODE', oct(stat.S_IMODE(os.stat(cfg).st_mode)))\n"
            "    data = yaml.safe_load(open(cfg, encoding='utf-8'))\n"
            "    keys = {m['litellm_params'].get('api_key') for m in data['model_list']}\n"
            "    print('EACH-MODEL-HAS-KEY', len(keys) == 1 and None not in keys)\n"
            "    print('ENV-HAS-KEY', any(v in keys for v in os.environ.values()))\n"
            "    print('CONFIG', cfg)\n"
            "    import litellm.utils as u\n"
            "    print('TIER-IS-GEMINI', u._is_gemini_model('tier-balanced', None))\n"
            "    print('leaky log line', next(iter(keys)), file=sys.stderr)\n",
            encoding="utf-8")
        env = {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": fake.as_posix(),
               "DEV_MODEL_KEY_FILE": _key_file(tmp_path).as_posix(), "DEV_MODEL_PORT": "8471",
               "HOME": tmp_path.as_posix(), "PYTHONUTF8": "1", "TMPDIR": tmp_path.as_posix()}
        res = subprocess.run([sys.executable, RUNNER.as_posix()], capture_output=True, text=True,
                             encoding="utf-8", timeout=60, env=env)
        assert res.returncode == 0, res.stderr
        assert "EACH-MODEL-HAS-KEY True" in res.stdout
        assert "ENV-HAS-KEY False" in res.stdout
        if os.name != "nt":
            assert "MODE 0o600" in res.stdout
        assert "'--port', '8471'" in res.stdout
        assert "leaky log line ***" in res.stderr
        assert KEY not in res.stdout + res.stderr
        config = re.search(r"^CONFIG (.+)$", res.stdout, re.MULTILINE).group(1).strip()
        assert not Path(config).exists(), "the keyed config stays on disk"
        # The patch of task 5552 fails open when LiteLLM has no Gemini class.
        assert "the Gemini 4 patch: unavailable" in res.stdout
        # Task 7482: the start itself tells LiteLLM which tiers are Gemini.
        assert "TIER-IS-GEMINI True" in res.stdout

    def _fake_litellm(self, tmp_path: Path, run_server_body: str, import_sleep: float = 0) -> Path:
        fake = tmp_path / "fake"
        (fake / "litellm" / "proxy").mkdir(parents=True)
        (fake / "litellm" / "__init__.py").write_text("", encoding="utf-8")
        (fake / "litellm" / "proxy" / "__init__.py").write_text("", encoding="utf-8")
        (fake / "litellm" / "proxy" / "proxy_cli.py").write_text(
            f"import time\ntime.sleep({import_sleep})\n" + run_server_body, encoding="utf-8")
        return fake

    def _env(self, tmp_path: Path, fake: Path, port: str) -> dict[str, str]:
        tmp = tmp_path / "tmp"
        tmp.mkdir(exist_ok=True)
        return {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": fake.as_posix(),
                "DEV_MODEL_KEY_FILE": _key_file(tmp_path).as_posix(), "DEV_MODEL_PORT": port,
                "HOME": tmp_path.as_posix(), "PYTHONUTF8": "1", "TMPDIR": tmp.as_posix()}

    def test_the_keyed_config_goes_when_the_router_answers(self, tmp_path):
        """Review P3: the watcher deletes the keyed config while the router
        runs, not only at exit. Mutation: drop the watcher thread → red."""
        import socket
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = str(sock.getsockname()[1])
        body = (
            "import http.server, os, sys, threading, time\n"
            "def run_server():\n"
            "    cfg = sys.argv[sys.argv.index('--config') + 1]\n"
            "    port = int(sys.argv[sys.argv.index('--port') + 1])\n"
            "    class H(http.server.BaseHTTPRequestHandler):\n"
            "        def do_GET(self):\n"
            "            self.send_response(200); self.end_headers(); self.wfile.write(b'ok')\n"
            "        def log_message(self, *a):\n"
            "            pass\n"
            "    srv = http.server.HTTPServer(('127.0.0.1', port), H)\n"
            "    threading.Thread(target=srv.serve_forever, daemon=True).start()\n"
            "    for _ in range(100):\n"
            "        if not os.path.exists(cfg):\n"
            "            break\n"
            "        time.sleep(0.1)\n"
            "    print('GONE-WHILE-RUNNING', not os.path.exists(cfg))\n"
            "    srv.shutdown()\n")
        fake = self._fake_litellm(tmp_path, body)
        res = subprocess.run([sys.executable, RUNNER.as_posix()], capture_output=True, text=True,
                             encoding="utf-8", timeout=60, env=self._env(tmp_path, fake, port))
        assert res.returncode == 0, res.stderr
        assert "GONE-WHILE-RUNNING True" in res.stdout, res.stdout + res.stderr

    @pytest.mark.skipif(os.name == "nt", reason="SIGTERM")
    def test_a_stop_while_litellm_loads_leaves_no_key_on_disk(self, tmp_path):
        """Review P2: --stop sends SIGTERM while LiteLLM imports. The keyed
        config goes. Mutation: drop the SIGTERM handler → red."""
        import signal
        import time
        fake = self._fake_litellm(tmp_path, "def run_server():\n    pass\n", import_sleep=30)
        env = self._env(tmp_path, fake, "8473")
        proc = subprocess.Popen([sys.executable, RUNNER.as_posix()], env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        tmp = Path(env["TMPDIR"])
        for _ in range(100):
            if list(tmp.glob("dev-model-*.yaml")):
                break
            time.sleep(0.1)
        assert list(tmp.glob("dev-model-*.yaml")), "the runner wrote no keyed config"
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=30)
        assert proc.returncode == 143
        assert not list(tmp.glob("dev-model-*.yaml"))

    @pytest.mark.skipif(os.name == "nt", reason="SIGTERM")
    @pytest.mark.parametrize("stop", ["SIGTERM", "SIGINT"])
    def test_a_stop_right_after_the_key_is_written_leaves_no_key_on_disk(self, tmp_path, stop):
        """Task 6808: the stop lands between the write of the keyed config and
        the call that registers its cleanup. Mutation: drop ``_stop_waits`` → red."""
        fake = self._fake_litellm(tmp_path, "def run_server():\n    pass\n", import_sleep=30)
        env = self._env(tmp_path, fake, "8474")
        driver = tmp_path / "driver.py"
        driver.write_text(
            "import importlib.util, os, signal, sys\n"
            f"spec = importlib.util.spec_from_file_location('r', {RUNNER.as_posix()!r})\n"
            "r = importlib.util.module_from_spec(spec)\n"
            "sys.modules['r'] = r\n"
            "spec.loader.exec_module(r)\n"
            "write = r.keyed_config\n"
            "def write_then_stop(*a, **k):\n"
            "    path = write(*a, **k)\n"
            "    assert path.exists()\n"
            "    print('WROTE', flush=True)\n"
            f"    os.kill(os.getpid(), signal.{stop})\n"
            "    return path\n"
            "r.keyed_config = write_then_stop\n"
            "sys.exit(r.main([]))\n", encoding="utf-8")
        res = subprocess.run([sys.executable, driver.as_posix()], capture_output=True, text=True,
                             encoding="utf-8", timeout=25, env=env)
        assert "WROTE" in res.stdout, res.stderr
        assert res.returncode != 0
        assert not list(Path(env["TMPDIR"]).glob("dev-model-*.yaml"))

    def test_a_start_sweeps_a_keyed_config_that_a_kill_left(self, tmp_path):
        tmp = tmp_path / "tmp"
        tmp.mkdir()
        left = tmp / "dev-model-old.yaml"
        left.write_text("api_key: x", encoding="utf-8")
        other = tmp / "keep-me.yaml"
        other.write_text("", encoding="utf-8")
        assert _runner().sweep_old_configs(tmp) == 1
        assert not left.exists() and other.exists()

    def test_the_runner_writes_no_key_into_its_environment(self):
        """D58.2 (test_llm_call_credentials): a provider key never goes into
        os.environ, also in this dev-only process."""
        text = RUNNER.read_text(encoding="utf-8")
        assert "os.environ.update" not in text and "os.environ[" not in text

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

    def test_a_tier_name_keeps_the_signature_of_gemini_only(self, monkeypatch):
        """Task 7482, with the real LiteLLM and no network. The proxy calls
        function_setup with the tier name, and that call removed the thought
        signature from each tool call id."""
        import datetime

        import litellm.utils as utils
        import yaml
        from litellm.litellm_core_utils.prompt_templates.factory import THOUGHT_SIGNATURE_SEPARATOR
        from litellm.litellm_core_utils.rules import Rules

        runner = _runner()
        signed = f"call_1{THOUGHT_SIGNATURE_SEPARATOR}c2lnbmF0dXJl"

        def ids(model: str, **more: str) -> set[str]:
            messages = [
                {"role": "user", "content": "q"},
                {"role": "assistant", "content": None, "tool_calls": [
                    {"id": signed, "type": "function", "function": {"name": "f", "arguments": "{}"}}]},
                {"role": "tool", "tool_call_id": signed, "content": "a"}]
            _, out = utils.function_setup("acompletion", Rules(), datetime.datetime.now(),
                                          model=model, messages=messages, litellm_call_id="c-1", **more)
            return {out["messages"][1]["tool_calls"][0]["id"], out["messages"][2]["tool_call_id"]}

        original = utils._is_gemini_model
        monkeypatch.setattr(utils, "_is_gemini_model", original)  # back to LiteLLM's own after the test
        tiers = {name: yaml.safe_load(path.read_text(encoding="utf-8"))
                 for name, path in runner.CONFIGS.items()}
        assert runner.keep_signatures_of_tiers(tiers["gemini"]) == "patched"
        for name in ("tier-balanced", "tier-fast", "any-other-name"):  # "*" takes the last one
            assert ids(name) == {signed}, name
        # The real call to another vendor still loses it.
        assert ids("anthropic/claude-sonnet-5") == {"call_1"}
        assert ids("gpt-4o", custom_llm_provider="openai") == {"call_1"}

        utils._is_gemini_model = original
        assert runner.keep_signatures_of_tiers(tiers["anthropic"]) == "patched"
        assert ids("tier-balanced") == {"call_1"}
        assert ids("any-other-name") == {"call_1"}

        utils._is_gemini_model = original
        mixed = {"model_list": [{"model_name": "*", "litellm_params": {"model": "gemini/gemini-4-hydrogen"}},
                                {"model_name": "other-*", "litellm_params": {"model": "anthropic/claude"}},
                                {"model_name": "tier-x", "litellm_params": {"model": "anthropic/claude"}}]}
        runner.keep_signatures_of_tiers(mixed)
        assert ids("tier-x") == ids("other-1") == {"call_1"}
        assert ids("tier-y") == {signed}


class TestSpendLog:
    """Task 6522: the router writes one JSON line for each model call, so an eval
    on the developer's key counts every call of the stack. The line holds names,
    numbers and the time, and never the key, the prompt or the answer."""

    def _fake_litellm_with_callbacks(self, tmp_path: Path) -> Path:
        fake = tmp_path / "fake"
        for pkg in ("litellm", "litellm/proxy", "litellm/integrations"):
            (fake / pkg).mkdir(parents=True, exist_ok=True)
        (fake / "litellm" / "__init__.py").write_text("callbacks = []\n", encoding="utf-8")
        (fake / "litellm" / "proxy" / "__init__.py").write_text("", encoding="utf-8")
        (fake / "litellm" / "integrations" / "__init__.py").write_text("", encoding="utf-8")
        (fake / "litellm" / "integrations" / "custom_logger.py").write_text(
            "class CustomLogger:\n    pass\n", encoding="utf-8")
        # run_server plays two calls through each callback: one that worked and one that failed.
        (fake / "litellm" / "proxy" / "proxy_cli.py").write_text(
            "import asyncio, os, sys, yaml\n"
            "import litellm\n"
            "class Usage:\n"
            "    prompt_tokens = 1200\n"
            "    completion_tokens = 300\n"
            "    class prompt_tokens_details:\n"
            "        cached_tokens = 1000\n"
            "class Resp:\n"
            "    usage = Usage()\n"
            "def run_server():\n"
            "    cfg = sys.argv[sys.argv.index('--config') + 1]\n"
            "    key = yaml.safe_load(open(cfg, encoding='utf-8'))['model_list'][0]['litellm_params']['api_key']\n"
            "    kw = {'model': 'gemini/gemini-4-hydrogen', 'litellm_params': {'api_key': key},\n"
            "          'messages': [{'role': 'user', 'content': 'the secret prompt'}],\n"
            "          'standard_logging_object': {'model': 'gemini-4-hydrogen', 'model_group': 'tier-balanced',\n"
            "                                      'response_cost': 0, 'messages': 'the secret prompt'}}\n"
            "    for cb in litellm.callbacks:\n"
            "        asyncio.run(cb.async_log_success_event(kw, Resp(), 0, 1))\n"
            "        cb.log_failure_event(kw, None, 0, 1)\n"
            "        refused = {'model': 'tier-balanced', 'litellm_call_id': 'c-1'}\n"
            "        cb.log_failure_event(refused, None, 0, 1)\n"
            "        asyncio.run(cb.async_log_failure_event(refused, None, 0, 1))\n"
            "        retried = dict(kw, litellm_call_id='c-2')\n"
            "        cb.log_failure_event({'model': 'tier-balanced', 'litellm_call_id': 'c-2'}, None, 0, 1)\n"
            "        asyncio.run(cb.async_log_success_event(retried, Resp(), 0, 1))\n",
            encoding="utf-8")
        return fake

    def test_a_start_with_the_log_writes_each_call_and_no_key(self, tmp_path):
        """Mutation: skip install_spend_log in main, or write kwargs as they are → red."""
        fake = self._fake_litellm_with_callbacks(tmp_path)
        log = tmp_path / "state" / "model-spend.jsonl"
        tmp = tmp_path / "tmp"
        tmp.mkdir()
        env = {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": fake.as_posix(),
               "DEV_MODEL_KEY_FILE": _key_file(tmp_path).as_posix(), "DEV_MODEL_PORT": "8472",
               "DEV_MODEL_SPEND_LOG": log.as_posix(),
               "HOME": tmp_path.as_posix(), "PYTHONUTF8": "1", "TMPDIR": tmp.as_posix(),
               # Windows: Path.home() reads USERPROFILE, and Python needs SYSTEMROOT.
               "USERPROFILE": tmp_path.as_posix(), "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
        res = subprocess.run([sys.executable, RUNNER.as_posix()], capture_output=True, text=True,
                             encoding="utf-8", timeout=60, env=env)
        assert res.returncode == 0, res.stderr
        text = log.read_text(encoding="utf-8")
        assert KEY not in text and "secret prompt" not in text
        rows = [json.loads(line) for line in text.splitlines()]
        # The refused call reached both failure methods, and it has one line. The retried call
        # (call id c-2) failed once and then worked: both lines stay, so the paid try counts.
        assert [r["ok"] for r in rows] == [True, False, False, False, True]
        assert rows[4]["prompt_tokens"] == 1200
        ok = rows[0]
        assert ok["model"] == "gemini-4-hydrogen" and ok["group"] == "tier-balanced"
        assert (ok["prompt_tokens"], ok["completion_tokens"], ok["cached_tokens"]) == (1200, 300, 1000)
        assert ok["cost_usd"] == 0.0 and ok["at"].endswith("Z")
        assert set(ok) == {"at", "model", "group", "prompt_tokens", "completion_tokens", "cached_tokens",
                           "cost_usd", "ok"}
        assert KEY not in res.stdout + res.stderr

    def test_no_log_name_and_no_cap_install_no_callback(self, tmp_path):
        """Mutation: install the callback with no path and no cap → a file lands in the cwd."""
        fake = self._fake_litellm_with_callbacks(tmp_path)
        (fake / "litellm" / "proxy" / "proxy_cli.py").write_text(
            "import litellm\ndef run_server():\n    print('CALLBACKS', len(litellm.callbacks))\n",
            encoding="utf-8")
        tmp = tmp_path / "tmp"
        tmp.mkdir()
        env = {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": fake.as_posix(),
               "DEV_MODEL_KEY_FILE": _key_file(tmp_path).as_posix(), "DEV_MODEL_PORT": "8474",
               "HOME": tmp_path.as_posix(), "PYTHONUTF8": "1", "TMPDIR": tmp.as_posix(),
               "USERPROFILE": tmp_path.as_posix(), "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
        res = subprocess.run([sys.executable, RUNNER.as_posix()], capture_output=True, text=True,
                             encoding="utf-8", timeout=60, env=env)
        assert res.returncode == 0, res.stderr
        assert "CALLBACKS 0" in res.stdout
        assert _runner().spend_row({}, None, True)["prompt_tokens"] == 0

    def test_a_row_reads_usage_when_litellm_gives_no_standard_object(self):
        runner = _runner()
        usage = {"prompt_tokens": 10, "completion_tokens": 4, "prompt_tokens_details": {"cached_tokens": 3}}
        row = runner.spend_row({"model": "gemini/gemini-3.5-flash", "response_cost": 0.002},
                               {"usage": usage}, True)
        assert (row["model"], row["prompt_tokens"], row["completion_tokens"], row["cached_tokens"]) == (
            "gemini/gemini-3.5-flash", 10, 4, 3)
        assert row["cost_usd"] == 0.002 and row["group"] == ""

    def test_a_log_that_cannot_be_written_never_fails_the_call(self, tmp_path, capsys):
        runner = _runner()
        runner.append_spend(tmp_path, {"ok": True})  # a folder, not a file
        assert "took no line" in capsys.readouterr().err

    @needs_bash
    def test_dev_up_names_the_log_of_the_stack(self, tmp_path):
        """Mutation: drop DEV_MODEL_SPEND_LOG from model_env → the router writes no log."""
        res = _run(tmp_path / "repo", "--print-env", "--model")
        assert res.returncode == 0, res.stderr
        spend = _sections(res.stdout)["model"]["DEV_MODEL_SPEND_LOG"]
        assert spend.replace("\\", "/").endswith(".dev_up/model-spend.jsonl")


class TestBudgetCap:
    """Task 6522: DEV_MODEL_MAX_BUDGET_USD caps the local router. LiteLLM's
    local price map has no price for gemini-4-hydrogen, so the runner gives
    each text model the price of the one rate table of the repo. LiteLLM's own
    max_budget did not bind with no database (measured 2026-12-23), so the
    spend callback refuses each new call past the cap."""

    def test_the_rates_come_from_answer_limits(self, tmp_path):
        """Mutation: rename _FALLBACK_RATES → the runner cannot price a call, and says so."""
        runner = _runner()
        assert runner.read_rates()["gemini-4-hydrogen"] == (1.5e-06, 7.5e-06, 7.5e-08)
        other = tmp_path / "answer_limits.py"
        other.write_text("RATES = {}\n", encoding="utf-8")
        with pytest.raises(RuntimeError):
            runner.read_rates(other)

    def test_only_a_model_of_the_table_gets_its_price(self):
        """Review of PR 4828: a price that LiteLLM's map gives always wins (answer_limits.py).
        Mutation: price flash or Claude at the hydrogen rate → their count reads 15% low or 3 times low."""
        runner = _runner()
        rates = {"gemini-4-hydrogen": (1.0, 2.0, 0.5)}
        data = {"model_list": [
            {"model_name": "tier2", "litellm_params": {"model": "gemini/gemini-4-hydrogen"}},
            {"model_name": "tier-fast", "litellm_params": {"model": "gemini/gemini-3.5-flash"}},
            {"model_name": "own", "litellm_params": {"model": "gemini/gemini-4-hydrogen",
                                                       "input_cost_per_token": 9.0}},
            {"model_name": "tier-image", "litellm_params": {"model": "gemini/img"},
             "model_info": {"mode": "image_generation"}},
        ]}
        hyd, flash, own, img = (m["litellm_params"] for m in runner.apply_prices(data, rates)["model_list"])
        assert (hyd["input_cost_per_token"], hyd["output_cost_per_token"], hyd["cache_read_input_token_cost"]) == (
            1.0, 2.0, 0.5)
        assert "input_cost_per_token" not in flash and "input_cost_per_token" not in img
        assert own["input_cost_per_token"] == 9.0 and own["output_cost_per_token"] == 2.0

    def test_a_call_priced_at_zero_counts_at_the_ceiling(self):
        """Mutation: add a LiteLLM price of 0 as 0 → a model with no price never reaches the cap."""
        runner = _runner()
        rates = {"a": (1.0, 4.0, 0.1), "b": (2.0, 3.0, 0.2)}
        ceiling = runner.ceiling_of(rates)
        assert ceiling == (2.0, 4.0, 0.2)
        row = {"cost_usd": 0.0, "prompt_tokens": 10, "cached_tokens": 4, "completion_tokens": 5}
        assert runner.call_cost(row, ceiling) == 6 * 2.0 + 4 * 0.2 + 5 * 4.0
        assert runner.call_cost({**row, "cost_usd": 0.5}, ceiling) == 0.5
        assert runner.call_cost({**row, "cost_usd": None}, None) == 0.0

    @pytest.mark.parametrize("text,want", [("", None), (" ", None), ("10", 10.0), ("2.5", 2.5)])
    def test_the_budget_text(self, text, want):
        assert _runner().budget_from(text) == want

    @pytest.mark.parametrize("text", ["0", "-1", "ten", "nan", "inf"])
    def test_a_bad_budget_is_refused(self, text):
        with pytest.raises(ValueError):
            _runner().budget_from(text)

    def test_a_start_with_a_cap_refuses_the_call_past_it(self, tmp_path):
        """A fake LiteLLM plays pre-call checks and two calls of USD 5 under a cap of USD 7.5.
        Mutation: drop the pre-call check, or count the cost of no call → no REFUSED line."""
        fake = tmp_path / "fake"
        for pkg in ("litellm", "litellm/proxy", "litellm/integrations"):
            (fake / pkg).mkdir(parents=True, exist_ok=True)
        (fake / "litellm" / "__init__.py").write_text("callbacks = []\n", encoding="utf-8")
        (fake / "litellm" / "proxy" / "__init__.py").write_text("", encoding="utf-8")
        (fake / "litellm" / "integrations" / "__init__.py").write_text("", encoding="utf-8")
        (fake / "litellm" / "integrations" / "custom_logger.py").write_text(
            "class CustomLogger:\n    pass\n", encoding="utf-8")
        (fake / "litellm" / "proxy" / "proxy_cli.py").write_text(
            "import asyncio, sys, yaml\n"
            "import litellm\n"
            "def run_server():\n"
            "    cfg = sys.argv[sys.argv.index('--config') + 1]\n"
            "    data = yaml.safe_load(open(cfg, encoding='utf-8'))\n"
            "    hyd = [m for m in data['model_list'] if m['model_name'] == 'tier2'][0]['litellm_params']\n"
            "    print('PRICE', hyd['input_cost_per_token'], hyd['output_cost_per_token'])\n"
            "    print('NO-LITELLM-CAP', 'max_budget' not in (data.get('litellm_settings') or {}))\n"
            "    kw = {'standard_logging_object': {'model': 'gemini-4-hydrogen', 'response_cost': 5.0}}\n"
            "    free = {'standard_logging_object': {'model': 'x', 'response_cost': 0, 'prompt_tokens': 1000}}\n"
            "    for cb in litellm.callbacks:\n"
            "        asyncio.run(cb.async_log_success_event(free, None, 0, 1))\n"
            "        print('FREE-COUNTS', round(cb.total, 6))\n"
            "        for n in range(3):\n"
            "            try:\n"
            "                asyncio.run(cb.async_pre_call_hook(None, None, {'n': n}, 'completion'))\n"
            "                print('PASSED', n)\n"
            "            except Exception as exc:\n"
            "                print('REFUSED', n, exc)\n"
            "            asyncio.run(cb.async_log_success_event(kw, None, 0, 1))\n",
            encoding="utf-8")
        tmp = tmp_path / "tmp"
        tmp.mkdir()
        env = {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": fake.as_posix(),
               "DEV_MODEL_KEY_FILE": _key_file(tmp_path).as_posix(), "DEV_MODEL_PORT": "8473",
               "DEV_MODEL_MAX_BUDGET_USD": "7.5",
               "HOME": tmp_path.as_posix(), "PYTHONUTF8": "1", "TMPDIR": tmp.as_posix(),
               "USERPROFILE": tmp_path.as_posix(), "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
        res = subprocess.run([sys.executable, RUNNER.as_posix()], capture_output=True, text=True,
                             encoding="utf-8", timeout=60, env=env)
        assert res.returncode == 0, res.stderr
        assert "PRICE 1.5e-06 7.5e-06" in res.stdout and "NO-LITELLM-CAP True" in res.stdout
        assert "PASSED 0" in res.stdout and "PASSED 1" in res.stdout
        # A call that LiteLLM priced at 0 counts at the ceiling: 1000 input tokens x 4e-06, the
        # input rate of argon, the highest of the table.
        assert "FREE-COUNTS 0.004" in res.stdout
        assert "REFUSED 2" in res.stdout and "USD 10.0040 of USD 7.5" in res.stdout
        assert "the budget cap: USD 7.5" in res.stdout
        bad = subprocess.run([sys.executable, RUNNER.as_posix(), "--dry-run"], capture_output=True, text=True,
                             encoding="utf-8", timeout=60, env={**env, "DEV_MODEL_MAX_BUDGET_USD": "ten"})
        assert bad.returncode == 2 and "not a positive number" in bad.stderr

    @needs_bash
    def test_dev_up_passes_the_cap_to_the_router(self, tmp_path):
        """Mutation: drop DEV_MODEL_MAX_BUDGET_USD from model_env → the env -i launch loses the cap."""
        res = _run(tmp_path / "repo", "--print-env", "--model", extra={"DEV_MODEL_MAX_BUDGET_USD": "10"})
        assert res.returncode == 0, res.stderr
        assert _sections(res.stdout)["model"]["DEV_MODEL_MAX_BUDGET_USD"] == "10"


@needs_bash
class TestDevUpModel:
    def test_print_env_names_the_key_file_and_never_the_key(self, tmp_path):
        f = _key_file(tmp_path)
        res = _run(tmp_path / "repo", "--print-env", "--model",
                   extra={"DEV_MODEL_KEY_FILE": f.as_posix()})
        assert res.returncode == 0, res.stderr
        env = _sections(res.stdout)
        assert env["gateway"]["LITELLM_BASE_URL"] == "http://127.0.0.1:8450"
        if os.name != "nt":  # cygpath gives a Windows path there
            assert env["model"]["DEV_MODEL_KEY_FILE"] == f.as_posix()
        # Review P2: the router asks for the master key of the stack, and the
        # gateway sends the same one. It is never the model key.
        master = env["gateway"]["LITELLM_MASTER_KEY"]
        assert master.startswith("sk-dev-") and master == env["model"]["LITELLM_MASTER_KEY"]
        assert KEY not in master
        assert env["model"]["DEV_MODEL_PORT"] == "8450"
        assert KEY not in res.stdout + res.stderr

    def test_the_web_app_reaches_the_router_at_v1(self, tmp_path):
        """Review P2: the model routes of the web app call the router direct.
        Mutation: drop web_model_env → red."""
        res = _run(tmp_path / "repo", "--print-env", "--model")
        web = _sections(res.stdout)["web"]
        gw = _sections(res.stdout)["gateway"]
        assert web["LITELLM_BASE_URL"] == "http://127.0.0.1:8450/v1"
        assert web["LITELLM_MASTER_KEY"] == gw["LITELLM_MASTER_KEY"]
        assert "model=" in _line_function("web_sig")

    def test_a_reset_keeps_model_and_profile(self):
        reset = BODY[BODY.index("--reset|reset)"):BODY.index("cmd_down; cmd_up ;;")]
        assert 'MODEL_ARG="$(val MODEL)"' in reset and 'PROFILE_ARG="$(val PROFILE)"' in reset

    def test_without_model_the_gateway_gets_no_router_url(self, tmp_path):
        res = _run(tmp_path / "repo", "--print-env")
        assert res.returncode == 0, res.stderr
        assert "LITELLM_BASE_URL" not in _sections(res.stdout)["gateway"]
        assert "LITELLM_BASE_URL" not in _sections(res.stdout)["web"]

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
            "TOKEN=dev-abc123",
            'MODEL_PYTHON="3.12"',
            'LITELLM_VERSION="1.103.0"',
            _line_function("say"),
            _line_function("fail"),
            _function("base_env"),
            _line_function("key_file"),
            _function("check_model_key"),
            _line_function("model_master_key"),
            _function("model_env"),
            _function("launch"),
            _function("start_model"),
            "port_busy() { return 1; }",
            # Up once the fake uv has run. The fake writes its marker before
            # it exits, so a dead pid always finds the marker first.
            f"wait_http() {{ [ -f '{dump}.done' ]; }}",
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
        assert "LITELLM_MASTER_KEY=sk-dev-abc123" in child_env
        for secret in (KEY, "from-the-shell-0000"):
            assert secret not in argv
            assert secret not in child_env  # env -i: a key in the shell never reaches it
            assert secret not in res.stdout + res.stderr

    def test_an_empty_key_line_is_refused(self, tmp_path):
        repo = tmp_path / "repo"
        repo.mkdir()
        f = _key_file(tmp_path, 'GEMINI_API_KEY=""\n')
        res = _run(repo, "--model", extra={"DEV_MODEL_KEY_FILE": f.as_posix()})
        assert res.returncode != 0 and "holds no GEMINI_API_KEY" in res.stderr

    def test_dev_up_never_reads_the_key_value(self):
        """Verifier note: only the path of the key file passes. Mutation: add a
        GEMINI_API_KEY line to model_env, or read the file into a variable → red."""
        for fn in ("model_env", "model_url_env", "gateway_env", "web_env", "start_model"):
            assert "API_KEY" not in _function(fn), fn
        assert not re.search(r'(source|\.)\s+"?\$\(key_file\)', BODY)
        assert not re.search(r'\$\(\s*(cat|<)\s*"?\$\(key_file\)', BODY)

    def test_each_tier_map_asks_for_the_master_key(self):
        for name in ("model_router.yaml", "model_router_anthropic.yaml"):
            text = (ROOT / "scripts" / "dev_up" / name).read_text(encoding="utf-8")
            assert "master_key: os.environ/LITELLM_MASTER_KEY" in text, name

    def test_restart_reads_the_member_and_the_flags_of_a_prod_stack(self):
        """Review P1: a restart of a --data prod stack keeps its member and
        the switches of its copy. Mutation: drop set_mode or pick_copy → red."""
        body = _function("cmd_restart")
        assert body.index("set_mode") < body.index("pick_copy") < body.index("case \"$which\"")
        assert 'ME="$AS"' in body and 'AS="$(val AS)"' in body

    def test_a_router_that_exits_early_fails_at_once(self, tmp_path):
        """Review P3: a router that stops (a bad key file) fails the start at
        once, not after 600 s. Mutation: drop the kill -0 test → timeout."""
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        uv = bin_dir / "uv"
        uv.write_text("#!/bin/sh\necho 'run_model_router: no key' >&2\nexit 2\n", encoding="utf-8")
        uv.chmod(0o755)
        state = tmp_path / "state"
        state.mkdir()
        harness = "\n".join([
            "set -euo pipefail", "WIN=0", f"STATE_DIR='{state.as_posix()}'",
            f"REPO='{tmp_path.as_posix()}'", "MODEL_PORT=8472", "TOKEN=dev-x",
            'MODEL_PYTHON="3.12"', 'LITELLM_VERSION="1.103.0"',
            _line_function("say"), _line_function("fail"), _function("base_env"),
            _line_function("key_file"), _function("check_model_key"),
            _line_function("model_master_key"), _function("model_env"),
            _function("launch"), _function("start_model"),
            "port_busy() { return 1; }", "wait_http() { return 1; }",
            "start_model",
        ])
        env = {**os.environ, "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
               "DEV_MODEL_KEY_FILE": _key_file(tmp_path).as_posix()}
        res = subprocess.run([_BASH, "-c", harness], capture_output=True, text=True,
                             encoding="utf-8", timeout=30, env=env)
        assert res.returncode != 0
        assert "the model router stopped" in res.stderr, res.stderr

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
        assert gw["TOOL_PACKS"] == "studio,studio-people" and gw["TOOL_PACKS_ORGS"] == "*"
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
            "workbench:STUDIO_X_ORGS=*\nroot:TOOL_PACKS=$(id)\nroot:GOOD_ORGS=*\n"
            "root:WORKFLOW_UNATTENDED_ORGS=*\nroot:WEB_RESEARCH_ORGS=*\n",
            encoding="utf-8")
        res = _run(tmp_path / "repo", "--print-env", "--profile", "bad",
                   extra={"DEV_UP_PROFILE_DIR": d.as_posix()})
        assert res.returncode == 0, res.stderr
        env = _sections(res.stdout)
        assert env["gateway"]["GOOD_ORGS"] == "*"
        for name in ("EMAIL_SEND_ORGS", "WHATSAPP_REPLY_ORGS", "SOME_TOKEN_ORGS",
                     "CRM_FOO_ENABLED", "FOO_ORGS", "WORKFLOW_UNATTENDED_ORGS",
                     "WEB_RESEARCH_ORGS"):
            assert name not in env["gateway"], name
        assert env["gateway"].get("TOOL_PACKS") != "$(id)"
        assert "NEXT_PUBLIC_X" not in env["web"] and "STUDIO_X_ORGS" not in env["web"]
        assert res.stderr.count("skips") == 10, res.stderr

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
