"""IDLE-6b (task 4496): box_health.sh sends the machine record.

Spec ``project-docs/specs/agent_coordination.md`` §3.12.21 (IDLE-6b row).
``scripts/home_server/box_health.sh`` counts the lines of the newest run of
``scripts/idle_work.py`` for each state, as ``would`` or ``did``, and sends the
counts with the MCP tool ``report_box_health``. The token is a box token with
``box:runner`` alone, in its own file. The header helper of ``box_connect.sh``
reads it.

Hermetic. Each case runs the real script with a temp ``HOME``, the real header
helper ``scripts/metorite_box_headers.sh``, and a fake ``curl`` that plays the
edge: it records its argv, the headers on its stdin and the body, and answers.
No case reaches the network. Each sample token is made at run time from
pieces, so the repo holds no token literal.

Mutations that turn this file red (R7):

1. A state that maps to the wrong key, or a RESCUE, LBB-3 or REAPER line that
   counts: ``test_each_state_maps_to_its_key``.
2. A count over every run of the report, not the newest one: the same case.
3. A copy of BOX_IDLE_KEYS that drifts from ``agent_oauth``:
   ``test_the_keys_are_the_keys_of_agent_oauth``.
4. A bearer on the argv of curl (``-H "Authorization: Bearer $tok"``), or a
   token in a log line or the TSV: ``test_no_token_reaches_argv_output_or_a_file``.
5. A send with no token file, or a nonzero exit then:
   ``test_no_token_file_skips_quietly``.
6. A send past a refusal of the helper: ``test_a_loose_mode_sends_nothing``.
8. Both senders on one box (the route sets every column from the newest
   report, so each send nulls the other's fields):
   ``test_one_box_sends_one_report_when_machine_health_env_exists``.
7. A temp folder that stays after the send (a ``local tmp`` that the EXIT
   trap cannot read): ``test_the_record_goes_to_the_edge_with_the_bearer_from_the_file``.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest
from acb_auth import agent_oauth

REPO = Path(__file__).resolve().parents[2]
HEALTH = REPO / "scripts" / "home_server" / "box_health.sh"
HELPER = REPO / "scripts" / "metorite_box_headers.sh"
GB = 1024 * 1024
URL = "https://edge.invalid/mcp"


def _stamp(ago_s: int) -> str:
    """An idle_work stamp ``ago_s`` seconds before now. box_health.sh reads
    the wall clock, so the stamps are made at the call, never at import."""
    import time
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago_s))

#: The fake edge. It records argv, the stdin headers and the body, writes the
#: answer to the -o file, and prints the HTTP code of FAKE_CODE.
FAKE_CURL = r"""#!/bin/bash
printf '%s\n' "$@" > "$CAP/argv"
cat > "$CAP/headers"
out=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o) out="$2"; shift ;;
    --data-binary) cp "${2#@}" "$CAP/body.json"; shift ;;
  esac
  shift
done
echo x >> "$CAP/posts"
if [ -n "${FAKE_REFUSE_ACCOUNTS:-}" ] && grep -q '"accounts"' "$CAP/body.json"; then
  echo '{"jsonrpc":"2.0","id":1,"result":{"isError":true}}' > "$out"
else
echo "${FAKE_ANSWER:-{\"jsonrpc\":\"2.0\",\"id\":1,\"result\":{\"structuredContent\":{\"reported_at\":\"x\"}}}}" > "$out"
fi
printf '%s' "${FAKE_CODE:-200}"
"""


def _token() -> str:
    """A sample box token, made from pieces at run time."""
    return "mb" + "t_" + "Snt1" * 10 + "nel"


def _line(stamp: str, state: str, leaf: str = "would") -> str:
    return f"{stamp}\tmetorite-home\t{state}\t{leaf}\t/target\tmt-0000\treason"


@pytest.fixture
def box(tmp_path: Path):
    home = tmp_path / "home"
    (home / ".config" / "metorite").mkdir(parents=True)
    pressure = tmp_path / "pressure"
    pressure.mkdir()
    for f in ("cpu", "memory", "io"):
        (pressure / f).write_text("some avg10=1.00 avg60=1.50 avg300=1.00 total=1\n"
                                  "full avg10=0.50 avg60=0.25 avg300=1.00 total=1\n", encoding="utf-8")
    mem = tmp_path / "meminfo"
    mem.write_text(f"MemTotal: {24 * GB} kB\nMemAvailable: {8 * GB} kB\n"
                   f"SwapTotal: {16 * GB} kB\nSwapFree: {15 * GB} kB\n", encoding="utf-8")
    claude = tmp_path / "claude"
    claude.write_text('#!/bin/sh\necho \'[{"state":"working"},{"state":"idle"}]\'\n', encoding="utf-8")
    claude.chmod(0o755)
    curl = tmp_path / "curl"
    curl.write_text(FAKE_CURL, encoding="utf-8")
    curl.chmod(0o755)
    cap = tmp_path / "cap"
    cap.mkdir()
    (tmp_path / "tmpdir").mkdir()
    env = {
        "PATH": os.environ["PATH"], "HOME": str(home), "LC_ALL": "C",
        "BOX_HEALTH_OUT": str(tmp_path / "health.tsv"),
        "BOX_HEALTH_PRESSURE": str(pressure), "HEAVY_MEMINFO": str(mem),
        "HEAVY_DIR": str(tmp_path / "slots"), "BOX_HEALTH_CLAUDE": str(claude),
        "BOX_HEALTH_KEEPER_LOG": str(tmp_path / "keeper.log"),
        "BOX_HEALTH_IDLE_REPORT": str(tmp_path / "idle-work.tsv"),
        "BOX_HEALTH_HELPER": str(HELPER), "BOX_HEALTH_CURL": str(curl),
        "METORITE_MCP_URL": URL, "CAP": str(cap), "TMPDIR": str(tmp_path / "tmpdir"),
    }
    return tmp_path, home, cap, env


def _write_token(home: Path, mode: int = 0o600) -> str:
    tok = _token()
    path = home / ".config" / "metorite" / "box-runner.env"
    path.write_text(f"METORITE_BOX_TOKEN={tok}\n", encoding="utf-8")
    path.chmod(mode)
    return tok


def _run(env: dict, **extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(HEALTH)], env={**env, **extra}, capture_output=True,
                          text=True, timeout=60, check=False)


def _arguments(cap: Path) -> dict:
    body = json.loads((cap / "body.json").read_text(encoding="utf-8"))
    assert body["method"] == "tools/call"
    assert body["params"]["name"] == "report_box_health"
    return body["params"]["arguments"]


def test_the_keys_are_the_keys_of_agent_oauth() -> None:
    m = re.search(r'^BOX_IDLE_KEYS="([^"]*)"$', HEALTH.read_text(encoding="utf-8"), re.M)
    assert m, "box_health.sh holds no BOX_IDLE_KEYS line"
    assert tuple(m.group(1).split()) == agent_oauth.BOX_IDLE_KEYS


def test_each_state_maps_to_its_key(box) -> None:
    tmp, home, cap, env = box
    _write_token(home)
    STAMP_OLD, STAMP_NEW = _stamp(3600), _stamp(600)
    old = [_line(STAMP_OLD, s) for s in ("S1", "S1", "S5", "UNKNOWN")]
    new = [
        _line(STAMP_NEW, "S1"), _line(STAMP_NEW, "S1"), _line(STAMP_NEW, "S1", "did"),
        _line(STAMP_NEW, "S2", "did"), _line(STAMP_NEW, "S3"), _line(STAMP_NEW, "S4"),
        _line(STAMP_NEW, "S5"), _line(STAMP_NEW, "S6"), _line(STAMP_NEW, "S7"),
        _line(STAMP_NEW, "S7"), _line(STAMP_NEW, "UNKNOWN"),
        _line(STAMP_NEW, "RESCUE"), _line(STAMP_NEW, "RESCUE"),
        _line(STAMP_NEW, "LBB-3"), _line(STAMP_NEW, "REAPER"),
    ]
    (tmp / "idle-work.tsv").write_text("\n".join(old + new) + "\n", encoding="utf-8")
    r = _run(env)
    assert r.returncode == 0, r.stderr
    assert r.stdout == ""  # a sent record writes no log line
    counts = _arguments(cap)["idle_counts"]
    assert counts == {
        "S1": {"did": 1, "would": 2}, "S2": {"did": 1, "would": 0},
        "S3": {"did": 0, "would": 1}, "S4": {"did": 0, "would": 1},
        "S5": {"did": 0, "would": 1}, "S6": {"did": 0, "would": 1},
        "S7": {"did": 0, "would": 2}, "UNKNOWN": {"did": 0, "would": 1},
    }
    assert set(counts) == set(agent_oauth.BOX_IDLE_KEYS)  # no RESCUE, LBB-3 or REAPER key


def test_a_stale_run_and_a_skip_note_send_no_count(box) -> None:
    # P2 of the review: a run older than 2.5 hours (the timer runs every 2)
    # sends no idle_counts, and a skip note (target "-") is not an item.
    tmp, home, cap, env = box
    _write_token(home)
    (tmp / "idle-work.tsv").write_text(_line(_stamp(9001), "S1") + "\n", encoding="utf-8")
    assert _run(env).returncode == 0
    assert "idle_counts" not in _arguments(cap)
    skip = f"{_stamp(60)}\tmetorite-home\tS5\twould\t-\t-\tskipped: no Metorite token"
    (tmp / "idle-work.tsv").write_text(skip + "\n" + _line(_stamp(60), "S6") + "\n",
                                        encoding="utf-8")
    assert _run(env).returncode == 0
    counts = _arguments(cap)["idle_counts"]
    assert counts["S5"] == {"did": 0, "would": 0} and counts["S6"] == {"did": 0, "would": 1}


def test_the_record_goes_to_the_edge_with_the_bearer_from_the_file(box) -> None:
    tmp, home, cap, env = box
    tok = _write_token(home)
    r = _run(env)
    assert r.returncode == 0, r.stderr
    headers = (cap / "headers").read_text(encoding="utf-8").splitlines()
    assert headers == [f"Authorization: Bearer {tok}"]
    argv = (cap / "argv").read_text(encoding="utf-8").splitlines()
    assert argv[-1] == URL and "-H" in argv and "@-" in argv
    args = _arguments(cap)
    # No idle report: no counts. The values of the TSV line ride along.
    assert "idle_counts" not in args
    assert args["mem_free_mb"] == 8 * 1024 and args["sessions"] == 2
    assert args["quota_state"] == "ok"
    from gateway.routes.box_health import BoxHealthIn
    BoxHealthIn.model_validate(args)  # the route takes the body as it is
    # The temp folder of the send (body, answer, helper errors) is gone.
    assert list((tmp / "tmpdir").iterdir()) == []
    # The TSV line is as before: 15 fields.
    [row] = (tmp / "health.tsv").read_text(encoding="utf-8").splitlines()
    assert len(row.split("\t")) == 15


def _git_status() -> str:
    return subprocess.run(["git", "-C", str(REPO), "status", "--porcelain", "--untracked-files=all"],
                          capture_output=True, text=True, timeout=60, check=True).stdout


@pytest.mark.parametrize("code", ["200", "401", "000"])
def test_no_token_reaches_argv_output_or_a_file(box, code) -> None:
    tmp, home, cap, env = box
    tok = _write_token(home)
    (tmp / "idle-work.tsv").write_text(_line(_stamp(600), "S1") + "\n", encoding="utf-8")
    before = _git_status()
    r = _run(env, FAKE_CODE=code)
    assert r.returncode == 0
    assert tok not in r.stdout and tok not in r.stderr
    if code != "200":
        assert f"HTTP {code}" in r.stdout and len(r.stdout.splitlines()) == 1
    assert tok not in (cap / "argv").read_text(encoding="utf-8")
    assert tok not in (tmp / "health.tsv").read_text(encoding="utf-8")
    assert tok not in (cap / "body.json").read_text(encoding="utf-8")
    # The only files that hold it: the token file and the headers the fake edge got.
    holders = {p.relative_to(tmp).as_posix() for p in tmp.rglob("*")
               if p.is_file() and tok in p.read_text(encoding="utf-8", errors="replace")}
    assert holders == {"home/.config/metorite/box-runner.env", "cap/headers"}
    assert _git_status() == before
    # xtrace stays off, so bash -x shows no token either.
    rx = subprocess.run(["bash", "-x", str(HEALTH)], env={**env, "FAKE_CODE": code},
                        capture_output=True, text=True, timeout=60, check=False)
    assert tok not in rx.stdout and tok not in rx.stderr


def test_no_token_file_skips_quietly(box) -> None:
    tmp, home, cap, env = box
    r = _run(env)
    assert r.returncode == 0
    path = home / ".config" / "metorite" / "box-runner.env"
    assert r.stdout.splitlines() == [
        f"box_health: no runner token file at {path}. The machine record is not sent."]
    assert r.stderr == ""
    assert not (cap / "argv").exists()  # no call to the edge
    assert len((tmp / "health.tsv").read_text(encoding="utf-8").splitlines()) == 1


def test_a_loose_mode_sends_nothing(box) -> None:
    _, home, cap, env = box
    tok = _write_token(home, 0o644)
    r = _run(env)
    assert r.returncode == 0
    assert "refused the runner token file" in r.stdout and "mode 0600" in r.stdout
    assert tok not in r.stdout and tok not in r.stderr
    assert not (cap / "argv").exists()


def _both_env(box, stamp_age: int | None):
    tmp_path, home, cap, env = box
    _write_token(home)
    (home / ".config" / "metorite" / "machine-health.env").write_text(
        "METORITE_BOX_TOKEN=x\n", encoding="utf-8")
    (tmp_path / "idle-work.tsv").write_text(_line(_stamp(60), "S2") + "\n", encoding="utf-8")
    if stamp_age is not None:
        stamp = home / ".local" / "state" / "metorite" / "machine-health.sent"
        stamp.parent.mkdir(parents=True)
        stamp.write_text("2026-01-01T00:00:00Z\n", encoding="utf-8")
        import time
        os.utime(stamp, (time.time() - stamp_age, time.time() - stamp_age))
    return tmp_path, cap, env


def test_one_box_sends_one_report_when_machine_health_env_exists(box) -> None:
    """MCAP-5b (task 5123). With machine-health.env AND a fresh sent-stamp,
    machine_health_report.py sends for the box, so box_health.sh sends
    nothing, though its own token file is good. The TSV line stays, and one
    log line says why."""
    tmp_path, cap, env = _both_env(box, 30)
    out = _run(env)
    assert out.returncode == 0, out.stderr
    assert not (cap / "argv").exists(), "box_health.sh sent while the reporter sends"
    assert (tmp_path / "health.tsv").read_text(encoding="utf-8").count("\n") == 1
    assert "machine_health_report.py sends for this box" in out.stdout + out.stderr


@pytest.mark.parametrize("age", [None, 3600])
def test_both_env_files_without_a_fresh_stamp_still_send(box, age) -> None:
    """The control: a reporter that is off (no stamp) or stopped (stale
    stamp) leaves box_health.sh as the sender."""
    _, cap, env = _both_env(box, age)
    assert _run(env).returncode == 0
    assert (cap / "argv").exists()


# ── FLEET-8 (task 5089): the accounts of hub status --json ─────────────────
#
# Mutations (R7), each turns a test here red:
#
# 9. A copy of a hub key that is not a wire key (``email``, ``token``):
#    ``test_the_accounts_of_hub_ride_on_the_record``.
# 10. A free usage text sent as it is: the same test.
# 11. A key ``accounts`` sent when hub fails or is absent:
#     ``test_a_failed_or_absent_hub_sends_no_accounts``.
# 12. The rule of box_health.sh drifts from machine_health_report.py:
#     ``test_the_two_reporters_map_the_hub_alike``.

FAKE_HUB = r"""#!/bin/sh
printf '%s\n' "$@" > "$CAP/hub_argv"
cat "$HUB_JSON"
exit "${HUB_CODE:-0}"
"""

#: Parts that the hub may print and that must never leave the box.
HUB_SECRET = "alice@example.com"
HUB_TOKEN = "sk-ant-" + "oat01-" + "Hub0" * 8


def _hub_account(ident: str, **extra: object) -> dict:
    return {"id": ident, "provider": "claude", "plan": "Max 20x", "live": False,
            "saved": True, "email": HUB_SECRET, "token": HUB_TOKEN,
            "session": {"pct": 42.5, "resetsAt": "2026-12-06T10:00:00+05:30"},
            "weekly": {"pct": 7, "resetsAt": "2026-12-10T00:00:00Z"},
            "usageError": None, **extra}


#: A hub answer with each case of the map: a good live item, an error text of
#: each kind, a bad id, an id twice, a second live, a bad plan and bad uses.
HUB_STATUS = {
    "email": HUB_SECRET,
    "accounts": [
        _hub_account("0123456789ab", live=True),
        _hub_account("111111111111", usageError="Not signed in", session=None, weekly=None),
        _hub_account("222222222222", usageError="Token renews on the next request"),
        _hub_account("333333333333", usageError="Token expired", plan=None),
        _hub_account("444444444444", usageError="Usage service answered 503"),
        _hub_account("555555555555", usageError=f"boom {HUB_SECRET}", live=True),
        _hub_account(HUB_SECRET),
        _hub_account("0123456789AB"),
        _hub_account("0123456789ab"),
        _hub_account("666666666666", plan=f"{HUB_SECRET}",
                     session={"pct": True, "resetsAt": "soon"},
                     weekly={"pct": 101, "resetsAt": "2026-13-01T00:00:00Z"}),
        _hub_account("777777777777", provider="openai"),
        _hub_account("888888888888", usageError="Usage service unreachable"),
        _hub_account("999999999999", usageError="Sign in again"),
        _hub_account("aaaaaaaaaaaa"),
    ],
}

#: The wire items of HUB_STATUS: at most 8, in the order of the hub.
WANT_ACCOUNTS = [
    {"id": "0123456789ab", "provider": "claude", "plan": "Max 20x", "live": True,
     "session_pct": 42.5, "session_resets_at": "2026-12-06T10:00:00+05:30",
     "weekly_pct": 7, "weekly_resets_at": "2026-12-10T00:00:00Z", "usage_error": None},
    {"id": "111111111111", "provider": "claude", "plan": "Max 20x", "live": False,
     "session_pct": None, "session_resets_at": None, "weekly_pct": None,
     "weekly_resets_at": None, "usage_error": "signed_out"},
    *({"id": ident, "provider": "claude", "plan": plan, "live": False,
       "session_pct": 42.5, "session_resets_at": "2026-12-06T10:00:00+05:30",
       "weekly_pct": 7, "weekly_resets_at": "2026-12-10T00:00:00Z", "usage_error": word}
      for ident, plan, word in (("222222222222", "Max 20x", "renewing"),
                                ("333333333333", None, "token_expired"),
                                ("444444444444", "Max 20x", "unavailable"),
                                ("555555555555", "Max 20x", "unavailable"))),
    {"id": "666666666666", "provider": "claude", "plan": None, "live": False,
     "session_pct": None, "session_resets_at": None, "weekly_pct": None,
     "weekly_resets_at": None, "usage_error": None},
    {"id": "888888888888", "provider": "claude", "plan": "Max 20x", "live": False,
     "session_pct": 42.5, "session_resets_at": "2026-12-06T10:00:00+05:30",
     "weekly_pct": 7, "weekly_resets_at": "2026-12-10T00:00:00Z",
     "usage_error": "unreachable"},
]


def _with_hub(box, status: object, code: int = 0) -> tuple:
    tmp, home, cap, env = box
    bin_dir = tmp / "hubbin"
    bin_dir.mkdir(exist_ok=True)
    hub = bin_dir / "hub"
    hub.write_text(FAKE_HUB, encoding="utf-8")
    hub.chmod(0o755)
    answer = tmp / "hub.json"
    answer.write_text(status if isinstance(status, str) else json.dumps(status),
                      encoding="utf-8")
    env = {**env, "PATH": f"{bin_dir}:{env['PATH']}", "HUB_JSON": str(answer),
           "HUB_CODE": str(code)}
    return tmp, home, cap, env


def test_the_accounts_of_hub_ride_on_the_record(box) -> None:
    _tmp, home, cap, env = _with_hub(box, HUB_STATUS)
    tok = _write_token(home)
    r = _run(env)
    assert r.returncode == 0, r.stderr
    assert r.stdout == "" and r.stderr == ""
    assert (cap / "hub_argv").read_text(encoding="utf-8").splitlines() == ["status", "--json"]
    args = _arguments(cap)
    assert args["accounts"] == WANT_ACCOUNTS
    body = (cap / "body.json").read_text(encoding="utf-8")
    for secret in (HUB_SECRET, HUB_TOKEN, "boom", "answered", tok):
        assert secret not in body, secret
    from agent_edge import tools
    from gateway.routes.box_health import BoxHealthIn
    BoxHealthIn.model_validate(args)  # the route takes the body as it is
    checked = tools.check_input(tools.REPORT_BOX_HEALTH.input_schema, args)
    assert agent_oauth.box_accounts_ok(checked["accounts"])


@pytest.mark.parametrize("status,code", [
    (HUB_STATUS, 1), ("not json", 0), ({"accounts": "x"}, 0), ([], 0),
    # FLEET-8 review: a hub format that the reporter does not know. Each item
    # drops out, so no field goes, and the stored list stays.
    ({"accounts": [{"id": "a1b2c3d4e5f6a7b8", "provider": "claude", "live": True}]}, 0),
    ({"accounts": [{"id": "0123456789ab", "provider": "anthropic", "live": True}]}, 0)])
def test_a_failed_or_absent_hub_sends_no_accounts(box, status, code) -> None:
    _tmp, home, cap, env = _with_hub(box, status, code)
    _write_token(home)
    r = _run(env)
    assert r.returncode == 0 and r.stdout == "" and r.stderr == ""
    assert "accounts" not in _arguments(cap)
    # No hub on the PATH: the record goes, with no accounts.
    _tmp, home, cap, env = box
    assert _run(env).returncode == 0
    assert "accounts" not in _arguments(cap)


def test_an_empty_hub_list_sends_an_empty_list(box) -> None:
    _tmp, home, cap, env = _with_hub(box, {"accounts": []})
    _write_token(home)
    assert _run(env).returncode == 0
    assert _arguments(cap)["accounts"] == []


def test_the_two_reporters_map_the_hub_alike(box) -> None:
    """One rule, two copies: box_health.sh sends only without a fresh
    machine-health.env, so both must send the same accounts."""
    import importlib.util
    import sys

    spec = importlib.util.spec_from_file_location(
        "machine_health_report", REPO / "scripts" / "machine_health_report.py")
    assert spec is not None and spec.loader is not None
    mhr = importlib.util.module_from_spec(spec)
    sys.modules["machine_health_report"] = mhr
    spec.loader.exec_module(mhr)
    assert mhr.clean_accounts(HUB_STATUS) == WANT_ACCOUNTS
    for status in ({"accounts": []}, {"accounts": [_hub_account("bbbbbbbbbbbb", live=True)] * 2},
                   {"accounts": [_hub_account(f"{i:012x}", live=i % 2 == 0)
                                 for i in range(12)]}):
        _tmp, home, cap, env = _with_hub(box, status)
        _write_token(home)
        assert _run(env).returncode == 0
        assert _arguments(cap)["accounts"] == mhr.clean_accounts(status), status


def test_an_old_edge_that_refuses_accounts_gets_the_record_without_them(box) -> None:
    """FLEET-8 review. An edge of an older release refuses the accounts key
    as a tool error. The script sends the record once more without it."""
    _tmp, home, cap, env = _with_hub(box, HUB_STATUS)
    _write_token(home)
    r = _run({**env, "FAKE_REFUSE_ACCOUNTS": "1"})
    assert r.returncode == 0, r.stderr
    assert len((cap / "posts").read_text(encoding="utf-8").splitlines()) == 2
    assert "accounts" not in _arguments(cap)
    assert "went without them" in r.stdout and "is not sent" not in r.stdout
