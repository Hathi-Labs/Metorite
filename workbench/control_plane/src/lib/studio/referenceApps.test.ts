// @vitest-environment node
/// <reference types="vite/client" />
/**
 * Task 5554 (STU-CF-EX) fence: the reference apps of the template registry
 * (`packages/acb_common/acb_common/studio_templates/<id>/`) run their own tests here, and each screen compiles
 * as Studio compiles it.
 *
 * The files live beside the template manifests, outside `src/`, so no other vitest file and no `tsc` reads them.
 * This file closes that gap:
 *
 *   1. It runs each `screens/<name>/tests/*.test.ts` of each reference app. A test file imports no test library.
 *      Its default export takes `{ test, expect }`, and vitest's `it` and `expect` fit. It runs each
 *      `_checks/<id>/*.test.ts` too: the tests of an app that would take the room of its own files.
 *   2. It compiles each screen with the policy of the Studio compile (`checkFolderScreens`, the check of the
 *      outside kit), on a code-first org.
 *   3. It type-checks each file of each reference app against the types of the kit (`@cc/ui/blocks`), as
 *      `npm run check` of the outside kit does: `studio_kit/types/ui-kit.d.ts`, made from `artifactUiBlocks.ts`.
 *
 *   4. It holds one save to one record after a lost answer (task 6499): each app has the same `lost.ts` and sends each
 *      write through it.
 *
 * Mutations, each turns a case red: break a total in `quote.ts`; import `left-pad` in a screen; pass a number
 * where the kit takes text.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";

import * as esbuild from "esbuild";
import ts from "typescript";
import { describe, expect, it } from "vitest";

import { checkFolderScreens, folderScreenPath } from "./outsideKit/screenCheck";
import { askRefusalSentence } from "@/components/studio/screenAskModel";
import type { ActionResult, Row, StudioDataDoor } from "./dataDoor";
import { mapAnswer } from "./realDoor";
import { memberMessage } from "./screenMemberWords";
import type { compileWithEsbuild } from "./screenCompile";

const APP_ROOT = path.resolve(__dirname, "../../..");
const TEMPLATES = path.resolve(APP_ROOT, "../../packages/acb_common/acb_common/studio_templates");
const KIT_TYPES = path.resolve(APP_ROOT, "../../packages/acb_playbook/acb_playbook/studio_kit/types");
const node = esbuild as unknown as Parameters<typeof compileWithEsbuild>[0];

/** `lost.ts` of each reference app. It imports types only, so it runs here. */
interface LostFile {
  sendOnce: (
    door: StudioDataDoor, lost: Map<string, unknown>, at: string, plan: { action: string; args: Record<string, unknown> },
    keys: readonly string[], known: Iterable<string>,
  ) => Promise<ActionResult & { edited?: boolean }>;
  LOOK_FAILED: string;
}
const lostFiles = import.meta.glob<LostFile>("../../../../../packages/acb_common/acb_common/studio_templates/*/screens/*/lost.ts", { eager: true });

/** `movedOn` of the spares app, of the shipments app, of the visits app and of the surveys app: it knows the refusal of a change that lost the race. */
const sparesData = import.meta.glob<{ movedOn: (message: string | undefined) => boolean }>(
  "../../../../../packages/acb_common/acb_common/studio_templates/spare_parts/screens/parts/data.ts", { eager: true },
);
const shipmentsData = import.meta.glob<{ movedOn: (message: string | undefined) => boolean }>(
  "../../../../../packages/acb_common/acb_common/studio_templates/shipments/screens/shipments/data.ts", { eager: true },
);
const deskData = import.meta.glob<{ placeTaken: (message: string | undefined) => boolean }>(
  "../../../../../packages/acb_common/acb_common/studio_templates/helpdesk/screens/tickets/data.ts", { eager: true },
);
const visitsData = import.meta.glob<{ movedOn: (message: string | undefined) => boolean }>(
  "../../../../../packages/acb_common/acb_common/studio_templates/visits/screens/visits/data.ts", { eager: true },
);
const surveysData = import.meta.glob<{ movedOn: (message: string | undefined) => boolean }>(
  "../../../../../packages/acb_common/acb_common/studio_templates/surveys/screens/surveys/data.ts", { eager: true },
);

type TestKit = { test: typeof it; expect: typeof expect };
const suites = import.meta.glob<{ default: (kit: TestKit) => void }>(
  "../../../../../packages/acb_common/acb_common/studio_templates/*/screens/*/tests/*.test.ts",
  { eager: true },
);
/** Tests of an app that stand outside its folder: an installed app holds at most 256 KiB of files, and its own tests count. */
const moreSuites = import.meta.glob<{ default: (kit: TestKit) => void }>(
  "../../../../../packages/acb_common/acb_common/studio_templates/_checks/*/*.test.ts",
  { eager: true },
);

/** Each reference app: the folder name and its files, at their stored paths. */
function apps(): { name: string; files: Record<string, string> }[] {
  const out: { name: string; files: Record<string, string> }[] = [];
  for (const name of readdirSync(TEMPLATES).sort()) {
    const dir = path.join(TEMPLATES, name);
    if (!statSync(dir).isDirectory() || name === "store" || name.startsWith("_")) continue;
    const files: Record<string, string> = {};
    const walk = (d: string) => {
      for (const entry of readdirSync(d).sort()) {
        const full = path.join(d, entry);
        if (statSync(full).isDirectory()) walk(full);
        else files[path.relative(dir, full).split(path.sep).join("/")] = readFileSync(full, "utf8");
      }
    };
    walk(dir);
    out.push({ name, files });
  }
  return out;
}

const APPS = apps();

describe("the reference apps (task 5554)", () => {
  it("finds the reference apps and a test file in each", () => {
    expect(APPS.map((a) => a.name)).toEqual(expect.arrayContaining(["expenses", "helpdesk", "leave_planner", "purchasing", "quote_builder", "recruiting", "shipments", "spare_parts", "surveys", "visits"]));
    for (const app of APPS) {
      expect(Object.keys(app.files).some((p) => /^screens\/[^/]+\/tests\/[^/]+\.test\.ts$/.test(p)), app.name).toBe(true);
    }
    expect(Object.keys(suites).length).toBeGreaterThanOrEqual(APPS.length);
    expect(Object.keys(moreSuites).length).toBeGreaterThan(0);
  });

  for (const [file, mod] of Object.entries({ ...suites, ...moreSuites })) {
    describe(file.split("studio_templates/")[1], () => {
      mod.default({ test: it, expect });
    });
  }

  for (const app of APPS) {
    it(`${app.name}: each screen compiles as Studio compiles it on a code-first org`, async () => {
      const folder = Object.fromEntries(Object.entries(app.files).map(([p, t]) => [folderScreenPath(p), t]));
      const out = await checkFolderScreens(node, folder, true);
      expect(out.screens.length).toBeGreaterThan(0);
      expect(out.lines).toEqual([]);
    }, 60_000);
  }

  it("each file of each reference app type-checks against the kit", () => {
    const roots = [path.join(KIT_TYPES, "cc.d.ts"), ...APPS.flatMap((app) =>
      Object.keys(app.files).filter((p) => /\.tsx?$/.test(p)).map((p) => path.join(TEMPLATES, app.name, p))),
      ...Object.keys(moreSuites).map((p) => path.join(TEMPLATES, p.split("studio_templates/")[1]))];
    const types = path.join(APP_ROOT, "node_modules/@types");
    const program = ts.createProgram(roots, {
      strict: true, noEmit: true, skipLibCheck: true, isolatedModules: true, esModuleInterop: true,
      target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.ESNext, moduleResolution: ts.ModuleResolutionKind.Bundler,
      jsx: ts.JsxEmit.ReactJSX, lib: ["lib.dom.d.ts", "lib.dom.iterable.d.ts", "lib.esnext.d.ts"], resolveJsonModule: true,
      baseUrl: APP_ROOT, typeRoots: [types], types: [],
      paths: {
        "@cc/ui/blocks": [path.join(KIT_TYPES, "ui-kit.d.ts")],
        react: ["./node_modules/@types/react/index.d.ts"],
        "react/jsx-runtime": ["./node_modules/@types/react/jsx-runtime.d.ts"],
      },
    });
    const ours = (f?: ts.SourceFile) => !!f && path.resolve(f.fileName).startsWith(TEMPLATES);
    const problems = ts.getPreEmitDiagnostics(program).filter((d) => ours(d.file)).map((d) => {
      const at = d.file && d.start !== undefined ? d.file.getLineAndCharacterOfPosition(d.start) : { line: 0, character: 0 };
      return `${path.relative(TEMPLATES, d.file!.fileName)}:${at.line + 1}:${at.character + 1} ${ts.flattenDiagnosticMessageText(d.messageText, "\n")}`;
    });
    expect(problems).toEqual([]);
  }, 120_000);
});

// Task 6499. A save whose answer is lost never makes a second record. Mutations, each turns a case red: send again with
// no look; take a record that the page held before; send when the look fails; call `door.run` in an app.
describe("one save makes one record (task 6499)", () => {
  const create = (data: Record<string, unknown>) => ({ action: "object:claim.create", args: { data } });
  const KEYS = ["number", "title"];
  const CLAIM = { number: "EXP-7", title: "Taxi", total: 100 };

  /** A store that keeps each create, and a door that loses the answers that `lose` names (counted from 1). */
  function world(opts: { lose?: number[]; drop?: number[]; rows?: Row[]; readFails?: () => boolean } = {}) {
    const rows: Row[] = [...(opts.rows ?? [])];
    const reads: unknown[] = [];
    let sends = 0;
    const door: StudioDataDoor = {
      scope: "t",
      read: async (source) => {
        reads.push(source);
        if (opts.readFails?.()) throw new Error("offline");
        return rows;
      },
      run: async (action, args) => {
        sends += 1;
        if (opts.drop?.includes(sends)) return { ok: false, unsure: true };
        if (/create$/.test(action)) rows.push({ id: `r${sends}`, ...(args?.data as Record<string, unknown>) } as Row);
        return opts.lose?.includes(sends) ? { ok: false, unsure: true } : { ok: true, data: { record: { id: `r${sends}` } } };
      },
    };
    return { door, rows, reads, sends: () => sends };
  }

  it("each app holds the same lost.ts, and sends each write through it", () => {
    const copies = APPS.map((a) => Object.entries(a.files).filter(([p]) => /^screens\/[^/]+\/lost\.ts$/.test(p)).map(([, t]) => t));
    expect(copies.map((c) => c.length)).toEqual(APPS.map(() => 1));
    expect(new Set(copies.flat()).size).toBe(1);
    for (const app of APPS) {
      const code = Object.entries(app.files).filter(([p]) => /\.tsx?$/.test(p) && !/\/tests\/|\/lost\.ts$/.test(p));
      expect(code.filter(([, t]) => /door\.run\(/.test(t)).map(([p]) => p), app.name).toEqual([]);
      expect(code.some(([, t]) => /sendOnce\(/.test(t) && /\.unsure\)/.test(t)), app.name).toBe(true);
    }
  });

  const { sendOnce, LOOK_FAILED } = Object.values(lostFiles)[0];

  it("a lost answer of a create that was stored is a success with its id", async () => {
    const w = world({ lose: [1] });
    expect(await sendOnce(w.door, new Map(), "new-1", create(CLAIM), KEYS, [])).toEqual({ ok: true, data: { id: "r1" } });
    expect(w.reads).toEqual([{ action: "object:claim.list", args: { filter: [{ field: "number", op: "eq", value: "EXP-7" }], limit: 100, offset: 0 } }]);
    expect(w.rows).toHaveLength(1);
  });

  it("a second save finds the record of the first one, sends nothing, and says when the member typed more", async () => {
    for (const [again, edited] of [[CLAIM, false], [{ ...CLAIM, title: "Taxi and bus" }, true]] as const) {
      let offline = true;
      const w = world({ lose: [1], readFails: () => offline });
      const lost = new Map<string, unknown>();
      expect((await sendOnce(w.door, lost, "new-1", create(CLAIM), KEYS, [])).unsure).toBe(true);
      // The look fails too, so the page cannot know. It sends nothing.
      expect(await sendOnce(w.door, lost, "new-1", create(again), KEYS, [])).toEqual({ ok: false, unsure: true, message: LOOK_FAILED });
      offline = false;
      expect(await sendOnce(w.door, lost, "new-1", create(again), KEYS, [])).toEqual({ ok: true, data: { id: "r1" }, edited });
      expect([w.rows.length, w.sends()]).toEqual([1, 1]);
    }
  });

  it("a create that never arrived goes again, and makes one record", async () => {
    const w = world({ drop: [1] });
    const lost = new Map<string, unknown>();
    expect((await sendOnce(w.door, lost, "new-1", create(CLAIM), KEYS, [])).unsure).toBe(true);
    expect((await sendOnce(w.door, lost, "new-1", create(CLAIM), KEYS, [])).ok).toBe(true);
    expect(w.rows).toHaveLength(1);
    expect(lost.size).toBe(0);
  });

  it("a record that the page held before, or another title, is not the lost one", async () => {
    const rows = [{ id: "old", ...CLAIM }, { id: "other", number: "EXP-7", title: "Hotel" }] as unknown as Row[];
    const w = world({ drop: [1], rows });
    expect((await sendOnce(w.door, new Map(), "new-1", create(CLAIM), KEYS, ["old"])).unsure).toBe(true);
  });

  // The review of task 6499. Mutations: drop the test of `at` in `sendOnce`; drop the author from the keys of an app.
  it("a lost create of one form never counts for the next form", async () => {
    let offline = true;
    const w = world({ lose: [1], readFails: () => offline });
    const lost = new Map<string, unknown>();
    expect((await sendOnce(w.door, lost, "new-1", create(CLAIM), KEYS, [])).unsure).toBe(true);
    offline = false;
    const other = { number: "EXP-8", title: "Hotel" };
    expect(await sendOnce(w.door, lost, "new-2", create(other), KEYS, [])).toEqual({ ok: true, data: { record: { id: "r2" } } });
    expect(w.rows.map((r) => (r as Record<string, unknown>).title)).toEqual(["Taxi", "Hotel"]);
  });

  // Mutation: keep one lost write for the page and not one for each form.
  it("a lost write of another form does not replace the lost create of this one", async () => {
    let offline = true;
    const w = world({ lose: [1], drop: [2], readFails: () => offline });
    const lost = new Map<string, unknown>();
    await sendOnce(w.door, lost, "request-1", create(CLAIM), KEYS, []);
    await sendOnce(w.door, lost, "a", { action: "object:claim.update", args: { id: "a", data: {} } }, KEYS, []);
    offline = false;
    expect(await sendOnce(w.door, lost, "request-1", create(CLAIM), KEYS, [])).toEqual({ ok: true, data: { id: "r1" }, edited: false });
    expect(w.sends()).toBe(2);
  });

  it("a number that the member changed counts as an edit, and the next number of a sample copy does not", async () => {
    for (const [at, edited] of [["new-1", true], ["copy-1", false]] as const) {
      let offline = true;
      const w = world({ lose: [1], readFails: () => offline });
      const lost = new Map<string, unknown>();
      await sendOnce(w.door, lost, at, create(CLAIM), KEYS, []);
      offline = false;
      expect(await sendOnce(w.door, lost, at, create({ ...CLAIM, number: "EXP-9" }), KEYS, [])).toEqual({ ok: true, data: { id: "r1" }, edited });
    }
  });

  it("a record of another member with the same number is not the lost one, and each app names the author", async () => {
    const w = world({ drop: [1], rows: [{ id: "b", ...CLAIM, claimant_email: "b@example.com" }] as unknown as Row[] });
    const mine = create({ ...CLAIM, claimant_email: "a@example.com" });
    expect((await sendOnce(w.door, new Map(), "new-1", mine, [...KEYS, "claimant_email"], [])).unsure).toBe(true);
    for (const [app, author] of [["expenses", "claimant_email"], ["purchasing", "requester_email"], ["helpdesk", "opened_by_email"], ["recruiting", "added_by_email"], ["spare_parts", "added_by_email"], ["shipments", "added_by_email"], ["visits", "added_by_email"], ["surveys", "added_by_email"]]) {
      const files = APPS.find((a) => a.name === app)!.files;
      const send = Object.entries(files).find(([p]) => /\/index\.tsx$/.test(p))![1].split("sendOnce(door,")[1].slice(0, 400);
      expect(send, app).toContain(`"${author}"`);
    }
  });

  it("a lost update stays unsure, and a refusal keeps its words and reads nothing", async () => {
    const w = world({ lose: [1] });
    const lost = new Map<string, unknown>();
    expect((await sendOnce(w.door, lost, "new-1", { action: "object:claim.update", args: { id: "a", data: {} } }, KEYS, [])).unsure).toBe(true);
    expect(lost.get("new-1")).toMatchObject({ data: null });
    const no = { ...w.door, run: async () => ({ ok: false, message: "The member declined this change." }) };
    expect(await sendOnce(no, new Map(), "new-1", create(CLAIM), KEYS, [])).toEqual({ ok: false, message: "The member declined this change." });
    expect(w.reads).toEqual([]);
  });
});

// Tasks 6735 and 6888. A record from before the rule of the store can hold one file twice. A write names each file once, so a
// compare with the stored record holds. Mutation: map the files with no Set in one of the apps.
const fileData = import.meta.glob<{ filesValue: (files: readonly { key: string; id: string | null; name: string; mime: string; size: number }[]) => { id: string }[] }>([
  "../../../../../packages/acb_common/acb_common/studio_templates/{spare_parts,shipments,visits,helpdesk}/screens/*/data.ts",
], { eager: true });
it("Spares, Shipments, Field visits and Support desk send each file once, in its first place", () => {
  const file = (id: string | null, key: string) => ({ key, id, name: "sign.jpg", mime: "image/jpeg", size: 1 });
  expect(Object.keys(fileData).length).toBe(4);
  for (const [at, mod] of Object.entries(fileData)) {
    expect(mod.filesValue([file("a", "1"), file("b", "2"), file("a", "3"), file(null, "4")]), at).toEqual([{ id: "a" }, { id: "b" }]);
  }
});

// Task 6735. A lost reply of the Support desk and its second try name one place, and the store refuses the second.
it("the Support desk knows a taken place by the words of its rule", () => {
  const manifest = JSON.parse(readFileSync(path.join(TEMPLATES, "helpdesk.json"), "utf8")) as { objects: { name: string; rules?: { name: string; message: string }[] }[] };
  const rule = manifest.objects.find((o) => o.name === "ticket_reply")!.rules!.find((r) => r.name === "one_entry_at_a_time")!;
  const body = { detail: { code: "rule_refused", rule: rule.name, message: `Line 1 of \`replies\`: Rule \`${rule.name}\` of object \`ticket_reply\`: ${rule.message}`, fieldErrors: [] } };
  const words = memberMessage("door_refused", askRefusalSentence({ ...mapAnswer(422, body), status: 422 }));
  expect([words, Object.values(deskData)[0].placeTaken(words)]).toEqual([rule.message, true]);
});

// Tasks 6678, 6713, 6730 and 6746. The store refuses the second of two changes of one stock, of one shipment, of one visit, or of one survey. The app then reads the part again, so it must know
// the refusal by the words that reach a screen. Mutations: reword the rule in the manifest; drop `ruleSentence`.
describe.each([
  { file: "spare_parts.json", lines: "part_move", field: "moves", data: sparesData },
  { file: "shipments.json", lines: "shipment_event", field: "events", data: shipmentsData },
  { file: "visits.json", lines: "visit_line", field: "lines", data: visitsData },
  { file: "surveys.json", lines: "survey_line", field: "lines", data: surveysData },
])("a change that lost the race in $file (tasks 6678, 6713, 6730 and 6746)", ({ file, lines, field, data }) => {
  const manifest = JSON.parse(readFileSync(path.join(TEMPLATES, file), "utf8")) as { objects: { name: string; rules?: { name: string; message: string }[] }[] };
  const rule = manifest.objects.find((o) => o.name === lines)!.rules!.find((r) => r.name === "one_change_at_a_time")!;
  const movedOn = Object.values(data)[0].movedOn;

  it("the app knows the words of the rule as the store sends them", () => {
    const body = { detail: { code: "rule_refused", rule: rule.name, message: `Line 1 of \`${field}\`: Rule \`${rule.name}\` of object \`${lines}\`: ${rule.message}`, fieldErrors: [] } };
    const words = memberMessage("door_refused", askRefusalSentence({ ...mapAnswer(422, body), status: 422 }));
    expect(words).toBe(rule.message);
    expect(movedOn(words)).toBe(true);
    expect(movedOn("This record changed after the card was made, so ask for the change again.")).toBe(true);
    expect([movedOn("The stock cannot go below 0."), movedOn(undefined)]).toEqual([false, false]);
  });
});
