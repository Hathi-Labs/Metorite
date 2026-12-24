import { describe, expect, it } from "vitest";
import { settlePatch } from "@/lib/toast";
import { archiveBar, restoreFailedTitle } from "./archiveBar";
import { ProjectsApiError, type ProjectRow } from "./api";

const row = (id: string, extra: Partial<ProjectRow> = {}): ProjectRow =>
  ({ id, name: id, children: [], ...extra }) as ProjectRow;

describe("a Restore that failed (task 6656)", () => {
  const said = (reason: unknown) =>
    settlePatch({ ok: false, reason }, { loading: "", success: "", error: restoreFailedTitle });

  it("shows the server's words, and does not blame the connection", () => {
    const words = "This was archived together with a space or project that you cannot open.";
    const toast = said(new ProjectsApiError(words, 422));
    expect(toast.title).toBe("Couldn't restore the project");
    expect(toast.description).toBe(words);
  });

  it("says to check the connection when no answer came", () => {
    expect(said(new TypeError("Failed to fetch")).title).toMatch(/Check your connection/);
  });

  it("the page wires it", async () => {
    const { readFileSync } = await import("node:fs");
    const { join } = await import("node:path");
    const page = readFileSync(join(__dirname, "..", "page.tsx"), "utf-8");
    const act = page.slice(page.indexOf("onUnarchive: (project)"));
    const restore = act.slice(0, act.indexOf("onRename:"));
    expect(restore).toContain("error: restoreFailedTitle,");
    // A refused restore is not an unhandled rejection, and it shows one toast.
    expect(restore).toContain(").catch(() => {});");
    expect(restore.match(/toast\./g)).toHaveLength(1);
  });
});

describe("archiveBar", () => {
  it("says nothing for a live row", () => {
    expect(archiveBar(row("a"), [row("a")])).toBeNull();
  });

  it("words an archive root", () => {
    const a = row("a", { archived_at: "2026-11-08T10:00:00Z", archived_root_id: "a" });
    const bar = archiveBar(a, [a]);
    expect(bar?.text).toBe("Archived on 8 Nov 2026. Restore it to change its work.");
    expect(bar?.rootId).toBe("a");
  });

  it("names the ancestor for a row filed with its parent", () => {
    const stamp = { archived_at: "2026-11-08T10:00:00Z" };
    const child = row("c", { ...stamp, archived_root_id: "p" });
    const parent = row("p", { ...stamp, name: "Dragon 400", archived_root_id: "p", children: [child] });
    const bar = archiveBar(child, [parent]);
    expect(bar?.text).toBe(
      "Archived with Dragon 400 on 8 Nov 2026. Restore it to change its work."
    );
    expect(bar?.rootId).toBe("p");
    expect(bar?.root?.id).toBe("p");
    expect(bar?.canRestore).toBe(true);
  });

  it("offers no Restore when a hidden space or project filed the row (task 6484, A4)", () => {
    const c = row("c", {
      archived_at: "2026-11-08T10:00:00Z",
      archived_root_id: null,
      archived_root_hidden: true,
    });
    const bar = archiveBar(c, [c]);
    expect(bar?.text).toBe(
      "Archived on 8 Nov 2026 together with a space or project that you cannot open. " +
        "Ask a person who can open it to restore it."
    );
    expect(bar?.canRestore).toBe(false);
    expect(bar?.root).toBeNull();
  });

  it("keeps Restore for a null root with no flag, because the root is gone", () => {
    const c = row("c", { archived_at: "2026-11-08T10:00:00Z", archived_root_id: null });
    expect(archiveBar(c, [c])?.canRestore).toBe(true);
  });

  it("the page draws the button only when the bar can restore", async () => {
    const { readFileSync } = await import("node:fs");
    const { join } = await import("node:path");
    const page = readFileSync(join(__dirname, "..", "page.tsx"), "utf-8");
    const bar = page.slice(page.indexOf('data-archive-bar=""'));
    expect(bar.slice(0, bar.indexOf("</Button>"))).toMatch(
      /archiveBarNow\.canRestore \? \(\s*<Button/
    );
  });
});
