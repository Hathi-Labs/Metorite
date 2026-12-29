"""The credit limit of an Aroh box (task 7139).

The rules (R7):

1. ``aroh-credit-limit`` renders ``1`` or an empty value into three settings of the
   Customer Console, so nobody can turn on one of them alone. A missing key is off.
2. ``infra.sh`` refuses another word, and it refuses ``on`` with no contact address.
3. No configuration file has it on before the yes of Ishaan on task 7139.
"""
from __future__ import annotations

import pytest

from tests.unit.test_aroh_seat_waiting_setting import GCP, _run, needs_bash
from tests.unit.test_aroh_self_signup import _env_of, _read

TEMPLATE = GCP / "env" / "customer_console.env.template"


def _block(text: str, first: str, last: str) -> str:
    start = text.index(first)
    return text[start:text.index("\n", text.index(last, start))]


@needs_bash
@pytest.mark.parametrize(("key", "want"), [
    ("on", "[1]"), ("off", "[]"), ("", "[]"), ("1", "FAIL"), ("ON", "FAIL")])
def test_the_limit_renders_one_or_none(key: str, want: str) -> None:
    block = _block(_read(GCP / "render_env.sh"), 'credit_limit="$(md_key', 'case "${credit_limit:-off}"')
    assert _run(f"md_key() {{ printf '%s' '{key}'; }}\n{block}\necho \"[$credit_limit]\"\n") == want


@needs_bash
@pytest.mark.parametrize(("key", "want"), [
    ("credits@example.com", "[credits@example.com]"), ("none", "[]"), ("", "[]"),
    ("a@b.com,c@d.com", "FAIL"), ("no address", "FAIL")])
def test_the_contact_is_one_address_or_none(key: str, want: str) -> None:
    block = _block(_read(GCP / "render_env.sh"), 'credit_contact="$(md_key', '[[ "$credit_contact"')
    assert _run(f"md_key() {{ printf '%s' '{key}'; }}\n{block}\necho \"[$credit_contact]\"\n") == want


@needs_bash
@pytest.mark.parametrize(("limit", "contact", "want"), [
    ("1", "", "FAIL"), ("1", "a@example.com", "ok"), ("", "", "ok")])
def test_the_box_refuses_a_limit_with_nobody_to_ask(limit: str, contact: str, want: str) -> None:
    line = _block(_read(GCP / "render_env.sh"), '[ -z "$credit_limit" ]', "needs aroh-credit-contact")
    assert _run(f"credit_limit='{limit}'\ncredit_contact='{contact}'\n{line}\necho ok\n") == want


def test_uvicorn_reads_the_stop_limit_from_the_env() -> None:
    from uvicorn.main import main

    assert _env_of(TEMPLATE)["UVICORN_TIMEOUT_GRACEFUL_SHUTDOWN"] == "20"
    assert main.context_settings["auto_envvar_prefix"] == "UVICORN"
    assert "timeout_graceful_shutdown" in {p.name for p in main.params}


@needs_bash
@pytest.mark.parametrize(("limit", "contact", "want"), [
    ("", "", "ok"), ("off", "none", "ok"), ("on", "credits@example.com", "ok"),
    ("on", "", "FAIL"), ("on", "none", "FAIL"), ("1", "credits@example.com", "FAIL"),
    ("off", "a@b.com,x=1", "FAIL")])
def test_infra_refuses_a_limit_with_nobody_to_ask(limit: str, contact: str, want: str) -> None:
    block = _block(_read(GCP / "infra.sh"), 'case "$AROH_CREDIT_LIMIT" in', "\nfi")
    end = block + "\nfi" if not block.endswith("fi") else block
    assert _run(f"AROH_CREDIT_LIMIT='{limit}'\nAROH_CREDIT_CONTACT='{contact}'\n{end}\necho ok\n") == want


def test_one_switch_moves_the_three_settings() -> None:
    env = _env_of(TEMPLATE)
    assert {k for k, v in env.items() if v == "{{var:CREDIT_LIMIT}}"} == {
        "CUSTOMER_CONSOLE_SPEND_GATE",
        "CUSTOMER_CONSOLE_SPEND_TO_LAST_CREDIT",
        "CUSTOMER_CONSOLE_BILL_CUT_ANSWERS",
    }
    assert env["CUSTOMER_CONSOLE_CREDIT_CONTACT"] == "{{var:CREDIT_CONTACT}}"
    assert env["CUSTOMER_CONSOLE_SHOW_CREDIT_PRICE"] == "1"
    render = _read(GCP / "render_env.sh")
    assert '  [CREDIT_LIMIT]="${credit_limit:-}"' in render
    assert '  [CREDIT_CONTACT]="${credit_contact:-}"' in render


def test_infra_always_writes_both_keys_and_no_file_has_the_limit_on() -> None:
    infra = _read(GCP / "infra.sh")
    assert 'm="$m,aroh-credit-limit=${AROH_CREDIT_LIMIT:-off}"' in infra
    assert 'm="$m,aroh-credit-contact=${AROH_CREDIT_CONTACT:-none}"' in infra
    for conf in GCP.glob("*.conf"):
        assert _env_of(conf).get("AROH_CREDIT_LIMIT", "off") == "off", conf.name
