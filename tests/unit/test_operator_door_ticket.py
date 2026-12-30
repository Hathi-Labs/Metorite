"""The gateway door takes a ticket (OPC-ID-6, task 6975, part B).

Spec: ``project-docs/specs/operator_signin_and_record.md`` §4.3 and §7.1. It
holds done-whens 31, 32, 34, 35, 39, 40, 41b and the gateway half of 41a.

Each test drives the REAL ``gateway.main.app``. ``TestTheConsoleTicket`` (R8)
also drives the REAL Console app on a real Postgres, so the two sides agree on
the form of each target and value. It SKIPS with no database.

An act that passes the ticket gate meets a company that this box does not hold,
so its answer is a 404 (a 200 for the purge). The gate itself answers 403 or 503.
"""
from __future__ import annotations

import os
import uuid
from contextlib import asynccontextmanager

import httpx
import pytest

pytest.importorskip("fastapi")

import acb_auth.offboard as offboard
import gateway.routes.signup  # noqa: F401 — see test_operator_door.py, task 6491
from acb_auth import console_resolve
from fastapi.testclient import TestClient
from gateway.routes import operator as op

from tests.unit import _r8_lists as r8_lists

INTERNAL, OPERATOR = "test-internal-token", "test-gateway-operator-token"
CONSOLE_OPERATOR = "test-console-operator-token"
FORM = "0b2f6a52-6f0d-4f0f-9d36-2f6f3f6f1a11"
ADA = "Ada@Corp.example"
FLAG = "GATEWAY_OPERATOR_TICKET"

#: act: (method, path under the org, query, body, the target and the value of its ticket)
WRITES = {
    "purge": ("DELETE", "", {"confirm": "{slug}"}, None, "", ""),
    "rename": ("PATCH", "", {}, {"name": " Acme  Two "}, "", " Acme  Two "),
    "form_close": ("POST", f"/forms/{FORM}/close", {},
                   {"reason": "It copies a bank", "staff": "eve@x.example"},
                   FORM, "It copies a bank"),
    "member_add": ("POST", "/members", {}, {"email": ADA, "display_name": "Ada L"},
                   ADA.lower(), "Ada L"),
    "member_remove": ("DELETE", f"/members/{ADA}", {"confirm": ADA, "mode": "purge"}, None,
                      ADA, "purge"),
    "member_make_owner": ("POST", f"/members/{ADA}/make-owner", {}, None, ADA.lower(), ""),
    "organization_provision": ("POST", "/provision", {}, None, "", ""),
}


@pytest.fixture
def client(monkeypatch):
    """The gateway, with no company on it, and a fake of the purge."""
    async def purge(*, slug, before_delete=None):
        return {"slug": slug, "already_absent": True, "deleted": {}}

    async def nobody(_slug):
        return None

    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", INTERNAL)
    monkeypatch.setenv("GATEWAY_OPERATOR_TOKEN", OPERATOR)
    monkeypatch.setenv("GATEWAY_OPERATOR_ACTS", ",".join(sorted(op.OPERATOR_ACTS)))
    monkeypatch.delenv("GATEWAY_OPERATOR_ORG_ALIASES", raising=False)
    monkeypatch.delenv(FLAG, raising=False)
    monkeypatch.setattr(offboard, "purge_tenant_organization", purge)
    monkeypatch.setattr(offboard, "organization_id_for_slug", nobody)
    monkeypatch.setattr(op, "placed_org", nobody)
    from gateway.main import app

    return TestClient(app)


@pytest.fixture
def asked(monkeypatch):
    """A fake of the Console: each redeem, and the answer that it gets."""
    class Asked(list):
        answer = (200, {"record": "rec-1", "actor": "ada@hathilabs.example",
                        "actor_kind": "staff"})

    calls = Asked()

    async def redeem(**given):
        calls.append(given)
        if isinstance(calls.answer, Exception):
            raise calls.answer
        return calls.answer

    monkeypatch.setattr(op, "redeem_ticket_on_console", redeem)
    return calls


def _do(client, act, *, slug="acme", ticket=None, query=None, body=None):
    method, path, params, json, _, _ = WRITES[act]
    params = {k: v.format(slug=slug) for k, v in params.items()} | (query or {})
    headers = {"Authorization": f"Bearer {INTERNAL}", "X-Operator-Token": OPERATOR}
    if ticket is not None:
        headers["X-Operator-Ticket"] = ticket
    return client.request(method, f"/internal/operator/organizations/{slug}{path}",
                          params=params, json=body or json, headers=headers)


def _went_on(r, act) -> bool:
    return r.status_code == (200 if act == "purge" else 404)


def _reason(r) -> tuple[int, str]:
    return r.status_code, r.json()["detail"]["reason"]


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_operator_door_ticket.py" in r8_lists.must_run()


def test_each_write_of_the_door_is_in_this_suite() -> None:
    assert set(WRITES) == op.OPERATOR_ACTS - {"form_find", "form_read", "nudge_report"}


@pytest.mark.parametrize("act", sorted(WRITES))
class TestEachWrite:
    @pytest.mark.parametrize("flag", [None, "", "off", " OFF "])
    def test_off_asks_nothing(self, client, asked, monkeypatch, act, flag):
        """Done-when 41a. A ticket in the header changes nothing either."""
        if flag is not None:
            monkeypatch.setenv(FLAG, flag)
        for ticket in (None, "cc_tick_a_b"):
            assert _went_on(_do(client, act, ticket=ticket), act)
        assert asked == []

    def test_require_refuses_a_write_with_no_ticket(self, client, asked, monkeypatch, act):
        """Done-when 31."""
        monkeypatch.setenv(FLAG, "require")
        for ticket in (None, "", "  "):
            assert _reason(_do(client, act, ticket=ticket)) == (403, "ticket_missing")
        assert asked == []

    def test_a_good_ticket_opens_it_and_the_box_says_what_it_does(
        self, client, asked, monkeypatch, act
    ):
        monkeypatch.setenv(FLAG, "require")
        assert _went_on(_do(client, act, ticket=" t "), act)
        *_, target, value = WRITES[act]
        assert asked == [{"ticket": "t", "org_slug": "acme", "act": act,
                          "target": target, "value": value}]

    @pytest.mark.parametrize("answer, status, reason", [
        ((403, {"detail": {"reason": "ticket_used"}}), 403, "ticket_used"),
        ((403, {"detail": "deployment key lacks the 'door_redeem' capability"}),
         503, "ticket_no_capability"),
        ((422, {"detail": []}), 403, "ticket_not_valid"),
        ((404, {}), 503, "ticket_no_answer"),
        ((200, {}), 503, "ticket_no_answer"),
        (console_resolve.ConsoleTicketUnavailable("down"), 503, "ticket_no_answer"),
    ])
    def test_a_bad_answer_stops_require_and_not_report(
        self, client, asked, monkeypatch, act, answer, status, reason
    ):
        """Done-when 41b."""
        asked.answer = answer
        monkeypatch.setenv(FLAG, "require")
        r = _do(client, act, ticket="t")
        assert _reason(r) == (status, reason)
        assert r.json()["detail"]["message"].endswith("Nothing was changed.")
        monkeypatch.setenv(FLAG, "report")
        said = []
        monkeypatch.setattr(op, "_log", _Log(said))
        assert _went_on(_do(client, act, ticket="t"), act)
        assert [x for x in said if x["event"] == "operator_ticket_refused"] == [{
            "event": "operator_ticket_refused", "act": act, "slug": "acme",
            "reason": reason, "mode": "report"}]

    def test_a_word_that_is_no_mode_stops_the_act(self, client, asked, monkeypatch, act):
        monkeypatch.setenv(FLAG, "requird")
        assert _do(client, act, ticket="t").status_code == 503
        assert asked == []

    def test_the_tokens_come_first(self, client, asked, monkeypatch, act):
        """A stranger must not make this box ask the Console."""
        monkeypatch.setenv(FLAG, "require")
        monkeypatch.setenv("GATEWAY_OPERATOR_TOKEN", "another")
        assert _do(client, act, ticket="t").status_code == 401
        assert asked == []


class _Log:
    def __init__(self, said):
        self._said = said

    def __getattr__(self, _level):
        return lambda event, **k: self._said.append({"event": event, **k})


def test_the_reads_and_the_checks_need_no_ticket(client, asked, monkeypatch):
    monkeypatch.setenv(FLAG, "require")
    headers = {"Authorization": f"Bearer {INTERNAL}", "X-Operator-Token": OPERATOR}
    base = "/internal/operator"
    for r in (
        client.post(f"{base}/forms/find", headers=headers, json={"link": "nothing"}),
        client.get(f"{base}/organizations/acme/forms/{FORM}", headers=headers),
        _do(client, "member_make_owner", query={"check": "true"}),
        _do(client, "organization_provision", query={"check": "true"},
            body={"name": "N", "owner_email": "o@x.example"}),
    ):
        assert "ticket" not in r.text and r.status_code != 403, r.text
    assert asked == []


@pytest.mark.parametrize("mode, ticket, name", [
    ("off", "t", "eve@x.example"),
    ("report", None, "eve@x.example"),
    ("report", "t", "ada@hathilabs.example"),
    ("require", "t", "ada@hathilabs.example"),
])
def test_the_takedown_takes_the_name_of_the_ticket(client, asked, monkeypatch, mode, ticket, name):
    """Done-when 40. ``eve`` is the ``staff`` field of the body."""
    from gateway.routes.crm import forms

    took, wrote = [], []

    async def org(_slug):
        return str(uuid.uuid4())

    @asynccontextmanager
    async def session(_org):
        yield None

    async def take_down(_db, _form, _reason, staff):
        took.append(staff)
        return {"already_closed": False}

    monkeypatch.setenv(FLAG, mode)
    monkeypatch.setattr(op, "_form_org", org)
    monkeypatch.setattr(op, "_tenant_session", session)
    monkeypatch.setattr(forms, "take_down", take_down)
    monkeypatch.setattr(op, "record_admin_change", lambda *a, **k: wrote.append(k))
    assert _do(client, "form_close", ticket=ticket).status_code == 200
    assert took == [name]
    assert wrote[0]["staff"] == name
    assert wrote[0].get("operator_record") == ("rec-1" if name.startswith("ada") else None)


_CONSOLE_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()


@pytest.mark.skipif(not _CONSOLE_URL, reason="CUSTOMER_CONSOLE_DATABASE_URL unset (R8)")
class TestTheConsoleTicket:
    """A ticket of the real Console opens the real door."""

    @pytest.fixture
    def console(self, monkeypatch, client):
        from acb_common.settings import get_settings
        from customer_console.auth import DOOR_REDEEM_CAPABILITY
        from customer_console.main import app as console_app
        from sqlalchemy import create_engine

        from tests.unit._customer_console_ladder import (
            apply_ladder,
            ensure_deployment,
            mint_deployment_key,
        )

        label = f"door-ticket-{uuid.uuid4().hex[:8]}"
        eng = create_engine(_CONSOLE_URL, future=True)
        with eng.begin() as conn:
            apply_ladder(conn)
            key = mint_deployment_key(conn, deployment_id=ensure_deployment(conn, label=label),
                                      capabilities=[DOOR_REDEEM_CAPABILITY])
        eng.dispose()
        monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", CONSOLE_OPERATOR)
        monkeypatch.setenv("CUSTOMER_CONSOLE_URL", "http://console.invalid")
        monkeypatch.setenv("CUSTOMER_CONSOLE_DEPLOYMENT_KEY", key)
        monkeypatch.setenv(FLAG, "require")
        get_settings.cache_clear()
        monkeypatch.setattr(
            console_resolve, "_new_http_client",
            lambda *a, **k: httpx.AsyncClient(transport=httpx.ASGITransport(app=console_app)))
        staff = TestClient(console_app, headers={"Authorization": f"Bearer {CONSOLE_OPERATOR}"})

        def org() -> str:
            slug = f"dt-{uuid.uuid4().hex[:8]}"
            r = staff.post("/orgs/provision", json={
                "slug": slug, "name": "N", "owner_email": f"o@{slug}.example",
                "core_seats": 1, "deployment_label": label})
            assert r.status_code == 200, r.text
            return slug

        def ask(slug, act, target=None, value=None) -> str:
            *_, t, v = WRITES[act]
            r = staff.post("/orgs/tickets", json={
                "org_slug": slug, "act": act, "target": t if target is None else target,
                "value": v if value is None else value})
            assert r.status_code == 200, r.text
            return r.json()["ticket"]

        yield org, ask
        get_settings.cache_clear()

    @pytest.mark.parametrize("act", sorted(WRITES))
    def test_it_opens_its_act_one_time(self, client, console, act):
        """Done-whens 32 and 39: the ask here is the shared key."""
        org, ask = console
        slug = org()
        ticket = ask(slug, act)
        assert _went_on(_do(client, act, slug=slug, ticket=ticket), act)
        assert _reason(_do(client, act, slug=slug, ticket=ticket)) == (403, "ticket_used")

    def test_it_opens_nothing_else(self, client, console):
        """Done-whens 34 and 35."""
        org, ask = console
        a, b = org(), org()
        act = "member_remove"
        assert _reason(_do(client, act, slug=b, ticket=ask(a, act))) == (
            403, "ticket_other_customer")
        assert _reason(_do(client, act, slug=a, ticket=ask(a, act, target="bob@corp.example"))) == (
            403, "ticket_other_target")
        assert _reason(_do(client, act, slug=a, ticket=ask(a, act, value="remove"))) == (
            403, "ticket_other_value")
        assert _reason(_do(client, "purge", slug=a, ticket=ask(a, act))) == (
            403, "ticket_other_act")

    def test_a_key_with_no_capability_is_named(self, client, console, monkeypatch):
        from acb_common.settings import get_settings
        from sqlalchemy import create_engine, text

        org, ask = console
        slug = org()
        eng = create_engine(_CONSOLE_URL, future=True)
        with eng.begin() as conn:
            prefix = os.environ["CUSTOMER_CONSOLE_DEPLOYMENT_KEY"].rsplit("_", 1)[0]
            conn.execute(text("UPDATE deployment_key SET capabilities = '{resolve}' "
                              "WHERE :k LIKE prefix || '%'"), {"k": prefix + "_"})
        eng.dispose()
        get_settings.cache_clear()
        assert _reason(_do(client, "rename", slug=slug, ticket=ask(slug, "rename"))) == (
            503, "ticket_no_capability")
