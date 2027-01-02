"""Task 7485: the switch of the change record on Aroh, by its source.

Runbook: ``deploy/gcp/CHANGE_RECORD.md``. The database half is
``test_aroh_change_record_r8.py``. It fences (R7):

1. The word in ``change_record.conf`` is the agreed one. ⚠️ ``AGREED`` changes
   only with the yes of Ishaan by name.
2. ``db_init.sh`` reads the setting before any change, and it runs the two parts
   directly before and after the steps.
3. A wrong setting, or a table text that the script cannot read, stops with a
   line that says why, and no SQL runs.
4. A busy lock tries again, five times at most. Another error stops at once.
5. ⚠️ The release path gives its mark, ``AROH_DEPLOY_PHASE=build``, down to
   ``db_init.sh``, which takes it as its first word. So a release and a restart differ.
6. An entry that must not be there stops a release and not a restart. A state that is
   not proven is tried two times, and then it stops both.
7. The script removes no row, and Metorite does not use it.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
AGREED = "off"

HEAD = "CREATE TABLE IF NOT EXISTS pm_change_log ("
STEP = f"{HEAD}\n    seq BIGINT\n);\nCREATE INDEX x ON pm_change_log (seq);\n"

#: The helpers of db_init.sh. A query ends the test, because this half runs none.
RUN = """
set -euo pipefail
q() { echo SQL-RAN; exit 9; }; qv() { echo SQL-RAN; exit 9; }
say() { echo "$*"; }; note() { echo "$*"; }
fail() { echo "!! $*" >&2; exit 1; }
. "$1/change_record.sh"
change_record_read
echo "READ $CHANGE_RECORD"
printf '%s\\n' "$CHANGE_RECORD_TABLE"
"""


def _read(tmp: Path, setting: str | None, steps: dict[str, str]) -> subprocess.CompletedProcess:
    gcp, pg = tmp / "gcp", tmp / "infra" / "postgres"
    gcp.mkdir()
    pg.mkdir(parents=True)
    shutil.copy(GCP / "change_record.sh", gcp)
    if setting is not None:
        (gcp / "change_record.conf").write_text(setting, encoding="utf-8")
    (pg / "01_schema.sql").write_text("SELECT 1;\n", encoding="utf-8")
    for name, text in steps.items():
        (pg / name).write_text(text, encoding="utf-8")
    return subprocess.run(["bash", "-c", RUN, "run", str(gcp)], cwd=tmp, capture_output=True,
                          text=True, timeout=30, check=False)


def test_the_word_in_the_file_is_the_agreed_one() -> None:
    lines = [x for x in (GCP / "change_record.conf").read_text(encoding="utf-8").splitlines()
             if x.strip() and not x.startswith("#")]
    assert lines == [f"CHANGE_RECORD={AGREED}"], "a change needs the yes of Ishaan by name"


@pytest.mark.parametrize("setting", ["off", "on"])
def test_it_reads_the_setting_and_the_text_of_the_table(tmp_path: Path, setting: str) -> None:
    got = _read(tmp_path, f"# a comment\nCHANGE_RECORD={setting}\n", {"915_log.sql": STEP})
    assert got.returncode == 0, got.stderr
    assert got.stdout == f"READ {setting}\n{HEAD}\n    seq BIGINT\n);\n"


@pytest.mark.parametrize("setting", [
    None, "", "CHANGE_RECORD=\n", "CHANGE_RECORD=ON\n", "CHANGE_RECORD=yes\n",
    "CHANGE_RECORD=off on\n", " CHANGE_RECORD=off\n", 'CHANGE_RECORD="off"\n',
    "CHANGE_RECORD=off\nCHANGE_RECORD=on\n", "# CHANGE_RECORD=off\n", "CHANGE_RECORD=off # no\n",
])
def test_a_wrong_setting_stops(tmp_path: Path, setting: str | None) -> None:
    got = _read(tmp_path, setting, {"915_log.sql": STEP})
    assert got.returncode == 1 and "READ" not in got.stdout
    assert "change_record.conf" in got.stderr and "CHANGE_RECORD.md" in got.stderr
    assert "SQL-RAN" not in got.stdout


@pytest.mark.parametrize("steps", [
    {"915_log.sql": STEP.replace(HEAD, HEAD.lower())},
    {"915_log.sql": STEP.replace(HEAD, "CREATE TABLE pm_change_log (")},
    {"915_log.sql": STEP.replace("\n);\n", "\n) WITH (fillfactor = 90);\n")},
    {"915_log.sql": STEP, "930_again.sql": STEP},
    {"915_log.sql": STEP + STEP},
    {"927_parts.sql": "CREATE INDEX x ON pm_change_log (seq);\n"},
], ids=["lower case", "no guard", "another end", "two files", "twice", "no table"])
def test_a_text_that_it_cannot_read_stops(tmp_path: Path, steps: dict[str, str]) -> None:
    got = _read(tmp_path, "CHANGE_RECORD=off\n", steps)
    assert got.returncode == 1 and "READ" not in got.stdout
    assert "No step ran" in got.stderr and "SQL-RAN" not in got.stdout


def test_no_step_takes_the_table_or_a_trigger_away() -> None:
    """The stop sits on the table. A step that makes the table again would lose it."""
    bad = re.compile(r"\b(DROP\s+TABLE|RENAME|DROP\s+TRIGGER|DISABLE\s+TRIGGER|TRUNCATE)\b", re.I)
    for f in (ROOT / "infra" / "postgres").glob("[0-9]*_*.sql"):
        code = re.sub(r"--.*", "", f.read_text(encoding="utf-8"))
        for statement in code.split(";"):
            if re.search(r"\bpm_change_log\b", statement):
                assert not bad.search(statement), f"{f.name}: read deploy/gcp/CHANGE_RECORD.md"


def test_a_version_with_no_record_has_nothing_to_switch(tmp_path: Path) -> None:
    got = _read(tmp_path, "CHANGE_RECORD=off\n", {"341_crm_change_log.sql": "SELECT 1;\n"})
    assert (got.returncode, got.stdout) == (0, "READ off\n\n")


def test_the_real_step_has_the_form_that_the_script_reads(tmp_path: Path) -> None:
    steps = {f.name: f.read_text(encoding="utf-8")
             for f in (ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
             if re.search(r"\bpm_change_log\b", f.read_text(encoding="utf-8"))}
    got = _read(tmp_path, "CHANGE_RECORD=off\n", steps)
    assert got.returncode == 0, got.stderr
    assert got.stdout.count("CREATE TABLE") == 1
    assert "organization_id UUID NOT NULL" in got.stdout and "private_owner" in got.stdout


@pytest.mark.parametrize(("error", "busy", "calls", "code"), [
    ("canceling statement due to lock timeout", 2, 3, 0),
    ("canceling statement due to lock timeout", 9, 5, 1),
    ("permission denied for table pm_change_log", 9, 1, 1),
])
def test_a_busy_lock_tries_again(
    tmp_path: Path, error: str, busy: int, calls: int, code: int,
) -> None:
    script = f"""set -euo pipefail
note() {{ :; }}; fail() {{ exit 1; }}
q() {{
  cat > /dev/null
  echo x >> "{tmp_path}/calls"
  [ "$(wc -l < "{tmp_path}/calls")" -gt {busy} ] || {{ echo "{error}" >&2; return 1; }}
}}
. "{GCP}/change_record.sh"
echo 'SELECT 1;' | _change_record_sql
"""
    got = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30,
                         check=False, env={"PATH": "/usr/bin:/bin", "CHANGE_RECORD_RETRY_S": "0"})
    assert got.returncode == code, got.stderr
    assert len((tmp_path / "calls").read_text(encoding="utf-8").splitlines()) == calls
    assert (error in got.stderr) is (code == 1)


def test_db_init_runs_the_parts_in_order() -> None:
    lines = [x.strip() for x in (GCP / "db_init.sh").read_text(encoding="utf-8").splitlines()]
    lines = [x for x in lines if x and not x.startswith("#")]

    def at(start: str) -> int:
        found = [i for i, x in enumerate(lines) if x.startswith(start)]
        assert len(found) == 1, f"{start}: {len(found)} lines"
        return found[0]

    assert at('. "$(dirname "${BASH_SOURCE[0]}")/change_record.sh"') < at("change_record_read")
    assert at("change_record_read") < at('say "1. The databases')
    runner = at("bash scripts/apply_migrations.sh")
    # The runner is one command on two lines, so nothing stands between.
    assert at('AROH_DEPLOY_PHASE="${1:-}"') < runner - 2  # before its first use
    assert at("change_record_before") == runner - 2 and at("change_record_after") == runner + 1


def test_the_release_path_gives_its_mark() -> None:
    def line(name: str, part: str) -> str:
        found = [x.strip() for x in (GCP / name).read_text(encoding="utf-8").splitlines()
                 if part in x and not x.lstrip().startswith("#")]
        assert len(found) == 1, f"{name}: {len(found)} lines with {part}"
        return found[0]

    # release.sh -> deploy.sh -> db_init.sh, and nobody sets it again on the way.
    assert " AROH_DEPLOY_PHASE=build bash " in line("release.sh", "the build phase failed")
    assert line("deploy.sh", "phase=") == 'phase="${AROH_DEPLOY_PHASE:-all}"'
    assert line("deploy.sh", "/db_init.sh").endswith('/db_init.sh" "$phase"')
    assert line("db_init.sh", "AROH_DEPLOY_PHASE").startswith('AROH_DEPLOY_PHASE="${1:-}" ')


#: A database that is a stub. ``STOP_IS``, ``TRIGGERS_ON`` and ``NEW``
#: decide what it answers.
STUB = """
set -euo pipefail
say() { :; }; note() { echo "$*"; }
fail() { echo "!! $*" >&2; exit 1; }
qv() {
  case "$*" in
    *"IS NOT NULL"*) echo t ;;
    *aroh_change_record_stop*tgenabled*) echo "$STOP_IS" ;;
    *"ALTER TABLE"*) ;;
    *"<> 'D'"*) echo "$TRIGGERS_ON" ;;
    *"= 'D'"*) echo 45 ;;
    *) echo 0 ;;
  esac
}
q() {
  local sql; sql="$(cat)"
  case "$sql" in
    *aroh-change-record-new-entry*)
      case "$NEW" in none) ;; new) echo "ERROR: aroh-change-record-new-entry" >&2; return 1 ;;
        *) echo "ERROR: permission denied" >&2; return 1 ;; esac ;;
    *) echo "A-TRY" >&2; echo "ERROR: permission denied" >&2; return 1 ;;
  esac
}
. "$GCP/change_record.sh"
CHANGE_RECORD=off CHANGE_RECORD_TABLE=x CHANGE_RECORD_LAST=0
change_record_after
echo WENT-ON
"""


def _after(stop: str, new: str, phase: str | None,
           triggers_on: str = "0") -> subprocess.CompletedProcess:
    env = {"PATH": "/usr/bin:/bin", "GCP": str(GCP), "STOP_IS": stop, "NEW": new,
           "CHANGE_RECORD_RETRY_S": "0", "TRIGGERS_ON": triggers_on}
    if phase is not None:
        env["AROH_DEPLOY_PHASE"] = phase
    return subprocess.run(["bash", "-c", STUB], env=env, capture_output=True, text=True,
                          timeout=30, check=False)


@pytest.mark.parametrize(("new", "phase", "goes_on"), [
    ("none", "build", True), ("none", "all", True),
    ("new", "build", False), ("new", "all", True),
    ("no answer", "build", False), ("no answer", "all", True),
    ("new", None, False), ("new", "", False), ("new", "after", False),
])
def test_an_entry_stops_a_release_and_not_a_restart(
    new: str, phase: str | None, goes_on: bool,
) -> None:
    got = _after("1", new, phase)
    assert (got.returncode == 0) is ("WENT-ON" in got.stdout) is goes_on, got.stderr
    assert ("state=alarm" in got.stderr) is (new != "none" and phase == "all")


@pytest.mark.parametrize("phase", ["build", "all"])
def test_a_state_that_is_not_proven_stops_both_after_two_tries(phase: str) -> None:
    got = _after("0", "none", phase)
    assert got.returncode == 1 and "WENT-ON" not in got.stdout
    assert got.stderr.count("A-TRY") == 2 and "it is not off, after two tries" in got.stderr


@pytest.mark.parametrize("phase", ["build", "all"])
def test_one_trigger_that_is_on_stops_both(phase: str) -> None:
    got = _after("1", "none", phase, triggers_on="1")
    assert got.returncode == 1 and "WENT-ON" not in got.stdout
    assert "it is not off, after two tries" in got.stderr


def test_the_script_removes_no_row_and_metorite_does_not_use_it() -> None:
    code = "\n".join(x for x in (GCP / "change_record.sh").read_text(encoding="utf-8").splitlines()
                     if not x.lstrip().startswith("#"))
    assert not re.search(r"\b(TRUNCATE|DELETE\s+FROM|DROP\s+TABLE|UPDATE\s+\S+\s+SET)\b", code, re.I)
    for folder in ("deploy/hostinger", "scripts", "infra", ".github"):
        for f in (ROOT / folder).rglob("*"):
            if f.suffix in {".sh", ".yml", ".sql", ".py"} and f.is_file():
                text = f.read_text(encoding="utf-8", errors="replace")
                assert "change_record.sh" not in text and "aroh_change_record_stop" not in text, f
