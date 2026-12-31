/**
 * Every `NEXT_PUBLIC_` flag is read in the one form Next can inline.
 *
 * ## The bug this exists for
 *
 * Next replaces the **literal member expression** `process.env.NEXT_PUBLIC_X`
 * with its value when it builds the browser bundle. It does not replace
 * anything else. A read through a defaulted parameter —
 *
 *     function enabled(env: Record<string, string | undefined> = process.env) {
 *       return env.NEXT_PUBLIC_X === "1";
 *     }
 *
 * — is not inlined, and in a browser `process.env` is the `{}` polyfill. So
 * the flag is `undefined`, the feature is permanently off, and **every test
 * still passes**, because each test hands the function an env object of its
 * own. Nothing in the suite is looking at the shape the app actually uses.
 *
 * The Projects chat shipped in that form, and the S1 review found it in the
 * build output on 2026-09-22. H-158 recorded that two more readers carried
 * it: `previewAppsVisible` in `nav.ts`, and `lensEnabled` in
 * `tasks/lib/lens.ts`. Both were fixed on 2026-09-23.
 *
 * `lensEnabled` was the D53 cutover switch. S8 PR 1 deleted it with its
 * flag, once production had served the one store for a day.
 *
 * ## Why this sweeps the tree instead of living beside each reader
 *
 * `projectApps.test.ts` already carries this assertion for its own module,
 * and it stays there — that is that module's behavioural suite, and it
 * answers "is `chatEnabled` correct". This answers a different question:
 * "does any file in the tree carry the shape". A rule that only fences the
 * three sites we know about does not fence the fourth.
 */

import fs from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

const SRC = path.join(__dirname, "..");

/** The broken shape, in the spellings prettier and a human both produce. */
const DEFAULTED_ENV_PARAM =
  /env\s*:\s*Record<\s*string\s*,\s*string\s*\|\s*undefined\s*>\s*=\s*process\.env/;

function walk(dir: string, out: string[] = []): string[] {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) walk(full, out);
    else if (/\.tsx?$/.test(entry.name) && !/\.test\.tsx?$/.test(entry.name)) {
      out.push(full);
    }
  }
  return out;
}

/**
 * Comments stripped FIRST.
 *
 * Both readers now EXPLAIN the broken shape in a comment directly above the
 * fixed one, so a fence that reads raw source finds the defect in the very
 * text warning against it. That is not hypothetical — the migration rename
 * fence and the heading fence both shipped with this bug, and both were
 * corrected the same way.
 */
function code(source: string): string {
  return source.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*/g, "");
}

function sourcesNamingAFlag(): Array<{ rel: string; text: string }> {
  return walk(SRC)
    .map((file) => ({
      rel: path.relative(SRC, file).split(path.sep).join("/"),
      text: code(fs.readFileSync(file, "utf8")),
    }))
    .filter((f) => /NEXT_PUBLIC_[A-Z0-9_]+/.test(f.text));
}

describe("every NEXT_PUBLIC flag reaches the browser", () => {
  it("finds the flag readers at all", () => {
    // A sweep that matches nothing passes every assertion below vacuously.
    expect(sourcesNamingAFlag().length).toBeGreaterThanOrEqual(4);
  });

  it("no file reads a flag through a defaulted `env = process.env`", () => {
    const offenders = sourcesNamingAFlag()
      .filter((f) => DEFAULTED_ENV_PARAM.test(f.text))
      .map((f) => f.rel);
    expect(
      offenders,
      "these read NEXT_PUBLIC_* through a default parameter, which Next does " +
        "NOT inline — the flag is undefined in the browser and the feature is " +
        "permanently off. Take `env?: Record<…>` and read the literal when it " +
        "is absent, as `projectApps.ts::chatEnabled` does.",
    ).toEqual([]);
  });

  it("each flag the app branches on is read through its literal somewhere", () => {
    // The two that turn a feature on or off. `NEXT_PUBLIC_TASKS_LENS` was
    // the third until S8 PR 1 retired it. `GATEWAY_URL`, `WORKBENCH_URL`
    // and `EMAIL_DEMO` are read at module scope as literals already and need
    // no entry here; the point of this list is the flags a REVIEWER would
    // flip and then wonder about.
    const BRANCHING_FLAGS = [
      "NEXT_PUBLIC_PROJECTS_CHAT",
      "NEXT_PUBLIC_PROJECTS_IMPORT",
      "NEXT_PUBLIC_SHOW_PREVIEW_APPS",
      // WS-45 S3: the chat's model picker leaves for a covered agent.
      "NEXT_PUBLIC_AI_TIER_ROUTING",
      // WS-44 NS-6: the shell's one bell, and later its dock.
      "NEXT_PUBLIC_SHELL_DOCK",
      // D99, NS-6 slice 6b: the chat bar and the one assistant.
      "NEXT_PUBLIC_SHELL_CHAT",
      // WS-58 MD-1b: My Day draws the live feed.
      "NEXT_PUBLIC_MY_DAY_FEED",
      // WS-BRIEF BR-2c-2: My Day draws the brief card.
      "NEXT_PUBLIC_BRIEF_CARD",
      // WS-PKG PKG-18a: My Day draws the Today band above the feed.
      "NEXT_PUBLIC_TODAY_BAND",
      // WS-PKG PKG-19a-2: the shell counts pane opens, and My Day draws the pin card.
      "NEXT_PUBLIC_PIN_SUGGEST",
      // WS-CAL CE-5a: the Calendar draws Google and Outlook events.
      "NEXT_PUBLIC_CALENDAR_EVENTS",
      // PK-1 (D213): a task row on My Day opens the task in My Day's panel.
      "NEXT_PUBLIC_MY_DAY_PEEK",
      // WS-62 CF-1: the chat-first surface, first the peek strip on a phone.
      "NEXT_PUBLIC_CHAT_FIRST",
      // WS-64 OP-1: the compact chrome of Projects (tool row, sheets, chips).
      "NEXT_PUBLIC_PROJECTS_COMPACT_CHROME",
      // WS-64 OP-2: My work in the Projects sidebar, and Today as the landing.
      "NEXT_PUBLIC_PROJECTS_MY_WORK",
      // WS-STU F6a has NO build-time flag since TOF-1d: the chat offer asks
      // the gateway (`STUDIO_SKILL_OFFER_ORGS`, served as `skill_offer` by
      // `/auth/me/shell`).
      // STU-AF1: a Studio app page draws its manifest pages through StudioPage.
      "NEXT_PUBLIC_STUDIO_APP_FRAME",
      // STU-L1a: the dark preview page of custom screens. L1b: the code view of an app page.
      "NEXT_PUBLIC_STUDIO_CODE_SCREENS",
      // WS-STU G8c: the Files branch and the Files tab of the Studio IDE, dark until the owner approves.
      "NEXT_PUBLIC_STUDIO_FILES",
      // ONE-1a (task 5273): the one Studio IDE (App and file tabs, the Files fold), dark until the owner approves.
      "NEXT_PUBLIC_STUDIO_ONE_IDE",
      // ONE-1d (task 5273): the back row of the phone sheet, dark until the owner approves.
      "NEXT_PUBLIC_SHELL_SHEET_BACK",
      // ONE-2 (task 5274): the app pane of the Studio IDE draws the real app frame on sample rows, dark until the owner approves.
      "NEXT_PUBLIC_STUDIO_IDE_APP",
      // STORE-1 (task 5573): All apps is the one app store, and /studio links to it. Dark until the owner approves.
      "NEXT_PUBLIC_STUDIO_STORE",
      // SHARE-3a-2a (task 6861): the window "Who can use this app" shares the app. Dark until the owner approves.
      "NEXT_PUBLIC_STUDIO_SHARE",
      // AROH-8 (task 4947): the design refresh, stage by stage, dark until the owner approves.
      "NEXT_PUBLIC_DESIGN_REFRESH",
      // Task 7137: the refreshed My Day layout alone, for Metorite.
      "NEXT_PUBLIC_MY_DAY_REFRESH",
      // WS-54 IN-9b: the console draws the result card after an MCP connect.
      "NEXT_PUBLIC_INTEGRATIONS_RESULT_CARD",
      // OB-1b (task 1342): the Get started card at the top of My Day.
      "NEXT_PUBLIC_GET_STARTED_CARD",
      // OB-16c (task 1357): the plain panel before the page of a provider, dark until the owner reads its words.
      "NEXT_PUBLIC_CONSENT_PANEL",
      // Task 6341: Aroh's one-field sign-up form. Metorite builds without it.
      "NEXT_PUBLIC_SIGNUP_ONE_FIELD",
      // WS-66 PN-1 has NO build-time flag: the Notifications section asks the
      // gateway (`WEB_PUSH_ENABLED`, through `/api/push/public-key`).
    ];
    const all = sourcesNamingAFlag()
      .map((f) => f.text)
      .join("\n");
    for (const flag of BRANCHING_FLAGS) {
      expect(all, flag).toContain(`process.env.${flag}`);
    }
  });
});
