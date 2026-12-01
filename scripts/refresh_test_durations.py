"""CIV-33b: refresh `.test_durations` from the newest green FULL run of a merged PR.

Only a FULL pr-check run uploads the `test-durations` artifact (deploy.yml's
push batch uploads none). The script reads GitHub through `gh` and writes
nothing there, except with ``--pr``, which opens a pull request when the file
changed. It never pushes to main. A box timer runs it nightly. The unit files
are in scripts/home_server/systemd/.

CIV-4e-1 (task 4495): a new scanner has no timing at its own pull request.
So the refresh finds each scanner file that crosses the budget in this
refresh. It adds the file to ``OVER_BUDGET`` in the same PR and names it in the
PR body. It also drops each listed file under ``LEAVE_BELOW_S``. The PR then
edits ``tests/unit/test_scanner_budget.py``, and the fence audits every file.
``scripts/scanner_budget.py`` holds the rules.

CIV-4e-1c (task 4671): the refresh reads only a run whose tested code is on
main. That is a green FULL pr-check run of a merged PR, at the head that the PR
merged with. A run of an open PR, or of an older head, tests code that main may
never get. With no such run among the live artifacts, the refresh writes
nothing, opens no PR and exits with the reason. The push batch of main is not a
source: it skips the R8 suites, so its timings cut pr-check's shards wrong.
The refresh also moves ``DURATIONS_BASIS`` by the slowdown of the run
(``scanner_budget.run_slowdown``), so contention under xdist flags no scanner.

Fence: tests/unit/test_refresh_test_durations.py.
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import scanner_budget  # noqa: E402

DURATIONS = ROOT / ".test_durations"
ARTIFACT = "test-durations"
#: The live artifacts that the refresh reads. They last 14 days.
ARTIFACT_PAGE = 100


def merge(
    old: dict[str, float], new: dict[str, float], exists=lambda path: True
) -> dict[str, float]:
    """The new timings win. A file in ``new`` replaces all its old entries.
    A file that no longer ``exists`` drops out. The result is sorted."""
    fresh_files = {k.split("::", 1)[0] for k in new}
    out = {
        k: v
        for k, v in old.items()
        if k.split("::", 1)[0] not in fresh_files and exists(k.split("::", 1)[0])
    }
    out.update({k: v for k, v in new.items() if exists(k.split("::", 1)[0])})
    return dict(sorted(out.items()))


def render(data: dict[str, float]) -> str:
    """The stable file text: one entry a line, sorted, a final newline."""
    return json.dumps(dict(sorted(data.items())), indent=0) + "\n"


def totals_line(old: dict[str, float], new: dict[str, float]) -> str:
    """CIV-4e-1 (task 4495). The recorded total of the file, the measured total
    of the run, and their ratio. A ratio far from 1 shows a stale file."""
    recorded, measured = sum(old.values()), sum(new.values())
    ratio = f"{measured / recorded:.2f}" if recorded > 0 else "n/a"
    return (
        f"recorded total {recorded / 60:.1f} min, measured total {measured / 60:.1f} min, "
        f"measured / recorded = {ratio}"
    )


def update_budget_list(
    text: str,
    old: dict[str, float],
    new: dict[str, float],
    scanners: set[str],
    stamp: str,
    run: dict[str, float] | None = None,
) -> tuple[str, str]:
    """The new text of the budget test file, and the block for the PR body.

    ``new`` is the merged file. ``run`` is the timings of the run alone. The
    slowdown reads ``run``, because a merged entry that did not run keeps its
    old cost and would pull the ratio to 1."""
    slowdown = scanner_budget.run_slowdown(old, new if run is None else run)
    out, added, dropped, new_basis = scanner_budget.refresh_list(
        text, old, new, scanners, stamp, slowdown
    )
    block = scanner_budget.body_block(
        added, dropped, slowdown, scanner_budget.basis(text), new_basis
    )
    return out, block


def merged_pr(pulls: list[dict], head_sha: str) -> int | None:
    """CIV-4e-1c. The number of the merged PR whose final head is ``head_sha``.

    ``pulls`` is the answer of ``GET /repos/{o}/{r}/commits/{sha}/pulls``. A PR
    that is open, closed with no merge, or merged at another head gives None."""
    for pr in pulls:
        if pr.get("merged_at") and (pr.get("head") or {}).get("sha") == head_sha:
            return int(pr["number"])
    return None


def pick_artifact(artifacts: list[dict], conclusion_of, merged_pr_of) -> dict | None:
    """The newest live artifact of a green run whose tested code is on main.

    ``merged_pr_of(head_sha)`` gives the merged PR of the run head, or None.
    The result is a copy of the artifact with the key ``merged_pr``."""
    live = [a for a in artifacts if not a.get("expired")]
    for art in sorted(live, key=lambda a: a["created_at"], reverse=True):
        run = art.get("workflow_run") or {}
        run_id, head = run.get("id"), run.get("head_sha")
        if not (run_id and head) or conclusion_of(run_id) != "success":
            continue
        pr = merged_pr_of(head)
        if pr is not None:
            return {**art, "merged_pr": pr}
    return None


def _gh(*args: str, binary: bool = False):
    res = subprocess.run(["gh", *args], capture_output=True, check=True, cwd=ROOT)
    return res.stdout if binary else res.stdout.decode("utf-8")


def _conclusion(run_id: int) -> str:
    return _gh("api", f"repos/{{owner}}/{{repo}}/actions/runs/{run_id}", "--jq", ".conclusion").strip()


def _merged_pr_of(head_sha: str) -> int | None:
    try:
        raw = _gh("api", f"repos/{{owner}}/{{repo}}/commits/{head_sha}/pulls")
    except subprocess.CalledProcessError:
        return None
    return merged_pr(json.loads(raw), head_sha)


def fetch_newest() -> tuple[dict, dict[str, float]]:
    raw = _gh(
        "api", f"repos/{{owner}}/{{repo}}/actions/artifacts?name={ARTIFACT}&per_page={ARTIFACT_PAGE}"
    )
    art = pick_artifact(json.loads(raw)["artifacts"], _conclusion, _merged_pr_of)
    if art is None:
        raise SystemExit(
            f"no refresh: none of the newest {ARTIFACT_PAGE} live {ARTIFACT} artifacts is of a green "
            "FULL run of a merged PR at its final head. A run of an open PR tests code that "
            "main may never get, so the refresh reads none. No file changed, and no PR opened."
        )
    blob = _gh("api", f"repos/{{owner}}/{{repo}}/actions/artifacts/{art['id']}/zip", binary=True)
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        data = json.loads(z.read("test_durations.json").decode("utf-8"))
    return art, {str(k): float(v) for k, v in data.items()}


def _open_pr(stamp: str, note: str) -> None:
    branch = f"durations-refresh-{stamp}"

    def git(*a: str) -> None:
        subprocess.run(["git", *a], check=True, cwd=ROOT)

    git("switch", "-c", branch, "origin/main")
    git("add", ".test_durations", scanner_budget.TEST_FILE)
    git("commit", "-m", f"CIV-33b: refresh .test_durations ({stamp})")
    git("push", "-u", "origin", branch)
    _gh(
        "pr", "create", "--base", "main", "--head", branch,
        "--title", f"CIV-33b: refresh .test_durations ({stamp})", "--body", note,
    )


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--pr", action="store_true", help="open a PR when the file changed")
    args = p.parse_args(argv)
    old = json.loads(DURATIONS.read_text(encoding="utf-8")) if DURATIONS.exists() else {}
    art, new = fetch_newest()
    merged = merge(old, new, lambda f: (ROOT / f).is_file())
    added, removed = len(merged.keys() - old.keys()), len(old.keys() - merged.keys())
    note = (
        f"run {art['workflow_run']['id']} of merged PR #{art['merged_pr']} ({art['created_at']}): "
        f"{added} entries added, {removed} removed, {len(merged)} in all. "
        f"{totals_line(old, new)}"
    )
    text = render(merged)
    if DURATIONS.exists() and DURATIONS.read_text(encoding="utf-8") == text:
        print(f"unchanged. {note}")
        return 0
    DURATIONS.write_text(text, encoding="utf-8")
    stamp = dt.date.today().isoformat()
    budget_file = ROOT / scanner_budget.TEST_FILE
    budget_text = budget_file.read_text(encoding="utf-8")
    new_budget_text, block = update_budget_list(
        budget_text, old, merged, scanner_budget.scanner_files(ROOT), stamp, run=new
    )
    if new_budget_text != budget_text:
        budget_file.write_text(new_budget_text, encoding="utf-8")
    note = f"{note}\n\n{block}"
    print(note)
    if args.pr:
        _open_pr(stamp, note)
    return 0


if __name__ == "__main__":
    sys.exit(main())
