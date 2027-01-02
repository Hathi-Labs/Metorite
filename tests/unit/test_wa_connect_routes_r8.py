"""TC-WA-3: the routes of Connect WhatsApp (task 6218, D272).

Spec: ``project-docs/specs/team_chats.md`` §7.12.6, with §7.12.2 rules 12
to 14. Code: ``gateway/routes/team_chats/whatsapp.py``, ``wa_link.py``,
``wa_control.py`` and ``chat_admin.file_groups``.

Two halves.

* **Hermetic**: the eight routes that the gateway serves, their order of
  dependencies, and the rows of the parity table.
* **R8** (a REAL Postgres): the world of ``test_team_chats_routes_r8.py``, two
  orgs and the real gateway app under FORCE RLS. The link service is a local
  fake that speaks the wire of ``contract/v2`` with the crypto of
  ``_wa_door_kit``, and it keeps one device for each org of the signed
  header.

Mutation table (R7). Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| M1 | the router drops ``require_connect`` | ``test_each_route_is_404_while_the_connect_flag_leaves_the_org_out`` |
| M2 | the router drops ``MANAGE`` | ``test_each_route_is_403_for_a_member_who_is_not_an_admin`` |
| M3 | ``NoStoreRoute`` sets no header on a refusal | ``test_each_route_is_403_for_a_member_who_is_not_an_admin`` |
| M4 | ``_status`` gives the QR to each admin | ``test_the_qr_goes_to_the_admin_who_started_only`` |
| M5 | the control client signs for an org of the request | ``test_an_admin_of_b_never_gets_the_status_or_the_qr_of_a`` |
| M6 | ``linked_groups`` reads each org | ``test_a_group_linked_in_a_is_not_linked_in_b`` |
| M7 | ``_link`` skips the notice | ``test_a_link_needs_a_reader_and_the_notice`` |
| M8 | the join makes a new channel | ``test_join_binds_the_group_from_a_file`` |
| M9 | the disconnect deletes the channels | ``test_disconnect_and_unlink_keep_the_history`` |
| M10 | the status names the group of a hole | ``test_the_status_shows_the_holes_and_names_no_group`` |
| M11 | a failed start keeps the pairing of the row | ``test_a_start_that_the_service_refuses_holds_no_pairing`` |
| M12 | ``_status`` ends a pairing only after ``PAIRING_STALE_S`` | ``test_a_pairing_past_the_grace_ends_when_the_service_holds_none`` |
| M13 | the audit of a join holds the asked period | ``test_join_binds_the_group_from_a_file`` |
| M15 | the count takes a file of an export, or a row with no bytes | ``test_the_counts_name_the_files_that_an_unlink_deletes`` |
| M16 | the count needs the flag of the files | the same test |
| M17 | the count of the number sums the listed groups only | the same test |
| M19 | the count joins the messages | ``test_the_count_is_one_cheap_read`` |
| M18 | the count reads each org | ``test_nobody_else_gets_the_counts`` |
| M14 | a new start of the same admin keeps the old time | ``test_a_new_start_of_the_same_admin_gives_the_row_a_new_time`` |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_wa_connect_routes_r8.py -v -rs

Without the database each R8 test SKIPS, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

import structlog
from acb_common import get_settings
from gateway.routes.team_chats import core, whatsapp
from gateway.team_channels import wa_control, wa_link
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit import _wa_door_kit as kit
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_team_chats_routes_r8 import (  # noqa: F401 - the fixtures too
    _admin,
    _as,
    _code,
    _count,
    _email,
    _fill,
    _group,
    _http,
    _msg,
    _rows,
    ns,
    world,
)

BASE = "/team-chats/whatsapp"
ROUTES = {
    ("GET", BASE), ("POST", f"{BASE}/connect"), ("POST", f"{BASE}/cancel"),
    ("GET", f"{BASE}/groups"), ("POST", f"{BASE}/link"), ("POST", f"{BASE}/unlink"),
    ("POST", f"{BASE}/disconnect"), ("POST", f"{BASE}/team"),
}
GROUP_A = "120363000000000101@g.us"
GROUP_B = "120363000000000102@g.us"
TITLE = "Pune sales"
QR_PREFIX = "2@NOT-A-REAL-QR-"


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_wa_connect_routes_r8.py" in r8_lists.must_run()


# ── Hermetic ────────────────────────────────────────────────────────────────

def test_the_gateway_serves_the_eight_routes_in_their_order() -> None:
    from fastapi.routing import APIRoute, iter_route_contexts
    from gateway.main import app

    served = {(m, ctx.path) for ctx in iter_route_contexts(app.routes)
              if isinstance(getattr(ctx, "original_route", None), APIRoute)
              for m in ctx.methods if ctx.path.startswith(BASE)}
    assert served == ROUTES
    # The router of this page comes first, so no `/{chat_id}` route meets a path.
    paths = [ctx.path for ctx in iter_route_contexts(app.routes)
             if isinstance(getattr(ctx, "original_route", None), APIRoute)]
    assert paths.index(BASE) < paths.index("/team-chats")
    deps = [d.dependency for d in whatsapp.router.dependencies]
    assert deps[0] is core.require_team_chats
    assert deps.index(whatsapp.require_connect) < deps.index(core.MANAGE.dependency)
    for route in whatsapp.router.routes:
        assert route.body_field is None, route.path
        assert not route.dependant.query_params, route.path


#: The pairing routes. They make and end a credential, so they are member-only.
PAIRING = ("", "/connect", "/cancel", "/disconnect", "/team")


def test_the_parity_table_holds_each_route() -> None:
    from acb_skills import chat_parity as cp

    for method, path in ROUTES:
        key = f"{method} /api{path}"
        assert key not in cp.DEBT, key
        if path.removeprefix(BASE) in PAIRING:
            assert cp.EXEMPT[key][0] == "member-only", key
            assert key not in cp.COVERED, key
        else:
            # Paid by task 6231 (TC-WA-3b).
            assert cp.COVERED[key][1] == f"{method} {path}", key
            assert key not in cp.EXEMPT, key


# ── The fake link service ───────────────────────────────────────────────────

class _Service:
    """A local link service of version 2 with one device for each org of the
    signed header. ``seen`` holds each (path, org)."""

    def __init__(self) -> None:
        self.devices: dict[str, dict[str, Any]] = {}
        self.seen: list[tuple[str, str]] = []
        self.full = False
        self.store_down = False
        self.no_people = False  # a service from before FO-71b
        self.group = ""  # of the last ask for the people
        self.posts: list[tuple[str, dict[str, str]]] = []  # each ask for an answer
        #: WN-10: each message to one person, each mode, and the next answers of
        #: `/v2/direct`. With no answer left, the message goes.
        self.directs: list[tuple[str, dict[str, str]]] = []
        self.modes: list[tuple[str, bool]] = []
        self.direct_says: list[tuple[int, dict[str, str]]] = []
        #: What `/v2/answer` says, or a call that gives it (FO-71b part 3).
        self.said: Any = (200, {"sent_at": "2026-12-24T10:00:00Z",
                                "sender_id": "100000000000009@lid"})
        me = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_a: Any) -> None:
                return

            def do_POST(self) -> None:
                raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                t = self.headers.get("X-Metorite-Time", "")
                org = self.headers.get("X-Metorite-Org", "")
                sig = self.headers.get("X-Metorite-Signature", "")
                aad = f"{t}.{self.path}.{org}".encode()
                ok = sig == kit.mac(aad + b"." + raw) and abs(int(t or 0) - time.time()) <= 300
                if ok:
                    try:
                        asked = json.loads(kit.unseal(raw, aad))
                        ok = set(asked) == {"/v2/people": {"group"}, "/v2/answer": {
                            "group", "to", "id", "text"}, "/v2/direct": {
                            "to", "id", "kind", "text"}, "/v2/direct-mode": {"on"}}.get(
                            self.path, set())
                        if self.path == "/v2/direct":
                            me.directs.append((org, asked))
                        if self.path == "/v2/direct-mode":
                            me.modes.append((org, asked["on"]))
                        if self.path == "/v2/answer":
                            me.posts.append((org, asked))
                        me.group = asked.get("group", me.group)
                    except Exception:
                        ok = False
                if not ok:
                    self.send_response(401)
                    self.end_headers()
                    return
                me.seen.append((self.path, org))
                if self.path == "/v2/answer":
                    status, body = me.said() if callable(me.said) else me.said
                elif self.path.startswith("/v2/direct"):
                    status, body = me.direct(self.path)
                else:
                    status, body = me.answer(self.path, org)
                text = f"answer.{status}.{sig}".encode()
                out = kit.seal(json.dumps(body).encode(), text)
                self.send_response(status)
                self.send_header("X-Metorite-Answer", kit.mac(text))
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def device(self, org: str) -> dict[str, Any]:
        return self.devices.setdefault(org, {"state": "none", "groups": []})

    def connect(self, org: str, name: str, *groups: tuple[str, str]) -> None:
        self.devices[org] = {"state": "connected", "name": name,
                             "groups": [{"id": g, "title": t, "size": 3} for g, t in groups]}

    def direct(self, path: str) -> tuple[int, dict[str, Any]]:
        if path == "/v2/direct-mode":
            return 200, {"on": self.modes[-1][1]}
        if self.direct_says:
            return self.direct_says.pop(0)
        if [i["id"] for _o, i in self.directs].count(self.directs[-1][1]["id"]) > 1:
            return 409, {"error": "sent"}
        return 200, {"sent_at": "2026-12-24T10:00:00Z"}

    def answer(self, path: str, org: str) -> tuple[int, dict[str, Any]]:
        d = self.device(org)
        if path == "/v2/pair":
            if self.store_down:
                return 503, {"state": "none"}
            if d["state"] == "connected":
                return 409, {"error": "exists"}
            if self.full:
                return 429, {"error": "full"}
            d.update(state="pairing", qr=f"{QR_PREFIX}{org}",
                     qr_expires_at="2026-12-12T05:48:40Z")
            return 200, {"state": "pairing"}
        if path == "/v2/status":
            body = {"state": d["state"]}
            if d["state"] == "pairing":
                body.update(qr=d["qr"], qr_expires_at=d["qr_expires_at"])
            if d["state"] == "connected":
                body["name"] = d.get("name", "")
            return 200, body
        if path == "/v2/groups":
            if d["state"] != "connected":
                return 409, {"error": "not_connected"}
            return 200, {"groups": d["groups"]}
        if path == "/v2/people" and not self.no_people:
            if d["state"] != "connected":
                return 409, {"error": "not_connected"}
            found = d.get("people", {}).get(self.group)
            return (200, found) if found else (409, {"error": "not_in_group"})
        if path == "/v2/cancel":
            if d["state"] == "pairing":
                d.update(state="none", qr=None)
            return 200, {"state": d["state"]}
        if path == "/v2/logout":
            self.devices[org] = {"state": "none", "groups": []}
            return 200, {"state": "none"}
        return 404, {}

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def wa(ns, monkeypatch) -> Iterator[Any]:  # noqa: F811 - a fixture
    """Both orgs on both flags, the fake service, and no device."""
    service = _Service()
    s = get_settings()
    monkeypatch.setattr(s, "team_chats_connect_orgs", f"{ns.a},{ns.b}", raising=False)
    monkeypatch.setattr(s, "wa_group_trial_secret", kit.SECRET, raising=False)
    monkeypatch.setattr(s, "wa_group_trial_control", service.url, raising=False)
    ns.svc = service

    def clear() -> None:
        for org in (ns.a, ns.b):
            _admin(ns.p, org, "DELETE FROM team_chat_wa_devices "
                              "WHERE organization_id = CAST(:o AS uuid)")
            _admin(ns.p, org, "DELETE FROM team_channels WHERE organization_id = CAST(:o AS uuid)")

    clear()
    try:
        yield ns
    finally:
        service.close()
        clear()


async def _get(w: Any, who: str, path: str = "") -> Any:
    return await _http(w, who, "GET", f"{BASE}{path}")


async def _post(w: Any, who: str, path: str, body: Any = None) -> Any:
    return await _http(w, who, "POST", f"{BASE}{path}", json={} if body is None else body)


def _link_body(group: str = GROUP_A, readers: tuple[str, ...] = ("asha",), **over: Any) -> dict:
    return {"group_id": group, "title": TITLE, "readers": [_email(r) for r in readers],
            "keep_days": 90, "notice_confirmed": True, **over}


async def _every(w: Any, who: str) -> dict[str, Any]:
    return {
        "status": await _get(w, who),
        "connect": await _post(w, who, "/connect", {"risk_read": True}),
        "cancel": await _post(w, who, "/cancel"),
        "groups": await _get(w, who, "/groups"),
        "link": await _post(w, who, "/link", _link_body()),
        "unlink": await _post(w, who, "/unlink", {"group_id": GROUP_A}),
        "disconnect": await _post(w, who, "/disconnect"),
        "team": await _post(w, who, "/team", {"on": True, "risk_read": True}),
    }


def _devices(w: Any, org: str) -> list[tuple[Any, ...]]:
    return _rows(w.p, org, "SELECT state, started_by::text FROM team_chat_wa_devices"
                 " WHERE organization_id = CAST(:o AS uuid)")


# ── R8: the flag and the right ──────────────────────────────────────────────

@_DB_GATE
async def test_each_route_is_404_while_the_connect_flag_leaves_the_org_out(
        wa, monkeypatch) -> None:
    for chats, connect in ((f"{wa.a},{wa.b}", wa.b), (wa.b, wa.a), (f"{wa.a},{wa.b}", "")):
        monkeypatch.setattr(get_settings(), "team_chats_orgs", chats, raising=False)
        monkeypatch.setattr(get_settings(), "team_chats_connect_orgs", connect, raising=False)
        for who in ("admin", "asha"):
            for name, r in (await _every(wa, who)).items():
                assert (r.status_code, _code(r)) == (404, "not_found"), (connect, who, name)
                assert r.headers.get("cache-control") == "no-store", name
    assert wa.svc.seen == [] and _devices(wa, wa.a) == []


@_DB_GATE
async def test_each_route_is_403_for_a_member_who_is_not_an_admin(wa) -> None:
    for who in ("asha", "nochat"):
        for name, r in (await _every(wa, who)).items():
            assert (r.status_code, _code(r)) == (403, "not_allowed"), (who, name)
            assert r.headers.get("cache-control") == "no-store", name
    assert wa.svc.seen == [] and _devices(wa, wa.a) == []
    # The positive control: an admin reads the status.
    r = await _get(wa, "admin")
    assert (r.status_code, r.json()["state"], r.headers["cache-control"]) == (
        200, "none", "no-store")


# ── R8: connect, the QR and a second admin ──────────────────────────────────

@_DB_GATE
async def test_connect_needs_the_words_of_the_risk(wa) -> None:
    for body in ({}, {"risk_read": False}, {"risk_read": "yes"}, {"risk_read": True, "x": 1}):
        r = await _post(wa, "admin", "/connect", body)
        assert (r.status_code, _code(r)) == (422, "risk_not_read"), body
    assert _devices(wa, wa.a) == [] and wa.svc.seen == []


@_DB_GATE
async def test_the_qr_goes_to_the_admin_who_started_only(wa) -> None:
    started = await _post(wa, "admin", "/connect", {"risk_read": True})
    assert started.status_code == 200, started.text
    body = started.json()
    assert (body["state"], body["qr"], body["pairing_by_other"]) == (
        "pairing", f"{QR_PREFIX}{wa.a}", False)
    assert started.headers["cache-control"] == "no-store"
    again = (await _get(wa, "admin")).json()
    assert again["qr"] == f"{QR_PREFIX}{wa.a}" and again["qr_expires_at"]
    # A second admin of the same org: no QR, and no start and no cancel.
    other = await _get(wa, "owner")
    assert other.json()["pairing_by_other"] is True and other.json()["state"] == "pairing"
    assert QR_PREFIX not in other.text and "qr" not in other.json()
    for path in ("/connect", "/cancel"):
        r = await _post(wa, "owner", path, {"risk_read": True} if path == "/connect" else None)
        assert (r.status_code, _code(r)) == (409, "pairing_by_other"), path
        assert QR_PREFIX not in r.text
    assert _devices(wa, wa.a) == [("pairing", wa.uid["admin"])]
    # The starter cancels, and the row holds no pairing then.
    done = await _post(wa, "admin", "/cancel")
    assert done.json()["state"] == "none" and "qr" not in done.json()
    assert _devices(wa, wa.a) == [("disconnected", None)]
    assert {o for _p, o in wa.svc.seen} == {wa.a}


@_DB_GATE
@pytest.mark.parametrize("refusal", ["exists", "full", "try_again", "unavailable"])
async def test_a_start_that_the_service_refuses_holds_no_pairing(
        wa, monkeypatch, refusal: str) -> None:
    want = {"exists": (409, "exists"), "full": (429, "full"),
            "try_again": (503, "try_again"), "unavailable": (503, "wa_unavailable")}[refusal]
    if refusal == "exists":
        wa.svc.connect(wa.a, "Shop")
    wa.svc.full = refusal == "full"
    wa.svc.store_down = refusal == "try_again"
    if refusal == "unavailable":
        monkeypatch.setattr(get_settings(), "wa_group_trial_control", "http://127.0.0.1:9",
                            raising=False)
    r = await _post(wa, "admin", "/connect", {"risk_read": True})
    assert (r.status_code, _code(r)) == want
    assert r.headers["cache-control"] == "no-store"
    assert _devices(wa, wa.a) == [("disconnected", None)]
    # So the second admin may start one now.
    if refusal != "exists":
        wa.svc.full = wa.svc.store_down = False
        monkeypatch.setattr(get_settings(), "wa_group_trial_control", wa.svc.url, raising=False)
        r = await _post(wa, "owner", "/connect", {"risk_read": True})
        assert r.status_code == 200 and r.json()["qr"] == f"{QR_PREFIX}{wa.a}"


@_DB_GATE
async def test_a_stale_pairing_ends_when_the_service_holds_none(wa) -> None:
    await _post(wa, "admin", "/connect", {"risk_read": True})
    wa.svc.device(wa.a)["state"] = "none"
    _admin(wa.p, wa.a, "UPDATE team_chat_wa_devices SET state_changed_at = now() - "
                       "make_interval(secs => :s) WHERE organization_id = CAST(:o AS uuid)",
           s=wa_link.PAIRING_STALE_S + 5)
    r = (await _get(wa, "owner")).json()
    assert (r["state"], r["pairing_by_other"]) == ("none", False)
    assert _devices(wa, wa.a) == [("disconnected", None)]


@_DB_GATE
async def test_a_pairing_past_the_grace_ends_when_the_service_holds_none(wa) -> None:
    await _post(wa, "admin", "/connect", {"risk_read": True})
    wa.svc.device(wa.a)["state"] = "none"
    # A pairing that is younger than the grace stays: its start may still wait.
    r = (await _get(wa, "owner")).json()
    assert (r["state"], r["pairing_by_other"]) == ("pairing", True)
    assert _devices(wa, wa.a) == [("pairing", wa.uid["admin"])]
    _admin(wa.p, wa.a, "UPDATE team_chat_wa_devices SET state_changed_at = now() - "
                       "make_interval(secs => :s) WHERE organization_id = CAST(:o AS uuid)",
           s=wa_link.PAIRING_GRACE_S + 5)
    assert wa_link.PAIRING_GRACE_S + 5 < wa_link.PAIRING_STALE_S
    r = (await _get(wa, "owner")).json()
    assert (r["state"], r["pairing_by_other"]) == ("none", False)
    assert _devices(wa, wa.a) == [("disconnected", None)]
    # So the second admin starts a pairing, and gets no 409.
    r = await _post(wa, "owner", "/connect", {"risk_read": True})
    assert r.status_code == 200 and r.json()["qr"] == f"{QR_PREFIX}{wa.a}"


@_DB_GATE
async def test_a_new_start_of_the_same_admin_gives_the_row_a_new_time(wa) -> None:
    await _post(wa, "admin", "/connect", {"risk_read": True})
    _admin(wa.p, wa.a, "UPDATE team_chat_wa_devices SET state_changed_at = now() - "
                       "make_interval(secs => :s) WHERE organization_id = CAST(:o AS uuid)",
           s=wa_link.PAIRING_GRACE_S + 5)
    assert (await _post(wa, "admin", "/connect", {"risk_read": True})).status_code == 200
    wa.svc.device(wa.a)["state"] = "none"
    # The grace counts from the new start, so the pairing stays.
    r = (await _get(wa, "owner")).json()
    assert (r["state"], r["pairing_by_other"]) == ("pairing", True)
    assert _devices(wa, wa.a) == [("pairing", wa.uid["admin"])]


@_DB_GATE
async def test_an_admin_of_b_never_gets_the_status_or_the_qr_of_a(wa) -> None:
    await _post(wa, "admin", "/connect", {"risk_read": True})
    wa.svc.seen.clear()
    for path in ("", "/groups"):
        r = await _get(wa, "bea", path)
        assert QR_PREFIX not in r.text and wa.a not in r.text, path
    assert (await _get(wa, "bea")).json()["state"] == "none"
    assert {o for _p, o in wa.svc.seen} == {wa.b}
    assert _devices(wa, wa.b) == []
    # Bea's cancel and disconnect touch the device of org B only.
    await _post(wa, "bea", "/cancel")
    await _post(wa, "bea", "/disconnect")
    assert wa.svc.device(wa.a)["state"] == "pairing"
    assert _devices(wa, wa.a) == [("pairing", wa.uid["admin"])]


# ── R8: the groups and a link ───────────────────────────────────────────────

@_DB_GATE
async def test_the_groups_need_a_connected_number(wa) -> None:
    r = await _get(wa, "admin", "/groups")
    assert (r.status_code, _code(r)) == (409, "not_connected")


@_DB_GATE
async def test_a_link_needs_a_reader_and_the_notice(wa, monkeypatch) -> None:
    wa.svc.connect(wa.a, "Shop", (GROUP_A, TITLE))
    cases = {
        "no_readers": _link_body(readers=()),
        "no_notice": _link_body(notice_confirmed=False),
        "unknown_reader": _link_body(readers=("bea",)),
        "bad_group": _link_body(group="not-a-group"),
        "bad_request": {**_link_body(), "org": wa.b},
    }
    for code, body in cases.items():
        r = await _post(wa, "admin", "/link", body)
        assert r.status_code == 422 and _code(r) == code, (code, r.text)
    assert _count(wa, "team_chat_wa_links") == 0 and _count(wa, "team_channels") == 0
    r = await _post(wa, "admin", "/link", _link_body())
    assert r.status_code == 200, r.text
    assert r.json()["chat"]["title"] == TITLE and r.json()["joined"] is False
    assert _count(wa, "team_chat_wa_links") == 1
    row = {"id": GROUP_A, "title": TITLE, "size": 3, "linked": True,
           "file_channel_id": None, "kept_channel_id": None}
    # Off TEAM_CHATS_FILES_ORGS, the answer is the one of before FILES-6b.
    assert (await _get(wa, "admin", "/groups")).json() == {"groups": [row]}
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "team_chats_files_orgs", wa.a, raising=False)
    assert (await _get(wa, "admin", "/groups")).json() == {"groups": [row], "files_on": True}
    monkeypatch.setattr(get_settings(), "team_chats_files_orgs", wa.b, raising=False)
    assert (await _get(wa, "admin", "/groups")).json() == {"groups": [row]}
    again = await _post(wa, "admin", "/link", _link_body())
    assert (again.status_code, _code(again)) == (409, "linked")
    audit = [e for e in wa.audit if e.action == "org.team_chat_linked"]
    assert len(audit) == 1
    assert TITLE not in repr(audit[0]) and GROUP_A not in repr(audit[0])
    assert audit[0].payload["readers"] == 1 and audit[0].payload["keep_days"] == 90


def seed_files(w: Any, org: str, chat: str, n: int, *, source: str = "trial",
               state: str = "stored", messages: int = 0) -> None:
    """*n* messages of *source* in the group, each with a file. *messages* more have none."""
    _admin(w.p, org, """
        WITH said AS (
          INSERT INTO team_channel_messages
                 (organization_id, channel_id, source, source_key, sent_at, kind, media_name)
          SELECT CAST(:o AS uuid), CAST(:c AS uuid), CAST(:source AS text),
                 CAST(:state AS text) || n, now() - n * interval '1 minute', 'media', 'x.pdf'
            FROM generate_series(1, CAST(:n AS integer) + CAST(:more AS integer)) AS n
          RETURNING id, source_key)
        INSERT INTO team_channel_files
               (organization_id, channel_id, message_id, state, kind, mime, size_bytes, sha256,
                content)
        SELECT CAST(:o AS uuid), CAST(:c AS uuid), id, CAST(:state AS text),
               CASE WHEN kept THEN 'document' END, CASE WHEN kept THEN 'application/pdf' END,
               CASE WHEN kept THEN 1 END, CASE WHEN kept THEN repeat('a', 64) END,
               CASE WHEN kept THEN CAST('x' AS bytea) END
          FROM said, LATERAL (SELECT CAST(:state AS text) = 'stored' AS kept) AS k
         WHERE CAST(substr(source_key, length(CAST(:state AS text)) + 1) AS integer)
               <= CAST(:n AS integer)
    """, c=chat, source=source, state=state, n=n, more=messages)


async def _linked(w: Any, who: str = "admin", group: str = GROUP_A, reader: str = "asha",
                  title: str = TITLE) -> str:
    r = await _post(w, who, "/link", _link_body(group, readers=(reader,), title=title))
    assert r.status_code == 200, r.text
    return str(r.json()["chat"]["id"])


async def _counts(w: Any, who: str = "admin") -> tuple[dict[str, Any], Any]:
    """``live_files`` of each group that has the key, and of the status."""
    rows = (await _get(w, who, "/groups")).json()["groups"]
    status = (await _get(w, who)).json()
    return {g["id"]: g["live_files"] for g in rows if "live_files" in g}, status.get("live_files")


@_DB_GATE
async def test_the_counts_name_the_files_that_an_unlink_deletes(wa, monkeypatch) -> None:
    """Task 7317. The org is off the flag of the files, and its files still go."""
    wa.svc.connect(wa.a, "Shop", (GROUP_A, TITLE), (GROUP_B, "Other"))
    one = await _linked(wa)
    two = await _linked(wa, group=GROUP_B, title="Other")
    seed_files(wa, wa.a, one, 4, source="export")
    seed_files(wa, wa.a, one, 5, state="too_large")
    assert await _counts(wa) == ({}, None), "no file of the live number has bytes"
    seed_files(wa, wa.a, one, 3)
    seed_files(wa, wa.a, two, 2)
    for orgs in ("", wa.a):
        monkeypatch.setattr(get_settings(), "team_chats_files_orgs", orgs, raising=False)
        assert await _counts(wa) == ({GROUP_A: 3, GROUP_B: 2}, 5), orgs
    monkeypatch.setattr(get_settings(), "team_chats_files_orgs", "", raising=False)
    # The number left a group, or lost its line. A Disconnect still takes each file.
    wa.svc.device(wa.a)["groups"] = [{"id": GROUP_A, "title": TITLE, "size": 3}]
    assert await _counts(wa) == ({GROUP_A: 3, GROUP_B: 2}, 5)
    wa.svc.device(wa.a)["state"] = "disconnected"
    assert (await _get(wa, "admin")).json()["live_files"] == 5
    wa.svc.device(wa.a)["state"] = "connected"
    # The acts take what the counts said, and nothing else.
    assert (await _post(wa, "admin", "/unlink", {"group_id": GROUP_A})).status_code == 200
    assert await _counts(wa) == ({GROUP_B: 2}, 2)
    assert _count(wa, "team_channel_files", where="state = 'stored'") == 4 + 2
    assert (await _post(wa, "admin", "/disconnect")).status_code == 200
    assert _count(wa, "team_channel_files") == 4


@_DB_GATE
async def test_nobody_else_gets_the_counts(wa) -> None:
    for org, name in ((wa.a, "Shop A"), (wa.b, "Shop B")):
        wa.svc.connect(org, name, (GROUP_A, TITLE))
    chat = await _linked(wa)
    await _linked(wa, "bea", reader="bea")
    seed_files(wa, wa.a, chat, 3)
    # Asha reads the group, and she is no admin.
    for path in ("", "/groups"):
        r = await _get(wa, "asha", path)
        assert r.status_code == 403 and "live_files" not in r.text, path
    listed = await _http(wa, "asha", "GET", "/team-chats")
    assert listed.status_code == 200 and chat in listed.text and "live_files" not in listed.text
    assert await _counts(wa, "bea") == ({}, None)
    assert await _counts(wa) == ({GROUP_A: 3}, 3)
    # RLS alone holds it too, as the role of the app and with no filter in the text.
    from gateway.team_channels import files
    from gateway.team_channels.store import _BOUND_ORG
    from sqlalchemy import text

    bare = files._LIVE_COUNTS_SQL.replace(f"f.organization_id = {_BOUND_ORG}", "true")
    assert bare != files._LIVE_COUNTS_SQL
    async with _as(wa, wa.b) as db:
        assert await files.live_counts(db) == {}
        assert (await db.execute(text(bare))).all() == []


@_DB_GATE
async def test_a_linked_group_that_the_number_left_stays_in_the_list(wa, monkeypatch) -> None:
    """Task 7405. An admin sees it and unlinks it. Another company sees its own only."""
    from gateway.routes.team_chats import whatsapp as routes

    wa.svc.connect(wa.a, "Shop", (GROUP_A, TITLE), (GROUP_B, "Other"))
    wa.svc.connect(wa.b, "Shop B", (GROUP_B, "Their group"))
    chat = await _linked(wa)
    seed_files(wa, wa.a, chat, 3)
    wa.svc.device(wa.a)["groups"] = [{"id": GROUP_B, "title": "Other", "size": 3}]

    async def rows(who: str = "admin") -> dict[str, Any]:
        r = await _get(wa, who, "/groups")
        assert r.status_code == 200, r.text
        return {g["id"]: g for g in r.json()["groups"]}

    listed = await rows()
    assert set(listed) == {GROUP_A, GROUP_B} and "left" not in listed[GROUP_B]
    assert listed[GROUP_A] == {
        "id": GROUP_A, "title": TITLE, "size": 0, "linked": True, "left": True,
        "file_channel_id": None, "kept_channel_id": None, "live_files": 3}
    theirs = await rows("bea")
    assert set(theirs) == {GROUP_B} and TITLE not in str(theirs)
    r = await _get(wa, "asha", "/groups")
    assert r.status_code == 403 and TITLE not in r.text
    # A full answer of the service can miss a group that the number is in.
    monkeypatch.setattr(routes, "MAX_LISTED", 1)
    assert set(await rows()) == {GROUP_B}
    monkeypatch.undo()


@_DB_GATE
async def test_an_unlink_of_a_left_group_takes_it_off_the_list(wa) -> None:
    wa.svc.connect(wa.a, "Shop", (GROUP_A, TITLE))
    await _linked(wa)
    wa.svc.device(wa.a)["groups"] = []
    assert [g["id"] for g in (await _get(wa, "admin", "/groups")).json()["groups"]] == [GROUP_A]
    assert (await _post(wa, "admin", "/unlink", {"group_id": GROUP_A})).status_code == 200
    assert (await _get(wa, "admin", "/groups")).json()["groups"] == []
    # The number is in the group again: it is an earlier link, and no left group.
    wa.svc.device(wa.a)["groups"] = [{"id": GROUP_A, "title": TITLE, "size": 3}]
    [again] = (await _get(wa, "admin", "/groups")).json()["groups"]
    assert again["linked"] is False and again["kept_channel_id"] and "left" not in again


@_DB_GATE
async def test_the_count_is_one_cheap_read(wa) -> None:
    """60,000 messages and 2,000 files of the live number, beside another org of the same size.
    An index gives the message of each file, also with the statistics of before the rows. So
    the read grows with the files of the org, and never with the messages."""
    from gateway.team_channels import files
    from sqlalchemy import text

    wa.svc.connect(wa.a, "Shop", (GROUP_A, TITLE))
    wa.svc.connect(wa.b, "Shop B", (GROUP_A, TITLE))
    chat, other = await _linked(wa), await _linked(wa, "bea", reader="bea")
    for org, cid in ((wa.a, chat), (wa.b, other)):
        seed_files(wa, org, cid, 2000, messages=58_000)
    for fresh in (False, True):
        if fresh:
            _admin(wa.p, wa.a, "ANALYZE team_channel_messages")
            _admin(wa.p, wa.a, "ANALYZE team_channel_files")
        async with _as(wa) as db:
            assert await files.live_counts(db) == {chat: 2000}
            plan = (await db.execute(text(
                "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + files._LIVE_COUNTS_SQL))).scalar_one()
        [top] = plan if isinstance(plan, list) else json.loads(plan)
        nodes = list(_nodes(top["Plan"]))
        [said] = [n for n in nodes if n.get("Relation Name") == "team_channel_messages"]
        assert said["Node Type"] in ("Index Scan", "Index Only Scan"), said
        # One lookup for each of the 2,000 files, and none for the 58,000 other messages.
        assert (said["Actual Loops"], said["Actual Rows"]) == (2000, 1), said


def _nodes(node: dict[str, Any]) -> Iterator[dict[str, Any]]:
    yield node
    for child in node.get("Plans", ()):
        yield from _nodes(child)


@_DB_GATE
async def test_a_group_linked_in_a_is_not_linked_in_b(wa) -> None:
    wa.svc.connect(wa.a, "Shop A", (GROUP_A, TITLE))
    wa.svc.connect(wa.b, "Shop B", (GROUP_A, TITLE))
    assert (await _post(wa, "admin", "/link", _link_body())).status_code == 200
    seen_b = (await _get(wa, "bea", "/groups")).json()["groups"]
    assert [g["linked"] for g in seen_b] == [False]
    r = await _post(wa, "bea", "/link", _link_body(readers=("bea",)))
    assert r.status_code == 200, r.text
    assert _count(wa, "team_channels", wa.b) == 1 and _count(wa, "team_channels", wa.a) == 1


def _yesterday() -> datetime:
    """The time of a stored message. A fixed date leaves the ``keep_days`` of its
    chat, the insert then drops the message, and the R8 gate stops each release
    (tasks 6411 and 6413)."""
    return datetime.now(UTC) - timedelta(days=1)


@_DB_GATE
async def test_join_binds_the_group_from_a_file(wa) -> None:
    file_chat = await _group(wa, "asha", title=TITLE, keep_days=30)
    await _fill(wa, file_chat, [_msg("f1", _yesterday())])
    other_b = await _group(wa, "bea", org=wa.b, title=TITLE)
    wa.svc.connect(wa.a, "Shop", (GROUP_A, f"  {TITLE.upper()} "), (GROUP_B, "Other"))
    groups = {g["id"]: g for g in (await _get(wa, "admin", "/groups")).json()["groups"]}
    assert groups[GROUP_A]["file_channel_id"] == file_chat
    assert groups[GROUP_B]["file_channel_id"] is None
    # A group of another org is no group from a file here.
    r = await _post(wa, "admin", "/link", _link_body(join_channel_id=other_b))
    assert (r.status_code, _code(r)) == (422, "no_channel")
    r = await _post(wa, "admin", "/link", _link_body(join_channel_id=file_chat))
    assert r.status_code == 200, r.text
    assert (r.json()["chat"]["id"], r.json()["joined"]) == (file_chat, True)
    # The group keeps its own period, and the audit row holds that period.
    assert r.json()["chat"]["keep_days"] == 30
    audit = [e for e in wa.audit if e.action == "org.team_chat_linked"]
    assert [(e.payload["joined"], e.payload["keep_days"]) for e in audit] == [(True, 30)]
    assert _rows(wa.p, wa.a, "SELECT provider_id FROM team_channels WHERE id = CAST(:c AS uuid)",
                 c=file_chat) == [(f"wal:{wa.a}:{GROUP_A}",)]
    assert _count(wa, "team_channels") == 1 and _count(wa) == 1
    assert _rows(wa.p, wa.b, "SELECT provider_id LIKE 'import:%' FROM team_channels"
                 " WHERE organization_id = CAST(:o AS uuid)") == [(True,)]


@_DB_GATE
async def test_a_title_of_another_group_is_refused_for_a_new_link(wa) -> None:
    await _group(wa, "asha", title=TITLE)
    wa.svc.connect(wa.a, "Shop", (GROUP_A, TITLE))
    r = await _post(wa, "admin", "/link", _link_body())
    assert (r.status_code, _code(r)) == (409, "title_taken")
    assert _count(wa, "team_chat_wa_links") == 0 and _count(wa, "team_channels") == 1


@_DB_GATE
async def test_disconnect_and_unlink_keep_the_history(wa) -> None:
    wa.svc.connect(wa.a, "Shop", (GROUP_A, TITLE))
    _admin(wa.p, wa.a, "INSERT INTO team_chat_wa_devices (organization_id, state, device_jid) "
                       "VALUES (CAST(:o AS uuid), 'connected', :d)", d=kit.DEVICE_A)
    chat = (await _post(wa, "admin", "/link", _link_body())).json()["chat"]["id"]
    await _fill(wa, chat, [_msg("w1", _yesterday())], source="trial")
    r = await _post(wa, "admin", "/unlink", {"group_id": GROUP_A})
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert (await _post(wa, "admin", "/unlink", {"group_id": GROUP_A})).status_code == 404
    assert _count(wa) == 1 and _count(wa, "team_channels", where="state = 'active'") == 1
    groups = (await _get(wa, "admin", "/groups")).json()["groups"]
    assert groups[0]["linked"] is False
    r = await _post(wa, "admin", "/disconnect")
    assert r.status_code == 200 and r.json()["state"] == "none"
    assert ("/v2/logout", wa.a) in wa.svc.seen
    assert _rows(wa.p, wa.a, "SELECT state, device_jid FROM team_chat_wa_devices"
                 " WHERE organization_id = CAST(:o AS uuid)") == [
        ("disconnected", None)]
    assert _count(wa) == 1 and _count(wa, "team_channels", where="state = 'active'") == 1
    assert [e.action for e in wa.audit if e.action.startswith("org.team_chat_")] == [
        "org.team_chat_linked", "org.team_chat_unlinked", "org.team_chat_wa_disconnected"]


@_DB_GATE
async def test_an_admin_who_is_not_named_reads_no_message_of_a_linked_group(wa) -> None:
    """D271: the link names Asha. The admin who linked it reads nothing."""
    wa.svc.connect(wa.a, "Shop", (GROUP_A, TITLE))
    chat = (await _post(wa, "admin", "/link", _link_body())).json()["chat"]["id"]
    await _fill(wa, chat, [_msg("w1", _yesterday(), kit.SECRET_TEXT)],
                source="trial")
    for who in ("admin", "owner"):
        r = await _http(wa, who, "GET", f"/team-chats/{chat}/messages")
        assert (r.status_code, _code(r)) == (404, "no_chat"), who
        assert kit.SECRET_TEXT not in r.text
    r = await _http(wa, "asha", "GET", f"/team-chats/{chat}/messages")
    assert r.status_code == 200 and kit.SECRET_TEXT in r.text


@_DB_GATE
async def test_the_status_shows_the_holes_and_names_no_group(wa) -> None:
    wa.svc.connect(wa.a, "Shop", (GROUP_A, TITLE), (GROUP_B, "Other"))
    _admin(wa.p, wa.a, "INSERT INTO team_chat_wa_devices (organization_id, state, device_jid, "
                       "display_name) VALUES (CAST(:o AS uuid), 'connected', :d, 'Shop')",
           d=kit.DEVICE_A)
    chats = [(await _post(wa, "admin", "/link", _link_body(g, title=t))).json()["chat"]["id"]
             for g, t in ((GROUP_A, TITLE), (GROUP_B, "Other"))]
    async with _as(wa) as db:
        from gateway.team_channels import ingest

        await ingest.record_gaps(db, chats, reason="offline",
                                 from_at=datetime(2026, 12, 11, 5, tzinfo=UTC),
                                 to_at=datetime(2026, 12, 11, 6, tzinfo=UTC))
    r = await _get(wa, "admin")
    body = r.json()
    assert (body["state"], body["name"]) == ("connected", "Shop")
    assert body["holes"]["count"] == 1 and len(body["holes"]["shown"]) == 1
    assert body["holes"]["oldest_from"].startswith("2026-12-11T05:00")
    for word in (*chats, TITLE, "Other", GROUP_A, GROUP_B, kit.DEVICE_A):
        assert word not in r.text, word


@_DB_GATE
async def test_a_logged_out_or_banned_number_shows_why(wa) -> None:
    for state in ("logged_out", "banned"):
        _admin(wa.p, wa.a, "DELETE FROM team_chat_wa_devices"
                           " WHERE organization_id = CAST(:o AS uuid)")
        _admin(wa.p, wa.a, "INSERT INTO team_chat_wa_devices (organization_id, state) "
                           "VALUES (CAST(:o AS uuid), :s)", s=state)
        assert (await _get(wa, "admin")).json()["state"] == state


@_DB_GATE
async def test_no_log_line_holds_a_qr_a_title_a_name_or_a_jid(wa, monkeypatch, caplog) -> None:
    monkeypatch.setattr(whatsapp, "_log", structlog.get_logger(f"kit-{uuid.uuid4().hex[:6]}"))
    caplog.set_level(logging.DEBUG)
    with kit.captured(monkeypatch, caplog) as shown:
        await _post(wa, "admin", "/connect", {"risk_read": True})
        await _get(wa, "admin")
        wa.svc.connect(wa.a, kit.SECRET_NUMBER_NAME, (GROUP_A, TITLE))
        await _get(wa, "admin")
        await _get(wa, "admin", "/groups")
        await _post(wa, "admin", "/link", _link_body())
        await _post(wa, "admin", "/unlink", {"group_id": GROUP_A})
        monkeypatch.setattr(get_settings(), "wa_group_trial_control", "http://127.0.0.1:9",
                            raising=False)
        await _get(wa, "admin")
        text = shown()
    assert "team_chats.wa_control" in text and "wa_page_control" in text
    assert kit.leaks(text, QR_PREFIX, TITLE, GROUP_A) == []


def test_the_control_error_codes_are_fixed() -> None:
    """A refusal of the service gives one of two codes, and never a value."""
    for code in ("closed", "not_loopback", "unbound", "unavailable", "refused", "bad_answer",
                 "try_again"):
        got = whatsapp._control_refusal(wa_control.ControlError(code))
        assert got.detail["code"] in ("wa_unavailable", "try_again")


# ── WN-10: "Send to the team" ───────────────────────────────────────────────

@_DB_GATE
async def test_an_admin_turns_the_messages_to_the_team_on_and_off(wa, monkeypatch) -> None:
    from gateway.reach import team_number

    monkeypatch.setattr(team_number, "_MODE_WAITS", (0.0,))
    on = {"on": True, "risk_read": True}
    s = get_settings()

    def switch(org: str) -> list[Any]:
        return _rows(wa.p, org, "SELECT team_send_jid = device_jid FROM team_chat_wa_devices "
                                "WHERE organization_id = CAST(:o AS uuid)")

    def device(org: str, jid: str, state: str) -> None:
        with wa.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM team_chat_wa_devices WHERE organization_id = "
                           "CAST(:o AS uuid)"), {"o": org})
            c.execute(text("INSERT INTO team_chat_wa_devices (organization_id, device_jid, state) "
                           "VALUES (CAST(:o AS uuid), :d, :s)"), {"o": org, "d": jid, "s": state})

    # With the flag off, the route does not exist and the page does not hear of it.
    monkeypatch.setattr(s, "whatsapp_team_number_orgs", wa.b, raising=False)
    r = await _post(wa, "admin", "/team", on)
    assert (r.status_code, _code(r)) == (404, "not_found")
    assert "team" not in (await _get(wa, "admin")).json()

    monkeypatch.setattr(s, "whatsapp_team_number_orgs", f"{wa.a},{wa.b}", raising=False)
    for who in ("asha", "nochat"):
        r = await _post(wa, who, "/team", on)
        assert (r.status_code, _code(r)) == (403, "not_allowed"), who
    for body in ({"on": True}, {"on": True, "risk_read": False}):
        r = await _post(wa, "admin", "/team", body)
        assert (r.status_code, _code(r)) == (422, "risk_not_read"), body
    # No device, and then one that is not connected.
    r = await _post(wa, "admin", "/team", on)
    assert (r.status_code, _code(r)) == (409, "not_connected")
    device(wa.a, "15550000001:11@s.whatsapp.net", "disconnected")
    r = await _post(wa, "admin", "/team", on)
    assert (r.status_code, _code(r)) == (409, "not_connected")

    device(wa.a, "15550000001:11@s.whatsapp.net", "connected")
    device(wa.b, "15550000002:12@s.whatsapp.net", "connected")
    # A body with an org is refused, and no other org changes.
    assert (await _post(wa, "admin", "/team", {**on, "org": wa.b})).status_code == 422
    r = await _post(wa, "admin", "/team", on)
    assert (r.status_code, r.json()["team"]) == (200, True)
    assert [tuple(x) for x in switch(wa.a)] == [(True,)]
    assert [tuple(x) for x in switch(wa.b)] == [(None,)]
    # "Off" needs no tick.
    r = await _post(wa, "admin", "/team", {"on": False})
    assert (r.status_code, r.json()["team"]) == (200, False)
    if team_number._MODES:
        await asyncio.wait_for(asyncio.gather(*team_number._MODES), timeout=20)
    assert wa.svc.modes and {org for org, _ in wa.svc.modes} == {wa.a}
    assert wa.svc.directs == []
