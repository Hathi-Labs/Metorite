/**
 * STU-UX-1 fence (task 5592): the plain-words install dialog (`InstallWords.tsx`), dark behind
 * `NEXT_PUBLIC_STUDIO_INSTALL_WORDS` (STU-LAND, task 5554). The panel of before keeps its fence in
 * `InstallConsent.test.tsx`. The click flow, the hash and the 409 loop have their fence in
 * `lib/studio/installConsent.test.ts` (`createInstallFlow`), the one flow of both.
 *
 * Mutation 1: draw a fixed list of rows. "draws a key that it does not know" turns red.
 * Mutation 2: draw `widens` after the rows. "shows the widens lines first" turns red.
 * Mutation 3: mount the bar with no flag test. "draws the bar only with the flag" turns red.
 * Mutation 4: draw the rules as counts with a raw fold. "says the rules and layout in words" turns red.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { InstallDialogBody, InstallWordsView } from "@/components/studio/InstallWords";
import { type ConsentAnswer, INITIAL_VIEW, type InstallView } from "@/lib/studio/installConsent";
import { previewControls } from "@/lib/studio/packagePreview";

const answer = (over: Partial<ConsentAnswer> = {}): ConsentAnswer => ({
  scope_kind: "org", scope: "org", version: 2, installed_version: null,
  consent: {
    reads: [{ object: "orders", ops: ["get", "list"] }],
    writes: [{ object: "invoices", ops: ["create"] }],
    sends: { actions: ["slack.post"], mcp: [], app_workflows: [] },
    viewers: { roles: ["admin"], restricted: [], open: ["orders"] },
    runtime: { kind: "none", packages: {} },
    sensitive_fields: [],
    run_as: null,
  },
  consent_hash: "a".repeat(64), widens: null, copy_blocked: [], files_sha256: null, ...over,
});
const view = (over: Partial<InstallView> = {}): InstallView => ({ ...INITIAL_VIEW, phase: "ready", answer: answer(), ...over });
/** The view with its dialog open (`open`), or only the button (`open: false`). */
const drawButton = (v: InstallView, scope = "org") =>
  renderToStaticMarkup(createElement(InstallWordsView, { view: v, scope, onInstall: () => {}, open: false }));
/** The body of the dialog. A portal draws nothing on the server, so the fence draws the body on its own. */
const draw = (v: InstallView) =>
  renderToStaticMarkup(createElement(InstallDialogBody, { view: v, onInstall: () => {}, onClose: () => {} }));

describe("InstallWords", () => {
  it("draws nothing while it loads, and when the member may not install", () => {
    expect(drawButton(INITIAL_VIEW)).toBe("");
    expect(drawButton(view({ phase: "hidden", answer: null }))).toBe("");
  });

  it("draws one button and no dialog while the dialog is shut", () => {
    const html = drawButton(view());
    expect(html).toContain("Install for the team");
    expect(html).not.toContain("data-install-dialog");
    expect(html).not.toContain("What it reads");
  });

  it("opens on the plain summary, in six rows", () => {
    const html = draw(view());
    for (const label of ["What it does", "What it reads", "What it changes", "Who sees it", "What it sends", "Where it runs"]) {
      expect(html).toContain(label);
    }
    expect(html).toContain("In each person&#x27;s browser, with their own access.");
    expect(html).toContain("Orders");
    expect(html).toContain("Adds invoice");
  });

  it("draws every key of the answer in the detail, behind Show the detail", () => {
    const html = draw(view());
    for (const key of ["reads", "writes", "sends", "viewers", "runtime", "sensitive_fields", "run_as"]) {
      expect(html).toContain(`data-consent-row="${key}"`);
    }
    expect(html).toContain("Show the detail");
    expect(html).toContain("No field of this app is marked private.");
    expect(html).toContain("Each person uses it with their own access.");
  });

  it("draws a key that it does not know", () => {
    const a = answer();
    a.consent = { ...a.consent, brand_new_part: [{ name: "vault", level: "high" }] };
    const html = draw(view({ answer: a }));
    expect(html).toContain('data-consent-row="brand_new_part"');
    expect(html).toContain("Brand new part");
    expect(html).toContain("vault");
  });

  it("draws no snake_case id, no raw JSON and no banned term, even for the Support desk", () => {
    const a = answer();
    a.consent = {
      reads: [{ object: "ticket_reply", ops: ["list"] }], writes: [{ object: "ticket_reply", ops: ["create"] }],
      sends: { integrations: [], door_ops: ["ticket_reply.create"] },
      viewers: { roles: ["agent"], restricted: [], open: ["ticket_reply"] },
      runtime: { kind: "none", packages: {} },
      sensitive_fields: [{ object: "ticket", field: "customer_email" }],
      run_as: null,
    };
    const html = draw(view({ answer: a }));
    const text = html.replace(/<[^>]+>/g, " ");
    expect(text).not.toMatch(/[a-z]+_[a-z]+/);
    for (const banned of ["ops:", "Kind", "Action sets", "View sources", "&quot;"]) expect(text).not.toContain(banned);
    expect(text).toContain("Ticket replies");
  });

  it("says the rules and layout in words: no count, no raw text and no second fold", () => {
    const a = answer();
    a.consent = { ...a.consent, shapes: { action_sets: { a: "null", b: '{"status":"done"}' }, fields: { "x.y": '{"type":"text"}' } } };
    const row = draw(view({ answer: a })).split('data-consent-row="shapes"')[1];
    expect(row).toContain("This action sets no field: a.");
    expect(row).toContain("The action b sets status to done.");
    expect(row).toContain("X records hold the fields y (text).");
    expect(row).not.toMatch(/Action sets: \d|Fields: \d|<pre|&quot;|line-clamp/);
    expect(row.match(/Show the detail/g) ?? []).toHaveLength(0);
  });

  it("draws each term that the app gets, with the flag words on (the one case of the Python fence)", () => {
    const cases = JSON.parse(readFileSync(
      fileURLToPath(new URL("../../../../../tests/fixtures/install_words_cases.json", import.meta.url)), "utf8",
    )) as { support_desk: Record<string, unknown>; shows_web: Record<string, string> };
    const a = answer();
    a.consent = cases.support_desk;
    const html = draw(view({ answer: a }));
    for (const [what, token] of Object.entries(cases.shows_web)) expect(html, what).toContain(token);
    for (const key of Object.keys(cases.support_desk)) expect(html, key).toContain(`data-consent-row="${key}"`);
  });

  it("offers Install for a first install", () => {
    const html = draw(view());
    expect(drawButton(view())).toContain("Install for the team");
    expect(html).toContain(">Install<");
    expect(html).not.toContain("New</");
    expect(html).not.toContain("The new version asks for more");
  });

  it("shows the widens lines first, marked New, on an upgrade", () => {
    const html = draw(view({ answer: answer({ installed_version: 1, widens: ["Reads `crm.deal`: list."] }) }));
    expect(html).toContain("The new version asks for more");
    expect(html).toContain("crm.deal</code>: list.");
    expect(html).toContain("Approve and update");
    expect(html.indexOf("crm.deal</code>: list.")).toBeLessThan(html.indexOf('data-consent-row="reads"'));
  });

  it("shows no button when the scope holds this version", () => {
    const html = draw(view({ answer: answer({ installed_version: 2, widens: [] }) }));
    expect(drawButton(view({ answer: answer({ installed_version: 2, widens: [] }) }))).toContain("Installed ✓");
    expect(html).not.toMatch(/>Install<|Update<|Approve/);
  });

  it("shows the note after a 409, the wait of a 202 and an error line", () => {
    expect(draw(view({ changed: true }))).toContain("The app changed after you read it.");
    expect(draw(view({ result: { kind: "pending" } }))).toContain("Sent for review.");
    expect(draw(view({ problem: "Paused." }))).toContain('role="alert"');
  });

  it("draws no Install button after a 202", () => {
    const html = draw(view({ result: { kind: "pending" } }));
    expect(html).toContain("Sent for review.");
    expect(html).not.toMatch(/>Install</);
  });

  it("draws a backtick span of a widens line as code, and the rest as text", () => {
    const html = draw(view({ answer: answer({ installed_version: 1, widens: ["Reads `contact`: get, list."] }) }));
    expect(html).toMatch(/Reads <code[^>]*>contact<\/code>: get, list\./);
    expect(html).not.toContain("`");
  });

  it("says so, with no button, when the app is gone", () => {
    const html = drawButton(view({ phase: "gone", answer: null }));
    expect(html).toContain("This app is no longer available to install.");
    expect(html).not.toContain("<button");
  });

  it("names the group in a group scope", () => {
    expect(drawButton(view(), "group:ops")).toContain("Install for the group ops");
  });
});

describe("the mount", () => {
  const read = (name: string) => readFileSync(new URL(`../../app/studio/package-preview/${name}`, import.meta.url), "utf8").replace(/\r\n/g, "\n");
  it("draws the bar only with the flag, for the owner only, in the owner part of the app bar", () => {
    expect(previewControls("owner", []).owner).toBe(true);
    expect(previewControls("viewer", []).owner).toBe(false);
    for (const file of ["AppFrame.tsx", "page.tsx"]) {
      const src = read(file);
      const bar = src.slice(src.indexOf("controls.owner ? ("), src.indexOf("<DeletePackageButton"));
      expect(bar, file).toContain("{INSTALL_WORDS_ON && <AppInstallBar pkg={pkg}");
      expect(src.match(/<AppInstallBar /g)?.length, file).toBe(1);
      // With the flag off, the panel and the bar of before, and never both at once.
      for (const mount of src.match(/[^\n]*<(?:InstallConsent|PackageLifetimeBar) [^\n]*/g) ?? []) {
        expect(mount, file).toMatch(/INSTALL_WORDS_ON (?:\|\| SHARE_ON )?\? null :|lifetimeBar/);
      }
    }
    expect(read("AppFrame.tsx")).toContain("const lifetimeBar = parts.lifetime && !INSTALL_WORDS_ON;");
  });
  it("reads the flag in the one form Next inlines", () => {
    const flag = readFileSync(new URL("../../lib/studio/installWordsFlag.ts", import.meta.url), "utf8");
    expect(flag).toContain('process.env.NEXT_PUBLIC_STUDIO_INSTALL_WORDS === "1"');
  });
});

describe("the source", () => {
  const src = readFileSync(new URL("./InstallWords.tsx", import.meta.url), "utf8").replace(/\r\n/g, "\n");
  it("uses the shared Button, Badge and Modal, and no raw control", () => {
    expect(src).toContain('import Modal from "@/components/ui/Modal"');
    expect(src).toContain('import Button from "@/components/ui/Button"');
    expect(src).toContain('import Badge from "@/components/ui/Badge"');
    expect(src).not.toMatch(/<button/);
  });
  it("holds no hex colour and no list of capabilities", () => {
    expect(src).not.toMatch(/#[0-9a-fA-F]{3,8}/);
    expect(src).not.toMatch(/"reads"|"writes"|"sends"/);
  });
});
