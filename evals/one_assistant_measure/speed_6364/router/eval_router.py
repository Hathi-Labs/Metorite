"""Eval-only local router for task 6364. Reuses scripts/dev_up/run_model_router.py.
Usage: DEV_MODEL_REPO=<wt> STACK_CONFIG=<yaml> DEV_MODEL_PORT=<port> LITELLM_MASTER_KEY=... python eval_router.py
Each model gets the api_key of its provider prefix. No key goes on argv, env or a log."""
import os, sys, signal
from pathlib import Path
repo = Path(os.environ["DEV_MODEL_REPO"])
sys.path.insert(0, str(repo / "scripts" / "dev_up"))
import run_model_router as r  # noqa: E402
import yaml  # noqa: E402

PREFIX = {"gemini/": "GEMINI_API_KEY", "anthropic/": "ANTHROPIC_API_KEY", "deepseek/": "DEEPSEEK_API_KEY"}

def main() -> int:
    key_file = Path(os.environ.get("DEV_MODEL_KEY_FILE") or r.DEFAULT_KEY_FILE).expanduser()
    keys = {}
    for line in key_file.read_text(encoding="utf-8").splitlines():
        n, sep, v = line.partition("=")
        if sep and n.strip() in PREFIX.values() and v.strip():
            keys[n.strip()] = v.strip().strip('"').strip("'")
    secrets = [*keys.values(), os.environ.get("LITELLM_MASTER_KEY", "")]
    sys.stdout = r.Redacted(sys.stdout, secrets)
    sys.stderr = r.Redacted(sys.stderr, secrets)
    cfg = yaml.safe_load(Path(os.environ["STACK_CONFIG"]).read_text(encoding="utf-8"))
    missing = set()
    for m in cfg["model_list"]:
        model = m["litellm_params"]["model"]
        for p, name in PREFIX.items():
            if model.startswith(p):
                if name in keys:
                    m["litellm_params"]["api_key"] = keys[name]
                else:
                    missing.add(name)
    print(f"eval_router: key names {sorted(keys)}; missing {sorted(missing)}", flush=True)
    import tempfile
    fd, tmp = tempfile.mkstemp(prefix="eval-router-", suffix=".yaml")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        yaml.safe_dump(cfg, fh)
    os.chmod(tmp, 0o600)
    port = os.environ.get("DEV_MODEL_PORT", "18471")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    r.delete_when_up(Path(tmp), port)
    print(f"eval_router: the Gemini 4 patch: {r.apply_gemini4_patch()}", flush=True)
    from litellm.proxy.proxy_cli import run_server
    sys.argv = r.router_argv(Path(tmp), port)
    run_server()
    return 0

if __name__ == "__main__":
    sys.exit(main())
