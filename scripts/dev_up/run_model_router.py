"""The LOCAL model router of one dev stack (task 5594, DEVX-LOCAL).

``bash scripts/dev_up.sh --model`` starts this file. It serves LiteLLM on
127.0.0.1, on the model port of the stack, with the tier map in
``scripts/dev_up/model_router.yaml``. The gateway of the stack reaches it at
``LITELLM_BASE_URL``. It is for a developer's own machine only.

**The key.** The key never goes on argv and never goes into a log:

* ``dev_up.sh`` passes the PATH of the key file (``DEV_MODEL_KEY_FILE``), never
  the key. This file reads the key, and only the names in :data:`KEY_NAMES`.
* The key never goes into ``os.environ`` (D58.2: a provider key travels per
  call). :func:`keyed_config` puts it into each model of the tier map as its
  ``api_key``, in a temp file that only this user can read (mode 0600).
  The file is deleted when the router answers, at exit, and on SIGTERM. The
  next start deletes a file that a kill -9 left (:func:`sweep_old_configs`).
* The argv that this file gives LiteLLM holds the config, the host and the port.
* :class:`Redacted` wraps stdout and stderr BEFORE LiteLLM loads. Each key value
  that reaches a log line prints as ``***``.

**The Gemini 4 patch.** LiteLLM 1.103.0 keeps the thought signatures of a tool
call only for a model that names ``gemini-3``. So the second tool round of
``gemini-4-hydrogen`` fails with HTTP 400. This file applies the patch of task
5552 (``customer_console/litellm_gemini4.py``), the one copy in the repo. It
loads that file by path, so the router needs no install of the repo. When
LiteLLM names Gemini 4 itself, the patch answers ``native`` and changes nothing.

**The tier names (task 7482).** The LiteLLM proxy first reads a call with the
tier name, such as ``tier-balanced``. That name holds no "gemini", so LiteLLM
removed the thought signatures and sent a placeholder to Google.
:func:`keep_signatures_of_tiers` tells LiteLLM which tier names point to a
Gemini model. A tier of another vendor still loses them.

Run it with Python 3.12, because LiteLLM has no wheels for 3.14 yet::

    uv run --no-project --python 3.12 --with "litellm[proxy]==1.103.0" \\
        python scripts/dev_up/run_model_router.py

**The spend log (task 6522).** When ``DEV_MODEL_SPEND_LOG`` names a file, the
router appends one JSON line to it for each model call: the time, the model,
the tier, the tokens, the price that LiteLLM gave and whether the call worked.
It writes no key, no prompt and no answer. ``dev_up.sh`` names
``.dev_up/model-spend.jsonl`` of the stack. ``evals/studio_builds/spend.py``
reads it, so an eval that spends YOUR key counts every call of the stack.

**The prices and the budget cap (task 6522).** LiteLLM's local price map has
no price for gemini-4-hydrogen, so LiteLLM prices its calls at 0. The runner
gives each model that ``_FALLBACK_RATES`` of ``answer_limits.py`` names (the
one rate table of the repo, READ from its source) its token price in the keyed
tier map. Each other model keeps the price of LiteLLM's map ("a price that the
map gives always wins"). When ``DEV_MODEL_MAX_BUDGET_USD`` holds a number, the
spend callback also refuses each new call once the calls of this router cost
that much. A call that LiteLLM prices at 0 counts toward the cap at the highest
rates of the table, never at 0.
LiteLLM's own ``max_budget`` does not bind with no database (measured on
2026-12-23), so the callback holds the cap. The count is in memory: a restart
of the router starts it at 0 again, and calls that run at the same time can
pass the cap by their own cost. An eval therefore also counts the spend log.

``--dry-run`` prints the plan (the provider, the config, the argv) and starts
nothing. It needs no LiteLLM. Fence: ``tests/unit/test_dev_model.py``.
"""

from __future__ import annotations

import atexit
import contextlib
import fnmatch
import importlib.util
import json
import math
import os
import signal
import stat
import sys
import tempfile
import threading
import time
import urllib.request
from collections import deque
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO

#: The only names that the runner takes from the key file.
KEY_NAMES = ("GEMINI_API_KEY", "ANTHROPIC_API_KEY")

HERE = Path(__file__).resolve().parent
REPO = Path(os.environ.get("DEV_MODEL_REPO") or HERE.parent.parent)
CONFIGS = {
    "gemini": HERE / "model_router.yaml",
    "anthropic": HERE / "model_router_anthropic.yaml",
}
PATCH = REPO / "apps/services/customer_console/customer_console/litellm_gemini4.py"
DEFAULT_KEY_FILE = Path.home() / ".metorite" / "secrets" / "llm.env"


def read_keys(path: Path) -> dict[str, str]:
    """The keys of :data:`KEY_NAMES` in *path*. Each line is ``NAME=value``,
    with an optional ``export`` and optional quotes. Other lines are skipped,
    so a key file can hold notes. A missing file gives an empty dict."""
    out: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return out
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("export "):
            line = line[len("export "):].strip()
        name, sep, value = line.partition("=")
        name = name.strip()
        if not sep or name not in KEY_NAMES:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        if value:
            out[name] = value
    return out


def provider_for(keys: dict[str, str]) -> str | None:
    """``gemini`` when a Gemini key is there, else ``anthropic``, else None."""
    if keys.get("GEMINI_API_KEY"):
        return "gemini"
    if keys.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    return None


class Redacted:
    """A text stream that writes ``***`` in place of each secret value."""

    def __init__(self, stream: TextIO, secrets: list[str]) -> None:
        self._stream = stream
        # The longest first, so a key that holds another key is masked whole.
        self._secrets = sorted({s for s in secrets if len(s) >= 8}, key=len, reverse=True)

    def write(self, text: str) -> int:
        for secret in self._secrets:
            text = text.replace(secret, "***")
        return self._stream.write(text)

    def __getattr__(self, name: str):  # flush, fileno, isatty, encoding
        return getattr(self._stream, name)


def apply_gemini4_patch() -> str:
    """Load the patch of task 5552 by path and apply it. Returns its outcome."""
    spec = importlib.util.spec_from_file_location("metorite_litellm_gemini4", PATCH)
    if spec is None or spec.loader is None:
        return "unavailable"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return str(module.apply())


def gemini_tiers(data: dict) -> tuple[set[str], set[str]]:
    """The names of a tier map: those that point only to Gemini models, and the
    others. A name can stand in the map more than once."""
    gemini: set[str] = set()
    other: set[str] = set()
    for model in data.get("model_list") or []:
        target = str((model.get("litellm_params") or {}).get("model") or "")
        (gemini if "gemini" in target.lower() else other).add(str(model.get("model_name") or ""))
    return gemini - other, other


def keep_signatures_of_tiers(data: dict) -> str:
    """Widen LiteLLM's check for a Gemini model with the tier names of *data*.

    A call that names its provider keeps the answer of LiteLLM, so the real
    call to another vendor still loses the signatures. Fails open, as the
    Gemini 4 patch does: then LiteLLM sends its placeholder, and calls work."""
    try:
        import litellm.utils as utils

        original = utils._is_gemini_model
    except (ImportError, AttributeError):
        return "unavailable"
    gemini, other = gemini_tiers(data)

    def _is_gemini_model(model: str | None, custom_llm_provider: str | None) -> bool:
        if original(model, custom_llm_provider):
            return True
        if custom_llm_provider or not model:
            return False
        if model in gemini or model in other:
            return model in gemini
        # A name that a pattern takes, such as "*" or "tier-*". When patterns of both match, it is no Gemini.
        return (any(fnmatch.fnmatchcase(model, name) for name in gemini)
                and not any(fnmatch.fnmatchcase(model, name) for name in other))

    utils._is_gemini_model = _is_gemini_model
    return "patched"


#: The one rate table of the repo. It is READ with ``ast``, never imported.
RATES_FILE = REPO / "apps/services/orchestrator/orchestrator/answer_limits.py"


def ceiling_of(rates: dict[str, tuple[float, float, float]]) -> tuple[float, float, float]:
    """The highest input, output and cache-read rate of the table: the price of a call that
    LiteLLM priced at 0, for the cap only. The spend log keeps the price that LiteLLM gave."""
    return (max(r[0] for r in rates.values()), max(r[1] for r in rates.values()),
            max(r[2] for r in rates.values()))


def read_rates(path: Path | None = None) -> dict[str, tuple[float, float, float]]:
    """``_FALLBACK_RATES`` (USD per input, output and cache-read token) of
    answer_limits.py, read from its source."""
    import ast

    tree = ast.parse((path or RATES_FILE).read_text(encoding="utf-8"))
    for node in tree.body:
        target = node.target if isinstance(node, ast.AnnAssign) else (
            node.targets[0] if isinstance(node, ast.Assign) and len(node.targets) == 1 else None)
        if isinstance(target, ast.Name) and target.id == "_FALLBACK_RATES" and node.value is not None:
            return {str(k): tuple(v) for k, v in ast.literal_eval(node.value).items()}
    raise RuntimeError(f"no _FALLBACK_RATES in {path or RATES_FILE}")


def budget_from(text: str | None) -> float | None:
    """The cap of ``DEV_MODEL_MAX_BUDGET_USD``: None when it is empty. A value
    that is not a positive number raises ValueError, so a typo never runs with
    no cap."""
    text = (text or "").strip()
    if not text:
        return None
    value = float(text)
    if not (value > 0 and math.isfinite(value)):
        raise ValueError(text)
    return value


def apply_prices(data: dict, rates: dict[str, tuple[float, float, float]]) -> dict:
    """Give each model of a tier map (LiteLLM proxy config) that *rates* names its
    token price. A model that *rates* does not name keeps the price of LiteLLM's
    map, and a price that the tier map already gives stays."""
    for model in data.get("model_list") or []:
        params = model.setdefault("litellm_params", {})
        name = str(params.get("model") or "").rsplit("/", 1)[-1].strip().lower()
        if name not in rates:
            continue
        rate_in, rate_out, rate_cached = rates[name]
        params.setdefault("input_cost_per_token", rate_in)
        params.setdefault("output_cost_per_token", rate_out)
        params.setdefault("cache_read_input_token_cost", rate_cached)
    return data


def keyed_config(config: Path, key: str,
                 rates: dict[str, tuple[float, float, float]] | None = None) -> Path:
    """A copy of *config* with *key* as the ``api_key`` of each model, in a new
    temp file of mode 0600. LiteLLM then sends the key per call, and the key is
    in no environment. The caller deletes the file (:func:`delete_when_up`).
    With *rates*, each text model also gets its price (:func:`apply_prices`)."""
    import yaml  # LiteLLM's environment has it. The dry run needs no yaml.

    data = yaml.safe_load(config.read_text(encoding="utf-8")) or {}
    if rates is not None:
        apply_prices(data, rates)
    for model in data.get("model_list") or []:
        model.setdefault("litellm_params", {})["api_key"] = key
    fd, name = tempfile.mkstemp(prefix="dev-model-", suffix=".yaml")  # mode 0600
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        yaml.safe_dump(data, out)
    return Path(name)


def sweep_old_configs(folder: Path | None = None) -> int:
    """Delete the keyed configs that an earlier router left, such as after a
    kill -9 or a Windows taskkill. Only the files of this user. Returns the
    count."""
    folder = folder or Path(tempfile.gettempdir())
    count = 0
    for old in folder.glob("dev-model-*.yaml"):
        try:
            if os.name == "nt" or old.stat().st_uid == os.getuid():
                old.unlink()
                count += 1
        except OSError:
            continue
    return count


def delete_when_up(path: Path, port: str, limit: float = 600.0) -> None:
    """Delete *path* when the router answers on *port*, or at exit. The router
    reads its config once, at the start, so the key leaves the disk then."""
    atexit.register(lambda: path.unlink(missing_ok=True))

    def watch() -> None:
        end = time.monotonic() + limit
        url = f"http://127.0.0.1:{port}/health/liveliness"
        while time.monotonic() < end and path.exists():
            try:
                with urllib.request.urlopen(url, timeout=2):  # the loopback port only
                    path.unlink(missing_ok=True)
                    return
            except OSError:
                time.sleep(1)

    threading.Thread(target=watch, name="dev-model-config-cleanup", daemon=True).start()


@contextlib.contextmanager
def _stop_waits() -> Iterator[None]:
    """Hold a stop back until the block ends, and then let it through.

    The keyed config exists for a moment before its cleanup is registered. A
    SIGTERM or a Ctrl-C in that moment left the key on disk (task 6808).
    Windows has no such mask, and there the next start sweeps the file.
    """
    if not hasattr(signal, "pthread_sigmask"):
        yield
        return
    old = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGINT})
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, old)


def _number(value: object) -> int:
    try:
        return max(0, int(value or 0))  # type: ignore[call-overload]
    except (TypeError, ValueError):
        return 0


def spend_row(kwargs: dict, response: object, ok: bool) -> dict:
    """One line of the spend log for one model call. It holds names, numbers and
    the time only: never the key, the prompt or the answer."""
    slo = kwargs.get("standard_logging_object") or {}
    usage = getattr(response, "usage", None)
    if usage is None and isinstance(response, dict):
        usage = response.get("usage")
    details = getattr(usage, "prompt_tokens_details", None)
    if details is None and isinstance(usage, dict):
        details = usage.get("prompt_tokens_details")
    cached = getattr(details, "cached_tokens", None)
    if cached is None and isinstance(details, dict):
        cached = details.get("cached_tokens")

    def from_usage(name: str) -> object:
        return getattr(usage, name, None) if not isinstance(usage, dict) else usage.get(name)

    cost = slo.get("response_cost", kwargs.get("response_cost"))
    return {
        "at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "model": str(slo.get("model") or kwargs.get("model") or ""),
        "group": str(slo.get("model_group") or ""),
        "prompt_tokens": _number(slo.get("prompt_tokens") or from_usage("prompt_tokens")),
        "completion_tokens": _number(slo.get("completion_tokens") or from_usage("completion_tokens")),
        "cached_tokens": _number(cached),
        "cost_usd": float(cost) if isinstance(cost, (int, float)) else None,
        "ok": ok,
    }


def append_spend(path: Path, row: dict) -> None:
    """Append one line. A write that fails never fails the model call."""
    try:
        with path.open("a", encoding="utf-8") as out:
            out.write(json.dumps(row, separators=(",", ":")) + "\n")
    except OSError as exc:
        print(f"run_model_router: the spend log {path} took no line: {exc}", file=sys.stderr, flush=True)


def budget_refusal(total: float, cap: float) -> Exception:
    """The error that refuses a call past the cap: HTTP 429 from the proxy."""
    text = f"the budget cap of this dev router is spent: USD {total:.4f} of USD {cap:g}"
    try:
        from fastapi import HTTPException
    except ImportError:  # the fake LiteLLM of a test has no fastapi
        return RuntimeError(text)
    return HTTPException(status_code=429, detail={"error": text})


def call_cost(row: dict, ceiling: tuple[float, float, float] | None) -> float:
    """The USD of one call for the cap: LiteLLM's price, or, when LiteLLM gave 0
    for tokens that were spent, the tokens at the *ceiling* rates."""
    given = row.get("cost_usd") or 0.0
    if given > 0 or ceiling is None:
        return float(given)
    prompt, cached = row["prompt_tokens"], min(row["cached_tokens"], row["prompt_tokens"])
    rate_in, rate_out, rate_cached = ceiling
    return (prompt - cached) * rate_in + cached * rate_cached + row["completion_tokens"] * rate_out


def install_spend_log(path: Path | None, cap: float | None = None,
                      ceiling: tuple[float, float, float] | None = None) -> object:
    """Add a LiteLLM callback that counts each call, writes it to *path* when
    there is one, and refuses each new call once the calls cost *cap* USD. The
    file is made at the start, so a reader knows that the log is on before the
    first call. Returns the callback."""
    import litellm
    from litellm.integrations.custom_logger import CustomLogger

    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()

    seen: deque[tuple[str, bool]] = deque(maxlen=2048)

    class SpendLog(CustomLogger):
        total = 0.0

        def _record(self, kwargs, response_obj, ok: bool) -> None:
            # The proxy calls both the sync and the async failure method for one failed try.
            # One line for each call id and outcome: a retry that fails and then works keeps
            # both lines, so the paid try counts (review of PR 4828).
            call_id = str((kwargs or {}).get("litellm_call_id") or "")
            if call_id:
                if (call_id, ok) in seen:
                    return
                seen.append((call_id, ok))
            row = spend_row(kwargs, response_obj, ok)
            self.total += call_cost(row, ceiling)
            if path is not None:
                append_spend(path, row)

        def log_success_event(self, kwargs, response_obj, start_time, end_time):
            self._record(kwargs, response_obj, True)

        def log_failure_event(self, kwargs, response_obj, start_time, end_time):
            self._record(kwargs, response_obj, False)

        async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):
            self._record(kwargs, response_obj, True)

        async def async_log_failure_event(self, kwargs, response_obj, start_time, end_time):
            self._record(kwargs, response_obj, False)

        async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
            if cap is not None and self.total >= cap:
                raise budget_refusal(self.total, cap)
            return data

    callback = SpendLog()
    litellm.callbacks.append(callback)
    return callback


def router_argv(config: Path, port: str) -> list[str]:
    """The argv for LiteLLM. It holds no key, by construction."""
    return ["litellm", "--config", str(config), "--host", "127.0.0.1", "--port", port]


def main(argv: list[str]) -> int:
    dry = "--dry-run" in argv
    key_file = Path(os.environ.get("DEV_MODEL_KEY_FILE") or DEFAULT_KEY_FILE).expanduser()
    port = os.environ.get("DEV_MODEL_PORT", "8080")
    if not port.isdigit():
        print("run_model_router: DEV_MODEL_PORT is not a port number", file=sys.stderr)
        return 2
    try:
        budget = budget_from(os.environ.get("DEV_MODEL_MAX_BUDGET_USD"))
    except ValueError:
        print("run_model_router: DEV_MODEL_MAX_BUDGET_USD is not a positive number of USD", file=sys.stderr)
        return 2
    keys = read_keys(key_file)
    provider = provider_for(keys)
    if provider is None:
        print(f"run_model_router: {key_file} holds no GEMINI_API_KEY and no "
              "ANTHROPIC_API_KEY. Make it with one line: GEMINI_API_KEY=<your key>",
              file=sys.stderr)
        return 2
    if os.name != "nt" and key_file.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        print(f"run_model_router: warning: other users can read {key_file}. "
              f"Run: chmod 600 {key_file}", file=sys.stderr)
    config = Path(os.environ.get("DEV_MODEL_CONFIG") or CONFIGS[provider])
    # From here on, no output can show a key.
    secrets = [*keys.values(), os.environ.get("LITELLM_MASTER_KEY", "")]
    sys.stdout = Redacted(sys.stdout, secrets)  # type: ignore[assignment]
    sys.stderr = Redacted(sys.stderr, secrets)  # type: ignore[assignment]
    print(f"run_model_router: provider {provider}, config {config}, "
          f"key names {sorted(keys)}", flush=True)
    if dry:
        print("run_model_router: argv " + " ".join(router_argv(config, port)), flush=True)
        return 0
    key = keys["GEMINI_API_KEY" if provider == "gemini" else "ANTHROPIC_API_KEY"]
    sweep_old_configs()
    # A stop while LiteLLM loads sends SIGTERM. Python's default ends the
    # process with no atexit, and the keyed config would stay on disk. This
    # handler exits through atexit. uvicorn installs its own handler later.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        rates = read_rates()
    except (OSError, RuntimeError, SyntaxError, ValueError) as exc:
        if budget is not None:
            print(f"run_model_router: no prices ({exc}), so the budget cap cannot count. Stop.",
                  file=sys.stderr, flush=True)
            return 2
        print(f"run_model_router: warning: no prices ({exc}). LiteLLM prices Gemini 4 at 0.",
              file=sys.stderr, flush=True)
        rates = None
    with _stop_waits():
        keyed = keyed_config(config, key, rates)
        delete_when_up(keyed, port)
    print(f"run_model_router: the Gemini 4 patch: {apply_gemini4_patch()}", flush=True)
    import yaml

    tiers = yaml.safe_load(config.read_text(encoding="utf-8")) or {}
    print(f"run_model_router: the signatures of the tier names: {keep_signatures_of_tiers(tiers)}", flush=True)
    spend_log = os.environ.get("DEV_MODEL_SPEND_LOG", "").strip()
    if spend_log or budget is not None:
        install_spend_log(Path(spend_log) if spend_log else None, budget,
                          ceiling_of(rates) if rates else None)
    if spend_log:
        print(f"run_model_router: the spend log: {spend_log}", flush=True)
    if budget is not None:
        print(f"run_model_router: the budget cap: USD {budget:g} (in memory, from 0 at each start)",
              flush=True)
    # The import comes after the patch, so LiteLLM loads the widened check.
    from litellm.proxy.proxy_cli import run_server

    sys.argv = router_argv(keyed, port)
    run_server()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
