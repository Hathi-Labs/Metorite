"""OPC-ID-9b (task 7018): ``OPERATOR_CUSTOMER_SCOPE`` on an Aroh box.

The rules (R7):

1. The metadata key ``aroh-operator-customer-scope`` renders ``report``,
   ``enforce`` or an empty value in the env of the Customer Console. A missing
   key is off.
2. ``infra.sh`` refuses ``enforce`` without the named sign-in, and beside the
   staff secret. That secret names nobody, so it has all customers.
3. No box has it on, until Ishaan approves the flip.
"""
from __future__ import annotations

import pytest

from tests.unit.test_aroh_seat_waiting_setting import GCP, _run, needs_bash
from tests.unit.test_aroh_self_signup import _env_of, _read


@needs_bash
@pytest.mark.parametrize(("key", "want"), [
    ("report", "[report]"), ("enforce", "[enforce]"), ("off", "[]"), ("", "[]"), ("none", "[]"),
    # The render stops there, so nothing prints.
    ("on", ""), ("1", ""), ("ENFORCE", "")])
def test_the_key_renders_the_mode_or_none(key: str, want: str) -> None:
    text = _read(GCP / "render_env.sh")
    reader = text[text.index("operator_setting() {"):text.index("operator_domain='")]
    start = text.index('operator_customer_scope="$(operator_setting aroh-operator-customer-scope')
    block = text[start:text.index("\n# ", start)]
    out = _run(f"fail() {{ exit 1; }}\nmd_key() {{ printf '%s' '{key}'; }}\n{reader}\n{block}\n"
               'echo "[$operator_customer_scope]"\n')
    assert out == want


@needs_bash
@pytest.mark.parametrize(("value", "identity", "fallback", "want"), [
    ("", "", "", "ok"), ("off", "off", "on", "ok"), ("report", "", "on", "ok"), ("on", "on", "off", "FAIL"),
    ("enforce", "on", "off", "ok"), ("enforce", "on", "", "ok"),
    ("enforce", "on", "on", "FAIL"), ("enforce", "off", "off", "FAIL"), ("enforce", "", "", "FAIL")])
def test_infra_refuses_enforce_without_names_or_beside_the_staff_secret(
        value: str, identity: str, fallback: str, want: str) -> None:
    text = _read(GCP / "infra.sh")
    start = text.index('case "$AROH_OPERATOR_CUSTOMER_SCOPE" in')
    block = text[start:text.index('\ncmd="${1:-plan}"', start)]
    assert _run(f"AROH_OPERATOR_CUSTOMER_SCOPE='{value}'\nAROH_OPERATOR_IDENTITY='{identity}'\n"
                f"AROH_OPERATOR_PASSPHRASE_FALLBACK='{fallback}'\n{block}\necho ok\n") == want


def test_only_the_env_of_the_console_names_the_value() -> None:
    assert '  [OPERATOR_CUSTOMER_SCOPE]="${operator_customer_scope:-}"' in _read(GCP / "render_env.sh")
    named = {t.name: _env_of(t)["OPERATOR_CUSTOMER_SCOPE"]
             for t in (GCP / "env").glob("*.template") if "OPERATOR_CUSTOMER_SCOPE" in _env_of(t)}
    assert named == {"customer_console.env.template": "{{var:OPERATOR_CUSTOMER_SCOPE}}"}
    assert _env_of(GCP.parent / "hostinger" / "customer_console.env.example")["OPERATOR_CUSTOMER_SCOPE"] == ""


def test_infra_always_writes_the_key_and_no_box_has_it_on_yet() -> None:
    assert 'm="$m,aroh-operator-customer-scope=${AROH_OPERATOR_CUSTOMER_SCOPE:-off}"' in _read(GCP / "infra.sh")
    for conf in GCP.glob("*.conf"):
        assert _env_of(conf).get("AROH_OPERATOR_CUSTOMER_SCOPE", "off") == "off", conf.name
