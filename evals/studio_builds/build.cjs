// The robot member: it asks Mira for one app in the local Studio and plays the member to the end.
//
//   STUDIO_EVAL_APP=http://127.0.0.1:3409 node build.cjs "<brief>" <out dir> [max minutes] [stop file]
//
// It types the brief in the Studio bar and presses "Build it". On each question card it picks the
// option marked Recommended (else the first). On each approval card it presses the main button:
// Approve, Build it (the plan card), Publish, or Retry (at most twice). It ends when the turn has
// been quiet for 2 minutes, at the time limit, or when the stop file exists (the budget watcher of
// run.sh makes it). It writes log.txt and numbered captures to <out dir>, and the last log lines
// are "pkg=<id>" (or "pkg=") and the card counts. It writes <out dir>/pkg as soon as the IDE opens.
//
// A stopped build cannot be resumed in a new browser: the chat list of the dock lives in the
// browser (localStorage), so a new context opens a new chat (seen 2026-12-23). Build again.
// Read only on purpose: it never edits code and never answers in free text.
const fs = require("fs");
const { playwright, appUrl, LAUNCH, newPage, settle, stamp } = require("./lib.cjs");

(async () => {
  const [request, out, maxMin = "25", stopFile = ""] = process.argv.slice(2);
  if (!request || !out) {
    console.error('usage: node build.cjs "<brief>" <out dir> [max minutes] [stop file]');
    process.exit(2);
  }
  const APP = appUrl();
  fs.mkdirSync(out, { recursive: true });
  const { chromium } = playwright();
  const browser = await chromium.launch(LAUNCH);
  const p = await newPage(browser, 1600, 1000);
  const log = (m) => { const l = `${stamp()} ${m}`; console.log(l); fs.appendFileSync(`${out}/log.txt`, l + "\n"); };
  let shot = 0;
  const snap = async (name) => { shot++; await p.screenshot({ path: `${out}/${String(shot).padStart(2, "0")}-${name}.png` }).catch(() => {}); };

  await p.goto(`${APP}/studio`, { waitUntil: "domcontentloaded", timeout: 120000 });
  await p.waitForTimeout(8000);
  await settle(p);
  await snap("studio");
  const box = p.getByPlaceholder(/describe|tool you need|what do you want/i).first();
  await box.waitFor({ state: "visible", timeout: 90000 });
  await box.fill(request);
  await p.getByRole("button", { name: /build it/i }).first().click();
  log("sent the request");
  let savedPkg = "";

  let questions = 0, approvals = 0, retries = 0, quiet = 0, sawBusy = false, stopped = "";
  let lastAct = Date.now(), lastShot = 0, lastQuestion = "", stuckOnQuestion = 0;
  const end = Date.now() + Number(maxMin) * 60000;
  while (Date.now() < end) {
    await p.waitForTimeout(5000);
    if (stopFile && fs.existsSync(stopFile)) {
      stopped = "budget";
      const stop = p.locator("button[aria-label*='Stop' i], button[title*='Stop' i]").first();
      if (await stop.isVisible().catch(() => false)) await stop.click().catch(() => {});
      log("the budget watcher asked to stop; pressed Stop");
      break;
    }
    const here = /[?&]pkg=([0-9a-f-]{36})/.exec(p.url());
    if (here && here[1] !== savedPkg) {
      savedPkg = here[1];
      fs.writeFileSync(`${out}/pkg`, savedPkg + "\n", "utf-8");
      log(`pkg=${savedPkg} (the IDE opened)`);
    }
    // The main button of a card (ConfirmationCard.tsx): Approve, Build it on the plan card,
    // Publish, and Retry after an error. Round 4 pressed Approve only, so a plan card stalled it.
    const approve = p.getByRole("button", { name: /^(approve|build it|publish)$/i }).last();
    if (await approve.isVisible().catch(() => false)) {
      approvals++;
      lastAct = Date.now();
      const label = ((await approve.innerText().catch(() => "")) || "Approve").trim();
      await snap(`approval-${approvals}`);
      await approve.click().catch(() => {});
      log(`clicked ${label} #${approvals}`);
      continue;
    }
    const retry = p.getByRole("button", { name: /^retry$/i }).last();
    if (retries < 2 && await retry.isVisible().catch(() => false)) {
      retries++;
      lastAct = Date.now();
      await snap(`retry-${retries}`);
      await retry.click().catch(() => {});
      log(`clicked Retry #${retries}`);
      continue;
    }
    const submit = p.getByRole("button", { name: /^submit$/i }).last();
    if (await submit.isVisible().catch(() => false)) {
      const groups = p.locator("[role=group]:has([data-elicitation-option])");
      const ng = await groups.count().catch(() => 0);
      const key = (await p.locator("[data-elicitation-question]").allInnerTexts().catch(() => [])).join("|").slice(0, 300);
      if (key && key === lastQuestion) {
        stuckOnQuestion++;
      } else {
        stuckOnQuestion = 0;
        questions++;
        lastQuestion = key;
        await snap(`questions-${questions}`);
      }
      if (stuckOnQuestion > 6) {
        const notNow = p.getByRole("button", { name: /^not now$/i }).last();
        if (await notNow.isVisible().catch(() => false)) {
          await notNow.click().catch(() => {});
          log("the card did not take the answer; clicked Not now");
          stuckOnQuestion = 0;
          continue;
        }
        stopped = "question";
        log("the question card does not take the answer; stop");
        break;
      }
      let picked = 0;
      for (let g = 0; g < ng; g++) {
        const grp = groups.nth(g);
        if (await grp.locator("[data-elicitation-option][aria-pressed=true]").count().catch(() => 0)) continue;
        const rec = grp.locator("[data-elicitation-option]").filter({ hasText: /Recommended/ }).first();
        const target = (await rec.count()) ? rec : grp.locator("[data-elicitation-option]").first();
        await target.click().catch(() => {});
        picked++;
      }
      await p.waitForTimeout(500);
      if (await submit.isEnabled().catch(() => false)) {
        await submit.click().catch(() => {});
        lastAct = Date.now();
        log(`answered question card #${questions} (picked ${picked})`);
      }
      continue;
    }
    await settle(p);
    if (Date.now() - lastShot > 60000) { await snap("progress"); lastShot = Date.now(); }
    // Mira's activity shows in the main page only. Locators do not reach into the app frame, so the
    // words of an app never count. The IDE bar shows "Running" while the app RUNS, so that word
    // means nothing here (round 5 canary: the robot waited 25 minutes). The status bar says
    // "Mira is working…" and the chat says "Waiting for your …" while a turn is open.
    const busy = await p.getByText(/Mira is working|Waiting for your|Thinking…/i).first().isVisible().catch(() => false);
    const stopBtn = await p.locator("button[aria-label*='Stop' i], button[title*='Stop' i]").first().isVisible().catch(() => false);
    if (busy || stopBtn) { quiet = 0; sawBusy = true; lastAct = Date.now(); } else { quiet += 5; }
    // Code first saves with no approval card, so the end cannot wait for a card (round 4 did).
    if (sawBusy && quiet >= 120 && Date.now() - lastAct > 120000) {
      log("the turn looks finished (quiet 120 s)");
      break;
    }
  }
  if (!stopped && Date.now() >= end) log("the time limit ended the build");
  await p.waitForTimeout(8000);
  await snap("final");
  const m = /[?&]pkg=([0-9a-f-]{36})/.exec(p.url());
  log(`url ${p.url()}`);
  log(`question cards ${questions}, approval cards ${approvals}`);
  log(`pkg=${m ? m[1] : ""}`);
  await browser.close();
})().catch((e) => { console.error(String(e && e.stack || e)); process.exit(1); });
