/**
 * The teams and everyone as the owner reads them (SHARE-3a-2b, task 6862). The flow has its fence in
 * `lib/studio/appPlace.test.ts`, and the words in `appPlaceModel.test.ts`.
 *
 * Mutation 1: draw the button of the act in the phase "waits". "a wait" turns red.
 * Mutation 2: draw `InstallWords` with the sharing on. "with the switch on" turns red.
 * Mutation 3: draw Remove with no right. "no right" turns red.
 */
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/components/studio/InstallWords", async (load) => ({ ...(await load<object>()), default: () => createElement("i", null, "Install for the team") }));
vi.mock("@/components/studio/PackageLifetimeMenu", () => ({ default: () => createElement("i", null, "end date") }));

import { WAY_GONE_WORDS, WayGone } from "@/components/studio/AppAccessDialog";
import AppInstallBar from "@/components/studio/AppInstallBar";
import { PlacePanel, Places } from "@/components/studio/AppPlace";
import { focusIds, shareIds } from "@/components/studio/AppShare";
import real from "@/lib/studio/__fixtures__/appShare.json";
import { type Audience, parseAudience } from "@/lib/studio/appAccessModel";
import type { PlaceStep } from "@/lib/studio/appPlace";
import { FIRST_SHARE_VIEW, type ShareView } from "@/lib/studio/appShare";

const nothing = () => {};
const ids = shareIds("t");
const data = parseAudience(real.teamPeople.body)!;
const old: Audience = { ...data, liveVersion: 2, installs: data.installs.map((i) => ({ ...i, older: true })) };
const text = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/&#x27;/g, "'").replace(/&quot;/g, '"').replace(/\s+/g, " ");
const buttons = (html: string) => [...html.matchAll(/<button[^>]*>(.*?)<\/button>/g)].map((m) => text(m[1]).trim()).filter(Boolean);
const list = (over: object = {}) => renderToStaticMarkup(createElement(Places, { data, ids, mayAct: true, acts: true, search: async () => [], onPlace: nothing, ...over }));
const answer = { scope_kind: "group", scope: "group:operations", version: 2, installed_version: null, consent: { reads: [], sends: [] }, consent_hash: "h", widens: null, copy_blocked: [], files_sha256: null };
const step = (over: Partial<PlaceStep> = {}): PlaceStep => ({ kind: "place", act: "add", to: { scope: "group:operations", name: "Operations" }, phase: "ready", answer, rolesOn: true, ways: [], core: false, words: null, offer: null, version: 2, ...over });
const panel = (s: PlaceStep, over: object = {}) => renderToStaticMarkup(createElement(PlacePanel, { step: s, data, busy: false, problem: null, rolesOn: true, panelId: "p", onPress: nothing, onAgain: nothing, onAsk: nothing, onCancel: nothing, ...over }));

describe("the list", () => {
  it("one row for each place, with Update only for an older version", () => {
    expect(buttons(list())).toEqual(["Remove"]);
    expect(buttons(list({ data: old }))).toEqual(["Update", "Remove"]);
    expect(text(list({ data: old }))).toContain("Has version 1. The newest version is 2.");
  });
  it("no right: the rows are facts, with no field", () => {
    const html = list({ mayAct: false });
    expect(html).toContain('data-subject="group:operations"');
    expect(buttons(html)).toEqual([]);
    expect(html).not.toContain('role="combobox"');
  });
  it("an app with no version and no place draws nothing", () => expect(list({ data: { ...data, liveVersion: null, installs: [] } })).toBe(""));
});

describe("the card", () => {
  it("an add holds the terms and the button Share", () => {
    const html = panel(step());
    expect(text(html)).toContain("Share the app with the team Operations?");
    expect(html).toContain("data-place-terms");
    expect(buttons(html).slice(-2)).toEqual(["Cancel", "Share"]);
  });
  it("an update shows what the new version adds", () => {
    const html = panel(step({ act: "update", answer: { ...answer, installed_version: 1, widens: ["Reads `job`: list."] } }));
    expect(text(html)).toContain("The new version asks for more");
    expect(buttons(html).at(-1)).toBe("Update");
  });
  it("a removal has no terms, and asks one time", () => {
    const html = panel(step({ act: "remove", answer: null }));
    expect(html).not.toContain("data-place-terms");
    expect(buttons(html)).toEqual(["Cancel", "Remove"]);
  });
  it("a wait and a refusal have Back only, and code offers the approval", () => {
    expect(buttons(panel(step({ phase: "waits", words: "Waits." })))).toEqual(["Back"]);
    expect(buttons(panel(step({ phase: "refused", words: "No." })))).toEqual(["Back"]);
    expect(buttons(panel(step({ phase: "refused", words: "No.", offer: "approval" })))).toEqual(["Back", "Ask for approval"]);
    expect(buttons(panel(step({ phase: "again", words: "No." })))).toEqual(["Cancel", "Try again"]);
  });
  it("the newest version is there already: nothing to press", () => {
    expect(buttons(panel(step({ answer: { ...answer, installed_version: 2 } })))).toEqual(["Back"]);
  });
});

describe("the focus", () => {
  const at = (s: ShareView["step"], over: Partial<ShareView> = {}): ShareView => ({ ...FIRST_SHARE_VIEW, found: { kind: "ok", data }, reading: false, step: s, ...over });
  it("each phase gives it to the card, and the end gives it back to the row or the field", () => {
    expect(focusIds(at(step({ phase: "again" })), at(step({ phase: "checking" })), ids)).toEqual([ids.panel]);
    expect(focusIds(at(step({ act: "remove" })), at({ kind: "pick" }), ids)?.[0]).toBe(ids.row("group:operations"));
    expect(focusIds(at(step({ act: "update" })), at({ kind: "pick" }), ids)?.slice(0, 2)).toEqual([ids.update("group:operations"), ids.row("group:operations")]);
    expect(focusIds(at(step()), at({ kind: "pick" }), ids)?.[0]).toBe(ids.place);
  });
});

describe("a way that went", () => {
  it("offers a read, and never says to close the window", () => {
    const html = renderToStaticMarkup(createElement(WayGone, { onAgain: nothing }));
    expect(text(html)).toContain(WAY_GONE_WORDS);
    expect(WAY_GONE_WORDS).not.toMatch(/close/i);
    expect(buttons(html)).toEqual(["Read again"]);
    // No effect runs here, so the test reads the lines that send the section to the read of the audience.
    const src = readFileSync(new URL("./AppAccessDialog.tsx", import.meta.url), "utf8");
    expect(src).toContain('const gone = share && view.phase === "stopped" && view.words === GONE_WORDS;');
    expect(src).toContain("useEffect(() => { if (gone) tellGone.current?.(); }, [gone]);");
  });
});

describe("the wiring", () => {
  const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8");
  it("the window sends each press on a place to the flow", () => {
    expect(read("./AppAccessDialog.tsx")).toContain("onPlace={(act, to) => void flow.current?.place(act, to)}");
  });
  it("the IDE says where the share is, in the place of the install", () => {
    const src = read("../../app/studio/build/components/ShellSheets.tsx");
    expect(src).toContain('To share the app, open it and press "Who can use this app".');
    expect(src.match(/SHARE_IN_APP/g)?.length).toBeGreaterThan(1);
  });
});

describe("with the switch on, no screen installs beside the window", () => {
  const bar = (share: boolean) => text(renderToStaticMarkup(createElement(AppInstallBar, { pkg: "p", share })));
  it("the bar keeps the end date", () => {
    expect(bar(true)).not.toContain("Install for the team");
    expect(bar(true)).toContain("end date");
    expect(bar(false)).toContain("Install for the team");
  });
  it("each other mount of an install is behind the switch", () => {
    for (const file of ["package-preview/page.tsx", "package-preview/AppFrame.tsx", "build/components/ShellSheets.tsx"]) {
      const src = readFileSync(new URL(`../../app/studio/${file}`, import.meta.url), "utf8");
      const mounts = src.split("\n").filter((l) => /<Install(Consent|Words) /.test(l));
      expect(mounts.length, file).toBeGreaterThan(0);
      for (const line of mounts) expect(line, file).toMatch(/!SHARE_ON \?|\|\| SHARE_ON \? null/);
    }
  });
});
