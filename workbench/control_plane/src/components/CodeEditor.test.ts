/**
 * The lock of the code editor (task 5548). Monaco keeps an option that a later render leaves out,
 * so `readOnly` must go with each render, false too. Without that, a save leaves the file locked.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

const src = readFileSync(fileURLToPath(new URL("./CodeEditor.tsx", import.meta.url)), "utf8");

describe("the lock of the code editor", () => {
  it("sends readOnly and domReadOnly with each render, not only when true", () => {
    expect(src).toContain("options={{ ...CODE_EDITOR_OPTIONS, readOnly, domReadOnly: readOnly }}");
  });
});
