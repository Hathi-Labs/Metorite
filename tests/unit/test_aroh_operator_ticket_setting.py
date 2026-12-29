"""OPC-ID-6 (task 6975): ``GATEWAY_OPERATOR_TICKET`` on an Aroh box.

The rules (R7):

1. One metadata key, ``aroh-operator-ticket``, renders the same word for the
   gateway and for the operator console. A missing key is ``off``.
2. ``infra.sh`` refuses a word that is no mode, and a mode with no box key.
3. The box key holds ``door_redeem`` only while the mode is not ``off``.
4. No box has it on, until Ishaan approves the flip (task 6976).
"""
from __future__ import annotations

import pytest

from tests.unit.test_aroh_seat_waiting_setting import GCP, _run, needs_bash
from tests.unit.test_aroh_self_signup import _env_of, _read


@needs_bash
@pytest.mark.parametrize(("key", "want"), [
    ("", "[off]"), ("none", "[off]"), ("off", "[off]"), ("report", "[report]"),
    ("require", "[require]"), ("on", ""), ("REPORT", "")])
def test_the_key_renders_one_mode(key: str, want: str) -> None:
    text = _read(GCP / "render_env.sh")
    reader = text[text.index("operator_setting() {"):text.index("operator_domain='")]
    start = text.index('operator_ticket="$(operator_setting aroh-operator-ticket')
    block = text[start:text.index("\n# ", start)]
    assert _run(f"md_key() {{ printf '%s' '{key}'; }}\n{reader}\n{block}\n"
                'echo "[$operator_ticket]"\n') == want


@needs_bash
@pytest.mark.parametrize(("value", "box_key", "want"), [
    ("", "", "ok"), ("off", "", "ok"), ("report", "on", "ok"), ("require", "on", "ok"),
    ("report", "", "FAIL"), ("require", "off", "FAIL"), ("on", "on", "FAIL")])
def test_infra_refuses_a_wrong_word_and_a_mode_with_no_box_key(
        value: str, box_key: str, want: str) -> None:
    text = _read(GCP / "infra.sh")
    start = text.index('case "$AROH_OPERATOR_TICKET" in')
    block = text[start:text.index("\nesac", start) + len("\nesac")]
    assert _run(f"AROH_OPERATOR_TICKET='{value}'\nAROH_CC_DEPLOYMENT_KEY='{box_key}'\n"
                f"{block}\necho ok\n") == want


@needs_bash
@pytest.mark.parametrize(("key", "want"), [
    ("", "[base]"), ("off", "[base]"), ("report", "[base,door_redeem]"),
    ("require", "[base,door_redeem]"), ("on", "[base]"), ("REQUIRE", "[base]")])
def test_the_box_key_can_redeem_only_while_the_mode_is_not_off(key: str, want: str) -> None:
    text = _read(GCP / "cc_key.sh")
    assert "door_redeem" not in next(
        x for x in text.splitlines() if x.startswith("CC_KEY_BASE_CAPS="))
    start = text.index('ticket="$(md_key instance/attributes/aroh-operator-ticket)"')
    block = text[start:text.index("\nesac", start) + len("\nesac")]
    assert _run(f"md_key() {{ printf '%s' '{key}'; }}\nCC_KEY_CAPS=base\n{block}\n"
                'echo "[$CC_KEY_CAPS]"\n') == want


def test_the_gateway_and_the_console_app_read_one_value() -> None:
    assert '  [OPERATOR_TICKET]="${operator_ticket:-off}"' in _read(GCP / "render_env.sh")
    named = {t.name: _env_of(t)["GATEWAY_OPERATOR_TICKET"]
             for t in (GCP / "env").glob("*.template") if "GATEWAY_OPERATOR_TICKET" in _env_of(t)}
    assert named == dict.fromkeys(
        ("app.env.template", "operator_console.env.local.template"), "{{var:OPERATOR_TICKET}}")


def test_infra_always_writes_the_key_and_no_box_has_it_on_yet() -> None:
    assert 'm="$m,aroh-operator-ticket=${AROH_OPERATOR_TICKET:-off}"' in _read(GCP / "infra.sh")
    for conf in GCP.glob("*.conf"):
        assert _env_of(conf).get("AROH_OPERATOR_TICKET", "off") == "off", conf.name
