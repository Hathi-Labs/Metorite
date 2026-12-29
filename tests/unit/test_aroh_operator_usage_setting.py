"""USG-1 (task 7034): ``OPERATOR_USAGE`` on an Aroh box.

The rules (R7):

1. The metadata key ``aroh-operator-usage`` renders ``1`` or an empty value in
   the env of the Customer Console. A missing key is off.
2. ``infra.sh`` refuses a value that is not ``on`` or ``off``.
3. No box has it on, until Ishaan approves the flip.
"""
from __future__ import annotations

import pytest

from tests.unit.test_aroh_seat_waiting_setting import GCP, _run, needs_bash
from tests.unit.test_aroh_self_signup import _env_of, _read


@needs_bash
@pytest.mark.parametrize(("key", "want"), [
    ("on", "[1]"), ("off", "[]"), ("", "[]"), ("1", "FAIL"), ("ON", "FAIL")])
def test_the_key_renders_one_or_none(key: str, want: str) -> None:
    text = _read(GCP / "render_env.sh")
    start = text.index('operator_usage="$(md_key instance/attributes/aroh-operator-usage)"')
    block = text[start:text.index("\n# ", start)]
    assert _run(f"md_key() {{ printf '%s' '{key}'; }}\n{block}\necho \"[$operator_usage]\"\n") == want


@needs_bash
@pytest.mark.parametrize(("value", "want"), [("", "ok"), ("on", "ok"), ("off", "ok"), ("1", "FAIL")])
def test_infra_refuses_another_word(value: str, want: str) -> None:
    text = _read(GCP / "infra.sh")
    start = text.index('case "$AROH_OPERATOR_USAGE" in')
    line = text[start:text.index("\n", start)]
    assert _run(f"AROH_OPERATOR_USAGE='{value}'\n{line}\necho ok\n") == want


def test_the_console_env_names_the_value_and_the_other_env_files_do_not() -> None:
    assert '  [OPERATOR_USAGE]="${operator_usage:-}"' in _read(GCP / "render_env.sh")
    named = {t.name: _env_of(t)["OPERATOR_USAGE"]
             for t in (GCP / "env").glob("*.template") if "OPERATOR_USAGE" in _env_of(t)}
    assert named == {"customer_console.env.template": "{{var:OPERATOR_USAGE}}"}
    assert _env_of(GCP.parent / "hostinger" / "customer_console.env.example")["OPERATOR_USAGE"] == ""


def test_infra_always_writes_the_key_and_no_box_has_it_on_yet() -> None:
    assert 'm="$m,aroh-operator-usage=${AROH_OPERATOR_USAGE:-off}"' in _read(GCP / "infra.sh")
    for conf in GCP.glob("*.conf"):
        assert _env_of(conf).get("AROH_OPERATOR_USAGE", "off") == "off", conf.name
