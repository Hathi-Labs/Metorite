/**
 * The photo button of an item in the Site survey app (task 6746): a wait, a failed upload and a full list show at the
 * item that asked. The first version drew them on the Photos tab only, so a surveyor went on without the photo.
 *
 * It stands here and not in `_checks/surveys/`, because a file outside the app root finds no `react`. esbuild bundles
 * `work.tsx` with the kit, as the Studio compile does, and the first render gives the markup.
 *
 * Mutation: draw the state of a pick only in `PickButton`. The first two cases go red.
 */
import path from "node:path";
import { createRequire } from "node:module";

import * as esbuild from "esbuild";
import { beforeAll, describe, expect, it } from "vitest";

const APP_ROOT = path.resolve(__dirname, "../../..");
const SCREEN = path.resolve(APP_ROOT, "../../packages/acb_common/acb_common/studio_templates/surveys/screens/surveys");

type Raw = Record<string, unknown>;
interface Bundle {
  WorkCard: unknown;
  createElement: (kind: unknown, props: Raw) => unknown;
  renderToStaticMarkup: (node: unknown) => string;
  surveyFormOf: (row: Raw, parts: Raw) => Raw;
  noBoxes: () => Raw;
  noWork: () => Raw;
  photoLimit: (form: unknown, work: unknown) => string;
}
let kit: Bundle;
let form: Raw;

beforeAll(async () => {
  const out = await esbuild.build({
    stdin: {
      contents: `export { createElement } from "react"; export { renderToStaticMarkup } from "react-dom/server";
        export { WorkCard } from ${JSON.stringify(path.join(SCREEN, "work.tsx"))}; export { surveyFormOf, noBoxes, noWork, photoLimit } from ${JSON.stringify(path.join(SCREEN, "data.ts"))};`,
      resolveDir: APP_ROOT,
      loader: "ts",
    },
    bundle: true, write: false, platform: "node", format: "cjs", jsx: "automatic", tsconfig: path.join(APP_ROOT, "tsconfig.json"), nodePaths: [path.join(APP_ROOT, "node_modules")], logLevel: "silent",
  });
  const mod = { exports: {} as unknown };
  new Function("module", "exports", "require", out.outputFiles[0].text)(mod, mod.exports, createRequire(path.join(APP_ROOT, "package.json")));
  kit = mod.exports as Bundle;
  form = kit.surveyFormOf({ id: "s1", code: "S-7K3QD", site: "Roof", day: "2026-12-24", status: "in progress", line_count: 1 }, {
    checks: [{ id: "c1", position: 1, label: "Fence" }, { id: "c2", position: 2, label: "Ladder", answer: "ok" }], readings: [], photos: [], lines: [],
  });
}, 120_000);

const none = () => {};
const shown = (change: Raw, tab = "checklist") => kit.renderToStaticMarkup(kit.createElement(kit.WorkCard, {
  door: { pickFile: none }, form, sample: false, busy: false, off: false, resting: false, tab, onTab: none, boxes: kit.noBoxes(), onBoxes: none, onWork: () => true, full: "", problems: {},
  onSave: none, onFinish: none, picking: false, pickError: null, pickAt: "", onPick: none, onSkipPick: none, ...change,
}));
const count = (html: string, text: string) => html.split(text).length - 1;

describe("the photo button of an item", () => {
  // "Ladder" has its answer already, so its row is closed. A wait or an error opens it.
  it.each([["c1", "Fence"], ["c2", "Ladder"]])("shows the wait and the error at the item that asked: %s", (pickAt, label) => {
    const card = (html: string) => html.slice(html.indexOf(`role="group" aria-label="${label}"`));
    const wait = shown({ picking: true, pickAt });
    expect(wait).toContain(`role="group" aria-label="${label}"`);
    expect([count(wait, "Waiting for the file"), count(card(wait), "Waiting for the file"), count(card(wait), "Skip this file")]).toEqual([1, 1, 1]);
    const failed = shown({ pickError: "The file did not upload.", pickAt });
    expect([count(failed, "The file did not upload."), count(card(failed), "The file did not upload.")]).toEqual([1, 1]);
  });

  it.each(["checklist", "measure", "photos", "finish"])("says the wait and the error once on the tab %s, because each Save waits for the file", (tab) => {
    for (const pickAt of ["", "c1", "gone"]) {
      expect([pickAt, count(shown({ picking: true, pickAt }, tab), "Waiting for the file")]).toEqual([pickAt, 1]);
      expect([pickAt, count(shown({ pickError: "No connection.", pickAt }, tab), "No connection.")]).toEqual([pickAt, 1]);
    }
  });

  it("has words for a full save and for a full survey, once", () => {
    const work = (n: number) => ({ ...kit.noWork(), photos: Array.from({ length: n }, (_, i) => ({ key: `k${i}`, id: `f${i}`, name: "", label: "", item: "", of: "", at: "" })) });
    const old = (n: number) => ({ last: { checks: 0, readings: 0, photos: n } });
    expect([kit.photoLimit(old(0), work(14)), kit.photoLimit(old(99), work(0))]).toEqual(["", ""]);
    const full = kit.photoLimit(old(0), work(15));
    expect(full).toContain("One save takes 15 new photos.");
    expect(kit.photoLimit(old(99), work(1))).toContain("A survey holds at most 100 photos");
    expect(count(shown({ boxes: { ...kit.noBoxes(), work: work(15) }, pickError: full }, "photos"), "One save takes 15 new photos.")).toBe(1);
  });
});
