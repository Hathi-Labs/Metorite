"""WS-20 WA-C4b: the bell row and the words of a refused number, with no
database.

Spec: ``project-docs/specs/whatsapp_message_manager.md`` §12.4.2. Task 6693.
The R8 half is the bell part of ``test_wa_reauth_r8.py``.

R7 fences named here:

* ``wa-reauth-bell-seam``: one registered needs source, its gate, its kind and
  its Reach class. It is dark with the flag off, and it writes no SQL.
* ``wa-reauth-bell-words``: the titles, the detail and the links of §12.4.2.
* ``wa-reauth-plain-words``: the assistant tool gives no stored state word.
"""
from __future__ import annotations

import asyncio
import importlib.util
import inspect
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("gateway.routes.whatsapp", reason="gateway not installed")

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from gateway.reach import classes
from gateway.routes.shell import cache, needs
from gateway.routes.whatsapp import reauth

_ROOT = Path(__file__).resolve().parents[2]
_ORG = "11111111-1111-4111-8111-111111111111"
_AT = datetime(2026, 12, 24, 9, 0, tzinfo=UTC)


def _user(*perms: str) -> UserContext:
    return UserContext(email="meena@x.test", role=UserRole.EMPLOYEE,
                       access=build_access(list(perms)), organization_id=_ORG)


def _run(user: UserContext) -> dict[str, Any]:
    run = asyncio.run(needs.run_providers(
        user, [needs.REGISTRY["whatsapp_numbers"]], budget_s=5.0, timeout_s=5.0,
        event="shell.needs"))
    return needs.needs_answer(run, needs.DEFAULT_LIMIT)


@pytest.fixture()
def reads(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """The flag on, and a fake read that records what it was asked."""
    asked: list[dict[str, Any]] = []
    rows = [SimpleNamespace(id="a1", owner_kind="member", display_name="",
                            phone_number="+91 98765 43210", updated_at=_AT),
            SimpleNamespace(id="a2", owner_kind="org", display_name="Front desk",
                            phone_number="+91 1", updated_at=_AT)]

    async def _read(org: str, **kwargs: Any) -> list[Any]:
        asked.append({"org": org, **kwargs})
        return [r for r in rows if kwargs["company"] or r.owner_kind == "member"]

    monkeypatch.setattr(get_settings(), "whatsapp_reauth_orgs", "*", raising=False)
    monkeypatch.setattr(reauth, "marked_numbers", _read)
    return asked


# ── wa-reauth-bell-seam ─────────────────────────────────────────────────────


def test_the_source_is_one_provider_of_the_one_registry():
    p = needs.REGISTRY["whatsapp_numbers"]
    assert (p.features, p.permission, p.admin, p.needs, p.gated) == (
        ("whatsapp",), None, False, True, False)
    assert (p.kinds, p.app, p.hash_permission) == (
        frozenset({"connection_attention"}), "integrations", "integrations:manage")
    assert p.handled is None
    source = inspect.getsource(p.run)
    assert "tenant_session" not in source and "execute(" not in source


def test_the_kind_reaches_nobody_outside_the_app():
    item = {"kind": "connection_attention"}
    assert classes.REACH_CLASS["connection_attention"] == "none"
    assert classes.reach_class(item, frozenset({"connection_attention"})) == "none"


def test_the_right_to_the_company_rows_is_in_the_cache_key():
    plain = _user("feature:whatsapp")
    admin = _user("feature:whatsapp", "integrations:manage")
    assert cache.features_hash(plain) != cache.features_hash(admin)


@pytest.mark.parametrize("value", ["", "22222222-2222-4222-8222-222222222222"])
def test_with_the_flag_off_the_source_is_absent_and_reads_nothing(monkeypatch, reads, value):
    monkeypatch.setattr(get_settings(), "whatsapp_reauth_orgs", value, raising=False)
    answer = _run(_user("*"))
    assert answer["sources"] == {"whatsapp_numbers": "absent"}
    assert answer["items"] == [] and reads == []


def test_a_person_without_the_app_gets_no_row(reads):
    answer = _run(_user("integrations:manage", "feature:integrations"))
    assert answer["sources"] == {"whatsapp_numbers": "absent"} and reads == []


# ── wa-reauth-bell-words ────────────────────────────────────────────────────


def test_the_rows_hold_the_words_of_the_spec(reads):
    answer = _run(_user("feature:whatsapp", "integrations:manage"))
    assert reads == [{"org": _ORG, "email": "meena@x.test", "company": True,
                      "limit": needs.PER_APP + 1}]
    base = {"app": "integrations", "kind": "connection_attention", "at": _AT.isoformat(),
            "act": None, "act_ref": None}
    assert answer["items"] == [
        {**base, "id": "whatsapp:reauth:a1", "title": "Connect your WhatsApp number again",
         "detail": "WhatsApp no longer accepts the sign-in for +91 98765 43210.",
         "href": "/whatsapp/numbers"},
        {**base, "id": "whatsapp:reauth:a2", "title": "Connect the company WhatsApp number again",
         "detail": "WhatsApp no longer accepts the sign-in for Front desk.",
         "href": "/integrations?view=connections"}]
    spec = (_ROOT / "project-docs/specs/whatsapp_message_manager.md").read_text(encoding="utf-8")
    for words in (*needs.WHATSAPP_REAUTH_TITLE.values(),
                  "WhatsApp no longer accepts the sign-in for {name or number}."):
        assert f'"{words}"' in spec
    for href in needs.WHATSAPP_REAUTH_HREF.values():
        assert f"`{href}`" in spec


def test_a_member_asks_for_no_company_row(reads):
    answer = _run(_user("feature:whatsapp"))
    assert reads[0]["company"] is False
    assert [i["id"] for i in answer["items"]] == ["whatsapp:reauth:a1"]


# ── wa-reauth-plain-words ───────────────────────────────────────────────────


@pytest.fixture(scope="module")
def assistant() -> Any:
    path = _ROOT / "apps" / "agents" / "agent-whatsapp-assistant" / "agents.py"
    spec = importlib.util.spec_from_file_location("wa_reauth_words", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize(("status", "needs_reconnect", "words"), [
    ("reauth_needed", True, "not connected: WhatsApp needs a new sign-in"),
    # An older gateway sends no field. The stored word still never shows.
    ("reauth_needed", False, "state not known"),
    ("live", False, "connected"), ("importing", False, "connected"),
    ("disconnected", False, "not connected"), (None, False, "connected"),
    ("error", False, "connected, but the last sync failed"),
])
def test_the_assistant_says_the_state_in_plain_words(
    monkeypatch, assistant, status, needs_reconnect, words,
):
    async def _get(path: str, params: Any = None) -> Any:
        assert path == "/whatsapp/accounts"
        return [{"id": "a1", "display_name": "Front desk", "phone_number": "+91 1",
                 "sync_status": status, "sync_error": "token_refused",
                 "needs_reconnect": needs_reconnect}]

    monkeypatch.setattr(assistant, "_get", _get)
    out = asyncio.run(assistant.list_whatsapp_accounts())
    assert out.splitlines()[1].endswith(f"id=a1, {words}")
    for raw in ("reauth_needed", "token_refused", "sync=", "importing"):
        assert raw not in out
