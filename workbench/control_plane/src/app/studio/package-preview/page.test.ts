/**
 * STU-D2b-1 fence: the package preview route is gated, and no pane lists it.
 *
 * A route with no entry in `HREF_FEATURES` is unguarded (`access.ts`), so the
 * longest-prefix match of `/studio` has to reach it.
 *
 * Mutation 1: give `/studio/package-preview` a nav entry in `nav.ts`. "is in no
 * nav pane" turns red.
 * Mutation 2: add a feature override that maps the route to no feature, or move
 * the route out of `/studio`. "is gated by the feature of /studio" turns red.
 * Mutation 3: import `buildPage` or `pageModel` into the page. "builds no
 * view-to-node mapper" turns red.
 */
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { featureForPath } from "@/lib/access";
import { PANES } from "@/lib/nav";
import { computedKeys } from "@/lib/studio/inlineEdit";
import {
  VIEWER_NO_OBJECT, fieldSpecs, formFields, missingObjectNote, pickObject, previewControls, previewHref, recordTitle,
  tableFields,
} from "@/lib/studio/packagePreview";

const page = readFileSync(new URL("./page.tsx", import.meta.url), "utf8").replace(/\r\n/g, "\n");

describe("/studio/package-preview", () => {
  it("draws the end-date bar of the package (PKG-10e-2)", () => {
    expect(page).toContain('import PackageLifetimeBar from "@/components/studio/PackageLifetimeBar"');
    expect(page).toContain("{INSTALL_WORDS_ON ? null : <PackageLifetimeBar pkg={pkg} />}");
  });

  // STU-LAND (task 5554). Mutation: drop `INSTALL_WORDS_ON &&` from the owner bar -> red.
  it("draws the install button and the end date in the app bar only with the plain-words flag (STU-UX-1)", () => {
    expect(page).toContain('import AppInstallBar from "@/components/studio/AppInstallBar"');
    expect(page).toContain("{INSTALL_WORDS_ON && <AppInstallBar pkg={pkg}");
    expect(page.match(/<AppInstallBar /g)).toHaveLength(1);
  });

  it("is gated by the feature of /studio", () => {
    const studio = featureForPath("/studio");
    expect(studio).toBeTruthy();
    expect(featureForPath("/studio/package-preview")).toBe(studio);
  });

  it("is in no nav pane", () => {
    expect(PANES.some((p) => p.href.startsWith("/studio/package-preview"))).toBe(false);
  });

  it("builds no view-to-node mapper and reads no page of the manifest", () => {
    expect(page).not.toMatch(/pageModel|buildPage|renderView|manifest\.(views|pages)/);
  });

  // STU-AF1: the fence above stays whole for page.tsx. The page model sits in AppFrame.tsx only,
  // and page.tsx reaches it under one build-time flag that is off by default.
  it("hands the app to AppFrame only under NEXT_PUBLIC_STUDIO_APP_FRAME, off by default", () => {
    expect(page).toContain('import AppFrame, { framedNow } from "./AppFrame"');
    expect(page).toContain('process.env.NEXT_PUBLIC_STUDIO_APP_FRAME === "1"');
    expect(page).toMatch(/if \(APP_FRAME\) \{\s*return <>\s*<LayoutProbe draftHash=\{detail\.data\.draftHash\} \/>\s*<AppFrame /);
    // The flag-off path is the object preview: its sections are still in the page.
    for (const section of ['aria-label="Table"', 'aria-label="Board"', 'aria-label="Form"', 'aria-label="Detail"']) {
      expect(page).toContain(section);
    }
  });

  it("keeps the page model in AppFrame.tsx, which draws no shell part and no rail", () => {
    const frame = readFileSync(new URL("./AppFrame.tsx", import.meta.url), "utf8").replace(/\r\n/g, "\n");
    expect(frame).toContain("buildPage");
    expect(frame).toContain("<StudioPage");
    expect(frame).toContain("mapView(");
    expect(frame).not.toMatch(/NotificationBell|<AgentChat|keydown|CommandPalette|RailRow|<Modal/);
  });

  // STU-AF2b: the layout shell draws the rail and takes no page model.
  it("keeps StudioAppFrame free of the page model", () => {
    const shell = readFileSync(new URL("../../../components/studio/StudioAppFrame.tsx", import.meta.url), "utf8");
    expect(shell).not.toMatch(/pageModel|buildPage|viewBlocks/);
  });

  it("AppFrame hides the write controls from a viewer (J2a)", () => {
    const frame = readFileSync(new URL("./AppFrame.tsx", import.meta.url), "utf8").replace(/\r\n/g, "\n");
    expect(frame).toContain("controls.owner ? (");
    expect(frame).toContain("const words = readOnlyWords({ ...controls, objects: detail.objects });");
    expect(frame).toContain("{words}</span>");
    expect(frame).toContain("owner: controls.owner");
  });

  // STU-B6c-3b. Mutation: drop `onDone={rereadNeeds}` from a mount, or the invalidate of the
  // needs key, and this turns red. The needs row names a group scope with `&scope=`.
  it("tells the shell to read the needs list again after a consent or a withdraw", () => {
    expect(page.match(/<RunAsConsent pkg=\{pkg\} scope=\{scope\} onDone=\{rereadNeeds\} \/>/g)).toHaveLength(3);
    expect(page).toContain("invalidate(NEEDS_CACHE);");
    expect(page).toContain('params.get("scope")?.startsWith("group:")');
  });

  // STU-B6c-3b review R1. Mutation: drop the mount from the `above` of AppFrame, and this turns red.
  it("shows the consent line in the app frame too, under the screen switch", () => {
    const frame = page.slice(page.indexOf("if (APP_FRAME) {"), page.indexOf("if (!object) {"));
    expect(frame).toMatch(/above=\{controls\.owner \|\| RUN_AS_LINE \? <>/);
    expect(frame).toContain("<RunAsConsent pkg={pkg} scope={scope} onDone={rereadNeeds} />");
    expect(page).toContain("runAsConsentOn(process.env.NEXT_PUBLIC_STUDIO_RUN_AS_CONSENT)");
  });

  it("mounts no shell part of its own", () => {
    expect(page).not.toMatch(/NotificationBell|<AgentChat|keydown|CommandPalette/);
  });

  it("puts Delete in the Detail sheet and no delete in the Table", () => {
    const detail = page.slice(page.indexOf('aria-label="Detail"'));
    expect(detail).toContain("<DeleteRecordButton");
    const table = page.slice(page.indexOf('aria-label="Table"'), page.indexOf('aria-label="Form"'));
    expect(table).not.toContain("DeleteRecordButton");
  });
});

describe("the preview model", () => {
  const object = {
    id: "o", name: "visit", label: "Visit", rules: [],
    fields: [
      { key: "title", type: "text", label: "Title", required: true, many: false, options: null, to: null, hot: false },
      { key: "tags", type: "multiSelect", label: null, required: false, many: false, options: ["A"], to: null, hot: false },
      { key: "bad", type: "formula", label: null, required: false, many: false, options: null, to: null, hot: false },
    ],
  };
  it("reads the fields of an object row, and drops a type it does not know", () => {
    const f = fieldSpecs(object);
    expect(f.map((x) => x.key)).toEqual(["title", "tags"]);
    expect(f[0]).toMatchObject({ key: "title", type: "text", label: "Title", required: true });
    expect(f[1].options).toEqual(["A"]);
  });
  it("cuts the Table to eight columns", () => {
    const many = Array.from({ length: 12 }, (_, i) => ({ key: `f${i}`, type: "text" as const }));
    expect(tableFields(many)).toHaveLength(8);
  });
  it("keeps a long text out of the Table columns", () => {
    const f = [{ key: "a", type: "text" as const }, { key: "n", type: "longText" as const }];
    expect(tableFields(f).map((x) => x.key)).toEqual(["a"]);
  });
  it("names a record by its first text field, else its id", () => {
    const f = fieldSpecs(object);
    expect(recordTitle(f, { id: "r1", title: "Press" })).toBe("Press");
    expect(recordTitle(f, { id: "r1" })).toBe("r1");
  });
  it("picks the named object, else the first", () => {
    const a = { ...object, name: "a" };
    const b = { ...object, name: "b" };
    expect(pickObject([a, b], "b")?.name).toBe("b");
    expect(pickObject([a, b], "zzz")?.name).toBe("a");
    expect(pickObject([], null)).toBeUndefined();
  });
  it("builds the href with the query", () => {
    expect(previewHref("p1", "visit")).toBe("/studio/package-preview?pkg=p1&object=visit");
    expect(previewHref("p1")).toBe("/studio/package-preview?pkg=p1");
  });
});

describe("fix round 1: the Forms, the door and the object pick", () => {
  const fields = [
    { key: "qty", type: "number" as const }, { key: "price", type: "number" as const },
    { key: "total", type: "number" as const },
  ];
  const rules = [{ name: "t", kind: "formula", target: "total", expr: {} }, { kind: "rollup", target: "sum" }];
  it("a Form never holds a computed field, and the Detail sheet keeps it", () => {
    expect(formFields(fields, computedKeys(rules)).map((f) => f.key)).toEqual(["qty", "price"]);
    expect(formFields(fields, computedKeys([])).map((f) => f.key)).toEqual(["qty", "price", "total"]);
  });
  it("both Form mounts take the filtered fields and the Detail takes all but a lines field", () => {
    const forms = page.match(/<StudioForm[^>]*?fields=\{[^}]*\}/g) ?? [];
    expect(forms).toHaveLength(2);
    for (const f of forms) expect(f).toContain("fields={formFields(");
    // C13: the one Detail mount skips a lines relation through detailFields.
    expect(page).toContain("<StudioDetail fields={detailFields(fields)}");
  });
  it("the page keeps one door through a re-read of the package", () => {
    expect(page).toContain("createDoorKeeper");
    expect(page).not.toMatch(/useMemo\(\s*\(\) => \(detail\.data \? createRealDoor/);
  });
  it("the Table header does not say the read error a second time", () => {
    expect(page).not.toContain("error={rows.error}");
  });
  it("says so when the query names no object", () => {
    const objects = [{ name: "visit", label: "Visit" }, { name: "site", label: null }] as never;
    expect(missingObjectNote(objects, "nope")).toBe("This app has no records with the name nope. This page shows Visit.");
    expect(missingObjectNote(objects, "site")).toBeNull();
    expect(missingObjectNote(objects, null)).toBeNull();
    expect(page).toContain("missingObjectNote(");
  });
});

/**
 * J2a: a viewer reads an app that another member owns, through an install.
 * SHARE-1f-2: with `can`, a viewer also gets each write of its roles (`memberCan.test.ts`).
 * Mutation 1: build the door from `detail.data.actions`. "the door of the page holds
 * the actions of previewControls" turns red. Mutation 2: drop one `controls.owner`
 * guard. "each owner control sits behind controls.owner" turns red.
 */
describe("J2a: a viewer gets the reads only", () => {
  const ACTIONS = [
    { id: "find", uses: "object:visit.list" }, { id: "peek", uses: "object:visit.get" },
    { id: "add", uses: "object:visit.create" }, { id: "change", uses: "object:visit.update" },
    { id: "remove", uses: "object:visit.delete" },
  ];
  it("the owner keeps every action, and a viewer keeps the list and the get", () => {
    expect(previewControls("owner", ACTIONS)).toEqual({ owner: true, actions: ACTIONS });
    const viewer = previewControls("viewer", ACTIONS);
    expect(viewer.owner).toBe(false);
    expect(viewer.actions.map((a) => a.id)).toEqual(["find", "peek"]);
    expect(previewControls("viewer", undefined).actions).toEqual([]);
  });
  it("the door of the page holds the actions of previewControls", () => {
    expect(page).toContain("keeper(pkg, controls.actions, false, d.connectionReads)");
    expect(page).not.toContain("keeper(pkg, detail.data.actions)");
    expect(page).toContain("verbMap(controls.actions)[`object:${object.name}.update`]");
    expect(page).not.toContain("verbMap(detail.data?.actions)");
  });
  it("each owner control sits behind controls.owner", () => {
    // The nearest guard before each control is an open `controls.owner ? (`, with no close between.
    const guarded = (marker: string) => {
      const at = page.indexOf(marker);
      expect(at, marker).toBeGreaterThan(0);
      const before = page.slice(0, at);
      const open = before.lastIndexOf("controls.owner ? (");
      expect(open, marker).toBeGreaterThan(0);
      expect(before.slice(open), marker).not.toMatch(/\) : /);
    };
    // SHARE-1f-2: the record controls follow `mayWrite` in place of the owner (`memberCan.test.ts`).
    for (const marker of ['icon="Code"', "<DeletePackageButton"]) {
      guarded(marker);
    }
    expect(page.match(/<DeletePackageButton/g)).toHaveLength(1);
    expect(page.match(/Open in Studio IDE/g)).toHaveLength(1);
  });
  it("a viewer reads one plain line, and an empty app names the owner", () => {
    expect(page).toContain("{writesAny(controls) || seesNothing(controls, detail.data.objects) ? null : <span role=\"status\"");
    expect(page).toContain("{readOnlyWords({ ...controls, objects: detail.data.objects })}");
    // SHARE-1g-2: with the frame off, a member who does not read the object gets the sentence, and no read goes out.
    expect(page).toContain("{hidden ? (");
    expect(page).toContain("door && object && canList && !hidden && !APP_FRAME ?");
    expect(page).toContain("const hidden = !!d && !!object && hidesRecords(controls, object.name, d.objects);");
    expect(page).toContain("VIEWER_NO_OBJECT");
    expect(VIEWER_NO_OBJECT).toMatch(/owner/);
  });
});

describe("STU-D5-W2: the frame draws a calendar view", () => {
  const frame = readFileSync(new URL("./AppFrame.tsx", import.meta.url), "utf8").replace(/\r\n/g, "\n");
  it("draws StudioCalendar for the calendar model and opens a record in the panel", () => {
    expect(frame).toContain('case "calendar":');
    expect(frame).toContain("<StudioCalendar model={model} door={door}");
    expect(frame).toContain("openRecord(s, model.object, rid)");
  });
});

// STU-LAND (task 5554), items 9 and 3 of the verifier: the mixed state (custom screens on, the org off code first).
describe("the app page and the IDE off the code-first fact", () => {
  it("reads the real door for a draft, as on main, and shows no sample line", () => {
    // Mutation: read the sample door or draw the draft line with the fact off -> red.
    expect(page).toContain("const codeFirst = useStudioCodeFirstOn();");
    expect(page).toContain(": codeFirst ? pageDoorFor(pkg, d, () => keeper(pkg, controls.actions, true, d.connectionReads)) : keeper(pkg, controls.actions, false, d.connectionReads))");
    expect(page).toContain("const draftLine = codeFirst && d?.draft && !look ?");
  });
  // STU-RUN-2 (task 6019). Mutation: read `getPackage` with no check of the probe. The page then draws the draft
  // of the owner on the real door again (the hole of review P2-1 of PR 4257). Red.
  it("draws the published version for each member, and the draft only in a frame of the layout probe", () => {
    expect(page).toContain("if (!look) return getLivePackage(pkg);");
    expect(page.match(/\bgetPackage\(/g)).toHaveLength(1);
    expect(page).toContain("const look = draftProbeOn(search, framed);");
    expect(page).toContain('look && d.access === "owner" ? draftDoorFor(pkg, d, codeFirst)');
  });
  it("mounts no hidden check in the IDE, so no check that main never wrote is stored", () => {
    const ide = readFileSync(new URL("../build/page.tsx", import.meta.url), "utf8").replace(/\r\n/g, "\n");
    expect(ide).toContain("const checker = CODE_SCREENS_ON && codeFirst ? <DraftScreenChecker pkg={pkg} /> : null;");
    expect(ide).toContain("const codeFirst = useStudioCodeFirstOn();");
  });
});
