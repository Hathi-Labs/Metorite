"""CONN-7i (task 5792): the ``setup-pipe-check`` command and its smoke fences.

The command asks the setup pipe for a key the way the tray does, and says
only PIPE OK or the class of the error. It never prints the key.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "apps" / "connectors" / "tally_bridge"
sys.path.insert(0, str(ROOT))

from tally_bridge import __main__ as cli  # noqa: E402

KEY = "K" * 43
URL = f"http://127.0.0.1:8765/setup?k={KEY}"
SMOKE = (ROOT / "installer" / "smoke.ps1").read_text(encoding="utf-8")
WINDOWS_WORKFLOW = (REPO / ".github/workflows/tally-bridge-windows.yml").read_text(encoding="utf-8")


def test_a_pipe_that_gives_a_key_prints_pipe_ok_and_no_key(capsys, caplog):
    caplog.set_level(logging.DEBUG)
    assert cli._setup_pipe_check(lambda: URL) == 0
    out, err = capsys.readouterr()
    assert out.strip() == "PIPE OK"
    for text in (out, err, caplog.text):
        assert KEY not in text
        assert "127.0.0.1" not in text


def test_a_pipe_with_no_answer_exits_1(capsys):
    assert cli._setup_pipe_check(lambda: None) == 1
    out, _ = capsys.readouterr()
    assert "PIPE OK" not in out
    assert "NoAnswer" in out


def test_a_pipe_failure_names_only_the_class(capsys, caplog):
    def boom():
        raise OSError(f"broken {URL}")

    caplog.set_level(logging.DEBUG)
    assert cli._setup_pipe_check(boom) == 1
    out, err = capsys.readouterr()
    assert "OSError" in out
    assert "PIPE OK" not in out
    for text in (out, err, caplog.text):
        assert KEY not in text
        assert "broken" not in text


def test_main_dispatches_the_command(monkeypatch, capsys):
    monkeypatch.setattr(cli, "_setup_pipe_check", lambda: 0)
    assert cli.main(["setup-pipe-check"]) == 0


def test_the_command_uses_the_pipe_of_the_tray(monkeypatch, capsys):
    from tally_bridge.tray import app as tray_app

    monkeypatch.setattr(tray_app, "request_setup_key", lambda: URL)
    assert cli._setup_pipe_check() == 0
    assert capsys.readouterr().out.strip() == "PIPE OK"


def test_smoke_runs_the_pipe_check_in_every_run():
    assert "function Test-Pipe" in SMOKE
    assert "setup-pipe-check" in SMOKE
    assert '"PIPE OK"' in SMOKE
    assert "AddSeconds(30)" in SMOKE.split("function Test-Pipe")[1].split("function Test-Window")[0]
    call = SMOKE.index("\n    Test-Pipe\n")
    assert call > SMOKE.index("PASS: the installed service runs and answers /health.")
    # Not inside the ShotDir branch, and inside the try that ends in the uninstall.
    assert "if ($ShotDir) { Test-Pipe" not in SMOKE
    assert SMOKE.index("\ntry {") < call < SMOKE.index("} finally {\n    $unins")
    body = SMOKE.split("function Test-Pipe")[1].split("function Test-Window")[0]
    assert "Show-Evidence" in body
    assert "throw" in body
    # The pass test needs the exit code AND the exact output, in the loop and
    # in the final check. Dropping one half would let a failed check pass.
    assert 'if ($code -eq 0 -and $out -eq "PIPE OK") { break }' in body
    assert 'if ($code -ne 0 -or $out -ne "PIPE OK") {' in body
    assert "$code = $LASTEXITCODE" in body


def test_the_window_job_fails_without_a_window_capture():
    assert 'window-shots\\window.png"))' in WINDOWS_WORKFLOW
    assert "saved no window.png" in WINDOWS_WORKFLOW
