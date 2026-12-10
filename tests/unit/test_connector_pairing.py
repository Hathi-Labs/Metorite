"""LNK-2 — the pairing of a local connector, with no database.

Spec: ``project-docs/specs/integrations_console.md`` §3.8.4, §3.8.7 rules h,
i and k, and §3.8.14. The R8 half is ``test_connector_pairing_r8.py``.

What this file pins:

- the user code: the Crockford alphabet, and the form that ignores case,
  spaces and dashes, reads ``O`` as ``0`` and ``I`` or ``L`` as ``1``, and
  refuses ``U``;
- the keyed hash: the current key and the previous key, one insert key, and
  no usable key gives 503;
- the flag: empty by default, on the reload list, on the operator-only list of
  ``env_guard`` and on ``OWNER_ONLY_FLAGS``. Off, the two edge routes and the
  two console routes answer 404, for any body;
- the edge routes: a query string, a type that is not JSON, a body that is
  not JSON, a bad kind and a bad domain get 400, a body over 4096 bytes gets
  413, and each answer says ``no-store``;
- the start answers exactly four keys, and it runs no statement on
  ``organization`` (rule h). No log line holds a code;
- a malformed code at the console is a 422 and opens no session, so it
  writes no miss.

Run::

    uv run pytest tests/unit/test_connector_pairing.py -v
"""
from __future__ import annotations

import hashlib
import hmac
import uuid
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
import structlog
from acb_auth import agent_tokens
from acb_auth import connector_pairing as cp
from acb_common import get_settings

KEY = "lnk2-current-signing-key-0123456789abcdef"
OLD_KEY = "lnk2-previous-signing-key-0123456789abcdef"
ORG = str(uuid.uuid4())
START_BODY = {"domain": "example.com", "machine": "OFFICE-PC", "version": "0.1.0", "kind": "tally"}


@pytest.fixture
def keys(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "agent_edge_signing_key", KEY, raising=False)
    monkeypatch.setattr(settings, "agent_edge_signing_key_previous", OLD_KEY, raising=False)


@pytest.fixture
def flag_on(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "link_connector_orgs", ORG, raising=False)


@pytest.fixture
def flag_off(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "link_connector_orgs", "", raising=False)


@pytest.fixture
def edge_on(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "agent_access_enabled", True, raising=False)


# ── The user code ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(("typed", "stored"), [
    ("K7M2P9QA", "K7M2P9QA"),
    ("k7m2-p9qa", "K7M2P9QA"),
    (" k7m2 p9qa ", "K7M2P9QA"),
    ("OOOO-IIII", "00001111"),
    ("llll-oooo", "11110000"),
    ("K7M2-P9Q-A", "K7M2P9QA"),
])
def test_the_form_reads_the_code_as_section_3_8_4_says(typed: str, stored: str) -> None:
    assert cp.normalise_user_code(typed) == stored


@pytest.mark.parametrize("typed", [
    "K7M2P9QU", "K7M2P9Q", "K7M2P9QAA", "K7M2P9Q!", "", "-" * 8, "K7M2P9QA" + " " * 30,
    None, 12345678, ["K7M2P9QA"],
])
def test_the_form_refuses_a_malformed_code(typed: Any) -> None:
    assert cp.normalise_user_code(typed) is None


def test_a_new_user_code_is_eight_characters_of_crockford_base_32() -> None:
    assert cp.USER_CODE_ALPHABET == "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
    for _ in range(200):
        code = cp.new_user_code()
        assert len(code) == 8 and set(code) <= set(cp.USER_CODE_ALPHABET)
        assert cp.normalise_user_code(code) == code


# ── The keyed hash ──────────────────────────────────────────────────────────


def _expected(code: str, key: str) -> str:
    derived = hmac.new(key.encode(), b"metorite/connector-pairing/user-code/v1",
                       hashlib.sha256).digest()
    return hmac.new(derived, code.encode(), hashlib.sha256).hexdigest()


def test_the_lookup_hashes_under_the_current_key_then_the_previous_one(keys) -> None:
    assert cp.user_code_hashes("K7M2P9QA") == [_expected("K7M2P9QA", KEY),
                                               _expected("K7M2P9QA", OLD_KEY)]
    assert cp._insert_hash("K7M2P9QA") == _expected("K7M2P9QA", KEY)
    # A plain SHA-256 of the code is never the stored value.
    assert hashlib.sha256(b"K7M2P9QA").hexdigest() not in cp.user_code_hashes("K7M2P9QA")


def test_no_usable_key_refuses_the_insert_and_the_lookup(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "agent_edge_signing_key", "short", raising=False)
    monkeypatch.setattr(settings, "agent_edge_signing_key_previous", "", raising=False)
    assert cp.user_code_hashes("K7M2P9QA") == []
    with pytest.raises(cp.PairingUnavailable):
        cp._insert_hash("K7M2P9QA")


# ── The start fields and the source ─────────────────────────────────────────


@pytest.mark.parametrize("domain", ["example.com", "EXAMPLE.com.", " a-b.co.in ", "x1.io"])
def test_a_good_domain_passes_lower_case(domain: str) -> None:
    fields = cp.check_start({**START_BODY, "domain": domain})
    assert fields is not None and fields.domain == domain.strip().lower().rstrip(".")


@pytest.mark.parametrize("change", [
    {"domain": "localhost"}, {"domain": "https://example.com"}, {"domain": "a..com"},
    {"domain": "-a.com"}, {"domain": "a_b.com"}, {"domain": "a" * 64 + ".com"},
    {"domain": "é.com"}, {"domain": 5},
    {"machine": ""}, {"machine": "x" * 65}, {"machine": "OFFICE\nPC"}, {"machine": " PC"},
    {"version": ""}, {"version": "1" * 33}, {"version": "1.0 beta"},
    {"kind": "busy"}, {"kind": "TALLY"}, {"kind": None},
])
def test_a_bad_start_field_is_refused(change: dict[str, Any]) -> None:
    assert cp.check_start({**START_BODY, **change}) is None


@pytest.mark.parametrize(("addr", "key"), [
    ("203.0.113.7", "203.0.113.7"),
    ("::ffff:203.0.113.7", "203.0.113.7"),
    ("2001:db8:1:2:aaaa::1", "2001:db8:1:2::/64"),
    ("2001:db8:1:2:bbbb::9", "2001:db8:1:2::/64"),
    ("not-an-address", "unknown"),
    (None, "unknown"),
])
def test_the_source_key_is_the_ipv4_address_or_the_ipv6_slash_64(addr: Any, key: str) -> None:
    assert cp.source_of(addr)[1] == key


# ── The flag ────────────────────────────────────────────────────────────────


def test_the_flag_is_empty_by_default_and_owner_only() -> None:
    from acb_common import env_guard
    from acb_common.flag_registry import OWNER_ONLY_FLAGS
    from acb_common.settings import Settings

    assert Settings.model_fields["link_connector_orgs"].default == ""
    assert "link_connector_orgs" in OWNER_ONLY_FLAGS
    assert "LINK_CONNECTOR_ORGS" in env_guard.PLATFORM_ENV_NAMES


def test_the_flag_reloads(monkeypatch) -> None:
    from gateway import flag_reload

    assert flag_reload.reloadable("LINK_CONNECTOR_ORGS")


def test_the_flag_readers(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "link_connector_orgs", "", raising=False)
    assert not cp.link_connector_any() and not cp.link_connector_allowed(ORG)
    monkeypatch.setattr(settings, "link_connector_orgs", f" {ORG.upper()} , other", raising=False)
    assert cp.link_connector_any() and cp.link_connector_allowed(ORG)
    assert not cp.link_connector_allowed(str(uuid.uuid4())) and not cp.link_connector_allowed(None)
    monkeypatch.setattr(settings, "link_connector_orgs", "*", raising=False)
    assert cp.link_connector_allowed(str(uuid.uuid4()))


# ── A fake of the one unbound session ───────────────────────────────────────


class _Row:
    def __init__(self, **kw: Any) -> None:
        self.__dict__.update(kw)


class _Result:
    def __init__(self, rows: list[_Row], scalar: Any = None) -> None:
        self._rows = rows
        self._scalar = scalar

    def scalar_one(self) -> Any:
        return self._scalar

    def scalar_one_or_none(self) -> Any:
        return self._scalar

    def one_or_none(self) -> Any:
        return self._rows[0] if self._rows else None

    def one(self) -> Any:
        return self._rows[0]

    def all(self) -> list[_Row]:
        return list(self._rows)


class _Session:
    def __init__(self, sql: list[str]) -> None:
        self.sql = sql

    async def execute(self, statement: Any, params: dict[str, Any] | None = None) -> _Result:
        text_ = str(statement)
        self.sql.append(text_)
        if "count(*)" in text_:
            return _Result([], scalar=0)
        if "INSERT INTO connector_pairing" in text_:
            return _Result([_Row(id=uuid.uuid4())])
        return _Result([])


@pytest.fixture
def fake_run(monkeypatch) -> Iterator[list[str]]:
    sql: list[str] = []

    async def _run(work: Any) -> Any:
        return await work(_Session(sql))

    monkeypatch.setattr(agent_tokens, "_run", _run)
    yield sql


async def test_the_start_runs_no_statement_on_organization(keys, fake_run) -> None:
    """Rule h: the start names no org, so it reads no organization row."""
    fields = cp.check_start(START_BODY)
    assert fields is not None
    started = await cp.start(fields, "203.0.113.7")
    assert started is not None
    assert fake_run, "the start ran no statement"
    for statement in fake_run:
        assert "organization" not in statement.lower(), statement
    assert cp.DEVICE_CODE_PATTERN.fullmatch(started.device_code)
    assert len(started.user_code) == 8
    assert "user_code" not in repr(started) and started.user_code not in repr(started)
    assert started.device_code not in repr(started)


async def test_a_start_with_no_key_writes_nothing(monkeypatch, fake_run) -> None:
    monkeypatch.setattr(get_settings(), "agent_edge_signing_key", "", raising=False)
    with pytest.raises(cp.PairingUnavailable):
        await cp.start(cp.check_start(START_BODY), "203.0.113.7")
    assert fake_run == []


async def test_no_log_line_holds_a_code(keys, fake_run) -> None:
    with structlog.testing.capture_logs() as logs:
        started = await cp.start(cp.check_start(START_BODY), "203.0.113.7")
        assert started is not None
        assert await cp.poll(started.device_code) == cp.EXPIRED
    text_ = repr(logs)
    for secret in (started.device_code, started.user_code,
                   agent_tokens.hash_token(started.device_code)):
        assert secret not in text_


@pytest.mark.parametrize("bad", ["", "x" * 42, "x" * 44, "mbt_" + "x" * 43, None, 7, "a b" * 15])
async def test_a_device_code_of_another_shape_is_expired_with_no_read(bad: Any, fake_run) -> None:
    assert await cp.poll(bad) == cp.EXPIRED
    assert fake_run == []


@pytest.mark.parametrize("bad", ["mbt_" + "x" * 43, "mlc_" + "x" * 42, "mlc_" + "x" * 44, "", None])
async def test_a_credential_of_another_shape_is_refused_with_no_read(bad: Any, fake_run) -> None:
    assert await cp.lookup_link_credential(bad) is None
    assert await cp.revoke_link_credential(bad, reason=cp.REVOKE_PROGRAM) is False
    assert await cp.revoke_link(bad, reason=cp.REVOKE_PROGRAM) is None
    assert fake_run == []


async def test_an_unknown_revoke_reason_raises_before_any_sql(fake_run) -> None:
    with pytest.raises(ValueError):
        await cp.revoke_link_credential("mlc_" + "x" * 43, reason="whim")
    with pytest.raises(ValueError):
        await cp.revoke_connection_credentials(object(), ORG, str(uuid.uuid4()), reason="whim")
    assert fake_run == []


# ── The global ceiling of starts (LNK-OPEN-ab, §3.8.12 row b) ───────────────


class _CountSession(_Session):
    """The fake session, with a set count of the starts of every source."""

    def __init__(self, sql: list[str], every: int, params: list[dict[str, Any]]) -> None:
        super().__init__(sql)
        self.every = every
        self.params = params

    async def execute(self, statement: Any, params: dict[str, Any] | None = None) -> _Result:
        self.params.append(dict(params or {}))
        if "start_window" in (params or {}):
            self.sql.append(str(statement))
            if "count(*)" in str(statement):
                return _Result([], scalar=self.every)
            return _Result([], scalar=1234)  # the retry of the ceiling
        return await super().execute(statement, params)


def _counted_run(monkeypatch, every: int) -> tuple[list[str], list[dict[str, Any]]]:
    sql: list[str] = []
    params: list[dict[str, Any]] = []
    monkeypatch.setattr(cp, "_ceiling_alert_at", None)

    async def _run(work: Any) -> Any:
        return await work(_CountSession(sql, every, params))

    monkeypatch.setattr(agent_tokens, "_run", _run)
    return sql, params


def test_the_alert_and_the_ceiling_are_the_owners_numbers_over_one_hour() -> None:
    """Row b: the owner chose alert at 2000 and refuse at 20000 (task 5797,
    answer 5211849a, 2026-12-09)."""
    assert cp.START_ALERT == 2000 and cp.START_CEILING == 20000
    assert cp.START_WINDOW_S == 3600
    assert cp.START_LIMIT < cp.START_ALERT < cp.START_CEILING


async def test_a_start_at_the_ceiling_is_refused_and_writes_no_row(keys, monkeypatch) -> None:
    sql, params = _counted_run(monkeypatch, cp.START_CEILING + 3)
    with structlog.testing.capture_logs() as logs, pytest.raises(cp.StartCeiling) as refused:
        await cp.start(cp.check_start(START_BODY), "203.0.113.7")
    assert refused.value.retry_after == 1234
    assert [p["over"] for p in params if "over" in p] == [3]
    assert not any("INSERT INTO connector_pairing" in s for s in sql), sql
    errors = [e for e in logs if e.get("event") == "connector_pair.start_ceiling"]
    assert len(errors) == 1 and errors[0]["refused"] is True
    assert errors[0]["starts"] == cp.START_CEILING + 3


async def test_the_start_that_reaches_the_alert_succeeds_with_one_error_line(keys,
                                                                             monkeypatch) -> None:
    _sql, params = _counted_run(monkeypatch, cp.START_ALERT - 1)
    with structlog.testing.capture_logs() as logs:
        assert await cp.start(cp.check_start(START_BODY), "203.0.113.7") is not None
    errors = [e for e in logs if e.get("event") == "connector_pair.start_ceiling"]
    assert len(errors) == 1 and errors[0]["log_level"] == "error"
    assert errors[0]["starts"] == cp.START_ALERT and errors[0]["refused"] is False
    assert not [p for p in params if "over" in p]


@pytest.mark.parametrize("every", [cp.START_ALERT, cp.START_ALERT + 500, cp.START_CEILING - 1])
async def test_a_start_between_the_alert_and_the_ceiling_succeeds(every: int, keys,
                                                                  monkeypatch) -> None:
    """Row b: the alert refuses nothing. Only the ceiling refuses."""
    sql, _params = _counted_run(monkeypatch, every)
    with structlog.testing.capture_logs() as logs:
        assert await cp.start(cp.check_start(START_BODY), "203.0.113.7") is not None
    assert any("INSERT INTO connector_pairing" in s for s in sql), sql
    errors = [e for e in logs if e.get("event") == "connector_pair.start_ceiling"]
    assert len(errors) == 1 and errors[0]["starts"] == every + 1


async def test_a_start_below_the_alert_writes_no_error_line(keys, monkeypatch) -> None:
    _counted_run(monkeypatch, cp.START_ALERT - 2)
    with structlog.testing.capture_logs() as logs:
        assert await cp.start(cp.check_start(START_BODY), "203.0.113.7") is not None
    assert not [e for e in logs if e.get("event") == "connector_pair.start_ceiling"]


async def test_the_global_lock_comes_after_the_lock_of_the_source(keys, monkeypatch) -> None:
    """One lock order for every start, so two starts never deadlock."""
    _, params = _counted_run(monkeypatch, 0)
    await cp.start(cp.check_start(START_BODY), "203.0.113.7")
    locks = [p["key"] for p in params if "key" in p]
    assert locks == ["connector-pair-start:203.0.113.7", "connector-pair-start-all"]


# ── The share of one org in the pause (LNK-OPEN-ab, §3.8.12 row a) ──────────


class _MissDb:
    def __init__(self, all_misses: int, org_misses: int) -> None:
        self.row = _Row(all_misses=all_misses, org_misses=org_misses)
        self.sql: list[tuple[str, dict[str, Any]]] = []

    async def execute(self, statement: Any, params: dict[str, Any] | None = None) -> _Result:
        self.sql.append((str(statement), dict(params or {})))
        return _Result([self.row], scalar=self.row.all_misses)


def test_the_share_is_one_named_constant_that_binds() -> None:
    """Review round 1: the lock of one org allows about 20 wrong codes an
    hour, so a share must be under that to bind."""
    hour_per_org = cp.MISS_LIMIT * (cp.PAUSE_WINDOW_S // cp.MISS_WINDOW_S)
    assert cp.ORG_PAUSE_SHARE == 10 and hour_per_org > cp.ORG_PAUSE_SHARE


@pytest.mark.parametrize(("org_misses", "logged"), [(0, 1), (9, 1), (10, 0), (80, 0)])
async def test_a_miss_crosses_the_pause_only_inside_the_share_of_its_org(
        org_misses: int, logged: int) -> None:
    db = _MissDb(cp.PAUSE_LIMIT, org_misses)
    with structlog.testing.capture_logs() as logs:
        await cp.record_miss(db, ORG)
    errors = [e for e in logs if e.get("event") == "connector_pair.paused"]
    assert len(errors) == logged, (org_misses, errors)


async def test_the_counts_of_the_pause_take_the_share_of_each_org() -> None:
    db = _MissDb(0, 0)
    await cp.record_miss(db, ORG)
    counted = [p for s, p in db.sql if "all_misses" in s]
    assert counted and counted[0]["org_share"] == cp.ORG_PAUSE_SHARE
    assert counted[0]["org"] == ORG
    gate_db = _MissDb(0, 0)
    gate_db.row = _Row(all_misses=0, org_misses=0, org_retry=None, pause_retry=None)
    assert await cp.gate(gate_db, ORG) is None
    [(statement, params)] = gate_db.sql
    assert params["org_share"] == cp.ORG_PAUSE_SHARE
    assert "PARTITION BY organization_id" in statement


# ── The edge routes ─────────────────────────────────────────────────────────


async def _edge(path: str, *, body: Any = None, content: bytes | None = None,
                headers: dict[str, str] | None = None) -> httpx.Response:
    from agent_edge.app import create_app

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()),
                                 base_url="http://edge.test") as client:
        if content is not None:
            return await client.post(path, content=content, headers=headers or {})
        return await client.post(path, json=body, headers=headers or {})


@pytest.mark.parametrize("path", ["/connectors/pair/start", "/connectors/pair/poll"])
async def test_an_empty_flag_answers_404_for_any_body(path: str, edge_on, flag_off) -> None:
    for kwargs in ({"body": START_BODY}, {"content": b"not json"}):
        res = await _edge(path, **kwargs)
        assert res.status_code == 404
        assert res.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("path", ["/connectors/pair/start", "/connectors/pair/poll"])
async def test_the_edge_refuses_a_bad_request(path: str, edge_on, flag_on, monkeypatch) -> None:
    async def _never(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the store ran")

    monkeypatch.setattr(cp, "start", _never)
    monkeypatch.setattr(cp, "poll", _never)
    cases = [
        (f"{path}?domain=example.com", {"content": b"{}", "headers": {"content-type": "application/json"}}, 400),
        (path, {"content": b'{"a": 1}', "headers": {"content-type": "text/plain"}}, 400),
        (path, {"content": b"not json", "headers": {"content-type": "application/json"}}, 400),
        (path, {"content": b"[1, 2]", "headers": {"content-type": "application/json"}}, 400),
        (path, {"content": b"{" + b" " * 4096 + b"}",
                "headers": {"content-type": "application/json"}}, 413),
    ]
    for url, kwargs, status in cases:
        res = await _edge(url, **kwargs)
        assert res.status_code == status, (url, res.text)
        assert res.json() == {"error": "invalid_request"}
        assert res.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("change", [{"kind": "busy"}, {"domain": "localhost"}, {"machine": ""}])
async def test_a_bad_start_field_is_400(change: dict[str, Any], edge_on, flag_on, keys,
                                        fake_run) -> None:
    res = await _edge("/connectors/pair/start", body={**START_BODY, **change})
    assert res.status_code == 400 and res.json() == {"error": "invalid_request"}
    assert res.headers["cache-control"] == "no-store"
    assert fake_run == []


async def test_the_start_answers_exactly_four_keys(edge_on, flag_on, keys, fake_run) -> None:
    res = await _edge("/connectors/pair/start", body=START_BODY)
    assert res.status_code == 200, res.text
    body = res.json()
    assert set(body) == {"device_code", "user_code", "expires_in", "interval"}
    assert body["expires_in"] == 600 and body["interval"] == 5
    assert res.headers["cache-control"] == "no-store"


async def test_a_start_with_no_key_is_503(edge_on, flag_on, monkeypatch, fake_run) -> None:
    monkeypatch.setattr(get_settings(), "agent_edge_signing_key", "", raising=False)
    res = await _edge("/connectors/pair/start", body=START_BODY)
    assert res.status_code == 503 and res.headers["cache-control"] == "no-store"


async def test_a_start_over_its_limit_is_429(edge_on, flag_on, monkeypatch) -> None:
    async def _limited(*_a: Any) -> None:
        return None

    monkeypatch.setattr(cp, "start", _limited)
    res = await _edge("/connectors/pair/start", body=START_BODY)
    assert res.status_code == 429 and res.headers["cache-control"] == "no-store"


async def test_a_start_over_the_ceiling_is_the_same_429(edge_on, flag_on, keys, monkeypatch) -> None:
    """Row b: the ceiling answers as the limit of one source does."""
    _counted_run(monkeypatch, cp.START_CEILING)
    res = await _edge("/connectors/pair/start", body=START_BODY)
    assert res.status_code == 429 and res.json() == {"error": "rate_limited"}
    assert res.headers["cache-control"] == "no-store" and res.headers["retry-after"] == "1234"


async def test_the_error_line_of_the_ceiling_is_once_in_ten_minutes(keys, monkeypatch) -> None:
    """Review round 1: each refill at the ceiling crosses it again. One
    process writes the line at most once in 10 minutes."""
    clock = [1000.0]
    monkeypatch.setattr(cp, "_monotonic", lambda: clock[0])
    _counted_run(monkeypatch, cp.START_ALERT - 1)
    with structlog.testing.capture_logs() as logs:
        for step in (0, 60, 539):
            clock[0] += step
            assert await cp.start(cp.check_start(START_BODY), "203.0.113.7") is not None
        first = len([e for e in logs if e.get("event") == "connector_pair.start_ceiling"])
        clock[0] += 1
        assert await cp.start(cp.check_start(START_BODY), "203.0.113.7") is not None
    errors = [e for e in logs if e.get("event") == "connector_pair.start_ceiling"]
    assert first == 1 and len(errors) == 2


@pytest.mark.parametrize("answer", [cp.PENDING, cp.SLOW_DOWN, cp.EXPIRED])
async def test_a_poll_answers_400_with_the_rfc_8628_code(answer: str, edge_on, flag_on,
                                                         monkeypatch) -> None:
    async def _poll(_code: Any) -> str:
        return answer

    monkeypatch.setattr(cp, "poll", _poll)
    res = await _edge("/connectors/pair/poll", body={"device_code": "x" * 43})
    assert res.status_code == 400 and res.json() == {"error": answer}
    assert res.headers["cache-control"] == "no-store"


async def test_a_poll_fault_that_is_not_an_outage_is_pending_never_5xx(
        edge_on, flag_on, monkeypatch) -> None:
    async def _poll(_code: Any) -> str:
        raise RuntimeError("a bug")

    monkeypatch.setattr(cp, "poll", _poll)
    res = await _edge("/connectors/pair/poll", body={"device_code": "x" * 43})
    assert res.status_code == 400 and res.json() == {"error": cp.PENDING}


async def test_a_poll_outage_is_503(edge_on, flag_on, monkeypatch) -> None:
    async def _poll(_code: Any) -> str:
        raise ConnectionRefusedError("down")

    monkeypatch.setattr(cp, "poll", _poll)
    res = await _edge("/connectors/pair/poll", body={"device_code": "x" * 43})
    assert res.status_code == 503 and res.headers["cache-control"] == "no-store"


def test_the_edge_module_reads_no_forwarded_address() -> None:
    from pathlib import Path

    src = (Path(__file__).resolve().parents[2] / "apps/services/agent_edge/agent_edge/"
           "connector_pairing.py").read_text(encoding="utf-8")
    import ast

    reads = [n.args[0].value for n in ast.walk(ast.parse(src))
             if isinstance(n, ast.Call) and n.args and isinstance(n.args[0], ast.Constant)
             and isinstance(n.args[0].value, str)
             and n.args[0].value.lower() in {"x-real-ip", "x-forwarded-for", "forwarded"}]
    assert reads == []
    assert "request.client.host" in src


# ── The console routes, with no database ────────────────────────────────────


def _user(*permissions: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(
        email="admin@lnk2.test", role=UserRole.EMPLOYEE,
        access=build_access(["feature:integrations", "integrations:manage", *permissions]),
        organization_id=ORG,
    )


async def _console(path: str, user: Any, *, body: Any = None,
                   content: bytes | None = None) -> httpx.Response:
    from acb_auth import get_current_user
    from fastapi import FastAPI
    from gateway.routes import integrations_connectors

    async def _caller() -> Any:
        return user

    app = FastAPI()
    app.include_router(integrations_connectors.router)
    app.dependency_overrides[get_current_user] = _caller
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://gateway.test") as client:
        if content is not None:
            return await client.post(path, content=content)
        return await client.post(path, json=body)


@pytest.fixture
def no_session(monkeypatch) -> None:
    from gateway.routes import integrations_connectors

    def _never(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("a session opened")

    monkeypatch.setattr(integrations_connectors, "tenant_session", _never)


APPROVE = {"user_code": "K7M2-P9QA", "name": "tally", "notice_version": cp.DATA_NOTICE_VERSION,
           "access": {"mode": "admins", "groups": [], "people": []}}


@pytest.mark.parametrize("path", ["/integrations/connectors/pair/lookup",
                                  "/integrations/connectors/pair/approve"])
async def test_the_console_routes_answer_404_off_the_flag(path: str, flag_off, no_session) -> None:
    for kwargs in ({"body": APPROVE}, {"content": b"not json"}):
        res = await _console(path, _user(), **kwargs)
        assert res.status_code == 404


@pytest.mark.parametrize("path", ["/integrations/connectors/pair/lookup",
                                  "/integrations/connectors/pair/approve"])
async def test_the_console_routes_need_integrations_manage(path: str, flag_on, no_session) -> None:
    from acb_auth import UserContext, UserRole, build_access

    member = UserContext(email="m@lnk2.test", role=UserRole.EMPLOYEE,
                         access=build_access(["feature:integrations"]), organization_id=ORG)
    res = await _console(path, member, body=APPROVE)
    assert res.status_code == 403


@pytest.mark.parametrize("code", ["K7M2-P9QU", "K7M2", "", None, 12345678])
@pytest.mark.parametrize("path", ["/integrations/connectors/pair/lookup",
                                  "/integrations/connectors/pair/approve"])
async def test_a_malformed_code_is_422_and_opens_no_session(path: str, code: Any, flag_on,
                                                            no_session) -> None:
    res = await _console(path, _user(), body={**APPROVE, "user_code": code})
    assert res.status_code == 422
    assert res.json()["detail"] == {"code": "malformed_code"}


@pytest.mark.parametrize(("change", "status", "code"), [
    ({"name": "Bad Name"}, 422, "bad_name"),
    ({"name": None}, 422, "bad_name"),
    ({"label": "x" * 101}, 422, "bad_label"),
    ({"access": None}, 422, "bad_access"),
    ({"notice_version": None}, 422, "notice_required"),
    ({"notice_version": "  "}, 422, "notice_required"),
    ({"confirm_other_domain": "yes"}, 422, "bad_confirm"),
    ({"access": {"mode": "chosen", "groups": [], "people": ["a@lnk2.test"]}}, 403,
     "access_manage_needed"),
])
async def test_the_approve_checks_its_body_before_any_session(change: dict[str, Any], status: int,
                                                              code: str, flag_on,
                                                              no_session) -> None:
    res = await _console("/integrations/connectors/pair/approve", _user(), body={**APPROVE, **change})
    assert res.status_code == status, res.text
    assert res.json()["detail"]["code"] == code


async def test_an_access_rule_of_another_shape_is_422(flag_on, no_session) -> None:
    res = await _console("/integrations/connectors/pair/approve", _user(),
                         body={**APPROVE, "access": {"mode": "org"}})
    assert res.status_code == 422


async def test_the_approve_body_is_read_after_the_gates(flag_off, no_session) -> None:
    """FastAPI parses a declared body before the dependencies, and its 422
    echoes the input. The routes declare none."""
    from gateway.routes import integrations_connectors

    for route in integrations_connectors.router.routes:
        assert not getattr(route, "body_field", None), route.path


# ── Repair round 1 ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("stored", ["", None, "   ", "."])
def test_an_org_with_no_domain_never_matches(stored: Any) -> None:
    """LNK-Q1: an org with no domain always asks the admin to confirm again."""
    for typed in ("example.com", "", "."):
        assert cp.domain_matches(typed, cp.normalise_domain(stored)) is False


def test_a_domain_matches_only_its_own_org_domain() -> None:
    assert cp.domain_matches("Example.COM.", "example.com") is True
    assert cp.domain_matches("example.com", "other.example") is False


def test_the_repr_of_a_pairing_holds_no_credential_and_no_code() -> None:
    credential = "mlc_" + "C" * 43
    paired = cp.Paired(credential=credential, connector_id=str(uuid.uuid4()),
                       company_name="Acme")
    assert credential not in repr(paired) and "credential=" not in repr(paired)
    started = cp.Started(device_code="D" * 43, user_code="K7M2P9QA", expires_in=600,
                         interval=5, pairing_id=str(uuid.uuid4()))
    assert "D" * 43 not in repr(started) and "K7M2P9QA" not in repr(started)


async def test_a_streamed_body_over_the_cap_is_413_with_no_length(edge_on, flag_on,
                                                                  monkeypatch) -> None:
    """A chunked body carries no Content-Length, so only the capped read
    stops it. The store never runs."""
    async def _never(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the store ran")

    monkeypatch.setattr(cp, "start", _never)
    monkeypatch.setattr(cp, "poll", _never)
    seen: list[dict[str, str]] = []

    async def _chunks() -> Any:
        yield b'{"device_code": "'
        for _ in range(5):
            yield b"x" * 1000
        yield b'"}'

    from agent_edge.app import create_app

    async def _record(request: httpx.Request) -> None:
        seen.append(dict(request.headers))

    for path in ("/connectors/pair/start", "/connectors/pair/poll"):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()),
                                     base_url="http://edge.test",
                                     event_hooks={"request": [_record]}) as client:
            res = await client.post(path, content=_chunks(),
                                    headers={"content-type": "application/json"})
        assert res.status_code == 413, (path, res.text)
        assert res.json() == {"error": "invalid_request"}
        assert res.headers["cache-control"] == "no-store"
    assert seen and all("content-length" not in h for h in seen)


async def test_the_gate_reads_the_count_and_the_end_of_a_pause_in_one_statement() -> None:
    """Repair round 2: a second statement would read a later snapshot, so a
    miss between the two could make ``Retry-After`` read short."""
    sql: list[str] = []

    class _Gate:
        async def execute(self, statement: Any, params: dict[str, Any] | None = None) -> _Result:
            sql.append(str(statement))
            return _Result([_Row(all_misses=203, org_misses=0, org_retry=None, pause_retry=600,
                                 org_pause_misses=1, org_pause_retry=3000)])

    gate = await cp.gate(_Gate(), ORG)
    assert gate == cp.Gate(cp.PAUSED, 600)
    assert len(sql) == 1 and "pause_retry" in sql[0] and "all_misses" in sql[0]
    assert "org_pause_misses" in sql[0] and "org_pause_retry" in sql[0]


class _OneRow:
    """A session that answers the one gate statement with *row*, and counts
    the statements."""

    def __init__(self, **row: Any) -> None:
        self.row = row
        self.sql: list[str] = []

    async def execute(self, statement: Any, params: dict[str, Any] | None = None) -> _Result:
        self.sql.append(str(statement))
        return _Result([_Row(**self.row)])


async def test_the_pause_passes_an_org_with_no_miss_in_the_window() -> None:
    """LCJ-10: 203 misses of other orgs do not pause an org with none."""
    db = _OneRow(all_misses=203, org_misses=0, org_retry=None, pause_retry=600,
                 org_pause_misses=0, org_pause_retry=None)
    assert await cp.gate(db, ORG) is None
    assert len(db.sql) == 1


async def test_the_pause_takes_an_org_with_one_miss_until_the_earlier_end() -> None:
    """LCJ-10: one miss in the window pauses the org. The pause ends at the
    earlier of the two times: the rolling count, or the org's newest miss."""
    db = _OneRow(all_misses=203, org_misses=1, org_retry=800, pause_retry=2400,
                 org_pause_misses=1, org_pause_retry=600)
    assert await cp.gate(db, ORG) == cp.Gate(cp.PAUSED, 600)
    assert len(db.sql) == 1
    db = _OneRow(all_misses=200, org_misses=1, org_retry=800, pause_retry=None,
                 org_pause_misses=1, org_pause_retry=600)
    assert await cp.gate(db, ORG) is None


# ── The Business Central kind (BC-OP-4a, §3.8.15) ───────────────────────────


def test_the_bc_kind_is_a_known_kind() -> None:
    assert cp.BC_KIND == "business-central"
    assert cp.CONNECTOR_KINDS == ("tally", "business-central")
    assert cp.check_start({**START_BODY, "kind": "business-central"}) is not None
    assert cp.check_start({**START_BODY, "kind": "Business-Central"}) is None


def test_the_bc_flag_is_empty_by_default_owner_only_and_reloads() -> None:
    from acb_common import env_guard
    from acb_common.flag_registry import OWNER_ONLY_FLAGS
    from acb_common.settings import Settings
    from gateway import flag_reload

    assert Settings.model_fields["bc_connector_orgs"].default == ""
    assert "bc_connector_orgs" in OWNER_ONLY_FLAGS
    assert "BC_CONNECTOR_ORGS" in env_guard.PLATFORM_ENV_NAMES
    assert flag_reload.reloadable("BC_CONNECTOR_ORGS")


def test_the_bc_flag_reader(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "bc_connector_orgs", "", raising=False)
    assert not cp.bc_connector_allowed(ORG)
    monkeypatch.setattr(settings, "bc_connector_orgs", f" {ORG.upper()} , other", raising=False)
    assert cp.bc_connector_allowed(ORG)
    assert not cp.bc_connector_allowed(str(uuid.uuid4())) and not cp.bc_connector_allowed(None)
    monkeypatch.setattr(settings, "bc_connector_orgs", "*", raising=False)
    assert cp.bc_connector_allowed(str(uuid.uuid4()))


@pytest.mark.parametrize(("kind", "flag", "allowed"), [
    ("tally", "", True),
    ("tally", "*", True),
    ("", "", True),
    (None, "", True),
    ("business-central", "", False),
    (" Business-Central ", "", False),
    ("business-central", "other-org", False),
    ("business-central", "ORG", True),
    ("business-central", "*", True),
])
def test_the_kind_gate_closes_only_the_bc_kind_off_the_flag(
        kind: Any, flag: str, allowed: bool, monkeypatch) -> None:
    flag = ORG if flag == "ORG" else flag
    monkeypatch.setattr(get_settings(), "bc_connector_orgs", flag, raising=False)
    assert cp.connector_kind_allowed(kind, ORG) is allowed


@pytest.fixture
def fake_pairing(monkeypatch) -> dict[str, Any]:
    """The tenant session and the pairing calls of the two console routes,
    with no database. ``state["kind"]`` is the kind of the found record."""
    import contextlib
    from datetime import UTC, datetime

    from gateway.routes import integrations_connectors as routes

    state: dict[str, Any] = {"kind": "business-central", "misses": 0, "approved": 0}

    @contextlib.asynccontextmanager
    async def _session(org: str):
        assert org == ORG
        yield object()

    async def _none(*_a: Any, **_k: Any) -> None:
        return None

    async def _find(_db: Any, _code: str) -> cp.Pending:
        now = datetime.now(UTC)
        return cp.Pending(id="p1", kind=state["kind"], machine="OFFICE-PC", version="0.1.0",
                          domain="example.com", source_addr="203.0.113.7",
                          started_at=now, expires_at=now)

    async def _miss(*_a: Any) -> None:
        state["misses"] += 1

    async def _approve(*_a: Any) -> bool:
        state["approved"] += 1
        return False

    async def _domain(*_a: Any) -> str:
        return "example.com"

    monkeypatch.setattr(routes, "tenant_session", _session)
    monkeypatch.setattr(cp, "lock_org", _none)
    monkeypatch.setattr(cp, "gate", _none)
    monkeypatch.setattr(cp, "find_pending", _find)
    monkeypatch.setattr(cp, "record_miss", _miss)
    monkeypatch.setattr(cp, "approve", _approve)
    monkeypatch.setattr(cp, "org_domain", _domain)
    return state


@pytest.mark.parametrize("path", ["/integrations/connectors/pair/lookup",
                                  "/integrations/connectors/pair/approve"])
async def test_a_bc_record_off_the_bc_flag_is_404_with_no_miss(
        path: str, flag_on, fake_pairing, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "bc_connector_orgs", "", raising=False)
    res = await _console(path, _user(), body=APPROVE)
    assert res.status_code == 404 and res.json() == {"detail": "Not Found"}
    assert fake_pairing["misses"] == 0 and fake_pairing["approved"] == 0


async def test_a_bc_record_on_the_bc_flag_passes_the_lookup(flag_on, fake_pairing,
                                                            monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "bc_connector_orgs", ORG, raising=False)
    res = await _console("/integrations/connectors/pair/lookup", _user(), body=APPROVE)
    assert res.status_code == 200 and res.json()["kind"] == "business-central"
    assert fake_pairing["misses"] == 0


async def test_a_tally_record_off_the_bc_flag_still_passes(flag_on, fake_pairing,
                                                           monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "bc_connector_orgs", "", raising=False)
    fake_pairing["kind"] = "tally"
    res = await _console("/integrations/connectors/pair/lookup", _user(), body=APPROVE)
    assert res.status_code == 200 and res.json()["kind"] == "tally"
    # The approve passes the kind gate and reaches the conditional update,
    # which the fake refuses as taken. That is the wrong-code miss.
    res = await _console("/integrations/connectors/pair/approve", _user(), body=APPROVE)
    assert res.status_code == 422 and res.json()["detail"] == {"code": "wrong_code"}
    assert fake_pairing["approved"] == 1 and fake_pairing["misses"] == 1
