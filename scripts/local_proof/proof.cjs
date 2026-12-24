#!/usr/bin/env node
// The local proof robot (task 5594, DEVX-LOCAL). It drives Mira in the browser
// on YOUR dev stack, the way a member does, and captures each step:
//
//   1. It opens the page (/studio by default) and types the request.
//   2. It answers each question card: in each group, the option marked
//      Recommended, else the first option. A group that is already pressed is
//      left as it is.
//   3. It clicks Approve on each approval card.
//   4. It stops when the page is quiet for 90 s after an approval, or at the
//      time limit. Then it captures the final page.
//
// Usage, from the root of the worktree, with the stack up (--model):
//   eval "$(bash scripts/dev_up.sh --env)"
//   node scripts/local_proof/proof.cjs --request "<text>" --out <dir>
//     [--answers recommended|first] [--path /studio] [--minutes 14]
//     [--url http://localhost:<web port>] [--lint "<command>"] [--headed]
//
// --lint runs the command after the captures, with the out folder as its last
// argument (the UX lint of task 5593). After a good run, a non-zero exit of the
// lint is the exit of the robot.
//
// The robot writes log.txt, NN-<step>.png and summary.json in the out folder.
// It exits 0 when it saw at least one approval and the page went quiet, 3 when
// the time ran out, 4 when the chat showed its error card, and 2 on a bad
// argument.
// Fence: tests/unit/test_dev_model.py (TestProofRobot).
"use strict";

const fs = require("fs");
const path = require("path");
const { spawnSync } = require("child_process");

const ANSWERS = ["recommended", "first"];
const USAGE = 'usage: node scripts/local_proof/proof.cjs --request "<text>" --out <dir> ' +
  "[--answers recommended|first] [--path /studio] [--minutes 14] [--url <app url>] " +
  '[--lint "<command>"] [--headed]';

// parseArgs: the options, or { error }. Exported for the fence.
function parseArgs(argv, env) {
  const o = { answers: "recommended", path: "/studio", minutes: 14, headed: false, lint: "" };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    const next = () => {
      if (i + 1 >= argv.length) throw new Error(`${a} needs a value`);
      return argv[++i];
    };
    try {
      if (a === "--request") o.request = next();
      else if (a === "--out") o.out = next();
      else if (a === "--answers") o.answers = next();
      else if (a === "--path") o.path = next();
      else if (a === "--minutes") o.minutes = Number(next());
      else if (a === "--url") o.url = next();
      else if (a === "--lint") o.lint = next();
      else if (a === "--headed") o.headed = true;
      else if (a === "-h" || a === "--help") return { help: true };
      else return { error: `unknown option ${a}` };
    } catch (e) {
      return { error: e.message };
    }
  }
  if (!o.request) return { error: "--request is required" };
  if (!o.out) return { error: "--out is required" };
  if (!ANSWERS.includes(o.answers)) return { error: `--answers takes ${ANSWERS.join(" or ")}` };
  if (!(o.minutes > 0 && o.minutes <= 120)) return { error: "--minutes takes 1 to 120" };
  if (!o.path.startsWith("/")) return { error: "--path starts with /" };
  o.url = o.url || (env && env.DEV_UP_APP_URL) || "";
  if (!o.url) {
    return { error: 'no app URL. Run: eval "$(bash scripts/dev_up.sh --env)", or pass --url' };
  }
  o.url = appOrigin(o.url);
  return o;
}

// appOrigin: Next refuses its dev resources across 127.0.0.1 and localhost, so
// the page renders and never hydrates (visual-review trap 2). The robot uses
// localhost.
function appOrigin(url) {
  return url.replace(/\/+$/, "").replace("//127.0.0.1", "//localhost");
}

// The Playwright of the web app, so the robot needs no install of its own.
function loadPlaywright() {
  const web = path.resolve(__dirname, "..", "..", "workbench", "control_plane");
  return require(require.resolve("playwright", { paths: [web] }));
}

async function run(o) {
  const { chromium } = loadPlaywright();
  fs.mkdirSync(o.out, { recursive: true });
  const logFile = path.join(o.out, "log.txt");
  const log = (m) => {
    const l = `${new Date().toISOString().slice(11, 19)} ${m}`;
    console.log(l);
    fs.appendFileSync(logFile, l + "\n");
  };
  const browser = await chromium.launch({
    headless: !o.headed,
    args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"],
  });
  const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
  let shot = 0;
  const shots = [];
  const snap = async (name) => {
    shot++;
    const file = path.join(o.out, `${String(shot).padStart(2, "0")}-${name}.png`);
    await page.screenshot({ path: file });
    shots.push(path.basename(file));
  };
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e.message || e).slice(0, 300)));

  await page.goto(o.url + o.path, { waitUntil: "domcontentloaded", timeout: 120000 });
  await page.waitForTimeout(8000);
  await snap("start");
  // A fresh stack shows the first-run dialog ("What will you do most here?")
  // over the page. It catches each click until the member skips it.
  const skip = page.getByRole("button", { name: /^skip for now$/i }).first();
  if (await skip.isVisible().catch(() => false)) {
    await skip.click().catch(() => {});
    await page.waitForTimeout(1000);
    log("skipped the first-run dialog");
  }
  const box = page.getByPlaceholder(/describe|tool you need|what do you want/i).first();
  await box.waitFor({ state: "visible", timeout: 90000 });
  await box.fill(o.request);
  await page.getByRole("button", { name: /build it/i }).first().click();
  log("sent the request");

  let questions = 0, approvals = 0, quiet = 0, approvedAt = 0, lastShot = 0, stuck = 0;
  let lastQuestion = "", finished = false, chatError = false;
  const end = Date.now() + o.minutes * 60000;
  while (Date.now() < end) {
    await page.waitForTimeout(5000);
    const approve = page.getByRole("button", { name: /^approve$/i }).last();
    if (await approve.isVisible().catch(() => false)) {
      approvals++;
      approvedAt = Date.now();
      await snap(`approval-${approvals}`);
      await approve.click().catch(() => {});
      log(`clicked Approve #${approvals}`);
      continue;
    }
    const submit = page.getByRole("button", { name: /^submit$/i }).last();
    if (await submit.isVisible().catch(() => false)) {
      const groups = page.locator("[role=group]:has([data-elicitation-option])");
      const count = await groups.count().catch(() => 0);
      const key = (await page.locator("[data-elicitation-question]").allInnerTexts().catch(() => []))
        .join("|").slice(0, 300);
      if (key && key === lastQuestion) {
        stuck++;
      } else {
        stuck = 0;
        questions++;
        lastQuestion = key;
        await snap(`questions-${questions}`);
      }
      if (stuck > 6) {
        const notNow = page.getByRole("button", { name: /^not now$/i }).last();
        if (await notNow.isVisible().catch(() => false)) {
          await notNow.click().catch(() => {});
          log("the card did not take the answer, so the robot clicked Not now");
          stuck = 0;
          continue;
        }
        log("the question card does not take the answer. Stop.");
        break;
      }
      let picked = 0;
      for (let g = 0; g < count; g++) {
        const group = groups.nth(g);
        if (await group.locator("[data-elicitation-option][aria-pressed=true]").count().catch(() => 0)) continue;
        const options = group.locator("[data-elicitation-option]");
        // The card marks a recommended option with a "Recommended" badge.
        const rec = options.filter({ hasText: /Recommended/ }).first();
        let target = options.first();
        if (o.answers === "recommended" && await rec.count().catch(() => 0)) target = rec;
        await target.click().catch(() => {});
        picked++;
      }
      await page.waitForTimeout(500);
      if (await submit.isEnabled().catch(() => false)) {
        await submit.click().catch(() => {});
        log(`answered question card #${questions} (picked ${picked})`);
      }
      continue;
    }
    // The chat's error card. The turn has ended, so waiting longer proves nothing.
    const failed = page.getByText(/^Something went wrong$/i).last();
    if (await failed.isVisible().catch(() => false)) {
      chatError = true;
      await snap("chat-error");
      log("the chat shows 'Something went wrong'. Stop. Read the gateway and model logs.");
      break;
    }
    if (Date.now() - lastShot > 60000) {
      await snap("progress");
      lastShot = Date.now();
    }
    const busy = await page.getByText(/Waiting for your|Thinking|Working|Running|Using |Checking|Writing/i)
      .first().isVisible().catch(() => false);
    const stop = await page.locator("button[aria-label*='Stop' i], button[title*='Stop' i]")
      .first().isVisible().catch(() => false);
    quiet = busy || stop ? 0 : quiet + 5;
    if (approvals > 0 && quiet >= 90 && Date.now() - approvedAt > 180000) {
      log("the turn looks finished (quiet for 90 s)");
      finished = true;
      break;
    }
  }
  await page.waitForTimeout(8000);
  await snap("final");
  const summary = {
    request: o.request, url: page.url(), questions, approvals, finished, chat_error: chatError,
    page_errors: errors, captures: shots,
  };
  fs.writeFileSync(path.join(o.out, "summary.json"), JSON.stringify(summary, null, 2));
  log(`url ${page.url()}`);
  log(`question cards ${questions}, approval cards ${approvals}, page errors ${errors.length}`);
  await browser.close();

  let code = chatError ? 4 : finished ? 0 : 3;
  if (o.lint) {
    log(`UX lint: ${o.lint} ${o.out}`);
    // The out folder goes in by name, never into the shell text.
    const res = spawnSync(`${o.lint} "$PROOF_OUT"`, {
      stdio: "inherit", shell: process.platform === "win32" ? "bash" : true,
      env: { ...process.env, PROOF_OUT: o.out },
    });
    if (res.status !== 0 && code === 0) code = res.status || 1;
  }
  return code;
}

if (require.main === module) {
  const o = parseArgs(process.argv.slice(2), process.env);
  if (o.help) {
    console.log(USAGE);
    process.exit(0);
  }
  if (o.error) {
    console.error(`proof: ${o.error}\n${USAGE}`);
    process.exit(2);
  }
  run(o).then((code) => process.exit(code), (e) => {
    console.error(`proof: ${e && e.stack ? e.stack : e}`);
    process.exit(1);
  });
}

module.exports = { parseArgs, appOrigin };
