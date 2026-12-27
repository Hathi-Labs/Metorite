/**
 * ONE-2 fence (task 5274, `ai_studio.md` §6.3 and §6.7): the app pane of the Studio IDE.
 *
 * The middle pane draws `StudioAppFrame` through `AppFrame` in its draft mode, with the DRAFT
 * manifest on SAMPLE rows. The door refuses every write. No part that reads or writes live data of
 * the package mounts. A view that throws shows its error in its own cell.
 *
 * Mutation 1: in `makeRefusingDoor`, let `run` call `makeDraftDoor` and keep the row. "refuses each
 * write and keeps nothing" turns red.
 * Mutation 2: drop `!draft` from the saved views in `AppFrame.tsx`. "mounts no live part" turns red.
 * Mutation 3: drop `ownerBar: false` from the draft parts. "mounts no live part" turns red.
 * Mutation 4: pass `drawView` and not `drawCell` to `StudioPage`. "gives each cell its own boundary"
 * turns red.
 * Mutation 5: drop the `.history` filter in `frameControls`. "the record page gets no history
 * action" turns red.
 * Mutation 6: read `NEXT_PUBLIC_STUDIO_IDE_APP` as truthy. "flag off draws the tab as before" stays
 * green, and `publicFlags.test.ts` turns red.
 *
 * STU-I11b: the one exception. With `live`, the pane wraps the refusing door in `createLivePreviewDoor`.
 * Mutation 7: drop the `live` gate in `AppPreview`. "with live false, an mcp read sends nothing" turns red.
 * Mutation 8: drop `?preview=1` from the live door. "with live true, the only POST is the preview read"
 * turns red.
 * Mutation 9: drop `|| testDoor` in `AppPreview`. "on the test door of the one IDE" turns red.
 */
import { readFileSync } from "node:fs";
import { createElement, isValidElement, type ReactElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const nav = vi.hoisted(() => ({ query: "" }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: () => {}, replace: () => {} }),
  usePathname: () => "/studio/build",
  useSearchParams: () => new URLSearchParams(nav.query),
}));
vi.mock("next-auth/react", () => ({
  useSession: () => ({ data: { user: { name: "Asha Rao", email: "asha@example.com" } }, status: "authenticated" }),
}));
/** Each call of the shell's drawer. A contained frame must make none. */
const drawer = vi.hoisted(() => ({ opened: 0 }));
vi.mock("@/components/AppShell", () => ({
  useMobileDrawer: () => ({ open: () => { drawer.opened++; }, close: () => {} }),
}));
vi.mock("@/lib/studio/useRailCounts", () => ({ useRailCounts: () => new Map() }));

/** A stand-in that draws one marker, so the test sees which live part mounts. */
const stub = vi.hoisted(() => (marker: string) => async () => {
  const react = await import("react");
  return { default: () => react.createElement("i", { [marker]: "" }), studioStripKey: () => "k" };
});
vi.mock("@/components/studio/DeletePackageButton", stub("data-live-delete-app"));
vi.mock("@/components/studio/PackageLifetimeBar", stub("data-live-lifetime"));
vi.mock("@/components/studio/InstallConsent", stub("data-live-consent"));
vi.mock("@/components/studio/StudioSavedViews", stub("data-live-saved-views"));
vi.mock("@/components/studio/StudioActivity", stub("data-live-activity"));
vi.mock("@/components/studio/StudioFilterBar", stub("data-stub-filter-bar"));
vi.mock("@/components/studio/StudioForm", stub("data-stub-form"));
/** The file address of a record (STU-D13d). A draft has no stored file. */
const fileUrls = vi.hoisted(() => [] as string[]);
vi.mock("@/lib/studio/recordPdfModel", async (orig) => {
  const real = await orig<typeof import("@/lib/studio/recordPdfModel")>();
  return { ...real, recordFileUrl: (...a: string[]) => { fileUrls.push(a.join("/")); return "/live"; } };
});
vi.mock("@/components/GenerativeUINode", async () => {
  const react = await import("react");
  return { default: () => react.createElement("i", { "data-stub-node": "" }) };
});
/** The props of each record page and New button, so the test can drive their door and actions. */
const records = vi.hoisted(() => [] as Array<{ actions: Array<{ uses: string }>; door: unknown }>);
vi.mock("@/components/studio/StudioRecord", async () => {
  const react = await import("react");
  return { default: (p: (typeof records)[number]) => { records.push(p); return react.createElement("i", { "data-stub-record": "" }); } };
});
const adds = vi.hoisted(() => [] as Array<{
  door: unknown; targets?: Record<string, unknown>; declared?: string[]; object: { name: string; fields: Array<Record<string, unknown>> };
}>);
vi.mock("@/components/studio/StudioNewButton", async () => {
  const react = await import("react");
  return { default: (p: (typeof adds)[number]) => { adds.push(p); return react.createElement("i", { "data-stub-new": "" }); } };
});
/** The props of each `StudioPage`, so the test can call `renderView` as the page does. */
const pages = vi.hoisted(() => [] as Array<{ renderView: (id: string) => ReactNode }>);
vi.mock("@/components/studio/StudioPage", async (orig) => {
  const real = await orig<typeof import("@/components/studio/StudioPage")>();
  const react = await import("react");
  return {
    ...real,
    default: (p: (typeof pages)[number] & Record<string, unknown>) => {
      pages.push(p);
      return react.createElement(real.default as never, p);
    },
  };
});
/** STU-I11b. Each live door that the pane makes. Set `server`, and the door reports a live answer at once. */
const liveDoors = vi.hoisted(() => ({ made: 0, notLive: 0, servers: [] as string[], server: null as string | null }));
vi.mock("@/lib/studio/realDoor", async (orig) => {
  const real = await orig<typeof import("@/lib/studio/realDoor")>();
  return {
    ...real,
    createLivePreviewDoor: (opts: Parameters<typeof real.createLivePreviewDoor>[0]) => {
      liveDoors.made++;
      if (liveDoors.server) opts.onLive(liveDoors.server);
      return real.createLivePreviewDoor({ ...opts, onNotLive: opts.onNotLive ? (server) => { liveDoors.notLive++; liveDoors.servers.push(server); opts.onNotLive?.(server); } : undefined });
    },
  };
});
/** Arm it, and `mapView` throws for the view `boom`, as a broken view of a draft would. */
const boom = vi.hoisted(() => ({ armed: false }));
vi.mock("@/lib/studio/viewBlocks", async (orig) => {
  const real = await orig<typeof import("@/lib/studio/viewBlocks")>();
  return {
    ...real,
    mapView: (v: { id: string }, ctx: unknown) => {
      if (boom.armed && v.id === "boom") throw new Error("The view boom has no source.");
      return real.mapView(v as never, ctx as never);
    },
  };
});

import { LayoutBoundary } from "@/components/LayoutBoundary";
import { ViewModeScope, useScopedNarrow } from "@/components/ViewModeProvider";
import { caught } from "@/lib/layoutBoundary";
import { draftDetail, draftObjectRows, frameControls, frameDoorFields } from "@/lib/studio/draftFrame";
import type { StudioDataDoor } from "@/lib/studio/dataDoor";
import { fieldSpecs } from "@/lib/studio/packagePreview";
import { pickTarget, pickerOf } from "@/lib/studio/relationPick";
import { FRAME_SAMPLE_LABEL, SAMPLE_COUNT, SAMPLE_REFUSAL, liveLine, makeDraftDoor, makeRefusingDoor, makeTestDoor } from "@/lib/studio/sampleRows";

import AppFrame from "../package-preview/AppFrame";
import AppPreview, { clearLive } from "./components/AppPreview";

/** An element with one child, passed as the third argument and not as a prop. */
const nest = (type: unknown, props: object, child: ReactNode) => createElement(type as never, props as never, child);

const PKG = "11111111-2222-3333-4444-555555555555";

/** A DRAFT manifest: two pages, a table, a form, a record page and an action that reads history. */
const MANIFEST = {
  studio: 1,
  id: "shop-jobs",
  name: "Shop jobs",
  objects: [{
    name: "job",
    label: "Job",
    fields: [
      { key: "title", type: "text", label: "Title", required: true },
      { key: "status", type: "select", label: "Status", options: ["Open", "Done"] },
      { key: "sheet", type: "file", label: "Sheet" },
      { key: "client", type: "relation", label: "Client", to: "crm.company" },
      { key: "owner", type: "relation", label: "Owner", to: "person" },
    ],
  }],
  actions: [
    { id: "find", uses: "object:job.list" },
    { id: "peek", uses: "object:job.get" },
    { id: "add", uses: "object:job.create" },
    { id: "log", uses: "object:job.history" },
    { id: "runs", uses: "object:job.runs" },
  ],
  views: [
    { id: "jobs", block: "table", object: "job", title: "Jobs" },
    { id: "boom", block: "table", object: "job", title: "Broken" },
    { id: "pdf", block: "recordPdf", object: "job", title: "Job sheet", fields: ["sheet"] },
  ],
  pages: [
    { id: "today", title: "Today", cells: [{ view: "jobs" }, { view: "boom" }] },
    { id: "done", title: "Done", cells: [{ view: "jobs" }] },
  ],
};

function drawFrame(query: string, draft: boolean, phone = false): string {
  nav.query = query;
  const detail = draftDetail(PKG, MANIFEST);
  const door = makeRefusingDoor(`${PKG}:h1`, frameDoorFields(MANIFEST));
  return renderToStaticMarkup(nest(ViewModeScope, { mobile: phone }, createElement(AppFrame, {
    pkg: PKG, detail, door, controls: frameControls(detail), onDeleted: () => {}, draft,
    above: createElement("i", { "data-live-setup": "" }),
  })));
}

/** Every request that the frame makes. Only a GET of the draft files may pass (a code screen). */
const calls: Array<{ url: string; method: string }> = [];

beforeEach(() => {
  nav.query = "";
  drawer.opened = 0;
  boom.armed = false;
  calls.length = 0;
  liveDoors.made = 0;
  liveDoors.notLive = 0;
  liveDoors.servers = [];
  liveDoors.server = null;
  fileUrls.length = 0;
  records.length = 0;
  adds.length = 0;
  pages.length = 0;
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ url: String(input), method: (init?.method ?? "GET").toUpperCase() });
    return new Response("{}", { status: 404 });
  });
});
afterEach(() => { vi.restoreAllMocks(); });

/** No request but a GET of the draft files of this package. */
function onlyDraftReads() {
  for (const c of calls) {
    expect(c.method, c.url).toBe("GET");
    expect(c.url, c.url).toMatch(new RegExp(`/api/studio/packages/${PKG}/files`));
  }
}

describe("the refusing door of the app pane", () => {
  const door = makeRefusingDoor("p:h", frameDoorFields(MANIFEST));

  it("reads the sample rows of a list, and the row of a get", async () => {
    const rows = await door.read({ action: "object:job.list" });
    expect(rows).toHaveLength(SAMPLE_COUNT);
    expect(rows[0]).toMatchObject({ id: "s1", title: "Title 1", status: "Open" });
    expect(await door.read({ action: "object:job.get", args: { id: "s2" } })).toEqual([rows[1]]);
    expect(await door.read({ action: "object:job.get", args: { id: "nope" } })).toEqual([]);
    // Task 6681: a history read answers ONE row in the live shape, {history, next}.
    const traced = await door.read({ action: "object:job.history", args: { id: "s1" } });
    expect(traced).toHaveLength(1);
    expect(traced[0]).toMatchObject({ next: null });
    expect(Array.isArray(traced[0].history)).toBe(true);
    expect(await door.read({ action: "object:ghost.list" })).toEqual([]);
  });

  it("refuses each write and keeps nothing", async () => {
    for (const [action, args] of [
      ["object:job.create", { data: { title: "New" } }],
      ["object:job.update", { id: "s1", data: { title: "Changed" } }],
      ["object:job.delete", { id: "s1" }],
      ["object:job.approve", { id: "s1" }],
      ["logic:close_job", {}],
    ] as const) {
      expect(await door.run(action, args), action).toEqual({ ok: false, message: SAMPLE_REFUSAL });
    }
    const rows = await door.read({ action: "object:job.list" });
    expect(rows).toHaveLength(SAMPLE_COUNT);
    expect(rows[0].title).toBe("Title 1");
    expect(door.ask).toBeUndefined();
    expect(door.spend).toBeUndefined();
    expect(door.fileAddress).toBeUndefined();
    expect(calls).toEqual([]);
  });

  it("scopes its cache by the draft hash, so a save reads the rows again", () => {
    expect(makeRefusingDoor("p:h1", {}).scope).not.toBe(makeRefusingDoor("p:h2", {}).scope);
  });

  // STU-LAND (task 5554): the app pane is in every Studio org, so the door of an org off the code-first fact is
  // main's: main's rows, no sample viewer and no vet. Mutation: give the off door the realistic rows -> red.
  it("off the code-first fact is main's door, with main's rows", async () => {
    expect(door.me).toBeUndefined();
    expect(door.vet).toBeUndefined();
    const rows = await door.read({ action: "object:job.list" });
    expect(rows.map((r) => r.title)).toEqual(["Title 1", "Title 2", "Title 3", "Title 4", "Title 5"]);
  });

  it("on the code-first fact gives realistic rows, the app's own rows first, the sample viewer and the vet", async () => {
    const on = makeRefusingDoor("p:h", frameDoorFields(MANIFEST), {
      codeFirst: true, samples: { job: [{ title: "Fix the shop door", status: "Open" }] },
    });
    const rows = await on.read({ action: "object:job.list" });
    expect(rows).toHaveLength(SAMPLE_COUNT);
    expect(rows[0]).toMatchObject({ id: "s1", title: "Fix the shop door", status: "Open" });
    expect(rows[1].title).toBe("Review the monthly report");
    expect(on.me?.email).toBeTruthy();
    expect(on.vet?.("ticket_list")).toMatch(/^Unknown action "ticket_list"\./);
    expect(on.vet?.("object:job.list")).toBeNull();
    expect(await on.run("object:job.create", { data: { title: "New" } })).toEqual({ ok: false, message: SAMPLE_REFUSAL });
  });
});

describe("the detail of a draft", () => {
  it("makes the object rows from the manifest, through the reader of getPackage", () => {
    const detail = draftDetail(PKG, MANIFEST);
    expect(detail).toMatchObject({ id: PKG, name: "Shop jobs", access: "owner", objectNames: ["job"] });
    expect(detail.views.map((v) => v.id)).toEqual(["jobs", "boom", "pdf"]);
    expect(detail.pages.map((p) => p.id)).toEqual(["today", "done"]);
    expect(draftObjectRows(MANIFEST)[0].fields[0]).toMatchObject({ key: "title", type: "text", required: true, many: false });
  });

  it("is safe on a manifest that is not an object", () => {
    for (const m of [null, 3, "x", [], { objects: "no" }]) {
      expect(draftDetail(PKG, m).objects).toEqual([]);
      expect(draftDetail(PKG, m).name).toBe("App");
    }
  });

  it("the record page gets no history or runs action, so it mounts no Activity tab and no runs", () => {
    const controls = frameControls(draftDetail(PKG, MANIFEST));
    expect(controls.owner).toBe(true);
    expect(controls.actions.map((a) => a.uses)).toEqual(["object:job.list", "object:job.get", "object:job.create"]);
  });
});

describe("AppFrame in its draft mode", () => {
  it("draws the draft in StudioAppFrame: the rail, the app bar and the page", () => {
    const html = drawFrame("pkg=x", true);
    expect(html).toContain("data-app-bar");
    expect(html).toContain("Shop jobs");
    expect(html).toContain('aria-label="Pages"');
    expect(html).toContain("Today");
    expect(html).toContain("Done");
    expect(html).toContain("data-stub-node");
  });

  it("mounts no live part: no owner verbs, end-date bar, consent, saved views, setup card or way out", () => {
    const html = drawFrame("pkg=x", true);
    for (const marker of ["data-live-delete-app", "data-live-lifetime", "data-live-consent", "data-live-saved-views", "data-live-setup"]) {
      expect(html, marker).not.toContain(marker);
    }
    expect(html).not.toContain("Open in Studio IDE");
    expect(html).not.toContain("Back to Studio");
    // The usual frame mounts them, so the markers above would show a regression.
    const usual = drawFrame("pkg=x", false);
    for (const marker of ["data-live-delete-app", "data-live-lifetime", "data-live-saved-views", "data-live-setup"]) {
      expect(usual, marker).toContain(marker);
    }
    onlyDraftReads();
  });

  it("gives a record page no file address and no history action", () => {
    drawFrame("pkg=x&ro=job&rec=s1", true);
    expect(records.length).toBeGreaterThan(0);
    for (const r of records) expect(r.actions.some((a) => /\.(history|runs)$/.test(a.uses))).toBe(false);
    const draw = pages.at(-1)!.renderView;
    const pdf = renderToStaticMarkup(createElement("div", null, draw("pdf")));
    expect(pdf).toContain("The PDF of a record shows after a publish.");
    expect(fileUrls).toEqual([]);
    onlyDraftReads();
  });

  it("the New dialog's pickers of a CRM and a core target offer sample names and read nothing", async () => {
    drawFrame("pkg=x", true);
    const add = adds.at(-1)!;
    const fields = fieldSpecs(add.object as never);
    const door = add.door as StudioDataDoor;
    expect(door.sample).toBe(true);
    for (const key of ["client", "owner"]) {
      const f = fields.find((x) => x.key === key)!;
      const target = pickTarget(f, add.targets as never, add.declared);
      expect(target, key).not.toBeNull();
      const picker = pickerOf(door, f.to!, target!);
      const hits = await picker.search("", []);
      expect(hits.length, key).toBe(3);
      expect(hits.every((h) => h.id.startsWith("sample-") && h.name.startsWith("Sample "))).toBe(true);
      expect(await picker.search("2", [])).toHaveLength(1);
    }
    expect(calls).toEqual([]);
    // A door that is not a sample door reads the live CRM list, so the check above is real.
    const live = pickerOf(makeDraftDoor("p:h", {}), "crm.company", pickTarget(fields.find((x) => x.key === "client")!, {}, [])!);
    await live.search("acme", []).catch(() => []);
    expect(calls.some((c) => c.url.includes("/api/crm"))).toBe(true);
  });

  // STU-FILE Q8 (task 5776): no sample row holds a file. The old `sample-<key>-<n>.pdf` values are gone.
  // Mutation (2026-12-09): give the refusing door its sample file names back -> this test turns red.
  it("gives a file field no value, neither a sample name nor a sample id", async () => {
    const door = makeRefusingDoor("p:h", frameDoorFields(MANIFEST), { codeFirst: true });
    const rows = await door.read({ action: "object:job.list" });
    expect(rows.length).toBeGreaterThan(0);
    for (const row of rows) expect(row.sheet).toBeNull();
    expect(door.upload).toBeUndefined();
  });

  it("off the code-first fact, a file field keeps main's plain sample name", async () => {
    const door = makeRefusingDoor("p:h", frameDoorFields(MANIFEST));
    const rows = await door.read({ action: "object:job.list" });
    expect(rows[0].sheet).toEqual({ id: "sample-sheet-1.pdf" });
  });

  it("gives each dialog and record the refusing door", async () => {
    drawFrame("pkg=x&ro=job&rec=s1", true);
    const doors = [...adds.map((a) => a.door), ...records.map((r) => r.door)] as Array<{ run: (a: string, b?: unknown) => Promise<unknown> }>;
    expect(doors.length).toBeGreaterThan(1);
    for (const d of doors) {
      expect(await d.run("object:job.create", { data: { title: "x" } })).toEqual({ ok: false, message: SAMPLE_REFUSAL });
    }
    onlyDraftReads();
  });

  it("gives each cell its own boundary, and a view that throws shows its error there", () => {
    drawFrame("pkg=x", true);
    const draw = pages.at(-1)!.renderView;
    const ok = draw("jobs");
    expect(isValidElement(ok) && ok.type === LayoutBoundary).toBe(true);
    // An unknown view stays null, so the page still draws its "not built" card.
    expect(draw("ghost")).toBeNull();

    boom.armed = true;
    const broken = draw("boom") as ReactElement<{ layout: string; children: ReactElement<{ error: Error }> }>;
    expect(broken.type).toBe(LayoutBoundary);
    expect(broken.props.layout).toBe("Broken");
    const error = broken.props.children.props.error;
    expect(error.message).toBe("The view boom has no source.");
    const cell = new LayoutBoundary({ layout: "Broken", ...{ children: broken.props.children } });
    cell.state = { ...cell.state, ...caught(error) };
    const html = renderToStaticMarkup(cell.render() as ReactElement);
    expect(html).toContain('role="alert"');
    expect(html).toContain("The view boom has no source.");
    expect(html).toContain("Broken");
  });

  it("keeps the phone drawer inside the frame", () => {
    const html = drawFrame("pkg=x", true, true);
    expect(html).toContain('aria-label="Show pages"');
    // The phone frame has no rail column: the title opens the pages.
    expect(html).not.toContain('aria-label="Pages"');
    expect(drawer.opened).toBe(0);
  });
});

describe("AppPreview", () => {
  const draw = () => renderToStaticMarkup(createElement(AppPreview, { manifest: MANIFEST, hash: "h1", pkg: PKG }));

  it("says that the data is a sample and nothing is saved, with the Desktop and Phone switch", () => {
    const html = draw();
    expect(FRAME_SAMPLE_LABEL).toBe("Sample data. Nothing is saved.");
    expect(html).toContain(FRAME_SAMPLE_LABEL);
    expect(html).toContain("Desktop");
    expect(html).toContain("Phone");
    expect(html).toContain('data-preview-frame="desktop"');
    expect(html).toContain("data-app-bar");
    onlyDraftReads();
  });
});

describe("the live preview read of the app pane (STU-I11b)", () => {
  /** The draft declares one MCP read of a connection. */
  const LIVE_MANIFEST = { ...MANIFEST, actions: [...MANIFEST.actions, { id: "issues", uses: "mcp:github.list_issues" }] };
  const LIVE_BODY = { preview: true, result: { items: [] }, truncated: false, live_from: { server: "github", fetched_at: "2026-12-07T00:00:00+00:00" } };
  const draw = (live: boolean, manifest: unknown = LIVE_MANIFEST) =>
    renderToStaticMarkup(createElement(AppPreview, { manifest, hash: "h1", pkg: PKG, live }));
  const paneDoor = () => adds.at(-1)!.door as StudioDataDoor;

  it("with live false, an mcp read sends nothing and gives no row", async () => {
    const html = draw(false);
    expect(liveDoors.made).toBe(0);
    expect(html).not.toContain("Live data from");
    const door = paneDoor();
    expect(await door.read({ action: "mcp:github.list_issues" })).toEqual([]);
    expect(calls).toEqual([]);
  });

  it("with live true, the only POST is the preview read of the declared mcp action", async () => {
    vi.mocked(globalThis.fetch).mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), method: (init?.method ?? "GET").toUpperCase() });
      return new Response(JSON.stringify(LIVE_BODY), { status: 200 });
    });
    draw(true);
    expect(liveDoors.made).toBeGreaterThan(0);
    const door = paneDoor();
    expect(await door.read({ action: "mcp:github.list_issues" })).toEqual([{ result: { items: [] }, truncated: false }]);
    expect(await door.run("object:job.create", { data: { title: "x" } })).toEqual({ ok: false, message: SAMPLE_REFUSAL });
    expect(await door.read({ action: "object:job.list" })).toHaveLength(SAMPLE_COUNT);
    expect(await door.read({ action: "integration:zoho.push" })).toEqual([]);
    const posts = calls.filter((c) => c.method !== "GET");
    expect(posts).toEqual([{ url: `/api/studio/apps/${PKG}/actions/issues?preview=1`, method: "POST" }]);
    expect(calls.filter((c) => c.method === "GET").every((c) => c.url.includes(`/api/studio/packages/${PKG}/files`))).toBe(true);
  });

  it("on the test door of the one IDE, an mcp read sends nothing, also with live true (STU-RUN-2)", async () => {
    // Task 6019: the Draft view is always on test data, so no read of a draft reaches a connection.
    const testDoor = makeTestDoor("p:h1", frameDoorFields(LIVE_MANIFEST), {});
    renderToStaticMarkup(createElement(AppPreview, { manifest: LIVE_MANIFEST, hash: "h1", pkg: PKG, live: true, testDoor }));
    expect(liveDoors.made).toBe(0);
    expect(paneDoor()).toBe(testDoor);
    expect(await paneDoor().read({ action: "mcp:github.list_issues" })).toEqual([]);
    expect(calls.filter((c) => c.method !== "GET")).toEqual([]);
  });

  it("with live true and no mcp action, the pane still sends only the draft reads", async () => {
    draw(true, MANIFEST);
    const door = paneDoor();
    expect(await door.read({ action: "mcp:github.list_issues" })).toEqual([]);
    onlyDraftReads();
  });

  it("the status node is in the markup with no live answer, and it is empty (I11b-1)", () => {
    const html = draw(true);
    expect(html).toContain(
      `<span role="status" class="text-xs text-muted-foreground">${FRAME_SAMPLE_LABEL}</span>`
      + `<span role="status" class="text-xs text-muted-foreground"></span>`,
    );
  });

  it("the line clears after a failed live read, and stays for a non-network read (I11b-1)", async () => {
    vi.mocked(globalThis.fetch).mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), method: (init?.method ?? "GET").toUpperCase() });
      return new Response(JSON.stringify({ detail: { code: "mcp_tool_error" } }), { status: 502 });
    });
    draw(true);
    const door = paneDoor();
    liveDoors.notLive = 0;
    await door.read({ action: "object:job.list" });
    await door.read({ action: "integration:zoho.push" });
    expect(liveDoors.notLive).toBe(0);
    await door.read({ action: "mcp:github.list_issues" }).catch(() => {});
    expect(liveDoors.notLive).toBe(1);
    // The pane clears its own key only.
    const cur = { key: "k1", server: "github" };
    expect(liveDoors.servers).toEqual(["github"]);
    expect(clearLive(cur, "k1", "github")).toBeNull();
    expect(clearLive(cur, "k2", "github")).toBe(cur);
    expect(clearLive(cur, "k1", "slack")).toBe(cur);
  });

  it("a failed read of another server reports its own server, so the line of the first stays (I11b-1)", async () => {
    vi.mocked(globalThis.fetch).mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), method: (init?.method ?? "GET").toUpperCase() });
      return new Response(JSON.stringify({ detail: { code: "mcp_tool_error" } }), { status: 502 });
    });
    draw(true, { ...LIVE_MANIFEST, actions: [...LIVE_MANIFEST.actions, { id: "chans", uses: "mcp:slack.list_channels" }] });
    await paneDoor().read({ action: "mcp:slack.list_channels" }).catch(() => {});
    expect(liveDoors.servers).toEqual(["slack"]);
    const line = { key: `${PKG}:h1`, server: "github" };
    expect(clearLive(line, line.key, liveDoors.servers[0])).toBe(line);
  });

  it("a live answer adds the line directly after the sample line, and only with live", () => {
    liveDoors.server = "github";
    const html = draw(true);
    expect(liveLine("github")).toBe("Live data from github. Nothing is sent.");
    expect(html).toContain(
      `<span role="status" class="text-xs text-muted-foreground">${FRAME_SAMPLE_LABEL}</span>`
      + `<span role="status" class="text-xs text-muted-foreground">${liveLine("github")}</span>`,
    );
    expect(draw(false)).not.toContain("Live data from");
  });
});

describe("the flag NEXT_PUBLIC_STUDIO_IDE_APP", () => {
  afterEach(() => { vi.unstubAllEnvs(); vi.resetModules(); });
  const drawTab = async () => {
    const { default: PreviewTab } = await import("./components/PreviewTab");
    return renderToStaticMarkup(createElement(PreviewTab, { manifest: MANIFEST, hash: "h1", pkg: PKG, object: null, onObject: () => {} }));
  };

  it("flag off draws the tab as before: the Table and Board preview", async () => {
    vi.resetModules();
    const html = await drawTab();
    expect(html).toContain("Phone width");
    expect(html).toContain('aria-label="Table"');
    expect(html).not.toContain("data-app-preview");
  });

  it("flag on draws the app frame of the draft", async () => {
    vi.stubEnv("NEXT_PUBLIC_STUDIO_IDE_APP", "1");
    vi.resetModules();
    const html = await drawTab();
    expect(html).toContain('data-app-preview="desktop"');
    expect(html).not.toContain("Phone width");
  });
});

describe("the phone frame draws the phone layout (ONE-2 fix round)", () => {
  const src = (rel: string) => readFileSync(new URL(rel, import.meta.url), "utf8");

  it("a part reads the width of its scope, and the window width with no scope", () => {
    const Probe = ({ w }: { w: boolean }) => createElement("i", { "data-narrow": String(useScopedNarrow(w)) });
    expect(renderToStaticMarkup(createElement(Probe, { w: true }))).toContain('data-narrow="true"');
    expect(renderToStaticMarkup(createElement(Probe, { w: false }))).toContain('data-narrow="false"');
    expect(renderToStaticMarkup(nest(ViewModeScope, { mobile: true }, createElement(Probe, { w: false })))).toContain('data-narrow="true"');
    expect(renderToStaticMarkup(nest(ViewModeScope, { mobile: false }, createElement(Probe, { w: true })))).toContain('data-narrow="false"');
  });

  it("the New dialog and the narrow page read the scope", () => {
    expect(src("../../../components/studio/StudioFormDialog.tsx")).toContain("const phone = useScopedNarrow(useBelowSm());");
    expect(src("../../../components/studio/StudioPage.tsx")).toContain("const narrow = useScopedNarrow(useBelowLg());");
  });

  it("a dialog of the phone frame draws in the frame, and every other dialog at the end of the body", () => {
    const modal = src("../../../components/ui/Modal.tsx");
    expect(modal).toContain("<Dialog.Portal container={container ?? undefined}>");
    // The frame of both views, Draft and Live (STU-RUN-2).
    const pane = src("./components/DeviceFrame.tsx");
    expect(pane).toContain("<ModalContainerContext.Provider value={phone ? phoneBox : null}>");
    expect(pane).toContain('contain: "layout paint"');
    for (const view of ["./components/AppPreview.tsx", "./components/LiveApp.tsx"]) expect(src(view)).toContain("<DeviceFrame device={device}>");
  });
});
