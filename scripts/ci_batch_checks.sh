#!/usr/bin/env bash
# The checks over the 8 shard reports of the unit batch (task 6915).
#
#   ci_batch_checks.sh reports  <junit dir>   each shard left its report
#   ci_batch_checks.sh r8-skips <junit dir>   each R8 skip is in the R8 list
#   ci_batch_checks.sh files    <junit dir>   each test file ran in one shard
#
# Two jobs run them, each check as a step of its own:
#   - `aggregate` of .github/workflows/unit-batch.yml, on a push batch.
#   - `release-gate` of .github/workflows/deploy.yml, on a release and on a
#     dispatch. One job there does these checks, the R8 guard and the window.
#
# ⚠️ Run it from the root of the TESTED tree. It calls the scripts of that tree
# (affected_tests.py, ci_unit_guard.py, fences.py). On a release, this file
# comes from the commit of the workflow (`github.workflow_sha`), because an
# older release tree does not hold it. So a check here that needs a new
# subcommand must first ask if the tree knows it, as `files` does.
#
# Fence: tests/unit/test_deploy_pipeline.py, tests/unit/test_release_gate.py.
set -euo pipefail

if [ "$#" -ne 2 ]; then
  echo "usage: ci_batch_checks.sh reports|r8-skips|files <junit dir>" >&2
  exit 2
fi
junit="$2"

case "$1" in
  # A shard that wrote no report would leave its tests out of the two checks
  # below. So each of the 8 reports must be there.
  reports)
    for n in 1 2 3 4 5 6 7 8; do
      if [ ! -s "${junit}/shard-${n}.xml" ]; then
        echo "::error title=Shard report missing::${junit}/shard-${n}.xml is not there. The R8 check cannot read shard ${n}."
        exit 1
      fi
    done
    ;;

  # CIV-4c. The shards have no database, so each R8 suite skips there. The R8
  # shards run only the `affected_tests.py --r8` list. A file that skips for
  # an R8 reason and is not in the list runs nowhere, so this check fails. An
  # empty list or a report with no test fails it too.
  r8-skips)
    python3 scripts/affected_tests.py --r8 > r8_files.txt
    if ! grep -q . r8_files.txt; then
      echo "::error title=R8 list empty::affected_tests.py --r8 found no file. The check stops."
      exit 1
    fi
    python3 scripts/ci_unit_guard.py r8-covered --junit "$junit" --list r8_files.txt
    ;;

  # CIV-4g, task 6477. Each shard picks its own files. When that cut breaks, a
  # shard is green and a file runs nowhere. So this check compares the 8
  # reports with the files of the tested commit. For a file with no test case,
  # it asks pytest whether the file holds a test. That needs the deps. An
  # older tested commit has no such check, and it passes.
  files)
    paths="${PYTEST_PATHS:-tests/unit/}"
    if [ "$paths" != "tests/unit/" ]; then
      echo "::notice::the batch ran $paths and not the suite, so no file check"
      exit 0
    fi
    if ! grep -q -e '"batch-complete"' scripts/ci_unit_guard.py; then
      echo "::notice::the tested commit has no file check (CIV-4g)"
      exit 0
    fi
    IGNORED="$(python3 scripts/fences.py pytest-ignore)"
    uv python install 3.12
    uv sync
    uv run python scripts/ci_unit_guard.py batch-complete --junit "$junit" "--ignored=$IGNORED"
    ;;

  *)
    echo "ci_batch_checks.sh: no check named '$1'" >&2
    exit 2
    ;;
esac
