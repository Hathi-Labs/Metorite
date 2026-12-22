/**
 * The whole path of a member file upload in an AI Studio app, on a REAL local stack (STU-FILE slice 10, task 5778).
 *
 * Nothing is stubbed. The test makes a Studio app through the web app's own API: one object with two file fields, a
 * code screen that uses the kit parts `FileField` and `FileView`, and a published version. Then it opens the app as
 * the member of the stack. It picks a real PNG with a GPS tag and a real PDF through the parent picker, saves the
 * record, and approves the card. After a reload it reads both files back: the PNG as a thumbnail, with no GPS tag in
 * its stored bytes, and the PDF through Download, with the sha256 of its stored row. A PDF of 9.9 MB goes the same
 * way. The stack signs in one member, so the author of the app and the member who reads it are the same person.
 *
 * Run it against a stack with the object store and the Studio switches:
 *   bash scripts/dev_up.sh --profile studio --files
 *   E2E_APP_URL=http://localhost:<web port> npx playwright test -c playwright.devup.config.ts
 *
 * Advisory (R7): CI runs no stack. Each test skips when E2E_APP_URL is not set, so the default config skips it too.
 * The CI fences of the GPS rule are `test_studio_capture_image.py` and `test_studio_file_upload.py`.
 */
import { execFileSync } from "node:child_process";
import { createHash, randomBytes } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";

import { expect, test, type Frame, type Page } from "@playwright/test";

const APP = (process.env.E2E_APP_URL ?? "").replace("://127.0.0.1", "://localhost").replace(/\/+$/, "");
const REPO = path.resolve(__dirname, "..", "..", "..");
const TAG = randomBytes(3).toString("hex");

test.skip(!APP, "set E2E_APP_URL to the app of a dev_up stack with --files (see the header of this file)");
test.describe.configure({ mode: "serial", timeout: 300_000 });

// ── The app ──────────────────────────────────────────────────────────────────

const MANIFEST = {
  studio: 1,
  id: `expense-files-${TAG}`,
  name: `Expense files ${TAG}`,
  purpose: "Keep the receipt and the proof of each expense.",
  objects: [{
    name: "expense", label: "Expense",
    fields: [
      { key: "title", type: "text", label: "Title" },
      { key: "receipt", type: "file", label: "Receipt" },
      { key: "proof", type: "file", label: "Proof" },
    ],
  }],
  actions: [
    { id: "find", uses: "object:expense.list" },
    { id: "add", uses: "object:expense.create" },
  ],
  views: [{ id: "main", block: "code", screen: "expense" }],
};

/** The screen: a form with two FileFields and Save, then each saved record with a FileView for each file. */
const SCREEN = `import { useEffect, useState } from "react";
import { Button, FileField, FileView, Input } from "@cc/ui/blocks";
import type { Row, StudioDataDoor } from "@cc/ui/blocks";

type Ref = { id: string } | null;

/** The value of a file field, as the kit parts take it. */
function refOf(v: unknown): Ref {
  const one = Array.isArray(v) ? v[0] : v;
  if (one && typeof one === "object" && typeof (one as { id?: unknown }).id === "string") return { id: (one as { id: string }).id };
  return null;
}

export default function Screen({ door }: { door: StudioDataDoor }) {
  const [rows, setRows] = useState<Row[]>([]);
  const [title, setTitle] = useState("");
  const [receipt, setReceipt] = useState<Ref>(null);
  const [proof, setProof] = useState<Ref>(null);
  const [out, setOut] = useState("idle");
  const load = () => door.read({ action: "object:expense.list", args: { limit: 100 } }).then(setRows, (e: Error) => setOut("read " + e.message));
  useEffect(() => { void load(); }, []);
  const save = () => {
    setOut("saving");
    door.run("object:expense.create", { data: { title, receipt, proof } }).then(
      (r) => { setOut(r.ok ? "saved" : "refused " + (r.message ?? "")); if (r.ok) void load(); },
      (e: Error) => setOut("error " + e.message),
    );
  };
  return (
    <div className="flex flex-col gap-3 p-4">
      <Input data-title="" value={title} placeholder="Title" onChange={(e) => setTitle(e.target.value)} />
      <div data-field="receipt"><FileField door={door} object="expense" field="receipt" value={receipt} onChange={setReceipt} accept="image/*" label="Receipt" /></div>
      <div data-field="proof"><FileField door={door} object="expense" field="proof" value={proof} onChange={setProof} accept=".pdf" label="Proof" /></div>
      <Button data-save="" onClick={save}>Save</Button>
      <p data-out={out}>{out}</p>
      {rows.map((r) => (
        <div key={String(r.id)} data-row={String(r.title ?? "")} data-record={String(r.id)} className="flex flex-col gap-2 rounded border p-2">
          <span>{String(r.title ?? "")}</span>
          {refOf(r.receipt) ? <div data-view="receipt"><FileView door={door} object="expense" record={String(r.id)} field="receipt" value={refOf(r.receipt)} /></div> : null}
          {refOf(r.proof) ? <div data-view="proof"><FileView door={door} object="expense" record={String(r.id)} field="proof" value={refOf(r.proof)} /></div> : null}
        </div>
      ))}
    </div>
  );
}
`;

// ── The files ────────────────────────────────────────────────────────────────

/** One PNG chunk, with its CRC over the type and the data. */
function chunk(type: string, data: Buffer): Buffer {
  const head = Buffer.alloc(4);
  head.writeUInt32BE(data.length);
  const body = Buffer.concat([Buffer.from(type, "latin1"), data]);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(zlib.crc32(body) >>> 0);
  return Buffer.concat([head, body, crc]);
}

/** A big-endian TIFF block whose GPS IFD holds GPSLatitudeRef "N" and GPSLatitude 12/1, 58/1, 3456/100. */
function gpsTiff(): Buffer {
  const b = Buffer.alloc(80);
  b.write("MM", 0, "latin1"); b.writeUInt16BE(42, 2); b.writeUInt32BE(8, 4);
  b.writeUInt16BE(1, 8); // IFD0: one entry, GPSInfo
  b.writeUInt16BE(0x8825, 10); b.writeUInt16BE(4, 12); b.writeUInt32BE(1, 14); b.writeUInt32BE(26, 18);
  b.writeUInt32BE(0, 22);
  b.writeUInt16BE(2, 26); // the GPS IFD: two entries
  b.writeUInt16BE(0x0001, 28); b.writeUInt16BE(2, 30); b.writeUInt32BE(2, 32); b.write("N\0", 36, "latin1");
  b.writeUInt16BE(0x0002, 40); b.writeUInt16BE(5, 42); b.writeUInt32BE(3, 44); b.writeUInt32BE(56, 48);
  b.writeUInt32BE(0, 52);
  [[12, 1], [58, 1], [3456, 100]].forEach(([n, d], i) => { b.writeUInt32BE(n, 56 + i * 8); b.writeUInt32BE(d, 60 + i * 8); });
  return b;
}
/** The latitude seconds of the tag, 3456/100, as they sit in the block. Stored bytes must not hold them. */
const GPS_MARK = Buffer.from([0, 0, 0x0d, 0x80, 0, 0, 0, 0x64]);

/** A real PNG of 800 x 600 that the page draws, with an eXIf chunk that holds a GPS tag, before IEND. */
async function pngWithGps(page: Page): Promise<Buffer> {
  const plain = await page.evaluate(async () => {
    const c = new OffscreenCanvas(800, 600);
    const ctx = c.getContext("2d") as OffscreenCanvasRenderingContext2D;
    ctx.fillStyle = "#2f855a"; ctx.fillRect(0, 0, 800, 600);
    ctx.fillStyle = "#f6e05e"; ctx.fillRect(120, 90, 360, 260);
    ctx.fillStyle = "#1a202c"; ctx.font = "48px sans-serif"; ctx.fillText("Taxi receipt", 160, 470);
    const blob = await c.convertToBlob({ type: "image/png" });
    return Array.from(new Uint8Array(await blob.arrayBuffer()));
  });
  const png = Buffer.from(plain);
  const iend = png.length - 12;
  expect(png.subarray(iend + 4, iend + 8).toString("latin1")).toBe("IEND");
  return Buffer.concat([png.subarray(0, iend), chunk("eXIf", gpsTiff()), png.subarray(iend)]);
}

/** A real PDF of one page with a line of text. *padTo* adds a binary stream, so the file has that many bytes. */
function pdf(text: string, padTo = 0): Buffer {
  const objs: Buffer[] = [];
  const content = `BT /F1 24 Tf 72 720 Td (${text}) Tj ET`;
  objs.push(Buffer.from("<< /Type /Catalog /Pages 2 0 R >>", "latin1"));
  objs.push(Buffer.from("<< /Type /Pages /Kids [3 0 R] /Count 1 >>", "latin1"));
  objs.push(Buffer.from("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>", "latin1"));
  objs.push(Buffer.from(`<< /Length ${content.length} >>\nstream\n${content}\nendstream`, "latin1"));
  objs.push(Buffer.from("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>", "latin1"));
  const build = (pad: number): Buffer => {
    const all = [...objs];
    if (pad > 0) all.push(Buffer.concat([Buffer.from(`<< /Length ${pad} >>\nstream\n`, "latin1"), randomBytes(pad), Buffer.from("\nendstream", "latin1")]));
    const parts: Buffer[] = [Buffer.from("%PDF-1.4\n%\xe2\xe3\xcf\xd3\n", "latin1")];
    const offsets: number[] = [];
    let at = parts[0].length;
    all.forEach((o, i) => {
      const piece = Buffer.concat([Buffer.from(`${i + 1} 0 obj\n`, "latin1"), o, Buffer.from("\nendobj\n", "latin1")]);
      offsets.push(at); parts.push(piece); at += piece.length;
    });
    const xref = [`xref\n0 ${all.length + 1}\n0000000000 65535 f \n`, ...offsets.map((o) => `${String(o).padStart(10, "0")} 00000 n \n`)].join("");
    parts.push(Buffer.from(`${xref}trailer\n<< /Size ${all.length + 1} /Root 1 0 R >>\nstartxref\n${at}\n%%EOF\n`, "latin1"));
    return Buffer.concat(parts);
  };
  if (padTo <= 0) return build(0);
  // The stream length changes the digits of the xref, so two passes find the size that ends at padTo.
  let pad = padTo - build(0).length - 64;
  for (let i = 0; i < 4; i += 1) pad += padTo - build(pad).length;
  const out = build(pad);
  expect(out.length).toBe(padTo);
  return out;
}

const sha256 = (b: Buffer): string => createHash("sha256").update(b).digest("hex");

// ── The stack ────────────────────────────────────────────────────────────────

/** One row of SQL on the database of this stack, as the owner (`dev_up.sh --psql` does the same). */
function sql(query: string): string[][] {
  const state = fs.readFileSync(path.join(REPO, ".dev_up", "state"), "utf-8");
  const name = /^NAME=(.+)$/m.exec(state)?.[1]?.trim();
  if (!name) throw new Error("no NAME in .dev_up/state: start the stack in this worktree");
  const out = execFileSync("docker", ["exec", "-i", `${name}-pg`, "psql", "-X", "-q", "-U", "acb", "-d", "acb_dev", "-tA", "-F", "|", "-c", query],
    { encoding: "utf-8", timeout: 30_000 });
  return out.split(/\r?\n/).filter(Boolean).map((l) => l.split("|"));
}

let pkg = "";

test.beforeAll(async ({ request }) => {
  const made = await request.post(`${APP}/api/studio/packages`, { data: MANIFEST, timeout: 240_000 });
  expect(made.status(), await made.text()).toBeLessThan(300);
  pkg = String((await made.json()).package.id);
  const files = await request.put(`${APP}/api/studio/packages/${pkg}/files`, { data: { "screens/expense.tsx": SCREEN } });
  expect(files.status(), await files.text()).toBeLessThan(300);
  // A publish names the hash of the draft files that it publishes (G16a), or it refuses with draft_changed.
  const filesHash = String((await files.json()).draft_files_sha256);
  const published = await request.post(`${APP}/api/studio/packages/${pkg}/versions`, { data: { files_based_on: filesHash } });
  expect(published.status(), await published.text()).toBeLessThan(300);
});

const handled = new WeakSet<Page>();

async function openApp(page: Page): Promise<Frame> {
  // A new member of the stack gets the first-run question of the sidebar. It covers the page, so skip it.
  if (!handled.has(page)) {
    handled.add(page);
    await page.addLocatorHandler(page.getByRole("button", { name: "Skip for now" }), (b) => b.click());
  }
  await page.goto(`${APP}/studio/package-preview?pkg=${pkg}`);
  const handle = await page.locator("[data-code-screen-cell] iframe").elementHandle({ timeout: 180_000 });
  const frame = await handle?.contentFrame();
  if (!frame) throw new Error("the code screen has no frame");
  await expect(frame.locator("[data-save]")).toBeVisible({ timeout: 120_000 });
  return frame;
}

/** A click on "Choose a file" in the frame opens the picker of the PARENT. The upload ends when the part says Replace. */
async function pick(page: Page, frame: Frame, field: string, file: { name: string; mimeType: string; buffer: Buffer }): Promise<void> {
  const chooser = page.waitForEvent("filechooser", { timeout: 20_000 });
  await frame.locator(`[data-field="${field}"] button`, { hasText: "Choose a file" }).click();
  const got = await chooser;
  expect(await got.element().evaluate((el) => (el as Element).hasAttribute("data-screen-pick-input"))).toBe(true);
  await got.setFiles(file);
  await expect(frame.locator(`[data-field="${field}"] button`, { hasText: "Replace" })).toBeVisible({ timeout: 120_000 });
}

/** Save, then Approve on the card under the frame. The card ignores a click for its first 400 ms. */
async function saveAndApprove(page: Page, frame: Frame): Promise<void> {
  await frame.locator("[data-save]").click();
  const approve = page.locator("[data-screen-ask] [data-app-request-approve]");
  await expect(approve).toBeVisible({ timeout: 60_000 });
  // The card names each file by its name, and never by its id (slice 9). Its target line names the package.
  const card = (await page.locator("[data-screen-ask]").innerText()).split(pkg).join("");
  expect(card).not.toMatch(/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-/);
  await expect(approve).not.toHaveAttribute("aria-disabled", "true", { timeout: 5_000 });
  await approve.click();
  await expect(frame.locator("[data-out]")).toHaveAttribute("data-out", "saved", { timeout: 120_000 });
}

/** The stored file rows of one record: field, id, mime, size and sha256. */
function rowsOf(record: string): Record<string, { id: string; mime: string; size: number; sha: string; key: string }> {
  const out: Record<string, { id: string; mime: string; size: number; sha: string; key: string }> = {};
  for (const [field, id, mime, size, sha, key] of sql(
    `SELECT field_key, id, mime, size_bytes, sha256, object_key FROM studio_record_files WHERE record_id = '${record}' AND released_at IS NULL`,
  )) out[field] = { id, mime, size: Number(size), sha, key };
  return out;
}

test("a PNG with a GPS tag and a PDF go through the parent picker and the card, and read back after a reload", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  let frame = await openApp(page);
  const png = await pngWithGps(page);
  expect(png.includes(Buffer.from("eXIf", "latin1")) && png.includes(GPS_MARK)).toBe(true);
  const proof = pdf(`Proof of delivery ${TAG}`);
  const title = `Taxi ${TAG}`;

  await frame.locator("[data-title]").fill(title);
  await pick(page, frame, "receipt", { name: "taxi-receipt.png", mimeType: "image/png", buffer: png });
  await pick(page, frame, "proof", { name: "proof.pdf", mimeType: "application/pdf", buffer: proof });
  await saveAndApprove(page, frame);

  // A reload reads the record from the database, not from the memory of the page.
  await page.reload();
  frame = await openApp(page);
  const row = frame.locator(`[data-row="${title}"]`);
  await expect(row).toBeVisible({ timeout: 60_000 });
  const record = (await row.getAttribute("data-record")) ?? "";
  const stored = rowsOf(record);
  expect(Object.keys(stored).sort()).toEqual(["proof", "receipt"]);

  // The PNG: a thumbnail in the frame, drawn from the stored bytes.
  const img = row.locator('[data-view="receipt"] img');
  await expect(img).toBeVisible({ timeout: 60_000 });
  await expect.poll(() => img.evaluate((el) => (el as HTMLImageElement).naturalWidth), { timeout: 30_000 }).toBeGreaterThan(0);

  // Its stored bytes: an image that the encoder wrote again, with no metadata block and no GPS value.
  const served = await page.request.get(`${APP}/api/studio/packages/${pkg}/objects/expense/records/${record}/files/${stored.receipt.id}`);
  expect(served.status()).toBe(200);
  expect(served.headers()["content-disposition"] ?? "").toMatch(/^attachment/);
  const bytes = Buffer.from(await served.body());
  expect(sha256(bytes)).toBe(stored.receipt.sha);
  expect(stored.receipt.mime).toMatch(/^image\/(png|jpeg)$/);
  expect(stored.receipt.key.startsWith(`${sql("SELECT organization_id FROM studio_record_files WHERE id = '" + stored.receipt.id + "'")[0][0]}/`)).toBe(true);
  for (const mark of [Buffer.from("eXIf", "latin1"), Buffer.from("Exif\0\0", "latin1"), Buffer.from("MM\0*", "latin1"), Buffer.from("II*\0", "latin1"), GPS_MARK]) {
    expect(bytes.includes(mark), `the stored image holds ${JSON.stringify(mark.toString("latin1"))}`).toBe(false);
  }

  // The PDF: Download in the frame saves the file, with the sha256 of its stored row.
  const download = page.waitForEvent("download", { timeout: 60_000 });
  await row.locator('[data-view="proof"] button', { hasText: "Download" }).click();
  const saved = await download;
  const file = fs.readFileSync((await saved.path()) ?? "");
  expect(sha256(file)).toBe(stored.proof.sha);
  expect(sha256(file)).toBe(sha256(proof));
  expect(stored.proof).toMatchObject({ mime: "application/pdf", size: proof.length });
  expect(errors).toEqual([]);
});

test("a PDF of 9.9 MB passes from the picker to the store", async ({ page }) => {
  const frame = await openApp(page);
  const big = pdf(`Big proof ${TAG}`, 9_900_000);
  const title = `Big ${TAG}`;
  await frame.locator("[data-title]").fill(title);
  await pick(page, frame, "proof", { name: "big-proof.pdf", mimeType: "application/pdf", buffer: big });
  await saveAndApprove(page, frame);
  const row = frame.locator(`[data-row="${title}"]`);
  await expect(row).toBeVisible({ timeout: 60_000 });
  const stored = rowsOf((await row.getAttribute("data-record")) ?? "");
  expect(stored.proof).toMatchObject({ mime: "application/pdf", size: 9_900_000, sha: sha256(big) });
});
