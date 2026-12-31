// The sign-in with a code and a passkey, in a real browser (OPC-PK-2b, E2E in
// `project-docs/specs/operator_passkey_signin.md` §9, done-when 44a).
//
//   bash scripts/dev_up.sh --operator
//   node workbench/operator_console/e2e/passkey/walk.mjs
//
// It needs a stack with an EMPTY staff list, so a second run needs
// `dev_up.sh --down` first. It reads each code from the mail file of the stack,
// and the passkeys are in a virtual authenticator of Chromium. No mail leaves.
//
// --chromium=<path> names the browser. --shots=<folder> keeps a picture of each state.

import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, readdirSync, readFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

const REPO = resolve(dirname(fileURLToPath(import.meta.url)), "../../../..");
const state = Object.fromEntries(
  readFileSync(join(REPO, ".dev_up/state"), "utf-8").trim().split("\n").map((l) => l.split(/=(.*)/s).slice(0, 2)),
);
const BASE = `http://localhost:${3450 + Number(state.SLOT)}`;
const MAIL = join(REPO, ".dev_up/mail.jsonl");
const flag = (name) => process.argv.find((a) => a.startsWith(`--${name}=`))?.slice(name.length + 3);
const SHOTS = flag("shots");
if (SHOTS) mkdirSync(SHOTS, { recursive: true });

function browserPath() {
  if (flag("chromium")) return flag("chromium");
  const root = join(homedir(), ".cache/ms-playwright");
  const found = (existsSync(root) ? readdirSync(root) : [])
    .filter((d) => d.startsWith("chromium-"))
    .map((d) => join(root, d, "chrome-linux64/chrome"))
    .filter(existsSync);
  assert(found.length, "no Chromium. Give --chromium=<path>");
  return found.at(-1);
}

const mails = () => readFileSync(MAIL, "utf-8").split("\n").filter(Boolean).map((l) => JSON.parse(l));
async function codeFor(email, before) {
  for (let i = 0; i < 40; i += 1) {
    const mine = mails().filter((m) => m.to.includes(email));
    if (mine.length > before) return /\b\d{6}\b/.exec(mine.at(-1).text)[0];
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error("no mail came");
}

const browser = await chromium.launch({ executablePath: browserPath() });
const faults = [];
let devices = 0;

/** One person at one device: an own cookie jar and an own authenticator. */
async function device(transport = "internal") {
  // An own address too. The Console counts the codes of one address, as behind the proxy.
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, extraHTTPHeaders: { "x-real-ip": `10.0.0.${(devices += 1)}` } });
  const page = await context.newPage();
  page.on("pageerror", (e) => faults.push(e.message));
  const cdp = await context.newCDPSession(page);
  await cdp.send("WebAuthn.enable");
  const { authenticatorId } = await cdp.send("WebAuthn.addVirtualAuthenticator", {
    options: { protocol: "ctap2", transport, hasResidentKey: true, hasUserVerification: true, isUserVerified: true, automaticPresenceSimulation: true },
  });
  const verified = (isUserVerified) => cdp.send("WebAuthn.setUserVerified", { authenticatorId, isUserVerified });
  const keys = async () => (await cdp.send("WebAuthn.getCredentials", { authenticatorId })).credentials.length;
  return { context, page, verified, keys, cdp, id: authenticatorId };
}

const press = (page, name) => page.getByRole("button", { name, exact: true }).or(page.getByRole("link", { name, exact: true })).first().click();
const reads = (page, words) => page.getByText(words, { exact: false }).first().waitFor({ timeout: 20_000 });

async function shot(page, name) {
  if (!SHOTS) return;
  await page.addStyleTag({ content: "nextjs-portal{display:none}" });
  for (const theme of ["light", "dark"]) {
    await page.evaluate((t) => { document.documentElement.dataset.theme = t; }, theme);
    for (const [w, h] of [[1440, 900], [390, 844]]) {
      await page.setViewportSize({ width: w, height: h });
      await page.waitForTimeout(150);
      const over = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      assert(over <= 0, `${name} ${w}: ${over} px sideways`);
      await page.screenshot({ path: join(SHOTS, `${name}-${theme}-${w}.png`) });
    }
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.evaluate(() => { document.documentElement.dataset.theme = "light"; });
}

async function askCode(page, email) {
  await page.goto(`${BASE}/login?use=code`, { waitUntil: "networkidle" });
  await sendCode(page, email);
}
async function sendCode(page, email) {
  await page.getByLabel("Work email").fill(email);
  await press(page, "Email me a code");
  await reads(page, "If this address is on the staff list, a code is on its way.");
}
async function typeCode(page, code) {
  await page.getByLabel("Code").fill(code);
  await press(page, "Continue");
}
async function firstTime(d, email) {
  const before = mails().filter((m) => m.to.includes(email)).length;
  await askCode(d.page, email);
  await typeCode(d.page, await codeFor(email, before));
  await reads(d.page, "Your code is correct.");
  // A press before the page is live does nothing.
  await d.page.waitForLoadState("networkidle");
}
async function home(page) {
  await page.waitForURL(`${BASE}/`, { timeout: 20_000 });
  await page.getByRole("button", { name: "Sign out" }).first().waitFor({ state: "attached" });
}
const step = (n, words) => console.log(`ok ${n}  ${words}`);

try {
  // ── The first admin, on an empty list ──
  const a = await device();
  const got = await a.page.goto(`${BASE}/login`, { waitUntil: "networkidle" });
  assert.equal(got.headers()["content-security-policy"], "frame-ancestors 'none'");
  await shot(a.page, "1-sign-in");
  await press(a.page, "Sign in with a passkey");
  await reads(a.page, "No passkey was used.");
  await shot(a.page, "2-no-passkey-or-cancelled");
  step(1, "a device with no passkey gets a line, and a way to a code");

  const nobody = "stranger@example.com";
  await askCode(a.page, nobody);
  const stranger = await a.page.locator("main, body").first().innerText();
  await shot(a.page, "4-code");
  await typeCode(a.page, "000000");
  await reads(a.page, "That code did not work.");
  await shot(a.page, "5-wrong-code");
  const admin = "admin@example.com";
  await askCode(a.page, admin);
  const known = await a.page.locator("main, body").first().innerText();
  assert.equal(known.replaceAll(admin, "X"), stranger.replaceAll(nobody, "X"));
  await new Promise((r) => setTimeout(r, 1500));
  assert.equal(mails().filter((m) => m.to.includes(nobody)).length, 0);
  step(2, "a stranger and a staff person read the same page, and the stranger gets no mail");

  await typeCode(a.page, await codeFor(admin, 0));
  await reads(a.page, "Your code is correct.");
  await reads(a.page, admin);
  await shot(a.page, "6-set-up");
  // R-3: a correct code is no session.
  for (const path of ["/", "/team", "/ai", "/login?use=code"]) {
    await a.page.goto(BASE + path, { waitUntil: "networkidle" });
    await reads(a.page, "Set up a passkey");
  }
  assert.equal(await a.page.evaluate(async () => (await fetch("/api/operator/orgs")).status), 401);
  assert.equal(await a.page.evaluate(() => document.cookie), "");
  step(3, "a correct code opens no page before the passkey is there");

  await a.verified(false);
  await press(a.page, "Set up a passkey");
  await reads(a.page, "No passkey was made. Try again.");
  await shot(a.page, "7-set-up-cancelled");
  await a.verified(true);
  await press(a.page, "Set up a passkey");
  await home(a.page);
  assert.equal(await a.keys(), 1);
  const left = (await a.context.cookies()).map((c) => c.name).filter((n) => n.includes("operator_"));
  assert.deepEqual(left, ["operator_session"]);
  step(4, "a cancel keeps the step open, and the first passkey signs the admin in");

  // ── The admin adds a second person ──
  const second = "second@example.com";
  const added = await a.page.evaluate(
    async (email) => (await fetch("/api/operator/operators", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ email, role: "viewer" }) })).status, second);
  assert(added === 200 || added === 201, `add answered ${added}`);
  const b = await device();
  await firstTime(b, second);
  await press(b.page, "Set up a passkey");
  await home(b.page);
  step(5, "a person that the admin added signs in with a code and sets up a passkey");

  // ── Two people at one browser: the second code replaces the ticket of the first ──
  const [first, other] = ["third@example.com", "fourth@example.com"];
  for (const email of [first, other]) {
    const said = await a.page.evaluate(
      async (e) => (await fetch("/api/operator/operators", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ email: e, role: "viewer" }) })).status, email);
    assert(said === 200 || said === 201, `add answered ${said}`);
  }
  const desk = await device();
  // The second tab shows the form before the first code is used, or it shows the step.
  const tab = await desk.context.newPage();
  await tab.goto(`${BASE}/login?use=code`, { waitUntil: "networkidle" });
  await firstTime(desk, first);
  await sendCode(tab, other);
  await typeCode(tab, await codeFor(other, 0));
  await reads(tab, other);
  await press(desk.page, "Set up a passkey");
  await reads(desk.page, other);
  assert.equal(await desk.page.getByText(first).count(), 0);
  assert.equal(await desk.keys(), 0);
  step("5b", "a tab with the address of another person makes no passkey, and it shows the address of now");

  // ── The later sign-in, §3.3 ──
  const out = await b.page.evaluate(async () => (await fetch("/api/operator/session", { method: "DELETE" })).status);
  assert.equal(out, 200);
  await b.page.goto(BASE, { waitUntil: "networkidle" });
  await b.verified(false);
  await press(b.page, "Sign in with a passkey");
  await reads(b.page, "No passkey was used.");
  await b.verified(true);
  await press(b.page, "Sign in with a passkey");
  await home(b.page);
  step(6, "the same person signs out, and comes back with the passkey only");

  // ── A new device, with a passkey that is not in it (a phone or a key) ──
  const { credentials } = await b.cdp.send("WebAuthn.getCredentials", { authenticatorId: b.id });
  const n = await device("usb");
  await n.cdp.send("WebAuthn.addCredential", { authenticatorId: n.id, credential: credentials[0] });
  await n.page.goto(`${BASE}/login`, { waitUntil: "networkidle" });
  await press(n.page, "Sign in with a passkey");
  await home(n.page);
  step("6b", "a passkey that is not in the device signs the person in on a new device");

  // ── A code admits nobody who has a passkey ──
  const c = await device();
  const mailed = mails().length;
  await askCode(c.page, second);
  await new Promise((r) => setTimeout(r, 1500));
  assert.equal(mails().length, mailed);
  step(7, "a person with a passkey gets no code");

  // ── The limit, on an address that is not staff ──
  for (let i = 0; i < 4; i += 1) {
    await c.page.goto(`${BASE}/login?use=code`, { waitUntil: "networkidle" });
    await c.page.getByLabel("Work email").fill("many@example.com");
    await press(c.page, "Email me a code");
    await reads(c.page, i < 3 ? "a code is on its way" : "Too many tries.");
  }
  await shot(c.page, "8-too-many");
  // The last code can still be live, so the page keeps a field for it.
  let posts = 0;
  c.page.on("request", (r) => { if (r.method() === "POST") posts += 1; });
  await press(c.page, "I have a code");
  await c.page.getByLabel("Code").waitFor();
  await c.page.waitForTimeout(300);
  assert.equal(posts, 0, "\"I have a code\" sends nothing");
  assert.equal(await c.page.getByText("a code is on its way").count(), 0);
  await shot(c.page, "11-have-a-code");
  step(8, "the fourth code in one hour is refused, and a code from before still has its field");

  // ── A browser with no passkeys ──
  const old = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  await old.addInitScript(() => { delete window.PublicKeyCredential; });
  const page = await old.newPage();
  await page.goto(`${BASE}/login`, { waitUntil: "networkidle" });
  await reads(page, "This browser cannot use passkeys.");
  assert(await page.getByRole("button", { name: "Sign in with a passkey" }).isDisabled());
  assert.equal(await page.getByRole("link", { name: "Use a code" }).count(), 0);
  await shot(page, "3-no-support");
  step(9, "a browser with no passkeys says so");

  // ── The own passkeys, and a sign-in that is too old for them (part 2) ──
  // Only the database can make a session old in a test. It is the one of this stack.
  const age = () => execFileSync("docker", ["exec", `${state.NAME}-pg`, "psql", "-X", "-q", "-U", "acb", "-d", "console_dev",
    "-c", "UPDATE operator_session SET issued_at = issued_at - interval '11 minutes'"]);
  const rows = () => a.page.getByRole("table", { name: "Your passkeys" }).locator("tbody tr").count();
  const until = async (n) => { for (let i = 0; i < 60 && (await rows()) !== n; i += 1) await a.page.waitForTimeout(250); assert.equal(await rows(), n); };
  const front = await a.page.goto(BASE, { waitUntil: "networkidle" });
  assert.equal(front.headers()["content-security-policy"], "frame-ancestors 'none'");
  await a.page.getByRole("button", { name: "Your passkeys" }).click();
  await until(1);
  await a.page.getByRole("button", { name: /^Remove .*Your last passkey stays/ }).waitFor();
  await shot(a.page, "12-one-passkey");
  // This device holds a passkey already. The browser refuses a second one in it.
  await press(a.page, "Add a passkey");
  await reads(a.page, "This device has your passkey already.");
  await a.cdp.send("WebAuthn.clearCredentials", { authenticatorId: a.id });
  await press(a.page, "Add a passkey");
  await until(2);
  assert.equal(await a.page.getByRole("cell", { name: "Chrome on Linux", exact: true }).count(), 2);
  await shot(a.page, "13-two-passkeys");
  step(10, "one more passkey, and the last one has no removal");

  age();
  await a.page.getByRole("button", { name: /^Remove / }).first().click();
  await shot(a.page, "14-remove");
  await press(a.page, "Remove");
  await reads(a.page, "Confirm that it is you.");
  await shot(a.page, "15-confirm");
  assert.equal(await rows(), 2);
  await press(a.page, "Use your passkey");
  await until(1);
  step(11, "an old sign-in asks for the passkey, and then the removal goes on");

  // ── The reset of a person who lost the device ──
  await b.page.goto(BASE, { waitUntil: "networkidle" });
  await a.page.goto(`${BASE}/team/staff`, { waitUntil: "networkidle" });
  await shot(a.page, "16-staff");
  await a.page.getByRole("button", { name: `Reset passkeys, ${second}` }).click();
  await a.page.getByLabel("Reason").fill("The phone is lost");
  await shot(a.page, "17-reset");
  await a.page.getByRole("button", { name: "Reset passkeys", exact: true }).click();
  await a.page.locator("tr", { hasText: second }).getByText("Set-up open until").waitFor({ timeout: 20_000 });
  await shot(a.page, "18-after-reset");
  assert.equal(await b.page.evaluate(async () => (await fetch("/api/operator/orgs")).status), 401);
  await b.page.goto(`${BASE}/login`, { waitUntil: "networkidle" });
  await press(b.page, "Sign in with a passkey");
  await reads(b.page, "That passkey did not work.");
  const again = await device();
  await firstTime(again, second);
  await press(again.page, "Set up a passkey");
  await home(again.page);
  step(12, "a reset ends the session and the passkey, and a code sets up a new one");

  assert.deepEqual(faults, []);
  console.log("The walk passed.");
} finally {
  await browser.close();
}
