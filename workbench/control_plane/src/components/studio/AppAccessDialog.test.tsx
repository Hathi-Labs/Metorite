/**
 * The dialog "Who can use this app" as the owner reads it (SHARE-1g-2, task 6601). A portal draws nothing on the server,
 * so the test draws the body. The flow has its fence in `lib/studio/appAccess.test.ts`, and the words in
 * `appAccessModel.test.ts`.
 *
 * Mutation 1: mount the button outside the owner guard. "only the owner bar mounts the button" turns red.
 * Mutation 2: draw a name with `dangerouslySetInnerHTML`. "a name is text" turns red.
 * Mutation 3: drop the words of a hidden install. "several ways" turns red.
 * Mutation 4: draw a count with null facts. "null facts" turns red.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import AppAccessButton, { AppAccessBody, NEXT_KEY, RolesSection, focusOf, sharedDirectory } from "@/components/studio/AppAccessDialog";
import real from "@/lib/studio/__fixtures__/appAccess.json";
import { FIRST_VIEW, MARKED_WORDS, NO_DETAILS_WORDS, REFUSED_WORDS, type RolesView, SIGNED_OUT_WORDS, UNSURE_WORDS, markKey } from "@/lib/studio/appAccess";
import { type Audience, CORE_LINE, PUBLISH_FIRST, parseAudience, parseRoles, readLabels } from "@/lib/studio/appAccessModel";

const K = "@kiteandco.example";
const LABELS = readLabels(real.version.body.version.manifest);
const view = (body: unknown, over: Partial<RolesView> = {}): RolesView => {
  const answer = parseRoles(body)!;
  return { ...FIRST_VIEW, phase: "ready", answer, labels: LABELS,
    names: Object.fromEntries(Object.entries(answer.reach ?? {}).flatMap(([s, r]) => (r.name ? [[s, r.name]] : []))), ...over };
};
const nothing = () => {};
const draw = (v: RolesView) => renderToStaticMarkup(createElement(RolesSection, { view: v, search: async () => [], onAdd: nothing, onRemove: nothing, onKeep: nothing, onClose: nothing,
  onRetry: nothing, onReadAgain: nothing, onLoad: nothing, fieldId: (r: string) => `f-${r}` }));
const text = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/&#x27;/g, "'").replace(/\s+/g, " ");
const body = (data: Audience) => renderToStaticMarkup(createElement(AppAccessBody, { found: { kind: "ok", data }, onRetry: nothing,
  roles: (scope: string) => createElement("i", { "data-roles": scope }) }));

describe("the roles of one install", () => {
  it("shows each role with what it opens and who holds it, and no key", () => {
    const html = draw(view(real.save.body));
    const said = text(html);
    expect(said).toContain("Site crew Job: Can see, add, change and delete. This role alone does not show Margin and Price, and opens only the records where Site lead is the person with the role.");
    expect(said).toContain("Rohan Mehta rohan@kiteandco.example Remove");
    expect(said).toContain("Operations Team: operations 1 of 3 people gets this role.");
    expect(said).toContain("Everyone who has this app 3 of 7 people get this role.");
    expect(said).toContain("Meera Shah meera@kiteandco.example You have not shared the app with this person");
    expect(said).not.toMatch(/site_|\+editor|no_share|group:|install/);
    expect(html).toContain('aria-label="Remove Rohan Mehta (rohan@kiteandco.example) from Manager"');
  });
  it("a role with nobody says so, and offers the search", () => {
    const html = draw(view(real.empty.body));
    expect(text(html)).toContain("Nobody has this role yet. Add a person or a team");
    expect(html.match(/role="combobox"/g)).toHaveLength(4);
  });
  it("a CRM app says that nobody but the owner changes records", () => {
    const html = draw(view(real.crm.body));
    expect(text(html)).toContain(CORE_LINE);
    expect(html).not.toContain('data-role="+editor"');
  });
  it("a role that is gone stands apart, with its names and no search", () => {
    const html = draw(view(real.goneRoles.body));
    const said = text(html);
    expect(said).toContain("Accountant No longer in the app Karthik Iyer karthik@kiteandco.example Rohan Mehta rohan@kiteandco.example This role does nothing now. Your next change here takes it out of the list.");
    expect(html).not.toContain('id="f-accountant"');
  });
  it("a 422 marks the one name", () => {
    const html = draw(view(real.empty.body, { changes: [{ act: "add", role: "manager", subject: `gone${K}` }], names: { [`gone${K}`]: "Gone" },
      marks: { [markKey("manager", `gone${K}`)]: "This person is not in your company. Remove the name." }, problem: { words: MARKED_WORDS, next: null } }));
    expect(text(html)).toContain("Gone gone@kiteandco.example This person is not in your company. Remove the name. Remove");
    expect(html).not.toContain("Try again");
  });
  it("a change that waits shows as not saved, and a lost answer turns each control off", () => {
    const changes = [{ act: "add", role: "manager", subject: "org" }] as const;
    expect(text(draw(view(real.empty.body, { changes, busy: true })))).toContain("Everyone who has this app Saving…");
    const html = draw(view(real.empty.body, { changes, problem: { words: UNSURE_WORDS, next: "read" } }));
    expect(text(html)).toContain("Not saved yet.");
    expect(text(html)).toContain("Read again");
    expect(html.match(/<input[^>]* disabled=""/g)).toHaveLength(4);
  });
  it("null facts keep the names, and draw no right and no count", () => {
    const html = draw(view({ ...real.save.body, can: null, core: null, changed: null, reach: null },
      { noDetails: true, names: { [`rohan${K}`]: "Rohan Mehta" } }));
    const said = text(html);
    expect(said).toContain(NO_DETAILS_WORDS);
    expect(said).toContain("Rohan Mehta");
    expect(said).not.toMatch(/Can see|Cannot|people get|No longer/);
  });
  it("a name is text, with its hidden characters shown", () => {
    const html = draw(view(real.empty.body, { answer: { ...parseRoles(real.empty.body)!, map: { manager: ["a@x.test"] } }, names: { "a@x.test": "<img src=x>\u202Enna" } }));
    expect(html).toContain("&lt;img src=x&gt;[U+202E]nna");
    expect(html).not.toContain("<img");
  });
});

describe("the focus when an act ends", () => {
  /** The control with the id of `focusOf`, from the markup. */
  const target = (v: RolesView) => new RegExp(`<(input|button)[^>]*id="f-${focusOf(v).replace("+", "[+]")}"[^>]*>`).exec(draw(v));
  const add = [{ act: "add", role: "site_crew", subject: "org" }] as const;
  const role = "site_crew";
  it.each<[string, RolesView, string, string]>([
    ["a save", view(real.empty.body, { role, notice: "Saved." }), "input", role],
    ["a lost answer with no second read", view(real.empty.body, { role, changes: add, problem: { words: UNSURE_WORDS, next: "read" } }), "button", NEXT_KEY],
    ["a 409", view(real.empty.body, { role, changes: add, problem: { words: "x", next: "retry" } }), "button", NEXT_KEY],
    ["a refused name", view(real.empty.body, { role, changes: add, problem: { words: MARKED_WORDS, next: null } }), "input", role],
    ["a role that is gone", view(real.goneRoles.body, { role: "accountant", problem: { words: "x", next: null } }), "input", "manager"],
    ["a section that stopped", { ...view(real.empty.body, { role }), phase: "stopped", words: "x" }, "button", NEXT_KEY],
    ["a failed load", { ...FIRST_VIEW, phase: "error", words: "x" }, "button", NEXT_KEY],
    ["a read of the details", view(real.save.body, { role }), "input", role],
  ])("after %s it is on a control that works", (_name, v, tag, key) => {
    expect(focusOf(v)).toBe(key);
    const at = target(v)!;
    expect(at[1]).toBe(tag);
    expect(at[0]).not.toContain('disabled=""');
  });
});

describe("the names of the buttons", () => {
  const labels = (v: RolesView) => [...draw(v).matchAll(/aria-label="((?:Remove|Keep) [^"]*)"/g)].map((m) => m[1]);
  it("each Remove has its own name, also for two people with one name", () => {
    const answer = { ...parseRoles(real.empty.body)!, map: { manager: ["a@x.test", "b@x.test"], site_crew: ["a@x.test"] } };
    const got = labels(view(real.empty.body, { answer, names: { "a@x.test": "Ana", "b@x.test": "Ana" } }));
    expect(got).toEqual(["Remove Ana (a@x.test) from Manager", "Remove Ana (b@x.test) from Manager", "Remove Ana (a@x.test) from Site crew"]);
  });
  it("a removal that is not saved has a Keep button, and none while it runs", () => {
    const changes = [{ act: "remove", role: "manager", subject: `rohan${K}` }] as const;
    const problem = { words: "x", next: "retry" } as const;
    expect(labels(view(real.save.body, { changes, problem }))).toContain("Keep Rohan Mehta (rohan@kiteandco.example) in Manager");
    expect(text(draw(view(real.save.body, { changes, problem })))).toContain("Not removed yet. Keep");
    expect(labels(view(real.save.body, { changes, busy: true })).join()).not.toMatch(/Keep|Remove Rohan Mehta/);
  });
});

describe("the directory of one open", () => {
  it("asks once for each query, for all the roles, and again after a failure", async () => {
    const asked: string[] = [];
    let fail = true;
    const search = sharedDirectory(async (q) => { asked.push(q); if (q === "bad" && fail) throw new Error("x"); return []; });
    await Promise.all([search(""), search(""), search(""), search("an"), search(" AN ")]);
    expect(asked).toEqual(["", "an"]);
    await expect(search("bad")).rejects.toThrow();
    fail = false;
    await search("bad");
    expect(asked).toEqual(["", "an", "bad", "bad"]);
  });
});

describe("the dialog", () => {
  it("one way: who has the app, then the roles, with no word about ways", () => {
    const said = text(body(parseAudience(real.audience.body)!));
    expect(said).toContain("Who has the app now Karthik Iyer, Priya Nair and Rohan Mehta can use this app.");
    expect(said).not.toContain("more than one way");
  });
  it("several ways: a section for each, and the one that does not count says why", () => {
    const base = parseAudience(real.teamAudience.body)!;
    const [mine, team] = base.installs;
    const html = body({ ...base, installs: [{ ...team, kind: "org", scope: "org", hidden: null }, { ...mine, hidden: "another_install_in_front" }], installsMore: 2 });
    const said = text(html);
    expect(said).toContain("People get this app in more than one way: everyone in the company and people you share the app with. Each way has its own roles.");
    expect(said).toContain("Everyone in the company");
    expect(said).toContain("People you share the app with (does not count now)");
    expect(said).toContain("These people have version 1 of the app. The newest version is 2.");
    expect(said).toContain("2 more teams have the app and do not show here.");
    expect(html).toContain('<h3 class="text-sm font-semibold">');
    // Only the section that counts is open.
    expect(html.match(/data-roles/g)).toHaveLength(1);
    expect(text(body({ ...base, installs: [{ ...mine, hidden: "another_install_in_front" }] }))).toContain("The roles here do not count now.");
  });
  it("an app with no install, a 403 and a failed read each say the next step", () => {
    expect(text(body({ liveVersion: null, words: [], installs: [], installsMore: 0, paused: false, people: [], peopleMore: 0, nextAfter: null, copies: 0, noAccess: 0 }))).toContain(PUBLISH_FIRST);
    const other = (kind: "refused" | "lost" | "signedOut") => text(renderToStaticMarkup(createElement(AppAccessBody, { found: { kind }, onRetry: nothing, roles: () => null })));
    expect(other("refused")).toContain(REFUSED_WORDS);
    expect(other("refused")).not.toContain("Try again");
    expect(other("lost")).toContain("Try again");
    expect(other("signedOut")).toContain(SIGNED_OUT_WORDS);
    expect(other("signedOut")).not.toMatch(/Try again|Read again/);
  });
});

describe("the button", () => {
  const src = (p: string) => readFileSync(fileURLToPath(new URL(`../../app/studio/package-preview/${p}`, import.meta.url)), "utf8").replace(/\r\n/g, "\n");
  it("draws nothing before the server says that the roles are on", () => {
    expect(renderToStaticMarkup(createElement(AppAccessButton, { pkg: "p", name: "x" }))).toBe("");
  });
  it("only the owner bar mounts the button, once in each page", () => {
    for (const p of ["page.tsx", "AppFrame.tsx"]) {
      const s = src(p);
      expect(s.match(/<AppAccessButton/g), p).toHaveLength(1);
      const at = s.indexOf("<AppAccessButton");
      const guard = s.lastIndexOf("controls.owner ? (", at);
      expect(guard, p).toBeGreaterThan(s.lastIndexOf("const ownerBar", at));
      expect(s.slice(guard, at), p).not.toMatch(/\) : /);
    }
  });
});
