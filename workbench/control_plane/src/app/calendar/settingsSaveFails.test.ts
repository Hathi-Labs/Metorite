// CAL-UX-1 (task 6014): the "Saved" mark must not show for a write that failed.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";

vi.mock("../tasks/lib/api", async (importOriginal) => ({
  ...(await importOriginal<object>()),
  updateTaskSettings: vi.fn(async () => {
    throw new Error("500");
  }),
}));

import { useTaskStore } from "../tasks/lib/taskStore";

describe("a calendar setting that does not save", () => {
  it("answers false, so the window can say so", async () => {
    useTaskStore.setState({ backend: "live" });
    await expect(useTaskStore.getState().updateSettings({ autoRollover: true })).resolves.toBe(false);
  });
  it("answers true on a build with no live backend", async () => {
    useTaskStore.setState({ backend: "mock" as never });
    await expect(useTaskStore.getState().updateSettings({ autoRollover: true })).resolves.toBe(true);
  });
  it("turns false into a rejection for the Saved mark", () => {
    const view = readFileSync(join(__dirname, "CalendarView.tsx"), "utf-8");
    expect(view).toMatch(/if \(!\(await updateSettings\(patch\)\)\) throw new Error/);
  });
});
