/**
 * Task 6389 (AROH-GEMINI 1+2, way B): a "text" fence draws as prose on Aroh.
 *
 * `NEXT_PUBLIC_CHAT_TEXT_FENCE_PROSE=1` is set only in Aroh's
 * `deploy/gcp/env/workbench.env.local.template`. With the flag off, the
 * Markdown of a chat answer must render byte for byte as before, so Metorite
 * does not change. With the flag on, a fence of the languages `text`, `txt`
 * and `plaintext` draws as prose with its Copy action, and every other fence
 * stays a code block.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

import { MarkdownBody, PROSE_FENCE_LANGS, textFenceAsProse } from "@/components/MarkdownMessage";

const DRAFT = "Hi Ravi,\n\nThank you for the quote. We accept it.\n\nRegards,\nAsha";

function draw(md: string): string {
  return renderToStaticMarkup(createElement(MarkdownBody, { content: md, fences: true }));
}

afterEach(() => vi.unstubAllEnvs());

describe("a text fence with the flag off (Metorite)", () => {
  it("draws the same markup as a fence of no language with that label", () => {
    vi.stubEnv("NEXT_PUBLIC_CHAT_TEXT_FENCE_PROSE", "");
    expect(textFenceAsProse()).toBe(false);
    const html = draw("```text\n" + DRAFT + "\n```");
    expect(html).not.toContain("data-prose-fence");
    // The code block: its language label and its Copy action.
    expect(html).toContain(">text</span>");
    expect(html).toContain("Copy");
  });

  it("reads only the exact value 1 as on", () => {
    for (const v of ["true", "0", "yes", " 1"]) {
      vi.stubEnv("NEXT_PUBLIC_CHAT_TEXT_FENCE_PROSE", v);
      expect(textFenceAsProse()).toBe(false);
    }
  });

  it("renders a whole answer byte for byte as with no flag at all", () => {
    const md = "Here is the draft:\n\n```text\n" + DRAFT + "\n```\n\n```python\nprint(1)\n```";
    vi.stubEnv("NEXT_PUBLIC_CHAT_TEXT_FENCE_PROSE", "");
    const none = draw(md);
    vi.stubEnv("NEXT_PUBLIC_CHAT_TEXT_FENCE_PROSE", "0");
    expect(draw(md)).toBe(none);
  });
});

describe("a text fence with the flag on (Aroh)", () => {
  it.each([...PROSE_FENCE_LANGS])("draws a %s fence as prose, with Copy", (lang) => {
    vi.stubEnv("NEXT_PUBLIC_CHAT_TEXT_FENCE_PROSE", "1");
    const html = draw("```" + lang + "\n" + DRAFT + "\n```");
    expect(html).toContain("data-prose-fence");
    expect(html).toContain("whitespace-pre-wrap");
    expect(html).toContain("Copy");
    expect(html).toContain("Thank you for the quote.");
    expect(html).not.toContain("font-mono\">" + lang);
  });

  it("keeps a code fence, and a fence with no language, as a code block", () => {
    vi.stubEnv("NEXT_PUBLIC_CHAT_TEXT_FENCE_PROSE", "1");
    for (const md of ["```python\nprint(1)\n```", "```\nline 1\nline 2\n```"]) {
      expect(draw(md)).not.toContain("data-prose-fence");
    }
  });
});

describe("the setting", () => {
  const root = fileURLToPath(new URL("../../../../", import.meta.url));
  it("is on in Aroh's workbench template only", () => {
    const aroh = readFileSync(root + "deploy/gcp/env/workbench.env.local.template", "utf-8");
    expect(aroh).toMatch(/^NEXT_PUBLIC_CHAT_TEXT_FENCE_PROSE=1$/m);
    // Metorite's own settings never turn it on.
    for (const f of [".env.example", "scripts/dev_up/prod_flags.env"]) {
      expect(readFileSync(root + f, "utf-8")).not.toMatch(/NEXT_PUBLIC_CHAT_TEXT_FENCE_PROSE=1/);
    }
  });
});
