"""FORGE-W12a (task 6204): the read door of the Foreman, with no database.

Spec: ``project-docs/specs/metorite_forge.md`` §4.2. The R8 half is
``test_foreman_map_door_r8.py``.

The real edge app answers. The token store is a fake, and the gateway is a
mock transport under the real ``gateway_client``, so each signed call is real.

**The mutations (R7).** ``E`` is ``agent_edge/foreman_map_door.py``, ``D`` is
``packages/acb_auth/acb_auth/deps.py`` and ``G`` is
``gateway/routes/foreman_map.py``.

* M1. ``E`` moves the dark flag before the token check.
  ``test_no_token_is_401_even_with_the_flag_off``.
* M2. ``E`` drops :func:`foreman_map_door.masked`, or makes ``you`` of a mask.
  ``test_the_happy_answer_has_two_keys_and_no_full_address``.
* M3. ``E`` lets a key of the gateway through.
  ``test_the_happy_answer_has_two_keys_and_no_full_address``.
* M4. ``D`` drops the credential or the scope test of a box read pair.
  ``test_branch_0_admits_a_box_read_only_for_a_runner_box``.
* M5. ``G`` :func:`own_boxes_only` keeps a grant of ``data:org:read``.
  ``test_the_machines_user_never_reads_the_org``.

Run::

    uv run pytest tests/unit/test_foreman_map_door.py -v
"""
from __future__ import annotations

import json
import re
from typing import Any

import httpx
import pytest
from acb_auth import agent_oauth, agent_tokens
from acb_common import get_settings
from agent_edge import foreman_map_door
from agent_edge.app import create_app

from tests.unit.test_foreman_door import (  # noqa: F401 (door is a fixture)
    BUSY,
    CONN,
    DEAD,
    ORG,
    OTHER_ORG,
    PLAIN,
    TOKEN,
    _lookup,
    door,
)

PATH = "/foreman/map"
NOT_FOUND = {"detail": "Not Found"}
WHO, OTHER = "owner-a@example.com", "zed.other@example.org"
#: A colleague with the same first letter and the same domain as WHO.
SAME = "olga@example.com"
#: A full address: a local part of two or more characters before the ``@``.
_FULL = re.compile(r"[A-Za-z0-9._%+-]*[A-Za-z0-9_%+-]{2}@")
RUN = "11111111-1111-1111-1111-111111111111"
TASK = "22222222-2222-2222-2222-222222222222"


def _run(n: int, title: str, target: str) -> dict[str, Any]:
    return {"run_id": RUN[:-1] + str(n), "session_id": "a" * 24, "task_id": TASK,
            "task_number": 7, "title": title, "state": "in_progress",
            "waiting_on": "member", "waiting_ref": {"kind": "member", "target": target}}


MAP = {
    "people": [{"person": WHO, "sessions": 1}, {"person": OTHER, "sessions": 1},
               {"person": SAME, "sessions": 1}],
    "sessions": [{"id": "a" * 24, "person": f" {WHO.upper()} ", "name": "you",
                  "client": "claude", "state": "active", "host": "vj-pc",
                  "secret": "never"},
                 {"id": "b" * 24, "person": SAME, "name": f"run of {OTHER}",
                  "client": "claude", "state": "active", "host": "o-pc"}],
    "runs": [_run(1, f"Mail {OTHER} today", OTHER), _run(2, f"Ask {WHO} now", WHO),
             _run(3, "Plain", SAME)],
    "lines": [], "children": [],
    "handoffs": [{"kind": "person", "from": "a" * 24, "to": None, "person": OTHER},
                 {"kind": "person", "from": "b" * 24, "to": None, "person": WHO},
                 {"kind": "person", "from": "a" * 24, "to": None, "person": SAME}],
    "count": 3, "truncated": False, "viewer": "member", "extra": "never",
}
MACHINES = {"machines": [
    {"connection_id": CONN, "member_email": WHO, "reported_at": "2026-12-12T10:00:00+00:00",
     "offline": False, "host_label": "vj-pc", "token": "never"},
    {"connection_id": RUN, "member_email": SAME, "reported_at": "2026-12-12T10:00:00+00:00",
     "offline": False, "host_label": f"pc of {WHO}"}],
    "offline_after_s": 180, "truncated": False, "address": "x"}
GOOD = {"map": MAP, "machines": MACHINES, "me": WHO, "secret": OTHER}


async def call(token: str | None = TOKEN, *, query: str = "",
               method: str = "GET") -> httpx.Response:
    headers = [("authorization", f"Bearer {token}")] if token is not None else []
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()),
                                 base_url="http://edge.test") as client:
        r = await client.request(method, PATH + query, headers=headers)
    return r


@pytest.fixture
def mapped(door, monkeypatch):  # noqa: F811 (a fixture)
    monkeypatch.setattr(get_settings(), "foreman_map_orgs", ORG, raising=False)
    door.answer = httpx.Response(200, json=GOOD)
    return door


# ── The good read ───────────────────────────────────────────────────────────


async def _good() -> dict[str, Any]:
    r = await call()
    assert r.status_code == 200, r.text
    return r.json()


async def test_the_happy_answer_has_two_keys_and_no_full_address(mapped) -> None:
    r = await call()
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    out = r.json()
    assert list(out) == ["map", "machines"]
    assert tuple(out) == foreman_map_door.ANSWER_KEYS
    flat = json.dumps(out)
    for full in (WHO, OTHER, SAME, "never"):
        assert full not in flat
    assert not _FULL.search(flat), flat
    assert set(out["machines"]) == {"machines", "offline_after_s", "truncated"}
    assert "extra" not in out["map"] and "secret" not in flat and '"me"' not in flat


async def test_the_own_address_is_you_in_each_field(mapped) -> None:
    out = await _good()
    you = {"untrusted_text": "you"}
    assert out["map"]["people"][0]["person"] == you
    # Trim and case do not matter.
    assert out["map"]["sessions"][0]["person"] == you
    assert out["map"]["handoffs"][1]["person"] == you
    assert out["map"]["runs"][1]["waiting_ref"] == {"kind": "member", "target": you}
    assert out["machines"]["machines"][0]["member"] == "you"


async def test_a_colleague_with_the_same_mask_is_never_you(mapped) -> None:
    """SAME masks as WHO would: ``o...@example.com``. It is never ``you``."""
    out = await _good()
    mask = {"untrusted_text": "o...@example.com"}
    assert out["map"]["people"][2]["person"] == mask
    assert out["map"]["sessions"][1]["person"] == mask
    assert out["map"]["handoffs"][2]["person"] == mask
    assert out["map"]["runs"][2]["waiting_ref"]["target"] == mask
    assert out["machines"]["machines"][1]["member"] == "o...@example.com"
    others = {"untrusted_text": "z...@example.org"}
    assert out["map"]["people"][1]["person"] == others
    assert out["map"]["runs"][0]["waiting_ref"]["target"] == others


async def test_the_own_address_in_a_longer_text_is_masked(mapped) -> None:
    out = await _good()
    assert out["map"]["runs"][1]["title"] == {"untrusted_text": "Ask o...@example.com now"}
    assert out["map"]["runs"][0]["title"] == {"untrusted_text": "Mail z...@example.org today"}
    assert out["machines"]["machines"][1]["host_label"] == {
        "untrusted_text": "pc of o...@example.com"}


async def test_a_session_name_of_you_stays_a_name(mapped) -> None:
    """The screen reads ``you`` only in a person or a member field. A name
    that is the word ``you`` stays as it is, and it is no address."""
    out = await _good()
    assert out["map"]["sessions"][0]["name"] == {"untrusted_text": "you"}


@pytest.mark.parametrize("me", [None, "", "no-address", 7])
async def test_an_answer_with_no_own_address_is_503(mapped, me) -> None:
    body = {k: v for k, v in GOOD.items() if k != "me"}
    if me is not None:
        body["me"] = me
    mapped.answer = httpx.Response(200, json=body)
    r = await call()
    assert (r.status_code, r.json()) == (503, BUSY)


async def test_the_read_is_one_signed_get_with_no_bearer(mapped) -> None:
    await call()
    sent, = mapped.sent
    assert sent.method == "GET" and sent.url.path == PATH and not sent.url.query
    assert "authorization" not in sent.headers and not sent.content


# ── The refusals, in the order of the checks ────────────────────────────────


async def test_no_token_is_401(mapped) -> None:
    r = await call(None)
    assert (r.status_code, r.json()) == (401, PLAIN)
    assert mapped.sent == []


async def test_no_token_is_401_even_with_the_flag_off(mapped, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "agent_box_health_orgs", OTHER_ORG)
    assert (await call(None)).status_code == 401
    assert (await call("mbt_" + "Z" * 43)).json() == PLAIN


async def test_a_token_that_a_person_revoked_says_revoked(mapped) -> None:
    """The token check is the one of the sync door."""
    assert (await call(DEAD)).json() == {"error": "revoked"}


async def test_the_dark_flag_is_404_and_sends_nothing(mapped, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "agent_box_health_orgs", OTHER_ORG)
    r = await call()
    assert (r.status_code, r.json()) == (404, NOT_FOUND)
    assert mapped.sent == []


@pytest.mark.parametrize("over", [
    {"scopes": ("projects:read",), "scope": "projects:read"},
    {"credential": "oauth"},
])
async def test_a_token_with_another_scope_is_403(mapped, over) -> None:
    mapped.live[TOKEN] = _lookup(**over)
    r = await call()
    assert (r.status_code, r.json()) == (403, {"error": "box_only"})
    assert mapped.sent == []


async def test_a_query_is_400(mapped) -> None:
    r = await call(query="?project_id=x")
    assert (r.status_code, r.json()) == (400, {"error": "invalid_request"})
    assert mapped.sent == []


async def test_another_method_is_405(mapped) -> None:
    assert (await call(method="POST")).status_code == 405


async def test_no_signing_key_is_503(mapped, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "agent_edge_signing_key", "")
    r = await call()
    assert (r.status_code, r.json()) == (503, BUSY)


# ── Each answer of the gateway ──────────────────────────────────────────────


@pytest.mark.parametrize(("status", "body", "want"), [
    (404, {"detail": "Not Found"}, (404, NOT_FOUND)),
    (401, {"detail": "x"}, (401, PLAIN)),
    (403, {"detail": "box_only"}, (403, {"error": "box_only"})),
    (403, {"detail": "anything"}, (403, {"error": "not_allowed"})),
    (500, {"detail": "boom"}, (503, BUSY)),
    (502, None, (503, BUSY)),
    (429, {"detail": "slow"}, (503, BUSY)),
    (200, {"map": "no", "machines": {}}, (503, BUSY)),
    (200, ["no"], (503, BUSY)),
])
async def test_each_answer_of_the_gateway(mapped, status, body, want) -> None:
    mapped.answer = httpx.Response(status, json=body)
    r = await call()
    assert (r.status_code, r.json()) == want
    if want[0] == 503:
        assert r.headers["retry-after"] == "2"


async def test_an_outage_is_503_and_no_second_try(mapped) -> None:
    mapped.answer = httpx.ConnectError("down")
    r = await call()
    assert (r.status_code, r.json()) == (503, BUSY)
    assert len(mapped.sent) == 1


async def test_a_time_out_is_503(mapped, monkeypatch) -> None:
    from agent_edge import gateway_client

    mapped.answer = httpx.ReadTimeout("late")
    monkeypatch.setattr(gateway_client, "REQUEST_TIMEOUT_S", 0.5)
    assert (await call()).json() == BUSY


# ── The mask ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("raw", "want"), [
    ("a@example.com", "a...@example.com"),
    ("owner.a+x@sub.example.co", "o...@sub.example.co"),
    ("to bob@example.com and amy@x.io", "to b...@example.com and a...@x.io"),
    ("a...@example.com", "a...@example.com"),
    ("no address", "no address"),
    ("user@localhost", "user@localhost"),
    # Review round 1: a domain outside ASCII and the percent form.
    ("bob@exämple.com", "b...@exämple.com"),
    ("mail bob@例え.jp now", "mail b...@例え.jp now"),
    ("bob@ex.xn--p1ai", "b...@ex.xn--p1ai"),
    ("bob%40ex.com", "b...%40ex.com"),
    ("BOB%40EX.COM", "B...%40EX.COM"),
    ("a%b@x.com", "a...@x.com"),
])
def test_the_mask(raw, want) -> None:
    assert foreman_map_door.masked(raw) == want


@pytest.mark.parametrize("raw", [
    "use @mentions", "5 @ 3", "@ the end", "price @ 5 each", "me@", "x@-y",
    "a 100% match", "50%40 off", "no sign at all",
    # Review round 2: a version or a branch is no address.
    "react@18.2.0", "build@main", "pin node@20", "a@b.c1",
    # A local part of more than 64 characters is no address.
    "x" * 65 + "@example.com",
])
def test_a_text_with_no_address_stays(raw) -> None:
    """A ``@`` with no local part before it, or with no domain after it, is
    no address. The text stays as it is."""
    assert foreman_map_door.masked(raw) == raw
    assert foreman_map_door.masked(raw, "a@example.com") == raw


@pytest.mark.parametrize(("raw", "want"), [
    ("a@example.com", "you"),
    ("  A@Example.COM ", "you"),
    ("amy@example.com", "a...@example.com"),
    ("to a@example.com", "to a...@example.com"),
    ("you", "you"),
    # Only the address alone, with its own sign, is `you`.
    ("a%40example.com", "a...%40example.com"),
    ("a@example.com.", "a...@example.com."),
    ("<a@example.com>", "<a...@example.com>"),
])
def test_the_mask_of_the_own_address(raw, want) -> None:
    assert foreman_map_door.masked(raw, "a@example.com") == want


def test_the_mask_walks_lists_and_dicts_and_keeps_keys() -> None:
    value = {"k": [{"untrusted_text": "bob@example.com"}, 3, None, True]}
    assert foreman_map_door.masked(value) == {
        "k": [{"untrusted_text": "b...@example.com"}, 3, None, True]}


# ── The cost of the mask has a ceiling (review round 2) ─────────────────────

#: A string of about 1 MB for each shape that made the first mask slow.
_MB = 1_000_000
_SLOW = {
    "a": "a" * _MB,
    "a@": "a@" * (_MB // 2),
    "%40": "%40" * (_MB // 3),
    "a@a.": "a@a." * (_MB // 4),
    "local": "x" * (_MB - 12) + "@example.com",
}


@pytest.mark.parametrize("name", sorted(_SLOW))
def test_a_long_string_is_masked_fast(name) -> None:
    import time

    started = time.perf_counter()
    out = foreman_map_door.masked(_SLOW[name], "a@example.com")
    assert time.perf_counter() - started < 0.5, name
    assert len(out) <= foreman_map_door.TEXT_MAX


def test_the_cut_drops_the_rest_with_no_mark() -> None:
    raw = "t" * foreman_map_door.TEXT_MAX + "bob@example.com"
    assert foreman_map_door.masked(raw) == "t" * foreman_map_door.TEXT_MAX


def test_the_pattern_has_a_bound_on_each_repeat() -> None:
    """No ``+`` and no ``*`` outside a class: each repeat has a bound."""
    pattern = foreman_map_door._ADDRESS.pattern
    outside = re.sub(r"\[(?:\\.|[^\]])*\]", "", pattern)
    assert "+" not in outside and "*" not in outside, outside


def test_the_walk_of_300_long_strings_is_fast() -> None:
    import time

    rows = [{"title": {"untrusted_text": _SLOW[name]}} for name in sorted(_SLOW)] * 60
    started = time.perf_counter()
    foreman_map_door.masked({"runs": rows}, "a@example.com")
    assert time.perf_counter() - started < 2.0


# ── The flag of the read (review round 2, FOREMAN_MAP_ORGS) ─────────────────


async def test_the_map_flag_off_is_404_and_sends_nothing(mapped, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "foreman_map_orgs", OTHER_ORG)
    r = await call()
    assert (r.status_code, r.json()) == (404, NOT_FOUND)
    assert mapped.sent == []
    monkeypatch.setattr(get_settings(), "foreman_map_orgs", "")
    assert (await call()).status_code == 404
    assert mapped.sent == []


async def test_the_map_flag_off_still_checks_the_token_first(mapped, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "foreman_map_orgs", "")
    assert (await call(None)).json() == PLAIN


async def test_an_org_in_the_map_flag_gets_the_answer(mapped, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "foreman_map_orgs", "*")
    assert (await call()).status_code == 200
    monkeypatch.setattr(get_settings(), "foreman_map_orgs", ORG)
    assert (await call()).status_code == 200


def test_the_map_flag_reader(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "foreman_map_orgs", "", raising=False)
    assert not agent_oauth.foreman_map_allowed(ORG)
    monkeypatch.setattr(get_settings(), "foreman_map_orgs", ORG, raising=False)
    assert agent_oauth.foreman_map_allowed(ORG)
    assert not agent_oauth.foreman_map_allowed("acme")


# ── The two locks of the gateway side ───────────────────────────────────────


def _connection(**over: Any) -> agent_tokens.LiveConnection:
    return agent_tokens.LiveConnection(**{
        "connection_id": CONN, "organization_id": ORG, "member_email": WHO,
        "client_origin": "https://mcp.metorite.com", "scopes": (agent_oauth.BOX_RUNNER,),
        "pinned_projects": (), "include_personal": False, "credential": "box", **over})


async def test_branch_0_admits_a_box_read_only_for_a_runner_box() -> None:
    from acb_auth import deps
    from fastapi import HTTPException

    pair = ("GET", agent_oauth.FOREMAN_MAP_ROUTE)
    assert pair in agent_oauth.MCP_ROUTES and pair not in agent_oauth.MCP_WRITE_ROUTES
    assert dict(agent_oauth.BOX_READ_ROUTES) == {pair: agent_oauth.BOX_RUNNER}
    assert await deps._claim_call(_connection(), None, None, "v", pair) is None
    for over in ({"credential": "oauth"},
                 {"scopes": ("projects:read", "projects:write")}):
        with pytest.raises(HTTPException) as refused:
            await deps._claim_call(_connection(**over), None, None, "v", pair)
        assert (refused.value.status_code, refused.value.detail) == (403, "box_only")
    # A runner box still reaches no other read.
    with pytest.raises(HTTPException) as refused:
        await deps._claim_call(_connection(), None, None, "v", ("GET", "/agent-machines"))
    assert refused.value.detail == agent_oauth.BOX_RUNNER_ONLY_CODE


def test_the_machines_user_never_reads_the_org() -> None:
    pytest.importorskip("gateway.routes.foreman_map", reason="gateway not installed")
    from acb_auth import UserContext
    from acb_auth.permissions import EffectiveAccess
    from acb_auth.roles import UserRole
    from gateway.routes.foreman_map import own_boxes_only

    for access in (EffectiveAccess(role_granted=frozenset({"*"})),
                   EffectiveAccess(role_granted=frozenset({"data:*"}),
                                   allowed=frozenset({"data:org:read"}))):
        user = UserContext(email=WHO, role=UserRole.EMPLOYEE, access=access)
        assert user.has_permission("data:org:read")
        narrowed = own_boxes_only(user)
        assert not narrowed.has_permission("data:org:read")
        for other in ("feature:projects", "data:org:write"):
            assert narrowed.has_permission(other) == user.has_permission(other)
        assert narrowed.email == user.email
