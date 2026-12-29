"""OPC-ID-9a (task 7017): ``OPERATOR_SUPER_ADMIN`` on an Aroh box.

The rules (R7):

1. The metadata key ``aroh-operator-super-admin`` renders ``1`` or an empty value
   in the env of the Customer Console. A missing key is off.
2. ``infra.sh`` refuses ``on`` without the named sign-in, and beside the staff
   secret. The render keeps such a key off.
3. No box has it on, until Ishaan approves the flip.
"""
from __future__ import annotations

import pytest

from tests.unit.test_aroh_seat_waiting_setting import GCP, _run, needs_bash
from tests.unit.test_aroh_self_signup import _env_of, _read


@needs_bash
@pytest.mark.parametrize(("key", "identity", "fallback", "want"), [
    ("on", "1", "", "[1]"), ("on", "", "", "[]"), ("on", "1", "1", "[]"), ("on", "", "1", "[]"),
    ("off", "1", "", "[]"), ("", "1", "", "[]"), ("none", "1", "", "[]"),
    # The render stops there, so nothing prints.
    ("1", "1", "", ""), ("ON", "1", "", "")])
def test_the_key_renders_one_or_none(key: str, identity: str, fallback: str, want: str) -> None:
    text = _read(GCP / "render_env.sh")
    reader = text[text.index("operator_setting() {"):text.index("operator_domain='")]
    start = text.index('operator_super_admin="$(operator_setting aroh-operator-super-admin')
    block = text[start:text.index("\n# ", start)]
    out = _run(f"note() {{ echo \"$*\" >&2; }}\nmd_key() {{ printf '%s' '{key}'; }}\n{reader}\n"
               f"operator_identity='{identity}'\noperator_fallback='{fallback}'\n{block}\n"
               'echo "[$operator_super_admin]"\n')
    assert out == want


@needs_bash
@pytest.mark.parametrize(("value", "identity", "fallback", "want"), [
    ("", "", "", "ok"), ("off", "off", "on", "ok"), ("1", "on", "off", "FAIL"),
    ("on", "on", "off", "ok"), ("on", "on", "", "ok"),
    ("on", "on", "on", "FAIL"), ("on", "off", "off", "FAIL"), ("on", "", "", "FAIL")])
def test_infra_refuses_it_without_names_or_beside_the_staff_secret(
        value: str, identity: str, fallback: str, want: str) -> None:
    text = _read(GCP / "infra.sh")
    start = text.index('case "$AROH_OPERATOR_SUPER_ADMIN" in')
    block = text[start:text.index('\ncmd="${1:-plan}"', start)]
    assert _run(f"AROH_OPERATOR_SUPER_ADMIN='{value}'\nAROH_OPERATOR_IDENTITY='{identity}'\n"
                f"AROH_OPERATOR_PASSPHRASE_FALLBACK='{fallback}'\n{block}\necho ok\n") == want


def test_only_the_env_of_the_console_names_the_value() -> None:
    assert '  [OPERATOR_SUPER_ADMIN]="${operator_super_admin:-}"' in _read(GCP / "render_env.sh")
    named = {t.name: _env_of(t)["OPERATOR_SUPER_ADMIN"]
             for t in (GCP / "env").glob("*.template") if "OPERATOR_SUPER_ADMIN" in _env_of(t)}
    assert named == {"customer_console.env.template": "{{var:OPERATOR_SUPER_ADMIN}}"}
    assert _env_of(GCP.parent / "hostinger" / "customer_console.env.example")["OPERATOR_SUPER_ADMIN"] == ""


def test_infra_always_writes_the_key_and_no_box_has_it_on_yet() -> None:
    assert 'm="$m,aroh-operator-super-admin=${AROH_OPERATOR_SUPER_ADMIN:-off}"' in _read(GCP / "infra.sh")
    for conf in GCP.glob("*.conf"):
        assert _env_of(conf).get("AROH_OPERATOR_SUPER_ADMIN", "off") == "off", conf.name
