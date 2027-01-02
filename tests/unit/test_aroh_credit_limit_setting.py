"""The credit limit of an Aroh box (task 7139).

The rules (R7):

1. ``aroh-credit-limit`` renders ``1`` or an empty value into three settings of the
   Customer Console, so nobody can turn on one of them alone. A missing key is off.
2. ``infra.sh`` refuses another word, and it refuses ``on`` until the VM holds a
   contact address. No file holds the address, because the repository is public.
3. No configuration file has it on before the yes of Ishaan on task 7139.
"""
from __future__ import annotations

import re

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


def test_the_stop_ends_before_systemd_kills_the_console() -> None:
    """The wait plus the settle time stays under the time of the unit. The unit is
    the one place of the wait, so the env file does not name it."""
    from customer_console.main import STREAM_SETTLE_SECONDS

    unit = _read(GCP.parent / "hostinger" / "acb-customer-console.service")
    assert "UVICORN_TIMEOUT_GRACEFUL_SHUTDOWN" not in _env_of(TEMPLATE)
    (wait,) = re.findall(r"^ExecStart=.* --timeout-graceful-shutdown (\d+)$", unit, re.M)
    (kill,) = re.findall(r"^TimeoutStopSec=(\d+)$", unit, re.M)
    assert int(wait) + STREAM_SETTLE_SECONDS + 3 < int(kill)
    # The candidate of a release has the same wait. Its unit has the systemd default of 90 s.
    candidate = re.findall(
        r"customer_console\.main:app .*--timeout-graceful-shutdown (\d+)", _read(GCP / "release.sh"))
    assert candidate == [wait]


@needs_bash
@pytest.mark.parametrize(("value", "want"), [
    ("", "ok"), ("on", "ok"), ("off", "ok"), ("ON", "FAIL"), ("1", "FAIL"), ("on ", "FAIL")])
def test_infra_refuses_another_word(value: str, want: str) -> None:
    line = next(x for x in _read(GCP / "infra.sh").splitlines()
                if x.startswith('case "$AROH_CREDIT_LIMIT"'))
    assert _run(f"AROH_CREDIT_LIMIT='{value}'\n{line}\necho ok\n") == want


def test_the_log_of_unknown_sign_ins_waits_for_its_own_yes() -> None:
    """Task 711: it stores addresses of strangers, so the line stays a comment."""
    name = "CUSTOMER_CONSOLE_RECORD_UNROUTED_SIGNINS"
    assert name not in _env_of(TEMPLATE)
    assert f"# {name}=" in _read(TEMPLATE)


def _infra(vm: str, call: str) -> str:
    """Run the two functions of ``infra.sh`` with a ``gcloud`` that answers *vm*."""
    text = _read(GCP / "infra.sh")
    start = text.index("credit_contact_on_vm() {")
    block = text[start:text.index("\n# ── configure:", start)]
    head = (
        "conf=x AROH_VM=vm AROH_ZONE=z P=()\nnote() { echo \"$*\"; }\n"
        f"gcloud() {{ case \"$*\" in *describe*) printf '%s' '{vm}' ;; "
        "*) f=\"${*##*aroh-credit-contact=}\"; echo \"stored $(wc -c < \"$f\")\" >&2 ;; esac; }\n")
    return _run(f"{head}{block}\n{call}\n")


@needs_bash
@pytest.mark.parametrize(("limit", "vm", "want"), [
    ("", "{}", "ok"), ("off", "{}", "ok"), ("on", "{}", "FAIL"),
    ("on", '{"metadata": {"items": [{"key": "aroh-credit-contact", "value": "none"}]}}', "FAIL"),
    ("on", '{"metadata": {"items": [{"key": "aroh-credit-contact", "value": "a@example.com"}]}}', "ok"),
])
def test_configure_refuses_a_limit_with_nobody_to_ask(limit: str, vm: str, want: str) -> None:
    assert _infra(vm, f"AROH_CREDIT_LIMIT='{limit}'\nrequire_credit_contact\necho ok") == want


def test_configure_asks_before_it_writes() -> None:
    """The refusal above helps nobody when ``configure`` does not call it."""
    text = _read(GCP / "infra.sh")
    body = text[text.index("\nconfigure() {"):]
    body = body[:body.index("\n}\n")]
    assert body.index("\n  require_credit_contact\n") < body.index("add-metadata")


@needs_bash
@pytest.mark.parametrize(("typed", "good"), [
    ("credits@example.com", True), ("", False), ("two@example.com,x=1", False), ("no address", False)])
def test_the_address_comes_from_stdin_and_shows_nowhere(typed: str, good: bool) -> None:
    seen = _infra("{}", f"credit_contact <<< '{typed}'")
    assert ("is on vm" in seen) == good
    assert "example.com" not in seen


def test_no_file_of_the_repository_names_the_address() -> None:
    """The repository is public. The address lives on the VM only."""
    for conf in GCP.glob("*.conf"):
        assert "CREDIT_CONTACT" not in _read(conf), conf.name
    assert "aroh-credit-contact=${" not in _read(GCP / "infra.sh")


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


def test_infra_always_writes_the_key_and_no_file_has_the_limit_on() -> None:
    infra = _read(GCP / "infra.sh")
    assert 'm="$m,aroh-credit-limit=${AROH_CREDIT_LIMIT:-off}"' in infra
    for conf in GCP.glob("*.conf"):
        assert _env_of(conf).get("AROH_CREDIT_LIMIT", "off") == "off", conf.name
