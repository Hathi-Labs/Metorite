"""A deploy must not delete the build it is still serving from.

🔴 **The defect this pins cost a full outage and nothing alarmed.** Measured
2026-09-01: `app.metorite.com` answered **HTTP 500 on every route**, including
`/`, while `acb-workbench` restart-looped every five seconds with::

    Error: Could not find a production build in the '.next' directory

The build had not failed. `vps_apply.sh` ran ``rm -rf .next`` and *then* built,
so the directory the live server reads from was deleted to make room for its
replacement — and the server served 500s for the whole build. Two Next.js
builds run per deploy, so the window is minutes rather than seconds. A build
that genuinely FAILED left the app that way until somebody noticed.

Three properties keep it fixed, and each is one line that a future tidy-up
would happily remove:

* **the build writes to a staging directory**, never over `.next`
* **the swap is a rename**, so it is atomic — a copy can be read half-done
* **`vps-health.yml` treats 5xx as an outage**, because it did not: the probe
  logged that morning's total outage as ``OK (HTTP 500)`` under the rule "any
  HTTP response means the stack is serving"

⚠️ **The last two are coupled and must not be separated.** Alarming on 5xx is
only correct while the deploy no longer serves 500s routinely. Ship the health
change without the swap and every release pages; ship the swap without the
health change and the next outage is invisible again.

⚠️ Idiom inherited from `test_deploy_venv_ownership` and
`test_operator_console_deploy_wiring`: **every assertion reads NON-COMMENT
lines.** The block under test carries a long comment naming every string here,
and a guard satisfied by prose certifies the documentation rather than the
wiring.
"""

from __future__ import annotations

import pathlib

_ROOT = pathlib.Path(__file__).resolve().parents[2]
_APPLY = _ROOT / "scripts/vps_apply.sh"
_HEALTH = _ROOT / ".github/workflows/vps-health.yml"
_CONFIGS = (
    _ROOT / "workbench/control_plane/next.config.ts",
    _ROOT / "workbench/operator_console/next.config.mjs",
)


def _executable_lines(path: pathlib.Path) -> list[str]:
    return [
        ln
        for ln in path.read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    ]


def _executable_js(path: pathlib.Path) -> str:
    """The same rule for the TS/JS configs, whose comments open with ``//``.

    ⚠️ Not cosmetic. `control_plane/next.config.ts` NAMES ``NEXT_DIST_DIR`` in
    its comment, so a whole-file search would pass on a config that had lost
    the setting and kept the paragraph explaining it.
    """
    return "\n".join(
        ln
        for ln in path.read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.strip().startswith("//")
    )


class TestTheApplyNeverDeletesTheLiveBuild:
    def test_nothing_removes_dot_next_itself(self) -> None:
        """``rm -rf .next`` is the defect, verbatim.

        Removing the STAGING directory is required and safe — it is not being
        served. Removing `.next` is the outage.
        """
        offenders = [
            ln
            for ln in _executable_lines(_APPLY)
            if "rm -rf" in ln
            and any(
                target == ".next"
                for target in ln.replace("rm -rf", "").split()
            )
        ]
        assert offenders == [], (
            "vps_apply.sh deletes the build the running server is serving "
            f"from: {offenders}"
        )

    def test_the_build_targets_a_staging_directory(self) -> None:
        lines = _executable_lines(_APPLY)
        assert any("NEXT_DIST_DIR" in ln and ".next.staging" in ln for ln in lines)

    def test_the_swap_is_a_rename_not_a_copy(self) -> None:
        # A copy is not atomic. A server that reloads mid-copy reads a
        # half-written build, which is the same 500 wearing a different hat.
        lines = _executable_lines(_APPLY)
        assert any(ln.strip() == "mv .next.staging .next" for ln in lines)
        assert not any(
            "cp " in ln and ".next.staging" in ln for ln in lines
        ), "the swap must be a rename — a copy can be read half-done"

    def test_the_swap_is_gated_on_a_real_build_artifact(self) -> None:
        """Exit code 0 is not the same claim as "there is a build here".

        BUILD_ID is the file `next start` looks for and fails on, so it is the
        artifact worth checking. This repo has shipped three separate defects
        where a green command produced nothing.
        """
        lines = _executable_lines(_APPLY)
        assert any(".next.staging/BUILD_ID" in ln for ln in lines)

    def test_both_next_apps_are_built_through_the_one_helper(self) -> None:
        # A second inlined build is a second copy of this bug. The workbench
        # and the operator console must both call it.
        lines = _executable_lines(_APPLY)
        calls = [ln for ln in lines if "build_next_staged" in ln and "(" not in ln]
        assert len(calls) >= 2, (
            "both Next.js apps must build through build_next_staged; "
            f"found {calls}"
        )


class TestBothNextConfigsHonourTheStagingDirectory:
    def test_dist_dir_reads_the_environment(self) -> None:
        """Without this the staging build silently writes to `.next` anyway.

        That failure is invisible: the deploy still passes, the swap still
        renames, and the outage comes back with the fence green.
        """
        for config in _CONFIGS:
            body = _executable_js(config)
            assert "NEXT_DIST_DIR" in body, (
                f"{config.name} ignores NEXT_DIST_DIR"
            )
            assert "distDir" in body, f"{config.name} sets no distDir"


class TestTheHealthProbeCallsA5xxAnOutage:
    def test_a_5xx_is_not_reported_as_alive(self) -> None:
        """The probe recorded a total outage as ``OK (HTTP 500)``.

        The old rule was "any HTTP response means the stack is serving". A
        Next.js server with no build directory serves 500s perfectly.

        ⚠️ **This reads the ALARMING branch, not the file.** The first version
        of this test asserted ``"5[0-9][0-9]" in body`` and a mutation that
        narrowed the outage arm to a single code (``599)``) passed it — the
        pattern was still present up in the retry loop. A guard that matches
        somewhere else in the file is not a guard.
        """
        lines = _executable_lines(_HEALTH)
        report = next(
            i for i, ln in enumerate(lines) if "SERVING ERRORS" in ln
        )
        # Walk back to the case label that selects this branch.
        label = next(
            lines[i].strip()
            for i in range(report, -1, -1)
            if lines[i].strip().endswith(")")
            and not lines[i].strip().startswith("echo")
        )
        assert label == "5[0-9][0-9])", (
            "the outage branch must match the whole 5xx range, not "
            f"{label!r} — a narrowed arm lets most broken states report OK"
        )
        assert any("HEALTHY=0" in ln for ln in lines[report - 2 : report + 1])

    def test_a_4xx_still_counts_as_alive(self) -> None:
        # A redirect to sign-in and a 401 both prove the stack compiled. If
        # this ever fails, the probe has started paging on a healthy box.
        lines = _executable_lines(_HEALTH)
        assert not any("4[0-9][0-9]" in ln for ln in lines)


_PULL = _ROOT / "scripts/vps_pull.sh"
_TSCONFIG = _ROOT / "workbench/control_plane/tsconfig.json"


class TestAStaleGeneratedTypeCannotDeadlockTheBuild:
    """🔴 Eleven hours of production outage, from one renamed directory.

    `tsconfig.json` includes the generated route types of BOTH dist dirs,
    because either can be live. So a staged build isolates its output and
    still type-checks the PREVIOUS build's `validator.ts`. That file names
    every route by path, so renaming a route directory makes it reference a
    module that is gone:

        Cannot find module '../../src/app/api/people/[...path]/route.js'

    Nothing recovers on its own. The build cannot pass until `.next` is
    replaced, and the swap only replaces `.next` after a build passes.

    Measured 2026-09-20 on production. PR #306 renamed that route, and every
    five-minute apply for the next eleven hours died here — each one having
    already restarted the live gateway.
    """

    def test_the_staged_build_clears_the_previous_generated_types(self) -> None:
        lines = _executable_lines(_APPLY)
        start = next(
            i for i, ln in enumerate(lines) if "build_next_staged()" in ln
        )
        # Only the body, and only up to the build command — clearing them
        # AFTER the build would be pointless.
        build = next(
            i for i in range(start, len(lines)) if "npm run build" in lines[i]
        )
        body = lines[start:build]
        removers = ("rm ", "drop_dir ")
        assert any(
            ".next/types" in ln and ln.strip().startswith(removers) for ln in body
        ), (
            "build_next_staged must remove the previous build's .next/types "
            "BEFORE it builds. Without it a renamed route directory wedges "
            "every future deploy, and each retry restarts the gateway first."
        )

    def test_tsconfig_still_scopes_both_dist_dirs(self) -> None:
        """The tripwire for the test above.

        If somebody removes `.next/types` from `include`, the deadlock is
        gone by another route and the `rm` stops being load-bearing — but so
        does this whole class, and it would keep passing while guarding
        nothing. Fail here instead, so the reason gets re-read.
        """
        text = _TSCONFIG.read_text(encoding="utf-8")
        assert ".next/types/**/*.ts" in text
        assert ".next.staging/types/**/*.ts" in text

    def test_the_gateway_still_restarts_before_the_workbench_builds(self) -> None:
        """⚠️ This pins the ORDER that made the fault user-visible.

        The gateway restart runs long before the workbench build, so a build
        that always fails still bounces production on every tick. Reordering
        is not obviously right — the API is meant to be new before the UI
        that calls it — so this is NOT a demand to change it. It records the
        ordering the circuit breaker in `vps_pull.sh` exists to compensate
        for. Change the order and the breaker's rationale needs re-reading.
        """
        lines = _executable_lines(_APPLY)
        restart = next(
            i for i, ln in enumerate(lines)
            if "systemctl restart acb-gateway" in ln
        )
        build = next(i for i, ln in enumerate(lines) if "npm run build" in ln)
        assert restart < build


class TestARetryThatCannotSucceedStopsRetrying:
    """One failed apply is a deploy that did not land. 130 is an outage.

    The retry in `vps_pull.sh` gates on the last SUCCESSFUL sha, which is
    right — a half-finished apply must be tried again. What it missed is an
    apply that fails the same way every time. Because the apply restarts the
    gateway before it builds, an unwinnable retry is not a no-op: it is a
    gateway restart every five minutes, forever.
    """

    def test_there_is_a_failure_counter_and_a_ceiling(self) -> None:
        lines = _executable_lines(_PULL)
        text = "\n".join(lines)
        assert "last-fail-count" in text, "nothing counts repeated failures"
        assert "MAX_FAILS" in text, "nothing caps them"

    def test_the_breaker_refuses_BEFORE_running_the_apply(self) -> None:
        """A breaker that trips after the apply has already run is decoration.

        The whole cost of the loop was paid inside `vps_apply.sh` — the
        gateway restart. Exiting after it has run saves nothing.
        """
        lines = _executable_lines(_PULL)
        trip = next(
            i for i, ln in enumerate(lines) if "MAX_FAILS" in ln and "-ge" in ln
        )
        apply_at = next(
            i for i, ln in enumerate(lines) if 'bash "$TMP_APPLY"' in ln
        )
        assert trip < apply_at, (
            "the failure ceiling is checked after the apply already ran — "
            "the restart it is meant to prevent has already happened"
        )

    def test_the_count_is_keyed_to_the_target_sha(self) -> None:
        """A new commit must get its own attempts, with nothing cleared by
        hand. A global counter would latch the box out after three unrelated
        failures and need an operator to reset it."""
        lines = _executable_lines(_PULL)
        text = "\n".join(lines)
        assert 'last-fail-sha' in text
        assert '"$FAIL_SHA" = "$TARGET"' in text

    def test_a_success_clears_the_breaker(self) -> None:
        """Otherwise a box that recovers stays latched out by its history."""
        lines = _executable_lines(_PULL)
        # ⚠️ The WRITE of the success marker, not the read of it. Anchoring on
        # `">" in ln` matched `$(cat ... 2>/dev/null)` first, three hundred
        # lines earlier, and the assertion then read a window with no writes
        # in it at all.
        ok = next(
            i for i, ln in enumerate(lines)
            if 'echo "$TARGET" >' in ln and "last-pull-sha" in ln
        )
        window = "\n".join(lines[ok : ok + 4])
        assert "rm -f" in window and "last-fail" in window

    def test_giving_up_still_exits_NON_zero(self) -> None:
        """A box that has stopped trying must not look healthy.

        `systemctl --failed` is the only thing watching. Exiting 0 here would
        turn a stuck box into a silent one, which is the exact failure WS-25
        was built to end.
        """
        lines = _executable_lines(_PULL)
        trip = next(
            i for i, ln in enumerate(lines) if "MAX_FAILS" in ln and "-ge" in ln
        )
        window = "\n".join(lines[trip : trip + 8])
        assert "exit 0" not in window
        assert "exit 11" in window


class TestHousekeepingCannotAbortTheDeploy:
    """🔴 Two production deploys reported SUCCESS and shipped no UI, in one hour.

    Measured 2026-09-20. `.next` on the box carries root-owned files (H-89),
    the apply runs as the deploy user, and so ``rm -rf .next.previous`` exits
    "Permission denied". Under ``set -e`` that ended the script.

    The post-swap call is the one that hurts. By then `.next` has ALREADY been
    replaced, so the box holds a build its running server never loaded, and
    the ``systemctl restart acb-workbench`` eleven lines below never runs. The
    gateway answers its own ``/version`` with the new SHA, the workbench
    answers 307, and `verify()` blesses the release. The owner opens the app
    and sees the previous build.

    The rule: **deleting the last build's leftovers is never worth a failed
    release.** Every removal in the build path goes through ``drop_dir``,
    which tries as the deploy user, then with sudo, then gives up and says so.

    ⚠️ This does NOT weaken `TestTheApplyNeverDeletesTheLiveBuild`. A removal
    that must not fail is a different claim from a removal that must not
    happen, and `.next` itself is still never a target.
    """

    def test_every_removal_in_the_build_path_goes_through_the_helper(self) -> None:
        lines = _executable_lines(_APPLY)
        start = next(i for i, ln in enumerate(lines) if "build_next_staged()" in ln)
        end = next(
            i for i in range(start + 1, len(lines))
            if lines[i].strip() == "}"
        )
        raw = [ln for ln in lines[start:end] if ln.strip().startswith("rm ")]
        assert raw == [], (
            "a bare `rm` inside build_next_staged can abort the deploy after "
            f"the swap and before the restart — use drop_dir: {raw}"
        )

    def test_the_helper_never_returns_non_zero(self) -> None:
        lines = _executable_lines(_APPLY)
        start = next(i for i, ln in enumerate(lines) if ln.strip().startswith("drop_dir()"))
        end = next(i for i in range(start + 1, len(lines)) if lines[i].strip() == "}")
        body = lines[start:end]
        assert any(ln.strip() == "return 0" for ln in body), (
            "drop_dir exists so that a failed cleanup cannot end the apply; "
            "it must end in `return 0`"
        )
        assert any("sudo rm -rf" in ln for ln in body), (
            "the files it must remove are root-owned (H-89) — try sudo before "
            "giving up"
        )

    def test_the_restart_still_follows_the_swap(self) -> None:
        """The property the cleanup was destroying.

        A new `.next` that the running server never loaded is worse than no
        deploy: the served chunks are gone, replaced by a build nothing has
        read. The restart is what makes the swap real.
        """
        lines = _executable_lines(_APPLY)
        swap = next(i for i, ln in enumerate(lines) if ln.strip() == "mv .next.staging .next")
        restart = next(
            i for i in range(swap, len(lines))
            if "systemctl restart acb-workbench" in lines[i]
        )
        assert swap < restart

    def test_no_app_installs_its_dependencies_outside_the_helper(self) -> None:
        """A bare `npm ci` under `set -e` ends the deploy.

        It did, three times on 2026-09-20, on a root-owned `node_modules`
        (H-89). The workbench install sits ABOVE the Operator Console, Caddy,
        the watchdog, the unit sync and the health probe, so one permission
        error skipped all of them while the deploy reported success.
        """
        lines = _executable_lines(_APPLY)
        start = next(
            i for i, ln in enumerate(lines)
            if ln.strip().startswith("npm_install_here()")
        )
        end = next(i for i in range(start + 1, len(lines)) if lines[i].strip() == "}")
        outside = [
            ln for i, ln in enumerate(lines)
            if not (start <= i < end)
            and (ln.strip().startswith("npm ci") or ln.strip().startswith("npm install"))
        ]
        assert outside == [], (
            "install dependencies through npm_install_here, which cannot end "
            f"the apply: {outside}"
        )

    def test_the_install_helper_reclaims_the_tree_and_never_fails(self) -> None:
        lines = _executable_lines(_APPLY)
        start = next(
            i for i, ln in enumerate(lines)
            if ln.strip().startswith("npm_install_here()")
        )
        end = next(i for i in range(start + 1, len(lines)) if lines[i].strip() == "}")
        body = lines[start:end]
        assert any("sudo chown" in ln and "node_modules" in ln for ln in body), (
            "the tree is root-owned (H-89) — reclaim it and retry before "
            "giving up"
        )
        assert body[-1].strip() == "return 0", (
            "npm_install_here must end in `return 0`; the BUILD is the gate, "
            "not the install"
        )

    def test_both_apps_install_through_it(self) -> None:
        lines = _executable_lines(_APPLY)
        calls = [
            ln for ln in lines
            if "npm_install_here " in ln and not ln.strip().startswith("npm_install_here()")
        ]
        assert len(calls) >= 2, f"both Next apps must install through it: {calls}"


# ── H-89 / H-137 part two: the build tree must be OWNED before it is built ──
#
# 🔴 **Measured 2026-09-21 on run 35588464803** — the first deploy H-137's gate
# turned red instead of green. `.next` was `root:root` with 3803 paths under
# it, the Next build could not write its own trace file, and all three rounds
# died at `EACCES ... .next.staging/trace`. 759 more sat under the operator
# console. Before H-137 this failed silently and the run reported success.
#
# ⚠️ The sweep at the top of `vps_apply.sh` CANNOT catch it, on purpose: it
# prunes `.next` because the directory is gitignored and huge. That pruning is
# right. The gap is that nothing else owned the build tree either.

class TestTheBuildTreeIsReclaimed:
    def test_a_reclaim_helper_exists(self):
        body = _APPLY.read_text(encoding="utf-8")
        assert "reclaim_build_tree()" in body, (
            "nothing reclaims a root-owned `.next` before building into it")

    def test_every_staged_build_reclaims_FIRST(self):
        """The repair is worthless after the build has already failed. It runs
        ONCE per app, in `npm_install_here`, before the install. Each staged
        build must follow an install of the same app (PR #484 review, P3)."""
        body = _APPLY.read_text(encoding="utf-8")
        inst = body[body.index("npm_install_here() {"):]
        inst = inst[: inst.index("\n}\n")]
        assert "reclaim_build_tree" in inst, "the install does not reclaim the tree"
        assert inst.index("reclaim_build_tree") < inst.index("npm ci"), (
            "the reclaim must run BEFORE the install writes into the tree")
        fn = body[body.index("build_next_staged() {"):]
        fn = fn[: fn.index("\n}\n")]
        assert "reclaim_build_tree" not in fn, "a second scan per app costs ~3 s"
        lines = [ln.strip() for ln in body.splitlines()
                 if ln.strip() and not ln.strip().startswith("#")]
        calls = [i for i, ln in enumerate(lines) if ln.startswith("build_next_staged ")]
        assert calls, "no staged build"
        for i in calls:
            assert lines[i - 1].startswith("npm_install_here "), (
                f"`{lines[i]}` does not follow an install, so nothing reclaimed its tree")

    def test_it_covers_all_three_build_directories(self):
        body = _APPLY.read_text(encoding="utf-8")
        fn = body[body.index("reclaim_build_tree() {"):]
        fn = fn[: fn.index("\n}\n")]
        for d in (".next", ".next.staging", ".next.previous"):
            assert d in fn, f"{d} is not reclaimed"

    def test_it_only_WRITES_when_something_is_mis_owned(self):
        """⚠️ A `chown -R` on every apply turns a fast repair into a slow one.
        `.next` runs to tens of thousands of files."""
        body = _APPLY.read_text(encoding="utf-8")
        fn = body[body.index("reclaim_build_tree() {"):]
        fn = fn[: fn.index("\n}\n")]
        assert "! -user" in fn, "it must test ownership before chowning"
        assert 'n" -gt 0' in fn, "it must skip the chown when nothing is wrong"

    def test_a_failed_reclaim_NAMES_the_cause(self):
        """An EACCES after this is H-89, not a code fault, and the log must
        say so — that ambiguity is what cost a day."""
        body = _APPLY.read_text(encoding="utf-8")
        fn = body[body.index("reclaim_build_tree() {"):]
        fn = fn[: fn.index("\n}\n")]
        assert "H-89" in fn


class TestTheBuildHeapCap:
    """The V8 heap cap for `next build` must fit the app.

    On 2026-09-27 the #493 deploy died in all three rounds with
    "Ineffective mark-compacts near heap limit" at a 1024 MB cap, while the
    box had about 6 GB free. A cap below the app's real need fails every
    deploy and keeps the old build serving, so it looks like a slow deploy.
    """

    def test_the_build_heap_cap_fits_the_app(self):
        import re

        body = _APPLY.read_text(encoding="utf-8")
        m = re.search(r'NEXT_BUILD_HEAP_MB="\$\{NEXT_BUILD_HEAP_MB:-(\d+)\}"', body)
        assert m, "the heap cap default is gone from vps_apply.sh"
        cap = int(m.group(1))
        assert cap >= 4096, f"a {cap} MB build heap failed the 2026-12-02 deploy (task 4951); keep it at 4096 or more"
        # The box has 8 GB and no swap, and the servers keep running beside
        # the build. Leave them room.
        assert cap <= 5120, f"a {cap} MB build heap leaves the running servers too little memory"

    def test_the_cap_reaches_the_build(self):
        body = _APPLY.read_text(encoding="utf-8")
        assert 'NODE_OPTIONS="--max-old-space-size=$NEXT_BUILD_HEAP_MB"' in body


_DEPLOY_WF = _ROOT / ".github/workflows/deploy.yml"
_TYPECHECK = "node scripts/typecheck.mjs"


def _top_level_terms(cond: str) -> list[str]:
    """The `&&` terms of a job `if:` that sit outside every bracket."""
    body = " ".join(cond.split()).strip()
    if body.startswith("${{") and body.endswith("}}"):
        body = body[3:-2]
    terms, depth, cur, i = [], 0, "", 0
    while i < len(body):
        ch = body[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if depth == 0 and body.startswith("&&", i):
            terms.append(cur.strip())
            cur, i = "", i + 2
            continue
        cur += ch
        i += 1
    terms.append(cur.strip())
    return terms


class TestTheBoxBuildRunsOneNodeProcess:
    """Task 6303 (2026-12-13): round 1 of 2 of 5 releases died with SIGKILL.

    It died in "Running TypeScript". Next 16 runs that check in a second Node
    process with the same heap cap as the build. On the 8 GB box with no swap,
    the kernel killed it. So the box build skips the check, and the
    `workbench-types` job of deploy.yml checks the release commit instead.

    ⚠️ These tests are one claim. A skip with no CI check ships a type
    error. A CI check with no skip keeps the kill. A config that skips by
    default turns off the check of every local and CI build.
    """

    def test_the_box_build_skips_the_type_check(self) -> None:
        lines = _executable_lines(_APPLY)
        start = next(i for i, ln in enumerate(lines) if "build_next_staged()" in ln)
        build = next(i for i in range(start, len(lines)) if "npm run build" in lines[i])
        call = "\n".join(lines[build - 4 : build + 1])
        assert "run_tethered_build env" in call
        assert "NEXT_SKIP_TYPECHECK=1" in call, (
            "the box build must pass NEXT_SKIP_TYPECHECK=1, or Next starts a "
            "second Node process that the kernel kills (task 6303)"
        )

    def test_only_the_env_turns_the_check_off(self) -> None:
        body = _executable_js(_ROOT / "workbench/control_plane/next.config.ts")
        assert (
            'ignoreBuildErrors: process.env.NEXT_SKIP_TYPECHECK === "1"' in body
        ), "next.config.ts must skip the type check only when the env asks"
        assert "ignoreBuildErrors: true" not in body

    def test_the_deploy_checks_the_types_of_the_release_commit(self) -> None:
        import yaml

        wf = yaml.safe_load(_DEPLOY_WF.read_text(encoding="utf-8"))
        jobs = wf["jobs"]
        job = jobs["workbench-types"]
        assert job["needs"] == "release-commit"
        assert job.get("timeout-minutes"), "a hung npm ci must not hold the release"
        steps = job["steps"]
        assert steps[0].get("with", {}).get("ref") == (
            "${{ needs.release-commit.outputs.sha }}"
        ), "the check must read the commit that the release ships"
        check = [s for s in steps if _TYPECHECK in str(s.get("run", ""))]
        assert len(check) == 1, "the workbench-types job must run the type check once"
        step = check[0]
        assert "next typegen" in step["run"], (
            "without `next typegen` tsc skips the route types that next build checked"
        )
        assert step.get("working-directory") == "workbench/control_plane"
        assert not any(s.get("continue-on-error") for s in steps), (
            "the type check must gate"
        )
        for gated in ("publish-release", "publish-staging"):
            needs = jobs[gated]["needs"]
            assert "workbench-types" in needs, f"{gated} must wait for the type check"
            cond = jobs[gated]["if"]
            # A top-level `&&` term, so no `||` group (a `skip_tests` way
            # past) can hold it. And it is the only mention of the result.
            assert "needs.workbench-types.result == 'success'" in _top_level_terms(cond)
            assert cond.count("needs.workbench-types.result") == 1
        # mark-green marks the batch tip, not the commit this job checked.
        # The slot checks the commit it ships before publish-release.
        assert "workbench-types" not in jobs["mark-green"]["needs"]
        assert "workbench-types" not in jobs["mark-green"]["if"]

    def test_pr_check_types_the_routes_before_tsc(self) -> None:
        """pr-check's frontend Typecheck runs `next typegen`, then the type check (task 6308).

        Without typegen, .next/types never exists at PR time, so a bad route
        type passes pr-check and turns the deploy type check red.
        """
        import yaml

        wf = yaml.safe_load(
            (_ROOT / ".github/workflows/pr-check.yml").read_text(encoding="utf-8")
        )
        job = wf["jobs"]["frontend"]
        assert job["defaults"]["run"]["working-directory"] == "workbench/control_plane"
        check = [s for s in job["steps"] if s.get("name") == "Typecheck"]
        assert len(check) == 1
        step = check[0]
        run = step["run"]
        assert "next typegen" in run and _TYPECHECK in run
        assert run.index("next typegen") < run.index(_TYPECHECK)
        assert not step.get("continue-on-error")
        assert "working-directory" not in step or (
            step["working-directory"] == "workbench/control_plane"
        )

    def test_each_type_check_has_the_same_heap(self) -> None:
        """Task 6683: tsc of the workbench used 4,760 MB on 2026-12-23, over the
        4096 MB cap. One place with a lower cap passes a PR and stops the release."""
        import re

        places = (
            ".github/workflows/pr-check.yml", ".github/workflows/deploy.yml",
            "scripts/premerge.sh", "scripts/home_server/dev_verify.sh",
        )
        caps = {
            p: [int(n) for n in re.findall(
                r"--max-old-space-size=(\d+)", (_ROOT / p).read_text(encoding="utf-8"))]
            for p in places
        }
        assert set(map(tuple, caps.values())) == {(6144,)}, caps

    def test_each_type_check_runs_the_script_in_parts(self) -> None:
        """Task 6684: a plain tsc of the workbench keeps every type until its end."""
        for p in (".github/workflows/deploy.yml", "scripts/premerge.sh",
                  "scripts/home_server/dev_verify.sh"):
            body = (_ROOT / p).read_text(encoding="utf-8")
            assert body.count(_TYPECHECK) == 1, p
            assert "npx tsc" not in body, p

    def test_pr_check_types_the_console_routes_before_tsc(self) -> None:
        """The operator console Typecheck also runs `next typegen` first (task 6308).

        Its tsconfig.json includes .next/types, and the box build still
        type-checks the console. Without typegen, a bad console route type
        passes pr-check and first fails the release build.
        """
        import yaml

        console = _ROOT / "workbench/operator_console"
        tsconfig = (console / "tsconfig.json").read_text(encoding="utf-8")
        assert ".next/types/**/*.ts" in tsconfig
        wf = yaml.safe_load(
            (_ROOT / ".github/workflows/pr-check.yml").read_text(encoding="utf-8")
        )
        job = wf["jobs"]["frontend-operator"]
        assert job["defaults"]["run"]["working-directory"] == "workbench/operator_console"
        check = [s for s in job["steps"] if s.get("name") == "Typecheck"]
        assert len(check) == 1
        step = check[0]
        run = step["run"]
        assert "next typegen" in run and "tsc --noEmit" in run
        assert run.index("next typegen") < run.index("tsc --noEmit")
        assert not step.get("continue-on-error")
        assert "working-directory" not in step

    def test_a_type_error_stops_no_suite(self) -> None:
        """The unit suite and the R8 suite still run on a type error.

        So `test` and `r8-suite` do not wait for the type check, and the
        `lint` job holds no Node step, as on main before task 6303.
        """
        import yaml

        wf = yaml.safe_load(_DEPLOY_WF.read_text(encoding="utf-8"))
        jobs = wf["jobs"]
        for suite in ("test", "r8-suite"):
            assert "workbench-types" not in jobs[suite]["needs"]
        lint = str(jobs["lint"]["steps"])
        for word in ("setup-node", "npm ", "tsc", "typegen"):
            assert word not in lint, f"the lint job must not run {word!r}"

    def test_the_build_logs_free_memory(self) -> None:
        lines = _executable_lines(_APPLY)
        helper = next(i for i, ln in enumerate(lines) if ln.strip().startswith("log_mem_available()"))
        end = next(i for i in range(helper + 1, len(lines)) if lines[i].strip() == "}")
        body = "\n".join(lines[helper:end])
        assert "MemAvailable" in body and "/proc/meminfo" in body
        assert lines[end - 1].strip() == "return 0", "the log must never fail the apply"
        start = next(i for i, ln in enumerate(lines) if "build_next_staged()" in ln)
        fn_end = next(i for i in range(start + 1, len(lines)) if lines[i].strip() == "}")
        fn = lines[start:fn_end]
        build = next(i for i, ln in enumerate(fn) if "npm run build" in ln)
        calls = [i for i, ln in enumerate(fn) if ln.strip().startswith("log_mem_available ")]
        assert any(i < build for i in calls), "no memory line before the build"
        failed = next(i for i, ln in enumerate(fn) if 'if [ "$build_rc" != "0" ]' in ln)
        assert failed + 1 in calls, "no memory line after a failed build"
