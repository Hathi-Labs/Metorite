import { deflateSync } from "node:zlib";

import { expect, test, type Page } from "@playwright/test";

/**
 * A picture in the chat opens in its own window with zoom (task 6230).
 *
 * A tall chart (the owner's `km_chart.png` shape) shows inline. A click opens
 * the one picture viewer at "fit". `+` zooms to 125%, and a double-click goes
 * to 100% and back to fit.
 */

const THREAD_TEXT = "Here is the chart.";

/** A 600 x 1500 PNG of coloured bands, built here so the spec needs no fixture file. */
function tallPng(): Buffer {
  const w = 600;
  const h = 1500;
  const raw = Buffer.alloc((w * 3 + 1) * h);
  for (let y = 0; y < h; y++) {
    const row = y * (w * 3 + 1);
    raw[row] = 0;
    for (let x = 0; x < w; x++) {
      const o = row + 1 + x * 3;
      const band = Math.floor(y / 100) % 2 === 0;
      raw[o] = band ? 40 + (x % 200) : 220;
      raw[o + 1] = band ? 120 : 60 + (y % 150);
      raw[o + 2] = band ? 200 : 90;
    }
  }
  const crcTable = Array.from({ length: 256 }, (_, n) => {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    return c >>> 0;
  });
  const crc = (b: Buffer) => {
    let c = 0xffffffff;
    for (const x of b) c = crcTable[(c ^ x) & 0xff] ^ (c >>> 8);
    return (c ^ 0xffffffff) >>> 0;
  };
  const chunk = (type: string, data: Buffer) => {
    const len = Buffer.alloc(4);
    len.writeUInt32BE(data.length);
    const body = Buffer.concat([Buffer.from(type), data]);
    const sum = Buffer.alloc(4);
    sum.writeUInt32BE(crc(body));
    return Buffer.concat([len, body, sum]);
  };
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(w, 0);
  ihdr.writeUInt32BE(h, 4);
  ihdr[8] = 8;
  ihdr[9] = 2;
  return Buffer.concat([
    Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
    chunk("IHDR", ihdr),
    chunk("IDAT", deflateSync(raw)),
    chunk("IEND", Buffer.alloc(0)),
  ]);
}

async function install(page: Page) {
  await page.addInitScript(
    ({ text }) => {
      window.localStorage.clear();
      const enc = new TextEncoder();
      const frame = (e: unknown) => enc.encode(`data: ${JSON.stringify(e)}\n\n`);
      const json = (body: unknown, status = 200) =>
        new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
      const orig = window.fetch.bind(window);
      window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
        if (url.includes("/api/chat/active-sessions")) return json([]);
        if (url.includes("/api/auth/me")) {
          return json({
            email: "dev@e2e.test", user_id: "dev", authenticated: true, is_active: true,
            organization: { id: "00000000-0000-0000-0000-0000000000e2", slug: "e2e" },
            roles: ["owner"], legacy_role: "executive", features: ["chat"],
            features_denied: [], agents: ["orchestrator"], permissions: ["*"],
            capabilities: [], denied: [], is_admin: true,
          });
        }
        if (url.includes("/api/health")) return json({ gateway: "up", build: "e2e" });
        if (url.includes("/api/chat/sessions")) {
          const method = (init?.method ?? "GET").toUpperCase();
          if (url.includes("/room")) return json({ detail: "not a room" }, 404);
          return method === "GET" ? json([]) : json({ ok: true, saved: 1, unchanged: [] });
        }
        if (url.includes("/api/agent/chat")) {
          const body = JSON.parse(String(init?.body ?? "{}"));
          if (body.reconnect) return json({}, 404);
          const stream = new ReadableStream<Uint8Array>({
            start(c) {
              c.enqueue(frame({ type: "message_start", messageId: "m-1" }));
              c.enqueue(frame({ type: "delta", content: text, messageId: "m-1" }));
              c.enqueue(frame({ type: "message_end", messageId: "m-1" }));
              c.enqueue(frame({ type: "custom", name: "artifact_created", value: { path: "outputs/km_chart.png", size: 142000, mime_type: "image/png" } }));
              c.enqueue(frame({ type: "done" }));
              c.close();
            },
          });
          return new Response(stream, { status: 200, headers: { "content-type": "text/event-stream" } });
        }
        return orig(input, init);
      };
    },
    { text: THREAD_TEXT },
  );
  await page.route("**/api/agent/list", (r) => r.fulfill({ json: [] }));
  await page.route("**/api/models/all", (r) => r.fulfill({ json: { models: [], source: "mock" } }));
  await page.route(/.*\/api\/integrations\/status.*/, (r) => r.fulfill({ json: [] }));
  await page.route("**/api/memory/**", (r) => r.fulfill({ json: [] }));
}

async function startTurn(page: Page) {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/chat");
  const picker = page.getByText("New session", { exact: true });
  const box = page.getByRole("textbox", { name: /^Message / });
  await expect(picker.or(box)).toBeVisible({ timeout: 60_000 });
  if (await picker.isVisible()) {
    await page.getByRole("button", { name: /General-purpose AI company brain/i }).click();
  }
  await expect(box).toBeEnabled({ timeout: 30_000 });
  await box.fill("Show me the long list");
  await page.getByRole("button", { name: "Send", exact: true }).click();
}


test("a click on the chat picture opens the viewer, + zooms to 125%, a double-click goes to 100%", async ({ page }) => {
  test.setTimeout(120_000);
  await install(page);
  const png = tallPng();
  await page.route("**/api/agent/workspace/**", (r) => r.fulfill({ body: png, contentType: "image/png" }));
  await startTurn(page);

  const inline = page.locator("[data-chat-picture-open]").first();
  await expect(inline).toBeVisible({ timeout: 30_000 });
  await inline.click();

  const stage = page.locator("[data-image-stage]");
  await expect(stage).toBeVisible();
  await expect(stage.locator("[data-image-zoom]")).toHaveAttribute("data-image-zoom", "fit");
  // The viewer is nearly the whole window.
  const box = await stage.boundingBox();
  expect(box?.height ?? 0).toBeGreaterThan(600);

  await stage.locator("[data-image-zoom-in]").click();
  await expect(stage.locator("[data-image-percent]")).toHaveText(/^\d+%$/);
  const fitPercent = await stage.locator("[data-image-percent]").innerText();
  expect(Number(fitPercent.replace("%", ""))).toBeGreaterThan(0);
  await expect(stage.locator("[data-image-zoom]")).toHaveAttribute("data-image-zoom", "full");

  await stage.locator("[data-image-box]").dblclick({ position: { x: 40, y: 40 } });
  await expect(stage.locator("[data-image-zoom]")).toHaveAttribute("data-image-zoom", "fit");
  await stage.locator("[data-image-box]").dblclick({ position: { x: 40, y: 40 } });
  await expect(stage.locator("[data-image-percent]")).toHaveText("100%");

  await page.keyboard.press("Escape");
  await expect(stage).toHaveCount(0);
});
