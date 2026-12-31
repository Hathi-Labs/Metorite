"""`scripts/dev_up.sh` runs the whole app locally, and nothing leaves the machine.

Spec: `specs/engineering_practice.md` §1.2 · Metorite task LD-1.

The script starts the gateway and the web app with production's switches
(`scripts/dev_up/prod_flags.env`). Those switches include mail, WhatsApp, push,
invites and sign-up. These tests fail when a change lets one of them reach the
local stack ON, or lets the stack connect as a role that bypasses RLS.

Hermetic: `--print-env` and the `.env` refusal need no Docker, no database and
no network. Whether the stack comes up is answered by running it.

LD-8b (`specs/engineering_practice.md` §1.3.1) adds `--data prod --as <email>`:
the stack restores production's reduced copy instead of the demo seed. The
cases below that need no database are here. The cases that need the restored
copy (the member check and R8) are in `test_dev_up_prod_r8.py`.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "dev_up.sh"
FLAGS = ROOT / "scripts" / "dev_up" / "prod_flags.env"
STAGING_REFRESH = ROOT / "scripts" / "staging_refresh.sh"
BODY = SCRIPT.read_text(encoding="utf-8")



def _bash() -> str | None:
    if os.name == "nt":
        # Git's bash, not WSL's bash.exe, as in test_daily_release.py.
        git_bash = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Git/bin/bash.exe"
        return str(git_bash) if git_bash.is_file() else None
    return shutil.which("bash")


_BASH = _bash()
needs_bash = pytest.mark.skipif(_BASH is None, reason="needs bash")


def _held(text: str) -> str:
    match = re.search(r"^\s*(?:held|HELD)='([^']+)'", text, re.MULTILINE)
    assert match, "no held-switch pattern found"
    return match.group(1)


def _run(repo: Path, *args: str, flags: Path | None = None,
         copies: Path | None = None,
         extra: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """Run dev_up.sh against ``repo``. ``copies`` is the PROD_COPY_DIR. The
    default is an empty folder, so a real copy on this PC is never read."""
    env = {**os.environ, "DEV_UP_REPO": repo.as_posix()}
    env.pop("DEV_UP_FLAGS_HOST", None)
    env.pop("DEV_UP_TOOL_PACKS", None)
    for name in ("DEV_UP_TOOL_BUILD", "DEV_UP_DEMO_ORG_ID", "DEV_UP_DOOR_UPSTREAM",
                 "DEV_UP_MY_DAY_PROVIDERS", "DEV_UP_DURABLE_ASKS", "DEV_UP_ASK_PARK_SECONDS"):
        env.pop(name, None)
    env["PROD_COPY_DIR"] = (copies or repo / "no-copies").as_posix()
    env.update(extra or {})
    if flags is not None:
        env["DEV_UP_FLAGS_FILE"] = flags.as_posix()
    return subprocess.run(
        [_BASH, SCRIPT.as_posix(), *args],
        capture_output=True, text=True, encoding="utf-8", timeout=60, env=env,
    )


def _print_env_raw(
    tmp_path: Path, flags: Path | None = None, extra: dict[str, str] | None = None,
    args: tuple[str, ...] = (), copies: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run --print-env against an empty repo dir: no state, so slot 0."""
    res = _run(tmp_path, "--print-env", *args, flags=flags, copies=copies, extra=extra)
    assert res.returncode == 0, res.stderr
    return res


def _print_env(
    tmp_path: Path, flags: Path | None = None, extra: dict[str, str] | None = None,
    args: tuple[str, ...] = (), copies: Path | None = None,
) -> dict[str, dict[str, str]]:
    res = _print_env_raw(tmp_path, flags, extra, args, copies)
    out: dict[str, dict[str, str]] = {}
    section = ""
    for line in res.stdout.splitlines():
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            out[section] = {}
        elif "=" in line and section:
            name, value = line.split("=", 1)
            out[section][name] = value
    return out


class TestOutboundStaysOff:
    def test_the_held_pattern_is_the_one_staging_uses(self):
        """One rule for "reaches a person". Two copies that drift would let
        the local stack send what staging holds back."""
        assert _held(BODY) == _held(STAGING_REFRESH.read_text(encoding="utf-8"))

    @needs_bash
    def test_every_held_switch_reaches_the_stack_off(self, tmp_path):
        env = _print_env(tmp_path)
        held = re.compile(_held(BODY))
        # Switch-shaped names only: EXECUTIVE_EMAILS matches EMAIL and is not a switch.
        switch = re.compile(re.search(r"^SWITCH='([^']+)'", BODY, re.MULTILINE).group(1))
        checked = 0
        for section in ("gateway", "web"):
            for name, value in env[section].items():
                if switch.search(name) and held.search(name):
                    checked += 1
                    assert value in {"false", "0"}, f"{section} gets {name}={value}"
        assert checked >= 10, "the flags file lost its outbound switches"

    @needs_bash
    def test_the_two_default_on_loops_are_off(self, tmp_path):
        """EMAIL_SYNC_ENABLED and WORKFLOW_SCHEDULER_ENABLED start unless told
        not to (test_launch_defang_kill_switches.py)."""
        gw = _print_env(tmp_path)["gateway"]
        assert gw["EMAIL_SYNC_ENABLED"] == "false"
        assert gw["WORKFLOW_SCHEDULER_ENABLED"] == "false"

    @needs_bash
    def test_no_key_or_secret_reaches_the_stack(self, tmp_path):
        env = _print_env(tmp_path)
        # GATEWAY_URL (task 2455) is the loopback address of the stack's own gateway.
        # FORMS_PUBLIC_BASE_URL and GATEWAY_SESSION_SECRET (CRM-M10 S5 A, task
        # 4938) are the stack's own loopback origin and a value made from its
        # random token. tests/unit/test_forms_host.py holds both.
        allowed = {"GATEWAY_INTERNAL_TOKEN", "DATABASE_URL", "REDIS_URL", "GATEWAY_BASE_URL", "GATEWAY_URL",
                   "FORMS_PUBLIC_BASE_URL", "GATEWAY_SESSION_SECRET"}
        for section, values in env.items():
            if section in {"console", "operator"}:
                # The two processes of --operator. test_dev_operator_stack.py
                # checks the VALUE of each such name.
                continue
            for name in values:
                if name in allowed:
                    continue
                assert not re.search(r"KEY|SECRET|TOKEN|PASSWORD|PASS|DSN|URL", name), (
                    f"{section} gets {name}")


class TestPreviewSwitches:
    @needs_bash
    def test_dev_up_orgs_on_turns_a_per_org_switch_on_for_this_stack(self, tmp_path, monkeypatch):
        """A dark feature behind a *_ORGS list shows in the owner's local preview (D145)."""
        monkeypatch.setenv("DEV_UP_ORGS_ON", "GUIDE_ORGS")
        assert _print_env(tmp_path)["gateway"]["GUIDE_ORGS"] == "*"

    @needs_bash
    def test_dev_up_orgs_on_skips_a_held_switch_and_a_non_orgs_name(self, tmp_path, monkeypatch):
        monkeypatch.setenv("DEV_UP_ORGS_ON", "PUSH_PROMPT_ORGS DATABASE_URL")
        gw = _print_env(tmp_path)["gateway"]
        assert "PUSH_PROMPT_ORGS" not in gw
        assert gw["DATABASE_URL"].startswith("postgresql+psycopg://acb_app:")

    def test_a_mail_switch_is_held(self):
        """CRM-FORMS S13a (task 5348). ``CRM_FORMS_MAIL_ORGS`` sends mail to a
        real person, and its name holds no EMAIL. MAIL in the pattern holds
        it. Mutation: drop MAIL from both copies. This test fails."""
        held = re.compile(_held(BODY))
        assert held.search("CRM_FORMS_MAIL_ORGS")
        assert not held.search("CRM_FORMS_ORGS")

    def test_the_file_sweep_is_held(self):
        """STU-FILE slice 5. The sweep of Studio files deletes each stored file that
        its own database does not name. `dev_up.sh` and `staging_refresh.sh` both
        take production's *_ENABLED switches, and both run on a reduced copy of
        the production database. So neither may take this one. The two patterns
        are equal (above). Mutation: take FILE_SWEEP out of HELD, and this goes
        red."""
        held = re.compile(_held(BODY))
        assert held.search("STUDIO_FILE_SWEEP_ENABLED")
        assert not held.search("STUDIO_FILE_UPLOAD_ORGS")

    @needs_bash
    def test_dev_up_orgs_on_skips_the_forms_mail_switch(self, tmp_path, monkeypatch):
        monkeypatch.setenv("DEV_UP_ORGS_ON", "CRM_FORMS_MAIL_ORGS CRM_FORMS_ORGS")
        gw = _print_env(tmp_path)["gateway"]
        assert "CRM_FORMS_MAIL_ORGS" not in gw
        assert gw["CRM_FORMS_ORGS"] == "*"


class TestMyDayChat:
    """WAIT-1a (``chat_run_continuity.md`` section 8): a local proof can set the
    four settings that put a chat question on My Day."""

    NAMES = ("MY_DAY_PROVIDERS", "CHAT_DURABLE_ASKS", "CHAT_ASK_PARK_SECONDS",
             "MY_DAY_CHAT_ORGS")

    @needs_bash
    def test_each_setting_is_opt_in(self, tmp_path):
        env = _print_env(tmp_path)
        for name in self.NAMES:
            assert name not in env["gateway"] and name not in env["web"], name

    @needs_bash
    def test_the_four_settings_reach_the_gateway_only(self, tmp_path):
        env = _print_env(tmp_path, extra={
            "DEV_UP_MY_DAY_PROVIDERS": "chat, reminders", "DEV_UP_DURABLE_ASKS": "1",
            "DEV_UP_ASK_PARK_SECONDS": "20", "DEV_UP_ORGS_ON": "MY_DAY_CHAT_ORGS"})
        gw = env["gateway"]
        assert [gw[n] for n in self.NAMES] == ["chat,reminders", "true", "20", "*"]
        assert not set(self.NAMES) & set(env["web"])

    @needs_bash
    def test_a_bad_value_is_skipped_and_said(self, tmp_path):
        res = _print_env_raw(tmp_path, extra={
            "DEV_UP_MY_DAY_PROVIDERS": "chat;rm", "DEV_UP_DURABLE_ASKS": "yes",
            "DEV_UP_ASK_PARK_SECONDS": "0"})
        assert res.returncode == 0, res.stderr
        for name in self.NAMES:
            assert f"{name}=" not in res.stdout, name
        assert "DEV_UP_MY_DAY_PROVIDERS skips" in res.stderr
        assert "DEV_UP_ASK_PARK_SECONDS skips" in res.stderr


class TestToolBuildSwitch:
    DEMO = "0c0c0c0c-0000-4000-8000-0000000004b2"
    NAMES = ("MAF_CODING_SCOPE", "SANDBOX_DOOR_ORGS", "SANDBOX_EGRESS_ENABLED",
             "SANDBOX_EGRESS_DOOR_UPSTREAM", "USER_TOOL_FIND_ENABLED", "TOOL_SEARCH_ORGS",
             "SEAMLESS_TOOLS_ORGS", "USER_TOOL_INLINE_ORGS")

    @needs_bash
    def test_the_tool_build_switch_is_opt_in(self, tmp_path):
        """§12.4 done-when 36e (decision 16, audit B7). Off by default, the
        switch sets nothing. On, it sets the settings of decision 16 for the
        seeded demo org only, never ``*``, and only for the gateway. With
        ``--data prod`` the start refuses with an error.

        Mutations: set a name with the switch off, or name ``*`` for an org,
        or let ``--data prod`` pass -> red."""
        off = _print_env(tmp_path / "off", extra={"DEV_UP_DEMO_ORG_ID": self.DEMO})
        for name in self.NAMES:
            assert name not in off["gateway"], name
        assert "USER_TOOL_FIND_ENABLED" not in off["gateway"]
        on = _print_env(tmp_path / "on", extra={
            "DEV_UP_TOOL_BUILD": "1", "DEV_UP_DEMO_ORG_ID": self.DEMO,
            "DEV_UP_DOOR_UPSTREAM": "172.17.0.1:8400"})
        gw = on["gateway"]
        assert gw["MAF_CODING_SCOPE"] == f"tools:{self.DEMO}"
        assert gw["SANDBOX_DOOR_ORGS"] == self.DEMO
        assert gw["TOOL_SEARCH_ORGS"] == self.DEMO
        assert gw["SEAMLESS_TOOLS_ORGS"] == self.DEMO
        assert gw["TOOL_PACKS_ORGS"] == self.DEMO
        assert gw["SANDBOX_EGRESS_ENABLED"] == "true"
        assert gw["USER_TOOL_FIND_ENABLED"] == "true"
        assert gw["SANDBOX_EGRESS_DOOR_UPSTREAM"] == "172.17.0.1:8400"
        # SBX-20b (§12.8 decision 9, done-when 18): the inline build, for the
        # demo org only. Mutation: drop the line or name `*` -> red.
        assert gw["USER_TOOL_INLINE_ORGS"] == self.DEMO
        assert "*" not in "".join(gw[n] for n in self.NAMES)
        for name in self.NAMES:
            assert name not in on["web"], name
        for bad in ({"DEV_UP_DEMO_ORG_ID": "not-an-org"},
                    {"DEV_UP_DEMO_ORG_ID": self.DEMO, "DEV_UP_DOOR_UPSTREAM": "gateway:80"}):
            res = _run(tmp_path / "bad", "--print-env",
                       extra={"DEV_UP_TOOL_BUILD": "1", **bad})
            assert res.returncode != 0 and "dev_up:" in res.stderr, bad
        copies = tmp_path / "copies"
        res = _run(tmp_path / "prod", "--print-env", "--data", "prod", "--as", "a@b.test",
                   copies=copies, extra={"DEV_UP_TOOL_BUILD": "1",
                                         "DEV_UP_DEMO_ORG_ID": self.DEMO})
        assert res.returncode != 0
        assert "DEV_UP_TOOL_BUILD needs the demo data" in res.stderr, res.stderr


def _function(name: str) -> str:
    """The text of one shell function of the script, from its head to the
    first line that holds only a closing brace."""
    start = BODY.index(f"\n{name}() {{") + 1
    return BODY[start:BODY.index("\n}\n", start) + 3]


@needs_bash
def test_a_failed_env_function_stops_the_launch(tmp_path):
    """Fix round, the dev_up note: a ``fail`` inside an env function ends its
    subshell only. ``launch`` reads the status of the function, so the
    stack does not start without the settings that DEV_UP_TOOL_BUILD asks
    for. The test runs ``launch`` in bash with an env function that fails.
    A control run with a good function reaches the start step.
    Mutation: read the function with ``mapfile < <(...)`` again -> red."""
    marker = tmp_path / "started"
    state = tmp_path / "state"
    state.mkdir()

    def run(envfn_body: str) -> subprocess.CompletedProcess:
        harness = "\n".join([
            "set -euo pipefail",
            f"WIN={'1' if os.name == 'nt' else '0'}",
            f"STATE_DIR='{state.as_posix()}'",
            _function("fail"),
            _function("launch"),
            f"envfn() {{ {envfn_body}; }}",
            f"launch demo '{tmp_path.as_posix()}' envfn /bin/sh -c 'touch {marker.as_posix()}'",
            "wait",
        ])
        return subprocess.run([_BASH, "-c", harness], capture_output=True, text=True,
                              timeout=30, env={**os.environ})

    stopped = run("fail 'the demo data is missing'")
    assert stopped.returncode != 0, stopped.stderr
    assert "the environment of demo did not build" in stopped.stderr, stopped.stderr
    assert not marker.exists() and not (state / "demo.pid").exists()
    run("echo A=1")
    for _ in range(50):
        if marker.exists():
            break
        import time
        time.sleep(0.1)
    assert marker.exists(), "the control run did not reach the start step"


class TestStudioSwitch:
    @needs_bash
    def test_the_gateway_lists_every_org_for_studio(self, tmp_path):
        """STUDIO_ORGS is not a name of the SWITCH pattern, so the flags file
        cannot carry it. One fixed line in `gateway_env` lets the owner preview
        the skill creator (STU-F2b). The stack holds made-up orgs only."""
        assert _print_env(tmp_path)["gateway"]["STUDIO_ORGS"] == "*"

    @needs_bash
    def test_the_web_app_does_not_get_it(self, tmp_path):
        assert "STUDIO_ORGS" not in _print_env(tmp_path)["web"]

    @needs_bash
    def test_a_direct_key_comes_only_from_the_operator_shell(self, tmp_path):
        """STU-D2b: the gateway and the web app get one `STUDIO_DIRECT_KEY`, and only when
        the operator sets `DEV_UP_STUDIO_DIRECT_KEY`. The repo holds no key."""
        key = "k" * 48
        env = {**os.environ, "DEV_UP_REPO": tmp_path.as_posix(), "DEV_UP_STUDIO_DIRECT_KEY": key}
        res = subprocess.run(
            [_BASH, SCRIPT.as_posix(), "--print-env"],
            capture_output=True, text=True, encoding="utf-8", timeout=60, env=env,
        )
        assert res.returncode == 0, res.stderr
        assert res.stdout.count(f"STUDIO_DIRECT_KEY={key}") == 2
        assert "STUDIO_DIRECT_KEY" not in FLAGS.read_text(encoding="utf-8")
        assert "STUDIO_DIRECT_KEY=" not in BODY.replace("STUDIO_DIRECT_KEY=%s", "")

    def test_the_line_is_fixed_in_the_gateway_function_only(self):
        assert BODY.count("STUDIO_ORGS") >= 1
        gateway = BODY.split("gateway_env() {", 1)[1].split("\n}\n", 1)[0]
        assert '"STUDIO_ORGS=*"' in gateway
        assert "STUDIO_ORGS" not in FLAGS.read_text(encoding="utf-8")


class TestCalendarEvents:
    """AROH-DEMO S8b. The local stack turns on the calendar event store, both
    halves, with no hand step. Calendar sync stays off."""

    @needs_bash
    def test_both_halves_are_on(self, tmp_path):
        env = _print_env(tmp_path)
        assert env["gateway"]["CALENDAR_EVENTS"] == "true"
        assert env["web"]["NEXT_PUBLIC_CALENDAR_EVENTS"] == "1"

    @needs_bash
    def test_no_calendar_sync_name_is_set(self, tmp_path):
        env = _print_env(tmp_path)
        for scope, names in env.items():
            assert not [n for n in names if n.startswith("CALENDAR_SYNC")], scope
            assert not [n for n in names if "CALENDAR" in n and "SYNC" in n], scope
        assert not re.search(r"CALENDAR_\w*SYNC\w*=", BODY)
        assert "CALENDAR_SYNC" not in FLAGS.read_text(encoding="utf-8")

    def test_the_lines_are_fixed_in_their_own_functions(self):
        gateway = BODY.split("gateway_env() {", 1)[1].split("\n}\n", 1)[0]
        web = BODY.split("web_env() {", 1)[1].split("\n}\n", 1)[0]
        assert '"CALENDAR_EVENTS=true"' in gateway
        assert '"NEXT_PUBLIC_CALENDAR_EVENTS=1"' in web


class TestAppRequestsSwitch:
    """MCP-P1b-1 fix round 1. APP_REQUESTS_ORGS is the dark switch of the app
    requests. One fixed line in `gateway_env` lets the owner preview the list
    "Waiting for you" on the stack of this PC, which holds made-up orgs only.
    The flags file of production never carries it."""

    @needs_bash
    def test_the_gateway_lists_every_org(self, tmp_path):
        assert _print_env(tmp_path)["gateway"]["APP_REQUESTS_ORGS"] == "*"

    @needs_bash
    def test_the_web_app_does_not_get_it(self, tmp_path):
        assert "APP_REQUESTS_ORGS" not in _print_env(tmp_path)["web"]

    def test_the_line_is_fixed_in_the_gateway_function_only(self):
        gateway = BODY.split("gateway_env() {", 1)[1].split("\n}\n", 1)[0]
        assert '"APP_REQUESTS_ORGS=*"' in gateway
        assert "APP_REQUESTS_ORGS" not in FLAGS.read_text(encoding="utf-8")


class TestProductionParity:
    @needs_bash
    def test_the_gateway_connects_as_the_non_superuser_app_role(self, tmp_path):
        """A superuser skips RLS, so a local stack that connects as one hides
        every cross-tenant leak."""
        url = _print_env(tmp_path)["gateway"]["DATABASE_URL"]
        assert url.startswith("postgresql+psycopg://acb_app:"), url
        assert "@127.0.0.1:" in url

    @needs_bash
    def test_identity_cutover_is_on_as_in_production(self, tmp_path):
        """With the cutover off, access reads app_user unbound and RLS hides
        the row. The local stack then 403s where production works."""
        assert _print_env(tmp_path)["gateway"]["IDENTITY_CUTOVER"] == "true"

    def test_the_app_role_is_made_before_the_ladder_runs(self):
        """Migrations 222 and 230 grant to acb_app only when it exists."""
        build = BODY[BODY.index("build_database() {"):]
        assert build.index("ensure_app_role") < build.index("apply_migrations.sh")
        assert "NOBYPASSRLS" in BODY and "NOSUPERUSER" in BODY

    def test_the_rls_promotion_is_applied(self):
        for phase in ("01_add_columns", "02_backfill", "03_constraints", "04_policies"):
            assert phase in BODY

    def test_the_ladder_goes_through_the_deploy_replayer(self):
        """One replayer (scripts/dev_db.sh says why), run inside the container."""
        assert "bash /app/scripts/apply_migrations.sh" in BODY


class TestTheGuards:
    @needs_bash
    def test_it_refuses_a_checkout_with_a_dotenv(self, tmp_path):
        """The gateway reads .env itself (pydantic env_file), so a real key in
        it would reach the stack whatever env -i passes."""
        (tmp_path / ".env").write_text("ANTHROPIC_API_KEY=x\n", encoding="utf-8")
        res = subprocess.run(
            [_BASH, SCRIPT.as_posix()], capture_output=True, text=True,
            encoding="utf-8", timeout=60,
            env={**os.environ, "DEV_UP_REPO": tmp_path.as_posix()},
        )
        assert res.returncode != 0
        assert ".env exists" in res.stderr

    def test_processes_start_with_a_clean_environment(self):
        """Both launch lines, the Windows one and the Linux one. A substring
        check on the whole file passed while launch() dropped the -i."""
        launch = BODY[BODY.index("launch() {"):BODY.index("stop_one() {")]
        assert 'exec env -i "${envs[@]}" "$@"' in launch
        assert 'exec setsid env -i "${envs[@]}" "$@"' in launch
        assert not re.search(r'exec (setsid )?env "\$\{envs', launch)

    @needs_bash
    def test_a_crlf_flags_file_still_reaches_the_stack(self, tmp_path):
        """A Windows clone checked the flags file out with CRLF. Every line
        failed the strict test, IDENTITY_CUTOVER never arrived, and the seed
        then failed with 403 (found by the LD-1 verifier)."""
        crlf = tmp_path / "flags.env"
        crlf.write_bytes(FLAGS.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        repo = tmp_path / "repo"
        repo.mkdir()
        gw = _print_env(repo, flags=crlf)["gateway"]
        assert gw["IDENTITY_CUTOVER"] == "true"
        assert gw["REACH_ENABLED"] == "false"

    def test_the_flags_file_keeps_lf_endings_on_checkout(self):
        attrs = (ROOT / ".gitattributes").read_text(encoding="utf-8")
        assert re.search(r"^scripts/dev_up/\*\.env\s+text eol=lf", attrs, re.MULTILINE)

    def test_the_flags_file_holds_switches_only(self):
        lines = [ln for ln in FLAGS.read_text(encoding="utf-8").splitlines()
                 if ln and not ln.startswith("#")]
        assert lines
        for line in lines:
            assert re.fullmatch(r"(root|workbench):[A-Z0-9_]+=[A-Za-z0-9_.:-]{0,64}", line), line
            assert not re.search(r"KEY|SECRET|TOKEN|PASSWORD|URL", line.split("=")[0]), line

    def test_the_state_folder_is_ignored(self):
        """It holds the local gateway token."""
        assert ".dev_up/" in (ROOT / ".gitignore").read_text(encoding="utf-8")


# ── LD-8b: --data prod (specs/engineering_practice.md §1.3.1) ────────────────

_DATA_FILES = ("staging.dump", "roles.txt", "extensions.txt", "flags.env")


def _fn(name: str) -> str:
    """The body of one shell function, from ``name() {`` to its closing brace."""
    start = BODY.index(f"\n{name}() {{\n")
    return BODY[start: BODY.index("\n}\n", start) + 3]


def _restore_sh() -> str:
    start = BODY.index("IFS= read -r -d '' RESTORE_SH <<'SH'")
    return BODY[start: BODY.index("\nSH\n", start)]


def _copy(base: Path, name: str, flags: str = "root:IDENTITY_CUTOVER=true\n") -> Path:
    """A copy folder in the layout of scripts/prod_copy.sh. The dump is not a
    real dump: these cases stop before a restore."""
    d = base / name
    d.mkdir(parents=True)
    (d / "staging.dump").write_bytes(b"not a real dump\n")
    (d / "roles.txt").write_text("acb_app\n", encoding="utf-8", newline="\n")
    (d / "extensions.txt").write_text("vector|public\n", encoding="utf-8", newline="\n")
    (d / "flags.env").write_text(flags, encoding="utf-8", newline="\n")
    sums = "".join(f"{hashlib.sha256((d / f).read_bytes()).hexdigest()}  {f}\n"
                   for f in _DATA_FILES)
    (d / "SHA256SUMS").write_text(sums, encoding="utf-8", newline="\n")
    return d


def _state(repo: Path, text: str) -> None:
    (repo / ".dev_up").mkdir(parents=True)
    (repo / ".dev_up" / "state").write_text(text, encoding="utf-8", newline="\n")


class TestTheDataMode:
    def test_postgres_17_for_the_copy_and_16_for_the_demo(self):
        """The copy is pg_dump 17 output (archive 1.16). pg_restore 16 cannot
        read it, and the demo stack must keep the image it has today."""
        assert 'PG_IMAGE_DEMO="pgvector/pgvector:pg16"' in BODY
        assert 'PG_IMAGE_PROD="pgvector/pgvector:pg17"' in BODY
        mode = _fn("set_mode")
        assert ('if [ "$DATA" = prod ]; then PG_IMAGE="$PG_IMAGE_PROD"; '
                'else PG_IMAGE="$PG_IMAGE_DEMO"; fi') in mode
        assert '-p "$DB_BIND:$DB_PORT:5432" "$PG_IMAGE"' in _fn("start_containers")

    def test_the_state_records_the_data_mode(self):
        assert "DATA=%s" in _fn("new_state")

    @needs_bash
    def test_a_switch_to_prod_needs_reset(self, tmp_path):
        """A state file from before LD-8b has no DATA line: it holds the demo."""
        copies = tmp_path / "copies"
        _copy(copies, "20261101T023814Z")
        repo = tmp_path / "repo"
        _state(repo, "SLOT=3\nNAME=metorite-dev-x\nTOKEN=t\n")
        res = _run(repo, "--data", "prod", "--as", "a@b.test", copies=copies)
        assert res.returncode == 1
        assert "holds the demo data" in res.stderr
        assert "--reset --data prod" in res.stderr

    @needs_bash
    def test_a_switch_to_demo_needs_reset(self, tmp_path):
        repo = tmp_path / "repo"
        _state(repo, "SLOT=3\nNAME=metorite-dev-x\nTOKEN=t\nDATA=prod\n")
        res = _run(repo, "--data", "demo")
        assert res.returncode == 1
        assert "holds the prod data" in res.stderr
        assert "--reset --data demo" in res.stderr

    @needs_bash
    def test_an_unknown_mode_refuses(self, tmp_path):
        res = _run(tmp_path, "--data", "staging")
        assert res.returncode == 1
        assert "--data takes demo or prod" in res.stderr

    def test_a_reset_keeps_the_mode_of_the_stack(self):
        # Task 5594: the reset also keeps --model and --profile, so the arm
        # spans several lines. The data mode is read before cmd_down.
        reset = BODY[BODY.index("--reset|reset)"):]
        reset = reset[:reset.index("cmd_down; cmd_up ;;")]
        assert '[ -n "$DATA_ARG" ] || DATA_ARG="$(val DATA)"' in reset


class TestTheProductionCopy:
    @needs_bash
    def test_no_copy_refuses_and_names_the_puller(self, tmp_path):
        (tmp_path / "copies").mkdir()
        res = _run(tmp_path / "repo", "--data", "prod", "--as", "a@b.test",
                   copies=tmp_path / "copies")
        assert res.returncode == 1
        assert "Run `bash scripts/prod_copy.sh` first" in res.stderr

    @needs_bash
    def test_the_newest_copy_wins_and_a_partial_pull_never_counts(self, tmp_path):
        copies = tmp_path / "copies"
        _copy(copies, "20261030T000000Z", "root:TASKS_LENS=old\n")
        _copy(copies, "20261101T023814Z", "root:TASKS_LENS=new\n")
        _copy(copies, ".20261102T000000Z", "root:TASKS_LENS=partial\n")
        gw = _print_env(tmp_path / "repo", args=("--data", "prod", "--as", "a@b.test"),
                        copies=copies)["gateway"]
        assert gw["TASKS_LENS"] == "new"

    @needs_bash
    def test_copy_overrides_the_choice(self, tmp_path):
        copies = tmp_path / "copies"
        old = _copy(copies, "20261030T000000Z", "root:TASKS_LENS=old\n")
        _copy(copies, "20261101T023814Z", "root:TASKS_LENS=new\n")
        gw = _print_env(tmp_path / "repo",
                        args=("--data", "prod", "--copy", old.as_posix(), "--as", "a@b.test"),
                        copies=copies)["gateway"]
        assert gw["TASKS_LENS"] == "old"

    @needs_bash
    def test_a_bad_checksum_refuses(self, tmp_path):
        d = _copy(tmp_path / "copies", "20261101T023814Z")
        (d / "staging.dump").write_bytes(b"changed on the way\n")
        res = _run(tmp_path / "repo", "--print-env", "--data", "prod", "--as", "a@b.test",
                   copies=tmp_path / "copies")
        assert res.returncode == 1
        assert "checksums" in res.stderr and "do not match" in res.stderr

    @needs_bash
    def test_a_copy_with_a_file_missing_refuses(self, tmp_path):
        d = _copy(tmp_path / "copies", "20261101T023814Z")
        (d / "SHA256SUMS").unlink()
        res = _run(tmp_path / "repo", "--print-env", "--data", "prod", "--as", "a@b.test",
                   copies=tmp_path / "copies")
        assert res.returncode == 1
        assert "has no SHA256SUMS" in res.stderr

    @needs_bash
    def test_the_sums_must_name_every_data_file(self, tmp_path):
        """A SHA256SUMS that names flags.env alone passes `sha256sum -c`,
        and the dump would go unchecked."""
        d = _copy(tmp_path / "copies", "20261101T023814Z")
        line = next(ln for ln in (d / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
                    if ln.endswith("flags.env"))
        (d / "SHA256SUMS").write_text(line + "\n", encoding="utf-8", newline="\n")
        res = _run(tmp_path / "repo", "--print-env", "--data", "prod", "--as", "a@b.test",
                   copies=tmp_path / "copies")
        assert res.returncode == 1
        assert "has no line for staging.dump" in res.stderr

    @needs_bash
    def test_the_held_switches_of_the_copy_arrive_off(self, tmp_path):
        """The copy's flags.env, through the same flag_env, and never the file
        that DEV_UP_FLAGS_FILE names."""
        copies = tmp_path / "copies"
        _copy(copies, "20261101T023814Z", (
            "root:IDENTITY_CUTOVER=true\nroot:REACH_ENABLED=true\n"
            "root:WEB_PUSH_ENABLED=true\nroot:TASKS_LENS=copy\n"
            "workbench:NEXT_PUBLIC_PUSH_ENABLED=1\n"
            "workbench:MEMBER_INVITE_EMAIL_ENABLED=true\n"))
        decoy = tmp_path / "decoy.env"
        decoy.write_text("root:TASKS_LENS=decoy\n", encoding="utf-8", newline="\n")
        env = _print_env(tmp_path / "repo", flags=decoy,
                         args=("--data", "prod", "--as", "a@b.test"), copies=copies)
        gw, web = env["gateway"], env["web"]
        assert gw["TASKS_LENS"] == "copy"
        assert gw["IDENTITY_CUTOVER"] == "true"
        assert gw["REACH_ENABLED"] == "false"
        assert gw["WEB_PUSH_ENABLED"] == "false"
        assert gw["EMAIL_SYNC_ENABLED"] == "false"
        assert web["NEXT_PUBLIC_PUSH_ENABLED"] == "0"
        assert web["MEMBER_INVITE_EMAIL_ENABLED"] == "false"

    @needs_bash
    def test_the_repo_flags_file_is_never_written(self, tmp_path):
        before = FLAGS.read_bytes()
        copies = tmp_path / "copies"
        _copy(copies, "20261101T023814Z", "root:REACH_ENABLED=true\n")
        _print_env(tmp_path / "repo", args=("--data", "prod", "--as", "a@b.test"), copies=copies)
        _run(tmp_path / "repo", "--refresh-flags", "--data", "prod", copies=copies)
        assert FLAGS.read_bytes() == before
        writes = [m.start() for m in re.finditer(r'> "\$FLAGS_FILE"', BODY)]
        refresh = _fn("cmd_refresh_flags")
        start = BODY.index(refresh)
        assert len(writes) == 1 and start < writes[0] < start + len(refresh)
        assert refresh.index("exit 2") < refresh.index('> "$FLAGS_FILE"')

    @needs_bash
    def test_as_is_the_member_of_every_identity_line(self, tmp_path):
        copies = tmp_path / "copies"
        _copy(copies, "20261101T023814Z")
        env = _print_env(tmp_path / "repo",
                         args=("--data", "prod", "--as", "Owner@Customer.Example"), copies=copies)
        assert env["gateway"]["EXECUTIVE_EMAILS"] == "owner@customer.example"
        assert env["web"]["EXECUTIVE_EMAILS"] == "owner@customer.example"
        assert env["web"]["DEV_SIGNED_IN_EMAIL"] == "owner@customer.example"
        assert all("DEMO_SIGNED_IN_EMAIL" not in values for values in env.values())

    @needs_bash
    def test_the_demo_stack_keeps_the_dev_member(self, tmp_path):
        env = _print_env(tmp_path)
        assert env["gateway"]["EXECUTIVE_EMAILS"] == "dev@fracktal.in"
        assert env["web"]["DEV_SIGNED_IN_EMAIL"] == "dev@fracktal.in"

    @needs_bash
    def test_print_env_needs_as_in_prod(self, tmp_path):
        copies = tmp_path / "copies"
        _copy(copies, "20261101T023814Z")
        res = _run(tmp_path / "repo", "--print-env", "--data", "prod", copies=copies)
        assert res.returncode == 1
        assert "needs --as <email>" in res.stderr

    @needs_bash
    def test_an_as_that_is_not_an_email_refuses_before_docker(self, tmp_path):
        copies = tmp_path / "copies"
        _copy(copies, "20261101T023814Z")
        res = _run(tmp_path / "repo", "--data", "prod", "--as", "x'; drop table app_user; --@y",
                   copies=copies)
        assert res.returncode == 1
        assert "is not an email address" in res.stderr
        assert not (tmp_path / "repo" / ".dev_up").exists(), "it refused after it made a stack"

    @needs_bash
    def test_refresh_flags_says_the_staging_box_is_retired(self, tmp_path):
        res = _run(tmp_path, "--refresh-flags")
        assert res.returncode == 2
        assert "metorite-dev is retired" in res.stderr


class TestTheRestore:
    def test_the_restore_is_one_run_of_staging_refresh_steps_4_to_6(self):
        sh = _restore_sh()
        assert sh.index("roles.txt") < sh.index("extensions.txt") < sh.index("pg_restore -U acb")
        assert "pg_restore -U acb -d acb_dev --no-owner --no-acl -L" in sh
        assert 'grep -vE "^[0-9]+; [0-9]+ [0-9]+ SCHEMA - public "' in sh
        assert "grep -qE '^pg_restore: error'" in sh
        assert "-U postgres" not in sh and "-d postgres" not in sh
        # The same name checks as staging_refresh.sh, so no copy line becomes SQL.
        refresh = STAGING_REFRESH.read_text(encoding="utf-8")
        for check in ('[[ "$role" =~ ^[A-Za-z0-9_]+$ ]] || continue',
                      '[[ "$ext" =~ ^[a-z0-9_-]+$ && "$nsp" =~ ^[a-z0-9_]+$ ]] || continue'):
            assert check in sh and check in refresh
        restore = _fn("restore_copy")
        assert restore.count('bash -c "$RESTORE_SH"') == 1
        # docker cp, because pg_restore -L needs a file it can seek in.
        assert restore.index('dk cp "$host_copy/$f"') < restore.index('bash -c "$RESTORE_SH"')

    @needs_bash
    def test_an_extension_of_the_image_is_never_skipped(self, tmp_path):
        """Task 6088. `printf | grep -q` under pipefail lost a race: grep stops
        at the match, printf dies of SIGPIPE, and the pipe is a failure. The
        restore then skipped pg_trgm, which the image holds. The slow `printf`
        here makes that race certain."""
        sh = _restore_sh()
        start = sh.index("while IFS='|' read -r ext nsp; do")
        done = 'done < "$d/extensions.txt"'
        loop = sh[start: sh.index(done, start) + len(done)]
        (tmp_path / "extensions.txt").write_text(
            "pg_trgm|public\npg_graphql|graphql\n", encoding="utf-8", newline="\n")
        script = tmp_path / "loop.sh"
        script.write_text(f"""set -euo pipefail
d='{tmp_path.as_posix()}'
q() {{ echo "made: $2"; }}
printf() {{ shift; while IFS= read -r line; do echo "$line"; sleep 0.3; done <<<"$1"; }}
available=$'pg_trgm\nuuid-ossp\nvector'
{loop}
""", encoding="utf-8", newline="\n")
        res = subprocess.run([_BASH, script.as_posix()], capture_output=True, text=True,
                             encoding="utf-8", timeout=60)
        assert res.returncode == 0, res.stderr
        assert 'CREATE EXTENSION IF NOT EXISTS "pg_trgm"' in res.stdout, res.stdout
        assert "extension pg_trgm is not in the image" not in res.stdout
        assert "extension pg_graphql is not in the image, so it is skipped" in res.stdout

    def test_the_prod_server_has_room_for_the_ivfflat_index(self):
        """An IVFFlat index (lists = 100) on about 9,500 vector(1536) rows
        needs 65 MB. The default is 64 MB, and production's nightly verify
        failed that way on 2026-10-31 (LD-8c). The setting is a server flag
        of the pg17 container, so every session of the restore has it. R8
        reads it back with SHOW in test_dev_up_prod_r8.py."""
        start = _fn("start_containers")
        match = re.search(
            r'if \[ "\$DATA" = prod \]; then pg_args=\(-c maintenance_work_mem=(\d+)MB\); fi', start)
        assert match, "the pg17 container of --data prod lost its maintenance_work_mem"
        assert int(match.group(1)) >= 256
        # After the image name: before it, -c is docker's --cpu-shares.
        assert '"$PG_IMAGE" "${pg_args[@]}" >/dev/null' in start
        # A memory cap under 1g would undo the setting.
        cap = re.search(r"--memory[= ](\d+)([mg])", start)
        assert cap is None or (cap.group(2) == "g" and int(cap.group(1)) >= 1)
        header = BODY[: BODY.index("set -euo pipefail")]
        assert "maintenance_work_mem=256MB" in header

    def test_the_demo_server_keeps_the_flags_it_has_today(self):
        """pg_args is empty in demo mode, so the demo container is unchanged."""
        start = _fn("start_containers")
        assert "local -a pg_args=()" in start
        assert start.count("pg_args=(") == 2, "one empty default and one prod value"

    def test_the_copy_holds_the_promotion_so_neither_seed_nor_promotion_runs(self):
        prod = _fn("build_prod_database")
        for name in ("generated/", "01_add_columns", "04_policies", "01_schema.sql", "seed_demo"):
            assert name not in prod, name
        up = _fn("cmd_up")
        assert re.search(r'if \[ "\$DATA" = prod \]; then\s+build_prod_database\s+check_as\s+'
                         r'else\s+build_database\s+fi', up)
        guard = up.index('if [ "$DATA" = demo ] && ! seeded; then')
        assert guard < up.index("seed_demo.py") < up.index("\n  fi\n", guard)
        assert up.count("seed_demo.py") == 1

    def test_push_keys_go_before_the_gateway_starts_on_each_start(self):
        prod = _fn("build_prod_database")
        # After the restore branch, so it runs on every start, not only once.
        assert prod.index("\n  fi\n") < prod.index('pg_sql -c "DELETE FROM push_subscriptions"')
        up = _fn("cmd_up")
        # Task 5594: the launch moved into start_gateway, which cmd_up calls.
        assert "launch gateway" in _fn("start_gateway")
        assert up.index("build_prod_database") < up.index("start_gateway")

    def test_the_app_role_is_granted_then_the_branch_migrations_run(self):
        prod = _fn("build_prod_database")
        assert (prod.index("ensure_app_role") < prod.index("grant_app_role")
                < prod.index("run_migrations"))
        assert "NOSUPERUSER" in _fn("ensure_app_role") and "NOBYPASSRLS" in _fn("ensure_app_role")
        assert "bash /app/scripts/apply_migrations.sh" in _fn("run_migrations")

    def test_the_member_is_checked_as_the_superuser_before_the_gateway(self):
        up = _fn("cmd_up")
        assert up.index("check_as") < up.index("start_gateway")
        members = BODY[BODY.index('MEMBERS_SQL="'): BODY.index('ORDER BY 1"')]
        assert "u.status = 'active' AND m.status = 'active'" in members
        assert "$AS" not in members, "the email must never become SQL"
        assert "-U acb -d acb_dev" in _fn("check_as")


class TestGatewayUrl:
    """Task 2455. The skill tools read `GATEWAY_URL` and default to
    `http://localhost:8080`. On this PC another process can listen there, so a
    tool write went to that process (a 501 from a fake LLM was the proof). The
    gateway of the stack must name ITSELF."""

    @needs_bash
    def test_the_gateway_names_its_own_port(self, tmp_path):
        env = _print_env(tmp_path)
        assert env["gateway"]["GATEWAY_URL"] == "http://127.0.0.1:8400"

    @needs_bash
    def test_the_web_app_keeps_its_own_variable(self, tmp_path):
        assert "GATEWAY_URL" not in _print_env(tmp_path)["web"]

    @needs_bash
    def test_every_gateway_line_is_a_name_and_a_value(self, tmp_path):
        """A stray word in the printf list (a literal backslash-n once put an
        `n` line there) is no setting. The parser of `_print_env` drops it
        silently, so this test reads the raw lines."""
        raw = _print_env_raw(tmp_path).stdout.splitlines()
        start = raw.index("[gateway]")
        body = []
        for line in raw[start + 1:]:
            if line.startswith("["):
                break
            if line.strip():
                body.append(line)
        bad = [line for line in body if "=" not in line]
        assert bad == [], bad


class TestToolPacks:
    """Task 2455 item 2. `DEV_UP_TOOL_PACKS` turns chat tool packs on for the
    orgs of this stack only. Empty gives no pack."""

    @needs_bash
    def test_no_pack_by_default(self, tmp_path):
        gw = _print_env(tmp_path)["gateway"]
        assert "TOOL_PACKS" not in gw
        assert "TOOL_PACKS_ORGS" not in gw

    @needs_bash
    def test_the_named_packs_are_on_for_every_org_of_the_stack(self, tmp_path):
        gw = _print_env(tmp_path, extra={"DEV_UP_TOOL_PACKS": "studio, crm"})["gateway"]
        assert gw["TOOL_PACKS"] == "studio,crm"
        assert gw["TOOL_PACKS_ORGS"] == "*"

    @needs_bash
    def test_a_bad_value_is_skipped(self, tmp_path):
        res = _print_env_raw(tmp_path, extra={"DEV_UP_TOOL_PACKS": "studio;rm"})
        assert "TOOL_PACKS" not in res.stdout
        assert "DEV_UP_TOOL_PACKS skips" in res.stderr

    @needs_bash
    def test_the_web_app_gets_no_pack(self, tmp_path):
        web = _print_env(tmp_path, extra={"DEV_UP_TOOL_PACKS": "studio"})["web"]
        assert "TOOL_PACKS" not in web


class TestFiles:
    """STU-FILE slice 10 (task 5778). ``--files`` starts a local MinIO for the
    stack and turns the Studio file upload on. Off by default, it sets nothing.
    The store takes the key-pair mode of ``acb_common/object_store.py``, never
    the Supabase sign-in, and its password comes from the random token of the
    stack and never reaches the argv of a process."""

    STORE = ("OBJECT_STORE_ENABLED", "OBJECT_STORE_BACKEND", "OBJECT_STORE_ENDPOINT",
             "OBJECT_STORE_REGION", "OBJECT_STORE_BUCKET", "OBJECT_STORE_ACCESS_KEY_ID",
             "OBJECT_STORE_SECRET_ACCESS_KEY", "STUDIO_FILE_UPLOAD_ORGS")

    @needs_bash
    def test_off_by_default_the_stack_has_no_store_and_no_upload(self, tmp_path):
        """Mutation: print the store lines with FILES at 0 -> red."""
        env = _print_env(tmp_path)
        for section in ("gateway", "web"):
            for name in self.STORE:
                assert name not in env[section], (section, name)

    @needs_bash
    def test_files_gives_the_gateway_a_loopback_store_with_a_key_pair(self, tmp_path):
        """Mutations: a Supabase name, an endpoint off the loopback, a fixed
        password or a web line -> red."""
        env = _print_env(tmp_path, args=("--files",))
        gw = env["gateway"]
        assert gw["OBJECT_STORE_ENABLED"] == "true"
        assert gw["OBJECT_STORE_BACKEND"] == "s3"
        # --print-env with no state: slot 0, so 6500 + 0.
        assert gw["OBJECT_STORE_ENDPOINT"] == "http://127.0.0.1:6500"
        assert gw["OBJECT_STORE_BUCKET"] == "metorite-dev-files"
        assert gw["OBJECT_STORE_ACCESS_KEY_ID"] == "metorite-dev"
        # The token of --print-env with no state is dev-preview.
        assert gw["OBJECT_STORE_SECRET_ACCESS_KEY"] == "files-preview"
        assert gw["STUDIO_FILE_UPLOAD_ORGS"] == "*"
        for name in ("OBJECT_STORE_SUPABASE_URL", "OBJECT_STORE_AUTH_EMAIL", "OBJECT_STORE_AUTH_PASSWORD"):
            assert name not in gw, name
        for name in self.STORE:
            assert name not in env["web"], name

    @needs_bash
    def test_the_store_lines_come_last_so_no_switch_turns_them_off(self, tmp_path):
        """A flags file can carry OBJECT_STORE_ENABLED (it matches the SWITCH
        pattern). ``env -i`` keeps the last value of a name, so the store lines
        must come after it. Mutation: call files_env before flag_env -> red."""
        flags = tmp_path / "flags.env"
        flags.write_text("root:OBJECT_STORE_ENABLED=false\n", encoding="utf-8")
        res = _print_env_raw(tmp_path / "repo", flags=flags, args=("--files",))
        lines = [ln for ln in res.stdout.splitlines() if ln.startswith("OBJECT_STORE_ENABLED=")]
        assert lines[-1] == "OBJECT_STORE_ENABLED=true", lines
        body = _function("gateway_env")
        assert body.rstrip().splitlines()[-2].strip() == "files_env"

    @staticmethod
    def _docker_run(start: str) -> tuple[str, str]:
        """The line before ``dk run`` and the whole ``dk run`` command, with its continuation lines."""
        lines = start.splitlines()
        at = next(i for i, ln in enumerate(lines) if "dk run" in ln)
        end = at
        while lines[end].rstrip().endswith("\\"):
            end += 1
        return lines[at - 1], "\n".join(lines[at:end + 1])

    def test_the_password_never_reaches_an_argv(self):
        """The password reaches docker by name only: the env prefix of the
        command sets it, and the command names it with ``-e NAME``. Mutations,
        each red: ``-e MINIO_ROOT_PASSWORD=$(files_password)``, the same with
        quotes, and ``-e X=$(files_password)`` (verifier P2-1 of PR 4754). The
        bucket step gives mc the password in MC_HOST_local, by name too, so
        no argv of the container holds it either (task 6463)."""
        before, run = self._docker_run(_function("files_run"))
        assert before.strip() == 'MINIO_ROOT_USER="$FILES_USER" MINIO_ROOT_PASSWORD="$(files_password)" \\', before
        assert "-e MINIO_ROOT_USER -e MINIO_ROOT_PASSWORD" in run
        for leak in ("files_password", "MINIO_ROOT_PASSWORD=", "TOKEN"):
            assert leak not in run, (leak, run)
        bucket = _function("files_bucket").splitlines()
        at = next(i for i, ln in enumerate(bucket) if "mc mb" in ln)
        assert bucket[at - 1].strip().startswith('MC_HOST_local="http://$FILES_USER:$(files_password)@127.0.0.1:9000" \\')
        assert "dk exec -e MC_HOST_local " in bucket[at] and "files_password" not in bucket[at], bucket[at]
        assert "mc alias set" not in BODY and '"$MINIO_ROOT_PASSWORD"' not in BODY
        assert "${TOKEN#dev-}" in BODY[BODY.index("files_password()"):BODY.index("files_password()") + 80]

    def test_the_store_port_binds_the_loopback_only(self):
        """The MinIO port binds DB_BIND, which is 127.0.0.1 on a plain host.
        Mutation: ``-p "$FILES_PORT:9000"`` binds every interface -> red
        (verifier P2-2 of PR 4754)."""
        _, run = self._docker_run(_function("files_run"))
        assert '-p "$DB_BIND:$FILES_PORT:9000"' in run, run
        assert len(re.findall(r"(?<!\S)-p\s", run)) == 1, run
        assert 'DB_BIND="${DEV_UP_BIND:-127.0.0.1}"' in BODY

    @staticmethod
    def _shell(script: str, docker: str) -> tuple[int, list[str], str]:
        """Run the real functions of the store with a fake ``dk``. ``docker``
        is the body of the fake: it sees the arguments in ``$*`` and may set
        the exit code. Each call goes to the log, one line each."""
        if _BASH is None:
            pytest.skip("needs bash")
        line = next(ln for ln in BODY.splitlines() if ln.startswith("files_password()"))
        funcs = "\n".join([line] + [_function(n) for n in ("files_run", "files_ready", "files_bucket", "start_files",
                                                             "sync_files", "gw_sig")])
        body = f"""
NAME=metorite-dev-t; TOKEN=dev-abc; FILES_USER=metorite-dev; FILES_BUCKET=metorite-dev-files
FILES_IMAGE=img; FILES_PORT=6500; DB_BIND=127.0.0.1; REPO=/r; MODEL=0; PROFILES=studio
LOG=$(mktemp)
say() {{ :; }}
fail() {{ echo "FAIL $*"; cat "$LOG"; exit 9; }}
sleep() {{ :; }}
port_busy() {{ return 1; }}
dk() {{
  echo "$*" >> "$LOG"
  {docker}
}}
{funcs}
{script}
cat "$LOG"
"""
        r = subprocess.run([_BASH, "-c", body], capture_output=True, text=True, encoding="utf-8", timeout=60)
        return r.returncode, r.stdout.splitlines(), r.stderr

    def test_a_container_with_another_password_is_made_again(self):
        """Task 6463 (review P2 of PR 4754): a container of an older stack with
        the same name runs, but the password of this stack does not open it.
        The start removes it with its volume and makes it again. Mutation:
        check the bucket with the container's own password, or skip the
        removal -> red."""
        fake = """
case "$*" in
  "inspect -f {{.State.Running}} metorite-dev-t-files") echo true ;;
  *"mc mb"*) [ -f "$LOG.new" ] ;;
  "run -d"*) : > "$LOG.new" ;;
esac
"""
        code, log, err = self._shell("start_files", fake)
        assert code == 0, (log, err)
        rm = next(i for i, ln in enumerate(log) if ln.startswith("rm -f -v metorite-dev-t-files"))
        run = next(i for i, ln in enumerate(log) if ln.startswith("run -d --name metorite-dev-t-files"))
        assert rm < run, log
        assert any("exec -e MC_HOST_local metorite-dev-t-files mc mb --ignore-existing local/metorite-dev-files" in ln
                   for ln in log[run:]), log

    def test_a_container_with_the_password_of_this_stack_is_kept(self):
        fake = """
case "$*" in
  "inspect -f {{.State.Running}} metorite-dev-t-files") echo true ;;
esac
"""
        code, log, err = self._shell("start_files", fake)
        assert code == 0, (log, err)
        assert not any(ln.startswith(("rm ", "run ")) for ln in log), log

    def test_no_files_stops_a_running_store_and_files_starts_it(self):
        """``sync_files``: with --no-files a running store stops, and its data
        stays. Mutation: drop the stop -> red."""
        fake = """
case "$*" in
  "inspect -f {{.State.Running}} metorite-dev-t-files") echo true ;;
esac
"""
        code, log, _ = self._shell("FILES=0; sync_files", fake)
        assert code == 0 and "stop metorite-dev-t-files" in log, log
        assert not any(ln.startswith("rm ") for ln in log), log

    def test_the_gateway_signature_names_files_only_when_on(self):
        """A stack with no store keeps the signature it had before --files, so
        its gateway does not start again (review P3 of PR 4754). Mutation:
        print ``files=$FILES`` always -> red."""
        _, off, _ = self._shell('FILES=0; echo "SIG[$(gw_sig)]"', ":")
        _, on, _ = self._shell('FILES=1; echo "SIG[$(gw_sig)]"', ":")
        assert "SIG[model=0 profile=studio]" in off, off
        assert "SIG[model=0 profile=studio files=1]" in on, on

    def test_the_slot_choice_checks_the_store_port_only_with_files(self):
        """Mutation: drop the FILES guard of the slot choice -> red."""
        assert '{ [ "$FILES" != 1 ] || ! port_busy "$FILES_PORT"; }' in _function("new_state")

    def test_the_banner_says_when_the_upload_needs_the_studio_profile(self):
        """With --files and no studio profile, the store runs, but the upload
        needs code first too (task 6463). Mutation: one sentence for both -> red."""
        up = _function("cmd_up")
        assert 'upload="The Studio file upload needs --profile studio too."' in up
        assert 'case ",$PROFILES," in *,studio,*) upload="Studio file upload is on." ;; esac' in up

    def test_the_image_is_pinned_by_its_digest(self):
        line = next(ln for ln in BODY.splitlines() if ln.startswith("FILES_IMAGE="))
        assert re.fullmatch(r'FILES_IMAGE="pgsty/minio@sha256:[0-9a-f]{64}"', line), line

    def test_the_option_stays_with_the_stack_and_down_removes_its_data(self):
        """--files is saved in the state, a reset keeps it, the gateway
        signature names it, a restart of the gateway starts the store, and
        --down removes the container and its volume."""
        save = next(ln for ln in BODY.splitlines() if ln.startswith("save_opts() {"))
        assert 'set_state FILES "$FILES"' in save, save
        reset = BODY[BODY.index("--reset|reset)"):BODY.index("cmd_down; cmd_up ;;")]
        assert 'FILES_ARG="$(val FILES)"' in reset
        assert "files=1" in _function("gw_sig")
        assert "sync_files" in BODY[BODY.index("    gateway) sync_model"):].splitlines()[0]
        assert 'dk rm -f -v "$NAME-files"' in _function("cmd_down")
        assert "sync_files" in _function("cmd_up")


# -- LANE-LIFE-2 (task 4630): stop_one signals only a process of this worktree --


def _stop_one(tmp_path: Path, cwds: dict[int, Path], pid_file: int | None, listeners: list[int]):
    """Run the real ours_pid and stop_one with a fake /proc and stubs for
    kill, sleep and listener_pid. Returns (exit code, kill calls, output)."""
    if os.name == "nt" or shutil.which("bash") is None:
        pytest.skip("needs a POSIX bash")
    funcs = BODY[BODY.index("ours_pid() {"):BODY.index("# wait_http <url> <seconds>")]
    proc = tmp_path / "proc"
    for pid, cwd in cwds.items():
        (proc / str(pid)).mkdir(parents=True)
        (proc / str(pid) / "cwd").symlink_to(cwd)
    state = tmp_path / "state"
    state.mkdir()
    if pid_file is not None:
        (state / "web.pid").write_text(f"{pid_file} \n", encoding="utf-8")
    kills = tmp_path / "kills"
    lst = tmp_path / "listeners"
    lst.write_text("\n".join(map(str, listeners)), encoding="utf-8")
    script = f"""
WIN=0; REPO={tmp_path / 'wt-a'}; STATE_DIR={state}; DEV_UP_PROC={proc}
say() {{ echo "$*"; }}
fail() {{ echo "FAIL $*"; exit 9; }}
sleep() {{ :; }}
kill() {{
  if [ "$1" = -0 ]; then return 0; fi
  echo "$*" >> {kills}
  local p="${{@: -1}}"; p="${{p#-}}"
  sed -i "/^$p\\$/d" {lst}
}}
listener_pid() {{ head -1 {lst}; }}
{funcs}
stop_one web 3401
"""
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
    calls = kills.read_text(encoding="utf-8").splitlines() if kills.exists() else []
    return r.returncode, calls, r.stdout


def test_stop_one_leaves_a_stale_pid_and_a_listener_of_another_tree(tmp_path):
    mine, other = tmp_path / "wt-a", tmp_path / "wt-b"
    mine.mkdir(), other.mkdir()
    rc, calls, out = _stop_one(tmp_path, {500: other, 600: other}, pid_file=500, listeners=[600])
    assert rc == 0, out
    assert calls == []
    assert f"pid 500 is not ours, left (cwd {other})" in out
    assert f"the listener 600 on port 3401 is not ours, left (cwd {other})" in out


def test_stop_one_names_a_pid_whose_cwd_was_deleted(tmp_path):
    mine = tmp_path / "wt-a"
    mine.mkdir()
    gone = Path(f"{mine} (deleted)")  # how /proc shows the cwd of a deleted worktree
    rc, calls, out = _stop_one(tmp_path, {500: gone}, pid_file=500, listeners=[])
    assert rc == 0 and calls == []
    assert f"pid 500 is not ours, left (cwd {gone})" in out


def test_stop_one_still_stops_the_stacks_own_pid_and_listener(tmp_path):
    mine = tmp_path / "wt-a"
    (mine / "workbench").mkdir(parents=True)
    rc, calls, out = _stop_one(tmp_path, {500: mine / "workbench", 600: mine}, pid_file=500, listeners=[600])
    assert rc == 0, out
    assert calls == ["-TERM -- -500", "-TERM 600"]


@needs_bash
@pytest.mark.skipif(os.name == "nt", reason="the fake npm is a posix shell script")
def test_the_screen_runtime_builds_before_next_dev_only_with_its_flag(tmp_path):
    """STU-L1a (task 4785): the stack starts `next dev` direct, so `predev`
    never runs. `build_screen_runtime` runs `npm run build:screen` once when
    the web app gets NEXT_PUBLIC_STUDIO_CODE_SCREENS=1, and never without it.
    The test runs the function in bash with a fake `npm` on PATH.
    Mutation: drop the flag test of `build_screen_runtime` -> red."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    marker = tmp_path / "npm-args"
    npm = bin_dir / "npm"
    npm.write_text(f"#!/bin/sh\necho \"$*\" > '{marker.as_posix()}'\n", encoding="utf-8")
    npm.chmod(0o755)
    state = tmp_path / "state"
    state.mkdir()

    def run(flag_line: str) -> subprocess.CompletedProcess:
        harness = "\n".join([
            "set -euo pipefail",
            f"STATE_DIR='{state.as_posix()}'",
            "say() { printf '%s\\n' \"$*\"; }",
            f"web_env() {{ printf '%s\\n' 'PATH={bin_dir.as_posix()}:/usr/bin:/bin' '{flag_line}'; }}",
            _function("build_screen_runtime"),
            f"build_screen_runtime '{tmp_path.as_posix()}'",
        ])
        return subprocess.run([_BASH, "-c", harness], capture_output=True, text=True,
                              timeout=30, env={**os.environ})

    for off in ("NEXT_PUBLIC_STUDIO_CODE_SCREENS=0", "NEXT_PUBLIC_OTHER=1", "NEXT_PUBLIC_STUDIO_CODE_SCREENS=true"):
        res = run(off)
        assert res.returncode == 0, res.stderr
        assert not marker.exists(), off
    res = run("NEXT_PUBLIC_STUDIO_CODE_SCREENS=1")
    assert res.returncode == 0, res.stderr
    assert marker.read_text(encoding="utf-8").strip() == "run build:screen"
    assert "building the custom screen runtime" in res.stdout


# ── The dev container and the key template (task 5638, DEVX-LOCAL-2) ────────

DEVCONTAINER = ROOT / ".devcontainer" / "devcontainer.json"
KEY_EXAMPLE = ROOT / "scripts" / "dev_up" / "llm.env.example"


class TestDevContainer:
    def test_the_key_template_has_exactly_two_keys_and_no_value(self):
        lines = [
            ln.strip() for ln in KEY_EXAMPLE.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]
        assert lines == ["GEMINI_API_KEY=", "ANTHROPIC_API_KEY="]

    def test_the_devcontainer_parses_and_forwards_the_stack_ports(self):
        cfg = json.loads(DEVCONTAINER.read_text(encoding="utf-8"))
        assert (DEVCONTAINER.parent / cfg["build"]["dockerfile"]).is_file()
        assert {3440, 8440, 8490} <= set(cfg["forwardPorts"])
        mounts = " ".join(cfg["mounts"])
        assert "/var/run/docker.sock" in mounts
        # Only the key file goes in. A developer folder can hold other secrets (task 5638 review).
        assert re.search(r"\.metorite/secrets/llm\.env,target=[^,]+/llm\.env,type=bind,readonly", mounts)
        assert not re.search(r"\.metorite/secrets,", mounts), "never mount the whole secrets folder"

    def test_the_forwarded_ports_are_the_ports_of_the_pinned_slot(self):
        docker = (DEVCONTAINER.parent / "Dockerfile").read_text(encoding="utf-8")
        slot = int(re.search(r"DEV_UP_SLOT=(\d+)", docker).group(1))
        cfg = json.loads(DEVCONTAINER.read_text(encoding="utf-8"))
        assert {3400 + slot, 8400 + slot, 8450 + slot} <= set(cfg["forwardPorts"])
        assert "DEV_UP_IN_CONTAINER=1" in docker and "DEV_UP_DB_HOST=host.docker.internal" in docker

    def test_the_image_holds_the_tools_of_the_stack_and_the_robot(self):
        docker = (DEVCONTAINER.parent / "Dockerfile").read_text(encoding="utf-8")
        for needle in ("postgresql-client", "nodejs", "docker-ce-cli", "/uv", "playwright@", "install --with-deps chromium"):
            assert needle in docker, needle

    def test_no_key_message_names_the_example_file_and_no_value(self, tmp_path):
        repo = tmp_path / "repo"
        repo.mkdir()
        res = _run(repo, "--model", extra={"DEV_MODEL_KEY_FILE": (tmp_path / "no.env").as_posix()})
        assert res.returncode != 0
        assert "llm.env.example" in res.stderr
        assert "no.env" in res.stderr

    def test_the_database_host_is_one_name_that_the_container_can_change(self, tmp_path):
        res = _run(tmp_path / "repo", "--print-env", extra={"DEV_UP_DB_HOST": "host.docker.internal"})
        assert res.returncode == 0, res.stderr
        assert "@host.docker.internal:" in res.stdout and "@127.0.0.1:" not in res.stdout
        plain = _run(tmp_path / "repo2", "--print-env")
        assert "@127.0.0.1:" in plain.stdout

    def test_in_a_container_the_files_go_in_by_copy_and_not_by_bind_mount(self):
        assert "dk cp" in BODY and 'IN_CONTAINER" = 1' in BODY

    def test_the_demo_seed_accepts_the_host_name_of_the_container_and_no_remote_host(self, monkeypatch):
        # Behaviour, not text: host.docker.internal passes only with DEV_UP_IN_CONTAINER=1, and a remote host never.
        import importlib.util
        spec = importlib.util.spec_from_file_location("seed_demo_t", ROOT / "scripts" / "demo_seed" / "seed_demo.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        def verdict(dsn: str, in_container: bool) -> bool:
            monkeypatch.setattr(mod, "DSN", dsn)
            monkeypatch.setattr(mod, "GATEWAY", "http://127.0.0.1:8440")
            if in_container:
                monkeypatch.setenv("DEV_UP_IN_CONTAINER", "1")
            else:
                monkeypatch.delenv("DEV_UP_IN_CONTAINER", raising=False)
            try:
                mod.refuse_non_local()
                return True
            except SystemExit:
                return False

        assert verdict("postgresql://acb:acb@127.0.0.1:6440/acb_dev", False)
        assert verdict("postgresql://acb:acb@host.docker.internal:6440/acb_dev", True)
        assert not verdict("postgresql://acb:acb@host.docker.internal:6440/acb_dev", False)
        assert not verdict("postgresql://acb:acb@db.example.com:5432/acb", True)
