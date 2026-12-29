/**
 * The tab "Who can open it" as the owner reads it (SHARE-3a-2a, task 6861). The flow has its fence in
 * `lib/studio/appShare.test.ts`, and the words in `appShareModel.test.ts`.
 *
 * Mutation 1: draw "Remove" for each person. "only a share of the reader" turns red.
 * Mutation 2: draw "Share" on a card with a share that is there. "a share that is there already" turns red.
 * Mutation 3: draw the field with no right. "no right" turns red.
 * Mutation 4: give `SHARE_ON` the default on. "the switch" turns red.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import AppAccessButton, { AppAccessDialog, AppShareDialog, RolesPart, accessWindow } from "@/components/studio/AppAccessDialog";
import { type ShareTabProps, ShareTab, focusIds, shareIds } from "@/components/studio/AppShare";
import real from "@/lib/studio/__fixtures__/appShare.json";
import { REFUSED_SHARE_WORDS } from "@/lib/studio/appAccess";
import { type Audience, parseAudience } from "@/lib/studio/appAccessModel";
import { FIRST_SHARE_VIEW, type ShareView } from "@/lib/studio/appShare";
import { type Card, LIST_FAILED_WORDS, LIST_OLD_WORDS, MOVED_WORDS, UNSURE_FIX_WORDS, parseCheck } from "@/lib/studio/appShareModel";
import { SHARE_ON } from "@/lib/studio/shareFlag";

const nothing = () => {};
const who = { email: "priya@kiteandco.example", name: "Priya Nair" };
const audience = (key: "people" | "notKeptAudience" | "archivedAudience" | "teamPeople"): Audience => parseAudience(real[key].body)!;
const of = (over: Partial<ShareView> = {}, data: Audience = audience("people")): ShareView => ({ ...FIRST_SHARE_VIEW, found: { kind: "ok", data }, reading: false, ...over });
const draw = (view: ShareView, over: Partial<ShareTabProps> = {}) => renderToStaticMarkup(createElement(ShareTab, { view, mayShare: true, rolesOn: true, search: async () => [], searchPlaces: async () => [], onStart: nothing, onPlace: nothing,
  onPress: nothing, onAgain: nothing, onFix: nothing, onCancel: nothing, onPage: nothing, onReadAgain: nothing, ids: shareIds("t"), ...over }));
const text = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/&#x27;/g, "'").replace(/&quot;/g, '"').replace(/\s+/g, " ");
const buttons = (html: string) => [...html.matchAll(/<button[^>]*>(.*?)<\/button>/g)].map((m) => text(m[1]).trim()).filter(Boolean);
const card = (body: { act: string }, lead: string | null = null): ShareView => {
  const act = body.act as Card["act"];
  return of({ step: { kind: "card", act, who, card: parseCheck(body, act)!, lead } });
};

describe("the list", () => {
  it("says who has the app, and offers the field and a Remove for each share of the reader", () => {
    const html = draw(of());
    expect(text(html)).toContain("Who has the app now Karthik Iyer and Rohan Mehta can use this app. Vikram Das has a share, but cannot open it without AI Studio.");
    expect(html).toContain('role="combobox"');
    expect([...html.matchAll(/aria-label="(Remove [^"]*)"/g)].map((m) => m[1])).toEqual([
      "Remove your share with Karthik Iyer (karthik@kiteandco.example)", "Remove your share with Rohan Mehta (rohan@kiteandco.example)", "Remove your share with Vikram Das (vikram@kiteandco.example)"]);
  });
  it("only a share of the reader has a Remove", () => {
    const data = audience("people");
    const html = draw(of({}, { ...data, people: data.people.map((p, i) => (i === 0 ? { ...p, mine: false } : p)) }));
    expect(html).not.toContain("Remove your share with Karthik Iyer");
    expect(text(html)).toContain("Somebody else shared the app with this person, so you cannot take it back.");
    expect(buttons(html)).toEqual(["Remove", "Remove"]);
  });
  it("a team has a row with a Remove, and the field of the teams stands before the people", () => {
    const html = draw(of({}, audience("teamPeople")));
    expect(text(html)).toContain("Members of the team Operations who have AI Studio can use this app.");
    expect(html).toContain('data-subject="group:operations"');
    expect(html).toContain('aria-label="Remove the app from the team Operations"');
    expect(html.indexOf('id="t-place"')).toBeGreaterThan(-1);
    expect(html.indexOf('id="t-place"')).toBeLessThan(html.indexOf('id="t-field"'));
  });
  it("no right: the words, with no field and no Remove", () => {
    const html = draw(of(), { mayShare: false });
    expect(text(html)).toContain(REFUSED_SHARE_WORDS);
    expect(html).not.toContain('role="combobox"');
    expect(buttons(html)).toEqual([]);
  });
  it("not kept and archived: the one button that helps, in the place of the field", () => {
    const kept = draw(of({}, audience("notKeptAudience")));
    expect(buttons(kept)).toEqual(["Keep"]);
    // The end date is of the own copy. A team does not need that copy, so its field stays.
    expect(kept).not.toContain('id="t-field"');
    expect(kept).toContain('id="t-place"');
    expect(buttons(draw(of({ archived: { until: null } }, audience("archivedAudience"))))).toEqual(["Restore"]);
  });
  it("the pages, an old list and a failed read", () => {
    const data = audience("people");
    expect(buttons(draw(of({}, { ...data, nextAfter: "x" }))).slice(-1)).toEqual(["Show the next people"]);
    expect(buttons(draw(of({ after: "x" }))).slice(-1)).toEqual(["Back to the first people"]);
    const old = draw(of({ old: true }));
    expect(text(old)).toContain(LIST_OLD_WORDS);
    expect(buttons(old)[0]).toBe("Read again");
    const lost = draw({ ...FIRST_SHARE_VIEW, found: { kind: "lost" }, reading: false });
    expect(text(lost)).toContain(LIST_FAILED_WORDS);
    expect(buttons(lost)).toEqual(["Try again"]);
  });
  it("the notice is read out once and seen once", () => {
    const html = draw(of({ notice: "It is done." }));
    expect(html.match(/It is done\./g)).toHaveLength(2);
    expect(html.match(/role="status"/g)).toHaveLength(1);
    expect(html).toMatch(/<p aria-hidden="true"[^>]*>It is done\./);
  });
});

describe("the card", () => {
  it("takes the place of the field and the list, and names the person and the act", () => {
    const html = draw(card(real.shareNew.body));
    expect(text(html)).toContain("Share the app with Priya Nair? priya@kiteandco.example");
    expect(text(html)).toContain("Metorite sends no message about this. Tell this person yourself.");
    expect(html).not.toContain('role="combobox"');
    expect(buttons(html)).toEqual(["Cancel", "Share"]);
    expect(buttons(draw(card(real.unshareRole.body)))).toEqual(["Cancel", "Remove"]);
  });
  it("a share that is there already has no Share button", () => {
    expect(buttons(draw(card(real.already.body)))).toEqual(["Back"]);
  });
  it("a card that changed says so first", () => {
    const html = draw(card(real.shareNew.body, MOVED_WORDS));
    expect(html).toMatch(new RegExp(`role="alert"[^>]*>${MOVED_WORDS.replace(/\./g, "\\.")}`));
  });
  it("while an act runs, each button of the card is off", () => {
    const html = draw({ ...card(real.shareNew.body), busy: true });
    expect(html.match(/<button[^>]* disabled=""/g)).toHaveLength(2);
  });
  it("a refusal has the one thing that helps, and a lost answer asks to check again", () => {
    const step = { kind: "refused", act: "share", who, words: "Why.", offer: "approval", version: 1 } as const;
    expect(buttons(draw(of({ step })))).toEqual(["Back", "Ask for approval"]);
    expect(text(draw(of({ step, problem: "It failed." })))).toContain("Why. It failed.");
    expect(buttons(draw(of({ step: { kind: "again", act: "share", who, words: "x", settle: true } })))).toEqual(["Cancel", "Check again"]);
  });
  it("a name of another person is text", () => {
    const body = JSON.parse(JSON.stringify(real.shareNew.body).replaceAll("Priya Nair", "<img src=x>"));
    expect(draw(card(body))).not.toContain("<img");
  });
});

describe("the focus after a step", () => {
  const ids = shareIds("t");
  const step = (kind: "again" | "refused") => ({ kind, act: "share", who, words: "x", settle: true, offer: "keep", version: null }) as ShareView["step"];
  it("the end of an act moves it also when the kind of the step stays", () => {
    for (const v of [card(real.shareNew.body), of({ step: step("again") }), of({ step: step("refused") })]) {
      expect(focusIds({ ...v, busy: true }, v, ids)).toEqual([ids.panel]);
      expect(focusIds(v, { ...v, busy: true }, ids)).toBeNull();
      expect(focusIds(v, v, ids)).toBeNull();
    }
  });
  it("Keep and Restore from the block go to the field, or to the button that is still there", () => {
    expect(focusIds(of({ busy: true }), of(), ids)).toEqual([ids.field, ids.fix, ids.people]);
    expect(draw(of({}, audience("notKeptAudience")))).toContain(`id="${ids.fix}"`);
  });
  it("a read that took the focus from its button puts it back in the list, and the first read moves nothing", () => {
    expect(focusIds(of({ reading: true }), of(), ids, true)).toEqual([ids.fix, ids.people]);
    expect(focusIds(of({ reading: true }), of(), ids)).toBeNull();
    expect(focusIds(FIRST_SHARE_VIEW, of(), ids, true)).toBeNull();
  });
  it("Cancel of a removal goes back to its button, and a removal that worked does not", () => {
    const rohan = audience("people").people[1];
    const open = of({ step: { ...step("again"), act: "unshare", who: { email: rohan.email, name: null } } as ShareView["step"] });
    expect(focusIds(open, of(), ids)![0]).toBe(ids.remove(rohan.id));
    expect(focusIds(open, of({ notice: "gone" }), ids)![0]).toBe(ids.field);
  });
  it("a copy that did not read offers Try again", () => {
    expect(buttons(draw(of({ archived: "unknown" }, audience("archivedAudience"))))).toEqual(["Try again"]);
  });
  it("a share of an account that is not active counts, so the list does not say that there is none", () => {
    const none = { ...audience("people"), people: [] };
    expect(text(draw(of({}, none)))).toContain("You share the app with no single person yet.");
    expect(text(draw(of({}, { ...none, noAccess: 1 })))).not.toContain("no single person");
  });
});

describe("an answer that is not known", () => {
  it("offers Try again, and not the first word of the button", () => {
    const problem = UNSURE_FIX_WORDS;
    const html = draw(of({ problem }, audience("notKeptAudience")));
    expect(text(html)).toContain(problem);
    expect(buttons(html)).toEqual(["Try again"]);
    const step = { kind: "refused", act: "share", who, words: "Why.", offer: "keep", version: null } as const;
    expect(buttons(draw(of({ step, problem })))).toEqual(["Back", "Try again"]);
  });
});

describe("the switch", () => {
  it("is off by default, and the button is then as before: nothing before the server says that the roles are on", () => {
    expect(SHARE_ON).toBe(false);
    expect(renderToStaticMarkup(createElement(AppAccessButton, { pkg: "p", name: "x" }))).toBe("");
    expect(text(renderToStaticMarkup(createElement(AppAccessButton, { pkg: "p", name: "x", share: true })))).toContain("Who can use this app");
    const src = readFileSync(fileURLToPath(new URL("../../lib/studio/shareFlag.ts", import.meta.url)), "utf8");
    expect(src).toContain('process.env.NEXT_PUBLIC_STUDIO_SHARE === "1"');
  });
  it("the switch picks the window, and an act of the share reads the roles again", () => {
    const at = (share: boolean) => accessWindow(share, { pkg: "p", name: "x", onClose: nothing }).type;
    expect([at(true), at(false)]).toEqual([AppShareDialog, AppAccessDialog]);
    // No effect runs here, so the test reads the two lines that carry the count of the flow to the roles.
    const src = readFileSync(fileURLToPath(new URL("./AppAccessDialog.tsx", import.meta.url)), "utf8");
    expect(src).toContain("share turn={view.acts} onGone={() => void flow.current?.read()} />");
    expect(src).toContain("if (turn > 0) void flow.current?.refresh(); }, [turn]);");
  });
  it("with no install, the tab of the roles names the tab of the share", () => {
    const none = { ...audience("people"), installs: [] };
    const said = (share: boolean) => text(renderToStaticMarkup(createElement(RolesPart, { data: none, share, roles: () => null })));
    expect(said(true)).toContain('Share it under "Who can open it".');
    expect(said(false)).not.toContain("Who can open it");
  });
});
