// A failed screen cell gives a true reason (task 5197), in the words of its code (STU-L1d D2, task 4879).
// Mutation: drop `errorWords` in ScreenFailure. The member and author cases turn red.
// Mutation: give a code that is not retryable a Retry. "Retry only for a retryable code" turns red.
// Mutation: show the golden sentence to a member. "a member reads no golden sentence" turns red.
import { createElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { codeError } from "@/lib/studio/screenCompile";
import { RETRYABLE_SCREEN_ERRORS, SCREEN_ERRORS, SCREEN_VIEWER_WORDS, type ScreenErrorCode } from "@/lib/studio/screenErrors";

import { ScreenCellBoundary, ScreenFailure } from "./CustomScreen";

const REFUSED_READ = "cannot read";

/** React escapes these in text, so a check of the markup must escape them too. */
const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#x27;");

function draw(author: boolean) {
  const error = codeError("compile_failed", [{ file: "screens/Home.tsx", line: 3, column: 8, text: "Expected a name" }]);
  return renderToStaticMarkup(createElement(ScreenFailure, { error, author, onRetry: () => undefined }));
}

function drawCode(code: ScreenErrorCode, author = false) {
  return renderToStaticMarkup(createElement(ScreenFailure, { error: { code, message: SCREEN_ERRORS[code] }, author, onRetry: () => undefined }));
}

describe("ScreenFailure", () => {
  it("shows the author the member words, the code, the golden sentence, the file and the line", () => {
    const html = draw(true);
    expect(html).toContain(SCREEN_VIEWER_WORDS.compile_failed.message);
    expect(html).toContain("compile_failed");
    expect(html).toContain(esc(SCREEN_ERRORS.compile_failed));
    expect(html).toContain("screens/Home.tsx:3:8 Expected a name");
    expect(html).not.toContain(REFUSED_READ);
  });

  it("tells a viewer what happened and who can act, with no file and no line", () => {
    const html = draw(false);
    expect(html).toContain("This screen has an error in its code.");
    expect(html).toContain("Tell the owner of the app.");
    expect(html).not.toContain("screens/Home.tsx");
    expect(html).not.toContain(REFUSED_READ);
  });

  it("a member sees the D1 text for each code, and Retry only for a retryable code", () => {
    for (const code of Object.keys(SCREEN_VIEWER_WORDS) as ScreenErrorCode[]) {
      const html = drawCode(code);
      const words = SCREEN_VIEWER_WORDS[code];
      expect(html, code).toContain(esc(words.message));
      if (words.hint) expect(html, code).toContain(esc(words.hint));
      expect(/>Retry</.test(html), code).toBe(RETRYABLE_SCREEN_ERRORS.has(code));
    }
  });

  it("a member reads no golden sentence and no code", () => {
    for (const code of Object.keys(SCREEN_VIEWER_WORDS) as ScreenErrorCode[]) {
      const html = drawCode(code);
      const words = SCREEN_VIEWER_WORDS[code];
      // The golden sentence of runtime_busy is a whole D1 hint, so it may show as the hint.
      if (SCREEN_ERRORS[code] !== words.hint) expect(html, code).not.toContain(esc(SCREEN_ERRORS[code]));
      expect(html, code).not.toContain(`>${code}<`);
      expect(html, code).not.toMatch(/console/i);
    }
  });

  // Review P3 (fix round): the author of a screen reads the reason below, never "Tell the owner of the app."
  it("an author and a member of one code read the same message and their own hint", () => {
    const member = drawCode("frame_left", false);
    const author = drawCode("frame_left", true);
    for (const html of [member, author]) expect(html).toContain(SCREEN_VIEWER_WORDS.frame_left.message);
    expect(member).toContain("Tell the owner of the app.");
    expect(member).not.toContain("The reason is below.");
    expect(author).toContain("Your data is safe. The reason is below.");
    expect(author).not.toContain("Tell the owner of the app.");
    expect(author).toContain(esc(SCREEN_ERRORS.frame_left));
  });

  it("gives a cell that stopped while it drew the same true reason", () => {
    const boundary = new ScreenCellBoundary({ children: null });
    boundary.state = ScreenCellBoundary.getDerivedStateFromError();
    const html = renderToStaticMarkup(boundary.render() as ReactElement);
    expect(html).toContain("This screen has a fault. Tell the owner of the app.");
    expect(html).not.toContain(REFUSED_READ);
  });
});
