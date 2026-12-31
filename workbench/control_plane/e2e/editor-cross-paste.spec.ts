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
  import { Editor } from "@tiptap/core";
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
