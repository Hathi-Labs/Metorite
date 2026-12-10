/**
 * The pure rules of the Aroh Home (AROH-10e, task 6049, `aroh_look.md` §8.2).
 *
 * Mutation: let `launcherSections` keep the Admin section, and the first
 * test fails. Make `launcherShown` return every card, and the third fails.
 */
import { describe, expect, it } from "vitest";

import { NAV_SECTIONS, visibleSections, type NavPane } from "@/lib/nav";

import { ADMIN_SECTION, holdsNoApp, LAUNCHER_ROW, launcherNote, launcherSections, launcherShown, welcomeName } from "./arohHome";

const EVERY_FEATURE = [...new Set(NAV_SECTIONS.flatMap((s) => s.items.map((p) => p.feature ?? "")).filter(Boolean))];

const pane = (href: string): NavPane => ({ href, label: href, icon: "Box", note: `note of ${href}`, launch: "live", team: "across" });

describe("launcherSections", () => {
  it("drops Admin for an org admin who holds every feature (decision 4)", () => {
    const visible = visibleSections(EVERY_FEATURE, true);
    // The sidebar's answer still holds Admin, so the test reads a real drop.
    expect(visible.map((s) => s.id)).toContain(ADMIN_SECTION);
    const launcher = launcherSections(visible);
    expect(launcher.map((s) => s.id)).toEqual(["personal", "apps", "ai-studio"]);
    for (const section of launcher) {
      for (const p of section.items) expect(p.team).not.toBe("admin");
    }
  });

  it("keeps the items and the order that the sidebar's filter gave", () => {
    const visible = visibleSections(EVERY_FEATURE, true);
    const launcher = launcherSections(visible);
    for (const section of launcher) {
      expect(section.items).toEqual(visible.find((s) => s.id === section.id)!.items);
    }
  });

  it("gives nothing while access is unknown", () => {
    expect(launcherSections(visibleSections(null))).toEqual([]);
  });
});

describe("launcherShown", () => {
  const five = ["/a", "/b", "/c", "/d", "/e"].map(pane);

  it("shows a section of four or fewer whole, with no control", () => {
    expect(launcherShown(five.slice(0, LAUNCHER_ROW), false)).toEqual({ items: five.slice(0, LAUNCHER_ROW), hidden: 0 });
  });

  it("cuts a longer section to one row and counts the rest", () => {
    const cut = launcherShown(five, false);
    expect(cut.items.map((p) => p.href)).toEqual(["/a", "/b", "/c", "/d"]);
    expect(cut.hidden).toBe(1);
  });

  it("shows every card after View all", () => {
    expect(launcherShown(five, true)).toEqual({ items: five, hidden: 0 });
  });
});

describe("welcomeName", () => {
  it("prefers the name that the member chose, whole", () => {
    expect(welcomeName("Dr Rao", "Asha Rao")).toBe("Dr Rao");
  });

  it("falls back to the first word of the session name", () => {
    expect(welcomeName("", "Asha Rao")).toBe("Asha");
    expect(welcomeName(undefined, "Asha Rao")).toBe("Asha");
  });

  it("gives no name for an address or for nothing", () => {
    expect(welcomeName(null, "asha@example.com")).toBeNull();
    expect(welcomeName(null, null)).toBeNull();
  });
});

describe("launcherNote", () => {
  it("is the pane's note, and its blurb when the note is empty", () => {
    expect(launcherNote({ note: "AI-powered inbox", blurb: "Read and answer mail" })).toBe("AI-powered inbox");
    expect(launcherNote({ note: "", blurb: "Read and answer mail" })).toBe("Read and answer mail");
  });
});

describe("holdsNoApp", () => {
  it("is true for a member with no grant: the launcher holds only what every member holds", () => {
    const launcher = launcherSections(visibleSections([], false));
    // My Profile has no feature gate, so the launcher is not empty.
    expect(launcher.flatMap((s) => s.items).length).toBeGreaterThan(0);
    expect(holdsNoApp(launcher)).toBe(true);
    expect(holdsNoApp([])).toBe(true);
  });

  it("is false as soon as one grant opens one app", () => {
    for (const feature of ["email", "projects", "chat"]) {
      expect(holdsNoApp(visibleSections([feature], false)), feature).toBe(false);
    }
    expect(holdsNoApp(visibleSections(EVERY_FEATURE, true))).toBe(false);
  });

  it("counts a grant that opens only an Admin app: the caller gives the sidebar's list", () => {
    const visible = visibleSections(["approvals"], false);
    // The sidebar shows Approvals to this member, and the launcher does not.
    expect(visible.flatMap((s) => s.items.map((p) => p.href))).toContain("/approvals");
    expect(launcherSections(visible).flatMap((s) => s.items.map((p) => p.href))).not.toContain("/approvals");
    expect(holdsNoApp(visible)).toBe(false);
  });
});
