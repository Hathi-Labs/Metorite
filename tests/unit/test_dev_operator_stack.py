"""The operator console on the local stack (OPC-PK-2b-i, task 7081).

Spec: ``project-docs/specs/operator_passkey_signin.md`` §5.4, done-when 91.
``scripts/dev_up.sh --operator`` starts it, and ``scripts/dev_mail_sink.py``
keeps its mail in a file. No case here needs Docker.
"""
from __future__ import annotations

import json
import os
import re
import smtplib
import stat
import subprocess
import sys
import threading
from email.message import EmailMessage
from pathlib import Path

import pytest
from customer_console.operator_passkey_config import signin_config

from tests.unit.test_dev_up import _fn, _held, _print_env, _run, needs_bash

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = (ROOT / "scripts" / "dev_up.sh").read_text(encoding="utf-8")
sys.path.insert(0, str(ROOT / "scripts"))

import dev_mail_sink  # noqa: E402


@needs_bash
def test_the_console_takes_the_values_of_the_stack(tmp_path: Path) -> None:
    """The real reader of the Console reads them, so a name that moves fails here."""
    env = _print_env(tmp_path)
    config = signin_config(env["console"])
    assert config.origin == env["operator"]["OPERATOR_CONSOLE_ORIGIN"] == "http://localhost:3450"
    assert config.rp_id == "localhost"
    assert config.bootstrap_email == "admin@example.com"
    for name in ("OPERATOR_PASSKEY_SIGNIN", "CUSTOMER_CONSOLE_OPERATOR_TOKEN"):
        assert env["console"][name] == env["operator"][name]


@needs_bash
def test_its_mail_stays_on_this_machine(tmp_path: Path) -> None:
    """A shell of a developer can hold a real key. It must not come in."""
    extra = {"OPERATOR_MAIL_TRANSPORT": "resend", "OPERATOR_MAIL_RESEND_KEY": "re_shell",
             "OPERATOR_MAIL_SMTP_HOST": "smtp.example.com"}
    console = _print_env(tmp_path, extra=extra)["console"]
    assert console["OPERATOR_MAIL_TRANSPORT"] == "smtp"
    assert console["OPERATOR_MAIL_SMTP_HOST"] == "127.0.0.1"
    assert "OPERATOR_MAIL_RESEND_KEY" not in console
    assert dev_mail_sink.HOST == "127.0.0.1"


@needs_bash
def test_each_secret_and_address_is_of_this_stack(tmp_path: Path) -> None:
    """A secret comes from the random token of the stack, and an address is local."""
    names = re.compile(r"KEY|SECRET|TOKEN|PASS|DSN|URL|ORIGIN|HOST")
    extra = {n: "from-the-shell" for n in (
        "CUSTOMER_CONSOLE_DATABASE_URL", "CUSTOMER_CONSOLE_URL", "CUSTOMER_CONSOLE_OPERATOR_TOKEN",
        "OPERATOR_CODE_SECRET", "OPERATOR_CONSOLE_STAFF_SECRET", "OPERATOR_CONSOLE_ORIGIN")}
    env = _print_env(tmp_path, extra=extra)
    checked = 0
    for section in ("console", "operator"):
        for name, value in env[section].items():
            if not names.search(name) or name in {"OPERATOR_PASSKEY_SIGNIN", "OPERATOR_PASSPHRASE_FALLBACK"}:
                continue
            checked += 1
            assert re.search(r"dev-preview$|^http://(localhost|127\.0\.0\.1):\d+$|@127\.0\.0\.1:\d+/console_dev$|^127\.0\.0\.1$", value), name
    assert checked == 9


@needs_bash
def test_a_plain_start_gets_none_of_it(tmp_path: Path) -> None:
    env = _print_env(tmp_path)
    for part in ("gateway", "web"):
        assert not [n for n in env[part] if n.startswith("OPERATOR_")]
    assert "MAIL" in _held(SCRIPT) and "CUSTOMER_CONSOLE" in _held(SCRIPT)
    assert "operator" not in _fn("cmd_up")
    # It reads no switch of production.
    assert "flag_env" not in _fn("console_env") + _fn("operator_env")


def test_stop_and_down_end_its_processes() -> None:
    for name in ("cmd_stop", "cmd_down"):
        assert "stop_operator" in _fn(name)
    stop = _fn("stop_operator")
    launched = re.findall(r"^\s*launch (\w+)", _fn("cmd_operator"), re.MULTILINE)
    assert sorted(launched) == ["console", "mail", "operator"]
    for name in launched:
        # On Windows, stop_one stops each listener of the port. So a plain --stop
        # must not go near a port that this command never opened.
        assert f'if [ -f "$STATE_DIR/{name}.pid" ]; then stop_one {name} ' in stop


@needs_bash
@pytest.mark.parametrize("name", [".env", ".env.local", ".env.development", ".env.development.local"])
def test_it_refuses_a_settings_file_that_next_reads(tmp_path: Path, name: str) -> None:
    app = tmp_path / "workbench" / "operator_console"
    app.mkdir(parents=True)
    (app / name).write_text("OPERATOR_GOOGLE_CLIENT_SECRET=x\n", encoding="utf-8")
    done = _run(tmp_path, "--operator")
    assert done.returncode == 1
    assert f"{name} exists, and Next.js reads it" in done.stderr


@needs_bash
def test_it_takes_no_copy_of_production(tmp_path: Path) -> None:
    done = _run(tmp_path, "--operator", "--data", "prod")
    assert done.returncode == 1
    assert "takes no --data prod" in done.stderr


@needs_bash
def test_it_refuses_a_stack_that_holds_the_copy_of_production(tmp_path: Path) -> None:
    state = tmp_path / ".dev_up" / "state"
    state.parent.mkdir()
    state.write_text("SLOT=7\nNAME=none\nTOKEN=x\nDATA=prod\n", encoding="utf-8")
    done = _run(tmp_path, "--operator")
    assert done.returncode == 1
    assert "this stack holds the prod data" in done.stderr


def test_the_mail_file_holds_the_mail_for_this_user_only(tmp_path: Path) -> None:
    kept = tmp_path / "mail.jsonl"
    with dev_mail_sink.Sink(0, kept) as sink:
        threading.Thread(target=sink.serve_forever, daemon=True).start()
        mail = EmailMessage()
        mail["From"], mail["To"], mail["Subject"] = "a@example.com", "b@example.com", "Your code"
        mail.set_content("Your code is 123456.\n.a line with a dot\n")
        for _ in range(2):
            with smtplib.SMTP("127.0.0.1", sink.server_address[1], timeout=10) as client:
                client.send_message(mail)
        sink.shutdown()
    lines = [json.loads(line) for line in kept.read_text(encoding="utf-8").splitlines()]
    assert len(lines) == 2
    assert lines[0]["to"] == ["b@example.com"]
    assert lines[0]["subject"] == "Your code"
    assert lines[0]["text"].replace("\r\n", "\n") == "Your code is 123456.\n.a line with a dot\n"
    if os.name == "posix":
        assert stat.S_IMODE(kept.stat().st_mode) == 0o600


@pytest.mark.parametrize("args", [[], ["x", "y"], ["1"]])
def test_the_mail_file_needs_a_port_and_a_path(args: list[str]) -> None:
    done = subprocess.run([sys.executable, ROOT / "scripts" / "dev_mail_sink.py", *args],
                          capture_output=True, text=True, timeout=30)
    assert done.returncode == 2
