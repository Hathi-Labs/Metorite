"""LNK-3a — the link door of a local connector, with no database.

Spec: ``project-docs/specs/integrations_console.md`` §3.8.5 (decisions D1 to
D12 of the LNK-3 audit), §3.8.6, §3.8.7 rules b and i, and §3.8.14. The R8
half is ``test_connector_link_r8.py``.

A small fake of the redis-py commands sits under the REAL tenant wrapper,
so each key still needs a bound org. The credential store is a dict.

What this file pins:

- the keys: each one is ``cc:<org>:lnk:...``, built by the wrapper;
- the frame: a poll answer holds 32 items or fewer, each with exactly
  ``id``, ``method``, ``headers``, ``body`` and ``deadline_s`` (30 or less),
  and only the allowed headers. An item past its deadline never leaves;
- the timers: an empty poll holds for the hold time, and a waiting item
  ends the hold at once;
- the reply: 200 once, then 404. A late reply, a reply for another
  connection and an unknown id get 404. A body over 1 MiB gets 413;
- the answers: only a refused credential gets 401 ``{"error": "revoked"}``.
  A missing bearer gets 401 ``invalid_token``, an org off the flag gets 403,
  an outage gets 503, and an empty flag gets 404;
- the revoke check: a credential that ends during a hold gets 401, and the
  waiting item stays in the queue;
- the health key, the change of state, and the idle clock once an hour;
- no answer holds the org id or a company name, and no log line holds a
  credential, a body or a header value.

Run::

    uv run pytest tests/unit/test_connector_link_door.py -v
"""
from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
import structlog
from acb_auth import connector_link as link
from acb_auth import connector_pairing as pairing
from acb_common import get_settings, tenant_redis
from acb_common.tenant_redis import TenantRedis

REPO = Path(__file__).resolve().parents[2]
ORG = str(uuid.uuid4())
OTHER_ORG = str(uuid.uuid4())
CONN = str(uuid.uuid4())
OTHER_CONN = str(uuid.uuid4())
CRED_ID = str(uuid.uuid4())
CRED = "mlc_" + "A" * 43
OTHER_CRED = "mlc_" + "B" * 43
COMPANY = "Acme Traders Private Limited"
POLL = {"tally": "up", "version": "0.1.0", "copy_at": None}
BODY = '{"jsonrpc":"2.0","id":1,"method":"tools/list","secret-body-text":true}'


# ── The fakes ───────────────────────────────────────────────────────────────


class FakeRedis:
    """The redis-py commands of the link, on dicts. One asyncio loop runs
    each command whole, as Redis runs each command whole."""

    def __init__(self) -> None:
        self.strings: dict[str, str] = {}
        self.expiry: dict[str, float] = {}
        self.streams: dict[str, list[tuple[str, dict[str, str]]]] = {}
        self.hashes: dict[str, dict[str, str]] = {}
        self.ttl_s: dict[str, int] = {}
        self._seq = 0
        self.fail = False

    def _check(self) -> None:
        if self.fail:
            raise ConnectionError("redis down")

    def _live(self, key: str) -> bool:
        at = self.expiry.get(key)
        if at is not None and at <= time.time():
            self.strings.pop(key, None)
            self.expiry.pop(key, None)
            return False
        return key in self.strings

    async def set(self, key: str, value: Any, nx: bool = False, ex: int | None = None) -> Any:
        self._check()
        if nx and self._live(key):
            return None
        self.strings[key] = str(value)
        if ex is not None:
            self.expiry[key] = time.time() + ex
            self.ttl_s[key] = int(ex)
        return True

    async def get(self, key: str) -> Any:
        self._check()
        return self.strings.get(key) if self._live(key) else None

    async def getdel(self, key: str) -> Any:
        self._check()
        if not self._live(key):
            return None
        self.expiry.pop(key, None)
        return self.strings.pop(key)

    async def xadd(self, key: str, fields: dict[str, Any], maxlen: int | None = None,
                   approximate: bool = True) -> str:
        self._check()
        self._seq += 1
        entry = f"{int(time.time() * 1000)}-{self._seq}"
        rows = self.streams.setdefault(key, [])
        rows.append((entry, {k: str(v) for k, v in fields.items()}))
        if maxlen is not None and len(rows) > maxlen:
            del rows[: len(rows) - maxlen]
        return entry

    async def xrange(self, key: str, start: str = "-", end: str = "+",
                     count: int | None = None) -> list[Any]:
        self._check()
        rows = list(self.streams.get(key, []))
        return rows[:count] if count else rows

    async def xdel(self, key: str, *ids: str) -> int:
        self._check()
        rows = self.streams.get(key, [])
        before = len(rows)
        self.streams[key] = [r for r in rows if r[0] not in ids]
        return before - len(self.streams[key])

    async def expire(self, key: str, seconds: int) -> bool:
        self._check()
        self.ttl_s[key] = int(seconds)
        return True

    async def hget(self, key: str, name: str) -> Any:
        self._check()
        return self.hashes.get(key, {}).get(name)

    async def hgetall(self, key: str) -> dict[str, str]:
        self._check()
        return dict(self.hashes.get(key, {}))

    async def hset(self, key: str, mapping: dict[str, Any] | None = None) -> int:
        self._check()
        self.hashes.setdefault(key, {}).update({k: str(v) for k, v in (mapping or {}).items()})
        return len(mapping or {})


class Store:
    """The credential store: ``lookup_link_credential``, the touch and the
    revoke, on a dict."""

    def __init__(self) -> None:
        self.creds: dict[str, pairing.LinkCredential] = {
            CRED: pairing.LinkCredential(credential_id=CRED_ID, organization_id=ORG,
                                         connection_id=CONN, name="tally", status="connected"),
            OTHER_CRED: pairing.LinkCredential(credential_id=str(uuid.uuid4()),
                                               organization_id=ORG, connection_id=OTHER_CONN,
                                               name="tally-pune", status="connected"),
        }
        self.lookups = 0
        self.touched: list[str] = []
        self.revoked: list[tuple[str, str]] = []
        self.fail = False

    async def lookup(self, raw: object) -> pairing.LinkCredential | None:
        self.lookups += 1
        if self.fail:
            raise ConnectionRefusedError("database down")
        return self.creds.get(str(raw))

    async def touch(self, credential_id: str, *, every_s: int = 3600) -> bool:
        self.touched.append(credential_id)
        return True

    async def revoke(self, raw: object, *, reason: str) -> bool:
        self.revoked.append((str(raw), reason))
        return self.creds.pop(str(raw), None) is not None


@pytest.fixture
def redis(monkeypatch) -> FakeRedis:
    fake = FakeRedis()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(fake))
    return fake


@pytest.fixture
def store(monkeypatch) -> Store:
    s = Store()
    monkeypatch.setattr(pairing, "lookup_link_credential", s.lookup)
    monkeypatch.setattr(pairing, "touch_link_credential", s.touch)
    monkeypatch.setattr(pairing, "revoke_link_credential", s.revoke)
    return s


@pytest.fixture
def door(monkeypatch, redis, store) -> None:
    """The edge on, the flag on for ORG, and a short hold."""
    settings = get_settings()
    monkeypatch.setattr(settings, "agent_access_enabled", True, raising=False)
    monkeypatch.setattr(settings, "link_connector_orgs", ORG, raising=False)
    monkeypatch.setattr(link, "HOLD_S", 0.4)
    monkeypatch.setattr(link, "READ_STEP_S", 0.05)


async def _call(path: str, body: Any = None, *, cred: str | None = CRED,
                content: bytes | None = None, headers: dict[str, str] | None = None,
                query: str = "") -> httpx.Response:
    from agent_edge.app import create_app

    sent = {"content-type": "application/json"}
    if cred is not None:
        sent["authorization"] = f"Bearer {cred}"
    sent.update(headers or {})
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()),
                                 base_url="http://edge.test") as client:
        if content is None:
            content = json.dumps(body if body is not None else {}).encode()
        return await client.post(path + query, content=content, headers=sent)


async def _enqueue(conn: str = CONN, org: str = ORG, **over: Any) -> str:
    args: dict[str, Any] = {
        "method": "POST",
        "headers": {"Content-Type": "application/json", "Accept": "application/json",
                    "Mcp-Session-Id": "sess-secret-123",
                    "Authorization": "Bearer never-forwarded", "X-Other": "dropped"},
        "body": BODY,
    }
    args.update(over)
    return await link.enqueue(org, conn, **args)


def _queue_ids(redis: FakeRedis, conn: str = CONN, org: str = ORG) -> list[str]:
    rows = redis.streams.get(f"cc:{org}:lnk:q:{conn}", [])
    return [json.loads(r[1]["item"])["id"] for r in rows]


# ── The keys and the frame ──────────────────────────────────────────────────


def test_each_key_is_a_tenant_key_of_the_lnk_namespace() -> None:
    with tenant_redis.organization_scope(ORG):
        assert link.queue_key(CONN).value == f"cc:{ORG}:lnk:q:{CONN}"
        assert link.pending_key(CONN, "r" * 32).value == f"cc:{ORG}:lnk:p:{CONN}:{'r' * 32}"
        assert link.reply_key(CONN, "r" * 32).value == f"cc:{ORG}:lnk:r:{CONN}:{'r' * 32}"
        assert link.health_key(CONN).value == f"cc:{ORG}:lnk:h:{CONN}"
        assert link.used_key(CRED_ID).value == f"cc:{ORG}:lnk:u:{CRED_ID}"
    with pytest.raises(tenant_redis.TenantNotBound):
        link.queue_key(CONN)


def test_the_link_module_writes_no_key_root_and_no_redis_client() -> None:
    source = (REPO / "packages/acb_auth/acb_auth/connector_link.py").read_text(encoding="utf-8")
    assert '"cc:' not in source and "'cc:" not in source
    assert "import redis" not in source and "from redis" not in source


def test_the_timers_and_the_caps_are_the_audit_numbers() -> None:
    assert link.DEADLINE_S == 30 and link.PENDING_TTL_S == 30
    assert link.READ_COUNT == 32 and link.QUEUE_MAXLEN == 64 and link.QUEUE_TTL_S == 60
    assert link.HEALTH_TTL_S == 7 * 24 * 3600 and link.USED_EVERY_S == 3600
    assert link.MAX_BODY_BYTES == 1024 * 1024
    assert {"content-type", "accept", "mcp-session-id",
            "mcp-protocol-version", "last-event-id"} == set(link.LINK_HEADERS)
    assert {"POST"} == set(link.LINK_METHODS)


def test_the_timers_hold_25_seconds_and_read_every_250_ms() -> None:
    assert link.HOLD_S == 25.0 and link.READ_STEP_S == 0.25


def test_the_program_reads_the_same_numbers() -> None:
    import sys

    sys.path.insert(0, str(REPO / "apps" / "connectors" / "tally_bridge"))
    pytest.importorskip("starlette")
    from tally_bridge.transport.link import dispatch, protocol

    assert protocol.MAX_DEADLINE_S == link.DEADLINE_S
    assert protocol.MAX_REQUESTS_PER_POLL == link.READ_COUNT
    assert dispatch.REQUEST_HEADERS == link.LINK_HEADERS
    assert set(dispatch.REPLY_HEADERS) <= link.LINK_HEADERS
    assert dispatch.MAX_BODY_BYTES <= link.MAX_BODY_BYTES
    assert dispatch.METHODS == link.LINK_METHODS


@pytest.mark.parametrize("raw", [
    {"Content-Type": "a\r\nX-Evil: 1"}, {"accept": "x" * 1025}, {"accept": 5},
    {"accept": "café"}, {"authorization": "Bearer x"}, {"x-real-ip": "1.2.3.4"}, "nope", None,
])
def test_a_header_off_the_list_or_with_a_bad_value_drops(raw: Any) -> None:
    assert link.clean_headers(raw) == {}


def test_the_allowed_headers_pass_with_lower_case_names() -> None:
    assert link.clean_headers({"Content-Type": "application/json", "MCP-Session-Id": "abc",
                               "Accept": "text/event-stream"}) == {
        "content-type": "application/json", "mcp-session-id": "abc",
        "accept": "text/event-stream"}


async def test_the_producer_refuses_another_method_a_large_body_and_a_long_deadline(redis):
    with pytest.raises(ValueError):
        await _enqueue(method="GET")
    with pytest.raises(link.BodyTooLarge):
        await _enqueue(body="x" * (link.MAX_BODY_BYTES + 1))
    with pytest.raises(ValueError):
        await _enqueue(deadline_s=31)
    assert redis.streams == {}


async def test_the_producer_sets_the_marker_and_the_stream_lives_60_seconds(redis):
    rid = await _enqueue()
    marker = f"cc:{ORG}:lnk:p:{CONN}:{rid}"
    assert marker in redis.strings and redis.ttl_s[marker] == 30
    assert redis.ttl_s[f"cc:{ORG}:lnk:q:{CONN}"] == 60
    assert link.well_formed_id(rid)


# ── The answers of the door ─────────────────────────────────────────────────


@pytest.mark.parametrize("path", ["/connectors/link/poll", "/connectors/link/reply",
                                  "/connectors/link/revoke"])
async def test_an_empty_flag_answers_404_and_reads_nothing(monkeypatch, door, store, path):
    monkeypatch.setattr(get_settings(), "link_connector_orgs", "", raising=False)
    res = await _call(path, POLL)
    assert res.status_code == 404
    assert store.lookups == 0


@pytest.mark.parametrize("path", ["/connectors/link/poll", "/connectors/link/reply",
                                  "/connectors/link/revoke"])
@pytest.mark.parametrize("cred", [None, "mlc_short", "not-a-credential"])
async def test_a_missing_or_bad_bearer_is_401_but_never_revoked(door, store, path, cred):
    res = await _call(path, POLL, cred=cred)
    assert res.status_code == 401
    assert res.json() == {"error": "invalid_token"}
    assert store.lookups == 0


async def test_two_authorization_headers_are_refused(door, store):
    from agent_edge.app import create_app

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()),
                                 base_url="http://edge.test") as client:
        res = await client.post("/connectors/link/poll", content=json.dumps(POLL).encode(),
                                headers=[("content-type", "application/json"),
                                         ("authorization", f"Bearer {CRED}"),
                                         ("authorization", f"Bearer {OTHER_CRED}")])
    assert res.status_code == 401 and res.json() == {"error": "invalid_token"}


@pytest.mark.parametrize("path", ["/connectors/link/poll", "/connectors/link/reply"])
async def test_an_unknown_credential_is_401_revoked(door, path):
    res = await _call(path, POLL, cred="mlc_" + "Z" * 43)
    assert res.status_code == 401
    assert res.json() == {"error": "revoked"}
    assert res.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("path", ["/connectors/link/poll", "/connectors/link/reply"])
async def test_an_outage_of_the_lookup_is_503_never_401(door, store, path):
    store.fail = True
    res = await _call(path, POLL)
    assert res.status_code == 503
    assert res.json() == {"error": "temporarily_unavailable"}
    assert res.headers["retry-after"] == "2"


@pytest.mark.parametrize("path", ["/connectors/link/poll", "/connectors/link/reply"])
async def test_an_org_off_the_flag_is_403_never_401(monkeypatch, door, path):
    monkeypatch.setattr(get_settings(), "link_connector_orgs", OTHER_ORG, raising=False)
    res = await _call(path, POLL)
    assert res.status_code == 403
    assert res.json() == {"error": "not_allowed"}


@pytest.mark.parametrize(("change", "status"), [
    ({"query": "?x=1"}, 400),
    ({"headers": {"content-type": "text/plain"}}, 400),
    ({"content": b"not json"}, 400),
    ({"content": b"[1, 2]"}, 400),
    ({"content": b'{"tally": "' + b"x" * 5000 + b'"}'}, 413),
    ({"body": {**POLL, "tally": "maybe"}}, 400),
    ({"body": {**POLL, "version": "bad version!"}}, 400),
    ({"body": {**POLL, "copy_at": "yesterday"}}, 400),
    ({"body": {**POLL, "copy_at": 5}}, 400),
])
async def test_a_bad_poll_is_refused_before_the_hold(door, redis, change, status):
    body = change.pop("body", POLL)
    res = await _call("/connectors/link/poll", body, **change)
    assert res.status_code == status
    assert redis.hashes == {}


async def test_a_poll_with_no_copy_at_key_is_good(door, redis):
    res = await _call("/connectors/link/poll", {"tally": "down", "version": "1.2.3"})
    assert res.status_code == 200 and res.json() == {"requests": []}


# ── The hold and the frame of an answer ─────────────────────────────────────


async def test_an_empty_poll_holds_for_the_hold_time_and_answers_no_request(door):
    started = time.monotonic()
    res = await _call("/connectors/link/poll", POLL)
    took = time.monotonic() - started
    assert res.status_code == 200 and res.json() == {"requests": []}
    assert took >= link.HOLD_S
    assert res.headers["cache-control"] == "no-store"


async def test_a_waiting_request_ends_the_hold_in_the_shape_of_section_3_8_14(
        monkeypatch, door, redis):
    monkeypatch.setattr(link, "HOLD_S", 5.0)
    rid = await _enqueue()
    started = time.monotonic()
    res = await _call("/connectors/link/poll", POLL)
    assert time.monotonic() - started < 2.0
    assert res.status_code == 200
    [item] = res.json()["requests"]
    assert set(item) == {"id", "method", "headers", "body", "deadline_s"}
    assert item["id"] == rid and item["method"] == "POST" and item["body"] == BODY
    assert item["headers"] == {"content-type": "application/json",
                               "accept": "application/json",
                               "mcp-session-id": "sess-secret-123"}
    assert 0 < item["deadline_s"] <= 30
    assert _queue_ids(redis) == []


async def test_a_request_that_arrives_during_the_hold_is_handed_out(monkeypatch, door):
    monkeypatch.setattr(link, "HOLD_S", 3.0)

    async def _later() -> str:
        await asyncio.sleep(0.3)
        return await _enqueue()

    res, rid = await asyncio.gather(_call("/connectors/link/poll", POLL), _later())
    assert [i["id"] for i in res.json()["requests"]] == [rid]


async def test_one_poll_hands_out_32_requests_at_most(door, redis):
    ids = [await _enqueue() for _ in range(40)]
    first = (await _call("/connectors/link/poll", POLL)).json()["requests"]
    second = (await _call("/connectors/link/poll", POLL)).json()["requests"]
    assert len(first) == 32 and len(second) == 8
    assert [i["id"] for i in first + second] == ids


async def test_a_request_past_its_deadline_never_leaves(door, redis):
    await _enqueue(now=time.time() - 31)
    live = await _enqueue()
    res = await _call("/connectors/link/poll", POLL)
    assert [i["id"] for i in res.json()["requests"]] == [live]
    assert _queue_ids(redis) == []


async def test_the_deadline_of_a_hand_out_is_the_time_left(door):
    await _enqueue(now=time.time() - 20)
    [item] = (await _call("/connectors/link/poll", POLL)).json()["requests"]
    assert 8.0 <= item["deadline_s"] <= 10.0


async def test_a_credential_reaches_only_the_queue_of_its_own_connection(door, redis):
    mine = await _enqueue()
    theirs = await _enqueue(conn=OTHER_CONN)
    res = await _call("/connectors/link/poll", POLL)
    assert [i["id"] for i in res.json()["requests"]] == [mine]
    assert _queue_ids(redis, OTHER_CONN) == [theirs]


async def test_two_pollers_never_get_one_request(monkeypatch, door, redis):
    monkeypatch.setattr(link, "HOLD_S", 1.0)
    ids = {await _enqueue() for _ in range(20)}
    answers = await asyncio.gather(*(_call("/connectors/link/poll", POLL) for _ in range(4)))
    got = [i["id"] for a in answers for i in a.json()["requests"]]
    assert sorted(got) == sorted(ids)


async def test_the_door_looks_the_credential_up_again_before_it_hands_out(door, store):
    await _enqueue()
    await _call("/connectors/link/poll", POLL)
    assert store.lookups == 2


async def test_a_credential_that_ends_during_the_hold_gets_401_and_takes_nothing(
        monkeypatch, door, store, redis):
    monkeypatch.setattr(link, "HOLD_S", 3.0)

    async def _revoke_then_enqueue() -> str:
        await asyncio.sleep(0.2)
        store.creds.pop(CRED)
        return await _enqueue()

    res, rid = await asyncio.gather(_call("/connectors/link/poll", POLL),
                                    _revoke_then_enqueue())
    assert res.status_code == 401 and res.json() == {"error": "revoked"}
    assert _queue_ids(redis) == [rid]


async def test_an_empty_hold_ends_with_a_revoke_check(monkeypatch, door, store):
    calls = 0

    async def _gone_the_second_time(raw: object) -> Any:
        nonlocal calls
        calls += 1
        return store.creds.get(str(raw)) if calls == 1 else None

    monkeypatch.setattr(pairing, "lookup_link_credential", _gone_the_second_time)
    res = await _call("/connectors/link/poll", POLL)
    assert res.status_code == 401 and res.json() == {"error": "revoked"}
    assert calls == 2


async def test_an_org_taken_off_the_flag_during_the_hold_gets_403(monkeypatch, door):
    monkeypatch.setattr(link, "HOLD_S", 3.0)

    async def _flag_off_then_enqueue() -> None:
        await asyncio.sleep(0.2)
        monkeypatch.setattr(get_settings(), "link_connector_orgs", OTHER_ORG, raising=False)
        await _enqueue()

    res, _ = await asyncio.gather(_call("/connectors/link/poll", POLL),
                                  _flag_off_then_enqueue())
    assert res.status_code == 403


async def test_a_redis_outage_at_the_health_write_is_503(door, redis):
    redis.fail = True
    res = await _call("/connectors/link/poll", POLL)
    assert res.status_code == 503 and res.json() == {"error": "temporarily_unavailable"}


# ── The health key and the idle clock ───────────────────────────────────────


async def test_each_poll_writes_the_health_key_for_7_days(door, redis):
    await _call("/connectors/link/poll", {"tally": "down", "version": "0.2.0",
                                          "copy_at": "2026-12-01T14:05:00+05:30"})
    key = f"cc:{ORG}:lnk:h:{CONN}"
    health = redis.hashes[key]
    assert health["tally"] == "down" and health["version"] == "0.2.0"
    assert health["copy_at"] == "2026-12-01T14:05:00+05:30"
    assert abs(float(health["at"]) - time.time()) < 5
    assert redis.ttl_s[key] == 7 * 24 * 3600


async def test_a_change_of_state_logs_one_line(door):
    with structlog.testing.capture_logs() as logs:
        await _call("/connectors/link/poll", POLL)
        await _call("/connectors/link/poll", POLL)
        await _call("/connectors/link/poll", {**POLL, "tally": "down"})
    states = [(e["before"], e["tally"]) for e in logs if e["event"] == "connector_link.state"]
    assert states == [("none", "up"), ("up", "down")]


async def test_the_idle_clock_moves_once_an_hour(door, store):
    await _call("/connectors/link/poll", POLL)
    await _call("/connectors/link/poll", POLL)
    assert store.touched == [CRED_ID]


async def test_a_failed_touch_does_not_fail_the_poll(monkeypatch, door, store):
    async def _boom(*_a: Any, **_k: Any) -> bool:
        raise ConnectionRefusedError("database down")

    monkeypatch.setattr(pairing, "touch_link_credential", _boom)
    res = await _call("/connectors/link/poll", POLL)
    assert res.status_code == 200


# ── The reply ───────────────────────────────────────────────────────────────


def _reply(rid: str, **over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {"id": rid, "status": 200,
                            "headers": {"Content-Type": "application/json",
                                        "Set-Cookie": "dropped=1"},
                            "body": '{"jsonrpc":"2.0","id":1,"result":{}}'}
    body.update(over)
    return body


async def test_a_reply_answers_200_once_and_the_producer_reads_it(door, redis):
    rid = await _enqueue()
    res = await _call("/connectors/link/reply", _reply(rid))
    assert res.status_code == 200 and res.json() == {}
    key = f"cc:{ORG}:lnk:r:{CONN}:{rid}"
    assert 1 <= redis.ttl_s[key] <= 30
    again = await _call("/connectors/link/reply", _reply(rid))
    assert again.status_code == 404 and again.json() == {"error": "not_found"}
    got = await link.take_reply(ORG, CONN, rid)
    assert got is not None and got.status == 200
    assert got.headers == {"content-type": "application/json"}
    assert got.body == '{"jsonrpc":"2.0","id":1,"result":{}}'
    assert await link.take_reply(ORG, CONN, rid) is None


async def test_a_late_reply_gets_404_and_writes_nothing(door, redis):
    rid = await _enqueue(deadline_s=1)
    await asyncio.sleep(1.1)
    res = await _call("/connectors/link/reply", _reply(rid))
    assert res.status_code == 404
    assert f"cc:{ORG}:lnk:r:{CONN}:{rid}" not in redis.strings


async def test_a_reply_after_the_deadline_with_a_live_marker_gets_404(door, redis):
    rid = await _enqueue()
    marker = f"cc:{ORG}:lnk:p:{CONN}:{rid}"
    redis.strings[marker] = f"{time.time() - 1:.3f}"
    res = await _call("/connectors/link/reply", _reply(rid))
    assert res.status_code == 404
    assert f"cc:{ORG}:lnk:r:{CONN}:{rid}" not in redis.strings


async def test_a_reply_for_another_connection_gets_404_and_leaves_its_marker(door, redis):
    theirs = await _enqueue(conn=OTHER_CONN)
    res = await _call("/connectors/link/reply", _reply(theirs))
    assert res.status_code == 404
    assert f"cc:{ORG}:lnk:p:{OTHER_CONN}:{theirs}" in redis.strings
    ok = await _call("/connectors/link/reply", _reply(theirs), cred=OTHER_CRED)
    assert ok.status_code == 200


async def test_an_unknown_request_id_gets_404(door):
    res = await _call("/connectors/link/reply", _reply(link.new_request_id()))
    assert res.status_code == 404


async def test_a_reply_body_over_1_mib_gets_413(door, redis):
    rid = await _enqueue()
    res = await _call("/connectors/link/reply",
                      _reply(rid, body="x" * (link.MAX_BODY_BYTES + 1)))
    assert res.status_code == 413
    assert f"cc:{ORG}:lnk:p:{CONN}:{rid}" in redis.strings


async def test_a_reply_body_of_1_mib_with_quotes_passes(door):
    rid = await _enqueue()
    res = await _call("/connectors/link/reply", _reply(rid, body='"' * link.MAX_BODY_BYTES))
    assert res.status_code == 200


async def test_a_raw_reply_over_the_envelope_gets_413_before_the_read(door, store):
    res = await _call("/connectors/link/reply",
                      content=b"x" * (link.REPLY_ENVELOPE_BYTES + 1))
    assert res.status_code == 413
    assert store.lookups == 0


@pytest.mark.parametrize("change", [
    {"status": 99}, {"status": 600}, {"status": True}, {"status": "200"},
    {"id": "short"}, {"id": None}, {"headers": []}, {"body": 5},
])
async def test_a_bad_reply_field_gets_400(door, change):
    rid = await _enqueue()
    res = await _call("/connectors/link/reply", _reply(rid, **change))
    assert res.status_code == 400


# ── The revoke ──────────────────────────────────────────────────────────────


async def test_the_revoke_ends_the_credential_of_the_caller(door, store):
    res = await _call("/connectors/link/revoke")
    assert res.status_code == 200 and res.json() == {}
    assert store.revoked == [(CRED, pairing.REVOKE_PROGRAM)]
    after = await _call("/connectors/link/poll", POLL)
    assert after.status_code == 401 and after.json() == {"error": "revoked"}


async def test_the_revoke_of_an_unknown_credential_is_200(door, store):
    res = await _call("/connectors/link/revoke", cred="mlc_" + "Q" * 43)
    assert res.status_code == 200


async def test_the_revoke_answers_503_for_an_outage(monkeypatch, door):
    async def _boom(*_a: Any, **_k: Any) -> bool:
        raise ConnectionRefusedError("database down")

    monkeypatch.setattr(pairing, "revoke_link_credential", _boom)
    res = await _call("/connectors/link/revoke")
    assert res.status_code == 503


# ── No tenant text out, no secret in a log ──────────────────────────────────


async def test_no_answer_names_the_org_and_no_log_line_holds_a_secret(monkeypatch, door):
    monkeypatch.setattr(link, "HOLD_S", 0.2)
    texts: list[str] = []
    with structlog.testing.capture_logs() as logs:
        rid = await _enqueue()
        texts.append((await _call("/connectors/link/poll", POLL)).text)
        texts.append((await _call("/connectors/link/reply", _reply(rid))).text)
        texts.append((await _call("/connectors/link/reply", _reply(rid))).text)
        texts.append((await _call("/connectors/link/poll", POLL, cred=OTHER_CRED)).text)
        texts.append((await _call("/connectors/link/poll", POLL,
                                  cred="mlc_" + "Z" * 43)).text)
        texts.append((await _call("/connectors/link/revoke")).text)
    for text_ in texts:
        assert ORG not in text_ and COMPANY not in text_ and CONN not in text_
    dumped = json.dumps(logs, default=str)
    for secret in (CRED, OTHER_CRED, BODY, "secret-body-text", "never-forwarded",
                   "sess-secret-123"):
        assert secret not in dumped


def test_the_edge_module_names_no_redis_client_and_no_identity_input() -> None:
    source = (REPO / "apps/services/agent_edge/agent_edge/connector_link.py").read_text(
        encoding="utf-8")
    assert not re.search(r"\btenant_redis\b|\bimport redis\b|\bfrom redis\b", source)
    assert "x-real-ip" not in source.lower() and "query_params" not in source
