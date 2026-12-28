"""SGN-1 (task 6614): the checks of the landing that only read source files.

The database half is ``test_signin_landing_r8.py``. These checks walk the tree,
so ``scripts/affected_tests.py`` calls this file a scanner. Keep them out of the
R8 suites: a scanner runs for each Python change, and an R8 suite is slow. Fence:
``test_affected_tests.py``.
"""
from __future__ import annotations

import re
from pathlib import Path

import acb_auth.landing as landing_mod
import pytest
from acb_auth import console_resolve
from acb_auth.console_resolve import _has_no_seat
from acb_auth.landing import LandingCase

ROOT = Path(__file__).resolve().parents[2]


# ── The words of the two sides ──────────────────────────────────────────────


def test_both_sides_agree_on_the_words() -> None:
    ts = (ROOT / "workbench/control_plane/src/lib/signinClaims.ts").read_text(encoding="utf-8")
    assert f'LANDING_OFF = "{landing_mod.LANDING_OFF}"' in ts
    assert 'SIGNIN_LANDING_FLAG = "SIGNIN_LANDING_ENABLED"' in ts
    otp = (ROOT / "workbench/control_plane/src/lib/emailOtp.ts").read_text(encoding="utf-8")
    assert 'EMAIL_OTP_PROVIDER_ID = "resend"' in otp
    copy = (ROOT / "workbench/control_plane/src/app/signin/errorCopy.ts").read_text(encoding="utf-8")
    for code in ("EmailUnverified", "EntraDomainUnverified", "ConsoleUnavailable"):
        assert f'case "{code}":' in copy
    assert landing_mod.LANDING_OFF not in {c.value for c in LandingCase}


def test_no_env_template_turns_the_flag_on() -> None:
    """Reading A6. The flip is an owner act."""
    for path in [ROOT / ".env.example", *(ROOT / "deploy").rglob("*")]:
        if path.is_file():
            body = path.read_text(encoding="utf-8", errors="ignore")
            assert "SIGNIN_LANDING_ENABLED=true" not in body, path


@pytest.mark.parametrize(("seat", "write_seats", "refused"), [
    ("allocated", True, False), ("already_held", True, False), ("not_allocated", True, True),
    ("not_allocated", False, False), ("not_allocated", None, True), (None, True, True)])
def test_which_answer_has_no_seat(seat, write_seats, refused) -> None:
    org = {"seat": seat, "capabilities": {} if write_seats is None else {"write_seats": write_seats}}
    assert _has_no_seat(org) is refused


def test_the_seat_words_are_the_words_of_the_console() -> None:
    from customer_console import main

    assert {main._SEAT_ALLOCATED, main._SEAT_ALREADY_HELD} == console_resolve._SEATED


# ── The seat limit (SGN-7) ──────────────────────────────────────────────────


def test_the_page_has_copy_for_the_code_of_the_seat_limit() -> None:
    copy = (ROOT / "workbench/control_plane/src/app/signin/errorCopy.ts").read_text(encoding="utf-8")
    assert f'SEAT_WAITING_CODE = "{console_resolve.SEAT_WAITING}"' in copy
    assert "case SEAT_WAITING_CODE:" in copy


def test_the_card_names_the_real_limit_of_the_email_code() -> None:
    from acb_auth import email_otp

    ts = (ROOT / "workbench/control_plane/src/lib/emailOtp.ts").read_text(encoding="utf-8")
    assert email_otp.SEND_WINDOW_S == 3600, "the card says 'in an hour'"
    assert f"OTP_SENDS_PER_HOUR = {email_otp.SEND_MAX_PER_WINDOW};" in ts


def test_one_module_writes_the_seat_waiting_table() -> None:
    """The purge list of ``members.py`` names the table too, so this reads SQL."""
    write = re.compile(r"(INSERT INTO|UPDATE|DELETE FROM)\s+seat_waiting\b")
    found = {
        path.relative_to(ROOT).as_posix()
        for top in ("packages", "apps", "scripts") for path in (ROOT / top).rglob("*.py")
        if write.search(path.read_text(encoding="utf-8", errors="ignore"))
    }
    assert found == {"packages/acb_auth/acb_auth/seat_waiting.py"}


def test_no_env_template_turns_the_seat_card_on() -> None:
    """The flip is an owner act (``work_plan.md`` §6 D4).

    The Aroh template holds a placeholder, which is empty until the setting is
    on. ``test_aroh_seat_waiting_setting.py`` proves that no box has it on.
    """
    on = re.compile(r"^SEAT_WAITING_ORGS=(?!\{\{var:SEAT_WAITING_ORGS\}\}$)\S", re.M)
    assert on.search("SEAT_WAITING_ORGS=*")
    for path in [ROOT / ".env.example", *(ROOT / "deploy").rglob("*")]:
        if path.is_file():
            body = path.read_text(encoding="utf-8", errors="ignore")
            assert not on.search(body), path


# ── The report and the alias ─────────────────────────────────────────────────


def test_the_report_calls_no_console_route() -> None:
    src = (ROOT / "scripts" / "signin_landing_report.py").read_text(encoding="utf-8")
    code = src.split('"""', 2)[2]
    for word in ("httpx", "requests", "/registry/", "_deployment(", "INSERT", "UPDATE ", "DELETE"):
        assert word not in code, word
    assert code.count("engine.begin()") == 1 and "SET TRANSACTION READ ONLY" in code


def test_the_landing_the_sweep_and_the_doors_read_one_map() -> None:
    """SGN-1: one function parses the setting, and no other file reads it."""
    from acb_auth import console_resolve, org_aliases
    from gateway.routes import operator as op

    assert op._operator_org_aliases is org_aliases.console_org_aliases
    assert console_resolve.console_org_aliases is org_aliases.console_org_aliases
    readers = sorted(
        str(p.relative_to(ROOT)) for base in ("apps", "packages", "scripts")
        for p in (ROOT / base).rglob("*.py")
        if "node_modules" not in p.parts and ".venv" not in p.parts
        and re.search(r'environ[^\n]*GATEWAY_OPERATOR_ORG_ALIASES', p.read_text(encoding="utf-8"))
    )
    assert readers == ["packages/acb_auth/acb_auth/org_aliases.py"]
