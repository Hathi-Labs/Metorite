"""The Google ID token source of operator sign-in — AROH-5, task 4242.

Spec: ``project-docs/specs/operator_identity_and_access.md`` §4.1a.

No database: these tests check the token and the switch. The route, the
registry and the bootstrap run against a real Postgres in
``test_operator_signin.py`` (the ``google`` tests near its end).

Run::

    uv run pytest tests/unit/test_operator_google_token.py
"""
from __future__ import annotations

import time

import jwt
import pytest
from customer_console import operator_google, operator_signin

from tests.unit import _google_id_tokens as g


@pytest.fixture(autouse=True)
def _fresh_cache():
    operator_google.KEYS.clear()
    yield
    operator_google.KEYS.clear()


@pytest.fixture
def key():
    return g.new_key()


@pytest.fixture
def server(key):
    return g.KeyServer(g.jwk_of(key))


ENV = {operator_google.CLIENT_ID_ENV: g.CLIENT_ID}


def _verify(token, server, env=ENV):
    return operator_google.verify(token, env=env, get=server)


def _refused(token, server, why=None, env=ENV):
    with pytest.raises(operator_google.GoogleTokenRejected) as caught:
        _verify(token, server, env=env)
    if why is not None:
        assert caught.value.why == why
    return caught.value


# ── The happy path ─────────────────────────────────────────────────────────


def test_a_google_shaped_token_is_accepted(key, server):
    got = _verify(g.mint(key, g.claims()), server)
    assert got["hd"] == g.HD
    assert got["aud"] == g.CLIENT_ID
    assert server.calls == [operator_google.GOOGLE_JWKS_URL]


def test_both_spellings_of_google_s_issuer_are_accepted(key, server):
    _verify(g.mint(key, g.claims(iss="accounts.google.com")), server)


def test_a_token_with_no_azp_is_accepted(key, server):
    _verify(g.mint(key, g.claims(azp=g.DROP)), server)


# ── The audience: only the OPERATOR client opens the console ───────────────


def test_a_token_for_another_client_is_refused(key, server):
    """A member-app token must never open the cross-customer console."""
    body = g.claims(aud=g.OTHER_CLIENT_ID, azp=g.OTHER_CLIENT_ID)
    _refused(g.mint(key, body), server, "InvalidAudienceError")


def test_a_list_audience_that_contains_ours_is_refused(key, server):
    """PyJWT alone accepts this. Google issues one string."""
    body = g.claims(aud=[g.CLIENT_ID, g.OTHER_CLIENT_ID])
    _refused(g.mint(key, body), server, "aud")


def test_a_different_azp_is_refused(key, server):
    _refused(g.mint(key, g.claims(azp=g.OTHER_CLIENT_ID)), server, "azp")


def test_no_client_id_is_unconfigured_not_rejected(key, server):
    with pytest.raises(operator_google.GoogleTokenUnconfigured):
        operator_google.verify(g.mint(key, g.claims()), env={}, get=server)
    assert server.calls == []


# ── The issuer, the clock and the required claims ──────────────────────────


@pytest.mark.parametrize("iss", [
    "https://accounts.google.com.evil.example",
    "https://evil.example",
    "",
])
def test_another_issuer_is_refused(key, server, iss):
    _refused(g.mint(key, g.claims(iss=iss)), server)


def test_an_expired_token_is_refused(key, server):
    now = int(time.time())
    body = g.claims(iat=now - 3700, exp=now - 100)
    _refused(g.mint(key, body), server, "ExpiredSignatureError")


def test_a_token_older_than_the_age_limit_is_refused(key, server):
    """Still inside its hour, but too old to swap for a session."""
    now = int(time.time())
    age = operator_google.MAX_TOKEN_AGE_SECONDS + operator_google.LEEWAY_SECONDS + 5
    body = g.claims(iat=now - age, exp=now + 600)
    _refused(g.mint(key, body), server, "stale")


def test_a_token_issued_in_the_future_is_refused(key, server):
    now = int(time.time())
    body = g.claims(iat=now + 600, exp=now + 4200)
    _refused(g.mint(key, body), server, "ImmatureSignatureError")


@pytest.mark.parametrize("claim", ["exp", "iat", "iss", "aud", "sub"])
def test_a_missing_required_claim_is_refused(key, server, claim):
    _refused(g.mint(key, g.claims(**{claim: g.DROP})), server)


# ── The signature and the header ───────────────────────────────────────────


def test_a_token_signed_by_another_key_is_refused(key, server):
    stranger = g.new_key()
    _refused(g.mint(stranger, g.claims()), server, "InvalidSignatureError")


def test_alg_none_is_refused(key, server):
    token = jwt.encode(g.claims(), None, algorithm="none",
                       headers={"kid": g.KID})
    _refused(token, server, "alg")


def test_hs256_keyed_with_the_public_key_is_refused(key, server):
    """The classic key-confusion attack. RS256 is the only accepted alg.

    PyJWT refuses to MINT this token, so the test signs it by hand.
    """
    import base64
    import hashlib
    import hmac
    import json

    from cryptography.hazmat.primitives import serialization

    def b64(raw: bytes) -> bytes:
        return base64.urlsafe_b64encode(raw).rstrip(b"=")

    pem = key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    head = b64(json.dumps({"alg": "HS256", "typ": "JWT", "kid": g.KID}).encode())
    body = b64(json.dumps(g.claims()).encode())
    sig = b64(hmac.new(pem, head + b"." + body, hashlib.sha256).digest())
    token = (head + b"." + body + b"." + sig).decode()
    _refused(token, server, "alg")
    assert server.calls == []


@pytest.mark.parametrize("token", ["", "   ", None])
def test_an_empty_token_is_refused_before_any_fetch(server, token):
    _refused(token, server, "empty")
    assert server.calls == []


def test_garbage_is_refused(server):
    _refused("not.a.jwt", server, "header")


def test_a_token_with_no_kid_is_refused(key, server):
    token = jwt.encode(g.claims(), key, algorithm="RS256")
    _refused(token, server, "kid")


# ── The key server and the cache ───────────────────────────────────────────


def test_keys_are_fetched_once_and_then_cached(key, server):
    _verify(g.mint(key, g.claims()), server)
    _verify(g.mint(key, g.claims()), server)
    assert len(server.calls) == 1


def test_an_unknown_kid_is_refused(key, server):
    _refused(g.mint(key, g.claims(), kid="not-published"), server, "kid-unknown")


def test_unknown_kids_do_not_force_a_fetch_on_every_request(key, server):
    """A stranger with random kids must not drive this box to Google."""
    _verify(g.mint(key, g.claims()), server)
    for n in range(5):
        _refused(g.mint(key, g.claims(), kid=f"random-{n}"), server)
    assert len(server.calls) == 1


def test_a_rotated_key_is_found_after_the_forced_refetch_gap(key, server, monkeypatch):
    _verify(g.mint(key, g.claims()), server)
    rotated = g.new_key()
    server.entries.append(g.jwk_of(rotated, kid="rotated"))
    start = time.monotonic()
    monkeypatch.setattr(operator_google.KEYS, "_now", lambda: start + 61)
    _verify(g.mint(rotated, g.claims(), kid="rotated"), server)
    assert len(server.calls) == 2


@pytest.mark.parametrize("fault", ["raise", "status", "body", "empty"])
def test_a_key_server_fault_is_a_refusal(key, server, fault):
    if fault == "raise":
        server.fail = OSError("no route")
    elif fault == "status":
        server.status = 500
    elif fault == "body":
        server.entries = []
        server.__class__ = type("Broken", (g.KeyServer,), {
            "__call__": lambda self, url, **_: g.Response(200, ValueError("x")),
        })
    else:
        server.entries = [{"kty": "EC", "kid": "ec"}]
    _refused(g.mint(key, g.claims()), server)


def test_a_cached_key_survives_a_failed_refresh(key, server, monkeypatch):
    _verify(g.mint(key, g.claims()), server)
    server.fail = OSError("no route")
    start = time.monotonic()
    monkeypatch.setattr(operator_google.KEYS, "_now", lambda: start + 3700)
    _verify(g.mint(key, g.claims()), server)
    assert len(server.calls) == 2


def test_a_failed_refresh_never_admits_an_unknown_kid(key, server, monkeypatch):
    _verify(g.mint(key, g.claims()), server)
    server.fail = OSError("no route")
    start = time.monotonic()
    monkeypatch.setattr(operator_google.KEYS, "_now", lambda: start + 3700)
    _refused(g.mint(g.new_key(), g.claims(), kid="other"), server, "keys-unreachable")


# ── The claims become the operator identity ────────────────────────────────


def test_the_claims_become_the_identity():
    got = operator_signin.identity_from_google_claims(
        g.claims(email="Ops@Dewin.IN")
    )
    assert got.tid == g.HD
    assert got.email == "ops@dewin.in"
    assert got.subject == "110169484474386276334"
    assert got.method == operator_signin.GOOGLE_PROVIDER


@pytest.mark.parametrize("value", [False, "true", "True", 1, None])
def test_only_a_boolean_true_email_verified_is_accepted(value):
    with pytest.raises(operator_signin.SigninRejected):
        operator_signin.identity_from_google_claims(
            g.claims(email_verified=value)
        )


def test_a_missing_email_verified_is_refused():
    with pytest.raises(operator_signin.SigninRejected):
        operator_signin.identity_from_google_claims(
            g.claims(email_verified=g.DROP)
        )


def test_an_account_outside_a_workspace_has_no_directory_claim():
    """D70.3: no ``hd`` is no directory, and ``admit`` refuses ``None``."""
    got = operator_signin.identity_from_google_claims(g.claims(hd=g.DROP))
    assert got.tid is None


@pytest.mark.parametrize("claim,value", [
    ("sub", ""), ("sub", g.DROP), ("email", "no-at-sign"), ("email", g.DROP),
])
def test_an_unreadable_subject_or_email_is_refused(claim, value):
    with pytest.raises(operator_signin.SigninRejected):
        operator_signin.identity_from_google_claims(g.claims(**{claim: value}))


def test_the_directory_claim_is_read_from_the_one_table(monkeypatch):
    """Changing the table changes the reader (the D70 claim-table rule)."""
    from customer_console import operators

    monkeypatch.setitem(operators.DIRECTORY_CLAIM,
                        operators.GOOGLE_PROVIDER, "email")
    got = operator_signin.identity_from_google_claims(g.claims())
    assert got.tid == f"ops@{g.HD}"


# ── The switch ─────────────────────────────────────────────────────────────


GOOGLE_BOX = {
    operator_signin.TOKEN_SOURCE_ENV: "google",
    operator_google.CLIENT_ID_ENV: g.CLIENT_ID,
    "OPERATOR_SIGNIN_PROVIDER": "google",
    "OPERATOR_GOOGLE_HD": g.HD,
}


def test_the_default_source_is_supabase():
    assert operator_signin.token_source({}) == operator_signin.SUPABASE_SOURCE
    assert operator_signin.DEFAULT_TOKEN_SOURCE == operator_signin.SUPABASE_SOURCE


def test_the_source_name_ignores_case_and_spaces():
    env = {operator_signin.TOKEN_SOURCE_ENV: "  Google "}
    assert operator_signin.token_source(env) == operator_signin.GOOGLE_SOURCE


@pytest.mark.parametrize("value", ["gogle", "auth0", "supabase,google"])
def test_an_unknown_source_is_unconfigured(value):
    with pytest.raises(operator_signin.SigninUnconfigured):
        operator_signin.token_source({operator_signin.TOKEN_SOURCE_ENV: value})


def test_the_default_box_still_asks_supabase(key, server):
    """Metorite sets nothing, so the route reaches `introspect` as before."""
    seen = []

    def supabase(url, **kwargs):
        seen.append(url)
        return g.Response(401, {})

    env = {"OPERATOR_SUPABASE_URL": "https://p.supabase.co",
           "OPERATOR_SUPABASE_ANON_KEY": "anon"}
    with pytest.raises(operator_signin.SigninRejected):
        operator_signin.verify_signin_token("tok", env=env, get=supabase)
    assert seen == ["https://p.supabase.co/auth/v1/user"]


def test_the_default_box_refuses_a_google_token(key, server):
    """A Google token on a Supabase box goes to Supabase, which refuses it."""
    env = {"OPERATOR_SUPABASE_URL": "https://p.supabase.co",
           "OPERATOR_SUPABASE_ANON_KEY": "anon"}
    with pytest.raises(operator_signin.SigninRejected):
        operator_signin.verify_signin_token(
            g.mint(key, g.claims()), env=env,
            get=lambda url, **_: g.Response(401, {}),
        )


def test_the_google_box_turns_a_token_into_an_identity(key, server):
    got = operator_signin.verify_signin_token(
        g.mint(key, g.claims()), env=GOOGLE_BOX, get=server
    )
    assert (got.tid, got.method) == (g.HD, operator_signin.GOOGLE_PROVIDER)
    assert server.calls == [operator_google.GOOGLE_JWKS_URL]


def test_the_google_box_never_calls_supabase(key, server):
    env = dict(GOOGLE_BOX, OPERATOR_SUPABASE_URL="https://p.supabase.co",
               OPERATOR_SUPABASE_ANON_KEY="anon")
    operator_signin.verify_signin_token(
        g.mint(key, g.claims()), env=env, get=server
    )
    assert all("supabase" not in url for url in server.calls)


def test_a_google_box_with_no_client_id_is_unconfigured(key, server):
    env = {k: v for k, v in GOOGLE_BOX.items()
           if k != operator_google.CLIENT_ID_ENV}
    with pytest.raises(operator_signin.SigninUnconfigured):
        operator_signin.verify_signin_token(
            g.mint(key, g.claims()), env=env, get=server
        )
    assert server.calls == []


@pytest.mark.parametrize("provider", [None, "azure"])
def test_a_google_box_on_another_directory_is_unconfigured(key, server, provider):
    env = {k: v for k, v in GOOGLE_BOX.items()
           if k != "OPERATOR_SIGNIN_PROVIDER"}
    if provider:
        env["OPERATOR_SIGNIN_PROVIDER"] = provider
    with pytest.raises(operator_signin.SigninUnconfigured):
        operator_signin.verify_signin_token(
            g.mint(key, g.claims()), env=env, get=server
        )
    assert server.calls == []


def test_a_google_box_with_contradictory_email_otp_is_unconfigured(key, server):
    from customer_console import operators

    env = dict(GOOGLE_BOX, OPERATOR_ALLOW_EMAIL_OTP="1")
    with pytest.raises(operators.OperatorUnconfigured):
        operator_signin.verify_signin_token(
            g.mint(key, g.claims()), env=env, get=server
        )


def test_a_bad_google_token_is_a_signin_rejection(key, server):
    with pytest.raises(operator_signin.SigninRejected):
        operator_signin.verify_signin_token(
            g.mint(g.new_key(), g.claims()), env=GOOGLE_BOX, get=server
        )


def test_the_route_reads_the_switch_not_introspect():
    """The route's one call is the dispatcher, so the setting reaches it."""
    import inspect

    from customer_console import main

    src = inspect.getsource(main.operator_sign_in)
    assert "operator_signin.verify_signin_token(req.access_token)" in src
    assert "operator_signin.introspect(" not in src


# ── Review finding P2 (2026-11-28): an outage at Google cannot stall sign-in ──


def test_a_failed_fetch_counts_toward_the_gap(key, server, monkeypatch):
    """An outage must not turn every request into a fresh fetch."""
    server.fail = OSError("no route")
    start = time.monotonic()
    monkeypatch.setattr(operator_google.KEYS, "_now", lambda: start)
    for _ in range(5):
        _refused(g.mint(key, g.claims()), server, "keys-unreachable")
    assert len(server.calls) == 1

    server.fail = None
    monkeypatch.setattr(operator_google.KEYS, "_now", lambda: start + 61)
    _verify(g.mint(key, g.claims()), server)
    assert len(server.calls) == 2


def test_a_stale_set_stops_after_the_ceiling(key, server, monkeypatch):
    """A key that Google may have retired is not used for ever."""
    _verify(g.mint(key, g.claims()), server)
    server.fail = OSError("no route")
    start = time.monotonic()
    ceiling = operator_google._KEYS_MAX_STALE_SECONDS
    monkeypatch.setattr(operator_google.KEYS, "_now", lambda: start + ceiling + 1)
    _refused(g.mint(key, g.claims()), server, "keys-unreachable")


def test_the_fetch_runs_outside_the_lock(key, server):
    """While one caller waits on Google, another with a held key goes on."""
    import threading

    _verify(g.mint(key, g.claims()), server)
    operator_google.KEYS._fetched_at -= operator_google._KEYS_TTL_SECONDS + 1
    operator_google.KEYS._tried_at = operator_google.KEYS._fetched_at

    entered = threading.Event()
    release = threading.Event()

    def slow(url, **kwargs):
        entered.set()
        release.wait(10)
        return server(url, **kwargs)

    first = threading.Thread(
        target=lambda: operator_google.verify(
            g.mint(key, g.claims()), env=ENV, get=slow
        )
    )
    first.start()
    try:
        assert entered.wait(5)
        # The first caller is inside the fetch. A second caller must not wait
        # for it: it uses the set it holds, and asks Google nothing.
        done = threading.Event()
        result = {}

        def second():
            result["claims"] = operator_google.verify(
                g.mint(key, g.claims()), env=ENV, get=server
            )
            done.set()

        threading.Thread(target=second).start()
        assert done.wait(5), "the second sign-in waited behind the fetch"
        assert result["claims"]["aud"] == g.CLIENT_ID
    finally:
        release.set()
        first.join(10)


def test_an_unknown_kid_during_a_fetch_is_refused_at_once(key, server):
    _verify(g.mint(key, g.claims()), server)
    operator_google.KEYS._fetching = True
    operator_google.KEYS._tried_at = None
    _refused(g.mint(key, g.claims(), kid="other"), server, "keys-busy")
    assert len(server.calls) == 1


@pytest.mark.parametrize("bad", [
    {"kty": "RSA", "kid": "no-n", "e": "AQAB"},
    {"kty": "RSA", "kid": "bad-n", "n": "!!!", "e": "AQAB"},
    {"kty": "RSA", "kid": 7},
    "not-a-dict",
])
def test_a_malformed_key_entry_is_skipped_and_the_good_ones_kept(key, bad):
    """One bad entry in Google's document must not answer 500."""
    server = g.KeyServer(bad, g.jwk_of(key))
    _verify(g.mint(key, g.claims()), server)


def test_a_document_of_only_malformed_entries_is_a_refusal():
    server = g.KeyServer({"kty": "RSA", "kid": "no-n", "e": "AQAB"})
    _refused(g.mint(g.new_key(), g.claims()), server, "keys-empty")
