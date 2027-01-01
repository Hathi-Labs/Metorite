"""SRV-5a (task 7391): the wire of the work log and its readers (hermetic).

Spec: ``project-docs/specs/metorite_forge.md`` §23.5 B to F. The R8 half is
``tests/unit/test_forge_log_r8.py``.

**The mutations (R7).** ``L`` is ``routes/foreman_log.py`` and ``D`` is
``agent_edge/foreman_log_door.py``.

* W1. ``L`` drops ``extra="forbid"``. ``test_a_bad_body_is_refused``.
* W2. ``L`` :func:`_clean` keeps the invisible characters, or drops ``strict``.
  ``test_each_shared_case_of_the_mask``.
* W3. ``L`` :func:`_utc` lets the message of ``fromisoformat`` go up.
  ``test_no_refusal_repeats_the_body``.
* W4. ``MCP_ROUTES`` gains the read. ``test_no_agent_door_reads_the_log``.
* W5. A tool module names the table or the read.
  ``test_only_these_modules_name_the_log``.
* W6. ``D`` sends the answer of the gateway as it is.
  ``test_the_door_gives_three_keys``.
"""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
import structlog

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import agent_oauth
from acb_common import get_settings, secret_shapes, tool_refusals
from agent_edge import foreman_log_door
from agent_edge.app import create_app
from fastapi import FastAPI
from gateway.no_echo import NoEchoRoute
from gateway.routes import foreman_log
from pydantic import ValidationError
from skill_projects import manifest

from tests.unit.test_foreman_door import (  # noqa: F401 (one is a fixture)
    ORG,
    TOKEN,
    _lookup,
    _raises,
    door,
)

_REPO = Path(__file__).resolve().parents[2]
SID = str(uuid.uuid4())
AT = "2026-12-31T05:00:00.123Z"
MARK = "mark7391"


def said(text: str = "I read the task.", **over: Any) -> dict[str, Any]:
    return {"at": AT, "said": text, **over}


def step(**over: Any) -> dict[str, Any]:
    return {"at": AT, "k": "read", "n": 1, "failed": 0, **over}


def batch(*lines: dict[str, Any], **over: Any) -> dict[str, Any]:
    return {"start_id": SID, "seq": 0, "lines": list(lines or (said(), step())), **over}


def body(*batches: dict[str, Any], **over: Any) -> dict[str, Any]:
    return {"instance": "1" * 16, "batches": list(batches), **over}


# ── The body ────────────────────────────────────────────────────────────────


def test_a_good_body_passes_and_a_call_may_hold_no_batch() -> None:
    foreman_log.ForemanLogIn.model_validate(body(batch()))
    foreman_log.ForemanLogIn.model_validate(body())
    kinds = [step(k=k, n=9999) for k in foreman_log.STEP_KINDS]
    foreman_log.ForemanLogIn.model_validate(body(batch(*kinds)))
    assert len(foreman_log.STEP_KINDS) == 10


BAD: list[tuple[str, dict[str, Any]]] = [
    ("a key of the body", body(organization_id=MARK)),
    ("a key of a batch", body(batch(member_email=MARK))),
    ("a key of a said line", body(batch(said(path=MARK)))),
    ("a command in a step", body(batch(step(command=MARK)))),
    ("a line of both kinds", body(batch({**said(MARK), **step()}))),
    ("a line of no kind", body(batch({"at": AT}))),
    ("an unknown step", body(batch(step(k=MARK)))),
    ("n is 0", body(batch(step(n=0)))),
    ("n is over the cap", body(batch(step(n=10_000)))),
    ("n is a bool", body(batch(step(n=True)))),
    ("n is a text", body(batch(step(n=MARK)))),
    ("failed is below 0", body(batch(step(failed=-1)))),
    ("no time", body(batch({"said": MARK}))),
    ("a bad time", body(batch(said(at=MARK)))),
    ("a day that is no day", body(batch(said(at="2026-13-31T05:00:00Z")))),
    ("a time with no zone", body(batch(said(at="2026-12-31T05:00:00")))),
    ("no text", body(batch(said("")))),
    ("a text over the cap", body(batch(said(MARK * 126)))),
    ("a lone surrogate", body(batch(said(MARK + "\ud800")))),
    ("no line", body(batch(lines=[]))),
    ("51 lines", body(batch(*[step()] * 51))),
    ("a batch over 8 KB", body(batch(*[said(MARK * 100)] * 11))),
    ("13 batches", body(*[batch(seq=i) for i in range(13)])),
    ("seq is below 0", body(batch(seq=-1))),
    ("a bad order", body(batch(start_id=MARK))),
    ("a bad instance", body(instance=MARK)),
    ("no batches", {"instance": "1" * 16}),
]


@pytest.mark.parametrize("sent", [b for _, b in BAD], ids=[name for name, _ in BAD])
def test_a_bad_body_is_refused(sent: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        foreman_log.ForemanLogIn.model_validate(sent)


@pytest.mark.parametrize("sent", [b for _, b in BAD], ids=[name for name, _ in BAD])
async def test_no_refusal_repeats_the_body(sent: dict[str, Any]) -> None:
    app = FastAPI()

    async def take(payload: foreman_log.ForemanLogIn) -> dict[str, Any]:
        return {}
    app.router.add_api_route("/x", take, methods=["POST"], route_class_override=NoEchoRoute)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://x.test") as client:
        r = await client.post("/x", content=json.dumps(sent),
                              headers={"content-type": "application/json"})
    assert r.status_code == 422 and MARK not in r.text and "2026-13" not in r.text
    assert "command" not in r.text.replace("'command'", "")
    assert foreman_log.router.route_class is NoEchoRoute


def test_the_bytes_are_those_of_the_body_as_sent() -> None:
    """The caps read the wire form. One batch of 8,192 bytes passes, and one
    byte more is refused."""
    one = batch(*[said("x") for _ in range(9)])
    room = agent_oauth.FOREMAN_LOG_BATCH_BYTES - foreman_log._size(one)
    for line in one["lines"]:
        add = min(room, 999)
        line["said"] += "x" * add
        room -= add
    assert room == 0 and foreman_log._size(one) == 8192
    foreman_log.BatchIn.model_validate(one)
    one["seq"] = 10
    with pytest.raises(ValidationError, match="a batch is too large"):
        foreman_log.BatchIn.model_validate(one)


def test_a_full_call_asks_for_the_next_one_soon() -> None:
    def wait(*batches: dict[str, Any]) -> int:
        return foreman_log._wait_s(foreman_log.ForemanLogIn.model_validate(body(*batches)))
    assert wait() == wait(batch()) == 60
    assert wait(*[batch(seq=i) for i in range(12)]) == 20
    big = [said("x" * 950)] * 8
    assert wait(*[batch(*big, seq=i) for i in range(11)]) == 60
    assert wait(*[batch(*big, said("x" * 80), seq=i) for i in range(11)]) == 20


# ── The mask of the server ──────────────────────────────────────────────────


CASES = json.loads((_REPO / "tests/fixtures/work_log_mask_cases.json").read_text("ascii"))


@pytest.mark.parametrize("case", CASES["masked"], ids=lambda c: c["id"])
def test_each_shared_case_of_the_mask(case: dict[str, Any]) -> None:
    out = foreman_log._clean("".join(case["parts"]))
    assert not [s for s in case["leak"] if s in out] and case["leak"], out
    assert out == case["out"]
    assert foreman_log._clean(out) == out, "a second mask changes nothing"


@pytest.mark.parametrize("case", CASES["kept"], ids=lambda c: c["text"][:20])
def test_ordinary_text_stays(case: dict[str, Any]) -> None:
    assert foreman_log._clean(case["text"]) == case["out"] == " ".join(case["text"].split())


def test_each_shape_over_a_break_has_a_hint() -> None:
    """``_broken`` lets the shapes read the glued lines only after a hint. So a
    new shape needs a shared case, and its hint. Mutation: drop one hint."""
    glued = [re.sub(r"\s*\n\s*", "", "".join(c["parts"])) for c in CASES["masked"]]
    for rx in secret_shapes._BREAK_SHAPES:
        hits = [m.group() for text in glued for m in rx.finditer(text)]
        if not hits:  # the password shape matches the value alone
            hits = ["passw"] if rx is secret_shapes._PASSWORD_VALUE else []
        assert hits, f"no shared case for {rx.pattern[:60]}"
        assert rx is secret_shapes._PASSWORD_VALUE or all(
            secret_shapes._BREAK_HINT.search(h) for h in hits), rx.pattern[:60]


def test_plain_lines_do_not_reach_the_shapes(monkeypatch) -> None:
    """The cost of a break: 125 short lines with no key prefix run no shape."""
    class Never:
        def finditer(self, text: str) -> Any:
            raise AssertionError("a shape read a line with no hint")
    monkeypatch.setattr(secret_shapes, "_BREAK_SHAPES", (Never(),))
    assert secret_shapes._broken("token:a\n" * 125), "a pair needs no shape"
    assert secret_shapes._broken("I read it.\n" * 80) == []


def test_the_mask_of_a_hostile_text_is_quick() -> None:
    from tests.unit._linear_time import assert_linear
    for piece in ("s\n", "sk-\n", "token=", 'token:"', "1&token=x", "a-", "password: a\n",
                  "mbt_", "mbt_a\n", "aB3-", "AAAA1", "a" * 43 + " ", "AKIA\n"):
        assert_linear(lambda n, p=piece: (
            lambda t=(p * n)[:n]: tool_refusals.scrub_text(t, strict=True)), 20_000)


def test_the_other_users_of_the_scrub_keep_their_rule() -> None:
    """Only the log asks for the strict rule. The views that refuse a save, a
    clone or a run do not hold the new vendor forms."""
    text = "client_" + "secret=Zq7Xw9Kd2Lm4"
    assert tool_refusals.scrub_text(text) == text
    assert foreman_log._clean(text) == "client_secret=<secret removed>"
    new = "gl" + "pat-" + "Zq7Xw9Kd2Lm4Pv8RtB5n"
    assert tool_refusals.scrub_text(new) == "<secret removed>"
    assert not secret_shapes.looks_like_secret(new) and not secret_shapes.holds_code_key_shape(new)


def test_the_tokens_that_metorite_makes_go() -> None:
    """Real makers, so a new length or prefix is red here. Mutation: drop the
    row of the prefixes, or ``_BARE_TOKEN``."""
    from acb_auth import agent_download_link, agent_tokens, agent_upload_link, connector_pairing
    tail = "Zq7Xw9Kd2Lm4Pv8RJ6sF1gY0aEiO2uQ5tB5nC3hJ1mW"
    assert len(agent_tokens.new_token()) == len(tail) == 43
    for prefix in (agent_tokens.BOX_TOKEN_PREFIX, connector_pairing.CREDENTIAL_PREFIX,
                   agent_download_link.PREFIX, agent_upload_link.PREFIX, ""):
        assert foreman_log._clean(f"a {prefix}{tail} b") == "a <secret removed> b", prefix


def test_the_text_is_plain() -> None:
    assert foreman_log._clean("one\ntwo\tthree") == "one two three"
    assert foreman_log._clean("ask vj@example.com") == "ask <address removed>"
    assert len(foreman_log._clean("word " * 300)) <= 1000


def test_the_time_of_a_line_stays_between_the_order_and_now() -> None:
    first = foreman_log.datetime.fromisoformat("2026-12-31T05:00:00+00:00")
    last = foreman_log.datetime.fromisoformat("2026-12-31T06:00:00+00:00")
    for sent, kept in (("2020-01-01T00:00:00+00:00", first), ("2099-01-01T00:00:00+00:00", last),
                       ("2026-12-31T05:30:00+00:00", None)):
        assert foreman_log._held(sent, first, last) == (kept.isoformat() if kept else sent)


# ── Who reads the log ───────────────────────────────────────────────────────


def test_the_door_is_a_box_pair_with_no_tool() -> None:
    pair = ("POST", "/foreman/log")
    assert pair[1] == agent_oauth.FOREMAN_LOG_ROUTE == foreman_log_door.PATH
    assert agent_oauth.BOX_WRITE_ROUTES[pair] == agent_oauth.BOX_RUNNER
    assert pair in agent_oauth.MCP_WRITE_ROUTES


def test_no_agent_door_reads_the_log() -> None:
    """Branch 0 refuses each GET that is not in ``MCP_ROUTES``. The chat map
    holds the read as class X, so no tool serves it."""
    path = "/projects/agent-runs/{run_id}/log"
    assert path in {r.path for r in foreman_log.read_router.routes}
    for pair in (*agent_oauth.MCP_ROUTES, *agent_oauth.BOX_READ_ROUTES):
        assert not pair[1].endswith("/log") or pair == ("POST", "/foreman/log"), pair
        assert "work-log" not in pair[1], pair
    row = next(r for r in manifest.MANIFEST if r.path == path)
    assert row.cls == "X" and not row.tool and row.reason


#: Each source file that names the table, its store, or its two read paths.
#: ⚠️ Never add a tool, a prompt, a search, a knowledge or a notice module: the
#: text comes from an agent, and it is display data (§23.5 E).
NAMES_THE_LOG = {
    "apps/services/agent_edge/agent_edge/app.py",
    "apps/services/agent_edge/agent_edge/foreman_door.py",
    "apps/services/agent_edge/agent_edge/foreman_log_door.py",
    "apps/services/gateway/gateway/agent_log_prune.py",
    "apps/services/gateway/gateway/main.py",
    "apps/services/gateway/gateway/no_echo.py",
    "apps/services/gateway/gateway/routes/admin/__init__.py",
    "apps/services/gateway/gateway/routes/admin/agent_work_log.py",
    "apps/services/gateway/gateway/routes/foreman_log.py",
    "packages/acb_auth/acb_auth/agent_oauth.py",
    "packages/acb_common/acb_common/app_manifests/projects.py",
    "packages/acb_common/acb_common/flag_registry.py",
    # SRV-5d: the two parity rows of the admin switch name its BFF path. The
    # rows hold no text of a log, and no tool stands behind them.
    "packages/acb_skills/acb_skills/chat_parity.py",
}
_NAME = re.compile(r"pm_agent_run_log|foreman_log|foreman/log|agent[_-]work[_-]log"
                   r"|agent-runs/[^\s\"'`]+/log\b")


def test_only_these_modules_name_the_log() -> None:
    hits = {p.relative_to(_REPO).as_posix()
            for root in ("apps", "packages", "skills") for p in (_REPO / root).rglob("*.py")
            if "node_modules" not in p.parts and ".venv" not in p.parts
            and _NAME.search(p.read_text(encoding="utf-8"))}
    assert hits == NAMES_THE_LOG


def test_one_module_holds_each_statement_over_the_table() -> None:
    sql = re.compile(r"(?:INTO|UPDATE|FROM|JOIN)\s+pm_agent_run_log\b")
    hits = {p for p in NAMES_THE_LOG if sql.search((_REPO / p).read_text(encoding="utf-8"))}
    assert hits == {"apps/services/gateway/gateway/routes/foreman_log.py"}
    source = Path(foreman_log.__file__).read_text(encoding="utf-8")
    assert not re.search(r"(?:INTO|UPDATE)\s+pm_agent_runs?\b", source)
    assert "UPDATE pm_agent_run_starts" not in source and source.count("FOR UPDATE") == 2
    assert "FOR UPDATE" in foreman_log._SETTING_LOCK_SQL


def test_the_migration_is_expand_only() -> None:
    found = [p for p in (_REPO / "infra" / "postgres").glob("[0-9]*.sql")
             if "CREATE TABLE IF NOT EXISTS pm_agent_run_log" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    sql = "\n".join(ln for ln in found[0].read_text(encoding="utf-8").splitlines()
                    if not ln.lstrip().startswith("--"))
    assert set(re.findall(r"ALTER TABLE\s+(\w+)", sql)) == {"pm_agent_run_log"}
    assert "FORCE  ROW LEVEL SECURITY" in sql and "WITH CHECK" in sql
    for word in ("DROP TABLE", "DROP COLUMN", "RENAME", "DELETE FROM", "ALTER COLUMN", "INSERT INTO"):
        assert word not in sql.upper(), word
    assert "email" not in sql, "the table has no person column"


def test_the_prune_is_one_hook_of_the_job_worker() -> None:
    from gateway import agent_log_prune
    from gateway.jobs import worker
    agent_log_prune.register_prune()
    assert worker.prune_hooks.count(agent_log_prune.prune_hook) == 1


def test_the_start_of_the_gateway_adds_the_delete() -> None:
    """A source check. The lifespan imports the module before it starts the
    worker, and the import adds the hook. Mutation: drop either one."""
    import ast

    import gateway.main as gm
    from gateway import agent_log_prune
    tree = ast.parse(Path(gm.__file__).read_text(encoding="utf-8"))
    start, = [n for n in ast.walk(tree)
              if isinstance(n, ast.AsyncFunctionDef) and "lifespan" in n.name
              and any(getattr(getattr(c, "func", None), "id", "") == "start_job_worker"
                      for c in ast.walk(n))]
    added, = [n.lineno for n in ast.walk(start) if isinstance(n, ast.ImportFrom)
              and n.module == "gateway" and "agent_log_prune" in [a.name for a in n.names]]
    runs, = [n.lineno for n in ast.walk(start)
             if getattr(getattr(n, "func", None), "id", "") == "start_job_worker"]
    assert added < runs
    hook = ast.parse(Path(agent_log_prune.__file__).read_text(encoding="utf-8"))
    assert "register_prune()" in [ast.unparse(n) for n in hook.body]


def test_the_log_is_on_only_while_the_delete_can_run(monkeypatch) -> None:
    """The one decision. An admin who turned it on reads why it does not work.
    The worker must be on, and it must hold the delete of the log."""
    from gateway import agent_log_prune
    from gateway.jobs import worker
    assert agent_log_prune.prune_hook.__module__ == foreman_log._DELETE_MODULE
    setting = foreman_log.WorkLogSetting(on=True)
    for on in (False, True):
        monkeypatch.setattr(get_settings(), "job_queue", on)
        assert setting.works is on and not foreman_log.WorkLogSetting().works
        said = setting.as_dict()
        assert said["on"] and said["works"] is on
        assert said["why"] == (None if on else foreman_log.NO_DELETE)
    others = [h for h in worker.prune_hooks if h is not agent_log_prune.prune_hook]
    monkeypatch.setattr(worker, "prune_hooks", others)
    assert not setting.works and setting.as_dict()["why"] == foreman_log.NO_DELETE
    source = Path(foreman_log.__file__).read_text(encoding="utf-8")
    assert "setting.on" not in source.replace("setting.on,", "")


def test_a_stored_value_of_another_shape_is_off() -> None:
    def read(value: Any) -> foreman_log.WorkLogSetting:
        return foreman_log._setting(
            type("Row", (), {"value": value, "updated_by": None, "updated_at": None}))
    assert not foreman_log._setting(None).on
    assert read({"on": True, "days": 7}) == foreman_log.WorkLogSetting(on=True, days=7)
    assert read('{"on": true, "days": 1}').on
    for bad in ({"on": True}, {"on": True, "days": 31}, {"on": True, "days": True},
                {"on": "yes", "days": 7}, [], "x", None):
        assert not read(bad).on and read(bad).days in (7, 30), bad


# ── The edge door ───────────────────────────────────────────────────────────

ON = {"on": True, "wait_s": 60, "gone": [SID]}


@pytest.fixture
def edge(door, monkeypatch):  # noqa: F811 (a fixture)
    monkeypatch.setattr(get_settings(), "forge_log_orgs", ORG, raising=False)
    door.answer = httpx.Response(200, json=ON)
    return door


async def call(token: str = TOKEN, *, content: bytes | None = None,
               kind: str = "application/json", query: str = "") -> httpx.Response:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()),
                                 base_url="http://edge.test") as client:
        r = await client.post(
            foreman_log_door.PATH + query,
            content=json.dumps(body(batch(said(MARK)))) if content is None else content,
            headers={"content-type": kind, "authorization": f"Bearer {token}"})
    assert r.headers["cache-control"] == "no-store"
    return r


async def test_the_door_gives_three_keys(edge) -> None:
    edge.answer = httpx.Response(200, json={**ON, "lines": MARK})
    r = await call()
    assert (r.status_code, r.json()) == (200, ON)
    sent, = edge.sent
    assert (sent.method, sent.url.path) == ("POST", "/foreman/log")
    assert json.loads(sent.content) == body(batch(said(MARK)))


@pytest.mark.parametrize("flag", ["forge_log_orgs", "agent_box_health_orgs"])
async def test_a_flag_off_is_404_and_no_call(edge, monkeypatch, flag) -> None:
    for orgs in ("", str(uuid.uuid4())):
        monkeypatch.setattr(get_settings(), flag, orgs)
        r = await call(content=b"x" * 200_000)
        assert (r.status_code, r.json()) == (404, {"detail": "Not Found"})
    assert edge.sent == []


async def test_who_may_call_the_door(edge) -> None:
    assert (await call("mbt_" + "Z" * 43)).status_code == 401
    edge.live[TOKEN] = _lookup(credential="oauth")
    r = await call()
    assert (r.status_code, r.json()) == (403, {"error": "box_only"}) and edge.sent == []


async def test_the_shape_of_a_request(edge) -> None:
    assert (await call(kind="text/plain")).status_code == 400
    assert (await call(query="?a=1")).status_code == 400
    assert (await call(content=b"[]")).status_code == 400
    cap = agent_oauth.FOREMAN_LOG_BODY_BYTES
    assert cap == 96 * 1024
    full = b'{"a":"' + b"x" * (cap - 8) + b'"}'
    assert (await call(content=full + b" ")).status_code == 413 and edge.sent == []
    assert (await call(content=full)).status_code == 200


async def test_no_answer_and_no_log_line_holds_the_body(edge, monkeypatch, caplog) -> None:
    texts: list[str] = []
    with structlog.testing.capture_logs() as logs:
        for answer, status in (
                (httpx.Response(200, json={**ON, "gone": [MARK]}), 503),
                (httpx.Response(200, json={**ON, "on": MARK}), 503),
                (httpx.Response(200, json={**ON, "wait_s": -1}), 503),
                (httpx.Response(422, json={"detail": MARK}), 422),
                (httpx.Response(429, json={"detail": MARK}), 429),
                (httpx.Response(404, json={"detail": MARK}), 404),
                (httpx.Response(500, json={"detail": MARK}), 503),
                (httpx.ReadTimeout(MARK), 503)):
            edge.answer = answer
            r = await call()
            assert r.status_code == status, answer
            texts.append(r.text)
        monkeypatch.setattr(foreman_log_door, "gateway_write", _raises(RuntimeError(MARK)))
        r = await call()
        assert r.status_code == 503
    assert "agent_edge.foreman_log_failed" in {line["event"] for line in logs}
    assert MARK not in json.dumps(logs, default=str) + caplog.text + "".join([*texts, r.text])
