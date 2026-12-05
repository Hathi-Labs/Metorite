/**
 * ONE-1a fence: the one map from a file extension to a Monaco language id.
 *
 * Mutation: drop a case from `monacoLanguage`. "maps each extension" turns red.
 */
import { describe, expect, it } from "vitest";

import { monacoLanguage } from "./monacoLanguage";

describe("monacoLanguage", () => {
  it("maps each extension", () => {
    const cases: Record<string, string> = {
      "src/App.tsx": "typescript",
      "lib/x.ts": "typescript",
      "a.jsx": "javascript",
      "a.js": "javascript",
      "a.mjs": "javascript",
      "manifest.json": "json",
      "index.html": "html",
      "index.htm": "html",
      "styles.css": "css",
      "README.md": "markdown",
    };
    for (const [path, lang] of Object.entries(cases)) expect(monacoLanguage(path), path).toBe(lang);
  });

  it("reads the extension in any case", () => {
    expect(monacoLanguage("SCREEN.TSX")).toBe("typescript");
  });

  it("gives plaintext for an unknown extension or none", () => {
    expect(monacoLanguage("notes.txt")).toBe("plaintext");
    expect(monacoLanguage("Makefile")).toBe("plaintext");
    expect(monacoLanguage("")).toBe("plaintext");
  });
});
