/**
 * J6b-2 fence: the consent screen draws each row of the answer, and only for the owner
 * (`InstallConsent.tsx`). The click flow, the hash and the 409 loop have their fence in
 * `lib/studio/installConsent.test.ts` (`createInstallFlow`).
 *
 * Mutation 1: draw a fixed list of rows. "draws a key that it does not know" turns red.
 * Mutation 2: draw `widens` after the rows. "shows the widens lines first" turns red.
 * Mutation 3: mount the screen with no `controls.owner` test. "draws for the owner only" turns red.
 */
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { InstallConsentView, RunAsConsent, RunAsConsentView } from "@/components/studio/InstallConsent";
import {
  type ConsentAnswer, INITIAL_RUN_AS_VIEW, INITIAL_VIEW, type InstallView, type RunAsView,
} from "@/lib/studio/installConsent";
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
const draw = (v: InstallView, scope = "org") =>
  renderToStaticMarkup(createElement(InstallConsentView, { view: v, scope, onInstall: () => {} }));

describe("InstallConsent", () => {
  it("draws nothing while it loads, and when the member may not install", () => {
    expect(draw(INITIAL_VIEW)).toBe("");
    expect(draw(view({ phase: "hidden", answer: null }))).toBe("");
  });

  it("draws every row of the answer", () => {
    const html = draw(view());
    for (const key of ["reads", "writes", "sends", "viewers", "runtime", "sensitive_fields", "run_as"]) {
      expect(html).toContain(`data-consent-row="${key}"`);
    }
    expect(html).toContain("orders");
    expect(html).toContain("slack.post");
    expect(html).toContain("invoices");
    // The empty state of the sensitive fields.
    expect(html).toContain("No field of this app is marked sensitive.");
  });

  it("draws a key that it does not know", () => {
    const a = answer();
    a.consent = { ...a.consent, brand_new_part: [{ name: "vault", level: "high" }] };
    const html = draw(view({ answer: a }));
    expect(html).toContain('data-consent-row="brand_new_part"');
    expect(html).toContain("Brand new part");
    expect(html).toContain("vault");
  });

  describe("the shapes row", () => {
    const shapes = {
      app: { name: '"shop"', icon: '"box"' },
      action_sets: { a: '{"x":1}', b: '{"x":2}', c: '{"x":3}' },
      fields: { "contact.title": '{"hot":null,"lines":null}' },
      brand_new_bit: ["p", "q"],
      mode: "strict",
      nothing: null,
    };
    const drawShapes = () => {
      const a = answer();
      a.consent = { ...a.consent, shapes };
      const html = draw(view({ answer: a }));
      const row = html.slice(html.indexOf('data-consent-row="shapes"'));
      return row.slice(0, row.indexOf("</dd>"));
    };
    const split = (row: string) => {
      const at = row.indexOf("<section");
      return { shown: row.slice(0, at), fold: row.slice(at) };
    };
    it("shows a count for each part and no raw JSON by default", () => {
      const { shown } = split(drawShapes());
      expect(shown).toContain("Action sets: 3");
      expect(shown).toContain("Fields: 1");
      expect(shown).toContain("App: 2");
      expect(shown).not.toContain("hot");
      expect(shown).not.toContain("&quot;");
      expect(shown).not.toContain("Nothing");
    });
    it("shows a part that it does not know, a list by its count and a scalar by its value", () => {
      const { shown } = split(drawShapes());
      expect(shown).toContain("Brand new bit: 2");
      expect(shown).toContain("Mode: strict");
    });
    it("folds the raw detail, closed, in the shared disclosure", () => {
      const { fold } = split(drawShapes());
      expect(fold).toContain('aria-expanded="false"');
      expect(fold).toContain("Show the detail");
      expect(fold).toContain("hidden");
      expect(fold).toContain("contact.title");
      expect(fold).toContain("whitespace-pre-wrap");
      expect(fold).not.toContain("line-clamp");
    });
  });

  it("offers Install for a first install", () => {
    const html = draw(view());
    expect(html).toContain("Install");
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
    expect(html).toContain("Version 2 is installed.");
    expect(html).not.toMatch(/Install<|Update<|Approve/);
  });

  describe("the fold of the rows (task 5862)", () => {
    const fold = (html: string) => html.slice(html.indexOf("What this app asks") - 400, html.indexOf("What this app asks"));
    it("starts open before the install and shut after it", () => {
      expect(fold(draw(view()))).toContain('aria-expanded="true"');
      expect(fold(draw(view({ answer: answer({ installed_version: 2 }) })))).toContain('aria-expanded="false"');
    });
    // Base UI reads `defaultOpen` at the mount and warns when a later render changes it. The install ends
    // with a new answer ("done"), so the value of that render must not come from the answer. The runner has
    // no DOM, so this reads the source. The browser check of the flip is in the report of the task.
    it("never takes defaultOpen of a Collapsible from the answer", () => {
      const src = readFileSync(new URL("./InstallConsent.tsx", import.meta.url), "utf-8");
      const given = [...src.matchAll(/defaultOpen=\{([^}]*)\}/g)].map((m) => m[1].trim());
      expect(given.length).toBeGreaterThan(0);
      for (const g of given) expect(g).toMatch(/^(true|false|first)$/);
    });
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

  it("keeps the card with a message when the app is gone", () => {
    const html = draw(view({ phase: "gone", answer: null }));
    expect(html).toContain("This app is no longer available to install.");
    expect(html).toContain("Install for your organization");
  });

  it("names the group in a group scope", () => {
    expect(draw(view(), "group:ops")).toContain("Install for the group ops");
  });
});

describe("the mount", () => {
  const read = (name: string) => readFileSync(new URL(`../../app/studio/package-preview/${name}`, import.meta.url), "utf8").replace(/\r\n/g, "\n");
  it("draws for the owner only", () => {
    expect(previewControls("owner", []).owner).toBe(true);
    expect(previewControls("viewer", []).owner).toBe(false);
    expect(read("AppFrame.tsx")).toMatch(/controls\.owner && !SHARE_ON \? <InstallConsent pkg=\{pkg\} scope="org" \/> : null/);
    const page = read("page.tsx");
    const mounts = page.match(/<InstallConsent /g) ?? [];
    const gated = page.match(/controls\.owner \? <InstallConsent pkg=\{pkg\} scope="org" \/> : null/g) ?? [];
    expect(mounts.length).toBeGreaterThan(0);
    expect(gated.length).toBe(mounts.length);
  });
});

describe("the source", () => {
  const src = readFileSync(new URL("./InstallConsent.tsx", import.meta.url), "utf8").replace(/\r\n/g, "\n");
  it("uses the shared Button and Badge, and no raw control", () => {
    expect(src).toContain('import Button from "@/components/ui/Button"');
    expect(src).toContain('import Badge from "@/components/ui/Badge"');
    expect(src).not.toMatch(/<button/);
  });
  it("holds no hex colour and no list of capabilities", () => {
    expect(src).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    expect(src).not.toMatch(/"reads"|"writes"|"sends"/);
  });
});

describe("RunAsConsent (STU-B6c-3)", () => {
  const wait = { package_id: "p1", scope: "org", run_as: "m@x.io", set_by: "admin@x.io", consented: false, declined: false };
  const rv = (over: Partial<RunAsView> = {}): RunAsView => ({ ...INITIAL_RUN_AS_VIEW, phase: "ready", wait, ...over });
  const drawRunAs = (v: RunAsView) =>
    renderToStaticMarkup(createElement(RunAsConsentView, { view: v, onConsent: () => {}, onWithdraw: () => {}, onRetry: () => {} }));

  it("draws nothing while it loads, or when no one else named the member", () => {
    expect(drawRunAs(INITIAL_RUN_AS_VIEW)).toBe("");
    expect(drawRunAs(rv({ phase: "hidden", wait: null }))).toBe("");
  });

  it("names the setter with a Consent action, then a Withdraw action after a consent", () => {
    const named = drawRunAs(rv());
    expect(named).toContain("admin named you to run this app as you.");
    expect(named).toContain("Consent");
    // STU-B6c-3b: a named member can decline, so both buttons clear the item.
    expect(named).toContain("Decline");
    expect(named).not.toContain("Withdraw");
    const declined = drawRunAs(rv({ wait: { ...wait, declined: true }, done: "declined" }));
    expect(declined).toContain("You declined.");
    expect(declined).not.toContain("Decline<");
    // Review R4: the error phase draws one sentence and Retry.
    const failed = drawRunAs(rv({ phase: "error", wait: null, problem: "Your consent for this app did not load. Try again." }));
    expect(failed).toContain("did not load");
    expect(failed).toContain("Retry");
    const consented = drawRunAs(rv({ wait: { ...wait, consented: true }, done: "consented" }));
    expect(consented).toContain("Withdraw");
    expect(consented).toContain("You consented.");
    expect(drawRunAs(rv({ done: "withdrawn" }))).toContain("You withdrew your consent.");
  });

  it("draws nothing with the flag off", () => {
    expect(renderToStaticMarkup(createElement(RunAsConsent, { pkg: "p1", scope: "org", on: false }))).toBe("");
  });
});
