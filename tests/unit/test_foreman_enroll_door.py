"""SRV-2a (task 7469): the door of ``POST /foreman/enroll``, and the sources.

Spec: ``project-docs/specs/metorite_forge.md`` §23.3 A and B. The real edge app
answers, and a fake ``trade`` stands in for the store. The store has its tests
on a real database in ``test_foreman_enroll_r8.py``.

**The mutations (R7).** ``D`` is ``agent_edge/foreman_enroll_door.py``.

* M1. ``D`` drops the check of ``forge_enroll_any``.
  ``test_an_empty_flag_is_404_before_the_body``.
* M2. ``D`` takes a query, another type, more than 1 KB or more than one key.
  ``test_a_wrong_form_never_reaches_the_trade``.
* M3. ``D`` answers 400 for an error of the store.
  ``test_an_error_is_503_and_names_no_value``.
* M4. ``D`` reads the body before the count.
  ``test_the_count_comes_before_the_body_with_its_own_route``.
* M5. ``D`` calls ``trade`` outside the turn. ``test_a_busy_turn_is_503_and_spends_nothing``.
* M6. ``forge_enroll_allowed`` drops one of its five conditions.
  ``test_the_flag_counts_only_with_the_other_four``.
* M7. A second module writes the table. ``test_one_module_reads_and_writes_the_table``.

Run::

    uv run pytest tests/unit/test_foreman_enroll_door.py -v
"""
from __future__ import annotations

import ast
import json
import re
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

import httpx
import pytest
from acb_auth import agent_oauth, agent_tokens, foreman_enroll
from acb_common import env_guard, flag_registry, get_settings
from acb_common.settings import Settings
from agent_edge import foreman_enroll_door as door
from agent_edge import oauth_limit, oauth_turn
from agent_edge.app import create_app
from fastapi.responses import JSONResponse
from structlog.testing import capture_logs

REPO = Path(__file__).resolve().parents[2]
ORG = "00000000-0000-4000-8000-00000000000a"
OTHER = "00000000-0000-4000-8000-00000000000b"
#: A made-up code of the right shape. A test id needs a fixed value.
CODE = "mec_" + "Ab3-_x7Z" * 5 + "Q9w"
SETUP = "one.two.three"
MADE = foreman_enroll.Traded(
    setup_code=SETUP, code_id="c", organization_id=ORG,
    agent_connection_id="a", runner_connection_id="r")


async def _no_wait(counts) -> int:
    """No count is full. The real count has its test in test_agent_oauth_limit."""
    return 0


@pytest.fixture
def trades(monkeypatch):
    """The flag on, and a store that answers :data:`MADE` for :data:`CODE`."""
    seen: list[object] = []

    async def trade(raw):
        seen.append(raw)
        return MADE if raw == CODE else None

    settings = get_settings()
    monkeypatch.setattr(settings, "agent_access_enabled", True)
    monkeypatch.setattr(settings, "forge_enroll_orgs", "*")
    monkeypatch.setattr(settings, "agent_oauth_limit_enabled", True)
    monkeypatch.setattr(oauth_limit, "_seconds_to_wait", _no_wait)
    monkeypatch.setattr(foreman_enroll, "trade", trade)
    return seen


async def _post(content: bytes | str, *, path: str = door.PATH, method: str = "POST",
                kind: str | None = "application/json") -> httpx.Response:
    headers = {} if kind is None else {"content-type": kind}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()),
                                 base_url="http://edge.test") as client:
        return await client.request(method, path, content=content, headers=headers)


def _body(**kw: object) -> str:
    return json.dumps({"code": CODE, **kw})


async def test_a_good_code_gets_the_setup_code_alone(trades) -> None:
    r = await _post(_body())
    assert (r.status_code, r.json()) == (200, {"setup_code": SETUP})
    assert r.headers["cache-control"] == "no-store"
    assert trades == [CODE]
    # A charset after the type is legal.
    assert (await _post(_body(), kind="application/json; charset=utf-8")).status_code == 200


async def test_each_refused_value_gets_the_same_bytes(trades) -> None:
    got = [await _post(json.dumps({"code": v}))
           for v in (foreman_enroll.new_code(), "", "mec_x", None, 7, ["a"], {"a": 1}, "\ud800")]
    assert {(r.status_code, r.content, r.headers["cache-control"]) for r in got} == {
        (400, b'{"error":"invalid_code"}', "no-store")}


async def test_an_empty_flag_is_404_before_the_body(trades, monkeypatch) -> None:
    for flag in ("", "  ", " , "):
        monkeypatch.setattr(get_settings(), "forge_enroll_orgs", flag)
        for content in (_body(), "not json", b"x" * 5000):
            assert (await _post(content)).status_code == 404
    assert trades == []


async def test_with_no_limit_the_door_is_closed(trades, monkeypatch) -> None:
    """``AGENT_OAUTH_LIMIT_ENABLED`` off is no count and no turn, so a flood
    would hold the one database connection of the edge. Mutation:
    ``forge_enroll_any`` without ``oauth_limit_enabled`` -> red."""
    monkeypatch.setattr(get_settings(), "agent_oauth_limit_enabled", False)
    for content in (_body(), "not json"):
        assert (await _post(content)).status_code == 404
    assert trades == []


@pytest.mark.parametrize(("content", "kw", "status"), [
    (_body(), {"path": door.PATH + "?x=1"}, 400),
    (_body(), {"path": door.PATH + "?code=" + CODE}, 400),
    ("code=" + CODE, {"kind": "application/x-www-form-urlencoded"}, 400),
    (_body(), {"kind": "text/plain"}, 400),
    (_body(), {"kind": None}, 400),
    ("", {}, 400), ("not json", {}, 400), ("[]", {}, 400), ("{}", {}, 400),
    (b"\xff\xfe", {}, 400), ("[" * 900, {}, 400),
    (_body(organization_id=OTHER), {}, 400),
    (_body(member_email="a@b.test"), {}, 400),
    (_body(pad="x" * 1100), {}, 413),
    (_body() + " " * door.MAX_BODY_BYTES, {}, 413),
])
async def test_a_wrong_form_never_reaches_the_trade(trades, content, kw, status) -> None:
    r = await _post(content, **kw)
    assert r.status_code == status, r.text
    assert r.headers["cache-control"] == "no-store" and CODE not in r.text
    assert trades == []


async def test_a_body_of_the_cap_is_read(trades) -> None:
    assert (await _post(_body().ljust(door.MAX_BODY_BYTES))).status_code == 200


async def test_only_post_is_a_route(trades) -> None:
    for method in ("GET", "PUT", "DELETE"):
        assert (await _post(_body(), method=method)).status_code in (404, 405)
    assert trades == []


@pytest.mark.parametrize("error", [RuntimeError("x " + CODE), OSError("down " + CODE)])
async def test_an_error_is_503_and_names_no_value(trades, monkeypatch, error) -> None:
    async def broken(raw):
        raise error

    monkeypatch.setattr(foreman_enroll, "trade", broken)
    with capture_logs() as logs:
        r = await _post(_body())
    assert r.status_code == 503 and int(r.headers["retry-after"]) > 0
    assert r.json() == {"error": door.UNAVAILABLE}
    assert r.headers["cache-control"] == "no-store"
    assert logs and CODE not in repr(logs) + r.text


async def test_the_count_comes_before_the_body_with_its_own_route(trades, monkeypatch) -> None:
    asked: list[str] = []

    async def refusal(request, route):
        asked.append(route)
        return JSONResponse({"error": "slow_down"}, status_code=429)

    monkeypatch.setattr(oauth_limit, "refusal", refusal)
    assert (await _post(b"x" * 5000)).status_code == 429
    assert asked == [oauth_limit.ENROLL] and trades == []
    assert len({oauth_limit.ENROLL, oauth_limit.TOKEN, oauth_limit.REVOKE}) == 3


async def test_a_busy_turn_is_503_and_spends_nothing(trades, monkeypatch) -> None:
    @asynccontextmanager
    async def turn(request):
        raise oauth_turn.Busy(oauth_turn.QUEUE_FULL)
        yield

    monkeypatch.setattr(oauth_turn, "turn", turn)
    assert (await _post(_body())).status_code == 503
    assert trades == []


# ── The flag ────────────────────────────────────────────────────────────────


def _flags(monkeypatch, **kw: object) -> None:
    base = {"forge_enroll_orgs": "*", "forge_orgs": "*", "agent_box_health_orgs": "*",
            "agent_box_tokens_enabled": True, "agent_oauth_limit_enabled": True}
    for name, value in {**base, **kw}.items():
        monkeypatch.setattr(get_settings(), name, value)


def test_the_flag_counts_only_with_the_other_four(monkeypatch) -> None:
    _flags(monkeypatch)
    assert agent_oauth.forge_enroll_allowed(ORG)
    for off in ({"forge_enroll_orgs": ""}, {"forge_enroll_orgs": OTHER},
                {"forge_orgs": ""}, {"forge_orgs": OTHER},
                {"agent_box_health_orgs": ""}, {"agent_box_health_orgs": OTHER},
                {"agent_box_tokens_enabled": False}, {"agent_oauth_limit_enabled": False}):
        _flags(monkeypatch, **off)
        assert not agent_oauth.forge_enroll_allowed(ORG), off
    _flags(monkeypatch, forge_enroll_orgs=f" {ORG.upper()} ", forge_orgs=ORG)
    assert agent_oauth.forge_enroll_allowed(ORG) and not agent_oauth.forge_enroll_allowed(OTHER)
    for nothing in (None, "", "*", "x"):
        assert not agent_oauth.forge_enroll_allowed(nothing)


def test_the_flag_is_off_by_default_and_owner_only() -> None:
    assert Settings.model_fields["forge_enroll_orgs"].default == ""
    assert "FORGE_ENROLL_ORGS" in env_guard.PLATFORM_ENV_NAMES
    assert "forge_enroll_orgs" in flag_registry.OWNER_ONLY_FLAGS
    example = (REPO / ".env.example").read_text(encoding="utf-8")
    assert re.search(r"^FORGE_ENROLL_ORGS=$", example, re.M)


def _python() -> list[tuple[str, str]]:
    out = []
    for root in ("apps", "packages"):
        for p in (REPO / root).rglob("*.py"):
            rel = p.relative_to(REPO).as_posix()
            if not {"tests", ".venv", "node_modules"} & set(rel.split("/")):
                out.append((rel, p.read_text(encoding="utf-8", errors="replace")))
    return out


def test_one_module_reads_the_flag() -> None:
    readers = [rel for rel, s in _python()
               if re.search(r"\(\)\.forge_enroll_orgs|[\"']forge_enroll_orgs[\"']", s)]
    assert readers == ["packages/acb_auth/acb_auth/agent_oauth.py"]


def test_one_module_reads_and_writes_the_table() -> None:
    sql = re.compile(r"\b(?:FROM|INTO|UPDATE|JOIN)\s+agent_enroll_code\b", re.I)
    assert [rel for rel, s in _python() if sql.search(s)] == [
        "packages/acb_auth/acb_auth/foreman_enroll.py"]


def test_the_life_has_one_constant() -> None:
    """The open question SRV-Q2 is then one change."""
    assert foreman_enroll.CODE_LIFE_S == 600
    source = (REPO / "packages/acb_auth/acb_auth/foreman_enroll.py").read_text(encoding="utf-8")
    assert len(re.findall(r"\b600\b", source)) == 1
    [migration] = [p for p in (REPO / "infra/postgres").glob("[0-9]*.sql")
                   if "CREATE TABLE IF NOT EXISTS agent_enroll_code" in p.read_text("utf-8")]
    table = migration.read_text(encoding="utf-8").split("CREATE TABLE", 1)[1]
    assert "interval" not in table and "minutes" not in table


# ── The code and the setup code ─────────────────────────────────────────────


def test_the_form_of_a_code() -> None:
    codes = {foreman_enroll.new_code() for _ in range(200)}
    assert len(codes) == 200
    assert all(re.fullmatch(r"mec_[A-Za-z0-9_-]{43}", c) for c in codes)
    good = codes.pop()
    for bad in (good + "\n", good[:-1], good + "a", good.replace("mec_", "mbt_"), " " + good,
                good.encode(), None):
        assert not foreman_enroll.well_formed(bad)


def test_the_setup_code_is_the_one_that_foreman_reads() -> None:
    """``readCode`` of ``connect.mjs`` splits at the dots and checks each part."""
    src = REPO / "apps/connectors/foreman/src"
    connection = (src / "connection.mjs").read_text(encoding="utf-8")
    connect = (src / "connect.mjs").read_text(encoding="utf-8")
    token = re.search(r"TOKEN_RE = /(.+)/;", connection)
    project = re.search(r"const ORG = /(.+)/i;", connect)
    assert token and project and "= text.split('.');" in connect
    agent, runner = agent_tokens.new_box_token(), agent_tokens.new_box_token()
    parts = foreman_enroll.setup_code(agent, runner, ORG.upper()).split(".")
    assert parts == [agent, runner, ORG] and agent != runner
    assert re.match(token[1], agent) and re.match(token[1], runner)
    assert re.match(project[1], parts[2], re.I)


def test_no_repr_holds_a_secret() -> None:
    made = foreman_enroll.EnrollCode(id="i", code=CODE, expires_at=None)
    assert CODE not in repr(made) and SETUP not in repr(MADE)


# ── The daily delete ────────────────────────────────────────────────────────


async def test_the_daily_delete_is_registered_once_and_never_raises(monkeypatch) -> None:
    from gateway import enroll_code_prune
    from gateway.jobs import worker

    enroll_code_prune.register_prune()
    assert worker.prune_hooks.count(enroll_code_prune.prune_hook) == 1

    class Db:
        @asynccontextmanager
        async def _nested(self):
            yield

        def begin_nested(self):
            return self._nested()

        async def execute(self, *a):
            raise RuntimeError("holds " + CODE)

    with capture_logs() as logs:
        await enroll_code_prune.prune_hook(Db(), date(2027, 1, 1))
    assert [e["event"] for e in logs] == ["enroll_code.prune_failed"]
    assert CODE not in repr(logs)


def test_main_imports_the_daily_delete() -> None:
    tree = ast.parse((REPO / "apps/services/gateway/gateway/main.py").read_text("utf-8"))
    found = [n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
             and n.module == "gateway" and "enroll_code_prune" in [a.name for a in n.names]]
    assert len(found) == 1
