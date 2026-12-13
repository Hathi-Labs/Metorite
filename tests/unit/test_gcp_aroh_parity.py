"""AROH-PARITY (task 6315): Aroh renders what the gateway and the workbench read.

1. The chat helpers of the workbench send ``LITELLM_MASTER_KEY`` as the bearer
   of the gateway's ``/v1`` door. The Aroh workbench template must hold it, or
   each helper call gets a 401.
2. ``ALLOWED_EMAIL_DOMAIN`` is the metadata key ``aroh-org-domain`` (dewin.in
   on production), else ``fracktal.in``, the default of the gateway.
3. A mailbox whose stored credential does not decrypt (the seeded Kaveri
   mailbox) lists no folders and no labels. It does not answer 500.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
WB = ROOT / "workbench" / "control_plane" / "src" / "app" / "api"


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


# ── 1. The bearer of the chat helpers ────────────────────────────────────────

HELPERS = (
    WB / "chat" / "suggestions" / "route.ts",
    WB / "chat" / "sessions" / "[sessionId]" / "compact" / "route.ts",
    WB / "agent" / "chat" / "route.ts",
)


@pytest.mark.parametrize("route", HELPERS, ids=lambda p: p.parent.name)
def test_each_chat_helper_sends_the_litellm_master_key(route: Path):
    assert "process.env.LITELLM_MASTER_KEY" in _read(route)


def test_the_workbench_template_holds_the_litellm_master_key():
    lines = _read(GCP / "env" / "workbench.env.local.template").splitlines()
    assert "LITELLM_MASTER_KEY={{secret:litellm-master-key}}" in lines


def test_the_gateway_reads_the_same_secret():
    """The gateway checks the bearer against its own LITELLM_MASTER_KEY."""
    lines = _read(GCP / "env" / "app.env.template").splitlines()
    assert "LITELLM_MASTER_KEY={{secret:litellm-master-key}}" in lines


def test_infra_makes_the_secret_on_both_stacks():
    assert '"litellm-master-key:gen"' in _read(GCP / "infra.sh")


# ── 2. The company domain ────────────────────────────────────────────────────

def test_the_app_template_sets_the_company_domain():
    lines = _read(GCP / "env" / "app.env.template").splitlines()
    assert "ALLOWED_EMAIL_DOMAIN={{var:ALLOWED_EMAIL_DOMAIN}}" in lines
    render = _read(GCP / "render_env.sh")
    assert '[ALLOWED_EMAIL_DOMAIN]="${email_domain:-fracktal.in}"' in render


def test_production_names_dewin_and_the_test_stack_names_none():
    prod = re.findall(r"^AROH_ORG_DOMAIN=(\S*)", _read(GCP / "gcp.prod.conf"), re.M)
    test = re.findall(r"^AROH_ORG_DOMAIN=(\S*)", _read(GCP / "gcp.conf"), re.M)
    assert prod == ["dewin.in"]
    assert test == []


def _function(text: str, name: str) -> str:
    m = re.search(rf"^{name}\(\) \{{\n.*?^\}}\n", text, re.M | re.S)
    assert m, name
    return m.group(0)


def _domain(tmp_path: Path, key: str) -> subprocess.CompletedProcess[str]:
    """Run the render's domain lines with the real org_domain of lib.sh."""
    render = _read(GCP / "render_env.sh")
    start = render.index('email_domain="$(org_domain)"')
    lines = render[start:].splitlines()[:2]
    script = tmp_path / "domain.sh"
    script.write_text(
        "set -euo pipefail\n"
        'fail() { echo "FAIL: $*" >&2; exit 1; }\n'
        f"md_key() {{ printf '%s' {json.dumps(key)}; }}\n"
        + _function(_read(GCP / "lib.sh"), "org_domain")
        + "\n".join(lines)
        + '\nprintf "%s" "$email_domain"\n',
        encoding="utf-8",
    )
    return subprocess.run(["bash", script.as_posix()], capture_output=True, text=True,
                          encoding="utf-8", timeout=30)


@pytest.mark.parametrize("key,want", [("dewin.in", "dewin.in"), ("", "fracktal.in")])
def test_the_render_takes_the_org_domain_else_the_default(tmp_path: Path, key: str, want: str):
    r = _domain(tmp_path, key)
    assert r.returncode == 0, r.stderr
    assert r.stdout == want


@pytest.mark.parametrize("key", ["dewin", "Dewin.IN", "dewin.in;x", "-dewin.in"])
def test_the_render_refuses_a_value_that_is_not_a_domain(tmp_path: Path, key: str):
    r = _domain(tmp_path, key)
    assert r.returncode != 0
    assert "is not a domain" in r.stderr


# ── 3. A mailbox with no live credential ─────────────────────────────────────

class _Store:
    def __init__(self, out: str | None) -> None:
        self.out = out

    def decrypt(self, blob: object) -> str:
        if self.out is None:
            raise ValueError("not a Fernet token")
        return self.out


@pytest.fixture()
def folders():
    from gateway.routes.email.transport import folders as mod
    return mod


def test_a_credential_that_does_not_decrypt_gives_none(folders):
    assert folders._stored_credentials(_Store(None), b"x", "acct", "list_folders") is None


def test_a_credential_that_is_not_an_object_gives_none(folders):
    assert folders._stored_credentials(_Store("[1, 2]"), b"x", "acct", "list_labels") is None
    assert folders._stored_credentials(_Store("not json"), b"x", "acct", "list_labels") is None


def test_a_good_credential_is_returned(folders):
    got = folders._stored_credentials(_Store('{"refresh_token": "r"}'), b"x", "acct", "list_folders")
    assert got == {"refresh_token": "r"}


class _Row:
    provider = "gmail"
    credentials_encrypted = b"AROH-DEMO-PLACEHOLDER"


class _Result:
    def fetchone(self):
        return _Row()


class _Db:
    async def execute(self, *a, **k):
        return _Result()


@pytest.fixture()
def no_credential(folders, monkeypatch):
    """The two list routes over one mailbox whose credential does not decrypt."""
    from contextlib import asynccontextmanager

    import acb_llm.key_store as key_store

    @asynccontextmanager
    async def session():
        yield _Db()

    async def resolve(db, account_id, email, required=True):
        return account_id

    def no_provider(*a, **k):
        raise AssertionError("no provider may start without a credential")

    monkeypatch.setattr(folders, "_tenant_session", session)
    monkeypatch.setattr(folders, "resolve_account_filter", resolve)
    monkeypatch.setattr(folders, "mailbox_predicate", lambda **k: "TRUE")
    monkeypatch.setattr(folders, "_instantiate_provider", no_provider)
    monkeypatch.setattr(key_store, "get_key_store", lambda: _Store(None))
    return folders


@pytest.mark.parametrize("route", ["list_folders", "list_labels"])
def test_a_list_route_answers_409_not_500_or_an_empty_list(no_credential, route: str):
    """An empty list would make the email agent say the mailbox has no folder."""
    import asyncio

    from acb_auth import UserContext, UserRole
    from fastapi import HTTPException

    user = UserContext(email="owner@kaveri.example", role=UserRole.EMPLOYEE)
    with pytest.raises(HTTPException) as err:
        asyncio.run(getattr(no_credential, route)("acct-1", user=user))
    assert err.value.status_code == 409
    assert err.value.detail == no_credential.NO_CREDENTIAL
