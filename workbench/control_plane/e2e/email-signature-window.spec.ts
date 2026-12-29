import { expect, test, type Page, type Route } from "@playwright/test";

/**
 * WS-17 SG-3b (`email_app_master_plan.md` §23.10): what the member does during a
 * wait of the signature window is never lost, and no late answer opens or closes
 * the wrong thing. `src/app/email/lib/signatureWindow.test.ts` holds each step.
 * This file proves the window itself, with a mocked API.
 * The window sends no mail.
 */

const ACCOUNT = {
  id: "7c9e6679-7425-40de-944b-e07fc1f90ae7", provider: "gmail", email_address: "ravi@example.com",
  label: "Work", unread_count: 0, sync_enabled: true, sync_status: "idle", initial_sync_done: true,
};
type Row = { mode: string; layout: string | null; fields: Record<string, unknown>; reply_mode: string };
const NO_ROW: Row = { mode: "custom", layout: null, fields: {}, reply_mode: "full" };
const SAVED: Row = {
  mode: "template", layout: "classic", reply_mode: "short",
  fields: { name: "Ravi Kumar", title: "Head of Sales" },
};

/** Opens the window. A gate that is set holds each request of its kind. */
async function openWindow(page: Page, row: Row, own = "", open = true) {
  const gates: Record<string, Promise<void> | undefined> = {};
  const puts: Row[] = [];
  const hold = (kind: "preview" | "put" | "upload") => {
    let open = () => {};
    gates[kind] = new Promise<void>((done) => { open = done; });
    return () => { gates[kind] = undefined; open(); };
  };
  const json = (r: Route, body: unknown, status = 200) =>
    r.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
  let stored = row;
  let html = own;
  let uploadFails = false;
  /** The share of the next uploads that is dark and that is clear. */
  let shares = { dark_share: 0, clear_share: 0 };
  const sent: Buffer[] = [];
  const fixes: string[] = [];
  let fixFails = false;
  let storedKind = "logo";

  // The fallback first: Playwright tries the LAST route first.
  await page.route("**/api/**", (r) => json(r, {}));
  await page.route("**/api/health", (r) => json(r, { gateway: "up" }));
  await page.route("**/api/email/**", (r) => json(r, []));
  await page.route("**/api/email/accounts", (r) => json(r, [ACCOUNT]));
  await page.route(/\/api\/email\/messages(\/facets)?\?/, (r) =>
    json(r, { emails: [], total: 0, unread: 0, labels: {}, page: 1, page_size: 50 }));
  await page.route("**/api/email/voice-profile?**", (r) => json(r, { status: "EMPTY" }));
  await page.route("**/api/people/me", (r) =>
    json(r, { state: "resolved", person: { name: "Ravi Kumar", title: "Head of Sales", phone: null, links: {} } }));
  await page.route("**/api/email/assistant/settings**", (r) => {
    if (r.request().method() === "PUT") html = JSON.parse(r.request().postData()!).signature;
    return json(r, {
      account_id: ACCOUNT.id, about: "", signature: html, signature_text: "", signature_removed: [],
      signature_texts_held: [], signature_image_upload: true, draft_confidence: "STANDARD",
      digest_frequency: "OFF", org_domains: [],
    });
  });
  await page.route("**/api/email/signature/preview", async (r) => {
    const b = JSON.parse(r.request().postData()!);
    await gates.preview;
    return json(r, { layout: b.layout, html: `<p>${b.fields.name} ${b.fields.title}</p>`, text: "" });
  });
  await page.route("**/api/email/signature/images", async (r) => {
    await gates.upload;
    if (uploadFails) return json(r, { detail: "This image is too large. Use a smaller one." }, 422);
    sent.push(r.request().postDataBuffer()!);
    const answer = { id: "i", url: `https://api.example.com/a${sent.length}.png`, width: 300, height: 120, kind: storedKind, ...shares };
    shares = { dark_share: 0, clear_share: 0 };
    return json(r, answer);
  });
  await page.route("**/api/email/signature/fix-images", async (r) => {
    fixes.push(JSON.parse(r.request().postData()!).account_id);
    if (fixFails) return json(r, { detail: "One image in your signature could not be saved." }, 400);
    html = html.replace(/data:image[^"]*/g, "https://api.example.com/fixed.png");
    return json(r, { account_id: ACCOUNT.id, signature: html, fixed: 1,
      signature_removed: [{ kind: "link", value: "http://old.example.com" }] });
  });
  await page.route("**/api/email/signature/settings**", async (r) => {
    if (r.request().method() === "PUT") {
      const body = JSON.parse(r.request().postData()!);
      puts.push(body);
      await gates.put;
      stored = body;
    }
    return json(r, { ...stored, account_id: ACCOUNT.id, image_upload: true });
  });

  await page.goto("/email");
  await page.getByText("AI Settings").first().click({ timeout: 60_000 });
  await page.getByRole("button", { name: "Advanced Settings" }).click();
  if (open) {
    await settingsCard(page, "Email signature").click();
    await expect(view(page)).toBeVisible({ timeout: 15_000 });
  }
  return {
    hold, puts, sent, fixes, failUploads: () => { uploadFails = true; },
    failFixes: (fails: boolean) => { fixFails = fails; },
    /** `kind` is the kind of the first upload of the same bytes. */
    darkLogo: (kind: "logo" | "photo" = "logo") => { shares = { dark_share: 0.9, clear_share: 0.4 }; storedKind = kind; },
  };
}

const settingsCard = (page: Page, name: string) =>
  page.getByRole("heading", { name, exact: true })
    .locator("xpath=ancestor::div[contains(@class,'justify-between')][1]").getByRole("button");
const view = (page: Page) => page.locator("[data-signature-view]");
const on = (page: Page, name: string) => expect(view(page)).toHaveAttribute("data-signature-view", name);
const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const layout = (page: Page, id: string) => page.locator(`[data-signature-layout="${id}"]`);
const title = (page: Page) => page.locator('[data-signature-field="title"]');
/** Edit of the window. The page behind it has an Edit too. */
const edit = (page: Page) => view(page).locator("button", { hasText: /^\s*Edit\s*$/ });

test("the window takes no change while the drawing loads", async ({ page }) => {
  const { hold } = await openWindow(page, SAVED);
  const answer = hold("preview");
  await button(page, "Edit as HTML").click();
  await expect(edit(page)).toBeDisabled();
  await expect(view(page)).toHaveAttribute("inert", "");
  await on(page, "saved");
  answer();
  await on(page, "html");
  await expect(page.locator(".ProseMirror")).toContainText("Head of Sales");
});

test("Edit as HTML stores the fields of the drawing, and not the open changes", async ({ page }) => {
  const { puts } = await openWindow(page, SAVED);
  await edit(page).click();
  await title(page).fill("Director");
  await button(page, "Back").click();
  await expect(page.locator("[data-signature-open-changes]")).toBeVisible();
  await button(page, "Edit as HTML").click();
  await on(page, "html");
  await button(page, "Save").click();
  await expect(view(page)).toHaveCount(0);
  expect(puts.map((p) => [p.mode, p.fields.title])).toEqual([["custom", "Head of Sales"]]);
});

test("a click in the text is no edit, and a typed letter is", async ({ page }) => {
  await openWindow(page, NO_ROW);
  await layout(page, "minimal").click();
  const redraw = async (typed: string, next: string) => {
    await button(page, "Edit as HTML").click();
    await on(page, "html");
    await page.locator(".ProseMirror p").first().click();
    await page.keyboard.type(typed);
    await button(page, "Back").click();
    await title(page).fill(next);
    await button(page, "Edit as HTML").click();
    await expect(page.locator(".ProseMirror")).toContainText(next);
  };
  await redraw("", "Director");
  await expect(page.locator("[data-signature-redrawn]")).toHaveCount(0);
  await button(page, "Back").click();
  await redraw("x", "Owner");
  await expect(page.locator("[data-signature-redrawn]")).toBeVisible();
});

test("a save of the reply choice keeps the window open for the open changes", async ({ page }) => {
  const { puts } = await openWindow(page, SAVED);
  await edit(page).click();
  await title(page).fill("Director");
  await button(page, "Back").click();
  await page.getByRole("radio", { name: "Full", exact: true }).click();
  await button(page, "Save").click();
  await expect(page.getByText("Your choice for replies is saved.")).toBeVisible();
  // The wait took the focus from Save. Without this the keyboard starts again
  // at the page behind the window.
  await expect(view(page)).toBeFocused();
  expect(puts.map((p) => [p.reply_mode, p.fields.title])).toEqual([["full", "Head of Sales"]]);
  await edit(page).click();
  await expect(title(page)).toHaveValue("Director");
});

test("a late save closes no other window", async ({ page }) => {
  const { hold, puts } = await openWindow(page, SAVED);
  const answer = hold("put");
  await page.getByRole("radio", { name: "Full", exact: true }).click();
  await button(page, "Save").click();
  await expect.poll(() => puts.length).toBe(1);
  await page.keyboard.press("Escape");
  await expect(view(page)).toHaveCount(0);
  await settingsCard(page, "Writing style").click();
  const other = page.locator("textarea").first();
  await expect(other).toBeVisible();
  const saved = page.waitForResponse(/\/signature\/settings/);
  // The page reads the signature again after the save. That read ends the wait.
  const read = page.waitForResponse(/\/assistant\/settings/);
  answer();
  await saved;
  await read;
  await expect(other).toBeVisible();
});

test("the window says why Save waits for a picture", async ({ page }) => {
  const { hold } = await openWindow(page, NO_ROW);
  await layout(page, "classic").click();
  const answer = hold("upload");
  await page.locator('[data-signature-picture] input[type="file"]').first()
    .setInputFiles({ name: "a.png", mimeType: "image/png", buffer: Buffer.from("x") });
  await title(page).fill("Director");
  await button(page, "Change layout").click();
  await layout(page, "minimal").click();
  const why = page.getByText("Your picture is still uploading.");
  await expect(why).toBeVisible();
  await expect(button(page, "Save")).toBeDisabled();
  answer();
  await expect(why).toHaveCount(0);
  await expect(button(page, "Save")).toBeEnabled();
  await expect(title(page)).toHaveValue("Director");
});

test("words typed after Use my earlier signature come back", async ({ page }) => {
  await openWindow(page, SAVED, "<p>My own words</p>");
  const editor = page.locator(".ProseMirror");
  await button(page, "Edit as HTML").click();
  await button(page, "Use my earlier signature").click();
  await expect(editor).toContainText("My own words");
  // No typed change: the next time shows the layout.
  await editor.locator("p").first().click();
  await button(page, "Back").click();
  await button(page, "Edit as HTML").click();
  await expect(editor).toContainText("Head of Sales");
  await button(page, "Use my earlier signature").click();
  await expect(editor).toContainText("My own words");
  await editor.locator("p").first().click();
  await page.keyboard.press("End");
  await page.keyboard.type(" and more");
  await button(page, "Back").click();
  await button(page, "Edit as HTML").click();
  await expect(editor).toContainText("My own words and more");
  await expect(page.locator("[data-signature-redrawn]")).toHaveCount(0);
});

test("an upload that fails with no picture row on screen shows its error", async ({ page }) => {
  const { hold, failUploads } = await openWindow(page, NO_ROW);
  await layout(page, "classic").click();
  const answer = hold("upload");
  failUploads();
  await page.locator('[data-signature-picture] input[type="file"]').first()
    .setInputFiles({ name: "a.png", mimeType: "image/png", buffer: Buffer.from("x") });
  await button(page, "Change layout").click();
  await layout(page, "minimal").click();
  await expect(page.getByText("Your picture is still uploading.")).toBeVisible();
  answer();
  await expect(page.getByRole("alert").filter({ hasText: "This image is too large. Use a smaller one." })).toBeVisible();
  await expect(button(page, "Save")).toBeEnabled();
});

// ── SG-3c: the dark logo and the picture inside an old signature ────────────

/** 60 x 24, a dark box on a clear background. */
const DARK_LOGO = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAADwAAAAYCAYAAACmwZ5SAAAANElEQVR42u3PQQ0AAAjEMCycf7HggR+kSyagVZJelqQvDwwMDAwMDAwMDAwMDAy8AUs60QDPGJYuxflk+QAAAABJRU5ErkJggg==", "base64");
const EMBEDDED = '<p>Ravi Kumar</p><img src="data:image/png;base64,AAAA">';
const pickLogo = (page: Page) => page.locator('[data-signature-picture="logo"] input[type="file"]')
  .setInputFiles({ name: "logo.png", mimeType: "image/png", buffer: DARK_LOGO });
const darkWarning = (page: Page) => page.locator("[data-signature-dark-logo]");
const embedded = (page: Page) => page.locator("[data-signature-embedded]");

test("a dark logo gets a warning, and the button puts it on white", async ({ page }) => {
  const { darkLogo, sent, puts } = await openWindow(page, NO_ROW);
  await layout(page, "classic").click();
  darkLogo();
  await pickLogo(page);
  await expect(darkWarning(page)).toContainText("It can disappear in a dark mail app.");
  await button(page, "Add a white background").click();
  await expect(darkWarning(page)).toHaveCount(0);
  expect(sent).toHaveLength(2);
  const start = sent[1].indexOf(Buffer.from([0x89, 0x50, 0x4e, 0x47]));
  const pixels = await page.evaluate(async (data) => {
    const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
    const picture = await createImageBitmap(new Blob([bytes], { type: "image/png" }));
    const canvas = document.createElement("canvas");
    [canvas.width, canvas.height] = [picture.width, picture.height];
    const draw = canvas.getContext("2d")!;
    draw.drawImage(picture, 0, 0);
    return [[picture.width, picture.height], ...[[0, 0], [30, 12]].map(([x, y]) => [...draw.getImageData(x, y, 1, 1).data])];
  }, sent[1].subarray(start).toString("base64"));
  expect(pixels).toEqual([[60, 24], [255, 255, 255, 255], [17, 17, 17, 255]]);
  await button(page, "Save").click();
  await expect(view(page)).toHaveCount(0);
  expect(puts[0].fields.logo).toEqual({ url: "https://api.example.com/a2.png", width: 300, height: 120 });
});

test("the warning goes with the logo, and a failed white keeps it", async ({ page }) => {
  const { darkLogo, failUploads } = await openWindow(page, NO_ROW);
  await layout(page, "classic").click();
  darkLogo();
  await pickLogo(page);
  await expect(darkWarning(page)).toBeVisible();
  failUploads();
  await button(page, "Add a white background").click();
  await expect(page.getByRole("alert").filter({ hasText: "This image is too large." })).toBeVisible();
  await expect(darkWarning(page)).toBeVisible();
  await button(page, "Remove").click();
  await expect(darkWarning(page)).toHaveCount(0);
  await expect(page.getByText("This image is too large.")).toHaveCount(0);
});

test("the row of the upload decides the warning, and Remove clears only its own error", async ({ page }) => {
  const { darkLogo, failUploads, hold } = await openWindow(page, NO_ROW);
  const pickPhoto = () => page.locator('[data-signature-picture="photo"] input[type="file"]')
    .setInputFiles({ name: "photo.png", mimeType: "image/png", buffer: DARK_LOGO });
  await layout(page, "classic").click();
  darkLogo("photo");
  await pickLogo(page);
  await expect(darkWarning(page)).toBeVisible();
  await button(page, "Change layout").click();
  await layout(page, "photo").click();
  darkLogo("logo");
  await pickPhoto();
  await expect(button(page, "Change the photo")).toBeEnabled();
  await expect(darkWarning(page)).toHaveCount(0);
  const answer = hold("upload");
  failUploads();
  await pickPhoto();
  await button(page, "Change layout").click();
  await layout(page, "classic").click();
  answer();
  const error = page.getByRole("alert").filter({ hasText: "Your photo did not upload." });
  await expect(error).toBeVisible();
  await button(page, "Remove").click();
  await expect(button(page, "Add a logo")).toBeVisible();
  await expect(error).toBeVisible();
});

test("Fix it repairs an old signature on the settings row", async ({ page }) => {
  const { fixes, failFixes } = await openWindow(page, NO_ROW, EMBEDDED, false);
  await expect(embedded(page)).toContainText("One image in your signature may not show in Gmail.");
  failFixes(true);
  await button(page, "Fix it").click();
  await expect(embedded(page).getByRole("alert")).toHaveText("One image in your signature could not be saved.");
  failFixes(false);
  await button(page, "Fix it").click();
  await expect(page.locator("[data-signature-fixed]")).toContainText("We removed 1 item that does not use https: http://old.example.com");
  await expect(embedded(page)).toHaveCount(0);
  expect(fixes).toEqual([ACCOUNT.id, ACCOUNT.id]);
});

test("a mailbox that uses a layout gets no warning about its old signature", async ({ page }) => {
  const read = page.waitForResponse(/\/signature\/settings/);
  await openWindow(page, SAVED, EMBEDDED, false);
  await read;
  await expect(embedded(page)).toHaveCount(0);
});

test("a window that opens during a save waits for it", async ({ page }) => {
  const { hold, puts } = await openWindow(page, SAVED);
  await edit(page).click();
  await title(page).fill("Director");
  const answer = hold("put");
  await button(page, "Save").click();
  await expect.poll(() => puts.length).toBe(1);
  await page.keyboard.press("Escape");
  await expect(view(page)).toHaveCount(0);
  await settingsCard(page, "Email signature").click();
  await expect(page.getByText("Loading your signature…")).toBeVisible();
  answer();
  await on(page, "saved");
  await edit(page).click();
  await expect(title(page)).toHaveValue("Director");
});
