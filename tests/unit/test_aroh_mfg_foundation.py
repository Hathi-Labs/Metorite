"""AROH-DEMO S0 (task 6279): the foundation of the Kaveri demo seed.

Pure unit tests, plus one R8 case on a real Postgres clone that skips when
TENANT_LADDER_DATABASE_URL is unset.
"""

from __future__ import annotations

import argparse
import dataclasses
import re
import uuid
from collections import Counter
from contextlib import contextmanager
from datetime import date, timedelta
from types import SimpleNamespace
from typing import ClassVar

import pytest

from scripts.demo_seed.aroh_mfg import ctx as ctx_mod
from scripts.demo_seed.aroh_mfg import guard, run, world
from scripts.demo_seed.aroh_mfg.ctx import Ctx, monday_of, sid

# ── Fakes ────────────────────────────────────────────────────────────────


class FakeResult:
    def __init__(self, rows):
        self.rows = list(rows)

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class FakeConn:
    """Answers each statement by the first matching substring of ``answers``."""

    def __init__(self, answers=None):
        self.answers = answers or {}
        self.calls = []

    def execute(self, sql, params=None):
        self.calls.append((sql, params))
        for needle, rows in self.answers.items():
            if needle in sql:
                return FakeResult(rows)
        return FakeResult([])

    def close(self):
        pass

    @contextmanager
    def transaction(self):
        yield


def _writes(conn):
    return [s for s, _ in conn.calls
            if re.match(r"\s*(INSERT|UPDATE|DELETE)", s) or "provision_organization" in s]


GOOD_ENV = {
    "DEMO_DATABASE_URL": "postgresql://acb:pw@127.0.0.1:15432/acb_tenant?sslmode=require",
    "DEMO_GATEWAY_URL": "http://127.0.0.1:8080",
    "AROH_DEMO_STACK": "aroh-app-test",
    "APP_URL": "https://app.34-1-2-3.sslip.io",
    "EMAIL_OTP_FROM": "no-reply@34-1-2-3.sslip.io",
}
GOOD_ORGS = {
    "WHERE slug = ANY": [("default",), ("northwind-demo",)],
    "lower(coalesce(domain": [("default", "kiteandco.example"),
                              ("northwind-demo", "northwind.example")],
}


def ok_health(_url):
    return {"status": "ok", "env": "staging"}


# ── guard ────────────────────────────────────────────────────────────────


def test_guard_passes_a_good_test_stack():
    guard.check(GOOD_ENV, FakeConn(GOOD_ORGS), health=ok_health)


@pytest.mark.parametrize("key,url", [
    ("DEMO_DATABASE_URL", "postgresql://acb:pw@10.20.0.3:5432/acb_tenant"),
    ("DEMO_DATABASE_URL", "postgresql+psycopg://acb:pw@db.internal/acb"),
    ("DEMO_GATEWAY_URL", "https://api.example.org"),
    ("DEMO_GATEWAY_URL", "http://10.0.0.5:8080"),
])
def test_guard_refuses_a_remote_database_or_gateway(key, url):
    env = {**GOOD_ENV, key: url}
    with pytest.raises(guard.GuardRefused, match="not on loopback"):
        guard.check_loopback(env)


def test_guard_refuses_the_container_host_even_for_local():
    env = {**GOOD_ENV, "DEV_UP_IN_CONTAINER": "1",
           "DEMO_DATABASE_URL": "postgresql://acb:acb@host.docker.internal:5436/acb"}
    with pytest.raises(guard.GuardRefused, match="not on loopback"):
        guard.check_loopback(env)
    with pytest.raises(guard.GuardRefused, match="not on loopback"):
        guard.check_env(env, local=True, health=ok_health)


def test_check_loopback_has_no_local_parameter():
    import inspect

    assert list(inspect.signature(guard.check_loopback).parameters) == ["env"]


# Fix round 2, item 3: a host element is compared RAW.
@pytest.mark.parametrize("env", [
    pytest.param({"PGHOST": "localhost "}, id="PGHOST-trailing-space"),
    pytest.param({"PGHOST": " 127.0.0.1"}, id="PGHOST-leading-space"),
    pytest.param({"PGHOSTADDR": "127.0.0.1, ::1"}, id="PGHOSTADDR-space-after-comma"),
    pytest.param({"DEMO_DATABASE_URL": "host='localhost ' dbname=acb"}, id="dsn-trailing-space"),
    pytest.param({"DEMO_DATABASE_URL": "host=' 127.0.0.1' dbname=acb"}, id="dsn-leading-space"),
])
def test_guard_refuses_a_host_with_whitespace(env):
    with pytest.raises(guard.GuardRefused, match="not on loopback"):
        guard.check_loopback({**GOOD_ENV, **env})


# Fix round 1, item 1: one named case for each bypass.
_DSN_BYPASSES = [
    pytest.param("postgresql://acb@127.0.0.1/db?host=evil.com", id="query-host"),
    pytest.param("postgresql://acb@127.0.0.1/db?hostaddr=10.0.0.5", id="query-hostaddr"),
    pytest.param("postgresql://acb@127.0.0.1,evil.com/db", id="multi-host-netloc-one-remote"),
    pytest.param("postgresql://acb@127.0.0.1/db?host=127.0.0.1,db.example.org",
                 id="multi-host-query-one-remote"),
    pytest.param("postgresql://acb@127.0.0.1/db?hostaddr=127.0.0.1,10.0.0.5",
                 id="multi-hostaddr-one-remote"),
    pytest.param("postgresql://acb@127.0.0.1/db?host=127.0.0.1,", id="empty-element-is-socket"),
    pytest.param("host=/var/run/postgresql dbname=acb", id="socket-path-keyword"),
    pytest.param("postgresql://acb@127.0.0.1/db?host=/var/run/postgresql",
                 id="socket-path-query"),
    pytest.param("postgresql://acb@%2Fvar%2Frun%2Fpostgresql/db", id="socket-path-netloc"),
    pytest.param("postgresql://acb@127.0.0.2/db", id="127.0.0.2"),
    pytest.param("postgresql://acb@127.9.8.7/db", id="other-127-address"),
    pytest.param("postgresql://acb@localhost./db", id="localhost-trailing-dot"),
    pytest.param("postgresql://acb@127.0.0.1/db?service=prod", id="query-service"),
    pytest.param("service=prod dbname=acb", id="keyword-service"),
    pytest.param("postgresql://acb@/db", id="no-host"),
    pytest.param("host=10.1.2.3 dbname=acb", id="keyword-remote-host"),
    pytest.param("not a dsn ===", id="unparsable"),
]


@pytest.mark.parametrize("dsn", _DSN_BYPASSES)
def test_guard_refuses_a_dsn_that_libpq_sends_elsewhere(dsn):
    with pytest.raises(guard.GuardRefused):
        guard.check_loopback({**GOOD_ENV, "DEMO_DATABASE_URL": dsn})


@pytest.mark.parametrize("dsn", [
    pytest.param("postgresql://acb:pw@127.0.0.1:15432/acb?sslmode=require", id="test-vm-8b"),
    pytest.param("postgresql://acb:acb@127.0.0.1:5436/acb_dev", id="dev-up"),
    pytest.param("postgresql+psycopg://acb@localhost/db", id="sqlalchemy-localhost"),
    pytest.param("postgresql://acb@[::1]:5432/db", id="ipv6-loopback"),
    pytest.param("postgresql://acb@localhost/db?hostaddr=127.0.0.1", id="host-and-hostaddr"),
    pytest.param("postgresql://acb@127.0.0.1,localhost/db", id="two-allowed-hosts"),
])
def test_guard_passes_an_allowed_dsn(dsn):
    guard.check_loopback({**GOOD_ENV, "DEMO_DATABASE_URL": dsn})


@pytest.mark.parametrize("key,value", [
    pytest.param("PGHOST", "evil.com", id="PGHOST-remote"),
    pytest.param("PGHOST", "127.0.0.1,evil.com", id="PGHOST-multi-one-remote"),
    pytest.param("PGHOST", "/var/run/postgresql", id="PGHOST-socket"),
    pytest.param("PGHOST", "127.0.0.2", id="PGHOST-127.0.0.2"),
    pytest.param("PGHOSTADDR", "10.0.0.5", id="PGHOSTADDR-remote"),
    pytest.param("PGHOSTADDR", "127.0.0.1,10.0.0.5", id="PGHOSTADDR-multi-one-remote"),
    pytest.param("PGSERVICE", "prod", id="PGSERVICE"),
])
def test_guard_refuses_a_remote_libpq_env(key, value):
    with pytest.raises(guard.GuardRefused, match=key):
        guard.check_loopback({**GOOD_ENV, key: value})


def test_guard_passes_an_allowed_libpq_env():
    guard.check_loopback({**GOOD_ENV, "PGHOST": "localhost", "PGHOSTADDR": "127.0.0.1"})
    guard.check_loopback({**GOOD_ENV, "PGHOST": "", "PGSERVICE": ""})


@pytest.mark.parametrize("url", [
    pytest.param("http://127.0.0.2:8080", id="gateway-127.0.0.2"),
    pytest.param("http://host.docker.internal:8080", id="gateway-container-host"),
    pytest.param("http://localhost.:8080", id="gateway-localhost-dot"),
])
def test_guard_refuses_a_gateway_outside_the_allow_list(url):
    with pytest.raises(guard.GuardRefused, match="gateway"):
        guard.check_loopback({**GOOD_ENV, "DEMO_GATEWAY_URL": url})


@pytest.mark.parametrize("url", ["http://127.0.0.1:8080", "http://localhost:8011",
                                 "http://[::1]:8011"])
def test_guard_passes_an_allowed_gateway(url):
    guard.check_loopback({**GOOD_ENV, "DEMO_GATEWAY_URL": url})


@pytest.mark.parametrize("value", [None, "", "aroh-prod", "aroh-app-test "])
def test_guard_refuses_a_wrong_stack_name(value):
    env = {k: v for k, v in GOOD_ENV.items() if k != "AROH_DEMO_STACK"}
    if value is not None:
        env["AROH_DEMO_STACK"] = value
    with pytest.raises(guard.GuardRefused, match="AROH_DEMO_STACK"):
        guard.check_stack(env)
    guard.check_stack(env, local=True)


def test_guard_refuses_acb_env_prod():
    with pytest.raises(guard.GuardRefused, match="ACB_ENV is prod"):
        guard.check_gateway_env({**GOOD_ENV, "ACB_ENV": "prod"}, ok_health)


@pytest.mark.parametrize("body", [{"env": "prod"}, {"env": "PROD"}, {"env": ""}, {}, None])
def test_guard_refuses_a_prod_or_unnamed_gateway(body):
    with pytest.raises(guard.GuardRefused):
        guard.check_gateway_env(GOOD_ENV, lambda _u: body)


def test_guard_refuses_an_unreachable_gateway():
    def boom(_url):
        raise OSError("connection refused")
    with pytest.raises(guard.GuardRefused, match="cannot read"):
        guard.check_gateway_env(GOOD_ENV, boom)


@pytest.mark.parametrize("env_name", ["dev", "staging"])
def test_guard_passes_a_dev_or_staging_gateway(env_name):
    guard.check_gateway_env(GOOD_ENV, lambda _u: {"env": env_name})


@pytest.mark.parametrize("rows", [[], [("default",)], [("northwind-demo",)]])
def test_guard_refuses_a_stack_without_both_seed_orgs(rows):
    with pytest.raises(guard.GuardRefused, match="missing"):
        guard.check_seed_orgs(FakeConn({"WHERE slug = ANY": rows}))


@pytest.mark.parametrize("domain", ["dewin.in", "FRACKTAL.IN", "metorite.com",
                                    "ops.metorite.com", "dewin.in."])
def test_guard_refuses_an_org_with_a_real_domain(domain):
    conn = FakeConn({"lower(coalesce(domain": [("default", "kiteandco.example"),
                                               ("acme", domain.lower())]})
    with pytest.raises(guard.GuardRefused, match="real domain"):
        guard.check_no_real_domains(conn)


def test_guard_passes_a_lookalike_domain():
    guard.check_no_real_domains(FakeConn({"lower(coalesce(domain": [
        ("x", "notmetorite.com.example"), ("y", "dewin.in.example"), ("z", "")]}))


_REFUSE_VALUES = [
    "https://app.aroh.si", "https://api.aroh.si/version", "operator.aroh.si",
    "https://metorite.com/x", "http://app.metorite.com", "a,https://mcp.aroh.si",
    pytest.param("app.aroh.si/x", id="schemeless-host-path"),
    pytest.param("app.aroh.si:443", id="schemeless-host-port"),
    pytest.param("app.aroh.si", id="schemeless-bare-host"),
    pytest.param("app.aroh.si.", id="schemeless-trailing-dot"),
    pytest.param("//app.aroh.si/x", id="scheme-relative"),
    pytest.param("https://metorite.com./x", id="url-trailing-dot"),
    pytest.param("APP.AROH.SI:443/login", id="schemeless-upper-case-port-path"),
    pytest.param("x https://user@api.aroh.si/v", id="url-with-userinfo-in-list"),
    # Fix round 2, item 1: a host wrapped in other text.
    pytest.param("'https://app.aroh.si'", id="single-quoted"),
    pytest.param('"https://app.aroh.si/x"', id="double-quoted-url"),
    pytest.param('"app.aroh.si"', id="double-quoted-host"),
    pytest.param("(https://app.aroh.si)", id="parentheses"),
    pytest.param("<https://app.aroh.si>", id="angle-brackets"),
    pytest.param("url=https://app.aroh.si", id="key-equals-url"),
    pytest.param("X=app.aroh.si", id="key-equals-host"),
    pytest.param("host=db.aroh.si", id="libpq-keyword-host"),
    pytest.param('{"u":"https://app.aroh.si"}', id="json"),
    pytest.param("https://app.aroh.si\\@x.com", id="backslash-userinfo-trick"),
    pytest.param("https:app.aroh.si", id="scheme-no-slashes"),
    pytest.param("https:/app.aroh.si", id="scheme-one-slash"),
    pytest.param("u:p@db.aroh.si:5432/x", id="schemeless-userinfo"),
    pytest.param("\uff4detorite.com", id="fullwidth-letter"),
    pytest.param("app.aroh.si\u3002", id="ideographic-full-stop"),
    pytest.param("app\uff0earoh\uff0esi", id="fullwidth-full-stop"),
    pytest.param("app\uff61aroh.si", id="halfwidth-ideographic-full-stop"),
    pytest.param("app%2Earoh.si", id="percent-encoded-dot"),
    pytest.param("https://app.aroh.si", id="exact-prod-url"),
    pytest.param("mailto:ops@aroh.si", id="email-with-colon"),
    pytest.param("ops@aroh.si/x", id="email-with-slash"),
]


@pytest.mark.parametrize("value", _REFUSE_VALUES)
def test_guard_refuses_a_production_url_in_env(value):
    with pytest.raises(guard.GuardRefused, match="production host"):
        guard.check_env_urls({**GOOD_ENV, "SOME_URL": value})


_PASS_VALUES = [
    "someone@metorite.com", "user@aroh.si", "https://app.34-1-2-3.sslip.io", "https://aroh.si.example",
    "3.12", "plain text", "notaroh.si", "xaroh.si", "https://notmetorite.com/x",
    "aroh.sixty.example", "metorite.community.example",
]


@pytest.mark.parametrize("value", _PASS_VALUES)
def test_guard_passes_a_safe_env_value(value):
    guard.check_env_urls({**GOOD_ENV, "SOME_VALUE": value})


# ── S0b (task 6289): guard hardening ─────────────────────────────────────

# 1. A value that is more than one plain email address is scanned.
@pytest.mark.parametrize("value", [
    pytest.param("x@y.com;aroh.si", id="email-semicolon-host"),
    pytest.param("x@y.com,aroh.si", id="email-comma-host"),
    pytest.param("x@aroh.si;foo", id="email-domain-semicolon"),
    pytest.param("x@y.com\\aroh.si", id="email-backslash-host"),
    pytest.param("x;y@aroh.si", id="local-part-semicolon"),
    pytest.param("x@y.com aroh.si", id="email-space-host"),
])
def test_guard_scans_a_value_that_is_not_one_plain_email(value):
    with pytest.raises(guard.GuardRefused, match="production host"):
        guard.check_env_urls({**GOOD_ENV, "SOME_VALUE": value})


@pytest.mark.parametrize("value", [
    "a@aroh.si", "someone@metorite.com", " first.last+tag@ops.aroh.si ",
    pytest.param("a%2540aroh.si", id="double-encoded-at-is-one-email"),
])
def test_guard_passes_one_plain_email(value):
    guard.check_env_urls({**GOOD_ENV, "SOME_VALUE": value})


# 2. The scan is linear, and a value over 64 KiB refuses.
@pytest.mark.parametrize("value", [
    pytest.param("a." * 4000, id="dotted-run"),
    pytest.param("。a" * 60000, id="ideographic-dotted-run"),
    pytest.param("a.a.metorite.co" * 8000, id="near-miss-suffix-run"),
])
def test_prod_host_scan_is_linear(value):
    import time

    t0 = time.perf_counter()
    assert guard.prod_hosts(value) == []
    assert time.perf_counter() - t0 < 2.0


# The pipeline before S0b (main 93ceeb767e), kept here as the reference.
_OLD_PROD_HOST = re.compile(
    r"(?<![a-z0-9-])(?:[a-z0-9-]+\.)*(?:aroh\.si|metorite\.com)(?!\.?[a-z0-9-])")
_OLD_ONE_EMAIL = re.compile(r"^[^\s:/@]+@[^\s:/@]+$")


def _old_refuses(value: str) -> bool:
    import unicodedata
    from urllib.parse import unquote

    v = unicodedata.normalize("NFKC", value)
    v = unicodedata.normalize("NFKC", unquote(v))
    v = v.lower().translate(guard._IDEOGRAPHIC_DOTS)
    if _OLD_ONE_EMAIL.match(v.strip()):
        return False
    return bool(_OLD_PROD_HOST.search(v))


def _raw(value):
    return value if isinstance(value, str) else value.values[0]


_CF_JOINED = [
    pytest.param("x\u2060aroh.si", id="word-joiner-after-letter"),
    pytest.param("https://evil\u200baroh.si/", id="zero-width-space-after-letter"),
    pytest.param("a\ufeffmetorite.com", id="bom-after-letter"),
    pytest.param("x%E2%81%A0aroh.si", id="percent-encoded-word-joiner"),
]

_EDGE_VALUES = [
    "x-app.aroh.si", "..aroh.si", "-aroh.si", "a_aroh.si", "app.aroh.si-",
    "app.aroh.si.x", "app.aroh.si..", "aroh.si.aroh.si", "aroh\u200b.si",
    "x\u00adaroh.si", "x\u200caroh.si", "x\u200daroh.si",
]


@pytest.mark.parametrize("value", [*_REFUSE_VALUES, *_PASS_VALUES, *_EDGE_VALUES])
def test_prod_host_decision_matches_the_old_pattern(value):
    v = guard.normalise(_raw(value))
    assert bool(guard._PROD_HOST.search(v)) == bool(_OLD_PROD_HOST.search(v))


@pytest.mark.parametrize("value", [*_REFUSE_VALUES, *_PASS_VALUES, *_EDGE_VALUES, *_CF_JOINED])
def test_guard_still_refuses_what_the_old_guard_refused(value):
    value = _raw(value)
    if _old_refuses(value):
        with pytest.raises(guard.GuardRefused, match="production host"):
            guard.check_env_urls({**GOOD_ENV, "SOME_URL": value})


@pytest.mark.parametrize("value", [*_CF_JOINED, pytest.param("aroh\u200b.si", id="zws-in-suffix")])
def test_guard_refuses_a_cf_joined_production_host(value):
    with pytest.raises(guard.GuardRefused, match="production host"):
        guard.check_env_urls({**GOOD_ENV, "SOME_URL": value})


def test_prod_host_names_the_whole_host():
    assert guard.prod_hosts("x https://api.ops.aroh.si/v") == ["api.ops.aroh.si"]


def test_guard_refuses_an_env_value_over_64_kib():
    with pytest.raises(guard.GuardRefused, match="SOME_VALUE is 65537 bytes"):
        guard.check_env_urls({**GOOD_ENV, "SOME_VALUE": "a" * (64 * 1024 + 1)})
    guard.check_env_urls({**GOOD_ENV, "SOME_VALUE": "a" * (64 * 1024)})


# 3. Invisible characters and nested percent-encoding do not hide a host.
@pytest.mark.parametrize("value", [
    pytest.param("ar­oh.si", id="soft-hyphen"),
    pytest.param("app.aro​h.si", id="zero-width-space"),
    pytest.param("app.aroh‌.si", id="zero-width-non-joiner"),
    pytest.param("app.aroh.s‍i", id="zero-width-joiner"),
    pytest.param("a⁠roh.si", id="word-joiner"),
    pytest.param("﻿aroh.si", id="byte-order-mark"),
    pytest.param("app%252Earoh.si", id="double-percent-encoded-dot"),
    pytest.param("app%252525252Earoh.si", id="five-times-encoded-dot"),
])
def test_guard_refuses_a_hidden_production_host(value):
    with pytest.raises(guard.GuardRefused, match="production host"):
        guard.check_env_urls({**GOOD_ENV, "SOME_URL": value})


def test_guard_refuses_a_value_that_never_stops_decoding():
    with pytest.raises(guard.GuardRefused, match=r"SOME_URL: .*more than 5 percent-decode rounds"):
        guard.check_env_urls({**GOOD_ENV, "SOME_URL": "app%25252525252Earoh.si"})


# ── world ────────────────────────────────────────────────────────────────

MEMBERS = (world.OWNER, *world.PEOPLE)


def test_world_volume():
    assert len(world.PEOPLE) >= 55
    assert len(world.CUSTOMERS) >= 35
    assert len(world.SUPPLIERS) >= 12
    assert len(world.PRODUCTS) >= 25
    assert len(world.DEALS) >= 110
    assert {d.stage for d in world.DEALS} == {s.name for s in world.STAGES}
    assert all(1 <= len(c.contacts) <= 3 for c in world.CUSTOMERS)
    assert sum(c.hero for c in world.CUSTOMERS) in (3, 4)


def test_world_emails_are_unique_and_fictional():
    emails = [e.lower() for e in world.all_emails()]
    assert len(emails) == len(set(emails))
    for e in emails:
        if e == world.OWNER.email:
            continue
        assert e.endswith(".example"), e
    assert world.OWNER.email == "ishaan.pilar@dewin.in"
    assert all(p.email.endswith("@kaveri.example") for p in world.PEOPLE)
    for org in (*world.CUSTOMERS, *world.SUPPLIERS):
        assert org.domain.endswith(".example")
        assert all(c.email.endswith("@" + org.domain) for c in org.contacts)


def test_world_member_phones_are_unique_and_fake():
    phones = [p.phone for p in MEMBERS]
    assert len(phones) == len(set(phones))
    pat = re.compile(r"^\+91 98000 000\d\d$")
    for c in world.all_contacts():
        assert pat.match(c.phone), c
    assert all(pat.match(p) for p in phones)
    assert all(p.phone not in set(phones) for p in world.all_contacts())


def test_world_keys_are_unique():
    for items, attr in ((MEMBERS, "key"), (world.CUSTOMERS, "key"),
                        (world.SUPPLIERS, "key"), (world.PRODUCTS, "sku"),
                        (world.DEALS, "key"), (world.PROJECTS, "key"),
                        (world.STORYLINES, "key"), (world.all_contacts(), "key")):
        keys = [getattr(x, attr) for x in items]
        assert len(keys) == len(set(keys)), Counter(keys).most_common(2)


def test_world_manager_tree_reaches_the_owner():
    for p in world.PEOPLE:
        seen, cur = set(), p
        while cur.manager is not None:
            assert cur.key not in seen, f"manager loop at {cur.key}"
            seen.add(cur.key)
            cur = world.person(cur.manager)
        assert cur is world.OWNER
        world.department(p.dept)
    for d in world.DEPARTMENTS:
        world.person(d.head)


def test_world_deals_reference_real_things():
    keys = [d.key for d in world.DEALS]
    assert keys[0] == "DL-2041"
    assert keys == [f"DL-{2041 + i}" for i in range(len(keys))]
    for d in world.DEALS:
        cust = world.customer(d.customer)
        assert d.contact in {c.key for c in cust.contacts}
        assert d.products and all(world.product(s) for s in d.products)
        world.stage(d.stage)
        world.person(d.owner)
        assert d.value_inr > 0
        if world.stage(d.stage).kind != "open":
            assert d.close_offset < 0
    offsets = [d.close_offset for d in world.DEALS]
    assert min(offsets) < 0 < max(offsets)


def test_world_projects_and_storylines_resolve():
    for p in world.PROJECTS:
        assert p.space in world.SPACES
        assert p.lead in p.members
        for k in p.members:
            world.person(k)
        if p.customer:
            world.customer(p.customer)
    for s in world.STORYLINES:
        assert world.customer(s.customer).hero
        assert world.deal(s.deal).customer == s.customer
        assert s.threads and s.task_titles and s.approvals
        for a in s.approvals:
            world.person(a.requested_by)


def test_world_org_id_is_fixed():
    assert uuid.uuid5(world.NAMESPACE, "org:kaveri-demo") == world.ORG_ID
    assert world.COMPANY.org_id == world.ORG_ID
    assert world.COMPANY.domain == "kaveri.example"


def test_world_is_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        world.OWNER.email = "x@y.example"  # type: ignore[misc]


# ── ctx ──────────────────────────────────────────────────────────────────


def test_sid_is_deterministic():
    assert sid("deal", "DL-2041") == sid("deal", "DL-2041")
    assert sid("deal", "DL-2041") != sid("deal", "DL-2042")
    assert sid("deal", "DL-2041") != sid("task", "DL-2041")
    assert sid("deal", "DL-2041") == uuid.uuid5(world.NAMESPACE, "deal:DL-2041")
    assert Ctx.sid("a", "b") == sid("a", "b")


@pytest.mark.parametrize("offset", range(7))
def test_anchor_is_the_monday_of_the_week(offset):
    today = date(2026, 12, 14) + timedelta(days=offset)  # 14 Dec 2026 is a Monday
    c = Ctx.open(env={}, today=today, conn=FakeConn(), api=object())
    assert c.anchor == date(2026, 12, 14)
    assert c.anchor.weekday() == 0
    assert c.day(2) == date(2026, 12, 16)
    assert c.at(1, 9, 30).isoformat() == "2026-12-15T09:30:00+05:30"
    assert monday_of(today) == c.anchor


def test_ctx_open_binds_the_tenant_by_the_seed_idiom():
    conn = FakeConn()
    c = Ctx.open(env={}, today=date(2026, 12, 13), conn=conn, api=object())
    assert c.org_id == str(world.ORG_ID)
    assert conn.calls == [("SELECT set_config('app.tenant_id', %s, false)",
                           (str(world.ORG_ID),))]
    assert c.person("owner") is world.OWNER
    assert c.email_of("priya") == "priya@kaveri.example"


# Fix round 2, item 2: no HTTP proxy.
@pytest.mark.parametrize("key", ["HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy",
                                 "https_proxy", "all_proxy", "Https_Proxy"])
def test_guard_refuses_a_proxy_variable(key):
    with pytest.raises(guard.GuardRefused, match=key):
        guard.check_no_proxy({**GOOD_ENV, key: "http://127.0.0.1:3128"})
    with pytest.raises(guard.GuardRefused, match=key):
        guard.check_env({**GOOD_ENV, key: ""}, health=ok_health)


def test_guard_passes_without_a_proxy_variable():
    guard.check_no_proxy({**GOOD_ENV, "NO_PROXY": "*"})


class _RecordingClient:
    made: ClassVar[list] = []

    def __init__(self, *args, **kw):
        _RecordingClient.made.append(kw)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get(self, url):
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"env": "dev"})


def test_health_and_api_clients_ignore_proxy_env(monkeypatch):
    import httpx

    _RecordingClient.made = []
    monkeypatch.setattr(httpx, "Client", _RecordingClient)
    assert guard.fetch_health("http://127.0.0.1:8011") == {"env": "dev"}
    ctx_mod.Api("http://127.0.0.1:8011", "tok")
    assert len(_RecordingClient.made) == 2
    assert all(kw.get("trust_env") is False for kw in _RecordingClient.made)


def test_api_acts_as_the_owner_by_default():
    sent = {}

    class Http:
        def request(self, method, path, headers, **kw):
            sent.update(method=method, path=path, headers=headers)
            return SimpleNamespace(status_code=200, content=b"{}", json=lambda: {})

    api = ctx_mod.Api("http://127.0.0.1:8011", "tok", http=Http())
    api.call("GET", "/projects/nodes")
    assert sent["headers"]["X-User-Email"] == world.OWNER.email
    assert sent["headers"]["X-User-Role"] == "executive"
    assert sent["headers"]["Authorization"] == "Bearer tok"
    api.call("GET", "/x", as_="priya@kaveri.example")
    assert sent["headers"]["X-User-Role"] == "employee"


# ── run ──────────────────────────────────────────────────────────────────


def _fake_module(name, log):
    return SimpleNamespace(
        seed=lambda ctx: log.append(("seed", name)),
        reset=lambda ctx: log.append(("reset", name)),
        verify=lambda ctx: {f"{name}_rows": 1},
    )


def test_run_skips_a_missing_module():
    log, out = [], []

    def importer(full):
        name = full.rsplit(".", 1)[1]
        if name in ("people", "crm"):
            return _fake_module(name, log)
        raise ModuleNotFoundError(f"No module named {full!r}", name=full)

    loaded = run.load_modules(run.MODULES, importer, out=out.append)
    assert [n for n, _ in loaded] == ["people", "crm"]
    assert "skip email" in out and "skip artifacts" in out
    assert len(out) == len(run.MODULES) - 2


def test_run_does_not_hide_a_broken_module():
    def importer(full):
        raise ModuleNotFoundError("No module named 'nope'", name="nope")
    with pytest.raises(ModuleNotFoundError):
        run.load_modules(["people"], importer)


def test_run_order_and_counts(monkeypatch):
    log = []
    monkeypatch.setattr(run, "seed_foundation",
                        lambda ctx: log.append(("foundation",)) or {"members": 60})

    def importer(full):
        name = full.rsplit(".", 1)[1]
        if name in ("people", "email"):
            return _fake_module(name, log)
        raise ModuleNotFoundError(full, name=full)

    args = argparse.Namespace(local=False, only=None, reset_only=False)
    counts = run.run(args, GOOD_ENV, open_conn=lambda dsn: FakeConn(GOOD_ORGS),
                     importer=importer, health=ok_health)
    assert log == [("foundation",), ("reset", "people"), ("seed", "people"),
                   ("reset", "email"), ("seed", "email")]
    assert counts == {"foundation": {"members": 60}, "people": {"people_rows": 1},
                      "email": {"email_rows": 1}}


def test_run_reset_only_runs_reset_in_reverse(monkeypatch):
    log = []
    monkeypatch.setattr(run, "seed_foundation", lambda ctx: pytest.fail("seeded"))

    def importer(full):
        return _fake_module(full.rsplit(".", 1)[1], log)

    args = argparse.Namespace(local=True, only=["people", "crm"], reset_only=True)
    run.run(args, {}, open_conn=lambda dsn: FakeConn(GOOD_ORGS),
            importer=importer, health=lambda _u: {"env": "dev"})
    assert log == [("reset", "crm"), ("reset", "people")]


def test_run_guard_refuses_before_connecting():
    def no_connect(dsn):
        pytest.fail("connected before the guard passed")
    args = argparse.Namespace(local=False, only=None, reset_only=False)
    with pytest.raises(guard.GuardRefused):
        run.run(args, {**GOOD_ENV, "AROH_DEMO_STACK": ""}, open_conn=no_connect,
                health=ok_health)


def test_main_exits_non_zero_on_error(monkeypatch):
    monkeypatch.setattr(run, "run", lambda args, env: (_ for _ in ()).throw(
        RuntimeError("boom")))
    assert run.main([]) == 1


def test_foundation_stops_when_the_owner_is_elsewhere():
    conn = FakeConn({"JOIN org_membership m ON m.user_id = ui.id "
                     "JOIN organization o": [(world.OWNER.email, "acme-real")]})
    c = Ctx(conn=conn, api=None, org_id=str(world.ORG_ID), anchor=date(2026, 12, 14))
    with pytest.raises(run.FoundationError, match="owner already belongs to org acme-real"):
        run.ensure_org(c)
    assert _writes(conn) == []


# ── Fix round 1: P3, P4, P5 ──────────────────────────────────────────────

_ORG = str(world.ORG_ID)
_HELD_APP_USER = "SELECT lower(email) FROM app_user WHERE lower(email) = ANY"
_OTHER_ORGS = "SELECT id::text, slug FROM organization WHERE id <>"


def _ctx(conn):
    return Ctx(conn=conn, api=None, org_id=_ORG, anchor=date(2026, 12, 14))


def test_members_held_by_another_org_stop_before_any_write():
    conn = FakeConn({
        _OTHER_ORGS: [("o-2", "acme-real")],
        _HELD_APP_USER: [("arjun@kaveri.example",)],
        "slug = 'member'": [("role-1",)],
    })
    with pytest.raises(run.FoundationError,
                       match=r"member arjun@kaveri\.example already belongs to org acme-real"):
        run.seed_members(_ctx(conn))
    assert _writes(conn) == []
    conn2 = FakeConn({_OTHER_ORGS: [("o-2", "acme-real")],
                      _HELD_APP_USER: [("arjun@kaveri.example",)]})
    with pytest.raises(run.FoundationError, match="member arjun"):
        run.ensure_org(_ctx(conn2))
    assert _writes(conn2) == []


def test_member_app_user_row_in_another_org_is_never_updated():
    conn = FakeConn({
        "slug = 'member'": [("role-1",)],
        "SELECT id, organization_id::text FROM app_user": [("u-9", "other-org-id")],
    })
    with pytest.raises(run.FoundationError, match="already belongs to org other-org-id"):
        run.seed_members(_ctx(conn))
    assert _writes(conn) == []


def test_member_roles_get_their_identity_bridged():
    conn = FakeConn({
        "slug = 'member'": [("role-1",)],
        "INSERT INTO app_user": [("u-1",)],
        "SELECT id FROM user_identity": [("i-1",)],
    })
    run.seed_members(_ctx(conn))
    bridges = [p for s, p in conn.calls
               if s.startswith("UPDATE user_role SET user_identity_id")]
    assert bridges == [("i-1", "u-1")] * len(world.PEOPLE)
    assert all("user_identity_id IS NULL" in s for s, _ in conn.calls
               if s.startswith("UPDATE user_role"))


def _owner_conn(active_owner_rows):
    return FakeConn({
        "SELECT id::text FROM organization WHERE slug": [(_ORG,)],
        "AND organization_id = %s AND status = 'active'": active_owner_rows,
        "UPDATE app_user SET display_name = %s, status = 'active'": [("owner-u",)],
        "SELECT id FROM user_identity": [("owner-i",)],
    })


def test_owner_role_gets_its_identity_bridged():
    conn = _owner_conn([(1,)])
    run.ensure_org(_ctx(conn))
    assert ("owner-i", "owner-u") in [
        p for s, p in conn.calls if s.startswith("UPDATE user_role SET user_identity_id")]


def test_a_suspended_owner_is_provisioned_and_set_active_again():
    conn = _owner_conn([])  # no ACTIVE owner row
    run.ensure_org(_ctx(conn))
    sqls = [s for s, _ in conn.calls]
    assert any("provision_organization" in s for s in sqls)
    assert any(s.startswith("UPDATE app_user SET display_name = %s, status = 'active'")
               for s in sqls)
    assert not any(s.startswith("INSERT INTO organization") for s in sqls)


def test_verify_refuses_an_inactive_owner_row():
    conn = FakeConn({
        "JOIN user_identity ui ON ui.id = m.user_id": [(len(world.PEOPLE) + 1,)],
        "AND m.status = 'active'": [(_ORG,)],
        "AND organization_id = %s AND status = 'active'": [(0,)],
    })
    with pytest.raises(run.FoundationError, match="not active"):
        run.verify_foundation(_ctx(conn))
    conn.answers["AND organization_id = %s AND status = 'active'"] = [(1,)]
    assert run.verify_foundation(_ctx(conn)) == {
        "members": len(world.PEOPLE) + 1, "owner_memberships": 1}


# ── R8: the foundation on a real Postgres ────────────────────────────────

from tests.unit._projects_clone import clone_url, module_clone  # noqa: E402

_TENANT_URL = clone_url("aroh_mfg_foundation")
_aroh_clone = module_clone("aroh_mfg_foundation")
_r8 = pytest.mark.skipif(
    not _TENANT_URL, reason="TENANT_LADDER_DATABASE_URL unset — R8 requires a REAL Postgres.")


def _connect():
    import psycopg

    dsn = re.sub(r"^postgresql\+\w+://", "postgresql://", _TENANT_URL)
    return psycopg.connect(dsn, autocommit=True)


@_r8
def test_r8_foundation_is_idempotent_and_refuses_to_move_the_owner(monkeypatch):
    conn = _connect()
    try:
        # 1. The owner already belongs to another org: nothing is written.
        stranger = dataclasses.replace(world.OWNER, email="taken.owner@elsewhere.example")
        monkeypatch.setattr(world, "OWNER", stranger)
        conn.execute("SELECT provision_organization(%s, %s, %s, %s)",
                     ("elsewhere-r8", "Elsewhere", stranger.email, "elsewhere.example"))
        c = Ctx.open(env={}, today=date(2026, 12, 14), conn=conn, api=None)
        with pytest.raises(run.FoundationError, match="elsewhere-r8"):
            run.seed_foundation(c)
        assert conn.execute("SELECT 1 FROM organization WHERE slug = %s",
                            (world.COMPANY.slug,)).fetchone() is None
        monkeypatch.undo()

        # 2. A clean seed, twice: the same counts, one owner membership.
        c = Ctx.open(env={}, today=date(2026, 12, 14), conn=conn, api=None)
        first = run.seed_foundation(c)
        second = run.seed_foundation(c)
        want = {"members": len(world.PEOPLE) + 1, "owner_memberships": 1}
        assert first == second == want
        org = conn.execute("SELECT id FROM organization WHERE slug = %s",
                           (world.COMPANY.slug,)).fetchone()[0]
        assert org == world.ORG_ID
        c.bind()
        owner_role = conn.execute(
            "SELECT r.slug FROM user_role ur JOIN org_role r ON r.id = ur.role_id "
            "JOIN app_user u ON u.id = ur.user_id WHERE lower(u.email) = lower(%s)",
            (world.OWNER.email,)).fetchall()
        assert ("owner",) in owner_role
        n_users = conn.execute("SELECT count(*) FROM app_user WHERE organization_id = %s",
                               (str(world.ORG_ID),)).fetchone()[0]
        assert n_users == len(world.PEOPLE) + 1
        assert run.owner_memberships(conn) == [str(world.ORG_ID)]
        # P4: every role row of the org's users carries its identity.
        unbridged = conn.execute(
            "SELECT count(*) FROM user_role ur JOIN app_user u ON u.id = ur.user_id "
            "WHERE u.organization_id = %s AND ur.user_identity_id IS NULL",
            (str(world.ORG_ID),)).fetchone()[0]
        assert unbridged == 0
        # P5: a suspended owner comes back active on a rerun.
        conn.execute("UPDATE app_user SET status = 'suspended' WHERE lower(email) = lower(%s)",
                     (world.OWNER.email,))
        with pytest.raises(run.FoundationError, match="not active"):
            run.verify_foundation(c)
        assert run.seed_foundation(c) == want
    finally:
        conn.close()


# ── S11 (task 6309): the production path of the guard ───────────────────

PROD_ENV = {**GOOD_ENV, "AROH_DEMO_STACK": "aroh-prod-1", "AROH_DEMO_PROD": "aroh-prod-1",
            "AROH_DEMO_OWNER_EMAIL": "kaveri.owner@owner.example"}
DEWIN_ID = "ecdb2d7b-0000-4000-8000-000000000001"
PROD_ORGS = {"lower(coalesce(domain": [("default", "dewin.in", DEWIN_ID),
                                       ("kaveri-demo", "kaveri.example", str(world.ORG_ID))]}


def prod_health(_url):
    return {"status": "ok", "env": "prod"}


def test_guard_passes_the_production_pair():
    guard.check(PROD_ENV, FakeConn(PROD_ORGS), health=prod_health)
    # Before the first seed, Kaveri does not exist yet: Dewin alone passes.
    guard.check(PROD_ENV, FakeConn({"lower(coalesce(domain": [("default", "dewin.in", DEWIN_ID)]}),
                health=prod_health)
    assert guard.is_prod(PROD_ENV)


@pytest.mark.parametrize("env", [
    pytest.param({"AROH_DEMO_STACK": "aroh-prod-1"}, id="stack-only"),
    pytest.param({"AROH_DEMO_STACK": "aroh-app-test", "AROH_DEMO_PROD": "aroh-prod-1"}, id="test-stack+prod-key"),
    pytest.param({"AROH_DEMO_STACK": "aroh-prod-1", "AROH_DEMO_PROD": "on"}, id="prod-key-not-vm"),
    pytest.param({"AROH_DEMO_STACK": "aroh-prod-1", "AROH_DEMO_PROD": ""}, id="prod-key-empty"),
    pytest.param({"AROH_DEMO_STACK": "aroh-prod-1", "AROH_DEMO_PROD": "aroh-prod-1 "}, id="prod-key-space"),
    pytest.param({"AROH_DEMO_STACK": "aroh-prod-2", "AROH_DEMO_PROD": "aroh-prod-2"}, id="other-vm"),
    pytest.param({"AROH_DEMO_STACK": "", "AROH_DEMO_PROD": "aroh-prod-1"}, id="no-stack"),
])
def test_guard_refuses_half_or_a_wrong_pair(env):
    base = {k: v for k, v in GOOD_ENV.items() if k != "AROH_DEMO_STACK"}
    full = {**base, **env}
    assert not guard.is_prod(full)
    with pytest.raises(guard.GuardRefused, match="AROH_DEMO"):
        guard.check_stack(full)
    with pytest.raises(guard.GuardRefused):
        guard.check(full, FakeConn(PROD_ORGS), health=prod_health)


def test_guard_refuses_the_prod_key_with_local():
    with pytest.raises(guard.GuardRefused, match="--local"):
        guard.check_stack(PROD_ENV, local=True)
    with pytest.raises(guard.GuardRefused, match="--local"):
        guard.check_stack({"AROH_DEMO_PROD": "aroh-prod-1"}, local=True)


def test_without_the_pair_a_prod_gateway_still_refuses():
    with pytest.raises(guard.GuardRefused, match="the gateway runs as prod"):
        guard.check_gateway_env(GOOD_ENV, prod_health)
    with pytest.raises(guard.GuardRefused, match="ACB_ENV is prod"):
        guard.check_gateway_env({**GOOD_ENV, "ACB_ENV": "prod"}, ok_health)
    # With the pair, a prod gateway passes. An unnamed or unreadable one does not.
    guard.check_gateway_env(PROD_ENV, prod_health)
    with pytest.raises(guard.GuardRefused, match="names no env"):
        guard.check_gateway_env(PROD_ENV, lambda _u: {})


def test_without_the_pair_dewin_and_a_missing_northwind_still_refuse():
    with pytest.raises(guard.GuardRefused, match="real domain"):
        guard.check_db(FakeConn({**GOOD_ORGS, "lower(coalesce(domain": [
            ("default", "dewin.in", DEWIN_ID)]}))
    with pytest.raises(guard.GuardRefused, match="missing"):
        guard.check_db(FakeConn({"WHERE slug = ANY": [("default",)], **PROD_ORGS}))
    # The prod path skips the Kite and Northwind check: no read of it at all.
    conn = FakeConn(PROD_ORGS)
    guard.check_db(conn, prod=True)
    assert not [s for s, _ in conn.calls if "slug = ANY" in s]


@pytest.mark.parametrize("rows,why", [
    pytest.param([("default", "fracktal.in", DEWIN_ID)], "not 'dewin.in'", id="fracktal"),
    pytest.param([("default", "metorite.com", DEWIN_ID)], "not 'dewin.in'", id="metorite"),
    pytest.param([("default", "ops.dewin.in", DEWIN_ID)], "not 'dewin.in'", id="dewin-subdomain"),
    pytest.param([("default", "", DEWIN_ID)], "not 'dewin.in'", id="blank-domain"),
    pytest.param([("default", "dewin.in", DEWIN_ID), ("acme", "acme.example", "a" * 8)],
                 "exactly one other", id="second-org"),
    pytest.param([("default", "dewin.in", DEWIN_ID), ("dewin-2", "dewin.in", "b" * 8)],
                 "exactly one other", id="second-dewin"),
    pytest.param([], "exactly one other", id="no-org"),
])
def test_prod_path_allows_only_the_one_dewin_org(rows, why):
    rows = [*rows, ("kaveri-demo", "kaveri.example", str(world.ORG_ID))]
    with pytest.raises(guard.GuardRefused, match=why):
        guard.check_no_real_domains(FakeConn({"lower(coalesce(domain": rows}), prod=True)


@pytest.mark.parametrize("key,value", [
    ("DEMO_DATABASE_URL", "postgresql://acb:pw@10.44.0.10:5432/acb"),
    ("DEMO_GATEWAY_URL", "https://api.aroh.si"),
    ("APP_URL", "https://app.aroh.si"),
    ("SOME_URL", "https://api.metorite.com"),
    ("HTTPS_PROXY", "http://10.9.9.9:3128"),
    ("PGHOST", "10.44.0.10"),
])
def test_prod_pair_keeps_the_loopback_url_and_proxy_checks(key, value):
    with pytest.raises(guard.GuardRefused):
        guard.check_env({**PROD_ENV, key: value}, health=prod_health)


# ── S11: the OWNER of the production path ───────────────────────────────


@pytest.fixture
def restore_owner():
    owner, by_key = world.OWNER, dict(world._PEOPLE_BY_KEY)
    yield
    world.OWNER = owner
    world._PEOPLE_BY_KEY.clear()
    world._PEOPLE_BY_KEY.update(by_key)


def test_prod_path_takes_the_owner_from_the_env(restore_owner):
    before = world.OWNER
    run.use_prod_owner(PROD_ENV)
    assert world.OWNER.email == "kaveri.owner@owner.example"
    assert world.OWNER.name == before.name and world.OWNER.key == "owner"
    assert world.person("owner") is world.OWNER
    sent = {}

    class Http:
        def request(self, method, path, headers, **kw):
            sent.update(headers=headers)
            return SimpleNamespace(status_code=200, content=b"{}", json=lambda: {})

    ctx_mod.Api("http://127.0.0.1:8011", "tok", http=Http()).call("GET", "/x")
    assert sent["headers"]["X-User-Email"] == "kaveri.owner@owner.example"
    assert sent["headers"]["X-User-Role"] == "executive"


@pytest.mark.parametrize("value", ["", "not-an-address", "a@b", "x@y.example; rm"])
def test_prod_path_refuses_without_a_good_owner(value, restore_owner):
    before = world.OWNER
    with pytest.raises(guard.GuardRefused, match="AROH_DEMO_OWNER_EMAIL"):
        run.use_prod_owner({**PROD_ENV, "AROH_DEMO_OWNER_EMAIL": value})
    env = {k: v for k, v in PROD_ENV.items() if k != "AROH_DEMO_OWNER_EMAIL"}
    with pytest.raises(guard.GuardRefused, match="not set"):
        run.use_prod_owner(env)
    assert world.OWNER is before


def test_test_path_keeps_the_owner_and_refuses_the_variable(restore_owner):
    before = world.OWNER
    run.use_prod_owner(GOOD_ENV)
    assert world.OWNER is before
    with pytest.raises(guard.GuardRefused, match="only for the production path"):
        run.use_prod_owner({**GOOD_ENV, "AROH_DEMO_OWNER_EMAIL": "x@owner.example"})
    assert world.OWNER is before


def test_run_on_the_prod_path_uses_the_prod_owner_and_db_checks(monkeypatch, restore_owner):
    seen = {}
    monkeypatch.setattr(run, "seed_foundation",
                        lambda ctx: seen.setdefault("owner", world.OWNER.email) and {"members": 1})
    args = argparse.Namespace(local=False, only=["people"], reset_only=False)
    run.run(args, PROD_ENV, open_conn=lambda dsn: FakeConn(PROD_ORGS),
            importer=lambda full: _fake_module("people", []), health=prod_health)
    assert seen["owner"] == "kaveri.owner@owner.example"


def test_run_on_the_prod_path_refuses_no_owner_before_connecting(restore_owner):
    env = {k: v for k, v in PROD_ENV.items() if k != "AROH_DEMO_OWNER_EMAIL"}
    args = argparse.Namespace(local=False, only=None, reset_only=False)
    with pytest.raises(guard.GuardRefused, match="not set"):
        run.run(args, env, open_conn=lambda dsn: pytest.fail("connected"), health=prod_health)


def test_the_owner_elsewhere_stop_binds_the_prod_owner(restore_owner):
    run.use_prod_owner(PROD_ENV)
    conn = FakeConn({"JOIN org_membership m ON m.user_id = ui.id "
                     "JOIN organization o": [("kaveri.owner@owner.example", "default")]})
    with pytest.raises(run.FoundationError, match="owner already belongs to org default"):
        run.ensure_org(_ctx(conn))
    assert not _writes(conn)


# ── R8 (S11): the Kaveri reset leaves another org alone ─────────────────

#: The slices whose reset is SQL only. crm and studio reset through the
#: gateway, so they need a running stack, and this case has none.
_SQL_RESET_SLICES = ("people", "work", "email", "knowledge", "approvals", "chat",
                     "team_chats", "whatsapp", "artifacts")
#: The slices whose seed is SQL only. The case runs each one for the RIVAL org,
#: so the rival holds rows with the SAME ids and markers as Kaveri's. A reset
#: that lost its org filter would then delete them.
_SQL_SEED_SLICES = ("email", "approvals", "chat", "team_chats", "whatsapp", "artifacts")

#: The tables that a SQL reset deletes from (or updates), with the rival rows
#: that the case writes into each. Each must hold rows before the reset.
_RESET_TABLES = ("people", "people_skills", "pm_projects", "pm_task_statuses", "pm_tasks",
                 "kb_spaces", "kb_pages",
                 "email_accounts", "email_messages", "email_insights", "pending_actions",
                 "chat_session", "team_channels", "wa_accounts", "artifacts", "agent_blob")


def _rival_counts(conn, rival: str, emails: list[str]) -> dict[str, int]:
    """Every row of the rival org: each table with an organization_id column
    (read with the rival bound), its identities, and its filled skills."""
    conn.execute("SELECT set_config('app.tenant_id', %s, false)", (rival,))
    tables = [r[0] for r in conn.execute(
        "SELECT c.table_name FROM information_schema.columns c "
        "JOIN information_schema.tables t ON t.table_name = c.table_name "
        "AND t.table_schema = c.table_schema "
        "WHERE c.table_schema = current_schema() AND c.column_name = 'organization_id' "
        "AND t.table_type = 'BASE TABLE' ORDER BY 1").fetchall()]
    out = {t: conn.execute(f'SELECT count(*) FROM "{t}" WHERE organization_id = %s',
                           (rival,)).fetchone()[0] for t in tables}
    out["user_identity"] = conn.execute(
        "SELECT count(*) FROM user_identity WHERE lower(email) = ANY(%s)", (emails,)).fetchone()[0]
    out["people(skills filled)"] = conn.execute(
        "SELECT count(*) FROM people WHERE organization_id = %s AND skills <> '{}'",
        (rival,)).fetchone()[0]
    return out


def _rival_rows(conn, rival: str, slug: str) -> None:
    """The rival's rows in each table of a SQL reset, with Kaveri's markers."""
    import importlib

    from scripts.demo_seed.aroh_mfg import knowledge, people

    day = date(2026, 12, 14)
    rc = Ctx(conn=conn, api=None, org_id=rival, anchor=monday_of(day), today=day)
    for name in _SQL_SEED_SLICES:
        rc.bind()
        importlib.import_module(f"scripts.demo_seed.aroh_mfg.{name}").seed(rc)
    rc.bind()
    owner = world.OWNER.email
    # people and people_skills: the marker of the people slice.
    # The member row already made a people row. Fill it as the people slice does.
    person = conn.execute(
        "UPDATE people SET skills = %s, updated_by = %s "
        "WHERE organization_id = %s AND lower(email) = %s RETURNING id",
        (["Welding"], people.MARK, rival, f"ann@{slug}.example")).fetchone()[0]
    conn.execute(
        "INSERT INTO people_skills (organization_id, person_id, skill, updated_by) "
        "VALUES (%s, %s, 'Welding', %s)", (rival, person, people.MARK))
    # pm: a root space of world.SPACES, made by the OWNER, source import, and a task.
    project = conn.execute(
        "INSERT INTO pm_projects (organization_id, name, source, created_by, owns_statuses) "
        "VALUES (%s, %s, 'import', %s, true) RETURNING id", (rival, world.SPACES[0], owner)).fetchone()[0]
    status = conn.execute(
        "INSERT INTO pm_task_statuses (organization_id, project_id, name, category) "
        "VALUES (%s, %s, 'To do', 'todo') RETURNING id", (rival, project)).fetchone()
    conn.execute(
        "INSERT INTO pm_tasks (organization_id, project_id, root_project_id, task_number, "
        "status_id, title, created_by, source) VALUES (%s, %s, %s, 1, %s, 'Rival task', %s, 'import')",
        (rival, project, project, status[0], owner))
    # knowledge: a team space with a slug of the slice, and a page in it.
    space = conn.execute(
        "INSERT INTO kb_spaces (organization_id, slug, name, kind) VALUES (%s, %s, 'Rival', 'team') "
        "RETURNING id", (rival, knowledge.SPACE_SLUGS[0])).fetchone()[0]
    conn.execute(
        "INSERT INTO kb_pages (organization_id, space_id, title, author_email) "
        "VALUES (%s, %s, 'Rival page', %s)", (rival, space, owner))


@_r8
def test_r8_kaveri_reset_and_foundation_leave_another_org_alone():
    import importlib

    conn = _connect()
    # A fresh name each run: a rerun in the same database must not collide.
    slug = f"rival-{uuid.uuid4().hex[:8]}"
    boss = f"boss@{slug}.example"
    emails = [boss, f"ann@{slug}.example", f"raj@{slug}.example"]
    try:
        conn.execute("SELECT provision_organization(%s, %s, %s, %s)",
                     (slug, "Rival Works", boss, f"{slug}.example"))
        rival = conn.execute("SELECT id::text FROM organization WHERE slug = %s",
                             (slug,)).fetchone()[0]
        conn.execute("SELECT set_config('app.tenant_id', %s, false)", (rival,))
        for i, email in enumerate(emails[1:]):
            ident = conn.execute(
                "INSERT INTO user_identity (email, display_name) VALUES (%s, %s) "
                "ON CONFLICT (lower(email)) DO UPDATE SET display_name = EXCLUDED.display_name "
                "RETURNING id", (email, f"Rival {i}")).fetchone()[0]
            conn.execute(
                "INSERT INTO app_user (email, display_name, role, organization_id, status, joined_at) "
                "VALUES (%s, %s, 'employee', %s, 'active', now())", (email, f"Rival {i}", rival))
            conn.execute(
                "INSERT INTO org_membership (organization_id, user_id, status, joined_at) "
                "VALUES (%s, %s, 'active', now()) ON CONFLICT DO NOTHING", (rival, ident))
        _rival_rows(conn, rival, slug)
        before = _rival_counts(conn, rival, emails)
        assert before["app_user"] == 3 and before["org_membership"] >= 2
        empty = [t for t in (*_RESET_TABLES, "people(skills filled)") if not before.get(t)]
        assert not empty, f"the rival has no rows in {empty}: the case would not bite"

        c = Ctx.open(env={}, today=date(2026, 12, 14), conn=conn, api=None)
        run.seed_foundation(c)
        for name in _SQL_RESET_SLICES:
            mod = importlib.import_module(f"scripts.demo_seed.aroh_mfg.{name}")
            c.bind()
            mod.reset(c)
            mod.reset(c)
        after = _rival_counts(conn, rival, emails)
        assert after == before, {k: (before.get(k), after.get(k))
                                 for k in set(before) | set(after) if before.get(k) != after.get(k)}
    finally:
        conn.close()
