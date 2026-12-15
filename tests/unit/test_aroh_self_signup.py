"""Task 6336: public self-serve signup on an Aroh box.

The fence for the wiring: one metadata key (aroh-self-signup) renders the
signup flag into BOTH the workbench and the gateway env, so the two halves
agree, and the gateway env tells the signup to skip the Console mirror.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_both_envs_render_the_signup_flag_from_one_var() -> None:
    wb = _read(GCP / "env" / "workbench.env.local.template")
    app = _read(GCP / "env" / "app.env.template")
    line = "SELF_SERVE_SIGNUP_ENABLED={{var:SELF_SERVE_SIGNUP}}"
    assert line in wb
    assert line in app
    assert "SELF_SERVE_SIGNUP_ENABLED=false" not in wb


def test_signup_mirrors_and_the_console_starts_it_suspended() -> None:
    assert "SIGNUP_CONSOLE_MIRROR" not in _read(GCP / "env" / "app.env.template")
    cc = _read(GCP / "env" / "customer_console.env.template")
    assert "CUSTOMER_CONSOLE_SIGNUP_STARTS_SUSPENDED=true" in cc


def test_the_render_reads_the_key_and_defaults_off() -> None:
    render = _read(GCP / "render_env.sh")
    assert "md_key instance/attributes/aroh-self-signup" in render
    assert 'case "${self_signup:-off}" in on) self_signup=true ;; off) self_signup=false' in render
    assert '[SELF_SERVE_SIGNUP]="$self_signup"' in render


def test_infra_always_writes_the_key() -> None:
    infra = _read(GCP / "infra.sh")
    assert 'm="$m,aroh-self-signup=${AROH_SELF_SIGNUP:-off}"' in infra
    assert "AROH_SELF_SIGNUP must be on or off" in infra


def test_the_route_skips_step_2_only_on_exact_false() -> None:
    route = _read(ROOT / "apps" / "services" / "gateway" / "gateway" / "routes" / "signup.py")
    skip = route.index('if settings.signup_console_mirror == "false":')
    mirror = route.index("console_refusal = await _mirror_to_console(")
    gate = route.index('if settings.self_serve_signup_enabled != "true":')
    assert gate < skip < mirror


def test_signup_stays_off_unless_the_deployment_key_arm_is_armed() -> None:
    """Review P0: with the org key, a stranger's chat bills Dewin."""
    render = _read(GCP / "render_env.sh")
    arm = render.index("cc_router_depl=true")
    guard = render.index('if [ "$self_signup" = true ] && [ "$cc_router_depl" != true ]; then')
    assert arm < guard
    assert "  self_signup=false\n" in render[guard:guard + 200]
