import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

/**
 * H-27 — the browser gate, and the register of what it does not cover.
 *
 * 🔴 **Nothing ran `e2e/` for an unknown period, and nothing said so.**
 * D-PM-21 makes a real browser the only fence for UI behaviour here, because
 * `vitest.config.ts` is `environment: "node"` and never collects a `.tsx`. The
 * browser suite is therefore the whole of the UI's coverage, and it had rotted
 * to 62 passed / 33 failed / 18 fixme by the time anybody ran it (2026-09-22).
 *
 * `pr-check.yml` now runs the `ci` project, whose `testIgnore` quarantines the
 * failing specs by name. **This file fences the quarantine**, because the
 * register is the part most likely to go quietly wrong:
 *
 * * an entry can outlive the file it names, and then it silently covers nothing
 * * the list can grow until the gate runs no tests at all and passes vacuously
 * * the workflow can stop invoking the project and nothing would fail
 *
 * ⚠️ The last one is not hypothetical paranoia. Three separate fences written
 * in this repo in one day passed on their own counterexample. A gate that
 * cannot fail is the defect it was built to prevent.
 */

const HERE = (p: string) => fileURLToPath(new URL(p, import.meta.url));

const CONFIG = readFileSync(HERE("../../playwright.config.ts"), "utf8");
const WORKFLOW = readFileSync(
  HERE("../../../../.github/workflows/pr-check.yml"),
  "utf8"
);
/** The workflow with LF endings, so a Windows checkout reads it as CI does. */
const LF = WORKFLOW.replace(/\r\n/g, "\n");
const SPECS = readdirSync(HERE("../../e2e")).filter((f) => f.endsWith(".spec.ts"));

/** Each job of `pr-check.yml`, keyed by its id, as the raw text of its block. */
function jobs(): Record<string, string> {
  const body = LF.slice(LF.indexOf("\njobs:\n"));
  const out: Record<string, string> = {};
  const heads = [...body.matchAll(/^ {2}([a-z0-9-]+):$/gm)];
  heads.forEach((m, i) => {
    out[m[1]] = body.slice(m.index, heads[i + 1]?.index ?? body.length);
  });
  return out;
}

/** The `testIgnore` entries declared on the `ci` project, as bare filenames. */
function quarantined(): string[] {
  const from = CONFIG.indexOf('name: "ci"');
  expect(from, 'the "ci" project is missing from playwright.config.ts').toBeGreaterThan(-1);
  const block = CONFIG.slice(from, CONFIG.indexOf("use: {", from));
  return [...block.matchAll(/"\*\*\/([^"]+\.spec\.ts)"/g)].map((m) => m[1]);
}

describe("the browser gate CI runs", () => {
  it("is the project the workflow actually invokes", () => {
    // Renaming the project without renaming it here would leave a job that
    // runs Playwright's default — every spec, including the red ones — and a
    // permanently red gate reads as "e2e is broken again" rather than as this.
    expect(WORKFLOW).toMatch(/playwright test --project=ci/);
  });

  it("blocks, rather than reporting", () => {
    // 🔴 The failure this whole entry is about, one level up. A browser check
    // that cannot fail the run is advisory by accident (R7).
    const job = WORKFLOW.slice(WORKFLOW.indexOf("\n  e2e:"));
    const step = job.slice(0, job.indexOf("secret-scan:"));
    expect(step).toContain("npx playwright test --project=ci");
    expect(step).not.toMatch(/continue-on-error:\s*true/);
  });

  it("skips its push copy, and a PR that does not touch the control plane", () => {
    // The push copy duplicates the PR run and adds no fence at the merge
    // button, because a conflicted PR cannot merge. `!= 'push'` and not
    // `== 'pull_request'`, so a trigger added later still runs the suite.
    // Since 2026-10-19 it also skips a PR that touches nothing under
    // workbench/control_plane: the suite stubs `/api/**` and reads nothing
    // outside the app. The `changes` job fails open: a failed `changes` job
    // RUNS the suite, and a cancelled run does not start it.
    expect(jobs().e2e).toMatch(
      /^ {4}if: "!cancelled\(\) && github\.event_name != 'push' && \(needs\.changes\.result != 'success' \|\| needs\.changes\.outputs\.frontend == 'true'\) && needs\.changes\.outputs\.e2e_shards != '\[\]'"$/m,
    );
  });

  it("runs on a PR that changes the control plane, and a CI-only change does not force it (CIV-24, D203)", () => {
    // The `frontend` output comes from the control-plane path alone. The `all`
    // switch (a change under .github/) must not set it.
    const diff = LF.slice(LF.indexOf("- id: diff"), LF.indexOf("- id: diff") + 2500);
    expect(diff).toMatch(/echo "frontend=\$\(echo "\$files" \| grep -qE '\^workbench\/control_plane\/'/);
    expect(diff).not.toMatch(/frontend=\$\(hit /);
  });

  it("is covered in full every night on main (CIV-24, D203)", () => {
    const nightly = readFileSync(HERE("../../../../.github/workflows/e2e-nightly.yml"), "utf8").replace(/\r\n/g, "\n");
    expect(nightly).toMatch(/playwright test --project=ci (?:--reporter=list,json )?--shard=\$\{\{ matrix\.shard \}\}\/6/);
    expect(nightly).toMatch(/shard: \[1, 2, 3, 4, 5, 6\]/);
    // Same project as the PR gate, so the quarantine register is the same.
    // No --grep and no --ignore flag: every spec of the project runs.
    expect(nightly).not.toMatch(/--grep|--list|testIgnore/);
    expect(nightly).not.toMatch(/continue-on-error:\s*true/);
    expect(nightly).toMatch(/^ {2}schedule:$/m);
    expect(SPECS.length).toBeGreaterThan(0);
  });

  it("has no push trigger, so no push run can twin a required check", () => {
    // 🔴 A push run created a SKIPPED "Unit tests" on the PR's head SHA, and
    // GitHub counts a skipped check as passed (measured on #1077). The push
    // copy of the R1 guard lives in push-check.yml.
    // Python fence: tests/unit/test_pr_check_triggers.py.
    expect(LF).not.toMatch(/^ {2}push:$/m);
  });

  it("has a cap above the measured run", () => {
    // 🔴 The cap of 20 was the fault: the job takes about 20 minutes, so the
    // cap cancelled green runs (measured 2026-10-15). Lower it again only with
    // a new measured duration.
    const cap = Number(/^ {4}timeout-minutes: (\d+)$/m.exec(jobs().e2e)?.[1]);
    expect(cap).toBeGreaterThanOrEqual(30);
  });

  it("keeps the report when it goes red", () => {
    // An undiagnosable gate is one somebody deletes instead of fixing.
    const job = WORKFLOW.slice(WORKFLOW.indexOf("\n  e2e:"));
    expect(job.slice(0, job.indexOf("secret-scan:"))).toMatch(
      /if:\s*failure\(\)[\s\S]*upload-artifact/
    );
  });
});

describe("the dev server of the browser suite", () => {
  const read = (rel: string) => readFileSync(HERE(rel), "utf8");

  it("writes no Turbopack disk cache, and says so in both files", () => {
    // 🔴 Three runs of shard 1 stalled in 2026-10-18 and 2026-10-19: the dev
    // server stopped answering at test 53. The cache cost 5.7 GB of disk and
    // ran a compaction beside the tests. A cold CI run gains nothing from it.
    expect(read("../../playwright.config.ts")).toMatch(/E2E_NO_TURBOPACK_CACHE:\s*"1"/);
    expect(read("../../next.config.ts")).toMatch(
      /turbopackFileSystemCacheForDev:\s*process\.env\.E2E_NO_TURBOPACK_CACHE\s*!==\s*"1"/,
    );
  });

  it("has a watchdog that ends a run whose server stops answering", () => {
    expect(WORKFLOW).toMatch(/scripts\/e2e_watchdog\.sh http:\/\/127\.0\.0\.1:3101\/chat/);
    expect(WORKFLOW).toMatch(/wait "\$pw"/);
  });

  it("arms the watchdog only after the server first answers", () => {
    // Playwright starts the server, and a cold compile of /chat can take up to
    // 180 s. A watchdog that counts misses from its first probe ends a healthy
    // run after one minute (review of #1187).
    const dog = read("../../../../scripts/e2e_watchdog.sh");
    expect(dog).toMatch(/armed=0/);
    expect(dog).toMatch(/armed=1/);
    expect(dog).toMatch(/elif \[ "\$armed" -eq 1 \]/);
  });
});

describe("the quarantine register", () => {
  it("names only specs that exist", () => {
    // A stale entry covers nothing and reads as coverage. It happens the first
    // time somebody renames a spec.
    for (const name of quarantined()) {
      expect(SPECS, `${name} is quarantined but no such spec exists`).toContain(name);
    }
  });

  it("names each spec once", () => {
    const names = quarantined();
    expect(new Set(names).size).toBe(names.length);
  });

  it("does NOT gag the local run", () => {
    // ⚠️ `--project=chromium` must keep running everything. The rot has to
    // stay visible to the person who can fix it — a quarantine that hides its
    // own contents is the same defect as a suite nothing runs.
    const from = CONFIG.indexOf('name: "chromium"');
    expect(from).toBeGreaterThan(-1);
    const block = CONFIG.slice(from, CONFIG.indexOf("},", CONFIG.indexOf("use: {", from)));
    expect(block).not.toContain("testIgnore");
  });

  it("leaves the gate something to run", () => {
    // 🔴 **The one that matters.** Quarantine every spec and the job passes in
    // four seconds having tested nothing — green, and worthless. Assert the
    // gated set by name rather than by count, so growing the list past these
    // fails here instead of silently emptying the gate.
    const gated = SPECS.filter((s) => !quarantined().includes(s));
    expect(gated.length).toBeGreaterThanOrEqual(8);
    for (const must of [
      "projects-card-strip.spec.ts",
      "projects-move-picker.spec.ts",
      "projects-stale-after-write.spec.ts",
      "projects-timeline-autoscroll.spec.ts",
      "toast.spec.ts",
      "status-accent.spec.ts",
      "sandbox-theming.spec.ts",
      "react-artifact.spec.ts",
    ]) {
      expect(gated, `${must} was green on 2026-09-22 and must stay gated`).toContain(must);
    }
  });
});

describe("the inherited-failure compare (CIV-29a, D218)", () => {
  const nightly = readFileSync(HERE("../../../../.github/workflows/e2e-nightly.yml"), "utf8").replace(/\r\n/g, "\n");
  const job = () => {
    const j = LF.slice(LF.indexOf("\n  e2e:"));
    return j.slice(0, j.indexOf("\n  caddy:"));
  };

  it("runs the compare script after the suite, and the suite step does not end the job itself", () => {
    const j = job();
    expect(j).toMatch(/scripts\/e2e_inherited\.py/);
    expect(j.indexOf("e2e_inherited.py")).toBeGreaterThan(j.indexOf("npx playwright test --project=ci"));
    // The suite step hands its exit code on. The compare step then decides.
    expect(j).toMatch(/--exit-code "\$\{\{ steps\.suite\.outputs\.code \}\}"/);
    expect(j).not.toMatch(/continue-on-error:\s*true/);
  });

  it("reads main's newest nightly result, and the job may read runs", () => {
    const j = job();
    expect(j).toMatch(/gh run list --workflow e2e-nightly\.yml --branch main/);
    expect(j).toMatch(/gh run download/);
    expect(j).toMatch(/actions: read/);
  });

  it("states that the browser suite does not block", () => {
    expect(job()).toMatch(/The browser suite is not a required check/);
  });

  it("is fed by a per-shard result that the nightly uploads on every run", () => {
    expect(nightly).toMatch(/--reporter=list,json/);
    expect(nightly).toMatch(/if:\s*always\(\)[\s\S]*upload-artifact[\s\S]*e2e-nightly-result-\$\{\{ matrix\.shard \}\}/);
  });

  it("keeps the job name and adds no push trigger", () => {
    expect(job()).toMatch(/name: "Browser suite \(e2e\) \$\{\{ matrix\.shard \}\}\/\$\{\{ needs\.changes\.outputs\.e2e_total \|\| 6 \}\}"/);
    expect(LF).not.toMatch(/^ {2}push:$/m);
  });
});
