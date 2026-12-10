/**
 * STU-L1a fence: the preview of custom screens is gated, dark, and in no pane.
 * A route with no entry in `HREF_FEATURES` is unguarded (`access.ts`), so the
 * longest-prefix match of `/studio` has to reach it.
 *
 * Mutations, each turns a case red:
 *   - read the flag as `!== "0"` -> "is off unless the flag is 1".
 *   - feed a screen from a package route -> "runs only screens of the repo".
 *
 * G16b-2 (task 5072): the author compile of `?pkg=`. Its states live in
 * `draftPageState` (`lib/studio/draftScreens.ts`), so this node suite drives them.
 *   - read the files for a viewer -> "a viewer reads no file and compiles nothing".
 *   - compile on `code_paused` -> "code_paused compiles nothing".
 *   - draw the fixture under `?pkg=` -> "with ?pkg= no fixture and no repo screen draws".
 *
 * G16c-2 (task 5162): the check PUT and the read each 10 s.
 *   - drop `mayStoreChecks(now)` from `record` -> "sends each result through the send ledger".
 *   - send the due checks with no gate -> "sends each due check on a poll tick".
 *   The ledger itself (once, again after a fault, again before the TTL, final refusals) is
 *   fenced by behaviour in `draftScreens.test.ts`.
 *   - poll for a viewer or after a 404 -> "reads the files again each 10 s while it shows".
 *   - return no stop function from the poll effect -> "reads the files again each 10 s while it shows".
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { featureForPath } from "@/lib/access";
import { PANES } from "@/lib/nav";
import { STUDIO_CODE_ERRORS } from "@/lib/studio/codeErrors";
import type { LoadResult } from "@/lib/studio/draftFiles";
import { DRAFT_NOT_FOUND_LINE, NO_SCREEN_LINE, draftPageState, mayReadDraftFiles } from "@/lib/studio/draftScreens";

const PAGE = readFileSync(path.join(__dirname, "page.tsx"), "utf8");

describe("/studio/screen-preview", () => {
  it("is gated by the feature of /studio", () => {
    const studio = featureForPath("/studio");
    expect(studio).toBeTruthy();
    expect(featureForPath("/studio/screen-preview")).toBe(studio);
  });

  it("is in no nav pane", () => {
    expect(PANES.some((p) => p.href.startsWith("/studio/screen-preview"))).toBe(false);
  });

  it("is off unless the flag is 1", () => {
    expect(PAGE).toContain('const CODE_SCREENS = process.env.NEXT_PUBLIC_STUDIO_CODE_SCREENS === "1";');
    expect(PAGE).toMatch(/\{CODE_SCREENS \? \(/);
  });

  it("runs only screens of the repo without ?pkg=: the fixture asset and a constant (D8)", () => {
    const fetched = [...PAGE.matchAll(/fetch\(\s*"([^"]+)"/g)].map((m) => m[1]);
    expect(fetched).toEqual(["/studio/screen/fixture.json"]);
    const fixturePage = between("function FixturePreview()", "function Notice(");
    const files = [...fixturePage.matchAll(/files=\{([^}]+)\}/g)].map((m) => m[1].trim());
    expect(files.sort()).toEqual(["BROKEN", "fixture.data"]);
  });
});

/** The source of the page between two markers. */
function between(from: string, to: string): string {
  const a = PAGE.indexOf(from);
  const b = PAGE.indexOf(to, a);
  expect(a, from).toBeGreaterThan(-1);
  expect(b, to).toBeGreaterThan(a);
  return PAGE.slice(a, b);
}

const files = (over: Record<string, string>, refusal: "code_off" | "code_paused" | null = null): LoadResult => ({
  kind: "ok",
  loaded: { files: over, sha: "h1", writable: false, refusal },
});
const OWNER = { access: "owner" as const, failed: false };
const SCREEN = "export default function S() { return null; }\n";

describe("/studio/screen-preview?pkg= (G16b-2)", () => {
  it("draws one cell for each screens/<Name>.tsx of one files read", () => {
    const s = draftPageState(OWNER, files({ "screens/B.tsx": SCREEN, "screens/A.tsx": SCREEN, "lib/x.ts": "", "index.tsx": SCREEN }));
    expect(s).toEqual({ kind: "screens", screens: ["screens/A.tsx", "screens/B.tsx"] });
    const draft = between("function DraftPreview(", "function Preview()");
    // One read: the files GET of the Files tab, through its one helper. No second fetch.
    expect(draft.match(/loadFiles\(pkg\)/g)).toHaveLength(1);
    expect(draft).not.toMatch(/fetch\(/);
    expect(draft).toMatch(/state\.screens\.map\(/);
    expect(draft).toMatch(/entry=\{entry\}/);
  });

  it("a viewer reads no file and compiles nothing", () => {
    expect(mayReadDraftFiles({ access: "viewer", failed: false })).toBe(false);
    expect(mayReadDraftFiles({ access: undefined, failed: false })).toBe(false);
    expect(mayReadDraftFiles({ access: "owner", failed: true })).toBe(false);
    expect(mayReadDraftFiles(OWNER)).toBe(true);
    expect(draftPageState({ access: "viewer", failed: false }, undefined)).toEqual({ kind: "viewer" });
    const draft = between("function DraftPreview(", "function Preview()");
    expect(draft).toMatch(/useCachedResource\(mayReadDraftFiles\(pkgRead\) \? `studio:screen-preview:files:\$\{pkg\}` : null,/);
  });

  it("a files read with 404 shows one not-found state, and never the fixture", () => {
    expect(draftPageState(OWNER, { kind: "off" })).toEqual({ kind: "not_found", message: DRAFT_NOT_FOUND_LINE });
    expect(draftPageState(OWNER, { kind: "failed", message: "x" })).toEqual({ kind: "read_failed", message: "x" });
  });

  it("with ?pkg= no fixture and no repo screen draws, and without it the fixture page draws", () => {
    const draft = between("function DraftPreview(", "function Preview()");
    expect(draft).not.toMatch(/useFixture|fixture\.data|BROKEN|kit-fixture|makeSampleDoor|StudioStat/);
    const preview = between("function Preview()", "export default function ScreenPreviewPage()");
    expect(preview).toMatch(/if \(!params\.has\("pkg"\)\) return <FixturePreview \/>;/);
    // A malformed id draws no screen at all.
    expect(preview).toMatch(/if \(!PKG_ID\.test\(raw\)\) \{/);
  });

  it("a draft with no screens/*.tsx gives one sentence that names the path shape", () => {
    expect(draftPageState(OWNER, files({ "index.tsx": SCREEN, "modules/a/b.ts": "" }))).toEqual({ kind: "no_screens", message: NO_SCREEN_LINE });
    expect(NO_SCREEN_LINE).toContain("screens/<name>/index.tsx");
  });

  it("code_paused compiles nothing, and code_off compiles", () => {
    const draft = { "screens/A.tsx": SCREEN };
    expect(draftPageState(OWNER, files(draft, "code_paused"))).toEqual({ kind: "paused", message: STUDIO_CODE_ERRORS.code_paused });
    expect(draftPageState(OWNER, files(draft, "code_off")).kind).toBe("screens");
  });

  it("is under the flag: off, the page reads no file and compiles nothing", () => {
    const off = between("export default function ScreenPreviewPage()", "\n}\n");
    expect(off).toMatch(/\{CODE_SCREENS \? \(\s*<Suspense fallback=\{null\}>\s*<Preview \/>/);
    // Only `Preview` reaches the draft page, so the flag gates each read of it.
    expect([...PAGE.matchAll(/<DraftPreview\b/g)]).toHaveLength(1);
    expect(between("function Preview()", "export default function ScreenPreviewPage()")).toContain("<DraftPreview");
  });
});

describe("/studio/screen-preview?pkg= (G16c-2)", () => {
  it("sends each result through the send ledger, only for a writable read of now", () => {
    const draft = between("function DraftPreview(", "function Preview()");
    expect(draft).toMatch(/if \(!now \|\| now\.sha !== basedOn \|\| !mayStoreChecks\(now\)\) return;/);
    expect(draft).toMatch(/const offer = offerCheck\(sends\.current, body\);\s*sends\.current = offer\.ledger;\s*if \(offer\.send\) send\(body\);/);
    // Each answer goes back to the ledger. The ledger, not the page, decides what is final (draftScreens.test.ts).
    expect(draft).toMatch(/sends\.current = answerCheck\(sends\.current, sentKey\(body\), answer, Date\.now\(\)\);/);
    expect(draft.match(/sendScreenCheck\(/g)).toHaveLength(1);
    expect(draft).toMatch(/latest\.current = loaded;/);
  });

  it("sends each due check on a poll tick, only while the read of now may store", () => {
    const draft = between("function DraftPreview(", "function Preview()");
    expect(draft).toMatch(/if \(!now \|\| !now\.sha \|\| !mayStoreChecks\(now\)\) return;\s*const \{ ledger, due \} = dueChecks\(sends\.current, now\.sha, Date\.now\(\)\);/);
    expect(draft).toMatch(/tick: \(\) => sendDueRef\.current\(\),/);
  });

  it("reads the files again each 10 s while it shows, and stops on unmount", () => {
    const draft = between("function DraftPreview(", "function Preview()");
    expect(draft).toMatch(/const polling = mayReadDraftFiles\(pkgRead\) && read\.data\?\.kind !== "off";/);
    expect(draft).toMatch(/if \(!polling\) return;\s*return startDraftPoll\(\{/);
    expect(draft).toMatch(/\}, \[polling\]\);/);
    expect(draft).toMatch(/busy: \(\) => reading\.current/);
    expect(draft).toMatch(/reading\.current = read\.loading \|\| read\.refreshing;/);
    // A failed timed read keeps the good read, so the cells never swap for an error.
    expect(draft).toMatch(/\(\) => loadFiles\(pkg\)\.then\(\(r\) => keptRead\(lastRead\.current, r\)\)\);/);
    expect(draft).toMatch(/lastRead\.current = read\.data;/);
    // A read with the same hash keeps the held files, so nothing compiles again.
    expect(draft).toMatch(/if \(loaded && \(!held \|\| held\.sha !== loaded\.sha\)\) \{/);
  });

  it("stores an ok compile with the verdict of its first paint on the code-first fact, and main's body off it (STU-LAND)", () => {
    // Mutations: store at the compile with no paint verdict on the fact, send `rendered` off it, or drop the
    // timer of RENDER_WAIT_MS -> red.
    const draft = between("function DraftPreview(", "function Preview()");
    expect(draft).toMatch(/const codeFirst = useStudioCodeFirstOn\(\);/);
    expect(draft).toMatch(/const body = paint \? withRender\(made, paint\.painted, paint\.note\) : compileOnly\(made\);\s*const offer = offerCheck\(sends\.current, body\);/);
    // Off the fact, each cell is main's: it stores its compile at once, with main's six keys.
    expect(draft).toMatch(/\{codeFirst \? \(\s*<DraftCell /);
    expect(draft).toMatch(/onResult=\{\(outcome\) => \{ show\(sha, outcome\); record\(sha, outcome, null\); \}\}/);
    expect(PAGE).toMatch(/const \{ rendered: _rendered, \.\.\.six \} = body;\s*return six;/);
    const cell = between("function DraftCell(", "function DraftPreview(");
    // The compile shows at once. Only a compile error is stored at once.
    expect(cell).toMatch(/show\(sha, o\);\s*if \(o\.error\) settle\(NO_PAINT\);/);
    expect(cell).toMatch(/timer\.current = setTimeout\(\(\) => settle\(NO_PAINT\), RENDER_WAIT_MS\);/);
    expect(cell).toMatch(/onRendered=\{\(painted, note\) => settle\(\{ painted, note \}\)\}/);
    expect(cell).toMatch(/if \(outcome\.current\) record\(sha, outcome\.current, paint\);/);
    // On the fact each draft cell is a DraftCell. Off it, the one other cell is main's.
    expect([...PAGE.matchAll(/<DraftCell\b/g)]).toHaveLength(1);
    expect(draft.match(/onResult=/g)).toHaveLength(1);
  });
});
