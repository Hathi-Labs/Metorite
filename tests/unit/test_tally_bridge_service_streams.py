"""CONN-7a (task 5686): the Windows service starts with no console.

A Windows service host gives Python no ``sys.stdout`` and no ``sys.stderr``.
The build of 8 Dec crashed at every start, because the default logging config
of uvicorn calls ``sys.stdout.isatty()``. These tests start the real server
of the bridge in a child process with both streams set to None, and read
``/health``. The child also proves that the log goes to LOG_DIR/bridge.log.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import textwrap
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "apps" / "connectors" / "tally_bridge"
sys.path.insert(0, str(ROOT))

from tally_bridge import __main__ as cli  # noqa: E402

CHILD = textwrap.dedent(
    """
    import argparse, sys, threading, time
    import httpx
    from tally_bridge import __main__ as cli

    port = int(sys.argv[1])
    sys.stdout = None
    sys.stderr = None
    stop = threading.Event()
    result = {}

    def probe():
        # A cold Windows runner imports the server slowly. No proxy of the
        # environment may take the loopback call.
        end = time.monotonic() + 60
        with httpx.Client(trust_env=False, timeout=15) as client:
            while time.monotonic() < end and "code" not in result:
                try:
                    result["code"] = client.get(f"http://127.0.0.1:{port}/health").status_code
                except httpx.HTTPError as exc:
                    result["last"] = type(exc).__name__
                    time.sleep(0.2)
        stop.set()

    threading.Thread(target=probe, daemon=True).start()
    args = argparse.Namespace(
        windows=False, settings_file=None, dev_secret_file=None,
        dev_copy_key_file=None, dev_link_file=None, status_file=None,
    )
    code = cli._serve(args, stop=stop, need_secret=False)
    import os
    os.write(1, f"serve={code} health={result.get('code')} last={result.get('last')}\\n".encode())
    """
)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_the_server_starts_and_answers_health_with_no_stdout_and_no_stderr(tmp_path):
    port = _free_port()
    log_dir = tmp_path / "logs"
    env = {
        **os.environ,
        "PYTHONPATH": str(ROOT),
        "TALLY_BRIDGE_BIND_HOST": "127.0.0.1",
        "TALLY_BRIDGE_BIND_PORT": str(port),
        "TALLY_BRIDGE_TALLY_URL": "http://127.0.0.1:9",
        # /health asks Tally. Windows retries a refused port for about 2 s,
        # so the probe waits longer than the Tally timeout.
        "TALLY_BRIDGE_TALLY_TIMEOUT_S": "3",
        "TALLY_BRIDGE_LOG_DIR": str(log_dir),
        "TALLY_BRIDGE_COPY_DIR": "",
        "TALLY_BRIDGE_LINK_URL": "",
    }
    script = tmp_path / "child.py"
    script.write_text(CHILD, encoding="utf-8")
    done = subprocess.run(
        [sys.executable, str(script), str(port)],
        env=env,
        capture_output=True,
        timeout=120,
        check=False,
    )
    out = done.stdout.decode("utf-8", "replace")
    log_file = log_dir / cli.BRIDGE_LOG
    text = log_file.read_text(encoding="utf-8") if log_file.exists() else "(no bridge.log)"
    assert done.returncode == 0, (out, done.stderr.decode("utf-8", "replace"), text)
    assert "serve=0 health=200" in out, (out, text)
    # The log went to the file, not to a None stream.
    assert "uvicorn" in text or "tally_bridge" in text


def test_the_server_options_carry_no_uvicorn_logging_config():
    from tally_bridge.settings import Settings

    assert cli._server_options(Settings())["log_config"] is None


def test_the_service_log_folder_is_under_programdata_only_for_windows(monkeypatch, tmp_path):
    import argparse

    monkeypatch.setenv("PROGRAMDATA", str(tmp_path))
    assert cli._service_log_dir(argparse.Namespace(windows=False)) == ""
    got = Path(cli._service_log_dir(argparse.Namespace(windows=True)))
    assert got.name == "logs" and got.parent.parent == tmp_path
    monkeypatch.delenv("PROGRAMDATA")
    assert cli._service_log_dir(argparse.Namespace(windows=True)) == ""
