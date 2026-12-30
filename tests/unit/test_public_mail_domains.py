"""SGN-3 and SGN-5b (tasks 6616 and 7232): the one copied list of public mail domains.

Spec: ``project-docs/specs/signin_and_joining.md`` §3.7. Code:
``acb_auth/public_mail.py``. ``test_public_mail_domains_age.py`` holds the age.
Hermetic.
"""
from __future__ import annotations

import ast
import json
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from acb_auth import access, public_mail
from acb_auth.public_mail import PUBLIC_MAIL_DOMAINS, domain_of, is_public_mail_domain
from acb_common import get_settings
from acb_common.domain_join_flag import domain_join_orgs

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/refresh_public_mail_domains.py"
DATA = ROOT / "packages/acb_auth/acb_auth/public_mail_domains.txt"

#: The list of ``access.py`` before SGN-3, and the guard of the live queue.
BEFORE = frozenset("""
gmail.com googlemail.com outlook.com hotmail.com live.com msn.com yahoo.com
yahoo.co.in yahoo.co.uk ymail.com icloud.com me.com mac.com aol.com gmx.com
gmx.net mail.com proton.me protonmail.com pm.me zoho.com yandex.com
fastmail.com hey.com rediffmail.com
""".split())  # noqa: SIM905 (one string on purpose)


def test_the_list_holds_the_old_list_and_the_list_of_the_email_app() -> None:
    from gateway.routes.email.mailbox_identity import CONSUMER_DOMAINS

    assert not (BEFORE | CONSUMER_DOMAINS) - PUBLIC_MAIL_DOMAINS
    assert {"outlook.in", "yahoo.in", "mailinator.com", "10minutemail.com"} <= PUBLIC_MAIL_DOMAINS


def test_the_mail_hosts_that_somebody_checked_stay_on_the_list() -> None:
    """A founder at one of these would offer the company to each stranger there (SGN-5b)."""
    named = {"mailbox.org", "pobox.com", "vsnl.com", "privaterelay.appleid.com"}
    relays = {"private.icloud.com", "relay.firefox.com", "anonaddy.me", "simplelogin.co",
              "passmail.net", "duck.com"}
    brands = {"hotmail.cl", "live.fi", "outlook.mx", "aol.in", "yandex.com.tr", "gmx.eu",
              "fastmail.nz", "zohomail.jp", "hushmail.me"}
    regional = {"mtnl.net.in", "airtelmail.in", "hinet.net", "telkomsa.net", "emirates.net.ae"}
    throwaway = {"mailinator.com", "10minutemail.ga", "discard.ml", "1-tm.com"}
    assert not (named | relays | brands | regional | throwaway) - PUBLIC_MAIL_DOMAINS


def test_the_file_holds_each_host_that_the_script_adds() -> None:
    """Each host of ``ADDED`` is in the file, so a new one there needs a new copy."""
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    value = next(n.value for n in tree.body if isinstance(n, ast.Assign)
                 and getattr(n.targets[0], "id", "") == "ADDED")
    added = value.func.value.value.split()  # type: ignore[attr-defined]
    assert len(added) == len(set(added)) > 100
    assert not set(added) - PUBLIC_MAIL_DOMAINS
    line = next(ln for ln in DATA.read_text(encoding="utf-8").splitlines()
                if ln.startswith("# Added by Metorite: "))
    assert line.split(": ", 1)[1].split() == sorted(added)


def test_a_host_that_only_staff_use_stays_out() -> None:
    assert not {"bsnl.co.in", "mtnl.in"} & PUBLIC_MAIL_DOMAINS


def test_a_company_with_the_name_of_a_mail_brand_stays_out() -> None:
    """GMX Bolivia sells pipes. Its name is not a proof of the mail brand GMX."""
    assert not {"gmx.com.bo", "gmx.az", "gmx.mx"} & PUBLIC_MAIL_DOMAINS


async def test_the_live_queue_keeps_its_own_short_guard(monkeypatch) -> None:
    """The wide list names some real companies, and no flag covers the queue."""
    assert access._PUBLIC_MAIL_DOMAINS == BEFORE
    listed = "samsung.co.in"
    assert is_public_mail_domain(listed)
    asked: list[tuple[str, bool]] = []

    async def one_company(_sql, params):
        asked.append((params["domain"], params["claims"]))
        return [("org-1",)]

    monkeypatch.setattr(access, "_read_with_no_tenant", one_company)
    assert await access._organization_for_email(f"a@{listed}") == "org-1"
    assert await access._organization_for_email("a@gmail.com") is None
    assert await access._organization_for_email("a@acmelabs.com") == "org-1"
    # A claim never takes a domain of the wide list, and the old column can (SGN-4a).
    assert asked == [(listed, False), ("acmelabs.com", True)]


@pytest.fixture
def join_on(monkeypatch):
    """The flag on, for each company. The settings are cached, so an env change
    alone leaves the flag off, and a reader that stops there asks no database."""
    monkeypatch.setenv("DOMAIN_JOIN_ORGS", "*")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


async def test_a_claim_reads_the_wide_list(monkeypatch, join_on) -> None:
    assert domain_join_orgs() == {"*"}, "the flag is off, so this test proves nothing"

    async def never(*_args):
        raise AssertionError("a public domain must not reach the database")

    monkeypatch.setattr(access, "_read_with_no_tenant", never)
    assert await access.companies_open_to_domain("a@mailinator.com") == []
    with pytest.raises(AssertionError, match="must not reach"):
        await access.companies_open_to_domain("a@acmelabs.com")
    with pytest.raises(access.DomainNotClaimable):
        await access.open_company_to_domain(None, "org-1", "a@mailinator.com")


def test_the_head_names_the_source_the_licence_and_the_date() -> None:
    head = [ln for ln in DATA.read_text(encoding="utf-8").splitlines()[:12] if ln.startswith("#")]
    text = "\n".join(head)
    for part in ("microlinkhq/free-email-domains", "# Licence: MIT", "# Copied: ",
                 "disposable-email-domains/disposable-email-domains", "# Licence: CC0"):
        assert part in text
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    commits = [ln.split(": ", 1)[1] for ln in head if ln.startswith("# Commit: ")]
    assert len(commits) == 2 and all(commit in notices for commit in commits)
    assert "## free-email-domains (MIT)" in notices
    assert "## disposable-email-domains (CC0)" in notices
    assert "Permission is hereby granted, free of charge" in notices


def test_each_host_is_in_lower_case_and_has_the_grammar_of_a_claim() -> None:
    odd = [h for h in PUBLIC_MAIL_DOMAINS if domain_of(f"a@{h}") != h]
    assert not odd, odd[:10]


def test_no_company_of_ours_is_on_the_list() -> None:
    assert not {"fracktal.in", "hathilabs.com", "metorite.com", "aroh.si"} & PUBLIC_MAIL_DOMAINS


@pytest.mark.parametrize(("email", "domain"), [
    ("Priya@AcmeLabs.com", "acmelabs.com"),
    ("priya@gmail.com.", "gmail.com"),
    ("a@b@acme.co.in", "acme.co.in"),
    ("priya@eu.acmelabs.com", "eu.acmelabs.com"),
    ("priya", None), ("", None), (None, None), ("priya@", None), ("priya@localhost", None),
    ("system:internal", None), ("priya@acme labs.com", None), ("priya@-acme.com", None),
    # Full-width letters look like gmail.com, and a list of ASCII names misses them.
    ("priya@\uff47mail.com", None),
    ("priya@acme.com\n", "acme.com"),
])
def test_the_domain_of_an_address(email, domain) -> None:
    assert domain_of(email) == domain


def test_a_subdomain_does_not_match_its_parent() -> None:
    assert is_public_mail_domain("GMAIL.com") and is_public_mail_domain("gmail.com.")
    assert not is_public_mail_domain("team.gmail.com")
    assert not is_public_mail_domain("notgmail.com")


def test_a_file_that_is_not_whole_raises(monkeypatch, tmp_path) -> None:
    """An empty list would let a gmail.com owner open the company to each Gmail user."""
    (tmp_path / DATA.name).write_text("# Copied: 2026-12-27\ngmail.com\n", encoding="utf-8")
    monkeypatch.setattr(public_mail.resources, "files", lambda _pkg: tmp_path)
    with pytest.raises(RuntimeError, match="not whole"):
        public_mail._load()


def test_the_wheel_ships_the_file() -> None:
    """Hatch ships each file of the package folder that git does not ignore."""
    meta = tomllib.loads((ROOT / "packages/acb_auth/pyproject.toml").read_text(encoding="utf-8"))
    wheel = meta["tool"]["hatch"]["build"]["targets"]["wheel"]
    assert wheel["packages"] == ["acb_auth"]
    assert not {"exclude", "include", "only-include"} & set(wheel)
    ignored = subprocess.run(["git", "check-ignore", "-q", str(DATA)], cwd=ROOT, check=False)
    assert ignored.returncode == 1, "git ignores the file, so hatch leaves it out"


@pytest.mark.parametrize("short", ["free", "disposable"])
def test_the_refresh_script_refuses_a_file_that_is_not_the_list(tmp_path, short) -> None:
    free = ["gmail.com", *(f"f{n}.example" for n in range(10_000))]
    gone = ["mailinator.com", *(f"d{n}.example" for n in range(5_000))]
    free, gone = (["gmail.com"], gone) if short == "free" else (free, ["mailinator.com"])
    (tmp_path / "free.json").write_text(json.dumps(free), encoding="utf-8")
    (tmp_path / "gone.conf").write_text("\n".join(gone), encoding="utf-8")
    before = DATA.read_bytes()
    done = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), str(tmp_path / "free.json"), "a" * 40,
         str(tmp_path / "gone.conf"), "b" * 40],
        capture_output=True, text=True, encoding="utf-8", check=False)
    assert done.returncode != 0 and "not the list" in done.stderr
    assert ("gmail.com" if short == "free" else "mailinator.com") in done.stderr
    assert DATA.read_bytes() == before


def test_the_refresh_script_refuses_a_half_download(tmp_path) -> None:
    """A cut file is still a valid list, and it passes the smallest size."""
    today = sorted(PUBLIC_MAIL_DOMAINS)
    (tmp_path / "free.json").write_text(json.dumps(["gmail.com", *today[::2]]), encoding="utf-8")
    (tmp_path / "gone.conf").write_text(
        "\n".join(["mailinator.com", *today[::2]]), encoding="utf-8")
    before = DATA.read_bytes()
    done = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), str(tmp_path / "free.json"), "a" * 40,
         str(tmp_path / "gone.conf"), "b" * 40],
        capture_output=True, text=True, encoding="utf-8", check=False)
    assert done.returncode != 0 and "hosts of today are gone" in done.stderr
    assert DATA.read_bytes() == before
