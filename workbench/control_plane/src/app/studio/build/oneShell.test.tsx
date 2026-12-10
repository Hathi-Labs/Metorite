/**
 * STU-CF-R2 fence: the one IDE says what it knows about the files (verifier finding F4). It draws the
 * real shell and the real stage to markup.
 *
 * Mutation 1: show the new-app words while the read is on its way. "before the first answer" turns red.
 * Mutation 2: drop the failed branch of the tree or of the stage. "a failed read" turns red.
 */
import { createElement, type ComponentProps } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { FILES_FAILED, FILES_LOADING, FILES_WAITING, WAITING_LINE } from "@/lib/studio/ideShell";
import { initialTabs } from "@/lib/studio/oneIdeLayout";
import type { DraftFiles } from "@/lib/studio/useDraftFiles";

import OneShell from "./components/OneShell";

// STU-LOGO: the shell fact `studio_logo`, which the test sets. The other facts are the real module's.
const fact = vi.hoisted(() => ({ logo: false }));
vi.mock("@/lib/shell/shellPrefs", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/shell/shellPrefs")>()),
  useStudioLogoOn: () => fact.logo,
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: () => {}, replace: () => {} }),
  usePathname: () => "/studio/build",
  useSearchParams: () => new URLSearchParams(),
}));

type Load = DraftFiles["state"]["load"];

const draftFiles = (load: Load): DraftFiles => ({
  state: { load, loaded: load === "ok" ? { files: {}, sha: null, writable: true, refusal: null } : null, edit: null, selected: null, saving: false, notice: null, rev: 0 },
  files: {}, dirty: false, branch: load === "ok", readOnly: null, locked: false, notice: null,
  select: () => {}, add: () => true, rename: () => true, remove: () => {}, type: () => {}, save: () => {}, revert: () => {},
  clear: () => {}, reload: () => {}, refresh: async () => null, onOwnSave: () => () => {},
});

const manifest = { studio: 1, name: "Loan tracker", purpose: "Track tool loans", objects: [], actions: [], views: [] };

function draw(load: Load, filesOn = true): string {
  const props: ComponentProps<typeof OneShell> = {
    pkg: "11111111-2222-3333-4444-555555555555",
    draft: { id: "x", name: "Loan tracker", manifest, liveVersion: null, manifestHash: "h", objects: [] },
    manifest, hash: "h", live: true, frame: false, filesOn, restores: 0, object: null, onObject: () => {},
    files: draftFiles(load), tabs: initialTabs(), onTab: () => {}, onCloseTab: () => {}, onPick: () => {}, onAddFile: () => {},
    editor: null, bars: null, panel: { problems: [] }, problemCount: 0, problemsOpen: false, onProblemsOpen: () => {},
    change: null, changed: false, versions: null, publishBlock: null, onPublish: () => {}, onRun: () => {}, menu: [], menuBusy: false,
    rail: { open: true, onToggle: () => {}, noun: "the files" }, phone: false, view: "app", onView: () => {}, dialogs: null,
    onLogoChanged: () => {},
  };
  return renderToStaticMarkup(createElement(OneShell, props));
}

describe("the files of the one IDE", () => {
  it("before the first answer says loading, and never that Mira builds it", () => {
    const html = draw("loading");
    expect(html).toContain(FILES_LOADING);
    expect(html).toContain("Loading the app");
    expect(html).not.toContain(FILES_WAITING);
    expect(html).not.toContain(WAITING_LINE);
  });

  it("a failed read says so with a Retry, in the tree and in the middle", () => {
    const html = draw("failed");
    expect(html.split(FILES_FAILED).length - 1).toBe(2);
    expect(html.match(/Retry/g)?.length).toBeGreaterThanOrEqual(2);
    expect(html).not.toContain(FILES_WAITING);
    expect(html).not.toContain(WAITING_LINE);
  });

  it("a good read of an empty draft shows the new-app words", () => {
    const html = draw("ok");
    expect(html).toContain(FILES_WAITING);
    expect(html).toContain(WAITING_LINE);
    expect(html).not.toContain(FILES_FAILED);
  });

  it("with the files off, the tree says nothing about files", () => {
    const html = draw("loading", false);
    expect(html).not.toContain(FILES_LOADING);
    expect(html).not.toContain(FILES_WAITING);
    expect(html).toContain(WAITING_LINE);
  });
});

describe("the logo of the bar (STU-LOGO)", () => {
  // Mutation: mount LogoMenu with no check of the fact. "off the flag" turns red.
  it("off the flag shows no logo menu, so no Generate and no Upload", () => {
    fact.logo = false;
    const html = draw("ok");
    expect(html).not.toContain("data-logo-menu");
    expect(html).not.toContain("Logo of Loan tracker");
  });

  it("on the flag shows the logo menu beside the name", () => {
    fact.logo = true;
    try {
      const html = draw("ok");
      expect(html).toContain("data-logo-menu");
      expect(html).toContain('aria-label="Logo of Loan tracker"');
    } finally {
      fact.logo = false;
    }
  });
});
