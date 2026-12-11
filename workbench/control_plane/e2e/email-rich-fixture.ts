/**
 * Helpers of the rich editing of a chat email card (task 5909, PR 2). The two
 * card specs (`email-redraft.spec.ts` for a New email card and
 * `email-chat-reply.spec.ts` for a Reply card) share them.
 */
import { expect, type Locator, type Page } from "@playwright/test";

/** A formatted mail: bold, a plain line, a list and a last line. It survives. */
export const RICH = "**Hi** Kim,\n\nPlease read the plan before Friday.\n\n- rates\n- dates\n\nThanks";
/** The third line of the mail, the one that the tests edit. */
export const RICH_LINE = "Please read the plan before Friday.";

/** The rich editor of a card, shown once: no second copy, no text box. */
export async function richEditor(scope: Page | Locator, name: string): Promise<Locator> {
  const body = scope.locator("[data-mail-body]").first();
  await body.waitFor();
  const editor = body.locator("[data-mail-rich]");
  await expect(editor).toBeVisible({ timeout: 20_000 });
  await expect(editor).toHaveAttribute("aria-label", name);
  await expect(body.locator('[role="textbox"]')).toHaveCount(1);
  await expect(body.locator("textarea")).toHaveCount(0);
  await expect(body.locator("[data-mail-preview]")).toHaveCount(0);
  // Bold reads as bold, a list as a list, and the type is the app's own.
  await expect(editor.locator("strong").first()).toHaveText("Hi");
  await expect(editor.locator("li")).toHaveCount(2);
  expect(await editor.evaluate((el) => getComputedStyle(el).fontFamily)).not.toMatch(/mono/i);
  return editor;
}

/** The centre of the first place where `word` shows in `editor`. */
export async function wordCentre(editor: Locator, word: string): Promise<{ x: number; y: number }> {
  const at = await editor.evaluate((el, w) => {
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      const i = (n.textContent ?? "").indexOf(w);
      if (i < 0) continue;
      const r = document.createRange();
      r.setStart(n, i);
      r.setEnd(n, i + w.length);
      const b = r.getBoundingClientRect();
      return { x: b.x + b.width / 2, y: b.y + b.height / 2 };
    }
    return null;
  }, word);
  if (!at) throw new Error(`no "${word}" in the editor`);
  return at;
}

/**
 * Click in the middle of `word` and type `key`. The toolbar shows with the
 * focus. Returns the text that Send must carry: `RICH` with `key` at the
 * place of the cursor, and every other byte as it was.
 */
export async function typeInWord(page: Page, body: Locator, editor: Locator, word: string, key: string): Promise<string> {
  const bar = body.getByRole("toolbar", { name: "Format the text" });
  await expect(bar).toBeHidden();
  const at = await wordCentre(editor, word);
  await page.mouse.click(at.x, at.y);
  await expect(bar).toBeVisible();
  const offset = await editor.evaluate(() => getSelection()?.anchorOffset ?? -1);
  expect(offset).toBeGreaterThan(RICH_LINE.indexOf(word));
  expect(offset).toBeLessThan(RICH_LINE.indexOf(word) + word.length);
  await page.keyboard.type(key);
  return RICH.replace(RICH_LINE, RICH_LINE.slice(0, offset) + key + RICH_LINE.slice(offset));
}
