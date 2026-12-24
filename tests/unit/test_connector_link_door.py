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
  credential, a body or a header value;
- repair round 1: no org or connection from a body field, a header or a
  query; a body that is not UTF-8 text; a bad item never costs a good item;
  a deeply nested reply; the credential check before the read of a reply,
  the read time limit and the slots of a large reply; no reply lost to a
  Redis fault; a claim outage ends the hold; one read fault log a hold.

Run::

    uv run pytest tests/unit/test_connector_link_door.py -v
"""
from __future__ import annotations

import asyncio
import contextlib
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
#: A credential of OTHER_ORG: the "B" of the forged-identity tests.
FOREIGN_CONN = str(uuid.uuid4())
FOREIGN_CRED = "mlc_" + "C" * 43
COMPANY = "Acme Traders Private Limited"
POLL = {"tally": "up", "version": "0.1.0", "copy_at": None}
BODY = '{"jsonrpc":"2.0","id":1,"method":"tools/list","secret-body-text":true}'


# ── The fakes ───────────────────────────────────────────────────────────────


class FakeRedis:
    """The redis-py commands of the link, on dicts. One asyncio loop runs
    each command whole, as Redis runs each command whole.

    ``xrange`` yields to the loop after its snapshot, and ``xdel`` yields
    before it deletes. So two pollers interleave between the read and the
    take, as they do on a real server (repair round 1).

    ``fail`` makes every command fail. ``fail_cmds`` names commands that
    always fail, and ``fail_once`` counts the next failures of a command."""

    def __init__(self) -> None:
        self.strings: dict[str, str] = {}
        self.expiry: dict[str, float] = {}
        self.streams: dict[str, list[tuple[str, dict[str, str]]]] = {}
        self.hashes: dict[str, dict[str, str]] = {}
        self.ttl_s: dict[str, int] = {}
        self._seq = 0
        self.fail = False
        self.fail_cmds: set[str] = set()
        self.fail_once: dict[str, int] = {}
        self.calls: dict[str, int] = {}

    def _check(self, name: str = "") -> None:
        self.calls[name] = self.calls.get(name, 0) + 1
        if self.fail or name in self.fail_cmds:
            raise ConnectionError("redis down")
        if self.fail_once.get(name, 0) > 0:
            self.fail_once[name] -= 1
            raise ConnectionError("redis down")

    def _live(self, key: str) -> bool:
        at = self.expiry.get(key)
        if at is not None and at <= time.time():
            self.strings.pop(key, None)
            self.expiry.pop(key, None)
            return False
        return key in self.strings

    async def set(self, key: str, value: Any, nx: bool = False, ex: int | None = None) -> Any:
        self._check("set")
        if nx and self._live(key):
            return None
        self.strings[key] = str(value)
        if ex is not None:
            self.expiry[key] = time.time() + ex
            self.ttl_s[key] = int(ex)
        return True

    async def get(self, key: str) -> Any:
        self._check("get")
        return self.strings.get(key) if self._live(key) else None

    async def getdel(self, key: str) -> Any:
        self._check("getdel")
        if not self._live(key):
            return None
        self.expiry.pop(key, None)
        return self.strings.pop(key)

    async def xadd(self, key: str, fields: dict[str, Any], maxlen: int | None = None,
                   approximate: bool = True) -> str:
        self._check("xadd")
        self._seq += 1
        entry = f"{int(time.time() * 1000)}-{self._seq}"
        rows = self.streams.setdefault(key, [])
        rows.append((entry, {k: str(v) for k, v in fields.items()}))
        if maxlen is not None and len(rows) > maxlen:
            del rows[: len(rows) - maxlen]
        return entry

    async def xrange(self, key: str, start: str = "-", end: str = "+",
                     count: int | None = None) -> list[Any]:
        self._check("xrange")
        rows = list(self.streams.get(key, []))
        await asyncio.sleep(0)  # another poller may run between the read and the take
        return rows[:count] if count else rows

    async def xdel(self, key: str, *ids: str) -> int:
        self._check("xdel")
        await asyncio.sleep(0)  # the other poller runs first, then this one deletes
        rows = self.streams.get(key, [])
        before = len(rows)
        self.streams[key] = [r for r in rows if r[0] not in ids]
        return before - len(self.streams[key])

    async def expire(self, key: str, seconds: int) -> bool:
        self._check("expire")
        self.ttl_s[key] = int(seconds)
        return True

    async def hget(self, key: str, name: str) -> Any:
        self._check("hget")
        return self.hashes.get(key, {}).get(name)

    async def hgetall(self, key: str) -> dict[str, str]:
        self._check("hgetall")
        return dict(self.hashes.get(key, {}))

    async def hset(self, key: str, mapping: dict[str, Any] | None = None) -> int:
        self._check("hset")
        self.hashes.setdefault(key, {}).update({k: str(v) for k, v in (mapping or {}).items()})
        return len(mapping or {})

    async def delete(self, *keys: str) -> int:
        self._check("delete")
        gone = 0
        for key in keys:
            gone += int(self._live(key) or key in self.hashes)
            self.strings.pop(key, None)
            self.expiry.pop(key, None)
            self.hashes.pop(key, None)
        return gone

    async def eval(self, script: str, numkeys: int, *args: Any) -> Any:
        """The one script of the link: ``delete_if`` of the tenant wrapper."""
        self._check("eval")
        assert script == tenant_redis._DELETE_IF_LUA and numkeys == 1
        key, value = str(args[0]), str(args[1])
        if self._live(key) and self.strings[key] == value:
            self.strings.pop(key)
            self.expiry.pop(key, None)
            return 1
        return 0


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
            FOREIGN_CRED: pairing.LinkCredential(credential_id=str(uuid.uuid4()),
                                                 organization_id=OTHER_ORG,
                                                 connection_id=FOREIGN_CONN,
                                                 name="tally-other", status="connected"),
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

    async def revoke(self, raw: object, *, reason: str) -> pairing.RevokedLink | None:
        self.revoked.append((str(raw), reason))
        cred = self.creds.pop(str(raw), None)
        if cred is None:
            return None
        return pairing.RevokedLink(credential_id=cred.credential_id,
                                   organization_id=cred.organization_id,
                                   connection_id=cred.connection_id)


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
    monkeypatch.setattr(pairing, "revoke_link", s.revoke)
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

    monkeypatch.setattr(pairing, "revoke_link", _boom)
    res = await _call("/connectors/link/revoke")
    assert res.status_code == 503


async def _note(org: str, conn: str) -> None:
    await link.note_health(org, conn, link.PollFields(tally="up", version="0.1.0", copy_at=None))


async def test_the_revoke_deletes_the_health_key_of_its_connection_only(door, redis, store):
    """LNK-4b part a (§3.8.12 row (j)): the health key of the connection of
    the revoked credential goes. Another connection of the same org, and the
    same connection id under another org, keep their keys."""
    await _note(ORG, CONN)
    await _note(ORG, OTHER_CONN)
    await _note(OTHER_ORG, CONN)
    await _note(OTHER_ORG, FOREIGN_CONN)
    res = await _call("/connectors/link/revoke")
    assert res.status_code == 200 and res.json() == {}
    assert f"cc:{ORG}:lnk:h:{CONN}" not in redis.hashes
    assert await link.read_health(ORG, CONN) is None
    for org, conn in ((ORG, OTHER_CONN), (OTHER_ORG, CONN), (OTHER_ORG, FOREIGN_CONN)):
        assert f"cc:{org}:lnk:h:{conn}" in redis.hashes
        assert await link.read_health(org, conn) is not None


async def test_the_revoke_of_an_unknown_credential_makes_no_redis_call(door, redis, store):
    res = await _call("/connectors/link/revoke", cred="mlc_" + "Q" * 43)
    assert res.status_code == 200 and res.json() == {}
    assert redis.calls == {}


async def test_a_redis_fault_on_the_health_delete_still_answers_200(door, redis, store):
    """Postgres ended the credential already, so a Redis fault only logs the
    class of the error, and the program still deletes its credential."""
    await _note(ORG, CONN)
    redis.fail_cmds.add("delete")
    with structlog.testing.capture_logs() as logs:
        res = await _call("/connectors/link/revoke")
    assert res.status_code == 200 and res.json() == {}
    assert store.revoked == [(CRED, pairing.REVOKE_PROGRAM)]
    [line] = [x for x in logs if x["event"] == "connector_link.health_drop_failed"]
    assert line["error"] == "ConnectionError" and line["connection"] == CONN
    assert "redis down" not in json.dumps(logs, default=str)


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


# ── Repair round 1 ──────────────────────────────────────────────────────────

FORGED = {"organization_id": OTHER_ORG, "connection_id": FOREIGN_CONN}
FORGED_HEADERS = {"x-organization-id": OTHER_ORG, "x-connection-id": FOREIGN_CONN}
FORGED_QUERY = f"?organization_id={OTHER_ORG}&connection_id={FOREIGN_CONN}"


@pytest.fixture
def two_orgs(monkeypatch, door) -> None:
    """The flag on for ORG and for OTHER_ORG, so only the door keeps them apart."""
    monkeypatch.setattr(get_settings(), "link_connector_orgs", f"{ORG},{OTHER_ORG}",
                        raising=False)


@pytest.mark.parametrize("how", ["body", "headers", "both"])
async def test_a_poll_never_takes_the_org_or_the_connection_from_the_request(
        two_orgs, redis, store, how):
    mine = await _enqueue()
    theirs = await _enqueue(conn=FOREIGN_CONN, org=OTHER_ORG)
    body = {**POLL, **FORGED} if how in ("body", "both") else POLL
    headers = FORGED_HEADERS if how in ("headers", "both") else None
    res = await _call("/connectors/link/poll", body, headers=headers)
    assert res.status_code == 200, res.text
    assert [i["id"] for i in res.json()["requests"]] == [mine]
    # B's item and B's marker stay, and B's health key is not written.
    assert _queue_ids(redis, FOREIGN_CONN, OTHER_ORG) == [theirs]
    assert f"cc:{OTHER_ORG}:lnk:p:{FOREIGN_CONN}:{theirs}" in redis.strings
    assert f"cc:{OTHER_ORG}:lnk:h:{FOREIGN_CONN}" not in redis.hashes
    # A's own marker stays for A's reply, as with no forged field.
    assert f"cc:{ORG}:lnk:p:{CONN}:{mine}" in redis.strings
    assert redis.hashes[f"cc:{ORG}:lnk:h:{CONN}"]["tally"] == "up"
    assert store.lookups == 2


async def test_a_poll_with_a_forged_query_is_refused_and_takes_nothing(two_orgs, redis):
    mine = await _enqueue()
    theirs = await _enqueue(conn=FOREIGN_CONN, org=OTHER_ORG)
    res = await _call("/connectors/link/poll", POLL, query=FORGED_QUERY)
    assert res.status_code == 400
    assert _queue_ids(redis) == [mine]
    assert _queue_ids(redis, FOREIGN_CONN, OTHER_ORG) == [theirs]
    assert redis.hashes == {}


@pytest.mark.parametrize("how", ["body", "headers", "both"])
async def test_a_reply_never_takes_the_org_or_the_connection_from_the_request(
        two_orgs, redis, how):
    theirs = await _enqueue(conn=FOREIGN_CONN, org=OTHER_ORG)
    mine = await _enqueue()
    headers = FORGED_HEADERS if how in ("headers", "both") else None

    def _forged(rid: str) -> dict[str, Any]:
        return {**_reply(rid), **FORGED} if how in ("body", "both") else _reply(rid)

    stolen = await _call("/connectors/link/reply", _forged(theirs), headers=headers)
    assert stolen.status_code == 404
    assert f"cc:{OTHER_ORG}:lnk:p:{FOREIGN_CONN}:{theirs}" in redis.strings
    assert f"cc:{OTHER_ORG}:lnk:r:{FOREIGN_CONN}:{theirs}" not in redis.strings
    # A's own reply still lands under A's connection, and takes A's marker.
    ok = await _call("/connectors/link/reply", _forged(mine), headers=headers)
    assert ok.status_code == 200, ok.text
    assert f"cc:{ORG}:lnk:r:{CONN}:{mine}" in redis.strings
    assert f"cc:{ORG}:lnk:p:{CONN}:{mine}" not in redis.strings
    assert await link.take_reply(OTHER_ORG, FOREIGN_CONN, mine) is None
    # B still answers its own request.
    assert (await _call("/connectors/link/reply", _reply(theirs),
                        cred=FOREIGN_CRED)).status_code == 200


async def test_a_reply_with_a_forged_query_is_refused_and_keeps_both_markers(two_orgs, redis):
    theirs = await _enqueue(conn=FOREIGN_CONN, org=OTHER_ORG)
    mine = await _enqueue()
    for rid in (theirs, mine):
        res = await _call("/connectors/link/reply", _reply(rid), query=FORGED_QUERY)
        assert res.status_code == 400
    assert f"cc:{OTHER_ORG}:lnk:p:{FOREIGN_CONN}:{theirs}" in redis.strings
    assert f"cc:{ORG}:lnk:p:{CONN}:{mine}" in redis.strings
    assert not [k for k in redis.strings if ":lnk:r:" in k]


# Item 2: a body that is not UTF-8 text.

LONE = "ok \ud800 end"


async def test_the_producer_refuses_a_body_that_is_not_utf8_text(redis):
    with pytest.raises(link.BodyNotText):
        await _enqueue(body=LONE)
    assert issubclass(link.BodyNotText, ValueError)
    assert redis.streams == {} and redis.strings == {}


def test_the_reply_check_refuses_a_body_that_is_not_utf8_text() -> None:
    with pytest.raises(link.BodyNotText):
        link.check_reply(_reply(link.new_request_id(), body=LONE))


async def test_a_reply_with_a_lone_surrogate_gets_400_and_keeps_the_marker(door, redis):
    rid = await _enqueue()
    res = await _call("/connectors/link/reply", _reply(rid, body=LONE))
    assert res.status_code == 400 and res.json() == {"error": "invalid_request"}
    assert f"cc:{ORG}:lnk:p:{CONN}:{rid}" in redis.strings
    assert f"cc:{ORG}:lnk:r:{CONN}:{rid}" not in redis.strings


async def _put_raw_item(body: str, conn: str = CONN) -> str:
    """Write an item to the stream past the checks of ``enqueue``: an old
    producer, or a bug of one."""
    item = link.Item(id=link.new_request_id(), method="POST", headers={}, body=body,
                     deadline_at=time.time() + 30)
    client = tenant_redis.get_tenant_redis()
    with tenant_redis.organization_scope(ORG):
        await client.xadd(link.queue_key(conn), {"item": link.encode_item(item)})
    return item.id


async def test_one_good_item_and_one_bad_item_in_one_poll_the_good_item_arrives(door, redis):
    bad_first = await _put_raw_item(LONE)
    good = await _enqueue()
    bad_last = await _put_raw_item(LONE)
    res = await _call("/connectors/link/poll", POLL)
    assert res.status_code == 200, res.text
    ids = [i["id"] for i in res.json()["requests"]]
    assert ids == [good]
    assert bad_first not in ids and bad_last not in ids
    assert _queue_ids(redis) == []


def test_the_answer_renders_a_lone_surrogate_as_an_escape() -> None:
    from agent_edge.connector_link import _answer

    res = _answer({"requests": [{"id": "x", "body": LONE}]})
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("application/json")
    assert b"\\ud800" in res.body
    res.body.decode("ascii")


# Item 3: a deeply nested reply.


@pytest.mark.parametrize("raw", [b"[" * 20000 + b"]" * 20000,
                                 b'{"id": ' + b"[" * 20000 + b"]" * 20000 + b"}"],
                         ids=["array", "object"])
async def test_a_deeply_nested_reply_body_gets_400(door, raw):
    res = await _call("/connectors/link/reply", content=raw)
    assert res.status_code == 400 and res.json() == {"error": "invalid_request"}


async def test_a_deeply_nested_poll_body_gets_400(door, redis):
    res = await _call("/connectors/link/poll", content=b"[" * 2000 + b"]" * 2000)
    assert res.status_code == 400
    assert redis.hashes == {}


# Item 4: the credential first, the read time limit, and the slots.


class _Body:
    """A streamed request body. ``pulled`` counts the chunks that the door
    read. ``gate`` holds the second chunk until the test opens it."""

    def __init__(self, first: bytes, rest: bytes = b"", *, wait: float | None = None) -> None:
        self.first = first
        self.rest = rest
        self.wait = wait
        self.pulled = 0
        self.gate = asyncio.Event()

    async def __aiter__(self) -> Any:
        self.pulled += 1
        yield self.first
        if self.wait is not None:
            await asyncio.sleep(self.wait)
        else:
            await self.gate.wait()
        self.pulled += 1
        yield self.rest


async def _stream(body: _Body, *, cred: str = CRED,
                  length: int | None = None) -> httpx.Response:
    from agent_edge.app import create_app

    headers = {"content-type": "application/json", "authorization": f"Bearer {cred}"}
    if length is not None:
        headers["content-length"] = str(length)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()),
                                 base_url="http://edge.test") as client:
        return await client.post("/connectors/link/reply", content=body.__aiter__(),
                                 headers=headers)


def _halves(rid: str) -> tuple[bytes, bytes]:
    whole = json.dumps(_reply(rid)).encode()
    return whole[:10], whole[10:]


@pytest.mark.parametrize(("cred", "status", "fail"), [
    ("mlc_" + "Z" * 43, 401, False),   # a credential that the lookup refuses
    (CRED, 503, True),                 # an outage of the lookup
])
async def test_a_reply_checks_the_credential_before_it_reads_a_2_mib_body(
        door, store, cred, status, fail):
    store.fail = fail
    body = _Body(b"x" * 1024, b"x" * (2 * 1024 * 1024 - 1024), wait=0)
    res = await _stream(body, cred=cred, length=2 * 1024 * 1024)
    assert res.status_code == status
    assert body.pulled == 0
    assert store.lookups == 1


async def test_a_reply_off_the_flag_reads_no_body(monkeypatch, door, store):
    monkeypatch.setattr(get_settings(), "link_connector_orgs", OTHER_ORG, raising=False)
    body = _Body(b"x" * 1024, wait=0)
    res = await _stream(body, length=2048)
    assert res.status_code == 403 and body.pulled == 0


async def test_a_reply_body_that_comes_too_slowly_gets_408(monkeypatch, door, redis):
    monkeypatch.setattr(link, "BODY_READ_TIMEOUT_S", 0.2)
    rid = await _enqueue()
    first, rest = _halves(rid)
    started = time.monotonic()
    res = await _stream(_Body(first, rest, wait=1.5))
    assert res.status_code == 408 and res.json() == {"error": "too_slow"}
    assert time.monotonic() - started < 1.2
    assert f"cc:{ORG}:lnk:p:{CONN}:{rid}" in redis.strings
    from agent_edge import connector_link as door_module

    assert door_module._LARGE_REPLIES == [0] and door_module._LARGE_BY_CONNECTION == {}


async def test_a_poll_body_that_comes_too_slowly_gets_408(monkeypatch, door, redis):
    from agent_edge.app import create_app

    monkeypatch.setattr(link, "BODY_READ_TIMEOUT_S", 0.2)
    body = _Body(b'{"tally": "up",', b' "version": "0.1.0"}', wait=1.5)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()),
                                 base_url="http://edge.test") as client:
        res = await client.post("/connectors/link/poll", content=body.__aiter__(),
                                headers={"content-type": "application/json",
                                         "authorization": f"Bearer {CRED}"})
    assert res.status_code == 408
    assert redis.hashes == {}


async def _until(check: Any, limit_s: float = 3.0) -> None:
    deadline = time.monotonic() + limit_s
    while not check():
        assert time.monotonic() < deadline, "the condition did not come"
        await asyncio.sleep(0.01)


async def test_the_large_replies_at_once_are_limited_and_the_slot_goes_back(
        monkeypatch, door, redis):
    from agent_edge import connector_link as door_module

    monkeypatch.setattr(link, "LARGE_REPLIES_AT_ONCE", 1)
    rid = await _enqueue()
    first, rest = _halves(rid)
    held = _Body(first, rest)                 # no length: a large reply
    task = asyncio.create_task(_stream(held))
    await _until(lambda: door_module._LARGE_REPLIES[0] == 1)
    # A second large reply gets 503 and the door reads no byte of it.
    other = _Body(b"x" * 10, b"", wait=0)
    busy = await _stream(other, cred=OTHER_CRED)
    assert busy.status_code == 503
    assert busy.json() == {"error": "temporarily_unavailable"}
    assert busy.headers["retry-after"] == str(link.LARGE_REPLY_RETRY_AFTER_S)
    assert other.pulled == 0
    # A small reply with a declared length takes no slot, so it passes.
    small = await _enqueue()
    ok_small = await _call("/connectors/link/reply", _reply(small))
    assert ok_small.status_code == 200
    held.gate.set()
    res = await task
    assert res.status_code == 200, res.text
    assert door_module._LARGE_REPLIES == [0] and door_module._LARGE_BY_CONNECTION == {}


async def test_one_connection_holds_only_its_share_of_the_large_replies(
        monkeypatch, door, redis):
    from agent_edge import connector_link as door_module

    monkeypatch.setattr(link, "LARGE_REPLIES_PER_CONNECTION", 1)
    rid = await _enqueue()
    first, rest = _halves(rid)
    held = _Body(first, rest)
    task = asyncio.create_task(_stream(held, length=len(first + rest) + 70000))
    await _until(lambda: door_module._LARGE_BY_CONNECTION.get(CONN) == 1)
    again = _Body(b"x" * 10, b"", wait=0)
    busy = await _stream(again)
    assert busy.status_code == 503 and again.pulled == 0
    # Another connection still gets a slot.
    theirs = await _enqueue(conn=OTHER_CONN)
    t_first, t_rest = _halves(theirs)
    passes = await _stream(_Body(t_first, t_rest, wait=0), cred=OTHER_CRED)
    assert passes.status_code == 200, passes.text
    task.cancel()
    with contextlib.suppress(BaseException):
        await task
    await _until(lambda: door_module._LARGE_REPLIES == [0])


# Item 5: no reply lost to a Redis fault.


async def test_a_redis_fault_at_the_reply_write_loses_no_reply(door, redis):
    rid = await _enqueue()
    redis.fail_once["set"] = 1
    failed = await _call("/connectors/link/reply", _reply(rid))
    assert failed.status_code == 503
    assert f"cc:{ORG}:lnk:p:{CONN}:{rid}" in redis.strings
    again = await _call("/connectors/link/reply", _reply(rid))
    assert again.status_code == 200, again.text
    got = await link.take_reply(ORG, CONN, rid)
    assert got is not None and got.status == 200


async def test_a_redis_fault_after_the_reply_write_keeps_the_reply(door, redis):
    rid = await _enqueue()
    redis.fail_once["getdel"] = 1
    failed = await _call("/connectors/link/reply", _reply(rid))
    assert failed.status_code == 503
    # The reply is there, so a second reply is the 404 of a repeated reply.
    assert (await _call("/connectors/link/reply", _reply(rid))).status_code == 404
    got = await link.take_reply(ORG, CONN, rid)
    assert got is not None and got.status == 200


async def test_a_reply_whose_marker_another_reply_took_deletes_its_own_reply(
        monkeypatch, redis):
    rid = await _enqueue()
    marker = f"cc:{ORG}:lnk:p:{CONN}:{rid}"
    real_getdel = redis.getdel

    async def _taken_first(key: str) -> Any:
        if key == marker:
            redis.strings.pop(marker, None)  # another reply took it after our SET NX
            return None
        return await real_getdel(key)

    monkeypatch.setattr(redis, "getdel", _taken_first)
    reply = link.Reply(status=200, headers={}, body="{}")
    assert await link.answer(ORG, CONN, rid, reply) is False
    assert f"cc:{ORG}:lnk:r:{CONN}:{rid}" not in redis.strings


async def test_the_reply_write_is_set_nx_with_the_time_left(door, redis):
    rid = await _enqueue(deadline_s=10)
    res = await _call("/connectors/link/reply", _reply(rid))
    assert res.status_code == 200
    assert 1 <= redis.ttl_s[f"cc:{ORG}:lnk:r:{CONN}:{rid}"] <= 10


# Item 6: an outage of the take ends the hold, and one read fault log a hold.


async def test_a_claim_that_an_outage_stops_ends_the_hold(monkeypatch, door, redis, store):
    monkeypatch.setattr(link, "HOLD_S", 3.0)
    rid = await _enqueue()
    redis.fail_cmds.add("xdel")
    started = time.monotonic()
    res = await _call("/connectors/link/poll", POLL)
    assert res.status_code == 503 and res.json() == {"error": "temporarily_unavailable"}
    assert time.monotonic() - started < 1.0
    assert store.lookups == 2
    assert redis.calls["xdel"] == 1
    assert _queue_ids(redis) == [rid]


async def test_a_claim_that_an_outage_stops_keeps_what_it_took(monkeypatch, door, redis):
    first = await _enqueue()
    await _enqueue()
    real_xdel = redis.xdel
    seen = 0

    async def _second_fails(key: str, *ids: str) -> int:
        nonlocal seen
        seen += 1
        if seen > 1:
            raise ConnectionError("redis down")
        return await real_xdel(key, *ids)

    monkeypatch.setattr(redis, "xdel", _second_fails)
    res = await _call("/connectors/link/poll", POLL)
    assert res.status_code == 200
    assert [i["id"] for i in res.json()["requests"]] == [first]


async def test_a_read_fault_logs_once_for_each_hold(door, redis):
    redis.fail_cmds.add("xrange")
    with structlog.testing.capture_logs() as logs:
        res = await _call("/connectors/link/poll", POLL)
        assert res.status_code == 200 and res.json() == {"requests": []}
        await _call("/connectors/link/poll", POLL)
    assert redis.calls["xrange"] >= 8
    lines = [e for e in logs if e["event"] == "connector_link.read_failed"]
    assert len(lines) == 2


# ── LNK-4a: the slots of the door (row (i) of §3.8.12) ─────────────────────

#: The Redis acts of the door. Each one runs its commands under
#: ``door_slots``. The gateway acts take the gateway slots instead
#: (``link_transport.redis_slots``, fenced in ``test_connector_link_transport.py``).
_DOOR_ACTS = frozenset({"look", "claim", "answer", "note_health", "drop_health",
                        "first_use_this_hour"})
_GATEWAY_ACTS = frozenset({"enqueue", "take_reply", "read_health", "forget"})


def _link_tree() -> Any:
    import ast

    source = (REPO / "packages/acb_auth/acb_auth/connector_link.py").read_text(encoding="utf-8")
    return ast.parse(source)


def _client_commands(fn: Any) -> list[Any]:
    """Each call ``client.<command>(...)`` in *fn*: one Redis command."""
    import ast

    return [node for node in ast.walk(fn)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name) and node.func.value.id == "client"]


def _under_door_slots(fn: Any, call: Any) -> bool:
    """True when *call* sits inside ``async with _door_slot():`` of *fn*,
    the bounded wait for one of ``door_slots``."""
    import ast

    for node in ast.walk(fn):
        if not isinstance(node, ast.AsyncWith):
            continue
        if not any(isinstance(item.context_expr, ast.Call)
                   and isinstance(item.context_expr.func, ast.Name)
                   and item.context_expr.func.id == "_door_slot" for item in node.items):
            continue
        if any(inner is call for stmt in node.body for inner in ast.walk(stmt)):
            return True
    return False


def test_the_door_takes_8_slots_of_the_main_pool() -> None:
    """The main pool of the wrapper holds 16, and the edge MCP path shares it."""
    assert link.DOOR_REDIS_SLOTS == 8


def test_each_redis_act_of_the_door_runs_under_a_door_slot() -> None:
    """R7 (LNK-4a): each Redis command of a door act sits inside
    ``async with _door_slot()``. Each function of the module that sends a
    Redis command is a door act or a gateway act, so a new act must take a
    side here. The model is the gateway fence on ``redis_slots``."""
    import ast

    acts: dict[str, Any] = {}
    for node in _link_tree().body:
        if isinstance(node, ast.AsyncFunctionDef | ast.FunctionDef) and _client_commands(node):
            acts[node.name] = node
    assert set(acts) == _DOOR_ACTS | _GATEWAY_ACTS
    for name in sorted(_DOOR_ACTS):
        fn = acts[name]
        calls = _client_commands(fn)
        assert calls, name
        loose = [c.func.attr for c in calls if not _under_door_slots(fn, c)]
        assert loose == [], f"{name} sends {loose} with no door slot"
    for name in sorted(_GATEWAY_ACTS):
        assert "door_slot" not in ast.unparse(acts[name]), name


def test_no_door_act_takes_a_second_slot() -> None:
    """One ``door_slots`` block in each act, and no act calls another act
    under it. So the slots cannot deadlock."""
    import ast

    for node in _link_tree().body:
        if not isinstance(node, ast.AsyncFunctionDef) or node.name not in _DOOR_ACTS:
            continue
        blocks = [n for n in ast.walk(node) if isinstance(n, ast.AsyncWith)]
        assert len(blocks) == 1, node.name
        called = {n.func.id for n in ast.walk(node)
                  if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        assert not called & (_DOOR_ACTS | _GATEWAY_ACTS), node.name


async def test_the_door_slots_belong_to_the_running_loop() -> None:
    """A semaphore belongs to one loop: each loop gets its own slots."""
    here = link.door_slots()
    assert link.door_slots() is here

    def _other() -> Any:
        return asyncio.run(_in_loop())

    async def _in_loop() -> Any:
        return link.door_slots()

    other = await asyncio.to_thread(_other)
    assert other is not here


async def test_a_burst_of_door_acts_runs_at_most_the_cap_at_once(monkeypatch, door, redis):
    """However many polls and replies come at once, the door runs at most
    ``DOOR_REDIS_SLOTS`` Redis acts at once. Each one waits for a slot and
    then runs: none is refused (LNK-4a)."""
    now = [0]
    most = [0]

    def _counted(real: Any) -> Any:
        async def _cmd(*a: Any, **k: Any) -> Any:
            now[0] += 1
            most[0] = max(most[0], now[0])
            try:
                await asyncio.sleep(0.005)  # a command that holds its connection a while
                return await real(*a, **k)
            finally:
                now[0] -= 1
        return _cmd

    for name in ("xrange", "xdel", "get", "set", "getdel", "hget", "hset", "expire"):
        monkeypatch.setattr(redis, name, _counted(getattr(redis, name)))
    monkeypatch.setattr(link, "HOLD_S", 0.2)
    rids = [await _enqueue() for _ in range(10)]
    polls = [_call("/connectors/link/poll", POLL) for _ in range(30)]
    answers = await asyncio.gather(*polls)
    assert all(a.status_code == 200 for a in answers)
    got = sorted(i["id"] for a in answers for i in a.json()["requests"])
    assert got == sorted(rids)
    replies = await asyncio.gather(*(_call("/connectors/link/reply", _reply(r)) for r in rids))
    assert [r.status_code for r in replies] == [200] * len(rids)
    assert 1 < most[0] <= link.DOOR_REDIS_SLOTS


@pytest.mark.parametrize("act", sorted(_DOOR_ACTS))
async def test_a_door_act_waits_for_a_full_slot_and_then_runs(act, redis):
    """A full slot waits and never refuses: the act sends no command until
    a slot is free, and then it runs to its end."""
    sent: list[str] = []
    real_check = redis._check

    def _seen(name: str = "") -> None:
        sent.append(name)
        real_check(name)

    redis._check = _seen  # type: ignore[method-assign]
    rid = await _enqueue()
    entries = await link.look(ORG, CONN)
    sent.clear()
    fields = link.PollFields(tally="up", version="0.1.0", copy_at=None)
    start = {
        "look": lambda: link.look(ORG, CONN),
        "claim": lambda: link.claim(ORG, CONN, entries),
        "answer": lambda: link.answer(ORG, CONN, rid, link.Reply(200, {}, "{}")),
        "note_health": lambda: link.note_health(ORG, CONN, fields),
        "drop_health": lambda: link.drop_health(ORG, CONN),
        "first_use_this_hour": lambda: link.first_use_this_hour(ORG, CRED_ID),
    }[act]
    slots = link.door_slots()
    for _ in range(link.DOOR_REDIS_SLOTS):
        await slots.acquire()
    task = asyncio.create_task(start())
    try:
        for _ in range(20):  # many turns of the loop: the act must still wait
            await asyncio.sleep(0)
        assert sent == [] and not task.done()
        slots.release()
        async with asyncio.timeout(30):  # a hang guard only
            await task
        assert sent, act
        assert task.exception() is None
    finally:
        task.cancel()
        for _ in range(link.DOOR_REDIS_SLOTS - 1):
            slots.release()
    assert slots._value == link.DOOR_REDIS_SLOTS  # every slot came back


async def test_a_held_poll_holds_no_slot_while_it_sleeps(monkeypatch, door, redis):
    """R7 (LNK-4a): the sleep between two short reads of a held poll holds
    no door slot. So 500 held polls never fill the slots while they wait."""
    real_sleep = asyncio.sleep
    free_at_sleep: list[int] = []

    async def _sleep(delay: float, *a: Any, **k: Any) -> Any:
        if delay >= link.READ_STEP_S / 2:  # a step of the hold, not a yield
            free_at_sleep.append(link.door_slots()._value)
        return await real_sleep(delay, *a, **k)

    monkeypatch.setattr(asyncio, "sleep", _sleep)
    res = await _call("/connectors/link/poll", POLL)
    assert res.status_code == 200 and res.json() == {"requests": []}
    assert len(free_at_sleep) >= 2
    assert set(free_at_sleep) == {link.DOOR_REDIS_SLOTS}


def _load_script() -> Any:
    import importlib.util

    spec = importlib.util.spec_from_file_location("link_load", REPO / "scripts/link_load.py")
    assert spec is not None and spec.loader is not None
    load = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(load)
    return load


def test_the_load_script_refuses_a_redis_that_is_not_on_this_machine() -> None:
    """``scripts/link_load.py`` floods its Redis, so it takes a local one only."""
    load = _load_script()
    assert load.local_redis_url("redis://127.0.0.1:6391/0")
    assert load.local_redis_url("redis://localhost:6393/0")
    for url in ("redis://10.0.0.5:6391/0", "rediss://127.0.0.1:6391/0",
                "redis://127.0.0.1.example.com:6391/0", "redis://metorite-redis:6391/0",
                "nonsense"):
        assert not load.local_redis_url(url), url
    assert load.main(["--connectors", "1", "--redis-url", "redis://10.0.0.5:6391/0"]) == 2
    assert all(load.credential(i).startswith("mlc_") and len(load.credential(i)) == 47
               for i in (0, 499))


def test_the_load_script_refuses_no_port_and_the_default_port() -> None:
    """A real Redis listens on 6379, so the script needs another explicit port."""
    load = _load_script()
    for url in ("redis://127.0.0.1/0", "redis://localhost/0", "redis://127.0.0.1:6379/0",
                "redis://localhost:6379/0", "redis://127.0.0.1:notaport/0"):
        assert not load.local_redis_url(url), url
        assert load.main(["--connectors", "1", "--redis-url", url]) == 2


def test_the_load_script_runs_only_with_acb_env_dev(monkeypatch, tmp_path) -> None:
    """An allow-list: only ``ACB_ENV=dev`` runs. ``production``, ``prod``,
    ``staging`` and an unset value (``Settings`` reads it as prod) refuse,
    in the environment or in a ``.env``. The refusal comes before any process."""
    load = _load_script()
    empty = tmp_path / "empty"
    empty.mkdir()
    assert load.environment_refusal({"ACB_ENV": "dev"}, (empty,)) is None
    assert load.environment_refusal({"ACB_ENV": " DEV "}, (empty,)) is None
    assert load.environment_refusal({}, (empty,)) is not None  # unset
    for value in ("production", "prod", "staging", "test", "local", ""):
        assert load.environment_refusal({"ACB_ENV": value}, (empty,)) is not None, value
    dev_file = tmp_path / "dev"
    dev_file.mkdir()
    (dev_file / ".env").write_text("ACB_ENV=dev\n", encoding="utf-8")
    assert load.environment_refusal({}, (dev_file,)) is None
    live = tmp_path / "live"
    live.mkdir()
    (live / ".env").write_text("REDIS_URL=redis://x\nexport ACB_ENV='production'\n",
                               encoding="utf-8")
    assert load.environment_refusal({"ACB_ENV": "dev"}, (empty, live)) is not None
    url = ["--connectors", "1", "--redis-url", "redis://127.0.0.1:6391/0"]
    monkeypatch.chdir(empty)
    monkeypatch.setattr(load, "_REPO", empty)
    monkeypatch.setattr(load, "run_main", lambda _args: 0)  # never starts a process
    monkeypatch.setenv("ACB_ENV", "production")
    assert load.main(url) == 2
    monkeypatch.delenv("ACB_ENV")
    assert load.main(url) == 2
    monkeypatch.setenv("ACB_ENV", "dev")
    assert load.main(url) == 0


def test_the_load_script_stops_the_process_group_of_each_child() -> None:
    """``stop_children`` ends a child and a grandchild of its group, by the
    group id that is the PID of the child it started."""
    import os
    import subprocess
    import sys

    load = _load_script()
    code = ("import subprocess, sys, time; "
            "g = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
            "print(g.pid, flush=True); time.sleep(60)")
    child = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE,
                             start_new_session=True)
    try:
        assert child.stdout is not None
        grandchild = int(child.stdout.readline())
        load.stop_children([child])
        assert child.poll() is not None
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            try:
                os.kill(grandchild, 0)  # a signal of 0 only asks if it runs
            except ProcessLookupError:
                break
            time.sleep(0.05)
        else:
            raise AssertionError("the grandchild still runs")
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=5)


def test_the_load_script_gives_a_child_a_minimal_environment(monkeypatch) -> None:
    """A child takes only plain variables from this process, and the checked URL."""
    load = _load_script()
    monkeypatch.setenv("DATABASE_URL", "postgresql://never/passes")
    monkeypatch.setenv("REDIS_URL", "redis://real-redis:6379/0")
    env = load._env("redis://127.0.0.1:6391/0", ORG)
    assert env["REDIS_URL"] == "redis://127.0.0.1:6391/0"
    assert env["ACB_ENV"] == "dev" and env["LINK_CONNECTOR_ORGS"] == ORG
    assert "DATABASE_URL" not in env
    assert set(env) <= set(load.CHILD_PASS) | {"REDIS_URL", "AGENT_ACCESS_ENABLED",
                                               "LINK_CONNECTOR_ORGS", "ACB_ENV"}
    source = (REPO / "scripts/link_load.py").read_text(encoding="utf-8")
    assert "cwd=work" in source and "os.chdir(work)" in source


def test_the_slot_wait_ends_at_the_hold_time() -> None:
    """R7 (LNK-4a repairs 1 and 2): ``_door_slot`` waits for
    :data:`DOOR_SLOT_WAIT_S` at most, not for the hold time of a poll,
    read from the module at each call, and the only thing it waits for is
    the semaphore."""
    import ast

    [fn] = [n for n in _link_tree().body
            if isinstance(n, ast.AsyncFunctionDef) and n.name == "_door_slot"]
    text = ast.unparse(fn)
    assert "asyncio.timeout(DOOR_SLOT_WAIT_S)" in text and "raise DoorBusy" in text
    assert "HOLD_S" not in text
    assert link.DOOR_SLOT_WAIT_S == 25.0
    assert issubclass(link.DoorBusy, tenant_redis.OUTAGE_ERRORS)


@pytest.mark.parametrize("act", sorted(_DOOR_ACTS))
async def test_a_9th_act_gives_up_at_the_deadline_as_a_redis_fault(act, monkeypatch, redis):
    """A hung Redis holds all 8 slots. The 9th act stops waiting after
    ``DOOR_SLOT_WAIT_S`` and fails as a Redis fault fails it today: ``claim`` gives
    ``failed`` and no item, each other act raises an outage error. No slot
    leaks."""
    rid = await _enqueue()
    entries = await link.look(ORG, CONN)
    monkeypatch.setattr(link, "DOOR_SLOT_WAIT_S", 0.2)
    fields = link.PollFields(tally="up", version="0.1.0", copy_at=None)
    start = {
        "look": lambda: link.look(ORG, CONN),
        "claim": lambda: link.claim(ORG, CONN, entries),
        "answer": lambda: link.answer(ORG, CONN, rid, link.Reply(200, {}, "{}")),
        "note_health": lambda: link.note_health(ORG, CONN, fields),
        "drop_health": lambda: link.drop_health(ORG, CONN),
        "first_use_this_hour": lambda: link.first_use_this_hour(ORG, CRED_ID),
    }[act]
    slots = link.door_slots()
    for _ in range(link.DOOR_REDIS_SLOTS):
        await slots.acquire()
    sent_before = sum(redis.calls.values())
    try:
        started = time.monotonic()
        async with asyncio.timeout(10):  # a hang guard only
            if act == "claim":
                got = await start()
                assert got.items == [] and got.failed
            else:
                with pytest.raises(tenant_redis.OUTAGE_ERRORS):
                    await start()
        took = time.monotonic() - started
        # It waited for DOOR_SLOT_WAIT_S. The timeout above is the upper bound:
        # a wall-clock budget here fails on a stalled runner (clock-flake fence, rule B).
        assert took >= 0.15
        assert sum(redis.calls.values()) == sent_before  # no command went out
        assert slots._value == 0  # the 8 holders still hold, and the 9th took none
    finally:
        for _ in range(link.DOOR_REDIS_SLOTS):
            slots.release()
    assert slots._value == link.DOOR_REDIS_SLOTS
    # The next act gets a slot at once and runs.
    assert await link.look(ORG, CONN) == entries


async def test_a_poll_whose_claim_finds_no_slot_ends_with_503(monkeypatch, door, redis):
    """At the door, a claim with no slot ends the hold with 503, as a claim
    outage does (edge: ``claimed.failed``)."""
    await _enqueue()
    real_claim_slot = link._door_slot
    calls = [0]

    def _busy_on_claim() -> Any:
        calls[0] += 1
        if calls[0] == 4:  # note_health, the idle clock, look, then the claim
            raise link.DoorBusy("no door slot came free")
        return real_claim_slot()

    monkeypatch.setattr(link, "_door_slot", _busy_on_claim)
    res = await _call("/connectors/link/poll", POLL)
    assert res.status_code == 503 and res.json() == {"error": "temporarily_unavailable"}
    assert len(redis.streams[f"cc:{ORG}:lnk:q:{CONN}"]) == 1  # the item stays
