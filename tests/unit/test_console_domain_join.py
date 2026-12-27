"""SGN-4b: the join-by-domain capability, its client and the reverse alias.

Spec: ``project-docs/specs/signin_and_joining.md`` §4.4 ·
``customer_console.md`` "The join by domain". These tests need no database.
The door itself is in ``test_console_domain_join_r8.py``.
"""
from __future__ import annotations

import asyncio
import re
import subprocess
from pathlib import Path

import httpx
import pytest

pytest.importorskip("fastapi")

from acb_auth import console_resolve as cr
from acb_auth.org_aliases import console_slug_for_org
from customer_console import deployment_keys
from customer_console.auth import DOMAIN_JOIN_CAPABILITY, DeploymentCaller

ROOT = Path(__file__).resolve().parents[2]
ORG = "a1b2c3d4-0000-4000-8000-000000000001"
OTHER = "a1b2c3d4-0000-4000-8000-000000000002"

# ── The capability is the owner's to give ────────────────────────────────────

#: The capability as a word of its own, or its constant. A file name such as
#: ``domain_join.py`` and the flag ``DOMAIN_JOIN_ORGS`` are not the capability.
_CAPABILITY_WORD = re.compile(
    r"(?<!\w)domain_join(?![\w.])|DOMAIN_JOIN_CAPABILITY|KNOWN_CAPABILITIES"
)


def _shipped_files() -> list[Path]:
    """Each tracked file that can act on a box: a script or a template.

    Markdown is left out. A runbook tells the owner which word to add by hand.
    """
    names = subprocess.run(
        ["git", "ls-files", "-z", "--", "deploy", "scripts", "infra", ".github", "*.env*"],
        cwd=ROOT, capture_output=True, check=True, timeout=60,
    ).stdout.decode("utf-8").split("\0")
    return [ROOT / n for n in names if n and not n.endswith(".md") and (ROOT / n).is_file()]


def test_no_script_and_no_env_template_names_the_capability() -> None:
    """🔴 A word in ``cc_key.sh`` mints a live key that holds it. That is a grant."""
    files = _shipped_files()
    rel = {str(p.relative_to(ROOT)) for p in files}
    assert "deploy/gcp/cc_key.sh" in rel and "scripts/aroh_console_ai_arm.py" in rel
    named = sorted(
        str(p.relative_to(ROOT)) for p in files
        if _CAPABILITY_WORD.search(p.read_bytes().decode("utf-8", errors="ignore"))
    )
    assert named == []


@pytest.mark.parametrize("line", [
    'CC_KEY_BASE_CAPS="resolve,serve,domain_join"',
    'caps="$caps,domain_join"',
    "--capabilities resolve,domain_join",
    "from customer_console.auth import DOMAIN_JOIN_CAPABILITY",
])
def test_the_word_check_sees_a_grant(line: str) -> None:
    assert _CAPABILITY_WORD.search(line)


def test_the_capability_is_known_and_no_named_set_holds_it() -> None:
    assert DOMAIN_JOIN_CAPABILITY == "domain_join"
    assert DOMAIN_JOIN_CAPABILITY in deployment_keys.KNOWN_CAPABILITIES
    assert deployment_keys.parse_capabilities("domain_join") == ("domain_join",)
    assert DOMAIN_JOIN_CAPABILITY not in deployment_keys.AROH_CAPABILITIES
    assert DOMAIN_JOIN_CAPABILITY not in DeploymentCaller("d", "p").capabilities


# ── The Console slug of a tenant org ─────────────────────────────────────────


@pytest.mark.parametrize("aliases, slug, expected", [
    ("", "acme", "acme"),
    ("", "  acme ", "acme"),
    ("", " ", None),
    (f"dewin={ORG}", "default", "dewin"),
    (f"dewin={OTHER}", "acme", "acme"),
    # Two Console slugs for one org: nobody can say which one is right.
    (f"dewin={ORG},dewin-two={ORG}", "default", None),
    # The tenant slug is the Console slug of ANOTHER org of this box.
    (f"acme={OTHER}", "acme", None),
])
def test_the_console_slug_of_one_org(monkeypatch, aliases, slug, expected) -> None:
    monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", aliases)
    assert console_slug_for_org(organization_id=ORG, tenant_slug=slug) == expected
    assert console_slug_for_org(organization_id=ORG.upper(), tenant_slug=slug) == expected


# ── The client ───────────────────────────────────────────────────────────────


@pytest.fixture
def wire(monkeypatch):
    """Answer the client with one canned response, and keep what it sent."""
    sent: list[httpx.Request] = []
    answer: dict[str, object] = {}

    def _handle(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        if answer["code"] == 0:
            raise httpx.ConnectError("down")
        return httpx.Response(int(answer["code"]), **answer["body"])  # type: ignore[arg-type]

    monkeypatch.delenv("GATEWAY_OPERATOR_ORG_ALIASES", raising=False)
    monkeypatch.setattr(cr, "is_wired", lambda: True)
    monkeypatch.setattr(
        cr, "_new_http_client",
        lambda: httpx.AsyncClient(
            transport=httpx.MockTransport(_handle), base_url="http://console.test"
        ),
    )

    class _S:
        customer_console_url = "http://console.test"
        customer_console_deployment_key = "cc_depl_x_y"

    monkeypatch.setattr(cr, "get_settings", lambda: _S)

    def _run(code: int, body: object = None, *, raw: bytes | None = None):
        answer.update(code=code, body={"content": raw} if raw is not None else {"json": body})
        return asyncio.run(cr.join_by_domain_on_console(
            organization_id=ORG, organization_slug="acme", member_email=" ada@acme.example ",
        ))

    _run.sent = sent  # type: ignore[attr-defined]
    return _run


def test_the_body_holds_the_org_and_the_address_only(wire) -> None:
    import json

    wire(200, {"outcome": "added", "status": "invited"})
    (request,) = wire.sent
    assert request.url.path == "/registry/members/domain-join"
    assert request.headers["authorization"] == "Bearer cc_depl_x_y"
    assert json.loads(request.content) == {"org_slug": "acme", "member_email": "ada@acme.example"}


@pytest.mark.parametrize("code, body, expected", [
    (200, {"outcome": "added", "status": "invited"}, ("added", "invited", "")),
    (200, {"outcome": "already", "status": "invited"}, ("already", "invited", "")),
    (200, {"outcome": "already", "status": "active"}, ("already", "active", "")),
    (409, {"detail": {"reason": "member_removed"}}, ("refused", "", "member_removed")),
    (409, {"detail": {"reason": "member_suspended"}},
     ("refused", "", "member_suspended")),
    (403, {"detail": {"reason": "org_locked"}}, ("refused", "", "org_locked")),
    # It can pass: a sign-up during a Console outage is mirrored later.
    (404, {"detail": {"reason": "unknown_org"}}, ("unavailable", "", "unknown_org")),
])
def test_each_verdict(wire, code, body, expected) -> None:
    out = wire(code, body)
    assert (out.outcome, out.status, out.reason) == expected


@pytest.mark.parametrize("code, body", [
    # A setting of the box, and never a fact about the person.
    (403, {"detail": "deployment key lacks the 'domain_join' capability"}),
    # A Console that does not have the door yet.
    (404, {"detail": "Not Found"}),
    (422, {"detail": [{"msg": "bad"}]}),
    # A success that this client cannot read is not a success.
    (200, {}),
    (200, {"outcome": "added"}),
    (200, {"outcome": "refused", "status": "removed"}),
    (200, {"outcome": ["added"], "status": "invited"}),
    (409, {"detail": {"reason": ["member_removed"]}}),
    # A known word with the status of another refusal.
    (404, {"detail": {"reason": "member_removed"}}),
    (500, {"outcome": "added", "status": "invited"}),
    (401, {"detail": "Invalid API key"}),
    (0, None),
])
def test_no_verdict_is_unavailable(wire, code, body) -> None:
    out = wire(code, body)
    assert out.outcome == "unavailable" and out.reason


def test_a_body_that_is_not_json_is_unavailable(wire) -> None:
    assert wire(200, raw=b"<html>").outcome == "unavailable"


def test_an_unwired_box_makes_no_call(wire, monkeypatch) -> None:
    monkeypatch.setattr(cr, "is_wired", lambda: False)
    assert wire(200, {}) == cr.DomainJoinResult("unavailable", reason="unwired")
    assert wire.sent == []


@pytest.mark.parametrize("missing", [
    {"organization_id": None}, {"organization_slug": None}, {"member_email": None},
    {"organization_slug": ""}, {"member_email": "  "},
])
def test_a_missing_value_is_unavailable_and_makes_no_call(wire, missing) -> None:
    values = {"organization_id": ORG, "organization_slug": "acme", "member_email": "a@x.example"}
    out = asyncio.run(cr.join_by_domain_on_console(**{**values, **missing}))
    assert out == cr.DomainJoinResult("unavailable", reason="missing_value")
    assert wire.sent == []


def test_an_alias_is_sent_and_an_unclear_one_makes_no_call(wire, monkeypatch) -> None:
    import json

    monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", f"dewin={ORG}")
    assert wire(200, {"outcome": "added", "status": "invited"}).outcome == "added"
    assert json.loads(wire.sent[0].content)["org_slug"] == "dewin"
    wire.sent.clear()
    monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", f"acme={OTHER}")
    assert wire(200, {}) == cr.DomainJoinResult("unavailable", reason="no_console_slug")
    assert wire.sent == []
