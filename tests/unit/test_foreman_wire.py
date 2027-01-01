"""FORGE-4a (task 5957): the wire of the Foreman (hermetic).

Spec: ``project-docs/specs/metorite_forge.md`` §4.2 and §15: "An order holds
ids, numbers and closed words only". The R8 half is
``tests/unit/test_foreman_sync_r8.py``.

**The mutations (R7).** ``S`` is ``routes/projects/agent_run_starts.py`` and
``F`` is ``routes/foreman_sync.py``.

* W1. ``S`` :func:`_take_orders` adds a key to an order, such as ``prompt``.
  ``test_the_two_orders_hold_their_keys_and_no_other``.
* W2. ``F`` drops ``extra="forbid"``. ``test_an_unknown_key_is_refused``.
* W3. ``F`` :func:`_label` drops the backslash. ``test_each_cap_is_held``.
* W4. ``routes/box_health.py`` ``CLI_UPDATE_WORDS`` gains a word that the
  migration does not hold. ``test_the_update_words_are_those_of_the_migration``.
* W5. ``apps/connectors/foreman/src/forge.mjs`` ``agentsNow`` sends another
  word, another key or no ``takes_tasks``.
  ``test_the_real_report_of_the_foreman_fits_the_model_and_the_rule``.
* W6. ``foremanInstallBuild.mjs`` names the files with another key than ``files``.
  ``test_the_engine_of_an_update_is_the_bundle_of_the_installer``.
* W7. ``apps/connectors/foreman/src/needsupdate.mjs`` ``NEEDS_UPDATE`` and
  ``forge_checks.CLI_NEEDS_UPDATE_PATTERN`` differ.
  ``test_the_pattern_of_needs_update_is_equal_on_both_sides``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import agent_oauth
from acb_common import get_settings
from gateway import agent_place_ready
from gateway.routes import box_health, foreman_sync
from gateway.routes.projects import agent_run_starts as starts
from gateway.routes.projects import forge_checks
from pydantic import ValidationError

_REPO = Path(__file__).resolve().parents[2]
_GATEWAY = _REPO / "apps" / "services" / "gateway" / "gateway"

GOOD: dict[str, Any] = {
    "instance": "0123456789abcdef", "machine": "0123456789abcdef" * 2,
    "foreman_version": "0.4.0",
    "agents": [{"agent": "claude", "version": "2.1.333", "signed_in": "yes", "proof": "live"}],
    "folders": [{"label": "Metorite", "project_id": str(uuid.uuid4())}],
    "jobs": [{"start_id": str(uuid.uuid4()), "state": "running",
              "subagents": {"running": 2}, "commit_sha": "abcdef1"}],
    "mem_free_mb": 2048, "os": "linux", "host_label": "vj-pc",
}


def _job(**over: Any) -> dict[str, Any]:
    return {"start_id": str(uuid.uuid4()), "state": "running", **over}


def _update(**over: Any) -> dict[str, Any]:
    return {"order_id": str(uuid.uuid4()), "state": "ended", "result": "updated", **over}


def _with(**over: Any) -> dict[str, Any]:
    return {**GOOD, **over}


def test_the_good_report_passes_and_holds_the_health_fields() -> None:
    got = foreman_sync.ForemanSyncIn.model_validate(GOOD)
    assert got.mem_free_mb == 2048 and got.jobs[0].subagents.running == 2
    assert set(box_health.BoxHealthIn.model_fields) < set(foreman_sync.ForemanSyncIn.model_fields)
    assert set(foreman_sync.ForemanSyncIn.model_fields) - set(
        box_health.BoxHealthIn.model_fields) == {
            "instance", "machine", "foreman_version", "agents", "folders", "jobs",
            "cli_updates", "cli_update"}


@pytest.mark.parametrize("key", [
    "organization_id", "connection_id", "seat_connection_id", "member_email", "prompt"])
def test_an_unknown_key_is_refused(key: str) -> None:
    """R5: the body names no seat, no member and no organization."""
    for bad in (
        _with(**{key: "x"}),
        _with(agents=[{"agent": "claude", key: "x"}]),
        _with(folders=[{"label": "a", "project_id": str(uuid.uuid4()), key: "x"}]),
        _with(jobs=[_job(**{key: "x"})]),
        _with(jobs=[_job(subagents={key: 1})]),
        _with(cli_update=_update(**{key: "x"})),
    ):
        with pytest.raises(ValidationError):
            foreman_sync.ForemanSyncIn.model_validate(bad)


@pytest.mark.parametrize("value", ["2.1.326", "999999.999999.999999", "unknown"])
def test_a_cli_may_say_that_it_needs_an_update(value: str) -> None:
    """CLI-4a (§20.8)."""
    got = foreman_sync.ForemanSyncIn.model_validate(
        _with(agents=[{"agent": "claude", "version": "2.1.300", "needs_update": value}]))
    assert len(value) <= agent_oauth.FOREMAN_VERSION_MAX
    assert foreman_sync._agent(got.agents[0]) == {
        "agent": "claude", "version": "2.1.300", "signed_in": "unknown", "proof": "untested",
        "needs_update": value}


@pytest.mark.parametrize("sent", [{}, {"needs_update": None}])
def test_with_no_needs_update_the_stored_item_is_as_before(sent: dict[str, Any]) -> None:
    """CLI-4a: the key stays out, and a null of another key stays in."""
    got = foreman_sync.ForemanSyncIn.model_validate(_with(agents=[{"agent": "claude", **sent}]))
    assert foreman_sync._agent(got.agents[0]) == {
        "agent": "claude", "version": None, "signed_in": "unknown", "proof": "untested"}


@pytest.mark.parametrize(("sent", "stored"), [
    ({}, {}), ({"takes_tasks": None, "blocked": None}, {}),
    ({"takes_tasks": True}, {"takes_tasks": True}),
    ({"takes_tasks": False, "blocked": "room"}, {"takes_tasks": False, "blocked": "room"}),
    ({"blocked": "account"}, {"blocked": "account"}),
    ({"blocked": "sign_in"}, {"blocked": "sign_in"})])
def test_a_cli_says_if_it_takes_tasks_and_what_blocks_it(
        sent: dict[str, Any], stored: dict[str, Any]) -> None:
    """FORGE-READY (§21.3). An absent key stays out of the stored item, so the
    row of an older Foreman is as before."""
    got = foreman_sync.ForemanSyncIn.model_validate(_with(agents=[{"agent": "claude", **sent}]))
    assert foreman_sync._agent(got.agents[0]) == {
        "agent": "claude", "version": None, "signed_in": "unknown", "proof": "untested", **stored}


#: One report of the real Foreman for each state of the machine (READY-1b).
_FOREMAN_REPORTS = """
import fs from 'node:fs';
import path from 'node:path';
const { BLOCKED, bodyOf, newForeman } = await import('./src/forge.mjs');
const cli = (agent, signed_in) => ({ agent, version: '1.2.3', signed_in, proof: 'live' });
const rows = [cli('claude', 'yes'), cli('codex', 'yes'), cli('gemini', 'unknown')];
const say = (agents = rows, uid = 1000) => bodyOf(newForeman({
  machine: 'a'.repeat(32), folders: [], agents, accounts: null, say: () => {},
  sys: { platform: 'linux', uid } }), []);
const out = { ready: say(), sign_in: say([cli('claude', 'unknown'), ...rows.slice(1)]),
  admin: say(rows, 0), many: say(Array.from({ length: 9 }, (_, i) => cli(`cli${i}`, 'yes'))) };
process.env.FOREMAN_TEST_FREE_MB = '1';
out.room = say();
process.env.FOREMAN_TEST_FREE_MB = '999999';
const dir = path.join(process.env.FOREMAN_HOME, 'jobs', '0a0a0a0a');
fs.mkdirSync(dir, { recursive: true });
const at = new Date().toISOString();
fs.writeFileSync(path.join(dir, 'job.json'), JSON.stringify(
  { id: '0a0a0a0a', agent: 'claude', status: 'failed', startedAt: at, endedAt: at }));
fs.writeFileSync(path.join(dir, 'result.json'), JSON.stringify({ limit: 'x' }));
out.account = say();
fs.rmSync(path.join(dir, 'result.json'));
fs.writeFileSync(path.join(dir, 'job.json'), JSON.stringify(
  { id: '0a0a0a0a', agent: 'claude', status: 'failed', startedAt: at, endedAt: at,
    tooOld: { needs: '1.3.0', from: '1.2.3', at } }));
out.old = say();
process.stdout.write(JSON.stringify({ words: BLOCKED, out }));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_real_report_of_the_foreman_fits_the_model_and_the_rule(tmp_path: Path) -> None:
    """READY-1b (§21.3, Y9). The body that the Foreman makes passes the closed
    model, and the one rule of a ready place reads the state that it means."""
    env = {**os.environ, "FOREMAN_HOME": str(tmp_path), "FOREMAN_TEST": "1",
           "FOREMAN_TEST_FREE_MB": "999999",
           # No real CLI of this machine runs: Foreman finds no program at all.
           "PATH": str(tmp_path)}
    done = subprocess.run(
        [str(shutil.which("node")), "--input-type=module", "-e", _FOREMAN_REPORTS],
        cwd=_REPO / "apps" / "connectors" / "foreman", env=env,
        capture_output=True, text=True, encoding="utf-8", timeout=60, check=True)
    said = json.loads(done.stdout)
    assert tuple(said["words"]) == agent_place_ready.BLOCKED_WORDS
    codes = {}
    for state, body in said["out"].items():
        report = foreman_sync.ForemanSyncIn.model_validate(body)
        rows = [foreman_sync._agent(a) for a in report.agents]
        assert rows == body["agents"], "the store loses no key"
        assert all(isinstance(row["takes_tasks"], bool) for row in rows)
        codes[state] = agent_place_ready.place_ready(agent_place_ready.Machine(clis=rows))
    assert {state: verdict.code for state, verdict in codes.items()} == {
        "ready": None, "sign_in": "sign_in", "room": "room", "account": "account",
        "admin": "agent_missing", "many": "agent_missing", "old": None}
    assert said["out"]["old"]["agents"][0]["needs_update"] == "1.3.0"
    assert codes["ready"].cli == "claude" and codes["account"].about == "claude"


@pytest.mark.parametrize("over", [
    {"instance": "0123456789ABCDEF"}, {"instance": "0" * 15}, {"instance": "0" * 16 + "\n"},
    {"machine": "0" * 31}, {"machine": "g" * 32},
    {"foreman_version": ""}, {"foreman_version": "1" * 21}, {"foreman_version": "1\u202e"},
    {"agents": [{"agent": f"a{n}"} for n in range(9)]},
    {"agents": [{"agent": "Claude Code"}]}, {"agents": [{"agent": "a", "signed_in": True}]},
    {"agents": [{"agent": "a", "proof": "sure"}]},
    *({"agents": [{"agent": "claude", "needs_update": bad}]} for bad in (
        "", "2.1", "2.1.326.1", "v2.1.326", "2.1.x", "Unknown", "soon", " 2.1.326",
        "2.1.326\n", "2.1.\u202e326", "unknown\x00", "\u0662.1.326", "1234567.0.0",
        "2.1." + "9" * 20, 2, True, ["2.1.326"])),
    *({"agents": [{"agent": "claude", "takes_tasks": bad}]} for bad in ("true", 1, 0, "yes", [])),
    *({"agents": [{"agent": "claude", "blocked": bad}]} for bad in (
        "", "Room", "limit", "signed_out", True, ["room"], "room\n")),
    {"folders": [{"label": "a", "project_id": str(uuid.uuid4())}] * 33},
    {"folders": [{"label": "/home/vj", "project_id": str(uuid.uuid4())}]},
    {"folders": [{"label": "C:\\work", "project_id": str(uuid.uuid4())}]},
    {"folders": [{"label": "a" * 81, "project_id": str(uuid.uuid4())}]},
    {"folders": [{"label": "", "project_id": str(uuid.uuid4())}]},
    {"folders": [{"label": "a\x07", "project_id": str(uuid.uuid4())}]},
    {"folders": [{"label": "a", "project_id": "not-a-uuid"}]},
    {"jobs": [_job() for _ in range(65)]},
    {"jobs": [_job(start_id="x")]}, {"jobs": [_job(state="waiting")]},
    {"jobs": [_job(state="ended", result="fine")]},
    {"jobs": [_job(state="refused", result="done")]},
    {"jobs": [_job(result="done")]},
    {"jobs": [_job(commit_sha="HEAD")]}, {"jobs": [_job(subagents={"running": -1})]},
    {"jobs": [_job(subagents={"running": True})]},
    {"mem_free_mb": -1},
    {"cli_updates": [f"a{n}" for n in range(9)]}, {"cli_updates": ["Claude Code"]},
    {"cli_updates": ["claude\n"]}, {"cli_updates": "claude"}, {"cli_updates": [1]},
    {"cli_update": _update(order_id="x")}, {"cli_update": _update(state="taken")},
    {"cli_update": _update(state="waiting", result=None)},
    {"cli_update": _update(result=None)}, {"cli_update": _update(result="2.1.357")},
    {"cli_update": _update(result="busy")},
    {"cli_update": _update(state="refused")},
    {"cli_update": _update(state="refused", result=None)},
    {"cli_update": _update(state="running")},
    {"cli_update": [_update()]},
])
def test_each_cap_is_held(over: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        foreman_sync.ForemanSyncIn.model_validate(_with(**over))


def test_the_pattern_of_needs_update_is_equal_on_both_sides() -> None:
    """CLI-4b (§20.8, N13). Foreman checks its value with the pattern of the
    server, so no value of it makes the server refuse the whole report."""
    text = (_REPO / "apps/connectors/foreman/src/needsupdate.mjs").read_text(encoding="utf-8")
    found = re.findall(r"^export const NEEDS_UPDATE = /(.+)/;$", text, re.M)
    assert [p.replace(r"\/", "/") for p in found] == [forge_checks.CLI_NEEDS_UPDATE_PATTERN]


def test_the_closed_words_are_those_of_the_migration() -> None:
    assert starts.JOB_STATES == ("running", "stopping", "ended", "refused")
    sql = next(p for p in (_REPO / "infra" / "postgres").glob("[0-9]*.sql")
               if "CREATE TABLE IF NOT EXISTS pm_agent_run_starts" in p.read_text(
                   encoding="utf-8")).read_text(encoding="utf-8")
    for word in starts.JOB_RESULTS:
        assert f"'{word}'" in sql, word
    assert all(re.fullmatch(r"[a-z][a-z_]{0,39}", w) for w in starts.JOB_REFUSALS)
    for word in (*starts.JOB_RESULTS, None):
        foreman_sync.ForemanJobIn.model_validate(_job(state="ended", result=word))
    for word in (*starts.JOB_REFUSALS, None):
        foreman_sync.ForemanJobIn.model_validate(_job(state="refused", result=word))


def test_the_update_words_are_those_of_the_migration() -> None:
    """CLI-3b (§20.6). The model takes each word in its own state only, and
    the CHECK holds the same lists."""
    assert box_health.CLI_UPDATE_WORDS == {
        "running": (),
        "ended": ("updated", "unchanged", "failed", "returned", "broken", "lost"),
        "refused": ("not_allowed", "not_installed", "not_native", "no_version", "busy",
                    "admin", "bad_order")}
    sql = re.sub(r"\s+", " ", _cli_order_migration())
    for state, words in box_health.CLI_UPDATE_WORDS.items():
        for word in words or (None,):
            foreman_sync.ForemanSyncIn.model_validate(
                _with(cli_update=_update(state=state, result=word)))
        if words:
            listed = ", ".join(f"'{word}'" for word in words)
            assert f"cli_order_state = '{state}' THEN cli_order_result IN ( {listed})" in sql


def test_a_report_may_name_a_cli_that_the_server_does_not_update() -> None:
    """CLI-3b. A newer Foreman never gets a 422 for its list."""
    got = foreman_sync.ForemanSyncIn.model_validate(_with(cli_updates=["claude", "custom:x"]))
    assert got.cli_updates == ["claude", "custom:x"]
    assert foreman_sync.ForemanSyncIn.model_validate(GOOD).cli_updates is None


def test_the_keys_of_an_update_order() -> None:
    """CLI-3b. An order holds an id and a word of the fixed list, no more."""
    assert agent_oauth.UPDATE_ORDER_KEYS == ("order_id", "agent")
    assert agent_oauth.UPDATE_CLI_KEYS == ("claude",)
    returned = box_health._CLI_TAKE_SQL.split("RETURNING")[1]
    assert re.findall(r"AS (\w+)", returned.replace("AS text", "")) == list(
        agent_oauth.UPDATE_ORDER_KEYS)
    # The SQL text holds the open states, and the tuple holds the same ones.
    states = ", ".join(f"'{state}'" for state in box_health.CLI_OPEN_STATES)
    assert f"NOT IN ({states})" in box_health._CLI_ORDER_SQL


def _cli_order_migration() -> str:
    found = [p for p in (_REPO / "infra" / "postgres").glob("[0-9]*.sql")
             if "ADD COLUMN IF NOT EXISTS cli_order_id" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    return "\n".join(ln for ln in found[0].read_text(encoding="utf-8").splitlines()
                     if not ln.lstrip().startswith("--"))


def test_the_cli_order_migration_is_expand_only() -> None:
    sql = _cli_order_migration()
    assert re.findall(r"ADD COLUMN IF NOT EXISTS (\w+)\s+(\w+)", sql) == [
        ("cli_updates", "JSONB"), ("cli_order_id", "UUID"), ("cli_order_agent", "TEXT"),
        ("cli_order_state", "TEXT"), ("cli_order_result", "TEXT"),
        ("cli_order_at", "TIMESTAMPTZ"), ("cli_order_taken_at", "TIMESTAMPTZ"),
        ("cli_order_ended_at", "TIMESTAMPTZ")]
    for word in ("DROP ", "RENAME", "DELETE FROM", "UPDATE ", "ALTER COLUMN", "CREATE TABLE",
                 "DEFAULT", "INSERT ", "POLICY", "GRANT", "ROW LEVEL SECURITY"):
        assert word not in sql.upper(), word
    assert set(re.findall(r"ALTER TABLE\s+(\w+)", sql)) == {"agent_box_health"}
    assert sql.count("NOT VALID") == sql.count("VALIDATE CONSTRAINT") == 2
    assert "SET LOCAL lock_timeout" in sql


def test_an_unknown_count_stays_out_and_is_never_zero() -> None:
    job = foreman_sync.ForemanJobIn.model_validate(_job(subagents={"done": 1, "failed": None}))
    out = foreman_sync._job(job)
    assert out["subagents"] == '{"done": 1}' and out["commit_sha"] is None


_ENGINE_JS = r'''
const [build, get, check, root] = process.argv.slice(1);
const { buildForemanInstall, readForemanSources } = await import(build);
const { engineFiles } = await import(get);
const { checkFiles } = await import(check);
const { createHash } = await import("node:crypto");
const source = readForemanSources(root);
// A checkout on Windows can have other line ends, and the installers must be plain.
for (const k of ["sh", "ps1", "boot"]) source[k] = source[k].replaceAll("\r\n", "\n");
const files = Object.entries(source.files).map(([path, text]) => ({ platform: "any", path,
  size: Buffer.byteLength(text), sha256: createHash("sha256").update(text).digest("hex") }));
const offer = { why: null, version: JSON.parse(source.files["package.json"]).version, date: "", files };
const bundle = buildForemanInstall({ ...source, appHost: "app.example.com" })["bundle.json"];
const got = engineFiles(offer, Buffer.from(bundle));
checkFiles(offer, got);
console.log(JSON.stringify([...got.keys()]));
'''


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_the_engine_of_an_update_is_the_bundle_of_the_installer() -> None:
    """APP-4c-1 (§22.5 U16). ``/foreman/update/engine`` serves the file that the
    install command gets, and the program that already runs must read it."""
    foreman = _REPO / "apps/connectors/foreman"
    update = foreman / "src/selfupdate"
    build = _REPO / "workbench/control_plane/src/lib/foremanInstallBuild.mjs"
    run = subprocess.run(
        [shutil.which("node") or "node", "--input-type=module", "-e", _ENGINE_JS, build.as_uri(),
         (update / "get.mjs").as_uri(), (update / "check.mjs").as_uri(), str(foreman)],
        capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert run.returncode == 0, run.stderr
    names = json.loads(run.stdout)
    assert {"foreman.mjs", "package.json", "src/selfupdate/get.mjs",
            "src/selfupdate/state.mjs"} <= set(names)


class _Db:
    """A fake session. Each statement gives the rows that the test names."""

    def __init__(self, rows: dict[str, list[Any]]) -> None:
        self.rows = rows
        self.seen: list[str] = []

    async def execute(self, statement: Any, _params: Any = None) -> Any:
        sql = str(statement)
        self.seen.append(sql)
        rows = self.rows.get(sql, [])
        return SimpleNamespace(fetchall=lambda: rows, fetchone=lambda: rows[0] if rows else None,
                               scalar=lambda: rows[0] if rows else None)


async def test_the_two_orders_hold_their_keys_and_no_other(monkeypatch) -> None:
    """§4.2. The fence of §15: no free text, path, command or prompt."""
    assert starts.START_KEYS == (
        "start_id", "run_id", "task_id", "project_id", "agent", "folder", "kind")
    assert starts.STOP_KEYS == ("start_id",)
    project = str(uuid.uuid4())

    async def nothing(*_: Any) -> None:
        return None

    async def sees(*_: Any) -> str:
        return project

    monkeypatch.setattr(starts, "check_person", nothing)
    monkeypatch.setattr(starts, "resolve_visibility_for", nothing)
    monkeypatch.setattr(starts, "member_sees_project", sees)
    monkeypatch.setattr(get_settings(), "forge_orgs", "acme")
    row = SimpleNamespace(id=uuid.uuid4(), run_id=uuid.uuid4(), task_id=uuid.uuid4(),
                          agent=None, agent_picked=False, kind="work", busy=False)
    db = _Db({starts._CANDIDATES_SQL: [row], starts._TAKE_SQL: [row],
              starts._STOPS_SQL: [SimpleNamespace(id=uuid.uuid4())]})
    args = {"seat": str(uuid.uuid4()), "me": "a@x.test", "instance": "0" * 16,
            "agents": [{"agent": "codex", "signed_in": "no"},
                       {"agent": "claude", "signed_in": "yes"}],
            "folders": [{"label": "L", "project_id": project}], "jobs": []}
    out = await starts.sync_orders(db, organization_id="acme", **args)
    assert set(out) == {"start", "stop"}
    assert [set(o) for o in out["start"]] == [set(starts.START_KEYS)]
    assert [set(o) for o in out["stop"]] == [set(starts.STOP_KEYS)]
    assert out["start"][0]["agent"] == "claude" and out["start"][0]["folder"] == "L"
    # FORGE-READY (§21.7): the same order, by the rule of a ready place. The
    # report names no CLI that takes a task, so the order waits with the code.
    monkeypatch.setattr(get_settings(), "forge_ready_orgs", "acme")
    db.seen.clear()
    assert (await starts.sync_orders(db, organization_id="acme", **args))["start"] == []
    assert starts._WAIT_REASON_SQL in db.seen and starts._TAKE_SQL not in db.seen
    takes = {**args, "agents": [{**a, "takes_tasks": True} for a in args["agents"]]}
    ready = await starts.sync_orders(db, organization_id="acme", **takes)
    assert ready["start"] == out["start"]
    # Off for the org: stops and nothing else, and no take statement runs.
    db.seen.clear()
    off = await starts.sync_orders(db, organization_id="other", **args)
    assert off["start"] == [] and len(off["stop"]) == 1
    assert starts._CANDIDATES_SQL not in db.seen and starts._LEASE_END_SQL not in db.seen


def test_the_default_cli_is_the_first_that_is_signed_in() -> None:
    rows = [{"agent": "codex", "signed_in": "no"}, {"agent": "gemini", "signed_in": "unknown"},
            {"agent": "claude", "signed_in": "yes"}]
    assert starts.pick_agent(None, rows) == ("claude", "")
    assert starts.pick_agent("gemini", rows) == ("gemini", "")
    assert starts.pick_agent("codex", rows) == (None, "signed_out")
    assert starts.pick_agent("pi", rows) == (None, "agent_missing")
    # `unknown` may start, after any `yes`. Only `no` refuses.
    assert starts.pick_agent(None, rows[:2]) == ("gemini", "")
    assert starts.pick_agent(None, rows[:1]) == (None, "signed_out")
    assert starts.pick_agent(None, []) == (None, "agent_missing")


def test_the_pair_needs_the_runner_scope_at_branch_0() -> None:
    pair = ("POST", "/foreman/sync")
    assert pair[1] == agent_oauth.FOREMAN_SYNC_ROUTE
    assert agent_oauth.BOX_WRITE_ROUTES[pair] == agent_oauth.BOX_RUNNER
    assert pair in agent_oauth.MCP_WRITE_ROUTES


def test_one_module_writes_the_start_orders() -> None:
    """The one writer of ``pm_agent_run_starts``, and it writes no run."""
    writes = re.compile(r"(?:INSERT INTO|UPDATE|DELETE FROM)\s+pm_agent_run_starts\b")
    hits = {p.relative_to(_REPO).as_posix() for p in (_REPO / "apps").rglob("*.py")
            if writes.search(p.read_text(encoding="utf-8"))}
    assert hits == {"apps/services/gateway/gateway/routes/projects/agent_run_starts.py"}
    source = Path(starts.__file__).read_text(encoding="utf-8")
    assert not re.search(r"(?:INSERT INTO|UPDATE|DELETE FROM)\s+pm_agent_runs\b", source)
    thin = Path(foreman_sync.__file__).read_text(encoding="utf-8")
    assert "text(" not in thin and ".execute(" not in thin


def test_only_the_call_of_the_foreman_writes_foreman_seen_at() -> None:
    hits = {p.relative_to(_GATEWAY).as_posix() for p in _GATEWAY.rglob("*.py")
            if re.search(r"foreman_seen_at\s*=", p.read_text(encoding="utf-8"))}
    assert hits == {"routes/box_health.py"}
    callers = {p.relative_to(_GATEWAY).as_posix() for p in _GATEWAY.rglob("*.py")
               if "ForemanSeen(" in p.read_text(encoding="utf-8")}
    assert callers == {"routes/foreman_sync.py"}
    assert "foreman" not in box_health._UPSERT_SQL


def test_the_migration_is_expand_only() -> None:
    found = [p for p in (_REPO / "infra" / "postgres").glob("[0-9]*.sql")
             if "ADD COLUMN IF NOT EXISTS foreman_seen_at" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    sql = "\n".join(ln for ln in found[0].read_text(encoding="utf-8").splitlines()
                    if not ln.lstrip().startswith("--"))
    assert re.findall(r"ADD COLUMN IF NOT EXISTS (\w+)\s+(\w+)", sql) == [
        ("foreman_version", "TEXT"), ("agents", "JSONB"), ("folders", "JSONB"),
        ("foreman_seen_at", "TIMESTAMPTZ")]
    for word in ("DROP ", "RENAME", "DELETE FROM", "UPDATE ", "ALTER COLUMN", "CREATE TABLE",
                 "NOT NULL", "DEFAULT", "INSERT ", "POLICY"):
        assert word not in sql.upper(), word
    assert set(re.findall(r"ALTER TABLE\s+(\w+)", sql)) == {"agent_box_health"}
    assert sql.count("NOT VALID") == sql.count("VALIDATE CONSTRAINT") == 2
