"""OPC-9 (task 7055): how a new company starts, as settings of an Aroh box.

The rules (R7):

1. ``aroh-start-credits`` and ``aroh-trial-ends-on`` render their value, and no
   key or ``none`` renders blank, which keeps the normal start.
2. ``infra.sh`` and the render refuse a value of another shape.
3. Only Aroh production names a value, and it is the one that Ishaan approved.
"""
from __future__ import annotations

import pytest

from tests.unit.test_aroh_seat_waiting_setting import GCP, _run, needs_bash
from tests.unit.test_aroh_self_signup import _env_of, _read

CREDITS = [("5000", True), ("1", True), ("99999", True), ("0", False), ("100000", False),
           ("-5", False), ("5,000", False), ("5e3", False), ("on", False)]
DAYS = [("2027-03-31", True), ("2027-13-01", False), ("31-03-2027", False),
        ("2027-03-32", False), ("2027-3-1", False), ("on", False)]


@needs_bash
@pytest.mark.parametrize(("key", "var", "value", "good"), [
    *[("aroh-start-credits", "start_credits", v, g) for v, g in CREDITS],
    *[("aroh-trial-ends-on", "trial_ends_on", v, g) for v, g in DAYS]])
def test_the_key_renders_its_value(key: str, var: str, value: str, good: bool) -> None:
    text = _read(GCP / "render_env.sh")
    start = text.index(f'{var}="$(md_key instance/attributes/{key})"')
    block = text[start:text.index("|| fail", start)]
    block += text[start + len(block):text.index("\n", start + len(block))]

    def render(v: str) -> str:
        return _run(f"md_key() {{ printf '%s' '{v}'; }}\n{block}\necho \"[${var}]\"\n")

    assert render(value) == (f"[{value}]" if good else "FAIL")
    assert render("") == render("none") == "[]"


@needs_bash
@pytest.mark.parametrize(("var", "value", "good"), [
    *[("AROH_START_CREDITS", v, g) for v, g in [*CREDITS, ("", True), ("none", True)]],
    *[("AROH_TRIAL_ENDS_ON", v, g) for v, g in [*DAYS, ("", True), ("none", True)]]])
def test_infra_refuses_another_shape(var: str, value: str, good: bool) -> None:
    text = _read(GCP / "infra.sh")
    start = text.index(f'[[ "${var}" =~')
    line = text[start:text.index("\n", start)]
    assert _run(f"{var}='{value}'\n{line}\necho ok\n") == ("ok" if good else "FAIL")


# Money: Ishaan approved these two values for production on task 7048. Change one
# only with a new record there.
APPROVED_START = {"AROH_START_CREDITS": "5000", "AROH_TRIAL_ENDS_ON": "2027-03-31"}


@pytest.mark.parametrize(("name", "var", "key", "infra"), [
    ("CUSTOMER_CONSOLE_STARTER_CREDITS", "start_credits", "aroh-start-credits", "AROH_START_CREDITS"),
    ("CUSTOMER_CONSOLE_TRIAL_ENDS_ON", "trial_ends_on", "aroh-trial-ends-on", "AROH_TRIAL_ENDS_ON")])
def test_only_the_console_env_names_it_and_only_production_has_the_approved_value(
    name: str, var: str, key: str, infra: str
) -> None:
    assert f'  [{name}]="${{{var}:-}}"' in _read(GCP / "render_env.sh")
    named = {t.name: _env_of(t)[name]
             for t in (GCP / "env").glob("*.template") if name in _env_of(t)}
    assert named == {"customer_console.env.template": "{{var:" + name + "}}"}
    assert _env_of(GCP.parent / "hostinger" / "customer_console.env.example")[name] == ""
    assert f'm="$m,{key}=${{{infra}:-none}}"' in _read(GCP / "infra.sh")
    for conf in GCP.glob("*.conf"):
        want = APPROVED_START[infra] if conf.name == "gcp.prod.conf" else "none"
        assert (_env_of(conf).get(infra) or "none") == want, conf.name
