"""Fences of a Foreman release (metorite_forge.md §22.5, task 7340).

The program and its app are one release, so they have one version. The keys that sign an update are public, there are
at most two, and no private key is near them. `affected_tests.py` finds this file by the full paths that it names:
`apps/connectors/foreman_app/Cargo.toml` and `apps/connectors/foreman_app/Cargo.lock`.

APP-5a (task 7455) adds the release tool `scripts/foreman_release.mjs`, the start `scripts/foreman_start_check.mjs` and the
workflow `.github/workflows/foreman-build.yml`. None of them holds a key. The mutations that turn this file red (R7):

1. A tag in the place of a commit SHA: `test_each_action_of_the_build_has_a_full_commit`.
2. `pull_request_target`, a write right, a secret, an environment or a release: `test_the_build_holds_no_key_and_no_right`.
3. A variable, an argument or a key file in the tool, or a program that signs: `test_the_release_tool_reads_no_key`.
4. No `cargo test --locked`, or a start of another file: `test_the_build_tests_and_starts_what_it_built`.
"""

from __future__ import annotations

import json
import re
import subprocess
import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "apps" / "connectors" / "foreman"
APP = ROOT / "apps" / "connectors" / "foreman_app"
UPDATE = ENGINE / "src" / "selfupdate"
TOOL = ROOT / "scripts" / "foreman_release.mjs"
START = ROOT / "scripts" / "foreman_start_check.mjs"
BUILD = ROOT / ".github" / "workflows" / "foreman-build.yml"


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_the_program_and_the_app_have_one_version() -> None:
    home = json.loads(_text(ENGINE / "package.json"))["version"]
    assert re.fullmatch(r"(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})", home), "an update reads three numbers"
    package = tomllib.loads(_text(APP / "Cargo.toml"))["package"]
    assert package["version"] == home
    locked = [p for p in tomllib.loads(_text(APP / "Cargo.lock"))["package"] if p["name"] == package["name"]]
    assert [p["version"] for p in locked] == [home]
    # Tauri takes the version of Cargo.toml when its own file names none.
    assert "version" not in json.loads(_text(APP / "tauri.conf.json"))


def test_the_pinned_keys_are_public_and_at_most_two() -> None:
    text = _text(UPDATE / "keys.mjs")
    found = re.search(r"^export const UPDATE_KEYS = Object\.freeze\(\[(.*?)\]\);$", text, re.M | re.S)
    assert found, "one frozen list"
    keys = re.findall(r"'([^']*)'", found[1])
    assert len(keys) <= 2
    assert len(set(keys)) == len(keys)
    assert all(re.fullmatch(r"[0-9a-f]{64}", k) for k in keys)
    # Each long hex value of the file is in that list, so no other value of a key is there.
    assert re.findall(r"[0-9a-fA-F]{64,}", text) == keys


def test_no_private_key_is_in_the_program() -> None:
    built = {"target", "node_modules", "gen"}
    files = [p for d in (ENGINE, APP) for p in d.rglob("*") if p.is_file() and not built & set(p.relative_to(d).parts)]
    assert len(files) > 40, "the scan finds the files"
    files += [TOOL, START, BUILD]
    for path in files:
        text = path.read_text(encoding="utf-8", errors="ignore")
        assert not re.search(r"BEGIN (?:[A-Z]+ )?PRIVATE KEY|302e020100300506032b6570|MC4CAQAwBQYDK2VwBCIE", text), path


def test_the_keys_of_foreman_sign_no_other_product() -> None:
    other = _text(ROOT / "apps/connectors/tally_bridge/tally_bridge/update/pinned.py")
    ours = set(re.findall(r"[0-9a-f]{64}", _text(UPDATE / "keys.mjs")))
    assert not ours & set(re.findall(r"[0-9a-f]{64}", other))


def _build() -> dict:
    return yaml.safe_load(_text(BUILD))


def _code(path: Path) -> str:
    """The workflow with no comment, because a comment names what the file must not hold."""
    return "\n".join(re.sub(r"(^|\s)#.*$", "", line) for line in _text(path).splitlines())


def test_each_action_of_the_build_has_a_full_commit() -> None:
    uses = [line.strip() for line in _text(BUILD).splitlines() if re.search(r"\buses\s*:", line)]
    steps = [s["uses"] for job in _build()["jobs"].values() for s in job["steps"] if "uses" in s]
    assert len(uses) == len(steps) >= 4
    for line in uses:
        # A tag can move to other code. The comment names the version for a person.
        assert re.fullmatch(r"- uses: [\w.-]+/[\w./-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+", line), line
    assert all("uses" not in job for job in _build()["jobs"].values()), "no job of another file"


def test_the_build_holds_no_key_and_no_right() -> None:
    flow = _build()
    on = flow[True]  # YAML reads the word `on` as true
    assert set(on) == {"pull_request", "push"}
    assert on["push"]["branches"] == ["main"]
    assert on["push"]["paths"] == on["pull_request"]["paths"]
    for path in ("apps/connectors/foreman/**", "apps/connectors/foreman_app/**", "scripts/foreman_release.mjs",
                 "scripts/foreman_start_check.mjs", ".github/workflows/foreman-build.yml",
                 "workbench/control_plane/src/lib/foremanInstallBuild.mjs"):
        assert path in on["push"]["paths"]
    assert flow["permissions"] == {"contents": "read"}
    for name, job in flow["jobs"].items():
        assert not {"permissions", "environment", "secrets", "container", "services"} & set(job), name
        for step in job["steps"]:
            assert "continue-on-error" not in step, step
            if "checkout" in step.get("uses", ""):
                assert step["with"] == {"persist-credentials": False}, "no token stays in the checkout"
    assert not re.search(r"secrets|github\.token|GITHUB_TOKEN|\bgh\b|pull_request_target|workflow_run|upload-artifact|softprops", _code(BUILD))


def test_the_build_tests_and_starts_what_it_built() -> None:
    jobs = _build()["jobs"]
    assert {n: j["runs-on"] for n, j in jobs.items()} == {"linux": "ubuntu-24.04", "windows": "windows-2025"}
    runs = {n: [s["run"] for s in j["steps"] if "run" in s] for n, j in jobs.items()}
    start, tool = "node scripts/foreman_start_check.mjs", "node --test apps/connectors/foreman/test/release.test.mjs"
    assert runs["linux"] == [tool, start]
    # Cargo names the app after its package, and the update names it `foreman-app.exe`. The tool handles that.
    app = tomllib.loads(_text(APP / "Cargo.toml"))["package"]["name"]
    want = [tool, "cargo test --locked", "cargo build --release --locked", f"{start} apps/connectors/foreman_app/target/release/{app}.exe"]
    assert [r for r in runs["windows"] if r in want] == want
    text = _text(START)
    assert "if (process.env.GITHUB_ACTIONS !== 'true') throw" in text, "no PC of a person may start it"
    assert "['--tray']" in text and "windowsHide: true" in text
    tool_text = _text(TOOL)
    assert "export const APP_FILE = 'foreman-app.exe';" in tool_text
    assert "const APP_FILE = 'foreman-app.exe';" in _text(UPDATE / "get.mjs")


def test_the_release_tool_reads_no_key() -> None:
    text = _text(TOOL)
    for word in ("process.env", "process.argv", "process.stdin", "createPrivateKey", "generateKeyPair", "fetch(", "UPDATE_KEYS"):
        assert word not in text, word
    assert not re.search(r"readFile|createReadStream|openSync\([^)]*'r", text), "it reads the program through git only"
    # Until APP-5b and APP-5c, only tests sign and place a release.
    found = subprocess.run(["git", "grep", "-lE", "signRelease|placeRelease"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    assert {f for f in found if not f.endswith(".md")} <= {
        "scripts/foreman_release.mjs", "apps/connectors/foreman/test/release.test.mjs",
        "apps/connectors/foreman/test/fixtures/release-folder.mjs", "tests/unit/test_foreman_release.py"}
