/**
 * Paste between the editors of this app, and paste of a web table, in Chromium (task 7378). Each expected result is
 * the one of `main` before the paste guard: a guard must not turn a good paste into plain text.
 *
 * No app server: esbuild bundles the three extension lists into a blank page.
 */
import path from "node:path";

import { build } from "esbuild";
import { expect, test } from "@playwright/test";

const APP = path.resolve(__dirname, "..");
const ENTRY = `
  import { Editor, Extension } from "@tiptap/core";
  import { Plugin } from "@tiptap/pm/state";
  import DragHandle from "@tiptap/extension-drag-handle";
  import { writeBody } from "@/app/knowledge/lib/editor/markdown";
  import { signatureExtensions } from "@/app/email/components/SignatureEditor";
  import { knowledgeExtensions } from "@/app/knowledge/lib/editor/schema";
  import { mailExtensions } from "@/lib/mailRich";
  const LISTS = { knowledge: knowledgeExtensions, signature: signatureExtensions, mail: mailExtensions };
  const make = (name, content) =>
    new Editor({ element: document.body.appendChild(document.createElement("div")), extensions: LISTS[name](), content });
  const paste = (name, html) => {
    const to = make(name, "<p></p>");
    to.commands.focus("start");
    to.view.pasteHTML(html);
    const out = to.getHTML();
    to.destroy();
    return out;
  };
  window.pasteHtml = paste;
  // The Knowledge editor with the drag handle that its component adds.
  window.dragPage = (content) => {
    const handle = document.createElement("div");
    handle.id = "grip";
    handle.textContent = "::";
    handle.style.cssText = "width:16px;height:16px";
    const element = document.body.appendChild(document.createElement("div"));
    element.style.cssText = "margin-left:60px;width:500px";
    // It runs after the paste guard. True means that the guard gave on the slice of the drag, unchanged.
    const Spy = Extension.create({
      name: "spy",
      priority: 0.5,  // Below the guard (1). Tiptap reads 0 as the default.
      addProseMirrorPlugins: () => [new Plugin({
        props: { transformPasted: (slice, view) => { window.kept = slice === view.dragging?.slice; return slice; } },
      })],
    });
    const editor = new Editor({
      element, content, extensions: [...knowledgeExtensions(), DragHandle.configure({ render: () => handle }), Spy],
    });
    window.saved = () => writeBody(editor.getJSON());
    window.editorState = () => ({ dragging: Boolean(editor.view.dragging), html: editor.getHTML() });
    window.pasteHere = (html) => { editor.commands.focus("end"); editor.view.pasteHTML(html); };
  };
  // A copy of the letters "lph" of one list item, as Ctrl+C writes it.
  window.copyPart = (from, html, to) => {
    const source = make(from, html);
    let at = -1;
    source.state.doc.descendants((node, pos) => { if (at < 0 && node.isText) at = pos + node.text.indexOf("lph"); });
    source.commands.setTextSelection({ from: at, to: at + 3 });
    const copied = source.view.serializeForClipboard(source.state.selection.content()).dom.innerHTML;
    source.destroy();
    return paste(to, copied);
  };
`;

let script = "";
test.beforeAll(async () => {
  const out = await build({
    stdin: { contents: ENTRY, resolveDir: APP, loader: "js" },
    bundle: true, write: false, format: "iife", platform: "browser", jsx: "automatic",
    tsconfig: path.join(APP, "tsconfig.json"), loader: { ".css": "empty" },
    define: { "process.env.NODE_ENV": '"production"', "process.env": "{}" },
    logLevel: "silent",
  });
  script = out.outputFiles[0].text;
});

type Harness = {
  dragPage: (content: object) => void;
  saved: () => string;
  editorState: () => { dragging: boolean; html: string };
  pasteHere: (html: string) => void;
  pasteHtml: (to: string, html: string) => string;
  copyPart: (from: string, html: string, to: string) => string;
};

test.beforeEach(async ({ page }) => {
  await page.setContent("<!doctype html><body></body>");
  await page.addScriptTag({ content: script });
});

const BULLETS = "<ul><li><p>alpha</p></li><li><p>beta</p></li></ul>";
const FROM_THREE = '<ol start="3"><li><p>alpha</p></li><li><p>beta</p></li></ol>';

for (const from of ["knowledge", "signature", "mail"]) {
  for (const to of ["knowledge", "signature", "mail"]) {
    test(`a part of one list item keeps its list, ${from} to ${to}`, async ({ page }) => {
      const [bullets, ordered] = await page.evaluate(([f, t, a, b]) => {
        const h = window as unknown as Harness;
        return [h.copyPart(f, a, t), h.copyPart(f, b, t)];
      }, [from, to, BULLETS, FROM_THREE]);
      expect(bullets).toMatch(/^<ul[^>]*><li[^>]*><p[^>]*>lph<\/p><\/li><\/ul>/);
      expect(ordered).toMatch(/^<ol[^>]*start="3"[^>]*><li[^>]*><p[^>]*>lph<\/p><\/li><\/ol>/);
    });
  }
}

for (const to of ["knowledge", "signature"]) {
  for (const spans of ['colspan="100%"', 'colspan=""', 'colspan="2px"', 'rowspan="x"']) {
    test(`a web table with ${spans} keeps its format in ${to}`, async ({ page }) => {
      const html = `<table><tbody><tr><td ${spans}><p><strong>a</strong></p></td></tr><tr><td><p><em>b</em></p></td></tr></tbody></table>`;
      const out = await page.evaluate(([t, h]) => (window as unknown as Harness).pasteHtml(t, h), [to, html]);
      expect(out).toContain("<table");
      expect(out).toContain("<strong>a</strong>");
      expect(out).toContain("<em>b</em>");
    });
  }
}

test("a drag of a code block with the handle keeps its language on save", async ({ page }) => {
  const code = { type: "codeBlock", attrs: { language: 'js title="a"' }, content: [{ type: "text", text: "code" }] };
  const words = (text: string) => ({ type: "paragraph", content: [{ type: "text", text }] });
  await page.evaluate((doc) => (window as unknown as Harness).dragPage(doc), { type: "doc", content: [code, words("middle"), words("last")] });
  await page.locator(".ProseMirror pre").hover();
  await page.locator("#grip").dragTo(page.locator(".ProseMirror p", { hasText: "last" }), { targetPosition: { x: 200, y: 14 } });
  const saved = await page.evaluate(() => (window as unknown as Harness).saved());
  expect(saved.indexOf("middle")).toBeLessThan(saved.indexOf("```"));
  expect(saved).toContain('```js title="a"\ncode\n```');
  // A real drop of the handle passes `view.dragging.slice` itself, so the guard skips its repair. There is no case
  // with a raw table span: the table code cannot drop such a table ("Position NaN out of range").
  expect(await page.evaluate(() => (window as unknown as { kept?: boolean }).kept)).toBe(true);
});

const WORDS = (text: string) => ({ type: "paragraph", content: [{ type: "text", text }] });
const WIDE = '<table><tbody><tr><td colspan="100%"><p>wide</p></td></tr></tbody></table>';

test("a paste after a cancelled drag of the handle is still repaired", async ({ page }) => {
  await page.evaluate((doc) => (window as unknown as Harness).dragPage(doc), { type: "doc", content: [WORDS("one"), WORDS("two")] });
  await page.locator(".ProseMirror p", { hasText: "one" }).hover();
  // Release below the editor, where nothing takes a drop.
  await page.locator("#grip").dragTo(page.locator("body"), { targetPosition: { x: 600, y: 600 }, force: true });
  await page.waitForTimeout(200);
  const after = await page.evaluate(() => (window as unknown as Harness).editorState());
  // The premise: the handle is outside the view, so the view never hears that the drag ended.
  expect(after.dragging).toBe(true);
  await page.evaluate((html) => (window as unknown as Harness).pasteHere(html), WIDE);
  const { html } = await page.evaluate(() => (window as unknown as Harness).editorState());
  expect(html).toContain('colspan="1"');
  expect(html).not.toContain("100%");
});
