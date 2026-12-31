"""ops_console_flags.py (task 7073): the Console settings of `infra.sh flags`.

Project viewers read the output, so these tests hold three things. Only the
fixed names print. No text of an env file prints. The state is what the
service itself does with the value. The run through the agent is in
test_aroh_release_agent.py.
"""
from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "deploy" / "gcp" / "ops_console_flags.py"
UI = ROOT / "workbench" / "operator_console" / "src" / "lib"

_spec = importlib.util.spec_from_file_location("ops_console_flags", SCRIPT)
assert _spec and _spec.loader
flags = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(flags)

NAMES = [name for _, name, _ in flags.SETTINGS]
VALUES = ["", "0", "1", "on", "off", "On", "TRUE", "false", "yes", "no", "report", "enforce", "maybe", " 1 "]
SECRET_WORDS = re.compile(r"SECRET|TOKEN|PASSWORD|PASSWD|KEY|DSN|DATABASE|URL|EMAIL|CREDENTIAL|DOMAIN|_ID$|_HD$"
                          r"|PASS(?!PHRASE_FALLBACK$)|PWD|COOKIE|AUTH|PEPPER|SALT")


def _run(tmp_path: Path, console: str | None, operator: str | None) -> subprocess.CompletedProcess[str]:
    paths = []
    for name, text in (("console.env", console), ("operator.env", operator)):
        path = tmp_path / name
        if text is not None:
            path.write_text(text, encoding="utf-8")
        paths.append(str(path))
    return subprocess.run([sys.executable, "-I", str(SCRIPT), *paths], capture_output=True, text=True, timeout=30)


def test_the_list_is_fixed_and_holds_no_secret_name() -> None:
    assert len(NAMES) == len(set(NAMES))
    for name in ("CUSTOMER_CONSOLE_SPEND_GATE", "OPERATOR_CLEAN_START"):
        assert name in NAMES
    for name in NAMES:
        assert not SECRET_WORDS.search(name), f"{name} looks like a secret, so it may not print"


def test_only_listed_names_print_and_never_a_value(tmp_path: Path) -> None:
    mark = "zz-private-zz"
    console = "\n".join([
        f"SAMPLE_DATABASE_URL=postgresql://o:{mark}@db/console",
        f"CUSTOMER_CONSOLE_OPERATOR_TOKEN={mark}",
        "OPERATOR_NEW_SWITCH=1",
        "OPERATOR_IDENTITY_ENABLED=1",  # a name of the other file
        *(f"{name}={mark}" for part, name, _ in flags.SETTINGS if part == "console"),
    ])
    r = _run(tmp_path, console, f"OPERATOR_CONSOLE_STAFF_SECRET={mark}\nOPERATOR_IDENTITY_ENABLED={mark}\n")
    assert r.returncode == 0 and r.stderr == ""
    *rows, last = r.stdout.splitlines()
    assert [row.split()[0] for row in rows] == NAMES
    assert {row.split()[1] for row in rows} <= {"on", "off", "report", "enforce"}
    assert "OPERATOR_IDENTITY_ENABLED off" in rows
    assert last.startswith("AROH-CONSOLE-FLAGS-SUMMARY settings=12 ")
    assert mark not in r.stdout


def test_an_absent_setting_prints_its_default(tmp_path: Path) -> None:
    r = _run(tmp_path, "# CUSTOMER_CONSOLE_SPEND_GATE=1\nexport OPERATOR_CLEAN_START=1\n", "")
    on = [row for row in r.stdout.splitlines()[:-1] if not row.endswith(" off")]
    assert on == ["CUSTOMER_CONSOLE_PROMPT_CACHE on"]


def test_the_last_line_wins_and_quotes_go(tmp_path: Path) -> None:
    r = _run(tmp_path, "OPERATOR_USAGE=1\nOPERATOR_USAGE=0\nCUSTOMER_CONSOLE_SPEND_GATE=\"on\"\n", "")
    assert "OPERATOR_USAGE off" in r.stdout and "CUSTOMER_CONSOLE_SPEND_GATE on" in r.stdout


def test_a_space_round_the_equals_sign_counts(tmp_path: Path) -> None:
    """systemd takes these lines, so a switch that is on may not print off."""
    r = _run(tmp_path, "OPERATOR_CLEAN_START =1\nCUSTOMER_CONSOLE_PROMPT_CACHE = 0\nOPERATOR_USAGE=1\nOPERATOR_USAGE =0\n",
             "OPERATOR_PASSPHRASE_FALLBACK = 1\n")
    for row in ("OPERATOR_CLEAN_START on", "CUSTOMER_CONSOLE_PROMPT_CACHE off", "OPERATOR_USAGE off",
                "OPERATOR_PASSPHRASE_FALLBACK on"):
        assert row in r.stdout.splitlines()


def test_an_export_line_counts_only_for_the_operator_app(tmp_path: Path) -> None:
    """systemd ignores it. Next loads .env.local itself and takes it."""
    r = _run(tmp_path, "export OPERATOR_USAGE=1\n", "export OPERATOR_IDENTITY_ENABLED=1\n")
    assert "OPERATOR_USAGE off" in r.stdout and "OPERATOR_IDENTITY_ENABLED on" in r.stdout
    for plain, state in (("0", "off"), ("1", "on")):  # the plain line wins, in each order
        other = "1" if plain == "0" else "0"
        lines = [f"OPERATOR_IDENTITY_ENABLED={plain}\n", f"export OPERATOR_IDENTITY_ENABLED={other}\n"]
        for text in ("".join(lines), "".join(reversed(lines))):
            assert f"OPERATOR_IDENTITY_ENABLED {state}" in _run(tmp_path, "", text).stdout


@pytest.mark.parametrize("missing", ["console", "operator"])
def test_a_missing_file_is_an_error_and_never_off(tmp_path: Path, missing: str) -> None:
    r = _run(tmp_path, None if missing == "console" else "", None if missing == "operator" else "")
    assert r.returncode == 3
    assert f"AROH-CONSOLE-FLAGS {missing}: no env file" in r.stdout
    for part, name, _ in flags.SETTINGS:
        assert (f"{name} " in r.stdout) == (part != missing)


def test_it_takes_no_name_to_look_up(tmp_path: Path) -> None:
    r = subprocess.run([sys.executable, "-I", str(SCRIPT), "CUSTOMER_CONSOLE_OPERATOR_TOKEN"],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 2 and r.stdout == "AROH-CONSOLE-FLAGS-SUMMARY settings=0 rc=2\n"


@pytest.mark.parametrize("value", VALUES)
def test_the_state_is_what_the_console_does(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, value: str) -> None:
    from customer_console import cut_answer, main, operators, prompt_cache

    def word(on: bool) -> str:
        return "on" if on else "off"

    served = {
        "CUSTOMER_CONSOLE_APP_RESOLVE_ACTIVATES_INVITED": lambda: word(main._app_resolve_activates_invited()),
        "CUSTOMER_CONSOLE_BILL_CUT_ANSWERS": lambda: word(cut_answer.bill_cut_answers()),
        "CUSTOMER_CONSOLE_SPEND_TO_LAST_CREDIT": lambda: word(main._to_last_credit()),
        "CUSTOMER_CONSOLE_PROMPT_CACHE": lambda: word(prompt_cache.prompt_cache_on()),
        "CUSTOMER_CONSOLE_SPEND_GATE": lambda: word(main._spend_gate_enabled()),
        "OPERATOR_CLEAN_START": lambda: word(main._clean_start_on()),
        "OPERATOR_CUSTOMER_SCOPE": operators.customer_scope_mode,
        "OPERATOR_SUPER_ADMIN": lambda: word(operators.super_admin_enabled()),
        "OPERATOR_USAGE": lambda: word(_usage_on(main)),
    }
    assert set(served) == {name for part, name, _ in flags.SETTINGS if part == "console"}
    for name in served:
        monkeypatch.setenv(name, value)
    rows = _run(tmp_path, "".join(f"{name}={value}\n" for name in served), "").stdout.splitlines()
    for name, read in served.items():
        assert f"{name} {read()}" in rows


def _usage_on(main) -> bool:
    from fastapi import HTTPException

    try:
        main._usage_served()
    except HTTPException:
        return False
    return True


def test_the_operator_app_reads_its_settings_as_on_words() -> None:
    """Its three switches are on for the same four words, and off for the rest."""
    words = 'const TRUTHY = new Set(["1", "true", "yes", "on"]);'
    source = {name: (UI / name).read_text(encoding="utf-8") for name in ("identity.ts", "provision.ts")}
    assert all(words in text for text in source.values())
    assert {"1", "true", "yes", "on"} == flags.TRUE
    operator = [(name, reader) for part, name, reader in flags.SETTINGS if part == "operator"]
    assert all(reader is flags.off_unless_true for _, reader in operator)
    for name, _ in operator:
        assert any(f'"{name}"' in text for text in source.values()), name


def test_bootstrap_installs_it_and_the_agent_runs_it() -> None:
    gcp = SCRIPT.parent
    assert "ops_console_flags.py:ops_console_flags.py" in (gcp / "bootstrap.sh").read_text(encoding="utf-8")
    assert '"$LIB/ops_console_flags.py"' in (gcp / "aroh-ops-agent.sh").read_text(encoding="utf-8")
