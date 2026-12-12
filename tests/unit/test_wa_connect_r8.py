"""TC-WA-1: the door for many orgs, the writers and the control client
(task 4485, D272).

Spec: ``project-docs/specs/team_chats.md`` §7.12.4, items 2 to 14. Code:
``gateway/routes/team_chats/wa_door.py``, ``gateway/team_channels/wa_link.py``,
``wa_control.py``, ``store.py`` and ``ingest.py``. Migration 771.

Two halves.

* **Hermetic**: the control client against a local fake service that speaks
  the wire of ``contract/v2`` with its own crypto, the registries and the
  purge hook.
* **R8** (a REAL Postgres): two orgs, each with a device, through the REAL
  gateway app, as the NOSUPERUSER NOBYPASSRLS role of
  ``test_h3_rls_promotion_rehearsal``.

Each item of §7.12.4 has a test named ``test_item<N>_...``. Item 1 is
``test_wa_trial_ingest_r8.py``. Item 12 is the green run of the suites it
names.

Mutation table (R7). Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| M1 | ``device_is`` drops the JID check | ``test_item3_the_header_of_a_and_the_device_of_b_store_nothing`` |
| M2 | the door binds the org of the device row of any org | ``test_item4_a_group_of_a_sent_under_b_stores_nothing`` |
| M3 | ``paired`` stores the JID on a connected row | ``test_item5_paired_sets_the_jid_of_a_row_in_pairing_only`` |
| M4 | ``connected`` makes no row | ``test_item5_connected_makes_the_row_of_an_org_with_none`` |
| M5 | ``linked_channels`` reads each org | ``test_item6_an_offline_gap_fans_out_in_its_org_only`` |
| M6 | ``verify_answer`` is always True | ``test_item8_an_answer_with_a_bad_header_is_refused`` |
| M7 | ``FLOOD_CAP`` counts each org together | ``test_item9_the_1201st_message_of_an_org_in_a_minute_gets_a_503`` |
| M8 | the ``wal:`` id drops the org | ``test_item10_two_orgs_link_the_same_group_and_each_gets_a_channel`` |
| M9 | ``link_whatsapp_group`` makes a new channel each time | ``test_item11_a_link_again_after_an_unlink_uses_the_same_channel`` |
| M10 | ``_CHILD_TABLES`` drops the links | ``test_item13_a_remove_of_the_group_takes_its_links_and_gaps`` |
| M11 | the purge drops ``wa_link.forget_member`` | ``test_item13_the_purge_clears_started_by_and_linked_by`` |
| M12 | ``start_pairing`` takes over a pairing of another admin | ``test_a_second_admin_gets_pairing_by_other`` |
| M13 | a store fault of an event holds the line | ``test_an_event_that_the_database_refuses_is_a_row_fault`` |
| M14 | the cap counts a group that no admin linked | ``test_item9_the_1201st_message_of_an_org_in_a_minute_gets_a_503`` |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_wa_connect_r8.py -v -rs

Without the database each R8 test SKIPS, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

import ast
import json
import threading
import time
import uuid
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

from gateway.routes.team_chats import wa_door
from gateway.team_channels import ingest, store, wa_control, wa_link

from tests.unit import _r8_lists as r8_lists
from tests.unit import _wa_door_kit as kit
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_ROOT = Path(__file__).resolve().parents[2]
TAG = uuid.uuid4().hex[:8]


def _email(key: str) -> str:
    return f"{key}.{TAG}@wa-connect.test"


# ── Hermetic: the registries ────────────────────────────────────────────────

def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_wa_connect_r8.py" in r8_lists.must_run()


def test_item14_the_settings_and_the_flag_are_registered() -> None:
    from acb_common import env_guard, get_settings
    from acb_common.flag_registry import OWNER_ONLY_FLAGS, FlagRegistry

    assert "team_chats_connect_orgs" in FlagRegistry.model_fields
    assert "team_chats_connect_orgs" in OWNER_ONLY_FLAGS
    s = get_settings()
    assert type(s).model_fields["wa_group_trial_secret"].default == ""
    assert type(s).model_fields["wa_group_trial_control"].default == "http://127.0.0.1:8096"
    for name in ("TEAM_CHATS_CONNECT_ORGS", "WA_GROUP_TRIAL_SECRET", "WA_GROUP_TRIAL_CONTROL"):
        assert env_guard.is_platform_env(name), name
    assert "\n`TEAM_CHATS_CONNECT_ORGS` " in (_ROOT / "docs" / "flag_reload.md").read_text(
        encoding="utf-8")


def test_item14_the_flag_needs_both_lists(monkeypatch) -> None:
    from acb_common import get_settings
    from gateway.team_channels.flags import team_chats_connect_allowed

    org = str(uuid.uuid4())
    s = get_settings()
    for chats, connect, want in (("", "", False), (org, "", False), ("", org, False),
                                 (org, org, True), ("*", "*", True)):
        monkeypatch.setattr(s, "team_chats_orgs", chats, raising=False)
        monkeypatch.setattr(s, "team_chats_connect_orgs", connect, raising=False)
        assert team_chats_connect_allowed(org) is want, (chats, connect)
    assert team_chats_connect_allowed(None) is False


def test_the_schemas_load_in_the_checkout_and_a_missing_one_logs_one_line(
        monkeypatch, tmp_path, caplog) -> None:
    from gateway.team_channels import wa_wire

    assert wa_wire.schemas_present() and wa_door.check_schemas()
    monkeypatch.setattr(wa_wire, "CONTRACT", tmp_path)
    wa_wire._validator.cache_clear()
    try:
        with kit.captured(monkeypatch, caplog) as shown:
            assert wa_door.check_schemas() is False
            text = shown()
        assert text.count("wa_door_schemas_missing") == 1
    finally:
        monkeypatch.undo()
        wa_wire._validator.cache_clear()
    assert wa_wire.schemas_present()


def test_item13_the_purge_calls_the_forget_of_the_device_and_the_links() -> None:
    src = (_ROOT / "apps/services/gateway/gateway/routes/admin/members.py").read_text(
        encoding="utf-8")
    tree = ast.parse(src)
    fn = next(n for n in ast.walk(tree)
              if isinstance(n, ast.AsyncFunctionDef) and n.name == "purge_member_rows")
    calls = {ast.unparse(c.func) for c in ast.walk(fn) if isinstance(c, ast.Call)}
    assert "wa_link.forget_member" in calls
    assert {"team_chat_wa_links", "team_channel_gaps"} <= set(store._CHILD_TABLES)


# ── Hermetic: the control client against a fake service (item 8) ────────────

class _Fake:
    """A local service that speaks the wire with the kit's crypto. ``plan``
    names the answer of each path: (status, body, how). ``how`` is ``good``,
    ``bad_header``, ``no_header``, ``other_status`` or ``plain``."""

    def __init__(self) -> None:
        self.plan: dict[str, tuple[int, dict[str, Any], str]] = {}
        self.seen: list[tuple[str, str, bytes]] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_a: Any) -> None:
                return

            def do_POST(self) -> None:
                raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                t = self.headers.get("X-Metorite-Time", "")
                org = self.headers.get("X-Metorite-Org", "")
                sig = self.headers.get("X-Metorite-Signature", "")
                aad = f"{t}.{self.path}.{org}".encode()
                ok = sig == kit.mac(aad + b"." + raw) and abs(int(t) - time.time()) <= 300
                plain = b""
                if ok:
                    try:
                        plain = kit.unseal(raw, aad)
                    except Exception:
                        ok = False
                if not ok:
                    self.send_response(401)
                    self.end_headers()
                    self.wfile.write(b"{}")
                    return
                fake.seen.append((self.path, org, plain))
                status, body, how = fake.plan.get(self.path, (200, {"state": "none"}, "good"))
                signed_status = status + 1 if how == "other_status" else status
                text = f"answer.{signed_status}.{sig}".encode()
                out = (json.dumps(body).encode() if how == "plain"
                       else kit.seal(json.dumps(body).encode(), text))
                self.send_response(status)
                if how in ("good", "other_status"):
                    self.send_header("X-Metorite-Answer", kit.mac(text))
                elif how == "bad_header":
                    self.send_header("X-Metorite-Answer", "sha256=" + "0" * 64)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def fake(monkeypatch) -> Iterator[Any]:
    from acb_common import db as shared_db
    from acb_common import get_settings

    service = _Fake()
    s = get_settings()
    monkeypatch.setattr(s, "wa_group_trial_secret", kit.SECRET, raising=False)
    monkeypatch.setattr(s, "wa_group_trial_control", service.url, raising=False)
    service.org = str(uuid.uuid4())
    token = shared_db._TENANT.set(service.org)
    try:
        yield service
    finally:
        shared_db._TENANT.reset(token)
        service.close()


async def test_item8_each_call_is_sealed_and_signed_for_the_bound_org(fake) -> None:
    fake.plan["/v2/status"] = (200, {"state": "pairing", "qr": kit.SECRET_QR,
                                     "qr_expires_at": "2026-12-12T05:48:40Z"}, "good")
    fake.plan["/v2/groups"] = (200, {"groups": [{"id": kit.GROUP, "title": "T", "size": 3}]},
                               "good")
    fake.plan["/v2/pair"] = (429, {"error": "full"}, "good")
    got = await wa_control.status()
    assert (got.status, got.body["qr"]) == (200, kit.SECRET_QR)
    assert kit.SECRET_QR not in repr(got)
    assert (await wa_control.groups()).body["groups"][0]["id"] == kit.GROUP
    assert (await wa_control.pair()).body == {"error": "full"}
    assert (await wa_control.cancel()).body == {"state": "none"}
    assert (await wa_control.logout()).body == {"state": "none"}
    assert [(p, o, b) for p, o, b in fake.seen] == [
        (p, fake.org, b"{}") for p in ("/v2/status", "/v2/groups", "/v2/pair", "/v2/cancel",
                                       "/v2/logout")]


async def test_item8_a_503_of_pair_is_try_again_and_a_cancel_keeps_a_paired_device(
        fake) -> None:
    """The service answers a signed 503 ``none`` when its store does not open,
    and a cancel gives the state of a paired device, which it keeps."""
    fake.plan["/v2/pair"] = (503, {"state": "none"}, "good")
    with pytest.raises(wa_control.ControlError) as caught:
        await wa_control.pair()
    assert caught.value.code == "try_again"
    fake.plan["/v2/pair"] = (409, {"error": "exists"}, "good")
    assert (await wa_control.pair()).body == {"error": "exists"}
    fake.plan["/v2/cancel"] = (200, {"state": "connected"}, "good")
    assert (await wa_control.cancel()).body == {"state": "connected"}
    # A 503 of another path is no answer of the wire.
    fake.plan["/v2/status"] = (503, {"state": "none"}, "good")
    with pytest.raises(wa_control.ControlError) as caught:
        await wa_control.status()
    assert caught.value.code == "bad_answer"


@pytest.mark.parametrize("how", ["bad_header", "no_header", "other_status", "plain"])
async def test_item8_an_answer_with_a_bad_header_is_refused(fake, how: str) -> None:
    fake.plan["/v2/status"] = (200, {"state": "connected"}, how)
    with pytest.raises(wa_control.ControlError) as caught:
        await wa_control.status()
    assert caught.value.code == "bad_answer"


@pytest.mark.parametrize("plan", [
    (200, {"state": "connected", "x": 1}, "good"),  # not the schema
    (500, {}, "good"),  # a status that the path does not give
    (409, {"error": "exists"}, "good"),  # 409 is not an answer of /v2/status
])
async def test_item8_an_answer_that_does_not_fit_is_refused(fake, plan: Any) -> None:
    fake.plan["/v2/status"] = plan
    with pytest.raises(wa_control.ControlError) as caught:
        await wa_control.status()
    assert caught.value.code == "bad_answer"


async def test_item8_a_refused_call_and_a_closed_client(fake, monkeypatch) -> None:
    from acb_common import db as shared_db
    from acb_common import get_settings

    s = get_settings()
    monkeypatch.setattr(s, "wa_group_trial_secret", "another-secret-another-secret-01",
                        raising=False)
    with pytest.raises(wa_control.ControlError) as caught:
        await wa_control.status()
    assert caught.value.code == "refused"
    monkeypatch.setattr(s, "wa_group_trial_secret", "", raising=False)
    with pytest.raises(wa_control.ControlError) as caught:
        await wa_control.status()
    assert caught.value.code == "closed"
    monkeypatch.setattr(s, "wa_group_trial_secret", kit.SECRET, raising=False)
    for url in ("http://10.0.0.5:8096", "https://127.0.0.1:8096", "http://u:p@127.0.0.1:1",
                "http://example.com:8096", ""):
        monkeypatch.setattr(s, "wa_group_trial_control", url, raising=False)
        with pytest.raises(wa_control.ControlError) as caught:
            await wa_control.status()
        assert caught.value.code == "not_loopback", url
    monkeypatch.setattr(s, "wa_group_trial_control", fake.url, raising=False)
    token = shared_db._TENANT.set(None)
    try:
        with pytest.raises(wa_control.ControlError) as caught:
            await wa_control.status()
        assert caught.value.code == "unbound"
    finally:
        shared_db._TENANT.reset(token)
    assert len(fake.seen) == 0


async def test_item8_no_answer_in_time_is_unavailable(fake, monkeypatch) -> None:
    from acb_common import get_settings

    fake.close()
    monkeypatch.setattr(get_settings(), "wa_group_trial_control", fake.url, raising=False)
    with pytest.raises(wa_control.ControlError) as caught:
        await wa_control.status()
    assert caught.value.code == "unavailable"


async def test_item7_the_control_client_logs_no_qr(fake, monkeypatch, caplog) -> None:
    fake.plan["/v2/status"] = (200, {"state": "pairing", "qr": kit.SECRET_QR,
                                     "name": kit.SECRET_NUMBER_NAME}, "good")
    with kit.captured(monkeypatch, caplog) as shown:
        await wa_control.status()
        text = shown()
    assert "team_chats.wa_control" in text and kit.leaks(text) == []


# ── R8: the world ───────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 - a fixture
    p = promoted
    w = SimpleNamespace(p=p, a=p.org_a, b=p.org_b, uid={},
                        dsn=p.app_url.render_as_string(hide_password=False))
    for key, org in (("admin", w.a), ("admin2", w.a), ("asha", w.a), ("bea", w.b)):
        w.uid[key] = kit.person(p, org, _email(key))
    yield w
    for org in (w.a, w.b):
        kit.admin(p, org, "DELETE FROM team_chat_wa_devices WHERE organization_id = CAST(:o AS uuid)")
        kit.admin(p, org, "DELETE FROM team_channels WHERE organization_id = CAST(:o AS uuid)")
        kit.admin(p, org, "DELETE FROM app_user WHERE email LIKE :t", t=f"%.{TAG}@%")


def _clear(w: Any) -> None:
    for org in (w.a, w.b):
        kit.admin(w.p, org, "DELETE FROM team_chat_wa_devices "
                            "WHERE organization_id = CAST(:o AS uuid)")
        kit.admin(w.p, org, "DELETE FROM team_channels WHERE organization_id = CAST(:o AS uuid)")


@pytest.fixture
def ns(world, monkeypatch):
    """Both orgs on both flags, and no device and no group."""
    world.redis = kit.open_door(monkeypatch, world.a, world.b)
    _clear(world)
    yield world
    _clear(world)


def _device_row(w: Any, org: str, device: str, state: str = "connected") -> None:
    kit.admin(w.p, org, "INSERT INTO team_chat_wa_devices (organization_id, state, device_jid) "
                        "VALUES (CAST(:o AS uuid), :s, :d)", s=state, d=device)


def _devices(w: Any, org: str) -> list[tuple[Any, ...]]:
    return [tuple(r) for r in kit.admin(
        w.p, org, "SELECT state, device_jid, display_name FROM team_chat_wa_devices "
                  "WHERE organization_id = CAST(:o AS uuid)")]


async def _link(w: Any, org: str, who: str, readers: tuple[str, ...],
                group: str = kit.GROUP) -> str:
    async with kit.bound(w.dsn, org) as db:
        linked = await wa_link.link_group(db, _email(who), group, "Pune sales",
                                          [_email(r) for r in readers], notice_confirmed=True)
    return linked.channel_id


async def _send(w: Any, org: str, body: Any, path: str = kit.INGEST) -> kit.Answer:
    return await kit.send(w.dsn, path, org, body)


def _messages(w: Any, org: str) -> int:
    return kit.count(w.p, org, "team_channel_messages")


# ── R8: items 2 to 4, the org of a message ─────────────────────────────────

@_DB_GATE
@pytest.mark.parametrize("flag", ["team_chats_connect_orgs", "team_chats_orgs"])
async def test_item2_an_org_off_one_flag_gets_a_signed_404(ns, monkeypatch, flag: str) -> None:
    from acb_common import get_settings

    _device_row(ns, ns.a, kit.DEVICE_A)
    await _link(ns, ns.a, "admin", ("asha",))
    monkeypatch.setattr(get_settings(), flag, ns.b, raising=False)
    got = await _send(ns, ns.a, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("X1")))
    assert (got.status, got.signed, got.body) == (404, True, {})
    assert _messages(ns, ns.a) == 0


@_DB_GATE
async def test_item3_the_header_of_a_and_the_device_of_b_store_nothing(ns) -> None:
    _device_row(ns, ns.a, kit.DEVICE_A)
    _device_row(ns, ns.b, kit.DEVICE_B)
    await _link(ns, ns.a, "admin", ("asha",))
    await _link(ns, ns.b, "bea", ("bea",))
    got = await _send(ns, ns.a, kit.batch(kit.DEVICE_B, kit.GROUP, kit.message("X2")))
    assert (got.status, got.signed, got.body) == (200, True, {"stored": []})
    gap = await _send(ns, ns.a, kit.gap(kit.DEVICE_B))
    assert gap.body == {"stored": []}
    for org in (ns.a, ns.b):
        assert _messages(ns, org) == 0
        assert kit.count(ns.p, org, "team_channel_gaps") == 0


@_DB_GATE
async def test_item4_a_group_of_a_sent_under_b_stores_nothing(ns) -> None:
    _device_row(ns, ns.a, kit.DEVICE_A)
    _device_row(ns, ns.b, kit.DEVICE_B)
    await _link(ns, ns.a, "admin", ("asha",))
    got = await _send(ns, ns.b, kit.batch(kit.DEVICE_B, kit.GROUP, kit.message("X3")))
    assert (got.status, got.body) == (200, {"stored": []})
    # And the device of A under the header of B.
    got = await _send(ns, ns.b, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("X4")))
    assert (got.status, got.body) == (200, {"stored": []})
    for org in (ns.a, ns.b):
        assert _messages(ns, org) == 0
    ok = await _send(ns, ns.a, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("X5")))
    assert ok.body == {"stored": ["X5"]}
    assert (_messages(ns, ns.a), _messages(ns, ns.b)) == (1, 0)


# ── R8: item 5, the events ──────────────────────────────────────────────────

@_DB_GATE
async def test_item5_paired_sets_the_jid_of_a_row_in_pairing_only(ns) -> None:
    async with kit.bound(ns.dsn, ns.a) as db:
        assert await wa_link.start_pairing(db, _email("admin")) == "pairing"
    got = await _send(ns, ns.a, kit.event(kit.DEVICE_A, "paired"), kit.EVENT)
    assert (got.status, got.signed, got.body) == (200, True, {"stored": []})
    assert _devices(ns, ns.a) == [("pairing", kit.DEVICE_A, "")]
    await _send(ns, ns.a, kit.event(kit.DEVICE_A, "connected", "Example Co"), kit.EVENT)
    assert _devices(ns, ns.a) == [("connected", kit.DEVICE_A, "Example Co")]
    # A second paired of another JID on a connected row changes nothing.
    await _send(ns, ns.a, kit.event("15550000009:1@s.whatsapp.net", "paired"), kit.EVENT)
    assert _devices(ns, ns.a) == [("connected", kit.DEVICE_A, "Example Co")]
    assert _devices(ns, ns.b) == []


@_DB_GATE
async def test_item5_connected_makes_the_row_of_an_org_with_none(ns) -> None:
    got = await _send(ns, ns.a, kit.event(kit.DEVICE_A, "connected", "Example Co"), kit.EVENT)
    assert got.status == 200
    assert _devices(ns, ns.a) == [("connected", kit.DEVICE_A, "Example Co")]
    assert _devices(ns, ns.b) == []
    # A message of that device now comes in.
    await _link(ns, ns.a, "admin", ("asha",))
    ok = await _send(ns, ns.a, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("C1")))
    assert ok.body == {"stored": ["C1"]}


@_DB_GATE
async def test_item5_paired_with_no_row_in_pairing_is_a_signed_200_and_stores_nothing(
        ns) -> None:
    got = await _send(ns, ns.a, kit.event(kit.DEVICE_A, "paired"), kit.EVENT)
    assert (got.status, got.signed, got.body) == (200, True, {"stored": []})
    assert _devices(ns, ns.a) == []
    _device_row(ns, ns.b, kit.DEVICE_B, state="logged_out")
    got = await _send(ns, ns.b, kit.event("15550000009:1@s.whatsapp.net", "paired"), kit.EVENT)
    assert (got.status, got.body) == (200, {"stored": []})
    assert _devices(ns, ns.b) == [("logged_out", kit.DEVICE_B, "")]


@_DB_GATE
async def test_item5_the_adopted_device_makes_its_row_and_its_messages_come_in(ns) -> None:
    """The device that the owner paired before D272 arrives after ``adopt``
    with ``connected`` only (§7.12.5 item 9)."""
    await _link(ns, ns.a, "admin", ("asha",))
    got = await _send(ns, ns.a, kit.event(kit.DEVICE_A, "connected", "Example Co"), kit.EVENT)
    assert (got.status, got.body) == (200, {"stored": []})
    assert _devices(ns, ns.a) == [("connected", kit.DEVICE_A, "Example Co")]
    ok = await _send(ns, ns.a, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("AD1")))
    assert ok.body == {"stored": ["AD1"]}


@_DB_GATE
@pytest.mark.parametrize("state, jid", [("pairing", None), ("logged_out", kit.DEVICE_B),
                                        ("disconnected", None)])
async def test_item5_connected_fixes_a_row_with_no_live_device(
        ns, state: str, jid: str | None) -> None:
    kit.admin(ns.p, ns.a, "INSERT INTO team_chat_wa_devices (organization_id, state, "
                          "device_jid) VALUES (CAST(:o AS uuid), :s, :d)", s=state, d=jid)
    await _send(ns, ns.a, kit.event(kit.DEVICE_A, "connected", "Example Co"), kit.EVENT)
    assert _devices(ns, ns.a) == [("connected", kit.DEVICE_A, "Example Co")]


@_DB_GATE
async def test_item5_connected_of_another_jid_leaves_a_connected_row(ns) -> None:
    _device_row(ns, ns.a, kit.DEVICE_A)
    await _send(ns, ns.a, kit.event(kit.DEVICE_B, "connected", "Other"), kit.EVENT)
    assert _devices(ns, ns.a) == [("connected", kit.DEVICE_A, "")]


@_DB_GATE
@pytest.mark.parametrize("state", ["logged_out", "banned", "disconnected"])
async def test_item5_a_state_event_sets_its_state_at_once(ns, state: str) -> None:
    _device_row(ns, ns.a, kit.DEVICE_A)
    _device_row(ns, ns.b, kit.DEVICE_B)
    await _send(ns, ns.a, kit.event(kit.DEVICE_A, state), kit.EVENT)
    assert _devices(ns, ns.a)[0][0] == state
    assert _devices(ns, ns.b)[0][0] == "connected"
    # The JID of another device of the org changes nothing.
    await _send(ns, ns.b, kit.event(kit.DEVICE_A, state), kit.EVENT)
    assert _devices(ns, ns.b)[0][0] == "connected"


@_DB_GATE
async def test_item5_an_event_of_an_org_off_the_flag_changes_nothing(ns, monkeypatch) -> None:
    from acb_common import get_settings

    _device_row(ns, ns.a, kit.DEVICE_A)
    monkeypatch.setattr(get_settings(), "team_chats_connect_orgs", ns.b, raising=False)
    got = await _send(ns, ns.a, kit.event(kit.DEVICE_A, "banned"), kit.EVENT)
    assert (got.status, got.body) == (404, {})
    none = await _send(ns, ns.a, kit.event(kit.DEVICE_B, "connected", "X"), kit.EVENT)
    assert none.status == 404
    assert _devices(ns, ns.a) == [("connected", kit.DEVICE_A, "")]


@_DB_GATE
async def test_a_second_admin_gets_pairing_by_other(ns) -> None:
    async with kit.bound(ns.dsn, ns.a) as db:
        assert await wa_link.start_pairing(db, _email("admin")) == "pairing"
    async with kit.bound(ns.dsn, ns.a) as db:
        with pytest.raises(wa_link.WaLinkError) as caught:
            await wa_link.start_pairing(db, _email("admin2"))
        assert caught.value.code == "pairing_by_other"
        assert _email("admin") not in str(caught.value)
        assert await wa_link.start_pairing(db, _email("admin")) == "pairing"
        mine = await wa_link.status(db, _email("admin"))
        other = await wa_link.status(db, _email("admin2"))
    assert (mine.state, mine.mine, mine.pairing_by_other) == ("pairing", True, False)
    assert (other.mine, other.pairing_by_other) == (False, True)
    _device_row(ns, ns.b, kit.DEVICE_B)
    async with kit.bound(ns.dsn, ns.b) as db:
        with pytest.raises(wa_link.WaLinkError) as caught:
            await wa_link.start_pairing(db, _email("bea"))
        assert caught.value.code == "exists"
        assert await wa_link.set_disconnected(db)
        assert await wa_link.start_pairing(db, _email("bea")) == "pairing"
    assert _devices(ns, ns.b) == [("pairing", None, "")]


@_DB_GATE
async def test_a_disconnect_lets_no_message_of_the_old_device_in(ns) -> None:
    _device_row(ns, ns.a, kit.DEVICE_A)
    await _link(ns, ns.a, "admin", ("asha",))
    async with kit.bound(ns.dsn, ns.a) as db:
        assert await wa_link.set_disconnected(db)
    got = await _send(ns, ns.a, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("Q1")))
    assert got.body == {"stored": []}
    assert _messages(ns, ns.a) == 0


# ── R8: item 6, an offline gap ──────────────────────────────────────────────

@_DB_GATE
async def test_item6_an_offline_gap_fans_out_in_its_org_only(ns) -> None:
    _device_row(ns, ns.a, kit.DEVICE_A)
    _device_row(ns, ns.b, kit.DEVICE_B)
    one = await _link(ns, ns.a, "admin", ("asha",))
    two = await _link(ns, ns.a, "admin", ("asha",), group=kit.GROUP_2)
    await _link(ns, ns.b, "bea", ("bea",))
    got = await _send(ns, ns.a, kit.gap(kit.DEVICE_A))
    assert (got.status, got.body) == (200, {"stored": []})
    rows = kit.admin(ns.p, ns.a, "SELECT channel_id::text FROM team_channel_gaps "
                                 "WHERE organization_id = CAST(:o AS uuid)")
    assert sorted(r[0] for r in rows) == sorted([one, two])
    assert kit.count(ns.p, ns.b, "team_channel_gaps") == 0


# ── R8: item 7, a body that does not open ───────────────────────────────────

@_DB_GATE
async def test_item7_a_body_that_does_not_open_gets_a_401_and_no_log_holds_a_value(
        ns, monkeypatch, caplog) -> None:
    _device_row(ns, ns.a, kit.DEVICE_A)
    await _link(ns, ns.a, "admin", ("asha",))
    t = int(time.time())
    with kit.captured(monkeypatch, caplog) as shown:
        bad = b'{"v":2,"n":"AAAAAAAAAAAAAAAA","c":"' + b"QUJD" * 8 + b'"}'
        sig = kit.mac(f"{t}.{kit.INGEST}.{ns.a}".encode() + b"." + bad)
        got = await kit.send(ns.dsn, kit.INGEST, ns.a, b"", at=t, envelope=bad, signature=sig)
        await _send(ns, ns.a, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message(
            "V1", body=kit.SECRET_TEXT, name=kit.SECRET_NAME, phone=kit.SECRET_PHONE)))
        await _send(ns, ns.a, kit.event(kit.DEVICE_A, "connected", kit.SECRET_NUMBER_NAME),
                    kit.EVENT)
        text = shown()
    assert (got.status, got.has_header) == (401, False)
    assert "bad_envelope" in text and kit.leaks(text) == []


# ── R8: item 9, the flood cap ───────────────────────────────────────────────

@_DB_GATE
async def test_item9_the_1201st_message_of_an_org_in_a_minute_gets_a_503(
        ns, monkeypatch) -> None:
    # One fixed moment, so each request falls in one minute of the counter.
    start = float(int(time.time()))
    monkeypatch.setattr(wa_door, "_now", lambda: start)
    _device_row(ns, ns.a, kit.DEVICE_A)
    _device_row(ns, ns.b, kit.DEVICE_B)
    await _link(ns, ns.a, "admin", ("asha",))
    await _link(ns, ns.b, "bea", ("bea",))

    def hundred(n: int) -> list[dict[str, Any]]:
        return [kit.message(f"F{n}-{i}") for i in range(100)]

    # A busy group that no admin linked counts nothing.
    for n in range(13):
        got = await _send(ns, ns.a, kit.batch(kit.DEVICE_A, kit.GROUP_2, *hundred(100 + n)))
        assert (got.status, got.body) == (200, {"stored": []}), n
    for n in range(12):
        got = await _send(ns, ns.a, kit.batch(kit.DEVICE_A, kit.GROUP, *hundred(n)))
        assert got.status == 200, n
    over = await _send(ns, ns.a, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("F-1201")))
    assert (over.status, over.signed, over.body) == (503, True, {})
    other = await _send(ns, ns.b, kit.batch(kit.DEVICE_B, kit.GROUP, kit.message("B-1")))
    assert other.body == {"stored": ["B-1"]}
    assert _messages(ns, ns.a) == 1200


@_DB_GATE
async def test_an_event_that_the_database_refuses_is_a_row_fault(ns, monkeypatch) -> None:
    """A ``connected`` for an org with no organization row fails the foreign
    key (SQLSTATE 23503). A fault of one row never holds the line."""
    from acb_common import get_settings

    ghost = str(uuid.uuid4())
    monkeypatch.setattr(get_settings(), "team_chats_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "team_chats_connect_orgs", "*", raising=False)
    got = await _send(ns, ghost, kit.event(kit.DEVICE_A, "connected", "X"), kit.EVENT)
    assert (got.status, got.signed, got.body) == (200, True, {"stored": []})


@_DB_GATE
async def test_item9_a_store_that_does_not_answer_takes_the_message(ns) -> None:
    _device_row(ns, ns.a, kit.DEVICE_A)
    await _link(ns, ns.a, "admin", ("asha",))
    ns.redis.down = True
    got = await _send(ns, ns.a, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("RD1")))
    assert got.body == {"stored": ["RD1"]}


# ── R8: items 10 and 11, the channel of a group ─────────────────────────────

@_DB_GATE
async def test_item10_two_orgs_link_the_same_group_and_each_gets_a_channel(ns) -> None:
    one = await _link(ns, ns.a, "admin", ("asha",))
    two = await _link(ns, ns.b, "bea", ("bea",))
    assert one != two
    a = kit.admin(ns.p, ns.a, "SELECT provider_id FROM team_channels WHERE id = CAST(:c AS uuid)",
                  c=one)[0][0]
    b = kit.admin(ns.p, ns.b, "SELECT provider_id FROM team_channels WHERE id = CAST(:c AS uuid)",
                  c=two)[0][0]
    assert (a, b) == (f"wal:{ns.a}:{kit.GROUP}", f"wal:{ns.b}:{kit.GROUP}")


@_DB_GATE
async def test_item11_a_link_again_after_an_unlink_uses_the_same_channel(ns) -> None:
    _device_row(ns, ns.a, kit.DEVICE_A)
    first = await _link(ns, ns.a, "admin", ("asha",))
    await _send(ns, ns.a, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("K1")))
    async with kit.bound(ns.dsn, ns.a) as db:
        assert await wa_link.unlink_group(db, kit.GROUP)
        assert not await wa_link.unlink_group(db, kit.GROUP)
    again = await _link(ns, ns.a, "admin", ("admin",))
    assert again == first
    assert _messages(ns, ns.a) == 1
    assert kit.count(ns.p, ns.a, "team_chat_wa_links") == 2
    assert kit.count(ns.p, ns.a, "team_channel_readers") == 2


@_DB_GATE
async def test_item11_bind_provider_joins_the_history_of_a_file(ns) -> None:
    _device_row(ns, ns.a, kit.DEVICE_A)
    async with kit.bound(ns.dsn, ns.a) as db:
        made = await store.create_channel(db, title="From a file", created_by=_email("admin"),
                                          readers=[_email("asha")])
        await ingest.ingest_messages(db, made.id, "export", [ingest.SourceMessage(
            source_key="file-1", sent_at=ingest.datetime.now(ingest.UTC), kind="text",
            body="old")])
    async with kit.bound(ns.dsn, ns.a) as db:
        linked = await wa_link.link_group(db, _email("admin"), kit.GROUP, "ignored",
                                          [_email("admin")], notice_confirmed=True,
                                          join_channel_id=made.id)
    assert (linked.channel_id, linked.joined, linked.created) == (made.id, True, False)
    assert kit.admin(ns.p, ns.a, "SELECT provider_id, title FROM team_channels "
                                 "WHERE id = CAST(:c AS uuid)", c=made.id)[0] == (
        f"wal:{ns.a}:{kit.GROUP}", "From a file")
    await _send(ns, ns.a, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("J1")))
    keys = kit.admin(ns.p, ns.a, "SELECT source, source_key FROM team_channel_messages "
                                 "WHERE channel_id = CAST(:c AS uuid) ORDER BY seq", c=made.id)
    assert [tuple(k) for k in keys] == [("export", "file-1"), ("trial", "J1")]
    # A channel of the live id refuses a second bind.
    async with kit.bound(ns.dsn, ns.a) as db:
        other = await store.create_channel(db, title="Another file", created_by=_email("admin"),
                                           readers=[_email("asha")])
        with pytest.raises(store.TeamChannelError) as caught:
            await store.bind_provider(db, other.id, jid=kit.GROUP, readers=[_email("asha")],
                                      changed_by=_email("admin"))
        assert caught.value.code == "linked_elsewhere"


# ── R8: item 13, the remove and the purge ───────────────────────────────────

@_DB_GATE
async def test_item13_a_remove_of_the_group_takes_its_links_and_gaps(ns) -> None:
    _device_row(ns, ns.a, kit.DEVICE_A)
    cid = await _link(ns, ns.a, "admin", ("asha",))
    await _send(ns, ns.a, kit.gap(kit.DEVICE_A))
    async with kit.bound(ns.dsn, ns.a) as db:
        gone = await store.archive_channel(db, cid)
    assert (gone.links, gone.gaps) == (1, 1)
    assert kit.count(ns.p, ns.a, "team_chat_wa_links") == 0
    assert kit.count(ns.p, ns.a, "team_channel_gaps") == 0
    again = await _link(ns, ns.a, "admin", ("asha",))
    assert again != cid


@_DB_GATE
async def test_item13_the_purge_clears_started_by_and_linked_by(ns) -> None:
    async with kit.bound(ns.dsn, ns.a) as db:
        await wa_link.start_pairing(db, _email("admin"))
    await _link(ns, ns.a, "admin", ("asha",))
    async with kit.bound(ns.dsn, ns.b) as db:
        await wa_link.start_pairing(db, _email("bea"))
    async with kit.bound(ns.dsn, ns.a) as db:
        assert await wa_link.forget_member(db, ns.uid["admin"]) == 2
        # The member of another org is no row of this one.
        assert await wa_link.forget_member(db, ns.uid["bea"]) == 0
    assert kit.admin(ns.p, ns.a, "SELECT started_by FROM team_chat_wa_devices "
                                 "WHERE organization_id = CAST(:o AS uuid)") == [(None,)]
    assert kit.admin(ns.p, ns.a, "SELECT linked_by FROM team_chat_wa_links "
                                 "WHERE organization_id = CAST(:o AS uuid)") == [(None,)]
    assert kit.admin(ns.p, ns.b, "SELECT started_by::text FROM team_chat_wa_devices "
                                 "WHERE organization_id = CAST(:o AS uuid)") == [(ns.uid["bea"],)]
